"""T0/T3 tool: per-keyframe LiDAR coverage JSON for a replay recording.

Produces the coverage artefact required by plan.md §7.11.6 T0
(`run003_coverage.json`) and reused by T3 window-gate validation:

per keyframe:
  - ts                     source timestamp (s)
  - nearest_pc_dt_s        |kf_ts - nearest recorded cloud ts|
  - has_lidar_depth        'lidar_depth' present in the keyframe npz
  - pc_union_points_32f    sum of cloud counts within [window_min-0.2, window_max+0.2]
                           for the 32-frame window anchored at this keyframe
                           ('' when fewer than 32 keyframes remain).
                           NOTE: this is the concatenated point total, matching the
                           figure quoted in plan.md §7.11.1 for W-A (390,385); it is
                           NOT a deduplicated union.
summary gate ratios follow plan.md §7.11.3 (dt<=0.3 s, union>=150000, depth 100%).

CPU-only, read-only.

Run: python scripts/t0_run_coverage.py <replay_dir> <out_json> [--start N] [--max M]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

WINDOW = 32          # plan.md §7.11.2/§7.11.3 frozen window length
MARGIN_S = 0.2       # plan.md §7.11.3 density-gate margin
DT_GATE_S = 0.3      # plan.md §7.11.3 LiDAR time gate
UNION_GATE = 150000  # plan.md §7.11.3 density gate (first frozen value)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('replay_dir')
    ap.add_argument('out_json')
    ap.add_argument('--start', type=int, default=0)
    ap.add_argument('--max', type=int, default=0, dest='max_kfs')
    args = ap.parse_args()

    run = Path(args.replay_dir)
    kf_ts, kf_depth = {}, {}
    for p in sorted((run / 'keyframes').glob('*.npz')):
        idx = int(p.stem)
        if idx < args.start:
            continue
        with np.load(p, allow_pickle=False) as z:
            kf_ts[idx] = float(z['ts'])
            kf_depth[idx] = 'lidar_depth' in z.files
    pc_rows = []
    for p in sorted((run / 'pointclouds').glob('*.npz')):
        with np.load(p, allow_pickle=False) as z:
            pc_rows.append((float(z['ts']), int(z['count'])))
    pc_ts = np.array([t for t, _ in pc_rows], dtype=np.float64)
    pc_cnt = np.array([c for _, c in pc_rows], dtype=np.int64)

    if args.max_kfs > 0:
        keep = sorted(kf_ts)[:args.max_kfs]
        kf_ts = {k: kf_ts[k] for k in keep}
        kf_depth = {k: kf_depth[k] for k in keep}

    idxs = sorted(kf_ts)
    rows = []
    for n, i in enumerate(idxs):
        dt = float(np.min(np.abs(pc_ts - kf_ts[i]))) if len(pc_ts) else None
        # 32-frame window anchored at i (clipped at end of recording)
        win = idxs[n:n + WINDOW]
        if len(win) >= WINDOW:
            lo = min(kf_ts[j] for j in win) - MARGIN_S
            hi = max(kf_ts[j] for j in win) + MARGIN_S
            sel = (pc_ts >= lo) & (pc_ts <= hi)
            union_pts = int(pc_cnt[sel].sum())
        else:
            union_pts = None  # cannot form a full 32-frame window from here
        rows.append({
            'kf_idx': i,
            'ts': kf_ts[i],
            'nearest_pc_dt_s': dt,
            'has_lidar_depth': bool(kf_depth[i]),
            'pc_union_points_32f': union_pts,
        })

    dts = np.array([r['nearest_pc_dt_s'] for r in rows if r['nearest_pc_dt_s'] is not None])
    unions = [r['pc_union_points_32f'] for r in rows if r['pc_union_points_32f'] is not None]
    depths = [r['has_lidar_depth'] for r in rows]
    summary = {
        'n_keyframes': len(rows),
        'replay_dir': str(run),
        'gates': {
            'dt_le_0.3s_ratio': float((dts <= DT_GATE_S).mean()) if len(dts) else None,
            'union_ge_150k_windows': int(sum(1 for u in unions if u is not None and u >= UNION_GATE)),
            'lidar_depth_ratio': float(np.mean(depths)) if depths else None,
        },
        'constants': {'window': WINDOW, 'margin_s': MARGIN_S,
                      'dt_gate_s': DT_GATE_S, 'union_gate_points': UNION_GATE},
    }
    out = {'summary': summary, 'keyframes': rows}
    Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out_json, 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(json.dumps(summary, indent=2))
    print(f'[t0_run_coverage] wrote {args.out_json}')


if __name__ == '__main__':
    main()
