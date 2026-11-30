#!/usr/bin/env python3
"""Pure-CPU verification gate (5/5) for SLAM-POSE-R1 Wave 1B modules.

Checks:
  1. `se3_exp` SO(3) orthonormality + autograd vs central finite-diff gradients (< 1e-4).
  2. Synthetic differentiable pose refinement convergence (< 1 mm recovery) and
     credibility-gated robustness against dynamic outlier patches.
  3. `w2c_to_world_body` exact round-trip inverse of `ros_bridge.compose_w2c`
     for both `lidar_legacy` and `imu_fastlivo` (< 1e-6).
  4. `TrajectoryBridge` TUM export + `evaluate_trajectory` parity vs frozen
     `output/stage_sota/dyn_v1/ate/D02_FE_first.tum` & `D02_GT.tum` &
     `ape_summary.json` (`|ours - evo| < 1e-3 m`).
  5. AST check: every function in `utils/{pose_refiner,traj_bridge,traj_eval}.py`
     has `<= 150` lines, and `utils/traj_eval.py` has 0 torch/CUDA/ROS imports.
"""
from __future__ import annotations

import ast
import json
import math
import os
import sys
import tempfile
from types import SimpleNamespace
from typing import Any, Dict

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import numpy as np
import torch

from utils.pose_refiner import (
    PoseRefiner,
    PoseRefinerConfig,
    quat_mul,
    rotmat_to_quat,
    se3_exp,
    transform_gaussians_for_camera_delta,
)
from utils.traj_bridge import TrajectoryBridge, w2c_to_world_body
from utils.traj_eval import evaluate_trajectory, load_tum


def _compose_w2c_ref(
    T_lidar_camera: np.ndarray,
    T_world_body: np.ndarray,
    pose_chain: str = "lidar_legacy",
    T_imu_lidar: np.ndarray | None = None,
) -> np.ndarray:
    """Exact copy of `ros_bridge.compose_w2c` (also cross-checked by AST/import)."""
    if pose_chain == "lidar_legacy":
        return T_lidar_camera @ np.linalg.inv(T_world_body)
    if pose_chain == "imu_fastlivo":
        assert T_imu_lidar is not None
        return T_lidar_camera @ np.linalg.inv(T_imu_lidar) @ np.linalg.inv(T_world_body)
    raise ValueError(pose_chain)


def _load_ros_bridge_compose_w2c():
    """Import `ros_bridge.compose_w2c` if rospy is present, else load its exact def."""
    try:
        import ros_bridge
        return ros_bridge.compose_w2c
    except Exception:
        src_path = os.path.join(REPO_ROOT, "ros_bridge.py")
        with open(src_path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=src_path)
        fn_node = next(
            n for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "compose_w2c"
        )
        mod = ast.Module(body=[fn_node], type_ignores=[])
        ns: Dict[str, Any] = {"np": np}
        exec(compile(mod, src_path, "exec"), ns)
        return ns["compose_w2c"]


def _quat_to_rotmat_torch(q: torch.Tensor) -> torch.Tensor:
    q = q / q.norm(dim=-1, keepdim=True)
    w, x, y, z = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    r00 = 1 - 2 * (y * y + z * z)
    r01 = 2 * (x * y - w * z)
    r02 = 2 * (x * z + w * y)
    r10 = 2 * (x * y + w * z)
    r11 = 1 - 2 * (x * x + z * z)
    r12 = 2 * (y * z - w * x)
    r20 = 2 * (x * z - w * y)
    r21 = 2 * (y * z + w * x)
    r22 = 1 - 2 * (x * x + y * y)
    return torch.stack(
        (
            torch.stack((r00, r01, r02), dim=-1),
            torch.stack((r10, r11, r12), dim=-1),
            torch.stack((r20, r21, r22), dim=-1),
        ),
        dim=-2,
    )


