"""T0 diagnostic: characterise the run_002 pointcloud-stream truncation.

Reads run_002 keyframes + pointclouds (ts / count / mtime) and prints a
factual timeline so each truncation hypothesis in plan.md §7.11.6 T0 can be
checked against evidence:

  H1  PointCloudProvider._ingest_loop min_new_points pre-filter drops clouds
      before save_pointcloud  -> signature: recorded clouds never below
      min_new_points; gaps whenever live counts fall under threshold.
  H2  ros_bridge.pc_callback silent drop when pointcloud_queue full
      -> signature: drops concentrated at ingest bursts, no log.
  H3  FAST-LIVO2 stopped publishing /cloud_registered
      -> signature: gap in source ts with nothing recoverable afterwards.
  H4  Recorder-thread exception swallowed by logwarn_throttle
      -> signature: manifest/npz write errors in ROS logs.

CPU-only, read-only. Exit code 0 always (diagnostic, not a gate).
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

RUN_DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else \
    Path('output/record_run_v2/recordings/run_002')
OUT_JSON = Path(sys.argv[2]) if len(sys.argv) > 2 else \
    Path('output/S1_1_static_baseline/t0_truncation_analysis.json')

MIN_NEW_POINTS_DEFAULT = 100  # PointCloudProvider default used by train_slam.py


def load_series(subdir):
    d = RUN_DIR / subdir
    rows = []
    for p in sorted(d.glob('*.npz')):
        st = p.stat()
        with np.load(p, allow_pickle=False) as z:
            ts = float(z['ts'])
            count = int(z['count']) if 'count' in z.files else -1
        rows.append({'idx': int(p.stem), 'ts': ts, 'count': count,
                     'mtime': st.st_mtime})
    return rows


def main():
    pcs = load_series('pointclouds')
    kfs = load_series('keyframes')
    pc_ts = np.array([r['ts'] for r in pcs], dtype=np.float64)
    kf_ts = np.array([r['ts'] for r in kfs], dtype=np.float64)
    pc_count = np.array([r['count'] for r in pcs], dtype=np.int64)
    pc_mtime = np.array([r['mtime'] for r in pcs], dtype=np.float64)
    kf_mtime = np.array([r['mtime'] for r in kfs], dtype=np.float64)

    t0_pc = pc_ts[0]
    t0_kf = kf_ts[0]
    rel_pc = pc_ts - t0_pc
    rel_kf = kf_ts - min(t0_pc, t0_kf)

    dt = np.diff(pc_ts)
    report = {
        'run_dir': str(RUN_DIR),
        'n_pointclouds': len(pcs),
        'n_keyframes': len(kfs),
        'pc_rel_start': 0.0,
        'pc_rel_end': float(rel_pc[-1]),
        'kf_rel_end': float(rel_kf[-1]),
        'wall_span_pc_mtime_s': float(pc_mtime[-1] - pc_mtime[0]),
        'wall_span_kf_mtime_s': float(kf_mtime[-1] - kf_mtime[0]),
        'last_pc_mtime_minus_last_kf_mtime_s': float(pc_mtime[-1] - kf_mtime[-1]),
        'first_pc_wall_to_first_kf_wall_s': float(kf_mtime[0] - pc_mtime[0]),
        'pc_count_min': int(pc_count.min()),
        'pc_count_median': float(np.median(pc_count)),
        'pc_count_last100_median': float(np.median(pc_count[-100:])),
        'n_clouds_below_min_new_points': int((pc_count < MIN_NEW_POINTS_DEFAULT).sum()),
        'min_new_points_threshold': MIN_NEW_POINTS_DEFAULT,
    }

    # gaps between consecutive clouds, largest first
    order = np.argsort(dt)[::-1]
    top_gaps = []
    for i in order[:12]:
        top_gaps.append({
            'after_cloud_idx': int(i),
            'gap_s': float(dt[i]),
            'rel_t_before': float(rel_pc[i]),
            'rel_t_after': float(rel_pc[i + 1]),
            'count_before': int(pc_count[i]),
            'count_after': int(pc_count[i + 1]),
        })
    report['top_intercloud_gaps'] = top_gaps

    # gap histogram: how much idle time sits where
    bins = [0, 0.05, 0.1, 0.2, 0.5, 1.0, 5.0, 30.0]
    hist, _ = np.histogram(dt, bins=bins)
    report['intercloud_dt_hist'] = {
        f'{bins[k]:g}-{bins[k+1]:g}s': int(hist[k]) for k in range(len(hist))}
    report['intercloud_dt_p50_p95_max'] = [
        float(np.percentile(dt, 50)), float(np.percentile(dt, 95)), float(dt.max())]

    # per-keyframe nearest-cloud dt over time (the LiDAR time-gate quantity)
    nearest = np.min(np.abs(kf_ts[:, None] - pc_ts[None, :]), axis=1) \
        if len(kfs) and len(pcs) else np.array([])
    # memory-safe chunked version for large arrays
    if len(kfs) * len(pcs) > 5e7:
        nearest = np.empty(len(kfs))
        for a in range(0, len(kfs), 64):
            b = min(a + 64, len(kfs))
            nearest[a:b] = np.min(np.abs(kf_ts[a:b, None] - pc_ts[None, :]), axis=1)
    report['kf_nearest_pc_dt_le_0.3s'] = int((nearest <= 0.3).sum())
    report['kf_nearest_pc_dt_gt_0.3s'] = int((nearest > 0.3).sum())
    last_ok = int(np.max(np.where(nearest <= 0.3)[0])) if (nearest <= 0.3).any() else -1
    report['last_kf_idx_with_pc_within_0.3s'] = last_ok
    report['last_kf_rel_t_with_pc_within_0.3s'] = float(rel_kf[last_ok]) if last_ok >= 0 else None

    # backlog evidence: write-time lag (mtime of file N minus ts of cloud N),
    # monotonic queue drain => lag grows when producer outpaces consumer
    lag = pc_mtime - pc_ts
    report['write_lag_pc_s_p50_p95_max'] = [float(np.percentile(lag, 50)),
                                            float(np.percentile(lag, 95)),
                                            float(lag.max())]
    lag_kf = kf_mtime - kf_ts
    report['write_lag_kf_s_p50_p95_max'] = [float(np.percentile(lag_kf, 50)),
                                            float(np.percentile(lag_kf, 95)),
                                            float(lag_kf.max())]

    # count trajectory in 20 equal segments of the cloud stream
    seg = np.array_split(pc_count, 20)
    report['count_by_segment'] = [float(np.median(s)) for s in seg]

    print(json.dumps(report, indent=2, ensure_ascii=False))
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f'[t0_truncation_analysis] wrote {OUT_JSON}')


if __name__ == '__main__':
    main()
