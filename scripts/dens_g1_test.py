#!/usr/bin/env python3
"""Pure-CPU unit and invariant test suite for DENS-G1 (`utils/dens_adaptive.py`)."""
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

from utils.dens_adaptive import (  # noqa: E402
    DelayedFusionBuffer,
    DensificationConfig,
    OcclusionReleaseTracker,
    compute_curvature_adaptive_init_scales,
    compute_optimal_density_target,
    estimate_local_geometry_knn,
    filter_extend_spawn_points,
    select_curvature_aware_merge_candidates,
    select_gated_clone_split_masks,
    weighted_geom_error_bound,
)


def test_zero_cuda_ros_imports() -> None:
    path = os.path.join(REPO_ROOT, "utils", "dens_adaptive.py")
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
    assert not (imported & forbidden), f"Forbidden imports: {imported & forbidden}"
    assert ".cuda(" not in src
    assert max_fn_len <= 150, f"Max fn length {max_fn_len} > 150"
    print(f"[PASS] test_zero_cuda_ros_imports (max_fn_len={max_fn_len})")


def test_curvature_adaptive_init_scale_error_bound() -> None:
    rng = np.random.default_rng(11)
    # 1. Flat plane vs curved cylinder
    xs, ys = np.meshgrid(np.linspace(-2.0, 2.0, 45), np.linspace(-2.0, 2.0, 45))
    plane_pts = np.stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)], axis=1)

    th = rng.uniform(0.0, 2.0 * np.pi, size=2000)
    zz = rng.uniform(-1.0, 1.0, size=2000)
    rad = 0.10
    cyl_pts = np.stack([rad * np.cos(th), rad * np.sin(th), zz], axis=1)

    cfg = DensificationConfig(e_tol_m=0.01, r_min_m=0.005, r_max_m=0.20)
    out_p = compute_curvature_adaptive_init_scales(plane_pts, knn_scales=np.full(plane_pts.shape[0], 0.15), cfg=cfg)
    out_c = compute_curvature_adaptive_init_scales(cyl_pts, knn_scales=np.full(cyl_pts.shape[0], 0.15), cfg=cfg)

    assert np.median(out_c["kappa_geom"]) > np.median(out_p["kappa_geom"]) + 1.0
    assert np.median(out_c["r_init"]) < np.median(out_p["r_init"])
    unclamped = out_c["r_init"] > cfg.r_min_m + 1e-9
    assert np.max(out_c["e_geom"][unclamped]) <= cfg.e_tol_m + 1e-9
    print(f"[PASS] test_curvature_adaptive_init_scale_error_bound (r_plane={np.median(out_p['r_init']):.4f}, r_cyl={np.median(out_c['r_init']):.4f})")


def test_holder_variational_optimality_and_slope() -> None:
    rng = np.random.default_rng(22)
    kappa = rng.uniform(0.2, 20.0, size=500)
    weights = rng.uniform(0.5, 2.0, size=500)
    budget = 10000.0
    n_opt = compute_optimal_density_target(kappa, total_budget=budget, weights=weights, kappa_floor=0.01)
    n_unif = np.full_like(n_opt, budget / float(kappa.size))

    assert abs(float(np.sum(n_opt)) - budget) < 1e-9
    e_opt = weighted_geom_error_bound(kappa, n_opt, weights=weights)
    e_unif = weighted_geom_error_bound(kappa, n_unif, weights=weights)
    assert e_opt < e_unif, f"Optimal error bound {e_opt} >= uniform {e_unif}"

    # Verify exact 2/3 slope when weights are uniform
    n_opt_u = compute_optimal_density_target(kappa, total_budget=budget, weights=None, kappa_floor=0.01)
    lk = np.log(kappa)
    ln = np.log(n_opt_u)
    slope = float(np.sum((lk - lk.mean()) * (ln - ln.mean())) / np.sum((lk - lk.mean()) ** 2))
    assert abs(slope - (2.0 / 3.0)) < 1e-10, f"Expected slope 2/3, got {slope}"
    print(f"[PASS] test_holder_variational_optimality_and_slope (slope={slope:.6f}, E_opt/E_unif={e_opt/e_unif:.4f})")


def test_credibility_and_curvature_gated_densify() -> None:
    cfg = DensificationConfig(grad_base=2e-4, tau_static_densify=0.65, e_tol_m=0.02)
    # Surfel 0: static flat under cutoff, high grad -> CLONE
    # Surfel 1: dynamic high grad -> BLOCKED
    # Surfel 2: occluded (visible=0) high grad -> BLOCKED
    # Surfel 3: static curved above cutoff, borderline grad -> boosted SPLIT
    grads = np.array([3e-4, 1e-3, 1e-3, 1.2e-4], dtype=np.float64)
    scales = np.array([[0.01, 0.01], [0.01, 0.01], [0.05, 0.05], [0.08, 0.08]], dtype=np.float64)
    kappa = np.array([0.2, 0.2, 0.2, 12.0], dtype=np.float64)
    cred = np.array([0.90, 0.20, 0.95, 0.92], dtype=np.float64)
    vis = np.array([3, 4, 0, 2], dtype=np.int64)

    res = select_gated_clone_split_masks(grads, scales, kappa, cred, vis, scene_extent=4.0, percent_dense=0.01, cfg=cfg)
    assert res["clone_mask"].tolist() == [True, False, False, False]
    assert res["split_mask"].tolist() == [False, False, False, True]
    print("[PASS] test_credibility_and_curvature_gated_densify")


