#!/usr/bin/env python3
"""Self-contained counterbalanced 2x2x3 runner for BACKEND-ZERO-R1."""
from __future__ import annotations

import argparse
import json
import os
import runpy
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.backend_zero_r1.eval_backend_zero_r1 import FZERO_ROOT, frontend_inputs  # noqa: E402
from scripts.slam_pose_r1.run_slam_pose_r1 import FIX_BASE_FLAGS  # noqa: E402
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import (  # noqa: E402
    PF1_SCRIPT, PUBLISHER_PYTHON, TRAIN_ACCEPT_MIN_INTERVAL_SEC, TRAIN_PYTHON,
    TRAIN_SCRIPT, _alloc_free_port, _terminate_proc, _wait_file, _wait_roscore, build_r3_manifest,
)

DEST = FZERO_ROOT
WORK = Path("/dev/shm/backend_zero_r1")
VRAM_MIB = 6144
ARM_SCHEDULE: Tuple[Tuple[str, str, int], ...] = (
    ("f0", "b0", 1), ("f0", "bdg", 1), ("fzero", "b0", 1), ("fzero", "bdg", 1),
    ("fzero", "b0", 2), ("fzero", "bdg", 2), ("f0", "b0", 2), ("f0", "bdg", 2),
    ("f0", "b0", 3), ("f0", "bdg", 3), ("fzero", "b0", 3), ("fzero", "bdg", 3),
)


def arm_name(frontend: str, kind: str, seed: int) -> str:
    return f"{frontend}_{kind}_s{seed}"


def _tree_pids(root_pid: Optional[int]) -> set[int]:
    if not root_pid:
        return set()
    seen = {root_pid}
    frontier = [root_pid]
    while frontier:
        cur = frontier.pop()
        try:
            out = subprocess.check_output(["pgrep", "-P", str(cur)], text=True, timeout=2.0)
            for ln in out.splitlines():
                if ln.strip().isdigit():
                    c = int(ln.strip())
                    if c not in seen:
                        seen.add(c)
                        frontier.append(c)
        except Exception:
            pass
    return seen


class PidGpuMonitor:
    """1 Hz per-PID + card background GPU monitor under desktop unlocked host."""

    def __init__(self, out_path: Path, proc_getter) -> None:
        self.out_path = out_path
        self.proc_getter = proc_getter
        self._stop = threading.Event()
        self._samples: List[Dict[str, Any]] = []
        self._thr = threading.Thread(target=self._loop, daemon=True)

    def _poll_once(self) -> Optional[Dict[str, Any]]:
        p = self.proc_getter()
        pids = _tree_pids(p.pid if p is not None and p.poll() is None else None)
        app_out = subprocess.check_output(
            ["nvidia-smi", "-i", "0", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
            text=True, timeout=5.0,
        )
        pid_mem = 0.0
        for ln in app_out.splitlines():
            parts = [x.strip() for x in ln.split(",")]
            if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) in pids:
                pid_mem += float(parts[1])
        gpu_out = subprocess.check_output(
            ["nvidia-smi", "-i", "0", "--query-gpu=memory.used,memory.free,utilization.gpu,clocks.gr,power.draw",
             "--format=csv,noheader,nounits"], text=True, timeout=5.0,
        ).strip().splitlines()[0]
        g = [float(x.strip()) for x in gpu_out.split(",")]
        return {"ts": time.time(), "pid_vram_mib": pid_mem, "card_used_mib": g[0],
                "card_free_mib": g[1], "card_util_pct": g[2], "clock_mhz": g[3], "power_w": g[4]}

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._samples.append(self._poll_once())
            except Exception:
                pass
            self._stop.wait(0.5)

    def __enter__(self) -> "PidGpuMonitor":
        self._thr.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._stop.set()
        self._thr.join(timeout=3.0)
        pid_vals = [s["pid_vram_mib"] for s in self._samples if s["pid_vram_mib"] > 0]
        summary = {
            "sample_count": len(self._samples),
            "per_pid_peak_vram_mib": round(max(pid_vals), 2) if pid_vals else None,
            "card_max_used_mib": round(max(s["card_used_mib"] for s in self._samples), 2) if self._samples else None,
            "card_min_free_mib": round(min(s["card_free_mib"] for s in self._samples), 2) if self._samples else None,
            "card_util_median_pct": round(statistics.median(s["card_util_pct"] for s in self._samples), 2) if self._samples else None,
            "clock_max_mhz": round(max(s["clock_mhz"] for s in self._samples), 2) if self._samples else None,
            "power_median_w": round(statistics.median(s["power_w"] for s in self._samples), 2) if self._samples else None,
        }
        self.out_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")


