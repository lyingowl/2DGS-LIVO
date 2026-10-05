"""T-S6-R3-Q0 online frame-identity probe (diagnostic only; default OFF).

Appends one JSON object per line for every keyframe that enters the online
``CameraProvider`` pipeline, plus drop/flush events that explain which input
messages never became cameras.  Enabled only through
``train_slam.py --frame_identity_probe_path`` (empty = disabled; the default
production path constructs no probe and pays no extra cost).

Design rules from plan.md section 12.8.9:
  * Never change camera ingestion timing or semantics; the probe only reads
    values that the ingest loop already computed.
  * Record enough per-frame data to compare the three identity-key candidates
    (LiDAR sensor timestamp / RGB header stamp / ingestion uid), including an
    MD5 of the raw uint8 image as independent physical-frame ground truth.
  * Never raise into the ingest thread: a write failure disables the probe,
    logs once and lets the pipeline continue.
"""

import hashlib
import json
import os
import time

SCHEMA_VERSION = 1


def image_md5(image_np) -> str:
    """MD5 of the raw uint8 image bytes (physical-frame ground truth)."""
    import numpy as np
    arr = np.ascontiguousarray(image_np)
    return hashlib.md5(arr.tobytes()).hexdigest()


class FrameIdentityProbe:
    def __init__(self, path: str, run_id: str = ''):
        self.path = os.fspath(path)
        self.run_id = str(run_id or '')
        self._fh = None
        self._disabled = False
        self._frames = 0
        self._drops = {}
        self._flushed = 0
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        try:
            self._fh = open(self.path, 'a', buffering=1)
        except OSError as exc:
            self._disabled = True
            print('[FrameIdentityProbe] open failed (%s); probe disabled: %s'
                  % (self.path, exc), flush=True)
            return
        self._write({'event': 'start', 'pid': os.getpid(), 'wall': time.time(),
                     'path': self.path})

    @property
    def enabled(self) -> bool:
        return (not self._disabled) and self._fh is not None

    def _write(self, record):
        if not self.enabled:
            return
        record['schema'] = SCHEMA_VERSION
        record['run_id'] = self.run_id
        try:
            self._fh.write(json.dumps(record, sort_keys=True) + '\n')
        except Exception as exc:
            self._disabled = True
            print('[FrameIdentityProbe] write failed; probe disabled: %s' % exc,
                  flush=True)

    def record_frame(self, cam, kf, split: str, queue_depth: int = -1):
        if not self.enabled:
            return
        pose_t = None
        try:
            pose_t = [float(v) for v in kf['pose'][:3, 3]]
        except Exception:
            pose_t = None
        record = {
            'event': 'frame',
            'uid': int(cam.uid),
            'split': str(split),
            'ts': float(cam.ts),
            'header_ts': float(getattr(cam, 'header_ts', float('nan'))),
            'odom_header_ts': float(kf.get('odom_header_ts', float('nan'))),
            'recv_ts': float(kf.get('recv_ts', float('nan'))),
            'time_mode': str(kf.get('time_mode', '')),
            'lidar_cloud_ts': float(getattr(cam, 'lidar_cloud_ts', float('nan'))),
            'lidar_depth_dt': float(getattr(cam, 'lidar_depth_dt', float('nan'))),
            'lidar_depth_bound': bool(getattr(cam, 'lidar_depth', None) is not None),
            'image_name': str(getattr(cam, 'image_name', '')),
            'image_md5': image_md5(kf['image']),
            'pose_t': pose_t,
            'ingest_wall': time.time(),
            'queue_depth': int(queue_depth),
        }
        self._frames += 1
        self._write(record)

    def record_drop(self, reason: str, kf):
        if not self.enabled:
            return
        self._drops[reason] = self._drops.get(reason, 0) + 1
        self._write({
            'event': 'drop',
            'reason': str(reason),
            'ts': float(kf.get('ts', float('nan'))),
            'header_ts': float(kf.get('header_ts', float('nan'))),
            'odom_header_ts': float(kf.get('odom_header_ts', float('nan'))),
            'recv_ts': float(kf.get('recv_ts', float('nan'))),
            'time_mode': str(kf.get('time_mode', '')),
            'ingest_wall': time.time(),
        })

    def record_flush(self, flushed_kfs):
        if not self.enabled or not flushed_kfs:
            return
        self._flushed += len(flushed_kfs)
        self._write({
            'event': 'flush',
            'count': len(flushed_kfs),
            'ts': [float(k.get('ts', float('nan'))) for k in flushed_kfs],
            'header_ts': [float(k.get('header_ts', float('nan'))) for k in flushed_kfs],
            'ingest_wall': time.time(),
        })

    def close(self):
        if self.enabled:
            self._write({'event': 'end', 'frames': self._frames,
                         'drops': self._drops, 'flushed': self._flushed,
                         'wall': time.time()})
        try:
            if self._fh is not None:
                self._fh.close()
        except Exception:
            pass
        self._fh = None
