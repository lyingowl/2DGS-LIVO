#!/usr/bin/env python3
"""BACKEND-ZERO-R1 strict endpoint evaluator with explicit per-frontend bindings."""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.front_base_r1.evaluate_base import interpolate, unique_pose, umeyama_ate_with_lever  # noqa: E402
from scripts.front_zero_r2.evaluate_zero_r2 import load_frozen_cross_levers  # noqa: E402
from scripts.stage2_m3dgr import eval_stage2_m3dgr as s2  # noqa: E402
from utils.traj_eval import evaluate_trajectory  # noqa: E402

RESERVED_CAP_MIB = 4608.0
PID_VRAM_CAP_MIB = 6144.0
CRED_P95_CAP_MS = 20.0
NS_JOIN_TOL = 1000
OCC_ID_RE = re.compile(r"^[0-9a-fA-F]+:rgb:[0-9]+$")
D02_GT_TUM = s2.D02_GT_TUM
DYN_INPUT = ROOT / "output/stage_sota/dyn_v1/input"
FZERO_ROOT = ROOT / "output/graduation/backend_zero_r1"


def frontend_inputs(frontend: str) -> Dict[str, Path]:
    shared = {
        "calib_yaml": ROOT / "output/stage_sota/dyn_v1/config/pinhole_m3dgr.yaml",
        "fastlivo_config": ROOT / "output/stage_sota/dyn_v1/config/m3dgr_mid360.yaml",
        "gt_dir": ROOT / "output/stage_sota/dyn_v1/final_eval/gt_export/gt",
        "eval_boxes": ROOT / "output/stage_sota/dyn_v1/final_eval/eval_boxes/fixed40_eval_boxes.json",
    }
    if frontend == "f0":
        return {
            **shared,
            "bag": ROOT / "output/stage_sota/dyn_v1/replay/run/derived_dynamic02.bag",
            "bag_manifest": DYN_INPUT / "derived_bag_manifest.json",
            "identity_split": DYN_INPUT / "identity_split.json",
            "fixed40_manifest": DYN_INPUT / "fixed40_eval_manifest.json",
        }
    if frontend == "fzero":
        inp = FZERO_ROOT / "input_fzero"
        return {
            **shared,
            "bag": FZERO_ROOT / "derived_dynamic02_zero_r2.bag",
            "bag_manifest": inp / "derived_bag_manifest.json",
            "identity_split": inp / "identity_split.json",
            "fixed40_manifest": inp / "fixed40_eval_manifest.json",
        }
    raise ValueError(f"Unknown frontend: {frontend}")


def _extract_occ_record_idx(occ_id: Optional[str]) -> Optional[int]:
    if not occ_id or ":" not in occ_id:
        return None
    tail = occ_id.rsplit(":", 1)[-1]
    return int(tail) if tail.isdigit() else None


def _is_hex_md5(val: str) -> bool:
    if len(val) != 32:
        return False
    return all(c in "0123456789abcdefABCDEF" for c in val)


def _resolve_ns_row(
    ns: int, rows_ns: List[int], rows: List[Dict[str, Any]],
) -> Tuple[Optional[Dict[str, Any]], bool]:
    if not rows_ns:
        return None, False
    pos = bisect.bisect_left(rows_ns, ns - NS_JOIN_TOL)
    matches: List[Dict[str, Any]] = []
    while pos < len(rows_ns) and rows_ns[pos] <= ns + NS_JOIN_TOL:
        matches.append(rows[pos])
        pos += 1
    if len(matches) == 1:
        return matches[0], False
    if len(matches) > 1:
        return None, True
    return None, False


