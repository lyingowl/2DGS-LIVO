#!/usr/bin/env python3
"""CROSS-C1 CPU gate: identity orthogonality, K/pose projection, no-box ROI,
and scoring equivalence.  Runs on CPU only; no CUDA context is created.
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from cross_sequence import score  # noqa: E402


def _read(path):
    with open(path) as stream:
        return json.load(stream)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--input-dir', required=True)
    parser.add_argument('--frozen-repo', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    sys.path.insert(0, args.frozen_repo)
    # Import the frozen scene submodules without executing scene/__init__.py
    # (that module imports rospy, which the training interpreter does not have).
    import types
    scene_pkg = types.ModuleType('scene')
    scene_pkg.__path__ = [os.path.join(args.frozen_repo, 'scene')]
    sys.modules['scene'] = scene_pkg
    from utils.graphics_utils import getProjectionMatrix, getWorld2View2

    identity = _read(os.path.join(args.input_dir, 'identity_split.json'))
    fixed = _read(os.path.join(args.input_dir, 'fixed40_eval_manifest.json'))
    calib = _read(os.path.join(args.input_dir, 'calibration.json'))
    segment = _read(os.path.join(args.input_dir, 'segment.json'))
    records = identity['records']
    checks = []

    def check(name, ok, detail=None):
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})

    # 1. identity uniqueness / orthogonality
    keys = [(r['topic'], r['source_ns'], r['frame_index']) for r in records]
    check('identity_unique_topic_source_ns_frame_index', len(set(keys)) == len(keys),
          {'rows': len(keys), 'unique': len(set(keys))})
    check('record_index_unique', len({r['record_index'] for r in records}) == len(records))
    check('frame_index_dense_zero_based',
          [r['frame_index'] for r in records] == list(range(len(records))))
    train = [r for r in records if r['split'] == 'train']
    test = [r for r in records if r['split'] == 'test']
    check('train_test_disjoint', not ({r['frame_index'] for r in train} &
                                      {r['frame_index'] for r in test}))
    check('split_counts_match', len(train) + len(test) == identity['counts']['valid_rgb'] and
          len(train) == identity['counts']['train'] and len(test) == identity['counts']['test'],
          {'train': len(train), 'test': len(test)})
    check('test_rule_mod8', all(r['frame_index'] % 8 == 0 for r in test))
    check('train_rule_mod8', all(r['frame_index'] % 8 != 0 for r in train))
    check('source_ns_strictly_increasing',
          all(b['source_ns'] > a['source_ns'] for a, b in zip(records, records[1:])))
    fixed_idx = [r['frame_index'] for r in records if r.get('fixed40')]
    check('fixed40_count_40', len(fixed_idx) == 40 and len(set(fixed_idx)) == 40)
    check('fixed40_subset_of_test', set(fixed_idx) <= {r['frame_index'] for r in test})
    check('fixed40_manifest_matches_identity',
          [c['frame_index'] for c in fixed['cameras']] == identity['fixed40_frame_indices'])

    # 2. calibration
    K = calib['scaled_K']
    expect = {'fx': 303.89886474609, 'fy': 303.917633066405,
              'cx': 164.39886474609, 'cy': 122.76660919189}
    kdiff = max(abs(K[k] - expect[k]) for k in expect)
    check('K_matches_plan_320x240', kdiff < 1e-6, {'max_abs_diff': kdiff, 'K': K})
    check('image_size_320x240', (K['width'], K['height']) == (320, 240))
    check('scale_exact_half', calib['scale'] == {'sx': 0.5, 'sy': 0.5})
    check('T_lidar_camera_orthonormal',
          calib['T_lidar_camera_orthonormal_maxerr'] < 1e-6 and
          abs(calib['T_lidar_camera_det'] - 1.0) < 1e-6,
          {'maxerr': calib['T_lidar_camera_orthonormal_maxerr'],
           'det': calib['T_lidar_camera_det']})
    check('segment_T_valid', segment['T_valid_sec'] == 140.0 and
          segment['released_source_span_sec'] <= segment['T_valid_sec'] + 1e-6,
          {'released_source_span_sec': segment['released_source_span_sec']})

    # 3. pose orthonormality + projection equality for every fixed-40 camera
    max_rot_err = 0.0
    max_proj_err = 0.0
    for cam in fixed['cameras']:
        w2c = np.asarray(cam['w2c'], dtype=np.float64)
        R = w2c[:3, :3]
        max_rot_err = max(max_rot_err,
                          float(np.abs(R @ R.T - np.eye(3)).max()),
                          abs(float(np.linalg.det(R)) - 1.0))
        lr = np.asarray(cam['w2c'], dtype=np.float32)[:3, :3].T
        lt = np.asarray(cam['w2c'], dtype=np.float32)[:3, 3]
        wvt = torch.tensor(getWorld2View2(lr, lt, np.zeros(3), 1.0)).transpose(0, 1)
        fovx = 2 * math.atan(cam['width'] / (2 * cam['fx']))
        fovy = 2 * math.atan(cam['height'] / (2 * cam['fy']))
        proj = getProjectionMatrix(znear=0.01, zfar=100.0, fovX=fovx, fovY=fovy,
                                   intrinsics=cam).transpose(0, 1)
        inv_w2c = np.linalg.inv(w2c)
        for local in ([0.0, 0.0, 2.0], [0.3, -0.2, 3.0], [-0.5, 0.4, 5.0]):
            cam_xyz = np.asarray([local[0], local[1], local[2], 1.0])
            world = inv_w2c @ cam_xyz
            p_h = torch.tensor([float(world[0]), float(world[1]), float(world[2]), 1.0])
            view = p_h @ wvt
            clip = view @ proj
            ndc = clip[:2] / clip[3]
            pix = ((ndc + 1.0) * torch.tensor([float(cam['width']),
                                               float(cam['height'])]) - 1.0) / 2.0
            u = cam['fx'] * cam_xyz[0] / cam_xyz[2] + cam['cx']
            v = cam['fy'] * cam_xyz[1] / cam_xyz[2] + cam['cy']
            max_proj_err = max(max_proj_err,
                               float(abs(pix[0] - u)), float(abs(pix[1] - v)))
    check('fixed40_pose_se3', max_rot_err < 1e-5, {'max_rot_or_det_err': max_rot_err})
    check('K_projection_matches_pinhole', max_proj_err < 1e-3,
          {'max_pixel_err': max_proj_err, 'cameras': len(fixed['cameras'])})

    # 4. empty detection cache -> native no-box mask
    from scene.gs_a3_dynamic_mask import build_train_mask
    zeros = torch.zeros(3, 240, 320)
    mask, stats = build_train_mask(zeros, zeros, zeros, torch.ones(240, 320),
                                   None, None, [])
    check('empty_cache_uses_no_box_branch',
          stats['mode'] == 'no_box' and int(mask.sum()) == 0,
          {'mode': stats['mode'], 'pixels': int(mask.sum()),
           'total': 240 * 320, 'unmasked_ratio': 1.0})
    cache = _read(os.path.join(args.input_dir, 'empty_detection_cache.json'))
    check('detection_cache_empty', cache.get('detections') == {})

    # 5. scoring equivalence (no metric_record / no implicit SHA)
    a = torch.rand(3, 240, 320)
    b = torch.rand(3, 240, 320)
    rec = score.image_psnr(a, b)
    mse = float(((a.clamp(0, 1) - b.clamp(0, 1)) ** 2).mean())
    check('psnr_formula', abs(rec['psnr'] - (-10 * math.log10(rec['mse']))) < 1e-6,
          {'psnr': rec['psnr'], 'mse': rec['mse']})
    check('psnr_n_elements', rec['n_elements'] == 3 * 240 * 320)
    ssim = score.image_ssim(a, b)
    from utils.loss_utils import ssim as project_ssim
    ref = float(project_ssim(a.unsqueeze(0), b.unsqueeze(0)).item())
    check('ssim_matches_project_loss_utils', abs(ssim - ref) < 1e-12,
          {'ssim': ssim, 'reference': ref})
    rows = [dict(psnr=10.0, ssim=0.5, sse_rgb=10.0, n_elements=100),
            dict(psnr=20.0, ssim=0.6, sse_rgb=20.0, n_elements=100)]
    summ = score.summarize(rows)
    check('aggregate_mean_and_pooled',
          summ['psnr']['mean'] == 15.0 and
          abs(summ['psnr']['pooled'] - (-10 * math.log10(30.0 / 200.0))) < 1e-12,
          {'mean': summ['psnr']['mean'], 'pooled': summ['psnr']['pooled']})

    ok = all(c['ok'] for c in checks)
    payload = {'schema': 'cross-c1-cpu-gate-v1', 'ok': ok,
               'checks': checks, 'failed': [c['name'] for c in checks if not c['ok']]}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w') as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'ok': ok, 'failed': payload['failed'],
                      'checks': len(checks)}, indent=2))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
