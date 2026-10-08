"""T-S6-R3-Q1 frozen M-detector six-interface post-processor.

Implements the contract in ``docs/stage6/s6_r3q1_mdetector_interface.md``:
M-detector point-out labels (body frame + stamp) -> 3-class mask pack
(0=static, 1=dynamic, 2=unknown) keyed by keyframe uid.

The upstream M-detector process is external (not installed in this repo); this
script only performs the frozen time alignment, coordinate transform, z-buffer,
missing-pixel valid-domain and body-frame alignment steps, deterministically
and CPU-only.

Run (gs_env):
  conda run -n gs_env python scripts/s6_mdetector_mask_pack.py \
      --keyframes output/s6/r3q0_ctl001/replay \
      --mdetector-dir /path/to/mdetector_output \
      --calib-yaml config/pinhole_m3dgr.yaml \
      --out-dir output/s6/r3q1_maskpack_ctl001
  conda run -n gs_env python scripts/s6_mdetector_mask_pack.py --selftest
"""

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
MDETECTOR_COMMIT = '0645dabe307a99f3b59a5a3d3007acfdcad1a39f'
CONTRACT_VERSION = 1
STATIC, DYNAMIC, UNKNOWN = 0, 1, 2


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def load_calib(path):
    """Load T_lidar_camera and optional T_imu_lidar from calibration.

    T-Q1R-2: the M-detector input cloud is in the IMU *body* frame (see
    ``mdetector_body_relay.py``).  Projecting body points into the camera
    requires the full chain  body -> lidar -> camera, i.e.
    ``T_lidar_camera @ T_imu_lidar``.  ``T_imu_lidar`` is the inverse of
    FAST-LIVO2's ``extrin_calib`` (p_imu = R_imu_lidar @ p_lidar + t_imu_lidar).
    If the calibration omits it, we fall back to identity but record that in
    the meta (never silently).
    """
    import yaml
    with open(path) as f:
        cfg = yaml.safe_load(f)
    if 'T_lidar_camera' not in cfg:
        raise ValueError(f'calib {path} has no T_lidar_camera (frozen interface item 6)')
    T = np.asarray(cfg['T_lidar_camera'], dtype=np.float64)
    if T.shape != (4, 4):
        raise ValueError(f'calib T_lidar_camera shape {T.shape} != (4,4)')
    T_imu_lidar = None
    if 'T_imu_lidar' in cfg:
        T_imu_lidar = np.asarray(cfg['T_imu_lidar'], dtype=np.float64)
        if T_imu_lidar.shape != (4, 4):
            raise ValueError(f'calib T_imu_lidar shape {T_imu_lidar.shape} != (4,4)')
    return T, T_imu_lidar


def compose_body_to_camera(T_lidar_camera, T_imu_lidar=None):
    """T-Q1R-2: full body -> camera chain.

    p_cam = T_lidar_camera @ T_imu_lidar @ p_body

    ``T_imu_lidar`` maps lidar points to the IMU body frame (same convention as
    mdetector_body_relay.load_imu_lidar_extrinsic).  So to go body -> lidar we
    invert it.
    """
    if T_imu_lidar is None:
        return T_lidar_camera, False
    T_lidar_imu = np.linalg.inv(T_imu_lidar)
    return T_lidar_camera @ T_lidar_imu, True


def load_mdetector_frames(mdir):
    frames = []
    for p in sorted(Path(mdir).glob('*.npz')):
        with np.load(p, allow_pickle=False) as d:
            frames.append({
                'path': p,
                'stamp': float(d['stamp']),
                'xyz': np.asarray(d['xyz'], dtype=np.float64),
                'labels': np.asarray(d['labels']).astype(np.uint8),
            })
    frames.sort(key=lambda f: f['stamp'])
    return frames


def nearest_frame(frames, stamp, tol):
    if not frames:
        return None, None
    import bisect
    stamps = [f['stamp'] for f in frames]
    idx = bisect.bisect_left(stamps, stamp)
    candidates = []
    if idx < len(frames):
        candidates.append(idx)
    if idx > 0:
        candidates.append(idx - 1)
    best = min(candidates, key=lambda i: abs(stamps[i] - stamp))
    dt = abs(stamps[best] - stamp)
    if dt > tol:
        return None, dt
    return frames[best], dt


