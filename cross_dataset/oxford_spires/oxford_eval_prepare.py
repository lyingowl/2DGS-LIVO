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


def _load_split(split_path=None):
    # Import from the experiment copy so the split semantics are the same code.
    target = SPLIT if split_path is None else Path(split_path)
    sys.path.insert(0, str(OX / 'integration' / 'source' / 'repo'))
    try:
        from utils.oxford_source import Cam0SplitIndex
        return Cam0SplitIndex.load(str(target))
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
        'roi_kind': '140s_frozen',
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


def _roi_meta_360s(roi_ref_path, roi_meta_path=None, gt_path=None):
    """Validate an explicit 360 s full-window prediction-independent GT ROI."""
    roi_path = Path(roi_ref_path)
    if roi_path.resolve() == ROI_REF.resolve():
        raise SystemExit('refusing 140s frozen reference_trajectory_140s.npy for 360s_full_window ROI')
    if not roi_path.is_file():
        raise SystemExit('360s ROI reference missing: %s' % roi_path)
    gt = np.loadtxt(GT if gt_path is None else gt_path)
    roi = np.load(roi_path)
    if roi.ndim != 2 or roi.shape[1] != 3 or len(roi) < 100 or not np.isfinite(roi).all():
        raise SystemExit('invalid 360s ROI reference shape/content: %s' % (roi.shape,))
    matches = np.where(np.all(np.isclose(gt[:, 1:4], roi[0], atol=1e-9), axis=1))[0]
    if len(matches) != 1:
        raise SystemExit('cannot locate 360s ROI reference start in GT')
    start = int(matches[0])
    window = gt[start:start + len(roi)]
    if len(window) != len(roi) or not np.allclose(window[:, 1:4], roi, atol=1e-9):
        raise SystemExit('360s ROI reference is not a contiguous GT window')
    span = float(window[-1, 0] - window[0, 0])
    if span < 350.0:
        raise SystemExit('360s ROI window too short (%.3fs < 350s); refusing 140s-like trajectory' % span)
    prep_rows = None
    if roi_meta_path is not None:
        meta_p = Path(roi_meta_path)
        if not meta_p.is_file():
            raise SystemExit('360s TLS prepare metadata missing: %s' % meta_p)
        prep = json.loads(meta_p.read_text())
        if prep.get('roi_kind') != '360s_full_window':
            raise SystemExit('unexpected roi_kind in %s: %r' % (meta_p, prep.get('roi_kind')))
        prep_rows = int(prep['frozen']['reference_rows'])
        if prep_rows != len(roi):
            raise SystemExit('360s ROI row count %d != metadata %d' % (len(roi), prep_rows))
    return {
        'roi_kind': '360s_full_window',
        'path': str(roi_path),
        'rows': int(len(roi)),
        'gt_start_time': float(window[0, 0]),
        'gt_end_time': float(window[-1, 0]),
        'window_sec': span,
        'radius_m': 25.0,
        'voxel_m': 0.02,
        'bbox_min': roi.min(0).tolist(),
        'bbox_max': roi.max(0).tolist(),
        'reused_frozen_asset': False,
        'tls_prepare_reference_rows': prep_rows,
        'note': 'prediction-independent 360s FIX-window GT trajectory; distinct from 140s_frozen',
        'status': 'ready',
    }


def _load_b1_replay_index(replay_root, split):
    """Load FIX replay keyframe manifest without silent overwrite or test/global8 mixing."""
    manifest_path = replay_root / 'manifest.jsonl'
    if not manifest_path.is_file():
        raise SystemExit('FIX replay manifest missing: %s' % manifest_path)
    replay_by_uid = {}
    replay_kfs = 0
    for line in manifest_path.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get('schema') != 'oxford-a6-replay-v1':
            raise SystemExit('unexpected replay schema %r (refusing non-FIX replay mix)' % row.get('schema'))
        if row.get('type') != 'keyframe':
            continue
        replay_kfs += 1
        uid = str(row.get('source_uid') or '')
        if not uid:
            raise SystemExit('replay keyframe row missing source_uid (non-FIX replay?): %s' % row)
        if row.get('split') not in (None, 'train'):
            raise SystemExit('non-train split %r in replay keyframe manifest: %s' % (row.get('split'), uid))
        sp_label, sp_reason = split.classify(uid)
        if sp_label != 'train':
            raise SystemExit('non-train keyframe %r (%s: %s) in replay manifest' % (uid, sp_label, sp_reason))
        if uid in replay_by_uid:
            raise SystemExit('duplicate source_uid %r in replay manifest: %s' % (uid, manifest_path))
        replay_by_uid[uid] = row
    if not replay_by_uid:
        raise SystemExit('no keyframes in replay manifest: %s' % manifest_path)
    return replay_by_uid, replay_kfs


