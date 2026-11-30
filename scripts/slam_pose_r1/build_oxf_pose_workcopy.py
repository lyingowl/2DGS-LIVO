#!/usr/bin/env python3
"""Build isolated Oxford Spires workcopy for SLAM-POSE-R1 layered on phase2_dbg.

Does NOT modify `cross_dataset/oxford_spires/phase2_dbg/`, `sched_b2/`, or any
frozen reference repository. Layers the exact thin SLAM-POSE-R1 hooks
(`Camera.update_pose`, birth scale clamp, `cred_raw_cadence`, `latest_cloud_max`,
15 `[SLAM-POSE-R1, experimental]` flags + `utils/slam_health.py` calls) and
bundles `utils/{pose_refiner,traj_bridge,traj_eval,slam_health}.py`.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
from pathlib import Path
from typing import Dict

ROOT = Path(__file__).resolve().parents[2]
P2_BUILDER = ROOT / "cross_dataset" / "oxford_spires" / "phase2_dbg" / "build_phase2_dbg_workcopy.py"

EXTRA_UTILS = (
    "utils/pose_refiner.py",
    "utils/traj_bridge.py",
    "utils/traj_eval.py",
    "utils/slam_health.py",
    "scene/cameras.py",
)

FLAG_BLOCK = """    parser.add_argument('--dens_g2_split_grad_ratio', type=float, default=0.0,
                        help='[DENS-G3, experimental] Min eff_grad/grad_base ratio for curvature/anisotropy splits (0.0 disables).')
    parser.add_argument('--slam_scale_clamp', action='store_true', default=False,
                        help='[SLAM-POSE-R1, experimental] Enable birth and post-step surfel scale clamping (default off).')
    parser.add_argument('--slam_scale_clamp_max_m', type=float, default=0.25,
                        help='[SLAM-POSE-R1, experimental] Maximum surfel scale in meters when --slam_scale_clamp is active.')
    parser.add_argument('--slam_latest_cloud_max', type=int, default=0,
                        help='[SLAM-POSE-R1, experimental] Bounded latest-cloud queue drain cap in PointCloudProvider (0=FIFO).')
    parser.add_argument('--cred_d2_raw_cadence', action='store_true', default=False,
                        help='[SLAM-POSE-R1, experimental] Cache pre-decimation raw RGB+pose frame for ~20 Hz Module D flow.')
    parser.add_argument('--pose_refine_mode', choices=['off', 'keyframe', 'window'], default='off',
                        help='[SLAM-POSE-R1, experimental] Differentiable SE(3) 2DGS camera pose refinement mode (default off).')
    parser.add_argument('--pose_refine_steps', type=int, default=10,
                        help='[SLAM-POSE-R1, experimental] Max Adam steps per pose refinement call.')
    parser.add_argument('--pose_refine_lr_rot', type=float, default=1e-3,
                        help='[SLAM-POSE-R1, experimental] Rotation so(3) learning rate for PoseRefiner.')
    parser.add_argument('--pose_refine_lr_trans', type=float, default=3e-3,
                        help='[SLAM-POSE-R1, experimental] Translation learning rate for PoseRefiner.')
    parser.add_argument('--pose_refine_prior_weight', type=float, default=0.05,
                        help='[SLAM-POSE-R1, experimental] L2 odometry-prior weight on pose delta.')
    parser.add_argument('--pose_refine_depth_weight', type=float, default=0.1,
                        help='[SLAM-POSE-R1, experimental] Optional Huber depth weight against valid lidar_depth.')
    parser.add_argument('--pose_refine_max_trans_m', type=float, default=0.15,
                        help='[SLAM-POSE-R1, experimental] Trust-region translation clamp in meters.')
    parser.add_argument('--pose_refine_max_rot_deg', type=float, default=5.0,
                        help='[SLAM-POSE-R1, experimental] Trust-region rotation clamp in degrees.')
    parser.add_argument('--pose_refine_from_iter', type=int, default=200,
                        help='[SLAM-POSE-R1, experimental] First training iteration at which pose refinement may run.')
    parser.add_argument('--traj_bridge_enabled', action='store_true', default=False,
                        help='[SLAM-POSE-R1, experimental] Record raw/refined poses via TrajectoryBridge and export TUM.')
    parser.add_argument('--traj_bridge_ros_pub', action='store_true', default=False,
                        help='[SLAM-POSE-R1, experimental] Publish /slam_2dgs/odom and /slam_2dgs/path when ROS is active.')
    parser.add_argument('--sh_upgrade_interval', type=int, default=1000,
                        help='[SLAM-QUAL-R1, experimental] Iterations between SH degree increments (default 1000).')
    parser.add_argument('--cred_d2_ssim_weight', action='store_true', default=False,
                        help='[SLAM-QUAL-R1, experimental] Weight SSIM structural loss with active credibility mask (default off).')
    parser.add_argument('--slam_extend_init_opacity', type=float, default=0.1,
                        help='[SLAM-QUAL-R1, experimental] Initial linear opacity for points added via extend_xyz (default 0.1).')"""


def _replace_once(text: str, old: str, new: str, label: str) -> str:
    n = text.count(old)
    if n != 1:
        raise RuntimeError(f"workcopy patch {label}: expected 1 match, found {n}")
    return text.replace(old, new)


def _patch_gaussian_model(path: Path) -> None:
    txt = path.read_text(encoding="utf-8")
    txt = _replace_once(
        txt,
        "        scales, _g2_kappa = self._dens_g2_init_scales(pcd.points, scales)\n",
        "        scales, _g2_kappa = self._dens_g2_init_scales(pcd.points, scales)\n"
        "        _birth_cap = getattr(self, '_slam_max_birth_scale', None)\n"
        "        if _birth_cap is not None and float(_birth_cap) > 0.0:\n"
        "            scales = scales.clamp(max=float(np.log(float(_birth_cap))))\n",
        "gm_create_birth_clamp",
    )
    txt = _replace_once(
        txt,
        "        new_scales, _g2_kappa = self._dens_g2_init_scales(pts_np, new_scales)\n",
        "        new_scales, _g2_kappa = self._dens_g2_init_scales(pts_np, new_scales)\n"
        "        _birth_cap = (getattr(training_args, 'slam_scale_clamp_max_m', None)\n"
        "                      if bool(getattr(training_args, 'slam_scale_clamp', False))\n"
        "                      else getattr(self, '_slam_max_birth_scale', None))\n"
        "        if _birth_cap is not None and float(_birth_cap) > 0.0:\n"
        "            new_scales = new_scales.clamp(max=float(np.log(float(_birth_cap))))\n",
        "gm_extend_birth_clamp",
    )
    txt = _replace_once(
        txt,
        '        new_opacities = self.inverse_opacity_activation(0.1 * torch.ones((new_xyz.shape[0], 1), dtype=torch.float, device="cuda"))\n',
        '        _init_op = min(max(float(getattr(training_args, "slam_extend_init_opacity", 0.1) or 0.1), 1e-3), 0.99)\n'
        '        new_opacities = self.inverse_opacity_activation(_init_op * torch.ones((new_xyz.shape[0], 1), dtype=torch.float, device="cuda"))\n',
        "gm_extend_init_opacity",
    )
    path.write_text(txt, encoding="utf-8")


def _patch_scene_init(path: Path) -> None:
    txt = path.read_text(encoding="utf-8")
    txt = _replace_once(
        txt,
        "        cred_adapter=None,\n    ):\n        self._flow = flow\n        self._cred_adapter = cred_adapter\n",
        "        cred_adapter=None,\n        cred_raw_cadence: bool = False,\n    ):\n"
        "        self._flow = flow\n        self._cred_adapter = cred_adapter\n"
        "        self._cred_raw_cadence = bool(cred_raw_cadence)\n        self._last_raw_frame = None\n",
        "cam_init_raw_cadence",
    )
    txt = _replace_once(
        txt,
        "                        if not _rate_decision['accepted']:\n                            _rate_extra = {\n",
        "                        if not _rate_decision['accepted']:\n"
        "                            if self._cred_raw_cadence and _cred_on:\n"
        "                                _r_ns = int(round(float(cam.header_ts) * 1e9)) if np.isfinite(cam.header_ts) else None\n"
        "                                self._last_raw_frame = (kf['image'], kf['pose'], _r_ns)\n"
        "                            _rate_extra = {\n",
        "cam_cache_rate_limited",
    )
    txt = _replace_once(
        txt,
        "                    _cred_res = self._cred_adapter.process_keyframe(\n"
        "                        int(getattr(cam, 'frame_uid', cam.uid)), kf['image'], kf['pose'], _k_cred,\n"
        "                        lidar_points_world=_cred_pts_cpu, curr_ns=_c_ns)\n"
        "                    self._cred_adapter.attach_to_camera(cam, _cred_res)\n",
        "                    _raw_kw = ({'rgb_prev': self._last_raw_frame[0], 'w2c_prev': self._last_raw_frame[1],\n"
        "                                'prev_ns': self._last_raw_frame[2]}\n"
        "                               if (self._cred_raw_cadence and self._last_raw_frame is not None) else {})\n"
        "                    _cred_res = self._cred_adapter.process_keyframe(\n"
        "                        int(getattr(cam, 'frame_uid', cam.uid)), kf['image'], kf['pose'], _k_cred,\n"
        "                        lidar_points_world=_cred_pts_cpu, curr_ns=_c_ns, **_raw_kw)\n"
        "                    self._cred_adapter.attach_to_camera(cam, _cred_res)\n"
        "                    if self._cred_raw_cadence:\n"
        "                        self._last_raw_frame = (kf['image'], kf['pose'], _c_ns)\n",
        "cam_pass_raw_prev",
    )
    txt = _replace_once(
        txt,
        "        oxford_split_index=None,\n    ):\n        self._r3_probe =",
        "        oxford_split_index=None,\n        latest_cloud_max: int = 0,\n    ):\n"
        "        self._latest_cloud_max = int(latest_cloud_max or 0)\n        self._r3_probe =",
        "pc_init_latest_max",
    )
    txt = _replace_once(
        txt,
        "                try:\n                    pc_data = self._pc_queue.get(timeout=0.1)\n                except Exception:\n                    continue\n",
        "                try:\n                    pc_data = self._pc_queue.get(timeout=0.1)\n                except Exception:\n                    continue\n"
        "                if pc_data is None:\n                    time.sleep(0.01)\n                    continue\n"
        "                if (self._latest_cloud_max > 0 and self._recorder is None\n"
        "                        and not hasattr(self._pc_queue, 'set_supersede_callback')):\n"
        "                    from utils.slam_health import drain_latest_clouds\n"
        "                    _kept_pcs, _dropped_pcs = drain_latest_clouds(\n"
        "                        self._pc_queue, max_take=self._latest_cloud_max, first_item=pc_data)\n"
        "                    if _dropped_pcs > 0:\n"
        "                        self._stats['latest_dropped'] = self._stats.get('latest_dropped', 0) + _dropped_pcs\n"
        "                    if _kept_pcs:\n"
        "                        pc_data = _kept_pcs[-1]\n",
        "pc_drain_latest",
    )
    path.write_text(txt, encoding="utf-8")


def _patch_train_slam(path: Path) -> None:
    txt = path.read_text(encoding="utf-8")
    txt = _replace_once(
        txt,
        "from utils import sched_slam_adapter as _sched_b2\n",
        "from utils import sched_slam_adapter as _sched_b2\nfrom utils import slam_health as _slam_health_mod\n",
        "ts_import",
    )
    txt = _replace_once(
        txt,
        "    if _dens_adapter is not None and hasattr(gaussians, 'set_dens_g2_adapter'):\n"
        "        gaussians.set_dens_g2_adapter(_dens_adapter)\n",
        "    if _dens_adapter is not None and hasattr(gaussians, 'set_dens_g2_adapter'):\n"
        "        gaussians.set_dens_g2_adapter(_dens_adapter)\n"
        "    _slam_health = _slam_health_mod.init_pose_and_traj_bridge(\n"
        "        slam_args, T_lidar_camera, pose_chain=_pose_chain, T_imu_lidar=_T_imu_lidar, gaussians=gaussians)\n",
        "ts_init_health",
    )
    txt = _replace_once(
        txt,
        "            cred_adapter=_cred_adapter,\n        )\n        camera_provider._bridge = bridge",
        "            cred_adapter=_cred_adapter,\n"
        "            cred_raw_cadence=bool(getattr(slam_args, 'cred_d2_raw_cadence', False)),\n"
        "        )\n        camera_provider._bridge = bridge",
        "ts_cam_raw_cadence",
    )
    txt = _replace_once(
        txt,
        "            a5_observation_queue=_a3_observation_queue,\n        )",
        "            a5_observation_queue=_a3_observation_queue,\n"
        "            latest_cloud_max=int(getattr(slam_args, 'slam_latest_cloud_max', 0) or 0),\n        )",
        "ts_pc_latest_max",
    )
    txt = _replace_once(
        txt,
        "            if _lock_profile is not None:\n"
        "                _ts_train_hold0 = time.time()   # E-S6-R2 O2a: train critical section\n",
        "            if _lock_profile is not None:\n"
        "                _ts_train_hold0 = time.time()   # E-S6-R2 O2a: train critical section\n"
        "            _slam_health_mod.maybe_refine_camera_and_record(\n"
        "                _slam_health, viewpoint_cam, gaussians, pipe, background, render, iteration,\n"
        "                cred_adapter=_cred_adapter, all_cameras=None)\n",
        "ts_pose_refine_call",
    )
    txt = _replace_once(
        txt,
        "                    _optimizer_gate_failed(stop_gate, _opt_gate_token,\n"
        "                                           'cuda_optimizer_exception', _opt_exc)\n"
        "                    raise\n",
        "                    _optimizer_gate_failed(stop_gate, _opt_gate_token,\n"
        "                                           'cuda_optimizer_exception', _opt_exc)\n"
        "                    raise\n"
        "                _slam_health_mod.post_optimizer_health_step(_slam_health, gaussians)\n",
        "ts_scale_clamp_step",
    )
    txt = _replace_once(
        txt,
        "    _flush_cred_d2_outputs(_cred_adapter, slam_args, dataset.model_path)\n",
        "    _flush_cred_d2_outputs(_cred_adapter, slam_args, dataset.model_path)\n"
        "    _slam_health_mod.finalize_traj_bridge(\n"
        "        _slam_health, dataset.model_path, all_cameras=camera_provider.get_train_cameras())\n",
        "ts_finalize_traj",
    )
    txt = _replace_once(
        txt,
        "def _sh_degree_step(stop_gate, gaussians_lock, gaussians, iteration, log=None):\n"
        "    \"\"\"Production SH call site; keep admission and the real writer under one lock.\"\"\"\n"
        "    if int(iteration) % 1000:\n",
        "def _sh_degree_step(stop_gate, gaussians_lock, gaussians, iteration, log=None, interval=1000):\n"
        "    \"\"\"Production SH call site; keep admission and the real writer under one lock.\"\"\"\n"
        "    if int(iteration) % max(1, int(interval)):\n",
        "ts_sh_step_def",
    )
    txt = _replace_once(
        txt,
        "        _sh_degree_step(stop_gate, gaussians_lock, gaussians, iteration,\n"
        "                        log=rospy.loginfo_throttle)\n",
        "        _sh_degree_step(stop_gate, gaussians_lock, gaussians, iteration,\n"
        "                        log=rospy.loginfo_throttle,\n"
        "                        interval=int(getattr(slam_args, 'sh_upgrade_interval', 1000)))\n",
        "ts_sh_step_call",
    )
    txt = _replace_once(
        txt,
        "    if (bool(getattr(slam_args, 'robust_rgb_loss', False)) and\n"
        "            iteration >= int(getattr(slam_args, 'robust_rgb_loss_from_iter', 0))):\n",
        "    _active_w = None\n"
        "    if (bool(getattr(slam_args, 'robust_rgb_loss', False)) and\n"
        "            iteration >= int(getattr(slam_args, 'robust_rgb_loss_from_iter', 0))):\n",
        "ts_active_w_init",
    )
    txt = _replace_once(
        txt,
        "        if cred_w is not None:\n"
        "            robust_mask = robust_mask * cred_w\n"
        "        robust_mask_ratio = robust_mask.mean()\n",
        "        if cred_w is not None:\n"
        "            robust_mask = robust_mask * cred_w\n"
        "        _active_w = robust_mask\n"
        "        robust_mask_ratio = robust_mask.mean()\n",
        "ts_active_w_robust",
    )
    txt = _replace_once(
        txt,
        "        if cred_w is not None:\n"
        "            static_mask = static_mask * cred_w\n"
        "        robust_mask_ratio = static_mask.mean()\n",
        "        if cred_w is not None:\n"
        "            static_mask = static_mask * cred_w\n"
        "        _active_w = static_mask\n"
        "        robust_mask_ratio = static_mask.mean()\n",
        "ts_active_w_static",
    )
    txt = _replace_once(
        txt,
        "    elif cred_w is not None:\n"
        "        robust_mask_ratio = cred_w.mean()\n"
        "        Ll1 = (torch.abs(image - gt_image) * cred_w).sum() / cred_w.sum().clamp_min(1.0) / image.shape[0]\n"
        "    else:\n"
        "        Ll1, rgb_loss_prod = _compute_rgb_loss(image, gt_image, l1_loss_fn, ssim_fn, opt.lambda_dssim)\n"
        "    return robust_mask_ratio, Ll1, rgb_loss_prod\n",
        "    elif cred_w is not None:\n"
        "        _active_w = cred_w\n"
        "        robust_mask_ratio = cred_w.mean()\n"
        "        Ll1 = (torch.abs(image - gt_image) * cred_w).sum() / cred_w.sum().clamp_min(1.0) / image.shape[0]\n"
        "    else:\n"
        "        Ll1, rgb_loss_prod = _compute_rgb_loss(image, gt_image, l1_loss_fn, ssim_fn, opt.lambda_dssim)\n"
        "    if (rgb_loss_prod is None and cred_w is not None and _active_w is not None\n"
        "            and bool(getattr(slam_args, 'cred_d2_ssim_weight', False))):\n"
        "        from utils.slam_health import weighted_ssim_loss\n"
        "        _dssim_w = weighted_ssim_loss(image, gt_image, _active_w)\n"
        "        rgb_loss_prod = (1.0 - opt.lambda_dssim) * Ll1 + opt.lambda_dssim * _dssim_w\n"
        "    return robust_mask_ratio, Ll1, rgb_loss_prod\n",
        "ts_weighted_ssim",
    )
    txt = _replace_once(
        txt,
        "    parser.add_argument('--dens_g2_split_grad_ratio', type=float, default=0.0,\n"
        "                        help='[DENS-G3, experimental] Min eff_grad/grad_base ratio for curvature/anisotropy splits (0.0 disables).')",
        FLAG_BLOCK,
        "ts_cli_flags",
    )
    path.write_text(txt, encoding="utf-8")


def assemble_oxf_pose_workcopy(dest: Path) -> Dict[str, str]:
    """Assemble isolated Oxford workcopy with SLAM-POSE-R1 hooks at `dest`."""
    spec = importlib.util.spec_from_file_location("p2_builder", str(P2_BUILDER))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    dest = Path(dest).resolve()
    mod.assemble(str(dest))
    for rel in EXTRA_UTILS:
        src = ROOT / rel
        dst = dest / rel
        if dst.is_symlink() or dst.exists():
            dst.unlink()
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    _patch_gaussian_model(dest / "scene" / "gaussian_model.py")
    _patch_scene_init(dest / "scene" / "__init__.py")
    _patch_train_slam(dest / "train_slam.py")
    return {"workcopy": str(dest), "status": "ok"}


if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Build SLAM-POSE-R1 Oxford workcopy")
    ap.add_argument("--dest", required=True)
    args = ap.parse_args()
    print(json.dumps(assemble_oxf_pose_workcopy(Path(args.dest)), indent=2))
