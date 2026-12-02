#!/usr/bin/env python3
"""Run paired 3-seed SEED-D02-R1 D02 training and Stage 2 evaluation."""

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

from scripts.cloud_batch_r1 import run as cloud_batch
from scripts.slam_pose_r1 import run_slam_pose_r1 as r1
from scripts.slam_pose_r2.run_batch import TelemetryGateError
from scripts.slam_pose_r3.run_batch import check_deadline, check_service, run_stage, write_json
from scripts.slam_timing_r1 import run as timing
from scripts.stage2_m3dgr import eval_stage2_m3dgr
from scripts.stage2_m3dgr.eval_stage2_m3dgr import check_identity_leaks
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import SEQUENCES

ENTRY = str(Path(__file__).resolve())
UNIT = "seed-d02-r1.service"
RUNTIME = "25min 56s"
TOTAL_SECONDS = 1560
STOP_SECONDS = 4
SUPERVISOR_SECONDS = 1544
DEST = ROOT / "output/graduation/seed_d02_r1"
WORK = Path("/dev/shm/seed_d02_r1")
SEEDS = (1, 2, 3)
KINDS = ("b0", "bdg")
REF_ARMS = {"b0": "d02_fix_b0", "bdg": "d02_fix_bdg"}
VRAM_MIB = 6144
MAX_RESERVED_MIB = 4608.0
TEMPLATE_CAP = 183206
BLOCKED_FLAGS = (
    "--pose_refine_mode",
    "--credible_edge_l1",
    "--map_loc_sidecar",
    "--b7_defer_readbacks",
    "--cloud_batch_min_points",
)
read_json = timing.read_json


def arm_name(kind: str, seed: int) -> str:
    return f"d02_{kind}_s{seed}"


def emit(event, **fields):
    row = dict(utc=r1._now_utc(), event=event, **fields)
    with (DEST / "batch.jsonl").open("a", encoding="utf-8") as stream:
        print(json.dumps(row, allow_nan=False), file=stream, flush=True)
    print(row, flush=True)


def _replace_flag_value(argv: list[str], flag: str, new_val: str) -> None:
    idx = argv.index(flag)
    argv[idx + 1] = new_val


def commands_for(kind: str, seed: int, *, max_gaussians: int | None = None) -> dict:
    arm = arm_name(kind, seed)
    work = WORK / arm
    run_id = f"seed_d02_r1_{kind}_s{seed}"
    ref_arm = REF_ARMS[kind]
    cmd = r1.build_arm_commands(
        ref_arm, work, run_id,
        max_gaussians=(max_gaussians if kind == "bdg" else None),
    )
    cmd["train"][cmd["train"].index("--run-script") + 1] = ENTRY
    for key in ("train", "train_slam_args"):
        _replace_flag_value(cmd[key], "--seed", str(seed))
    cmd.update(
        schema="seed-d02-r1-commands-v1", arm=arm, kind=kind, seed=int(seed),
        ref_arm=ref_arm, max_gaussians=(max_gaussians if kind == "bdg" else None),
    )
    return cmd


def eval_command(arm: str, kind: str, train_command: dict, *, max_gaussians: int, baseline_iter_s: float) -> list[str]:
    cmd = list(train_command["train"])
    evaluator = cmd[:cmd.index("--")]
    folder = DEST / arm
    for option, filename in (
        ("--telemetry-jsonl", "eval_gpu_telemetry.jsonl"),
        ("--summary-json", "eval_gpu_telemetry_summary.json"),
    ):
        evaluator[evaluator.index(option) + 1] = str(folder / filename)
    return [
        *evaluator, "--", "--_eval-arm", arm,
        "--_eval-kind", kind,
        "--_max-gaussians", str(int(max_gaussians)),
        "--_baseline-iter-s", f"{float(baseline_iter_s):.6f}",
    ]


