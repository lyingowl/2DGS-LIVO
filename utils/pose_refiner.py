"""Differentiable SE(3) camera pose refinement for 2D Gaussian Splatting.

Optimizes a small camera-frame SE(3) perturbation ``xi = [wx, wy, wz, vx, vy, vz]``
by transporting detached Gaussian positions and orientations into the perturbed
frame via ``Delta_T_world = T_cw^{-1} @ exp(xi^) @ T_cw`` while keeping
``viewmatrix = T_cw`` fixed. This lets ``diff_surfel_rasterization`` (or any
differentiable CPU/GPU renderer) backpropagate exact pose gradients into ``xi``
without touching ``GaussianModel`` parameters or optimizer states.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Tuple

import numpy as np
import torch
import torch.nn.functional as F


def _skew_symmetric(w: torch.Tensor) -> torch.Tensor:
    """Return 3x3 skew-symmetric matrix [w]_x for a 3-vector ``w``."""
    zero = torch.zeros_like(w[0])
    wx, wy, wz = w[0], w[1], w[2]
    row0 = torch.stack((zero, -wz, wy))
    row1 = torch.stack((wz, zero, -wx))
    row2 = torch.stack((-wy, wx, zero))
    return torch.stack((row0, row1, row2), dim=0)


def se3_exp(xi: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
    """Differentiable SE(3) exponential map ``exp(xi^) -> (dR, dt)``.

    Args:
        xi: Tensor of shape ``(6,)`` ordered ``[wx, wy, wz, tx, ty, tz]`` in the
            camera frame.

    Returns:
        ``(dR, dt)`` where ``dR`` has shape ``(3, 3)`` (exact SO(3)) and ``dt``
        has shape ``(3,)``. Uses a 4th-order Taylor branch for ``theta < 1e-5``
        with safe masked norms so autograd at ``xi = 0`` is exact and NaN-free.
    """
    if xi.shape != (6,):
        raise ValueError(f"se3_exp expects shape (6,), got {tuple(xi.shape)}")
    w = xi[:3]
    v = xi[3:]
    dtype = xi.dtype
    device = xi.device
    eye = torch.eye(3, dtype=dtype, device=device)

    W = _skew_symmetric(w)
    W2 = W @ W
    theta2 = (w * w).sum()
    small = theta2 < 1e-10  # theta < 1e-5

    safe_theta2 = torch.where(small, torch.ones_like(theta2), theta2)
    safe_theta = torch.sqrt(safe_theta2)
    safe_theta3 = safe_theta2 * safe_theta

    A_small = 1.0 - theta2 / 6.0 + (theta2 * theta2) / 120.0
    B_small = 0.5 - theta2 / 24.0 + (theta2 * theta2) / 720.0
    C_small = (1.0 / 6.0) - theta2 / 120.0 + (theta2 * theta2) / 5040.0

    A_large = torch.sin(safe_theta) / safe_theta
    B_large = (1.0 - torch.cos(safe_theta)) / safe_theta2
    C_large = (safe_theta - torch.sin(safe_theta)) / safe_theta3

    A = torch.where(small, A_small, A_large)
    B = torch.where(small, B_small, B_large)
    C = torch.where(small, C_small, C_large)

    dR = eye + A * W + B * W2
    V = eye + B * W + C * W2
    dt = V @ v
    return dR, dt


def rotmat_to_quat(R: torch.Tensor) -> torch.Tensor:
    """Convert a 3x3 rotation matrix (or batch ``(..., 3, 3)``) to unit ``wxyz`` quaternion.

    Uses all 4 Shepperd branches with safe clamped radicands so backward passes
    are NaN-free across the entire SO(3) manifold, including identity and pi
    rotations. Matches ``utils/general_utils.py:build_rotation`` convention.
    """
    squeeze = R.ndim == 2
    if squeeze:
        Rm = R.unsqueeze(0)
    else:
        Rm = R
    if Rm.shape[-2:] != (3, 3):
        raise ValueError(f"rotmat_to_quat expects (..., 3, 3), got {tuple(R.shape)}")

    r00, r01, r02 = Rm[..., 0, 0], Rm[..., 0, 1], Rm[..., 0, 2]
    r10, r11, r12 = Rm[..., 1, 0], Rm[..., 1, 1], Rm[..., 1, 2]
    r20, r21, r22 = Rm[..., 2, 0], Rm[..., 2, 1], Rm[..., 2, 2]

    trace = r00 + r11 + r22
    eps = 1e-12

    s0 = 2.0 * torch.sqrt((1.0 + trace).clamp_min(eps))
    q0 = torch.stack((0.25 * s0, (r21 - r12) / s0, (r02 - r20) / s0, (r10 - r01) / s0), dim=-1)

    s1 = 2.0 * torch.sqrt((1.0 + r00 - r11 - r22).clamp_min(eps))
    q1 = torch.stack(((r21 - r12) / s1, 0.25 * s1, (r01 + r10) / s1, (r02 + r20) / s1), dim=-1)

    s2 = 2.0 * torch.sqrt((1.0 + r11 - r00 - r22).clamp_min(eps))
    q2 = torch.stack(((r02 - r20) / s2, (r01 + r10) / s2, 0.25 * s2, (r12 + r21) / s2), dim=-1)

    s3 = 2.0 * torch.sqrt((1.0 + r22 - r00 - r11).clamp_min(eps))
    q3 = torch.stack(((r10 - r01) / s3, (r02 + r20) / s3, (r12 + r21) / s3, 0.25 * s3), dim=-1)

    c0 = trace > 0.0
    c1 = (~c0) & (r00 >= r11) & (r00 >= r22)
    c2 = (~c0) & (~c1) & (r11 >= r22)

    q = torch.where(c0.unsqueeze(-1), q0,
        torch.where(c1.unsqueeze(-1), q1,
        torch.where(c2.unsqueeze(-1), q2, q3)))
    q = q / q.norm(dim=-1, keepdim=True).clamp_min(eps)
    return q.squeeze(0) if squeeze else q


def quat_mul(q1: torch.Tensor, q2: torch.Tensor) -> torch.Tensor:
    """Hamilton product ``q1 * q2`` in ``wxyz`` convention (supports broadcasting)."""
    w1, x1, y1, z1 = q1[..., 0], q1[..., 1], q1[..., 2], q1[..., 3]
    w2, x2, y2, z2 = q2[..., 0], q2[..., 1], q2[..., 2], q2[..., 3]
    return torch.stack((
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ), dim=-1)


def transform_gaussians_for_camera_delta(
    xyz: torch.Tensor,
    rot: torch.Tensor,
    w2c: torch.Tensor,
    dR: torch.Tensor,
    dt: torch.Tensor,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Transport world-frame Gaussians by ``Delta_T_world = T_cw^{-1} @ Delta_T @ T_cw``.

    Args:
        xyz: Detached world positions ``(N, 3)``.
        rot: Detached unit quaternions ``(N, 4)`` in ``wxyz`` order.
        w2c: Standard column-vector world-to-camera transform ``(4, 4)``
            (``p_c = R_cw @ p_w + t_cw``).
        dR: Camera-frame delta rotation ``(3, 3)``.
        dt: Camera-frame delta translation ``(3,)``.

    Returns:
        ``(xyz_pert, rot_pert)`` differentiable with respect to ``(dR, dt)``.
    """
    R_cw = w2c[:3, :3]
    t_cw = w2c[:3, 3]
    R_wc = R_cw.transpose(0, 1)

    R_world = R_wc @ dR @ R_cw
    t_world = R_wc @ (dR @ t_cw + dt - t_cw)

    xyz_pert = xyz @ R_world.transpose(0, 1) + t_world.unsqueeze(0)
    q_world = rotmat_to_quat(R_world).unsqueeze(0)
    rot_pert = quat_mul(q_world, rot)
    rot_pert = rot_pert / rot_pert.norm(dim=-1, keepdim=True).clamp_min(1e-12)
    return xyz_pert, rot_pert


