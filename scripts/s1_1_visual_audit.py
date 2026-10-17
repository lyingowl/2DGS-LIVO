"""S1.1 task 1: visual audit of kf 50-149 (S-01 candidate range).

Generates a contact sheet (10x10 grid) and s01_visual_audit.csv with per-frame
automated labels (static / dynamic / ambiguous) and supporting signal values.

Labeling logic uses two motion signals:
  image_diff: mean-absolute per-pixel diff from previous frame (normalized 0-255)
  pose_delta_m: camera translation distance from previous frame (metres)
  norm_ratio: image_diff / max(pose_delta_m, 0.01)  — diff unexplained by camera motion

Thresholds (conservative; flag more as ambiguous rather than fewer):
  norm_ratio > HIGH_RATIO_THRESH  →  "dynamic"
  norm_ratio > LOW_RATIO_THRESH   →  "ambiguous"
  otherwise                       →  "static"

The contact sheet overlays the label in the top-left corner of each thumbnail
so a human reviewer can cross-check.

Usage:
    conda run -n gs_env python scripts/s1_1_visual_audit.py \
        --kf_dir output/record_run_v2/recordings/run_002/keyframes \
        --out_dir output/S1_1_static_baseline \
        --start_kf 50 --end_kf 149
"""
import argparse
import csv
import json
import os
import sys

import numpy as np

DYNAMIC_ZSCORE_THRESH = 2.5
AMBIGUOUS_ZSCORE_THRESH = 1.5

THUMB_W, THUMB_H = 160, 120
GRID_COLS = 10


def load_kf(kf_dir, idx):
    path = os.path.join(kf_dir, f'{idx:06d}.npz')
    d = np.load(path, allow_pickle=True)
    return {
        'image': d['image'],          # (H, W, 3) uint8
        'pose': d['pose'],             # (4, 4)
        'ts': float(d['ts']),
    }


def pose_delta(p1, p2):
    """Translation distance and rotation angle between two 4x4 poses."""
    dt = np.linalg.norm(p2[:3, 3] - p1[:3, 3])
    R = p1[:3, :3].T @ p2[:3, :3]
    cos_val = np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0)
    dr_deg = np.degrees(np.arccos(cos_val))
    return float(dt), float(dr_deg)


def resize_nearest(img, w, h):
    sy = np.linspace(0, img.shape[0] - 1, h).astype(int)
    sx = np.linspace(0, img.shape[1] - 1, w).astype(int)
    return img[np.ix_(sy, sx)]


def draw_label_text(thumb, label):
    """Stamp a 1-char colored indicator in the top-left 8x8 block."""
    colors = {'S': (0, 200, 0), 'D': (220, 30, 30), 'A': (220, 160, 0)}
    c = label[0].upper()
    color = colors.get(c, (128, 128, 128))
    thumb[:8, :8] = color
    return thumb


def build_contact_sheet(thumbs, labels, cols):
    rows = (len(thumbs) + cols - 1) // cols
    h, w = thumbs[0].shape[:2]
    sheet = np.zeros((rows * h, cols * w, 3), dtype=np.uint8)
    for i, (thumb, label) in enumerate(zip(thumbs, labels)):
        r, c = divmod(i, cols)
        t = draw_label_text(thumb.copy(), label)
        sheet[r*h:(r+1)*h, c*w:(c+1)*w] = t
    return sheet


