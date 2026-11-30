#!/usr/bin/env python3
"""Pure-CPU verification gate for SLAM-POSE-R1 (`0` CUDA, `0` ROS master).

Verifies:
  1. `Camera.update_pose` on CPU recomputes `world_view_transform`, `full_proj_transform`, `camera_center`.
  2. `utils/slam_health.py` (`clamp_birth_scales`, `apply_scale_clamp` selective Adam `exp_avg` zeroing,
     `drain_latest_clouds`, and `init_pose_and_traj_bridge` -> `maybe_refine_camera_and_record` -> `finalize_traj_bridge`).
  3. `eval_stage2_m3dgr.eval_localization_tum` on real `D02_FE_first.tum` vs `D02_GT.tum` + `eval_oxf_pose_r1` BGR->RGB scoring.
  4. All 6 `SLAM-POSE-R1` arms dry-run cleanly (`d02_fix_{b0,pose_b0,bdg,bdg_pose}`, `oxf_fix_{b0,bdg_pose}`),
     Oxford workcopy assembles cleanly, every CLI flag exists in root `train_slam.py` & assembled Oxford `train_slam.py`,
     0 legacy YOLO/mask flags, 0 `/media/` refs.
  5. `code_metrics.py` passes (`training() <= 3072`, 271 pose-baseline flags plus declared later options,
     all 15 pose flags tagged `[SLAM-POSE-R1, experimental]`,
     `ros_bridge=1325`, `replay_bridge=967`), AST `max_fn_len <= 150` across all new modules/scripts.
"""
from __future__ import annotations

import ast
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Set

import numpy as np

os.environ["CUDA_VISIBLE_DEVICES"] = ""

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1 import build_oxf_pose_workcopy as oxf_wc  # noqa: E402
from scripts.slam_pose_r1 import eval_oxf_pose_r1 as oxf_ev  # noqa: E402
from scripts.slam_pose_r1 import run_slam_pose_r1 as runner  # noqa: E402
from scripts.stage2_m3dgr import eval_stage2_m3dgr as m3_ev  # noqa: E402
from utils.slam_health import (  # noqa: E402
    apply_scale_clamp,
    clamp_birth_scales,
    drain_latest_clouds,
    finalize_traj_bridge,
    init_pose_and_traj_bridge,
    record_raw_cameras,
)

FORBIDDEN_FLAGS = (
    "--dyn_v1_online_detector",
    "--dynamic_mask_from_depth",
    "--dynamic_mask_from_residual",
    "--gs_a3_scale_clamp",
    "--gs_a3_mask_enabled",
    "--gs_a5_latest_enabled",
    "--gs_a6_arm",
)


