#!/usr/bin/env python3
"""Run the two SLAM-TIMING-R1 D02 arms in one budgeted systemd user service."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1 import run_slam_pose_r1 as previous
from scripts.slam_pose_r2.run_batch import TelemetryGateError, check_training
from scripts.slam_pose_r3.run_batch import check_deadline, check_service, run_stage, write_json
from scripts.slam_qual_r1.run_slam_qual_r1 import _ros_env

ENTRY = str(Path(__file__).resolve())
UNIT = "slam-timing-r1.service"
RUNTIME = "11min 51s"
TOTAL_SECONDS = 715
STOP_SECONDS = 4
SUPERVISOR_SECONDS = 705
REFERENCE_ARM = "d02_fix_bdg"
REFERENCE = previous.DEFAULT_DEST_BASE / REFERENCE_ARM / "commands.json"
CAP = 183206
DEST = ROOT / "output/graduation/slam_timing_r1"
WORK = Path("/dev/shm/slam_timing_r1")
ARMS = ("d02_baseline", "d02_profile")
PROFILE_FLAGS = ("--b7_profile", "--b7_profile_start_delay_sec")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def profile_args(work):
    output, delay = PROFILE_FLAGS
    return [output, str(work / "profile"), delay, "90"]


def commands_for(arm):
    work = WORK / arm
    run_id = f"slam_timing_r1_{arm}"
    cmd = previous.build_arm_commands(REFERENCE_ARM, work, run_id, max_gaussians=CAP)
    wrapper_index = cmd["train"].index("--run-script") + 1
    cmd["train"][wrapper_index] = ENTRY
    if arm == "d02_profile":
        additions = profile_args(work)
        cmd["train_slam_args"].extend(additions)
        cmd["train"].extend(additions)
    cmd.update(schema="slam-timing-r1-commands-v1", arm=arm)
    return cmd


def normalize(cmd, work, *, historical=False):
    def normalize_arg(value):
        if historical and value == str(Path(previous.__file__).resolve()):
            return ENTRY
        return value.replace(str(work), "{work}").replace(cmd["run_id"], "{run_id}")

    result = {key: [normalize_arg(value) for value in cmd[key]]
              for key in ("train", "train_slam_args", "publisher")}
    if cmd["arm"] == "d02_profile":
        suffix = [normalize_arg(value) for value in profile_args(work)]
        for key in ("train", "train_slam_args"):
            if result[key][-len(suffix):] != suffix:
                raise ValueError(f"{key} lacks its expected profile arguments")
            del result[key][-len(suffix):]
    result["env_overrides"] = cmd["env_overrides"]
    return result


def preflight():
    check = previous.preflight_arm(REFERENCE_ARM, CAP, dry_run=True)
    if not check["ok"]:
        raise ValueError(f"D02 input preflight failed {check['problems']}")
    train_source = previous.TRAIN_SCRIPT.read_text(encoding="utf-8")
    for flag in PROFILE_FLAGS:
        if f"parser.add_argument('{flag}'" not in train_source:
            raise ValueError(f"training parser does not accept {flag}")
    reference = read_json(REFERENCE)
    normalized = normalize(reference, previous.DEFAULT_SHM_BASE / REFERENCE_ARM, historical=True)
    arms = {}
    for arm in ARMS:
        cmd = commands_for(arm)
        actual = normalize(cmd, WORK / arm)
        mismatches = [key for key in normalized if normalized[key] != actual[key]]
        if mismatches:
            raise ValueError(f"{arm} differs from the R1 BDG reference in {mismatches}")
        args = cmd["train_slam_args"]
        blocked = ("--pose_refine_mode", "--credible_edge_l1", "--b7_defer_readbacks")
        if any(flag in args for flag in blocked):
            raise ValueError(f"{arm} unexpectedly enables {blocked}")
        arms[arm] = cmd
    return {
        "schema": "slam-timing-r1-preflight-v1",
        "historical_commands": str(REFERENCE),
        "inputs": check,
        "reference_match": True,
        "arms": arms,
        "profile_delay_sec": 90,
        "profile_attempts": 200,
        "total_service_seconds": TOTAL_SECONDS,
        "service_stop_seconds": STOP_SECONDS,
        "supervisor_seconds": SUPERVISOR_SECONDS,
    }


def emit(event, **fields):
    row = dict(utc=previous._now_utc(), event=event, **fields)
    with (DEST / "batch.jsonl").open("a", encoding="utf-8") as stream:
        print(json.dumps(row, allow_nan=False), file=stream, flush=True)
    print(row, flush=True)


def train_entry(script, args):
    work = Path(args[args.index("-m") + 1]).parent
    command = read_json(work / "commands.json")
    if command != read_json(DEST / "preflight.json")["arms"][command["arm"]]:
        raise ValueError("recorded command differs from batch preflight")
    if script != str(previous.TRAIN_SCRIPT) or command["train_slam_args"] != args:
        raise ValueError("executing training arguments differ from batch preflight")
    write_json(work / "executed_training.json", {"argv": [script, *args]})
    return previous._prewarm_and_exec_script(script, args)


def run_arm(arm):
    if not os.environ.get("INVOCATION_ID") or arm not in ARMS:
        raise ValueError(f"run through {UNIT}")
    planned = read_json(DEST / "preflight.json")["arms"][arm]
    if commands_for(arm) != planned:
        raise ValueError(f"{arm} launch differs from batch preflight")
    return previous._run_live(REFERENCE_ARM, planned["run_id"], WORK / arm, DEST / arm,
                              CAP, commands=planned, env=_ros_env())


def check_artifacts(arm, folder, planned):
    result = read_json(folder / "run_result.json")
    if (result["status"] != "ok" or result["arm"] != arm or result.get("wall_timeout")
            or result["train_rc"] != 0 or result["publisher_rc"] != 0):
        raise ValueError(f"{arm} failed clean termination")
    if (read_json(folder / "commands.json") != planned
            or read_json(folder / "executed_training.json")["argv"]
            != [str(previous.TRAIN_SCRIPT), *planned["train_slam_args"]]):
        raise ValueError(f"{arm} executed training differs from batch preflight")
    check_training(arm, folder, emit=emit)
    cfg = read_json(folder / "model/slam_cfg.json")
    work = WORK / arm
    profiled = arm == "d02_profile"
    controls = {
        "seed": 1,
        "pose_refine_mode": "off",
        "credible_edge_l1": False,
        "b7_defer_readbacks": False,
        "b7_profile": str(work / "profile") if profiled else "",
        "b7_profile_start_delay_sec": 90.0 if profiled else 20.0,
    }
    if any(cfg.get(key) != value for key, value in controls.items()):
        raise ValueError(f"{arm} effective training controls differ from preflight")
    for key in ("b7_profile", "b7_profile_start_delay_sec"):
        del cfg[key]
    cfg = json.dumps(cfg, sort_keys=True).replace(str(work), "{work}")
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
            or terminal["receipt_status"] != "complete"):
        raise ValueError(f"{arm} did not close the stop gate and drain all completions")
    if profiled:
        for name in ("profile_summary.json", "profile_attempts.csv"):
            if not (folder / "profile" / name).is_file():
                emit("profile_artifact_missing", arm=arm, filename=name)
    return published, cfg


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--_exec-script":
        return train_entry(sys.argv[2], sys.argv[3:])
    if len(sys.argv) == 3 and sys.argv[1] == "--_run-arm":
        return run_arm(sys.argv[2])

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Validate the paired plan on CPU.")
    args = parser.parse_args()
    start = time.monotonic()
    if args.dry_run:
        print(json.dumps(preflight(), indent=2, sort_keys=True, allow_nan=False))
        return 0

    service = check_service(UNIT, runtime=RUNTIME)
    if WORK.exists():
        raise FileExistsError(WORK)
    DEST.mkdir(exist_ok=False, parents=True)
    deadline = start + SUPERVISOR_SECONDS
    emit("batch_start", allowed_seconds=TOTAL_SECONDS, service=service)
    active = {}
    try:
        plan = preflight()
        write_json(DEST / "preflight.json", plan)
        published = {}
        configs = {}
        for arm in ARMS:
            folder = DEST / arm
            work = WORK / arm
            log = DEST / f"{arm}_train.log"
            active = dict(arm=arm, log_path=str(log), work_dir=str(work), artifact_dir=str(folder))
            emit("stage_start", **active)
            rc = run_stage([sys.executable, ENTRY, "--_run-arm", arm], log, deadline,
                           work_dir=work, archive=folder)
            emit("stage_end", arm=arm, returncode=rc)
            if rc:
                raise RuntimeError(f"{arm} training returned {rc}")
            published[arm], configs[arm] = check_artifacts(arm, folder, plan["arms"][arm])
            check_deadline(deadline)
        if published[ARMS[0]] != published[ARMS[1]]:
            raise ValueError("arms published different bag record sequences")
        if configs[ARMS[0]] != configs[ARMS[1]]:
            raise ValueError("effective training configurations differ outside profile controls")
        emit("batch_complete", published_records=len(published[ARMS[0]]),
             elapsed_seconds=round(time.monotonic() - start, 3))
    except BaseException as exc:
        if isinstance(exc, TelemetryGateError):
            active.update(telemetry_sample=exc.sample, telemetry_source=str(exc.path))
        emit("batch_stop", reason=str(exc), **active)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
