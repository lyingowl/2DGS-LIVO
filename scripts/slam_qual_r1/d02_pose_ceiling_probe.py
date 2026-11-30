#!/usr/bin/env python3
"""SLAM-QUAL-R1 Step 0b: Separate D02's 19.73 dB ceiling root cause.

Runs on the frozen D02 online checkpoint (`d02_fix_b0/terminal_003605.pth`) and
the exact 84 admitted training keyframes (`frame_lifecycle.csv`):
  1. Per-frame baseline train PSNR distribution (static vs pedestrian frames).
  2. Test A (`shared_extrinsic`, 1,500 steps): joint Gaussians + 1 global 6-DoF
     extrinsic correction `xi_ext` applied across all 84 views (and `fixed40`).
  3. Test B (`per_camera_ba`, 2,000 steps): joint Gaussians + 84 per-camera 6-DoF
     BA corrections `xi_cam[i]`, plus ATE/RPE evaluation vs `D02_GT.tum`.

Zero edits to core SLAM files.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import torch
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
ROS_PY = "/opt/ros/noetic/lib/python3/dist-packages"
if ROS_PY not in sys.path:
    sys.path.append(ROS_PY)

from gaussian_renderer import render  # noqa: E402
from ros_bridge import load_imu_lidar_extrinsic  # noqa: E402
from scene.cameras import Camera  # noqa: E402
from scripts.slam_qual_r1.offline_upper_bound_diag import (  # noqa: E402
    D02_CALIB,
    D02_FL,
    D02_RUN,
    _cameras_extent,
    _load_ckpt_path,
    _make_opt_args,
    _restore_gaussians,
    evaluate_train_cams,
    evaluate_views,
    load_d02_train_and_test,
)
from utils.gpu_laptop_emu import apply_vram_ceiling  # noqa: E402
from utils.loss_utils import l1_loss, ssim  # noqa: E402
from utils.pose_refiner import (  # noqa: E402
    _PerturbedGaussianProxy,
    se3_exp,
    transform_gaussians_for_camera_delta,
)
from utils.traj_bridge import w2c_to_world_body  # noqa: E402
from utils.traj_eval import evaluate_trajectory  # noqa: E402

D02_GT_TUM = ROOT / "output" / "stage_sota" / "dyn_v1" / "ate" / "D02_GT.tum"
OUT_DIR = ROOT / "output" / "graduation" / "slam_qual_r1" / "step0b_d02_probe"


def _cam_w2c_torch(cam: Camera) -> torch.Tensor:
    w2c = torch.eye(4, dtype=torch.float32, device="cuda")
    w2c[:3, :3] = torch.as_tensor(cam.R, dtype=torch.float32, device="cuda").transpose(0, 1)
    w2c[:3, 3] = torch.as_tensor(cam.T, dtype=torch.float32, device="cuda")
    return w2c


def _apply_se3_to_cam_rt(cam: Camera, xi: torch.Tensor) -> Tuple[np.ndarray, np.ndarray]:
    with torch.no_grad():
        dR, dt = se3_exp(xi.detach())
        dR_np = dR.cpu().numpy()
        dt_np = dt.cpu().numpy()
    R_cw = np.asarray(cam.R, dtype=np.float64).T
    t_cw = np.asarray(cam.T, dtype=np.float64)
    R_cw_eff = dR_np @ R_cw
    t_cw_eff = dR_np @ t_cw + dt_np
    return R_cw_eff.T, t_cw_eff


def _clone_cams_with_se3(cams: List[Camera], xi_list: List[torch.Tensor]) -> List[Camera]:
    out: List[Camera] = []
    for cam, xi in zip(cams, xi_list):
        c2 = copy.copy(cam)
        R_new, T_new = _apply_se3_to_cam_rt(cam, xi)
        c2.update_pose(R_new, T_new)
        out.append(c2)
    return out


def _per_frame_train_psnrs(
    cams: List[Camera],
    gaussians: Any,
    pipe: argparse.Namespace,
    bg: torch.Tensor,
) -> Tuple[List[Dict[str, Any]], Dict[int, np.ndarray]]:
    rows: List[Dict[str, Any]] = []
    renders_u8: Dict[int, np.ndarray] = {}
    with torch.no_grad():
        for idx, cam in enumerate(cams):
            gt = cam.original_image.cuda().clamp(0.0, 1.0)
            pred = render(cam, gaussians, pipe, bg)["render"].detach().float().clamp(0.0, 1.0)
            mse = float(torch.mean((pred - gt) ** 2).item())
            psnr = -10.0 * math.log10(max(mse, 1e-12))
            ssim_v = float(ssim(pred, gt).item())
            rows.append({"idx": idx, "uid": int(cam.uid), "psnr": psnr, "ssim": ssim_v})
            renders_u8[idx] = (pred.cpu().permute(1, 2, 0).numpy() * 255.0).round().astype(np.uint8)
    return rows, renders_u8


def _summarize_psnr_rows(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    ps = np.asarray([r["psnr"] for r in rows], dtype=np.float64)
    ss = np.asarray([r["ssim"] for r in rows], dtype=np.float64)
    sorted_rows = sorted(rows, key=lambda r: r["psnr"])
    return {
        "count": int(ps.size),
        "psnr_mean": float(np.mean(ps)),
        "psnr_median": float(np.median(ps)),
        "psnr_min": float(np.min(ps)),
        "psnr_p10": float(np.percentile(ps, 10)),
        "psnr_p25": float(np.percentile(ps, 25)),
        "psnr_p75": float(np.percentile(ps, 75)),
        "psnr_p90": float(np.percentile(ps, 90)),
        "psnr_max": float(np.max(ps)),
        "ssim_mean": float(np.mean(ss)),
        "worst_5": sorted_rows[:5],
        "best_5": sorted_rows[-5:],
    }


def _se3_magnitude(xi: torch.Tensor) -> Tuple[float, float]:
    with torch.no_grad():
        dR, dt = se3_exp(xi.detach())
        tr = float(torch.clamp((torch.trace(dR) - 1.0) * 0.5, -1.0, 1.0).item())
        ang_deg = math.degrees(math.acos(tr))
        t_mm = float(torch.norm(dt).item() * 1000.0)
    return t_mm, ang_deg


def _clamp_xi_trust_region(xi: torch.Tensor, max_trans_m: float = 0.25, max_rot_deg: float = 10.0) -> None:
    with torch.no_grad():
        max_rot_rad = math.radians(max_rot_deg)
        rn = float(torch.norm(xi[:3]).item())
        if rn > max_rot_rad and rn > 1e-12:
            xi[:3].mul_(max_rot_rad / rn)
        tn = float(torch.norm(xi[3:]).item())
        if tn > max_trans_m and tn > 1e-12:
            xi[3:].mul_(max_trans_m / tn)


def _run_joint_probe(
    mode: str,
    ckpt_path: Path,
    train_cams: List[Camera],
    test_views: List[Dict[str, Any]],
    boxes_by_ord: Dict[int, List[List[float]]],
    steps: int,
    pose_lr: float,
) -> Tuple[Dict[str, Any], List[Camera], Dict[int, np.ndarray]]:
    gaussians, _ = _restore_gaussians(ckpt_path, steps)
    pipe = argparse.Namespace(convert_SHs_python=False, compute_cov3D_python=False, depth_ratio=0.0, debug=False)
    bg = torch.tensor([0.0, 0.0, 0.0], dtype=torch.float32, device="cuda")

    opt_off = _make_opt_args(steps, screen_prune_fix=True)
    extent = _cameras_extent(train_cams)
    gaussians.training_setup(opt_off)
    gaussians.active_sh_degree = 3
    gaussians.screen_prune_pre_densify_radii = True

    w2cs = [_cam_w2c_torch(c) for c in train_cams]
    if mode == "shared_extrinsic":
        xi_table = torch.nn.Parameter(torch.zeros((1, 6), dtype=torch.float32, device="cuda"))
    elif mode == "per_camera_ba":
        xi_table = torch.nn.Parameter(torch.zeros((len(train_cams), 6), dtype=torch.float32, device="cuda"))
    else:
        raise ValueError(mode)
    pose_opt = torch.optim.Adam([xi_table], lr=float(pose_lr))

    rng = np.random.default_rng(1)
    order = rng.permutation(len(train_cams))
    cursor = 0
    t0 = time.perf_counter()

    for it in range(1, steps + 1):
        gaussians.update_learning_rate(it)
        if cursor >= len(order):
            order = rng.permutation(len(train_cams))
            cursor = 0
        c_idx = int(order[cursor])
        cursor += 1
        cam = train_cams[c_idx]
        xi = xi_table[0] if mode == "shared_extrinsic" else xi_table[c_idx]

        dR, dt = se3_exp(xi)
        xyz_p, rot_p = transform_gaussians_for_camera_delta(
            gaussians.get_xyz, gaussians.get_rotation, w2cs[c_idx], dR, dt
        )
        proxy = _PerturbedGaussianProxy(
            xyz=xyz_p,
            rot=rot_p,
            opacity=gaussians.get_opacity,
            scaling=gaussians.get_scaling,
            features=gaussians.get_features,
            active_sh_degree=gaussians.active_sh_degree,
            max_sh_degree=gaussians.max_sh_degree,
        )
        pkg = render(cam, proxy, pipe, bg)
        image = pkg["render"]
        gt = cam.original_image.cuda()
        rgb_loss = (1.0 - opt_off.lambda_dssim) * l1_loss(image, gt) + opt_off.lambda_dssim * (1.0 - ssim(image, gt))
        normal_err = (1.0 - (pkg["rend_normal"] * pkg["surf_normal"]).sum(dim=0))[None]
        loss = rgb_loss + opt_off.lambda_dist * pkg["rend_dist"].mean() + opt_off.lambda_normal * normal_err.mean()
        loss.backward()

        with torch.no_grad():
            vis = pkg["visibility_filter"]
            radii = pkg["radii"]
            if it < opt_off.densify_until_iter:
                gaussians.max_radii2D[vis] = torch.max(gaussians.max_radii2D[vis], radii[vis])
                gaussians.add_densification_stats(pkg["viewspace_points"], vis)
                if it % opt_off.densification_interval == 0:
                    cur_n = int(gaussians.get_xyz.shape[0])
                    if cur_n < 360000:
                        gaussians.densify_and_prune(opt_off.densify_grad_threshold, opt_off.opacity_cull, extent, 20)
            gaussians.optimizer.step()
            gaussians.optimizer.zero_grad(set_to_none=True)
            pose_opt.step()
            pose_opt.zero_grad(set_to_none=True)
            if mode == "shared_extrinsic":
                _clamp_xi_trust_region(xi_table[0], max_trans_m=0.25, max_rot_deg=10.0)
            else:
                for row_i in range(xi_table.shape[0]):
                    _clamp_xi_trust_region(xi_table[row_i], max_trans_m=0.25, max_rot_deg=10.0)

    torch.cuda.synchronize()
    elapsed = time.perf_counter() - t0

    xi_list = [xi_table[0] if mode == "shared_extrinsic" else xi_table[i] for i in range(len(train_cams))]
    eff_train_cams = _clone_cams_with_se3(train_cams, xi_list)
    train_rows, train_renders_u8 = _per_frame_train_psnrs(eff_train_cams, gaussians, pipe, bg)
    mags = [_se3_magnitude(x) for x in xi_list]
    t_mms = [m[0] for m in mags]
    r_degs = [m[1] for m in mags]

    res: Dict[str, Any] = {
        "mode": mode,
        "steps": int(steps),
        "elapsed_sec": elapsed,
        "N_after": int(gaussians.get_xyz.shape[0]),
        "train_after_dist": _summarize_psnr_rows(train_rows),
        "delta_pose": {
            "t_mm_mean": float(np.mean(t_mms)),
            "t_mm_max": float(np.max(t_mms)),
            "r_deg_mean": float(np.mean(r_degs)),
            "r_deg_max": float(np.max(r_degs)),
        },
    }
    if mode == "shared_extrinsic":
        res["shared_xi"] = [float(v) for v in xi_table[0].detach().cpu().tolist()]
        eff_test_views = []
        for tv in test_views:
            c2 = copy.copy(tv["cam"])
            Rn, Tn = _apply_se3_to_cam_rt(tv["cam"], xi_table[0])
            c2.update_pose(Rn, Tn)
            eff_test_views.append({**tv, "cam": c2})
        test_after, _ = evaluate_views(eff_test_views, gaussians, pipe, bg, boxes_by_ord=boxes_by_ord)
        res["test_after_with_shared_ext"] = test_after
    return res, eff_train_cams, train_renders_u8


def _eval_ba_trajectory_vs_gt(eff_cams: List[Camera], orig_cams: List[Camera], out_dir: Path) -> Dict[str, Any]:
    calib = yaml.safe_load(D02_CALIB.read_text(encoding="utf-8"))
    T_lc = np.asarray(calib["T_lidar_camera"], dtype=np.float64)
    T_il, _ = load_imu_lidar_extrinsic(fastlivo_config=str(D02_FL), calib_yaml=str(D02_CALIB))

    ts_by_uid: Dict[int, float] = {}
    with (D02_RUN / "model" / "frame_lifecycle.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("split") == "train":
                ts_by_uid[int(r["frame_uid"])] = float(r["odom_header_ts"])

    def _dump_tum(cams: List[Camera], path: Path) -> None:
        lines: List[str] = []
        seen_ts = set()
        for c in sorted(cams, key=lambda x: ts_by_uid[int(x.uid)]):
            ts = ts_by_uid[int(c.uid)]
            if ts in seen_ts:
                continue
            seen_ts.add(ts)
            pos, q_xyzw = w2c_to_world_body(
                np.asarray(c.R, dtype=np.float64),
                np.asarray(c.T, dtype=np.float64),
                T_lc,
                pose_chain="imu_fastlivo",
                T_imu_lidar=T_il,
            )
            lines.append(
                f"{ts:.9f} {pos[0]:.6f} {pos[1]:.6f} {pos[2]:.6f} "
                f"{q_xyzw[0]:.6f} {q_xyzw[1]:.6f} {q_xyzw[2]:.6f} {q_xyzw[3]:.6f}"
            )
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    raw_tum = out_dir / "train_raw_odom.tum"
    ba_tum = out_dir / "train_ba_refined.tum"
    _dump_tum(orig_cams, raw_tum)
    _dump_tum(eff_cams, ba_tum)
    return {
        "raw_vs_gt": evaluate_trajectory(str(raw_tum), str(D02_GT_TUM)),
        "ba_vs_gt": evaluate_trajectory(str(ba_tum), str(D02_GT_TUM)),
    }


def main() -> int:
    apply_vram_ceiling(6144.0, device=0)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    train_cams, test_views, boxes_by_ord = load_d02_train_and_test()
    ckpt_path = _load_ckpt_path(D02_RUN)
    gaussians, _ = _restore_gaussians(ckpt_path, 1500)
    pipe = argparse.Namespace(convert_SHs_python=False, compute_cov3D_python=False, depth_ratio=0.0, debug=False)
    bg = torch.tensor([0.0, 0.0, 0.0], dtype=torch.float32, device="cuda")

    base_rows, base_renders_u8 = _per_frame_train_psnrs(train_cams, gaussians, pipe, bg)
    base_dist = _summarize_psnr_rows(base_rows)
    del gaussians
    torch.cuda.empty_cache()

    test_a, _, _ = _run_joint_probe(
        "shared_extrinsic", ckpt_path, train_cams, test_views, boxes_by_ord, steps=1500, pose_lr=1e-3
    )
    torch.cuda.empty_cache()

    test_b, ba_cams, ba_renders_u8 = _run_joint_probe(
        "per_camera_ba", ckpt_path, train_cams, test_views, boxes_by_ord, steps=2000, pose_lr=2e-3
    )
    torch.cuda.empty_cache()

    traj_eval = _eval_ba_trajectory_vs_gt(ba_cams, train_cams, OUT_DIR)

    # Save 3 panels (early static idx=0, mid idx=25, dynamic-era best/mid idx=50)
    saved_panels: List[str] = []
    for idx in (0, 25, 50):
        if idx >= len(train_cams):
            continue
        gt_u8 = (
            train_cams[idx].original_image.clamp(0.0, 1.0).permute(1, 2, 0).numpy() * 255.0
        ).round().astype(np.uint8)
        b0 = base_renders_u8[idx]
        ba = ba_renders_u8[idx]
        h, w, _ = gt_u8.shape
        canvas = np.full((h, w * 3 + 12, 3), 255, dtype=np.uint8)
        canvas[:, :w] = gt_u8
        canvas[:, w + 6:2 * w + 6] = b0
        canvas[:, 2 * w + 12:] = ba
        p = OUT_DIR / f"train_ba_panel_idx{idx:02d}_uid{train_cams[idx].uid}.png"
        Image.fromarray(canvas).save(p)
        saved_panels.append(str(p.relative_to(ROOT)))

    summary = {
        "schema": "slam-qual-r1-step0b-d02-probe-v1",
        "baseline_train_dist": base_dist,
        "test_a_shared_extrinsic": test_a,
        "test_b_per_camera_ba": test_b,
        "ba_trajectory_eval": traj_eval,
        "panels": saved_panels,
    }
    (OUT_DIR / "step0b_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
