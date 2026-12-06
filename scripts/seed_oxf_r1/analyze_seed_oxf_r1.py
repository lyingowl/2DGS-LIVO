#!/usr/bin/env python3
"""Aggregate SEED-OXF-R1 6-arm results, paired differences, and visual strips."""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.seed_oxf_r1.run_seed_oxf_r1 import DEST, arm_name  # noqa: E402

CLOSED_DIR = ROOT / "research/experiments/closed/SEED-OXF-R1"


def _stats(vals: List[float]) -> Dict[str, Any]:
    clean = [float(x) for x in vals if x is not None and math.isfinite(float(x))]
    if not clean:
        return {"n": 0, "mean": None, "sd": None, "median": None}
    return {
        "n": len(clean), "mean": float(statistics.mean(clean)),
        "sd": float(statistics.stdev(clean)) if len(clean) >= 2 else 0.0,
        "median": float(statistics.median(clean)),
    }


def _arm_row(folder: Path, kind: str, seed: int) -> Dict[str, Any]:
    s = json.loads((folder / "eval_seed_oxf_r1/seed_oxf_r1_arm_summary.json").read_text(encoding="utf-8"))
    if s.get("hard_stops"):
        raise RuntimeError(f"{folder.name} has hard stops: {s['hard_stops']}")
    run_res = json.loads((folder / "run_result.json").read_text(encoding="utf-8"))
    nvs, rv, fg = s["official_nvs_128"], s["raw_virtual_rgb"], s["forgetting"]
    tls = (s.get("tls_360s") or {}).get("metrics") or {}
    thr, loc = s["throughput"], s["localization"]
    raw_loc = (loc.get("raw_odom") or {}).get("ate_trans_m") or {}
    rpe_loc = (loc.get("raw_odom") or {}).get("rpe_trans_m") or {}
    cred, csum = s.get("cred_d2_csv") or {}, (s.get("cred_d2_summary") or {}).get("latency") or {}
    pid_gpu = s.get("pid_gpu_telemetry") or {}
    ep_path = folder / "eval_pid_gpu_telemetry.json"
    eval_pid = json.loads(ep_path.read_text(encoding="utf-8")) if ep_path.is_file() else (s.get("eval_pid_gpu_telemetry") or {})
    et_path = folder / "eval_gpu_telemetry_summary.json"
    eval_gpu = json.loads(et_path.read_text(encoding="utf-8")) if et_path.is_file() else {}
    eval_res = (eval_gpu.get("torch_cuda_peaks_mib") or {}).get("max_reserved_mib")
    tcp = (s.get("gpu_telemetry") or {}).get("torch_cuda_peaks_mib") or {}
    ra, bd, wd = s["roster_audit"], s["boundary_audit"], s["watchdog"]
    return {
        "arm": folder.name, "kind": kind, "seed": seed,
        "all128_psnr": nvs["all"]["psnr_db_mean"], "all128_ssim": nvs["all"]["strict_ssim_mean"],
        "all128_lpips": nvs["all"]["lpips_vgg_mean"], "in23_psnr": nvs["in"]["psnr_db_mean"],
        "out105_psnr": nvs["out"]["psnr_db_mean"], "raw_virtual_all_psnr": rv["all"]["psnr_mean"],
        "raw_virtual_in_psnr": rv["in"]["psnr_mean"], "raw_virtual_out_psnr": rv["out"]["psnr_mean"],
        "raw_virtual_near_black": rv["all"]["near_black_mean"],
        "delta_forget_mean": fg["delta_forget_db"]["mean"], "delta_forget_median": fg["delta_forget_db"]["median"],
        "delta_forget_p90": fg["delta_forget_db"]["p90"],
        "zero_replay_rate": fg["zero_replay_rate"], "n_snapshots": fg["n_snapshots_evaluated"],
        "updates_per_sec_360s": thr["updates_per_sec_360s"],
        "updates_per_sec": thr["updates_per_sec"], "median_iter_s": thr["median_iter_s"],
        "terminal_N": s["terminal_N"], "peak_N": thr["peak_N_from_fps"],
        "tls_accuracy_m": tls["accuracy_m"], "tls_completeness_m": tls["completeness_m"],
        "tls_chamfer_m": tls["chamfer_mean_m"],
        "tls_prec_005": tls["precision@0.05"], "tls_rec_005": tls["recall@0.05"], "tls_f1_005": tls["f1@0.05"],
        "tls_prec_010": tls["precision@0.10"], "tls_rec_010": tls["recall@0.10"], "tls_f1_010": tls["f1@0.10"],
        "ate_raw_rmse_m": raw_loc.get("rmse"), "rpe_raw_rmse_m": rpe_loc.get("rmse"),
        "zero_writeback": loc["zero_writeback_raw_eq_refined"],
        "cred_p95_ms": csum.get("p95_ms"), "cred_q_mean": cred.get("q_mean"), "cred_dyn_ratio": cred.get("dyn_ratio"),
        "torch_reserved_mib": tcp.get("max_reserved_mib"), "exceeds_4608_diag": s["exceeds_4608_diag"],
        "eval_torch_reserved_mib": eval_res,
        "eval_exceeds_4608_diag": (float(eval_res) > 4608.0) if eval_res is not None else None,
        "train_pid_peak_vram_mib": pid_gpu.get("per_pid_peak_vram_mib"),
        "eval_pid_peak_vram_mib": eval_pid.get("per_pid_peak_vram_mib"),
        "card_min_free_mib": pid_gpu.get("card_min_free_mib"), "power_median_w": pid_gpu.get("power_median_w"),
        "clock_max_mhz": pid_gpu.get("clock_max_mhz"),
        "train_wall_sec": run_res["wall_sec"], "eval_wall_sec": s["eval_wall_sec"],
        "total_arm_wall_sec": round(float(run_res["wall_sec"]) + float(s["eval_wall_sec"]), 3),
        "leaks": wd["leaks_detected"], "raw_ledger_closed": ra["raw_ledger_closed"],
        "recv_monotonic": bd["recv_monotonic"], "untimed_probe_events": bd["untimed_probe_events"],
        "hard_stops_count": len(s.get("hard_stops") or []),
    }


