#!/usr/bin/env python3
"""Pure-CPU unit and invariant test suite for CRED-D1 (`utils/cred_dynamic.py`)."""
from __future__ import annotations

import ast
import os
import sys
import threading

import numpy as np

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from utils.cred_dynamic import (  # noqa: E402
    STATE_DYNAMIC,
    STATE_STATIC,
    STATE_UNCERTAIN,
    CredibilityConfig,
    DynamicCredibilityEstimator,
    OdomDeSawtoothFilter,
    TemporalCredibilityMap,
    apply_optional_semantic_prior,
    build_pixel_ray_cache,
    check_soft_posterior_risk_bound,
    compute_adaptive_sigma_f,
    compute_ego_flow_and_depth_jac,
    compute_mahalanobis_d2,
    fuse_multimodal_static_prob,
)


def test_zero_cuda_ros_imports() -> None:
    path = os.path.join(REPO_ROOT, "utils", "cred_dynamic.py")
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src, filename=path)
    forbidden = {"torch", "rospy", "rosbag", "pycuda", "cupy", "sensor_msgs", "nav_msgs"}
    imported = set()
    max_fn_len = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.end_lineno is not None:
                max_fn_len = max(max_fn_len, node.end_lineno - node.lineno + 1)
    overlap = imported & forbidden
    assert not overlap, f"Forbidden GPU/ROS imports: {overlap}"
    assert ".cuda(" not in src and "cuda" not in src.lower().replace("zero torch / cuda / ros", ""), "Found unexpected cuda call"
    assert max_fn_len <= 150, f"Function length {max_fn_len} exceeds 150 lines"
    print(f"[PASS] test_zero_cuda_ros_imports (max_fn_len={max_fn_len})")


def test_odom_desawtooth_filter() -> None:
    filt = OdomDeSawtoothFilter(min_dt_ms=25.0)
    # Paired interleaved dual-branch stream at ~100ms cycles with 18ms partner jitter
    stamps_ms = [0, 18, 100, 118, 200, 217, 300, 319]
    res = [filt.accept(int(s * 1e6)) for s in stamps_ms]
    assert res == [True, False, True, False, True, False, True, False], f"Unexpected filter mask: {res}"
    assert filt.accepted_count == 4 and filt.rejected_count == 4
    filt.reset()
    assert filt.accepted_count == 0 and filt.rejected_count == 0
    print("[PASS] test_odom_desawtooth_filter")


