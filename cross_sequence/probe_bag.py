#!/usr/bin/env python3
"""CROSS-C1 C1-0: read-only raw-bag metadata probe (CPU, no ROS node).

Reads the original FAST-LIVO2 input bag with the CPU ``rosbag`` library and
records the facts needed before any replay:

  * topic/type/count/first/last record time,
  * compressed RGB payload: actual decoded width/height/encoding and header
    stamp of a few samples,
  * LiDAR (livox CustomMsg) / IMU / /odom / VRPN UGV pose header clocks and
    counts, plus pose value ranges (units/frame diagnostics).

No playback, no estimator, no GPU, no writes outside ``--out``.
"""
import argparse
import json
import math
import os
import sys

import numpy as np

RGB_TOPIC = '/camera/color/image_raw/compressed'
VRPN_TOPIC = '/vrpn_client_node/UGV/pose'
LIDAR_TOPIC = '/livox/mid360/lidar'
IMU_TOPIC = '/livox/mid360/imu'
ODOM_TOPIC = '/odom'

TOPICS = (RGB_TOPIC, VRPN_TOPIC, LIDAR_TOPIC, IMU_TOPIC, ODOM_TOPIC)


def _header_sec(msg):
    try:
        return float(msg.header.stamp.to_sec())
    except (AttributeError, TypeError, ValueError):
        return None


def _frame_id(msg):
    try:
        return str(msg.header.frame_id)
    except AttributeError:
        return None


def _finite(values):
    return all(math.isfinite(float(v)) for v in values)


def decode_compressed(msg):
    import cv2
    raw = np.frombuffer(bytes(msg.data), dtype=np.uint8)
    image = cv2.imdecode(raw, cv2.IMREAD_UNCHANGED)
    if image is None:
        return None
    return {
        'width': int(image.shape[1]),
        'height': int(image.shape[0]),
        'channels': int(image.shape[2]) if image.ndim == 3 else 1,
        'format': str(getattr(msg, 'format', '')),
        'payload_bytes': int(raw.size),
        'header_sec': _header_sec(msg),
        'frame_id': _frame_id(msg),
    }