def _load_split_sets(split_path: Path) -> Dict[str, Any]:
    data = json.loads(split_path.read_text(encoding="utf-8"))
    train_idx, test_idx, train_md5, test_md5, f40 = set(), set(), set(), set(), set()
    ns_pairs: List[Tuple[int, Dict[str, Any]]] = []
    for r in data.get("records", []):
        idx = int(r["record_index"])
        ns = int(r.get("derived_header_ns") or r.get("source_ns") or 0)
        md5 = str(r.get("image_md5") or "")
        if ns > 0:
            ns_pairs.append((ns, r))
        if r.get("split") == "train":
            train_idx.add(idx)
            if md5:
                train_md5.add(md5)
        elif r.get("split") == "test":
            test_idx.add(idx)
            if md5:
                test_md5.add(md5)
            if r.get("fixed40"):
                f40.add(int(r["fixed_ordinal"]))
    ns_pairs.sort(key=lambda item: item[0])
    return {
        "has_md5": (data.get("schema") == "tmr-v2-identity-split-v1"),
        "train_idx": train_idx, "test_idx": test_idx,
        "rows_ns": [p[0] for p in ns_pairs], "rows": [p[1] for p in ns_pairs],
        "train_md5": train_md5, "test_md5": test_md5, "f40": f40,
    }


def _check_train_row(
    source: str, md5: str, hts_raw: Any, sp: Dict[str, Any], leaks: List[Dict[str, Any]], unresolved: List[Dict[str, Any]],
) -> None:
    if not _is_hex_md5(md5):
        unresolved.append({"source": source, "reason": "missing_or_invalid_md5", "md5": md5})
    elif sp["has_md5"] and (md5 not in sp["train_md5"] or md5 in sp["test_md5"]):
        target = leaks if md5 in sp["test_md5"] else unresolved
        target.append({"source": source, "reason": "md5_not_train", "md5": md5})
    try:
        ns = int(round(float(hts_raw) * 1e9))
        finite = math.isfinite(float(hts_raw)) and ns > 0
    except (TypeError, ValueError):
        finite, ns = False, 0
    if not finite:
        unresolved.append({"source": source, "reason": "missing_or_nonfinite_header_ts"})
        return
    row, ambig = _resolve_ns_row(ns, sp["rows_ns"], sp["rows"])
    if ambig:
        unresolved.append({"source": source, "reason": "ambiguous_header_ns", "ns": ns})
    elif row is None:
        unresolved.append({"source": source, "reason": "unknown_header_ts", "ns": ns})
    elif row.get("split") == "test":
        leaks.append({"source": source, "reason": "test_header_ns", "ns": ns})
    elif row.get("split") != "train":
        unresolved.append({"source": source, "reason": "non_train_header_ns", "ns": ns, "split": row.get("split")})
    elif sp["has_md5"] and md5 != str(row.get("image_md5") or ""):
        unresolved.append({"source": source, "reason": "md5_ts_mismatch", "md5": md5, "expected_md5": str(row.get("image_md5") or ""), "ns": ns})


