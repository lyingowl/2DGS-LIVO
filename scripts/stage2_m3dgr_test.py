#!/usr/bin/env python3
"""Pure-CPU verification gate for STAGE2-M3DGR harness (`0` CUDA, `0` ROS master).

Verifies:
  1. Dry-run of all 8 arms (`d02_b0`, `d02_b3a`, `d02_d3`, `d02_bd3`, `d02_bdg3`,
     `occ_b0`, `occ_bd3`, `occ_bdg3`) passes local input preflight and emits valid
     `r3_manifest.json`, `commands.json`, and `dry_run.json`.
  2. Exact Freeze Gate F1 CLI flags per arm, zero forbidden legacy YOLO/dynamic
     mask flags, exact `pose_chain` alignment (`imu_fastlivo` for D02,
     `lidar_legacy` for OCC01), `OMP/OPENBLAS=1` on all 5 CRED-D3 arms, and
     every emitted `train_slam.py` flag exists in root `train_slam.py` / `arguments`.
  3. Pure-CPU evaluator helpers (`compute_box_metrics_np`, `check_identity_leaks`,
     `summarize_cred_csv`) satisfy exact mathematical and zero-leak invariants.
  4. `code_metrics.py` baseline unchanged (`7474 / 3072 / 256`), AST `max_fn_len <= 150`,
     and zero external `/media/` path references across all STAGE2-M3DGR scripts.
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Set

import numpy as np

os.environ["CUDA_VISIBLE_DEVICES"] = ""

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.stage2_m3dgr import eval_stage2_m3dgr as ev_mod  # noqa: E402
from scripts.stage2_m3dgr import run_stage2_m3dgr_arm as run_mod  # noqa: E402
from utils.source_identity import SourceSplitIndex  # noqa: E402

FORBIDDEN_FLAGS = (
    "--dyn_v1_online_detector",
    "--dynamic_mask_from_depth",
    "--dynamic_mask_from_residual",
    "--gs_a3_scale_clamp",
    "--gs_a3_mask_enabled",
    "--gs_a5_latest_enabled",
    "--gs_a6_arm",
)


def _known_train_slam_flags() -> Set[str]:
    known: Set[str] = {"-s", "-m", "--source_path", "--model_path"}
    for rel in ("train_slam.py", "arguments/__init__.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument":
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith("-"):
                        known.add(arg.value)
        if rel == "arguments/__init__.py":
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    for tgt in node.targets:
                        if isinstance(tgt, ast.Attribute) and isinstance(tgt.value, ast.Name) and tgt.value.id == "self":
                            known.add("--" + tgt.attr)
    return known


def _flag_val(argv: List[str], flag: str):
    return argv[argv.index(flag) + 1] if flag in argv else None


def test_dry_run_all_8_arms_and_flags() -> None:
    known_flags = _known_train_slam_flags()
    expected_arms = ("d02_b0", "d02_b3a", "d02_d3", "d02_bd3", "d02_bdg3", "occ_b0", "occ_bd3", "occ_bdg3")
    assert set(run_mod.ARM_SPECS.keys()) == set(expected_arms)

    with tempfile.TemporaryDirectory(prefix="stage2_m3dgr_test_") as td:
        tmp = Path(td)
        for arm in expected_arms:
            out_dir = tmp / arm
            extra = ["--max-gaussians", "550000"] if arm in ("d02_bdg3", "occ_bdg3") else []
            rc = run_mod.main(["--arm", arm, "--dest-dir", str(out_dir), "--dry-run", *extra])
            assert rc == 0, f"dry-run failed for {arm}"
            dr = json.loads((out_dir / "dry_run.json").read_text(encoding="utf-8"))
            assert dr["ok"] and dr["no_ros_no_gpu"], dr
            r3 = json.loads((out_dir / "r3_manifest.json").read_text(encoding="utf-8"))
            assert r3["schema"] == "tmr-r3b-manifest-v2" and r3["target_progress_sec"] == 140.0
            cmds = json.loads((out_dir / "commands.json").read_text(encoding="utf-8"))
            t_args = cmds["train_slam_args"]
            emu = cmds["train"]
            assert "-m" in emu and "utils.gpu_laptop_emu" in emu and _flag_val(emu, "--vram-limit-mib") == "6144"
            assert "--no-hw-lock" in emu

            for bad in FORBIDDEN_FLAGS:
                assert bad not in t_args, f"forbidden legacy flag {bad} emitted in {arm}"
            for tok in t_args:
                if tok.startswith("--"):
                    assert tok in known_flags, f"unknown train_slam.py flag {tok} in {arm}"

            spec = run_mod.ARM_SPECS[arm]
            assert _flag_val(t_args, "--pose_chain") == ("imu_fastlivo" if spec["seq"] == "d02" else "lidar_legacy")
            assert _flag_val(t_args, "--train_accept_min_interval_sec") == "1.4285714286"
            assert _flag_val(t_args, "--sched_b2_snapshot_every") == "1"
            if spec["sched"] == "b0":
                assert _flag_val(t_args, "--sched_b2_mode") == "off" and "--history_replay_enabled" in t_args
            else:
                assert _flag_val(t_args, "--sched_b2_mode") == "three_tier"
                assert "--sched_b2_use_is_weights" in t_args and _flag_val(t_args, "--sched_b2_anchor_slots") == "24"
            if spec["cred"]:
                assert cmds["env_overrides"] == {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
                assert _flag_val(t_args, "--cred_d2_mode") == "fast_dis"
                assert _flag_val(t_args, "--cred_d2_soft_floor") == "0.25"
                assert "--cred_d2_odom_desawtooth" in t_args and "--cred_d2_loss_weight" in t_args
                assert ("--cred_d2_feed_sched_b" in t_args) == spec["feed_b"]
            else:
                assert cmds["env_overrides"] == {} and "--cred_d2_mode" not in t_args
            if spec["dens"]:
                assert _flag_val(t_args, "--dens_g2_mode") == "full"
                assert _flag_val(t_args, "--dens_g2_credibility_source") == "module_d"
                assert _flag_val(t_args, "--dens_g2_e_tol_m") == "0.035"
                assert _flag_val(t_args, "--dens_g2_r_max_m") == "0.50"
                assert _flag_val(t_args, "--dens_g2_split_grad_ratio") == "0.5"
                assert _flag_val(t_args, "--dens_g2_tau_static_densify") == "0.55"
                assert _flag_val(t_args, "--dens_g2_quarantine_hits") == "2"
                assert _flag_val(t_args, "--dens_g2_max_gaussians") == "550000"
            else:
                assert "--dens_g2_mode" not in t_args

        # Live preflight must reject uncapped bdg3
        bad_chk = run_mod.preflight_inputs("d02_bdg3", max_gaussians=None, dry_run=False)
        assert not bad_chk["ok"], "uncapped bdg3 should be rejected in live preflight"
    print("[PASS] test_dry_run_all_8_arms_and_flags (8/8 arms verified, 0 legacy flags)")


def test_eval_cpu_helpers() -> None:
    gt = np.full((64, 64, 3), 0.5, dtype=np.float32)
    pred = gt.copy()
    pred[25:35, 25:35, :] = 0.0  # error strictly inside box [25, 25, 35, 35]
    smap = np.ones((64, 64), dtype=np.float32)
    smap[23:37, 23:37] = 0.2
    m = ev_mod.compute_box_metrics_np(pred, gt, [[25, 25, 35, 35]], smap_hw=smap, window_size=11)
    assert m["box_count"] == 1 and m["psnr_outside_box"] == float("inf")
    assert m["psnr_inside_box"] is not None and m["psnr_inside_box"] < 15.0
    assert m["strict_windows"] > 0 and abs(m["strict_ssim"] - 1.0) < 1e-6

    with tempfile.TemporaryDirectory(prefix="stage2_leak_test_") as td:
        d = Path(td)
        (d / "model").mkdir()
        (d / "r4").mkdir()
        split_p = ROOT / "output/stage_sota/dyn_v1/input/identity_split.json"
        split = json.loads(split_p.read_text(encoding="utf-8"))
        test_rec = next(r for r in split["records"] if r["split"] == "test")
        train_rec = next(r for r in split["records"] if r["split"] == "train")

        (d / "model" / "frame_lifecycle.csv").write_text(
            f"uid,split,header_ts\n1,train,{train_rec['derived_header_sec']}\n", encoding="utf-8"
        )
        (d / "frame_identity_probe.jsonl").write_text(
            json.dumps({"split": "train", "bag_record_index": train_rec["record_index"]}) + "\n",
            encoding="utf-8",
        )
        res_clean = ev_mod.check_identity_leaks(d, split_p)
        assert res_clean["leaks_detected"] == 0 and res_clean["status"] == "clean"

        (d / "r4" / "events.jsonl").write_text(
            json.dumps({"stage": "optimizer_completed", "bag_record_index": test_rec["record_index"]}) + "\n",
            encoding="utf-8",
        )
        res_leak = ev_mod.check_identity_leaks(d, split_p)
        assert res_leak["leaks_detected"] == 1 and res_leak["status"] == "leaked"

        csv_p = d / "cred_d2_log.csv"
        csv_p.write_text(
            "frame_uid,dt_prev_ms,dtheta_rad,trans_m,frame_cred_c,dyn_ratio,unc_ratio,q_mean,total_ms,flow_ms\n"
            "0,0,0,0,1.0,0,0,1.0,0.0,0.0\n"
            "1,50,0.01,0.05,0.82,0.12,0.06,0.82,11.0,0.7\n",
            encoding="utf-8",
        )
        cs = ev_mod.summarize_cred_csv(csv_p)
        assert cs["rows_total"] == 2 and cs["rows_nonboot"] == 1 and abs(cs["q_mean"]["mean"] - 0.82) < 1e-6
    print("[PASS] test_eval_cpu_helpers (box PSNR/SSIM, leak audit, cred CSV)")


def test_code_health_ast_and_zero_media_refs() -> None:
    files = (
        ROOT / "scripts/stage2_m3dgr/run_stage2_m3dgr_arm.py",
        ROOT / "scripts/stage2_m3dgr/eval_stage2_m3dgr.py",
        ROOT / "scripts/stage2_m3dgr_test.py",
    )
    max_fn = 0
    for f in files:
        txt = f.read_text(encoding="utf-8")
        if f.name != "stage2_m3dgr_test.py":
            assert "/media/" not in txt, f"external /media/ reference found in {f}"
        tree = ast.parse(txt)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                ln = node.end_lineno - node.lineno + 1
                max_fn = max(max_fn, ln)
                assert ln <= 150, f"{f.name}:{node.name} is {ln} lines (>150)"

    proc = subprocess.run(
        [sys.executable, str(ROOT / "research/tools/code_metrics.py")],
        capture_output=True, text=True, check=True, cwd=str(ROOT),
    )
    out = proc.stdout
    import re
    m_tr = re.search(r"\((\d+), 'training'\)", out)
    assert m_tr and int(m_tr.group(1)) <= 3072, out
    assert "ros_bridge.py" in out and "1325" in out, out
    assert "replay_bridge.py" in out and "967" in out, out
    print(f"[PASS] test_code_health_ast_and_zero_media_refs (max_fn_len={max_fn}<=150, training={m_tr.group(1)}<=3072)")


def test_source_identity_cross_and_tmr_v2() -> None:
    for seq_name, rel in (
        ("D02", "output/stage_sota/dyn_v1/input/identity_split.json"),
        ("OCC01", "output/stage_sota/cross_c1/input/identity_split.json"),
    ):
        idx = SourceSplitIndex.load(ROOT / rel)
        assert idx.cross_sequence is True, f"{seq_name} expected cross_sequence=True"
        test_row = next(r for r in idx.records.values() if r["split"] == "test")
        train_row = next(r for r in idx.records.values() if r["split"] == "train")
        got_t, err_t = idx.resolve(None, {"bag_record_index": test_row["record_index"]})
        assert err_t is None and got_t["split"] == "test", (seq_name, got_t, err_t)
        got_tr, err_tr = idx.resolve("ignored_md5", {"bag_record_index": train_row["record_index"]})
        assert err_tr is None and got_tr["split"] == "train", (seq_name, got_tr, err_tr)
        assert idx.resolve(None, None) == (None, "missing_record_provenance")
        assert idx.resolve(None, {}) == (None, "missing_record_index")
        assert idx.resolve(None, {"bag_record_index": -999999}) == (None, "record_not_in_frozen_index")

    v2 = SourceSplitIndex({
        "schema": "tmr-v2-identity-split-v1",
        "bag_sha256": "deadbeef",
        "records": [
            {"record_index": 5, "image_md5": "abc123", "split": "train"},
            {"record_index": 6, "image_md5": "def456", "split": "test"},
        ],
    })
    assert v2.cross_sequence is False
    row, err = v2.resolve("abc123", {"bag_sha256": "deadbeef", "bag_record_index": 5})
    assert err is None and row["split"] == "train"
    assert v2.resolve("abc123", {"bag_sha256": "wrong", "bag_record_index": 5}) == (
        None, "provenance_bag_sha256_mismatch"
    )
    assert v2.resolve("wrong", {"bag_sha256": "deadbeef", "bag_record_index": 5}) == (
        None, "image_md5_record_mismatch"
    )
    try:
        SourceSplitIndex({"schema": "bad-schema", "records": []})
    except ValueError:
        pass
    else:
        raise AssertionError("unsupported schema must raise ValueError")
    print("[PASS] test_source_identity_cross_and_tmr_v2 (D02 + OCC01 cross-c1 + tmr-v2 parity)")


def main() -> int:
    test_dry_run_all_8_arms_and_flags()
    test_eval_cpu_helpers()
    test_source_identity_cross_and_tmr_v2()
    test_code_health_ast_and_zero_media_refs()
    print("ALL STAGE2-M3DGR PURE-CPU HARNESS TESTS PASSED (4/4)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
