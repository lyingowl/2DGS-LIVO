#!/usr/bin/env python3
"""Normalize the real ROS reference camera package into the KF-E eval manifest.

CPU-only: reads ``reference_r1/reference_package``, verifies the frozen 40,
image payload/identity, SE(3), intrinsics and RGB/selected-odom watermarks, then
writes a normalized manifest consumed by ``utils.terminal_eval``.

The reference package itself is never modified.
"""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils import terminal_eval as te  # noqa: E402
from utils.image_identity import image_md5_uint8  # noqa: E402

DEFAULT_REFERENCE = (ROOT / 'output/s6/tmr_preflight/pair_live_prepare/'
                     'reference_r1/reference_package')
DEFAULT_FROZEN = ROOT / 'output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json'
DEFAULT_OUT = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/'
               'reference/fixed40_eval_manifest.json')


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def _matrix(value, name):
    array = np.asarray(value, dtype=np.float64)
    if array.shape != (4, 4) or not np.isfinite(array).all():
        raise SystemExit('%s is not a finite 4x4 matrix' % name)
    return array


ALT_ODOM_BY_RGB = {4131: 4136, 8228: 8224}


def _quaternion_to_rotation(qx, qy, qz, qw):
    x, y, z, w = float(qx), float(qy), float(qz), float(qw)
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w,
         2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z,
         2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w,
         1 - 2 * x * x - 2 * y * y],
    ], dtype=np.float64)