def _load_r4_ledger(r4_events_path, allow_unclosed_audit=False):
    """Load R4 events and explicitly verify ledger close/integrity state.

    Never promotes an unclosed sqlite3-only ledger or a missing-run_end JSONL
    to closed completion.
    """
    import sqlite3

    r4_path = Path(r4_events_path)
    if r4_path.is_dir():
        jsonl_path = r4_path / 'events.jsonl'
        db_path = r4_path / 'events.sqlite3'
    elif r4_path.name == 'events.sqlite3':
        jsonl_path = r4_path.with_name('events.jsonl')
        db_path = r4_path
    else:
        jsonl_path = r4_path
        db_path = r4_path.with_name('events.sqlite3')

    rows = []
    ledger_source = 'events_jsonl'
    integrity_path = jsonl_path.with_name('integrity_service.json')
    integrity_errors = []
    integrity_present = integrity_path.is_file()

    if r4_path.name == 'events.sqlite3' or not jsonl_path.is_file():
        if not allow_unclosed_audit or not db_path.is_file():
            raise SystemExit('R4 events.jsonl missing or unclosed sqlite-only ledger: %s' % r4_path)
        ledger_source = 'sqlite3_unclosed'
        conn = sqlite3.connect('file:%s?mode=ro' % db_path, uri=True, timeout=0.5)
        try:
            for (payload_text,) in conn.execute('SELECT payload FROM events ORDER BY event_id'):
                rows.append(json.loads(payload_text))
        finally:
            conn.close()
        return {
            'r4_path': str(r4_path),
            'ledger_source': ledger_source,
            'ledger_closed': False,
            'has_run_end': False,
            'event_ids_contiguous': False,
            'schema_clock_valid': False,
            'integrity_present': integrity_present,
            'integrity_errors': ['unclosed_sqlite_only'],
            'rows': rows,
        }

    for line in jsonl_path.read_text().splitlines():
        if line.strip():
            rows.append(json.loads(line))

    event_ids = [ev.get('event_id') for ev in rows]
    event_ids_contiguous = bool(rows) and (event_ids == list(range(1, len(rows) + 1)))
    schema_clock_valid = bool(rows) and all(
        ev.get('schema') == 'tmr-r4-flow-v1' and ev.get('clock') == 'host_monotonic_ns'
        for ev in rows
    )
    has_run_end = any(ev.get('stage') == 'run_end' for ev in rows)
    if integrity_present:
        try:
            integ = json.loads(integrity_path.read_text()).get('integrity', {})
            integrity_errors = list(integ.get('errors') or [])
            if integ.get('status') == 'invalid' and not integrity_errors:
                integrity_errors = ['integrity_status_invalid']
        except Exception as exc:
            integrity_errors = ['integrity_read_error:%s' % type(exc).__name__]
    elif db_path.is_file():
        integrity_errors = ['missing_integrity_service_json_with_sqlite']

    ledger_closed = bool(
        rows
        and event_ids_contiguous
        and schema_clock_valid
        and has_run_end
        and not integrity_errors
    )
    return {
        'r4_path': str(jsonl_path),
        'ledger_source': ledger_source,
        'ledger_closed': ledger_closed,
        'has_run_end': has_run_end,
        'event_ids_contiguous': event_ids_contiguous,
        'schema_clock_valid': schema_clock_valid,
        'integrity_present': integrity_present,
        'integrity_errors': integrity_errors,
        'rows': rows,
    }


