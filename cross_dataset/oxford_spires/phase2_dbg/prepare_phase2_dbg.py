#!/usr/bin/env python3
"""Pure-CPU preparation & preflight for Phase 2 D+B+G Oxford ablation arms (g1, bg, bd, bdg).

Zero CUDA initialization (forces CUDA_VISIBLE_DEVICES="").
Prepares fresh isolated run directories layered on top of SCHED-B2 / OXF-FULL-B1-R3
(preserving source_bag_run_id isolation, oxford_guard.py, and b1_leak_watchdog.py).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ["CUDA_VISIBLE_DEVICES"] = ""

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OX = ROOT / "output" / "cross_dataset" / "oxford_spires"
B1_DIR = ROOT / "cross_dataset" / "oxford_spires" / "oxf_full_b1"
REPLAY = OX / "runs" / "20261119T_oxf_ram_fix" / "replay"
SPLIT = OX / "integration" / "inputs" / "official_cam0_split.json"
OFFICIAL_128 = OX / "eval" / "o2" / "manifest_official_cam0_128.json"
CAND_DIR = OX / "diagnostics" / "oxf_b1_cpu_fix" / "candidate_configs"
OUT_BASE = ROOT / "output" / "graduation" / "phase2_dbg"

if str(B1_DIR) not in sys.path:
    sys.path.insert(0, str(B1_DIR))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_phase2_dbg_workcopy as p2_builder  # noqa: E402
import r4_entry_gate  # noqa: E402


ARM_DEFAULTS = {
    "g1": "20261126T_phase2_dbg_g1",
    "bg": "20261126T_phase2_dbg_bg",
    "bd": "20261126T_phase2_dbg_bd",
    "bdg": "20261126T_phase2_dbg_bdg",
    "g1_r2": "20261127T_phase2_dbg_g1_r2",
    "bg_r2": "20261127T_phase2_dbg_bg_r2",
    "bd_r2": "20261127T_phase2_dbg_bd_r2",
    "bdg_r2": "20261127T_phase2_dbg_bdg_r2",
}


def _resolve_python() -> str:
    cand = "/home/zcyf/anaconda3/envs/surfel_splatting/bin/python"
    return cand if os.path.isfile(cand) else sys.executable


def _verify_imports(wc: Path, py: str) -> dict:
    code = (
        "import json, os, sys; "
        "os.environ['CUDA_VISIBLE_DEVICES']=''; "
        "sys.path.insert(0, '/opt/ros/noetic/lib/python3/dist-packages'); "
        f"sys.path.insert(0, {str(wc)!r}); "
        "import torch, scene, scene.gaussian_model, utils.causal_replay, "
        "utils.sched_budget, utils.sched_slam_adapter, utils.gpu_laptop_emu, "
        "utils.cred_dynamic, utils.cred_slam_adapter, "
        "utils.dens_adaptive, utils.dens_slam_adapter; "
        "print(json.dumps({"
        "  'cuda_initialized': bool(torch.cuda.is_initialized()), "
        "  'scene': scene.__file__, "
        "  'gaussian_model': scene.gaussian_model.__file__, "
        "  'causal_replay': utils.causal_replay.__file__, "
        "  'sched_budget': utils.sched_budget.__file__, "
        "  'sched_slam_adapter': utils.sched_slam_adapter.__file__, "
        "  'gpu_laptop_emu': utils.gpu_laptop_emu.__file__, "
        "  'cred_dynamic': utils.cred_dynamic.__file__, "
        "  'cred_slam_adapter': utils.cred_slam_adapter.__file__, "
        "  'dens_adaptive': utils.dens_adaptive.__file__, "
        "  'dens_slam_adapter': utils.dens_slam_adapter.__file__"
        "}))"
    )
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="", PYTHONPATH=str(wc))
    proc = subprocess.run([py, "-c", code], capture_output=True, text=True, env=env, check=True)
    info = json.loads(proc.stdout.strip().splitlines()[-1])
    if info["cuda_initialized"]:
        raise SystemExit("CUDA unexpectedly initialized during CPU preflight")
    wc_prefix = str(wc.resolve()) + os.sep
    for k, val in info.items():
        if k == "cuda_initialized":
            continue
        if not str(Path(val).resolve()).startswith(wc_prefix):
            raise SystemExit(f"import {k} resolved outside assembled workcopy: {val}")
    r4_entry_gate.verify_r3_workcopy_layout(wc)
    return info


def prepare_arm(arm: str, run_id: str, run_dir: Path, py: str) -> dict:
    if run_dir.exists():
        raise SystemExit(f"refusing to overwrite existing run_dir: {run_dir}")
    if not (REPLAY / "manifest.jsonl").is_file():
        raise SystemExit(f"missing FIX replay manifest: {REPLAY / 'manifest.jsonl'}")
    if not SPLIT.is_file() or not OFFICIAL_128.is_file():
        raise SystemExit("missing official Oxford split or 128 manifest")

    rp_cand = json.loads((CAND_DIR / "release_plan_candidate.json").read_text())
    r3_cand = json.loads((CAND_DIR / "r3_manifest_candidate.json").read_text())
    r4_entry_gate.build_and_validate_r4_configs(
        rp_cand,
        r3_cand,
        run_id=run_id,
        source_bag_run_id=r4_entry_gate.DEFAULT_SOURCE_BAG_RUN_ID,
        replay_dir=REPLAY,
        split_path=SPLIT,
        hard_limit_sec=r4_entry_gate.DEFAULT_HARD_LIMIT_SEC,
    )

    run_dir.mkdir(parents=True, exist_ok=False)
    wc = run_dir / "workcopy"
    p2_builder.assemble(str(wc))
    imports = _verify_imports(wc, py)

    sys.path.insert(0, str(wc))
    try:
        from utils.tmr_boundary import expected_r3_wall_budget_sec
        rp, r3, actual_replay = r4_entry_gate.build_and_validate_r4_configs(
            rp_cand,
            r3_cand,
            run_id=run_id,
            source_bag_run_id=r4_entry_gate.DEFAULT_SOURCE_BAG_RUN_ID,
            replay_dir=REPLAY,
            split_path=SPLIT,
            hard_limit_sec=r4_entry_gate.DEFAULT_HARD_LIMIT_SEC,
            expected_r3_wall_budget_fn=expected_r3_wall_budget_sec,
        )
    finally:
        if sys.path and sys.path[0] == str(wc):
            sys.path.pop(0)

    gov = run_dir / "governance"
    gov.mkdir(parents=True, exist_ok=True)
    (gov / "release_plan.json").write_text(json.dumps(rp, indent=2) + "\n")
    (gov / "r3_manifest.json").write_text(json.dumps(r3, indent=2) + "\n")

    report = {
        "schema": "phase2-dbg-cpu-preflight-v1",
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "arm": arm,
        "run_id": run_id,
        "source_bag_run_id": r4_entry_gate.DEFAULT_SOURCE_BAG_RUN_ID,
        "run_dir": str(run_dir),
        "workcopy": str(wc),
        "python": py,
        "imports": imports,
        "replay_identity": actual_replay,
        "replay_dir": str(REPLAY),
        "split_manifest": str(SPLIT),
        "official_128_manifest": str(OFFICIAL_128),
    }
    (gov / "preflight_cpu_report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--arm",
        choices=["g1", "bg", "bd", "bdg", "g1_r2", "bg_r2", "bd_r2", "bdg_r2", "all", "r2"],
        default="all",
    )
    ap.add_argument("--base-dir", default=str(OUT_BASE))
    ap.add_argument("--run-id", default="")
    ap.add_argument("--run-dir", default="")
    ap.add_argument("--python", default="")
    args = ap.parse_args(argv)

    py = args.python or _resolve_python()
    base = Path(args.base_dir).resolve()
    if args.arm == "all":
        arms = ["g1", "bg", "bd", "bdg"]
    elif args.arm == "r2":
        arms = ["bd_r2", "bg_r2", "bdg_r2"]
    else:
        arms = [args.arm]
    out = {}
    for arm in arms:
        run_id = args.run_id if (args.run_id and len(arms) == 1) else ARM_DEFAULTS[arm]
        run_dir = Path(args.run_dir).resolve() if (args.run_dir and len(arms) == 1) else (base / arm)
        out[arm] = prepare_arm(arm, run_id, run_dir, py)
    print(
        json.dumps(
            {
                k: {
                    "run_id": v["run_id"],
                    "run_dir": v["run_dir"],
                    "cuda_initialized": v["imports"]["cuda_initialized"],
                }
                for k, v in out.items()
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
