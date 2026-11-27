#!/usr/bin/env python3
"""OXF-GATE CPU fixtures (no CUDA, no ROS runtime, no network).

Fixed thresholds only (2 m / 45 deg, min 0.1 m / 5 deg, rate 1.4285714286 s);
no time-scaled allowance, no automatic reset, no pending/anomaly recovery.

The original-vs-default-off provider equivalence is a separate check:
``tests/test_legacy_equivalence.py`` (it compares the *unpatched* source
against the patched build with the option off).

Run: python cross_dataset/oxford_spires/oxf_gate/tests/test_oxf_gate_continuity.py
"""
import importlib.util
import json
import os
import sys
import tempfile
import time
import types as _types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(GATE, '..', '..', '..'))
SRC_REPO = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires',
                        'integration', 'source', 'repo')
TMP = '/tmp/opencode'
FAIL = []


def check(name, cond, detail=''):
    print('[%s] %s %s' % ('PASS' if cond else 'FAIL', name, detail))
    if not cond:
        FAIL.append(name)


def _stub():
    mod = _types.ModuleType('rospy')

    class _Time(object):
        @staticmethod
        def now():
            return _types.SimpleNamespace(to_sec=lambda: time.time())

    mod.Time = _Time
    mod.is_shutdown = lambda: False
    mod.get_param = lambda name, default=None: default
    mod.wait_for_service = lambda *a, **k: None
    mod.ROSInterruptException = RuntimeError
    for name in ('loginfo', 'logwarn', 'logerr', 'loginfo_throttle',
                 'logwarn_throttle', 'logerr_throttle', 'logdebug'):
        setattr(mod, name, lambda *a, **k: None)
    sys.modules['rospy'] = mod
    ply = _types.ModuleType('plyfile')
    ply.PlyData = object
    ply.PlyElement = object
    sys.modules.setdefault('plyfile', ply)
    sk = _types.ModuleType('simple_knn')
    sk.__path__ = []
    skc = _types.ModuleType('simple_knn._C')
    skc.distCUDA2 = lambda *a, **k: None
    sk._C = skc
    sys.modules.setdefault('simple_knn', sk)
    sys.modules.setdefault('simple_knn._C', skc)


def load():
    _stub()
    spec = importlib.util.spec_from_file_location(
        'build_workcopy', os.path.join(GATE, 'build_workcopy.py'))
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    wc = builder.assemble(os.path.join(
        tempfile.mkdtemp(prefix='oxf_gate_wc_', dir=TMP), 'repo'))
    sys.path.insert(0, wc)
    import scene as scene_mod
    import scene.oxf_gate_pose_continuity as mod
    assert os.path.abspath(scene_mod.__file__).startswith(os.path.abspath(wc))
    return scene_mod, mod, wc


SCENE, MOD, WORKCOPY = load()
from scene import CameraProvider  # noqa: E402
from queue import Queue  # noqa: E402

import torch  # noqa: E402
torch.Tensor.cuda = lambda self, *a, **k: self
assert not torch.cuda.is_initialized(), 'CUDA was initialised before the fixture'

SCENE.rospy.is_shutdown = lambda: False
SCENE.rospy.get_param = lambda name, default=None: default
for _n in ('loginfo', 'logwarn', 'logerr', 'loginfo_throttle',
           'logwarn_throttle', 'logerr_throttle'):
    setattr(SCENE.rospy, _n, lambda *a, **k: None)

BASE = 1710256000