def _parse_checkpoint_cutoff(checkpoint_path):
    """Resolve terminal checkpoint path and optional iteration cutoff without torch."""
    import re
    cp = Path(checkpoint_path)
    if cp.is_dir():
        pths = sorted(cp.glob('*.pth'))
        if len(pths) != 1:
            raise SystemExit('expected 1 terminal checkpoint in %s, got %d' % (cp, len(pths)))
        cp = pths[0]
    if not cp.is_file():
        raise SystemExit('missing checkpoint: %s' % cp)
    m = re.search(r'(?:terminal_|chkpnt)(\d+)\.pth$', cp.name)
    ckpt_iter = int(m.group(1)) if m else None
    return {'path': str(cp), 'bytes': cp.stat().st_size, 'iteration': ckpt_iter}


def _verify_verification_event(ev, ver):
    """Check R4 optimizer_step_verified receipt consistency (light or full)."""
    if not ver or ver.get('stage') != 'optimizer_step_verified':
        return False, 'missing_verification_event'
    if ev.get('completion_evidence') != 'cuda_event_synchronize':
        return False, 'missing_cuda_event_synchronize'
    if ver.get('completion_evidence') != 'cuda_event_synchronize':
        return False, 'verification_missing_cuda_event_synchronize'
    if ver.get('event_id') >= ev.get('event_id') or ver.get('monotonic_ns') > ev.get('monotonic_ns'):
        return False, 'verification_order_violation'
    if ver.get('step_token') != ev.get('step_token'):
        return False, 'verification_step_token_mismatch'
    if ver.get('iteration') != ev.get('iteration'):
        return False, 'verification_iteration_mismatch'
    if ver.get('participant_occurrence_ids') != ev.get('participant_occurrence_ids'):
        return False, 'verification_participants_mismatch'
    if ver.get('selection_event_ids') != ev.get('selection_event_ids'):
        return False, 'verification_selections_mismatch'
    if ev.get('audit_mode') not in (None, 'light'):
        return False, 'unknown_audit_mode'
    if ev.get('audit_mode') == 'light':
        if (ver.get('audit_mode') != 'light'
                or ver.get('parameter_change_verified') is not False
                or ev.get('parameter_change_verified') is not False
                or ver.get('changed') is not None
                or 'before_digest' in ver
                or 'after_digest' in ver):
            return False, 'light_audit_claim_mismatch'
        return True, None
    if (ver.get('changed') is not True
            or not ver.get('before_digest')
            or not ver.get('after_digest')
            or ver.get('before_digest') == ver.get('after_digest')):
        return False, 'full_audit_digest_or_changed_invalid'
    return True, None


