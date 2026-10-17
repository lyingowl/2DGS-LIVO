"""ROS-message-free schema helpers for the SVC-D5 cloud detector.

The node only accepts the FAST-LIVO2 LIO layout (intensity + curvature, no rgb)
and rejects the RGB VIO layout even when both share one header stamp.  Keeping
this logic outside rospy lets the minimal schema test exercise the exact code
path without a ROS master.
"""
from __future__ import annotations

import math

FLOAT32 = 7
FLOAT64 = 8

LIO_REQUIRED = ('intensity', 'curvature')


def classify_layout(fields):
    names = {getattr(f, 'name', f) for f in fields}
    if 'rgb' in names:
        return 'vio', 'rgb_layout_excluded'
    if all(name in names for name in LIO_REQUIRED):
        return 'lio', 'intensity_curvature'
    return 'unknown', 'unexpected_point_layout'


def _field(msg, name):
    for field in msg.fields:
        if field.name == name:
            return field
    return None


def parse_xyz(msg):
    """Return an (N, 3) float32 array from a PointCloud2-like message.

    Raises ValueError with a stable reason instead of silently guessing.  The
    world coordinates are copied unchanged; no sensor transform is applied.
    """
    import numpy as np

    if msg.width * msg.height == 0:
        return np.zeros((0, 3), dtype=np.float32)
    fields = {name: _field(msg, name) for name in ('x', 'y', 'z')}
    if any(f is None for f in fields.values()):
        raise ValueError('missing_xyz_fields')
    if any(f.datatype not in (FLOAT32, FLOAT64) for f in fields.values()):
        raise ValueError('non_float_xyz_fields')
    if any(f.offset + (8 if f.datatype == FLOAT64 else 4) > msg.point_step
           for f in fields.values()):
        raise ValueError('field_outside_point_step')
    n = int(msg.width) * int(msg.height)
    point_step = int(msg.point_step)
    row_step = int(msg.row_step)
    data = np.frombuffer(msg.data, dtype=np.uint8)
    if data.size < n * point_step:
        raise ValueError('short_data_buffer')
    if row_step == int(msg.width) * point_step:
        rows = data[:n * point_step].reshape(n, point_step)
    else:
        if data.size < int(msg.height) * row_step:
            raise ValueError('short_row_buffer')
        rows = data[:int(msg.height) * row_step].reshape(int(msg.height), row_step)
        rows = rows[:, :int(msg.width) * point_step].reshape(n, point_step)
    out = np.empty((n, 3), dtype=np.float32)
    for col, name in enumerate(('x', 'y', 'z')):
        f = fields[name]
        width = 8 if f.datatype == FLOAT64 else 4
        dtype = '<f8' if f.datatype == FLOAT64 else '<f4'
        values = np.ascontiguousarray(rows[:, f.offset:f.offset + width]).view(dtype).reshape(-1)
        out[:, col] = values
    finite = np.isfinite(out).all(axis=1)
    if not finite.all():
        out = out[finite]
    return out


def source_key(provenance, header_seq=None):
    if not provenance:
        return None
    try:
        index = int(provenance['bag_record_index'])
    except (KeyError, TypeError, ValueError):
        return None
    try:
        seq = None if header_seq is None else int(header_seq)
    except (TypeError, ValueError):
        seq = None
    return (index, seq)


def pose_origin(R, t, T_imu_lidar):
    """world LiDAR origin = R_world_imu @ t_imu_lidar + t_world_imu."""
    import numpy as np
    R = np.asarray(R, dtype=np.float64)
    t = np.asarray(t, dtype=np.float64)
    T = np.asarray(T_imu_lidar, dtype=np.float64)
    return R @ T[:3, 3] + t
