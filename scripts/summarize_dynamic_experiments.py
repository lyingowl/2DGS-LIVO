#!/usr/bin/env python3
"""Compare offline 2DGS baseline and dynamic-voxel training logs."""

import argparse
import csv
from pathlib import Path


def _number(row, name, default=0.0):
    try:
        return float(row.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def _percentile(values, q):
    values = sorted(values)
    if not values:
        return 0.0
    position = (len(values) - 1) * q
    low, high = int(position), min(int(position) + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (position - low)


def _summarize(label, log_path):
    with log_path.open(newline='') as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError(f'{log_path}: no log rows')
    losses = [_number(row, 'loss') for row in rows]
    points = [_number(row, 'points') for row in rows]
    candidates = [_number(row, 'dynamic_candidate_points') for row in rows]
    voxels = [_number(row, 'confirmed_dynamic_voxels') for row in rows]
    depth_valid = [_number(row, 'depth_detection_valid_pixels') for row in rows]
    latency = [_number(row, 'source_to_publish_latency_sec', float('inf')) for row in rows]
    frontend_safe = [_number(row, 'dynamic_voxel_frontend_safe') for row in rows]
    return {
        'condition': label,
        'log_rows': len(rows),
        'first_loss': losses[0],
        'last_loss': losses[-1],
        'min_loss': min(losses),
        'first_points': int(points[0]),
        'last_points': int(points[-1]),
        'point_growth': int(points[-1] - points[0]),
        'depth_detection_valid_pixels_mean': sum(depth_valid) / len(depth_valid),
        'dynamic_candidate_points_mean': sum(candidates) / len(candidates),
        'dynamic_candidate_points_max': max(candidates),
        'confirmed_dynamic_voxels_max': max(voxels),
        'confirmed_dynamic_voxels_last': voxels[-1],
        'source_to_publish_latency_p95_sec': _percentile(latency, 0.95),
        'dynamic_voxel_frontend_safe_ratio': sum(frontend_safe) / len(frontend_safe),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', required=True, type=Path)
    parser.add_argument('--dynamic', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    rows = [_summarize('baseline', args.baseline), _summarize('dynamic', args.dynamic)]
    baseline, dynamic = rows
    dynamic['last_loss_change_vs_baseline'] = dynamic['last_loss'] - baseline['last_loss']
    dynamic['point_growth_change_vs_baseline'] = dynamic['point_growth'] - baseline['point_growth']
    baseline['last_loss_change_vs_baseline'] = 0.0
    baseline['point_growth_change_vs_baseline'] = 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(f"{row['condition']}: last/min loss={row['last_loss']:.6f}/{row['min_loss']:.6f}, "
              f"points={row['first_points']}->{row['last_points']}, "
              f"candidate mean/max={row['dynamic_candidate_points_mean']:.1f}/{row['dynamic_candidate_points_max']:.0f}, "
              f"voxel max={row['confirmed_dynamic_voxels_max']:.0f}, "
              f"front-end P95/safe={row['source_to_publish_latency_p95_sec']:.3f}s/"
              f"{row['dynamic_voxel_frontend_safe_ratio']:.1%}")


if __name__ == '__main__':
    main()
