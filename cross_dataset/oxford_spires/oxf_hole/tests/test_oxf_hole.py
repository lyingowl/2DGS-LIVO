#!/usr/bin/env python3
"""Analytic unit tests and classification tests for OXF-HOLE CPU rasterizer."""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..'))
if PKG not in sys.path:
    sys.path.insert(0, PKG)

from cpu_rasterizer import render_cpu
from oxf_hole_diagnostics import (
    classify_near_black_pixels,
    classify_shares,
    compute_mask_iou,
    compute_mechanism_verdict,
    distance_stratum,
    summarize_group,
)


def _identity_w2c():
    return np.eye(4, dtype=np.float32)


def _make_surfels(xyz, scales, rotations, opacities, shs=None, sh_degree=3):
    P = len(xyz)
    if shs is None:
        shs = np.zeros((P, 16, 3), dtype=np.float32)
    return {
        'active_sh_degree': sh_degree,
        'max_coeffs': 16,
        'n_gaussians': P,
        'means3D': np.asarray(xyz, dtype=np.float32),
        'scales': np.asarray(scales, dtype=np.float32),
        'rotations': np.asarray(rotations, dtype=np.float32),
        'opacities': np.asarray(opacities, dtype=np.float32),
        'shs': np.asarray(shs, dtype=np.float32),
    }


def test_single_surfel_center_and_gaussian_falloff():
    # Camera at origin looking +Z; W=32, H=32, fx=fy=16, cx=15.0, cy=15.0
    # Surfel at (0, 0, 2.0) projects exactly to pixel (15, 15).
    # Identity rotation: tangent plane is XY plane, scale=(0.5, 0.5).
    # At pixel (15, 15), local (sx, sy) = (0, 0) -> rho3d=0, rho2d=0 -> alpha=min(0.99, opa).
    # At pixel (16, 15), dx_world = (1/16)*2.0 = 0.125m -> sx = 0.125/0.5 = 0.25 -> rho3d=0.0625.
    # rho2d = 2.0 * (1.0^2) = 2.0 -> rho = min(0.0625, 2.0) = 0.0625.
    g = _make_surfels(
        xyz=[[0.0, 0.0, 2.0]],
        scales=[[0.5, 0.5]],
        rotations=[[1.0, 0.0, 0.0, 0.0]],
        opacities=[0.8],
    )
    cols = np.array([[0.4, 0.6, 0.2]], dtype=np.float32)
    res = render_cpu(g, _identity_w2c(), 32, 32, 16.0, 16.0, 15.0, 15.0,
                     bg_color=(0.0, 0.0, 0.0), colors_precomp=cols)
    assert res['n_eff'][15, 15] == 1
    assert abs(res['alpha'][15, 15] - 0.8) < 1e-6
    assert np.allclose(res['rgb'][:, 15, 15], 0.8 * cols[0], atol=1e-6)

    expected_a16 = 0.8 * math.exp(-0.5 * 0.0625)
    assert res['n_eff'][15, 16] == 1
    assert abs(res['alpha'][15, 16] - expected_a16) < 1e-5
    assert np.allclose(res['rgb'][:, 15, 16], expected_a16 * cols[0], atol=1e-5)


