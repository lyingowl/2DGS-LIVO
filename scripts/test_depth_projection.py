"""CPU-only checks for the LiDAR depth z-buffer helper.

The ROS bridge imports ROS and uses CUDA in its runtime path, so this test
extracts the pure helper directly from its AST instead of importing ROS.
"""

import ast
from pathlib import Path

import torch


def _load_projection_helpers():
    source_path = Path(__file__).resolve().parents[1] / 'ros_bridge.py'
    module = ast.parse(source_path.read_text(encoding='utf-8'))
    helpers = [
        node for node in module.body
        if isinstance(node, ast.FunctionDef)
        and node.name in ('_zbuffer_min_depth', 'project_lidar_to_depth')
    ]
    namespace = {'torch': torch}
    exec(compile(ast.Module(body=helpers, type_ignores=[]), str(source_path), 'exec'), namespace)
    return namespace['_zbuffer_min_depth'], namespace['project_lidar_to_depth']


def main():
    zbuffer, project = _load_projection_helpers()

    # Same pixel, deliberately unordered: nearest depth must always survive.
    u = torch.tensor([1, 1, 3, 1], dtype=torch.long)
    v = torch.tensor([2, 2, 0, 2], dtype=torch.long)
    z = torch.tensor([8.0, 2.5, 4.0, 5.0], dtype=torch.float32)
    depth = zbuffer(u, v, z, H=3, W=4)
    assert depth.dtype == z.dtype
    assert depth.device == z.device
    assert depth[2, 1].item() == 2.5
    assert depth[0, 3].item() == 4.0
    assert torch.isinf(depth[0, 0])

    # Exercise the public projection path too: these points collide at (1, 1).
    points = torch.tensor([[2.0, 2.0, 2.0], [5.0, 5.0, 5.0]], dtype=torch.float64)
    pose = torch.eye(4, dtype=torch.float64)
    K = torch.tensor([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], dtype=torch.float64)
    projected = project(points, pose, K, H=3, W=3)
    assert projected.dtype == points.dtype
    assert projected[1, 1].item() == 2.0

    empty = project(torch.empty((0, 3), dtype=torch.float64), pose, K, H=2, W=5)
    assert empty.shape == (2, 5)
    assert empty.dtype == torch.float64
    assert torch.isinf(empty).all()
    print('depth z-buffer CPU tests passed')


if __name__ == '__main__':
    main()
