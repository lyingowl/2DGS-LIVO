"""
Generate contact sheet and audit CSV for kf150–525 (plan.md §7.9 task 1).
Produces:
  output/S1_1_static_baseline/s02_contact_sheet_kf{start}_{end}.png  (one per 32-frame block)
  output/S1_1_static_baseline/s02_visual_audit_template.csv
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import glob
import csv
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

KF_DIR = Path("output/record_run_v2/recordings/run_002/keyframes")
OUT_DIR = Path("output/S1_1_static_baseline")
OUT_DIR.mkdir(parents=True, exist_ok=True)

START_KF = 150
END_KF = 525
BLOCK_SIZE = 32
GRID_COLS = 8
THUMB_W = 120
THUMB_H = 90
LABEL_H = 18
FONT_SIZE = 12


def load_kf(idx):
    path = KF_DIR / f"{idx:06d}.npz"
    if not path.exists():
        return None
    d = np.load(str(path), allow_pickle=True)
    result = {}
    result['image'] = d['image'] if 'image' in d else None
    result['ts'] = float(d['ts']) if 'ts' in d else 0.0
    result['pose'] = d['pose'] if 'pose' in d else None
    return result


def pose_delta(p1, p2):
    if p1 is None or p2 is None:
        return 0.0, 0.0
    t1 = p1[:3, 3]
    t2 = p2[:3, 3]
    trans = float(np.linalg.norm(t2 - t1))
    R_rel = p1[:3, :3].T @ p2[:3, :3]
    trace = np.clip((np.trace(R_rel) - 1) / 2, -1, 1)
    rot_deg = float(np.degrees(np.arccos(trace)))
    return trans, rot_deg


def image_diff(img1, img2):
    if img1 is None or img2 is None:
        return 0.0
    a = img1.astype(np.float32)
    b = img2.astype(np.float32)
    return float(np.mean(np.abs(a - b)))


def make_thumb(img_array, kf_idx, cell_w=THUMB_W, cell_h=THUMB_H, label_h=LABEL_H):
    cell = Image.new("RGB", (cell_w, cell_h + label_h), (40, 40, 40))
    if img_array is not None:
        try:
            img = Image.fromarray(img_array.astype(np.uint8))
            img = img.resize((cell_w, cell_h), Image.LANCZOS)
            cell.paste(img, (0, 0))
        except Exception:
            pass
    draw = ImageDraw.Draw(cell)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", FONT_SIZE)
    except Exception:
        font = ImageFont.load_default()
    draw.rectangle([0, cell_h, cell_w, cell_h + label_h], fill=(20, 20, 20))
    draw.text((2, cell_h + 2), f"kf{kf_idx}", fill=(220, 220, 100), font=font)
    return cell


def make_contact_sheet(frames, block_start, block_end):
    n = len(frames)
    cols = GRID_COLS
    rows = (n + cols - 1) // cols
    cell_w = THUMB_W
    cell_h = THUMB_H + LABEL_H
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (30, 30, 30))
    for i, (kf_idx, img) in enumerate(frames):
        thumb = make_thumb(img, kf_idx)
        r, c = divmod(i, cols)
        sheet.paste(thumb, (c * cell_w, r * cell_h))
    out_path = OUT_DIR / f"s02_contact_sheet_kf{block_start:03d}_{block_end:03d}.png"
    sheet.save(str(out_path))
    print(f"  Saved {out_path}")


def compute_residual(img_diff_val, pd_m, pd_deg):
    # Simple proxy: image diff minus pose-motion-explained component
    motion_proxy = pd_m * 80 + pd_deg * 0.5
    return img_diff_val - motion_proxy


def main():
    kf_indices = list(range(START_KF, END_KF + 1))
    print(f"Processing kf{START_KF}–{END_KF} ({len(kf_indices)} frames)...")

    rows = []
    prev_data = None

    residuals = []

    for kf_idx in kf_indices:
        data = load_kf(kf_idx)
        if data is None:
            print(f"  WARNING: missing kf{kf_idx:06d}.npz, skipping")
            continue

        ts = data['ts']
        img = data['image']
        pose = data['pose']

        if prev_data is None:
            idiff = 0.0
            pd_m = 0.0
            pd_deg = 0.0
        else:
            idiff = image_diff(prev_data['image'], img)
            pd_m, pd_deg = pose_delta(prev_data['pose'], pose)

        resid = compute_residual(idiff, pd_m, pd_deg)
        residuals.append(resid)

        rows.append({
            'kf_idx': kf_idx,
            'ts': round(ts, 3),
            'label': '',
            'image_diff': round(idiff, 4),
            'pose_delta_m': round(pd_m, 4),
            'pose_delta_deg': round(pd_deg, 4),
            'residual': round(resid, 4),
            'residual_zscore': 0.0,
            'reason': '',
        })
        prev_data = data

    # Compute z-scores for residual
    if len(residuals) > 1:
        res_arr = np.array(residuals, dtype=np.float64)
        mu = np.mean(res_arr)
        sd = np.std(res_arr) + 1e-9
        for i, row in enumerate(rows):
            row['residual_zscore'] = round((residuals[i] - mu) / sd, 3)

    # Write CSV
    csv_path = OUT_DIR / "s02_visual_audit_template.csv"
    fieldnames = ['kf_idx', 'ts', 'label', 'image_diff', 'pose_delta_m', 'pose_delta_deg',
                  'residual', 'residual_zscore', 'reason']
    with open(str(csv_path), 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved CSV: {csv_path} ({len(rows)} rows)")

    # Generate contact sheets per block
    # Load images for each block
    block_frames = []
    block_start = None
    for row in rows:
        kf_idx = row['kf_idx']
        if block_start is None:
            block_start = kf_idx
        data = load_kf(kf_idx)
        img = data['image'] if data else None
        block_frames.append((kf_idx, img))
        if len(block_frames) == BLOCK_SIZE:
            block_end = kf_idx
            make_contact_sheet(block_frames, block_start, block_end)
            block_frames = []
            block_start = None

    # Remainder
    if block_frames:
        block_end = block_frames[-1][0]
        make_contact_sheet(block_frames, block_start, block_end)

    print(f"\nDone. {len(rows)} frames processed.")
    print(f"Contact sheets: {OUT_DIR}/s02_contact_sheet_kf*.png")
    print(f"CSV template:   {csv_path}")


if __name__ == "__main__":
    main()
