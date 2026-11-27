#!/usr/bin/env python3
"""Replay the frozen global-8 source trace through legacy vs OXF-GATE admission.

Inputs (read-only):
  * replay keyframes of the frozen run (2582 train KF, ``pose`` only);
  * the frozen official cam0 split (identity);
  * consumed cutoff 137.6984055 s (prereg) measured from the first source ts.

The two decision algorithms are the ones wired into the real provider (proved
equivalent / different by ``tests/test_oxf_gate_continuity.py``); this script
only replays them over the real trace and writes per-frame evidence.

Outputs: ``<diag>/trace_global8.csv`` and ``<diag>/trace_global8_summary.json``.
"""
import argparse
import csv
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
OX = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires')
RUN = os.path.join(OX, 'runs', '20261113T_oxford_user_entry_global8')
REPLAY = os.path.join(RUN, 'replay')
SPLIT = os.path.join(OX, 'integration', 'inputs', 'official_cam0_split.json')
SRC_REPO = os.path.join(OX, 'integration', 'source', 'repo')
OUT = os.path.join(OX, 'diagnostics', 'oxf_gate')

CUTOFF_SEC = 137.6984055
MAX_STEP_M = 2.0
MAX_ROT_DEG = 45.0
MIN_STEP_M = 0.1
MIN_ROT_DEG = 5.0
RATE_INTERVAL_SEC = 1.4285714286

import importlib.util


