#!/usr/bin/env python3
"""GS-P1 CPU acceptance: calibrated principal point through production code.

The production path under test is ``utils.graphics_utils.getProjectionMatrix``
plus the Camera/loader wiring.  The oracle is an independent pinhole projection
``u = fx * X / Z + cx``; the CUDA pixel convention is reproduced from the real
kernel source (``ndc2Pix`` in auxiliary.h and ``compute_transmat`` in
forward.cu), not from the production Python matrix formula.

One command:
    /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_gs_projection_p1.py

No CUDA kernel is launched here except that the Camera constructors are replaced
by recording stubs for the wiring checks (the real Camera hardcodes .cuda()).
"""

import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils.graphics_utils import (  # noqa: E402
    getProjectionMatrix, getWorld2View2, fov2focal)

OUT_DIR = ROOT / 'output' / 's6' / 'gs_projection_p1'

# Calibration from config/pinhole_m3dgr.yaml at the actual 320x240 input.
CAL = dict(fx=607.79772949218, fy=607.83526613281,
           cx=328.79772949218, cy=245.53321838378, width=640, height=480)
SCALE = 0.5
ACTUAL = dict(fx=CAL['fx'] * SCALE, fy=CAL['fy'] * SCALE,
              cx=CAL['cx'] * SCALE, cy=CAL['cy'] * SCALE,
              width=320, height=240)
ZNEAR, ZFAR = 0.01, 100.0

# Pre-change (no-intrinsics) matrix for ACTUAL FoVs, pinned as a regression
# constant.  It was produced by the baseline copy saved in
# output/s6/gs_projection_p1/baseline/files/utils/graphics_utils.py.
OLD_API_GOLDEN = [
    [1.8993679285049438, 0.0, 0.0, 0.0],
    [0.0, 2.532646894454956, 0.0, 0.0],
    [0.0, 0.0, 1.000100016593933, -0.010001000016927719],
    [0.0, 0.0, 1.0, 0.0],
]

RESULTS = {'checks': [], 'cases': []}


def check(name, condition, detail=None):
    if not condition:
        raise AssertionError('%s failed: %r' % (name, detail))
    RESULTS['checks'].append({'name': name, 'ok': True,
                              'detail': detail})


def fovs(k):
    return (2.0 * math.atan(k['width'] / (2.0 * k['fx'])),
            2.0 * math.atan(k['height'] / (2.0 * k['fy'])))


def stored_full_proj(P, world_view):
    """Build full_proj_transform exactly like scene.cameras.Camera."""
    wvt = torch.tensor(world_view, dtype=torch.float32).transpose(0, 1)
    proj = P.float().transpose(0, 1)
    return (wvt.unsqueeze(0).bmm(proj.unsqueeze(0))).squeeze(0)


def cuda_pixels(full_proj, world_pts, width, height):
    """Reproduce transformPoint4x4 + ndc2Pix from the CUDA kernels.

    ``full_proj`` is the stored tensor (row-major); the kernel reads
    matrix[0], matrix[4], ... , which is its first column.
    """
    m = full_proj.reshape(-1)
    out = []
    for X, Y, Z in np.asarray(world_pts, dtype=np.float32).reshape(-1, 3):
        x = m[0] * X + m[4] * Y + m[8] * Z + m[12]
        y = m[1] * X + m[5] * Y + m[9] * Z + m[13]
        w = m[3] * X + m[7] * Y + m[11] * Z + m[15]
        ndc_x, ndc_y = float(x / w), float(y / w)
        out.append((((ndc_x + 1.0) * width - 1.0) * 0.5,
                    ((ndc_y + 1.0) * height - 1.0) * 0.5))
    return np.asarray(out)


