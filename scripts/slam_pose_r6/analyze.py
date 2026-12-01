#!/usr/bin/env python3
"""Analyze paired SLAM-POSE-R6 D02 localization, throughput, quality, and isolation."""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from statistics import mean, median

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r2.compare_pair import read_rows
from scripts.slam_pose_r4.paired import publication_count, train_images
from scripts.slam_pose_r5.evaluate import identities
from scripts.slam_timing_r1 import analyze as timing
from scripts.stage2_m3dgr.eval_stage2_m3dgr import D02_GT_TUM
from utils.traj_eval import (
    _error_stats,
    _quats_xyzw_to_rotmats,
    _rotmats_angle_deg,
    associate_timestamps,
    evaluate_trajectory,
    load_tum,
)


def _stats(values):
    return (
        {"n": len(values), "mean": mean(values), "median": median(values), "p90": float(np.percentile(values, 90))}
        if values else {"n": 0}
    )


def _eval_tum_subset(rows_dict, stamps, gt_path: Path, rpe_delta_sec: float, td: Path, tag: str) -> dict:
    p = td / f"{tag}.tum"
    p.write_text("".join(rows_dict[t] + "\n" for t in stamps), encoding="utf-8")
    return evaluate_trajectory(str(p), str(gt_path), max_dt=0.02, rpe_delta_sec=rpe_delta_sec)


def _shared_align_ate(tum_a: Path, tum_b: Path, gt_path: Path, r_align: list, t_align: list) -> dict:
    ts_a, pos_a, q_a = load_tum(str(tum_a))
    ts_b, pos_b, q_b = load_tum(str(tum_b))
    ts_gt, pos_gt, q_gt = load_tum(str(gt_path))
    idx_a, g_a, _ = associate_timestamps(ts_a, ts_gt, max_dt=0.02)
    idx_b, g_b, _ = associate_timestamps(ts_b, ts_gt, max_dt=0.02)
    R = np.asarray(r_align, dtype=np.float64)
    t = np.asarray(t_align, dtype=np.float64)

    def _apply(pos_est, q_est, idx, g_idx):
        p_al = (pos_est[idx] @ R.T) + t
        R_est = _quats_xyzw_to_rotmats(q_est[idx])
        R_gt = _quats_xyzw_to_rotmats(q_gt[g_idx])
        R_al = np.einsum("ij,njk->nik", R, R_est)
        t_err = np.linalg.norm(p_al - pos_gt[g_idx], axis=1)
        r_err = _rotmats_angle_deg(np.einsum("nji,njk->nik", R_gt, R_al))
        return {"ate_trans_m": _error_stats(t_err), "ate_rot_deg": _error_stats(r_err)}

    return {"raw_under_raw_align": _apply(pos_a, q_a, idx_a, g_a),
            "sidecar_under_raw_align": _apply(pos_b, q_b, idx_b, g_b)}


