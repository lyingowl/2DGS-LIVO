#!/usr/bin/env python3
"""Pure-CPU verification suite for CRED-D2 (`utils/cred_slam_adapter.py` + core hooks).

Checks:
  1. AST & hygiene: 0 torch/CUDA/ROS imports, all functions <= 150 lines in adapter,
     hook-presence & AST contract verification in `ros_bridge.py` and `scene/__init__.py`.
  2. `mode='off'` & `cred_adapter=None` exact passthrough (0 overhead, None/identity, no cv2 mutation).
  3. Core-hook behavioral parity: odom de-sawtooth gating (ON vs OFF), `return_cpu_points`
     toggle contract, train-only (`not is_test_frame`) zero test-leakage invariant, fail-open guard.
  4. Synthetic keyframe + sparse LiDAR pointcloud sequence -> `q_hat`, `states`, `C_i`
     contracts + Module B (`utils/sched_budget.py`) credibility handoff + empty-depth fallback.
  5. Real frozen D02 sequence (`output/graduation/diag_d/d02_eval_pairs.npz`, 320x240)
     streaming through `SlamCredibilityAdapter` + pinned 1-thread CPU latency P95 <= 20.0 ms.
  6. Multi-threaded concurrency safety across 4 worker threads.
"""
from __future__ import annotations

import ast
import csv
import os
import sys
import tempfile
import threading
import time
import types

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from scipy.stats import rankdata  # noqa: E402

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from utils.cred_slam_adapter import (  # noqa: E402
    CRED_LOG_CSV_FIELDS,
    STATE_DYNAMIC,
    STATE_STATIC,
    STATE_UNCERTAIN,
    CredibilityAdapterConfig,
    SlamCredibilityAdapter,
    build_credibility_adapter,
    project_points_to_depth_cpu,
)
try:
    from utils.sched_budget import ForgettingAwareReplayPool, ThreeTierBudgetScheduler  # noqa: E402
except ModuleNotFoundError as _exc:
    if _exc.name != "rospy":
        raise
    _scene_pkg = types.ModuleType("scene")
    _scene_pkg.__path__ = [os.path.join(REPO_ROOT, "scene")]  # type: ignore[attr-defined]
    sys.modules["scene"] = _scene_pkg
    from utils.sched_budget import ForgettingAwareReplayPool, ThreeTierBudgetScheduler  # noqa: E402