def cuda_transmat_center(full_proj, world_pts, width, height, basis=None,
                         scale=0.02):
    """Reproduce compute_transmat + compute_aabb for the disk centre.

    ``ndc2pix`` is copied verbatim from forward.cu:
        mat3x4(vec4(W/2, 0, 0, (W-1)/2),
               vec4(0, H/2, 0, (H-1)/2),
               vec4(0, 0, 0, 1))
    which is the 4x3 matrix N below.  ``world2ndc`` is built from the stored
    full_proj tensor by the same 16-scalar column-major constructor.
    ``basis`` is the surfel's two tangent axes in world space (Camera R
    columns for a fronto-parallel disk).
    """
    stored = np.asarray(full_proj, dtype=np.float64)
    N = np.array([[width / 2.0, 0.0, 0.0],
                  [0.0, height / 2.0, 0.0],
                  [0.0, 0.0, 0.0],
                  [(width - 1.0) / 2.0, (height - 1.0) / 2.0, 1.0]],
                 dtype=np.float64)
    if basis is None:
        basis = np.eye(3, dtype=np.float64)[:, :2]
    basis = np.asarray(basis, dtype=np.float64)
    out = []
    cutoff = 3.0
    t = np.array([cutoff * cutoff, cutoff * cutoff, -1.0])
    for p in np.asarray(world_pts, dtype=np.float64).reshape(-1, 3):
        M = np.zeros((4, 3), dtype=np.float64)
        M[:3, 0] = basis[:, 0] * scale
        M[:3, 1] = basis[:, 1] * scale
        M[:3, 2] = p
        M[3, 2] = 1.0
        T = M.T @ stored @ N
        d = float(np.dot(t, T[:, 2] * T[:, 2]))
        f = t / d
        out.append((float(np.dot(f, T[:, 0] * T[:, 2])),
                    float(np.dot(f, T[:, 1] * T[:, 2]))))
    return np.asarray(out)


def oracle_pixels(world_pts, world_view, k):
    pts = np.asarray(world_pts, dtype=np.float64).reshape(-1, 3)
    R = world_view[:3, :3].astype(np.float64)
    t = world_view[:3, 3].astype(np.float64)
    cam = pts @ R.T + t
    z = cam[:, 2]
    return np.stack((k['fx'] * cam[:, 0] / z + k['cx'],
                     k['fy'] * cam[:, 1] / z + k['cy']), axis=1), cam


def compare_case(name, k, world_pts, R=None, t=None, tol=1e-3):
    R = np.eye(3) if R is None else np.asarray(R, dtype=np.float64)
    t = np.zeros(3) if t is None else np.asarray(t, dtype=np.float64)
    fovx, fovy = fovs(k)
    P = getProjectionMatrix(ZNEAR, ZFAR, fovx, fovy, intrinsics=k)
    w2v = getWorld2View2(R.astype(np.float32), t.astype(np.float32))
    full = stored_full_proj(P, w2v)
    kernel = cuda_pixels(full, world_pts, int(k['width']), int(k['height']))
    transmat = cuda_transmat_center(full, world_pts, int(k['width']), int(k['height']),
                                    basis=R[:, :2])
    oracle, cam = oracle_pixels(world_pts, w2v, k)
    err_kernel = np.abs(kernel - oracle)
    err_transmat = np.abs(transmat - oracle)
    check(name + '_kernel_finite', bool(np.isfinite(kernel).all()), kernel.tolist())
    check(name + '_positive_depth', bool((cam[:, 2] > 0).all()), cam[:, 2].tolist())
    check(name + '_kernel_le_1e-3', float(err_kernel.max()) <= tol,
          {'max_abs_px': float(err_kernel.max()), 'oracle': oracle.tolist()})
    check(name + '_transmat_le_1e-3', float(err_transmat.max()) <= tol,
          {'max_abs_px': float(err_transmat.max())})
    RESULTS['cases'].append({
        'name': name, 'width': int(k['width']), 'height': int(k['height']),
        'fx': k['fx'], 'fy': k['fy'], 'cx': k['cx'], 'cy': k['cy'],
        'world_points': np.asarray(world_pts, dtype=float).tolist(),
        'oracle_px': oracle.tolist(), 'kernel_px': kernel.tolist(),
        'transmat_px': transmat.tolist(),
        'max_abs_px_kernel': float(err_kernel.max()),
        'max_abs_px_transmat': float(err_transmat.max()),
    })
    return P, full


