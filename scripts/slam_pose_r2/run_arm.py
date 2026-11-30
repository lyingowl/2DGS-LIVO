#!/usr/bin/env python3
"""Train or score one of the four single-factor SLAM-POSE-R2 arms."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1 import run_slam_pose_r1 as previous
from scripts.slam_pose_r1.build_oxf_pose_workcopy import assemble_oxf_pose_workcopy
from scripts.slam_qual_r1.run_slam_qual_r1 import _ros_env


# Baseline command, Gaussian cap, refinement mode, steps per call.
ARMS = {
    "d02_keyframe10": ("d02_fix_bdg_pose", 183206, "keyframe", 10),
    "d02_window10": ("d02_fix_bdg_pose", 183206, "window", 10),
    "oxf_keyframe10": ("oxf_fix_bdg_pose", 550435, "keyframe", 10),
    "oxf_keyframe5": ("oxf_fix_bdg_pose", 550435, "keyframe", 5),
}
DEST = ROOT / "output/graduation/slam_pose_r2"
WORK = Path("/dev/shm/slam_pose_r2")


def commands_for(arm: str, work: Path, run_id: str) -> dict:
    base, cap, mode, steps = ARMS[arm]
    cmd = previous.build_arm_commands(base, work, run_id, cap)
    for argv in (cmd["train"], cmd["train_slam_args"]):
        for flag, value in (("--pose_refine_mode", mode), ("--pose_refine_steps", str(steps))):
            if argv.count(flag) != 1:
                raise ValueError(f"expected one {flag} in the {base} command")
            argv[argv.index(flag) + 1] = value
    cmd.update(schema="slam-pose-r2-commands-v1", arm=arm, baseline_arm=base)
    return cmd


def evaluate(arm: str, dest: Path) -> int:
    result = json.loads((dest / "run_result.json").read_text())
    if result.get("status") != "ok" or result.get("arm") != arm:
        raise SystemExit(f"successful training record for {arm} required in {dest}")
    py = previous._resolve_train_python()
    base, cap, _, _ = ARMS[arm]
    evaluator = "eval_stage2_m3dgr" if base.startswith("d02") else "eval_oxf_pose_r1"
    if (dest / evaluator).exists():
        raise SystemExit(f"refusing to overwrite {dest / evaluator}")
    with tempfile.TemporaryDirectory(prefix="slam_pose_r2_eval_") as tmp:
        if base.startswith("d02"):
            cmd = [py, str(ROOT / "scripts/stage2_m3dgr/eval_stage2_m3dgr.py"),
                   "--arm", base, "--max-gaussians", str(cap)]
        else:
            wc = Path(tmp) / "workcopy"
            assemble_oxf_pose_workcopy(wc)
            cmd = [py, str(ROOT / "scripts/slam_pose_r1/eval_oxf_pose_r1.py"),
                   "--arm", arm, "--workcopy", str(wc), "--white-background", "--run-tls"]
        cmd.extend(["--run-dir", str(dest)])
        previous._write_json(dest / "eval_command.json", {"arm": arm, "argv": cmd})
        rc = subprocess.run(cmd, env=_ros_env(), cwd=ROOT).returncode
        previous._write_json(dest / "eval_result.json", {"arm": arm, "returncode": rc})
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("arm", choices=ARMS)
    ap.add_argument("action", choices=("dry-run", "train", "eval"))
    args = ap.parse_args()
    arm = args.arm
    dest = DEST / arm
    if args.action == "eval":
        return evaluate(arm, dest)
    base, cap, _, _ = ARMS[arm]
    work = WORK / arm
    run_id = "slam_pose_r2_" + arm
    cmds = commands_for(arm, work, run_id)
    if args.action == "dry-run":
        check = previous.preflight_arm(base, cap, dry_run=True)
        print(json.dumps({"preflight": check, "dest": str(dest), "commands": cmds}, indent=2))
        return 0 if check["ok"] else 1
    return previous._run_live(base, run_id, work, dest, cap, commands=cmds, env=_ros_env())


if __name__ == "__main__":
    raise SystemExit(main())
