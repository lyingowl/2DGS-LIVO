#!/usr/bin/env python3
"""Pure-CPU root-cause decomposition for SEED-D02-R1 and FAST-LIVO2 frontend interface."""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils.traj_eval import evaluate_trajectory, load_tum  # noqa: E402

SEED_DIR = ROOT / "output/graduation/seed_d02_r1"
OUT_JSON = ROOT / "output/graduation/diag_ceiling_r1/cpu_audit.json"
D02_GT = ROOT / "output/stage_sota/dyn_v1/ate/D02_GT.tum"
DT_SWEEP_SEC = (-0.25, -0.15, -0.10, -0.05, 0.0, 0.05, 0.10, 0.15, 0.25)


def _stats(vals: List[float]) -> Dict[str, Any]:
    if not vals:
        return {"n": 0, "mean": None, "median": None, "p10": None, "min": None, "max": None}
    s = sorted(vals)
    idx10 = max(0, min(len(s) - 1, int(math.floor(0.10 * (len(s) - 1)))))
    return {
        "n": len(vals),
        "mean": float(statistics.mean(vals)),
        "median": float(statistics.median(vals)),
        "p10": float(s[idx10]),
        "min": float(s[0]),
        "max": float(s[-1]),
    }


def _sse_decomposition(per_image_csv: Path) -> Dict[str, Any]:
    rows = list(csv.DictReader(per_image_csv.open(encoding="utf-8")))
    sse_tot = sse_out = sse_in = 0.0
    px_tot = px_out = px_in = 0
    for r in rows:
        tot_p = int(float(r["outside_box_total_pixels"]))
        out_p = int(float(r["outside_box_valid_pixels"]))
        box_p = int(float(r["box_pixels"]))
        row_sse_tot = (10.0 ** (-float(r["psnr"]) / 10.0)) * float(tot_p * 3)
        row_sse_out = (10.0 ** (-float(r["psnr_outside_box"]) / 10.0)) * float(out_p * 3)
        row_sse_in = max(0.0, row_sse_tot - row_sse_out)
        sse_tot += row_sse_tot
        sse_out += row_sse_out
        sse_in += row_sse_in
        px_tot += tot_p
        px_out += out_p
        px_in += box_p
    mse_out = sse_out / max(1, px_out * 3)
    mse_in = sse_in / max(1, px_in * 3)
    mse_all = sse_tot / max(1, px_tot * 3)
    return {
        "n_frames": len(rows),
        "box_area_frac": float(px_in) / float(max(1, px_tot)),
        "sse_inside_frac": sse_in / max(1e-12, sse_tot),
        "sse_outside_frac": sse_out / max(1e-12, sse_tot),
        "mse_full": mse_all,
        "mse_outside_box": mse_out,
        "mse_inside_box": mse_in,
        "pooled_psnr_full": -10.0 * math.log10(max(mse_all, 1e-12)),
        "pooled_psnr_outside_box": -10.0 * math.log10(max(mse_out, 1e-12)),
        "pooled_psnr_inside_box": -10.0 * math.log10(max(mse_in, 1e-12)),
    }


def _schedule_audit_arm(arm_dir: Path) -> Dict[str, Any]:
    lc_rows = [r for r in csv.DictReader((arm_dir / "model/frame_lifecycle.csv").open(encoding="utf-8")) if r["split"] == "train"]
    fg_rows = list(csv.DictReader((arm_dir / "eval_stage2_m3dgr/forgetting_per_frame.csv").open(encoding="utf-8")))
    summary = json.loads((arm_dir / "eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json").read_text(encoding="utf-8"))
    by_uid = {int(r["frame_uid"]): r for r in lc_rows}
    pre_upds: List[float] = []
    rep_upds: List[float] = []
    leaves: List[float] = []
    finals: List[float] = []
    for f in fg_rows:
        uid = int(f["uid"])
        lc = by_uid.get(uid)
        if lc is None:
            continue
        rep = float(f["replays_after_leave"])
        tot = float(lc["n_updates"])
        pre_upds.append(tot - rep)
        rep_upds.append(rep)
        leaves.append(float(f["psnr_leave"]))
        finals.append(float(f["psnr_final"]))
    all_upds = [float(r["n_updates"]) for r in lc_rows]
    sb = summary.get("sched_b2_adapter") or {}
    return {
        "train_kfs": len(lc_rows),
        "matched_evicted_kfs": len(pre_upds),
        "pre_exit_updates": _stats(pre_upds),
        "post_exit_replays": _stats(rep_upds),
        "total_updates_all_train": _stats(all_upds),
        "psnr_leave": _stats(leaves),
        "psnr_final": _stats(finals),
        "anchor_slots": sb.get("anchor_slots"),
        "tier_counts": (sb.get("scheduler") or {}).get("tier_counts"),
        "is_weights": sb.get("is_weights"),
        "evicted_zero_replay_rate": sb.get("evicted_zero_replay_rate"),
    }


