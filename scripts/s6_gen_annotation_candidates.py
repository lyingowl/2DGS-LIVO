"""T-S6-R3-Q0 W-1: regenerate the annotation candidate list under the REAL
provider split rules (plan.md section 12.8.10.3; review P1).

The first Q0 list used ``replay_idx % 8 == 0`` (0,8,...,480), which never
matches the actual held-out split.  This script derives candidates from the
production providers themselves (CPU-only, no ROS/GPU run):

  * incremental replay: ``ReplayCameraProvider.advance()`` diverts frame
    ``(replay_idx + 1) % test_every == 0`` to the test set *before* the pose
    filter (replay_bridge.py:394);
  * static replay: within ``train_slice = cameras[-window_size:]`` (slice start
    frozen at ``max(0, n - window_size)``) the test positions are
    ``(i + 1) % test_every == 0`` (replay_bridge.py:341).

To avoid re-implementing (and possibly diverging from) those rules, the real
``ReplayCameraProvider`` is instantiated with ``replay_bridge._keyframe_to_camera``
monkeypatched to a CPU metadata stub, so the provider's own split code runs and
the resulting camera lists are the source of truth.  Every candidate gets a
per-frame assertion that its frame_uid never appears in the training set.

W-4: each candidate is assigned a deterministic proposed role
(calibration vs acceptance) so detector tuning and final validation use
disjoint frames; the split is a proposal for the user to confirm.

Run (CPU-only, gs_env):
  conda run -n gs_env python scripts/s6_gen_annotation_candidates.py \
      --replay-dir output/s6/r3q0_ctl001/replay \
      --out-dir docs/stage6/s6_r3q0_frame_identity
"""

import argparse
import contextlib
import hashlib
import io
import json
import os
import sys
import types
from pathlib import Path

import numpy as np
import torch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import replay_bridge as rb  # noqa: E402


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _fake_camera(record, cam_id, replay_index):
    cam = types.SimpleNamespace()
    cam.camera_center = torch.zeros(3)
    cam.R = np.eye(3, dtype=np.float32)
    cam.T = np.zeros(3, dtype=np.float32)
    cam.ts = float(record.get('ts', 0.0))
    cam.header_ts = float(record.get('header_ts', cam.ts))
    cam.uid = int(cam_id)
    cam.replay_index = int(replay_index)
    cam.local_index = int(cam_id)
    cam.frame_uid = int(replay_index)
    cam.frame_name = f'frame_{int(replay_index):06d}'
    cam.image_name = cam.frame_name
    return cam


def _keyframe_entries(replay_dir):
    entries = [e for e in rb._load_manifest(replay_dir) if e.get('type') == 'keyframe']
    entries.sort(key=lambda e: e.get('idx', 0))
    return entries


def _provider_split_rule(mode, n, test_every, window_size, replay_dir):
    """Run the real provider and return (test_uids, train_uids_seen, slice_start)."""
    orig = rb._keyframe_to_camera
    rb._keyframe_to_camera = _fake_camera
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            provider = rb.ReplayCameraProvider(
                replay_dir, window_size=window_size, test_every=test_every,
                ingest_every_n_iters=1 if mode == 'incremental' else 0,
                max_pose_step_m=0.0, max_pose_rot_deg=0.0,
                min_pose_step_m=0.0, min_pose_rot_deg=0.0)
            if mode == 'incremental':
                train_seen = set()
                for it in range(1, 2 * max(n, 1) + 16):
                    provider.advance(it)
                    for cam in provider.get_train_cameras():
                        train_seen.add(int(cam.frame_uid))
                test_uids = [int(c.frame_uid) for c in provider.get_test_cameras()]
            else:
                test_uids = [int(c.frame_uid) for c in provider.get_test_cameras()]
                train_seen = {int(c.frame_uid) for c in provider.get_train_cameras()}
        slice_start = max(0, n - window_size) if mode == 'static' else 0
        return test_uids, train_seen, slice_start
    finally:
        rb._keyframe_to_camera = orig


def _expected_incremental(n, test_every):
    return [i for i in range(n) if (i + 1) % test_every == 0]


def _expected_static(n, test_every, window_size):
    start = max(0, n - window_size)
    slice_len = n - start
    return [start + i for i in range(slice_len) if (i + 1) % test_every == 0]


def _candidate_rows(replay_dir, entries_by_uid, uids, rule, role_by_uid):
    rows = []
    for uid in uids:
        entry = entries_by_uid[int(uid)]
        path = Path(replay_dir) / entry['path']
        with np.load(path, allow_pickle=False) as data:
            header_ts = float(data['header_ts']) if 'header_ts' in data.files \
                else float(data['ts'])
            ts = float(data['ts']) if 'ts' in data.files else float('nan')
            h, w = (int(data['image'].shape[0]), int(data['image'].shape[1])) \
                if 'image' in data.files else (0, 0)
        rows.append({
            'frame_uid': int(uid),
            'replay_idx': int(uid),
            'rule': rule,
            'header_ts': f'{header_ts:.6f}',
            'ts': f'{ts:.6f}',
            'image_hw': f'{h}x{w}',
            'npz_sha256': _sha256(path),
            'npz_bytes': path.stat().st_size,
            'role_proposed': role_by_uid[int(uid)],
        })
    return rows


