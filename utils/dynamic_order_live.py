"""Default-off production wiring for ordered dynamic observations (SVC-D2).

This module owns only scalar scheduling/lease state and the *live* audit.  It
never copies a Camera image, depth tensor, or CUDA tensor.  A pending entry
stores no Camera; the active entry may hold at most one existing Camera
reference and releases it on every exit path.

The actual render and map write stay in ``train_slam.py`` / the existing
``DynamicVoxelMap``.  ``commit_admitted_observation`` from ``utils.dynamic_order``
is the only new map-writing helper, so the caller cannot silently bypass the
admission/active/evidence/age checks.  The legacy random dynamic write is
disabled by the production caller whenever this controller is enabled.
"""
from __future__ import annotations

from collections import deque
import json
import math
from pathlib import Path
import threading
from contextlib import contextmanager
import time

from utils.dynamic_order import (
    DynamicObservation,
    OrderedDynamicObservationScheduler,
    admit_train_frame,
    commit_admitted_observation,
    trace_terminal_path,
    _fit_terminal_error,
    _is_nonneg_int,
    _path_digest,
    TRACE_MAX_BYTES,
    TRACE_MAX_ROWS,
    TRACE_TERMINAL_MAX_BYTES,
    TRACE_TERMINAL_SCHEMA,
)
from utils.stop_gate import run_guarded


LIVE_SCHEMA = 'tmr-dynamic-order-live-v1'
LIVE_AUDIT_SCHEMA = 'tmr-dynamic-order-live-audit-v1'
LIVE_POLICY = 'pending_no_camera_active_one_ref_no_copy'

LIVE_REASONS = (
    'disabled', 'offer_accepted', 'offer_replaced', 'offer_rejected',
    'admission_denied', 'source_unknown', 'source_future',
    'source_not_admitted', 'source_identity_invalid',
    'source_identity_mismatch', 'split_not_train', 'test_not_train',
    'heldout_not_train', 'history_not_train', 'not_accepted',
    'pending_expired', 'active_expired', 'no_pending', 'wrong_active',
    'lease_failed', 'lease_evicted', 'no_camera', 'render_reused',
    'render_new', 'render_rejected', 'render_error', 'render_deadline',
    'no_candidates', 'commit_accepted', 'commit_rejected', 'commit_error',
    'stop_gate', 'gate_reject', 'audit_error', 'duplicate_evidence',
    'active', 'cancelled', 'other',
)


def _json_safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    return str(value)


