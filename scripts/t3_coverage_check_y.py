"""C-Y3 (plan.md §9.13, E-Y1): prior coverage gate for Path-Y.

Runs the multiframe LiDAR integration on the 5 required representative D-01
frames (kf150/175/200/250/299) and records the effective-pixel coverage ratio.
Per plan §13.3: coverage must be >= 20% on every representative frame BEFORE a
full S3-Y1 training is allowed.  Writes output/stage3_eval_y/coverage_check.json.

CPU-only.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'scripts'))

from scripts.multiframe_lidar_integrator import (  # noqa: E402
    MultiFrameLiDARIntegrator, load_keyframe, intrinsics_from_keyframe,
)

REPLAY = str(REPO / 'output/record_run_v3/recordings/run_003')
KF_DIR = os.path.join(REPLAY, 'keyframes')
OUT_DIR = REPO / 'output/stage3_eval_y'
REP_FRAMES = [150, 175, 200, 250, 299]   # plan §13.3 E-Y1
GATE = 0.20


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    integrator = MultiFrameLiDARIntegrator(REPLAY, window_sec=3.0, max_depth_m=15.0)
    rows = []
    for kf in REP_FRAMES:
        k = load_keyframe(KF_DIR, kf)
        H, W = np.asarray(k['image']).shape[:2]
        fx, fy, cx, cy = intrinsics_from_keyframe(k, H, W)
        cov, n_clouds, n_pts = integrator.coverage_ratio(
            float(k['ts']), np.asarray(k['pose'], dtype=np.float32),
            fx, fy, cx, cy, H, W)
        rows.append({'kf': kf, 'ts': float(k['ts']), 'coverage': round(cov, 4),
                     'n_clouds': n_clouds, 'n_points_projected': n_pts,
                     'gate_20pct': cov >= GATE})
        print(f'kf{kf}: coverage={cov:.3f} clouds={n_clouds} pts={n_pts} '
              f'gate_20pct={cov >= GATE}', flush=True)

    all_pass = all(r['gate_20pct'] for r in rows)
    out = {
        'script': 't3_coverage_check_y',
        'date': '2026-09-01',
        'replay': REPLAY,
        'integration': {'window_sec': 3.0, 'max_depth_m': 15.0},
        'gate_coverage_ge_20pct': GATE,
        'frames': rows,
        'all_frames_pass_gate': bool(all_pass),
        'note': ('coverage is multi-frame time-window integrated equivalent '
                 'coverage, NOT single-frame LiDAR sensor coverage (plan §13.4)'),
    }
    (OUT_DIR / 'coverage_check.json').write_text(json.dumps(out, indent=2, default=str))
    print(f'[c-y3] wrote {OUT_DIR / "coverage_check.json"}')
    print(f'[c-y3] ALL >= 20%: {all_pass}')
    return 0 if all_pass else 2


if __name__ == '__main__':
    sys.exit(main())
