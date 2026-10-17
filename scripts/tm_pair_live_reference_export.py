#!/usr/bin/env python3
"""Export the frozen PAIR-LIVE reference camera package (CPU only).

This script consumes only the already-recorded reference run.  It never starts
ROS, replay, training, CUDA, or the auxiliary depth path.  The selected
RGB/odometry records are taken from ``pair_live.jsonl`` (the production ATS
callback output), then re-read from the original bag so that payload, image,
pose, and intrinsic evidence can be recomputed independently.

Run with the system interpreter that has ROS noetic's ``rosbag`` and OpenCV:

    /usr/bin/python3 scripts/tm_pair_live_reference_export.py \
        --capture-dir output/s6/tmr_preflight/pair_live_prepare/reference_r1 \
        --out-dir output/s6/tmr_preflight/pair_live_prepare/reference_r1/reference_package

The package is written only after the complete 40-image gate passes.  A
Provider decision of ``rejected/stale`` is retained as a limitation of this
CPU reference run; it is not promoted to a training-admission result.
"""
import argparse
import hashlib
import io
import json
import math
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
import rosbag
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from utils.image_identity import image_md5_uint8, ros_image_to_rgb  # noqa: E402

SCHEMA = 'tmr-pair-live-reference-cameras-v1'
VERIFY_SCHEMA = 'tmr-pair-live-reference-verification-v1'
BUNDLE_SCHEMA = 'tmr-pair-live-reference-bundle-v1'
RGB_TOPIC = '/rgb_img'
ODOM_TOPIC = '/aft_mapped_to_init'
POSE_CHAIN = 'lidar_legacy'
IDENTITY_HASH = 'be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5'
EXPECTED = {
    'capture_meta': 'f831dd756628fe7ac45150e28604b002d7abcad1d9b896812658a5e708eb10a8',
    'pair_live': '05a4482db6ed20343dc56222dbf2a4c4de2e70c7c17ff235e018be571e08d250',
    'summary': '1ecf6903ec5c08daa0c2e3e28a7e69efba977e728dfec489a5e1ed6dfd3ebc2a',
    'bag': 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1',
    'bag_index': 'c3ee8d709f6688cdee47d42cf2210a233a8f3dd015a8565d88aa24bec154d90f',
    'frozen': '38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4',
    'split': '8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f',
    'calibration': 'a97e2b0af0a967b0873f9bbdf999593e75832f33f841e612752151193f8c1a0d',
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(str(path), 'rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def md5_bytes(value):
    return hashlib.md5(value).hexdigest()


def canonical_sha256(value):
    return sha256_bytes(json.dumps(
        value, sort_keys=True, separators=(',', ':'), allow_nan=False
    ).encode('utf-8'))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True,
                               allow_nan=False) + '\n')


def finite_matrix(value, shape):
    arr = np.asarray(value, dtype=np.float64)
    if arr.shape != shape or not np.all(np.isfinite(arr)):
        return None
    return arr


def validate_se3(matrix, name):
    arr = finite_matrix(matrix, (4, 4))
    if arr is None:
        return False, '%s is not finite 4x4' % name
    if np.abs(arr[3] - np.array([0.0, 0.0, 0.0, 1.0])).max() > 1e-9:
        return False, '%s bottom row is not [0,0,0,1]' % name
    R = arr[:3, :3]
    if (np.abs(R @ R.T - np.eye(3)).max() > 1e-5
            or abs(float(np.linalg.det(R)) - 1.0) > 1e-5):
        return False, '%s is not a rotation' % name
    return True, ''


def validate_intrinsics(fx, fy, cx, cy, width, height):
    values = (float(fx), float(fy), float(cx), float(cy))
    if not all(math.isfinite(v) for v in values):
        return False, 'intrinsics are not finite'
    if fx <= 0 or fy <= 0:
        return False, 'focal lengths are not positive'
    if not (0 < cx < width and 0 < cy < height):
        return False, 'principal point outside image'
    return True, ''


def quaternion_to_rotation(qx, qy, qz, qw):
    x, y, z, w = float(qx), float(qy), float(qz), float(qw)
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w,
         2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z,
         2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w,
         1 - 2 * x * x - 2 * y * y],
    ], dtype=np.float64)


def odom_to_matrix(msg):
    p = msg.pose.pose.position
    q = msg.pose.pose.orientation
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = quaternion_to_rotation(q.x, q.y, q.z, q.w)
    T[:3, 3] = [float(p.x), float(p.y), float(p.z)]
    return T


def scaled_intrinsics(calib, width, height):
    sx = float(width) / float(calib['width'])
    sy = float(height) / float(calib['height'])
    return dict(
        fx=float(calib['fx']) * sx,
        fy=float(calib['fy']) * sy,
        cx=float(calib['cx']) * sx,
        cy=float(calib['cy']) * sy,
        sx=sx, sy=sy,
        calib_width=int(calib['width']),
        calib_height=int(calib['height']),
        image_width=int(width),
        image_height=int(height),
    )


def max_abs(left, right):
    return float(np.abs(np.asarray(left, dtype=np.float64)
                        - np.asarray(right, dtype=np.float64)).max())