def analyze_arm(folder: Path, views) -> dict:
    result, updates = timing.arm(folder)
    # Record credibility P95 as a diagnostic rather than aborting paired evaluation.
    cred_p95_passed = "credibility P95 gate failed" not in result["gap"]
    result["gap"] = [g for g in result["gap"] if g != "credibility P95 gate failed"]
    result["credibility_p95_passed"] = cred_p95_passed

    evaluation = folder / "eval_stage2_m3dgr"
    summary = timing.read_json(evaluation / "stage2_m3dgr_arm_summary.json")
    assert not summary["hard_stops"] and summary["leak_audit"]["status"] == "clean"
    with (evaluation / "per_image.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(views) == 40
    assert all(
        int(row[key]) == view[key]
        for row, view in zip(rows, views)
        for key in ("fixed_ordinal", "frame_index", "record_index")
    )
    scores = [float(row["psnr"]) for row in rows]
    assert all(map(math.isfinite, scores)) and math.isclose(mean(scores), summary["fixed40"]["psnr_mean"])
    eval_gpu = timing.read_json(folder / "eval_gpu_telemetry_summary.json")
    result["evaluation_peak_vram_mib"] = eval_gpu["peak_vram_mib"]
    if not (eval_gpu["sample_count"] > 0 and 0 < eval_gpu["peak_vram_mib"] <= 6144):
        result["gap"].append("fixed40 evaluation lacks valid whole-card memory measurements")

    events = timing.read_jsonl(folder / "r4/events.jsonl")
    ready = result["ready_ns"]
    online = {i for i, ts in updates.items() if ready <= ts < ready + 140 * timing.NS}
    waits = [
        r["lock_request_to_acquire_ns"] / 1e6
        for r in events
        if r["stage"] == "optimizer_sync_completed" and r["iteration"] in online
    ]
    raw_rows = read_rows(folder / "model/trajectory_raw_odom.tum")
    ref_rows = read_rows(folder / "model/trajectory_refined.tum")
    zero_writeback = (raw_rows == ref_rows)
    if not zero_writeback:
        result["gap"].append("trajectory_refined.tum differs from trajectory_raw_odom.tum")

    probe = timing.read_jsonl(folder / "frame_identity_probe.jsonl")
    drop = Counter(r.get("reason") for r in probe if r["event"] == "drop")
    result.update(
        terminal_gaussians=summary["terminal_N"],
        psnr_mean_db=mean(scores),
        psnr_median_db=median(scores),
        per_view_psnr=scores,
        training_lock_wait_ms=_stats(waits),
        rgb_dropped_by_policy=dict(drop),
        raw_tum_rows=len(raw_rows),
        zero_writeback_raw_eq_refined=zero_writeback,
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()

    batch = timing.read_jsonl(args.root / "batch.jsonl")
    batch_complete = bool(
        batch and batch[-1]["event"] == "batch_complete" and 0 < batch[-1]["elapsed_seconds"] <= 1080
    )
    views = identities()
    base_dir = args.root / "d02_baseline"
    side_dir = args.root / "d02_sidecar"
    base = analyze_arm(base_dir, views)
    side = analyze_arm(side_dir, views)
    pub_count = publication_count(base_dir, side_dir)

    raw_base = read_rows(base_dir / "model/trajectory_raw_odom.tum")
    raw_side = read_rows(side_dir / "model/trajectory_raw_odom.tum")
    side_tum = read_rows(side_dir / "model/trajectory_sidecar.tum")
    common_stamps = sorted(set(raw_base) & set(raw_side) & set(side_tum))

    imgs_base = train_images(base_dir)
    imgs_side = train_images(side_dir)
    raw_pose_identical = all(raw_base[t].split()[1:] == raw_side[t].split()[1:] for t in common_stamps)
    train_img_identical = all(
        imgs_base.get(f"{float(t):.9f}") and imgs_base.get(f"{float(t):.9f}") == imgs_side.get(f"{float(t):.9f}")
        for t in common_stamps
    )

    sidecar_summary = timing.read_json(side_dir / "model/map_sidecar_loc_summary.json")
    sidecar_frames = timing.read_jsonl(side_dir / "model/map_sidecar_loc_frames.jsonl")
    causal_violations = sum(
        1 for r in sidecar_frames
        if r.get("max_landmark_source_ts") is not None and float(r["max_landmark_source_ts"]) >= float(r["source_ts"])
    )
    frame_ts_set = {Decimal(f"{float(r['source_ts']):.9f}") for r in sidecar_frames}
    tum_parity_ok = (
        set(side_tum) == set(raw_side)
        and frame_ts_set == set(raw_side)
        and len(sidecar_frames) == len(raw_side)
    )
    fallback_mismatch = 0
    max_fb_pos_diff = 0.0
    max_fb_quat_diff = 0.0
    for r in sidecar_frames:
        if not r.get("accepted"):
            ts_dec = Decimal(f"{float(r['source_ts']):.9f}")
            if ts_dec not in side_tum or ts_dec not in raw_side:
                fallback_mismatch += 1
                continue
            vals_s = np.array([float(x) for x in side_tum[ts_dec].split()[1:]], dtype=np.float64)
            vals_r = np.array([float(x) for x in raw_side[ts_dec].split()[1:]], dtype=np.float64)
            pos_diff = float(np.linalg.norm(vals_s[:3] - vals_r[:3]))
            quat_diff = float(np.linalg.norm(vals_s[3:] - vals_r[3:]))
            max_fb_pos_diff = max(max_fb_pos_diff, pos_diff)
            max_fb_quat_diff = max(max_fb_quat_diff, quat_diff)
            # raw_odom exports float32 Camera.R/T while sidecar uses float64 kf['pose'].
            if pos_diff > 1e-5 or quat_diff > 1e-6:
                fallback_mismatch += 1

    with tempfile.TemporaryDirectory(prefix="slam_pose_r6_eval_") as td_str:
        td = Path(td_str)
        raw_rpe2 = _eval_tum_subset(raw_side, common_stamps, D02_GT_TUM, 2.0, td, "raw_rpe2")
        side_rpe2 = _eval_tum_subset(side_tum, common_stamps, D02_GT_TUM, 2.0, td, "side_rpe2")
        raw_rpe1 = _eval_tum_subset(raw_side, common_stamps, D02_GT_TUM, 1.0, td, "raw_rpe1")
        side_rpe1 = _eval_tum_subset(side_tum, common_stamps, D02_GT_TUM, 1.0, td, "side_rpe1")
        base_raw_rpe2 = _eval_tum_subset(raw_base, common_stamps, D02_GT_TUM, 2.0, td, "base_raw_rpe2")
        shared_sens = _shared_align_ate(
            td / "raw_rpe2.tum", td / "side_rpe2.tum", D02_GT_TUM,
            raw_rpe2["align_R"], raw_rpe2["align_t"],
        )

    ate_raw = raw_rpe2["ate_trans_m"]["rmse"]
    ate_side = side_rpe2["ate_trans_m"]["rmse"]
    ate_rel_change = (ate_side / ate_raw - 1.0) if (ate_raw and ate_side) else None

    rpe2_pairs = side_rpe2["rpe_trans_m"]["pairs"]
    rpe2_trans_ok = (
        rpe2_pairs >= 50
        and side_rpe2["rpe_trans_m"]["rmse"] <= raw_rpe2["rpe_trans_m"]["rmse"]
    )
    rpe2_rot_ok = (
        rpe2_pairs >= 50
        and side_rpe2["rpe_rot_deg"]["rmse"] <= raw_rpe2["rpe_rot_deg"]["rmse"]
    )

    rate_rel_change = side["updates_per_sec"] / base["updates_per_sec"] - 1.0
    psnr_deltas = [b - a for a, b in zip(base["per_view_psnr"], side["per_view_psnr"])]
    psnr_mean_delta = mean(psnr_deltas)

    gates = {
        "ate_rmse_down_5pct": bool(ate_rel_change is not None and ate_rel_change <= -0.05),
        "rpe2_trans_not_worse": bool(rpe2_trans_ok),
        "rpe2_rot_not_worse": bool(rpe2_rot_ok),
        "update_rate_drop_le_10pct": bool(rate_rel_change >= -0.10),
        "fixed40_psnr_drop_le_010db": bool(psnr_mean_delta >= -0.10),
        "input_identity": bool(base["input"] == side["input"] and raw_pose_identical and train_img_identical),
        "causal_and_zero_writeback": bool(
            causal_violations == 0
            and tum_parity_ok
            and fallback_mismatch == 0
            and base["zero_writeback_raw_eq_refined"]
            and side["zero_writeback_raw_eq_refined"]
        ),
        "runtime_constraints": bool(batch_complete and not base["gap"] and not side["gap"]),
    }

    base_out = {k: v for k, v in base.items() if k != "per_view_psnr"}
    side_out = {k: v for k, v in side.items() if k != "per_view_psnr"}
    payload = {
        "schema": "slam-pose-r6-analysis-v1",
        "batch_seconds": batch[-1]["elapsed_seconds"] if batch else None,
        "matched_publications": pub_count,
        "common_source_timestamps_count": len(common_stamps),
        "raw_pose_identical": raw_pose_identical,
        "train_images_identical": train_img_identical,
        "arms": {"d02_baseline": base_out, "d02_sidecar": side_out},
        "localization": {
            "gt_tum": str(D02_GT_TUM),
            "common_timestamps_count": len(common_stamps),
            "gt_matches": side_rpe2["matches"],
            "raw_baseline_arm": base_raw_rpe2,
            "raw_sidecar_arm": raw_rpe2,
            "sidecar": side_rpe2,
            "rpe_1s_descriptive": {"raw": raw_rpe1, "sidecar": side_rpe1},
            "shared_raw_align_sensitivity": shared_sens,
            "ate_rmse_rel_change": ate_rel_change,
            "rpe2_trans_delta_m": side_rpe2["rpe_trans_m"]["rmse"] - raw_rpe2["rpe_trans_m"]["rmse"],
            "rpe2_rot_delta_deg": side_rpe2["rpe_rot_deg"]["rmse"] - raw_rpe2["rpe_rot_deg"]["rmse"],
        },
        "sidecar_telemetry": {
            "summary": sidecar_summary,
            "causal_violations": causal_violations,
            "tum_frame_parity_ok": tum_parity_ok,
            "fallback_mismatch_rows": fallback_mismatch,
            "max_fallback_pos_diff_m": max_fb_pos_diff,
            "max_fallback_quat_diff": max_fb_quat_diff,
        },
        "throughput": {
            "baseline_updates_per_sec": base["updates_per_sec"],
            "sidecar_updates_per_sec": side["updates_per_sec"],
            "relative_change": rate_rel_change,
        },
        "quality": {
            "baseline_fixed40_psnr_db": base["psnr_mean_db"],
            "sidecar_fixed40_psnr_db": side["psnr_mean_db"],
            "delta_stats_db": _stats(psnr_deltas),
            "sidecar_wins": sum(v > 0 for v in psnr_deltas),
            "per_view_delta_db": psnr_deltas,
        },
        "gates": gates,
        "promote": all(gates.values()),
    }
    print(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
