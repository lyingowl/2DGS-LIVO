#!/usr/bin/env python3
"""Analyze paired 3-seed SEED-D02-R1 D02 quality, forgetting, throughput, and resources."""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r2.compare_pair import read_rows
from scripts.slam_timing_r1 import analyze as timing
from scripts.stage2_m3dgr.eval_stage2_m3dgr import D02_GT_TUM
from utils.traj_eval import evaluate_trajectory

SEEDS = (1, 2, 3)
KINDS = ("b0", "bdg")


def _summary_stats(values: list[float]) -> dict:
    arr = np.asarray(values, dtype=np.float64)
    n = int(arr.size)
    if n == 0:
        return {"n": 0}
    return {
        "n": n,
        "mean": float(np.mean(arr)),
        "sd_sample": float(np.std(arr, ddof=1)) if n > 1 else 0.0,
        "sd_pop": float(np.std(arr, ddof=0)),
        "median": float(np.median(arr)),
        "min": float(np.min(arr)),
        "max": float(np.max(arr)),
    }


def _zero_replay_stats(forgetting_csv: Path) -> dict:
    with forgetting_csv.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    n = len(rows)
    zero = sum(1 for r in rows if int(r["replays_after_leave"]) == 0)
    return {
        "n_evicted": n,
        "zero_replay_count": zero,
        "zero_replay_rate": (float(zero) / float(n)) if n > 0 else None,
    }


def _verify_arm_gates(
    folder: Path,
    result: dict,
    gate: dict,
    terminal: dict,
    gpu: dict,
    eval_gpu: dict,
    integrity: dict,
    events: list,
    summary: dict,
    gaps: list,
) -> tuple[int, dict, dict, dict, bool]:
    timing.check(
        result["status"] == "ok" and result["train_rc"] == result["publisher_rc"] == 0
        and not result.get("wall_timeout"),
        "trainer or publisher failed", gaps,
    )
    ready = gate["ready_ns"]
    end = ready + timing.EXPOSURE_SEC * timing.NS
    stage_events = defaultdict(list)
    for row in events:
        stage_events[row["stage"]].append(row)
    stops = stage_events["measurement_stop"]
    timing.check([row["monotonic_ns"] for row in stage_events["ready"]] == [ready],
                 "stop gate and ledger disagree about ready", gaps)
    timing.check(
        len(stops) == 1 and stops[0]["monotonic_ns"] >= end
        and not stops[0].get("shutdown_incomplete") and gate["cutoff_ns"] >= end
        and gate["deadline_ns"] - ready == timing.DEADLINE_SEC * timing.NS,
        "train did not cover online denominator cleanly", gaps,
    )
    drains = stage_events["optimizer_submit_drained"]
    timing.check(len(drains) == 1 and drains[0]["pending"] == 0, "optimizer ledger did not drain", gaps)
    timing.check(not integrity["integrity"]["errors"] and not integrity["late_events"]["count"],
                 "ledger integrity errors or late events", gaps)
    timing.check(
        gate["enabled"] and gate["bound"] and gate["closed"] and gate["state"] == "CLOSED"
        and not gate["active_count"] and not gate["active_at_deadline"]
        and terminal["stop_gate_valid"] and not terminal["ingest_alive"]
        and terminal["receipt_status"] == "complete"
        and not any(terminal["information_boundary"]["pending_observed"].values()),
        "stop gate or terminal drain incomplete", gaps,
    )

    reserved = float(gpu["torch_cuda_peaks_mib"]["max_reserved_mib"])
    sampled_peak = float(gpu["peak_vram_mib"])
    eval_peak = float(eval_gpu["peak_vram_mib"])
    timing.check(0 < reserved <= 4608 and 0 < sampled_peak <= 6144 and 0 < eval_peak <= 6144,
                 "VRAM limit exceeded", gaps)
    timing.check(gpu["active_throttle_mode"] == "external_hw_lock" and gpu["max_graphics_clock_mhz"] == 1455,
                 "hardware lock mismatch", gaps)

    leak = summary["leak_audit"]
    timing.check(leak["status"] == "clean" and leak["leaks_detected"] == 0, "holdout leak detected", gaps)
    non_diag_stops = [
        s for s in (summary.get("hard_stops") or [])
        if not (s.startswith("cred_p95_ms=") or s.startswith("iter_s_drop="))
    ]
    timing.check(not non_diag_stops, f"blocking evaluator stops: {non_diag_stops}", gaps)
    with (folder / "eval_stage2_m3dgr/per_image.csv").open(newline="", encoding="utf-8") as fh:
        per_img = list(csv.DictReader(fh))
    timing.check(
        len(per_img) == 40 and all(
            math.isfinite(float(r[k])) for r in per_img for k in ("psnr", "ssim", "lpips")
        ),
        "fixed40 PSNR/SSIM/LPIPS incomplete", gaps,
    )
    forg = summary["forgetting"]
    zrep = _zero_replay_stats(folder / "eval_stage2_m3dgr/forgetting_per_frame.csv")
    timing.check(
        forg.get("status") == "ok"
        and int(forg.get("n_snapshots_logged") or 0) > 0
        and int(forg.get("n_snapshots_evaluated") or 0) == int(forg.get("n_snapshots_logged") or 0)
        and zrep["n_evicted"] == int(forg.get("n_snapshots_evaluated") or 0)
        and forg.get("missing_bag_frames") == 0,
        "forgetting evaluation incomplete", gaps,
    )
    raw_tum = folder / "model/trajectory_raw_odom.tum"
    ref_tum = folder / "model/trajectory_refined.tum"
    zero_writeback = (
        raw_tum.exists()
        and ref_tum.exists()
        and raw_tum.read_bytes() == ref_tum.read_bytes()
        and read_rows(raw_tum) == read_rows(ref_tum)
    )
    timing.check(zero_writeback, "trajectory_refined differs from trajectory_raw_odom", gaps)
    vram = {"reserved": reserved, "sampled_peak": sampled_peak, "eval_peak": eval_peak}
    return ready, vram, forg, zrep, zero_writeback


