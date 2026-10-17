#!/usr/bin/env python3
"""KF-E fixed-40 RGB/pose/intrinsics asset preparation (CPU only).

This script is deliberately evaluation-side only.  It reads the current derived
bag through the production image conversion and pose contracts, and it never
touches a training provider, a terminal snapshot, or any GPU path.

Run with the system interpreter that has ROS noetic's ``rosbag`` and
``message_filters`` (the project conda environment does not):

    /usr/bin/python3 scripts/tm_kf_e_assets.py \
        --frozen output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json \
        --bag output/s6_iso/derived_w1.bag \
        --calib config/pinhole_m3dgr.yaml \
        --out output/s6/tmr_preflight/kf_e_prepare

Policy:
  * the frozen identity list is not changed;
  * all 40 RGB payloads are decoded and checked;
  * a pose is written only when the production ATS callback emitted exactly one
    image/odometry pair for that frozen RGB record and the nearest odometry
    records do not form a material same-header tie;
  * equal-header duplicate odometry records with different poses are reported as
    blocked with both candidate record indices, times and pose differences;
  * no first-in-bag tie guess, future interpolation, or old-run pose is used.
"""
import argparse
import hashlib
import heapq
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_FROZEN = ROOT / 'output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json'
DEFAULT_BAG = ROOT / 'output/s6_iso/derived_w1.bag'
DEFAULT_CALIB = ROOT / 'config/pinhole_m3dgr.yaml'
DEFAULT_OUT = ROOT / 'output/s6/tmr_preflight/kf_e_prepare'

SCHEMA = 'tmr-kf-e-assets-preflight-v1'
IDENTITY_HASH = 'be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5'
RGB_TOPIC = '/rgb_img'
ODOM_TOPIC = '/aft_mapped_to_init'
ATS_QUEUE_SIZE = 10
ATS_SLOP_SEC = 0.05
POSE_CHAIN = 'lidar_legacy'
TIME_ALIGNMENT = 'header'
TIE_EPS_SEC = 1e-9
POSE_EPS = 1e-9


def sha256_file(path, chunk=1024 * 1024):
    h = hashlib.sha256()
    with open(str(path), 'rb') as stream:
        while True:
            block = stream.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def canonical_sha256(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(',', ':'),
                   allow_nan=False).encode('utf-8')).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True,
                               allow_nan=False) + '\n')


def finite_array(value, shape=None):
    arr = np.asarray(value, dtype=np.float64)
    if shape is not None and arr.shape != shape:
        return None
    if not np.all(np.isfinite(arr)):
        return None
    return arr


def validate_se3(matrix, name):
    arr = finite_array(matrix, (4, 4))
    if arr is None:
        return False, '%s is not finite 4x4' % name
    if np.abs(arr[3] - np.array([0.0, 0.0, 0.0, 1.0])).max() > 1e-9:
        return False, '%s bottom row is not [0,0,0,1]' % name
    R = arr[:3, :3]
    if (np.abs(R @ R.T - np.eye(3)).max() > 1e-5
            or abs(float(np.linalg.det(R)) - 1.0) > 1e-5):
        return False, '%s rotation is not orthonormal' % name
    return True, ''


def validate_intrinsics(values, width, height, name):
    fx, fy, cx, cy = [float(v) for v in values]
    if not all(math.isfinite(v) for v in (fx, fy, cx, cy)):
        return False, '%s intrinsics are not finite' % name
    if fx <= 0.0 or fy <= 0.0:
        return False, '%s focal lengths are not positive' % name
    if not (0.0 < cx < float(width) and 0.0 < cy < float(height)):
        return False, '%s principal point outside image' % name
    return True, ''


