"""Run one D02 arm of SLAM-POSE-R3 with the common R1 warmup and R2 configuration."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1 import run_slam_pose_r1 as previous
from scripts.slam_pose_r2 import run_arm as round2
from scripts.slam_qual_r1.run_slam_qual_r1 import _ros_env


ARMS = {"d02_legacy": "legacy", "d02_fixed": "fixed"}
DEST = ROOT / "output/graduation/slam_pose_r3"
WORK = Path("/dev/shm/slam_pose_r3")
REFERENCE_ARM = "d02_window10"
BASE_ARM, CAP, _, _ = round2.ARMS[REFERENCE_ARM]
REFERENCE_REVISION = "934e15423e205e125b6580668bb02b1a1cb580f5"
REFERENCE_SHA256 = "42ebe3ca0117ef162a0c793b922e8418e6290dda2e24b8ca0e6ddf9fc6b11dad"
LOSS_PATH = "utils/pose_refiner.py"
LOSS_ENV = "SLAM_POSE_R3_LOSS"
TRACE_ENV = "SLAM_POSE_R3_TRACE"
ENTRY = str(Path(__file__).resolve())


def historical_source() -> bytes:
    src = subprocess.check_output(["git", "show", f"{REFERENCE_REVISION}:{LOSS_PATH}"], cwd=ROOT)
    if hashlib.sha256(src).hexdigest() != REFERENCE_SHA256:
        raise ValueError("historical pose refiner does not match the pinned SHA-256")
    return src


def loss_method(source: bytes, origin: str) -> ast.FunctionDef:
    tree = ast.parse(source, filename=origin)
    (cls,) = (node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "PoseRefiner")
    (method,) = (node for node in cls.body
                 if isinstance(node, ast.FunctionDef) and node.name == "_compute_loss")
    return method


def loss_provenance(variant: str) -> dict:
    if variant == "legacy":
        origin = f"{REFERENCE_REVISION}:{LOSS_PATH}"
        source = historical_source()
    elif variant == "fixed":
        origin = str(ROOT / LOSS_PATH)
        source = (ROOT / LOSS_PATH).read_bytes()
    else:
        raise ValueError(f"unknown loss variant {variant!r}")
    method = loss_method(source, origin)
    method_bytes = b"".join(source.splitlines(keepends=True)[method.lineno - 1:method.end_lineno])
    return {
        "variant": variant,
        "source": origin,
        "file_sha256": hashlib.sha256(source).hexdigest(),
        "method_sha256": hashlib.sha256(method_bytes).hexdigest(),
    }


def load_historical_loss():
    """Compile only the frozen method in the live module's global namespace."""
    from utils import pose_refiner

    src = historical_source()
    origin = f"{REFERENCE_REVISION}:{LOSS_PATH}"
    method = loss_method(src, origin)
    scope = {}
    exec(compile(ast.Module(body=[method], type_ignores=[]), origin, "exec"), vars(pose_refiner), scope)
    return scope["_compute_loss"]


def commands_for(arm: str) -> dict:
    work = WORK / arm
    run_id = f"slam_pose_r3_{arm}"
    cmd = round2.commands_for(REFERENCE_ARM, work, run_id)
    cmd["train"][cmd["train"].index("--run-script") + 1] = ENTRY
    cmd["env_overrides"].update({LOSS_ENV: ARMS[arm], TRACE_ENV: str(work / "pose_attempts.jsonl")})
    cmd.update(schema="slam-pose-r3-commands-v1", arm=arm, loss=loss_provenance(ARMS[arm]))
    return cmd


def eval_argv(dest: Path) -> list[str]:
    return [previous._resolve_train_python(), str(ROOT / "scripts/stage2_m3dgr/eval_stage2_m3dgr.py"),
            "--arm", BASE_ARM, "--max-gaussians", str(CAP), "--run-dir", str(dest)]


def evaluate(arm: str, dest: Path, *, batch_root: Path = DEST) -> int:
    result = json.loads((dest / "run_result.json").read_text())
    if result.get("status") != "ok" or result.get("arm") != arm:
        raise ValueError(f"successful training record for {arm} required in {dest}")
    if (dest / "eval_stage2_m3dgr").exists():
        raise FileExistsError(dest / "eval_stage2_m3dgr")
    cmd = eval_argv(dest)
    plan = json.loads((batch_root / "preflight.json").read_text())
    if plan["arms"][arm]["eval"] != cmd:
        raise ValueError("evaluation command differs from batch preflight")
    with (dest / "eval_command.json").open("x", encoding="utf-8") as f:
        json.dump({"arm": arm, "argv": cmd}, f, indent=2)
    rc = subprocess.run(cmd, env=_ros_env(), cwd=ROOT).returncode
    with (dest / "eval_result.json").open("x", encoding="utf-8") as f:
        json.dump({"arm": arm, "returncode": rc}, f, indent=2)
    return rc


def train_entry(script: str, args: list[str]) -> int:
    from utils import pose_refiner

    variant = os.environ[LOSS_ENV]
    provenance = loss_provenance(variant)
    trace_path = Path(os.environ[TRACE_ENV])
    command = json.loads((trace_path.parent / "commands.json").read_text())
    if (command["loss"] != provenance or command["train_slam_args"] != args
            or script != str(previous.TRAIN_SCRIPT)
            or command["env_overrides"][TRACE_ENV] != str(trace_path)):
        raise ValueError("real training invocation differs from its archived command")
    loss = pose_refiner.PoseRefiner._compute_loss
    fixed_source = ROOT / LOSS_PATH
    if Path(loss.__code__.co_filename).resolve() != fixed_source:
        raise ValueError("the live pose loss did not load from the expected file")
    if variant == "legacy":
        pose_refiner.PoseRefiner._compute_loss = load_historical_loss()
    with (trace_path.parent / "executed_pose_loss.json").open("x", encoding="utf-8") as f:
        json.dump({**provenance, "train_argv": [script, *args], "trace": str(trace_path)}, f, indent=2)
    return previous._prewarm_and_exec_script(script, args)


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "--_exec-script":
        return train_entry(sys.argv[2], sys.argv[3:])
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("arm", choices=ARMS)
    ap.add_argument("action", choices=("train", "eval"))
    args = ap.parse_args()
    if not os.environ.get("INVOCATION_ID"):
        raise SystemExit("Run through the budgeted SLAM-POSE-R3 batch service.")
    dest = DEST / args.arm
    if args.action == "eval":
        return evaluate(args.arm, dest)
    cmd = commands_for(args.arm)
    plan = json.loads((DEST / "preflight.json").read_text())
    if plan["arms"][args.arm]["commands"] != cmd:
        raise ValueError("training and publisher commands differ from batch preflight")
    return previous._run_live(BASE_ARM, cmd["run_id"], WORK / args.arm, dest, CAP,
                              commands=cmd, env=_ros_env())


if __name__ == "__main__":
    raise SystemExit(main())