def build_pose_alternatives(manifest, reference, bag_index, bag_start):
    """Two alternative odom poses for the plan's ambiguity sensitivity test."""
    by_rgb = {int(camera['rgb_record_index']): camera
              for camera in manifest['cameras']}
    index = json.loads(Path(bag_index).read_text())
    records = {int(row['record_index']): row for row in index['records']}
    t_lidar_camera = _matrix(
        json.loads((Path(reference) / 'reference_cameras.json').read_text())
        ['calibration']['T_lidar_camera'], 'T_lidar_camera')
    alternatives = []
    for rgb_record, odom_record in sorted(ALT_ODOM_BY_RGB.items()):
        if rgb_record not in by_rgb:
            raise SystemExit('alternative base RGB %d not in fixed 40' % rgb_record)
        odom = records.get(int(odom_record))
        if odom is None or odom.get('kind') != 'odom':
            raise SystemExit('alternative odom %d missing/not odom' % odom_record)
        position = odom.get('position_xyz')
        quaternion = odom.get('quaternion_xyzw')
        if not position or not quaternion:
            raise SystemExit('alternative odom %d lacks pose' % odom_record)
        world_lidar = np.eye(4, dtype=np.float64)
        world_lidar[:3, :3] = _quaternion_to_rotation(*quaternion)
        world_lidar[:3, 3] = [float(v) for v in position]
        w2c = t_lidar_camera @ np.linalg.inv(world_lidar)
        base = by_rgb[rgb_record]
        alternatives.append(dict(
            ordinal=len(alternatives),
            alternative_for_image_md5=base['image_md5'],
            base_rgb_record_index=int(rgb_record),
            image_md5=base['image_md5'],
            payload_md5=base['payload_md5'],
            split='test',
            image_path=base['image_path'],
            image_sha256=base['image_sha256'],
            rgb_record_index=int(rgb_record),
            odom_record_index=int(odom_record),
            header_time_sec=float(base['header_time_sec']),
            odom_header_time_sec=float(odom['header_time_sec']),
            rgb_progress_sec=float(base['rgb_progress_sec']),
            odom_progress_sec=float(odom['header_time_sec']) - float(bag_start),
            w2c=w2c.tolist(),
            fx=float(base['fx']), fy=float(base['fy']),
            cx=float(base['cx']), cy=float(base['cy']),
            width=int(base['width']), height=int(base['height']),
            alternative_reason='same-header different-payload odom candidate; '
                               'sensitivity only, never the main pose',
        ))
    return dict(
        schema='tmr-kf-e-pose-alternatives-v1',
        identity_list_sha256=te.EXPECTED_IDENTITY_SHA256,
        main_manifest_sha256=_canonical(manifest),
        bag_index=str(Path(bag_index).resolve()),
        bag_index_sha256=_sha256_file(bag_index),
        alternatives=alternatives,
        semantics='two plan-specified ambiguity alternatives (RGB 4131->odom 4136, '
                  'RGB 8228->odom 8224); evaluated after the main 40 on the same '
                  'terminal map; never replaces the main pose or denominator',
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--reference', default=str(DEFAULT_REFERENCE))
    parser.add_argument('--frozen', default=str(DEFAULT_FROZEN))
    parser.add_argument('--out', default=str(DEFAULT_OUT))
    parser.add_argument('--package-sha256', default='',
                        help='Expected bundle aggregate SHA256 (optional strict check).')
    parser.add_argument('--alternatives-out', default='',
                        help='Write the two alternative-odom cameras for pose sensitivity.')
    args = parser.parse_args(argv)

    reference = Path(args.reference)
    package_json = reference / 'reference_cameras.json'
    if not package_json.is_file():
        raise SystemExit('reference package manifest missing: %s' % package_json)
    payload = json.loads(package_json.read_text())
    if payload.get('schema') != 'tmr-pair-live-reference-cameras-v1':
        raise SystemExit('unsupported reference package schema: %r' % payload.get('schema'))
    if int(payload.get('camera_count', -1)) != 40:
        raise SystemExit('reference package is not 40 cameras')
    cameras = payload.get('cameras') or []
    if len(cameras) != 40:
        raise SystemExit('reference camera array is not 40')

    frozen, selected = te._load_frozen(args.frozen)
    expected = {row['image_md5']: row for row in selected}
    if payload.get('contracts', {}).get('frozen_identity_list_sha256') != \
            te.EXPECTED_IDENTITY_SHA256:
        raise SystemExit('reference package frozen identity hash mismatch')
    if _sha256_file(args.frozen) != '38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4':
        raise SystemExit('frozen manifest file hash drift')

    if args.package_sha256:
        bundle = json.loads((reference / 'bundle_sha256.json').read_text())
        if bundle.get('aggregate_sha256') != args.package_sha256:
            raise SystemExit('reference bundle aggregate mismatch')

    source = payload['source']
    bag_start = float(source['bag_start_time_sec'])
    t_lidar_camera = _matrix(payload['calibration']['T_lidar_camera'],
                             'T_lidar_camera')
    watermarks = payload['source_watermarks']
    rgb_wm = (int(watermarks['rgb_max_header_nsec_key'])
              - int(watermarks['bag_start_nsec_key'])) / 1e9
    odom_wm = (int(watermarks['odom_max_header_nsec_key'])
               - int(watermarks['bag_start_nsec_key'])) / 1e9

    normalized = []
    seen = set()
    max_rgb = max_odom = -math.inf
    for ordinal, camera in enumerate(cameras):
        md5 = str(camera.get('image_md5') or '')
        if md5 not in expected or md5 in seen:
            raise SystemExit('camera %d identity missing/duplicate: %s' % (ordinal, md5))
        seen.add(md5)
        if camera.get('split') != 'test':
            raise SystemExit('camera %s is not split=test' % md5)
        if int(camera.get('ordinal', -1)) != ordinal:
            raise SystemExit('camera ordinal is not contiguous at %d' % ordinal)
        if int(camera.get('record_index', -1)) != int(expected[md5]['record_index']):
            raise SystemExit('camera %s record_index mismatch' % md5)
        image_path = reference / str(camera['rgb_path'])
        raw_path = reference / str(camera['raw_path'])
        if not image_path.is_file() or not raw_path.is_file():
            raise SystemExit('camera %s image/payload missing' % md5)
        if _sha256_file(image_path) != camera['rgb_png_sha256']:
            raise SystemExit('camera %s png sha256 mismatch' % md5)
        if _sha256_file(raw_path) != camera['rgb_raw_sha256']:
            raise SystemExit('camera %s raw payload sha256 mismatch' % md5)
        from PIL import Image
        with Image.open(image_path) as image:
            decoded = np.asarray(image.convert('RGB'), dtype=np.uint8)
        if (decoded.shape[1], decoded.shape[0]) != (int(camera['image_width']),
                                                    int(camera['image_height'])):
            raise SystemExit('camera %s decoded shape mismatch' % md5)
        if image_md5_uint8(decoded) != md5:
            raise SystemExit('camera %s decoded image_md5 mismatch' % md5)
        raw = raw_path.read_bytes()
        if hashlib.md5(raw).hexdigest() != camera['payload_md5']:
            raise SystemExit('camera %s payload md5 mismatch' % md5)

        w2c = _matrix(camera['w2c'], 'w2c')
        world_lidar = _matrix(camera['T_world_lidar'], 'T_world_lidar')
        recomputed = t_lidar_camera @ np.linalg.inv(world_lidar)
        if not np.allclose(w2c, recomputed, atol=1e-9, rtol=0.0):
            raise SystemExit('camera %s w2c is not T_lidar_camera @ inv(T_world_lidar)'
                             % md5)
        rotation = w2c[:3, :3]
        if not 0.99 <= abs(float(np.linalg.det(rotation))) <= 1.01:
            raise SystemExit('camera %s rotation is not SE(3)' % md5)
        if not np.allclose(w2c[3], [0.0, 0.0, 0.0, 1.0], atol=1e-9):
            raise SystemExit('camera %s last row mismatch' % md5)
        for key in ('fx', 'fy', 'cx', 'cy'):
            if not math.isfinite(float(camera[key])) or float(camera[key]) <= 0:
                raise SystemExit('camera %s intrinsic %s invalid' % (md5, key))
        # The package JSON carries source header times; progress is measured
        # from the frozen bag publication origin, never from wall time.
        rgb_progress = float(camera['header_time_sec']) - bag_start
        odom_progress = float(camera.get('odom_bag_time_sec',
                                         camera['odom_header_time_sec'])) - bag_start
        if not (math.isfinite(rgb_progress) and math.isfinite(odom_progress)):
            raise SystemExit('camera %s source progress missing' % md5)
        max_rgb = max(max_rgb, rgb_progress)
        max_odom = max(max_odom, odom_progress)
        normalized.append(dict(
            ordinal=ordinal, image_md5=md5, payload_md5=camera['payload_md5'],
            split='test', image_path=str(image_path.resolve()),
            image_sha256=camera['rgb_png_sha256'],
            rgb_record_index=int(camera['record_index']),
            odom_record_index=int(camera['odom_record_index']),
            header_time_sec=float(camera['header_time_sec']),
            odom_header_time_sec=float(camera['odom_header_time_sec']),
            rgb_progress_sec=rgb_progress, odom_progress_sec=odom_progress,
            w2c=w2c.tolist(),
            fx=float(camera['fx']), fy=float(camera['fy']),
            cx=float(camera['cx']), cy=float(camera['cy']),
            width=int(camera['image_width']), height=int(camera['image_height']),
            pair_id=camera.get('pair_id'),
            runtime_recv_id_rgb=int(camera.get('runtime_recv_id_rgb', -1)),
            runtime_recv_id_odom=int(camera.get('runtime_recv_id_odom', -1)),
            provider_decision=camera.get('provider_decision'),
            provider_reason=camera.get('provider_reason'),
        ))
    if seen != set(expected):
        raise SystemExit('reference package does not cover frozen 40 exactly')
    if max_rgb > rgb_wm + 1e-6 or max_odom > odom_wm + 1e-6:
        raise SystemExit('reference watermark shortfall: rgb %.6f/%.6f odom %.6f/%.6f'
                         % (max_rgb, rgb_wm, max_odom, odom_wm))

    manifest = dict(
        schema=te.SCHEMA,
        identity_list_sha256=te.EXPECTED_IDENTITY_SHA256,
        frozen_manifest=str(Path(args.frozen).resolve()),
        frozen_manifest_sha256=_sha256_file(args.frozen),
        reference_package=str(reference.resolve()),
        reference_package_manifest_sha256=_sha256_file(package_json),
        reference_package_bundle_sha256=(
            json.loads((reference / 'bundle_sha256.json').read_text())
            .get('aggregate_sha256')),
        reference_run_id=payload.get('run_id'),
        bag_sha256=source.get('hashes', {}).get('bag'),
        bag_path=source.get('bag'),
        rgb_watermark_sec=rgb_wm, odom_watermark_sec=odom_wm,
        rgb_max_header_nsec_key=int(watermarks['rgb_max_header_nsec_key']),
        odom_max_header_nsec_key=int(watermarks['odom_max_header_nsec_key']),
        provider_acceptance=dict(
            accepted=int(payload.get('counts', {}).get('provider_accepted', -1)),
            rejected=int(payload.get('counts', {}).get('provider_rejected', -1)),
            reason='reference CPU capture clock-initialization limitation; '
                   'does not prove training admission',
        ),
        cameras=normalized,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + '\n')
    preflight = dict(
        schema='tmr-kf-e-reference-preflight-v1', ok=True,
        reference_package=str(reference.resolve()),
        reference_manifest_sha256=manifest['reference_package_manifest_sha256'],
        frozen_manifest_sha256=manifest['frozen_manifest_sha256'],
        identity_list_sha256=te.EXPECTED_IDENTITY_SHA256,
        n_cameras=len(normalized), all_test=True,
        max_rgb_progress_sec=max_rgb, max_odom_progress_sec=max_odom,
        rgb_watermark_sec=rgb_wm, odom_watermark_sec=odom_wm,
        normalized_manifest=str(out.resolve()),
        normalized_manifest_sha256=_sha256_file(out),
        provider_acceptance=manifest['provider_acceptance'],
        checks=dict(image_sha256=True, decoded_image_md5=True, payload_md5=True,
                    se3=True, intrinsics=True, frozen_identity=True,
                    watermarks=True, no_frame_deletion=True),
    )
    (out.parent / 'preflight.json').write_text(
        json.dumps(preflight, indent=2, sort_keys=True, allow_nan=False) + '\n')
    if args.alternatives_out:
        alternatives = build_pose_alternatives(
            manifest, reference,
            payload['source']['bag_index'], bag_start)
        alternatives['main_manifest_sha256'] = _sha256_file(out)
        alt_path = Path(args.alternatives_out)
        alt_path.write_text(json.dumps(alternatives, indent=2, sort_keys=True,
                                       allow_nan=False) + '\n')
        preflight['pose_alternatives'] = dict(
            path=str(alt_path.resolve()), sha256=_sha256_file(alt_path),
            n=len(alternatives['alternatives']),
            records=[row['odom_record_index'] for row in alternatives['alternatives']])
        (out.parent / 'preflight.json').write_text(
            json.dumps(preflight, indent=2, sort_keys=True, allow_nan=False) + '\n')
    print(json.dumps(preflight, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
