#!/usr/bin/env python3
"""Run CLOUD-BATCH-R1 D02 training and terminal fixed40 evaluation."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r2.run_batch import TelemetryGateError, check_clock, check_training
from scripts.slam_pose_r3.run_batch import check_deadline, check_service, run_stage, write_json
from scripts.slam_timing_r1 import run as timing
from scripts.stage2_m3dgr.eval_stage2_m3dgr import (
    _eval_fixed40_and_forgetting,
    _load_terminal_checkpoint,
)

ENTRY = str(Path(__file__).resolve())
UNIT = "cloud-batch-r1.service"
CONTINUE_UNIT = "cloud-batch-r1-continue.service"
CONTINUE_RUNTIME = "8min 40s"
CONTINUE_RUNTIME_SECONDS = 520
CONTINUE_SUPERVISOR_SECONDS = 514
TOTAL_BUDGET_SECONDS = 720
DEST = ROOT / "output/graduation/cloud_batch_r1"
WORK = Path("/dev/shm/cloud_batch_r1")
ARMS = {"d02_500": 500, "d02_1000": 1000}
FLAG = "--cloud_batch_min_points"
CAP = timing.CAP
VRAM_MIB = 6144
SUPERVISOR_SECONDS = timing.SUPERVISOR_SECONDS
REFERENCE_ARM = timing.REFERENCE_ARM
REFERENCE = timing.DEST / "d02_baseline"
previous = timing.previous
read_json = timing.read_json


def emit(event, **fields):
    row = dict(utc=previous._now_utc(), event=event, **fields)
    log = "continue_batch.jsonl" if os.environ.get("CLOUD_BATCH_CONTINUE") == "1" else "batch.jsonl"
    with (DEST / log).open("a", encoding="utf-8") as stream:
        print(json.dumps(row, allow_nan=False), file=stream, flush=True)
    print(row, flush=True)


def git_state():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True, timeout=10).strip()

    return {
        "head": git("rev-parse", "HEAD"),
        "status": git(
            "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=untracked",
            "--", "train_slam.py", "ros_bridge.py", "replay_bridge.py", "arguments", "scene",
            "utils", "gaussian_renderer", "scripts", "submodules",
        ),
    }


def input_state():
    seq = previous.SEQUENCES["d02"]
    manifest = seq["input_dir"] / "fixed40_eval_manifest.json"
    cameras = read_json(manifest)["cameras"]
    identities = [
        [int(row[key]) for key in ("fixed_ordinal", "frame_index", "record_index")]
        for row in cameras
    ]
    if len(identities) != 40 or any(len({row[i] for row in identities}) != 40 for i in range(3)):
        raise ValueError("fixed40 manifest must identify 40 distinct held-out frames")
    metadata = [
        seq["calib_yaml"], seq["fastlivo_config"], seq["eval_boxes"], manifest,
        seq["input_dir"] / "derived_bag_manifest.json",
        seq["input_dir"] / "identity_split.json",
        *(seq["gt_dir"] / f"fixed_{ordinal:02d}.npy" for ordinal, _, _ in identities),
    ]
    bag = seq["bag"]
    stat = bag.stat()
    if stat.st_size != read_json(metadata[4])["bag_size_bytes"]:
        raise ValueError("bag size differs from the derived bag manifest")
    return {
        "bag_path": str(bag),
        "bag_size_bytes": stat.st_size,
        "bag_mtime_ns": stat.st_mtime_ns,
        "bag_inode": stat.st_ino,
        "metadata_sha256": {str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                            for path in metadata},
        "fixed40_identities": identities,
    }


def commands_for(arm):
    work = WORK / arm
    run_id = f"cloud_batch_r1_{arm}"
    cmd = previous.build_arm_commands(REFERENCE_ARM, work, run_id, max_gaussians=CAP)
    cmd["train"][cmd["train"].index("--run-script") + 1] = ENTRY
    for key in ("train", "train_slam_args"):
        cmd[key].extend([FLAG, str(ARMS[arm])])
    cmd.update(schema="cloud-batch-r1-commands-v1", arm=arm)
    return cmd


def eval_command(arm, train_command):
    # Keep evaluator GPU telemetry under the same laptop guard as training.
    cmd = train_command["train"]
    evaluator = cmd[:cmd.index("--")]
    folder = DEST / arm
    for option, filename in (
        ("--telemetry-jsonl", "eval_gpu_telemetry.jsonl"),
        ("--summary-json", "eval_gpu_telemetry_summary.json"),
    ):
        evaluator[evaluator.index(option) + 1] = str(folder / filename)
    return [*evaluator, "--", "--_eval-arm", arm]


def preflight():
    check = previous.preflight_arm(REFERENCE_ARM, CAP, dry_run=True)
    if not check["ok"]:
        raise ValueError(f"D02 input preflight failed {check['problems']}")
    if f"parser.add_argument('{FLAG}'" not in previous.TRAIN_SCRIPT.read_text(encoding="utf-8"):
        raise ValueError(f"training parser does not accept {FLAG}")
    historical = read_json(REFERENCE / "commands.json")
    expected = timing.normalize(historical, timing.WORK / "d02_baseline")
    expected["train"][expected["train"].index("--run-script") + 1] = ENTRY
    arms = {}
    for arm, threshold in ARMS.items():
        cmd = commands_for(arm)
        actual = timing.normalize(cmd, WORK / arm)
        for key in ("train", "train_slam_args"):
            if actual[key][-2:] != [FLAG, str(threshold)] or FLAG in actual[key][:-2]:
                raise ValueError(f"{arm} has incorrect threshold arguments")
            del actual[key][-2:]
        if actual != expected:
            raise ValueError(f"{arm} differs from the timing baseline outside the batch threshold")
        arms[arm] = {"commands": cmd, "eval": eval_command(arm, cmd)}
    return {
        "schema": "cloud-batch-r1-preflight-v1",
        "git": git_state(),
        "historical_commands": str(REFERENCE / "commands.json"),
        "reference_match": True,
        "inputs": input_state(),
        "arms": arms,
        "total_service_seconds": timing.TOTAL_SECONDS,
        "service_stop_seconds": timing.STOP_SECONDS,
        "supervisor_seconds": SUPERVISOR_SECONDS,
    }


def live_plan():
    if not os.environ.get("INVOCATION_ID"):
        raise ValueError(f"run through {UNIT}")
    name = "continue_preflight.json" if os.environ.get("CLOUD_BATCH_CONTINUE") == "1" else "preflight.json"
    plan = read_json(DEST / name)
    if os.environ["INVOCATION_ID"] != plan["invocation_id"] or git_state() != plan["git"]:
        raise ValueError("live invocation or code revision changed since preflight")
    return plan


def train_entry(script, args):
    plan = live_plan()
    work = Path(args[args.index("-m") + 1]).parent
    command = read_json(work / "commands.json")
    if command != plan["arms"][command["arm"]]["commands"]:
        raise ValueError("recorded command differs from batch preflight")
    if script != str(previous.TRAIN_SCRIPT) or command["train_slam_args"] != args:
        raise ValueError("executing training arguments differ from batch preflight")
    write_json(work / "executed_training.json", {"argv": [script, *args]})
    return previous._prewarm_and_exec_script(script, args)


def run_arm(arm):
    planned = live_plan()["arms"][arm]["commands"]
    if commands_for(arm) != planned:
        raise ValueError(f"{arm} launch differs from batch preflight")
    return previous._run_live(REFERENCE_ARM, planned["run_id"], WORK / arm, DEST / arm,
                              CAP, commands=planned, env=timing._ros_env())


def evaluate(arm):
    plan = live_plan()
    folder = DEST / arm
    if read_json(folder / "eval_command.json")["argv"] != plan["arms"][arm]["eval"]:
        raise ValueError("recorded evaluator command differs from preflight")
    audit = read_json(folder / "leak_audit.json")
    if (audit["status"] != "clean" or audit["leaks_detected"]
            or not all(audit["checked"].values()) or not audit["test_identities_count"]):
        raise ValueError(f"{arm} has no successful identity audit")
    out = folder / "eval_stage2_m3dgr"
    out.mkdir(exist_ok=False)
    ckpt = _load_terminal_checkpoint(folder)
    fixed40, _, iteration, count = _eval_fixed40_and_forgetting(
        REFERENCE_ARM, folder, out, ckpt, include_forgetting=False,
    )
    with (out / "per_image.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    identities = [[int(row[key]) for key in ("fixed_ordinal", "frame_index", "record_index")]
                  for row in rows]
    if (identities != plan["inputs"]["fixed40_identities"] or len(rows) != fixed40["n_frames"]
            or not all(math.isfinite(float(row["psnr"])) for row in rows)):
        raise ValueError("fixed40 scores or identities are incomplete")
    if not 0 < count <= CAP:
        raise ValueError(f"{arm} terminal map size outside the declared cap")
    write_json(out / "stage2_m3dgr_arm_summary.json", {
        "schema": "cloud-batch-r1-fixed40-v1", "arm": arm, "checkpoint": str(ckpt),
        "terminal_iteration": iteration, "terminal_N": count, "fixed40": fixed40,
        "leak_audit": audit, "hard_stops": [], "hard_stop_triggered": False,
    })
    return 0


def check_artifacts(arm, folder, planned, *, expected_head, continue_batch=False):
    result = read_json(folder / "run_result.json")
    if (result["status"] != "ok" or result["arm"] != arm or result.get("wall_timeout")
            or result["train_rc"] != 0 or result["publisher_rc"] != 0):
        raise ValueError(f"{arm} failed clean termination")
    if (read_json(folder / "commands.json") != planned
            or read_json(folder / "executed_training.json")["argv"]
            != [str(previous.TRAIN_SCRIPT), *planned["train_slam_args"]]):
        raise ValueError(f"{arm} executed training differs from batch preflight")
    audit = check_training(arm, folder, emit=emit, enforce_cred_p95=not continue_batch)
    write_json(folder / "leak_audit.json", audit)
    if continue_batch:
        p95 = read_json(folder / "model/cred_d2_summary.json")["latency"]["p95_ms"]
        gate = {"status": "pass" if p95 <= 20 else "fail", "p95_ms": p95, "limit_ms": 20}
        write_json(folder / "credibility_gate.json", gate)
        emit("credibility_gate", arm=arm, **gate)
    cfg = read_json(folder / "model/slam_cfg.json")
    controls = {
        "seed": 1,
        "pose_refine_mode": "off",
        "credible_edge_l1": False,
        "b7_defer_readbacks": False,
        "b7_profile": "",
        "cloud_batch_min_points": ARMS[arm],
    }
    if any(cfg.get(key) != value for key, value in controls.items()):
        raise ValueError(f"{arm} effective training controls differ from preflight")
    if cfg.pop("git_commit_hash") != expected_head:
        raise ValueError(f"{arm} training recorded the wrong code revision")
    del cfg["cloud_batch_min_points"]
    cfg = json.dumps(cfg, sort_keys=True).replace(str(WORK / arm), "{work}")
    cfg = cfg.replace(planned["run_id"], "{run_id}")
    report = read_json(folder / "handshake_report.json")
    expected_count = report["window_expected_published_total"]
    published = report["published_indices"]
    if (report["phase"] != "complete" or report["failure"] or not report["window_stopped"]
            or not expected_count or report["published_total"] != expected_count
            or len(published) != expected_count):
        raise ValueError(f"{arm} publisher did not complete the planned window")
    stop = read_json(folder / "model/stop_gate/stop_gate.json")
    terminal = read_json(folder / "model/tmr_r3/terminal/manifest.json")
    if (not stop["enabled"] or not stop["closed"] or stop["active_count"] != 0
            or any(stop["counts"][key] for key in ("completion_after_d", "failed", "unknown_completion"))
            or not terminal["stop_gate_valid"] or terminal["ingest_alive"]
            or terminal["receipt_status"] != "complete" or terminal["map_mutation_after_deadline"]
            or terminal["map_mutation_failed"]
            or any(terminal["information_boundary"]["pending_observed"].values())):
        raise ValueError(f"{arm} did not close the stop gate and drain observable work")
    return published, cfg


def check_gpu_summary(arm, stage, path):
    result = read_json(path)
    peak = result["peak_vram_mib"]
    cap = result["metadata"]["vram_cap"]
    if (result["sample_count"] <= 0 or not 0 < peak <= VRAM_MIB
            or result["active_throttle_mode"] != "external_hw_lock"
            or not cap["applied"] or cap["vram_limit_mib"] != VRAM_MIB
            or not 0 < result["max_graphics_clock_mhz"] <= 1455):
        raise ValueError(f"{arm} {stage} GPU telemetry gate failed")
    emit("gpu_checks", arm=arm, stage=stage, peak_vram_mib=peak,
         samples=result["sample_count"], clock_max_mhz=result["max_graphics_clock_mhz"])


def first_service_duration(invocation_id):
    output = subprocess.check_output(
        ["journalctl", "--user", "-u", UNIT, "--no-pager", "-o", "json",
         f"USER_INVOCATION_ID={invocation_id}"],
        text=True, timeout=10,
    )
    entries = [json.loads(line) for line in output.splitlines()]
    starts = [row for row in entries if row["MESSAGE"].startswith("Starting ")]
    stops = [row for row in entries
             if row["MESSAGE"] == f"{UNIT}: Failed with result 'exit-code'."]
    if len(starts) != 1 or len(stops) != 1 or starts[0]["_BOOT_ID"] != stops[0]["_BOOT_ID"]:
        raise ValueError("the first service lacks a bounded journal interval")
    first, last = [int(row["__MONOTONIC_TIMESTAMP"]) for row in (starts[0], stops[0])]
    duration = (last - first) / 1e6
    if not 0 < duration <= 180:
        raise ValueError(f"unexpected first service duration {duration}")
    return {"seconds": duration, "start_mono_us": first, "stop_mono_us": last}


def continuation_preflight():
    initial = read_json(DEST / "preflight.json")
    log = (DEST / "batch.jsonl").read_bytes()
    rows = [json.loads(line) for line in log.splitlines()]
    events = ["batch_start", "stage_start", "stage_end", "train_checks", "batch_stop"]
    if ([row["event"] for row in rows] != events or rows[2]["returncode"] != 0
            or rows[0]["service"]["InvocationID"] != initial["invocation_id"]
            or rows[-1]["arm"] != "d02_500" or rows[-1]["stage"] != "train"
            or rows[-1]["reason"] != "d02_500 training gate failed"
            or not rows[3]["p95_ms"] > 20):
        raise ValueError("the initial service did not stop at the expected baseline gate")
    duration = first_service_duration(initial["invocation_id"])
    budget = 180 + CONTINUE_RUNTIME_SECONDS + timing.STOP_SECONDS
    if budget > TOTAL_BUDGET_SECONDS:
        raise ValueError("combined service bounds exceed the 720-second budget")
    plan = preflight()
    if plan["arms"] != initial["arms"] or plan["inputs"] != initial["inputs"]:
        raise ValueError("arms or inputs differ from the first service")
    first_head = initial["git"]["head"]
    second_head = plan["git"]["head"]
    subprocess.run(["git", "merge-base", "--is-ancestor", first_head, second_head],
                   cwd=ROOT, check=True, timeout=10)
    changed = subprocess.check_output(
        ["git", "diff", "--name-only", first_head, second_head], text=True, cwd=ROOT, timeout=10,
    ).splitlines()
    if set(changed) - {"scripts/cloud_batch_r1/run.py", "scripts/slam_pose_r2/run_batch.py"}:
        raise ValueError(f"code changes since the first service exceed supervisor/analysis scope {changed}")
    baseline = DEST / "d02_500"
    if (DEST / "d02_1000").exists() or any(
        (baseline / name).exists() for name in (
            "leak_audit.json", "credibility_gate.json", "eval_command.json", "eval_stage2_m3dgr",
        )
    ):
        raise FileExistsError("continuation artifacts already exist")
    return dict(plan, prior_service=duration, prior_head=first_head,
                supervisor_delta_paths=changed, combined_budget_upper_seconds=budget,
                prior_batch_sha256=hashlib.sha256(log).hexdigest(),
                prior_preflight_sha256=hashlib.sha256((DEST / "preflight.json").read_bytes()).hexdigest(),
                total_service_seconds=TOTAL_BUDGET_SECONDS,
                supervisor_seconds=CONTINUE_SUPERVISOR_SECONDS)


def main():
    internal = sys.argv[1:]
    if len(internal) >= 2 and internal[0] == "--_exec-script":
        return train_entry(internal[1], internal[2:])
    if len(internal) == 2 and internal[0] == "--_run-arm":
        return run_arm(internal[1])
    if len(internal) == 2 and internal[0] == "--_eval-arm":
        return evaluate(internal[1])

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Validate the paired plan on CPU.")
    parser.add_argument("--continue", dest="continue_batch", action="store_true",
                        help="Reuse the original 500-point run and execute the three remaining stages.")
    args = parser.parse_args()
    start = time.monotonic()
    continuation = args.continue_batch
    build_plan = continuation_preflight if continuation else preflight
    if args.dry_run:
        print(json.dumps(build_plan(), indent=2, sort_keys=True, allow_nan=False))
        return 0

    unit, runtime = (CONTINUE_UNIT, CONTINUE_RUNTIME) if continuation else (UNIT, timing.RUNTIME)
    service = check_service(unit, runtime=runtime)
    blocked_work = WORK / "d02_1000" if continuation else WORK
    if blocked_work.exists():
        raise FileExistsError(blocked_work)
    plan = build_plan()
    if plan["git"]["status"]:
        raise ValueError("batch requires committed training and evaluator code")
    if continuation:
        os.environ["CLOUD_BATCH_CONTINUE"] = "1"
        (DEST / "continue_batch.jsonl").touch(exist_ok=False)
        plan_name = "continue_preflight.json"
    else:
        DEST.mkdir(exist_ok=False, parents=True)
        plan_name = "preflight.json"
    deadline = start + plan["supervisor_seconds"]
    plan["invocation_id"] = service["InvocationID"]
    write_json(DEST / plan_name, plan)
    emit("batch_start", allowed_seconds=plan["total_service_seconds"], service=service)
    active = {}
    stage_seconds = {}
    try:
        baseline_checks = None
        if continuation:
            reused = DEST / "d02_500"
            baseline_checks = check_artifacts(
                "d02_500", reused, plan["arms"]["d02_500"]["commands"],
                expected_head=plan["prior_head"], continue_batch=True,
            )
            check_clock(reused / "gpu_telemetry.jsonl", 0, max_vram_mib=VRAM_MIB)
            check_gpu_summary("d02_500", "train", reused / "gpu_telemetry_summary.json")
            emit("reused_training", arm="d02_500", git_head=plan["prior_head"])
        for arm, spec in plan["arms"].items():
            folder = DEST / arm
            work = WORK / arm
            stages = ("eval",) if continuation and arm == "d02_500" else ("train", "eval")
            for stage in stages:
                prefix = "continue_" if continuation else ""
                log = DEST / f"{prefix}{arm}_{stage}.log"
                active = dict(arm=arm, stage=stage, log_path=str(log), work_dir=str(work),
                              artifact_dir=str(folder))
                emit("stage_start", **active)
                stage_start = time.monotonic()
                if stage == "train":
                    rc = run_stage([sys.executable, ENTRY, "--_run-arm", arm], log, deadline,
                                   work_dir=work, archive=folder, max_vram_mib=VRAM_MIB)
                else:
                    gpu = previous._check_gpu_lock_and_idle()
                    if not gpu["ok"]:
                        raise ValueError(f"GPU eval precheck failed {gpu}")
                    write_json(folder / "eval_command.json", {"arm": arm, "argv": spec["eval"]})
                    rc = run_stage(spec["eval"], log, deadline, max_vram_mib=VRAM_MIB,
                                   gpu_telemetry=folder / "eval_gpu_telemetry.jsonl",
                                   env=timing._ros_env())
                    write_json(folder / "eval_result.json", {"arm": arm, "returncode": rc})
                seconds = round(time.monotonic() - stage_start, 3)
                stage_seconds[f"{arm}_{stage}"] = seconds
                emit("stage_end", arm=arm, stage=stage, returncode=rc, elapsed_seconds=seconds)
                if rc:
                    raise RuntimeError(f"{arm} {stage} returned {rc}")
                if stage == "train":
                    checks = check_artifacts(
                        arm, folder, spec["commands"], expected_head=plan["git"]["head"],
                        continue_batch=continuation,
                    )
                    check_gpu_summary(arm, stage, folder / "gpu_telemetry_summary.json")
                    if baseline_checks is None:
                        baseline_checks = checks
                    else:
                        if checks[0] != baseline_checks[0]:
                            raise ValueError("arms published different bag record sequences")
                        if checks[1] != baseline_checks[1]:
                            raise ValueError("effective training configs differ outside the batch threshold")
                else:
                    check_gpu_summary(arm, stage, folder / "eval_gpu_telemetry_summary.json")
                check_deadline(deadline)
        if input_state() != plan["inputs"] or git_state() != plan["git"]:
            raise ValueError("inputs or code changed during the batch")
        check_deadline(deadline)
        elapsed = time.monotonic() - start
        budget = {}
        if continuation:
            elapsed += plan["prior_service"]["seconds"]
            budget = {
                "prior_service": plan["prior_service"],
                "combined_budget_upper_seconds": plan["combined_budget_upper_seconds"],
            }
        emit("batch_complete", published_records=len(baseline_checks[0]),
             elapsed_seconds=round(elapsed, 3), stage_seconds=stage_seconds, **budget)
    except BaseException as exc:
        if isinstance(exc, TelemetryGateError):
            active.update(telemetry_sample=exc.sample, telemetry_source=str(exc.path))
        emit("batch_stop", reason=str(exc), **active)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
