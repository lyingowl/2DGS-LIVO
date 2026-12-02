#!/usr/bin/env python3
"""Aggregate DIAG-CEILING-R1 CPU audit, online D+G+SSIM, and post-stream plateau results."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SEED_DIR = ROOT / "output/graduation/seed_d02_r1"
DIAG_DIR = ROOT / "output/graduation/diag_ceiling_r1"


def _metric_mean(val: Any) -> Optional[float]:
    if isinstance(val, dict):
        m = val.get("mean")
        return float(m) if m is not None else None
    return float(val) if val is not None else None


def _jload(path: Path) -> Optional[Dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _arm_row(summary: Dict[str, Any], cpu_sched: Dict[str, Any]) -> Dict[str, Any]:
    fx = summary["fixed40"]
    fg = summary["forgetting"]
    th = summary.get("throughput") or {}
    g = summary["gpu_telemetry"]
    loc = ((summary.get("localization") or {}).get("raw_odom") or {}).get("ate_trans_m") or {}
    return {
        "terminal_N": summary["terminal_N"],
        "terminal_iteration": summary["terminal_iteration"],
        "updates_per_140s_stream": summary["terminal_iteration"] / 140.0,
        "median_fps_log_iter_s": th.get("median_iter_s"),
        "train_kfs": cpu_sched.get("train_kfs"),
        "fixed40_psnr": float(fx["psnr_mean"]),
        "outside_box_psnr": _metric_mean(fx.get("outside_box_psnr")),
        "inside_box_psnr": _metric_mean(fx.get("inside_box_psnr")),
        "ssim_mean": float(fx["ssim_mean"]),
        "strict_bg_ssim": _metric_mean(fx.get("strict_bg_ssim")),
        "lpips_mean": _metric_mean(fx.get("lpips_mean")),
        "delta_forget_mean_db": _metric_mean(fg.get("delta_forget_db")),
        "psnr_leave_mean": _metric_mean(fg.get("psnr_leave_mean")),
        "psnr_final_mean": _metric_mean(fg.get("psnr_final_mean")),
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
        it, n_g = int(st["iteration"]), int(st["n_gaussians"])
        if it > 100000 and n_g <= 30000:
            # Erratum on Attempt 3 plateau_summary.json: _eval_ckpt_fixed40 unpacked (n_g, it) backwards.
            it, n_g = n_g, it
        out[k] = {
            "iteration": it,
            "n_gaussians": n_g,
            "psnr_mean": float(fx["psnr_mean"]),
            "outside_box_psnr": _metric_mean(fx.get("outside_box_psnr")),
            "inside_box_psnr": _metric_mean(fx.get("inside_box_psnr")),
            "ssim_mean": float(fx["ssim_mean"]),
            "strict_bg_ssim": _metric_mean(fx.get("strict_bg_ssim")),
            "lpips_mean": _metric_mean(fx.get("lpips_mean")),
        }
    return out


def _load_run_provenance(plateau: Dict[str, Any]) -> Dict[str, Any]:
    batch = _jload(DIAG_DIR / "batch_summary.json")
    if batch is not None:
        return {"source": "batch_summary.json", "batch_summary": batch}
    return {
        "source": "split_attempt2_plus_attempt3",
        "stage1_dg_ssim_s1_run": _jload(DIAG_DIR / "d02_dg_ssim_s1/run_result.json"),
        "stage1_dg_ssim_s1_eval": _jload(DIAG_DIR / "d02_dg_ssim_s1/eval_result.json"),
        "stage2_plateau_s1": {
            "base_arm": plateau.get("base_arm"),
            "continuation_mode": plateau.get("continuation_mode"),
            "wall_seconds": plateau.get("wall_seconds"),
            "gpu_telemetry": _jload(DIAG_DIR / "d02_plateau_s1/gpu_telemetry_summary.json"),
        },
    }


def main() -> int:
    cpu = json.loads((DIAG_DIR / "cpu_audit.json").read_text(encoding="utf-8"))
    b0_s1 = json.loads((SEED_DIR / "d02_b0_s1/eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json").read_text(encoding="utf-8"))
    bdg_s1 = json.loads((SEED_DIR / "d02_bdg_s1/eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json").read_text(encoding="utf-8"))
    dg_s1 = json.loads((DIAG_DIR / "d02_dg_ssim_s1/eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json").read_text(encoding="utf-8"))
    plateau = json.loads((DIAG_DIR / "d02_plateau_s1/plateau_summary.json").read_text(encoding="utf-8"))

    from scripts.diag_ceiling_r1.cpu_audit import _schedule_audit_arm, _sse_decomposition
    dg_cpu = _schedule_audit_arm(DIAG_DIR / "d02_dg_ssim_s1")
    dg_sse = _sse_decomposition(DIAG_DIR / "d02_dg_ssim_s1/eval_stage2_m3dgr/per_image.csv")

    p_stages = _extract_plateau(plateau)
    b0_full = float(b0_s1["fixed40"]["psnr_mean"])
    b0_out = _metric_mean(b0_s1["fixed40"]["outside_box_psnr"])
    it10_out = p_stages["iter_10000"]["outside_box_psnr"]
    it15_out = p_stages["iter_15000"]["outside_box_psnr"]
    it15_full = p_stages["iter_15000"]["psnr_mean"]
    dg_full = float(dg_s1["fixed40"]["psnr_mean"])
    dg_out = _metric_mean(dg_s1["fixed40"]["outside_box_psnr"])

    margins = {
        "dg_ssim_admitted_train_frames": dg_cpu.get("train_kfs"),
        "dg_ssim_minus_b0_full_db": dg_full - b0_full,
        "dg_ssim_minus_b0_out_db": dg_out - b0_out,
        "dg_ssim_minus_bdg_full_db": dg_full - float(bdg_s1["fixed40"]["psnr_mean"]),
        "plateau_10k_to_15k_out_gain_db": it15_out - it10_out,
        "plateau_15k_minus_b0_full_db": it15_full - b0_full,
        "plateau_15k_minus_b0_out_db": it15_out - b0_out,
        "pivot_rule_met": bool(
            (it15_out - it10_out) < 0.30
            and (it15_full - b0_full) <= 2.50
            and (it15_out - b0_out) <= 2.50
        ),
    }
    report = {
        "schema": "diag-ceiling-r1-analysis-v1",
        "run_provenance": _load_run_provenance(plateau),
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
            "base_arm": plateau.get("base_arm"),
            "continuation_mode": plateau.get("continuation_mode"),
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