def probe(bag_path):
    import rosbag
    from collections import Counter, defaultdict

    counts = Counter()
    types = {}
    first = {}
    last = {}
    header_first = {}
    header_last = {}
    header_nonmonotonic = Counter()
    prev_header = {}
    rgb_samples = []
    vrpn_positions = []
    vrpn_quats = []
    lidar_points = []
    imu_samples = []
    odom_samples = []
    rgb_seen = 0

    with rosbag.Bag(bag_path, 'r') as bag:
        start = float(bag.get_start_time())
        end = float(bag.get_end_time())
        for topic, msg, t in bag.read_messages(topics=list(TOPICS)):
            ts = float(t.to_sec())
            counts[topic] += 1
            types.setdefault(topic, msg._type)
            first.setdefault(topic, ts)
            last[topic] = ts
            hs = _header_sec(msg)
            if hs is not None:
                header_first.setdefault(topic, hs)
                header_last[topic] = hs
                if topic in prev_header and hs < prev_header[topic] - 1e-9:
                    header_nonmonotonic[topic] += 1
                prev_header[topic] = hs
            if topic == RGB_TOPIC:
                # first, middle-ish and last payloads
                if rgb_seen == 0:
                    rgb_samples.append(dict(index=rgb_seen, **decode_compressed(msg)))
                elif rgb_seen in (10, 100):
                    rgb_samples.append(dict(index=rgb_seen, **decode_compressed(msg)))
                rgb_seen += 1
                if rgb_seen in (1, 2, 3):
                    pass
            elif topic == VRPN_TOPIC:
                p = msg.pose.position
                q = msg.pose.orientation
                vrpn_positions.append([p.x, p.y, p.z])
                vrpn_quats.append([q.x, q.y, q.z, q.w])
            elif topic == LIDAR_TOPIC:
                if len(lidar_points) < 3:
                    try:
                        lidar_points.append(int(msg.point_num))
                    except AttributeError:
                        lidar_points.append(None)
            elif topic == IMU_TOPIC:
                if len(imu_samples) < 3:
                    imu_samples.append(dict(header_sec=hs, frame_id=_frame_id(msg),
                                            linear_acceleration=[msg.linear_acceleration.x,
                                                                 msg.linear_acceleration.y,
                                                                 msg.linear_acceleration.z],
                                            angular_velocity=[msg.angular_velocity.x,
                                                              msg.angular_velocity.y,
                                                              msg.angular_velocity.z]))
            elif topic == ODOM_TOPIC:
                if len(odom_samples) < 2:
                    odom_samples.append(dict(
                        header_sec=hs, frame_id=_frame_id(msg),
                        child_frame_id=str(getattr(msg, 'child_frame_id', '')),
                        position=[msg.pose.pose.position.x, msg.pose.pose.position.y,
                                  msg.pose.pose.position.z]))

    # last RGB sample needs a second pass (streaming bag read); cheap enough to
    # capture only when the payload index equals the known count - 1.
    with rosbag.Bag(bag_path, 'r') as bag:
        total_rgb = counts[RGB_TOPIC]
        seen = 0
        for topic, msg, t in bag.read_messages(topics=[RGB_TOPIC]):
            if seen == total_rgb - 1:
                rgb_samples.append(dict(index=seen, **decode_compressed(msg)))
                break
            seen += 1

    pos = np.asarray(vrpn_positions, dtype=np.float64) if vrpn_positions else np.zeros((0, 3))
    quat = np.asarray(vrpn_quats, dtype=np.float64) if vrpn_quats else np.zeros((0, 4))
    quat_norm = np.linalg.norm(quat, axis=1) if len(quat) else np.zeros(0)
    steps = np.linalg.norm(np.diff(pos, axis=0), axis=1) if len(pos) > 1 else np.zeros(0)

    duration = end - start
    return {
        'schema': 'cross-c1-raw-bag-probe-v1',
        'bag_path': str(bag_path),
        'bag_size_bytes': int(os.path.getsize(bag_path)),
        'bag_start_sec': start,
        'bag_end_sec': end,
        'bag_duration_sec': duration,
        'topics': {
            topic: {
                'type': types.get(topic),
                'count': int(counts[topic]),
                'rate_hz': (float(counts[topic]) / duration if duration else None),
                'first_record_sec': first.get(topic),
                'last_record_sec': last.get(topic),
                'header_first_sec': header_first.get(topic),
                'header_last_sec': header_last.get(topic),
                'header_nonmonotonic': int(header_nonmonotonic[topic]),
                'frame_id': None,
            } for topic in TOPICS
        },
        'rgb_samples': rgb_samples,
        'vrpn': {
            'count': int(len(pos)),
            'frame_id': _frame_id_from_bag(bag_path, VRPN_TOPIC),
            'first_position': pos[0].tolist() if len(pos) else None,
            'last_position': pos[-1].tolist() if len(pos) else None,
            'position_min': pos.min(axis=0).tolist() if len(pos) else None,
            'position_max': pos.max(axis=0).tolist() if len(pos) else None,
            'step_median_m': float(np.median(steps)) if len(steps) else None,
            'step_p99_m': float(np.percentile(steps, 99)) if len(steps) else None,
            'step_max_m': float(steps.max()) if len(steps) else None,
            'quat_norm_min': float(quat_norm.min()) if len(quat_norm) else None,
            'quat_norm_max': float(quat_norm.max()) if len(quat_norm) else None,
            'all_finite': bool(_finite(pos.ravel())) if len(pos) else None,
        },
        'lidar_sample_point_num': lidar_points,
        'imu_samples': imu_samples,
        'odom_samples': odom_samples,
    }


def _frame_id_from_bag(bag_path, topic):
    import rosbag
    with rosbag.Bag(bag_path, 'r') as bag:
        for _topic, msg, _t in bag.read_messages(topics=[topic]):
            return _frame_id(msg)
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description='CROSS-C1 raw bag metadata probe')
    parser.add_argument('--bag', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    payload = probe(args.bag)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w') as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({
        'out': args.out,
        'duration_sec': payload['bag_duration_sec'],
        'counts': {k: v['count'] for k, v in payload['topics'].items()},
        'rgb_samples': payload['rgb_samples'],
        'vrpn_count': payload['vrpn']['count'],
    }, indent=2, sort_keys=True))


if __name__ == '__main__':
    raise SystemExit(main())
