#!/usr/bin/env python3
"""Run paired SLAM-POSE-R6 D02 training and terminal fixed40 evaluation."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.cloud_batch_r1 import run as cloud_batch
from scripts.slam_pose_r2.run_batch import TelemetryGateError, check_training
from scripts.slam_pose_r3.run_batch import check_deadline, check_service, run_stage, write_json
from scripts.slam_timing_r1 import run as timing
from scripts.stage2_m3dgr.eval_stage2_m3dgr import (
    _eval_fixed40_and_forgetting,
    _load_terminal_checkpoint,
)

ENTRY = str(Path(__file__).resolve())
UNIT = "slam-pose-r6.service"
RUNTIME = "17min 56s"
TOTAL_SECONDS = 1080
STOP_SECONDS = 4
SUPERVISOR_SECONDS = 1066
DEST = ROOT / "output/graduation/slam_pose_r6"
WORK = Path("/dev/shm/slam_pose_r6")
ARMS = ("d02_baseline", "d02_sidecar")
FLAG = "--map_loc_sidecar"
CAP = timing.CAP
VRAM_MIB = 6144
REFERENCE_ARM = timing.REFERENCE_ARM
REFERENCE = timing.DEST / "d02_baseline"
previous = timing.previous
read_json = timing.read_json


def emit(event, **fields):
    row = dict(utc=previous._now_utc(), event=event, **fields)
    with (DEST / "batch.jsonl").open("a", encoding="utf-8") as stream:
        print(json.dumps(row, allow_nan=False), file=stream, flush=True)
    print(row, flush=True)


def commands_for(arm):
    work = WORK / arm
    run_id = f"slam_pose_r6_{arm}"
    cmd = previous.build_arm_commands(REFERENCE_ARM, work, run_id, max_gaussians=CAP)
    cmd["train"][cmd["train"].index("--run-script") + 1] = ENTRY
    if arm == "d02_sidecar":
        for key in ("train", "train_slam_args"):
            cmd[key].append(FLAG)
    cmd.update(schema="slam-pose-r6-commands-v1", arm=arm)
    return cmd


def eval_command(arm, train_command):
    cmd = list(train_command["train"])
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
    train_source = previous.TRAIN_SCRIPT.read_text(encoding="utf-8")
    if f"parser.add_argument('{FLAG}'" not in train_source:
        raise ValueError(f"training parser does not accept {FLAG}")
    historical = read_json(REFERENCE / "commands.json")
    expected = timing.normalize(historical, timing.WORK / "d02_baseline")
    expected["train"][expected["train"].index("--run-script") + 1] = ENTRY
    blocked = ("--pose_refine_mode", "--credible_edge_l1", "--b7_defer_readbacks", "--cloud_batch_min_points")
    arms = {}
    for arm in ARMS:
        cmd = commands_for(arm)
        actual = timing.normalize(cmd, WORK / arm)
        if arm == "d02_sidecar":
            for key in ("train", "train_slam_args"):
                if actual[key][-1] != FLAG or FLAG in actual[key][:-1]:
                    raise ValueError(f"{arm} has incorrect {FLAG} arguments")
                del actual[key][-1]
        elif FLAG in actual["train"] or FLAG in actual["train_slam_args"]:
            raise ValueError(f"{arm} unexpectedly enables {FLAG}")
        if any(flag in cmd["train_slam_args"] for flag in blocked):
            raise ValueError(f"{arm} unexpectedly enables blocked flag in {blocked}")
        if actual != expected:
            raise ValueError(f"{arm} differs from timing baseline outside {FLAG}")
        arms[arm] = {"commands": cmd, "eval": eval_command(arm, cmd)}
    return {
        "schema": "slam-pose-r6-preflight-v1",
        "git": cloud_batch.git_state(),
        "historical_commands": str(REFERENCE / "commands.json"),
        "reference_match": True,
        "inputs": cloud_batch.input_state(),
        "arms": arms,
        "total_service_seconds": TOTAL_SECONDS,
        "service_stop_seconds": STOP_SECONDS,
        "supervisor_seconds": SUPERVISOR_SECONDS,
    }


def live_plan():
    if not os.environ.get("INVOCATION_ID"):
        raise ValueError(f"run through {UNIT}")
    plan = read_json(DEST / "preflight.json")
    if os.environ["INVOCATION_ID"] != plan["invocation_id"] or cloud_batch.git_state() != plan["git"]:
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
    return previous._run_live(
        REFERENCE_ARM, planned["run_id"], WORK / arm, DEST / arm,
        CAP, commands=planned, env=timing._ros_env(),
    )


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
    identities = [[int(row[key]) for key in ("fixed_ordinal", "frame_index", "record_index")] for row in rows]
    if (identities != plan["inputs"]["fixed40_identities"] or len(rows) != fixed40["n_frames"]
            or not all(math.isfinite(float(row["psnr"])) for row in rows)):
        raise ValueError("fixed40 scores or identities are incomplete")
    if not 0 < count <= CAP:
        raise ValueError(f"{arm} terminal map size outside the declared cap")
    write_json(out / "stage2_m3dgr_arm_summary.json", {
        "schema": "slam-pose-r6-fixed40-v1", "arm": arm, "checkpoint": str(ckpt),
        "terminal_iteration": iteration, "terminal_N": count, "fixed40": fixed40,
        "leak_audit": audit, "hard_stops": [], "hard_stop_triggered": False,
    })
    return 0


def check_artifacts(arm, folder, planned, *, expected_head):
    result = read_json(folder / "run_result.json")
    if (result["status"] != "ok" or result["arm"] != arm or result.get("wall_timeout")
            or result["train_rc"] != 0 or result["publisher_rc"] != 0):
        raise ValueError(f"{arm} failed clean termination")
    if (read_json(folder / "commands.json") != planned
            or read_json(folder / "executed_training.json")["argv"]
            != [str(previous.TRAIN_SCRIPT), *planned["train_slam_args"]]):
        raise ValueError(f"{arm} executed training differs from batch preflight")
    audit = check_training(arm, folder, emit=emit, enforce_cred_p95=False)
    write_json(folder / "leak_audit.json", audit)
    p95 = float(read_json(folder / "model/cred_d2_summary.json")["latency"]["p95_ms"])
    gate = {"status": "pass" if p95 <= 20.0 else "fail", "p95_ms": p95, "limit_ms": 20.0}
    write_json(folder / "credibility_gate.json", gate)
    emit("credibility_gate", arm=arm, **gate)

    cfg = read_json(folder / "model/slam_cfg.json")
    controls = {
        "seed": 1,
        "pose_refine_mode": "off",
        "credible_edge_l1": False,
        "b7_defer_readbacks": False,
        "b7_profile": "",
        "map_loc_sidecar": (arm == "d02_sidecar"),
    }
    if any(cfg.get(key) != value for key, value in controls.items()):
        raise ValueError(f"{arm} effective training controls differ from preflight")
    if cfg.pop("git_commit_hash") != expected_head:
        raise ValueError(f"{arm} training recorded the wrong code revision")
    cfg.pop("map_loc_sidecar", None)
    cfg_norm = json.dumps(cfg, sort_keys=True).replace(str(WORK / arm), "{work}").replace(planned["run_id"], "{run_id}")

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

    for req_tum in ("model/trajectory_raw_odom.tum", "model/trajectory_refined.tum"):
        if not (folder / req_tum).is_file():
            raise ValueError(f"{arm} missing {req_tum}")
    if arm == "d02_sidecar":
        for req in ("model/trajectory_sidecar.tum", "model/map_sidecar_loc_summary.json",
                    "model/map_sidecar_loc_frames.jsonl"):
            if not (folder / req).is_file():
                raise ValueError(f"{arm} missing {req}")
    return published, cfg_norm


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
    args = parser.parse_args()
    start = time.monotonic()
    plan = preflight()
    if args.dry_run:
        print(json.dumps(plan, indent=2, sort_keys=True, allow_nan=False))
        return 0

    service = check_service(UNIT, runtime=RUNTIME)
    if WORK.exists():
        raise FileExistsError(WORK)
    if DEST.exists():
        raise FileExistsError(DEST)
    if plan["git"]["status"]:
        raise ValueError("batch requires committed training and evaluator code")
    DEST.mkdir(exist_ok=False, parents=True)
    deadline = start + plan["supervisor_seconds"]
    plan["invocation_id"] = service["InvocationID"]
    write_json(DEST / "preflight.json", plan)
    emit("batch_start", allowed_seconds=plan["total_service_seconds"], service=service)
    active = {}
    stage_seconds = {}
    try:
        baseline_checks = None
        for arm, spec in plan["arms"].items():
            folder = DEST / arm
            work = WORK / arm
            for stage in ("train", "eval"):
                log = DEST / f"{arm}_{stage}.log"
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
                    checks = check_artifacts(arm, folder, spec["commands"], expected_head=plan["git"]["head"])
                    check_gpu_summary(arm, stage, folder / "gpu_telemetry_summary.json")
                    if baseline_checks is None:
                        baseline_checks = checks
                    else:
                        if checks[0] != baseline_checks[0]:
                            raise ValueError("arms published different bag record sequences")
                        if checks[1] != baseline_checks[1]:
                            raise ValueError("effective training configs differ outside --map_loc_sidecar")
                else:
                    check_gpu_summary(arm, stage, folder / "eval_gpu_telemetry_summary.json")
                check_deadline(deadline)
        if cloud_batch.input_state() != plan["inputs"] or cloud_batch.git_state() != plan["git"]:
            raise ValueError("inputs or code changed during the batch")
        check_deadline(deadline)
        elapsed = time.monotonic() - start
        emit("batch_complete", published_records=len(baseline_checks[0]),
             elapsed_seconds=round(elapsed, 3), stage_seconds=stage_seconds)
    except BaseException as exc:
        if isinstance(exc, TelemetryGateError):
            active.update(telemetry_sample=exc.sample, telemetry_source=str(exc.path))
        emit("batch_stop", reason=str(exc), **active)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