class LiveOrderAudit:
    """Bounded live-event JSONL + terminal marker, independent of map work.

    Limits match D1: at most 200,000 rows and 128 MiB in the exclusive trace,
    512-row in-memory tail, and a separate <=1 KiB UTF-8 terminal sidecar.  An
    audit I/O error stops the trace and never propagates into scheduling/map
    work.
    """

    def __init__(self, path=None, *, enabled=False, max_rows=TRACE_MAX_ROWS,
                 max_bytes=TRACE_MAX_BYTES, tail_capacity=512):
        self.enabled = bool(enabled)
        self.path = None if path is None else Path(path)
        self.max_rows = min(TRACE_MAX_ROWS, max(0, int(max_rows)))
        self.max_bytes = min(TRACE_MAX_BYTES, max(0, int(max_bytes)))
        self._tail = deque(maxlen=max(0, int(tail_capacity)))
        self._lock = threading.Lock()
        self._counters = {
            'events': 0, 'trace_rows': 0, 'trace_bytes': 0,
            'trace_stopped': 0, 'trace_error': 0, 'trace_incomplete': 0,
            'trace_terminal_marker_written': 0,
            'trace_terminal_marker_bytes': 0,
            'record_cost_ns_total': 0, 'record_cost_ns_max': 0,
            'file_write_ns_total': 0,
        }
        self._reasons = {name: 0 for name in LIVE_REASONS}
        self._trace_stopped = False
        self._trace_stop_reason = None
        self._trace_error = None
        self._terminal_path = (None if self.path is None
                               else trace_terminal_path(self.path))
        self._terminal_written = False
        self._stream = None
        if self.enabled and self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._stream = self.path.open('xb')

    def _stop_trace(self, reason):
        self._trace_stopped = True
        if self._trace_stop_reason is None:
            self._trace_stop_reason = str(reason)
        self._counters['trace_stopped'] = 1
        self._counters['trace_incomplete'] = 1

    def _fail_trace(self, operation, exc):
        self._stop_trace('io_error_' + str(operation))
        self._counters['trace_error'] = 1
        self._trace_error = ('%s: %s' % (operation, exc))[:200]
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass

    def record(self, event, *, observation=None, admission=None, reason=None,
               now_mono_ns=None, age_ns=None, deadline_ns=None,
               candidate_points=None, cost_ns=None, details=None):
        """Append one bounded decision row; never raises on audit failure."""
        if not self.enabled:
            return False
        started = time.perf_counter_ns()
        safe_reason = (reason if reason in self._reasons else
                       ('other' if reason else None))
        row = {
            'schema': LIVE_AUDIT_SCHEMA,
            'event': str(event),
            'monotonic_ns': (None if now_mono_ns is None else int(now_mono_ns)),
            'age_ns': (None if age_ns is None else int(age_ns)),
            'deadline_ns': (None if deadline_ns is None else int(deadline_ns)),
            'reason': safe_reason,
            'candidate_points': (None if candidate_points is None
                                 else int(candidate_points)),
            'cost_ns': (None if cost_ns is None else int(cost_ns)),
            'details': _json_safe(details or {}),
        }
        if isinstance(observation, DynamicObservation):
            row.update({
                'token': observation.token,
                'frame_occurrence': observation.frame_occurrence,
                'frame_uid': observation.frame_uid,
                'camera_source_ts': observation.camera_source_ts,
                'cloud_source_ts': observation.cloud_source_ts,
                'recv_mono_ns': observation.recv_mono_ns,
                'pair_source_ts': observation.pair_source_ts,
                'evidence_id': observation.evidence_id,
                'stream_id': observation.stream_id,
                'clock_domain': observation.clock_domain,
                'source_permission': observation.source_permission,
                'permission_digest': observation.permission_digest,
            })
        if admission is not None and hasattr(admission, 'as_record'):
            row['admission'] = _json_safe(admission.as_record())
        line = (json.dumps(row, sort_keys=True, separators=(',', ':'),
                           allow_nan=False) + '\n').encode('utf-8')
        file_ns = 0
        with self._lock:
            self._counters['events'] += 1
            if safe_reason:
                self._reasons[safe_reason] += 1
            self._tail.append(row)
            if self._stream is not None and not self._trace_stopped:
                if (self._counters['trace_rows'] + 1 > self.max_rows
                        or self._counters['trace_bytes'] + len(line) > self.max_bytes):
                    self._stop_trace('budget_rows'
                                     if self._counters['trace_rows'] + 1 > self.max_rows
                                     else 'budget_bytes')
                else:
                    write_start = time.perf_counter_ns()
                    written = False
                    try:
                        self._stream.write(line)
                    except OSError as exc:
                        self._fail_trace('write', exc)
                    else:
                        try:
                            self._stream.flush()
                        except OSError as exc:
                            self._fail_trace('flush', exc)
                        else:
                            written = True
                    file_ns = time.perf_counter_ns() - write_start
                    if written:
                        self._counters['trace_rows'] += 1
                        self._counters['trace_bytes'] += len(line)
            self._counters['file_write_ns_total'] += file_ns
            elapsed = time.perf_counter_ns() - started
            self._counters['record_cost_ns_total'] += elapsed
            self._counters['record_cost_ns_max'] = max(
                self._counters['record_cost_ns_max'], elapsed)
        return True

    def _write_terminal_locked(self):
        if self._terminal_path is None or self._terminal_written:
            return False
        incomplete = bool(self._counters['trace_incomplete']
                          or self._counters['trace_error']
                          or self._trace_error is not None)
        payload = {
            'schema': TRACE_TERMINAL_SCHEMA,
            'trace_path_sha256': _path_digest(self.path),
            'terminal_path_sha256': _path_digest(self._terminal_path),
            'trace_complete': not incomplete,
            'trace_stopped': bool(self._trace_stopped),
            'trace_stop_reason': self._trace_stop_reason,
            'trace_error': self._trace_error,
            'trace_rows': int(self._counters['trace_rows']),
            'trace_bytes': int(self._counters['trace_bytes']),
            'trace_max_rows': int(self.max_rows),
            'trace_max_bytes': int(self.max_bytes),
            'marker_budget_bytes': int(TRACE_TERMINAL_MAX_BYTES),
        }
        data = _fit_terminal_error(payload)
        if len(data) > TRACE_TERMINAL_MAX_BYTES:
            payload = {
                'schema': TRACE_TERMINAL_SCHEMA,
                'trace_path_sha256': payload.get('trace_path_sha256'),
                'terminal_path_sha256': payload.get('terminal_path_sha256'),
                'trace_complete': False,
                'trace_stopped': True,
                'trace_stop_reason': 'marker_budget',
                'trace_error': None,
                'trace_rows': payload['trace_rows'],
                'trace_bytes': payload['trace_bytes'],
                'trace_max_rows': payload['trace_max_rows'],
                'trace_max_bytes': payload['trace_max_bytes'],
                'marker_budget_bytes': int(TRACE_TERMINAL_MAX_BYTES),
            }
            data = _fit_terminal_error(payload)
        try:
            with self._terminal_path.open('xb') as stream:
                stream.write(data)
                stream.flush()
        except OSError as exc:
            self._counters['trace_error'] = 1
            self._counters['trace_incomplete'] = 1
            self._trace_error = ('terminal_write: %s' % exc)[:200]
            return False
        self._terminal_written = True
        self._counters['trace_terminal_marker_written'] = 1
        self._counters['trace_terminal_marker_bytes'] = len(data)
        return True

    def snapshot(self):
        with self._lock:
            return {
                'schema': LIVE_AUDIT_SCHEMA, 'enabled': self.enabled,
                'trace_path': None if self.path is None else str(self.path),
                'trace_terminal_path': (None if self._terminal_path is None
                                        else str(self._terminal_path)),
                'tail_capacity': self._tail.maxlen,
                'trace_max_rows': self.max_rows,
                'trace_max_bytes': self.max_bytes,
                'trace_stopped': self._trace_stopped,
                'trace_stop_reason': self._trace_stop_reason,
                'trace_error': self._trace_error,
                'trace_terminal_written': self._terminal_written,
                'counters': dict(self._counters),
                'reasons': dict(self._reasons),
                'tail': list(self._tail),
            }

    def close(self):
        with self._lock:
            if self._stream is not None:
                try:
                    self._stream.close()
                except OSError as exc:
                    self._stop_trace('io_error_close')
                    self._counters['trace_error'] = 1
                    self._trace_error = ('close: %s' % exc)[:200]
                self._stream = None
            self._write_terminal_locked()


