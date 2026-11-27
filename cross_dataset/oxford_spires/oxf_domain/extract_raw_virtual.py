#!/usr/bin/env python3
"""Extract the exact source frames of a UID list from the frozen global-8 bag.

Runs under the ROS Noetic system python (rosbag + cv2 only; no roscore, no
node, no network).  Offline bag file decoding is CPU work on already-recorded
input; it does not start ROS.

    PYTHONPATH=/opt/ros/noetic/lib/python3/dist-packages \
        /usr/bin/python3 extract_raw_virtual.py --uids uids.json --out DIR

Writes ``<out>/<uid>.npz`` with the debayered source image (uint8 BGR, full
1440x1080) decimated to the frozen virtual320 pinhole with the frozen
``virtual_to_fisheye`` maps, plus the raw header stamp.
"""
import argparse
import json
import os
import sys

import numpy as np
import cv2
import genpy
import rosbag

TOPIC = '/alphasense_driver_ros/cam0/debayered/image/compressed'
ROOT = '/home/zcyf/Project/2d-gaussian-splatting'
OX = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires')
BAG = os.path.join(OX, 'assets', 'downloads', 'bag0.bag')
MAPS = os.path.join(OX, 'projection', 'virtual_to_fisheye_maps.npz')


def stamp_from_uid(uid):
    frac = uid.split(':', 1)[1]
    sec, nsec = frac.split('.')
    return int(sec) + int(nsec) / 1e9


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--uids', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--tol', type=float, default=2e-6)
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    wanted = json.load(open(args.uids))
    targets = sorted((stamp_from_uid(u), u) for u in wanted)
    maps = np.load(MAPS)
    map_x = maps['map_x']
    map_y = maps['map_y']
    lo = targets[0][0] - args.tol
    hi = targets[-1][0] + args.tol
    found = {}
    scanned = 0
    with rosbag.Bag(BAG, 'r') as bag:
        for _topic, msg, _t in bag.read_messages(topics=[TOPIC],
                                                 start_time=genpy.Time(lo),
                                                 end_time=genpy.Time(hi)):
            scanned += 1
            stamp = msg.header.stamp.to_sec()
            for ts, uid in targets:
                if uid in found:
                    continue
                if abs(stamp - ts) <= args.tol:
                    buf = np.frombuffer(msg.data, dtype=np.uint8)
                    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
                    if img is None:
                        raise SystemExit('decode failed for %s' % uid)
                    virt = cv2.remap(img, map_x, map_y,
                                     interpolation=cv2.INTER_LINEAR,
                                     borderMode=cv2.BORDER_CONSTANT)
                    # Store only the virtual input used downstream (the full
                    # 1440x1080 raw frame would blow the 100 MiB output cap).
                    np.savez_compressed(
                        os.path.join(args.out, uid.replace(':', '_') + '.npz'),
                        virtual=virt, header_stamp=stamp, uid=uid)
                    found[uid] = float(stamp)
                    break
    missing = [u for _s, u in targets if u not in found]
    report = {'schema': 'oxf-domain-raw-extract-v1', 'bag': BAG,
              'topic': TOPIC, 'requested': len(targets),
              'found': len(found), 'missing': missing,
              'scanned_cam0_messages': scanned,
              'tolerance_sec': args.tol, 'maps': MAPS,
              'found_stamps': found}
    with open(os.path.join(args.out, 'extract_report.json'), 'w') as fh:
        json.dump(report, fh, indent=1)
    print(json.dumps({k: report[k] for k in
                      ('requested', 'found', 'missing',
                       'scanned_cam0_messages')}, indent=1))
    return 0 if not missing else 2


if __name__ == '__main__':
    if not hasattr(rosbag, 'Bag'):
        print('rosbag module unavailable', file=sys.stderr)
        sys.exit(3)
    sys.exit(main())