# ---------------------------------------------------------------------------
# 1. Geometry: actual 320x240, both offset directions, non-square, depths.
# ---------------------------------------------------------------------------
def geometry_checks():
    # Actual config: cx is left of 320/2? no: 164.40 > 159.5 (right/low).
    pts = [(0.0, 0.0, d) for d in (0.4, 1.0, 3.0, 12.0, 60.0)]
    pts += [(0.10, 0.05, 2.0), (-0.07, 0.03, 1.3),
            (0.22, -0.11, 5.0), (-0.18, -0.09, 0.7)]
    compare_case('actual_320x240_offsets_positive', ACTUAL, pts)

    # Opposite-direction principal point on the same actual size.
    k_left_up = dict(ACTUAL, cx=151.25, cy=112.75)
    compare_case('actual_320x240_offsets_negative', k_left_up, pts)

    # Non-square image, cx left of centre and cy below centre.
    k_nonsquare = dict(fx=380.5, fy=370.25, cx=180.25, cy=160.75,
                       width=400, height=300)
    pts2 = [(0.0, 0.0, 0.5), (0.0, 0.0, 7.0),
            (0.15, -0.08, 1.0), (-0.3, 0.12, 4.0), (0.6, 0.4, 10.0)]
    compare_case('nonsquare_400x300', k_nonsquare, pts2)

    # Full non-trivial R/T (world -> camera oracle uses the same production
    # getWorld2View2, the pixel oracle remains the independent pinhole).
    ang = math.radians(27.0)
    Ry = np.array([[math.cos(ang), 0.0, math.sin(ang)],
                   [0.0, 1.0, 0.0],
                   [-math.sin(ang), 0.0, math.cos(ang)]])
    ang2 = math.radians(-11.0)
    Rx = np.array([[1.0, 0.0, 0.0],
                   [0.0, math.cos(ang2), -math.sin(ang2)],
                   [0.0, math.sin(ang2), math.cos(ang2)]])
    R_c2w = Rx @ Ry
    t_w2c = np.array([0.20, -0.10, 0.40])
    # Camera stores R = c2w; getWorld2View2 writes R^T as the w2c rotation.
    R = R_c2w
    world = [(0.1, -0.05, 2.1), (-0.2, 0.1, 3.0), (0.35, 0.2, 1.4)]
    compare_case('full_RT_320x240', ACTUAL, world, R=R, t=t_w2c)

    # Sign / transpose discrimination: a transposed/stale matrix must not pass.
    fovx, fovy = fovs(ACTUAL)
    P = getProjectionMatrix(ZNEAR, ZFAR, fovx, fovy, intrinsics=ACTUAL)
    w2v = np.eye(4, dtype=np.float32)
    full = stored_full_proj(P, w2v)
    off_axis = [(0.1, 0.05, 2.0), (0.22, -0.11, 5.0)]
    good = cuda_pixels(full, off_axis, 320, 240)
    bad = cuda_pixels(full.transpose(0, 1).contiguous(), off_axis, 320, 240)
    err = np.abs(good - bad).max()
    check('transpose_discriminates', float(err) > 1.0, {'max_abs_px': float(err)})

    # Monotonic sign: +X -> larger pixel x, +Y -> larger pixel y.
    base = cuda_pixels(full, [(0.0, 0.0, 2.0)], 320, 240)[0]
    plus_x = cuda_pixels(full, [(0.1, 0.0, 2.0)], 320, 240)[0]
    plus_y = cuda_pixels(full, [(0.0, 0.1, 2.0)], 320, 240)[0]
    check('sign_x_increases_right', plus_x[0] > base[0] + 1.0,
          {'base': base.tolist(), 'plus_x': plus_x.tolist()})
    check('sign_y_increases_down', plus_y[1] > base[1] + 1.0,
          {'base': base.tolist(), 'plus_y': plus_y.tolist()})

    # Half-pixel convention: the *old* symmetric API puts the optical axis at
    # (W-1)/2, not W/2, because ndc2Pix has the -1/2 term.
    for W, H in ((320, 240), (400, 300), (641, 481)):
        fx = float(W) / 2.0 / math.tan(math.radians(30.0))
        fy = float(H) / 2.0 / math.tan(math.radians(25.0))
        P_old = getProjectionMatrix(ZNEAR, ZFAR,
                                    2 * math.atan(W / (2 * fx)),
                                    2 * math.atan(H / (2 * fy)))
        full_old = stored_full_proj(P_old, np.eye(4, dtype=np.float32))
        axis = cuda_pixels(full_old, [(0.0, 0.0, 2.0)], W, H)[0]
        check('halfpixel_%dx%d' % (W, H),
              abs(axis[0] - (W - 1) / 2.0) <= 1e-3
              and abs(axis[1] - (H - 1) / 2.0) <= 1e-3,
              {'axis': axis.tolist(), 'expected': [(W - 1) / 2.0, (H - 1) / 2.0]})
        check('not_W_over_2_%dx%d' % (W, H),
              abs(axis[0] - W / 2.0) > 0.49,
              {'axis_x': float(axis[0]), 'W_over_2': W / 2.0})