def _make_visual_strip(base_dir: Path, split: str) -> Path:
    panels = sorted((base_dir / "oxf_b0_s1/eval_seed_oxf_r1/panels").glob(f"panel_{split}_*.png"))
    fname = panels[len(panels) // 2].name
    tiles = []
    for label, arm in [("GT", None), ("B0_s1", "oxf_b0_s1"), ("BDG_s1", "oxf_bdg_s1")]:
        im = Image.open(base_dir / (arm or "oxf_b0_s1") / "eval_seed_oxf_r1/panels" / fname).convert("RGB")
        w = (im.size[0] - 12) // 3
        crop = im.crop((0, 0, w, im.size[1])) if arm is None else im.crop((w + 6, 0, 2 * w + 6, im.size[1]))
        draw = ImageDraw.Draw(crop)
        draw.rectangle((4, 4, 90, 24), fill=(0, 0, 0))
        draw.text((8, 7), label, fill=(255, 255, 255))
        tiles.append(crop)
    out = Image.new("RGB", (sum(t.size[0] for t in tiles), tiles[0].size[1]))
    x = 0
    for t in tiles:
        out.paste(t, (x, 0))
        x += t.size[0]
    dst = base_dir / f"visual_compare_s1_{split}.png"
    out.save(dst)
    return dst


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-dir", default=str(DEST))
    args = ap.parse_args(argv)
    base = Path(args.base_dir).resolve()
    rows = [_arm_row(base / arm_name(kd, sd), kd, sd) for sd in (1, 2, 3) for kd in ("b0", "bdg")]
    CLOSED_DIR.mkdir(parents=True, exist_ok=True)
    with (CLOSED_DIR / "summary_table.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    metrics = ("all128_psnr", "in23_psnr", "out105_psnr", "all128_ssim", "all128_lpips",
               "raw_virtual_all_psnr", "raw_virtual_in_psnr", "delta_forget_mean", "delta_forget_p90",
               "zero_replay_rate", "updates_per_sec_360s", "updates_per_sec", "median_iter_s", "terminal_N",
               "tls_accuracy_m", "tls_completeness_m", "tls_chamfer_m",
               "tls_prec_005", "tls_rec_005", "tls_f1_005", "tls_prec_010", "tls_rec_010", "tls_f1_010",
               "eval_torch_reserved_mib", "eval_pid_peak_vram_mib", "total_arm_wall_sec")
    by_kind = {kd: {m: _stats([r[m] for r in rows if r["kind"] == kd]) for m in metrics} for kd in ("b0", "bdg")}
    by_seed = {sd: {r["kind"]: r for r in rows if r["seed"] == sd} for sd in (1, 2, 3)}
    paired = {m: {"per_seed": [by_seed[s]["bdg"][m] - by_seed[s]["b0"][m] for s in (1, 2, 3)],
                  **_stats([by_seed[s]["bdg"][m] - by_seed[s]["b0"][m] for s in (1, 2, 3)])}
              for m in metrics}
    totals = {
        "train_wall_sec": round(sum(float(r["train_wall_sec"]) for r in rows), 3),
        "eval_wall_sec": round(sum(float(r["eval_wall_sec"]) for r in rows), 3),
        "end_to_end_arm_wall_sec": round(sum(float(r["total_arm_wall_sec"]) for r in rows), 3),
    }
    strips = [str(_make_visual_strip(base, sp)) for sp in ("in", "out")]
    payload = {"schema": "seed-oxf-r1-summary-v2", "rows": rows, "by_kind": by_kind,
               "paired_bdg_minus_b0": paired, "totals": totals, "strips": strips}
    (CLOSED_DIR / "summary.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    (base / "analysis.json").write_text(
        json.dumps({"rows": rows, "by_kind": by_kind, "paired_bdg_minus_b0": paired, "totals": totals, "strips": strips},
                   indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps({"rows": len(rows), "all128_b0": by_kind["b0"]["all128_psnr"]["mean"], "all128_bdg": by_kind["bdg"]["all128_psnr"]["mean"],
                      "df_b0": by_kind["b0"]["delta_forget_mean"]["mean"], "df_bdg": by_kind["bdg"]["delta_forget_mean"]["mean"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
