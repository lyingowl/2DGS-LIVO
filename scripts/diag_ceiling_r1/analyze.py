#!/usr/bin/env python3
"""Aggregate DIAG-CEILING-R1 CPU audit, online D+G+SSIM, and post-stream plateau results."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[2]
SEED_DIR = ROOT / "output/graduation/seed_d02_r1"
DIAG_DIR = ROOT / "output/graduation/diag_ceiling_r1"


def _arm_row(summary: Dict[str, Any], cpu_sched: Dict[str, Any]) -> Dict[str, Any]:
    fx = summary["fixed40"]
    fg = summary["forgetting"]
    th = summary.get("throughput") or {}
    g = summary["gpu_telemetry"]
    loc = ((summary.get("localization") or {}).get("raw_odom") or {}).get("ate_trans_m") or {}
    return {
        "terminal_N": summary["terminal_N"],
        "terminal_iteration": summary["terminal_iteration"],
        "updates_per_sec": summary["terminal_iteration"] / 140.0,
        "median_fps_log_iter_s": th.get("median_iter_s"),
        "fixed40_psnr": fx["psnr_mean"],
        "outside_box_psnr": fx.get("outside_box_psnr"),
        "inside_box_psnr": fx.get("inside_box_psnr"),
        "ssim_mean": fx["ssim_mean"],
        "strict_bg_ssim": fx.get("strict_bg_ssim"),
        "lpips_mean": fx["lpips_mean"],
        "delta_forget_mean_db": (fg.get("delta_forget_db") or {}).get("mean"),
        "psnr_leave_mean": fg.get("psnr_leave_mean"),
        "psnr_final_mean": fg.get("psnr_final_mean"),
        "zero_replay_rate": (summary.get("sched_b2_adapter") or {}).get("evicted_zero_replay_rate"),
        "pre_exit_updates": cpu_sched.get("pre_exit_updates"),
        "ate_rmse_cm": (float(loc["rmse"]) * 100.0 if loc.get("rmse") is not None else None),
        "vram_peak_sampled_mib": g.get("peak_vram_mib"),
        "vram_peak_reserved_mib": (summary.get("torch_cuda_peaks_mib") or {}).get("max_reserved_mib"),
    }


def _extract_plateau(p_sum: Dict[str, Any]) -> Dict[str, Any]:
    out = {}
    for k, st in (p_sum.get("stages") or {}).items():
        fx = st["fixed40"]
        out[k] = {
            "iteration": st["iteration"],
            "n_gaussians": st["n_gaussians"],
            "psnr_mean": fx["psnr_mean"],
            "outside_box_psnr": fx.get("outside_box_psnr"),
            "inside_box_psnr": fx.get("inside_box_psnr"),
            "ssim_mean": fx["ssim_mean"],
            "strict_bg_ssim": fx.get("strict_bg_ssim"),
            "lpips_mean": fx["lpips_mean"],
        }
    return out


def main() -> int:
    cpu = json.loads((DIAG_DIR / "cpu_audit.json").read_text(encoding="utf-8"))
    b0_s1 = json.loads((SEED_DIR / "d02_b0_s1/eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json").read_text(encoding="utf-8"))
    bdg_s1 = json.loads((SEED_DIR / "d02_bdg_s1/eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json").read_text(encoding="utf-8"))
    dg_s1 = json.loads((DIAG_DIR / "d02_dg_ssim_s1/eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json").read_text(encoding="utf-8"))
    plateau = json.loads((DIAG_DIR / "d02_plateau_s1/plateau_summary.json").read_text(encoding="utf-8"))
    batch = json.loads((DIAG_DIR / "batch_summary.json").read_text(encoding="utf-8"))

    # Compute pre_exit_updates for d02_dg_ssim_s1 using cpu_audit helper
    from scripts.diag_ceiling_r1.cpu_audit import _schedule_audit_arm, _sse_decomposition
    dg_cpu = _schedule_audit_arm(DIAG_DIR / "d02_dg_ssim_s1")
    dg_sse = _sse_decomposition(DIAG_DIR / "d02_dg_ssim_s1/eval_stage2_m3dgr/per_image.csv")

    p_stages = _extract_plateau(plateau)
    b0_full, b0_out = b0_s1["fixed40"]["psnr_mean"], b0_s1["fixed40"]["outside_box_psnr"]
    it10_out = p_stages["iter_10000"]["outside_box_psnr"]
    it15_out = p_stages["iter_15000"]["outside_box_psnr"]
    it15_full = p_stages["iter_15000"]["psnr_mean"]
    dg_full, dg_out = dg_s1["fixed40"]["psnr_mean"], dg_s1["fixed40"]["outside_box_psnr"]

    margins = {
        "dg_ssim_minus_b0_full_db": dg_full - b0_full,
        "dg_ssim_minus_b0_out_db": dg_out - b0_out,
        "dg_ssim_minus_bdg_full_db": dg_full - bdg_s1["fixed40"]["psnr_mean"],
        "plateau_10k_to_15k_out_gain_db": it15_out - it10_out,
        "plateau_15k_minus_b0_full_db": it15_full - b0_full,
        "plateau_15k_minus_b0_out_db": it15_out - b0_out,
        "pivot_rule_met": bool((it15_out - it10_out) < 0.30 and (it15_full - b0_full) <= 2.50),
    }
    report = {
        "schema": "diag-ceiling-r1-analysis-v1",
        "batch_summary": batch,
        "online_s1_comparison": {
            "d02_b0_s1": _arm_row(b0_s1, cpu["arms"]["d02_b0_s1"]["schedule"]),
            "d02_bdg_s1": _arm_row(bdg_s1, cpu["arms"]["d02_bdg_s1"]["schedule"]),
            "d02_dg_ssim_s1": _arm_row(dg_s1, dg_cpu),
        },
        "sse_partition_seed1": {
            "d02_b0_s1": cpu["arms"]["d02_b0_s1"]["sse_partition"],
            "d02_bdg_s1": cpu["arms"]["d02_bdg_s1"]["sse_partition"],
            "d02_dg_ssim_s1": dg_sse,
        },
        "plateau_probe": {
            "zero_step_parity": plateau["zero_step_parity"],
            "leak_meta": plateau["leak_meta"],
            "wall_seconds": plateau["wall_seconds"],
            "stages": p_stages,
        },
        "ceiling_margins": margins,
        "traj_dt_sweep_b0_s1": cpu["traj_dt_sweep_b0_s1"],
        "frontend_interface_findings": cpu["frontend_interface_findings"],
    }
    out_path = DIAG_DIR / "analysis.json"
    out_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(margins, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
