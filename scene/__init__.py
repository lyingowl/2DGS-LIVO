#
# Copyright (C) 2023, Inria
# GRAPHDECO research group, https://team.inria.fr/graphdeco
# All rights reserved.
#
# This software is free for non-commercial, research and evaluation use
# under the terms of the LICENSE.md file.
#
# For inquiries contact  george.drettakis@inria.fr
#
# ─────────────────────────────────────────────────────────────────────────────
# SLAM-2DGS rewrite of scene/__init__.py
#
# Replaces the offline `Scene` class with two online providers:
#
#   CameraProvider   – consumes keyframes from SLAMDataBridge.keyframe_queue
#                      and exposes get_train_cameras() / get_test_cameras()
#                      with the same list-of-Camera signature that render()
#                      expects.
#
#   PointCloudProvider – consumes point-cloud dicts from
#                        SLAMDataBridge.pointcloud_queue and drives
#                        gaussians.create_from_pcd() on the first frame, then
#                        gaussians.extend_xyz() on subsequent frames.
#                        A threading.Lock protects all gaussians mutations so
#                        that the training loop can safely call
#                        optimizer.step() without racing the ingestion thread.
#
# Interfaces intentionally preserved for downstream callers
# (train_slam.py, training_report, densification …):
#
#   camera_provider.get_train_cameras()  → List[Camera]   (same as scene.getTrainCameras())
#   camera_provider.get_test_cameras()   → List[Camera]
#   camera_provider.cameras_extent       → float
#   camera_provider.model_path           → str
#   point_provider.gaussians             → GaussianModel  (same object passed in)
#
# Future dual-map hooks are marked with  # [DUAL-MAP]  comments so they are
# easy to find when implementing dynamic/static classification.
# ─────────────────────────────────────────────────────────────────────────────

import os
import math
import json
import threading
import time
import traceback
from collections import deque
from typing import List, Optional, Dict, Any

import numpy as np
import torch
import rospy

from scene.gaussian_model import GaussianModel
from utils.camera_utils import Camera          # 2DGS Camera dataclass
# BasicPointCloud is a lightweight namedtuple used by create_from_pcd
from scene.dataset_readers import BasicPointCloud
from scene.pose_filter_utils import (
    rotation_geodesic_deg as _pose_rotation_geodesic_deg,
    pose_filter_decision as _pose_filter_decision,
)
from utils.image_identity import attach_identity

# [T8] Re-export the offline Scene class so the public offline entry points
# (train.py / render.py / view.py, which still do `from scene import Scene`)
# keep working unchanged.  The offline class lives in scene/offline_scene.py;
# the SLAM providers below stay the default camera/pointcloud source for
# train_slam.py.  See plan.md §7.11.11 T8.
from scene.offline_scene import Scene  # noqa: E402,F401


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _estimate_cameras_extent(cameras: list) -> float:
    """
    Approximate scene radius the same way the original NeRF normalisation
    does: mean distance of camera centres from their centroid.
    Returns a sensible fallback (5.0) when fewer than 2 cameras are known.
    """
    if len(cameras) < 2:
        return 5.0
    centres = np.stack([c.camera_center.cpu().numpy() for c in cameras])
    centroid = centres.mean(axis=0)
    extent = float(np.linalg.norm(centres - centroid, axis=1).mean())
    return max(extent, 1.0)

def _rotation_geodesic_deg(R_prev: np.ndarray, R_curr: np.ndarray) -> float:
    """Geodesic angle (deg) between two rotation matrices.

    Thin wrapper around scene.pose_filter_utils.rotation_geodesic_deg so the
    online and replay ingest paths share one implementation.
    """
    return _pose_rotation_geodesic_deg(R_prev, R_curr)


def _keyframe_to_camera(kf: Dict[str, Any], cam_id: int,
                         fx: float, fy: float,
                         cx: float, cy: float,
                         width: int, height: int) -> Camera:
    """
    Build a 2DGS ``Camera`` from a keyframe dict produced by ros_bridge:
        kf = {'image': np.ndarray (H,W,3) uint8 RGB,
               'pose':  np.ndarray (4,4)  T_world_to_camera,
               'ts':    float}

    Intrinsics (fx, fy, cx, cy, width, height) are supplied by
    CameraProvider (set once from ROS params or a calibration file).
    """
    # Normalise image to [0, 1] float tensor (C, H, W)
    img_np = kf['image'].astype(np.float32) / 255.0

    # 实际输入图像分辨率（优先使用真实帧尺寸）
    img_h, img_w = img_np.shape[:2]

    # 若标定分辨率与实际图像分辨率不同，按比例缩放内参，避免 FoV 尺度错误
    # （典型现象：结构正确但只出现在图像中心，周围大面积黑边）
    sx = float(img_w) / float(width) if width > 0 else 1.0
    sy = float(img_h) / float(height) if height > 0 else 1.0
    fx_eff = float(fx) * sx
    fy_eff = float(fy) * sy
    cx_eff = float(cx) * sx
    cy_eff = float(cy) * sy

    # 固定约定：上游输入即 world->camera (w2c)
    T_w2c = kf['pose']

    # 与 dataset_readers.py 保持一致：
    #   R = w2c[:3,:3].T
    #   T = w2c[:3,3]
    R = T_w2c[:3, :3].T.astype(np.float32)
    T = T_w2c[:3, 3].astype(np.float32)

    gt_image = torch.from_numpy(img_np).permute(2, 0, 1)  # (3, H, W)

    cam = Camera(
        colmap_id=cam_id,
        R=R,
        T=T,
        FoVx=2 * math.atan(img_w / (2 * fx_eff)),
        FoVy=2 * math.atan(img_h / (2 * fy_eff)),
        image=gt_image,
        gt_alpha_mask=None,
        image_name=f"frame_{cam_id:06d}",
        uid=cam_id,
    )

    # 保存时间戳，供 get_lidar_depth_at 做时间对齐
    cam.ts = kf.get('ts', 0.0)
    # T-S6 fix (review §AW/§AX): the online camera must expose the message
    # header timestamp and the matched LiDAR cloud timestamp so the downstream
    # dynamic-voxel observation clock is real instead of silently NaN.
    cam.header_ts = float(kf.get('header_ts', cam.ts))
    cam.lidar_cloud_ts = float('nan')
    # 记录生效内参与原始图像分辨率，便于日志诊断
    cam.fx = fx_eff
    cam.fy = fy_eff
    cam.cx = cx_eff
    cam.cy = cy_eff
    cam.calib_width = width
    cam.calib_height = height
    cam.image_width_input = img_w
    cam.image_height_input = img_h
    # [T-M1, plan 12.8.23.1 item 4] stable physical-frame identity.  The online
    # path previously exposed only `uid`, which is a per-process counter and moves
    # between runs; `odom_header_ts` reached the keyframe dict (ros_bridge.py:256)
    # but was never carried onto the camera.
    attach_identity(cam, image_np=kf['image'], odom_header_ts=kf.get('odom_header_ts'))
    return cam


# ─────────────────────────────────────────────────────────────────────────────
# CameraProvider
# ─────────────────────────────────────────────────────────────────────────────

