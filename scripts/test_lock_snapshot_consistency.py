"""[E-S6-R2 O2b] Concurrency consistency test for ``--lockfree_dedup``.

Exercises the real ``GaussianModel`` + ``PointCloudProvider._process_cloud_lockfree``
with a concurrent "trainer" thread that mutates the map under the same
``gaussians_lock`` (in-place optimizer steps, periodic point append and prune).
Synthetic ingested clouds contain exact copies of existing points, so a stale
snapshot commit would show up as exact duplicates in the map.

Checks (review §BG / prereg §2.1):
  1. zero exact-duplicate points at every commit (min distance < 1e-9);
  2. point-count conservation: current == initial + appended - pruned;
  3. optimizer state/param lengths match the xyz length;
  4. no exceptions in either thread;
  5. map_epoch is monotonic non-decreasing;
  6. the epoch-recheck path was actually triggered (``recheck_n > 0``).

Usage (needs CUDA + rospy on PYTHONPATH, see AGENTS.md):
  conda run --no-capture-output -n gs_env python -B scripts/test_lock_snapshot_consistency.py
"""
import argparse
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from scipy.spatial import cKDTree

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scene import PointCloudProvider  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from utils.graphics_utils import BasicPointCloud  # noqa: E402


def make_args():
    return SimpleNamespace(
        percent_dense=0.01,
        position_lr_init=0.00016, position_lr_final=0.0000016,
        position_lr_delay_mult=0.01, position_lr_max_steps=30000,
        feature_lr=0.0025, opacity_lr=0.05, scaling_lr=0.005,
        rotation_lr=0.001, use_masked_adam=False,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seconds', type=float, default=8.0,
                    help='trainer thread duration (ingest loop runs concurrently)')
    ap.add_argument('--feed-clouds', type=int, default=40)
    ap.add_argument('--copies-per-cloud', type=int, default=120)
    ap.add_argument('--new-per-cloud', type=int, default=80)
    args = ap.parse_args()

    rng = np.random.default_rng(0)
    torch.manual_seed(0)
    ns = make_args()
    lock = threading.Lock()

    model = GaussianModel(3)
    init_pts = rng.uniform(-1.0, 1.0, (200, 3)).astype(np.float32)
    init_cols = rng.random((200, 3)).astype(np.float32)
    init_nrm = np.zeros((200, 3), np.float32)
    model.create_from_pcd(BasicPointCloud(init_pts, init_cols, init_nrm), 5.0)
    model.training_setup(ns)
    initial_n = int(model.get_xyz.shape[0])

    provider = PointCloudProvider(
        pointcloud_queue=None,
        gaussians=model,
        gaussians_lock=lock,
        cameras_extent_fn=lambda: 5.0,
        opt=ns,
        ema_loss_fn=None,
        loss_threshold=1.0,
        enable_online_extend=True,
        enable_pointcloud_sampling=False,
        use_vectorized_dedup=False,
        slam_args=ns,
        recorder=None,
        lock_profile=None,
        lockfree_dedup=True,
    )
    provider._initialized = True

    stats = {'appended': 0, 'pruned': 0, 'duplicates': 0}
    errors = []
    state_violations = []
    epoch_samples = []

    orig_extend = model.extend_xyz
    orig_prune = model.prune_points

    def wrapped_extend(pcd, extent, targs):
        new = np.asarray(pcd.points)
        cur = model.get_xyz.detach().cpu().numpy()
        if len(cur) and len(new):
            d, _ = cKDTree(cur).query(new, k=1)
            stats['duplicates'] += int(np.count_nonzero(d < 1e-9))
        stats['appended'] += int(len(new))
        return orig_extend(pcd, extent, targs)

    def wrapped_prune(mask):
        stats['pruned'] += int(mask.sum().item())
        return orig_prune(mask)

    model.extend_xyz = wrapped_extend
    model.prune_points = wrapped_prune

    stop = threading.Event()

    def trainer():
        tick = 0
        try:
            while not stop.is_set():
                with lock:
                    for group in model.optimizer.param_groups:
                        for p in group['params']:
                            p.grad = torch.randn_like(p)
                    model.optimizer.step()
                    model.optimizer.zero_grad(set_to_none=True)
                    n = int(model.get_xyz.shape[0])
                    if tick % 5 == 0 and n > 100:
                        mask = torch.zeros(n, dtype=torch.bool, device='cuda')
                        idx = torch.randperm(n, device='cuda')[:max(1, n // 100)]
                        mask[idx] = True
                        model.prune_points(mask)
                    if tick % 7 == 0:
                        k = 3
                        tp = rng.uniform(-1.0, 1.0, (k, 3)).astype(np.float32)
                        tc = rng.random((k, 3)).astype(np.float32)
                        model.extend_xyz(
                            BasicPointCloud(tp, tc, np.zeros((k, 3), np.float32)),
                            5.0, ns)
                    n_now = int(model.get_xyz.shape[0])
                    for group in model.optimizer.param_groups:
                        p = group['params'][0]
                        st = model.optimizer.state.get(p)
                        ok = (int(p.shape[0]) == n_now)
                        if st is not None:
                            ok = ok and int(st['exp_avg'].shape[0]) == n_now \
                                and int(st['exp_avg_sq'].shape[0]) == n_now
                        if not ok:
                            state_violations.append((tick, group['name']))
                    epoch_samples.append(int(model.map_epoch))
                    tick += 1
                time.sleep(0.005)  # yield the lock so the ingest thread can interleave
        except Exception as exc:  # noqa: BLE001
            errors.append('trainer: %r' % exc)
            return

    th = threading.Thread(target=trainer, daemon=True)
    th.start()
    time.sleep(0.2)
    try:
        for step in range(args.feed_clouds):
            with lock:
                cur = model.get_xyz.detach().cpu().numpy()
            copies = cur[rng.integers(0, len(cur), size=args.copies_per_cloud)]
            new = rng.uniform(-1.5, 1.5, (args.new_per_cloud, 3)).astype(np.float32)
            xyz = np.vstack([copies, new]).astype(np.float32)
            n = len(xyz)
            rgb = rng.random((n, 3)).astype(np.float32)
            nrm = np.zeros((n, 3), np.float32)
            provider._process_cloud_lockfree(xyz, rgb, nrm, 5.0)
        time.sleep(args.seconds)
    except Exception as exc:  # noqa: BLE001
        errors.append('ingest: %r' % exc)
    stop.set()
    th.join(timeout=5.0)

    final_n = int(model.get_xyz.shape[0])
    expected_n = initial_n + stats['appended'] - stats['pruned']
    epoch_ok = all(b >= a for a, b in zip(epoch_samples, epoch_samples[1:]))

    print(f'[test_lock_snapshot] initial={initial_n} appended={stats["appended"]} '
          f'pruned={stats["pruned"]} final={final_n} expected={expected_n}')
    print(f'[test_lock_snapshot] duplicates={stats["duplicates"]} '
          f'state_violations={len(state_violations)} errors={len(errors)} '
          f'recheck_n={provider._lockfree_recheck_count} epoch_monotonic={epoch_ok} '
          f'trainer_ticks={len(epoch_samples)}')

    ok = (stats['duplicates'] == 0 and final_n == expected_n
          and not state_violations and not errors and epoch_ok
          and provider._lockfree_recheck_count > 0)
    if not ok:
        print('[test_lock_snapshot] FAIL',
              {'duplicates': stats['duplicates'], 'count': (final_n, expected_n),
               'state_violations': state_violations[:3], 'errors': errors[:3],
               'epoch_ok': epoch_ok,
               'recheck_n': provider._lockfree_recheck_count})
        return 1
    print('[test_lock_snapshot] ALL PASS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
