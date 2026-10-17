#!/usr/bin/env python3
"""SVC-R1 CPU contract checks for the bounded service/clock probe.

The probe is the only new production observation path.  These checks call the
real ``ServiceRuntimeProbe`` / ``evaluate_publish_gate`` / ``flow_integrity``
helpers and the real ``tm_service_runtime`` guards; they do not replace the
algorithms or invent a second implementation.

Scope: default-off behavior, fixed counter/reason key space, full confirmed-cell
denominators, cleared rows keeping their ages, bounded publish-event ring,
thread safety, self-measured overhead, atomic summary write, and the
prepare/run negative cases (no execute, no external anchor, argv drift).
No ROS, bag, CUDA, training child or package mutation is started.
"""
import copy
import json
import math
import sys
import tempfile
import threading
import time
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

from utils import service_runtime_probe as probe_mod            # noqa: E402
from utils.evidence_clock import (                              # noqa: E402
    CLOCK_UNBOUND, NO_CONFIRMED_CELLS, PUBLISH_LATE, STALE,
    build_evidence, evaluate_publish_gate)
from utils.tmr_flow import flow_integrity                       # noqa: E402

import tm_service_runtime as svc                                # noqa: E402

RESULTS = []


def check(name, condition):
    RESULTS.append(dict(name=name, ok=bool(condition)))
    if not condition:
        raise AssertionError(name)


def _new_probe(tmp, **kwargs):
    return probe_mod.ServiceRuntimeProbe(Path(tmp) / 'service_runtime', **kwargs)


def _summary(tmp):
    return json.loads((Path(tmp) / 'service_runtime' / 'summary.json').read_text())


def test_default_off_and_explicit_enable():
    with tempfile.TemporaryDirectory() as tmp:
        probe = probe_mod.ServiceRuntimeProbe()
        probe.bump('cloud_recv')
        probe.observe_candidate(3)
        probe.observe_voxel_update(3, True)
        check('r1_default_off_is_noop',
              probe.enabled is False
              and probe.snapshot()['counters']['cloud_recv'] == 0
              and probe.write() is None
              and not (Path(tmp) / 'service_runtime').exists())
        check('r1_due_is_false_when_off', probe.due(0.0) is False)
        check('r1_enable_returns_true', probe.enable(Path(tmp) / 'service_runtime') is True)
        probe.bump('cloud_recv')
        path = probe.write()
        payload = _summary(tmp)
        check('r1_enabled_write_has_schema_and_counter',
              path is not None and payload['schema'] == probe_mod.SCHEMA
              and payload['enabled'] is True
              and payload['counters']['cloud_recv'] == 1)
        check('r1_atomic_write_leaves_no_tmp',
              not (Path(tmp) / 'service_runtime' / 'summary.json.tmp').exists())
        check('r1_enable_resets_previous_state',
              probe.enable(Path(tmp) / 'service_runtime') is True
              and probe.snapshot()['counters']['cloud_recv'] == 0)


def test_fixed_key_space_and_unknown_folding():
    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp)
        for key in probe_mod.COUNTER_KEYS:
            probe.bump(key)
        probe.bump('not_a_fixed_key', 2)
        snap = probe.snapshot()
        check('r1_counter_key_space_is_fixed',
              set(snap['counters']) == set(probe_mod.COUNTER_KEYS))
        check('r1_unknown_counter_folds_to_other',
              snap['counters']['other'] == 3)
        check('r1_reason_key_space_is_fixed',
              set(snap['gate_reasons']) == set(probe_mod.REASON_KEYS)
              and 'not_a_fixed_key' not in snap['gate_reasons'])
        check('r1_no_cell_history_index',
              not any('cell' in key for key in snap)
              and 'history' in snap['semantics']
              and snap['publish_events_capacity'] == 512)


def test_candidate_and_admission_counters():
    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp)
        probe.observe_candidate(0)
        probe.observe_candidate(4)
        probe.observe_voxel_update(0, False)
        probe.observe_voxel_update(4, True)
        counters = probe.snapshot()['counters']
        check('r1_candidate_denominator_counts_empty_and_points',
              counters['candidate_frames'] == 2
              and counters['candidate_frames_empty'] == 1
              and counters['candidate_points'] == 4)
        check('r1_voxel_admission_counts_calls_and_accepted',
              counters['voxel_update_calls'] == 2
              and counters['voxel_update_candidate_calls'] == 1
              and counters['voxel_update_points'] == 4
              and counters['voxel_update_accepted'] == 1)


