"""Bounded recorder for the frozen-A6 replay format.

The recorder is fed *after* the bridge's image preprocessing and Oxford
source/test gate, but *before* the keyframe/cloud queues are consumed by the
training selectors.  It therefore records the actual post-warp 320x240 stream
without treating CameraProvider's accepted subset as the input stream.

On-disk layout is exactly the frozen A6 layout:
    manifest.jsonl
    keyframes/000000.npz
    pointclouds/000000.npz

The image is uint8 RGB (lossless inside compressed NPZ), never JPEG.  The
native replay reader is the compatibility authority; extra Oxford fields are
ignored by older readers.
"""
import hashlib
import json
import os
import shutil
import threading
from pathlib import Path

import numpy as np

from utils.oxford_source import REPLAY_SCHEMA

CHUNK_LIMIT_ATOM = 1 << 20


class ReplayBudgetError(RuntimeError):
    """The replay would exceed the real storage budget; stop, do not disable."""


def _tree_bytes(path):
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for name in files:
                try:
                    total += os.path.getsize(os.path.join(root, name))
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _image_md5(image_np):
    arr = np.asarray(image_np, dtype=np.uint8)
    return hashlib.md5(arr.tobytes()).hexdigest()


class OxfordReplayRecorder:
    def __init__(self, replay_dir, split_index=None, max_bytes=12 * (1 << 30),
                 fresh_session=True, budget_root=None,
                 total_cap_bytes=14 * (1 << 30), reserve_bytes=512 * (1 << 20),
                 log_reserve_bytes=64 * (1 << 20),
                 min_free_bytes=4 * (1 << 30)):
        self.replay_dir = Path(replay_dir)
        self.keyframe_dir = self.replay_dir / 'keyframes'
        self.pointcloud_dir = self.replay_dir / 'pointclouds'
        self.manifest_path = self.replay_dir / 'manifest.jsonl'
        self._lock = threading.Lock()
        self._kf_index = 0
        self._pc_index = 0
        self._bytes_written = 0
        self._manifest_bytes = 0
        self._disabled = False
        self._incomplete = False
        self._split_index = split_index
        self.replay_dir.mkdir(parents=True, exist_ok=True)
        self.keyframe_dir.mkdir(parents=True, exist_ok=True)
        self.pointcloud_dir.mkdir(parents=True, exist_ok=True)
        if fresh_session and self.manifest_path.exists():
            self.manifest_path.unlink()
        root = Path(budget_root) if budget_root else self.replay_dir.parent
        self._used_at_start = _tree_bytes(root)
        free = shutil.disk_usage(self.replay_dir).free
        self._free_at_start = int(free)
        self._reserve_bytes = int(reserve_bytes)
        self._log_reserve_bytes = int(log_reserve_bytes)
        self._min_free_bytes = int(min_free_bytes)
        if free < self._min_free_bytes:
            self._incomplete = True
            raise ReplayBudgetError(
                'free space %d < required %d' % (free, self._min_free_bytes))
        # The 512 MiB reserve protects BOTH the 14 GiB total and filesystem free;
        # a separate log/manifest reserve covers growth and temporary files.
        allowed = int(min(int(max_bytes),
                          int(total_cap_bytes) - self._used_at_start - self._reserve_bytes - self._log_reserve_bytes,
                          free - self._reserve_bytes - self._log_reserve_bytes))
        if allowed <= 0:
            self._incomplete = True
            self._max_bytes = 0
            raise ReplayBudgetError(
                'no replay budget: used=%d cap=%d free=%d reserve=%d log_reserve=%d'
                % (self._used_at_start, int(total_cap_bytes), free,
                   int(reserve_bytes), int(log_reserve_bytes)))
        self._max_bytes = allowed
        self._total_cap_bytes = int(total_cap_bytes)
        self._stats = dict(keyframes=0, clouds=0, bytes=0, disabled=0,
                           unknown_or_test_rejected=0, write_errors=0,
                           incomplete=0, budget_bytes=self._max_bytes,
                           used_at_start=self._used_at_start,
                           free_at_start=self._free_at_start,
                           log_reserve_bytes=self._log_reserve_bytes,
                           min_free_bytes=self._min_free_bytes)

    def _precheck(self, raw_bytes):
        if self._incomplete:
            raise ReplayBudgetError('replay recorder is incomplete')
        free = shutil.disk_usage(self.replay_dir).free
        if (self._bytes_written + self._manifest_bytes + int(raw_bytes) > self._max_bytes or
                free - int(raw_bytes) < self._reserve_bytes + self._log_reserve_bytes):
            self._incomplete = True
            self._stats['incomplete'] = 1
            raise ReplayBudgetError(
                'replay budget exceeded before write: written=%d raw=%d max=%d free=%d'
                % (self._bytes_written, int(raw_bytes), self._max_bytes, free))

    def _commit_npz(self, path, payload):
        raw = int(sum(np.asarray(v).nbytes for v in payload.values()))
        self._precheck(raw)
        tmp = path.with_name(path.stem + '.tmp.npz')
        try:
            np.savez_compressed(tmp, **payload)
            size = os.path.getsize(tmp)
            free = shutil.disk_usage(self.replay_dir).free
            if (self._bytes_written + self._manifest_bytes + size > self._max_bytes or
                    free - size < self._reserve_bytes + self._log_reserve_bytes):
                self._incomplete = True
                self._stats['incomplete'] = 1
                raise ReplayBudgetError(
                    'replay budget exceeded at commit: written=%d file=%d max=%d free=%d'
                    % (self._bytes_written, size, self._max_bytes, free))
            os.replace(tmp, path)
        except Exception:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            raise
        self._bytes_written += size
        self._stats['bytes'] = self._bytes_written
        return size

    def _append(self, entry):
        line = json.dumps(entry, ensure_ascii=False) + '\n'
        with open(self.manifest_path, 'a', encoding='utf-8') as stream:
            stream.write(line)
        self._manifest_bytes += len(line.encode('utf-8'))

    def _admit(self, source_uid, split):
        # The index is authoritative.  ``split`` from metadata is advisory only:
        # a false "train" claim must not admit an official held-out UID.
        if self._split_index is None:
            self._stats['unknown_or_test_rejected'] += 1
            return False
        derived, _reason = self._split_index.classify(source_uid)
        if derived != 'train':
            self._stats['unknown_or_test_rejected'] += 1
            return False
        return True

    def save_keyframe(self, data, K, image_np=None):
        ox = dict(data.get('oxford') or {})
        source_uid = ox.get('source_uid')
        split = ox.get('split')
        if not self._admit(source_uid, split):
            return False
        image_np = np.asarray(data['image'] if image_np is None else image_np,
                              dtype=np.uint8)
        if image_np.ndim == 2:
            image_np = np.repeat(image_np[:, :, None], 3, axis=2)
        T_cw = np.asarray(data['pose'], dtype=np.float32)
        # Native A6 replay storage convention: store the original T_cw.  The
        # A6 reader (`_keyframe_to_camera`) transposes R once for Camera.R.
        pose = np.asarray(T_cw, dtype=np.float32).copy()
        with self._lock:
            if self._disabled:
                return False
            idx = self._kf_index
            path = self.keyframe_dir / ('%06d.npz' % idx)
            payload = {
                'image': image_np,
                'pose': pose,
                'ts': np.float64(data.get('ts', 0.0)),
                'header_ts': np.float64(data.get('header_ts', data.get('ts', 0.0))),
                'recv_ts': np.float64(data.get('recv_ts', data.get('ts', 0.0))),
                'lidar_depth_dt': np.float64(data.get('lidar_depth_dt', float('inf'))),
                'lidar_cloud_ts': np.float64(data.get('lidar_cloud_ts', float('nan'))),
                'lidar_query_ts': np.float64(data.get('lidar_query_ts', float('nan'))),
                'fx': np.float32(K['fx']),
                'fy': np.float32(K['fy']),
                'cx': np.float32(K['cx']),
                'cy': np.float32(K['cy']),
                'calib_width': np.int32(K['width']),
                'calib_height': np.int32(K['height']),
                'image_width_input': np.int32(image_np.shape[1]),
                'image_height_input': np.int32(image_np.shape[0]),
                'image_md5': np.str_(_image_md5(image_np)),
                'odom_header_ts': np.float64(data.get('odom_header_ts', float('nan'))),
                'sync_delta_sec': np.float64(data.get('sync_delta_sec', float('nan'))),
                'oxford_source_uid': np.str_(source_uid or ''),
                'oxford_split': np.str_(split or 'unknown'),
                'oxford_source_header_ns': np.int64(ox.get('source_header_ns') or 0),
                'oxford_publication_ns': np.int64(ox.get('publication_ns') or 0),
                'oxford_recv_mono_ns': np.int64(data.get('rgb_recv_mono_ns') or 0),
                'oxford_image_domain': np.str_('virtual320'),
                'oxford_replay_schema': np.str_(REPLAY_SCHEMA),
            }
            try:
                self._commit_npz(path, payload)
            except Exception:
                self._stats['write_errors'] += 1
                raise
            self._kf_index += 1
            self._stats['keyframes'] += 1
            self._append({'type': 'keyframe', 'idx': idx,
                          'path': str(path.relative_to(self.replay_dir)),
                          'schema': REPLAY_SCHEMA,
                          'image_domain': 'virtual320',
                          'source_uid': source_uid,
                          'split': split})
            return True

    def save_pointcloud(self, pc_data):
        ox = dict(pc_data.get('oxford') or {})
        source_uid = ox.get('source_uid')
        color_uid = ox.get('color_source_uid')
        # Authoritative re-derivation: metadata cannot overrule a held-out UID.
        split = ox.get('color_source_split')
        if self._split_index is None:
            self._stats['unknown_or_test_rejected'] += 1
            return False
        split, _reason = self._split_index.classify(color_uid)
        if split != 'train':
            self._stats['unknown_or_test_rejected'] += 1
            return False
        with self._lock:
            if self._disabled:
                return False
            idx = self._pc_index
            path = self.pointcloud_dir / ('%06d.npz' % idx)
            # Native replay matches clouds to cameras on source time.  The cloud
            # header is publication now() in this bridge; the actual processing
            # state/reference time is the Oxford sidecar reference_ns.
            _ref_ns = int(ox.get('reference_ns') or 0)
            _source_ts = (_ref_ns / 1e9) if _ref_ns > 0 else pc_data.get('ts', 0.0)
            payload = {
                'xyz': np.asarray(pc_data['xyz'], dtype=np.float32),
                'rgb': np.asarray(pc_data['rgb'], dtype=np.float32),
                'normals': np.asarray(pc_data['normals'], dtype=np.float32),
                'count': np.int32(pc_data.get('count', len(pc_data['xyz']))),
                'ts': np.float64(_source_ts),
                'header_ts': np.float64(_source_ts),
                'recv_ts': np.float64(pc_data.get('recv_ts', pc_data.get('ts', 0.0))),
                'publication_ts': np.float64(pc_data.get('ts', 0.0)),
                'oxford_source_uid': np.str_(source_uid or ''),
                'oxford_color_source_uid': np.str_(color_uid or ''),
                'oxford_color_source_split': np.str_(split or 'unknown'),
                'oxford_scan_begin_ns': np.int64(ox.get('scan_begin_ns') or 0),
                'oxford_scan_end_ns': np.int64(ox.get('scan_end_ns') or 0),
                'oxford_reference_ns': np.int64(ox.get('reference_ns') or 0),
                'oxford_replay_schema': np.str_(REPLAY_SCHEMA),
            }
            try:
                self._commit_npz(path, payload)
            except Exception:
                self._stats['write_errors'] += 1
                raise
            self._pc_index += 1
            self._stats['clouds'] += 1
            self._append({'type': 'pointcloud', 'idx': idx,
                          'path': str(path.relative_to(self.replay_dir)),
                          'schema': REPLAY_SCHEMA,
                          'source_uid': source_uid,
                          'color_source_uid': color_uid,
                          'split': split})
            return True

    def stats(self):
        with self._lock:
            out = dict(self._stats)
        out['bytes_written'] = int(self._bytes_written)
        out['max_bytes'] = int(self._max_bytes)
        out['incomplete'] = bool(self._incomplete)
        out['used_at_start'] = int(getattr(self, '_used_at_start', 0))
        out['free_at_start'] = int(getattr(self, '_free_at_start', 0))
        out['manifest_bytes'] = int(getattr(self, '_manifest_bytes', 0))
        return out
