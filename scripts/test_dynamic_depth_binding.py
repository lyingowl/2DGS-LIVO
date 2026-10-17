"""CPU-only checks for source-clock LiDAR depth binding (DEPTH-D).

Covers the exact interface that failed in M2V:
  * scene._lidar_query_ts must pick the source/header stamp, not the
    scheduler's receive-time ``ts``;
  * ros_bridge.get_lidar_depth_with_metadata must enforce the 0.1 s gate on
    the source clock, return ``None`` when the nearest cloud is too old, and
    return a z-buffered projection for a valid match;
  * behind-camera points and occluded farther points must not become the
    valid correspondence.

CPU harness: ``get_lidar_depth_with_metadata`` hard-codes ``.cuda()`` on the
valid-match path (ros_bridge.py:601-604).  This test deliberately keeps the
real production call but shims ``torch.Tensor.cuda`` to the identity only for
the duration of the test, restoring it in ``finally``.  Consequently the
tested path is the production logic with CPU tensors, not a separate helper,
and it runs with no CUDA device (``CUDA_VISIBLE_DEVICES=""``).  This does not
claim that the production function itself is GPU-free.

ROS/torch imports are avoided by extracting the pure functions from their
source files with ``ast`` (same pattern as test_depth_projection.py).
"""

import ast
import threading
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]


def _load_functions(path, names, namespace):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    nodes = [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in names
    ]
    found = {node.name for node in nodes}
    missing = set(names) - found
    if missing:
        raise AssertionError(f'missing {sorted(missing)} in {path}')
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'),
         namespace)
    return namespace


def _load_scene_query_ts():
    namespace = {'np': np, 'float': float, 'Dict': dict, 'Any': object}
    return _load_functions(
        ROOT / 'scene' / '__init__.py', {'_lidar_query_ts'}, namespace
    )['_lidar_query_ts']


class _RosStub:
    @staticmethod
    def logwarn_throttle(*_args, **_kwargs):
        pass

    @staticmethod
    def loginfo_throttle(*_args, **_kwargs):
        pass


def _load_bridge_depth():
    class _Bridge:
        def __init__(self, cache):
            self._pc_cache = cache
            self._pc_cache_lock = threading.Lock()
            self._verbose_logs = False

        def _pc_cache_size(self):
            return len(self._pc_cache)

    namespace = {
        'torch': torch,
        'np': np,
        'rospy': _RosStub,
        'float': float,
        'min': min,
        'abs': abs,
        'len': len,
    }
    _load_functions(
        ROOT / 'ros_bridge.py',
        {'_zbuffer_min_depth', 'project_lidar_to_depth',
         'get_lidar_depth_with_metadata'},
        namespace,
    )
    _Bridge.get_lidar_depth_with_metadata = (
        namespace['get_lidar_depth_with_metadata'])
    return _Bridge


def test_query_uses_source_clock():
    query_ts = _load_scene_query_ts()
    recv_wall = 1792550290.1664016       # M2V frame 0 receive/scheduler time
    source = 1732437229.8434126          # same frame's bag/header stamp

    # recv mode: scheduler ts is wall time -> match on header.
    kf = {'ts': recv_wall, 'header_ts': source, 'recv_ts': recv_wall,
          'time_mode': 'recv'}
    got = query_ts(kf)
    assert got == source, (got, source)
    assert abs(recv_wall - got) > 6.0e7, 'receive and source clocks must stay distinct'

    # header mode was already source-time; offset must keep its explicit
    # correction rather than silently dropping it.
    assert query_ts({'ts': source, 'header_ts': source,
                     'time_mode': 'header'}) == source
    assert query_ts({'ts': source + 0.25, 'header_ts': source,
                     'time_mode': 'offset'}) == source + 0.25

    # No usable header: fall back to the scheduler stamp, never invent one.
    assert query_ts({'ts': 12.5, 'header_ts': float('nan')}) == 12.5
    assert query_ts({'ts': 12.5, 'header_ts': 0.0}) == 12.5
    print('source-clock query test passed')


@contextmanager
def _cpu_tensor_cuda():
    """Run the production path with CPU tensors, restoring ``cuda`` in finally.

    ``torch.Tensor.cuda`` is a no-op here (returns ``self``), so no CUDA device
    is required and no kernel is launched.  This is test-local: the production
    function is not changed and the shim is removed even when an assertion
    fails.
    """
    original = torch.Tensor.cuda
    torch.Tensor.cuda = lambda self, *args, **kwargs: self
    try:
        yield
    finally:
        torch.Tensor.cuda = original


