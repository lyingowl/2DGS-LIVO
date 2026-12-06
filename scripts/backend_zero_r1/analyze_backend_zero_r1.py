#!/usr/bin/env python3
"""Aggregate 2x2x3 BACKEND-ZERO-R1 matrix, paired contrasts, visuals, and closed summary."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List

import numpy as np
from PIL import Image, ImageDraw

from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.backend_zero_r1.eval_backend_zero_r1 import D02_GT_TUM  # noqa: E402
from scripts.backend_zero_r1.run_backend_zero_r1 import DEST, arm_name  # noqa: E402
from scripts.front_base_r1.evaluate_base import interpolate, unique_pose, umeyama_ate_with_lever  # noqa: E402
from scripts.front_zero_r2.evaluate_zero_r2 import load_frozen_cross_levers  # noqa: E402

SEEDS = (1, 2, 3)
CELLS = (("f0", "b0"), ("f0", "bdg"), ("fzero", "b0"), ("fzero", "bdg"))
CONTRASTS = (
    ("fzero_b0_vs_f0_b0", ("fzero", "b0"), ("f0", "b0")),
    ("fzero_bdg_vs_f0_bdg", ("fzero", "bdg"), ("f0", "bdg")),
    ("fzero_bdg_vs_fzero_b0", ("fzero", "bdg"), ("fzero", "b0")),
    ("f0_bdg_vs_f0_b0", ("f0", "bdg"), ("f0", "b0")),
    ("fzero_bdg_vs_f0_b0", ("fzero", "bdg"), ("f0", "b0")),
)


def _stats(vals: List[float]) -> Dict[str, Any]:
    arr = np.asarray(vals, dtype=np.float64)
    n = int(arr.size)
    return {
        "n": n, "mean": float(np.mean(arr)),
        "sd_sample": float(np.std(arr, ddof=1)) if n > 1 else 0.0,
        "median": float(np.median(arr)), "min": float(np.min(arr)), "max": float(np.max(arr)),
    }


def _kf_ate_with_shift(raw_tum: Path, shift_sec: float) -> Tuple[float, float]:
    gt = unique_pose(np.loadtxt(D02_GT_TUM))
    tr = unique_pose(np.loadtxt(raw_tum))
    tr_t = tr[:, 0] + float(shift_sec)
    valid = (tr_t >= gt[0, 0]) & (tr_t <= gt[-1, 0])
    p_gt, _ = interpolate(gt, tr_t[valid])
    xyz = tr[valid, 1:4]
    rot = Rotation.from_quat(tr[valid, 4:8])
    raw_cm = float(umeyama_ate_with_lever(xyz, rot, p_gt, np.zeros(3, dtype=np.float64)))
    lev_cm = float(umeyama_ate_with_lever(xyz, rot, p_gt, load_frozen_cross_levers()["Dynamic02"]))
    return raw_cm, lev_cm


def _arm_row(folder: Path, frontend: str, kind: str, seed: int) -> Dict[str, Any]:
    s = json.loads((folder / "eval_backend_zero_r1/backend_zero_r1_arm_summary.json").read_text(encoding="utf-8"))
    if s.get("hard_stops"):
        raise RuntimeError(f"{folder.name} has hard stops: {s['hard_stops']}")
    run_res = json.loads((folder / "run_result.json").read_text(encoding="utf-8"))
    eval_pid = json.loads((folder / "eval_pid_gpu_telemetry.json").read_text(encoding="utf-8"))
    hs = json.loads((folder / "handshake_report.json").read_text(encoding="utf-8"))
    ready = json.loads((folder / "model/stop_gate/stop_gate.json").read_text(encoding="utf-8"))
    ev_path = folder / "r4/events.jsonl"
    ready_ns = int(ready["ready_ns"])
    end_ns = ready_ns + 140 * 1_000_000_000
    done_cnt = 0
    for ln in ev_path.read_text(encoding="utf-8").splitlines():
        if '"optimizer_completed"' in ln:
            ev = json.loads(ln)
            if ready_ns <= int(ev["monotonic_ns"]) < end_ns:
                done_cnt += 1
    f40 = s["fixed40"]
    fg = s["forgetting"]
    loc = s["localization"]
    lk = s["leak_audit"]
    cred = s.get("cred_d2_csv") or {}
    csum = (s.get("cred_d2_summary") or {}).get("latency") or {}
    shift = 0.100 if frontend == "fzero" else 0.0
    raw_dt, lev_dt = _kf_ate_with_shift(folder / "model/trajectory_raw_odom.tum", shift)
    return {
        "arm": folder.name, "frontend": frontend, "kind": kind, "seed": seed,
        "psnr_mean": f40["psnr_mean"], "psnr_median": f40["psnr_median"],
        "outside_box_psnr": f40["outside_box_psnr"]["mean"],
        "inside_box_psnr": f40["inside_box_psnr"]["mean"],
        "ssim_mean": f40["ssim_mean"], "strict_bg_ssim": f40["strict_bg_ssim"]["mean"],
        "lpips_mean": f40["lpips_mean"],
        "delta_forget_mean": fg["delta_forget_db"]["mean"],
        "delta_forget_median": fg["delta_forget_db"]["median"],
        "zero_replay_rate": fg["zero_replay_rate"], "n_snapshots": fg["n_snapshots_evaluated"],
        "updates_per_sec": float(done_cnt) / 140.0,
        "median_iter_s": (s.get("throughput") or {}).get("median_iter_s"),
        "terminal_N": s["terminal_N"], "peak_N": s["peak_N_from_fps"],
        "admitted_train_frames": lk["train_lifecycle_rows"],
        "published_records": hs["published_total"],
        "ate_raw_rmse_cm": loc["ate_raw_rmse_cm"], "ate_lever_kf_cm": loc["ate_lever_kf_cm"],
        "ate_raw_dt100ms_cm": raw_dt, "ate_lever_dt100ms_cm": lev_dt,
        "rpe1_trans_m": loc["rpe1_trans_rmse_m"], "rpe2_trans_m": loc["rpe2_trans_rmse_m"],
        "cred_p95_ms": csum.get("p95_ms"),
        "cred_q_mean": (cred.get("q_mean") or {}).get("mean"),
        "cred_dyn_ratio": (cred.get("dyn_ratio") or {}).get("mean"),
        "lidar_depth_bound_rate": lk.get("lidar_depth_bound_rate"),
        "torch_reserved_mib": (s.get("gpu_telemetry") or {}).get("torch_cuda_peaks_mib", {}).get("max_reserved_mib"),
        "train_pid_peak_vram_mib": (s.get("pid_gpu_telemetry") or {}).get("per_pid_peak_vram_mib"),
        "eval_pid_peak_vram_mib": eval_pid.get("per_pid_peak_vram_mib"),
        "card_min_free_mib": (s.get("pid_gpu_telemetry") or {}).get("card_min_free_mib"),
        "power_median_w": (s.get("pid_gpu_telemetry") or {}).get("power_median_w"),
        "clock_max_mhz": (s.get("pid_gpu_telemetry") or {}).get("clock_max_mhz"),
        "wall_sec": run_res["wall_sec"], "leaks": lk["leaks_detected"],
        "unresolved_count": lk["unresolved_count"],
        "recv_monotonic": lk["recv_monotonic"],
        "untimed_probe_events": lk["untimed_probe_events"],
        "hard_stops_count": len(s.get("hard_stops") or []),
        "max_abs_sync_delta_ms": (lk["max_abs_sync_delta_sec"] * 1000.0) if lk["max_abs_sync_delta_sec"] is not None else None,
        "recv_span_sec": lk["recv_span_sec"],
    }


def _make_visual_strip(base_dir: Path, seed: int = 1, ordinal: int = 11) -> Path:
    panels = sorted((base_dir / f"f0_b0_s{seed}" / "eval_backend_zero_r1/panels").glob(f"rep_*_fixed_{ordinal:02d}.png"))
    if not panels:
        panels = sorted((base_dir / f"f0_b0_s{seed}" / "eval_backend_zero_r1/panels").glob("rep_*.png"))
    fname = panels[0].name if panels else ""
    arms = [("GT", None), ("F0+B0", f"f0_b0_s{seed}"), ("F0+BDG", f"f0_bdg_s{seed}"),
            ("Fzero+B0", f"fzero_b0_s{seed}"), ("Fzero+BDG", f"fzero_bdg_s{seed}")]
    tiles = []
    for label, a in arms:
        p = base_dir / (arms[1][1] if a is None else a) / "eval_backend_zero_r1/panels" / fname
        im = Image.open(p).convert("RGB")
        w, h = im.size[0] // 3, im.size[1]
        crop = im.crop((0, 0, w, h)) if a is None else im.crop((w + 6, 0, 2 * w + 6, h))
        tile = Image.new("RGB", (w, h + 20), (255, 255, 255))
        tile.paste(crop, (0, 20))
        ImageDraw.Draw(tile).text((4, 3), label, fill=(0, 0, 0))
        tiles.append(tile)
    out = Image.new("RGB", (sum(t.width for t in tiles) + 16, tiles[0].height), (255, 255, 255))
    x = 0
    for t in tiles:
        out.paste(t, (x, 0))
        x += t.width + 4
    dest = base_dir / f"visual_compare_s{seed}_{fname}"
    out.save(dest)
    return dest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-dir", default=str(DEST))
    ap.add_argument("--out-dir", default=str(ROOT / "research/experiments/closed/BACKEND-ZERO-R1"))
    args = ap.parse_args()
    base = Path(args.base_dir).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = [_arm_row(base / arm_name(fe, kd, sd), fe, kd, sd) for sd in SEEDS for fe, kd in CELLS]
    by_key = {(r["frontend"], r["kind"], r["seed"]): r for r in rows}
    metrics = (
        "psnr_mean", "outside_box_psnr", "inside_box_psnr", "ssim_mean", "strict_bg_ssim",
        "lpips_mean", "delta_forget_mean", "zero_replay_rate", "updates_per_sec",
        "terminal_N", "peak_N", "ate_raw_rmse_cm", "ate_lever_kf_cm",
        "ate_raw_dt100ms_cm", "ate_lever_dt100ms_cm", "rpe2_trans_m",
    )
    cells_agg = {f"{fe}_{kd}": {m: _stats([by_key[(fe, kd, s)][m] for s in SEEDS]) for m in metrics} for fe, kd in CELLS}
    contrasts = {
        cname: {m: _stats([by_key[(*a, s)][m] - by_key[(*b, s)][m] for s in SEEDS]) for m in metrics}
        for cname, a, b in CONTRASTS
    }
    strip11 = _make_visual_strip(base, seed=1, ordinal=11)
    strip17 = _make_visual_strip(base, seed=1, ordinal=17)
    summary = {
        "schema": "backend-zero-r1-summary-v1", "visual_strip_s1": str(strip11),
        "visual_strip_s1_ord17": str(strip17),
        "arms": rows, "cells": cells_agg, "contrasts": contrasts,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    (base / "analysis.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    with (out_dir / "summary_table.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({k: {m: round(v[m]["mean"], 4) for m in ("psnr_mean", "outside_box_psnr", "delta_forget_mean", "ate_lever_kf_cm", "updates_per_sec")}
                      for k, v in cells_agg.items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
