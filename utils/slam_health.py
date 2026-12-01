"""SLAM numerical health, bounded cloud drain, and pose/trajectory runtime helpers.

Provides:
  - Birth & post-optimizer surfel scale clamping (`clamp_birth_scales`,
    `apply_scale_clamp`) that caps giant floaters while zeroing Adam `exp_avg`
    ONLY on clamped axes (leaving `exp_avg_sq` and unclamped axes untouched).
  - Bounded latest-cloud queue drain (`drain_latest_clouds`) eliminating FIFO
    backlog starvation (`qsize=499`) in `PointCloudProvider`.
  - Thin lifecycle helpers (`init_pose_and_traj_bridge`,
    `maybe_refine_camera_and_record`, `post_optimizer_health_step`,
    `finalize_traj_bridge`) invoked by `train_slam.py` so `training()` stays
    within the Architect line-count ceiling (`<= 3072`).
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, TextIO, Tuple

import numpy as np


def clamp_birth_scales(scales: Any, max_scale_m: Optional[float]) -> Any:
    """Clamp log-scales tensor at birth (`create_from_pcd` / `extend_xyz`)."""
    if max_scale_m is None or float(max_scale_m) <= 0.0:
        return scales
    max_log = math.log(float(max_scale_m))
    return scales.clamp(max=max_log)


def apply_scale_clamp(
    gaussians: Any,
    max_scale_m: float = 0.25,
    zero_clamped_exp_avg: bool = True,
) -> int:
    """Clamp `gaussians._scaling` in log-space and zero Adam `exp_avg` on hits.

    Returns the total number of clamped scalar scale entries across all surfels.
    Never modifies `exp_avg_sq` or unclamped axes.
    """
    import torch

    if max_scale_m <= 0.0:
        return 0
    scaling = getattr(gaussians, "_scaling", None)
    if scaling is None or scaling.numel() == 0:
        return 0
    max_log = math.log(float(max_scale_m))
    with torch.no_grad():
        hit = scaling.data > max_log
        n_hits = int(hit.sum().item())
        if n_hits == 0:
            return 0
        scaling.data.clamp_(max=max_log)
        if zero_clamped_exp_avg:
            opt = getattr(gaussians, "optimizer", None)
            if opt is not None:
                state = opt.state.get(scaling)
                if isinstance(state, dict) and "exp_avg" in state:
                    exp_avg = state["exp_avg"]
                    if exp_avg.shape == hit.shape:
                        exp_avg[hit] = 0.0
    return n_hits


def drain_latest_clouds(
    pc_queue: Any,
    max_take: int = 4,
    first_item: Any = None,
) -> Tuple[List[Any], int]:
    """Drain queued point clouds non-blockingly and retain at most `max_take` newest.

    Returns `(kept_items_oldest_to_newest, dropped_count)`. When `max_take <= 0`,
    all drained items are returned without dropping (legacy FIFO semantics).
    """
    items: List[Any] = []
    if first_item is not None:
        items.append(first_item)
    while True:
        try:
            nxt = pc_queue.get_nowait()
            if nxt is None:
                break
            items.append(nxt)
        except Exception:
            break
    if max_take > 0 and len(items) > max_take:
        dropped = len(items) - max_take
        return items[-max_take:], dropped
    return items, 0


@dataclass
class SlamPoseRuntime:
    """Per-run runtime state for scale clamping, pose refinement, and TUM bridge."""

    scale_clamp_enabled: bool = False
    scale_clamp_max_m: float = 0.25
    scale_clamp_hits_total: int = 0
    scale_clamp_steps: int = 0
    pose_refine_mode: str = "off"
    pose_refine_from_iter: int = 200
    window_re_refine_interval: int = 50
    pose_chain: str = "lidar_legacy"
    T_lidar_camera: Optional[np.ndarray] = None
    T_imu_lidar: Optional[np.ndarray] = None
    refiner: Any = None
    traj_bridge: Any = None
    recorded_raw_uids: Set[int] = field(default_factory=set)
    refined_last_iter: Dict[int, int] = field(default_factory=dict)
    refine_attempts: int = 0
    refine_accepted: int = 0
    refine_rejected: int = 0
    refine_errors: int = 0
    pose_refine_trace: Optional[TextIO] = None
    sidecar_loc: Any = None


def _cam_uid(cam: Any) -> int:
    return int(getattr(cam, "frame_uid", getattr(cam, "uid", -1)))


def _cam_header_ts(cam: Any) -> Optional[float]:
    for attr in ("header_ts", "source_ts", "ts"):
        val = getattr(cam, attr, None)
        if val is not None:
            try:
                fval = float(val)
                if math.isfinite(fval):
                    return fval
            except (TypeError, ValueError):
                pass
    return None


def _trace_pose_attempt(
    runtime: SlamPoseRuntime,
    cam: Any,
    uid: int,
    iteration: int,
    accepted: bool,
    reject_reason: Optional[str],
    exception: Optional[Exception] = None,
) -> None:
    trace = runtime.pose_refine_trace
    if trace is None:
        return
    row = {
        "uid": uid,
        "source_ts": _cam_header_ts(cam),
        "iteration": iteration,
        "accepted": accepted,
        "reject_reason": reject_reason,
    }
    if exception is not None:
        row["exception_type"] = type(exception).__name__
        row["exception_message"] = str(exception)
    trace.write(json.dumps(row, separators=(",", ":")) + "\n")


def _cam_world_body_pose(
    runtime: SlamPoseRuntime,
    cam: Any,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    if runtime.T_lidar_camera is None:
        return None
    from utils.traj_bridge import w2c_to_world_body

    R_cam = np.asarray(cam.R, dtype=np.float64)
    T_cam = np.asarray(cam.T, dtype=np.float64).reshape(3)
    return w2c_to_world_body(
        R_cam,
        T_cam,
        runtime.T_lidar_camera,
        pose_chain=runtime.pose_chain,
        T_imu_lidar=runtime.T_imu_lidar,
    )


def init_pose_and_traj_bridge(
    slam_args: Any,
    T_lidar_camera: Optional[np.ndarray],
    pose_chain: str = "lidar_legacy",
    T_imu_lidar: Optional[np.ndarray] = None,
    gaussians: Any = None,
) -> SlamPoseRuntime:
    """Initialize SLAM health, optional pose refiner, and optional TrajectoryBridge."""
    scale_on = bool(getattr(slam_args, "slam_scale_clamp", False))
    scale_max = float(getattr(slam_args, "slam_scale_clamp_max_m", 0.25) or 0.25)
    mode = str(getattr(slam_args, "pose_refine_mode", "off") or "off").strip().lower()
    if mode not in ("off", "keyframe", "window"):
        raise ValueError(f"unsupported --pose_refine_mode: {mode!r}")
    bridge_on = bool(getattr(slam_args, "traj_bridge_enabled", False)) or (mode != "off")
    ros_pub = bool(getattr(slam_args, "traj_bridge_ros_pub", False))

    if gaussians is not None:
        gaussians._slam_max_birth_scale = min(0.15, scale_max) if scale_on else None

    rt = SlamPoseRuntime(
        scale_clamp_enabled=scale_on,
        scale_clamp_max_m=scale_max,
        pose_refine_mode=mode,
        pose_refine_from_iter=int(getattr(slam_args, "pose_refine_from_iter", 200)),
        pose_chain=str(pose_chain or "lidar_legacy"),
        T_lidar_camera=(None if T_lidar_camera is None else np.asarray(T_lidar_camera, dtype=np.float64)),
        T_imu_lidar=(None if T_imu_lidar is None else np.asarray(T_imu_lidar, dtype=np.float64)),
    )
    if mode != "off":
        from utils.pose_refiner import PoseRefiner, PoseRefinerConfig

        cfg = PoseRefinerConfig(
            steps=int(getattr(slam_args, "pose_refine_steps", 10)),
            lr_rot=float(getattr(slam_args, "pose_refine_lr_rot", 1e-3)),
            lr_trans=float(getattr(slam_args, "pose_refine_lr_trans", 3e-3)),
            prior_weight=float(getattr(slam_args, "pose_refine_prior_weight", 0.05)),
            depth_weight=float(getattr(slam_args, "pose_refine_depth_weight", 0.1)),
            max_trans_m=float(getattr(slam_args, "pose_refine_max_trans_m", 0.15)),
            max_rot_rad=math.radians(float(getattr(slam_args, "pose_refine_max_rot_deg", 5.0))),
        )
        rt.refiner = PoseRefiner(cfg)
    if bridge_on:
        from utils.traj_bridge import TrajectoryBridge

        rt.traj_bridge = TrajectoryBridge(enable_ros_pub=ros_pub)
    if bool(getattr(slam_args, "map_loc_sidecar", False)) and rt.T_lidar_camera is not None:
        from utils.map_sidecar_loc import MapSidecarLocalizer, SidecarLocConfig

        rt.sidecar_loc = MapSidecarLocalizer(
            SidecarLocConfig(seed=int(getattr(slam_args, "seed", 1))),
            T_lidar_camera=rt.T_lidar_camera,
            pose_chain=rt.pose_chain,
            T_imu_lidar=rt.T_imu_lidar,
        )
    trace_path = os.environ.get("SLAM_POSE_R3_TRACE")
    if mode != "off" and trace_path:
        rt.pose_refine_trace = open(trace_path, "w", buffering=1, encoding="utf-8")
    return rt


def record_raw_cameras(runtime: Optional[SlamPoseRuntime], cameras: Iterable[Any]) -> int:
    """Record pre-refinement odometry poses for any newly seen cameras."""
    if runtime is None or runtime.traj_bridge is None:
        return 0
    added = 0
    for cam in cameras:
        uid = _cam_uid(cam)
        if uid in runtime.recorded_raw_uids:
            continue
        ts = _cam_header_ts(cam)
        pose = _cam_world_body_pose(runtime, cam)
        if ts is None or pose is None:
            continue
        pos_xyz, quat_xyzw = pose
        runtime.traj_bridge.record_raw(ts, pos_xyz, quat_xyzw, uid=uid)
        runtime.recorded_raw_uids.add(uid)
        added += 1
    return added


def _should_refine_cam(runtime: SlamPoseRuntime, uid: int, iteration: int) -> bool:
    if runtime.pose_refine_mode == "off" or runtime.refiner is None:
        return False
    if iteration < runtime.pose_refine_from_iter:
        return False
    last_it = runtime.refined_last_iter.get(uid)
    if runtime.pose_refine_mode == "keyframe":
        return last_it is None
    if last_it is None:
        return True
    return (iteration - last_it) >= runtime.window_re_refine_interval


def maybe_refine_camera_and_record(
    runtime: Optional[SlamPoseRuntime],
    cam: Any,
    gaussians: Any,
    pipe: Any,
    background: Any,
    render_fn: Any,
    iteration: int,
    *,
    cred_adapter: Any = None,
    all_cameras: Optional[Sequence[Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Record raw pose, optionally run SE(3) pose refinement, and record refined pose."""
    if runtime is None:
        return None
    if runtime.traj_bridge is not None:
        record_raw_cameras(runtime, all_cameras if all_cameras is not None else (cam,))

    uid = _cam_uid(cam)
    iteration = int(iteration)
    if not _should_refine_cam(runtime, uid, iteration):
        if runtime.traj_bridge is not None and uid not in runtime.refined_last_iter:
            ts = _cam_header_ts(cam)
            pose = _cam_world_body_pose(runtime, cam)
            if ts is not None and pose is not None:
                runtime.traj_bridge.record_refined(ts, pose[0], pose[1], uid=uid, stats=None)
        return None

    cred_map = None
    if cred_adapter is not None and getattr(cred_adapter, "enabled", False):
        q_hat = cred_adapter.get_q_hat(uid)
        if q_hat is not None:
            cred_map = cred_adapter.compute_soft_l1_weight_map(q_hat)
    lidar_depth = getattr(cam, "lidar_depth", None)

    runtime.refine_attempts += 1
    try:
        R_new, T_new, stats = runtime.refiner.refine_camera_pose(
            cam,
            gaussians,
            pipe,
            background,
            render_fn,
            cred_map=cred_map,
            lidar_depth=lidar_depth,
        )
    except Exception as exc:
        runtime.refine_errors += 1
        runtime.refined_last_iter[uid] = iteration
        _trace_pose_attempt(runtime, cam, uid, iteration, False, "refiner_error", exc)
        return None

    accepted = bool(isinstance(stats, dict) and stats.get("accepted"))
    if accepted:
        try:
            cam.update_pose(R_new, T_new)
        except Exception as exc:
            _trace_pose_attempt(runtime, cam, uid, iteration, False, "pose_update_error", exc)
            raise
        runtime.refine_accepted += 1
    else:
        runtime.refine_rejected += 1
    runtime.refined_last_iter[uid] = iteration
    reason = stats.get("reject_reason") if isinstance(stats, dict) else None
    _trace_pose_attempt(runtime, cam, uid, iteration, accepted,
                        None if accepted else (reason or "unknown_rejection"))

    if runtime.traj_bridge is not None:
        ts = _cam_header_ts(cam)
        pose = _cam_world_body_pose(runtime, cam)
        if ts is not None and pose is not None:
            runtime.traj_bridge.record_refined(ts, pose[0], pose[1], uid=uid, stats=stats)
    return stats