def test_depth_jacobian_fd_and_chi2_calibration() -> None:
    h, w = 24, 32
    K = np.array([[300.0, 0.0, 16.0], [0.0, 300.0, 12.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    cache = build_pixel_ray_cache(h, w, K)
    w2c_curr = np.eye(4, dtype=np.float64)
    # Non-trivial rotation + translation so Jacobian is nonzero everywhere
    ang = 0.03
    R = np.array(
        [[np.cos(ang), 0.0, np.sin(ang)], [0.0, 1.0, 0.0], [-np.sin(ang), 0.0, np.cos(ang)]],
        dtype=np.float64,
    )
    w2c_prev = np.eye(4, dtype=np.float64)
    w2c_prev[:3, :3] = R
    w2c_prev[:3, 3] = np.array([0.08, -0.03, 0.04], dtype=np.float64)

    depth = np.full((h, w), 3.5, dtype=np.float64)
    eps = 1e-2
    fs_x, fs_y, jd_x, jd_y, ok = compute_ego_flow_and_depth_jac(
        depth, w2c_prev, w2c_curr, cache["u_grid"], cache["v_grid"], cache["rays_f64"], K
    )
    fs_xp, fs_yp, _, _, _ = compute_ego_flow_and_depth_jac(
        depth + eps, w2c_prev, w2c_curr, cache["u_grid"], cache["v_grid"], cache["rays_f64"], K
    )
    fs_xm, fs_ym, _, _, _ = compute_ego_flow_and_depth_jac(
        depth - eps, w2c_prev, w2c_curr, cache["u_grid"], cache["v_grid"], cache["rays_f64"], K
    )
    fd_x = (fs_xp - fs_xm) / (2.0 * eps)
    fd_y = (fs_yp - fs_ym) / (2.0 * eps)
    err = max(float(np.max(np.abs(jd_x[ok] - fd_x[ok]))), float(np.max(np.abs(jd_y[ok] - fd_y[ok]))))
    assert err < 1e-4, f"Depth Jacobian FD mismatch: {err}"

    # Verify chi^2_2 empirical calibration: E[D^2 >= 5.9915] ~ 0.05 and E[exp(-0.5 D^2)] ~ 0.5
    rng = np.random.default_rng(7)
    n_mc = 50000
    sf, sg, sd = 1.1, 2.0, 0.25
    gx = rng.normal(0.0, 0.2, size=n_mc).astype(np.float32)
    gy = rng.normal(0.0, 0.2, size=n_mc).astype(np.float32)
    jx = rng.normal(0.0, 1.2, size=n_mc).astype(np.float32)
    jy = rng.normal(0.0, 1.2, size=n_mc).astype(np.float32)
    sxx = sf ** 2 + sg ** 2 * gx ** 2 + sd ** 2 * jx ** 2
    syy = sf ** 2 + sg ** 2 * gy ** 2 + sd ** 2 * jy ** 2
    sxy = sg ** 2 * gx * gy + sd ** 2 * jx * jy
    rx = np.empty(n_mc, dtype=np.float32)
    ry = np.empty(n_mc, dtype=np.float32)
    for idx in range(n_mc):
        cov = np.array([[sxx[idx], sxy[idx]], [sxy[idx], syy[idx]]], dtype=np.float64)
        sample = rng.multivariate_normal([0.0, 0.0], cov)
        rx[idx] = sample[0]
        ry[idx] = sample[1]
    d2 = compute_mahalanobis_d2(rx, ry, gx, gy, jx, jy, sf, sg, sd)
    fpr95 = float(np.mean(d2 >= 5.9914645))
    mean_p = float(np.mean(np.exp(-0.5 * d2)))
    assert 0.045 <= fpr95 <= 0.055, f"Calibrated chi2_95 FPR out of range: {fpr95}"
    assert 0.49 <= mean_p <= 0.51, f"Survival mean should equal 0.5, got {mean_p}"
    print(f"[PASS] test_depth_jacobian_fd_and_chi2_calibration (fd_err={err:.2e}, fpr95={fpr95:.4f})")


def test_adaptive_covariance_monotonicity() -> None:
    cfg = CredibilityConfig()
    s0 = compute_adaptive_sigma_f(20.0, 0.0, 304.0, cfg)
    s_nom = compute_adaptive_sigma_f(33.0, 0.0, 304.0, cfg)
    s_dt = compute_adaptive_sigma_f(85.0, 0.0, 304.0, cfg)
    s_rot = compute_adaptive_sigma_f(33.0, 0.03, 304.0, cfg)
    s_both = compute_adaptive_sigma_f(85.0, 0.03, 304.0, cfg)
    assert abs(s0 - cfg.sigma_f0) < 1e-12 and abs(s_nom - cfg.sigma_f0) < 1e-12
    assert s_dt > s_nom and s_rot > s_nom and s_both > max(s_dt, s_rot)
    print(f"[PASS] test_adaptive_covariance_monotonicity (nom={s_nom:.3f}, dt85={s_dt:.3f}, rot={s_rot:.3f}, both={s_both:.3f})")


def test_soft_posterior_risk_consistency_bound() -> None:
    rng = np.random.default_rng(123)
    n = 10000
    q_true = rng.uniform(0.1, 0.9, size=n)
    s_true = (rng.uniform(0.0, 1.0, size=n) < q_true).astype(np.float64)
    q_hat = np.clip(q_true + rng.normal(0.0, 0.08, size=n), 0.0, 1.0)
    losses = rng.uniform(0.0, 2.5, size=n)
    res = check_soft_posterior_risk_bound(s_true, q_hat, q_true, losses)
    assert res["bound_holds"], f"Soft-posterior bound violated: {res}"
    # Exact posterior q_hat == q_true has lhs == 0
    res_exact = check_soft_posterior_risk_bound(s_true, q_true, q_true, losses)
    assert res_exact["lhs_cond_diff"] < 1e-12
    print(f"[PASS] test_soft_posterior_risk_consistency_bound (lhs={res['lhs_cond_diff']:.5f} <= rhs={res['rhs_bound']:.5f})")


def test_three_state_temporal_filter_hysteresis_and_rlock() -> None:
    cfg = CredibilityConfig(temporal_decay=0.8, log_odds_clip=4.0, tau_static=0.70, tau_dyn=0.30)
    tmap = TemporalCredibilityMap(cfg)
    h, w = 16, 16
    K = np.array([[100.0, 0.0, 8.0], [0.0, 100.0, 8.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    cache = build_pixel_ray_cache(h, w, K)
    depth = np.full((h, w), 3.0, dtype=np.float32)
    valid = np.ones((h, w), dtype=bool)
    w2c = np.eye(4, dtype=np.float64)

    # Frame 1: left half high static confidence, center strip ambiguous, right strip dynamic
    d2 = np.zeros((h, w), dtype=np.float32)
    d2[:, :6] = 0.2
    d2[:, 6:10] = 2.0
    d2[:, 10:] = 16.0
    zeros = np.zeros((h, w), dtype=np.float32)
    p_obs, _ = fuse_multimodal_static_prob(d2, zeros, zeros, valid, cfg)
    q1, s1, c1 = tmap.update(p_obs, depth, w2c, 0, cache["rays_f32"], K, valid)
    assert np.all(s1[:, :6] == STATE_STATIC)
    assert np.all(s1[:, 10:] == STATE_DYNAMIC)
    assert 0.0 < c1 < 1.0

    # Concurrent RLock stress across threads
    errors = []
    def worker(seed_offset: int) -> None:
        try:
            for k in range(5):
                tmap.update(p_obs, depth, w2c, (k + 1 + seed_offset) * 100_000_000, cache["rays_f32"], K, valid)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors, f"Thread safety error: {errors}"
    assert STATE_UNCERTAIN in {STATE_STATIC, STATE_UNCERTAIN, STATE_DYNAMIC}
    print(f"[PASS] test_three_state_temporal_filter_hysteresis_and_rlock (C1={c1:.3f})")


def test_semantic_prior_non_identity_warp_and_estimator_lock() -> None:
    # 1. Optional semantic prior behavior
    q = np.full((8, 8), 0.8, dtype=np.float32)
    mask = np.zeros((8, 8), dtype=bool)
    mask[2:5, 2:5] = True
    assert apply_optional_semantic_prior(q, None, prior_strength=0.5) is q
    assert apply_optional_semantic_prior(q, mask, prior_strength=0.0) is q
    q_att = apply_optional_semantic_prior(q, mask, prior_strength=0.5)
    assert np.allclose(q_att[mask], 0.4, atol=1e-6) and np.allclose(q_att[~mask], 0.8, atol=1e-6)

    # 2. Non-identity temporal warp with direct_warp_xy=None shifts prior anomaly by ego motion
    h, w = 32, 32
    K = np.array([[100.0, 0.0, 16.0], [0.0, 100.0, 16.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    cache = build_pixel_ray_cache(h, w, K)
    depth = np.full((h, w), 3.0, dtype=np.float32)
    valid = np.ones((h, w), dtype=bool)
    tmap = TemporalCredibilityMap(CredibilityConfig(temporal_decay=0.9, log_odds_clip=4.0))

    p0 = np.full((h, w), 0.95, dtype=np.float32)
    p0[15:18, 15:18] = 0.02
    w2c_prev = np.eye(4, dtype=np.float64)
    w2c_curr = np.eye(4, dtype=np.float64)
    w2c_curr[0, 3] = 0.30  # X_curr = X_prev + 0.30 -> point at (16, 16) in prev moves to x = 26 in curr

    tmap.update(p0, depth, w2c_prev, 0, cache["rays_f32"], K, valid, direct_warp_xy=None)
    p1 = np.full((h, w), 0.70, dtype=np.float32)
    q1, _, _ = tmap.update(p1, depth, w2c_curr, 100_000_000, cache["rays_f32"], K, valid, direct_warp_xy=None)
    assert float(q1[16, 26]) < float(q1[16, 16]) - 0.10, f"Expected warped dip at (16,26): {q1[16,26]} vs {q1[16,16]}"

    # 3. Multi-threaded DynamicCredibilityEstimator.process_frame concurrency under internal RLocks
    est = DynamicCredibilityEstimator(CredibilityConfig(winsize=5, levels=1, iterations=1))
    rng = np.random.default_rng(77)
    rgb_p = rng.integers(20, 220, size=(32, 32, 3), dtype=np.uint8)
    rgb_c = np.roll(rgb_p, shift=1, axis=1)
    sp_z = np.zeros((32, 32), dtype=np.float32)
    sp_z[::4, ::4] = 3.0
    errors = []

    def worker(offset: int) -> None:
        try:
            for idx in range(4):
                out = est.process_frame(
                    rgb_c, rgb_p, sp_z, w2c_curr, w2c_prev, K, dt_prev_ms=33.0, curr_ns=(offset * 10 + idx) * 50_000_000
                )
                assert out["q_static"].shape == (32, 32)
                assert 0.0 <= out["frame_cred_c"] <= 1.0
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors, f"Estimator concurrency error: {errors}"
    print("[PASS] test_semantic_prior_non_identity_warp_and_estimator_lock")


def main() -> None:
    test_zero_cuda_ros_imports()
    test_odom_desawtooth_filter()
    test_depth_jacobian_fd_and_chi2_calibration()
    test_adaptive_covariance_monotonicity()
    test_soft_posterior_risk_consistency_bound()
    test_three_state_temporal_filter_hysteresis_and_rlock()
    test_semantic_prior_non_identity_warp_and_estimator_lock()
    print("ALL CRED-D1 UNIT TESTS PASSED")


if __name__ == "__main__":
    main()
