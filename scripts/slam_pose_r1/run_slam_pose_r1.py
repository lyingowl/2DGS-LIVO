#!/usr/bin/env python3
"""Unified SLAM-POSE-R1 runner for M3DGR Dynamic02 (4 arms) + Oxford Spires keble_04 (2 arms).

Implements the exact paired protocol in `docs/graduation/slam_pose_fix_prereg.md`:
  - `D02` (`140 s @ 1.0x`, `seed=1`, `imu_fastlivo`, root `train_slam.py`):
    `d02_fix_b0`, `d02_fix_pose_b0`, `d02_fix_bdg`, `d02_fix_bdg_pose`
  - `Oxford keble_04` (`360 s @ 1.0x`, `seed=1`, `imu_fastlivo`, `--white_background`,
    isolated workcopy via `build_oxf_pose_workcopy.py` + `oxford_guard.py` + `b1_leak_watchdog.py`):
    `oxf_fix_b0`, `oxf_fix_bdg_pose`

Zero legacy YOLO/dynamic-mask flags, zero external-mount references, strict 6144 MiB VRAM cap
via `utils.gpu_laptop_emu --no-hw-lock` under external `100.0 W / 1455 MHz` lock.
"""
from __future__ import annotations

import argparse
import json
import os
import runpy
import shutil
import signal
import socket
import subprocess
import sys
import time
import xmlrpc.client
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1.build_oxf_pose_workcopy import assemble_oxf_pose_workcopy  # noqa: E402
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import (  # noqa: E402
    PF1_SCRIPT,
    PUBLISHER_PYTHON,
    SEQUENCES,
    TRAIN_ACCEPT_MIN_INTERVAL_SEC,
    TRAIN_PYTHON,
    TRAIN_SCRIPT,
    _alloc_free_port,
    _check_gpu_lock_and_idle,
    _terminate_proc,
    _wait_file,
    _wait_roscore,
)

DEFAULT_DEST_BASE = ROOT / "output" / "graduation" / "slam_pose_r1"
DEFAULT_SHM_BASE = Path("/dev/shm/slam_pose_r1")
OX = ROOT / "output" / "cross_dataset" / "oxford_spires"
OX_REPLAY = OX / "runs" / "20261119T_oxf_ram_fix" / "replay"
OX_SPLIT = OX / "integration" / "inputs" / "official_cam0_split.json"
OX_OFFICIAL_128 = OX / "eval" / "o2" / "manifest_official_cam0_128.json"
OX_CAND_DIR = OX / "diagnostics" / "oxf_b1_cpu_fix" / "candidate_configs"
OX_CALIB = ROOT / "config" / "pinhole_oxford_320x240.yaml"
OX_GUARD = OX / "integration" / "tools" / "oxford_guard.py"
OX_WATCHDOG = ROOT / "cross_dataset" / "oxford_spires" / "oxf_full_b1" / "b1_leak_watchdog.py"
OX_R4_GATE_DIR = ROOT / "cross_dataset" / "oxford_spires" / "oxf_full_b1"

FIX_BASE_FLAGS: List[str] = [
    "--slam_scale_clamp",
    "--slam_scale_clamp_max_m", "0.25",
    "--slam_latest_cloud_max", "4",
    "--densification_interval", "280",
    "--opacity_reset_interval", "4800",
    "--size_prune_from_iter", "4800",
    "--position_lr_max_steps", "30000",
    "--lambda_dist", "0.0",
    "--lambda_normal_from_iter", "7000",
    "--traj_bridge_enabled",
    "--traj_bridge_ros_pub",
]

POSE_FLAGS: List[str] = [
    "--pose_refine_mode", "keyframe",
    "--pose_refine_steps", "10",
    "--pose_refine_lr_rot", "1e-3",
    "--pose_refine_lr_trans", "3e-3",
    "--pose_refine_prior_weight", "0.05",
    "--pose_refine_depth_weight", "0.1",
    "--pose_refine_max_trans_m", "0.15",
    "--pose_refine_max_rot_deg", "5.0",
    "--pose_refine_from_iter", "200",
]

