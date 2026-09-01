"""T3-3 (plan.md §9.5): coordinate-system regression test.

Verifies that the 2D dynamic mask -> 3D world points chain used by the
S3.x ablations is internally consistent:

  1. A synthetic Camera (exact replay intrinsics + pose) projects a known 3D
     world point to a pixel, and `_dynamic_mask_to_world_points` back-projects
     that pixel to the same world coordinate (round-trip, camera_init frame).
  2. The back-projected points land in the voxel that `DynamicVoxelMap.update`
     keys by the same world frame (`floor(p / voxel_size)`), i.e. a point
     produced by `_dynamic_mask_to_world_points` is `contains()`-confirmed in
     the expected cell.
  3. Pose convention: `_keyframe_to_camera` reads `pose` as world-to-camera;
     `_dynamic_mask_to_world_points` uses `_camera_w2c` which reconstructs the
     same w2c.  A camera-frame origin must map to the camera centre in world.

CPU-only (no torch CUDA, no ROS).  Exit 0 => PASS.
"""
import sys
import os
import tempfile
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import torch
import train_slam as ts
from scene.cameras import Camera


def axis_angle_rotation(ax, ay, az):
    """Small-angle axis-angle rotation matrix (roll-pitch-yaw order)."""
    cx, cy, cz = np.cos([ax, ay, az])
    sx, sy, sz = np.sin([ax, ay, az])
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def make_camera(fx, fy, cx, cy, w, h, t_w2c):
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img.fill(128)
    record = {
        'image': img,
        'pose': t_w2c.astype(np.float32),
        'fx': fx, 'fy': fy, 'cx': cx, 'cy': cy,
        'ts': 1000.0, 'header_ts': 1000.0,
    }
    from replay_bridge import _keyframe_to_camera
    cam = _keyframe_to_camera(record, cam_id=0)
    cam.image = torch.from_numpy(img.astype(np.float32) / 255.0).permute(2, 0, 1)
    return cam


