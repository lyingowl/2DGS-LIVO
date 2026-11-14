#!/usr/bin/env python3
"""CROSS-C1 C1-1: freeze identities, K, poses and the fixed-40 holdout.

Consumes only CPU-readable inputs: the derived bag, the raw→derived source map,
the calibration YAML and the real PF1 manifest.  Writes:

  identity_split.json          every valid RGB identity + frozen split
  fixed40_eval_manifest.json   40 pre-declared test cameras with deterministic
                               w2c from the production ATS pairing
  segment.json                 the frozen T_valid / published window
  calibration.json             source/scaled K and pose convention provenance
  valid_rgb.csv                per-frame identity ledger

Rules are fixed before the GPU run:
  * valid RGB = derived /rgb_img that has an ATS odom pair and a source-map row
    and lies inside the published bag-progress window;
  * sort by source_ns; index % 8 == 0 -> test, otherwise train;
  * fixed40 = 40 equal-spaced indices over the test list (linspace, round-half-up).
"""
import argparse
import csv
import json
import math
import os
import sys

import numpy as np
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from cross_sequence.pairing import pair_rgb_odom  # noqa: E402

IDENTITY_SCHEMA = 'cross-c1-identity-split-v1'
FIXED40_SCHEMA = 'cross-c1-fixed40-eval-manifest-v1'
SEGMENT_SCHEMA = 'cross-c1-segment-v1'


def _load_imu_lidar_extrinsic(fastlivo_config):
    """Read FAST-LIVO2 extrin_calib.extrinsic_R/T as T_imu_lidar."""
    import yaml
    payload = yaml.safe_load(open(fastlivo_config))
    extrin = payload['extrin_calib']
    R = np.asarray(extrin['extrinsic_R'], dtype=np.float64).reshape(3, 3)
    t = np.asarray(extrin['extrinsic_T'], dtype=np.float64).reshape(3)
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = t
    if not np.isfinite(T).all():
        raise ValueError('non-finite T_imu_lidar')
    if np.abs(R @ R.T - np.eye(3)).max() > 1e-5:
        raise ValueError('T_imu_lidar rotation is not orthonormal')
    return T


def _compose_w2c(T_lidar_camera, T_world_body, pose_chain='lidar_legacy',
                 T_imu_lidar=None):
    if pose_chain == 'lidar_legacy':
        return T_lidar_camera @ np.linalg.inv(T_world_body)
    if pose_chain == 'imu_fastlivo':
        if T_imu_lidar is None:
            raise ValueError('imu_fastlivo requires T_imu_lidar')
        return (T_lidar_camera @ np.linalg.inv(T_imu_lidar)
                @ np.linalg.inv(T_world_body))
    raise ValueError('unknown pose chain: %s' % pose_chain)


def _read_json(path):
    with open(path) as stream:
        return json.load(stream)


def _write_json(path, payload):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w') as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write('\n')


def _quat_to_R(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ], dtype=np.float64)


def _pose_to_T(position, quaternion):
    T = np.eye(4)
    T[:3, :3] = _quat_to_R(quaternion)
    T[:3, 3] = np.asarray(position, dtype=np.float64)
    return T


def _round_half_up(values):
    return np.floor(np.asarray(values, dtype=np.float64) + 0.5).astype(int)