def post_optimizer_health_step(runtime: Optional[SlamPoseRuntime], gaussians: Any) -> int:
    """Apply post-optimizer scale clamp when enabled on `runtime`."""
    if runtime is None or not runtime.scale_clamp_enabled:
        return 0
    hits = apply_scale_clamp(
        gaussians,
        max_scale_m=runtime.scale_clamp_max_m,
        zero_clamped_exp_avg=True,
    )
    runtime.scale_clamp_steps += 1
    runtime.scale_clamp_hits_total += hits
    return hits


def finalize_traj_bridge(
    runtime: Optional[SlamPoseRuntime],
    model_path: str,
    *,
    all_cameras: Optional[Sequence[Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Export raw/refined TUM trajectories and write `slam_health_summary.json`."""
    if runtime is None:
        return None
    if runtime.pose_refine_trace is not None:
        runtime.pose_refine_trace.close()
        runtime.pose_refine_trace = None
    if all_cameras is not None and runtime.traj_bridge is not None:
        record_raw_cameras(runtime, all_cameras)
        for cam in all_cameras:
            uid = _cam_uid(cam)
            if uid not in runtime.refined_last_iter:
                ts = _cam_header_ts(cam)
                pose = _cam_world_body_pose(runtime, cam)
                if ts is not None and pose is not None:
                    runtime.traj_bridge.record_refined(ts, pose[0], pose[1], uid=uid, stats=None)

    export_info = None
    if runtime.traj_bridge is not None:
        export_info = runtime.traj_bridge.export(model_path)
    sidecar_info = None
    if runtime.sidecar_loc is not None:
        sidecar_info = runtime.sidecar_loc.export_outputs(model_path)

    active = (
        runtime.scale_clamp_enabled
        or runtime.pose_refine_mode != "off"
        or runtime.traj_bridge is not None
        or sidecar_info is not None
    )
    if not active:
        return export_info

    summary = {
        "schema": "slam-health-summary-v1",
        "scale_clamp_enabled": runtime.scale_clamp_enabled,
        "scale_clamp_max_m": runtime.scale_clamp_max_m,
        "scale_clamp_steps": runtime.scale_clamp_steps,
        "scale_clamp_hits_total": runtime.scale_clamp_hits_total,
        "pose_refine_mode": runtime.pose_refine_mode,
        "pose_refine_from_iter": runtime.pose_refine_from_iter,
        "refine_attempts": runtime.refine_attempts,
        "refine_accepted": runtime.refine_accepted,
        "refine_rejected": runtime.refine_rejected,
        "refine_errors": runtime.refine_errors,
        "recorded_raw_cameras": len(runtime.recorded_raw_uids),
        "traj_export": export_info,
        "sidecar_loc": sidecar_info,
    }
    os.makedirs(model_path, exist_ok=True)
    out_path = os.path.join(model_path, "slam_health_summary.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return summary


def weighted_ssim_loss(
    pred_chw: Any,
    gt_chw: Any,
    weight_1hw: Any,
    window_size: int = 11,
) -> Any:
    """Compute spatially weighted ``1.0 - SSIM`` loss matching ``utils.loss_utils.ssim``.

    Reuses ``create_window`` from ``utils.loss_utils`` so uniform weights
    reproduce ``1.0 - ssim(pred, gt)`` identically while down-weighting or
    masking dynamic regions in structural supervision.
    """
    import torch
    import torch.nn.functional as F
    from utils.loss_utils import create_window

    win_sz = int(window_size)
    if win_sz < 1 or win_sz % 2 == 0:
        raise ValueError(f"weighted_ssim_loss expects odd window_size >= 1, got {window_size!r}")

    img1 = pred_chw.unsqueeze(0) if pred_chw.ndim == 3 else pred_chw
    img2 = gt_chw.unsqueeze(0) if gt_chw.ndim == 3 else gt_chw
    w = torch.as_tensor(weight_1hw, device=img1.device, dtype=img1.dtype)
    while w.ndim < 4:
        w = w.unsqueeze(0)
    w = w.clamp_min(0.0).expand(img1.shape[0], 1, img1.shape[2], img1.shape[3])

    # Detach zero-weight pixels before convolution so mask boundaries also receive zero gradient.
    img1_eff = torch.where(w <= 0.0, img1.detach(), img1)

    channel = int(img1_eff.size(-3))
    window = create_window(win_sz, channel).to(device=img1_eff.device, dtype=img1_eff.dtype)
    pad = win_sz // 2

    mu1 = F.conv2d(img1_eff, window, padding=pad, groups=channel)
    mu2 = F.conv2d(img2, window, padding=pad, groups=channel)
    mu1_sq = mu1.pow(2)
    mu2_sq = mu2.pow(2)
    mu1_mu2 = mu1 * mu2

    sigma1_sq = F.conv2d(img1_eff * img1_eff, window, padding=pad, groups=channel) - mu1_sq
    sigma2_sq = F.conv2d(img2 * img2, window, padding=pad, groups=channel) - mu2_sq
    sigma12 = F.conv2d(img1_eff * img2, window, padding=pad, groups=channel) - mu1_mu2

    c1 = 0.01 ** 2
    c2 = 0.03 ** 2
    ssim_map = ((2.0 * mu1_mu2 + c1) * (2.0 * sigma12 + c2)) / (
        (mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2)
    )
    ssim_hw = ssim_map.mean(dim=1, keepdim=True)
    w_ssim = (ssim_hw * w).sum() / w.sum().clamp_min(1e-6)
    return (1.0 - w_ssim).clamp(0.0, 2.0)
