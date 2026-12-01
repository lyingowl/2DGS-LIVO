#!/usr/bin/env python3
"""CPU unit tests for causal map-assisted sidecar localization (`SLAM-POSE-R6`)."""
from __future__ import annotations

import math
import os
import random
import sys
import tempfile
from types import SimpleNamespace
from typing import Tuple

import cv2
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ros_bridge import compose_w2c
from utils.map_sidecar_loc import MapSidecarLocalizer, SidecarLocConfig
from utils.slam_health import init_pose_and_traj_bridge
from utils.traj_bridge import w2c_to_world_body
from utils.traj_eval import load_tum


def _make_se3(rx_deg: float, ry_deg: float, rz_deg: float, tx: float, ty: float, tz: float) -> np.ndarray:
    rx, ry, rz = map(math.radians, (rx_deg, ry_deg, rz_deg))
    Rx = np.array([[1, 0, 0], [0, math.cos(rx), -math.sin(rx)], [0, math.sin(rx), math.cos(rx)]], dtype=np.float64)
    Ry = np.array([[math.cos(ry), 0, math.sin(ry)], [0, 1, 0], [-math.sin(ry), 0, math.cos(ry)]], dtype=np.float64)
    Rz = np.array([[math.cos(rz), -math.sin(rz), 0], [math.sin(rz), math.cos(rz), 0], [0, 0, 1]], dtype=np.float64)
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = Rz @ Ry @ Rx
    T[:3, 3] = [tx, ty, tz]
    return T


def _build_scene_points(rng: np.random.Generator) -> Tuple[np.ndarray, np.ndarray]:
    # Textured static backdrop planes + floor points in front of camera (world Z ~ 4..8m)
    xs = rng.uniform(-3.0, 3.0, size=2400)
    ys = rng.uniform(-2.0, 2.0, size=2400)
    zs = 4.5 + 0.35 * np.sin(1.2 * xs) + 0.25 * np.cos(1.3 * ys)
    pts = np.stack([xs, ys, zs], axis=1).astype(np.float32)
    colors = np.stack(
        [
            np.clip(127.0 + 95.0 * np.sin(4.1 * xs) * np.cos(3.7 * ys), 20, 235),
            np.clip(127.0 + 95.0 * np.cos(3.3 * xs + 2.9 * ys), 20, 235),
            np.clip(127.0 + 95.0 * np.sin(5.2 * ys - 2.4 * xs), 20, 235),
        ],
        axis=1,
    ).astype(np.uint8)
    return pts, colors


def _render_synthetic(pts_w: np.ndarray, colors: np.ndarray, w2c: np.ndarray, K: np.ndarray, H: int, W: int) -> np.ndarray:
    img = np.full((H, W, 3), 24, dtype=np.uint8)
    # Paint smooth textured background gradient + crisp deterministic squares at projected 3D points
    yy, xx = np.mgrid[0:H, 0:W]
    R = w2c[:3, :3]
    t = w2c[:3, 3]
    Xc = pts_w.astype(np.float64) @ R.T + t
    z = Xc[:, 2]
    valid = z > 0.5
    Xc = Xc[valid]
    cols = colors[valid]
    u = np.round(K[0, 0] * (Xc[:, 0] / Xc[:, 2]) + K[0, 2]).astype(np.int32)
    v = np.round(K[1, 1] * (Xc[:, 1] / Xc[:, 2]) + K[1, 2]).astype(np.int32)
    order = np.argsort(-Xc[:, 2])
    for idx in order:
        ui, vi = int(u[idx]), int(v[idx])
        if 3 <= ui < W - 3 and 3 <= vi < H - 3:
            c = tuple(int(v) for v in cols[idx])
            cv2.circle(img, (ui, vi), 2, c, -1)
    # Add fine deterministic checkerboard texture warped approximately by projection
    img = cv2.GaussianBlur(img, (3, 3), 0.6)
    _ = (yy, xx)
    return img


def test_default_off() -> None:
    args = SimpleNamespace(slam_scale_clamp=False, pose_refine_mode="off", traj_bridge_enabled=False)
    rt = init_pose_and_traj_bridge(args, np.eye(4), pose_chain="imu_fastlivo", T_imu_lidar=np.eye(4))
    assert rt.sidecar_loc is None, "default --map_loc_sidecar must leave sidecar_loc as None"


