"""R-B-PILOT C-PILOT-4: generate 4-panel comparison visualizations.

Panels per frame: RGB input | sparse LiDAR depth | dense completion output | error.
Output to output/rb_pilot/visualizations/kf{id:06d}_comparison.png.
Pure numpy/matplotlib (no torch/cuda), runnable with any env that has mpl.

Usage: python scripts/rb_pilot_visualize.py
"""
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
IN = REPO / 'output/rb_pilot/input_data'
OUTD = REPO / 'output/rb_pilot/output'
VIS = REPO / 'output/rb_pilot/visualizations'
FRAME_IDS = [150, 160, 170, 180, 190, 200, 210, 220, 230, 240, 250, 260, 270, 280, 290]
DEPTH_CMAP = 'viridis'
MAX_RANGE = 12.0          # colour scale clip (m); beyond reads as saturated top


def depth_to_rgb(d, vmin=0.0, vmax=MAX_RANGE):
    """Colourise a depth map (m), 0 = invalid shown as grey."""
    disp = np.where(d > 0, d, np.nan)
    return disp, vmin, vmax


def main():
    VIS.mkdir(parents=True, exist_ok=True)
    for fid in FRAME_IDS:
        rgb = np.asarray(Image.open(IN / f'kf{fid:06d}_rgb.png').convert('RGB'))
        sparse = np.load(IN / f'kf{fid:06d}_sparse.npy')
        pred = np.load(OUTD / f'kf{fid:06d}_dense.npy')
        err = np.where((sparse > 0) & (pred > 0), np.abs(pred - sparse), np.nan)
        gt_valid = sparse > 0

        fig, axes = plt.subplots(1, 4, figsize=(20, 5.2))
        axes[0].imshow(rgb)
        axes[0].set_title('RGB')
        axes[0].axis('off')

        sp_img = axes[1].imshow(sparse, cmap=DEPTH_CMAP, vmin=0, vmax=MAX_RANGE)
        axes[1].set_title(f'Sparse LiDAR (cov {gt_valid.mean():.1%})')
        axes[1].axis('off')

        axes[2].imshow(pred, cmap=DEPTH_CMAP, vmin=0, vmax=MAX_RANGE)
        axes[2].set_title('LRRU dense output (cov %.1f%%)' % ((pred > 0).mean() * 100))
        axes[2].axis('off')

        e_img = axes[3].imshow(err, cmap='hot', vmin=0, vmax=1.0)
        axes[3].set_title('|pred - gt| on LiDAR px')
        axes[3].axis('off')

        cbar = fig.colorbar(sp_img, ax=axes[1], fraction=0.046)
        cbar.set_label('depth (m)')
        fig.colorbar(e_img, ax=axes[3], fraction=0.046, label='err (m)')

        out = VIS / f'kf{fid:06d}_comparison.png'
        fig.suptitle(f'kf{fid:06d}')
        fig.tight_layout(rect=(0, 0, 1, 0.96))
        fig.savefig(out, dpi=110)
        plt.close(fig)
        print('wrote', out)


if __name__ == '__main__':
    main()