def _load_rotation_geodesic():
    """Load the shared helper without importing the ROS-bound scene package."""
    path = os.path.join(SRC_REPO, 'scene', 'pose_filter_utils.py')
    spec = importlib.util.spec_from_file_location('_oxf_pose_filter_utils', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.rotation_geodesic_deg


rotation_geodesic_deg = _load_rotation_geodesic()


def load_frames():
    rows = [json.loads(l) for l in open(os.path.join(REPLAY, 'manifest.jsonl'))]
    kf_rows = [r for r in rows if r.get('type') == 'keyframe']
    out = []
    for row in kf_rows:
        with np.load(os.path.join(REPLAY, row['path'])) as d:
            pose = np.array(d['pose'], dtype=np.float64)
            out.append({
                'uid': str(d['oxford_source_uid']),
                'header_ts': float(d['header_ts']),
                'split': str(d['oxford_split']),
                'center': -pose[:3, :3].T @ pose[:3, 3],
                'R': pose[:3, :3].T.copy(),
            })
    return out


def legacy_decide(prev_center, prev_R, last_train_ts, frame,
                  split_known=True):
    """Exact legacy admission order (pose -> min-motion -> rate)."""
    if prev_center is not None:
        step = float(np.linalg.norm(frame['center'] - prev_center))
        rot = rotation_geodesic_deg(prev_R, frame['R'])
        if ((MAX_STEP_M > 0 and step > MAX_STEP_M) or
                (MAX_ROT_DEG > 0 and rot > MAX_ROT_DEG)):
            return False, 'outlier', step, rot
        if ((MIN_STEP_M > 0 and step < MIN_STEP_M) and
                (MIN_ROT_DEG > 0 and rot < MIN_ROT_DEG)):
            return False, 'low_motion', step, rot
    else:
        step = rot = None
    if last_train_ts is not None:
        dt = frame['header_ts'] - last_train_ts
        if dt < RATE_INTERVAL_SEC:
            return False, 'rate_limit', step, rot
    return True, None, step, rot


def new_decide(state, frame, last_train_ts):
    rec = state.decide(frame['center'], frame['R'], frame['header_ts'])
    if not rec['keep']:
        return rec, rec['reason']
    if last_train_ts is not None:
        dt = frame['header_ts'] - last_train_ts
        if dt < RATE_INTERVAL_SEC:
            rec['reason'] = 'rate_limit'
            rec['keep'] = False
            return rec, 'rate_limit'
    return rec, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=OUT)
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)

    sys.path.insert(0, HERE)
    # Lightweight ``scene`` namespace: the helper only needs
    # ``scene.pose_filter_utils``, not the ROS-bound package __init__.
    import types
    pkg = types.ModuleType('scene')
    pkg.__path__ = [os.path.join(SRC_REPO, 'scene')]
    sys.modules.setdefault('scene', pkg)
    from oxf_gate_pose_continuity import OxfGateContinuity

    frames = load_frames()
    t0 = frames[0]['header_ts']
    used = [f for f in frames if f['header_ts'] - t0 <= CUTOFF_SEC]

    legacy = {'frames': 0, 'accepted': 0, 'outlier': 0, 'low_motion': 0,
              'rate_limit': 0}
    state = OxfGateContinuity(MAX_STEP_M, MAX_ROT_DEG, MIN_STEP_M, MIN_ROT_DEG)
    new = {'frames': 0, 'accepted': 0, 'outlier': 0, 'low_motion': 0,
           'rate_limit': 0}
    prev_c = prev_R = None
    legacy_last_train_ts = None
    new_last_train_ts = None
    rows = []
    legacy_lock = []
    new_lock = []

    for idx, f in enumerate(used):
        ok, reason, step, rot = legacy_decide(prev_c, prev_R,
                                              legacy_last_train_ts, f)
        legacy['frames'] += 1
        if ok:
            legacy['accepted'] += 1
            prev_c, prev_R = f['center'].copy(), f['R'].copy()
            legacy_last_train_ts = f['header_ts']
        else:
            legacy[reason] += 1
            if reason == 'outlier':
                legacy_lock.append((idx, f['uid'], step))

        rec, nreason = new_decide(state, f, new_last_train_ts)
        new['frames'] += 1
        if nreason is None:
            new['accepted'] += 1
            state.note_train_admitted(f['center'], f['R'], f['header_ts'])
            new_last_train_ts = f['header_ts']
        else:
            new[nreason] += 1
            if nreason == 'outlier':
                new_lock.append((idx, f['uid'], rec['step_source_m']))

        rows.append({
            'idx': idx,
            'uid': f['uid'],
            'source_ts': f['header_ts'],
            'split': f['split'],
            'old_decision': 'accept' if ok else reason,
            'old_step_m': '' if step is None else '%.6f' % step,
            'old_rot_deg': '' if rot is None else '%.6f' % rot,
            'new_decision': nreason or 'accept',
            'new_step_source_m': '' if rec['step_source_m'] is None else '%.6f' % rec['step_source_m'],
            'new_dt_source_sec': '' if rec['dt_source_sec'] is None else '%.6f' % rec['dt_source_sec'],
            'new_step_train_m': '' if rec['step_train_m'] is None else '%.6f' % rec['step_train_m'],
            'new_source_advanced': int(bool(rec['source_advanced'])),
            'new_recovered': int(bool(rec.get('pending_recovery'))),
        })

    with open(os.path.join(args.out, 'trace_global8.csv'), 'w', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    first_new_anomaly = (new_lock[0] if new_lock else None)
    summary = {
        'schema': 'oxf-gate-global8-trace-v1',
        'source': {
            'replay': REPLAY,
            'split': SPLIT,
            'cutoff_sec': CUTOFF_SEC,
            'frames_available': len(frames),
            'frames_used': len(used),
            'first_source_ts': t0,
            'last_source_ts': used[-1]['header_ts'],
            'elapsed_sec': used[-1]['header_ts'] - t0,
        },
        'thresholds': {
            'max_step_m': MAX_STEP_M,
            'max_rot_deg': MAX_ROT_DEG,
            'min_step_m': MIN_STEP_M,
            'min_rot_deg': MIN_ROT_DEG,
            'rate_interval_sec': RATE_INTERVAL_SEC,
            'source_max_rate_m_s': MAX_STEP_M / RATE_INTERVAL_SEC,
        },
        'legacy': legacy,
        'new': new,
        'new_gate_stats': state.stats,
        'legacy_outlier_runs': len(legacy_lock),
        'legacy_first_outlier': legacy_lock[0] if legacy_lock else None,
        'legacy_last_accepted_uid': prev_c is not None and rows[
            max(i for i, r in enumerate(rows) if r['old_decision'] == 'accept')]['uid'],
        'new_first_outlier': first_new_anomaly,
        'new_last_source_center': state.source_center.tolist(),
        'new_last_train_center': None if state.train_center is None
        else state.train_center.tolist(),
        'legacy_last_outlier_cumulative_step_m':
            float(sum(s for _i, _u, s in legacy_lock if s is not None)),
        'new_outlier_steps_total_m':
            float(sum(s for _i, _u, s in new_lock if s is not None)),
    }
    with open(os.path.join(args.out, 'trace_global8_summary.json'), 'w') as fh:
        json.dump(summary, fh, indent=1)
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
