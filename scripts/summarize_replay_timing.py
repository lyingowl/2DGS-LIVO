#!/usr/bin/env python3
"""CPU-only audit of replay timing and saved LiDAR-depth coverage.

The report compares each keyframe with the nearest recorded point cloud and
keeps the recording-time depth metadata separate from the recomputed match.
It therefore catches stale depth bindings before an offline training run.
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np


def percentile(values, q):
    if not values:
        return float('nan')
    return float(np.quantile(np.asarray(values, dtype=np.float64), q))


def load_entries(replay_dir):
    with (replay_dir / 'manifest.jsonl').open(encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def read_record(path):
    with np.load(path, allow_pickle=False) as data:
        return {name: data[name] for name in data.files}


def summarize(rows, label, max_dt):
    if not rows:
        return {'scope': label, 'keyframes': 0}
    field = lambda name: [float(row[name]) for row in rows if np.isfinite(row[name])]
    nearest = field('nearest_dt_sec')
    recorded = field('recorded_depth_dt_sec')
    eligible = [row for row in rows if row['nearest_dt_sec'] <= max_dt]
    saved = [row for row in rows if row['saved_depth_valid_ratio'] > 0.0]
    usable = [row for row in rows if row['nearest_dt_sec'] <= max_dt and row['saved_depth_valid_ratio'] > 0.0]
    mismatch = [row for row in rows if np.isfinite(row['recorded_depth_dt_sec']) and
                abs(row['recorded_depth_dt_sec'] - row['nearest_dt_sec']) > 1e-3]
    return {
        'scope': label,
        'keyframes': len(rows),
        'nearest_dt_median_sec': percentile(nearest, .5),
        'nearest_dt_p90_sec': percentile(nearest, .9),
        'nearest_dt_max_sec': max(nearest) if nearest else float('nan'),
        'recorded_dt_median_sec': percentile(recorded, .5),
        'recorded_dt_p90_sec': percentile(recorded, .9),
        'within_max_dt_count': len(eligible),
        'within_max_dt_ratio': len(eligible) / len(rows),
        'saved_depth_count': len(saved),
        'saved_depth_ratio': len(saved) / len(rows),
        'saved_depth_valid_ratio_median': percentile([r['saved_depth_valid_ratio'] for r in saved], .5),
        'saved_depth_valid_ratio_p90': percentile([r['saved_depth_valid_ratio'] for r in saved], .9),
        'usable_depth_count': len(usable),
        'usable_depth_ratio': len(usable) / len(rows),
        'recorded_vs_nearest_mismatch_count': len(mismatch),
    }


def timestamp_quality(timestamps):
    timestamps = np.asarray(timestamps, dtype=np.float64)
    timestamps = timestamps[np.isfinite(timestamps)]
    if len(timestamps) < 2:
        return {'timestamp_count': int(len(timestamps)), 'timestamp_nonmonotonic_steps': 0,
                'timestamp_gap_median_sec': float('nan'), 'timestamp_gap_p90_sec': float('nan'),
                'timestamp_gap_max_sec': float('nan')}
    gaps = np.diff(timestamps)
    return {'timestamp_count': int(len(timestamps)),
            'timestamp_nonmonotonic_steps': int((gaps < 0.0).sum()),
            'timestamp_gap_median_sec': percentile(gaps.tolist(), .5),
            'timestamp_gap_p90_sec': percentile(gaps.tolist(), .9),
            'timestamp_gap_max_sec': float(gaps.max())}


def audit(replay_dir, window_start, window_end, max_dt):
    entries = load_entries(replay_dir)
    grouped = {'keyframe': [], 'pointcloud': []}
    for entry in entries:
        if entry.get('type') in grouped:
            grouped[entry['type']].append(entry)

    cloud_rows = []
    for entry in grouped['pointcloud']:
        path = replay_dir / entry['path']
        if not path.exists():
            continue
        record = read_record(path)
        ts = float(record.get('ts', np.nan))
        cloud_rows.append((int(entry.get('idx', -1)), ts, path))
    cloud_ts = np.asarray([row[1] for row in cloud_rows], dtype=np.float64)
    # Unix ROS timestamps must be present before a nearest-time comparison is
    # meaningful.  Older recordings saved the default zero timestamp.
    valid_cloud_times = np.isfinite(cloud_ts) & (cloud_ts > 1e9)
    timing_usable = bool(valid_cloud_times.any())

    rows = []
    for entry in grouped['keyframe']:
        path = replay_dir / entry['path']
        if not path.exists():
            continue
        record = read_record(path)
        ts = float(record.get('ts', np.nan))
        if np.isfinite(ts) and timing_usable:
            nearest_pos = int(np.argmin(np.abs(cloud_ts[valid_cloud_times] - ts)))
            nearest_pos = int(np.flatnonzero(valid_cloud_times)[nearest_pos])
            nearest_idx, nearest_ts, _ = cloud_rows[nearest_pos]
            nearest_dt = abs(nearest_ts - ts)
        else:
            nearest_idx, nearest_ts, nearest_dt = -1, np.nan, np.inf
        depth = record.get('lidar_depth')
        if depth is None:
            valid_ratio = 0.0
            valid_px = 0
        else:
            depth = np.asarray(depth)
            valid = np.isfinite(depth) & (depth > 0.0) & (depth < 1e6)
            valid_px = int(valid.sum())
            valid_ratio = float(valid.mean())
        rows.append({
            'keyframe_idx': int(entry.get('idx', -1)),
            'keyframe_ts': ts,
            'nearest_cloud_idx': nearest_idx,
            'nearest_cloud_ts': nearest_ts,
            'nearest_dt_sec': nearest_dt,
            'recorded_depth_dt_sec': float(record.get('lidar_depth_dt', np.nan)),
            'recorded_depth_cloud_ts': float(record.get('lidar_cloud_ts', np.nan)),
            'saved_depth_valid_px': valid_px,
            'saved_depth_valid_ratio': valid_ratio,
            'depth_within_max_dt': int(nearest_dt <= max_dt and valid_px > 0),
        })

    window = [row for row in rows if window_start <= row['keyframe_idx'] <= window_end]
    summary = [summarize(rows, 'all_keyframes', max_dt),
               summarize(window, f'keyframes_{window_start}_{window_end}', max_dt)]
    quality = {
        'keyframe': timestamp_quality([row['keyframe_ts'] for row in rows]),
        'pointcloud': timestamp_quality(cloud_ts[valid_cloud_times]),
    }
    return rows, summary, len(grouped['keyframe']), len(cloud_rows), timing_usable, quality


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('replay_dirs', nargs='+', type=Path)
    parser.add_argument('--out-dir', type=Path, default=Path('output/replay_timing_audit'))
    parser.add_argument('--window-start', type=int, default=22)
    parser.add_argument('--window-end', type=int, default=26)
    parser.add_argument('--max-dt', type=float, default=0.1)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for replay_dir in args.replay_dirs:
        rows, summary, manifest_kf, cloud_count, timing_usable, quality = audit(
            replay_dir, args.window_start, args.window_end, args.max_dt)
        name = replay_dir.name
        with (args.out_dir / f'{name}_keyframes.csv').open('w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else [])
            if rows:
                writer.writeheader()
                writer.writerows(rows)
        with (args.out_dir / f'{name}_summary.csv').open('w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(summary[0]))
            writer.writeheader()
            writer.writerows(summary)
        print(f'{name}: manifest_keyframes={manifest_kf} readable_clouds={cloud_count} '
              f'cloud_timestamps_usable={timing_usable}')
        for stream, stream_quality in quality.items():
            print('  {stream}: n={timestamp_count}, nonmonotonic={timestamp_nonmonotonic_steps}, '
                  'gap median/p90/max={timestamp_gap_median_sec:.6f}/'
                  '{timestamp_gap_p90_sec:.6f}/{timestamp_gap_max_sec:.6f}s'.format(
                      stream=stream, **stream_quality))
        for row in summary:
            print('  {scope}: kf={keyframes}, dt median/p90/max={nearest_dt_median_sec:.6f}/'
                  '{nearest_dt_p90_sec:.6f}/{nearest_dt_max_sec:.6f}s, within_{max_dt:.3f}s='
                  '{within_max_dt_count}/{keyframes}, saved_depth={saved_depth_count}/{keyframes}, '
                  'usable_depth={usable_depth_count}/{keyframes} ({usable_depth_ratio:.1%}), '
                  'depth_valid_median={saved_depth_valid_ratio_median:.3%}, metadata_mismatch='
                  '{recorded_vs_nearest_mismatch_count}'.format(max_dt=args.max_dt, **row))


if __name__ == '__main__':
    main()