def _audit_r4_events(
    r4_path: Path, sp: Dict[str, Any], checked: Dict[str, int],
    leaks: List[Dict[str, Any]], unresolved: List[Dict[str, Any]],
) -> None:
    occ_to_ns: Dict[str, int] = {}
    seen_occ, dup_occ = set(), set()
    r4_rows = [json.loads(ln) for ln in r4_path.open(encoding="utf-8") if ln.strip()]
    for ev in r4_rows:
        if ev.get("stage") != "rgb_received":
            continue
        checked["r4_rgb_recv_events"] += 1
        oid = str(ev.get("occurrence_id") or "")
        stime = ev.get("source_time")
        try:
            ns = int(round(float(stime) * 1e9)) if stime is not None else 0
            valid_ts = stime is not None and math.isfinite(float(stime)) and ns > 0
        except (TypeError, ValueError):
            ns, valid_ts = 0, False
        if not OCC_ID_RE.fullmatch(oid) or not valid_ts:
            unresolved.append({"source": "r4_rgb_received", "reason": "invalid_occ_or_source_time", "occ": ev.get("occurrence_id")})
            continue
        if oid in seen_occ:
            dup_occ.add(oid)
            occ_to_ns.pop(oid, None)
            unresolved.append({"source": "r4_rgb_received", "reason": "duplicate_occurrence_id", "occ": oid})
        else:
            seen_occ.add(oid)
            occ_to_ns[oid] = ns
    for ev in r4_rows:
        if ev.get("stage") != "optimizer_completed":
            continue
        checked["r4_optimizer_events"] += 1
        parts = list(ev.get("participant_occurrence_ids") or [])
        ids = [ev.get("occurrence_id"), *parts] if parts else [ev.get("occurrence_id"), None]
        for raw_occ in ids:
            occ = str(raw_occ) if raw_occ is not None else ""
            if not occ or not OCC_ID_RE.fullmatch(occ):
                unresolved.append({"source": "r4_optimizer_completed", "reason": "invalid_occ_format", "occ": raw_occ})
            elif occ in dup_occ:
                unresolved.append({"source": "r4_optimizer_completed", "reason": "duplicate_occ_id", "occ": raw_occ})
            elif occ not in occ_to_ns:
                unresolved.append({"source": "r4_optimizer_completed", "reason": "missing_or_unreceived_occ", "occ": raw_occ})
            else:
                row, ambig = _resolve_ns_row(occ_to_ns[occ], sp["rows_ns"], sp["rows"])
                if ambig:
                    unresolved.append({"source": "r4_optimizer_completed", "reason": "ambiguous_occ_source_ns", "occ": raw_occ, "ns": occ_to_ns[occ]})
                elif row is None:
                    unresolved.append({"source": "r4_optimizer_completed", "reason": "unknown_occ_source_ns", "occ": raw_occ, "ns": occ_to_ns[occ]})
                elif row.get("split") == "test":
                    leaks.append({"source": "r4_optimizer_completed", "occ": raw_occ, "ns": occ_to_ns[occ]})
                elif row.get("split") != "train":
                    unresolved.append({"source": "r4_optimizer_completed", "reason": "non_train_occ_source_ns", "occ": raw_occ, "ns": occ_to_ns[occ], "split": row.get("split")})


def check_strict_identity_leaks(run_dir: Path, split_path: Path) -> Dict[str, Any]:
    """Fail-closed leak & completeness audit requiring exact resolution of every train record."""
    sp = _load_split_sets(split_path)
    leaks: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, Any]] = []
    checked = {"frame_lifecycle_rows": 0, "probe_frame_lines": 0, "r4_optimizer_events": 0, "r4_rgb_recv_events": 0}
    sync_deltas, train_rows, recv_times, lidar_bound, untimed_probe = [], 0, [], 0, 0

    fl_path = run_dir / "model/frame_lifecycle.csv"
    if fl_path.is_file():
        with fl_path.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                checked["frame_lifecycle_rows"] += 1
                sd_raw = r.get("sync_delta_sec")
                if sd_raw not in (None, "") and math.isfinite(float(sd_raw)):
                    sync_deltas.append(abs(float(sd_raw)))
                if str(r.get("split", "")).lower() == "train":
                    train_rows += 1
                    _check_train_row("frame_lifecycle", str(r.get("image_md5") or ""), r.get("header_ts"), sp, leaks, unresolved)

    probe_path = run_dir / "frame_identity_probe.jsonl"
    if probe_path.is_file():
        with probe_path.open(encoding="utf-8") as fh:
            for ln in fh:
                if not ln.strip():
                    continue
                ev = json.loads(ln)
                rts = ev.get("recv_ts")
                try:
                    rts_f = float(rts) if rts is not None else math.nan
                except (TypeError, ValueError):
                    rts_f = math.nan
                if rts is not None and math.isfinite(rts_f):
                    recv_times.append(rts_f)
                elif ev.get("event") in ("frame", "drop"):
                    untimed_probe += 1
                if ev.get("event") != "frame":
                    continue
                checked["probe_frame_lines"] += 1
                if ev.get("lidar_depth_bound"):
                    lidar_bound += 1
                if str(ev.get("split", "")).lower() == "train":
                    _check_train_row("probe", str(ev.get("image_md5") or ""), ev.get("header_ts"), sp, leaks, unresolved)

    r4_path = run_dir / "r4/events.jsonl"
    if r4_path.is_file():
        _audit_r4_events(r4_path, sp, checked, leaks, unresolved)

    recv_mono = len(recv_times) >= 2 and all(b >= a for a, b in zip(recv_times, recv_times[1:]))
    recv_span = (recv_times[-1] - recv_times[0]) if len(recv_times) >= 2 else None
    complete = all(checked[k] > 0 for k in ("frame_lifecycle_rows", "probe_frame_lines", "r4_optimizer_events")) and len(sp["f40"]) == 40
    if leaks:
        status = "leaked"
    elif unresolved:
        status = "unresolved_identities"
    elif not complete:
        status = "incomplete_logs"
    else:
        status = "clean"
    return {
        "schema": "backend-zero-r1-leak-audit-v4",
        "status": status, "complete_logs": complete,
        "fixed40_in_test_count": len(sp["f40"]), "test_identities_count": len(sp["test_idx"]),
        "leaks_detected": len(leaks), "unresolved_count": len(unresolved),
        "sample_leaks": leaks[:10], "sample_unresolved": unresolved[:10],
        "checked": checked, "train_lifecycle_rows": train_rows,
        "lidar_depth_bound_rate": (float(lidar_bound) / float(checked["probe_frame_lines"])) if checked["probe_frame_lines"] else None,
        "sync_delta_count": len(sync_deltas),
        "max_abs_sync_delta_sec": (max(sync_deltas) if sync_deltas else None),
        "recv_monotonic": recv_mono, "recv_span_sec": recv_span,
        "untimed_probe_events": untimed_probe,
    }


