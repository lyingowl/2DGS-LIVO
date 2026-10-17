#!/usr/bin/env python3
"""Build the PAIR-LIVE source-record index from the frozen current bag (CPU).

The index is the *only* allowed way for the runtime recorder to name a source
bag record.  It is keyed by ``kind|header_nsec|payload_sha256`` and retains all
matching record indices.  Byte-identical duplicate messages therefore remain an
equivalence class; this script never chooses one of them.

Run with ROS noetic's system interpreter (rosbag is not in the gs_env):

    /usr/bin/python3 scripts/tm_pair_live_bag_index.py \
        --bag output/s6_iso/derived_w1.bag \
        --out output/s6/tmr_preflight/pair_live_prepare/bag_index.json

No ROS master, GPU, publisher or ATS is started here.
"""
import argparse
import hashlib
import heapq
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils.tm_pair_live import (  # noqa: E402
    SCHEMA_BAG_INDEX,
    bag_lookup_key,
    payload_fingerprint,
    normalized_payload_fingerprint,
)
from utils.image_identity import (  # noqa: E402
    image_md5_uint8,
    ros_image_to_rgb,
)

DEFAULT_BAG = ROOT / 'output/s6_iso/derived_w1.bag'
DEFAULT_OUT = ROOT / 'output/s6/tmr_preflight/pair_live_prepare/bag_index.json'
RGB_TOPIC = '/rgb_img'
ODOM_TOPIC = '/aft_mapped_to_init'


def sha256_file(path, chunk=1 << 22):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        while True:
            block = stream.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def build_index(bag_path, rgb_topic=RGB_TOPIC, odom_topic=ODOM_TOPIC):
    import rosbag

    topic_kind = {rgb_topic: 'rgb', odom_topic: 'odom'}
    bag = rosbag.Bag(str(bag_path), 'r')
    try:
        connection_topics = {}
        for connection in bag._connections.values():
            for entry in bag._get_entries(connections=[connection]):
                connection_topics[entry.position] = connection.topic
        merged_entries = heapq.merge(
            *[bag._get_entries(connections=[connection])
              for connection in bag._connections.values()],
            key=lambda entry: entry.time.to_nsec())

        records = []
        lookup = {}
        lookup_normalized = {}
        observed = 0
        for record_index, entry in enumerate(merged_entries):
            topic = connection_topics[entry.position]
            observed += 1
            kind = topic_kind.get(topic)
            if kind is None:
                continue
            message = bag._read_message(entry.position).message
            fingerprint = payload_fingerprint(kind, message)
            normalized = normalized_payload_fingerprint(kind, message)
            if normalized:
                fingerprint.update(normalized)
            stamp = message.header.stamp
            header_nsec = int(stamp.secs) * 10**9 + int(stamp.nsecs)
            row = dict(
                record_index=int(record_index),
                kind=kind,
                topic=topic,
                bag_time_sec=float(entry.time.to_sec()),
                header_sec=int(stamp.secs),
                header_nsec=int(stamp.nsecs),
                header_time_sec=float(stamp.to_sec()),
                header_nsec_key=header_nsec,
                header_seq=int(getattr(message.header, 'seq', -1)),
                frame_id=str(getattr(message.header, 'frame_id', '')),
                **fingerprint,
            )
            if kind == 'rgb':
                raw = bytes(message.data)
                rgb = ros_image_to_rgb(
                    int(message.height), int(message.width), raw,
                    str(message.encoding), getattr(message, 'step', None))
                row.update(
                    width=int(message.width),
                    height=int(message.height),
                    encoding=str(message.encoding),
                    step=int(getattr(message, 'step', 0) or 0),
                    image_md5=image_md5_uint8(rgb),
                    image_identity='utils.image_identity.image_md5_uint8',
                )
            else:
                pose = message.pose.pose
                row.update(
                    position_xyz=[float(pose.position.x), float(pose.position.y),
                                  float(pose.position.z)],
                    quaternion_xyzw=[float(pose.orientation.x),
                                     float(pose.orientation.y),
                                     float(pose.orientation.z),
                                     float(pose.orientation.w)],
                )
            key = bag_lookup_key(kind, header_nsec, fingerprint['payload_sha256'])
            lookup.setdefault(key, []).append(int(record_index))
            if fingerprint.get('payload_sha256_normalized'):
                nkey = '%s|%d|%s' % (str(kind), int(header_nsec),
                                     fingerprint['payload_sha256_normalized'])
                lookup_normalized.setdefault(nkey, []).append(int(record_index))
            records.append(row)
            del message
        if observed != len(connection_topics):
            raise SystemExit('merged record count mismatch: %d != %d'
                             % (observed, len(connection_topics)))
        return dict(
            schema=SCHEMA_BAG_INDEX,
            bag=dict(
                path=str(Path(bag_path).resolve()),
                sha256=sha256_file(bag_path),
                size_bytes=int(Path(bag_path).stat().st_size),
                start_time_sec=float(bag.get_start_time()),
                end_time_sec=float(bag.get_end_time()),
                duration_sec=float(bag.get_end_time() - bag.get_start_time()),
                message_count=int(bag.get_message_count()),
            ),
            topics=dict(rgb=rgb_topic, odom=odom_topic),
            record_count=len(records),
            records=records,
            lookup=lookup,
            lookup_normalized=lookup_normalized,
            normalized_version=('odom-full-v2' if lookup_normalized else None),
            semantics=('key=kind|header_nsec|payload_sha256; normalized lookup '
                       'additionally ignores header.seq for odom; values are all '
                       'matching bag record indices. Multiple values are an '
                       'equivalence class, never a first/last guess.'),
        )
    finally:
        bag.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bag', default=str(DEFAULT_BAG))
    parser.add_argument('--out', default=str(DEFAULT_OUT))
    parser.add_argument('--rgb-topic', default=RGB_TOPIC)
    parser.add_argument('--odom-topic', default=ODOM_TOPIC)
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args()

    out = Path(args.out)
    if out.exists() and not args.overwrite:
        raise SystemExit('index exists (use --overwrite): %s' % out)
    index = build_index(args.bag, args.rgb_topic, args.odom_topic)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(index, indent=2, sort_keys=True,
                              allow_nan=False) + '\n')
    ambiguous = sum(1 for values in index['lookup'].values() if len(values) > 1)
    by_kind = {}
    for row in index['records']:
        by_kind[row['kind']] = by_kind.get(row['kind'], 0) + 1
    print(json.dumps(dict(
        out=str(out),
        bag_sha256=index['bag']['sha256'],
        records=index['record_count'],
        by_kind=by_kind,
        lookup_keys=len(index['lookup']),
        ambiguous_lookup_keys=ambiguous,
    ), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
