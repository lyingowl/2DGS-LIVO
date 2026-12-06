#!/usr/bin/env python3
"""Serial 3-seed paired runner for SEED-OXF-R1 (Oxford Spires keble_04, 360 s @ 1.0x)."""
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
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.backend_zero_r1.run_backend_zero_r1 import PidGpuMonitor  # noqa: E402
from scripts.seed_oxf_r1.build_seed_oxf_workcopy import (  # noqa: E402
    assemble_seed_oxf_workcopy,
    verify_workcopy_seed_patch,
)
from scripts.slam_pose_r1.run_slam_pose_r1 import (  # noqa: E402
    FIX_BASE_FLAGS,
    OX_CALIB,
    OX_CAND_DIR,
    OX_GUARD,
    OX_OFFICIAL_128,
    OX_R4_GATE_DIR,
    OX_REPLAY,
    OX_SPLIT,
    OX_WATCHDOG,
)
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import (  # noqa: E402
    TRAIN_ACCEPT_MIN_INTERVAL_SEC,
    TRAIN_PYTHON,
    _alloc_free_port,
    _terminate_proc,
    _wait_roscore,
)

DEST = ROOT / "output/graduation/seed_oxf_r1"
WORK = Path("/dev/shm/seed_oxf_r1")
VRAM_MIB = 6144
MIN_FREE_VRAM_MIB = 5200.0
ARM_SCHEDULE: Tuple[Tuple[str, int], ...] = (("b0", 1), ("bdg", 1), ("b0", 2), ("bdg", 2), ("b0", 3), ("bdg", 3))


def arm_name(kind: str, seed: int) -> str:
    return f"oxf_{kind}_s{seed}"


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _mode_flags(kind: str, work_dir: Path, max_gaussians: Optional[int]) -> List[str]:
    flags = [*FIX_BASE_FLAGS, "--pose_refine_mode", "off"]
    if kind == "b0":
        flags.extend([
            "--sched_b2_mode", "off", "--history_replay_enabled",
            "--history_replay_probability", "0.3", "--history_replay_capacity", "32",
            "--sched_b2_snapshot_every", "1",
        ])
    elif kind == "bdg":
        flags.extend([
            "--sched_b2_mode", "three_tier", "--sched_b2_use_is_weights", "--sched_b2_u_floor", "6",
            "--sched_b2_p_replay_base", "0.35", "--sched_b2_anchor_slots", "24",
            "--history_replay_capacity", "32", "--sched_b2_snapshot_every", "1",
            "--cred_d2_mode", "fast_dis", "--cred_d2_odom_desawtooth", "--cred_d2_loss_weight",
            "--cred_d2_soft_floor", "0.25", "--cred_d2_feed_sched_b", "--cred_d2_raw_cadence",
            "--cred_d2_log_csv", str(work_dir / "cred_d2_log.csv"),
            "--dens_g2_mode", "full", "--dens_g2_credibility_source", "module_d",
            "--dens_g2_e_tol_m", "0.035", "--dens_g2_r_max_m", "0.50", "--dens_g2_split_grad_ratio", "0.5",
            "--dens_g2_tau_static_densify", "0.55", "--dens_g2_quarantine_hits", "2",
        ])
        if max_gaussians is not None and int(max_gaussians) > 0:
            flags.extend(["--dens_g2_max_gaussians", str(int(max_gaussians))])
    else:
        raise ValueError(f"Unknown kind: {kind}")
    return flags