def _evidence(recv_ns, source_ts, stream='lidar', pair=None):
    return build_evidence('ev-%d' % recv_ns, recv_ns, 'domain-a', source_ts,
                          stream, pair_source_ts=(source_ts if pair is None else pair),
                          pair_max_dt_sec=0.1)


def test_publish_denominators_qualified_and_clear():
    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp)
        publish_ns = 1_050_000_000
        latest = _evidence(1_045_000_000, 100.0)
        cells = [_evidence(1_000_000_000, 99.9), _evidence(1_040_000_000, 99.95)]
        passed = evaluate_publish_gate(cells, latest, publish_ns, 'domain-a',
                                       expected_stream_id='lidar',
                                       pair_max_dt_sec=0.1)
        check('r1_real_gate_passes_fresh_group', passed['reason'] is None)
        probe.observe_publish(iteration=7, gate_result=passed,
                              confirmed_cells=len(cells), cell_evidence=cells,
                              published_cells=len(cells))
        stale_cells = [dict(cells[0], source_ts=98.0, pair_source_ts=98.0)]
        stale_latest = _evidence(1_345_000_000, 100.0)
        stale = evaluate_publish_gate(stale_cells, stale_latest,
                                      publish_ns + 300_000_000,
                                      'domain-a', expected_stream_id='lidar',
                                      pair_max_dt_sec=0.1)
        check('r1_real_gate_clears_stale_group', stale['reason'] == STALE)
        frozen = copy.deepcopy(stale)
        probe.observe_publish(iteration=8, gate_result=stale,
                              confirmed_cells=len(stale_cells),
                              cell_evidence=stale_cells, published_cells=0)
        check('r1_probe_does_not_mutate_gate_result', stale == frozen)
        counters = probe.snapshot()['counters']
        check('r1_gate_denominator_is_all_candidates',
              counters['gate_attempts'] == 2
              and counters['gate_candidates'] == 3
              and counters['gate_candidates_with_record'] == 3)
        check('r1_qualified_and_clear_are_disjoint',
              counters['gate_qualified_candidates'] == 2
              and counters['gate_clear_attempts'] == 1
              and counters['gate_publish_nonempty'] == 1
              and counters['gate_published_cells'] == 2)
        snap = probe.snapshot()
        check('r1_clear_reason_counted',
              snap['gate_reasons'][STALE] == 1
              and sum(snap['gate_reasons'].values()) == 1)
        check('r1_cleared_row_keeps_full_ages',
              snap['ages']['publish_age_sec']['count'] == 2
              and abs(snap['ages']['publish_age_sec']['max'] - 0.35) < 1e-9
              and abs(snap['ages']['source_age_sec']['max'] - 2.0) < 1e-9
              and abs(snap['ages']['reference_age_sec']['mean'] - 0.005) < 1e-9)
        check('r1_publish_event_ring_marks_clear_row',
              len(snap['publish_events']) == 2
              and snap['publish_events'][1]['reason'] == STALE
              and snap['publish_events'][1]['published_cells'] == 0
              and snap['publish_events'][1]['qualified'] is False)


def test_clear_reasons_and_empty_denominator():
    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp)
        lateness = dict(reason=PUBLISH_LATE, publish_age_sec=0.12,
                        source_age_sec=0.2, reference_age_sec=0.01)
        probe.observe_publish(iteration=1, gate_result=lateness,
                              confirmed_cells=5,
                              cell_evidence=[_evidence(1, 1.0)] * 5,
                              published_cells=0)
        unknown = dict(reason='future_reason', publish_age_sec=float('nan'),
                       source_age_sec=float('nan'), reference_age_sec=float('nan'))
        probe.observe_publish(iteration=2, gate_result=unknown,
                              confirmed_cells=0, cell_evidence=[], published_cells=0)
        snap = probe.snapshot()
        check('r1_clear_reason_keys_are_fixed',
              snap['gate_reasons'][PUBLISH_LATE] == 1
              and snap['gate_reasons']['other'] == 1)
        check('r1_empty_group_keeps_zero_candidate_denominator',
              snap['counters']['gate_attempts'] == 2
              and snap['counters']['gate_candidates'] == 5)
        check('r1_nan_ages_are_not_averaged',
              snap['ages']['publish_age_sec']['count'] == 1)


