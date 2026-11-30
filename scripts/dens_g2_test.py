#!/usr/bin/env python3
"""Pure-CPU verification & latency test suite for DENS-G2 (`utils/dens_slam_adapter.py`)."""
from __future__ import annotations

import ast
import importlib.util
import math
import os
import subprocess
import sys
import threading
import time
import types
from typing import List

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import numpy as np  # noqa: E402

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from utils.dens_adaptive import (  # noqa: E402
    DensificationConfig,
    compute_curvature_adaptive_init_scales,
    select_curvature_aware_merge_candidates,
)
from utils.dens_slam_adapter import (  # noqa: E402
    DensSlamConfig,
    DensificationSlamAdapter,
    PersistentIdTracker,
    extract_static_credibility,
    quaternions_to_oriented_normals,
    spatial_voxel_ids,
)


class _DuckCpuTensor:
    """Minimal duck-typed tensor mimicking torch.Tensor CPU conversion without importing torch."""

    def __init__(self, arr: np.ndarray) -> None:
        self._arr = np.asarray(arr)

    def detach(self) -> "_DuckCpuTensor":
        return self

    def cpu(self) -> "_DuckCpuTensor":
        return self

    def numpy(self) -> np.ndarray:
        return self._arr


def _ref_build_rotation_col2(q: np.ndarray) -> np.ndarray:
    """Exact reference 3rd column of `utils/general_utils.py:build_rotation`."""
    q = np.asarray(q, dtype=np.float64)
    q = q / np.linalg.norm(q, axis=1, keepdims=True)
    r, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    c0 = 2.0 * (x * z + r * y)
    c1 = 2.0 * (y * z - r * x)
    c2 = 1.0 - 2.0 * (x * x + y * y)
    return np.stack([c0, c1, c2], axis=1)


