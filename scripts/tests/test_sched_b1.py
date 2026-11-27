#!/usr/bin/env python3
"""Pure-CPU unit and invariant test suite for SCHED-B1 (utils/sched_budget.py)."""
from __future__ import annotations

import ast
import os
import random
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scene.representative_replay import RepresentativeReplayPool  # noqa: E402
from utils.sched_budget import (  # noqa: E402
    DEFAULT_U_TARGET,
    DEFAULT_W_MAX,
    DEFAULT_W_MIN,
    ForgettingAwareReplayPool,
    ThreeTierBudgetScheduler,
    compute_frame_priority,
    compute_priority_distribution,
    project_historical_gradient,
)


def _rand_cam(uid: int, ts: float, rng: random.Random) -> SimpleNamespace:
    theta = rng.uniform(-0.8, 0.8)
    c, s = np.cos(theta), np.sin(theta)
    R = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)
    T = np.array([rng.uniform(-5.0, 5.0), rng.uniform(-0.5, 0.5), rng.uniform(-5.0, 5.0)], dtype=np.float64)
    return SimpleNamespace(frame_uid=uid, uid=uid, header_ts=ts, R=R, T=T)


def test_priority_bounds_and_monotonicity() -> None:
    base = dict(
        credibility=0.8, iteration=1000.0, last_iter=500.0,
        updates=5, error_ema=0.05, min_pose_dist=0.6, cost=1.5, e_ref=0.04,
    )
    s0, comp0 = compute_frame_priority(**base)
    assert 0.0 <= s0 <= 1.0, f"score out of [0,1]: {s0}"
    assert comp0["f_gap"] > 0.0 and comp0["f_def"] > 0.0

    # Zero credibility -> 0; max components at unit cost -> <= 1
    s_zero, _ = compute_frame_priority(**{**base, "credibility": 0.0})
    assert s_zero == 0.0
    s_max, _ = compute_frame_priority(1.0, 1e9, 0.0, 0, 1e6, 1e6, cost=1.0, e_ref=0.02)
    assert 0.999 <= s_max <= 1.0

    # Strict monotonicity across all 6 partial variables
    assert compute_frame_priority(**{**base, "credibility": 0.95})[0] > s0
    assert compute_frame_priority(**{**base, "last_iter": 200.0})[0] > s0  # larger gap
    assert compute_frame_priority(**{**base, "updates": 1})[0] > s0       # larger deficit (u_tgt - u)
    assert compute_frame_priority(**{**base, "error_ema": 0.12})[0] > s0
    assert compute_frame_priority(**{**base, "min_pose_dist": 2.0})[0] > s0
    assert compute_frame_priority(**{**base, "cost": 1.0})[0] > s0        # larger 1/cost

    print("[PASS] test_priority_bounds_and_monotonicity")


def test_simplex_is_unbiased_and_variance_reduction() -> None:
    rng = np.random.default_rng(7)
    losses = np.array([0.005, 0.01, 0.02, 0.04, 0.10, 0.25, 0.40, 0.80], dtype=np.float64)
    cands = [
        {
            "uid": i, "credibility": 1.0, "last_iter": 1000 - i * 40,
            "updates": 18 - i * 2, "error_ema": float(losses[i]),
            "min_pose_dist": 0.2 + 0.2 * i, "cost": 1.0,
        }
        for i in range(len(losses))
    ]
    m = len(cands)

    # eta=0 recovers exact uniform distribution
    _, q0, w_raw0, w_is0 = compute_priority_distribution(cands, iteration=1200, eta=0.0)
    assert np.allclose(q0, np.full(m, 1.0 / m), atol=1e-12)
    assert np.allclose(w_raw0, np.ones(m), atol=1e-12)
    assert np.allclose(w_is0, np.ones(m), atol=1e-12)

    # eta=1.5: simplex sum == 1, q > 0, clipped bounds, exact IS unbiased identity
    scores, q, w_raw, w_is = compute_priority_distribution(cands, iteration=1200, eta=1.5)
    assert abs(float(np.sum(q)) - 1.0) < 1e-12
    assert np.all(q > 0.0)
    assert np.all((w_is >= DEFAULT_W_MIN - 1e-12) & (w_is <= DEFAULT_W_MAX + 1e-12))

    # Algebraic IS identity: sum_i q_i * w_raw_i * ell_i == mean(ell_i)
    is_expectation = float(np.sum(q * w_raw * losses))
    exact_mean = float(np.mean(losses))
    assert abs(is_expectation - exact_mean) < 1e-12, f"{is_expectation} vs {exact_mean}"

    # Variance of estimator w_raw * l under q vs uniform l:
    # Var_q(w_raw * L) = E_q[(w_raw * L)^2] - E[L]^2
    var_unif = float(np.mean((losses - exact_mean) ** 2))
    var_is = float(np.sum(q * (w_raw * losses - exact_mean) ** 2))
    assert var_is < var_unif, f"Expected IS variance reduction: var_is={var_is} vs var_unif={var_unif}"

    # Monte-Carlo check over 50k draws
    idx = rng.choice(m, size=50000, p=q)
    mc_mean = float(np.mean(w_raw[idx] * losses[idx]))
    assert abs(mc_mean - exact_mean) < 0.01

    print(f"[PASS] test_simplex_is_unbiased_and_variance_reduction (var_unif={var_unif:.5f} -> var_is={var_is:.5f})")


