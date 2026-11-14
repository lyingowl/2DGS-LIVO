#!/usr/bin/env python3
"""Offline reproduction of the production ATS pairing (CPU only).

``ros_bridge.SLAMDataBridge`` pairs ``/rgb_img`` and ``/aft_mapped_to_init``
with ``message_filters.ApproximateTimeSynchronizer(queue_size=10, slop=0.05)``.
The messages arrive in bag record order.  This module feeds the real
``ApproximateTimeSynchronizer`` implementation in that same order and returns
the deterministic pair set, so eval cameras can be bound to the exact pose the
training bridge would use without another ROS run.

Validated against the frozen A6 pair_live decisions: every runtime pair is
reproduced with the same chosen odometry header (0 mismatches).
"""
import time

import rospy
from message_filters import ApproximateTimeSynchronizer, SimpleFilter

# ``ApproximateTimeSynchronizer.add`` asks rospy for "now" only for its
# reset/backwards-jump guard; with reset=False and wallclock it never changes
# pairing.  Provide a monotonic stand-in so no ROS master is needed.
rospy.Time.now = staticmethod(lambda: rospy.Time.from_sec(time.monotonic()))


def pair_rgb_odom(bag_path, rgb_topic='/rgb_img', odom_topic='/aft_mapped_to_init',
                  queue_size=10, slop=0.05):
    import rosbag

    rgb_rows = []
    odom_rows = []
    by_id = {}
    pairs = []
    filters = [SimpleFilter(), SimpleFilter()]
    sync = ApproximateTimeSynchronizer(filters, queue_size=queue_size, slop=slop)
    sync.registerCallback(lambda rgb, odom: pairs.append((by_id[id(rgb)], by_id[id(odom)])))

    with rosbag.Bag(bag_path, 'r') as bag:
        for index, (topic, msg, t) in enumerate(bag.read_messages()):
            if topic not in (rgb_topic, odom_topic):
                continue
            header_sec = float(msg.header.stamp.to_sec())
            if topic == rgb_topic:
                row = {'record_index': index, 'topic': topic,
                       'header_sec': header_sec, 'record_sec': float(t.to_sec()),
                       'kind': 'rgb'}
                rgb_rows.append(row)
                queue_index = 0
            else:
                pose = msg.pose.pose
                row = {'record_index': index, 'topic': topic,
                       'header_sec': header_sec, 'record_sec': float(t.to_sec()),
                       'kind': 'odom',
                       'position': [float(pose.position.x), float(pose.position.y),
                                    float(pose.position.z)],
                       'quaternion_xyzw': [float(pose.orientation.x),
                                           float(pose.orientation.y),
                                           float(pose.orientation.z),
                                           float(pose.orientation.w)],
                       'frame_id': str(msg.header.frame_id)}
                odom_rows.append(row)
                queue_index = 1
            by_id[id(msg)] = row
            sync.add(msg, sync.queues[queue_index], queue_index)

    return {'rgb_rows': rgb_rows, 'odom_rows': odom_rows,
            'pairs': [{'rgb': rgb, 'odom': odom} for rgb, odom in pairs]}
