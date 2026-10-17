#!/usr/bin/env python3
"""CPU prototype checks using production DynamicVoxelMap/evidence/StopGate.

No ROS, bag, rasterizer, GPU, or training loop is started.  The voxel class and
candidate helper below are compiled from the real train_slam.py definitions;
only camera/depth inputs and the new scheduler's time/clock sources are
deterministic.  Revision 1 adds the reviewed split/source admission, controlled
commit, cell-window, audit-budget/terminal, I/O, and concurrency counterexamples.
Revision 2 adds strict terminal type/semantics, actual UTF-8 sidecar budget, and
pre-truncation incomplete counterexamples.
"""
from __future__ import annotations

import ast
from collections import deque
import copy
from dataclasses import FrozenInstanceError
import json
import math
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.dynamic_order import (  # noqa: E402
    CELL_SUMMARY_CAPACITY,
    DynamicOrderAudit,
    OrderedDynamicObservationScheduler,
    admit_train_frame,
    commit_admitted_observation,
    read_trace_terminal,
    summarize_touched_cells,
    trace_terminal_path,
)
from utils.evidence_clock import build_evidence, evaluate_publish_gate  # noqa: E402
from utils.stop_gate import StopGate, run_guarded  # noqa: E402


RUN_ID = 'run-revision1'
BAG_SHA = 'b' * 64
_UNSET = object()


def _real_production_helpers():
    path = ROOT / 'train_slam.py'
    parsed = ast.parse(path.read_text(encoding='utf-8'))
    names = {
        '_camera_w2c', '_camera_intrinsics', '_dynamic_mask_to_world_points',
        '_compute_dynamic_candidates', 'DynamicVoxelMap',
    }
    nodes = [node for node in parsed.body
             if getattr(node, 'name', None) in names]
    namespace = {
        'np': np, 'torch': torch, 'time': time, 'threading': threading,
        'deque': deque, 'validate_evidence': __import__(
            'utils.evidence_clock', fromlist=['validate_evidence']).validate_evidence,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), namespace)
    return namespace


def _provenance(record_index=7, progress=10.0, run=RUN_ID, sha=BAG_SHA):
    """Exact shape produced by BagRecordProvenanceReader._as_provenance."""
    return {
        'schema': 'tmr-bag-record-provenance-v1',
        'scope': 'bag_record',
        'input_id': '%s:%d' % (run, record_index),
        'bag_run_id': run,
        'bag_sha256': sha,
        'bag_record_index': record_index,
        'bag_progress_sec': float(progress),
        'publication_time': 1000.0 + float(progress),
        'components': [{'publication_time': 1000.0 + float(progress),
                        'source_time': None}],
        'reason': ('record-level bag boundary only; message-internal source '
                   'composition unknown'),
    }


def _classification(provenance=None, status='admitted'):
    """Shape matching BoundaryLedger.classify bag_record rows."""
    if provenance is None:
        return {'status': status, 'input_id': None, 'progress': None,
                'provenance_scope': 'bag_record'}
    return {
        'status': status,
        'input_id': provenance['input_id'],
        'bag_record_index': provenance['bag_record_index'],
        'progress': provenance['bag_progress_sec'],
        'provenance_scope': provenance['scope'],
    }


def _admit(label='event', *, split='train', accepted=True,
           accept_event='accept_train', is_test_frame=False, history=False,
           provenance=_UNSET, classification=_UNSET, camera_ts=10.0,
           pair_ts=10.0, occurrence=None, uid=None):
    if provenance is _UNSET:
        provenance = _provenance(record_index=7, progress=camera_ts)
    if classification is _UNSET:
        classification = _classification(provenance)
    return admit_train_frame(
        frame_occurrence=occurrence or ('rgb-occ-' + label),
        frame_uid=uid or ('frame-' + label),
        camera_source_ts=camera_ts, pair_source_ts=pair_ts,
        split=split, accepted=accepted, is_test_frame=is_test_frame,
        history=history, lidar_input_provenance=provenance,
        source_classification=classification, accept_event=accept_event,
        expected_bag_run_id=RUN_ID, expected_bag_sha256=BAG_SHA)


def _evidence(evidence_id, recv_ns, source_ts, *, pair_ts=None, domain='domain-a',
              stream='cloud-topic'):
    return build_evidence(
        evidence_id, recv_ns, domain, source_ts, stream,
        pair_source_ts=source_ts if pair_ts is None else pair_ts,
        pair_max_dt_sec=0.1)


def _event(scheduler, label, source_ts, recv_ns, *, pair_ts=None,
           camera_ts=None, evidence_id=None, domain='domain-a',
           stream='cloud-topic', now_ns=None, admission=None,
           provenance=_UNSET, classification=_UNSET):
    pair = source_ts if pair_ts is None else pair_ts
    camera = source_ts if camera_ts is None else camera_ts
    if admission is None:
        admission = _admit(
            label, provenance=provenance, classification=classification,
            camera_ts=camera, pair_ts=pair)
    evidence = _evidence(evidence_id or ('msg-' + label), recv_ns, source_ts,
                         pair_ts=pair, domain=domain, stream=stream)
    outcome = scheduler.offer(
        admission=admission, evidence=evidence,
        now_mono_ns=recv_ns if now_ns is None else now_ns)
    return outcome, evidence, admission


def _gate_with_clock(fake_now, *, ready=0, deadline=10 ** 15,
                     margin=500_000_000):
    gate = StopGate(enabled=True, margin_ns=margin, clock=lambda: fake_now[0])
    gate.bind(ready, deadline, now=ready)
    return gate


