#!/usr/bin/env python3
"""Pure-CPU verification suite for SEED-OXF-R1 (workcopy seeding, CLI parity, fail-closed eval)."""
from __future__ import annotations

import ast
import json
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.seed_oxf_r1.build_seed_oxf_workcopy import assemble_seed_oxf_workcopy  # noqa: E402
from scripts.seed_oxf_r1.eval_seed_oxf_r1 import (  # noqa: E402
    _check_eval_vram_files,
    _check_tls_valid,
    _verify_allowlisted_cloud_errs,
    audit_oxford_run_gates,
    check_zero_writeback,
    eval_oxford_forgetting_and_replay,
    main as eval_main,
    parse_oxford_throughput,
    verify_official_nvs_complete,
)
from scripts.seed_oxf_r1.run_seed_oxf_r1 import ARM_SCHEDULE, arm_name, build_arm_commands  # noqa: E402


def test_assembled_workcopy_pointcloud_seed_determinism() -> None:
    """Assemble isolated workcopy and verify real PointCloudProvider._sample_pointcloud repeats per seed."""
    with tempfile.TemporaryDirectory() as td:
        wc = Path(td) / "wc"
        assemble_seed_oxf_workcopy(wc)
        sys.path.insert(0, str(wc))
        try:
            import queue
            import threading
            import scene as wc_scene  # type: ignore

            rng_pts = np.random.default_rng(42)
            c1 = (rng_pts.uniform(-5, 5, (400, 3)).astype(np.float32),
                  rng_pts.uniform(0, 1, (400, 3)).astype(np.float32),
                  rng_pts.normal(size=(400, 3)).astype(np.float32))
            c2 = (rng_pts.uniform(-6, 6, (400, 3)).astype(np.float32),
                  rng_pts.uniform(0, 1, (400, 3)).astype(np.float32),
                  rng_pts.normal(size=(400, 3)).astype(np.float32))

            def _run_seed(sd: int):
                args = types.SimpleNamespace(seed=sd)
                prov = wc_scene.PointCloudProvider(queue.Queue(), types.SimpleNamespace(), threading.Lock(), lambda: 10.0, types.SimpleNamespace(), slam_args=args)
                orig_sample = prov._sample_pointcloud
                recorded_input_counts = []

                def _recording_sample(xyz, rgb, normals, extent):
                    recorded_input_counts.append(len(xyz))
                    return orig_sample(xyz, rgb, normals, extent)

                with patch.object(wc_scene.rospy, "loginfo_throttle", lambda *a, **kw: None), \
                     patch.object(prov, "_sample_pointcloud", side_effect=_recording_sample):
                    outs = [prov._sample_pointcloud(*cloud, 10.0)[0] for cloud in (c1, c2)]
                return outs[0], outs[1], recorded_input_counts

            s1_a1, s1_a2, cnt_a = _run_seed(1)
            s1_b1, s1_b2, cnt_b = _run_seed(1)
            s2_1, s2_2, cnt_c = _run_seed(2)
            assert cnt_a == [400, 400] and cnt_b == [400, 400] and cnt_c == [400, 400]
            assert np.array_equal(s1_a1, s1_b1) and np.array_equal(s1_a2, s1_b2)
            assert not np.array_equal(s1_a1, s2_1) or not np.array_equal(s1_a2, s2_2)
        finally:
            sys.path.pop(0)
            for mod_name in list(sys.modules):
                if mod_name == "scene" or mod_name.startswith("scene."):
                    sys.modules.pop(mod_name, None)


