#!/usr/bin/env python3
"""Compare raw and refined trajectories on the same source timestamps in both arms."""
import argparse
import json
import math
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1.eval_oxf_pose_r1 import GT_TUM
from scripts.stage2_m3dgr.eval_stage2_m3dgr import D02_GT_TUM
from utils.traj_eval import evaluate_trajectory

TRAJECTORIES = {"raw": "trajectory_raw_odom.tum", "refined": "trajectory_refined.tum"}


def read_rows(path: Path) -> dict:
    rows = {}
    with path.open(encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            fields = line.split()
            if len(fields) != 8 or not all(math.isfinite(float(x)) for x in fields):
                raise ValueError(f"{path}:{i}: invalid TUM row")
            stamp = Decimal(fields[0])
            if stamp in rows:
                raise ValueError(f"{path}:{i}: duplicate source timestamp {stamp}")
            rows[stamp] = line
    return rows


def call_timing(model: Path) -> dict:
    summary = json.loads((model / "pose_refine_summary.json").read_text())
    health = json.loads((model / "slam_health_summary.json").read_text())
    calls = summary["refine_calls"]
    accepted = summary["accepted_count"]
    rejected = summary["rejected_count"]
    errors = health["refine_errors"]
    if accepted + rejected != calls or calls + errors != health["refine_attempts"]:
        raise ValueError(f"inconsistent refinement call counts at {model}")
    mean_ms = summary["elapsed_ms"]["mean"]
    return {
        "attempts": health["refine_attempts"], "errors": errors,
        "calls_with_stats": calls, "accepted": accepted, "rejected": rejected,
        "mean_ms_per_recorded_call": mean_ms,
        "recorded_total_sec_from_mean": None if mean_ms is None else calls * mean_ms / 1000.0,
        "per_frame_timing_available": False,
        "source": str(model / "pose_refine_summary.json"),
    }


def compare(dataset: str, baseline: Path, candidate: Path) -> dict:
    dirs = {"baseline": baseline, "candidate": candidate}
    rows = {(arm, kind): read_rows(path / "model" / filename)
            for arm, path in dirs.items() for kind, filename in TRAJECTORIES.items()}
    stamps = sorted(set.intersection(*(set(table) for table in rows.values())))
    gt = {"d02": D02_GT_TUM, "oxf": GT_TUM}[dataset]
    result = {"schema": "slam-pose-r2-paired-trajectories-v1", "dataset": dataset,
              "gt_tum": str(gt), "max_gt_dt_sec": 0.02, "rpe_delta_sec": 1.0,
              "four_way_timestamp_count": len(stamps),
              "common_source_timestamps": [str(stamp) for stamp in stamps],
              "arms": {}}
    with tempfile.TemporaryDirectory(prefix="slam_pose_r2_pair_") as td:
        for arm, path in dirs.items():
            metrics = {}
            for kind in TRAJECTORIES:
                table = rows[arm, kind]
                filtered = Path(td) / f"{arm}_{kind}.tum"
                filtered.write_text("".join(table[t] + "\n" for t in stamps))
                metrics[kind] = evaluate_trajectory(str(filtered), str(gt), max_dt=0.02, rpe_delta_sec=1.0)
            gains = {}
            for metric in ("ate_trans_m", "ate_rot_deg", "rpe_trans_m", "rpe_rot_deg"):
                raw = metrics["raw"][metric]["rmse"]
                refined = metrics["refined"][metric]["rmse"]
                gains[metric] = None if raw is None or refined is None else raw - refined
            result["arms"][arm] = {
                "run_dir": str(path), "all_source_rows": {k: len(rows[arm, k]) for k in TRAJECTORIES},
                "on_common_source_timestamps": metrics, "raw_minus_refined_rmse": gains,
                "all_call_timing": call_timing(path / "model"),
            }
    paired = result["arms"]
    ref = paired["baseline"]["on_common_source_timestamps"]["raw"]
    result.update(gt_rows=ref["gt_total"], gt_matches=ref["matches"],
                  valid_rpe_pairs=ref["rpe_trans_m"]["pairs"])
    base_gain = paired["baseline"]["raw_minus_refined_rmse"]["ate_trans_m"]
    cand_gain = paired["candidate"]["raw_minus_refined_rmse"]["ate_trans_m"]
    result["candidate_minus_baseline_ate_gain_m"] = (
        None if cand_gain is None or base_gain is None else cand_gain - base_gain
    )
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dataset", choices=("d02", "oxf"))
    ap.add_argument("baseline", type=Path)
    ap.add_argument("candidate", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    result = compare(args.dataset, args.baseline, args.candidate)
    payload = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
    if args.out is None:
        print(payload)
    else:
        with args.out.open("x", encoding="utf-8") as f:
            f.write(payload + "\n")
    return 0 if result["gt_matches"] >= 3 and result["valid_rpe_pairs"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