def _mode_flags(kind: str, work_dir: Path, max_gaussians: Optional[int]) -> List[str]:
    flags = list(FIX_BASE_FLAGS)
    if kind == "b0":
        return flags + [
            "--sched_b2_mode", "off", "--history_replay_enabled", "--history_replay_probability", "0.3",
            "--history_replay_capacity", "32", "--sched_b2_snapshot_every", "1",
        ]
    flags.extend([
        "--sched_b2_mode", "three_tier", "--sched_b2_use_is_weights", "--sched_b2_u_floor", "6",
        "--sched_b2_p_replay_base", "0.35", "--sched_b2_anchor_slots", "24",
        "--history_replay_capacity", "32", "--sched_b2_snapshot_every", "1",
        "--cred_d2_mode", "fast_dis", "--cred_d2_odom_desawtooth", "--cred_d2_loss_weight",
        "--cred_d2_soft_floor", "0.25", "--cred_d2_feed_sched_b", "--cred_d2_raw_cadence",
        "--cred_d2_log_csv", str(work_dir / "cred_d2_log.csv"),
        "--dens_g2_mode", "full", "--dens_g2_credibility_source", "module_d",
        "--dens_g2_e_tol_m", "0.035", "--dens_g2_r_max_m", "0.50",
        "--dens_g2_split_grad_ratio", "0.5", "--dens_g2_tau_static_densify", "0.55",
        "--dens_g2_quarantine_hits", "2",
    ])
    if max_gaussians is not None and int(max_gaussians) > 0:
        flags.extend(["--dens_g2_max_gaussians", str(int(max_gaussians))])
    return flags


