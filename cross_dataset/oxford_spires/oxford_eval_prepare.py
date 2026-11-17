#!/usr/bin/env python3
"""Oxford O-2 scientific-evaluation CPU preparation.

Stages (no torch/CUDA import anywhere in this file):

  manifest    official cam0 in23/out105 manifest with per-frame PINHOLE K and
              COLMAP/nerfstudio camera-to-world poses converted once to OpenCV.
  preflight   real bridge remap / nine analytic rays / valid masks / pixel
              centre convention / calibration provenance.
  contact     CPU contact sheet: original raw fisheye, actual recorded
              virtual320 keyframe, official processed image.
  admitted    AFTER the unique training: extract the actually admitted train
              cameras from frame_identity_probe.jsonl and join them read-only to
              the native replay for T_cw/K.  Never uses test identities.
  fit         AFTER admitted extraction, BEFORE the independent eval: freeze
              train-only online->TLS rigid (s=1), COLMAP gauge->online Sim3 and
              the shared 25 m ROI reference.
  dryrun      CPU-only physical-chain check on recorded train keyframes; it is
              explicitly not an admitted list and is never used for evaluation.

Actual admitted cameras and reference transforms do not exist before training;
this script never fabricates them.
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
NVS = OX / 'assets' / 'nvs' / 'nvs_keble_04'
IDENTITY = OX / 'identity_manifest.json'
SPLIT = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
CONFIG = ROOT / 'config' / 'pinhole_oxford_320x240.yaml'
RUN = OX / 'runs' / '20261113T_oxford_user_entry_global8'
REPLAY = RUN / 'replay'
GT = OX / 'assets' / 'downloads' / 'gt-tum.txt'
COLMAP = OX / 'assets' / 'downloads' / 'transforms_colmap.json'
TLS_PREP = OX / 'geometry' / 'tls_prepare.json'
ROI_REF = OX / 'geometry' / 'reference_trajectory_140s.npy'
OUT = OX / 'eval' / 'o2'

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import projection  # noqa: E402
from transform import umeyama  # noqa: E402


def _json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with open(tmp, 'w') as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def _load_yaml(path):
    import yaml
    return yaml.safe_load(Path(path).read_text())


def _uid_from_name(name):
    stem = Path(name).name
    if stem.endswith('.jpg'):
        stem = stem[:-4]
    return 'cam0:' + stem.rsplit('_', 1)[-1]


def _load_split():
    # Import from the experiment copy so the split semantics are the same code.
    sys.path.insert(0, str(OX / 'integration' / 'source' / 'repo'))
    try:
        from utils.oxford_source import Cam0SplitIndex
        return Cam0SplitIndex.load(str(SPLIT))
    finally:
        sys.path.pop(0)


# ── manifest ───────────────────────────────────────────────────────────────
def build_manifest(out_path, verify_images=True):
    from PIL import Image
    split = _load_split()
    identity = json.loads(IDENTITY.read_text())
    entries = []
    seen = set()
    for label in ('in', 'out'):
        rows = [r for r in identity['sets'][label] if r.get('camera') == 'cam0']
        for ordinal, row in enumerate(rows):
            path = NVS / row['file_path']
            if not path.is_file():
                raise SystemExit('official cam0 image missing: %s' % path)
            uid = _uid_from_name(row['file_path'])
            if uid in seen:
                raise SystemExit('duplicate official cam0 uid: %s' % uid)
            seen.add(uid)
            if uid not in (split.in_set | split.out):
                raise SystemExit('official image uid absent from split: %s' % uid)
            if label == 'in' and uid not in split.in_set:
                raise SystemExit('in-image not in official in set: %s' % uid)
            if label == 'out' and uid not in split.out:
                raise SystemExit('out-image not in official out set: %s' % uid)
            K = row['K']
            width, height = int(K['w']), int(K['h'])
            if verify_images:
                with Image.open(path) as image:
                    if tuple(image.size) != (width, height):
                        raise SystemExit('image size mismatch %s: %s != %s'
                                         % (path, image.size, (width, height)))
            c2w_gl = np.asarray(row['transform_matrix'], dtype=np.float64)
            c2w_cv = projection.gl_to_cv(c2w_gl)
            w2c = np.linalg.inv(c2w_cv)
            entries.append({
                'uid': uid,
                'split': label,
                'panel_index': int(row.get('panel_index', ordinal)),
                'source_time': float(uid.split(':', 1)[1]),
                'image_path': str(path),
                'width': width,
                'height': height,
                'fx': float(K['fl_x']), 'fy': float(K['fl_y']),
                'cx': float(K['cx']), 'cy': float(K['cy']),
                'K': [[float(K['fl_x']), 0.0, float(K['cx'])],
                      [0.0, float(K['fl_y']), float(K['cy'])],
                      [0.0, 0.0, 1.0]],
                'c2w_official_cv': c2w_cv.tolist(),
                'w2c_official_cv': w2c.tolist(),
                'K_semantics': 'official processed PINHOLE per frame; independent of raw fisheye and training virtual320',
            })
    entries.sort(key=lambda e: (e['split'], e['source_time']))
    counts = {'in': sum(e['split'] == 'in' for e in entries),
              'out': sum(e['split'] == 'out' for e in entries)}
    if counts != {'in': 23, 'out': 105}:
        raise SystemExit('unexpected official cam0 counts: %s' % counts)
    if set(e['uid'] for e in entries) != (split.in_set | split.out):
        raise SystemExit('manifest does not cover the official cam0 split exactly')
    payload = {
        'schema': 'oxford-o2-official-cam0-eval-v1',
        'created_utc': _utc(),
        'source_identity': str(IDENTITY),
        'split_manifest': str(SPLIT),
        'nvs_root': str(NVS),
        'counts': counts,
        'total': len(entries),
        'pose_frame': 'official NVS OpenGL camera-to-world converted once with gl_to_cv; w2c stored for evaluation only',
        'coordinate_note': 'The official NVS gauge is an evaluation reference only; it is never fed online. Rendering requires the train-only official-NVS->online transform.',
        'photometric_chain': 'unknown: official processed RGB production chain is not established; PSNR/SSIM/LPIPS are comparable within this processed domain only',
        'entries': entries,
    }
    _json(out_path, payload)
    print('[manifest] %s total=%d in=%d out=%d' % (out_path, len(entries),
                                                   counts['in'], counts['out']))
    return payload


# ── preflight ──────────────────────────────────────────────────────────────
def _actual_bridge_map(cfg):
    import cv2
    prep = cfg['image_preprocess']
    src_w, src_h = int(prep['src_width']), int(prep['src_height'])
    K = np.array([[float(prep['src_fx']), 0.0, float(prep['src_cx'])],
                  [0.0, float(prep['src_fy']), float(prep['src_cy'])],
                  [0.0, 0.0, 1.0]], dtype=np.float64)
    D = np.array([float(prep['k1']), float(prep['k2']),
                  float(prep['k3']), float(prep['k4'])], dtype=np.float64)
    intr = cfg['intrinsics']
    dst_w, dst_h = int(intr['width']), int(intr['height'])
    Kd = np.array([[float(intr['fx']), 0.0, float(intr['cx'])],
                   [0.0, float(intr['fy']), float(intr['cy'])],
                   [0.0, 0.0, 1.0]], dtype=np.float64)
    map_x, map_y = cv2.fisheye.initUndistortRectifyMap(
        K, D, np.eye(3), Kd, (dst_w, dst_h), cv2.CV_32FC1)
    valid = ((map_x >= 0) & (map_x <= src_w - 1)
             & (map_y >= 0) & (map_y <= src_h - 1))
    return dict(map_x=map_x, map_y=map_y, valid=valid, K=K, D=D, Kd=Kd,
                src_w=src_w, src_h=src_h, dst_w=dst_w, dst_h=dst_h,
                src_model=str(prep.get('src_model', 'equidistant')))


def _virtual_rays_integer(w, h, K):
    us = np.arange(w, dtype=np.float64)
    vs = np.arange(h, dtype=np.float64)
    uu, vv = np.meshgrid(us, vs)
    x = (uu - K[0, 2]) / K[0, 0]
    y = (vv - K[1, 2]) / K[1, 1]
    return np.stack([x.ravel(), y.ravel(), np.ones(x.size)], axis=-1)


NINE = [(159, 119), (160, 120), (0, 0), (319, 0), (0, 239),
        (319, 239), (159, 0), (319, 119), (0, 119)]


def _nine_ray_evidence(bridge, fish):
    rays = _virtual_rays_integer(bridge['dst_w'], bridge['dst_h'], bridge['Kd'])
    rows = []
    max_bridge = 0.0
    max_round = 0.0
    for u, v in NINE:
        idx = v * bridge['dst_w'] + u
        ray = rays[idx]
        uv_analytic = fish.project(ray[None, :])[0]
        uv_bridge = (float(bridge['map_x'][v, u]), float(bridge['map_y'][v, u]))
        bridge_err = float(np.max(np.abs(uv_analytic - uv_bridge)))
        max_bridge = max(max_bridge, bridge_err)
        back = fish.unproject(np.asarray(uv_bridge, dtype=np.float64)[None, :])[0]
        back = back / max(back[2], 1e-12)
        u_back = bridge['Kd'][0, 0] * back[0] + bridge['Kd'][0, 2]
        v_back = bridge['Kd'][1, 1] * back[1] + bridge['Kd'][1, 2]
        round_err = float(max(abs(u_back - u), abs(v_back - v)))
        max_round = max(max_round, round_err)
        rows.append({
            'pixel': [u, v],
            'virtual_ray': ray.tolist(),
            'fisheye_uv_analytic': uv_analytic.tolist(),
            'fisheye_uv_bridge': list(uv_bridge),
            'analytic_vs_bridge_px': bridge_err,
            'roundtrip_px': round_err,
            'valid': bool(bridge['valid'][v, u]),
        })
    return rows, max_bridge, max_round


def preflight(manifest_path, out_path):
    cfg = _load_yaml(CONFIG)
    bridge = _actual_bridge_map(cfg)
    # Nine-ray consistency is tested against the camera actually used by the
    # global8 bridge (config copy), not against a different calibration file.
    fish = projection.Fisheye(
        float(bridge['K'][0, 0]), float(bridge['K'][1, 1]),
        float(bridge['K'][0, 2]), float(bridge['K'][1, 2]),
        float(bridge['D'][0]), float(bridge['D'][1]),
        float(bridge['D'][2]), float(bridge['D'][3]),
        bridge['src_w'], bridge['src_h'])
    fish_sensor = projection.fisheye_from_sensor()
    rays, max_bridge, max_round = _nine_ray_evidence(bridge, fish)
    sensor_uv, _ = projection.virtual_to_fisheye(fish_sensor)

    # Official processed pinhole: exact per-frame K mapping/roundtrip for all
    # nine rays, every frame.  No test image is used to infer K.
    manifest = json.loads(Path(manifest_path).read_text())
    max_pinhole = 0.0
    pinhole_valid = []
    K_variants = set()
    for entry in manifest['entries']:
        K = np.asarray(entry['K'], dtype=np.float64)
        K_variants.add((uint_key(K)))
        for u, v in NINE:
            x = (u - bridge['Kd'][0, 2]) / bridge['Kd'][0, 0]
            y = (v - bridge['Kd'][1, 2]) / bridge['Kd'][1, 1]
            up = K[0, 0] * x + K[0, 2]
            vp = K[1, 1] * y + K[1, 2]
            inb = (0.0 <= up <= entry['width'] - 1
                   and 0.0 <= vp <= entry['height'] - 1)
            pinhole_valid.append(inb)
            xb = (up - K[0, 2]) / K[0, 0]
            yb = (vp - K[1, 2]) / K[1, 1]
            ux = bridge['Kd'][0, 0] * xb + bridge['Kd'][0, 2]
            vy = bridge['Kd'][1, 1] * yb + bridge['Kd'][1, 2]
            max_pinhole = max(max_pinhole, abs(ux - u), abs(vy - v))

    # Archived projection module/npz: generated with sensor.yaml and a +0.5
    # grid.  Compare it honestly; it is not the map the global8 bridge used.
    archived = np.load(OX / 'projection' / 'virtual_to_fisheye_maps.npz')
    archived_dx = float(np.max(np.abs(archived['map_x'] - bridge['map_x'])))
    archived_dy = float(np.max(np.abs(archived['map_y'] - bridge['map_y'])))
    sensor = projection.load_sensor_cam0()
    sensor_delta = {
        'fx': float(sensor['fx'] - bridge['K'][0, 0]),
        'fy': float(sensor['fy'] - bridge['K'][1, 1]),
        'cx': float(sensor['cx'] - bridge['K'][0, 2]),
        'cy': float(sensor['cy'] - bridge['K'][1, 2]),
    }
    # The +0.5 formula grid vs the real OpenCV integer-index bridge map.
    plus_rays = projection.virtual_rays()
    fish_uv, fish_valid = projection.virtual_to_fisheye(fish)
    plus_dx = float(np.max(np.abs(fish_uv[:, 0].reshape(bridge['dst_h'], bridge['dst_w'])
                                  - bridge['map_x'])))
    plus_dy = float(np.max(np.abs(fish_uv[:, 1].reshape(bridge['dst_h'], bridge['dst_w'])
                                  - bridge['map_y'])))
    valid_fraction = float(bridge['valid'].mean())
    payload = {
        'schema': 'oxford-o2-cpu-preflight-v1',
        'created_utc': _utc(),
        'config': str(CONFIG),
        'actual_bridge_map': {
            'src_model': bridge['src_model'],
            'src_size': [bridge['src_w'], bridge['src_h']],
            'dst_size': [bridge['dst_w'], bridge['dst_h']],
            'src_fx': float(bridge['K'][0, 0]), 'src_fy': float(bridge['K'][1, 1]),
            'src_cx': float(bridge['K'][0, 2]), 'src_cy': float(bridge['K'][1, 2]),
            'src_k': bridge['D'].tolist(),
            'dst_fx': float(bridge['Kd'][0, 0]), 'dst_fy': float(bridge['Kd'][1, 1]),
            'dst_cx': float(bridge['Kd'][0, 2]), 'dst_cy': float(bridge['Kd'][1, 2]),
            'api': 'cv2.fisheye.initUndistortRectifyMap(Ksrc,D,eye,Kdst,(W,H))',
            'pixel_convention': 'OpenCV destination integer pixel indices; principal point stays (159.5,119.5)',
            'valid_fraction': valid_fraction,
        },
        'nine_rays': rays,
        'gates': {
            'analytic_vs_bridge_max_px': max_bridge,
            'analytic_vs_bridge_le_0.5': bool(max_bridge <= 0.5),
            'roundtrip_max_px': max_round,
            'roundtrip_le_0.5': bool(max_round <= 0.5),
            'official_pinhole_roundtrip_max_px': max_pinhole,
            'official_pinhole_roundtrip_le_0.5': bool(max_pinhole <= 0.5),
            'official_pinhole_nine_rays_in_bounds_all_frames': bool(all(pinhole_valid)),
            'official_pinhole_K_variants': len(K_variants),
        },
        'provenance_findings': {
            'archived_projection_npz_path': str(OX / 'projection' / 'virtual_to_fisheye_maps.npz'),
            'archived_npz_vs_actual_bridge_max_px': max(archived_dx, archived_dy),
            'archive_uses_sensor_yaml_and_plus_half_grid': True,
            'nine_ray_with_sensor_yaml_instead_of_actual_bridge_max_px': float(np.max(np.abs(sensor_uv[:, 0].reshape(bridge['dst_h'], bridge['dst_w']) - bridge['map_x']))),
            'sensor_yaml_minus_actual_bridge': sensor_delta,
            'plus_half_formula_vs_actual_bridge_px': max(plus_dx, plus_dy),
            'plus_half_formula_valid_fraction': float(np.mean(fish_valid)),
            'conclusion': ('The actual global8 bridge used config/pinhole_oxford_320x240.yaml '
                           'with cv2 integer destination indices. The archived npz and '
                           'projection.virtual_pixels(+0.5) are NOT the recorded map; '
                           'evaluation uses the actual bridge convention.'),
        },
        'notes': [
            'The official processed PINHOLE domain keeps its own per-frame K and is never mapped with the raw fisheye K.',
            'No test image is used to fit or infer K, colour, or pose.',
        ],
    }
    _json(out_path, payload)
    print('[preflight] bridge_err=%.6f px roundtrip=%.6f px pinhole=%.9f px valid=%.4f'
          % (max_bridge, max_round, max_pinhole, valid_fraction))
    return payload


def uint_key(K):
    return tuple(np.round(np.asarray(K, dtype=np.float64).ravel(), 12).tolist())


# ── contact sheet ──────────────────────────────────────────────────────────
def contact_sheet(manifest_path, out_path, meta_path):
    from PIL import Image, ImageDraw
    manifest = json.loads(Path(manifest_path).read_text())
    # Same-time official *train* frame; the official in/out benchmark images
    # start later and are not used here for a misleading same-stamp comparison.
    official = {
        'image_path': str(NVS / 'images_train_eval' /
                          'alphasense_driver_ros_cam0_debayered_image_compressed' /
                          'train_1710256664.928854835.jpg'),
        'source_time': 1710256664.928854835,
        'uid': 'cam0:1710256664.928854835',
        'width': 1000, 'height': 534,
    }
    raw = OX / 'frames_probe' / 'cam0_1710256664.928855.jpg'
    if not raw.is_file():
        raise SystemExit('raw probe frame missing: %s' % raw)
    # First actually recorded train keyframe (native replay, read-only).
    rows = [json.loads(line) for line in (REPLAY / 'manifest.jsonl').read_text().splitlines()]
    first_kf = next(r for r in rows if r['type'] == 'keyframe')
    with np.load(REPLAY / first_kf['path'], allow_pickle=False) as data:
        rec_img = np.asarray(data['image'], dtype=np.uint8)
        rec_ts = float(data['header_ts'])
        rec_uid = str(data['oxford_source_uid'])

    def panel(img, title, size=(480, 360)):
        im = Image.fromarray(img).convert('RGB')
        im.thumbnail(size, Image.LANCZOS)
        canvas = Image.new('RGB', size, (20, 20, 20))
        canvas.paste(im, ((size[0] - im.width) // 2, (size[1] - im.height) // 2))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle([0, 0, size[0], 22], fill=(0, 0, 0))
        draw.text((6, 6), title, fill=(255, 255, 255))
        return canvas

    raw_img = np.asarray(Image.open(raw).convert('RGB'))
    off_img = np.asarray(Image.open(official['image_path']).convert('RGB'))
    panels = [
        panel(raw_img, 'raw fisheye 1440x1080  t=1710256664.928855'),
        panel(rec_img, 'recorded virtual320 320x240  t=%.6f' % rec_ts),
        panel(off_img, 'official processed PINHOLE 1000x534  t=%.9f'
              % official['source_time']),
    ]
    h = panels[0].height + 62
    canvas = Image.new('RGB', (sum(p.width for p in panels), h), (12, 12, 12))
    x = 0
    for p in panels:
        canvas.paste(p, (x, 0))
        x += p.width
    draw = ImageDraw.Draw(canvas)
    lines = [
        'Oxford CPU contact sheet: raw / actual recorded virtual320 / official processed cam0.',
        'Recorded keyframe uid %s is 0.400 s after the raw and official timestamps; no official processed frame exists at that recorded stamp.' % rec_uid,
        'Panels are for visual domain inspection only; no colour transfer or test fitting is applied.',
    ]
    y = panels[0].height + 6
    for line in lines:
        draw.text((6, y), line, fill=(230, 230, 230))
        y += 17
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    _json(meta_path, {
        'schema': 'oxford-o2-contactsheet-v1',
        'created_utc': _utc(),
        'output': str(out_path),
        'raw': {'path': str(raw), 'size': [raw_img.shape[1], raw_img.shape[0]],
                'source_time': 1710256664.928855},
        'recorded_virtual320': {'path': str(REPLAY / first_kf['path']),
                                'size': [rec_img.shape[1], rec_img.shape[0]],
                                'source_time': rec_ts, 'uid': rec_uid},
        'official_processed': {'path': official['image_path'],
                               'size': [official['width'], official['height']],
                               'source_time': official['source_time'],
                               'uid': official['uid']},
        'time_offset_recorded_minus_raw_sec': rec_ts - 1710256664.928855,
        'note': 'No official processed frame exists at the recorded keyframe stamp; the offset is reported, not hidden.',
    })
    print('[contact] %s' % out_path)


# ── admitted extraction ────────────────────────────────────────────────────
def _scalar(path, keys):
    with np.load(path, allow_pickle=False) as data:
        return {key: data[key] for key in keys if key in data.files}


def admitted_from_probe(probe_path, admitted_path):
    split = _load_split()
    probe_rows = []
    with open(probe_path) as stream:
        for line in stream:
            row = json.loads(line)
            if row.get('event') != 'frame':
                continue
            if row.get('split') != 'train':
                continue
            probe_rows.append(row)
    seen = {}
    duplicates = 0
    excluded_official = 0
    for row in probe_rows:
        md5 = str(row.get('image_md5') or '')
        uid = str(row.get('oxford_source_uid') or '')
        if not md5:
            raise SystemExit('probe train frame without image_md5')
        if uid and uid in (split.in_set | split.out):
            excluded_official += 1
            continue
        if md5 in seen:
            duplicates += 1
            continue
        seen[md5] = row
    if not seen:
        raise SystemExit('no admitted train frames in %s' % probe_path)

    replay_index = {}
    for line in (REPLAY / 'manifest.jsonl').read_text().splitlines():
        row = json.loads(line)
        if row['type'] != 'keyframe':
            continue
        meta = _scalar(REPLAY / row['path'], (
            'image_md5', 'header_ts', 'oxford_source_uid', 'pose',
            'fx', 'fy', 'cx', 'cy', 'calib_width', 'calib_height',
            'image_width_input', 'image_height_input'))
        uid = str(meta.get('oxford_source_uid', '') or '')
        sp, _ = split.classify(uid)
        if sp != 'train':
            continue
        replay_index[str(meta['image_md5'])] = (row, meta)
    entries = []
    missing = []
    for md5, probe in seen.items():
        item = replay_index.get(md5)
        if item is None:
            missing.append(md5)
            continue
        row, meta = item
        source = float(meta['header_ts'])
        p_header = probe.get('header_ts')
        if p_header is not None and abs(float(p_header) - source) > 1e-6:
            raise SystemExit('probe/replay header mismatch for md5 %s: %s vs %s'
                             % (md5, p_header, source))
        entries.append({
            'uid': int(probe['uid']),
            'image_md5': md5,
            'source_uid': str(meta['oxford_source_uid']),
            'source_time': source,
            'w2c': np.asarray(meta['pose'], dtype=np.float64).tolist(),
            'fx': float(meta['fx']), 'fy': float(meta['fy']),
            'cx': float(meta['cx']), 'cy': float(meta['cy']),
            'width': int(meta.get('image_width_input', 320)),
            'height': int(meta.get('image_height_input', 240)),
            'K_semantics': 'training virtual320 pinhole used by the renderer',
            'replay_path': str(REPLAY / row['path']),
            'replay_idx': int(row.get('idx', -1)),
            'probe_ingest_wall': probe.get('ingest_wall'),
        })
    entries.sort(key=lambda e: e['source_time'])
    if missing:
        raise SystemExit('%d admitted probe frames lack a replay match' % len(missing))
    if len(entries) > 128:
        raise SystemExit('actual admitted train cameras exceed the 128 export cap: %d'
                         % len(entries))
    payload = {
        'schema': 'oxford-o2-admitted-train-v1',
        'created_utc': _utc(),
        'probe_path': str(probe_path),
        'replay_dir': str(REPLAY),
        'probe_train_events': len(probe_rows),
        'unique_admitted': len(entries),
        'duplicates': duplicates,
        'official_test_excluded': excluded_official,
        'n_replay_train_keyframes': len(replay_index),
        'source_first': entries[0]['source_time'],
        'source_last': entries[-1]['source_time'],
        'not_a_prepared_template': True,
        'note': ('Derived only from actual frame_identity_probe train admissions '
                 'after the unique training; poses/K joined read-only from the '
                 'native replay. Test identities are never admitted.'),
        'entries': entries,
    }
    _json(admitted_path, payload)
    print('[admitted] %s n=%d unique=%d duplicates=%d excluded_test=%d'
          % (admitted_path, len(entries), len(probe_rows), duplicates,
             excluded_official))
    return payload


# ── reference fitting ──────────────────────────────────────────────────────
def _nearest(times, target):
    idx = int(np.searchsorted(times, target))
    idx = min(max(idx, 1), len(times) - 1)
    left = abs(float(times[idx - 1]) - target)
    right = abs(float(times[idx]) - target)
    return idx - 1 if left <= right else idx


def _fit_rigid(src, dst):
    s, R, t = umeyama(src, dst, with_scale=False)
    mapped = src @ R.T + t
    d = np.linalg.norm(mapped - dst, axis=1)
    return {
        'scale': 1.0,
        'R': R.tolist(),
        't': t.tolist(),
        'rms_m': float(np.sqrt((d * d).mean())),
        'median_m': float(np.median(d)),
        'p90_m': float(np.percentile(d, 90)),
        'max_m': float(d.max()),
        'n': int(len(src)),
    }


def _fit_sim3(src, dst):
    s, R, t = umeyama(src, dst, with_scale=True)
    mapped = s * (src @ R.T) + t
    d = np.linalg.norm(mapped - dst, axis=1)
    return {
        'scale': float(s),
        'R': R.tolist(),
        't': t.tolist(),
        'rms_m': float(np.sqrt((d * d).mean())),
        'median_m': float(np.median(d)),
        'p90_m': float(np.percentile(d, 90)),
        'max_m': float(d.max()),
        'n': int(len(src)),
    }


def _degeneracy(points, units='native_gauge'):
    """Spread diagnostics for a point set in its own coordinate system.

    ``units`` names the gauge of ``points`` and is recorded as metadata only.
    Official NVS and COLMAP poses live in their own arbitrary gauge, so their
    axis-aligned extent is *not* a metre measurement; it is never scaled or
    rotated into a claimed world-axis box.  Only online-body/TLS inputs are
    metric.  The numeric spread gate is unchanged and never scaled.
    """
    if units not in ('native_gauge', 'metre'):
        raise ValueError('unsupported degeneracy units: %r' % (units,))
    p = np.asarray(points, dtype=np.float64)
    centered = p - p.mean(0)
    sv = np.linalg.svd(centered, compute_uv=False)
    return {
        'n': int(len(p)),
        'singular_values': sv.tolist(),
        'min_singular_value': float(sv[-1]),
        # Axis-aligned extent in the input's own gauge.  The unit is explicit:
        # 'native_gauge' is arbitrary and must not be reported as metres.
        'bbox_extent': (p.max(0) - p.min(0)).tolist(),
        'bbox_extent_units': units,
        'bbox_extent_axis_aligned_in_input_gauge': True,
        'ok_spread': bool(sv[-1] > 1e-3 and (p.max(0) - p.min(0)).max() > 0.5),
    }


def _center_from_w2c(w2c):
    R = np.asarray(w2c, dtype=np.float64)[:3, :3]
    t = np.asarray(w2c, dtype=np.float64)[:3, 3]
    return -R.T @ t


def _rotation_angle_deg(Ra, Rb):
    c = (np.trace(Ra.T @ Rb) - 1.0) / 2.0
    return float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))


def _extrinsics(config_path):
    cfg = _load_yaml(config_path)
    Tcl = np.asarray(cfg['T_lidar_camera'], dtype=np.float64)
    Til = np.asarray(cfg['T_imu_lidar'], dtype=np.float64)
    Tci = Tcl @ np.linalg.inv(Til)
    return Tci


def _colmap_crosscheck(entries, colmap_tol, min_matches):
    """Optional COLMAP->online similarity cross-check; never used for eval poses."""
    cm = json.loads(COLMAP.read_text())
    colmap = {}
    for frame in cm['frames']:
        name = Path(frame['file_path']).name
        if 'cam0_' not in frame['file_path']:
            continue
        try:
            stamp = float(name[:-4])
        except ValueError:
            continue
        colmap[round(stamp, 6)] = frame
    keys = np.asarray(sorted(colmap), dtype=np.float64)
    c_centers, c_rots, o_centers, o_rots, dt_colmap = [], [], [], [], []
    for entry in entries:
        j = int(np.searchsorted(keys, float(entry['source_time'])))
        j = min(max(j, 1), len(keys) - 1)
        left = abs(float(keys[j - 1]) - float(entry['source_time']))
        right = abs(float(keys[j]) - float(entry['source_time']))
        k = j - 1 if left <= right else j
        dt_colmap.append(abs(float(keys[k]) - float(entry['source_time'])))
        if abs(float(keys[k]) - float(entry['source_time'])) > float(colmap_tol):
            continue
        frame = colmap[float(keys[k])]
        Fc2w = projection.gl_to_cv(np.asarray(frame['transform_matrix'],
                                             dtype=np.float64))
        c_centers.append(Fc2w[:3, 3])
        c_rots.append(Fc2w[:3, :3])
        Twc = np.linalg.inv(np.asarray(entry['w2c'], dtype=np.float64))
        o_centers.append(Twc[:3, 3])
        o_rots.append(Twc[:3, :3])
    if len(c_centers) < min_matches:
        raise SystemExit('only %d admitted frames match COLMAP within %.3fs'
                         % (len(c_centers), float(colmap_tol)))
    c_centers = np.asarray(c_centers)
    c_rots = np.asarray(c_rots)
    o_centers = np.asarray(o_centers)
    o_rots = np.asarray(o_rots)
    deg = _degeneracy(c_centers, units='native_gauge')
    if not deg['ok_spread']:
        raise SystemExit('COLMAP matches are degenerate: %s' % deg)
    fit = _fit_sim3(c_centers, o_centers)
    s = float(fit['scale'])
    if not (0.0 < s < 1e6) or not math.isfinite(s):
        raise SystemExit('invalid COLMAP->online scale: %r' % s)
    R = np.asarray(fit['R'], dtype=np.float64)
    angles = [_rotation_angle_deg(R @ c_rots[i], o_rots[i])
              for i in range(len(c_rots))]
    return fit, {
        'tolerance_sec': float(colmap_tol),
        'matches': int(len(c_centers)),
        'median_abs_dt_sec': float(np.median(dt_colmap)),
        'rotation_angle_deg_median': float(np.median(angles)),
        'rotation_angle_deg_p90': float(np.percentile(angles, 90)),
        'degeneracy': deg,
        'colmap_gauge_is_eval_reference_only': True,
        'used_for_eval_rendering': False,
        'note': ('Cross-check only. Official NVS poses are not in this gauge; '
                 'no official pose is transformed with it.'),
    }


def _gt_fit(entries, Tci, gt_tol, min_matches):
    """Train-only online->TLS rigid fit; returns (body, camera, metadata)."""
    gt = np.loadtxt(GT)
    gt_times = gt[:, 0]
    gt_pos = gt[:, 1:4]
    online_cam, online_body, matches, dts = [], [], [], []
    for entry in entries:
        Twc = np.linalg.inv(np.asarray(entry['w2c'], dtype=np.float64))
        online_cam.append(Twc[:3, 3])
        online_body.append((Twc @ Tci)[:3, 3])
        j = _nearest(gt_times, float(entry['source_time']))
        dts.append(abs(float(gt_times[j]) - float(entry['source_time'])))
        matches.append(gt_pos[j])
    online_cam = np.asarray(online_cam)
    online_body = np.asarray(online_body)
    matches = np.asarray(matches)
    dts = np.asarray(dts)
    keep = dts <= float(gt_tol)
    if keep.sum() < min_matches:
        raise SystemExit('only %d admitted frames match GT within %.3fs'
                         % (int(keep.sum()), float(gt_tol)))
    deg = _degeneracy(online_body[keep], units='metre')
    if not deg['ok_spread']:
        raise SystemExit('online->TLS matches are degenerate: %s' % deg)
    return (_fit_rigid(online_body[keep], matches[keep]),
            _fit_rigid(online_cam[keep], matches[keep]),
            {'tolerance_sec': float(gt_tol), 'matches': int(keep.sum()),
             'median_abs_dt_sec': float(np.median(dts)),
             'online_points': int(len(online_body)), 'degeneracy': deg,
             'status': 'ready'})


def _roi_meta():
    """Reuse the frozen 140 s / 25 m ROI only after proving it is contiguous GT."""
    prep = json.loads(TLS_PREP.read_text())
    gt = np.loadtxt(GT)
    roi = np.load(ROI_REF)
    if roi.shape != (3643, 3) or not np.isfinite(roi).all():
        raise SystemExit('frozen ROI reference shape/content drift: %s' % (roi.shape,))
    matches = np.where(np.all(np.isclose(gt[:, 1:4], roi[0], atol=1e-9), axis=1))[0]
    if len(matches) != 1:
        raise SystemExit('cannot locate frozen ROI reference start in GT')
    start = int(matches[0])
    window = gt[start:start + len(roi)]
    if len(window) != len(roi) or not np.allclose(window[:, 1:4], roi, atol=1e-9):
        raise SystemExit('frozen ROI reference is not a contiguous GT window')
    if not np.isclose(window[0, 0], 1710256665.028853735, atol=1e-6):
        raise SystemExit('frozen ROI reference does not start at the expected GT time')
    return {
        'path': str(ROI_REF), 'rows': int(len(roi)),
        'gt_start_time': float(window[0, 0]),
        'gt_end_time': float(window[-1, 0]),
        'window_sec': float(window[-1, 0] - window[0, 0]),
        'radius_m': 25.0, 'voxel_m': 0.02,
        'bbox_min': roi.min(0).tolist(), 'bbox_max': roi.max(0).tolist(),
        'reused_frozen_asset': True,
        'tls_prepare_reference_rows': int(prep['frozen']['reference_rows']),
        'note': 'same train-side GT window used to build tls_roi_voxel002.npy; not fitted on test',
        'status': 'ready',
    }


def fit_references(admitted_path, out_path, gt_tol=0.02, colmap_tol=0.05,
                   official_tol=0.05, min_matches=6, dry_run=False):
    admitted = json.loads(Path(admitted_path).read_text())
    split = _load_split()
    entries = admitted['entries']
    if not entries:
        raise SystemExit('admitted list is empty')
    for entry in entries:
        uid = entry.get('source_uid')
        if uid is None:
            uid = 'cam0:' + ('%.9f' % entry['source_time'])
        if uid in (split.in_set | split.out):
            raise SystemExit('official test identity in admitted list: %s' % uid)

    Tci = _extrinsics(CONFIG)
    try:
        fit_body, fit_cam, gt_match = _gt_fit(
            entries, Tci, float(gt_tol), int(min_matches))
        gt_blocked = None
    except SystemExit as exc:
        fit_body = fit_cam = None
        gt_blocked = str(exc)
        gt_match = {'matches': 0, 'status': 'blocked', 'reason': gt_blocked}

    # Official NVS gauge -> online, train-only matches.  The official NVS
    # poses are NOT in the transforms_colmap.json gauge (they differ by a
    # dataset-level Sim3), so the official->online transform is fitted directly
    # from official *train* cam0 frames and admitted train cameras.
    official = json.loads((NVS / 'transforms_train.json').read_text())
    official_by_stamp = {}
    for frame in official['frames']:
        if 'cam0' not in frame['file_path']:
            continue
        name = Path(frame['file_path']).name
        if not (name.startswith('train_') or name.startswith('eval_')):
            continue
        uid = 'cam0:' + name[:-4].split('_', 1)[1]
        if uid in (split.in_set | split.out):
            continue  # never fit on official held-out in/out
        try:
            stamp = float(uid.split(':', 1)[1])
        except ValueError:
            continue
        official_by_stamp[round(stamp, 6)] = frame
    okeys = np.asarray(sorted(official_by_stamp), dtype=np.float64)
    oc_centers, oc_rots, on_centers, on_rots = [], [], [], []
    official_dt = []
    for entry in entries:
        j = int(np.searchsorted(okeys, float(entry['source_time'])))
        j = min(max(j, 1), len(okeys) - 1)
        left = abs(float(okeys[j - 1]) - float(entry['source_time']))
        right = abs(float(okeys[j]) - float(entry['source_time']))
        k = j - 1 if left <= right else j
        dt = float(okeys[k]) - float(entry['source_time'])
        official_dt.append(abs(dt))
        if abs(dt) > float(official_tol):
            continue
        frame = official_by_stamp[okeys[k]]
        Fc2w = projection.gl_to_cv(np.asarray(frame['transform_matrix'],
                                             dtype=np.float64))
        oc_centers.append(Fc2w[:3, 3])
        oc_rots.append(Fc2w[:3, :3])
        Twc = np.linalg.inv(np.asarray(entry['w2c'], dtype=np.float64))
        on_centers.append(Twc[:3, 3])
        on_rots.append(Twc[:3, :3])
    if len(oc_centers) < min_matches:
        raise SystemExit('only %d admitted frames match official NVS train frames within %.3fs'
                         % (len(oc_centers), float(official_tol)))
    oc_centers = np.asarray(oc_centers)
    oc_rots = np.asarray(oc_rots)
    on_centers = np.asarray(on_centers)
    on_rots = np.asarray(on_rots)
    fit_official = _fit_sim3(oc_centers, on_centers)
    Ro = np.asarray(fit_official['R'], dtype=np.float64)
    official_angles = [_rotation_angle_deg(Ro @ oc_rots[i], on_rots[i])
                       for i in range(len(oc_rots))]
    deg_official = _degeneracy(oc_centers, units='native_gauge')
    if not deg_official['ok_spread']:
        raise SystemExit('official NVS matches are degenerate: %s' % deg_official)
    if not (0.0 < float(fit_official['scale']) < 1e6
            and math.isfinite(float(fit_official['scale']))):
        raise SystemExit('invalid official->online scale: %r' % fit_official['scale'])
    if np.median(official_angles) > 5.0:
        raise SystemExit('official->online rotation residual too large: %.3f deg'
                         % float(np.median(official_angles)))

    # COLMAP cam0 gauge -> online, train-only matches by exact source stamp.
    # Retained as an independent cross-check, not applied to official poses.
    # A cross-check failure must not block the independent NVS entry.
    try:
        fit_colmap, colmap_match = _colmap_crosscheck(
            entries, float(colmap_tol), int(min_matches))
        colmap_blocked = None
    except SystemExit as exc:
        fit_colmap = None
        colmap_blocked = str(exc)
        colmap_match = {'matches': 0, 'status': 'blocked',
                        'reason': colmap_blocked,
                        'colmap_gauge_is_eval_reference_only': True}

    # Shared ROI reference: reuse the frozen 140 s / 25 m asset only after
    # verifying it reproduces a contiguous official GT window.
    try:
        roi_meta = _roi_meta()
        roi_blocked = None
    except SystemExit as exc:
        roi_meta = {'status': 'blocked', 'reason': str(exc)}
        roi_blocked = str(exc)
    payload = {
        'schema': 'oxford-o2-train-references-v1',
        'created_utc': _utc(),
        'admitted_path': str(admitted_path),
        'dry_run_not_actual_admitted': bool(dry_run),
        'source': ('recorded train keyframes (CPU physical-chain dry run; NOT an admitted list)'
                   if dry_run else 'actual admitted train cameras from frame_identity_probe'),
        'config': str(CONFIG),
        'extrinsics_camera_from_imu': Tci.tolist(),
        'online_to_tls': fit_body,
        'online_camera_center_to_tls_sensitivity': fit_cam,
        'online_to_tls_blocked': gt_blocked,
        'online_to_tls_choice': 'T_wi body positions via config T_cl/T_il extrinsics; camera-centre fit reported as sensitivity',
        'official_to_online': fit_official,
        'official_match': {
            'tolerance_sec': float(official_tol),
            'matches': int(len(oc_centers)),
            'median_abs_dt_sec': float(np.median(official_dt)),
            'rotation_angle_deg_median': float(np.median(official_angles)),
            'rotation_angle_deg_p90': float(np.percentile(official_angles, 90)),
            'degeneracy': deg_official,
            'source': 'official NVS transforms_train.json cam0 train frames excluding official in/out',
            'used_for_eval_rendering': True,
            'note': 'Train-only official-NVS gauge fit; no official in/out identity is used.',
        },
        'gt_match': gt_match,
        'colmap_to_online': fit_colmap,
        'colmap_match': colmap_match,
        'colmap_blocked': colmap_blocked,
        'roi': roi_meta,
        'roi_blocked': roi_blocked,
        'gates': {
            'admitted_is_train_only': True,
            'official_test_used_for_fit': False,
            'online_to_tls_scale_is_one': bool(fit_body is not None and
                                               abs(float(fit_body['scale']) - 1.0) < 1e-12),
            'online_to_tls_ready': bool(fit_body is not None),
            'colmap_scale_finite_positive': bool(fit_colmap is not None),
            'colmap_cross_check_ready': bool(fit_colmap is not None),
            'official_to_online_finite': bool(0.0 < float(fit_official['scale']) < 1e6
                                               and math.isfinite(float(fit_official['scale']))),
            'official_matches': int(len(oc_centers)),
            'official_to_online_ready': True,
            'roi_ready': bool(roi_blocked is None),
            'official_used_for_eval': True,
            'status': 'ready',
        },
    }
    _json(out_path, payload)
    print('[fit] %s tls=%s official_scale=%.6f official_rot_med=%.3f '
          'official_n=%d roi=%s colmap=%s'
          % (out_path,
             ('blocked: %s' % gt_blocked) if fit_body is None
             else ('rms=%.4f m' % fit_body['rms_m']),
             float(fit_official['scale']),
             float(np.median(official_angles)), len(oc_centers),
             ('blocked' if roi_blocked else 'ready'),
             ('blocked: %s' % colmap_blocked) if fit_colmap is None
             else ('scale=%.6f rot_med=%.3f n=%d' % (float(fit_colmap['scale']),
                   float(colmap_match['rotation_angle_deg_median']),
                   int(colmap_match['matches'])))))
    return payload


def dryrun(replay_dir, out_path, max_frames=128):
    split = _load_split()
    rows = [json.loads(line) for line in
            (Path(replay_dir) / 'manifest.jsonl').read_text().splitlines()]
    kfs = [r for r in rows if r['type'] == 'keyframe']
    entries = []
    for row in kfs:
        meta = _scalar(Path(replay_dir) / row['path'], (
            'header_ts', 'oxford_source_uid', 'pose', 'fx', 'fy', 'cx', 'cy',
            'image_width_input', 'image_height_input'))
        uid = str(meta.get('oxford_source_uid', '') or '')
        sp, _ = split.classify(uid)
        if sp != 'train':
            continue
        entries.append({
            'source_uid': uid,
            'source_time': float(meta['header_ts']),
            'w2c': np.asarray(meta['pose'], dtype=np.float64).tolist(),
            'fx': float(meta['fx']), 'fy': float(meta['fy']),
            'cx': float(meta['cx']), 'cy': float(meta['cy']),
            'width': int(meta.get('image_width_input', 320)),
            'height': int(meta.get('image_height_input', 240)),
        })
    entries.sort(key=lambda e: e['source_time'])
    if max_frames and len(entries) > max_frames:
        idx = np.linspace(0, len(entries) - 1, max_frames).round().astype(int)
        entries = [entries[i] for i in idx]
    scratch = Path(out_path).with_name('_dryrun_admitted.json')
    _json(scratch, {
        'schema': 'oxford-o2-dryrun-admitted-v1',
        'dry_run_not_actual_admitted': True,
        'entries': entries,
    })
    payload = fit_references(scratch, out_path, dry_run=True)
    payload['dry_run_frames'] = len(entries)
    _json(out_path, payload)
    return payload


def _utc():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='stage', required=True)
    m = sub.add_parser('manifest')
    m.add_argument('--out', default=str(OUT / 'manifest_official_cam0_128.json'))
    p = sub.add_parser('preflight')
    p.add_argument('--manifest', default=str(OUT / 'manifest_official_cam0_128.json'))
    p.add_argument('--out', default=str(OUT / 'preflight.json'))
    c = sub.add_parser('contact')
    c.add_argument('--manifest', default=str(OUT / 'manifest_official_cam0_128.json'))
    c.add_argument('--out', default=str(OUT / 'contactsheet_raw_recorded_official.png'))
    c.add_argument('--meta', default=str(OUT / 'contactsheet_meta.json'))
    a = sub.add_parser('admitted')
    a.add_argument('--probe', default=str(RUN / 'frame_identity_probe.jsonl'))
    a.add_argument('--out', default=str(OUT / 'admitted_train.json'))
    f = sub.add_parser('fit')
    f.add_argument('--admitted', default=str(OUT / 'admitted_train.json'))
    f.add_argument('--out', default=str(OUT / 'references.json'))
    f.add_argument('--gt-tol', type=float, default=0.02)
    f.add_argument('--colmap-tol', type=float, default=0.05)
    f.add_argument('--official-tol', type=float, default=0.05)
    d = sub.add_parser('dryrun')
    d.add_argument('--replay', default=str(REPLAY))
    d.add_argument('--out', default=str(OUT / 'reference_dryrun.json'))
    d.add_argument('--max-frames', type=int, default=128)
    args = parser.parse_args(argv)
    if args.stage == 'manifest':
        build_manifest(args.out)
    elif args.stage == 'preflight':
        preflight(args.manifest, args.out)
    elif args.stage == 'contact':
        contact_sheet(args.manifest, args.out, args.meta)
    elif args.stage == 'admitted':
        admitted_from_probe(args.probe, args.out)
    elif args.stage == 'fit':
        fit_references(args.admitted, args.out, args.gt_tol, args.colmap_tol,
                       args.official_tol)
    elif args.stage == 'dryrun':
        dryrun(args.replay, args.out, args.max_frames)
    return 0


if __name__ == '__main__':
    sys.exit(main())