class CameraProvider:
    """
    Online replacement for Scene.train_cameras / Scene.test_cameras.

    Ingestion thread
    ----------------
    Runs independently of the training loop.  Drains keyframe_queue,
    converts each dict to a 2DGS Camera, and appends it to an internal
    sliding window deque.

    Thread safety
    -------------
    ``_cameras_lock`` guards ``_train_cameras`` and ``_test_cameras``.
    get_train_cameras() returns a *snapshot copy* so the training loop
    can iterate over it without holding the lock.

    Parameters
    ----------
    keyframe_queue : Queue
        Shared queue from SLAMDataBridge.
    model_path : str
        Output directory (mirrors Scene.model_path).
    fx, fy, cx, cy : float
        Camera intrinsics (pixels).  Set from ROS params or calib file.
    width, height : int
        Image dimensions.
    window_size : int
        Max number of frames kept in the local training window.
        Older frames are evicted (FIFO).  -1 means unlimited.
    test_every : int
        Every N-th ingested keyframe is also added to the test set.
    """

    def __init__(
        self,
        keyframe_queue,
        model_path: str,
        fx: float, fy: float,
        cx: float, cy: float,
        width: int, height: int,
        window_size: int = 32,
        test_every:  int = 8,
        max_pose_step_m: float = 0.8,
        max_pose_rot_deg: float = 25.0,
        min_pose_step_m: float = 0.1,
        min_pose_rot_deg: float = 5.0,
        max_keyframe_age_sec: float = 4.0,
        lidar_depth_max_dt: float = 0.3,
        recorder=None,
        frame_identity_probe=None,
        frame_lifecycle=None,
        iteration_ref=None,
        evict_by_updates: bool = False,
    ):
        self.model_path     = model_path
        self.cameras_extent = 5.0           # updated live as cameras arrive

        self._kf_queue   = keyframe_queue
        self._fx, self._fy = fx, fy
        self._cx, self._cy = cx, cy
        self._width  = width
        self._height = height
        self._window_size = window_size
        self._test_every  = test_every
        self._max_pose_step_m = float(max_pose_step_m)
        self._max_pose_rot_deg = float(max_pose_rot_deg)
        self._max_keyframe_age_sec = float(max_keyframe_age_sec)
        self._min_pose_step_m = float(min_pose_step_m)
        self._min_pose_rot_deg = float(min_pose_rot_deg)
        self._lidar_depth_max_dt = float(lidar_depth_max_dt)
        self._recorder = recorder
        # [T-S6-R3-Q0] diagnostic-only frame-identity recording (None = OFF)
        self._probe = frame_identity_probe
        # [T-M1, plan 12.8.23.1 item 5] per-frame lifecycle recorder (None = OFF)
        self._frame_lifecycle = frame_lifecycle
        # The ingest thread runs beside the training loop, so lifecycle events are
        # stamped with the training iteration through this shared holder.
        self._iteration_ref = iteration_ref
        # [T-M4, plan 12.8.23.4] window refresh policy: evict the best-trained frame
        # instead of the oldest one.  Needs the lifecycle counts, so it silently
        # stays FIFO when --frame_lifecycle_csv is not enabled.
        self._evict_by_updates = bool(evict_by_updates) and self._frame_lifecycle is not None

        self._cameras_lock: threading.Lock = threading.Lock()
        # deque enforces the sliding window automatically when maxlen is set
        _maxlen = window_size if window_size > 0 else None
        self._train_cameras: deque = deque(maxlen=_maxlen)
        self._test_cameras:  list  = []          # kept forever (small subset)
        # Every frame ever taken into the training window, evicted ones included
        # (T-M1 history re-evaluation).  References only, no copies.
        self._train_history: List[Any] = []

        self._cam_id_counter: int = 0
        self._total_ingested: int = 0
        self._prev_cam_center: Optional[np.ndarray] = None
        self._prev_w2c_R: Optional[np.ndarray] = None
        self._bridge = None

        # [DUAL-MAP] per-camera photometric-error history will live here
        # self._cam_photo_errors: Dict[int, float] = {}

        os.makedirs(model_path, exist_ok=True)

        # Start ingestion thread
        self._stop_event = threading.Event()
        self._ingest_thread = threading.Thread(
            target=self._ingest_loop, daemon=True, name='cam_provider_ingest'
        )
        self._ingest_thread.start()
        rospy.loginfo('[CameraProvider] Started. window_size=%d', window_size)
        rospy.loginfo('[CameraProvider] max_keyframe_age_sec=%.3f', self._max_keyframe_age_sec)

    # ── public API (mirrors Scene) ──────────────────────────────────────────

    def get_train_cameras(self, scale: float = 1.0) -> List[Camera]:
        """Return a snapshot of the current local training window."""
        with self._cameras_lock:
            return list(self._train_cameras)          # shallow copy

    def get_test_cameras(self, scale: float = 1.0) -> List[Camera]:
        """Return all accumulated test cameras."""
        with self._cameras_lock:
            return list(self._test_cameras)

    def get_history_train_cameras(self, scale: float = 1.0) -> List[Camera]:
        """Every frame ever trained on, including those evicted from the window."""
        return list(self._train_history)

    def get_cameras_by_uids(self, uids) -> List[Camera]:
        """Fixed review set, resolved over everything ingested so far.

        Unlike replay, the live provider only knows frames that have already
        arrived, so a requested uid that has not been ingested yet is simply
        absent rather than scored against an untrained region.
        """
        wanted = [int(u) for u in uids]
        by_uid = {}
        for cam in list(self._train_history) + list(self._test_cameras):
            by_uid.setdefault(int(getattr(cam, 'frame_uid', getattr(cam, 'uid', -1))), cam)
        return [by_uid[u] for u in wanted if u in by_uid]

    def _lf_iteration(self) -> int:
        """Current training iteration for lifecycle stamps, -1 when unavailable."""
        ref = self._iteration_ref
        if ref is None:
            return -1
        try:
            return int(ref[0])
        except (IndexError, TypeError, ValueError):
            return -1

    def has_cameras(self) -> bool:
        return len(self._train_cameras) > 0

    def wait_for_first_frame(self, timeout: float = 30.0) -> bool:
        """Block until at least one camera is available. Returns False on timeout."""
        deadline = time.time() + timeout
        while time.time() < deadline and not rospy.is_shutdown():
            if self.has_cameras():
                return True
            time.sleep(0.05)
        return False

    # ── ingestion thread ────────────────────────────────────────────────────

    def _ingest_loop(self):
        while not self._stop_event.is_set() and not rospy.is_shutdown():
            try:
                kf = self._kf_queue.get(timeout=0.1)
            except Exception:
                continue                              # timeout – loop again

            # [T-S6-R3-Q0 W-3] When no probe is attached this loop keeps the
            # original behaviour exactly (count only, no retained kf objects);
            # the flushed list is materialised only for the diagnostic probe.
            flushed = None if self._probe is None else []
            dropped = 0
            while not self._kf_queue.empty():
                if flushed is not None:
                    flushed.append(kf)
                try:
                    kf = self._kf_queue.get_nowait()
                    dropped += 1
                except Exception:
                    if flushed is not None:
                        kf = flushed.pop()
                        dropped -= 1
                    break
            if dropped > 0:
                if flushed is not None:
                    self._probe.record_flush(flushed)
                rospy.logwarn_throttle(
                    2.0,
                    '[CameraProvider] Flushed %d stale frames, keeping latest ts=%.3f',
                    dropped, float(kf.get('ts', 0))
                )

            # T-S6 fix (review §AW): use the same clock the message stamps come
            # from. Under ROS sim time `time.time()` (wall) is epochs away from
            # bag/ROS stamps, which previously dropped every keyframe as stale.
            now_ts = (rospy.Time.now().to_sec()
                      if rospy.get_param('/use_sim_time', False) else time.time())
            kf_ts = float(kf.get('ts', now_ts))
            recv_ts = float(kf.get('recv_ts', kf_ts))
            keyframe_age = now_ts - kf_ts
            recv_age = now_ts - recv_ts

            rospy.loginfo_throttle(
                2.0,
                '[CameraProvider] keyframe queue=%d age=%.3f s recv_age=%.3f s mode=%s',
                self._kf_queue.qsize(), keyframe_age, recv_age, kf.get('time_mode', 'header'),
            )

            if self._max_keyframe_age_sec > 0 and keyframe_age > self._max_keyframe_age_sec:
                if self._probe is not None:
                    self._probe.record_drop('stale', kf)
                rospy.logwarn_throttle(
                    1.0,
                    '[CameraProvider] Drop stale keyframe: age=%.3f s recv_age=%.3f s limit=%.3f s',
                    keyframe_age, recv_age, self._max_keyframe_age_sec,
                )
                continue

            cam = _keyframe_to_camera(
                kf, self._cam_id_counter,
                self._fx, self._fy,
                self._cx, self._cy,
                self._width, self._height,
            )

            # 绑定当前时刻最近的点云深度图，供训练时直接用
            if self._bridge is not None:
                try:
                    K_np = np.array([
                        [cam.fx, 0, cam.cx],
                        [0, cam.fy, cam.cy],
                        [0, 0, 1]
                    ], dtype=np.float32)
                    lidar_depth, lidar_dt, cloud_ts = self._bridge.get_lidar_depth_with_metadata(
                        query_ts=float(kf.get('ts', 0.0)),
                        pose=kf['pose'],          # w2c，与 get_lidar_depth_at 约定一致
                        K=K_np,
                        H=cam.image_height_input,
                        W=cam.image_width_input,
                        max_dt=self._lidar_depth_max_dt,
                    )
                    cam.lidar_depth = lidar_depth
                    cam.lidar_depth_dt = float(lidar_dt) if lidar_dt is not None else 0.0
                    # T-S6 fix (review §AW/§AX): expose the matched LiDAR cloud
                    # source time so the dynamic-voxel observation clock uses the
                    # LiDAR sensor clock instead of silently falling back to NaN.
                    if lidar_depth is not None and cloud_ts is not None:
                        cam.lidar_cloud_ts = float(cloud_ts)
                except Exception as e:
                    rospy.logwarn_throttle(5.0, '[CameraProvider] lidar_depth bind failed: %s', e)
                    cam.lidar_depth = None

            pose_drop_reason = None
            is_test_frame = False
            with self._cameras_lock:
                cur_center = cam.camera_center.detach().cpu().numpy().copy()
                cur_w2c_R = cam.R.T.astype(np.float64)

                if self._prev_cam_center is not None:
                    step = float(np.linalg.norm(cur_center - self._prev_cam_center))
                    rot_deg = (_rotation_geodesic_deg(self._prev_w2c_R, cur_w2c_R)
                               if self._prev_w2c_R is not None else 0.0)

                    # 位姿异常帧过滤：防止某一帧错误位姿把训练瞬间拉崩
                    # 使用共享 helper（scene/pose_filter_utils.py），与离线 replay 路径共用一套阈值语义
                    _keep, _drop_reason = _pose_filter_decision(
                        step, rot_deg,
                        max_pose_step_m=self._max_pose_step_m,
                        max_pose_rot_deg=self._max_pose_rot_deg,
                        min_pose_step_m=self._min_pose_step_m,
                        min_pose_rot_deg=self._min_pose_rot_deg,
                    )
                    if not _keep:
                        pose_drop_reason = _drop_reason
                        if _drop_reason == 'outlier':
                            rospy.logwarn_throttle(
                                1.0,
                                '[CameraProvider] Drop outlier pose: step=%.3f m rot=%.2f deg '
                                '(limits: %.3f m / %.2f deg).',
                                step, rot_deg, self._max_pose_step_m, self._max_pose_rot_deg,
                            )
                        else:
                            rospy.logwarn_throttle(
                                1.0,
                                '[CameraProvider] Drop low-motion pose: step=%.3f m rot=%.2f deg '
                                '(limits: %.3f m / %.2f deg).',
                                step, rot_deg, self._min_pose_step_m, self._min_pose_rot_deg,
                            )
                    else:
                        rospy.loginfo_throttle(
                            2.0,
                            '[CameraProvider] camera step=%.4f m, rot=%.2f deg, extent=%.4f',
                            step, rot_deg, self.cameras_extent,
                        )
                        if step > 2.0:
                            rospy.logwarn_throttle(
                                2.0,
                                '[CameraProvider] Large frame-to-frame motion %.3f m. '
                                'Check odometry scale / pose convention.',
                                step,
                            )

                if pose_drop_reason is None:
                    self._total_ingested += 1
                    self._prev_cam_center = cur_center
                    self._prev_w2c_R = cur_w2c_R
                    is_test_frame = (self._test_every > 0
                                     and self._total_ingested % self._test_every == 0)

                    if self._total_ingested == 1:
                        rospy.loginfo(
                            '[CameraProvider] First frame: image=%dx%d, calib=%dx%d, '
                            'fx=%.2f fy=%.2f cx=%.2f cy=%.2f, pose_mode=w2c',
                            cam.image_width_input, cam.image_height_input,
                            cam.calib_width, cam.calib_height,
                            cam.fx, cam.fy, cam.cx, cam.cy,
                        )

                    # Sparse test set: every N-th frame is held out from training
                    # instead of also being trained on, so get_test_cameras()
                    # measures held-out generalization rather than leaking frames
                    # that were just fit (mirrors the same divert-not-duplicate
                    # fix applied to ReplayCameraProvider in replay_bridge.py).
                    if is_test_frame:
                        self._test_cameras.append(cam)
                        if self._frame_lifecycle is not None:
                            self._frame_lifecycle.note_holdout(cam, self._lf_iteration())
                    else:
                        # The deque evicts silently once maxlen is hit, so capture
                        # the outgoing frame first: window exit is one of the five
                        # lifecycle events T-M1 has to report.
                        maxlen = self._train_cameras.maxlen
                        evicted = None
                        if maxlen is not None and len(self._train_cameras) >= maxlen:
                            if self._evict_by_updates:
                                evicted = self._frame_lifecycle.most_updated(
                                    list(self._train_cameras))
                                if evicted is not None:
                                    # Removing explicitly keeps the deque below maxlen
                                    # so the incoming append cannot evict a second frame.
                                    self._train_cameras.remove(evicted)
                            else:
                                evicted = self._train_cameras[0]
                        self._train_cameras.append(cam)
                        self._train_history.append(cam)
                        if self._frame_lifecycle is not None:
                            _iter = self._lf_iteration()
                            if evicted is not None:
                                self._frame_lifecycle.note_exit(evicted, _iter, 'evicted')
                            self._frame_lifecycle.note_entry(cam, _iter, 'train')

                    # Recompute scene radius estimate
                    self.cameras_extent = _estimate_cameras_extent(
                        list(self._train_cameras)
                    )

            if pose_drop_reason is not None:
                if self._probe is not None:
                    self._probe.record_drop(pose_drop_reason, kf)
                continue

            if self._recorder is not None:
                try:
                    self._recorder.save_keyframe(cam)
                except Exception as exc:
                    rospy.logwarn_throttle(5.0, '[CameraProvider] replay record keyframe failed: %s', exc)

            if self._probe is not None:
                self._probe.record_frame(
                    cam, kf, 'test' if is_test_frame else 'train',
                    queue_depth=self._kf_queue.qsize())

            self._cam_id_counter += 1

            # [DUAL-MAP] hook: when a frame is evicted from the deque (because
            # maxlen was exceeded) we could call point_provider.on_frame_evicted()
            # to trigger static/dynamic classification for the associated points.

    # ── lifecycle ───────────────────────────────────────────────────────────

    def shutdown(self):
        self._stop_event.set()
        self._ingest_thread.join(timeout=2.0)
        if self._probe is not None:
            self._probe.close()