def _normalize_against_r1(cmd: dict, work: Path, seed: int, cap: int) -> dict:
    ref_arm = REF_ARMS[cmd["kind"]]
    ref_cmd = read_json(r1.DEFAULT_DEST_BASE / ref_arm / "commands.json")

    def _norm(argv, w, rid, s_val, c_val, is_ref):
        out = []
        skip = False
        for idx, tok in enumerate(argv):
            if skip:
                skip = False
                continue
            if is_ref and tok == "--run-script":
                out.append(tok)
                out.append(ENTRY)
                skip = True
                continue
            if tok == "--seed":
                out.append(tok)
                out.append("{seed}")
                skip = True
                continue
            if tok == "--dens_g2_max_gaussians":
                out.append(tok)
                out.append("{cap}")
                skip = True
                continue
            val = tok.replace(str(w), "{work}").replace(rid, "{run_id}")
            if c_val is not None:
                val = val.replace(str(c_val), "{cap}")
            out.append(val)
        return out

    norm_actual = {
        k: _norm(cmd[k], work, cmd["run_id"], seed, cap if cmd["kind"] == "bdg" else None, False)
        for k in ("train", "train_slam_args", "publisher")
    }
    norm_actual["env_overrides"] = cmd["env_overrides"]
    norm_ref = {
        k: _norm(ref_cmd[k], r1.DEFAULT_SHM_BASE / ref_arm, ref_cmd["run_id"], 1, TEMPLATE_CAP if cmd["kind"] == "bdg" else None, True)
        for k in ("train", "train_slam_args", "publisher")
    }
    norm_ref["env_overrides"] = ref_cmd["env_overrides"]
    if norm_actual != norm_ref:
        diffs = [k for k in norm_ref if norm_ref[k] != norm_actual[k]]
        raise ValueError(f"{cmd['arm']} diverges from R1 {ref_arm} on {diffs}")
    return norm_actual


def preflight() -> dict:
    check = r1.preflight_arm("d02_fix_bdg", TEMPLATE_CAP, dry_run=True)
    if not check["ok"]:
        raise ValueError(f"D02 input preflight failed {check['problems']}")
    templates = {}
    for seed in SEEDS:
        for kind in KINDS:
            arm = arm_name(kind, seed)
            cap = TEMPLATE_CAP if kind == "bdg" else None
            cmd = commands_for(kind, seed, max_gaussians=cap)
            if any(flag in cmd["train_slam_args"] for flag in BLOCKED_FLAGS):
                raise ValueError(f"{arm} unexpectedly enables blocked flag in {BLOCKED_FLAGS}")
            if kind == "b0" and "--dens_g2_max_gaussians" in cmd["train_slam_args"]:
                raise ValueError(f"{arm} unexpectedly caps Gaussians")
            if kind == "bdg":
                idx = cmd["train_slam_args"].index("--dens_g2_max_gaussians")
                if cmd["train_slam_args"][idx + 1] != str(cap):
                    raise ValueError(f"{arm} has wrong max_gaussians")
            _normalize_against_r1(cmd, WORK / arm, seed, TEMPLATE_CAP)
            templates[arm] = {
                "commands": cmd,
                "note": "bdg cap pinned dynamically per seed from b0 terminal_N" if kind == "bdg" else "fixed",
            }
    return {
        "schema": "seed-d02-r1-preflight-v1",
        "git": cloud_batch.git_state(),
        "inputs": cloud_batch.input_state(),
        "seeds": list(SEEDS),
        "templates": templates,
        "total_service_seconds": TOTAL_SECONDS,
        "service_stop_seconds": STOP_SECONDS,
        "supervisor_seconds": SUPERVISOR_SECONDS,
    }


def arm_plan_path(arm: str) -> Path:
    return DEST / f"plan_{arm}.json"


def live_plan(arm: str) -> dict:
    if not os.environ.get("INVOCATION_ID"):
        raise ValueError(f"run through {UNIT}")
    batch_preflight = read_json(DEST / "preflight.json")
    plan = read_json(arm_plan_path(arm))
    if (
        os.environ["INVOCATION_ID"] != batch_preflight["invocation_id"]
        or plan["invocation_id"] != os.environ["INVOCATION_ID"]
        or cloud_batch.git_state() != batch_preflight["git"]
    ):
        raise ValueError("live invocation or code revision changed since preflight")
    return plan


def train_entry(script: str, args: list[str]) -> int:
    work = Path(args[args.index("-m") + 1]).parent
    command = read_json(work / "commands.json")
    plan = live_plan(command["arm"])
    if command != plan["commands"]:
        raise ValueError("recorded command differs from arm plan")
    if script != str(r1.TRAIN_SCRIPT) or command["train_slam_args"] != args:
        raise ValueError("executing training arguments differ from arm plan")
    write_json(work / "executed_training.json", {"argv": [script, *args]})
    return r1._prewarm_and_exec_script(script, args)


def run_arm(arm: str) -> int:
    plan = live_plan(arm)
    planned = plan["commands"]
    kind, seed = planned["kind"], int(planned["seed"])
    cap = planned.get("max_gaussians")
    if commands_for(kind, seed, max_gaussians=cap) != planned:
        raise ValueError(f"{arm} launch differs from arm plan")
    return r1._run_live(
        planned["ref_arm"], planned["run_id"], WORK / arm, DEST / arm,
        cap, commands=planned, env=timing._ros_env(),
    )


