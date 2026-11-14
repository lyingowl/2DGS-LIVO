import json
from contextlib import nullcontext
import os
import threading
import math
from pathlib import Path
from typing import Any, Dict, List
from collections import deque

import numpy as np
import torch

from scene.gaussian_model import GaussianModel
from scene.dataset_readers import BasicPointCloud
from utils.camera_utils import Camera
from scene.pose_filter_utils import rotation_geodesic_deg, pose_filter_decision
from utils.image_identity import attach_identity


class ReplayRecorder:
    def __init__(self, replay_dir: str, fresh_session: bool = True):
        self.replay_dir = Path(replay_dir)
        self.keyframe_dir = self.replay_dir / 'keyframes'
        self.pointcloud_dir = self.replay_dir / 'pointclouds'
        self.manifest_path = self.replay_dir / 'manifest.jsonl'
        self._lock = threading.Lock()
        self._kf_index = 0
        self._pc_index = 0
        self.replay_dir.mkdir(parents=True, exist_ok=True)
        self.keyframe_dir.mkdir(parents=True, exist_ok=True)
        self.pointcloud_dir.mkdir(parents=True, exist_ok=True)

        # [T12] Write-side protection against manifest duplication.
        # Previously this recorder APPENDED to any existing manifest.jsonl, so
        # restarting a recording session into the same directory accumulated
        # duplicate (idx, type) entries (run_003 ended up with 1189 keyframe
        # entries for only 609 keyframe files).  A fresh recording session must
        # start from a clean manifest; the npz files are overwritten from idx 0
        # anyway, so a fresh manifest is consistent with the on-disk files and
        # no longer depends on the read-side dedup in `_load_manifest`.
        self._written_keys = set()          # (type, idx) written THIS session
        if fresh_session and self.manifest_path.exists():
            self.manifest_path.unlink()

    def _append_manifest(self, entry: Dict[str, Any]):
        key = (entry.get('type'), entry.get('idx'))
        if key in self._written_keys:
            raise RuntimeError(
                '[ReplayRecorder] duplicate manifest entry %r in the same '
                'recording session; refusing to write (call ReplayRecorder() '
                'fresh per session).' % (key,))
        self._written_keys.add(key)
        with open(self.manifest_path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')

    def save_keyframe(self, camera):
        with self._lock:
            idx = self._kf_index
            self._kf_index += 1
            path = self.keyframe_dir / f'{idx:06d}.npz'
            image_np = camera.original_image.detach().cpu().clamp(0.0, 1.0).permute(1, 2, 0).numpy()
            image_np = (image_np * 255.0).round().astype(np.uint8)
            pose = np.eye(4, dtype=np.float32)
            pose[:3, :3] = camera.R.T.astype(np.float32)
            pose[:3, 3] = np.asarray(camera.T, dtype=np.float32)
            payload = {
                'image': image_np,
                'pose': pose,
                'ts': np.float64(getattr(camera, 'ts', 0.0)),
                'header_ts': np.float64(getattr(camera, 'header_ts', getattr(camera, 'ts', 0.0))),
                'recv_ts': np.float64(getattr(camera, 'recv_ts', getattr(camera, 'ts', 0.0))),
                'lidar_depth_dt': np.float64(getattr(camera, 'lidar_depth_dt', float('inf'))),
                'lidar_cloud_ts': np.float64(getattr(camera, 'lidar_cloud_ts', float('nan'))),
                'lidar_query_ts': np.float64(getattr(camera, 'lidar_query_ts', float('nan'))),
                'fx': np.float32(getattr(camera, 'fx', 0.0)),
                'fy': np.float32(getattr(camera, 'fy', 0.0)),
                'cx': np.float32(getattr(camera, 'cx', 0.0)),
                'cy': np.float32(getattr(camera, 'cy', 0.0)),
                'calib_width': np.int32(getattr(camera, 'calib_width', image_np.shape[1])),
                'calib_height': np.int32(getattr(camera, 'calib_height', image_np.shape[0])),
                'image_width_input': np.int32(getattr(camera, 'image_width_input', image_np.shape[1])),
                'image_height_input': np.int32(getattr(camera, 'image_height_input', image_np.shape[0])),
                # [T-M1, plan 12.8.23.1 item 4] stable identity carried into the NPZ
                'image_md5': np.str_(getattr(camera, 'image_md5', '') or ''),
                'odom_header_ts': np.float64(getattr(camera, 'odom_header_ts', float('nan'))),
                'sync_delta_sec': np.float64(getattr(camera, 'sync_delta_sec', float('nan'))),
            }
            lidar_depth = getattr(camera, 'lidar_depth', None)
            if lidar_depth is not None:
                if isinstance(lidar_depth, torch.Tensor):
                    payload['lidar_depth'] = lidar_depth.detach().cpu().numpy().astype(np.float32)
                else:
                    payload['lidar_depth'] = np.asarray(lidar_depth, dtype=np.float32)
            if getattr(camera, 'input_provenance', None) is not None:
                from utils.tmr_boundary import provenance_of
                payload['input_provenance'] = np.array(json.dumps(provenance_of(camera)))
            np.savez_compressed(path, **payload)
            self._append_manifest({'type': 'keyframe', 'idx': idx, 'path': str(path.relative_to(self.replay_dir))})

    def save_pointcloud(self, pc_data: Dict[str, Any]):
        with self._lock:
            idx = self._pc_index
            self._pc_index += 1
            path = self.pointcloud_dir / f'{idx:06d}.npz'
            payload = {
                'xyz': np.asarray(pc_data['xyz'], dtype=np.float32),
                'rgb': np.asarray(pc_data['rgb'], dtype=np.float32),
                'normals': np.asarray(pc_data['normals'], dtype=np.float32),
                'count': np.int32(pc_data.get('count', len(pc_data['xyz']))),
                'ts': np.float64(pc_data.get('ts', 0.0)),
                'header_ts': np.float64(pc_data.get('header_ts', pc_data.get('ts', 0.0))),
                'recv_ts': np.float64(pc_data.get('recv_ts', pc_data.get('ts', 0.0))),
            }
            if pc_data.get('input_provenance') is not None:
                from utils.tmr_boundary import provenance_of
                payload['input_provenance'] = np.array(json.dumps(provenance_of(pc_data)))
            np.savez_compressed(path, **payload)
            self._append_manifest({'type': 'pointcloud', 'idx': idx, 'path': str(path.relative_to(self.replay_dir))})


def _load_manifest(replay_dir: str):
    manifest_path = Path(replay_dir) / 'manifest.jsonl'
    entries: List[Dict[str, Any]] = []
    if not manifest_path.exists():
        return entries
    with open(manifest_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            entries.append(json.loads(line))
    entries.sort(key=lambda x: (x.get('idx', 0), x.get('type', '')))
    # [T7/T0] Deduplicate by (idx, type) keeping the LAST occurrence.
    # run_003's manifest.jsonl accumulated TWO recording passes (the recorder
    # appends without truncating): 580 keyframes + 2005 pointclouds from the
    # first (aborted) pass, then 609 + 6913 from the second pass.  The npz
    # files on disk are the second pass's overwritten output, so keeping the
    # last manifest entry per (idx, type) makes positional slicing in
    # ReplayCameraProvider / ReplayPointCloudProvider select the intended
    # keyframes again (e.g. --replay_start_keyframe 201 → kf201, not kf~100).
    dedup: Dict[tuple, Dict[str, Any]] = {}
    for entry in entries:
        dedup[(entry.get('type'), entry.get('idx', 0))] = entry
    entries = sorted(dedup.values(),
                     key=lambda x: (x.get('idx', 0), x.get('type', '')))
    return entries


def replay_keyframe_time_range(replay_dir: str, start_keyframe: int = 0,
                               max_keyframes: int = 0):
    """Return the source-time extent of the selected replay keyframes."""
    records = []
    for entry in _load_manifest(replay_dir):
        if entry.get('type') != 'keyframe':
            continue
        path = Path(replay_dir) / entry['path']
        if not path.exists():
            continue
        with np.load(path, allow_pickle=False) as data:
            if 'ts' in data.files and np.isfinite(float(data['ts'])):
                records.append((int(entry.get('idx', len(records))), float(data['ts'])))
    records = [record for record in records if record[0] >= max(0, int(start_keyframe))]
    if max_keyframes > 0:
        records = records[:int(max_keyframes)]
    if not records:
        return None
    times = [record[1] for record in records]
    return min(times), max(times)


def filter_holdout_clouds(cloud_records, holdout_mode, holdout_times,
                          holdout_margin, stats):
    """[T7] Drop or neutralise replay point clouds co-timed with held-out frames.

    This is a pure function so the held-out isolation can be unit-tested on CPU
    without CUDA/ROS.  ``cloud_records`` is a list of dicts each containing
    'xyz' (used only for point counts here) and 'ts'.  ``holdout_mode``:
      'none'      – return input unchanged
      'exclude'   – remove clouds with |ts - holdout_ts| <= margin
      'neutral'   – keep geometry but overwrite 'rgb' with 0.5 (grey)
    Mutates ``stats`` (a dict) in place with count provenance.
    """
    if holdout_mode not in ('exclude', 'neutral') or not holdout_times:
        return cloud_records
    holdout_ts = np.asarray(list(holdout_times), dtype=np.float64)
    kept = []
    for record in cloud_records:
        ts = float(record.get('ts', float('nan')))
        is_holdout = np.isfinite(ts) and bool(np.any(np.abs(holdout_ts - ts) <= float(holdout_margin)))
        if not is_holdout:
            kept.append(record)
            continue
        if holdout_mode == 'exclude':
            stats['clouds_excluded'] += 1
            stats['points_excluded'] += int(record['xyz'].shape[0])
        else:
            record['rgb'] = np.full_like(np.asarray(record['rgb'], dtype=np.float32), 0.5, dtype=np.float32)
            stats['clouds_neutralised'] += 1
            stats['points_neutralised'] += int(record['xyz'].shape[0])
            kept.append(record)
    return kept


def _estimate_cameras_extent(cameras: list) -> float:
    if len(cameras) < 2:
        return 5.0
    centres = np.stack([c.camera_center.cpu().numpy() for c in cameras])
    centroid = centres.mean(axis=0)
    extent = float(np.linalg.norm(centres - centroid, axis=1).mean())
    return max(extent, 1.0)


def _keyframe_to_camera(record: Dict[str, Any], cam_id: int, replay_index: int = None) -> Camera:
    img_np = np.asarray(record['image'], dtype=np.uint8)
    img_h, img_w = img_np.shape[:2]
    fx = float(record.get('fx', 0.0))
    fy = float(record.get('fy', 0.0))
    has_principal_point = (record.get('cx') is not None
                           and record.get('cy') is not None)
    cx = float(record.get('cx', img_w * 0.5))
    cy = float(record.get('cy', img_h * 0.5))
    if fx <= 0.0:
        fx = float(img_w)
    if fy <= 0.0:
        fy = float(img_h)

    T_w2c = np.asarray(record['pose'], dtype=np.float32)
    R = T_w2c[:3, :3].T.astype(np.float32)
    T = T_w2c[:3, 3].astype(np.float32)
    gt_image = torch.from_numpy(img_np.astype(np.float32) / 255.0).permute(2, 0, 1)

    cam = Camera(
        colmap_id=cam_id,
        R=R,
        T=T,
        FoVx=2 * np.arctan(img_w / (2 * fx)),
        FoVy=2 * np.arctan(img_h / (2 * fy)),
        image=gt_image,
        gt_alpha_mask=None,
        image_name=f'frame_{cam_id:06d}',
        uid=cam_id,
        intrinsics=({'fx': fx, 'fy': fy, 'cx': cx, 'cy': cy,
                     'width': img_w, 'height': img_h}
                    if has_principal_point else None),
    )
    cam.ts = float(record.get('ts', 0.0))
    cam.input_provenance = record.get('input_provenance')
    cam.header_ts = float(record.get('header_ts', cam.ts))
    cam.recv_ts = float(record.get('recv_ts', cam.ts))
    cam.replay_index = int(cam_id if replay_index is None else replay_index)
    cam.local_index = int(cam_id)
    cam.frame_uid = int(cam.replay_index)
    cam.frame_name = f'frame_{cam.replay_index:06d}'
    cam.image_name = cam.frame_name
    # Oxford source provenance restored from the native NPZ record.  Legacy
    # recordings have no such fields and keep None here (no new requirement).
    _ox_uid = str(record.get('oxford_source_uid', '') or '')
    _ox_split = str(record.get('oxford_source_split', '') or '')
    cam.oxford_source_uid = _ox_uid or None
    cam.oxford_source_split = _ox_split or None
    cam.oxford_image_domain = str(record.get('oxford_image_domain', '') or '') or None
    cam.oxford_source_header_ns = int(record.get('oxford_source_header_ns', 0) or 0)
    cam.oxford_publication_ns = int(record.get('oxford_publication_ns', 0) or 0)
    cam.oxford_meta = ({'source_uid': cam.oxford_source_uid,
                        'split': cam.oxford_source_split,
                        'source_header_ns': cam.oxford_source_header_ns,
                        'publication_ns': cam.oxford_publication_ns,
                        'image_domain': cam.oxford_image_domain}
                       if cam.oxford_source_uid else None)
    cam.calib_width = int(record.get('calib_width', img_w))
    cam.calib_height = int(record.get('calib_height', img_h))
    cam.image_width_input = int(record.get('image_width_input', img_w))
    cam.image_height_input = int(record.get('image_height_input', img_h))
    if not has_principal_point:
        # Legacy recordings without a principal point keep their historical
        # attributes and the symmetric projection built above.
        cam.fx, cam.fy, cam.cx, cam.cy = fx, fy, cx, cy
    lidar_depth = record.get('lidar_depth', None)
    if lidar_depth is not None:
        cam.lidar_depth = torch.from_numpy(np.asarray(lidar_depth, dtype=np.float32)).cuda()
    cam.lidar_depth_dt = float(record.get('lidar_depth_dt', float('inf')))
    cam.lidar_cloud_ts = float(record.get('lidar_cloud_ts', float('nan')))
    cam.lidar_query_ts = float(record.get('lidar_query_ts', float('nan')))
    # [T-M1, plan 12.8.23.1 item 4] RGB MD5 + odometry-header passthrough.  Older
    # recordings have no odom_header_ts, so it stays NaN instead of being faked
    # from the image header; the MD5 is recomputed from the stored uint8 array,
    # which is the same byte string the live probe hashed.
    attach_identity(
        cam,
        image_np=img_np,
        odom_header_ts=(float(record['odom_header_ts'])
                        if 'odom_header_ts' in record and np.isfinite(float(record['odom_header_ts']))
                        else None),
    )
    recorded_md5 = str(record['image_md5']) if 'image_md5' in record else ''
    if recorded_md5 and recorded_md5 != cam.image_md5:
        raise ValueError(
            f'replay keyframe {record.get("frame_name", cam_id)}: stored image_md5 '
            f'{recorded_md5} does not match the recomputed digest {cam.image_md5}')
    return cam


class ReplayCameraProvider:
    def __init__(self, replay_dir: str, window_size: int = 32, test_every: int = 8, repeat: int = 1,
                 max_keyframes: int = 0, start_keyframe: int = 0,
                 max_pose_step_m: float = 0.0, max_pose_rot_deg: float = 0.0,
                 min_pose_step_m: float = 0.0, min_pose_rot_deg: float = 0.0,
                 ingest_every_n_iters: int = 0, frame_lifecycle=None,
                 evict_by_updates: bool = False, history_enabled=False,
                 history_directory=None, history_include_depth=False, r3_probe=None,
                 oxford_split_manifest=None):
        self._r3_probe = r3_probe
        self._oxford_split = None
        if oxford_split_manifest:
            from utils.oxford_source import Cam0SplitIndex
            self._oxford_split = Cam0SplitIndex.load(oxford_split_manifest)
        self.model_path = replay_dir
        self._repeat = max(1, int(repeat))
        self.cameras_extent = 5.0
        # [T-M1, plan 12.8.23.1 item 5] optional per-frame lifecycle recorder (None = OFF,
        # in which case this class behaves exactly as before).
        self._frame_lifecycle = frame_lifecycle
        # [T-M4, plan 12.8.23.4] window refresh policy, mirrored here so the policy
        # can be checked offline before it is spent on a live run.
        self._evict_by_updates = bool(evict_by_updates) and frame_lifecycle is not None
        # R1 gates the newly-added historical ownership. The pre-existing eager
        # _all_cameras replay source is unchanged and remains a documented limit.
        self._history = None
        if history_enabled:
            from utils.camera_history import CameraHistory
            self._history = CameraHistory(
                history_directory or os.path.join(replay_dir, 'camera_history'),
                include_depth=history_include_depth)
        self._train_cameras: List[Camera] = []
        self._test_cameras: List[Camera] = []
        # Incremental sliding-window mode flags and state
        self._ingest_every_n_iters = max(0, int(ingest_every_n_iters))
        self._window_size = int(window_size)
        self._max_pose_step_m = float(max_pose_step_m)
        self._max_pose_rot_deg = float(max_pose_rot_deg)
        self._min_pose_step_m = float(min_pose_step_m)
        self._min_pose_rot_deg = float(min_pose_rot_deg)
        self._load(replay_dir, window_size, test_every, max_keyframes, start_keyframe)

    def _load(self, replay_dir: str, window_size: int, test_every: int, max_keyframes: int, start_keyframe: int):
        entries = _load_manifest(replay_dir)
        cloud_times = []
        for entry in entries:
            if entry.get('type') != 'pointcloud':
                continue
            path = Path(replay_dir) / entry['path']
            if not path.exists():
                continue
            with np.load(path, allow_pickle=False) as data:
                cloud_times.append(float(data['ts']) if 'ts' in data.files else float('nan'))
        cloud_times = np.asarray([ts for ts in cloud_times if np.isfinite(ts)], dtype=np.float64)
        keyframe_records = []
        for entry in entries:
            if entry.get('type') != 'keyframe':
                continue
            path = Path(replay_dir) / entry['path']
            if not path.exists():
                continue
            with np.load(path, allow_pickle=False) as data:
                record = {k: data[k] for k in data.files}
                record['replay_index'] = int(entry.get('idx', len(keyframe_records)))
                # Older recordings lack per-keyframe timing metadata.  Recover
                # a conservative nearest-cloud offset from the manifest so the
                # same depth gate protects offline replay experiments.
                if 'lidar_depth_dt' not in record and len(cloud_times) and 'ts' in record:
                    record['lidar_depth_dt'] = np.float64(np.min(np.abs(cloud_times - float(record['ts']))))
            keyframe_records.append(record)

        # Oxford profile: re-derive from the official manifest, never trust a
        # stored split label.  in and out are both test; unknown is rejected.
        if self._oxford_split is not None:
            kept = []
            rejected = 0
            for record in keyframe_records:
                uid = str(record.get('oxford_source_uid', '') or '')
                split, _reason = self._oxford_split.classify(uid)
                record['oxford_source_split'] = split
                if split != 'train':
                    rejected += 1
                    continue
                kept.append(record)
            keyframe_records = kept
            print(f'[ReplayCameraProvider] oxford split filter: kept={len(kept)} rejected={rejected}')
        start_keyframe = max(0, int(start_keyframe))
        if start_keyframe > 0:
            keyframe_records = keyframe_records[start_keyframe:]
        if max_keyframes > 0:
            keyframe_records = keyframe_records[:int(max_keyframes)]
        cameras = [
            _keyframe_to_camera(record, idx, int(record.get('replay_index', idx)))
            for idx, record in enumerate(keyframe_records)
        ]
        self._all_cameras = cameras  # full ordered list (for incremental mode)
        if self._ingest_every_n_iters > 0:
            # Incremental sliding-window mode: start empty, feed frames via advance().
            self._replay_cursor = 0
            self._prev_center = None
            self._prev_w2c_R = None
            self._last_ingest_iter = 0
            self._window = deque(maxlen=window_size if window_size > 0 else None)
            self._train_cameras = list(self._window)  # empty initially
            self._test_every = int(test_every)
            # Populated dynamically in advance() as frames stream in, so test
            # coverage tracks how far ingestion has actually progressed instead
            # of sampling from the full (mostly untrained) keyframe sequence.
            self._test_cameras = []
            # Bootstrap extent from the frames that will actually populate the
            # first window, not the full trajectory: create_from_pcd() bakes
            # this into gaussians.spatial_lr_scale once and never updates it,
            # while every later densify_and_prune() call uses the live,
            # window-scale self.cameras_extent recomputed in advance(). Seeding
            # from the full trajectory left those two permanently on different
            # scale regimes (measured up to ~7x apart on real replay data for
            # small windows), so use the same local-window extent estimator here.
            initial_window = cameras[:window_size] if window_size > 0 else cameras
            if self._r3_probe is not None:
                # This initial extent is bootstrap input too. Unobserved/future
                # poses must not contribute even before the first advance().
                initial_window = [cam for cam in initial_window
                                  if self._r3_probe.ledger.classify('rgb', cam)['status'] == 'admitted']
            self.cameras_extent = _estimate_cameras_extent(initial_window)
        else:
            # Static snapshot mode. Hold out test frames from within the same
            # slice used for training so test PSNR measures same-distribution
            # generalization rather than extrapolation to an untrained range.
            train_slice = cameras[-window_size:] if window_size > 0 else cameras
            static_test = [cam for i, cam in enumerate(train_slice) if test_every > 0 and (i + 1) % test_every == 0]
            static_train = [cam for i, cam in enumerate(train_slice) if not (test_every > 0 and (i + 1) % test_every == 0)]
            if self._r3_probe is not None:
                # Freeze the original source split before boundary filtering;
                # rejecting a frame never shifts a later train/test identity.
                static_train = [cam for cam in static_train if self._r3_probe.ledger.admit('rgb', cam)]
                static_test = [cam for cam in static_test if self._r3_probe.ledger.admit('rgb', cam)]
                accepted = {id(cam) for cam in static_train + static_test}
                train_slice = [cam for cam in train_slice if id(cam) in accepted]
            self._train_cameras = static_train * self._repeat
            self._test_cameras = static_test
            if self._r3_probe is not None:
                with self._r3_probe.map_lock:
                    for cam in static_train:
                        self._r3_probe.accept_camera(cam, 'train')
                        if self._frame_lifecycle is not None:
                            self._frame_lifecycle.note_entry(cam, 0, 'train')
                    for cam in static_test:
                        self._r3_probe.accept_camera(cam, 'test')
                        if self._frame_lifecycle is not None:
                            self._frame_lifecycle.note_holdout(cam, 0)
            if self._history is not None:
                for cam in static_train:
                    self._history.add(cam, 'train')
            # Same fix as the incremental branch above: extent must match the
            # slice actually trained on (train_slice), not the full sequence.
            self.cameras_extent = _estimate_cameras_extent(train_slice)
        print(f'[ReplayCameraProvider] loaded_keyframes={len(cameras)} train_slots={len(self._train_cameras)} test={len(self._test_cameras)} extent={self.cameras_extent:.4f}')
        if cameras:
            centres = np.stack([c.camera_center.cpu().numpy() for c in cameras])
            print(f'[ReplayCameraProvider] camera_center min={centres.min(axis=0)} max={centres.max(axis=0)} first={centres[0]} last={centres[-1]}')

    def get_train_cameras(self, scale: float = 1.0):
        if self._ingest_every_n_iters > 0:
            return list(self._window)
        return list(self._train_cameras)

    def get_test_cameras(self, scale: float = 1.0):
        return list(self._test_cameras)

    def get_history_train_cameras(self, scale: float = 1.0):
        if self._history is None:
            raise RuntimeError('full replay history was not enabled')
        from utils.camera_history import CameraHistoryView
        return CameraHistoryView(self._history)

    def sample_history_train_camera(self, randint):
        if self._history is None:
            raise RuntimeError('history replay requires complete disk history')
        exclude = tuple(self._history.uid(c) for c in self.get_train_cameras())
        uid = self._history.sample_uid(exclude, randint)
        return self._history.camera(uid) if uid is not None else None

    def get_cameras_by_uids(self, uids):
        """Fixed review set: the cameras with these frame_uids, in the given order.

        Replay loads every keyframe up front, so a frame can be scored even when it
        has not entered the window yet (or left it long ago).  That is what makes a
        same-UID comparison across reset/prune phases possible at all.
        """
        wanted = [int(u) for u in uids]
        by_uid = {int(c.frame_uid): c for c in self._all_cameras}
        return [by_uid[u] for u in wanted if u in by_uid]

    def wait_for_first_frame(self, timeout: float = 30.0) -> bool:
        if self._ingest_every_n_iters > 0:
            # Incremental mode starts empty and fills via advance(); the training
            # loop already tolerates an empty window (it sleeps and retries).
            return len(self._all_cameras) > 0
        return len(self._train_cameras) > 0

    def advance(self, iteration: int):
        probe = getattr(self, '_r3_probe', None)
        with (probe.map_lock if probe is not None else nullcontext()):
            return self._advance_locked(iteration)

    def _advance_locked(self, iteration: int):
        """Incremental sliding-window ingest. No-op in static mode.

        Every ``ingest_every_n_iters`` training iterations, feed the next replay
        keyframe into the window (deque with maxlen=window_size, so oldest evicts
        automatically), applying the same pose-jump / low-motion filter the online
        CameraProvider uses (shared scene/pose_filter_utils).

        Returns the timestamp of the newly ingested frame (if any), or None.
        """
        if self._ingest_every_n_iters <= 0:
            return None
        if self._replay_cursor >= len(self._all_cameras):
            return None
        if iteration - self._last_ingest_iter < self._ingest_every_n_iters:
            return None
        self._last_ingest_iter = iteration
        # [S2.1] Observability for the sliding-window experiment (plan §8.2
        # experiment task 3): record window entry/exit events so摄取尖峰 can be
        # attributed to frame entry/exit vs densify.  Only active in incremental
        # mode (ingest_every_n_iters > 0); static replay / online paths untouched.
        evicted = None
        # Try to ingest exactly one frame that passes the pose filter; if a frame
        # is rejected, advance the cursor and keep trying so we never stall.
        while self._replay_cursor < len(self._all_cameras):
            cam = self._all_cameras[self._replay_cursor]
            replay_idx = self._replay_cursor
            self._replay_cursor += 1
            if self._r3_probe is not None and not self._r3_probe.offer('rgb', cam):
                if self._r3_probe.ledger.classify('rgb',cam)['status'] == 'future':
                    self._replay_cursor -= 1
                    return None
                continue
            if self._test_every > 0 and (replay_idx + 1) % self._test_every == 0:
                # Divert this frame to the held-out test set instead of training
                # on it, so test coverage never outruns actual ingestion progress.
                self._test_cameras.append(cam)
                if self._r3_probe is not None:
                    self._r3_probe.accept_camera(cam, 'test')
                if self._frame_lifecycle is not None:
                    self._frame_lifecycle.note_holdout(cam, iteration)
                print('[ReplayCameraProvider][S2.1] iter=%d test_holdout frame_%06d (cursor %d)'
                      % (iteration, replay_idx, replay_idx))
                continue
            cur_center = cam.camera_center.detach().cpu().numpy().copy()
            cur_w2c_R = cam.R.T.astype(np.float64)
            keep = True
            if self._prev_center is not None:
                step = float(np.linalg.norm(cur_center - self._prev_center))
                rot_deg = (rotation_geodesic_deg(self._prev_w2c_R, cur_w2c_R)
                           if self._prev_w2c_R is not None else 0.0)
                keep, _reason = pose_filter_decision(
                    step, rot_deg,
                    max_pose_step_m=self._max_pose_step_m,
                    max_pose_rot_deg=self._max_pose_rot_deg,
                    min_pose_step_m=self._min_pose_step_m,
                    min_pose_rot_deg=self._min_pose_rot_deg,
                )
            if not keep:
                # dropped by filter; try the next frame in the same advance() call
                continue
            if len(self._window) > 0 and len(self._window) >= self._window_size:
                evicted = None
                if self._evict_by_updates:
                    evicted = self._frame_lifecycle.most_updated(list(self._window))
                    if evicted is not None:
                        self._window.remove(evicted)
                if evicted is None:
                    evicted = self._window[0]
            self._window.append(cam)
            if self._r3_probe is not None:
                self._r3_probe.accept_camera(cam, 'train')
            if self._history is not None:
                self._history.add(cam, 'train')
            if self._frame_lifecycle is not None:
                if evicted is not None:
                    self._frame_lifecycle.note_exit(evicted, iteration, 'evicted')
                self._frame_lifecycle.note_entry(cam, iteration, 'train')
            self._prev_center = cur_center
            self._prev_w2c_R = cur_w2c_R
            # Recompute extent from the current window once it has enough frames.
            if len(self._window) >= 2:
                self.cameras_extent = _estimate_cameras_extent(list(self._window))
            print('[ReplayCameraProvider][S2.1] iter=%d frame_%06d (cursor %d) window=%d%s'
                  % (iteration, replay_idx, replay_idx, len(self._window),
                     (' evicted_frame_%06d' % evicted.replay_index) if evicted is not None else ''))
            # Return the timestamp of the newly ingested frame for prequential point cloud ingestion
            return float(cam.ts) if hasattr(cam, 'ts') else None
        return None

    def shutdown(self):
        if self._history is not None:
            self._history.close()


class ReplayPointCloudProvider:
    def __init__(self, replay_dir: str, gaussians: GaussianModel, gaussians_lock: threading.Lock, cameras_extent_fn, opt, slam_args=None,
                 max_pointclouds: int = 0, start_pointcloud: int = 0, skip_bootstrap: bool = False,
                 prequential_mode: bool = False, first_camera_ts: float = None,
                 model_initialized: bool = False, oxford_split_manifest=None):
        self._r3_probe = getattr(gaussians, '_r3_probe', getattr(slam_args, '_r3_probe', None))
        self._oxford_split = None
        self.oxford_filtered_clouds = 0
        self.oxford_cloud_meta = []
        if oxford_split_manifest:
            from utils.oxford_source import Cam0SplitIndex
            self._oxford_split = Cam0SplitIndex.load(oxford_split_manifest)
        self.gaussians = gaussians
        self._lock = gaussians_lock
        self._cameras_extent_fn = cameras_extent_fn
        self._opt = opt
        self._initialized = bool(model_initialized)
        self._model_initialized = bool(model_initialized)
        self._enable_online_extend = not bool(getattr(slam_args, "freeze_map_after_bootstrap", False))
        self._skip_bootstrap = bool(skip_bootstrap)
        self._prequential_mode = bool(prequential_mode)
        self._first_camera_ts = first_camera_ts
        self._pending_clouds = []
        self._r3_deferred_clouds = []
        self._last_advance_ts = first_camera_ts if first_camera_ts is not None else 0.0
        self._slam_args = slam_args
        self._load(replay_dir, slam_args, max_pointclouds, start_pointcloud)

    def _sample_pointcloud(self, xyz: np.ndarray, rgb: np.ndarray, normals: np.ndarray, extent: float, slam_args=None):
        if len(xyz) == 0:
            return xyz, rgb, normals
        enable_sampling = True if slam_args is None else not bool(getattr(slam_args, 'disable_pointcloud_sampling', False))
        if not enable_sampling:
            return xyz, rgb, normals

        voxel_size = float(getattr(slam_args, 'pointcloud_voxel_size', 0.05) if slam_args is not None else 0.05)
        if voxel_size <= 0:
            voxel_size = max(0.02, 0.01 * float(extent))

        voxel_keys = np.floor(xyz / voxel_size).astype(np.int32)
        structured = np.ascontiguousarray(voxel_keys).view(np.dtype((np.void, voxel_keys.dtype.itemsize * 3)))
        _, keep_indices = np.unique(structured, return_index=True)
        keep_indices.sort()
        xyz = xyz[keep_indices]
        rgb = rgb[keep_indices]
        normals = normals[keep_indices]
        if len(xyz) == 0:
            return xyz, rgb, normals

        center = np.median(xyz, axis=0, keepdims=True)
        dist = np.linalg.norm(xyz - center, axis=1)
        q_mid = float(np.quantile(dist, 0.5)) if len(dist) > 1 else float(dist[0])
        q_far = float(np.quantile(dist, 0.85)) if len(dist) > 1 else float(dist[0])
        near_keep = float(getattr(slam_args, 'pointcloud_near_keep_prob', 1.0) if slam_args is not None else 1.0)
        mid_keep = float(getattr(slam_args, 'pointcloud_mid_keep_prob', 0.6) if slam_args is not None else 0.6)
        far_keep = float(getattr(slam_args, 'pointcloud_far_keep_prob', 0.3) if slam_args is not None else 0.3)
        gray_keep = float(getattr(slam_args, 'pointcloud_gray_keep_prob', 0.5) if slam_args is not None else 0.5)
        gray_std = float(getattr(slam_args, 'pointcloud_gray_std_thresh', 0.01) if slam_args is not None else 0.01)

        keep_prob = np.full(len(xyz), far_keep, dtype=np.float32)
        keep_prob[dist <= q_mid] = near_keep
        keep_prob[(dist > q_mid) & (dist <= q_far)] = mid_keep
        channel_std = np.std(rgb, axis=1)
        keep_prob[channel_std <= gray_std] *= gray_keep
        keep_prob = np.clip(keep_prob, 0.0, 1.0)
        if np.all(keep_prob <= 0.0):
            keep_prob[np.argmax(dist)] = 1.0
        rng = np.random.default_rng(0)
        keep_mask = rng.random(len(xyz)) < keep_prob
        if not np.any(keep_mask):
            keep_mask[np.argmax(keep_prob)] = True
        return xyz[keep_mask], rgb[keep_mask], normals[keep_mask]

    def _load(self, replay_dir: str, slam_args=None, max_pointclouds: int = 0, start_pointcloud: int = 0):
        entries = _load_manifest(replay_dir)
        time_range = getattr(slam_args, 'replay_pointcloud_time_range', None) if slam_args is not None else None
        margin = float(getattr(slam_args, 'replay_pointcloud_time_margin_sec', 0.2) if slam_args is not None else 0.2)
        clouds = []
        oxford_rejected = 0
        for entry in entries:
            if entry.get('type') != 'pointcloud':
                continue
            path = Path(replay_dir) / entry['path']
            if not path.exists():
                continue
            with np.load(path, allow_pickle=False) as data:
                record = {k: data[k] for k in data.files}
                # Oxford replay cloud ``ts`` was historically the bridge
                # publication clock.  The sidecar reference is the actual
                # processing state time used to match cameras; use it when
                # present, without rewriting the recorded NPZ.
                _ref_ns = int(record.get('oxford_reference_ns', 0) or 0)
                cloud_ts = (float(_ref_ns) / 1e9 if _ref_ns > 0
                            else float(record.get('ts', float('nan'))))
                if _ref_ns > 0:
                    record['ts'] = np.float64(cloud_ts)
                    record['header_ts'] = np.float64(cloud_ts)
                if time_range is not None and np.isfinite(cloud_ts):
                    if cloud_ts < time_range[0] - margin or cloud_ts > time_range[1] + margin:
                        continue
                if self._oxford_split is not None:
                    uid = str(record.get('oxford_color_source_uid', '') or '')
                    split, _reason = self._oxford_split.classify(uid)
                    record['oxford_color_source_split'] = split
                    if split != 'train':
                        oxford_rejected += 1
                        continue
                clouds.append(record)
        if self._oxford_split is not None:
            self.oxford_filtered_clouds = oxford_rejected
            self.oxford_cloud_meta = [
                {'source_uid': str(c.get('oxford_source_uid', '') or ''),
                 'color_source_uid': str(c.get('oxford_color_source_uid', '') or ''),
                 'color_source_split': str(c.get('oxford_color_source_split', '') or '')}
                for c in clouds]
            print(f'[ReplayPointCloudProvider] oxford split filter: rejected={oxford_rejected}')
        start_pointcloud = max(0, int(start_pointcloud))
        if start_pointcloud > 0:
            clouds = clouds[start_pointcloud:]
        if max_pointclouds > 0:
            clouds = clouds[:int(max_pointclouds)]

        # [T7] Held-out/init pointcloud isolation.
        # holdout_mode in {'none','exclude','neutral'}.  For 'exclude' drop any
        # cloud within holdout_margin of a held-out frame timestamp; for
        # 'neutral' keep the geometry but set its RGB to neutral grey (0.5) so
        # the same-time colour cannot leak into the initial SH.  Counts are
        # recorded on the instance for provenance (also surfaced in the log).
        holdout_mode = str(getattr(slam_args, 'replay_holdout_cloud_mode', 'none') if slam_args is not None else 'none').lower()
        holdout_times = list(getattr(slam_args, 'replay_holdout_cloud_times', []) or []) if slam_args is not None else []
        holdout_margin = float(getattr(slam_args, 'replay_holdout_cloud_margin_sec', 0.2) if slam_args is not None else 0.2)
        self.holdout_isolation = {
            'mode': holdout_mode,
            'margin_sec': holdout_margin,
            'n_holdout_timestamps': len(holdout_times),
            'clouds_before': len(clouds),
            'clouds_excluded': 0,
            'clouds_neutralised': 0,
            'points_before': int(sum(c['xyz'].shape[0] for c in clouds)),
            'points_excluded': 0,
            'points_neutralised': 0,
            'holdout_timestamps': holdout_times,
        }
        if holdout_mode in ('exclude', 'neutral') and holdout_times:
            clouds = filter_holdout_clouds(
                clouds, holdout_mode, holdout_times, holdout_margin,
                self.holdout_isolation,
            )
            self.holdout_isolation['clouds_after'] = len(clouds)
            self.holdout_isolation['points_after'] = int(sum(c['xyz'].shape[0] for c in clouds))
        if not clouds:
            self._initialized = True
            return

        if self._r3_probe is not None:
            safe = []
            with self._r3_probe.map_lock:
                for cloud in clouds:
                    if self._r3_probe.ledger.classify('cloud', cloud)['status'] == 'admitted':
                        safe.append(cloud)
                    elif self._r3_probe.ledger.classify('cloud',cloud)['status'] == 'future':
                        self._r3_deferred_clouds.append(cloud)
                    else:
                        self._r3_probe.ledger.admit('cloud', cloud)
            clouds = safe

        # [Q1-prequential] Split clouds: bootstrap only uses clouds before first camera.
        if self._prequential_mode and self._first_camera_ts is not None:
            bootstrap_clouds = [c for c in clouds if float(c.get('ts', float('nan'))) <= self._first_camera_ts]
            self._pending_clouds = sorted(
                [c for c in clouds if float(c.get('ts', float('nan'))) > self._first_camera_ts],
                key=lambda x: float(x.get('ts', 0.0))
            )
            print(f'[ReplayPointCloudProvider] prequential_mode=True: bootstrap_clouds={len(bootstrap_clouds)} '
                  f'pending_clouds={len(self._pending_clouds)} first_camera_ts={self._first_camera_ts:.3f}')
            clouds = bootstrap_clouds

        if not clouds:
            print('[ReplayPointCloudProvider] No clouds for bootstrap (prequential mode); '
                  'will extend on first advance.')
            self._initialized = True
            return

        if self._r3_probe is not None:
            with self._r3_probe.map_lock:
                clouds = [c for c in clouds if self._r3_probe.ledger.admit('cloud', c)]

        xyz = np.concatenate([np.asarray(c['xyz'], dtype=np.float32) for c in clouds], axis=0)
        rgb = np.concatenate([np.asarray(c['rgb'], dtype=np.float32) for c in clouds], axis=0)
        normals = np.concatenate([np.asarray(c['normals'], dtype=np.float32) for c in clouds], axis=0)
        extent = float(self._cameras_extent_fn())
        raw_count = len(xyz)
        raw_min = xyz.min(axis=0)
        raw_max = xyz.max(axis=0)
        xyz, rgb, normals = self._sample_pointcloud(xyz, rgb, normals, extent, slam_args=slam_args)
        iso = self.holdout_isolation
        print(f'[ReplayPointCloudProvider] loaded_pointclouds={len(clouds)} raw_points={raw_count} sampled_points={len(xyz)} extent={extent:.4f} time_range={time_range} margin={margin:.3f}')
        print(f'[ReplayPointCloudProvider] holdout_isolation mode={iso["mode"]} clouds_before={iso["clouds_before"]} '
              f'excluded={iso["clouds_excluded"]}/{iso["points_excluded"]}pts neutralised={iso["clouds_neutralised"]}/{iso["points_neutralised"]}pts '
              f'clouds_after={iso.get("clouds_after", iso["clouds_before"] - iso["clouds_excluded"])}')
        print(f'[ReplayPointCloudProvider] xyz raw_min={raw_min} raw_max={raw_max}')
        if len(xyz) > 0:
            print(f'[ReplayPointCloudProvider] xyz sampled_min={xyz.min(axis=0)} sampled_max={xyz.max(axis=0)}')
        if len(xyz) == 0:
            self._initialized = True
            return

        # C-15.2-a: eval_only mode must NOT re-bootstrap gaussians (that would
        # overwrite the checkpoint-restored weights with a fresh point-cloud
        # init).  Skip bootstrap and only mark initialized.
        if self._skip_bootstrap:
            print('[ReplayPointCloudProvider] skip_bootstrap=True: keeping '
                  'checkpoint-restored gaussians (eval_only)', flush=True)
            self._initialized = True
            return

        if self._model_initialized:
            # Resume uses normal append/dedup/freeze semantics, preserving the
            # restored parameters, Adam state and cycle statistics.
            if self._enable_online_extend:
                self._extend_sampled(xyz, rgb, normals, extent)
            return

        with self._lock:
            pcd = BasicPointCloud(points=xyz.astype(np.float32), colors=rgb.astype(np.float32), normals=normals.astype(np.float32))
            scale_multiplier = float(getattr(slam_args, 'init_scale_multiplier', 1.0) if slam_args is not None else 1.0)
            self.gaussians.create_from_pcd(pcd, extent, scale_multiplier=scale_multiplier)
            self.gaussians.training_setup(slam_args if slam_args is not None else self._opt)
            self._initialized = True

    def r3_retry_deferred(self):
        probe = self._r3_probe
        if probe is None or not self._r3_deferred_clouds:
            return
        with self._lock:
            while self._r3_deferred_clouds:
                cloud = self._r3_deferred_clouds[0]
                if (self._prequential_mode and probe.ledger.classify('cloud',cloud)['status'] == 'admitted'
                        and float(cloud.get('ts',float('inf'))) > self._last_advance_ts):
                    return
                if not probe.offer('cloud',cloud):
                    return
                self._r3_deferred_clouds.pop(0)
                xyz,rgb,normals = (np.asarray(cloud[key],dtype=np.float32) for key in ('xyz','rgb','normals'))
                extent=float(self._cameras_extent_fn())
                xyz,rgb,normals=self._sample_pointcloud(xyz,rgb,normals,extent,slam_args=self._slam_args)
                if not len(xyz):
                    continue
                if self.gaussians.get_xyz.numel()==0:
                    pcd=BasicPointCloud(points=xyz,colors=rgb,normals=normals)
                    self.gaussians.create_from_pcd(pcd,extent)
                    self.gaussians.training_setup(self._slam_args if self._slam_args is not None else self._opt)
                    self._initialized=True
                elif self._enable_online_extend:
                    self._extend_sampled(xyz,rgb,normals,extent)

    def is_initialized(self) -> bool:
        return self._initialized

    def wait_for_init(self, timeout: float = 60.0) -> bool:
        return self._initialized

    def advance(self, current_frame_ts: float):
        self._last_advance_ts = current_frame_ts
        """Prequential point cloud ingestion: extend map with clouds up to current_frame_ts.

        Only active when prequential_mode=True. Called by ReplayCameraProvider.advance()
        after each new frame is ingested into the training window.
        """
        if (self._skip_bootstrap or not self._enable_online_extend
                or not self._prequential_mode or not self._pending_clouds):
            return
        if not self._initialized:
            return

        # Find clouds with ts <= current_frame_ts that haven't been ingested yet
        to_ingest = []
        remaining = []
        for c in self._pending_clouds:
            cloud_ts = float(c.get('ts', float('nan')))
            if np.isfinite(cloud_ts) and cloud_ts <= current_frame_ts:
                to_ingest.append(c)
            else:
                remaining.append(c)

        if not to_ingest:
            return

        self._pending_clouds = remaining
        if self._r3_probe is not None:
            with self._r3_probe.map_lock:
                to_ingest = [c for c in to_ingest if self._r3_probe.ledger.admit('cloud', c)]
            if not to_ingest:
                return
        xyz = np.concatenate([np.asarray(c['xyz'], dtype=np.float32) for c in to_ingest], axis=0)
        rgb = np.concatenate([np.asarray(c['rgb'], dtype=np.float32) for c in to_ingest], axis=0)
        normals = np.concatenate([np.asarray(c['normals'], dtype=np.float32) for c in to_ingest], axis=0)
        extent = float(self._cameras_extent_fn())
        raw_count = len(xyz)
        xyz, rgb, normals = self._sample_pointcloud(xyz, rgb, normals, extent, slam_args=self._slam_args)

        print(f'[ReplayPointCloudProvider.advance] frame_ts={current_frame_ts:.3f} '
              f'ingested_clouds={len(to_ingest)} raw_points={raw_count} sampled_points={len(xyz)} '
              f'pending_clouds={len(self._pending_clouds)}')

        if len(xyz) == 0:
            return

        self._extend_sampled(xyz, rgb, normals, extent)

    def _extend_sampled(self, xyz, rgb, normals, extent):
        """Append to an initialized map without resetting optimizer/cycle state."""
        # Deduplicate and extend (simplified version of PointCloudProvider._extend)
        with self._lock:
            existing_xyz = self.gaussians.get_xyz.detach().cpu().numpy()
            new_xyz, new_rgb, new_nrm = self._simple_deduplicate(existing_xyz, xyz, rgb, normals)

            if len(new_xyz) == 0:
                print(f'[ReplayPointCloudProvider.advance] No novel points after dedup.')
                return

            pcd_new = BasicPointCloud(
                points=new_xyz.astype(np.float32),
                colors=new_rgb.astype(np.float32),
                normals=new_nrm.astype(np.float32),
            )

            # Use the same training_setup_args that bootstrap used
            training_args = self._slam_args if self._slam_args is not None else self._opt
            self.gaussians.extend_xyz(pcd_new, extent, training_args)
            print(f'[ReplayPointCloudProvider.advance] Extended with {len(new_xyz)} new points '
                  f'(total {self.gaussians.get_xyz.shape[0]})')

    def _simple_deduplicate(self, existing: np.ndarray, incoming: np.ndarray,
                           rgb: np.ndarray, normals: np.ndarray, dedup_radius: float = 0.05):
        """Simplified deduplication using voxel hashing (vectorized, no 3x3x3 neighborhood)."""
        if len(existing) == 0:
            return incoming, rgb, normals

        voxel_size = dedup_radius

        def quantize(pts):
            return np.floor(pts / voxel_size).astype(np.int32)

        exist_keys = quantize(existing)
        incom_keys = quantize(incoming)

        def encode_struct(keys):
            c = np.ascontiguousarray(keys.astype(np.int32))
            return c.view(np.dtype((np.void, 12)))  # 12 = 3 * int32

        exist_codes = encode_struct(exist_keys)
        incom_codes = encode_struct(incom_keys)

        keep_mask = (~np.isin(incom_codes, exist_codes)).ravel()

        if not keep_mask.any():
            return (np.zeros((0, 3), dtype=np.float32),
                    np.zeros((0, 3), dtype=np.float32),
                    np.zeros((0, 3), dtype=np.float32))
        return incoming[keep_mask], rgb[keep_mask], normals[keep_mask]

    def shutdown(self):
        return None
