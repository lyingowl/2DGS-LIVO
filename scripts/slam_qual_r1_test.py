#!/usr/bin/env python3
"""Pure-CPU unit tests for SLAM-QUAL-R1 fixes and workcopy assembly."""
from __future__ import annotations

import ast
import csv
import json
import py_compile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import torch

ROOT = Path(__file__).resolve().parents[1]
import sys
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1.build_oxf_pose_workcopy import assemble_oxf_pose_workcopy
from scripts.slam_pose_r1 import eval_oxf_pose_r1 as oxford_eval
from scripts.slam_pose_r1.eval_oxf_pose_r1 import _parse_fps
from scripts.slam_qual_r1.run_slam_qual_r1 import build_qual_arm_commands
from utils.loss_utils import ssim
from utils.slam_health import weighted_ssim_loss


class SlamQualR1Tests(unittest.TestCase):
    def test_weighted_ssim_loss_uniform_and_zero_interior_grad(self) -> None:
        torch.manual_seed(0)
        gt = torch.rand(3, 48, 48, dtype=torch.float32)
        pred = torch.rand(3, 48, 48, dtype=torch.float32, requires_grad=True)

        w_ones = torch.ones(1, 48, 48, dtype=torch.float32)
        loss_w = weighted_ssim_loss(pred, gt, w_ones)
        loss_ref = (1.0 - ssim(pred, gt)).clamp(0.0, 2.0)
        self.assertAlmostEqual(float(loss_w.item()), float(loss_ref.item()), places=5)

        w_mask = torch.ones(1, 48, 48, dtype=torch.float32)
        w_mask[:, 8:40, 8:40] = 0.0
        pred2 = pred.detach().clone().requires_grad_(True)
        loss_masked = weighted_ssim_loss(pred2, gt, w_mask, window_size=11)
        loss_masked.backward()
        # Every zero-weight pixel (including boundary) must have strictly zero gradient
        zero_box_grad = pred2.grad[:, 8:40, 8:40].abs().max().item()
        self.assertEqual(zero_box_grad, 0.0)

        # Batched uniform shared-mask parity against 1 - ssim
        pred_b = torch.rand(2, 3, 48, 48, dtype=torch.float32)
        gt_b = torch.rand(2, 3, 48, 48, dtype=torch.float32)
        loss_b = weighted_ssim_loss(pred_b, gt_b, w_ones)
        loss_b_ref = (1.0 - ssim(pred_b, gt_b)).clamp(0.0, 2.0)
        self.assertAlmostEqual(float(loss_b.item()), float(loss_b_ref.item()), places=5)

        with self.assertRaises(ValueError):
            weighted_ssim_loss(pred, gt, w_ones, window_size=10)

    def test_sh_degree_step_custom_interval(self) -> None:
        src = (ROOT / "train_slam.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        fn_node = next(
            n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_sh_degree_step"
        )
        ns: dict = {}
        exec(compile(ast.Module(body=[fn_node], type_ignores=[]), "<ast>", "exec"), ns)

        class _DummyStop:
            enabled = False

        class _DummyG:
            def __init__(self) -> None:
                self.calls = 0

            def oneupSHdegree(self) -> None:
                self.calls += 1

        g = _DummyG()
        fn = ns["_sh_degree_step"]
        fn(_DummyStop(), None, g, 400, interval=400)
        fn(_DummyStop(), None, g, 500, interval=400)
        fn(_DummyStop(), None, g, 800, interval=400)
        self.assertEqual(g.calls, 2)
        g2 = _DummyG()
        fn(_DummyStop(), None, g2, 400)
        fn(_DummyStop(), None, g2, 1000)
        self.assertEqual(g2.calls, 1)

    def test_parse_fps_handles_fps_column(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "model" / "fps_log.csv"
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=["elapsed_sec", "iteration", "fps", "num_gaussians"])
                w.writeheader()
                w.writerow({"elapsed_sec": "5.0", "iteration": "100", "fps": "18.5", "num_gaussians": "50000"})
                w.writerow({"elapsed_sec": "10.0", "iteration": "200", "fps": "20.5", "num_gaussians": "55000"})
            out = _parse_fps(Path(tmp))
            self.assertEqual(out["status"], "ok")
            self.assertAlmostEqual(out["median_iter_s"], 19.5, places=4)
            self.assertEqual(out["last_N"], 55000)

    def test_eval_stage2_m3dgr_passes_intrinsics(self) -> None:
        src = (ROOT / "scripts" / "stage2_m3dgr" / "eval_stage2_m3dgr.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for name in ("_eval_fixed40_and_forgetting", "_eval_forgetting_from_bag"):
            cam_calls = [
                c for c in ast.walk(funcs[name])
                if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "Camera"
            ]
            self.assertTrue(cam_calls, f"no Camera call found in {name}")
            self.assertTrue(
                any(kw.arg == "intrinsics" for c in cam_calls for kw in c.keywords),
                f"{name} Camera() must pass intrinsics",
            )

    def test_requested_tls_uses_rendered_admitted_depth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            out = run / "eval"
            depth = out / "nvs_and_depth" / "admitted_depth"
            depth.mkdir(parents=True)
            (run / "terminal_checkpoint").mkdir()
            (run / "terminal_checkpoint" / "terminal_1.pth").touch()
            (run / "governance").mkdir()
            (run / "governance" / "leak_watchdog_status.json").write_text(
                '{"status":"clean","leaks_detected":0}'
            )

            def stand_in_for_subprocess(cmd):
                if cmd[1] == str(oxford_eval.EVAL_GEO_PY):
                    self.assertEqual(Path(cmd[cmd.index("--depth-dir") + 1]), depth)
                    tls_dir = Path(cmd[cmd.index("--out") + 1])
                    tls_dir.mkdir()
                    (tls_dir / "geometry_metrics.json").write_text('{"status":"measured"}')

            args = ["--run-dir", tmp, "--out-dir", str(out), "--arm", "oxf_qual_b0",
                    "--workcopy", tmp, "--run-tls"]
            with patch.object(oxford_eval, "_resolve_oxford_roster", return_value=(out / "roster.json", None)), \
                 patch.object(oxford_eval, "_run", side_effect=stand_in_for_subprocess):
                self.assertEqual(oxford_eval.main(args), 0)
            summary = json.loads((out / "oxf_pose_r1_summary.json").read_text())
            self.assertEqual(summary["tls_360s"], {"status": "measured"})

    def test_workcopy_build_and_runner_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wc = Path(tmp) / "wc"
            res = assemble_oxf_pose_workcopy(wc)
            self.assertEqual(res["status"], "ok")
            py_compile.compile(str(wc / "train_slam.py"), doraise=True)
            py_compile.compile(str(wc / "scene" / "gaussian_model.py"), doraise=True)
            wc_ts = (wc / "train_slam.py").read_text(encoding="utf-8")
            self.assertIn("--sh_upgrade_interval", wc_ts)
            self.assertIn("--cred_d2_ssim_weight", wc_ts)
            self.assertIn("--slam_extend_init_opacity", wc_ts)

        cmds = build_qual_arm_commands("d02_qual_bdg_pose", Path("/tmp/qual_wd"), "qual_r1_test", max_gaussians=180000)
        argv = cmds["train_slam_args"]
        for req in ("--sh_upgrade_interval", "--cred_d2_ssim_weight", "--slam_extend_init_opacity"):
            self.assertIn(req, argv)


if __name__ == "__main__":
    unittest.main(verbosity=2)
