"""Audit test/train split geometry for a replay dataset.

Usage:
  python3 scripts/audit_test_split_geometry.py --replay_dir <dir> \
      --window_size 64 --replay_max_keyframes 416 --test_every 8

This script loads keyframes via ReplayCameraProvider and computes, for each
test camera, the nearest train camera translation distance and optical-axis
angle. Outputs CSV and a PASS/WARN/FAIL decision based on simple heuristics.
"""
import argparse
import csv
import math
import numpy as np
from pathlib import Path

from replay_bridge import ReplayCameraProvider


def camera_axis(cam):
    # world_view_transform is 4x4 torch tensor; inverse() returns view->world
    M = cam.world_view_transform.inverse().cpu().numpy()
    # axis: camera forward (z) in world coordinates is column 2 of rotation
    axis = M[:3, 2]
    # normalize
    n = np.linalg.norm(axis)
    return axis / (n + 1e-12)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replay_dir', required=True)
    parser.add_argument('--window_size', type=int, default=64)
    parser.add_argument('--replay_max_keyframes', type=int, default=416)
    parser.add_argument('--test_every', type=int, default=8)
    args = parser.parse_args()

    provider = ReplayCameraProvider(args.replay_dir, window_size=args.window_size,
                                    test_every=args.test_every,
                                    max_keyframes=args.replay_max_keyframes)

    train_cams = provider.get_train_cameras()
    test_cams = provider.get_test_cameras()

    out_csv = Path(args.replay_dir) / 'audit_test_split_geometry.csv'
    rows = []
    train_centers = np.stack([c.camera_center.cpu().numpy() for c in train_cams]) if train_cams else np.zeros((0,3))
    train_axes = np.stack([camera_axis(c) for c in train_cams]) if train_cams else np.zeros((0,3))

    for i, tc in enumerate(test_cams):
        t_center = tc.camera_center.cpu().numpy()
        if train_centers.shape[0] == 0:
            min_dist = float('nan')
            min_ang = float('nan')
        else:
            dists = np.linalg.norm(train_centers - t_center[None, :], axis=1)
            min_idx = int(np.argmin(dists))
            min_dist = float(dists[min_idx])
            ta = camera_axis(tc)
            dot = float(np.dot(ta, train_axes[min_idx]))
            dot = max(min(dot, 1.0), -1.0)
            min_ang = math.degrees(math.acos(dot))

        rows.append({'test_index': i, 'min_translation_m': min_dist, 'min_angle_deg': min_ang,
                     'test_frame_name': getattr(tc, 'image_name', '')})

    # Summary stats
    dists = np.array([r['min_translation_m'] for r in rows if not math.isnan(r['min_translation_m'])])
    angs = np.array([r['min_angle_deg'] for r in rows if not math.isnan(r['min_angle_deg'])])

    def pct(v, q):
        return float(np.quantile(v, q)) if v.size else float('nan')

    summary = {
        'n_test': len(rows),
        'min_dist': float(np.nanmin(dists)) if dists.size else float('nan'),
        'med_dist': pct(dists, 0.5),
        'p90_dist': pct(dists, 0.9),
        'max_dist': float(np.nanmax(dists)) if dists.size else float('nan'),
        'med_angle_deg': pct(angs, 0.5),
        'p90_angle_deg': pct(angs, 0.9),
    }

    # Decision heuristics (tunable)
    train_frame_spacing = 0.05  # placeholder; user should compare with train inter-frame spacing
    pass_cond = (summary['med_dist'] <= 2.0 * train_frame_spacing and summary['med_angle_deg'] <= 15.0)
    verdict = 'PASS' if pass_cond else ('WARN' if summary['med_dist'] <= 3.0 * train_frame_spacing or summary['med_angle_deg'] <= 30.0 else 'FAIL')

    # Write CSV
    with open(out_csv, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['test_index', 'test_frame_name', 'min_translation_m', 'min_angle_deg'])
        writer.writeheader()
        for r in rows:
            writer.writerow(r)

    print('Audit result:', verdict)
    print('Summary:', summary)
    print('CSV:', out_csv)


if __name__ == '__main__':
    main()
