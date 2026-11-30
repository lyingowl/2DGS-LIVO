#!/usr/bin/env python3
"""CRED-D2 (G15 / Module D): Pure-CPU SLAM adapter wrapping `utils/cred_dynamic.py`.

Zero `torch`, CUDA, or ROS hard dependencies. Every function/method stays <= 150 lines.
Provides:
  - Exact `mode='off'` passthrough (zero estimator allocation, zero OpenCV calls);
  - Thread-safe (`RLock`) stateful keyframe-to-credibility adapter emitting per-pixel
    soft static posterior `q_hat` (H x W, float32 in [0, 1]) for loss masking / Module G
    and scalar keyframe credibility `C_i` in [0, 1] for Module B (`utils/sched_budget.py`);
  - Pure-CPU NumPy sparse LiDAR z-buffer depth projection (avoids GPU->CPU sync stalls);
  - Single-thread OpenCV/OpenBLAS pinning guard (`cv2.setNumThreads(1)`) so `320x240`
    CPU latency remains `P95 <= 20.0 ms`;
  - Causal `/aft_mapped_to_init` dual-branch de-sawtooth gate (`OdomDeSawtoothFilter`).
"""
from __future__ import annotations

import csv
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from utils.cred_dynamic import (
    STATE_DYNAMIC,
    STATE_STATIC,
    STATE_UNCERTAIN,
    CredibilityConfig,
    DynamicCredibilityEstimator,
    OdomDeSawtoothFilter,
    apply_optional_semantic_prior,
)

CRED_D2_MODES: Tuple[str, ...] = ("off", "fast_preset", "fast_dis", "full", "adaptive_cov_only")
CRED_LOG_CSV_FIELDS: Tuple[str, ...] = (
    "frame_uid",
    "dt_prev_ms",
    "dtheta_rad",
    "trans_m",
    "frame_cred_c",
    "dyn_ratio",
    "unc_ratio",
    "q_mean",
    "total_ms",
    "flow_ms",
)


@dataclass(frozen=True)
class CredibilityAdapterConfig:
    """Configuration for the CRED-D2 SLAM credibility adapter."""

    mode: str = "off"
    enable_odom_desawtooth: bool = False
    desawtooth_dt_ms: float = 25.0
    pin_cv2_single_thread: bool = True
    min_depth_m: float = 0.2
    max_depth_m: float = 20.0
    soft_weight_floor: float = 0.05
    semantic_prior_strength: float = 0.0
    default_dt_ms: float = 33.0
    max_dt_ms: float = 500.0
    max_cred_cache: int = 4096
    max_qhat_cache: int = 64
    record_timing: bool = True

    def __post_init__(self) -> None:
        if self.mode not in CRED_D2_MODES:
            raise ValueError(
                f"Unsupported CRED-D2 mode {self.mode!r}; expected one of {CRED_D2_MODES}"
            )
        if not (0.0 <= float(self.soft_weight_floor) <= 1.0):
            raise ValueError("soft_weight_floor must lie in [0.0, 1.0]")
        if not (0.0 <= float(self.semantic_prior_strength) <= 1.0):
            raise ValueError("semantic_prior_strength must lie in [0.0, 1.0]")


@dataclass
class CredibilityResult:
    """Structured output contract from Module D to Loss / Module B / Module G."""

    frame_uid: int
    q_hat: np.ndarray
    states: np.ndarray
    frame_cred_c: float
    dynamic_mask: np.ndarray
    valid_dense: np.ndarray
    valid_sparse: np.ndarray
    dt_prev_ms: float
    dtheta_rad: float
    trans_m: float
    sigma_f_eff: float
    is_bootstrap: bool = False
    timing_ms: Dict[str, float] = field(default_factory=dict)


def pin_single_thread_cpu(apply_cv2: bool = True) -> Dict[str, Any]:
    """Pin OpenCV to 1 thread and report OpenMP/OpenBLAS thread environment state."""
    if apply_cv2:
        cv2.setNumThreads(1)
    cv2_threads = int(cv2.getNumThreads())
    omp_val = os.environ.get("OMP_NUM_THREADS")
    blas_val = os.environ.get("OPENBLAS_NUM_THREADS")
    return {
        "cv2_num_threads": cv2_threads,
        "omp_num_threads": omp_val,
        "openblas_num_threads": blas_val,
        "cv2_pinned": cv2_threads == 1,
        "env_pinned": (omp_val == "1" and blas_val == "1"),
    }


