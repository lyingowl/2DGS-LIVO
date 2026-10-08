#!/usr/bin/env python3
"""T-S6-R3-Q1: body-frame relay for M-detector (frozen interface item 6).

FAST-LIVO2 in this workspace publishes ``/cloud_registered`` (world frame) but
not ``/cloud_registered_body``.  M-detector's mid360 config expects exactly the
body-frame cloud plus odometry.  This relay:

  * subscribes ``/cloud_registered`` + ``/aft_mapped_to_init`` (pose is
    T_world_lidar, same convention as ros_bridge.odom_to_matrix);
  * matches each cloud to the nearest odometry within ``--max-dt`` (clouds with
    no match are skipped so the published stream stays 1:1 with odometry, which
    is what M-detector's FIFO pairing requires);
  * transforms points to the body frame: p_body = R^T (p_world - t);
  * republishes ``/cloud_registered_body`` and a matched ``/m_detector_paired_odom``
    (stamp set to the cloud stamp), cloud first then odom;
  * optionally deduplicates clouds with identical stamps (FAST-LIVO2 republish
    duplicates; the M-detector mid360 config uses frame_dur=0.02);
  * archives every published body cloud as ``clouds/{idx:06d}.npz`` with
    ``{xyz, stamp, intensity}`` so the M-detector ``.label`` files can be
    paired 1:1 by index afterwards.

Run (ROS sourced, gs_env):
  python scripts/mdetector_body_relay.py --out-clouds /path/to/body_clouds
"""

import argparse
import os
import sys

import numpy as np
import rospy
from nav_msgs.msg import Odometry
from sensor_msgs.msg import PointCloud2, PointField
from sensor_msgs import point_cloud2 as pc2

try:
    import tf.transformations as tft
except ImportError:
    tft = None


def quat_to_R(qx, qy, qz, qw):
    if tft is not None:
        return tft.quaternion_matrix([qx, qy, qz, qw])[:3, :3]
    x, y, z, w = qx, qy, qz, qw
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ], dtype=np.float64)


