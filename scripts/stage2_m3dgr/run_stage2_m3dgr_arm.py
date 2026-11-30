#!/usr/bin/env python3
"""Stage 2 M3DGR (Dynamic02 + Occlusion01) single-arm live-ROS runner.

Executes root ``train_slam.py`` directly (zero core SLAM edits, zero legacy YOLO
or depth/residual dynamic masks) wrapped in ``utils.gpu_laptop_emu`` (6144 MiB
VRAM ceiling + 1 Hz telemetry under the external 100 W / 1455 MHz lock) alongside
``scripts/pf1_handshake.py`` on a private dynamically-allocated loopback roscore
inside ``/dev/shm/stage2_m3dgr/<arm>``, then archives to
``output/graduation/stage2_m3dgr/<arm>/`` and cleans ``/dev/shm``.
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
PUBLISHER_PYTHON = "/usr/bin/python3"
TRAIN_PYTHON = "/home/zcyf/anaconda3/envs/surfel_splatting/bin/python"
PF1_SCRIPT = ROOT / "scripts" / "pf1_handshake.py"
TRAIN_SCRIPT = ROOT / "train_slam.py"
DEFAULT_DEST_BASE = ROOT / "output" / "graduation" / "stage2_m3dgr"
DEFAULT_SHM_BASE = Path("/dev/shm/stage2_m3dgr")

TARGET_PROGRESS_SEC = 140.0
DEADLINE_OFFSET_SEC = 160.0
HARD_LIMIT_SEC = 170.0
STOP_MARGIN_SEC = 0.5
TRAIN_ACCEPT_MIN_INTERVAL_SEC = "1.4285714286"
SEED = 1
WALL_DEADLINE_SEC = 280.0

SEQUENCES: Dict[str, Dict[str, Any]] = {
    "d02": {
        "bag": ROOT / "output/stage_sota/dyn_v1/replay/run/derived_dynamic02.bag",
        "calib_yaml": ROOT / "output/stage_sota/dyn_v1/config/pinhole_m3dgr.yaml",
        "fastlivo_config": ROOT / "output/stage_sota/dyn_v1/config/m3dgr_mid360.yaml",
        "input_dir": ROOT / "output/stage_sota/dyn_v1/input",
        "gt_dir": ROOT / "output/stage_sota/dyn_v1/final_eval/gt_export/gt",
        "eval_boxes": ROOT / "output/stage_sota/dyn_v1/final_eval/eval_boxes/fixed40_eval_boxes.json",
        "pose_chain": "imu_fastlivo",
    },
    "occ": {
        "bag": ROOT / "output/stage_sota/cross_c1/replay/run/derived_occlusion01.bag",
        "calib_yaml": ROOT / "output/stage_sota/cross_c1/config/pinhole_m3dgr.yaml",
        "fastlivo_config": ROOT / "output/stage_sota/cross_c1/config/m3dgr_mid360.yaml",
        "input_dir": ROOT / "output/stage_sota/cross_c1/input",
        "gt_dir": ROOT / "output/stage_sota/cross_c1/final_eval/gt",
        "eval_boxes": None,
        "pose_chain": "lidar_legacy",
    },
}

ARM_SPECS: Dict[str, Dict[str, Any]] = {
    "d02_b0": {"seq": "d02", "sched": "b0", "cred": False, "feed_b": False, "dens": False},
    "d02_b3a": {"seq": "d02", "sched": "b3a", "cred": False, "feed_b": False, "dens": False},
    "d02_d3": {"seq": "d02", "sched": "b0", "cred": True, "feed_b": False, "dens": False},
    "d02_bd3": {"seq": "d02", "sched": "b3a", "cred": True, "feed_b": True, "dens": False},
    "d02_bdg3": {"seq": "d02", "sched": "b3a", "cred": True, "feed_b": True, "dens": True},
    "occ_b0": {"seq": "occ", "sched": "b0", "cred": False, "feed_b": False, "dens": False},
    "occ_bd3": {"seq": "occ", "sched": "b3a", "cred": True, "feed_b": True, "dens": False},
    "occ_bdg3": {"seq": "occ", "sched": "b3a", "cred": True, "feed_b": True, "dens": True},
}


def _now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _alloc_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _resolve_train_python() -> str:
    return TRAIN_PYTHON if os.path.isfile(TRAIN_PYTHON) else sys.executable


def build_r3_manifest(arm: str, run_id: str) -> Dict[str, Any]:
    spec = ARM_SPECS[arm]
    seq = SEQUENCES[spec["seq"]]
    inp: Path = seq["input_dir"]
    bag_manifest = json.loads((inp / "derived_bag_manifest.json").read_text(encoding="utf-8"))
    return {
        "schema": "tmr-r3b-manifest-v2",
        "target_progress_sec": TARGET_PROGRESS_SEC,
        "targets_sec": [TARGET_PROGRESS_SEC],
        "checkpoint_targets_sec": [TARGET_PROGRESS_SEC],
        "deadline_offset_sec": DEADLINE_OFFSET_SEC,
        "wall_budget_sec": DEADLINE_OFFSET_SEC,
        "terminal_snapshot": True,
        "terminal_watermark": "actual consumed progress at capture; never target 140",
        "frozen_train_md5s": [],
        "expected_train40": 0,
        "train40_source": f"disabled: STAGE2-M3DGR ({arm}) uses frozen identity split",
        "train40_selected_count": 0,
        "cal21_md5s": [],
        "hist60_md5s": [],
        "frozen_holdout_md5s": [],
        "hist60_split_applicability": {"train": None, "test": None},
        "identity_split_manifest": str(inp / "identity_split.json"),
        "fixed40_manifest": str(inp / "fixed40_eval_manifest.json"),
        "reference_camera_package": "required; no frame deletion",
        "probe_protocol": "disabled; no first/exit probe list in this version",
        "probe_selected_sha256": None,
        "evidence_kind": "record-level derived bag boundary; source mapping frozen separately",
        "mapping": {
            "scope": "bag_record",
            "bag_run_id": run_id,
            "bag_sha256": "",
            "publication_origin_sec": bag_manifest["publication_origin_sec"],
            "topic_offsets_sec": {"rgb": 0.0, "odom": 0.0, "cloud": 0.0},
        },
        "support_domain_sources": {
            "service": "R4 flow ledger",
            "terminal": "actual admitted watermark",
            "terminal_test": "frozen identity split; no MD5 domains",
        },
        "terminal_post_eval": {
            "denominator": "fixed 40 pre-declared test identities",
            "identities": "linspace over the frozen test split, before the GPU run",
            "primary_metric": "whole-image PSNR/SSIM/LPIPS plus D02 outside-box/strict-bg/inside-box",
            "timing": "post-deadline evaluation elapsed reported separately",
        },
    }


def _build_arm_flags(arm: str, work_dir: Path, max_gaussians: Optional[int]) -> List[str]:
    spec = ARM_SPECS[arm]
    flags: List[str] = []
    if spec["sched"] == "b0":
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
        ])
    if spec["cred"]:
        flags.extend([
            "--cred_d2_mode", "fast_dis",
            "--cred_d2_odom_desawtooth",
            "--cred_d2_loss_weight",
            "--cred_d2_soft_floor", "0.25",
            "--cred_d2_log_csv", str(work_dir / "cred_d2_log.csv"),
        ])
        if spec["feed_b"]:
            flags.append("--cred_d2_feed_sched_b")
    if spec["dens"]:
        cap = int(max_gaussians or 0)
        flags.extend([
            "--dens_g2_mode", "full",
            "--dens_g2_credibility_source", "module_d",
            "--dens_g2_e_tol_m", "0.035",
            "--dens_g2_r_max_m", "0.50",
            "--dens_g2_split_grad_ratio", "0.5",
            "--dens_g2_tau_static_densify", "0.55",
            "--dens_g2_quarantine_hits", "2",
            "--dens_g2_max_gaussians", str(cap),
        ])
    return flags


def build_commands(
    arm: str,
    work_dir: Path,
    run_id: str,
    max_gaussians: Optional[int] = None,
    train_python: Optional[str] = None,
) -> Dict[str, Any]:
    spec = ARM_SPECS[arm]
    seq = SEQUENCES[spec["seq"]]
    inp: Path = seq["input_dir"]
    py_train = train_python or _resolve_train_python()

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
        "--target-progress", f"{TARGET_PROGRESS_SEC:.6f}",
        "--hard-limit", f"{HARD_LIMIT_SEC:.6f}",
        "--deadline-offset-sec", f"{DEADLINE_OFFSET_SEC:.6f}",
        "--ready-timeout", "120.0",
        "--subscriber-timeout", "60.0",
    ]

    train_args = [
        "-s", str(ROOT),
        "-m", str(work_dir / "model"),
        "--calib_yaml", str(seq["calib_yaml"]),
        "--seed", str(SEED),
        "--window_size", "32",
        "--opacity_reset_value", "0.1",
        "--test_iterations", "999999999",
        "--frame_lifecycle_csv",
        "--frame_lifecycle_run_id", run_id,
        "--frame_identity_probe_path", str(work_dir / "frame_identity_probe.jsonl"),
        "--frame_identity_probe_run_id", run_id,
        "--eval_skip_lpips",
        "--tmr_handshake_run_id", run_id,
        "--tmr_identity_split", str(inp / "identity_split.json"),
        "--tmr_time_alignment_mode", "recv",
        "--provider_new_frame_priority_n", "1",
        "--aux_depth_unknown_policy", "skip",
        "--tmr_terminal_eval_manifest", "",
        "--tmr_terminal_eval_alternatives", "",
        "--tmr_submit_ledger",
        "--tmr_stop_gate",
        "--tmr_stop_margin_sec", f"{STOP_MARGIN_SEC:.9f}",
        "--train_accept_min_interval_sec", TRAIN_ACCEPT_MIN_INTERVAL_SEC,
        "--lockfree_dedup",
        "--b8_unlock_lockfree_r4",
        "--b8_light_r4_audit",
        "--densification_interval", "280",
        "--opacity_reset_interval", "4800",
        "--size_prune_from_iter", "4800",
        "--pose_chain", str(seq["pose_chain"]),
    ]
    if seq["pose_chain"] == "imu_fastlivo":
        train_args.extend(["--pose_chain_fastlivo_config", str(seq["fastlivo_config"])])
    train_args.extend([
        "--tmr_r4_dir", str(work_dir / "r4"),
        "--tmr_handshake_dir", str(work_dir / "ready"),
        "--bag_provenance_file", str(work_dir / "bag_provenance.jsonl"),
        "--tmr_release_plan", str(work_dir / "release_plan.json"),
        "--tmr_r3_manifest", str(work_dir / "r3_manifest.json"),
        "--tmr_terminal_eval_dir", str(work_dir / "terminal_fixed40"),
        "--tmr_terminal_checkpoint_dir", str(work_dir / "terminal_checkpoint"),
        "--history_replay_log", str(work_dir / "history_replay_log.csv"),
    ])
    train_args.extend(_build_arm_flags(arm, work_dir, max_gaussians))

    emu_train = [
        py_train, "-m", "utils.gpu_laptop_emu",
        "--device", "0",
        "--vram-limit-mib", "6144",
        "--telemetry-jsonl", str(work_dir / "gpu_telemetry.jsonl"),
        "--summary-json", str(work_dir / "gpu_telemetry_summary.json"),
        "--no-hw-lock",
        "--run-script", str(Path(__file__).resolve()),
        "--",
        "--_exec-train-slam",
        *train_args,
    ]
    env_overrides = (
        {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"} if spec["cred"] else {}
    )
    return {
        "schema": "stage2-m3dgr-commands-v1",
        "arm": arm,
        "run_id": run_id,
        "sequence": spec["seq"],
        "pose_chain": seq["pose_chain"],
        "train_accept_min_interval_sec": float(TRAIN_ACCEPT_MIN_INTERVAL_SEC),
        "env_overrides": env_overrides,
        "publisher": publisher,
        "train": emu_train,
        "train_slam_args": train_args,
    }


def preflight_inputs(arm: str, max_gaussians: Optional[int], dry_run: bool) -> Dict[str, Any]:
    spec = ARM_SPECS[arm]
    seq = SEQUENCES[spec["seq"]]
    inp: Path = seq["input_dir"]
    problems: List[str] = []
    required = [
        PF1_SCRIPT,
        TRAIN_SCRIPT,
        seq["bag"],
        seq["calib_yaml"],
        seq["fastlivo_config"],
        inp / "derived_bag_manifest.json",
        inp / "identity_split.json",
        inp / "fixed40_eval_manifest.json",
        seq["gt_dir"],
    ]
    if seq["eval_boxes"] is not None:
        required.append(seq["eval_boxes"])
    for p in required:
        if not Path(p).exists():
            problems.append(f"missing local input: {p}")
    if spec["dens"] and not dry_run and (max_gaussians is None or int(max_gaussians) <= 0):
        problems.append(f"arm {arm} requires explicit --max-gaussians > 0 (pinned from baseline)")
    return {"ok": not problems, "problems": problems}


def _check_gpu_lock_and_idle() -> Dict[str, Any]:
    pl_raw = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=power.limit", "--format=csv,noheader,nounits"],
        text=True,
        timeout=10,
    ).strip().splitlines()[0].strip()
    apps_raw = subprocess.check_output(
        ["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader"],
        text=True,
        timeout=10,
    ).strip()
    n_procs = len([ln for ln in apps_raw.splitlines() if ln.strip()])
    pl_val = float(pl_raw)
    ok = abs(pl_val - 100.0) <= 1.0 and n_procs == 0
    return {"ok": ok, "power_limit_w": pl_val, "gpu_compute_procs": n_procs}


def _wait_roscore(uri: str, timeout_sec: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            code, _, _ = xmlrpc.client.ServerProxy(uri).getUri("/stage2_m3dgr_preflight")
            if code == 1:
                return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"private roscore failed to become ready at {uri}")


def _wait_file(path: Path, proc: subprocess.Popen, timeout_sec: float = 120.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if path.is_file() and path.stat().st_size > 0:
            return
        if proc.poll() is not None:
            raise RuntimeError(f"publisher exited (rc={proc.returncode}) before writing {path}")
        time.sleep(0.1)
    raise RuntimeError(f"timed out after {timeout_sec}s waiting for {path}")


def _terminate_proc(proc: Optional[subprocess.Popen], sig: int = signal.SIGINT, wait_s: float = 10.0) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.send_signal(sig)
        proc.wait(timeout=wait_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def _append_ledger(dest_base: Path, arm: str, stage: str, detail: str) -> None:
    ledger = dest_base / "launch_ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    row = {"utc": _now_utc(), "arm": arm, "stage": stage, "detail": detail}
    with ledger.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")


def run_live(
    arm: str,
    run_id: str,
    work_dir: Path,
    dest_dir: Path,
    max_gaussians: Optional[int],
    skip_gpu_check: bool = False,
) -> int:
    if dest_dir.exists():
        raise SystemExit(f"refusing to overwrite existing destination: {dest_dir}")
    if work_dir.exists():
        raise SystemExit(f"refusing to overwrite existing work_dir: {work_dir}")
    chk = preflight_inputs(arm, max_gaussians, dry_run=False)
    if not chk["ok"]:
        raise SystemExit(f"preflight failed: {chk['problems']}")
    if not skip_gpu_check:
        gpu = _check_gpu_lock_and_idle()
        if not gpu["ok"]:
            raise SystemExit(f"[blocker] GPU precheck failed: {gpu}")

    dest_base = dest_dir.parent
    _append_ledger(dest_base, arm, "start", f"run_id={run_id} work={work_dir}")
    work_dir.mkdir(parents=True, exist_ok=False)
    (work_dir / "ros_home").mkdir(exist_ok=True)
    (work_dir / "ros_log").mkdir(exist_ok=True)

    _write_json(work_dir / "r3_manifest.json", build_r3_manifest(arm, run_id))
    commands = build_commands(arm, work_dir, run_id, max_gaussians=max_gaussians)
    _write_json(work_dir / "commands.json", commands)

    port = _alloc_free_port()
    uri = f"http://127.0.0.1:{port}"
    base_env = dict(os.environ)
    ros_py = "/opt/ros/noetic/lib/python3/dist-packages"
    pp = base_env.get("PYTHONPATH", "")
    pp_parts = [str(ROOT), ros_py] + ([pp] if pp else [])
    base_env.update({
        "ROS_HOSTNAME": "127.0.0.1",
        "ROS_IP": "127.0.0.1",
        "ROS_MASTER_URI": uri,
        "ROS_HOME": str(work_dir / "ros_home"),
        "ROS_LOG_DIR": str(work_dir / "ros_log"),
        "PYTHONUNBUFFERED": "1",
        "PYTHONPATH": ":".join(pp_parts),
    })
    train_env = dict(base_env)
    train_env.update(commands["env_overrides"])

    logs = {k: (work_dir / f"{k}.log").open("w", encoding="utf-8") for k in ("roscore", "publisher", "train")}
    procs: Dict[str, Optional[subprocess.Popen]] = {"roscore": None, "publisher": None, "train": None}
    result: Dict[str, Any] = {
        "schema": "stage2-m3dgr-run-v1",
        "arm": arm,
        "run_id": run_id,
        "port": port,
        "started_utc": _now_utc(),
    }
    t0 = time.monotonic()
    try:
        procs["roscore"] = subprocess.Popen(
            ["roscore", "-p", str(port)],
            env=base_env,
            stdout=logs["roscore"],
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        _wait_roscore(uri, timeout_sec=20.0)
        rc_param = subprocess.run(
            ["rosparam", "set", "/use_sim_time", "false"],
            env=base_env,
            capture_output=True,
            text=True,
        )
        if rc_param.returncode != 0:
            raise RuntimeError(f"rosparam set /use_sim_time false failed: {rc_param.stderr}")

        procs["publisher"] = subprocess.Popen(
            commands["publisher"],
            env=base_env,
            cwd=str(ROOT),
            stdout=logs["publisher"],
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        _wait_file(work_dir / "release_plan.json", procs["publisher"], timeout_sec=120.0)
        procs["train"] = subprocess.Popen(
            commands["train"],
            env=train_env,
            cwd=str(ROOT),
            stdout=logs["train"],
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        deadline = time.monotonic() + WALL_DEADLINE_SEC
        while procs["train"].poll() is None:
            if time.monotonic() > deadline:
                result["wall_timeout"] = True
                procs["train"].send_signal(signal.SIGINT)
                break
            time.sleep(0.5)
        result["train_rc"] = int(procs["train"].wait(timeout=30))
        pub_deadline = time.monotonic() + 15.0
        while procs["publisher"].poll() is None and time.monotonic() < pub_deadline:
            time.sleep(0.25)
        _terminate_proc(procs["publisher"], signal.SIGINT, 15.0)
        result["publisher_rc"] = int(procs["publisher"].returncode if procs["publisher"].returncode is not None else -1)
    except BaseException as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        _terminate_proc(procs["train"], signal.SIGINT, 10.0)
        _terminate_proc(procs["publisher"], signal.SIGINT, 10.0)
        _terminate_proc(procs["roscore"], signal.SIGTERM, 10.0)
        for fh in logs.values():
            fh.flush()
            fh.close()
        result["wall_sec"] = round(time.monotonic() - t0, 3)
        result["finished_utc"] = _now_utc()
        result["status"] = "ok" if result.get("train_rc") == 0 and "error" not in result else "failed"
        _write_json(work_dir / "run_result.json", result)

        dest_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(work_dir, dest_dir)
        shutil.rmtree(work_dir, ignore_errors=True)
        _append_ledger(
            dest_base,
            arm,
            "finished",
            f"status={result['status']} train_rc={result.get('train_rc')} pub_rc={result.get('publisher_rc')} wall={result['wall_sec']}s dest={dest_dir}",
        )

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "ok" else 1


def _prewarm_and_exec_train_slam(slam_args: List[str]) -> int:
    """Warm CUDA context + simple_knn inside the capped process before ROS subscribe.

    Prevents first-in-process CUDA context load (~3-4 s under 100 W / 1455 MHz lock)
    from pushing frame-0 recv_age_sec past train_slam.py's 4.0 s preflight ceiling.
    Resets peak memory stats immediately so telemetry peaks reflect train_slam.py only.
    """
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
    sys.argv = [str(TRAIN_SCRIPT), *slam_args]
    runpy.run_path(str(TRAIN_SCRIPT), run_name="__main__")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "--_exec-train-slam":
        return _prewarm_and_exec_train_slam(raw_argv[1:])

    ap = argparse.ArgumentParser(description="STAGE2-M3DGR single-arm live-ROS runner")
    ap.add_argument("--arm", required=True, choices=sorted(ARM_SPECS))
    ap.add_argument("--run-id", default="")
    ap.add_argument("--max-gaussians", type=int, default=None)
    ap.add_argument("--work-dir", default="")
    ap.add_argument("--dest-dir", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-gpu-check", action="store_true")
    args = ap.parse_args(argv)

    run_id = args.run_id or f"stage2_m3dgr_{args.arm}"
    work_dir = Path(args.work_dir).resolve() if args.work_dir else (DEFAULT_SHM_BASE / args.arm)
    dest_dir = Path(args.dest_dir).resolve() if args.dest_dir else (DEFAULT_DEST_BASE / args.arm)

    if args.dry_run:
        chk = preflight_inputs(args.arm, args.max_gaussians, dry_run=True)
        r3 = build_r3_manifest(args.arm, run_id)
        cmds = build_commands(args.arm, work_dir, run_id, max_gaussians=args.max_gaussians)
        out_dir = dest_dir if args.dest_dir else work_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        _write_json(out_dir / "r3_manifest.json", r3)
        _write_json(out_dir / "commands.json", cmds)
        payload = {
            "schema": "stage2-m3dgr-dry-run-v1",
            "ok": chk["ok"],
            "arm": args.arm,
            "run_id": run_id,
            "preflight": chk,
            "no_ros_no_gpu": True,
            "generated_utc": _now_utc(),
        }
        _write_json(out_dir / "dry_run.json", payload)
        print(json.dumps({"ok": chk["ok"], "arm": args.arm, "problems": chk["problems"], "out_dir": str(out_dir)}))
        return 0 if chk["ok"] else 1

    return run_live(
        args.arm,
        run_id,
        work_dir,
        dest_dir,
        max_gaussians=args.max_gaussians,
        skip_gpu_check=args.skip_gpu_check,
    )


if __name__ == "__main__":
    raise SystemExit(main())
