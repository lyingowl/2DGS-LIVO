#!/usr/bin/env python3
"""SVC-D2 revision3 CPU exact-boundary counterexamples.

No ROS master, bag, GPU rasterizer, CUDA device, or training process starts.
This module reuses the revision2 CPU harness for its real CameraProvider
ingestion/acceptance, BoundaryLedger, StopGate, DynamicVoxelMap, D1 controlled
commit, and the *actual production live-loop dispatch block extracted from
train_slam.py by AST*.  The snapshot helper is never called by hand as a
stand-in for a production clear.

Counterexamples (a 3-hit non-empty single group and a mixed-age group):
  * expiry - 1 ns: no message, no metrics, armed expiry unchanged
  * expiry exactly: no message, no metrics, armed expiry unchanged
  * expiry + 1 ns: exactly one empty clear, armed released
  * repeat poll at +1 ns: no duplicate clear

The equality case must stay quiet because the shared gate's accepted contract
is ``publish_age <= 0.1 s`` (strictly older than 100 ms is late).

Run:
    CUDA_VISIBLE_DEVICES="" python scripts/test_dynamic_order_live_revision3.py \
      --json output/s6/tmr_preflight/dynamic_order_live/revision3/results/cpu_revision3.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts/audit_geom_gate/rostub')]

_spec = importlib.util.spec_from_file_location(
    'rev2_cpu_harness', ROOT / 'scripts/test_dynamic_order_live_revision2.py')
REV2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(REV2)

PASSED = []


def check(name):
    PASSED.append(name)
    print('SVC-D2 REV3 CPU CHECK PASS: %s' % name)


def _poll(case, clock_ns):
    case['clock'].set(clock_ns)
    before = len(case['publisher'].messages)
    metrics, armed = REV2._dispatch(case['env'])
    after = len(case['publisher'].messages)
    return {
        'clock_ns': int(clock_ns),
        'poll_reason': case['env'].get('_live_result', {}).get('reason'),
        'metrics_present': metrics is not None,
        'published_cells': (None if metrics is None
                            else int(metrics['published_cells'])),
        'publish_age_sec': (None if metrics is None
                            else metrics.get('source_to_publish_latency_sec')),
        'gate_reason': (None if metrics is None
                        else metrics.get('gate_reason')),
        'armed_after': armed,
        'publisher_messages_before': before,
        'publisher_messages_after': after,
        'new_message_widths': [m.width for m in
                               case['publisher'].messages[before:after]],
    }


def _assert_boundary_sequence(observations, expiry, expected_gate_reasons):
    minus1 = observations['minus_1ns']
    at = observations['at_expiry']
    plus1 = observations['plus_1ns']
    repeat = observations['repeat_after_plus1']

    # expiry - 1 ns and expiry: still fresh for the unchanged gate, so the
    # production dispatcher must not call the snapshot helper at all.
    for label, row in (('minus_1ns', minus1), ('at_expiry', at)):
        assert row['metrics_present'] is False, (label, row)
        assert row['armed_after'] == expiry, (label, row)
        assert row['publisher_messages_after'] == row[
            'publisher_messages_before'], (label, row)
        assert row['new_message_widths'] == [], (label, row)
        assert row['poll_reason'] == 'no_pending', (label, row)

    # expiry + 1 ns: exactly one width-0 clear through the shared gate.  The
    # gate reason differs by composition (a single group also ages out the
    # latest reference -> clock_unbound; the mixed group has a newer reference
    # and reports publish_late), but both are the >100 ms late branch.
    assert plus1['metrics_present'] is True, plus1
    assert plus1['published_cells'] == 0, plus1
    assert plus1['poll_reason'] == 'no_pending', plus1
    assert plus1['gate_reason'] in expected_gate_reasons, plus1
    assert plus1['publisher_messages_after'] == 1 + plus1[
        'publisher_messages_before'], plus1
    assert plus1['new_message_widths'] == [0], plus1
    assert plus1['armed_after'] is None, plus1

    # The real local clear disarmed the group; a repeated poll must not clear.
    assert repeat['metrics_present'] is False, repeat
    assert repeat['armed_after'] is None, repeat
    assert repeat['publisher_messages_after'] == repeat[
        'publisher_messages_before'], repeat
    assert repeat['new_message_widths'] == [], repeat


def scenario_single_group_boundary():
    """3-hit non-empty single group: quiet at equality, clear at +1 ns."""
    with tempfile.TemporaryDirectory() as td:
        case = REV2._drive_three_commits(td, 'rev3-single')
        try:
            expiry = int(case['expected_expiry_ns'])
            assert case['commits'][-1]['published_cells'] > 0
            assert case['commits'][-1]['confirmed_cells'] >= 3
            assert case['commits'][-1]['armed_expiry_ns'] == expiry
            baseline_messages = len(case['publisher'].messages)

            observations = {
                'minus_1ns': _poll(case, expiry - 1),
                'at_expiry': _poll(case, expiry),
                'plus_1ns': _poll(case, expiry + 1),
                'repeat_after_plus1': _poll(case, expiry + 1),
            }
            _assert_boundary_sequence(
                observations, expiry, {'clock_unbound', 'publish_late'})
            result = {
                'expiry_ns': expiry,
                'commits_last': case['commits'][-1],
                'publisher_messages_at_nonempty_publish': baseline_messages,
                'observations': observations,
            }
            check('single 3-hit non-empty group: expiry-1/expiry quiet with '
                  'armed unchanged, expiry+1 one empty clear, repeat quiet')
            return result
        finally:
            REV2._close_case(case)


def _mixed_age_case(td):
    clock = REV2.TDL.FakeClock(50_000_000)
    controller = REV2._controller(
        REV2._ledger(Path(td) / 'rev3-mixed-ledger'), REV2._gate(clock),
        REV2._map(clock), clock)
    cameras = {}
    plan = [
        (380, 1000.00, 45_000_000, [[0.0, 0.0, 2.0]]),
        (381, 1000.03, 65_000_000, [[0.0, 0.0, 2.0]]),
        (382, 1000.06, 85_000_000, [[0.0, 0.0, 2.0]]),
        (383, 1000.10, 105_000_000, [[1.0, 0.0, 2.0]]),
        (384, 1000.13, 125_000_000, [[1.0, 0.0, 2.0]]),
        (385, 1000.16, 145_000_000, [[1.0, 0.0, 2.0]]),
    ]
    for i, (uid, header, recv, _) in enumerate(plan):
        cameras[str(uid)] = REV2._camera(
            uid, REV2._image(uid), header, REV2._prov(80 + i),
            'rev3-age-%d' % i, recv)

    class FakeProvider:
        def borrow_train_camera(self, uid):
            return cameras.get(str(uid))

    publisher = REV2.CapturePublisher()
    env = REV2._make_env(
        controller, FakeProvider(), publisher, clock,
        REV2.TDL._fake_render(np.zeros((0, 3), dtype=np.float32)))
    commits = []
    for i, (uid, header, recv, points) in enumerate(plan):
        clock.set(recv + 5_000_000)
        assert controller.note_camera_accepted(
            cameras[str(uid)], split='train', is_test_frame=False,
            history=False, now_mono_ns=clock())['accepted']
        env['_dynamic_order_live_render'] = REV2.TDL._fake_render(
            np.asarray(points, dtype=np.float32))
        metrics, expiry = REV2._dispatch(env)
        assert metrics is not None
        commits.append({
            'uid': uid,
            'recv_ns': recv,
            'published_cells': int(metrics['published_cells']),
            'confirmed_cells': int(metrics['confirmed_cells']),
            'expiry_mono_ns': metrics['expiry_mono_ns'],
            'armed_expiry_ns': expiry,
        })
    return controller, publisher, env, clock, commits


def scenario_mixed_age_boundary():
    """Old A cells + fresh B reference: same boundary on the earliest expiry."""
    ctx = tempfile.TemporaryDirectory()
    controller, publisher, env, clock, commits = _mixed_age_case(ctx.name)
    try:
        expiry = int(commits[-1]['expiry_mono_ns'])
        assert expiry == 185_000_000, commits[-1]
        assert int(commits[-1]['armed_expiry_ns']) == expiry
        assert int(commits[-1]['published_cells']) > 0
        case = {
            'publisher': publisher,
            'env': env,
            'clock': clock,
        }
        observations = {
            'minus_1ns': _poll(case, expiry - 1),
            'at_expiry': _poll(case, expiry),
            'plus_1ns': _poll(case, expiry + 1),
            'repeat_after_plus1': _poll(case, expiry + 1),
        }
        _assert_boundary_sequence(observations, expiry, {'publish_late'})
        assert observations['plus_1ns']['publish_age_sec'] == 0.100000001
        result = {
            'old_group_last_recv_ns': 85_000_000,
            'latest_reference_recv_ns': 145_000_000,
            'group_expiry_ns': expiry,
            'newest_member_would_expire_ns': 245_000_000,
            'commits_last': commits[-1],
            'observations': observations,
        }
        check('mixed-age group: earliest expiry honored; expiry-1/expiry quiet '
              'with armed unchanged, expiry+1 one empty clear, repeat quiet')
        return result
    finally:
        try:
            controller.shutdown()
        finally:
            ctx.cleanup()


def scenario_static_contract():
    """The live comparison is strict and the gate contract is unchanged."""
    segment = REV2.LIVE_SEGMENT
    gate_source = (ROOT / 'utils/evidence_clock.py').read_text(encoding='utf-8')
    result = {
        'live_due_comparison_strict': (
            '_live_expiry_now_ns > int(' in segment
            and '_live_expiry_now_ns >= int(' not in segment),
        'gate_publish_late_strictly_older_than_100ms': (
            'if publish_age_ns > float(max_publish_age_ns):' in gate_source),
        'gate_thresholds_unchanged': (
            'PUBLISH_MAX_AGE_NS' in gate_source
            and 'max_publish_age_ns=PUBLISH_MAX_AGE_NS' in gate_source),
    }
    assert result['live_due_comparison_strict'], result
    assert result['gate_publish_late_strictly_older_than_100ms'], result
    assert result['gate_thresholds_unchanged'], result
    check('production due comparison is strict >; gate stays <= 0.1 s fresh')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', default='')
    args = parser.parse_args()
    # CPU-only contract check: keep the production ingestion code path but do
    # not require a CUDA device for the mocked camera tensors.
    original_cuda = torch.Tensor.cuda
    torch.Tensor.cuda = lambda self, *a, **k: self
    try:
        payload = {
            'schema': 'tmr-dynamic-order-live-revision3-cpu-v1',
            'single_group_exact_boundary': scenario_single_group_boundary(),
            'mixed_age_exact_boundary': scenario_mixed_age_boundary(),
            'static_contract': scenario_static_contract(),
            'passed': 0,
            'failed': 0,
            'total': len(PASSED),
            'cuda_visible_devices': os.environ.get('CUDA_VISIBLE_DEVICES'),
            'production_dispatcher': 'train_slam.py live block extracted by AST',
            'not_validated': [
                'real GPU render cost / 0.1 s reachability',
                'actual ROS publish/subscriber timing',
                'actual bag/run identity per accepted frame',
            ],
        }
    finally:
        torch.Tensor.cuda = original_cuda
    payload['passed'] = len(PASSED)
    payload['total'] = len(PASSED)
    text = json.dumps(payload, indent=2, sort_keys=True) + '\n'
    print(text)
    if args.json:
        target = Path(args.json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
    print('SVC-D2 REV3 CPU RESULT: %d passed / 0 failed / %d total'
          % (len(PASSED), len(PASSED)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
