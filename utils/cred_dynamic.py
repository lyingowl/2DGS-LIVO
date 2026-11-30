"""Class-agnostic spatiotemporal dynamic credibility module (`CRED-D1`, Goal G15).

Pure CPU Python + NumPy + OpenCV module (zero torch / CUDA / ROS imports)
implementing the Phase 2 Module D frontend:
  1. Causal FAST-LIVO2 `/aft_mapped_to_init` dual-branch de-sawtooth filter.
  2. Nearest-LiDAR Voronoi depth densification + analytic ego-flow & depth Jacobian.
  3. Adaptive residual covariance `Sigma_r(dt_ms, dtheta_rad, dist_voronoi)`.
  4. Complementary ego-warped photometric L1 + Mahalanobis D^2 static probability fusion.
  5. Ego-warped 3-state causal log-odds temporal credibility filter (`STATIC/UNCERTAIN/DYNAMIC`),
     emitting both dense pixel posteriors `q_hat` and scalar frame credibility `C_i`
     ready for Module B (`utils/sched_budget.py`).
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

STATE_STATIC: int = 0
STATE_UNCERTAIN: int = 1
STATE_DYNAMIC: int = 2


@dataclass(frozen=True)
class CredibilityConfig:
    """Configuration for class-agnostic dynamic credibility estimation."""

    desawtooth_dt_ms: float = 25.0
    min_depth_m: float = 0.2
    max_depth_m: float = 20.0
    min_reproj_z_m: float = 0.1
    winsize: int = 11
    levels: int = 3
    iterations: int = 2
    sigma_f0: float = 1.0
    sigma_grad: float = 2.0
    sigma_d_sparse: float = 0.15
    sigma_d_interp_slope: float = 0.02
    dt_nom_ms: float = 33.0
    c_dt: float = 0.8
    c_omega: float = 0.22
    sigma_photo: float = 10.0
    k_photo_grad: float = 40.0
    w_flow: float = 0.65
    w_photo: float = 0.35
    temporal_decay: float = 0.65
    temporal_tau_ms: float = 1500.0
    log_odds_clip: float = 4.0
    tau_static: float = 0.70
    tau_dyn: float = 0.30
    use_adaptive_cov: bool = True
    use_photo_fusion: bool = True
    use_temporal_filter: bool = True
    flow_backend: str = "farneback"
    flow_scale: float = 1.0


def _se3_inv(w2c: np.ndarray) -> np.ndarray:
    """Fast closed-form SE(3) inverse avoiding general 4x4 np.linalg.inv."""
    m = np.asarray(w2c, dtype=np.float64)
    rt = m[:3, :3].T
    out = np.eye(4, dtype=np.float64)
    out[:3, :3] = rt
    out[:3, 3] = -(rt @ m[:3, 3])
    return out


class OdomDeSawtoothFilter:
    """Thread-safe causal filter removing FAST-LIVO2 dual-branch <=25ms sawtooth updates."""

    def __init__(self, min_dt_ms: float = 25.0) -> None:
        self.min_dt_ns: int = int(round(float(min_dt_ms) * 1e6))
        self._lock = threading.RLock()
        self._last_accepted_ns: Optional[int] = None
        self.accepted_count: int = 0
        self.rejected_count: int = 0

    def reset(self) -> None:
        with self._lock:
            self._last_accepted_ns = None
            self.accepted_count = 0
            self.rejected_count = 0

    def accept(self, stamp_ns: int) -> bool:
        ts = int(stamp_ns)
        with self._lock:
            if self._last_accepted_ns is None:
                self._last_accepted_ns = ts
                self.accepted_count += 1
                return True
            if (ts - self._last_accepted_ns) > self.min_dt_ns:
                self._last_accepted_ns = ts
                self.accepted_count += 1
                return True
            self.rejected_count += 1
            return False


def densify_depth_voronoi(
    depth_sparse: np.ndarray, min_z: float = 0.2, max_z: float = 20.0
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Nearest-LiDAR Voronoi depth fill via OpenCV distanceTransformWithLabels."""
    valid = (depth_sparse > min_z) & (depth_sparse < max_z) & np.isfinite(depth_sparse)
    v_flat = np.flatnonzero(valid)
    if v_flat.size == 0:
        zeros = np.zeros_like(depth_sparse, dtype=np.float32)
        infs = np.full_like(depth_sparse, np.inf, dtype=np.float32)
        return zeros, infs, valid
    inv_mask = (~valid).astype(np.uint8)
    dist, labels = cv2.distanceTransformWithLabels(
        inv_mask, cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL
    )
    idx = np.clip(labels.reshape(-1) - 1, 0, v_flat.size - 1)
    depth_dense = (
        depth_sparse.reshape(-1)[v_flat[idx]].reshape(depth_sparse.shape).astype(np.float32, copy=False)
    )
    return depth_dense, dist.astype(np.float32, copy=False), valid