class _FailingStream:
    """Real OSError injection for the stream, not for the audit helper."""

    def __init__(self, operation, message='disk full'):
        self.operation = operation
        self.message = message

    def write(self, data):
        if self.operation == 'write':
            raise OSError(self.message)
        return len(data)

    def flush(self):
        if self.operation == 'flush':
            raise OSError(self.message)

    def close(self):
        return None


def main():
    prod = _real_production_helpers()
    camera = SimpleNamespace(
        R=np.eye(3, dtype=np.float32), T=np.zeros(3, dtype=np.float32),
        fx=2.0, fy=2.0, cx=1.0, cy=1.0,
    )
    mask = torch.tensor([[False, True, False], [False, False, False],
                         [False, False, False]])
    depth = torch.tensor([[float('inf'), 4.0, float('inf')],
                          [float('inf')] * 3, [float('inf')] * 3])
    candidates = prod['_compute_dynamic_candidates'](
        mask, depth, 0.0, max_dt=0.1, cam=camera)
    np.testing.assert_allclose(candidates, [[0.0, -2.0, 4.0]], atol=1e-6)

    checks = {}
    base = 1_000_000_000

    # ── Revision-1 F1: post-split train acceptance and data-driven source ──
    off = OrderedDynamicObservationScheduler()
    off_result, _, _ = _event(off, 'off', 10.0, base)
    checks['default_off_no_admission'] = (
        off_result['reason'] == 'disabled' and off.snapshot()['pending'] is None)

    valid = _admit('valid')
    invalid = {
        'test': _admit('test', split='test', is_test_frame=True),
        'heldout': _admit('heldout', split='heldout'),
        'history': _admit('history', history=True),
        'unaccepted': _admit('unaccepted', accepted=False, accept_event=None),
    }
    checks['train_admission_requires_accept_event_train_split'] = (
        valid.allowed and valid.reason is None and valid.split == 'train'
        and valid.permission is not None
        and valid.permission.status == 'admitted')
    checks['test_heldout_history_unaccepted_denied'] = (
        {name: row.reason for name, row in invalid.items()}
        == {'test': 'split_not_train', 'heldout': 'heldout_not_train',
            'history': 'history_not_train', 'unaccepted': 'not_accepted'})

    future_prov = _provenance(record_index=8, progress=11.0)
    future_adm = _admit('future', provenance=future_prov,
                        classification=_classification(future_prov, status='future'),
                        camera_ts=11.0, pair_ts=11.0)
    unknown_adm = _admit('unknown', provenance=None,
                         classification={'status': 'unknown'},
                         camera_ts=12.0, pair_ts=12.0)
    bad_run = _admit('bad-run', provenance=_provenance(run='other-run'))
    checks['unknown_future_and_wrong_run_denied'] = (
        unknown_adm.reason == 'source_unknown'
        and future_adm.reason == 'source_future'
        and bad_run.reason == 'source_run_mismatch'
        and all(not row.allowed for row in (unknown_adm, future_adm, bad_run)))

    try:
        valid.allowed = False
    except FrozenInstanceError:
        frozen_ok = True
    else:
        frozen_ok = False
    changed_prov = _provenance(record_index=7, progress=10.0)
    changed_prov['publication_time'] += 1.0
    changed_adm = _admit('changed', provenance=changed_prov)
    checks['permission_is_frozen_and_digest_binds_provenance'] = (
        frozen_ok and valid.permission.digest == _admit('same').permission.digest
        and valid.permission.digest != changed_adm.permission.digest)

    scheduler = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    voxels = prod['DynamicVoxelMap'](
        voxel_size=1.0, min_hits=3, max_age_sec=0.5,
        min_observation_dt=0.01, min_observation_span_sec=0.05,
        observation_window_sec=0.5, ordered=True, clock_domain='domain-a',
        expected_stream_id='cloud-topic', pair_max_dt_sec=0.1)

    fake_now = [base]
    gate = _gate_with_clock(fake_now)

    def consume(label, source_ts, recv_ns):
        result, evidence, admission = _event(scheduler, label, source_ts, recv_ns)
        if not result['accepted']:
            return result
        item = scheduler.claim_next(now_mono_ns=recv_ns + 1_000_000)
        assert item is not None and item.evidence_id == evidence['evidence_id']
        fake_now[0] = recv_ns + 2_000_000
        commit = commit_admitted_observation(
            scheduler, item=item, admission=admission, evidence=evidence,
            voxel_map=voxels, points=candidates, gate=gate,
            now_mono_ns=recv_ns + 2_000_000)
        assert commit['committed'], commit
        return result

    a = consume('A', 10.00, base)
    b = consume('B', 10.03, base + 20_000_000)
    old_a, _, _ = _event(scheduler, 'A-replay', 10.00, base + 30_000_000)
    c = consume('C', 10.06, base + 40_000_000)
    checks['aba_c_old_reuse_rejected_and_three_unique_confirm'] = (
        a['accepted'] and b['accepted'] and c['accepted']
        and old_a['reason'] == 'source_not_advanced'
        and len(voxels.confirmed(10.06)[0]) == 1
        and voxels.cells[(0, -2, 4)]['hits'] == 3)
    checks['claimed_evidence_consumed_once'] = (
        scheduler.claim_next(now_mono_ns=base + 50_000_000) is None
        and scheduler.snapshot()['counters']['completed'] == 3)

    # F2: a fully formed unknown-provenance observation traverses offer,
    # claim and the controlled commit helper, but never writes the real map.
    unknown_sched = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    unknown_full = _evidence('unknown-full', base + 60_000_000, 100.0)
    map_before = copy.deepcopy(voxels.cells)
    latest_before = voxels.latest_observation_ts
    unknown_offer = unknown_sched.offer(
        admission=unknown_adm, evidence=unknown_full,
        now_mono_ns=base + 60_000_000)
    unknown_claim = unknown_sched.claim_next(now_mono_ns=base + 61_000_000)
    unknown_commit = commit_admitted_observation(
        unknown_sched, item=None, admission=unknown_adm,
        evidence=unknown_full, voxel_map=voxels, points=candidates, gate=gate,
        now_mono_ns=base + 62_000_000)
    checks['unknown_full_offer_claim_commit_no_map_write'] = (
        unknown_offer['reason'] == 'source_not_permitted'
        and unknown_claim is None
        and unknown_commit['reason'] == 'source_not_permitted'
        and voxels.cells == map_before
        and voxels.latest_observation_ts == latest_before
        and unknown_sched.snapshot()['pending'] is None)

    # F2/F9: an occluded/unknown real input is not turned into a static negative
    # and does not refresh the map's observation clock.
    window_row, window_total, window_truncated = summarize_touched_cells(
        voxels, candidates, window_reference_ts=10.60)
    checks['cell_summary_window_reference_excludes_stale_hits'] = (
        window_total == 1 and not window_truncated
        and window_row[0]['hits_in_window'] == 0
        and window_row[0]['first_source_ts'] == 10.0
        and window_row[0]['last_source_ts'] == 10.06
        and window_row[0]['window_start_ts'] == 10.10)
    before_occlusion = (voxels.latest_observation_ts,
                        voxels.cells[(0, -2, 4)]['hits'])
    occluded = _evidence('occluded-unknown', base + 700_000_000, 10.60)
    occluded_offer = unknown_sched.offer(
        admission=unknown_adm, evidence=occluded,
        now_mono_ns=base + 700_000_000)
    occluded_commit = commit_admitted_observation(
        unknown_sched, item=None, admission=unknown_adm,
        evidence=occluded, voxel_map=voxels, points=candidates, gate=gate,
        now_mono_ns=base + 701_000_000)
    assert len(voxels.confirmed(10.60)[0]) == 0
    checks['occluded_unknown_no_negative_write_and_remotion_reconfirms'] = (
        occluded_offer['reason'] == 'source_not_permitted'
        and occluded_commit['committed'] is False
        and before_occlusion == (voxels.latest_observation_ts,
                                 voxels.cells[(0, -2, 4)]['hits'])
        and voxels.latest_observation_ts == 10.06)
    for i, source_ts in enumerate((10.70, 10.73, 10.76)):
        consume('resume-%d' % i, source_ts, base + 800_000_000 + i * 20_000_000)
    checks['remotion_reconfirms_three_fresh_hits'] = (
        len(voxels.confirmed(10.76)[0]) == 1
        and voxels.cells[(0, -2, 4)]['hits'] == 6)

    touched, total, truncated = summarize_touched_cells(voxels, candidates)
    checks['production_cell_summary_has_hits_first_last_span'] = (
        total == 1 and not truncated and touched[0]['hits_in_window'] == 3
        and touched[0]['first_source_ts'] == 10.70
        and touched[0]['last_source_ts'] == 10.76
        and abs(touched[0]['span_sec'] - 0.06) < 1e-8
        and touched[0]['cell_summary_scope'] == 'candidate_touched_unique_keys')

    # ── Existing ordering/identity contracts remain in force ──
    same_header = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    first, _, _ = _event(same_header, 'same-1', 20.0, base + 100_000_000)
    second, _, _ = _event(same_header, 'same-2', 20.0, base + 110_000_000)
    checks['same_header_different_message_not_combined'] = (
        first['accepted'] and second['reason'] == 'source_not_advanced'
        and same_header.snapshot()['counters']['accepted'] == 1)

    repeated_id = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    original, _, _ = _event(repeated_id, 'id-first', 21.0, base + 120_000_000,
                            evidence_id='same-evidence-id')
    intervening, _, _ = _event(repeated_id, 'id-next', 21.1, base + 130_000_000)
    mutated_reuse, _, _ = _event(repeated_id, 'id-mutated', 21.2,
                                 base + 140_000_000,
                                 evidence_id='same-evidence-id')
    checks['recent_evidence_id_reuse_rejected_even_if_restamped'] = (
        original['accepted'] and intervening['accepted']
        and mutated_reuse['reason'] == 'duplicate_evidence'
        and repeated_id.snapshot()['evidence_id_cache_size'] <= 4096)

    bounded_ids = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    for i in range(4097):
        source = 80.0 + i * 0.01
        accepted, _, _ = _event(
            bounded_ids, 'bounded-%d' % i, source,
            base + 150_000_000 + i * 1_000_000,
            provenance=_provenance(record_index=i, progress=source))
        assert accepted['accepted']
    bounded_snapshot = bounded_ids.snapshot()
    checks['identity_guard_is_bounded_per_stream'] = (
        bounded_snapshot['evidence_id_cache_size'] == 4096
        and bounded_snapshot['counters']['identity_evictions'] == 1
        and bounded_snapshot['pending_capacity'] == 1)

    bounded = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    first, _, _ = _event(bounded, 'hold-A', 30.0, base + 200_000_000)
    active = bounded.claim_next(now_mono_ns=base + 201_000_000)
    second, _, _ = _event(bounded, 'hold-B', 30.03, base + 220_000_000)
    third, third_ev, _ = _event(bounded, 'hold-C', 30.06, base + 240_000_000)
    assert first['accepted'] and second['accepted'] and third['accepted']
    assert third['pending_replaced']
    assert bounded.snapshot()['pending_capacity'] == 1
    bounded.complete(active, now_mono_ns=base + 250_000_000)
    promoted = bounded.claim_next(now_mono_ns=base + 260_000_000)
    checks['pending_replacement_bounded_and_age_preserved'] = (
        promoted.evidence_id == third_ev['evidence_id']
        and promoted.recv_mono_ns == base + 240_000_000
        and bounded.snapshot()['counters']['pending_replaced'] == 1)
    bounded.complete(promoted, now_mono_ns=base + 270_000_000)

    old_pending = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    stale, _, _ = _event(old_pending, 'old-pending', 40.0, base + 300_000_000)
    expired = old_pending.claim_next(now_mono_ns=base + 400_000_001)
    checks['pending_over_100ms_rejected'] = (
        stale['accepted'] and expired is None
        and old_pending.snapshot()['counters']['expired'] == 1)

    stale_active = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    offered, _, _ = _event(stale_active, 'old-active', 41.0, base + 500_000_000)
    active_item = stale_active.claim_next(now_mono_ns=base + 501_000_000)
    fresh, reason, _ = stale_active.active_is_fresh(
        active_item, now_mono_ns=base + 600_000_001)
    completed = stale_active.complete(active_item, now_mono_ns=base + 600_000_001)
    checks['active_over_100ms_rejected_without_commit'] = (
        offered['accepted'] and not fresh and reason == 'active_expired'
        and not completed['completed'])

    guards = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    good, _, _ = _event(guards, 'guard-good', 50.0, base + 700_000_000)
    reordered, _, _ = _event(guards, 'guard-old', 49.9, base + 710_000_000)
    cross, _, _ = _event(guards, 'guard-cross', 50.1, base + 720_000_000,
                         domain='domain-b')
    missing = build_evidence('missing-pair', base + 730_000_000, 'domain-a',
                             50.2, 'cloud-topic')
    missing_pair = guards.offer(admission=_admit('missing-pair', camera_ts=50.2),
                                evidence=missing, now_mono_ns=base + 730_000_000)
    mismatch_ev = _evidence('mismatch', base + 740_000_000, 50.3, pair_ts=50.25)
    mismatch = guards.offer(admission=_admit('mismatch', camera_ts=50.2,
                                             pair_ts=50.2),
                            evidence=mismatch_ev, now_mono_ns=base + 740_000_000)
    checks['out_of_order_cross_domain_missing_pair_mismatch_rejected'] = (
        good['accepted'] and reordered['reason'] == 'source_not_advanced'
        and cross['reason'] == 'invalid_evidence'
        and missing_pair['reason'] == 'invalid_evidence'
        and mismatch['reason'] == 'camera_pair_mismatch')

    offset_clock = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    offset_match, _, _ = _event(offset_clock, 'offset-match', 70.02,
                                base + 750_000_000, pair_ts=70.01,
                                camera_ts=70.0)
    checks['header_source_and_actual_pair_query_remain_distinct'] = (
        offset_match['accepted']
        and offset_clock.snapshot()['pending']['camera_source_ts'] == 70.0
        and offset_clock.snapshot()['pending']['pair_source_ts'] == 70.01)

    # ── F6: complete() is one atomic check-and-clear; cancel is exclusive ──
    concurrent = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    _, _, _ = _event(concurrent, 'complete-race', 90.0, base + 1_000_000_000)
    concurrent_item = concurrent.claim_next(now_mono_ns=base + 1_001_000_000)
    barrier = threading.Barrier(2)
    complete_results = []

    def _complete_worker():
        barrier.wait()
        complete_results.append(
            concurrent.complete(concurrent_item,
                                now_mono_ns=base + 1_002_000_000))

    threads = [threading.Thread(target=_complete_worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    checks['complete_is_atomic_under_concurrent_calls'] = (
        sum(1 for row in complete_results if row['completed']) == 1
        and concurrent.snapshot()['counters']['completed'] == 1)

    cancel_race = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    _, _, _ = _event(cancel_race, 'cancel-race', 91.0, base + 1_010_000_000)
    race_item = cancel_race.claim_next(now_mono_ns=base + 1_011_000_000)
    barrier = threading.Barrier(2)
    race_results = []

    def _race_complete():
        barrier.wait()
        race_results.append(('complete', cancel_race.complete(
            race_item, now_mono_ns=base + 1_012_000_000)))

    def _race_cancel():
        barrier.wait()
        race_results.append(('cancel', cancel_race.cancel_active(
            race_item, reason='stop_gate')))

    threads = [threading.Thread(target=_race_complete),
               threading.Thread(target=_race_cancel)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    complete_ok = any(kind == 'complete' and value.get('completed')
                      for kind, value in race_results)
    cancel_ok = any(kind == 'cancel' and value.get('cancelled')
                    for kind, value in race_results)
    race_snapshot = cancel_race.snapshot()['counters']
    checks['complete_cancel_concurrent_single_winner'] = (
        int(complete_ok) + int(cancel_ok) == 1
        and race_snapshot['completed'] + race_snapshot['cancelled'] == 1)

    # ── F2: controlled commit uses the real StopGate and real map ──
    stopped = OrderedDynamicObservationScheduler(
        enabled=True, clock_domain='domain-a', expected_stream_id='cloud-topic')
    stop_now = [base]
    stop_gate = _gate_with_clock(stop_now, ready=base,
                                 deadline=base + 9_000_000_000)
    stopped_offer, stopped_ev, stopped_adm = _event(
        stopped, 'after-C', 60.0, base + 900_000_000, provenance=_provenance(
            record_index=60, progress=60.0))
    stopped_item = stopped.claim_next(now_mono_ns=base + 901_000_000)
    protected = prod['DynamicVoxelMap'](
        voxel_size=1.0, min_hits=3, max_age_sec=0.5,
        min_observation_dt=0.01, min_observation_span_sec=0.05,
        observation_window_sec=0.5, ordered=True, clock_domain='domain-a',
        expected_stream_id='cloud-topic', pair_max_dt_sec=0.1)
    pre_gate_state = protected.latest_observation_ts
    stop_now[0] = stop_gate.cutoff_ns
    stopped_commit = commit_admitted_observation(
        stopped, item=stopped_item, admission=stopped_adm,
        evidence=stopped_ev, voxel_map=protected, points=candidates,
        gate=stop_gate, now_mono_ns=base + 902_000_000)
    checks['stop_gate_rejects_controlled_commit_without_write'] = (
        stopped_offer['accepted'] and stopped_commit['reason'] == 'stop_gate'
        and protected.latest_observation_ts == pre_gate_state
        and stop_gate.summary()['counts']['rejected_after_c'] == 1)
    stop_gate.close(now=stop_gate.cutoff_ns)

    # ── F3/F9: cell summary total/scope/window boundaries ──
    def _audit_item(label='audit-occ'):
        return SimpleNamespace(
            frame_occurrence=label, frame_uid='audit-frame',
            camera_source_ts=10.76, cloud_source_ts=10.76,
            recv_mono_ns=base + 950_000_000, pair_source_ts=10.76,
            evidence_id='audit-evidence', stream_id='cloud-topic',
            clock_domain='domain-a', source_permission='admitted')

    def _cells(count, offset=0):
        return [{'cell_key': [i + offset, 0, 0], 'hits_total': 1,
                 'hits_in_window': 1, 'first_source_ts': 10.0,
                 'last_source_ts': 10.0, 'span_sec': 0.0}
                for i in range(count)]

    audit65 = DynamicOrderAudit(enabled=True)
    audit65.record(observation=_audit_item(), candidate_points=candidates,
                   decision='reject', reason='source_not_advanced',
                   cell_summaries=_cells(65))
    row65 = audit65.snapshot()['tail'][-1]
    checks['cell_summary_65_without_total_is_truncated'] = (
        len(row65['cell_summaries']) == CELL_SUMMARY_CAPACITY
        and row65['cell_summary_source_count'] == 65
        and row65['cell_summary_total'] == 65
        and row65['cell_summary_total_declared'] is None
        and row65['cell_summaries_truncated'] is True
        and row65['cell_summary_scope'] == 'candidate_touched_unique_keys')

    audit64 = DynamicOrderAudit(enabled=True)
    audit64.record(observation=_audit_item(), candidate_points=candidates,
                   decision='reject', reason='source_not_advanced',
                   cell_summaries=_cells(64))
    row64 = audit64.snapshot()['tail'][-1]
    checks['cell_summary_64_without_total_is_complete'] = (
        len(row64['cell_summaries']) == 64
        and row64['cell_summary_total'] == 64
        and row64['cell_summaries_truncated'] is False
        and row64['cell_summary_total_conflict'] is False)

    audit_conflict = DynamicOrderAudit(enabled=True)
    audit_conflict.record(observation=_audit_item(), candidate_points=candidates,
                          decision='reject', reason='source_not_advanced',
                          cell_summaries=_cells(65), cell_summary_total=63)
    conflict_row = audit_conflict.snapshot()['tail'][-1]
    checks['cell_summary_total_conflict_marked_incomplete'] = (
        conflict_row['cell_summary_total_declared'] == 63
        and conflict_row['cell_summary_total'] == 65
        and conflict_row['cell_summary_total_conflict'] is True
        and conflict_row['cell_summaries_incomplete'] is True
        and conflict_row['cell_summaries_truncated'] is True
        and audit_conflict.snapshot()['counters']['cell_summary_total_conflicts'] == 1)

    audit_pretruncated = DynamicOrderAudit(enabled=True)
    audit_pretruncated.record(
        observation=_audit_item(), candidate_points=candidates,
        decision='reject', reason='source_not_advanced',
        cell_summaries=_cells(10), cell_summary_total=20)
    pretruncated_row = audit_pretruncated.snapshot()['tail'][-1]
    checks['declared_total_above_supplied_rows_is_truncated'] = (
        pretruncated_row['cell_summary_total'] == 20
        and pretruncated_row['cell_summary_source_count'] == 10
        and pretruncated_row['cell_summary_total_conflict'] is False
        and pretruncated_row['cell_summaries_truncated'] is True)

    # Revision-2 B3: every truncated summary is also explicitly incomplete.
    checks['pretruncated_summary_sets_incomplete'] = (
        pretruncated_row['cell_summaries_truncated'] is True
        and pretruncated_row['cell_summaries_incomplete'] is True)
    checks['truncated_65_summary_sets_incomplete'] = (
        row65['cell_summaries_truncated'] is True
        and row65['cell_summaries_incomplete'] is True)
    checks['complete_64_summary_not_incomplete'] = (
        row64['cell_summaries_truncated'] is False
        and row64['cell_summaries_incomplete'] is False)

    # ── F4/F5: audit budget, exclusive create, I/O suppression, terminal ──
    with tempfile.TemporaryDirectory() as tmp:
        trace_path = Path(tmp) / 'dynamic.jsonl'
        audit = DynamicOrderAudit(trace_path, enabled=True, max_rows=2,
                                  max_bytes=1024 * 1024)
        one_cell = [{'cell_key': [0, -2, 4], 'hits_total': 6,
                     'hits_in_window': 3, 'first_source_ts': 10.70,
                     'last_source_ts': 10.76, 'span_sec': 0.06,
                     'window_reference_ts': 10.76,
                     'window_start_ts': 10.26,
                     'cell_summary_scope': 'candidate_touched_unique_keys'}]
        for i in range(3):
            audit.record(
                observation=_audit_item(), candidate_points=candidates,
                decision='accept' if i == 0 else 'reject',
                reason=None if i == 0 else 'source_not_advanced',
                decision_mono_ns=base + 960_000_000 + i,
                cell_summaries=one_cell, cell_summary_total=1,
                gate_reason=None if i == 0 else 'no_confirmed_cells',
                gate_mono_ns=base + 970_000_000,
                publish_mono_ns=base + 980_000_000,
                publish_age_sec=0.03, source_age_sec=0.0)
        audit.close()
        snap = audit.snapshot()
        persisted = trace_path.read_text(encoding='utf-8').splitlines()
        terminal = read_trace_terminal(trace_path)
        checks['trace_budget_stops_and_marks_incomplete'] = (
            len(persisted) == 2 and snap['counters']['trace_rows'] == 2
            and snap['counters']['trace_incomplete'] == 1
            and len(snap['tail']) == 3
            and snap['counters']['record_cost_ns_total'] > 0
            and snap['counters']['file_write_ns_total'] > 0)
        checks['trace_bytes_match_new_exclusive_file'] = (
            snap['counters']['trace_bytes'] == trace_path.stat().st_size
            and terminal['complete'] is False
            and terminal['trace_rows'] == 2
            and terminal['trace_bytes'] == trace_path.stat().st_size
            and terminal['marker_budget_bytes'] == 1024
            and snap['counters']['trace_terminal_marker_bytes'] <= 1024)
        row = json.loads(persisted[0])
        checks['trace_has_occurrence_pair_cell_and_gate_fields'] = (
            row['frame_occurrence'] == 'audit-occ'
            and row['evidence_id'] == 'audit-evidence'
            and row['cell_summaries'][0]['span_sec'] == 0.06
            and row['cell_summary_scope'] == 'candidate_touched_unique_keys'
            and row['gate_mono_ns'] is not None
            and row['publish_mono_ns'] is not None)
        audit_measurement = {
            'trace_rows': snap['counters']['trace_rows'],
            'trace_bytes': snap['counters']['trace_bytes'],
            'trace_incomplete': snap['counters']['trace_incomplete'],
            'trace_terminal_marker_bytes': snap['counters']['trace_terminal_marker_bytes'],
            'record_cost_ns_total': snap['counters']['record_cost_ns_total'],
            'record_cost_ns_max': snap['counters']['record_cost_ns_max'],
            'file_write_ns_total': snap['counters']['file_write_ns_total'],
            'file_size_bytes': trace_path.stat().st_size,
        }

        complete_path = Path(tmp) / 'complete.jsonl'
        complete_audit = DynamicOrderAudit(complete_path, enabled=True,
                                           max_rows=10)
        complete_audit.record(observation=_audit_item(),
                              candidate_points=candidates, decision='accept')
        complete_audit.close()
        complete_terminal = read_trace_terminal(complete_path)
        checks['terminal_sidecar_marks_clean_run_complete'] = (
            complete_terminal['complete'] is True
            and complete_terminal['trace_rows'] == 1
            and complete_terminal['trace_bytes'] == complete_path.stat().st_size)

        # ── Revision-2 B1: strict type/semantic terminal validation ──
        complete_payload = json.loads(
            trace_terminal_path(complete_path).read_text(encoding='utf-8'))

        def _marker_view(name, updates=None, deletes=()):
            marker_path = Path(tmp) / name
            marker_path.write_text('', encoding='utf-8')
            payload = copy.deepcopy(complete_payload)
            payload.update(updates or {})
            for field in deletes:
                payload.pop(field, None)
            trace_terminal_path(marker_path).write_text(
                json.dumps(payload, ensure_ascii=False), encoding='utf-8')
            return read_trace_terminal(marker_path)

        valid_marker = _marker_view('valid-marker.jsonl')
        non_bool_markers = {
            'string_false': _marker_view(
                'marker-string-false.jsonl', {'trace_complete': 'false'}),
            'string_true': _marker_view(
                'marker-string-true.jsonl', {'trace_complete': 'true'}),
            'int_one': _marker_view(
                'marker-int-one.jsonl', {'trace_complete': 1}),
            'int_zero': _marker_view(
                'marker-int-zero.jsonl', {'trace_complete': 0}),
        }
        contradictory_markers = {
            'trace_error': _marker_view(
                'marker-error.jsonl', {'trace_error': 'disk full'}),
            'stop_reason': _marker_view(
                'marker-stop.jsonl', {'trace_stop_reason': 'budget_rows'}),
            'stopped': _marker_view(
                'marker-stopped.jsonl', {'trace_stopped': True}),
            'empty_stop_reason': _marker_view(
                'marker-empty-stop.jsonl', {'trace_stop_reason': ''}),
        }
        invalid_markers = {
            'missing_complete': _marker_view(
                'marker-missing-complete.jsonl',
                deletes=('trace_complete',)),
            'missing_rows': _marker_view(
                'marker-missing-rows.jsonl', deletes=('trace_rows',)),
            'missing_error_field': _marker_view(
                'marker-missing-error.jsonl', deletes=('trace_error',)),
            'missing_stopped_field': _marker_view(
                'marker-missing-stopped.jsonl', deletes=('trace_stopped',)),
            'missing_stop_reason_field': _marker_view(
                'marker-missing-stop-reason.jsonl',
                deletes=('trace_stop_reason',)),
            'negative_rows': _marker_view(
                'marker-negative-rows.jsonl', {'trace_rows': -1}),
            'bool_rows': _marker_view(
                'marker-bool-rows.jsonl', {'trace_rows': True}),
            'rows_over_max': _marker_view(
                'marker-rows-over.jsonl', {'trace_rows': 11}),
            'bytes_over_max': _marker_view(
                'marker-bytes-over.jsonl', {'trace_bytes': 10 ** 9}),
        }
        no_digest_marker = _marker_view(
            'marker-no-digests.jsonl',
            updates={'trace_path': 'legacy/trace.jsonl',
                     'terminal_path': 'legacy/trace.jsonl.terminal.json'},
            deletes=('trace_path_sha256', 'terminal_path_sha256'))
        checks['terminal_valid_complete_marker_reads_complete'] = (
            valid_marker['complete'] is True
            and valid_marker['reason'] is None
            and valid_marker['trace_rows'] == 1)
        checks['terminal_complete_marker_without_optional_digests_reads_complete'] = (
            no_digest_marker['complete'] is True
            and no_digest_marker['reason'] is None)
        checks['terminal_non_bool_complete_incomplete'] = (
            all(view['complete'] is False for view in non_bool_markers.values())
            and all(view['reason'] == 'invalid_terminal_marker'
                    for view in non_bool_markers.values()))
        checks['terminal_contradictory_complete_incomplete'] = (
            all(view['complete'] is False
                for view in contradictory_markers.values())
            and all(view['reason'] == 'invalid_terminal_marker'
                    for view in contradictory_markers.values()))
        checks['terminal_missing_or_invalid_counts_incomplete'] = (
            all(view['complete'] is False for view in invalid_markers.values())
            and all(view['reason'] == 'invalid_terminal_marker'
                    for view in invalid_markers.values()))

        # ── Revision-2 B2: actual UTF-8 sidecar bytes stay <= 1024 ──
        long_dir = Path(tmp)
        for _ in range(4):
            long_dir = long_dir / ('d' * 200)
            long_dir.mkdir()
        long_path = long_dir / 'trace.jsonl'
        long_audit = DynamicOrderAudit(long_path, enabled=True, max_rows=10)
        long_audit.record(observation=_audit_item(),
                          candidate_points=candidates, decision='accept')
        long_audit.close()
        long_snap = long_audit.snapshot()
        long_marker = trace_terminal_path(long_path)
        long_terminal = read_trace_terminal(long_path)
        checks['terminal_long_legal_path_within_budget'] = (
            len(str(long_path)) >= 800
            and long_marker.stat().st_size <= 1024
            and long_snap['counters']['trace_terminal_marker_bytes']
            == long_marker.stat().st_size
            and long_terminal['complete'] is True)

        unicode_dir = Path(tmp)
        for _ in range(3):
            unicode_dir = unicode_dir / ('动态证据' * 18)
            unicode_dir.mkdir()
        unicode_path = unicode_dir / '追踪.jsonl'
        unicode_path_bytes = len(str(unicode_path).encode('utf-8'))
        unicode_error = '磁盘已满' * 100
        unicode_audit = DynamicOrderAudit(unicode_path, enabled=True,
                                          max_rows=10)
        unicode_audit._stream.close()
        unicode_audit._stream = _FailingStream('write', message=unicode_error)
        unicode_audit.record(observation=_audit_item(),
                             candidate_points=candidates, decision='accept')
        unicode_audit.close()
        unicode_snap = unicode_audit.snapshot()
        unicode_marker = trace_terminal_path(unicode_path)
        unicode_terminal = read_trace_terminal(unicode_path)
        checks['terminal_unicode_path_and_error_within_budget'] = (
            unicode_path_bytes >= 600
            and len(unicode_error.encode('utf-8')) > 1024
            and unicode_marker.stat().st_size <= 1024
            and unicode_snap['counters']['trace_terminal_marker_bytes']
            == unicode_marker.stat().st_size
            and unicode_snap['counters']['trace_error'] == 1
            and unicode_terminal['complete'] is False)

        terminal_measurements = {
            'non_bool_marker_cases': len(non_bool_markers),
            'contradictory_marker_cases': len(contradictory_markers),
            'invalid_count_or_missing_field_cases': len(invalid_markers),
            'long_path_chars': len(str(long_path)),
            'long_path_marker_bytes': long_marker.stat().st_size,
            'long_path_marker_counter': long_snap['counters'][
                'trace_terminal_marker_bytes'],
            'unicode_path_utf8_bytes': unicode_path_bytes,
            'unicode_error_utf8_bytes': len(unicode_error.encode('utf-8')),
            'unicode_marker_bytes': unicode_marker.stat().st_size,
            'unicode_marker_counter': unicode_snap['counters'][
                'trace_terminal_marker_bytes'],
        }

        missing_terminal = read_trace_terminal(Path(tmp) / 'missing.jsonl')
        checks['missing_terminal_marker_means_incomplete'] = (
            missing_terminal['complete'] is False
            and missing_terminal['reason'] == 'missing_or_invalid_terminal_marker')

        existing_path = Path(tmp) / 'existing.jsonl'
        existing_path.write_text('history-must-survive\n', encoding='utf-8')
        try:
            DynamicOrderAudit(existing_path, enabled=True)
        except FileExistsError:
            refused = True
        else:
            refused = False
        checks['exclusive_trace_create_does_not_overwrite_history'] = (
            refused
            and existing_path.read_text(encoding='utf-8')
            == 'history-must-survive\n'
            and not trace_terminal_path(existing_path).exists())

        small_path = Path(tmp) / 'small.jsonl'
        small_audit = DynamicOrderAudit(small_path, enabled=True,
                                        max_rows=200_000, max_bytes=10)
        small_audit.record(observation=_audit_item(),
                           candidate_points=candidates, decision='accept')
        small_snap = small_audit.snapshot()
        small_audit.close()
        small_terminal = read_trace_terminal(small_path)
        checks['small_byte_budget_is_equivalent_boundary'] = (
            small_snap['counters']['trace_rows'] == 0
            and small_snap['counters']['trace_bytes'] == 0
            and small_snap['counters']['trace_incomplete'] == 1
            and small_path.stat().st_size == 0
            and small_terminal['complete'] is False
            and small_terminal['trace_stop_reason'] == 'budget_bytes')

        for operation in ('write', 'flush'):
            fail_path = Path(tmp) / ('fail-%s.jsonl' % operation)
            fail_audit = DynamicOrderAudit(fail_path, enabled=True,
                                           max_rows=10)
            fail_audit._stream.close()
            fail_audit._stream = _FailingStream(operation)
            fail_audit.record(observation=_audit_item(),
                              candidate_points=candidates, decision='accept')
            fail_snap = fail_audit.snapshot()
            fail_audit.close()
            fail_terminal = read_trace_terminal(fail_path)
            checks['trace_%s_oserror_suppressed_and_incomplete' % operation] = (
                fail_snap['counters']['trace_error'] == 1
                and fail_snap['counters']['trace_incomplete'] == 1
                and fail_snap['counters']['trace_rows'] == 0
                and fail_snap['trace_stopped'] is True
                and fail_terminal['complete'] is False)

    # Real production publish gate still enforces 0.1 s publish / 0.5 s age.
    cell_evidence = [_evidence('cell-last', base + 840_000_000, 10.76)]
    latest_evidence = _evidence('latest', base + 845_000_000, 10.76)
    pub = evaluate_publish_gate(cell_evidence, latest_evidence,
                                base + 850_000_000, 'domain-a',
                                expected_stream_id='cloud-topic',
                                pair_max_dt_sec=0.1)
    checks['existing_publish_age_gate_remains_in_force'] = pub['reason'] is None

    # F6 threshold/capacity constants remain frozen.
    tail_audit = DynamicOrderAudit(enabled=True, tail_capacity=512)
    tail_observation = _audit_item('tail-occ')
    for _ in range(513):
        tail_audit.record(observation=tail_observation,
                          candidate_points=candidates, decision='reject',
                          reason='source_not_advanced')
    tail_snapshot = tail_audit.snapshot()
    checks['audit_tail_ring_is_fixed_at_512'] = (
        tail_snapshot['tail_capacity'] == 512
        and len(tail_snapshot['tail']) == 512
        and tail_snapshot['counters']['candidate_calls'] == 513)

    gate.close(now=fake_now[0])
    failed = [name for name, ok in checks.items() if not ok]
    result = {
        'schema': 'tmr-dynamic-order-cpu-revision2-v1',
        'passed': len(checks) - len(failed),
        'failed': len(failed),
        'total': len(checks),
        'checks': checks,
        'failure_names': failed,
        'audit_measurement': audit_measurement,
        'terminal_measurements': terminal_measurements,
        'production_helpers': [
            'train_slam.py:_compute_dynamic_candidates',
            'train_slam.py:DynamicVoxelMap',
            'utils/evidence_clock.py:build_evidence/evaluate_publish_gate',
            'utils/stop_gate.py:StopGate/run_guarded',
            'utils/dynamic_order.py:OrderedDynamicObservationScheduler/'
            'admit_train_frame/commit_admitted_observation/DynamicOrderAudit',
        ],
        'limits': {
            'ros_started': False, 'gpu_used': False, 'bag_read': False,
            'live_loop_wired': False, 'images_cached': False,
            'pending_capacity': 1, 'evidence_id_capacity': 4096,
            'audit_tail_capacity': 512,
            'trace_max_rows': 200000, 'trace_max_bytes': 128 * 1024 * 1024,
            'trace_terminal_marker_max_bytes': 1024,
        },
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    if failed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