def build_arm_commands(
    kind: str, seed: int, work_dir: Path, run_id: str, max_gaussians: Optional[int] = None,
) -> Dict[str, Any]:
    py_train = TRAIN_PYTHON if os.path.isfile(TRAIN_PYTHON) else sys.executable
    gov, wc = work_dir / "governance", work_dir / "workcopy"
    mode_flags = _mode_flags(kind, work_dir, max_gaussians)
    env_overrides = {
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
    }
    train_args = [
        "-s", str(ROOT), "-m", str(work_dir / "model"),
        "--calib_yaml", str(OX_CALIB), "--pose_chain", "imu_fastlivo",
        "--causal_replay_dir", str(OX_REPLAY), "--causal_ready_path", str(gov / "ready_runtime.json"),
        "--oxford_split_manifest", str(OX_SPLIT), "--oxf_gate_source_continuity", "--white_background",
        "--seed", str(int(seed)), "--window_size", "32", "--opacity_reset_value", "0.1",
        "--test_iterations", "999999999",
        "--frame_lifecycle_csv", "--frame_lifecycle_run_id", run_id,
        "--frame_identity_probe_path", str(work_dir / "frame_identity_probe.jsonl"),
        "--frame_identity_probe_run_id", run_id, "--eval_skip_lpips",
        "--train_accept_min_interval_sec", TRAIN_ACCEPT_MIN_INTERVAL_SEC,
        "--provider_new_frame_priority_n", "1", "--aux_depth_unknown_policy", "skip",
        "--lockfree_dedup", "--b8_unlock_lockfree_r4", "--b8_light_r4_audit",
        "--history_replay_log", str(work_dir / "history_replay_log.csv"),
        "--tmr_release_plan", str(gov / "release_plan.json"), "--tmr_r3_manifest", str(gov / "r3_manifest.json"),
        "--tmr_stop_gate", "--tmr_stop_margin_sec", "0.5",
        "--tmr_r4_dir", str(work_dir / "r4"), "--tmr_submit_ledger",
        "--tmr_terminal_checkpoint_dir", str(work_dir / "terminal_checkpoint"),
        *mode_flags,
    ]
    emu_train = [
        py_train, str(OX_GUARD),
        "--ready-path", str(gov / "ready_runtime.json"),
        "--hard-sec", "480", "--work-sec", "419", "--startup-sec", "0", "--grace-sec", "5",
        "--status-path", str(gov / "guard_status.json"),
        "--watermark-path", str(work_dir / "model/tmr_r3/terminal/manifest.json"),
        "--log", str(work_dir / "train_console.log"), "--echo", "--",
        py_train, str(OX_WATCHDOG), "--run-dir", str(work_dir), "--split-manifest", str(OX_SPLIT),
        "--poll-sec", "0.10", "--status-path", str(gov / "leak_watchdog_status.json"), "--",
        py_train, "-m", "utils.gpu_laptop_emu", "--device", "0", "--vram-limit-mib", str(VRAM_MIB),
        "--telemetry-jsonl", str(work_dir / "gpu_telemetry.jsonl"),
        "--summary-json", str(work_dir / "gpu_telemetry_summary.json"), "--no-hw-lock",
        "--run-script", str(wc / "train_slam.py"), "--", *train_args,
    ]
    return {
        "schema": "seed-oxf-r1-commands-v1", "arm": arm_name(kind, seed),
        "kind": kind, "seed": int(seed), "run_id": run_id,
        "env_overrides": env_overrides, "train": emu_train, "train_slam_args": train_args,
    }


def _check_gpu_headroom() -> Dict[str, Any]:
    out = subprocess.check_output(
        ["nvidia-smi", "-i", "0", "--query-gpu=memory.free,power.limit,clocks.max.graphics",
         "--format=csv,noheader,nounits"], text=True, timeout=5.0,
    ).strip().splitlines()[0]
    free_mib, pwr_w, max_clk = [float(x.strip()) for x in out.split(",")]
    procs = subprocess.run(["pgrep", "-f", r"train_slam\.py|roscore|rosmaster|oxford_guard"],
                           capture_output=True, text=True)
    if procs.returncode == 0 and procs.stdout.strip():
        raise RuntimeError(f"residual processes running: {procs.stdout.strip()}")
    if free_mib < MIN_FREE_VRAM_MIB:
        raise RuntimeError(f"insufficient GPU 0 free VRAM: {free_mib:.1f} MiB < {MIN_FREE_VRAM_MIB:.1f} MiB")
    return {"free_mib": free_mib, "power_limit_w": pwr_w, "max_graphics_clock_mhz": max_clk}