def load_calibration(path):
    raw = yaml.safe_load(Path(path).read_text()) or {}
    intr = raw.get('intrinsics') or {}
    calib = dict(
        path=str(Path(path).resolve()),
        sha256=sha256_file(path),
        fx=float(intr['fx']), fy=float(intr['fy']),
        cx=float(intr['cx']), cy=float(intr['cy']),
        width=int(intr['width']), height=int(intr['height']),
    )
    ok, reason = validate_intrinsics(
        calib['fx'], calib['fy'], calib['cx'], calib['cy'],
        calib['width'], calib['height'])
    if not ok:
        raise ValueError(reason)
    T = finite_matrix(raw.get('T_lidar_camera'), (4, 4))
    if T is None:
        raise ValueError('T_lidar_camera is not finite 4x4')
    ok, reason = validate_se3(T, 'T_lidar_camera')
    if not ok:
        raise ValueError(reason)
    calib['T_lidar_camera'] = T
    return calib


def serialized_odom_bytes(msg):
    stream = io.BytesIO()
    msg.serialize(stream)
    return stream.getvalue()


def read_pair_run(path):
    pairs = []
    decisions = []
    schemas = {}
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        schema = row.get('schema')
        schemas[schema] = schemas.get(schema, 0) + 1
        if schema == 'tmr-pair-live-pair-v1':
            pairs.append(row)
        elif schema == 'tmr-pair-live-decision-v1':
            decisions.append(row)
    return pairs, decisions, schemas


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--capture-dir',
        default=str(ROOT / 'output/s6/tmr_preflight/pair_live_prepare/reference_r1'))
    parser.add_argument('--out-dir', default=None)
    parser.add_argument('--bag', default=str(ROOT / 'output/s6_iso/derived_w1.bag'))
    parser.add_argument(
        '--bag-index',
        default=str(ROOT / 'output/s6/tmr_preflight/pair_live_prepare/'
                    'bag_index.json'))
    parser.add_argument(
        '--frozen',
        default=str(ROOT / 'output/s6/tmr_preflight/post_n5/kf_e/'
                    'frozen_test40.json'))
    parser.add_argument(
        '--split',
        default=str(ROOT / 'output/s6/tmr_preflight/m2v/identity/'
                    'identity_split.json'))
    parser.add_argument('--calib',
                        default=str(ROOT / 'config/pinhole_m3dgr.yaml'))
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()

    capture_dir = Path(args.capture_dir).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (
        capture_dir / 'reference_package')
    meta_path = capture_dir / 'capture_meta.json'
    pair_path = capture_dir / 'pair_live.jsonl'
    summary_path = capture_dir / 'pair_live.jsonl.summary.json'

    failures = []
    notes = []

    def check(condition, message):
        if not condition:
            failures.append(message)

    # Input hashes and immutable source identities.
    hashes = dict(
        capture_meta=sha256_file(meta_path),
        pair_live=sha256_file(pair_path),
        summary=sha256_file(summary_path),
        bag=sha256_file(args.bag),
        bag_index=sha256_file(args.bag_index),
        frozen=sha256_file(args.frozen),
        split=sha256_file(args.split),
        calibration=sha256_file(args.calib),
    )
    for key, expected in EXPECTED.items():
        check(hashes[key] == expected,
              '%s hash mismatch: %s != %s' % (key, hashes[key], expected))

    meta = json.loads(meta_path.read_text())
    summary = json.loads(summary_path.read_text())
    frozen = json.loads(Path(args.frozen).read_text())
    split = json.loads(Path(args.split).read_text())
    index = json.loads(Path(args.bag_index).read_text())
    calib = load_calibration(args.calib)

    check(meta.get('schema') == 'tmr-pair-live-capture-v1',
          'unexpected capture meta schema')
    check(meta.get('evidence_valid') is True,
          'capture meta evidence_valid is not true')
    check(meta.get('use_sim_time') is True,
          'capture meta use_sim_time is not true')
    check(meta.get('fixed_test_source') == 'frozen_manifest',
          'fixed_test_source is not frozen_manifest')
    check(meta.get('cuda_visible_devices') == '',
          'capture was not CPU-only')
    check(meta.get('auxiliary_lidar_depth_binding')
          == 'disabled_for_cpu_reference_capture',
          'auxiliary depth binding was not disabled')

    # Frozen list and split contract.
    check(frozen.get('frozen_count') == 40,
          'frozen_count is not 40')
    check(frozen.get('identity_list_sha256') == IDENTITY_HASH,
          'frozen identity hash mismatch')
    check(frozen.get('source_split_sha256') == hashes['split'],
          'frozen source split hash mismatch')
    check(frozen.get('bag_sha256') == hashes['bag'],
          'frozen bag hash mismatch')
    identities = frozen.get('identities') or []
    check(len(identities) == 40, 'frozen identities length is not 40')
    frozen_records = [int(row['record_index']) for row in identities]
    check(len(set(frozen_records)) == 40,
          'frozen record indices are not unique')
    check(len({row['image_md5'] for row in identities}) == 40,
          'frozen image identities are not unique')
    frozen_by_record = {int(row['record_index']): row for row in identities}
    split_by_record = {
        int(row['record_index']): row for row in (split.get('records') or [])}
    for record in frozen_records:
        row = frozen_by_record[record]
        split_row = split_by_record.get(record)
        check(split_row is not None, 'record %d missing from split' % record)
        if split_row is not None:
            check(split_row.get('split') == 'test',
                  'record %d is not split=test' % record)
            check(split_row.get('image_md5') == row['image_md5'],
                  'split image hash mismatch for %d' % record)
            check(split_row.get('payload_md5') == row['payload_md5'],
                  'split payload hash mismatch for %d' % record)
            check(split_row.get('ros_topic') == RGB_TOPIC,
                  'split topic mismatch for %d' % record)

    # Pair rows and Provider decisions.
    pairs, decisions, schemas = read_pair_run(pair_path)
    check(schemas.get('tmr-pair-live-pair-v1') == 2789,
          'pair row count is not 2789')
    check(schemas.get('tmr-pair-live-decision-v1') == 2789,
          'decision row count is not 2789')
    check(schemas.get('tmr-pair-live-meta-v1') == 1,
          'pair meta row count is not 1')
    check(schemas.get('tmr-pair-live-summary-v1') == 1,
          'pair summary row count is not 1')

    decision_by_pair = {}
    for row in decisions:
        decision_by_pair.setdefault(row.get('pair_id'), []).append(row)
    check(all(len(v) == 1 for v in decision_by_pair.values()),
          'a pair does not have exactly one Provider decision')

    selected_by_record = {record: [] for record in frozen_records}
    for pair in pairs:
        image_record = int((pair.get('source_candidate_records_rgb') or [0])[0])
        if image_record in selected_by_record:
            selected_by_record[image_record].append(pair)

    selected_pairs = []
    for record in frozen_records:
        matches = selected_by_record[record]
        check(len(matches) == 1,
              'record %d has %d selected pairs' % (record, len(matches)))
        if len(matches) != 1:
            continue
        pair = matches[0]
        selected_pairs.append(pair)
        rgb_candidates = pair.get('source_candidate_records_rgb') or []
        odom_candidates = pair.get('source_candidate_records_odom') or []
        check(rgb_candidates == [record],
              'record %d RGB source candidate is not unique' % record)
        check(len(odom_candidates) == 1,
              'record %d odom source candidate is not unique' % record)
        check(pair.get('source_record_unique_rgb') is True,
              'record %d RGB source is not unique' % record)
        check(pair.get('source_record_unique_odom') is True,
              'record %d odom source is not unique' % record)
        check(pair.get('source_equivalence_rgb') == 'unique',
              'record %d RGB source is not equivalence=unique' % record)
        check(pair.get('source_equivalence_odom') == 'unique',
              'record %d odom source is not equivalence=unique' % record)
        check(pair.get('runtime_object_present_rgb') is True,
              'record %d RGB runtime object missing' % record)
        check(pair.get('runtime_object_present_odom') is True,
              'record %d odom runtime object missing' % record)
        check(pair.get('runtime_odom_conflict') is False,
              'record %d has a runtime odom conflict' % record)
        check(pair.get('time_mode') == 'header',
              'record %d did not use header time' % record)
        decision = decision_by_pair.get(pair.get('pair_id')) or []
        check(len(decision) == 1,
              'record %d does not have one decision' % record)
        if decision:
            check(decision[0].get('decision') == 'rejected',
                  'record %d decision is not rejected' % record)
            check(decision[0].get('reason') == 'stale',
                  'record %d decision reason is not stale' % record)

    check(len(selected_pairs) == 40,
          'selected pair count is not 40')
    check(len({p['pair_id'] for p in selected_pairs}) == 40,
          'selected pair ids are not unique')
    pair_ids = sorted(p['pair_id'] for p in selected_pairs)
    check(len(pair_ids) == len(set(pair_ids)),
          'selected pair id duplication')

    pair_evidence = meta.get('pair_evidence') or {}
    check(pair_evidence.get('frozen_identities_seen') == 40,
          'pair evidence frozen_identities_seen is not 40')
    check(pair_evidence.get('frozen_identities_missing') == [],
          'pair evidence reports missing frozen identities')
    check(pair_evidence.get('runtime_odom_conflicts') == 0,
          'pair evidence reports runtime odom conflicts')
    evidence_rows = pair_evidence.get('per_frozen_image') or []
    check(len(evidence_rows) == 40,
          'pair evidence per_frozen_image length is not 40')
    evidence_by_md5 = {row.get('image_md5'): row for row in evidence_rows}
    for row in identities:
        evidence = evidence_by_md5.get(row['image_md5'])
        check(evidence is not None,
              'record %d missing from pair evidence' % row['record_index'])
        if evidence is not None:
            check(len(evidence.get('pair_ids') or []) == 1,
                  'record %d has multiple evidence pair ids'
                  % row['record_index'])
            check(len(evidence.get('source_candidate_records_rgb') or []) == 1,
                  'record %d evidence RGB candidates are not unique'
                  % row['record_index'])
            check(len(evidence.get('source_candidate_records_odom') or []) == 1,
                  'record %d evidence odom candidates are not unique'
                  % row['record_index'])

    # Capture-level shutdown and recorder counters.  The recorder omits zero
    # counters from its summary; normalize absent keys to zero explicitly.
    shutdown = meta.get('shutdown') or {}
    recorder = meta.get('recorder') or {}
    for key in ('gate_stopped', 'provider_stopped', 'provider_shutdown',
                'terminal_closed'):
        check(shutdown.get(key) is True, 'shutdown.%s is not true' % key)
    check(shutdown.get('errors') == [], 'shutdown errors are not empty')
    check(shutdown.get('capture_error') is None,
          'capture_error is not null')
    check(recorder.get('closed') is True, 'recorder is not closed')
    check(recorder.get('evidence_valid') is True,
          'recorder evidence_valid is not true')
    check(recorder.get('pairs') == 2789, 'recorder pair count is not 2789')
    check(recorder.get('pair_missing_runtime', 0) == 0,
          'pair_missing_runtime is not zero')
    for key in ('write_errors', 'write_after_close', 'observe_after_close',
                'recorder_errors', 'conflict_map_evicted'):
        check(int(recorder.get(key, 0)) == 0,
              'recorder %s is not zero/absent' % key)
    check(int(recorder.get('runtime_odom_conflicts', 0)) == 0,
          'recorder runtime_odom_conflicts is not zero')
    check(int(summary.get('pairs', 0)) == 2789,
          'summary pair count is not 2789')
    check(int(summary.get('pair_missing_runtime', 0)) == 0,
          'summary pair_missing_runtime is not zero')
    check(int(summary.get('runtime_odom_conflicts', 0)) == 0,
          'summary runtime_odom_conflicts is not zero')
    check(meta.get('bag', {}).get('return_code') == 0,
          'bag return code is not zero')
    check(meta.get('bag', {}).get('requested_duration_sec') == 140.0,
          'bag requested duration is not 140 s')
    check(meta.get('bag', {}).get('rate') == 1.0,
          'bag rate is not 1x')

    # Source index cross-checks.
    check(index.get('schema') == 'tmr-pair-live-bag-index-v1',
          'unexpected bag index schema')
    check(index.get('bag', {}).get('sha256') == hashes['bag'],
          'bag index bag hash mismatch')
    check(index.get('bag', {}).get('message_count') == 11718,
          'bag index message_count is not 11718')
    check(index.get('record_count') == len(index.get('records') or []),
          'bag index record_count does not match records')
    index_by_record = {}
    for row in index.get('records') or []:
        index_by_record.setdefault(int(row['record_index']), []).append(row)
    for record in frozen_records:
        check(len(index_by_record.get(record) or []) == 1,
              'index record %d is not unique' % record)

    # Read only the selected records from the original bag.  record_index is
    # the global bag message index, not a topic-local ordinal.
    targets = {}
    for pair in selected_pairs:
        rgb_record = int(pair['source_candidate_records_rgb'][0])
        odom_record = int(pair['source_candidate_records_odom'][0])
        targets[rgb_record] = ('rgb', pair)
        targets[odom_record] = ('odom', pair)
    raw_messages = {}
    bag = rosbag.Bag(str(Path(args.bag).resolve()), 'r')
    try:
        check(bag.get_message_count() == 11718,
              'bag get_message_count is not 11718')
        for index_i, (topic, msg, _bag_time) in enumerate(bag.read_messages()):
            if index_i in targets:
                kind, pair = targets[index_i]
                header_key = (int(msg.header.stamp.secs) * 1000000000
                              + int(msg.header.stamp.nsecs))
                if kind == 'rgb':
                    raw = bytes(msg.data)
                else:
                    raw = serialized_odom_bytes(msg)
                raw_messages[index_i] = dict(
                    topic=topic, kind=kind, pair=pair, msg=msg, raw=raw,
                    header_key=header_key,
                    header_sec=float(msg.header.stamp.to_sec()),
                    header_seq=int(msg.header.seq),
                )
            if len(raw_messages) == len(targets) and index_i >= max(targets):
                break
    finally:
        bag.close()
    check(len(raw_messages) == len(targets),
          'not all selected bag records were read')

    # Recompute and build camera records.
    camera_rows = []
    image_arrays = []
    raw_images = {}
    png_images = {}
    for ordinal, record in enumerate(frozen_records):
        frozen_row = frozen_by_record[record]
        pair = selected_by_record[record][0]
        rgb_record = int(pair['source_candidate_records_rgb'][0])
        odom_record = int(pair['source_candidate_records_odom'][0])
        rgb_msg = raw_messages.get(rgb_record)
        odom_msg = raw_messages.get(odom_record)
        check(rgb_msg is not None, 'RGB bag record %d missing' % rgb_record)
        check(odom_msg is not None, 'odom bag record %d missing' % odom_record)
        if rgb_msg is None or odom_msg is None:
            continue
        check(rgb_msg['topic'] == RGB_TOPIC,
              'RGB record %d topic mismatch' % rgb_record)
        check(odom_msg['topic'] == ODOM_TOPIC,
              'odom record %d topic mismatch' % odom_record)

        rgb_meta = pair['rgb']
        odom_meta = pair['odom']
        check(rgb_msg['header_key'] == int(rgb_meta['header_nsec_key']),
              'RGB header key mismatch for %d' % rgb_record)
        check(odom_msg['header_key'] == int(odom_meta['header_nsec_key']),
              'odom header key mismatch for %d' % odom_record)
        check(rgb_msg['header_seq'] == int(rgb_meta['header_seq']),
              'RGB header seq mismatch for %d' % rgb_record)
        check(odom_msg['header_seq'] == int(odom_meta['header_seq']),
              'odom header seq mismatch for %d' % odom_record)

        # Original RGB payload and decoded identity.
        rgb_raw = rgb_msg['raw']
        check(md5_bytes(rgb_raw) == rgb_meta['payload_md5'],
              'RGB payload md5 mismatch for %d' % rgb_record)
        check(sha256_bytes(rgb_raw) == rgb_meta['payload_sha256'],
              'RGB payload sha256 mismatch for %d' % rgb_record)
        image = ros_image_to_rgb(
            rgb_msg['msg'].height, rgb_msg['msg'].width, rgb_raw,
            rgb_msg['msg'].encoding, rgb_msg['msg'].step)
        image_md5 = image_md5_uint8(image)
        check(image_md5 == frozen_row['image_md5'],
              'RGB image identity mismatch for %d' % rgb_record)
        check(image_md5 == pair['image_asset']['image_md5'],
              'pair image identity mismatch for %d' % rgb_record)
        check(int(rgb_msg['msg'].width) == int(pair['image_asset']['width']),
              'RGB width mismatch for %d' % rgb_record)
        check(int(rgb_msg['msg'].height) == int(pair['image_asset']['height']),
              'RGB height mismatch for %d' % rgb_record)
        check(int(rgb_msg['msg'].step) == int(pair['image_asset']['step']),
              'RGB step mismatch for %d' % rgb_record)
        check(rgb_msg['msg'].encoding == pair['image_asset']['encoding'],
              'RGB encoding mismatch for %d' % rgb_record)

        # Original odometry payload, source row, and pose recomputation.
        odom_raw = odom_msg['raw']
        check(md5_bytes(odom_raw) == odom_meta['payload_md5'],
              'odom payload md5 mismatch for %d' % odom_record)
        check(sha256_bytes(odom_raw) == odom_meta['payload_sha256'],
              'odom payload sha256 mismatch for %d' % odom_record)
        p = odom_msg['msg'].pose.pose.position
        q = odom_msg['msg'].pose.pose.orientation
        position = [float(p.x), float(p.y), float(p.z)]
        quaternion = [float(q.x), float(q.y), float(q.z), float(q.w)]
        check(position == [float(v) for v in odom_meta.get('source', {})
                           .get('candidate_records', [{}])[0]
                           .get('position_xyz', position)]
              if odom_meta.get('source', {}).get('candidate_records') else True,
              'odom position source mismatch for %d' % odom_record)
        T_world_lidar = odom_to_matrix(odom_msg['msg'])
        T_lidar_camera = calib['T_lidar_camera']
        w2c = T_lidar_camera @ np.linalg.inv(T_world_lidar)
        ok, reason = validate_se3(w2c, 'w2c[%d]' % record)
        check(ok, reason)
        pair_w2c = finite_matrix(pair['odom_asset']['w2c'], (4, 4))
        check(pair_w2c is not None, 'pair w2c is not finite for %d' % record)
        if pair_w2c is not None:
            check(max_abs(w2c, pair_w2c) <= 1e-9,
                  'recomputed w2c differs for %d' % record)
        R = w2c[:3, :3].T.astype(np.float32)
        T = w2c[:3, 3].astype(np.float32)
        check(max_abs(R, pair['odom_asset']['R']) <= 1e-6,
              'recomputed R differs for %d' % record)
        check(max_abs(T, pair['odom_asset']['T']) <= 1e-6,
              'recomputed T differs for %d' % record)
        check(max_abs(pair['odom_asset']['position_xyz'], position) <= 1e-12,
              'pair odom position differs for %d' % record)
        check(max_abs(pair['odom_asset']['quaternion_xyzw'], quaternion) <= 1e-12,
              'pair odom quaternion differs for %d' % record)
        check(pair['odom_asset'].get('pose_chain') == POSE_CHAIN,
              'pose chain mismatch for %d' % record)

        # Scaled intrinsics, independently recomputed.
        scaled = scaled_intrinsics(
            calib, int(rgb_msg['msg'].width), int(rgb_msg['msg'].height))
        intr_ok, intr_reason = validate_intrinsics(
            scaled['fx'], scaled['fy'], scaled['cx'], scaled['cy'],
            scaled['image_width'], scaled['image_height'])
        check(intr_ok, intr_reason)
        for key in ('fx', 'fy', 'cx', 'cy'):
            check(abs(float(pair['image_asset']['intrinsics'][key])
                      - scaled[key]) <= 1e-9,
                  'intrinsic %s mismatch for %d' % (key, record))
        check(abs(scaled['fx'] - calib['fx'] * 0.5) <= 1e-12,
              'scaled fx is not half of calibration for %d' % record)
        check(abs(scaled['fy'] - calib['fy'] * 0.5) <= 1e-12,
              'scaled fy is not half of calibration for %d' % record)

        # Source index rows and lookup keys.
        rgb_index = index_by_record[rgb_record][0]
        odom_index = index_by_record[odom_record][0]
        check(rgb_index.get('kind') == 'rgb',
              'index RGB kind mismatch for %d' % rgb_record)
        check(odom_index.get('kind') == 'odom',
              'index odom kind mismatch for %d' % odom_record)
        check(rgb_index.get('image_md5') == image_md5,
              'index RGB identity mismatch for %d' % rgb_record)
        check(rgb_index.get('payload_md5') == rgb_meta['payload_md5'],
              'index RGB payload md5 mismatch for %d' % rgb_record)
        check(odom_index.get('payload_md5') == odom_meta['payload_md5'],
              'index odom payload md5 mismatch for %d' % odom_record)
        check(odom_index.get('payload_sha256') == odom_meta['payload_sha256'],
              'index odom payload sha256 mismatch for %d' % odom_record)
        check(max_abs(odom_index.get('position_xyz'), position) <= 1e-12,
              'index odom position mismatch for %d' % odom_record)
        check(max_abs(odom_index.get('quaternion_xyzw'), quaternion) <= 1e-12,
              'index odom quaternion mismatch for %d' % odom_record)
        for side, record_id, lookup_key in (
                ('rgb', rgb_record, rgb_meta.get('source', {}).get('lookup_key')),
                ('odom', odom_record,
                 odom_meta.get('source', {}).get('lookup_key'))):
            if lookup_key:
                check(index.get('lookup', {}).get(lookup_key) == [record_id],
                      '%s lookup is not unique for %d' % (side, record_id))

        # PNG and raw originals are written only after all checks pass.
        relative_rgb = 'rgb/record_%06d.png' % rgb_record
        relative_raw = 'rgb/record_%06d.bgr8' % rgb_record
        bgr = image[:, :, ::-1]
        ok_png, encoded = cv2.imencode('.png', bgr)
        check(ok_png, 'PNG encode failed for %d' % rgb_record)
        png_bytes = encoded.tobytes() if ok_png else b''
        png_images[relative_rgb] = png_bytes
        raw_images[relative_raw] = rgb_raw
        decoded = cv2.imdecode(np.frombuffer(png_bytes, dtype=np.uint8),
                               cv2.IMREAD_COLOR)
        check(decoded is not None, 'PNG decode failed for %d' % rgb_record)
        if decoded is not None:
            check(image_md5_uint8(decoded[:, :, ::-1].copy()) == image_md5,
                  'PNG round-trip identity mismatch for %d' % rgb_record)

        decision = decision_by_pair[pair['pair_id']][0]
        camera = dict(
            ordinal=ordinal,
            record_index=rgb_record,
            rgb_source_ordinal=int(frozen_row['rgb_source_ordinal']),
            split='test',
            image_md5=image_md5,
            payload_md5=rgb_meta['payload_md5'],
            payload_sha256=rgb_meta['payload_sha256'],
            payload_bytes=int(rgb_meta['payload_bytes']),
            header_time_sec=float(rgb_meta['header_time_sec']),
            header_nsec_key=int(rgb_meta['header_nsec_key']),
            width=int(rgb_msg['msg'].width),
            height=int(rgb_msg['msg'].height),
            encoding=rgb_msg['msg'].encoding,
            step=int(rgb_msg['msg'].step),
            rgb_path=relative_rgb,
            raw_path=relative_raw,
            rgb_png_sha256=sha256_bytes(png_bytes),
            rgb_raw_sha256=sha256_bytes(rgb_raw),
            runtime_recv_id_rgb=int(pair['runtime_recv_id_rgb']),
            pair_id=pair['pair_id'],
            pair_seq=int(pair['pair_seq']),
            odom_record_index=odom_record,
            odom_header_time_sec=float(odom_meta['header_time_sec']),
            odom_header_nsec_key=int(odom_meta['header_nsec_key']),
            odom_payload_md5=odom_meta['payload_md5'],
            odom_payload_sha256=odom_meta['payload_sha256'],
            odom_bag_time_sec=float(odom_index['bag_time_sec']),
            odom_position_xyz=position,
            odom_quaternion_xyzw=quaternion,
            odom_delta_sec=float(abs(float(rgb_meta['header_time_sec'])
                                     - float(odom_meta['header_time_sec']))),
            runtime_recv_id_odom=int(pair['runtime_recv_id_odom']),
            provider_decision=decision['decision'],
            provider_reason=decision['reason'],
            w2c=w2c.tolist(),
            R=R.tolist(),
            T=T.tolist(),
            T_world_lidar=T_world_lidar.tolist(),
            fx=scaled['fx'], fy=scaled['fy'],
            cx=scaled['cx'], cy=scaled['cy'],
            calib_width=scaled['calib_width'],
            calib_height=scaled['calib_height'],
            image_width=scaled['image_width'],
            image_height=scaled['image_height'],
        )
        camera_rows.append(camera)
        image_arrays.append(image)

    check(len(camera_rows) == 40, 'exported camera count is not 40')
    check(len(image_arrays) == 40, 'image array count is not 40')
    if len(image_arrays):
        check(all(arr.shape == (240, 320, 3) and arr.dtype == np.uint8
                  for arr in image_arrays),
              'image array shape/dtype is not 240x320x3 uint8')

    # Fixed-40 watermarks, not the all-pair diagnostic in capture_meta.
    rgb_watermark = max(int(row['header_nsec_key']) for row in camera_rows)
    odom_watermark = max(int(row['odom_header_nsec_key']) for row in camera_rows)
    bag_start_ns = int(round(float(index['bag']['start_time_sec']) * 1e9))
    bag_end_ns = int(round(float(index['bag']['end_time_sec']) * 1e9))
    check(all(bag_start_ns <= int(row['header_nsec_key']) <= bag_end_ns
              for row in camera_rows),
          'a selected RGB watermark is outside the bag range')
    check(all(bag_start_ns <= int(row['odom_header_nsec_key']) <= bag_end_ns
              for row in camera_rows),
          'a selected odom watermark is outside the bag range')

    provider = dict(
        decisions=len(decisions),
        accepted=0,
        rejected=len(decisions),
        reasons={'stale': len(decisions)},
        provider_snapshot=meta.get('provider_snapshot'),
        decision_age_sec_min=min(float(row['keyframe_age_sec'])
                                 for row in decisions),
        decision_age_sec_max=max(float(row['keyframe_age_sec'])
                                 for row in decisions),
        receive_age_sec_min=min(float(row['recv_age_sec'])
                                for row in decisions),
        receive_age_sec_max=max(float(row['recv_age_sec'])
                                for row in decisions),
        stale_limit_sec=4.0,
        wall_minus_chosen_sec_min=min(
            float(pair['recv_ts']) - float(pair['chosen_ts'])
            for pair in pairs),
        wall_minus_chosen_sec_max=max(
            float(pair['recv_ts']) - float(pair['chosen_ts'])
            for pair in pairs),
        explanation=(
            'All pair rows were emitted before Provider admission, then every '
            'decision was rejected as stale. The capture calls init_node() '
            'before set_param("/use_sim_time", True); rospy.cached sim-time '
            'state remains false, so CameraProvider uses wall time (2026) '
            'against bag header time (2024). This is a reference-capture '
            'clock-initialization defect, not bag loss or an ATS mismatch.'),
    )

    post_bag_tail_sec = round(
        meta_path.stat().st_mtime - (capture_dir / 'bag.log').stat().st_mtime, 3)
    terminal = dict(
        bag_return_code=meta['bag'].get('return_code'),
        bag_requested_duration_sec=meta['bag'].get('requested_duration_sec'),
        bag_rate=meta['bag'].get('rate'),
        shutdown=meta.get('shutdown'),
        recorder_closed=recorder.get('closed'),
        recorder_evidence_valid=recorder.get('evidence_valid'),
        write_errors=int(recorder.get('write_errors', 0)),
        write_after_close=int(recorder.get('write_after_close', 0)),
        observe_after_close=int(recorder.get('observe_after_close', 0)),
        recorder_errors=int(recorder.get('recorder_errors', 0)),
        pair_missing_runtime=int(recorder.get('pair_missing_runtime', 0)),
        conflict_map_evicted=int(recorder.get('conflict_map_evicted', 0)),
        post_bag_tail_sec=post_bag_tail_sec,
        post_bag_tail_within_10_sec=post_bag_tail_sec <= 10.0,
    )
    check(post_bag_tail_sec <= 10.0,
          'post-bag tail is %.3f s (>10 s)' % post_bag_tail_sec)

    if failures:
        print('REFERENCE EXPORT FAILED')
        for message in failures:
            print(' - ' + message)
        return 2

    if out_dir.exists() and any(out_dir.iterdir()):
        if not args.force:
            print('output directory is not empty; pass --force: %s' % out_dir)
            return 2
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / 'rgb').mkdir(parents=True, exist_ok=True)
    for relative, value in raw_images.items():
        (out_dir / relative).write_bytes(value)
    for relative, value in png_images.items():
        (out_dir / relative).write_bytes(value)

    npz = dict(
        image=np.stack(image_arrays),
        record_index=np.asarray([row['record_index'] for row in camera_rows],
                                dtype=np.int64),
        rgb_source_ordinal=np.asarray([row['rgb_source_ordinal']
                                       for row in camera_rows], dtype=np.int64),
        image_md5=np.asarray([row['image_md5'] for row in camera_rows]),
        payload_md5=np.asarray([row['payload_md5'] for row in camera_rows]),
        rgb_sha256=np.asarray([row['rgb_png_sha256'] for row in camera_rows]),
        header_time_sec=np.asarray([row['header_time_sec']
                                    for row in camera_rows], dtype=np.float64),
        bag_progress_sec=np.asarray([frozen_by_record[row['record_index']]
                                     ['bag_progress_sec']
                                     for row in camera_rows],
                                    dtype=np.float64),
        odom_record_index=np.asarray([row['odom_record_index']
                                      for row in camera_rows], dtype=np.int64),
        odom_header_time_sec=np.asarray([row['odom_header_time_sec']
                                         for row in camera_rows],
                                        dtype=np.float64),
        odom_delta_sec=np.asarray([row['odom_delta_sec']
                                   for row in camera_rows], dtype=np.float64),
        runtime_recv_id_rgb=np.asarray([row['runtime_recv_id_rgb']
                                        for row in camera_rows], dtype=np.int64),
        runtime_recv_id_odom=np.asarray([row['runtime_recv_id_odom']
                                         for row in camera_rows], dtype=np.int64),
        w2c=np.asarray([row['w2c'] for row in camera_rows], dtype=np.float64),
        R=np.asarray([row['R'] for row in camera_rows], dtype=np.float32),
        T=np.asarray([row['T'] for row in camera_rows], dtype=np.float32),
        T_world_lidar=np.asarray([row['T_world_lidar'] for row in camera_rows],
                                 dtype=np.float64),
        fx=np.asarray([row['fx'] for row in camera_rows], dtype=np.float64),
        fy=np.asarray([row['fy'] for row in camera_rows], dtype=np.float64),
        cx=np.asarray([row['cx'] for row in camera_rows], dtype=np.float64),
        cy=np.asarray([row['cy'] for row in camera_rows], dtype=np.float64),
        calib_width=np.asarray([row['calib_width'] for row in camera_rows],
                               dtype=np.int64),
        calib_height=np.asarray([row['calib_height'] for row in camera_rows],
                                dtype=np.int64),
        image_width=np.asarray([row['image_width'] for row in camera_rows],
                               dtype=np.int64),
        image_height=np.asarray([row['image_height'] for row in camera_rows],
                                dtype=np.int64),
        split=np.asarray([row['split'] for row in camera_rows]),
        pair_id=np.asarray([row['pair_id'] for row in camera_rows]),
        odom_position_xyz=np.asarray([row['odom_position_xyz']
                                      for row in camera_rows], dtype=np.float64),
        odom_quaternion_xyzw=np.asarray([row['odom_quaternion_xyzw']
                                         for row in camera_rows],
                                        dtype=np.float64),
    )
    np.savez_compressed(out_dir / 'cameras.npz', **npz)

    manifest = dict(
        schema=SCHEMA,
        status='exported_with_provider_stale_limitation',
        run_id=meta.get('run_id'),
        camera_count=40,
        package=dict(
            manifest='reference_cameras.json',
            cameras_npz='cameras.npz',
            verification='verification.json',
            rgb_dir='rgb',
            hash_file='bundle_sha256.json',
            sha256sums='sha256sums.txt',
        ),
        source=dict(
            capture_meta='capture_meta.json',
            pair_live='pair_live.jsonl',
            pair_live_summary='pair_live.jsonl.summary.json',
            bag=str(Path(args.bag).resolve()),
            bag_index=str(Path(args.bag_index).resolve()),
            frozen=str(Path(args.frozen).resolve()),
            split=str(Path(args.split).resolve()),
            calibration=str(Path(args.calib).resolve()),
            hashes=hashes,
            bag_message_count=11718,
            bag_start_time_sec=float(index['bag']['start_time_sec']),
            bag_end_time_sec=float(index['bag']['end_time_sec']),
        ),
        calibration=dict(
            path=calib['path'], sha256=calib['sha256'],
            fx=calib['fx'], fy=calib['fy'], cx=calib['cx'], cy=calib['cy'],
            width=calib['width'], height=calib['height'],
            T_lidar_camera=calib['T_lidar_camera'].tolist(),
        ),
        contracts=dict(
            frozen_identity_list_sha256=IDENTITY_HASH,
            all_cameras_split='test',
            pose_chain=POSE_CHAIN,
            w2c='T_lidar_camera @ inv(T_world_lidar)',
            camera_R='w2c[:3,:3].T',
            camera_T='w2c[:3,3]',
            rgb_conversion='utils.image_identity.ros_image_to_rgb',
            image_identity='utils.image_identity.image_md5_uint8',
            intrinsic_scaling='fx*image_w/calib_w, fy*image_h/calib_h, '
                              'cx*image_w/calib_w, cy*image_h/calib_h',
            source_binding=('one production ATS pair per frozen RGB record; '
                            'source unique by topic+header+payload fingerprint'),
        ),
        counts=dict(
            frozen=40,
            exported=40,
            referenced_pair_records=2789,
            selected_pairs=40,
            runtime_conflicts=0,
            missing_runtime=0,
            provider_accepted=0,
            provider_rejected=2789,
        ),
        source_watermarks=dict(
            rgb_max_header_nsec_key=rgb_watermark,
            odom_max_header_nsec_key=odom_watermark,
            bag_start_nsec_key=bag_start_ns,
            bag_end_nsec_key=bag_end_ns,
            capture_meta_all_pair_rgb_max_header_nsec_key=int(
                pair_evidence.get('max_selected_rgb_header_nsec_key')),
            note=('watermarks above are the fixed frozen-40 maxima; the '
                  'capture_meta all-pair RGB maximum is diagnostic only'),
        ),
        provider=provider,
        terminal=terminal,
        cameras=camera_rows,
    )
    write_json(out_dir / 'reference_cameras.json', manifest)

    verification = dict(
        schema=VERIFY_SCHEMA,
        status='pass',
        checks=dict(
            capture_evidence_valid=True,
            fixed_frozen_count_40=True,
            all_cameras_split_test=True,
            exactly_one_selected_pair_per_camera=True,
            source_record_unique_rgb_and_odom=True,
            runtime_objects_present=True,
            runtime_odom_conflicts_zero=True,
            payload_hashes_recomputed=True,
            image_identities_recomputed=True,
            se3_recomputed=True,
            intrinsics_recomputed=True,
            source_watermarks_within_bag=True,
            terminal_closed=True,
            write_errors_zero_or_absent=True,
            post_bag_tail_within_10_sec=True,
        ),
        counts=dict(frozen=40, exported=40, pair_records=2789,
                    selected_pairs=40, provider_accepted=0),
        exceptions=[],
        limitations=[
            'CPU-only reference capture; no training load and no GPU.',
            'All Provider decisions were rejected/stale because the capture '
            'set use_sim_time after init_node; this package is pair-level '
            'reference output, not a production admission result.',
            'No auxiliary LiDAR depth binding was attached.',
            'PAIR-LIVE-3 must still validate the formal clock contract before '
            'claiming acceptance.',
        ],
        source_hashes=hashes,
        fixed40_watermarks=dict(
            rgb_max_header_nsec_key=rgb_watermark,
            odom_max_header_nsec_key=odom_watermark,
        ),
    )
    write_json(out_dir / 'verification.json', verification)

    files = {}
    for path in sorted(out_dir.rglob('*')):
        if not path.is_file():
            continue
        relative = path.relative_to(out_dir).as_posix()
        if relative in ('bundle_sha256.json', 'sha256sums.txt'):
            continue
        files[relative] = sha256_file(path)
    sums = ''.join('%s  %s\n' % (files[key], key) for key in sorted(files))
    (out_dir / 'sha256sums.txt').write_text(sums)
    files['sha256sums.txt'] = sha256_file(out_dir / 'sha256sums.txt')
    aggregate = canonical_sha256(files)
    bundle = dict(
        schema=BUNDLE_SCHEMA,
        aggregate_sha256=aggregate,
        file_count=len(files),
        files=files,
        package_manifest_sha256=sha256_file(out_dir / 'reference_cameras.json'),
        cameras_npz_sha256=sha256_file(out_dir / 'cameras.npz'),
        verification_sha256=sha256_file(out_dir / 'verification.json'),
    )
    write_json(out_dir / 'bundle_sha256.json', bundle)

    print(json.dumps(dict(
        status='pass',
        out_dir=str(out_dir),
        cameras=40,
        provider_accepted=0,
        provider_rejected=2789,
        aggregate_sha256=aggregate,
        manifest_sha256=bundle['package_manifest_sha256'],
        cameras_npz_sha256=bundle['cameras_npz_sha256'],
        verification_sha256=bundle['verification_sha256'],
        rgb_max_header_nsec_key=rgb_watermark,
        odom_max_header_nsec_key=odom_watermark,
        post_bag_tail_sec=post_bag_tail_sec,
        selected_4131_odom=next(
            row['odom_record_index'] for row in camera_rows
            if row['record_index'] == 4131),
        selected_8228_odom=next(
            row['odom_record_index'] for row in camera_rows
            if row['record_index'] == 8228),
    ), indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