def _eval_fixed40_explicit(
    inp: Dict[str, Path], out_dir: Path, ckpt_path: Path,
) -> Tuple[Dict[str, Any], Any, Any, Any, int, int]:
    import torch
    from PIL import Image
    from gaussian_renderer import render
    from scene.cameras import Camera
    from scene.gaussian_model import GaussianModel
    from utils.gpu_laptop_emu import apply_vram_ceiling

    apply_vram_ceiling(PID_VRAM_CAP_MIB, device=0)
    manifest = json.loads(inp["fixed40_manifest"].read_text(encoding="utf-8"))
    cameras = manifest["cameras"]
    bp = json.loads(inp["eval_boxes"].read_text(encoding="utf-8"))
    boxes_by_ord = {int(r["fixed_ordinal"]): list(r.get("boxes", [])) for r in bp.get("rows", [])}
    import lpips
    lpips_fn = lpips.LPIPS(net="vgg").cuda().eval()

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
    sse_total, nel_total = 0.0, 0
    reps = set(np.floor(np.linspace(0, len(cameras) - 1, 8) + 0.5).astype(int).tolist())
    with torch.no_grad():
        for idx, entry in enumerate(cameras):
            ordinal = int(entry["fixed_ordinal"])
            gt_u8 = np.load(inp["gt_dir"] / f"fixed_{ordinal:02d}.npy")
            gt = torch.from_numpy(gt_u8.astype(np.float32) / 255.0).permute(2, 0, 1).cuda()
            w2c = np.asarray(entry["w2c"], dtype=np.float32)
            cam = Camera(
                colmap_id=ordinal, R=w2c[:3, :3].T, T=w2c[:3, 3],
                FoVx=2.0 * math.atan(float(entry["width"]) / (2.0 * float(entry["fx"]))),
                FoVy=2.0 * math.atan(float(entry["height"]) / (2.0 * float(entry["fy"]))),
                image=gt.cpu(), gt_alpha_mask=None, image_name=f"fixed_{ordinal:02d}",
                uid=ordinal, data_device="cuda",
                intrinsics={k: (int(entry[k]) if k in ("width", "height") else float(entry[k]))
                            for k in ("fx", "fy", "cx", "cy", "width", "height")},
            )
            pred = render(cam, gaussians, pipe, bg)["render"].detach().float().clamp(0.0, 1.0)
            diff = pred - gt
            sse, nel = float((diff * diff).sum().item()), int(diff.numel())
            sse_total += sse
            nel_total += nel
            smap = s2._ssim_map_torch(pred[None], gt[None], window_size=11)
            row = {
                "fixed_ordinal": ordinal, "frame_index": int(entry["frame_index"]),
                "record_index": int(entry["record_index"]),
                "bag_progress_sec": float(entry["bag_progress_sec"]),
                "psnr": (-10.0 * math.log10(sse / nel)) if sse > 0 else float("inf"),
                "ssim": float(smap.mean().item()),
                "lpips": float(lpips_fn(pred[None] * 2.0 - 1.0, gt[None] * 2.0 - 1.0).item()),
            }
            row.update(s2.compute_box_metrics_np(pred.cpu().permute(1, 2, 0).numpy(), gt_u8.astype(np.float32) / 255.0,
                                                 boxes_by_ord.get(ordinal, []), smap_hw=smap.cpu().numpy()))
            rows.append(row)
            if idx in reps:
                r_u8 = (pred.cpu().permute(1, 2, 0).numpy() * 255.0).round().astype(np.uint8)
                d_u8 = np.abs(gt_u8.astype(np.int16) - r_u8.astype(np.int16)).astype(np.uint8)
                h, w, _ = gt_u8.shape
                canvas = np.full((h, w * 3 + 12, 3), 255, dtype=np.uint8)
                canvas[:, :w], canvas[:, w + 6:2 * w + 6], canvas[:, 2 * w + 12:] = gt_u8, r_u8, d_u8
                Image.fromarray(canvas).save(out_dir / "panels" / f"rep_{idx:02d}_fixed_{ordinal:02d}.png")

    with (out_dir / "per_image.csv").open("w", newline="", encoding="utf-8") as fh:
        w_csv = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w_csv.writeheader()
        w_csv.writerows(rows)
    all_fin = all(math.isfinite(float(r[k])) for r in rows for k in ("psnr", "ssim", "lpips"))
    ords_ok = len(rows) == 40 and {int(r["fixed_ordinal"]) for r in rows} == set(range(40))
    fixed40 = {
        "n_frames": len(rows), "ordinals_complete": ords_ok, "all_finite": all_fin,
        "psnr_mean": float(np.mean([r["psnr"] for r in rows])),
        "psnr_median": float(np.median([r["psnr"] for r in rows])),
        "psnr_pooled": (-10.0 * math.log10(sse_total / max(nel_total, 1))),
        "ssim_mean": float(np.mean([r["ssim"] for r in rows])),
        "ssim_median": float(np.median([r["ssim"] for r in rows])),
        "lpips_mean": float(np.mean([r["lpips"] for r in rows])),
        "lpips_median": float(np.median([r["lpips"] for r in rows])),
        "outside_box_psnr": s2._stats_1d([float(r["psnr_outside_box"]) for r in rows if r.get("psnr_outside_box") is not None]),
        "inside_box_psnr": s2._stats_1d([float(r["psnr_inside_box"]) for r in rows if r.get("psnr_inside_box") is not None]),
        "strict_bg_ssim": s2._stats_1d([float(r["strict_ssim"]) for r in rows if r.get("strict_ssim") is not None]),
    }
    return fixed40, gaussians, pipe, bg, int(iteration), n_gaussians