def evaluate(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--_eval-arm", required=True)
    ap.add_argument("--_eval-kind", required=True, choices=KINDS)
    ap.add_argument("--_max-gaussians", type=int, required=True)
    ap.add_argument("--_baseline-iter-s", type=float, required=True)
    ns = ap.parse_args(argv)
    arm, kind = ns._eval_arm, ns._eval_kind
    plan = live_plan(arm)
    folder = DEST / arm
    if read_json(folder / "eval_command.json")["argv"] != plan["eval"]:
        raise ValueError("recorded evaluator command differs from arm plan")
    audit = read_json(folder / "leak_audit.json")
    if (audit["status"] != "clean" or audit["leaks_detected"]
            or not all(audit["checked"].values()) or not audit["test_identities_count"]):
        raise ValueError(f"{arm} has no successful identity audit")

    out = folder / "eval_stage2_m3dgr"
    out.mkdir(exist_ok=False)
    rc = eval_stage2_m3dgr.main([
        "--run-dir", str(folder),
        "--arm", REF_ARMS[kind],
        "--out-dir", str(out),
        "--max-gaussians", str(ns._max_gaussians if kind == "bdg" else 0),
        "--baseline-iter-s", f"{ns._baseline_iter_s:.6f}" if kind == "bdg" else "0.0",
    ])
    summary = read_json(out / "stage2_m3dgr_arm_summary.json")
    hard_stops = list(summary.get("hard_stops") or [])
    non_diag_stops = [
        s for s in hard_stops
        if not (s.startswith("cred_p95_ms=") or s.startswith("iter_s_drop="))
    ]
    if non_diag_stops or rc not in (0, 3) or (rc == 3 and not hard_stops):
        raise ValueError(f"{arm} evaluator hit blocking hard stops: rc={rc}, stops={hard_stops}")

    batch_preflight = read_json(DEST / "preflight.json")
    with (out / "per_image.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    identities = [[int(row[k]) for k in ("fixed_ordinal", "frame_index", "record_index")] for row in rows]
    if (
        identities != batch_preflight["inputs"]["fixed40_identities"]
        or len(rows) != 40
        or not all(math.isfinite(float(row["psnr"])) for row in rows)
        or not all(math.isfinite(float(row["ssim"])) for row in rows)
        or not all(math.isfinite(float(row["lpips"])) for row in rows)
    ):
        raise ValueError(f"{arm} fixed40 PSNR/SSIM/LPIPS rows incomplete or non-finite")
    forg = summary.get("forgetting") or {}
    with (out / "forgetting_per_frame.csv").open(newline="", encoding="utf-8") as f_stream:
        f_rows = list(csv.DictReader(f_stream))
    if (
        forg.get("status") != "ok"
        or int(forg.get("n_snapshots_logged") or 0) <= 0
        or int(forg.get("n_snapshots_evaluated") or 0) != int(forg.get("n_snapshots_logged") or 0)
        or len(f_rows) != int(forg.get("n_snapshots_evaluated") or 0)
        or forg.get("missing_bag_frames") != 0
    ):
        raise ValueError(f"{arm} forgetting evaluation incomplete: {forg}")
    if kind == "bdg" and not (0 < int(summary["terminal_N"]) <= int(ns._max_gaussians)):
        raise ValueError(f"{arm} terminal_N={summary['terminal_N']} exceeded paired b0 cap={ns._max_gaussians}")
    return 0


def check_artifacts(arm: str, kind: str, seed: int, folder: Path, planned: dict, *, expected_head: str, expected_cap: int | None):
    result = read_json(folder / "run_result.json")
    if (result["status"] != "ok" or result["arm"] != arm or result.get("wall_timeout")
            or result["train_rc"] != 0 or result["publisher_rc"] != 0):
        raise ValueError(f"{arm} failed clean termination")
    if (read_json(folder / "commands.json") != planned
            or read_json(folder / "executed_training.json")["argv"]
            != [str(r1.TRAIN_SCRIPT), *planned["train_slam_args"]]):
        raise ValueError(f"{arm} executed training differs from arm plan")

    gpu = read_json(folder / "gpu_telemetry_summary.json")
    reserved = float(gpu["torch_cuda_peaks_mib"]["max_reserved_mib"])
    audit = check_identity_leaks(folder, SEQUENCES["d02"]["input_dir"] / "identity_split.json")
    if not all(audit["checked"].values()) or not audit["test_identities_count"]:
        raise ValueError(f"{arm} incomplete identity audit")
    write_json(folder / "leak_audit.json", audit)

    p95 = None
    if kind == "bdg":
        cred = read_json(folder / "model/cred_d2_summary.json")["latency"]
        p95 = float(cred["p95_ms"])
        if not (cred["n"] > 0 and math.isfinite(p95) and p95 > 0):
            raise ValueError(f"{arm} invalid cred_d2_summary")
        gate = {"status": "pass" if p95 <= 20.0 else "fail", "p95_ms": p95, "limit_ms": 20.0}
        write_json(folder / "credibility_gate.json", gate)
        emit("credibility_gate", arm=arm, **gate)

    emit("train_checks", arm=arm, kind=kind, seed=seed, reserved_mib=reserved, p95_ms=p95,
         clock_max_mhz=gpu["max_graphics_clock_mhz"], audit=audit["status"], leaks=audit["leaks_detected"])
    if not (math.isfinite(reserved) and 0 < reserved <= MAX_RESERVED_MIB
            and audit["status"] == "clean" and audit["leaks_detected"] == 0
            and gpu["active_throttle_mode"] == "external_hw_lock"
            and gpu["max_graphics_clock_mhz"] == 1455):
        raise ValueError(f"{arm} training telemetry/audit gate failed")

    cfg = read_json(folder / "model/slam_cfg.json")
    controls = {
        "seed": seed,
        "pose_refine_mode": "off",
        "credible_edge_l1": False,
        "map_loc_sidecar": False,
        "b7_defer_readbacks": False,
        "b7_profile": "",
        "cred_d2_mode": ("off" if kind == "b0" else "fast_dis"),
        "dens_g2_mode": ("off" if kind == "b0" else "full"),
        "dens_g2_max_gaussians": (0 if kind == "b0" else int(expected_cap)),
    }
    if any(cfg.get(k) != v for k, v in controls.items()):
        raise ValueError(f"{arm} effective slam_cfg differs from expected controls")
    if cfg.get("git_commit_hash") != expected_head:
        raise ValueError(f"{arm} training recorded wrong git_commit_hash")

    report = read_json(folder / "handshake_report.json")
    expected_count = report["window_expected_published_total"]
    published = report["published_indices"]
    if (report["phase"] != "complete" or report["failure"] or not report["window_stopped"]
            or not expected_count or report["published_total"] != expected_count
            or len(published) != expected_count):
        raise ValueError(f"{arm} publisher did not complete the planned window")
    stop = read_json(folder / "model/stop_gate/stop_gate.json")
    terminal = read_json(folder / "model/tmr_r3/terminal/manifest.json")
    if (not stop["enabled"] or not stop["closed"] or stop["active_count"] != 0
            or any(stop["counts"][k] for k in ("completion_after_d", "failed", "unknown_completion"))
            or not terminal["stop_gate_valid"] or terminal["ingest_alive"]
            or terminal["receipt_status"] != "complete" or terminal["map_mutation_after_deadline"]
            or terminal["map_mutation_failed"]
            or any(terminal["information_boundary"]["pending_observed"].values())):
        raise ValueError(f"{arm} did not close stop gate and drain observable work")
    return published


def check_gpu_summary(arm: str, stage: str, path: Path) -> None:
    result = read_json(path)
    peak = result["peak_vram_mib"]
    cap = result["metadata"]["vram_cap"]
    if (result["sample_count"] <= 0 or not 0 < peak <= VRAM_MIB
            or result["active_throttle_mode"] != "external_hw_lock"
            or not cap["applied"] or cap["vram_limit_mib"] != VRAM_MIB
            or not 0 < result["max_graphics_clock_mhz"] <= 1455):
        raise ValueError(f"{arm} {stage} GPU telemetry gate failed")
    emit("gpu_checks", arm=arm, stage=stage, peak_vram_mib=peak,
         samples=result["sample_count"], clock_max_mhz=result["max_graphics_clock_mhz"])


def main() -> int:
    internal = sys.argv[1:]
    if len(internal) >= 2 and internal[0] == "--_exec-script":
        return train_entry(internal[1], internal[2:])
    if len(internal) == 2 and internal[0] == "--_run-arm":
        return run_arm(internal[1])
    if len(internal) >= 2 and internal[0] == "--_eval-arm":
        return evaluate(internal)

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Validate the 3-seed plan on CPU.")
    args = parser.parse_args()
    start = time.monotonic()
    plan = preflight()
    if args.dry_run:
        print(json.dumps(plan, indent=2, sort_keys=True, allow_nan=False))
        return 0

    service = check_service(UNIT, runtime=RUNTIME)
    if WORK.exists():
        raise FileExistsError(WORK)
    if DEST.exists():
        raise FileExistsError(DEST)
    if plan["git"]["status"]:
        raise ValueError("batch requires committed training and evaluator code")
    DEST.mkdir(exist_ok=False, parents=True)
    deadline = start + plan["supervisor_seconds"]
    plan["invocation_id"] = service["InvocationID"]
    write_json(DEST / "preflight.json", plan)
    emit("batch_start", allowed_seconds=plan["total_service_seconds"], service=service)
    active = {}
    stage_seconds = {}
    published_ref = None
    try:
        for seed in SEEDS:
            b0_cap = None
            b0_iter_s = 0.0
            for kind in KINDS:
                arm = arm_name(kind, seed)
                folder = DEST / arm
                work = WORK / arm
                cap_arg = None if kind == "b0" else b0_cap
                cmd = commands_for(kind, seed, max_gaussians=cap_arg)
                eval_argv = eval_command(
                    arm, kind, cmd,
                    max_gaussians=(cap_arg or 0),
                    baseline_iter_s=(b0_iter_s if kind == "bdg" else 0.0),
                )
                write_json(arm_plan_path(arm), {
                    "schema": "seed-d02-r1-arm-plan-v1",
                    "invocation_id": service["InvocationID"],
                    "arm": arm,
                    "kind": kind,
                    "seed": seed,
                    "commands": cmd,
                    "eval": eval_argv,
                })
                for stage in ("train", "eval"):
                    log = DEST / f"{arm}_{stage}.log"
                    active = dict(arm=arm, stage=stage, log_path=str(log), work_dir=str(work), artifact_dir=str(folder))
                    emit("stage_start", **active)
                    stage_start = time.monotonic()
                    if stage == "train":
                        rc = run_stage([sys.executable, ENTRY, "--_run-arm", arm], log, deadline,
                                       work_dir=work, archive=folder, max_vram_mib=VRAM_MIB)
                    else:
                        gpu = r1._check_gpu_lock_and_idle()
                        if not gpu["ok"]:
                            raise ValueError(f"GPU eval precheck failed {gpu}")
                        write_json(folder / "eval_command.json", {"arm": arm, "argv": eval_argv})
                        rc = run_stage(eval_argv, log, deadline, max_vram_mib=VRAM_MIB,
                                       gpu_telemetry=folder / "eval_gpu_telemetry.jsonl",
                                       env=timing._ros_env())
                        write_json(folder / "eval_result.json", {"arm": arm, "returncode": rc})
                    seconds = round(time.monotonic() - stage_start, 3)
                    stage_seconds[f"{arm}_{stage}"] = seconds
                    emit("stage_end", arm=arm, stage=stage, returncode=rc, elapsed_seconds=seconds)
                    if rc:
                        raise RuntimeError(f"{arm} {stage} returned {rc}")
                    if stage == "train":
                        pub = check_artifacts(
                            arm, kind, seed, folder, cmd,
                            expected_head=plan["git"]["head"], expected_cap=cap_arg,
                        )
                        check_gpu_summary(arm, stage, folder / "gpu_telemetry_summary.json")
                        if published_ref is None:
                            published_ref = pub
                        elif pub != published_ref:
                            raise ValueError(f"{arm} published different bag record sequence")
                    else:
                        check_gpu_summary(arm, stage, folder / "eval_gpu_telemetry_summary.json")
                        if kind == "b0":
                            summary = read_json(folder / "eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json")
                            b0_cap = int(summary["terminal_N"])
                            b0_iter_s = float((summary.get("throughput") or {}).get("median_iter_s") or 0.0)
                            if b0_cap <= 0 or not (math.isfinite(b0_iter_s) and b0_iter_s > 0.0):
                                raise ValueError(f"{arm} invalid b0 baseline cap={b0_cap} iter_s={b0_iter_s}")
                    check_deadline(deadline)
        if cloud_batch.input_state() != plan["inputs"] or cloud_batch.git_state() != plan["git"]:
            raise ValueError("inputs or code changed during the batch")
        check_deadline(deadline)
        elapsed = time.monotonic() - start
        emit("batch_complete", published_records=len(published_ref or []),
             elapsed_seconds=round(elapsed, 3), stage_seconds=stage_seconds)
    except BaseException as exc:
        if isinstance(exc, TelemetryGateError):
            active.update(telemetry_sample=exc.sample, telemetry_source=str(exc.path))
        emit("batch_stop", reason=str(exc), **active)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
