from contextlib import contextmanager, nullcontext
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
from collections import OrderedDict, deque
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
from scene.train_rate_limit import train_accept_rate_decision
from utils.image_identity import attach_identity
from utils.tmr_flow import ShutdownIncomplete
from utils import service_runtime_probe as svc_runtime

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


@contextmanager
def _timed_lock(lock, sink, prefix):
    """Acquire ``lock`` and stamp wait/acquire without changing its scope.

    D4 only: the provider uses the shared Gaussian writer lock before accepting
    a camera.  Stamping here separates "waiting for the writer" from the actual
    accept/list mutation; no lock ordering or scheduling parameter changes.
    """
    if lock is None:
        sink[prefix + '_wait_start_mono_ns'] = time.monotonic_ns()
        sink[prefix + '_acquired_mono_ns'] = time.monotonic_ns()
        yield
        return
    sink[prefix + '_wait_start_mono_ns'] = time.monotonic_ns()
    lock.acquire()
    sink[prefix + '_acquired_mono_ns'] = time.monotonic_ns()
    try:
        yield
    finally:
        lock.release()


def _lidar_query_ts(kf):
    """Source-clock timestamp used to match a keyframe against the LiDAR cache.

    ``ros_bridge.pc_callback`` stores clouds keyed by their header/ROS stamp.
    Under ``time_alignment_mode=recv`` the scheduler's ``kf['ts']`` is the
    receive wall time, which is a different clock from the bag/sensor stamp;
    comparing them makes ``dt`` the wall-vs-source epoch gap and rejects every
    cloud at the 0.1 s gate.

    Only the proven-bad ``recv`` path is remapped to ``header_ts``.  ``header``
    and ``offset`` already carry the source clock (``offset`` additionally
    applies the user's explicit correction), so their existing ``ts`` is kept.
    If no source stamp exists, fall back to ``ts`` rather than inventing one.
    """
    mode = str(kf.get('time_mode', '')).lower()
    header = float(kf.get('header_ts', float('nan')))
    if mode in ('header', 'offset') and np.isfinite(header) and header > 0.0:
        ts = float(kf.get('ts', header))
        if np.isfinite(ts) and ts > 0.0:
            return ts
    if np.isfinite(header) and header > 0.0:
        return header
    return float(kf.get('ts', 0.0))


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
        intrinsics={
            'fx': fx_eff, 'fy': fy_eff,
            'cx': cx_eff, 'cy': cy_eff,
            'width': img_w, 'height': img_h,
        },
    )

    # 保存时间戳，供 get_lidar_depth_at 做时间对齐
    cam.input_provenance = kf.get('input_provenance')
    _ox = kf.get('oxford') or {}
    cam.oxford_source_uid = _ox.get('source_uid')
    cam.oxford_source_split = _ox.get('split')
    cam.oxford_meta = dict(_ox) if _ox else None
    cam.lidar_input_provenance = None
    # SVC-D2 B3: optional same-snapshot depth/evidence/provenance identity.
    cam.lidar_binding = None
    if 'flow_occurrence_id' in kf:
        cam.flow_occurrence_id = kf['flow_occurrence_id']
    cam.ts = kf.get('ts', 0.0)
    # T-S6 fix (review §AW/§AX): the online camera must expose the message
    # header timestamp and the matched LiDAR cloud timestamp so the downstream
    # dynamic-voxel observation clock is real instead of silently NaN.
    cam.header_ts = float(kf.get('header_ts', cam.ts))
    # Keep the scheduler clock (``ts``; may be receive time under
    # time_alignment_mode=recv) separate from the source clock.  LiDAR depth
    # matching must use the source time because ros_bridge caches clouds by
    # their header stamp; ``lidar_query_ts`` records exactly which clock was
    # used for the match.
    cam.recv_ts = float(kf.get('recv_ts', float('nan')))
    cam.lidar_query_ts = float('nan')
    cam.lidar_cloud_ts = float('nan')
    # SVC-F2: receive-stamped evidence copied from the matched cloud.  It is
    # never re-stamped when this camera is selected or reused.
    cam.lidar_evidence = None
    # 记录生效内参与原始图像分辨率，便于日志诊断（fx/fy/cx/cy 已由 Camera
    # 在构建投影时写入；这里只保留标定来源尺寸）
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
        train_accept_min_interval_sec: float = 0.0,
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
        history_enabled: bool = False,
        history_include_depth: bool = False,
        replay_pool=None,
        fixed_review_uids=(),
        r3_probe=None,
        flow=None,
        identity_split_manifest=None,
        oxford_split_manifest=None,
        oxf_gate_source_continuity=False,
        pair_live=None,
        dynamic_order_live=None,
        dynamic_order_binding=None,
        a3_observation_queue=None,
        a3_detections=None,
        a3_exclude_md5=(),
        cred_adapter=None,
    ):
        self._flow = flow
        self._cred_adapter = cred_adapter
        # SVC-D2: default None = OFF.  The production controller is attached
        # after the real train acceptance path; it never owns a Camera until a
        # lease lookup succeeds, and pending entries never retain one.
        self._dynamic_order_live = dynamic_order_live
        # B3: once live mode is requested, ingest must use the one-snapshot
        # binding even before the controller is attached (startup frames).
        self._dynamic_order_binding = bool(dynamic_order_binding)
        # GS-A3 MF_fix(2): real-time observation queue (None = OFF).  Filled at
        # the arrived-observation entry, before the train rate limit/window.
        self._a3_queue = a3_observation_queue
        self._a3_detections = a3_detections
        self._a3_exclude_md5 = frozenset(a3_exclude_md5 or ())
        # [PAIR-LIVE-1] None = OFF.  Decisions below are passive annotations;
        # they never change acceptance, eviction, flush or window semantics.
        self._pair_live = pair_live
        self.model_path     = model_path
        self.cameras_extent = 5.0           # updated live as cameras arrive

        self._kf_queue   = keyframe_queue
        self._fx, self._fy = fx, fy
        self._cx, self._cy = cx, cy
        self._width  = width
        self._height = height
        self._window_size = window_size
        self._test_every  = test_every
        try:
            self._train_accept_min_interval_sec = float(train_accept_min_interval_sec)
        except (TypeError, ValueError):
            raise ValueError('train_accept_min_interval_sec must be finite and non-negative')
        if (not math.isfinite(self._train_accept_min_interval_sec)
                or self._train_accept_min_interval_sec < 0.0):
            raise ValueError('train_accept_min_interval_sec must be finite and non-negative')
        # GS-B1: only a truly accepted train frame advances this source-clock
        # watermark.  Test/invalid/rejected frames never touch it.
        self._last_train_accept_source_ts = None
        if self._train_accept_min_interval_sec > 0.0:
            rospy.loginfo(
                '[CameraProvider] train accept rate limit: min_interval_sec=%.9f '
                'source_clock=header_ts; test/invalid/rejected do not consume',
                self._train_accept_min_interval_sec)
        # Frozen source-RGB split map (M2V2).  When absent the legacy arrival
        # count remains; when present every accepted RGB must match its frozen
        # record index + image MD5, otherwise it is unknown and rejected.
        if identity_split_manifest:
            from utils.source_identity import SourceSplitIndex
            self._identity_split = SourceSplitIndex.load(identity_split_manifest)
        else:
            self._identity_split = None
        if oxford_split_manifest:
            from utils.oxford_source import Cam0SplitIndex
            self._oxford_split = Cam0SplitIndex.load(oxford_split_manifest)
        else:
            self._oxford_split = None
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
        self._r3_probe = r3_probe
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
        # R1: no historical Camera container or disk I/O on the default path.
        self._history = None
        self._history_all = bool(history_enabled)
        # GS-B5: bounded representative replay pool.  None (default) allocates
        # nothing and never touches the offer/sample path.  A pool is supplied
        # only by the opt-in candidate and is fed exclusively after a real
        # accepted-train eviction below.
        self._replay_pool = replay_pool
        self._fixed_review_uids = frozenset(int(u) for u in fixed_review_uids)
        self._ingest_error = None
        if self._history_all or self._fixed_review_uids:
            from utils.camera_history import CameraHistory
            self._history = CameraHistory(os.path.join(model_path, 'camera_history'),
                                          include_depth=history_include_depth)

        self._cam_id_counter: int = 0
        self._total_ingested: int = 0
        self._prev_cam_center: Optional[np.ndarray] = None
        self._prev_w2c_R: Optional[np.ndarray] = None
        # [OXF-GATE, experimental] Oxford-only source-continuity reference.
        # None (default) keeps the legacy admission path unchanged.
        self._oxf_gate = None
        if oxf_gate_source_continuity:
            from scene.oxf_gate_pose_continuity import OxfGateContinuity
            self._oxf_gate = OxfGateContinuity(
                max_step_m=self._max_pose_step_m,
                max_rot_deg=self._max_pose_rot_deg,
                min_step_m=self._min_pose_step_m,
                min_rot_deg=self._min_pose_rot_deg,
            )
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
        self._check_ingest_error()
        with self._cameras_lock:
            return list(self._train_cameras)          # shallow copy

    def get_train_priority_cameras(self):
        """Live train window in acceptance order for the N5 priority path.

        This is the same deque used by ``get_train_cameras``: it contains only
        accepted train frames (test frames are kept separately), and eviction
        removes a frame before it can appear here.  The returned list is a
        transient snapshot; the caller must not retain it as history.  No
        acceptance, eviction, flush or window parameter is changed by this API.
        """
        self._check_ingest_error()
        with self._cameras_lock:
            return list(self._train_cameras)

    def get_test_cameras(self, scale: float = 1.0) -> List[Camera]:
        """Return all accumulated test cameras."""
        self._check_ingest_error()
        with self._cameras_lock:
            return list(self._test_cameras)

    def get_history_train_cameras(self, scale: float = 1.0):
        """Lazy complete history, only when explicitly enabled before ingestion."""
        self._check_ingest_error()
        if not self._history_all:
            raise RuntimeError('full camera history was not enabled')
        from utils.camera_history import CameraHistoryView
        return CameraHistoryView(self._history)

    def get_cameras_by_uids(self, uids):
        """Frozen set in requested order, including already-evicted disk frames."""
        self._check_ingest_error()
        if self._history is not None:
            from utils.camera_history import CameraHistoryView
            return CameraHistoryView(self._history, uids=uids)
        with self._cameras_lock:
            by_uid = {int(getattr(c, 'frame_uid', c.uid)): c
                      for c in list(self._train_cameras) + list(self._test_cameras)}
            return [by_uid[int(u)] for u in uids if int(u) in by_uid]

    def borrow_train_camera(self, uid):
        """Return one current train-window Camera by frozen UID, or None.

        This is the SVC-D2 lease lookup.  It holds ``_cameras_lock`` only for
        the lookup and never copies image/depth tensors.  Test and history
        frames are deliberately absent; an evicted frame is a lease failure,
        not a fallback to test/history or an arrival-order guess.
        """
        self._check_ingest_error()
        try:
            target = int(uid)
        except (TypeError, ValueError):
            return None
        with self._cameras_lock:
            for camera in self._train_cameras:
                if int(getattr(camera, 'frame_uid', camera.uid)) == target:
                    return camera
        return None

    def sample_history_train_camera(self, randint):
        self._check_ingest_error()
        if not self._history_all:
            raise RuntimeError('history replay requires complete disk history')
        with self._cameras_lock:
            exclude = tuple(self._history.uid(c) for c in self._train_cameras)
            uid = self._history.sample_uid(exclude, randint)
        return self._history.camera(uid) if uid is not None else None

    def _check_ingest_error(self):
        if self._ingest_error is not None:
            raise RuntimeError('camera ingestion failed') from self._ingest_error

    def _resolve_frame_split(self, cam):
        """Frozen source split or (None, reason); never an arrival-count fallback."""
        if getattr(self, '_oxford_split', None) is not None:
            split, reason = self._oxford_split.classify(
                getattr(cam, 'oxford_source_uid', None))
            if split == 'unknown':
                return None, reason
            return split, reason
        if self._identity_split is None:
            return None, 'legacy_arrival_count'
        identity, reason = self._identity_split.resolve(
            cam.image_md5, getattr(cam, 'input_provenance', None))
        if identity is None:
            return None, reason
        return identity['split'], None

    def attach_dynamic_order_live(self, controller):
        """Attach SVC-D2 after startup and offer already-accepted train frames.

        Frames accepted before the controller was constructed are replayed once
        through the same real split/admission path; expired observations are
        rejected by the original receive-age check, not renewed.
        """
        self._dynamic_order_live = controller
        if controller is None:
            return
        for camera in self.get_train_cameras():
            split, _ = self._resolve_frame_split(camera)
            self._notify_dynamic_order(
                camera, split=split, is_test_frame=False,
                iteration=self._lf_iteration())

    def _notify_dynamic_order(self, cam, *, split, is_test_frame, iteration):
        """Offer a genuinely accepted frame; never blocks on GPU/map locks."""
        controller = getattr(self, '_dynamic_order_live', None)
        if controller is None:
            return None
        try:
            return controller.note_camera_accepted(
                cam, split=split, is_test_frame=is_test_frame, history=False,
                accept_event='accept_train', iteration=iteration)
        except BaseException as exc:
            # A scheduling/audit defect must not kill camera ingestion.  The
            # controller fails closed for this frame and records its own
            # counters; the legacy map path is a separate opt-in.
            rospy.logerr_throttle(
                2.0, '[SVC-D2] dynamic-order admission failed closed: %s', exc)
            return None

    def _append_accepted_camera(self, cam, is_test_frame, iteration):
        """Actual accepted-frame/eviction interface. Caller owns _cameras_lock.

        Used by ingestion and the fixed-map R1 stress path, after pose filtering.
        It never changes selection order or consumes RNG.
        """
        from utils.tmr_flow import emit
        emit(getattr(self, '_flow', None), 'accept_test' if is_test_frame else 'accept_train', cam,
             iteration=iteration, frame_uid=int(getattr(cam, 'frame_uid', cam.uid)))
        if self._history is not None and (self._history_all
                or int(getattr(cam, 'frame_uid', cam.uid)) in self._fixed_review_uids):
            self._history.add(cam, 'test' if is_test_frame else 'train')
        r3_probe = getattr(self, '_r3_probe', None)
        if r3_probe is not None:
            r3_probe.accept_camera(cam, 'test' if is_test_frame else 'train')
        if is_test_frame:
            # Pre-existing holdout policy is intentionally preserved. Its complete
            # Camera retention is a separate legacy limitation, not an R1 PASS.
            self._test_cameras.append(cam)
            if self._frame_lifecycle is not None:
                self._frame_lifecycle.note_holdout(cam, iteration)
        else:
            evicted = None
            maxlen = self._train_cameras.maxlen
            if maxlen is not None and len(self._train_cameras) >= maxlen:
                if self._evict_by_updates:
                    evicted = self._frame_lifecycle.most_updated(list(self._train_cameras))
                    if evicted is not None:
                        self._train_cameras.remove(evicted)
                if evicted is None:
                    evicted = self._train_cameras[0]
            self._train_cameras.append(cam)
            if self._frame_lifecycle is not None:
                if evicted is not None:
                    self._frame_lifecycle.note_exit(evicted, iteration, 'evicted')
                self._frame_lifecycle.note_entry(cam, iteration, 'train')
            # GS-B5: only a genuinely evicted accepted train frame may enter
            # the representative pool.  This is retention after the unchanged
            # admission/append commit; it cannot alter acceptance, the motion
            # anchor, window order or the legacy RNG.
            if evicted is not None and self._replay_pool is not None:
                self._replay_pool.offer(evicted)
        self.cameras_extent = _estimate_cameras_extent(list(self._train_cameras))

    def _a6_cache_observation(self, cam, split, is_test_frame,
                              pose_drop_reason):
        """Cache eligible metadata before low-motion/rate train admission.

        Returns True when the observation queue accepted/recorded the offer.
        Outlier poses are not valid observations.  A missing identity split is
        not cached (identity must be complete); low-motion is cached.
        """
        if (self._identity_split is not None
                or getattr(self, '_oxford_split', None) is not None):
            if split is None:
                return False
            # Oxford official in/out are both held-out test.  They must not be
            # cached as observations before the training gate.
            if (getattr(self, '_oxford_split', None) is not None
                    and split == 'test'):
                return False
        if pose_drop_reason == 'outlier':
            return False
        train_state = ('low_motion' if pose_drop_reason == 'low_motion'
                       else 'valid')
        return self._a3_note_arrived_observation(
            cam, is_test_frame, train_state=train_state)

    def _a3_note_arrived_observation(self, cam, is_test_frame,
                                     train_state='valid'):
        """Offer this already-dequeued observation to the A3 source queue.

        Runs after pose validity and the frozen split resolution, but before
        the train rate limit / sliding-window commit, so the queue is not
        limited to the ~0.7 Hz accepted training frames.  Test RGB frames and
        the frozen fixed-40 identities are rejected by physical identity.
        """
        queue = getattr(self, '_a3_queue', None)
        if queue is None:
            return False
        md5 = str(getattr(cam, 'image_md5', '') or '')
        detections = getattr(self, '_a3_detections', None) or {}
        boxes = detections.get(md5) if detections else None
        callback_ns = getattr(cam, 'rgb_recv_mono_ns', None)
        return queue.note_arrival(
            cam, split=('test' if is_test_frame else 'train'),
            is_test=bool(is_test_frame),
            is_fixed40=bool(md5 and md5 in self._a3_exclude_md5),
            boxes=boxes,
            callback_mono=(None if callback_ns is None
                           else float(callback_ns) / 1e9),
            train_state=str(train_state),
            metadata_stage='pre_train_gate')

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

    def _measurement_closed(self):
        """Shared OFF/ON stop: no new camera may enter after C or the deadline."""
        probe = getattr(self, '_r3_probe', None)
        gate = getattr(probe, 'stop_gate', None)
        if gate is not None and getattr(gate, 'enabled', False) and gate.bound:
            state = gate.state_at()
            if state != 'OPEN':
                return 'stop_gate_' + state.lower()
        if probe is not None and probe.stop_requested():
            return 'r3_common_deadline'
        flow = getattr(self, '_flow', None)
        if flow is not None and getattr(flow, 'common_deadline_reached', lambda: False)():
            return 'r4_common_deadline'
        return None

    def wait_for_first_frame(self, timeout: float = 30.0) -> bool:
        """Block until at least one camera is available. Returns False on timeout."""
        deadline = time.time() + timeout
        while time.time() < deadline and not rospy.is_shutdown():
            if self.has_cameras() or len(self._test_cameras) > 0:
                return True
            time.sleep(0.05)
        return False

    def _pair_note(self, kf, decision, reason=None, iteration=None, cam=None,
                   extra=None):
        """[PAIR-LIVE-1] Attach the provider decision to the sync pair record.

        The pair record is written in ``ros_bridge.sync_callback`` before this
        thread sees the frame, so flush/low-motion/accept/reject can link back
        without changing any admission rule.
        """
        recorder = getattr(self, '_pair_live', None)
        if recorder is None or not isinstance(kf, dict):
            return None
        pair_id = kf.get('pair_live_id')
        if not pair_id:
            return None
        uid = None
        if cam is not None:
            uid = int(getattr(cam, 'frame_uid', getattr(cam, 'uid', -1)))
        try:
            return recorder.note_decision(
                pair_id, decision, reason=reason, iteration=iteration, uid=uid,
                camera=cam, extra=extra)
        except Exception as exc:
            # Evidence becomes invalid, but the provider decision is already
            # made and must not be rolled back or interrupted.
            try:
                recorder.record_error('decision_' + str(decision), exc)
            except Exception:
                pass
            rospy.logwarn_throttle(
                2.0, '[PAIR-LIVE] decision record failed at %s: %s',
                decision, exc)
            return None

    # ── ingestion thread ────────────────────────────────────────────────────

    def _ingest_loop(self):
        try:
            self._ingest_loop_impl()
        except BaseException as exc:
            self._ingest_error = exc
            self._stop_event.set()
            rospy.logerr('[CameraProvider] ingestion failed: %s', exc)

    def _ingest_loop_impl(self):
        from utils.tmr_flow import emit
        flow = getattr(self, '_flow', None)
        while not self._stop_event.is_set() and not rospy.is_shutdown():
            pending_retry = getattr(self, '_r3_pending_kf', None) is not None
            if pending_retry:
                time.sleep(.01)
                kf = self._r3_pending_kf
            else:
                try:
                    kf = self._kf_queue.get(timeout=0.1)
                except Exception:
                    continue                              # timeout – loop again

            # [T-S6-R3-Q0 W-3] When no probe is attached this loop keeps the
            # original behaviour exactly (count only, no retained kf objects);
            # the flushed list is materialised only for the diagnostic probe.
            flushed = None if self._probe is None else []
            dropped = 0
            while not pending_retry and not self._kf_queue.empty():
                if flushed is not None:
                    flushed.append(kf)
                try:
                    previous_kf = kf
                    kf = self._kf_queue.get_nowait()
                    emit(flow, 'flush', previous_kf, reason='Provider_keep_latest')
                    self._pair_note(previous_kf, 'flushed',
                                    reason='Provider_keep_latest')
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

            if not pending_retry:
                kf['dequeued_mono_ns'] = time.monotonic_ns()
                emit(flow, 'dequeued', kf, topic='rgb')
            if flow is not None and flow.expired():
                emit(flow, 'policy_reject', kf, reason='measurement_budget_end')
                self._pair_note(kf, 'rejected', reason='measurement_budget_end')
                if pending_retry:
                    # The R3 pending keyframe is retained for a target-advance
                    # retry.  Once the shared budget is closed it must not be
                    # replayed in this loop: emit one terminal decision and end
                    # ingestion instead of spinning on the same occurrence.
                    self._r3_pending_kf = None
                    break
                continue
            closed = self._measurement_closed()
            if closed is not None:
                emit(flow, 'policy_reject', kf, reason=closed)
                self._pair_note(kf, 'rejected', reason=closed)
                if pending_retry:
                    self._r3_pending_kf = None
                    break
                continue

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
                emit(flow, 'policy_reject', kf, reason='stale')
                self._pair_note(kf, 'rejected', reason='stale',
                                extra={'keyframe_age_sec': float(keyframe_age),
                                       'recv_age_sec': float(recv_age)})
                if pending_retry and self._r3_probe is not None:
                    with self._r3_probe.map_lock:
                        self._r3_probe.ledger.discard_pending('rgb',kf,'stale_after_boundary_wait')
                    self._r3_pending_kf=None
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
            camera_ready_mono_ns = time.monotonic_ns()
            # GS-A5: expose the ROS callback receive stamp and the moment this
            # observation became ready for source matching.  Both are copied,
            # never refreshed later.
            cam.rgb_recv_mono_ns = kf.get('rgb_recv_mono_ns')
            cam.camera_ready_mono_ns = camera_ready_mono_ns
            d4_timing = {
                'rgb_recv_mono_ns': kf.get('rgb_recv_mono_ns'),
                'queue_enqueue_mono_ns': kf.get('queue_enqueue_mono_ns'),
                'dequeued_mono_ns': kf.get('dequeued_mono_ns'),
                'camera_ready_mono_ns': camera_ready_mono_ns,
            }

            # 绑定当前时刻最近的点云深度图，供训练时直接用
            _cred_pts_cpu, _cred_on = None, bool(self._cred_adapter is not None and self._cred_adapter.enabled)
            if self._bridge is not None:
                svc_runtime.bump('lidar_bind_attempt')
                try:
                    K_np = np.array([
                        [cam.fx, 0, cam.cx],
                        [0, cam.fy, cam.cy],
                        [0, 0, 1]
                    ], dtype=np.float32)
                    # Source-clock query: ros_bridge caches clouds by
                    # header/ROS stamp (ros_bridge.py pc_callback ``ts``), while
                    # ``kf['ts']`` can be receive time when
                    # time_alignment_mode=recv.  Mixing the two clocks made the
                    # nearest-cloud dt equal to the wall-vs-bag epoch gap and
                    # silently disabled every LiDAR depth binding.  Query with
                    # header_ts, keep the 0.1 s gate, and record recv separately.
                    lidar_query_ts = _lidar_query_ts(kf)
                    cam.lidar_query_ts = lidar_query_ts
                    lidar_binding = None
                    d4_timing['binding_start_mono_ns'] = time.monotonic_ns()
                    if (self._dynamic_order_live is not None
                            or self._dynamic_order_binding):
                        # SVC-D2 B3: depth/evidence/provenance come from the
                        # same single best-cloud snapshot.  No second nearest
                        # lookup is allowed on this path.
                        _ret = self._bridge.get_lidar_depth_with_metadata(
                            query_ts=lidar_query_ts, pose=kf['pose'], K=K_np,
                            H=cam.image_height_input, W=cam.image_width_input,
                            max_dt=self._lidar_depth_max_dt,
                            return_evidence=True, return_binding=True,
                            **({'return_cpu_points': True} if _cred_on else {}),
                        )
                        lidar_depth, lidar_dt, cloud_ts, lidar_evidence, lidar_binding = _ret[:5]
                        _cred_pts_cpu = _ret[5] if _cred_on else None
                        d4_timing['binding_return_mono_ns'] = time.monotonic_ns()
                        if isinstance(lidar_binding, dict):
                            for _key in ('lookup_start_mono_ns', 'lookup_end_mono_ns',
                                         'depth_start_mono_ns', 'depth_end_mono_ns'):
                                d4_timing[_key] = lidar_binding.get(_key)
                            d4_timing['depth_cuda_pending'] = bool(
                                lidar_binding.get('depth_cuda_pending'))
                            d4_timing['depth_cuda_reused'] = bool(
                                lidar_binding.get('depth_cuda_reused'))
                    else:
                        # Legacy default 4-value contract is unchanged.
                        _ret = self._bridge.get_lidar_depth_with_metadata(
                            query_ts=lidar_query_ts, pose=kf['pose'], K=K_np,
                            H=cam.image_height_input, W=cam.image_width_input,
                            max_dt=self._lidar_depth_max_dt, return_evidence=True,
                            **({'return_cpu_points': True} if _cred_on else {}),
                        )
                        lidar_depth, lidar_dt, cloud_ts, lidar_evidence = _ret[:4]
                        _cred_pts_cpu = _ret[4] if _cred_on else None
                    cam.lidar_depth = lidar_depth
                    cam.lidar_depth_dt = float(lidar_dt) if lidar_dt is not None else 0.0
                    # T-S6 fix (review §AW/§AX): expose the matched LiDAR cloud
                    # source time so the dynamic-voxel observation clock uses the
                    # LiDAR sensor clock instead of silently falling back to NaN.
                    if lidar_depth is not None and cloud_ts is not None:
                        cam.lidar_cloud_ts = float(cloud_ts)
                    if lidar_depth is not None and lidar_evidence is not None:
                        # Copy the receive-stamped evidence once.  Reusing this
                        # camera later references the same record; it never
                        # refreshes the receive age.
                        cam.lidar_evidence = dict(lidar_evidence)
                        cam.lidar_evidence['source_ts'] = float(cloud_ts)
                    if lidar_depth is not None:
                        if lidar_binding is not None:
                            # Same snapshot as depth/evidence; this is the only
                            # provenance source in the new SVC-D2 mode.
                            cam.lidar_input_provenance = (
                                lidar_binding.get('input_provenance'))
                            cam.lidar_binding = dict(lidar_binding)
                        else:
                            # Legacy mode preserves the pre-existing lookup.
                            get_prov = getattr(self._bridge, 'get_lidar_provenance', None)
                            if get_prov is not None:
                                cam.lidar_input_provenance = get_prov(
                                    query_ts=lidar_query_ts,
                                    max_dt=self._lidar_depth_max_dt)
                    if lidar_depth is not None and lidar_evidence is not None:
                        svc_runtime.bump('lidar_bind_ok')
                    else:
                        svc_runtime.bump('lidar_bind_no_match')
                except Exception as e:
                    svc_runtime.bump('lidar_bind_error')
                    rospy.logwarn_throttle(5.0, '[CameraProvider] lidar_depth bind failed: %s', e)
                    cam.lidar_depth = None
                    cam.lidar_input_provenance = None

            pose_drop_reason = None
            is_test_frame = False
            dynamic_order_cam = None
            dynamic_order_split = None
            accept_start_mono_ns = None
            accept_end_mono_ns = None
            accept_lock_timing = {}
            # D4_LOCK: camera acceptance only touches camera/probe metadata.
            # It must not wait for the Gaussian writer map_lock; R3Probe owns
            # a separate accept_lock for this metadata, and terminal capture
            # uses the fixed map_lock -> accept_lock order.
            with _timed_lock(self._cameras_lock, accept_lock_timing, 'cameras_lock'):
                # The pre-lock check above can race terminal capture: this
                # recheck uses the same frame/map locks as terminal and must
                # reject before offer()/acceptance, for OFF/R4 as well.
                closed = self._measurement_closed()
                if closed is not None:
                    emit(flow, 'policy_reject', kf, reason=closed)
                    self._pair_note(kf, 'rejected', reason=closed, cam=cam)
                    if pending_retry:
                        self._r3_pending_kf = None
                        break
                    continue
                if self._r3_probe is not None:
                    if not self._r3_probe.offer_camera(cam):
                        _r3_status = self._r3_probe.ledger.classify('rgb', cam)['status']
                        self._pair_note(kf, 'rejected', reason='r3_' + str(_r3_status),
                                        cam=cam)
                        if _r3_status == 'future':
                            self._r3_pending_kf = kf
                        else:
                            self._r3_pending_kf = None
                        continue
                    self._r3_pending_kf = None
                cur_center = cam.camera_center.detach().cpu().numpy().copy()
                cur_w2c_R = cam.R.T.astype(np.float64)

                # [OXF-GATE] identity is resolved locally for the opt-in path
                # so it can key on a real train source; with the option off the
                # legacy block below runs exactly as before.
                split = None
                identity_reason = None
                if self._oxf_gate is not None:
                    if (self._identity_split is not None
                                or getattr(self, '_oxford_split', None) is not None):
                        split, identity_reason = self._resolve_frame_split(cam)
                if (self._oxf_gate is not None
                        and getattr(self, '_oxford_split', None) is not None
                        and split != 'train'):
                    _rej_reason = ('oxford_bypass_test_frame_rejected'
                                   if split == 'test'
                                   else 'identity_' + str(identity_reason))
                    self._oxf_gate.note_bypass_rejected(_rej_reason)
                    emit(flow, 'policy_reject', kf, reason=_rej_reason)
                    self._pair_note(kf, 'rejected', reason=_rej_reason, cam=cam)
                    if self._probe is not None:
                        self._probe.record_drop(_rej_reason, kf)
                    continue
                if self._oxf_gate is not None and split == 'train':
                    _oxf_rec = self._oxf_gate.decide(
                        cur_center, cur_w2c_R, kf.get('header_ts'))
                    if not _oxf_rec['keep']:
                        pose_drop_reason = _oxf_rec['reason']
                        if _oxf_rec['reason'] == 'outlier':
                            rospy.logwarn_throttle(
                                1.0,
                                '[CameraProvider] [OXF-GATE] Drop source outlier: '
                                'step=%.4f m rot=%.2f deg dt=%.3f s '
                                '(limits: %.3f m / %.2f deg)',
                                _oxf_rec['step_source_m'] or 0.0,
                                _oxf_rec['rot_source_deg'] or 0.0,
                                _oxf_rec['dt_source_sec'] or -1.0,
                                self._max_pose_step_m, self._max_pose_rot_deg,
                            )
                        else:
                            rospy.logwarn_throttle(
                                1.0,
                                '[CameraProvider] [OXF-GATE] Drop %s: '
                                'train_step=%.4f train_rot=%.2f deg',
                                _oxf_rec['reason'],
                                _oxf_rec['step_train_m'] or 0.0,
                                _oxf_rec['rot_train_deg'] or 0.0,
                            )
                elif self._prev_cam_center is not None:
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

                # GS-A6: resolve the frozen identity and cache the arrived
                # metadata BEFORE the low-motion/outlier and rate-limit train
                # gates.  Low-motion frames are valid observations even though
                # they are not admitted as training cameras.  Outlier poses are
                # not valid observations and are not cached.  This does not
                # change the training admission or holdout split below.
                split = None
                identity_reason = None
                if (self._identity_split is not None
                            or getattr(self, '_oxford_split', None) is not None):
                    split, identity_reason = self._resolve_frame_split(cam)
                    if split is not None:
                        is_test_frame = split == 'test'
                else:
                    is_test_frame = (self._test_every > 0
                                     and (self._total_ingested + 1) % self._test_every == 0)
                self._a6_cache_observation(
                    cam, split, is_test_frame, pose_drop_reason)
                if pose_drop_reason is None:
                    if (self._identity_split is not None
                            or getattr(self, '_oxford_split', None) is not None):
                        if split is None:
                            emit(flow, 'policy_reject', kf,
                                 reason='identity_' + str(identity_reason))
                            self._pair_note(kf, 'rejected',
                                            reason='identity_' + str(identity_reason),
                                            cam=cam)
                            if self._probe is not None:
                                self._probe.record_drop('identity_' + str(identity_reason), kf)
                            continue
                        is_test_frame = split == 'test'
                    else:
                        is_test_frame = (self._test_every > 0
                                         and (self._total_ingested + 1) % self._test_every == 0)
                    # GS-B1: gate only train candidates that already passed the
                    # original identity-split/pose/low-motion rules.  The gate
                    # uses the RGB source clock (header_ts) and never host time.
                    rate_limit_source_ts = None
                    if not is_test_frame:
                        _rate_decision = train_accept_rate_decision(
                            kf.get('header_ts'),
                            self._last_train_accept_source_ts,
                            self._train_accept_min_interval_sec,
                        )
                        if not _rate_decision['accepted']:
                            _rate_extra = {
                                'rate_limit_cause': _rate_decision['cause'],
                                'source_ts': _rate_decision['source_ts'],
                                'last_accept_source_ts': self._last_train_accept_source_ts,
                                'min_interval_sec': self._train_accept_min_interval_sec,
                            }
                            emit(flow, 'policy_reject', kf, reason='rate_limit',
                                 rate_limit_cause=_rate_decision['cause'])
                            self._pair_note(kf, 'rejected', reason='rate_limit',
                                            extra=_rate_extra, cam=cam)
                            if self._probe is not None:
                                self._probe.record_drop('rate_limit', kf)
                            rospy.loginfo_throttle(
                                1.0,
                                '[CameraProvider] rate_limit reject uid=%s cause=%s '
                                'source_ts=%s last_accept=%s min_interval=%.9f',
                                int(getattr(cam, 'frame_uid', getattr(cam, 'uid', -1))),
                                _rate_decision['cause'], _rate_decision['source_ts'],
                                self._last_train_accept_source_ts,
                                self._train_accept_min_interval_sec,
                            )
                            continue
                        rate_limit_source_ts = _rate_decision['source_ts']
                    dynamic_order_split = (split if (self._identity_split is not None
                                                     or getattr(self, '_oxford_split', None) is not None)
                                           else None)
                    self._total_ingested += 1
                    self._prev_cam_center = cur_center
                    self._prev_w2c_R = cur_w2c_R

                    if self._total_ingested == 1:
                        rospy.loginfo(
                            '[CameraProvider] First frame: image=%dx%d, calib=%dx%d, '
                            'fx=%.2f fy=%.2f cx=%.2f cy=%.2f, pose_mode=w2c',
                            cam.image_width_input, cam.image_height_input,
                            cam.calib_width, cam.calib_height,
                            cam.fx, cam.fy, cam.cx, cam.cy,
                        )

                    accept_start_mono_ns = time.monotonic_ns()
                    self._append_accepted_camera(cam, is_test_frame, self._lf_iteration())
                    if not is_test_frame and self._oxf_gate is not None:
                        # [OXF-GATE] the train reference advances only after a
                        # real training append returned.
                        self._oxf_gate.note_train_admitted(
                            cur_center, cur_w2c_R, kf.get('header_ts'))
                    if not is_test_frame and rate_limit_source_ts is not None:
                        # Advance only after the accept call returned; a failed
                        # append must not consume the rate-limit interval.
                        self._last_train_accept_source_ts = float(rate_limit_source_ts)
                    accept_end_mono_ns = time.monotonic_ns()
                    dynamic_order_cam = cam
                    self._pair_note(
                        kf, 'accepted',
                        reason=('test' if is_test_frame else 'train'),
                        iteration=self._lf_iteration(), cam=cam,
                        extra={'split': 'test' if is_test_frame else 'train'})

            d4_timing.update(accept_lock_timing)
            d4_timing['accept_start_mono_ns'] = accept_start_mono_ns
            d4_timing['accept_end_mono_ns'] = accept_end_mono_ns
            cam.d4_timing = d4_timing

            if pose_drop_reason is not None:
                emit(flow, 'policy_reject', kf, reason=pose_drop_reason)
                self._pair_note(kf, 'rejected', reason=pose_drop_reason, cam=cam)
                if self._probe is not None:
                    self._probe.record_drop(pose_drop_reason, kf)
                continue

            # SVC-D2: this call is outside _cameras_lock.  The admission uses
            # the frozen split and actual accept_train branch above, then the
            # BoundaryLedger classifies the camera's real matched-cloud
            # provenance.  The controller's short offer lock is not taken
            # while waiting for a Gaussian/GPU lock.
            if dynamic_order_cam is not None:
                self._notify_dynamic_order(dynamic_order_cam,
                                           split=dynamic_order_split,
                                           is_test_frame=is_test_frame,
                                           iteration=self._lf_iteration())
            if _cred_on and not is_test_frame:
                try:
                    if (_cred_pts_cpu is None and self._bridge is not None
                            and hasattr(self._bridge, 'get_cred_lidar_points')):
                        _cred_pts_cpu = self._bridge.get_cred_lidar_points(
                            _lidar_query_ts(kf), max_dt=self._lidar_depth_max_dt)
                    _k_cred = np.array([[cam.fx, 0.0, cam.cx], [0.0, cam.fy, cam.cy], [0.0, 0.0, 1.0]], dtype=np.float64)
                    _c_ns = int(round(float(cam.header_ts) * 1e9)) if np.isfinite(cam.header_ts) else None
                    _cred_res = self._cred_adapter.process_keyframe(
                        int(getattr(cam, 'frame_uid', cam.uid)), kf['image'], kf['pose'], _k_cred,
                        lidar_points_world=_cred_pts_cpu, curr_ns=_c_ns)
                    self._cred_adapter.attach_to_camera(cam, _cred_res)
                except Exception as _cred_exc:
                    rospy.logwarn_throttle(5.0, '[CameraProvider] CRED-D2 failed open: %s', _cred_exc)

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

    def stop_ingest(self, timeout=5.0):
        """Stop this provider's consumer thread and wait for in-flight work.

        RUN-END-A: this is the only bounded producer join.  A live thread after
        the timeout means a map/queue writer may still exist, so callers must
        not close the R3/R4 ledgers or the provider's database handles.
        """
        self._stop_event.set()
        self._ingest_thread.join(timeout=float(timeout))
        if self._ingest_thread.is_alive():
            raise ShutdownIncomplete(
                'camera_ingestion_did_not_stop_within_%.3fs' % float(timeout))

    def shutdown(self):
        self.stop_ingest(timeout=5.0)
        if self._probe is not None:
            self._probe.close()
        if self._history is not None:
            self._history.close()
        with self._cameras_lock:
            self._train_cameras.clear()
            self._test_cameras.clear()
        self._check_ingest_error()


