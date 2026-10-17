"""Bounded, opt-in observation for the SVC-R service/clock chain.

The probe is deliberately *not* a data structure for cell history.  It keeps
only fixed-size counters, fixed-key age aggregates and a bounded ring of the
last publish attempts.  Every method is a no-op unless the probe was enabled by
an explicit production argv flag, so the default training path is unchanged.

Counters follow the production path:

``cloud_recv -> lidar_bind -> train_view -> candidate -> voxel_update -> gate``

The gate counters keep the full confirmed-cell denominator separate from the
subset that actually passes the publish gate.  Clear reasons are counted with a
fixed key set; an unknown future reason is folded into ``other`` rather than
creating an unbounded key space.
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 'svc-service-runtime-probe-v1'

COUNTER_KEYS = (
    # ROS cloud receive entry / queueing (ros_bridge.py).
    'cloud_recv', 'cloud_invalid', 'cloud_enqueued', 'cloud_drop_full',
    # CameraProvider depth binding (scene/__init__.py).
    'lidar_bind_attempt', 'lidar_bind_ok', 'lidar_bind_no_match',
    'lidar_bind_error',
    # Training selection (train_slam.py).
    'train_view_selected', 'train_view_with_evidence',
    # Dynamic candidates and voxel-map admission (train_slam.py).
    'candidate_frames', 'candidate_frames_empty', 'candidate_points',
    'voxel_update_calls', 'voxel_update_candidate_calls',
    'voxel_update_points', 'voxel_update_accepted',
    # Publish gate denominators and outcomes.
    'gate_attempts', 'gate_candidates', 'gate_candidates_with_record',
    'gate_qualified_candidates', 'gate_publish_nonempty',
    'gate_published_cells', 'gate_clear_attempts',
    # Reserved sink for an unexpected counter key; never grows dynamically.
    'other',
)

REASON_KEYS = (
    'clock_unbound', 'publish_late', 'stale', 'future', 'out_of_order',
    'no_confirmed_cells', 'other',
)

AGE_KEYS = ('publish_age_sec', 'source_age_sec', 'reference_age_sec')


def _utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _finite(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _json_safe(value):
    """Recursively replace non-finite floats with ``None`` (JSON ``null``).

    A ``-inf``/``+inf``/``NaN`` timestamp is not a fresh value; ``None`` keeps
    it explicitly unknown instead of inventing a time or aborting the writer.
    """
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


class ServiceRuntimeProbe:
    """Thread-safe fixed-size observation sink (disabled by default)."""

    def __init__(self, path=None, max_events=512):
        self._lock = threading.RLock()
        self._max_events = max(1, int(max_events))
        self.reset(path=path)

    # ── lifecycle ─────────────────────────────────────────────────────────
    def reset(self, path=None):
        with self._lock:
            self._dir = None if not path else Path(path)
            self._summary_path = (None if self._dir is None
                                  else self._dir / 'summary.json')
            self._enabled = bool(path)
            self._started_utc = _utc_now()
            self._updated_utc = None
            self._last_write_mono = 0.0
            self._closed = False
            self._counters = {key: 0 for key in COUNTER_KEYS}
            self._reasons = {key: 0 for key in REASON_KEYS}
            self._ages = {
                key: {'count': 0, 'sum': 0.0, 'min': None, 'max': None}
                for key in AGE_KEYS
            }
            self._events = deque(maxlen=self._max_events)
            self._event_seq = 0
            self._overhead_ns = 0
            self._overhead_calls = 0
            # Periodic write and voxel-state-build costs are bounded counters,
            # not an unbounded list.  The state build includes rate_stats().
            self._write_calls = 0
            self._write_ns = 0
            self._write_ns_max = 0
            self._write_bytes_max = 0
            self._state_build_calls = 0
            self._state_build_ns = 0
            self._state_build_ns_max = 0

    def enable(self, path, max_events=None):
        if not path:
            self.disable()
            return False
        with self._lock:
            if max_events is not None:
                self._max_events = max(1, int(max_events))
            self.reset(path=path)
            return True

    def disable(self):
        with self._lock:
            self.reset(path=None)

    @property
    def enabled(self):
        return bool(self._enabled)

    # ── counters ──────────────────────────────────────────────────────────
    def bump(self, key, n=1):
        if not self._enabled:
            return
        start = time.perf_counter_ns()
        with self._lock:
            if key not in self._counters:
                key = 'other'
            self._counters[key] += int(n)
            self._overhead_calls += 1
            self._overhead_ns += time.perf_counter_ns() - start

    def observe_candidate(self, points):
        if not self._enabled:
            return
        count = int(points)
        start = time.perf_counter_ns()
        with self._lock:
            self._counters['candidate_frames'] += 1
            if count <= 0:
                self._counters['candidate_frames_empty'] += 1
            else:
                self._counters['candidate_points'] += count
            self._overhead_calls += 1
            self._overhead_ns += time.perf_counter_ns() - start

    def observe_voxel_update(self, points, accepted):
        if not self._enabled:
            return
        count = int(points)
        start = time.perf_counter_ns()
        with self._lock:
            self._counters['voxel_update_calls'] += 1
            if count > 0:
                self._counters['voxel_update_candidate_calls'] += 1
                self._counters['voxel_update_points'] += count
            if accepted:
                self._counters['voxel_update_accepted'] += 1
            self._overhead_calls += 1
            self._overhead_ns += time.perf_counter_ns() - start

    def observe_publish(self, *, iteration, gate_result, confirmed_cells,
                        cell_evidence, published_cells,
                        gate_sample_mono_ns=None, publish_call_mono_ns=None,
                        publish_return_mono_ns=None, publish_exception=None,
                        max_publish_age_sec=0.1,
                        observation_recv_mono_ns=None,
                        observation_recv_age_sec=None):
        """Record one actual local publish attempt, including the full denominator.

        ``confirmed_cells`` is the number of confirmed cells *before* the gate.
        ``published_cells`` is the non-empty published subset.  A gate reason
        means the whole group was cleared, so its candidates are counted in
        that clear reason and never in ``gate_qualified_candidates``.

        Timing semantics: ``publish_age_sec`` is the age at
        ``gate_sample_mono_ns`` (gate entry), not at the local publish call.
        The event also carries the observed gate-sample / local-publish-call /
        local-publish-return monotonic timestamps and the observe method's own
        start/end.  ``publish_outcome`` describes the local call only: it is
        never an external subscriber acknowledgement.
        """
        if not self._enabled:
            return
        start = time.perf_counter_ns()
        observe_start_ns = time.monotonic_ns()
        with self._lock:
            cells = max(0, int(confirmed_cells))
            published = max(0, int(published_cells))
            with_record = sum(1 for item in (cell_evidence or ())
                              if isinstance(item, dict))
            reason = gate_result.get('reason') if gate_result else None
            self._counters['gate_attempts'] += 1
            self._counters['gate_candidates'] += cells
            self._counters['gate_candidates_with_record'] += with_record
            if reason is None:
                self._counters['gate_qualified_candidates'] += cells
            else:
                self._counters['gate_clear_attempts'] += 1
                self._reasons[reason if reason in self._reasons else 'other'] += 1
            if published > 0:
                self._counters['gate_publish_nonempty'] += 1
                self._counters['gate_published_cells'] += published
            for age_key, field in (('publish_age_sec', 'publish_age_sec'),
                                   ('source_age_sec', 'source_age_sec'),
                                   ('reference_age_sec', 'reference_age_sec')):
                value = (gate_result or {}).get(field)
                if _finite(value):
                    stat = self._ages[age_key]
                    value = float(value)
                    stat['count'] += 1
                    stat['sum'] += value
                    stat['min'] = value if stat['min'] is None else min(stat['min'], value)
                    stat['max'] = value if stat['max'] is None else max(stat['max'], value)
            gate_age = (float(gate_result['publish_age_sec'])
                        if gate_result and _finite(gate_result.get('publish_age_sec'))
                        else None)
            call_delta_ns = (None if gate_sample_mono_ns is None
                             or publish_call_mono_ns is None
                             else int(publish_call_mono_ns) - int(gate_sample_mono_ns))
            return_delta_ns = (None if gate_sample_mono_ns is None
                               or publish_return_mono_ns is None
                               else int(publish_return_mono_ns) - int(gate_sample_mono_ns))
            call_age = (None if gate_age is None or call_delta_ns is None
                        else gate_age + call_delta_ns / 1_000_000_000.0)
            return_age = (None if gate_age is None or return_delta_ns is None
                          else gate_age + return_delta_ns / 1_000_000_000.0)
            try:
                budget = float(max_publish_age_sec)
            except (TypeError, ValueError):
                budget = 0.1
            event = dict(
                seq=int(self._event_seq + 1),
                iteration=int(iteration),
                reason=(None if reason is None else str(reason)),
                gate_decision=('publish' if reason is None else 'clear'),
                confirmed_cells=cells,
                cells_with_record=with_record,
                qualified=(reason is None),
                published_cells=published,
                publish_age_sec=gate_age,
                source_age_sec=(float(gate_result['source_age_sec'])
                                if gate_result and _finite(gate_result.get('source_age_sec'))
                                else None),
                reference_age_sec=(float(gate_result['reference_age_sec'])
                                   if gate_result and _finite(gate_result.get('reference_age_sec'))
                                   else None),
                gate_sample_mono_ns=(None if gate_sample_mono_ns is None
                                     else int(gate_sample_mono_ns)),
                observe_start_mono_ns=observe_start_ns,
                observe_end_mono_ns=None,
                observe_ns=None,
                publish_call_mono_ns=(None if publish_call_mono_ns is None
                                      else int(publish_call_mono_ns)),
                publish_return_mono_ns=(None if publish_return_mono_ns is None
                                        else int(publish_return_mono_ns)),
                gate_to_publish_call_ns=call_delta_ns,
                gate_to_publish_return_ns=return_delta_ns,
                observation_recv_mono_ns=(None if observation_recv_mono_ns is None
                                          else int(observation_recv_mono_ns)),
                observation_recv_age_sec=(None if observation_recv_age_sec is None
                                          else float(observation_recv_age_sec)),
                publish_age_at_call_sec=call_age,
                publish_age_at_return_sec=return_age,
                publish_age_at_call_over_budget=(None if call_age is None
                                                 else bool(call_age > budget)),
                publish_outcome=('exception' if publish_exception
                                 else ('returned' if publish_return_mono_ns is not None
                                       else 'attempted')),
                publish_exception=(None if not publish_exception
                                   else str(publish_exception)),
                local_publish_attempt=True,
                external_ack=False,
            )
            self._event_seq += 1
            self._events.append(event)
            observe_end_ns = time.monotonic_ns()
            event['observe_end_mono_ns'] = observe_end_ns
            event['observe_ns'] = observe_end_ns - observe_start_ns
            self._overhead_calls += 1
            self._overhead_ns += time.perf_counter_ns() - start

    # ── snapshot / write ──────────────────────────────────────────────────
    def snapshot(self, voxel_state=None):
        with self._lock:
            ages = {}
            for key, stat in self._ages.items():
                ages[key] = dict(stat)
                ages[key]['mean'] = (stat['sum'] / stat['count']
                                     if stat['count'] else None)
            raw_state = dict(voxel_state or {})
            unknown_fields = sorted(
                key for key, value in raw_state.items()
                if value is None or (isinstance(value, float)
                                     and not math.isfinite(value)))
            state = _json_safe(raw_state)
            return dict(
                schema=SCHEMA,
                enabled=bool(self._enabled),
                started_utc=self._started_utc,
                updated_utc=_utc_now(),
                counters=dict(self._counters),
                gate_reasons=dict(self._reasons),
                ages=ages,
                publish_events=list(self._events),
                publish_events_recorded=len(self._events),
                publish_events_capacity=self._max_events,
                overhead=dict(
                    calls=int(self._overhead_calls),
                    ns=int(self._overhead_ns),
                    us_per_call=(None if not self._overhead_calls else
                                 self._overhead_ns / self._overhead_calls / 1000.0),
                    write=dict(
                        calls=int(self._write_calls),
                        ns=int(self._write_ns),
                        ns_max=int(self._write_ns_max),
                        us_mean=(None if not self._write_calls else
                                 self._write_ns / self._write_calls / 1000.0),
                        bytes_max=int(self._write_bytes_max),
                    ),
                    state_build=dict(
                        calls=int(self._state_build_calls),
                        ns=int(self._state_build_ns),
                        ns_max=int(self._state_build_ns_max),
                        us_mean=(None if not self._state_build_calls else
                                 self._state_build_ns / self._state_build_calls / 1000.0),
                    ),
                    scope='counter/observe method bodies plus completed periodic write '
                          'and voxel-state build (including rate_stats); the current '
                          'write is measured after its payload is written, so a summary '
                          'reflects writes completed before it; excludes ROS publish and '
                          'any external receive/ack',
                ),
                voxel_state=state,
                voxel_state_unknown=unknown_fields,
                semantics=dict(
                    stage_order='cloud_recv->lidar_bind->train_view->candidate->voxel_update->gate',
                    denominator='gate_candidates is the confirmed-cell denominator before the gate',
                    published='gate_published_cells is the non-empty local publish subset only; '
                              'it is not an external subscriber ACK',
                    clears='gate_reasons counts whole-group clear attempts by reason',
                    history='bounded publish-event ring only; no per-cell history index',
                    publish_age='publish_age_sec is sampled at gate entry '
                                '(gate_sample_mono_ns); publish_age_at_call_sec adds the '
                                'measured gate-to-call delta and is the budget-check age',
                    publish_timing='each event carries gate_sample_mono_ns, '
                                   'publish_call_mono_ns, publish_return_mono_ns and the '
                                   'observe method start/end; observation runs after the '
                                   'local publish call and cannot delay it',
                    publish_outcome='local publish attempt/return/exception only; '
                                    'external_ack is always false',
                    voxel_state_unknown='null timestamps/rates mean unknown (for example '
                                        'no evidence-backed voxel update yet); they are never '
                                        'replaced by a fresh time',
                ),
            )

    def write(self, voxel_state=None, state_build_ns=None):
        if not self._enabled:
            return None
        write_start = time.perf_counter_ns()
        with self._lock:
            payload = self.snapshot(voxel_state=voxel_state)
            path = self._summary_path
            self._updated_utc = payload['updated_utc']
            self._last_write_mono = time.monotonic()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + '.tmp')
        text = json.dumps(payload, indent=2, sort_keys=True,
                          allow_nan=False) + '\n'
        tmp.write_text(text)
        os.replace(tmp, path)
        write_elapsed = time.perf_counter_ns() - write_start
        try:
            build_elapsed = max(0, int(state_build_ns))
        except (TypeError, ValueError):
            build_elapsed = None
        # Second acquisition of the same RLock after I/O.  No other lock is
        # held here, so the probe lock order is unchanged.
        with self._lock:
            self._write_calls += 1
            self._write_ns += write_elapsed
            self._write_ns_max = max(self._write_ns_max, write_elapsed)
            self._write_bytes_max = max(self._write_bytes_max,
                                        len(text.encode('utf-8')))
            if build_elapsed is not None:
                self._state_build_calls += 1
                self._state_build_ns += build_elapsed
                self._state_build_ns_max = max(self._state_build_ns_max,
                                               build_elapsed)
        return path

    def maybe_write(self, interval_sec=5.0, voxel_state=None,
                    state_build_ns=None):
        if not self._enabled:
            return None
        if time.monotonic() - self._last_write_mono < float(interval_sec):
            return None
        return self.write(voxel_state=voxel_state,
                          state_build_ns=state_build_ns)

    def due(self, interval_sec=5.0):
        return bool(self._enabled
                    and time.monotonic() - self._last_write_mono >= float(interval_sec))

    def close(self, voxel_state=None, state_build_ns=None):
        if not self._enabled:
            return None
        path = self.write(voxel_state=voxel_state,
                          state_build_ns=state_build_ns)
        with self._lock:
            self._closed = True
        return path


PROBE = ServiceRuntimeProbe()


def enable(path, max_events=None):
    return PROBE.enable(path, max_events=max_events)


def disable():
    PROBE.disable()


def bump(key, n=1):
    PROBE.bump(key, n=n)


def observe_candidate(points):
    PROBE.observe_candidate(points)


def observe_voxel_update(points, accepted):
    PROBE.observe_voxel_update(points, accepted)


def observe_publish(**kwargs):
    PROBE.observe_publish(**kwargs)


def maybe_write(interval_sec=5.0, voxel_state=None, state_build_ns=None):
    return PROBE.maybe_write(interval_sec=interval_sec, voxel_state=voxel_state,
                             state_build_ns=state_build_ns)


def due(interval_sec=5.0):
    return PROBE.due(interval_sec=interval_sec)


def write(voxel_state=None, state_build_ns=None):
    return PROBE.write(voxel_state=voxel_state, state_build_ns=state_build_ns)


def close(voxel_state=None, state_build_ns=None):
    return PROBE.close(voxel_state=voxel_state, state_build_ns=state_build_ns)
