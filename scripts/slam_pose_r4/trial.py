"""One additional D02 RGB-only pose arm against the archived R3 corrected-depth arm."""
import argparse
import os
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.slam_pose_r3 import run_arm as r3, run_batch as batch

ARM = "d02_rgb"
REF = r3.DEST / "d02_fixed"
DEST = ROOT / "output/graduation/slam_pose_r4"
WORK = Path("/dev/shm/slam_pose_r4") / ARM
OUT = DEST / ARM
FLAG = "--pose_refine_depth_weight"


def read(path):
    return json.loads(path.read_text())


def emit(event, **fields):
    with (DEST / "batch.jsonl").open("a") as stream:
        print(json.dumps(dict(utc=batch.datetime.now(batch.timezone.utc).isoformat(),
                              event=event, **fields), allow_nan=False), file=stream, flush=True)


def plan():
    old = read(REF / "commands.json")
    archived = read(REF / "executed_pose_loss.json")
    if (archived["train_argv"] != [str(r3.previous.TRAIN_SCRIPT), *old["train_slam_args"]]
            or old["loss"] != r3.loss_provenance("fixed")
            or any(archived[k] != v for k, v in old["loss"].items())
            or read(REF / "run_result.json")["status"] != "ok" or read(REF / "eval_result.json")["returncode"] != 0):
        raise ValueError("R3 reference provenance or completion mismatch")
    ref_work = r3.WORK / "d02_fixed"
    run_id = "slam_pose_r4_" + ARM
    cmd = r3.round2.commands_for(r3.REFERENCE_ARM, WORK, run_id)
    cmd["train"][cmd["train"].index("--run-script") + 1] = r3.ENTRY
    cmd["env_overrides"].update({r3.LOSS_ENV: "fixed", r3.TRACE_ENV: str(WORK / "pose_attempts.jsonl")})
    cmd.update(arm=ARM, loss=old["loss"], schema="slam-pose-r4-commands-v1")
    for field in ("train", "train_slam_args", "publisher"):
        expected = [s.replace(str(ref_work), str(WORK)).replace(old["run_id"], run_id) for s in old[field]]
        if expected != cmd[field]:
            raise ValueError(f"{field} differs from R3 before depth ablation")
        if field != "publisher":
            argv = cmd[field]
            if argv.count(FLAG) != 1 or argv[argv.index(FLAG) + 1] != "0.1":
                raise ValueError(f"unexpected reference pose depth weight in {field}")
            argv[argv.index(FLAG) + 1] = "0"
    if cmd["env_overrides"] != {**old["env_overrides"], r3.TRACE_ENV: str(WORK / "pose_attempts.jsonl")}:
        raise ValueError("training environment differs")
    if r3.eval_argv(REF) != read(REF / "eval_command.json")["argv"]:
        raise ValueError("endpoint evaluator changed")
    check = r3.previous.preflight_arm(r3.BASE_ARM, r3.CAP, dry_run=True)
    if not check["ok"]:
        raise ValueError(check)
    return {"arms": {ARM: {"commands": cmd, "eval": r3.eval_argv(OUT)}}, "reference": str(REF)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["dry-run", "batch", "train", "eval"])
    stage = parser.parse_args().stage
    start = time.monotonic()
    if stage == "dry-run":
        print(json.dumps(plan(), indent=2))
        return 0
    if stage in ("train", "eval"):
        if not os.environ.get("INVOCATION_ID"):
            raise ValueError("R4 stages require the common batch service")
        spec = read(DEST / "preflight.json")
        if stage == "eval":
            return r3.evaluate(ARM, OUT, batch_root=DEST)
        if spec != plan():
            raise ValueError("R4 training differs from frozen preflight")
        cmd = spec["arms"][ARM]["commands"]
        return r3.previous._run_live(r3.BASE_ARM, cmd["run_id"], WORK, OUT, r3.CAP,
                                     commands=cmd, env=r3._ros_env())

    service = batch.check_service("slam-pose-r4.service", "7min 55s")
    deadline = start + 470
    if WORK.parent.exists():
        raise FileExistsError(WORK.parent)
    DEST.mkdir(exist_ok=False, parents=True)
    emit("batch_start", allowed_seconds=480, service=service)
    active = {}
    try:
        spec = plan()
        batch.write_json(DEST / "preflight.json", spec)
        for name in ("train", "eval", "pair"):
            log = DEST / f"{name}.log"
            cmd = ([sys.executable, str(Path(__file__).resolve()), name] if name != "pair" else
                   [sys.executable, str(Path(__file__).with_name("paired.py")), str(REF), str(OUT),
                    str(DEST / "d02_pair.json")])
            active = dict(stage=name, log_path=str(log), work_dir=str(WORK), artifact_dir=str(OUT))
            emit("stage_start", **active)
            rc = batch.run_stage(cmd, log, deadline, work_dir=WORK if name == "train" else None, archive=OUT)
            emit("stage_end", stage=name, returncode=rc)
            if rc:
                raise RuntimeError(f"{name} exited {rc}")
            if name == "train":
                batch.training_checks(ARM, OUT, spec, emit=emit)
                cap = read(OUT / "gpu_telemetry_summary.json")["metadata"]["vram_cap"]
                if not cap["applied"] or cap["vram_limit_mib"] != 6144:
                    raise ValueError("expected GPU allocator cap")
            batch.check_deadline(deadline)
        emit("batch_complete", elapsed_seconds=round(time.monotonic() - start, 3))
    except BaseException as exc:
        if isinstance(exc, batch.TelemetryGateError):
            active.update(telemetry_sample=exc.sample, telemetry_source=str(exc.path))
        emit("batch_stop", reason=str(exc), **active)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