@dataclass
class PoseRefinerConfig:
    """Hyperparameters and trust-region limits for SE(3) pose refinement."""

    steps: int = 10
    lr_rot: float = 1e-3
    lr_trans: float = 3e-3
    prior_weight: float = 0.05
    depth_weight: float = 0.1
    max_trans_m: float = 0.15
    max_rot_rad: float = 0.087
    min_valid_alpha: float = 0.5
    cred_floor: float = 0.05
    huber_delta_m: float = 0.1
    converge_loss_tol: float = 1e-6
    converge_step_tol: float = 1e-5
    min_valid_pixels: int = 16


class _PerturbedGaussianProxy:
    """Read-only proxy exposing perturbed `(xyz, rot)` and detached attributes."""

    def __init__(
        self,
        xyz: torch.Tensor,
        rot: torch.Tensor,
        opacity: torch.Tensor,
        scaling: torch.Tensor,
        features: torch.Tensor,
        active_sh_degree: int,
        max_sh_degree: int,
    ) -> None:
        self._xyz_pert = xyz
        self._rot_pert = rot
        self._opacity_det = opacity
        self._scaling_det = scaling
        self._features_det = features
        self.active_sh_degree = active_sh_degree
        self.max_sh_degree = max_sh_degree

    @property
    def get_xyz(self) -> torch.Tensor:
        return self._xyz_pert

    @property
    def get_rotation(self) -> torch.Tensor:
        return self._rot_pert

    @property
    def get_opacity(self) -> torch.Tensor:
        return self._opacity_det

    @property
    def get_scaling(self) -> torch.Tensor:
        return self._scaling_det

    @property
    def get_features(self) -> torch.Tensor:
        return self._features_det