def b1_gradient_roster(
    r4_events_path,
    replay_dir,
    out_path,
    split_path=None,
    r3_terminal_path=None,
    r3_events_path=None,
    checkpoint_path=None,
    allow_unclosed_audit=False,
):
    """Build B1 actual gradient-completed train camera roster from R4 events + FIX replay.

    Strictly verifies R4 ledger close state, optimizer_step_verified receipts,
    accept_train + selected causal ordering, unique occurrence-to-UID identity,
    and replay_recv_ts/source_time/image_md5 against the FIX replay manifest/NPZ.
    Refuses global8 replay mixing, held-out/unknown UIDs, and unclosed/selection-only ledgers.
    """
    from collections import Counter

    replay_root = Path(replay_dir)
    if replay_root.resolve() == REPLAY.resolve():
        raise SystemExit('refusing global8 replay directory for B1 FIX gradient roster: %s' % replay_root)
    split = _load_split(split_path)
    replay_by_uid, replay_kfs = _load_b1_replay_index(replay_root, split)
    ledger = _load_r4_ledger(r4_events_path, allow_unclosed_audit=allow_unclosed_audit)
    rows = ledger['rows']

    # Optional cross-checks with R3 terminal manifest, R3 events, and terminal checkpoint.
    reconcile = {
        'ledger_source': ledger['ledger_source'],
        'ledger_closed': ledger['ledger_closed'],
        'has_run_end': ledger['has_run_end'],
        'event_ids_contiguous': ledger['event_ids_contiguous'],
        'schema_clock_valid': ledger['schema_clock_valid'],
        'integrity_present': ledger['integrity_present'],
        'integrity_errors': ledger['integrity_errors'],
    }
    r3_max_iter = None
    r3_max_seq = None
    if r3_terminal_path:
        rp = Path(r3_terminal_path)
        if not rp.is_file():
            raise SystemExit('missing r3 terminal manifest: %s' % rp)
        tm = json.loads(rp.read_text())
        if tm.get('iteration') is not None:
            r3_max_iter = int(tm['iteration'])
        if tm.get('rgb_update_seq') is not None:
            r3_max_seq = int(tm['rgb_update_seq'])
        reconcile['r3_terminal'] = {
            'path': str(rp),
            'iteration': tm.get('iteration'),
            'rgb_update_seq': tm.get('rgb_update_seq'),
            'consumed_progress_max': tm.get('consumed_progress_max'),
            'admitted_progress_max': tm.get('admitted_progress_max'),
            'stop_gate_valid': tm.get('stop_gate_valid'),
        }
    if r3_events_path:
        ep = Path(r3_events_path)
        if ep.is_file():
            r3_opt = 0
            for ln in ep.read_text().splitlines():
                if not ln.strip():
                    continue
                if json.loads(ln).get('event') == 'optimizer_completed':
                    r3_opt += 1
            reconcile['r3_events_optimizer_completed'] = r3_opt
    ckpt_iter = None
    if checkpoint_path:
        ckpt_info = _parse_checkpoint_cutoff(checkpoint_path)
        ckpt_iter = ckpt_info['iteration']
        reconcile['checkpoint'] = ckpt_info

    event_index = {}
    rgb_replayed = {}
    source_uid_to_occ = {}
    conflicted_occs = set()
    accept_train = {}
    rejected_or_terminal_occs = set()
    selected_events = 0
    accept_test_events = 0
    opt_events = []
    non_effective_opt = 0
    skip_reasons = Counter()
    conflicts = 0
    chain_errors = 0
    order_errors = 0

    for ev in rows:
        eid = ev.get('event_id')
        if type(eid) is int and eid not in event_index:
            event_index[eid] = ev
        st = ev.get('stage')
        occ_id = ev.get('occurrence_id')
        if st == 'rgb_replayed':
            if not occ_id or not isinstance(occ_id, str):
                conflicts += 1
                continue
            if occ_id in rgb_replayed:
                conflicts += 1
                conflicted_occs.add(occ_id)
                continue
            suid = ev.get('source_uid')
            stime = ev.get('source_time')
            rrecv = ev.get('replay_recv_ts')
            valid_rep = (
                ev.get('domain') == 'replay'
                and ev.get('topic') == 'rgb'
                and isinstance(suid, str)
                and bool(suid)
                and stime is not None and math.isfinite(float(stime))
                and rrecv is not None and math.isfinite(float(rrecv))
            )
            if not valid_rep:
                conflicts += 1
                conflicted_occs.add(occ_id)
            else:
                prev_occ = source_uid_to_occ.get(suid)
                if prev_occ is not None and prev_occ != occ_id:
                    conflicts += 1
                    conflicted_occs.add(prev_occ)
                    conflicted_occs.add(occ_id)
                else:
                    source_uid_to_occ[suid] = occ_id
            rgb_replayed[occ_id] = {
                'event_id': eid,
                'monotonic_ns': ev.get('monotonic_ns'),
                'domain': ev.get('domain'),
                'topic': ev.get('topic'),
                'source_uid': suid,
                'source_time': stime,
                'replay_recv_ts': rrecv,
            }
        elif st == 'accept_train':
            if not occ_id or not isinstance(occ_id, str):
                conflicts += 1
                continue
            if occ_id in accept_train:
                conflicts += 1
                conflicted_occs.add(occ_id)
                continue
            accept_train[occ_id] = ev
        elif st == 'accept_test':
            accept_test_events += 1
        elif st in ('policy_reject', 'drop_full', 'flush') and isinstance(occ_id, str) and occ_id:
            rejected_or_terminal_occs.add(occ_id)
        elif st == 'selected':
            selected_events += 1
        elif st == 'skip':
            skip_reasons[str(ev.get('reason') or 'unknown')] += 1
        elif st == 'optimizer_completed':
            if ev.get('finite_loss') is True and ev.get('effective_gradient') is True:
                opt_events.append(ev)
            else:
                non_effective_opt += 1

    if accept_test_events > 0:
        raise SystemExit('R4 ledger contains %d accept_test events (leak detected)' % accept_test_events)

    missing_or_empty = 0
    unresolved_occ = 0
    missing_verif = 0
    missing_accept = 0
    missing_sel = 0
    replay_mismatches = 0
    post_ckpt_events = 0
    resolved_slots = 0
    total_slots = 0
    by_uid = {}
    scalar_cache = {}
    seen_step_tokens = set()
    seen_update_seqs = set()
    prev_update_seq = 0
    prev_opt_mono_ns = -1

    for ev in opt_events:
        raw_parts = ev.get('participant_occurrence_ids')
        raw_sels = ev.get('selection_event_ids')
        it = ev.get('iteration')
        seq = ev.get('rgb_update_seq')
        tok = ev.get('step_token')
        mono_ns = ev.get('monotonic_ns')

        # Validate per-step receipt & sequence invariants.
        step_ok = True
        if type(it) is not int or it < 0:
            chain_errors += 1
            step_ok = False
        if type(seq) is not int or seq <= 0 or seq in seen_update_seqs or seq <= prev_update_seq:
            conflicts += 1
            order_errors += 1
            chain_errors += 1
            step_ok = False
        else:
            seen_update_seqs.add(seq)
            prev_update_seq = seq
        if not tok or not isinstance(tok, str) or tok in seen_step_tokens:
            conflicts += 1
            chain_errors += 1
            step_ok = False
        else:
            seen_step_tokens.add(tok)
        if type(mono_ns) is not int or mono_ns < prev_opt_mono_ns:
            order_errors += 1
            chain_errors += 1
            step_ok = False
        else:
            prev_opt_mono_ns = mono_ns
        if ((ckpt_iter is not None and type(it) is int and it > ckpt_iter)
                or (r3_max_iter is not None and type(it) is int and it > r3_max_iter)
                or (r3_max_seq is not None and type(seq) is int and seq > r3_max_seq)):
            post_ckpt_events += 1
            chain_errors += 1
            step_ok = False

        ver = event_index.get(ev.get('optimizer_verification_event_id'))
        ver_ok, ver_err = _verify_verification_event(ev, ver)
        if not ver_ok:
            missing_verif += 1
            if ver_err == 'verification_order_violation':
                order_errors += 1
            chain_errors += 1
            step_ok = False

        if not isinstance(raw_parts, list) or len(raw_parts) == 0:
            missing_or_empty += 1
            continue
        if not isinstance(raw_sels, list) or len(raw_sels) != len(raw_parts):
            missing_sel += 1
            chain_errors += 1
            total_slots += len(raw_parts)
            continue

        event_seen_occs = set()
        for p, sel_id in zip(raw_parts, raw_sels):
            total_slots += 1
            if not p or not isinstance(p, str):
                missing_or_empty += 1
                continue
            if p in event_seen_occs:
                conflicts += 1
                continue
            event_seen_occs.add(p)
            if p in conflicted_occs or p in rejected_or_terminal_occs:
                conflicts += 1
                continue
            info = rgb_replayed.get(p)
            if info is None or not info.get('source_uid'):
                unresolved_occ += 1
                continue

            suid = str(info['source_uid'])
            sp_label, sp_reason = split.classify(suid)
            if sp_label != 'train':
                raise SystemExit('non-train identity %r (%s: %s) in optimizer_completed'
                                 % (suid, sp_label, sp_reason))

            acc_ev = accept_train.get(p)
            if acc_ev is None:
                missing_accept += 1
                chain_errors += 1
                continue
            if not (type(info.get('event_id')) is int and type(acc_ev.get('event_id')) is int
                    and info['event_id'] < acc_ev['event_id']
                    and info['monotonic_ns'] <= acc_ev['monotonic_ns']):
                order_errors += 1
                chain_errors += 1
                continue

            sel_ev = event_index.get(sel_id)
            if (sel_ev is None or sel_ev.get('stage') != 'selected'
                    or sel_ev.get('occurrence_id') != p
                    or (sel_ev.get('iteration') is not None and sel_ev.get('iteration') != it)):
                missing_sel += 1
                chain_errors += 1
                continue
            if not step_ok:
                continue
            if not (acc_ev['event_id'] < sel_ev['event_id'] < ver['event_id'] < ev['event_id']
                    and acc_ev['monotonic_ns'] <= sel_ev['monotonic_ns'] <= ver['monotonic_ns'] <= ev['monotonic_ns']):
                order_errors += 1
                chain_errors += 1
                continue

            r_row = replay_by_uid.get(suid)
            if r_row is None:
                unresolved_occ += 1
                conflicts += 1
                replay_mismatches += 1
                continue
            if suid not in scalar_cache:
                meta = _scalar(replay_root / r_row['path'], (
                    'image_md5', 'header_ts', 'recv_ts', 'oxford_source_uid', 'pose',
                    'fx', 'fy', 'cx', 'cy', 'image_width_input', 'image_height_input'))
                scalar_cache[suid] = meta
            meta = scalar_cache[suid]
            m_uid = str(meta.get('oxford_source_uid', '') or '')
            m_ts = float(meta['header_ts'])
            m_recv = float(meta['recv_ts']) if 'recv_ts' in meta else float('nan')
            m_md5 = str(meta['image_md5'])
            pose = np.asarray(meta['pose'], dtype=np.float64)
            fx_v, fy_v = float(meta['fx']), float(meta['fy'])
            cx_v, cy_v = float(meta['cx']), float(meta['cy'])
            if (m_uid != suid
                    or info.get('source_time') is None
                    or not math.isfinite(float(info['source_time']))
                    or abs(float(info['source_time']) - m_ts) > 1e-6
                    or info.get('replay_recv_ts') is None
                    or not math.isfinite(float(info['replay_recv_ts']))
                    or not math.isfinite(m_recv)
                    or abs(float(info['replay_recv_ts']) - m_recv) > 1e-6
                    or pose.shape != (4, 4) or not np.isfinite(pose).all()
                    or not (math.isfinite(fx_v) and fx_v > 0 and math.isfinite(fy_v) and fy_v > 0
                            and math.isfinite(cx_v) and math.isfinite(cy_v))):
                conflicts += 1
                replay_mismatches += 1
                continue

            resolved_slots += 1
            fuid = acc_ev.get('frame_uid')
            rec = by_uid.get(suid)
            if rec is None:
                by_uid[suid] = {
                    'uid': suid,
                    'frame_uid': None if fuid is None else int(fuid),
                    'image_md5': m_md5,
                    'source_uid': suid,
                    'source_time': m_ts,
                    'replay_recv_ts': m_recv,
                    'w2c': pose.tolist(),
                    'fx': fx_v,
                    'fy': fy_v,
                    'cx': cx_v,
                    'cy': cy_v,
                    'width': int(meta.get('image_width_input', 320)),
                    'height': int(meta.get('image_height_input', 240)),
                    'K_semantics': 'training virtual320 pinhole used by the renderer',
                    'replay_path': str(replay_root / r_row['path']),
                    'replay_idx': int(r_row.get('idx', -1)),
                    'gradient_updates': 1,
                    'first_iteration': it,
                    'last_iteration': it,
                    'first_rgb_update_seq': seq,
                    'last_rgb_update_seq': seq,
                    'occurrence_ids': [p],
                }
            else:
                if rec['image_md5'] != m_md5 or p not in rec['occurrence_ids']:
                    conflicts += 1
                    continue
                rec['gradient_updates'] += 1
                rec['first_iteration'] = min(rec['first_iteration'], it)
                rec['last_iteration'] = max(rec['last_iteration'], it)
                rec['first_rgb_update_seq'] = min(rec['first_rgb_update_seq'], seq)
                rec['last_rgb_update_seq'] = max(rec['last_rgb_update_seq'], seq)

    entries = sorted(by_uid.values(), key=lambda e: e['source_time'])

    total_opt_completed = len(opt_events) + non_effective_opt
    closed = bool(
        ledger['ledger_closed']
        and len(opt_events) > 0
        and non_effective_opt == 0
        and missing_or_empty == 0
        and unresolved_occ == 0
        and conflicts == 0
        and chain_errors == 0
        and post_ckpt_events == 0
        and replay_mismatches == 0
        and len(entries) > 0
    )
    payload = {
        'schema': 'oxford-b1-gradient-roster-v1',
        'created_utc': _utc(),
        'status': 'ready' if closed else 'not_measured',
        'gradient_attribution_closed': closed,
        'ledger_closed': ledger['ledger_closed'],
        'b1_unbounded_gradient_roster': True,
        'r4_events_path': ledger['r4_path'],
        'replay_dir': str(replay_root),
        'split_manifest': str(SPLIT if split_path is None else split_path),
        'replay_keyframes_total': replay_kfs,
        'selection_events_count': selected_events,
        'total_optimizer_completed_events': total_opt_completed,
        'effective_optimizer_completed_events': len(opt_events),
        'optimizer_completed_events': len(opt_events),
        'non_effective_optimizer_completed': non_effective_opt,
        'skip_events_by_reason': dict(skip_reasons),
        'total_participant_slots': total_slots,
        'resolved_participants': resolved_slots,
        'unique_gradient_cameras': len(entries),
        'missing_or_empty_participants': missing_or_empty,
        'unresolved_occurrences': unresolved_occ,
        'identity_conflicts': conflicts,
        'verification_or_chain_errors': chain_errors,
        'missing_verification_events': missing_verif,
        'missing_accept_train': missing_accept,
        'missing_or_invalid_selection': missing_sel,
        'order_violations': order_errors,
        'stale_epoch_or_replay_mismatches': replay_mismatches,
        'post_checkpoint_events': post_ckpt_events,
        'reconcile': reconcile,
        'source_first': entries[0]['source_time'] if entries else None,
        'source_last': entries[-1]['source_time'] if entries else None,
        'not_a_prepared_template': True,
        'entries': entries,
    }
    _json(out_path, payload)
    print('[b1-grad-roster] %s closed=%s total_opt=%d eff_opt=%d slots=%d resolved=%d unique=%d missing=%d unresolved=%d conflicts=%d chain_err=%d'
          % (out_path, closed, total_opt_completed, len(opt_events), total_slots, resolved_slots,
             len(entries), missing_or_empty, unresolved_occ, conflicts, chain_errors))
    if not closed and not allow_unclosed_audit:
        raise SystemExit(
            'B1 gradient attribution not closed (ledger_closed=%s opt=%d/%d missing=%d unresolved=%d conflicts=%d chain_err=%d); '
            'fit/support/TLS must remain not_measured'
            % (ledger['ledger_closed'], len(opt_events), total_opt_completed,
               missing_or_empty, unresolved_occ, conflicts, chain_errors)
        )
    return payload


