#!/usr/bin/env python3
"""SVC-D5 1x cloud+odom publisher with exact bag-record provenance.

Only ``/cloud_registered`` and ``/aft_mapped_to_init`` are published.  RGB is
read from the bag only to advance the original record timeline; it is never
published, so it cannot enter the detector.  A sidecar line (run id, bag hash,
record index, header stamp, header seq) is flushed before each publish; the
detector matches it with the existing wire-seq reader and never guesses
provenance from arrival order.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from utils.tmr_handshake import (  # noqa: E402
    BagRecord, BagRecordProvenanceWriter, TOPIC_MAP,
)

PUBLISH_TOPICS = {TOPIC_MAP['cloud'], TOPIC_MAP['odom']}


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _atomic_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    tmp.replace(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bag', required=True)
    ap.add_argument('--run-id', required=True)
    ap.add_argument('--bag-sha256', required=True)
    ap.add_argument('--provenance', required=True)
    ap.add_argument('--publish-log', required=True)
    ap.add_argument('--summary-file', required=True)
    ap.add_argument('--node-ready', required=True)
    ap.add_argument('--duration', type=float, default=60.0)
    ap.add_argument('--start-progress', type=float, default=0.0,
                    help='bag-progress seconds to start publishing from (fixed before the run)')
    ap.add_argument('--rate', type=float, default=1.0)
    ap.add_argument('--ready-timeout', type=float, default=30.0)
    ap.add_argument('--subscriber-timeout', type=float, default=15.0)
    args = ap.parse_args()

    import rosbag
    import rospy
    from nav_msgs.msg import Odometry
    from sensor_msgs.msg import PointCloud2

    ready = Path(args.node_ready)
    deadline = time.monotonic() + args.ready_timeout
    while not ready.is_file():
        if time.monotonic() > deadline:
            raise SystemExit('detector ready marker not found: %s' % ready)
        time.sleep(0.02)

    rospy.init_node('tm_dynamic_cloud_d5_replay', anonymous=True)
    pub = {
        TOPIC_MAP['cloud']: rospy.Publisher(TOPIC_MAP['cloud'], PointCloud2, queue_size=100),
        TOPIC_MAP['odom']: rospy.Publisher(TOPIC_MAP['odom'], Odometry, queue_size=100),
    }
    # Wait for the detector subscriptions before the first record.  rospy only
    # serializes (and increments its per-topic wire sequence) when a connection
    # exists; without this wait the predicted sequence could drift.
    deadline = time.monotonic() + args.subscriber_timeout
    while time.monotonic() < deadline:
        if all(pub[t].get_num_connections() > 0 for t in PUBLISH_TOPICS):
            break
        time.sleep(0.05)
    missing = [t for t in PUBLISH_TOPICS if pub[t].get_num_connections() == 0]
    if missing:
        raise SystemExit('no detector subscriber for %s after %.1fs'
                         % (','.join(sorted(missing)), args.subscriber_timeout))

    writer = BagRecordProvenanceWriter(args.provenance, run_id=args.run_id,
                                       bag_sha256=args.bag_sha256, origin_sec=0.0)
    log = open(args.publish_log, 'w')
    bag = rosbag.Bag(args.bag, 'r')
    started_unix = time.time()
    started_mono = time.monotonic()
    bag_start = None
    bag_origin = None
    wall_origin = None
    counts = {'cloud': 0, 'odom': 0, 'rgb_skipped': 0, 'other_skipped': 0,
              'before_start_skipped': 0, 'no_subscriber_skips': 0}
    publish_errors = 0
    last_progress = 0.0
    try:
        for index, (topic, msg, t) in enumerate(bag.read_messages()):
            bag_time = float(t.to_sec())
            if bag_start is None:
                bag_start = bag_time
            if bag_origin is None:
                if bag_time - bag_start < args.start_progress - 1e-9:
                    counts['before_start_skipped'] += 1
                    continue
                bag_origin = bag_time
                wall_origin = time.monotonic()
            progress = bag_time - bag_origin
            if progress > args.duration + 1e-9:
                break
            target = wall_origin + progress / args.rate
            delay = target - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            if topic not in PUBLISH_TOPICS:
                if topic == TOPIC_MAP['rgb']:
                    counts['rgb_skipped'] += 1
                else:
                    counts['other_skipped'] += 1
                last_progress = max(last_progress, progress)
                continue
            seq = None
            stamp = None
            try:
                stamp = float(msg.header.stamp.to_sec())
                seq = int(msg.header.seq)
            except (AttributeError, TypeError, ValueError):
                pass
            record = BagRecord(index=index, topic=topic, bag_time_sec=bag_time,
                               header_time_sec=stamp)
            pub_start = time.time()
            err = None
            wire_seq = None
            try:
                publisher = pub[topic]
                impl = publisher.impl
                with impl.c_lock:
                    if not impl.has_connections():
                        counts['no_subscriber_skips'] += 1
                        err = 'no_subscriber'
                    else:
                        # rospy overwrites Header.seq with its per-topic wire
                        # counter during serialization (rospy/msg.py).  Predict
                        # and declare that exact value before the payload is
                        # sent, then verify the rewrite (pf1_handshake pattern).
                        wire_seq = int(impl.seq) + 1
                        writer.record(record, header_time_sec=stamp, header_seq=wire_seq)
                        publisher.publish(msg)
                        if int(msg.header.seq) != wire_seq:
                            raise RuntimeError('rospy wire seq %r != predicted %r'
                                               % (msg.header.seq, wire_seq))
            except Exception as exc:
                publish_errors += 1
                err = str(exc)
            pub_end = time.time()
            key = 'cloud' if topic == TOPIC_MAP['cloud'] else 'odom'
            counts[key] += 1
            log.write(json.dumps(dict(
                bag_record_index=index, topic=topic, header_ts=stamp,
                header_seq=wire_seq, source_header_seq=seq,
                bag_time_sec=bag_time, bag_progress_sec=progress,
                scheduled_unix=time.time() + max(0.0, target - time.monotonic()),
                publish_start_unix=pub_start, publish_end_unix=pub_end,
                schedule_delay_ms=(pub_start - target) * 1e3,
                error=err,
            ), sort_keys=True) + '\n')
            log.flush()
            last_progress = max(last_progress, progress)
    finally:
        bag.close()
        writer.close()
        log.close()
    wall = time.monotonic() - started_mono
    summary = dict(
        schema='tmr-d5-replay-summary-v1', run_id=args.run_id,
        bag=str(args.bag), bag_sha256=args.bag_sha256,
        duration_arg_sec=args.duration, rate=args.rate,
        started_unix=started_unix, finished_unix=time.time(),
        wall_sec=wall, first_bag_time_sec=bag_start,
        start_progress_sec=args.start_progress, publish_bag_origin_sec=bag_origin,
        last_bag_progress_sec=last_progress,
        counts=counts, publish_errors=publish_errors,
        provenance=str(args.provenance),
        node_ready=str(ready),
        note='only /cloud_registered and /aft_mapped_to_init were published; rgb skipped',
    )
    _atomic_json(args.summary_file, summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if publish_errors == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