def test_runner_commands_symmetry_and_no_semantics() -> None:
    """Verify all 6 arms emit unique seeds, --pose_refine_mode off, equal env vars, and 0 semantics."""
    assert len(ARM_SCHEDULE) == 6
    for kind, seed in ARM_SCHEDULE:
        c = build_arm_commands(kind, seed, Path(f"/tmp/{arm_name(kind, seed)}"), "r", 500000 if kind == "bdg" else None)
        args = c["train_slam_args"]
        assert args.count("--seed") == 1 and args[args.index("--seed") + 1] == str(seed)
        assert args.count("--pose_refine_mode") == 1 and args[args.index("--pose_refine_mode") + 1] == "off"
        assert "--white_background" in args and ("--dens_g2_max_gaussians" in args) == (kind == "bdg")
        assert c["env_overrides"] == {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
                                      "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"}
        joined = " ".join(args).lower()
        assert not any(tok in joined for tok in ("yolo", "semantic", "hog", "lraspp"))


def test_fail_closed_eval_gates() -> None:
    """Test boundary, untimed probe, allowlisted cloud erratum, NVS-128, throughput, and zero-writeback."""
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        assert audit_oxford_run_gates(d)["status"] == "failed"
        (d / "governance").mkdir()
        (d / "model/tmr_r3/terminal").mkdir(parents=True)
        (d / "r4").mkdir()
        from scripts.slam_pose_r1.eval_oxf_pose_r1 import REPLAY_DIR, SPLIT_PATH

        (d / "governance/guard_status.json").write_text(json.dumps({
            "state": "child_exit", "post_hard_overrun_sec": 0.0, "watermark": {"status": "ok", "value": 360.0}}))
        (d / "governance/ready_runtime.json").write_text(json.dumps({
            "replay_dir": str(REPLAY_DIR), "release_speed": 1.0, "source_span_sec": 361.0,
            "ready_monotonic_ns": 1000, "ready_wall_sec": 100.0}))
        (d / "model/tmr_r3/terminal/manifest.json").write_text(json.dumps({
            "iteration": 100, "deadline_reached": True, "consumed_progress_max": 360.0, "bag_progress_sec": 360.1,
            "common_deadline_monotonic_ns": 419_000_001_000, "deadline_detected_monotonic_ns": 419_000_002_000}))
        (d / "frame_identity_probe.jsonl").write_text(
            json.dumps({"event": "start"}) + "\n"
            + json.dumps({"event": "frame", "recv_ts": 100.0}) + "\n"
            + json.dumps({"event": "drop", "recv_ts": 460.0}) + "\n"
        )
        assert audit_oxford_run_gates(d)["status"] == "clean"
        (d / "frame_identity_probe.jsonl").write_text(
            json.dumps({"event": "frame", "recv_ts": 100.0}) + "\n" + json.dumps({"event": "drop", "recv_ts": "NaN"}) + "\n"
        )
        assert audit_oxford_run_gates(d)["untimed_probe_events"] == 1

        # Narrow :cloud: shutdown allowlist vs broad/phantom/missing-deadline rejections
        (d / "r4/events.jsonl").write_text(
            json.dumps({"stage": "rgb_replayed", "occurrence_id": "abc:rgb:1", "monotonic_ns": 2000}) + "\n"
            + json.dumps({"stage": "optimizer_completed", "occurrence_id": "abc:rgb:1", "monotonic_ns": 3000}) + "\n"
            + json.dumps({"stage": "optimizer_completed", "occurrence_id": "abc:rgb:1b", "monotonic_ns": 359_000_000_000}) + "\n"
            + json.dumps({"stage": "optimizer_completed", "occurrence_id": "abc:rgb:2", "monotonic_ns": 360_000_001_000}) + "\n"
            + json.dumps({"stage": "optimizer_completed", "occurrence_id": "abc:rgb:3", "monotonic_ns": 419_000_001_000}) + "\n"
            + json.dumps({"stage": "cloud_replayed", "occurrence_id": "abc:cloud:2", "monotonic_ns": 420_000_000_000}) + "\n"
        )
        assert _verify_allowlisted_cloud_errs(["abc:cloud:2:unclosed_shutdown_drain"], d / "r4/events.jsonl", 419_000_001_000)
        assert not _verify_allowlisted_cloud_errs(["abc:cloud:2:unclosed_shutdown_drain"], d / "r4/events.jsonl", None)
        assert not _verify_allowlisted_cloud_errs(["abc:cloud:9:unclosed_shutdown_drain"], d / "r4/events.jsonl", 419_000_001_000)
        assert not _verify_allowlisted_cloud_errs(["abc:rgb:1:conflict"], d / "r4/events.jsonl", 419_000_001_000)
        assert not _verify_allowlisted_cloud_errs(["abc:cloud:99:identity_conflict"], d / "r4/events.jsonl", 419_000_001_000)

        # fps_log + exact [ready, ready+360s) & [ready, deadline) + missing ready_wall_sec + finalize VRAM fail-closed
        (d / "model/fps_log.csv").write_text("iteration,fps,points\n10,20.0,1000\n20,30.0,2000\n")
        thr = parse_oxford_throughput(d)
        assert thr["status"] == "ok" and thr["peak_N_from_fps"] == 2000
        assert thr["completed_updates_360s"] == 2 and abs(thr["updates_per_sec_360s"] - 2.0 / 360.0) < 1e-12
        assert thr["completed_updates_in_window"] == 3 and abs(thr["updates_per_sec"] - 3.0 / 419.0) < 1e-12
        (d / "terminal_checkpoint").mkdir()
        (d / "terminal_checkpoint/terminal_000100.pth").write_bytes(b"ckpt")
        (d / "governance/leak_watchdog_status.json").write_text(json.dumps({"status": "leaked", "leaks_detected": 1}))
        assert eval_main(["--run-dir", str(d), "--kind", "b0", "--seed", "1", "--workcopy", str(d), "--out-dir", str(d / "out_blk")]) == 3
        blk = json.loads((d / "out_blk/seed_oxf_r1_arm_summary.json").read_text(encoding="utf-8"))
        assert blk["status"] == "blocked_by_pre_audit"
        (d / "governance/leak_watchdog_status.json").write_text(json.dumps({"status": "clean", "leaks_detected": 0}))
        (d / "governance/ready_runtime.json").write_text(json.dumps({"replay_dir": str(REPLAY_DIR), "release_speed": 1.0, "source_span_sec": 361.0, "ready_monotonic_ns": 1000}))
        assert eval_main(["--run-dir", str(d), "--kind", "b0", "--seed", "1", "--workcopy", str(d), "--out-dir", str(d / "out_rw")]) == 3
        assert "ckpt_manifest_mismatch" in "".join(json.loads((d / "out_rw/seed_oxf_r1_arm_summary.json").read_text(encoding="utf-8"))["hard_stops"])
        (d / "governance/ready_runtime.json").write_text(json.dumps({"replay_dir": str(REPLAY_DIR), "release_speed": 1.0, "source_span_sec": 361.0, "ready_monotonic_ns": 1000, "ready_wall_sec": 100.0}))
        (d / "out_fin").mkdir()
        (d / "out_fin/seed_oxf_r1_arm_summary.json").write_text(json.dumps({"kind": "b0", "seed": 1, "checkpoint": str(d / "terminal_checkpoint/terminal_000100.pth"), "hard_stops": []}))
        assert eval_main(["--finalize-eval-vram", "--run-dir", str(d), "--kind", "b0", "--seed", "1", "--workcopy", str(d), "--out-dir", str(d / "out_fin")]) == 3
        fin_blk = json.loads((d / "out_fin/seed_oxf_r1_arm_summary.json").read_text(encoding="utf-8"))
        assert any(str(s).startswith("eval_torch_reserved=") for s in fin_blk["hard_stops"])
        assert any(str(s).startswith("eval_pid_vram=") for s in fin_blk["hard_stops"])
        (d / "eval_gpu_telemetry_summary.json").write_text(json.dumps({"sample_count": 70, "torch_cuda_peaks_mib": {"max_reserved_mib": 732.0}}))
        (d / "eval_pid_gpu_telemetry.json").write_text(json.dumps({"sample_count": 10, "per_pid_peak_vram_mib": 1062.0}))
        assert _check_eval_vram_files(d)[2] == []
        assert eval_main(["--finalize-eval-vram", "--run-dir", str(d), "--kind", "b0", "--seed", "1", "--workcopy", str(d), "--out-dir", str(d / "out_fin")]) == 0
        (d / "eval_gpu_telemetry_summary.json").write_text(json.dumps({"sample_count": 0, "torch_cuda_peaks_mib": {"max_reserved_mib": 732.0}}))
        assert any(str(s).startswith("eval_torch_reserved=") for s in _check_eval_vram_files(d)[2])
        (d / "eval_gpu_telemetry_summary.json").write_text(json.dumps({"sample_count": 70, "torch_cuda_peaks_mib": {"max_reserved_mib": 7000.0}}))
        assert any(str(s).startswith("eval_torch_reserved=") for s in _check_eval_vram_files(d)[2])
        (d / "eval_gpu_telemetry_summary.json").write_text(json.dumps({"sample_count": 70, "torch_cuda_peaks_mib": {"max_reserved_mib": 732.0}}))
        (d / "eval_pid_gpu_telemetry.json").write_text(json.dumps({"sample_count": 0, "per_pid_peak_vram_mib": 1062.0}))
        assert any(str(s).startswith("eval_pid_vram=") for s in _check_eval_vram_files(d)[2])
        (d / "eval_pid_gpu_telemetry.json").write_text(json.dumps({"sample_count": 10, "per_pid_peak_vram_mib": 7000.0}))
        assert any(str(s).startswith("eval_pid_vram=") for s in _check_eval_vram_files(d)[2])
        assert not _check_tls_valid({"all_cameras_verified": True, "metrics": {"empty": False, "accuracy_m": 0.2, "completeness_m": 0.7, "chamfer_mean_m": 0.4, "f1@0.05": 0.2, "f1@0.10": 0.4}})
        assert eval_oxford_forgetting_and_replay(d, d, d / "x.pth", d, True, d)["status"] == "not_measured"
        (d / "model/trajectory_raw_odom.tum").write_text("1.0 0 0 0 0 0 0 1\n")
        (d / "model/trajectory_refined.tum").write_text("1.0 0 0 0 0 0 0 1\n")
        assert check_zero_writeback(d)
        (d / "model/trajectory_refined.tum").write_text("1.0 0.1 0 0 0 0 0 1\n")
        assert not check_zero_writeback(d)
        sp = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))
        csv_lines = ["uid,split,psnr_db,strict_ssim_full_window,lpips_vgg"]
        for u in sp["in"]:
            csv_lines.append(f"{u},in,17.0,0.6,0.5")
        for u in sp["out"]:
            csv_lines.append(f"{u},out,18.0,0.6,0.5")
        (d / "per_image.csv").write_text("\n".join(csv_lines) + "\n")
        assert verify_official_nvs_complete(d / "per_image.csv")["ok"]
        (d / "per_image.csv").write_text("\n".join(csv_lines[:-1]) + "\n")
        assert not verify_official_nvs_complete(d / "per_image.csv")["ok"]


def test_ast_function_length_budget() -> None:
    for p in sorted((ROOT / "scripts/seed_oxf_r1").glob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        mx = max((n.end_lineno - n.lineno + 1 for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)), default=0)
        assert mx <= 120, f"{p.name} max fn lines {mx} > 120"


def main() -> int:
    test_ast_function_length_budget()
    test_assembled_workcopy_pointcloud_seed_determinism()
    test_runner_commands_symmetry_and_no_semantics()
    test_fail_closed_eval_gates()
    print("ALL_SEED_OXF_R1_CPU_TESTS_PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
