#!/usr/bin/env python3
"""CPU-only wire-contract checks for train_slam dynamic voxel messages.

The test extracts just the message helper and voxel map from train_slam.py, so
it needs neither ROS nor CUDA/Torch.  It catches accidental changes to field
offsets, byte layout, empty-cloud clearing, and voxel-centre coordinates.
"""

import ast
import time
from pathlib import Path

import numpy as np


class Header:
    def __init__(self, stamp=None, frame_id=''):
        self.stamp = stamp
        self.frame_id = frame_id


class PointField:
    FLOAT32 = 7

    def __init__(self, name, offset, datatype, count):
        self.name = name
        self.offset = offset
        self.datatype = datatype
        self.count = count


class PointCloud2:
    pass


def _load_helpers():
    source_path = Path(__file__).resolve().parents[1] / 'train_slam.py'
    module = ast.parse(source_path.read_text(encoding='utf-8'))
    wanted = {'DynamicVoxelMap', '_dynamic_voxel_cloud', '_select_frontend_voxels'}
    nodes = [node for node in module.body if getattr(node, 'name', None) in wanted]
    namespace = {
        'np': np,
        'Header': Header,
        'PointField': PointField,
        'PointCloud2': PointCloud2,
        'time': time,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source_path), 'exec'), namespace)
    return namespace


def main():
    helpers = _load_helpers()
    voxels = helpers['DynamicVoxelMap'](voxel_size=0.5, min_hits=2, max_age_sec=3.0)
    points = np.array([[0.1, -0.1, 1.1], [0.4, -0.2, 1.4]], dtype=np.float32)
    voxels.update(points, observation_ts=4.0)
    voxels.update(points, observation_ts=5.0)
    centres, confidence, ages = voxels.confirmed(5.25)
    np.testing.assert_allclose(centres, [[0.25, -0.25, 1.25]])
    np.testing.assert_allclose(confidence, [1.0])

    stamp = object()
    cloud = helpers['_dynamic_voxel_cloud'](centres, confidence, ages, stamp, 'camera_init')
    assert cloud.header.stamp is stamp
    assert cloud.header.frame_id == 'camera_init'
    assert (cloud.height, cloud.width, cloud.point_step, cloud.row_step) == (1, 1, 20, 20)
    assert cloud.is_bigendian is False and cloud.is_dense is True
    assert [(field.name, field.offset, field.datatype, field.count) for field in cloud.fields] == [
        ('x', 0, PointField.FLOAT32, 1),
        ('y', 4, PointField.FLOAT32, 1),
        ('z', 8, PointField.FLOAT32, 1),
        ('confidence', 12, PointField.FLOAT32, 1),
        ('age_sec', 16, PointField.FLOAT32, 1),
    ]
    wire = np.frombuffer(cloud.data, dtype='<f4').reshape(-1, 5)
    np.testing.assert_allclose(wire, [[0.25, -0.25, 1.25, 1.0, 0.25]])

    select = helpers['_select_frontend_voxels']
    selected = select(centres, confidence, np.array([0.02], dtype=np.float32),
                      source_ts=99.95, now_ts=100.0, max_latency_sec=0.1)
    assert selected[3] is True and len(selected[0]) == 1
    stale_cell = select(centres, confidence, np.array([0.06], dtype=np.float32),
                        source_ts=99.95, now_ts=100.0, max_latency_sec=0.1)
    assert stale_cell[3] is True and len(stale_cell[0]) == 0
    late = select(centres, confidence, np.array([0.0], dtype=np.float32),
                  source_ts=100.0, now_ts=100.101, max_latency_sec=0.1)
    assert late[3] is False and len(late[0]) == 0
    future = select(centres, confidence, np.array([0.0], dtype=np.float32),
                    source_ts=100.1, now_ts=100.0, max_latency_sec=0.1)
    assert future[3] is False and len(future[0]) == 0

    # A zero-width cloud is the only current mechanism that clears stale
    # dynamic cells in a consumer maintaining a local voxel cache.
    empty = helpers['_dynamic_voxel_cloud'](
        np.empty((0, 3), dtype=np.float32), np.empty((0,), dtype=np.float32),
        np.empty((0,), dtype=np.float32), stamp, 'camera_init')
    assert empty.width == 0 and empty.row_step == 0 and empty.data == b''
    print('dynamic voxel PointCloud2 CPU contract tests passed')


if __name__ == '__main__':
    main()
