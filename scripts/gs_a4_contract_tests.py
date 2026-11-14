#!/usr/bin/env python3
"""GS-A4 targeted contract tests (CPU only, no training, no GPU render).

Covers the acceptance-critical A4 invariants:

1. Enqueue snapshot: only an already-arrived, non-test/fixed40 observation
   with ``abs(dt) <= 0.1 s`` is bound; the snapshot carries pose/K/identity/
   boxes and never a camera object or image tensor.
2. Per-sub-cloud rejection: ROI + alpha>=0.8 + valid positive render depth +
   ``z <= z_render + max(0.15, 0.03 z)``; no box / dt fail / bootstrap pass
   through as unknown.  Two sub-clouds with the same snapshot frame share one
   render inside a batch; different frames do not.
3. Oldest-first batching: batch sizes never skip a message; flattening all
   batches reproduces the original queue order (Kmax=8, idle=1).
4. Ledger: one row per cloud, unique IDs, source/arrival preserved, commit
   watermark only advances on committed rows; lag is measured against the
   arrival watermark.
5. Default OFF: provider defaults keep batching off and no snapshot filter.
"""
import csv
import json
import queue
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A4_SOURCE = WORKTREE / 'output/stage_sota/gs_a4/source/repo'
sys.path[:0] = [str(A4_SOURCE), str(WORKTREE / 'scripts')]

from scene.gs_a3_source_filter import A3ObservationQueue  # noqa: E402
from scene.gs_a4_pipeline import (  # noqa: E402
    A4Ledger, A4SnapshotFilter, build_cloud_snapshot, new_batch_watermarks,
    next_batch_size, update_lag)


def _camera(ts, md5='x', R=None, T=None):
    return SimpleNamespace(
        header_ts=float(ts),
        R=np.eye(3, dtype=np.float32) if R is None else R,
        T=np.zeros(3, dtype=np.float32) if T is None else T,
        fx=10.0, fy=10.0, cx=16.0, cy=12.0,
        image_width_input=32, image_height_input=24,
        frame_uid=int(ts * 10), uid=int(ts * 10), image_md5=md5,
        original_image=torch.zeros((3, 24, 32)))


class _FakeRender:
    def __init__(self, depth_value=2.0, calls=None):
        self.depth_value = depth_value
        self.calls = calls if calls is not None else []

    def __call__(self, cam, gaussians, pipe, bg, scaling_modifier=1.0):
        self.calls.append(float(cam.FoVx))
        depth = torch.full((1, 24, 32), self.depth_value)
        alpha = torch.ones((24, 32))
        return dict(surf_depth=depth, rend_alpha=alpha)


def _fake_gaussians(n=64):
    g = SimpleNamespace()
    g.get_xyz = torch.zeros((n, 3))
    return g


def test_snapshot_contract():
    q = A3ObservationQueue()
    q.note_arrival(_camera(10.0, 'train10'), split='train',
                   arrival_mono=100.0, boxes=[[1, 1, 5, 5]])
    q.note_arrival(_camera(10.4, 'test10'), split='test', is_test=True,
                   arrival_mono=100.5, boxes=[[1, 1, 5, 5]])
    snap = build_cloud_snapshot(q, 10.05, decision_mono=101.0)
    assert snap['status'] == 'matched', snap['status']
    assert abs(snap['dt'] - 0.05) < 1e-9
    obs = snap['obs']
    assert obs['image_md5'] == 'train10' and obs['boxes'] == ((1.0, 1.0, 5.0, 5.0),)
    assert 'camera' not in obs and 'original_image' not in obs
    assert isinstance(obs['w2c'], np.ndarray) and obs['w2c'].shape == (4, 4)
    # the test-split observation must never be borrowed for training clouds
    q2 = A3ObservationQueue()
    q2.note_arrival(_camera(10.0, 'test10'), split='test', is_test=True,
                    arrival_mono=100.0, boxes=[[1, 1, 5, 5]])
    assert build_cloud_snapshot(q2, 10.0, decision_mono=101.0)['status'] == 'no_obs'
    # dt gate: 0.3 s does not match
    assert build_cloud_snapshot(q, 10.3, decision_mono=101.0)['status'] == 'dt_fail'
    # causal: an observation that arrived after the decision is not eligible
    q3 = A3ObservationQueue()
    q3.note_arrival(_camera(10.0, 'late'), split='train', arrival_mono=200.0,
                    boxes=[])
    assert build_cloud_snapshot(q3, 10.0, decision_mono=150.0)['status'] == 'no_obs'
    print('PASS snapshot_contract', json.dumps(
        dict(status=snap['status'], dt=snap['dt'])))