# ---------------------------------------------------------------------------
# 2. Old no-intrinsics API must stay numerically unchanged.
# ---------------------------------------------------------------------------
def compatibility_checks():
    fovx, fovy = fovs(ACTUAL)
    P_old = getProjectionMatrix(ZNEAR, ZFAR, fovx, fovy)
    check('old_api_golden_equal',
          torch.equal(P_old, torch.tensor(OLD_API_GOLDEN, dtype=P_old.dtype)),
          {'got': P_old.tolist(), 'expected': OLD_API_GOLDEN})

    # Independent symmetric-FoV formula (not a copy of the new branch).
    fx = fov2focal(fovx, ACTUAL['width'])
    fy = fov2focal(fovy, ACTUAL['height'])
    expected = torch.zeros(4, 4)
    expected[0, 0] = 1.0 / math.tan(fovx / 2.0)
    expected[1, 1] = 1.0 / math.tan(fovy / 2.0)
    expected[2, 2] = ZFAR / (ZFAR - ZNEAR)
    expected[2, 3] = -(ZFAR * ZNEAR) / (ZFAR - ZNEAR)
    expected[3, 2] = 1.0
    check('old_api_independent_formula',
          bool(torch.allclose(P_old, expected, atol=1e-6, rtol=0.0)),
          {'max_abs': float((P_old - expected).abs().max())})
    check('old_api_zero_principal_offset',
          float(P_old[0, 2]) == 0.0 and float(P_old[1, 2]) == 0.0)
    check('old_api_focal_unchanged',
          abs(float(P_old[0, 0]) * ACTUAL['width'] / 2.0 - fx) < 1e-3
          and abs(float(P_old[1, 1]) * ACTUAL['height'] / 2.0 - fy) < 1e-3)

    # Explicit intrinsics must equal the same calibration through the
    # production entry point; a 6-sequence must be accepted too.
    seq = (ACTUAL['fx'], ACTUAL['fy'], ACTUAL['cx'], ACTUAL['cy'],
           ACTUAL['width'], ACTUAL['height'])
    P_map = getProjectionMatrix(ZNEAR, ZFAR, fovx, fovy, intrinsics=ACTUAL)
    P_seq = getProjectionMatrix(ZNEAR, ZFAR, fovx, fovy, intrinsics=seq)
    check('intrinsics_map_equals_sequence', torch.equal(P_map, P_seq))
    check('focal_matches_calibration',
          abs(float(P_map[0, 0]) * ACTUAL['width'] / 2.0 - ACTUAL['fx']) < 1e-3
          and abs(float(P_map[1, 1]) * ACTUAL['height'] / 2.0 - ACTUAL['fy']) < 1e-3)
    check('principal_offset_matches_calibration',
          abs(float(P_map[0, 2]) - (2 * ACTUAL['cx'] + 1 - ACTUAL['width']) / ACTUAL['width']) < 1e-9
          and abs(float(P_map[1, 2]) - (2 * ACTUAL['cy'] + 1 - ACTUAL['height']) / ACTUAL['height']) < 1e-9)

    # Same composition as utils/point_utils.depths_to_points and
    # utils/mesh_utils.to_cam_open3d: projection_matrix @ ndc2pix recovers K.
    # The (S-1)/2 offset is the CUDA convention; S/2 gives a +0.5 px error.
    for name, k in (('actual', ACTUAL),
                    ('nonsquare', dict(fx=380.5, fy=370.25, cx=180.25,
                                       cy=160.75, width=400, height=300))):
        fovx_k, fovy_k = fovs(k)
        P = getProjectionMatrix(ZNEAR, ZFAR, fovx_k, fovy_k, intrinsics=k)
        Wk, Hk = int(k['width']), int(k['height'])
        for off_name, ox, oy in (('cuda_S_minus_1', (Wk - 1) / 2.0, (Hk - 1) / 2.0),
                                 ('legacy_S_over_2', Wk / 2.0, Hk / 2.0)):
            N = torch.tensor([[Wk / 2, 0, 0, ox],
                              [0, Hk / 2, 0, oy],
                              [0, 0, 0, 1]], dtype=torch.float32).T
            K = (P.float().transpose(0, 1) @ N)[:3, :3].T
            got = (float(K[0, 0]), float(K[1, 1]),
                   float(K[0, 2]), float(K[1, 2]))
            want = (k['fx'], k['fy'], k['cx'], k['cy'])
            if off_name == 'cuda_S_minus_1':
                check('backprojection_K_%s' % name,
                      max(abs(a - b) for a, b in zip(got, want)) <= 1e-3,
                      {'got': got, 'want': want})
            else:
                check('legacy_S_over_2_is_shifted_%s' % name,
                      abs(got[2] - (k['cx'] + 0.5)) <= 1e-3
                      and abs(got[3] - (k['cy'] + 0.5)) <= 1e-3,
                      {'got': got, 'shifted_from': want})