def _write_csv(path, rows):
    import csv
    with open(path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return _sha256(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--replay-dir', required=True)
    ap.add_argument('--out-dir', default='docs/stage6/s6_r3q0_frame_identity')
    ap.add_argument('--test-every', type=int, default=8)
    ap.add_argument('--window-size', type=int, default=32)
    args = ap.parse_args(argv)

    replay_dir = str(Path(args.replay_dir))
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = _keyframe_entries(replay_dir)
    entries_by_uid = {int(e['idx']): e for e in entries}
    n = len(entries)
    if n == 0:
        raise SystemExit(f'no keyframes in {replay_dir}')

    meta = {
        'replay_dir': replay_dir,
        'replay_manifest_sha256': _sha256(Path(replay_dir) / 'manifest.jsonl'),
        'n_keyframes': n,
        'test_every': args.test_every,
        'window_size': args.window_size,
        'provider_verification': 'real ReplayCameraProvider with '
                                 'replay_bridge._keyframe_to_camera CPU stub; '
                                 'pose filters disabled (defaults 0.0)',
        'old_list_status': 'annotation_candidates.csv (idx%8==0) invalid; '
                           'replaced per plan 12.8.10.3 W-1; no split substitution',
        'modes': {},
    }

    for mode in ('incremental', 'static'):
        test_uids, train_seen, slice_start = _provider_split_rule(
            mode, n, args.test_every, args.window_size, replay_dir)
        expected = (_expected_incremental(n, args.test_every) if mode == 'incremental'
                    else _expected_static(n, args.test_every, args.window_size))
        assert test_uids == expected, (mode, test_uids[:5], expected[:5])
        verdicts = {int(u): int(u) not in train_seen for u in test_uids}
        assert all(verdicts.values()), \
            f'{mode}: candidate in training set: ' \
            f'{[u for u, ok in verdicts.items() if not ok][:5]}'
        role_by_uid = {
            u: ('calibration' if pos % 3 == 0 else 'acceptance')
            for pos, u in enumerate(test_uids)}
        rows = _candidate_rows(replay_dir, entries_by_uid, test_uids, mode,
                               role_by_uid)
        for row in rows:
            row['assertion_not_in_train'] = int(verdicts[int(row['frame_uid'])])
        if mode == 'static':
            for row in rows:
                row['static_slice_start'] = slice_start
        csv_path = out_dir / f'annotation_candidates_{mode}.csv'
        csv_sha = _write_csv(csv_path, rows)
        mode_meta = {
            'provider_test_count': len(test_uids),
            'expected_test_count': len(expected),
            'all_assertions_not_in_train': all(verdicts.values()),
            'n_train_frames_seen': len(train_seen),
            'slice_start': slice_start if mode == 'static' else None,
            'n_calibration_proposed': sum(1 for u in test_uids if role_by_uid[u] == 'calibration'),
            'n_acceptance_proposed': sum(1 for u in test_uids if role_by_uid[u] == 'acceptance'),
            'first_candidates': [int(u) for u in test_uids[:8]],
            'last_candidate': int(test_uids[-1]),
            'csv': str(csv_path),
            'csv_sha256': csv_sha,
        }
        meta['modes'][mode] = mode_meta

    inv_rows = []
    for entry in entries:
        path = Path(replay_dir) / entry['path']
        with np.load(path, allow_pickle=False) as data:
            header_ts = float(data['header_ts']) if 'header_ts' in data.files \
                else float(data['ts'])
            ts = float(data['ts']) if 'ts' in data.files else float('nan')
            h, w = (int(data['image'].shape[0]), int(data['image'].shape[1])) \
                if 'image' in data.files else (0, 0)
        inv_rows.append({
            'frame_uid': int(entry['idx']),
            'header_ts': f'{header_ts:.6f}',
            'ts': f'{ts:.6f}',
            'image_hw': f'{h}x{w}',
            'npz_sha256': _sha256(path),
            'npz_bytes': path.stat().st_size,
        })
    inv_path = out_dir / 'replay_keyframe_inventory.csv'
    meta['inventory'] = {
        'path': str(inv_path), 'n': len(inv_rows),
        'sha256': _write_csv(inv_path, inv_rows)}

    meta_path = out_dir / 'annotation_candidates_meta.json'
    with open(meta_path, 'w') as f:
        json.dump(meta, f, indent=2, sort_keys=True)
    print(json.dumps(meta, indent=2, sort_keys=True))
    print(f'wrote {meta_path}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