def _analyze_arm(folder: Path, kind: str, seed: int) -> dict:
    gaps = []
    result = timing.read_json(folder / "run_result.json")
    gate = timing.read_json(folder / "model/stop_gate/stop_gate.json")
    terminal = timing.read_json(folder / "model/tmr_r3/terminal/manifest.json")
    gpu = timing.read_json(folder / "gpu_telemetry_summary.json")
    eval_gpu = timing.read_json(folder / "eval_gpu_telemetry_summary.json")
    integrity = timing.read_json(folder / "r4/integrity_service.json")
    events = timing.read_jsonl(folder / "r4/events.jsonl")
    summary = timing.read_json(folder / "eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json")
    plan = timing.published_input(folder, gaps)

    ready, vram, forg, zrep, zero_writeback = _verify_arm_gates(
        folder, result, gate, terminal, gpu, eval_gpu, integrity, events, summary, gaps
    )
    end = ready + timing.EXPOSURE_SEC * timing.NS
    updates = timing.verified_updates(events, gaps)
    completion_count = sum(ready <= ts < end for ts in updates.values())
    updates_per_sec = float(completion_count) / float(timing.EXPOSURE_SEC)
    online_iters = {i for i, ts in updates.items() if ready <= ts < end}
    waits = [
        r["lock_request_to_acquire_ns"] / 1e6
        for r in events
        if r["stage"] == "optimizer_sync_completed" and r["iteration"] in online_iters
    ]
    loc_rpe2 = evaluate_trajectory(str(folder / "model/trajectory_raw_odom.tum"), str(D02_GT_TUM), max_dt=0.02, rpe_delta_sec=2.0)

    cred_p95 = cred_q_mean = cred_dyn_ratio = cred_p95_passed = None
    if kind == "bdg":
        cred_sum = timing.read_json(folder / "model/cred_d2_summary.json")
        cred_p95 = float(cred_sum["latency"]["p95_ms"])
        cred_p95_passed = (0 < cred_p95 <= 20.0)
        cred_csv = summary.get("cred_d2_csv") or {}
        cred_q_mean = (cred_csv.get("q_mean") or {}).get("mean")
        cred_dyn_ratio = (cred_csv.get("dyn_ratio") or {}).get("mean")

    fixed40 = summary["fixed40"]
    loc_raw = (summary.get("localization") or {}).get("raw_odom") or {}
    return {
        "arm": folder.name,
        "kind": kind,
        "seed": seed,
        "gap": gaps,
        "input": plan,
        "wall_sec": result["wall_sec"],
        "eval_wall_sec": summary["eval_wall_sec"],
        "terminal_iteration": summary["terminal_iteration"],
        "terminal_N": summary["terminal_N"],
        "max_gaussians_cap": summary["max_gaussians"],
        "completion_count": completion_count,
        "updates_per_sec": updates_per_sec,
        "median_iter_s": (summary.get("throughput") or {}).get("median_iter_s"),
        "p10_iter_s": (summary.get("throughput") or {}).get("p10_iter_s"),
        "training_lock_wait_mean_ms": mean(waits) if waits else None,
        "training_lock_wait_median_ms": median(waits) if waits else None,
        "vram_peak_sampled_mib": vram["sampled_peak"],
        "vram_peak_reserved_mib": vram["reserved"],
        "eval_peak_vram_mib": vram["eval_peak"],
        "fixed40": {
            "psnr_mean": fixed40["psnr_mean"],
            "psnr_median": fixed40["psnr_median"],
            "ssim_mean": fixed40["ssim_mean"],
            "lpips_mean": fixed40["lpips_mean"],
            "outside_box_psnr_mean": fixed40["outside_box_psnr"]["mean"],
            "strict_bg_ssim_mean": fixed40["strict_bg_ssim"]["mean"],
            "inside_box_psnr_mean": fixed40["inside_box_psnr"]["mean"],
        },
        "forgetting": {
            "n_snapshots": forg["n_snapshots_evaluated"],
            "delta_forget_mean_db": forg["delta_forget_db"]["mean"],
            "delta_forget_median_db": forg["delta_forget_db"]["median"],
            "psnr_leave_mean_db": forg["psnr_leave_mean"],
            "psnr_final_mean_db": forg["psnr_final_mean"],
            **zrep,
        },
        "localization": {
            "matches": loc_rpe2["matches"],
            "ate_trans_rmse_m": loc_rpe2["ate_trans_m"]["rmse"],
            "ate_trans_mean_m": loc_rpe2["ate_trans_m"]["mean"],
            "rpe2_pairs": loc_rpe2["rpe_trans_m"]["pairs"],
            "rpe2_trans_rmse_m": loc_rpe2["rpe_trans_m"]["rmse"],
            "rpe2_rot_rmse_deg": loc_rpe2["rpe_rot_deg"]["rmse"],
            "rpe1_pairs": (loc_raw.get("rpe_trans_m") or {}).get("pairs"),
            "rpe1_trans_rmse_m": (loc_raw.get("rpe_trans_m") or {}).get("rmse"),
        },
        "credibility": {
            "p95_ms": cred_p95,
            "p95_passed_le_20ms": cred_p95_passed,
            "q_mean_nonboot": cred_q_mean,
            "dyn_ratio_nonboot": cred_dyn_ratio,
        },
        "zero_writeback_raw_eq_refined": zero_writeback,
    }


