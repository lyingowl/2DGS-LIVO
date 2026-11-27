#!/usr/bin/env python3
"""Import one CameraProvider build (original or patched) and dump its decisions.

Run in its own process so the original read-only source and the default-off
working copy never share a ``scene`` module.  Only ROS module surface and
unused import-time dependencies are stubbed; the provider logic is real.

    python provider_trace_probe.py --scene-root <repo-or-workcopy> --trace gap
"""
import argparse
import json
import os
import sys
import time
import types

import numpy as np

SRC_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..',
                                        'output', 'cross_dataset', 'oxford_spires',
                                        'integration', 'source', 'repo'))
BASE = 1710256000


def stub():
    mod = types.ModuleType('rospy')

    class _Time(object):
        @staticmethod
        def now():
            return types.SimpleNamespace(to_sec=lambda: time.time())

    mod.Time = _Time
    mod.is_shutdown = lambda: False
    mod.get_param = lambda name, default=None: default
    mod.wait_for_service = lambda *a, **k: None
    mod.ROSInterruptException = RuntimeError
    for name in ('loginfo', 'logwarn', 'logerr', 'loginfo_throttle',
                 'logwarn_throttle', 'logerr_throttle', 'logdebug'):
        setattr(mod, name, lambda *a, **k: None)
    sys.modules['rospy'] = mod
    ply = types.ModuleType('plyfile')
    ply.PlyData = object
    ply.PlyElement = object
    sys.modules['plyfile'] = ply
    sk = types.ModuleType('simple_knn')
    sk.__path__ = []
    skc = types.ModuleType('simple_knn._C')
    skc.distCUDA2 = lambda *a, **k: None
    sk._C = skc
    sys.modules['simple_knn'] = sk
    sys.modules['simple_knn._C'] = skc


def uid(idx):
    return 'cam0:%d.%09d' % (BASE + idx // 20, (idx % 20) * 50000000)


def trace(name):
    """Return (xs, ts, test_ids, bad_uid_at, min_step, min_interval)."""
    if name == 'clean':
        xs = [0.15 * i for i in range(12)]
        return xs, [0.05 * i for i in range(12)], (), (), 0.05, 0.0
    if name == 'admission_gap':
        # 20 Hz source, 1.5 m/s, rate-limited admissions -> legacy 2 m lock.
        return ([0.075 * i for i in range(60)],
                [0.05 * i for i in range(60)], (), (), 0.0, 1.4285714286)
    if name == 'messy':
        xs, x = [], 0.0
        for i in range(20):
            x += 0.02 if i % 5 == 0 else (1.5 if i % 7 == 0 else 0.3)
            xs.append(x)
        return xs, [0.05 * i for i in range(20)], (3, 11), (8,), 0.1, 1.4285714286
    if name == 'test_cache':
        # test frames, low-motion, an outlier and a malformed UID together.
        xs, x = [], 0.0
        for i in range(12):
            x += -2.5 if i == 6 else (0.02 if i % 4 == 0 else 0.4)
            xs.append(x)
        return xs, [0.05 * i for i in range(12)], (2, 9), (5,), 0.05, 0.0
    raise SystemExit('unknown trace %s' % name)


class Probe(object):
    def __init__(self):
        self.events = []

    def record_flush(self, flushed):
        pass

    def record_drop(self, reason, kf):
        self.events.append(('drop', kf.get('fixture_idx'), reason))

    def record_frame(self, cam, kf, split, **kw):
        self.events.append(('frame', kf.get('fixture_idx'), split))

    def close(self):
        pass


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--scene-root', required=True)
    ap.add_argument('--trace', required=True)
    args = ap.parse_args(argv)

    stub()
    sys.path.insert(0, args.scene_root)
    import torch
    torch.Tensor.cuda = lambda self, *a, **k: self
    assert not torch.cuda.is_initialized()

    import scene as scene_mod
    from scene import CameraProvider

    spec = trace(args.trace)
    xs, ts, test_ids, bad_uid_at, min_step, min_interval = spec
    split_path = os.path.join('/tmp/opencode', 'probe_split_%d.json' % os.getpid())
    with open(split_path, 'w') as fh:
        json.dump({'schema': 'oxford-cam0-source-split-v1', 'camera': 'cam0',
                   'tolerance_ns': 0, 'in': [uid(i) for i in test_ids],
                   'out': []}, fh)

    probe = Probe()
    from queue import Queue
    cam = CameraProvider(
        keyframe_queue=Queue(maxsize=8),
        model_path='/tmp/opencode/probe_model_%d' % os.getpid(),
        fx=160.0, fy=160.0, cx=15.5, cy=11.5, width=32, height=24,
        window_size=512, test_every=0,
        train_accept_min_interval_sec=min_interval,
        max_pose_step_m=2.0, max_pose_rot_deg=45.0,
        min_pose_step_m=min_step, min_pose_rot_deg=5.0,
        max_keyframe_age_sec=0.0,
        oxford_split_manifest=split_path,
        frame_identity_probe=probe)
    accepted, observed = [], []
    orig_append = cam._append_accepted_camera
    orig_cache = cam._a6_cache_observation

    def append_wrapped(camera, is_test, iteration):
        accepted.append((camera.uid, bool(is_test)))
        return orig_append(camera, is_test, iteration)

    def cache_wrapped(camera, split, is_test, drop_reason):
        observed.append((camera.uid, split, bool(is_test), drop_reason))
        return orig_cache(camera, split, is_test, drop_reason)

    cam._append_accepted_camera = append_wrapped
    cam._a6_cache_observation = cache_wrapped

    for i, (x, t) in enumerate(zip(xs, ts)):
        pose = np.eye(4)
        pose[:3, 3] = (-float(x), 0.0, 0.0)
        frame = {
            'fixture_idx': i,
            'image': np.zeros((24, 32, 3), dtype=np.uint8),
            'pose': pose,
            'ts': time.time(),
            'recv_ts': time.time(),
            'header_ts': float(t),
            'oxford': {'source_uid': None if i in bad_uid_at else uid(i),
                       'split': 'test' if i in test_ids else 'train'},
        }
        n = len(probe.events)
        cam._kf_queue.put(frame)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and len(probe.events) <= n:
            if cam._ingest_error is not None:
                raise cam._ingest_error
            time.sleep(0.002)
    cam.stop_ingest(timeout=2.0)
    ref = cam._prev_cam_center
    out = {
        'scene_root': args.scene_root,
        'trace': args.trace,
        'has_gate_attr': hasattr(cam, '_oxf_gate'),
        'gate_enabled': getattr(cam, '_oxf_gate', None) is not None,
        'accepted': accepted,
        'observed': observed,
        'events': probe.events,
        'legacy_ref': None if ref is None else [float(v) for v in ref],
        'ingest_error': None if cam._ingest_error is None else repr(cam._ingest_error),
    }
    print(json.dumps(out, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
