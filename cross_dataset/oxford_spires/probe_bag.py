#!/usr/bin/python3
"""Probe the downloaded Oxford Keble-04 bag (ROS Noetic python).

Reads the bag index + a few messages only.  Records real topic types, rates,
CompressedImage format, and the Hesai PointCloud2 field layout/time unit so the
adapter is built against actual bytes, not assumptions.
"""
import json
import os
import struct
import sys

import rosbag

BAG = sys.argv[1] if len(sys.argv) > 1 else (
    "/home/zcyf/Project/2d-gaussian-splatting/output/cross_dataset/oxford_spires/assets/downloads/bag0.bag")
OUT = sys.argv[2] if len(sys.argv) > 2 else (
    "/home/zcyf/Project/2d-gaussian-splatting/output/cross_dataset/oxford_spires/bag_probe.json")

TOPICS = [
    "/alphasense_driver_ros/cam0/debayered/image/compressed",
    "/alphasense_driver_ros/imu",
    "/hesai/pandar",
]

bag = rosbag.Bag(BAG, "r")
info = bag.get_type_and_topic_info()
out = {"schema": "cross-d1-bag-probe-v1", "bag": BAG, "size_bytes": os.path.getsize(BAG),
       "start_time": bag.get_start_time(), "end_time": bag.get_end_time(),
       "duration_sec": bag.get_end_time() - bag.get_start_time(),
       "message_count": bag.get_message_count(),
       "topics": {}}
for t, ti in info.topics.items():
    out["topics"][t] = {"msg_type": ti.msg_type, "messages": ti.message_count,
                        "connections": ti.connections, "frequency": ti.frequency}
out["t0"] = None
samples = {t: [] for t in TOPICS}
for topic, msg, t in bag.read_messages(topics=TOPICS):
    if out["t0"] is None:
        out["t0"] = msg.header.stamp.to_sec() if hasattr(msg, "header") else t.to_sec()
    if len(samples[topic]) < 6:
        row = {"bag_time": t.to_sec(), "header_stamp": float(msg.header.stamp.to_sec()),
               "frame_id": getattr(msg.header, "frame_id", "")}
        if topic.endswith("compressed"):
            row.update({"format": msg.format, "bytes": len(msg.data),
                        "first_bytes_hex": msg.data[:4].hex()})
        elif topic == "/hesai/pandar":
            row.update({"width": msg.width, "height": msg.height, "point_step": msg.point_step,
                        "row_step": msg.row_step, "is_dense": msg.is_dense,
                        "fields": [{"name": f.name, "offset": f.offset, "datatype": f.datatype,
                                    "count": f.count} for f in msg.fields]})
            # decode first and last point of the first scan for the declared fields
            fmt_types = {1: ("b", 1), 2: ("B", 1), 3: ("h", 2), 4: ("H", 2), 5: ("i", 4), 6: ("I", 4),
                         7: ("f", 4), 8: ("d", 8)}
            def unpack_row(buf, base, fields):
                vals = {}
                for f in fields:
                    ch, sz = fmt_types[f.datatype]
                    if f.count == 1:
                        vals[f.name] = struct.unpack_from("<" + ch, buf, base + f.offset)[0]
                    else:
                        vals[f.name] = list(struct.unpack_from("<" + ch * f.count, buf, base + f.offset))
                return vals
            row["first_point"] = unpack_row(msg.data, 0, msg.fields)
            row["last_point"] = unpack_row(msg.data, (msg.width - 1) * msg.point_step, msg.fields)
        elif topic == "/alphasense_driver_ros/imu":
            row.update({"gyro": [msg.angular_velocity.x, msg.angular_velocity.y, msg.angular_velocity.z],
                        "acc": [msg.linear_acceleration.x, msg.linear_acceleration.y, msg.linear_acceleration.z]})
        samples[topic].append(row)
    if all(len(v) >= 6 for v in samples.values()):
        break
out["samples"] = samples
bag.close()

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w") as f:
    json.dump(out, f, indent=2)
print(json.dumps({k: out[k] for k in ("size_bytes", "start_time", "end_time", "duration_sec", "message_count")}, indent=1))
for t, ti in out["topics"].items():
    print(t, ti["msg_type"], ti["messages"], round(ti["frequency"] or 0, 2))
