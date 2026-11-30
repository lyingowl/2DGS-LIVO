#!/usr/bin/env python3
"""STAGE2-M3DGR endpoint evaluator (fixed40 NVS + D02 box proxy + leak audit + forgetting).

Evaluates a completed Stage 2 M3DGR arm directory (`output/graduation/stage2_m3dgr/<arm>`):
  1. Official 40 frozen `fixed40` test views: full-image PSNR / SSIM / LPIPS (mean & median),
     plus on `D02` exact `outside_box_psnr`, `strict_bg_ssim` (11x11 interior windows strictly
     outside 5-px dilated person boxes), and `inside_box_psnr` using frozen original-RGB boxes.
  2. Strict identity-split leak audit against `identity_split.json` across `frame_lifecycle.csv`,
     `frame_identity_probe.jsonl`, and `r4/events.jsonl` (`leaks == 0` required).
  3. Real online forgetting Delta_forget = PSNR_leave - PSNR_final from
     `model/sched_b2_leave_snapshots.jsonl` rendered on the frozen terminal `.pth` checkpoint
     against MD5/timestamp-matched `/rgb_img` frames from the local derived bag.
  4. Aggregates `cred_d2_summary.json` + per-keyframe `cred_d2_log.csv` (`odom_accepted`,
     `odom_rejected`, `P95`, `flow_ms`, `q_mean`, `dyn_ratio`, `C_i`), `fps_log.csv`,
     `gpu_telemetry_summary.json`, `history_replay_summary.json`, `terminal_N`, and writes
     `eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json`.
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

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import ARM_SPECS, SEQUENCES  # noqa: E402
from utils.traj_eval import evaluate_trajectory  # noqa: E402

RESERVED_CAP_MIB = 4608.0
CRED_P95_CAP_MS = 20.0
D02_GT_TUM = ROOT / "output" / "stage_sota" / "dyn_v1" / "ate" / "D02_GT.tum"

EXTRA_ARM_SPECS: Dict[str, Dict[str, Any]] = {
    "d02_fix_b0": {"seq": "d02", "sched": "b0", "cred": False, "feed_b": False, "dens": False, "pose": False},
    "d02_fix_pose_b0": {"seq": "d02", "sched": "b0", "cred": False, "feed_b": False, "dens": False, "pose": True},
    "d02_fix_bdg": {"seq": "d02", "sched": "b3a", "cred": True, "feed_b": True, "dens": True, "pose": False},
    "d02_fix_bdg_pose": {"seq": "d02", "sched": "b3a", "cred": True, "feed_b": True, "dens": True, "pose": True},
}
ALL_EVAL_ARM_SPECS: Dict[str, Dict[str, Any]] = {**ARM_SPECS, **EXTRA_ARM_SPECS}


def eval_localization_tum(run_dir: Path, gt_tum_path: Optional[Path] = None) -> Dict[str, Any]:
    """Evaluate `trajectory_raw_odom.tum` and `trajectory_refined.tum` against GT TUM."""
    gt = gt_tum_path if gt_tum_path is not None else D02_GT_TUM
    model_dir = run_dir / "model"
    raw_tum = model_dir / "trajectory_raw_odom.tum"
    ref_tum = model_dir / "trajectory_refined.tum"
    out: Dict[str, Any] = {
        "gt_tum": str(gt),
        "raw_tum_present": raw_tum.is_file(),
        "refined_tum_present": ref_tum.is_file(),
        "raw_odom": None,
        "refined": None,
        "pose_refine_summary": _jload(model_dir / "pose_refine_summary.json"),
        "slam_health_summary": _jload(model_dir / "slam_health_summary.json"),
    }
    if not gt.is_file():
        return out
    if raw_tum.is_file() and raw_tum.stat().st_size > 0:
        out["raw_odom"] = evaluate_trajectory(str(raw_tum), str(gt))
    if ref_tum.is_file() and ref_tum.stat().st_size > 0:
        out["refined"] = evaluate_trajectory(str(ref_tum), str(gt))
    return out


def _jload(path: Path) -> Optional[Dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _stats_1d(vals: List[float]) -> Dict[str, Any]:
    if not vals:
        return {"count": 0, "mean": None, "median": None, "p90": None, "p95": None}
    arr = np.asarray(vals, dtype=np.float64)
    return {
        "count": int(arr.size),
        "mean": float(np.mean(arr)),
        "median": float(np.median(arr)),
        "p90": float(np.percentile(arr, 90)),
        "p95": float(np.percentile(arr, 95)),
    }


def _dilate_box_mask(h: int, w: int, boxes: List[List[float]], dilate_px: int = 5) -> np.ndarray:
    mask = np.zeros((h, w), dtype=bool)
    for b in boxes:
        x0, y0, x1, y1 = [int(round(float(v))) for v in b[:4]]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(w, x1), min(h, y1)
        if x1 > x0 and y1 > y0:
            mask[y0:y1, x0:x1] = True
    if not mask.any() or dilate_px <= 1:
        return mask
    pad = dilate_px // 2
    padded = np.pad(mask, ((pad, pad), (pad, pad)), mode="constant", constant_values=False)
    out = np.zeros_like(mask)
    for dy in range(dilate_px):
        for dx in range(dilate_px):
            out |= padded[dy:dy + h, dx:dx + w]
    return out


def compute_box_metrics_np(
    pred_hwc: np.ndarray,
    gt_hwc: np.ndarray,
    boxes: List[List[float]],
    smap_hw: Optional[np.ndarray] = None,
    window_size: int = 11,
) -> Dict[str, Any]:
    """Compute outside-box PSNR, inside-box PSNR, and strict 11x11 background SSIM."""
    h, w = int(gt_hwc.shape[0]), int(gt_hwc.shape[1])
    box_mask = _dilate_box_mask(h, w, boxes, dilate_px=5)
    valid_out = ~box_mask
    n_out = int(valid_out.sum())
    n_in = int(box_mask.sum())
    sq = (pred_hwc.astype(np.float64) - gt_hwc.astype(np.float64)) ** 2

    if n_out > 0:
        mse_out = float(sq[valid_out].mean())
        psnr_out = (-10.0 * math.log10(mse_out)) if mse_out > 0 else float("inf")
    else:
        psnr_out = None

    if n_in > 0:
        mse_in = float(sq[box_mask].mean())
        psnr_in = (-10.0 * math.log10(mse_in)) if mse_in > 0 else float("inf")
    else:
        psnr_in = None

    ssim_strict = None
    n_strict = 0
    total_strict = max(0, (h - window_size + 1) * (w - window_size + 1))
    if smap_hw is not None and h >= window_size and w >= window_size:
        half = window_size // 2
        pad_m = np.pad(box_mask.astype(np.int32), ((half, half), (half, half)), mode="constant", constant_values=0)
        csum = np.pad(pad_m, ((1, 0), (1, 0)), mode="constant").cumsum(axis=0).cumsum(axis=1)
        win_sum = csum[window_size:, window_size:] - csum[:-window_size, window_size:] - csum[window_size:, :-window_size] + csum[:-window_size, :-window_size]
        border = np.zeros((h, w), dtype=bool)
        border[half:h - half, half:w - half] = True
        strict_valid = (win_sum == 0) & border
        n_strict = int(strict_valid.sum())
        if n_strict > 0:
            ssim_strict = float(np.mean(smap_hw[strict_valid]))

    return {
        "box_count": len(boxes),
        "box_pixels": n_in,
        "outside_box_valid_pixels": n_out,
        "outside_box_total_pixels": h * w,
        "psnr_outside_box": psnr_out,
        "psnr_inside_box": psnr_in,
        "strict_ssim": ssim_strict,
        "strict_windows": n_strict,
        "strict_total_windows": total_strict,
    }


def check_identity_leaks(run_dir: Path, identity_split_path: Path) -> Dict[str, Any]:
    """Audit run logs against frozen test / fixed40 identities (zero train admission allowed)."""
    split_data = json.loads(identity_split_path.read_text(encoding="utf-8"))
    test_header_ns = set()
    test_record_idx = set()
    for rec in split_data.get("records", []):
        if rec.get("split") == "test":
            if rec.get("derived_header_ns") is not None:
                test_header_ns.add(int(rec["derived_header_ns"]))
            if rec.get("record_index") is not None:
                test_record_idx.add(int(rec["record_index"]))

    leaks: List[Dict[str, Any]] = []
    checked = {"frame_lifecycle_rows": 0, "probe_lines": 0, "r4_train_events": 0}

    fl_path = run_dir / "model" / "frame_lifecycle.csv"
    if fl_path.is_file():
        with fl_path.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                checked["frame_lifecycle_rows"] += 1
                sp = str(r.get("split", "")).lower()
                if sp != "train":
                    continue
                hts = r.get("header_ts") or r.get("ts")
                if hts:
                    ns = int(round(float(hts) * 1e9))
                    if ns in test_header_ns:
                        leaks.append({"source": "frame_lifecycle", "header_ns": ns, "uid": r.get("uid")})

    probe_path = run_dir / "frame_identity_probe.jsonl"
    if probe_path.is_file():
        with probe_path.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                checked["probe_lines"] += 1
                ev = json.loads(line)
                if str(ev.get("split", "")).lower() != "train":
                    continue
                rec_idx = ev.get("bag_record_index")
                if rec_idx is not None and int(rec_idx) in test_record_idx:
                    leaks.append({"source": "probe", "bag_record_index": int(rec_idx)})

    r4_path = run_dir / "r4" / "events.jsonl"
    if r4_path.is_file():
        with r4_path.open(encoding="utf-8") as fh:
            for line in fh:
                if '"optimizer_completed"' not in line:
                    continue
                checked["r4_train_events"] += 1
                ev = json.loads(line)
                rec_idx = ev.get("bag_record_index")
                if rec_idx is not None and int(rec_idx) in test_record_idx:
                    leaks.append({"source": "r4_optimizer_completed", "bag_record_index": int(rec_idx)})

    return {
        "schema": "stage2-m3dgr-leak-audit-v1",
        "test_identities_count": len(test_header_ns),
        "leaks_detected": len(leaks),
        "status": "clean" if not leaks else "leaked",
        "checked": checked,
        "sample_leaks": leaks[:10],
    }


def summarize_cred_csv(csv_path: Path) -> Dict[str, Any]:
    if not csv_path.is_file():
        return {"present": False, "rows_total": 0, "rows_nonboot": 0}
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    nonboot = [r for r in rows if float(r.get("total_ms", 0.0) or 0.0) > 0.0]
    out: Dict[str, Any] = {
        "present": True,
        "rows_total": len(rows),
        "rows_nonboot": len(nonboot),
    }
    for col in ("dt_prev_ms", "flow_ms", "total_ms", "frame_cred_c", "dyn_ratio", "unc_ratio", "q_mean"):
        vals = [float(r[col]) for r in nonboot if r.get(col) not in (None, "")]
        out[col] = _stats_1d(vals)
    all_q = [float(r["q_mean"]) for r in rows if r.get("q_mean") not in (None, "")]
    out["q_mean_all"] = _stats_1d(all_q)
    return out


def parse_fps_and_terminal_n(run_dir: Path) -> Tuple[Dict[str, Any], Optional[int]]:
    fps_path = run_dir / "model" / "fps_log.csv"
    if not fps_path.is_file():
        return {"status": "missing"}, None
    vals: List[float] = []
    last_n: Optional[int] = None
    with fps_path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            for key in ("iter_per_sec", "fps", "window_fps", "iters_per_sec"):
                if r.get(key):
                    v = float(r[key])
                    if math.isfinite(v) and v > 0:
                        vals.append(v)
                    break
            for pk in ("n_points", "points", "num_points", "n_gaussians"):
                if r.get(pk) and int(float(r[pk])) > 0:
                    last_n = int(float(r[pk]))
                    break
    if not vals:
        return {"status": "empty"}, last_n
    arr = np.asarray(vals, dtype=np.float64)
    return {
        "status": "ok",
        "samples": int(arr.size),
        "median_iter_s": float(np.median(arr)),
        "p10_iter_s": float(np.percentile(arr, 10)),
        "mean_iter_s": float(np.mean(arr)),
        "min_iter_s": float(np.min(arr)),
        "max_iter_s": float(np.max(arr)),
    }, last_n


def _decode_ros_image_rgb(msg: Any) -> np.ndarray:
    h, w = int(msg.height), int(msg.width)
    enc = str(getattr(msg, "encoding", "rgb8")).lower()
    arr = np.frombuffer(msg.data, dtype=np.uint8).reshape(h, w, -1)
    if enc == "bgr8":
        return arr[:, :, ::-1].copy()
    return arr[:, :, :3].copy()


def _load_bag_rgb_for_snapshots(bag_path: Path, snap_rows: List[Dict[str, Any]]) -> Dict[str, np.ndarray]:
    import rosbag  # local ROS dependency, imported lazily only during live eval
    want_md5 = {str(r.get("image_md5", "")) for r in snap_rows if r.get("image_md5")}
    want_ts = [float(r["source_ts"]) for r in snap_rows if r.get("source_ts") is not None]
    found_by_md5: Dict[str, np.ndarray] = {}
    found_by_ts: Dict[int, np.ndarray] = {}
    ts_keys = {int(round(t * 1e6)) for t in want_ts}
    with rosbag.Bag(str(bag_path), "r") as bag:
        for _, msg, _ in bag.read_messages(topics=["/rgb_img"]):
            ts_us = int(round(float(msg.header.stamp.to_sec()) * 1e6))
            need_ts = ts_us in ts_keys
            if not need_ts and not want_md5:
                continue
            rgb = _decode_ros_image_rgb(msg)
            md5 = hashlib.md5(np.ascontiguousarray(rgb).tobytes()).hexdigest()
            if md5 in want_md5:
                found_by_md5[md5] = rgb
            if need_ts:
                found_by_ts[ts_us] = rgb
    out: Dict[str, np.ndarray] = {}
    for rec in snap_rows:
        key = str(rec["eviction_seq"])
        md5 = str(rec.get("image_md5", ""))
        if md5 and md5 in found_by_md5:
            out[key] = found_by_md5[md5]
        elif rec.get("source_ts") is not None:
            ts_us = int(round(float(rec["source_ts"]) * 1e6))
            if ts_us in found_by_ts:
                out[key] = found_by_ts[ts_us]
    return out


def _ssim_map_torch(a: Any, b: Any, window_size: int = 11) -> Any:
    import torch.nn.functional as F
    from utils.loss_utils import create_window
    ch = a.size(-3)
    win = create_window(window_size, ch).to(a.device).type_as(a)
    mu1 = F.conv2d(a, win, padding=window_size // 2, groups=ch)
    mu2 = F.conv2d(b, win, padding=window_size // 2, groups=ch)
    mu1_sq, mu2_sq, mu1_mu2 = mu1.pow(2), mu2.pow(2), mu1 * mu2
    s1 = F.conv2d(a * a, win, padding=window_size // 2, groups=ch) - mu1_sq
    s2 = F.conv2d(b * b, win, padding=window_size // 2, groups=ch) - mu2_sq
    s12 = F.conv2d(a * b, win, padding=window_size // 2, groups=ch) - mu1_mu2
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    smap = ((2 * mu1_mu2 + c1) * (2 * s12 + c2)) / ((mu1_sq + mu2_sq + c1) * (s1 + s2 + c2))
    return smap.mean(dim=1)[0]


def _load_terminal_checkpoint(run_dir: Path) -> Path:
    cands = sorted((run_dir / "terminal_checkpoint").glob("terminal_*.pth"))
    if not cands:
        raise SystemExit(f"no terminal_*.pth found under {run_dir / 'terminal_checkpoint'}")
    return cands[-1]


def _eval_fixed40_and_forgetting(
    arm: str,
    run_dir: Path,
    out_dir: Path,
    ckpt_path: Path,
    *,
    include_forgetting: bool = True,
) -> Tuple[Dict[str, Any], Dict[str, Any], int, int]:
    import torch
    from PIL import Image
    from gaussian_renderer import render
    from scene.cameras import Camera
    from scene.gaussian_model import GaussianModel
    from utils.gpu_laptop_emu import apply_vram_ceiling

    apply_vram_ceiling(6144.0, device=0)
    seq = SEQUENCES[ALL_EVAL_ARM_SPECS[arm]["seq"]]
    manifest = json.loads((seq["input_dir"] / "fixed40_eval_manifest.json").read_text(encoding="utf-8"))
    cameras = manifest["cameras"]
    boxes_by_ord: Dict[int, List[List[float]]] = {}
    if seq["eval_boxes"] is not None and Path(seq["eval_boxes"]).is_file():
        bp = json.loads(Path(seq["eval_boxes"]).read_text(encoding="utf-8"))
        boxes_by_ord = {int(r["fixed_ordinal"]): list(r.get("boxes", [])) for r in bp.get("rows", [])}
    lpips_fn = None
    try:
        import lpips
        lpips_fn = lpips.LPIPS(net="vgg").cuda().eval()
    except Exception:
        lpips_fn = None

    model_args, iteration = torch.load(str(ckpt_path), map_location="cuda", weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    opt_defaults = argparse.Namespace(
        iterations=30000, position_lr_init=1.6e-4, position_lr_final=1.6e-6,
        position_lr_delay_mult=0.01, position_lr_max_steps=30000,
        feature_lr=2.5e-3, opacity_lr=0.05, scaling_lr=5e-3, rotation_lr=1e-3,
        percent_dense=0.01, lambda_dssim=0.2, lambda_dist=0.0, lambda_normal=0.05,
        opacity_cull=0.05, densification_interval=100, opacity_reset_interval=3000,
        densify_from_iter=500, densify_until_iter=15000, densify_grad_threshold=2e-4,
        merge_pre_densify_stats=False, screen_prune_pre_densify_radii=False,
    )
    gaussians.restore(model_args, opt_defaults)
    n_gaussians = int(gaussians.get_xyz.shape[0])
    pipe = argparse.Namespace(convert_SHs_python=False, compute_cov3D_python=False, depth_ratio=0.0, debug=False)
    bg = torch.tensor([0.0, 0.0, 0.0], dtype=torch.float32, device="cuda")

    (out_dir / "panels").mkdir(parents=True, exist_ok=True)
    rows: List[Dict[str, Any]] = []
    sse_total = 0.0
    nel_total = 0
    reps = set(np.floor(np.linspace(0, len(cameras) - 1, 8) + 0.5).astype(int).tolist())
    with torch.no_grad():
        for idx, entry in enumerate(cameras):
            ordinal = int(entry["fixed_ordinal"])
            gt_u8 = np.load(seq["gt_dir"] / f"fixed_{ordinal:02d}.npy")
            gt = torch.from_numpy(gt_u8.astype(np.float32) / 255.0).permute(2, 0, 1).cuda()
            w2c = np.asarray(entry["w2c"], dtype=np.float32)
            cam = Camera(
                colmap_id=ordinal, R=w2c[:3, :3].T, T=w2c[:3, 3],
                FoVx=2.0 * math.atan(float(entry["width"]) / (2.0 * float(entry["fx"]))),
                FoVy=2.0 * math.atan(float(entry["height"]) / (2.0 * float(entry["fy"]))),
                image=gt.cpu(), gt_alpha_mask=None, image_name=f"fixed_{ordinal:02d}",
                uid=ordinal, data_device="cuda",
                intrinsics={
                    "fx": float(entry["fx"]),
                    "fy": float(entry["fy"]),
                    "cx": float(entry["cx"]),
                    "cy": float(entry["cy"]),
                    "width": int(entry["width"]),
                    "height": int(entry["height"]),
                },
            )
            pred = render(cam, gaussians, pipe, bg)["render"].detach().float().clamp(0.0, 1.0)
            diff = pred - gt
            sse = float((diff * diff).sum().item())
            nel = int(diff.numel())
            mse = sse / float(nel)
            psnr_val = (-10.0 * math.log10(mse)) if mse > 0 else float("inf")
            sse_total += sse
            nel_total += nel

            smap = _ssim_map_torch(pred[None], gt[None], window_size=11)
            ssim_full = float(smap.mean().item())
            lpips_val = (
                float(lpips_fn(pred[None] * 2.0 - 1.0, gt[None] * 2.0 - 1.0).item())
                if lpips_fn is not None else None
            )

            row: Dict[str, Any] = {
                "fixed_ordinal": ordinal,
                "frame_index": int(entry["frame_index"]),
                "record_index": int(entry["record_index"]),
                "bag_progress_sec": float(entry["bag_progress_sec"]),
                "psnr": psnr_val,
                "ssim": ssim_full,
                "lpips": lpips_val,
            }
            if seq["eval_boxes"] is not None:
                pred_hwc = pred.cpu().permute(1, 2, 0).numpy()
                gt_hwc = gt_u8.astype(np.float32) / 255.0
                row.update(
                    compute_box_metrics_np(
                        pred_hwc, gt_hwc, boxes_by_ord.get(ordinal, []), smap_hw=smap.cpu().numpy()
                    )
                )
            rows.append(row)

            if idx in reps:
                r_u8 = (pred.cpu().permute(1, 2, 0).numpy() * 255.0).round().astype(np.uint8)
                d_u8 = np.abs(gt_u8.astype(np.int16) - r_u8.astype(np.int16)).astype(np.uint8)
                h, w, _ = gt_u8.shape
                canvas = np.full((h, w * 3 + 12, 3), 255, dtype=np.uint8)
                canvas[:, :w] = gt_u8
                canvas[:, w + 6:2 * w + 6] = r_u8
                canvas[:, 2 * w + 12:] = d_u8
                Image.fromarray(canvas).save(out_dir / "panels" / f"rep_{idx:02d}_fixed_{ordinal:02d}.png")

    with (out_dir / "per_image.csv").open("w", newline="", encoding="utf-8") as fh:
        w_csv = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w_csv.writeheader()
        w_csv.writerows(rows)

    psnrs = [float(r["psnr"]) for r in rows]
    ssims = [float(r["ssim"]) for r in rows]
    lpipss = [float(r["lpips"]) for r in rows if r["lpips"] is not None]
    fixed40: Dict[str, Any] = {
        "n_frames": len(rows),
        "psnr_mean": float(np.mean(psnrs)),
        "psnr_median": float(np.median(psnrs)),
        "psnr_pooled": (-10.0 * math.log10(sse_total / max(nel_total, 1))),
        "ssim_mean": float(np.mean(ssims)),
        "ssim_median": float(np.median(ssims)),
        "lpips_mean": (float(np.mean(lpipss)) if lpipss else None),
        "lpips_median": (float(np.median(lpipss)) if lpipss else None),
    }
    if seq["eval_boxes"] is not None:
        out_p = [float(r["psnr_outside_box"]) for r in rows if r.get("psnr_outside_box") is not None]
        in_p = [float(r["psnr_inside_box"]) for r in rows if r.get("psnr_inside_box") is not None]
        bg_s = [float(r["strict_ssim"]) for r in rows if r.get("strict_ssim") is not None]
        fixed40["outside_box_psnr"] = _stats_1d(out_p)
        fixed40["inside_box_psnr"] = _stats_1d(in_p)
        fixed40["strict_bg_ssim"] = _stats_1d(bg_s)

    forgetting = {"status": "not_requested"}
    if include_forgetting:
        forgetting = _eval_forgetting_from_bag(
            run_dir, out_dir, seq["bag"], gaussians, pipe, bg, int(iteration),
            calib_yaml=seq.get("calib_yaml"),
        )
    return fixed40, forgetting, int(iteration), n_gaussians


def _load_calib_intrinsics(calib_yaml: Optional[Path]) -> Optional[Dict[str, float]]:
    if calib_yaml is None or not Path(calib_yaml).is_file():
        return None
    import yaml
    cfg = yaml.safe_load(Path(calib_yaml).read_text(encoding="utf-8")) or {}
    intr = cfg.get("intrinsics") or {}
    if not all(k in intr for k in ("fx", "fy", "cx", "cy", "width", "height")):
        return None
    return {k: float(intr[k]) for k in ("fx", "fy", "cx", "cy", "width", "height")}


def _eval_forgetting_from_bag(
    run_dir: Path,
    out_dir: Path,
    bag_path: Path,
    gaussians: Any,
    pipe: Any,
    bg: Any,
    iteration: int,
    calib_yaml: Optional[Path] = None,
) -> Dict[str, Any]:
    import torch
    from gaussian_renderer import render
    from scene.cameras import Camera

    base_intr = _load_calib_intrinsics(calib_yaml)
    snap_path = run_dir / "model" / "sched_b2_leave_snapshots.jsonl"
    if not snap_path.is_file():
        return {"status": "missing_leave_snapshots", "n_snapshots": 0}
    snap_rows = [json.loads(ln) for ln in snap_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not snap_rows:
        return {"status": "empty_leave_snapshots", "n_snapshots": 0}

    rgb_map = _load_bag_rgb_for_snapshots(bag_path, snap_rows)
    replay_counts: Dict[int, int] = {}
    hlog = run_dir / "history_replay_log.csv"
    if hlog.is_file():
        with hlog.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if str(r.get("replay", "")).lower() in ("true", "1"):
                    u = int(r["uid"])
                    replay_counts[u] = replay_counts.get(u, 0) + 1
    f_rows: List[Dict[str, Any]] = []
    missing = 0
    with torch.no_grad():
        for rec in snap_rows:
            img_u8 = rgb_map.get(str(rec["eviction_seq"]))
            if img_u8 is None:
                missing += 1
                continue
            h_img, w_img = int(img_u8.shape[0]), int(img_u8.shape[1])
            cam_intr = None
            if base_intr is not None and base_intr["width"] > 0 and base_intr["height"] > 0:
                sx = float(w_img) / base_intr["width"]
                sy = float(h_img) / base_intr["height"]
                cam_intr = {
                    "fx": base_intr["fx"] * sx,
                    "fy": base_intr["fy"] * sy,
                    "cx": base_intr["cx"] * sx,
                    "cy": base_intr["cy"] * sy,
                    "width": w_img,
                    "height": h_img,
                }
            gt = torch.from_numpy(img_u8).permute(2, 0, 1).float().div_(255.0).cuda()
            cam = Camera(
                colmap_id=0,
                R=np.asarray(rec["R"], dtype=np.float64),
                T=np.asarray(rec["T"], dtype=np.float64),
                FoVx=float(rec["FoVx"]),
                FoVy=float(rec["FoVy"]),
                image=gt.cpu(),
                gt_alpha_mask=None,
                image_name=str(rec.get("image_name", rec["uid"])),
                uid=int(rec["uid"]),
                data_device="cuda",
                intrinsics=cam_intr,
            )
            pred = render(cam, gaussians, pipe, bg)["render"].clamp(0.0, 1.0)
            mse_f = float(torch.mean((pred - gt) ** 2).item())
            psnr_f = 10.0 * math.log10(1.0 / max(mse_f, 1e-12))
            psnr_l = float(rec["psnr_leave"])
            uid = int(rec["uid"])
            f_rows.append({
                "eviction_seq": int(rec["eviction_seq"]),
                "uid": uid,
                "leave_iteration": int(rec["leave_iteration"]),
                "terminal_iteration": int(iteration),
                "replays_after_leave": int(replay_counts.get(uid, 0)),
                "psnr_leave": psnr_l,
                "psnr_final": psnr_f,
                "delta_forget_db": psnr_l - psnr_f,
            })
    if f_rows:
        with (out_dir / "forgetting_per_frame.csv").open("w", newline="", encoding="utf-8") as fh:
            w_f = csv.DictWriter(fh, fieldnames=list(f_rows[0].keys()))
            w_f.writeheader()
            w_f.writerows(f_rows)
    df_all = [r["delta_forget_db"] for r in f_rows]
    pf_all = [r["psnr_final"] for r in f_rows]
    pl_all = [r["psnr_leave"] for r in f_rows]
    return {
        "status": "ok",
        "n_snapshots_logged": len(snap_rows),
        "n_snapshots_evaluated": len(f_rows),
        "missing_bag_frames": missing,
        "delta_forget_db": _stats_1d(df_all),
        "psnr_leave_mean": (float(np.mean(pl_all)) if pl_all else None),
        "psnr_final_mean": (float(np.mean(pf_all)) if pf_all else None),
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="STAGE2-M3DGR endpoint evaluator")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--arm", required=True, choices=sorted(ALL_EVAL_ARM_SPECS))
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--max-gaussians", type=int, default=0)
    ap.add_argument("--baseline-iter-s", type=float, default=0.0)
    args = ap.parse_args(argv)

    t0 = time.time()
    run_dir = Path(args.run_dir).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (run_dir / "eval_stage2_m3dgr")
    out_dir.mkdir(parents=True, exist_ok=True)
    spec = ALL_EVAL_ARM_SPECS[args.arm]
    seq = SEQUENCES[spec["seq"]]

    ckpt_path = _load_terminal_checkpoint(run_dir)
    leaks = check_identity_leaks(run_dir, seq["input_dir"] / "identity_split.json")
    fixed40, forgetting, term_iter, n_gaussians = _eval_fixed40_and_forgetting(
        args.arm, run_dir, out_dir, ckpt_path
    )
    fps_sum, fps_last_n = parse_fps_and_terminal_n(run_dir)
    cred_sum = _jload(run_dir / "model" / "cred_d2_summary.json")
    cred_csv = summarize_cred_csv(run_dir / "cred_d2_log.csv")
    gpu_sum = _jload(run_dir / "gpu_telemetry_summary.json") or {}
    hist_sum = _jload(run_dir / "model" / "history_replay_summary.json") or {}
    loc_sum = eval_localization_tum(run_dir, D02_GT_TUM if spec["seq"] == "d02" else None)

    tcp = gpu_sum.get("torch_cuda_peaks_mib") or {}
    reserved = tcp.get("max_reserved_mib")
    cred_p95 = None if cred_sum is None else (cred_sum.get("latency") or {}).get("p95_ms")
    med_fps = fps_sum.get("median_iter_s")
    drop_frac = (
        (args.baseline_iter_s - float(med_fps)) / args.baseline_iter_s
        if args.baseline_iter_s > 0 and med_fps is not None else None
    )

    stops: List[str] = []
    if leaks["leaks_detected"] > 0:
        stops.append(f"leaks={leaks['leaks_detected']}")
    if reserved is not None and float(reserved) > RESERVED_CAP_MIB:
        stops.append(f"torch_reserved={reserved}MiB>{RESERVED_CAP_MIB}")
    if drop_frac is not None and drop_frac > 0.15:
        stops.append(f"iter_s_drop={drop_frac:.3f}>0.15")
    if spec["cred"] and (cred_p95 is None or float(cred_p95) > CRED_P95_CAP_MS):
        stops.append(f"cred_p95_ms={cred_p95}")
    if spec["dens"] and args.max_gaussians > 0 and n_gaussians > args.max_gaussians:
        stops.append(f"terminal_N={n_gaussians}>{args.max_gaussians}")
    raw_rmse = ((loc_sum.get("raw_odom") or {}).get("ate_trans_m") or {}).get("rmse")
    ref_rmse = ((loc_sum.get("refined") or {}).get("ate_trans_m") or {}).get("rmse")
    if raw_rmse and ref_rmse and float(raw_rmse) > 0 and float(ref_rmse) > 1.5 * float(raw_rmse):
        stops.append(f"ate_diverge={ref_rmse:.4f}>1.5*{raw_rmse:.4f}")

    summary = {
        "schema": "stage2-m3dgr-arm-summary-v1",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "arm": args.arm,
        "sequence": spec["seq"],
        "run_dir": str(run_dir),
        "checkpoint": str(ckpt_path),
        "terminal_iteration": term_iter,
        "terminal_N": n_gaussians,
        "fps_last_N": fps_last_n,
        "max_gaussians": args.max_gaussians if args.max_gaussians > 0 else None,
        "hard_stops": stops,
        "hard_stop_triggered": bool(stops),
        "leak_audit": leaks,
        "fixed40": fixed40,
        "forgetting": forgetting,
        "localization": loc_sum,
        "cred_d2_summary": cred_sum,
        "cred_d2_csv": cred_csv,
        "throughput": fps_sum,
        "iter_s_drop_frac": drop_frac,
        "gpu_telemetry": gpu_sum,
        "torch_cuda_peaks_mib": tcp,
        "sched_b2_adapter": hist_sum.get("sched_b2"),
        "eval_wall_sec": round(time.time() - t0, 3),
    }
    out_json = out_dir / "stage2_m3dgr_arm_summary.json"
    out_json.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "arm": args.arm, "hard_stops": stops, "leaks": leaks["leaks_detected"],
        "terminal_N": n_gaussians, "fixed40_psnr": fixed40["psnr_mean"],
        "eval_wall_sec": summary["eval_wall_sec"],
    }))
    return 3 if stops else 0


if __name__ == "__main__":
    raise SystemExit(main())