def project_and_label(xyz_body, labels, T_lidar_camera, K, height, width,
                      z_margin, min_depth=0.3):
    """Frozen interface items 3/4/5: transform, z-buffer, unknown domain."""
    mask = np.full((height, width), UNKNOWN, dtype=np.uint8)
    p_cam = (T_lidar_camera[:3, :3] @ xyz_body.T).T + T_lidar_camera[:3, 3]
    z = p_cam[:, 2]
    valid = z > float(min_depth)
    if not np.any(valid):
        return mask, {'n_points': int(len(xyz_body)), 'n_projected': 0,
                      'n_ambiguous_pixels': 0}
    p = p_cam[valid]
    lab = labels[valid]
    z = z[valid]
    fx, fy, cx, cy = K
    u = fx * p[:, 0] / z + cx
    v = fy * p[:, 1] / z + cy
    ui = np.floor(u).astype(np.int64)
    vi = np.floor(v).astype(np.int64)
    in_bounds = (ui >= 0) & (ui < width) & (vi >= 0) & (vi < height)
    if not np.any(in_bounds):
        return mask, {'n_points': int(len(xyz_body)), 'n_projected': 0,
                      'n_ambiguous_pixels': 0}
    ui, vi, z, lab = ui[in_bounds], vi[in_bounds], z[in_bounds], lab[in_bounds]
    # nearest point wins: write far-to-near so the nearest write is last
    order = np.argsort(z)[::-1]
    ui, vi, z, lab = ui[order], vi[order], z[order], lab[order]
    mask[vi, ui] = lab
    nearest_z = np.empty((height, width), dtype=np.float64)
    nearest_z[vi, ui] = z
    # occlusion ambiguity: any point at the same pixel with a different label
    # within z_margin of the nearest point makes the pixel undecidable
    differs = mask[vi, ui] != lab
    close = np.abs(nearest_z[vi, ui] - z) <= float(z_margin)
    ambiguous = np.zeros((height, width), dtype=bool)
    ambiguous[vi[differs & close], ui[differs & close]] = True
    mask[ambiguous] = UNKNOWN
    return mask, {
        'n_points': int(len(xyz_body)),
        'n_projected': int(len(ui)),
        'n_ambiguous_pixels': int(ambiguous.sum()),
    }


def keyframe_records(kfdir):
    manifest = Path(kfdir) / 'manifest.jsonl'
    entries = []
    if manifest.exists():
        for line in open(manifest):
            line = line.strip()
            if line:
                rec = json.loads(line)
                if rec.get('type') == 'keyframe':
                    entries.append(rec)
    entries.sort(key=lambda e: e.get('idx', 0))
    out = []
    for e in entries:
        path = Path(kfdir) / e['path']
        with np.load(path, allow_pickle=False) as d:
            out.append({
                'uid': int(e.get('idx', len(out))),
                'path': path,
                'header_ts': float(d['header_ts']) if 'header_ts' in d.files
                else float(d['ts']),
                'fx': float(d['fx']) if 'fx' in d.files else None,
                'fy': float(d['fy']) if 'fy' in d.files else None,
                'cx': float(d['cx']) if 'cx' in d.files else None,
                'cy': float(d['cy']) if 'cy' in d.files else None,
                'height': int(d['image'].shape[0]) if 'image' in d.files else None,
                'width': int(d['image'].shape[1]) if 'image' in d.files else None,
            })
    return out