def test_bounded_ring_and_thread_safety():
    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp, max_events=8)
        ok = dict(reason=None, publish_age_sec=0.01, source_age_sec=0.01,
                  reference_age_sec=0.01)
        for index in range(12):
            probe.observe_publish(iteration=index, gate_result=ok,
                                  confirmed_cells=1,
                                  cell_evidence=[_evidence(1, 1.0)],
                                  published_cells=1)
        snap = probe.snapshot()
        check('r1_event_ring_is_bounded_not_growing',
              len(snap['publish_events']) == 8
              and snap['publish_events_recorded'] == 8
              and snap['publish_events'][-1]['seq'] == 12)
        probe.bump('cloud_recv', 0)
        threads = [threading.Thread(target=lambda: [probe.bump('cloud_recv')
                                                    for _ in range(500)])
                   for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        check('r1_counters_are_thread_safe',
              probe.snapshot()['counters']['cloud_recv'] == 2000)


def test_overhead_and_voxel_state():
    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp)
        for _ in range(4):
            probe.bump('cloud_recv')
        state = dict(cells=3, total_updates=9, voxel_update_hz=1.5)
        probe.write(voxel_state=state)
        snap = _summary(tmp)
        check('r1_overhead_is_self_measured',
              snap['overhead']['calls'] >= 4
              and snap['overhead']['ns'] > 0
              and snap['overhead']['us_per_call'] is not None
              and snap['overhead']['us_per_call'] >= 0)
        check('r1_voxel_state_passthrough',
              snap['voxel_state'] == state)
        check('r1_due_respects_interval',
              probe.due(60.0) is False
              and (setattr(probe, '_last_write_mono', time.monotonic() - 61.0)
                   or probe.due(60.0) is True))
        probe.close(voxel_state=state)
        check('r1_close_writes_final_summary',
              _summary(tmp)['updated_utc'] is not None)


def test_nonfinite_voxel_state_through_real_write():
    """B1: the real production helper plus real write handles -inf/+inf/NaN."""
    import train_slam

    class _Map:
        cells = {}
        total_updates = 0
        total_expired_removals = 0
        total_source_advances = 0
        dropped_invalid_ts = 0
        dropped_unbound_evidence = 0
        dropped_out_of_order = 0
        accepted_out_of_order = 0
        latest_observation_ts = float('-inf')
        latest_source_ts = float('-inf')

        @staticmethod
        def rate_stats(_window):
            return {'voxel_update_hz': 0.0, 'voxel_source_hz': 0.0}

    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp)
        state = train_slam._service_probe_voxel_state(_Map())
        check('r1_real_helper_maps_initial_negative_inf_to_none',
              state['latest_observation_ts'] is None
              and state['latest_source_ts'] is None)
        path = probe.write(voxel_state=state)
        snap = _summary(tmp)
        check('r1_real_initial_state_write_is_strict_json',
              path is not None
              and snap['voxel_state']['latest_observation_ts'] is None
              and snap['voxel_state']['latest_source_ts'] is None
              and 'latest_observation_ts' in snap['voxel_state_unknown']
              and 'latest_source_ts' in snap['voxel_state_unknown'])
        for marker in (float('inf'), float('-inf'), float('nan')):
            _Map.latest_observation_ts = marker
            _Map.latest_source_ts = marker
            state = train_slam._service_probe_voxel_state(_Map())
            probe.write(voxel_state=state)
            snap = _summary(tmp)
            check('r1_helper_%s_is_null_not_raised' % repr(marker),
                  snap['voxel_state']['latest_observation_ts'] is None
                  and snap['voxel_state']['latest_source_ts'] is None)
        # Defence in depth: non-finite values injected directly into the sink
        # (bypassing the helper) are also serialized as null.
        probe.write(voxel_state=dict(latest_observation_ts=float('nan'),
                                     latest_source_ts=float('inf'),
                                     voxel_update_hz=float('-inf'),
                                     nested=dict(value=float('nan'))))
        snap = _summary(tmp)
        check('r1_probe_serializer_makes_injected_nonfinite_safe',
              snap['voxel_state']['latest_observation_ts'] is None
              and snap['voxel_state']['latest_source_ts'] is None
              and snap['voxel_state']['voxel_update_hz'] is None
              and snap['voxel_state']['nested']['value'] is None)
        _Map.latest_observation_ts = 123.5
        _Map.latest_source_ts = 100.0
        state = train_slam._service_probe_voxel_state(_Map())
        probe.write(voxel_state=state)
        snap = _summary(tmp)
        check('r1_real_finite_state_still_written',
              snap['voxel_state']['latest_observation_ts'] == 123.5
              and snap['voxel_state']['latest_source_ts'] == 100.0)


