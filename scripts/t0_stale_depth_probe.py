"""T0 diagnostic: are tail-keyframe lidar_depth maps stale-cache projections?

If /cloud_registered stopped arriving at rel_t≈143.8s (publisher halt), the
live `_pc_cache` froze at the last received cloud. Tail keyframes (>143.8s)
would then bind lidar_depth projected from that STALE cloud (30+s old), whose
finite-pixel pattern should match re-projecting the last recorded cloud into
each tail keyframe. If instead the publisher was alive, saved tail depths
would correspond to fresh clouds and match the stale projection poorly.

CPU-only, read-only.
"""
import sys
from pathlib import Path

import numpy as np

RUN_DIR = Path('output/record_run_v2/recordings/run_002')


def load_last_cloud():
    pcs = sorted((RUN_DIR / 'pointclouds').glob('*.npz'))
    last = pcs[-1]
    with np.load(last, allow_pickle=False) as z:
        return float(z['ts']), z['xyz'], z['count']


def project_mask(xyz, pose_w2c, fx, fy, cx, cy, H, W):
    pts_cam = (pose_w2c[:3, :3] @ xyz.T).T + pose_w2c[:3, 3]
    z = pts_cam[:, 2]
    valid = z > 1e-6
    u = np.full(len(z), -1, dtype=np.int64)
    v = np.full(len(z), -1, dtype=np.int64)
    u[valid] = (fx * pts_cam[valid, 0] / z[valid] + cx).astype(np.int64)
    v[valid] = (fy * pts_cam[valid, 1] / z[valid] + cy).astype(np.int64)
    inb = valid & (u >= 0) & (u < W) & (v >= 0) & (v < H)
    mask = np.zeros((H, W), dtype=bool)
    mask[v[inb], u[inb]] = True
    return mask


def main():
    last_ts, xyz, _cnt = load_last_cloud()
    kfs = sorted((RUN_DIR / 'keyframes').glob('*.npz'))
    print(f'last recorded cloud ts_rel_source_used={last_ts:.3f} points={len(xyz)}')
    print('kf | kf_ts-last_pc_dt[s] | saved_finite | stale_proj_finite | '
          'overlap_px | jaccard | saved_inside_proj[%]')
    for p in kfs[-40:] + kfs[400:412:]:
        with np.load(p, allow_pickle=False) as z:
            if 'lidar_depth' not in z.files:
                continue
            kf_ts = float(z['ts'])
            dt = kf_ts - last_ts
            if dt < -0.5 or dt > 60:
                continue
            depth = z['lidar_depth']
            saved = np.isfinite(depth)
            if saved.sum() == 0:
                continue
            pose = z['pose']
            fx, fy, cx, cy = (float(z['fx']), float(z['fy']),
                              float(z['cx']), float(z['cy']))
            H, W = depth.shape
            proj = project_mask(xyz.astype(np.float64), pose.astype(np.float64),
                                fx, fy, cx, cy, H, W)
            inter = int((saved & proj).sum())
            union = int((saved | proj).sum())
            jac = inter / union if union else 0.0
            inside = 100.0 * inter / int(saved.sum())
            print(f'{p.stem} dt={dt:7.2f} saved={int(saved.sum()):5d} '
                  f'proj={int(proj.sum()):5d} overlap={inter:5d} '
                  f'jaccard={jac:.3f} inside={inside:5.1f}%')


if __name__ == '__main__':
    main()
