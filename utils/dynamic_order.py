"""Default-off, bounded scheduler/audit primitives for ordered dynamic evidence.

This module deliberately stores only identifiers and scalar evidence metadata;
it never owns a Camera, image, depth tensor, CUDA tensor, or rendered product.
Production integration must resolve the frame identifier at consumption time
and keep the render/map mutation under the existing shared lock and StopGate.

Revision 1 closes the reviewed D1 gaps without changing the generic
``DynamicVoxelMap`` API: a frame is offered only with a frozen, data-derived
train admission, and the only map-writing helper in this module rechecks that
admission plus the active token, evidence identity, and original receive age
under the scheduler lock before calling the real map through the real StopGate.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import threading
import time

from utils.evidence_clock import (
    CLOCK_UNBOUND,
    FUTURE,
    NO_CONFIRMED_CELLS,
    PUBLISH_MAX_AGE_NS,
    PUBLISH_LATE,
    OUT_OF_ORDER,
    STALE,
    validate_evidence,
)
from utils.stop_gate import run_guarded


PENDING_CAPACITY = 1
TAIL_CAPACITY = 512
TRACE_MAX_ROWS = 200_000
TRACE_MAX_BYTES = 128 * 1024 * 1024
CELL_SUMMARY_CAPACITY = 64
CELL_SUMMARY_SCOPE = 'candidate_touched_unique_keys'
SCHEMA = 'tmr-dynamic-order-v1'
AUDIT_SCHEMA = 'tmr-dynamic-order-audit-v1'
ADMISSION_SCHEMA = 'tmr-dynamic-order-admission-v1'
SOURCE_PERMISSION_SCHEMA = 'tmr-dynamic-order-source-permission-v1'
TRACE_TERMINAL_SCHEMA = 'tmr-dynamic-order-trace-terminal-v1'
TRACE_TERMINAL_SUFFIX = '.terminal.json'
TRACE_TERMINAL_MAX_BYTES = 1024

REJECT_REASONS = (
    'disabled', 'source_not_permitted', 'missing_occurrence', 'missing_frame',
    'invalid_camera_source', 'invalid_pair_source', 'invalid_identity',
    'invalid_evidence', 'camera_pair_mismatch', 'source_not_advanced',
    'duplicate_evidence',
    'receive_not_advanced', 'pair_not_advanced', 'camera_not_advanced',
    'receive_in_future',
    'pending_expired', 'active_expired', 'wrong_active', 'no_active',
    'stop_gate', 'commit_map_rejected', 'commit_error', 'other',
    'not_accepted', 'split_not_train', 'test_not_train',
    'heldout_not_train', 'history_not_train', 'source_unknown',
    'source_future', 'source_unclassified', 'source_not_admitted',
    'source_identity_invalid', 'source_identity_mismatch',
    'source_run_mismatch', 'source_hash_mismatch', 'admission_not_permitted',
    CLOCK_UNBOUND, FUTURE, NO_CONFIRMED_CELLS, PUBLISH_LATE, OUT_OF_ORDER, STALE,
)
AUDIT_COUNTERS = (
    'candidate_calls', 'candidate_empty', 'candidate_nonempty', 'accepted',
    'rejected', 'gate_attempts', 'gate_pass', 'gate_reject',
    'trace_rows', 'trace_bytes', 'trace_incomplete', 'trace_error',
    'trace_terminal_marker_written', 'trace_terminal_marker_bytes',
    'cell_summary_total_conflicts',
    'record_cost_ns_total', 'record_cost_ns_max', 'file_write_ns_total',
)


@dataclass(frozen=True)
class SourcePermission:
    """Immutable record-level source permission derived from real fields.

    The fields mirror ``ros_bridge.BagRecordProvenanceReader._as_provenance``
    (``scope='bag_record'``) and the already-existing classification status.
    ``digest`` binds the exact provenance identity into every offered and
    committed observation.
    """

    scope: str
    input_id: str
    bag_run_id: str
    bag_sha256: str
    bag_record_index: int
    bag_progress_sec: float
    publication_time: float
    status: str
    digest: str

    def as_record(self):
        return {
            'schema': SOURCE_PERMISSION_SCHEMA,
            'scope': self.scope,
            'input_id': self.input_id,
            'bag_run_id': self.bag_run_id,
            'bag_sha256': self.bag_sha256,
            'bag_record_index': self.bag_record_index,
            'bag_progress_sec': self.bag_progress_sec,
            'publication_time': self.publication_time,
            'status': self.status,
            'digest': self.digest,
        }


@dataclass(frozen=True)
class FrameAdmission:
    """Frozen result of the train-split and source-permission admission gate."""

    allowed: bool
    reason: str | None
    accept_event: str | None
    split: str | None
    frame_occurrence: str | None
    frame_uid: str | None
    camera_source_ts: float | None
    pair_source_ts: float | None
    permission: SourcePermission | None

    def as_record(self):
        return {
            'schema': ADMISSION_SCHEMA,
            'allowed': self.allowed,
            'reason': self.reason,
            'accept_event': self.accept_event,
            'split': self.split,
            'frame_occurrence': self.frame_occurrence,
            'frame_uid': self.frame_uid,
            'camera_source_ts': self.camera_source_ts,
            'pair_source_ts': self.pair_source_ts,
            'source_permission': (None if self.permission is None
                                  else self.permission.as_record()),
        }


@dataclass(frozen=True)
class DynamicObservation:
    """One admitted frame/cloud association; contains no image or tensor."""

    token: str
    frame_occurrence: str
    frame_uid: str
    camera_source_ts: float
    cloud_source_ts: float
    recv_mono_ns: int
    pair_source_ts: float
    evidence_id: str
    stream_id: str
    clock_domain: str
    source_permission: str
    permission_digest: str
    offered_mono_ns: int

    def as_record(self):
        return {
            'token': self.token,
            'frame_occurrence': self.frame_occurrence,
            'frame_uid': self.frame_uid,
            'camera_source_ts': self.camera_source_ts,
            'cloud_source_ts': self.cloud_source_ts,
            'recv_mono_ns': self.recv_mono_ns,
            'pair_source_ts': self.pair_source_ts,
            'evidence_id': self.evidence_id,
            'stream_id': self.stream_id,
            'clock_domain': self.clock_domain,
            'source_permission': self.source_permission,
            'permission_digest': self.permission_digest,
            'offered_mono_ns': self.offered_mono_ns,
        }


def _deny_admission(reason, *, accept_event=None, split=None):
    return FrameAdmission(
        allowed=False, reason=str(reason), accept_event=accept_event,
        split=split, frame_occurrence=None, frame_uid=None,
        camera_source_ts=None, pair_source_ts=None, permission=None)


def _finite_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _nonempty_text(value, limit):
    return isinstance(value, str) and bool(value) and len(value) <= int(limit)


def _permission_digest(record):
    payload = {
        'scope': record['scope'],
        'input_id': record['input_id'],
        'bag_run_id': record['bag_run_id'],
        'bag_sha256': record['bag_sha256'],
        'bag_record_index': record['bag_record_index'],
        'bag_progress_sec': record['bag_progress_sec'],
        'publication_time': record['publication_time'],
        'status': record['status'],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':'),
                     allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def source_permission_from_lidar_provenance(
        lidar_input_provenance, source_classification, *,
        expected_bag_run_id=None, expected_bag_sha256=None):
    """Map the real auxiliary-cloud fields to an immutable permission token.

    ``lidar_input_provenance`` is the value copied from
    ``CameraProvider._ingest_loop`` / ``get_lidar_provenance``.  It is the
    record-level dict produced by ``BagRecordProvenanceReader._as_provenance``:
    ``scope='bag_record'`` plus the bag run/hash/record/progress/publication
    identity.  ``source_classification`` is the existing status row (for
    example ``BoundaryLedger.classify('cloud', {'input_provenance': ...})``);
    only an exact ``admitted`` row is accepted.  This prototype validates and
    binds those fields but does not claim that production already calls it.
    """
    if not isinstance(source_classification, dict):
        return None, 'source_unclassified'
    status = source_classification.get('status')
    if status == 'unknown':
        return None, 'source_unknown'
    if status == 'future':
        return None, 'source_future'
    if status != 'admitted':
        return None, 'source_not_admitted'
    if not isinstance(lidar_input_provenance, dict):
        return None, 'source_unknown'
    scope = lidar_input_provenance.get('scope')
    input_id = lidar_input_provenance.get('input_id')
    bag_run_id = lidar_input_provenance.get('bag_run_id')
    bag_sha256 = lidar_input_provenance.get('bag_sha256')
    bag_record_index = lidar_input_provenance.get('bag_record_index')
    progress = lidar_input_provenance.get('bag_progress_sec')
    publication = lidar_input_provenance.get('publication_time')
    components = lidar_input_provenance.get('components')
    if scope != 'bag_record':
        return None, 'source_unknown'
    if (not _nonempty_text(input_id, 512)
            or not _nonempty_text(bag_run_id, 256)
            or not _nonempty_text(bag_sha256, 256)
            or not isinstance(bag_record_index, int)
            or isinstance(bag_record_index, bool) or bag_record_index < 0
            or not _finite_number(progress) or float(progress) < 0.0
            or not _finite_number(publication) or float(publication) < 0.0
            or not isinstance(components, list)):
        return None, 'source_identity_invalid'
    if source_classification.get('input_id') != input_id:
        return None, 'source_identity_mismatch'
    classified_index = source_classification.get('bag_record_index')
    if (classified_index is not None
            and (not isinstance(classified_index, int)
                 or isinstance(classified_index, bool)
                 or classified_index != bag_record_index)):
        return None, 'source_identity_mismatch'
    if source_classification.get('provenance_scope') not in (None, scope):
        return None, 'source_identity_mismatch'
    if expected_bag_run_id is not None and bag_run_id != str(expected_bag_run_id):
        return None, 'source_run_mismatch'
    if expected_bag_sha256 is not None and bag_sha256 != str(expected_bag_sha256):
        return None, 'source_hash_mismatch'
    record = {
        'scope': scope,
        'input_id': input_id,
        'bag_run_id': bag_run_id,
        'bag_sha256': bag_sha256,
        'bag_record_index': int(bag_record_index),
        'bag_progress_sec': float(progress),
        'publication_time': float(publication),
        'status': 'admitted',
    }
    return SourcePermission(digest=_permission_digest(record), **record), None


def admit_train_frame(*, frame_occurrence, frame_uid, camera_source_ts,
                      pair_source_ts, split, accepted, is_test_frame, history,
                      lidar_input_provenance, source_classification,
                      accept_event=None, expected_bag_run_id=None,
                      expected_bag_sha256=None):
    """Admission for the post-split, already-accepted train path only.

    The caller must invoke this after ``_resolve_frame_split`` and the real
    ``_append_accepted_camera`` acceptance event.  Test/held-out/history,
    unaccepted, unknown, future, or otherwise unclassified inputs fail closed.
    """
    if not accepted or accept_event != 'accept_train':
        return _deny_admission('not_accepted', accept_event=accept_event,
                               split=split)
    if split == 'heldout':
        return _deny_admission('heldout_not_train', accept_event=accept_event,
                               split=split)
    if split != 'train':
        return _deny_admission('split_not_train', accept_event=accept_event,
                               split=split)
    if bool(is_test_frame):
        return _deny_admission('test_not_train', accept_event=accept_event,
                               split=split)
    if bool(history):
        return _deny_admission('history_not_train', accept_event=accept_event,
                               split=split)
    if not _nonempty_text(frame_occurrence, 256):
        return _deny_admission('missing_occurrence', accept_event=accept_event,
                               split=split)
    if frame_uid is None or str(frame_uid) == '' or len(str(frame_uid)) > 128:
        return _deny_admission('missing_frame', accept_event=accept_event,
                               split=split)
    if (not _finite_number(camera_source_ts)
            or float(camera_source_ts) <= 0.0):
        return _deny_admission('invalid_camera_source',
                               accept_event=accept_event, split=split)
    if not _finite_number(pair_source_ts) or float(pair_source_ts) <= 0.0:
        return _deny_admission('invalid_pair_source',
                               accept_event=accept_event, split=split)
    permission, reason = source_permission_from_lidar_provenance(
        lidar_input_provenance, source_classification,
        expected_bag_run_id=expected_bag_run_id,
        expected_bag_sha256=expected_bag_sha256)
    if permission is None:
        return _deny_admission(reason, accept_event=accept_event, split=split)
    return FrameAdmission(
        allowed=True, reason=None, accept_event=accept_event, split=split,
        frame_occurrence=str(frame_occurrence), frame_uid=str(frame_uid),
        camera_source_ts=float(camera_source_ts),
        pair_source_ts=float(pair_source_ts), permission=permission)


class OrderedDynamicObservationScheduler:
    """Event-driven 1-active/1-pending FIFO with strict source advancement.

    Replaced pending evidence is discarded, not merged.  The immutable
    receive-monotonic stamp is retained, so replacement cannot renew age.
    Strictly increasing cloud-source, receive, camera-pair, and camera clocks
    make an older/reused frame ineligible without a growing seen-ID set.  In
    particular, two cloud messages with one repeated header timestamp remain
    distinct receive occurrences but only the first can advance this stream.
    """

    def __init__(self, *, enabled=False, clock_domain=None,
                 expected_stream_id=None, pair_max_dt_sec=0.1,
                 max_receive_age_ns=PUBLISH_MAX_AGE_NS):
        self.enabled = bool(enabled)
        self.clock_domain = clock_domain
        self.expected_stream_id = (None if expected_stream_id is None
                                   else str(expected_stream_id))
        if self.enabled and not self.expected_stream_id:
            raise ValueError('enabled ordered scheduler requires expected_stream_id')
        self.pair_max_dt_sec = float(pair_max_dt_sec)
        self.max_receive_age_ns = int(max_receive_age_ns)
        self.evidence_id_capacity = 4096
        self._lock = threading.RLock()
        self._active = None
        self._pending = None
        self._last_source_ts = float('-inf')
        self._last_recv_mono_ns = -1
        self._last_pair_source_ts = float('-inf')
        self._last_camera_source_ts = float('-inf')
        # Bounded per-stream identity guard. Exact immutable repeats are also
        # stopped by monotonic watermarks after this cache evicts them.
        self._evidence_ids = OrderedDict()
        self._seq = 0
        self._counters = {
            'offered': 0, 'accepted': 0, 'rejected': 0,
            'pending_replaced': 0, 'claimed': 0, 'completed': 0,
            'expired': 0, 'cancelled': 0, 'identity_evictions': 0,
            'commit_attempts': 0, 'committed': 0,
            'commit_rejected': 0, 'commit_errors': 0,
        }
        self._reasons = {name: 0 for name in REJECT_REASONS}

    def _reject(self, reason, **details):
        self._counters['rejected'] += 1
        if reason in self._reasons:
            self._reasons[reason] += 1
        else:
            self._reasons['other'] += 1
        return {'accepted': False, 'reason': reason, **details}

    def offer(self, *, admission, evidence, now_mono_ns=None):
        """Offer a newly paired observation with a real admission token.

        A bare boolean, a test/held-out/history frame, or an unknown/future
        source cannot be represented as ``FrameAdmission(allowed=True)``.
        """
        if not self.enabled:
            return {'accepted': False, 'reason': 'disabled'}
        now = int(time.monotonic_ns() if now_mono_ns is None else now_mono_ns)
        with self._lock:
            self._counters['offered'] += 1
            if (not isinstance(admission, FrameAdmission)
                    or not admission.allowed
                    or admission.permission is None
                    or admission.permission.status != 'admitted'):
                return self._reject(
                    'source_not_permitted',
                    admission_reason=(None if not isinstance(admission, FrameAdmission)
                                      else admission.reason))
            frame_occurrence = admission.frame_occurrence
            frame_uid = admission.frame_uid
            camera_source_ts = admission.camera_source_ts
            pair_source_ts = admission.pair_source_ts
            if not isinstance(frame_occurrence, str) or not frame_occurrence:
                return self._reject('missing_occurrence')
            if frame_uid is None or str(frame_uid) == '':
                return self._reject('missing_frame')
            if (len(frame_occurrence) > 256 or len(str(frame_uid)) > 128
                    or not isinstance(evidence, dict)
                    or len(str(evidence.get('evidence_id', ''))) > 256
                    or len(str(evidence.get('stream_id', ''))) > 256
                    or len(str(evidence.get('clock_domain', ''))) > 128):
                return self._reject('invalid_identity')
            if (isinstance(camera_source_ts, bool)
                    or not isinstance(camera_source_ts, (int, float))
                    or not math.isfinite(float(camera_source_ts))
                    or float(camera_source_ts) <= 0.0):
                return self._reject('invalid_camera_source')
            if (isinstance(pair_source_ts, bool)
                    or not isinstance(pair_source_ts, (int, float))
                    or not math.isfinite(float(pair_source_ts))
                    or float(pair_source_ts) <= 0.0):
                return self._reject('invalid_pair_source')
            reason = validate_evidence(
                evidence, self.clock_domain,
                expected_stream_id=self.expected_stream_id,
                pair_max_dt_sec=self.pair_max_dt_sec)
            if reason is not None:
                return self._reject('invalid_evidence', evidence_reason=reason)
            evidence_id = str(evidence['evidence_id'])
            if evidence_id in self._evidence_ids:
                return self._reject('duplicate_evidence')
            source_ts = float(evidence['source_ts'])
            recv_ns = int(evidence['recv_mono_ns'])
            pair_ts = float(evidence['pair_source_ts'])
            if float(pair_source_ts) != pair_ts:
                return self._reject('camera_pair_mismatch')
            if recv_ns > now:
                return self._reject('receive_in_future')
            if source_ts <= self._last_source_ts:
                return self._reject('source_not_advanced')
            if recv_ns <= self._last_recv_mono_ns:
                return self._reject('receive_not_advanced')
            if pair_ts <= self._last_pair_source_ts:
                return self._reject('pair_not_advanced')
            if float(camera_source_ts) <= self._last_camera_source_ts:
                return self._reject('camera_not_advanced')

            self._seq += 1
            item = DynamicObservation(
                token='dynamic:%d' % self._seq,
                frame_occurrence=str(frame_occurrence), frame_uid=str(frame_uid),
                camera_source_ts=float(camera_source_ts),
                cloud_source_ts=source_ts, recv_mono_ns=recv_ns,
                pair_source_ts=pair_ts,
                evidence_id=evidence_id,
                stream_id=str(evidence['stream_id']),
                clock_domain=str(evidence['clock_domain']),
                source_permission=admission.permission.status,
                permission_digest=admission.permission.digest,
                offered_mono_ns=now)
            # Advance on accepted offer, including an item that is subsequently
            # replaced while pending.  Re-offering that evidence can never
            # resurrect it or renew its receive age.
            self._last_source_ts = source_ts
            self._last_recv_mono_ns = recv_ns
            self._last_pair_source_ts = pair_ts
            self._last_camera_source_ts = float(camera_source_ts)
            self._evidence_ids[evidence_id] = None
            if len(self._evidence_ids) > self.evidence_id_capacity:
                self._evidence_ids.popitem(last=False)
                self._counters['identity_evictions'] += 1
            self._counters['accepted'] += 1
            replaced = self._pending is not None
            if replaced:
                self._counters['pending_replaced'] += 1
            self._pending = item
            return {'accepted': True, 'reason': None, 'token': item.token,
                    'pending_replaced': replaced}

    def claim_next(self, *, now_mono_ns=None):
        """Move pending to active once, rejecting evidence beyond 0.1 s."""
        now = int(time.monotonic_ns() if now_mono_ns is None else now_mono_ns)
        with self._lock:
            if not self.enabled or self._active is not None or self._pending is None:
                return None
            age = now - self._pending.recv_mono_ns
            if age < 0 or age > self.max_receive_age_ns:
                self._pending = None
                self._counters['expired'] += 1
                self._reject('pending_expired', age_ns=age)
                return None
            self._active = self._pending
            self._pending = None
            self._counters['claimed'] += 1
            return self._active

    def active_is_fresh(self, item, *, now_mono_ns=None):
        """Recheck the immutable cloud receive age without mutating state."""
        now = int(time.monotonic_ns() if now_mono_ns is None else now_mono_ns)
        with self._lock:
            if self._active is None or item is None or item.token != self._active.token:
                return False, 'wrong_active', None
            age = now - self._active.recv_mono_ns
            if age < 0 or age > self.max_receive_age_ns:
                return False, 'active_expired', age
            return True, None, age

    def complete(self, item, *, now_mono_ns=None, accepted=True):
        """Atomically validate token+freshness and clear the active slot."""
        now = int(time.monotonic_ns() if now_mono_ns is None else now_mono_ns)
        with self._lock:
            if (self._active is None or item is None
                    or item.token != self._active.token):
                self._reject('wrong_active')
                return {'completed': False, 'reason': 'wrong_active',
                        'age_ns': None}
            age = now - self._active.recv_mono_ns
            if age < 0 or age > self.max_receive_age_ns:
                self._active = None
                self._counters['expired'] += 1
                self._reject('active_expired', age_ns=age)
                return {'completed': False, 'reason': 'active_expired',
                        'age_ns': age}
            self._active = None
            self._counters['completed'] += 1
            return {'completed': True, 'reason': None, 'accepted': bool(accepted),
                    'age_ns': age}

    def cancel_active(self, item, *, reason='stop_gate'):
        with self._lock:
            if self._active is None or item is None or item.token != self._active.token:
                return self._reject('wrong_active')
            self._active = None
            self._counters['cancelled'] += 1
            if reason in self._reasons:
                self._reasons[reason] += 1
            return {'cancelled': True, 'reason': reason}

    def snapshot(self):
        with self._lock:
            return {
                'schema': SCHEMA, 'enabled': self.enabled,
                'pending_capacity': PENDING_CAPACITY,
                'evidence_id_capacity_per_stream': self.evidence_id_capacity,
                'evidence_id_cache_size': len(self._evidence_ids),
                'active': None if self._active is None else self._active.as_record(),
                'pending': None if self._pending is None else self._pending.as_record(),
                'last_source_ts': self._last_source_ts,
                'last_recv_mono_ns': self._last_recv_mono_ns,
                'last_pair_source_ts': self._last_pair_source_ts,
                'last_camera_source_ts': self._last_camera_source_ts,
                'counters': dict(self._counters), 'reasons': dict(self._reasons),
            }


def commit_admitted_observation(
        scheduler, *, item, admission, evidence, voxel_map, points, gate,
        now_mono_ns=None, stop_gate_kind='dynamic_order_commit'):
    """The only new map-writing helper: validate, then map write under StopGate.

    This does not change ``DynamicVoxelMap.update``.  It protects the new
    ordered path only; D2 must still prevent the legacy random dynamic path
    from writing a second time.  Direct callers of the generic map API remain
    outside this prototype's boundary and are not claimed to be protected.
    """
    if not isinstance(scheduler, OrderedDynamicObservationScheduler):
        raise TypeError('commit helper requires OrderedDynamicObservationScheduler')
    if gate is None:
        raise ValueError('controlled commit requires an existing StopGate')
    now = int(time.monotonic_ns() if now_mono_ns is None else now_mono_ns)
    with scheduler._lock:
        scheduler._counters['commit_attempts'] += 1
        if (not isinstance(admission, FrameAdmission)
                or not admission.allowed
                or admission.permission is None
                or admission.permission.status != 'admitted'):
            scheduler._reject(
                'source_not_permitted',
                admission_reason=(None if not isinstance(admission, FrameAdmission)
                                  else admission.reason))
            return {'committed': False, 'reason': 'source_not_permitted',
                    'age_ns': None}
        if scheduler._active is None or item is None:
            scheduler._reject('no_active')
            return {'committed': False, 'reason': 'no_active', 'age_ns': None}
        if item.token != scheduler._active.token:
            scheduler._reject('wrong_active')
            return {'committed': False, 'reason': 'wrong_active',
                    'age_ns': None}
        if (item.permission_digest != admission.permission.digest
                or item.frame_occurrence != admission.frame_occurrence
                or item.frame_uid != admission.frame_uid
                or item.camera_source_ts != admission.camera_source_ts
                or item.pair_source_ts != admission.pair_source_ts):
            scheduler._reject('admission_not_permitted')
            return {'committed': False, 'reason': 'admission_not_permitted',
                    'age_ns': None}
        reason = validate_evidence(
            evidence, scheduler.clock_domain,
            expected_stream_id=scheduler.expected_stream_id,
            pair_max_dt_sec=scheduler.pair_max_dt_sec)
        if reason is not None:
            scheduler._reject('invalid_evidence', evidence_reason=reason)
            return {'committed': False, 'reason': 'invalid_evidence',
                    'age_ns': None}
        try:
            evidence_source = float(evidence['source_ts'])
            evidence_recv = int(evidence['recv_mono_ns'])
            evidence_pair = float(evidence['pair_source_ts'])
            evidence_id = str(evidence['evidence_id'])
        except (KeyError, TypeError, ValueError):
            scheduler._reject('invalid_evidence')
            return {'committed': False, 'reason': 'invalid_evidence',
                    'age_ns': None}
        if (evidence_id != item.evidence_id
                or evidence_source != item.cloud_source_ts
                or evidence_recv != item.recv_mono_ns
                or evidence_pair != item.pair_source_ts):
            scheduler._reject('invalid_identity')
            return {'committed': False, 'reason': 'invalid_identity',
                    'age_ns': None}
        age = now - scheduler._active.recv_mono_ns
        if age < 0 or age > scheduler.max_receive_age_ns:
            scheduler._active = None
            scheduler._counters['expired'] += 1
            scheduler._reject('active_expired', age_ns=age)
            return {'committed': False, 'reason': 'active_expired',
                    'age_ns': age}

        def _write():
            # Real production map; no copied algorithm and no API change.
            return voxel_map.update(points, item.cloud_source_ts,
                                    evidence=evidence)

        try:
            admitted, result = run_guarded(
                gate, stop_gate_kind, _write, allow_unbound=False,
                evidence='dynamic_order_commit')
        except BaseException as exc:
            scheduler._active = None
            scheduler._counters['commit_errors'] += 1
            scheduler._reject('commit_error', error=repr(exc)[:200])
            return {'committed': False, 'reason': 'commit_error',
                    'age_ns': age, 'error': repr(exc)[:200]}
        if not admitted:
            scheduler._active = None
            scheduler._counters['cancelled'] += 1
            scheduler._reasons['stop_gate'] += 1
            return {'committed': False, 'reason': 'stop_gate', 'age_ns': age}
        if result is not True:
            scheduler._active = None
            scheduler._counters['commit_rejected'] += 1
            scheduler._reject('commit_map_rejected')
            return {'committed': False, 'reason': 'commit_map_rejected',
                    'age_ns': age}
        scheduler._active = None
        scheduler._counters['completed'] += 1
        scheduler._counters['committed'] += 1
        return {'committed': True, 'reason': None, 'age_ns': age,
                'map_result': result}


def summarize_touched_cells(voxel_map, points, *,
                            max_cells=CELL_SUMMARY_CAPACITY,
                            window_reference_ts=None):
    """Bounded current-state summaries for cells touched by one candidate call.

    ``hits_in_window`` is computed from the explicit window reference (or the
    map's current ``latest_observation_ts``), never from the untrimmed list
    length.  This keeps a quiet interval from being reported as fresh hits.
    ``cell_summary_scope`` is candidate-touched unique keys, not all confirmed
    cells.
    """
    import numpy as np

    arr = np.asarray(points, dtype=np.float32)
    if arr.size == 0:
        return [], 0, False
    keys = np.unique(np.floor(arr / float(voxel_map.voxel_size)).astype(np.int64), axis=0)
    total = int(len(keys))
    window_sec = float(getattr(voxel_map, 'observation_window_sec', 0.5))
    if window_reference_ts is None:
        reference = float(getattr(voxel_map, 'latest_observation_ts', float('-inf')))
    else:
        reference = float(window_reference_ts)
    if math.isfinite(reference):
        window_start = reference - window_sec
    else:
        window_start = None
    rows = []
    for key_arr in keys[:int(max_cells)]:
        key = tuple(int(v) for v in key_arr)
        cell = voxel_map.cells.get(key)
        if cell is None:
            continue
        times = [float(ts) for ts in cell.get('observation_ts', ())]
        first = min(times) if times else None
        last = max(times) if times else None
        if window_start is None:
            hits_in_window = 0
        else:
            hits_in_window = sum(
                1 for ts in times
                if ts >= window_start and ts <= reference)
        rows.append({
            'cell_key': list(key),
            'hits_total': int(cell.get('hits', 0)),
            'hits_in_window': int(hits_in_window),
            'first_source_ts': first,
            'last_source_ts': last,
            'span_sec': None if first is None or last is None else last - first,
            'window_reference_ts': (None if not math.isfinite(reference)
                                    else reference),
            'window_start_ts': window_start,
            'cell_summary_scope': CELL_SUMMARY_SCOPE,
        })
    return rows, total, total > int(max_cells)


def trace_terminal_path(path):
    path = Path(path)
    return path.with_name(path.name + TRACE_TERMINAL_SUFFIX)


_TERMINAL_COUNT_FIELDS = (
    'trace_rows', 'trace_bytes', 'trace_max_rows', 'trace_max_bytes')


def _is_nonneg_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_optional_text(value):
    return value is None or isinstance(value, str)


def _path_digest(path):
    return hashlib.sha256(str(path).encode('utf-8')).hexdigest()


def _terminal_bytes(payload):
    return (json.dumps(payload, sort_keys=True, separators=(',', ':'),
                       allow_nan=False, ensure_ascii=False) + '\n').encode('utf-8')


def _fit_terminal_error(payload):
    """Shrink only trace_error until the UTF-8 marker fits the fixed budget."""
    data = _terminal_bytes(payload)
    if len(data) <= TRACE_TERMINAL_MAX_BYTES:
        return data
    error = payload.get('trace_error')
    if not isinstance(error, str) or not error:
        return data
    payload['trace_error'] = None
    if len(_terminal_bytes(payload)) > TRACE_TERMINAL_MAX_BYTES:
        return data
    low, high = 0, len(error)
    while low < high:
        mid = (low + high + 1) // 2
        payload['trace_error'] = error[:mid] or None
        if len(_terminal_bytes(payload)) <= TRACE_TERMINAL_MAX_BYTES:
            low = mid
        else:
            high = mid - 1
    payload['trace_error'] = error[:low] or 'truncated_marker_error'
    data = _terminal_bytes(payload)
    if len(data) > TRACE_TERMINAL_MAX_BYTES:
        payload['trace_error'] = None
        data = _terminal_bytes(payload)
    return data


def _terminal_view(terminal, payload, complete, reason):
    view = dict(payload)
    view['terminal_path'] = str(terminal)
    view['complete'] = bool(complete)
    view['reason'] = reason
    return view


def read_trace_terminal(path):
    """Read-only consumer view; only a real bool true may mean complete.

    Missing, malformed, non-boolean, inconsistent-count, or contradictory
    markers (complete=true together with trace_error/stop/stopped) are
    incomplete.  A valid marker written by ``DynamicOrderAudit`` remains
    readable.
    """
    terminal = trace_terminal_path(path)
    try:
        payload = json.loads(terminal.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {
            'schema': TRACE_TERMINAL_SCHEMA, 'terminal_path': str(terminal),
            'complete': False, 'reason': 'missing_or_invalid_terminal_marker',
        }
    if not isinstance(payload, dict) or payload.get('schema') != TRACE_TERMINAL_SCHEMA:
        return {
            'schema': TRACE_TERMINAL_SCHEMA, 'terminal_path': str(terminal),
            'complete': False, 'reason': 'invalid_terminal_marker',
        }
    required_fields = (
        'trace_complete', 'trace_stopped', 'trace_stop_reason', 'trace_error',
        'marker_budget_bytes',
    ) + _TERMINAL_COUNT_FIELDS
    fields_present = all(field in payload for field in required_fields)
    complete_value = payload.get('trace_complete')
    counts_ok = all(_is_nonneg_int(payload.get(field))
                    for field in _TERMINAL_COUNT_FIELDS)
    budget = payload.get('marker_budget_bytes')
    budget_ok = (isinstance(budget, int) and not isinstance(budget, bool)
                 and 0 < budget <= TRACE_TERMINAL_MAX_BYTES)
    # Bounded path identity is optional metadata; validate it when present.
    digests_ok = all(
        field not in payload
        or (isinstance(payload[field], str) and len(payload[field]) == 64
            and all(ch in '0123456789abcdef' for ch in payload[field]))
        for field in ('trace_path_sha256', 'terminal_path_sha256'))
    semantics_ok = (
        isinstance(payload.get('trace_stopped'), bool)
        and _is_optional_text(payload.get('trace_stop_reason'))
        and _is_optional_text(payload.get('trace_error'))
        and isinstance(complete_value, bool))
    if not (fields_present and counts_ok and budget_ok and digests_ok
            and semantics_ok):
        return _terminal_view(terminal, payload, False,
                              'invalid_terminal_marker')
    if (payload['trace_rows'] > payload['trace_max_rows']
            or payload['trace_bytes'] > payload['trace_max_bytes']):
        return _terminal_view(terminal, payload, False,
                              'invalid_terminal_marker')
    stop_reason = payload.get('trace_stop_reason')
    error = payload.get('trace_error')
    if complete_value is True:
        if payload['trace_stopped'] or stop_reason is not None or error is not None:
            return _terminal_view(terminal, payload, False,
                                  'invalid_terminal_marker')
        return _terminal_view(terminal, payload, True, None)
    return _terminal_view(terminal, payload, False,
                          stop_reason or error or 'incomplete')


class DynamicOrderAudit:
    """Fixed-counter + 512-row tail + budgeted JSONL trace; disabled by default.

    The trace path is created exclusively (``xb``): an existing file is never
    overwritten.  ``trace_rows``/``trace_bytes`` therefore describe exactly the
    new file and keep the frozen 200,000-row / 128 MiB per-run bounds.  A small
    terminal sidecar (``<name>.terminal.json``, at most 1 KiB of UTF-8 bytes,
    outside those two JSONL counters) holds bounded path digests plus the
    complete/stopped/error counts, so long paths and error text cannot exceed
    the declared budget.  A missing or semantically invalid marker means
    incomplete.
    """

    def __init__(self, path=None, *, enabled=False, max_rows=TRACE_MAX_ROWS,
                 max_bytes=TRACE_MAX_BYTES, tail_capacity=TAIL_CAPACITY):
        self.enabled = bool(enabled)
        self.path = None if path is None else Path(path)
        self.max_rows = min(TRACE_MAX_ROWS, max(0, int(max_rows)))
        self.max_bytes = min(TRACE_MAX_BYTES, max(0, int(max_bytes)))
        self._tail = deque(maxlen=min(TAIL_CAPACITY, max(0, int(tail_capacity))))
        self._lock = threading.Lock()
        self._counters = {name: 0 for name in AUDIT_COUNTERS}
        self._reasons = {name: 0 for name in REJECT_REASONS}
        self._trace_stopped = False
        self._trace_stop_reason = None
        self._trace_error = None
        self._terminal_path = (None if self.path is None
                               else trace_terminal_path(self.path))
        self._terminal_written = False
        self._stream = None
        if self.enabled and self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # Exclusive creation: never append to or overwrite a prior trace.
            self._stream = self.path.open('xb')

    @staticmethod
    def _cell_rows(rows):
        raw_rows = list(rows or ())
        source_total = len(raw_rows)
        clean = []
        for row in raw_rows[:CELL_SUMMARY_CAPACITY]:
            clean.append({
                'cell_key': [int(x) for x in row.get('cell_key', ())[:3]],
                'hits_total': int(row.get('hits_total', 0)),
                'hits_in_window': int(row.get('hits_in_window', 0)),
                'first_source_ts': row.get('first_source_ts'),
                'last_source_ts': row.get('last_source_ts'),
                'span_sec': row.get('span_sec'),
                'window_reference_ts': row.get('window_reference_ts'),
                'window_start_ts': row.get('window_start_ts'),
                'cell_summary_scope': row.get('cell_summary_scope',
                                              CELL_SUMMARY_SCOPE),
            })
        return clean, source_total, source_total > CELL_SUMMARY_CAPACITY

    def _stop_trace(self, reason):
        self._trace_stopped = True
        if self._trace_stop_reason is None:
            self._trace_stop_reason = str(reason)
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

    def record(self, *, observation, candidate_points, decision, reason=None,
               decision_mono_ns=None, cell_summaries=(), cell_summary_total=None,
               cell_summaries_truncated=False, gate_reason=None,
               gate_mono_ns=None, publish_mono_ns=None, publish_age_sec=None,
               source_age_sec=None):
        if not self.enabled:
            return False
        started = time.perf_counter_ns()
        n_points = int(len(candidate_points))
        cell_rows, source_cell_count, source_cell_truncated = self._cell_rows(
            cell_summaries)
        declared_total = None
        total_parse_error = False
        if cell_summary_total is not None:
            if (isinstance(cell_summary_total, bool)
                    or not isinstance(cell_summary_total, (int, float))
                    or not math.isfinite(float(cell_summary_total))
                    or int(cell_summary_total) < 0):
                total_parse_error = True
            else:
                declared_total = int(cell_summary_total)
        total_conflict = bool(
            total_parse_error
            or (declared_total is not None and declared_total < source_cell_count))
        total_cell_count = (source_cell_count
                            if declared_total is None or total_conflict
                            else declared_total)
        truncated = bool(
            source_cell_truncated or cell_summaries_truncated
            or total_cell_count > CELL_SUMMARY_CAPACITY or total_conflict
            or (declared_total is not None
                and declared_total > source_cell_count))
        safe_reason = (reason if reason in self._reasons else
                       ('other' if reason else None))
        row = {
            'schema': AUDIT_SCHEMA,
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
            'candidate_points': n_points,
            'decision': str(decision),
            'reason': safe_reason,
            'decision_mono_ns': (None if decision_mono_ns is None
                                 else int(decision_mono_ns)),
            'cell_summaries': cell_rows,
            'cell_summary_scope': CELL_SUMMARY_SCOPE,
            'cell_summary_capacity': CELL_SUMMARY_CAPACITY,
            'cell_summary_source_count': source_cell_count,
            'cell_summary_total': total_cell_count,
            'cell_summary_total_declared': declared_total,
            'cell_summary_total_conflict': total_conflict,
            'cell_summaries_incomplete': bool(total_conflict or truncated),
            'cell_summaries_truncated': truncated,
            'gate_reason': (gate_reason if gate_reason in self._reasons else
                            ('other' if gate_reason else None)),
            'gate_mono_ns': None if gate_mono_ns is None else int(gate_mono_ns),
            'publish_mono_ns': None if publish_mono_ns is None else int(publish_mono_ns),
            'publish_age_sec': publish_age_sec,
            'source_age_sec': source_age_sec,
        }
        line = (json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False)
                + '\n').encode('utf-8')
        file_ns = 0
        with self._lock:
            self._counters['candidate_calls'] += 1
            self._counters['candidate_empty'] += int(n_points == 0)
            self._counters['candidate_nonempty'] += int(n_points > 0)
            self._counters['accepted'] += int(str(decision) == 'accept')
            self._counters['rejected'] += int(str(decision) != 'accept')
            self._counters['gate_attempts'] += int(gate_mono_ns is not None)
            self._counters['gate_pass'] += int(gate_mono_ns is not None and not gate_reason)
            self._counters['gate_reject'] += int(gate_mono_ns is not None and bool(gate_reason))
            self._counters['cell_summary_total_conflicts'] += int(total_conflict)
            if safe_reason:
                self._reasons[safe_reason] += 1
            safe_gate_reason = row['gate_reason']
            if safe_gate_reason:
                self._reasons[safe_gate_reason] += 1
            self._tail.append(row)
            if self._stream is not None and not self._trace_stopped:
                would_exceed = (self._counters['trace_rows'] + 1 > self.max_rows
                                or self._counters['trace_bytes'] + len(line) > self.max_bytes)
                if would_exceed:
                    reason_name = ('budget_rows'
                                   if self._counters['trace_rows'] + 1 > self.max_rows
                                   else 'budget_bytes')
                    self._stop_trace(reason_name)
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
                        if (self._counters['trace_rows'] >= self.max_rows
                                or self._counters['trace_bytes'] >= self.max_bytes):
                            reason_name = ('budget_rows'
                                           if self._counters['trace_rows'] >= self.max_rows
                                           else 'budget_bytes')
                            self._stop_trace(reason_name)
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
            # Bounded path identity instead of unbounded absolute path text.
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
            # Pathological fallback for a non-error field; still incomplete.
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
                'schema': AUDIT_SCHEMA, 'enabled': self.enabled,
                'tail_capacity': self._tail.maxlen,
                'cell_summary_capacity_per_occurrence': CELL_SUMMARY_CAPACITY,
                'cell_summary_scope': CELL_SUMMARY_SCOPE,
                'trace_path': None if self.path is None else str(self.path),
                'trace_terminal_path': (None if self._terminal_path is None
                                        else str(self._terminal_path)),
                'trace_terminal_written': self._terminal_written,
                'trace_max_rows': self.max_rows, 'trace_max_bytes': self.max_bytes,
                'trace_stopped': self._trace_stopped,
                'trace_stop_reason': self._trace_stop_reason,
                'trace_error': self._trace_error,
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