@contextmanager
def _timed_lock(lock, sink, prefix):
    """D4 audit helper: separate lock wait from the work done under the lock."""
    sink[prefix + '_wait_start_mono_ns'] = time.monotonic_ns()
    lock.acquire()
    sink[prefix + '_acquired_mono_ns'] = time.monotonic_ns()
    try:
        yield
    finally:
        lock.release()


class DynamicOrderLiveController:
    """Production bridge from accepted train cameras to D1's ordered commit.

    Enabled only by ``--dynamic_order_live``.  The caller supplies the real
    ``BoundaryLedger``, shared ``StopGate``, production ``DynamicVoxelMap``,
    and the existing Gaussian/map locks.  The controller never acquires the
    Provider camera lock while waiting for a Gaussian/GPU lock: borrowing is a
    short lookup whose lock is released before render/map.
    """

    def __init__(self, *, ledger, gate, voxel_map, expected_stream_id,
                 clock_domain, audit=None, render_lock=None, map_lock=None,
                 enabled=True, pair_max_dt_sec=0.1,
                 max_receive_age_ns=100_000_000,
                 expected_bag_run_id=None, expected_bag_sha256=None,
                 clock=None):
        self.enabled = bool(enabled)
        self.ledger = ledger
        self.gate = gate
        self.voxel_map = voxel_map
        self.expected_stream_id = str(expected_stream_id or '')
        self.clock_domain = str(clock_domain or '')
        self.audit = audit
        self.render_lock = render_lock
        self.map_lock = map_lock
        self.pair_max_dt_sec = float(pair_max_dt_sec)
        self.max_receive_age_ns = int(max_receive_age_ns)
        self.expected_bag_run_id = expected_bag_run_id
        self.expected_bag_sha256 = expected_bag_sha256
        self._clock = clock or time.monotonic_ns
        self.scheduler = OrderedDynamicObservationScheduler(
            enabled=self.enabled,
            clock_domain=self.clock_domain,
            expected_stream_id=(self.expected_stream_id or None),
            pair_max_dt_sec=self.pair_max_dt_sec,
            max_receive_age_ns=self.max_receive_age_ns)
        self._lock = threading.RLock()
        # B2 handoff lock: offer + admission/evidence storage, and claim +
        # admission/evidence lookup, each happen in one short critical section.
        # This lock is never held while borrowing a Camera, rendering, or
        # touching the Gaussian/map locks.
        self._handoff_lock = threading.RLock()
        self._admission_by_token = {}
        self._evidence_by_token = {}
        self._active_camera = None
        self._active_uid = None
        self._last_reuse = None
        self._counters = {
            'accepted_cameras': 0, 'admission_denied': 0,
            'offers': 0, 'offer_accepted': 0, 'offer_replaced': 0,
            'claims': 0, 'lease_attempts': 0, 'lease_failed': 0,
            'reused_renders': 0, 'new_renders': 0,
            'render_failures': 0, 'render_deadline_rejects': 0,
            'empty_candidates': 0, 'commit_attempts': 0, 'committed': 0,
            'commit_rejected': 0, 'commit_errors': 0,
            'expired': 0, 'audit_failures': 0, 'cancelled': 0,
            'handoff_missing_context': 0, 'handoff_cleanups': 0,
        }

    # ── audit helper: audit failure must never reach map work ───────────────
    def _audit(self, event, **kwargs):
        if self.audit is None:
            return
        try:
            self.audit.record(event, **kwargs)
        except BaseException:
            with self._lock:
                self._counters['audit_failures'] += 1

    def _deadline(self, item):
        return int(item.recv_mono_ns) + self.max_receive_age_ns

    def _drop_token(self, token, *, count=False):
        """Remove one token's admission/evidence under the handoff lock."""
        if token is None:
            return False
        with self._handoff_lock:
            admission = self._admission_by_token.pop(token, None)
            evidence = self._evidence_by_token.pop(token, None)
            removed = admission is not None or evidence is not None
            if removed:
                self._counters['handoff_cleanups'] += 1
            elif count:
                self._counters['handoff_missing_context'] += 1
            return removed

    # ── ingest side: real split + real acceptance + real provenance ─────────
    def note_camera_accepted(self, camera, *, split, is_test_frame, history,
                             accept_event='accept_train', iteration=None,
                             now_mono_ns=None):
        if not self.enabled:
            return {'accepted': False, 'reason': 'disabled'}
        now = int(self._clock() if now_mono_ns is None else now_mono_ns)
        provenance = getattr(camera, 'lidar_input_provenance', None)
        try:
            classification = self.ledger.classify(
                'cloud', {'input_provenance': provenance})
        except BaseException:
            classification = {'status': 'unknown'}
        evidence = getattr(camera, 'lidar_evidence', None)
        pair_source_ts = (evidence.get('pair_source_ts')
                          if isinstance(evidence, dict) else None)
        frame_occurrence = getattr(camera, 'flow_occurrence_id', None)
        frame_uid = getattr(camera, 'frame_uid', getattr(camera, 'uid', None))
        camera_source_ts = getattr(camera, 'header_ts',
                                   getattr(camera, 'ts', None))
        # D4 bounded decomposition fields, copied from the same accepted
        # Camera.  They are audit-only and never enter admission/scheduling.
        d4_timing = getattr(camera, 'd4_timing', None)
        lidar_binding = getattr(camera, 'lidar_binding', None)
        denied_context = {
            'split': split, 'iteration': iteration,
            'classification': classification,
            'frame_occurrence': frame_occurrence,
            'frame_uid': frame_uid,
            'camera_source_ts': camera_source_ts,
            'pair_source_ts': pair_source_ts,
            'lidar_cloud_ts': getattr(camera, 'lidar_cloud_ts', None),
            'lidar_binding': lidar_binding,
            'timing': d4_timing,
        }
        admission = admit_train_frame(
            frame_occurrence=frame_occurrence, frame_uid=frame_uid,
            camera_source_ts=camera_source_ts,
            pair_source_ts=pair_source_ts, split=split,
            accepted=bool(accept_event == 'accept_train'),
            is_test_frame=is_test_frame, history=history,
            lidar_input_provenance=provenance,
            source_classification=classification,
            accept_event=accept_event,
            expected_bag_run_id=self.expected_bag_run_id,
            expected_bag_sha256=self.expected_bag_sha256)
        self._counters['accepted_cameras'] += 1
        if not admission.allowed:
            self._counters['admission_denied'] += 1
            self._audit('admission_denied', admission=admission,
                        reason=admission.reason, now_mono_ns=now,
                        details=denied_context)
            return {'accepted': False, 'reason': admission.reason}
        stable_item = None
        replaced = False
        # B2: the scheduler offer and the controller's admission/evidence
        # storage are one handoff unit.  poll() cannot claim between them, so
        # a valid observation can never be consumed without its context.
        with self._handoff_lock:
            pending_before = self.scheduler.snapshot().get('pending')
            result = self.scheduler.offer(
                admission=admission, evidence=evidence, now_mono_ns=now)
            self._counters['offers'] += 1
            if result.get('accepted'):
                token = result['token']
                self._admission_by_token[token] = admission
                self._evidence_by_token[token] = dict(evidence)
                replaced = bool(result.get('pending_replaced'))
                if replaced and pending_before is not None:
                    # Replaced pending must not retain admission/evidence
                    # scalars; it has no Camera reference by construction.
                    old_token = pending_before.get('token')
                    self._admission_by_token.pop(old_token, None)
                    self._evidence_by_token.pop(old_token, None)
                    self._counters['handoff_cleanups'] += 1
                pending_now = self.scheduler.snapshot().get('pending')
                if pending_now is not None and pending_now.get('token') == token:
                    stable_item = DynamicObservation(**pending_now)
                self._counters['offer_accepted'] += 1
                if replaced:
                    self._counters['offer_replaced'] += 1
        if result.get('accepted'):
            # Audit the item returned by the same offer, never a later
            # post-handoff pending snapshot that a consumer may have claimed.
            self._audit('offer_accepted', observation=stable_item,
                        admission=admission,
                        reason=('offer_replaced' if replaced
                                else 'offer_accepted'),
                        now_mono_ns=now,
                        details={'pending_replaced': replaced,
                                 'iteration': iteration, 'split': split,
                                 'timing': d4_timing,
                                 'lidar_cloud_ts': getattr(camera, 'lidar_cloud_ts', None)})
        else:
            self._audit('offer_rejected', admission=admission,
                        reason=result.get('reason'), now_mono_ns=now,
                        details={'scheduler': result,
                                 'iteration': iteration, 'split': split,
                                 'timing': d4_timing,
                                 'lidar_cloud_ts': getattr(camera, 'lidar_cloud_ts', None)})
        return result

    # ── main-process consumer side ──────────────────────────────────────────
    def _borrow_camera(self, camera_provider, uid, now):
        self._counters['lease_attempts'] += 1
        try:
            camera = camera_provider.borrow_train_camera(uid)
        except BaseException:
            camera = None
        if camera is None:
            self._counters['lease_failed'] += 1
            return None
        with self._lock:
            self._active_camera = camera
            self._active_uid = str(uid)
        return camera

    def _release_camera(self):
        with self._lock:
            self._active_camera = None
            self._active_uid = None

    def _finish_active(self, item, *, reason, accepted=False, now=None,
                       details=None):
        result = self.scheduler.complete(
            item, now_mono_ns=(self._clock() if now is None else now),
            accepted=accepted)
        self._release_camera()
        self._drop_token(item.token)
        self._audit('active', observation=item, reason=reason,
                    now_mono_ns=(self._clock() if now is None else now),
                    age_ns=(self._clock() - item.recv_mono_ns
                            if now is None else int(now) - item.recv_mono_ns),
                    deadline_ns=self._deadline(item),
                    details={'complete': result, **(details or {})})
        return result

    def note_training_render(self, camera, evidence, candidates,
                             *, complete_mono_ns, map_epoch):
        """Remember one completed training render for strict reuse only.

        No image/tensor is retained.  Reuse requires the exact camera UID,
        evidence id, and unchanged map epoch.  A render completed after the
        original cloud deadline can never be reused for a map write.
        """
        if not self.enabled or not isinstance(evidence, dict):
            return False
        uid = str(getattr(camera, 'frame_uid', getattr(camera, 'uid', '')))
        try:
            recv_ns = int(evidence.get('recv_mono_ns'))
        except (TypeError, ValueError):
            return False
        if int(complete_mono_ns) > recv_ns + self.max_receive_age_ns:
            return False
        if hasattr(candidates, 'detach'):
            candidates = candidates.detach().cpu().numpy()
        self._last_reuse = {
            'uid': uid,
            'evidence_id': str(evidence.get('evidence_id', '')),
            'map_epoch': int(map_epoch),
            'complete_mono_ns': int(complete_mono_ns),
            'candidates': candidates,
        }
        return True

    def _reuse_candidates(self, camera, item, map_epoch):
        reuse = self._last_reuse
        if reuse is None:
            return None
        uid = str(getattr(camera, 'frame_uid', getattr(camera, 'uid', '')))
        if (reuse['uid'] != uid
                or reuse['evidence_id'] != item.evidence_id
                or reuse['map_epoch'] != int(map_epoch)):
            return None
        return reuse

    def poll(self, *, now_mono_ns=None, map_epoch=0, camera_provider,
             render_fn):
        """Claim and consume at most one active observation.

        ``render_fn(camera, item)`` must perform the real independent render
        under the caller's Gaussian lock and return
        ``(candidate_points, meta)`` where ``meta['gpu_evidence']`` names the
        actual completion evidence.  Empty candidates complete the active
        slot without touching the map.
        """
        if not self.enabled:
            return {'consumed': False, 'reason': 'disabled'}
        now = int(self._clock() if now_mono_ns is None else now_mono_ns)
        expired_pending = None
        # B2: claim and the admission/evidence lookup use the same short lock
        # as the offer/store side.  It is released before borrowing a Camera,
        # rendering, or taking the Gaussian/map locks.
        with self._handoff_lock:
            before = self.scheduler.snapshot()
            item = self.scheduler.claim_next(now_mono_ns=now)
            if item is None:
                pending = before.get('pending')
                if (pending is not None and
                        now - int(pending['recv_mono_ns'])
                        > self.max_receive_age_ns):
                    expired_pending = pending
                    self._admission_by_token.pop(pending.get('token'), None)
                    self._evidence_by_token.pop(pending.get('token'), None)
                    self._counters['handoff_cleanups'] += 1
            else:
                admission = self._admission_by_token.get(item.token)
                evidence = self._evidence_by_token.get(item.token)
                if admission is None or evidence is None:
                    # Defensive cleanup: an inconsistent token must not leak
                    # either map even if a future caller bypasses the handoff.
                    self._admission_by_token.pop(item.token, None)
                    self._evidence_by_token.pop(item.token, None)
                    self._counters['handoff_missing_context'] += 1
        if item is None:
            if expired_pending is not None:
                self._counters['expired'] += 1
                self._audit('pending_expired', reason='pending_expired',
                            now_mono_ns=now,
                            age_ns=now - int(expired_pending['recv_mono_ns']),
                            deadline_ns=(int(expired_pending['recv_mono_ns'])
                                         + self.max_receive_age_ns),
                            details={'frame_uid': expired_pending.get('frame_uid')})
            return {'consumed': False, 'reason': 'no_pending'}
        self._counters['claims'] += 1
        snapshot = self.scheduler.snapshot()
        pending = snapshot.get('pending')
        # The active record is exposed by the scheduler; pending must not own
        # a Camera.  This is the production invariant, checked without copying.
        if pending is not None:
            self._release_camera()
        if admission is None or evidence is None:
            self._finish_active(item, reason='admission_not_permitted', now=now)
            return {'consumed': False, 'reason': 'admission_not_permitted'}
        camera = self._borrow_camera(camera_provider, item.frame_uid, now)
        if camera is None:
            self._audit('lease_failed', observation=item, reason='lease_failed',
                        now_mono_ns=now, age_ns=now - item.recv_mono_ns,
                        deadline_ns=self._deadline(item),
                        details={'uid': item.frame_uid})
            self._finish_active(item, reason='lease_failed', now=now)
            return {'consumed': False, 'reason': 'lease_failed'}
        try:
            if now - item.recv_mono_ns > self.max_receive_age_ns:
                self._counters['expired'] += 1
                self._finish_active(item, reason='active_expired', now=now)
                return {'consumed': False, 'reason': 'active_expired'}

            reuse = self._reuse_candidates(camera, item, map_epoch)
            started = time.perf_counter_ns()
            candidates = None
            render_meta = {}
            if reuse is not None:
                candidates = reuse['candidates']
                render_meta = {
                    'reuse': True,
                    'complete_mono_ns': reuse['complete_mono_ns'],
                    'gpu_evidence': 'training_render_complete',
                }
                self._counters['reused_renders'] += 1
                self._audit('render_reused', observation=item,
                            reason='render_reused', now_mono_ns=now,
                            age_ns=now - item.recv_mono_ns,
                            deadline_ns=self._deadline(item),
                            candidate_points=len(candidates),
                            details={'map_epoch': int(map_epoch),
                                     'complete_mono_ns': reuse['complete_mono_ns']})
            else:
                try:
                    render_submit_mono_ns = int(self._clock())
                    lock = (self.render_lock if self.render_lock is not None
                            else _NullLock())
                    render_lock_timing = {}
                    with _timed_lock(lock, render_lock_timing, 'render_lock'):
                        admitted, result = run_guarded(
                            self.gate, 'dynamic_order_render',
                            lambda: render_fn(camera, item), allow_unbound=False,
                            evidence='torch_cuda_synchronize')
                    render_return_mono_ns = int(self._clock())
                    if not admitted:
                        self._counters['render_failures'] += 1
                        self._finish_active(item, reason='gate_reject', now=now)
                        return {'consumed': False, 'reason': 'gate_reject'}
                    candidates, render_meta = result
                    self._counters['new_renders'] += 1
                except BaseException as exc:
                    self._counters['render_failures'] += 1
                    self._audit('render_error', observation=item,
                                reason='render_error', now_mono_ns=now,
                                age_ns=now - item.recv_mono_ns,
                                deadline_ns=self._deadline(item),
                                details={'error': repr(exc)[:200]})
                    self._finish_active(item, reason='render_error', now=now)
                    return {'consumed': False, 'reason': 'render_error'}
                if render_meta.get('gpu_evidence') not in (
                        'torch_cuda_synchronize', 'cuda_event_synchronize'):
                    self._counters['render_failures'] += 1
                    self._audit('render_rejected', observation=item,
                                reason='render_rejected', now_mono_ns=now,
                                age_ns=now - item.recv_mono_ns,
                                deadline_ns=self._deadline(item),
                                details={'gpu_evidence':
                                         render_meta.get('gpu_evidence')})
                    self._finish_active(item, reason='render_rejected', now=now)
                    return {'consumed': False, 'reason': 'render_rejected'}
                self._audit('render_new', observation=item, reason='render_new',
                            now_mono_ns=now,
                            age_ns=now - item.recv_mono_ns,
                            deadline_ns=self._deadline(item),
                            candidate_points=len(candidates),
                            cost_ns=int(time.perf_counter_ns() - started),
                            details={'map_epoch': int(map_epoch),
                                     'render_submit_mono_ns': render_submit_mono_ns,
                                     'render_return_mono_ns': render_return_mono_ns,
                                     'render_lock_timing': render_lock_timing,
                                     **render_meta})

            now_after_render = int(self._clock())
            if now_after_render - item.recv_mono_ns > self.max_receive_age_ns:
                self._counters['render_deadline_rejects'] += 1
                self._finish_active(item, reason='render_deadline',
                                    now=now_after_render)
                return {'consumed': False, 'reason': 'render_deadline'}
            if candidates is None or len(candidates) == 0:
                self._counters['empty_candidates'] += 1
                self._finish_active(item, reason='no_candidates',
                                    now=now_after_render)
                return {'consumed': False, 'reason': 'no_candidates'}

            self._counters['commit_attempts'] += 1
            map_lock = (self.map_lock if self.map_lock is not None
                        else _NullLock())
            map_lock_timing = {}
            try:
                with _timed_lock(map_lock, map_lock_timing, 'map_commit_lock'):
                    commit_started = time.perf_counter_ns()
                    commit_start_mono_ns = int(self._clock())
                    result = commit_admitted_observation(
                        self.scheduler, item=item, admission=admission,
                        evidence=evidence, voxel_map=self.voxel_map,
                        points=candidates, gate=self.gate,
                        now_mono_ns=int(self._clock()),
                        stop_gate_kind='dynamic_order_commit')
                    commit_end_mono_ns = int(self._clock())
                    commit_ns = int(time.perf_counter_ns() - commit_started)
            except BaseException as exc:
                self._counters['commit_errors'] += 1
                self._audit('commit_error', observation=item,
                            reason='commit_error', now_mono_ns=int(self._clock()),
                            age_ns=int(self._clock()) - item.recv_mono_ns,
                            deadline_ns=self._deadline(item),
                            details={'error': repr(exc)[:200]})
                self._finish_active(item, reason='commit_error', now=int(self._clock()))
                return {'consumed': False, 'reason': 'commit_error'}
            self._release_camera()
            self._drop_token(item.token)
            if result.get('committed'):
                self._counters['committed'] += 1
                self._audit('commit_accepted', observation=item,
                            reason='commit_accepted', now_mono_ns=int(self._clock()),
                            age_ns=int(self._clock()) - item.recv_mono_ns,
                            deadline_ns=self._deadline(item),
                            candidate_points=len(candidates),
                            cost_ns=commit_ns,
                            details={'commit': result,
                                     'map_commit_start_mono_ns': commit_start_mono_ns,
                                     'map_commit_end_mono_ns': commit_end_mono_ns,
                                     'map_commit_lock_timing': map_lock_timing})
                return {'consumed': True, 'reason': 'commit_accepted',
                        'candidates': len(candidates), 'commit': result,
                        'observation': item}
            self._counters['commit_rejected'] += 1
            reason = result.get('reason') or 'commit_rejected'
            if reason == 'stop_gate':
                self._counters['commit_rejected'] += 0
            self._audit('commit_rejected', observation=item, reason=reason,
                        now_mono_ns=int(self._clock()),
                        age_ns=int(self._clock()) - item.recv_mono_ns,
                        deadline_ns=self._deadline(item),
                        candidate_points=len(candidates),
                        cost_ns=commit_ns, details={
                            'commit': result,
                            'map_commit_start_mono_ns': commit_start_mono_ns,
                            'map_commit_end_mono_ns': commit_end_mono_ns,
                            'map_commit_lock_timing': map_lock_timing})
            return {'consumed': False, 'reason': reason, 'commit': result}
        except BaseException as exc:
            self._counters['cancelled'] += 1
            self._audit('render_error', observation=item, reason='commit_error',
                        now_mono_ns=int(self._clock()),
                        details={'error': repr(exc)[:200]})
            self._finish_active(item, reason='commit_error',
                                now=int(self._clock()))
            return {'consumed': False, 'reason': 'commit_error'}
        finally:
            self._release_camera()

    def snapshot(self):
        audit = None if self.audit is None else self.audit.snapshot()
        return {
            'schema': LIVE_SCHEMA,
            'enabled': self.enabled,
            'policy': LIVE_POLICY,
            'expected_stream_id': self.expected_stream_id,
            'clock_domain': self.clock_domain,
            'max_receive_age_ns': self.max_receive_age_ns,
            'pair_max_dt_sec': self.pair_max_dt_sec,
            'active_camera_held': self._active_camera is not None,
            'active_uid': self._active_uid,
            'pending_capacity': 1,
            'handoff_admission_entries': len(self._admission_by_token),
            'handoff_evidence_entries': len(self._evidence_by_token),
            'counters': dict(self._counters),
            'scheduler': self.scheduler.snapshot(),
            'audit': audit,
        }

    def shutdown(self):
        with self._handoff_lock:
            self._admission_by_token.clear()
            self._evidence_by_token.clear()
        with self._lock:
            self._release_camera()
        if self.audit is not None:
            try:
                self.audit.close()
            except BaseException:
                self._counters['audit_failures'] += 1


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False