def _collect_aggregate(arms_by_kind: dict, paired: list[dict]) -> dict:
    def _agg(kind: str, extract) -> dict:
        return _summary_stats([float(extract(arms_by_kind[kind][s])) for s in SEEDS])

    agg = {}
    for kind in KINDS:
        agg[kind] = {
            "psnr_mean_db": _agg(kind, lambda a: a["fixed40"]["psnr_mean"]),
            "ssim_mean": _agg(kind, lambda a: a["fixed40"]["ssim_mean"]),
            "lpips_mean": _agg(kind, lambda a: a["fixed40"]["lpips_mean"]),
            "outside_box_psnr_db": _agg(kind, lambda a: a["fixed40"]["outside_box_psnr_mean"]),
            "strict_bg_ssim": _agg(kind, lambda a: a["fixed40"]["strict_bg_ssim_mean"]),
            "inside_box_psnr_db": _agg(kind, lambda a: a["fixed40"]["inside_box_psnr_mean"]),
            "delta_forget_mean_db": _agg(kind, lambda a: a["forgetting"]["delta_forget_mean_db"]),
            "zero_replay_rate": _agg(kind, lambda a: a["forgetting"]["zero_replay_rate"]),
            "updates_per_sec": _agg(kind, lambda a: a["updates_per_sec"]),
            "median_iter_s": _agg(kind, lambda a: a["median_iter_s"]),
            "terminal_N": _agg(kind, lambda a: a["terminal_N"]),
            "vram_peak_sampled_mib": _agg(kind, lambda a: a["vram_peak_sampled_mib"]),
            "vram_peak_reserved_mib": _agg(kind, lambda a: a["vram_peak_reserved_mib"]),
            "ate_trans_rmse_cm": _agg(kind, lambda a: a["localization"]["ate_trans_rmse_m"] * 100.0),
        }
        agg[kind]["dec014_gap_to_22db"] = agg[kind]["psnr_mean_db"]["mean"] - 22.0
    agg["paired_bdg_minus_b0"] = {
        key: _summary_stats([float(p["deltas"][key]) for p in paired])
        for key in paired[0]["deltas"]
    }
    return agg


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()

    batch = timing.read_jsonl(args.root / "batch.jsonl")
    batch_complete = bool(
        batch and batch[-1]["event"] == "batch_complete" and 0 < batch[-1]["elapsed_seconds"] <= 1560
    )

    arms_by_kind = {k: {} for k in KINDS}
    all_inputs = []
    for seed in SEEDS:
        for kind in KINDS:
            arm = f"d02_{kind}_s{seed}"
            res = _analyze_arm(args.root / arm, kind, seed)
            arms_by_kind[kind][seed] = res
            all_inputs.append(res["input"])

    paired = []
    for seed in SEEDS:
        b0 = arms_by_kind["b0"][seed]
        bdg = arms_by_kind["bdg"][seed]
        equal_n_ok = (0 < bdg["terminal_N"] <= b0["terminal_N"]) and (bdg["max_gaussians_cap"] == b0["terminal_N"])
        paired.append({
            "seed": seed,
            "equal_N_ok": equal_n_ok,
            "b0_terminal_N": b0["terminal_N"],
            "bdg_terminal_N": bdg["terminal_N"],
            "deltas": {
                "psnr_mean_db": bdg["fixed40"]["psnr_mean"] - b0["fixed40"]["psnr_mean"],
                "ssim_mean": bdg["fixed40"]["ssim_mean"] - b0["fixed40"]["ssim_mean"],
                "lpips_mean": bdg["fixed40"]["lpips_mean"] - b0["fixed40"]["lpips_mean"],
                "outside_box_psnr_db": bdg["fixed40"]["outside_box_psnr_mean"] - b0["fixed40"]["outside_box_psnr_mean"],
                "strict_bg_ssim": bdg["fixed40"]["strict_bg_ssim_mean"] - b0["fixed40"]["strict_bg_ssim_mean"],
                "inside_box_psnr_db": bdg["fixed40"]["inside_box_psnr_mean"] - b0["fixed40"]["inside_box_psnr_mean"],
                "delta_forget_mean_db": bdg["forgetting"]["delta_forget_mean_db"] - b0["forgetting"]["delta_forget_mean_db"],
                "zero_replay_rate": bdg["forgetting"]["zero_replay_rate"] - b0["forgetting"]["zero_replay_rate"],
                "updates_per_sec": bdg["updates_per_sec"] - b0["updates_per_sec"],
                "updates_per_sec_rel": (bdg["updates_per_sec"] / b0["updates_per_sec"] - 1.0) if b0["updates_per_sec"] > 0 else 0.0,
            },
        })

    agg = _collect_aggregate(arms_by_kind, paired)
    all_gaps = [
        f"{res['arm']}: {g}"
        for kind in KINDS
        for res in arms_by_kind[kind].values()
        for g in res["gap"]
    ]
    gates = {
        "batch_complete_within_1560s": batch_complete,
        "identical_inputs_6_arms": all(inp == all_inputs[0] for inp in all_inputs),
        "equal_N_all_seeds": all(p["equal_N_ok"] for p in paired),
        "zero_gaps_and_leaks": not all_gaps,
        "anti_forgetting_improved": agg["paired_bdg_minus_b0"]["delta_forget_mean_db"]["mean"] < 0.0,
        "zero_replay_reduced": agg["paired_bdg_minus_b0"]["zero_replay_rate"]["mean"] < 0.0,
        "bdg_median_updates_ge_20": agg["bdg"]["updates_per_sec"]["median"] >= 20.0,
        "bdg_rel_rate_ge_minus_10pct": agg["paired_bdg_minus_b0"]["updates_per_sec_rel"]["mean"] >= -0.10,
        "cred_p95_le_20ms_all_seeds": all(bool(arms_by_kind["bdg"][s]["credibility"]["p95_passed_le_20ms"]) for s in SEEDS),
    }

    payload = {
        "schema": "seed-d02-r1-analysis-v1",
        "batch_seconds": batch[-1]["elapsed_seconds"] if batch else None,
        "seeds": list(SEEDS),
        "arms": {k: {str(s): arms_by_kind[k][s] for s in SEEDS} for k in KINDS},
        "paired_per_seed": paired,
        "aggregate_3seed": agg,
        "gaps": all_gaps,
        "gates": gates,
    }
    print(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
