#!/usr/bin/env python3
"""PF1-B2: minimal external publisher that gates the frozen bag on backend ready.

Sequence (no fixed-sleep guessing):

1. Publish the frozen startup prefix immediately so the first cloud and first
   synchronized camera reach the backend and bootstrap it.
2. Pause: publish nothing more.
3. Wait for the backend ready marker (``ready.json``) carrying this run id,
   bounded by ``--ready-timeout`` (default 30s); on timeout fail loudly.
4. Release the remaining records exactly once at 1x, using bag record times and
   the shared publication origin.  Stale/duplicate ready signals never retrigger.

``--plan-only`` reads the bag and prints the frozen prefix/remaining plan and
needs no ROS master; it is the CPU path used before a real run.

Run (bag reader interpreter):
  /usr/bin/python3 scripts/pf1_handshake.py --bag output/s6_iso/derived_w1.bag \
      --manifest output/s6/tmr_preflight/pf1_current_bag/manifest.json \
      --run-id <run> --out-dir output/s6/tmr_preflight/pf1_current_bag/run --plan-only
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.tmr_handshake import (  # noqa: E402
    BAG_PROVENANCE_FILE, BagMessageStream, BagRecordProvenanceWriter, PrefixReplayHandshake,
    RELEASE_PLAN_FILE, TOPIC_MAP, choose_prefix_end, poll_ready_marker,
    select_published_count, write_release_plan,
)


def write_run_plan(args, prefix, remaining, origin):
    """Write the release plan from the parsed publisher arguments.

    ``run_ros`` and the CPU contract check both call this function, so the
    optional explicit training budget is exercised through the real argument
    object rather than rebuilt by the caller.
    """
    return write_release_plan(
        args.out_dir or args.ready_dir, run_id=args.run_id, bag_path=args.bag,
        bag_sha256=args.bag_sha256, origin_sec=origin, prefix=prefix, remaining=remaining,
        rate=args.rate, target_progress_sec=args.target_progress,
        hard_limit_sec=args.hard_limit,
        deadline_offset_sec=args.deadline_offset_sec)


def window_expected_total(prefix, remaining, origin, target_progress_sec):
    """Expected published count under the same rule used by the stream."""
    return select_published_count(
        len(prefix),
        (float(r.bag_time_sec) - float(origin) for r in remaining),
        float(target_progress_sec))


def load_bag_records(bag_path):
    import rosbag
    from utils.tmr_handshake import BagRecord

    def header_sec(msg):
        try:
            return float(msg.header.stamp.to_sec())
        except (AttributeError, TypeError, ValueError):
            return None

    records = []
    with rosbag.Bag(bag_path, 'r') as bag:
        for index, (topic, msg, t) in enumerate(bag.read_messages()):
            records.append(BagRecord(index=index, topic=topic,
                                     bag_time_sec=float(t.to_sec()), header_time_sec=header_sec(msg)))
    return records


def split_records(records, manifest=None, prefix_ceiling=2.0):
    end = None
    if manifest and manifest.get('startup_prefix'):
        end = int(manifest['startup_prefix']['end_record_index'])
    if end is None or end < 0:
        end = choose_prefix_end(records, ceiling_sec=prefix_ceiling)['end_record_index']
    return records[:end + 1], records[end + 1:]


def plan(records, manifest=None):
    prefix, remaining = split_records(records, manifest)
    origin = min(r.bag_time_sec for r in records)
    base = min((r.bag_time_sec for r in remaining), default=None)
    return dict(
        total=len(records),
        prefix_count=len(prefix),
        remaining_count=len(remaining),
        prefix_last_index=(prefix[-1].index if prefix else None),
        prefix_end_progress_sec=(None if not prefix else prefix[-1].bag_time_sec - origin),
        remaining_first_index=(remaining[0].index if remaining else None),
        remaining_first_progress_sec=(None if base is None else base - origin),
        remaining_last_progress_sec=(None if base is None else remaining[-1].bag_time_sec - origin),
        origin_sec=origin,
    )


def run_ros(records, args):
    import rospy
    from rosbag import Bag  # noqa: F401 (ensures rosbag present)
    prefix, remaining = split_records(records, args._manifest)
    stream = BagMessageStream(args.bag)

    origin = (args._manifest or {}).get('publication_origin_sec')
    if origin is None:
        origin = min(r.bag_time_sec for r in records)
    # Declare the frozen bag origin/topic mapping and the exact first remaining
    # record before any payload leaves the publisher.  The backend reads this
    # plan when it writes ready, so the common deadline is anchored on the real
    # released record, not on a guessed prefix instant.
    plan = write_run_plan(args, prefix, remaining, origin)
    provenance = BagRecordProvenanceWriter(
        args.provenance_file or os.path.join(args.out_dir or args.ready_dir, BAG_PROVENANCE_FILE),
        run_id=args.run_id, bag_sha256=args.bag_sha256, origin_sec=origin)

    publishers = {}
    rospy.init_node('pf1_handshake', anonymous=True, disable_signals=True)
    for key, topic in TOPIC_MAP.items():
        publishers[key] = rospy.Publisher(topic, _msg_type(topic), queue_size=100)

    rospy.loginfo('[PF1] waiting for backend subscribers before prefix: %s',
                  ', '.join(sorted(publishers)))
    wait_for_subscribers(publishers, args.subscriber_timeout)
    rospy.loginfo('[PF1] backend subscribed; releasing frozen prefix')

    def publish(record):
        # Read exactly the requested record.  rospy overwrites Header.seq at
        # serialization with the publisher's monotonically increasing per-topic
        # counter (rospy/msg.py:serialize_message).  Predict that exact wire
        # sequence from the same publisher under its connection lock, declare
        # it before the payload is sent, then publish and verify the rewrite.
        message = stream.take(record.index)
        try:
            pub = publishers[record.key]
            impl = pub.impl
            with impl.c_lock:
                if not impl.has_connections():
                    # No subscriber means rospy does not serialize or increment
                    # its sequence; do not emit an unmatched sidecar record.
                    pub.publish(message)
                    return
                wire_seq = int(impl.seq) + 1
                provenance.record(record, header_seq=wire_seq)
                pub.publish(message)
                if int(message.header.seq) != wire_seq:
                    raise RuntimeError('rospy wire seq %r != predicted %r'
                                       % (message.header.seq, wire_seq))
        finally:
            del message

    stop_bag_time = float(origin) + float(args.target_progress)
    handshake = PrefixReplayHandshake(
        prefix, remaining, publish, time.monotonic, run_id=args.run_id,
        ready_timeout_sec=args.ready_timeout, rate=args.rate,
        stop_bag_time_sec=stop_bag_time)

    def poll_ready():
        return poll_ready_marker(args.ready_dir, args.run_id)

    try:
        handshake.start()
        rospy.loginfo('[PF1] published prefix: %d records; first remaining index=%s progress=%.6fs; '
                      'waiting for ready in %s', len(prefix), plan['first_remaining_index'],
                      plan['first_remaining_progress_sec'], args.ready_dir)
        phase = handshake.run_until_complete(poll_ready=poll_ready, sleep=rospy.sleep)
    finally:
        stream.close()
        provenance.close()
    report = handshake.report()
    window_expected = window_expected_total(
        prefix, remaining, origin, args.target_progress)
    report['release_plan'] = plan
    report['window_stop_bag_time_sec'] = stop_bag_time
    report['window_expected_published_total'] = int(window_expected)
    report['full_bag_record_count'] = len(records)
    report['short_window'] = True
    report['bag_provenance_summary'] = dict(run_id=args.run_id, bag_sha256=args.bag_sha256,
                                            file=provenance.path.name)
    _write_report(args.out_dir, report)
    rospy.loginfo('[PF1] handshake phase=%s released=%d/%d', report['phase'],
                  report['released_remaining'], report['remaining_count'])
    return report


def wait_for_subscribers(publishers, timeout_sec=30.0):
    """Wait until the backend has connected to every frozen input topic.

    The prefix is released immediately by design, so publishing it before the
    backend subscribes silently loses the bootstrap cloud/camera.  Connection
    counts are observed on the ROS graph (not a fixed sleep); no timeout is
    counted as measurement time because the common deadline starts at ready.
    """
    deadline = time.monotonic() + float(timeout_sec)
    while True:
        missing = sorted(key for key, pub in publishers.items()
                         if pub.get_num_connections() == 0)
        if not missing:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError('no backend subscriber for %s within %.1fs'
                               % (missing, float(timeout_sec)))
        time.sleep(0.05)


def _msg_type(topic):
    if topic == TOPIC_MAP['rgb']:
        from sensor_msgs.msg import Image
        return Image
    if topic == TOPIC_MAP['cloud']:
        from sensor_msgs.msg import PointCloud2
        return PointCloud2
    from nav_msgs.msg import Odometry
    return Odometry


def _write_report(out_dir, report):
    if not out_dir:
        return
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'handshake_report.json')
    with open(path, 'w') as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write('\n')


def handshake_exit_code(report):
    """A handshake is successful only when it completed and released the input."""
    if not report:
        return 1
    if report.get('phase') != 'complete':
        return 1
    if report.get('failure'):
        return 1
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description='PF1 startup-prefix / ready handshake publisher')
    parser.add_argument('--bag', required=True)
    parser.add_argument('--manifest', default='')
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--ready-dir', default='', help='directory holding the backend ready.json marker')
    parser.add_argument('--out-dir', default='')
    parser.add_argument('--ready-timeout', type=float, default=30.0)
    parser.add_argument('--subscriber-timeout', type=float, default=30.0,
                        help='max wait for backend topic connections before the prefix is released')
    parser.add_argument('--rate', type=float, default=1.0)
    parser.add_argument('--bag-sha256', default='',
                        help='Frozen bag sha256 declared in the release plan and per-record sidecar.')
    parser.add_argument('--provenance-file', default='',
                        help='Per-record sidecar written before each publish (default <out-dir>/bag_provenance.jsonl).')
    parser.add_argument('--target-progress', type=float, default=140.0,
                        help='Bag-progress target (seconds) used to select the published window.')
    parser.add_argument('--deadline-offset-sec', type=float, default=None,
                        help='explicit ready+offset training budget written into the release plan; '
                             'default keeps the legacy (target - first)/rate formula')
    parser.add_argument('--hard-limit', type=float, default=150.0,
                        help='Wall-clock hard limit (seconds after ready) used by the backend.')
    parser.add_argument('--plan-only', action='store_true')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if not args.ready_dir and not args.plan_only:
        # Default the ready marker dir next to the output for a self-contained run.
        args.ready_dir = args.out_dir or os.path.join(os.path.dirname(args.bag), 'pf1_ready')

    manifest = None
    if args.manifest:
        with open(args.manifest) as stream:
            manifest = json.load(stream)
    args._manifest = manifest

    if args.plan_only:
        # One pass over the small per-record metadata index (index/topic/bag
        # time); the plan both splits the prefix and counts the remaining input.
        records = load_bag_records(args.bag)
        result = plan(records, manifest)
        print(json.dumps(result, indent=2, sort_keys=True))
        if args.out_dir:
            os.makedirs(args.out_dir, exist_ok=True)
            with open(os.path.join(args.out_dir, 'handshake_plan.json'), 'w') as stream:
                json.dump(result, stream, indent=2, sort_keys=True)
                stream.write('\n')
        return

    records = load_bag_records(args.bag)
    report = run_ros(records, args)
    return handshake_exit_code(report)


if __name__ == '__main__':
    raise SystemExit(main())
