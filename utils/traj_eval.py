"""Pure NumPy/SciPy TUM trajectory localization evaluator (ATE & RPE).

Zero torch, CUDA, or ROS dependencies. Implements exact rigid SE(3) Umeyama
alignment (fixed scale 1.0, ``det(R) = +1``), nearest-timestamp association
matching ``evo``'s ``nearest_time`` protocol, translational/rotational ATE, and
time-delta RPE.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Tuple

import numpy as np


def load_tum(path: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Load a TUM trajectory file ``timestamp tx ty tz qx qy qz qw``.

    Returns stably timestamp-sorted ``(timestamps (N,), positions (N, 3),
    quats_xyzw (N, 4))`` as ``float64`` numpy arrays with unit quaternions.
    """
    rows = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            parts = s.split()
            if len(parts) < 8:
                continue
            vals = [float(x) for x in parts[:8]]
            if not all(math.isfinite(v) for v in vals):
                continue
            rows.append(vals)

    if not rows:
        return (
            np.zeros((0,), dtype=np.float64),
            np.zeros((0, 3), dtype=np.float64),
            np.zeros((0, 4), dtype=np.float64),
        )

    arr = np.asarray(rows, dtype=np.float64)
    order = np.argsort(arr[:, 0], kind="mergesort")
    arr = arr[order]

    ts = arr[:, 0].copy()
    pos = arr[:, 1:4].copy()
    quats = arr[:, 4:8].copy()
    norms = np.linalg.norm(quats, axis=1, keepdims=True)
    valid_q = norms[:, 0] > 1e-12
    quats[valid_q] /= norms[valid_q]
    quats[~valid_q] = np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float64)
    return ts, pos, quats


