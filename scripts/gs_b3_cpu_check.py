#!/usr/bin/env python3
"""GS-B3 CPU checks: R2 window sampler + R3 history-replay guards.

No CUDA render/training is performed.  The R3 checks import the *isolated*
runtime fork under output/s6/gs_budget_b3/r3_runtime (B1 bytes + patch), not
the working-tree train_slam.py.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import sys
import tempfile
from argparse import Namespace
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R3 = ROOT / 'output/s6/gs_budget_b3/r3_runtime'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))


def _fail(checks, name, detail):
    checks.append(dict(name=name, ok=False, detail=str(detail)))


def check_r2(checks):
    import gs_b3_r2_window32 as r2
    manifest = json.loads((ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json').read_text())
    train = manifest['train']
    rows, bounds = r2.build_window_sequence(3000, 0, train)
    times = [float(e['source_time']) for e in train]
    names = []
    def ok(name, cond, detail=None):
        checks.append(dict(name='r2_' + name, ok=bool(cond), detail=detail))
        if not cond:
            names.append(name)
    ok('steps_3000', len(rows) == 3000 and len(bounds) == 3000)
    ok('endpoints', abs(rows[0]['sample_time'] - min(times)) < 1e-9
       and abs(rows[-1]['sample_time'] - max(times)) < 1e-9)
    ok('monotonic_clock', all(b['sample_time'] >= a['sample_time']
                              for a, b in zip(bounds, bounds[1:])))
    ok('first_window_min', rows[0]['window_size'] == 1)
    ok('window_le_32', all(r['window_size'] <= 32 for r in rows))
    ok('last_window_32', rows[-1]['window_size'] == 32)
    ok('no_future_frame', all(
        r['source_time'] <= r['sample_time'] + 1e-9
        and r['window_last_source_time'] <= r['sample_time'] + 1e-9
        for r in rows))
    ok('arrival_monotonic', all(b['n_arrived'] >= a['n_arrived']
                                for a, b in zip(bounds, bounds[1:])))
    ok('all_boundaries_checked', all(b['future_excluded'] for b in bounds))
    sha1 = hashlib.sha256(','.join(str(r['train_index']) for r in rows).encode()).hexdigest()
    rows2, _ = r2.build_window_sequence(3000, 0, train)
    sha2 = hashlib.sha256(','.join(str(r['train_index']) for r in rows2).encode()).hexdigest()
    ok('deterministic_seed0', sha1 == sha2, sha1)
    rows3, _ = r2.build_window_sequence(3000, 1, train)
    sha3 = hashlib.sha256(','.join(str(r['train_index']) for r in rows3).encode()).hexdigest()
    ok('seed_changes_sequence', sha1 != sha3)
    return dict(sequence_sha256=sha1, clock_first=rows[0]['sample_time'],
                clock_last=rows[-1]['sample_time'])


def _load_r3_modules():
    # The isolated fork must be first so `scene` resolves to its local copy.
    sys.path.insert(0, str(R3))
    for name in list(sys.modules):
        if name == 'scene' or name.startswith('scene.'):
            del sys.modules[name]
    import scene  # noqa: F401
    spec = importlib.util.spec_from_file_location('b3_r3_train_slam', R3 / 'train_slam.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return scene, module


class _FakeCam:
    def __init__(self, uid, ts=0.0):
        self.uid = uid
        self.frame_uid = uid
        self.header_ts = ts
        self.lidar_depth = object()
        self.lidar_input_provenance = {'input_id': 'p%d' % uid}
        self.flow_occurrence_id = 'occ%d' % uid


class _FakeProvider:
    def __init__(self, window=(), history=None):
        self.window = list(window)
        self.history = None if history is None else list(history)
        self.sample_calls = 0
        self.priority_calls = 0
        self.stats = dict(pool_size=0 if self.history is None else len(self.history),
                          window_size=len(self.window), overlap=0)

    def get_train_priority_cameras(self):
        return list(self.window)

    def sample_history_train_camera(self, randint, exclude=None):
        self.sample_calls += 1
        excluded = set(int(u) for u in (exclude or ()))
        pool = [c for c in (self.history or [])
                if int(getattr(c, 'frame_uid', c.uid)) not in excluded]
        if not pool:
            return None
        return pool[randint(0, len(pool) - 1)]

    def history_pool_stats(self):
        return self.stats


def _args(**kw):
    base = dict(new_frame_priority_n=0, provider_new_frame_priority_n=0,
                history_replay_every=0, history_replay_prob=0.0,
                history_replay_log='', mixed_batch=False,
                recent_sampling_window=0, sample_recent_prob=0.0)
    base.update(kw)
    return Namespace(**base)


def check_r3(checks):
    scene, r3 = _load_r3_modules()

    def ok(name, cond, detail=None):
        checks.append(dict(name='r3_' + name, ok=bool(cond), detail=detail))

    # Default off: no RNG draw, no provider call, no log file.
    off = r3.BudgetAllocator(_args())
    ok('default_off_prob', off.replay_prob == 0.0)
    provider = _FakeProvider()
    ok('default_off_no_candidate', off.history_candidate(provider) is None)
    ok('default_off_no_provider_call',
       provider.sample_calls == 0 and off.history_stats()['draws'] == 0)
    stack_cam = _FakeCam(10)
    provider = _FakeProvider(window=[stack_cam])
    provider.provider_priority_candidate = lambda p, s: (setattr(provider, 'priority_calls', provider.priority_calls + 1) or stack_cam)
    cam, tag, _ = r3._choose_viewpoint_camera(
        _args(), off, provider, [stack_cam], 0)
    ok('default_off_original_chain', tag == '' and cam is stack_cam
       and provider.sample_calls == 0 and provider.priority_calls == 0)

    # Independent RNG and p=0.3 hit/miss prefix.
    alloc = r3.BudgetAllocator(_args(history_replay_prob=0.3))
    ref = r3.Random(0)
    fake_history = [_FakeCam(1)]
    provider = _FakeProvider(window=[_FakeCam(100)], history=fake_history)
    expected_hits = []
    expected_sel = []
    mismatches = 0
    for _ in range(200):
        hit = ref.random() < 0.3
        expected_hits.append(hit)
        got = alloc.history_candidate(provider)
        if hit:
            expected_sel.append(True)
            ref.randint(0, 0)  # one-item uniform draw consumes the same RNG
            if got is None:
                mismatches += 1
        else:
            expected_sel.append(False)
            if got is not None:
                mismatches += 1
    ok('p03_prefix_matches_Random0', mismatches == 0, mismatches)
    ok('p03_hits_recorded', alloc.history_stats()['hits'] == sum(expected_hits))
    ok('p03_selected_recorded', alloc.history_stats()['selected'] == sum(expected_sel))

    # Empty pool: hit falls back to None, original chain then runs.
    alloc_empty = r3.BudgetAllocator(_args(history_replay_prob=1.0))
    provider = _FakeProvider(window=[stack_cam], history=[])
    provider.provider_priority_candidate = lambda p, s: (setattr(provider, 'priority_calls', provider.priority_calls + 1) or None)
    cam, tag, _ = r3._choose_viewpoint_camera(
        _args(), alloc_empty, provider, [stack_cam], 0)
    ok('empty_pool_falls_back', alloc_empty.history_stats()['pool_empty'] == 1
       and tag == '' and cam is stack_cam)
    ok('empty_pool_no_phantom_priority', provider.priority_calls == 0)

    # History hit does not call provider priority and returns the exact object.
    alloc_hit = r3.BudgetAllocator(_args(history_replay_prob=1.0,
                                          provider_new_frame_priority_n=1))
    hist = _FakeCam(7, 3.0)
    win = _FakeCam(9, 4.0)
    provider = _FakeProvider(window=[win], history=[hist])
    provider.provider_priority_candidate = lambda p, s: (setattr(provider, 'priority_calls', provider.priority_calls + 1) or win)
    cam, tag, _ = r3._choose_viewpoint_camera(
        _args(provider_new_frame_priority_n=1), alloc_hit, provider,
        [win, hist], 0)
    ok('history_hit_tag', tag == 'history' and cam is hist)
    ok('history_hit_no_priority_call', provider.priority_calls == 0)
    ok('history_identity_preserved',
       cam.lidar_depth is hist.lidar_depth
       and cam.lidar_input_provenance == hist.lidar_input_provenance
       and cam.flow_occurrence_id == hist.flow_occurrence_id)

    # In-memory pool: appends only once, excludes current window, empty -> None.
    provider = object.__new__(scene.CameraProvider)
    provider._history_pool = []
    provider._history_pool_uids = set()
    provider._train_cameras = deque([win])
    provider._cameras_lock = __import__('threading').RLock()
    provider._ingest_error = None
    ok('pool_append_new', provider._note_history_camera(hist))
    ok('pool_append_duplicate_rejected', not provider._note_history_camera(hist))
    other = _FakeCam(8, 2.0)
    provider._history_pool.append(other)
    provider._history_pool_uids.add(8)
    provider._train_cameras = deque([win, hist])
    got = provider.sample_history_train_camera(lambda a, b: a, exclude=[win.uid])
    ok('pool_excludes_current_window', got is other, got.uid)
    provider._train_cameras = deque([hist, other])
    ok('pool_empty_returns_none', provider.sample_history_train_camera(lambda a, b: a) is None)
    stats = provider.history_pool_stats()
    ok('pool_stats_overlap', stats['overlap'] == 2 and stats['window_size'] == 2)

    # Per-selection audit writer.
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / 'history_replay_log.csv'
        alloc_log = r3.BudgetAllocator(_args(history_replay_prob=0.3,
                                             history_replay_log=str(log)))
        alloc_log.note_history_selection(5, hist, 'history', _FakeProvider(window=[win]))
        rows = list(csv.DictReader(open(log)))
        ok('audit_csv_written', len(rows) == 1 and rows[0]['budget_tag'] == 'history'
           and rows[0]['in_provider_window'] == 'False')
        alloc_log.close_history_log()
    return dict(p03_stats=alloc.history_stats(), empty_stats=alloc_empty.history_stats())


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    checks = []
    r2 = check_r2(checks)
    r3 = check_r3(checks)
    failed = [c['name'] for c in checks if not c['ok']]
    payload = dict(schema='gs-b3-cpu-check-v1', r2=r2, r3=r3,
                   checks=checks, n=len(checks), failed=failed,
                   ok=not failed)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(ok=not failed, n=len(checks), failed=failed), indent=2))
    return 0 if not failed else 1


if __name__ == '__main__':
    raise SystemExit(main())
