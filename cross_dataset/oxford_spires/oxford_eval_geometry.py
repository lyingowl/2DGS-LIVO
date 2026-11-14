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
    args = parser.parse_args(argv)

    started = time.time()
    references = json.loads(Path(args.references).read_text())
    if references.get('dry_run_not_actual_admitted'):
        raise SystemExit('refusing geometry eval with a dry-run reference fit')
    if references.get('gates', {}).get('status') != 'ready':
        raise SystemExit('reference gates are not ready')
    if references.get('gates', {}).get('online_to_tls_ready') is not True:
        raise SystemExit('online->TLS coordinate chain is blocked; geometry '
                         'evaluation cannot run')
    if references.get('gates', {}).get('roi_ready') is not True:
        raise SystemExit('shared ROI reference is blocked; geometry evaluation '
                         'cannot run')
    if references.get('online_to_tls') is None:
        raise SystemExit('online->TLS transform missing')
    admitted = json.loads(Path(args.admitted_manifest).read_text())
    entries = admitted['entries']
    if len(entries) > 128:
        raise SystemExit('admitted list exceeds 128')

    s = float(references['online_to_tls']['scale'])
    if abs(s - 1.0) > 1e-12:
        raise SystemExit('online->TLS scale must be exactly 1, got %r' % s)
    R = np.asarray(references['online_to_tls']['R'], dtype=np.float64)
    t = np.asarray(references['online_to_tls']['t'], dtype=np.float64)
    roi_ref = np.load(args.roi_ref)

    chunks = []
    per_camera = []
    depth_dir = Path(args.depth_dir)
    for entry in entries:
        name = 'kf_%s.npz' % str(entry['uid']).replace(':', '_')
        path = depth_dir / name
        if not path.is_file():
            raise SystemExit('depth export missing: %s' % path)
        with np.load(path) as data:
            depth = np.asarray(data['depth'], dtype=np.float32)
            alpha = np.asarray(data['alpha'], dtype=np.float32)
            K = np.asarray(data['K'], dtype=np.float64)
            Twc = np.asarray(data['Twc'], dtype=np.float64)
        h, w = depth.shape
        if alpha.shape != depth.shape or K.shape != (3, 3) or Twc.shape != (4, 4):
            raise SystemExit('malformed depth export: %s' % path)
        if int(entry['width']) != w or int(entry['height']) != h:
            raise SystemExit('depth size mismatch: %s' % path)
        if abs(float(K[0, 0]) - float(entry['fx'])) > 1e-6 \
                or abs(float(K[1, 2]) - float(entry['cy'])) > 1e-6:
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
    if not chunks:
        recon = np.zeros((0, 3), dtype=np.float64)
    else:
        recon = np.concatenate(chunks, axis=0)
    online_points = int(len(recon))
    tls_points = recon @ R.T + t
    cropped = crop_roi(tls_points, roi_ref, float(args.roi_radius))
    vox = voxel_downsample(cropped['points'], float(args.voxel))
    tls = np.load(args.tls, mmap_mode='r')
    metrics = point_metrics(vox['points'], np.asarray(tls))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / 'recon_surface_tls_voxel002.npy',
            np.asarray(vox['points'], dtype=np.float32))
    payload = {
        'schema': 'oxford-o2-geometry-tls-v1',
        'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'depth_dir': str(depth_dir),
        'admitted_manifest': str(args.admitted_manifest),
        'references': str(args.references),
        'tls_path': str(args.tls),
        'tls_points': int(tls.shape[0]),
        'roi_reference': str(args.roi_ref),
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
    print('[geometry] recon=%d roi=%d voxel=%d metrics=%s'
          % (online_points, cropped['after'], vox['after'],
             {k: metrics.get(k) for k in ('accuracy_m', 'completeness_m',
                                          'chamfer_mean_m', 'f1@0.05', 'f1@0.10')}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