def test_1_se3_exp_and_autograd() -> None:
    rng = np.random.default_rng(42)
    test_xis = [
        np.zeros(6, dtype=np.float64),
        np.array([1e-7, -2e-7, 3e-7, 0.05, -0.02, 0.01], dtype=np.float64),
        np.array([0.08, -0.05, 0.12, 0.15, -0.08, 0.04], dtype=np.float64),
        np.array([1.2, -0.7, 0.9, -0.3, 0.4, 0.2], dtype=np.float64),
        rng.normal(0.0, 0.4, size=6),
    ]
    W_R = torch.tensor([[0.7, -0.3, 0.5], [0.2, 0.9, -0.4], [-0.6, 0.1, 0.8]], dtype=torch.float64)
    W_t = torch.tensor([0.4, -0.8, 0.6], dtype=torch.float64)
    eps = 1e-6

    max_ortho_err = 0.0
    max_det_err = 0.0
    max_grad_err = 0.0

    for xi_np in test_xis:
        xi = torch.tensor(xi_np, dtype=torch.float64, requires_grad=True)
        dR, dt = se3_exp(xi)
        ortho_err = float((dR @ dR.T - torch.eye(3, dtype=torch.float64)).abs().max().item())
        det_err = abs(float(torch.det(dR).item()) - 1.0)
        max_ortho_err = max(max_ortho_err, ortho_err)
        max_det_err = max(max_det_err, det_err)
        assert ortho_err < 1e-12, f"orthonormality failed: {ortho_err}"
        assert det_err < 1e-12, f"det != +1: {det_err}"

        val = (dR * W_R).sum() + (dt * W_t).sum()
        val.backward()
        grad_auto = xi.grad.detach().numpy()
        assert np.all(np.isfinite(grad_auto)), f"non-finite grad at {xi_np}"

        grad_fd = np.zeros(6, dtype=np.float64)
        for k in range(6):
            e = np.zeros(6, dtype=np.float64)
            e[k] = eps
            dRp, dtp = se3_exp(torch.tensor(xi_np + e, dtype=torch.float64))
            dRm, dtm = se3_exp(torch.tensor(xi_np - e, dtype=torch.float64))
            fp = float(((dRp * W_R).sum() + (dtp * W_t).sum()).item())
            fm = float(((dRm * W_R).sum() + (dtm * W_t).sum()).item())
            grad_fd[k] = (fp - fm) / (2.0 * eps)
        grad_err = float(np.max(np.abs(grad_auto - grad_fd)))
        max_grad_err = max(max_grad_err, grad_err)
        assert grad_err < 1e-4, f"grad mismatch {grad_err} at xi={xi_np}"

    # Verify rotmat_to_quat + quat_mul match rotation composition
    q1 = rotmat_to_quat(se3_exp(torch.tensor([0.3, -0.5, 0.2, 0.0, 0.0, 0.0], dtype=torch.float64))[0])
    q2 = rotmat_to_quat(se3_exp(torch.tensor([-0.4, 0.2, 0.6, 0.0, 0.0, 0.0], dtype=torch.float64))[0])
    R1 = _quat_to_rotmat_torch(q1)
    R2 = _quat_to_rotmat_torch(q2)
    R12 = _quat_to_rotmat_torch(quat_mul(q1, q2))
    q_comp_err = float((R12 - R1 @ R2).abs().max().item())
    assert q_comp_err < 1e-12, f"quat composition error {q_comp_err}"
    print(f"[PASS] Test 1 se3_exp & autograd: ortho={max_ortho_err:.2e}, det={max_det_err:.2e}, grad_err={max_grad_err:.2e}, quat_err={q_comp_err:.2e}")