def _known_flags(train_py: Path) -> Set[str]:
    known: Set[str] = {"-s", "-m", "--source_path", "--model_path"}
    for p in (train_py, ROOT / "arguments" / "__init__.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument":
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith("-"):
                        known.add(arg.value)
        if p.name == "__init__.py":
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    for tgt in node.targets:
                        if isinstance(tgt, ast.Attribute) and isinstance(tgt.value, ast.Name) and tgt.value.id == "self":
                            known.add("--" + tgt.attr.lstrip("_"))
    return known


def test_camera_update_pose_and_slam_health() -> None:
    import importlib.util
    import torch
    from utils.graphics_utils import getProjectionMatrix, getWorld2View2

    spec = importlib.util.spec_from_file_location("scene_cameras_cpu", str(ROOT / "scene" / "cameras.py"))
    cam_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cam_mod)
    Camera = cam_mod.Camera

    # Construct a CPU camera bypassing .cuda() in __init__ to verify update_pose math on pure CPU
    cam = Camera.__new__(Camera)
    torch.nn.Module.__init__(cam)
    cam.R = np.eye(3, dtype=np.float64)
    cam.T = np.zeros(3, dtype=np.float64)
    cam.trans = np.zeros(3, dtype=np.float64)
    cam.scale = 1.0
    cam.world_view_transform = torch.tensor(getWorld2View2(cam.R, cam.T)).transpose(0, 1)
    cam.projection_matrix = getProjectionMatrix(0.01, 100.0, 1.0, 1.0).transpose(0, 1)
    cam.full_proj_transform = (cam.world_view_transform.unsqueeze(0).bmm(cam.projection_matrix.unsqueeze(0))).squeeze(0)
    cam.camera_center = cam.world_view_transform.inverse()[3, :3]

    R_new = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    T_new = np.array([1.0, -2.0, 0.5], dtype=np.float64)
    cam.update_pose(R_new, T_new)
    expected_c = -(R_new @ T_new)
    assert np.allclose(cam.camera_center.numpy(), expected_c, atol=1e-5), (cam.camera_center, expected_c)
    assert cam.world_view_transform.device.type == "cpu"

    # Scale clamp + Adam exp_avg invariant
    s = torch.tensor([[-2.5, 0.4], [0.9, -1.8]])
    sc = clamp_birth_scales(s, 0.25)
    assert torch.all(sc <= math.log(0.25) + 1e-6) and abs(sc[0, 0].item() + 2.5) < 1e-6

    g = SimpleNamespace()
    g._scaling = torch.nn.Parameter(torch.tensor([[-2.0, 0.0], [1.0, -1.5]]))
    g.optimizer = torch.optim.Adam([g._scaling], lr=0.01)
    (g._scaling ** 2).sum().backward()
    g.optimizer.step()
    with torch.no_grad():
        g._scaling.data[0, 1] = 0.2
        g._scaling.data[1, 0] = 0.4
    m0 = g.optimizer.state[g._scaling]["exp_avg"].clone()
    sq0 = g.optimizer.state[g._scaling]["exp_avg_sq"].clone()
    assert apply_scale_clamp(g, max_scale_m=0.25, zero_clamped_exp_avg=True) == 2
    assert torch.equal(sq0, g.optimizer.state[g._scaling]["exp_avg_sq"])
    assert g.optimizer.state[g._scaling]["exp_avg"][0, 1].item() == 0.0
    assert g.optimizer.state[g._scaling]["exp_avg"][0, 0].item() == m0[0, 0].item()

    # Drain latest clouds
    q = queue.Queue()
    for i in range(1, 20):
        q.put(i)
    kept, dropped = drain_latest_clouds(q, max_take=4, first_item=0)
    assert kept == [16, 17, 18, 19] and dropped == 16 and q.empty()

    # SlamPoseRuntime lifecycle + TUM export
    with tempfile.TemporaryDirectory(prefix="slam_health_test_") as td:
        args = SimpleNamespace(slam_scale_clamp=True, slam_scale_clamp_max_m=0.25, pose_refine_mode="off",
                               traj_bridge_enabled=True, traj_bridge_ros_pub=False)
        rt = init_pose_and_traj_bridge(args, np.eye(4), pose_chain="lidar_legacy", gaussians=g)
        cam.uid = 1
        cam.header_ts = 100.0
        assert record_raw_cameras(rt, [cam]) == 1
        summary = finalize_traj_bridge(rt, td, all_cameras=[cam])
        assert summary is not None and (Path(td) / "trajectory_raw_odom.tum").is_file()
        assert (Path(td) / "slam_health_summary.json").is_file()
    print("[PASS] test_camera_update_pose_and_slam_health")


