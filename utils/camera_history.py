"""Opt-in disk camera history; only bounded, decoded CPU payloads are cached.

The archive owns no Camera or CUDA tensor. SQLite keeps the complete UID/split
index on disk. A requested Camera belongs to its caller, never to this cache.
Missing/corrupt payloads and failed writes raise; no support-domain fallback.
"""
from collections import OrderedDict
import json
import os
from pathlib import Path
import sqlite3
import threading

import numpy as np
import torch


META_FIELDS = ('uid', 'frame_uid', 'colmap_id', 'image_name', 'image_md5',
               'FoVx', 'FoVy', 'ts', 'header_ts', 'odom_header_ts',
               'sync_delta_sec', 'fx', 'fy', 'cx', 'cy', 'calib_width',
               'calib_height', 'image_width_input', 'image_height_input',
               'replay_index', 'local_index', 'frame_name', 'recv_ts',
               'lidar_depth_dt', 'lidar_cloud_ts', 'lidar_query_ts')


class CameraHistory:
    def __init__(self, directory, max_frames=64, max_bytes=256 * 1024**2,
                 include_depth=False):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.max_frames, self.max_bytes = int(max_frames), int(max_bytes)
        if self.max_frames < 1 or self.max_bytes < 1:
            raise ValueError('history cache limits must be positive')
        self.include_depth = bool(include_depth)
        self._cache = OrderedDict()
        self.cache_bytes = 0
        self.peak_cache_bytes = self.peak_cache_frames = 0
        self.inflight = self.peak_inflight = 0
        self._lock = threading.RLock()
        self._request_lock = threading.Lock()  # one decode/construction at a time
        self._db = sqlite3.connect(str(self.directory / 'index.sqlite3'),
                                   check_same_thread=False)
        self._db.execute('PRAGMA cache_size=-1024')
        self._db.execute('PRAGMA mmap_size=0')
        self._db.execute('CREATE TABLE IF NOT EXISTS cameras '
                         '(seq INTEGER PRIMARY KEY, uid INTEGER UNIQUE, split TEXT, path TEXT)')
        # A directory belongs to one run. Never silently reuse an older run's UID.
        if self._db.execute('SELECT COUNT(*) FROM cameras').fetchone()[0]:
            self._db.close()
            raise FileExistsError('nonempty camera history: ' + str(self.directory))

    @staticmethod
    def uid(cam):
        return int(getattr(cam, 'frame_uid', getattr(cam, 'uid', -1)))

    def add(self, cam, split='train'):
        uid = self.uid(cam)
        meta = {}
        for name in META_FIELDS:
            if hasattr(cam, name):
                value = getattr(cam, name)
                meta[name] = value.item() if isinstance(value, np.generic) else value
        # Retain exactly the online uint8 RGB input, not float/CUDA render state.
        image = (cam.original_image.detach().cpu().permute(1, 2, 0)
                 .clamp(0, 1).mul(255).round().numpy().astype(np.uint8))
        payload = {'image': image, 'R': np.array(cam.R, copy=True),
                   'T': np.array(cam.T, copy=True), 'meta': np.array(json.dumps(meta))}
        if self.include_depth and getattr(cam, 'lidar_depth', None) is not None:
            depth = cam.lidar_depth
            payload['lidar_depth'] = (depth.detach().cpu().numpy().copy()
                                       if torch.is_tensor(depth) else np.array(depth, copy=True))
        path = self.directory / ('%012d.npz' % uid)
        tmp = path.with_suffix('.npz.tmp')
        # Publish the index only after a complete, atomically renamed payload.
        with self._lock:
            if self._db.execute('SELECT 1 FROM cameras WHERE uid=?', (uid,)).fetchone():
                raise ValueError('duplicate camera history UID: %d' % uid)
            try:
                with tmp.open('wb') as stream:
                    np.savez(stream, **payload)
                os.replace(tmp, path)
                self._db.execute('INSERT INTO cameras(uid,split,path) VALUES(?,?,?)',
                                 (uid, str(split), path.name))
                self._db.commit()
            except BaseException:
                if tmp.exists():
                    tmp.unlink()
                raise

    def count(self, split='train', exclude=()):
        query, args = self._query('COUNT(*)', split, exclude)
        with self._lock:
            return int(self._db.execute(query, args).fetchone()[0])

    @staticmethod
    def _query(columns, split, exclude):
        query, args = 'SELECT ' + columns + ' FROM cameras WHERE split=?', [split]
        if exclude:
            query += ' AND uid NOT IN (' + ','.join('?' for _ in exclude) + ')'
            args.extend(int(u) for u in exclude)
        return query, args

    def iter_uids(self, split='train'):
        # Keyset iteration: no in-memory list of the complete history.
        last_seq = 0
        while True:
            with self._lock:
                row = self._db.execute(
                    'SELECT seq,uid FROM cameras WHERE split=? AND seq>? ORDER BY seq LIMIT 1',
                    (split, last_seq)).fetchone()
            if row is None:
                return
            last_seq, uid = row
            yield int(uid)

    def sample_uid(self, exclude, randint):
        # Same accepted order and one randint(0, n-1) as the former complete list.
        query, args = self._query('uid', 'train', exclude)
        with self._lock:
            n = self.count('train', exclude)
            if not n:
                return None
            offset = randint(0, n - 1)
            row = self._db.execute(query + ' ORDER BY seq LIMIT 1 OFFSET ?',
                                   args + [offset]).fetchone()
            return int(row[0])

    def contains(self, uid):
        with self._lock:
            return self._db.execute('SELECT 1 FROM cameras WHERE uid=?', (int(uid),)).fetchone() is not None

    def _load(self, uid):
        with self._lock:
            if uid in self._cache:
                self._cache.move_to_end(uid)
                return self._cache[uid][0]
            row = self._db.execute('SELECT path FROM cameras WHERE uid=?', (int(uid),)).fetchone()
            if row is None:
                raise KeyError('camera UID not archived: %s' % uid)
            with np.load(self.directory / row[0], allow_pickle=False) as data:
                payload = {key: data[key] for key in data.files}
            size = sum(value.nbytes for value in payload.values())
            if size <= self.max_bytes:
                while self._cache and (len(self._cache) >= self.max_frames
                                       or self.cache_bytes + size > self.max_bytes):
                    _, (_, old_size) = self._cache.popitem(last=False)
                    self.cache_bytes -= old_size
                self._cache[uid] = (payload, size)
                self.cache_bytes += size
                self.peak_cache_bytes = max(self.peak_cache_bytes, self.cache_bytes)
                self.peak_cache_frames = max(self.peak_cache_frames, len(self._cache))
            return payload

    def camera(self, uid):
        from utils.camera_utils import Camera
        with self._request_lock:
            self.inflight += 1
            self.peak_inflight = max(self.peak_inflight, self.inflight)
            try:
                payload = self._load(int(uid))
                meta = json.loads(str(payload['meta']))
                # Conversion owns a new float image; mutating a loaded Camera must
                # never alter the cached uint8 payload or a later Camera.
                image = torch.from_numpy(payload['image'].astype(np.float32) / 255).permute(2, 0, 1)
                intrinsics = None
                if all(meta.get(key) is not None for key in ('fx', 'fy', 'cx', 'cy')):
                    intrinsics = {
                        'fx': float(meta['fx']), 'fy': float(meta['fy']),
                        'cx': float(meta['cx']), 'cy': float(meta['cy']),
                        'width': int(payload['image'].shape[1]),
                        'height': int(payload['image'].shape[0]),
                    }
                cam = Camera(colmap_id=meta['colmap_id'], R=payload['R'].copy(),
                             T=payload['T'].copy(), FoVx=meta['FoVx'], FoVy=meta['FoVy'],
                             image=image, gt_alpha_mask=None,
                             image_name=meta['image_name'], uid=meta['uid'],
                             intrinsics=intrinsics)
                for name, value in meta.items():
                    setattr(cam, name, value)
                if 'lidar_depth' in payload:
                    cam.lidar_depth = torch.from_numpy(payload['lidar_depth'].copy()).cuda()
                else:
                    cam.lidar_depth = None
                return cam
            finally:
                self.inflight -= 1

    def stats(self):
        with self._lock:
            return {'cache_frames': len(self._cache), 'cache_bytes': self.cache_bytes,
                    'max_frames': self.max_frames, 'max_bytes': self.max_bytes,
                    'peak_cache_frames': self.peak_cache_frames,
                    'peak_cache_bytes': self.peak_cache_bytes,
                    'inflight': self.inflight, 'peak_inflight': self.peak_inflight,
                    'cache_cuda_tensors': 0}  # payload values are exclusively ndarrays

    def close(self):
        with self._request_lock, self._lock:
            self._cache.clear()
            self.cache_bytes = 0
            self._db.commit()
            self._db.close()


class CameraHistoryView:
    """Lazy sequence over disk UIDs; iterating retains no historic Camera."""
    def __init__(self, archive, split='train', uids=None):
        self.archive, self.split = archive, split
        self.uids = tuple(int(u) for u in uids if archive.contains(u)) if uids is not None else None

    def __len__(self):
        return len(self.uids) if self.uids is not None else self.archive.count(self.split)

    def __iter__(self):
        for uid in self.uids if self.uids is not None else self.archive.iter_uids(self.split):
            yield self.archive.camera(uid)