def _make_mock_cpu_renderer(H: int, W: int, fx: float, fy: float, cx: float, cy: float):
    """Differentiable pure-CPU Gaussian splat renderer for unit testing."""
    yy, xx = torch.meshgrid(
        torch.arange(H, dtype=torch.float64),
        torch.arange(W, dtype=torch.float64),
        indexing="ij",
    )
    sigma_px2 = 2.0 * 2.0

    def render_fn(cam: Any, pc: Any, pipe: Any, bg: torch.Tensor) -> Dict[str, torch.Tensor]:
        R_cw = torch.as_tensor(np.asarray(cam.R, dtype=np.float64).T, dtype=torch.float64)
        t_cw = torch.as_tensor(np.asarray(cam.T, dtype=np.float64), dtype=torch.float64)
        xyz_c = pc.get_xyz @ R_cw.T + t_cw.unsqueeze(0)
        z = xyz_c[:, 2].clamp_min(0.2)
        u = fx * (xyz_c[:, 0] / z) + cx
        v = fy * (xyz_c[:, 1] / z) + cy
        colors = pc.get_features[:, 0, :]  # (N, 3)

        du = xx.unsqueeze(0) - u[:, None, None]
        dv = yy.unsqueeze(0) - v[:, None, None]
        weights = torch.exp(-0.5 * (du * du + dv * dv) / sigma_px2) * pc.get_opacity[:, 0, None, None]
        w_sum = weights.sum(dim=0, keepdim=True)  # (1, H, W)
        alpha = (1.0 - torch.exp(-w_sum)).clamp(0.0, 1.0)
        rgb_num = (weights.unsqueeze(1) * colors[:, :, None, None]).sum(dim=0)
        rgb = rgb_num / w_sum.clamp_min(1e-6) * alpha + bg[:, None, None] * (1.0 - alpha)
        surf_depth = (weights * z[:, None, None]).sum(dim=0, keepdim=True) / w_sum.clamp_min(1e-6)
        return {"render": rgb, "rend_alpha": alpha, "surf_depth": surf_depth}

    return render_fn


