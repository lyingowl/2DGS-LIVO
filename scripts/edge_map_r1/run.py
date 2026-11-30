#!/usr/bin/env python3
"""Run the two EDGE-MAP-R1 D02 arms and fixed40 scoring in one 720 s service."""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENTRY = Path(__file__).resolve()
sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1 import run_slam_pose_r1 as previous
from scripts.slam_pose_r2.run_batch import TelemetryGateError, check_training
from scripts.slam_pose_r3.run_batch import check_deadline, check_service, run_stage, write_json
from scripts.slam_pose_r5.evaluate import identities, table
from scripts.slam_qual_r1.run_slam_qual_r1 import _ros_env

ARMS = ("d02_base", "d02_edge")
CAP = 183206
FLAG = "--credible_edge_l1"
DEST = ROOT / "output/graduation/edge_map_r1"
WORK = Path("/dev/shm/edge_map_r1")
REF_ARM = "d02_fix_bdg"
REF = previous.DEFAULT_DEST_BASE / REF_ARM
REF_WORK = previous.DEFAULT_SHM_BASE / REF_ARM
UNIT = "edge-map-r1.service"
EVALUATION = "eval_stage2_m3dgr"
PAIR = DEST / "d02_pair.json"
COMPARE = ENTRY.with_name("compare.py")
ARGV_RECORD = "executed_train_argv.json"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_event(event, **fields):
    row = dict(utc=datetime.now(timezone.utc).isoformat(), event=event, **fields)
    with (DEST / "batch.jsonl").open("a", encoding="utf-8") as log:
        print(json.dumps(row, allow_nan=False), file=log, flush=True)
    print(row, flush=True)


def normalize(value, work, run_id):
    return value.replace(str(work), "{work}").replace(run_id, "{run_id}")


def command_vectors(cmd, work):
    vectors = {key: [normalize(v, work, cmd["run_id"]) for v in cmd[key]]
               for key in ("train", "train_slam_args", "publisher")}
    # Preserve the R1 warmup and accept the argv recorder in its script slot.
    vectors["train"][vectors["train"].index("--run-script") + 1] = "{warmup_entry}"
    return vectors


def eval_argv(folder):
    return [previous._resolve_train_python(), str(ROOT / f"scripts/stage2_m3dgr/{EVALUATION}.py"),
            "--arm", REF_ARM, "--max-gaussians", str(CAP), "--run-dir", str(folder)]


def service_argv():
    return ["systemd-run", "--user", f"--unit={UNIT}", "--service-type=exec",
            "--property=RuntimeMaxSec=715s", "--property=TimeoutStopSec=4s",
            "--property=KillMode=control-group", sys.executable, str(ENTRY)]


def preflight():
    inputs = previous.preflight_arm(REF_ARM, CAP, dry_run=False)
    if not inputs["ok"]:
        raise ValueError(f"D02 inputs missing: {inputs['problems']}")
    seq = previous.SEQUENCES["d02"]
    views = identities()
    required = [
        seq["input_dir"] / "derived_bag_manifest.json", REF / "bag_provenance.jsonl",
        REF / "model/cfg_args", REF / "model/slam_cfg.json",
        *(seq["gt_dir"] / f"fixed_{v['fixed_ordinal']:02d}.npy" for v in views),
    ]
    missing = [str(path) for path in required if not (path.is_file() and path.stat().st_size)]
    if missing:
        raise ValueError(f"empty or missing D02 evidence: {missing}")
    old = read_json(REF / "commands.json")
    result = read_json(REF / "run_result.json")
    if result["status"] != "ok" or result["run_id"] != old["run_id"] or old["arm"] != REF_ARM:
        raise ValueError("complete R1 D02 reference evidence required")
    expected = command_vectors(old, REF_WORK)
    arms = {}
    for arm in ARMS:
        work = WORK / arm
        cmd = previous.build_arm_commands(REF_ARM, work, f"edge_map_r1_{arm}", CAP)
        cmd["arm"] = arm
        cmd["train"][cmd["train"].index("--run-script") + 1] = str(ENTRY)
        actual = command_vectors(cmd, work)
        if actual != expected or cmd["env_overrides"] != old["env_overrides"]:
            raise ValueError(f"{arm} commands differ from R1 before applying intervention")
        added = [FLAG] if arm == "d02_edge" else []
        for key in ("train", "train_slam_args"):
            cmd[key].extend(added)
        arms[arm] = {"commands": cmd, "eval": eval_argv(DEST / arm),
                     "train_args_added_vs_r1": added, "publisher_args_added_vs_r1": []}
    return {"reference_commands": str(REF / "commands.json"),
            "reference_normalized_vectors": expected, "normalized_fields": ["work path", "run ID", "warmup entry"],
            "fixed40_views": len(views), "inputs": inputs, "arms": arms, "service_argv": service_argv()}


