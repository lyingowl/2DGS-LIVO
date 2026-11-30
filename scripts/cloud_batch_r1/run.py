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

from scripts.slam_pose_r2.run_batch import TelemetryGateError, check_training
from scripts.slam_pose_r3.run_batch import check_deadline, check_service, run_stage, write_json
from scripts.slam_timing_r1 import run as timing
from scripts.stage2_m3dgr.eval_stage2_m3dgr import (
    _eval_fixed40_and_forgetting,
    _load_terminal_checkpoint,
)

ENTRY = str(Path(__file__).resolve())
UNIT = "cloud-batch-r1.service"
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
    with (DEST / "batch.jsonl").open("a", encoding="utf-8") as stream:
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
    plan = read_json(DEST / "preflight.json")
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


def check_artifacts(arm, folder, planned):
    result = read_json(folder / "run_result.json")
    if (result["status"] != "ok" or result["arm"] != arm or result.get("wall_timeout")
            or result["train_rc"] != 0 or result["publisher_rc"] != 0):
        raise ValueError(f"{arm} failed clean termination")
    if (read_json(folder / "commands.json") != planned
            or read_json(folder / "executed_training.json")["argv"]
            != [str(previous.TRAIN_SCRIPT), *planned["train_slam_args"]]):
        raise ValueError(f"{arm} executed training differs from batch preflight")
    write_json(folder / "leak_audit.json", check_training(arm, folder, emit=emit))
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
    if args.dry_run:
        print(json.dumps(preflight(), indent=2, sort_keys=True, allow_nan=False))
        return 0

    service = check_service(UNIT, runtime=timing.RUNTIME)
    if WORK.exists():
        raise FileExistsError(WORK)
    DEST.mkdir(exist_ok=False, parents=True)
    deadline = start + SUPERVISOR_SECONDS
    emit("batch_start", allowed_seconds=timing.TOTAL_SECONDS, service=service)
    active = {}
    try:
        plan = preflight()
        if plan["git"]["status"]:
            raise ValueError("batch requires committed training and evaluator code")
        plan["invocation_id"] = service["InvocationID"]
        write_json(DEST / "preflight.json", plan)
        baseline_checks = None
        for arm, spec in plan["arms"].items():
            folder = DEST / arm
            work = WORK / arm
            for stage in ("train", "eval"):
                log = DEST / f"{arm}_{stage}.log"
                active = dict(arm=arm, stage=stage, log_path=str(log), work_dir=str(work),
                              artifact_dir=str(folder))
                emit("stage_start", **active)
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
                emit("stage_end", arm=arm, stage=stage, returncode=rc)
                if rc:
                    raise RuntimeError(f"{arm} {stage} returned {rc}")
                if stage == "train":
                    checks = check_artifacts(arm, folder, spec["commands"])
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
        emit("batch_complete", published_records=len(baseline_checks[0]),
             elapsed_seconds=round(time.monotonic() - start, 3))
    except BaseException as exc:
        if isinstance(exc, TelemetryGateError):
            active.update(telemetry_sample=exc.sample, telemetry_source=str(exc.path))
        emit("batch_stop", reason=str(exc), **active)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
