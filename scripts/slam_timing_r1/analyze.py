#!/usr/bin/env python3
"""Check the bounded SLAM-TIMING-R1 pair using archived CPU-readable artifacts."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import mean


EXPOSURE_SEC = 140
DEADLINE_SEC = 160
PROFILE_DELAY_SEC = 90
PROFILE_ATTEMPTS = 200
MIN_VALID = 100
NS = 1_000_000_000
HOST = (
    "select_lock_ms", "render_prep_ms", "post_render_ms", "loss_ms",
    "backward_host_ms", "optimizer_ms", "r4_ms", "maintenance_ms", "tail_ms",
    "other_ms",
)
GPU = ("raster_gpu_ms", "backward_gpu_ms")


def read_json(path):
    return json.loads(path.read_text())


def read_jsonl(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream]


def check(condition, message, gaps):
    if not condition:
        gaps.append(message)


def published_input(root, gaps):
    handshake = read_json(root / "handshake_report.json")
    release = read_json(root / "release_plan.json")
    provenance = read_jsonl(root / "bag_provenance.jsonl")
    indices = [row["bag_record_index"] for row in provenance]
    check(handshake["phase"] == "complete" and not handshake["failure"]
          and handshake["window_stopped"]
          and handshake["window_expected_published_total"] == len(indices)
          and handshake["published_indices"] == indices
          and handshake["published_total"] == len(indices)
          and len(indices) == len(set(indices)) > 0,
          "publisher handshake and record manifest do not corroborate publication", gaps)
    check(release["rate"] == 1 and release["target_progress_sec"] == EXPOSURE_SEC
          and provenance and max(row["bag_progress_sec"] for row in provenance)
          >= EXPOSURE_SEC - 0.1,
          "published records do not cover the requested source interval", gaps)
    # Remove run labels from the ordered publication manifest. The bag path
    # and optional publisher-provided bag hash are compared separately.
    digest = hashlib.sha256()
    for row in provenance:
        digest.update(json.dumps({k: v for k, v in row.items() if k != "run_id"},
                                 sort_keys=True).encode() + b"\n")
    return {
        "records": len(indices), "publication_sha256": digest.hexdigest(),
        "bag_path": release["bag_path"], "bag_sha256": release["bag_sha256"],
        "last_source_progress_sec": max(row["bag_progress_sec"] for row in provenance),
    }


def verified_updates(events, gaps):
    events_by_id = {row["event_id"]: row for row in events}
    check(len(events_by_id) == len(events), "duplicate ledger event IDs", gaps)
    syncs = defaultdict(list)
    for row in events:
        if row["stage"] == "optimizer_sync_completed":
            syncs[row["iteration"]].append(row)
    updates = {}
    seen = set()
    for row in events:
        if row["stage"] != "optimizer_completed":
            continue
        iteration = row["iteration"]
        verification = events_by_id.get(row["optimizer_verification_event_id"], {})
        sync = syncs[iteration][0] if len(syncs[iteration]) == 1 else {}
        valid = (
            iteration not in seen
            and verification.get("stage") == "optimizer_step_verified"
            and verification.get("iteration") == iteration
            and verification.get("step_token") == row["step_token"]
            and row.get("completion_evidence") == verification.get("completion_evidence")
            and verification.get("completion_evidence") == "cuda_event_synchronize"
            and row.get("finite_loss") is True
            and row.get("effective_gradient") is True
            and sync.get("in_window") is True
            and sync.get("contaminated") is False
            and sync.get("completion_evidence") == "torch_cuda_synchronize"
            and sync["submit_monotonic_ns"] <= verification["monotonic_ns"]
            <= row["monotonic_ns"] <= sync["completion_monotonic_ns"]
        )
        if valid:
            updates[iteration] = sync["completion_monotonic_ns"]
        else:
            check(False, f"unverified or duplicate optimizer completion at iteration {iteration}", gaps)
        seen.add(iteration)
    return updates


def arm(root):
    gaps = []
    result = read_json(root / "run_result.json")
    gate = read_json(root / "model/stop_gate/stop_gate.json")
    terminal = read_json(root / "model/tmr_r3/terminal/manifest.json")
    gpu = read_json(root / "gpu_telemetry_summary.json")
    cred = read_json(root / "model/cred_d2_summary.json")["latency"]
    integrity = read_json(root / "r4/integrity_service.json")
    events = read_jsonl(root / "r4/events.jsonl")
    plan = published_input(root, gaps)
    check(result["status"] == "ok" and result["train_rc"] == result["publisher_rc"] == 0
          and not result.get("wall_timeout"), "trainer or publisher failed", gaps)
    ready = gate["ready_ns"]
    end = ready + EXPOSURE_SEC * NS
    stage_events = defaultdict(list)
    for row in events:
        stage_events[row["stage"]].append(row)
    check([row["monotonic_ns"] for row in stage_events["ready"]] == [ready],
          "stop gate and ledger disagree about ready", gaps)
    stops = stage_events["measurement_stop"]
    check(len(stops) == 1 and stops[0]["monotonic_ns"] >= end
          and not stops[0].get("shutdown_incomplete") and gate["cutoff_ns"] >= end
          and gate["deadline_ns"] - ready == DEADLINE_SEC * NS
          and len(stage_events["run_end"]) == 1
          and stage_events["run_end"][0]["monotonic_ns"] >= gate["deadline_ns"],
          "train did not cover the full online denominator with clean termination", gaps)
    drains = stage_events["optimizer_submit_drained"]
    check(len(drains) == 1 and drains[0]["pending"] == 0 and not drains[0]["pending_tokens"],
          "optimizer submit ledger did not drain", gaps)
    check(not integrity["integrity"]["errors"] and not integrity["late_events"]["count"],
          "ledger integrity errors or late events", gaps)
    check(gate["enabled"] and gate["bound"] and gate["closed"] and gate["state"] == "CLOSED"
          and not any(gate[key] for key in ("active_count", "active_at_deadline"))
          and not any(gate["counts"][key] for key in (
              "aborted", "failed", "unknown_completion",
              "completion_after_d", "rejected_after_d")),
          "stop gate has active, invalid or late work", gaps)
    check(terminal["stop_gate_valid"] and not terminal["ingest_alive"]
          and terminal["receipt_status"] == "complete",
          "terminal manifest does not confirm clean writer/ingest completion", gaps)
    boundary = terminal["information_boundary"]
    pending = boundary["pending_observed"]
    check(set(pending) == {"rgb", "cloud"} and not any(pending.values()),
          "terminal provider-observed RGB/cloud backlog failed to drain", gaps)

    train_log = (root / "train.log").read_text(errors="replace")
    check(not re.search(r"out of memory|outofmemoryerror|cuda_error_out_of_memory",
                        train_log, re.I), "out-of-memory indication", gaps)
    queue_samples = [int(x) for x in re.findall(r"keyframe queue=(\d+)", train_log)]
    queues = defaultdict(list)
    for row in stage_events["enqueued"]:
        queues[row["topic"]].append(row["queue_size"])
    update_times = verified_updates(events, gaps)

    reserved = float(gpu["torch_cuda_peaks_mib"]["max_reserved_mib"])
    sampled_peak = float(gpu["peak_vram_mib"])
    check(0 < reserved <= 4608 and 0 < sampled_peak <= 6144 and gpu["sample_count"] > 0,
          "VRAM cap or sampling gate failed", gaps)
    check(gpu["active_throttle_mode"] == "external_hw_lock"
          and gpu["power_limit_w"] == 100 and 0 < gpu["max_graphics_clock_mhz"] <= 1455,
          "inherited power/clock gate failed", gaps)
    check(cred["n"] > 0 and 0 < float(cred["p95_ms"]) <= 20,
          "credibility P95 gate failed", gaps)
    count = sum(ready <= ts < end for ts in update_times.values())
    budget_count = sum(ready <= ts < gate["deadline_ns"] for ts in update_times.values())
    check(count > 0, "no verified completions in the online denominator", gaps)
    return {
        "gap": gaps, "input": plan, "ready_ns": ready,
        "wall_sec": result["wall_sec"], "completion_count": count,
        "updates_per_sec": count / EXPOSURE_SEC,
        "ready_to_deadline_completion_count": budget_count,
        "ready_to_deadline_budget_updates_per_sec": budget_count / DEADLINE_SEC,
        "measurement_stop_offset_sec": (stops[0]["monotonic_ns"] - ready) / NS
        if len(stops) == 1 else None,
        "active_at_admission_cutoff": gate["active_at_cutoff"],
        "drained_completions_after_admission_cutoff": gate["counts"]["completion_after_c"],
        "ledger_stages": dict(Counter(row["stage"] for row in events)),
        "queue": {
            "keyframe_log_samples": len(queue_samples),
            "keyframe_log_last": queue_samples[-1] if queue_samples else None,
            "keyframe_log_max": max(queue_samples, default=None),
            "max_enqueue_size": {topic: max(values) for topic, values in queues.items()},
            "last_enqueue_size": {topic: values[-1] for topic, values in queues.items()},
            "optimizer_pending": drains[0]["pending"] if len(drains) == 1 else None,
            "ledger_max_observed_queue_size": integrity["max_observed_queue_size"],
            "provider_pending_at_terminal": pending,
            "upstream_coverage": boundary["pending_before_target"],
        },
        "vram_peak_sampled_mib": sampled_peak, "vram_peak_reserved_mib": reserved,
        "cred_p95_ms": cred["p95_ms"],
    }, update_times


def profile(root, ready, updates):
    summary = read_json(root / "profile_summary.json")
    with (root / "profile_attempts.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    gap = []
    iterations = [int(row["iteration"]) for row in rows]
    starts = [int(row["cycle_mono_ns"]) for row in rows]
    check(summary["attempts"] == summary["attempts_target"] == len(rows) == PROFILE_ATTEMPTS
          and summary["complete"] and len(set(iterations)) == len(rows)
          and all(a < b for a, b in zip(starts, starts[1:])),
          "profile did not record 200 distinct chronological attempts", gap)
    check(summary["ready_ns"] == ready
          and summary["start_delay_sec"] == PROFILE_DELAY_SEC
          and summary["first_attempt_mono_offset_sec"] is not None
          and summary["last_attempt_mono_offset_sec"] is not None
          and summary["first_attempt_mono_offset_sec"] >= PROFILE_DELAY_SEC
          and summary["last_attempt_mono_offset_sec"] <= EXPOSURE_SEC
          and all(
              start < ready + EXPOSURE_SEC * NS
              and start + float(row["cycle_ms"]) * 1e6 >= ready + PROFILE_DELAY_SEC * NS
              for start, row in zip(starts, rows)
          ),
          "profile attempt timestamps are outside the registered window", gap)
    marked = {int(row["iteration"]) for row in rows if row["valid_completion"] in ("1", "True")}
    ledger = set(iterations) & updates.keys()
    check(marked == ledger and len(marked) == summary["valid_completions"],
          "profile valid completion labels disagree with the optimizer ledger", gap)
    valid_rows = []
    complete_iterations = set()
    point_counts = []
    exclusions = Counter()
    for row, start in zip(rows, starts):
        iteration = int(row["iteration"])
        if iteration not in (marked & ledger):
            exclusions[row.get("skip_reason") or "no verified effective completion"] += 1
            continue
        values = {key: float(row[key] or "nan")
                  for key in ("cycle_ms", *HOST, *GPU, "r4_digest_ms")}
        if not all(math.isfinite(value) for value in values.values()):
            exclusions["missing or non-finite timing"] += 1
            continue
        if min(values[key] for key in ("cycle_ms", *GPU)) <= 0:
            exclusions["missing or non-positive cycle/CUDA timing"] += 1
            continue
        if (min(values[key] for key in (*HOST, "r4_digest_ms")) < 0
                or not math.isclose(sum(values[key] for key in HOST), values["cycle_ms"],
                                    abs_tol=1e-6)
                or values["r4_digest_ms"] > values["optimizer_ms"]):
            exclusions["host segment closure failed"] += 1
            continue
        if not start <= updates[iteration] <= start + values["cycle_ms"] * 1e6 + 2:
            exclusions["ledger completion outside cycle"] += 1
            continue
        values["optimizer_ms"] -= values["r4_digest_ms"]
        values["r4_ms"] += values["r4_digest_ms"]
        complete_iterations.add(iteration)
        point_counts.append(int(row["n_points"]))
        valid_rows.append(values)
    check(len(valid_rows) >= MIN_VALID, "fewer than 100 complete valid profiled updates", gap)
    result = {
        "gap": gap, "attempt_count": len(rows), "valid_completion_count": len(marked & ledger),
        "complete_metric_rows": len(valid_rows),
        "excluded_rows_by_reason": dict(exclusions),
        "gaussian_count_range": [min(point_counts), max(point_counts)] if point_counts else None,
        "first_attempt_offset_sec": summary["first_attempt_mono_offset_sec"],
        "last_attempt_offset_sec": summary["last_attempt_mono_offset_sec"],
    }
    if not gap:
        sync_rows = read_jsonl(root.parent / "r4/events.jsonl")
        lock_waits = [row["lock_request_to_acquire_ns"] / 1e6 for row in sync_rows
                      if row["stage"] == "optimizer_sync_completed"
                      and row["iteration"] in complete_iterations]
        result["cycle_mean_ms"] = mean(row["cycle_ms"] for row in valid_rows)
        result["host_mean_ms"] = {key: mean(row[key] for row in valid_rows) for key in HOST}
        result["cuda_event_mean_ms"] = {key: mean(row[key] for row in valid_rows) for key in GPU}
        result["ledger_lock_request_to_acquire_mean_ms"] = mean(lock_waits)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--baseline", default="d02_baseline")
    parser.add_argument("--profile", default="d02_profile")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    def collect(function, *params):
        try:
            return function(*params)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            missing = {"gap": [f"{params[0]}: {exc}"]}
            return (missing, {}) if function is arm else missing

    baseline, baseline_updates = collect(arm, args.root / args.baseline)
    profiled, updates = collect(arm, args.root / args.profile)
    measurements = collect(profile, args.root / args.profile / "profile",
                           profiled.get("ready_ns"), updates)
    gaps = [f"{name}: {gap}" for name, result in (
        ("baseline", baseline), ("profile arm", profiled), ("profile attempts", measurements))
            for gap in result["gap"]]
    try:
        batch = read_jsonl(args.root / "batch.jsonl")
        completed = [row for row in batch if row["event"] == "batch_complete"]
        batch_elapsed = completed[0]["elapsed_seconds"] if len(completed) == 1 else None
        check(batch and batch[-1]["event"] == "batch_complete"
              and batch_elapsed is not None and 0 < batch_elapsed <= 720,
              "batch did not confirm successful gate checks within 720 seconds", gaps)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        batch_elapsed = None
        gaps.append(f"batch termination evidence unavailable: {exc}")
    bias = None
    budget_bias = None
    matched = None
    if "input" in baseline and "input" in profiled:
        check(baseline["input"] == profiled["input"], "published input identities differ", gaps)
        check(baseline["wall_sec"] + profiled["wall_sec"] <= 720,
              "combined arm wall duration exceeds 720 seconds", gaps)
        if baseline["completion_count"]:
            bias = profiled["completion_count"] / baseline["completion_count"] - 1
            check(abs(bias) <= 0.1, "absolute completion-rate deviation exceeds 10%", gaps)
        if baseline["ready_to_deadline_completion_count"]:
            budget_bias = (profiled["ready_to_deadline_completion_count"]
                           / baseline["ready_to_deadline_completion_count"] - 1)
        first = measurements.get("first_attempt_offset_sec")
        last = measurements.get("last_attempt_offset_sec")
        if first is not None and last is not None and PROFILE_DELAY_SEC <= first < last <= EXPOSURE_SEC:
            matched = {"start_offset_sec": first, "end_offset_sec": last}
            for name, result, times in (("baseline", baseline, baseline_updates),
                                        ("profile", profiled, updates)):
                count = sum(first * NS <= ts - result["ready_ns"] < last * NS
                            for ts in times.values())
                matched[f"{name}_count"] = count
                matched[f"{name}_updates_per_sec"] = count / (last - first)
            if matched["baseline_count"]:
                matched["profile_rate_relative_deviation"] = (
                    matched["profile_count"] / matched["baseline_count"] - 1)
    if gaps:
        for key in ("cycle_mean_ms", "host_mean_ms", "cuda_event_mean_ms",
                    "ledger_lock_request_to_acquire_mean_ms"):
            measurements.pop(key, None)
    output = json.dumps({
        "schema": "slam-timing-r1-analysis-v1", "passed": not gaps, "gaps": gaps,
        "online_window": "[ready, ready + 140 s) by host monotonic time",
        "completion_definition": "Distinct iterations with finite loss, effective gradient, "
        "a linked CUDA completion receipt and uncontaminated optimizer sync.",
        "profile_average_definition": "Arithmetic means over complete ledger-matched rows. "
        "Exclusive host segments and independent CUDA event times may overlap.",
        "online_exposure_sec": EXPOSURE_SEC, "baseline": baseline, "profile_arm": profiled,
        "profile_rate_relative_deviation": bias,
        "ready_to_deadline_budget_sec": DEADLINE_SEC,
        "batch_elapsed_sec": batch_elapsed,
        "ready_to_deadline_rate_relative_deviation": budget_bias,
        "matched_profile_window": matched, "profile": measurements,
    }, indent=2, allow_nan=False) + "\n"
    if args.out:
        args.out.write_text(output)
    else:
        print(output, end="")
    return int(bool(gaps))


if __name__ == "__main__":
    raise SystemExit(main())
