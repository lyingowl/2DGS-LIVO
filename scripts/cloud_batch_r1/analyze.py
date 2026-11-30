"""Compare the two archived D02 runs on the preregistered denominators."""
import argparse
import csv
import hashlib
import math
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import mean, median

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.slam_pose_r5.evaluate import identities
from scripts.slam_timing_r1 import analyze as timing


def stats(values):
    return ({"n": len(values), "mean": mean(values), "median": median(values),
             "p90": float(np.percentile(values, 90))} if values else {"n": 0})


def arm(folder, views):
    result, updates = timing.arm(folder)
    evaluation = folder / "eval_stage2_m3dgr"
    summary = timing.read_json(evaluation / "stage2_m3dgr_arm_summary.json")
    assert not summary["hard_stops"] and summary["leak_audit"]["status"] == "clean"
    with (evaluation / "per_image.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(views) == 40
    assert all(int(row[key]) == view[key] for row, view in zip(rows, views)
               for key in ("fixed_ordinal", "frame_index", "record_index"))
    scores = [float(row["psnr"]) for row in rows]
    assert all(map(math.isfinite, scores)) and math.isclose(mean(scores), summary["fixed40"]["psnr_mean"])
    result["terminal_gaussians"] = summary["terminal_N"]
    events = timing.read_jsonl(folder / "r4/events.jsonl")
    eval_gpu = timing.read_json(folder / "eval_gpu_telemetry_summary.json")
    result["evaluation_peak_vram_mib"] = eval_gpu["peak_vram_mib"]
    if not (eval_gpu["sample_count"] > 0 and 0 < eval_gpu["peak_vram_mib"] <= 6144):
        result["gap"].append("fixed40 evaluation lacks valid whole-card memory measurements")
    ready = result["ready_ns"]
    online = {i for i, ts in updates.items() if ready <= ts < ready + 140 * timing.NS}
    waits = [r["lock_request_to_acquire_ns"] / 1e6 for r in events
             if r["stage"] == "optimizer_sync_completed" and r["iteration"] in online]
    assert len(waits) == result["completion_count"]
    outcomes = [r for r in events if r["stage"] == "cloud_outcome"]
    outcome_counts = Counter(r["reason"] for r in outcomes)
    cloud_received = {r["occurrence_id"]: r["monotonic_ns"] for r in events
                      if r["stage"] == "cloud_received"}
    observer = timing.read_json(folder / "model/cloud_batch_regions.json")
    assert observer["cell_size_m"] == 2 and not observer["overflow"] and not observer["restored_map"]
    assert observer["batch_min_points"] == int(folder.name.split("_")[-1])
    counts = observer["counts"]
    batches = [dict(zip(observer["batch_fields"], row)) for row in observer["batches"]]
    writes = [row for row in batches if (row["added_points"] or 0) > 0]
    assert all(row["candidate_points"] >= observer["batch_min_points"] for row in batches)
    assert len(batches) == counts["batches_dispatched"]
    assert len(writes) == counts["positive_writes"]
    assert counts["write_attempts"] == counts["zero_add_writes"] + len(writes)
    assert sum(row["added_points"] for row in writes) == counts["added_points"]
    regions = {tuple(row[:3]): (row[3], row[4]) for row in observer["regions"]}
    assert len(regions) == len(observer["regions"])
    assert all(a > 0 and (b is None or b >= a) for a, b in regions.values())
    commit_delays = [(row["write_returned_mono_ns"] - row["first_candidate_mono_ns"]) / 1e6
                     for row in writes]
    result.update(batch_observer_counts=counts, terminal_pending_points=observer["terminal_pending_points"],
                  ingestion_lock_wait_ms=stats([v / 1e6 for v in observer["lock_wait_ns"]]),
                  batch_size_points=stats([r["candidate_points"] for r in batches]),
                  batch_fill_ms=stats([(r["dispatch_mono_ns"] - r["first_candidate_mono_ns"]) / 1e6
                                       for r in batches]),
                  terminal_provider_queue=observer["terminal_queue_size"],
                  observed_regions=len(regions), bootstrap_cells_excluded=observer["bootstrap_cells"],
                  first_insert_ms=stats([(b - a)/1e6 for a, b in regions.values() if b is not None]),
                  regions_without_insert=sum(b is None for _, b in regions.values()),
                  provider_stats=observer["provider_stats"])
    if observer["provider_stats"].get("last_error"):
        result["gap"].append("point-cloud ingest reported a processing error")
    if observer["terminal_queue_size"] or observer["terminal_pending_points"] >= observer["batch_min_points"]:
        result["gap"].append("input queue or a dispatchable point batch remains after shutdown")
    result["positive_writes_online"] = sum(
        ready <= r["write_returned_mono_ns"] < ready + 140 * timing.NS for r in writes)
    probe = timing.read_jsonl(folder / "frame_identity_probe.jsonl")
    drop = Counter(r.get("reason") for r in probe if r["event"] == "drop")
    result.update(psnr_mean_db=mean(scores), training_lock_wait_ms=stats(waits),
                  cloud_outcomes=dict(outcome_counts), cloud_received=len(cloud_received),
                  first_admitted_to_positive_write_ms=stats(commit_delays),
                  rgb_dropped_by_policy=dict(drop))
    return result, scores, regions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    batch = timing.read_jsonl(args.root / "batch.jsonl")
    if batch[-1]["event"] == "batch_stop":
        plan = timing.read_json(args.root / "continue_preflight.json")
        assert plan["prior_batch_sha256"] == hashlib.sha256((args.root / "batch.jsonl").read_bytes()).hexdigest()
        assert plan["prior_preflight_sha256"] == hashlib.sha256((args.root / "preflight.json").read_bytes()).hexdigest()
        batch = timing.read_jsonl(args.root / "continue_batch.jsonl")
        assert [(row["arm"], row["stage"]) for row in batch if row["event"] == "stage_start"] == [
            ("d02_500", "eval"), ("d02_1000", "train"), ("d02_1000", "eval")]
        assert batch[-1]["combined_budget_upper_seconds"] <= 720
    assert batch[-1]["event"] == "batch_complete" and 0 < batch[-1]["elapsed_seconds"] <= 720
    views = identities()
    base, first, regions_a = arm(args.root / "d02_500", views)
    candidate, second, regions_b = arm(args.root / "d02_1000", views)
    relative = candidate["updates_per_sec"] / base["updates_per_sec"] - 1
    deltas = [b-a for a, b in zip(first, second)]
    gates = {"speed": relative >= 0.1, "quality": mean(deltas) >= -0.1,
             "input_identity": base["input"] == candidate["input"],
             "runtime_constraints": not base["gap"] and not candidate["gap"]}
    shared = regions_a.keys() & regions_b.keys()
    paired = [cell for cell in shared if regions_a[cell][1] is not None and regions_b[cell][1] is not None]
    delays_a = [(regions_a[c][1] - regions_a[c][0]) / 1e6 for c in paired]
    delays_b = [(regions_b[c][1] - regions_b[c][0]) / 1e6 for c in paired]
    regions = {"observed_both": len(shared), "inserted_both": len(paired),
               "only_500_inserted_of_shared": sum(regions_a[c][1] is not None and regions_b[c][1] is None for c in shared),
               "only_1000_inserted_of_shared": sum(regions_b[c][1] is not None and regions_a[c][1] is None for c in shared),
               "shared_latency_500_ms": stats(delays_a), "shared_latency_1000_ms": stats(delays_b),
               "paired_delay_change_ms": stats([b-a for a, b in zip(delays_a, delays_b)])}
    result = {"arms": {"500": base, "1000": candidate}, "updates_rate_gain": relative,
              "region_comparison": regions, "quality_delta_db": stats(deltas), "quality_wins": sum(v > 0 for v in deltas),
              "per_view_delta_db": deltas, "gates": gates, "promote": all(gates.values()),
              "batch_seconds": batch[-1]["elapsed_seconds"]}
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