def training_cfg(folder, work, run_id):
    cfg_args = normalize((folder / "model/cfg_args").read_text(encoding="utf-8"), work, run_id)
    raw_cfg = normalize((folder / "model/slam_cfg.json").read_text(encoding="utf-8"), work, run_id)
    return cfg_args, json.loads(raw_cfg)


def check_arm(arm, folder, cmd):
    result = read_json(folder / "run_result.json")
    if (result["status"] != "ok" or result["arm"] != arm or result["run_id"] != cmd["run_id"]
            or result.get("wall_timeout")):
        raise ValueError(f"incomplete training for {arm}")
    check_training(arm, folder, emit=save_event)
    expected_argv = [str(previous.TRAIN_SCRIPT), *cmd["train_slam_args"]]
    if read_json(folder / "commands.json") != cmd or read_json(folder / ARGV_RECORD) != expected_argv:
        raise ValueError(f"{arm} executed argv differ from preflight")
    cfg_args, cfg = training_cfg(folder, WORK / arm, cmd["run_id"])
    if cfg["credible_edge_l1"] is not (arm == "d02_edge") or cfg["pose_refine_mode"] != "off":
        raise ValueError(f"{arm} did not apply its planned edge or pose setting")
    if read_json(folder / "model/pose_refine_summary.json")["refine_calls"] != 0:
        raise ValueError(f"{arm} performed backend pose refinement")
    if not (folder / "bag_provenance.jsonl").stat().st_size:
        raise ValueError(f"{arm} has empty publisher provenance")
    return cfg_args, cfg


def check_cfgs(cfgs):
    ref_run_id = read_json(REF / "commands.json")["run_id"]
    ref_args, ref = training_cfg(REF, REF_WORK, ref_run_id)
    # These default-valued settings were introduced after R1 by SLAM-QUAL-R1.
    ref.update(sh_upgrade_interval=1000, slam_extend_init_opacity=0.1, cred_d2_ssim_weight=False)
    for arm, (cfg_args, cfg) in cfgs.items():
        expected = dict(ref, git_commit_hash=cfg["git_commit_hash"], credible_edge_l1=arm == "d02_edge")
        if "b7_profile_start_delay_sec" in cfg:
            expected["b7_profile_start_delay_sec"] = 20.0
        if "cloud_batch_min_points" in cfg:
            expected["cloud_batch_min_points"] = None
        differences = sorted(key for key in expected.keys() | cfg.keys()
                             if key not in cfg or key not in expected or cfg[key] != expected[key])
        if cfg_args != ref_args or differences:
            raise ValueError(f"{arm} effective cfg differs from R1: model_args_match={cfg_args == ref_args}, "
                             f"slam_cfg_keys={differences}")
    if len({cfg["git_commit_hash"] for _, cfg in cfgs.values()}) != 1:
        raise ValueError("arms recorded different Git revisions")


def train_entry(script, args):
    work = Path(args[args.index("-m") + 1]).parent
    cmd = read_json(work / "commands.json")
    if not os.environ.get("INVOCATION_ID") or work != WORK / cmd["arm"]:
        raise ValueError("training requires the budgeted service")
    if script != str(previous.TRAIN_SCRIPT) or args != cmd["train_slam_args"]:
        raise ValueError("actual train invocation differs from archived argv")
    write_json(work / ARGV_RECORD, [script, *args])
    return previous._prewarm_and_exec_script(script, args)


