"""C-Y2-c (plan.md §9.14, E-Y2): prior gate for Path Y-2 (monocular depth).

Checks, on the 15 annotated D-01 frames:
  (1) mono effective coverage >= 90% (DA-V2 is dense, so expected ~100%)
  (2) metric-alignment anchor gate passes on >= 80% of pooled frames
      (anchor count >= 200 AND anchor depth std >= 0.5 m, per §14.3)

Per §14.4: if a frame's alignment gate fails it is marked "inconclusive";
if >= 20% of frames fail, the whole set is "inconclusive" and NO P/R is emitted.
Writes output/stage3_eval_y2/coverage_check.json.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'scripts'))

from mono_depth_aligner import MonoDepthAligner, default_checkpoint  # noqa: E402
from scripts.multiframe_lidar_integrator import load_keyframe, intrinsics_from_keyframe  # noqa: E402

KF_DIR = str(REPO / 'output/record_run_v3/recordings/run_003/keyframes')
OUT_DIR = REPO / 'output/stage3_eval_y2'
FRAMES = [150, 160, 170, 180, 190, 200, 210, 220, 230, 240, 250, 260, 270, 280, 290]
MONO_COVERAGE_GATE = 0.90
ANCHOR_GATE_FRACTION = 0.80   # >=80% pooled frames must pass alignment gate


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    aligner = MonoDepthAligner(default_checkpoint('vits'), encoder='vits', device='cuda')
    rows = []
    for kf in FRAMES:
        k = load_keyframe(KF_DIR, kf)
        img = np.asarray(k['image'], dtype=np.uint8)
        H, W = img.shape[:2]
        fx, fy, cx, cy = intrinsics_from_keyframe(k, H, W)
        ld = np.asarray(k['lidar_depth'], dtype=np.float32)
        d_metric, info = aligner.align_frame(img, ld, fx, fy, cx, cy)
        # mono coverage = DA-V2 dense output finite fraction (independent of the
        # alignment gate; d_metric is all-inf when the gate fails, which would
        # otherwise falsely report ~0 coverage).
        mono_cov = info['mono_valid_ratio']
        rows.append({'kf': kf, 'mono_coverage': round(mono_cov, 4),
                     'anchor_count': info['anchor_count'],
                     'anchor_z_std': round(info['anchor_z_std'], 3),
                     'gate_pass': info['gate_pass'],
                     'inconclusive': info['inconclusive'],
                     'reason': info.get('reason', None)})
        print(f'kf{kf}: mono_cov={mono_cov:.3f} anchors={info["anchor_count"]} '
              f'std={info["anchor_z_std"]:.3f} gate={info["gate_pass"]} '
              f'{info.get("reason", "")}', flush=True)

    n = len(rows)
    mono_ok = all(r['mono_coverage'] >= MONO_COVERAGE_GATE for r in rows)
    n_gate = sum(1 for r in rows if r['gate_pass'])
    gate_frac = n_gate / n
    gate_ok = gate_frac >= ANCHOR_GATE_FRACTION

    out = {
        'script': 't3_coverage_check_y2',
        'date': '2026-09-01',
        'gates': {'mono_coverage_ge': MONO_COVERAGE_GATE,
                  'anchor_gate_fraction_ge': ANCHOR_GATE_FRACTION},
        'frames': rows,
        'n_frames': n,
        'n_gate_pass': n_gate,
        'gate_fraction': round(gate_frac, 4),
        'mono_coverage_all_ge_90pct': bool(mono_ok),
        'anchor_gate_ge_80pct': bool(gate_ok),
        'E_Y2_pass': bool(mono_ok and gate_ok),
        'note': ('per §14.4: mono coverage (DA-V2 dense) and metric-alignment anchor '
                 'gate (anchor>=200, std>=0.5m on single-frame sparse LiDAR). If '
                 'E-Y2 fails, whole set is inconclusive and NO P/R is emitted.'),
    }
    (OUT_DIR / 'coverage_check.json').write_text(json.dumps(out, indent=2, default=str))
    print(f'[c-y2-c] mono_all>=90%: {mono_ok}  anchor_gate_frac: {gate_frac:.0%} (need >=80%)  '
          f'E-Y2 PASS: {out["E_Y2_pass"]}', flush=True)
    print(f'[c-y2-c] wrote {OUT_DIR / "coverage_check.json"}', flush=True)
    return 0 if out['E_Y2_pass'] else 2


if __name__ == '__main__':
    sys.exit(main())
