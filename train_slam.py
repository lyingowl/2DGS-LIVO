#
# Copyright (C) 2023, Inria
# GRAPHDECO research group, https://team.inria.fr/graphdeco
# All rights reserved.
#
# This software is free for non-commercial, research and evaluation use
# under the terms of the LICENSE.md file.
#
# ─────────────────────────────────────────────────────────────────────────────
# SLAM-2DGS: train_slam.py
#
# 相比原始 train.py 的改动汇总：
#
#  1. 新增 import：rospy, threading, CvBridge, SLAMDataBridge,
#                  CameraProvider, PointCloudProvider, Image(ROS)
#
#  2. training() 入口：
#       - 删除  scene = Scene(dataset, gaussians)
#       - 删除  gaussians.training_setup(opt)  （移入 PointCloudProvider._bootstrap）
#       - 新增  bridge / camera_provider / point_provider 的初始化
#       - 新增  gaussians_lock（保护 gaussians 所有写操作）
#       - 新增  render_pub（ROS Image publisher，用于实时预览）
#       - 新增  等待首帧数据到来的阻塞逻辑
#
#  3. 外层循环：
#       - for iteration in range(...)  →  while not rospy.is_shutdown()
#       - iteration 改为手动自增
#       - 每次迭代前检查是否有可用相机（若无则 sleep 等待）
#
#  4. 取相机：
#       - scene.getTrainCameras()  →  camera_provider.get_train_cameras()
#
#  5. densify_and_prune 的 cameras_extent：
#       - scene.cameras_extent  →  camera_provider.cameras_extent
#
#  6. 保存检查点/模型：
#       - scene.save(iteration)  →  _save_gaussians(gaussians, model_path, iteration)
#       - scene.model_path       →  dataset.model_path
#
#  7. 每 50 步将渲染图发布到 /slam_2dgs/render（新增）
#
#  8. training_report：
#       - 签名由 scene 参数 改为 gaussians + camera_provider
#       - 内部 scene.gaussians → gaussians
#       - scene.getTestCameras() → camera_provider.get_test_cameras()
#       - scene.getTrainCameras() → camera_provider.get_train_cameras()
#
#  9. argparse：新增 --calib_yaml / --fx / --fy / --cx / --cy /
#               --img_width / --img_height / --window_size / --test_every
#               用于相机参数配置
#
# 10. __main__：删除 safe_state()（依赖离线数据集路径），
#               rospy.init_node 移入 training() 内部
# ─────────────────────────────────────────────────────────────────────────────

import os
import sys
import uuid
import threading
import time
import csv
import json
import subprocess
from collections import deque
from random import randint, random, seed as random_seed
from argparse import ArgumentParser, Namespace
import matplotlib
matplotlib.use('Agg')

import torch
import numpy as np
import rospy
from sensor_msgs.msg import Image as RosImage, PointCloud2, PointField
from std_msgs.msg import Header

from utils.loss_utils import l1_loss, ssim
from gaussian_renderer import (render, network_gui, configure_screenspace_buffer,
                               screenspace_buffer_stats)
from scene.gaussian_model import GaussianModel, opacity_quantiles
from utils.image_utils import psnr, render_net_image
from arguments import ModelParams, PipelineParams, OptimizationParams

from lpipsPyTorch import lpips as lpips_fn

from ros_bridge import SLAMDataBridge, project_lidar_to_depth, load_imu_lidar_extrinsic, POSE_CHAIN_CHOICES
from replay_bridge import (ReplayRecorder, ReplayCameraProvider, ReplayPointCloudProvider,
                           _load_manifest, replay_keyframe_time_range)
from scene import CameraProvider, PointCloudProvider   # 新版 scene/__init__.py
from utils.calib_utils import build_calibration_record, build_slam_cfg_payload

try:
    from torch.utils.tensorboard import SummaryWriter
    TENSORBOARD_FOUND = True
except ImportError:
    TENSORBOARD_FOUND = False

from tqdm import tqdm


_OFFLINE_ROSPY_THROTTLE_STATE = {}
_DEFAULT_CALIB_YAML = os.path.abspath(os.path.join(os.path.dirname(__file__), "config", "pinhole_m3dgr.yaml"))


def _format_ros_log_message(msg, args):
    if args:
        try:
            return msg % args
        except TypeError:
            return ' '.join([str(msg), *[str(a) for a in args]])
    return str(msg)


def _install_offline_rospy_fallbacks():
    def _plain_log(level, msg, *args, **kwargs):
        print(f'[{level}] {_format_ros_log_message(msg, args)}')

    def _throttled_log(level, period, msg, *args, **kwargs):
        key = (level, str(msg))
        now = time.time()
        last = _OFFLINE_ROSPY_THROTTLE_STATE.get(key, 0.0)
        if now - last >= float(period):
            _OFFLINE_ROSPY_THROTTLE_STATE[key] = now
            _plain_log(level, msg, *args, **kwargs)

    rospy.loginfo = lambda msg, *args, **kwargs: _plain_log('INFO', msg, *args, **kwargs)
    rospy.logwarn = lambda msg, *args, **kwargs: _plain_log('WARN', msg, *args, **kwargs)
    rospy.logerr = lambda msg, *args, **kwargs: _plain_log('ERROR', msg, *args, **kwargs)
    rospy.logdebug = lambda msg, *args, **kwargs: None
    rospy.loginfo_throttle = lambda period, msg, *args, **kwargs: _throttled_log('INFO', period, msg, *args, **kwargs)
    rospy.logwarn_throttle = lambda period, msg, *args, **kwargs: _throttled_log('WARN', period, msg, *args, **kwargs)
    rospy.logerr_throttle = lambda period, msg, *args, **kwargs: _throttled_log('ERROR', period, msg, *args, **kwargs)
    rospy.logdebug_throttle = lambda period, msg, *args, **kwargs: None
    rospy.is_shutdown = lambda: False


_PRUNE_LOG_FIELDS = [
    'iteration', 'kind', 'n_before', 'n_clone', 'n_split', 'n_split_parents',
    'n_prune_opacity', 'n_prune_screen', 'n_prune_world', 'n_prune_union', 'n_after',
    'op_p5_before', 'op_p50_before', 'op_p95_before',
    'op_p5_after', 'op_p50_after', 'op_p95_after',
    'opacity_cull', 'size_threshold', 'reset_value',
]


class BudgetAllocator:
    """T-M4 (plan.md 12.8.23.4) online iteration-budget candidates.

    Both knobs default to 0, which reproduces the current sampling exactly, so a
    run that passes neither flag behaves as before.

    ``new_frame_priority_n``
        Force the newest window frame that has been selected fewer than N times.
        A frame that enters mid-run otherwise waits for the cached view stack to
        cycle, so with a short budget it can leave the window with almost no
        gradient of its own.
    ``history_replay_every``
        Once every M iterations sample uniformly from frames that already left the
        window instead of training a window frame.  This is the only candidate
        that consumes the RNG, and only while enabled.
    """

    def __init__(self, slam_args):
        self.priority_n = int(getattr(slam_args, 'new_frame_priority_n', 0) or 0)
        self.replay_every = int(getattr(slam_args, 'history_replay_every', 0) or 0)
        self._selections = {}

    @staticmethod
    def _uid(cam):
        return int(getattr(cam, 'frame_uid', getattr(cam, 'uid', -1)))

    def note_selected(self, cam):
        self._selections[self._uid(cam)] = self._selections.get(self._uid(cam), 0) + 1

    def forced_index(self, stack):
        """Position in ``stack`` of the newest frame still owed selections."""
        if self.priority_n <= 0 or not stack:
            return None
        for position in range(len(stack) - 1, -1, -1):
            if self._selections.get(self._uid(stack[position]), 0) < self.priority_n:
                return position
        return None

    def history_camera(self, camera_provider, iteration):
        """A frame that already left the window, or None when this is not a replay step."""
        if self.replay_every <= 0 or iteration % self.replay_every != 0:
            return None
        if not hasattr(camera_provider, 'get_history_train_cameras'):
            return None
        window = {id(cam) for cam in camera_provider.get_train_cameras()}
        outside = [cam for cam in camera_provider.get_history_train_cameras()
                   if id(cam) not in window]
        if not outside:
            return None
        return outside[randint(0, len(outside) - 1)]