def test_extend_frustum_filter_and_delayed_fusion_quarantine() -> None:
    cfg = DensificationConfig(quarantine_confirm_hits=2, quarantine_max_age=3, tau_static_spawn=0.55)
    K = np.array([[200.0, 0.0, 50.0], [0.0, 200.0, 50.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    w2c = np.eye(4, dtype=np.float64)
    cmap = np.ones((100, 100), dtype=np.float64) * 0.9
    cmap[:30, :30] = 0.2  # top-left dynamic region

    pts = np.array(
        [
            [0.0, 0.0, 3.0],       # center -> static admit
            [-0.6, -0.6, 3.0],     # pixel (~10, 10) -> dynamic quarantine
            [0.0, 0.0, -2.0],      # behind camera -> reject out of FoV
        ],
        dtype=np.float64,
    )
    f = filter_extend_spawn_points(pts, [w2c], [K], [(100, 100)], [cmap], cfg=cfg)
    assert f["admit_static_mask"].tolist() == [True, False, False]
    assert f["quarantine_mask"].tolist() == [False, True, False]
    assert f["reject_out_fov_mask"].tolist() == [False, False, True]

    qbuf = DelayedFusionBuffer(cfg)
    # Step 1: uncertain observation & persistent dynamic observation
    r1 = qbuf.step(np.array([[1.0, 0.0, 3.0], [2.0, 0.0, 3.0]]), np.array([0.8, 0.2]), frame_step=1)
    assert r1["promoted_count"] == 0 and qbuf.size() == 2
    # Step 2: first point confirms static hit #2 -> promoted; second stays dynamic
    r2 = qbuf.step(np.array([[1.01, 0.0, 3.0], [2.0, 0.0, 3.0]]), np.array([0.85, 0.2]), frame_step=2)
    assert r2["promoted_count"] == 1 and qbuf.size() == 1
    # Step 6: unseen stale dynamic entry expires
    r3 = qbuf.step(np.zeros((0, 3)), np.zeros((0,)), frame_step=6)
    assert r3["expired_count"] == 1 and qbuf.size() == 0
    print("[PASS] test_extend_frustum_filter_and_delayed_fusion_quarantine")


def test_flat_region_merge_and_occlusion_release_tracker() -> None:
    cfg = DensificationConfig(base_merge_scale_m=0.05, flat_merge_scale_mult=2.0, kappa_flat_max=2.0)
    scales = np.array([[0.08, 0.08], [0.08, 0.08], [0.08, 0.08], [0.08, 0.08]], dtype=np.float64)
    kappa = np.array([0.3, 0.4, 8.0, 9.0], dtype=np.float64)
    normals = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.6, 0.0, 0.8]], dtype=np.float64)
    gids = np.array([0, 0, 1, 1], dtype=np.int64)
    m = select_curvature_aware_merge_candidates(scales, kappa, normals, gids, cfg=cfg)
    assert m["accepted_groups"] == [0] and m["accepted_flat_relaxed"] == 1 and m["rejected_curved"] == 1

    tr = OcclusionReleaseTracker(static_release_thresh=0.70, undermodeled_thresh=0.05)
    # t=1: pixel (0,0) occluded; (0,1) always static
    dyn1 = np.array([[True, False]], dtype=bool)
    obs = np.array([[True, True]], dtype=bool)
    r1 = tr.update(dyn1, np.array([[0.1, 0.9]]), np.array([[0.1, 0.01]]), obs)
    assert not np.any(r1["release_mask"])
    # t=2: occluded pixel clears, confirmed static with residual >= 0.05 -> recovery fires ONLY at (0,0)
    dyn2 = np.array([[False, False]], dtype=bool)
    r2 = tr.update(dyn2, np.array([[0.85, 0.92]]), np.array([[0.12, 0.12]]), obs)
    assert r2["release_mask"].tolist() == [[True, False]]
    assert r2["recovery_priority_mask"].tolist() == [[True, False]]
    print("[PASS] test_flat_region_merge_and_occlusion_release_tracker")