def _prepare_governance(work_dir: Path, run_id: str) -> Dict[str, Any]:
    if str(OX_R4_GATE_DIR) not in sys.path:
        sys.path.insert(0, str(OX_R4_GATE_DIR))
    import r4_entry_gate

    rp_cand = json.loads((OX_CAND_DIR / "release_plan_candidate.json").read_text(encoding="utf-8"))
    r3_cand = json.loads((OX_CAND_DIR / "r3_manifest_candidate.json").read_text(encoding="utf-8"))
    rp, r3, actual_replay = r4_entry_gate.build_and_validate_r4_configs(
        rp_cand, r3_cand, run_id=run_id, source_bag_run_id=r4_entry_gate.DEFAULT_SOURCE_BAG_RUN_ID,
        replay_dir=OX_REPLAY, split_path=OX_SPLIT, hard_limit_sec=r4_entry_gate.DEFAULT_HARD_LIMIT_SEC,
    )
    if Path(str(rp.get("replay_dir", ""))).resolve() != OX_REPLAY.resolve():
        raise RuntimeError(f"resolved replay mismatch: {rp.get('replay_dir')} != {OX_REPLAY}")
    gov = work_dir / "governance"
    _write_json(gov / "release_plan.json", rp)
    _write_json(gov / "r3_manifest.json", r3)
    wc_info = assemble_seed_oxf_workcopy(work_dir / "workcopy")
    verify_workcopy_seed_patch(work_dir / "workcopy")
    return {"actual_replay": actual_replay, "workcopy": wc_info}


def _archive_failure(arm: str, work_dir: Path, reason: str) -> None:
    fail_dir = DEST / "attempts_failed" / f"{arm}_{int(time.time())}"
    fail_dir.parent.mkdir(parents=True, exist_ok=True)
    if work_dir.exists():
        shutil.copytree(work_dir, fail_dir, ignore_dangling_symlinks=True)
        shutil.rmtree(work_dir, ignore_errors=True)
    _write_json(fail_dir / "failure_reason.json", {"arm": arm, "reason": reason, "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})


def _prewarm_replay_page_cache(replay_dir: Path) -> Dict[str, Any]:
    """Read-only sequential page-cache warm-up for manifest.jsonl and referenced NPZs."""
    t0 = time.monotonic()
    mf = replay_dir / "manifest.jsonl"
    raw_lines = mf.read_text(encoding="utf-8").splitlines()
    n_files, total_bytes = 1, mf.stat().st_size
    for ln in raw_lines:
        if not ln.strip():
            continue
        rel = json.loads(ln).get("path")
        if not rel:
            continue
        p = replay_dir / str(rel)
        if not p.is_file():
            continue
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1048576), b""):
                total_bytes += len(chunk)
        n_files += 1
    return {"files": n_files, "bytes": total_bytes, "wall_sec": round(time.monotonic() - t0, 3)}