def run_arm_stage(arm, action):
    if not os.environ.get("INVOCATION_ID"):
        raise ValueError("run stages through the budgeted EDGE-MAP-R1 service")
    plan = read_json(DEST / "preflight.json")["arms"][arm]
    folder = DEST / arm
    if action == "train":
        cmd = plan["commands"]
        return previous._run_live(REF_ARM, cmd["run_id"], WORK / arm, folder, CAP,
                                  commands=cmd, env=_ros_env())
    if (folder / EVALUATION).exists():
        raise FileExistsError(folder / EVALUATION)
    argv = eval_argv(folder)
    if argv != plan["eval"]:
        raise ValueError("evaluation argv differ from preflight")
    write_json(folder / "eval_command.json", {"arm": arm, "argv": argv})
    return subprocess.run(argv, env=_ros_env(), cwd=ROOT).returncode


def run_batch(start):
    service = check_service(UNIT, runtime="11min 55s")
    if WORK.exists():
        raise FileExistsError(WORK)
    DEST.mkdir(exist_ok=False, parents=True)
    deadline = start + 710
    save_event("batch_start", service=service, allowed_seconds=720)
    active = {}
    try:
        if not COMPARE.is_file():
            raise FileNotFoundError(COMPARE)
        plan = preflight()
        write_json(DEST / "preflight.json", plan)
        views = identities()
        cfgs = {}
        for arm in ARMS:
            folder = DEST / arm
            for stage in ("train", "eval"):
                log = DEST / f"{arm}_{stage}.log"
                active = dict(arm=arm, stage=stage, log_path=str(log), artifact_dir=str(folder))
                save_event("stage_start", **active)
                rc = run_stage([sys.executable, str(ENTRY), arm, stage], log, deadline,
                               work_dir=WORK / arm if stage == "train" else None, archive=folder)
                if rc:
                    raise RuntimeError(f"{arm} {stage} returned {rc}")
                if stage == "train":
                    cfgs[arm] = check_arm(arm, folder, plan["arms"][arm]["commands"])
                    check_cfgs(cfgs)
                else:
                    table(folder / EVALUATION, views)
                check_deadline(deadline)
                save_event("stage_end", **active, returncode=rc)
        active = dict(stage="compare", artifact_path=str(PAIR))
        save_event("stage_start", **active)
        rc = run_stage([sys.executable, str(COMPARE), *(str(DEST / arm) for arm in ARMS), str(PAIR)],
                       DEST / "d02_pair.log", deadline)
        if rc or not PAIR.is_file():
            raise RuntimeError(f"paired comparison failed or incomplete (return code {rc})")
        save_event("batch_complete", elapsed_seconds=round(time.monotonic() - start, 3))
    except BaseException as exc:
        if isinstance(exc, TelemetryGateError):
            active.update(telemetry_sample=exc.sample, telemetry_source=str(exc.path))
        save_event("batch_stop", reason=str(exc), **active)
        raise


def main():
    start = time.monotonic()
    if sys.argv[1:2] == ["--_exec-script"]:
        return train_entry(sys.argv[2], sys.argv[3:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="[EDGE-MAP-R1, experimental] CPU preflight.")
    parser.add_argument("arm", choices=ARMS, nargs="?", help=argparse.SUPPRESS)
    parser.add_argument("action", choices=("train", "eval"), nargs="?", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.arm and args.action and not args.dry_run:
        return run_arm_stage(args.arm, args.action)
    if args.arm or args.action:
        parser.error("specify both arm and action only for an internal stage")
    if args.dry_run:
        print(json.dumps(preflight(), indent=2, sort_keys=True, allow_nan=False))
        return
    run_batch(start)


if __name__ == "__main__":
    raise SystemExit(main())
