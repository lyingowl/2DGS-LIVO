"""C-PILOT-1 (plan.md §10.6 / rb_pilot_protocol.md §3.2): data preparation.

Extracts the 15 representative D-01 frames (kf150,160,...,290, one every 10)
from run_003 and converts them to depth-completion model input:
  - RGB: kf{fid}_rgb.png        (8-bit, 320x240)
  - sparse depth: kf{fid}_sparse.npy   (float32, 320x240, 0 = invalid)
  - sparse depth PNG: kf{fid}_sparse_depth.png  (16-bit millimetres, 0 = invalid,
    KITTI depth-completion convention for implementations that read PNG)
  - metadata CSV (frame_id, ts, n_valid, valid_ratio, depth_min, depth_max)

Data source is run_003 (manifest-deduped, matches the S3 annotation frames that
R-B-PILOT must align with) per user confirmation 2026-09-02; the plan/protocol
text naming run_002 is a legacy inconsistency.

CPU-only.
"""
import argparse
import csv
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
REPLAY = REPO / 'output/record_run_v3/recordings/run_003'
KF_DIR = REPLAY / 'keyframes'
OUT_DIR = REPO / 'output/rb_pilot/input_data'

D01_START = 150
D01_END = 290
STEP = 10


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', type=int, default=D01_START)
    ap.add_argument('--end', type=int, default=D01_END)
    ap.add_argument('--step', type=int, default=STEP)
    ap.add_argument('--replay_dir', default=str(REPLAY))
    ap.add_argument('--out', default=str(OUT_DIR))
    args = ap.parse_args()

    kf_dir = Path(args.replay_dir) / 'keyframes'
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    frames = list(range(args.start, args.end + 1, args.step))
    print(f'[c-pilot-1] D-01 representative frames: {frames} ({len(frames)} total)',
          flush=True)

    rows = []
    for kf in frames:
        path = kf_dir / f'{kf:06d}.npz'
        if not path.exists():
            print(f'[c-pilot-1] kf{kf}: MISSING npz', flush=True)
            continue
        with np.load(path, allow_pickle=False) as d:
            image = np.asarray(d['image'], dtype=np.uint8)
            ld = np.asarray(d['lidar_depth'], dtype=np.float32)
            ts = float(d['ts'])

        H, W = image.shape[:2]
        valid = np.isfinite(ld) & (ld > 0.0) & (ld < 1e6)
        # KITTI depth-completion convention: 0 = invalid
        sparse = np.zeros((H, W), dtype=np.float32)
        sparse[valid] = ld[valid]
        n_valid = int(valid.sum())

        # RGB
        rgb_p = out_dir / f'kf{kf:06d}_rgb.png'
        Image.fromarray(image).save(rgb_p)
        # sparse depth as float32 npy (primary, no quantisation)
        np.save(out_dir / f'kf{kf:06d}_sparse.npy', sparse)
        # sparse depth as 16-bit millimetre PNG (KITTI depth-completion standard)
        mm = np.zeros((H, W), dtype=np.uint16)
        mm[valid] = (ld[valid] * 1000.0).astype(np.uint16)
        Image.fromarray(mm).save(out_dir / f'kf{kf:06d}_sparse_depth.png')

        rows.append({
            'frame_id': kf, 'timestamp': round(ts, 6),
            'rgb_path': str(rgb_p),
            'sparse_npy': str(out_dir / f'kf{kf:06d}_sparse.npy'),
            'sparse_png': str(out_dir / f'kf{kf:06d}_sparse_depth.png'),
            'width': W, 'height': H,
            'n_valid_px': n_valid,
            'valid_ratio': round(float(valid.mean()), 5),
            'depth_min_m': round(float(ld[valid].min()), 4) if n_valid else None,
            'depth_max_m': round(float(ld[valid].max()), 4) if n_valid else None,
        })
        print(f'[c-pilot-1] kf{kf}: valid={n_valid}/{H*W} '
              f'({valid.mean():.4f}) depth {rows[-1]["depth_min_m"]}..'
              f'{rows[-1]["depth_max_m"]}m ts={ts:.3f}', flush=True)

    csv_path = out_dir / 'input_data.csv'
    with open(csv_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ['frame_id'])
        w.writeheader()
        w.writerows(rows)
    print(f'[c-pilot-1] wrote {csv_path} ({len(rows)} rows)', flush=True)
    # completeness check: all requested frames produced
    missing = [kf for kf in frames if kf not in {r['frame_id'] for r in rows}]
    print(f'[c-pilot-1] frames requested={len(frames)} produced={len(rows)} '
          f'missing={missing}', flush=True)
    if missing:
        print('[c-pilot-1] INCOMPLETE', flush=True)
        return 1
    print('[c-pilot-1] DONE: 15 frames RGB + sparse depth ready', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