class BodyRelay:
    def __init__(self, args):
        self.args = args
        self.odom = []                 # (stamp, R, t)
        self.idx = 0
        self.last_stamp = None
        self.skipped_no_odom = 0
        self.skipped_duplicate = 0
        self.published = 0
        os.makedirs(os.path.join(args.out_clouds, 'clouds'), exist_ok=True)
        self.manifest = open(os.path.join(args.out_clouds, 'manifest.jsonl'), 'w')
        self.pub_cloud = rospy.Publisher(
            args.body_topic, PointCloud2, queue_size=args.queue_size)
        self.pub_odom = rospy.Publisher(
            args.paired_odom_topic, Odometry, queue_size=args.queue_size)
        rospy.Subscriber(args.cloud_topic, PointCloud2, self.cloud_cb,
                         queue_size=args.queue_size)
        rospy.Subscriber(args.odom_topic, Odometry, self.odom_cb,
                         queue_size=args.queue_size)
        rospy.loginfo('[body_relay] %s + %s -> %s / %s (max_dt=%.3f)',
                      args.cloud_topic, args.odom_topic, args.body_topic,
                      args.paired_odom_topic, args.max_dt)

    def odom_cb(self, msg):
        q = msg.pose.pose.orientation
        p = msg.pose.pose.position
        self.odom.append((msg.header.stamp.to_sec(),
                          quat_to_R(q.x, q.y, q.z, q.w),
                          np.array([p.x, p.y, p.z], dtype=np.float64)))
        if len(self.odom) > 400:
            self.odom = self.odom[-400:]

    def _nearest_odom(self, stamp):
        if not self.odom:
            return None, None
        stamps = [o[0] for o in self.odom]
        import bisect
        i = bisect.bisect_left(stamps, stamp)
        cand = []
        if i < len(self.odom):
            cand.append(i)
        if i > 0:
            cand.append(i - 1)
        best = min(cand, key=lambda j: abs(stamps[j] - stamp))
        dt = abs(stamps[best] - stamp)
        if dt > self.args.max_dt:
            return None, dt
        return self.odom[best], dt

    def cloud_cb(self, msg):
        stamp = msg.header.stamp.to_sec()
        if self.args.dedupe and self.last_stamp is not None \
                and abs(stamp - self.last_stamp) < 1e-6:
            self.skipped_duplicate += 1
            return
        match, dt = self._nearest_odom(stamp)
        if match is None:
            self.skipped_no_odom += 1
            return
        _, R, t = match
        pts = np.asarray(list(pc2.read_points(
            msg, field_names=('x', 'y', 'z'), skip_nans=True)), dtype=np.float64)
        if pts.size == 0:
            xyz_body = np.zeros((0, 3), dtype=np.float32)
            inten = np.zeros((0,), dtype=np.float32)
        else:
            xyz = pts[:, :3]
            xyz_body = ((xyz - t) @ R).astype(np.float32)
            inten = np.zeros((len(xyz_body),), dtype=np.float32)
        header = msg.header
        fields = [PointField('x', 0, PointField.FLOAT32, 1),
                  PointField('y', 4, PointField.FLOAT32, 1),
                  PointField('z', 8, PointField.FLOAT32, 1),
                  PointField('intensity', 12, PointField.FLOAT32, 1)]
        out = pc2.create_cloud(header, fields,
                               np.hstack([xyz_body, inten[:, None]]))
        out.header.stamp = msg.header.stamp
        out.header.frame_id = 'body'
        self.pub_cloud.publish(out)
        odom_msg = Odometry()
        odom_msg.header = out.header
        odom_msg.pose.pose.position.x = float(t[0])
        odom_msg.pose.pose.position.y = float(t[1])
        odom_msg.pose.pose.position.z = float(t[2])
        # quaternion from R
        if tft is not None:
            q = tft.quaternion_from_matrix(
                np.vstack([np.hstack([R, np.zeros((3, 1))]),
                           [0, 0, 0, 1]]))
        else:
            q = [0, 0, 0, 1]
        odom_msg.pose.pose.orientation.x = float(q[0])
        odom_msg.pose.pose.orientation.y = float(q[1])
        odom_msg.pose.pose.orientation.z = float(q[2])
        odom_msg.pose.pose.orientation.w = float(q[3])
        self.pub_odom.publish(odom_msg)
        path = os.path.join(self.args.out_clouds, 'clouds', f'{self.idx:06d}.npz')
        np.savez_compressed(path, xyz=xyz_body, stamp=np.float64(stamp),
                            odom_dt=np.float64(dt))
        self.manifest.write(
            '{"idx": %d, "stamp": %.9f, "n_points": %d, "odom_dt": %.6f}\n'
            % (self.idx, stamp, len(xyz_body), dt))
        self.manifest.flush()
        self.last_stamp = stamp
        self.idx += 1
        self.published += 1

    def close(self):
        self.manifest.close()
        rospy.loginfo('[body_relay] published=%d skipped_no_odom=%d '
                      'skipped_duplicate=%d', self.published,
                      self.skipped_no_odom, self.skipped_duplicate)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cloud-topic', default='/cloud_registered')
    ap.add_argument('--odom-topic', default='/aft_mapped_to_init')
    ap.add_argument('--body-topic', default='/cloud_registered_body')
    ap.add_argument('--paired-odom-topic', default='/m_detector_paired_odom')
    ap.add_argument('--out-clouds', required=True)
    ap.add_argument('--max-dt', type=float, default=0.1)
    ap.add_argument('--queue-size', type=int, default=200000)
    ap.add_argument('--dedupe', action='store_true', default=True)
    ap.add_argument('--no-dedupe', dest='dedupe', action='store_false')
    args = ap.parse_args(rospy.myargv(argv=sys.argv)[1:])
    rospy.init_node('mdetector_body_relay', anonymous=False)
    relay = BodyRelay(args)
    rospy.on_shutdown(relay.close)
    rospy.spin()


if __name__ == '__main__':
    main()