def _find_method(tree: ast.AST, class_name: str, method_name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == method_name:
                    return item
    raise AssertionError(f"Method {class_name}.{method_name} not found")


def _default_for_arg(fn: ast.FunctionDef, arg_name: str) -> ast.AST:
    all_args = list(fn.args.args)
    defaults = list(fn.args.defaults)
    offset = len(all_args) - len(defaults)
    for idx, arg in enumerate(all_args):
        if arg.arg == arg_name:
            assert idx >= offset, f"Argument {arg_name!r} in {fn.name} must have a default value"
            return defaults[idx - offset]
    raise AssertionError(f"Argument {arg_name!r} not found in {fn.name}")


def test_ast_zero_deps_and_core_hook_presence() -> None:
    adapter_path = os.path.join(REPO_ROOT, "utils", "cred_slam_adapter.py")
    src = open(adapter_path, encoding="utf-8").read()
    tree = ast.parse(src, filename=adapter_path)
    forbidden = {"torch", "rospy", "rosbag", "pycuda", "cupy", "sensor_msgs", "nav_msgs"}
    imported = set()
    max_fn_len = 0
    fn_lengths = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.end_lineno is not None:
                length = node.end_lineno - node.lineno + 1
                max_fn_len = max(max_fn_len, length)
                fn_lengths.append((node.name, length))
    overlap = imported & forbidden
    assert not overlap, f"Forbidden GPU/ROS imports in cred_slam_adapter.py: {overlap}"
    assert ".cuda(" not in src, "Unexpected .cuda( call in pure-CPU adapter"
    assert max_fn_len <= 150, f"Longest function {max_fn_len} exceeds 150 lines: {fn_lengths}"

    # Verify ros_bridge.py hook presence & default-None/False signatures
    rb_path = os.path.join(REPO_ROOT, "ros_bridge.py")
    rb_src = open(rb_path, encoding="utf-8").read()
    rb_tree = ast.parse(rb_src, filename=rb_path)
    rb_init = _find_method(rb_tree, "SLAMDataBridge", "__init__")
    assert isinstance(_default_for_arg(rb_init, "cred_adapter"), ast.Constant)
    assert _default_for_arg(rb_init, "cred_adapter").value is None
    rb_sync = _find_method(rb_tree, "SLAMDataBridge", "_sync_callback_impl")
    rb_sync_src = ast.get_source_segment(rb_src, rb_sync) or ""
    assert "accept_odom_stamp" in rb_sync_src and "_cred.enabled" in rb_sync_src
    rb_depth = _find_method(rb_tree, "SLAMDataBridge", "get_lidar_depth_with_metadata")
    assert _default_for_arg(rb_depth, "return_cpu_points").value is False
    rb_depth_src = ast.get_source_segment(rb_src, rb_depth) or ""
    assert "return _as_return(depth, points_np)" in rb_depth_src

    # Verify scene/__init__.py hook presence, default-None signature, train-only & outside _cameras_lock
    sc_path = os.path.join(REPO_ROOT, "scene", "__init__.py")
    sc_src = open(sc_path, encoding="utf-8").read()
    sc_tree = ast.parse(sc_src, filename=sc_path)
    sc_init = _find_method(sc_tree, "CameraProvider", "__init__")
    assert _default_for_arg(sc_init, "cred_adapter").value is None
    sc_ingest = _find_method(sc_tree, "CameraProvider", "_ingest_loop_impl")
    sc_ingest_src = ast.get_source_segment(sc_src, sc_ingest) or ""
    assert "process_keyframe" in sc_ingest_src and "attach_to_camera" in sc_ingest_src
    assert "if _cred_on and not is_test_frame:" in sc_ingest_src
    assert "return_cpu_points" in sc_ingest_src
    # Confirm process_keyframe call sits strictly AFTER the `_cameras_lock` with-block
    lock_with = next(
        n for n in ast.walk(sc_ingest)
        if isinstance(n, ast.With) and "_cameras_lock" in (ast.get_source_segment(sc_src, n) or "")
    )
    cred_calls = [
        n for n in ast.walk(sc_ingest)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "process_keyframe"
    ]
    assert len(cred_calls) == 1 and cred_calls[0].lineno > (lock_with.end_lineno or 0), (
        "process_keyframe must execute strictly outside _cameras_lock"
    )
    print(f"[PASS] test_ast_zero_deps_and_core_hook_presence (max_fn_len={max_fn_len}, ros_bridge+scene hooks verified)")


def test_core_hook_off_passthrough_and_train_only_isolation() -> None:
    """Verify bridge/provider hook semantics for cred_adapter=None, mode='off', and active train-vs-test."""
    off_adapter = build_credibility_adapter(types.SimpleNamespace(cred_d2_mode="off", cred_d2_odom_desawtooth=True))
    on_adapter = build_credibility_adapter(types.SimpleNamespace(cred_d2_mode="fast_preset", cred_d2_odom_desawtooth=True))

    # 1. Bridge odom de-sawtooth hook: None and mode='off' accept every stamp (100% passthrough)
    stamps_ns = [0, 15_000_000, 100_000_000, 118_000_000, 200_000_000]
    for adapter in (None, off_adapter):
        passed = []
        for ts in stamps_ns:
            if adapter is not None and adapter.enabled and not adapter.accept_odom_stamp(ts):
                continue
            passed.append(ts)
        assert passed == stamps_ns, "None/off cred_adapter must not drop any odom stamps"

    passed_on = [ts for ts in stamps_ns if not (on_adapter.enabled and not on_adapter.accept_odom_stamp(ts))]
    assert passed_on == [0, 100_000_000, 200_000_000], f"Active desawtooth mismatch: {passed_on}"

    # 2. Provider train-only isolation: test frames never touch TemporalCredibilityMap or receive q_hat
    h, w = 48, 64
    K = np.array([[100.0, 0.0, 32.0], [0.0, 100.0, 24.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    rgb = np.full((h, w, 3), 120, dtype=np.uint8)
    w2c = np.eye(4, dtype=np.float64)
    cam_test = types.SimpleNamespace(uid=99, frame_uid=99, header_ts=1.0)
    cam_train = types.SimpleNamespace(uid=100, frame_uid=100, header_ts=1.05)

    for is_test_frame, cam in ((True, cam_test), (False, cam_train)):
        if on_adapter.enabled and not is_test_frame:
            res = on_adapter.process_keyframe(cam.frame_uid, rgb, w2c, K, curr_ns=int(cam.header_ts * 1e9))
            on_adapter.attach_to_camera(cam, res)

    assert not hasattr(cam_test, "cred_q_hat") and on_adapter.get_q_hat(99) is None
    assert on_adapter.stats()["counters"]["frames_processed"] == 1
    assert hasattr(cam_train, "cred_q_hat") and cam_train.cred_frame_c == 1.0
    print("[PASS] test_core_hook_off_passthrough_and_train_only_isolation")


def test_mode_off_exact_passthrough() -> None:
    prev_cv2_threads = int(cv2.getNumThreads())
    adapter = build_credibility_adapter(types.SimpleNamespace(cred_d2_mode="off"))
    assert not adapter.enabled
    assert int(cv2.getNumThreads()) == prev_cv2_threads, "mode='off' must not mutate cv2 threads"

    rgb = np.zeros((240, 320, 3), dtype=np.uint8)
    w2c = np.eye(4, dtype=np.float64)
    K = np.array([[300.0, 0.0, 160.0], [0.0, 300.0, 120.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    dummy_cam = types.SimpleNamespace(uid=1)

    t0 = time.perf_counter()
    for i in range(100):
        assert adapter.accept_odom_stamp(i * 10_000_000) is True
        res = adapter.process_keyframe(i, rgb, w2c, K, curr_ns=i * 33_000_000)
        assert res is None
        adapter.attach_to_camera(dummy_cam, res)
        assert adapter.get_frame_credibility(i, default=1.0) == 1.0
        assert adapter.get_q_hat(i) is None
        assert adapter.compute_soft_l1_weight_map(None) is None
    elapsed_ms = (time.perf_counter() - t0) * 1e3 / 100.0
    assert not hasattr(dummy_cam, "cred_q_hat"), "mode='off' must not mutate Camera attributes"
    assert elapsed_ms < 0.1, f"mode='off' overhead too high: {elapsed_ms:.4f} ms/call"
    st = adapter.stats()
    assert st["enabled"] is False and st["counters"]["frames_processed"] == 0
    print(f"[PASS] test_mode_off_exact_passthrough (overhead={elapsed_ms * 1e3:.2f} us/call)")


def _make_textured_frame(h: int, w: int, shift_x: int = 0, dyn_box: tuple | None = None) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    pat = (
        120.0
        + 55.0 * np.sin((xx + shift_x) * 0.14) * np.cos(yy * 0.11)
        + 35.0 * np.cos((xx + shift_x) * 0.07 + yy * 0.09)
    )
    img = np.clip(pat, 0, 255).astype(np.uint8)
    rgb = np.stack([img, np.roll(img, 3, axis=1), np.roll(img, 5, axis=0)], axis=-1)
    if dyn_box is not None:
        y0, y1, x0, x1, phase = dyn_box
        by, bx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        patch = np.clip(130.0 + 95.0 * np.sin((bx + phase) * 0.35) * np.cos(by * 0.25), 0, 255).astype(np.uint8)
        rgb[y0:y1, x0:x1, 0] = patch
        rgb[y0:y1, x0:x1, 1] = 255 - patch
        rgb[y0:y1, x0:x1, 2] = np.roll(patch, 2, axis=1)
    return rgb


def _make_dummy_sched_cam(uid: int, tx: float, ts: float) -> types.SimpleNamespace:
    w2c = np.eye(4, dtype=np.float64)
    w2c[0, 3] = -tx
    return types.SimpleNamespace(
        frame_uid=uid,
        uid=uid,
        header_ts=ts,
        ts=ts,
        R=w2c[:3, :3].T.astype(np.float32),
        T=w2c[:3, 3].astype(np.float32),
        camera_center=np.array([tx, 0.0, 0.0], dtype=np.float32),
    )


def test_synthetic_sequence_contracts_and_module_b_handoff() -> None:
    h, w = 240, 320
    K = np.array([[304.0, 0.0, 160.0], [0.0, 304.0, 120.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    cfg = CredibilityAdapterConfig(
        mode="fast_preset",
        enable_odom_desawtooth=True,
        desawtooth_dt_ms=25.0,
        soft_weight_floor=0.05,
    )
    adapter = SlamCredibilityAdapter(cfg)

    # 1. Odom de-sawtooth gate
    odom_res = [adapter.accept_odom_stamp(int(ms * 1e6)) for ms in (0, 17, 100, 119, 200)]
    assert odom_res == [True, False, True, False, True], f"Unexpected odom mask: {odom_res}"

    # 2. Sparse world LiDAR point cloud on planar wall z=4.0 m (with an occluded closer point at pixel (120,160))
    xs, ys = np.meshgrid(np.linspace(-2.0, 2.0, 40), np.linspace(-1.5, 1.5, 30))
    pts_world = np.stack([xs.reshape(-1), ys.reshape(-1), np.full(xs.size, 4.0)], axis=1).astype(np.float32)
    pts_world = np.vstack([pts_world, np.array([[0.0, 0.0, 2.0]], dtype=np.float32)])
    depth_zbuf = project_points_to_depth_cpu(pts_world, np.eye(4), K, h, w)
    assert depth_zbuf.shape == (h, w) and depth_zbuf.dtype == np.float32
    assert abs(float(depth_zbuf[120, 160]) - 2.0) < 1e-4, "Z-buffer must preserve nearest point"

    # 3. Feed sequence: bootstrap + static frame + moving-patch dynamic frame + empty-depth fallback
    w2c = np.eye(4, dtype=np.float64)
    f0 = _make_textured_frame(h, w, dyn_box=(80, 160, 100, 180, 0.0))
    r0 = adapter.process_keyframe(10, f0, w2c, K, lidar_points_world=pts_world, curr_ns=0)
    assert r0 is not None and r0.is_bootstrap is True
    assert r0.q_hat.shape == (h, w) and r0.q_hat.dtype == np.float32
    assert r0.frame_cred_c == 1.0 and not np.any(r0.dynamic_mask)

    # Frame 1: identical static scene -> high credibility everywhere
    r1 = adapter.process_keyframe(11, f0, w2c, K, lidar_points_world=pts_world, curr_ns=50_000_000)
    assert r1 is not None and r1.is_bootstrap is False
    assert float(r1.q_hat.min()) >= 0.0 and float(r1.q_hat.max()) <= 1.0
    assert r1.frame_cred_c > 0.85, f"Static frame should have high C_i, got {r1.frame_cred_c:.4f}"

    # Frame 2: moving box shifted +14 px right -> dynamic dip inside box, lower C_i
    f2 = _make_textured_frame(h, w, dyn_box=(80, 160, 114, 194, 9.0))
    r2 = adapter.process_keyframe(12, f2, w2c, K, lidar_points_world=pts_world, curr_ns=100_000_000)
    assert r2 is not None
    box_q = float(r2.q_hat[90:150, 120:185].mean())
    bg_q = float(r2.q_hat[10:60, 10:80].mean())
    assert box_q < bg_q - 0.15, f"Expected moving box q_hat ({box_q:.3f}) << bg ({bg_q:.3f})"
    assert r2.frame_cred_c < r1.frame_cred_c, f"Dynamic frame C_i ({r2.frame_cred_c:.3f}) should drop below static ({r1.frame_cred_c:.3f})"

    # Soft L1 loss weight map floor check
    w_map = adapter.compute_soft_l1_weight_map(r2.q_hat)
    assert w_map is not None and w_map.dtype == np.float32
    assert float(w_map.min()) >= 0.05 - 1e-6 and float(w_map.max()) <= 1.0 + 1e-6

    # Duck-type Camera attachment & Module B (`utils/sched_budget.py`) scalar C_i handoff
    cam11 = _make_dummy_sched_cam(11, tx=0.0, ts=0.05)
    cam12 = _make_dummy_sched_cam(12, tx=0.5, ts=0.10)
    adapter.attach_to_camera(cam11, r1)
    adapter.attach_to_camera(cam12, r2)
    assert cam12.cred_q_hat.shape == (h, w) and abs(cam12.cred_frame_c - r2.frame_cred_c) < 1e-9

    pool = ForgettingAwareReplayPool(capacity=8, mode="forgetting_aware")
    sched = ThreeTierBudgetScheduler(pool=pool, u_urgent=1, u_floor=2)
    sched.admit_window_frame(cam11, iteration=1, credibility=adapter.get_frame_credibility(11))
    sched.admit_window_frame(cam12, iteration=2, credibility=adapter.get_frame_credibility(12))
    uid_sel, _, tier_tag, is_w = sched.select_next(iteration=3, p_draw=0.9, u_draw=0.2)
    assert uid_sel in (11, 12) and tier_tag.startswith("tier") and is_w > 0.0

    # Empty / NaN depth graceful fallback (no crash, finite outputs)
    bad_depth = np.full((h, w), np.inf, dtype=np.float32)
    r3 = adapter.process_keyframe(13, f2, w2c, K, depth_sparse=bad_depth, curr_ns=150_000_000)
    assert r3 is not None and np.all(np.isfinite(r3.q_hat)) and 0.0 <= r3.frame_cred_c <= 1.0
    assert adapter.stats()["counters"]["empty_depth_fallbacks"] >= 1
    print(
        f"[PASS] test_synthetic_sequence_contracts_and_module_b_handoff "
        f"(static_C={r1.frame_cred_c:.3f}, dyn_C={r2.frame_cred_c:.3f}, box_q={box_q:.3f}, bg_q={bg_q:.3f})"
    )


def test_thread_safety_concurrent_calls() -> None:
    h, w = 64, 80
    K = np.array([[100.0, 0.0, 40.0], [0.0, 100.0, 32.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    adapter = SlamCredibilityAdapter(
        CredibilityAdapterConfig(mode="fast_preset", enable_odom_desawtooth=True, max_qhat_cache=16)
    )
    rng = np.random.default_rng(42)
    frames = [rng.integers(20, 230, size=(h, w, 3), dtype=np.uint8) for _ in range(6)]
    sp_depth = np.zeros((h, w), dtype=np.float32)
    sp_depth[::4, ::4] = 3.2
    w2c = np.eye(4, dtype=np.float64)
    errors = []

    def worker(tid: int) -> None:
        try:
            for k in range(6):
                uid = tid * 100 + k
                _ = adapter.accept_odom_stamp((tid * 10 + k) * 30_000_000)
                res = adapter.process_keyframe(
                    uid,
                    frames[k],
                    w2c,
                    K,
                    depth_sparse=sp_depth,
                    curr_ns=(tid * 10 + k) * 40_000_000,
                )
                assert res is not None
                assert res.q_hat.shape == (h, w) and res.q_hat.dtype == np.float32
                assert np.all(np.isfinite(res.q_hat))
                assert 0.0 <= adapter.get_frame_credibility(uid) <= 1.0
                _ = adapter.get_q_hat(uid)
                _ = adapter.stats()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors, f"Concurrency failures: {errors}"
    st = adapter.stats()
    assert st["counters"]["frames_processed"] == 24
    assert st["qhat_cache_size"] <= 16
    print(f"[PASS] test_thread_safety_concurrent_calls (24 concurrent calls, qhat_cache={st['qhat_cache_size']})")


def test_real_d02_pinned_1thread_cpu_latency() -> None:
    fixture = os.path.join(REPO_ROOT, "output", "graduation", "diag_d", "d02_eval_pairs.npz")
    assert os.path.exists(fixture), f"Missing frozen D02 fixture: {fixture}"
    data = np.load(fixture, allow_pickle=False)
    imgs_curr = data["imgs_curr"]
    imgs_prev = data["imgs_prev"]
    depths = data["depth_300ms"]
    w2c_curr = data["w2c_curr"]
    w2c_prev = data["w2c_prev"]
    curr_ns = data["curr_ns"]
    prev_ns = data["prev_ns"]
    uids = data["frame_uids"]
    K = data["K"]

    adapter = SlamCredibilityAdapter(
        CredibilityAdapterConfig(mode="fast_preset", pin_cv2_single_thread=True, record_timing=True)
    )
    assert int(cv2.getNumThreads()) == 1, "Single-thread OpenCV pinning did not activate"

    # Warmup 2 frames (excluded from latency stats via reset)
    for idx in range(2):
        adapter.process_keyframe(
            int(uids[idx]),
            imgs_curr[idx],
            w2c_curr[idx],
            K,
            depth_sparse=depths[idx],
            curr_ns=int(curr_ns[idx]),
            rgb_prev=imgs_prev[idx],
            w2c_prev=w2c_prev[idx],
            prev_ns=int(prev_ns[idx]),
        )
    adapter.reset()

    n_frames = len(imgs_curr)
    c_vals = []
    for idx in range(n_frames):
        res = adapter.process_keyframe(
            int(uids[idx]),
            imgs_curr[idx],
            w2c_curr[idx],
            K,
            depth_sparse=depths[idx],
            curr_ns=int(curr_ns[idx]),
            rgb_prev=imgs_prev[idx],
            w2c_prev=w2c_prev[idx],
            prev_ns=int(prev_ns[idx]),
        )
        assert res is not None and not res.is_bootstrap
        assert res.q_hat.shape == (240, 320) and res.q_hat.dtype == np.float32
        assert res.states.shape == (240, 320) and res.states.dtype == np.uint8
        assert set(np.unique(res.states).tolist()).issubset({STATE_STATIC, STATE_UNCERTAIN, STATE_DYNAMIC})
        assert 0.0 <= res.frame_cred_c <= 1.0
        c_vals.append(res.frame_cred_c)

    st = adapter.stats()
    lat = st["latency"]
    assert lat["n"] == n_frames
    assert lat["p95_ms"] is not None and lat["p95_ms"] <= 20.0, (
        f"Pinned 1-thread CPU P95 latency {lat['p95_ms']:.2f} ms exceeded 20.0 ms Track B budget"
    )
    print(
        f"[PASS] test_real_d02_pinned_1thread_cpu_latency "
        f"(n={n_frames}, mean={lat['mean_ms']:.2f}ms, P50={lat['p50_ms']:.2f}ms, "
        f"P90={lat['p90_ms']:.2f}ms, P95={lat['p95_ms']:.2f}ms <= 20.0ms, max={lat['max_ms']:.2f}ms, "
        f"C_i_mean={float(np.mean(c_vals)):.4f}, cv2_threads={st['thread_info']['cv2_num_threads']})"
    )


def _exact_auroc(pos_scores: np.ndarray, neg_scores: np.ndarray) -> float:
    n_pos = int(pos_scores.size)
    n_neg = int(neg_scores.size)
    all_s = np.concatenate([pos_scores, neg_scores]).astype(np.float64, copy=False)
    ranks = rankdata(all_s, method="average")
    return float((float(ranks[:n_pos].sum()) - n_pos * (n_pos + 1) * 0.5) / (float(n_pos) * float(n_neg)))


def test_fast_dis_d02_latency_auroc_and_per_frame_csv() -> None:
    fixture = os.path.join(REPO_ROOT, "output", "graduation", "diag_d", "d02_eval_pairs.npz")
    assert os.path.exists(fixture), f"Missing frozen D02 fixture: {fixture}"
    data = np.load(fixture, allow_pickle=False)
    imgs_curr = data["imgs_curr"]
    imgs_prev = data["imgs_prev"]
    depths = data["depth_300ms"]
    w2c_curr = data["w2c_curr"]
    w2c_prev = data["w2c_prev"]
    curr_ns = data["curr_ns"]
    prev_ns = data["prev_ns"]
    uids = data["frame_uids"]
    box_counts = data["box_counts"]
    box_masks = data["box_masks"]
    K = data["K"]

    adapter = SlamCredibilityAdapter(
        CredibilityAdapterConfig(mode="fast_dis", pin_cv2_single_thread=True, record_timing=True)
    )
    assert int(cv2.getNumThreads()) == 1

    # Warmup 2 frames then reset
    for idx in range(2):
        adapter.process_keyframe(
            int(uids[idx]), imgs_curr[idx], w2c_curr[idx], K, depth_sparse=depths[idx],
            curr_ns=int(curr_ns[idx]), rgb_prev=imgs_prev[idx], w2c_prev=w2c_prev[idx], prev_ns=int(prev_ns[idx]),
        )
    adapter.reset()

    n_frames = len(imgs_curr)
    anom = np.zeros((n_frames, 240, 320), dtype=np.float32)
    valid_sp = np.zeros((n_frames, 240, 320), dtype=bool)
    for idx in range(n_frames):
        res = adapter.process_keyframe(
            int(uids[idx]), imgs_curr[idx], w2c_curr[idx], K, depth_sparse=depths[idx],
            curr_ns=int(curr_ns[idx]), rgb_prev=imgs_prev[idx], w2c_prev=w2c_prev[idx], prev_ns=int(prev_ns[idx]),
        )
        assert res is not None and not res.is_bootstrap
        anom[idx] = np.float32(1.0) - res.q_hat
        valid_sp[idx] = res.valid_sparse

    st = adapter.stats()
    lat = st["latency"]
    assert lat["n"] == n_frames
    assert lat["p95_ms"] is not None and lat["p95_ms"] <= 10.0, (
        f"fast_dis pinned 1-thread P95 {lat['p95_ms']:.2f} ms exceeded 10.0 ms CRED-D3 target"
    )

    is_stat = box_counts == 0
    is_dyn = box_counts > 0
    m_stat = valid_sp & is_stat[:, None, None]
    m_dyn_out = valid_sp & is_dyn[:, None, None] & (~box_masks)
    m_dyn_in = valid_sp & is_dyn[:, None, None] & box_masks
    s_stat = anom[m_stat]
    s_bg = anom[m_stat | m_dyn_out]
    s_pos = anom[m_dyn_in]
    auroc_g = _exact_auroc(s_pos, s_bg)
    th_fpr05 = float(np.quantile(s_stat, 0.95))
    rec_fpr05 = float((s_pos >= th_fpr05).mean())
    assert auroc_g >= 0.71, f"fast_dis D02 sparse AUROC {auroc_g:.4f} < 0.71"
    assert rec_fpr05 >= 0.25, f"fast_dis D02 sparse Rec@FPR5 {rec_fpr05:.4f} < 0.25"

    # Per-keyframe CSV export & mode='off' zero-file passthrough
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = os.path.join(tmpdir, "cred_d3_frames.csv")
        n_written = adapter.write_log_csv(csv_path)
        assert n_written == n_frames
        with open(csv_path, encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            assert tuple(reader.fieldnames or ()) == CRED_LOG_CSV_FIELDS
            rows = list(reader)
        assert len(rows) == n_frames
        for row in rows:
            assert 0.0 <= float(row["frame_cred_c"]) <= 1.0
            assert 0.0 <= float(row["dyn_ratio"]) <= 1.0
            assert 0.0 <= float(row["unc_ratio"]) <= 1.0
            assert 0.0 <= float(row["q_mean"]) <= 1.0
            assert float(row["total_ms"]) >= 0.0 and float(row["flow_ms"]) >= 0.0

        off_csv = os.path.join(tmpdir, "should_not_exist.csv")
        off_adapter = build_credibility_adapter(types.SimpleNamespace(cred_d2_mode="off"))
        assert off_adapter.write_log_csv(off_csv) == 0
        assert not os.path.exists(off_csv)

    print(
        f"[PASS] test_fast_dis_d02_latency_auroc_and_per_frame_csv "
        f"(n={n_frames}, mean={lat['mean_ms']:.2f}ms, P50={lat['p50_ms']:.2f}ms, "
        f"P95={lat['p95_ms']:.2f}ms <= 10.0ms, max={lat['max_ms']:.2f}ms, "
        f"AUROC_g={auroc_g:.4f} >= 0.71, Rec@FPR5={rec_fpr05:.4f} >= 0.25, csv_rows={n_frames})"
    )


def main() -> None:
    test_ast_zero_deps_and_core_hook_presence()
    test_mode_off_exact_passthrough()
    test_core_hook_off_passthrough_and_train_only_isolation()
    test_synthetic_sequence_contracts_and_module_b_handoff()
    test_thread_safety_concurrent_calls()
    test_real_d02_pinned_1thread_cpu_latency()
    test_fast_dis_d02_latency_auroc_and_per_frame_csv()
    print("ALL CRED-D2 / CRED-D3 CPU ADAPTER TESTS PASSED")


if __name__ == "__main__":
    main()
