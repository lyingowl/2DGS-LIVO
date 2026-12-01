"""Causal multi-view static landmark PnP sidecar localizer (`SLAM-POSE-R6`, Goal G10).

Pure CPU NumPy + OpenCV module (zero torch / CUDA / ROS imports) running on a
dedicated bounded daemon worker thread with private RNG state. Tracks 2D
features across verified non-test frames, promotes 3D landmarks only after >=2
prior admitted keyframes confirm causal LiDAR depth consistency and Module D
static credibility `q_hat`, and solves prior-regularized PnP with trust-region
gating before each keyframe's observations are inserted. Never mutates training
cameras, Gaussian tensors, schedulers, or frontend state.
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional, Tuple

import cv2
import numpy as np

from utils.cred_slam_adapter import project_points_to_depth_cpu
from utils.traj_bridge import _sorted_unique_rows, _write_tum, w2c_to_world_body


@dataclass(frozen=True)
class SidecarLocConfig:
    """Configuration for causal map-assisted sidecar localization."""

    seed: int = 1
    queue_maxsize: int = 128
    frame_budget_ms: float = 50.0
    max_confirmed_landmarks: int = 1500
    max_tentative_landmarks: int = 600
    max_corners: int = 240
    corner_quality: float = 0.01
    corner_min_dist_px: float = 8.0
    lk_win_size: int = 15
    lk_max_level: int = 3
    lk_fb_err_max_px: float = 1.5
    lk_patch_diff_max: float = 35.0
    orb_nfeatures: int = 250
    orb_fast_threshold: int = 12
    orb_edge_threshold: int = 15
    orb_match_gate_px: float = 16.0
    orb_max_hamming: int = 48
    orb_ratio_test: float = 0.80
    min_depth_m: float = 0.3
    max_depth_m: float = 20.0
    pnp_max_depth_m: float = 25.0
    depth_patch_radius_px: int = 2
    depth_patch_spread_max_m: float = 0.15
    q_hat_obs_min: float = 0.50
    q_hat_spawn_min: float = 0.60
    confirm_views_min: int = 2
    confirm_pos_tol_m: float = 0.12
    retire_pos_tol_m: float = 0.25
    confirm_min_baseline_m: float = 0.05
    confirm_min_dt_sec: float = 1.0
    min_corr: int = 16
    min_inliers: int = 12
    min_inlier_ratio: float = 0.40
    ransac_iters: int = 80
    ransac_thresh_px: float = 2.5
    min_std_u_px: float = 16.0
    min_std_v_px: float = 12.0
    min_bbox_area_frac: float = 0.06
    gn_steps: int = 5
    huber_delta_px: float = 2.0
    prior_lambda_trans: float = 200.0
    prior_lambda_rot: float = 800.0
    max_hessian_cond: float = 1e6
    min_reproj_gain_px: float = 0.02
    max_reproj_rms_after_px: float = 2.2
    max_trans_m: float = 0.12
    max_rot_deg: float = 2.5
    require_q_hat: bool = True


@dataclass
class _Landmark:
    lm_id: int
    X_w: np.ndarray
    first_ts: float
    last_ts: float
    max_evidence_ts: float
    first_center: np.ndarray
    confirm_views: int
    q_weight: float
    desc: Optional[np.ndarray]
    last_uid: int

    @property
    def confirmed(self) -> bool:
        return self.confirm_views >= 2


def _se3_inv(w2c: np.ndarray) -> np.ndarray:
    m = np.asarray(w2c, dtype=np.float64)
    rt = m[:3, :3].T
    out = np.eye(4, dtype=np.float64)
    out[:3, :3] = rt
    out[:3, 3] = -(rt @ m[:3, 3])
    return out


def _cam_center(w2c: np.ndarray) -> np.ndarray:
    m = np.asarray(w2c, dtype=np.float64)
    return -(m[:3, :3].T @ m[:3, 3])


def _skew(v: np.ndarray) -> np.ndarray:
    return np.array(
        [[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]],
        dtype=np.float64,
    )


def _so3_exp(omega: np.ndarray) -> np.ndarray:
    theta = float(np.linalg.norm(omega))
    if theta < 1e-12:
        return np.eye(3, dtype=np.float64) + _skew(omega)
    k = _skew(omega / theta)
    return np.eye(3, dtype=np.float64) + math.sin(theta) * k + (1.0 - math.cos(theta)) * (k @ k)


def _so3_log(R: np.ndarray) -> np.ndarray:
    rvec, _ = cv2.Rodrigues(np.asarray(R, dtype=np.float64))
    return rvec.reshape(3).astype(np.float64)


def _so3_jl_inv(omega: np.ndarray) -> np.ndarray:
    theta = float(np.linalg.norm(omega))
    W = _skew(omega)
    if theta < 1e-6:
        return np.eye(3, dtype=np.float64) - 0.5 * W + (1.0 / 12.0) * (W @ W)
    half = 0.5 * theta
    cot_half = math.cos(half) / math.sin(half)
    coeff = (1.0 / (theta * theta)) - (cot_half / (2.0 * theta))
    return np.eye(3, dtype=np.float64) - 0.5 * W + coeff * (W @ W)


def _se3_delta_body(
    pos_a: np.ndarray,
    quat_a: np.ndarray,
    pos_b: np.ndarray,
    quat_b: np.ndarray,
) -> Tuple[float, float]:
    trans_m = float(np.linalg.norm(pos_b - pos_a))
    dot = abs(float(np.dot(quat_a, quat_b)))
    dot = min(1.0, max(-1.0, dot))
    rot_deg = math.degrees(2.0 * math.acos(dot))
    return trans_m, rot_deg


def _project_points(
    X_w: np.ndarray,
    w2c: np.ndarray,
    K: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    R = w2c[:3, :3]
    t = w2c[:3, 3]
    Xc = X_w @ R.T + t
    z = Xc[:, 2]
    z_safe = np.where(np.abs(z) > 1e-6, z, 1e-6)
    u = float(K[0, 0]) * (Xc[:, 0] / z_safe) + float(K[0, 2])
    v = float(K[1, 1]) * (Xc[:, 1] / z_safe) + float(K[1, 2])
    return np.stack([u, v], axis=1), Xc


def _to_gray_u8(rgb_u8: np.ndarray) -> np.ndarray:
    arr = np.asarray(rgb_u8)
    if arr.ndim == 2:
        return arr.astype(np.uint8, copy=False)
    return cv2.cvtColor(arr.astype(np.uint8, copy=False), cv2.COLOR_RGB2GRAY)


def _patch_mean_diff(gray_a: np.ndarray, gray_b: np.ndarray, u_a: float, v_a: float, u_b: float, v_b: float) -> float:
    h, w = gray_a.shape
    ia, ja = int(round(v_a)), int(round(u_a))
    ib, jb = int(round(v_b)), int(round(u_b))
    if ia < 2 or ia >= h - 2 or ja < 2 or ja >= w - 2:
        return 255.0
    if ib < 2 or ib >= h - 2 or jb < 2 or jb >= w - 2:
        return 255.0
    pa = gray_a[ia - 2:ia + 3, ja - 2:ja + 3].astype(np.float32)
    pb = gray_b[ib - 2:ib + 3, jb - 2:jb + 3].astype(np.float32)
    return float(np.mean(np.abs(pa - pb)))


def _sample_smooth_depth(
    depth_map: np.ndarray,
    u: float,
    v: float,
    radius: int,
    max_spread_m: float,
    min_depth_m: float,
    max_depth_m: float,
) -> Optional[float]:
    h, w = depth_map.shape
    cx, cy = int(round(u)), int(round(v))
    y0 = max(0, cy - radius)
    y1 = min(h, cy + radius + 1)
    x0 = max(0, cx - radius)
    x1 = min(w, cx + radius + 1)
    if y0 >= y1 or x0 >= x1:
        return None
    patch = depth_map[y0:y1, x0:x1]
    valid = patch[(patch >= min_depth_m) & (patch <= max_depth_m)]
    if valid.size == 0:
        return None
    if valid.size >= 2 and float(np.max(valid) - np.min(valid)) > max_spread_m:
        return None
    return float(np.median(valid))


def _sample_q_hat(q_hat: Optional[np.ndarray], u: float, v: float) -> Optional[float]:
    if q_hat is None:
        return None
    h, w = q_hat.shape[:2]
    yi = min(max(int(round(v)), 0), h - 1)
    xi = min(max(int(round(u)), 0), w - 1)
    val = float(q_hat[yi, xi])
    return val if math.isfinite(val) else None


def _huber_weights(err_norm: np.ndarray, delta: float) -> Tuple[np.ndarray, float]:
    abs_e = np.abs(err_norm)
    quad = abs_e <= delta
    loss = np.where(quad, 0.5 * err_norm * err_norm, delta * (abs_e - 0.5 * delta))
    w = np.where(quad, 1.0, delta / np.maximum(abs_e, 1e-9))
    return w, float(np.sum(loss))


def _evaluate_inliers(
    X_w: np.ndarray,
    uv_obs: np.ndarray,
    w2c: np.ndarray,
    K: np.ndarray,
    thresh_px: float,
    min_depth_m: float,
    max_depth_m: float,
) -> Tuple[np.ndarray, np.ndarray]:
    uv_pred, Xc = _project_points(X_w, w2c, K)
    err = np.linalg.norm(uv_pred - uv_obs, axis=1)
    valid_z = (Xc[:, 2] >= min_depth_m) & (Xc[:, 2] <= max_depth_m)
    inliers = valid_z & (err <= thresh_px)
    return inliers, err


class MapSidecarLocalizer:
    """Async CPU-only causal PnP sidecar localizer with zero training writeback."""

    def __init__(
        self,
        cfg: SidecarLocConfig,
        *,
        T_lidar_camera: np.ndarray,
        pose_chain: str = "lidar_legacy",
        T_imu_lidar: Optional[np.ndarray] = None,
    ) -> None:
        self.cfg = cfg
        self.T_lidar_camera = np.asarray(T_lidar_camera, dtype=np.float64).reshape(4, 4)
        self.pose_chain = str(pose_chain or "lidar_legacy")
        self.T_imu_lidar = (
            None if T_imu_lidar is None else np.asarray(T_imu_lidar, dtype=np.float64).reshape(4, 4)
        )
        self._rng = np.random.default_rng(int(cfg.seed))
        self._cond = threading.Condition()
        self._pending: Deque[Dict[str, Any]] = deque()
        self._lock = threading.Lock()
        self._closed = False
        self._worker_done = False
        self._last_frame_ts = -float("inf")
        self._last_kf_ts = -float("inf")
        self._records_tum: Dict[int, Tuple[float, np.ndarray, np.ndarray, int]] = {}
        self._frame_logs: List[Dict[str, Any]] = []
        self._seq_counter = 0
        self._stats: Dict[str, int] = {
            "track_submitted": 0,
            "track_dropped_queue": 0,
            "keyframes_submitted": 0,
            "keyframes_processed": 0,
            "keyframes_dropped_queue": 0,
            "keyframes_deadline_fallback": 0,
            "keyframes_error_fallback": 0,
            "pnp_accepted": 0,
            "pnp_fallback": 0,
            "landmarks_spawned": 0,
            "landmarks_confirmed": 0,
            "landmarks_retired": 0,
        }
        self._prev_gray: Optional[np.ndarray] = None
        self._active_tracks: Dict[int, Tuple[float, float]] = {}
        self._landmarks: Dict[int, _Landmark] = {}
        self._next_lm_id = 1
        self._orb = cv2.ORB_create(
            nfeatures=int(cfg.orb_nfeatures),
            fastThreshold=int(cfg.orb_fast_threshold),
            edgeThreshold=int(cfg.orb_edge_threshold),
            patchSize=int(cfg.orb_edge_threshold),
        )
        self._bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
        self._worker = threading.Thread(
            target=self._worker_loop, name="MapSidecarLocWorker", daemon=True
        )
        self._worker.start()

    @property
    def enabled(self) -> bool:
        return True

    def _raw_body_pose(self, w2c_raw: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        R_t = np.asarray(w2c_raw[:3, :3], dtype=np.float64).T
        t_cw = np.asarray(w2c_raw[:3, 3], dtype=np.float64).reshape(3)
        return w2c_to_world_body(
            R_t,
            t_cw,
            self.T_lidar_camera,
            pose_chain=self.pose_chain,
            T_imu_lidar=self.T_imu_lidar,
        )

    def _record_result(
        self,
        uid: int,
        source_ts: float,
        pos_xyz: np.ndarray,
        quat_xyzw: np.ndarray,
        log_row: Dict[str, Any],
    ) -> None:
        with self._lock:
            self._seq_counter += 1
            self._records_tum[int(uid)] = (
                float(source_ts),
                np.asarray(pos_xyz, dtype=np.float64).copy(),
                np.asarray(quat_xyzw, dtype=np.float64).copy(),
                self._seq_counter,
            )
            self._frame_logs.append(log_row)

    def _record_immediate_fallback(
        self,
        uid: int,
        source_ts: float,
        w2c_raw: np.ndarray,
        reason: str,
        elapsed_ms: float = 0.0,
    ) -> None:
        pos_raw, quat_raw = self._raw_body_pose(w2c_raw)
        self._record_result(
            uid,
            source_ts,
            pos_raw,
            quat_raw,
            {
                "uid": int(uid),
                "source_ts": float(source_ts),
                "accepted": False,
                "fallback_reason": reason,
                "n_corr": 0,
                "n_inliers": 0,
                "inlier_ratio": 0.0,
                "rms_before_px": None,
                "rms_after_px": None,
                "delta_trans_m": 0.0,
                "delta_rot_deg": 0.0,
                "max_landmark_source_ts": None,
                "elapsed_ms": float(elapsed_ms),
                "confirmed_bank_size": None,
            },
        )
        with self._lock:
            self._stats["pnp_fallback"] += 1

    def submit_track_frame(
        self,
        uid: int,
        source_ts: float,
        rgb_u8: np.ndarray,
        w2c_raw: np.ndarray,
    ) -> bool:
        """Non-blocking track-only packet enqueue for verified non-test frames."""
        ts_val = float(source_ts)
        if not math.isfinite(ts_val):
            return False
        pkt = {
            "kind": "track",
            "uid": int(uid),
            "source_ts": ts_val,
            "rgb_u8": np.array(rgb_u8, dtype=np.uint8, copy=True),
            "w2c_raw": np.array(w2c_raw, dtype=np.float64, copy=True),
        }
        with self._cond:
            if self._closed:
                return False
            if len(self._pending) >= max(1, int(self.cfg.queue_maxsize)):
                with self._lock:
                    self._stats["track_dropped_queue"] += 1
                return False
            self._pending.append(pkt)
            with self._lock:
                self._stats["track_submitted"] += 1
            self._cond.notify()
            return True

    def submit_keyframe(
        self,
        uid: int,
        source_ts: float,
        rgb_u8: np.ndarray,
        w2c_raw: np.ndarray,
        K: np.ndarray,
        pts_world: Optional[np.ndarray],
        cloud_ts: Optional[float],
        q_hat: Optional[np.ndarray],
    ) -> bool:
        """Non-blocking keyframe enqueue; guarantees a raw fallback entry if dropped."""
        ts_val = float(source_ts)
        if not math.isfinite(ts_val):
            return False
        w2c_copy = np.array(w2c_raw, dtype=np.float64, copy=True).reshape(4, 4)
        pkt = {
            "kind": "keyframe",
            "uid": int(uid),
            "source_ts": ts_val,
            "rgb_u8": np.array(rgb_u8, dtype=np.uint8, copy=True),
            "w2c_raw": w2c_copy,
            "K": np.array(K, dtype=np.float64, copy=True).reshape(3, 3),
            "pts_world": None if pts_world is None else np.array(pts_world, dtype=np.float32, copy=True),
            "cloud_ts": None if cloud_ts is None or not math.isfinite(float(cloud_ts)) else float(cloud_ts),
            "q_hat": None if q_hat is None else np.array(q_hat, dtype=np.float32, copy=True),
        }
        with self._cond:
            if self._closed:
                return False
            cap = max(1, int(self.cfg.queue_maxsize))
            if len(self._pending) >= cap:
                # Evict oldest track-only packet to make room for scored keyframe if possible.
                evicted = False
                for idx, item in enumerate(self._pending):
                    if item["kind"] == "track":
                        del self._pending[idx]
                        with self._lock:
                            self._stats["track_dropped_queue"] += 1
                        evicted = True
                        break
                if not evicted:
                    with self._lock:
                        self._stats["keyframes_submitted"] += 1
                        self._stats["keyframes_dropped_queue"] += 1
                    self._record_immediate_fallback(int(uid), ts_val, w2c_copy, "queue_full")
                    return False
            self._pending.append(pkt)
            with self._lock:
                self._stats["keyframes_submitted"] += 1
            self._cond.notify()
            return True

    def stop_and_drain(self, timeout: float = 5.0) -> None:
        """Stop background worker cleanly after draining all pending packets."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        self._worker.join(timeout=float(timeout))
        if self._worker.is_alive():
            raise TimeoutError(f"MapSidecarLocalizer worker did not drain within {timeout:.2f}s")

    def _worker_loop(self) -> None:
        try:
            _dummy = np.zeros((48, 48, 3), dtype=np.uint8)
            _g = _to_gray_u8(_dummy)
            self._orb.detectAndCompute(_g, None)
        except Exception:
            pass
        while True:
            with self._cond:
                while not self._pending and not self._closed:
                    self._cond.wait()
                if not self._pending and self._closed:
                    self._worker_done = True
                    break
                item = self._pending.popleft()
            try:
                if item["kind"] == "track":
                    self._handle_track_frame(item["rgb_u8"], float(item["source_ts"]))
                else:
                    self._handle_keyframe(item)
            except Exception:
                if item.get("kind") == "keyframe":
                    with self._lock:
                        self._stats["keyframes_error_fallback"] += 1
                    self._record_immediate_fallback(
                        int(item["uid"]), float(item["source_ts"]), item["w2c_raw"], "worker_error"
                    )

    def _handle_track_frame(self, rgb_u8: np.ndarray, source_ts: float) -> None:
        if source_ts < self._last_frame_ts:
            return
        gray = _to_gray_u8(rgb_u8)
        self._propagate_tracks(gray)
        self._prev_gray = gray
        self._last_frame_ts = source_ts

    def _propagate_tracks(self, gray: np.ndarray) -> None:
        if self._prev_gray is None or not self._active_tracks:
            return
        ids = list(self._active_tracks.keys())
        pts0 = np.array([self._active_tracks[i] for i in ids], dtype=np.float32).reshape(-1, 1, 2)
        win = (int(self.cfg.lk_win_size), int(self.cfg.lk_win_size))
        pts1, st1, _ = cv2.calcOpticalFlowPyrLK(
            self._prev_gray, gray, pts0, None, winSize=win, maxLevel=int(self.cfg.lk_max_level)
        )
        if pts1 is None or st1 is None:
            self._active_tracks.clear()
            return
        pts0_back, st2, _ = cv2.calcOpticalFlowPyrLK(
            gray, self._prev_gray, pts1, None, winSize=win, maxLevel=int(self.cfg.lk_max_level)
        )
        h, w = gray.shape
        updated: Dict[int, Tuple[float, float]] = {}
        for idx, lm_id in enumerate(ids):
            if int(st1[idx, 0]) != 1 or pts0_back is None or int(st2[idx, 0]) != 1:
                continue
            u1, v1 = float(pts1[idx, 0, 0]), float(pts1[idx, 0, 1])
            if not (2.0 <= u1 <= w - 3.0 and 2.0 <= v1 <= h - 3.0):
                continue
            u0, v0 = float(pts0[idx, 0, 0]), float(pts0[idx, 0, 1])
            fb_err = math.hypot(float(pts0_back[idx, 0, 0]) - u0, float(pts0_back[idx, 0, 1]) - v0)
            if fb_err > self.cfg.lk_fb_err_max_px:
                continue
            if _patch_mean_diff(self._prev_gray, gray, u0, v0, u1, v1) > self.cfg.lk_patch_diff_max:
                continue
            updated[lm_id] = (u1, v1)
        self._active_tracks = updated

    def _collect_correspondences(
        self,
        gray: np.ndarray,
        w2c_raw: np.ndarray,
        K: np.ndarray,
        q_hat: Optional[np.ndarray],
        source_ts: float,
    ) -> List[Tuple[int, np.ndarray, Tuple[float, float], float, float]]:
        h, w = gray.shape
        corr: List[Tuple[int, np.ndarray, Tuple[float, float], float, float]] = []
        used_ids = set()
        for lm_id, (u, v) in self._active_tracks.items():
            lm = self._landmarks.get(lm_id)
            if lm is None or not lm.confirmed or not (lm.max_evidence_ts < source_ts):
                continue
            q_val = _sample_q_hat(q_hat, u, v)
            if q_val is not None and q_val < self.cfg.q_hat_obs_min:
                continue
            wt = lm.q_weight if q_val is None else min(lm.q_weight, q_val)
            corr.append((lm_id, lm.X_w, (u, v), max(0.2, wt), lm.max_evidence_ts))
            used_ids.add(lm_id)

        if len(corr) < 30:
            cands = [
                lm for lm in self._landmarks.values()
                if lm.confirmed and (lm.max_evidence_ts < source_ts) and lm.desc is not None and lm.lm_id not in used_ids
            ]
            if cands:
                kps, descs = self._orb.detectAndCompute(gray, None)
                if kps is not None and descs is not None and len(kps) > 0:
                    kp_uv = np.array([kp.pt for kp in kps], dtype=np.float64)
                    pts_w = np.stack([lm.X_w for lm in cands], axis=0)
                    proj_uv, Xc = _project_points(pts_w, w2c_raw, K)
                    cand_descs = np.stack([lm.desc for lm in cands], axis=0)
                    matches_knn = self._bf.knnMatch(cand_descs, descs, k=2)
                    best_by_kp: Dict[int, Tuple[float, int, Tuple[float, float], float]] = {}
                    for i_lm, mpair in enumerate(matches_knn):
                        if not mpair:
                            continue
                        z = float(Xc[i_lm, 2])
                        pu, pv = float(proj_uv[i_lm, 0]), float(proj_uv[i_lm, 1])
                        if not (self.cfg.min_depth_m <= z <= self.cfg.pnp_max_depth_m):
                            continue
                        if not (2.0 <= pu <= w - 3.0 and 2.0 <= pv <= h - 3.0):
                            continue
                        m0 = mpair[0]
                        if m0.distance > self.cfg.orb_max_hamming:
                            continue
                        if len(mpair) >= 2 and m0.distance > self.cfg.orb_ratio_test * mpair[1].distance:
                            continue
                        ku, kv = float(kp_uv[m0.trainIdx, 0]), float(kp_uv[m0.trainIdx, 1])
                        if math.hypot(ku - pu, kv - pv) > self.cfg.orb_match_gate_px:
                            continue
                        q_val = _sample_q_hat(q_hat, ku, kv)
                        if q_val is not None and q_val < self.cfg.q_hat_obs_min:
                            continue
                        lm = cands[i_lm]
                        wt = lm.q_weight if q_val is None else min(lm.q_weight, q_val)
                        prev = best_by_kp.get(m0.trainIdx)
                        if prev is None or float(m0.distance) < prev[0]:
                            best_by_kp[m0.trainIdx] = (float(m0.distance), i_lm, (ku, kv), max(0.2, wt))
                    for _, i_lm, uv_pt, wt in best_by_kp.values():
                        lm = cands[i_lm]
                        corr.append((lm.lm_id, lm.X_w, uv_pt, wt, lm.max_evidence_ts))
                        used_ids.add(lm.lm_id)
        return corr

    def _ransac_epnp(
        self,
        X_w: np.ndarray,
        uv_obs: np.ndarray,
        w2c_raw: np.ndarray,
        K: np.ndarray,
    ) -> Tuple[np.ndarray, np.ndarray]:
        best_inliers, best_err = _evaluate_inliers(
            X_w, uv_obs, w2c_raw, K, self.cfg.ransac_thresh_px, self.cfg.min_depth_m, self.cfg.pnp_max_depth_m
        )
        best_w2c = w2c_raw.copy()
        best_score = (int(np.sum(best_inliers)), -float(np.sum(best_err[best_inliers])) if np.any(best_inliers) else -1e9)
        n = X_w.shape[0]
        dist_coeffs = np.zeros((4, 1), dtype=np.float64)
        for _ in range(int(self.cfg.ransac_iters)):
            idx = self._rng.choice(n, size=4, replace=False)
            ok, rvec, tvec = cv2.solvePnP(
                X_w[idx], uv_obs[idx], K, dist_coeffs, flags=cv2.SOLVEPNP_EPNP
            )
            if not ok:
                continue
            R_cand, _ = cv2.Rodrigues(rvec)
            cand = np.eye(4, dtype=np.float64)
            cand[:3, :3] = R_cand
            cand[:3, 3] = tvec.reshape(3)
            inliers, err = _evaluate_inliers(
                X_w, uv_obs, cand, K, self.cfg.ransac_thresh_px, self.cfg.min_depth_m, self.cfg.pnp_max_depth_m
            )
            score = (int(np.sum(inliers)), -float(np.sum(err[inliers])) if np.any(inliers) else -1e9)
            if score > best_score:
                best_score = score
                best_inliers = inliers
                best_w2c = cand
        return best_w2c, best_inliers

    def _refine_gn_prior(
        self,
        X_in: np.ndarray,
        uv_in: np.ndarray,
        w_in: np.ndarray,
        w2c_init: np.ndarray,
        w2c_raw: np.ndarray,
        K: np.ndarray,
    ) -> Tuple[Optional[np.ndarray], Optional[str]]:
        fx, fy = float(K[0, 0]), float(K[1, 1])
        T = w2c_init.copy()
        T_raw_inv = _se3_inv(w2c_raw)
        lam_r = float(self.cfg.prior_lambda_rot)
        lam_t = float(self.cfg.prior_lambda_trans)
        delta_h = float(self.cfg.huber_delta_px)

        def eval_obj(mat: np.ndarray) -> Tuple[bool, float, np.ndarray, np.ndarray, np.ndarray]:
            uv_p, Xc = _project_points(X_in, mat, K)
            if np.any(Xc[:, 2] < self.cfg.min_depth_m):
                return False, float("inf"), uv_p, Xc, np.zeros((0,), dtype=np.float64)
            res = (uv_p - uv_in).reshape(-1, 2)
            norms = np.linalg.norm(res, axis=1)
            hw, data_sum = _huber_weights(norms, delta_h)
            eff_w = w_in * hw
            data_cost = float(np.sum(w_in * np.where(norms <= delta_h, 0.5 * norms * norms, delta_h * (norms - 0.5 * delta_h))))
            dT = mat @ T_raw_inv
            d_omega = _so3_log(dT[:3, :3])
            d_t = dT[:3, 3]
            prior_cost = 0.5 * (lam_r * float(np.dot(d_omega, d_omega)) + lam_t * float(np.dot(d_t, d_t)))
            return True, data_cost + prior_cost, res, Xc, eff_w

        ok0, cost_curr, res, Xc, eff_w = eval_obj(T)
        if not ok0:
            T = w2c_raw.copy()
            ok0, cost_curr, res, Xc, eff_w = eval_obj(T)
            if not ok0:
                return None, "ill_conditioned"

        for _ in range(int(self.cfg.gn_steps)):
            H = np.zeros((6, 6), dtype=np.float64)
            g = np.zeros((6,), dtype=np.float64)
            for i in range(X_in.shape[0]):
                x, y, z = float(Xc[i, 0]), float(Xc[i, 1]), float(Xc[i, 2])
                iz = 1.0 / z
                iz2 = iz * iz
                J_proj = np.array(
                    [[fx * iz, 0.0, -fx * x * iz2], [0.0, fy * iz, -fy * y * iz2]],
                    dtype=np.float64,
                )
                J_se3 = np.hstack([-_skew(Xc[i]), np.eye(3, dtype=np.float64)])
                Ji = J_proj @ J_se3
                wi = float(eff_w[i])
                H += wi * (Ji.T @ Ji)
                g += wi * (Ji.T @ res[i])

            dT = T @ T_raw_inv
            d_omega = _so3_log(dT[:3, :3])
            d_t = dT[:3, 3]
            Jp = np.zeros((6, 6), dtype=np.float64)
            Jp[:3, :3] = _so3_jl_inv(d_omega)
            Jp[3:6, :3] = -_skew(d_t)
            Jp[3:6, 3:6] = np.eye(3, dtype=np.float64)
            Wp = np.diag([lam_r, lam_r, lam_r, lam_t, lam_t, lam_t])
            ep = np.concatenate([d_omega, d_t])
            H += Jp.T @ Wp @ Jp + 1e-6 * np.eye(6, dtype=np.float64)
            g += Jp.T @ (Wp @ ep)

            eigvals = np.linalg.eigvalsh(H)
            if eigvals[0] <= 1e-9 or (eigvals[-1] / eigvals[0]) > self.cfg.max_hessian_cond:
                return None, "ill_conditioned"
            step = -np.linalg.solve(H, g)
            if not np.all(np.isfinite(step)):
                return None, "ill_conditioned"
            if float(np.linalg.norm(step)) < 1e-6:
                break
            d_step = np.eye(4, dtype=np.float64)
            d_step[:3, :3] = _so3_exp(step[:3])
            d_step[:3, 3] = step[3:6]
            T_cand = d_step @ T
            ok_c, cost_c, res_c, Xc_c, eff_w_c = eval_obj(T_cand)
            if ok_c and cost_c <= cost_curr:
                T, cost_curr, res, Xc, eff_w = T_cand, cost_c, res_c, Xc_c, eff_w_c
            else:
                break
        return T, None

    def _solve_pnp(
        self,
        corr: List[Tuple[int, np.ndarray, Tuple[float, float], float, float]],
        w2c_raw: np.ndarray,
        K: np.ndarray,
        img_shape: Tuple[int, int],
    ) -> Tuple[bool, np.ndarray, Dict[str, Any]]:
        h, w = img_shape
        info: Dict[str, Any] = {
            "n_corr": len(corr),
            "n_inliers": 0,
            "inlier_ratio": 0.0,
            "rms_before_px": None,
            "rms_after_px": None,
            "delta_trans_m": 0.0,
            "delta_rot_deg": 0.0,
            "max_landmark_source_ts": max((c[4] for c in corr), default=None),
            "fallback_reason": None,
        }
        if len(corr) < self.cfg.min_corr:
            info["fallback_reason"] = "insufficient_landmarks"
            return False, w2c_raw, info

        X_w = np.stack([c[1] for c in corr], axis=0).astype(np.float64)
        uv_obs = np.array([c[2] for c in corr], dtype=np.float64)
        weights = np.array([c[3] for c in corr], dtype=np.float64)

        w2c_cand, inliers = self._ransac_epnp(X_w, uv_obs, w2c_raw, K)
        n_in = int(np.sum(inliers))
        ratio = float(n_in) / float(len(corr))
        info["n_inliers"] = n_in
        info["inlier_ratio"] = ratio
        if n_in < self.cfg.min_inliers or ratio < self.cfg.min_inlier_ratio:
            info["fallback_reason"] = "insufficient_inliers"
            return False, w2c_raw, info

        uv_in = uv_obs[inliers]
        std_u = float(np.std(uv_in[:, 0]))
        std_v = float(np.std(uv_in[:, 1]))
        area_frac = float((np.max(uv_in[:, 0]) - np.min(uv_in[:, 0])) * (np.max(uv_in[:, 1]) - np.min(uv_in[:, 1]))) / float(w * h)
        if std_u < self.cfg.min_std_u_px or std_v < self.cfg.min_std_v_px or area_frac < self.cfg.min_bbox_area_frac:
            info["fallback_reason"] = "poor_spatial_spread"
            return False, w2c_raw, info

        X_in = X_w[inliers]
        w_in = weights[inliers]
        uv_raw_p, Xc_raw = _project_points(X_in, w2c_raw, K)
        if np.any(Xc_raw[:, 2] < self.cfg.min_depth_m):
            info["fallback_reason"] = "raw_negative_depth"
            return False, w2c_raw, info
        rms_before = float(np.sqrt(np.mean(np.sum((uv_raw_p - uv_in) ** 2, axis=1))))
        info["rms_before_px"] = rms_before

        w2c_ref, err_reason = self._refine_gn_prior(X_in, uv_in, w_in, w2c_cand, w2c_raw, K)
        if w2c_ref is None:
            info["fallback_reason"] = err_reason
            return False, w2c_raw, info

        uv_ref_p, Xc_ref = _project_points(X_in, w2c_ref, K)
        if np.any(Xc_ref[:, 2] < self.cfg.min_depth_m):
            info["fallback_reason"] = "refined_negative_depth"
            return False, w2c_raw, info
        rms_after = float(np.sqrt(np.mean(np.sum((uv_ref_p - uv_in) ** 2, axis=1))))
        info["rms_after_px"] = rms_after
        if rms_after > self.cfg.max_reproj_rms_after_px or rms_after >= rms_before - self.cfg.min_reproj_gain_px:
            info["fallback_reason"] = "no_reproj_gain"
            return False, w2c_raw, info

        pos_raw, quat_raw = self._raw_body_pose(w2c_raw)
        pos_new, quat_new = self._raw_body_pose(w2c_ref)
        d_trans, d_rot = _se3_delta_body(pos_raw, quat_raw, pos_new, quat_new)
        info["delta_trans_m"] = d_trans
        info["delta_rot_deg"] = d_rot
        if d_trans > self.cfg.max_trans_m or d_rot > self.cfg.max_rot_deg:
            info["fallback_reason"] = "exceeded_trust_region"
            return False, w2c_raw, info
        return True, w2c_ref, info

    def _update_landmarks(
        self,
        gray: np.ndarray,
        w2c_raw: np.ndarray,
        K: np.ndarray,
        pts_world: Optional[np.ndarray],
        cloud_ts: Optional[float],
        q_hat: Optional[np.ndarray],
        uid: int,
        source_ts: float,
    ) -> None:
        if pts_world is None or cloud_ts is None:
            return
        if self.cfg.require_q_hat and q_hat is None:
            return
        h, w = gray.shape
        depth_map = project_points_to_depth_cpu(
            pts_world, w2c_raw, K, h, w, min_depth_m=self.cfg.min_depth_m, max_depth_m=self.cfg.max_depth_m
        )
        R_cw = w2c_raw[:3, :3]
        t_cw = w2c_raw[:3, 3]
        cam_c = _cam_center(w2c_raw)
        fx, fy, cx, cy = float(K[0, 0]), float(K[1, 1]), float(K[0, 2]), float(K[1, 2])

        def backproj(u: float, v: float, d: float) -> np.ndarray:
            Xc = np.array([(u - cx) * d / fx, (v - cy) * d / fy, d], dtype=np.float64)
            return R_cw.T @ (Xc - t_cw)

        ev_ts = max(float(source_ts), float(cloud_ts))
        to_retire: List[int] = []
        for lm_id, (u, v) in list(self._active_tracks.items()):
            lm = self._landmarks.get(lm_id)
            if lm is None or not (lm.first_ts < source_ts):
                continue
            q_val = _sample_q_hat(q_hat, u, v)
            if q_val is not None and q_val < self.cfg.q_hat_spawn_min:
                if q_val < self.cfg.q_hat_obs_min:
                    to_retire.append(lm_id)
                continue
            d = _sample_smooth_depth(
                depth_map, u, v, self.cfg.depth_patch_radius_px,
                self.cfg.depth_patch_spread_max_m, self.cfg.min_depth_m, self.cfg.max_depth_m
            )
            if d is None:
                continue
            Xw = backproj(u, v, d)
            dist = float(np.linalg.norm(Xw - lm.X_w))
            if dist > self.cfg.retire_pos_tol_m:
                to_retire.append(lm_id)
                continue
            baseline_ok = (
                float(np.linalg.norm(cam_c - lm.first_center)) >= self.cfg.confirm_min_baseline_m
                or (source_ts - lm.first_ts) >= self.cfg.confirm_min_dt_sec
            )
            if dist <= self.cfg.confirm_pos_tol_m and baseline_ok:
                was_confirmed = lm.confirmed
                n_prev = lm.confirm_views
                lm.X_w = (lm.X_w * float(n_prev) + Xw) / float(n_prev + 1)
                lm.confirm_views += 1
                lm.last_ts = max(lm.last_ts, float(source_ts))
                lm.max_evidence_ts = max(lm.max_evidence_ts, ev_ts)
                lm.last_uid = int(uid)
                if q_val is not None:
                    lm.q_weight = 0.5 * lm.q_weight + 0.5 * q_val
                if not was_confirmed and lm.confirmed:
                    self._stats["landmarks_confirmed"] += 1

        for lm_id in to_retire:
            self._landmarks.pop(lm_id, None)
            self._active_tracks.pop(lm_id, None)
            self._stats["landmarks_retired"] += 1

        corners = cv2.goodFeaturesToTrack(
            gray, maxCorners=int(self.cfg.max_corners),
            qualityLevel=float(self.cfg.corner_quality),
            minDistance=float(self.cfg.corner_min_dist_px),
        )
        if corners is None:
            return
        existing_uv = np.array(list(self._active_tracks.values()), dtype=np.float64) if self._active_tracks else np.zeros((0, 2))
        new_pts: List[Tuple[float, float, np.ndarray, float]] = []
        min_d2 = float(self.cfg.corner_min_dist_px) ** 2
        for c in corners.reshape(-1, 2):
            u, v = float(c[0]), float(c[1])
            if not (2.0 <= u <= w - 3.0 and 2.0 <= v <= h - 3.0):
                continue
            if existing_uv.shape[0] > 0:
                d2 = np.min(np.sum((existing_uv - np.array([u, v])) ** 2, axis=1))
                if d2 < min_d2:
                    continue
            q_val = _sample_q_hat(q_hat, u, v)
            if q_val is not None and q_val < self.cfg.q_hat_spawn_min:
                continue
            d = _sample_smooth_depth(
                depth_map, u, v, self.cfg.depth_patch_radius_px,
                self.cfg.depth_patch_spread_max_m, self.cfg.min_depth_m, self.cfg.max_depth_m
            )
            if d is None:
                continue
            new_pts.append((u, v, backproj(u, v, d), 1.0 if q_val is None else q_val))

        kps_in = [cv2.KeyPoint(x=u, y=v, size=float(self.cfg.orb_edge_threshold)) for u, v, _, _ in new_pts]
        desc_by_idx: Dict[int, np.ndarray] = {}
        if kps_in:
            # Match back computed descriptors by rounded position because ORB.compute drops border keypoints.
            kps_out, descs_out = self._orb.compute(gray, kps_in)
            if kps_out is not None and descs_out is not None:
                for kp_o, d_o in zip(kps_out, descs_out):
                    best_i = min(
                        range(len(new_pts)),
                        key=lambda idx: (new_pts[idx][0] - kp_o.pt[0]) ** 2 + (new_pts[idx][1] - kp_o.pt[1]) ** 2,
                    )
                    if (new_pts[best_i][0] - kp_o.pt[0]) ** 2 + (new_pts[best_i][1] - kp_o.pt[1]) ** 2 <= 1.0:
                        desc_by_idx[best_i] = np.array(d_o, copy=True)

        for idx, (u, v, Xw, q_val) in enumerate(new_pts):
            lm_id = self._next_lm_id
            self._next_lm_id += 1
            self._landmarks[lm_id] = _Landmark(
                lm_id=lm_id,
                X_w=Xw,
                first_ts=float(source_ts),
                last_ts=float(source_ts),
                max_evidence_ts=ev_ts,
                first_center=cam_c.copy(),
                confirm_views=1,
                q_weight=float(q_val),
                desc=desc_by_idx.get(idx),
                last_uid=int(uid),
            )
            self._active_tracks[lm_id] = (u, v)
            self._stats["landmarks_spawned"] += 1
        self._prune_landmark_bank()

    def _prune_landmark_bank(self) -> None:
        confirmed = [lm for lm in self._landmarks.values() if lm.confirmed]
        tentative = [lm for lm in self._landmarks.values() if not lm.confirmed]
        if len(confirmed) > self.cfg.max_confirmed_landmarks:
            confirmed.sort(key=lambda lm: (lm.confirm_views, lm.last_ts))
            for lm in confirmed[: len(confirmed) - self.cfg.max_confirmed_landmarks]:
                self._landmarks.pop(lm.lm_id, None)
                self._active_tracks.pop(lm.lm_id, None)
        if len(tentative) > self.cfg.max_tentative_landmarks:
            tentative.sort(key=lambda lm: lm.last_ts)
            for lm in tentative[: len(tentative) - self.cfg.max_tentative_landmarks]:
                self._landmarks.pop(lm.lm_id, None)
                self._active_tracks.pop(lm.lm_id, None)

    def _handle_keyframe(self, pkt: Dict[str, Any]) -> None:
        t0 = time.monotonic()
        uid = int(pkt["uid"])
        source_ts = float(pkt["source_ts"])
        w2c_raw = pkt["w2c_raw"]
        if source_ts <= self._last_kf_ts:
            self._record_immediate_fallback(uid, source_ts, w2c_raw, "non_monotonic_source_ts")
            with self._lock:
                self._stats["keyframes_processed"] += 1
            return
        gray = _to_gray_u8(pkt["rgb_u8"])
        self._propagate_tracks(gray)

        corr = self._collect_correspondences(gray, w2c_raw, pkt["K"], pkt["q_hat"], source_ts)
        accepted, w2c_out, pnp_info = self._solve_pnp(corr, w2c_raw, pkt["K"], gray.shape)
        pnp_ms = (time.monotonic() - t0) * 1000.0
        if accepted and pnp_ms > self.cfg.frame_budget_ms:
            accepted = False
            w2c_out = w2c_raw
            pnp_info["fallback_reason"] = "frame_budget_exceeded"
            pnp_info["delta_trans_m"] = 0.0
            pnp_info["delta_rot_deg"] = 0.0
            with self._lock:
                self._stats["keyframes_deadline_fallback"] += 1

        pos_out, quat_out = self._raw_body_pose(w2c_out if accepted else w2c_raw)

        # Strictly update landmarks AFTER solving PnP using ONLY w2c_raw (zero self-feedback).
        self._update_landmarks(
            gray, w2c_raw, pkt["K"], pkt["pts_world"], pkt["cloud_ts"], pkt["q_hat"],
            uid, source_ts,
        )
        self._prev_gray = gray
        self._last_frame_ts = max(self._last_frame_ts, source_ts)
        self._last_kf_ts = source_ts
        elapsed_ms = (time.monotonic() - t0) * 1000.0

        confirmed_n = sum(1 for lm in self._landmarks.values() if lm.confirmed)
        log_row = {
            "uid": uid,
            "source_ts": source_ts,
            "accepted": bool(accepted),
            "pnp_elapsed_ms": float(pnp_ms),
            "elapsed_ms": float(elapsed_ms),
            "confirmed_bank_size": int(confirmed_n),
            **pnp_info,
        }
        self._record_result(uid, source_ts, pos_out, quat_out, log_row)
        with self._lock:
            self._stats["keyframes_processed"] += 1
            if accepted:
                self._stats["pnp_accepted"] += 1
            else:
                self._stats["pnp_fallback"] += 1

    def export_outputs(self, model_path: str) -> Dict[str, Any]:
        """Drain worker, write sidecar TUM + frame logs + summary JSON, and return summary."""
        self.stop_and_drain(timeout=5.0)
        os.makedirs(model_path, exist_ok=True)
        with self._lock:
            rows = _sorted_unique_rows(self._records_tum)
            logs = list(self._frame_logs)
            stats = dict(self._stats)
            confirmed_n = sum(1 for lm in self._landmarks.values() if lm.confirmed)
            tentative_n = sum(1 for lm in self._landmarks.values() if not lm.confirmed)

        tum_path = os.path.join(model_path, "trajectory_sidecar.tum")
        written = _write_tum(tum_path, rows)
        frames_path = os.path.join(model_path, "map_sidecar_loc_frames.jsonl")
        with open(frames_path, "w", encoding="utf-8") as fh:
            for item in logs:
                fh.write(json.dumps(item, sort_keys=True) + "\n")

        elapsed = [float(item["elapsed_ms"]) for item in logs if item.get("elapsed_ms") is not None]
        reasons: Dict[str, int] = {}
        for item in logs:
            r = item.get("fallback_reason")
            if r:
                reasons[str(r)] = reasons.get(str(r), 0) + 1
        causal_violations = sum(
            1 for item in logs
            if item.get("max_landmark_source_ts") is not None
            and float(item["max_landmark_source_ts"]) >= float(item["source_ts"])
        )
        n_kf = len(logs)
        n_acc = sum(1 for item in logs if item.get("accepted"))
        summary = {
            "schema": "map-sidecar-loc-summary-v1",
            "pose_chain": self.pose_chain,
            "tum_path": tum_path,
            "frames_jsonl_path": frames_path,
            "tum_rows": int(written),
            "keyframes_logged": int(n_kf),
            "accepted_count": int(n_acc),
            "fallback_count": int(n_kf - n_acc),
            "accept_rate": (float(n_acc) / float(n_kf)) if n_kf else 0.0,
            "fallback_reasons": reasons,
            "causal_violations": int(causal_violations),
            "confirmed_landmarks_end": int(confirmed_n),
            "tentative_landmarks_end": int(tentative_n),
            "elapsed_ms": {
                "mean": float(np.mean(elapsed)) if elapsed else None,
                "median": float(np.median(elapsed)) if elapsed else None,
                "p95": float(np.percentile(elapsed, 95)) if elapsed else None,
                "max": float(np.max(elapsed)) if elapsed else None,
            },
            "stats": stats,
        }
        summary_path = os.path.join(model_path, "map_sidecar_loc_summary.json")
        with open(summary_path, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2, sort_keys=True)
            fh.write("\n")
        return summary
