"""C-Y1 (plan.md §9.13): MultiFrameLiDARIntegrator.

Replaces the single-frame sparse LiDAR depth projection (~1.1% coverage,
plan §9.8.3 / E3-04) with a depth map accumulated over a sliding window of
point-cloud frames.  This is the Path-Y depth-source substitution to break the
coverage ceiling that sank S3.2/S3.3 (plan §9.13 S3-Y1).

Design:
  - For a target keyframe with world->camera pose T_w2c at time t_kf, select
    point-cloud frames whose sensor timestamp lies within [t_kf - window_half,
    t_kf + window_half] (window aligned to the D-01 training slice).
  - Transform each selected cloud's world-frame xyz into the target camera
    frame and rasterize with the same nearest-point z-buffer as the existing
    pipeline (`_zbuffer_min_depth`), so depth semantics are identical to
    `project_lidar_to_depth`.
  - Output is a (H, W) float32 depth map with inf (not NaN) for unsupported
    pixels, matching `_build_depth_dynamic_mask`'s validity check
    (`isfinite & (depth>0) & (depth<1e6)`).

CPU-only (numpy + torch CPU).  Callers stay on the same intrinsics/pose
convention as `_keyframe_to_camera` and `project_lidar_to_depth`.
"""
import os
from pathlib import Path

import numpy as np
import torch


def _zbuffer_min_depth(u, v, z, H, W):
    """Nearest-point z-buffer (same semantics as ros_bridge helper)."""
    depth = torch.full((H, W), float('inf'), dtype=z.dtype)
    if z.numel() == 0:
        return depth
    linear_indices = v * W + u
    depth.flatten().scatter_reduce_(
        0, linear_indices, z, reduce='amin', include_self=True)
    return depth


class MultiFrameLiDARIntegrator:
    """Accumulate point clouds over a time window into one camera-frame depth map."""

    def __init__(self, replay_dir: str, window_sec: float = 3.0,
                 max_depth_m: float = 15.0, min_clouds: int = 1):
        self.replay_dir = str(replay_dir)
        self.window_sec = float(window_sec)
        self.max_depth_m = float(max_depth_m)
        self.min_clouds = int(min_clouds)
        self._clouds = None  # lazily loaded: list of {'ts': float, 'xyz': np.ndarray}
        self._loaded = False

    def _load_clouds(self):
        if self._loaded:
            return self._clouds
        manifest = os.path.join(self.replay_dir, 'manifest.jsonl')
        clouds = []
        if os.path.exists(manifest):
            import json
            with open(manifest) as f:
                for line in f:
                    entry = json.loads(line)
                    if entry.get('type') != 'pointcloud':
                        continue
                    path = os.path.join(self.replay_dir, entry['path'])
                    if not os.path.exists(path):
                        continue
                    with np.load(path, allow_pickle=False) as data:
                        if 'xyz' not in data.files or 'ts' not in data.files:
                            continue
                        clouds.append({'ts': float(data['ts']),
                                       'xyz': np.asarray(data['xyz'], dtype=np.float32)})
        else:
            pc_dir = os.path.join(self.replay_dir, 'pointclouds')
            if not os.path.isdir(pc_dir):
                raise FileNotFoundError(f'no manifest or pointclouds dir in {self.replay_dir}')
            for name in sorted(os.listdir(pc_dir)):
                if not name.endswith('.npz'):
                    continue
                with np.load(os.path.join(pc_dir, name), allow_pickle=False) as data:
                    if 'xyz' not in data.files:
                        continue
                    clouds.append({'ts': float(data['ts']) if 'ts' in data.files else 0.0,
                                   'xyz': np.asarray(data['xyz'], dtype=np.float32)})
        clouds.sort(key=lambda c: c['ts'])
        self._clouds = clouds
        self._loaded = True
        return clouds

    def _clouds_in_window(self, kf_ts: float):
        lo = kf_ts - self.window_sec
        hi = kf_ts + self.window_sec
        return [c for c in self._load_clouds() if lo <= c['ts'] <= hi]

    def integrate(self, kf_ts: float, pose_w2c: np.ndarray, fx, fy, cx, cy, H, W):
        """Return (depth_map, n_clouds_used, n_points_projected).

        depth_map is (H, W) float32, inf where unsupported (matches
        `_build_depth_dynamic_mask` validity semantics).  pose_w2c is (4,4).
        """
        pose_w2c = np.asarray(pose_w2c, dtype=np.float32)
        clouds = self._clouds_in_window(float(kf_ts))
        if len(clouds) < self.min_clouds:
            return (torch.full((H, W), float('inf'), dtype=torch.float32),
                    0, 0)

        K = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float32)
        R = torch.from_numpy(pose_w2c[:3, :3]).float()
        t = torch.from_numpy(pose_w2c[:3, 3]).float()
        Kt = torch.from_numpy(K).float()

        all_pts = [torch.from_numpy(c['xyz']).float() for c in clouds]
        pts = torch.cat(all_pts, dim=0)
        # world -> camera (same as project_lidar_to_depth: R @ pts + t)
        pts_cam = (R @ pts.mT + t[:, None]).mT  # (N, 3)
        z = pts_cam[:, 2]
        valid = (z > 0.0) & (z < float(self.max_depth_m))
        pts_cam = pts_cam[valid]
        if pts_cam.shape[0] == 0:
            return (torch.full((H, W), float('inf'), dtype=torch.float32),
                    len(clouds), 0)
        uv = (Kt @ pts_cam.mT).mT  # (M, 3)
        u = uv[:, 0] / uv[:, 2]
        v = uv[:, 1] / uv[:, 2]
        in_img = (u >= 0) & (u < W) & (v >= 0) & (v < H)
        u, v = u[in_img].long(), v[in_img].long()
        z_in = pts_cam[in_img, 2]
        depth = _zbuffer_min_depth(u, v, z_in, H, W)
        return depth, len(clouds), int(in_img.sum().item())

    def coverage_ratio(self, kf_ts, pose_w2c, fx, fy, cx, cy, H, W):
        depth, n_clouds, n_pts = self.integrate(kf_ts, pose_w2c, fx, fy, cx, cy, H, W)
        valid = torch.isfinite(depth) & (depth > 0.0) & (depth < 1e6)
        return float(valid.float().mean().item()), n_clouds, n_pts


def load_keyframe(kf_dir: str, kf: int):
    """Load a replay keyframe npz into a plain dict (CPU-only)."""
    path = os.path.join(kf_dir, f'{kf:06d}.npz')
    with np.load(path, allow_pickle=False) as data:
        return {k: data[k] for k in data.files}


def intrinsics_from_keyframe(kf: dict, H, W):
    fx = float(kf['fx']) if 'fx' in kf and float(kf['fx']) > 0.0 else float(W)
    fy = float(kf['fy']) if 'fy' in kf and float(kf['fy']) > 0.0 else float(H)
    cx = float(kf['cx']) if 'cx' in kf else float(W) * 0.5
    cy = float(kf['cy']) if 'cy' in kf else float(H) * 0.5
    return fx, fy, cx, cy