def make_credibility_config(cfg: CredibilityAdapterConfig) -> CredibilityConfig:
    """Translate adapter mode into a frozen `CredibilityConfig` preset."""
    common = dict(
        desawtooth_dt_ms=float(cfg.desawtooth_dt_ms),
        min_depth_m=float(cfg.min_depth_m),
        max_depth_m=float(cfg.max_depth_m),
    )
    if cfg.mode == "fast_dis":
        return CredibilityConfig(
            flow_backend="dis_ultrafast",
            flow_scale=0.5,
            use_adaptive_cov=True,
            use_photo_fusion=True,
            use_temporal_filter=True,
            **common,
        )
    if cfg.mode == "fast_preset":
        return CredibilityConfig(
            winsize=11,
            levels=3,
            iterations=2,
            use_adaptive_cov=True,
            use_photo_fusion=True,
            use_temporal_filter=True,
            **common,
        )
    if cfg.mode == "full":
        return CredibilityConfig(
            winsize=15,
            levels=3,
            iterations=3,
            use_adaptive_cov=True,
            use_photo_fusion=True,
            use_temporal_filter=True,
            **common,
        )
    if cfg.mode == "adaptive_cov_only":
        return CredibilityConfig(
            winsize=11,
            levels=3,
            iterations=2,
            use_adaptive_cov=True,
            use_photo_fusion=False,
            use_temporal_filter=False,
            **common,
        )
    return CredibilityConfig(**common)


def project_points_to_depth_cpu(
    points_world: np.ndarray,
    w2c: np.ndarray,
    K: np.ndarray,
    height: int,
    width: int,
    min_depth_m: float = 0.2,
    max_depth_m: float = 20.0,
) -> np.ndarray:
    """Pure-CPU deterministic z-buffer projection of world (N, 3) points to (H, W) float32 depth."""
    h, w = int(height), int(width)
    depth = np.zeros((h, w), dtype=np.float32)
    pts = np.asarray(points_world, dtype=np.float32)
    if pts.ndim != 2 or pts.shape[0] == 0 or pts.shape[1] < 3:
        return depth

    T = np.asarray(w2c, dtype=np.float32)
    R = T[:3, :3]
    t = T[:3, 3]
    pts_cam = pts[:, :3] @ R.T + t
    z = pts_cam[:, 2]
    in_z = (z > np.float32(min_depth_m)) & (z < np.float32(max_depth_m)) & np.isfinite(z)
    if not np.any(in_z):
        return depth

    pts_cam = pts_cam[in_z]
    z = z[in_z]
    fx, fy = np.float32(K[0, 0]), np.float32(K[1, 1])
    cx, cy = np.float32(K[0, 2]), np.float32(K[1, 2])
    inv_z = np.float32(1.0) / z
    u = np.floor(fx * pts_cam[:, 0] * inv_z + cx).astype(np.int32)
    v = np.floor(fy * pts_cam[:, 1] * inv_z + cy).astype(np.int32)
    in_img = (u >= 0) & (u < w) & (v >= 0) & (v < h)
    if not np.any(in_img):
        return depth

    zbuf = np.full((h * w,), np.inf, dtype=np.float32)
    lin = v[in_img] * w + u[in_img]
    np.minimum.at(zbuf, lin, z[in_img])
    finite = np.isfinite(zbuf)
    depth_flat = depth.reshape(-1)
    depth_flat[finite] = zbuf[finite]
    return depth


def _sanitize_sparse_depth(
    depth_sparse: Optional[np.ndarray],
    lidar_points_world: Optional[np.ndarray],
    w2c_curr: np.ndarray,
    K: np.ndarray,
    height: int,
    width: int,
    min_depth_m: float,
    max_depth_m: float,
) -> np.ndarray:
    """Resolve sparse depth from an existing 2D map or CPU world point cloud."""
    if depth_sparse is not None:
        arr = np.asarray(depth_sparse, dtype=np.float32)
        if arr.shape != (height, width):
            raise ValueError(
                f"depth_sparse shape {arr.shape} does not match image shape {(height, width)}"
            )
        valid = np.isfinite(arr) & (arr > np.float32(min_depth_m)) & (arr < np.float32(max_depth_m))
        return np.where(valid, arr, np.float32(0.0)).astype(np.float32, copy=False)
    if lidar_points_world is not None:
        return project_points_to_depth_cpu(
            lidar_points_world, w2c_curr, K, height, width, min_depth_m, max_depth_m
        )
    return np.zeros((height, width), dtype=np.float32)