def load_calibration(path):
    import yaml
    raw = yaml.safe_load(Path(path).read_text()) or {}
    intrinsic = raw.get('intrinsics') or {}
    required = ('fx', 'fy', 'cx', 'cy', 'width', 'height')
    missing = [key for key in required if key not in intrinsic]
    if missing:
        raise ValueError('calibration is missing %s' % missing)
    width = int(intrinsic['width'])
    height = int(intrinsic['height'])
    values = [float(intrinsic[key]) for key in ('fx', 'fy', 'cx', 'cy')]
    ok, reason = validate_intrinsics(values, width, height, 'calibration')
    if not ok:
        raise ValueError(reason)
    T_lidar_camera = finite_array(raw.get('T_lidar_camera'), (4, 4))
    if T_lidar_camera is None:
        raise ValueError('T_lidar_camera is missing or not finite 4x4')
    ok, reason = validate_se3(T_lidar_camera, 'T_lidar_camera')
    if not ok:
        raise ValueError(reason)
    return dict(
        path=str(Path(path).resolve()),
        sha256=sha256_file(path),
        fx=values[0], fy=values[1], cx=values[2], cy=values[3],
        width=width, height=height,
        T_lidar_camera=T_lidar_camera,
        T_lidar_camera_list=T_lidar_camera.tolist(),
    )


def quaternion_to_rotation(qx, qy, qz, qw):
    """Exact formula used by ros_bridge.SLAMDataBridge.odom_to_matrix."""
    x, y, z, w = float(qx), float(qy), float(qz), float(qw)
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ], dtype=np.float64)


def odom_to_matrix(message):
    p = message.pose.pose.position
    q = message.pose.pose.orientation
    T_world_lidar = np.eye(4, dtype=np.float64)
    T_world_lidar[:3, :3] = quaternion_to_rotation(q.x, q.y, q.z, q.w)
    T_world_lidar[:3, 3] = [float(p.x), float(p.y), float(p.z)]
    return T_world_lidar


def compose_w2c(T_lidar_camera, T_world_lidar):
    """Production default pose chain: lidar_legacy."""
    if POSE_CHAIN != 'lidar_legacy':
        raise AssertionError('unexpected pose chain %r' % POSE_CHAIN)
    return T_lidar_camera @ np.linalg.inv(T_world_lidar)


def camera_pose(w2c):
    """Production Camera convention: R = w2c[:3,:3].T, T = w2c[:3,3]."""
    return (w2c[:3, :3].T.astype(np.float32),
            w2c[:3, 3].astype(np.float32))


def scaled_intrinsics(calib, width, height):
    sx = float(width) / float(calib['width'])
    sy = float(height) / float(calib['height'])
    return dict(
        fx=calib['fx'] * sx,
        fy=calib['fy'] * sy,
        cx=calib['cx'] * sx,
        cy=calib['cy'] * sy,
        sx=sx, sy=sy,
        calib_width=calib['width'], calib_height=calib['height'],
        image_width=int(width), image_height=int(height),
    )


def make_ats_trace():
    """Instantiate the actual production ATS class with a harmless ROS clock.

    No ROS master/node is needed.  The ATS only uses rospy.Time.now() for
    backward-jump detection; the derived bag is monotonic, so a wall-clock stub
    preserves the production matching path.
    """
    import rospy
    import message_filters
    rospy.rostime._rostime_initialized = True
    rospy.rostime._rostime_current = None
    image_filter = message_filters.SimpleFilter()
    odom_filter = message_filters.SimpleFilter()
    synchronizer = message_filters.ApproximateTimeSynchronizer(
        [image_filter, odom_filter],
        queue_size=ATS_QUEUE_SIZE,
        slop=ATS_SLOP_SEC)
    pairs = []

    def callback(image_message, odom_message):
        pairs.append(dict(
            image_record_index=int(image_message.record_index),
            odom_record_index=int(odom_message.record_index),
            image_header_time_sec=float(image_message.header.stamp.to_sec()),
            odom_header_time_sec=float(odom_message.header.stamp.to_sec()),
        ))

    synchronizer.registerCallback(callback)
    return image_filter, odom_filter, pairs


def message_for_ats(message, record_index):
    return SimpleNamespace(
        header=SimpleNamespace(stamp=message.header.stamp),
        record_index=int(record_index))