def _to_hw_tensor(
    arr: Any,
    target_hw: Tuple[int, int],
    device: torch.device,
    dtype: torch.dtype,
) -> Optional[torch.Tensor]:
    """Convert numpy/torch `(H, W)` or `(1, H, W)` map to `(1, H, W)` on target device."""
    if arr is None:
        return None
    if isinstance(arr, torch.Tensor):
        t = arr.detach().to(device=device, dtype=dtype)
    else:
        t = torch.as_tensor(np.asarray(arr), device=device, dtype=dtype)
    if t.ndim == 2:
        t = t.unsqueeze(0)
    elif t.ndim == 3 and t.shape[0] != 1 and t.shape[-1] == 1:
        t = t.permute(2, 0, 1)
    if t.shape[-2:] != target_hw:
        t = F.interpolate(
            t.unsqueeze(0), size=target_hw, mode="nearest"
        ).squeeze(0)
    return t


def _camera_w2c_tensor(cam: Any, device: torch.device, dtype: torch.dtype) -> torch.Tensor:
    """Build column-vector `w2c (4, 4)` from `cam.R` (`R_cw^T`) and `cam.T` (`t_cw`)."""
    R_cw = np.asarray(cam.R, dtype=np.float64).T
    t_cw = np.asarray(cam.T, dtype=np.float64).reshape(3)
    w2c = np.eye(4, dtype=np.float64)
    w2c[:3, :3] = R_cw
    w2c[:3, 3] = t_cw
    return torch.as_tensor(w2c, device=device, dtype=dtype)


def _rotation_angle_rad(R: torch.Tensor) -> float:
    tr = float(torch.trace(R).item())
    cos_val = max(-1.0, min(1.0, 0.5 * (tr - 1.0)))
    return math.acos(cos_val)


def _clamp_vec_norm_(vec: torch.Tensor, max_norm: float) -> None:
    if max_norm <= 0.0:
        vec.zero_()
        return
    n = float(vec.norm().item())
    if n > max_norm and n > 0.0:
        vec.mul_(max_norm / n)