# ─────────────────────────────────────────────────────────────────────────────
# PointCloudProvider
# ─────────────────────────────────────────────────────────────────────────────

_NEIGHBOUR_OFFSETS = np.array(
    [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)],
    dtype=np.int64)


def _neighbourhood_novel_mask(existing, incoming, voxel_size):
    """Vectorised equivalent of the 3x3x3 loop in PointCloudProvider._deduplicate.

    Keys use the same ``(pts / voxel_size).astype(np.int32)`` (truncation toward
    zero, not floor) so results match the loop element for element. Returns None
    when the key range cannot be packed into int64.
    """
    if len(incoming) == 0:
        return np.zeros(0, dtype=bool)
    ek = (existing / voxel_size).astype(np.int32).astype(np.int64)
    ik = (incoming / voxel_size).astype(np.int32).astype(np.int64)
    lo = np.minimum(ek.min(axis=0), ik.min(axis=0)) - 1
    span = np.maximum(ek.max(axis=0), ik.max(axis=0)) + 1 - lo + 1
    if float(span[0]) * float(span[1]) * float(span[2]) >= 2.0 ** 62:
        return None
    sy, sz = int(span[1] * span[2]), int(span[2])

    def pack(k):
        k = k - lo
        return k[:, 0] * sy + k[:, 1] * sz + k[:, 2]

    exist_codes = np.unique(pack(ek))
    occupied = np.zeros(len(ik), dtype=bool)
    for off in _NEIGHBOUR_OFFSETS:
        codes = pack(ik + off)
        pos = np.searchsorted(exist_codes, codes)
        pos[pos == len(exist_codes)] = 0
        occupied |= exist_codes[pos] == codes
    return ~occupied