def odom_candidate_record(odom_records, odom_index, image_header):
    record = odom_records[odom_index]
    w2c = record['w2c']
    R, T = camera_pose(w2c)
    return dict(
        odom_record_index=int(odom_index),
        odom_header_time_sec=float(record['header_time_sec']),
        odom_bag_time_sec=float(record['bag_time_sec']),
        delta_sec=float(abs(record['header_time_sec'] - image_header)),
        position_xyz=[float(v) for v in record['position_xyz']],
        quaternion_xyzw=[float(v) for v in record['quaternion_xyzw']],
        T_world_lidar=record['T_world_lidar'].tolist(),
        w2c=w2c.tolist(),
        R=R.tolist(),
        T=T.tolist(),
    )


def pose_difference(left, right):
    lw = np.asarray(left['w2c'], dtype=np.float64)
    rw = np.asarray(right['w2c'], dtype=np.float64)
    return dict(
        translation_m=float(np.linalg.norm(lw[:3, 3] - rw[:3, 3])),
        rotation_rad=float(np.linalg.norm(
            np.asarray(left['R']) - np.asarray(right['R']))),
        w2c_max_abs=float(np.abs(lw - rw).max()),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--frozen', default=str(DEFAULT_FROZEN))
    parser.add_argument('--bag', default=str(DEFAULT_BAG))
    parser.add_argument('--calib', default=str(DEFAULT_CALIB))
    parser.add_argument('--out', default=str(DEFAULT_OUT))
    parser.add_argument('--overwrite', action='store_true',
                        help='replace an existing prepared package')
    args = parser.parse_args()

    frozen_path = Path(args.frozen)
    bag_path = Path(args.bag)
    calib_path = Path(args.calib)
    out_dir = Path(args.out)
    if out_dir.exists() and any(out_dir.iterdir()) and not args.overwrite:
        raise SystemExit('output directory already exists (use --overwrite): %s' % out_dir)

    frozen = json.loads(frozen_path.read_text())
    selected = list(frozen.get('selected') or [])
    if frozen.get('schema') != 'tmr-kf-e-frozen-test-v1':
        raise SystemExit('unexpected frozen schema: %r' % frozen.get('schema'))
    if len(selected) != 40 or frozen.get('frozen_count') != 40:
        raise SystemExit('frozen list is not 40 records')
    identity_hash = canonical_sha256(frozen.get('identities'))
    if identity_hash != IDENTITY_HASH:
        raise SystemExit('frozen identity hash mismatch: %s' % identity_hash)
    if frozen.get('identity_list_sha256') != IDENTITY_HASH:
        raise SystemExit('frozen identity_list_sha256 mismatch')
    manifest_hash = canonical_sha256(
        {key: value for key, value in frozen.items() if key != 'manifest_sha256'})
    if manifest_hash != frozen.get('manifest_sha256'):
        raise SystemExit('frozen manifest hash mismatch')

    split_path = Path(frozen['source_split'])
    if not split_path.is_absolute():
        split_path = ROOT / split_path
    split = json.loads(split_path.read_text())
    split_sha256 = sha256_file(split_path)
    if split_sha256 != frozen.get('source_split_sha256'):
        raise SystemExit('source split hash mismatch')
    if split.get('bag_sha256') != frozen.get('bag_sha256'):
        raise SystemExit('source split bag hash disagrees with frozen list')
    bag_sha256 = sha256_file(bag_path)
    if bag_sha256 != frozen.get('bag_sha256'):
        raise SystemExit('bag SHA256 mismatch: expected %s got %s'
                         % (frozen.get('bag_sha256'), bag_sha256))
    calib = load_calibration(calib_path)
    publication_origin_sec = float(split['publication_origin_sec'])

    by_record_index = {int(row['record_index']): row for row in selected}
    if len(by_record_index) != 40:
        raise SystemExit('frozen list contains duplicate record indices')

    import rosbag
    from utils.image_identity import image_md5_uint8, ros_image_to_rgb

    image_filter, odom_filter, ats_pairs = make_ats_trace()
    bag = rosbag.Bag(str(bag_path), 'r')
    connection_topics = {}
    for connection in bag._connections.values():
        for entry in bag._get_entries(connections=[connection]):
            connection_topics[entry.position] = connection.topic
    merged_entries = heapq.merge(
        *[bag._get_entries(connections=[connection])
          for connection in bag._connections.values()],
        key=lambda entry: entry.time.to_nsec())

    frozen_images = {}
    odom_records = {}
    observed_records = 0
    for record_index, entry in enumerate(merged_entries):
        topic = connection_topics[entry.position]
        observed_records += 1
        if topic not in (RGB_TOPIC, ODOM_TOPIC):
            continue
        message = bag._read_message(entry.position).message
        header_time = float(message.header.stamp.to_sec())
        bag_time = float(entry.time.to_sec())
        if topic == RGB_TOPIC:
            image_filter.signalMessage(message_for_ats(message, record_index))
            if record_index in by_record_index:
                raw = bytes(message.data)
                payload_md5 = hashlib.md5(raw).hexdigest()
                rgb = ros_image_to_rgb(
                    int(message.height), int(message.width), raw,
                    str(message.encoding), getattr(message, 'step', None))
                frozen_images[record_index] = dict(
                    record_index=int(record_index),
                    header_time_sec=header_time,
                    bag_time_sec=bag_time,
                    bag_progress_sec=bag_time - publication_origin_sec,
                    payload_md5=payload_md5,
                    payload_bytes=len(raw),
                    image_md5=image_md5_uint8(rgb),
                    width=int(message.width),
                    height=int(message.height),
                    encoding=str(message.encoding),
                    step=int(getattr(message, 'step', 0) or 0),
                    rgb=rgb,
                )
            del message
        else:
            odom_filter.signalMessage(message_for_ats(message, record_index))
            T_world_lidar = odom_to_matrix(message)
            w2c = compose_w2c(calib['T_lidar_camera'], T_world_lidar)
            p = message.pose.pose.position
            q = message.pose.pose.orientation
            odom_records[int(record_index)] = dict(
                record_index=int(record_index),
                header_time_sec=header_time,
                bag_time_sec=bag_time,
                position_xyz=(float(p.x), float(p.y), float(p.z)),
                quaternion_xyzw=(float(q.x), float(q.y), float(q.z), float(q.w)),
                T_world_lidar=T_world_lidar,
                w2c=w2c,
            )
            del message
    bag.close()
    if observed_records != len(connection_topics):
        raise SystemExit('merged record count mismatch: %d != %d'
                         % (observed_records, len(connection_topics)))

    pairs_by_image = {}
    for pair in ats_pairs:
        pairs_by_image.setdefault(pair['image_record_index'], []).append(pair)

    checks = []
    usable_rows = []
    blocked_rows = []
    for frozen_row in selected:
        record_index = int(frozen_row['record_index'])
        image = frozen_images.get(record_index)
        errors = []
        if image is None:
            errors.append('RGB record missing from bag')
            checks.append(dict(record_index=record_index,
                               status='blocked_missing_rgb', errors=errors))
            blocked_rows.append(dict(record_index=record_index,
                                     image_md5=frozen_row['image_md5'],
                                     status='blocked_missing_rgb',
                                     errors=errors))
            continue
        if image['payload_md5'] != frozen_row['payload_md5']:
            errors.append('payload_md5 mismatch')
        if image['image_md5'] != frozen_row['image_md5']:
            errors.append('image_md5 mismatch')
        if image['width'] != int(frozen_row['width']):
            errors.append('image width mismatch')
        if image['height'] != int(frozen_row['height']):
            errors.append('image height mismatch')
        if image['encoding'] != str(frozen_row.get('encoding')):
            errors.append('image encoding mismatch')
        if abs(image['header_time_sec'] - float(frozen_row['header_time_sec'])) > 1e-6:
            errors.append('header_time_sec mismatch')
        if abs(image['bag_progress_sec'] - float(frozen_row['bag_progress_sec'])) > 1e-6:
            errors.append('bag_progress_sec mismatch')
        rgb = image['rgb']
        if rgb.dtype != np.uint8 or rgb.shape != (
                image['height'], image['width'], 3):
            errors.append('decoded RGB shape/dtype is not HxWx3 uint8')

        ordered = [odom_records[index] for index in sorted(odom_records)]
        delta_vector = np.asarray(
            [abs(row['header_time_sec'] - image['header_time_sec'])
             for row in ordered], dtype=np.float64)
        nearest_delta = (float(delta_vector.min()) if delta_vector.size
                         else float('inf'))
        nearest_delta_json = (nearest_delta if math.isfinite(nearest_delta)
                              else None)
        nearest_indices = [row['record_index'] for row, delta
                           in zip(ordered, delta_vector)
                           if abs(float(delta) - nearest_delta) <= TIE_EPS_SEC]
        nearest_candidates = [odom_candidate_record(
            odom_records, index, image['header_time_sec'])
            for index in nearest_indices]
        ats_image_pairs = pairs_by_image.get(record_index, [])
        ats_pair_indices = sorted({int(pair['odom_record_index'])
                                   for pair in ats_image_pairs})

        tie_is_material = False
        pair_diffs = []
        for left_pos in range(len(nearest_candidates)):
            for right_pos in range(left_pos + 1, len(nearest_candidates)):
                diff = pose_difference(nearest_candidates[left_pos],
                                       nearest_candidates[right_pos])
                pair_diffs.append(dict(
                    left=nearest_candidates[left_pos]['odom_record_index'],
                    right=nearest_candidates[right_pos]['odom_record_index'],
                    **diff))
                if (diff['w2c_max_abs'] > POSE_EPS
                        or diff['translation_m'] > POSE_EPS):
                    tie_is_material = True

        ats_selected_index = (ats_pair_indices[0]
                              if len(ats_pair_indices) == 1 else None)
        ats_selected_candidate = None
        if ats_selected_index is not None:
            ats_selected_candidate = odom_candidate_record(
                odom_records, ats_selected_index, image['header_time_sec'])

        pose_ok = False
        pose_reason = ''
        if ats_selected_candidate is not None:
            pose_ok, pose_reason = validate_se3(
                ats_selected_candidate['w2c'], 'w2c')
        if tie_is_material:
            status = 'blocked_duplicate_odom_header_stamp'
            errors.append('nearest odometry binding is non-unique with '
                          'distinct poses')
        elif len(ats_pair_indices) != 1:
            status = 'blocked_ats_contact_not_unique'
            errors.append('production ATS contact is not exactly one pair')
        elif ats_selected_candidate is None:
            status = 'blocked_ats_contact_record_missing'
            errors.append('production ATS odometry record is unavailable')
        elif ats_selected_candidate['delta_sec'] > ATS_SLOP_SEC:
            status = 'blocked_ats_contact_outside_slop'
            errors.append('production ATS contact exceeds the frozen slop')
        elif not pose_ok:
            status = 'blocked_invalid_pose'
            errors.append(pose_reason)
        elif errors:
            status = 'blocked_rgb_integrity'
        else:
            status = 'usable'

        scaled = scaled_intrinsics(calib, image['width'], image['height'])
        intr_ok, intr_reason = validate_intrinsics(
            [scaled['fx'], scaled['fy'], scaled['cx'], scaled['cy']],
            scaled['image_width'], scaled['image_height'], 'scaled')
        if status == 'usable' and not intr_ok:
            status = 'blocked_invalid_intrinsics'
            errors.append(intr_reason)

        # Decoded RGB is evidence for every frozen identity, including blocked
        # ties; only poses/intrinsics are withheld from the asset bundle.
        rgb_path = 'rgb/record_%06d.png' % record_index
        destination = out_dir / rgb_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not _write_rgb_png(destination, rgb):
            raise SystemExit('failed to write %s' % destination)
        rgb_sha256 = sha256_file(destination)

        check = dict(
            record_index=int(record_index),
            rgb_source_ordinal=int(frozen_row['rgb_source_ordinal']),
            stratum=int(frozen_row['stratum']),
            status=status,
            errors=errors,
            image_md5=image['image_md5'],
            payload_md5=image['payload_md5'],
            payload_bytes=image['payload_bytes'],
            rgb_sha256=rgb_sha256,
            rgb_path=rgb_path,
            header_time_sec=image['header_time_sec'],
            bag_time_sec=image['bag_time_sec'],
            bag_progress_sec=image['bag_progress_sec'],
            width=image['width'],
            height=image['height'],
            encoding=image['encoding'],
            step=image['step'],
            nearest_delta_sec=nearest_delta_json,
            nearest_odom_record_indices=nearest_indices,
            ats_contact_odom_record_indices=ats_pair_indices,
            ats_contact_odom_record_index=ats_selected_index,
            ats_contact_header_time_sec=(None if ats_selected_candidate is None
                                         else ats_selected_candidate[
                                             'odom_header_time_sec']),
            ats_contact_delta_sec=(None if ats_selected_candidate is None
                                   else ats_selected_candidate['delta_sec']),
            selected_odom_record_index=(ats_selected_index
                                         if status == 'usable' else None),
            selected_odom_header_time_sec=(
                None if status != 'usable'
                else ats_selected_candidate['odom_header_time_sec']),
            selected_delta_sec=(None if status != 'usable'
                                else ats_selected_candidate['delta_sec']),
            binding_rule=('production_ats_contact'
                          if status == 'usable' else None),
            tie_is_material=tie_is_material,
            candidate_pose_differences=pair_diffs,
        )
        checks.append(check)

        if status == 'usable':
            candidate = ats_selected_candidate
            R, T = camera_pose(np.asarray(candidate['w2c'], dtype=np.float64))
            usable_rows.append(dict(
                record_index=int(record_index),
                rgb_source_ordinal=int(frozen_row['rgb_source_ordinal']),
                stratum=int(frozen_row['stratum']),
                image_md5=image['image_md5'],
                payload_md5=image['payload_md5'],
                rgb_sha256=rgb_sha256,
                rgb_path=rgb_path,
                header_time_sec=image['header_time_sec'],
                bag_time_sec=image['bag_time_sec'],
                bag_progress_sec=image['bag_progress_sec'],
                image_width=image['width'],
                image_height=image['height'],
                odom_record_index=int(candidate['odom_record_index']),
                odom_header_time_sec=float(candidate['odom_header_time_sec']),
                odom_bag_time_sec=float(candidate['odom_bag_time_sec']),
                odom_delta_sec=float(candidate['delta_sec']),
                w2c=np.asarray(candidate['w2c'], dtype=np.float64),
                R=R,
                T=T,
                fx=float(scaled['fx']), fy=float(scaled['fy']),
                cx=float(scaled['cx']), cy=float(scaled['cy']),
                calib_width=int(scaled['calib_width']),
                calib_height=int(scaled['calib_height']),
                image=rgb,
            ))
        else:
            blocked_rows.append(dict(
                record_index=int(record_index),
                rgb_source_ordinal=int(frozen_row['rgb_source_ordinal']),
                stratum=int(frozen_row['stratum']),
                status=status,
                errors=errors,
                image_md5=image['image_md5'],
                payload_md5=image['payload_md5'],
                rgb_sha256=rgb_sha256,
                rgb_path=rgb_path,
                header_time_sec=image['header_time_sec'],
                bag_time_sec=image['bag_time_sec'],
                bag_progress_sec=image['bag_progress_sec'],
                width=image['width'],
                height=image['height'],
                nearest_delta_sec=nearest_delta_json,
                nearest_odom_record_indices=nearest_indices,
                ats_contact_odom_record_indices=ats_pair_indices,
                ats_contact_candidate=ats_selected_candidate,
                candidate_odom_records=nearest_candidates,
                candidate_pose_differences=pair_diffs,
            ))

    if len(checks) != 40:
        raise SystemExit('expected 40 per-image checks, got %d' % len(checks))
    if len(usable_rows) + len(blocked_rows) != 40:
        raise SystemExit('usable/blocked partition is not exhaustive')
    if any(row['status'] == 'blocked_missing_rgb' for row in blocked_rows):
        raise SystemExit('a frozen RGB record is missing; refusing to publish '
                         'a partial image set')

    out_dir.mkdir(parents=True, exist_ok=True)
    _write_npz(out_dir / 'assets.npz', usable_rows, calib)
    write_json(out_dir / 'blocked_pose_candidates.json', dict(
        schema=SCHEMA,
        frozen_identity_list_sha256=IDENTITY_HASH,
        policy=('A blocked record has no selected pose. Candidate records are '
                'reported only to show why the binding is non-unique or '
                'invalid; the production ATS selected candidate is evidence, '
                'not a promotion of either tied record.'),
        blocked_count=len(blocked_rows),
        records=blocked_rows,
    ))
    write_json(out_dir / 'rgb_manifest.json', dict(
        schema=SCHEMA,
        frozen_identity_list_sha256=IDENTITY_HASH,
        image_count=len(checks),
        images=[{key: row[key] for key in (
            'record_index', 'rgb_source_ordinal', 'stratum', 'status',
            'image_md5', 'payload_md5', 'payload_bytes', 'rgb_sha256',
            'rgb_path', 'header_time_sec', 'bag_time_sec',
            'bag_progress_sec', 'width', 'height', 'encoding', 'step')}
            for row in checks],
    ))
    write_json(out_dir / 'usable_assets_manifest.json', dict(
        schema=SCHEMA,
        frozen_identity_list_sha256=IDENTITY_HASH,
        usable_count=len(usable_rows),
        records=[{key: row[key] for key in (
            'record_index', 'rgb_source_ordinal', 'stratum', 'image_md5',
            'payload_md5', 'rgb_sha256', 'rgb_path', 'header_time_sec',
            'bag_time_sec', 'bag_progress_sec', 'image_width', 'image_height',
            'odom_record_index', 'odom_header_time_sec', 'odom_bag_time_sec',
            'odom_delta_sec', 'fx', 'fy', 'cx', 'cy', 'calib_width',
            'calib_height')}
            for row in usable_rows],
    ))
    preflight = dict(
        schema=SCHEMA,
        verdict=('incomplete_kf_e_assets' if blocked_rows
                 else 'complete_kf_e_assets'),
        experiment_condition_satisfied=(len(usable_rows) == 40),
        frozen=dict(
            path=str(frozen_path.resolve()),
            sha256=sha256_file(frozen_path),
            identity_list_sha256=IDENTITY_HASH,
            manifest_sha256=frozen['manifest_sha256'],
            count=len(selected),
        ),
        source=dict(
            bag=str(bag_path.resolve()),
            bag_sha256=bag_sha256,
            split=str(split_path.resolve()),
            split_sha256=split_sha256,
            publication_origin_sec=publication_origin_sec,
        ),
        calibration=dict(
            path=calib['path'],
            sha256=calib['sha256'],
            name='pinhole_m3dgr',
            width=calib['width'], height=calib['height'],
            fx=calib['fx'], fy=calib['fy'], cx=calib['cx'], cy=calib['cy'],
            T_lidar_camera=calib['T_lidar_camera_list'],
        ),
        contracts=dict(
            rgb_conversion='utils.image_identity.ros_image_to_rgb',
            image_md5='utils.image_identity.image_md5_uint8',
            ats='message_filters.ApproximateTimeSynchronizer',
            ats_queue_size=ATS_QUEUE_SIZE,
            ats_slop_sec=ATS_SLOP_SEC,
            pose_binding=('exactly one production ATS contact; block material '
                          'same-header odometry ties'),
            pose_chain=POSE_CHAIN,
            time_alignment=TIME_ALIGNMENT,
            w2c='T_lidar_camera @ inv(T_world_lidar)',
            camera_rotation='w2c[:3,:3].T',
            camera_translation='w2c[:3,3]',
            intrinsic_scaling='fx*image_w/calib_w, fy*image_h/calib_h, '
                              'cx*image_w/calib_w, cy*image_h/calib_h',
        ),
        counts=dict(
            frozen=len(selected),
            rgb_decoded=len(checks),
            usable=len(usable_rows),
            blocked=len(blocked_rows),
            minimum_required=40,
        ),
        blocked_record_indices=[row['record_index'] for row in blocked_rows],
        assets_npz=dict(
            path='assets.npz',
            usable_count=len(usable_rows),
            fields=sorted(_npz_fields()),
        ),
        per_image=checks,
    )
    write_json(out_dir / 'preflight.json', preflight)
    hashes = dict(
        schema=SCHEMA,
        files={
            name: sha256_file(out_dir / name)
            for name in ('assets.npz', 'blocked_pose_candidates.json',
                         'rgb_manifest.json', 'usable_assets_manifest.json',
                         'preflight.json')
        },
        rgb_pngs={
            row['rgb_path']: row['rgb_sha256'] for row in checks
            if row['rgb_path']
        },
        aggregate_rgb_manifest_sha256=canonical_sha256([
            (row['record_index'], row['rgb_sha256']) for row in checks
            if row['rgb_path']
        ]),
        aggregate_asset_manifest_sha256=canonical_sha256([
            (row['record_index'], row['odom_record_index'],
             row['rgb_sha256']) for row in usable_rows
        ]),
    )
    write_json(out_dir / 'bundle_sha256.json', hashes)
    print(json.dumps(dict(
        verdict=preflight['verdict'],
        experiment_condition_satisfied=preflight[
            'experiment_condition_satisfied'],
        counts=preflight['counts'],
        blocked_record_indices=preflight['blocked_record_indices'],
        output=str(out_dir.resolve()),
    ), sort_keys=True))
    return 0


def _write_rgb_png(path, rgb):
    import cv2
    if not cv2.imwrite(str(path), rgb[:, :, ::-1]):
        return False
    decoded = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if decoded is None:
        return False
    return bool(np.array_equal(decoded[:, :, ::-1], rgb))


def _npz_fields():
    return (
        'record_index', 'rgb_source_ordinal', 'stratum', 'image_md5',
        'payload_md5', 'rgb_sha256', 'rgb_path', 'header_time_sec',
        'bag_time_sec', 'bag_progress_sec', 'image_width', 'image_height',
        'odom_record_index', 'odom_header_time_sec', 'odom_bag_time_sec',
        'odom_delta_sec', 'w2c', 'R', 'T', 'fx', 'fy', 'cx', 'cy',
        'calib_width', 'calib_height', 'image')


def _write_npz(path, rows, calib):
    if not rows:
        raise SystemExit('no usable cameras; refusing to write an empty bundle')
    scalars = {
        'record_index': np.int64,
        'rgb_source_ordinal': np.int64,
        'stratum': np.int64,
        'image_md5': np.str_,
        'payload_md5': np.str_,
        'rgb_sha256': np.str_,
        'rgb_path': np.str_,
        'header_time_sec': np.float64,
        'bag_time_sec': np.float64,
        'bag_progress_sec': np.float64,
        'image_width': np.int32,
        'image_height': np.int32,
        'odom_record_index': np.int64,
        'odom_header_time_sec': np.float64,
        'odom_bag_time_sec': np.float64,
        'odom_delta_sec': np.float64,
        'fx': np.float64,
        'fy': np.float64,
        'cx': np.float64,
        'cy': np.float64,
        'calib_width': np.int32,
        'calib_height': np.int32,
    }
    payload = {}
    for name, dtype in scalars.items():
        payload[name] = np.asarray([row[name] for row in rows], dtype=dtype)
    for name in ('w2c', 'R', 'T', 'image'):
        payload[name] = np.stack([np.asarray(row[name]) for row in rows])
    payload['calib_name'] = np.asarray(['pinhole_m3dgr'] * len(rows))
    payload['calib_sha256'] = np.asarray([calib['sha256']] * len(rows))
    payload['T_lidar_camera'] = np.asarray(calib['T_lidar_camera'])
    np.savez_compressed(str(path), **payload)


if __name__ == '__main__':
    sys.exit(main())
