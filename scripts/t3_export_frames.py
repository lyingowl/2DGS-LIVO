"""T3-1 (plan.md §9.5): export D-01 slice frames for user visual confirmation.

From run_003 D-01 interval (kf150-299, ~49 s), export one RGB image plus the
corresponding LiDAR-depth projection every N keyframes to
`output/stage3_annotation/frames/`.  The user reviews these images to (1) mark
frames that contain a persistently-moving object (upgrading D-01's dynamic
semantic level from U) and (2) draw 2D pixel reference masks for at least 3
frames (plan.md §9.4).  Also writes a label template CSV.

CPU-only (numpy + PIL).  RGB image is stored as-is; the depth projection is a
colormapped visualization of the per-pixel `lidar_depth` channel stored in the
replay keyframe (inf = no LiDAR support), which is what `_build_depth_dynamic_mask`
actually reads at training time.
"""
import argparse
import csv
import sys
import os
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

REPO = Path(__file__).resolve().parent.parent
KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
OUT_DIR = REPO / 'output/stage3_annotation/frames'

D01_START = 150   # plan.md §9.4 D-01 interval
D01_END = 299

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image


def load_kf(idx):
    path = KF_DIR / f"{idx:06d}.npz"
    if not path.exists():
        return None
    d = np.load(str(path), allow_pickle=True)
    return d


def depth_projection(ld):
    """Colormap the LiDAR-depth channel like the training side sees it.

    lidar_depth has inf wherever no LiDAR support exists (plan.md §9.8.3: valid
    coverage ~1.1%).  We visualize valid depth in turbo over a log scale and show
    unsupported pixels as black, so the user can directly see the depth-gate
    coverage at a glance.
    """
    valid = np.isfinite(ld) & (ld > 0.0) & (ld < 1e6)
    img = np.zeros(ld.shape + (3,), dtype=np.uint8)
    if valid.any():
        vals = ld[valid]
        vmin, vmax = float(np.percentile(vals, 1)), float(np.percentile(vals, 99))
        if vmax <= vmin:
            vmax = vmin + 1e-6
        cmap = plt.get_cmap('turbo')
        norm = np.clip((ld - vmin) / (vmax - vmin), 0.0, 1.0)
        rgb = (cmap(norm)[..., :3] * 255).astype(np.uint8)
        rgb[~valid] = 0
        img = rgb
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--step', type=int, default=10,
                    help='export every Nth keyframe in the D-01 interval')
    ap.add_argument('--start', type=int, default=D01_START)
    ap.add_argument('--end', type=int, default=D01_END)
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    indices = list(range(args.start, args.end + 1, args.step))
    print(f'[T3-1] D-01 slice kf{args.start}-{args.end}, step {args.step}: '
          f'{len(indices)} frames -> {OUT_DIR}', flush=True)

    rows = []
    for kf in indices:
        d = load_kf(kf)
        if d is None:
            print(f'  kf{kf}: MISSING', flush=True)
            continue
        image = d['image']
        ld = d['lidar_depth'].astype(np.float32)
        ts = float(d['ts'])
        lidar_valid = int((np.isfinite(ld) & (ld > 0.0) & (ld < 1e6)).sum())
        name = f'kf{kf:06d}'
        rgb_path = OUT_DIR / f'{name}_rgb.png'
        depth_path = OUT_DIR / f'{name}_depth.png'
        Image.fromarray(image).save(rgb_path)
        Image.fromarray(depth_projection(ld)).save(depth_path)
        rows.append({
            'kf': kf, 'timestamp': f'{ts:.6f}', 'lidar_valid_pixels': lidar_valid,
            'rgb_path': str(rgb_path), 'depth_path': str(depth_path),
            'contains_persistent_moving_object': '',
            'moving_object_boxes_or_mask_file': '',
            'note': '',
        })
        print(f'  kf{kf}: ts={ts:.3f} lidar_valid={lidar_valid} saved', flush=True)

    csv_path = OUT_DIR / 'stage3_annotation_template.csv'
    with open(csv_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f'[T3-1] wrote {csv_path} ({len(rows)} rows)', flush=True)
    print('[T3-1] done. User action: fill "contains_persistent_moving_object" for '
          'every row and provide a 2D reference mask for >=3 frames.', flush=True)


if __name__ == '__main__':
    main()
