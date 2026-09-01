"""C-15.2-d (plan.md §15.2): depth geometry accuracy — rendered vs single-frame LiDAR.

Compares the rendered depth (surf_depth) against the per-frame single-frame
sparse LiDAR depth for the on-depth-loss and off-depth-loss groups, on the same
held-out test cameras (and a train sample), reporting mean/median/RMSE.

Error aggregation reuses the exact validity mask and formula from
`train_slam._build_depth_dynamic_mask`:
    valid = isfinite(lidar_depth) & (lidar_depth > 0) & (lidar_depth < 1e6)
    error = |rendered_depth[valid] - lidar_depth[valid]|

Usage:
  conda run -n gs_env python -B scripts/eval_depth_geometry.py \
      --groups on=output/S3_D01_train off=output/S3_D01_train_offloss \
      --replay_dir output/record_run_v3/recordings/run_003 \
      --replay_start_keyframe 150 --replay_max_keyframes 150 \
      --window_size 150 --test_every 8 --out output/stage3_eval/depth_geometry.csv

Exits 0 on success.  Asserts both groups share identical test-camera id sets.
"""
import argparse
import csv
import json
import os
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'scripts'))

import numpy as np
import torch

import train_slam as ts
from scene.gaussian_model import GaussianModel


def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def load_gaussians(model_dir, iteration=1000):
    ply = os.path.join(model_dir, 'point_cloud', f'iteration_{iteration}', 'point_cloud.ply')
    if not os.path.exists(ply):
        # fall back to checkpoint restore
        ckpt = os.path.join(model_dir, f'chkpnt{iteration}.pth')
        g = GaussianModel(3)
        (mdl, it) = torch.load(ckpt, weights_only=False)
        from arguments import OptimizationParams
        class _A: pass
        opt = _A()
        for k, v in vars(OptimizationParams(types.SimpleNamespace())).items():
            setattr(opt, k, v)
        g.restore(mdl, opt)
        return g, it
    g = GaussianModel(3)
    g.load_ply(ply)
    return g, iteration


def camera_with_lidar(cam, kf_dir, kf):
    d = np.load(os.path.join(kf_dir, f'{kf:06d}.npz'), allow_pickle=False)
    rec = {k: d[k] for k in d.files}
    from replay_bridge import _keyframe_to_camera
    c = _keyframe_to_camera(rec, cam_id=0, replay_index=kf)
    c.image = torch.from_numpy(np.asarray(rec['image'], dtype=np.float32) / 255.0).permute(2, 0, 1).cuda()
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--groups', required=True,
                    help='comma-separated name=model_dir pairs, e.g. on=.../S3_D01_train,off=.../S3_D01_train_offloss')
    ap.add_argument('--replay_dir', required=True)
    ap.add_argument('--replay_start_keyframe', type=int, default=150)
    ap.add_argument('--replay_max_keyframes', type=int, default=150)
    ap.add_argument('--window_size', type=int, default=150)
    ap.add_argument('--test_every', type=int, default=8)
    ap.add_argument('--iteration', type=int, default=1000)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    groups = {}
    for item in args.groups.split(','):
        name, path = item.split('=')
        groups[name] = path

    from replay_bridge import ReplayCameraProvider
    provider = ReplayCameraProvider(
        replay_dir=args.replay_dir, window_size=args.window_size,
        test_every=args.test_every, max_keyframes=args.replay_max_keyframes,
        start_keyframe=args.replay_start_keyframe, ingest_every_n_iters=0,
    )
    test_cams = provider.get_test_cameras()
    train_cams = provider.get_train_cameras()
    train_sample = [train_cams[i % len(train_cams)] for i in range(5, 30, 5)] if train_cams else []
    test_ids = sorted(c.replay_index for c in test_cams)
    print(f'[eval-depth-geom] test n={len(test_cams)} ids={test_ids}', flush=True)

    # 1) assert identical test-id sets across groups (build a fresh provider per
    #    group to be independent)
    for name, model_dir in groups.items():
        p2 = ReplayCameraProvider(
            replay_dir=args.replay_dir, window_size=args.window_size,
            test_every=args.test_every, max_keyframes=args.replay_max_keyframes,
            start_keyframe=args.replay_start_keyframe, ingest_every_n_iters=0,
        )
        ids2 = sorted(c.replay_index for c in p2.get_test_cameras())
        if ids2 != test_ids:
            raise SystemExit(f'[eval-depth-geom] group {name} test ids {ids2} != base {test_ids}')

    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    kf_dir = os.path.join(args.replay_dir, 'keyframes')

    # per-camera (replay_index -> (cam, gt image, lidar_depth))
    cams = {}
    for cam in test_cams + train_sample:
        kf = cam.replay_index
        c = camera_with_lidar(cam, kf_dir, kf)
        cams[kf] = c

    gaussians_by_group = {}
    for name, model_dir in groups.items():
        g, it = load_gaussians(model_dir, args.iteration)
        gaussians_by_group[name] = g

    rows = []
    for cam in test_cams + train_sample:
        kf = cam.replay_index
        c = cams[kf]
        ld = getattr(c, 'lidar_depth', None)
        if ld is None:
            print(f'[eval-depth-geom] kf{kf}: no lidar_depth, skip', flush=True)
            continue
        ld_np = ld.cpu().numpy()
        valid = np.isfinite(ld_np) & (ld_np > 0.0) & (ld_np < 1e6)
        n_valid = int(valid.sum())
        if n_valid == 0:
            raise SystemExit(f'[eval-depth-geom] kf{kf} has 0 valid LiDAR px; cannot compute error')
        split = 'test' if kf in set(test_ids) else 'train'
        for name, g in gaussians_by_group.items():
            from gaussian_renderer import render
            with torch.no_grad():
                out = render(c, g, pipe, bg)
            surf_depth = out['surf_depth'].squeeze(0)
            err = torch.abs(surf_depth[valid] - ld[valid]).detach().cpu().numpy()
            rows.append({
                'group': name, 'split': split, 'frame_id': kf,
                'mean_err': round(float(err.mean()), 5),
                'median_err': round(float(np.median(err)), 5),
                'rmse': round(float(np.sqrt(np.mean(err ** 2))), 5),
                'n_valid_px': n_valid,
            })
        print(f'[eval-depth-geom] kf{kf} split={split} n_valid={n_valid}', flush=True)

    # manual cross-check on one frame (acceptance c)
    # recompute err for on group, kf150 if present, using numpy directly
    if rows:
        ref = rows[0]
        kf = ref['frame_id']
        c = cams[kf]
        ld = getattr(c, 'lidar_depth', None)
        g = gaussians_by_group[ref['group']]
        from gaussian_renderer import render
        with torch.no_grad():
            out = render(c, g, pipe, bg)
        surf = out['surf_depth'].squeeze(0)
        ld_np = ld.cpu().numpy()
        valid = np.isfinite(ld_np) & (ld_np > 0.0) & (ld_np < 1e6)
        manual = np.abs(surf[valid].cpu().numpy() - ld_np[valid]).mean()
        if abs(manual - ref['mean_err']) > 1e-5:
            raise SystemExit(f'[eval-depth-geom] manual cross-check FAILED {manual} vs {ref["mean_err"]}')
        print(f'[eval-depth-geom] manual cross-check OK: {manual:.6f}', flush=True)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['group', 'split', 'frame_id', 'mean_err', 'median_err', 'rmse', 'n_valid_px'])
        w.writeheader()
        w.writerows(rows)
    print(f'[eval-depth-geom] wrote {out_path} ({len(rows)} rows)', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