def test_front_to_back_occlusion_order_invariant():
    # Two surfels at z=2.0 (front, red, opa=0.6) and z=4.0 (back, blue, opa=0.8).
    # Input order (back first, front second) must yield exact front-to-back compositing!
    g_bf = _make_surfels(
        xyz=[[0.0, 0.0, 4.0], [0.0, 0.0, 2.0]],
        scales=[[1.0, 1.0], [1.0, 1.0]],
        rotations=[[1.0, 0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]],
        opacities=[0.8, 0.6],
    )
    cols_bf = np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0]], dtype=np.float32)
    res_bf = render_cpu(g_bf, _identity_w2c(), 32, 32, 16.0, 16.0, 15.0, 15.0,
                        colors_precomp=cols_bf)

    # Front-to-back analytical expectation:
    # w_front = 0.6, T_after_front = 0.4, w_back = 0.8 * 0.4 = 0.32, T_final = 0.08
    # A = 1 - 0.08 = 0.92; RGB = (0.6, 0.0, 0.32)
    assert res_bf['n_eff'][15, 15] == 2
    assert abs(res_bf['alpha'][15, 15] - 0.92) < 1e-6
    assert np.allclose(res_bf['rgb'][:, 15, 15], [0.6, 0.0, 0.32], atol=1e-6)

    # Reverse input order must match identically
    g_fb = _make_surfels(
        xyz=[[0.0, 0.0, 2.0], [0.0, 0.0, 4.0]],
        scales=[[1.0, 1.0], [1.0, 1.0]],
        rotations=[[1.0, 0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]],
        opacities=[0.6, 0.8],
    )
    cols_fb = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    res_fb = render_cpu(g_fb, _identity_w2c(), 32, 32, 16.0, 16.0, 15.0, 15.0,
                        colors_precomp=cols_fb)
    assert np.allclose(res_bf['rgb'], res_fb['rgb'], atol=1e-7)
    assert np.allclose(res_bf['alpha'], res_fb['alpha'], atol=1e-7)


def test_effective_cutoff_vs_aabb_overlap():
    # A surfel with scale=(0.25, 0.25) at z=2.0 has pixel radius ~ (3*0.25/2)*16 = 6 px.
    # At offset dx=4 px (2.0 sigma), exp(-0.5*4) = 0.1353.
    # If opacity = 0.02, then alpha at dx=4 px is 0.02 * 0.1353 = 0.00271 < 1/255 (0.00392)!
    # Even though pixel (19, 15) is inside the 3-sigma AABB (n_tile == 1), it MUST have n_eff == 0!
    g = _make_surfels(
        xyz=[[0.0, 0.0, 2.0]],
        scales=[[0.25, 0.25]],
        rotations=[[1.0, 0.0, 0.0, 0.0]],
        opacities=[0.02],
    )
    cols = np.array([[1.0, 1.0, 1.0]], dtype=np.float32)
    res = render_cpu(g, _identity_w2c(), 32, 32, 16.0, 16.0, 15.0, 15.0,
                     colors_precomp=cols)
    # Center pixel (15, 15): alpha = 0.02 >= 1/255 -> n_eff == 1
    assert res['n_eff'][15, 15] == 1
    assert abs(res['alpha'][15, 15] - 0.02) < 1e-6
    # Tail pixel (19, 15): inside tile AABB, but alpha < 1/255 -> n_eff == 0, A == 0!
    assert res['n_tile'][15, 19] == 1
    assert res['n_eff'][15, 19] == 0
    assert res['alpha'][15, 19] == 0.0
    assert np.all(res['rgb'][:, 15, 19] == 0.0)


def test_early_termination_transmittance_stop():
    # Stack 3 surfels with opa=0.99 (clamped at 0.99), 0.99, 0.99 at z=2, 3, 4.
    # After 1st: T = 0.01 >= 0.0001 -> blended! w0 = 0.99
    # For 2nd: test_T = 0.01 * (1 - 0.99) = 0.0001 >= 0.0001 -> check exact float32:
    # Let's use opa=0.995 (clamped to 0.99f): 0.01f * (1 - 0.99f) = 0.0001f.
    # Use 0.99 for #1 (T=0.01), 0.991? No, capped at 0.99. Use 0.95 (#1 -> T=0.05),
    # 0.95 (#2 -> T=0.0025), 0.98 (#3 -> test_T = 0.0025 * 0.02 = 0.00005 < 0.0001 -> STOP!).
    # So #3 must NOT be blended!
    g = _make_surfels(
        xyz=[[0.0, 0.0, 2.0], [0.0, 0.0, 3.0], [0.0, 0.0, 4.0]],
        scales=[[1.0, 1.0]] * 3,
        rotations=[[1.0, 0.0, 0.0, 0.0]] * 3,
        opacities=[0.95, 0.95, 0.98],
    )
    cols = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    res = render_cpu(g, _identity_w2c(), 32, 32, 16.0, 16.0, 15.0, 15.0,
                     colors_precomp=cols)
    # #1 (w=0.95), #2 (w=0.05*0.95=0.0475), #3 skipped!
    # T = 0.0025 -> A = 0.9975, RGB = (0.95, 0.0475, 0.0)
    assert abs(res['alpha'][15, 15] - 0.9975) < 1e-6
    assert np.allclose(res['rgb'][:, 15, 15], [0.95, 0.0475, 0.0], atol=1e-6)


