#!/usr/bin/env python3
"""Unified SLAM-QUAL-R1 runner for M3DGR Dynamic02 + Oxford Spires keble_04.

Reuses `scripts/slam_pose_r1/run_slam_pose_r1.py` ROS/workcopy/lock execution
machinery for the 4 paired Step 2 arms (`seed=1`, `100.0 W / 1455 MHz`, `6144 MiB` cap):
  - `d02_qual_b0`, `d02_qual_bdg_pose` (`M3DGR Dynamic02`, `140 s @ 1.0x`)
  - `oxf_qual_b0`, `oxf_qual_bdg_pose` (`Oxford keble_04`, `360 s @ 1.0x`, `--white_background`)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1 import run_slam_pose_r1 as base_runner  # noqa: E402
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import (  # noqa: E402
    _alloc_free_port,
    _check_gpu_lock_and_idle,
    _terminate_proc,
    _wait_file,
    _wait_roscore,
)

DEFAULT_DEST_BASE = ROOT / "output" / "graduation" / "slam_qual_r1"
DEFAULT_SHM_BASE = Path("/dev/shm/slam_qual_r1")

SLAM_QUAL_ARMS: Dict[str, Dict[str, Any]] = {
    "d02_qual_b0": {"domain": "d02", "bdg": False, "pose": False, "base_arm": "d02_fix_b0"},
    "d02_qual_bdg_pose": {"domain": "d02", "bdg": True, "pose": True, "base_arm": "d02_fix_bdg_pose"},
    "oxf_qual_b0": {"domain": "oxf", "bdg": False, "pose": False, "base_arm": "oxf_fix_b0"},
    "oxf_qual_bdg_pose": {"domain": "oxf", "bdg": True, "pose": True, "base_arm": "oxf_fix_bdg_pose"},
}

QUAL_COMMON_FLAGS: List[str] = [
    "--sh_upgrade_interval", "400",
    "--lambda_normal_from_iter", "1000",
    "--lambda_dist", "0.0",
    "--slam_extend_init_opacity", "0.25",
    "--slam_latest_cloud_max", "4",
    "--densification_interval", "280",
    "--opacity_reset_interval", "4800",
    "--size_prune_from_iter", "4800",
    "--position_lr_max_steps", "10000",
    "--traj_bridge_enabled",
    "--traj_bridge_ros_pub",
]

QUAL_POSE_FLAGS: List[str] = [
    "--pose_refine_mode", "keyframe",
    "--pose_refine_steps", "5",
    "--pose_refine_lr_rot", "1e-3",
    "--pose_refine_lr_trans", "3e-3",
    "--pose_refine_prior_weight", "0.05",
    "--pose_refine_depth_weight", "0.1",
    "--pose_refine_max_trans_m", "0.15",
    "--pose_refine_max_rot_deg", "5.0",
    "--pose_refine_from_iter", "200",
]


def _build_qual_mode_flags(arm: str, work_dir: Path, max_gaussians: Optional[int]) -> List[str]:
    spec = SLAM_QUAL_ARMS[arm]
    flags = list(QUAL_COMMON_FLAGS)
    flags.extend([
        "--slam_scale_clamp",
        "--slam_scale_clamp_max_m", "0.50" if spec["domain"] == "d02" else "0.60",
    ])

    if not spec["bdg"]:
        flags.extend([
            "--sched_b2_mode", "off",
            "--history_replay_enabled",
            "--history_replay_probability", "0.3",
            "--history_replay_capacity", "32",
            "--sched_b2_snapshot_every", "1",
        ])
    else:
        flags.extend([
            "--sched_b2_mode", "three_tier",
            "--sched_b2_use_is_weights",
            "--sched_b2_u_floor", "6",
            "--sched_b2_p_replay_base", "0.35",
            "--sched_b2_anchor_slots", "24",
            "--history_replay_capacity", "32",
            "--sched_b2_snapshot_every", "1",
            "--cred_d2_mode", "fast_dis",
            "--cred_d2_odom_desawtooth",
            "--cred_d2_loss_weight",
            "--cred_d2_ssim_weight",
            "--cred_d2_soft_floor", "0.25",
            "--cred_d2_feed_sched_b",
            "--cred_d2_log_csv", str(work_dir / "cred_d2_log.csv"),
            "--dens_g2_mode", "full",
            "--dens_g2_credibility_source", "module_d",
            "--dens_g2_e_tol_m", "0.035",
            "--dens_g2_r_max_m", "0.50",
            "--dens_g2_split_grad_ratio", "0.5",
            "--dens_g2_tau_static_densify", "0.55",
            "--dens_g2_quarantine_hits", "2",
        ])
        if spec["domain"] == "d02":
            flags.append("--cred_d2_raw_cadence")
        if max_gaussians is not None and int(max_gaussians) > 0:
            flags.extend(["--dens_g2_max_gaussians", str(int(max_gaussians))])
    if spec["pose"]:
        flags.extend(QUAL_POSE_FLAGS)
    return flags


def build_qual_arm_commands(
    arm: str,
    work_dir: Path,
    run_id: str,
    max_gaussians: Optional[int] = None,
) -> Dict[str, Any]:
    spec = SLAM_QUAL_ARMS[arm]
    base_arm = spec["base_arm"]
    orig_builder = base_runner._build_mode_flags
    try:
        base_runner._build_mode_flags = lambda _a, wd, mg: _build_qual_mode_flags(arm, wd, mg)
        cmds = base_runner.build_arm_commands(base_arm, work_dir, run_id, max_gaussians=max_gaussians)
    finally:
        base_runner._build_mode_flags = orig_builder
    if spec["domain"] == "oxf":
        train_cmd = list(cmds["train"])
        for i, tok in enumerate(train_cmd):
            if tok == "--hard-sec" and i + 1 < len(train_cmd):
                train_cmd[i + 1] = "560"
        cmds["train"] = train_cmd
    cmds["schema"] = "slam-qual-r1-commands-v1"
    cmds["arm"] = arm
    return cmds


def _ros_env(extra: Optional[Dict[str, str]] = None, pp_front: Optional[List[str]] = None) -> Dict[str, str]:
    ros_py = "/opt/ros/noetic/lib/python3/dist-packages"
    ros_bin = "/opt/ros/noetic/bin"
    ros_lib = "/opt/ros/noetic/lib"
    env = dict(os.environ)
    env.update({
        "PATH": f"{ros_bin}:{env.get('PATH', '')}" if ros_bin not in env.get("PATH", "") else env.get("PATH", ""),
        "LD_LIBRARY_PATH": f"{ros_lib}:{env.get('LD_LIBRARY_PATH', '')}".strip(":"),
        "ROS_DISTRO": "noetic",
        "ROS_VERSION": "1",
        "ROS_PYTHON_VERSION": "3",
        "ROS_ROOT": "/opt/ros/noetic/share/ros",
        "ROS_ETC_DIR": "/opt/ros/noetic/etc/ros",
        "ROS_PACKAGE_PATH": "/opt/ros/noetic/share",
        "CMAKE_PREFIX_PATH": "/opt/ros/noetic",
        "PKG_CONFIG_PATH": "/opt/ros/noetic/lib/pkgconfig",
        "PYTHONUNBUFFERED": "1",
        "PYTHONPATH": ":".join(
            list(pp_front or [str(ROOT)])
            + [ros_py]
            + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
        ),
    })
    if extra:
        env.update(extra)
    return env


def run_eval_for_arm(arm: str, dest_dir: Path) -> int:
    spec = SLAM_QUAL_ARMS[arm]
    py = base_runner._resolve_train_python()
    eval_env = _ros_env()
    if spec["domain"] == "d02":
        eval_arm = "d02_fix_bdg_pose" if spec["bdg"] else "d02_fix_b0"
        cmd = [py, str(ROOT / "scripts/stage2_m3dgr/eval_stage2_m3dgr.py"), "--run-dir", str(dest_dir), "--arm", eval_arm]
        proc = subprocess.run(cmd, cwd=str(ROOT), env=eval_env, check=False)
        return int(proc.returncode)

    import tempfile
    from scripts.slam_pose_r1.build_oxf_pose_workcopy import assemble_oxf_pose_workcopy

    with tempfile.TemporaryDirectory(prefix="oxf_qual_eval_wc_") as tmp_dir:
        wc = Path(tmp_dir) / "workcopy"
        assemble_oxf_pose_workcopy(wc)
        cmd = [
            py, str(ROOT / "scripts/slam_pose_r1/eval_oxf_pose_r1.py"),
            "--run-dir", str(dest_dir),
            "--arm", arm,
            "--workcopy", str(wc),
            "--white-background",
            "--run-tls",
        ]
        proc = subprocess.run(cmd, cwd=str(ROOT), env=eval_env, check=False)
        return int(proc.returncode)


def _read_terminal_n(arm: str, dest_dir: Path) -> int:
    spec = SLAM_QUAL_ARMS[arm]
    if spec["domain"] == "d02":
        sp = dest_dir / "eval_stage2_m3dgr" / "stage2_m3dgr_arm_summary.json"
        if sp.is_file():
            data = json.loads(sp.read_text(encoding="utf-8"))
            if data.get("terminal_N"):
                return int(data["terminal_N"])
    else:
        sp = dest_dir / "eval_oxf_pose_r1" / "oxf_pose_r1_summary.json"
        if sp.is_file():
            data = json.loads(sp.read_text(encoding="utf-8"))
            tn = (data.get("forgetting") or {}).get("terminal_N") or (data.get("throughput") or {}).get("last_N")
            if tn:
                return int(tn)
    cands = sorted((dest_dir / "terminal_checkpoint").glob("terminal_*.pth"))
    if cands:
        import torch
        m_args, _ = torch.load(str(cands[-1]), map_location="cpu", weights_only=False)
        return int(m_args[1].shape[0])
    raise RuntimeError(f"Could not determine terminal_N for {arm} under {dest_dir}")


def _already_ok(dest_dir: Path) -> bool:
    rp = dest_dir / "run_result.json"
    if not rp.is_file():
        return False
    try:
        return json.loads(rp.read_text(encoding="utf-8")).get("status") == "ok"
    except Exception:
        return False


def _run_all(run_eval: bool) -> int:
    pairs = (
        ("d02_qual_b0", "d02_qual_bdg_pose"),
        ("oxf_qual_b0", "oxf_qual_bdg_pose"),
    )
    for base_arm, bdg_arm in pairs:
        base_dest = DEFAULT_DEST_BASE / base_arm
        if _already_ok(base_dest):
            print(f"[SLAM-QUAL-R1] reusing completed run {base_arm}")
            if run_eval:
                rc = run_eval_for_arm(base_arm, base_dest)
                if rc != 0:
                    return rc
        else:
            rc = _run_live(
                base_arm,
                f"slam_qual_r1_{base_arm}",
                DEFAULT_SHM_BASE / base_arm,
                base_dest,
                max_gaussians=None,
                run_eval=run_eval,
            )
            if rc != 0:
                return rc
        cap_n = _read_terminal_n(base_arm, base_dest)
        print(f"[SLAM-QUAL-R1] pinned {bdg_arm} max_gaussians={cap_n} from {base_arm}")
        bdg_dest = DEFAULT_DEST_BASE / bdg_arm
        if _already_ok(bdg_dest):
            print(f"[SLAM-QUAL-R1] reusing completed run {bdg_arm}")
            if run_eval:
                rc = run_eval_for_arm(bdg_arm, bdg_dest)
                if rc != 0:
                    return rc
        else:
            rc = _run_live(
                bdg_arm,
                f"slam_qual_r1_{bdg_arm}",
                DEFAULT_SHM_BASE / bdg_arm,
                bdg_dest,
                max_gaussians=cap_n,
                run_eval=run_eval,
            )
            if rc != 0:
                return rc
    return 0


def _run_live(arm: str, run_id: str, work_dir: Path, dest_dir: Path, max_gaussians: Optional[int], run_eval: bool) -> int:
    if dest_dir.exists() or work_dir.exists():
        raise SystemExit(f"refusing to overwrite existing {dest_dir} or {work_dir}")
    spec = SLAM_QUAL_ARMS[arm]
    chk = base_runner.preflight_arm(spec["base_arm"], max_gaussians, dry_run=False)
    if not chk["ok"]:
        raise SystemExit(f"preflight failed: {chk['problems']}")
    gpu = _check_gpu_lock_and_idle()
    if not gpu["ok"]:
        raise SystemExit(f"[blocker] GPU precheck failed: {gpu}")

    work_dir.mkdir(parents=True, exist_ok=False)
    (work_dir / "ros_home").mkdir(exist_ok=True)
    (work_dir / "ros_log").mkdir(exist_ok=True)
    if spec["domain"] == "d02":
        from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import build_r3_manifest
        base_runner._write_json(work_dir / "r3_manifest.json", build_r3_manifest("d02_b0", run_id))
    else:
        base_runner._prepare_oxford_governance(work_dir, run_id)

    cmds = build_qual_arm_commands(arm, work_dir, run_id, max_gaussians=max_gaussians)
    base_runner._write_json(work_dir / "commands.json", cmds)

    port = _alloc_free_port()
    uri = f"http://127.0.0.1:{port}"
    ros_py = "/opt/ros/noetic/lib/python3/dist-packages"
    base_env = dict(os.environ)
    pp_front = [str(work_dir / "workcopy")] if spec["domain"] == "oxf" else [str(ROOT)]
    ros_bin = "/opt/ros/noetic/bin"
    ros_lib = "/opt/ros/noetic/lib"
    base_env.update({
        "PATH": f"{ros_bin}:{base_env.get('PATH', '')}" if ros_bin not in base_env.get("PATH", "") else base_env.get("PATH", ""),
        "LD_LIBRARY_PATH": f"{ros_lib}:{base_env.get('LD_LIBRARY_PATH', '')}".strip(":"),
        "ROS_DISTRO": "noetic",
        "ROS_VERSION": "1",
        "ROS_PYTHON_VERSION": "3",
        "ROS_ROOT": "/opt/ros/noetic/share/ros",
        "ROS_ETC_DIR": "/opt/ros/noetic/etc/ros",
        "ROS_PACKAGE_PATH": "/opt/ros/noetic/share",
        "CMAKE_PREFIX_PATH": "/opt/ros/noetic",
        "PKG_CONFIG_PATH": "/opt/ros/noetic/lib/pkgconfig",
        "ROS_HOSTNAME": "127.0.0.1", "ROS_IP": "127.0.0.1", "ROS_MASTER_URI": uri,
        "ROS_HOME": str(work_dir / "ros_home"), "ROS_LOG_DIR": str(work_dir / "ros_log"),
        "PYTHONUNBUFFERED": "1",
        "PYTHONPATH": ":".join(pp_front + [ros_py] + ([base_env["PYTHONPATH"]] if base_env.get("PYTHONPATH") else [])),
    })
    train_env = dict(base_env, **cmds["env_overrides"])

    logs = {k: (work_dir / f"{k}.log").open("w", encoding="utf-8") for k in ("roscore", "publisher", "train")}
    procs: Dict[str, Optional[subprocess.Popen]] = {"roscore": None, "publisher": None, "train": None}
    result: Dict[str, Any] = {"schema": "slam-qual-r1-run-v1", "arm": arm, "run_id": run_id, "port": port, "started_utc": base_runner._now_utc()}
    t0 = time.monotonic()
    try:
        procs["roscore"] = subprocess.Popen(
            ["roscore", "-p", str(port)], env=base_env, stdout=logs["roscore"], stderr=subprocess.STDOUT, start_new_session=True
        )
        _wait_roscore(uri, timeout_sec=20.0)
        subprocess.run(["rosparam", "set", "/use_sim_time", "false"], env=base_env, check=True)
        if cmds["publisher"] is not None:
            procs["publisher"] = subprocess.Popen(
                cmds["publisher"], env=base_env, cwd=str(ROOT), stdout=logs["publisher"], stderr=subprocess.STDOUT, start_new_session=True
            )
            _wait_file(work_dir / "release_plan.json", procs["publisher"], timeout_sec=120.0)
        cwd_train = str(work_dir / "workcopy") if spec["domain"] == "oxf" else str(ROOT)
        procs["train"] = subprocess.Popen(
            cmds["train"], env=train_env, cwd=cwd_train, stdout=logs["train"], stderr=subprocess.STDOUT, start_new_session=True
        )
        wall_lim = 600.0 if spec["domain"] == "oxf" else 280.0
        deadline = time.monotonic() + wall_lim
        while procs["train"].poll() is None:
            if time.monotonic() > deadline:
                result["wall_timeout"] = True
                procs["train"].send_signal(signal.SIGINT)
                break
            time.sleep(0.5)
        result["train_rc"] = int(procs["train"].wait(timeout=30))
        if procs["publisher"] is not None:
            _terminate_proc(procs["publisher"], signal.SIGINT, 15.0)
            result["publisher_rc"] = int(procs["publisher"].returncode if procs["publisher"].returncode is not None else -1)
    except BaseException as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        for name, sig in (("train", signal.SIGINT), ("publisher", signal.SIGINT), ("roscore", signal.SIGTERM)):
            _terminate_proc(procs[name], sig, 10.0)
        for fh in logs.values():
            fh.flush()
            fh.close()
        result["wall_sec"] = round(time.monotonic() - t0, 3)
        result["finished_utc"] = base_runner._now_utc()
        pub_ok = (cmds["publisher"] is None) or (result.get("publisher_rc") == 0)
        result["status"] = "ok" if result.get("train_rc") == 0 and pub_ok and "error" not in result else "failed"
        base_runner._write_json(work_dir / "run_result.json", result)
        dest_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(work_dir, dest_dir, ignore=shutil.ignore_patterns("workcopy"))
        shutil.rmtree(work_dir, ignore_errors=True)

    if result["status"] == "ok" and run_eval:
        result["eval_rc"] = run_eval_for_arm(arm, dest_dir)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "ok" and result.get("eval_rc", 0) == 0 else 1


def main(argv: Optional[List[str]] = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if len(raw_argv) >= 2 and raw_argv[0] == "--_exec-script":
        return base_runner._prewarm_and_exec_script(raw_argv[1], raw_argv[2:])

    ap = argparse.ArgumentParser(description="SLAM-QUAL-R1 unified 4-arm runner (D02 + Oxford)")
    ap.add_argument("--arm", required=True, choices=sorted(SLAM_QUAL_ARMS) + ["all"])
    ap.add_argument("--run-id", default="")
    ap.add_argument("--max-gaussians", type=int, default=None)
    ap.add_argument("--work-dir", default="")
    ap.add_argument("--dest-dir", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--eval", action="store_true")
    args = ap.parse_args(argv)

    if args.arm == "all":
        if args.dry_run:
            for a in ("d02_qual_b0", "d02_qual_bdg_pose", "oxf_qual_b0", "oxf_qual_bdg_pose"):
                mg = 180000 if SLAM_QUAL_ARMS[a]["bdg"] else None
                wd = DEFAULT_SHM_BASE / a
                chk = base_runner.preflight_arm(SLAM_QUAL_ARMS[a]["base_arm"], mg, dry_run=True)
                cmds = build_qual_arm_commands(a, wd, f"slam_qual_r1_{a}", max_gaussians=mg)
                print(json.dumps({"ok": chk["ok"], "arm": a, "n_flags": len(cmds["train_slam_args"])}))
                if not chk["ok"]:
                    return 1
            return 0
        return _run_all(run_eval=bool(args.eval))

    run_id = args.run_id or f"slam_qual_r1_{args.arm}"
    work_dir = Path(args.work_dir).resolve() if args.work_dir else (DEFAULT_SHM_BASE / args.arm)
    dest_dir = Path(args.dest_dir).resolve() if args.dest_dir else (DEFAULT_DEST_BASE / args.arm)
    spec = SLAM_QUAL_ARMS[args.arm]

    if args.dry_run:
        chk = base_runner.preflight_arm(spec["base_arm"], args.max_gaussians, dry_run=True)
        cmds = build_qual_arm_commands(args.arm, work_dir, run_id, max_gaussians=args.max_gaussians)
        out_dir = dest_dir if args.dest_dir else work_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        base_runner._write_json(out_dir / "commands.json", cmds)
        base_runner._write_json(out_dir / "dry_run.json", {"ok": chk["ok"], "arm": args.arm, "preflight": chk, "no_ros_no_gpu": True})
        print(json.dumps({"ok": chk["ok"], "arm": args.arm, "problems": chk["problems"], "out_dir": str(out_dir)}))
        return 0 if chk["ok"] else 1

    return _run_live(args.arm, run_id, work_dir, dest_dir, max_gaussians=args.max_gaussians, run_eval=bool(args.eval))


if __name__ == "__main__":
    raise SystemExit(main())