class PoseRefiner:
    """Per-camera differentiable SE(3) pose refiner for online 2DGS SLAM."""

    def __init__(self, config: Optional[PoseRefinerConfig] = None) -> None:
        self.cfg = config if config is not None else PoseRefinerConfig()

    def _compute_loss(
        self,
        render_pkg: Dict[str, Any],
        gt_image: torch.Tensor,
        cred_t: Optional[torch.Tensor],
        depth_t: Optional[torch.Tensor],
        w_param: torch.Tensor,
        t_param: torch.Tensor,
        prior_weight: float,
        depth_weight: float,
        min_valid_alpha: float,
    ) -> Tuple[Optional[torch.Tensor], Optional[torch.Tensor], int]:
        rendered = render_pkg["render"]
        alpha = render_pkg.get("rend_alpha")
        if alpha is None:
            alpha = torch.ones(
                (1, gt_image.shape[1], gt_image.shape[2]),
                device=gt_image.device,
                dtype=gt_image.dtype,
            )
        valid_mask = (alpha >= min_valid_alpha) & torch.isfinite(alpha)
        n_valid = int(valid_mask.sum().item())
        if n_valid < self.cfg.min_valid_pixels:
            return None, None, n_valid

        if cred_t is not None:
            w_pix = cred_t.clamp(min=self.cfg.cred_floor, max=1.0) * valid_mask.to(gt_image.dtype)
        else:
            w_pix = valid_mask.to(gt_image.dtype)

        rgb_l1 = (rendered - gt_image).abs().mean(dim=0, keepdim=True)
        w_sum = w_pix.sum().clamp_min(1e-6)
        photo_loss = (w_pix * rgb_l1).sum() / w_sum

        total_loss = photo_loss
        surf_depth = render_pkg.get("surf_depth")
        if depth_t is not None and surf_depth is not None and depth_weight > 0.0:
            d_valid = (
                valid_mask
                & torch.isfinite(depth_t)
                & (depth_t > 0.05)
                & (depth_t < 80.0)
                & torch.isfinite(surf_depth)
                & (surf_depth > 0.05)
            )
            if int(d_valid.sum().item()) >= 8:
                # Missing LiDAR pixels can contain infinity. Select valid pairs
                # before evaluating SmoothL1 so they never enter its backward pass.
                d_w = w_pix.expand_as(d_valid)[d_valid]
                d_err = F.smooth_l1_loss(
                    surf_depth.expand_as(d_valid)[d_valid],
                    depth_t.expand_as(d_valid)[d_valid],
                    beta=self.cfg.huber_delta_m,
                    reduction="none",
                )
                depth_loss = (d_w * d_err).sum() / d_w.sum().clamp_min(1e-6)
                total_loss = total_loss + float(depth_weight) * depth_loss

        if prior_weight > 0.0:
            prior = float(prior_weight) * ((w_param * w_param).sum() + (t_param * t_param).sum())
            total_loss = total_loss + prior
        return total_loss, photo_loss, n_valid

    def refine_camera_pose(
        self,
        cam: Any,
        gaussians: Any,
        pipe: Any,
        bg: torch.Tensor,
        render_fn: Callable[..., Dict[str, Any]],
        *,
        cred_map: Optional[Any] = None,
        lidar_depth: Optional[Any] = None,
        steps: Optional[int] = None,
        lr_rot: Optional[float] = None,
        lr_trans: Optional[float] = None,
        prior_weight: Optional[float] = None,
        depth_weight: Optional[float] = None,
        max_trans_m: Optional[float] = None,
        max_rot_rad: Optional[float] = None,
        min_valid_alpha: Optional[float] = None,
    ) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
        """Refine camera `(R, T)` in-place convention (`R = R_cw^T`, `T = t_cw`)."""
        t0 = time.perf_counter()
        n_steps = int(self.cfg.steps if steps is None else steps)
        lr_r = float(self.cfg.lr_rot if lr_rot is None else lr_rot)
        lr_t = float(self.cfg.lr_trans if lr_trans is None else lr_trans)
        w_prior = float(self.cfg.prior_weight if prior_weight is None else prior_weight)
        w_depth = float(self.cfg.depth_weight if depth_weight is None else depth_weight)
        max_t = float(self.cfg.max_trans_m if max_trans_m is None else max_trans_m)
        max_r = float(self.cfg.max_rot_rad if max_rot_rad is None else max_rot_rad)
        min_alpha = float(self.cfg.min_valid_alpha if min_valid_alpha is None else min_valid_alpha)

        R_in = np.asarray(cam.R)
        T_in = np.asarray(cam.T).reshape(3)
        out_dtype = R_in.dtype if R_in.dtype in (np.float32, np.float64) else np.float32
        R_orig = R_in.astype(out_dtype, copy=True)
        T_orig = T_in.astype(out_dtype, copy=True)

        xyz_det = gaussians.get_xyz.detach()
        if xyz_det.numel() == 0 or n_steps <= 0:
            return R_orig, T_orig, self._reject_stats(t0, "empty_or_zero_steps")

        device = xyz_det.device
        dtype = xyz_det.dtype
        rot_det = gaussians.get_rotation.detach()
        opa_det = gaussians.get_opacity.detach()
        sca_det = gaussians.get_scaling.detach()
        fea_det = gaussians.get_features.detach()
        active_sh = int(getattr(gaussians, "active_sh_degree", 0))
        max_sh = int(getattr(gaussians, "max_sh_degree", active_sh))

        gt_image = cam.original_image.detach().to(device=device, dtype=dtype)
        hw = (int(gt_image.shape[1]), int(gt_image.shape[2]))
        cred_t = _to_hw_tensor(cred_map, hw, device, dtype)
        depth_t = _to_hw_tensor(lidar_depth, hw, device, dtype)
        bg_t = bg.detach().to(device=device, dtype=dtype) if isinstance(bg, torch.Tensor) else torch.as_tensor(bg, device=device, dtype=dtype)
        w2c = _camera_w2c_tensor(cam, device, dtype)

        w_param = torch.zeros(3, device=device, dtype=dtype, requires_grad=True)
        t_param = torch.zeros(3, device=device, dtype=dtype, requires_grad=True)
        opt = torch.optim.Adam(
            [{"params": [w_param], "lr": lr_r}, {"params": [t_param], "lr": lr_t}]
        )

        loss_before = float("nan")
        photo_before = float("nan")
        best_loss = float("inf")
        best_photo = float("inf")
        best_w = torch.zeros_like(w_param)
        best_t = torch.zeros_like(t_param)
        prev_loss = float("inf")
        steps_run = 0

        for step in range(n_steps):
            opt.zero_grad(set_to_none=True)
            xi = torch.cat((w_param, t_param), dim=0)
            dR, dt = se3_exp(xi)
            xyz_p, rot_p = transform_gaussians_for_camera_delta(xyz_det, rot_det, w2c, dR, dt)
            proxy = _PerturbedGaussianProxy(xyz_p, rot_p, opa_det, sca_det, fea_det, active_sh, max_sh)
            render_pkg = render_fn(cam, proxy, pipe, bg_t)

            total_loss, photo_loss, _ = self._compute_loss(
                render_pkg, gt_image, cred_t, depth_t,
                w_param, t_param, w_prior, w_depth, min_alpha,
            )
            if total_loss is None or not torch.isfinite(total_loss):
                if step == 0:
                    reason = "insufficient_valid_alpha" if total_loss is None else "nonfinite_loss"
                    return R_orig, T_orig, self._reject_stats(t0, reason)
                break

            l_val = float(total_loss.item())
            p_val = float(photo_loss.item())
            if step == 0:
                loss_before, photo_before = l_val, p_val
            if l_val < best_loss:
                best_loss, best_photo = l_val, p_val
                best_w = w_param.detach().clone()
                best_t = t_param.detach().clone()

            total_loss.backward()
            w_prev = w_param.detach().clone()
            t_prev = t_param.detach().clone()
            decay = 0.1 + 0.9 * 0.5 * (1.0 + math.cos(math.pi * float(step) / float(max(n_steps, 1))))
            opt.param_groups[0]["lr"] = lr_r * decay
            opt.param_groups[1]["lr"] = lr_t * decay
            opt.step()
            with torch.no_grad():
                _clamp_vec_norm_(w_param, max_r)
                _clamp_vec_norm_(t_param, max_t)
                step_delta = float((w_param - w_prev).norm().item() + (t_param - t_prev).norm().item())
            steps_run = step + 1
            if step >= 1 and abs(prev_loss - l_val) < self.cfg.converge_loss_tol and step_delta < self.cfg.converge_step_tol:
                break
            prev_loss = l_val

        with torch.no_grad():
            xi_last = torch.cat((w_param, t_param), dim=0)
            dR_last, dt_last = se3_exp(xi_last)
            xyz_p, rot_p = transform_gaussians_for_camera_delta(xyz_det, rot_det, w2c, dR_last, dt_last)
            proxy = _PerturbedGaussianProxy(xyz_p, rot_p, opa_det, sca_det, fea_det, active_sh, max_sh)
            render_pkg = render_fn(cam, proxy, pipe, bg_t)
            final_loss, final_photo, _ = self._compute_loss(
                render_pkg, gt_image, cred_t, depth_t,
                w_param, t_param, w_prior, w_depth, min_alpha,
            )
            if final_loss is not None and torch.isfinite(final_loss):
                fl = float(final_loss.item())
                fp = float(final_photo.item())
                if fl < best_loss:
                    best_loss, best_photo = fl, fp
                    best_w = w_param.detach().clone()
                    best_t = t_param.detach().clone()

            return self._finalize_update(
                R_orig, T_orig, best_w, best_t,
                loss_before, best_loss, photo_before, best_photo,
                max_t, max_r, steps_run, t0,
            )

    def _finalize_update(
        self,
        R_orig: np.ndarray,
        T_orig: np.ndarray,
        best_w: torch.Tensor,
        best_t: torch.Tensor,
        loss_before: float,
        best_loss: float,
        photo_before: float,
        best_photo: float,
        max_t: float,
        max_r: float,
        steps_run: int,
        t0: float,
    ) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
        dR, dt = se3_exp(torch.cat((best_w, best_t), dim=0))
        dR_np = dR.detach().cpu().numpy().astype(np.float64)
        dt_np = dt.detach().cpu().numpy().astype(np.float64)
        delta_trans_m = float(np.linalg.norm(dt_np))
        delta_rot_rad = _rotation_angle_rad(dR)
        delta_rot_deg = math.degrees(delta_rot_rad)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        within_bounds = (delta_trans_m <= max_t + 1e-6) and (delta_rot_rad <= max_r + 1e-6)
        improved_obj = math.isfinite(best_loss) and math.isfinite(loss_before) and (best_loss < loss_before - 1e-7)
        improved_photo = math.isfinite(best_photo) and math.isfinite(photo_before) and (best_photo < photo_before - 1e-7)
        accepted = bool(within_bounds and improved_obj and improved_photo)

        if not accepted:
            reason = "no_improvement" if within_bounds else "trust_region_exceeded"
            return R_orig, T_orig, {
                "accepted": False,
                "reject_reason": reason,
                "delta_trans_m": 0.0,
                "delta_rot_deg": 0.0,
                "candidate_delta_trans_m": delta_trans_m,
                "candidate_delta_rot_deg": delta_rot_deg,
                "loss_before": loss_before,
                "loss_after": loss_before,
                "candidate_loss_after": best_loss,
                "photometric_before": photo_before,
                "photometric_after": photo_before,
                "steps_run": steps_run,
                "elapsed_ms": elapsed_ms,
            }

        R_cw_old = R_orig.astype(np.float64).T
        T_cw_old = T_orig.astype(np.float64)
        R_cw_new = dR_np @ R_cw_old
        T_cw_new = dR_np @ T_cw_old + dt_np
        R_new = R_cw_new.T.astype(R_orig.dtype)
        T_new = T_cw_new.astype(T_orig.dtype)
        return R_new, T_new, {
            "accepted": True,
            "reject_reason": None,
            "delta_trans_m": delta_trans_m,
            "delta_rot_deg": delta_rot_deg,
            "loss_before": loss_before,
            "loss_after": best_loss,
            "photometric_before": photo_before,
            "photometric_after": best_photo,
            "steps_run": steps_run,
            "elapsed_ms": elapsed_ms,
        }

    @staticmethod
    def _reject_stats(t0: float, reason: str) -> Dict[str, Any]:
        return {
            "accepted": False,
            "reject_reason": reason,
            "delta_trans_m": 0.0,
            "delta_rot_deg": 0.0,
            "loss_before": float("nan"),
            "loss_after": float("nan"),
            "photometric_before": float("nan"),
            "photometric_after": float("nan"),
            "steps_run": 0,
            "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
        }