def main(argv=None):
    parser = argparse.ArgumentParser(description='CROSS-C1 identity/K/fixed40 freeze')
    parser.add_argument('--derived-bag', required=True)
    parser.add_argument('--source-map', required=True)
    parser.add_argument('--bag-manifest', required=True)
    parser.add_argument('--calib-yaml', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--target-progress', type=float, default=140.0)
    parser.add_argument('--raw-bag', default='',
                        help='optional original bag: used only for the cold-start diagnostic')
    parser.add_argument('--fixed-count', type=int, default=40)
    parser.add_argument('--test-modulus', type=int, default=8)
    parser.add_argument('--pose-chain', default='lidar_legacy',
                        choices=('lidar_legacy', 'imu_fastlivo'))
    parser.add_argument('--fastlivo-config', default='')
    args = parser.parse_args(argv)

    out = args.out_dir
    os.makedirs(out, exist_ok=True)

    calibration = yaml.safe_load(open(args.calib_yaml))
    intr = calibration['intrinsics']
    T_lidar_camera = np.asarray(calibration['T_lidar_camera'], dtype=np.float64)
    T_imu_lidar = None
    if args.pose_chain == 'imu_fastlivo':
        if not args.fastlivo_config or not os.path.isfile(args.fastlivo_config):
            raise SystemExit('--pose-chain imu_fastlivo requires --fastlivo-config')
        T_imu_lidar = _load_imu_lidar_extrinsic(args.fastlivo_config)

    manifest = _read_json(args.bag_manifest)
    origin = float(manifest['publication_origin_sec'])

    source = {int(row['derived_record_index']): row for row in
              (json.loads(line) for line in open(args.source_map) if line.strip())}
    pairing = pair_rgb_odom(args.derived_bag)
    pair_by_rgb = {int(p['rgb']['record_index']): p for p in pairing['pairs']}

    valid = []
    dropped = {'no_pair': 0, 'no_source_map': 0, 'after_target': 0}
    for rgb in pairing['rgb_rows']:
        index = int(rgb['record_index'])
        progress = float(rgb['record_sec']) - origin
        if progress > float(args.target_progress) + 1e-9:
            dropped['after_target'] += 1
            continue
        pair = pair_by_rgb.get(index)
        if pair is None:
            dropped['no_pair'] += 1
            continue
        src = source.get(index)
        if src is None:
            dropped['no_source_map'] += 1
            continue
        valid.append(dict(row=rgb, odom=pair['odom'], src=src, progress=progress))

    valid.sort(key=lambda item: item['src']['source_ns'])
    if len(valid) < args.fixed_count:
        raise SystemExit('only %d valid RGB identities' % len(valid))

    width = int(valid[0]['src']['width'])
    height = int(valid[0]['src']['height'])
    sx = float(width) / float(intr['width'])
    sy = float(height) / float(intr['height'])
    K = {
        'fx': float(intr['fx']) * sx,
        'fy': float(intr['fy']) * sy,
        'cx': float(intr['cx']) * sx,
        'cy': float(intr['cy']) * sy,
        'width': width, 'height': height,
        'source_width': int(intr['width']), 'source_height': int(intr['height']),
        'sx': sx, 'sy': sy,
        'source': 'config/pinhole_m3dgr.yaml scaled by actual derived image size',
    }

    records = []
    for frame_index, item in enumerate(valid):
        split = 'test' if frame_index % args.test_modulus == 0 else 'train'
        src = item['src']
        rgb = item['row']
        odom = item['odom']
        T_world_body = _pose_to_T(odom['position'], odom['quaternion_xyzw'])
        w2c = _compose_w2c(T_lidar_camera, T_world_body,
                           pose_chain=args.pose_chain,
                           T_imu_lidar=T_imu_lidar)
        records.append(dict(
            topic='/rgb_img',
            source_ns=int(src['source_ns']),
            source_header_sec=float(src['source_header_sec']),
            source_ordinal=int(src['source_ordinal']),
            frame_index=frame_index,
            record_index=int(rgb['record_index']),
            derived_header_ns=int(round(float(rgb['header_sec']) * 1e9)),
            derived_header_sec=float(rgb['header_sec']),
            derived_record_sec=float(rgb['record_sec']),
            bag_progress_sec=float(item['progress']),
            split=split,
            odom_record_index=int(odom['record_index']),
            odom_header_sec=float(odom['header_sec']),
            w2c=w2c.tolist(),
        ))

    test_records = [r for r in records if r['split'] == 'test']
    if len(test_records) < args.fixed_count:
        raise SystemExit('only %d test identities' % len(test_records))
    choose = _round_half_up(np.linspace(0, len(test_records) - 1, args.fixed_count))
    if len(set(choose.tolist())) != args.fixed_count:
        raise SystemExit('linspace fixed-%d is not unique: %s' % (args.fixed_count, choose))
    fixed = [test_records[int(i)] for i in choose]
    fixed_set = {r['frame_index'] for r in fixed}
    for row in records:
        row['fixed40'] = row['frame_index'] in fixed_set
    for ordinal, row in enumerate(fixed):
        row['fixed_ordinal'] = ordinal

    source_span = (records[-1]['source_header_sec'] - records[0]['source_header_sec'])
    all_source_rows = [json.loads(line) for line in open(args.source_map) if line.strip()]
    available_span = (max(float(r['source_header_sec']) for r in all_source_rows) -
                      min(float(r['source_header_sec']) for r in all_source_rows))
    first_raw_source = None
    if args.raw_bag:
        import rosbag
        with rosbag.Bag(args.raw_bag, 'r') as bag:
            for _topic, msg, _t in bag.read_messages(
                    topics=['/camera/color/image_raw/compressed']):
                first_raw_source = float(msg.header.stamp.to_sec())
                break
    counts = {
        'valid_rgb': len(records),
        'train': sum(1 for r in records if r['split'] == 'train'),
        'test': len(test_records),
        'fixed40': len(fixed),
        'dropped': dropped,
    }
    segment = {
        'schema': SEGMENT_SCHEMA,
        'derived_bag': os.path.abspath(args.derived_bag),
        'bag_manifest': os.path.abspath(args.bag_manifest),
        'source_map': os.path.abspath(args.source_map),
        'publication_origin_sec': origin,
        'target_progress_sec': float(args.target_progress),
        'first_valid_source_ns': records[0]['source_ns'],
        'last_valid_source_ns': records[-1]['source_ns'],
        'first_valid_source_sec': records[0]['source_header_sec'],
        'last_valid_source_sec': records[-1]['source_header_sec'],
        'released_source_span_sec': source_span,
        'available_valid_stream_span_sec': available_span,
        'T_valid_sec': float(args.target_progress),
        'cold_start_source_lost_sec': (
            None if first_raw_source is None else
            float(records[0]['source_header_sec']) - first_raw_source),
        'first_raw_source_sec': first_raw_source,
        'window_rule': ('publisher bag-record progress <= target_progress relative '
                        'to min first record across the three derived topics'),
        'source_span_le_T_valid': bool(source_span <= float(args.target_progress) + 1e-6),
        'counts': counts,
    }

    identity = {
        'schema': IDENTITY_SCHEMA,
        'bag_path': os.path.abspath(args.derived_bag),
        'bag_sha256': None,
        'bag_hash_note': 'no new hash: identity is (topic, source_ns, frame_index) + derived record index',
        'split_rule': {
            'valid_stream': 'derived /rgb_img with ATS odom pair, source-map row, bag progress <= target',
            'order': 'source_ns ascending',
            'test': 'frame_index % 8 == 0',
            'train': 'other frame_index',
            'fixed40': '40 equal-spaced indices over the test list (linspace, round-half-up)',
            'arrival_count_fallback': False,
        },
        'target_progress_sec': float(args.target_progress),
        'counts': counts,
        'fixed40_frame_indices': [r['frame_index'] for r in fixed],
        'fixed40_source_ns': [r['source_ns'] for r in fixed],
        'records': records,
    }

    cameras = []
    for ordinal, row in enumerate(fixed):
        cameras.append(dict(
            fixed_ordinal=ordinal,
            frame_index=row['frame_index'],
            record_index=row['record_index'],
            source_ns=row['source_ns'],
            source_header_sec=row['source_header_sec'],
            source_ordinal=row['source_ordinal'],
            derived_header_sec=row['derived_header_sec'],
            bag_progress_sec=row['bag_progress_sec'],
            odom_record_index=row['odom_record_index'],
            odom_header_sec=row['odom_header_sec'],
            w2c=row['w2c'],
            **K,
        ))
    fixed_manifest = {
        'schema': FIXED40_SCHEMA,
        'source': 'pre-declared linspace over the frozen test split',
        'bag_path': os.path.abspath(args.derived_bag),
        'bag_sha256': None,
        'identity_rule': identity['split_rule'],
        'target_progress_sec': float(args.target_progress),
        'calibration': K,
        'pose_chain': args.pose_chain,
        'pose_chain_formula': ('w2c = T_lidar_camera @ inv(T_world_body)'
                               if args.pose_chain == 'lidar_legacy' else
                               'w2c = T_cl @ inv(T_il) @ inv(T_wi)'),
        'T_lidar_camera': T_lidar_camera.tolist(),
        'T_imu_lidar': (None if T_imu_lidar is None else T_imu_lidar.tolist()),
        'fastlivo_config': (os.path.abspath(args.fastlivo_config)
                            if args.fastlivo_config else None),
        'cameras': cameras,
    }

    calib = {
        'schema': 'cross-c1-calibration-v1',
        'calib_yaml': os.path.abspath(args.calib_yaml),
        'calib_source_intrinsics': {k: intr[k] for k in ('fx', 'fy', 'cx', 'cy', 'width', 'height')},
        'derived_image_size': [width, height],
        'scale': {'sx': sx, 'sy': sy},
        'scaled_K': K,
        'T_lidar_camera': T_lidar_camera.tolist(),
        'T_lidar_camera_det': float(np.linalg.det(T_lidar_camera[:3, :3])),
        'T_lidar_camera_orthonormal_maxerr': float(
            np.abs(T_lidar_camera[:3, :3] @ T_lidar_camera[:3, :3].T - np.eye(3)).max()),
        'pose_chain': args.pose_chain,
        'pose_chain_formula': ('w2c = T_lidar_camera @ inv(T_world_body)'
                               if args.pose_chain == 'lidar_legacy' else
                               'w2c = T_cl @ inv(T_il) @ inv(T_wi)'),
        'T_imu_lidar': (None if T_imu_lidar is None else T_imu_lidar.tolist()),
        'fastlivo_config': (os.path.abspath(args.fastlivo_config)
                            if args.fastlivo_config else None),
        'pose_note': ('odometry is FAST-LIVO2 IMU pose.  DYN-V1 uses the same '
                      'T_cl inv(T_il) inv(T_wi) chain for live training and '
                      'fixed evaluation cameras; lidar_legacy remains the default.'),
    }

    _write_json(os.path.join(out, 'identity_split.json'), identity)
    _write_json(os.path.join(out, 'fixed40_eval_manifest.json'), fixed_manifest)
    _write_json(os.path.join(out, 'segment.json'), segment)
    _write_json(os.path.join(out, 'calibration.json'), calib)
    with open(os.path.join(out, 'valid_rgb.csv'), 'w', newline='') as stream:
        fields = ['frame_index', 'source_ns', 'source_header_sec', 'source_ordinal',
                  'record_index', 'derived_header_sec', 'bag_progress_sec', 'split',
                  'fixed40', 'odom_record_index', 'odom_header_sec']
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in records:
            writer.writerow({key: row[key] for key in fields})

    print(json.dumps({'counts': counts, 'source_span_sec': source_span,
                      'first': records[0]['source_header_sec'],
                      'last': records[-1]['source_header_sec'],
                      'fixed40_frame_indices': [r['frame_index'] for r in fixed],
                      'K': K}, indent=2, sort_keys=True))


if __name__ == '__main__':
    raise SystemExit(main())
