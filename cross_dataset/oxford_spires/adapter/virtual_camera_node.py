#!/usr/bin/python3
"""CROSS-D1 source camera adapter (ROS Noetic python).

Subscribes to the released bag's cam0 CompressedImage stream, decodes it once,
republishes the full-resolution image for FAST-LIVO2's VIO, and emits the frozen
virtual 320x240 pinhole view (same optical axis, fx=fy=160, cx=159.5, cy=119.5)
for the 2DGS training stream.  Header stamps are copied unchanged.

Frame decimation: every `--stride`-th frame is forwarded to both consumers so
the VIO load matches a 10 Hz camera stream; the stride is frozen in the run
protocol and recorded.
"""
import argparse
import json

import cv2
import numpy as np
import rospy
from sensor_msgs.msg import CompressedImage, Image


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--maps", required=True)
    ap.add_argument("--stride", type=int, default=2)
    ap.add_argument("--in-topic", default="/alphasense_driver_ros/cam0/debayered/image/compressed")
    ap.add_argument("--raw-topic", default="/oxford/cam0/image_raw")
    ap.add_argument("--virtual-topic", default="/rgb_img")
    ap.add_argument("--stats", required=True)
    a = ap.parse_args()

    m = np.load(a.maps)
    map_x = m["map_x"].astype(np.float32)
    map_y = m["map_y"].astype(np.float32)
    valid = m["valid"]
    h, w = map_x.shape

    rospy.init_node("cross_d1_camera_adapter", anonymous=False)
    pub_raw = rospy.Publisher(a.raw_topic, Image, queue_size=20)
    pub_virt = rospy.Publisher(a.virtual_topic, Image, queue_size=20)
    stats = {"received": 0, "published": 0, "first_stamp": None, "last_stamp": None,
             "stride": a.stride, "decode_fail": 0, "virtual_size": [w, h],
             "valid_pixels": int(valid.sum())}

    def cb(msg):
        stats["received"] += 1
        if (stats["received"] - 1) % a.stride != 0:
            return
        buf = np.frombuffer(bytes(msg.data), dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if img is None:
            stats["decode_fail"] += 1
            return
        if img.shape[1] != 1440 or img.shape[0] != 1080:
            stats["decode_fail"] += 1
            return
        stamp = msg.header.stamp
        raw = Image()
        raw.header = msg.header
        raw.height, raw.width = img.shape[:2]
        raw.encoding = "bgr8"
        raw.is_bigendian = 0
        raw.step = img.shape[1] * 3
        raw.data = img.tobytes()
        pub_raw.publish(raw)

        virt = cv2.remap(img, map_x, map_y, interpolation=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
        out = Image()
        out.header = msg.header
        out.height, out.width = h, w
        out.encoding = "bgr8"
        out.is_bigendian = 0
        out.step = w * 3
        out.data = virt.tobytes()
        pub_virt.publish(out)
        stats["published"] += 1
        if stats["first_stamp"] is None:
            stats["first_stamp"] = stamp.to_sec()
        stats["last_stamp"] = stamp.to_sec()
        if stats["published"] % 100 == 0:
            with open(a.stats, "w") as f:
                json.dump(stats, f, indent=2)

    rospy.Subscriber(a.in_topic, CompressedImage, cb, queue_size=200)
    rospy.on_shutdown(lambda: json.dump(stats, open(a.stats, "w"), indent=2))
    rospy.spin()


if __name__ == "__main__":
    main()