def compute_relative_motion_stats(
    w2c_ref: np.ndarray, w2c_curr: np.ndarray, T_rel: Optional[np.ndarray] = None
) -> Tuple[np.ndarray, float, float]:
    """Return relative transform T_ref_curr = w2c_ref @ inv(w2c_curr), rotation angle (rad), translation (m)."""
    rel = T_rel if T_rel is not None else (np.asarray(w2c_ref, dtype=np.float64) @ _se3_inv(w2c_curr))
    cos_ang = float(np.clip((np.trace(rel[:3, :3]) - 1.0) * 0.5, -1.0, 1.0))
    dtheta_rad = float(math.acos(cos_ang))
    trans_m = float(np.linalg.norm(rel[:3, 3]))
    return rel, dtheta_rad, trans_m


def build_pixel_ray_cache(height: int, width: int, K: np.ndarray) -> Dict[str, Any]:
    """Precompute normalized camera rays and float32 pixel grids for (H, W, K)."""
    fx, fy = float(K[0, 0]), float(K[1, 1])
    cx, cy = float(K[0, 2]), float(K[1, 2])
    us_f32, vs_f32 = np.meshgrid(
        np.arange(width, dtype=np.float32), np.arange(height, dtype=np.float32)
    )
    u_grid = us_f32.reshape(-1).astype(np.float64)
    v_grid = vs_f32.reshape(-1).astype(np.float64)
    rays_f64 = np.vstack([(u_grid - cx) / fx, (v_grid - cy) / fy, np.ones_like(u_grid)])
    rays_f32 = rays_f64.astype(np.float32)
    return {
        "us_f32": us_f32,
        "vs_f32": vs_f32,
        "u_grid": u_grid,
        "v_grid": v_grid,
        "u_flat_f32": us_f32.reshape(-1),
        "v_flat_f32": vs_f32.reshape(-1),
        "rays_f64": rays_f64,
        "rays_f32": rays_f32,
        "K": np.asarray(K, dtype=np.float64).copy(),
        "fx_avg": 0.5 * (fx + fy),
    }