SLAM_POSE_ARMS: Dict[str, Dict[str, Any]] = {
    "d02_fix_b0": {"domain": "d02", "bdg": False, "pose": False},
    "d02_fix_pose_b0": {"domain": "d02", "bdg": False, "pose": True},
    "d02_fix_bdg": {"domain": "d02", "bdg": True, "pose": False},
    "d02_fix_bdg_pose": {"domain": "d02", "bdg": True, "pose": True},
    "oxf_fix_b0": {"domain": "oxf", "bdg": False, "pose": False},
    "oxf_fix_bdg_pose": {"domain": "oxf", "bdg": True, "pose": True},
}


def _now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _resolve_train_python() -> str:
    return TRAIN_PYTHON if os.path.isfile(TRAIN_PYTHON) else sys.executable


def _build_mode_flags(arm: str, work_dir: Path, max_gaussians: Optional[int]) -> List[str]:
    spec = SLAM_POSE_ARMS[arm]
    flags = list(FIX_BASE_FLAGS)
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
            "--cred_d2_soft_floor", "0.25",
            "--cred_d2_feed_sched_b",
            "--cred_d2_raw_cadence",
            "--cred_d2_log_csv", str(work_dir / "cred_d2_log.csv"),
            "--dens_g2_mode", "full",
            "--dens_g2_credibility_source", "module_d",
            "--dens_g2_e_tol_m", "0.035",
            "--dens_g2_r_max_m", "0.50",
            "--dens_g2_split_grad_ratio", "0.5",
            "--dens_g2_tau_static_densify", "0.55",
            "--dens_g2_quarantine_hits", "2",
        ])
        if max_gaussians is not None and int(max_gaussians) > 0:
            flags.extend(["--dens_g2_max_gaussians", str(int(max_gaussians))])
    if spec["pose"]:
        flags.extend(POSE_FLAGS)
    return flags


