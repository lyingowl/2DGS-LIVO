"""C-Y1 (plan.md §9.13): CPU unit tests for MultiFrameLiDARIntegrator.

Covers:
  (a) nearest-point z-buffer (duplicate pixel, unordered inputs)
  (b) world->camera transform + projection matches a synthetic ground truth
  (c) time-window selection (only clouds within [t-w, t+w] are used)
  (d) inf output where unsupported (matches _build_depth_dynamic_mask validity)
  (e) real-data coverage smoke test on D-01 keyframes (informational, not gating)

Exit 0 => PASS.
"""
import os
import sys
import tempfile
import json
from pathlib import Path

import numpy as np
import torch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'scripts'))

from scripts.multiframe_lidar_integrator import (  # noqa: E402
    MultiFrameLiDARIntegrator, _zbuffer_min_depth, load_keyframe,
    intrinsics_from_keyframe,
)


def _make_replay(tmpdir, clouds, keyframe=None):
    """clouds: list of (ts, xyz_np).  Writes manifest.jsonl + pointclouds/*.npz."""
    pc_dir = os.path.join(tmpdir, 'pointclouds')
    os.makedirs(pc_dir, exist_ok=True)
    manifest = []
    for i, (ts, xyz) in enumerate(clouds):
        np.savez(os.path.join(pc_dir, f'{i:06d}.npz'), xyz=xyz, ts=np.float64(ts))
        manifest.append({"type": "pointcloud", "idx": i,
                         "path": f"pointclouds/{i:06d}.npz"})
    if keyframe is not None:
        kf_dir = os.path.join(tmpdir, 'keyframes')
        os.makedirs(kf_dir, exist_ok=True)
        np.savez(os.path.join(kf_dir, '000000.npz'), **keyframe)
        manifest.append({"type": "keyframe", "idx": 0, "path": "keyframes/000000.npz"})
    with open(os.path.join(tmpdir, 'manifest.jsonl'), 'w') as f:
        for entry in manifest:
            f.write(json.dumps(entry) + '\n')
    return tmpdir


def test_zbuffer():
    u = torch.tensor([1, 1, 3, 1], dtype=torch.long)
    v = torch.tensor([2, 2, 0, 2], dtype=torch.long)
    z = torch.tensor([8.0, 2.5, 4.0, 5.0], dtype=torch.float32)
    depth = _zbuffer_min_depth(u, v, z, H=3, W=4)
    assert depth[2, 1].item() == 2.5
    assert depth[0, 3].item() == 4.0
    assert torch.isinf(depth[0, 0])
    print('[a] z-buffer OK')


def test_transform_and_projection():
    # camera at identity, looking along +Z; place points in world == camera frame
    tmpdir = tempfile.mkdtemp()
    pts = np.array([[0.0, 0.0, 5.0], [1.0, 1.0, 10.0]], dtype=np.float32)
    replay = _make_replay(tmpdir, [(1000.0, pts)])
    integrator = MultiFrameLiDARIntegrator(replay, window_sec=1.0, max_depth_m=15.0)
    pose = np.eye(4, dtype=np.float32)
    # fx=fy=1, cx=cy=0: point (0,0,5) -> u=0,v=0,z=5 ; (1,1,10)->u=0.1,v=0.1
    depth, n_clouds, n_pts = integrator.integrate(1000.0, pose, 1.0, 1.0, 0.0, 0.0, 3, 3)
    assert n_clouds == 1
    assert n_pts == 2
    assert depth[0, 0].item() == 5.0
    print('[b] transform+projection OK')

    # non-identity pose: stored w2c applies pts_cam = R@pts + t directly
    # (same as project_lidar_to_depth), so world (0,0,5) + t=[0,0,2] -> z=7
    pose_t = np.eye(4, dtype=np.float32)
    pose_t[:3, 3] = [0.0, 0.0, 2.0]
    depth2, n2, _ = integrator.integrate(1000.0, pose_t, 1.0, 1.0, 0.0, 0.0, 3, 3)
    assert depth2[0, 0].item() == 7.0
    print('[b2] non-identity pose OK')


def test_time_window():
    tmpdir = tempfile.mkdtemp()
    pts = np.array([[0.0, 0.0, 5.0]], dtype=np.float32)
    replay = _make_replay(tmpdir, [(900.0, pts), (1000.0, pts), (1100.0, pts), (1200.0, pts)])
    integrator = MultiFrameLiDARIntegrator(replay, window_sec=0.5, max_depth_m=15.0)
    pose = np.eye(4, dtype=np.float32)
    depth, n_clouds, _ = integrator.integrate(1000.0, pose, 1.0, 1.0, 0.0, 0.0, 3, 3)
    # window [999.5, 1000.5] contains only ts=1000
    assert n_clouds == 1, n_clouds
    # widen window to include 900/1100 too
    integrator.window_sec = 150.0
    depth2, n_clouds2, _ = integrator.integrate(1000.0, pose, 1.0, 1.0, 0.0, 0.0, 3, 3)
    assert n_clouds2 == 3, n_clouds2
    # far cloud (1200) still excluded even with big window? no, 200>150 excluded
    assert n_clouds2 == 3
    print('[c] time-window selection OK')


def test_inf_unsupported():
    tmpdir = tempfile.mkdtemp()
    pts = np.array([[0.0, 0.0, 5.0]], dtype=np.float32)
    replay = _make_replay(tmpdir, [(1000.0, pts)])
    integrator = MultiFrameLiDARIntegrator(replay, window_sec=0.5, max_depth_m=15.0)
    pose = np.eye(4, dtype=np.float32)
    depth, _, _ = integrator.integrate(1000.0, pose, 1.0, 1.0, 0.0, 0.0, 3, 3)
    valid = torch.isfinite(depth) & (depth > 0.0) & (depth < 1e6)
    assert valid[0, 0]
    assert torch.isinf(depth[2, 2])
    print('[d] inf for unsupported pixels OK')


def test_real_coverage_smoke():
    """D-01 smoke: report multi-frame coverage on 3 keyframes (not gating)."""
    kf_dir = '/home/zcyf/Project/2d-gaussian-splatting/output/record_run_v3/recordings/run_003/keyframes'
    replay = '/home/zcyf/Project/2d-gaussian-splatting/output/record_run_v3/recordings/run_003'
    if not os.path.isdir(kf_dir):
        print('[e] D-01 keyframes not present; skipping real-data smoke')
        return
    integrator = MultiFrameLiDARIntegrator(replay, window_sec=3.0, max_depth_m=15.0)
    for kf in (150, 200, 250):
        k = load_keyframe(kf_dir, kf)
        H, W = np.asarray(k['image']).shape[:2]
        fx, fy, cx, cy = intrinsics_from_keyframe(k, H, W)
        pose = np.asarray(k['pose'], dtype=np.float32)
        ratio, n_clouds, n_pts = integrator.coverage_ratio(
            float(k['ts']), pose, fx, fy, cx, cy, H, W)
        print(f'[e] kf{kf}: multiframe coverage={ratio:.4f} clouds={n_clouds} pts={n_pts}')


def main():
    test_zbuffer()
    test_transform_and_projection()
    test_time_window()
    test_inf_unsupported()
    test_real_coverage_smoke()
    print('[c-y1] PASS: MultiFrameLiDARIntegrator unit tests')
    return 0


if __name__ == '__main__':
    sys.exit(main())