def test_eval_localization_and_oxford_bgr() -> None:
    fe = ROOT / "output/stage_sota/dyn_v1/ate/D02_FE_first.tum"
    gt = ROOT / "output/stage_sota/dyn_v1/ate/D02_GT.tum"
    with tempfile.TemporaryDirectory(prefix="slam_loc_test_") as td:
        m = Path(td) / "model"
        m.mkdir()
        shutil.copy2(fe, m / "trajectory_raw_odom.tum")
        shutil.copy2(fe, m / "trajectory_refined.tum")
        loc = m3_ev.eval_localization_tum(Path(td), gt)
        assert loc["raw_odom"]["matches"] > 2000
        assert abs(loc["raw_odom"]["ate_trans_m"]["rmse"] - 0.130565) < 1e-3

    # Verify BGR->RGB flip in Oxford raw_virtual scorer
    rgb = np.zeros((16, 16, 3), dtype=np.uint8)
    rgb[:, :, 0] = 200  # pure red in RGB
    bgr = np.zeros((16, 16, 3), dtype=np.uint8)
    bgr[:, :, 2] = 200  # same red in OpenCV BGR
    res = oxf_ev.score_raw_virtual_rgb_arrays(rgb, bgr)
    assert res["psnr_db"] == float("inf") and res["l1"] == 0.0

    # Verify Oxford paths, manifest keyframe indexing (type/source_uid), watchdog status, and b1-grad-roster CLI
    assert oxf_ev.TLS_CLOUD.is_file() and oxf_ev.ROI_360.is_file() and oxf_ev.META_360.is_file()
    assert oxf_ev.SPLIT_PATH.is_file() and oxf_ev.OFFICIAL_128.is_file() and oxf_ev.GT_TUM.is_file()
    kf_idx = oxf_ev.index_replay_keyframes(oxf_ev.REPLAY_DIR)
    assert len(kf_idx) > 1000, f"expected >1000 indexed Oxford keyframes, got {len(kf_idx)}"
    rcmd = oxf_ev._build_b1_grad_roster_cmd("python3", Path("/tmp/r"), Path("/tmp/o.json"))
    for req in ("b1-grad-roster", "--r4-events", "--replay-dir", "--out", "--split", "--checkpoint"):
        assert req in rcmd, f"missing {req} in b1-grad-roster cmd: {rcmd}"
    assert "--events" not in rcmd and "--manifest" not in rcmd
    print(f"[PASS] test_eval_localization_and_oxford_bgr (indexed {len(kf_idx)} Oxford KFs + TLS paths + CLI verified)")