def _write_prune_log_row(path, row):
    """Append one densify/reset statistics row, writing the header on first write.

    A point satisfying several prune categories is counted in each of them, so
    n_prune_opacity + n_prune_screen + n_prune_world >= n_prune_union; only the union
    is applied. The file appears only once a densify or reset cycle actually fires.
    """
    new_file = not os.path.exists(path)
    with open(path, 'a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=_PRUNE_LOG_FIELDS, restval='')
        if new_file:
            writer.writeheader()
        writer.writerow({key: row.get(key, '') for key in _PRUNE_LOG_FIELDS})


def _write_loss_plot(rows, path: str):
    if not rows:
        return
    import matplotlib.pyplot as plt

    iterations = [r['iteration'] for r in rows]
    plt.figure(figsize=(10, 6))
    for key in ('loss', 'total_loss', 'dist_loss', 'normal_loss', 'lidar_depth_loss'):
        values = [r[key] for r in rows]
        if any(v != 0.0 for v in values):
            plt.plot(iterations, values, label=key)
    plt.xlabel('iteration')
    plt.ylabel('loss')
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(path)
    plt.close()


def _save_residual_debug(image, gt_image, residual_map, path: str):
    import matplotlib.pyplot as plt

    os.makedirs(os.path.dirname(path), exist_ok=True)
    render_np = image.detach().clamp(0.0, 1.0).permute(1, 2, 0).cpu().numpy()
    gt_np = gt_image.detach().clamp(0.0, 1.0).permute(1, 2, 0).cpu().numpy()
    residual_np = residual_map.detach().cpu().numpy()
    vmax = max(float(np.quantile(residual_np, 0.99)), 1e-6)

    fig, axes = plt.subplots(1, 3, figsize=(12, 4))
    axes[0].imshow(gt_np)
    axes[0].set_title('gt')
    axes[1].imshow(render_np)
    axes[1].set_title('render')
    im = axes[2].imshow(residual_np, cmap='magma', vmin=0.0, vmax=vmax)
    axes[2].set_title('abs error')
    for ax in axes:
        ax.axis('off')
    fig.colorbar(im, ax=axes[2], fraction=0.046, pad=0.04)
    plt.tight_layout()
    plt.savefig(path, dpi=120)
    plt.close(fig)


def _build_residual_dynamic_mask(residual_map, quantile: float, dilation: int, abs_threshold: float = 0.0):
    quantile = min(max(float(quantile), 0.01), 0.99)
    threshold = torch.quantile(residual_map.detach().flatten(), quantile)
    dynamic_mask = residual_map.detach() > threshold

    abs_threshold = float(abs_threshold)
    if abs_threshold > 0.0:
        dynamic_mask = dynamic_mask & (residual_map.detach() > abs_threshold)

    dilation = int(dilation)
    if dilation > 1:
        if dilation % 2 == 0:
            dilation += 1
        dynamic_mask = torch.nn.functional.max_pool2d(
            dynamic_mask.float()[None, None],
            kernel_size=dilation,
            stride=1,
            padding=dilation // 2,
        )[0, 0] > 0.5

    return dynamic_mask, threshold


def _build_robustnerf_weight(residual_map, inlier_quantile: float = 0.5,
                             box_size: int = 3, neighborhood: int = 16,
                             neighborhood_tr: float = 0.5):
    """RobustNeRF (Sabour et al., CVPR 2023, Sec 3.3) inlier weight from a residual map.

    Per-pixel realization of the paper's outlier process:
      1. tau = per-frame residual quantile (paper uses median, 0.5); inlier if r <= tau.
      2. box_size box filter: keep a pixel as inlier only if >= 0.5 of its
         box_size x box_size neighborhood are inliers (removes isolated inliers).
      3. neighborhood diffusion: if the inlier fraction over a
         neighborhood x neighborhood window >= neighborhood_tr, promote the pixel
         back to inlier. Rescues unconverged high-frequency STATIC detail from
         being trimmed as an outlier.
    Returns a [H, W] float weight in {0, 1}. Kernel sizes are forced odd so the
    'same'-padded convolutions preserve the [H, W] shape.
    """
    r = residual_map.detach()
    q = min(max(float(inlier_quantile), 0.01), 0.99)
    tau = torch.quantile(r.flatten(), q)
    omega = (r <= tau).float()

    box_size = int(box_size)
    if box_size % 2 == 0:
        box_size += 1
    box_k = torch.ones(1, 1, box_size, box_size, device=r.device) / float(box_size * box_size)
    omega_s = torch.nn.functional.conv2d(
        omega[None, None], box_k, padding=box_size // 2)[0, 0]
    W = (omega_s >= 0.5).float()

    neighborhood = int(neighborhood)
    if neighborhood % 2 == 0:
        neighborhood += 1
    nb_k = torch.ones(1, 1, neighborhood, neighborhood, device=r.device) / float(neighborhood * neighborhood)
    W_mean = torch.nn.functional.conv2d(
        W[None, None], nb_k, padding=neighborhood // 2)[0, 0]
    W = torch.where(W_mean >= float(neighborhood_tr), torch.ones_like(W), W)
    return W


def _build_depth_dynamic_mask(rendered_depth, lidar_depth, threshold: float, dilation: int = 0,
                              rendered_alpha=None, min_alpha: float = 0.5):
    """Detect depth-inconsistent pixels supported by time-aligned LiDAR."""
    threshold = max(0.0, float(threshold))
    valid = torch.isfinite(lidar_depth) & (lidar_depth > 0.0) & (lidar_depth < 1e6)
    if rendered_alpha is not None:
        valid = valid & (rendered_alpha > float(min_alpha))
    depth_error = torch.zeros_like(rendered_depth)
    depth_error[valid] = torch.abs(rendered_depth[valid] - lidar_depth[valid])
    dynamic_mask = valid & (depth_error > threshold)
    dilation = int(dilation)
    if dilation > 1:
        if dilation % 2 == 0:
            dilation += 1
        dynamic_mask = torch.nn.functional.max_pool2d(
            dynamic_mask.float()[None, None], kernel_size=dilation, stride=1,
            padding=dilation // 2)[0, 0] > 0.5
    return dynamic_mask, depth_error, valid


def _save_dynamic_mask(dynamic_mask, path: str):
    import matplotlib.pyplot as plt

    os.makedirs(os.path.dirname(path), exist_ok=True)
    mask_np = dynamic_mask.detach().float().cpu().numpy()
    plt.imsave(path, mask_np, cmap='gray', vmin=0.0, vmax=1.0)


def _load_external_dynamic_mask(load_dir, view_uid, height, width, device):
    """[T-B2-0, plan §11.4] Load a FIXED dynamic-mask PNG for the current keyframe.

    The PNG is loaded verbatim (threshold at 127.5 like t3_eval_mask), NOT
    recomputed from residual/depth, so the mask pixels are exactly the disk
    pixels. A missing file or a size mismatch is a hard error: silently
    skipping would silently disable the protection arm.
    """
    from PIL import Image as PILImage

    path = os.path.join(load_dir, f'kf{int(view_uid):06d}.png')
    if not os.path.exists(path):
        raise FileNotFoundError(
            f'[dynamic_mask_load_dir] missing mask for keyframe {int(view_uid)}: {path}')
    with PILImage.open(path) as im:
        arr = np.asarray(im.convert('L'), dtype=np.float32)
    if arr.shape[0] != int(height) or arr.shape[1] != int(width):
        raise ValueError(
            f'[dynamic_mask_load_dir] mask shape {tuple(arr.shape)} != render shape '
            f'({int(height)}, {int(width)}) for keyframe {int(view_uid)} ({path})')
    return torch.from_numpy(arr > 127.5).to(device)


def _gaussians_in_dynamic_mask(xyz, dynamic_mask, camera, height, width):
    """[T-B2-0] Select Gaussians whose 2D projection centre falls inside the mask.

    Minimal camera projection shared with the training renderer conventions
    (`_camera_w2c` / `_camera_intrinsics`); points behind the camera (z<=0.3 m)
    or outside the image are never selected. Returns a numpy bool array over
    the Gaussian list. Does not modify decay_opacity / prune_points / the
    loss-exclusion branch themselves (plan §11.4 T-B2-0).
    """
    w2c = _camera_w2c(camera)
    r_ = w2c[:3, :3]
    t_ = w2c[:3, 3]
    pc = xyz @ r_.T + t_
    z = pc[:, 2]
    in_front = z > 0.3
    fx, fy, cx, cy = _camera_intrinsics(camera, height, width)
    safe_z = np.where(in_front, z, 1.0)
    u = fx * pc[:, 0] / safe_z + cx
    v = fy * pc[:, 1] / safe_z + cy
    ui = np.floor(u).astype(np.int64)
    vi = np.floor(v).astype(np.int64)
    in_bounds = in_front & (ui >= 0) & (ui < int(width)) & (vi >= 0) & (vi < int(height))
    selected = np.zeros(len(xyz), dtype=bool)
    idx = np.where(in_bounds)[0]
    if len(idx):
        mask_np = dynamic_mask.detach().cpu().numpy()
        selected[idx] = mask_np[vi[idx], ui[idx]]
    return selected


def _camera_w2c(camera):
    """Return the explicit world-to-camera matrix used by the renderer."""
    pose = np.eye(4, dtype=np.float32)
    pose[:3, :3] = np.asarray(camera.R, dtype=np.float32).T
    pose[:3, 3] = np.asarray(camera.T, dtype=np.float32)
    return pose


def _peek_replay_input_size(replay_dir: str, start_keyframe: int = 0,
                            max_keyframes: int = 0):
    """Return (width, height) of the first selected replay keyframe image.

    CPU-only ``np.load`` peek (no torch/rospy/CUDA) used by the S1-preflight
    calibration record: replay keyframes are the actual training input, so
    their image size is the true scale source for the recorded intrinsics.
    Returns None when no keyframe image can be read.
    """
    entries = [e for e in _load_manifest(replay_dir) if e.get('type') == 'keyframe']
    entries = entries[max(0, int(start_keyframe)):]
    if max_keyframes > 0:
        entries = entries[:int(max_keyframes)]
    for entry in entries:
        path = os.path.join(replay_dir, entry['path'])
        if not os.path.exists(path):
            continue
        with np.load(path, allow_pickle=False) as data:
            if 'image' not in data.files:
                continue
            image_np = np.asarray(data['image'])
            if image_np.ndim == 3:
                return int(image_np.shape[1]), int(image_np.shape[0])
    return None


def _camera_intrinsics(camera, height, width):
    """Return the calibrated pixel model encoded in the 2DGS projection."""
    return (float(getattr(camera, 'fx', width)),
            float(getattr(camera, 'fy', height)),
            float(getattr(camera, 'cx', (float(width) - 1.0) * 0.5)),
            float(getattr(camera, 'cy', (float(height) - 1.0) * 0.5)))


def _dynamic_mask_to_world_points(dynamic_mask, depth, camera):
    """Back-project only depth-supported dynamic pixels into the map frame."""
    valid = dynamic_mask & torch.isfinite(depth) & (depth > 0.0) & (depth < 1e6)
    if not bool(valid.any()):
        return np.empty((0, 3), dtype=np.float32)
    v, u = torch.where(valid)
    z = depth[v, u]
    h, w = depth.shape
    fx, fy, cx, cy = _camera_intrinsics(camera, h, w)
    points_cam = torch.stack(((u.float() - cx) * z / fx,
                              (v.float() - cy) * z / fy,
                              z), dim=1).detach().cpu().numpy()
    w2c = _camera_w2c(camera)
    return ((points_cam - w2c[:3, 3]) @ w2c[:3, :3]).astype(np.float32)


def _write_xyz_ply(points, path, colors=None):
    """Write a minimal portable PLY without adding an Open3D dependency."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    points = np.asarray(points, dtype=np.float32).reshape(-1, 3)
    if colors is None:
        colors = np.tile(np.array([[255, 0, 0]], dtype=np.uint8), (len(points), 1))
    colors = np.asarray(colors, dtype=np.uint8).reshape(-1, 3)
    with open(path, 'w', encoding='ascii') as handle:
        handle.write('ply\nformat ascii 1.0\n')
        handle.write(f'element vertex {len(points)}\n')
        handle.write('property float x\nproperty float y\nproperty float z\n')
        handle.write('property uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n')
        for point, color in zip(points, colors):
            handle.write(f'{point[0]:.6f} {point[1]:.6f} {point[2]:.6f} {int(color[0])} {int(color[1])} {int(color[2])}\n')


def _convergence_decision(iterations_observed, max_iterations, loss_value, psnr_value,
                          static_pixel_ratio, loss_target, psnr_target,
                          min_static_pixel_ratio):
    """Return a reproducible pass/fail/pending decision for a short replay run."""
    valid_metrics = (np.isfinite(loss_value) and np.isfinite(psnr_value) and
                     np.isfinite(static_pixel_ratio) and
                     static_pixel_ratio >= min_static_pixel_ratio)
    if valid_metrics and loss_value <= loss_target and psnr_value >= psnr_target:
        return 'pass'
    if iterations_observed >= max_iterations:
        return 'fail' if valid_metrics else 'inconclusive'
    return 'pending'


_SUB_SEGMENTS = ('raster', 'unpack', 'lidarprep', 'mask', 'rgbloss', 'psnr', 'ssim', 'reg', 'depthloss')
# T-S6-7b + E-S6-R2 O1 (docs/stage6/e_s6_r2_optimization_plan.md 阶段 1):
# ``lock_wait`` (gaussians_lock acquire wait) and ``postgt`` (gtprep-end →
# lidarprep-start, the second visibility sync + skip logic + logs) are additive;
# ``dynlock_wait`` is nested inside ``mask``/``voxupdate`` and therefore
# non-additive. All are gated by ``--enable_render_breakdown`` and are mutually
# exclusive with (or explicitly nested inside) the existing timers (§BE).
_SUB_SEGMENTS_BREAKDOWN = ('sched', 'gtprep', 'lock_wait', 'postgt', 'voxupdate',
                           'convjson', 'raster_gpu', 'dynlock_wait')
# T-S6-7b: nested breakdown timers that overlap a coarser _SUB_SEGMENTS timer
# (raster_gpu inside raster, voxupdate/dynlock_wait inside mask) must not be
# subtracted again by IterSubProfile.close(), otherwise ``other_ms`` is biased
# negative.
_SUB_NON_ADDITIVE = ('raster_gpu', 'voxupdate', 'dynlock_wait')


class IterSubProfile:
    """T-S6-6: sub-timers inside the coarse ``[TIMING] render=`` segment.

    The T-S6-5 diagnostic could not resolve the render+loss segment below a
    ~39.5ms median / ~70% share, because ``_t1 - _t0`` is a single host-side
    wall-clock interval spanning render, mask construction, the RGB/PSNR/SSIM
    terms and the LiDAR depth loss. This class subdivides exactly that span.

    T-S6-7b (plan.md §12.6): further breakdown of ``other`` and GPU sync
    instrumentation is gate-controlled by ``--enable_render_breakdown``.

    E-S6-R2 O1 (docs/stage6/e_s6_r2_optimization_plan.md 阶段 1, supersedes
    plan §12.6.2 R-3): ``lock_wait`` (gaussians_lock acquire wait),
    ``postgt`` (gtprep-end → lidarprep-start) and ``dynlock_wait`` (dynamic
    voxel lock acquire wait) close the previously untimed gaps stepwise; the
    first two are additive, the last is nested inside mask/voxupdate
    (``_SUB_NON_ADDITIVE``). No fixed attribution target is set: an unknown
    residual mechanism is itself a valid diagnostic result (§BE).

    Accounting invariant: the sub-timers include the CUDA synchronization that
    each ``.item()`` forces, so they do not sum to ``_t1 - _t0``. ``other_ms``
    is a closure term and must be allowed to go negative -- a negative value is
    itself the evidence that a sync inside a sub-segment pulled GPU work
    forward out of a neighbouring segment. With the T-S6-7b correction, the
    anchor-sharing bug (2292/2306 both consuming _ts without reset) is fixed,
    eliminating the systematic double-count and restoring non-negative ``other``.
    """

    def __init__(self, breakdown=False):
        self.t = {}
        self.breakdown = breakdown
        self.sync_count = 0
        self.reset()

    def reset(self):
        self.t = {k: 0.0 for k in _SUB_SEGMENTS}
        if self.breakdown:
            self.t.update({k: 0.0 for k in _SUB_SEGMENTS_BREAKDOWN})
        self.other_ms = 0.0
        self.sync_count = 0

    def add(self, name, t0):
        self.t[name] += (time.time() - t0) * 1000.0

    def inc_sync(self):
        """T-S6-7b: count .item()/.cpu() calls to quantify sync overhead."""
        self.sync_count += 1

    def close(self, segment_ms):
        """Fold unaccounted time into ``other_ms`` for a segment of ``segment_ms``.

        Nested breakdown timers (``_SUB_NON_ADDITIVE``) are excluded from the
        sum because their span is already owned by a coarser sub-timer.
        """
        additive = sum(v for k, v in self.t.items() if k not in _SUB_NON_ADDITIVE)
        self.other_ms = float(segment_ms) - additive

    def csv_fields(self):
        # Column order must match the header built in ``training()``:
        # _SUB_SEGMENTS, sub_other_sec, then _SUB_SEGMENTS_BREAKDOWN + sync count.
        fields = {'sub_%s_sec' % k: float(self.t[k]) / 1000.0 for k in _SUB_SEGMENTS}
        fields['sub_other_sec'] = float(self.other_ms) / 1000.0
        if self.breakdown:
            fields.update({'sub_%s_sec' % k: float(self.t[k]) / 1000.0
                           for k in _SUB_SEGMENTS_BREAKDOWN})
            fields['sub_sync_count'] = int(self.sync_count)
        return fields

    @staticmethod
    def empty_csv_fields(breakdown=False):
        fields = {'sub_%s_sec' % k: 0.0 for k in _SUB_SEGMENTS}
        fields['sub_other_sec'] = 0.0
        if breakdown:
            fields.update({'sub_%s_sec' % k: 0.0 for k in _SUB_SEGMENTS_BREAKDOWN})
            fields['sub_sync_count'] = 0
        return fields

    def log_line(self, segment_ms):
        parts = ' '.join('%s=%.0fms' % (k, v) for k, v in self.t.items())
        extra = (' sync=%d' % self.sync_count) if self.breakdown else ''
        return '[TIMING_SUB] %s other=%.0fms of_render=%.0fms%s' % (parts, self.other_ms, segment_ms, extra)


class LockHoldProfile:
    """E-S6-R2 Task-O2a: per-thread gaussians_lock hold/wait accounting.

    Independent holder evidence for the phase-1 ``lock_wait`` finding (review
    §BF P1): the training thread's critical-section hold and the
    ``PointCloudProvider`` ingest thread's wait/hold are accumulated separately,
    together with the nested extend split (GPU→CPU copy + KD-tree dedup vs
    ``extend_xyz`` commit). Conservation relations then attribute the training
    thread's ``lock_wait`` without relying on throttled ``[EXTEND]`` logs.

    E-S6-R2 O2b adds the ``extend_copy_ms`` / ``extend_dedup_ms`` sub-split and
    the lockfree-dedup recheck counter (``recheck_n``), appended at the end of
    the line so that old ``[LOCK_PROFILE]`` logs still match the base regex.

    Created only when ``--enable_render_breakdown`` is set; ``None`` otherwise
    (default path has no object and no per-call overhead). Thread-safe.
    """

    def __init__(self):
        self._mu = threading.Lock()
        self.c = {
            'train_hold_ms': 0.0, 'train_hold_n': 0,
            'ingest_wait_ms': 0.0, 'ingest_wait_n': 0,
            'ingest_hold_ms': 0.0, 'ingest_hold_n': 0,
            'extend_ms': 0.0, 'extend_n': 0, 'extend_noop_n': 0,
            'extend_copy_dedup_ms': 0.0, 'extend_commit_ms': 0.0,
            'extend_copy_ms': 0.0, 'extend_dedup_ms': 0.0, 'recheck_n': 0,
        }

    def _add(self, **kv):
        with self._mu:
            for k, v in kv.items():
                self.c[k] += v

    def record_train_hold(self, ms):
        self._add(train_hold_ms=float(ms), train_hold_n=1)

    def record_ingest_wait(self, ms):
        self._add(ingest_wait_ms=float(ms), ingest_wait_n=1)

    def record_ingest_hold(self, ms):
        self._add(ingest_hold_ms=float(ms), ingest_hold_n=1)

    def record_extend(self, ms, copy_dedup_ms=0.0, commit_ms=0.0, committed=True,
                      copy_ms=None, dedup_ms=None, recheck_n=0):
        copy_ms = copy_dedup_ms if copy_ms is None else copy_ms
        dedup_ms = 0.0 if dedup_ms is None else dedup_ms
        self._add(extend_ms=float(ms), extend_n=1,
                  extend_copy_dedup_ms=float(copy_dedup_ms),
                  extend_commit_ms=float(commit_ms),
                  extend_copy_ms=float(copy_ms), extend_dedup_ms=float(dedup_ms),
                  recheck_n=int(recheck_n),
                  extend_noop_n=0 if committed else 1)

    def snapshot(self):
        with self._mu:
            return dict(self.c)

    def log_line(self):
        c = self.snapshot()
        return ('[LOCK_PROFILE] train_hold_ms=%.0f train_hold_n=%d '
                'ingest_wait_ms=%.0f ingest_wait_n=%d '
                'ingest_hold_ms=%.0f ingest_hold_n=%d '
                'extend_ms=%.0f extend_n=%d extend_noop_n=%d '
                'extend_copy_dedup_ms=%.0f extend_commit_ms=%.0f '
                'extend_copy_ms=%.0f extend_dedup_ms=%.0f recheck_n=%d'
                % (c['train_hold_ms'], c['train_hold_n'],
                   c['ingest_wait_ms'], c['ingest_wait_n'],
                   c['ingest_hold_ms'], c['ingest_hold_n'],
                   c['extend_ms'], c['extend_n'], c['extend_noop_n'],
                   c['extend_copy_dedup_ms'], c['extend_commit_ms'],
                   c['extend_copy_ms'], c['extend_dedup_ms'], c['recheck_n']))


class TimingDetail:
    """E-S6-R2 Task-O3: CUDA-event + host timers for the training-thread steps.

    Reusable CUDA events bracket the rasterizer call (``render()``) and
    ``loss.backward()``; host timers measure the optimizer step and the whole
    ``render()`` wall-clock. ``read()`` performs one explicit device sync and
    then reads both event pairs (``elapsed_time`` would otherwise sync each
    call). Created only when ``--enable_timing_detail`` is set (and
    ``--enable_render_breakdown``); the default path has no object/overhead.
    """

    def __init__(self, sample_every=4, prep_call_detail=False,
                 prep_calls_csv=None, flush_every=200):
        if not torch.cuda.is_available():
            raise RuntimeError('--enable_timing_detail requires CUDA')
        self.evt_raster_start = torch.cuda.Event(enable_timing=True)
        self.evt_raster_end = torch.cuda.Event(enable_timing=True)
        self.evt_backward_start = torch.cuda.Event(enable_timing=True)
        self.evt_backward_end = torch.cuda.Event(enable_timing=True)
        # The event read performs one device sync per sampled iteration; doing
        # it every iteration serializes CPU and GPU phases and costs ~3 ms/iter
        # (measured rb_diag005 vs rb_diag006). Sampling every K iterations keeps
        # the overhead within the Task-O3 budget; host timers stay per-iteration.
        self.sample_every = max(1, int(sample_every))
        self.raster_gpu_event_ms = 0.0
        self.backward_gpu_event_ms = 0.0
        self.optimizer_host_ms = 0.0
        self.render_cpu_wall_ms = 0.0
        # E-S6-R2 Task-O4: host-tail components around render().
        self.pre_sync_wall_ms = -1.0
        self.render_prep_wall_ms = -1.0
        self.render_post_wall_ms = -1.0
        self.post_sync_wall_ms = -1.0
        # E-S6-R2 Task-O4b: in-prep call-level sub-timers (written to a separate
        # CSV; the [TIMING_DETAIL] line structure stays byte-identical to O4).
        self.prep_call_detail = bool(prep_call_detail)
        self.prep_zeros_alloc_ms = -1.0
        self.prep_settings_ctor_ms = -1.0
        self.prep_attr_base_ms = -1.0
        self.prep_attr_geom_ms = -1.0
        self.prep_features_ms = -1.0
        self.prep_gap_ms = -1.0
        self._prep_csv = None
        self._prep_csv_path = prep_calls_csv
        self._prep_flush_every = max(1, int(flush_every))
        self._prep_rows_since_flush = 0

    def _ensure_prep_csv(self):
        if self._prep_csv is None and self._prep_csv_path:
            self._prep_csv = open(self._prep_csv_path, 'w', newline='')
            self._prep_csv.write(
                'wall_time,iteration,prep_zeros_alloc_ms,prep_settings_ctor_ms,'
                'prep_attr_base_ms,prep_attr_geom_ms,prep_features_ms,prep_gap_ms,'
                'render_prep_wall_ms\n')

    def write_prep_csv(self, iteration):
        if not self.prep_call_detail or not self._prep_csv_path:
            return
        self._ensure_prep_csv()
        self._prep_csv.write(
            '%.6f,%d,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f\n'
            % (time.time(), iteration, self.prep_zeros_alloc_ms,
               self.prep_settings_ctor_ms, self.prep_attr_base_ms,
               self.prep_attr_geom_ms, self.prep_features_ms, self.prep_gap_ms,
               self.render_prep_wall_ms))
        self._prep_rows_since_flush += 1
        if self._prep_rows_since_flush >= self._prep_flush_every:
            self._prep_csv.flush()
            self._prep_rows_since_flush = 0

    def close_prep_csv(self):
        if self._prep_csv is not None:
            self._prep_csv.flush()
            self._prep_csv.close()
            self._prep_csv = None

    def read(self):
        torch.cuda.synchronize()
        self.raster_gpu_event_ms = float(
            self.evt_raster_start.elapsed_time(self.evt_raster_end))
        self.backward_gpu_event_ms = float(
            self.evt_backward_start.elapsed_time(self.evt_backward_end))

    def residual_ms(self):
        if self.raster_gpu_event_ms <= 0.0:
            return -1.0
        parts = (self.pre_sync_wall_ms + self.render_prep_wall_ms
                 + self.raster_gpu_event_ms + self.render_post_wall_ms
                 + self.post_sync_wall_ms)
        return self.render_cpu_wall_ms - parts

    def log_line(self, iteration, gaussian_count, visible_count, extend_epoch,
                 gpu_mem_allocated_mb):
        return ('[TIMING_DETAIL] iter=%d raster_gpu_event=%.2f backward_gpu_event=%.2f '
                'optimizer_host=%.2f render_cpu_wall=%.2f pre_sync_wall=%.2f '
                'render_prep_wall=%.2f render_post_wall=%.2f post_sync_wall=%.2f '
                'residual=%.2f gaussian_count=%d visible_count=%d extend_epoch=%d '
                'gpu_mem_allocated_mb=%.1f'
                % (iteration, self.raster_gpu_event_ms, self.backward_gpu_event_ms,
                   self.optimizer_host_ms, self.render_cpu_wall_ms,
                   self.pre_sync_wall_ms, self.render_prep_wall_ms,
                   self.render_post_wall_ms, self.post_sync_wall_ms,
                   self.residual_ms(), gaussian_count, visible_count,
                   extend_epoch, gpu_mem_allocated_mb))


class MainLoopRateTracker:
    """T-S6-0: rolling-window main-loop FPS/iteration-time tracker.

    Rate definition (review §AW P1 fix): ``fps = n_events / elapsed`` where
    ``elapsed = now - max(tracker_start, now - window_sec)``. Idle time inside
    the observation window is part of the denominator, so a burst followed by a
    long stall decays toward 0 instead of reporting the burst's instantaneous
    rate. Cumulative counters and monotonic event stamps are exposed so the rate
    can be recomputed independently from fps_log.csv.
    """

    def __init__(self, window_sec=5.0, start_time=None):
        self.window_sec = max(0.1, float(window_sec))
        self._samples = deque()
        self._lock = threading.Lock()
        self._t_start = time.monotonic() if start_time is None else float(start_time)
        self._n_total = 0
        self._last_event_mono = None

    def tick(self, iter_total_sec, data_wait_sec, points, now=None):
        now = time.monotonic() if now is None else float(now)
        with self._lock:
            self._samples.append((now, float(iter_total_sec), float(data_wait_sec), int(points)))
            self._n_total += 1
            self._last_event_mono = now
            cutoff = now - self.window_sec
            while self._samples and self._samples[0][0] < cutoff:
                self._samples.popleft()

    def snapshot(self, now=None):
        now = time.monotonic() if now is None else float(now)
        with self._lock:
            cutoff = now - self.window_sec
            while self._samples and self._samples[0][0] < cutoff:
                self._samples.popleft()
            n = len(self._samples)
            window_start = max(self._t_start, now - self.window_sec)
            elapsed = max(1e-9, now - window_start)
            out = {
                'fps': n / elapsed,
                'n_iters': n,
                'n_iters_total': self._n_total,
                'window_elapsed_sec': elapsed,
                'window_start_mono': window_start,
                'now_mono': now,
                'last_event_mono': self._last_event_mono,
                'iter_ms_mean': (1000.0 * sum(s[1] for s in self._samples) / n) if n else 0.0,
                'data_wait_ms_mean': (1000.0 * sum(s[2] for s in self._samples) / n) if n else 0.0,
                'points_last': self._samples[-1][3] if n else 0,
            }
            return out


class PeriodicMetricsLogger(threading.Thread):
    """T-S6-0 follow-up (review §AW P1): emit FPS/voxel-rate rows every
    `interval_sec` even while the training loop is stalled (e.g. the iter1000
    eval pass), so long pauses are recorded as low/zero rate with their real
    elapsed duration instead of being skipped between loop iterations.
    """

    def __init__(self, interval_sec, tracker, voxel_map, window_sec, iteration_ref,
                 writer=None, csv_file=None, tb_writer=None, kf_stats_fn=None):
        super().__init__(daemon=True, name='s6-metrics-logger')
        self._interval = max(0.1, float(interval_sec))
        self._tracker = tracker
        self._voxel_map = voxel_map
        self._window_sec = float(window_sec)
        self._iteration_ref = iteration_ref
        self._writer = writer
        self._csv_file = csv_file
        self._tb = tb_writer
        # [T-M4] live-only: SLAMDataBridge.kf_stats, so the fps_log carries exact
        # cumulative keyframe hand-off counts.  The per-drop ROS warning is throttled
        # to 1/s, so the log alone cannot say how many frames fell behind.
        self._kf_stats_fn = kf_stats_fn
        self._stop_event = threading.Event()
        self._emit_lock = threading.Lock()
        self.n_emitted = 0

    def emit(self, source='periodic'):
        with self._emit_lock:
            snap = self._tracker.snapshot()
            v = self._voxel_map.rate_stats(self._window_sec)
            kf = self._kf_stats_fn() if self._kf_stats_fn is not None else None
            iteration = int(self._iteration_ref[0])
            rospy.loginfo(
                '[FPS] source=%s window=%.1fs fps=%.2f iters=%d/%d elapsed=%.2fs '
                'iter_ms=%.1f data_wait_ms=%.1f points=%d | voxel_update_hz=%.2f '
                'voxel_source_hz=%.2f expired=%d cells=%d',
                source, self._window_sec, snap['fps'], snap['n_iters'],
                snap['n_iters_total'], snap['window_elapsed_sec'], snap['iter_ms_mean'],
                snap['data_wait_ms_mean'], snap['points_last'], v['voxel_update_hz'],
                v['voxel_source_hz'], v['voxel_expired_total'], v['voxel_cells'])
            if self._tb is not None:
                self._tb.add_scalar('main_loop/fps', snap['fps'], iteration)
                self._tb.add_scalar('main_loop/iter_ms', snap['iter_ms_mean'], iteration)
                self._tb.add_scalar('main_loop/data_wait_ms', snap['data_wait_ms_mean'], iteration)
                self._tb.add_scalar('dynamic_voxel/update_hz', v['voxel_update_hz'], iteration)
                self._tb.add_scalar('dynamic_voxel/source_hz', v['voxel_source_hz'], iteration)
                self._tb.add_scalar('dynamic_voxel/cells', v['voxel_cells'], iteration)
            if self._writer is not None:
                self._writer.writerow({
                    'wall_time': time.time(), 'iteration': iteration,
                    'window_sec': self._window_sec, 'fps': round(snap['fps'], 4),
                    'n_iters': snap['n_iters'], 'n_iters_total': snap['n_iters_total'],
                    'window_elapsed_sec': round(snap['window_elapsed_sec'], 3),
                    'iter_ms_mean': round(snap['iter_ms_mean'], 3),
                    'data_wait_ms_mean': round(snap['data_wait_ms_mean'], 3),
                    'points': snap['points_last'],
                    'voxel_update_hz': round(v['voxel_update_hz'], 4),
                    'voxel_source_hz': round(v['voxel_source_hz'], 4),
                    'voxel_update_total': v['voxel_update_total'],
                    'voxel_source_total': v['voxel_source_total'],
                    'voxel_update_n_window': v['voxel_update_n_window'],
                    'voxel_source_n_window': v['voxel_source_n_window'],
                    'voxel_rate_elapsed_sec': round(v['voxel_rate_elapsed_sec'], 3),
                    'voxel_expired_total': v['voxel_expired_total'],
                    'voxel_cells': v['voxel_cells'],
                    'sample_source': source,
                    # [T-M4] cumulative keyframe hand-off counts (live only).  The
                    # dropped total is what the real-time gate is computed from:
                    # a full keyframe_queue means the trainer fell behind the sensor.
                    'kf_offered_total': (kf or {}).get('offered', ''),
                    'kf_enqueued_total': (kf or {}).get('enqueued', ''),
                    'kf_dropped_total': (kf or {}).get('dropped_queue_full', ''),
                    'kf_queue_size': (kf or {}).get('queue_size', ''),
                })
                if self._csv_file is not None:
                    self._csv_file.flush()
            self.n_emitted += 1

    def run(self):
        while not self._stop_event.wait(self._interval):
            try:
                self.emit('periodic')
            except Exception as e:
                rospy.logwarn_throttle(5.0, '[FPS] periodic emit failed: %s', e)

    def stop(self):
        self._stop_event.set()


class DynamicVoxelMap:
    """Temporally accumulated, depth-supported dynamic candidates."""

    # contains() packs (x,y,z) voxel indices into one int64 for a vectorized
    # np.isin lookup instead of a per-point Python loop. Offset shifts each
    # axis into [0, 2*OFFSET), which needs a full OFFSET_BITS+1 field width
    # per axis -- using OFFSET_BITS as the shift instead would let values
    # with the top bit set (any non-negative key) collide with the next
    # axis's field. 21 bits/axis covers +-104km at a 0.1m voxel size, far
    # beyond any realistic SLAM scene, while 3*21=63 bits stays clear of the
    # int64 sign bit.
    _VOXEL_KEY_BITS = 20
    _VOXEL_KEY_OFFSET = 1 << _VOXEL_KEY_BITS
    _VOXEL_KEY_FIELD_BITS = _VOXEL_KEY_BITS + 1

    def __init__(self, voxel_size, min_hits, max_age_sec, min_observation_dt=0.01,
                 min_observation_span_sec=0.0, observation_window_sec=None, ordered=True):
        self.voxel_size = float(voxel_size)
        self.min_hits = max(1, int(min_hits))
        self.max_age_sec = max(0.001, float(max_age_sec))
        self.min_observation_dt = max(0.0, float(min_observation_dt))
        self.min_observation_span_sec = max(0.0, float(min_observation_span_sec))
        # Live ingestion advances the source clock monotonically, so recency
        # gating and out-of-order rejection are correct and required by the
        # FAST-LIVO2 freshness contract. Offline replay samples fixed keyframes
        # in random order, so the same voxel's observations are scattered across
        # the whole window; ordered gating would trim/reject them all and never
        # confirm. In unordered mode we accumulate distinct source-time hits over
        # the full replay and confirm on hit-count + source-time span alone.
        self.ordered = bool(ordered)
        self.observation_window_sec = max(
            0.001, float(self.max_age_sec if observation_window_sec is None else observation_window_sec)
        )
        self.cells = {}
        self.latest_observation_ts = float('-inf')
        self.last_update_wall_time = float('-inf')
        self.dropped_invalid_ts = 0
        self.accepted_out_of_order = 0
        self.dropped_out_of_order = 0
        # T-S6-1: rolling update-rate instrumentation (plan §12).
        # Rate definition (review §AW P1 fix): events / elapsed observation time
        # where elapsed = now - max(rate_start, now - window_sec); idle time in
        # the window is part of the denominator (no burst overestimate).
        self._rate_window = deque(maxlen=4096)
        self._source_rate_window = deque(maxlen=4096)
        self._rate_lock = threading.Lock()
        self._rate_start_wall = time.monotonic()
        self._last_recorded_source_ts = float('-inf')
        self.total_updates = 0
        self.total_expired_removals = 0
        self.total_source_advances = 0

    def _prune_rate_windows(self, now, window_sec):
        cutoff = now - max(0.1, float(window_sec))
        while self._rate_window and self._rate_window[0] < cutoff:
            self._rate_window.popleft()
        while self._source_rate_window and self._source_rate_window[0] < cutoff:
            self._source_rate_window.popleft()

    def _window_rate(self, times, now, window_sec):
        window_start = max(self._rate_start_wall, now - max(0.1, float(window_sec)))
        elapsed = max(1e-9, now - window_start)
        return len(times) / elapsed, window_start, elapsed

    def update_rate_hz(self, window_sec=5.0, now=None):
        """Rolling call rate of update() including idle time (T-S6-1)."""
        now = time.monotonic() if now is None else float(now)
        with self._rate_lock:
            self._prune_rate_windows(now, window_sec)
            rate, _, _ = self._window_rate(self._rate_window, now, window_sec)
            return rate

    def source_rate_hz(self, window_sec=5.0, now=None):
        """Rolling rate of accepted distinct source-time advances (T-S6-1)."""
        now = time.monotonic() if now is None else float(now)
        with self._rate_lock:
            self._prune_rate_windows(now, window_sec)
            rate, _, _ = self._window_rate(self._source_rate_window, now, window_sec)
            return rate

    def rate_stats(self, window_sec=5.0, now=None):
        now = time.monotonic() if now is None else float(now)
        with self._rate_lock:
            self._prune_rate_windows(now, window_sec)
            update_rate, window_start, elapsed = self._window_rate(self._rate_window, now, window_sec)
            source_rate, _, _ = self._window_rate(self._source_rate_window, now, window_sec)
            return {
                'voxel_update_hz': update_rate,
                'voxel_source_hz': source_rate,
                'voxel_expired_total': self.total_expired_removals,
                'voxel_cells': len(self.cells),
                'voxel_update_total': self.total_updates,
                'voxel_source_total': self.total_source_advances,
                'voxel_update_n_window': len(self._rate_window),
                'voxel_source_n_window': len(self._source_rate_window),
                'voxel_rate_window_start': window_start,
                'voxel_rate_elapsed_sec': elapsed,
                'voxel_rate_now': now,
            }

    def _trim_observations(self, cell, reference_ts):
        if not self.ordered:
            return
        cutoff = float(reference_ts) - self.observation_window_sec
        cell['observation_ts'] = [ts for ts in cell['observation_ts'] if ts >= cutoff]

    def _is_confirmed(self, cell, now_ts):
        self._trim_observations(cell, now_ts)
        observations = cell['observation_ts']
        if len(observations) < self.min_hits:
            return False
        span = max(observations) - min(observations)
        if span < self.min_observation_span_sec:
            return False
        # Recency only applies to live ingestion; replay confirms on distinct
        # source-time evidence spread across the window, not on freshness.
        if self.ordered and float(now_ts) - observations[-1] > self.max_age_sec:
            return False
        return True

    def update(self, points, observation_ts):
        observation_ts = float(observation_ts)
        if not np.isfinite(observation_ts) or observation_ts <= 0.0:
            self.dropped_invalid_ts += 1
            return False
        if self.ordered:
            # A front-end consumer needs one unambiguous source-time order. Do
            # not let randomly sampled historical frames fabricate persistence.
            if observation_ts < self.latest_observation_ts:
                self.dropped_out_of_order += 1
                return False
            self.latest_observation_ts = observation_ts
        else:
            # Replay: keep the newest source stamp seen for confirmation age /
            # publishing, but accept observations in any arrival order.
            self.accepted_out_of_order += int(observation_ts < self.latest_observation_ts)
            self.latest_observation_ts = max(self.latest_observation_ts, observation_ts)
        self.last_update_wall_time = time.monotonic()
        # T-S6-1: record every accepted update() call and source-time advance.
        with self._rate_lock:
            self.total_updates += 1
            self._rate_window.append(self.last_update_wall_time)
            if observation_ts > self._last_recorded_source_ts:
                self._last_recorded_source_ts = observation_ts
                self.total_source_advances += 1
                self._source_rate_window.append(self.last_update_wall_time)
        if len(points):
            keys = np.floor(np.asarray(points) / self.voxel_size).astype(np.int64)
            for key in np.unique(keys, axis=0):
                key = tuple(int(v) for v in key)
                cell = self.cells.setdefault(key, {
                    'hits': 0, 'observation_ts': [], 'last_observation_ts': float('-inf'),
                })
                self._trim_observations(cell, observation_ts)
                # One keyframe re-optimised many times must not fabricate hits:
                # require a distinct source time before counting another hit.
                if not any(abs(observation_ts - ts) < self.min_observation_dt
                           for ts in cell['observation_ts']):
                    cell['hits'] += 1
                    cell['last_observation_ts'] = max(cell['last_observation_ts'], observation_ts)
                    cell['observation_ts'].append(observation_ts)
        if self.ordered:
            stale = [key for key, cell in self.cells.items()
                     if self.latest_observation_ts - cell['last_observation_ts'] > self.max_age_sec]
            for key in stale:
                del self.cells[key]
            self.total_expired_removals += len(stale)
        return True

    def confirmed(self, now_ts):
        now_ts = float(now_ts)
        keys = [key for key, cell in self.cells.items() if self._is_confirmed(cell, now_ts)]
        if not keys:
            return (np.empty((0, 3), dtype=np.float32), np.empty((0,), dtype=np.float32),
                    np.empty((0,), dtype=np.float32))
        centres = (np.asarray(keys, dtype=np.float32) + 0.5) * self.voxel_size
        confidence = np.asarray([min(1.0, len(self.cells[key]['observation_ts']) / self.min_hits) for key in keys], dtype=np.float32)
        ages = np.asarray([max(0.0, now_ts - self.cells[key]['last_observation_ts']) for key in keys], dtype=np.float32)
        return centres, confidence, ages

    def _pack_voxel_keys(self, keys):
        offset = self._VOXEL_KEY_OFFSET
        bits = self._VOXEL_KEY_FIELD_BITS
        x = keys[:, 0].astype(np.int64) + offset
        y = keys[:, 1].astype(np.int64) + offset
        z = keys[:, 2].astype(np.int64) + offset
        return (x << (2 * bits)) | (y << bits) | z

    def contains(self, points, now_ts):
        """Return membership in temporally confirmed cells for map pruning.

        Evaluates confirmation once per occupied cell (not once per query
        point) and does the point-vs-cell membership test as a single
        vectorized np.isin call. A per-point Python loop here previously cost
        ~140ms for ~135k Gaussians, dwarfing render+backward and blocking
        real-time operation.
        """
        points = np.asarray(points, dtype=np.float32)
        if len(points) == 0:
            return np.zeros(0, dtype=bool)
        confirmed_keys = [key for key, cell in self.cells.items() if self._is_confirmed(cell, now_ts)]
        if not confirmed_keys:
            return np.zeros(len(points), dtype=bool)
        confirmed_packed = self._pack_voxel_keys(np.asarray(confirmed_keys, dtype=np.int64))
        query_keys = np.floor(points / self.voxel_size).astype(np.int64)
        query_packed = self._pack_voxel_keys(query_keys)
        return np.isin(query_packed, confirmed_packed)


def _dynamic_voxel_contains_locked(voxel_map, voxel_lock, points):
    with voxel_lock:
        if not np.isfinite(voxel_map.latest_observation_ts):
            return np.zeros(len(points), dtype=bool)
        # Source stamps do not advance during sensor stalls. Never let a
        # stale detector block online map growth indefinitely.
        if time.monotonic() - voxel_map.last_update_wall_time > voxel_map.max_age_sec:
            return np.zeros(len(points), dtype=bool)
        return voxel_map.contains(points, voxel_map.latest_observation_ts)


def _dynamic_voxel_cloud(points, confidence, age_sec, stamp, frame_id):
    """Create the documented PointCloud2 contract for FAST-LIVO2 consumers."""
    msg = PointCloud2()
    msg.header = Header(stamp=stamp, frame_id=frame_id)
    msg.height, msg.width = 1, int(len(points))
    msg.is_bigendian = False
    msg.is_dense = True
    msg.fields = [PointField('x', 0, PointField.FLOAT32, 1),
                  PointField('y', 4, PointField.FLOAT32, 1),
                  PointField('z', 8, PointField.FLOAT32, 1),
                  PointField('confidence', 12, PointField.FLOAT32, 1),
                  PointField('age_sec', 16, PointField.FLOAT32, 1)]
    msg.point_step, msg.row_step = 20, 20 * msg.width
    points = np.asarray(points, dtype=np.float32).reshape(-1, 3)
    confidence = np.asarray(confidence, dtype=np.float32).reshape(-1)
    age_sec = np.asarray(age_sec, dtype=np.float32).reshape(-1)
    if len(points) != len(confidence) or len(points) != len(age_sec):
        raise ValueError('dynamic voxel points, confidence, and age must have equal lengths')
    if not np.isfinite(points).all() or not np.isfinite(confidence).all() or not np.isfinite(age_sec).all():
        raise ValueError('dynamic voxel message cannot contain NaN or Inf')
    packed = np.zeros((msg.width, 5), dtype='<f4')
    if msg.width:
        packed[:, :3], packed[:, 3], packed[:, 4] = points, confidence, age_sec
    msg.data = packed.tobytes()
    return msg


def _select_frontend_voxels(points, confidence, ages, source_ts, now_ts, max_latency_sec):
    """Keep only cells whose individual source observation is front-end fresh."""
    latency = float(now_ts) - float(source_ts)
    if not np.isfinite(latency) or latency < 0.0 or latency > float(max_latency_sec):
        return (np.empty((0, 3), dtype=np.float32), np.empty((0,), dtype=np.float32),
                np.empty((0,), dtype=np.float32), False, latency)
    ages = np.asarray(ages, dtype=np.float32)
    keep = np.isfinite(ages) & (ages >= 0.0) & (ages + latency <= float(max_latency_sec))
    return (np.asarray(points, dtype=np.float32)[keep], np.asarray(confidence, dtype=np.float32)[keep],
            ages[keep], True, latency)


def _depth_stats(depth_np, valid_np, prefix: str):
    if not np.any(valid_np):
        return {
            f'{prefix}_depth_min': 0.0,
            f'{prefix}_depth_max': 0.0,
            f'{prefix}_depth_mean': 0.0,
        }
    vals = depth_np[valid_np]
    return {
        f'{prefix}_depth_min': float(vals.min()),
        f'{prefix}_depth_max': float(vals.max()),
        f'{prefix}_depth_mean': float(vals.mean()),
    }


def _save_lidar_depth_diagnostic_png(image_np, saved_depth, reproject_depth, path: str):
    import matplotlib.pyplot as plt

    os.makedirs(os.path.dirname(path), exist_ok=True)
    image_np = np.asarray(image_np, dtype=np.uint8)
    saved_np = None if saved_depth is None else np.asarray(saved_depth, dtype=np.float32)
    reproject_np = np.asarray(reproject_depth, dtype=np.float32)

    reproject_valid = np.isfinite(reproject_np) & (reproject_np < 1e6)
    saved_valid = None if saved_np is None else (np.isfinite(saved_np) & (saved_np < 1e6))
    overlap = reproject_valid if saved_valid is None else (reproject_valid & saved_valid)

    depth_values = []
    if saved_np is not None and np.any(saved_valid):
        depth_values.append(saved_np[saved_valid])
    if np.any(reproject_valid):
        depth_values.append(reproject_np[reproject_valid])
    if depth_values:
        all_depth = np.concatenate(depth_values)
        d_min = float(np.quantile(all_depth, 0.02))
        d_max = float(np.quantile(all_depth, 0.98))
        if d_max <= d_min:
            d_max = d_min + 1e-6
    else:
        d_min, d_max = 0.0, 1.0

    ncols = 4 if saved_np is not None else 3
    fig, axes = plt.subplots(1, ncols, figsize=(4 * ncols, 4))
    axes = np.atleast_1d(axes)
    axes[0].imshow(image_np)
    axes[0].set_title('rgb')

    ax_idx = 1
    if saved_np is not None:
        saved_show = np.ma.masked_where(~saved_valid, saved_np)
        im = axes[ax_idx].imshow(saved_show, cmap='turbo', vmin=d_min, vmax=d_max)
        axes[ax_idx].set_title('saved lidar depth')
        fig.colorbar(im, ax=axes[ax_idx], fraction=0.046, pad=0.04)
        ax_idx += 1

    reproject_show = np.ma.masked_where(~reproject_valid, reproject_np)
    im = axes[ax_idx].imshow(reproject_show, cmap='turbo', vmin=d_min, vmax=d_max)
    axes[ax_idx].set_title('reprojected depth')
    fig.colorbar(im, ax=axes[ax_idx], fraction=0.046, pad=0.04)
    ax_idx += 1

    if saved_np is not None:
        diff = np.zeros_like(reproject_np, dtype=np.float32)
        diff[overlap] = np.abs(reproject_np[overlap] - saved_np[overlap])
        vmax = max(float(np.quantile(diff[overlap], 0.95)) if np.any(overlap) else 0.0, 1e-6)
        diff_show = np.ma.masked_where(~overlap, diff)
        im = axes[ax_idx].imshow(diff_show, cmap='magma', vmin=0.0, vmax=vmax)
        axes[ax_idx].set_title('abs depth diff')
        fig.colorbar(im, ax=axes[ax_idx], fraction=0.046, pad=0.04)
    else:
        axes[ax_idx].imshow(reproject_valid, cmap='gray', vmin=0, vmax=1)
        axes[ax_idx].set_title('reproject valid')

    for ax in axes:
        ax.axis('off')
    plt.tight_layout()
    plt.savefig(path, dpi=120)
    plt.close(fig)


def _run_lidar_depth_diagnostic(
    replay_dir: str,
    output_dir: str,
    start_keyframe: int = 0,
    max_keyframes: int = 0,
    start_pointcloud: int = 0,
    max_pointclouds: int = 0,
):
    os.makedirs(output_dir, exist_ok=True)
    entries = _load_manifest(replay_dir)
    keyframes = [e for e in entries if e.get('type') == 'keyframe']
    pointclouds = [e for e in entries if e.get('type') == 'pointcloud']

    start_keyframe = max(0, int(start_keyframe))
    start_pointcloud = max(0, int(start_pointcloud))
    keyframes = keyframes[start_keyframe:]
    pointclouds = pointclouds[start_pointcloud:]
    if max_keyframes > 0:
        keyframes = keyframes[:int(max_keyframes)]
    if max_pointclouds > 0:
        pointclouds = pointclouds[:int(max_pointclouds)]

    cloud_records = []
    for entry in pointclouds:
        path = os.path.join(replay_dir, entry['path'])
        if not os.path.exists(path):
            continue
        with np.load(path, allow_pickle=False) as data:
            ts = float(data['ts']) if 'ts' in data.files else float(entry.get('idx', 0))
        cloud_records.append({'entry': entry, 'path': path, 'ts': ts})

    if not keyframes:
        raise RuntimeError(f'No keyframes found in replay dir: {replay_dir}')
    if not cloud_records:
        raise RuntimeError(f'No pointclouds found in replay dir: {replay_dir}')

    rows = []
    for keyframe_entry in keyframes:
        kf_path = os.path.join(replay_dir, keyframe_entry['path'])
        if not os.path.exists(kf_path):
            continue
        with np.load(kf_path, allow_pickle=False) as data:
            kf = {k: data[k] for k in data.files}

        image_np = np.asarray(kf['image'], dtype=np.uint8)
        H, W = image_np.shape[:2]
        frame_idx = int(keyframe_entry.get('idx', len(rows)))
        frame_ts = float(kf['ts']) if 'ts' in kf else float(frame_idx)
        fx = float(kf['fx']) if 'fx' in kf and float(kf['fx']) > 0.0 else float(W)
        fy = float(kf['fy']) if 'fy' in kf and float(kf['fy']) > 0.0 else float(H)
        cx = float(kf['cx']) if 'cx' in kf else W * 0.5
        cy = float(kf['cy']) if 'cy' in kf else H * 0.5
        pose_np = np.asarray(kf['pose'], dtype=np.float32)
        K_np = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]], dtype=np.float32)

        nearest = min(cloud_records, key=lambda c: abs(c['ts'] - frame_ts))
        dt = abs(nearest['ts'] - frame_ts)
        with np.load(nearest['path'], allow_pickle=False) as data:
            points_np = np.asarray(data['xyz'], dtype=np.float32)

        pts_cam_np = (pose_np[:3, :3] @ points_np.T + pose_np[:3, 3:4]).T
        front_np = pts_cam_np[:, 2] > 0.0
        in_image_np = np.zeros(points_np.shape[0], dtype=bool)
        if np.any(front_np):
            uv_np = (K_np @ pts_cam_np[front_np].T).T
            uv_np = uv_np[:, :2] / uv_np[:, 2:3]
            in_front_indices = np.flatnonzero(front_np)
            in_image_np[in_front_indices] = (
                (uv_np[:, 0] >= 0.0) & (uv_np[:, 0] < W) &
                (uv_np[:, 1] >= 0.0) & (uv_np[:, 1] < H)
            )

        points_t = torch.from_numpy(points_np).float().cuda()
        pose_t = torch.from_numpy(pose_np).float().cuda()
        K_t = torch.from_numpy(K_np).float().cuda()
        reproject_depth = project_lidar_to_depth(points_t, pose_t, K_t, H, W).detach().cpu().numpy()
        saved_depth = np.asarray(kf['lidar_depth'], dtype=np.float32) if 'lidar_depth' in kf else None

        reproject_valid = np.isfinite(reproject_depth) & (reproject_depth < 1e6)
        saved_valid = None if saved_depth is None else (np.isfinite(saved_depth) & (saved_depth < 1e6))
        overlap = np.zeros((H, W), dtype=bool) if saved_valid is None else (reproject_valid & saved_valid)

        row = {
            'frame_idx': frame_idx,
            'frame_ts': frame_ts,
            'cloud_idx': int(nearest['entry'].get('idx', -1)),
            'cloud_ts': float(nearest['ts']),
            'dt': float(dt),
            'image_width': int(W),
            'image_height': int(H),
            'point_count': int(points_np.shape[0]),
            'front_points': int(front_np.sum()),
            'front_ratio': float(front_np.mean()) if points_np.shape[0] > 0 else 0.0,
            'in_image_points': int(in_image_np.sum()),
            'in_image_ratio': float(in_image_np.mean()) if points_np.shape[0] > 0 else 0.0,
            'saved_valid_px': int(saved_valid.sum()) if saved_valid is not None else 0,
            'reproject_valid_px': int(reproject_valid.sum()),
            'overlap_px': int(overlap.sum()),
            'saved_valid_ratio': float(saved_valid.mean()) if saved_valid is not None else 0.0,
            'reproject_valid_ratio': float(reproject_valid.mean()),
            'overlap_ratio': float(overlap.mean()),
        }
        row.update(_depth_stats(reproject_depth, reproject_valid, 'reproject'))
        if saved_depth is not None:
            row.update(_depth_stats(saved_depth, saved_valid, 'saved'))
        else:
            row.update({'saved_depth_min': 0.0, 'saved_depth_max': 0.0, 'saved_depth_mean': 0.0})

        if np.any(overlap):
            diff = reproject_depth[overlap] - saved_depth[overlap]
            abs_diff = np.abs(diff)
            row.update({
                'abs_diff_mean': float(abs_diff.mean()),
                'abs_diff_median': float(np.median(abs_diff)),
                'abs_diff_p90': float(np.quantile(abs_diff, 0.9)),
                'rmse': float(np.sqrt(np.mean(diff ** 2))),
            })
        else:
            row.update({'abs_diff_mean': 0.0, 'abs_diff_median': 0.0, 'abs_diff_p90': 0.0, 'rmse': 0.0})
        rows.append(row)

        png_path = os.path.join(output_dir, f'frame_{frame_idx:06d}.png')
        _save_lidar_depth_diagnostic_png(image_np, saved_depth, reproject_depth, png_path)

    csv_path = os.path.join(output_dir, 'metrics.csv')
    if rows:
        with open(csv_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    print(f'[lidar_depth_diagnostic] wrote {len(rows)} frames to {output_dir}')


# ─────────────────────────────────────────────────────────────────────────────
# S1-preflight-R1: behavioral calibration integration check
# ─────────────────────────────────────────────────────────────────────────────

def _run_s1_preflight_r1_check(check_dir, model_path, offline_replay_dir,
                                slam_args, yaml_calib, calibration, camera_provider):
    """Three-way check: yaml → calibration_record → slam_cfg.json == real Camera attrs.
    Always calls sys.exit(0 or 1). Never returns."""
    os.makedirs(check_dir, exist_ok=True)
    failures = []

    train_cams = camera_provider.get_train_cameras()
    test_cams = camera_provider.get_test_cameras()
    all_cams = list(train_cams) + list(test_cams)
    if not all_cams:
        report = {
            'overall_passed': False,
            'failures': ['no camera constructed from replay dir — ReplayCameraProvider returned empty train and test lists'],
            'provenance': {'offline_replay_dir': offline_replay_dir,
                           'exit_point': 'after ReplayCameraProvider, before ReplayPointCloudProvider / training loop'},
        }
        with open(os.path.join(check_dir, 's1_r1_report.json'), 'w') as f:
            json.dump(report, f, indent=2, sort_keys=True)
        print('[S1-R1] FAIL: no cameras constructed from replay dir')
        sys.exit(1)

    first_cam = all_cams[0]
    cam_fx = float(getattr(first_cam, 'fx', float('nan')))
    cam_fy = float(getattr(first_cam, 'fy', float('nan')))
    cam_cx = float(getattr(first_cam, 'cx', float('nan')))
    cam_cy = float(getattr(first_cam, 'cy', float('nan')))
    cam_w = int(getattr(first_cam, 'image_width_input',
                        getattr(first_cam, 'image_width', -1)))
    cam_h = int(getattr(first_cam, 'image_height_input',
                        getattr(first_cam, 'image_height', -1)))

    ri = calibration.get('renderer_intrinsics', {})
    cal_fx = float(ri.get('fx', float('nan')))
    cal_fy = float(ri.get('fy', float('nan')))
    cal_cx = float(ri.get('cx', float('nan')))
    cal_cy = float(ri.get('cy', float('nan')))

    slam_cfg_path = os.path.join(model_path, 'slam_cfg.json')
    try:
        with open(slam_cfg_path) as f:
            cfg = json.load(f)
    except Exception as e:
        failures.append(f'could not read slam_cfg.json: {e}')
        cfg = {}

    cfg_fx = float(cfg.get('fx', float('nan')))
    cfg_fy = float(cfg.get('fy', float('nan')))
    cfg_cx = float(cfg.get('cx', float('nan')))
    cfg_cy = float(cfg.get('cy', float('nan')))
    cfg_w = int(cfg.get('img_width', -1))
    cfg_h = int(cfg.get('img_height', -1))
    cfg_nested_ri = cfg.get('calibration', {}).get('renderer_intrinsics', {})
    cfg_ri_fx = float(cfg_nested_ri.get('fx', float('nan')))
    cfg_ri_fy = float(cfg_nested_ri.get('fy', float('nan')))
    cfg_ri_cx = float(cfg_nested_ri.get('cx', float('nan')))
    cfg_ri_cy = float(cfg_nested_ri.get('cy', float('nan')))

    tol = 1e-2
    def _near(a, b):
        return abs(a - b) <= tol

    for field, cam_v, cfg_v, cfg_ri_v in [
        ('fx', cam_fx, cfg_fx, cfg_ri_fx),
        ('fy', cam_fy, cfg_fy, cfg_ri_fy),
        ('cx', cam_cx, cfg_cx, cfg_ri_cx),
        ('cy', cam_cy, cfg_cy, cfg_ri_cy),
    ]:
        if not _near(cam_v, cfg_v):
            failures.append(
                f'{field}: camera={cam_v:.6f} vs slam_cfg_toplevel={cfg_v:.6f} (diff={abs(cam_v-cfg_v):.6f})')
        if not _near(cam_v, cfg_v):
            pass  # already captured above
        if not _near(cfg_v, cfg_ri_v):
            failures.append(
                f'{field}: slam_cfg_toplevel={cfg_v:.6f} vs slam_cfg_nested_renderer_intrinsics={cfg_ri_v:.6f}')
        if not _near(cam_v, cal_fx if field == 'fx' else
                     cal_fy if field == 'fy' else
                     cal_cx if field == 'cx' else cal_cy):
            cal_v = cal_fx if field == 'fx' else cal_fy if field == 'fy' else cal_cx if field == 'cx' else cal_cy
            failures.append(
                f'{field}: camera={cam_v:.6f} vs calibration_record={cal_v:.6f} (diff={abs(cam_v-cal_v):.6f})')

    if cam_w != cfg_w:
        failures.append(f'img_width: camera={cam_w} vs slam_cfg_toplevel={cfg_w}')
    if cam_h != cfg_h:
        failures.append(f'img_height: camera={cam_h} vs slam_cfg_toplevel={cfg_h}')

    if yaml_calib is not None:
        yaml_fx = float(yaml_calib.get('fx', float('nan')))
        yaml_w = float(yaml_calib.get('width', float('nan')))
        if yaml_w > 0 and cam_w > 0:
            expected = yaml_fx * (cam_w / yaml_w)
            if not _near(cam_fx, expected):
                failures.append(
                    f'double-scale check: yaml_fx={yaml_fx:.4f} * (cam_w={cam_w}/yaml_w={yaml_w:.0f})'
                    f' = {expected:.4f} != camera_fx={cam_fx:.6f}')

    cfg_str = json.dumps(cfg)
    for marker in ('458.654', '457.296', '367.215', '248.375', '"img_width": 752'):
        if marker in cfg_str:
            failures.append(f'legacy value found in slam_cfg.json: {marker!r}')

    try:
        git_hash = subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'],
            cwd=os.path.dirname(os.path.abspath(__file__)), text=True).strip()
    except Exception:
        git_hash = 'unknown'
    try:
        dirty_out = subprocess.check_output(
            ['git', 'status', '--porcelain'],
            cwd=os.path.dirname(os.path.abspath(__file__)), text=True).strip()
        dirty = bool(dirty_out)
    except Exception:
        dirty = None
    try:
        import torch as _torch
        gpu = _torch.cuda.get_device_name(0) if _torch.cuda.is_available() else 'cpu'
    except Exception:
        gpu = 'unknown'

    overall_passed = len(failures) == 0
    report = {
        'overall_passed': overall_passed,
        'failures': failures,
        'values': {
            'camera_construction': {
                'fx': cam_fx, 'fy': cam_fy, 'cx': cam_cx, 'cy': cam_cy,
                'width': cam_w, 'height': cam_h,
            },
            'calibration_record_renderer_intrinsics': {
                'fx': cal_fx, 'fy': cal_fy, 'cx': cal_cx, 'cy': cal_cy,
            },
            'slam_cfg_toplevel': {
                'fx': cfg_fx, 'fy': cfg_fy, 'cx': cfg_cx, 'cy': cfg_cy,
                'width': cfg_w, 'height': cfg_h,
            },
            'slam_cfg_nested_renderer_intrinsics': {
                'fx': cfg_ri_fx, 'fy': cfg_ri_fy, 'cx': cfg_ri_cx, 'cy': cfg_ri_cy,
            },
        },
        'provenance': {
            'command': ' '.join(sys.argv),
            'git_commit_hash': git_hash,
            'dirty': dirty,
            'seed': getattr(slam_args, 'seed', None),
            'gpu': gpu,
            'offline_replay_dir': offline_replay_dir,
            'n_train_cameras': len(list(train_cams)),
            'n_test_cameras': len(list(test_cams)),
            'manifest_path': os.path.join(offline_replay_dir, 'manifest.jsonl'),
            'exit_point': 'after ReplayCameraProvider construction, before ReplayPointCloudProvider / training loop',
        },
    }

    report_path = os.path.join(check_dir, 's1_r1_report.json')
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2, sort_keys=True)

    status = 'PASS' if overall_passed else 'FAIL'
    print(f'[S1-R1] {status}: camera fx={cam_fx:.4f} cfg_fx={cfg_fx:.4f} '
          f'cal_fx={cal_fx:.4f} width={cam_w} failures={len(failures)}')
    print(f'[S1-R1] report written to: {report_path}')
    sys.exit(0 if overall_passed else 1)


# ─────────────────────────────────────────────────────────────────────────────
# 辅助：保存高斯点云（替代原来的 scene.save）
# ─────────────────────────────────────────────────────────────────────────────

def _save_gaussians(gaussians: GaussianModel, model_path: str, iteration: int):
    """保存当前 Gaussian 参数到 ply 文件，路径与原始 Scene.save 一致。"""
    point_cloud_path = os.path.join(
        model_path, "point_cloud", f"iteration_{iteration}"
    )
    os.makedirs(point_cloud_path, exist_ok=True)
    gaussians.save_ply(os.path.join(point_cloud_path, "point_cloud.ply"))


def _numpy_rgb_to_ros_image(image_np: np.ndarray, frame_id: str = "") -> RosImage:
    """Build a sensor_msgs/Image directly from an RGB uint8 array."""
    if image_np.dtype != np.uint8:
        image_np = image_np.astype(np.uint8)

    image_np = np.ascontiguousarray(image_np)
    ros_image = RosImage()
    ros_image.header.stamp = rospy.Time.now()
    ros_image.header.frame_id = frame_id
    ros_image.height = int(image_np.shape[0])
    ros_image.width = int(image_np.shape[1])
    ros_image.encoding = "rgb8"
    ros_image.is_bigendian = 0
    ros_image.step = int(image_np.shape[1] * image_np.shape[2])
    ros_image.data = image_np.tobytes()
    return ros_image


# ─────────────────────────────────────────────────────────────────────────────
# 辅助：从 yaml 加载相机参数（可选）
# ─────────────────────────────────────────────────────────────────────────────

def _load_calib_yaml(path: str) -> dict:
    """
    读取标定 yaml，返回包含 fx/fy/cx/cy/width/height 以及可选
    T_lidar_camera 的字典。yaml 格式示例：

        intrinsics:
          fx: 458.654
          fy: 457.296
          cx: 367.215
          cy: 248.375
          width: 752
          height: 480
        T_lidar_camera:          # 可选，LiDAR→Camera 的 4×4 外参
          - [0.9999, -0.0012,  0.0142,  0.0523]
          - [0.0013,  0.9999, -0.0078, -0.0270]
          - [-0.0142, 0.0078,  0.9999,  0.1203]
          - [0.0,     0.0,     0.0,     1.0   ]
    """
    import yaml
    with open(path) as f:
        cfg = yaml.safe_load(f)
    result = {}
    if 'intrinsics' in cfg:
        intr = cfg['intrinsics']
        result.update({
            'fx': float(intr['fx']), 'fy': float(intr['fy']),
            'cx': float(intr['cx']), 'cy': float(intr['cy']),
            'width': int(intr['width']), 'height': int(intr['height']),
        })
    if 'T_lidar_camera' in cfg:
        T = np.array(cfg['T_lidar_camera'], dtype=np.float64)  # (4,4)
        # 检查旋转部分是否正交（det 应接近 1）
        det = np.linalg.det(T[:3, :3])
        if abs(det - 1.0) > 0.01:
            rospy.logwarn(f'[calib] T_lidar_camera rotation det={det:.4f}, '
                        'not orthogonal, check your calibration file!')
        result['T_lidar_camera'] = T
        rospy.loginfo(f'[camera] fx, fy, cx, cy loaded from yaml:\n{result}')
    return result


# ─────────────────────────────────────────────────────────────────────────────
# training_report（改动：scene 参数拆分为 gaussians + camera_provider）
# ─────────────────────────────────────────────────────────────────────────────

def _append_eval_log_row(eval_log_path, iteration, split, partition, l1, psnr, n_cameras, n_pixels):
    if not eval_log_path:
        return
    directory = os.path.dirname(eval_log_path) or "."
    os.makedirs(directory, exist_ok=True)
    file_exists = os.path.exists(eval_log_path)
    fieldnames = ['iteration', 'split', 'partition', 'l1', 'psnr', 'n_cameras', 'n_pixels']
    with open(eval_log_path, 'a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow({
            'iteration': int(iteration),
            'split': split,
            'partition': partition,
            'l1': float(l1),
            'psnr': float(psnr),
            'n_cameras': int(n_cameras),
            'n_pixels': int(n_pixels),
        })


def _append_eval_log_full_row(eval_log_path, iteration, split, partition,
                              l1, psnr, ssim_val, lpips_val, n_cameras, n_pixels):
    """C-15.2-a: append to eval_log_full.csv (adds ssim/lpips columns).

    Schema: iteration,split,partition,l1,psnr,ssim,lpips,n_cameras,n_pixels.
    Never touches the legacy eval_log.csv (which only has l1/psnr columns).
    """
    if not eval_log_path:
        return
    directory = os.path.dirname(eval_log_path) or "."
    os.makedirs(directory, exist_ok=True)
    file_exists = os.path.exists(eval_log_path)
    fieldnames = ['iteration', 'split', 'partition', 'l1', 'psnr', 'ssim', 'lpips',
                  'n_cameras', 'n_pixels']
    with open(eval_log_path, 'a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow({
            'iteration': int(iteration),
            'split': split,
            'partition': partition,
            'l1': float(l1),
            'psnr': float(psnr),
            'ssim': float(ssim_val) if ssim_val is not None else '',
            'lpips': float(lpips_val) if lpips_val is not None else '',
            'n_cameras': int(n_cameras),
            'n_pixels': int(n_pixels),
        })


WALL_EVAL_FRAME_FIELDS = ('tag', 'iteration', 'split', 'uid', 'header_ts',
                          'psnr', 'ssim', 'lpips', 'n_gaussians')


# [T-M1, plan 12.8.23.1 item 2] per-frame evaluation rows, keyed so cross-run
# pairing can be done on the RGB digest instead of a per-process uid.
EVAL_FRAME_FIELDS = ('phase', 'iteration', 'split', 'frame_uid', 'uid', 'replay_index',
                     'image_md5', 'header_ts', 'odom_header_ts', 'sync_delta_sec',
                     'psnr', 'ssim', 'lpips', 'l1', 'n_gaussians', 'n_window_at_eval')


def _append_eval_frame_rows(csv_path, rows, iteration, phase, split, n_window, n_gaussians):
    """Append one row per evaluated camera to eval_frames.csv (gated by the flag)."""
    if not csv_path or not rows:
        return
    directory = os.path.dirname(csv_path) or "."
    os.makedirs(directory, exist_ok=True)
    write_header = not os.path.exists(csv_path)
    with open(csv_path, 'a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(EVAL_FRAME_FIELDS))
        if write_header:
            writer.writeheader()
        for frame in rows:
            cam = frame['cam']
            writer.writerow({
                'phase': phase,
                'iteration': int(iteration),
                'split': split,
                'frame_uid': int(getattr(cam, 'frame_uid', getattr(cam, 'uid', -1))),
                'uid': int(getattr(cam, 'uid', -1)),
                'replay_index': int(getattr(cam, 'replay_index', -1)),
                'image_md5': str(getattr(cam, 'image_md5', '') or ''),
                'header_ts': float(getattr(cam, 'header_ts', float('nan'))),
                'odom_header_ts': float(getattr(cam, 'odom_header_ts', float('nan'))),
                'sync_delta_sec': float(getattr(cam, 'sync_delta_sec', float('nan'))),
                'psnr': float(frame['psnr']),
                'ssim': float(frame['ssim']),
                'lpips': (float(frame['lpips'])
                          if frame['lpips'] == frame['lpips'] else ''),
                'l1': float(frame['l1']),
                'n_gaussians': int(n_gaussians),
                'n_window_at_eval': int(n_window),
            })


def _append_eval_window_row(csv_path, iteration, split, partition,
                            l1, psnr, ssim_val, lpips_val, n_cameras, n_pixels):
    """Append a full-window aggregate row (plan 12.8.23.1 item 3, new calibre).

    Deliberately a different file from the 5-sample logs: averaging five
    modulo-indexed samples of a window shorter than 30 frames re-scores the same
    frame several times, so it is not a window mean.
    """
    if not csv_path:
        return
    directory = os.path.dirname(csv_path) or "."
    os.makedirs(directory, exist_ok=True)
    file_exists = os.path.exists(csv_path)
    fieldnames = ['iteration', 'split', 'partition', 'l1', 'psnr', 'ssim', 'lpips',
                  'n_cameras', 'n_pixels']
    with open(csv_path, 'a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow({
            'iteration': int(iteration),
            'split': split,
            'partition': partition,
            'l1': float(l1),
            'psnr': float(psnr),
            'ssim': float(ssim_val),
            'lpips': float(lpips_val),
            'n_cameras': int(n_cameras),
            'n_pixels': int(n_pixels),
        })


def _append_wall_eval_frame_row(csv_path, row):
    directory = os.path.dirname(csv_path) or "."
    os.makedirs(directory, exist_ok=True)
    write_header = not os.path.exists(csv_path)
    with open(csv_path, 'a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=WALL_EVAL_FRAME_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow(row)


def _append_forgetting_strata_row(csv_path, row, fieldnames):
    """T-S6-R3-F (plan.md 12.8.17): append one per-frame row to forgetting_strata.csv.

    Gated path only -- the caller invokes this exclusively from inside the
    ``if forgetting_strata_csv and config['name'] == 'test':`` block, so with
    the flag OFF this function is never called and no file is created or opened.

    ``fieldnames`` is passed in from the caller (the frozen
    ``utils.forgetting_strata.FORGETTING_FRAME_FIELDS`` tuple) so the writer and
    the pure module cannot drift apart.  Schema:
    schema,run_id,iteration,split,uid,header_ts,window_latest_ts,distance_sec,
    stratum,psnr,ssim,n_gaussians,map_epoch.
    """
    if not csv_path:
        return
    directory = os.path.dirname(csv_path) or "."
    os.makedirs(directory, exist_ok=True)
    file_exists = os.path.exists(csv_path)
    with open(csv_path, 'a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(fieldnames))
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)


@torch.no_grad()
def training_report(
    tb_writer,
    iteration: int,
    Ll1,
    loss,
    l1_loss_fn,
    elapsed: float,
    testing_iterations,
    gaussians: GaussianModel,       # ← 原来是 scene : Scene
    camera_provider: CameraProvider, # ← 原来从 scene 里取相机
    renderFunc,
    renderArgs,
    gaussians_lock,
    eval_log_path=None,
    eval_log_full_path=None,
    forgetting_strata_csv=None,
    forgetting_strata_run_id=None,
    wall_eval_tag=None,
    wall_eval_frames_path=None,
    wall_eval_fast=False,
    eval_full_window=False,
    eval_frames_path=None,
    eval_window_path=None,
    eval_phase='checkpoint',
    eval_camera_sets=None,
    eval_skip_lpips=False,
    fixed_review_uids=None,
    frame_lifecycle=None,
):
    # [T-S6-R3-F, plan.md 12.8.17] forgetting_strata_csv is None => flag OFF =>
    # no writer, no per-frame work, no file.  utils.forgetting_strata is imported
    # lazily inside the gated branch below (next to the eval-log setup), so even
    # the import cost does not exist on the default path.
    # ── 标量日志（不变）──────────────────────────────────────────────────────
    if tb_writer:
        tb_writer.add_scalar('train_loss_patches/reg_loss',   Ll1.item(),  iteration)
        tb_writer.add_scalar('train_loss_patches/total_loss', loss.item(), iteration)
        tb_writer.add_scalar('iter_time',                     elapsed,     iteration)
        # 原来是 scene.gaussians.get_xyz，现在直接用 gaussians
        tb_writer.add_scalar('total_points', gaussians.get_xyz.shape[0],  iteration)

    # ── 定期验证（不变，只替换相机来源）────────────────────────────────────
    if wall_eval_tag is None and iteration not in testing_iterations:
        return

    torch.cuda.empty_cache()

    train_cams = camera_provider.get_train_cameras()   # ← 原 scene.getTrainCameras()
    test_cams  = camera_provider.get_test_cameras()    # ← 原 scene.getTestCameras()

    # 原来的 train 采样：range(5, 30, 5) 取余索引
    # 若当前窗口内相机数不足 30，用 len(train_cams) 取余保证不越界。索引本身要保留：
    # 全窗口口径下旧口径由同一批逐帧结果聚合得出，两列才不会互相漂移（plan 12.8.23.1）。
    legacy_positions = ([idx % len(train_cams) for idx in range(5, 30, 5)]
                        if train_cams else [])

    if eval_camera_sets is not None:
        # Final re-evaluation: caller-supplied sets (window / history / test), no
        # legacy 5-sample rows because the notion of "sampled indices" is undefined.
        validation_configs = [
            {'name': str(s['split']), 'cameras': list(s['cameras']),
             'legacy_positions': None,
             'window_positions': list(range(len(s['cameras'])))}
            for s in eval_camera_sets
        ]
    else:
        if eval_full_window and train_cams:
            train_group = {'name': 'train', 'cameras': list(train_cams),
                           'legacy_positions': legacy_positions,
                           'window_positions': list(range(len(train_cams)))}
        else:
            train_group = {'name': 'train',
                           'cameras': [train_cams[i] for i in legacy_positions],
                           'legacy_positions': list(range(len(legacy_positions))),
                           'window_positions': None}
        validation_configs = (
            {'name': 'test', 'cameras': test_cams,
             'legacy_positions': list(range(len(test_cams))),
             'window_positions': list(range(len(test_cams)))},
            train_group,
        )
        if fixed_review_uids and hasattr(camera_provider, 'get_cameras_by_uids'):
            # [T-M1/T-M3, plan 12.8.23.3] a frozen review set has to be scored at
            # every phase even when those frames left (or have not yet entered) the
            # window, otherwise "the same batch of UIDs" is not one batch.
            # Per-frame rows only: these numbers are not a window aggregate.
            fixed_cams = camera_provider.get_cameras_by_uids(fixed_review_uids)
            if fixed_cams:
                validation_configs = validation_configs + (
                    {'name': 'fixed_set', 'cameras': fixed_cams,
                     'legacy_positions': None, 'window_positions': None},)
    if wall_eval_tag is not None and wall_eval_fast:
        # E-S6-R3 G4: test split only, no LPIPS, so the eval interrupts training briefly.
        validation_configs = validation_configs[:1]

    for config in validation_configs:
        if not config['cameras']:
            continue

        # One entry per rendered camera.  Every aggregate written below is derived
        # from these rows, so the 5-sample and full-window calibres share numbers
        # instead of drifting apart.
        frame_rows = []

        # ── [T-S6-R3-F, plan.md 12.8.17] forgetting-strata setup (gated) ──────
        # OFF (forgetting_strata_csv is None) => this whole block is skipped:
        # no import, no window scan, no writer, no file.
        _fs_enabled = bool(forgetting_strata_csv) and (config['name'] == 'test')
        _fs_path = None
        _fs_tools = None
        _fs_window_latest_ts = None
        if _fs_enabled:
            # Lazy import: only loaded when the flag actually turned the path on.
            from utils import forgetting_strata as _fs_tools
            _fs_path = forgetting_strata_csv
            # window_latest_ts = max(cam.header_ts) over ONE snapshot of the
            # training window (plan.md 12.8.17 / spec).  train_cams was taken
            # once per checkpoint at the top of this function, so every test
            # frame scored in this checkpoint is bucketed against this single
            # denominator.  Header-stamp clock (seconds), never time.time().
            _fs_window_latest_ts = _fs_tools.window_latest_ts(train_cams)
            if _fs_window_latest_ts is None:
                # No usable header_ts in the window => cannot stratify; emit no
                # rows (never fall back to wall time).
                _fs_enabled = False

        for idx, viewpoint in enumerate(config['cameras']):
            # 原来是 renderFunc(viewpoint, scene.gaussians, *renderArgs)
            with gaussians_lock:
                render_pkg = renderFunc(viewpoint, gaussians, *renderArgs)
            image    = torch.clamp(render_pkg["render"], 0.0, 1.0).to("cuda")
            gt_image = torch.clamp(viewpoint.original_image.to("cuda"), 0.0, 1.0)

            # TensorBoard 图像（不变）
            if tb_writer and idx < 5:
                from utils.general_utils import colormap
                depth = render_pkg["surf_depth"]
                depth = depth / depth.max()
                depth = colormap(depth.cpu().numpy()[0], cmap='turbo')
                tb_writer.add_images(
                    config['name'] + f"_view_{viewpoint.image_name}/depth",
                    depth[None], global_step=iteration)
                tb_writer.add_images(
                    config['name'] + f"_view_{viewpoint.image_name}/render",
                    image[None], global_step=iteration)
                try:
                    rend_alpha  = render_pkg['rend_alpha']
                    rend_normal = render_pkg["rend_normal"] * 0.5 + 0.5
                    surf_normal = render_pkg["surf_normal"] * 0.5 + 0.5
                    tb_writer.add_images(
                        config['name'] + f"_view_{viewpoint.image_name}/rend_normal",
                        rend_normal[None], global_step=iteration)
                    tb_writer.add_images(
                        config['name'] + f"_view_{viewpoint.image_name}/surf_normal",
                        surf_normal[None], global_step=iteration)
                    tb_writer.add_images(
                        config['name'] + f"_view_{viewpoint.image_name}/rend_alpha",
                        rend_alpha[None], global_step=iteration)
                    rend_dist = colormap(render_pkg["rend_dist"].cpu().numpy()[0])
                    tb_writer.add_images(
                        config['name'] + f"_view_{viewpoint.image_name}/rend_dist",
                        rend_dist[None], global_step=iteration)
                except Exception:
                    pass
                if iteration == testing_iterations[0]:
                    tb_writer.add_images(
                        config['name'] + f"_view_{viewpoint.image_name}/ground_truth",
                        gt_image[None], global_step=iteration)

            residual_map = torch.mean(torch.abs(image - gt_image), dim=0)
            residual_threshold = torch.quantile(residual_map.detach().flatten(), 0.8)
            low_mask = residual_map <= residual_threshold
            high_mask = ~low_mask
            # C-15.2-a: SSIM / LPIPS per frame (whole-frame, same as the S1.1
            # post-hoc eval convention in scripts/s1_1_eval_ssim_lpips.py).
            ssim_frame = float(ssim(image[None], gt_image[None]))
            # [T-S6-R3-F, plan.md 12.8.17] gated per-frame forgetting-strata row.
            # Uses the already-computed per-frame psnr()/ssim_frame values; touches
            # no training state.  Skipped entirely when the flag is OFF (None).
            if _fs_enabled:
                _fs_psnr = float(psnr(image, gt_image).mean().double().item())
                _fs_header_ts = float(getattr(viewpoint, 'header_ts', float('nan')))
                _fs_distance, _fs_stratum = _fs_tools.distance_and_stratum(
                    _fs_header_ts, _fs_window_latest_ts)
                _append_forgetting_strata_row(
                    _fs_path,
                    {
                        'schema': int(_fs_tools.SCHEMA_VERSION),
                        'run_id': str(forgetting_strata_run_id or ''),
                        'iteration': int(iteration),
                        'split': config['name'],
                        'uid': int(getattr(viewpoint, 'uid', -1)),
                        'header_ts': _fs_header_ts,
                        'window_latest_ts': float(_fs_window_latest_ts),
                        'distance_sec': float(_fs_distance),
                        'stratum': _fs_stratum,
                        'psnr': _fs_psnr,
                        'ssim': float(ssim_frame),
                        'n_gaussians': int(gaussians.get_xyz.shape[0]),
                        'map_epoch': int(getattr(gaussians, 'map_epoch', 0)),
                    },
                    _fs_tools.FORGETTING_FRAME_FIELDS,
                )
            if ((wall_eval_tag is not None and wall_eval_fast)
                    or eval_skip_lpips):
                # lpipsPyTorch rebuilds the VGG feature network on every call
                # (~1 s/frame), so a whole-history re-evaluation opts out; PSNR and
                # SSIM are the T-M1/T-M3/T-M4 criteria.
                lpips_frame = float('nan')
            else:
                lpips_frame = float(lpips_fn(image[None] * 2 - 1, gt_image[None] * 2 - 1,
                                             net_type='vgg'))
            if wall_eval_tag is not None and wall_eval_frames_path:
                _append_wall_eval_frame_row(wall_eval_frames_path, {
                    'tag': wall_eval_tag,
                    'iteration': int(iteration),
                    'split': config['name'],
                    'uid': int(getattr(viewpoint, 'uid', -1)),
                    'header_ts': float(getattr(viewpoint, 'header_ts', float('nan'))),
                    'psnr': float(psnr(image, gt_image).mean().double().item()),
                    'ssim': float(ssim_frame),
                    'lpips': float(lpips_frame),
                    'n_gaussians': int(gaussians.get_xyz.shape[0]),
                })
            frame_parts = {}
            for partition_name, mask in [('all', torch.ones_like(residual_map, dtype=torch.bool)), ('low', low_mask), ('high', high_mask)]:
                mask_float = mask.float().unsqueeze(0)
                mask_sum = mask_float.sum()
                if mask_sum <= 0:
                    continue
                errors = torch.abs(image - gt_image)
                l1_partition = (errors * mask_float).sum() / mask_sum.clamp_min(1.0) / image.shape[0]
                mse_partition = (((image - gt_image) ** 2) * mask_float).sum() / mask_sum.clamp_min(1.0) / image.shape[0]
                psnr_partition = 20.0 * torch.log10(1.0 / torch.sqrt(mse_partition.clamp_min(1e-12)))
                # SSIM/LPIPS are whole-frame metrics; weight them by the
                # partition pixel fraction so pooled partition rows stay
                # consistent with the legacy l1/psnr partition weighting.
                frac = float(mask_sum / mask_float.numel())
                frame_parts[partition_name] = {
                    'l1': l1_partition.mean().double().item(),
                    'psnr': psnr_partition.mean().double().item(),
                    'ssim': float(ssim_frame) * frac,
                    'lpips': float(lpips_frame) * frac,
                    'n_pixels': int(mask_sum.item()),
                }

            frame = {
                'cam': viewpoint,
                'l1': float(l1_loss_fn(image, gt_image).mean().double()),
                'psnr': float(psnr(image, gt_image).mean().double()),
                'ssim': ssim_frame,
                'lpips': float(lpips_frame),
                'parts': frame_parts,
            }
            frame_rows.append(frame)
            if eval_frames_path:
                # Written per frame, not once per group: the live runner gives the
                # training process ~8 s between SIGINT and SIGKILL, so a batch write
                # at the end of a 500-frame re-evaluation would never land.
                _append_eval_frame_rows(
                    eval_frames_path, [frame], iteration,
                    wall_eval_tag if wall_eval_tag is not None else eval_phase,
                    config['name'], len(train_cams), gaussians.get_xyz.shape[0])

        def _aggregate(positions):
            """Sum per-camera values over ``positions`` in render order.

            Reproduces the pre-T-M1 accumulation exactly: same values, same order,
            same divisor (the number of sampled entries, duplicates included).
            """
            agg = {name: {'l1': 0.0, 'psnr': 0.0, 'ssim': 0.0, 'lpips': 0.0, 'n_pixels': 0}
                   for name in ('all', 'low', 'high')}
            for position in positions:
                for name, values in frame_rows[position]['parts'].items():
                    agg[name]['l1'] += values['l1']
                    agg[name]['psnr'] += values['psnr']
                    agg[name]['ssim'] += values['ssim']
                    agg[name]['lpips'] += values['lpips']
                    agg[name]['n_pixels'] += values['n_pixels']
            n = max(1, len(positions))
            return agg, n

        n_rendered = max(1, len(frame_rows))
        # The console/TensorBoard scalars stay on the whole-frame metrics, exactly
        # as before T-M1; the CSV rows below stay on the partition-weighted ones.
        l1_test    = sum(row['l1'] for row in frame_rows) / n_rendered
        psnr_test  = sum(row['psnr'] for row in frame_rows) / n_rendered
        ssim_test  = sum(row['ssim'] for row in frame_rows) / n_rendered
        lpips_test = sum(row['lpips'] for row in frame_rows) / n_rendered

        if config['legacy_positions'] is not None:
            partition_metrics, n = _aggregate(config['legacy_positions'])
            if n > 0:
                for partition_name, metrics in partition_metrics.items():
                    if metrics['n_pixels'] == 0:
                        continue
                    _append_eval_log_row(
                        eval_log_path,
                        iteration,
                        config['name'],
                        partition_name,
                        metrics['l1'] / n,
                        metrics['psnr'] / n,
                        n,
                        metrics['n_pixels'] // max(1, n),
                    )
                    _append_eval_log_full_row(
                        eval_log_full_path,
                        iteration,
                        config['name'],
                        partition_name,
                        metrics['l1'] / n,
                        metrics['psnr'] / n,
                        metrics['ssim'] / n,
                        metrics['lpips'] / n,
                        n,
                        metrics['n_pixels'] // max(1, n),
                    )

        if eval_window_path and config['window_positions']:
            window_metrics, n = _aggregate(config['window_positions'])
            for partition_name, metrics in window_metrics.items():
                if metrics['n_pixels'] == 0:
                    continue
                _append_eval_window_row(
                    eval_window_path,
                    iteration,
                    config['name'],
                    partition_name,
                    metrics['l1'] / n,
                    metrics['psnr'] / n,
                    metrics['ssim'] / n,
                    metrics['lpips'] / n,
                    n,
                    metrics['n_pixels'] // max(1, n),
                )

        if frame_lifecycle is not None:
            # An evaluation checkpoint is a natural flush point: the live runner only
            # gives the training process a few seconds between SIGINT and SIGKILL.
            frame_lifecycle.flush()

        print(f"\n[ITER {iteration}] Evaluating {config['name']}: "
              f"L1 {l1_test:.5f}  PSNR {psnr_test:.3f}  "
              f"SSIM {ssim_test:.4f}  LPIPS {lpips_test:.4f}")
        if tb_writer:
            tb_writer.add_scalar(
                config['name'] + '/loss_viewpoint - l1_loss', l1_test,   iteration)
            tb_writer.add_scalar(
                config['name'] + '/loss_viewpoint - psnr',    psnr_test, iteration)

    torch.cuda.empty_cache()


# ─────────────────────────────────────────────────────────────────────────────
# prepare_output_and_logger（不变，直接保留）
# ─────────────────────────────────────────────────────────────────────────────

def prepare_output_and_logger(args, slam_args=None, opt=None, calibration=None):
    if not args.model_path:
        unique_str = os.getenv('OAR_JOB_ID') or str(uuid.uuid4())
        args.model_path = os.path.join("./output/", unique_str[:10])

    print("Output folder: {}".format(args.model_path))
    os.makedirs(args.model_path, exist_ok=True)
    with open(os.path.join(args.model_path, "cfg_args"), 'w') as f:
        f.write(str(Namespace(**vars(args))))

    payload = {}
    if slam_args is not None:
        payload.update(vars(slam_args))
    if opt is not None:
        payload['optimization'] = {
            'iterations': getattr(opt, 'iterations', None),
            'opacity_reset_interval': getattr(opt, 'opacity_reset_interval', None),
            'densify_from_iter': getattr(opt, 'densify_from_iter', None),
            'densify_until_iter': getattr(opt, 'densify_until_iter', None),
            'densification_interval': getattr(opt, 'densification_interval', None),
            'position_lr_max_steps': getattr(opt, 'position_lr_max_steps', None),
        }
    try:
        payload['git_commit_hash'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=os.path.dirname(__file__), text=True).strip()
    except Exception:
        payload['git_commit_hash'] = 'unknown'
    # [S1-preflight] 有效标定记录：覆盖 slam_args 里加载 yaml 之前的默认值
    # （458.654 系），写入实际生效的 yaml 覆盖内参、输入尺寸、缩放比例和
    # 最终 renderer 内参，避免后续实验从 slam_cfg.json 恢复出错误标定。
    if calibration is not None:
        payload = build_slam_cfg_payload(
            vars(slam_args) if slam_args is not None else {},
            calibration=calibration,
            optimization=payload.get('optimization'),
            git_commit=payload.get('git_commit_hash'),
        )
    with open(os.path.join(args.model_path, "slam_cfg.json"), 'w') as f:
        json.dump(payload, f, indent=2, sort_keys=True)

    tb_writer = None
    if TENSORBOARD_FOUND:
        tb_writer = SummaryWriter(args.model_path)
    else:
        print("Tensorboard not available: not logging progress")
    return tb_writer


def _rewrite_slam_cfg_calibration(model_path, slam_args, opt, calibration):
    """Rewrite slam_cfg.json after the effective calibration is finalized.

    Used by the online path once the first frame reveals the actual input
    image size; the initial record (written before any data arrived) did not
    yet know the input size / scale.  Keeps git_commit_hash and the
    optimization section intact.
    """
    cfg_path = os.path.join(model_path, 'slam_cfg.json')
    if not os.path.exists(cfg_path):
        return
    payload = {}
    with open(cfg_path, 'r', encoding='utf-8') as f:
        payload = json.load(f)
    optimization = payload.get('optimization')
    git_commit = payload.get('git_commit_hash', 'unknown')
    payload = build_slam_cfg_payload(
        vars(slam_args) if slam_args is not None else {},
        calibration=calibration,
        optimization=optimization,
        git_commit=git_commit,
    )
    with open(cfg_path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, indent=2, sort_keys=True)

# ——————————————————————————————————————————————————————————————————————————————
# compute_visibility_weight（新增函数，用于计算可见性权重）
# ——————————————————————————————————————————————————————————————————————————————

def compute_visibility_weight(
    gaussian_depth,   # (H, W)
    lidar_depth,      # (H, W)
    epsilon=0.1
):
    """
    gaussian_depth: 渲染出来的深度
    lidar_depth: LiDAR投影深度
    """

    valid = (lidar_depth < 1e6) & torch.isfinite(lidar_depth)  # 有效像素

    # 遮挡判断
    occluded = gaussian_depth > (lidar_depth + epsilon)

    weight = torch.ones_like(gaussian_depth)

    # 被遮挡的地方降低权重
    weight[valid & occluded] = 0.1

    return weight

# ─────────────────────────────────────────────────────────────────────────────
# training()  ← 改动最集中的地方
# ─────────────────────────────────────────────────────────────────────────────

def training(dataset, opt, pipe, testing_iterations, saving_iterations,
             checkpoint_iterations, checkpoint, slam_args):
    """
    Parameters
    ----------
    dataset, opt, pipe          : 与原始 train.py 完全相同
    testing_iterations, ...     : 与原始 train.py 完全相同
    slam_args                   : 新增，包含相机参数和 SLAM 配置
                                  (Namespace with fx/fy/cx/cy/img_width/
                                   img_height/window_size/test_every/calib_yaml)
    """

    # ── [改动 1] ROS 节点初始化 ───────────────────────────────────────────────
    # 原 train.py 没有 rospy，这里初始化 ROS 节点。
    # anonymous=False 保证节点名固定，方便 rostopic echo 调试。
    offline_replay_dir = getattr(slam_args, 'offline_replay_dir', '')
    if offline_replay_dir:
        _install_offline_rospy_fallbacks()
    else:
        rospy.init_node('slam_2dgs_train', anonymous=False)

    # ── [改动 2] 解析相机参数（yaml > 命令行默认值）───────────────────────────
    # 原 train.py 没有相机参数，全部从 dataset 文件系统读取。
    # 现在通过 slam_args 传入，支持 yaml 覆盖。
    fx = slam_args.fx
    fy = slam_args.fy
    cx = slam_args.cx
    cy = slam_args.cy
    img_w = slam_args.img_width
    img_h = slam_args.img_height

    if slam_args.calib_yaml:
        calib = _load_calib_yaml(slam_args.calib_yaml)
        fx    = calib.get('fx',     fx)
        fy    = calib.get('fy',     fy)
        cx    = calib.get('cx',     cx)
        cy    = calib.get('cy',     cy)
        img_w = calib.get('width',  img_w)
        img_h = calib.get('height', img_h)
        rospy.loginfo('[train_slam] Intrinsics loaded from yaml: '
                      'fx=%.1f fy=%.1f cx=%.1f cy=%.1f w=%d h=%d',
                      fx, fy, cx, cy, img_w, img_h)

    # ── [S1-preflight] 记录实际生效的标定（reviewer B-3 修复）─────────────────
    # 此前 prepare_output_and_logger 用 vars(slam_args) 落盘 slam_cfg.json，
    # 写入的是加载 calib_yaml 之前的 argparse 默认值（458.654 系），与实际
    # 训练使用的 607.8 系标定不符。这里在 yaml 覆盖完成后构造有效标定记录：
    #   1. yaml 原始值（607.8 系，640x480）——绝不重复应用 scale:0.5；
    #   2. 实际输入图像尺寸（offline replay 从第一个 keyframe 反查，CPU 读取）；
    #   3. 缩放比例（输入尺寸/标定尺寸，与 scene._keyframe_to_camera 同式）；
    #   4. 最终 renderer 内参（有效值 × 缩放）。
    # online 模式在写配置时首帧尚未到达，输入尺寸记为 None，缩放来源注明为
    # 运行时逐帧自适应（不谎报未观测的数值）。
    replay_input_size = None
    if offline_replay_dir:
        replay_input_size = _peek_replay_input_size(
            offline_replay_dir,
            start_keyframe=int(getattr(slam_args, 'replay_start_keyframe', 0)),
            max_keyframes=int(getattr(slam_args, 'replay_max_keyframes', 0)),
        )
    calibration = build_calibration_record(
        fx, fy, cx, cy, img_w, img_h,
        calib_yaml=slam_args.calib_yaml if slam_args.calib_yaml else None,
        yaml_values=calib if slam_args.calib_yaml else None,
        input_size=replay_input_size,
    )
    if replay_input_size is not None:
        rospy.loginfo(
            '[train_slam] Effective calibration: input=%dx%d scale=(%.4f, %.4f) '
            'renderer fx=%.4f fy=%.4f cx=%.4f cy=%.4f',
            replay_input_size[0], replay_input_size[1],
            calibration['scale']['sx'], calibration['scale']['sy'],
            calibration['renderer_intrinsics']['fx'],
            calibration['renderer_intrinsics']['fy'],
            calibration['renderer_intrinsics']['cx'],
            calibration['renderer_intrinsics']['cy'],
        )

    # Preserve calibrated principal-point offsets in both the renderer and
    # LiDAR projection; a mismatch would corrupt depth supervision.
    cx_center = img_w * 0.5
    cy_center = img_h * 0.5
    if abs(cx - cx_center) > 2.0 or abs(cy - cy_center) > 2.0:
        rospy.logwarn(
            '[train_slam] Principal point offset detected: '
            'cx=%.2f cy=%.2f vs center=(%.2f, %.2f). '
            'The calibrated offset will be encoded in the renderer and depth K.',
            cx, cy, cx_center, cy_center,
        )

    # ── [E-S6-R3/P1] 位姿链门控：imu_fastlivo 时在写 slam_cfg.json 前解析外参并记入 slam_args
    # 默认 lidar_legacy 不读文件、不加键（slam_cfg.json 只多出 argparse 的两个默认键）。
    _pose_chain = getattr(slam_args, 'pose_chain', 'lidar_legacy')
    _T_imu_lidar = None
    if _pose_chain == 'imu_fastlivo':
        if offline_replay_dir:
            # replay 关键帧位姿是录制时已算好的 w2c（replay_bridge.py:61-63/213），不经过本链。
            raise SystemExit('--pose_chain imu_fastlivo has no effect with --offline_replay_dir '
                             '(replay poses are pre-computed w2c); refusing to run silently')
        try:
            _T_imu_lidar, _src = load_imu_lidar_extrinsic(
                fastlivo_config=getattr(slam_args, 'pose_chain_fastlivo_config', ''),
                calib_yaml=slam_args.calib_yaml or '')
        except (OSError, ValueError) as e:
            raise SystemExit(f'[pose_chain] {e}')
        slam_args.pose_chain_T_imu_lidar = _T_imu_lidar.tolist()
        slam_args.pose_chain_T_imu_lidar_source = _src
        rospy.loginfo('[pose_chain] imu_fastlivo: T_imu_lidar from %s =\n%s', _src, _T_imu_lidar)

    # ── [改动 3] 日志和输出目录（不变）──────────────────────────────────────
    # [T-M1, plan 12.8.23.1 item 3] the two legacy logs are named for what they
    # actually sample: five modulo-indexed slots of the current window, not a
    # window mean. The full-window calibre goes to its own files, never merged in.
    eval_log_path = os.path.join(dataset.model_path, "eval_log_5sample.csv")
    eval_log_full_path = os.path.join(dataset.model_path, "eval_log_5sample_metrics.csv")
    eval_full_window = bool(getattr(slam_args, 'eval_full_window', False))
    eval_window_path = (os.path.join(dataset.model_path, "eval_window_summary.csv")
                        if eval_full_window else None)
    eval_frames_path = (os.path.join(dataset.model_path, "eval_frames.csv")
                        if bool(getattr(slam_args, 'eval_frames_csv', False)) else None)
    frame_lifecycle = None
    if bool(getattr(slam_args, 'frame_lifecycle_csv', False)):
        from utils.frame_lifecycle import FrameLifecycle
        frame_lifecycle = FrameLifecycle(
            os.path.join(dataset.model_path, "frame_lifecycle.csv"),
            run_id=str(getattr(slam_args, 'frame_lifecycle_run_id', '') or ''))
    # Shared holder for the current training iteration.  It is created here (not
    # next to the FPS logger) because the camera providers need it to stamp
    # lifecycle events from their own ingest thread.
    _iteration_ref = [0]
    # [T-M1/T-M3, plan 12.8.23.3] frozen review set: one frame_uid per line, taken
    # from a pack manifest so the same physical images are scored at every phase.
    fixed_review_uids = []
    _fixed_uid_csv = str(getattr(slam_args, 'eval_fixed_uids_csv', '') or '').strip()
    if _fixed_uid_csv:
        _fixed_uid_csv = os.path.abspath(_fixed_uid_csv)
        if not os.path.isfile(_fixed_uid_csv):
            raise SystemExit('[eval_fixed_uids_csv] not found: %s' % _fixed_uid_csv)
        with open(_fixed_uid_csv, newline='') as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames or 'uid' not in reader.fieldnames:
                raise SystemExit('[eval_fixed_uids_csv] %s has no "uid" column'
                                 % _fixed_uid_csv)
            _seen = set()
            for row in reader:
                try:
                    uid = int(float(row['uid']))
                except (TypeError, ValueError):
                    continue
                if uid not in _seen:
                    _seen.add(uid)
                    fixed_review_uids.append(uid)
        print('[T-M1] fixed review set: %d uids from %s'
              % (len(fixed_review_uids), _fixed_uid_csv), flush=True)
    tb_writer = prepare_output_and_logger(dataset, slam_args=slam_args, opt=opt,
                                          calibration=calibration)
    verbose_slam_logs = bool(getattr(slam_args, 'verbose_slam_logs', False))
    enable_render_breakdown = bool(getattr(slam_args, 'enable_render_breakdown', False))
    # E-S6-R2 Task-O3: optional per-iteration CUDA-event/host-timer detail; only
    # meaningful together with the breakdown gate per the O3 pre-registration.
    enable_timing_detail = (bool(getattr(slam_args, 'enable_timing_detail', False))
                            and enable_render_breakdown)
    # E-S6-R2 Task-O2a: per-thread lock hold/wait accounting (diagnostic only).
    _lock_profile = LockHoldProfile() if enable_render_breakdown else None
    # E-S6-R2 Task-O4c: gated screenspace-buffer handling (default OFF).
    enable_reuse_screenspace_buffer = bool(getattr(slam_args, 'reuse_screenspace_buffer',
                                                   False))
    enable_screenspace_no_add = bool(getattr(slam_args, 'screenspace_buffer_no_add',
                                             False))
    # E-S6-R2 Task-O4b: in-prep call-level detail writes a separate CSV; the
    # [TIMING_DETAIL] line stays byte-identical to O4.
    enable_prep_call_detail = (bool(getattr(slam_args, 'enable_prep_call_detail', False))
                               and enable_timing_detail)
    _prep_calls_csv = getattr(slam_args, 'prep_calls_csv', 'prep_calls.csv')
    if _prep_calls_csv and not os.path.isabs(_prep_calls_csv):
        _prep_calls_csv = os.path.join(dataset.model_path, _prep_calls_csv)
    _timing_detail = (TimingDetail(
        sample_every=int(getattr(slam_args, 'timing_detail_sample_every', 4)),
        prep_call_detail=enable_prep_call_detail,
        prep_calls_csv=(_prep_calls_csv if enable_prep_call_detail else None),
        flush_every=int(getattr(slam_args, 'prep_calls_flush_every', 200)))
        if enable_timing_detail else None)
    lidar_depth_diagnostic_dir = getattr(slam_args, 'lidar_depth_diagnostic_dir', '')
    if offline_replay_dir and lidar_depth_diagnostic_dir:
        if not os.path.isabs(lidar_depth_diagnostic_dir):
            lidar_depth_diagnostic_dir = os.path.join(dataset.model_path, lidar_depth_diagnostic_dir)
        _run_lidar_depth_diagnostic(
            offline_replay_dir,
            lidar_depth_diagnostic_dir,
            start_keyframe=int(getattr(slam_args, 'replay_start_keyframe', 0)),
            max_keyframes=int(getattr(slam_args, 'replay_max_keyframes', 0)),
            start_pointcloud=int(getattr(slam_args, 'replay_start_pointcloud', 0)),
            max_pointclouds=int(getattr(slam_args, 'replay_max_pointclouds', 0)),
        )
        return
    recorder = None
    record_replay_dir = getattr(slam_args, 'record_replay_dir', '')
    if record_replay_dir:
        if not os.path.isabs(record_replay_dir):
            record_replay_dir = os.path.join(dataset.model_path, record_replay_dir)
        recorder = ReplayRecorder(record_replay_dir)

    frame_identity_probe = None
    frame_identity_probe_path = getattr(slam_args, 'frame_identity_probe_path', '')
    if frame_identity_probe_path:
        if not os.path.isabs(frame_identity_probe_path):
            frame_identity_probe_path = os.path.join(dataset.model_path,
                                                     frame_identity_probe_path)
        from utils.frame_identity_probe import FrameIdentityProbe
        frame_identity_probe = FrameIdentityProbe(
            frame_identity_probe_path,
            run_id=str(getattr(slam_args, 'frame_identity_probe_run_id', '') or ''))
        rospy.logwarn('[T-S6-R3-Q0] frame-identity probe enabled -> %s',
                      frame_identity_probe_path)

    # ── [改动 4] 创建 Gaussian 模型（不变）──────────────────────────────────
    # 原来紧接着就 scene = Scene(dataset, gaussians) 并 training_setup。
    # 现在 gaussians 只是先创建，不立刻初始化参数——等第一帧点云到来后
    # 由 PointCloudProvider._bootstrap() 调用 create_from_pcd + training_setup。
    gaussians = GaussianModel(dataset.sh_degree)

    # ── [改动 5] 共享锁：保护 gaussians 的所有写操作 ─────────────────────────
    # 训练循环里的 optimizer.step / densify_and_prune 和
    # PointCloudProvider 的 extend_xyz 都必须持有这把锁才能操作 gaussians，
    # 防止两个线程同时修改 tensor 导致 CUDA 内存错误。
    gaussians_lock = threading.Lock()
    _ema_loss_ref = [0.0]   # 提前初始化，供 PointCloudProvider 的 lambda 闭包引用

    # ── [改动 6] 从 checkpoint 恢复（逻辑不变，位置提前）────────────────────
    first_iter = 0
    if checkpoint:
        # weights_only=False: checkpoints store numpy scalars (e.g. iteration as
        # np.float64) which the PyTorch 2.6+ default (weights_only=True) rejects.
        (model_params, first_iter) = torch.load(checkpoint, weights_only=False)
        gaussians.restore(model_params, opt)
        # 从 checkpoint 恢复时 gaussians 已有参数，标记为已初始化
        # （PointCloudProvider 会跳过 _bootstrap，直接走 _extend）

    # ── [改动 7] ROS 数据桥 ──────────────────────────────────────────────────
    # 原 train.py 没有这部分。
    # SLAMDataBridge 订阅 /rgb_img + /aft_mapped_to_init + /cloud_registered，
    # 内部做时间同步，将数据放入两个队列供下方 Provider 消费。
    T_lidar_camera = np.eye(4)
    if slam_args.calib_yaml:
        calib = _load_calib_yaml(slam_args.calib_yaml)
        if 'T_lidar_camera' in calib:
            T_lidar_camera = calib['T_lidar_camera']
            rospy.loginfo('[train_slam] T_lidar_camera loaded from yaml:\n%s',
                          T_lidar_camera)
    rospy.loginfo(f'[calib] T_lidar_camera=\n{T_lidar_camera}')

    if offline_replay_dir:
        bridge = None
        replay_time_range = replay_keyframe_time_range(
            offline_replay_dir,
            start_keyframe=int(getattr(slam_args, 'replay_start_keyframe', 0)),
            max_keyframes=int(getattr(slam_args, 'replay_max_keyframes', 0)),
        )
        slam_args.replay_pointcloud_time_range = replay_time_range
        rospy.loginfo('[Replay] selected keyframe source-time range=%s', replay_time_range)
        camera_provider = ReplayCameraProvider(
            offline_replay_dir,
            window_size=slam_args.window_size,
            test_every=slam_args.test_every,
            repeat=int(getattr(slam_args, 'replay_repeat', 1)),
            max_keyframes=int(getattr(slam_args, 'replay_max_keyframes', 0)),
            start_keyframe=int(getattr(slam_args, 'replay_start_keyframe', 0)),
            ingest_every_n_iters=int(getattr(slam_args, 'replay_ingest_every_n_iters', 0)),
            max_pose_step_m=float(getattr(slam_args, 'max_pose_step_m', 0.0)),
            max_pose_rot_deg=float(getattr(slam_args, 'max_pose_rot_deg', 0.0)),
            min_pose_step_m=float(getattr(slam_args, 'min_pose_step_m', 0.0)),
            min_pose_rot_deg=float(getattr(slam_args, 'min_pose_rot_deg', 0.0)),
            frame_lifecycle=frame_lifecycle,
            evict_by_updates=bool(getattr(slam_args, 'window_evict_by_updates', False)),
        )
        s1_r1_check_dir = getattr(slam_args, 's1_r1_check_dir', '')
        if s1_r1_check_dir:
            _run_s1_preflight_r1_check(
                s1_r1_check_dir, dataset.model_path, offline_replay_dir,
                slam_args, calib if slam_args.calib_yaml else None,
                calibration, camera_provider,
            )
            # unreachable: _run_s1_preflight_r1_check always calls sys.exit()

        # C-Y2 (plan §9.13): optional multiframe LiDAR depth integration to
        # break the ~1.1% single-frame coverage ceiling.  Instantiated once for
        # offline replay; used only when --depth_source multiframe_integrated.
        _mf_integrator = None
        if (offline_replay_dir and
                str(getattr(slam_args, 'depth_source', 'single_frame')) == 'multiframe_integrated'):
            try:
                from scripts.multiframe_lidar_integrator import MultiFrameLiDARIntegrator
                _mf_integrator = MultiFrameLiDARIntegrator(
                    offline_replay_dir,
                    window_sec=float(getattr(slam_args, 'depth_integration_window_sec', 3.0)),
                    max_depth_m=float(getattr(slam_args, 'depth_integration_max_m', 15.0)),
                )
                rospy.loginfo('[C-Y2] multiframe depth integrator ready (window=%.2fs)',
                              float(getattr(slam_args, 'depth_integration_window_sec', 3.0)))
            except Exception as _mf_err:
                rospy.logwarn('[C-Y2] multiframe integrator init failed: %s', _mf_err)
                _mf_integrator = None

        # [T7] Held-out/init pointcloud isolation.  Compute the source-time
        # stamps of the held-out test cameras (the same ReplayCameraProvider
        # split that train_slam will use) and pass them to the pointcloud
        # provider, which then drops or neutralises clouds co-timed with those
        # frames.  This closes the same-time geometry/RGB leakage that review
        # O-3 / U-3 identified: previously the full 32-frame time range
        # (including held-out instants) was used to build the initial map.
        holdout_mode = str(getattr(slam_args, 'replay_holdout_cloud_mode', 'none')).lower()
        if offline_replay_dir and holdout_mode in ('exclude', 'neutral'):
            _test_cams = camera_provider.get_test_cameras()
            _holdout_ts = [float(c.ts) for c in _test_cams if getattr(c, 'ts', None) is not None]
            if not _holdout_ts:
                # T-Q1R-0 equivalent isolation: a run with --test_every 0 has no
                # test cameras, so the test-camera-driven holdout set is empty and
                # `exclude` would be a SILENT NO-OP (the leak stays open).  Fall
                # back to the frames actually scored by the prequential metric:
                # their co-timed clouds must not build the initial map.
                _mask_dir = str(getattr(slam_args, 'prequential_mask_dir', '') or '')
                _kf_dir = os.path.join(offline_replay_dir, 'keyframes')
                if _mask_dir and os.path.isdir(_mask_dir) and os.path.isdir(_kf_dir):
                    _uids = []
                    for _n in sorted(os.listdir(_mask_dir)):
                        if _n.startswith('kf') and _n.endswith('.png'):
                            try:
                                _uids.append(int(_n[2:-4]))
                            except ValueError:
                                pass
                    for _u in _uids:
                        _p = os.path.join(_kf_dir, f'{_u:06d}.npz')
                        if not os.path.exists(_p):
                            continue
                        try:
                            with np.load(_p, allow_pickle=False) as _d:
                                _t = (float(_d['header_ts']) if 'header_ts' in _d.files
                                      else float(_d['ts']))
                            _holdout_ts.append(_t)
                        except Exception:
                            pass
            setattr(slam_args, 'replay_holdout_cloud_times', _holdout_ts)
            rospy.loginfo(
                '[T7] holdout_cloud_mode=%s margin=%.3f s n_heldout=%d ts=%s',
                holdout_mode,
                float(getattr(slam_args, 'replay_holdout_cloud_margin_sec', 0.2)),
                len(_holdout_ts), [round(t, 4) for t in _holdout_ts],
            )
        else:
            setattr(slam_args, 'replay_holdout_cloud_times', [])

        # [G1-supplement] Prequential point cloud ingestion: determine first camera timestamp.
        first_camera_ts = None
        if bool(getattr(slam_args, 'prequential_point_cloud_ingest', False)):
            if hasattr(camera_provider, '_all_cameras') and camera_provider._all_cameras:
                first_camera_ts = float(camera_provider._all_cameras[0].ts)
                rospy.loginfo('[G1-prequential-pc] first_camera_ts=%.6f', first_camera_ts)
            else:
                rospy.logwarn('[G1-prequential-pc] --prequential_point_cloud_ingest=True but no cameras loaded; '
                              'falling back to non-prequential bootstrap.')

        point_provider = ReplayPointCloudProvider(
            offline_replay_dir,
            gaussians=gaussians,
            gaussians_lock=gaussians_lock,
            cameras_extent_fn=lambda: camera_provider.cameras_extent,
            opt=opt,
            slam_args=slam_args,
            max_pointclouds=int(getattr(slam_args, 'replay_max_pointclouds', 0)),
            start_pointcloud=int(getattr(slam_args, 'replay_start_pointcloud', 0)),
            skip_bootstrap=bool(getattr(slam_args, 'eval_only', False)),
            prequential_mode=bool(getattr(slam_args, 'prequential_point_cloud_ingest', False)),
            first_camera_ts=first_camera_ts,
        )
    else:
        bridge = SLAMDataBridge(T_lidar_camera=T_lidar_camera, verbose_logs=verbose_slam_logs,
                                pose_chain=_pose_chain, T_imu_lidar=_T_imu_lidar)
        camera_provider = CameraProvider(
            keyframe_queue=bridge.keyframe_queue,
            model_path=dataset.model_path,
            fx=fx, fy=fy, cx=cx, cy=cy,
            width=img_w, height=img_h,
            window_size=slam_args.window_size,
            test_every=slam_args.test_every,
            max_pose_step_m=slam_args.max_pose_step_m,
            max_pose_rot_deg=slam_args.max_pose_rot_deg,
            lidar_depth_max_dt=slam_args.lidar_depth_max_dt,
            recorder=recorder,
            frame_identity_probe=frame_identity_probe,
            frame_lifecycle=frame_lifecycle,
            iteration_ref=_iteration_ref,
            evict_by_updates=bool(getattr(slam_args, 'window_evict_by_updates', False)),
        )
        camera_provider._bridge = bridge
        point_provider = PointCloudProvider(
            pointcloud_queue=bridge.pointcloud_queue,
            gaussians=gaussians,
            gaussians_lock=gaussians_lock,
            cameras_extent_fn=lambda: camera_provider.cameras_extent,
            opt=opt,
            ema_loss_fn=lambda: _ema_loss_ref[0],
            loss_threshold=0.25,
            enable_online_extend=(not slam_args.freeze_map_after_bootstrap),
            enable_pointcloud_sampling=(not slam_args.disable_pointcloud_sampling),
            pointcloud_voxel_size=slam_args.pointcloud_voxel_size,
            pointcloud_near_keep_prob=slam_args.pointcloud_near_keep_prob,
            pointcloud_mid_keep_prob=slam_args.pointcloud_mid_keep_prob,
            pointcloud_far_keep_prob=slam_args.pointcloud_far_keep_prob,
            pointcloud_gray_keep_prob=slam_args.pointcloud_gray_keep_prob,
            pointcloud_gray_std_thresh=slam_args.pointcloud_gray_std_thresh,
            use_vectorized_dedup=slam_args.use_vectorized_dedup,
            use_exact_vectorized_dedup=slam_args.use_exact_vectorized_dedup,
            slam_args=slam_args,
            recorder=recorder,
            lock_profile=_lock_profile,
            lockfree_dedup=bool(getattr(slam_args, 'lockfree_dedup', False)),
        )

    # ── [改动 10] ROS publisher：实时渲染图预览 ──────────────────────────────
    # 原 train.py 只有 network_gui（SIBR viewer）。
    # 新增一个 ROS topic /slam_2dgs/render，可以用 rqt_image_view 实时查看。
    render_pub = None
    gt_pub = None
    lidar_overlay_pub = None
    dynamic_voxel_pub = None
    if not offline_replay_dir:
        render_pub = rospy.Publisher('/slam_2dgs/render', RosImage, queue_size=1)
        gt_pub     = rospy.Publisher('/slam_2dgs/render_gt', RosImage, queue_size=1)
        lidar_overlay_pub = rospy.Publisher('/slam_2dgs/lidar_overlay', RosImage, queue_size=1)
        if bool(getattr(slam_args, 'publish_dynamic_voxels', False)):
            dynamic_voxel_frame_id = str(getattr(slam_args, 'dynamic_voxel_frame_id', '')).strip()
            if not dynamic_voxel_frame_id:
                rospy.logerr('[dynamic_voxels] Publishing disabled: set --dynamic_voxel_frame_id to the verified FAST-LIVO2 map frame.')
            else:
                dynamic_voxel_pub = rospy.Publisher('/slam_2dgs/dynamic_voxels', PointCloud2, queue_size=1)

    # ── [改动 11] 等待第一帧点云初始化完成 ───────────────────────────────────
    # 原 train.py 这里直接开始训练循环，因为数据已经全部加载好了。
    # 现在必须等 PointCloudProvider 完成 _bootstrap（gaussians 有了初始参数），
    # 否则 render() 会在空的 gaussians 上崩溃。
    rospy.loginfo('[train_slam] Waiting for first point cloud to bootstrap gaussians...')
    # [T0] timeout 60->300：原 60s 不含 torch 冷导入耗时（实测 4--50 s 波动），
    # 导致 run_003 录制时进程在 bag 播放前就超时退出（三次复现）。
    # 该超时只影响 online 启动等待窗口，不改变任何训练/录制语义。
    # 数值来源：Coder 自定（T0 录制协议需要覆盖冷启动 + rosbag 起播延迟），非 plan.md 指定值。
    if not point_provider.wait_for_init(timeout=300.0):
        rospy.logerr('[train_slam] Timed out waiting for point cloud. '
                     'Check /cloud_registered topic.')
        return
    rospy.loginfo('[train_slam] Gaussians bootstrapped. Waiting for first camera frame...')
    if not camera_provider.wait_for_first_frame(timeout=30.0):
        rospy.logerr('[train_slam] Timed out waiting for camera frames. '
                     'Check /rgb_img and /aft_mapped_to_init topics.')
        return
    rospy.loginfo('[train_slam] Data flowing. Starting training loop.')

    # ── [S1-preflight] online 模式：首帧到达后回填实际输入图像尺寸 ──────────
    # 配置写入时首帧未到，只能记录 yaml 有效值；此时从第一个相机反查真实输入
    # 尺寸并重写 slam_cfg.json，使落盘值与相机构造实际接收的 renderer 内参一致。
    if not offline_replay_dir:
        first_cams = camera_provider.get_train_cameras()
        if not first_cams:
            first_cams = camera_provider.get_test_cameras()
        if first_cams:
            first_cam = first_cams[0]
            observed_input = (int(first_cam.image_width_input), int(first_cam.image_height_input))
            calibration = build_calibration_record(
                fx, fy, cx, cy, img_w, img_h,
                calib_yaml=slam_args.calib_yaml if slam_args.calib_yaml else None,
                yaml_values=calib if slam_args.calib_yaml else None,
                input_size=observed_input,
            )
            rospy.loginfo(
                '[train_slam] Effective calibration (observed input=%dx%d): '
                'scale=(%.4f, %.4f) renderer fx=%.4f fy=%.4f cx=%.4f cy=%.4f',
                observed_input[0], observed_input[1],
                calibration['scale']['sx'], calibration['scale']['sy'],
                calibration['renderer_intrinsics']['fx'],
                calibration['renderer_intrinsics']['fy'],
                calibration['renderer_intrinsics']['cx'],
                calibration['renderer_intrinsics']['cy'],
            )
            _rewrite_slam_cfg_calibration(dataset.model_path, slam_args, opt, calibration)

    # ── MaskedAdam 验证：确认 optimizer 类型与预期一致 ──────────────────────
    try:
        from scene.masked_adam import MaskedAdam as _MaskedAdamCls
        _is_masked = isinstance(gaussians.optimizer, _MaskedAdamCls)
    except ImportError:
        _is_masked = False

    _expected_masked = bool(getattr(slam_args, 'use_masked_adam', False))
    if _expected_masked and not _is_masked:
        rospy.logerr(
            '[train_slam] !! MaskedAdam 未生效 !! '
            'use_masked_adam=True 但 optimizer 实际类型是 %s。'
            '原因：training_setup 收到的 args 缺少 use_masked_adam 字段。'
            '检查 PointCloudProvider._training_setup_args 合并是否成功。',
            type(gaussians.optimizer).__name__,
        )
    elif _is_masked:
        rospy.loginfo('[train_slam] MaskedAdam 已启用，动量保护生效。')
    else:
        rospy.loginfo('[train_slam] 使用标准 Adam（use_masked_adam=False）。')

    # ── 背景颜色（不变）──────────────────────────────────────────────────────
    bg_color = [1, 1, 1] if dataset.white_background else [0, 0, 0]
    background = torch.tensor(bg_color, dtype=torch.float32, device="cuda")

    # CUDA 计时事件（不变）
    iter_start = torch.cuda.Event(enable_timing=True)
    iter_end   = torch.cuda.Event(enable_timing=True)

    # EMA 统计（不变）
    ema_loss_for_log   = 0.0
    ema_dist_for_log   = 0.0
    ema_normal_for_log = 0.0

    loss_log_rows = []
    loss_log_path = getattr(slam_args, 'loss_log_path', '')
    if loss_log_path:
        if not os.path.isabs(loss_log_path):
            loss_log_path = os.path.join(dataset.model_path, loss_log_path)
    else:
        loss_log_path = os.path.join(dataset.model_path, 'loss_log.csv')
    os.makedirs(os.path.dirname(loss_log_path), exist_ok=True)
    # [E-S6-R3/T-OR-1] plan §12.8.21.6 collapse metrics live here.
    prune_log_path = os.path.join(dataset.model_path, 'prune_log.csv')
    loss_plot_path = getattr(slam_args, 'loss_plot_path', '')
    if loss_plot_path and not os.path.isabs(loss_plot_path):
        loss_plot_path = os.path.join(dataset.model_path, loss_plot_path)
    loss_log_interval = max(1, int(getattr(slam_args, 'loss_log_interval', 10)))
    loss_plot_interval = int(getattr(slam_args, 'loss_plot_interval', 500))
    convergence_max_iterations = max(1, int(getattr(slam_args, 'convergence_max_iterations', 20)))
    convergence_loss_target = float(getattr(slam_args, 'convergence_loss_target', 0.05))
    convergence_psnr_target = float(getattr(slam_args, 'convergence_psnr_target', 23.0))
    convergence_min_static_pixel_ratio = min(1.0, max(0.0, float(
        getattr(slam_args, 'convergence_min_static_pixel_ratio', 0.05))))
    convergence_stop_on_pass = bool(getattr(slam_args, 'convergence_stop_on_pass', False))
    convergence_report_path = getattr(slam_args, 'convergence_report_path', '')
    if convergence_report_path and not os.path.isabs(convergence_report_path):
        convergence_report_path = os.path.join(dataset.model_path, convergence_report_path)
    if not convergence_report_path:
        convergence_report_path = os.path.join(dataset.model_path, 'convergence_report.json')
    convergence_start_iteration = first_iter + 1
    convergence_status = 'pending'
    with open(loss_log_path, 'w', newline='') as f:
        base_fields = [
            'iteration', 'loss', 'total_loss', 'l1_loss', 'dist_loss', 'normal_loss',
            'train_psnr', 'static_pixel_ratio', 'convergence_status',
            'lidar_depth_loss', 'lambda_depth', 'ema_loss', 'ema_dist', 'ema_normal',
            'view_uid', 'view_local_index', 'view_name', 'view_ts',
            'lidar_query_ts', 'lidar_cloud_ts', 'lidar_depth_dt', 'lidar_valid_pixels', 'lidar_valid_ratio',
            'depth_dynamic_mask_ratio', 'depth_dynamic_error_p90', 'depth_detection_valid_pixels',
            'dynamic_candidate_points', 'confirmed_dynamic_voxels', 'source_to_publish_latency_sec',
            'dynamic_voxel_frontend_safe',
            'dynamic_voxel_dropped_invalid_ts', 'dynamic_voxel_accepted_out_of_order',
            'robust_mask_ratio', 'dynamic_mask_ratio', 'dynamic_mask_threshold',
            'dynamic_mask_abs_threshold', 'residual_mean', 'residual_p90', 'residual_max',
            'points', 'visible_points', 'visible_ratio', 'skipped', 'skip_reason',
            'budget_tag',
            'data_wait_sec', 'render_loss_sec', 'backward_sec', 'densify_merge_sec',
            'optimizer_step_sec', 'dynamic_prune_sec', 'iter_total_sec',
            'sub_raster_sec', 'sub_unpack_sec', 'sub_lidarprep_sec', 'sub_mask_sec',
            'sub_rgbloss_sec', 'sub_psnr_sec', 'sub_ssim_sec', 'sub_reg_sec',
            'sub_depthloss_sec', 'sub_other_sec',
        ]
        if enable_render_breakdown:
            breakdown_fields = ['sub_%s_sec' % k for k in _SUB_SEGMENTS_BREAKDOWN]
            breakdown_fields.append('sub_sync_count')
            # Insert breakdown fields after sub_depthloss_sec, before voxel fields
            base_fields = base_fields[:] + breakdown_fields
        base_fields += [
            'voxel_update_hz', 'voxel_source_hz', 'voxel_expired_total', 'voxel_cells',
            'voxel_update_total', 'voxel_source_total', 'voxel_update_n_window',
            'voxel_source_n_window', 'voxel_rate_window_start', 'voxel_rate_elapsed_sec',
            'voxel_rate_now'
        ]
        writer = csv.DictWriter(f, fieldnames=base_fields)
        writer.writeheader()

    # ── T-S6-0/T-S6-1: main-loop FPS + dynamic-voxel update-rate instrumentation ──
    fps_log_interval_sec = max(0.0, float(getattr(slam_args, 'fps_log_interval_sec', 5.0)))
    fps_window_sec = max(0.1, float(getattr(slam_args, 'fps_window_sec', 5.0)))
    fps_log_path = getattr(slam_args, 'fps_log_path', 'fps_log.csv')
    if fps_log_path and not os.path.isabs(fps_log_path):
        fps_log_path = os.path.join(dataset.model_path, fps_log_path)
    fps_writer = None
    fps_csv = None
    if fps_log_path:
        os.makedirs(os.path.dirname(fps_log_path) or '.', exist_ok=True)
        fps_csv = open(fps_log_path, 'w', newline='')
        fps_writer = csv.DictWriter(fps_csv, fieldnames=[
            'wall_time', 'iteration', 'window_sec', 'fps', 'n_iters', 'n_iters_total',
            'window_elapsed_sec', 'iter_ms_mean', 'data_wait_ms_mean', 'points',
            'voxel_update_hz', 'voxel_source_hz', 'voxel_update_total', 'voxel_source_total',
            'voxel_update_n_window', 'voxel_source_n_window', 'voxel_rate_elapsed_sec',
            'voxel_expired_total', 'voxel_cells', 'sample_source',
            'kf_offered_total', 'kf_enqueued_total', 'kf_dropped_total', 'kf_queue_size'])
        fps_writer.writeheader()
    main_loop_tracker = MainLoopRateTracker(window_sec=fps_window_sec)

    residual_debug_dir = getattr(slam_args, 'residual_debug_dir', '')
    if residual_debug_dir and not os.path.isabs(residual_debug_dir):
        residual_debug_dir = os.path.join(dataset.model_path, residual_debug_dir)
    residual_debug_interval = int(getattr(slam_args, 'residual_debug_interval', 0))
    residual_debug_loss_threshold = float(getattr(slam_args, 'residual_debug_loss_threshold', 0.0))
    dynamic_mask_dir = getattr(slam_args, 'dynamic_mask_dir', '')
    if dynamic_mask_dir and not os.path.isabs(dynamic_mask_dir):
        dynamic_mask_dir = os.path.join(dataset.model_path, dynamic_mask_dir)
    dynamic_mask_interval = int(getattr(slam_args, 'dynamic_mask_interval', 0))
    dynamic_mask_load_dir = getattr(slam_args, 'dynamic_mask_load_dir', '')
    if dynamic_mask_load_dir and not os.path.isabs(dynamic_mask_load_dir):
        dynamic_mask_load_dir = os.path.join(dataset.model_path, dynamic_mask_load_dir)
    dynamic_candidate_dir = getattr(slam_args, 'dynamic_candidate_dir', '')
    if dynamic_candidate_dir and not os.path.isabs(dynamic_candidate_dir):
        dynamic_candidate_dir = os.path.join(dataset.model_path, dynamic_candidate_dir)
    dynamic_candidate_interval = int(getattr(slam_args, 'dynamic_candidate_interval', 0))
    dynamic_voxel_dir = getattr(slam_args, 'dynamic_voxel_dir', '')
    if dynamic_voxel_dir and not os.path.isabs(dynamic_voxel_dir):
        dynamic_voxel_dir = os.path.join(dataset.model_path, dynamic_voxel_dir)
    dynamic_voxel_map = DynamicVoxelMap(
        getattr(slam_args, 'dynamic_voxel_size', 0.1),
        getattr(slam_args, 'dynamic_voxel_min_hits', 3),
        getattr(slam_args, 'dynamic_voxel_max_age_sec', 0.5),
        getattr(slam_args, 'dynamic_voxel_min_observation_dt', 0.01),
        getattr(slam_args, 'dynamic_voxel_min_observation_span_sec', 0.05),
        getattr(slam_args, 'dynamic_voxel_observation_window_sec', None),
        ordered=not bool(offline_replay_dir),
    )
    dynamic_voxel_lock = threading.Lock()
    if not offline_replay_dir:
        # The ingest thread only needs an immutable numpy mask; guard voxel
        # state so concurrent training updates cannot race point insertion.
        point_provider.set_dynamic_voxel_filter(
            lambda xyz: _dynamic_voxel_contains_locked(dynamic_voxel_map, dynamic_voxel_lock, xyz)
        )

    # T-S6-0 (review §AW P1): periodic emitter records stalls as zero/low rate.
    _iteration_ref[0] = first_iter
    _last_dynvoxel_stamp = [0.0]
    metrics_logger = None
    if fps_log_interval_sec > 0:
        _kf_bridge = getattr(camera_provider, '_bridge', None)
        metrics_logger = PeriodicMetricsLogger(
            fps_log_interval_sec, main_loop_tracker, dynamic_voxel_map, fps_window_sec,
            _iteration_ref, writer=fps_writer, csv_file=fps_csv, tb_writer=tb_writer,
            kf_stats_fn=(_kf_bridge.kf_stats if _kf_bridge is not None else None))
        metrics_logger.start()
        rospy.loginfo('[FPS] tracker enabled: interval=%.1fs window=%.1fs csv=%s '
                      '(background periodic logger)', fps_log_interval_sec, fps_window_sec,
                      fps_log_path or '(disabled)')

    # ── [改动 12] 循环结构：for → while ──────────────────────────────────────
    # 原来：for iteration in range(first_iter, opt.iterations + 1)
    # 现在：while not rospy.is_shutdown()，iteration 手动自增。
    # 原因：SLAM 是在线系统，没有固定的迭代上限；
    #       同时需要能响应 Ctrl-C（rospy.is_shutdown()）。

    # C-15.2-a (plan §9.15.1/§15.2): --eval_only — load the checkpoint, run ONE
    # eval pass (SSIM/LPIPS written to eval_log_full.csv), then exit WITHOUT any
    # optimizer step or training-loop iteration.  This lets us backfill SSIM/LPIPS
    # on the existing on-group checkpoint without changing its weights.
    if bool(getattr(slam_args, 'eval_only', False)):
        if not checkpoint:
            raise SystemExit('[eval_only] requires --start_checkpoint (got None)')
        if not offline_replay_dir:
            raise SystemExit('[eval_only] requires --offline_replay_dir')
        print(f'[eval_only] one-shot eval at iteration {first_iter} '
              f'({gaussians.get_xyz.shape[0]} Gaussians); no training step.',
              flush=True)
        training_report(
            None, first_iter, torch.tensor(0.0, device='cuda'),
            torch.tensor(0.0, device='cuda'), l1_loss,
            0.0, [first_iter],
            gaussians, camera_provider,
            render, (pipe, background),
            gaussians_lock,
            eval_log_path=None,           # do not touch the 5-sample l1/psnr log
            eval_log_full_path=eval_log_full_path,
            forgetting_strata_csv=None,   # T-S6-R3-F: eval_only never stratifies
            eval_full_window=eval_full_window,
            eval_frames_path=eval_frames_path,
            eval_window_path=eval_window_path,
            eval_phase='reload',          # T-M1 A2: reload-side rows
            eval_skip_lpips=bool(getattr(slam_args, 'eval_skip_lpips', False)),
        )
        print('[eval_only] done; exiting without training.', flush=True)
        return

    # ── [T-S6-R3-Q1] prequential (sequential hold-out) evaluation setup ───────
    # Gated by --prequential_eval (default OFF).  The evaluator only reads the
    # selected camera and the current map; it never touches viewpoint_stack,
    # so the training sampling distribution is unchanged.
    prequential_eval = None
    if bool(getattr(slam_args, 'prequential_eval', False)):
        from utils.prequential_eval import (
            PrequentialEvaluator, evaluate_render_metrics, load_three_class_mask)

        def _pq_path(value):
            value = value or ''
            if value and not os.path.isabs(value):
                return os.path.join(dataset.model_path, value)
            return value or None

        _pq_mask_dir = getattr(slam_args, 'prequential_mask_dir', '') or ''
        if _pq_mask_dir and not os.path.isabs(_pq_mask_dir):
            _pq_mask_dir = os.path.join(dataset.model_path, _pq_mask_dir)
        _pq_mask_missing = str(getattr(slam_args, 'prequential_mask_missing', 'error'))

        def _prequential_eval_fn(viewpoint_cam, _iteration):
            # B-1: this function is invoked while the training lock is already
            # held (the hook sits inside ``with gaussians_lock``), so the
            # evaluation and the training forward share one map snapshot; no
            # re-acquire here or the non-reentrant lock would deadlock.
            _t_pq0 = time.time()
            with torch.no_grad():
                render_pkg = render(viewpoint_cam, gaussians, pipe, background)
                image = torch.clamp(render_pkg['render'], 0.0, 1.0)
                gt_image = torch.clamp(viewpoint_cam.original_image.cuda(), 0.0, 1.0)
                mask_np = None
                mask_source = 'none'
                if _pq_mask_dir:
                    _uid = int(getattr(viewpoint_cam, 'uid', -1))
                    try:
                        mask_np = load_three_class_mask(
                            os.path.join(_pq_mask_dir, f'kf{_uid:06d}.png'),
                            int(image.shape[1]), int(image.shape[2]))
                        mask_source = f'mdetector3:{_pq_mask_dir}'
                    except FileNotFoundError:
                        if _pq_mask_missing != 'full_only':
                            raise
                        # pilot fallback: partial mask pack (e.g. calibration-only)
                        mask_np = None
                        mask_source = 'missing_full_only'
                metrics = evaluate_render_metrics(image, gt_image, mask_np, mask_source)
                metrics['l1_full'] = float((image - gt_image).abs().mean().item())
                metrics['eval_ms'] = (time.time() - _t_pq0) * 1000.0
                metrics['map_epoch'] = int(getattr(gaussians, 'map_epoch', 0))
                metrics['n_gaussians_eval'] = int(gaussians.get_xyz.shape[0])
                metrics['snapshot_mode'] = 'training_lock'
                return metrics

        prequential_eval = PrequentialEvaluator(
            eval_fn=_prequential_eval_fn,
            csv_path=_pq_path(getattr(slam_args, 'prequential_csv', '')),
            uid_map_path=_pq_path(getattr(slam_args, 'prequential_uid_map_csv', '')),
            window_csv_path=_pq_path(getattr(slam_args, 'prequential_window_csv', '')),
            outcome_csv_path=_pq_path(getattr(slam_args, 'prequential_outcome_csv', '')),
            window_size=int(getattr(slam_args, 'prequential_window_size', 32)),
            run_id=str(getattr(slam_args, 'prequential_run_id', '') or ''),
            strict=True,
        )
        rospy.logwarn(
            '[T-S6-R3-Q1] prequential evaluation enabled: mask_dir=%s window=%d '
            'run_id=%s', _pq_mask_dir or '<none: full-only>',
            int(getattr(slam_args, 'prequential_window_size', 32)),
            str(getattr(slam_args, 'prequential_run_id', '') or ''))

    # ── [T-S6-R3-F, plan.md 12.8.17] forgetting-strata evaluation setup ───────
    # Gated by --forgetting_strata_eval (default OFF).  Mirrors the prequential
    # gate above: when OFF, forgetting_strata_csv stays None, no object/file is
    # created, and utils.forgetting_strata is never imported.
    forgetting_strata_csv = None
    forgetting_strata_run_id = None
    if bool(getattr(slam_args, 'forgetting_strata_eval', False)):
        _fs_csv_arg = getattr(slam_args, 'forgetting_strata_csv', '') or ''
        if _fs_csv_arg and not os.path.isabs(_fs_csv_arg):
            _fs_csv_arg = os.path.join(dataset.model_path, _fs_csv_arg)
        forgetting_strata_csv = _fs_csv_arg or None
        forgetting_strata_run_id = str(getattr(slam_args, 'forgetting_strata_run_id', '') or '')
        rospy.loginfo('[T-S6-R3-F] forgetting-strata evaluation enabled: csv=%s '
                      'run_id=%s', forgetting_strata_csv, forgetting_strata_run_id or '<empty>')

    iteration = first_iter
    viewpoint_stack = []

    # densify -> merge bookkeeping
    densify_since_merge = 0
    mixed_batch_step = 0
    # [T-M4, plan 12.8.23.4] iteration-budget candidates, both off by default.
    budget_allocator = BudgetAllocator(slam_args)
    if budget_allocator.priority_n > 0 or budget_allocator.replay_every > 0:
        rospy.logwarn('[T-M4] budget allocator active: new_frame_priority_n=%d '
                      'history_replay_every=%d',
                      budget_allocator.priority_n, budget_allocator.replay_every)

    # ── [改动 14] 数据等待耗时累计 ─────────────────────────────────────────
    data_wait_accum_sec = 0.0

    # E-S6-R3 G3: wall-clock-aligned eval; clock starts at the first completed iteration.
    _wall_eval_pending = sorted(float(s) for s in (getattr(slam_args, 'eval_wall_sec', None) or []))
    _wall_eval_t0 = None
    _wall_eval_frames_path = (os.path.join(dataset.model_path, 'wall_eval_frames.csv')
                              if _wall_eval_pending else None)

    # tqdm 在 SLAM 模式下只用来显示当前状态，不限制总步数
    progress_bar = tqdm(desc="SLAM-2DGS Training", unit="iter")

    while (not rospy.is_shutdown()) and (not offline_replay_dir or iteration < opt.iterations):
        _wait_start = time.time()
        iteration += 1

        # [Step2] incremental replay sliding-window: feed frames over iterations.
        # No-op unless --replay_ingest_every_n_iters > 0 (and only ReplayCameraProvider
        # implements advance(); guard with hasattr so online CameraProvider is unaffected).
        if offline_replay_dir and hasattr(camera_provider, 'advance'):
            newly_ingested_ts = camera_provider.advance(iteration)
            # [Q1-补充] Prequential point cloud ingestion: when a new frame enters
            # the training window, extend the map with all point clouds up to that
            # frame's timestamp. Only active when point_provider has prequential_mode=True.
            if newly_ingested_ts is not None and hasattr(point_provider, 'advance'):
                point_provider.advance(newly_ingested_ts)

        # ── [改动 13] 若当前窗口无相机则等待 ────────────────────────────────
        # 原来 viewpoint_stack 为空时直接从 scene 重新填充，始终有数据。
        # 现在若 ROS 数据还没到，需要等一会再试。
        _incremental_replay = bool(offline_replay_dir) and int(getattr(slam_args, 'replay_ingest_every_n_iters', 0)) > 0
        if (not viewpoint_stack) or _incremental_replay:
            viewpoint_stack = camera_provider.get_train_cameras()
            if not viewpoint_stack:
                rospy.logdebug('[train_slam] No cameras yet, sleeping...')
                time.sleep(0.02)
                data_wait_accum_sec += time.time() - _wait_start
                if _incremental_replay:
                    # Incremental replay ingest is paced by `iteration` inside
                    # advance(): decrementing here would freeze iteration at 1
                    # forever (advance() would never see iteration reach the
                    # ingest_every_n_iters threshold), deadlocking startup before
                    # the first frame arrives. Let iteration keep advancing so
                    # the ingest pacer makes progress; this costs a few counted
                    # "no-op" iterations only during the brief window-fill phase.
                    continue
                iteration -= 1   # 这次没有有效迭代，不计数（在线/静态 replay 场景）
                continue

        iter_start.record()
        # ── [改动 15] 记录本次迭代前的累计等待时间，并清零下次使用 ─────────────
        data_wait_this_iter = data_wait_accum_sec
        data_wait_accum_sec = 0.0
        _t0 = time.time()
        _sub = IterSubProfile(breakdown=enable_render_breakdown) if verbose_slam_logs else None
        _ts_bd = time.time() if (enable_render_breakdown and _sub is not None) else None


        # ── 学习率调度（不变）────────────────────────────────────────────────
        gaussians.update_learning_rate(iteration)

        if iteration % 1000 == 0:
            gaussians.oneupSHdegree()

        # ── 视角采样：默认 recent-bias；可切换 mixed-batch 调度 ─────────────
        # [T-M4, plan 12.8.23.4] the two budget candidates take precedence over the
        # default sampler; with both knobs at 0 both helpers return None immediately
        # and the chain below is exactly the pre-T-M4 path.
        _budget_tag = ''
        _forced_idx = budget_allocator.forced_index(viewpoint_stack)
        _history_cam = (budget_allocator.history_camera(camera_provider, iteration)
                        if budget_allocator.replay_every > 0 else None)
        if _history_cam is not None:
            viewpoint_cam = _history_cam
            _budget_tag = 'history'
        elif _forced_idx is not None:
            viewpoint_cam = viewpoint_stack.pop(_forced_idx)
            _budget_tag = 'priority'
        elif bool(getattr(slam_args, 'mixed_batch', False)) and len(viewpoint_stack) > 0:
            period = max(1, int(getattr(slam_args, 'mixed_batch_period', 10)))
            latest_ratio = float(getattr(slam_args, 'mixed_latest_ratio', 0.6))
            covisible_ratio = float(getattr(slam_args, 'mixed_covisible_ratio', 0.2))
            latest_slots = min(period, max(0, int(round(period * latest_ratio))))
            covisible_slots = min(period - latest_slots, max(0, int(round(period * covisible_ratio))))
            slot = mixed_batch_step % period
            latest_start = max(0, len(viewpoint_stack) - 1)
            covisible_window = max(1, int(getattr(slam_args, 'covisible_window', 8)))
            covisible_start = max(0, len(viewpoint_stack) - covisible_window)

            if slot < latest_slots:
                pick = latest_start
                schedule_tag = 'latest'
            elif slot < latest_slots + covisible_slots:
                pick = randint(covisible_start, len(viewpoint_stack) - 1)
                schedule_tag = 'covisible'
            else:
                pick = randint(0, len(viewpoint_stack) - 1)
                schedule_tag = 'global'

            viewpoint_cam = viewpoint_stack.pop(pick)
            mixed_batch_step += 1
            if bool(getattr(slam_args, 'mixed_batch_debug', False)):
                rospy.loginfo_throttle(
                    1.0,
                    '[mixed_batch] tag=%s slot=%d/%d pick=%d stack=%d',
                    schedule_tag,
                    slot,
                    period,
                    pick,
                    len(viewpoint_stack),
                )
        elif (slam_args.recent_sampling_window > 0
                and random() < slam_args.sample_recent_prob
                and len(viewpoint_stack) > 0):
            k = min(int(slam_args.recent_sampling_window), len(viewpoint_stack))
            start = len(viewpoint_stack) - k
            pick = randint(start, len(viewpoint_stack) - 1)
            viewpoint_cam = viewpoint_stack.pop(pick)
        else:
            viewpoint_cam = viewpoint_stack.pop(randint(0, len(viewpoint_stack) - 1))

        # [T-M1, plan 12.8.23.1 item 5] counts every pick, including picks the
        # visibility gate later skips; n_updates is recorded separately.
        if frame_lifecycle is not None:
            frame_lifecycle.note_selected(viewpoint_cam, iteration)
        budget_allocator.note_selected(viewpoint_cam)

        # ── [T-S6-7b] sched: lr/SH-degree update + view sampling, ending at the lock ──
        if _ts_bd is not None:
            _sub.add('sched', _ts_bd)
            _ts_bd = time.time()

        # ── [改动 14] 单一大锁：覆盖 render → backward → densify → optimizer
        # ─────────────────────────────────────────────────────────────────────
        # 根本原因：visibility_filter / radii / viewspace_point_tensor 都是在
        # render() 时按当时的点数 N 生成的 mask/tensor。如果锁在 backward() 后
        # 释放，PointCloudProvider 的摄入线程可能立刻把点数改成 N+k，导致
        # densify 里 max_radii2D[visibility_filter] 出现维度不匹配：
        #     IndexError: mask shape [N] != tensor shape [N+k]
        #
        # 修复方案：把整个"一次训练迭代"（render + loss + backward +
        # densify + optimizer.step）放进同一个 gaussians_lock 块，
        # PointCloudProvider 的 extend 必须等这个块退出后才能执行。
        # 代价是摄入线程会被短暂阻塞，但单次迭代通常 < 50ms，可以接受。
        # ── [E-S6-R2 O1] lock_wait: gaussians_lock acquire wait (additive).
        # Previously untimed gap between the ``sched`` timer and the first
        # sub-timer inside the lock; disjoint from ``sched`` and ``raster``.
        if _ts_bd is not None:
            _ts_lockw = time.time()
        with gaussians_lock:
            if _ts_bd is not None:
                _sub.add('lock_wait', _ts_lockw)
                _ts_bd = time.time()
            if _lock_profile is not None:
                _ts_train_hold0 = time.time()   # E-S6-R2 O2a: train critical section

            # ── [T-S6-R3-Q1] prequential evaluation under the SAME lock hold ──
            # B-1: evaluation and the training forward share one map snapshot;
            # the ingest thread cannot run extend in between.  run() evaluates
            # only on the frame's first selection and never touches the stack.
            if prequential_eval is not None:
                prequential_eval.run(viewpoint_cam, iteration)

            # ── forward ──────────────────────────────────────────────────────
            _ts = time.time()
            _t_render_cpu0 = time.time() if _timing_detail is not None else None
            if enable_render_breakdown and _sub is not None:
                # T-S6-7b: bracket the rasterizer CUDA call with device syncs so
                # ``raster_gpu`` measures GPU execution, not host enqueue time.
                # It is nested inside ``raster`` and therefore non-additive: see
                # _SUB_NON_ADDITIVE and IterSubProfile.close().
                _t_pre0 = time.time() if _timing_detail is not None else None
                torch.cuda.synchronize()
                if _timing_detail is not None:
                    # E-S6-R2 Task-O4: drains the previous iteration's queued GPU
                    # work; a GPU-queue effect, not render()'s own cost.
                    _timing_detail.pre_sync_wall_ms = (time.time() - _t_pre0) * 1000.0
                _t_gpu0 = time.time()
                render_pkg = render(viewpoint_cam, gaussians, pipe, background,
                                    timing_detail=_timing_detail)
                _t_post0 = time.time() if _timing_detail is not None else None
                torch.cuda.synchronize()
                if _timing_detail is not None:
                    _timing_detail.post_sync_wall_ms = (time.time() - _t_post0) * 1000.0
                _sub.t['raster_gpu'] += (time.time() - _t_gpu0) * 1000.0
            else:
                if _timing_detail is not None:
                    _timing_detail.pre_sync_wall_ms = -1.0
                    _timing_detail.post_sync_wall_ms = -1.0
                render_pkg = render(viewpoint_cam, gaussians, pipe, background,
                                    timing_detail=_timing_detail)
            if _timing_detail is not None:
                _timing_detail.render_cpu_wall_ms = (time.time() - _t_render_cpu0) * 1000.0
            if _sub is not None:
                _sub.add('raster', _ts)
                # T-S6-7b (defect A fix): ``unpack`` originally reused the
                # ``raster`` anchor, so raster's whole interval was counted
                # twice and ``other`` was understated by one raster median
                # (~7 ms on iso_w1). Re-anchor here so ``unpack`` owns the
                # tensor-unpack + visible-point reduction span alone.
                _ts = time.time()

            image                  = render_pkg["render"]
            surf_depth             = render_pkg["surf_depth"]   # (1, H, W)
            viewspace_point_tensor = render_pkg["viewspace_points"]
            visibility_filter      = render_pkg["visibility_filter"]
            radii                  = render_pkg["radii"]
            if _sub is not None:
                _sub.add('unpack', _ts)
                _ts = time.time()

            # ── [T-S6-7b] gtprep: GT upload + visible-point reduction ─────────
            gt_image = viewpoint_cam.original_image.cuda()
            total_points = gaussians.get_xyz.shape[0]
            visible_points = int(render_pkg["visibility_filter"].sum().item())
            if _sub is not None:
                _sub.inc_sync()  # visibility_filter.sum().item()
                if _ts_bd is not None:
                    _sub.add('gtprep', _ts)
                    _ts_bd = time.time()
            if verbose_slam_logs:
                rospy.logwarn('[POINTS] total=%d visible=%d ratio=%.2f',
                    total_points, visible_points, visible_points/max(total_points,1))

            visible_count = int(visibility_filter.sum().item())
            if _sub is not None:
                _sub.inc_sync()  # E-S6-R2 O1: second visibility sync (inside postgt)
            visible_ratio = visible_count / max(total_points, 1)
            skip_reason = ''
            skip_train_step = False
            if bool(getattr(slam_args, 'skip_low_visibility_frames', False)):
                min_visible_points = int(getattr(slam_args, 'min_visible_points', 100))
                min_visible_ratio = float(getattr(slam_args, 'min_visible_ratio', 0.0))
                low_visible_count = visible_count < min_visible_points
                low_visible_ratio = visible_ratio < min_visible_ratio
                skip_train_step = low_visible_count or low_visible_ratio
                if skip_train_step:
                    if low_visible_count and low_visible_ratio:
                        skip_reason = 'low_visible_points_and_ratio'
                    elif low_visible_count:
                        skip_reason = 'low_visible_points'
                    else:
                        skip_reason = 'low_visible_ratio'
                    rospy.logwarn_throttle(
                        1.0,
                        '[train_slam] Skip iter: visible=%d ratio=%.6f thresholds=(%d, %.6f).',
                        visible_count,
                        visible_ratio,
                        min_visible_points,
                        min_visible_ratio,
                    )

            if verbose_slam_logs:
                rospy.loginfo_throttle(3.0,
                    '[gt] shape=%s min=%.3f max=%.3f mean=%.3f dtype=%s',
                    viewpoint_cam.original_image.shape,
                    viewpoint_cam.original_image.min(),
                    viewpoint_cam.original_image.max(),
                    viewpoint_cam.original_image.mean(),
                    viewpoint_cam.original_image.dtype)

            # ── LiDAR 可见性权重（软遮挡过滤）────────────────────────────────
            # 用时间最近的点云投影深度图，对被遮挡像素降权
            # 时间差超过 max_dt=0.1s 时自动退化为普通 L1 loss
            # 使用当前相机的实际分辨率与生效内参（若有）来构建投影参数
            # ── [E-S6-R2 O1] postgt: previously untimed gap gtprep-end →
            # lidarprep-start (second visibility_filter.sum().item() sync,
            # skip-low-visibility logic, [POINTS]/[gt] logs). Additive and
            # disjoint from ``gtprep`` and ``lidarprep``.
            if _ts_bd is not None:
                _sub.add('postgt', _ts_bd)
                _ts_bd = time.time()
            _ts = time.time()
            cam_w = int(viewpoint_cam.image_width)
            cam_h = int(viewpoint_cam.image_height)
            fx_cam = float(getattr(viewpoint_cam, 'fx', fx))
            fy_cam = float(getattr(viewpoint_cam, 'fy', fy))

            # Camera encodes calibrated cx/cy in its 2DGS projection matrix.
            cx_cam = float(getattr(viewpoint_cam, 'cx', cam_w * 0.5))
            cy_cam = float(getattr(viewpoint_cam, 'cy', cam_h * 0.5))
            K_cam = np.array([
                [fx_cam, 0.0, cx_cam],
                [0.0, fy_cam, cy_cam],
                [0.0, 0.0, 1.0],
            ], dtype=np.float32)

            # lidar_depth = bridge.get_lidar_depth_at(
            #     query_ts=getattr(viewpoint_cam, 'ts', 0.0),
            #     pose=viewpoint_cam.world_view_transform.T.cpu().numpy(),  # world->camera
            #     K=K_cam,
            #     H=cam_h, W=cam_w,
            # )
            lidar_depth = getattr(viewpoint_cam, 'lidar_depth', None)
            if verbose_slam_logs:
                rospy.logwarn_throttle(2.0, '[LIDAR_DEPTH] bound=%s shape=%s',
                    'None' if lidar_depth is None else 'ok',
                    'N/A'  if lidar_depth is None else str(tuple(lidar_depth.shape)))
            if lidar_depth is not None:
                gd = surf_depth.squeeze(0)                    # (H, W) 渲染分辨率
                # lidar_depth 是按原始图像尺寸投影的，resize 到渲染分辨率对齐
                if lidar_depth.shape != gd.shape:
                    lidar_depth = torch.nn.functional.interpolate(
                        lidar_depth[None, None],               # (1,1,H,W)
                        size=gd.shape,
                        mode='nearest',
                    ).squeeze()                                # (H, W)
                # resize 之后再做有效像素检查和日志
                valid_mask = lidar_depth < 1e6
                if not valid_mask.any():
                    lidar_depth = None                         # 无有效像素，退化为普通 loss
                else:
                    if verbose_slam_logs:
                        rospy.loginfo_throttle(2.0,
                            '[depth] surf_depth: min=%.3f max=%.3f '
                            'lidar_depth: min=%.3f max=%.3f '
                            'valid_ratio=%.3f occluded_ratio=%.3f',
                            gd.min(), gd.max(),
                            lidar_depth[valid_mask].min(),
                            lidar_depth[valid_mask].max(),
                            valid_mask.float().mean(),
                            (gd > lidar_depth + 0.1).float().mean())

            lidar_depth_dt = float(getattr(viewpoint_cam, 'lidar_depth_dt', float('inf')))

            # C-Y2 (plan §9.13): optional multiframe-integrated depth source.
            # Replaces the sparse single-frame LiDAR projection with an
            # accumulated depth map to break the ~1.1% coverage ceiling.
            if (str(getattr(slam_args, 'depth_source', 'single_frame')) == 'multiframe_integrated'
                    and offline_replay_dir):
                if _mf_integrator is not None and hasattr(viewpoint_cam, 'ts'):
                    _mf_pose = _camera_w2c(viewpoint_cam)
                    _mf_fx = float(getattr(viewpoint_cam, 'fx', cam_w))
                    _mf_fy = float(getattr(viewpoint_cam, 'fy', cam_h))
                    _mf_cx = float(getattr(viewpoint_cam, 'cx', cam_w * 0.5))
                    _mf_cy = float(getattr(viewpoint_cam, 'cy', cam_h * 0.5))
                    _mf_depth, _mf_nc, _mf_np = _mf_integrator.integrate(
                        float(getattr(viewpoint_cam, 'ts', 0.0)),
                        _mf_pose, _mf_fx, _mf_fy, _mf_cx, _mf_cy, cam_h, cam_w)
                    if torch.isfinite(_mf_depth).any():
                        lidar_depth = _mf_depth
                        lidar_depth_dt = 0.0   # integration window already aligned
                        if verbose_slam_logs:
                            rospy.loginfo_throttle(
                                2.0, '[depth_source=multiframe] coverage=%.3f clouds=%d pts=%d',
                                torch.isfinite(_mf_depth).float().mean(),
                                _mf_nc, _mf_np)

            # if lidar_depth is not None:
            #     gd = surf_depth.squeeze(0)
            #     diff = gd - lidar_depth
            #     vis_weight = torch.exp(-diff.clamp(min=0) * 10.0)  # 软权重
            #     Ll1 = (torch.abs(image - gt_image) *
            #            vis_weight.unsqueeze(0)).mean()
            # else:
            #     Ll1 = l1_loss(image, gt_image)

            # Ll1 = l1_loss(image, gt_image)

            # loss = ((1.0 - opt.lambda_dssim) * Ll1
            #         + opt.lambda_dssim * (1.0 - ssim(image, gt_image)))

            # lambda_normal = opt.lambda_normal if iteration > 7000 else 0.0
            # lambda_dist   = opt.lambda_dist   if iteration > 3000 else 0.0

            # rend_dist    = render_pkg["rend_dist"]
            # rend_normal  = render_pkg["rend_normal"]
            # surf_normal  = render_pkg["surf_normal"]
            # normal_error = (1 - (rend_normal * surf_normal).sum(dim=0))[None]
            # normal_loss  = lambda_normal * normal_error.mean()
            # dist_loss    = lambda_dist   * rend_dist.mean()

            # total_loss = loss + dist_loss + normal_loss
            if _sub is not None:
                _sub.add('lidarprep', _ts)
            _ts = time.time()
            residual_map = torch.mean(torch.abs(image - gt_image), dim=0)
            residual_mean = residual_map.mean()
            residual_p90 = torch.quantile(residual_map.detach().flatten(), 0.9)
            residual_max = residual_map.max()
            dynamic_mask_ratio = torch.tensor(0.0, device=image.device)
            dynamic_mask_threshold = torch.tensor(0.0, device=image.device)
            dynamic_mask_abs_threshold = torch.tensor(
                float(getattr(slam_args, 'dynamic_mask_abs_threshold', 0.0)),
                device=image.device,
            )
            dynamic_mask = None
            depth_detection_valid = None
            if (bool(getattr(slam_args, 'dynamic_mask_from_residual', False)) and
                    iteration >= int(getattr(slam_args, 'dynamic_detect_from_iter', 0))):
                dynamic_mask, dynamic_mask_threshold = _build_residual_dynamic_mask(
                    residual_map,
                    float(getattr(slam_args, 'dynamic_mask_quantile', 0.7)),
                    int(getattr(slam_args, 'dynamic_mask_dilate', 5)),
                    float(dynamic_mask_abs_threshold.item()),
                )
                dynamic_mask_ratio = dynamic_mask.float().mean()

            depth_dynamic_mask_ratio = torch.tensor(0.0, device=image.device)
            depth_dynamic_error_p90 = torch.tensor(0.0, device=image.device)
            depth_detection_valid_pixels = 0
            if (bool(getattr(slam_args, 'dynamic_mask_from_depth', False)) and lidar_depth is not None and
                    lidar_depth_dt <= float(getattr(slam_args, 'lidar_depth_max_dt', 0.1)) and
                    iteration >= int(getattr(slam_args, 'dynamic_detect_from_iter', 0))):
                depth_dynamic_mask, depth_error, depth_detection_valid = _build_depth_dynamic_mask(
                    surf_depth.squeeze(0), lidar_depth,
                    getattr(slam_args, 'dynamic_depth_abs_threshold', 0.3),
                    getattr(slam_args, 'dynamic_depth_dilate', 0),
                    render_pkg['rend_alpha'].squeeze(0),
                    getattr(slam_args, 'dynamic_depth_min_alpha', 0.5),
                )
                depth_dynamic_mask_ratio = depth_dynamic_mask.float().mean()
                depth_detection_valid_pixels = int(depth_detection_valid.sum().item())
                if _sub is not None:
                    _sub.inc_sync()  # depth_detection_valid.sum().item()
                if bool(depth_detection_valid.any()):
                    depth_dynamic_error_p90 = torch.quantile(depth_error[depth_detection_valid], 0.9)
                if dynamic_mask is None:
                    dynamic_mask = depth_dynamic_mask
                else:
                    if str(getattr(slam_args, 'dynamic_mask_fuse', 'and')).lower() == 'or':
                        dynamic_mask = dynamic_mask | depth_dynamic_mask
                    else:
                        dynamic_mask = dynamic_mask & depth_dynamic_mask
                dynamic_mask_ratio = dynamic_mask.float().mean()

            # [T-B2-0, plan §11.4] 外部固定掩膜加载：完全取代实时 residual/depth
            # 门控。加载是逐像素原样拷贝（阈值固定 127.5），不参与任何重算；
            # 缺失/尺寸不符文件直接报错退出。
            if dynamic_mask_load_dir:
                dynamic_mask = _load_external_dynamic_mask(
                    dynamic_mask_load_dir,
                    int(getattr(viewpoint_cam, 'frame_uid', getattr(viewpoint_cam, 'uid', -1))),
                    residual_map.shape[0], residual_map.shape[1], image.device)
                dynamic_mask_ratio = dynamic_mask.float().mean()
                dynamic_mask_threshold = torch.tensor(0.0, device=image.device)

            # A residual mask becomes a 3D candidate only when the LiDAR
            # observation passed the time gate and shares the renderer's K.
            dynamic_candidate_points = np.empty((0, 3), dtype=np.float32)
            if (dynamic_mask is not None and lidar_depth is not None and
                    lidar_depth_dt <= float(getattr(slam_args, 'lidar_depth_max_dt', 0.1))):
                dynamic_candidate_points = _dynamic_mask_to_world_points(
                    dynamic_mask, lidar_depth, viewpoint_cam)
            # Dynamic voxels use the LiDAR sensor clock, not the potentially
            # receive-time-based training scheduler clock.
            observation_ts = float(getattr(viewpoint_cam, 'lidar_cloud_ts', float('nan')))
            if not np.isfinite(observation_ts) or observation_ts <= 0.0:
                observation_ts = float(getattr(viewpoint_cam, 'header_ts', float('nan')))
            # ── [T-S6-7b] voxupdate: nested inside the ``mask`` sub-timer ────
            if _ts_bd is not None:
                _ts_bd = time.time()
                _ts_dlw = time.time()
            with dynamic_voxel_lock:
                # ── [E-S6-R2 O1] dynlock_wait: acquire wait, nested inside
                # ``mask``/``voxupdate`` → non-additive (_SUB_NON_ADDITIVE).
                if _ts_bd is not None:
                    _sub.add('dynlock_wait', _ts_dlw)
                # Do not advance the voxel source clock on a frame with no
                # 3D evidence; otherwise an old cell would get a newer header.
                if len(dynamic_candidate_points):
                    dynamic_voxel_map.update(dynamic_candidate_points, observation_ts)
                voxel_now_ts = dynamic_voxel_map.latest_observation_ts
            if _ts_bd is not None:
                _sub.add('voxupdate', _ts_bd)
                _ts_bd = time.time()

            robust_mask_ratio = torch.tensor(1.0, device=image.device)
            if _sub is not None:
                _sub.add('mask', _ts)
            _ts = time.time()
            static_pixel_mask = torch.ones_like(residual_map, dtype=torch.bool)
            if bool(getattr(slam_args, 'exclude_dynamic_from_rgb_loss', False)) and dynamic_mask is not None:
                static_pixel_mask &= ~dynamic_mask
            if (bool(getattr(slam_args, 'robust_rgb_loss', False)) and
                    iteration >= int(getattr(slam_args, 'robust_rgb_loss_from_iter', 0))):
                robust_mode = str(getattr(slam_args, 'robust_rgb_loss_mode', 'quantile')).lower()
                if robust_mode == 'robustnerf':
                    robust_w = _build_robustnerf_weight(
                        residual_map,
                        float(getattr(slam_args, 'robustnerf_inlier_quantile', 0.5)),
                        int(getattr(slam_args, 'robustnerf_box_size', 3)),
                        int(getattr(slam_args, 'robustnerf_neighborhood', 16)),
                        float(getattr(slam_args, 'robustnerf_neighborhood_tr', 0.5)),
                    )
                    robust_mask = (robust_w.bool() & static_pixel_mask).float().unsqueeze(0)
                else:
                    robust_quantile = float(getattr(slam_args, 'robust_loss_quantile', 0.8))
                    robust_quantile = min(max(robust_quantile, 0.01), 1.0)
                    threshold = torch.quantile(residual_map.detach().flatten(), robust_quantile)
                    robust_mask = ((residual_map <= threshold) & static_pixel_mask).float().unsqueeze(0)
                robust_mask_ratio = robust_mask.mean()
                Ll1 = (torch.abs(image - gt_image) * robust_mask).sum() / robust_mask.sum().clamp_min(1.0) / image.shape[0]
            elif bool(getattr(slam_args, 'exclude_dynamic_from_rgb_loss', False)) and dynamic_mask is not None:
                static_mask = static_pixel_mask.float().unsqueeze(0)
                robust_mask_ratio = static_mask.mean()
                Ll1 = (torch.abs(image - gt_image) * static_mask).sum() / static_mask.sum().clamp_min(1.0) / image.shape[0]
            else:
                Ll1 = l1_loss(image, gt_image)
            if _sub is not None:
                _sub.add('rgbloss', _ts)
            _ts = time.time()

            # PSNR is measured on exactly the static pixels that can train the
            # map, so dynamic-mask exclusion cannot inflate a pass result.
            psnr_mask = static_pixel_mask.float().unsqueeze(0)
            static_pixel_ratio = static_pixel_mask.float().mean()
            train_mse = (((image - gt_image) ** 2) * psnr_mask).sum()
            train_mse = train_mse / psnr_mask.sum().clamp_min(1.0) / image.shape[0]
            train_psnr = 20.0 * torch.log10(1.0 / torch.sqrt(train_mse.clamp_min(1e-12)))
            if _sub is not None:
                _sub.add('psnr', _ts)
            _ts = time.time()

            # SSIM has no pixel mask API. Disable its whole-frame term when
            # static-map protection is enabled rather than leaking dynamic
            # gradients through a global structural statistic.
            lambda_dssim = 0.0 if (bool(getattr(slam_args, 'exclude_dynamic_from_rgb_loss', False)) and dynamic_mask is not None) else opt.lambda_dssim
            loss = ((1.0 - lambda_dssim) * Ll1
                    + lambda_dssim * (1.0 - ssim(image, gt_image)))
            if _sub is not None:
                _sub.add('ssim', _ts)
            _ts = time.time()

            lambda_normal_from_iter = int(getattr(slam_args, 'lambda_normal_from_iter', 7000))
            lambda_dist_from_iter = int(getattr(slam_args, 'lambda_dist_from_iter', 3000))
            lambda_normal = opt.lambda_normal if iteration > lambda_normal_from_iter else 0.0
            lambda_dist   = opt.lambda_dist   if iteration > lambda_dist_from_iter else 0.0

            rend_dist    = render_pkg["rend_dist"]
            rend_normal  = render_pkg["rend_normal"]
            surf_normal  = render_pkg["surf_normal"]
            normal_error = (1 - (rend_normal * surf_normal).sum(dim=0))[None]
            normal_loss  = lambda_normal * normal_error.mean()
            dist_loss    = lambda_dist   * rend_dist.mean()
            if bool(getattr(slam_args, 'exclude_dynamic_from_rgb_loss', False)) and dynamic_mask is not None:
                # These regularizers do not expose a pixel mask; disabling
                # them avoids reintroducing gradients in excluded regions.
                normal_loss = torch.zeros_like(normal_loss)
                dist_loss = torch.zeros_like(dist_loss)
            if _sub is not None:
                _sub.add('reg', _ts)
            _ts = time.time()

            # ── LiDAR 深度监督损失 ───────────────────────────────────────────
            # 两个作用：
            # 1. depth_loss：直接约束渲染深度和LiDAR测量值一致，修正高斯沿光线的定位
            # 2. 前期（iteration<3000）用深度初始化 dist_loss 的权重，加速收敛
            lidar_depth_loss = torch.tensor(0.0, device='cuda')
            if bool(getattr(slam_args, 'use_lidar_depth_loss', True)) and lidar_depth is not None:
                gd = surf_depth.squeeze(0)   # (H, W) 渲染深度

                valid = (lidar_depth < 1e6) & torch.isfinite(lidar_depth)    # (H, W) bool，有LiDAR测量的像素
                valid &= torch.isfinite(gd) & (render_pkg['rend_alpha'].squeeze(0) >= float(getattr(slam_args, 'dynamic_depth_min_alpha', 0.5)))
                if bool(getattr(slam_args, 'exclude_dynamic_from_rgb_loss', False)) and dynamic_mask is not None:
                    valid &= static_pixel_mask

                if valid.any():
                    # Huber loss：对外点（标定误差/动态物体）比L1更鲁棒
                    # delta=0.2m：误差<0.2m用L2，>0.2m用L1，平衡精度和鲁棒性
                    diff = gd[valid] - lidar_depth[valid]
                    delta = 0.2
                    huber = torch.where(
                        diff.abs() < delta,
                        0.5 * diff ** 2,
                        delta * (diff.abs() - 0.5 * delta)
                    )
                    lidar_depth_loss = huber.mean()

                    if verbose_slam_logs:
                        rospy.loginfo_throttle(5.0,
                            '[depth_loss] huber=%.4f valid_px=%d surf_d=[%.2f~%.2f] '
                            'lidar_d=[%.2f~%.2f]',
                            lidar_depth_loss.item(), valid.sum().item(),
                            gd[valid].min().item(), gd[valid].max().item(),
                            lidar_depth[valid].min().item(), lidar_depth[valid].max().item(),
                        )

            if _sub is not None:
                _sub.add('depthloss', _ts)

            # lambda_depth：前3000步用0.1让深度损失主导几何，之后降到0.05
            # 避免后期深度噪声干扰精细纹理优化
            lambda_depth = (
                float(getattr(slam_args, 'lidar_depth_weight_early', 0.1))
                if iteration < int(getattr(slam_args, 'lidar_depth_weight_switch_iter', 3000))
                else float(getattr(slam_args, 'lidar_depth_weight_late', 0.05))
            )

            total_loss = loss + dist_loss + normal_loss + lambda_depth * lidar_depth_loss
            convergence_iterations_observed = iteration - convergence_start_iteration + 1
            # ── [T-S6-7b] convjson: convergence decision + JSON report write ──
            if _ts_bd is not None:
                _ts_bd = time.time()
            if convergence_status == 'pending':
                if _sub is not None:
                    _sub.inc_sync()  # loss.item()
                    _sub.inc_sync()  # train_psnr.item()
                    _sub.inc_sync()  # static_pixel_ratio.item()
                convergence_status = _convergence_decision(
                    convergence_iterations_observed, convergence_max_iterations,
                    float(loss.item()), float(train_psnr.item()), float(static_pixel_ratio.item()),
                    convergence_loss_target, convergence_psnr_target,
                    convergence_min_static_pixel_ratio,
                )
            if convergence_status != 'pending' and not os.path.exists(convergence_report_path):
                os.makedirs(os.path.dirname(convergence_report_path), exist_ok=True)
                with open(convergence_report_path, 'w', encoding='utf-8') as handle:
                    json.dump({
                        'status': convergence_status,
                        'iterations_observed': convergence_iterations_observed,
                        'max_iterations': convergence_max_iterations,
                        'loss': float(loss.item()),
                        'loss_target': convergence_loss_target,
                        'train_psnr': float(train_psnr.item()),
                        'psnr_target': convergence_psnr_target,
                        'static_pixel_ratio': float(static_pixel_ratio.item()),
                        'min_static_pixel_ratio': convergence_min_static_pixel_ratio,
                        'iteration': int(iteration),
                    }, handle, indent=2, sort_keys=True)
                if _sub is not None:
                    _sub.inc_sync()  # loss.item() in JSON
                    _sub.inc_sync()  # train_psnr.item() in JSON
                    _sub.inc_sync()  # static_pixel_ratio.item() in JSON
            if _ts_bd is not None:
                _sub.add('convjson', _ts_bd)
            _t1 = time.time()

            if not skip_train_step:
                # ── backward ─────────────────────────────────────────────────
                if _timing_detail is not None:
                    _timing_detail.evt_backward_start.record()
                total_loss.backward()
                if _timing_detail is not None:
                    _timing_detail.evt_backward_end.record()
                _t2 = time.time()
                iter_end.record()

                # ── EMA（锁内计算，依赖 loss.item() 在 backward 之后）──────
                ema_loss_for_log   = 0.4 * loss.item()        + 0.6 * ema_loss_for_log
                _ema_loss_ref[0]   = ema_loss_for_log          # 同步给收敛保护读取
                ema_dist_for_log   = 0.4 * dist_loss.item()   + 0.6 * ema_dist_for_log
                ema_normal_for_log = 0.4 * normal_loss.item() + 0.6 * ema_normal_for_log

                # ── densification（visibility_filter/radii 与当前点数一致）───
                _t_densify_start = _t_densify_end = None   # ── [改动 16] 初始化 densify 计时变量 ──
                if iteration < opt.densify_until_iter:
                    gaussians.max_radii2D[visibility_filter] = torch.max(
                        gaussians.max_radii2D[visibility_filter],
                        radii[visibility_filter],
                    )
                    gaussians.add_densification_stats(
                        viewspace_point_tensor, visibility_filter)

                    if (iteration > opt.densify_from_iter
                            and iteration % opt.densification_interval == 0):
                        _t_densify_start = time.time()   # ── [改动 16] densify 计时开始 ──
                        rospy.loginfo_throttle(10.0,
                        f'[densify] cameras_extent={camera_provider.cameras_extent:.4f}, '
                        f'points={gaussians.get_xyz.shape[0]}, '
                        f'iter={iteration}')

                        size_threshold = (20 if iteration > int(slam_args.size_prune_from_iter)
                                        else None)
                        _prune_stats = gaussians.densify_and_prune(
                            opt.densify_grad_threshold,
                            opt.opacity_cull,
                            camera_provider.cameras_extent,
                            size_threshold,
                        )
                        _write_prune_log_row(
                            prune_log_path,
                            dict(_prune_stats,
                                 iteration=iteration, kind='densify_and_prune',
                                 opacity_cull=float(opt.opacity_cull),
                                 size_threshold=size_threshold))

                        # count a densify cycle and optionally trigger merge
                        try:
                            densify_since_merge += 1
                            if getattr(slam_args, 'merge_every', 0) > 0 and densify_since_merge >= int(slam_args.merge_every):
                                use_fov_merge = bool(getattr(slam_args, 'use_fov_merge', False))

                                if use_fov_merge:
                                    visible_count = int(visibility_filter.sum().item()) if visibility_filter is not None else 0
                                    min_visible_for_merge = int(getattr(slam_args, 'min_visible_gaussians_for_merge', 128))

                                    if visible_count >= min_visible_for_merge:
                                        rospy.loginfo(
                                            '[merge] Triggering FOV Gaussian merge: visible=%d voxel_size=%.4f',
                                            visible_count,
                                            float(slam_args.merge_voxel_size)
                                        )
                                        gaussians.merge_close_points_FOV(
                                            voxel_size=float(slam_args.merge_voxel_size),
                                            grad_threshold=float(slam_args.merge_grad_threshold),
                                            min_group_points=int(slam_args.merge_min_group_points),
                                            radius_scale=float(slam_args.merge_radius_scale),
                                            max_spread_ratio=float(slam_args.merge_max_spread_ratio),
                                            reset_momentum=bool(getattr(slam_args, 'merge_reset_momentum', False)),
                                            debug=bool(slam_args.merge_debug),
                                            visible_mask=visibility_filter,
                                            normal_consistency_threshold=float(getattr(slam_args, 'merge_normal_threshold', 0.0)),
                                            avg_attributes=bool(getattr(slam_args, 'merge_avg_attributes', False)),
                                        )
                                        densify_since_merge = 0
                                    else:
                                        rospy.loginfo(
                                            '[merge] Skip FOV merge: visible gaussians=%d < %d',
                                            visible_count,
                                            min_visible_for_merge
                                        )
                                else:
                                    rospy.loginfo(
                                        '[merge] Triggering GLOBAL Gaussian merge: voxel_size=%.4f',
                                        float(slam_args.merge_voxel_size)
                                    )
                                    gaussians.merge_close_points(
                                        voxel_size=float(slam_args.merge_voxel_size),
                                        grad_threshold=float(slam_args.merge_grad_threshold),
                                        min_group_points=int(slam_args.merge_min_group_points),
                                        radius_scale=float(slam_args.merge_radius_scale),
                                        max_spread_ratio=float(slam_args.merge_max_spread_ratio),
                                        reset_momentum=bool(getattr(slam_args, 'merge_reset_momentum', False)),
                                        debug=bool(slam_args.merge_debug),
                                        normal_consistency_threshold=float(getattr(slam_args, 'merge_normal_threshold', 0.0)),
                                        avg_attributes=bool(getattr(slam_args, 'merge_avg_attributes', False)),
                                    )
                                    densify_since_merge = 0
                        except Exception as e:
                            rospy.logwarn('[merge] Failed to run merge: %s', e)

                    if (iteration % opt.opacity_reset_interval == 0
                            or (dataset.white_background
                                and iteration == opt.densify_from_iter)):
                        _reset_value = float(slam_args.opacity_reset_value)
                        _op_pre = opacity_quantiles(gaussians.get_opacity)
                        gaussians.reset_opacity(_reset_value)
                        _op_post = opacity_quantiles(gaussians.get_opacity)
                        _n_reset = int(gaussians.get_xyz.shape[0])
                        _write_prune_log_row(
                            prune_log_path,
                            dict(iteration=iteration, kind='opacity_reset',
                                 n_before=_n_reset, n_after=_n_reset,
                                 op_p5_before=_op_pre[0], op_p50_before=_op_pre[1],
                                 op_p95_before=_op_pre[2],
                                 op_p5_after=_op_post[0], op_p50_after=_op_post[1],
                                 op_p95_after=_op_post[2],
                                 opacity_cull=float(opt.opacity_cull),
                                 reset_value=_reset_value))

                    if _t_densify_start is not None:   # ── [改动 16] densify 计时结束 ──
                        _t_densify_end = time.time()

                # ── optimizer step ───────────────────────────────────────────
                # ── [改动 17] 初始化 dynamic_prune 计时变量 ─────────────────────
                _t_dynprune_start = _t_dynprune_end = None
                # 两种策略通过 --use_masked_adam 开关切换：
                #
                # [旧] 手动清零不可见点梯度，再用标准 Adam step。
                #   缺陷：Adam 的 exp_avg/exp_avg_sq 仍对所有点更新（梯度=0
                #   时动量会衰减而非冻结），不可见点的动量统计被悄悄污染。
                #
                # [新] MaskedAdam.step(visible_mask=...)：只对可见点做完整
                #   Adam 数学运算（包括动量更新），不可见点的 exp_avg/
                #   exp_avg_sq 保持不变，从根本上阻断"动量污染"。
                #   前提：training_setup 必须用 use_masked_adam=True 构建。
                try:
                    from scene.masked_adam import MaskedAdam as _MaskedAdamCls
                    _use_masked = isinstance(gaussians.optimizer, _MaskedAdamCls)
                except ImportError:
                    _use_masked = False

                if _timing_detail is not None:
                    _t_optimizer0 = time.time()
                if _use_masked:
                    gaussians.optimizer.step(visible_mask=visibility_filter)
                else:
                    with torch.no_grad():
                        if visibility_filter is not None:
                            for param in [gaussians._xyz, gaussians._features_dc,
                                        gaussians._features_rest, gaussians._opacity,
                                        gaussians._scaling, gaussians._rotation]:
                                if param.grad is not None:
                                    param.grad[~visibility_filter] = 0.0
                    gaussians.optimizer.step()
                gaussians.optimizer.zero_grad(set_to_none=True)
                if _timing_detail is not None:
                    # E-S6-R2 Task-O3: optimizer host time + per-iteration detail line.
                    _timing_detail.optimizer_host_ms = (time.time() - _t_optimizer0) * 1000.0
                    if iteration % _timing_detail.sample_every == 0:
                        # CUDA-event read is sync-bound -> sample every K iterations.
                        _timing_detail.read()
                    rospy.logwarn(_timing_detail.log_line(
                        iteration,
                        int(gaussians.get_xyz.shape[0]),
                        int(visible_count),
                        int(getattr(gaussians, '_xyz_epoch', 0)),
                        float(torch.cuda.memory_allocated()) / 1e6))
                    # E-S6-R2 Task-O4b: in-prep call timers -> separate CSV
                    # (the [TIMING_DETAIL] line above stays unchanged).
                    _timing_detail.write_prep_csv(iteration)

                # ── [改动 17] dynamic voxel prune 计时 ──────────────────────
                _t_dynprune_start = time.time()
                if (bool(getattr(slam_args, 'prune_dynamic_gaussians', False)) and
                        iteration >= int(getattr(slam_args, 'dynamic_detect_from_iter', 0))):
                    xyz = gaussians.get_xyz.detach().cpu().numpy()
                    if dynamic_mask_load_dir and dynamic_mask is not None:
                        # [T-B2-0] 外部掩膜时保护触发源为 2D 固定掩膜（投影选择），
                        # 不再使用体素查询；decay_opacity/prune_points 内部逻辑不变。
                        dynamic_gaussians = _gaussians_in_dynamic_mask(
                            xyz, dynamic_mask, viewpoint_cam,
                            residual_map.shape[0], residual_map.shape[1])
                    else:
                        with dynamic_voxel_lock:
                            dynamic_gaussians = dynamic_voxel_map.contains(xyz, voxel_now_ts)
                    if dynamic_gaussians.any():
                        dynamic_mask_t = torch.from_numpy(dynamic_gaussians).to(gaussians.get_xyz.device)
                        if bool(getattr(slam_args, 'dynamic_opacity_decay', False)):
                            decay_rate = float(getattr(slam_args, 'dynamic_opacity_decay_rate', 0.5))
                            gaussians.decay_opacity(dynamic_mask_t, decay_rate)
                            prune_threshold = float(getattr(slam_args, 'dynamic_opacity_prune_threshold', 0.005))
                            fully_decayed = dynamic_mask_t & (gaussians.get_opacity.squeeze(-1) < prune_threshold)
                            if fully_decayed.any():
                                gaussians.prune_points(fully_decayed)
                            rospy.loginfo_throttle(1.0, '[dynamic_voxels] opacity_decayed=%d fully_pruned=%d confirmed_cells=%d',
                                                   int(dynamic_mask_t.sum()), int(fully_decayed.sum()), len(dynamic_voxel_map.cells))
                        else:
                            gaussians.prune_points(dynamic_mask_t)
                            rospy.loginfo_throttle(1.0, '[dynamic_voxels] pruned=%d confirmed_cells=%d',
                                                   int(dynamic_gaussians.sum()), len(dynamic_voxel_map.cells))
                _t_dynprune_end = time.time()
                _t3 = time.time()
                # ── [改动 18] 计算分段耗时并更新 TIMING 日志 ─────────────────
                _densify_ms = ((_t_densify_end - _t_densify_start) * 1000) if (_t_densify_start is not None and _t_densify_end is not None) else 0.0
                _dynprune_ms = (_t_dynprune_end - _t_dynprune_start) * 1000
                _optstep_ms = (_t3 - _t2) * 1000 - _densify_ms - _dynprune_ms
                if verbose_slam_logs:
                    rospy.logwarn(
                        '[TIMING] wait=%.0fms render=%.0fms backward=%.0fms densify=%.0fms optstep=%.0fms dynprune=%.0fms total=%.0fms',
                        data_wait_this_iter*1000, (_t1-_t0)*1000, (_t2-_t1)*1000, _densify_ms, _optstep_ms, _dynprune_ms, (_t3-_t0)*1000)
                    if _sub is not None:
                        # Separate line type on purpose: scripts/s6_analyze_timing.py
                        # matches '[TIMING] ...' positionally, so extending that line
                        # would silently change what the frozen parser reads.
                        _sub.close((_t1-_t0)*1000.0)
                        rospy.logwarn(_sub.log_line((_t1-_t0)*1000.0))
                    if _lock_profile is not None:
                        # E-S6-R2 O2a: separate line type, cumulative counters.
                        rospy.logwarn(_lock_profile.log_line())
            else:
                # ── [改动 19] skip_train_step 分支中，初始化计时变量为默认值 ─
                _t2 = _t3 = None
                _t_densify_start = _t_densify_end = _t_dynprune_start = _t_dynprune_end = None
                _densify_ms = _dynprune_ms = _optstep_ms = 0.0
                iter_end.record()
                ema_loss_for_log   = 0.4 * loss.item()        + 0.6 * ema_loss_for_log
                _ema_loss_ref[0]   = ema_loss_for_log
                ema_dist_for_log   = 0.4 * dist_loss.item()   + 0.6 * ema_dist_for_log
                ema_normal_for_log = 0.4 * normal_loss.item() + 0.6 * ema_normal_for_log

                gaussians.optimizer.zero_grad(set_to_none=True)

            # ── [T-S6-R3-Q1, B-2] outcome of this selection ───────────────────
            # Selection is not equivalent to parameter updates: record whether
            # backward/optimizer ran or the frame was skipped (skip branch).
            if prequential_eval is not None:
                prequential_eval.note_outcome(viewpoint_cam, iteration,
                                              optimized=(not skip_train_step),
                                              skip_reason=skip_reason)

            if _lock_profile is not None:
                _lock_profile.record_train_hold((time.time() - _ts_train_hold0) * 1000.0)

        # ── 锁已释放，PointCloudProvider 可以在此执行 extend ─────────────────

        # Publishing is independent of CSV logging; consumers receive explicit
        # empty clouds when all confirmed observations have expired.
        with dynamic_voxel_lock:
            voxel_points, voxel_confidence, voxel_ages = dynamic_voxel_map.confirmed(voxel_now_ts)
        confirmed_dynamic_voxels = int(len(voxel_points))
        # Offline replay intentionally does not initialize rospy. It also has
        # no live front-end consumer, so compare voxel ages against their own
        # source clock instead of asking ROS for a wall-clock publication time.
        frontend_now_ts = (voxel_now_ts if offline_replay_dir and np.isfinite(voxel_now_ts)
                           else time.time() if offline_replay_dir
                           else rospy.Time.now().to_sec())
        frontend_points, frontend_confidence, frontend_ages, frontend_clock_safe, source_to_publish_latency_sec = _select_frontend_voxels(
            voxel_points, voxel_confidence, voxel_ages, voxel_now_ts, frontend_now_ts,
            getattr(slam_args, 'dynamic_voxel_frontend_max_latency_sec', 0.1))
        dynamic_voxel_frontend_safe = int(frontend_clock_safe and len(frontend_points) > 0)
        publish_interval = max(1, int(getattr(slam_args, 'dynamic_voxel_publish_interval', 1)))
        if dynamic_voxel_pub is not None and iteration % publish_interval == 0:
            # Publish stamp contract (review §AW P1): valid clouds carry the
            # source observation time, clear clouds carry the current ROS time,
            # and emitted stamps are forced strictly increasing so a clear
            # cloud cannot be followed by a source stamp that moves backwards.
            _candidate = voxel_now_ts if dynamic_voxel_frontend_safe else rospy.Time.now().to_sec()
            if not np.isfinite(_candidate):
                _candidate = rospy.Time.now().to_sec()
            stamp_sec = max(float(_candidate), _last_dynvoxel_stamp[0] + 1e-6)
            _last_dynvoxel_stamp[0] = stamp_sec
            stamp = rospy.Time.from_sec(stamp_sec)
            if not dynamic_voxel_frontend_safe:
                rospy.logwarn_throttle(1.0, '[dynamic_voxels] latency=%.3fs or voxel age exceeds front-end limit; publishing empty clear cloud.',
                                       source_to_publish_latency_sec)
            dynamic_voxel_pub.publish(_dynamic_voxel_cloud(
                frontend_points, frontend_confidence, frontend_ages, stamp,
                str(getattr(slam_args, 'dynamic_voxel_frame_id', '')).strip()))

        # [T-M1, plan 12.8.23.1 item 5] an iteration only counts as an update when
        # it reached the optimizer; a pick skipped by the visibility gate counts as
        # a selection but not as an update.
        if frame_lifecycle is not None and not skip_train_step:
            frame_lifecycle.note_updated(viewpoint_cam, iteration)

        # ── torch.no_grad() 块：日志 / 保存（不需要持锁）────────────────────
        with torch.no_grad():
            if iteration % loss_log_interval == 0:
                loss_row = {
                    'iteration': int(iteration),
                    'loss': float(loss.item()),
                    'total_loss': float(total_loss.item()),
                    'l1_loss': float(Ll1.item()),
                    'dist_loss': float(dist_loss.item()),
                    'normal_loss': float(normal_loss.item()),
                    'train_psnr': float(train_psnr.item()),
                    'static_pixel_ratio': float(static_pixel_ratio.item()),
                    'convergence_status': convergence_status,
                    'lidar_depth_loss': float(lidar_depth_loss.item()),
                    'lambda_depth': float(lambda_depth),
                    'ema_loss': float(ema_loss_for_log),
                    'ema_dist': float(ema_dist_for_log),
                    'ema_normal': float(ema_normal_for_log),
                    'view_uid': int(getattr(viewpoint_cam, 'frame_uid', getattr(viewpoint_cam, 'uid', -1))),
                    'view_local_index': int(getattr(viewpoint_cam, 'local_index', getattr(viewpoint_cam, 'uid', -1))),
                    'view_name': str(getattr(viewpoint_cam, 'frame_name', getattr(viewpoint_cam, 'image_name', ''))),
                    'view_ts': float(getattr(viewpoint_cam, 'ts', 0.0)),
                    'lidar_query_ts': float(getattr(viewpoint_cam, 'lidar_query_ts', float('nan'))),
                    'lidar_cloud_ts': float(getattr(viewpoint_cam, 'lidar_cloud_ts', float('nan'))),
                    'lidar_depth_dt': float(lidar_depth_dt),
                    'lidar_valid_pixels': int(((lidar_depth < 1e6) & torch.isfinite(lidar_depth)).sum().item()) if lidar_depth is not None else 0,
                    'lidar_valid_ratio': float(((lidar_depth < 1e6) & torch.isfinite(lidar_depth)).float().mean().item()) if lidar_depth is not None else 0.0,
                    'depth_dynamic_mask_ratio': float(depth_dynamic_mask_ratio.item()),
                    'depth_dynamic_error_p90': float(depth_dynamic_error_p90.item()),
                    'depth_detection_valid_pixels': int(depth_detection_valid_pixels),
                    'dynamic_candidate_points': int(len(dynamic_candidate_points)),
                    'confirmed_dynamic_voxels': int(confirmed_dynamic_voxels),
                    'source_to_publish_latency_sec': float(source_to_publish_latency_sec),
                    'dynamic_voxel_frontend_safe': int(dynamic_voxel_frontend_safe),
                    'dynamic_voxel_dropped_invalid_ts': int(dynamic_voxel_map.dropped_invalid_ts),
                    'dynamic_voxel_accepted_out_of_order': int(dynamic_voxel_map.accepted_out_of_order),
                    'robust_mask_ratio': float(robust_mask_ratio.item()),
                    'dynamic_mask_ratio': float(dynamic_mask_ratio.item()),
                    'dynamic_mask_threshold': float(dynamic_mask_threshold.item()),
                    'dynamic_mask_abs_threshold': float(dynamic_mask_abs_threshold.item()),
                    'residual_mean': float(residual_mean.item()),
                    'residual_p90': float(residual_p90.item()),
                    'residual_max': float(residual_max.item()),
                    'points': int(gaussians.get_xyz.shape[0]),
                    'visible_points': int(visible_count),
                    'visible_ratio': float(visible_ratio),
                    'skipped': int(skip_train_step),
                    'skip_reason': skip_reason,
                    'budget_tag': _budget_tag,
                    # ── [改动 20] 新增分段计时字段 ───────────────────────────
                    'data_wait_sec': float(data_wait_this_iter),
                    'render_loss_sec': float(_t1 - _t0),
                    'backward_sec': float(_t2 - _t1) if _t2 is not None else 0.0,
                    'densify_merge_sec': float(_densify_ms / 1000.0) if not skip_train_step else 0.0,
                    'optimizer_step_sec': float(_optstep_ms / 1000.0) if not skip_train_step else 0.0,
                    'dynamic_prune_sec': float(_dynprune_ms / 1000.0) if not skip_train_step else 0.0,
                    'iter_total_sec': float(_t3 - _t0) if _t3 is not None else float(_t1 - _t0),
                    **(_sub.csv_fields() if _sub is not None
                       else IterSubProfile.empty_csv_fields(breakdown=enable_render_breakdown)),
                    **dynamic_voxel_map.rate_stats(fps_window_sec),
                }
                loss_log_rows.append(loss_row)
                with open(loss_log_path, 'a', newline='') as f:
                    writer = csv.DictWriter(f, fieldnames=list(loss_row.keys()))
                    writer.writerow(loss_row)
                if residual_debug_dir:
                    save_by_interval = residual_debug_interval > 0 and iteration % residual_debug_interval == 0
                    save_by_threshold = residual_debug_loss_threshold > 0.0 and float(loss.item()) >= residual_debug_loss_threshold
                    if save_by_interval or save_by_threshold:
                        view_name = str(getattr(viewpoint_cam, 'frame_name', getattr(viewpoint_cam, 'image_name', 'view')))
                        debug_path = os.path.join(residual_debug_dir, f'iter_{iteration:06d}_{view_name}.png')
                        _save_residual_debug(image, gt_image, residual_map, debug_path)
                if dynamic_mask_dir and dynamic_mask is not None:
                    save_dynamic_mask = dynamic_mask_interval > 0 and iteration % dynamic_mask_interval == 0
                    if save_dynamic_mask:
                        view_name = str(getattr(viewpoint_cam, 'frame_name', getattr(viewpoint_cam, 'image_name', 'view')))
                        mask_path = os.path.join(dynamic_mask_dir, f'iter_{iteration:06d}_{view_name}.png')
                        _save_dynamic_mask(dynamic_mask, mask_path)
                if dynamic_candidate_dir and dynamic_candidate_interval > 0 and iteration % dynamic_candidate_interval == 0:
                    view_name = str(getattr(viewpoint_cam, 'frame_name', getattr(viewpoint_cam, 'image_name', 'view')))
                    candidate_path = os.path.join(dynamic_candidate_dir, f'iter_{iteration:06d}_{view_name}.ply')
                    _write_xyz_ply(dynamic_candidate_points, candidate_path)
                if dynamic_voxel_dir and dynamic_candidate_interval > 0 and iteration % dynamic_candidate_interval == 0:
                    colors = np.stack((np.full(len(voxel_points), 255, dtype=np.uint8),
                                       (255 * (1.0 - voxel_confidence)).astype(np.uint8),
                                       np.zeros(len(voxel_points), dtype=np.uint8)), axis=1)
                    _write_xyz_ply(voxel_points, os.path.join(dynamic_voxel_dir, f'iter_{iteration:06d}.ply'), colors)
                if loss_plot_path and loss_plot_interval > 0 and iteration % loss_plot_interval == 0:
                    _write_loss_plot(loss_log_rows, loss_plot_path)

            # 进度条
            if iteration % 10 == 0:
                progress_bar.set_postfix({
                    "Loss":    f"{ema_loss_for_log:.5f}",
                    "distort": f"{ema_dist_for_log:.5f}",
                    "normal":  f"{ema_normal_for_log:.5f}",
                    "Points":  f"{gaussians.get_xyz.shape[0]}",
                })
                progress_bar.update(10)

            # TensorBoard 标量
            if tb_writer is not None:
                tb_writer.add_scalar(
                    'train_loss_patches/dist_loss',   ema_dist_for_log,   iteration)
                tb_writer.add_scalar(
                    'train_loss_patches/normal_loss', ema_normal_for_log, iteration)

            _wall_eval_tag = None
            if _wall_eval_pending:
                _now = time.time()
                if _wall_eval_t0 is None:
                    _wall_eval_t0 = _now
                _wall_elapsed = _now - _wall_eval_t0
                if _wall_elapsed >= _wall_eval_pending[0]:
                    _target = _wall_eval_pending.pop(0)
                    while _wall_eval_pending and _wall_elapsed >= _wall_eval_pending[0]:
                        _wall_eval_pending.pop(0)
                    _wall_eval_tag = f'wall{_target:g}'
                    print(f'\n[WALL_EVAL] tag={_wall_eval_tag} elapsed={_wall_elapsed:.2f}s '
                          f'iter={iteration}', flush=True)

            # training_report
            training_report(
                tb_writer, iteration, Ll1, loss, l1_loss,
                iter_start.elapsed_time(iter_end),
                testing_iterations,
                gaussians,
                camera_provider,
                render, (pipe, background),
                gaussians_lock,
                eval_log_path=eval_log_path,
                eval_log_full_path=eval_log_full_path,
                forgetting_strata_csv=forgetting_strata_csv,
                forgetting_strata_run_id=forgetting_strata_run_id,
                wall_eval_tag=_wall_eval_tag,
                wall_eval_frames_path=_wall_eval_frames_path,
                wall_eval_fast=bool(getattr(slam_args, 'eval_wall_fast', False)),
                eval_full_window=eval_full_window,
                eval_frames_path=eval_frames_path,
                eval_window_path=eval_window_path,
                eval_phase='checkpoint',
                fixed_review_uids=fixed_review_uids,
                frame_lifecycle=frame_lifecycle,
                # Was only wired into the --eval_only and --final_reeval calls, so the
                # in-loop checkpoints kept paying lpipsPyTorch's per-call VGG rebuild
                # (~1 s/frame).  Live wall checkpoints cannot afford that inside a
                # 145 s measurement window.
                eval_skip_lpips=bool(getattr(slam_args, 'eval_skip_lpips', False)),
            )
            if _wall_eval_tag is not None:
                print(f'[WALL_EVAL] tag={_wall_eval_tag} eval_dur={time.time() - _now:.2f}s',
                      flush=True)

            # 保存
            if iteration in saving_iterations:
                print(f"\n[ITER {iteration}] Saving Gaussians")
                _save_gaussians(gaussians, dataset.model_path, iteration)

            # Checkpoint
            if iteration in checkpoint_iterations:
                print(f"\n[ITER {iteration}] Saving Checkpoint")
                torch.save(
                    (gaussians.capture(), iteration),
                    os.path.join(dataset.model_path, f"chkpnt{iteration}.pth"),
                )

            if convergence_status != 'pending' and convergence_stop_on_pass:
                rospy.loginfo('[convergence] %s at iteration %d: loss=%.5f, PSNR=%.3f dB.',
                              convergence_status.upper(), iteration, loss.item(), train_psnr.item())
                break

            # ── [改动 17] 发布渲染图到 ROS topic（新增）────────────────────
            # 原来只有 network_gui（SIBR viewer）。
            # 每 50 步发一张到 /slam_2dgs/render，可用 rqt_image_view 实时看。
            if iteration % 50 == 0 and render_pub is not None:
                rospy.loginfo(
                    f'[render] image min={image.min():.3f} max={image.max():.3f} '
                    f'mean={image.mean():.3f}')
                rendered_np = (
                    image.detach().clamp(0, 1) * 255
                ).byte().permute(1, 2, 0).contiguous().cpu().numpy()  # (H,W,3) RGB
                gt_np = (
                    gt_image.detach().clamp(0, 1) * 255
                ).byte().permute(1, 2, 0).contiguous().cpu().numpy()

                # 投影点云到 GT 图像，叠加显示
                if lidar_depth is not None:
                    # 问题4修复：isfinite 防止 resize 后 inf 逃过 < 1e6 检查
                    valid_mask = (lidar_depth < 1e6) & torch.isfinite(lidar_depth)
                    overlay_np = gt_np.copy()

                    if valid_mask.any():
                        # 深度归一化着色（近=蓝, 远=红），比纯红更容易判断外参偏移方向
                        d_vals = lidar_depth[valid_mask]
                        d_min, d_max = d_vals.min().item(), d_vals.max().item()
                        norm = ((lidar_depth - d_min) / (d_max - d_min + 1e-6)).clamp(0, 1)
                        norm_np  = norm.cpu().numpy()        # (H, W) float [0,1]
                        valid_np = valid_mask.cpu().numpy()  # (H, W) bool

                        r = (norm_np[valid_np] * 255).astype(np.uint8)          # 远=红
                        g = np.zeros_like(r)
                        b = ((1.0 - norm_np[valid_np]) * 255).astype(np.uint8)  # 近=蓝

                        # 半透明叠加：原图 50% + 深度色 50%，保留背景纹理方便对齐判断
                        overlay_np[valid_np, 0] = (overlay_np[valid_np, 0] // 2 + r // 2)
                        overlay_np[valid_np, 1] = (overlay_np[valid_np, 1] // 2 + g // 2)
                        overlay_np[valid_np, 2] = (overlay_np[valid_np, 2] // 2 + b // 2)

                        rospy.logwarn_throttle(2.0,
                            '[OVERLAY] valid_px=%d depth=[%.2f~%.2f]m',
                            valid_mask.sum().item(), d_min, d_max)
                    else:
                        rospy.logwarn_throttle(2.0, '[OVERLAY] lidar_depth present but no valid pixels after isfinite check')

                    try:
                        overlay_msg = _numpy_rgb_to_ros_image(overlay_np)
                        lidar_overlay_pub.publish(overlay_msg)
                    except Exception as e:
                        rospy.logwarn_throttle(5.0, f'[overlay] {e}')

                try:
                    ros_img = _numpy_rgb_to_ros_image(rendered_np)
                    render_pub.publish(ros_img)

                    gt_msg = _numpy_rgb_to_ros_image(gt_np)
                    gt_pub.publish(gt_msg)
                except Exception as e:
                    rospy.logwarn_throttle(5.0,
                        f'[train_slam] Failed to publish render: {e}')

        # ── network_gui（结构不变，只替换 dataset.source_path）──────────────
        # 原来 network_gui.send 里用 dataset.source_path 作为标识符，保留不变。
        with torch.no_grad():
            if network_gui.conn is None:
                network_gui.try_connect(dataset.render_items)
            while network_gui.conn is not None:
                try:
                    net_image_bytes = None
                    (custom_cam, do_training, keep_alive,
                     scaling_modifer, render_mode) = network_gui.receive()
                    if custom_cam is not None:
                        render_pkg_gui = render(
                            custom_cam, gaussians, pipe, background, scaling_modifer)
                        net_image = render_net_image(
                            render_pkg_gui, dataset.render_items,
                            render_mode, custom_cam)
                        net_image_bytes = memoryview(
                            (torch.clamp(net_image, 0, 1) * 255)
                            .byte().permute(1, 2, 0).contiguous().cpu().numpy()
                        )
                    metrics_dict = {
                        "#":    gaussians.get_opacity.shape[0],
                        "loss": ema_loss_for_log,
                    }
                    network_gui.send(net_image_bytes, dataset.source_path, metrics_dict)
                    if do_training:
                        break
                except Exception:
                    network_gui.conn = None

        # ── T-S6-0/T-S6-1: rolling FPS / voxel-rate sample ─────────────────
        # Periodic CSV/log/TensorBoard emission is handled by the background
        # PeriodicMetricsLogger so stalls are recorded too (review §AW P1).
        _iter_total_sec = time.time() - _t0
        main_loop_tracker.tick(_iter_total_sec, data_wait_this_iter,
                               int(gaussians.get_xyz.shape[0]))
        _iteration_ref[0] = iteration

    # ── 循环结束（ROS shutdown）──────────────────────────────────────────────
    progress_bar.close()
    if _timing_detail is not None:
        _timing_detail.close_prep_csv()
    if enable_reuse_screenspace_buffer or enable_screenspace_no_add:
        # E-S6-R2 Task-O4c audit field: buffer reallocation count etc.
        _ss_stats = screenspace_buffer_stats()
        try:
            with open(os.path.join(dataset.model_path, 'screenspace_buffer_stats.json'),
                      'w') as _f:
                json.dump(_ss_stats, _f, indent=2, sort_keys=True)
        except OSError as _e:
            rospy.logwarn('[SCREENSPACE_BUFFER] stats write failed: %s', _e)
        rospy.logwarn('[SCREENSPACE_BUFFER] reuse=%s realloc_count=%d cached_n=%s '
                      'cached_bytes=%d',
                      _ss_stats['reuse_enabled'], _ss_stats['realloc_count'],
                      _ss_stats['cached_n'], _ss_stats['cached_bytes'])

    # E-S6-R3 Task-S1: MaskedAdam audit counters (independent of the reuse-buffer gate)
    from scene.masked_adam import MaskedAdam
    if isinstance(gaussians.optimizer, MaskedAdam):
        _masked_stats = dict(gaussians.optimizer.stats)
        _masked_stats['iterations_completed'] = _iteration_ref[0]
        try:
            with open(os.path.join(dataset.model_path, 'masked_adam_stats.json'),
                      'w') as _f:
                json.dump(_masked_stats, _f, indent=2, sort_keys=True)
        except OSError as _e:
            rospy.logwarn('[MASKED_ADAM] stats write failed: %s', _e)
        rospy.logwarn('[MASKED_ADAM] stats: %s', _masked_stats)
    if metrics_logger is not None:
        metrics_logger.stop()
        metrics_logger.join(timeout=3.0)
        try:
            metrics_logger.emit('final')
        except Exception as e:
            rospy.logwarn('[FPS] final emit failed: %s', e)
    _final_snap = main_loop_tracker.snapshot()
    _final_vrate = dynamic_voxel_map.rate_stats(fps_window_sec)
    rospy.loginfo('[FPS] final: window=%.1fs fps=%.2f iters=%d/%d elapsed=%.2fs '
                  'iter_ms=%.1f data_wait_ms=%.1f points=%d | voxel_update_hz=%.2f '
                  'voxel_source_hz=%.2f expired=%d cells=%d',
                  fps_window_sec, _final_snap['fps'], _final_snap['n_iters'],
                  _final_snap['n_iters_total'], _final_snap['window_elapsed_sec'],
                  _final_snap['iter_ms_mean'], _final_snap['data_wait_ms_mean'],
                  _final_snap['points_last'], _final_vrate['voxel_update_hz'],
                  _final_vrate['voxel_source_hz'], _final_vrate['voxel_expired_total'],
                  _final_vrate['voxel_cells'])
    if fps_writer is not None:
        fps_csv.close()
    rospy.loginfo('[train_slam] Training loop ended.')

    # ── [T-M1, plan 12.8.23.1 item 5] final re-evaluation of the same images ──
    # Every frame the map ever trained on is scored again at the end of the run,
    # so "gain while in window" and "regression after leaving it" are measurable on
    # the same MD5.  Gated OFF by default; the providers are still alive here, so
    # the window snapshot has not been shut down yet.
    if frame_lifecycle is not None:
        # Flush before the re-evaluation, not only after it: the live runner kills the
        # training process seconds after SIGINT, and the lifecycle table is the
        # primary T-M4 budget evidence.
        for _cam in camera_provider.get_train_cameras():
            frame_lifecycle.note_in_window(_cam)
        frame_lifecycle.flush()

    if bool(getattr(slam_args, 'final_reeval', False)) and eval_frames_path:
        try:
            history_cams = camera_provider.get_history_train_cameras()
            test_cams = camera_provider.get_test_cameras()
            camera_sets = []
            if history_cams:
                camera_sets.append({'split': 'train_history', 'cameras': history_cams})
            if test_cams:
                camera_sets.append({'split': 'test', 'cameras': test_cams})
            if camera_sets:
                training_report(
                    None, iteration, torch.tensor(0.0, device='cuda'),
                    torch.tensor(0.0, device='cuda'), l1_loss,
                    0.0, [iteration],
                    gaussians, camera_provider,
                    render, (pipe, background),
                    gaussians_lock,
                    eval_log_path=None,
                    eval_log_full_path=None,
                    forgetting_strata_csv=None,
                    eval_full_window=True,
                    eval_frames_path=eval_frames_path,
                    eval_window_path=None,
                    eval_phase='final',
                    eval_camera_sets=camera_sets,
                    eval_skip_lpips=True,
                )
                rospy.loginfo('[T-M1] final re-evaluation done: history=%d test=%d at iter=%d',
                              len(history_cams), len(test_cams), iteration)
        except Exception as exc:
            rospy.logwarn('[T-M1] final re-evaluation failed: %s', exc)

    if frame_lifecycle is not None:
        frame_lifecycle.flush()
        rospy.loginfo('[T-M1] frame lifecycle written: %d frames -> %s',
                      frame_lifecycle.n_frames(), frame_lifecycle.csv_path)

    if prequential_eval is not None:
        _pq_summary = prequential_eval.close(extra={
            'iterations_budget': int(opt.iterations),
            'completed_iterations': int(iteration),
            'per_keyframe_budget': 'one render evaluation per keyframe, first use',
            'mask_dir': _pq_mask_dir or '',
            'mask_missing_policy': _pq_mask_missing,
        })
        rospy.loginfo('[T-S6-R3-Q1] prequential closed: evaluated=%s selected=%s '
                      'optimized=%s skipped=%s budget=%s completed=%s',
                      _pq_summary.get('n_evaluated'), _pq_summary.get('n_selected'),
                      _pq_summary.get('n_optimized'), _pq_summary.get('n_skipped'),
                      _pq_summary.get('iterations_budget'),
                      _pq_summary.get('completed_iterations'))
    camera_provider.shutdown()
    point_provider.shutdown()


# ─────────────────────────────────────────────────────────────────────────────
# __main__
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = ArgumentParser(description="SLAM-2DGS Training")

    # ── 原有参数组（不变）────────────────────────────────────────────────────
    lp = ModelParams(parser)
    op = OptimizationParams(parser)
    pp = PipelineParams(parser)
    parser.add_argument('--ip',   type=str, default="127.0.0.1")
    parser.add_argument('--port', type=int, default=6009)
    parser.add_argument('--detect_anomaly',    action='store_true', default=False)
    parser.add_argument("--test_iterations",   nargs="+", type=int,
                        default=[1_000, 5_000, 10_000])
    parser.add_argument("--save_iterations",   nargs="+", type=int,
                        default=[5_000, 10_000])
    parser.add_argument("--quiet",             action="store_true")
    parser.add_argument("--checkpoint_iterations", nargs="+", type=int, default=[])
    parser.add_argument("--start_checkpoint",  type=str, default=None)
    parser.add_argument("--eval_only", action='store_true', default=False,
                        help='C-15.2-a: load --start_checkpoint and run ONE eval pass '
                             '(SSIM/LPIPS included, written to eval_log_full.csv), then '
                             'exit WITHOUT any optimizer step or training loop iteration. '
                             'Requires --start_checkpoint.')
    parser.add_argument('--seed', type=int, default=0,
                        help='Random seed for torch/numpy/random, applied before any Gaussian/camera '
                             'initialization so repeated runs with identical config are reproducible '
                             '(important for offline-replay A/B experiments; harmless for live ROS runs).')

    # ── [新增] SLAM 相机参数 ──────────────────────────────────────────────────
    # 这些参数替代了原来 Scene 从 colmap/transforms_train.json 里读相机的逻辑。
    # 优先级：--calib_yaml > 命令行 --fx/fy/... > 下方 default 值。
    parser.add_argument('--offline_replay_dir', type=str, default='',
                        help='Replay recorded keyframes/pointclouds from disk instead of ROS topics.')
    parser.add_argument('--record_replay_dir', type=str, default='',
                        help='Record processed keyframes/pointclouds to disk while running online.')
    parser.add_argument('--frame_identity_probe_path', type=str, default='',
                        help='[T-S6-R3-Q0] Diagnostic-only JSONL path for online frame-identity '
                             'records (empty = OFF; default path is unchanged). Relative paths go '
                             'under model_path.')
    parser.add_argument('--frame_identity_probe_run_id', type=str, default='',
                        help='[T-S6-R3-Q0] Run label written into each probe record.')
    parser.add_argument('--prequential_eval', action='store_true', default=False,
                        help='[T-S6-R3-Q1, plan 12.8.12] Enable prequential (sequential '
                             'hold-out) evaluation: each frame is rendered+scored exactly '
                             'once when first selected for training, before that training '
                             'iteration. Default OFF = production path unchanged.')
    parser.add_argument('--prequential_window_size', type=int, default=32,
                        help='[Q1] Number of prequential triggers per window-level summary '
                             'row (frozen suggestion: 32 = training window size).')
    parser.add_argument('--prequential_csv', type=str, default='prequential_eval.csv',
                        help='[Q1] Frame-level prequential CSV (relative to model_path).')
    parser.add_argument('--prequential_uid_map_csv', type=str,
                        default='prequential_uid_map.csv',
                        help='[Q1] uid -> header_ts/lidar_cloud_ts/image_md5 mapping CSV.')
    parser.add_argument('--prequential_window_csv', type=str,
                        default='prequential_window_summary.csv',
                        help='[Q1] Window-level summary CSV (every --prequential_window_size).')
    parser.add_argument('--prequential_outcome_csv', type=str,
                        default='prequential_outcomes.csv',
                        help='[Q1, B-2] Per-selection outcome CSV (optimized/skipped).')
    parser.add_argument('--prequential_mask_dir', type=str, default='',
                        help='[Q1] Directory of frozen 3-class masks kf{uid:06d}.png '
                             '{0=static,1=dynamic,2=unknown}; empty = live full-only mode. '
                             'Missing/malformed masks are hard errors.')
    parser.add_argument('--prequential_mask_missing', type=str, default='error',
                        choices=['error', 'full_only'],
                        help='[Q1] Behaviour when a mask file is missing: "error" (frozen '
                             'default, hard error) or "full_only" (pilot fallback: evaluate '
                             'PSNR_full only, mask_found=0; the row is excluded from '
                             'static/dynamic aggregates).')
    parser.add_argument('--prequential_run_id', type=str, default='',
                        help='[Q1] Run label written into every prequential row.')
    parser.add_argument('--prequential_point_cloud_ingest', action='store_true', default=False,
                        help='[G1 supplement] Enable prequential point cloud ingestion: each '
                             'frame\'s point clouds are ingested into the map only after that '
                             'frame enters the training window, eliminating future-timestamp '
                             'information leakage in replay bootstrap. Requires --offline_replay_dir '
                             'and --replay_ingest_every_n_iters > 0. Default OFF.')
    parser.add_argument('--forgetting_strata_eval', action='store_true', default=False,
                        help='[T-S6-R3-F, plan 12.8.17] Enable stratified forgetting-attribution '
                             'evaluation: at each --test_iterations checkpoint, append one row per '
                             'test frame to forgetting_strata.csv, bucketed by the frame\'s header '
                             'timestamp distance behind the current training-window head. Default '
                             'OFF = production path unchanged (no object constructed, no file '
                             'written, utils.forgetting_strata not imported).')
    parser.add_argument('--forgetting_strata_csv', type=str, default='forgetting_strata.csv',
                        help='[T-S6-R3-F] Per-frame forgetting-strata CSV (relative to model_path).')
    parser.add_argument('--forgetting_strata_run_id', type=str, default='',
                        help='[T-S6-R3-F] Run label written into every forgetting-strata row '
                             '(one label per seed).')
    parser.add_argument('--replay_repeat', type=int, default=1,
                        help='Repeat replayed keyframes this many times when offline_replay_dir is set.')
    parser.add_argument('--replay_start_keyframe', type=int, default=0,
                        help='Skip the first N offline replay keyframes before applying --replay_max_keyframes.')
    parser.add_argument('--replay_max_keyframes', type=int, default=0,
                        help='Limit offline replay to N keyframes after --replay_start_keyframe. <=0 uses all remaining keyframes.')
    parser.add_argument('--replay_start_pointcloud', type=int, default=0,
                        help='Skip the first N offline replay pointclouds before applying --replay_max_pointclouds.')
    parser.add_argument('--replay_max_pointclouds', type=int, default=0,
                        help='Limit offline replay to N pointclouds after --replay_start_pointcloud. <=0 uses all remaining pointclouds.')
    parser.add_argument('--replay_pointcloud_time_margin_sec', type=float, default=0.2,
                        help='Keep replay pointclouds within this margin of the selected keyframe source-time range.')
    parser.add_argument('--replay_holdout_cloud_mode', type=str, default='none',
                        choices=['none', 'exclude', 'neutral'],
                        help='[T7] How to isolate held-out frames from the initialisation point clouds: '
                             '"none" = current behaviour (all clouds in the time range are used, incl. clouds '
                             'co-timed with held-out frames); "exclude" = drop point clouds within '
                             '--replay_holdout_cloud_margin_sec of any held-out frame timestamp (RGB-only '
                             'generalization path); "neutral" = keep the geometry but neutralise the RGB of '
                             'those clouds to grey (keeps depth geometry, removes colour leakage).')
    parser.add_argument('--replay_holdout_cloud_margin_sec', type=float, default=0.2,
                        help='[T7] Margin (seconds) around each held-out frame timestamp used to drop / '
                             'neutralise point clouds in --replay_holdout_cloud_mode.')
    parser.add_argument('--replay_ingest_every_n_iters', type=int, default=0,
                        help='Offline replay incremental sliding-window mode: feed one new keyframe into the training window every N iterations (simulates online ingest). 0 (default) = static snapshot window (original behavior).')
    parser.add_argument('--pose_chain', type=str, default='lidar_legacy', choices=POSE_CHAIN_CHOICES,
                        help='[E-S6-R3/P1] Camera pose chain from odometry. lidar_legacy (default, '
                             'unchanged): w2c=T_lidar_camera@inv(T_odom). imu_fastlivo: odometry is the '
                             'FAST-LIVO2 IMU pose, w2c=T_lidar_camera@inv(T_imu_lidar)@inv(T_odom) '
                             '(vio.cpp Rci=Rcl*Rli, Pci=Rcl*Pli+Pcl). Live ROS path only.')
    parser.add_argument('--pose_chain_fastlivo_config', type=str, default='',
                        help='[E-S6-R3/P1] FAST-LIVO2 yaml with extrin_calib.extrinsic_R/T (p_imu=R p_lidar+t). '
                             'Takes priority over T_imu_lidar in --calib_yaml; if both exist they must agree. '
                             'Only read when --pose_chain imu_fastlivo; missing -> exit (no identity fallback).')
    parser.add_argument('--calib_yaml',  type=str,   default=_DEFAULT_CALIB_YAML,
                        help='Path to sensor calibration yaml. '
                             'Overrides fx/fy/cx/cy/img_width/img_height if provided.')
    parser.add_argument('--fx',          type=float, default=458.654,
                        help='Focal length x (pixels)')
    parser.add_argument('--fy',          type=float, default=457.296,
                        help='Focal length y (pixels)')
    parser.add_argument('--cx',          type=float, default=367.215,
                        help='Principal point x (pixels)')
    parser.add_argument('--cy',          type=float, default=248.375,
                        help='Principal point y (pixels)')
    parser.add_argument('--img_width',   type=int,   default=752,
                        help='Image width  (pixels)')
    parser.add_argument('--img_height',  type=int,   default=480,
                        help='Image height (pixels)')
    parser.add_argument('--window_size', type=int,   default=32,
                        help='Local training window size (number of keyframes)')
    parser.add_argument('--test_every',  type=int,   default=8,
                        help='Add every N-th keyframe to test set')
    parser.add_argument('--max_pose_step_m', type=float, default=2.0,
                        help='Drop keyframes whose camera-center jump exceeds this threshold (meters). <=0 disables filtering.')
    parser.add_argument('--max_pose_rot_deg', type=float, default=45.0,
                        help='Drop keyframes whose relative rotation jump exceeds this threshold (degrees). <=0 disables filtering.')
    parser.add_argument('--skip_low_visibility_frames', action='store_true', default=False,
                        help='Skip backward, optimizer step, densify, and merge when too few Gaussians are visible.')
    parser.add_argument('--min_visible_points', type=int, default=100,
                        help='Minimum visible Gaussian count required when --skip_low_visibility_frames is enabled.')
    parser.add_argument('--min_visible_ratio', type=float, default=0.0,
                        help='Minimum visible/total Gaussian ratio required when --skip_low_visibility_frames is enabled. <=0 disables ratio check.')
    parser.add_argument('--min_visible_gaussians', type=int, default=32,
                        help='Deprecated alias kept for old commands; use --min_visible_points with --skip_low_visibility_frames.')
    parser.add_argument('--verbose_slam_logs', action='store_true', default=False,
                        help='Enable high-frequency SLAM diagnostics for points, depth, and timing.')
    parser.add_argument('--enable_render_breakdown', action='store_true', default=False,
                        help='T-S6-7b: enable fine-grained render/other breakdown timing '
                             '(plan.md §12.6, diagnostic only). Requires --verbose_slam_logs; '
                             'no effect alone.')
    parser.add_argument('--enable_timing_detail', action='store_true', default=False,
                        help='E-S6-R2 Task-O3: per-iteration CUDA-event/[TIMING_DETAIL] timing '
                             'for raster/backward/optimizer (requires --enable_render_breakdown).')
    parser.add_argument('--timing_detail_sample_every', type=int, default=4,
                        help='E-S6-R2 Task-O3: read the CUDA events every N iterations '
                             '(default 4) to bound the per-iteration sync overhead; host timers '
                             'and bin dimensions stay per-iteration.')
    parser.add_argument('--enable_prep_call_detail', action='store_true', default=False,
                        help='E-S6-R2 Task-O4b: in-prep call-level sub-timers into a separate CSV '
                             '(requires --enable_timing_detail + --enable_render_breakdown); the '
                             '[TIMING_DETAIL] line stays unchanged.')
    parser.add_argument('--prep_calls_csv', type=str, default='prep_calls.csv',
                        help='E-S6-R2 Task-O4b: CSV path for the in-prep call timers '
                             '(relative paths go under model_path).')
    parser.add_argument('--prep_calls_flush_every', type=int, default=200,
                        help='E-S6-R2 Task-O4b: flush the prep-calls CSV every N rows (default 200).')
    parser.add_argument('--reuse_screenspace_buffer', action='store_true', default=False,
                        help='E-S6-R2 Task-O4c V1: reuse the screenspace_points zero buffer '
                             '(zero_() + .grad reset each iteration; keeps +0/retain_grad). '
                             'Default OFF = original per-iteration allocation path.')
    parser.add_argument('--screenspace_buffer_no_add', action='store_true', default=False,
                        help='E-S6-R2 Task-O4c V2 (conditional): reuse the buffer AND drop '
                             'the +0 (autograd structure changes; needs its own M1). Must not '
                             'be combined with --reuse_screenspace_buffer.')
    parser.add_argument('--disable_lidar_depth_loss', dest='use_lidar_depth_loss', action='store_false', default=True,
                        help='Disable LiDAR depth supervision while keeping LiDAR depth binding/overlay available.')
    parser.add_argument('--lidar_depth_weight_early', type=float, default=0.1,
                        help='LiDAR depth loss weight before --lidar_depth_weight_switch_iter.')
    parser.add_argument('--lidar_depth_weight_late', type=float, default=0.05,
                        help='LiDAR depth loss weight after --lidar_depth_weight_switch_iter.')
    parser.add_argument('--lidar_depth_weight_switch_iter', type=int, default=3000,
                        help='Iteration where LiDAR depth loss switches from early to late weight.')
    parser.add_argument('--lidar_depth_max_dt', type=float, default=0.1,
                        help='Reject LiDAR depth if the nearest cloud is farther away in time (seconds).')
    parser.add_argument('--lidar_depth_diagnostic_dir', type=str, default='',
                        help='If set with --offline_replay_dir, reproject replay pointclouds into keyframes, save depth diagnostic PNGs/CSV, then exit.')
    parser.add_argument('--s1_r1_check_dir', type=str, default='',
                        help='If set with --offline_replay_dir, run the S1-preflight-R1 behavioral calibration check after ReplayCameraProvider construction, write a report, then exit (0=pass, 1=fail).')
    parser.add_argument('--loss_log_path', type=str, default='',
                        help='CSV path for explicit loss logging. Relative paths are written under model_path; default is loss_log.csv.')
    parser.add_argument('--loss_log_interval', type=int, default=10,
                        help='Write one loss CSV row every N training iterations.')
    # ── [E-S6-R3/T-OR-1, plan.md §12.8.21.4-5] opacity reset / size prune gating ──
    parser.add_argument('--opacity_reset_value', type=float, default=0.1,
                        help='Opacity cap applied by reset_opacity(). [T-M3, plan.md §12.8.23.3] '
                             'the default moved 0.01 -> 0.1 on fixed-UID evidence: a cap below '
                             'opt.opacity_cull pushes every point under the cull threshold, so the '
                             'next densify_and_prune removes 188215 of 246153 points -- three '
                             'quarters of the map -- and the CAL21 paired median PSNR drops 6.0 dB '
                             'without recovery. GaussianModel.reset_opacity() keeps its own 0.01 '
                             'default so the offline train.py pipeline is unchanged.')
    parser.add_argument('--size_prune_from_iter', type=int, default=3000,
                        help='First iteration whose densify_and_prune cycle enables size pruning '
                             '(max_screen_size=20). Deliberately NOT derived from '
                             '--opacity_reset_interval: the R3 arm turns resets off by pushing '
                             'opacity_reset_interval beyond the run, while §12.8.21.4 requires size '
                             'pruning to stay at iter>3000 in every arm.')
    # ── [T-M1, plan.md §12.8.23.1] measurement entry (no training-behaviour change) ──
    parser.add_argument('--eval_full_window', action='store_true', default=False,
                        help='Evaluate every camera in the current training window at each '
                             'test iteration instead of the five modulo-indexed samples, and '
                             'write the aggregate to eval_window_summary.csv. The renamed '
                             'eval_log_5sample*.csv columns keep the old calibre; the two are '
                             'never merged. Sampling, RNG and every training-side decision are '
                             'untouched.')
    parser.add_argument('--eval_frames_csv', action='store_true', default=False,
                        help='Write per-frame evaluation rows (keyed by RGB MD5) to '
                             'eval_frames.csv in the model directory.')
    parser.add_argument('--final_reeval', action='store_true', default=False,
                        help='After the training loop, re-evaluate every frame the map ever '
                             'trained on plus the hold-out set, and append those rows to '
                             'eval_frames.csv with phase=final. Requires --eval_frames_csv. '
                             'This is what makes the in-window gain and the post-eviction '
                             'regression measurable on the same image.')
    parser.add_argument('--frame_lifecycle_csv', action='store_true', default=False,
                        help='Record per-frame window entry, first selection, selection and '
                             'update counts, and window exit to frame_lifecycle.csv.')
    parser.add_argument('--frame_lifecycle_run_id', type=str, default='',
                        help='run_id column value for frame_lifecycle.csv.')
    parser.add_argument('--eval_fixed_uids_csv', type=str, default='',
                        help='CSV with a "uid" column naming a frozen review set (e.g. a '
                             'calibration pack manifest). Those frames are re-scored at every '
                             'test iteration as split=fixed_set, whether or not they are in the '
                             'current window, which is what makes a same-UID comparison across '
                             'the reset/prune phases possible. Costs one render + SSIM per '
                             'listed frame per checkpoint.')
    parser.add_argument('--eval_skip_lpips', action='store_true', default=False,
                        help='Evaluate PSNR/SSIM/L1 only. lpipsPyTorch constructs a new '
                             'VGG network per call (~1 s/frame), so re-evaluating several '
                             'hundred frames costs minutes. Affects checkpoint/reload rows '
                             'only; the in-loop phase=final rows already skip it.')
    # ── [T-M4, plan.md §12.8.23.4] online iteration-budget candidates (one at a time) ──
    parser.add_argument('--new_frame_priority_n', type=int, default=0,
                        help='While a window frame has been selected fewer than this many '
                             'times, sample it in preference to any older frame. 0 disables '
                             'the branch entirely (default).')
    parser.add_argument('--history_replay_every', type=int, default=0,
                        help='Every Nth iteration, sample uniformly from frames that already '
                             'left the window instead of training a window frame. 0 disables '
                             '(default). This is the only sampler that consumes the RNG.')
    parser.add_argument('--window_evict_by_updates', action='store_true', default=False,
                        help='Evict the window frame with the most optimizer updates instead '
                             'of the oldest one, so under-trained frames stay in the window '
                             'longer. Requires --frame_lifecycle_csv (it supplies the counts).')
    parser.add_argument('--fps_log_interval_sec', type=float, default=5.0,
                        help='[T-S6-0, plan §12] Emit a rolling main-loop FPS line every N seconds '
                             '(0 disables). Also writes fps_log.csv and TensorBoard scalars.')
    parser.add_argument('--fps_window_sec', type=float, default=5.0,
                        help='[T-S6-0/T-S6-1, plan §12] Rolling window length (seconds) for the main-loop '
                             'FPS tracker and the dynamic-voxel update-rate counters.')
    parser.add_argument('--fps_log_path', type=str, default='fps_log.csv',
                        help='[T-S6-0] CSV path for rolling FPS samples. Relative paths are written under '
                             'model_path; empty disables the CSV (log/TensorBoard still active).')
    parser.add_argument('--convergence_max_iterations', type=int, default=20,
                        help='Short-window acceptance deadline in training iterations.')
    parser.add_argument('--convergence_loss_target', type=float, default=0.05,
                        help='Pass only when the static-map training loss is at or below this value.')
    parser.add_argument('--convergence_psnr_target', type=float, default=23.0,
                        help='Pass only when the static-map training PSNR reaches this dB value.')
    parser.add_argument('--convergence_min_static_pixel_ratio', type=float, default=0.05,
                        help='Require at least this image fraction of valid static pixels before accepting metrics.')
    parser.add_argument('--convergence_stop_on_pass', action='store_true', default=False,
                        help='Stop a replay/online run when the convergence contract reaches pass, fail, or inconclusive.')
    parser.add_argument('--convergence_report_path', type=str, default='convergence_report.json',
                        help='JSON result path for the 20-iteration convergence contract.')
    parser.add_argument('--loss_plot_path', type=str, default='loss_curve.png',
                        help='Optional PNG loss curve path. Relative paths are written under model_path; empty disables plotting.')
    parser.add_argument('--loss_plot_interval', type=int, default=500,
                        help='Update the PNG loss curve every N iterations. <=0 disables periodic plot updates.')
    parser.add_argument('--lambda_normal_from_iter', type=int, default=7000,
                        help='Start the normal-consistency regularizer after this iteration (default keeps the historical schedule).')
    parser.add_argument('--lambda_dist_from_iter', type=int, default=3000,
                        help='Start the depth-distortion regularizer after this iteration (default keeps the historical schedule).')
    parser.add_argument('--robust_rgb_loss', action='store_true', default=False,
                        help='Compute RGB L1 loss only on low-residual pixels selected by --robust_loss_quantile.')
    parser.add_argument('--robust_rgb_loss_from_iter', type=int, default=0,
                        help='Delay robust RGB loss masking (quantile or robustnerf mode) until this '
                             'iteration. Early in training the whole frame is under-converged and the '
                             'residual distribution is not yet bimodal (static-low / distractor-high), '
                             'so trimming any quantile discards real learning signal instead of just '
                             'distractors. Mirrors --dynamic_detect_from_iter for the RGB-loss path.')
    parser.add_argument('--robust_loss_quantile', type=float, default=0.8,
                        help='Keep pixels with RGB residual <= this per-frame quantile when --robust_rgb_loss is enabled.')
    parser.add_argument('--robust_rgb_loss_mode', type=str, default='quantile',
                        choices=['quantile', 'robustnerf'],
                        help="RGB robust-loss algorithm when --robust_rgb_loss is set: 'quantile' "
                             "(fixed per-frame quantile, legacy) or 'robustnerf' (Sabour CVPR2023 "
                             "adaptive median + spatial diffusion).")
    parser.add_argument('--robustnerf_inlier_quantile', type=float, default=0.5,
                        help='RobustNeRF trimming quantile (paper uses 0.5=median). Inlier if residual <= this per-frame quantile.')
    parser.add_argument('--robustnerf_box_size', type=int, default=3,
                        help='RobustNeRF box-filter size for removing isolated inliers (paper 3).')
    parser.add_argument('--robustnerf_neighborhood', type=int, default=16,
                        help='RobustNeRF neighborhood window size for patch-level inlier diffusion (paper 16).')
    parser.add_argument('--robustnerf_neighborhood_tr', type=float, default=0.5,
                        help='RobustNeRF neighborhood inlier-fraction threshold T_R to promote a pixel back to inlier.')
    parser.add_argument('--residual_debug_dir', type=str, default='',
                        help='Directory for residual debug PNGs. Relative paths are written under model_path; empty disables saving.')
    parser.add_argument('--residual_debug_interval', type=int, default=0,
                        help='Save residual debug PNG every N iterations. <=0 disables interval-based saving.')
    parser.add_argument('--residual_debug_loss_threshold', type=float, default=0.0,
                        help='Save residual debug PNG when RGB loss exceeds this threshold. <=0 disables threshold-based saving.')
    parser.add_argument('--dynamic_mask_from_residual', action='store_true', default=False,
                        help='Build a dynamic pixel mask from high RGB residual pixels.')
    parser.add_argument('--dynamic_mask_from_depth', action='store_true', default=False,
                        help='Add time-aligned LiDAR-vs-rendered-depth inconsistencies to the dynamic mask.')
    parser.add_argument('--depth_source', type=str, default='single_frame',
                        choices=['single_frame', 'multiframe_integrated'],
                        help='Depth source for the depth dynamic mask: single_frame uses the per-keyframe '
                             'sparse LiDAR projection; multiframe_integrated accumulates point clouds over a '
                             'time window (plan §9.13 C-Y2) to raise coverage.')
    parser.add_argument('--depth_integration_window_sec', type=float, default=3.0,
                        help='Time window (+/-) around the keyframe for multiframe LiDAR integration.')
    parser.add_argument('--depth_integration_max_m', type=float, default=15.0,
                        help='Max depth (m) kept by multiframe LiDAR integration.')
    parser.add_argument('--dynamic_depth_abs_threshold', type=float, default=0.3,
                        help='Absolute LiDAR/rendered-depth disagreement (metres) for dynamic candidates.')
    parser.add_argument('--dynamic_depth_dilate', type=int, default=0,
                        help='Optional dilation kernel for depth dynamic candidates. <=1 disables dilation.')
    parser.add_argument('--dynamic_depth_min_alpha', type=float, default=0.5,
                        help='Require this rendered alpha before depth disagreement can mark a dynamic pixel.')
    parser.add_argument('--dynamic_mask_fuse', choices=('and', 'or'), default='and',
                        help='Fuse RGB residual and depth candidates; and is conservative, or improves recall.')
    parser.add_argument('--dynamic_mask_quantile', type=float, default=0.7,
                        help='Mark pixels above this residual quantile as dynamic when --dynamic_mask_from_residual is enabled.')
    parser.add_argument('--dynamic_mask_abs_threshold', type=float, default=0.0,
                        help='Also require residual above this absolute value for dynamic masks. <=0 disables absolute filtering.')
    parser.add_argument('--dynamic_mask_dilate', type=int, default=5,
                        help='Odd max-pool dilation kernel for residual dynamic masks. <=1 disables dilation.')
    parser.add_argument('--dynamic_mask_dir', type=str, default='',
                        help='Directory for dynamic mask PNGs. Relative paths are written under model_path; empty disables saving.')
    parser.add_argument('--dynamic_mask_interval', type=int, default=0,
                        help='Save dynamic mask PNG every N iterations. <=0 disables saving.')
    parser.add_argument('--dynamic_mask_load_dir', type=str, default='',
                        help='[T-B2-0, plan §11.4] Load FIXED dynamic mask PNGs from this dir instead of live '
                             'residual/depth gating. Reads kf{view_uid:06d}.png for the current keyframe; a '
                             'missing/mis-sized file is a hard error (no silent skip). Empty disables loading. '
                             'Distinct from --dynamic_mask_dir which only SAVES masks produced during training.')
    parser.add_argument('--exclude_dynamic_from_rgb_loss', action='store_true', default=False,
                        help='Do not train the static map on residual-dynamic pixels.')
    parser.add_argument('--dynamic_candidate_dir', type=str, default='',
                        help='Directory for depth-supported 3D dynamic candidate PLYs.')
    parser.add_argument('--dynamic_candidate_interval', type=int, default=0,
                        help='Save/update dynamic candidates every N iterations. <=0 disables files and publishing cadence.')
    parser.add_argument('--dynamic_voxel_dir', type=str, default='',
                        help='Directory for temporally confirmed dynamic voxel PLYs.')
    parser.add_argument('--dynamic_voxel_size', type=float, default=0.1,
                        help='Dynamic voxel side length in metres.')
    parser.add_argument('--dynamic_voxel_min_hits', type=int, default=3,
                        help='Observations required before a candidate voxel is published.')
    parser.add_argument('--dynamic_voxel_max_age_sec', type=float, default=0.5,
                        help='Discard a dynamic voxel after this many seconds without a source observation.')
    parser.add_argument('--dynamic_voxel_min_observation_dt', type=float, default=0.01,
                        help='Minimum source-time separation before the same voxel receives another hit.')
    parser.add_argument('--dynamic_voxel_min_observation_span_sec', type=float, default=0.05,
                        help='Require confirmed voxel hits to span this much source time.')
    parser.add_argument('--dynamic_voxel_observation_window_sec', type=float, default=0.5,
                        help='Only count distinct voxel observations inside this source-time window.')
    parser.add_argument('--dynamic_detect_from_iter', type=int, default=0,
                        help='Delay dynamic-object detection (residual and depth masks) and pruning until this '
                             'iteration. Early iterations have uniformly high residual before the photometric '
                             'fit converges, which otherwise misclassifies static background as dynamic and '
                             'causes prune/regrow oscillation. 0 (default) = no delay, matches prior behavior.')
    parser.add_argument('--prune_dynamic_gaussians', action='store_true', default=False,
                        help='Prune Gaussians inside confirmed dynamic voxels after inspecting candidate PLYs.')
    parser.add_argument('--dynamic_opacity_decay', action='store_true', default=False,
                        help='Soft alternative to hard prune_points() for confirmed-dynamic Gaussians: '
                             'multiplicatively decay opacity in place instead of deleting immediately, '
                             'avoiding prune/regrow oscillation when a voxel dynamic-confirmation flickers. '
                             'Only takes effect when --prune_dynamic_gaussians is also set.')
    parser.add_argument('--dynamic_opacity_decay_rate', type=float, default=0.5,
                        help='Multiplicative opacity decay factor applied per confirmed-dynamic iteration '
                             '(0<rate<1; smaller = faster decay).')
    parser.add_argument('--dynamic_opacity_prune_threshold', type=float, default=0.005,
                        help='Once a decayed Gaussian opacity falls below this value it is hard-pruned, '
                             'so fully-decayed points do not accumulate indefinitely.')
    parser.add_argument('--publish_dynamic_voxels', action='store_true', default=False,
                        help='Publish confirmed depth-supported voxels as /slam_2dgs/dynamic_voxels PointCloud2.')
    parser.add_argument('--dynamic_voxel_publish_interval', type=int, default=1,
                        help='Publish an updated dynamic voxel cloud every N training iterations.')
    parser.add_argument('--dynamic_voxel_frontend_max_latency_sec', type=float, default=0.1,
                        help='Publish non-empty front-end voxels only when each cell is fresher than this limit.')
    parser.add_argument('--dynamic_voxel_frame_id', type=str, default='',
                        help='Required FAST-LIVO2 map frame for published dynamic voxel centres; empty disables publishing.')
    parser.add_argument('--sample_recent_prob', type=float, default=0.8,
                        help='Probability of sampling viewpoint from recent keyframes [0,1].')
    parser.add_argument('--recent_sampling_window', type=int, default=12,
                        help='When sampling recent views, pick within the latest K keyframes. <=0 disables recent-view bias.')
    parser.add_argument('--mixed_batch', action='store_true', default=False,
                        help='Enable mixed-batch viewpoint scheduling for online SLAM training.')
    parser.add_argument('--mixed_latest_ratio', type=float, default=0.6,
                        help='Fraction of mixed-batch slots reserved for the latest keyframe.')
    parser.add_argument('--mixed_covisible_ratio', type=float, default=0.2,
                        help='Fraction of mixed-batch slots reserved for recent/covisible keyframes.')
    parser.add_argument('--covisible_window', type=int, default=8,
                        help='When mixed-batch is enabled, treat the latest K keyframes as covisible candidates.')
    parser.add_argument('--mixed_batch_period', type=int, default=10,
                        help='Number of scheduling slots in one mixed-batch cycle.')
    parser.add_argument('--mixed_batch_debug', action='store_true', default=False,
                        help='Log mixed-batch scheduling decisions.')
    parser.add_argument('--freeze_map_after_bootstrap', action='store_true',
                        help='Diagnostics: initialize gaussians from first cloud, then disable online point-cloud extension.')
    parser.add_argument('--disable_pointcloud_sampling', action='store_true',
                        help='Disable voxel / distance / gray-based point-cloud sampling.')
    parser.add_argument('--pointcloud_voxel_size', type=float, default=0.05,
                        help='Voxel size for point-cloud downsampling in meters. <=0 uses a scene-scale fallback.')
    parser.add_argument('--pointcloud_near_keep_prob', type=float, default=1.0,
                        help='Keep probability for near points after voxel downsampling.')
    parser.add_argument('--pointcloud_mid_keep_prob', type=float, default=0.6,
                        help='Keep probability for mid-range points after voxel downsampling.')
    parser.add_argument('--pointcloud_far_keep_prob', type=float, default=0.3,
                        help='Keep probability for far points after voxel downsampling.')
    parser.add_argument('--pointcloud_gray_keep_prob', type=float, default=0.5,
                        help='Multiplier applied to near-constant grey points.')
    parser.add_argument('--pointcloud_gray_std_thresh', type=float, default=0.01,
                        help='RGB channel-std threshold below which points are treated as grey.')
    parser.add_argument('--merge_every', type=int, default=5,
                        help='Run Gaussian merge after this many densify cycles.')
    parser.add_argument('--merge_voxel_size', type=float, default=0.02,
                        help='Voxel size (meters) used by Gaussian merge.')
    parser.add_argument('--merge_grad_threshold', type=float, default=1e-6,
                        help='Merge only when mean xyz gradient norm is below this threshold.')
    parser.add_argument('--merge_min_group_points', type=int, default=2,
                        help='Minimum points in one voxel group before merge is considered.')
    parser.add_argument('--merge_radius_scale', type=float, default=1.5,
                        help='Scale multiplier applied to the representative point after merge.')
    parser.add_argument('--merge_max_spread_ratio', type=float, default=0.75,
                        help='Merge only if group spread is <= this ratio times voxel size.')
    parser.add_argument('--merge_debug', action='store_true',
                        help='Log per-group merge diagnostics.')
    parser.add_argument('--merge_reset_momentum', action='store_true', default=False,
                        help='[新] Merge 后将合并点的 Adam 动量(exp_avg/exp_avg_sq)清零，'
                             '避免旧动量驱动新点偏离正确位置。'
                             '默认 False 保留原有继承行为，方便消融对比。')
    parser.add_argument('--merge_normal_threshold', type=float, default=0.0,
                        help='Require merged Gaussian groups to satisfy a minimum normal cosine similarity. <=0 disables the check.')
    parser.add_argument('--merge_avg_attributes', action='store_true', default=False,
                        help='Average f_dc/opacity/rotation inside merged groups instead of inheriting representative-point attributes.')
    parser.add_argument('--use_masked_adam', action='store_true', default=False,
                        help='Use MaskedAdam optimizer instead of standard Adam (disabled by default)')
    parser.add_argument('--use_vectorized_dedup', action='store_true', default=False,
                        help='[新] 用向量化体素哈希替代三层 for 循环做点云去重，'
                             '速度提升 10~100x。去重半径语义略有差异（不含 3×3×3 邻域扩展）。'
                             '默认 False 保留原始循环行为，方便消融对比。')
    parser.add_argument('--eval_wall_sec', type=float, nargs='+', default=None,
                        help='E-S6-R3 G3: 训练开始后在这些墙钟秒数各做一次评测，逐帧写 '
                             'wall_eval_frames.csv；默认不启用。')
    parser.add_argument('--eval_wall_fast', action='store_true', default=False,
                        help='E-S6-R3 G4: 墙钟评测只算 test、不算 LPIPS，缩短训练中断；'
                             '只在 --eval_wall_sec 触发的评测上生效。')
    parser.add_argument('--use_exact_vectorized_dedup', action='store_true', default=True,
                        help='E-S6-R3 G2: numpy 版 3x3x3 邻域去重，与循环逐点等价'
                             '（同为截断量化）；G4 后默认开启，保留此开关以兼容旧命令。')
    parser.add_argument('--loop_dedup', dest='use_exact_vectorized_dedup', action='store_false',
                        help='E-S6-R3 G4: 回到 G4 之前的 Python 循环去重路径（用于复现旧 run）。')
    parser.add_argument('--lockfree_dedup', action='store_true', default=False,
                        help='E-S6-R2 O2b: run the KD-tree dedup outside gaussians_lock with an '
                             'epoch recheck and atomic commit (default False = original in-lock path).')
    parser.add_argument('--use_epoch_dedup', dest='lockfree_dedup', action='store_true', default=False,
                        help='E-S6-R2 phase 3 alias for --lockfree_dedup (Arm D: epoch-recheck '
                             'lock-external dedup).')
    parser.add_argument('--use_fov_merge', action='store_true',
                        help='Use FOV-local merge instead of global merge.')
    parser.add_argument('--slam_densify_defaults', action='store_true', default=False,
                        help='Use SLAM-oriented densify defaults for sparse LiDAR (init scale, interval, grad threshold).')

    parser.add_argument('--min_visible_gaussians_for_merge', type=int, default=128,
                        help='Skip merge if visible Gaussian count is below this threshold.')

    args = parser.parse_args(sys.argv[1:])
    if args.use_vectorized_dedup:
        # explicit --use_vectorized_dedup (floor, same-voxel) keeps its old meaning;
        # resolved here so slam_cfg.json records the path actually used
        args.use_exact_vectorized_dedup = False
    if args.slam_densify_defaults:
        args.densification_interval = 20
        args.densify_grad_threshold = 1e-4
        args.init_scale_multiplier = 1.5
    args.save_iterations.append(args.iterations)

    torch.manual_seed(args.seed)
    torch.cuda.manual_seed_all(args.seed)
    np.random.seed(args.seed)
    random_seed(args.seed)

    print("Optimizing " + args.model_path)

    # ── [改动] 删除 safe_state()
    # 原来 safe_state(args.quiet) 会设置随机种子并重定向 stdout，
    # 在 SLAM 在线模式下随机种子没有意义（每次数据都不同），删去。
    # 若需要可以保留 sys.stdout 重定向部分：
    if args.quiet:
        sys.stdout = open(os.devnull, 'w')

    # network_gui 初始化（不变）
    network_gui.init(args.ip, args.port)
    torch.autograd.set_detect_anomaly(args.detect_anomaly)
    _ss_no_add = bool(getattr(args, 'screenspace_buffer_no_add', False))
    _ss_reuse = bool(getattr(args, 'reuse_screenspace_buffer', False))
    if _ss_no_add and _ss_reuse:
        raise SystemExit('--screenspace_buffer_no_add (V2) must not be combined with '
                         '--reuse_screenspace_buffer (V1)')
    if _ss_no_add:
        # E-S6-R2 Task-O4c V2 (conditional): reuse + drop the second allocation.
        configure_screenspace_buffer('reuse_no_add', reset=True)
        print('[train_slam] screenspace buffer reuse WITHOUT +0 enabled (O4c V2)')
    elif _ss_reuse:
        # E-S6-R2 Task-O4c V1: explicit opt-in; default path has no cache.
        configure_screenspace_buffer('reuse', reset=True)
        print('[train_slam] screenspace buffer reuse enabled (O4c V1)')

    # ── [改动] slam_args 单独传入，不混入 dataset/opt/pipe ────────────────────
    # 原来 training() 只有 dataset/opt/pipe/... 参数。
    # 新增 slam_args=args 把相机参数和 window_size 等传进去，
    # 避免污染 ModelParams / OptimizationParams 的命名空间。
    training(
        lp.extract(args), op.extract(args), pp.extract(args),
        args.test_iterations, args.save_iterations,
        args.checkpoint_iterations, args.start_checkpoint,
        slam_args=args,     # ← 新增
    )

    print("\nTraining complete.")