def test_gradient_conflict_projection() -> None:
    rng = np.random.default_rng(42)

    # Case 1: conflicting vectors -> dot_after >= -1e-10 and minimal L2 perturbation
    for trial in range(25):
        dim = 64
        g_h = rng.normal(size=dim)
        g_n = rng.normal(size=dim)
        if np.dot(g_n, g_h) >= 0:
            g_n = -g_h + 0.3 * rng.normal(size=dim)
        g_p, info = project_historical_gradient(g_n, g_h)
        assert info["conflict"] is True
        dot_after = float(np.dot(g_p, g_h))
        assert dot_after >= -1e-10 and abs(dot_after) < 1e-10
        # KKT optimality: g_p - g_n is parallel to g_h, so (g_p - g_n) is orthogonal to any vector perp to g_h
        ortho_err = np.linalg.norm((g_p - g_n) - (np.dot(g_p - g_n, g_h) / np.dot(g_h, g_h)) * g_h)
        assert ortho_err < 1e-12

    # Case 2: non-conflicting -> bit-identical copy
    g_h2 = np.array([1.0, 2.0, 3.0])
    g_n2 = np.array([0.5, 1.0, 0.2])
    g_p2, info2 = project_historical_gradient(g_n2, g_h2)
    assert info2["conflict"] is False
    assert np.array_equal(g_p2, g_n2)

    # Case 3: multi-dimensional float32 array preserves shape and non-negativity tolerance
    g_h3 = rng.normal(size=(16, 3)).astype(np.float32)
    g_n3 = (-2.0 * g_h3 + 0.1 * rng.normal(size=(16, 3))).astype(np.float32)
    g_p3, info3 = project_historical_gradient(g_n3, g_h3)
    assert g_p3.shape == (16, 3) and g_p3.dtype == np.float32
    assert float(np.sum(g_p3.astype(np.float64) * g_h3.astype(np.float64))) >= -1e-4

    print("[PASS] test_gradient_conflict_projection")


def test_legacy_b5_parity_and_forgetting_aware_rotation() -> None:
    rng = random.Random(123)
    ref = RepresentativeReplayPool(capacity=16)
    test_pool = ForgettingAwareReplayPool(capacity=16, mode="legacy_b5")

    for i in range(80):
        cam = _rand_cam(uid=i, ts=100.0 + i * 0.5, rng=rng)
        r1 = ref.offer(cam)
        r2 = test_pool.offer(cam)
        assert r1["action"] == r2["action"] and r1["uid"] == r2["uid"]
        if "evicted_uid" in r1:
            assert r1["evicted_uid"] == r2["evicted_uid"]
        assert [m["uid"] for m in ref.members()] == [m["uid"] for m in test_pool.members()]
        if ref.size() > 0:
            u = rng.random()
            c1, i1, s1 = ref.sample_meta(u)
            c2, i2, s2 = test_pool.sample_meta(u)
            assert c1.frame_uid == c2.frame_uid and i1 == i2 and s1 == s2

    # Forgetting-aware rotation: heavily replayed early frame gets replaced instead of rejecting new frames forever
    fa_pool = ForgettingAwareReplayPool(capacity=8, mode="forgetting_aware")
    for i in range(8):
        fa_pool.offer(_rand_cam(i, 10.0 + i, random.Random(i)), updates=20, last_iter=100 + i)
    for step in range(40):
        fa_pool.note_update(0, 200 + step, in_replay=True)
    new_cam = _rand_cam(100, 99.0, random.Random(0))  # exact same pose as uid=0!
    res = fa_pool.offer(new_cam, updates=4, last_iter=250)
    assert res["action"] == "replace" and res["evicted_uid"] == 0, f"Expected uid=0 rotation, got {res}"

    print("[PASS] test_legacy_b5_parity_and_forgetting_aware_rotation")


def test_three_tier_starvation_floor() -> None:
    rng = random.Random(99)
    pool = ForgettingAwareReplayPool(capacity=16, mode="forgetting_aware")
    sched = ThreeTierBudgetScheduler(pool=pool, p_replay_base=0.35, u_urgent=2, u_floor=6)

    # Simulate 60 KFs over 1,500 iters (window size = 16, 1 new KF every 25 iters -> ~25 iters per KF)
    all_cams = [_rand_cam(i, 1000.0 + i * 0.5, rng) for i in range(60)]
    next_idx = 0
    for it in range(1, 1501):
        if (it - 1) % 25 == 0 and next_idx < len(all_cams):
            if len(sched.window_uids()) >= 16:
                evict_uid = sched.window_uids()[0]
                sched.evict_window_frame(evict_uid, it)
            sched.admit_window_frame(all_cams[next_idx], it, error_ema=0.05)
            next_idx += 1

        # Whenever any frame has < u_urgent updates, effective_replay_prob must drop to 0
        win_ups = sched.window_updates()
        if any(u < 2 for u in win_ups.values()):
            assert sched.effective_replay_prob() == 0.0

        uid, _, tier, is_w = sched.select_next(it, p_draw=rng.random(), u_draw=rng.random())
        assert DEFAULT_W_MIN - 1e-12 <= is_w <= DEFAULT_W_MAX + 1e-12
        sched.note_update(uid, it, in_replay=(tier == "tier3_replay"))

    final_ups = list(sched.window_updates().values())
    assert min(final_ups) >= 6, f"Expected min_window_updates >= 6, got {min(final_ups)} ({final_ups})"
    evicted_replayed = sum(1 for m in pool.members() if m["replay_count"] > 0)
    assert evicted_replayed > 0

    print(f"[PASS] test_three_tier_starvation_floor (final window min_updates={min(final_ups)}, pool_replayed={evicted_replayed})")