def _run_train_arm(kind: str, seed: int, pair_binding: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    arm = arm_name(kind, seed)
    work_dir, dest_dir = WORK / arm, DEST / arm
    if dest_dir.exists():
        raise RuntimeError(f"refusing to overwrite existing destination: {dest_dir}")
    if work_dir.exists():
        shutil.rmtree(work_dir)
    max_g = int(pair_binding["terminal_N"]) if pair_binding else None
    if kind == "bdg" and (not max_g or max_g <= 0):
        raise RuntimeError(f"{arm} requires positive paired terminal_N")
    gpu_pre = _check_gpu_headroom()
    work_dir.mkdir(parents=True, exist_ok=False)
    (work_dir / "ros_home").mkdir(exist_ok=True)
    (work_dir / "ros_log").mkdir(exist_ok=True)
    run_id = f"seed_oxf_r1_{arm}_{int(time.time())}"
    gov_info = _prepare_governance(work_dir, run_id)
    if pair_binding:
        _write_json(work_dir / "pair_binding.json", pair_binding)
    cmds = build_arm_commands(kind, seed, work_dir, run_id, max_g)
    _write_json(work_dir / "commands.json", cmds)

    port = _alloc_free_port()
    uri = f"http://127.0.0.1:{port}"
    ros_py = "/opt/ros/noetic/lib/python3/dist-packages"
    wc = work_dir / "workcopy"
    base_env = dict(os.environ)
    base_env.update({
        "ROS_HOSTNAME": "127.0.0.1", "ROS_IP": "127.0.0.1", "ROS_MASTER_URI": uri,
        "ROS_HOME": str(work_dir / "ros_home"), "ROS_LOG_DIR": str(work_dir / "ros_log"),
        "PYTHONUNBUFFERED": "1",
        "PYTHONPATH": f"{wc}:{ROOT}:{ros_py}" + (f":{base_env['PYTHONPATH']}" if base_env.get("PYTHONPATH") else ""),
    })
    env = dict(base_env, **cmds["env_overrides"])
    t0 = time.time()
    roscore_proc, proc, rc = None, None, -1
    prewarm_info: Dict[str, Any] = {}
    try:
        with (work_dir / "roscore.log").open("w", encoding="utf-8") as rlog:
            roscore_proc = subprocess.Popen(
                ["roscore", "-p", str(port)], env=base_env, stdout=rlog, stderr=subprocess.STDOUT, start_new_session=True,
            )
            _wait_roscore(uri, timeout_sec=20.0)
            subprocess.run(["rosparam", "set", "/use_sim_time", "false"], env=base_env, check=True)
            prewarm_info = _prewarm_replay_page_cache(OX_REPLAY)
            with PidGpuMonitor(work_dir / "pid_gpu_telemetry.json", lambda: proc):
                with (work_dir / "train_wrapper.log").open("w", encoding="utf-8") as logf:
                    proc = subprocess.Popen(
                        cmds["train"], env=env, cwd=str(wc), stdout=logf, stderr=subprocess.STDOUT, start_new_session=True,
                    )
                    rc = int(proc.wait(timeout=510))
    except Exception as exc:
        _terminate_proc(proc, signal.SIGKILL, 5.0)
        _terminate_proc(roscore_proc, signal.SIGTERM, 10.0)
        _archive_failure(arm, work_dir, f"train_exception:{exc}")
        raise
    finally:
        _terminate_proc(proc, signal.SIGINT, 10.0)
        _terminate_proc(roscore_proc, signal.SIGTERM, 10.0)

    wall = round(time.time() - t0, 3)
    res = {"arm": arm, "kind": kind, "seed": seed, "port": port, "train_rc": rc, "wall_sec": wall,
           "prewarm": prewarm_info, "gpu_precheck": gpu_pre, "governance": gov_info}
    _write_json(work_dir / "run_result.json", res)
    if rc != 0:
        _archive_failure(arm, work_dir, f"train_rc={rc}")
        raise RuntimeError(f"{arm} training failed rc={rc}")
    DEST.mkdir(parents=True, exist_ok=True)
    shutil.copytree(work_dir, dest_dir)
    shutil.rmtree(work_dir, ignore_errors=True)
    return res


def _run_eval_arm(kind: str, seed: int, pair_binding: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    arm = arm_name(kind, seed)
    folder = DEST / arm
    env = dict(os.environ)
    ros_py = "/opt/ros/noetic/lib/python3/dist-packages"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
    env["PYTHONPATH"] = f"{ROOT}:{ros_py}" + (f":{env['PYTHONPATH']}" if env.get("PYTHONPATH") else "")
    max_g = int(pair_binding["terminal_N"]) if pair_binding else 0
    base_fps = float(pair_binding["median_iter_s"]) if pair_binding else 0.0
    cmd = [
        TRAIN_PYTHON, "-m", "utils.gpu_laptop_emu", "--device", "0", "--vram-limit-mib", str(VRAM_MIB),
        "--telemetry-jsonl", str(folder / "eval_gpu_telemetry.jsonl"),
        "--summary-json", str(folder / "eval_gpu_telemetry_summary.json"), "--no-hw-lock",
        "--run-script", str(ROOT / "scripts/seed_oxf_r1/eval_seed_oxf_r1.py"), "--",
        "--run-dir", str(folder), "--kind", kind, "--seed", str(seed),
        "--workcopy", str(folder / "workcopy"), "--max-gaussians", str(max_g),
        "--baseline-iter-s", f"{base_fps:.6f}", "--allow-live-eval-vram-defer",
    ]
    proc = None
    with PidGpuMonitor(folder / "eval_pid_gpu_telemetry.json", lambda: proc):
        with (folder / "eval.log").open("w", encoding="utf-8") as logf:
            proc = subprocess.Popen(cmd, env=env, cwd=str(ROOT), stdout=logf, stderr=subprocess.STDOUT)
            try:
                rc = int(proc.wait(timeout=600))
            finally:
                if proc.poll() is None:
                    _terminate_proc(proc, signal.SIGINT, 10.0)
    if rc != 0:
        raise RuntimeError(f"{arm} eval failed rc={rc}; see {folder / 'eval.log'}")
    subprocess.run(
        [TRAIN_PYTHON, str(ROOT / "scripts/seed_oxf_r1/eval_seed_oxf_r1.py"), "--finalize-eval-vram",
         "--run-dir", str(folder), "--kind", kind, "--seed", str(seed), "--workcopy", str(folder / "workcopy")],
        cwd=str(ROOT), env=env, check=True,
    )
    ep = json.loads((folder / "eval_pid_gpu_telemetry.json").read_text(encoding="utf-8"))
    et = json.loads((folder / "eval_gpu_telemetry_summary.json").read_text(encoding="utf-8"))
    eval_res = (et.get("torch_cuda_peaks_mib") or {}).get("max_reserved_mib")
    if ep.get("sample_count", 0) <= 0 or (ep.get("per_pid_peak_vram_mib") or 99999) > VRAM_MIB:
        raise RuntimeError(f"{arm} eval PID GPU gate failed: {ep}")
    if eval_res is None or float(eval_res) > VRAM_MIB:
        raise RuntimeError(f"{arm} eval torch_reserved gate failed: {eval_res}")
    return json.loads((folder / "eval_seed_oxf_r1/seed_oxf_r1_arm_summary.json").read_text(encoding="utf-8"))


def _resolve_b0_pair(seed: int) -> Dict[str, Any]:
    p = DEST / arm_name("b0", seed) / "eval_seed_oxf_r1/seed_oxf_r1_arm_summary.json"
    if not p.is_file():
        raise RuntimeError(f"paired B0 summary missing before BDG: {p}")
    s = json.loads(p.read_text(encoding="utf-8"))
    if int(s.get("seed") or 0) != int(seed) or s.get("hard_stops"):
        raise RuntimeError(f"paired B0 invalid for seed={seed}: stops={s.get('hard_stops')}")
    return {
        "schema": "seed-oxf-r1-pair-binding-v1", "seed": int(seed), "baseline_arm": arm_name("b0", seed),
        "terminal_N": int(s["terminal_N"]), "ckpt_sha256": str(s["ckpt_sha256"]),
        "median_iter_s": float((s.get("throughput") or {}).get("median_iter_s") or 0.0),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only-arms", default="", help="Comma-separated arms to execute serially")
    args = ap.parse_args()
    wanted = {x.strip() for x in args.only_arms.split(",") if x.strip()} if args.only_arms else {arm_name(*t) for t in ARM_SCHEDULE}
    if args.dry_run:
        plan = {arm_name(kd, sd): build_arm_commands(kd, sd, WORK / arm_name(kd, sd), f"dry_{arm_name(kd, sd)}", 550000 if kd == "bdg" else None)
                for kd, sd in ARM_SCHEDULE if arm_name(kd, sd) in wanted}
        print(json.dumps({"ok": True, "arms": list(plan.keys()), "commands": plan}, indent=2, sort_keys=True))
        return 0
    round_t0 = time.monotonic()
    for kd, sd in ARM_SCHEDULE:
        arm = arm_name(kd, sd)
        if arm not in wanted:
            continue
        if (time.monotonic() - round_t0) > 4500.0:
            raise RuntimeError(f"round wall budget exceeded 4500s before {arm}")
        binding = _resolve_b0_pair(sd) if kd == "bdg" else None
        print(f"=== START {arm} (cap={binding['terminal_N'] if binding else 'uncapped'}) ===", flush=True)
        _run_train_arm(kd, sd, binding)
        s = _run_eval_arm(kd, sd, binding)
        nvs = (s.get("official_nvs_128") or {}).get("all") or {}
        tls = (s.get("tls_360s") or {}).get("metrics") or {}
        print(f"=== DONE {arm}: all128={nvs.get('psnr_db_mean'):.4f} df={s['forgetting']['delta_forget_db']['mean']:.4f} chamfer={tls.get('chamfer_mean_m'):.4f} N={s['terminal_N']} ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