def test_2_synthetic_pose_refinement() -> None:
    rng = np.random.default_rng(7)
    H, W = 32, 40
    fx, fy, cx, cy = 36.0, 36.0, W * 0.5, H * 0.5
    render_fn = _make_mock_cpu_renderer(H, W, fx, fy, cx, cy)

    # Create a textured 3D multi-depth cloud in front of camera (z in [1.5, 5.0])
    gx, gy = np.meshgrid(np.linspace(-1.4, 1.4, 7), np.linspace(-1.1, 1.1, 6))
    pts_x = np.concatenate([gx.ravel() * 0.7, gx.ravel() * 1.4])
    pts_y = np.concatenate([gy.ravel() * 0.7, gy.ravel() * 1.4])
    pts_z = np.concatenate([
        1.7 + 0.4 * np.sin(2.0 * gx.ravel()),
        4.2 + 0.6 * np.cos(1.7 * gy.ravel()),
    ])
    xyz = torch.tensor(np.stack([pts_x, pts_y, pts_z], axis=1), dtype=torch.float64)
    n_pts = xyz.shape[0]
    rot = torch.zeros((n_pts, 4), dtype=torch.float64)
    rot[:, 0] = 1.0
    opacity = torch.full((n_pts, 1), 0.9, dtype=torch.float64)
    scaling = torch.full((n_pts, 2), 0.05, dtype=torch.float64)
    colors = torch.tensor(rng.uniform(0.1, 0.95, size=(n_pts, 1, 3)), dtype=torch.float64)

    # Track requires_grad on mock Gaussian parameters to verify 0 grad leakage
    xyz_param = xyz.clone().requires_grad_(True)
    rot_param = rot.clone().requires_grad_(True)
    gaussians = SimpleNamespace(
        get_xyz=xyz_param,
        get_rotation=rot_param,
        get_opacity=opacity,
        get_scaling=scaling,
        get_features=colors,
        active_sh_degree=0,
        max_sh_degree=0,
    )
    bg = torch.zeros(3, dtype=torch.float64)

    # Ground truth camera pose
    R_cw_gt, t_cw_gt = se3_exp(torch.tensor([0.15, -0.1, 0.08, 0.2, -0.1, 0.3], dtype=torch.float64))
    cam_gt = SimpleNamespace(
        R=R_cw_gt.numpy().T.copy(),
        T=t_cw_gt.numpy().copy(),
        original_image=None,
    )
    with torch.no_grad():
        gt_pkg = render_fn(cam_gt, gaussians, None, bg)
    gt_img = gt_pkg["render"].detach().clone()
    gt_depth = gt_pkg["surf_depth"].detach().clone()

    # Perturb initial camera by known SE(3) error (3.5 cm translation, ~2.0 deg rotation)
    xi_err = torch.tensor([0.02, -0.025, 0.015, 0.022, -0.018, 0.020], dtype=torch.float64)
    dR_err, dt_err = se3_exp(xi_err)
    # T_init = Delta_err^{-1} @ T_gt  =>  optimal Delta = Delta_err
    dR_inv = dR_err.T
    dt_inv = -(dR_inv @ dt_err)
    R_cw_init = dR_inv @ R_cw_gt
    t_cw_init = dR_inv @ t_cw_gt + dt_inv

    cam_init = SimpleNamespace(
        R=R_cw_init.numpy().T.copy(),
        T=t_cw_init.numpy().copy(),
        original_image=gt_img.clone(),
    )

    refiner = PoseRefiner(PoseRefinerConfig(
        steps=60, lr_rot=8e-3, lr_trans=1.2e-2,
        prior_weight=0.0, depth_weight=0.2,
        max_trans_m=0.15, max_rot_rad=0.15, min_valid_alpha=0.2,
    ))
    R_new, T_new, stats = refiner.refine_camera_pose(
        cam_init, gaussians, None, bg, render_fn, lidar_depth=gt_depth
    )
    assert stats["accepted"], f"expected acceptance, got {stats}"
    assert xyz_param.grad is None and rot_param.grad is None, "gradients leaked onto gaussians!"

    # Check recovered world-frame camera center & rotation error (< 1 mm)
    c_gt = -(R_cw_gt.numpy().T @ t_cw_gt.numpy())
    c_rec = -(R_new.astype(np.float64) @ T_new.astype(np.float64))
    trans_err_m = float(np.linalg.norm(c_rec - c_gt))
    R_diff = R_cw_gt.numpy().T @ R_new.astype(np.float64).T
    rot_err_deg = math.degrees(math.acos(max(-1.0, min(1.0, 0.5 * (float(np.trace(R_diff)) - 1.0)))))
    assert trans_err_m < 1e-3, f"translation recovery {trans_err_m*1e3:.3f} mm >= 1.0 mm"
    assert rot_err_deg < 0.1, f"rotation recovery {rot_err_deg:.3f} deg >= 0.1 deg"

    # Dynamic outlier resistance test: shift a large 55% textured region (moving foreground
    # object) so uniform L1 is pulled toward the wrong pose while low-credibility gating
    # locks onto the static background.
    gt_corrupt = gt_img.clone()
    shifted = torch.roll(gt_img, shifts=(3, 5), dims=(1, 2))
    gt_corrupt[:, 2:28, 10:38] = shifted[:, 2:28, 10:38]
    cred_low = np.ones((H, W), dtype=np.float32)
    cred_low[2:28, 10:38] = 0.0  # clamped to 0.05 inside refiner

    cam_unif = SimpleNamespace(R=cam_init.R.copy(), T=cam_init.T.copy(), original_image=gt_corrupt.clone())
    cam_cred = SimpleNamespace(R=cam_init.R.copy(), T=cam_init.T.copy(), original_image=gt_corrupt.clone())

    refiner_dyn = PoseRefiner(PoseRefinerConfig(
        steps=50, lr_rot=8e-3, lr_trans=1.2e-2,
        prior_weight=0.0, depth_weight=0.0,
        max_trans_m=0.15, max_rot_rad=0.15, min_valid_alpha=0.2,
    ))
    Ru, Tu, su = refiner_dyn.refine_camera_pose(cam_unif, gaussians, None, bg, render_fn)
    Rc, Tc, sc = refiner_dyn.refine_camera_pose(cam_cred, gaussians, None, bg, render_fn, cred_map=cred_low)
    err_unif = float(np.linalg.norm(-(Ru.astype(np.float64) @ Tu.astype(np.float64)) - c_gt))
    err_cred = float(np.linalg.norm(-(Rc.astype(np.float64) @ Tc.astype(np.float64)) - c_gt))
    assert sc["accepted"], f"cred-gated refinement rejected unexpectedly: {sc}"
    assert err_cred < err_unif and err_cred < 5e-3, (
        f"cred-gated pose refinement failed to resist outlier: err_cred={err_cred:.4f} vs err_unif={err_unif:.4f}"
    )
    print(
        f"[PASS] Test 2 synthetic pose refinement: clean_err={trans_err_m*1e3:.3f} mm / {rot_err_deg:.4f} deg, "
        f"outlier_err cred={err_cred*1e3:.2f} mm vs uniform={err_unif*1e3:.2f} mm"
    )


