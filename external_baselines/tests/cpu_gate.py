#!/usr/bin/env python3
"""EXT-G1 CPU validation gate (plan section 25, G1-1).

Checks, in order:
1. exported identities/split: 2,429 train, 40 fixed40 excluded, all test
   excluded, no implicit every-8 or test.txt split;
2. pose matrix / camera-centre roundtrip through the target official reader;
3. positive depth and centre/edge reprojection against the original full K;
4. 200k initial xyz/colour count, order and float tolerance;
5. thin-scorer equivalence to the frozen OFF-Q1 scoring functions (<1e-6).

Run inside the isolated official environment.  The scoring equivalence is
executed as a subprocess so project ``utils`` and official ``utils`` never
collide.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import contextlib
import io
from pathlib import Path

import numpy as np

from external_baselines import common

OFFICIAL = str(common.OFFICIAL_REPO)
if OFFICIAL not in sys.path:
    sys.path.insert(0, OFFICIAL)

from scene.colmap_loader import read_extrinsics_text, read_intrinsics_text, qvec2rotmat  # noqa: E402
from scene.dataset_readers import sceneLoadTypeCallbacks  # noqa: E402
from utils.graphics_utils import getProjectionMatrix, getWorld2View2  # noqa: E402
from utils.camera_utils import loadCam  # noqa: E402

DATASET = common.DATASET_ROOT
SPARSE = DATASET / 'sparse' / '0'
TOL_POSE = 1e-5  # source w2c rotations are float32-derived (orthonormality ~1e-6)
TOL_PIX = 1e-4
TOL_POINT = 1e-6


def check(name, passed, **payload):
    return dict(name=name, pass_=bool(passed), **payload)


def main(argv=None):
    checks = []
    train = common.train_manifest()
    fixed = common.fixed40_manifest()
    fit = common.fit40_manifest()
    excluded = common.excluded_identities()
    K = common.K

    image_dir = DATASET / 'images'
    dataset_names = sorted(p.name for p in image_dir.glob('*.png'))
    train_names = sorted(Path(e['image_path']).name for e in train)
    checks.append(check('dataset_image_count', len(dataset_names) == 2429,
                        value=len(dataset_names)))
    checks.append(check('dataset_names_equal_train_manifest', dataset_names == train_names))
    checks.append(check('no_test_txt', not (SPARSE / 'test.txt').exists()))
    fixed_names = {Path(e['image_path']).name for e in fixed}
    fit_names = {Path(e['image_path']).name for e in fit}
    checks.append(check('fixed40_not_in_dataset', not (fixed_names & set(dataset_names))))
    checks.append(check('fit40_subset_of_dataset', fit_names <= set(dataset_names)))
    test_md5 = set(excluded['test_under_140_image_md5'])
    train_md5 = {e['image_md5'] for e in train}
    checks.append(check('all_test_excluded_from_train', not (test_md5 & train_md5),
                        test_under_140=len(test_md5)))
    checks.append(check('fixed40_disjoint_from_train',
                        not ({e['image_md5'] for e in fixed} & train_md5)))
    checks.append(check('fit40_subset_of_train',
                        {e['image_md5'] for e in fit} <= train_md5))

    # ---- target official reader -------------------------------------------
    with contextlib.redirect_stdout(io.StringIO()):
        info = sceneLoadTypeCallbacks['Colmap'](str(DATASET), 'images', '', False, False)
    reader_names = sorted(c.image_name for c in info.train_cameras)
    checks.append(check('official_reader_train_count', len(info.train_cameras) == 2429,
                        value=len(info.train_cameras)))
    checks.append(check('official_reader_test_count', len(info.test_cameras) == 0,
                        value=len(info.test_cameras)))
    checks.append(check('official_reader_names_equal_manifest',
                        reader_names == train_names))
    checks.append(check('official_reader_no_fixed40',
                        not (fixed_names & set(reader_names))))

    # ---- pose roundtrip through official colmap loader --------------------
    extr = read_extrinsics_text(str(SPARSE / 'images.txt'))
    intr = read_intrinsics_text(str(SPARSE / 'cameras.txt'))
    by_name = {e.name: e for e in extr.values()}
    max_R = max_t = max_C = max_caminfo = 0.0
    for entry in train:
        name = Path(entry['image_path']).name
        e = by_name[name]
        R_w2c = qvec2rotmat(e.qvec)
        t = np.asarray(e.tvec)
        w2c = np.asarray(entry['w2c'], dtype=np.float64)
        max_R = max(max_R, float(np.max(np.abs(R_w2c - w2c[:3, :3]))))
        max_t = max(max_t, float(np.max(np.abs(t - w2c[:3, 3]))))
        C_manifest = common.camera_center_from_w2c(w2c)
        C_parsed = -R_w2c.T @ t
        max_C = max(max_C, float(np.max(np.abs(C_manifest - C_parsed))))
        cam_info = next(c for c in info.train_cameras if c.image_name == name)
        w2c_info = getWorld2View2(cam_info.R, cam_info.T)
        max_caminfo = max(max_caminfo, float(np.max(np.abs(w2c_info - w2c))))
    checks.append(check('pose_R_roundtrip', max_R < TOL_POSE, max_abs=max_R))
    checks.append(check('pose_t_roundtrip', max_t < TOL_POSE, max_abs=max_t))
    checks.append(check('camera_center_roundtrip', max_C < TOL_POSE, max_abs=max_C))
    checks.append(check('reader_w2c_roundtrip', max_caminfo < TOL_POSE, max_abs=max_caminfo))

    # camera 1 intrinsics
    cam1 = intr[1]
    checks.append(check('colmap_camera_is_pinhole', cam1.model == 'PINHOLE'))
    K_exported = [float(cam1.params[0]), float(cam1.params[1]),
                  float(cam1.params[2]), float(cam1.params[3])]
    checks.append(check('colmap_K_preserved',
                        K_exported == [K['fx'], K['fy'], K['cx'], K['cy']],
                        value=K_exported))
    checks.append(check('reader_intrinsics_preserved',
                        info.train_cameras[0].intrinsics == K,
                        value=info.train_cameras[0].intrinsics))

    # ---- reprojection: analytic vs full-K matrix vs official torch -------
    P_np = common.projection_matrix_np(0.01, 100.0, K)
    import torch
    P_torch = getProjectionMatrix(0.01, 100.0,
                                  common.focal2fov(K['fx'], K['width']),
                                  common.focal2fov(K['fy'], K['height']),
                                  intrinsics=K).numpy().astype(np.float64)
    matrix_delta = float(np.max(np.abs(P_np - P_torch)))
    checks.append(check('official_projection_matrix_matches_full_K',
                        matrix_delta < 1e-6, max_abs=matrix_delta))

    pixels = [(0.0, 0.0), (319.0, 0.0), (0.0, 239.0), (319.0, 239.0),
              (K['cx'], K['cy']), (160.0, 120.0), (1.0, 120.0), (318.0, 120.0)]
    depths = [0.5, 1.0, 2.5, 5.0, 50.0]
    pts = []
    expected = []
    for Z in depths:
        for u, v in pixels:
            pts.append([(u - K['cx']) * Z / K['fx'],
                        (v - K['cy']) * Z / K['fy'], Z])
            expected.append([u, v])
    proj, depth_ndc = common.project_camera_point(P_np, np.asarray(pts),
                                                  K['width'], K['height'])
    reproj = float(np.max(np.linalg.norm(proj - np.asarray(expected), axis=1)))
    checks.append(check('centre_edge_reprojection', reproj < TOL_PIX, max_px=reproj))
    checks.append(check('reprojection_positive_depth',
                        bool(np.all(depth_ndc > 0.0))))

    # Full Camera path (GPU projection matrix) for one real camera.
    class Args:
        resolution = -1
        data_device = 'cpu'
        train_test_exp = False
    cam_info = next(c for c in info.train_cameras if c.image_name == train_names[0])
    cam = loadCam(Args(), 0, cam_info, 1.0, False, False)
    cam_P = cam.projection_matrix.detach().cpu().numpy().T.astype(np.float64)
    cam_delta = float(np.max(np.abs(cam_P - P_np)))
    checks.append(check('camera_projection_matrix_full_K', cam_delta < 1e-6,
                        max_abs=cam_delta))
    checks.append(check('camera_intrinsics_attribute', cam.intrinsics == K))
    del cam
    torch.cuda.empty_cache()

    # ---- positive depth over visible point samples ------------------------
    npz = np.load(SPARSE / 'init_points.npz')
    xyz = np.asarray(npz['xyz'], dtype=np.float64)
    colors = np.asarray(npz['colors'], dtype=np.float64)
    sample_idx = np.linspace(0, xyz.shape[0] - 1, 2000).astype(np.int64)
    pts_sample = xyz[sample_idx]
    positive_fractions = []
    for entry in train[::50]:
        w2c = np.asarray(entry['w2c'], dtype=np.float64)
        cam_xyz = pts_sample @ w2c[:3, :3].T + w2c[:3, 3]
        positive_fractions.append(float((cam_xyz[:, 2] > 0).mean()))
    checks.append(check('visible_points_positive_depth',
                        min(positive_fractions) > 0.0,
                        min_fraction=min(positive_fractions),
                        max_fraction=max(positive_fractions)))

    # ---- 200k initial points ---------------------------------------------
    pcd = info.point_cloud
    count_ok = pcd.points.shape == (200000, 3) and pcd.colors.shape == (200000, 3)
    xyz_delta = float(np.max(np.abs(np.asarray(pcd.points) - xyz))) if count_ok else float('inf')
    col_delta = float(np.max(np.abs(np.asarray(pcd.colors) - colors))) if count_ok else float('inf')
    checks.append(check('initial_points_count', count_ok,
                        points=int(pcd.points.shape[0])))
    checks.append(check('initial_points_xyz_order_and_float',
                        xyz_delta < TOL_POINT, max_abs=xyz_delta))
    checks.append(check('initial_points_colour_order_and_float',
                        col_delta < TOL_POINT, max_abs=col_delta))
    checks.append(check('initial_points_colour_range',
                        float(colors.min()) >= 0.0 and float(colors.max()) <= 1.0,
                        min=float(colors.min()), max=float(colors.max())))

    # ---- scoring equivalence subprocess ----------------------------------
    env = os.environ.copy()
    env['PYTHONPATH'] = str(common.ROOT) + os.pathsep + env.get('PYTHONPATH', '')
    proc = subprocess.run([sys.executable, '-m',
                           'external_baselines.tests.score_equivalence'],
                          cwd=str(common.ROOT), env=env,
                          capture_output=True, text=True)
    score_json = common.EXT_ROOT / 'cpu_gate' / 'score_equivalence.json'
    score_ok = proc.returncode == 0 and score_json.is_file()
    score_payload = common.load_json(score_json) if score_json.is_file() else {}
    checks.append(check('score_equivalence', score_ok,
                        max_abs=score_payload.get('per_image_max_abs'),
                        stderr=proc.stderr[-2000:] if proc.stderr else ''))

    passed = all(c['pass_'] for c in checks)
    result = {
        'schema': 'ext-g1-cpu-gate-v1',
        'dataset': str(DATASET),
        'official_repo': OFFICIAL,
        'tolerances': {'pose': TOL_POSE, 'pixel': TOL_PIX, 'point': TOL_POINT,
                       'score': 1e-6},
        'checks': checks,
        'passed': passed,
        'n_checks': len(checks),
        'n_passed': sum(1 for c in checks if c['pass_']),
    }
    common.write_json(common.EXT_ROOT / 'cpu_gate' / 'cpu_gate.json', result)
    print(json.dumps({'passed': passed,
                      'n_passed': result['n_passed'],
                      'n_checks': result['n_checks'],
                      'failed': [c['name'] for c in checks if not c['pass_']]},
                     indent=2))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