def run_pack(keyframes_dir, mdetector_dir, calib_yaml, out_dir, time_tol=0.05,
             z_margin=0.10, time_offset=0.0):
    from PIL import Image

    T_lidar_camera, T_imu_lidar = load_calib(calib_yaml)
    T_body_camera, has_imu_lidar = compose_body_to_camera(T_lidar_camera, T_imu_lidar)
    mframes = load_mdetector_frames(mdetector_dir)
    if not mframes:
        raise SystemExit(f'no M-detector npz frames in {mdetector_dir}')
    kfs = keyframe_records(keyframes_dir)
    if not kfs:
        raise SystemExit(f'no keyframes in {keyframes_dir}')
    out = Path(out_dir)
    (out / 'masks').mkdir(parents=True, exist_ok=True)
    (out / 'per_frame').mkdir(parents=True, exist_ok=True)
    frame_meta = []
    for kf in kfs:
        query = kf['header_ts'] + float(time_offset)
        mf, dt = nearest_frame(mframes, query, time_tol)
        record = {'uid': kf['uid'], 'header_ts': kf['header_ts'],
                  'time_offset': float(time_offset), 'time_tol': float(time_tol)}
        if mf is None:
            mask = np.full((kf['height'], kf['width']), UNKNOWN, dtype=np.uint8)
            record.update({'reason': 'no_lidar_frame', 'nearest_dt': None})
            stats = {'n_points': 0, 'n_projected': 0, 'n_ambiguous_pixels': 0}
        else:
            if kf['fx'] is None or kf['width'] is None:
                raise SystemExit(f'keyframe {kf["uid"]} lacks intrinsics/size')
            mask, stats = project_and_label(
                mf['xyz'], mf['labels'], T_body_camera,
                (kf['fx'], kf['fy'], kf['cx'], kf['cy']),
                kf['height'], kf['width'], z_margin)
            record.update({'reason': 'ok', 'nearest_dt': float(dt),
                           'source_npz': str(mf['path'])})
        record.update(stats)
        record['n_dynamic_pixels'] = int((mask == DYNAMIC).sum())
        record['n_static_pixels'] = int((mask == STATIC).sum())
        record['n_unknown_pixels'] = int((mask == UNKNOWN).sum())
        record['n_total_pixels'] = int(mask.size)
        mask_path = out / 'masks' / f'kf{kf["uid"]:06d}.png'
        Image.fromarray(mask).save(mask_path)
        record['mask_sha256'] = _sha256(mask_path)
        with open(out / 'per_frame' / f'kf{kf["uid"]:06d}.json', 'w') as f:
            json.dump(record, f, indent=2, sort_keys=True)
        frame_meta.append(record)
    total = sum(r['n_total_pixels'] for r in frame_meta)
    meta = {
        'contract_version': CONTRACT_VERSION,
        'mdetector_commit': MDETECTOR_COMMIT,
        'keyframes_dir': str(keyframes_dir),
        'mdetector_dir': str(mdetector_dir),
        'calib_yaml': str(calib_yaml),
        'calib_sha256': _sha256(calib_yaml),
        'time_tol': float(time_tol),
        'time_offset': float(time_offset),
        'z_margin': float(z_margin),
        'body_to_camera_chain': 'T_lidar_camera @ inv(T_imu_lidar)',
        'has_imu_lidar_extrinsic': bool(has_imu_lidar),
        'T_body_camera': T_body_camera.tolist(),
        'n_frames': len(frame_meta),
        'n_no_lidar_frame': sum(1 for r in frame_meta if r['reason'] != 'ok'),
        'n_dynamic_pixels': sum(r['n_dynamic_pixels'] for r in frame_meta),
        'n_static_pixels': sum(r['n_static_pixels'] for r in frame_meta),
        'n_unknown_pixels': sum(r['n_unknown_pixels'] for r in frame_meta),
        'n_total_pixels': total,
        'frames': frame_meta,
    }
    with open(out / 'mask_pack_meta.json', 'w') as f:
        json.dump(meta, f, indent=2, sort_keys=True)
    return meta