def test_near_cull_dual_visible_and_lowpass_filter():
    # 1) z=0.19 <= 0.2 must be culled
    # 2) exact grazing surfel: q=[0.5, 0.5, 0.5, 0.5] gives L2=(1, 0, 0) in exact float32,
    #    so p_view=(0, 0, 2) has cos == 0 -> culled!
    # 3) tiny surfel scale=(1e-4, 1e-4) at z=3.0 still visible via rho2d low-pass filter!
    # 4) back-facing surfel q=[0, 1, 0, 0] (normal=(0,0,-1)) remains visible via DUAL_VISIABLE=1.
    q_grazing = [0.5, 0.5, 0.5, 0.5]
    q_back = [0.0, 1.0, 0.0, 0.0]
    g = _make_surfels(
        xyz=[[0.0, 0.0, 0.19], [0.0, 0.0, 2.0], [0.0, 0.0, 3.0], [0.0, 0.0, 4.0]],
        scales=[[1.0, 1.0], [1.0, 1.0], [1e-4, 1e-4], [1.0, 1.0]],
        rotations=[[1.0, 0.0, 0.0, 0.0], q_grazing, [1.0, 0.0, 0.0, 0.0], q_back],
        opacities=[0.9, 0.9, 0.8, 0.5],
    )
    cols = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0]], dtype=np.float32)
    res = render_cpu(g, _identity_w2c(), 32, 32, 16.0, 16.0, 15.0, 15.0,
                     colors_precomp=cols)
    # #1 and #2 culled; #3 (w=0.8, blue) and #4 (w=0.2*0.5=0.1, yellow) contribute!
    # A = 1 - 0.2*0.5 = 0.9; RGB = (0.1, 0.1, 0.8)
    assert res['n_eff'][15, 15] == 2
    assert abs(res['alpha'][15, 15] - 0.9) < 1e-6
    assert np.allclose(res['rgb'][:, 15, 15], [0.1, 0.1, 0.8], atol=1e-6)


def test_sh_view_direction_and_clamping():
    # Surfel at (0, 0, 2.0), camera at (0, 0, 0) -> dir = (0, 0, 1).
    # SH deg 1: result = SH_C0*sh0 + SH_C1*z*sh2 + 0.5.
    # Choose sh0 = -0.5 / SH_C0 (cancels +0.5), sh2 = [1.0 / SH_C1, -1.0 / SH_C1, 0.0].
    # Then R = 1.0, G = -1.0 -> clamped to 0.0, B = 0.0.
    SH_C0 = 0.28209479177387814
    SH_C1 = 0.4886025119029199
    shs = np.zeros((1, 16, 3), dtype=np.float32)
    shs[0, 0, :] = -0.5 / SH_C0
    shs[0, 2, :] = [1.0 / SH_C1, -1.0 / SH_C1, 0.0]
    g = _make_surfels(
        xyz=[[0.0, 0.0, 2.0]],
        scales=[[1.0, 1.0]],
        rotations=[[1.0, 0.0, 0.0, 0.0]],
        opacities=[0.5],
        shs=shs,
        sh_degree=3,
    )
    res = render_cpu(g, _identity_w2c(), 32, 32, 16.0, 16.0, 15.0, 15.0)
    assert np.allclose(res['rgb'][:, 15, 15], [0.5, 0.0, 0.0], atol=1e-5)