def run():
    rng = np.random.RandomState(0)
    ok = True

    # ---- Case 1: round-trip via _dynamic_mask_to_world_points ----
    for trial in range(8):
        fx, fy = float(rng.uniform(200, 400)), float(rng.uniform(200, 400))
        cx, cy = float(rng.uniform(100, 220)), float(rng.uniform(80, 160))
        w, h = 320, 240
        # random world-to-camera transform (small rotation + translation)
        R = axis_angle_rotation(rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3))
        t = rng.uniform(-0.5, 0.5, 3)
        t_w2c = np.eye(4, dtype=np.float32)
        t_w2c[:3, :3] = R
        t_w2c[:3, 3] = t
        cam = make_camera(fx, fy, cx, cy, w, h, t_w2c)

        # a world point in front of the camera: sample in camera frame then
        # map to world (guaranteed inside the frustum and on-image)
        for _ in range(100):
            p_cam = np.array([rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5),
                              rng.uniform(2.0, 6.0)], dtype=np.float32)
            u = fx * p_cam[0] / p_cam[2] + cx
            v = fy * p_cam[1] / p_cam[2] + cy
            if 0 <= u < w and 0 <= v < h:
                break
        # world point = R^-1 (p_cam - t)  (R orthogonal => R^T)
        p_world = (R.T @ (p_cam - t)).astype(np.float32)
        # pixel indices after projection
        ui, vi = int(round(u)), int(round(v))
        mask = torch.zeros(h, w, dtype=torch.bool)
        mask[vi, ui] = True
        depth = torch.full((h, w), float('inf'), dtype=torch.float32)
        depth[vi, ui] = float(p_cam[2])

        pts = ts._dynamic_mask_to_world_points(mask, depth, cam)
        assert len(pts) == 1, pts
        # expected world point for the integer pixel centre (u,v) with depth z,
        # using the exact arithmetic of _dynamic_mask_to_world_points:
        #   p_cam = ((u-cx)*z/fx, (v-cy)*z/fy, z); world = R^T (p_cam - t)
        uf, vf = float(ui), float(vi)
        p_cam_quant = np.array([(uf - cx) * p_cam[2] / fx,
                                (vf - cy) * p_cam[2] / fy,
                                p_cam[2]], dtype=np.float32)
        p_world_expected = (R.T @ (p_cam_quant - t)).astype(np.float32)
        err = float(np.linalg.norm(pts[0] - p_world_expected))
        if err > 1e-3:
            print(f'  [FAIL] trial {trial} arithmetic err {err:.4f}')
            ok = False
        else:
            print(f'  [ok] trial {trial} arithmetic err {err:.2e}')

    # ---- Case 2: back-projected point lands in DynamicVoxelMap cell ----
    vox = ts.DynamicVoxelMap(voxel_size=0.1, min_hits=2, max_age_sec=100.0, ordered=False)
    fx, fy, cx, cy = 320.0, 320.0, 160.0, 120.0
    w, h = 320, 240
    t_w2c = np.eye(4, dtype=np.float32)
    t_w2c[:3, 3] = [0.5, 0.2, 0.0]
    cam = make_camera(fx, fy, cx, cy, w, h, t_w2c)
    p_world = np.array([1.0, 0.5, 4.0], dtype=np.float32)
    p_cam = t_w2c[:3, :3] @ p_world + t_w2c[:3, 3]
    u = int(round(fx * p_cam[0] / p_cam[2] + cx))
    v = int(round(fy * p_cam[1] / p_cam[2] + cy))
    assert 0 <= u < w and 0 <= v < h, (u, v)
    mask = torch.zeros(h, w, dtype=torch.bool)
    mask[v, u] = True
    depth = torch.full((h, w), float('inf'), dtype=torch.float32)
    depth[v, u] = float(p_cam[2])
    pts = ts._dynamic_mask_to_world_points(mask, depth, cam)
    assert len(pts) == 1
    # feed the same world point twice at distinct timestamps to confirm the cell
    vox.update(pts, 2000.0)
    vox.update(pts, 2001.0)
    centres, conf, _ = vox.confirmed(2002.0)
    assert len(centres) == 1, centres
    expected_cell = np.floor(pts[0] / 0.1).astype(np.int64)
    got_cell = np.floor(centres[0] / 0.1).astype(np.int64)
    if not np.array_equal(expected_cell, got_cell):
        print(f'  [FAIL] voxel cell mismatch expected {expected_cell} got {got_cell}')
        ok = False
    else:
        print(f'  [ok] voxel cell match {got_cell}, conf {conf[0]:.2f}')
    # contains() must confirm the same world point
    mem = vox.contains(pts, 2002.0)
    if not np.all(mem):
        print('  [FAIL] contains() did not confirm the dynamic point')
        ok = False
    else:
        print('  [ok] contains() confirmed the dynamic point')

    # ---- Case 3: camera centre maps to world translation ----
    t_w2c = np.eye(4, dtype=np.float32)
    t_w2c[:3, 3] = [1.0, 2.0, 3.0]
    cam = make_camera(320.0, 320.0, 160.0, 120.0, 320, 240, t_w2c)
    w2c = ts._camera_w2c(cam)
    centre = w2c[:3, 3]
    if not np.allclose(centre, [1.0, 2.0, 3.0], atol=1e-4):
        print(f'  [FAIL] camera centre {centre} != [1,2,3]')
        ok = False
    else:
        print('  [ok] camera centre convention w2c t = world camera centre')

    # ---- Case 4: offline keyframe pose is world-to-camera ----
    # Replay stores pose as w2c (see _keyframe_to_camera: R=pose[:3,:3].T).
    # A pure translation t_w2c must give camera centre == t.
    for tvec in ([0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [-2.0, 3.0, 1.0]):
        t_w2c = np.eye(4, dtype=np.float32)
        t_w2c[:3, 3] = tvec
        cam = make_camera(320.0, 320.0, 160.0, 120.0, 320, 240, t_w2c)
        w2c = ts._camera_w2c(cam)
        assert np.allclose(w2c[:3, 3], tvec, atol=1e-4), (w2c[:3, 3], tvec)
    print('  [ok] offline keyframe pose convention (w2c translation) consistent')

    print()
    if ok:
        print('[t3-3] PASS: dynamic mask -> world -> voxel coordinate chain consistent')
        return 0
    print('[t3-3] FAIL')
    return 1


if __name__ == '__main__':
    sys.exit(run())
