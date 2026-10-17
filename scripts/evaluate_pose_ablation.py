#!/usr/bin/env python3
"""Evaluate a dynamic-voxel front-end ablation from TUM trajectories.

Input rows are ``timestamp tx ty tz qx qy qz qw``.  The estimator and
reference timestamps are associated one-to-one within ``--max-dt``.  Position
ATE is reported after a rigid (SE(3), no scale) alignment, so an apparent
improvement cannot be caused solely by a different map origin.
"""

import argparse
import csv
from pathlib import Path

import numpy as np


def _load_tum(path):
    rows = []
    for line_no, line in enumerate(Path(path).read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        values = line.replace(',', ' ').split()
        if len(values) < 8:
            raise ValueError(f'{path}:{line_no}: expected 8 TUM fields')
        rows.append(tuple(float(value) for value in values[:8]))
    if not rows:
        raise ValueError(f'{path}: no trajectory samples')
    return np.asarray(rows, dtype=np.float64)


def _associate(reference, estimate, max_dt):
    # Monotonic, one-to-one association prevents one estimate flattering many
    # reference samples when one stream is much slower than the other.
    pairs, cursor = [], 0
    for ref_idx, ref_ts in enumerate(reference[:, 0]):
        while cursor + 1 < len(estimate) and abs(estimate[cursor + 1, 0] - ref_ts) <= abs(estimate[cursor, 0] - ref_ts):
            cursor += 1
        if abs(estimate[cursor, 0] - ref_ts) <= max_dt:
            pairs.append((ref_idx, cursor))
            cursor += 1
            if cursor == len(estimate):
                break
    if len(pairs) < 3:
        raise ValueError(f'only {len(pairs)} associated poses; increase --max-dt or check clocks')
    return np.asarray(pairs, dtype=np.int64)


def _rigid_align(source, target):
    """Return R, t that map source positions to target positions."""
    source_center, target_center = source.mean(0), target.mean(0)
    covariance = (source - source_center).T @ (target - target_center)
    u, _, vt = np.linalg.svd(covariance)
    rotation = vt.T @ u.T
    if np.linalg.det(rotation) < 0:
        vt[-1] *= -1
        rotation = vt.T @ u.T
    return rotation, target_center - rotation @ source_center


def _metrics(reference, estimate, max_dt):
    pairs = _associate(reference, estimate, max_dt)
    ref_xyz, est_xyz = reference[pairs[:, 0], 1:4], estimate[pairs[:, 1], 1:4]
    rotation, translation = _rigid_align(est_xyz, ref_xyz)
    errors = np.linalg.norm((rotation @ est_xyz.T).T + translation - ref_xyz, axis=1)
    return {
        'associated_poses': len(pairs),
        'association_ratio': len(pairs) / len(reference),
        'timestamp_abs_error_mean_s': np.abs(reference[pairs[:, 0], 0] - estimate[pairs[:, 1], 0]).mean(),
        'ate_rmse_m': np.sqrt(np.mean(errors ** 2)),
        'ate_mean_m': errors.mean(),
        'ate_median_m': np.median(errors),
        'ate_p90_m': np.percentile(errors, 90),
        'ate_max_m': errors.max(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', required=True, help='Ground-truth trajectory in TUM format.')
    parser.add_argument('--baseline', required=True, help='FAST-LIVO2 trajectory without voxel masking, TUM format.')
    parser.add_argument('--dynamic-voxel', required=True, help='FAST-LIVO2 trajectory with voxel masking, TUM format.')
    parser.add_argument('--max-dt', type=float, default=0.02, help='Maximum association time error in seconds.')
    parser.add_argument('--output', required=True, help='CSV result path.')
    args = parser.parse_args()

    if args.max_dt <= 0:
        parser.error('--max-dt must be positive')
    reference = _load_tum(args.reference)
    rows = []
    for label, path in [('baseline', args.baseline), ('dynamic_voxel', args.dynamic_voxel)]:
        metrics = _metrics(reference, _load_tum(path), args.max_dt)
        rows.append({'condition': label, **metrics})
    baseline, dynamic = rows
    dynamic['ate_rmse_improvement_m'] = baseline['ate_rmse_m'] - dynamic['ate_rmse_m']
    dynamic['ate_rmse_improvement_pct'] = 100.0 * dynamic['ate_rmse_improvement_m'] / baseline['ate_rmse_m'] if baseline['ate_rmse_m'] else 0.0
    baseline['ate_rmse_improvement_m'] = 0.0
    baseline['ate_rmse_improvement_pct'] = 0.0

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, 'w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"baseline ATE RMSE: {baseline['ate_rmse_m']:.4f} m")
    print(f"dynamic-voxel ATE RMSE: {dynamic['ate_rmse_m']:.4f} m")
    print(f"improvement: {dynamic['ate_rmse_improvement_m']:.4f} m ({dynamic['ate_rmse_improvement_pct']:.2f}%)")


if __name__ == '__main__':
    main()