def test_time_gate_and_projection():
    Bridge = _load_bridge_depth()
    query_ts = _load_scene_query_ts()

    cloud_ts = 100.0
    xyz = np.array([[0.0, 0.0, 2.0], [0.0, 0.0, 5.0],
                    [0.0, 0.0, -2.0], [50.0, 50.0, 2.0]], dtype=np.float32)
    bridge = Bridge([{'ts': cloud_ts, 'xyz': xyz}])

    K = np.array([[2.0, 0.0, 2.0],
                  [0.0, 2.0, 2.0],
                  [0.0, 0.0, 1.0]], dtype=np.float32)
    pose = np.eye(4, dtype=np.float32)
    H = W = 5

    with _cpu_tensor_cuda():
        # Valid source-clock match: 0.05 s <= 0.1 s, nearest point wins.
        depth, dt, matched_ts = bridge.get_lidar_depth_with_metadata(
            query_ts=cloud_ts + 0.05, pose=pose, K=K, H=H, W=W, max_dt=0.1)
        assert depth is not None and abs(dt - 0.05) < 1e-9 and matched_ts == cloud_ts
        assert depth.device.type == 'cpu', depth.device
        assert depth[2, 2].item() == 2.0, 'occluded farther point must lose the z-buffer'
        assert torch.isinf(depth).sum().item() == H * W - 1, 'behind/out-of-frame excluded'

        # Source match just outside the retained 0.1 s gate: no depth, dt is kept
        # for diagnostics so the caller can report the rejection.
        depth, dt, matched_ts = bridge.get_lidar_depth_with_metadata(
            query_ts=cloud_ts + 0.11, pose=pose, K=K, H=H, W=W, max_dt=0.1)
        assert depth is None and abs(dt - 0.11) < 1e-9 and matched_ts == cloud_ts

        # The M2V failure: receive time compared against a header-keyed cache.
        recv_wall = 1792550290.1664016
        kf = {'ts': recv_wall, 'header_ts': cloud_ts + 0.05}
        recv_depth, recv_dt, _ = bridge.get_lidar_depth_with_metadata(
            query_ts=kf['ts'], pose=pose, K=K, H=H, W=W, max_dt=0.1)
        assert recv_depth is None and recv_dt > 6.0e7
        src_depth, src_dt, _ = bridge.get_lidar_depth_with_metadata(
            query_ts=query_ts(kf), pose=pose, K=K, H=H, W=W, max_dt=0.1)
        assert src_depth is not None and src_dt <= 0.1
    print('time-gate + projection test passed (CPU tensor harness)')


def _load_train_slam_masks():
    namespace = {'torch': torch}
    return _load_functions(
        ROOT / 'train_slam.py',
        {'_build_residual_dynamic_mask', '_build_depth_dynamic_mask'},
        namespace,
    )


def test_and_fuse_needs_depth_branch():
    """The 48.6% M2V mask cannot be an AND result when depth is invalid.

    ``dynamic_mask_fuse='and'`` is only executed inside the
    ``lidar_depth is not None and lidar_depth_dt <= 0.1`` branch.  If that
    branch is skipped, the residual-only mask is used as-is.  This checks both
    the quantile construction (top ~30% before dilation) and that an all-invalid
    depth map would zero an actual AND, so the observed ~48.6% is diagnostic of
    a skipped depth branch, not of 48.6% measured dynamics.
    """
    fns = _load_train_slam_masks()
    residual = torch.arange(1.0, 101.0).reshape(1, 1, 10, 10) / 100.0
    residual = residual.expand(4, 5, 10, 10).contiguous() * 0.1
    # No dilation: exactly the top 30% by the 0.7 quantile.
    mask, _ = fns['_build_residual_dynamic_mask'](residual, 0.7, 1, 0.0)
    ratio = float(mask.float().mean())
    assert 0.29 <= ratio <= 0.31, ratio

    invalid_depth = torch.full((10, 10), float('inf'))
    rendered = torch.ones((10, 10))
    depth_mask, _, valid = fns['_build_depth_dynamic_mask'](
        rendered, invalid_depth, 0.3, 0, None, 0.5)
    assert not bool(valid.any()) and not bool(depth_mask.any())
    assert float((mask & depth_mask).float().mean()) == 0.0
    print('AND-fuse / quantile-mask test passed')


def main():
    test_query_uses_source_clock()
    test_time_gate_and_projection()
    test_and_fuse_needs_depth_branch()
    print('dynamic depth binding CPU tests passed')


if __name__ == '__main__':
    main()