def build_arm_commands(arm: str, work_dir: Path, run_id: str, max_gaussians: Optional[int] = None) -> Dict[str, Any]:
    spec = SLAM_POSE_ARMS[arm]
    py_train = _resolve_train_python()
    mode_flags = _build_mode_flags(arm, work_dir, max_gaussians)
    env_overrides = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"} if spec["bdg"] else {}

    if spec["domain"] == "d02":
        seq = SEQUENCES["d02"]
        inp: Path = seq["input_dir"]
        publisher = [
            PUBLISHER_PYTHON, str(PF1_SCRIPT),
            "--bag", str(seq["bag"]),
            "--manifest", str(inp / "derived_bag_manifest.json"),
            "--bag-sha256", "",
            "--run-id", run_id,
            "--out-dir", str(work_dir),
            "--ready-dir", str(work_dir / "ready"),
            "--provenance-file", str(work_dir / "bag_provenance.jsonl"),
            "--rate", "1.0",
            "--target-progress", "140.000000",
            "--hard-limit", "170.000000",
            "--deadline-offset-sec", "160.000000",
            "--ready-timeout", "120.0",
            "--subscriber-timeout", "60.0",
        ]
        train_args = [
            "-s", str(ROOT), "-m", str(work_dir / "model"),
            "--calib_yaml", str(seq["calib_yaml"]),
            "--pose_chain", "imu_fastlivo",
            "--pose_chain_fastlivo_config", str(seq["fastlivo_config"]),
            "--seed", "1", "--window_size", "32", "--opacity_reset_value", "0.1",
            "--test_iterations", "999999999",
            "--frame_lifecycle_csv", "--frame_lifecycle_run_id", run_id,
            "--frame_identity_probe_path", str(work_dir / "frame_identity_probe.jsonl"),
            "--frame_identity_probe_run_id", run_id,
            "--eval_skip_lpips",
            "--train_accept_min_interval_sec", TRAIN_ACCEPT_MIN_INTERVAL_SEC,
            "--provider_new_frame_priority_n", "1",
            "--aux_depth_unknown_policy", "skip",
            "--lockfree_dedup", "--b8_unlock_lockfree_r4", "--b8_light_r4_audit",
            "--tmr_handshake_run_id", run_id,
            "--tmr_time_alignment_mode", "recv",
            "--tmr_identity_split", str(inp / "identity_split.json"),
            "--tmr_stop_gate", "--tmr_stop_margin_sec", "0.5", "--tmr_submit_ledger",
            "--tmr_r4_dir", str(work_dir / "r4"),
            "--tmr_handshake_dir", str(work_dir / "ready"),
            "--bag_provenance_file", str(work_dir / "bag_provenance.jsonl"),
            "--tmr_release_plan", str(work_dir / "release_plan.json"),
            "--tmr_r3_manifest", str(work_dir / "r3_manifest.json"),
            "--tmr_terminal_eval_dir", str(work_dir / "terminal_fixed40"),
            "--tmr_terminal_checkpoint_dir", str(work_dir / "terminal_checkpoint"),
            "--history_replay_log", str(work_dir / "history_replay_log.csv"),
            *mode_flags,
        ]
        emu_train = [
            py_train, "-m", "utils.gpu_laptop_emu",
            "--device", "0", "--vram-limit-mib", "6144",
            "--telemetry-jsonl", str(work_dir / "gpu_telemetry.jsonl"),
            "--summary-json", str(work_dir / "gpu_telemetry_summary.json"),
            "--no-hw-lock",
            "--run-script", str(Path(__file__).resolve()),
            "--", "--_exec-script", str(TRAIN_SCRIPT), *train_args,
        ]
        return {
            "schema": "slam-pose-r1-commands-v1", "arm": arm, "domain": "d02",
            "run_id": run_id, "env_overrides": env_overrides,
            "publisher": publisher, "train": emu_train, "train_slam_args": train_args,
        }

    # Oxford keble_04
    gov = work_dir / "governance"
    wc = work_dir / "workcopy"
    train_args = [
        "-s", str(ROOT), "-m", str(work_dir / "model"),
        "--calib_yaml", str(OX_CALIB),
        "--pose_chain", "imu_fastlivo",
        "--causal_replay_dir", str(OX_REPLAY),
        "--causal_ready_path", str(gov / "ready_runtime.json"),
        "--oxford_split_manifest", str(OX_SPLIT),
        "--oxf_gate_source_continuity",
        "--white_background",
        "--seed", "1", "--window_size", "32", "--opacity_reset_value", "0.1",
        "--test_iterations", "999999999",
        "--frame_lifecycle_csv", "--frame_lifecycle_run_id", run_id,
        "--frame_identity_probe_path", str(work_dir / "frame_identity_probe.jsonl"),
        "--frame_identity_probe_run_id", run_id,
        "--eval_skip_lpips",
        "--train_accept_min_interval_sec", TRAIN_ACCEPT_MIN_INTERVAL_SEC,
        "--provider_new_frame_priority_n", "1",
        "--aux_depth_unknown_policy", "skip",
        "--lockfree_dedup", "--b8_unlock_lockfree_r4", "--b8_light_r4_audit",
        "--history_replay_log", str(work_dir / "history_replay_log.csv"),
        "--tmr_release_plan", str(gov / "release_plan.json"),
        "--tmr_r3_manifest", str(gov / "r3_manifest.json"),
        "--tmr_stop_gate", "--tmr_stop_margin_sec", "0.5",
        "--tmr_r4_dir", str(work_dir / "r4"),
        "--tmr_submit_ledger",
        "--tmr_terminal_checkpoint_dir", str(work_dir / "terminal_checkpoint"),
        *mode_flags,
    ]
    emu_train = [
        py_train, str(OX_GUARD),
        "--ready-path", str(gov / "ready_runtime.json"),
        "--hard-sec", "480", "--work-sec", "419", "--startup-sec", "0", "--grace-sec", "5",
        "--status-path", str(gov / "guard_status.json"),
        "--watermark-path", str(work_dir / "model" / "tmr_r3" / "terminal" / "manifest.json"),
        "--log", str(work_dir / "train_console.log"), "--echo", "--",
        py_train, str(OX_WATCHDOG),
        "--run-dir", str(work_dir),
        "--split-manifest", str(OX_SPLIT),
        "--poll-sec", "0.10",
        "--status-path", str(gov / "leak_watchdog_status.json"),
        "--",
        py_train, "-m", "utils.gpu_laptop_emu",
        "--device", "0", "--vram-limit-mib", "6144",
        "--telemetry-jsonl", str(work_dir / "gpu_telemetry.jsonl"),
        "--summary-json", str(work_dir / "gpu_telemetry_summary.json"),
        "--no-hw-lock",
        "--run-script", str(wc / "train_slam.py"),
        "--", *train_args,
    ]
    return {
        "schema": "slam-pose-r1-commands-v1", "arm": arm, "domain": "oxf",
        "run_id": run_id, "env_overrides": env_overrides,
        "publisher": None, "train": emu_train, "train_slam_args": train_args,
    }