def test_zero_cuda_ros_imports() -> None:
    path = ROOT / "utils/sched_budget.py"
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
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
    assert not (imported & forbidden), f"Forbidden GPU/ROS imports: {imported & forbidden}"
    assert ".cuda(" not in src
    assert max_fn_len <= 150, f"Max fn length {max_fn_len} > 150"
    print(f"[PASS] test_zero_cuda_ros_imports (max_fn_len={max_fn_len})")


def test_pre_b2_hardening_invariants() -> None:
    # 1. project_historical_gradient exact float32 telemetry & float64 orthogonality
    rng = np.random.default_rng(17)
    g_h32 = rng.normal(size=(32, 3)).astype(np.float32)
    g_n32 = (-2.0 * g_h32 + 0.1 * rng.normal(size=(32, 3))).astype(np.float32)
    out32, info32 = project_historical_gradient(g_n32, g_h32)
    exact_dot32 = float(np.dot(out32.reshape(-1).astype(np.float64), g_h32.reshape(-1).astype(np.float64)))
    assert abs(info32["dot_after"] - exact_dot32) == 0.0, f"{info32['dot_after']} != {exact_dot32}"
    g_h64 = rng.normal(size=128)
    g_n64 = -1.5 * g_h64 + 0.05 * rng.normal(size=128)
    out64, info64 = project_historical_gradient(g_n64, g_h64)
    assert info64["conflict"] is True and abs(info64["dot_after"]) < 1e-12
    assert float(np.dot(out64, g_h64)) == info64["dot_after"]

    # 2. Custom pool hyperparameters (w_min, w_max) forwarded through ThreeTierBudgetScheduler
    custom_pool = ForgettingAwareReplayPool(capacity=8, mode="forgetting_aware", w_min=0.5, w_max=1.5)
    sched = ThreeTierBudgetScheduler(pool=custom_pool, p_replay_base=0.0, u_urgent=1, u_floor=2, eta_window=2.0)
    r_cams = random.Random(2026)
    for i in range(8):
        cam = _rand_cam(uid=i, ts=10.0 + i, rng=r_cams)
        sched.admit_window_frame(cam, iteration=100 + i, error_ema=0.0005 if i < 6 else 1.0, credibility=0.2 if i < 6 else 1.0)
        for step in range(5):
            sched.note_update(i, 120 + step, error_ema=0.0005 if i < 6 else 1.0, credibility=0.2 if i < 6 else 1.0)
    weights = []
    for u_draw in np.linspace(0.01, 0.99, 21):
        _, _, tier, is_w = sched.select_next(200, p_draw=0.9, u_draw=float(u_draw))
        assert tier == "tier2_window"
        assert 0.5 - 1e-12 <= is_w <= 1.5 + 1e-12, f"IS weight {is_w} outside custom [0.5, 1.5]"
        weights.append(is_w)
    assert min(weights) < 1.0 and max(weights) > 1.0

    # 3. Multi-threaded RLock concurrency across scheduler & pool readers/writers
    errors = []
    def worker(tid: int) -> None:
        lrng = random.Random(300 + tid)
        try:
            for step in range(30):
                uid = 1000 + tid * 100 + step
                if step % 3 == 0:
                    sched.admit_window_frame(_rand_cam(uid, 500.0 + step, lrng), 300 + step)
                sel_uid, _, tier, _ = sched.select_next(300 + step, lrng.random(), lrng.random())
                if sel_uid is not None:
                    sched.note_update(sel_uid, 300 + step, in_replay=(tier == "tier3_replay"))
                _ = custom_pool.size()
                _ = custom_pool.uids()
                _ = sched.window_uids()
                _ = sched.stats()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors, f"Concurrency error in scheduler/pool: {errors}"
    print("[PASS] test_pre_b2_hardening_invariants")


if __name__ == "__main__":
    test_zero_cuda_ros_imports()
    test_priority_bounds_and_monotonicity()
    test_simplex_is_unbiased_and_variance_reduction()
    test_gradient_conflict_projection()
    test_legacy_b5_parity_and_forgetting_aware_rotation()
    test_three_tier_starvation_floor()
    test_pre_b2_hardening_invariants()
    print("ALL SCHED-B1 UNIT TESTS PASSED")
