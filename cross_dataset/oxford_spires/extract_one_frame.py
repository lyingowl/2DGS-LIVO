#!/usr/bin/python3
"""Extract a single cam0 JPEG frame (and one LiDAR scan) from the bag offline.

This is a file read, not a ROS replay: no master, no publisher, no derived
trajectory.  Used only to cross-check the two camera models on a known frame and
to study the raw PointCloud2 layout that produced the empty preprocessing.
"""
import argparse
import json
import os

import rosbag

ap = argparse.ArgumentParser()
ap.add_argument("--bag", required=True)
ap.add_argument("--stamp", type=float, required=True)
ap.add_argument("--outdir", required=True)
ap.add_argument("--lidar-after", action="store_true")
a = ap.parse_args()
os.makedirs(a.outdir, exist_ok=True)

IMG = "/alphasense_driver_ros/cam0/debayered/image/compressed"
LID = "/hesai/pandar"
got_img = None
got_lid = None
with rosbag.Bag(a.bag, "r") as bag:
    for topic, msg, t in bag.read_messages(topics=[IMG, LID], start_time=None):
        if topic == IMG and got_img is None and abs(msg.header.stamp.to_sec() - a.stamp) < 1e-6:
            with open(os.path.join(a.outdir, "cam0_%.6f.jpg" % a.stamp), "wb") as f:
                f.write(bytes(msg.data))
            got_img = msg.header.stamp.to_sec()
        if a.lidar_after and topic == LID and got_lid is None and got_img is not None and msg.header.stamp.to_sec() >= a.stamp:
            with open(os.path.join(a.outdir, "lidar_first.bin"), "wb") as f:
                f.write(bytes(msg.data))
            got_lid = {"stamp": msg.header.stamp.to_sec(), "width": msg.width,
                       "point_step": msg.point_step,
                       "fields": [{"name": x.name, "offset": x.offset, "datatype": x.datatype, "count": x.count} for x in msg.fields]}
        if got_img is not None and (not a.lidar_after or got_lid is not None):
            break
print(json.dumps({"image_stamp": got_img, "lidar": got_lid}, indent=1))
