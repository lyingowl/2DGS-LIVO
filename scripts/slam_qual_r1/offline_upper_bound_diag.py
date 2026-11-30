#!/usr/bin/env python3
"""SLAM-QUAL-R1 Step 0: Exact-input offline 2DGS upper-bound diagnostic.

Loads the frozen SLAM-POSE-R1 online terminal checkpoint (`terminal_*.pth`) and
replays ONLY the exact admitted online training keyframes (zero test views) for
3,000 offline 2DGS steps with:
  - active_sh_degree = 3 from step 0
  - fresh Adam LR schedule over `--steps`
  - 2DGS normal consistency (0.05) + depth distortion (10.0) active from step 0
  - screen_prune_pre_densify_radii=True (bypassing the max_radii2D reset bug)
  - no 0.25 m surfel scale clamp

Verifies exact step-0 parity against published online test PSNR (`<= 0.15 dB` D02,
`<= 0.25 dB` Oxford raw_virtual_rgb), then measures how much quality is lost due
to online schedule/pruning/regularization vs input camera/pose limits. Zero edits
to core SLAM files.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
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
if os.path.isdir(ROS_PY) and ROS_PY not in sys.path:
    sys.path.append(ROS_PY)

from gaussian_renderer import render  # noqa: E402
from ros_bridge import compose_w2c, load_imu_lidar_extrinsic  # noqa: E402
from scene.cameras import Camera  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from scripts.stage2_m3dgr.eval_stage2_m3dgr import _dilate_box_mask  # noqa: E402
from utils.gpu_laptop_emu import apply_vram_ceiling  # noqa: E402
from utils.image_identity import ros_image_to_rgb  # noqa: E402
from utils.loss_utils import l1_loss, ssim  # noqa: E402

D02_RUN = ROOT / "output" / "graduation" / "slam_pose_r1" / "d02_fix_b0"
D02_BAG = ROOT / "output" / "stage_sota" / "dyn_v1" / "replay" / "run" / "derived_dynamic02.bag"
D02_CALIB = ROOT / "output" / "stage_sota" / "dyn_v1" / "config" / "pinhole_m3dgr.yaml"
D02_FL = ROOT / "output" / "stage_sota" / "dyn_v1" / "config" / "m3dgr_mid360.yaml"
D02_INPUT = ROOT / "output" / "stage_sota" / "dyn_v1" / "input"
D02_GT_DIR = ROOT / "output" / "stage_sota" / "dyn_v1" / "final_eval" / "gt_export" / "gt"
D02_BOXES = ROOT / "output" / "stage_sota" / "dyn_v1" / "final_eval" / "eval_boxes" / "fixed40_eval_boxes.json"

OXF_RUN = ROOT / "output" / "graduation" / "slam_pose_r1" / "oxf_fix_b0"
OXF_REPLAY = ROOT / "output" / "cross_dataset" / "oxford_spires" / "runs" / "20261119T_oxf_ram_fix" / "replay"
OXF_OFFICIAL_128 = ROOT / "output" / "cross_dataset" / "oxford_spires" / "eval" / "o2" / "manifest_official_cam0_128.json"
OXF_RAW_VIRTUAL = ROOT / "output" / "cross_dataset" / "oxford_spires" / "diagnostics" / "oxf_domain" / "raw_virtual"
OXF_REFS = OXF_RUN / "eval_oxf_pose_r1" / "references_360s.json"

BASELINE_D02_TEST_PSNR = 15.9435
BASELINE_OXF_RAWV_PSNR = 20.3887


def _load_ckpt_path(run_dir: Path) -> Path:
    cands = sorted((run_dir / "terminal_checkpoint").glob("terminal_*.pth"))
    if not cands:
        raise FileNotFoundError(f"No terminal checkpoint in {run_dir / 'terminal_checkpoint'}")
    return cands[-1]


def _make_opt_args(steps: int, screen_prune_fix: bool) -> argparse.Namespace:
    return argparse.Namespace(
        iterations=int(steps),
        position_lr_init=1.6e-4,
        position_lr_final=1.6e-6,
        position_lr_delay_mult=0.01,
        position_lr_max_steps=int(steps),
        feature_lr=2.5e-3,
        opacity_lr=0.05,
        scaling_lr=5e-3,
        rotation_lr=1e-3,
        percent_dense=0.01,
        lambda_dssim=0.2,
        lambda_dist=10.0,
        lambda_normal=0.05,
        opacity_cull=0.05,
        densification_interval=300,
        opacity_reset_interval=30000,
        densify_from_iter=300,
        densify_until_iter=max(0, int(steps) - 600),
        densify_grad_threshold=2e-4,
        merge_pre_densify_stats=False,
        screen_prune_pre_densify_radii=bool(screen_prune_fix),
        use_masked_adam=False,
    )


def _restore_gaussians(ckpt_path: Path, steps: int) -> Tuple[GaussianModel, int]:
    model_args, ckpt_iter = torch.load(str(ckpt_path), map_location="cuda", weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    restore_opt = _make_opt_args(steps, screen_prune_fix=False)
    gaussians.restore(model_args, restore_opt)
    return gaussians, int(ckpt_iter)


def _build_camera_from_w2c(
    w2c: np.ndarray,
    img_rgb_u8: np.ndarray,
    fx: float,
    fy: float,
    cx: Optional[float],
    cy: Optional[float],
    uid: int,
    name: str,
    calib_w: Optional[int] = None,
    calib_h: Optional[int] = None,
    pass_intrinsics: bool = True,
) -> Camera:
    h, w = img_rgb_u8.shape[:2]
    sx = float(w) / float(calib_w) if calib_w and calib_w > 0 else 1.0
    sy = float(h) / float(calib_h) if calib_h and calib_h > 0 else 1.0
    fx_e, fy_e = float(fx) * sx, float(fy) * sy
    gt = torch.from_numpy(img_rgb_u8.astype(np.float32) / 255.0).permute(2, 0, 1)
    w2c_f = np.asarray(w2c, dtype=np.float32)
    intr_arg = None
    if pass_intrinsics and cx is not None and cy is not None:
        intr_arg = {"fx": fx_e, "fy": fy_e, "cx": float(cx) * sx, "cy": float(cy) * sy, "width": w, "height": h}
    return Camera(
        colmap_id=int(uid),
        R=w2c_f[:3, :3].T,
        T=w2c_f[:3, 3],
        FoVx=2.0 * math.atan(float(w) / (2.0 * fx_e)),
        FoVy=2.0 * math.atan(float(h) / (2.0 * fy_e)),
        image=gt,
        gt_alpha_mask=None,
        image_name=name,
        uid=int(uid),
        data_device="cuda",
        intrinsics=intr_arg,
    )


def _cameras_extent(cams: List[Camera]) -> float:
    centers = np.stack([cam.camera_center.detach().cpu().numpy() for cam in cams], axis=0)
    avg = np.mean(centers, axis=0, keepdims=True)
    radius = float(np.max(np.linalg.norm(centers - avg, axis=1)))
    return max(radius * 1.1, 1.0)


def _odom_msg_to_mat(msg: Any) -> np.ndarray:
    p = msg.pose.pose.position
    q = msg.pose.pose.orientation
    x, y, z, w = float(q.x), float(q.y), float(q.z), float(q.w)
    R = np.array([
        [1 - 2 * y**2 - 2 * z**2, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x**2 - 2 * z**2, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x**2 - 2 * y**2],
    ], dtype=np.float64)
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = R
    T[:3, 3] = [float(p.x), float(p.y), float(p.z)]
    return T


def load_d02_train_and_test() -> Tuple[List[Camera], List[Dict[str, Any]], Dict[int, List[List[float]]]]:
    import rosbag  # noqa: E402

    calib = yaml.safe_load(D02_CALIB.read_text(encoding="utf-8"))
    intr = calib["intrinsics"]
    T_lc = np.asarray(calib["T_lidar_camera"], dtype=np.float64)
    T_il, _ = load_imu_lidar_extrinsic(fastlivo_config=str(D02_FL), calib_yaml=str(D02_CALIB))

    train_rows: List[Dict[str, str]] = []
    with (D02_RUN / "model" / "frame_lifecycle.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("split") == "train":
                train_rows.append(r)

    want_md5 = {r["image_md5"] for r in train_rows}
    want_odom_us = {int(round(float(r["odom_header_ts"]) * 1e6)) for r in train_rows}
    img_by_md5: Dict[str, np.ndarray] = {}
    odom_by_us: Dict[int, np.ndarray] = {}

    with rosbag.Bag(str(D02_BAG), "r") as bag:
        for topic, msg, _ in bag.read_messages(topics=["/rgb_img", "/aft_mapped_to_init"]):
            if topic == "/rgb_img":
                rgb = ros_image_to_rgb(int(msg.height), int(msg.width), msg.data, msg.encoding, getattr(msg, "step", None))
                md5 = hashlib.md5(np.ascontiguousarray(rgb).tobytes()).hexdigest()
                if md5 in want_md5 and md5 not in img_by_md5:
                    img_by_md5[md5] = rgb
            else:
                ts_us = int(round(float(msg.header.stamp.to_sec()) * 1e6))
                if ts_us in want_odom_us and ts_us not in odom_by_us:
                    odom_by_us[ts_us] = _odom_msg_to_mat(msg)

    train_cams: List[Camera] = []
    for r in train_rows:
        md5 = r["image_md5"]
        ts_us = int(round(float(r["odom_header_ts"]) * 1e6))
        if md5 not in img_by_md5 or ts_us not in odom_by_us:
            continue
        w2c = compose_w2c(T_lc, odom_by_us[ts_us], pose_chain="imu_fastlivo", T_imu_lidar=T_il)
        uid = int(r["frame_uid"])
        train_cams.append(
            _build_camera_from_w2c(
                w2c, img_by_md5[md5],
                float(intr["fx"]), float(intr["fy"]), float(intr["cx"]), float(intr["cy"]),
                uid=uid, name=f"d02_train_{uid:04d}",
                calib_w=int(intr["width"]), calib_h=int(intr["height"]),
            )
        )

    manifest = json.loads((D02_INPUT / "fixed40_eval_manifest.json").read_text(encoding="utf-8"))
    boxes_raw = json.loads(D02_BOXES.read_text(encoding="utf-8"))
    boxes_by_ord = {int(r["fixed_ordinal"]): list(r.get("boxes", [])) for r in boxes_raw.get("rows", [])}
    test_views: List[Dict[str, Any]] = []
    for entry in manifest["cameras"]:
        ordinal = int(entry["fixed_ordinal"])
        gt_u8 = np.load(D02_GT_DIR / f"fixed_{ordinal:02d}.npy")
        cam = _build_camera_from_w2c(
            np.asarray(entry["w2c"], dtype=np.float32),
            gt_u8,
            float(entry["fx"]), float(entry["fy"]), float(entry["cx"]), float(entry["cy"]),
            uid=ordinal, name=f"fixed_{ordinal:02d}",
        )
        cam_no_intr = _build_camera_from_w2c(
            np.asarray(entry["w2c"], dtype=np.float32),
            gt_u8,
            float(entry["fx"]), float(entry["fy"]), None, None,
            uid=ordinal, name=f"fixed_{ordinal:02d}", pass_intrinsics=False,
        )
        test_views.append({
            "cam": cam,
            "cam_no_intrinsics": cam_no_intr,
            "gt_u8": gt_u8,
            "split": "fixed40",
            "id": ordinal,
        })
    return train_cams, test_views, boxes_by_ord


def _pose_w2c_oxf(c2w_official: np.ndarray, references: Dict[str, Any]) -> np.ndarray:
    sim = references["official_to_online"]
    scale = float(sim["scale"])
    R_gauge = np.asarray(sim["R"], dtype=np.float64)
    t_gauge = np.asarray(sim["t"], dtype=np.float64)
    R_online = R_gauge @ c2w_official[:3, :3]
    t_online = scale * (R_gauge @ c2w_official[:3, 3]) + t_gauge
    online = np.eye(4, dtype=np.float64)
    online[:3, :3] = R_online
    online[:3, 3] = t_online
    return np.linalg.inv(online)


def load_oxf_train_and_test() -> Tuple[List[Camera], List[Dict[str, Any]]]:
    admitted_md5s = set()
    with (OXF_RUN / "model" / "frame_lifecycle.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("split") == "train":
                admitted_md5s.add(r["image_md5"])

    train_cams: List[Camera] = []
    with (OXF_REPLAY / "manifest.jsonl").open(encoding="utf-8") as fh:
        for ln in fh:
            if not ln.strip():
                continue
            rec = json.loads(ln)
            if rec.get("type") != "keyframe":
                continue
            with np.load(OXF_REPLAY / rec["path"], allow_pickle=True) as d:
                if str(d["oxford_split"]) != "train":
                    continue
                md5 = str(d["image_md5"])
                if admitted_md5s and md5 not in admitted_md5s:
                    continue
                idx = len(train_cams)
                img_rgb = np.asarray(d["image"], dtype=np.uint8)
                cam = _build_camera_from_w2c(
                    np.asarray(d["pose"], dtype=np.float32), img_rgb,
                    float(d["fx"]), float(d["fy"]), float(d["cx"]), float(d["cy"]),
                    uid=idx, name=f"oxf_train_{idx:04d}",
                )
                train_cams.append(cam)

    references = json.loads(OXF_REFS.read_text(encoding="utf-8"))
    manifest = json.loads(OXF_OFFICIAL_128.read_text(encoding="utf-8"))
    test_views: List[Dict[str, Any]] = []
    for i, entry in enumerate(manifest["entries"]):
        uid = str(entry["uid"])
        rv_npz = OXF_RAW_VIRTUAL / f"{uid.replace(':', '_')}.npz"
        if not rv_npz.is_file():
            continue
        with np.load(str(rv_npz), allow_pickle=True) as d:
            gt_rgb = np.asarray(d["virtual"], dtype=np.uint8)[:, :, ::-1].copy()
        w2c = _pose_w2c_oxf(np.asarray(entry["c2w_official_cv"], dtype=np.float64), references)
        cam = _build_camera_from_w2c(
            w2c, gt_rgb, 160.0, 160.0, 159.5, 119.5,
            uid=i, name=uid,
        )
        test_views.append({"cam": cam, "gt_u8": gt_rgb, "split": str(entry["split"]), "id": uid})
    return train_cams, test_views


def evaluate_views(
    views: List[Dict[str, Any]],
    gaussians: GaussianModel,
    pipe: argparse.Namespace,
    bg: torch.Tensor,
    boxes_by_ord: Optional[Dict[int, List[List[float]]]] = None,
) -> Tuple[Dict[str, Any], Dict[Any, np.ndarray]]:
    psnrs: List[float] = []
    ssims: List[float] = []
    out_psnrs: List[float] = []
    by_split: Dict[str, List[float]] = {}
    renders_u8: Dict[Any, np.ndarray] = {}

    with torch.no_grad():
        for v in views:
            cam = v["cam"]
            gt = cam.original_image.cuda().clamp(0.0, 1.0)
            pred = render(cam, gaussians, pipe, bg)["render"].detach().float().clamp(0.0, 1.0)
            mse = float(torch.mean((pred - gt) ** 2).item())
            psnr_val = (-10.0 * math.log10(max(mse, 1e-12)))
            ssim_val = float(ssim(pred, gt).item())
            psnrs.append(psnr_val)
            ssims.append(ssim_val)
            sp = str(v["split"])
            by_split.setdefault(sp, []).append(psnr_val)

            pred_u8 = (pred.cpu().permute(1, 2, 0).numpy() * 255.0).round().astype(np.uint8)
            renders_u8[v["id"]] = pred_u8
            if boxes_by_ord is not None:
                bmask = _dilate_box_mask(pred_u8.shape[0], pred_u8.shape[1], boxes_by_ord.get(int(v["id"]), []))
                omask = ~bmask
                if np.any(omask):
                    diff = pred_u8.astype(np.float64)[omask] / 255.0 - v["gt_u8"].astype(np.float64)[omask] / 255.0
                    omse = float(np.mean(diff * diff))
                    out_psnrs.append(-10.0 * math.log10(max(omse, 1e-12)))

    out: Dict[str, Any] = {
        "count": len(views),
        "psnr_mean": float(np.mean(psnrs)) if psnrs else None,
        "ssim_mean": float(np.mean(ssims)) if ssims else None,
        "by_split_psnr": {k: float(np.mean(vals)) for k, vals in by_split.items()},
    }
    if boxes_by_ord is not None:
        out["outside_box_psnr_mean"] = float(np.mean(out_psnrs)) if out_psnrs else None
    return out, renders_u8


def evaluate_train_cams(
    cams: List[Camera],
    gaussians: GaussianModel,
    pipe: argparse.Namespace,
    bg: torch.Tensor,
) -> Dict[str, Any]:
    psnrs: List[float] = []
    ssims: List[float] = []
    with torch.no_grad():
        for cam in cams:
            gt = cam.original_image.cuda().clamp(0.0, 1.0)
            pred = render(cam, gaussians, pipe, bg)["render"].detach().float().clamp(0.0, 1.0)
            mse = float(torch.mean((pred - gt) ** 2).item())
            psnrs.append(-10.0 * math.log10(max(mse, 1e-12)))
            ssims.append(float(ssim(pred, gt).item()))
    return {
        "count": len(cams),
        "psnr_mean": float(np.mean(psnrs)) if psnrs else None,
        "ssim_mean": float(np.mean(ssims)) if ssims else None,
    }


def save_panels(
    views: List[Dict[str, Any]],
    before_u8: Dict[Any, np.ndarray],
    after_u8: Dict[Any, np.ndarray],
    panel_dir: Path,
    pick_indices: List[int],
) -> List[str]:
    panel_dir.mkdir(parents=True, exist_ok=True)
    saved: List[str] = []
    for idx in pick_indices:
        if idx < 0 or idx >= len(views):
            continue
        v = views[idx]
        gt = v["gt_u8"]
        b_img = before_u8[v["id"]]
        a_img = after_u8[v["id"]]
        h, w, _ = gt.shape
        canvas = np.full((h, w * 3 + 12, 3), 255, dtype=np.uint8)
        canvas[:, :w] = gt
        canvas[:, w + 6:2 * w + 6] = b_img
        canvas[:, 2 * w + 12:] = a_img
        vid = str(v["id"]).replace(":", "_")
        p = panel_dir / f"panel_{idx:03d}_{v['split']}_{vid}.png"
        Image.fromarray(canvas).save(p)
        saved.append(str(p.relative_to(ROOT)))
    return saved


def run_offline_refine(
    name: str,
    ckpt_path: Path,
    train_cams: List[Camera],
    test_views: List[Dict[str, Any]],
    white_bg: bool,
    steps: int,
    max_gaussians: Optional[int],
    panel_dir: Path,
    panel_indices: List[int],
    parity_expected: float,
    parity_tol: float,
    boxes_by_ord: Optional[Dict[int, List[List[float]]]] = None,
) -> Dict[str, Any]:
    gaussians, ckpt_iter = _restore_gaussians(ckpt_path, steps)
    pipe = argparse.Namespace(convert_SHs_python=False, compute_cov3D_python=False, depth_ratio=0.0, debug=False)
    bg = torch.tensor([1.0, 1.0, 1.0] if white_bg else [0.0, 0.0, 0.0], dtype=torch.float32, device="cuda")

    n_before = int(gaussians.get_xyz.shape[0])
    legacy_step0_psnr: Optional[float] = None
    if test_views and "cam_no_intrinsics" in test_views[0]:
        legacy_views = [{**v, "cam": v["cam_no_intrinsics"]} for v in test_views]
        legacy_before, _ = evaluate_views(legacy_views, gaussians, pipe, bg, boxes_by_ord=boxes_by_ord)
        legacy_step0_psnr = float(legacy_before["psnr_mean"])
        parity_diff = abs(legacy_step0_psnr - parity_expected)
    else:
        parity_diff = None

    test_before, before_u8 = evaluate_views(test_views, gaussians, pipe, bg, boxes_by_ord=boxes_by_ord)
    if parity_diff is None:
        parity_diff = abs(float(test_before["psnr_mean"]) - parity_expected)
    if parity_diff > parity_tol:
        got_v = legacy_step0_psnr if legacy_step0_psnr is not None else float(test_before["psnr_mean"])
        raise RuntimeError(
            f"[{name}] Step-0 parity check FAILED: got {got_v:.4f} dB, "
            f"expected {parity_expected:.4f} +/- {parity_tol:.2f} dB"
        )
    train_before = evaluate_train_cams(train_cams, gaussians, pipe, bg)

    # Fresh optimizer + screen-radius bug bypass + full SH3 + offline extent
    opt_off = _make_opt_args(steps, screen_prune_fix=True)
    extent = _cameras_extent(train_cams)
    gaussians.training_setup(opt_off)
    gaussians.active_sh_degree = 3
    gaussians.screen_prune_pre_densify_radii = True

    rng = np.random.default_rng(1)
    torch.cuda.reset_peak_memory_stats()
    t0 = time.perf_counter()
    order = rng.permutation(len(train_cams))
    cursor = 0

    for it in range(1, steps + 1):
        gaussians.update_learning_rate(it)
        if cursor >= len(order):
            order = rng.permutation(len(train_cams))
            cursor = 0
        cam = train_cams[int(order[cursor])]
        cursor += 1

        pkg = render(cam, gaussians, pipe, bg)
        image = pkg["render"]
        gt = cam.original_image.cuda()
        rgb_loss = (1.0 - opt_off.lambda_dssim) * l1_loss(image, gt) + opt_off.lambda_dssim * (1.0 - ssim(image, gt))
        normal_err = (1.0 - (pkg["rend_normal"] * pkg["surf_normal"]).sum(dim=0))[None]
        dist_loss = opt_off.lambda_dist * pkg["rend_dist"].mean()
        normal_loss = opt_off.lambda_normal * normal_err.mean()
        loss = rgb_loss + dist_loss + normal_loss
        loss.backward()

        with torch.no_grad():
            vis = pkg["visibility_filter"]
            radii = pkg["radii"]
            if it < opt_off.densify_until_iter:
                gaussians.max_radii2D[vis] = torch.max(gaussians.max_radii2D[vis], radii[vis])
                gaussians.add_densification_stats(pkg["viewspace_points"], vis)
                if it % opt_off.densification_interval == 0:
                    cur_n = int(gaussians.get_xyz.shape[0])
                    if max_gaussians is None or cur_n < max_gaussians:
                        gaussians.densify_and_prune(opt_off.densify_grad_threshold, opt_off.opacity_cull, extent, 20)
                    else:
                        prune_mask = gaussians.get_opacity.squeeze(-1) < opt_off.opacity_cull
                        if prune_mask.any():
                            gaussians.prune_points(prune_mask)
            gaussians.optimizer.step()
            gaussians.optimizer.zero_grad(set_to_none=True)

    torch.cuda.synchronize()
    elapsed = time.perf_counter() - t0
    peak_alloc_mib = float(torch.cuda.max_memory_allocated() / (1024 ** 2))
    peak_res_mib = float(torch.cuda.max_memory_reserved() / (1024 ** 2))

    n_after = int(gaussians.get_xyz.shape[0])
    train_after = evaluate_train_cams(train_cams, gaussians, pipe, bg)
    test_after, after_u8 = evaluate_views(test_views, gaussians, pipe, bg, boxes_by_ord=boxes_by_ord)
    panels = save_panels(test_views, before_u8, after_u8, panel_dir, panel_indices)

    return {
        "dataset": name,
        "ckpt_path": str(ckpt_path.relative_to(ROOT)),
        "ckpt_iter": ckpt_iter,
        "white_background": bool(white_bg),
        "offline_steps": int(steps),
        "n_train_cams": len(train_cams),
        "n_test_views": len(test_views),
        "extent_m": extent,
        "N_before": n_before,
        "N_after": n_after,
        "step0_legacy_no_intrinsics_psnr_db": legacy_step0_psnr,
        "parity_step0_diff_db": parity_diff,
        "train_before": train_before,
        "train_after": train_after,
        "test_before": test_before,
        "test_after": test_after,
        "delta_train_psnr_db": float(train_after["psnr_mean"] - train_before["psnr_mean"]),
        "delta_test_psnr_db": float(test_after["psnr_mean"] - test_before["psnr_mean"]),
        "elapsed_sec": elapsed,
        "peak_alloc_mib": peak_alloc_mib,
        "peak_reserved_mib": peak_res_mib,
        "panels": panels,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="SLAM-QUAL-R1 Step 0 exact-input offline upper-bound diag")
    ap.add_argument("--dataset", choices=("d02", "oxf", "both"), default="both")
    ap.add_argument("--steps", type=int, default=3000)
    ap.add_argument("--out_dir", default=str(ROOT / "output" / "graduation" / "slam_qual_r1" / "step0_diag"))
    args = ap.parse_args(argv)

    apply_vram_ceiling(6144.0, device=0)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: Dict[str, Any] = {"schema": "slam-qual-r1-step0-v1", "steps": int(args.steps), "datasets": {}}

    if args.dataset in ("d02", "both"):
        train_cams, test_views, boxes_by_ord = load_d02_train_and_test()
        summary["datasets"]["d02"] = run_offline_refine(
            "d02",
            _load_ckpt_path(D02_RUN),
            train_cams,
            test_views,
            white_bg=False,
            steps=args.steps,
            max_gaussians=None,
            panel_dir=out_dir / "d02_panels",
            panel_indices=[0, 11, 22, 33],
            parity_expected=BASELINE_D02_TEST_PSNR,
            parity_tol=0.15,
            boxes_by_ord=boxes_by_ord,
        )
        torch.cuda.empty_cache()

    if args.dataset in ("oxf", "both"):
        train_cams, test_views = load_oxf_train_and_test()
        summary["datasets"]["oxf"] = run_offline_refine(
            "oxf",
            _load_ckpt_path(OXF_RUN),
            train_cams,
            test_views,
            white_bg=True,
            steps=args.steps,
            max_gaussians=650000,
            panel_dir=out_dir / "oxf_panels",
            panel_indices=[0, 11, 23, 80],
            parity_expected=BASELINE_OXF_RAWV_PSNR,
            parity_tol=0.25,
            boxes_by_ord=None,
        )
        torch.cuda.empty_cache()

    out_json = out_dir / "step0_upper_bound_summary.json"
    out_json.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
