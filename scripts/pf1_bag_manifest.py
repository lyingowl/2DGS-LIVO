#!/usr/bin/env python3
"""PF1-B1: freeze the real input manifest for the current derived bag.

Reads the bag with the CPU rosbag library only (no ROS node, no playback, no
training).  Bag progress uses the bag record time; headers are recorded as
diagnostics and duplicate/non-monotonic headers are reported, never nearest-time
matched.  Emits a manifest plus an optional per-record CSV.

Run (bag reader interpreter):
  /usr/bin/python3 scripts/pf1_bag_manifest.py \
      --bag output/s6_iso/derived_w1.bag \
      --out output/s6/tmr_preflight/pf1_current_bag/manifest.json
"""
import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.tmr_handshake import (  # noqa: E402
    BagRecord, TOPIC_MAP, TOPIC_ORDER, DEFAULT_TARGETS_SEC,
    DEFAULT_PREFIX_CEILING_SEC, build_manifest, write_manifest,
)


def _header_sec(msg):
    header = getattr(msg, 'header', None)
    stamp = getattr(header, 'stamp', None)
    if stamp is None:
        return None
    try:
        return float(stamp.to_sec())
    except (AttributeError, TypeError, ValueError):
        return None


def read_records(bag_path, raw_size=False):
    import rosbag
    records = []
    with rosbag.Bag(bag_path, 'r') as bag:
        for index, (topic, msg, t) in enumerate(bag.read_messages()):
            if raw_size:
                records.append(BagRecord(index=index, topic=topic, bag_time_sec=float(t.to_sec()),
                                         header_time_sec=None))
            else:
                records.append(BagRecord(index=index, topic=topic, bag_time_sec=float(t.to_sec()),
                                         header_time_sec=_header_sec(msg)))
    return records


def sha256_file(path, chunk=1 << 20):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(chunk), b''):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description='Freeze PF1 bag manifest (CPU read-only)')
    parser.add_argument('--bag', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--coverage-csv', default='')
    parser.add_argument('--targets', default=','.join('%g' % t for t in DEFAULT_TARGETS_SEC))
    parser.add_argument('--prefix-ceiling-sec', type=float, default=DEFAULT_PREFIX_CEILING_SEC)
    parser.add_argument('--sha256', default='', help='inherit a verified hash instead of recomputing')
    parser.add_argument('--no-recompute-hash', action='store_true')
    args = parser.parse_args()

    targets = tuple(float(x) for x in args.targets.split(',') if x.strip())
    records = read_records(args.bag)
    if not records:
        raise SystemExit('empty bag: %s' % args.bag)

    if args.sha256:
        bag_hash = args.sha256
        hash_source = 'inherited_verified'
    elif args.no_recompute_hash:
        bag_hash = None
        hash_source = 'not_recomputed'
    else:
        bag_hash = sha256_file(args.bag)
        hash_source = 'recomputed'

    manifest = build_manifest(
        records, bag_path=os.path.abspath(args.bag), bag_sha256=bag_hash,
        bag_size_bytes=os.path.getsize(args.bag), targets_sec=targets,
        prefix_ceiling_sec=args.prefix_ceiling_sec)
    manifest['bag_sha256_source'] = hash_source
    manifest['bag_sha256_inherited'] = 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1'
    write_manifest(manifest, args.out)
    print('manifest ->', args.out)
    print('origin_sec=%.6f' % manifest['publication_origin_sec'])
    for name in TOPIC_ORDER:
        entry = manifest['topics'][name]
        print('  %-6s %-24s count=%d first=%s last=%s dup=%d nonmono=%d' % (
            name, entry['ros_topic'], entry['count'], entry['first_record_sec'],
            entry['last_record_sec'], entry['header_duplicate'], entry['header_nonmonotonic']))
    print('targets:', {t: manifest['target_alignment'][t] for t in manifest['target_alignment']})
    print('prefix: end_index=%d count=%d init_ok=%s' % (
        manifest['startup_prefix']['end_record_index'], manifest['startup_prefix']['record_count'],
        manifest['startup_prefix']['initialization_ok']))

    if args.coverage_csv:
        import csv
        with open(args.coverage_csv, 'w', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['bag_progress_sec', 'record_sec', 'topic', 'header_sec'])
            origin = manifest['publication_origin_sec']
            for record in records:
                writer.writerow(['%.6f' % (record.bag_time_sec - origin),
                                 '%.6f' % record.bag_time_sec, record.topic,
                                 '' if record.header_time_sec is None else '%.6f' % record.header_time_sec])
        print('coverage csv ->', args.coverage_csv)
    return manifest


if __name__ == '__main__':
    main()