def test_3_w2c_roundtrip_inverse() -> None:
    compose_w2c = _load_ros_bridge_compose_w2c()
    rng = np.random.default_rng(123)

    def rand_se3():
        w = rng.normal(0.0, 0.8, size=3)
        t = rng.normal(0.0, 2.0, size=3)
        dR, _ = se3_exp(torch.tensor(np.concatenate([w, np.zeros(3)]), dtype=torch.float64))
        T = np.eye(4, dtype=np.float64)
        T[:3, :3] = dR.numpy()
        T[:3, 3] = t
        return T

    T_lc = rand_se3()
    T_il = rand_se3()
    max_pos_err = 0.0
    max_rot_err = 0.0

    for chain in ("lidar_legacy", "imu_fastlivo"):
        for _ in range(25):
            T_wb_gt = rand_se3()
            w2c = compose_w2c(T_lc, T_wb_gt, pose_chain=chain, T_imu_lidar=T_il if chain == "imu_fastlivo" else None)
            w2c_ref = _compose_w2c_ref(T_lc, T_wb_gt, pose_chain=chain, T_imu_lidar=T_il if chain == "imu_fastlivo" else None)
            assert np.max(np.abs(w2c - w2c_ref)) < 1e-12

            R_cam_T = w2c[:3, :3].T
            T_cw = w2c[:3, 3]
            pos, q_xyzw = w2c_to_world_body(
                R_cam_T, T_cw, T_lc, pose_chain=chain,
                T_imu_lidar=T_il if chain == "imu_fastlivo" else None,
            )
            # Reconstruct rotation matrix using ros_bridge.py:odom_to_matrix exact formula
            x, y, z, w = q_xyzw
            R_rec = np.array([
                [1 - 2*y**2 - 2*z**2, 2*x*y - 2*z*w, 2*x*z + 2*y*w],
                [2*x*y + 2*z*w, 1 - 2*x**2 - 2*z**2, 2*y*z - 2*x*w],
                [2*x*z - 2*y*w, 2*y*z + 2*x*w, 1 - 2*x**2 - 2*y**2],
            ], dtype=np.float64)
            pos_err = float(np.linalg.norm(pos - T_wb_gt[:3, 3]))
            rot_err = float(np.max(np.abs(R_rec - T_wb_gt[:3, :3])))
            max_pos_err = max(max_pos_err, pos_err)
            max_rot_err = max(max_rot_err, rot_err)
            assert pos_err < 1e-6, f"{chain} pos_err={pos_err}"
            assert rot_err < 1e-6, f"{chain} rot_err={rot_err}"
    print(f"[PASS] Test 3 w2c_to_world_body round-trip: max_pos_err={max_pos_err:.2e} m, max_rot_err={max_rot_err:.2e}")