def test_extrinsic_roundtrip_and_pnp_recovery() -> None:
    for pose_chain in ("imu_fastlivo", "lidar_legacy"):
        rng = np.random.default_rng(42)
        T_lc = _make_se3(2.0, -3.0, 1.5, 0.08, -0.04, 0.12)
        T_il = _make_se3(-1.5, 2.5, -1.0, 0.05, 0.03, -0.02) if pose_chain == "imu_fastlivo" else None
        K = np.array([[220.0, 0.0, 160.0], [0.0, 220.0, 120.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        H, W = 240, 320
        pts_w, colors = _build_scene_points(rng)

        cfg = SidecarLocConfig(seed=7, confirm_min_baseline_m=0.05, confirm_min_dt_sec=0.8, frame_budget_ms=250.0)
        loc = MapSidecarLocalizer(cfg, T_lidar_camera=T_lc, pose_chain=pose_chain, T_imu_lidar=T_il)

        py_state = random.getstate()
        np_state = np.random.get_state()

        # 5 keyframes at ~1.5s spacing + intermediate track frames
        true_bodies = [
            _make_se3(0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
            _make_se3(0.5, 1.0, 0.3, 0.18, 0.02, 0.01),
            _make_se3(1.0, 2.0, 0.6, 0.36, 0.04, 0.02),
            _make_se3(1.2, 2.5, 0.8, 0.54, 0.05, 0.03),
            _make_se3(1.5, 3.0, 1.0, 0.72, 0.06, 0.04),
        ]
        noise_on = {3: _make_se3(0.3, -0.4, 0.5, 0.06, -0.03, 0.02), 4: _make_se3(-0.3, 0.4, -0.4, -0.05, 0.04, -0.02)}
        q_static = np.full((H, W), 0.92, dtype=np.float32)

        raw_err = {}
        for k_idx, T_wb_gt in enumerate(true_bodies):
            if k_idx > 0:
                # 4 track frames interpolating between k_idx-1 and k_idx
                T_prev = true_bodies[k_idx - 1]
                for step_i in range(1, 5):
                    alpha = step_i / 5.0
                    T_interp = T_prev.copy()
                    T_interp[:3, 3] = (1.0 - alpha) * T_prev[:3, 3] + alpha * T_wb_gt[:3, 3]
                    w2c_t = compose_w2c(T_lc, T_interp, pose_chain=pose_chain, T_imu_lidar=T_il)
                    rgb_t = _render_synthetic(pts_w, colors, w2c_t, K, H, W)
                    loc.submit_track_frame(100 * k_idx + step_i, float(k_idx - 1) * 1.5 + alpha * 1.5, rgb_t, w2c_t)

            T_wb_raw = T_wb_gt @ noise_on[k_idx] if k_idx in noise_on else T_wb_gt
            w2c_gt = compose_w2c(T_lc, T_wb_gt, pose_chain=pose_chain, T_imu_lidar=T_il)
            w2c_raw = compose_w2c(T_lc, T_wb_raw, pose_chain=pose_chain, T_imu_lidar=T_il)
            rgb_gt = _render_synthetic(pts_w, colors, w2c_gt, K, H, W)
            rgb_copy = rgb_gt.copy()
            w2c_copy = w2c_raw.copy()
            ts = float(k_idx) * 1.5 + 1.0
            loc.submit_keyframe(k_idx, ts, rgb_gt, w2c_raw, K, pts_w, ts - 0.01, q_static)
            assert np.array_equal(rgb_gt, rgb_copy), "submit_keyframe mutated rgb_u8"
            assert np.array_equal(w2c_raw, w2c_copy), "submit_keyframe mutated w2c_raw"
            raw_err[ts] = float(np.linalg.norm(T_wb_raw[:3, 3] - T_wb_gt[:3, 3]))

        with tempfile.TemporaryDirectory(prefix="sidecar_test_") as td:
            summary = loc.export_outputs(td)
            ts_out, pos_out, _q_out = load_tum(summary["tum_path"])
            assert summary["causal_violations"] == 0, "causal timestamp violation"
            assert summary["keyframes_logged"] == 5 and summary["tum_rows"] == 5
            assert summary["accepted_count"] >= 2, f"expected >=2 PnP accepts, got {summary}"
            # Verify keyframes 0 and 1 fell back
            import json
            rows = [json.loads(line) for line in open(summary["frames_jsonl_path"], encoding="utf-8")]
            assert not rows[0]["accepted"] and rows[0]["fallback_reason"] == "insufficient_landmarks"
            assert not rows[1]["accepted"] and rows[1]["fallback_reason"] == "insufficient_landmarks"
            for r in rows:
                if r["max_landmark_source_ts"] is not None:
                    assert r["max_landmark_source_ts"] < r["source_ts"]
            # Check error reduction on noisy frames 3 & 4
            for k_idx in (3, 4):
                ts = float(k_idx) * 1.5 + 1.0
                idx = int(np.argmin(np.abs(ts_out - ts)))
                est_err = float(np.linalg.norm(pos_out[idx] - true_bodies[k_idx][:3, 3]))
                assert est_err < raw_err[ts] * 0.5, (
                    f"{pose_chain} kf={k_idx}: est_err={est_err:.4f} not < 0.5*raw_err={raw_err[ts]:.4f}"
                )

        assert random.getstate() == py_state, "global python random state mutated"
        assert np.array_equal(np.random.get_state()[1], np_state[1]), "global numpy RNG state mutated"


def test_dynamic_rejection_and_exact_fallback() -> None:
    rng = np.random.default_rng(99)
    T_lc = _make_se3(1.0, 2.0, -1.0, 0.04, 0.02, 0.05)
    T_il = _make_se3(0.5, -0.5, 1.0, -0.03, 0.02, 0.01)
    K = np.array([[220.0, 0.0, 160.0], [0.0, 220.0, 120.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    H, W = 240, 320
    pts_w, colors = _build_scene_points(rng)
    loc = MapSidecarLocalizer(SidecarLocConfig(seed=3), T_lidar_camera=T_lc, pose_chain="imu_fastlivo", T_imu_lidar=T_il)

    # All pixels marked dynamic (q_hat = 0.1) -> zero landmarks should ever spawn/confirm
    q_dyn = np.full((H, W), 0.10, dtype=np.float32)
    T_wb_0 = _make_se3(0, 0, 0, 0, 0, 0)
    T_wb_1 = _make_se3(0, 1, 0, 0.2, 0, 0)
    T_wb_2 = _make_se3(0, 2, 0, 0.4, 0, 0)
    T_wb_2_huge_err = T_wb_2 @ _make_se3(0, 0, 0, 0.35, 0.0, 0.0)
    for idx, (T_wb, q_map) in enumerate([(T_wb_0, q_dyn), (T_wb_1, q_dyn), (T_wb_2_huge_err, q_dyn)]):
        w2c = compose_w2c(T_lc, T_wb, pose_chain="imu_fastlivo", T_imu_lidar=T_il)
        rgb = _render_synthetic(pts_w, colors, w2c, K, H, W)
        loc.submit_keyframe(idx, float(idx) * 1.5 + 1.0, rgb, w2c, K, pts_w, float(idx) * 1.5 + 0.99, q_map)

    with tempfile.TemporaryDirectory(prefix="sidecar_dyn_") as td:
        summary = loc.export_outputs(td)
        assert summary["stats"]["landmarks_spawned"] == 0, "dynamic pixels spawned landmarks!"
        assert summary["accepted_count"] == 0 and summary["fallback_count"] == 3
        ts_out, pos_out, q_out = load_tum(summary["tum_path"])
        assert len(ts_out) == 3
        w2c_2 = compose_w2c(T_lc, T_wb_2_huge_err, pose_chain="imu_fastlivo", T_imu_lidar=T_il)
        p_raw, q_raw = w2c_to_world_body(w2c_2[:3, :3].T, w2c_2[:3, 3], T_lc, "imu_fastlivo", T_il)
        assert np.allclose(pos_out[2], p_raw, atol=1e-7)
        assert np.allclose(q_out[2], q_raw, atol=1e-7)


def main() -> int:
    test_default_off()
    test_extrinsic_roundtrip_and_pnp_recovery()
    test_dynamic_rejection_and_exact_fallback()
    print("[PASS] test_sidecar: default_off, extrinsic_roundtrip, pnp_recovery, dynamic_rejection, exact_fallback")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