def _eval_forgetting_strict_md5(
    run_dir: Path, out_dir: Path, bag_path: Path, calib_yaml: Path, gaussians: Any, pipe: Any, bg: Any, iteration: int,
) -> Dict[str, Any]:
    import rosbag
    import torch
    from gaussian_renderer import render
    from scene.cameras import Camera

    base_intr = s2._load_calib_intrinsics(calib_yaml)
    snap_path = run_dir / "model/sched_b2_leave_snapshots.jsonl"
    snap_rows = [json.loads(ln) for ln in snap_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    want_md5 = {str(r.get("image_md5", "")) for r in snap_rows if r.get("image_md5")}
    rgb_by_md5: Dict[str, np.ndarray] = {}
    with rosbag.Bag(str(bag_path), "r") as bag:
        for _, msg, _ in bag.read_messages(topics=["/rgb_img"]):
            rgb = s2._decode_ros_image_rgb(msg)
            md5 = hashlib.md5(np.ascontiguousarray(rgb).tobytes()).hexdigest()
            if md5 in want_md5:
                rgb_by_md5[md5] = rgb

    replay_iters: Dict[int, List[int]] = {}
    with (run_dir / "history_replay_log.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if str(r.get("replay", "")).lower() in ("true", "1"):
                replay_iters.setdefault(int(r["uid"]), []).append(int(r["iteration"]))

    f_rows, missing = [], 0
    with torch.no_grad():
        for rec in snap_rows:
            img_u8 = rgb_by_md5.get(str(rec.get("image_md5", "")))
            if img_u8 is None:
                missing += 1
                continue
            h_img, w_img = int(img_u8.shape[0]), int(img_u8.shape[1])
            sx, sy = float(w_img) / base_intr["width"], float(h_img) / base_intr["height"]
            intr = {"fx": base_intr["fx"]*sx, "fy": base_intr["fy"]*sy, "cx": base_intr["cx"]*sx, "cy": base_intr["cy"]*sy, "width": w_img, "height": h_img}
            gt = torch.from_numpy(img_u8).permute(2, 0, 1).float().div_(255.0).cuda()
            cam = Camera(
                colmap_id=0, R=np.asarray(rec["R"], dtype=np.float64), T=np.asarray(rec["T"], dtype=np.float64),
                FoVx=float(rec["FoVx"]), FoVy=float(rec["FoVy"]), image=gt.cpu(), gt_alpha_mask=None,
                image_name=str(rec["uid"]), uid=int(rec["uid"]), data_device="cuda", intrinsics=intr,
            )
            pred = render(cam, gaussians, pipe, bg)["render"].clamp(0.0, 1.0)
            mse_f = float(torch.mean((pred - gt) ** 2).item())
            psnr_f = 10.0 * math.log10(1.0 / max(mse_f, 1e-12))
            psnr_l = float(rec["psnr_leave"])
            uid, leave_it = int(rec["uid"]), int(rec["leave_iteration"])
            n_post = sum(1 for it in replay_iters.get(uid, ()) if it > leave_it)
            f_rows.append({
                "eviction_seq": int(rec["eviction_seq"]), "uid": uid,
                "leave_iteration": leave_it, "terminal_iteration": int(iteration),
                "replays_after_leave": n_post, "psnr_leave": psnr_l,
                "psnr_final": psnr_f, "delta_forget_db": psnr_l - psnr_f,
            })
    if f_rows:
        with (out_dir / "forgetting_per_frame.csv").open("w", newline="", encoding="utf-8") as fh:
            w_f = csv.DictWriter(fh, fieldnames=list(f_rows[0].keys()))
            w_f.writeheader()
            w_f.writerows(f_rows)
    zero_rep = sum(1 for r in f_rows if int(r["replays_after_leave"]) == 0)
    return {
        "status": "ok" if (missing == 0 and len(f_rows) == len(snap_rows) and len(f_rows) > 0) else "incomplete",
        "n_snapshots_logged": len(snap_rows), "n_snapshots_evaluated": len(f_rows), "missing_bag_frames": missing,
        "zero_replay_count": zero_rep,
        "zero_replay_rate": (float(zero_rep) / float(len(f_rows))) if f_rows else None,
        "delta_forget_db": s2._stats_1d([r["delta_forget_db"] for r in f_rows]),
        "psnr_leave_mean": float(np.mean([r["psnr_leave"] for r in f_rows])) if f_rows else None,
        "psnr_final_mean": float(np.mean([r["psnr_final"] for r in f_rows])) if f_rows else None,
    }


def _eval_localization_with_lever(run_dir: Path) -> Dict[str, Any]:
    raw_tum = run_dir / "model/trajectory_raw_odom.tum"
    ref_tum = run_dir / "model/trajectory_refined.tum"
    zero_writeback = raw_tum.is_file() and ref_tum.is_file() and raw_tum.read_bytes() == ref_tum.read_bytes()
    rpe1 = evaluate_trajectory(str(raw_tum), str(D02_GT_TUM), max_dt=0.02, rpe_delta_sec=1.0)
    rpe2 = evaluate_trajectory(str(raw_tum), str(D02_GT_TUM), max_dt=0.02, rpe_delta_sec=2.0)

    gt = unique_pose(np.loadtxt(D02_GT_TUM))
    tr = unique_pose(np.loadtxt(raw_tum))
    valid = (tr[:, 0] >= gt[0, 0]) & (tr[:, 0] <= gt[-1, 0])
    times = tr[valid, 0]
    p_gt, _ = interpolate(gt, times)
    xyz, rot = tr[valid, 1:4], Rotation.from_quat(tr[valid, 4:8])
    lever = load_frozen_cross_levers()["Dynamic02"]
    return {
        "zero_writeback_raw_eq_refined": zero_writeback,
        "ate_raw_rmse_cm": float(rpe1["ate_trans_m"]["rmse"]) * 100.0,
        "ate_raw_mean_cm": float(rpe1["ate_trans_m"]["mean"]) * 100.0,
        "ate_lever_kf_cm": float(umeyama_ate_with_lever(xyz, rot, p_gt, lever)),
        "ate_lever_matches_kf": int(len(times)),
        "rpe1_pairs": rpe1["rpe_trans_m"]["pairs"],
        "rpe1_trans_rmse_m": rpe1["rpe_trans_m"]["rmse"],
        "rpe1_rot_rmse_deg": rpe1["rpe_rot_deg"]["rmse"],
        "rpe2_pairs": rpe2["rpe_trans_m"]["pairs"],
        "rpe2_trans_rmse_m": rpe2["rpe_trans_m"]["rmse"],
        "rpe2_rot_rmse_deg": rpe2["rpe_rot_deg"]["rmse"],
    }


def _peak_n_from_fps(fps_path: Path) -> Optional[int]:
    if not fps_path.is_file():
        return None
    pts = [int(float(r["points"])) for r in csv.DictReader(fps_path.open(encoding="utf-8")) if r.get("points")]
    return max(pts) if pts else None


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="BACKEND-ZERO-R1 strict endpoint evaluator")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--frontend", required=True, choices=("f0", "fzero"))
    ap.add_argument("--kind", required=True, choices=("b0", "bdg"))
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--max-gaussians", type=int, default=0)
    ap.add_argument("--baseline-iter-s", type=float, default=0.0)
    args = ap.parse_args(argv)

    t0 = time.time()
    run_dir = Path(args.run_dir).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (run_dir / "eval_backend_zero_r1")
    out_dir.mkdir(parents=True, exist_ok=True)
    inp = frontend_inputs(args.frontend)

    leaks = check_strict_identity_leaks(run_dir, inp["identity_split"])
    ckpt = s2._load_terminal_checkpoint(run_dir)
    fixed40, gaussians, pipe, bg, term_iter, term_n = _eval_fixed40_explicit(inp, out_dir, ckpt)
    forgetting = _eval_forgetting_strict_md5(run_dir, out_dir, inp["bag"], inp["calib_yaml"], gaussians, pipe, bg, term_iter)
    fps_sum, fps_last_n = s2.parse_fps_and_terminal_n(run_dir)
    peak_n = _peak_n_from_fps(run_dir / "model/fps_log.csv")
    cred_sum = s2._jload(run_dir / "model/cred_d2_summary.json")
    cred_csv = s2.summarize_cred_csv(run_dir / "cred_d2_log.csv")
    gpu_sum = s2._jload(run_dir / "gpu_telemetry_summary.json") or {}
    pid_gpu = s2._jload(run_dir / "pid_gpu_telemetry.json") or {}
    hist_sum = s2._jload(run_dir / "model/history_replay_summary.json") or {}
    loc_sum = _eval_localization_with_lever(run_dir)

    tcp = gpu_sum.get("torch_cuda_peaks_mib") or {}
    reserved, pid_peak = tcp.get("max_reserved_mib"), pid_gpu.get("per_pid_peak_vram_mib")
    med_fps = fps_sum.get("median_iter_s")
    drop_frac = ((args.baseline_iter_s - float(med_fps)) / args.baseline_iter_s) if (args.baseline_iter_s > 0 and med_fps) else None

    stops: List[str] = []
    if leaks["status"] != "clean":
        stops.append(f"leak_status={leaks['status']}")
    if not leaks["recv_monotonic"] or leaks["untimed_probe_events"] > 0 or leaks["recv_span_sec"] is None or leaks["recv_span_sec"] <= 135.0:
        stops.append(f"recv_gate_failed(mono={leaks['recv_monotonic']},untimed={leaks['untimed_probe_events']},span={leaks['recv_span_sec']})")
    if not fixed40["ordinals_complete"] or not fixed40["all_finite"]:
        stops.append("fixed40_incomplete_or_nonfinite")
    if not loc_sum["zero_writeback_raw_eq_refined"]:
        stops.append("pose_writeback_detected")
    if forgetting["status"] != "ok":
        stops.append(f"forgetting_status={forgetting['status']}")
    if reserved is None or float(reserved) > RESERVED_CAP_MIB:
        stops.append(f"torch_reserved={reserved}")
    if pid_peak is None or float(pid_peak) > PID_VRAM_CAP_MIB:
        stops.append(f"per_pid_vram={pid_peak}")
    if args.frontend == "fzero":
        if (leaks["sync_delta_count"] != leaks["checked"]["frame_lifecycle_rows"]
                or leaks["max_abs_sync_delta_sec"] is None or float(leaks["max_abs_sync_delta_sec"]) != 0.0):
            stops.append(f"fzero_sync_delta={leaks['max_abs_sync_delta_sec']}")
    if args.kind == "bdg" and args.max_gaussians > 0 and term_n > args.max_gaussians:
        stops.append(f"terminal_N={term_n}>{args.max_gaussians}")

    summary = {
        "schema": "backend-zero-r1-arm-summary-v2",
        "frontend": args.frontend, "kind": args.kind, "run_dir": str(run_dir), "bag_path": str(inp["bag"]),
        "checkpoint": str(ckpt), "terminal_iteration": term_iter, "terminal_N": term_n,
        "peak_N_from_fps": peak_n, "fps_last_N": fps_last_n,
        "max_gaussians": args.max_gaussians if args.max_gaussians > 0 else None,
        "hard_stops": stops, "hard_stop_triggered": bool(stops),
        "leak_audit": leaks, "fixed40": fixed40, "forgetting": forgetting, "localization": loc_sum,
        "cred_d2_summary": cred_sum, "cred_d2_csv": cred_csv, "throughput": fps_sum,
        "iter_s_drop_frac": drop_frac, "gpu_telemetry": gpu_sum, "pid_gpu_telemetry": pid_gpu,
        "sched_b2_adapter": hist_sum.get("sched_b2"), "eval_wall_sec": round(time.time() - t0, 3),
    }
    (out_dir / "backend_zero_r1_arm_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"frontend": args.frontend, "kind": args.kind, "hard_stops": stops, "terminal_N": term_n, "psnr": round(fixed40["psnr_mean"], 4)}))
    return 3 if stops else 0


if __name__ == "__main__":
    raise SystemExit(main())