def fit_references(admitted_path, out_path, gt_tol=0.02, colmap_tol=0.05,
                   official_tol=0.05, min_matches=6, dry_run=False,
                   roi_kind='140s_frozen', roi_ref_path=None,
                   roi_meta_path=None, require_b1_gradient_roster=False,
                   split_path=None, gt_path=None):
    admitted = json.loads(Path(admitted_path).read_text())
    split = _load_split(split_path)
    if require_b1_gradient_roster or roi_kind == '360s_full_window':
        if admitted.get('dry_run_not_actual_admitted'):
            raise SystemExit('refusing B1 fit on dry-run admitted list')
        if admitted.get('schema') != 'oxford-b1-gradient-roster-v1':
            raise SystemExit('B1 fit requires oxford-b1-gradient-roster-v1, got %r'
                             % admitted.get('schema'))
        if admitted.get('gradient_attribution_closed') is not True:
            raise SystemExit('B1 gradient roster attribution is not closed; fit is not_measured')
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

    # Shared ROI reference: default 140s_frozen keeps original global8 semantics;
    # B1 360s_full_window explicitly requires a 360s prediction-independent ROI.
    try:
        if roi_kind == '360s_full_window':
            if not roi_ref_path:
                raise SystemExit('360s_full_window ROI requires explicit --roi-ref')
            roi_meta = _roi_meta_360s(roi_ref_path, roi_meta_path=roi_meta_path, gt_path=gt_path)
        elif roi_kind == '140s_frozen':
            roi_meta = _roi_meta()
        else:
            raise SystemExit('unsupported roi_kind: %r' % roi_kind)
        roi_blocked = None
    except SystemExit as exc:
        roi_meta = {'status': 'blocked', 'roi_kind': roi_kind, 'reason': str(exc)}
        roi_blocked = str(exc)
    is_b1 = bool(require_b1_gradient_roster or roi_kind == '360s_full_window')
    payload = {
        'schema': 'oxford-o2-train-references-v1',
        'created_utc': _utc(),
        'admitted_path': str(admitted_path),
        'dry_run_not_actual_admitted': bool(dry_run),
        'b1_gradient_roster': bool(is_b1),
        'source': ('recorded train keyframes (CPU physical-chain dry run; NOT an admitted list)'
                   if dry_run else (
                       'actual gradient-completed train cameras from R4 optimizer_completed events'
                       if is_b1 else 'actual admitted train cameras from frame_identity_probe')),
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
            'b1_gradient_roster_verified': bool(is_b1),
            'roi_kind': roi_kind,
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
    b1g = sub.add_parser('b1-grad-roster')
    b1g.add_argument('--r4-events', required=True)
    b1g.add_argument('--replay-dir', required=True)
    b1g.add_argument('--out', required=True)
    b1g.add_argument('--split', default=str(SPLIT))
    b1g.add_argument('--r3-terminal', default='')
    b1g.add_argument('--r3-events', default='')
    b1g.add_argument('--checkpoint', default='')
    b1g.add_argument('--allow-unclosed-audit', action='store_true')
    b1f = sub.add_parser('b1-fit')
    b1f.add_argument('--admitted', required=True)
    b1f.add_argument('--out', required=True)
    b1f.add_argument('--roi-kind', default='360s_full_window',
                     choices=('360s_full_window', '140s_frozen'))
    b1f.add_argument('--roi-ref', default=str(OX / 'geometry_b1_360s' / 'reference_trajectory_360s.npy'))
    b1f.add_argument('--roi-meta', default=str(OX / 'geometry_b1_360s' / 'tls_prepare_360s.json'))
    b1f.add_argument('--gt-tol', type=float, default=0.02)
    b1f.add_argument('--colmap-tol', type=float, default=0.05)
    b1f.add_argument('--official-tol', type=float, default=0.05)
    b1f.add_argument('--min-matches', type=int, default=6)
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
    elif args.stage == 'b1-grad-roster':
        b1_gradient_roster(
            args.r4_events,
            args.replay_dir,
            args.out,
            split_path=args.split,
            r3_terminal_path=(args.r3_terminal or None),
            r3_events_path=(args.r3_events or None),
            checkpoint_path=(args.checkpoint or None),
            allow_unclosed_audit=args.allow_unclosed_audit,
        )
    elif args.stage == 'b1-fit':
        fit_references(
            args.admitted,
            args.out,
            args.gt_tol,
            args.colmap_tol,
            args.official_tol,
            min_matches=args.min_matches,
            roi_kind=args.roi_kind,
            roi_ref_path=(args.roi_ref or None),
            roi_meta_path=(args.roi_meta or None),
            require_b1_gradient_roster=True,
        )
    return 0


if __name__ == '__main__':
    sys.exit(main())