def test_4_traj_bridge_and_evo_parity() -> None:
    ate_dir = os.path.join(REPO_ROOT, "output", "stage_sota", "dyn_v1", "ate")
    est_path = os.path.join(ate_dir, "D02_FE_first.tum")
    gt_path = os.path.join(ate_dir, "D02_GT.tum")
    summary_path = os.path.join(ate_dir, "ape_summary.json")

    with open(summary_path, "r", encoding="utf-8") as fh:
        evo_ref = json.load(fh)["cases"]["D02"]["first_occurrence_sensitivity"]

    # Round-trip the trajectory through TrajectoryBridge (including out-of-order + updates)
    ts, pos, quats = load_tum(est_path)
    bridge = TrajectoryBridge(enable_ros_pub=False)
    for idx in reversed(range(len(ts))):
        bridge.record_raw(float(ts[idx]), pos[idx], quats[idx], uid=idx)
        bridge.record_refined(
            float(ts[idx]), pos[idx], quats[idx], uid=idx,
            stats={"accepted": (idx % 2 == 0), "delta_trans_m": 0.01, "delta_rot_deg": 0.2,
                   "loss_before": 0.05, "loss_after": 0.04, "elapsed_ms": 3.5},
        )
    # Test keyed update overwrites cleanly without duplicate timestamp
    bridge.record_refined(float(ts[0]), pos[0], quats[0], uid=0, stats=None)

    with tempfile.TemporaryDirectory() as tmpdir:
        exp = bridge.export(tmpdir)
        assert exp["raw_count"] == len(ts)
        assert exp["refined_count"] == len(ts)
        assert os.path.isfile(os.path.join(tmpdir, "pose_refine_summary.json"))

        # Verify strictly increasing timestamps in exported TUM
        ts_out, _, _ = load_tum(exp["refined_tum_path"])
        assert np.all(np.diff(ts_out) > 0.0), "exported TUM timestamps not strictly increasing"

        res = evaluate_trajectory(exp["refined_tum_path"], gt_path, max_dt=0.02, rpe_delta_sec=1.0)
        assert res["valid"], f"evaluation invalid: {res}"
        assert res["matches"] == evo_ref["matches"], f"matches {res['matches']} != {evo_ref['matches']}"

        ref_stats = evo_ref["stats"]
        diffs = {}
        for k in ("rmse", "mean", "median", "std", "min", "max"):
            d = abs(res["ate_trans_m"][k] - ref_stats[k])
            diffs[k] = d
            assert d < 1e-3, f"ATE {k} diff {d:.6f} >= 1e-3 m (ours={res['ate_trans_m'][k]} vs evo={ref_stats[k]})"
        p95_diff = abs(res["time_residual_p95_sec"] - evo_ref["time_residual_sec"]["p95_abs"])
        assert p95_diff < 1e-6, f"p95_dt diff {p95_diff}"
        assert res["rpe_trans_m"]["pairs"] > 2000 and res["rpe_trans_m"]["rmse"] is not None
        assert res["ate_rot_deg"]["rmse"] is not None and res["rpe_rot_deg"]["rmse"] is not None

    print(
        f"[PASS] Test 4 TrajectoryBridge & evo parity (D02_FE_first): "
        f"matches={res['matches']}, rmse={res['ate_trans_m']['rmse']:.6f} vs evo={ref_stats['rmse']:.6f} "
        f"(max_stat_diff={max(diffs.values()):.2e} m), rpe_t_rmse={res['rpe_trans_m']['rmse']:.4f} m"
    )


def test_5_ast_and_deps() -> None:
    targets = [
        os.path.join(REPO_ROOT, "utils", "pose_refiner.py"),
        os.path.join(REPO_ROOT, "utils", "traj_bridge.py"),
        os.path.join(REPO_ROOT, "utils", "traj_eval.py"),
    ]
    max_len = 0
    max_fn = ""
    for path in targets:
        with open(path, "r", encoding="utf-8") as fh:
            src = fh.read()
        tree = ast.parse(src, filename=path)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_len = int(node.end_lineno - node.lineno + 1)
                if fn_len > max_len:
                    max_len = fn_len
                    max_fn = f"{os.path.basename(path)}:{node.name}"
                assert fn_len <= 150, f"{path}:{node.name} has {fn_len} lines > 150"
        if path.endswith("traj_eval.py"):
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        assert top not in ("torch", "rospy", "cuda"), f"forbidden import {top} in traj_eval.py"
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    assert top not in ("torch", "rospy", "cuda"), f"forbidden import {top} in traj_eval.py"
    print(f"[PASS] Test 5 AST & dependency hygiene: max_fn_len={max_len} ({max_fn}) <= 150; traj_eval pure NumPy/SciPy")


def main() -> int:
    test_1_se3_exp_and_autograd()
    test_2_synthetic_pose_refinement()
    test_3_w2c_roundtrip_inverse()
    test_4_traj_bridge_and_evo_parity()
    test_5_ast_and_deps()
    print("ALL 5/5 SLAM-POSE-BRIDGE CPU TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