def test_snapshot_filter_rejects():
    import gaussian_renderer
    calls = []
    fake = _FakeRender(calls=calls)
    original = gaussian_renderer.render
    gaussian_renderer.render = fake
    try:
        q = A3ObservationQueue()
        q.note_arrival(_camera(20.0, 'tr20'), split='train',
                       arrival_mono=300.0, boxes=[[0, 0, 31, 23]])
        snap = build_cloud_snapshot(q, 20.0, decision_mono=301.0)
        f = A4SnapshotFilter(_fake_gaussians(), pipe=SimpleNamespace(),
                             background=torch.zeros(3), detections={},
                             map_lock=None, model_path=None)
        xyz = np.array([[0.0, 0.0, 1.0], [0.1, 0.0, 1.5],
                        [-0.1, 0.0, 2.1], [0.0, 0.0, 5.0]], dtype=np.float32)
        keep, info = f.filter_points(xyz, snap, is_bootstrap=False)
        assert info['reason'] == 'filtered' and int(info['rejected']) == 3, info
        assert bool(keep[-1])
        # same snapshot frame twice in one batch -> exactly one render
        cache = {}
        f.filter_points(xyz, snap, render_cache=cache)
        f.filter_points(xyz, snap, render_cache=cache)
        assert len(calls) == 2, len(calls)  # 1 uncached + 1 shared
        assert f.stats['render_cache_hits'] == 1
        # dt-fail snapshot passes as unknown and renders nothing
        n_before = len(calls)
        keep2, info2 = f.filter_points(xyz, {'status': 'dt_fail', 'obs': None})
        assert bool(keep2.all()) and info2['reason'] == 'snapshot_dt_fail'
        assert len(calls) == n_before
        # no box -> pass, no render
        q2 = A3ObservationQueue()
        q2.note_arrival(_camera(30.0, 'tr30'), split='train',
                        arrival_mono=400.0, boxes=[])
        snap_no_box = build_cloud_snapshot(q2, 30.0, decision_mono=401.0)
        keep3, info3 = f.filter_points(xyz, snap_no_box)
        assert bool(keep3.all()) and info3['reason'] == 'no_box'
        # bootstrap -> pass
        keep4, info4 = f.filter_points(xyz, snap, is_bootstrap=True)
        assert bool(keep4.all()) and info4['reason'] == 'bootstrap_no_map'
        print('PASS snapshot_filter_rejects', json.dumps(
            dict(rejected=info['rejected'], calls=len(calls),
                 cache_hits=f.stats['render_cache_hits'])))
    finally:
        gaussian_renderer.render = original


def test_batch_oldest_first():
    assert next_batch_size(0, 8) == 1
    assert next_batch_size(1, 8) == 2
    assert next_batch_size(7, 8) == 8
    assert next_batch_size(100, 8) == 8
    # simulate the provider drain: fifo queue, oldest first, nothing skipped
    q = queue.Queue()
    for i in range(20):
        q.put(i)
    seen = []
    batches = []
    while True:
        try:
            first = q.get(timeout=0.01)
        except queue.Empty:
            break
        take = next_batch_size(q.qsize(), 8)
        batch = [first]
        for _ in range(take - 1):
            try:
                batch.append(q.get_nowait())
            except queue.Empty:
                break
        batches.append(batch)
        seen.extend(batch)
    assert seen == list(range(20)), seen
    assert batches[0] == list(range(8))
    assert [len(b) for b in batches] == [8, 8, 4]
    print('PASS batch_oldest_first', json.dumps(dict(sizes=[len(b) for b in batches])))


def test_ledger_and_watermark(tmp='/tmp/gs_a4_ledger_test.csv'):
    ledger = A4Ledger(tmp)
    rows = [
        dict(cloud_id=1, source_ts=10.0, arrival_mono_ns=1, committed=True),
        dict(cloud_id=2, source_ts=10.02, arrival_mono_ns=2, committed=True),
        dict(cloud_id=3, source_ts=10.04, arrival_mono_ns=3, committed=False),
    ]
    for row in rows:
        ledger.write(row)
    ledger.close()
    with open(tmp) as fh:
        got = list(csv.DictReader(fh))
    assert [int(r['cloud_id']) for r in got] == [1, 2, 3]
    assert set(A4Ledger.FIELDS).issubset(set(got[0].keys()))
    Path(tmp).unlink()

    wm = new_batch_watermarks()
    last = None
    for row in rows[:2]:
        if row['committed']:
            last = row['source_ts'] if last is None else max(last, row['source_ts'])
        update_lag(wm, 10.5, last)
    assert abs(wm['current_source_lag_sec'] - 0.48) < 1e-9
    # a non-committed message must not advance the watermark
    update_lag(wm, 10.5, last)
    assert abs(wm['current_source_lag_sec'] - 0.48) < 1e-9
    update_lag(wm, 10.5, 10.3)
    assert abs(wm['current_source_lag_sec'] - 0.2) < 1e-9
    assert abs(wm['max_source_lag_sec'] - 0.5) < 1e-9
    print('PASS ledger_and_watermark', json.dumps(
        dict(lag=wm['current_source_lag_sec'], max_lag=wm['max_source_lag_sec'])))


def test_default_off():
    import scene
    import inspect
    sig = inspect.signature(scene.PointCloudProvider.__init__)
    assert sig.parameters['a4_batch_enabled'].default is False
    assert sig.parameters['a4_snapshot_filter'].default is None
    src = Path(A4_SOURCE / 'train_slam.py').read_text()
    assert "--gs_a4_batch_enabled', action='store_true', default=False" in src
    assert "--gs_a4_snapshot_filter', action='store_true', default=False" in src
    print('PASS default_off')


def main():
    test_snapshot_contract()
    test_snapshot_filter_rejects()
    test_batch_oldest_first()
    test_ledger_and_watermark()
    test_default_off()
    print('ALL_GS_A4_CONTRACT_TESTS_PASS')


if __name__ == '__main__':
    main()
