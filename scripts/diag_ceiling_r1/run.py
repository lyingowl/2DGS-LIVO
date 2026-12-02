#!/usr/bin/env python3
"""Run DIAG-CEILING-R1: online `d02_dg_ssim_s1` (B off + SSIM mask) + `d02_plateau_s1`."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.cloud_batch_r1 import run as cloud_batch  # noqa: E402
from scripts.slam_pose_r1 import run_slam_pose_r1 as r1  # noqa: E402
from scripts.slam_pose_r2.run_batch import TelemetryGateError  # noqa: E402
from scripts.slam_pose_r3.run_batch import check_deadline, check_service, run_stage, write_json  # noqa: E402
from scripts.slam_timing_r1 import run as timing  # noqa: E402
from scripts.stage2_m3dgr import eval_stage2_m3dgr  # noqa: E402
from scripts.stage2_m3dgr.eval_stage2_m3dgr import check_identity_leaks  # noqa: E402
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import SEQUENCES  # noqa: E402

ENTRY = str(Path(__file__).resolve())
UNIT = "diag-ceiling-r1.service"
RUNTIME = "16min"
TOTAL_SECONDS = 960
STOP_SECONDS = 4
SUPERVISOR_SECONDS = 944
DEST = ROOT / "output/graduation/diag_ceiling_r1"
WORK = Path("/dev/shm/diag_ceiling_r1")
ARM = "d02_dg_ssim_s1"
B0_CAP = 224706
B0_ITER_S = 23.5
VRAM_MIB = 6144
MAX_RESERVED_MIB = 4608.0
read_json = timing.read_json


def _patch_dg_ssim_args(argv: list[str]) -> list[str]:
    out = [x for x in argv if x not in ("--sched_b2_use_is_weights", "--cred_d2_feed_sched_b")]
    for flag, val in (("--sched_b2_mode", "off"), ("--sched_b2_anchor_slots", "0")):
        out[out.index(flag) + 1] = val
    out.extend(["--history_replay_enabled", "--cred_d2_ssim_weight"])
    return out


def commands_for() -> dict:
    work = WORK / ARM
    cmd = r1.build_arm_commands("d02_fix_bdg", work, "diag_ceiling_r1_dg_ssim_s1", max_gaussians=B0_CAP)
    cmd["train"][cmd["train"].index("--run-script") + 1] = ENTRY
    idx_sep = cmd["train"].index("--")
    patched_slam = _patch_dg_ssim_args(cmd["train_slam_args"])
    cmd["train"] = [*cmd["train"][:idx_sep], "--", "--_exec-script", str(r1.TRAIN_SCRIPT), *patched_slam]
    cmd["train_slam_args"] = patched_slam
    cmd.update(schema="diag-ceiling-r1-commands-v1", arm=ARM, seed=1, max_gaussians=B0_CAP)
    return cmd


def _eval_command(train_cmd: dict) -> list[str]:
    prefix = list(train_cmd["train"][:train_cmd["train"].index("--")])
    folder = DEST / ARM
    prefix[prefix.index("--telemetry-jsonl") + 1] = str(folder / "eval_gpu_telemetry.jsonl")
    prefix[prefix.index("--summary-json") + 1] = str(folder / "eval_gpu_telemetry_summary.json")
    return [*prefix, "--", "--_eval-arm", ARM]


def _plateau_command(train_cmd: dict) -> list[str]:
    prefix = list(train_cmd["train"][:train_cmd["train"].index("--")])
    pdir = DEST / "d02_plateau_s1"
    prefix[prefix.index("--telemetry-jsonl") + 1] = str(pdir / "gpu_telemetry.jsonl")
    prefix[prefix.index("--summary-json") + 1] = str(pdir / "gpu_telemetry_summary.json")
    prefix[prefix.index("--run-script") + 1] = ENTRY
    return [*prefix, "--", "--_run-plateau", str(DEST / ARM), str(pdir)]


def preflight() -> dict:
    check = r1.preflight_arm("d02_fix_bdg", B0_CAP, dry_run=True)
    if not check["ok"]:
        raise ValueError(f"preflight failed: {check['problems']}")
    cmd = commands_for()
    return {
        "schema": "diag-ceiling-r1-preflight-v1",
        "git": cloud_batch.git_state(),
        "inputs": cloud_batch.input_state(),
        "commands": cmd,
        "eval_cmd": _eval_command(cmd),
        "plateau_cmd": _plateau_command(cmd),
        "total_service_seconds": TOTAL_SECONDS,
        "supervisor_seconds": SUPERVISOR_SECONDS,
    }


def _verify_live_train(folder: Path, planned: dict, expected_head: str) -> None:
    res = read_json(folder / "run_result.json")
    if res["status"] != "ok" or res["train_rc"] != 0 or res["publisher_rc"] != 0 or res.get("wall_timeout"):
        raise ValueError(f"{ARM} failed clean termination")
    audit = check_identity_leaks(folder, SEQUENCES["d02"]["input_dir"] / "identity_split.json")
    write_json(folder / "leak_audit.json", audit)
    cfg = read_json(folder / "model/slam_cfg.json")
    if (audit["status"] != "clean" or audit["leaks_detected"] != 0
            or cfg.get("git_commit_hash") != expected_head
            or cfg.get("sched_b2_mode") != "off"
            or not cfg.get("history_replay_enabled")
            or not cfg.get("cred_d2_ssim_weight")
            or int(cfg.get("dens_g2_max_gaussians", 0)) != B0_CAP):
        raise ValueError(f"{ARM} audit or slam_cfg check failed")
    gpu = read_json(folder / "gpu_telemetry_summary.json")
    if gpu["max_graphics_clock_mhz"] != 1455 or gpu["peak_vram_mib"] > VRAM_MIB:
        raise ValueError(f"{ARM} GPU gate failed: {gpu}")
    if read_json(folder / "model/slam_cfg.json").get("seed") != 1 or planned["arm"] != ARM:
        raise ValueError("arm config mismatch")


def _prewarm_dg_process() -> None:
    import numpy as np
    import torch
    from diff_surfel_rasterization import GaussianRasterizationSettings, GaussianRasterizer
    from utils.cred_slam_adapter import CredibilityAdapterConfig, SlamCredibilityAdapter
    from utils.dens_adaptive import compute_curvature_adaptive_init_scales

    pts = np.random.default_rng(0).standard_normal((64, 3)).astype(np.float32)
    _ = compute_curvature_adaptive_init_scales(pts)
    cred = SlamCredibilityAdapter(CredibilityAdapterConfig(mode="fast_dis"))
    img = np.zeros((48, 64, 3), dtype=np.uint8)
    K = np.array([[60.0, 0.0, 32.0], [0.0, 60.0, 24.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    dep = np.ones((48, 64), dtype=np.float32)
    cred.process_keyframe(0, img, np.eye(4), K, depth_sparse=dep, curr_ns=1_000_000)
    cred.process_keyframe(1, img, np.eye(4), K, depth_sparse=dep, curr_ns=51_000_000)
    if torch.cuda.is_available():
        _ = torch.linalg.eigh(torch.eye(3, device="cuda"))
        view = torch.eye(4, device="cuda", dtype=torch.float32)
        sett = GaussianRasterizationSettings(
            image_height=32, image_width=32, tanfovx=0.5, tanfovy=0.5,
            bg=torch.zeros(3, device="cuda"), scale_modifier=1.0,
            viewmatrix=view, projmatrix=view, sh_degree=0,
            campos=torch.zeros(3, device="cuda"), prefiltered=False, debug=False,
        )
        m3 = torch.tensor([[0.0, 0.0, 2.0]], device="cuda")
        sc = torch.ones((1, 2), device="cuda") * 0.1
        rot = torch.tensor([[1.0, 0.0, 0.0, 0.0]], device="cuda")
        _ = GaussianRasterizer(raster_settings=sett)(
            means3D=m3, means2D=torch.zeros_like(m3), shs=None,
            colors_precomp=torch.ones_like(m3), opacities=torch.ones((1, 1), device="cuda"),
            scales=sc, rotations=rot, cov3D_precomp=None,
        )
        torch.cuda.synchronize()
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()


def _run_internal(argv: list[str]) -> int:
    if argv[0] == "--_exec-script":
        script, rest = argv[1], argv[2:]
        if "-m" in rest:
            work = Path(rest[rest.index("-m") + 1]).parent
            write_json(work / "executed_training.json", {"argv": [script, *rest]})
        _prewarm_dg_process()
        return r1._prewarm_and_exec_script(script, rest)
    if argv[0] == "--_run-arm":
        cmd = commands_for()
        return r1._run_live("d02_fix_bdg", cmd["run_id"], WORK / ARM, DEST / ARM, B0_CAP, commands=cmd, env=timing._ros_env())
    if argv[0] == "--_eval-arm":
        folder = DEST / ARM
        out = folder / "eval_stage2_m3dgr"
        out.mkdir(exist_ok=False)
        rc = eval_stage2_m3dgr.main([
            "--run-dir", str(folder), "--arm", "d02_fix_bdg",
            "--out-dir", str(out), "--max-gaussians", str(B0_CAP), "--baseline-iter-s", str(B0_ITER_S),
        ])
        summary = read_json(out / "stage2_m3dgr_arm_summary.json")
        non_diag = [s for s in (summary.get("hard_stops") or []) if not (s.startswith("cred_p95_ms=") or s.startswith("iter_s_drop="))]
        if non_diag or rc not in (0, 3):
            raise ValueError(f"{ARM} blocking hard stops: rc={rc}, stops={summary.get('hard_stops')}")
        return 0
    if argv[0] == "--_run-plateau":
        from scripts.diag_ceiling_r1 import plateau as plateau_mod
        return plateau_mod.main(["--arm-dir", argv[1], "--out-dir", argv[2]])
    raise ValueError(f"unknown internal cmd: {argv}")


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1].startswith("--_"):
        return _run_internal(sys.argv[1:])
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    plan = preflight()
    if args.dry_run:
        print(json.dumps(plan, indent=2, sort_keys=True, allow_nan=False))
        return 0
    service = check_service(UNIT, runtime=RUNTIME)
    if WORK.exists() or (DEST / ARM).exists() or (DEST / "d02_plateau_s1").exists():
        raise FileExistsError("work or arm dest dir already exists")
    if plan["git"]["status"]:
        raise ValueError("batch requires committed git state")
    DEST.mkdir(parents=True, exist_ok=True)
    (DEST / "d02_plateau_s1").mkdir(parents=True, exist_ok=True)
    write_json(DEST / "preflight.json", {**plan, "invocation_id": service["InvocationID"]})
    start = time.monotonic()
    deadline = start + plan["supervisor_seconds"]
    stages = {}
    for stage, cmd_argv, work_d, arch_d, tel in (
        ("dg_ssim_train", [sys.executable, ENTRY, "--_run-arm", ARM], WORK / ARM, DEST / ARM, None),
        ("dg_ssim_eval", plan["eval_cmd"], None, None, DEST / ARM / "eval_gpu_telemetry.jsonl"),
        ("plateau", plan["plateau_cmd"], None, None, DEST / "d02_plateau_s1/gpu_telemetry.jsonl"),
    ):
        if stage != "dg_ssim_train" and not r1._check_gpu_lock_and_idle()["ok"]:
            raise RuntimeError(f"GPU lock/idle check failed before {stage}")
        t0 = time.monotonic()
        rc = run_stage(cmd_argv, DEST / f"{stage}.log", deadline, work_dir=work_d, archive=arch_d,
                       max_vram_mib=VRAM_MIB, gpu_telemetry=tel, env=timing._ros_env())
        stages[stage] = round(time.monotonic() - t0, 3)
        if rc != 0:
            raise RuntimeError(f"{stage} failed with rc={rc}")
        if stage == "dg_ssim_train":
            _verify_live_train(DEST / ARM, plan["commands"], plan["git"]["head"])
        check_deadline(deadline)
    if cloud_batch.git_state() != plan["git"] or cloud_batch.input_state() != plan["inputs"]:
        raise ValueError("git or inputs modified during batch")
    write_json(DEST / "batch_summary.json", {"elapsed_seconds": round(time.monotonic() - start, 3), "stage_seconds": stages})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
