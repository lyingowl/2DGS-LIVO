#!/usr/bin/env python3
"""CPU probe: runtime-style fingerprints vs the frozen bag source index.

This does not run ATS.  It verifies the one thing the runtime recorder depends
on: for concrete bag records, the same ``topic+header+payload`` function used
by the live tap reproduces the precomputed index entry.  The two known
same-header/different-pose odometry groups are reported explicitly.

    /usr/bin/python3 scripts/tm_pair_live_source_probe.py \
        --bag output/s6_iso/derived_w1.bag \
        --index output/s6/tmr_preflight/pair_live_prepare/bag_index.json \
        --out output/s6/tmr_preflight/pair_live_prepare/source_match_probe.json
"""
import argparse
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
    header_parts,
    payload_fingerprint,
)

DEFAULT_BAG = ROOT / 'output/s6_iso/derived_w1.bag'
DEFAULT_INDEX = ROOT / 'output/s6/tmr_preflight/pair_live_prepare/bag_index.json'
DEFAULT_OUT = ROOT / 'output/s6/tmr_preflight/pair_live_prepare/source_match_probe.json'
DEFAULT_RECORDS = '4131,4132,4136,8224,8225,8228'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bag', default=str(DEFAULT_BAG))
    parser.add_argument('--index', default=str(DEFAULT_INDEX))
    parser.add_argument('--out', default=str(DEFAULT_OUT))
    parser.add_argument('--records', default=DEFAULT_RECORDS)
    args = parser.parse_args()

    index = json.loads(Path(args.index).read_text())
    if index.get('schema') != SCHEMA_BAG_INDEX:
        raise SystemExit('unexpected index schema')
    rows = {int(row['record_index']): row for row in index['records']}
    lookup = index.get('lookup') or {}
    targets = sorted({int(v) for v in args.records.split(',') if v.strip()})

    # Same-header groups with more than one distinct payload are the cases a
    # header-only matcher would mix.
    groups = {}
    for key, record_indices in lookup.items():
        kind, header_nsec, payload_sha = key.split('|', 2)
        groups.setdefault((kind, int(header_nsec)), set()).add(payload_sha)
    multi = [dict(kind=kind, header_nsec=header_nsec,
                  distinct_payloads=len(payloads))
             for (kind, header_nsec), payloads in groups.items()
             if len(payloads) > 1]

    import rosbag
    bag = rosbag.Bag(str(args.bag), 'r')
    try:
        connection_topics = {}
        for connection in bag._connections.values():
            for entry in bag._get_entries(connections=[connection]):
                connection_topics[entry.position] = connection.topic
        merged = heapq.merge(
            *[bag._get_entries(connections=[connection])
              for connection in bag._connections.values()],
            key=lambda entry: entry.time.to_nsec())
        observed = []
        for record_index, entry in enumerate(merged):
            if record_index not in targets:
                continue
            topic = connection_topics[entry.position]
            kind = 'rgb' if topic == '/rgb_img' else 'odom'
            message = bag._read_message(entry.position).message
            fingerprint = payload_fingerprint(kind, message)
            sec, nsec, stamp_float, header_nsec = header_parts(message)
            key = bag_lookup_key(kind, header_nsec, fingerprint['payload_sha256'])
            candidates = [int(v) for v in lookup.get(key, [])]
            declared = rows.get(int(record_index))
            observed.append(dict(
                record_index=int(record_index),
                topic=topic,
                kind=kind,
                header_time_sec=stamp_float,
                header_nsec=header_nsec,
                payload_md5=fingerprint['payload_md5'],
                payload_sha256=fingerprint['payload_sha256'],
                payload_bytes=fingerprint['payload_bytes'],
                lookup_key=key,
                candidate_record_indices=candidates,
                index_row_matches=(
                    declared is not None
                    and declared['payload_sha256'] == fingerprint['payload_sha256']
                    and int(declared['header_nsec_key']) == header_nsec),
                source_record_unique=(len(candidates) == 1),
            ))
            del message
    finally:
        bag.close()

    payload = dict(
        schema='tmr-pair-live-source-probe-v1',
        bag=index.get('bag'),
        index_records=index.get('record_count'),
        lookup_keys=len(lookup),
        same_header_multi_payload_groups=multi,
        same_header_multi_payload_group_count=len(multi),
        target_records=observed,
        semantics=('header-only matching is unsafe: the probe lists every '
                   'same-header group with distinct payloads; runtime evidence '
                   'uses the full topic+header+payload key'),
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True,
                              allow_nan=False) + '\n')
    print(json.dumps(dict(
        out=str(out),
        same_header_multi_payload_group_count=len(multi),
        target_records=len(observed),
        all_index_rows_match=all(row['index_row_matches'] for row in observed),
        all_source_unique=all(row['source_record_unique'] for row in observed),
    ), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