def test_pre_g2_hardening_invariants() -> None:
    # 1. kNN n==0 and n==1 safe fallbacks
    g0 = estimate_local_geometry_knn(np.zeros((0, 3), dtype=np.float64), k=16)
    assert g0["tree"] is None and g0["normals"].shape == (0, 3)
    g1 = estimate_local_geometry_knn(np.array([[1.0, 2.0, 3.0]], dtype=np.float64), k=16)
    assert g1["tree"] is not None and g1["normals"].shape == (1, 3)
    assert g1["kappa_geom"].tolist() == [0.0] and np.isfinite(g1["r_k"]).all()

    # 2. DelayedFusionBuffer same-frame voxel deduplication & concurrent step RLock safety
    cfg = DensificationConfig(quarantine_confirm_hits=2, quarantine_max_age=5, tau_static_spawn=0.55)
    qbuf = DelayedFusionBuffer(cfg)
    same_vox = np.array([[1.00, 0.0, 3.0], [1.01, 0.0, 3.0]], dtype=np.float64)
    r1 = qbuf.step(same_vox, np.array([0.85, 0.90]), frame_step=1)
    assert r1["promoted_count"] == 0 and r1["buffer_size"] == 1
    r2 = qbuf.step(np.array([[1.005, 0.0, 3.0]], dtype=np.float64), np.array([0.85]), frame_step=2)
    assert r2["promoted_count"] == 1 and r2["buffer_size"] == 0

    errors = []
    def q_worker(tid: int) -> None:
        try:
            for s in range(10):
                qbuf.step(np.array([[10.0 + tid, 0.0, 3.0]], dtype=np.float64), np.array([0.2]), frame_step=10 + s)
                _ = qbuf.size()
        except Exception as exc:
            errors.append(exc)
    threads = [threading.Thread(target=q_worker, args=(i,)) for i in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors, f"DelayedFusionBuffer concurrency error: {errors}"

    # 3. Merge candidate sign alignment accepts opposite-sign coplanar PCA normals while guarding curved edges
    m_cfg = DensificationConfig(base_merge_scale_m=0.05, flat_merge_scale_mult=2.0, kappa_flat_max=2.0)
    scales = np.full((4, 2), 0.08, dtype=np.float64)
    kappa = np.array([0.3, 0.4, 8.0, 9.0], dtype=np.float64)
    normals = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, -1.0], [0.0, 0.0, 1.0], [0.6, 0.0, 0.8]], dtype=np.float64)
    gids = np.array([0, 0, 1, 1], dtype=np.int64)
    m_unaligned = select_curvature_aware_merge_candidates(scales, kappa, normals, gids, cfg=m_cfg, align_normal_signs=False)
    m_aligned = select_curvature_aware_merge_candidates(scales, kappa, normals, gids, cfg=m_cfg, align_normal_signs=True)
    assert m_unaligned["accepted_groups"] == [] and m_aligned["accepted_groups"] == [0]
    assert m_aligned["accepted_flat_relaxed"] == 1 and m_aligned["rejected_curved"] == 1

    # 4. OcclusionReleaseTracker pixel-remap warp + persistent surfel-ID tracking
    tr = OcclusionReleaseTracker(static_release_thresh=0.70, undermodeled_thresh=0.05)
    obs = np.ones((1, 4), dtype=bool)
    tr.update(np.array([[False, True, False, False]]), np.full((1, 4), 0.9), np.zeros((1, 4)), obs)
    map_x = np.array([[0.0, 0.0, 1.0, 2.0]], dtype=np.float32)
    map_y = np.zeros((1, 4), dtype=np.float32)
    in_view = np.ones((1, 4), dtype=bool)
    rel = tr.update(
        np.zeros((1, 4), dtype=bool),
        np.full((1, 4), 0.9),
        np.full((1, 4), 0.1),
        obs,
        remap_xy=(map_x, map_y, in_view),
    )
    assert rel["release_mask"].tolist() == [[False, False, True, False]]

    tr.reset()
    r_id1 = tr.update_by_ids(
        np.array([42, 99]), np.array([True, False]), np.array([0.1, 0.9]), np.array([0.0, 0.0]), np.array([True, True])
    )
    assert r_id1["released_ids"].tolist() == [] and r_id1["occluded_count"] == 1
    r_id2 = tr.update_by_ids(
        np.array([7, 42]), np.array([False, False]), np.array([0.9, 0.9]), np.array([0.01, 0.12]), np.array([True, True])
    )
    assert r_id2["released_ids"].tolist() == [42]
    assert r_id2["recovery_priority_mask"].tolist() == [False, True]
    assert r_id2["occluded_count"] == 0
    print("[PASS] test_pre_g2_hardening_invariants")


def main() -> None:
    test_zero_cuda_ros_imports()
    test_curvature_adaptive_init_scale_error_bound()
    test_holder_variational_optimality_and_slope()
    test_credibility_and_curvature_gated_densify()
    test_extend_frustum_filter_and_delayed_fusion_quarantine()
    test_flat_region_merge_and_occlusion_release_tracker()
    test_pre_g2_hardening_invariants()
    print("ALL DENS-G1 UNIT TESTS PASSED")


if __name__ == "__main__":
    main()