def save_png(arr, path):
    try:
        from PIL import Image
        Image.fromarray(arr).save(path)
        return True
    except ImportError:
        pass
    try:
        import cv2
        cv2.imwrite(path, cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))
        return True
    except ImportError:
        pass
    # fallback: write PPM
    ppm_path = path.replace('.png', '.ppm')
    with open(ppm_path, 'wb') as f:
        h, w = arr.shape[:2]
        f.write(f'P6\n{w} {h}\n255\n'.encode())
        f.write(arr.astype(np.uint8).tobytes())
    print(f'[audit] PIL/cv2 not available; wrote {ppm_path} instead of PNG')
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--kf_dir', default='output/record_run_v2/recordings/run_002/keyframes')
    ap.add_argument('--out_dir', default='output/S1_1_static_baseline')
    ap.add_argument('--start_kf', type=int, default=50)
    ap.add_argument('--end_kf', type=int, default=149)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)

    indices = list(range(args.start_kf, args.end_kf + 1))
    print(f'[audit] loading {len(indices)} keyframes from {args.kf_dir}')

    frames = []
    for idx in indices:
        frames.append(load_kf(args.kf_dir, idx))

    # First pass: compute per-frame signals
    raw = []
    thumbs = []
    for i, (idx, frm) in enumerate(zip(indices, frames)):
        img = frm['image']
        thumbs.append(resize_nearest(img, THUMB_W, THUMB_H))
        if i == 0:
            raw.append((idx, frm['ts'], 0.0, 0.0, 0.0))
        else:
            prev = frames[i - 1]
            diff_arr = np.abs(img.astype(float) - prev['image'].astype(float))
            image_diff = float(diff_arr.mean())
            pose_dt, pose_dr = pose_delta(prev['pose'], frm['pose'])
            raw.append((idx, frm['ts'], image_diff, pose_dt, pose_dr))

    # Fit linear baseline: expected image_diff = a * pose_delta_m + b
    # Use frames i>0 only (i=0 has zero diff by definition)
    fit_diffs = np.array([r[2] for r in raw[1:]])
    fit_deltas = np.array([r[3] for r in raw[1:]])
    # least-squares fit
    A = np.column_stack([fit_deltas, np.ones_like(fit_deltas)])
    coeffs, _, _, _ = np.linalg.lstsq(A, fit_diffs, rcond=None)
    a_coeff, b_coeff = float(coeffs[0]), float(coeffs[1])

    residuals = fit_diffs - (a_coeff * fit_deltas + b_coeff)
    res_mean = float(residuals.mean())
    res_std = float(residuals.std()) if residuals.std() > 1e-6 else 1.0

    rows = []
    labels = []
    for i, (idx, ts, image_diff, pose_dt, pose_dr) in enumerate(raw):
        if i == 0:
            residual = 0.0
            zscore = 0.0
            label = 'static'
            reason = 'first frame; no diff reference'
        else:
            residual = image_diff - (a_coeff * pose_dt + b_coeff)
            zscore = (residual - res_mean) / res_std
            if zscore > DYNAMIC_ZSCORE_THRESH:
                label = 'dynamic'
                reason = f'residual_zscore={zscore:.2f}>{DYNAMIC_ZSCORE_THRESH}: image change exceeds camera-motion baseline'
            elif zscore > AMBIGUOUS_ZSCORE_THRESH:
                label = 'ambiguous'
                reason = f'residual_zscore={zscore:.2f}>{AMBIGUOUS_ZSCORE_THRESH}: mildly elevated above camera-motion baseline'
            else:
                label = 'static'
                reason = f'residual_zscore={zscore:.2f}<={AMBIGUOUS_ZSCORE_THRESH}: consistent with camera motion'

        labels.append(label)
        rows.append({
            'kf_idx': idx,
            'ts': f'{ts:.3f}',
            'label': label,
            'image_diff': f'{image_diff:.4f}',
            'pose_delta_m': f'{pose_dt:.4f}',
            'pose_delta_deg': f'{pose_dr:.4f}',
            'residual': f'{residual:.4f}',
            'residual_zscore': f'{zscore:.3f}',
            'reason': reason,
        })

    csv_path = os.path.join(args.out_dir, 's01_visual_audit.csv')
    fieldnames = ['kf_idx', 'ts', 'label', 'image_diff', 'pose_delta_m',
                  'pose_delta_deg', 'residual', 'residual_zscore', 'reason']
    with open(csv_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    sheet = build_contact_sheet(thumbs, labels, GRID_COLS)
    sheet_path = os.path.join(args.out_dir, 's01_contact_sheet.png')
    save_png(sheet, sheet_path)

    counts = {}
    for label in labels:
        counts[label] = counts.get(label, 0) + 1
    print(f'[audit] label counts: {counts}')

    windows = {'W1': (50, 81), 'W2': (82, 113), 'W3': (114, 145)}
    window_summary = {}
    for wname, (ws, we) in windows.items():
        w_labels = [r['label'] for r in rows if ws <= int(r['kf_idx']) <= we]
        w_counts = {}
        for l in w_labels:
            w_counts[l] = w_counts.get(l, 0) + 1
        has_dynamic = w_counts.get('dynamic', 0) > 0
        window_summary[wname] = {
            'start_kf': ws, 'end_kf': we,
            'label_counts': w_counts,
            'has_dynamic': has_dynamic,
            'eligible_for_training': not has_dynamic,
        }
        status = 'INELIGIBLE (dynamic frames present)' if has_dynamic else 'eligible'
        print(f'[audit] {wname} kf{ws}-{we}: {w_counts} → {status}')

    summary = {
        'start_kf': args.start_kf,
        'end_kf': args.end_kf,
        'total_frames': len(indices),
        'label_counts': counts,
        'thresholds': {'dynamic_zscore': DYNAMIC_ZSCORE_THRESH, 'ambiguous_zscore': AMBIGUOUS_ZSCORE_THRESH,
                       'linear_fit_a': a_coeff, 'linear_fit_b': b_coeff,
                       'residual_mean': res_mean, 'residual_std': res_std},
        'windows': window_summary,
        'contact_sheet': sheet_path,
        'csv': csv_path,
        'note': (
            'Labels derived from image_diff/pose_delta_m ratio. '
            'Verify contact sheet visually; override individual rows if needed. '
            'Any window with dynamic label must not be trained this round.'
        ),
    }
    summary_path = os.path.join(args.out_dir, 's01_visual_audit_summary.json')
    with open(summary_path, 'w') as f:
        json.dump(summary, f, indent=2)

    print(f'[audit] CSV: {csv_path}')
    print(f'[audit] contact sheet: {sheet_path}')
    print(f'[audit] summary: {summary_path}')


if __name__ == '__main__':
    main()