def test_dry_run_all_6_arms_and_oxf_workcopy() -> None:
    root_flags = _known_flags(ROOT / "train_slam.py")
    expected = ("d02_fix_b0", "d02_fix_pose_b0", "d02_fix_bdg", "d02_fix_bdg_pose", "oxf_fix_b0", "oxf_fix_bdg_pose")
    assert set(runner.SLAM_POSE_ARMS.keys()) == set(expected)

    with tempfile.TemporaryDirectory(prefix="slam_pose_r1_test_") as td:
        tmp = Path(td)
        wc_dir = tmp / "oxf_wc"
        oxf_wc.assemble_oxf_pose_workcopy(wc_dir)
        subprocess.run([sys.executable, "-m", "py_compile",
                        str(wc_dir / "train_slam.py"), str(wc_dir / "scene/__init__.py"),
                        str(wc_dir / "scene/gaussian_model.py"), str(wc_dir / "scene/cameras.py")], check=True)
        oxf_flags = _known_flags(wc_dir / "train_slam.py")

        for arm in expected:
            out_dir = tmp / arm
            extra = ["--max-gaussians", "70000"] if runner.SLAM_POSE_ARMS[arm]["bdg"] else []
            rc = runner.main(["--arm", arm, "--dest-dir", str(out_dir), "--dry-run", *extra])
            assert rc == 0, f"dry-run failed for {arm}"
            cmds = json.loads((out_dir / "commands.json").read_text(encoding="utf-8"))
            t_args = cmds["train_slam_args"]
            known = root_flags if cmds["domain"] == "d02" else oxf_flags
            for bad in FORBIDDEN_FLAGS:
                assert bad not in t_args, f"forbidden legacy flag {bad} in {arm}"
            for tok in t_args:
                if tok.startswith("--"):
                    assert tok in known, f"unknown flag {tok} in {arm} ({cmds['domain']})"
            assert "--slam_scale_clamp" in t_args and "--traj_bridge_enabled" in t_args
            if cmds["domain"] == "d02":
                pub = cmds["publisher"]
                for req in ("--manifest", "--bag-sha256", "--deadline-offset-sec", "--ready-timeout", "--subscriber-timeout"):
                    assert req in pub, f"missing {req} in pf1_handshake cmd for {arm}"
                assert "--release-plan" not in pub and "--deadline-offset" not in pub
                assert "--tmr_handshake_run_id" in t_args, f"missing --tmr_handshake_run_id in {arm}"
            if cmds["domain"] == "oxf":
                assert "--white_background" in t_args
                tr = cmds["train"]
                for req in ("--split-manifest", "--poll-sec", "--status-path"):
                    assert req in tr, f"missing {req} in Oxford watchdog cmd for {arm}"
            if runner.SLAM_POSE_ARMS[arm]["bdg"]:
                assert "--cred_d2_raw_cadence" in t_args and cmds["env_overrides"] == {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
            if runner.SLAM_POSE_ARMS[arm]["pose"]:
                assert "--pose_refine_mode" in t_args

        assert not runner.preflight_arm("d02_fix_bdg", max_gaussians=None, dry_run=False)["ok"]
        assert not runner.preflight_arm("oxf_fix_bdg_pose", max_gaussians=None, dry_run=False)["ok"]
    print("[PASS] test_dry_run_all_6_arms_and_oxf_workcopy (6/6 arms + Oxford workcopy verified)")


def test_code_health_ast_and_flag_tags() -> None:
    files = (
        ROOT / "utils/slam_health.py",
        ROOT / "scripts/slam_pose_r1/build_oxf_pose_workcopy.py",
        ROOT / "scripts/slam_pose_r1/eval_oxf_pose_r1.py",
        ROOT / "scripts/slam_pose_r1/run_slam_pose_r1.py",
        ROOT / "scripts/stage2_m3dgr/eval_stage2_m3dgr.py",
        ROOT / "scripts/slam_pose_r1_test.py",
    )
    max_fn = 0
    for f in files:
        txt = f.read_text(encoding="utf-8")
        if f.name != "slam_pose_r1_test.py":
            assert "/media/" not in txt, f"/media/ ref found in {f}"
        tree = ast.parse(txt)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                ln = node.end_lineno - node.lineno + 1
                max_fn = max(max_fn, ln)
                assert ln <= 150, f"{f.name}:{node.name} is {ln} lines (>150)"

    ts_src = (ROOT / "train_slam.py").read_text(encoding="utf-8")
    assert ts_src.count("[SLAM-POSE-R1, experimental]") == 15, "expected 15 tagged [SLAM-POSE-R1, experimental] flags"

    proc = subprocess.run([sys.executable, str(ROOT / "research/tools/code_metrics.py"), "--json"],
                          capture_output=True, text=True, check=True, cwd=str(ROOT))
    core = json.loads(proc.stdout)["core"]
    train = core["train_slam.py"]
    # SLAM-QUAL-R1 adds three tagged options to the 271-option pose baseline.
    assert ts_src.count("[SLAM-QUAL-R1, experimental]") == 3
    edge_flags = [
        node for node in ast.walk(ast.parse(ts_src)) if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument"
        and any(kw.arg == "help" and isinstance(kw.value, ast.Constant)
                and "[EDGE-MAP-R1, experimental]" in kw.value.value for kw in node.keywords)
    ]
    assert len(edge_flags) == 1 and edge_flags[0].args[0].value == "--credible_edge_l1"
    assert ts_src.count("[SLAM-TIMING-R1, experimental]") == 1
    assert ts_src.count("[CLOUD-BATCH-R1, experimental]") == 1
    assert train["add_argument"] == 271 + 3 + 1 + 1 + 1, train
    assert core["ros_bridge.py"]["lines"] == 1325, core["ros_bridge.py"]
    assert core["replay_bridge.py"]["lines"] == 967, core["replay_bridge.py"]
    training_lines = next(lines for lines, name in train["longest_funcs"] if name == "training")
    assert training_lines <= 3072, train
    print(f"[PASS] test_code_health_ast_and_flag_tags (training={training_lines}<=3072, "
          f"flags={train['add_argument']}, max_fn={max_fn}<=150)")


def main() -> int:
    test_camera_update_pose_and_slam_health()
    test_eval_localization_and_oxford_bgr()
    test_dry_run_all_6_arms_and_oxf_workcopy()
    test_code_health_ast_and_flag_tags()
    print("ALL SLAM-POSE-R1 PURE-CPU GATES PASSED (4/4)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