def test_publish_event_timing_semantics():
    """B2: gate sample, local call/return and exception are distinguishable."""
    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp)
        gate = dict(reason=None, publish_age_sec=0.02, source_age_sec=0.1,
                    reference_age_sec=0.01)
        probe.observe_publish(
            iteration=1, gate_result=gate, confirmed_cells=2,
            cell_evidence=[_evidence(1, 1.0), _evidence(2, 1.1)],
            published_cells=2, gate_sample_mono_ns=1_000_000_000,
            publish_call_mono_ns=1_000_050_000,
            publish_return_mono_ns=1_000_070_000,
            max_publish_age_sec=0.1)
        event = probe.snapshot()['publish_events'][0]
        check('r1_event_has_gate_and_call_timestamps',
              event['gate_sample_mono_ns'] == 1_000_000_000
              and event['publish_call_mono_ns'] == 1_000_050_000
              and event['publish_return_mono_ns'] == 1_000_070_000
              and event['gate_to_publish_call_ns'] == 50_000
              and event['gate_to_publish_return_ns'] == 70_000)
        check('r1_publish_age_is_gate_entry_not_call_time',
              abs(event['publish_age_sec'] - 0.02) < 1e-12
              and abs(event['publish_age_at_call_sec'] - 0.02005) < 1e-9
              and event['publish_age_at_call_over_budget'] is False)
        check('r1_local_return_is_not_external_ack',
              event['publish_outcome'] == 'returned'
              and event['local_publish_attempt'] is True
              and event['external_ack'] is False
              and event['observe_start_mono_ns'] >= event['publish_return_mono_ns'])
        late = dict(reason=PUBLISH_LATE, publish_age_sec=0.12,
                    source_age_sec=0.2, reference_age_sec=0.01)
        probe.observe_publish(
            iteration=2, gate_result=late, confirmed_cells=1,
            cell_evidence=[_evidence(3, 1.2)], published_cells=0,
            gate_sample_mono_ns=2_000_000_000,
            publish_call_mono_ns=2_100_000_000,
            publish_return_mono_ns=2_100_010_000,
            publish_exception='RuntimeError: local send failed',
            max_publish_age_sec=0.1)
        event = probe.snapshot()['publish_events'][1]
        check('r1_call_age_crossing_budget_is_visible',
              event['publish_age_at_call_over_budget'] is True
              and abs(event['publish_age_at_call_sec'] - 0.22) < 1e-9)
        check('r1_exception_is_a_distinct_local_outcome',
              event['publish_outcome'] == 'exception'
              and event['publish_exception'] == 'RuntimeError: local send failed'
              and event['external_ack'] is False)


def test_write_and_state_build_overhead_is_accounted():
    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp)
        probe.write(voxel_state=dict(cells=1), state_build_ns=1234)
        probe.write(voxel_state=dict(cells=1), state_build_ns=1234)
        overhead = _summary(tmp)['overhead']
        check('r1_periodic_write_cost_is_accounted',
              overhead['write']['calls'] == 1
              and overhead['write']['ns'] > 0
              and overhead['write']['bytes_max'] > 0
              and overhead['write']['us_mean'] is not None)
        check('r1_rate_stats_state_build_cost_is_accounted',
              overhead['state_build']['calls'] == 1
              and overhead['state_build']['ns'] >= 1234
              and overhead['state_build']['us_mean'] is not None)
        check('r1_overhead_scope_states_one_write_lag_and_no_external_ack',
              'current write' in overhead['scope']
              and 'external' in overhead['scope']
              and 'excludes ROS publish' in overhead['scope'])