def test_offcenter_principal_point_pixel_center():
    # Match virtual320 intrinsics: W=320, H=240, fx=fy=160, cx=159.5, cy=119.5.
    # Surfel at x_cam = (100 - 159.5)/160 * 4, y_cam = (50 - 119.5)/160 * 4, z_cam = 4
    # must land at integer pixel (100, 50)!
    x_cam = (100.0 - 159.5) / 160.0 * 4.0
    y_cam = (50.0 - 119.5) / 160.0 * 4.0
    g = _make_surfels(
        xyz=[[x_cam, y_cam, 4.0]],
        scales=[[1e-3, 1e-3]],
        rotations=[[1.0, 0.0, 0.0, 0.0]],
        opacities=[0.9],
    )
    cols = np.array([[1.0, 1.0, 1.0]], dtype=np.float32)
    res = render_cpu(g, _identity_w2c(), 320, 240, 160.0, 160.0, 159.5, 119.5,
                     colors_precomp=cols)
    assert res['n_eff'][50, 100] == 1
    assert abs(res['alpha'][50, 100] - 0.9) < 1e-5
    # Neighboring pixel (101, 50): rho2d = 2.0*(1^2) = 2.0 -> alpha = 0.9 * exp(-1) = 0.331
    assert abs(res['alpha'][50, 101] - 0.9 * math.exp(-1.0)) < 1e-4


def test_pixel_classification_and_verdict_rules():
    # Partition of near-black pixels into mutually exclusive a, b, c
    nb = np.array([[True, True, True, False]], dtype=bool)
    n_eff = np.array([[0, 1, 2, 0]], dtype=np.int32)
    alpha = np.array([[0.0, 0.49, 0.50, 0.0]], dtype=np.float32)
    ma, mb, mc = classify_near_black_pixels(nb, n_eff, alpha)
    assert ma.tolist() == [[True, False, False, False]]
    assert mb.tolist() == [[False, True, False, False]]
    assert mc.tolist() == [[False, False, True, False]]

    # Empty union handling
    eu = compute_mask_iou(np.zeros((2, 2), bool), np.zeros((2, 2), bool))
    assert eu['empty_union'] is True and eu['iou'] is None

    # Verdict thresholds
    assert classify_shares(50, 20, 30)['verdict'] == 'coverage-dominated'  # 70%
    assert classify_shares(20, 29, 51)['verdict'] == 'colour-dominated'    # 51%
    assert classify_shares(30, 25, 45)['verdict'] == 'mixed'               # 55% ab, 45% c

    # Blocked gate forces not_measured
    v_blk = compute_mechanism_verdict(False, True, 80, 10, 10, 80, 10, 10)
    assert v_blk['verdict'] == 'not_measured' and v_blk['attributable'] is False
    v_blk2 = compute_mechanism_verdict(True, False, 80, 10, 10, 80, 10, 10)
    assert v_blk2['verdict'] == 'not_measured'

    # Unstable across sensitivity -> mixed/不稳定
    v_unst = compute_mechanism_verdict(True, True, 50, 20, 30, 30, 20, 50)
    assert v_unst['verdict'] == 'mixed/不稳定'

    # Distance strata boundaries & NA for empty group
    assert distance_stratum(1.999) == '<2'
    assert distance_stratum(2.0) == '[2,5)'
    assert distance_stratum(5.0) == '[5,10)'
    assert distance_stratum(10.0) == '>=10'
    assert summarize_group([]) == 'NA'


def main():
    tests = [
        test_single_surfel_center_and_gaussian_falloff,
        test_front_to_back_occlusion_order_invariant,
        test_effective_cutoff_vs_aabb_overlap,
        test_early_termination_transmittance_stop,
        test_near_cull_dual_visible_and_lowpass_filter,
        test_sh_view_direction_and_clamping,
        test_offcenter_principal_point_pixel_center,
        test_pixel_classification_and_verdict_rules,
    ]
    for fn in tests:
        fn()
        print(f'[PASS] {fn.__name__}')
    print(f'All {len(tests)}/{len(tests)} analytic rasterizer tests passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
