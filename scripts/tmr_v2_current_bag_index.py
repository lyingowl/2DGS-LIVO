#!/usr/bin/env python3
"""One-pass CPU index of the current bag's RGB source identity and split.

Run with the ROS/system interpreter (rosbag is not installed in gs_env):

    /usr/bin/python3 scripts/tmr_v2_current_bag_index.py \
        --bag output/s6_iso/derived_w1.bag \
        --out output/s6/tmr_preflight/m2v/identity

The bag itself is never re-hashed: the frozen PF1 SHA256 is carried from the
frozen manifest.  Payloads are converted with the production
``utils.image_identity.ros_image_to_rgb`` implementation and dropped after each
RGB record, so the 1.5GB bag is not retained in memory.  No image quality,
PSNR, first/exit or model output is read.
"""
import argparse
import hashlib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.image_identity import (image_md5_uint8, ros_image_channels,  # noqa: E402
                                  ros_image_to_rgb)
from utils.tmr_handshake import TOPIC_MAP  # noqa: E402

BAG_SHA256 = 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1'
SCHEMA = 'tmr-v2-identity-split-v1'
PROBE_SCHEMA = 'tmr-v2-probe40-v1'
SPLIT_EVERY = 8
PROBE_START_SEC = 5.0
PROBE_END_SEC = 105.0
PROBE_SEGMENT_SEC = 2.5
PROBE_SEGMENTS = 40