def test_median_availability_and_frozen_service_gate():
    with tempfile.TemporaryDirectory() as tmp:
        probe = _new_probe(tmp, max_events=2)
        for value in (0.01, 0.02, 0.03):
            probe.observe_publish(
                iteration=1, gate_result=dict(
                    reason=None, publish_age_sec=value, source_age_sec=0.1,
                    reference_age_sec=0.01),
                confirmed_cells=1, cell_evidence=[_evidence(1, 1.0)],
                published_cells=1)
        snap = probe.snapshot()
        median, status = svc._median_from_ring(snap, 'publish_age_sec')
        check('r1_median_is_unavailable_when_ring_is_a_tail_sample',
              median is None and status.startswith('unavailable_tail_sample'))
        small = _new_probe(tmp + '/small')
        for value in (0.01, 0.03, 0.02):
            small.observe_publish(
                iteration=1, gate_result=dict(
                    reason=None, publish_age_sec=value, source_age_sec=0.1,
                    reference_age_sec=0.01),
                confirmed_cells=1, cell_evidence=[_evidence(1, 1.0)],
                published_cells=1)
        median, status = svc._median_from_ring(small.snapshot(), 'publish_age_sec')
        check('r1_median_is_computed_only_from_complete_ring',
              abs(median - 0.02) < 1e-12 and status == 'computed_from_complete_ring')

    ns = 1_000_000_000
    rows = [dict(stage='ready', monotonic_ns=0, event_id=1),
            dict(stage='deadline_bound', monotonic_ns=1, event_id=2,
                 common_deadline_ns=140 * ns),
            dict(stage='run_end', monotonic_ns=140 * ns, event_id=3)]

    def occ(oid, recv, accept, complete=None):
        base = 10 + len(rows)
        rows.append(dict(stage='rgb_received', occurrence_id=oid,
                         monotonic_ns=recv, event_id=base))
        rows.append(dict(stage='accept_train', occurrence_id=oid,
                         monotonic_ns=accept, event_id=base + 1))
        if complete is not None:
            rows.append(dict(stage='optimizer_completed', occurrence_id=oid,
                             monotonic_ns=complete, event_id=base + 2,
                             completion_evidence='cuda_event_synchronize',
                             finite_loss=True, effective_gradient=True))

    occ('timely', 6 * ns, 6 * ns + ns // 10, 6 * ns + ns // 2)
    occ('late', 7 * ns, 7 * ns + ns // 10, 8 * ns + ns // 2)
    occ('uncompleted', 100 * ns, 100 * ns + ns // 10)
    occ('last_second', 139 * ns + 500_000_000, 139 * ns + 600_000_000)
    gate = svc._service_gate_95(rows)
    check('r1_frozen_service_gate_uses_r4_occurrences',
          gate['accepted_train'] == 4 and gate['mature'] == 3
          and gate['timely'] == 1 and gate['excluded_last_second_by_receive'] == 1
          and gate['mature_uncompleted'] == 1
          and gate['ratio'] == 1 / 3 and gate['gate'] is False
          and gate['uses_flow_integrity'] is False
          and gate['uses_probe_subset'] is False)
    check('r1_mature_uncompleted_is_timely_failure_with_censored_duration',
          gate['mature_rows'][2]['timely'] is False
          and gate['mature_rows'][2]['final_duration_sec'] is None
          and gate['mature_rows'][2]['known_lower_bound_sec'] > 0)


def test_flow_accounting_separates_unknown_queued_completed():
    rows = []

    def add(oid, stage, **details):
        rows.append(dict(schema='tmr-r4-flow-v1', event_id=len(rows) + 1,
                         stage=stage, occurrence_id=oid, topic='cloud',
                         monotonic_ns=len(rows) + 1,
                         clock='host_monotonic_ns', **details))

    add('cloud:unknown', 'cloud_received')
    add('cloud:unknown', 'enqueued')
    add('cloud:unknown', 'dequeued')
    add('cloud:unknown', 'cloud_outcome', reason='unknown_provenance')
    add('cloud:queued', 'cloud_received')
    add('cloud:queued', 'enqueued')
    add('cloud:done', 'cloud_received')
    add('cloud:done', 'enqueued')
    add('cloud:done', 'dequeued')
    add('cloud:done', 'cloud_outcome', reason='bootstrap')
    integrity = flow_integrity(rows)
    counts = integrity['by_topic']['cloud']
    check('r1_flow_categories_stay_separate',
          counts['unknown_rejected'] == 1 and counts['queued'] == 1
          and counts['completed'] == 1 and counts['total_occurrences'] == 3)


def test_prepare_runner_negative_guards():
    try:
        svc._require_execute(False)
    except SystemExit:
        guard = True
    else:
        guard = False
    check('r1_run_refuses_without_execute', guard)
    calls = []
    old_runner = svc.runner
    svc.runner = SimpleNamespace(run=lambda **kwargs: calls.append(kwargs))
    try:
        try:
            svc.run(package=ROOT, execute=False)
        except SystemExit:
            pass
        try:
            svc.run(package=ROOT, execute=True, freeze_anchor_sha=None)
        except SystemExit:
            pass
    finally:
        svc.runner = old_runner
    check('r1_no_launch_before_execute_and_anchor', calls == [])

    effective = dict(
        dynamic_voxel_size=0.1, dynamic_voxel_min_hits=3,
        dynamic_voxel_max_age_sec=0.5, dynamic_voxel_min_observation_dt=0.01,
        dynamic_voxel_min_observation_span_sec=0.05,
        dynamic_voxel_observation_window_sec=0.5,
        dynamic_voxel_frontend_max_latency_sec=0.1, lidar_depth_max_dt=0.1,
        window_size=32, opacity_reset_value=0.1,
        provider_new_frame_priority_n=0, aux_depth_unknown_policy='skip',
        tmr_time_alignment_mode='recv', tmr_stop_gate=True,
        tmr_stop_margin_sec=0.5, tmr_submit_ledger=True,
        publish_dynamic_voxels=True, dynamic_voxel_frame_id='camera_init',
        dynamic_voxel_publish_interval=1, service_runtime_probe_dir='/tmp/x')
    check('r1_fixed_threshold_contract_accepts_reviewed_values',
          svc._check_threshold_contract(effective)['thresholds'] is True)
    drifted = dict(effective, dynamic_voxel_frontend_max_latency_sec=0.2)
    try:
        svc._check_threshold_contract(drifted)
    except SystemExit:
        drift_guard = True
    else:
        drift_guard = False
    check('r1_fixed_threshold_contract_rejects_drift', drift_guard)

    with tempfile.TemporaryDirectory() as tmp:
        run_dir = Path(tmp) / 'runs' / 'ctl_s0'
        run_dir.mkdir(parents=True)
        paths = dict(
            run_dir=str(run_dir),
            release_plan=str(run_dir / 'release_plan.json'),
            r3_manifest=str(run_dir / 'r3_manifest.json'),
            r4_dir=str(run_dir / 'r4'),
            terminal_eval_manifest=str(run_dir / 'fixed40.json'),
            pose_alternatives=str(run_dir / 'alternatives.json'),
            terminal_eval_dir=str(run_dir / 'terminal_fixed40'),
        )
        pairs = [
            ('--tmr_release_plan', paths['release_plan']),
            ('--tmr_r3_manifest', paths['r3_manifest']),
            ('--tmr_r4_dir', paths['r4_dir']),
            ('--tmr_terminal_eval_manifest', paths['terminal_eval_manifest']),
            ('--tmr_terminal_eval_alternatives', paths['pose_alternatives']),
            ('--tmr_terminal_eval_dir', paths['terminal_eval_dir']),
            ('--pair_live_record_path', str(run_dir / 'pair_live.jsonl')),
            ('--pair_live_bag_index', str(run_dir / 'bag_index.json')),
            ('--service_runtime_probe_dir', str(run_dir / 'service_runtime')),
            ('--tmr_stop_margin_sec', '0.5'),
        ]
        argv = ['python', 'train.py']
        for flag, value in pairs:
            argv += [flag, value]
        argv += ['--tmr_submit_ledger', '--tmr_stop_gate']
        commands = dict(train={'ctl_s0': argv}, paths={'ctl_s0': paths})
        check('r1_critical_argv_accepts_probe_flag',
              svc._check_critical_argv(commands, Path(run_dir / 'bag_index.json'),
                                       {})['probe_dir'].endswith('service_runtime'))
        missing_argv = ['python', 'train.py']
        for flag, value in pairs:
            if flag != '--service_runtime_probe_dir':
                missing_argv += [flag, value]
        missing_argv += ['--tmr_submit_ledger', '--tmr_stop_gate']
        missing = dict(train={'ctl_s0': missing_argv}, paths={'ctl_s0': paths})
        try:
            svc._check_critical_argv(missing, Path(run_dir / 'bag_index.json'), {})
        except SystemExit:
            reserved = True
        else:
            reserved = False
        check('r1_critical_argv_rejects_missing_probe_flag', reserved)

        anchor = Path(tmp) / 'freeze_anchor.json'
        anchor.write_text(json.dumps(dict(schema=svc.SCHEMA_ANCHOR)))
        try:
            svc._check_anchor(tmp, None)
        except SystemExit:
            anchor_guard = True
        else:
            anchor_guard = False
        check('r1_anchor_requires_external_sha', anchor_guard)


def test_production_wiring_order():
    train = (ROOT / 'train_slam.py').read_text()
    bridge = (ROOT / 'ros_bridge.py').read_text()
    scene = (ROOT / 'scene/__init__.py').read_text()
    check('r1_probe_flag_is_opt_in_default_empty',
          "add_argument('--service_runtime_probe_dir', type=str, default='',"
          in train)
    check('r1_probe_enable_is_flag_guarded',
          "if getattr(args, 'service_runtime_probe_dir', ''):"
          in train and 'svc_runtime.enable(' in train)
    check('r1_cloud_receive_stamped_before_invalid_and_enqueue',
          bridge.index("svc_runtime.bump('cloud_recv')")
          < bridge.index("svc_runtime.bump('cloud_invalid')")
          < bridge.index("svc_runtime.bump('cloud_enqueued')"))
    check('r1_binding_outcomes_are_separate',
          "svc_runtime.bump('lidar_bind_attempt')" in scene
          and "svc_runtime.bump('lidar_bind_ok')" in scene
          and "svc_runtime.bump('lidar_bind_no_match')" in scene
          and "svc_runtime.bump('lidar_bind_error')" in scene)
    candidate_at = train.index('svc_runtime.observe_candidate(')
    check('r1_candidate_observed_before_voxel_update',
          candidate_at < train.index('_voxel_update_step(', candidate_at))
    publish_at = train.index('dynamic_voxel_pub.publish(')
    check('r1_observe_runs_after_local_publish',
          publish_at < train.index('svc_runtime.observe_publish(', publish_at))
    check('r1_publish_records_call_and_return_timestamps',
          'publish_call_ns = time.monotonic_ns()' in train
          and 'publish_return_ns = time.monotonic_ns()' in train
          and 'gate_sample_mono_ns=publish_mono_ns' in train)
    check('r1_voxel_update_observed_in_production_helper',
          'svc_runtime.observe_voxel_update(len(candidates), accepted)' in train)


def main():
    test_default_off_and_explicit_enable()
    test_fixed_key_space_and_unknown_folding()
    test_candidate_and_admission_counters()
    test_publish_denominators_qualified_and_clear()
    test_clear_reasons_and_empty_denominator()
    test_bounded_ring_and_thread_safety()
    test_overhead_and_voxel_state()
    test_nonfinite_voxel_state_through_real_write()
    test_publish_event_timing_semantics()
    test_write_and_state_build_overhead_is_accounted()
    test_median_availability_and_frozen_service_gate()
    test_flow_accounting_separates_unknown_queued_completed()
    test_prepare_runner_negative_guards()
    test_production_wiring_order()
    failed = [item['name'] for item in RESULTS if not item['ok']]
    if failed:
        raise AssertionError('failed: %r' % failed)
    print('SVC-R1 service-runtime probe CPU checks passed (%d checks)' % len(RESULTS))
    for item in RESULTS:
        print('PASS %s' % item['name'])


if __name__ == '__main__':
    main()