def build_arm_commands(
    frontend: str, kind: str, seed: int, work_dir: Path, run_id: str, max_gaussians: Optional[int] = None,
) -> Dict[str, Any]:
    inp = frontend_inputs(frontend)
    bag_manifest = json.loads(inp["bag_manifest"].read_text(encoding="utf-8"))
    bag_sha = str(bag_manifest.get("bag_sha256") or "") if frontend == "fzero" else ""
    publisher = [
        PUBLISHER_PYTHON, str(PF1_SCRIPT),
        "--bag", str(inp["bag"]), "--manifest", str(inp["bag_manifest"]),
        "--bag-sha256", bag_sha, "--run-id", run_id, "--out-dir", str(work_dir),
        "--ready-dir", str(work_dir / "ready"), "--provenance-file", str(work_dir / "bag_provenance.jsonl"),
        "--rate", "1.0", "--target-progress", "140.000000", "--hard-limit", "170.000000",
        "--deadline-offset-sec", "160.000000", "--ready-timeout", "120.0", "--subscriber-timeout", "60.0",
    ]
    train_args = [
        "-s", str(ROOT), "-m", str(work_dir / "model"),
        "--calib_yaml", str(inp["calib_yaml"]),
        "--pose_chain", "imu_fastlivo", "--pose_chain_fastlivo_config", str(inp["fastlivo_config"]),
        "--seed", str(seed), "--window_size", "32", "--opacity_reset_value", "0.1",
        "--test_iterations", "999999999", "--frame_lifecycle_csv", "--frame_lifecycle_run_id", run_id,
        "--frame_identity_probe_path", str(work_dir / "frame_identity_probe.jsonl"),
        "--frame_identity_probe_run_id", run_id, "--eval_skip_lpips",
        "--train_accept_min_interval_sec", TRAIN_ACCEPT_MIN_INTERVAL_SEC,
        "--provider_new_frame_priority_n", "1", "--aux_depth_unknown_policy", "skip",
        "--lockfree_dedup", "--b8_unlock_lockfree_r4", "--b8_light_r4_audit",
        "--tmr_handshake_run_id", run_id, "--tmr_time_alignment_mode", "recv",
        "--tmr_identity_split", str(inp["identity_split"]),
        "--tmr_stop_gate", "--tmr_stop_margin_sec", "0.5", "--tmr_submit_ledger",
        "--tmr_r4_dir", str(work_dir / "r4"), "--tmr_handshake_dir", str(work_dir / "ready"),
        "--bag_provenance_file", str(work_dir / "bag_provenance.jsonl"),
        "--tmr_release_plan", str(work_dir / "release_plan.json"),
        "--tmr_r3_manifest", str(work_dir / "r3_manifest.json"),
        "--tmr_terminal_eval_dir", str(work_dir / "terminal_fixed40"),
        "--tmr_terminal_checkpoint_dir", str(work_dir / "terminal_checkpoint"),
        "--history_replay_log", str(work_dir / "history_replay_log.csv"),
        *_mode_flags(kind, work_dir, max_gaussians),
    ]
    emu_train = [
        TRAIN_PYTHON, "-m", "utils.gpu_laptop_emu", "--device", "0", "--vram-limit-mib", str(VRAM_MIB),
        "--telemetry-jsonl", str(work_dir / "gpu_telemetry.jsonl"),
        "--summary-json", str(work_dir / "gpu_telemetry_summary.json"), "--no-hw-lock",
        "--run-script", str(Path(__file__).resolve()), "--", "--_exec-script", str(TRAIN_SCRIPT), *train_args,
    ]
    return {
        "schema": "backend-zero-r1-commands-v1", "arm": arm_name(frontend, kind, seed),
        "frontend": frontend, "kind": kind, "seed": seed, "run_id": run_id,
        "max_gaussians": (int(max_gaussians) if kind == "bdg" and max_gaussians else None),
        "env_overrides": ({"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"} if kind == "bdg" else {}),
        "publisher": publisher, "train": emu_train, "train_slam_args": train_args,
    }


def _build_r3_manifest(frontend: str, run_id: str) -> Dict[str, Any]:
    inp = frontend_inputs(frontend)
    bm = json.loads(inp["bag_manifest"].read_text(encoding="utf-8"))
    manifest = build_r3_manifest("d02_b0", run_id)
    manifest["identity_split_manifest"] = str(inp["identity_split"])
    manifest["fixed40_manifest"] = str(inp["fixed40_manifest"])
    manifest["mapping"]["bag_sha256"] = str(bm.get("bag_sha256") or "") if frontend == "fzero" else ""
    manifest["mapping"]["publication_origin_sec"] = bm["publication_origin_sec"]
    return manifest


