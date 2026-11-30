#!/usr/bin/env python3
"""CPU regression gates for sparse pose depth and per-attempt logging."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import torch
from torch.nn.functional import smooth_l1_loss

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from utils.pose_refiner import PoseRefiner
from utils.slam_health import (
    finalize_traj_bridge,
    init_pose_and_traj_bridge,
    maybe_refine_camera_and_record,
)


TRACE_ENV = "SLAM_POSE_R3_TRACE"
DTYPE = torch.float64
HW = (4, 6)


def loss_inputs(surf_depth, lidar, alpha):
    rendered = torch.full((3, *HW), 0.3, dtype=DTYPE, requires_grad=True)
    gt = torch.ones_like(rendered)
    cred = torch.linspace(0.0, 1.2, alpha.numel(), dtype=DTYPE).reshape_as(alpha)
    w = torch.full((3,), 0.01, dtype=DTYPE, requires_grad=True)
    t = torch.full((3,), -0.02, dtype=DTYPE, requires_grad=True)
    package = {"render": rendered, "rend_alpha": alpha, "surf_depth": surf_depth}
    return package, gt, cred, lidar, w, t


def assert_same_losses_and_grads(first, second, params):
    for actual, expected in zip(first[:2], second[:2]):
        torch.testing.assert_close(actual, expected, rtol=0, atol=1e-12)
    assert first[2] == second[2]
    grad_first = torch.autograd.grad(first[0], params, allow_unused=True)
    grad_second = torch.autograd.grad(second[0], params, allow_unused=True)
    for actual, expected in zip(grad_first, grad_second):
        torch.testing.assert_close(actual, expected, rtol=0, atol=1e-12)


def camera(uid=41):
    cam = SimpleNamespace(
        frame_uid=uid,
        header_ts=1732437512.7434347 + (uid - 41) * 0.1,
        ts=9.0,
        R=np.eye(3),
        T=np.zeros(3),
        original_image=torch.zeros((3, *HW), dtype=DTYPE),
        lidar_depth=torch.full((1, *HW), float("inf"), dtype=DTYPE),
    )
    cam.lidar_depth.flatten()[:8] = 2.0

    def update_pose(rotation, translation):
        cam.R = rotation
        cam.T = translation

    cam.update_pose = update_pose
    return cam


def gaussians():
    return SimpleNamespace(
        get_xyz=torch.tensor([[0.0, 0.0, 2.0]], dtype=DTYPE),
        get_rotation=torch.tensor([[1.0, 0.0, 0.0, 0.0]], dtype=DTYPE),
        get_opacity=torch.ones((1, 1), dtype=DTYPE),
        get_scaling=torch.full((1, 2), 0.05, dtype=DTYPE),
        get_features=torch.zeros((1, 1, 3), dtype=DTYPE),
    )


def render(camera, proxy, pipe, bg):
    point = proxy.get_xyz[0]
    return {
        "render": (point[0] + 0.4).expand(3, *HW),
        "rend_alpha": torch.ones((1, *HW), dtype=DTYPE),
        "surf_depth": point[2].expand(1, *HW),
    }


def render_insufficient(camera, proxy, pipe, bg):
    package = render(camera, proxy, pipe, bg)
    package["rend_alpha"].zero_()
    return package


def render_error(camera, proxy, pipe, bg):
    raise RuntimeError("synthetic render failure")


def run_attempt(runtime, cam, iteration, render_fn=render):
    return maybe_refine_camera_and_record(
        runtime, cam, gaussians(), None, torch.zeros(3, dtype=DTYPE), render_fn, iteration
    )


class TestPoseDepth(unittest.TestCase):
    def test_sparse_gate_and_nonfinite_samples(self):
        refiner = PoseRefiner()
        for valid in (7, 8):
            with self.subTest(valid=valid):
                alpha = torch.ones((1, *HW), dtype=DTYPE)
                surface = torch.full_like(alpha, 2.0)
                lidar = torch.full_like(alpha, float("inf"))
                lidar.flatten()[:valid] = torch.linspace(1.8, 1.95, valid, dtype=DTYPE)
                lidar.flatten()[10:16] = torch.tensor(
                    [float("nan"), 2.3, 2.3, 2.3, 0.05, 80.0], dtype=DTYPE
                )
                surface.flatten()[11:13] = torch.tensor([float("nan"), float("inf")])
                alpha.flatten()[13] = 0.49
                surface.requires_grad_()
                lidar.requires_grad_()
                inputs = loss_inputs(surface, lidar, alpha)
                _, _, cred, _, w, t = inputs

                total, photo, n_visible = refiner._compute_loss(*inputs, 0.05, 0.1, 0.5)
                self.assertEqual(n_visible, 23)
                self.assertTrue(torch.isfinite(total))
                photo_and_prior = photo + 0.05 * (w.square().sum() + t.square().sum())
                if valid == 7:
                    torch.testing.assert_close(total, photo_and_prior, rtol=0, atol=0)
                    self.assertEqual(
                        torch.autograd.grad(total, (surface, lidar), allow_unused=True),
                        (None, None),
                    )
                    continue

                weights = cred.flatten()[:valid].clamp(min=refiner.cfg.cred_floor, max=1.0)
                residual = surface.flatten()[:valid] - lidar.flatten()[:valid]
                errors = smooth_l1_loss(
                    surface.flatten()[:valid], lidar.flatten()[:valid],
                    beta=refiner.cfg.huber_delta_m, reduction="none",
                )
                expected = photo_and_prior + 0.1 * torch.dot(weights, errors) / weights.sum()
                torch.testing.assert_close(total, expected, rtol=0, atol=1e-12)
                surface_grad, lidar_grad = torch.autograd.grad(total, (surface, lidar))
                self.assertTrue(torch.isfinite(surface_grad).all())
                self.assertTrue(torch.isfinite(lidar_grad).all())
                self.assertEqual(torch.count_nonzero(surface_grad.flatten()[valid:]).item(), 0)
                self.assertEqual(torch.count_nonzero(lidar_grad.flatten()[valid:]).item(), 0)
                expected_grad = 0.1 * weights / weights.sum() * (
                    residual / refiner.cfg.huber_delta_m
                ).clamp(-1.0, 1.0)
                torch.testing.assert_close(surface_grad.flatten()[:valid], expected_grad)
                torch.testing.assert_close(lidar_grad.flatten()[:valid], -expected_grad)

    def test_old_results_and_gradients_when_finite(self):
        from scripts.slam_pose_r3.run_arm import load_historical_loss

        refiner = PoseRefiner()
        historical = load_historical_loss()
        lidar = torch.linspace(1.8, 2.2, 24, dtype=DTYPE).reshape(1, *HW)
        for all_valid in (True, False):
            with self.subTest(all_valid=all_valid):
                alpha = torch.ones_like(lidar)
                depth = lidar.clone()
                surface = torch.full_like(lidar, 2.0, requires_grad=True)
                if not all_valid:
                    alpha.flatten()[8] = 0.49
                    depth.flatten()[12] = 80.0
                inputs = loss_inputs(surface, depth, alpha)
                package, _, _, _, w, t = inputs
                fixed = refiner._compute_loss(*inputs, 0.05, 0.1, 0.5)
                legacy = historical(refiner, *inputs, 0.05, 0.1, 0.5)
                assert_same_losses_and_grads(fixed, legacy, (surface, package["render"], w, t))

    def test_zero_depth_weight_and_missing_depth_match(self):
        from scripts.slam_pose_r3.run_arm import load_historical_loss

        refiner = PoseRefiner()
        historical = load_historical_loss()
        alpha = torch.ones((1, *HW), dtype=DTYPE)
        surface = torch.full_like(alpha, 2.0, requires_grad=True)
        lidar = torch.full_like(alpha, float("inf"))
        lidar.flatten()[:8] = 1.95
        for depth, depth_weight in ((lidar, 0.0), (None, 0.1)):
            with self.subTest(depth_weight=depth_weight):
                inputs = loss_inputs(surface, depth, alpha)
                package, _, _, _, w, t = inputs
                fixed = refiner._compute_loss(*inputs, 0.05, depth_weight, 0.5)
                legacy = historical(refiner, *inputs, 0.05, depth_weight, 0.5)
                assert_same_losses_and_grads(fixed, legacy, (surface, package["render"], w, t))

    def test_per_attempt_logging_in_both_arms(self):
        from scripts.slam_pose_r3.run_arm import load_historical_loss

        for loss_fn, fixed in ((load_historical_loss(), False), (PoseRefiner._compute_loss, True)):
            with self.subTest(fixed=fixed), tempfile.TemporaryDirectory() as tmp:
                trace = Path(tmp) / "pose_attempts.jsonl"
                trace.write_text("stale\n", encoding="utf-8")
                with patch.dict(os.environ, {TRACE_ENV: str(trace)}), patch.object(
                    PoseRefiner, "_compute_loss", loss_fn
                ):
                    args = SimpleNamespace(pose_refine_mode="window")
                    runtime = init_pose_and_traj_bridge(args, None)
                    self.addCleanup(runtime.pose_refine_trace.close)
                    cam = camera()
                    self.assertIsNone(run_attempt(runtime, cam, 199))
                    stats = run_attempt(runtime, cam, 200)
                    self.assertEqual(stats["accepted"], fixed)
                    self.assertEqual(stats["reject_reason"], None if fixed else "nonfinite_loss")
                    self.assertEqual(bool(np.any(cam.T)), fixed)
                    self.assertIsNone(run_attempt(runtime, cam, 249))
                    stats = run_attempt(runtime, cam, 250, render_insufficient)
                    self.assertEqual(stats["reject_reason"], "insufficient_valid_alpha")
                    self.assertIsNone(run_attempt(runtime, cam, 300, render_error))
                    # The guard can read exception rows before finalization.
                    rows = [json.loads(line) for line in trace.read_text().splitlines()]
                    self.assertEqual(rows[-1]["exception_type"], "RuntimeError")
                    self.assertEqual(rows[-1]["exception_message"], "synthetic render failure")
                    new_cam = camera(uid=42)
                    new_cam.lidar_depth.fill_(2.0)
                    self.assertTrue(run_attempt(runtime, new_cam, 301)["accepted"])

                summary = finalize_traj_bridge(runtime, tmp)
                self.assertIsNone(runtime.pose_refine_trace)
                rows = [json.loads(line) for line in trace.read_text().splitlines()]
                self.assertEqual(
                    [(r["uid"], r["source_ts"], r["iteration"], r["accepted"], r["reject_reason"])
                     for r in rows],
                    [(41, cam.header_ts, 200, fixed, None if fixed else "nonfinite_loss"),
                     (41, cam.header_ts, 250, False, "insufficient_valid_alpha"),
                     (41, cam.header_ts, 300, False, "refiner_error"),
                     (42, new_cam.header_ts, 301, True, None)],
                )
                self.assertEqual(summary["refine_attempts"], len(rows))
                self.assertEqual(summary["refine_accepted"], 1 + fixed)
                self.assertEqual(summary["refine_rejected"], 2 - fixed)
                self.assertEqual(summary["refine_errors"], 1)

    def test_logging_is_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            trace = Path(tmp) / "pose_attempts.jsonl"
            os.environ[TRACE_ENV] = str(trace)
            disabled_pose = init_pose_and_traj_bridge(SimpleNamespace(), None)
            self.assertIsNone(disabled_pose.pose_refine_trace)
            self.assertFalse(trace.exists())
            del os.environ[TRACE_ENV]
            runtime = init_pose_and_traj_bridge(SimpleNamespace(pose_refine_mode="window"), None)
            self.assertTrue(run_attempt(runtime, camera(), 200)["accepted"])
            self.assertIsNone(runtime.pose_refine_trace)
            self.assertFalse(trace.exists())

    def test_camera_update_error_is_logged_and_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "pose_attempts.jsonl"
            with patch.dict(os.environ, {TRACE_ENV: str(trace)}):
                runtime = init_pose_and_traj_bridge(SimpleNamespace(pose_refine_mode="window"), None)
            self.addCleanup(runtime.pose_refine_trace.close)
            cam = camera()
            with patch.object(cam, "update_pose", side_effect=ValueError("synthetic update failure")):
                with self.assertRaisesRegex(ValueError, "synthetic update failure"):
                    run_attempt(runtime, cam, 200)
            row = json.loads(trace.read_text())
            self.assertFalse(row["accepted"])
            self.assertEqual(row["reject_reason"], "pose_update_error")
            self.assertEqual(row["exception_type"], "ValueError")


if __name__ == "__main__":
    unittest.main(verbosity=2)