def sha256_text(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def read_old_domains(path):
    with open(path) as stream:
        sampling = json.load(stream)
    train40 = set(sampling.get('train40', []))
    cal21 = {entry['image_md5'] for entry in sampling.get('cal21', [])
             if isinstance(entry, dict) and entry.get('image_md5')}
    hist60 = set(sampling.get('hist60', []))
    holdout = set(sampling.get('frozen_holdout_md5s', []))
    return dict(train40=train40, cal21=cal21, hist60=hist60, holdout=holdout,
                raw=sampling)


def refreeze_rows(rows, old_domains):
    """Recompute split from cached RGB records without re-reading the bag.

    Only the frozen holdout/CAL21 identities keep test priority.  HIST60 and the
    old train40 set keep the ordinal split and are reported as applicability, not
    forced to test.
    """
    refreshed = []
    for row in rows:
        current = dict(row)
        md5 = current['image_md5']
        domains = [name for name in ('train40', 'cal21', 'hist60', 'holdout')
                   if md5 in old_domains[name]]
        ordinal = int(current['rgb_source_ordinal'])
        base_split = 'test' if ordinal % SPLIT_EVERY == 0 else 'train'
        old_test_domain = any(name in domains for name in ('holdout', 'cal21'))
        current.update(
            old_domains=domains,
            base_split=base_split,
            split='test' if old_test_domain else base_split,
            split_overrides=(['old_holdout_test_priority']
                             if old_test_domain and base_split != 'test' else []),
            ambiguous=False,
            eligible=True)
        current.pop('source_ambiguity', None)
        refreshed.append(current)
    return refreshed


def validate_row_stride(record_index, width, encoding, step):
    """Record/reject the declared row stride instead of guessing channels."""
    channels = ros_image_channels(encoding)
    row_bytes = int(width) * channels
    step = int(step)
    if step != row_bytes:
        raise ValueError('unsupported ROS row stride at record %d: '
                         'step=%d expected=%d encoding=%s'
                         % (int(record_index), step, row_bytes, encoding))
    return step, row_bytes


def scan_bag(bag_path, origin_sec, old_domains):
    import rosbag

    rgb_topic = TOPIC_MAP['rgb']
    rows = []
    ordinal = 0
    global_index = 0
    payload_bytes = 0
    with rosbag.Bag(bag_path, 'r') as bag:
        for topic, msg, bag_time in bag.read_messages():
            index = global_index
            global_index += 1
            if topic != rgb_topic:
                del msg
                continue
            progress = float(bag_time.to_sec()) - float(origin_sec)
            payload_md5 = hashlib.md5(bytes(msg.data)).hexdigest()
            payload_bytes += len(msg.data)
            width = int(msg.width)
            height = int(msg.height)
            encoding = str(msg.encoding)
            step = int(getattr(msg, 'step', 0) or 0)
            step, row_bytes = validate_row_stride(index, width, encoding, step)
            rgb = ros_image_to_rgb(height, width, msg.data, encoding, step=step)
            image_md5 = image_md5_uint8(rgb)
            header_sec = None
            try:
                header_sec = float(msg.header.stamp.to_sec())
            except (AttributeError, TypeError, ValueError):
                pass
            base_split = 'test' if ordinal % SPLIT_EVERY == 0 else 'train'
            domains = []
            for name in ('train40', 'cal21', 'hist60', 'holdout'):
                if image_md5 in old_domains[name]:
                    domains.append(name)
            old_test_domain = any(name in domains for name in ('holdout', 'cal21'))
            split = 'test' if old_test_domain else base_split
            rows.append(dict(
                rgb_source_ordinal=ordinal,
                record_index=index,
                bag_time_sec=float(bag_time.to_sec()),
                bag_progress_sec=progress,
                header_time_sec=header_sec,
                ros_topic=topic,
                width=width,
                height=height,
                encoding=encoding,
                step=step,
                row_bytes=row_bytes,
                payload_md5=payload_md5,
                image_md5=image_md5,
                base_split=base_split,
                split=split,
                old_domains=domains,
                split_overrides=(['old_holdout_test_priority'] if old_test_domain
                                 and base_split != 'test' else []),
                ambiguous=False,
                eligible=True))
            ordinal += 1
            # Drop the payload/RGB explicitly before reading the next record.
            del msg, rgb
    return rows, dict(rgb_records=ordinal, global_records=global_index,
                      rgb_payload_bytes=payload_bytes, rgb_topic=rgb_topic)


def apply_duplicate_policy(rows):
    by_md5 = defaultdict(list)
    for row in rows:
        by_md5[row['image_md5']].append(row)
    ambiguous_groups = {}
    for md5, group in by_md5.items():
        if len(group) < 2:
            continue
        indices = [row['record_index'] for row in group]
        ambiguous_groups[md5] = indices
        for row in group:
            row['ambiguous'] = True
            row['eligible'] = False
            row['split'] = 'test'
            row['source_ambiguity'] = 'duplicate_image_md5_multiple_records'
    return ambiguous_groups


def build_probe(rows, old_domains):
    segments = []
    selected = []
    for index in range(PROBE_SEGMENTS):
        start = PROBE_START_SEC + index * PROBE_SEGMENT_SEC
        end = start + PROBE_SEGMENT_SEC
        candidates = [row for row in rows
                      if row['eligible'] and row['split'] == 'train'
                      and not row['ambiguous']
                      and start <= row['bag_progress_sec'] < end]
        denominator = sorted((row['image_md5'], row['record_index']) for row in candidates)
        denominator_hash = sha256_text(json.dumps(denominator, separators=(',', ':')))
        choice = None
        if candidates:
            choice = min(candidates, key=lambda row: (
                sha256_text('tmrv2:%s:%d' % (row['image_md5'], row['record_index'])),
                row['record_index']))
            selected.append(dict(
                image_md5=choice['image_md5'], record_index=choice['record_index'],
                rgb_source_ordinal=choice['rgb_source_ordinal'],
                bag_progress_sec=choice['bag_progress_sec'],
                segment_index=index, segment_start_sec=start, segment_end_sec=end,
                selection_hash=sha256_text('tmrv2:%s:%d' % (choice['image_md5'],
                                                            choice['record_index'])),
                old_domains=choice['old_domains']))
        segments.append(dict(
            segment_index=index, start_sec=start, end_sec=end,
            interval='[%g,%g)' % (start, end),
            candidate_count=len(candidates), denominator_sha256=denominator_hash,
            selected_image_md5=(None if choice is None else choice['image_md5']),
            selected_record_index=(None if choice is None else choice['record_index']),
            selection_hash=(None if choice is None else sha256_text(
                'tmrv2:%s:%d' % (choice['image_md5'], choice['record_index'])))))
    selected_ids = [(entry['image_md5'], entry['record_index']) for entry in selected]
    if len({md5 for md5, _ in selected_ids}) != len(selected_ids):
        raise ValueError('probe40 selected duplicate image identities')
    return dict(
        schema=PROBE_SCHEMA,
        rule='SHA256(UTF-8 "tmrv2:{image_md5}:{record_index}") minimum per equal 2.5s segment',
        window='[5,105) bag-progress seconds; left-closed/right-open; 40 segments',
        quality_filter='none; no PSNR/G/D or model behaviour is read',
        identity='image_md5 + bag record_index; frame_uid is run-local only',
        segment_sec=PROBE_SEGMENT_SEC,
        segments=segments,
        selected=selected,
        selected_count=len(selected),
        shortfall=PROBE_SEGMENTS - len(selected),
        empty_segments=[s['segment_index'] for s in segments if s['candidate_count'] == 0],
        selected_sha256=sha256_text(json.dumps(selected_ids, separators=(',', ':'))),
        max_first_exit_renders=2 * len(selected),
        terminal_render='one terminal batch over supported cameras',
        old_domains={name: sorted(values) for name, values in old_domains.items()
                     if name != 'raw'})


def build_manifest(rows, ambiguous_groups, bag_path, bag_sha256, origin_sec,
                   stats, old_domains, probe):
    old_test_names = ('cal21', 'holdout')
    old_train40 = old_domains['train40']
    hist60_rows = [row for row in rows if 'hist60' in row['old_domains']]
    old_test_to_new_train = sum(
        row['split'] == 'train' and any(name in row['old_domains'] for name in old_test_names)
        for row in rows)
    old_train_to_new_test = sum(
        row['split'] == 'test' and 'train40' in row['old_domains']
        for row in rows)
    ambiguous_md5 = sorted(ambiguous_groups)
    return dict(
        schema=SCHEMA,
        bag_path=str(bag_path),
        bag_sha256=bag_sha256,
        bag_sha256_source='frozen PF1 manifest; bag is not re-hashed in this pass',
        bag_size_bytes=os.path.getsize(str(bag_path)),
        publication_origin_sec=float(origin_sec),
        split_rule=dict(
            base='RGB source ordinal counted from 0; ordinal % 8 == 0 -> test, otherwise train',
            source_ordinal_zero_based=True,
            old_holdout='only frozen_holdout_md5s/CAL21 test priority',
            old_hist60='old identities retained; ordinal split applies (never forced test)',
            old_train40='old train40 identities retained; ordinal split applies',
            duplicate_md5='entire group forced test and marked ambiguous (not train-eligible)',
            provider='record_index + image_md5 must both match; missing/ambiguous is unknown',
            arrival_count_fallback=False),
        stream_stats=stats,
        counts=dict(
            rgb_records=len(rows),
            test=sum(row['split'] == 'test' for row in rows),
            train=sum(row['split'] == 'train' for row in rows),
            ambiguous=len(ambiguous_md5),
            train_eligible=sum(row['eligible'] and row['split'] == 'train' for row in rows),
            old_train40_rows=len(old_train40),
            old_test_to_new_train=old_test_to_new_train,
            old_train_to_new_test=old_train_to_new_test,
            cal21_rows=sum('cal21' in row['old_domains'] for row in rows),
            cal21_train=sum('cal21' in row['old_domains'] and row['split'] == 'train'
                            for row in rows),
            cal21_test=sum('cal21' in row['old_domains'] and row['split'] == 'test'
                           for row in rows),
            hist60_rows=len(hist60_rows),
            hist60_train=sum(row['split'] == 'train' for row in hist60_rows),
            hist60_test=sum(row['split'] == 'test' for row in hist60_rows),
            holdout_rows=sum('holdout' in row['old_domains'] for row in rows)),
        ambiguous_md5s=ambiguous_md5,
        ambiguous_groups=ambiguous_groups,
        old_domains={name: sorted(values) for name, values in old_domains.items()
                     if name != 'raw'},
        probe40=probe,
        records=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--bag', default=str(ROOT / 'output/s6_iso/derived_w1.bag'))
    parser.add_argument('--bag-sha256', default=BAG_SHA256)
    parser.add_argument('--out', required=True)
    parser.add_argument('--pf1-manifest',
                        default=str(ROOT / 'output/s6/tmr_preflight/pf1_current_bag/manifest.json'))
    parser.add_argument('--sampling-manifest',
                        default=str(ROOT / 'output/s6/tmr_r3b_delivery/sampling_manifest.json'))
    parser.add_argument('--from-cache', default=None,
                        help='Existing identity_split.json: re-freeze split from its '
                             'RGB records without scanning the bag again.')
    args = parser.parse_args(argv)
    with open(args.pf1_manifest) as stream:
        pf1 = json.load(stream)
    if pf1.get('bag_sha256') != args.bag_sha256:
        raise SystemExit('PF1 manifest hash does not match the declared bag hash')
    old_domains = read_old_domains(args.sampling_manifest)
    origin = float(pf1['publication_origin_sec'])
    if args.from_cache:
        with open(args.from_cache) as stream:
            cached = json.load(stream)
        if cached.get('schema') != SCHEMA:
            raise SystemExit('cached identity manifest schema mismatch')
        if cached.get('bag_sha256') != args.bag_sha256:
            raise SystemExit('cached identity bag hash does not match the declared bag hash')
        if abs(float(cached['publication_origin_sec']) - origin) > 1e-9:
            raise SystemExit('cached identity publication origin does not match PF1')
        rows = refreeze_rows(cached.get('records') or [], old_domains)
        stats = dict(cached.get('stream_stats') or {})
        stats.update(bag_rescanned=False, from_cache=str(args.from_cache))
        ambiguous_groups = apply_duplicate_policy(rows)
        probe = build_probe(rows, old_domains)
        manifest = build_manifest(rows, ambiguous_groups, args.bag, args.bag_sha256,
                                  origin, stats, old_domains, probe)
        manifest['derived_from'] = dict(mode='from_cache_refreeze',
                                         identity_manifest=str(args.from_cache),
                                         bag_rescanned=False)
        manifest['bag_sha256_source'] = (
            'cached identity manifest; bag not scanned or re-hashed in this pass')
    else:
        rows, stats = scan_bag(args.bag, origin, old_domains)
        ambiguous_groups = apply_duplicate_policy(rows)
        probe = build_probe(rows, old_domains)
        manifest = build_manifest(rows, ambiguous_groups, args.bag, args.bag_sha256,
                                  origin, stats, old_domains, probe)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    identity_path = out / 'identity_split.json'
    identity_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    (out / 'probe40.json').write_text(json.dumps(probe, indent=2, sort_keys=True) + '\n')
    identity_sha256 = hashlib.sha256(identity_path.read_bytes()).hexdigest()
    summary = dict(schema='tmr-v2-index-summary-v1', bag_sha256=args.bag_sha256,
                   counts=manifest['counts'], stream_stats=stats,
                   selected_count=probe['selected_count'],
                   selected_sha256=probe['selected_sha256'],
                   identity_split_sha256=identity_sha256,
                   bag_rescanned=(not bool(args.from_cache)),
                   from_cache=args.from_cache,
                   empty_segments=probe['empty_segments'],
                   identity_manifest=str(identity_path),
                   probe_manifest=str(out / 'probe40.json'))
    (out / 'index_summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n')
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