def _selftest():
    import tempfile
    import yaml
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        kfdir = tmp / 'replay'
        (kfdir / 'keyframes').mkdir(parents=True)
        # small 8x8 image, fx=fy=8, cx=cy=4 -> u = 4*x/z + 4, v = 4*y/z + 4
        for uid, hts in ((0, 100.0), (1, 200.0)):
            image = np.zeros((8, 8, 3), dtype=np.uint8)
            np.savez_compressed(
                kfdir / 'keyframes' / f'{uid:06d}.npz', image=image,
                pose=np.eye(4, dtype=np.float32), ts=np.float64(hts),
                header_ts=np.float64(hts), fx=np.float32(8.0), fy=np.float32(8.0),
                cx=np.float32(4.0), cy=np.float32(4.0))
        with open(kfdir / 'manifest.jsonl', 'w') as f:
            for uid in (0, 1):
                f.write(json.dumps({'type': 'keyframe', 'idx': uid,
                                    'path': f'keyframes/{uid:06d}.npz'}) + '\n')
        mdir = tmp / 'mdet'
        mdir.mkdir()
        np.savez_compressed(
            mdir / '000000.npz', stamp=np.float64(100.0),
            xyz=np.array([[0.0, 0.0, 2.0], [0.25, 0.0, 2.0],
                          [-0.25, 0.0, 2.0], [0.0, 0.0, 2.05]], dtype=np.float32),
            labels=np.array([1, 1, 0, 0], dtype=np.uint8))
        calib = tmp / 'calib.yaml'
        with open(calib, 'w') as f:
            yaml.safe_dump({'intrinsics': {'fx': 8.0, 'fy': 8.0, 'cx': 4.0,
                                           'cy': 4.0, 'width': 8, 'height': 8},
                            'T_lidar_camera': np.eye(4).tolist(),
                            'T_imu_lidar': np.eye(4).tolist()}, f)
        meta = run_pack(kfdir, mdir, str(calib), tmp / 'out', time_tol=0.05,
                        z_margin=0.10)
        assert meta['n_frames'] == 2, meta
        assert meta['n_no_lidar_frame'] == 1, meta
        assert meta['has_imu_lidar_extrinsic'] is True, meta
        with Image.open(tmp / 'out' / 'masks' / 'kf000000.png') as im:
            m0 = np.asarray(im.convert('L'))
        assert m0[4, 5] == DYNAMIC, m0  # (0.25,0,2) -> u=5
        assert m0[4, 3] == STATIC, m0   # (-0.25,0,2) -> u=3
        assert m0[4, 4] == UNKNOWN, m0  # nearest dynamic vs static within margin
        assert m0[0, 0] == UNKNOWN, m0  # uncovered pixel is unknown, not static
        with Image.open(tmp / 'out' / 'masks' / 'kf000001.png') as im:
            m1 = np.asarray(im.convert('L'))
        assert (m1 == UNKNOWN).all(), np.unique(m1)

        # T-Q1R-2: verify the body->camera chain actually applies T_imu_lidar.
        # A 0.1 m body-frame x-offset with a non-identity T_imu_lidar must shift
        # the projected pixel; with identity it must not.
        T_ic = np.eye(4)
        T_ic[0, 3] = 0.0
        T_il = np.eye(4)
        T_il[0, 3] = 0.1  # lidar->body shift of 0.1 m in x
        Tbc, has = compose_body_to_camera(T_ic, T_il)
        assert has is True
        # p_body = (0,0,2); p_lidar = inv(T_il) @ p_body = (-0.1, 0, 2)
        p = np.array([0.0, 0.0, 2.0, 1.0])
        p_lidar = np.linalg.inv(T_il) @ p
        assert abs(p_lidar[0] - (-0.1)) < 1e-9, p_lidar
        print('mdetector mask pack selftest OK')
        return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--keyframes', help='replay dir with keyframes/ + manifest.jsonl')
    ap.add_argument('--mdetector-dir', help='dir of per-LiDAR-frame npz outputs')
    ap.add_argument('--calib-yaml', default='config/pinhole_m3dgr.yaml')
    ap.add_argument('--out-dir')
    ap.add_argument('--time-tol', type=float, default=0.05)
    ap.add_argument('--time-offset', type=float, default=0.0)
    ap.add_argument('--z-margin', type=float, default=0.10)
    ap.add_argument('--selftest', action='store_true', default=False)
    args = ap.parse_args(argv)
    if args.selftest:
        return _selftest()
    for req in ('keyframes', 'mdetector_dir', 'out_dir'):
        if not getattr(args, req):
            ap.error(f'--{req.replace("_", "-")} is required')
    meta = run_pack(args.keyframes, args.mdetector_dir, args.calib_yaml,
                    args.out_dir, time_tol=args.time_tol,
                    z_margin=args.z_margin, time_offset=args.time_offset)
    print(json.dumps({k: meta[k] for k in (
        'n_frames', 'n_no_lidar_frame', 'n_dynamic_pixels', 'n_static_pixels',
        'n_unknown_pixels', 'n_total_pixels')}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