def associate_timestamps(
    ts_est: np.ndarray,
    ts_gt: np.ndarray,
    max_dt: float = 0.02,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Nearest-neighbor timestamp association within ``max_dt`` seconds.

    Returns ``(est_indices, gt_indices, abs_dt_residuals)``.
    """
    est = np.asarray(ts_est, dtype=np.float64).reshape(-1)
    gt = np.asarray(ts_gt, dtype=np.float64).reshape(-1)
    if est.size == 0 or gt.size == 0:
        return (
            np.zeros((0,), dtype=np.int64),
            np.zeros((0,), dtype=np.int64),
            np.zeros((0,), dtype=np.float64),
        )

    gt_order = np.argsort(gt, kind="mergesort")
    gt_sorted = gt[gt_order]

    right = np.searchsorted(gt_sorted, est, side="left")
    right_clipped = np.clip(right, 0, gt_sorted.size - 1)
    left_clipped = np.clip(right - 1, 0, gt_sorted.size - 1)

    dt_right = np.abs(est - gt_sorted[right_clipped])
    dt_left = np.abs(est - gt_sorted[left_clipped])

    choose_left = dt_left <= dt_right
    best_sorted_idx = np.where(choose_left, left_clipped, right_clipped)
    best_dt = np.where(choose_left, dt_left, dt_right)

    keep = best_dt <= float(max_dt)
    est_idx = np.nonzero(keep)[0].astype(np.int64)
    gt_idx = gt_order[best_sorted_idx[keep]].astype(np.int64)
    dt_kept = best_dt[keep].astype(np.float64)
    return est_idx, gt_idx, dt_kept


def umeyama_se3(
    src_pts: np.ndarray,
    dst_pts: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Rigid SE(3) Umeyama alignment (scale fixed to 1.0, ``det(R) = +1``).

    Finds ``(R, t)`` minimizing ``sum_i || (R @ src_i + t) - dst_i ||^2``.
    """
    src = np.asarray(src_pts, dtype=np.float64).reshape(-1, 3)
    dst = np.asarray(dst_pts, dtype=np.float64).reshape(-1, 3)
    if src.shape != dst.shape or src.shape[0] == 0:
        raise ValueError(f"umeyama_se3 shape mismatch or empty: {src.shape} vs {dst.shape}")

    mu_src = np.mean(src, axis=0)
    mu_dst = np.mean(dst, axis=0)
    src_c = src - mu_src
    dst_c = dst - mu_dst

    cov = (dst_c.T @ src_c) / float(src.shape[0])
    U, _sigma, Vt = np.linalg.svd(cov)
    S = np.eye(3, dtype=np.float64)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0.0:
        S[2, 2] = -1.0
    R = U @ S @ Vt
    t = mu_dst - R @ mu_src
    return R, t


def _quats_xyzw_to_rotmats(quats: np.ndarray) -> np.ndarray:
    q = np.asarray(quats, dtype=np.float64).reshape(-1, 4)
    x, y, z, w = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z

    R = np.empty((q.shape[0], 3, 3), dtype=np.float64)
    R[:, 0, 0] = 1.0 - 2.0 * (yy + zz)
    R[:, 0, 1] = 2.0 * (xy - wz)
    R[:, 0, 2] = 2.0 * (xz + wy)
    R[:, 1, 0] = 2.0 * (xy + wz)
    R[:, 1, 1] = 1.0 - 2.0 * (xx + zz)
    R[:, 1, 2] = 2.0 * (yz - wx)
    R[:, 2, 0] = 2.0 * (xz - wy)
    R[:, 2, 1] = 2.0 * (yz + wx)
    R[:, 2, 2] = 1.0 - 2.0 * (xx + yy)
    return R


def _rotmats_angle_deg(R_err: np.ndarray) -> np.ndarray:
    traces = R_err[:, 0, 0] + R_err[:, 1, 1] + R_err[:, 2, 2]
    cos_vals = np.clip(0.5 * (traces - 1.0), -1.0, 1.0)
    return np.degrees(np.arccos(cos_vals))


def _error_stats(errors: np.ndarray) -> Dict[str, Optional[float]]:
    if errors.size == 0:
        return {"rmse": None, "mean": None, "median": None, "std": None, "min": None, "max": None}
    arr = np.asarray(errors, dtype=np.float64)
    return {
        "rmse": float(np.sqrt(np.mean(arr * arr))),
        "mean": float(np.mean(arr)),
        "median": float(np.median(arr)),
        "std": float(np.std(arr)),
        "min": float(np.min(arr)),
        "max": float(np.max(arr)),
    }


def _compute_rpe(
    ts: np.ndarray,
    pos_est: np.ndarray,
    R_est: np.ndarray,
    pos_gt: np.ndarray,
    R_gt: np.ndarray,
    rpe_delta_sec: float,
    max_dt: float,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    n = ts.size
    if n < 2 or rpe_delta_sec <= 0.0:
        empty = _error_stats(np.zeros((0,), dtype=np.float64))
        empty["pairs"] = 0
        return dict(empty), dict(empty)

    tol = max(0.5 * float(rpe_delta_sec), 5.0 * float(max_dt))
    targets = ts + float(rpe_delta_sec)
    idx_r = np.searchsorted(ts, targets, side="left")
    idx_r_c = np.clip(idx_r, 0, n - 1)
    idx_l_c = np.clip(idx_r - 1, 0, n - 1)

    err_r = np.abs(ts[idx_r_c] - targets)
    err_l = np.abs(ts[idx_l_c] - targets)
    j_idx = np.where(err_l <= err_r, idx_l_c, idx_r_c)
    i_idx = np.arange(n, dtype=np.int64)
    dt_err = np.abs((ts[j_idx] - ts[i_idx]) - float(rpe_delta_sec))

    valid = (j_idx > i_idx) & (dt_err <= tol)
    i_sel = i_idx[valid]
    j_sel = j_idx[valid]
    if i_sel.size == 0:
        empty = _error_stats(np.zeros((0,), dtype=np.float64))
        empty["pairs"] = 0
        return dict(empty), dict(empty)

    # Delta_T = T_i^{-1} @ T_j
    R_est_iT = np.transpose(R_est[i_sel], (0, 2, 1))
    dR_est = R_est_iT @ R_est[j_sel]
    dt_est = np.einsum("nij,nj->ni", R_est_iT, pos_est[j_sel] - pos_est[i_sel])

    R_gt_iT = np.transpose(R_gt[i_sel], (0, 2, 1))
    dR_gt = R_gt_iT @ R_gt[j_sel]
    dt_gt = np.einsum("nij,nj->ni", R_gt_iT, pos_gt[j_sel] - pos_gt[i_sel])

    # E = Delta_T_gt^{-1} @ Delta_T_est
    dR_gt_T = np.transpose(dR_gt, (0, 2, 1))
    E_R = dR_gt_T @ dR_est
    E_t = np.einsum("nij,nj->ni", dR_gt_T, dt_est - dt_gt)

    rpe_t = _error_stats(np.linalg.norm(E_t, axis=1))
    rpe_r = _error_stats(_rotmats_angle_deg(E_R))
    rpe_t["pairs"] = int(i_sel.size)
    rpe_r["pairs"] = int(i_sel.size)
    return rpe_t, rpe_r


def evaluate_trajectory(
    est_tum_path: str,
    gt_tum_path: str,
    max_dt: float = 0.02,
    rpe_delta_sec: float = 1.0,
) -> Dict[str, Any]:
    """Evaluate estimated TUM trajectory against ground truth (ATE + RPE)."""
    ts_est, pos_est, q_est = load_tum(est_tum_path)
    ts_gt, pos_gt, q_gt = load_tum(gt_tum_path)
    est_total = int(ts_est.size)
    gt_total = int(ts_gt.size)

    est_idx, gt_idx, abs_dt = associate_timestamps(ts_est, ts_gt, max_dt=max_dt)
    matches = int(est_idx.size)
    coverage_frac = float(matches) / float(est_total) if est_total > 0 else 0.0
    p95_dt = float(np.percentile(abs_dt, 95)) if matches > 0 else None

    if matches < 3:
        empty = _error_stats(np.zeros((0,), dtype=np.float64))
        empty_rpe = dict(empty)
        empty_rpe["pairs"] = 0
        return {
            "valid": False,
            "ate_trans_m": dict(empty),
            "ate_rot_deg": dict(empty),
            "rpe_trans_m": dict(empty_rpe),
            "rpe_rot_deg": dict(empty_rpe),
            "matches": matches,
            "est_total": est_total,
            "gt_total": gt_total,
            "coverage_frac": coverage_frac,
            "time_residual_p95_sec": p95_dt,
            "max_dt": float(max_dt),
            "rpe_delta_sec": float(rpe_delta_sec),
        }

    ts_m = ts_est[est_idx]
    p_est_m = pos_est[est_idx]
    p_gt_m = pos_gt[gt_idx]
    R_est_m = _quats_xyzw_to_rotmats(q_est[est_idx])
    R_gt_m = _quats_xyzw_to_rotmats(q_gt[gt_idx])

    R_align, t_align = umeyama_se3(p_est_m, p_gt_m)
    p_aligned = (p_est_m @ R_align.T) + t_align
    R_aligned = np.einsum("ij,njk->nik", R_align, R_est_m)

    ate_t_errs = np.linalg.norm(p_aligned - p_gt_m, axis=1)
    R_ate_err = np.einsum("nji,njk->nik", R_gt_m, R_aligned)
    ate_r_errs = _rotmats_angle_deg(R_ate_err)

    rpe_t, rpe_r = _compute_rpe(
        ts_m, p_est_m, R_est_m, p_gt_m, R_gt_m, rpe_delta_sec, max_dt
    )

    return {
        "valid": True,
        "ate_trans_m": _error_stats(ate_t_errs),
        "ate_rot_deg": _error_stats(ate_r_errs),
        "rpe_trans_m": rpe_t,
        "rpe_rot_deg": rpe_r,
        "matches": matches,
        "est_total": est_total,
        "gt_total": gt_total,
        "coverage_frac": coverage_frac,
        "time_residual_p95_sec": p95_dt,
        "max_dt": float(max_dt),
        "rpe_delta_sec": float(rpe_delta_sec),
        "align_R": R_align.tolist(),
        "align_t": t_align.tolist(),
    }