def preflight_arm(arm: str, max_gaussians: Optional[int], dry_run: bool) -> Dict[str, Any]:
    spec = SLAM_POSE_ARMS[arm]
    problems: List[str] = []
    if spec["domain"] == "d02":
        seq = SEQUENCES["d02"]
        req = [
            PF1_SCRIPT, TRAIN_SCRIPT, seq["bag"], seq["calib_yaml"], seq["fastlivo_config"],
            seq["input_dir"] / "identity_split.json", seq["input_dir"] / "fixed40_eval_manifest.json",
            seq["eval_boxes"], ROOT / "output/stage_sota/dyn_v1/ate/D02_GT.tum",
        ]
    else:
        req = [
            OX_REPLAY / "manifest.jsonl", OX_SPLIT, OX_OFFICIAL_128, OX_CALIB,
            OX_GUARD, OX_WATCHDOG, OX / "assets" / "downloads" / "gt-tum.txt",
            OX / "diagnostics" / "oxf_domain" / "raw_virtual",
        ]
    for p in req:
        if not Path(p).exists():
            problems.append(f"missing local input: {p}")
    if spec["bdg"] and not dry_run and (max_gaussians is None or int(max_gaussians) <= 0):
        problems.append(f"arm {arm} requires explicit --max-gaussians > 0 (pinned from paired baseline)")
    return {"ok": not problems, "problems": problems}


def _prepare_oxford_governance(work_dir: Path, run_id: str) -> None:
    if str(OX_R4_GATE_DIR) not in sys.path:
        sys.path.insert(0, str(OX_R4_GATE_DIR))
    import r4_entry_gate

    rp_cand = json.loads((OX_CAND_DIR / "release_plan_candidate.json").read_text(encoding="utf-8"))
    r3_cand = json.loads((OX_CAND_DIR / "r3_manifest_candidate.json").read_text(encoding="utf-8"))
    rp, r3, _actual_replay = r4_entry_gate.build_and_validate_r4_configs(
        rp_cand, r3_cand, run_id=run_id,
        source_bag_run_id=r4_entry_gate.DEFAULT_SOURCE_BAG_RUN_ID,
        replay_dir=OX_REPLAY, split_path=OX_SPLIT,
        hard_limit_sec=r4_entry_gate.DEFAULT_HARD_LIMIT_SEC,
    )
    gov = work_dir / "governance"
    _write_json(gov / "release_plan.json", rp)
    _write_json(gov / "r3_manifest.json", r3)
    assemble_oxf_pose_workcopy(work_dir / "workcopy")


