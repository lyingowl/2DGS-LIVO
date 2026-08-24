"""T1 (plan.md §7.11.6): visual-audit material for the unaudited kf0--49 segment.

Outputs (no training involved):
  output/S1_1_static_baseline/s00_contact_sheet_kf000_031.png
  output/S1_1_static_baseline/s00_contact_sheet_kf032_049.png
  output/S1_1_static_baseline/s00_visual_audit_template.csv   (50 rows,
      label/reason left EMPTY for the user; new LiDAR gating columns filled)

New mandatory gating columns per plan.md §7.11.6 T1:
  nearest_pc_dt_s       |kf_ts - nearest recorded cloud ts|          (time gate)
  pc_union_points_32f   concatenated point total of clouds within ±0.2 s of the
                        32-frame window anchored at this row ('' when <32 kfs
                        remain); matches the W-A figure convention (390,385)
  has_lidar_depth       'lidar_depth' present in the keyframe npz    (depth gate)
  prev_kf_dt_s          gap to the previous keyframe (exposes the kf1--2 jumps)

Known boundaries that MUST accompany the material (plan.md T1):
  kf0/1/13 lack lidar_depth; kf1--2 contain 1.31 s / 3.52 s keyframe gaps;
  kf0--13 are therefore unlikely to qualify -- users should prioritise kf14--49.

residual_zscore is an AUTOMATIC auxiliary column and must never be used as a
substitute for user visual confirmation (plan.md §7.11.9).

Run: conda run -n gs_env python scripts/t1_gen_kf0_49_audit.py
"""
import csv
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'scripts'))
sys.path.insert(0, str(REPO))

import s1_2_gen_contact_sheet as base  # reuse thumbnail/pose/diff helpers

RUN_DIR = REPO / 'output/record_run_v2/recordings/run_002'
OUT_DIR = REPO / 'output/S1_1_static_baseline'
START_KF, END_KF = 0, 49
BLOCK = 32            # contact-sheet block size (= window length, layout only)
WINDOW = 32           # pc_union window length (plan.md frozen value)
MARGIN_S = 0.2        # density-gate margin (plan.md §7.11.3)


def load_cloud_index():
    ts, cnt = [], []
    for p in sorted((RUN_DIR / 'pointclouds').glob('*.npz')):
        with np.load(p, allow_pickle=False) as z:
            ts.append(float(z['ts']))
            cnt.append(int(z['count']))
    return np.array(ts), np.array(cnt)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pc_ts, pc_cnt = load_cloud_index()
    kf_ts = {}

    rows = []
    prev = None
    for i in range(START_KF, END_KF + 1):
        path = RUN_DIR / 'keyframes' / f'{i:06d}.npz'
        if not path.exists():
            print(f'  WARNING missing {path.name}, skipped')
            continue
        d = np.load(str(path), allow_pickle=True)
        ts = float(d['ts'])
        kf_ts[i] = ts
        img = d['image'] if 'image' in d else None
        pose = d['pose'] if 'pose' in d else None
        has_depth = 'lidar_depth' in d.files
        pd_m, pd_deg = base.pose_delta(prev['pose'], pose) if prev else (0.0, 0.0)
        idiff = base.image_diff(prev['image'], img) if prev else 0.0
        resid = base.compute_residual(idiff, pd_m, pd_deg)
        prev_dt = (ts - prev['ts']) if prev else ''
        nearest_dt = float(np.min(np.abs(pc_ts - ts)))
        rows.append({
            'kf_idx': i,
            'ts': round(ts, 3),
            'label': '',                      # USER fills: static/dynamic/ambiguous
            'reason': '',                     # USER fills
            'nearest_pc_dt_s': round(nearest_dt, 4),
            'pc_union_points_32f': None,      # filled below
            'has_lidar_depth': has_depth,
            'prev_kf_dt_s': round(prev_dt, 4) if prev_dt != '' else '',
            'image_diff': round(idiff, 4),
            'pose_delta_m': round(pd_m, 4),
            'pose_delta_deg': round(pd_deg, 4),
            'residual': round(resid, 4),
            'residual_zscore': 0.0,           # AUX ONLY - see module docstring
        })
        prev = {'ts': ts, 'image': img, 'pose': pose}

    # z-scores (auxiliary only) + 32-frame window union points
    res = np.array([r['residual'] for r in rows])
    mu, sd = res.mean(), res.std() + 1e-9
    idxs = [r['kf_idx'] for r in rows]
    for n, r in enumerate(rows):
        r['residual_zscore'] = round((float(res[n]) - mu) / sd, 3)
        win = idxs[n:n + WINDOW]
        if len(win) >= WINDOW:
            lo = min(kf_ts[j] for j in win) - MARGIN_S
            hi = max(kf_ts[j] for j in win) + MARGIN_S
            sel = (pc_ts >= lo) & (pc_ts <= hi)
            r['pc_union_points_32f'] = int(pc_cnt[sel].sum())
        else:
            r['pc_union_points_32f'] = ''

    fieldnames = ['kf_idx', 'ts', 'label', 'reason', 'nearest_pc_dt_s',
                  'pc_union_points_32f', 'has_lidar_depth', 'prev_kf_dt_s',
                  'image_diff', 'pose_delta_m', 'pose_delta_deg',
                  'residual', 'residual_zscore']
    csv_path = OUT_DIR / 's00_visual_audit_template.csv'
    with open(csv_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print(f'Saved {csv_path} ({len(rows)} rows)')

    # contact sheets: two blocks covering kf0--31 / kf32--49
    for start in range(START_KF, END_KF + 1, BLOCK):
        end = min(start + BLOCK - 1, END_KF)
        frames = []
        for i in range(start, end + 1):
            p = RUN_DIR / 'keyframes' / f'{i:06d}.npz'
            img = None
            if p.exists():
                with np.load(str(p), allow_pickle=True) as d:
                    img = d['image'] if 'image' in d else None
            frames.append((i, img))
        n = len(frames)
        cols = base.GRID_COLS
        grid_rows = (n + cols - 1) // cols
        cell_w, cell_h = base.THUMB_W, base.THUMB_H + base.LABEL_H
        sheet = Image.new('RGB', (cols * cell_w, grid_rows * cell_h), (30, 30, 30))
        for k, (i, img) in enumerate(frames):
            rr, cc = divmod(k, cols)
            sheet.paste(base.make_thumb(img, i), (cc * cell_w, rr * cell_h))
        out = OUT_DIR / f's00_contact_sheet_kf{start:03d}_{end:03d}.png'
        sheet.save(str(out))
        print(f'Saved {out}')

    print('Done. NOTE: label/reason intentionally EMPTY; residual_zscore is '
          'auxiliary-only; see docs/stage1/t1_user_handoff_note.md')


if __name__ == '__main__':
    main()