def uid(idx):
    return 'cam0:%d.%09d' % (BASE + idx // 20, (idx % 20) * 50000000)


def write_split(test_ids=()):
    path = tempfile.mktemp(prefix='oxf_gate_split_', suffix='.json', dir=TMP)
    with open(path, 'w') as fh:
        json.dump({'schema': 'oxford-cam0-source-split-v1', 'camera': 'cam0',
                   'tolerance_ns': 0, 'in': [uid(i) for i in test_ids],
                   'out': []}, fh)
    return path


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


def make_provider(split_path, gate_on, min_step=0.05, min_interval=0.0,
                  gate_kwarg=True):
    probe = Probe()
    kwargs = {}
    if gate_kwarg:
        kwargs['oxf_gate_source_continuity'] = gate_on
    cam = CameraProvider(
        keyframe_queue=Queue(maxsize=8),
        model_path=tempfile.mkdtemp(prefix='oxf_gate_model_', dir=TMP),
        fx=160.0, fy=160.0, cx=15.5, cy=11.5, width=32, height=24,
        window_size=512, test_every=0,
        train_accept_min_interval_sec=min_interval,
        max_pose_step_m=2.0, max_pose_rot_deg=45.0,
        min_pose_step_m=min_step, min_pose_rot_deg=5.0,
        max_keyframe_age_sec=0.0,
        oxford_split_manifest=split_path,
        frame_identity_probe=probe, **kwargs)
    accepted = []
    original = cam._append_accepted_camera

    def wrapped(camera, is_test, iteration):
        accepted.append((camera.uid, is_test))
        return original(camera, is_test, iteration)

    cam._append_accepted_camera = wrapped
    cam.accepted = accepted
    cam.probe = probe
    return cam


def run_trace(gate_on, xs, ts, test_ids=(), min_step=0.05, min_interval=0.0,
              bad_uid_at=(), split='train', bad_pose_at=()):
    split_path = write_split(test_ids)
    cam = make_provider(split_path, gate_on, min_step=min_step,
                        min_interval=min_interval)
    for i, (x, t) in enumerate(zip(xs, ts)):
        pose = np.eye(4)
        pose[:3, 3] = (-float(x), 0.0, 0.0)
        if i in bad_pose_at:
            pose[0, 3] = float('nan')
        frame = {
            'fixture_idx': i,
            'image': np.zeros((24, 32, 3), dtype=np.uint8),
            'pose': pose,
            'ts': time.time(),
            'recv_ts': time.time(),
            'header_ts': float(t),
            'oxford': {'source_uid': None if i in bad_uid_at else uid(i),
                       'split': split},
        }
        n = len(cam.probe.events)
        cam._kf_queue.put(frame)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and len(cam.probe.events) <= n:
            if cam._ingest_error is not None:
                raise cam._ingest_error
            time.sleep(0.002)
        if len(cam.probe.events) <= n:
            raise RuntimeError('frame %d not processed' % i)
    cam.stop_ingest(timeout=2.0)
    reasons = {idx: extra for kind, idx, extra in cam.probe.events
               if kind == 'drop'}
    return dict(cam=cam, accepted=[u for u, _ in cam.accepted],
                reasons=reasons,
                gate=None if cam._oxf_gate is None else cam._oxf_gate)


# ── helper fixtures (fixed thresholds) ────────────────────────────────────
def fixture_admission_gap():
    """20 Hz source at 1.5 m/s; training admissions every 1.4285714286 s."""
    R = np.eye(3)
    xs = [0.075 * i for i in range(60)]
    ts = [0.05 * i for i in range(60)]
    st = MOD.OxfGateContinuity(2.0, 45.0, 0.0, 5.0)
    recs = []
    for x, t in zip(xs, ts):
        rec = st.decide(np.array([x, 0, 0]), R, t)
        recs.append(rec)
        if rec['keep']:
            st.note_train_admitted(np.array([x, 0, 0]), R, t)
    check('gap.source_stream_no_outlier',
          all(r['reason'] != 'outlier' for r in recs),
          [r['reason'] for r in recs if r['reason'] == 'outlier'])
    check('gap.source_advances_every_frame',
          st.stats['source_advanced'] == len(xs), st.stats)
    # Legacy reference updates only on admission -> 2.14 m stale jump.
    prev, last_ts, legacy = None, None, []
    for x, t in zip(xs, ts):
        keep = True
        if prev is not None and abs(x - prev) > 2.0:
            keep = False
            legacy.append((x - prev))
        if keep and (last_ts is None or t - last_ts >= 1.4285714286):
            prev, last_ts = x, t
    check('gap.legacy_false_jump', bool(legacy) and legacy[0] > 2.0,
          legacy[:3])
    check('gap.legacy_keeps_rejecting',
          len(legacy) >= len(xs) // 2, len(legacy))


def fixture_real_anomaly_spike():
    st = MOD.OxfGateContinuity(2.0, 45.0, 0.0, 5.0)
    R = np.eye(3)
    xs = [0.15 * i for i in range(8)]
    good = xs[3]
    xs[4] = good + 2.20015          # single bad pose
    xs[5] = good + 0.30             # back on the trajectory
    xs[6] = good + 0.45
    xs[7] = good + 0.60
    ts = [0.05 * i for i in range(8)]
    recs = [st.decide(np.array([x, 0, 0]), R, t) for x, t in zip(xs, ts)]
    check('anomaly.rejected_and_not_trusted',
          recs[4]['reason'] == 'outlier' and not recs[4]['source_advanced'],
          recs[4]['step_source_m'])
    check('anomaly.next_normal_recovers',
          recs[5]['reason'] is None and recs[5]['source_advanced'] and
          all(r['reason'] is None for r in recs[6:]))
    check('anomaly.no_pending_state',
          not hasattr(st, 'pending_center'))


def fixture_isolated_10m():
    st = MOD.OxfGateContinuity(2.0, 45.0, 0.0, 5.0)
    R = np.eye(3)
    xs = [0.15 * i for i in range(6)]
    xs[3] = xs[2] + 10.0
    xs[4] = xs[2] + 0.30
    xs[5] = xs[2] + 0.45
    ts = [0.05 * i for i in range(6)]
    recs = [st.decide(np.array([x, 0, 0]), R, t) for x, t in zip(xs, ts)]
    check('isolated_10m.rejected', recs[3]['reason'] == 'outlier')
    check('isolated_10m.not_advanced',
          not recs[3]['source_advanced'] and
          abs(st.source_center[0] - xs[5]) < 1e-9)
    check('isolated_10m.next_normal_recovers',
          recs[4]['reason'] is None and recs[5]['reason'] is None)


def fixture_rotation_and_min_motion():
    st = MOD.OxfGateContinuity(2.0, 45.0, 0.1, 5.0)
    R = np.eye(3)
    st.decide(np.zeros(3), R, 0.0)
    st.note_train_admitted(np.zeros(3), R, 0.0)
    th = np.radians(50.0)
    R50 = np.array([[np.cos(th), -np.sin(th), 0.0],
                    [np.sin(th), np.cos(th), 0.0], [0.0, 0.0, 1.0]])
    rec = st.decide(np.zeros(3), R50, 0.05)
    check('rot.fixed_45deg_rejects_50deg',
          rec['reason'] == 'outlier' and abs(rec['rot_source_deg'] - 50.0) < 1e-6,
          rec['rot_source_deg'])
    rec2 = st.decide(np.array([0.06, 0, 0]), R, 0.10)
    check('minmotion.by_train_ref', rec2['reason'] == 'low_motion')
    rec3 = st.decide(np.array([np.nan, 0, 0]), R, 0.15)
    check('finite.rejects_nan', rec3['reason'] == 'nonfinite')
    check('thresholds.unchanged',
          st.max_step_m == 2.0 and st.max_rot_deg == 45.0 and
          st.min_step_m == 0.1 and st.min_rot_deg == 5.0)


# ── provider fixtures (patched build) ─────────────────────────────────────
def provider_admission_gap():
    xs, ts = [0.075 * i for i in range(60)], [0.05 * i for i in range(60)]
    off = run_trace(False, xs, ts, min_step=0.0, min_interval=1.4285714286)
    on = run_trace(True, xs, ts, min_step=0.0, min_interval=1.4285714286)
    check('provider.default_off_is_legacy', off['gate'] is None)
    check('provider.gap_legacy_locks',
          len(off['accepted']) <= 3 and
          sum(1 for r in off['reasons'].values() if r == 'outlier') > 5,
          (len(off['accepted']), off['reasons']))
    check('provider.gap_new_no_outlier',
          on['gate'].stats['outlier'] == 0 and
          len(on['accepted']) >= 2, (on['gate'].stats, len(on['accepted'])))
    check('provider.gap_source_advances_all',
          on['gate'].stats['source_advanced'] == len(xs), on['gate'].stats)


def provider_anomaly_and_10m():
    xs = [0.15 * i for i in range(10)]
    good = xs[3]
    xs[4] = good + 2.20015
    xs[5:] = [good + 0.30 + 0.15 * k for k in range(5)]
    ts = [0.05 * i for i in range(10)]
    on = run_trace(True, xs, ts, min_step=0.0)
    check('provider.anomaly_single_outlier',
          on['reasons'].get(4) == 'outlier' and on['gate'].stats['outlier'] == 1,
          on['reasons'])
    check('provider.anomaly_recovers',
          all(i not in on['reasons'] for i in (5, 6, 7, 8, 9)), on['reasons'])

    xs2 = [0.15 * i for i in range(10)]
    good2 = xs2[3]
    xs2[4] = good2 + 10.0
    xs2[5:] = [good2 + 0.30 + 0.15 * k for k in range(5)]
    on2 = run_trace(True, xs2, ts, min_step=0.0)
    check('provider.isolated_10m_single_outlier',
          on2['reasons'].get(4) == 'outlier' and
          on2['gate'].stats['outlier'] == 1, on2['reasons'])
    check('provider.isolated_10m_recovers',
          all(i not in on2['reasons'] for i in (5, 6, 7, 8, 9)), on2['reasons'])


def provider_identity_rate():
    xs, ts = [0.15 * i for i in range(8)], [0.05 * i for i in range(8)]
    on = run_trace(True, xs, ts, test_ids=(2,), min_step=0.0)
    check('provider.test_does_not_advance_source',
          on['gate'].stats['source_advanced'] == len(xs) - 1, on['gate'].stats)
    on2 = run_trace(True, xs, ts, bad_uid_at=(3,), min_step=0.0)
    check('provider.malformed_uid_rejected',
          on2['reasons'].get(3, '').startswith('identity_'), on2['reasons'])
    check('provider.malformed_uid_no_advance',
          on2['gate'].stats['source_advanced'] == len(xs) - 1,
          on2['gate'].stats)
    on3 = run_trace(True, xs, ts, min_step=0.0, min_interval=1.4285714286)
    check('provider.rate_limit_still_applies',
          'rate_limit' in on3['reasons'].values(), on3['reasons'])
    check('provider.rate_reject_advances_source',
          on3['gate'].stats['source_advanced'] == len(xs), on3['gate'].stats)
    on4 = run_trace(True, xs, ts, min_step=0.0, bad_pose_at=(3,))
    check('provider.nonfinite_rejected',
          on4['reasons'].get(3) == 'nonfinite', on4['reasons'])


def main():
    fixture_admission_gap()
    fixture_real_anomaly_spike()
    fixture_isolated_10m()
    fixture_rotation_and_min_motion()
    provider_admission_gap()
    provider_anomaly_and_10m()
    provider_identity_rate()
    print('\nFAILURES:', FAIL if FAIL else 'none')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