def _run_live(arm: str, run_id: str, work_dir: Path, dest_dir: Path, max_gaussians: Optional[int],
              *, commands: Optional[Dict[str, Any]] = None, env: Optional[Dict[str, str]] = None) -> int:
    if dest_dir.exists() or work_dir.exists():
        raise SystemExit(f"refusing to overwrite existing {dest_dir} or {work_dir}")
    chk = preflight_arm(arm, max_gaussians, dry_run=False)
    if not chk["ok"]:
        raise SystemExit(f"preflight failed: {chk['problems']}")
    gpu = _check_gpu_lock_and_idle()
    if not gpu["ok"]:
        raise SystemExit(f"[blocker] GPU precheck failed: {gpu}")

    work_dir.mkdir(parents=True, exist_ok=False)
    (work_dir / "ros_home").mkdir(exist_ok=True)
    (work_dir / "ros_log").mkdir(exist_ok=True)
    spec = SLAM_POSE_ARMS[arm]
    if spec["domain"] == "d02":
        from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import build_r3_manifest
        _write_json(work_dir / "r3_manifest.json", build_r3_manifest("d02_b0", run_id))
    else:
        _prepare_oxford_governance(work_dir, run_id)

    cmds = commands if commands is not None else build_arm_commands(arm, work_dir, run_id, max_gaussians=max_gaussians)
    _write_json(work_dir / "commands.json", cmds)

    port = _alloc_free_port()
    uri = f"http://127.0.0.1:{port}"
    ros_py = "/opt/ros/noetic/lib/python3/dist-packages"
    base_env = dict(os.environ if env is None else env)
    pp_front = [str(work_dir / "workcopy")] if spec["domain"] == "oxf" else [str(ROOT)]
    base_env.update({
        "ROS_HOSTNAME": "127.0.0.1", "ROS_IP": "127.0.0.1", "ROS_MASTER_URI": uri,
        "ROS_HOME": str(work_dir / "ros_home"), "ROS_LOG_DIR": str(work_dir / "ros_log"),
        "PYTHONUNBUFFERED": "1",
        "PYTHONPATH": ":".join(pp_front + [ros_py] + ([base_env["PYTHONPATH"]] if base_env.get("PYTHONPATH") else [])),
    })
    train_env = dict(base_env, **cmds["env_overrides"])

    logs = {k: (work_dir / f"{k}.log").open("w", encoding="utf-8") for k in ("roscore", "publisher", "train")}
    procs: Dict[str, Optional[subprocess.Popen]] = {"roscore": None, "publisher": None, "train": None}
    result: Dict[str, Any] = {"schema": "slam-pose-r1-run-v1", "arm": cmds["arm"], "run_id": run_id, "port": port, "started_utc": _now_utc()}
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
        wall_lim = 520.0 if spec["domain"] == "oxf" else 280.0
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
        result["finished_utc"] = _now_utc()
        pub_ok = (cmds["publisher"] is None) or (result.get("publisher_rc") == 0)
        result["status"] = "ok" if result.get("train_rc") == 0 and pub_ok and "error" not in result else "failed"
        _write_json(work_dir / "run_result.json", result)
        dest_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(work_dir, dest_dir, ignore=shutil.ignore_patterns("workcopy"))
        shutil.rmtree(work_dir, ignore_errors=True)

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "ok" else 1


def _prewarm_and_exec_script(script_path: str, slam_args: List[str]) -> int:
    import torch
    from simple_knn._C import distCUDA2

    if torch.cuda.is_available():
        a = torch.randn((16, 3), device="cuda", dtype=torch.float32)
        _ = distCUDA2(a)
        _ = torch.cross(a, a, dim=-1)
        torch.cuda.synchronize()
        del a, _
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
    sys.argv = [script_path, *slam_args]
    runpy.run_path(script_path, run_name="__main__")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if len(raw_argv) >= 2 and raw_argv[0] == "--_exec-script":
        return _prewarm_and_exec_script(raw_argv[1], raw_argv[2:])

    ap = argparse.ArgumentParser(description="SLAM-POSE-R1 unified 6-arm runner (D02 + Oxford)")
    ap.add_argument("--arm", required=True, choices=sorted(SLAM_POSE_ARMS))
    ap.add_argument("--run-id", default="")
    ap.add_argument("--max-gaussians", type=int, default=None)
    ap.add_argument("--work-dir", default="")
    ap.add_argument("--dest-dir", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    run_id = args.run_id or f"slam_pose_r1_{args.arm}"
    work_dir = Path(args.work_dir).resolve() if args.work_dir else (DEFAULT_SHM_BASE / args.arm)
    dest_dir = Path(args.dest_dir).resolve() if args.dest_dir else (DEFAULT_DEST_BASE / args.arm)

    if args.dry_run:
        chk = preflight_arm(args.arm, args.max_gaussians, dry_run=True)
        cmds = build_arm_commands(args.arm, work_dir, run_id, max_gaussians=args.max_gaussians)
        out_dir = dest_dir if args.dest_dir else work_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        _write_json(out_dir / "commands.json", cmds)
        _write_json(out_dir / "dry_run.json", {"ok": chk["ok"], "arm": args.arm, "preflight": chk, "no_ros_no_gpu": True})
        print(json.dumps({"ok": chk["ok"], "arm": args.arm, "problems": chk["problems"], "out_dir": str(out_dir)}))
        return 0 if chk["ok"] else 1

    return _run_live(args.arm, run_id, work_dir, dest_dir, max_gaussians=args.max_gaussians)


if __name__ == "__main__":
    raise SystemExit(main())