def _run_train_arm(frontend: str, kind: str, seed: int, max_gaussians: Optional[int]) -> Dict[str, Any]:
    arm = arm_name(frontend, kind, seed)
    work_dir, dest_dir = WORK / arm, DEST / arm
    if dest_dir.exists() or work_dir.exists():
        raise SystemExit(f"refusing to overwrite existing {dest_dir} or {work_dir}")
    work_dir.mkdir(parents=True, exist_ok=False)
    (work_dir / "ros_home").mkdir(exist_ok=True)
    (work_dir / "ros_log").mkdir(exist_ok=True)
    run_id = f"bzr1_{arm}"
    (work_dir / "r3_manifest.json").write_text(json.dumps(_build_r3_manifest(frontend, run_id), indent=2, sort_keys=True) + "\n")
    cmds = build_arm_commands(frontend, kind, seed, work_dir, run_id, max_gaussians)
    (work_dir / "commands.json").write_text(json.dumps(cmds, indent=2, sort_keys=True) + "\n")

    port = _alloc_free_port()
    uri = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    ros_py = "/opt/ros/noetic/lib/python3/dist-packages"
    pp = [str(ROOT), ros_py] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    env.update({
        "ROS_HOSTNAME": "127.0.0.1", "ROS_IP": "127.0.0.1", "ROS_MASTER_URI": uri,
        "ROS_HOME": str(work_dir / "ros_home"), "ROS_LOG_DIR": str(work_dir / "ros_log"),
        "PYTHONUNBUFFERED": "1", "PYTHONPATH": ":".join(pp),
    })
    train_env = dict(env, **cmds["env_overrides"])
    logs = {k: (work_dir / f"{k}.log").open("w", encoding="utf-8") for k in ("roscore", "publisher", "train")}
    procs: Dict[str, Optional[subprocess.Popen]] = {"roscore": None, "publisher": None, "train": None}
    result: Dict[str, Any] = {"arm": arm, "frontend": frontend, "kind": kind, "seed": seed, "port": port}
    t0 = time.monotonic()
    with PidGpuMonitor(work_dir / "pid_gpu_telemetry.json", lambda: procs["train"]):
        try:
            procs["roscore"] = subprocess.Popen(["roscore", "-p", str(port)], env=env, stdout=logs["roscore"], stderr=subprocess.STDOUT, start_new_session=True)
            _wait_roscore(uri, 20.0)
            subprocess.run(["rosparam", "set", "/use_sim_time", "false"], env=env, check=True)
            procs["publisher"] = subprocess.Popen(cmds["publisher"], env=env, cwd=str(ROOT), stdout=logs["publisher"], stderr=subprocess.STDOUT, start_new_session=True)
            _wait_file(work_dir / "release_plan.json", procs["publisher"], timeout_sec=120.0)
            procs["train"] = subprocess.Popen(cmds["train"], env=train_env, cwd=str(ROOT), stdout=logs["train"], stderr=subprocess.STDOUT, start_new_session=True)
            deadline = time.monotonic() + 280.0
            while procs["train"].poll() is None:
                if time.monotonic() > deadline:
                    result["wall_timeout"] = True
                    procs["train"].send_signal(signal.SIGINT)
                    break
                time.sleep(0.5)
            result["train_rc"] = int(procs["train"].wait(timeout=30))
            _terminate_proc(procs["publisher"], signal.SIGINT, 15.0)
            result["publisher_rc"] = int(procs["publisher"].returncode if procs["publisher"].returncode is not None else -1)
        finally:
            for name, sig in (("train", signal.SIGINT), ("publisher", signal.SIGINT), ("roscore", signal.SIGTERM)):
                _terminate_proc(procs[name], sig, 10.0)
            for fh in logs.values():
                fh.flush()
                fh.close()
    result["wall_sec"] = round(time.monotonic() - t0, 3)
    result["status"] = "ok" if result.get("train_rc") == 0 and result.get("publisher_rc") == 0 else "failed"
    (work_dir / "run_result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(work_dir, dest_dir)
    shutil.rmtree(work_dir, ignore_errors=True)
    if result["status"] != "ok":
        raise RuntimeError(f"{arm} training failed: {result}")
    return result


def _run_eval_arm(frontend: str, kind: str, seed: int, max_gaussians: int, base_iter_s: float) -> Dict[str, Any]:
    arm = arm_name(frontend, kind, seed)
    folder = DEST / arm
    env = dict(os.environ)
    ros_py = "/opt/ros/noetic/lib/python3/dist-packages"
    env["PYTHONPATH"] = f"{ROOT}:{ros_py}" + (f":{env['PYTHONPATH']}" if env.get("PYTHONPATH") else "")
    cmd = [
        TRAIN_PYTHON, "-m", "utils.gpu_laptop_emu", "--device", "0", "--vram-limit-mib", str(VRAM_MIB),
        "--telemetry-jsonl", str(folder / "eval_gpu_telemetry.jsonl"),
        "--summary-json", str(folder / "eval_gpu_telemetry_summary.json"), "--no-hw-lock",
        "--run-script", str(ROOT / "scripts/backend_zero_r1/eval_backend_zero_r1.py"), "--",
        "--run-dir", str(folder), "--frontend", frontend, "--kind", kind,
        "--max-gaussians", str(max_gaussians if kind == "bdg" else 0),
        "--baseline-iter-s", f"{base_iter_s:.6f}" if kind == "bdg" else "0.0",
    ]
    proc = None
    with PidGpuMonitor(folder / "eval_pid_gpu_telemetry.json", lambda: proc):
        with (folder / "eval.log").open("w", encoding="utf-8") as logf:
            proc = subprocess.Popen(cmd, env=env, cwd=str(ROOT), stdout=logf, stderr=subprocess.STDOUT)
            try:
                rc = int(proc.wait(timeout=300))
            finally:
                if proc.poll() is None:
                    _terminate_proc(proc, signal.SIGINT, 10.0)
    if rc != 0:
        raise RuntimeError(f"{arm} eval failed rc={rc}; see {folder / 'eval.log'}")
    ep = json.loads((folder / "eval_pid_gpu_telemetry.json").read_text(encoding="utf-8"))
    if ep.get("sample_count", 0) <= 0 or (ep.get("per_pid_peak_vram_mib") or 99999) > VRAM_MIB:
        raise RuntimeError(f"{arm} eval PID GPU gate failed: {ep}")
    return json.loads((folder / "eval_backend_zero_r1/backend_zero_r1_arm_summary.json").read_text(encoding="utf-8"))


def _prewarm_and_exec(script_path: str, slam_args: List[str]) -> int:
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


def _resolve_b0_pair(frontend: str, seed: int) -> Tuple[int, float]:
    b0_sum_p = DEST / arm_name(frontend, "b0", seed) / "eval_backend_zero_r1/backend_zero_r1_arm_summary.json"
    if not b0_sum_p.is_file():
        raise RuntimeError(f"paired B0 summary missing before BDG: {b0_sum_p}")
    s = json.loads(b0_sum_p.read_text(encoding="utf-8"))
    return int(s["terminal_N"]), float((s.get("throughput") or {}).get("median_iter_s") or 0.0)


def main() -> int:
    raw = sys.argv[1:]
    if len(raw) >= 2 and raw[0] == "--_exec-script":
        return _prewarm_and_exec(raw[1], raw[2:])
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only-arms", default="", help="Comma-separated arms to execute sequentially")
    args = ap.parse_args()

    wanted = {x.strip() for x in args.only_arms.split(",") if x.strip()} if args.only_arms else {arm_name(*t) for t in ARM_SCHEDULE}
    if args.dry_run:
        plan = {arm_name(fe, kd, sd): build_arm_commands(fe, kd, sd, WORK / arm_name(fe, kd, sd), f"bzr1_{arm_name(fe, kd, sd)}", 200000 if kd == "bdg" else None)
                for fe, kd, sd in ARM_SCHEDULE if arm_name(fe, kd, sd) in wanted}
        print(json.dumps({"ok": True, "arms": list(plan.keys()), "commands": plan}, indent=2, sort_keys=True))
        return 0

    for fe, kd, sd in ARM_SCHEDULE:
        arm = arm_name(fe, kd, sd)
        if arm not in wanted:
            continue
        cap, base_fps = _resolve_b0_pair(fe, sd) if kd == "bdg" else (0, 0.0)
        print(f"=== START {arm} (cap={cap}) ===", flush=True)
        _run_train_arm(fe, kd, sd, cap or None)
        summary = _run_eval_arm(fe, kd, sd, cap, base_fps)
        print(f"=== DONE {arm}: PSNR={summary['fixed40']['psnr_mean']:.4f} df={summary['forgetting']['delta_forget_db']['mean']:.4f} N={summary['terminal_N']} ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