def _compute_dt_ms(
    curr_ns: Optional[int],
    prev_ns: Optional[int],
    default_dt_ms: float,
    max_dt_ms: float,
) -> float:
    """Compute positive clamped frame-pair interval in milliseconds."""
    if curr_ns is not None and prev_ns is not None:
        diff_ms = float(int(curr_ns) - int(prev_ns)) / 1e6
        if diff_ms > 0.0:
            return float(min(diff_ms, max_dt_ms))
    return float(default_dt_ms)


def _put_bounded(cache: OrderedDict, key: int, value: Any, max_len: int) -> None:
    """Insert into an OrderedDict while enforcing a strict upper bound."""
    if max_len <= 0:
        return
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > max_len:
        cache.popitem(last=False)


class SlamCredibilityAdapter:
    """Thread-safe pure-CPU adapter connecting SLAM keyframes to Module D / B / G."""

    def __init__(self, cfg: Optional[CredibilityAdapterConfig] = None) -> None:
        self.cfg = cfg if cfg is not None else CredibilityAdapterConfig()
        self._lock = threading.RLock()
        self._estimator: Optional[DynamicCredibilityEstimator] = None
        self._odom_filter: Optional[OdomDeSawtoothFilter] = None
        self._thread_info: Dict[str, Any] = {}
        self._prev_rgb: Optional[np.ndarray] = None
        self._prev_w2c: Optional[np.ndarray] = None
        self._prev_ns: Optional[int] = None
        self._frame_cred_by_uid: OrderedDict[int, float] = OrderedDict()
        self._q_hat_by_uid: OrderedDict[int, np.ndarray] = OrderedDict()
        self._timings_total_ms: List[float] = []
        self._frame_logs: List[Dict[str, Any]] = []
        self._stats: Dict[str, int] = {
            "frames_processed": 0,
            "bootstrap_frames": 0,
            "empty_depth_fallbacks": 0,
            "odom_accepted": 0,
            "odom_rejected": 0,
        }
        if self.cfg.mode != "off":
            if self.cfg.pin_cv2_single_thread:
                self._thread_info = pin_single_thread_cpu(apply_cv2=True)
            else:
                self._thread_info = pin_single_thread_cpu(apply_cv2=False)
            self._estimator = DynamicCredibilityEstimator(make_credibility_config(self.cfg))
            if self.cfg.enable_odom_desawtooth:
                self._odom_filter = OdomDeSawtoothFilter(self.cfg.desawtooth_dt_ms)

    @property
    def enabled(self) -> bool:
        return self.cfg.mode != "off"

    def reset(self) -> None:
        """Clear temporal state, previous keyframe reference, and cached outputs."""
        with self._lock:
            if self._estimator is not None:
                self._estimator.reset()
            if self._odom_filter is not None:
                self._odom_filter.reset()
            self._prev_rgb = None
            self._prev_w2c = None
            self._prev_ns = None
            self._frame_cred_by_uid.clear()
            self._q_hat_by_uid.clear()
            self._timings_total_ms.clear()
            self._frame_logs.clear()
            for key in self._stats:
                self._stats[key] = 0

    def accept_odom_stamp(self, stamp_ns: int) -> bool:
        """Causal `/aft_mapped_to_init` dual-branch de-sawtooth gate; passthrough when OFF."""
        if self._odom_filter is None:
            return True
        accepted = self._odom_filter.accept(int(stamp_ns))
        with self._lock:
            if accepted:
                self._stats["odom_accepted"] += 1
            else:
                self._stats["odom_rejected"] += 1
        return accepted

    def _record_frame_log(
        self,
        frame_uid: int,
        dt_prev_ms: float,
        dtheta_rad: float,
        trans_m: float,
        frame_cred_c: float,
        states: np.ndarray,
        q_hat: np.ndarray,
        total_ms: float,
        flow_ms: float,
    ) -> None:
        self._frame_logs.append(
            {
                "frame_uid": int(frame_uid),
                "dt_prev_ms": float(dt_prev_ms),
                "dtheta_rad": float(dtheta_rad),
                "trans_m": float(trans_m),
                "frame_cred_c": float(frame_cred_c),
                "dyn_ratio": float(np.mean(states == STATE_DYNAMIC)),
                "unc_ratio": float(np.mean(states == STATE_UNCERTAIN)),
                "q_mean": float(np.mean(q_hat)),
                "total_ms": float(total_ms),
                "flow_ms": float(flow_ms),
            }
        )

    def _emit_neutral(
        self,
        frame_uid: int,
        rgb_curr: np.ndarray,
        w2c_curr: np.ndarray,
        curr_ns: Optional[int],
        *,
        is_bootstrap: bool,
        dt_prev_ms: float = 0.0,
    ) -> CredibilityResult:
        h, w = rgb_curr.shape[:2]
        q_hat = np.ones((h, w), dtype=np.float32)
        states = np.full((h, w), STATE_STATIC, dtype=np.uint8)
        dyn_mask = np.zeros((h, w), dtype=bool)
        valid_dense = np.ones((h, w), dtype=bool) if is_bootstrap else np.zeros((h, w), dtype=bool)
        res = CredibilityResult(
            frame_uid=int(frame_uid),
            q_hat=q_hat,
            states=states,
            frame_cred_c=1.0,
            dynamic_mask=dyn_mask,
            valid_dense=valid_dense,
            valid_sparse=np.zeros((h, w), dtype=bool),
            dt_prev_ms=float(dt_prev_ms),
            dtheta_rad=0.0,
            trans_m=0.0,
            sigma_f_eff=0.0,
            is_bootstrap=is_bootstrap,
            timing_ms={"total": 0.0} if self.cfg.record_timing else {},
        )
        self._prev_rgb = np.ascontiguousarray(rgb_curr)
        self._prev_w2c = np.asarray(w2c_curr, dtype=np.float64).copy()
        self._prev_ns = int(curr_ns) if curr_ns is not None else None
        self._stats["frames_processed"] += 1
        if is_bootstrap:
            self._stats["bootstrap_frames"] += 1
        else:
            self._stats["empty_depth_fallbacks"] += 1
        _put_bounded(self._frame_cred_by_uid, int(frame_uid), 1.0, self.cfg.max_cred_cache)
        _put_bounded(self._q_hat_by_uid, int(frame_uid), q_hat, self.cfg.max_qhat_cache)
        self._record_frame_log(int(frame_uid), float(dt_prev_ms), 0.0, 0.0, 1.0, states, q_hat, 0.0, 0.0)
        return res

    def process_keyframe(
        self,
        frame_uid: int,
        rgb_curr: np.ndarray,
        w2c_curr: np.ndarray,
        K: np.ndarray,
        *,
        depth_sparse: Optional[np.ndarray] = None,
        lidar_points_world: Optional[np.ndarray] = None,
        curr_ns: Optional[int] = None,
        rgb_prev: Optional[np.ndarray] = None,
        w2c_prev: Optional[np.ndarray] = None,
        prev_ns: Optional[int] = None,
        semantic_dyn_mask: Optional[np.ndarray] = None,
    ) -> Optional[CredibilityResult]:
        """Compute `q_hat` (H x W, float32) and scalar `C_i` for one keyframe; None when OFF."""
        if self._estimator is None:
            return None

        t_wall0 = time.perf_counter()
        rgb_c = np.ascontiguousarray(rgb_curr)
        if rgb_c.dtype != np.uint8:
            scale = 255.0 if float(np.max(rgb_c)) <= 1.0 else 1.0
            rgb_c = np.clip(rgb_c * scale, 0.0, 255.0).astype(np.uint8)
        h, w = rgb_c.shape[:2]
        w2c_c = np.asarray(w2c_curr, dtype=np.float64)
        k_arr = np.asarray(K, dtype=np.float64)

        with self._lock:
            use_prev_rgb = rgb_prev if rgb_prev is not None else self._prev_rgb
            use_prev_w2c = w2c_prev if w2c_prev is not None else self._prev_w2c
            use_prev_ns = prev_ns if prev_ns is not None else self._prev_ns

            if use_prev_rgb is None or use_prev_w2c is None or use_prev_rgb.shape[:2] != (h, w):
                return self._emit_neutral(frame_uid, rgb_c, w2c_c, curr_ns, is_bootstrap=True)

            rgb_p = np.ascontiguousarray(use_prev_rgb)
            if rgb_p.dtype != np.uint8:
                scale_p = 255.0 if float(np.max(rgb_p)) <= 1.0 else 1.0
                rgb_p = np.clip(rgb_p * scale_p, 0.0, 255.0).astype(np.uint8)

            d_sparse = _sanitize_sparse_depth(
                depth_sparse,
                lidar_points_world,
                w2c_c,
                k_arr,
                h,
                w,
                self.cfg.min_depth_m,
                self.cfg.max_depth_m,
            )
            dt_ms = _compute_dt_ms(curr_ns, use_prev_ns, self.cfg.default_dt_ms, self.cfg.max_dt_ms)
            if not np.any(d_sparse > np.float32(0.0)):
                return self._emit_neutral(
                    frame_uid, rgb_c, w2c_c, curr_ns, is_bootstrap=False, dt_prev_ms=dt_ms
                )

            out = self._estimator.process_frame(
                rgb_c,
                rgb_p,
                d_sparse,
                w2c_c,
                np.asarray(use_prev_w2c, dtype=np.float64),
                k_arr,
                dt_prev_ms=dt_ms,
                curr_ns=curr_ns,
                record_timing=self.cfg.record_timing,
            )
            raw_q = np.nan_to_num(out["q_static"], nan=1.0, posinf=1.0, neginf=0.0)
            q_hat = np.clip(raw_q, np.float32(0.0), np.float32(1.0)).astype(np.float32, copy=False)
            states = out["states"]
            raw_c = float(out["frame_cred_c"])
            frame_c = float(np.clip(raw_c, 0.0, 1.0)) if np.isfinite(raw_c) else 1.0

            if self.cfg.semantic_prior_strength > 0.0 and semantic_dyn_mask is not None:
                q_hat = apply_optional_semantic_prior(
                    q_hat, semantic_dyn_mask, prior_strength=self.cfg.semantic_prior_strength
                )
                states = self._estimator.temporal.classify_states(q_hat)
                valid_d = out["valid_dense"]
                n_val = int(np.count_nonzero(valid_d))
                frame_c = float(np.sum(q_hat, where=valid_d) / float(n_val)) if n_val > 0 else 1.0
                frame_c = float(np.clip(frame_c, 0.0, 1.0))

            self._prev_rgb = rgb_c
            self._prev_w2c = w2c_c.copy()
            self._prev_ns = int(curr_ns) if curr_ns is not None else None
            self._stats["frames_processed"] += 1
            _put_bounded(self._frame_cred_by_uid, int(frame_uid), frame_c, self.cfg.max_cred_cache)
            _put_bounded(self._q_hat_by_uid, int(frame_uid), q_hat, self.cfg.max_qhat_cache)

            timing = dict(out["timing_ms"])
            adapter_total_ms = (time.perf_counter() - t_wall0) * 1e3
            if self.cfg.record_timing:
                timing["adapter_total"] = adapter_total_ms
                self._timings_total_ms.append(adapter_total_ms)
            self._record_frame_log(
                int(frame_uid),
                dt_ms,
                float(out["dtheta_rad"]),
                float(out["trans_m"]),
                frame_c,
                states,
                q_hat,
                adapter_total_ms,
                float(timing.get("flow", 0.0)),
            )

            return CredibilityResult(
                frame_uid=int(frame_uid),
                q_hat=q_hat,
                states=states,
                frame_cred_c=frame_c,
                dynamic_mask=(states == STATE_DYNAMIC),
                valid_dense=out["valid_dense"],
                valid_sparse=out["valid_sparse"],
                dt_prev_ms=dt_ms,
                dtheta_rad=float(out["dtheta_rad"]),
                trans_m=float(out["trans_m"]),
                sigma_f_eff=float(out["sigma_f_eff"]),
                is_bootstrap=False,
                timing_ms=timing,
            )

    def attach_to_camera(self, cam: Any, result: Optional[CredibilityResult]) -> None:
        """Attach Module D outputs to a duck-typed SLAM Camera object; no-op when OFF/None."""
        if not self.enabled or result is None or cam is None:
            return
        cam.cred_q_hat = result.q_hat
        cam.cred_states = result.states
        cam.cred_frame_c = float(result.frame_cred_c)
        cam.cred_dynamic_mask = result.dynamic_mask

    def get_frame_credibility(self, frame_uid: int, default: float = 1.0) -> float:
        """Return scalar `C_i` in [0, 1] for Module B (`utils/sched_budget.py`)."""
        if not self.enabled:
            return float(default)
        with self._lock:
            return float(self._frame_cred_by_uid.get(int(frame_uid), default))

    def get_q_hat(self, frame_uid: int) -> Optional[np.ndarray]:
        """Return cached per-pixel `q_hat` (H, W) float32 for loss masking / Module G."""
        if not self.enabled:
            return None
        with self._lock:
            return self._q_hat_by_uid.get(int(frame_uid))

    def compute_soft_l1_weight_map(self, q_hat: Optional[np.ndarray]) -> Optional[np.ndarray]:
        """Convert `q_hat` to floored soft static loss weights in [floor, 1.0]; None when OFF."""
        if not self.enabled or q_hat is None:
            return None
        floor = np.float32(self.cfg.soft_weight_floor)
        return np.clip(np.asarray(q_hat, dtype=np.float32), floor, np.float32(1.0))

    def get_frame_logs(self) -> List[Dict[str, Any]]:
        """Return a thread-safe snapshot of recorded per-keyframe telemetry rows."""
        with self._lock:
            return [dict(row) for row in self._frame_logs]

    def write_log_csv(self, csv_path: str) -> int:
        """Write per-keyframe credibility telemetry rows to CSV; returns row count written."""
        if not self.enabled or not csv_path:
            return 0
        with self._lock:
            rows = [dict(row) for row in self._frame_logs]
        parent = os.path.dirname(os.path.abspath(csv_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(csv_path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(CRED_LOG_CSV_FIELDS))
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        return len(rows)

    def stats(self) -> Dict[str, Any]:
        """Return thread-safe runtime telemetry summary including latency quantiles."""
        with self._lock:
            lat: Dict[str, Optional[float]] = {
                "n": len(self._timings_total_ms),
                "mean_ms": None,
                "p50_ms": None,
                "p90_ms": None,
                "p95_ms": None,
                "max_ms": None,
            }
            if self._timings_total_ms:
                arr = np.asarray(self._timings_total_ms, dtype=np.float64)
                lat.update(
                    mean_ms=float(np.mean(arr)),
                    p50_ms=float(np.percentile(arr, 50)),
                    p90_ms=float(np.percentile(arr, 90)),
                    p95_ms=float(np.percentile(arr, 95)),
                    max_ms=float(np.max(arr)),
                )
            return {
                "mode": self.cfg.mode,
                "enabled": self.enabled,
                "thread_info": dict(self._thread_info),
                "counters": dict(self._stats),
                "cred_cache_size": len(self._frame_cred_by_uid),
                "qhat_cache_size": len(self._q_hat_by_uid),
                "latency": lat,
            }


def build_credibility_adapter(slam_args: Any = None) -> SlamCredibilityAdapter:
    """Factory reading `[CRED-D2, experimental]` CLI attributes from `slam_args`."""
    if slam_args is None:
        return SlamCredibilityAdapter(CredibilityAdapterConfig(mode="off"))
    cfg = CredibilityAdapterConfig(
        mode=str(getattr(slam_args, "cred_d2_mode", "off") or "off"),
        enable_odom_desawtooth=bool(getattr(slam_args, "cred_d2_odom_desawtooth", False)),
        soft_weight_floor=float(getattr(slam_args, "cred_d2_soft_floor", 0.05)),
        pin_cv2_single_thread=True,
        semantic_prior_strength=0.0,
    )
    return SlamCredibilityAdapter(cfg)


__all__ = [
    "CRED_D2_MODES",
    "CRED_LOG_CSV_FIELDS",
    "STATE_DYNAMIC",
    "STATE_STATIC",
    "STATE_UNCERTAIN",
    "CredibilityAdapterConfig",
    "CredibilityResult",
    "SlamCredibilityAdapter",
    "build_credibility_adapter",
    "make_credibility_config",
    "pin_single_thread_cpu",
    "project_points_to_depth_cpu",
]