# ---------------------------------------------------------------------------
# 3. Wiring: online provider, fixed-40 eval, offline COLMAP loader.
# ---------------------------------------------------------------------------
class _CameraRecorder:
    last = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        _CameraRecorder.last = self


def _make_png(path, width, height):
    Image.fromarray(np.zeros((height, width, 3), dtype=np.uint8), 'RGB').save(path)


def wiring_checks(tmpdir):
    # Online train_slam / CameraProvider path.
    import scene as scene_pkg
    original_scene_camera = scene_pkg.Camera
    try:
        scene_pkg.Camera = _CameraRecorder
        kf = {
            'image': np.zeros((240, 320, 3), dtype=np.uint8),
            'pose': np.eye(4, dtype=np.float32),
            'ts': 1.0,
        }
        scene_pkg._keyframe_to_camera(kf, 0, CAL['fx'], CAL['fy'],
                                      CAL['cx'], CAL['cy'],
                                      CAL['width'], CAL['height'])
        online = _CameraRecorder.last.kwargs['intrinsics']
    finally:
        scene_pkg.Camera = original_scene_camera
    check('online_passes_intrinsics', online is not None, online)
    check('online_single_scale_cx',
          abs(online['cx'] - ACTUAL['cx']) <= 1e-9,
          {'got': online['cx'], 'expected': ACTUAL['cx'],
           'double_scaled': ACTUAL['cx'] / 2.0})
    check('online_output_size', (online['width'], online['height']) == (320, 240),
          {'width': online['width'], 'height': online['height']})
    P_online = getProjectionMatrix(
        ZNEAR, ZFAR, fovs(online)[0], fovs(online)[1], intrinsics=online)
    axis = cuda_pixels(stored_full_proj(P_online, np.eye(4, dtype=np.float32)),
                       [(0.0, 0.0, 2.0)], 320, 240)[0]
    check('online_axis_at_scaled_cx',
          abs(axis[0] - ACTUAL['cx']) <= 1e-3 and abs(axis[1] - ACTUAL['cy']) <= 1e-3,
          {'axis': axis.tolist()})

    # Fixed-40 terminal evaluation path.
    from utils import terminal_eval
    from utils import camera_utils
    original_utils_camera = camera_utils.Camera
    img_path = Path(tmpdir) / 'f40.png'
    _make_png(img_path, 320, 240)
    manifest = {'cameras': [{
        '_image_path': str(img_path), 'height': 240, 'width': 320,
        'fx': ACTUAL['fx'], 'fy': ACTUAL['fy'],
        'cx': ACTUAL['cx'], 'cy': ACTUAL['cy'],
        'w2c': np.eye(4).tolist(), 'image_md5': 'a' * 32,
        'rgb_record_index': 3, 'odom_record_index': 4,
        'header_time_sec': 1.0, 'odom_header_time_sec': 1.0,
    }]}
    try:
        camera_utils.Camera = _CameraRecorder
        terminal_eval.build_cameras(manifest, device='cpu')
        fixed40 = _CameraRecorder.last.kwargs['intrinsics']
    finally:
        camera_utils.Camera = original_utils_camera
    check('fixed40_passes_intrinsics', fixed40 is not None, fixed40)
    check('fixed40_exact_cx_cy',
          abs(fixed40['cx'] - ACTUAL['cx']) <= 1e-9
          and abs(fixed40['cy'] - ACTUAL['cy']) <= 1e-9,
          {'cx': fixed40['cx'], 'cy': fixed40['cy']})
    check('fixed40_output_size',
          (fixed40['width'], fixed40['height']) == (320, 240))

    # Offline COLMAP CameraInfo -> loadCam, resized by exactly one ratio.
    from scene.dataset_readers import CameraInfo
    from utils.camera_utils import loadCam
    from types import SimpleNamespace
    src = Path(tmpdir) / 'src.png'
    _make_png(src, CAL['width'], CAL['height'])
    cam_info = CameraInfo(
        uid=7, R=np.eye(3, dtype=np.float32), T=np.zeros(3, dtype=np.float32),
        FovY=fovs(CAL)[1], FovX=fovs(CAL)[0], image=Image.open(src),
        image_path=str(src), image_name='src', width=CAL['width'],
        height=CAL['height'], cx=CAL['cx'], cy=CAL['cy'])
    offline_sx = 32.0 / float(CAL['width'])
    offline_sy = 24.0 / float(CAL['height'])
    try:
        camera_utils.Camera = _CameraRecorder
        loadCam(SimpleNamespace(resolution=32, data_device='cpu'), 0, cam_info, 1.0)
        offline = _CameraRecorder.last.kwargs['intrinsics']
    finally:
        camera_utils.Camera = original_utils_camera
    check('offline_passes_intrinsics', offline is not None, offline)
    check('offline_resize_single_scale',
          (offline['width'], offline['height']) == (32, 24)
          and abs(offline['cx'] - CAL['cx'] * offline_sx) <= 1e-9
          and abs(offline['cy'] - CAL['cy'] * offline_sy) <= 1e-9,
          {'width': offline['width'], 'height': offline['height'],
           'cx': offline['cx'], 'expected_cx': CAL['cx'] * offline_sx,
           'double_scaled_cx': CAL['cx'] * offline_sx * offline_sx})
    check('offline_focal_scaled',
          abs(offline['fx'] - CAL['fx'] * offline_sx) <= 1e-6
          and abs(offline['fy'] - CAL['fy'] * offline_sy) <= 1e-6,
          {'fx': offline['fx'], 'fy': offline['fy']})

    # A CameraInfo without a principal point keeps the legacy no-intrinsics API.
    cam_info_legacy = cam_info._replace(cx=None, cy=None)
    try:
        camera_utils.Camera = _CameraRecorder
        loadCam(SimpleNamespace(resolution=32, data_device='cpu'), 0, cam_info_legacy, 1.0)
        legacy = _CameraRecorder.last.kwargs['intrinsics']
    finally:
        camera_utils.Camera = original_utils_camera
    check('offline_legacy_no_principal_stays_symmetric', legacy is None, legacy)


def main():
    torch.manual_seed(0)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmpdir = tempfile.mkdtemp(prefix='gs_projection_p1_', dir='/tmp/opencode')
    try:
        geometry_checks()
        compatibility_checks()
        wiring_checks(tmpdir)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    RESULTS['status'] = 'PASS'
    RESULTS['check_count'] = len(RESULTS['checks'])
    RESULTS['max_abs_px'] = max(
        max(c['max_abs_px_kernel'], c['max_abs_px_transmat'])
        for c in RESULTS['cases'])
    RESULTS['calibration'] = CAL
    RESULTS['actual_320x240'] = ACTUAL
    RESULTS['old_api_golden'] = OLD_API_GOLDEN
    (OUT_DIR / 'cpu_results.json').write_text(json.dumps(RESULTS, indent=2))
    print('GS-P1 CPU projection acceptance PASS: %d checks, max |err| = %.3e px'
          % (RESULTS['check_count'], RESULTS['max_abs_px']))
    print('saved', OUT_DIR / 'cpu_results.json')


if __name__ == '__main__':
    main()
