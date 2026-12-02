#!/usr/bin/env python3
"""Post-stream convergence plateau probe (`10k` / `15k`) on admitted D02 B0 train views."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gaussian_renderer import render  # noqa: E402
from ros_bridge import compose_w2c, load_imu_lidar_extrinsic  # noqa: E402
from scene.cameras import Camera  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from scripts.stage2_m3dgr import eval_stage2_m3dgr  # noqa: E402
from utils.loss_utils import l1_loss, ssim  # noqa: E402
from utils.slam_health import apply_scale_clamp  # noqa: E402
from utils.traj_eval import load_tum  # noqa: E402

D02_BAG = ROOT / "output/stage_sota/dyn_v1/replay/run/derived_dynamic02.bag"
D02_INPUT = ROOT / "output/stage_sota/dyn_v1/input"
D02_GT_DIR = ROOT / "output/stage_sota/dyn_v1/final_eval/gt_export/gt"
D02_CALIB = ROOT / "output/stage_sota/dyn_v1/config/pinhole_m3dgr.yaml"
D02_FASTLIVO = ROOT / "output/stage_sota/dyn_v1/config/m3dgr_mid360.yaml"
D02_SPEC = {"seq": "d02", "sched": "b0", "cred": False, "feed_b": False, "dens": False, "pose": False}


def _quat_pos_to_w2c(pos: np.ndarray, q_xyzw: np.ndarray, T_cl: np.ndarray, T_il: np.ndarray) -> np.ndarray:
    x, y, z, w = [float(v) for v in q_xyzw]
    Rm = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ], dtype=np.float64)
    Twb = np.eye(4, dtype=np.float64)
    Twb[:3, :3], Twb[:3, 3] = Rm, pos
    return compose_w2c(T_cl, Twb, pose_chain="imu_fastlivo", T_imu_lidar=T_il)


def _load_bag_rgb_only(want_md5s: Set[str], max_ts: float) -> Dict[str, np.ndarray]:
    import rosbag
    rgb_by_md5: Dict[str, np.ndarray] = {}
    with rosbag.Bag(str(D02_BAG), "r") as bag:
        for _, msg, _ in bag.read_messages(topics=["/rgb_img"]):
            ts_sec = float(msg.header.stamp.to_sec())
            if ts_sec > max_ts + 0.5:
                break
            rgb = eval_stage2_m3dgr._decode_ros_image_rgb(msg)
            md5 = hashlib.md5(np.ascontiguousarray(rgb).tobytes()).hexdigest()
            if md5 in want_md5s and md5 not in rgb_by_md5:
                rgb_by_md5[md5] = rgb
                if len(rgb_by_md5) == len(want_md5s):
                    break
    if len(rgb_by_md5) != len(want_md5s):
        missing = sorted(want_md5s - set(rgb_by_md5.keys()))
        raise RuntimeError(f"missing {len(missing)} train RGB frames from bag: {missing[:5]}")
    return rgb_by_md5


def _assert_no_test_leak(lc_all: List[Dict[str, str]]) -> Tuple[List[Dict[str, str]], Dict[str, int]]:
    split_obj = json.loads((D02_INPUT / "identity_split.json").read_text(encoding="utf-8"))
    records = split_obj.get("records") or []
    if not records:
        raise RuntimeError("identity_split.json missing non-empty records")
    test_ts_us = {
        int(round(float(r["derived_header_sec"]) * 1e6))
        for r in records
        if r.get("split") == "test" and r.get("derived_header_sec") is not None
    }
    gt_files = sorted(D02_GT_DIR.glob("fixed_*.npy"))
    if len(gt_files) != 40:
        raise RuntimeError(f"expected 40 fixed40 gt files, found {len(gt_files)}")
    fixed40_md5s = {hashlib.md5(np.ascontiguousarray(np.load(p)).tobytes()).hexdigest() for p in gt_files}
    test_lc_md5s = {str(r["image_md5"]) for r in lc_all if r["split"] == "test" and r.get("image_md5")}
    lc_train = [r for r in lc_all if r["split"] == "train"]
    for r in lc_train:
        ts_us = int(round(float(r["header_ts"]) * 1e6))
        md5 = str(r["image_md5"])
        if ts_us in test_ts_us or md5 in fixed40_md5s or md5 in test_lc_md5s:
            raise ValueError(f"train frame leaked test/fixed40 identity: {r}")
    return lc_train, {
        "n_test_ts_us": len(test_ts_us),
        "n_fixed40_md5s": len(fixed40_md5s),
        "n_test_lc_md5s": len(test_lc_md5s),
        "leaks_checked": 0,
    }


def _reconstruct_train_cameras(arm_dir: Path) -> Tuple[List[Camera], Dict[str, Any]]:
    import torch
    lc_all = list(csv.DictReader((arm_dir / "model/frame_lifecycle.csv").open(encoding="utf-8")))
    lc_rows, leak_meta = _assert_no_test_leak(lc_all)
    manifest = json.loads((D02_INPUT / "fixed40_eval_manifest.json").read_text(encoding="utf-8"))
    c0 = manifest["cameras"][0]
    w_img, h_img = int(c0["width"]), int(c0["height"])
    T_cl = np.asarray(yaml.safe_load(D02_CALIB.read_text(encoding="utf-8"))["T_lidar_camera"], dtype=np.float64)
    T_il, _ = load_imu_lidar_extrinsic(fastlivo_config=str(D02_FASTLIVO))
    ts_odom, pos, quat = load_tum(str(arm_dir / "model/trajectory_raw_odom.tum"))
    tum_map = {round(float(t), 6): (p, q) for t, p, q in zip(ts_odom, pos, quat)}
    want_md5s = {str(r["image_md5"]) for r in lc_rows}
    max_ts = max(float(r["header_ts"]) for r in lc_rows)
    rgb_by_md5 = _load_bag_rgb_only(want_md5s, max_ts)
    cams: List[Camera] = []
    intr = {"fx": c0["fx"], "fy": c0["fy"], "cx": c0["cx"], "cy": c0["cy"], "width": w_img, "height": h_img}
    for r in lc_rows:
        md5 = str(r["image_md5"])
        th, to = round(float(r["header_ts"]), 6), round(float(r["odom_header_ts"]), 6)
        p, q = tum_map[th] if th in tum_map else tum_map[to]
        w2c = _quat_pos_to_w2c(p, q, T_cl, T_il)
        gt = torch.from_numpy(rgb_by_md5[md5]).permute(2, 0, 1).float().div_(255.0)
        cams.append(Camera(
            colmap_id=int(r["frame_uid"]), R=w2c[:3, :3].T.astype(np.float32), T=w2c[:3, 3].astype(np.float32),
            FoVx=2.0 * math.atan(w_img / (2.0 * float(c0["fx"]))), FoVy=2.0 * math.atan(h_img / (2.0 * float(c0["fy"]))),
            image=gt, gt_alpha_mask=None, image_name=f"frame_{int(r['frame_uid']):06d}",
            uid=int(r["frame_uid"]), data_device="cuda", intrinsics=intr,
        ))
    leak_meta["n_train_cams"] = len(cams)
    return cams, leak_meta


def _verify_zero_step_parity(gaussians: GaussianModel, cams: List[Camera], arm_dir: Path, pipe: Any, bg: Any) -> Dict[str, Any]:
    import torch
    fg = {int(r["uid"]): float(r["psnr_final"]) for r in csv.DictReader((arm_dir / "eval_stage2_m3dgr/forgetting_per_frame.csv").open(encoding="utf-8"))}
    diffs = []
    with torch.no_grad():
        for cam in cams:
            if int(cam.uid) not in fg:
                continue
            pred = render(cam, gaussians, pipe, bg)["render"].detach().float().clamp(0.0, 1.0)
            mse = float(torch.mean((pred - cam.original_image.cuda()) ** 2).item())
            psnr = 10.0 * math.log10(1.0 / max(mse, 1e-12))
            if not math.isfinite(psnr):
                raise RuntimeError(f"0-step parity non-finite psnr at uid={cam.uid}")
            diffs.append(abs(psnr - fg[int(cam.uid)]))
    if len(diffs) < 10:
        raise RuntimeError(f"0-step parity gate failed: too few matched frames ({len(diffs)})")
    mean_d, med_d, max_d = float(statistics.mean(diffs)), float(statistics.median(diffs)), float(max(diffs))
    if not (math.isfinite(mean_d) and math.isfinite(med_d)) or mean_d > 0.05 or med_d > 0.05:
        raise RuntimeError(f"0-step parity gate failed: mean={mean_d:.4f} med={med_d:.4f}")
    return {"checked": len(diffs), "mean_abs_diff_db": mean_d, "median_abs_diff_db": med_d, "max_abs_diff_db": max_d}


def _eval_ckpt_fixed40(arm_dir: Path, out_dir: Path, ckpt_path: Path) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    eval_stage2_m3dgr.ALL_EVAL_ARM_SPECS["d02_plateau_s1"] = D02_SPEC
    fixed40, _, it, n_g = eval_stage2_m3dgr._eval_fixed40_and_forgetting(
        "d02_plateau_s1", arm_dir, out_dir, ckpt_path, include_forgetting=False,
    )
    return {"iteration": int(it), "n_gaussians": int(n_g), "fixed40": fixed40}


def _opt_namespace() -> argparse.Namespace:
    return argparse.Namespace(
        iterations=30000, position_lr_init=1.6e-4, position_lr_final=1.6e-6,
        position_lr_delay_mult=0.01, position_lr_max_steps=30000,
        feature_lr=2.5e-3, opacity_lr=0.05, scaling_lr=5e-3, rotation_lr=1e-3,
        percent_dense=0.01, lambda_dssim=0.2, lambda_dist=0.0, lambda_normal=0.05,
        opacity_cull=0.05, densification_interval=280, opacity_reset_interval=4800,
        densify_from_iter=500, densify_until_iter=15000, densify_grad_threshold=2e-4,
        merge_pre_densify_stats=False, screen_prune_pre_densify_radii=False,
    )


def main(argv: Optional[List[str]] = None) -> int:
    import torch
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args(argv)
    arm_dir, out_dir = Path(args.arm_dir).resolve(), Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    ckpt0 = eval_stage2_m3dgr._load_terminal_checkpoint(arm_dir)
    cams, leak_meta = _reconstruct_train_cameras(arm_dir)
    print(f"[plateau] loaded {len(cams)} train cameras, leaks={leak_meta['leaks_checked']}", flush=True)
    model_args, iter_start = torch.load(str(ckpt0), map_location="cuda", weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _opt_namespace())
    pipe = argparse.Namespace(convert_SHs_python=False, compute_cov3D_python=False, depth_ratio=0.0, debug=False)
    bg = torch.tensor([0.0, 0.0, 0.0], dtype=torch.float32, device="cuda")
    parity = _verify_zero_step_parity(gaussians, cams, arm_dir, pipe, bg)
    print(f"[plateau] 0-step parity ok: {parity}", flush=True)
    stages = {"iter_start": _eval_ckpt_fixed40(arm_dir, out_dir / "eval_start", ckpt0)}
    print(f"[plateau] eval_start psnr={stages['iter_start']['fixed40']['psnr_mean']:.4f}", flush=True)
    rng = random.Random(1)
    t0 = time.monotonic()
    for it in range(int(iter_start) + 1, 15001):
        gaussians.update_learning_rate(it)
        if it % 1000 == 0:
            gaussians.oneupSHdegree()
        cam = rng.choice(cams)
        pkg = render(cam, gaussians, pipe, bg)
        img, gt = pkg["render"], cam.original_image.cuda()
        loss = 0.8 * l1_loss(img, gt) + 0.2 * (1.0 - ssim(img, gt))
        if it > 7000:
            loss = loss + 0.05 * (1.0 - (pkg["rend_normal"] * pkg["surf_normal"]).sum(dim=0)).mean()
        loss.backward()
        with torch.no_grad():
            gaussians.optimizer.step()
            gaussians.optimizer.zero_grad(set_to_none=True)
            apply_scale_clamp(gaussians, max_scale_m=0.25, zero_clamped_exp_avg=True)
        if it % 2000 == 0 or it == 15000:
            print(f"[plateau] iter={it} elapsed={time.monotonic() - t0:.1f}s", flush=True)
        if it in (10000, 15000):
            ck = out_dir / f"ckpt_{it}.pth"
            torch.save((gaussians.capture(), it), str(ck))
            stages[f"iter_{it}"] = _eval_ckpt_fixed40(arm_dir, out_dir / f"eval_{it}", ck)
    summary = {
        "schema": "diag-ceiling-r1-plateau-v1",
        "base_arm": f"{arm_dir.parent.name}/{arm_dir.name}",
        "continuation_mode": "rgb_only_fixed_surfel_b0",
        "arm_dir": str(arm_dir),
        "iter_start": int(iter_start),
        "wall_seconds": round(time.monotonic() - t0, 3),
        "leak_meta": leak_meta,
        "zero_step_parity": parity,
        "stages": stages,
    }
    (out_dir / "plateau_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"[plateau] done in {summary['wall_seconds']}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