# ─────────────────────────────────────────────────────────────────────────────
# PointCloudProvider
# ─────────────────────────────────────────────────────────────────────────────

_NEIGHBOUR_OFFSETS = np.array(
    [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)],
    dtype=np.int64)

# Shared default dedup radius: PointCloudProvider._deduplicate's default and the
# lock-free basis-key check must use the same voxel size.
_DEDUP_RADIUS = 0.05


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
        model_initialized: bool = False,
        a2_source_filter=None,
        a3_source_filter=None,
        a4_batch_enabled: bool = False,
        a4_batch_max: int = 8,
        a4_snapshot_filter=None,
        a5_latest_enabled: bool = False,
        a5_latest_max: int = 4,
        a5_source_filter=None,
        a5_observation_queue=None,
        oxford_split_index=None,
    ):
        self._r3_probe = getattr(gaussians, '_r3_probe', getattr(slam_args, '_r3_probe', None))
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
        self._a2_source_filter = a2_source_filter
        self._a3_source_filter = a3_source_filter
        # GS-A4 (plan.md §16): backlog batching + enqueue-snapshot filter.
        # Both default OFF; with both off the ingest loop is unchanged.
        self._a4_batch_enabled = bool(a4_batch_enabled)
        self._a4_batch_max = max(1, int(a4_batch_max))
        self._a4_snapshot_filter = a4_snapshot_filter
        # GS-A5 (plan.md §17): latest-window consumption and consumption-time
        # matching.  All default OFF; Q_fifo keeps the A4 oldest-K path.
        self._a5_latest_enabled = bool(a5_latest_enabled)
        self._a5_latest_max = max(1, int(a5_latest_max))
        self._a5_source_filter_enabled = bool(a5_source_filter)
        self._a5_observation_queue = a5_observation_queue
        if oxford_split_index is None and slam_args is not None:
            if (bool(getattr(slam_args, 'oxf_gate_source_continuity', False))
                    and str(getattr(slam_args, 'oxford_split_manifest', '') or '')):
                from utils.oxford_source import Cam0SplitIndex as _Cam0SplitIndex
                oxford_split_index = _Cam0SplitIndex.load(
                    str(getattr(slam_args, 'oxford_split_manifest')))
        self._oxford_split_index = oxford_split_index
        self._a5_match_stats = dict(
            offered=0, matched=0, dt_fail=0, no_obs=0, malformed=0,
            dt_abs_sum=0.0, dt_abs_n=0)
        self._a4_ledger = None
        if self._a5_latest_enabled:
            from scene.gs_a5_pipeline import new_a5_watermarks as _na5w
            self._a4_watermarks = _na5w()
        else:
            from scene.gs_a4_pipeline import new_batch_watermarks as _nbw
            self._a4_watermarks = _nbw()
        self._a4_cloud_seq = 0
        self._a4_batch_seq = 0
        self._a5_seq_lock = threading.Lock()
        self._last_committed_source_ts = None
        self._r3_pending_batch = None
        self._a4_last_batch_delay_ms = None
        self._a4_max_arrived_fn = None
        self._a5_observation_source_fn = None
        if (self._a4_batch_enabled or self._a4_snapshot_filter is not None
                or self._a5_latest_enabled):
            from scene.gs_a4_pipeline import A4Ledger as _A4Ledger
            _mp = str(getattr(slam_args, 'model_path', '') or '')
            _ledger_name = ('gs_a5_clouds.csv' if self._a5_latest_enabled
                            else 'gs_a4_clouds.csv')
            self._a4_ledger = _A4Ledger(
                (os.path.join(_mp, _ledger_name) if _mp else None))
        if self._a5_latest_enabled and hasattr(self._pc_queue,
                                               'set_supersede_callback'):
            try:
                self._pc_queue.set_flow(
                    getattr(self.gaussians, '_r4_flow', None))
            except Exception:
                pass
            self._pc_queue.set_supersede_callback(self._a5_note_superseded)
        self._dynamic_voxel_filter = None
        # Bound terminal idempotency to the upstream queue lifecycle.  The
        # oldest completed occurrences can be forgotten only after they have
        # fallen beyond the queue plus one in-flight window.
        queue_capacity = int(getattr(pointcloud_queue, 'maxsize', 0) or 0)
        self._cloud_terminal_capacity = max(1, 2 * queue_capacity) if queue_capacity else 1024
        self._cloud_terminal_ids = OrderedDict()
        self._cloud_terminal_lock = threading.Lock()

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

        # Set before the ingest thread starts: restored maps must never bootstrap.
        self._initialized: bool = bool(model_initialized)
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
            'skipped_oxford_gate': 0, # [OXF-B1-CPU-FIX] opt-in cloud_source_gate 拒收数
            'processed': 0,           # 完整走完 bootstrap/extend 路径的数量
            # GS-S4: cumulative critical-section time that actually ran an
            # extend under gaussians_lock (acquired -> released, wait excluded).
            'extend_lock_hold_ms': 0.0,
            'extend_lock_hold_n': 0,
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

    def set_a3_source_filter(self, source_filter) -> None:
        """Attach the A3 real-time source filter after pipe/background exist."""
        self._a3_source_filter = source_filter

    def set_a4_observation_source(self, max_arrived_fn) -> None:
        """Expose the bridge arrival watermark to the A4 ledger."""
        self._a4_max_arrived_fn = max_arrived_fn

    def set_a5_observation_source(self, max_arrived_fn) -> None:
        """Expose the camera observation-source watermark to the A5 ledger."""
        self._a5_observation_source_fn = max_arrived_fn

    def a5_watermark_snapshot(self) -> dict:
        """Current cloud/camera watermarks for the exact first-completion log."""
        wm = dict(self._a4_watermarks)
        camera = None
        fn = getattr(self, '_a5_observation_source_fn', None)
        if fn is not None:
            try:
                camera = fn()
            except Exception:
                camera = None
        payload = dict(
            last_committed_source_ts=self._last_committed_source_ts,
            max_arrived_cloud_source_ts=wm.get('max_arrived_source_ts'),
            max_arrived_camera_source_ts=camera,
            clouds_committed=int(wm.get('clouds_committed') or 0),
            clouds_superseded=int(wm.get('clouds_superseded') or 0),
            clouds_selected=int(wm.get('clouds_selected') or 0),
            pending=(self._pc_queue.qsize()
                     if hasattr(self._pc_queue, 'qsize') else None),
            inflight=(getattr(self._pc_queue, 'stats', {}).get('inflight')
                      if hasattr(self._pc_queue, 'stats') else None))
        return payload

    def a5_summary(self) -> dict:
        """A5 latest queue + consumption-time match summary."""
        from scene.gs_a5_pipeline import observation_stats
        wm = dict(self._a4_watermarks)
        n = int(wm.get('arrival_commit_delay_n') or 0)
        wm['arrival_commit_delay_ms_mean'] = (
            wm['arrival_commit_delay_ms_sum'] / n if n else None)
        queue_stats = (self._pc_queue.snapshot_stats()
                       if hasattr(self._pc_queue, 'snapshot_stats') else None)
        payload = dict(
            schema='gs-a5-provider-summary-v1',
            latest_enabled=bool(self._a5_latest_enabled),
            latest_max=int(self._a5_latest_max),
            source_filter_enabled=bool(self._a5_source_filter_enabled),
            watermarks=wm,
            match_stats=dict(self._a5_match_stats),
            match_fractions=dict(
                dt_abs_mean_ms=(1000.0 * self._a5_match_stats['dt_abs_sum']
                                / self._a5_match_stats['dt_abs_n']
                                if self._a5_match_stats['dt_abs_n'] else None),
                matched_frac=(self._a5_match_stats['matched']
                              / self._a5_match_stats['offered']
                              if self._a5_match_stats['offered'] else None)),
            queue=queue_stats,
            observation=observation_stats(self._a5_observation_queue),
            ledger_rows=(None if self._a4_ledger is None
                         else int(self._a4_ledger.rows)),
            a4_summary=self.a4_summary())
        if self._a4_snapshot_filter is not None:
            payload['snapshot_filter'] = self._a4_snapshot_filter.summary()
        return payload

    def a4_summary(self) -> dict:
        """Batch/snapshot consumption ledger summary (A4 Q0/F0)."""
        wm = dict(self._a4_watermarks)
        n = int(wm.get('arrival_commit_delay_n') or 0)
        wm['arrival_commit_delay_ms_mean'] = (
            wm['arrival_commit_delay_ms_sum'] / n if n else None)
        wm['current_queue_depth'] = int(self._pc_queue.qsize())
        wm['last_batch_delay_ms'] = self._a4_last_batch_delay_ms
        payload = dict(watermarks=wm,
                       batch_enabled=bool(self._a4_batch_enabled),
                       batch_max=int(self._a4_batch_max),
                       ledger_rows=(None if self._a4_ledger is None
                                    else int(self._a4_ledger.rows)))
        if self._a4_snapshot_filter is not None:
            payload['snapshot_filter'] = self._a4_snapshot_filter.summary()
        return payload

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
            if self._a5_latest_enabled:
                self._a5_ingest_latest_once()
                continue
            if self._a4_batch_enabled and getattr(self, '_r3_pending_batch', None):
                retry_batch = self._r3_pending_batch
                self._r3_pending_batch = None
                try:
                    self._process_a4_batch(list(retry_batch))
                except Exception:
                    self._stats['last_error'] = traceback.format_exc(limit=5)
                continue
            pending_retry = getattr(self, '_r3_pending_cloud', None) is not None
            if pending_retry:
                time.sleep(.01)
                pc_data = self._r3_pending_cloud
            else:
                try:
                    pc_data = self._pc_queue.get(timeout=0.1)
                except Exception:
                    continue

            if not pending_retry:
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

            if self._a4_batch_enabled and not pending_retry:
                # GS-A4 Q0: take the oldest batch from the queue.  FIFO means
                # the oldest messages are consumed first; nothing is popped
                # beyond this batch, so nothing can jump past it.
                from scene.gs_a4_pipeline import next_batch_size as _nbs
                take = _nbs(self._pc_queue.qsize(), self._a4_batch_max)
                batch = [pc_data]
                for _ in range(take - 1):
                    try:
                        nxt = self._pc_queue.get_nowait()
                    except Exception:
                        break
                    if self._recorder is not None:
                        try:
                            self._recorder.save_pointcloud(nxt)
                            self._stats['saved_to_recorder'] += 1
                        except Exception as exc:
                            self._stats['recorder_errors'] += 1
                            rospy.logwarn_throttle(
                                5.0, '[PointCloudProvider] replay record pointcloud failed: %s', exc)
                    self._stats['dequeued'] += 1
                    self._total_received += 1
                    batch.append(nxt)
                try:
                    self._process_a4_batch(batch)
                except Exception:
                    self._stats['last_error'] = traceback.format_exc(limit=5)
                    rospy.logerr_throttle(
                        2.0, '[PointCloudProvider] A4 batch raised (thread kept alive): %s',
                        self._stats['last_error'].strip().splitlines()[-1])
                continue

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

    def _a5_ingest_latest_once(self):
        """One non-waiting latest-window iteration (Q_latest / F_latest)."""
        retry = getattr(self, '_r3_pending_batch', None)
        if retry:
            # R3 provenance classified a selected batch as 'future'; retry the
            # same already-taken clouds before taking anything newer.
            self._r3_pending_batch = None
            try:
                self._process_a4_batch(list(retry))
            except Exception:
                self._r3_pending_batch = list(retry)
                self._stats['last_error'] = traceback.format_exc(limit=5)
                rospy.logerr_throttle(
                    2.0, '[PointCloudProvider] A5 retry batch raised '
                    '(thread kept alive): %s',
                    self._stats['last_error'].strip().splitlines()[-1])
            return
        before = (self._pc_queue.snapshot_stats()
                  if hasattr(self._pc_queue, 'snapshot_stats') else {})
        batch = self._pc_queue.take_latest(self._a5_latest_max)
        if not batch:
            time.sleep(0.005)
            return
        wm = self._a4_watermarks
        wm['latest_batches'] = int(wm.get('latest_batches') or 0) + 1
        wm['latest_take_max'] = max(int(wm.get('latest_take_max') or 0),
                                    len(batch))
        wm['clouds_selected'] = int(wm.get('clouds_selected') or 0) + len(batch)
        for rank, pc in enumerate(batch):
            pc['_a5_selected_rank'] = int(rank)
            pc['_a5_selected_batch_size'] = int(len(batch))
            pc['_a5_pending_before'] = int(before.get('pending') or 0)
            pc['_a5_inflight_before'] = int(before.get('inflight') or 0)
            if self._recorder is not None:
                try:
                    self._recorder.save_pointcloud(pc)
                    self._stats['saved_to_recorder'] += 1
                except Exception as exc:
                    self._stats['recorder_errors'] += 1
                    rospy.logwarn_throttle(
                        5.0,
                        '[PointCloudProvider] replay record pointcloud failed: %s',
                        exc)
            self._stats['dequeued'] += 1
            self._stats['last_dequeue_wall'] = time.time()
            self._total_received += 1
        self._heartbeat()
        try:
            self._process_a4_batch(batch)
        except Exception:
            self._stats['last_error'] = traceback.format_exc(limit=5)
            rospy.logerr_throttle(
                2.0,
                '[PointCloudProvider] A5 latest batch raised (thread kept alive): %s',
                self._stats['last_error'].strip().splitlines()[-1])
        finally:
            self._pc_queue.mark_done(batch)

    def _measurement_closed(self):
        """Shared OFF/ON stop: no new cloud may enter after C or the deadline."""
        probe = getattr(self, '_r3_probe', None)
        gate = getattr(probe, 'stop_gate', None)
        if gate is None:
            gate = getattr(getattr(self, 'gaussians', None), '_stop_gate', None)
        if gate is not None and getattr(gate, 'enabled', False) and gate.bound:
            state = gate.state_at()
            if state != 'OPEN':
                return 'stop_gate_' + state.lower()
        if probe is not None and probe.stop_requested():
            return 'r3_common_deadline'
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        if flow is not None and getattr(flow, 'common_deadline_reached', lambda: False)():
            return 'r4_common_deadline'
        return None

    @staticmethod
    def _cloud_occurrence_key(pc_data):
        from utils.tmr_flow import occurrence
        oid = occurrence(pc_data)
        if oid:
            return ('occurrence', str(oid))
        evidence_id = pc_data.get('evidence_id') if isinstance(pc_data, dict) else None
        if evidence_id:
            return ('evidence', str(evidence_id))
        # Legacy/offline data without either stable identity is not promoted to
        # an occurrence contract; this fallback only deduplicates same-object
        # re-entry during its in-memory lifetime.
        return ('object', id(pc_data))

    def _oxford_cloud_allowed(self, pc_data, *, pre_dequeued=False):
        """Opt-in Oxford cloud gate before queue/bootstrap/extend."""
        split_idx = getattr(self, '_oxford_split_index', None)
        if split_idx is None:
            return True
        from utils.oxford_source import cloud_source_gate
        ok, reason = cloud_source_gate(pc_data, split_index=split_idx)
        if ok:
            return True
        self._stats['skipped_oxford_gate'] = int(self._stats.get('skipped_oxford_gate', 0)) + 1
        rtag = 'oxford_bypass_' + str(reason)
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        self._emit_cloud_terminal(flow, pc_data, reason=rtag)
        if self._a4_batch_enabled or self._a5_latest_enabled:
            self._a4_note_no_commit(pc_data, rtag)
        if self._a5_latest_enabled:
            self._a5_write_outcome(pc_data, rtag)
        return False

    def _cloud_terminal_seen(self, pc_data):
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        if flow is None:
            return False
        key = self._cloud_occurrence_key(pc_data)
        with self._cloud_terminal_lock:
            return key in self._cloud_terminal_ids

    def _emit_cloud_terminal(self, flow, pc_data, **details):
        """Emit at most one existing cloud_outcome per bounded occurrence."""
        from utils.tmr_flow import emit
        if flow is None:
            return None
        key = self._cloud_occurrence_key(pc_data)
        with self._cloud_terminal_lock:
            if key in self._cloud_terminal_ids:
                return None
            self._cloud_terminal_ids[key] = True
            self._cloud_terminal_ids.move_to_end(key)
            while len(self._cloud_terminal_ids) > self._cloud_terminal_capacity:
                self._cloud_terminal_ids.popitem(last=False)
        details.setdefault('topic', 'cloud')
        return emit(flow, 'cloud_outcome', pc_data, **details)

    def _process_cloud(self, pc_data: Dict[str, Any]):
        from utils.tmr_flow import emit
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        if self._cloud_terminal_seen(pc_data):
            return
        if not self._oxford_cloud_allowed(pc_data, pre_dequeued=True):
            return
        pending = getattr(self, '_r3_pending_cloud', None)
        is_pending = (pending is pc_data or
                      (pending is not None and
                       self._cloud_occurrence_key(pending) == self._cloud_occurrence_key(pc_data)))
        if flow is not None and not is_pending:
            emit(flow, 'dequeued', pc_data, topic='cloud', point_count=int(pc_data['count']),
                 source_time=float(pc_data.get('ts', 0.)))
        if flow is not None and flow.expired():
            self._emit_cloud_terminal(flow, pc_data, reason='measurement_budget_end')
            return
        closed = self._measurement_closed()
        if closed is not None:
            self._emit_cloud_terminal(flow, pc_data, reason=closed)
            return
        probe = getattr(self, '_r3_probe', None)
        if probe is None:
            return self._process_cloud_unchecked(pc_data)
        # Diagnostic serialization also covers sampling/pending aggregates: no
        # post-target component can enter bootstrap or a later pending batch.
        with probe.map_lock:
            # Recheck under the same lock used by terminal capture.  Without
            # this, a thread that passed the pre-lock check can still add a
            # cloud after the deadline.
            if self._cloud_terminal_seen(pc_data):
                return
            closed = self._measurement_closed()
            if closed is not None:
                self._emit_cloud_terminal(flow, pc_data, reason=closed)
                return
            if not probe.offer('cloud', pc_data):
                status = probe.ledger.classify('cloud', pc_data)['status']
                if status == 'future':
                    if not is_pending:
                        self._r3_pending_cloud = pc_data
                elif status == 'unknown':
                    # SVC-F3: an unknown-provenance input is rejected here,
                    # after dequeue and before bootstrap/extend.  Close its
                    # existing occurrence exactly once instead of leaving it
                    # indistinguishable from an in-flight message.  If this
                    # cloud was retained as a future pending retry, release it
                    # as well so the next loop cannot emit a second terminal.
                    self._emit_cloud_terminal(
                        flow, pc_data, reason='unknown_provenance',
                        source_association_status='unknown')
                    pending = getattr(self, '_r3_pending_cloud', None)
                    if (pending is pc_data or
                            (pending is not None and
                             self._cloud_occurrence_key(pending) == self._cloud_occurrence_key(pc_data))):
                        self._r3_pending_cloud = None
                return
            pending = getattr(self, '_r3_pending_cloud', None)
            if (pending is pc_data or
                    (pending is not None and
                     self._cloud_occurrence_key(pending) == self._cloud_occurrence_key(pc_data))):
                self._r3_pending_cloud = None
            return self._process_cloud_unchecked(pc_data)

    def _process_a4_batch(self, batch):
        """GS-A4 Q0/F0: merged consumption for the oldest queued clouds."""
        from utils.tmr_flow import emit
        if getattr(self, '_oxford_split_index', None) is not None:
            batch = [pc for pc in batch if self._oxford_cloud_allowed(pc, pre_dequeued=True)]
            if not batch:
                return
        wm = self._a4_watermarks
        probe = getattr(self, '_r3_probe', None)
        self._a4_batch_seq += 1
        batch_id = self._a4_batch_seq
        backlog_before = self._pc_queue.qsize() + len(batch)
        wm['batches'] += 1
        wm['peak_backlog'] = max(wm['peak_backlog'], backlog_before)
        wm['last_backlog'] = backlog_before
        hold = getattr(probe, 'map_lock', None) if probe is not None else None
        if hold is not None:
            with hold:
                decided = self._a4_classify_batch(batch, probe)
        else:
            decided = list(batch)
        if not decided:
            return
        if self._a5_latest_enabled:
            self._a5_attach_matches(decided)
        self._a4_commit_batch(decided, batch_id, backlog_before, wm)

    def _a5_attach_matches(self, batch):
        """Match every selected sub-cloud at the actual consumption decision.

        The decision time is sampled once per batch.  Only observations whose
        ``arrival_mono`` is not after it are eligible (no future-arrival leak).
        Q_latest records the match; F_latest also attaches the immutable
        snapshot consumed by the unchanged per-sub-cloud render/depth filter.
        """
        from scene.gs_a5_pipeline import (build_consumption_snapshot,
                                          match_ledger_fields)
        queue = self._a5_observation_queue
        decision_ns = time.monotonic_ns()
        decision_mono = decision_ns / 1e9
        wm = self._a4_watermarks
        for pc in batch:
            try:
                snap = build_consumption_snapshot(
                    queue, float(pc.get('ts', float('nan'))),
                    decision_mono=decision_mono)
            except Exception:
                snap = dict(status='malformed', dt=None, obs=None,
                            decision_phase='consumption',
                            decision_mono_ns=decision_ns)
            pc['a5_match'] = snap
            pc['a5_decision_mono_ns'] = decision_ns
            if self._a4_snapshot_filter is not None:
                pc['a4_snapshot'] = snap
            stats = self._a5_match_stats
            stats['offered'] += 1
            status = str(snap.get('status') or 'malformed')
            if status == 'matched':
                stats['matched'] += 1
            elif status == 'dt_fail':
                stats['dt_fail'] += 1
            elif status == 'no_obs':
                stats['no_obs'] += 1
            else:
                stats['malformed'] += 1
            dt = snap.get('dt')
            if dt is not None:
                try:
                    stats['dt_abs_sum'] += abs(float(dt))
                    stats['dt_abs_n'] += 1
                except (TypeError, ValueError):
                    pass
            wm['match_offered'] = int(wm.get('match_offered') or 0) + 1
            wm['match_ok' if status == 'matched' else
               ('match_dt_fail' if status == 'dt_fail' else
                ('match_no_obs' if status == 'no_obs' else 'match_malformed'))] = (
                   int(wm.get('match_ok' if status == 'matched' else
                              ('match_dt_fail' if status == 'dt_fail' else
                               ('match_no_obs' if status == 'no_obs'
                                else 'match_malformed'))) or 0) + 1)
            if dt is not None:
                try:
                    wm['match_dt_abs_sum'] = float(
                        wm.get('match_dt_abs_sum') or 0.0) + abs(float(dt))
                    wm['match_dt_abs_n'] = int(wm.get('match_dt_abs_n') or 0) + 1
                except (TypeError, ValueError):
                    pass
            cam_ts = (snap.get('obs') or {}).get('source_ts')
            cloud_ts = pc.get('ts')
            if cam_ts is not None and cloud_ts is not None:
                try:
                    d = float(cam_ts) - float(cloud_ts)
                    wm['decision_lag_sec_sum'] = float(
                        wm.get('decision_lag_sec_sum') or 0.0) + abs(d)
                    wm['decision_lag_sec_max'] = max(
                        float(wm.get('decision_lag_sec_max') or 0.0), abs(d))
                    wm['decision_lag_n'] = int(
                        wm.get('decision_lag_n') or 0) + 1
                except (TypeError, ValueError):
                    pass
        # batch source span / number of skipped source indices are descriptive
        times = [float(pc.get('ts')) for pc in batch
                 if pc.get('ts') is not None]
        if times:
            span = max(times) - min(times)
            wm['selected_source_span_sum'] = float(
                wm.get('selected_source_span_sum') or 0.0) + span
            wm['selected_source_span_max'] = max(
                float(wm.get('selected_source_span_max') or 0.0), span)

    def _a4_classify_batch(self, batch, probe):
        """R3 provenance gating for one batch; returns the clouds to commit.

        Clouds whose provenance is not (yet) known are retained, in order, as
        ``self._r3_pending_batch`` for the same retry semantics as the legacy
        single-cloud pending path; nothing is dropped silently.
        """
        from utils.tmr_flow import emit
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        keep = []
        for idx, pc in enumerate(batch):
            emit(flow, 'dequeued', pc, topic='cloud',
                 point_count=int(pc['count']), source_time=float(pc.get('ts', 0.)))
            if flow is not None and flow.expired():
                self._emit_cloud_terminal(flow, pc, reason='measurement_budget_end')
                self._a4_note_no_commit(pc, 'measurement_budget_end')
                if self._a5_latest_enabled:
                    self._a5_write_outcome(pc, 'measurement_budget_end')
                continue
            closed = self._measurement_closed()
            if closed is not None:
                self._emit_cloud_terminal(flow, pc, reason=closed)
                self._a4_note_no_commit(pc, closed)
                if self._a5_latest_enabled:
                    self._a5_write_outcome(pc, closed)
                continue
            if probe.offer('cloud', pc):
                keep.append(pc)
                continue
            status = probe.ledger.classify('cloud', pc)['status']
            if status == 'future':
                self._r3_pending_batch = list(batch[idx:])
                break
            # Unknown provenance closes the occurrence once, like the legacy path.
            self._emit_cloud_terminal(flow, pc, reason='unknown_provenance',
                                      source_association_status='unknown')
            self._a4_note_no_commit(pc, 'unknown_provenance')
            if self._a5_latest_enabled:
                self._a5_write_outcome(pc, 'unknown_provenance')
        if keep:
            self._r3_pending_cloud = None
        return keep

    def _a4_finish(self, batch_id, per_cloud, committed_points, backlog_before,
                   wm, reason, flow, map_points=None, added_points=None):
        """Close one batch: ledger rows, watermarks and lag bookkeeping."""
        import time as _time
        now_ns = _time.monotonic_ns()
        backlog_after = self._pc_queue.qsize()
        wm['last_backlog'] = backlog_after
        wm['peak_backlog'] = max(wm['peak_backlog'], backlog_after)
        max_arrived = None
        fn = getattr(self, '_a4_max_arrived_fn', None)
        if fn is not None:
            try:
                max_arrived = fn()
            except Exception:
                max_arrived = None
        if max_arrived is None:
            max_arrived = wm.get('last_dequeued_source_ts')
        from scene.gs_a4_pipeline import update_lag as _ul
        _ul(wm, max_arrived, self._last_committed_source_ts)
        delay_ms = (now_ns - int(per_cloud[0][1]['arrival_mono_ns'])) / 1e6 \
            if per_cloud and per_cloud[0][1].get('arrival_mono_ns') else None
        for pc, row in per_cloud:
            if pc.get('_a4_committed'):
                row['committed'] = True
            if row.get('committed'):
                pts = int(row.get('points_after_filter') or 0)
                row['points_committed'] = pts
                wm['points_committed'] += pts
                d = (now_ns - int(row['arrival_mono_ns'])) / 1e6 \
                    if row.get('arrival_mono_ns') else None
                row['arrival_commit_ms'] = d
                if d is not None:
                    wm['arrival_commit_delay_ms_sum'] += d
                    wm['arrival_commit_delay_ms_max'] = max(
                        wm['arrival_commit_delay_ms_max'], d)
                    wm['arrival_commit_delay_n'] += 1
            row['backlog_after'] = backlog_after
            row['commit_wall_mono_ns'] = now_ns
            row['map_points'] = map_points
            row['watermark_after'] = self._last_committed_source_ts
            row['batch_reason'] = reason
            row['batch_points_committed'] = committed_points
            row.setdefault('reason', reason)
            row.setdefault('committed', bool(row.get('committed')))
            row['reason'] = row.get('reason') or reason
            row['a5_processing_end_mono_ns'] = now_ns
            if row.get('a5_outcome') in (None, ''):
                row['a5_outcome'] = ('committed' if row.get('committed')
                                     else str(row.get('reason') or reason))
            ledger = getattr(self, '_a4_ledger', None)
            if ledger is not None:
                ledger.write(row)
        if delay_ms is not None:
            self._a4_last_batch_delay_ms = delay_ms
        self._stats['processed'] += 1
    def _a5_base_row(self, pc, reason, outcome):
        """One ledger row for a message that never reaches the commit path."""
        with self._a5_seq_lock:
            self._a4_cloud_seq += 1
            cloud_seq = self._a4_cloud_seq
        source_ts = pc.get('ts')
        arrival_ns = int(pc.get('recv_mono_ns') or 0)
        row = dict(
            cloud_id=cloud_seq,
            occurrence_id=str(pc.get('flow_occurrence_id') or ''),
            evidence_id=str(pc.get('evidence_id') or ''),
            batch_id=0, batch_rank=pc.get('_a5_selected_rank'),
            batch_size=pc.get('_a5_selected_batch_size'),
            batch_max=self._a5_latest_max,
            backlog_before=pc.get('_a5_pending_before'),
            source_ts=(None if source_ts is None else float(source_ts)),
            arrival_mono_ns=arrival_ns,
            dequeued_mono_ns=None, queue_wait_ms=None,
            points_in=int(pc.get('count') or 0),
            points_after_sampling=0, points_after_filter=0,
            points_rejected=0, points_dedup_dropped=0, points_committed=0,
            reason=reason, committed=False, sampled=False,
            a5_outcome=outcome,
            a5_selected_rank=pc.get('_a5_selected_rank'),
            a5_selected_batch_size=pc.get('_a5_selected_batch_size'),
            a5_pending_before=pc.get('_a5_pending_before'),
            a5_inflight_before=pc.get('_a5_inflight_before'),
            a5_decision_mono_ns=pc.get('a5_decision_mono_ns'),
            filter_reason=reason, snapshot_status='',
            a3_equivalent=False,
        )
        if pc.get('a5_match') is not None:
            from scene.gs_a5_pipeline import match_ledger_fields
            row.update(match_ledger_fields(
                pc.get('a5_match'), pc.get('a5_decision_mono_ns')))
        return row

    def _a5_write_outcome(self, pc, reason, outcome=None):
        """Write the unique terminal ledger row for a selected-but-dropped cloud."""
        if not self._a5_latest_enabled:
            return
        row = self._a5_base_row(pc, reason, outcome or reason)
        ledger = getattr(self, '_a4_ledger', None)
        if ledger is not None:
            ledger.write(row)

    def _a5_note_superseded(self, pc, reason='superseded_by_latest'):
        """Bridge-thread eviction callback: explicit oldest-pending loss."""
        try:
            wm = self._a4_watermarks
            wm['clouds_superseded'] = int(
                wm.get('clouds_superseded') or 0) + 1
            row = self._a5_base_row(pc, reason, 'superseded_by_latest')
            row['a5_outcome'] = 'superseded_by_latest'
            row['filter_reason'] = 'superseded_by_latest'
            ledger = getattr(self, '_a4_ledger', None)
            if ledger is not None:
                ledger.write(row)
        except Exception:
            pass

    def _a4_note_committed(self, pc, reason):
        """Mark one batch cloud as having advanced its commit watermark."""
        wm = self._a4_watermarks
        wm['clouds_committed'] += 1
        pc['_a4_committed'] = True
        ts = pc.get('ts')
        if ts is not None:
            v = float(ts)
            if self._last_committed_source_ts is None or v > self._last_committed_source_ts:
                self._last_committed_source_ts = v
                wm['last_committed_source_ts'] = self._last_committed_source_ts
        self._a4_committed_ids = getattr(self, '_a4_committed_ids', 0) + 1

    def _a4_note_no_commit(self, pc, reason):
        """Account for a batch cloud that will not be committed."""
        wm = self._a4_watermarks
        wm['clouds_processed_no_commit'] += 1
        wm['last_processed_reason'] = str(reason)

    def _a4_commit_batch(self, decided, batch_id, backlog_before, wm):
        """Per-cloud prepare then one merged dedup/extend commit."""
        import time as _time
        from utils.tmr_flow import emit
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        parts = []            # prepared in_cloud buffers in queue order
        rows = []
        t_batch0 = _time.perf_counter()
        render_cache = {}
        per_cloud = []
        for pc in decided:
            row = dict(
                cloud_id=None, occurrence_id=str(pc.get('flow_occurrence_id') or ''),
                evidence_id=str(pc.get('evidence_id') or ''),
                batch_id=batch_id, batch_size=len(decided),
                batch_max=(self._a5_latest_max if self._a5_latest_enabled
                           else self._a4_batch_max),
                backlog_before=backlog_before, source_ts=float(pc.get('ts', float('nan'))),
                arrival_mono_ns=int(pc.get('recv_mono_ns') or 0),
                dequeued_mono_ns=int(_time.monotonic_ns()),
                snapshot_status='', snapshot_dt=None, snapshot_obs_uid=None,
                snapshot_obs_ts=None, snapshot_boxes=None, snapshot_wall_ms=None,
                a3_equivalent=True,
                a5_outcome=None,
                a5_selected_rank=pc.get('_a5_selected_rank'),
                a5_selected_batch_size=pc.get('_a5_selected_batch_size'),
                a5_pending_before=pc.get('_a5_pending_before'),
                a5_inflight_before=pc.get('_a5_inflight_before'),
                a5_decision_mono_ns=pc.get('a5_decision_mono_ns'),
                a5_processing_start_mono_ns=int(t_batch0 * 1e9))
            if self._a5_latest_enabled and pc.get('a5_match') is not None:
                from scene.gs_a5_pipeline import match_ledger_fields
                row.update(match_ledger_fields(
                    pc.get('a5_match'), pc.get('a5_decision_mono_ns')))
            with self._a5_seq_lock:
                self._a4_cloud_seq += 1
                row['cloud_id'] = self._a4_cloud_seq
            row['queue_wait_ms'] = float((row['dequeued_mono_ns']
                                          - row['arrival_mono_ns']) / 1e6 if row['arrival_mono_ns'] else 0.0)
            per_cloud.append((pc, row))
            wm['clouds_dequeued'] += 1
            if pc['count'] < self._min_new_points:
                self._emit_cloud_terminal(flow, pc, reason='tiny',
                                          input_points=int(pc['count']))
                row['reason'] = 'tiny'; row['committed'] = False
                wm['clouds_processed_no_commit'] += 1
                self._stats['skipped_tiny'] += 1
                continue
            xyz = pc['xyz']; rgb = pc['rgb']; normals = pc['normals']
            row['points_in'] = int(len(xyz))
            wm['points_in'] += row['points_in']
            if row['source_ts'] is not None and not math.isnan(row['source_ts']):
                wm['last_dequeued_source_ts'] = float(row['source_ts'])
            if self._dynamic_voxel_filter is not None:
                try:
                    dmask = np.asarray(self._dynamic_voxel_filter(xyz), dtype=bool)
                    if dmask.shape != (len(xyz),):
                        raise ValueError('invalid dynamic mask shape')
                    if dmask.any():
                        xyz, rgb, normals = xyz[~dmask], rgb[~dmask], normals[~dmask]
                except Exception as exc:
                    rospy.logwarn_throttle(5.0, '[PointCloudProvider] dynamic voxel filter failed: %s', exc)
            t_sample = _time.perf_counter()
            extent = self._cameras_extent_fn()
            xyz, rgb, normals = self._sample_pointcloud(xyz, rgb, normals, extent)
            row['sample_ms'] = (_time.perf_counter() - t_sample) * 1000.0
            row['points_after_sampling'] = int(len(xyz))
            wm['points_sampled'] += int(len(xyz))
            emit(flow, 'cloud_sampled', pc, input_points=row['points_in'],
                 sampled_points=len(xyz), source_time=row['source_ts'],
                 constituent_watermark_status='per-cloud a4 ledger')
            if len(xyz) == 0:
                self._emit_cloud_terminal(flow, pc, reason='sampled_empty',
                                          sampled_points=0)
                row['reason'] = 'sampled_empty'; row['committed'] = False
                wm['clouds_processed_no_commit'] += 1
                self._stats['sampled_empty'] += 1
                continue
            if self._a4_snapshot_filter is not None:
                t_filt = _time.perf_counter()
                try:
                    keep, info = self._a4_snapshot_filter.filter_points(
                        xyz, pc.get('a4_snapshot'),
                        is_bootstrap=not self._initialized,
                        render_cache=render_cache)
                except Exception as exc:
                    rospy.logwarn_throttle(5.0, '[PointCloudProvider] A4 snapshot filter failed: %s', exc)
                    keep, info = np.ones(len(xyz), dtype=bool), dict(
                        points=len(xyz), rejected=0, reason='filter_error', unknown=len(xyz))
                row['filter_ms'] = (_time.perf_counter() - t_filt) * 1000.0
                row['snapshot_status'] = str(info.get('reason') or '')
                row['points_after_filter'] = int(np.ascontiguousarray(xyz[keep]).shape[0]) if len(xyz) else 0
                row['points_rejected'] = int(info.get('rejected') or 0)
                row['filter_reason'] = str(info.get('reason') or '')
                for _a6_k in (
                        'a6_filter_mode', 'a6_p1_candidates',
                        'a6_p1_rejected', 'a6_p2_candidates',
                        'a6_p2_rejected', 'a6_p1_only', 'a6_p2_only',
                        'a6_both_rejected', 'a6_union_rejected',
                        'a6_alpha_low_p1_rejected',
                        'a6_no_map_p1_rejected',
                        'a6_bootstrap_p1_rejected',
                        'a6_p2_skipped_no_map', 'a6_p2_skipped_alpha',
                        'a6_p2_skipped_depth', 'a6_boxed_points',
                        'a6_boxes_used', 'a6_p1_zfg_min',
                        'a6_p1_zfg_max'):
                    row[_a6_k] = info.get(_a6_k)
                if not keep.all():
                    xyz, rgb, normals = xyz[keep], rgb[keep], normals[keep]
                if len(xyz) == 0:
                    self._emit_cloud_terminal(flow, pc, reason='a4_filter_empty',
                                              sampled_points=0, a4=dict(info))
                    row['reason'] = 'a4_filter_empty'; row['committed'] = False
                    wm['clouds_processed_no_commit'] += 1
                    continue
            row['points_after_filter'] = int(len(xyz))
            parts.append((xyz, rgb, normals))
            per_cloud_ok = per_cloud[-1]
            per_cloud_ok[1]['prepared'] = True
        # ── merged commit ──────────────────────────────────────────────────
        if not parts:
            self._a4_finish(batch_id, per_cloud, 0, backlog_before, wm,
                            'no_prepared_points', flow)
            return
        batch_xyz = np.concatenate([p[0] for p in parts])
        batch_rgb = np.concatenate([p[1] for p in parts])
        batch_nrm = np.concatenate([p[2] for p in parts])
        extent = self._cameras_extent_fn()
        with self._lock:
            closed = self._measurement_closed()
            if closed is not None:
                for pc, row in per_cloud:
                    self._emit_cloud_terminal(flow, pc, reason=closed)
                    self._a4_note_no_commit(pc, closed)
                self._a4_finish(batch_id, per_cloud, 0, backlog_before, wm,
                                closed, flow)
                return
            if not self._initialized:
                self._bootstrap(batch_xyz, batch_rgb, batch_nrm, extent)
                mp = int(self.gaussians.get_xyz.shape[0])
                for pc, row in per_cloud:
                    self._emit_cloud_terminal(flow, pc, reason='batch_bootstrap',
                                              sampled_points=int(batch_xyz.shape[0]),
                                              map_points=mp)
                self._a4_finish(batch_id, per_cloud, int(batch_xyz.shape[0]),
                                backlog_before, wm, 'batch_bootstrap', flow,
                                map_points=mp)
                return
            if not self._enable_online_extend:
                for pc, row in per_cloud:
                    self._emit_cloud_terminal(flow, pc, reason='extend_disabled')
                self._a4_finish(batch_id, per_cloud, 0, backlog_before, wm,
                                'extend_disabled', flow)
                return
            if self._ema_loss_fn is not None:
                current_loss = self._ema_loss_fn()
                if current_loss > self._loss_threshold:
                    for pc, row in per_cloud:
                        self._emit_cloud_terminal(flow, pc, reason='loss_gate',
                                                  sampled_points=int(batch_xyz.shape[0]),
                                                  loss=float(current_loss),
                                                  threshold=float(self._loss_threshold))
                        self._a4_note_no_commit(pc, 'loss_gate')
                    self._a4_finish(batch_id, per_cloud, 0, backlog_before, wm,
                                    'loss_gate', flow)
                    return
            self._pending_pcd_list.append((batch_xyz, batch_rgb, batch_nrm))
            self._pending_total += int(batch_xyz.shape[0])
            all_xyz = np.concatenate([q[0] for q in self._pending_pcd_list])
            all_rgb = np.concatenate([q[1] for q in self._pending_pcd_list])
            all_nrm = np.concatenate([q[2] for q in self._pending_pcd_list])
            self._pending_pcd_list = []
            self._pending_total = 0
            t_copy = time.time()
            snapshot_xyz = self.gaussians.get_xyz.detach().cpu().numpy()
            snapshot_copy_ms = (time.time() - t_copy) * 1000.0
            epoch0 = int(getattr(self.gaussians, 'map_epoch', 0))
            if not self._lockfree_dedup:
                with self._map_write('pointcloud_extend') as _map_token:
                    if _map_token is not None and not _map_token.get('allowed', True):
                        for pc, row in per_cloud:
                            self._emit_cloud_terminal(flow, pc, reason='map_write_rejected')
                        self._a4_finish(batch_id, per_cloud, 0, backlog_before, wm,
                                        'map_write_rejected', flow)
                        return
                    self._extend(all_xyz, all_rgb, all_nrm)
                mp = int(self.gaussians.get_xyz.shape[0])
                for pc, row in per_cloud:
                    self._a4_note_committed(pc, 'extended')
                    self._emit_cloud_terminal(flow, pc, reason='extended',
                                              sampled_points=int(batch_xyz.shape[0]),
                                              map_points=mp)
                self._a4_finish(batch_id, per_cloud, int(batch_xyz.shape[0]),
                                backlog_before, wm, 'extended', flow, map_points=mp)
                return
        outcome = self._commit_lockfree_batch(
            all_xyz, all_rgb, all_nrm, snapshot_xyz, epoch0,
            snapshot_copy_ms, int(batch_xyz.shape[0]))
        reason = str(outcome.get('reason') or 'lockfree')
        committed = bool(outcome.get('added_points') is not None
                         and reason == 'extended')
        mp = int(self.gaussians.get_xyz.shape[0])
        for pc, row in per_cloud:
            self._emit_cloud_terminal(flow, pc, reason='batch_' + reason,
                                      sampled_points=int(batch_xyz.shape[0]),
                                      map_points=mp,
                                      added_points=outcome.get('added_points'))
            if committed:
                self._a4_note_committed(pc, reason)
        self._a4_finish(batch_id, per_cloud,
                        int(batch_xyz.shape[0]) if committed else 0,
                        backlog_before, wm, reason, flow, map_points=mp,
                        added_points=outcome.get('added_points'))
    @contextmanager
    def _map_write(self, kind):
        """Record a point-cloud map write with the shared R3 mutation ledger."""
        probe = getattr(self, '_r3_probe', None)
        if probe is None:
            yield None
            return
        with probe.map_mutation(kind) as token:
            yield token

    def _process_cloud_unchecked(self, pc_data: Dict[str, Any]):
        """[T0] Split from _ingest_loop so a per-cloud failure cannot kill the thread."""
        from utils.tmr_flow import emit
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        if pc_data['count'] < self._min_new_points:
            self._emit_cloud_terminal(flow, pc_data, reason='tiny', input_points=int(pc_data['count']))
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
        emit(flow, 'cloud_sampled', pc_data, input_points=int(pc_data['count']), sampled_points=len(xyz),
             source_time=float(pc_data.get('ts', 0.)), constituent_watermark_status='unknown unless R3 provenance supplied')
        if len(xyz) == 0:
            self._emit_cloud_terminal(flow, pc_data, reason='sampled_empty', sampled_points=0)
            self._stats['sampled_empty'] += 1
            rospy.logdebug('[PointCloudProvider] All points dropped after sampling.')
            return

        if self._a3_source_filter is not None:
            # GS-A3 MF_fix(2): real-time pose/current-map render gate.  This
            # runs for bootstrap too; the filter itself reports bootstrap as
            # unknown because no current map exists.  It takes the shared
            # gaussians lock only around the render + projection decision.
            try:
                _keep, _info = self._a3_source_filter.filter_points(
                    xyz, float(pc_data.get('ts', float('nan'))),
                    is_bootstrap=not self._initialized)
                if not _keep.all():
                    xyz, rgb, normals = xyz[_keep], rgb[_keep], normals[_keep]
                if len(xyz) == 0:
                    self._emit_cloud_terminal(
                        flow, pc_data, reason='a3_source_filter_empty',
                        sampled_points=0, a3=_info)
                    return
                emit(flow, 'a3_source_filter', pc_data,
                     sampled_points=int(_info.get('points', 0)),
                     rejected=int(_info.get('rejected', 0)),
                     reason=_info.get('reason'))
            except Exception as exc:
                rospy.logwarn_throttle(
                    5.0, '[PointCloudProvider] A3 source filter failed: %s', exc)

        if self._a2_source_filter is not None and self._initialized:
            # GS-A2 M+F: reject only visible points that fall inside the current
            # train-frame mask, with a same-source dt gate and a valid render
            # depth within tau_z.  Bootstrap is handled above and never filtered.
            try:
                _keep, _info = self._a2_source_filter.filter_points(
                    xyz, float(pc_data.get('ts', float('nan'))))
                if not _keep.all():
                    xyz, rgb, normals = xyz[_keep], rgb[_keep], normals[_keep]
                if len(xyz) == 0:
                    self._emit_cloud_terminal(
                        flow, pc_data, reason='a2_source_filter_empty',
                        sampled_points=0, a2=_info)
                    return
                emit(flow, 'a2_source_filter', pc_data,
                     sampled_points=int(_info.get('points', 0)),
                     rejected=int(_info.get('rejected', 0)),
                     reason=_info.get('reason'))
            except Exception as exc:
                rospy.logwarn_throttle(5.0, '[PointCloudProvider] A2 source filter failed: %s', exc)

        if self._lockfree_dedup:
            outcome = self._process_cloud_lockfree(xyz, rgb, normals, extent)
            self._emit_cloud_terminal(flow, pc_data, **outcome)
            return

        _lp = self._lock_profile
        _t_wait0 = time.time()
        with self._lock:
            # E-S6-R2 Task-O2a: ingest-thread acquire wait / critical-section hold.
            if _lp is not None:
                _lp.record_ingest_wait((time.time() - _t_wait0) * 1000.0)
            _t_hold0 = time.time()
            _did_extend = False
            try:
                # OFF/R4 has no R3 offer() gate; the shared lock must recheck
                # the deadline before bootstrap/extend.
                closed = self._measurement_closed()
                if closed is not None:
                    self._emit_cloud_terminal(flow, pc_data, reason=closed)
                    return
                if not self._initialized:
                    with self._map_write('pointcloud_bootstrap') as _map_token:
                        if _map_token is not None and not _map_token.get('allowed', True):
                            self._emit_cloud_terminal(
                                flow, pc_data,
                                reason=(_map_token.get('gate_reason')
                                        or 'map_write_rejected_after_deadline'))
                            return
                        self._bootstrap(xyz, rgb, normals, extent)
                    self._emit_cloud_terminal(flow, pc_data, reason='bootstrap', sampled_points=len(xyz),
                                              map_points=int(self.gaussians.get_xyz.shape[0]))
                else:
                    if not self._enable_online_extend:
                        self._emit_cloud_terminal(flow, pc_data, reason='extend_disabled', sampled_points=len(xyz))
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
                            self._emit_cloud_terminal(
                                flow, pc_data, reason='loss_gate', sampled_points=len(xyz),
                                loss=float(current_loss), threshold=float(self._loss_threshold))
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
                    self._emit_cloud_terminal(
                        flow, pc_data, reason='pending_aggregate', sampled_points=len(xyz),
                        pending_points=self._pending_total,
                        map_points=int(self.gaussians.get_xyz.shape[0]))

                    if self._pending_total >= 500:
                        all_xyz = np.concatenate([p[0] for p in self._pending_pcd_list])
                        all_rgb = np.concatenate([p[1] for p in self._pending_pcd_list])
                        all_nrm = np.concatenate([p[2] for p in self._pending_pcd_list])
                        self._pending_pcd_list = []
                        self._pending_total = 0
                        with self._map_write('pointcloud_extend') as _map_token:
                            if _map_token is not None and not _map_token.get('allowed', True):
                                self._emit_cloud_terminal(
                                    flow, pc_data,
                                    reason=(_map_token.get('gate_reason')
                                            or 'map_write_rejected_after_deadline'))
                                return
                            _did_extend = True
                            self._extend(all_xyz, all_rgb, all_nrm)
                self._stats['processed'] += 1
            finally:
                if _did_extend:
                    self._stats['extend_lock_hold_ms'] += (time.time() - _t_hold0) * 1000.0
                    self._stats['extend_lock_hold_n'] += 1
                if _lp is not None:
                    _lp.record_ingest_hold((time.time() - _t_hold0) * 1000.0)

    def _process_cloud_lockfree(self, xyz, rgb, normals, extent):
        """E-S6-R2 O2b: lock-external dedup with epoch recheck + atomic commit.

        Phase 1 (under lock): pending buffer, EMA loss gate, batch assembly and
        the GPU→CPU xyz snapshot (the copy must stay under the lock: concurrent
        CUDA use from the training thread is not thread-safe).
        Phase 2 (no lock): KD-tree / voxel dedup over the snapshot.
        Phase 3 (under lock): the snapshot is only reusable when it still
        describes the same dedup basis.  A structural change (``map_epoch``) or
        any moved xyz that changes a quantised voxel key forces an exact redo
        against the current map before the atomic commit; optimizer steps move
        xyz without bumping the structural epoch, so the epoch alone is not a
        proof of equivalence.

        GS-B8-1a: returns the *actual* outcome record for the single
        ``cloud_outcome`` event emitted by the caller; it never reports a
        generic success for a bootstrap/loss-gate/deadline rejection.
        """
        _lp = self._lock_profile
        batch = None
        _t_wait0 = time.time()
        with self._lock:
            if _lp is not None:
                _lp.record_ingest_wait((time.time() - _t_wait0) * 1000.0)
                _t_hold0 = time.time()
            try:
                closed = self._measurement_closed()
                if closed is not None:
                    return dict(reason=closed, sampled_points=len(xyz))
                if not self._initialized:
                    with self._map_write('pointcloud_bootstrap') as _map_token:
                        if _map_token is not None and not _map_token.get('allowed', True):
                            return dict(reason=(_map_token.get('gate_reason')
                                                or 'map_write_rejected_after_deadline'),
                                        sampled_points=len(xyz))
                        self._bootstrap(xyz, rgb, normals, extent)
                    self._stats['processed'] += 1
                    return dict(reason='bootstrap', sampled_points=len(xyz),
                                map_points=int(self.gaussians.get_xyz.shape[0]))
                if not self._enable_online_extend:
                    self._stats['extend_disabled'] += 1
                    rospy.logdebug_throttle(
                        2.0,
                        '[PointCloudProvider] Online extend disabled; skipping incoming cloud.'
                    )
                    return dict(reason='extend_disabled', sampled_points=len(xyz))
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
                        return dict(reason='loss_gate', sampled_points=len(xyz),
                                    loss=float(current_loss),
                                    threshold=float(self._loss_threshold))
                self._pending_pcd_list.append((xyz, rgb, normals))
                self._pending_total += len(xyz)
                if self._pending_total < 500:
                    self._stats['processed'] += 1
                    return dict(reason='pending_aggregate', sampled_points=len(xyz),
                                pending_points=self._pending_total,
                                map_points=int(self.gaussians.get_xyz.shape[0]))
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
            return dict(reason='lockfree_no_batch', sampled_points=len(xyz))

        batch_xyz, batch_rgb, batch_nrm, snapshot_xyz, epoch0, snapshot_copy_ms = batch
        return self._commit_lockfree_batch(
            batch_xyz, batch_rgb, batch_nrm, snapshot_xyz, epoch0,
            snapshot_copy_ms, len(xyz))

    def _commit_lockfree_batch(self, batch_xyz, batch_rgb, batch_nrm,
                               snapshot_xyz, epoch0, snapshot_copy_ms,
                               sampled_points):
        """Phases 2–3 of the lock-free path, returning the real outcome.

        Split out so the stale-snapshot equivalence can be unit-tested with an
        explicit snapshot; production always passes the phase-1 snapshot.
        """
        _lp = self._lock_profile
        snapshot_keys = self._dedup_basis_keys(snapshot_xyz)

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
            return dict(reason='dedup_no_novel', sampled_points=sampled_points)

        # Phase 3: basis recheck + atomic commit (and re-dedup if stale).
        _t_wait1 = time.time()
        with self._lock:
            if _lp is not None:
                _lp.record_ingest_wait((time.time() - _t_wait1) * 1000.0)
            _t_hold1 = time.time()
            _did_extend = False
            try:
                closed = self._measurement_closed()
                if closed is not None:
                    return dict(reason=closed, sampled_points=sampled_points)
                recheck_ms = 0.0
                current_xyz = None
                epoch_now = int(getattr(self.gaussians, 'map_epoch', 0))
                need_recheck = epoch_now != epoch0
                if not need_recheck:
                    # Exactness against in-place optimizer movement: the dedup
                    # result depends only on the occupied quantised voxel keys.
                    current_xyz = self.gaussians.get_xyz.detach().cpu().numpy()
                    if (current_xyz.shape != snapshot_xyz.shape
                            or not np.array_equal(self._dedup_basis_keys(current_xyz),
                                                  snapshot_keys)):
                        need_recheck = True
                if need_recheck:
                    self._lockfree_recheck_count += 1
                    _rt0 = time.time()
                    if current_xyz is None:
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
                        return dict(reason='recheck_no_novel',
                                    sampled_points=sampled_points,
                                    recheck_n=1)
                pcd_new = BasicPointCloud(
                    points=new_xyz.astype(np.float32),
                    colors=new_rgb.astype(np.float32),
                    normals=new_nrm.astype(np.float32),
                )
                extent_now = self._cameras_extent_fn()
                _t0 = time.time()
                with self._map_write('pointcloud_extend') as _map_token:
                    if _map_token is not None and not _map_token.get('allowed', True):
                        return dict(reason=(_map_token.get('gate_reason')
                                            or 'map_write_rejected_after_deadline'),
                                    sampled_points=sampled_points,
                                    recheck_n=int(need_recheck))
                    _did_extend = True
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
                return dict(reason='extended', sampled_points=sampled_points,
                            added_points=int(len(new_xyz)),
                            map_points=int(self.gaussians.get_xyz.shape[0]),
                            recheck_n=int(need_recheck))
            finally:
                if _did_extend:
                    self._stats['extend_lock_hold_ms'] += (time.time() - _t_hold1) * 1000.0
                    self._stats['extend_lock_hold_n'] += 1
                if _lp is not None:
                    _lp.record_ingest_hold((time.time() - _t_hold1) * 1000.0)

    @staticmethod
    def _dedup_basis_keys(xyz, voxel_size=_DEDUP_RADIUS):
        """Quantised keys that fully determine the 3×3×3 novelty mask.

        Uses the same truncation (``astype(np.int32)``) as both dedup paths, so
        equal keys imply an element-wise identical dedup result.
        """
        return (np.asarray(xyz) / voxel_size).astype(np.int32)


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
                'loss_skip={loss_gate_skip} proc={processed} '
                'ext_lock_ms={extend_lock_hold_ms:.3f} '
                'ext_lock_n={extend_lock_hold_n}').format(**s)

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
        if self._a2_source_filter is not None:
            # GS-A2 M+F: bootstrap has no mask by construction; it is reported as
            # the cold-start pollution entry and never silently filtered.
            self._a2_source_filter.note_bootstrap(len(xyz))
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

        ``extend_xyz`` appends the new rows to the existing optimizer state in
        place, so momentum for already-trained Gaussians is preserved.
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

        # extend_xyz appends the new Gaussian parameters and the matching
        # optimizer/statistics rows in place.
        _t0 = time.time()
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

    def note_gaussian_prune(self, info=None):
        """SVC-D6: record that a hard prune changed the live dedup basis.

        There is no persistent occupancy cache: both dedup paths rebuild their
        voxel keys from ``gaussians.get_xyz`` and ``prune_points`` advances
        ``map_epoch``, so the lock-free path re-dedups instead of reusing the
        deleted point's old occupancy.  This hook makes the invariant explicit
        and keeps a counter for the run summary.
        """
        self._prune_generation = int(getattr(self, '_prune_generation', 0)) + 1
        self._last_prune_info = dict(info or {})
        if self._lockfree_dedup:
            # Force the epoch recheck even if a future prune path forgets to
            # advance map_epoch: the next commit cannot trust an older snapshot.
            self._dedup_epoch_floor = int(getattr(self.gaussians, 'map_epoch', 0))

    def _deduplicate(
        self,
        existing: np.ndarray,   # (M, 3)
        incoming: np.ndarray,   # (N, 3)
        rgb: np.ndarray,
        normals: np.ndarray,
        dedup_radius: float = _DEDUP_RADIUS,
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

    def stop_ingest(self, timeout=5.0):
        """Stop the cloud consumer and wait for any in-flight map write."""
        self._stop_event.set()
        self._ingest_thread.join(timeout=float(timeout))
        if self._ingest_thread.is_alive():
            raise ShutdownIncomplete(
                'cloud_ingestion_did_not_stop_within_%.3fs' % float(timeout))

    def shutdown(self):
        self.stop_ingest(timeout=5.0)
