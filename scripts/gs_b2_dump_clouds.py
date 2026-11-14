#!/usr/bin/env python3
"""GS-B2/D2-A' step 2 (ROS Python 3.8): dump the bound S4 clouds from the bag.

Read-only CPU pass over ``output/s6_iso/derived_w1.bag``.  For every
``/cloud_registered`` message whose header stamp is in ``clouds_needed.json``
the xyz array is parsed exactly like ``ros_bridge._pc_callback_impl``
(uint8 reshape by point_step, x/y/z viewed as float32) and saved as an NPZ.

Run with the ROS Noetic system python, e.g.::

    source /opt/ros/noetic/setup.bash
    /usr/bin/python3 scripts/gs_b2_dump_clouds.py \
        --bag output/s6_iso/derived_w1.bag \
        --needed output/s6/gs_budget_b2/a_prime/depth/clouds_needed.json \
        --out-dir output/s6/gs_budget_b2/a_prime/depth/clouds

No ROS node is started, no topic is published and no new capture is run.
"""
import argparse
import hashlib
import json
import os

import numpy as np


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def main():
    import rosbag

    parser = argparse.ArgumentParser()
    parser.add_argument('--bag', required=True)
    parser.add_argument('--needed', required=True)
    parser.add_argument('--out-dir', required=True)
    args = parser.parse_args()

    needed = json.load(open(args.needed))
    wanted = {int(x) for x in needed['clouds']}
    os.makedirs(args.out_dir, exist_ok=True)

    bag_sha = sha256_file(args.bag)
    candidates = {}
    topic_sequence = 0
    scanned = 0
    missing_fields = 0
    with rosbag.Bag(args.bag, 'r') as bag:
        for _, msg, _ in bag.read_messages(topics=['/cloud_registered']):
            topic_sequence += 1
            scanned += 1
            ts_ns = int(msg.header.stamp.to_sec() * 1e9 + 0.5)
            if ts_ns not in wanted:
                continue
            field_map = {f.name: f.offset for f in msg.fields}
            if not all(k in field_map for k in ('x', 'y', 'z')):
                missing_fields += 1
                continue
            n = len(msg.data) // msg.point_step
            raw = np.frombuffer(msg.data, dtype=np.uint8).reshape(n, msg.point_step)
            xyz = raw[:, field_map['x']:field_map['x'] + 12].copy().view(np.float32).reshape(n, 3)
            # The bag carries several distinct /cloud_registered messages that
            # share one header stamp.  The bridge caches every copy and its
            # ``min(cache, key=|ts-query|)`` returns the *first* appended one on
            # a tie, so bag order (not last-write) is the production identity.
            candidates.setdefault(ts_ns, []).append(dict(
                xyz=xyz, points=int(n),
                header_ts=float(msg.header.stamp.to_sec()),
                topic_sequence=int(topic_sequence),
                point_step=int(msg.point_step),
                width=int(msg.width), height=int(msg.height),
                frame_id=str(msg.header.frame_id),
            ))

    written = {}
    duplicates = 0
    for ts_ns in sorted(candidates):
        group = candidates[ts_ns]
        if len(group) > 1:
            duplicates += 1
        entries = []
        for index, cand in enumerate(group):
            name = 'cloud_%d.npz' % ts_ns if index == 0 else 'cloud_%d__c%d.npz' % (ts_ns, index)
            np.savez_compressed(os.path.join(args.out_dir, name),
                                xyz=cand['xyz'],
                                header_ts=np.float64(cand['header_ts']))
            entries.append(dict(
                path=name, points=cand['points'],
                header_ts=cand['header_ts'],
                topic_sequence=cand['topic_sequence'],
                point_step=cand['point_step'],
                width=cand['width'], height=cand['height'],
                frame_id=cand['frame_id'],
            ))
        first = entries[0]
        written[str(ts_ns)] = dict(
            path=first['path'], points=first['points'],
            header_ts=first['header_ts'],
            topic_sequence=first['topic_sequence'],
            point_step=first['point_step'],
            width=first['width'], height=first['height'],
            frame_id=first['frame_id'],
            candidate_count=len(entries),
            candidates=entries,
        )
    report = dict(
        schema='gs-b2-cloud-dump-v1',
        bag=args.bag, bag_sha256=bag_sha,
        clouds_needed=len(wanted), clouds_written=len(written),
        clouds_scanned=scanned, missing_xyz_fields=missing_fields,
        stamps_with_multiple_messages=duplicates,
        missing_timestamps=sorted(int(k) for k in wanted if str(k) not in written)[:20],
        clouds=written,
        note='xyz parsed with the production ros_bridge uint8/point_step layout; '
             'no point-cloud coordinate transform is applied here.  When several '
             'bag messages share one header stamp the first in bag order is '
             'canonical (production cache tie-break); all copies are kept as '
             '__cN files and listed under candidates.',
    )
    with open(os.path.join(args.out_dir, 'index.json'), 'w') as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({k: report[k] for k in
                      ('bag_sha256', 'clouds_needed', 'clouds_written',
                       'clouds_scanned', 'missing_timestamps')}, indent=2))
    return 0 if len(written) == len(wanted) else 1


if __name__ == '__main__':
    raise SystemExit(main())
