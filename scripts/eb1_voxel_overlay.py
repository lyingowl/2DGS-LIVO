"""E-B1 C-B1-4: voxel projection overlays on the 15 annotated frames.

Splats the confirmed high-hit voxels of a voxel map back into each annotated
frame's 2D pixel space (same projection as t4_eval_voxel_pr.project_voxels_to_frame)
and saves a RGB overlay PNG per frame.

CPU-only.  Usage:
  python scripts/eb1_voxel_overlay.py \
      --voxel_map output/eb1/C-B1-4_voxel_map.pkl \
      --overlay_dir output/eb1/visualizations
"""
import argparse
import pickle
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from t4_eval_voxel_pr import project_voxels_to_frame, load_keyframe_record  # noqa: E402
from replay_bridge import _keyframe_to_camera  # noqa: E402

KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
ANNOTATED = [150, 160, 170, 180, 190, 200, 210, 220, 230, 240, 250, 260, 270, 280, 290]
WIDTH, HEIGHT = 320, 240


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--voxel_map', required=True)
    ap.add_argument('--overlay_dir', required=True)
    args = ap.parse_args()

    with open(args.voxel_map, 'rb') as f:
        vm = pickle.load(f)
    centres = np.asarray(vm['centres'], dtype=np.float32)
    voxel_size = float(vm['voxel_size'])
    out_dir = Path(args.overlay_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for kf in ANNOTATED:
        rec = load_keyframe_record(str(KF_DIR), kf)
        cam = _keyframe_to_camera(rec, cam_id=0, replay_index=kf)
        img = np.asarray(rec['image'], dtype=np.uint8).copy()
        mask = (project_voxels_to_frame(centres, str(KF_DIR), kf, HEIGHT, WIDTH, voxel_size)
                if len(centres) else np.zeros((HEIGHT, WIDTH), dtype=bool))
        # red tint on predicted dynamic voxels
        img[mask] = np.clip(img[mask].astype(np.int32) * 0.4 + np.array([255, 40, 40]), 0, 255).astype(np.uint8)
        out = out_dir / f'kf{kf:06d}_voxel_overlay.png'
        Image.fromarray(img).save(out)
        print('wrote', out)


if __name__ == '__main__':
    main()