def test_ast_and_hook_presence() -> None:
    adapter_path = os.path.join(REPO_ROOT, "utils", "dens_slam_adapter.py")
    src = open(adapter_path, encoding="utf-8").read()
    tree = ast.parse(src, filename=adapter_path)

    forbidden = {"torch", "rospy", "rosbag", "pycuda", "cupy", "sensor_msgs", "nav_msgs"}
    imported = set()
    max_fn_len = 0
    longest_fn = ""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.end_lineno is not None:
                fn_len = node.end_lineno - node.lineno + 1
                if fn_len > max_fn_len:
                    max_fn_len = fn_len
                    longest_fn = node.name

    assert not (imported & forbidden), f"Forbidden hard imports in adapter: {imported & forbidden}"
    assert ".cuda(" not in src, "Adapter must not contain .cuda( calls"
    assert max_fn_len <= 150, f"Function {longest_fn} length {max_fn_len} > 150"

    # Verify GaussianModel DENS-G2 hooks are present and code-health compliant
    gm_path = os.path.join(REPO_ROOT, "scene", "gaussian_model.py")
    gm_src = open(gm_path, encoding="utf-8").read()
    gm_tree = ast.parse(gm_src, filename=gm_path)
    gm_fn_lens = {}
    for node in ast.walk(gm_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno is not None:
            gm_fn_lens[node.name] = max(gm_fn_lens.get(node.name, 0), node.end_lineno - node.lineno + 1)

    required_hooks = (
        "set_dens_g2_adapter",
        "_dens_g2_active",
        "_sync_dens_g2_buffers",
        "_dens_g2_init_scales",
        "_dens_g2_on_append",
        "_dens_g2_on_prune",
        "_sample_surfel_credibility",
        "_apply_merge_normal_filter",
    )
    for fn_name in required_hooks:
        assert fn_name in gm_fn_lens, f"Missing DENS-G2 hook {fn_name} in scene/gaussian_model.py"
        assert gm_fn_lens[fn_name] <= 150, f"GaussianModel.{fn_name} length {gm_fn_lens[fn_name]} > 150"
    assert gm_fn_lens["_merge_close_points_impl"] <= 169, (
        f"_merge_close_points_impl grew past 169-line baseline: {gm_fn_lens['_merge_close_points_impl']}"
    )
    for attr in ("self._dens_g2_adapter", "self._surfel_ids", "self._visible_views", "self._surfel_kappa"):
        assert attr in gm_src, f"Missing {attr} in scene/gaussian_model.py"

    # Non-owned core files & frozen reference must remain untouched by DENS-G2
    untouched = ["replay_bridge.py", "gaussian_renderer/__init__.py"]
    diff_out = subprocess.check_output(
        ["git", "diff", "--name-only", "--", *untouched],
        cwd=REPO_ROOT,
        text=True,
    ).strip()
    assert diff_out == "", f"Non-owned core files unexpectedly modified: {diff_out}"
    print(
        f"[PASS] test_ast_and_hook_presence (adapter_max={max_fn_len} [{longest_fn}], "
        f"gm_merge={gm_fn_lens['_merge_close_points_impl']}<=169)"
    )


def test_mode_off_exact_passthrough() -> None:
    adapter = DensificationSlamAdapter(DensSlamConfig(mode="off", max_gaussians=2))
    rng = np.random.default_rng(101)
    pts = rng.normal(size=(10, 3))
    knn = np.full(10, 0.18, dtype=np.float64)

    ext = adapter.adapt_extend_init_scales(pts, knn_scales=_DuckCpuTensor(knn))
    assert ext["passthrough"] is True
    assert np.array_equal(ext["r_init"], knn)
    assert np.allclose(ext["log_scales_2d"], np.log(np.stack([knn, knn], axis=1)))

    K = np.array([[200.0, 0.0, 50.0], [0.0, 200.0, 50.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    w2c = np.eye(4, dtype=np.float64)
    pts_ext = np.array([[0.0, 0.0, -5.0], [0.0, 0.0, 3.0]], dtype=np.float64)
    cmap = np.zeros((100, 100), dtype=np.float64)  # all dynamic
    filt = adapter.filter_extend_candidates(pts_ext, [w2c], [K], [(100, 100)], [cmap], frame_step=1)
    assert filt["passthrough"] is True
    assert filt["admit_static_mask"].tolist() == [True, True]
    assert filt["reject_out_fov_mask"].tolist() == [False, False]
    assert adapter.quarantine_buffer.size() == 0

    grads = np.array([3e-4, 3e-4, 1e-4, 5e-4], dtype=np.float64)
    scales = np.array([[0.01, 0.01], [0.08, 0.08], [0.08, 0.08], [0.02, 0.02]], dtype=np.float64)
    dm = adapter.adapt_densify_masks(
        grads,
        scales,
        kappa_geom=np.array([0.1, 20.0, 20.0, 0.1]),
        static_cred=np.zeros(4),
        visible_views=np.zeros(4, dtype=np.int64),
        scene_extent=4.0,
        percent_dense=0.01,
        grad_threshold=2e-4,
    )
    assert dm["passthrough"] is True
    # Legacy rule: scale_cut = 0.04; index 0 & 3 clone, index 1 split, index 2 neither; max_gaussians ignored
    assert dm["clone_mask"].tolist() == [True, False, False, True]
    assert dm["split_mask"].tolist() == [False, True, False, False]
    assert dm["budget_capped"] is False

    quats = np.array([[1, 0, 0, 0], [0, 1, 0, 0], [1, 0, 0, 0], [0, 0, 1, 0]], dtype=np.float64)
    mg = adapter.adapt_merge_candidates(scales, np.full(4, 20.0), quats, np.array([0, 0, 1, 1]))
    assert mg["passthrough"] is True
    assert mg["accepted_groups"] == [0, 1]

    occ = adapter.track_occlusion_release(
        np.array([True, False]), np.array([0.9, 0.9]), np.array([0.2, 0.2]), np.array([True, True]), surfel_ids=[1, 2]
    )
    assert occ["passthrough"] is True and occ["released_ids"].size == 0
    print("[PASS] test_mode_off_exact_passthrough")


def test_quaternion_oriented_normals_and_merge_gating() -> None:
    rng = np.random.default_rng(202)
    q_rand = rng.normal(size=(500, 4)) * rng.uniform(0.1, 5.0, size=(500, 1))
    n_out = quaternions_to_oriented_normals(_DuckCpuTensor(q_rand))
    n_ref = _ref_build_rotation_col2(q_rand)
    max_err = float(np.max(np.abs(n_out - n_ref)))
    assert max_err < 1e-12, f"Quaternion normal mismatch: {max_err}"

    # Double cover q and -q yield identical oriented normal; 180 deg X-rot yields exact anti-parallel normal
    q_special = np.array(
        [
            [1.0, 0.0, 0.0, 0.0],       # +z
            [-1.0, 0.0, 0.0, 0.0],      # +z (SO(3) double cover)
            [0.0, 1.0, 0.0, 0.0],       # -z (180 deg about X -> opposite face!)
            [math.sqrt(0.5), 0.0, math.sqrt(0.5), 0.0],  # +x (90 deg about Y)
            [0.0, 0.0, 0.0, 0.0],       # degenerate fallback -> +z
        ],
        dtype=np.float64,
    )
    ns = quaternions_to_oriented_normals(q_special)
    assert np.allclose(ns[0], [0.0, 0.0, 1.0])
    assert np.allclose(ns[1], [0.0, 0.0, 1.0])
    assert np.allclose(ns[2], [0.0, 0.0, -1.0])
    assert np.allclose(ns[3], [1.0, 0.0, 0.0])
    assert np.allclose(ns[4], [0.0, 0.0, 1.0])

    # Oriented merge gating:
    # Group 0: parallel flat surfels with opposite quaternion sign (same +z normal), r=0.08 -> ACCEPT (flat relaxed)
    # Group 1: anti-parallel thin-wall surfels (+z vs -z), flat kappa=0.3, r=0.08 -> REJECT (must NOT merge opposite faces!)
    # Group 2: curved 90-deg edge (+z vs +x), kappa=9.0, r=0.08 -> REJECT (curved edge protected)
    # Group 3: small curved surfels (+z vs +x), kappa=9.0, r=0.03 <= 0.05 -> ACCEPT (within base merge scale)
    cfg = DensSlamConfig(
        mode="full",
        dens_cfg=DensificationConfig(base_merge_scale_m=0.05, flat_merge_scale_mult=2.0, kappa_flat_max=2.0),
    )
    adapter = DensificationSlamAdapter(cfg)
    quats = np.array(
        [
            [1.0, 0.0, 0.0, 0.0],
            [-1.0, 0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [1.0, 0.0, 0.0, 0.0],
            [math.sqrt(0.5), 0.0, math.sqrt(0.5), 0.0],
            [1.0, 0.0, 0.0, 0.0],
            [math.sqrt(0.5), 0.0, math.sqrt(0.5), 0.0],
        ],
        dtype=np.float64,
    )
    scales = np.array(
        [
            [0.08, 0.08], [0.08, 0.08],
            [0.08, 0.08], [0.08, 0.08],
            [0.08, 0.08], [0.08, 0.08],
            [0.03, 0.03], [0.03, 0.03],
        ],
        dtype=np.float64,
    )
    kappa = np.array([0.3, 0.3, 0.3, 0.3, 9.0, 9.0, 9.0, 9.0], dtype=np.float64)
    gids = np.array([0, 0, 1, 1, 2, 2, 3, 3], dtype=np.int64)

    res = adapter.adapt_merge_candidates(scales, kappa, quats, gids)
    assert res["accepted_groups"] == [0, 3], f"Unexpected accepted groups: {res['accepted_groups']}"
    assert res["accepted_flat_relaxed"] == 1
    assert res["rejected_curved"] == 2
    assert res["candidate_accept_mask"].tolist() == [True, True, False, False, False, False, True, True]

    # Exact parity check between vectorized O(N) path (>256 pts) and reference select_curvature_aware_merge_candidates
    n_par = 600
    sc_par = rng.uniform(0.01, 0.12, size=(n_par, 2))
    kg_par = rng.uniform(0.1, 6.0, size=(n_par,))
    q_par = rng.normal(size=(n_par, 4))
    gids_par = rng.integers(0, 60, size=(n_par,), dtype=np.int64)
    out_vec = adapter.adapt_merge_candidates(sc_par, kg_par, q_par, gids_par)
    out_ref = select_curvature_aware_merge_candidates(
        sc_par, kg_par, quaternions_to_oriented_normals(q_par), gids_par, cfg=cfg.dens_cfg, align_normal_signs=False
    )
    for k in ("accepted_groups", "accepted_flat_relaxed", "rejected_curved", "rejected_size"):
        assert out_vec[k] == out_ref[k], f"Vectorized merge parity mismatch on {k}: {out_vec[k]} vs {out_ref[k]}"
    print(f"[PASS] test_quaternion_oriented_normals_and_merge_gating (max_err={max_err:.2e})")


def test_credibility_fov_visibility_and_module_d_interface() -> None:
    cfg_coupled = DensSlamConfig(mode="full", credibility_source="auto")
    adapter_d = DensificationSlamAdapter(cfg_coupled)

    # Module D dict interface: {"q_hat": ..., "C_i": ...}
    # 0: static in-FoV small high grad -> CLONE
    # 1: dynamic in-FoV small high grad -> BLOCKED (0% leak)
    # 2: static out-of-FoV (vis=0) high grad -> BLOCKED (0% leak)
    # 3: borderline cred (0.60 < 0.65) -> BLOCKED
    # 4: static in-FoV curved large borderline grad -> boosted SPLIT
    grads = np.array([4e-4, 1e-3, 1e-3, 1e-3, 1.3e-4], dtype=np.float64)
    scales = np.array([[0.01, 0.01], [0.01, 0.01], [0.05, 0.05], [0.01, 0.01], [0.08, 0.08]], dtype=np.float64)
    kappa = np.array([0.2, 0.2, 0.2, 0.2, 12.0], dtype=np.float64)
    mod_d_payload = {"q_hat": _DuckCpuTensor(np.array([0.92, 0.15, 0.95, 0.60, 0.90])), "C_i": 0.78}
    vis = np.array([2, 3, 0, 2, 2], dtype=np.int64)

    out_d = adapter_d.adapt_densify_masks(
        grads, scales, kappa_geom=kappa, static_cred=mod_d_payload, visible_views=vis, scene_extent=4.0, percent_dense=0.01
    )
    assert out_d["clone_mask"].tolist() == [True, False, False, False, False]
    assert out_d["split_mask"].tolist() == [False, False, False, False, True]
    assert not bool(out_d["clone_mask"][1] or out_d["split_mask"][1])
    assert not bool(out_d["clone_mask"][2] or out_d["split_mask"][2])

    # Isolated G ablation (ABL-DBG): credibility_source='uniform' ignores Module D q_hat -> uniform 1.0,
    # while STILL suppressing out-of-FoV (index 2, vis=0) 100%!
    adapter_iso = DensificationSlamAdapter(DensSlamConfig(mode="full", credibility_source="uniform"))
    out_iso = adapter_iso.adapt_densify_masks(
        grads, scales, kappa_geom=kappa, static_cred=mod_d_payload, visible_views=vis, scene_extent=4.0, percent_dense=0.01
    )
    assert out_iso["clone_mask"].tolist() == [True, True, False, True, False]
    assert out_iso["split_mask"].tolist() == [False, False, False, False, True]

    # Direct static_cred=None in auto mode falls back cleanly to uniform 1.0
    q_unif = extract_static_credibility(None, expected_len=5, credibility_source="auto")
    assert np.all(q_unif == 1.0)

    # Strict credibility_source='module_d' accepts valid Module D payload and fails fast on None/missing q_hat
    adapter_mod_d = DensificationSlamAdapter(DensSlamConfig(mode="full", credibility_source="module_d"))
    out_md = adapter_mod_d.adapt_densify_masks(
        grads, scales, kappa_geom=kappa, static_cred=mod_d_payload, visible_views=vis, scene_extent=4.0, percent_dense=0.01
    )
    assert out_md["clone_mask"].tolist() == out_d["clone_mask"].tolist()
    assert out_md["split_mask"].tolist() == out_d["split_mask"].tolist()
    for bad_cred in (None, {"C_i": 0.8}):
        raised = False
        try:
            adapter_mod_d.adapt_densify_masks(
                grads, scales, kappa_geom=kappa, static_cred=bad_cred, visible_views=vis, scene_extent=4.0, percent_dense=0.01
            )
        except ValueError:
            raised = True
        assert raised, f"credibility_source='module_d' must reject {bad_cred!r}"

    # Frustum extend filter with Module D dict map
    K = np.array([[200.0, 0.0, 50.0], [0.0, 200.0, 50.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    w2c = np.eye(4, dtype=np.float64)
    cmap = np.full((100, 100), 0.9, dtype=np.float64)
    cmap[:30, :30] = 0.2
    pts = np.array([[0.0, 0.0, 3.0], [-0.6, -0.6, 3.0], [0.0, 0.0, -3.0]], dtype=np.float64)
    f_d = adapter_d.filter_extend_candidates(pts, [w2c], [K], [(100, 100)], [{"q_hat": cmap}], frame_step=1)
    assert f_d["admit_static_mask"].tolist() == [True, False, False]
    assert f_d["quarantine_mask"].tolist() == [False, True, False]
    assert f_d["reject_out_fov_mask"].tolist() == [False, False, True]
    assert f_d["admit_xyz"].shape == (1, 3)

    f_md = adapter_mod_d.filter_extend_candidates(pts, [w2c], [K], [(100, 100)], [{"q_hat": cmap}], frame_step=1)
    assert f_md["admit_static_mask"].tolist() == [True, False, False]
    for bad_maps in (None, [None], [{"C_i": 0.9}]):
        raised = False
        try:
            adapter_mod_d.filter_extend_candidates(pts, [w2c], [K], [(100, 100)], bad_maps, frame_step=2)
        except ValueError:
            raised = True
        assert raised, f"credibility_source='module_d' must reject static_cred_maps={bad_maps!r}"

    f_iso = adapter_iso.filter_extend_candidates(pts, [w2c], [K], [(100, 100)], [{"q_hat": cmap}], frame_step=1)
    assert f_iso["admit_static_mask"].tolist() == [True, True, False]
    assert f_iso["reject_out_fov_mask"].tolist() == [False, False, True]
    print("[PASS] test_credibility_fov_visibility_and_module_d_interface")


def test_budget_conservation_and_id_tracking() -> None:
    cfg = DensSlamConfig(
        mode="full",
        max_gaussians=1020,
        recovery_priority_bonus=50.0,
        dens_cfg=DensificationConfig(quarantine_confirm_hits=2, quarantine_max_age=3, tau_static_spawn=0.55),
    )
    adapter = DensificationSlamAdapter(cfg)
    ids = adapter.id_tracker.reset(1000)
    assert ids.shape == (1000,) and ids[0] == 1 and ids[-1] == 1000

    # Occlude surfel ID 777 at t=1, release at t=2 with high residual -> enters active recovery priority set
    dyn1 = np.zeros(1000, dtype=bool)
    dyn1[776] = True  # ID 777
    obs = np.ones(1000, dtype=bool)
    r1 = adapter.track_occlusion_release(dyn1, np.full(1000, 0.9), np.zeros(1000), obs, surfel_ids=ids)
    assert r1["released_ids"].size == 0 and r1["occluded_count"] == 1
    r2 = adapter.track_occlusion_release(
        np.zeros(1000, dtype=bool), np.full(1000, 0.9), np.where(ids == 777, 0.20, 0.01), obs, surfel_ids=ids
    )
    assert r2["released_ids"].tolist() == [777]
    assert r2["occluded_count"] == 0

    # Trigger 150 densify candidates when headroom = 20 (1020 - 1000)
    grads = np.zeros(1000, dtype=np.float64)
    grads[:150] = np.linspace(3e-4, 9e-4, 150)
    grads[776] = 2.5e-4  # Lower raw grad than top 150, but boosted by occlusion-release recovery bonus!
    scales = np.full((1000, 2), 0.01, dtype=np.float64)
    scales[50:150] = 0.08  # split candidates
    dm = adapter.adapt_densify_masks(
        grads,
        scales,
        kappa_geom=np.full(1000, 0.5),
        static_cred=np.ones(1000),
        visible_views=np.ones(1000, dtype=np.int64),
        scene_extent=4.0,
        percent_dense=0.01,
        current_n=1000,
        max_gaussians=1020,
        split_n=2,
        surfel_ids=ids,
    )
    assert dm["budget_capped"] is True
    n_c = int(np.count_nonzero(dm["clone_mask"]))
    n_s = int(np.count_nonzero(dm["split_mask"]))
    assert 1000 + n_c + n_s == 1020, f"Budget cap violated: 1000 + {n_c} + {n_s}"
    assert bool(dm["clone_mask"][776]), "Occlusion-released recovery surfel 777 must win budget priority"

    # At/over budget cap (headroom = 0) -> strict 0 additions
    dm_zero = adapter.adapt_densify_masks(
        grads, scales, kappa_geom=np.full(1000, 0.5), current_n=1020, max_gaussians=1020
    )
    assert dm_zero["budget_capped"] is True and dm_zero["net_added"] == 0

    # PersistentIdTracker lifecycle invariants (extend -> clone -> split -> prune -> merge)
    tracker = PersistentIdTracker()
    tracker.reset(10)
    tracker.on_extend(3)  # 13
    c_mask = np.zeros(13, dtype=bool)
    c_mask[[0, 2]] = True
    tracker.on_clone(c_mask)  # 15
    s_mask = np.zeros(15, dtype=bool)
    s_mask[[1, 4]] = True
    tracker.on_split(s_mask, split_n=2)  # 15 - 2 + 4 = 17
    p_mask = np.zeros(17, dtype=bool)
    p_mask[[0, 1, 2]] = True
    tracker.on_prune(p_mask)  # 14
    m_mask = np.zeros(14, dtype=bool)
    m_mask[[0, 1, 2, 3]] = True
    tracker.on_merge(m_mask, n_appended=1)  # 14 - 4 + 1 = 11
    final_ids = tracker.current_ids()
    assert final_ids.shape == (11,) and len(set(final_ids.tolist())) == 11

    # Stateless spatial_voxel_ids fallback under camera motion / row permutation
    pts_a = np.array([[1.02, -0.51, 3.03], [4.11, 2.04, 1.01]], dtype=np.float64)
    pts_b = np.array([[4.12, 2.03, 1.02], [1.03, -0.52, 3.04]], dtype=np.float64)  # swapped order, same 5cm voxels
    assert set(spatial_voxel_ids(pts_a, 0.05).tolist()) == set(spatial_voxel_ids(pts_b, 0.05).tolist())

    # DelayedFusionBuffer same-frame dedup, promotion, expiry & concurrency
    q_errors: List[Exception] = []
    qbuf = adapter.quarantine_buffer
    qbuf.reset()
    s1 = qbuf.step(np.array([[1.00, 0.0, 2.0], [1.01, 0.0, 2.0]]), np.array([0.85, 0.90]), frame_step=1)
    assert s1["promoted_count"] == 0 and s1["buffer_size"] == 1
    s2 = qbuf.step(np.array([[1.005, 0.0, 2.0], [5.0, 0.0, 2.0]]), np.array([0.85, 0.2]), frame_step=2)
    assert s2["promoted_count"] == 1 and s2["buffer_size"] == 1
    s3 = qbuf.step(np.zeros((0, 3)), np.zeros((0,)), frame_step=6)
    assert s3["expired_count"] == 1 and s3["buffer_size"] == 0

    def worker(tid: int) -> None:
        try:
            for k in range(15):
                qbuf.step(np.array([[20.0 + tid, 0.0, 3.0]]), np.array([0.2]), frame_step=10 + k)
                _ = adapter.track_occlusion_release(
                    np.array([k % 2 == 0]), np.array([0.85]), np.array([0.1]), np.array([True]), surfel_ids=[9000 + tid]
                )
        except Exception as exc:
            q_errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not q_errors, f"Concurrency errors: {q_errors}"
    print("[PASS] test_budget_conservation_and_id_tracking")


def test_cpu_latency_budget() -> None:
    rng = np.random.default_rng(303)
    adapter = DensificationSlamAdapter(DensSlamConfig(mode="full", max_gaussians=120000))

    # 1. extend curvature-adaptive init scales (2,000 new surface points: half plane, half cylinder)
    n_half = 1000
    plane_xy = rng.uniform(-4.0, 4.0, size=(n_half, 2))
    plane_pts = np.column_stack([plane_xy, rng.normal(0.0, 0.002, size=(n_half,))])
    th = rng.uniform(0.0, 2.0 * np.pi, size=(n_half,))
    zz = rng.uniform(-2.0, 2.0, size=(n_half,))
    cyl_pts = np.column_stack([0.25 * np.cos(th) + 6.0, 0.25 * np.sin(th), zz])
    pts_2k = np.vstack([plane_pts, cyl_pts])
    knn_2k = rng.uniform(0.01, 0.15, size=(2000,))

    # Verify exact parity with reference compute_curvature_adaptive_init_scales
    out_fast = adapter.adapt_extend_init_scales(pts_2k, knn_scales=knn_2k)
    out_ref = compute_curvature_adaptive_init_scales(pts_2k, knn_scales=knn_2k, cfg=adapter.cfg.dens_cfg)
    assert float(np.max(np.abs(out_fast["r_init"] - out_ref["r_init"]))) < 1e-12
    assert float(np.max(np.abs(out_fast["kappa_geom"] - out_ref["kappa_geom"]))) < 1e-12

    t_init: List[float] = []
    for _ in range(25):
        t0 = time.perf_counter()
        _ = adapter.adapt_extend_init_scales(pts_2k, knn_scales=knn_2k)
        t_init.append((time.perf_counter() - t0) * 1000.0)

    # 2. extend frustum + credibility filter (2,000 pts x 32 window cameras)
    K = np.array([[260.0, 0.0, 160.0], [0.0, 260.0, 120.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    w2cs = [np.eye(4, dtype=np.float64) for _ in range(32)]
    ks = [K for _ in range(32)]
    hws = [(240, 320) for _ in range(32)]
    cmaps = [np.full((240, 320), 0.9, dtype=np.float64) for _ in range(32)]
    pts_fov = rng.uniform([-2.0, -2.0, 1.0], [2.0, 2.0, 12.0], size=(2000, 3))
    _ = adapter.filter_extend_candidates(pts_fov, w2cs, ks, hws, cmaps, frame_step=1, use_quarantine=True)
    t_fov: List[float] = []
    for step in range(2, 27):
        t0 = time.perf_counter()
        _ = adapter.filter_extend_candidates(pts_fov, w2cs, ks, hws, cmaps, frame_step=step, use_quarantine=True)
        t_fov.append((time.perf_counter() - t0) * 1000.0)

    # 3. densify gated masks + budget cap (100,000 surfels)
    n_s = 100000
    grads = rng.uniform(0.0, 5e-4, size=(n_s,))
    scales = rng.uniform(0.005, 0.12, size=(n_s, 2))
    kappa = rng.uniform(0.05, 10.0, size=(n_s,))
    cred = rng.uniform(0.0, 1.0, size=(n_s,))
    vis = rng.integers(0, 5, size=(n_s,), dtype=np.int64)
    _ = adapter.adapt_densify_masks(grads, scales, kappa_geom=kappa, static_cred=cred, visible_views=vis, scene_extent=5.0)
    t_dens: List[float] = []
    for _ in range(25):
        t0 = time.perf_counter()
        _ = adapter.adapt_densify_masks(
            grads, scales, kappa_geom=kappa, static_cred=cred, visible_views=vis, scene_extent=5.0, current_n=100000
        )
        t_dens.append((time.perf_counter() - t0) * 1000.0)

    # 4. oriented-normal merge gating (20,000 surfels in 1,000 voxel groups)
    n_m = 20000
    sc_m = rng.uniform(0.01, 0.10, size=(n_m, 2))
    kg_m = rng.uniform(0.1, 6.0, size=(n_m,))
    q_m = rng.normal(size=(n_m, 4))
    gids_m = rng.integers(0, 1000, size=(n_m,), dtype=np.int64)
    _ = adapter.adapt_merge_candidates(sc_m, kg_m, q_m, gids_m)
    t_merge: List[float] = []
    for _ in range(15):
        t0 = time.perf_counter()
        _ = adapter.adapt_merge_candidates(sc_m, kg_m, q_m, gids_m)
        t_merge.append((time.perf_counter() - t0) * 1000.0)

    p95_init = float(np.percentile(t_init, 95))
    p95_fov = float(np.percentile(t_fov, 95))
    p95_dens = float(np.percentile(t_dens, 95))
    p95_merge = float(np.percentile(t_merge, 95))

    print(
        f"[LATENCY] init_2k mean={np.mean(t_init):.2f}ms P95={p95_init:.2f}ms | "
        f"fov_2kx32 mean={np.mean(t_fov):.2f}ms P95={p95_fov:.2f}ms | "
        f"densify_100k mean={np.mean(t_dens):.2f}ms P95={p95_dens:.2f}ms | "
        f"merge_20k mean={np.mean(t_merge):.2f}ms P95={p95_merge:.2f}ms"
    )
    assert p95_init <= 15.0, f"init_2k P95 {p95_init:.2f}ms > 15.0ms"
    assert p95_fov <= 15.0, f"fov_2kx32 P95 {p95_fov:.2f}ms > 15.0ms"
    assert p95_dens <= 15.0, f"densify_100k P95 {p95_dens:.2f}ms > 15.0ms"
    assert p95_merge <= 15.0, f"merge_20k P95 {p95_merge:.2f}ms > 15.0ms"
    print("[PASS] test_cpu_latency_budget")


def _load_gaussian_model_cpu():
    """Load `scene/gaussian_model.py` directly on pure CPU without importing ROS `scene/__init__.py`."""
    import torch  # noqa: WPS433 (local import keeps top-level pure-numpy)

    if "simple_knn" not in sys.modules:
        sk_pkg = types.ModuleType("simple_knn")
        sk_c = types.ModuleType("simple_knn._C")
        sk_c.distCUDA2 = lambda pts: torch.full((pts.shape[0],), 0.01, dtype=pts.dtype, device=pts.device)
        sk_pkg._C = sk_c
        sys.modules["simple_knn"] = sk_pkg
        sys.modules["simple_knn._C"] = sk_c
    if "plyfile" not in sys.modules and importlib.util.find_spec("plyfile") is None:
        ply_mod = types.ModuleType("plyfile")
        ply_mod.PlyData = object
        ply_mod.PlyElement = object
        sys.modules["plyfile"] = ply_mod

    gm_path = os.path.join(REPO_ROOT, "scene", "gaussian_model.py")
    spec = importlib.util.spec_from_file_location("gaussian_model_dens_g2_cpu", gm_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.GaussianModel, torch


def test_gaussian_model_hook_wiring_and_off_passthrough() -> None:
    GaussianModel, torch = _load_gaussian_model_cpu()
    gm = GaussianModel(sh_degree=0)
    n = 8
    gm._xyz = torch.nn.Parameter(torch.zeros((n, 3), dtype=torch.float32))
    gm._features_dc = torch.nn.Parameter(torch.zeros((n, 1, 3), dtype=torch.float32))
    gm._features_rest = torch.nn.Parameter(torch.zeros((n, 0, 3), dtype=torch.float32))
    gm._opacity = torch.nn.Parameter(torch.zeros((n, 1), dtype=torch.float32))
    gm._scaling = torch.nn.Parameter(torch.full((n, 2), math.log(0.08), dtype=torch.float32))
    gm._rotation = torch.nn.Parameter(
        torch.tensor(
            [
                [1.0, 0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0, 0.0],
                [0.0, 1.0, 0.0, 0.0],  # anti-parallel -Z
                [1.0, 0.0, 0.0, 0.0],
                [0.9486833, 0.0, 0.3162278, 0.0],
                [1.0, 0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0, 0.0],
            ],
            dtype=torch.float32,
        )
    )
    gm.xyz_gradient_accum = torch.zeros((n, 1), dtype=torch.float32)
    gm.denom = torch.zeros((n, 1), dtype=torch.float32)
    gm.max_radii2D = torch.zeros((n,), dtype=torch.float32)
    gm.optimizer = torch.optim.Adam(
        [
            {"params": [gm._xyz], "lr": 1e-3, "name": "xyz"},
            {"params": [gm._features_dc], "lr": 1e-3, "name": "f_dc"},
            {"params": [gm._features_rest], "lr": 1e-3, "name": "f_rest"},
            {"params": [gm._opacity], "lr": 1e-3, "name": "opacity"},
            {"params": [gm._scaling], "lr": 1e-3, "name": "scaling"},
            {"params": [gm._rotation], "lr": 1e-3, "name": "rotation"},
        ]
    )

    # 1. Default adapter=None & mode='off' exact passthrough
    assert gm._dens_g2_adapter is None and not gm._dens_g2_active()
    assert gm._surfel_ids is None and gm._visible_views is None
    off_adapter = DensificationSlamAdapter(DensSlamConfig(mode="off"))
    gm.set_dens_g2_adapter(off_adapter)
    assert not gm._dens_g2_active() and gm._surfel_ids is None and gm._visible_views is None

    log_s_in = torch.full((4, 2), math.log(0.15), dtype=torch.float32)
    log_s_out, kap_out = gm._dens_g2_init_scales(np.zeros((4, 3), dtype=np.float32), log_s_in)
    assert log_s_out is log_s_in and kap_out is None

    cand_idx = torch.arange(n, dtype=torch.int64)
    inverse = torch.tensor([0, 0, 1, 1, 2, 2, 3, 3], dtype=torch.int64)
    counts = torch.tensor([2, 2, 2, 2], dtype=torch.float32)
    keep_off = torch.ones(4, dtype=torch.bool)
    rej_off = torch.zeros(4, dtype=torch.bool)
    keep_off2, rej_off2 = gm._apply_merge_normal_filter(
        cand_idx, inverse, counts, 4, keep_off.clone(), rej_off.clone(), gm.get_scaling, gm._rotation, 0.0
    )
    assert keep_off2.tolist() == [True, True, True, True] and rej_off2.tolist() == [False, False, False, False]

    # 2. Active mode='full' wiring on GaussianModel (pure CPU tensors)
    full_cfg = DensSlamConfig(
        mode="full",
        credibility_source="module_d",
        dens_cfg=DensificationConfig(base_merge_scale_m=0.05, flat_merge_scale_mult=2.0, kappa_flat_max=2.0),
    )
    full_adapter = DensificationSlamAdapter(full_cfg)
    gm.set_dens_g2_adapter(full_adapter)
    assert gm._dens_g2_active()
    assert gm._surfel_ids.shape == (n,) and gm._visible_views.shape == (n,) and gm._surfel_kappa.shape == (n,)
    assert gm._surfel_ids.tolist() == list(range(1, n + 1))

    # Curvature-bounded init scale hook shrinks cylinder scales relative to flat plane
    rng = np.random.default_rng(77)
    th = rng.uniform(0.0, 2.0 * np.pi, size=400)
    cyl_pts = np.column_stack([0.10 * np.cos(th), 0.10 * np.sin(th), rng.uniform(-1.0, 1.0, size=400)])
    cyl_log_s, cyl_kap = gm._dens_g2_init_scales(cyl_pts, torch.full((400, 2), math.log(0.15), dtype=torch.float32))
    assert float(torch.exp(cyl_log_s).median().item()) < 0.12
    assert float(cyl_kap.median().item()) > 1.0

    # add_densification_stats increments _visible_views strictly on update_filter
    vs_pts = torch.zeros((n, 3), dtype=torch.float32, requires_grad=True)
    vs_pts.grad = torch.ones((n, 3), dtype=torch.float32) * 1e-3
    upd = torch.tensor([True, False, True, False, True, False, False, True], dtype=torch.bool)
    gm.add_densification_stats(vs_pts, upd)
    assert gm._visible_views.tolist() == [1, 0, 1, 0, 1, 0, 0, 1]

    # Oriented-normal merge filter: group 0 (+Z,+Z flat) accepted; group 1 (+Z,-Z anti-parallel) & group 2 (curved) rejected
    gm._surfel_kappa = torch.tensor([0.3, 0.3, 0.3, 0.3, 8.0, 8.0, 0.3, 0.3], dtype=torch.float32)
    gm._scaling.data[6:8] = math.log(0.03)  # small group 3 <= 0.05 -> accepted
    keep_on, rej_on = gm._apply_merge_normal_filter(
        cand_idx, inverse, counts, 4, torch.ones(4, dtype=torch.bool), torch.zeros(4, dtype=torch.bool),
        gm.get_scaling, gm._rotation, 0.0,
    )
    assert keep_on.tolist() == [True, False, False, True], f"Unexpected keep_on: {keep_on.tolist()}"
    assert rej_on.tolist() == [False, True, True, False], f"Unexpected rej_on: {rej_on.tolist()}"

    # 2D camera q_hat sampling hook (_sample_surfel_credibility)
    gm._xyz.data = torch.tensor(
        [
            [0.0, 0.0, 3.0],    # center -> pixel (50, 50) -> 0.9
            [-0.6, -0.6, 3.0],  # top-left -> pixel (10, 10) -> 0.2
            [0.0, 0.0, -3.0],   # behind cam -> default 1.0
            [0.0, 0.0, 3.0],
            [0.0, 0.0, 3.0],
            [0.0, 0.0, 3.0],
            [0.0, 0.0, 3.0],
            [0.0, 0.0, 3.0],
        ],
        dtype=torch.float32,
    )
    q_map = np.full((100, 100), 0.9, dtype=np.float32)
    q_map[:30, :30] = 0.2
    mock_cam = types.SimpleNamespace(
        world_view_transform=torch.eye(4, dtype=torch.float32),
        intrinsics={"fx": 200.0, "fy": 200.0, "cx": 50.0, "cy": 50.0, "width": 100.0, "height": 100.0},
        cred_q_hat=q_map,
    )
    sampled = gm._sample_surfel_credibility(None, mock_cam)
    assert abs(float(sampled[0].item()) - 0.9) < 1e-5
    assert abs(float(sampled[1].item()) - 0.2) < 1e-5
    assert abs(float(sampled[2].item()) - 1.0) < 1e-5

    # Append & prune keep _surfel_ids, _visible_views, _surfel_kappa, and id_tracker aligned
    gm._dens_g2_on_append(2, inherited_kappa=torch.tensor([1.5, 2.5], dtype=torch.float32), device=gm._xyz.device)
    assert gm._surfel_ids.shape == (10,) and full_adapter.id_tracker.current_ids().shape == (10,)
    gm._surfel_ids = gm._surfel_ids[:n]
    gm._visible_views = gm._visible_views[:n]
    gm._surfel_kappa = gm._surfel_kappa[:n]
    full_adapter.id_tracker.reset(n)
    prune_mask = torch.tensor([False, True, False, True, False, False, False, False], dtype=torch.bool)
    gm.prune_points(prune_mask)
    assert gm.get_xyz.shape[0] == 6
    assert gm._surfel_ids.shape == (6,) and gm._visible_views.shape == (6,) and gm._surfel_kappa.shape == (6,)
    assert gm._surfel_ids.tolist() == [1, 3, 5, 6, 7, 8]
    assert full_adapter.id_tracker.current_ids().tolist() == [1, 3, 5, 6, 7, 8]
    print("[PASS] test_gaussian_model_hook_wiring_and_off_passthrough")


def test_dens_g3_grad_gated_split_and_from_args() -> None:
    # 1. DensSlamConfig.from_args defaults match legacy OFF / DENS-G2 exactly
    cfg_none = DensSlamConfig.from_args(None)
    assert cfg_none.mode == "off"
    assert cfg_none.dens_cfg.r_max_m == 0.20
    assert cfg_none.dens_cfg.split_require_grad_ratio == 0.0

    # Custom DENS-G3 CLI args via from_args
    ns = types.SimpleNamespace(
        dens_g2_mode="full",
        dens_g2_credibility_source="uniform",
        dens_g2_e_tol_m=0.035,
        dens_g2_r_max_m=0.50,
        dens_g2_tau_static_densify=0.65,
        dens_g2_max_gaussians=593098,
        dens_g2_quarantine_hits=2,
        dens_g2_split_grad_ratio=0.5,
    )
    cfg_g3 = DensSlamConfig.from_args(ns)
    assert cfg_g3.mode == "full" and cfg_g3.credibility_source == "uniform"
    assert cfg_g3.max_gaussians == 593098
    assert cfg_g3.dens_cfg.e_tol_m == 0.035
    assert cfg_g3.dens_cfg.r_max_m == 0.50
    assert cfg_g3.dens_cfg.split_require_grad_ratio == 0.5

    # Verify custom r_max_m=0.50 allows flat background surfels to exceed old 0.20m ceiling
    xs, ys = np.meshgrid(np.linspace(-10.0, 10.0, 20), np.linspace(-10.0, 10.0, 20))
    flat_pts = np.stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)], axis=1)
    big_knn = np.full(flat_pts.shape[0], 0.45, dtype=np.float64)
    ad_g2 = DensificationSlamAdapter(DensSlamConfig(mode="full", dens_cfg=DensificationConfig(e_tol_m=0.02, r_max_m=0.20)))
    ad_g3 = DensificationSlamAdapter(cfg_g3)
    out_g2_s = ad_g2.adapt_extend_init_scales(flat_pts, knn_scales=big_knn)
    out_g3_s = ad_g3.adapt_extend_init_scales(flat_pts, knn_scales=big_knn)
    assert float(np.median(out_g2_s["r_init"])) <= 0.20 + 1e-9
    assert float(np.median(out_g3_s["r_init"])) >= 0.44

    # 2. split_require_grad_ratio=0.0 (legacy) vs 0.5 (DENS-G3) suppresses zero/low-grad split storms
    # Surfel 0: zero grad, high e_geom (curved) -> splits at ratio=0.0, SUPPRESSED at ratio=0.5
    # Surfel 1: zero grad, high aniso (aniso=8) -> splits at ratio=0.0, SUPPRESSED at ratio=0.5
    # Surfel 2: low grad (0.4*grad_base=8e-5), flat aniso=8 (no curv boost) -> SUPPRESSED at ratio=0.5
    # Surfel 3: active grad (0.6*grad_base=1.2e-4), aniso=8 -> SPLITS at ratio=0.5
    # Surfel 4: active grad (0.45*grad_base=9e-5) with curv_boost (eff_grad > 0.5*grad_base) -> SPLITS at ratio=0.5
    # Surfel 5: high grad (3e-4), large flat -> SPLITS at both
    grads = np.array([0.0, 0.0, 8e-5, 1.2e-4, 9e-5, 3e-4], dtype=np.float64)
    scales = np.array(
        [[0.08, 0.08], [0.08, 0.01], [0.08, 0.01], [0.08, 0.01], [0.08, 0.08], [0.08, 0.08]],
        dtype=np.float64,
    )
    kappa = np.array([15.0, 0.1, 0.1, 0.1, 15.0, 0.1], dtype=np.float64)
    vis = np.ones(6, dtype=np.int64)
    cred = np.ones(6, dtype=np.float64)

    res_legacy = ad_g2.adapt_densify_masks(
        grads, scales, kappa_geom=kappa, static_cred=cred, visible_views=vis, scene_extent=4.0, percent_dense=0.01
    )
    assert res_legacy["split_mask"].tolist() == [True, True, True, True, True, True]

    res_g3 = ad_g3.adapt_densify_masks(
        grads, scales, kappa_geom=kappa, static_cred=cred, visible_views=vis, scene_extent=4.0, percent_dense=0.01
    )
    assert res_g3["split_mask"].tolist() == [False, False, False, True, True, True]

    # Mode='off' with from_args(split_grad_ratio=0.5) stays exact passthrough
    ns_off = types.SimpleNamespace(dens_g2_mode="off", dens_g2_r_max_m=0.50, dens_g2_split_grad_ratio=0.5)
    ad_off = DensificationSlamAdapter(DensSlamConfig.from_args(ns_off))
    off_s = ad_off.adapt_extend_init_scales(flat_pts[:4], knn_scales=big_knn[:4])
    assert off_s["passthrough"] is True and np.array_equal(off_s["r_init"], big_knn[:4])

    # Validation rejects negative split_require_grad_ratio
    raised = False
    try:
        DensSlamConfig.from_args(types.SimpleNamespace(dens_g2_mode="full", dens_g2_split_grad_ratio=-0.1))
    except ValueError:
        raised = True
    assert raised, "Negative dens_g2_split_grad_ratio must raise ValueError"
    print("[PASS] test_dens_g3_grad_gated_split_and_from_args")


def main() -> None:
    test_ast_and_hook_presence()
    test_mode_off_exact_passthrough()
    test_quaternion_oriented_normals_and_merge_gating()
    test_credibility_fov_visibility_and_module_d_interface()
    test_budget_conservation_and_id_tracking()
    test_dens_g3_grad_gated_split_and_from_args()
    test_gaussian_model_hook_wiring_and_off_passthrough()
    test_cpu_latency_budget()
    print("ALL DENS-G2 CPU ADAPTER TESTS PASSED")


if __name__ == "__main__":
    main()