def _uid_paired_diff(b0_dir: Path, bdg_dir: Path) -> Dict[str, Any]:
    def _load(d: Path) -> Dict[int, Dict[str, float]]:
        lc = {int(r["frame_uid"]): r for r in csv.DictReader((d / "model/frame_lifecycle.csv").open(encoding="utf-8")) if r["split"] == "train"}
        out = {}
        for f in csv.DictReader((d / "eval_stage2_m3dgr/forgetting_per_frame.csv").open(encoding="utf-8")):
            uid = int(f["uid"])
            if uid in lc:
                rep = float(f["replays_after_leave"])
                out[uid] = {
                    "pre": float(lc[uid]["n_updates"]) - rep,
                    "rep": rep,
                    "leave": float(f["psnr_leave"]),
                    "final": float(f["psnr_final"]),
                }
        return out

    a, b = _load(b0_dir), _load(bdg_dir)
    common = sorted(set(a) & set(b))
    return {
        "common_evicted_uids": len(common),
        "pre_exit_updates_bdg_minus_b0": _stats([b[u]["pre"] - a[u]["pre"] for u in common]),
        "post_exit_replays_bdg_minus_b0": _stats([b[u]["rep"] - a[u]["rep"] for u in common]),
        "psnr_leave_bdg_minus_b0": _stats([b[u]["leave"] - a[u]["leave"] for u in common]),
        "psnr_final_bdg_minus_b0": _stats([b[u]["final"] - a[u]["final"] for u in common]),
    }


def _traj_dt_sweep(est_tum: Path, gt_tum: Path) -> List[Dict[str, Any]]:
    ts, pos, quat = load_tum(str(est_tum))
    tmp = Path("/tmp/diag_ceiling_dt_sweep.tum")
    rows = []
    for dt in DT_SWEEP_SEC:
        with tmp.open("w", encoding="utf-8") as fh:
            for t, p, q in zip(ts, pos, quat):
                fh.write(f"{t + dt:.9f} {p[0]:.9f} {p[1]:.9f} {p[2]:.9f} {q[0]:.9f} {q[1]:.9f} {q[2]:.9f} {q[3]:.9f}\n")
        res = evaluate_trajectory(str(tmp), str(gt_tum), max_dt=0.02)
        rows.append({
            "dt_sec": dt,
            "matches": res.get("matches"),
            "ate_rmse_cm": float(res["ate_trans_m"]["rmse"]) * 100.0,
            "ate_median_cm": float(res["ate_trans_m"]["median"]) * 100.0,
        })
    return rows


def main() -> int:
    arms: Dict[str, Any] = {}
    paired: Dict[str, Any] = {}
    for seed in (1, 2, 3):
        for kind in ("b0", "bdg"):
            arm = f"d02_{kind}_s{seed}"
            d = SEED_DIR / arm
            arms[arm] = {
                "sse_partition": _sse_decomposition(d / "eval_stage2_m3dgr/per_image.csv"),
                "schedule": _schedule_audit_arm(d),
            }
        paired[f"s{seed}"] = _uid_paired_diff(SEED_DIR / f"d02_b0_s{seed}", SEED_DIR / f"d02_bdg_s{seed}")
    payload = {
        "schema": "diag-ceiling-r1-cpu-audit-v1",
        "arms": arms,
        "uid_paired_bdg_minus_b0": paired,
        "traj_dt_sweep_b0_s1": _traj_dt_sweep(SEED_DIR / "d02_b0_s1/model/trajectory_raw_odom.tum", D02_GT),
        "frontend_interface_findings": {
            "livmapper_lio_pub": "/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp:439 (handleLIO publishes /aft_mapped_to_init)",
            "livmapper_vio_no_odom_pub": "/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp:358 (handleVIO updates _state but publishes only cloud + image)",
            "vio_outlier_threshold": "/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml:46 (outlier_threshold=1000)",
            "half_res_scale": "/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/camera_pinhole_m3dgr.yaml:4 (scale=0.5 -> 320x240)",
        },
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"s1_b0_sse": arms["d02_b0_s1"]["sse_partition"], "s1_paired": paired["s1"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