class PointCloudProvider:
    """
    Online replacement for gaussians.create_from_pcd() called by Scene.

    Responsibilities
    ----------------
    1. First point cloud received → calls ``gaussians.create_from_pcd()``
       to bootstrap Gaussian parameters from the LiDAR map.
    2. Subsequent clouds → calls ``gaussians.extend_xyz()`` to append new
       points.  The gaussians mutex is acquired for the full duration so
       that the training loop cannot call optimizer.step() simultaneously.

    ``gaussians_lock`` is **shared** with the training loop in train_slam.py.
    Pass the same lock object to both.

    Parameters
    ----------
    pointcloud_queue : Queue
        Shared queue from SLAMDataBridge.
    gaussians : GaussianModel
        The live Gaussian model (mutated in-place).
    gaussians_lock : threading.Lock
        Shared mutex protecting all gaussians mutations.
    cameras_extent_fn : callable
        Zero-argument callable that returns the current cameras_extent float.
        Typically: ``lambda: camera_provider.cameras_extent``
    opt : OptimizationParams
        Needed to re-run training_setup after extend_xyz changes tensor sizes.
    min_new_points : int
        Ignore point cloud updates with fewer than this many points (noise
        filter).
    """

    def __init__(
        self,
        pointcloud_queue,
        gaussians: GaussianModel,
        gaussians_lock: threading.Lock,
        cameras_extent_fn,
        opt,
        min_new_points: int = 100,
        ema_loss_fn=None,
        loss_threshold: float = 0.25,
        enable_online_extend: bool = True,
        enable_pointcloud_sampling: bool = True,
        pointcloud_voxel_size: float = 0.05,
        pointcloud_near_keep_prob: float = 1.0,
        pointcloud_mid_keep_prob: float = 0.6,
        pointcloud_far_keep_prob: float = 0.3,
        pointcloud_gray_keep_prob: float = 0.5,
        pointcloud_gray_std_thresh: float = 0.02,
        use_vectorized_dedup: bool = False,
        use_exact_vectorized_dedup: bool = False,
        slam_args=None,
        recorder=None,
        lock_profile=None,
        lockfree_dedup: bool = False,
    ):
        self._pc_queue          = pointcloud_queue
        self.gaussians          = gaussians
        self._lock              = gaussians_lock
        self._cameras_extent_fn = cameras_extent_fn
        self._opt               = opt
        self._min_new_points    = min_new_points
        # 收敛保护：只有当前 EMA loss 低于阈值时才允许插入新点
        # ema_loss_fn 是一个零参 callable，返回当前 EMA loss float
        # 传 None 则禁用保护（与原始行为一致）
        self._ema_loss_fn    = ema_loss_fn
        self._loss_threshold = loss_threshold
        self._enable_online_extend = enable_online_extend
        self._enable_pointcloud_sampling = bool(enable_pointcloud_sampling)
        self._use_vectorized_dedup = bool(use_vectorized_dedup)
        self._use_exact_vectorized_dedup = bool(use_exact_vectorized_dedup)
        self._recorder = recorder
        # E-S6-R2 Task-O2a: optional per-thread lock hold/wait accounting
        # (None on the default path; duck-typed to avoid importing train_slam).
        self._lock_profile = lock_profile
        # E-S6-R2 Task-O2b: run the KD-tree dedup outside gaussians_lock with an
        # epoch recheck and an atomic commit (default False = original path).
        self._lockfree_dedup = bool(lockfree_dedup)
        self._lockfree_recheck_count = 0
        self._dynamic_voxel_filter = None

        # 合并后的 training_setup 参数：opt 提供学习率等，slam_args 提供
        # use_masked_adam 等训练器选项。两者不重叠，用 SimpleNamespace 合并。
        # 若 slam_args 为 None，则退化为只用 opt（与原始行为一致）。
        if slam_args is not None:
            import types
            merged = types.SimpleNamespace(**vars(opt))
            for k, v in vars(slam_args).items():
                if not hasattr(merged, k):   # opt 已有的字段不被覆盖
                    setattr(merged, k, v)
            self._training_setup_args = merged
        else:
            self._training_setup_args = opt
        self._pointcloud_voxel_size = float(pointcloud_voxel_size)
        self._pointcloud_near_keep_prob = float(pointcloud_near_keep_prob)
        self._pointcloud_mid_keep_prob = float(pointcloud_mid_keep_prob)
        self._pointcloud_far_keep_prob = float(pointcloud_far_keep_prob)
        self._pointcloud_gray_keep_prob = float(pointcloud_gray_keep_prob)
        self._pointcloud_gray_std_thresh = float(pointcloud_gray_std_thresh)

        self._initialized: bool = False
        self._total_received: int = 0

        # [T0] 点云消费链路永久计数器（plan.md §7.11.6 T0 要求）。
        # run_002 录制流在源时间 143.79 s 停止而关键帧持续到 174.28 s；
        # 这些计数器用于在下一次录制中区分：消费线程死亡/卡死、采样丢点、
        # 录制器写盘失败等分支。检测指南见 docs/stage1/run002_cloud_truncation_rootcause.md。
        self._stats = {
            'dequeued': 0,            # 从 pointcloud_queue 取出的消息数
            'saved_to_recorder': 0,   # 已交给 ReplayRecorder 写盘的点云数
            'recorder_errors': 0,     # 写盘抛异常的次数
            'skipped_tiny': 0,        # count < min_new_points 的训练侧跳过数
            'sampled_empty': 0,       # 采样后为空被丢弃的数量
            'extend_disabled': 0,     # freeze_map_after_bootstrap 导致的跳过数
            'loss_gate_skip': 0,      # EMA loss 超阈值导致的跳过数
            'processed': 0,           # 完整走完 bootstrap/extend 路径的数量
            'last_dequeue_wall': None,
        }
        self._last_heartbeat_wall: float = 0.0

        self._pending_pcd_list = []
        self._pending_total = 0

        # [DUAL-MAP] point-state bookkeeping will be initialised here:
        # self._point_states: np.ndarray  – 'active'|'static'|'dynamic' per point
        # self._point_frame_counts: np.ndarray  – how many frames each point survived

        self._stop_event = threading.Event()
        self._ingest_thread = threading.Thread(
            target=self._ingest_loop, daemon=True, name='pc_provider_ingest'
        )
        self._ingest_thread.start()
        rospy.loginfo(
            '[PointCloudProvider] Started. sampling=%s voxel=%.3f near=%.2f mid=%.2f far=%.2f gray=%.2f gray_std=%.3f',
            self._enable_pointcloud_sampling,
            self._pointcloud_voxel_size,
            self._pointcloud_near_keep_prob,
            self._pointcloud_mid_keep_prob,
            self._pointcloud_far_keep_prob,
            self._pointcloud_gray_keep_prob,
            self._pointcloud_gray_std_thresh,
        )

    # ── public API ──────────────────────────────────────────────────────────

    def is_initialized(self) -> bool:
        return self._initialized

    def set_dynamic_voxel_filter(self, filter_fn) -> None:
        """Set a thread-safe predicate that marks incoming dynamic map points."""
        self._dynamic_voxel_filter = filter_fn

    def wait_for_init(self, timeout: float = 60.0) -> bool:
        """Block until the first point cloud has been processed."""
        deadline = time.time() + timeout
        while time.time() < deadline and not rospy.is_shutdown():
            if self._initialized:
                return True
            time.sleep(0.05)
        return False

    # [DUAL-MAP] stubs – implement in Phase 2
    def classify_points(self):
        """
        Classify current Gaussians into ACTIVE / STATIC / DYNAMIC based on
        per-point photometric error history.
        Called once per local-window eviction cycle.
        """
        pass  # Phase 2

    def promote_to_global(self, indices: torch.Tensor):
        """
        Move the Gaussians at ``indices`` to the frozen global map:
        set requires_grad=False, detach from optimizer.
        """
        pass  # Phase 2

    def discard_dynamic(self, indices: torch.Tensor):
        """Remove Gaussians classified as dynamic when their window expires."""
        pass  # Phase 2

    # ── ingestion thread ────────────────────────────────────────────────────

    def _ingest_loop(self):
        while not self._stop_event.is_set() and not rospy.is_shutdown():
            try:
                pc_data = self._pc_queue.get(timeout=0.1)
            except Exception:
                continue

            # [T0] 录制必须发生在任何训练侧过滤之前。run_002 中 min_new_points
            # 过滤先于 save_pointcloud 执行，点数低于阈值的点云被静默排除出录制集
            # （run_002 录得 count 最小值恰好等于阈值 100，是该过滤生效的直接证据）。
            # 修复后：录制完整性不再依赖训练侧过滤条件；过滤只影响 bootstrap/extend。
            if self._recorder is not None:
                try:
                    self._recorder.save_pointcloud(pc_data)
                    self._stats['saved_to_recorder'] += 1
                except Exception as exc:
                    self._stats['recorder_errors'] += 1
                    rospy.logwarn_throttle(5.0, '[PointCloudProvider] replay record pointcloud failed: %s', exc)

            self._stats['dequeued'] += 1
            self._stats['last_dequeue_wall'] = time.time()
            self._total_received += 1
            self._heartbeat()

            try:
                self._process_cloud(pc_data)
            except Exception:
                # [T0] 此前的代码中，采样 / extent_fn / 加锁 / bootstrap / extend 抛出的
                # 任何异常都会直接杀死这个 daemon 线程且不留任何日志；这是 run_002
                # 录制流停止的头号嫌疑机制（发布端未停、队列仍有积压时消费戛然而止）。
                # 线程不允许静默死亡：记录并继续，让计数器与日志留下可审计痕迹。
                self._stats['last_error'] = traceback.format_exc(limit=5)
                rospy.logerr_throttle(
                    2.0,
                    '[PointCloudProvider] cloud processing raised (thread kept alive): %s',
                    self._stats['last_error'].strip().splitlines()[-1],
                )

    def _process_cloud(self, pc_data: Dict[str, Any]):
        """[T0] Split from _ingest_loop so a per-cloud failure cannot kill the thread."""
        if pc_data['count'] < self._min_new_points:
            self._stats['skipped_tiny'] += 1
            rospy.logdebug('[PointCloudProvider] Skipping tiny cloud (%d pts)',
                           pc_data['count'])
            return

        xyz     = pc_data['xyz']      # (N, 3) float32
        rgb     = pc_data['rgb']      # (N, 3) float32 in [0,1]
        normals = pc_data['normals']  # (N, 3) float32

        if self._dynamic_voxel_filter is not None:
            try:
                dynamic_mask = np.asarray(self._dynamic_voxel_filter(xyz), dtype=bool)
                if dynamic_mask.shape != (len(xyz),):
                    raise ValueError('dynamic voxel filter returned an invalid mask shape')
                if dynamic_mask.any():
                    xyz, rgb, normals = xyz[~dynamic_mask], rgb[~dynamic_mask], normals[~dynamic_mask]
            except Exception as exc:
                rospy.logwarn_throttle(5.0, '[PointCloudProvider] dynamic voxel filter failed: %s', exc)

        extent = self._cameras_extent_fn()

        xyz, rgb, normals = self._sample_pointcloud(xyz, rgb, normals, extent)
        if len(xyz) == 0:
            self._stats['sampled_empty'] += 1
            rospy.logdebug('[PointCloudProvider] All points dropped after sampling.')
            return

        if self._lockfree_dedup:
            self._process_cloud_lockfree(xyz, rgb, normals, extent)
            return

        _lp = self._lock_profile
        _t_wait0 = time.time()
        with self._lock:
            # E-S6-R2 Task-O2a: ingest-thread acquire wait / critical-section hold.
            if _lp is not None:
                _lp.record_ingest_wait((time.time() - _t_wait0) * 1000.0)
                _t_hold0 = time.time()
            try:
                if not self._initialized:
                    self._bootstrap(xyz, rgb, normals, extent)
                else:
                    if not self._enable_online_extend:
                        self._stats['extend_disabled'] += 1
                        rospy.logdebug_throttle(
                            2.0,
                            '[PointCloudProvider] Online extend disabled; skipping incoming cloud.'
                        )
                        return

                    # ── 收敛保护：先判断 loss，再决定是否追加 ──────────────────
                    # 原代码把 loss 检查放在 extend 之后，等于完全无效。
                    # 修复：loss 过高时只把点丢弃，不进 pending，保护训练稳定性。
                    if self._ema_loss_fn is not None:
                        current_loss = self._ema_loss_fn()
                        if current_loss > self._loss_threshold:
                            self._stats['loss_gate_skip'] += 1
                            rospy.logwarn_throttle(
                                2.0,
                                '[PointCloudProvider] Skipping extend: '
                                'EMA loss %.4f > threshold %.4f. Pending=%d',
                                current_loss, self._loss_threshold, self._pending_total,
                            )
                            return

                    # loss 正常，追加到 pending 缓冲
                    self._pending_pcd_list.append((xyz, rgb, normals))
                    self._pending_total += len(xyz)

                    if self._pending_total >= 500:
                        all_xyz = np.concatenate([p[0] for p in self._pending_pcd_list])
                        all_rgb = np.concatenate([p[1] for p in self._pending_pcd_list])
                        all_nrm = np.concatenate([p[2] for p in self._pending_pcd_list])
                        self._pending_pcd_list = []
                        self._pending_total = 0
                        self._extend(all_xyz, all_rgb, all_nrm)
                self._stats['processed'] += 1
            finally:
                if _lp is not None:
                    _lp.record_ingest_hold((time.time() - _t_hold0) * 1000.0)

    def _process_cloud_lockfree(self, xyz, rgb, normals, extent):
        """E-S6-R2 O2b: lock-external dedup with epoch recheck + atomic commit.

        Phase 1 (under lock): pending buffer, EMA loss gate, batch assembly and
        the GPU→CPU xyz snapshot (the copy must stay under the lock: concurrent
        CUDA use from the training thread is not thread-safe).
        Phase 2 (no lock): KD-tree / voxel dedup over the snapshot.
        Phase 3 (under lock): if ``map_epoch`` is unchanged the snapshot is
        still the current point set (only in-place optimizer updates may have
        moved xyz), so the dedup result is committed atomically via
        ``extend_xyz``; if the epoch changed (densify/merge/prune/extend), the
        dedup is redone against the current map (exact) before the commit.
        """
        _lp = self._lock_profile
        batch = None
        _t_wait0 = time.time()
        with self._lock:
            if _lp is not None:
                _lp.record_ingest_wait((time.time() - _t_wait0) * 1000.0)
                _t_hold0 = time.time()
            try:
                if not self._initialized:
                    self._bootstrap(xyz, rgb, normals, extent)
                    self._stats['processed'] += 1
                    return
                if not self._enable_online_extend:
                    self._stats['extend_disabled'] += 1
                    rospy.logdebug_throttle(
                        2.0,
                        '[PointCloudProvider] Online extend disabled; skipping incoming cloud.'
                    )
                    return
                if self._ema_loss_fn is not None:
                    current_loss = self._ema_loss_fn()
                    if current_loss > self._loss_threshold:
                        self._stats['loss_gate_skip'] += 1
                        rospy.logwarn_throttle(
                            2.0,
                            '[PointCloudProvider] Skipping extend: '
                            'EMA loss %.4f > threshold %.4f. Pending=%d',
                            current_loss, self._loss_threshold, self._pending_total,
                        )
                        return
                self._pending_pcd_list.append((xyz, rgb, normals))
                self._pending_total += len(xyz)
                if self._pending_total < 500:
                    self._stats['processed'] += 1
                    return
                batch_xyz = np.concatenate([p[0] for p in self._pending_pcd_list])
                batch_rgb = np.concatenate([p[1] for p in self._pending_pcd_list])
                batch_nrm = np.concatenate([p[2] for p in self._pending_pcd_list])
                self._pending_pcd_list = []
                self._pending_total = 0
                _t_copy0 = time.time()
                snapshot_xyz = self.gaussians.get_xyz.detach().cpu().numpy()
                _snapshot_copy_ms = (time.time() - _t_copy0) * 1000.0
                epoch0 = int(getattr(self.gaussians, 'map_epoch', 0))
                batch = (batch_xyz, batch_rgb, batch_nrm, snapshot_xyz, epoch0,
                         _snapshot_copy_ms)
                self._stats['processed'] += 1
            finally:
                if _lp is not None:
                    _lp.record_ingest_hold((time.time() - _t_hold0) * 1000.0)
        if batch is None:
            return

        batch_xyz, batch_rgb, batch_nrm, snapshot_xyz, epoch0, snapshot_copy_ms = batch

        # Phase 2: dedup without holding the lock.
        _t_dedup0 = time.time()
        new_xyz, new_rgb, new_nrm = self._deduplicate(
            snapshot_xyz, batch_xyz, batch_rgb, batch_nrm)
        dedup_ms = (time.time() - _t_dedup0) * 1000.0
        if len(new_xyz) == 0:
            if _lp is not None:
                _lp.record_extend(snapshot_copy_ms + dedup_ms,
                                  copy_dedup_ms=snapshot_copy_ms + dedup_ms,
                                  commit_ms=0.0, committed=False,
                                  copy_ms=snapshot_copy_ms, dedup_ms=dedup_ms)
            rospy.logdebug('[PointCloudProvider] No novel points after dedup.')
            return

        # Phase 3: epoch recheck + atomic commit (and re-dedup if stale).
        _t_wait1 = time.time()
        with self._lock:
            if _lp is not None:
                _lp.record_ingest_wait((time.time() - _t_wait1) * 1000.0)
                _t_hold1 = time.time()
            try:
                recheck_ms = 0.0
                if int(getattr(self.gaussians, 'map_epoch', 0)) != epoch0:
                    self._lockfree_recheck_count += 1
                    _rt0 = time.time()
                    current_xyz = self.gaussians.get_xyz.detach().cpu().numpy()
                    new_xyz, new_rgb, new_nrm = self._deduplicate(
                        current_xyz, batch_xyz, batch_rgb, batch_nrm)
                    recheck_ms = (time.time() - _rt0) * 1000.0
                    if len(new_xyz) == 0:
                        if _lp is not None:
                            _lp.record_extend(snapshot_copy_ms + dedup_ms + recheck_ms,
                                              copy_dedup_ms=snapshot_copy_ms + dedup_ms + recheck_ms,
                                              commit_ms=0.0, committed=False,
                                              copy_ms=snapshot_copy_ms,
                                              dedup_ms=dedup_ms + recheck_ms,
                                              recheck_n=1)
                        rospy.logdebug('[PointCloudProvider] No novel points after recheck.')
                        return
                pcd_new = BasicPointCloud(
                    points=new_xyz.astype(np.float32),
                    colors=new_rgb.astype(np.float32),
                    normals=new_nrm.astype(np.float32),
                )
                extent_now = self._cameras_extent_fn()
                _t0 = time.time()
                self.gaussians.extend_xyz(pcd_new, extent_now, self._training_setup_args)
                _commit_ms = (time.time() - _t0) * 1000.0
                if _lp is not None:
                    _lp.record_extend(
                        snapshot_copy_ms + dedup_ms + recheck_ms + _commit_ms,
                        copy_dedup_ms=snapshot_copy_ms + dedup_ms + recheck_ms,
                        commit_ms=_commit_ms, committed=True,
                        copy_ms=snapshot_copy_ms,
                        dedup_ms=dedup_ms + recheck_ms,
                        recheck_n=1 if recheck_ms > 0.0 else 0)
                rospy.logwarn('[EXTEND] %.0fms added=%d total=%d',
                    _commit_ms,
                    len(new_xyz),
                    self.gaussians.get_xyz.shape[0])
            finally:
                if _lp is not None:
                    _lp.record_ingest_hold((time.time() - _t_hold1) * 1000.0)

    def _heartbeat(self):
        """[T0] Periodic counter heartbeat: makes consumer stalls/death visible in logs."""
        now = time.time()
        if now - self._last_heartbeat_wall < 15.0:
            return
        self._last_heartbeat_wall = now
        rospy.loginfo(
            '[PointCloudProvider][PC_STATS] %s qsize=%d',
            self.stats_summary(), self._pc_queue.qsize(),
        )

    def stats_summary(self) -> str:
        """[T0] One-line counter summary for logs and post-run forensics."""
        s = self._stats
        return ('dq={dequeued} saved={saved_to_recorder} rec_err={recorder_errors} '
                'tiny={skipped_tiny} samp_empty={sampled_empty} ext_off={extend_disabled} '
                'loss_skip={loss_gate_skip} proc={processed}').format(**s)

    def _bootstrap(self, xyz: np.ndarray, rgb: np.ndarray,
                   normals: np.ndarray, extent: float):
        """
        First call: initialise Gaussians from the first LiDAR point cloud.
        Mirrors the original:
            gaussians.create_from_pcd(scene_info.point_cloud, cameras_extent)
        """
        # 法线有效性诊断：帮助确认 1.1 法线初始化修改是否真正生效
        valid_normals = int((np.linalg.norm(normals, axis=1) > 0.1).sum())
        rospy.logwarn(
            '[PointCloudProvider] Bootstrap normals: total=%d valid=%d zero=%d '
            '(if valid==0, normals missing from pointcloud topic → rotation init falls back to identity)',
            len(normals), valid_normals, len(normals) - valid_normals,
        )
        pcd = BasicPointCloud(
            points=xyz,
            colors=rgb,
            normals=normals,
        )
        self.gaussians.create_from_pcd(pcd, extent)
        self.gaussians.training_setup(self._training_setup_args)
        self._initialized = True

        rospy.loginfo(
            '[PointCloudProvider] Bootstrapped from %d points (extent=%.2f).',
            len(xyz), extent,
        )

        # [DUAL-MAP] initialise per-point state arrays here:
        # n = len(xyz)
        # self._point_states = np.full(n, 'active', dtype=object)
        # self._point_frame_counts = np.zeros(n, dtype=np.int32)

    def _extend(self, xyz: np.ndarray, rgb: np.ndarray, normals: np.ndarray):
        """
        Subsequent calls: append new points that are not yet in the model.

        De-duplication strategy (simple, fast):
          Build a KD-tree over existing Gaussian centres, discard incoming
          points that already have a neighbour within ``dedup_radius`` metres.

        After appending, the optimizer must be rebuilt because tensor sizes
        changed – we call training_setup() again which re-creates Adam states.
        This is the same pattern used by densify_and_prune() internally.
        """
        _lp = self._lock_profile
        _t_ext0 = time.time()
        existing_xyz = self.gaussians.get_xyz.detach().cpu().numpy()  # (M, 3)
        _t_copy = time.time()
        new_xyz, new_rgb, new_nrm = self._deduplicate(
            existing_xyz, xyz, rgb, normals
        )
        _copy_ms = (_t_copy - _t_ext0) * 1000.0
        _dedup_ms = (time.time() - _t_copy) * 1000.0
        _copy_dedup_ms = _copy_ms + _dedup_ms

        if len(new_xyz) == 0:
            if _lp is not None:
                _lp.record_extend(_copy_dedup_ms, copy_dedup_ms=_copy_dedup_ms,
                                  commit_ms=0.0, committed=False,
                                  copy_ms=_copy_ms, dedup_ms=_dedup_ms)
            rospy.logdebug('[PointCloudProvider] No novel points after dedup.')
            return

        pcd_new = BasicPointCloud(
            points=new_xyz.astype(np.float32),
            colors=new_rgb.astype(np.float32),
            normals=new_nrm.astype(np.float32),
        )
        extent = self._cameras_extent_fn()

        # extend_xyz appends new Gaussian parameters and rebuilds the
        # optimizer parameter groups.  If GaussianModel does not yet have
        # this method, see the stub below.
        if hasattr(self.gaussians, 'extend_xyz'):
            _t0 = time.time()
            # [T9] Pass the merged training args (opt + slam_args, including
            # use_masked_adam) instead of plain opt, so an extend that does
            # rebuild the optimizer keeps the MaskedAdam configuration.  With
            # the current GaussianModel.extend_xyz the optimizer state is
            # appended in place anyway; this argument is kept for the defensive
            # no-optimizer branch.
            self.gaussians.extend_xyz(pcd_new, extent, self._training_setup_args)
            _commit_ms = (time.time() - _t0) * 1000.0
            if _lp is not None:
                _lp.record_extend((time.time() - _t_ext0) * 1000.0,
                                  copy_dedup_ms=_copy_dedup_ms,
                                  commit_ms=_commit_ms, committed=True,
                                  copy_ms=_copy_ms, dedup_ms=_dedup_ms)
            rospy.logwarn('[EXTEND] %.0fms added=%d total=%d',
                _commit_ms,
                len(new_xyz),
                self.gaussians.get_xyz.shape[0])
        else:
            # fallback：直接跳过，不做全量重建
            # 代价是新点暂时不加入，但不会破坏训练状态
            rospy.logwarn_throttle(
                10.0,
                '[PointCloudProvider] extend_xyz() not found, skipping new points. '
                'Implement GaussianModel.extend_xyz() to enable online map growth.'
            )
            return
            # all_xyz = np.concatenate([existing_xyz, new_xyz], axis=0)
            # all_rgb = np.concatenate([
            #     self.gaussians._features_dc.detach().cpu().numpy().reshape(-1, 3),
            #     new_rgb
            # ], axis=0)
            # all_nrm = np.concatenate([
            #     np.zeros_like(existing_xyz),   # existing normals unknown here
            #     new_nrm
            # ], axis=0)
            # pcd_all = BasicPointCloud(all_xyz.astype(np.float32),
            #                           all_rgb.astype(np.float32),
            #                           all_nrm.astype(np.float32))
            # self.gaussians.create_from_pcd(pcd_all, extent)
            # self.gaussians.training_setup(self._opt)

        rospy.loginfo(
            '[PointCloudProvider] Extended with %d new points (total ~%d).',
            len(new_xyz), self.gaussians.get_xyz.shape[0],
        )

        # [DUAL-MAP] append 'active' entries to per-point state arrays:
        # n_new = len(new_xyz)
        # self._point_states = np.concatenate([
        #     self._point_states, np.full(n_new, 'active', dtype=object)
        # ])
        # self._point_frame_counts = np.concatenate([
        #     self._point_frame_counts, np.zeros(n_new, dtype=np.int32)
        # ])

    def _deduplicate(
        self,
        existing: np.ndarray,   # (M, 3)
        incoming: np.ndarray,   # (N, 3)
        rgb: np.ndarray,
        normals: np.ndarray,
        dedup_radius: float = 0.05,
    ):
        """
        Remove from *incoming* any point that already has a neighbour in
        *existing* within ``dedup_radius`` metres.

        两种实现通过 self._use_vectorized_dedup 切换：

        [旧] use_vectorized_dedup=False（默认）：
          3×3×3 体素邻域搜索，纯 Python for 循环。
          逻辑严谨，但当点数上万时会严重占用 CPU/GIL，导致 GPU 空载。
          保留作为对照基线。

        [新] use_vectorized_dedup=True：
          用 numpy 向量化体素哈希，O(N) 均摊复杂度，无 Python 循环。
          只检查点自身所在体素是否被占用（不做 3×3×3 邻域扩展），
          去重半径语义略有不同（约等于 voxel_size 而非 √3·voxel_size），
          但速度提升 10~100x，适合在线系统。
        """
        if len(existing) == 0:
            return incoming, rgb, normals

        voxel_size = dedup_radius

        if self._use_exact_vectorized_dedup:
            keep_mask = _neighbourhood_novel_mask(existing, incoming, voxel_size)
            if keep_mask is not None:
                if not keep_mask.any():
                    return (np.zeros((0, 3), dtype=np.float32),
                            np.zeros((0, 3), dtype=np.float32),
                            np.zeros((0, 3), dtype=np.float32))
                return incoming[keep_mask], rgb[keep_mask], normals[keep_mask]
            # key range too wide to pack into int64: fall through to the loop path

        if self._use_vectorized_dedup:
            # ── [新] 纯 numpy 向量化，无 Python comprehension ────────────────
            def quantize(pts):
                return np.floor(pts / voxel_size).astype(np.int32)

            exist_keys = quantize(existing)   # (M, 3)
            incom_keys = quantize(incoming)   # (N, 3)

            # 更稳健的版本，适用任意场景尺度
            def encode_struct(keys):
                c = np.ascontiguousarray(keys.astype(np.int32))
                return c.view(np.dtype((np.void, 12)))   # 12 = 3 * int32

            exist_codes = encode_struct(exist_keys)
            incom_codes = encode_struct(incom_keys)

            # np.isin 底层是排序+二分查找，O(N log M)，全在 C 层，无 GIL 争用。
            # E-S6-R2 O2b fix: encode_struct returns shape (N, 1) void codes, so
            # the mask must be raveled back to (N,) before boolean row indexing
            # (the previous (N,1) mask raised IndexError, silently blocking all
            # online extends whenever --use_vectorized_dedup was enabled).
            keep_mask = (~np.isin(incom_codes, exist_codes)).ravel()

            if not keep_mask.any():
                return (np.zeros((0, 3), dtype=np.float32),
                        np.zeros((0, 3), dtype=np.float32),
                        np.zeros((0, 3), dtype=np.float32))
            return incoming[keep_mask], rgb[keep_mask], normals[keep_mask]

        else:
            # ── [旧] 3×3×3 邻域循环路径（保留原始行为）──────────────────
            def to_key(pts):
                return set(map(tuple, (pts / voxel_size).astype(np.int32)))

            existing_keys = to_key(existing)

            keep = []
            for i, pt in enumerate(incoming):
                vkey = tuple((pt / voxel_size).astype(np.int32))
                novel = True
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for dz in (-1, 0, 1):
                            if (vkey[0]+dx, vkey[1]+dy, vkey[2]+dz) in existing_keys:
                                novel = False
                                break
                        if not novel:
                            break
                    if not novel:
                        break
                if novel:
                    keep.append(i)

            if not keep:
                return (np.zeros((0, 3), dtype=np.float32),
                        np.zeros((0, 3), dtype=np.float32),
                        np.zeros((0, 3), dtype=np.float32))

            idx = np.array(keep)
            return incoming[idx], rgb[idx], normals[idx]

    def _sample_pointcloud(
        self,
        xyz: np.ndarray,
        rgb: np.ndarray,
        normals: np.ndarray,
        extent: float,
    ):
        """
        Lightweight information-preserving sampling.

        1. Voxel-grid downsample to remove near-duplicates.
        2. Apply distance-bucket keep probabilities.
        3. Penalise near-constant grey points so they survive less often.
        """
        if len(xyz) == 0 or not self._enable_pointcloud_sampling:
            return xyz, rgb, normals

        voxel_size = self._pointcloud_voxel_size
        if voxel_size <= 0:
            voxel_size = max(0.02, 0.01 * float(extent))

        # 1) voxel downsample: keep the first point in each voxel
        # voxel_keys = np.floor(xyz / voxel_size).astype(np.int32)
        # seen = {}
        # keep_indices = []
        # for idx, key in enumerate(map(tuple, voxel_keys)):
        #     if key in seen:
        #         continue
        #     seen[key] = idx
        #     keep_indices.append(idx)

        # xyz = xyz[keep_indices]
        # rgb = rgb[keep_indices]
        # normals = normals[keep_indices]

        # 改后：纯 numpy，无 Python 循环
        voxel_keys = np.floor(xyz / voxel_size).astype(np.int32)  # (N, 3)

        # 用 np.unique 在结构化视图上去重，返回每个唯一体素第一次出现的下标
        # view trick：把 (N,3) int32 变成 (N,) 的结构化数组，unique 一次搞定
        structured = np.ascontiguousarray(voxel_keys).view(
            np.dtype((np.void, voxel_keys.dtype.itemsize * 3))
        )
        _, keep_indices = np.unique(structured, return_index=True)
        keep_indices.sort()   # unique 不保证顺序，sort 恢复原始帧内顺序

        xyz     = xyz[keep_indices]
        rgb     = rgb[keep_indices]
        normals = normals[keep_indices]

        if len(xyz) == 0:
            return xyz, rgb, normals

        # 2) distance buckets based on cloud spread
        center = np.median(xyz, axis=0, keepdims=True)
        dist = np.linalg.norm(xyz - center, axis=1)
        q_mid = float(np.quantile(dist, 0.5)) if len(dist) > 1 else float(dist[0])
        q_far = float(np.quantile(dist, 0.85)) if len(dist) > 1 else float(dist[0])

        keep_prob = np.full(len(xyz), self._pointcloud_far_keep_prob, dtype=np.float32)
        keep_prob[dist <= q_mid] = self._pointcloud_near_keep_prob
        keep_prob[(dist > q_mid) & (dist <= q_far)] = self._pointcloud_mid_keep_prob

        # 3) grey points are treated as lower-confidence observations
        channel_std = np.std(rgb, axis=1)
        gray_mask = channel_std <= self._pointcloud_gray_std_thresh
        keep_prob[gray_mask] *= self._pointcloud_gray_keep_prob

        keep_prob = np.clip(keep_prob, 0.0, 1.0)
        if np.all(keep_prob <= 0.0):
            keep_prob[np.argmax(dist)] = 1.0

        rng = np.random.default_rng()
        keep_mask = rng.random(len(xyz)) < keep_prob
        if not np.any(keep_mask):
            keep_mask[np.argmax(keep_prob)] = True

        sampled_xyz = xyz[keep_mask]
        sampled_rgb = rgb[keep_mask]
        sampled_normals = normals[keep_mask]

        rospy.loginfo_throttle(
            2.0,
            '[PointCloudProvider] Sampled cloud: raw=%d voxel=%d final=%d gray=%d extent=%.3f voxel_size=%.3f',
            len(keep_indices), len(xyz), len(sampled_xyz), int(gray_mask.sum()), extent, voxel_size,
        )

        return sampled_xyz, sampled_rgb, sampled_normals

    # ── lifecycle ───────────────────────────────────────────────────────────

    def shutdown(self):
        self._stop_event.set()
        self._ingest_thread.join(timeout=2.0)
