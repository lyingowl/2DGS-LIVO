"""Supervise D02 training, endpoint evaluations and paired scoring in one 900 s budget."""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r2.run_batch import (TelemetryGateError, check_clock, check_reserved_memory,
                                           check_training)
from scripts.slam_pose_r3.run_arm import (ARMS, BASE_ARM, CAP, DEST, ENTRY, LOSS_ENV, REFERENCE_ARM,
                                         TRACE_ENV, WORK, commands_for, eval_argv, previous, round2)


UNIT = "slam-pose-r3.service"
ALLOWED_SECONDS = 900
SUPERVISOR_SECONDS = 890
PAIR = DEST / "d02_pair.json"
OOM = re.compile(rb"out of memory|outofmemoryerror|cuda_error_out_of_memory", re.IGNORECASE)


def write_json(path, row):
    with path.open("x", encoding="utf-8") as f:
        json.dump(row, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")


def save_event(event, **fields):
    row = dict(utc=datetime.now(timezone.utc).isoformat(), event=event, **fields)
    with (DEST / "batch.jsonl").open("a", encoding="utf-8") as f:
        print(json.dumps(row, allow_nan=False), file=f, flush=True)
    print(row, flush=True)


def normalized_commands(cmd, work, *, historical=False):
    def normalize(value):
        if historical and value == str(Path(previous.__file__).resolve()):
            return ENTRY
        return value.replace(str(work), "{work}").replace(cmd["run_id"], "{run_id}")

    result = {key: [normalize(value) for value in cmd[key]]
              for key in ("train", "train_slam_args", "publisher")}
    result["env_overrides"] = {key: normalize(value) for key, value in cmd["env_overrides"].items()
                               if key not in {LOSS_ENV, TRACE_ENV}}
    return result


def preflight():
    old_dest = round2.DEST / REFERENCE_ARM
    old = json.loads((old_dest / "commands.json").read_text())
    old_eval = json.loads((old_dest / "eval_command.json").read_text())["argv"]
    expected = normalized_commands(old, round2.WORK / REFERENCE_ARM, historical=True)
    if old_eval != eval_argv(old_dest):
        raise ValueError("D02 evaluator differs from R2")
    checks = previous.preflight_arm(BASE_ARM, CAP, dry_run=True)
    if not checks["ok"]:
        raise ValueError(f"D02 inputs missing {checks['problems']}")
    arms = {}
    for arm in ARMS:
        cmd = commands_for(arm)
        actual = normalized_commands(cmd, WORK / arm)
        mismatches = [key for key in expected if expected[key] != actual[key]]
        if mismatches:
            raise ValueError(f"{arm} differs from R2 in {mismatches}")
        if cmd["env_overrides"][TRACE_ENV] != str(WORK / arm / "pose_attempts.jsonl"):
            raise ValueError(f"{arm} has an incorrect trace path")
        arms[arm] = {"commands": cmd, "eval": eval_argv(DEST / arm)}
    if len({arm["commands"]["loss"]["method_sha256"] for arm in arms.values()}) != len(ARMS):
        raise ValueError("both arms would execute the same pose loss")
    return {
        "schema": "slam-pose-r3-preflight-v1",
        "arms": arms,
        "historical_commands": str(old_dest / "commands.json"),
        "historical_eval": str(old_dest / "eval_command.json"),
        "normalized_command_match": True,
        "normalizations": ["working path", "run ID", "R3 warmup wrapper in place of R1",
                           LOSS_ENV, TRACE_ENV],
        "inputs": checks,
    }


def check_service(unit=UNIT, runtime="14min 55s"):
    expected = {
        "MainPID": str(os.getpid()),
        "InvocationID": os.environ.get("INVOCATION_ID"),
        "RuntimeMaxUSec": runtime,
        "TimeoutStopUSec": "4s",
        "KillMode": "control-group",
        "Type": "exec",
    }
    if not expected["InvocationID"]:
        raise ValueError(f"run inside the budgeted {unit} systemd user service")
    output = subprocess.check_output(
        ["systemctl", "--user", "show", unit, *(f"--property={key}" for key in expected)],
        env=dict(os.environ, LC_ALL="C"), text=True, timeout=5,
    )
    props = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
    if props != expected:
        raise ValueError(f"unexpected {unit} properties {props}, expected {expected}")
    return props


def check_oom(path, offset=0):
    try:
        f = path.open("rb")
    except FileNotFoundError:
        return offset
    with f:
        f.seek(offset)
        for line in f:
            if OOM.search(line):
                raise TelemetryGateError("out of memory", path,
                                         line.decode("utf-8", errors="replace").strip())
            if not line.endswith(b"\n"):
                break
            offset += len(line)
    return offset


def check_deadline(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError("batch deadline reached")


def run_stage(argv, log_path, deadline, *, work_dir=None, archive=None,
              gpu_telemetry=None, max_vram_mib=None, env=None):
    def poll_training(folder):
        nonlocal event_id, clock_offset, train_log_offset, trace_offset
        event_id = check_reserved_memory(folder / "r4/events.sqlite3", event_id)
        clock_offset = check_clock(folder / "gpu_telemetry.jsonl", clock_offset,
                                   max_vram_mib=max_vram_mib)
        train_log_offset = check_oom(folder / "train.log", train_log_offset)
        trace_offset = check_oom(folder / "pose_attempts.jsonl", trace_offset)

    check_deadline(deadline)
    event_id = clock_offset = train_log_offset = trace_offset = log_offset = eval_clock_offset = 0
    with log_path.open("x", encoding="utf-8") as log:
        proc = subprocess.Popen(argv, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        while proc.poll() is None:
            if work_dir is not None:
                poll_training(work_dir)
            if gpu_telemetry is not None:
                eval_clock_offset = check_clock(gpu_telemetry, eval_clock_offset, max_vram_mib=max_vram_mib)
            log_offset = check_oom(log_path, log_offset)
            check_deadline(deadline)
            time.sleep(0.5)
    if work_dir is not None:
        poll_training(work_dir if work_dir.is_dir() else archive)
    if gpu_telemetry is not None:
        check_clock(gpu_telemetry, eval_clock_offset, max_vram_mib=max_vram_mib)
    check_oom(log_path, log_offset)
    check_deadline(deadline)
    return proc.returncode


def training_checks(arm, folder, plan, *, emit=save_event):
    from scripts.slam_pose_r3.summarize_attempts import summarize

    result = json.loads((folder / "run_result.json").read_text())
    if result.get("wall_timeout"):
        raise TimeoutError(f"{arm} exceeded its training wall limit")
    check_training(arm, folder, emit=emit)
    executed = json.loads((folder / "executed_pose_loss.json").read_text())
    expected = plan["arms"][arm]["commands"]
    if (any(executed[key] != value for key, value in expected["loss"].items())
            or executed["train_argv"] != [str(previous.TRAIN_SCRIPT), *expected["train_slam_args"]]
            or executed["trace"] != expected["env_overrides"][TRACE_ENV]):
        raise ValueError(f"{arm} executed arguments or loss hash differ from batch preflight")
    write_json(folder / "pose_attempts_summary.json", summarize(folder))


def pair_status(rc):
    if rc not in {0, 1}:
        raise RuntimeError(f"paired evaluation returned {rc}")
    pair = json.loads(PAIR.read_text())
    gain = pair["candidate_minus_baseline_ate_gain_m"]
    fixed_gain = pair["arms"]["candidate"]["raw_minus_refined_rmse"]["ate_trans_m"]
    pairs = pair["valid_rpe_pairs"]
    matches = pair["gt_matches"]
    if rc != int(matches < 3 or not pairs):
        raise ValueError("paired evaluator return code disagrees with its denominators")
    if matches < 3 or not all(value is not None and math.isfinite(value) for value in (gain, fixed_gain)):
        status = "not_measured"
    else:
        status = "met" if fixed_gain > 0 and gain > 0 else "not_met"
    return {"ate_criterion": status, "gt_matches": matches, "valid_rpe_pairs": pairs,
            "rpe_status": "measured" if pairs else "not_measured",
            "fixed_raw_minus_refined_rmse_m": fixed_gain, "fixed_minus_legacy_gain_m": gain}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="[SLAM-POSE-R3, experimental] CPU plan only.")
    args = ap.parse_args()
    start = time.monotonic()
    if args.dry_run:
        print(json.dumps(preflight(), indent=2, sort_keys=True, allow_nan=False))
        return
    service = check_service()
    if WORK.exists():
        raise FileExistsError(WORK)
    DEST.mkdir(exist_ok=False, parents=True)
    deadline = start + SUPERVISOR_SECONDS
    save_event("batch_start", allowed_seconds=ALLOWED_SECONDS,
               supervisor_seconds=SUPERVISOR_SECONDS, service=service)
    active = {}
    try:
        plan = preflight()
        write_json(DEST / "preflight.json", plan)
        for arm in ARMS:
            folder = DEST / arm
            work = WORK / arm
            for stage in ("train", "eval"):
                log = DEST / f"{arm}_{stage}.log"
                active = dict(arm=arm, stage=stage, log_path=str(log),
                              work_dir=str(work), artifact_dir=str(folder))
                save_event("stage_start", **active)
                cmd = [sys.executable, ENTRY, arm, stage]
                rc = run_stage(cmd, log, deadline, work_dir=work if stage == "train" else None,
                               archive=folder)
                save_event("stage_end", arm=arm, stage=stage, returncode=rc)
                if rc:
                    raise RuntimeError(f"{arm} {stage} returned {rc}")
                if stage == "train":
                    training_checks(arm, folder, plan)
                check_deadline(deadline)
        log = DEST / "d02_pair.log"
        cmd = [sys.executable, str(ROOT / "scripts/slam_pose_r2/compare_pair.py"), "d02",
               *(str(DEST / arm) for arm in ARMS), "--out", str(PAIR)]
        active = dict(stage="compare_pair", log_path=str(log), artifact_path=str(PAIR), argv=cmd)
        save_event("stage_start", **active)
        rc = run_stage(cmd, log, deadline)
        status = pair_status(rc)
        write_json(DEST / "d02_pair_status.json", status)
        save_event("stage_end", stage="compare_pair", returncode=rc, **status)
        check_deadline(deadline)
        save_event("batch_complete", elapsed_seconds=round(time.monotonic() - start, 3))
    except BaseException as exc:
        if isinstance(exc, TelemetryGateError):
            active.update(telemetry_sample=exc.sample, telemetry_source=str(exc.path))
        save_event("batch_stop", reason=str(exc), **active)
        raise


if __name__ == "__main__":
    main()