def _ego_flow_jac_core(
    depth: np.ndarray,
    w2c_prev: np.ndarray,
    w2c_curr: np.ndarray,
    u_grid: np.ndarray,
    v_grid: np.ndarray,
    rays: np.ndarray,
    K: np.ndarray,
    min_z: float,
    max_z: float,
    min_reproj_z: float,
    use_float32: bool = False,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    h, w = depth.shape
    T_rel = np.asarray(w2c_prev, dtype=np.float64) @ _se3_inv(w2c_curr)
    if use_float32:
        T32 = T_rel.astype(np.float32)
        fx, fy = np.float32(K[0, 0]), np.float32(K[1, 1])
        cx, cy = np.float32(K[0, 2]), np.float32(K[1, 2])
        R, t = T32[:3, :3], T32[:3, 3]
        D = depth.reshape(-1).astype(np.float32, copy=False)
        a = R @ rays.astype(np.float32, copy=False)
        Xp, Yp, Zp = D * a[0] + t[0], D * a[1] + t[1], D * a[2] + t[2]
        ok = (D > np.float32(min_z)) & (D < np.float32(max_z)) & np.isfinite(D) & (Zp > np.float32(min_reproj_z))
        safe_Z = np.where(ok, Zp, np.float32(1.0))
        inv_Z = np.float32(1.0) / safe_Z
        u_pred = fx * Xp * inv_Z + cx
        v_pred = fy * Yp * inv_Z + cy
        u0 = u_grid.astype(np.float32, copy=False)
        v0 = v_grid.astype(np.float32, copy=False)
        inv_Z2 = inv_Z * inv_Z
        return (
            (u_pred - u0).reshape(h, w),
            (v_pred - v0).reshape(h, w),
            (fx * (a[0] * t[2] - a[2] * t[0]) * inv_Z2).reshape(h, w),
            (fy * (a[1] * t[2] - a[2] * t[1]) * inv_Z2).reshape(h, w),
            ok.reshape(h, w),
            T_rel,
        )

    fx, fy = float(K[0, 0]), float(K[1, 1])
    cx, cy = float(K[0, 2]), float(K[1, 2])
    R, t = T_rel[:3, :3], T_rel[:3, 3]
    D_flat = depth.reshape(-1).astype(np.float64)
    valid_d = (D_flat > min_z) & (D_flat < max_z) & np.isfinite(D_flat)
    a = R @ rays
    Xp = D_flat * a[0] + t[0]
    Yp = D_flat * a[1] + t[1]
    Zp = D_flat * a[2] + t[2]
    ok = valid_d & (Zp > min_reproj_z)
    safe_Z = np.where(ok, Zp, 1.0)
    inv_Z = 1.0 / safe_Z
    u_pred = fx * Xp * inv_Z + cx
    v_pred = fy * Yp * inv_Z + cy
    inv_Z2 = inv_Z * inv_Z
    return (
        (u_pred - u_grid).reshape(h, w).astype(np.float32),
        (v_pred - v_grid).reshape(h, w).astype(np.float32),
        (fx * (a[0] * t[2] - a[2] * t[0]) * inv_Z2).reshape(h, w).astype(np.float32),
        (fy * (a[1] * t[2] - a[2] * t[1]) * inv_Z2).reshape(h, w).astype(np.float32),
        ok.reshape(h, w),
        T_rel,
    )


def compute_ego_flow_and_depth_jac(
    depth: np.ndarray,
    w2c_prev: np.ndarray,
    w2c_curr: np.ndarray,
    u_grid: np.ndarray,
    v_grid: np.ndarray,
    rays: np.ndarray,
    K: np.ndarray,
    min_z: float = 0.2,
    max_z: float = 20.0,
    min_reproj_z: float = 0.1,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized analytic static ego-flow f_s(u) and depth Jacobian J_d(u) = df_s/dD."""
    fs_x, fs_y, jd_x, jd_y, ok, _ = _ego_flow_jac_core(
        depth, w2c_prev, w2c_curr, u_grid, v_grid, rays, K, min_z, max_z, min_reproj_z, use_float32=False
    )
    return fs_x, fs_y, jd_x, jd_y, ok


def compute_ego_remap_coords(
    depth: np.ndarray,
    w2c_ref: np.ndarray,
    w2c_curr: np.ndarray,
    rays_f32: np.ndarray,
    K: np.ndarray,
    min_z: float = 0.2,
    max_z: float = 20.0,
    min_reproj_z: float = 0.1,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fast float32 backward reprojection map (map_x, map_y, in_view) from curr -> ref."""
    h, w = depth.shape
    fx, fy = np.float32(K[0, 0]), np.float32(K[1, 1])
    cx, cy = np.float32(K[0, 2]), np.float32(K[1, 2])
    T_rel = (np.asarray(w2c_ref, dtype=np.float64) @ _se3_inv(w2c_curr)).astype(np.float32)
    R, t = T_rel[:3, :3], T_rel[:3, 3]
    D_flat = depth.reshape(-1).astype(np.float32, copy=False)
    a = R @ rays_f32
    Xp, Yp, Zp = D_flat * a[0] + t[0], D_flat * a[1] + t[1], D_flat * a[2] + t[2]

    ok = (D_flat > np.float32(min_z)) & (D_flat < np.float32(max_z)) & (Zp > np.float32(min_reproj_z))
    safe_Z = np.where(ok, Zp, np.float32(1.0))
    inv_Z = np.float32(1.0) / safe_Z
    map_x = (fx * Xp * inv_Z + cx).reshape(h, w)
    map_y = (fy * Yp * inv_Z + cy).reshape(h, w)
    ok2d = ok.reshape(h, w)
    in_view = (
        ok2d
        & (map_x >= np.float32(0.0))
        & (map_x <= np.float32(w - 1.0))
        & (map_y >= np.float32(0.0))
        & (map_y <= np.float32(h - 1.0))
    )
    return map_x, map_y, in_view


def compute_adaptive_sigma_f(
    dt_ms: float, dtheta_rad: float, fx_avg: float, cfg: CredibilityConfig
) -> float:
    """Compute time-gap and angular-rate inflated flow noise std (pixels)."""
    if not cfg.use_adaptive_cov:
        return float(cfg.sigma_f0)
    dt_excess = max(0.0, float(dt_ms) / max(float(cfg.dt_nom_ms), 1.0) - 1.0)
    sig_dt = float(cfg.c_dt) * dt_excess
    sig_rot = float(cfg.c_omega) * max(float(fx_avg), 1.0) * abs(float(dtheta_rad))
    return float(math.sqrt(float(cfg.sigma_f0) ** 2 + sig_dt ** 2 + sig_rot ** 2))


def compute_mahalanobis_d2(
    rx: np.ndarray,
    ry: np.ndarray,
    gx: np.ndarray,
    gy: np.ndarray,
    jd_x: np.ndarray,
    jd_y: np.ndarray,
    sigma_f: float,
    sigma_grad: float,
    sigma_d: float | np.ndarray,
    sigma_d_is_variance: bool = False,
) -> np.ndarray:
    """Closed-form 2x2 Mahalanobis quadratic form D^2 = r^T Sigma_r^-1 r."""
    sf2 = np.float32(sigma_f * sigma_f)
    sg2 = np.float32(sigma_grad * sigma_grad)
    if isinstance(sigma_d, np.ndarray):
        sd2 = sigma_d.astype(np.float32, copy=False) if sigma_d_is_variance else (sigma_d * sigma_d)
    else:
        sd2 = np.float32(sigma_d if sigma_d_is_variance else (sigma_d * sigma_d))

    sxx = sf2 + sg2 * (gx * gx) + sd2 * (jd_x * jd_x)
    syy = sf2 + sg2 * (gy * gy) + sd2 * (jd_y * jd_y)
    sxy = sg2 * (gx * gy) + sd2 * (jd_x * jd_y)
    det = np.maximum(sxx * syy - sxy * sxy, np.float32(1e-12))
    return (syy * (rx * rx) - np.float32(2.0) * sxy * (rx * ry) + sxx * (ry * ry)) / det


def compute_ego_warp_photo_l1(
    gray_curr: np.ndarray,
    gray_prev: np.ndarray,
    fs_x: np.ndarray,
    fs_y: np.ndarray,
    us_f32: np.ndarray,
    vs_f32: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute ego-warped photometric L1 residual and in-view validity mask."""
    h, w = gray_curr.shape
    map_x = us_f32 + fs_x
    map_y = vs_f32 + fs_y
    warped_u8 = cv2.remap(
        gray_prev, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )
    photo_l1 = cv2.absdiff(gray_curr, warped_u8).astype(np.float32)
    in_view = (
        (map_x >= np.float32(0.0))
        & (map_x <= np.float32(w - 1.0))
        & (map_y >= np.float32(0.0))
        & (map_y <= np.float32(h - 1.0))
    )
    return photo_l1, in_view


def fuse_multimodal_static_prob(
    d2: np.ndarray,
    warp_photo_l1: np.ndarray,
    grad_mag: np.ndarray,
    photo_in_view: np.ndarray,
    cfg: CredibilityConfig,
) -> Tuple[np.ndarray, np.ndarray]:
    """Combine flow D^2 and warped photometric L1 into static probability and anomaly score."""
    if not cfg.use_photo_fusion:
        neg_log_p = np.float32(0.5) * np.maximum(d2, np.float32(0.0))
        p_obs = np.clip(
            np.exp(-np.minimum(neg_log_p, np.float32(30.0))),
            np.float32(1e-4),
            np.float32(1.0 - 1e-4),
        )
        return p_obs, d2.astype(np.float32, copy=False)

    s_p = np.float32(cfg.sigma_photo) + np.float32(cfg.k_photo_grad) * grad_mag
    zp2 = (warp_photo_l1 / np.maximum(s_p, np.float32(1.0))) ** 2
    log_term_photo = np.where(photo_in_view, np.float32(0.5) * zp2, np.float32(0.6931472))
    neg_log_p = (
        np.float32(0.5 * cfg.w_flow) * np.maximum(d2, np.float32(0.0))
        + np.float32(cfg.w_photo) * log_term_photo
    )
    p_obs = np.clip(
        np.exp(-np.minimum(neg_log_p, np.float32(30.0))),
        np.float32(1e-4),
        np.float32(1.0 - 1e-4),
    )
    return p_obs, neg_log_p


class TemporalCredibilityMap:
    """Thread-safe ego-warped causal 3-state log-odds credibility tracker."""

    def __init__(self, cfg: CredibilityConfig) -> None:
        self.cfg = cfg
        self._lock = threading.RLock()
        self._log_odds: Optional[np.ndarray] = None
        self._prev_w2c: Optional[np.ndarray] = None
        self._prev_ns: Optional[int] = None

    def reset(self) -> None:
        with self._lock:
            self._log_odds = None
            self._prev_w2c = None
            self._prev_ns = None

    def classify_states(self, q_static: np.ndarray) -> np.ndarray:
        states = np.full(q_static.shape, STATE_UNCERTAIN, dtype=np.uint8)
        states[q_static >= np.float32(self.cfg.tau_static)] = STATE_STATIC
        states[q_static <= np.float32(self.cfg.tau_dyn)] = STATE_DYNAMIC
        return states

    def update(
        self,
        p_obs: np.ndarray,
        depth_dense: np.ndarray,
        w2c_curr: np.ndarray,
        curr_ns: Optional[int],
        rays_f32: np.ndarray,
        K: np.ndarray,
        valid_mask: np.ndarray,
        direct_warp_xy: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]] = None,
    ) -> Tuple[np.ndarray, np.ndarray, float]:
        """Warp prior log-odds into curr, fuse observation logit, emit (q_hat, states, C_i)."""
        logit_obs = np.log(p_obs / (np.float32(1.0) - p_obs))
        clip_lim = np.float32(self.cfg.log_odds_clip)
        with self._lock:
            if (not self.cfg.use_temporal_filter) or self._log_odds is None or self._log_odds.shape != p_obs.shape:
                log_odds = np.clip(logit_obs, -clip_lim, clip_lim)
            else:
                if direct_warp_xy is not None:
                    map_x, map_y, in_view = direct_warp_xy
                else:
                    map_x, map_y, in_view = compute_ego_remap_coords(
                        depth_dense,
                        self._prev_w2c if self._prev_w2c is not None else w2c_curr,
                        w2c_curr,
                        rays_f32,
                        K,
                        min_z=self.cfg.min_depth_m,
                        max_z=self.cfg.max_depth_m,
                        min_reproj_z=self.cfg.min_reproj_z_m,
                    )
                mx_safe = np.where(in_view, map_x, np.float32(-1.0))
                my_safe = np.where(in_view, map_y, np.float32(-1.0))
                warped_prior = cv2.remap(
                    self._log_odds, mx_safe, my_safe, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0
                )
                if curr_ns is not None and self._prev_ns is not None and curr_ns > self._prev_ns:
                    dt_kf_ms = float(curr_ns - self._prev_ns) / 1e6
                    decay = float(self.cfg.temporal_decay) ** max(
                        1.0, dt_kf_ms / max(float(self.cfg.temporal_tau_ms), 1.0)
                    )
                else:
                    decay = float(self.cfg.temporal_decay)
                log_odds = np.clip(np.float32(decay) * warped_prior + logit_obs, -clip_lim, clip_lim)
            if self.cfg.use_temporal_filter:
                self._log_odds = log_odds
                self._prev_w2c = np.asarray(w2c_curr, dtype=np.float64).copy()
                self._prev_ns = int(curr_ns) if curr_ns is not None else None

        q_hat = np.float32(1.0) / (np.float32(1.0) + np.exp(-log_odds))
        states = self.classify_states(q_hat)
        n_val = int(np.count_nonzero(valid_mask))
        frame_cred_c = float(np.sum(q_hat, where=valid_mask) / float(n_val)) if n_val > 0 else 1.0
        return q_hat, states, float(np.clip(frame_cred_c, 0.0, 1.0))


class DynamicCredibilityEstimator:
    """End-to-end pure-CPU Module D pipeline returning posterior q_hat, states, and timings."""

    def __init__(self, cfg: Optional[CredibilityConfig] = None) -> None:
        self.cfg = cfg if cfg is not None else CredibilityConfig()
        if self.cfg.flow_backend not in ("farneback", "dis_ultrafast", "dis_fast"):
            raise ValueError(f"Unsupported flow_backend: {self.cfg.flow_backend!r}")
        if not (0.0 < float(self.cfg.flow_scale) <= 1.0):
            raise ValueError(f"flow_scale must lie in (0, 1], got {self.cfg.flow_scale!r}")
        self.odom_filter = OdomDeSawtoothFilter(self.cfg.desawtooth_dt_ms)
        self.temporal = TemporalCredibilityMap(self.cfg)
        self._lock = threading.RLock()
        self._tls = threading.local()
        self._cache: Optional[Tuple[Tuple[int, int, Tuple[float, ...]], Dict[str, Any]]] = None

    def _get_dis_flow(self) -> Any:
        dis = getattr(self._tls, "dis_flow", None)
        if dis is None:
            preset = (
                cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST
                if self.cfg.flow_backend == "dis_ultrafast"
                else cv2.DISOPTICAL_FLOW_PRESET_FAST
            )
            dis = cv2.DISOpticalFlow_create(preset)
            self._tls.dis_flow = dis
        return dis

    def _compute_optical_flow(self, gc: np.ndarray, gp: np.ndarray) -> np.ndarray:
        scale = float(self.cfg.flow_scale)
        h, w = gc.shape[:2]
        if scale < 1.0:
            sw = max(8, int(round(w * scale)))
            sh = max(8, int(round(h * scale)))
            gc_in = cv2.resize(gc, (sw, sh), interpolation=cv2.INTER_AREA)
            gp_in = cv2.resize(gp, (sw, sh), interpolation=cv2.INTER_AREA)
        else:
            gc_in, gp_in = gc, gp
            sw, sh = w, h

        if self.cfg.flow_backend == "farneback":
            flow = cv2.calcOpticalFlowFarneback(
                gc_in, gp_in, None, 0.5, self.cfg.levels, self.cfg.winsize, self.cfg.iterations, 5, 1.2, 0
            )
        else:
            flow = self._get_dis_flow().calc(gc_in, gp_in, None)

        if scale < 1.0:
            flow = cv2.resize(flow, (w, h), interpolation=cv2.INTER_LINEAR)
            flow[..., 0] *= np.float32(float(w) / float(sw))
            flow[..., 1] *= np.float32(float(h) / float(sh))
        return flow

    def reset(self) -> None:
        with self._lock:
            self.odom_filter.reset()
            self.temporal.reset()
            self._cache = None

    def _get_cache(self, h: int, w: int, K: np.ndarray) -> Dict[str, Any]:
        key = (int(h), int(w), tuple(float(x) for x in np.asarray(K).reshape(-1)))
        with self._lock:
            if self._cache is None or self._cache[0] != key:
                self._cache = (key, build_pixel_ray_cache(h, w, K))
            return self._cache[1]

    def process_frame(
        self,
        rgb_curr: np.ndarray,
        rgb_prev: np.ndarray,
        depth_sparse: np.ndarray,
        w2c_curr: np.ndarray,
        w2c_prev: np.ndarray,
        K: np.ndarray,
        dt_prev_ms: float = 33.0,
        curr_ns: Optional[int] = None,
        record_timing: bool = True,
    ) -> Dict[str, Any]:
        h, w = rgb_curr.shape[:2]
        cache = self._get_cache(h, w, K)

        t0 = time.perf_counter()
        gp = cv2.cvtColor(rgb_prev, cv2.COLOR_RGB2GRAY) if rgb_prev.ndim == 3 else rgb_prev
        gc = cv2.cvtColor(rgb_curr, cv2.COLOR_RGB2GRAY) if rgb_curr.ndim == 3 else rgb_curr
        gx = cv2.Sobel(gc, cv2.CV_32F, 1, 0, ksize=3, scale=1.0 / (8.0 * 255.0))
        gy = cv2.Sobel(gc, cv2.CV_32F, 0, 1, ksize=3, scale=1.0 / (8.0 * 255.0))
        t1 = time.perf_counter()

        flow = self._compute_optical_flow(gc, gp)
        t2 = time.perf_counter()

        d_dense, dist_px, valid_sp = densify_depth_voronoi(
            depth_sparse, min_z=self.cfg.min_depth_m, max_z=self.cfg.max_depth_m
        )
        t3 = time.perf_counter()

        fs_x, fs_y, jd_x, jd_y, ok_proj, T_rel = _ego_flow_jac_core(
            d_dense,
            w2c_prev,
            w2c_curr,
            cache["u_flat_f32"],
            cache["v_flat_f32"],
            cache["rays_f32"],
            K,
            self.cfg.min_depth_m,
            self.cfg.max_depth_m,
            self.cfg.min_reproj_z_m,
            use_float32=True,
        )
        rx = flow[..., 0] - fs_x
        ry = flow[..., 1] - fs_y
        t4 = time.perf_counter()

        _, dtheta_rad, trans_m = compute_relative_motion_stats(w2c_prev, w2c_curr, T_rel=T_rel)
        sigma_f = compute_adaptive_sigma_f(dt_prev_ms, dtheta_rad, cache["fx_avg"], self.cfg)
        sd2_arg: float | np.ndarray
        if self.cfg.sigma_d_interp_slope > 0.0:
            sd2_arg = np.float32(self.cfg.sigma_d_sparse ** 2) + np.float32(
                self.cfg.sigma_d_interp_slope ** 2
            ) * (dist_px * dist_px)
            sd_is_var = True
        else:
            sd2_arg = self.cfg.sigma_d_sparse
            sd_is_var = False
        d2 = compute_mahalanobis_d2(
            rx, ry, gx, gy, jd_x, jd_y, sigma_f, self.cfg.sigma_grad, sd2_arg, sigma_d_is_variance=sd_is_var
        )

        photo_l1, photo_in_view = compute_ego_warp_photo_l1(
            gc, gp, fs_x, fs_y, cache["us_f32"], cache["vs_f32"]
        )
        grad_mag = cv2.magnitude(gx, gy)
        p_obs, neg_log_p = fuse_multimodal_static_prob(
            d2, photo_l1, grad_mag, photo_in_view & ok_proj, self.cfg
        )

        with self.temporal._lock:
            direct_xy = None
            if self.temporal._prev_w2c is not None and np.allclose(self.temporal._prev_w2c, w2c_prev, atol=1e-7):
                direct_xy = (cache["us_f32"] + fs_x, cache["vs_f32"] + fs_y, photo_in_view & ok_proj)
            q_hat, states, frame_cred_c = self.temporal.update(
                p_obs, d_dense, w2c_curr, curr_ns, cache["rays_f32"], K, ok_proj & photo_in_view, direct_warp_xy=direct_xy
            )
        t5 = time.perf_counter()

        timing_ms = {
            "gray_grad": (t1 - t0) * 1e3,
            "flow": (t2 - t1) * 1e3,
            "depth_fill": (t3 - t2) * 1e3,
            "ego_proj": (t4 - t3) * 1e3,
            "cred_fusion_temporal": (t5 - t4) * 1e3,
            "total": (t5 - t0) * 1e3,
        } if record_timing else {}

        return {
            "d2": d2,
            "photo_l1": photo_l1,
            "p_obs": p_obs,
            "neg_log_p": neg_log_p,
            "q_static": q_hat,
            "anomaly_score": np.float32(1.0) - q_hat,
            "states": states,
            "frame_cred_c": frame_cred_c,
            "sigma_f_eff": sigma_f,
            "dtheta_rad": dtheta_rad,
            "trans_m": trans_m,
            "valid_sparse": valid_sp & ok_proj,
            "valid_dense": ok_proj & photo_in_view,
            "timing_ms": timing_ms,
        }


def apply_optional_semantic_prior(
    q_static: np.ndarray, semantic_dyn_mask: Optional[np.ndarray], prior_strength: float = 0.0
) -> np.ndarray:
    """Strictly opt-in helper attenuating static posterior inside auxiliary semantic masks."""
    if semantic_dyn_mask is None or prior_strength <= 0.0:
        return q_static
    alpha = np.float32(np.clip(prior_strength, 0.0, 1.0))
    att = np.where(semantic_dyn_mask, np.float32(1.0) - alpha, np.float32(1.0))
    return (q_static * att).astype(np.float32, copy=False)


def check_soft_posterior_risk_bound(
    s_true: np.ndarray, q_hat: np.ndarray, q_true: np.ndarray, losses: np.ndarray
) -> Dict[str, float]:
    """Verify Section 4.2 soft-posterior risk bound |E[q_hat * l] - E[S * l]| <= M * E|q_hat - q|."""
    s_arr = np.asarray(s_true, dtype=np.float64)
    qh = np.asarray(q_hat, dtype=np.float64)
    qt = np.asarray(q_true, dtype=np.float64)
    l_arr = np.asarray(losses, dtype=np.float64)
    risk_true_cond = float(np.mean(qt * l_arr))
    risk_est = float(np.mean(qh * l_arr))
    risk_realized = float(np.mean(s_arr * l_arr))
    m_bound = float(np.max(np.abs(l_arr)))
    rhs = m_bound * float(np.mean(np.abs(qh - qt)))
    lhs_cond = abs(risk_est - risk_true_cond)
    return {
        "risk_realized": risk_realized,
        "risk_true_cond": risk_true_cond,
        "risk_est": risk_est,
        "lhs_cond_diff": lhs_cond,
        "rhs_bound": rhs,
        "bound_holds": bool(lhs_cond <= rhs + 1e-12),
    }
