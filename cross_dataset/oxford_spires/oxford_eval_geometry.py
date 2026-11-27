#!/usr/bin/env python3
"""Oxford O-2 CPU surface/TLS evaluation.

Consumes the expected-depth/alpha/full-K/T_wc export from the independent CUDA
evaluation and the train-only frozen references.  It never uses Gaussian
centres as the surface and never fits anything on official in/out images.

Pre-registered settings (unchanged from the frozen geometry contract):
  * alpha >= 0.5, expected depth in [0.3, 60] m, pixel stride 2
  * reconstruction surface = back-projected expected depth, not Gaussian xyz
  * both clouds voxel-downsampled at 0.02 m inside the shared 25 m ROI
  * accuracy = recon->TLS mean nearest distance
  * completeness = TLS->recon mean nearest distance
  * precision/recall/F1 at 0.05 m and 0.10 m (Oxford definition)
  * chamfer_mean_m = (accuracy + completeness)/2 in metres, never squared
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from geometry_eval import crop_roi, point_metrics, voxel_downsample  # noqa: E402


def _json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _write_not_measured(out_dir: Path, args, references: dict, admitted: dict,
                        ref_roi_kind, reasons: list, started: float):
    payload = {
        'schema': 'oxford-o2-geometry-tls-v1',
        'status': 'not_measured',
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'depth_dir': str(args.depth_dir),
        'admitted_manifest': str(args.admitted_manifest),
        'admitted_schema': admitted.get('schema'),
        'references': str(args.references),
        'roi_kind': ref_roi_kind,
        'tls_path': str(args.tls),
        'roi_reference': str(args.roi_ref),
        'allow_over_128': bool(args.allow_over_128),
        'expected_cameras': len(admitted.get('entries') or []),
        'verified_cameras': 0,
        'all_cameras_verified': False,
        'blocked_reasons': reasons,
        'metrics': None,
        'wall_sec': time.time() - started,
        'not_a_pass': True,
    }
    _json(Path(out_dir) / 'geometry_metrics.json', payload)
    print('[geometry] status=not_measured reasons=%s' % reasons)


def _verify_roi_domain(ref_roi_kind, roi_ref_path: Path, tls_path: Path,
                       roi_meta: dict, roi_ref_arr: np.ndarray):
    """Ensure ROI reference & TLS point cloud match the declared roi_kind."""
    if ref_roi_kind == '360s_full_window':
        if roi_ref_path.name == 'reference_trajectory_140s.npy' or tls_path.name == 'tls_roi_voxel002.npy':
            raise SystemExit('refusing 140s frozen ROI/TLS assets for 360s_full_window evaluation')
    elif ref_roi_kind == '140s_frozen':
        if roi_ref_path.name == 'reference_trajectory_360s.npy' or tls_path.name == 'tls_roi_360s_voxel002.npy':
            raise SystemExit('refusing 360s_full_window ROI/TLS assets for 140s_frozen evaluation')
    if roi_ref_arr.ndim != 2 or roi_ref_arr.shape[1] != 3 or len(roi_ref_arr) == 0 or not np.isfinite(roi_ref_arr).all():
        raise SystemExit('invalid roi_ref array shape/content: %s' % (roi_ref_arr.shape,))
    exp_rows = roi_meta.get('rows')
    if exp_rows is not None and len(roi_ref_arr) != int(exp_rows):
        raise SystemExit('roi_ref rows %d != references roi rows %d' % (len(roi_ref_arr), int(exp_rows)))
    if roi_meta.get('bbox_min') is not None and not np.allclose(roi_ref_arr.min(0), roi_meta['bbox_min'], atol=1e-5):
        raise SystemExit('roi_ref bbox_min does not match references roi')
    if roi_meta.get('bbox_max') is not None and not np.allclose(roi_ref_arr.max(0), roi_meta['bbox_max'], atol=1e-5):
        raise SystemExit('roi_ref bbox_max does not match references roi')


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--depth-dir', required=True)
    parser.add_argument('--admitted-manifest', required=True)
    parser.add_argument('--references', required=True)
    parser.add_argument('--tls', required=True)
    parser.add_argument('--roi-ref', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--stride', type=int, default=2)
    parser.add_argument('--alpha-min', type=float, default=0.5)
    parser.add_argument('--depth-min', type=float, default=0.3)
    parser.add_argument('--depth-max', type=float, default=60.0)
    parser.add_argument('--voxel', type=float, default=0.02)
    parser.add_argument('--roi-radius', type=float, default=25.0)
    parser.add_argument('--allow-over-128', action='store_true',
                        help='[OXF-FULL-B1-R2, opt-in] Allow >128 actual gradient-completed '
                             'cameras from oxford-b1-gradient-roster-v1 without truncation.')
    parser.add_argument('--expected-admitted-schema', default='',
                        help='[OXF-FULL-B1-R2, opt-in] Require admitted manifest schema.')
    parser.add_argument('--expected-roi-kind', default='',
                        choices=('', '140s_frozen', '360s_full_window'),
                        help='[OXF-FULL-B1-R2, opt-in] Require matching references roi_kind.')
    parser.add_argument('--write-not-measured-on-blocked', action='store_true',
                        help='[OXF-FULL-B1-R2, opt-in] Record status=not_measured instead of '
                             'exiting when GT/online->TLS/ROI or TLS file is unavailable.')
    args = parser.parse_args(argv)

    started = time.time()
    references = json.loads(Path(args.references).read_text())
    if references.get('dry_run_not_actual_admitted'):
        raise SystemExit('refusing geometry eval with a dry-run reference fit')
    if references.get('gates', {}).get('status') != 'ready':
        raise SystemExit('reference gates are not ready')
    admitted = json.loads(Path(args.admitted_manifest).read_text())
    admitted_schema = admitted.get('schema')
    if args.expected_admitted_schema and admitted_schema != args.expected_admitted_schema:
        raise SystemExit('admitted manifest schema %r != expected %r'
                         % (admitted_schema, args.expected_admitted_schema))
    if args.allow_over_128:
        if admitted_schema != 'oxford-b1-gradient-roster-v1':
            raise SystemExit('--allow-over-128 requires oxford-b1-gradient-roster-v1, got %r'
                             % admitted_schema)
        if admitted.get('gradient_attribution_closed') is not True or admitted.get('status') != 'ready':
            raise SystemExit('refusing >128 geometry eval on unclosed B1 gradient roster')
        if not references.get('b1_gradient_roster') or not references.get('gates', {}).get('b1_gradient_roster_verified'):
            raise SystemExit('B1 >128 geometry eval requires B1-verified references')
    entries = admitted['entries']
    if not args.allow_over_128 and len(entries) > 128:
        raise SystemExit('admitted list exceeds 128')

    roi_meta = references.get('roi') or {}
    ref_roi_kind = roi_meta.get('roi_kind') or references.get('gates', {}).get('roi_kind')
    if args.expected_roi_kind and ref_roi_kind != args.expected_roi_kind:
        raise SystemExit('references roi_kind %r != expected %r'
                         % (ref_roi_kind, args.expected_roi_kind))

    blocked_reasons = []
    if references.get('gates', {}).get('online_to_tls_ready') is not True or references.get('online_to_tls') is None:
        blocked_reasons.append('online_to_tls_not_ready')
    if references.get('gates', {}).get('roi_ready') is not True:
        blocked_reasons.append('roi_not_ready')
    roi_ref_path = Path(args.roi_ref)
    tls_path = Path(args.tls)
    if not roi_ref_path.is_file():
        blocked_reasons.append('roi_ref_missing')
    if not tls_path.is_file():
        blocked_reasons.append('tls_missing')

    if blocked_reasons:
        if args.write_not_measured_on_blocked:
            _write_not_measured(Path(args.out), args, references, admitted,
                                ref_roi_kind, blocked_reasons, started)
            return 0
        if 'online_to_tls_not_ready' in blocked_reasons:
            raise SystemExit('online->TLS coordinate chain is blocked; geometry evaluation cannot run')
        if 'roi_not_ready' in blocked_reasons:
            raise SystemExit('shared ROI reference is blocked; geometry evaluation cannot run')
        raise SystemExit('geometry inputs missing: %s' % blocked_reasons)

    s = float(references['online_to_tls']['scale'])
    if abs(s - 1.0) > 1e-12:
        raise SystemExit('online->TLS scale must be exactly 1, got %r' % s)
    R = np.asarray(references['online_to_tls']['R'], dtype=np.float64)
    t = np.asarray(references['online_to_tls']['t'], dtype=np.float64)
    roi_ref = np.load(roi_ref_path)
    _verify_roi_domain(ref_roi_kind, roi_ref_path, tls_path, roi_meta, roi_ref)

    chunks = []
    per_camera = []
    seen_uids = set()
    expected_names = set()
    depth_dir = Path(args.depth_dir)
    if not depth_dir.is_dir():
        raise SystemExit('depth directory missing: %s' % depth_dir)
    for entry in entries:
        uid_key = str(entry.get('source_uid') or entry.get('uid') or '')
        if not uid_key:
            raise SystemExit('admitted entry missing uid/source_uid: %s' % entry)
        if uid_key in seen_uids:
            raise SystemExit('duplicate uid in admitted manifest: %s' % uid_key)
        seen_uids.add(uid_key)
        name = 'kf_%s.npz' % str(entry['uid']).replace(':', '_')
        expected_names.add(name)
        path = depth_dir / name
        if not path.is_file():
            raise SystemExit('depth export missing: %s' % path)
        with np.load(path) as data:
            depth = np.asarray(data['depth'], dtype=np.float32)
            alpha = np.asarray(data['alpha'], dtype=np.float32)
            K = np.asarray(data['K'], dtype=np.float64)
            Twc = np.asarray(data['Twc'], dtype=np.float64)
            npz_uid = str(data['uid'].item() if data['uid'].ndim == 0 else data['uid']) if 'uid' in data.files else None
            npz_ts = float(data['source_time']) if 'source_time' in data.files else None
            npz_md5 = str(data['image_md5'].item() if data['image_md5'].ndim == 0 else data['image_md5']) if 'image_md5' in data.files else None
        h, w = depth.shape
        if alpha.shape != depth.shape or K.shape != (3, 3) or Twc.shape != (4, 4):
            raise SystemExit('malformed depth export: %s' % path)
        if not (np.isfinite(K).all() and np.isfinite(Twc).all()):
            raise SystemExit('non-finite K or Twc in depth export: %s' % path)
        if int(entry['width']) != w or int(entry['height']) != h:
            raise SystemExit('depth size mismatch: %s' % path)
        if npz_uid is not None and npz_uid not in (uid_key, str(entry['uid'])):
            raise SystemExit('uid mismatch between manifest (%s) and export (%s): %s'
                             % (uid_key, npz_uid, path))
        if npz_ts is not None and abs(npz_ts - float(entry['source_time'])) > 1e-6:
            raise SystemExit('source_time mismatch in export: %s' % path)
        if npz_md5 is not None and entry.get('image_md5') and npz_md5 != str(entry['image_md5']):
            raise SystemExit('image_md5 mismatch in export: %s' % path)
        K_expected = np.array([
            [float(entry['fx']), 0.0, float(entry['cx'])],
            [0.0, float(entry['fy']), float(entry['cy'])],
            [0.0, 0.0, 1.0],
        ], dtype=np.float64)
        if not np.allclose(K, K_expected, atol=1e-6):
            raise SystemExit('K mismatch between admitted manifest and export: %s' % path)
        w2c_expected = np.asarray(entry['w2c'], dtype=np.float64)
        if not np.allclose(Twc, np.linalg.inv(w2c_expected), atol=1e-6):
            raise SystemExit('T_wc mismatch between admitted manifest and export: %s' % path)
        us = np.arange(0, w, int(args.stride), dtype=np.float64)
        vs = np.arange(0, h, int(args.stride), dtype=np.float64)
        uu, vv = np.meshgrid(us, vs)
        d = depth[::int(args.stride), ::int(args.stride)]
        a = alpha[::int(args.stride), ::int(args.stride)]
        keep = (a >= float(args.alpha_min)) & np.isfinite(d) \
            & (d >= float(args.depth_min)) & (d <= float(args.depth_max))
        if not keep.any():
            per_camera.append({'uid': entry['uid'], 'kept': 0})
            continue
        x = (uu - K[0, 2]) / K[0, 0]
        y = (vv - K[1, 2]) / K[1, 1]
        pc = np.stack([x[keep] * d[keep], y[keep] * d[keep], d[keep]], axis=1)
        Rc = Twc[:3, :3]
        tc = Twc[:3, 3]
        pw = pc @ Rc.T + tc
        chunks.append(pw)
        per_camera.append({
            'uid': entry['uid'],
            'source_time': entry['source_time'],
            'sampled_pixels': int(keep.size),
            'kept': int(keep.sum()),
            'kept_fraction': float(keep.mean()),
            'depth_min_kept': float(d[keep].min()),
            'depth_max_kept': float(d[keep].max()),
        })
    actual_names = {p.name for p in depth_dir.glob('kf_*.npz')}
    extra_names = sorted(actual_names - expected_names)
    if extra_names:
        raise SystemExit('extra depth exports in %s not in admitted manifest: %s'
                         % (depth_dir, extra_names[:5]))
    if len(per_camera) != len(entries):
        raise SystemExit('verified camera count %d != admitted count %d'
                         % (len(per_camera), len(entries)))

    if not chunks:
        recon = np.zeros((0, 3), dtype=np.float64)
    else:
        recon = np.concatenate(chunks, axis=0)
    online_points = int(len(recon))
    tls_points = recon @ R.T + t
    cropped = crop_roi(tls_points, roi_ref, float(args.roi_radius))
    vox = voxel_downsample(cropped['points'], float(args.voxel))
    tls = np.load(tls_path, mmap_mode='r')
    if len(tls) == 0:
        if args.write_not_measured_on_blocked:
            _write_not_measured(Path(args.out), args, references, admitted,
                                ref_roi_kind, ['empty_tls_cloud'], started)
            return 0
        raise SystemExit('TLS cloud is empty: %s' % tls_path)
    metrics = point_metrics(vox['points'], np.asarray(tls))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / 'recon_surface_tls_voxel002.npy',
            np.asarray(vox['points'], dtype=np.float32))
    payload = {
        'schema': 'oxford-o2-geometry-tls-v1',
        'status': 'measured',
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'depth_dir': str(depth_dir),
        'admitted_manifest': str(args.admitted_manifest),
        'admitted_schema': admitted_schema,
        'references': str(args.references),
        'roi_kind': ref_roi_kind,
        'allow_over_128': bool(args.allow_over_128),
        'expected_cameras': len(entries),
        'verified_cameras': len(per_camera),
        'all_cameras_verified': True,
        'tls_path': str(tls_path),
        'tls_points': int(tls.shape[0]),
        'roi_reference': str(roi_ref_path),
        'roi_radius_m': float(args.roi_radius),
        'voxel_m': float(args.voxel),
        'stride': int(args.stride),
        'alpha_min': float(args.alpha_min),
        'depth_range_m': [float(args.depth_min), float(args.depth_max)],
        'surface_is_gaussian_centres': False,
        'online_surface_points': online_points,
        'roi_crop': {k: v for k, v in cropped.items() if k != 'points'},
        'voxel_downsample': {k: v for k, v in vox.items() if k != 'points'},
        'metrics': metrics,
        'per_camera': per_camera,
        'units': 'metres',
        'chamfer_definition': '(accuracy + completeness)/2, not squared',
        'tls_reference_note': ('TLS is an independent physical reference with its own '
                               'measurement/registration error; it is not error-free '
                               'millimetre ground truth.'),
        'photometric_chain_independence': ('TLS geometry does not depend on the unknown '
                                           'official processed RGB chain.'),
        'wall_sec': time.time() - started,
        'not_a_pass': True,
    }
    _json(out / 'geometry_metrics.json', payload)
    print('[geometry] roi=%s cams=%d recon=%d roi=%d voxel=%d metrics=%s'
          % (ref_roi_kind, len(per_camera), online_points, cropped['after'], vox['after'],
             {k: metrics.get(k) for k in ('accuracy_m', 'completeness_m',
                                          'chamfer_mean_m', 'f1@0.05', 'f1@0.10')}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
