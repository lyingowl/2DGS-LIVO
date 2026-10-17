#!/usr/bin/env python3
"""Summarize keyframe-to-cloud timing safety in an offline replay recording."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np


def _entries(root):
    with (root / 'manifest.jsonl').open(encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _scalar(data, key, fallback):
    return float(data[key]) if key in data.files else float(fallback)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('replay_dir', type=Path)
    parser.add_argument('--max-dt', type=float, default=0.1)
    parser.add_argument('--start-keyframe', type=int, default=0)
    parser.add_argument('--max-keyframes', type=int, default=0)
    parser.add_argument('--output', type=Path, default=None)
    args = parser.parse_args()
    if args.max_dt <= 0:
        parser.error('--max-dt must be positive')

    entries = _entries(args.replay_dir)
    clouds, keyframes = [], []
    for entry in entries:
        path = args.replay_dir / entry['path']
        if not path.exists():
            continue
        with np.load(path, allow_pickle=False) as data:
            if entry.get('type') == 'pointcloud':
                clouds.append(_scalar(data, 'ts', float('nan')))
            elif entry.get('type') == 'keyframe':
                keyframes.append((int(entry.get('idx', len(keyframes))), _scalar(data, 'ts', float('nan'))))
    clouds = np.asarray([ts for ts in clouds if np.isfinite(ts)], dtype=np.float64)
    if not len(clouds) or not keyframes:
        raise RuntimeError('recording needs at least one timestamped keyframe and pointcloud')

    selected = [item for item in keyframes if item[0] >= args.start_keyframe]
    if args.max_keyframes:
        selected = selected[:args.max_keyframes]
    rows = []
    for index, ts in selected:
        dt = float(np.min(np.abs(clouds - ts))) if np.isfinite(ts) else float('inf')
        rows.append({'keyframe_index': index, 'timestamp': ts, 'nearest_cloud_dt_sec': dt,
                     'depth_time_safe': int(dt <= args.max_dt)})
    dts = np.asarray([row['nearest_cloud_dt_sec'] for row in rows], dtype=np.float64)
    print(f'keyframes={len(rows)} safe={int((dts <= args.max_dt).sum())} ({(dts <= args.max_dt).mean():.1%})')
    print(f'dt median={np.median(dts):.6f}s p90={np.quantile(dts, .9):.6f}s max={dts.max():.6f}s')
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


if __name__ == '__main__':
    main()
