#!/usr/bin/env python3
"""CROSS-C1 real-entry exclusion test (CPU, ROS python).

Uses the real derived bag, the real publisher provenance writer, the real
``BagRecordProvenanceReader`` and the frozen ``SourceSplitIndex`` resolver.
For every derived /rgb_img record it verifies:

  * the frozen split resolves only through (record index, topic, header, seq);
  * a wrong sequence or a wrong header fails closed (never falls over to a
    different row);
  * every frozen test identity resolves to ``test`` and never to ``train``;
  * the resolver does not depend on image_md5 (no new hash identity).

No GPU, no training, no ROS master.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--derived-bag', required=True)
    parser.add_argument('--identity', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--frozen-repo', required=True)
    parser.add_argument('--run-id', default='cross_c1_cpu_entry')
    args = parser.parse_args(argv)

    sys.path.insert(0, args.frozen_repo)

    import rosbag
    from utils.source_identity import SourceSplitIndex
    from utils.tmr_handshake import BagRecord, BagRecordProvenanceReader, BagRecordProvenanceWriter

    index = SourceSplitIndex.load(args.identity)
    records = []
    per_topic_seq = {}
    with rosbag.Bag(args.derived_bag, 'r') as bag:
        for pos, (topic, msg, t) in enumerate(bag.read_messages()):
            per_topic_seq[topic] = per_topic_seq.get(topic, 0) + 1
            records.append(dict(
                index=pos, topic=topic, msg=msg, t=float(t.to_sec()),
                header=float(msg.header.stamp.to_sec()),
                seq=per_topic_seq[topic]))

    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    prov_path = os.path.join(out_dir, '_cpu_provenance.jsonl')
    if os.path.exists(prov_path):
        os.remove(prov_path)
    writer = BagRecordProvenanceWriter(prov_path, run_id=args.run_id,
                                       bag_sha256='', origin_sec=records[0]['t'])
    for row in records:
        writer.record(BagRecord(index=row['index'], topic=row['topic'],
                                bag_time_sec=row['t'], header_time_sec=row['header']),
                      header_seq=row['seq'])
    writer.close()

    by_index = {row['index']: row for row in records}
    reader = BagRecordProvenanceReader(prov_path, run_id=args.run_id, bag_sha256='')
    fixed_rows = {int(r['record_index']): r for r in index.records.values()}

    resolved = {'train': 0, 'test': 0, 'unresolved': 0, 'wrong_split': 0,
                'wrong_header_rejected': 0, 'wrong_seq_rejected': 0,
                'md5_independent': 0, 'unknown_record_rejected': 0}
    by_record = {}
    for row in records:
        if row['topic'] != '/rgb_img':
            continue
        prov = reader.next('/rgb_img', row['header'], header_seq=row['seq'])
        identity, reason = index.resolve(None, prov)
        frozen = fixed_rows.get(row['index'])
        if identity is None:
            if frozen is not None:
                resolved['unresolved'] += 1
                by_record[row['index']] = {'resolved': False, 'reason': reason}
            continue
        if frozen is None:
            resolved['wrong_split'] += 1
            continue
        if identity['split'] != frozen['split']:
            resolved['wrong_split'] += 1
        else:
            resolved[identity['split']] += 1
        # md5 is not part of the identity; a random/different digest must not
        # change the resolution.
        identity2, reason2 = index.resolve('__not_a_real_md5__', prov)
        if identity2 is not None and identity2['split'] == identity['split']:
            resolved['md5_independent'] += 1
        by_record[row['index']] = {'resolved': True, 'split': identity['split'],
                                   'frame_index': identity['frame_index'],
                                   'source_ns': identity['source_ns']}

    # fail-closed probes on one real record
    probe = next(row for row in records if row['topic'] == '/rgb_img')
    r0 = BagRecordProvenanceReader(prov_path, run_id=args.run_id, bag_sha256='')
    good = r0.next('/rgb_img', probe['header'], header_seq=probe['seq'])
    # Reader consumes on success, so use a fresh reader for the probes.
    r2 = BagRecordProvenanceReader(prov_path, run_id=args.run_id, bag_sha256='')
    wrong_header = r2.next('/rgb_img', probe['header'] + 1.0, header_seq=probe['seq'])
    if wrong_header is None:
        resolved['wrong_header_rejected'] += 1
    r3 = BagRecordProvenanceReader(prov_path, run_id=args.run_id, bag_sha256='')
    wrong_seq = r3.next('/rgb_img', probe['header'], header_seq=probe['seq'] + 1000)
    if wrong_seq is None:
        resolved['wrong_seq_rejected'] += 1
    if good is not None:
        unknown = dict(good)
        unknown['bag_record_index'] = 99999999
        if index.resolve(None, unknown)[0] is None:
            resolved['unknown_record_rejected'] += 1

    expected_train = sum(1 for r in index.records.values() if r['split'] == 'train')
    expected_test = sum(1 for r in index.records.values() if r['split'] == 'test')
    checks = [
        {'name': 'all_frozen_rows_resolved',
         'ok': resolved['unresolved'] == 0,
         'detail': {'unresolved': resolved['unresolved']}},
        {'name': 'resolved_counts_match',
         'ok': resolved['train'] == expected_train and resolved['test'] == expected_test,
         'detail': {'resolved_train': resolved['train'],
                    'resolved_test': resolved['test'],
                    'expected_train': expected_train,
                    'expected_test': expected_test}},
        {'name': 'no_wrong_split', 'ok': resolved['wrong_split'] == 0},
        {'name': 'wrong_header_fails_closed',
         'ok': resolved['wrong_header_rejected'] == 1},
        {'name': 'wrong_seq_fails_closed',
         'ok': resolved['wrong_seq_rejected'] == 1},
        {'name': 'unknown_record_fails_closed',
         'ok': resolved['unknown_record_rejected'] == 1},
        {'name': 'identity_independent_of_md5',
         'ok': resolved['md5_independent'] == expected_train + expected_test},
        {'name': 'manifest_has_no_image_md5',
         'ok': all('image_md5' not in r for r in index.records.values())},
    ]
    payload = {
        'schema': 'cross-c1-real-entry-exclusion-v1',
        'ok': all(c['ok'] for c in checks),
        'checks': checks,
        'counts': resolved,
        'provenance_file': prov_path,
        'records': by_record,
    }
    with open(args.out, 'w') as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'ok': payload['ok'], 'counts': resolved,
                      'failed': [c['name'] for c in checks if not c['ok']]},
                     indent=2))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
