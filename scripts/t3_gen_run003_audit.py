"""T3 follow-up: visual-audit material for run_003 (plan.md T2/T3).

run_003 keyframe indices are NOT aligned with run_002; labels must not be reused.
label/reason left EMPTY. residual_zscore is auxiliary only.

Run: conda run -n gs_env python -u scripts/t3_gen_run003_audit.py
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'scripts'))
import s1_2_gen_contact_sheet as base

RUN_DIR = REPO / 'output/record_run_v3/recordings/run_003'
OUT_DIR = REPO / 'output/S1_1_static_baseline'
COV = REPO / 'output/S1_1_static_baseline/run003_coverage.json'
BLOCK = 32
WINDOW = 32
MARGIN_S = 0.2


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cov = {r['kf_idx']: r for r in json.loads(COV.read_text())['keyframes']}
    kf_dir = RUN_DIR / 'keyframes'
    idxs = sorted(int(p.stem) for p in kf_dir.glob('*.npz'))
    rows, prev, residuals = [], None, []
    for i in idxs:
        d = np.load(str(kf_dir / f'{i:06d}.npz'), allow_pickle=True)
        ts = float(d['ts'])
        img = d['image'] if 'image' in d else None
        pose = d['pose'] if 'pose' in d else None
        pd_m, pd_deg = base.pose_delta(prev['pose'], pose) if prev else (0.0, 0.0)
        idiff = base.image_diff(prev['image'], img) if prev else 0.0
        resid = base.compute_residual(idiff, pd_m, pd_deg)
        residuals.append(resid)
        c = cov.get(i, {})
        rows.append({
            'kf_idx': i,
            'ts': round(ts, 3),
            'label': '',
            'reason': '',
            'nearest_pc_dt_s': round(float(c.get('nearest_pc_dt_s') or 0), 4),
            'pc_union_points_32f': c.get('pc_union_points_32f') if c.get('pc_union_points_32f') is not None else '',
            'has_lidar_depth': bool(c.get('has_lidar_depth', 'lidar_depth' in d.files)),
            'prev_kf_dt_s': round(ts - prev['ts'], 4) if prev else '',
            'image_diff': round(idiff, 4),
            'pose_delta_m': round(pd_m, 4),
            'pose_delta_deg': round(pd_deg, 4),
            'residual': round(resid, 4),
            'residual_zscore': 0.0,
        })
        prev = {'ts': ts, 'image': img, 'pose': pose}

    res = np.array(residuals, dtype=np.float64)
    mu, sd = res.mean(), res.std() + 1e-9
    for i, r in enumerate(rows):
        r['residual_zscore'] = round((residuals[i] - mu) / sd, 3)

    csv_path = OUT_DIR / 's03_visual_audit_template.csv'
    fields = ['kf_idx', 'ts', 'label', 'reason', 'nearest_pc_dt_s',
              'pc_union_points_32f', 'has_lidar_depth', 'prev_kf_dt_s',
              'image_diff', 'pose_delta_m', 'pose_delta_deg',
              'residual', 'residual_zscore']
    with open(csv_path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f'Saved {csv_path} ({len(rows)} rows)', flush=True)

    for start in range(0, len(idxs), BLOCK):
        block = idxs[start:start + BLOCK]
        frames = []
        for i in block:
            p = kf_dir / f'{i:06d}.npz'
            img = None
            with np.load(str(p), allow_pickle=True) as d:
                img = d['image'] if 'image' in d else None
            frames.append((i, img))
        n, cols = len(frames), base.GRID_COLS
        grid_rows = (n + cols - 1) // cols
        cell_w, cell_h = base.THUMB_W, base.THUMB_H + base.LABEL_H
        sheet = Image.new('RGB', (cols * cell_w, grid_rows * cell_h), (30, 30, 30))
        for k, (i, img) in enumerate(frames):
            rr, cc = divmod(k, cols)
            sheet.paste(base.make_thumb(img, i), (cc * cell_w, rr * cell_h))
        out = OUT_DIR / f's03_contact_sheet_kf{block[0]:03d}_{block[-1]:03d}.png'
        sheet.save(str(out))
        print(f'Saved {out}', flush=True)
    print('Done. label/reason EMPTY; residual_zscore auxiliary only.', flush=True)


if __name__ == '__main__':
    main()
