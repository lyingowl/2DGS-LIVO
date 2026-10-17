"""Small ROS message builders used by the D5 smoke test (no master needed)."""
from __future__ import annotations

import numpy as np


def header(stamp, seq, frame_id='camera_init'):
    from std_msgs.msg import Header
    import rospy
    h = Header()
    h.seq = int(seq)
    h.stamp = rospy.Time.from_sec(float(stamp))
    h.frame_id = frame_id
    return h


def _cloud(points, hdr, spec, payload):
    from sensor_msgs.msg import PointCloud2, PointField
    pts = np.ascontiguousarray(points, dtype='<f4')
    n = int(pts.shape[0])
    point_step = max(offset + width for _, offset, width in spec)
    raw = np.zeros((n, point_step), dtype=np.uint8)
    for i in range(n):
        for col, name in enumerate(('x', 'y', 'z')):
            off = next(offset for field, offset, width in spec if field == name)
            raw[i, off:off + 4] = np.asarray([pts[i, col]], dtype='<f4').view(np.uint8)
    for name, values in payload.items():
        off = next(offset for field, offset, width in spec if field == name)
        for i in range(n):
            raw[i, off:off + 4] = np.asarray([values], dtype='<f4').view(np.uint8)
    msg = PointCloud2()
    msg.header = hdr
    msg.height = 1
    msg.width = n
    msg.fields = [PointField(name, offset, PointField.FLOAT32, 1)
                  for name, offset, width in spec]
    msg.is_bigendian = False
    msg.point_step = point_step
    msg.row_step = point_step * n
    msg.is_dense = True
    msg.data = raw.tobytes()
    return msg


LIO_SPEC = [('x', 0, 4), ('y', 4, 4), ('z', 8, 4), ('normal_x', 16, 4),
            ('normal_y', 20, 4), ('normal_z', 24, 4), ('intensity', 32, 4),
            ('curvature', 36, 4)]
VIO_SPEC = [('x', 0, 4), ('y', 4, 4), ('z', 8, 4), ('rgb', 16, 4),
            ('normal_x', 32, 4), ('normal_y', 36, 4), ('normal_z', 40, 4)]


def lio_cloud(points, hdr):
    return _cloud(points, hdr, LIO_SPEC, dict(intensity=0.5, curvature=0.1))


def vio_cloud(points, hdr):
    return _cloud(points, hdr, VIO_SPEC, dict(rgb=0.0))


def odom(position, quat, hdr):
    from nav_msgs.msg import Odometry
    msg = Odometry()
    msg.header = hdr
    msg.child_frame_id = 'aft_mapped'
    msg.pose.pose.position.x = float(position[0])
    msg.pose.pose.position.y = float(position[1])
    msg.pose.pose.position.z = float(position[2])
    msg.pose.pose.orientation.x = float(quat[0])
    msg.pose.pose.orientation.y = float(quat[1])
    msg.pose.pose.orientation.z = float(quat[2])
    msg.pose.pose.orientation.w = float(quat[3])
    return msg
