"""CPU-only checks for dynamic candidate backprojection and voxel persistence."""

import ast
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch


def _load_helpers():
    source_path = Path(__file__).resolve().parents[1] / 'train_slam.py'
    module = ast.parse(source_path.read_text(encoding='utf-8'))
    names = {'_camera_w2c', '_camera_intrinsics', '_dynamic_mask_to_world_points',
             '_build_depth_dynamic_mask', 'DynamicVoxelMap', '_dynamic_voxel_contains_locked',
             '_convergence_decision'}
    nodes = [node for node in module.body if getattr(node, 'name', None) in names]
    namespace = {'np': np, 'torch': torch, 'time': time}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source_path), 'exec'), namespace)
    return namespace


def main():
    helpers = _load_helpers()
    camera = SimpleNamespace(
        R=np.eye(3, dtype=np.float32), T=np.zeros(3, dtype=np.float32),
        fx=2.0, fy=2.0, cx=1.0, cy=1.0,
    )
    mask = torch.tensor([[False, True, False], [False, False, False], [False, False, False]])
    depth = torch.tensor([[float('inf'), 4.0, float('inf')], [float('inf')] * 3, [float('inf')] * 3])
    points = helpers['_dynamic_mask_to_world_points'](mask, depth, camera)
    np.testing.assert_allclose(points, [[0.0, -2.0, 4.0]], atol=1e-6)

    rendered_depth = torch.tensor([[4.0, 2.0], [3.0, 0.0]])
    lidar_depth = torch.tensor([[4.1, 2.6], [float('inf'), 1.0]])
    depth_mask, depth_error, depth_valid = helpers['_build_depth_dynamic_mask'](
        rendered_depth, lidar_depth, threshold=0.3)
    assert depth_mask.tolist() == [[False, True], [False, True]]
    assert depth_valid.tolist() == [[True, True], [False, True]]
    np.testing.assert_allclose(depth_error[0, 1].item(), 0.6, atol=1e-6)
    alpha = torch.tensor([[1.0, 0.2], [1.0, 1.0]])
    alpha_mask, _, alpha_valid = helpers['_build_depth_dynamic_mask'](
        rendered_depth, lidar_depth, threshold=0.3, rendered_alpha=alpha, min_alpha=0.5)
    assert alpha_mask.tolist() == [[False, False], [False, True]]
    assert alpha_valid.tolist() == [[True, False], [False, True]]

    voxels = helpers['DynamicVoxelMap'](voxel_size=1.0, min_hits=2, max_age_sec=3.0,
                                         min_observation_dt=0.1, min_observation_span_sec=0.3)
    voxels.update(points, observation_ts=1.0)
    assert len(voxels.confirmed(1.0)[0]) == 0
    voxels.update(points, observation_ts=1.05)
    assert len(voxels.confirmed(1.05)[0]) == 0  # Repeat optimisation is not a new observation.
    voxels.update(points, observation_ts=1.2)
    assert len(voxels.confirmed(1.2)[0]) == 0  # Hits do not yet span enough source time.
    voxels.update(points, observation_ts=1.4)
    centres, confidence, ages = voxels.confirmed(1.5)
    np.testing.assert_allclose(centres, [[0.5, -1.5, 4.5]])
    np.testing.assert_allclose(confidence, [1.0])
    np.testing.assert_allclose(ages, [0.1])
    assert voxels.contains(np.array([[0.1, -1.9, 4.1]], dtype=np.float32), 1.5).tolist() == [True]
    voxels.update(np.empty((0, 3), dtype=np.float32), observation_ts=4.5)
    assert len(voxels.confirmed(4.5)[0]) == 0
    assert voxels.update(points, observation_ts=float('nan')) is False
    assert voxels.update(points, observation_ts=0.0) is False
    assert voxels.dropped_invalid_ts == 2
    assert voxels.update(points, observation_ts=3.0) is False
    assert voxels.latest_observation_ts == 4.5
    assert voxels.dropped_out_of_order == 1
    assert voxels.update(points, observation_ts=1.0) is False

    # Evidence must be recent: historical hits cannot combine indefinitely.
    windowed = helpers['DynamicVoxelMap'](voxel_size=1.0, min_hits=3, max_age_sec=2.0,
                                          min_observation_dt=0.01, min_observation_span_sec=0.1,
                                          observation_window_sec=0.5)
    for timestamp in (1.0, 1.2, 1.4):
        assert windowed.update(points, timestamp)
    assert len(windowed.confirmed(1.4)[0]) == 3 // 3
    assert windowed.update(points, 2.0)
    assert len(windowed.confirmed(2.0)[0]) == 0  # Earlier three hits aged out of the window.
    for timestamp in (2.1, 2.3):
        assert windowed.update(points, timestamp)
    assert len(windowed.confirmed(2.3)[0]) == 1
    assert windowed.update(points, 2.3)  # Duplicate time cannot fabricate a fourth hit.
    assert len(windowed.cells[(0, -2, 4)]['observation_ts']) == 3
    assert windowed.update(points, 1.0) is False  # Old out-of-order evidence is rejected.
    assert windowed.dropped_out_of_order == 1

    decision = helpers['_convergence_decision']
    assert decision(20, 20, 0.04, 23.1, 0.5, 0.05, 23.0, 0.05) == 'pass'
    assert decision(20, 20, 0.06, 24.0, 0.5, 0.05, 23.0, 0.05) == 'fail'
    assert decision(20, 20, 0.04, 24.0, 0.01, 0.05, 23.0, 0.05) == 'inconclusive'
    assert decision(19, 20, 0.06, 24.0, 0.5, 0.05, 23.0, 0.05) == 'pending'

    active = helpers['DynamicVoxelMap'](voxel_size=1.0, min_hits=1, max_age_sec=1.0)
    active.update(points, observation_ts=10.0)
    reject = helpers['_dynamic_voxel_contains_locked'](active, threading.Lock(), points)
    assert reject.tolist() == [True]
    active.last_update_wall_time -= 2.0
    stale = helpers['_dynamic_voxel_contains_locked'](active, threading.Lock(), points)
    assert stale.tolist() == [False]
    print('dynamic voxel CPU tests passed')


if __name__ == '__main__':
    main()
