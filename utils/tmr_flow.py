"""Opt-in R4 disk event ledger and fail-closed local-service assessment.

Occurrence means one received message, independent of image MD5. Event IDs are
run-local and globally ordered under the same lock. Source/bag/ROS time are
metadata only; all durations use this host's monotonic_ns clock.
"""
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import sqlite3
import threading
import time
import uuid

import numpy as np
import subprocess

SCHEMA = 'tmr-r4-flow-v1'
THRESHOLDS = 'planner-12.8.24.10-v1'
NS = 10**9

_NVML_MODULE = None
_NVML_HANDLE = None
_NVML_STATUS = None  # None = uninitialized, 'ok', 'unavailable'


def _nvml_whole_card_sample():
    """Whole-card used/total bytes via NVML, GPU index 0.

    Index 0 is the same card the legacy ``nvidia-smi`` query returned first, so
    the sampled quantity and units are unchanged.  NVML is initialized once; an
    import/init failure permanently disables this path so the caller falls back
    to the legacy subprocess exactly as before.  A transient query failure also
    returns ``(None, None, 0)`` so the caller can use the same fallback.

    GS-S4: the third return value is the measured duration of the actual
    ``nvmlDeviceGetMemoryInfo`` call only.  One-time import/``nvmlInit``/handle
    resolution and the ``nvidia-smi`` fallback are deliberately excluded.
    """
    global _NVML_MODULE, _NVML_HANDLE, _NVML_STATUS
    if _NVML_STATUS == 'unavailable':
        return None, None, 0
    if _NVML_MODULE is None:
        try:
            import pynvml as _pynvml
            _pynvml.nvmlInit()
            _NVML_MODULE = _pynvml
            _NVML_HANDLE = _pynvml.nvmlDeviceGetHandleByIndex(0)
            _NVML_STATUS = 'ok'
        except Exception:
            _NVML_STATUS = 'unavailable'
            return None, None, 0
    _t_query0 = time.perf_counter_ns()
    try:
        info = _NVML_MODULE.nvmlDeviceGetMemoryInfo(_NVML_HANDLE)
        return int(info.used), int(info.total), time.perf_counter_ns() - _t_query0
    except Exception:
        return None, None, time.perf_counter_ns() - _t_query0


class ShutdownIncomplete(RuntimeError):
    """A producer did not quiesce inside the bounded shutdown window."""


class FlowLedgerClosed(RuntimeError):
    """Raised by callers that require a live ledger after close()."""


def occurrence(value):
    return value.get('flow_occurrence_id') if isinstance(value, dict) else getattr(value, 'flow_occurrence_id', None)


def row_occurrences(row):
    if row['stage']=='optimizer_completed' and row.get('participant_occurrence_ids'):
        # Missing participants stay missing.  A None/empty entry is not a
        # synthetic occurrence and must never share one merged identity.
        return [oid for oid in row['participant_occurrence_ids'] if oid]
    return [row['occurrence_id']] if row.get('occurrence_id') else []


def emit(flow, stage, value=None, **details):
    if flow is not None:
        return flow.event(stage, occurrence(value), **details)


class FlowLedger:
    def __init__(self, directory, clock=time.monotonic_ns, run_id=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.run_id = run_id or uuid.uuid4().hex
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(self.directory / 'events.sqlite3'), check_same_thread=False)
        # GS-S3: one INSERT+commit per event under a single RLock is the shared
        # bottleneck for both the ROS receive/admission path and the training
        # loop.  WAL keeps every event, event_id, monotonic_ns and payload
        # byte-identical and preserves crash consistency; synchronous=NORMAL
        # only drops the per-commit fsync (power-loss durability of the last
        # transactions), it does not change any counter or ordering semantics.
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=NORMAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS events (event_id INTEGER PRIMARY KEY, stage TEXT, occurrence_id TEXT, monotonic_ns INTEGER, payload TEXT)')
        if self.db.execute('SELECT count(*) FROM events').fetchone()[0]:
            raise FileExistsError('R4 requires an empty ledger')
        self.seq = self.input_seq = 0
        self.ready_ns = None
        self.common_deadline_ns = None
        self.common_target_sec = None
        self.hard_limit_ns = None
        self.release_plan = None
        self.counts = Counter()
        self.hook_ns = 0
        self.rgb_update_seq = 0
        self.last_resource_ns = 0
        self._whole_card_samples = 0
        self._whole_card_peak_bytes = None
        self._whole_card_total_bytes = None
        # GS-S4: cumulative duration of actual NVML query calls only (init and
        # nvidia-smi fallback excluded).  This is a process-local diagnostic
        # attribute; the R4 event/ledger schema is unchanged.
        self.nvml_query_ns = 0
        self.nvml_query_n = 0
        # RUN-END-A: a closed ledger is terminal.  Late events are counted and
        # dropped instead of touching a closed sqlite connection.
        self._closed = False
        self._close_result = None
        self._rejected_events = []
        self._writers_active = 0

    @property
    def closed(self):
        return self._closed

    @property
    def rejected_events(self):
        with self.lock:
            return list(self._rejected_events)

    def rejected_summary(self):
        with self.lock:
            counts = Counter(item['stage'] for item in self._rejected_events)
            return dict(count=len(self._rejected_events), by_stage=dict(counts),
                        semantics='events submitted at/after close; dropped, never inserted')

    def new_occurrence(self, topic):
        with self.lock:
            if self._closed:
                self._rejected_events.append(dict(stage='new_occurrence', topic=topic,
                                                  reason='ledger_closed'))
                return None
            self.input_seq += 1
            return '%s:%s:%d' % (self.run_id, topic, self.input_seq)

    def event(self, stage, occurrence_id=None, at_ns=None, **details):
        start = time.perf_counter_ns()
        with self.lock:
            if self._closed:
                at = self.clock() if at_ns is None else int(at_ns)
                self._rejected_events.append(dict(stage=stage, occurrence_id=occurrence_id,
                                                  monotonic_ns=at, reason='ledger_closed'))
                return dict(schema=SCHEMA, event_id=None, stage=stage,
                            occurrence_id=occurrence_id, monotonic_ns=at,
                            clock='host_monotonic_ns', dropped=True,
                            drop_reason='ledger_closed')
            self._writers_active += 1
            try:
                self.seq += 1
                at = self.clock() if at_ns is None else int(at_ns)
                row = dict(schema=SCHEMA, event_id=self.seq, stage=stage,
                           occurrence_id=occurrence_id, monotonic_ns=at,
                           clock='host_monotonic_ns', **details)
                self.db.execute('INSERT INTO events VALUES(?,?,?,?,?)',
                                (self.seq, stage, occurrence_id, at, json.dumps(row, allow_nan=False)))
                self.db.commit()
                self.counts[stage] += 1
            finally:
                self._writers_active -= 1
        self.hook_ns += time.perf_counter_ns() - start
        return row

    def ready(self, **details):
        if self.ready_ns is not None:
            raise RuntimeError('ready must be recorded once')
        self.ready_ns = self.clock()
        return self.event('ready', at_ns=self.ready_ns, **details)

    def bind_common_deadline(self, ready_ns, first_remaining_progress_sec, *,
                             target_progress_sec=140.0, rate=1.0, hard_limit_sec=150.0,
                             release_plan=None, deadline_offset_sec=None):
        """Share the R3 optimization deadline with the R4/OFF arm.

        Off has no quality probe, so its completion/resource observation must
        stop at exactly the same instant as ON: ready + (target - first released
        record)/rate, or an explicit ``deadline_offset_sec`` when the task-local
        release plan pins the budget.  The 150s wall-clock alarm is a hard
        failure guard only.
        """
        ready_ns = int(ready_ns)
        first = float(first_remaining_progress_sec)
        rate = float(rate)
        target = float(target_progress_sec)
        hard = float(hard_limit_sec)
        if not math.isfinite(first) or rate <= 0 or target <= 0 or hard <= 0:
            raise ValueError('invalid common deadline inputs')
        if deadline_offset_sec is None:
            offset = (target - first) / rate
        else:
            offset = float(deadline_offset_sec)
            if not math.isfinite(offset) or offset <= 0:
                raise ValueError('invalid explicit deadline offset')
        if hard + 1e-9 < offset:
            raise ValueError('hard limit is earlier than the common deadline')
        self.ready_ns = ready_ns
        self.common_target_sec = target
        self.common_deadline_ns = ready_ns + int(round(offset * 1e9))
        self.hard_limit_ns = ready_ns + int(round(hard * 1e9))
        self.release_plan = release_plan
        self.event('deadline_bound', common_deadline_ns=self.common_deadline_ns,
                   common_target_progress_sec=target, first_remaining_progress_sec=first,
                   hard_limit_ns=self.hard_limit_ns)

    def common_deadline_reached(self):
        return self.common_deadline_ns is not None and self.clock() >= self.common_deadline_ns

    def expired(self):
        if self.common_deadline_ns is not None:
            return self.common_deadline_reached()
        return self.ready_ns is not None and self.clock() >= self.ready_ns + 150*NS

    def gpu_completed(self, camera, model, finite_loss, effective_gradient, iteration, selection_event_id, step_result=None):
        """Called AFTER real optimizer.step, BEFORE zero_grad; never enqueue time.

        Event synchronization is deliberately charged to the instrumented load.
        No event is credited for nonfinite loss/gradient or zero effective gradient.
        """
        participants=[occurrence(camera)]
        selections=[selection_event_id]
        # Actual model method checks object identity, latest invocation, one-use
        # and the exact selection/participant context, never token text alone.
        claim=getattr(model, 'claim_optimizer_receipt', None)
        if claim is None or not claim(step_result, participants, selections, iteration):
            return emit(self, 'skip', camera, reason='missing_stale_or_mismatched_optimizer_receipt', iteration=iteration)
        import torch
        event = torch.cuda.Event()
        event.record(torch.cuda.current_stream(model.get_xyz.device))
        event.synchronize()
        light = bool(getattr(model, '_r4_light_audit', False))
        if light:
            # GS-B8-1b: the invocation/participant/selection identity and the
            # real GPU completion are recorded, but no parameter digests exist
            # and no byte-level change is claimed.
            verified=self.event('optimizer_step_verified', iteration=iteration,
                                step_token=step_result.token, audit_mode='light',
                                parameter_change_verified=False,
                                changed=None,
                                participant_occurrence_ids=participants,
                                selection_event_ids=selections,
                                completion_evidence='cuda_event_synchronize')
            if finite_loss and effective_gradient:
                self.rgb_update_seq += 1
                return emit(self, 'optimizer_completed', camera, iteration=iteration,
                            rgb_update_seq=self.rgb_update_seq, step_token=step_result.token,
                            optimizer_verification_event_id=verified['event_id'],
                            audit_mode='light', parameter_change_verified=False,
                            map_epoch=int(getattr(model, 'map_epoch',
                                                  getattr(model, '_xyz_epoch', 0))),
                            participant_occurrence_ids=[occurrence(camera)],
                            selection_event_ids=[selection_event_id],
                            completion_evidence='cuda_event_synchronize',
                            finite_loss=True, effective_gradient=True)
            return emit(self, 'skip', camera,
                        reason='nonfinite_or_no_effective_gradient',
                        iteration=iteration, step_token=step_result.token,
                        optimizer_verification_event_id=verified['event_id'],
                        audit_mode='light', parameter_change_verified=False,
                        finite_loss=bool(finite_loss),
                        effective_gradient=bool(effective_gradient))
        verified=self.event('optimizer_step_verified', iteration=iteration,
                            step_token=step_result.token, changed=step_result.changed,
                            before_digest=step_result.before_digest, after_digest=step_result.after_digest,
                            participant_occurrence_ids=participants,selection_event_ids=selections,
                            completion_evidence='cuda_event_synchronize')
        if not step_result.changed:
            # GS-B8: the common ON/OFF comparison counts finite-loss, effective-
            # gradient, GPU-completed invocations; a byte-unchanged OFF step is
            # therefore described here (it is still not credited as an update).
            return emit(self, 'skip', camera, reason='no_parameter_change', iteration=iteration,
                        step_token=step_result.token, optimizer_verification_event_id=verified['event_id'],
                        finite_loss=bool(finite_loss), effective_gradient=bool(effective_gradient))
        if finite_loss and effective_gradient:
            self.rgb_update_seq += 1
            return emit(self, 'optimizer_completed', camera, iteration=iteration,
                        rgb_update_seq=self.rgb_update_seq, step_token=step_result.token,
                        optimizer_verification_event_id=verified['event_id'],
                        map_epoch=int(getattr(model, 'map_epoch', getattr(model, '_xyz_epoch', 0))),
                        participant_occurrence_ids=[occurrence(camera)], selection_event_ids=[selection_event_id],
                        completion_evidence='cuda_event_synchronize', finite_loss=True,
                        effective_gradient=True)
        return emit(self, 'skip', camera, reason='nonfinite_or_no_effective_gradient', iteration=iteration)

    def capture(self, model):
        # Called under the actual model writer lock immediately before forward.
        with self.lock:
            captured = self.clock()
            capture_id = self.run_id + ':capture:' + str(self.seq+1)
            row = self.event('state_captured', at_ns=captured, capture_id=capture_id,
                             rgb_update_seq=self.rgb_update_seq,
                             map_epoch=int(getattr(model, 'map_epoch', getattr(model, '_xyz_epoch', 0))))
            return dict(capture_id=capture_id, capture_event_id=row['event_id'],
                        capture_monotonic_ns=captured, rgb_update_seq=row['rgb_update_seq'],
                        map_epoch=row['map_epoch'])

    def render_completed(self, capture):
        row = self.event('preview_render_completed', capture_id=capture['capture_id'])
        return dict(render_complete_event_id=row['event_id'], render_complete_monotonic_ns=row['monotonic_ns'])

    @staticmethod
    def _whole_card_sample():
        """1Hz whole-device sample; a sampled peak is a lower bound, not true peak.

        GS-S3 CPU follow-up: prefer the in-process NVML query (no subprocess on
        the training main thread).  The legacy ``nvidia-smi`` call remains the
        fallback when NVML is missing, cannot initialize, or fails a query.

        GS-S4 returns the measured NVML query duration as the fourth element;
        the fallback path reports zero because it is not an NVML query.
        """
        used, total, query_ns = _nvml_whole_card_sample()
        if used is not None and total is not None:
            return used, total, 'sampled_1hz_lower_bound', int(query_ns)
        try:
            proc = subprocess.run(
                ['nvidia-smi', '--query-gpu=memory.used,memory.total',
                 '--format=csv,noheader,nounits'],
                capture_output=True, text=True, timeout=1.0, check=False)
            if proc.returncode != 0:
                return None, None, 'unavailable: nvidia-smi rc=%s' % proc.returncode, 0
            first = next((line for line in proc.stdout.splitlines() if line.strip()), '')
            used, total = [int(part.strip()) for part in first.split(',')[:2]]
            return used * 1024 * 1024, total * 1024 * 1024, 'sampled_1hz_lower_bound', 0
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return None, None, 'unavailable: %s' % type(exc).__name__, 0

    def resource(self, model, force=False):
        if not force and self.clock()-self.last_resource_ns < NS:
            return
        import psutil
        import torch
        self.last_resource_ns = self.clock()
        whole_used, whole_total, whole_status, nvml_query_ns = self._whole_card_sample()
        self.nvml_query_ns += int(nvml_query_ns)
        if nvml_query_ns:
            self.nvml_query_n += 1
        self._whole_card_samples += 1
        if whole_used is not None:
            self._whole_card_peak_bytes = max(self._whole_card_peak_bytes or 0, whole_used)
        if whole_total is not None:
            self._whole_card_total_bytes = (whole_total if self._whole_card_total_bytes is None
                                            else max(self._whole_card_total_bytes, whole_total))
        emit(self, 'resources', rss_bytes=psutil.Process().memory_info().rss,
             cuda_allocated_bytes=torch.cuda.memory_allocated(),
             cuda_reserved_bytes=torch.cuda.memory_reserved(),
             cuda_peak_allocated_bytes=torch.cuda.max_memory_allocated(),
             cuda_peak_reserved_bytes=torch.cuda.max_memory_reserved(),
             n_gaussians=int(model.get_xyz.shape[0]),
             whole_card_peak_bytes=self._whole_card_peak_bytes,
             whole_card_total_bytes=self._whole_card_total_bytes,
             whole_card_sampled_peak_bytes=self._whole_card_peak_bytes,
             whole_card_sample_count=self._whole_card_samples,
             whole_card_sample_hz=1,
             whole_card_peak_semantics='sampled lower bound; not a true device peak',
             whole_card_status=(whole_status if whole_status.startswith('unavailable')
                                else 'sampled; peak is a lower bound'))

    def rows(self):
        with self.lock:
            return [json.loads(r[0]) for r in self.db.execute('SELECT payload FROM events ORDER BY event_id')]

    def close(self, context=None):
        """Close once; late events are counted and dropped.

        The lock is held only for ledger state and final event insertion, never
        while waiting for external writers.  A second close returns the cached
        assessment instead of rewriting the evidence files.
        """
        with self.lock:
            if self._closed:
                return self._close_result
            if self._writers_active:
                raise FlowLedgerClosed('cannot close with an active ledger writer')
            self.event('whole_card_sampling_summary',
                       sample_count=self._whole_card_samples,
                       sample_hz=1,
                       sampled_peak_bytes=self._whole_card_peak_bytes,
                       total_bytes=self._whole_card_total_bytes,
                       peak_semantics='1Hz sampled lower bound; whole-card true peak unmeasured')
            self.event('run_end', hook_elapsed_ns=self.hook_ns)
            rows = self.rows()
            # Terminal gate: any event submitted from now on is rejected before
            # it can touch the sqlite handle.
            self._closed = True
        with open(self.directory/'events.jsonl', 'w') as stream:
            for r in rows:
                stream.write(json.dumps(r, allow_nan=False)+'\n')
        result = assess(rows, context or {})
        result['late_events'] = self.rejected_summary()
        (self.directory/'integrity_service.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
        self.db.close()
        self._close_result = result
        return result


def _check(value, numerator=None, denominator=None, **extra):
    return dict(status='insufficient' if value is None else 'pass' if value else 'fail',
                value=value, numerator=numerator, denominator=denominator, **extra)


def conjunction(checks):
    values = [x['value'] for x in checks]
    return False if False in values else None if None in values else True


def flow_integrity(rows):
    """Check unique IDs, parent branches and per-ID mutual exclusivity.

    Unresolved receive/enqueue/dequeue is current in-flight, never an invented
    timeout. Missing source taps remain unknown. Explicit sync_unmatched is a
    tap-cache eviction observation, not a claimed ATS timeout callback.
    """
    errors, unknown, by = [], [], defaultdict(list)
    # Rows without a concrete occurrence ID (for example an optimizer
    # completion whose participant_occurrence_ids is [None]) are counted as
    # explicitly unknown attribution.  They are never merged into one
    # synthetic entity, never zero-filled and never treated as a pass.
    missing_attribution = defaultdict(list)
    event_index={r.get('event_id'):r for r in rows}
    ids = [r.get('event_id') for r in rows]
    if ids != list(range(1, len(rows)+1)):
        errors.append('deleted/duplicate/reordered event_id')
    for r in rows:
        if r.get('schema') != SCHEMA or r.get('clock') != 'host_monotonic_ns':
            errors.append('unsupported schema/clock')
        for oid in row_occurrences(r):
            by[oid].append(r)
        if not row_occurrences(r) and r['stage'] in ('rgb_received','odom_received','cloud_received','accept_train','accept_test','optimizer_completed'):
            missing_attribution[r['stage']].append(r.get('event_id'))
        if r['stage']=='sync_observation_lost' or r.get('missing_receive_tap') or (r['stage']=='sync_unmatched' and r.get('evidence')!='actual_ATS_outcome'):
            unknown.append('ATS disposition unknown:'+str(r.get('occurrence_id')))
        if r['stage']=='optimizer_completed':
            verification=event_index.get(r.get('optimizer_verification_event_id'))
            common_invalid=(not verification
                            or verification['stage']!='optimizer_step_verified'
                            or verification.get('step_token')!=r.get('step_token')
                            or verification.get('participant_occurrence_ids')!=r.get('participant_occurrence_ids')
                            or verification.get('selection_event_ids')!=r.get('selection_event_ids')
                            or verification['event_id']>=r['event_id']
                            or verification['monotonic_ns']>r['monotonic_ns'])
            light=(r.get('audit_mode')=='light')
            if common_invalid:
                errors.append('optimizer changed receipt missing/invalid')
            elif light:
                # GS-B8-1b: light receipts explicitly do not verify parameter
                # change; a digest or changed=True would be a fabricated claim.
                if (verification.get('audit_mode')!='light'
                        or verification.get('parameter_change_verified') is not False
                        or r.get('parameter_change_verified') is not False
                        or verification.get('changed') is not None
                        or 'before_digest' in verification
                        or 'after_digest' in verification):
                    errors.append('light optimizer receipt claims unverified parameter change')
            elif (verification.get('changed') is not True
                    or not verification.get('before_digest')
                    or verification.get('before_digest')==verification.get('after_digest')):
                errors.append('optimizer changed receipt missing/invalid')
            participants=r.get('participant_occurrence_ids',[])
            parents=r.get('selection_event_ids',[])
            if not participants or len(set(participants))!=len(participants) or len(parents)!=len(participants):
                errors.append('missing/duplicate optimizer participant or selection parents')
            for oid,parent_id in zip(participants,parents):
                parent=event_index.get(parent_id)
                if not parent or parent['stage']!='selected' or parent.get('occurrence_id')!=oid or parent['event_id']>=r['event_id'] or parent['monotonic_ns']>r['monotonic_ns']:
                    errors.append(str(oid)+':optimizer selection parent missing/invalid')
    for stage,key in (('state_captured','capture_id'),('preview_render_completed','capture_id')):
        keys=[r.get(key) for r in rows if r['stage']==stage]
        if any(k is None for k in keys) or len(keys)!=len(set(keys)):
            errors.append('missing/duplicate '+stage+' capture_id')
    completed_tokens=[r.get('step_token') for r in rows if r['stage']=='optimizer_completed']
    if any(not t for t in completed_tokens) or len(completed_tokens)!=len(set(completed_tokens)):
        errors.append('missing/reused completed optimizer token')
    tokens=[r.get('step_token') for r in rows if r['stage']=='optimizer_step_verified']
    if any(not t for t in tokens) or len(tokens)!=len(set(tokens)):
        errors.append('missing/duplicate optimizer invocation token')
    if not any(r['stage'] in ('rgb_received','odom_received','cloud_received') for r in rows):
        unknown.append('no observed input occurrences')
    update_rows=[r for r in rows if r['stage']=='optimizer_completed']
    update_seq=[r.get('rgb_update_seq') for r in update_rows]
    if update_rows and (any(type(k) is not int or k<=0 for k in update_seq) or len(update_seq)!=len(set(update_seq))):
        errors.append('missing/duplicate optimizer rgb_update_seq')
    summary = {}
    by_topic = defaultdict(Counter)
    completed_cloud_reasons = {'bootstrap', 'pending_aggregate', 'lockfree_processed',
                               'extended', 'dedup_no_novel', 'recheck_no_novel'}
    for oid, rr in by.items():
        stages=Counter(r['stage'] for r in rr)
        # Replay-domain releases are recorded with their own stage and an
        # explicit domain marker.  They are never presented as a live ROS
        # receive or an ATS sync.
        replay_domain = any(str(r.get('domain') or '') == 'replay' for r in rr)
        replay_stage = ('rgb_replayed' if stages['rgb_replayed']
                        else 'cloud_replayed' if stages['cloud_replayed'] else None)
        for s in ('source_published','rgb_received','odom_received','cloud_received',
                  'rgb_replayed','cloud_replayed','synced','sync_unmatched',
                  'enqueued','drop_full','dequeued','flush','accept_train',
                  'accept_test','policy_reject','cloud_outcome',
                  'superseded_by_latest'):
            if stages[s]>1:
                errors.append(str(oid)+':duplicate '+s)
        def branch(parent, children):
            n=sum(stages[c] for c in children)
            if n>1 or (n and not stages[parent]):
                errors.append(str(oid)+':invalid branch '+parent)
        kind=next((s.split('_')[0] for s in ('rgb_received','odom_received','cloud_received','rgb_replayed','cloud_replayed') if stages[s]),None)
        if kind:
            receive=kind+'_received'
            if replay_domain:
                if not stages['source_published']:
                    unknown.append(str(oid)+':live source publication unknown (replay domain)')
                if replay_stage:
                    branch(replay_stage,('enqueued','drop_full'))
                else:
                    unknown.append(str(oid)+':replay release stage missing (replay domain)')
                if kind=='rgb':
                    # The live ATS pairing never ran for a replayed release.
                    unknown.append(str(oid)+':live ATS sync not observed (replay domain)')
                    branch('enqueued',('dequeued','flush'))
                else:
                    branch('enqueued',('dequeued','flush'))
            else:
                if not stages['source_published']:
                    unknown.append(str(oid)+':source publication unknown')
                if kind in ('rgb','odom'):
                    branch(receive,('synced','sync_unmatched'))
                    if not stages['synced'] and not any(r['stage']=='sync_unmatched' and r.get('evidence')=='actual_ATS_outcome' for r in rr):
                        unknown.append(str(oid)+':sync outcome not observed; unresolved/in-flight')
                    if kind=='rgb':
                        branch('synced',('enqueued','drop_full','bridge_invalid'))
                else:
                    branch(receive,('enqueued','drop_full','bridge_invalid'))
        elif any(stages[s] for s in ('enqueued','dequeued','accept_train','accept_test','optimizer_completed')):
            if replay_domain:
                unknown.append(str(oid)+':live receive not observed (replay domain)')
            else:
                errors.append(str(oid)+':missing receive')
        branch('enqueued',('dequeued','flush'))
        if stages['selected'] and not stages['accept_train']:
            errors.append(str(oid)+':selection without accepted train')
        branch('dequeued',('accept_train','accept_test','policy_reject'))
        if stages['optimizer_completed'] and (not stages['accept_train'] or stages['accept_test']):
            errors.append(str(oid)+':optimizer without accepted train')
        if replay_domain:
            order=([replay_stage] if replay_stage else [])+['enqueued','dequeued']
        else:
            order=['source_published']+([kind+'_received'] if kind else [])+['synced','enqueued','dequeued']
        order += ['accept_train' if stages['accept_train'] else 'accept_test','selected','optimizer_completed']
        times=[next(r['monotonic_ns'] for r in rr if r['stage']==s) for s in order if stages[s]]
        if times != sorted(times):
            errors.append(str(oid)+':event time order')
        terminal_stages=('drop_full','bridge_invalid','flush','sync_unmatched','policy_reject','accept_train','accept_test','cloud_outcome')
        if replay_domain:
            # A latest-value queue eviction is a closed terminal for a replay
            # release; the live contract keeps its existing semantics.
            terminal_stages=terminal_stages+('superseded_by_latest',)
        terminal=next((s for s in terminal_stages if stages[s]),'in_flight')
        topic = next((r.get('topic') for r in rr if isinstance(r.get('topic'), str)
                      and r.get('topic')), None)
        cloud_terminal = next((r for r in rr if r['stage'] == 'cloud_outcome'), None)
        policy_terminal = next((r for r in rr if r['stage'] in
                                ('drop_full', 'bridge_invalid', 'flush',
                                 'sync_unmatched', 'policy_reject')), None)
        terminal_reason = (cloud_terminal or policy_terminal or {}).get('reason')
        if replay_domain and stages['superseded_by_latest']:
            category = 'superseded'
        elif terminal_reason == 'unknown_provenance':
            category = 'unknown_rejected'
        elif stages['drop_full']:
            category = 'queue_full_rejected'
        elif stages['bridge_invalid']:
            category = 'invalid_rejected'
        elif ((cloud_terminal or {}).get('reason') in completed_cloud_reasons
              or stages['accept_train'] or stages['accept_test']):
            category = 'completed'
        elif stages['enqueued'] and not any(stages[s] for s in
                                             ('dequeued', 'flush', 'drop_full',
                                              'bridge_invalid', 'policy_reject',
                                              'cloud_outcome')):
            category = 'queued'
        elif terminal != 'in_flight':
            category = 'other_rejected'
        else:
            category = 'in_flight'
        summary[oid]=dict(stages=dict(stages), disposition=terminal,
                          topic=topic, terminal_reason=terminal_reason,
                          service_category=category,
                          domain='replay' if replay_domain else 'unspecified')
        if topic:
            by_topic[topic][category] += 1
            by_topic[topic]['total_occurrences'] += 1
    attribution_unknown={}
    for stage, eids in missing_attribution.items():
        clean_ids=[e for e in eids if isinstance(e, int)]
        attribution_unknown[stage]=dict(
            count=len(eids),
            first_event_id=min(clean_ids) if clean_ids else None,
            last_event_id=max(clean_ids) if clean_ids else None,
            per_event_attribution='unknown')
        # One aggregated unknown entry per stage: the count is preserved but no
        # synthetic participant identity is created for the missing rows.
        unknown.append('missing occurrence_id:'+stage)
    attribution=dict(
        known_occurrences=len(by),
        missing_occurrence_id=attribution_unknown,
        status='unknown' if missing_attribution else 'observed',
        conservation_claim=('not_established_missing_participants'
                            if missing_attribution else
                            'not_a_realtime_or_spatial_coverage_claim'),
        policy=('rows without a concrete occurrence_id are counted as unknown; '
                'they are never merged into one entity, zero-filled or invented'))
    return dict(status='invalid' if errors else 'partial' if unknown else 'complete',
                errors=errors, unknown=unknown, per_occurrence=summary,
                by_topic={topic: dict(counts) for topic, counts in by_topic.items()},
                attribution=attribution,
                conservation_residual=0 if not errors else None,
                conservation_scope=('error-free local accounting only; '
                                    'per-occurrence participant identity stays '
                                    'unknown when attribution.missing_occurrence_id '
                                    'is non-empty'),
                source_to_receive_status='unknown' if unknown else 'observed',
                scope='message accounting; no inference of spatial coverage')


def assess(rows, context):
    integrity=flow_integrity(rows)
    checks={}
    result=dict(schema=SCHEMA,threshold_version=THRESHOLDS,integrity=integrity,checks=checks,
                scope='backend host-local service only; no subscriber acknowledgement',
                realtime_pass=None, measured_realtime=False,
                evidence_kind=context.get('evidence_kind','unknown'))
    # These facts require an external monitor and the inherited cache/slot audit.
    resources=context.get('resources',{})
    required_resource=('no_oom','cache_limits_ok','single_inflight_ok','whole_card_peak_bytes','whole_card_total_bytes')
    if not all(k in resources and resources[k] is not None for k in required_resource):
        resources_ok=None
    else:
        resources_ok=(resources['no_oom'] is True and resources['cache_limits_ok'] is True and resources['single_inflight_ok'] is True and resources['whole_card_peak_bytes']<=resources['whole_card_total_bytes'])
    if any(r['stage']=='oom' for r in rows) or any(resources.get(k) is False for k in ('no_oom','cache_limits_ok','single_inflight_ok')):
        resources_ok=False
    checks['resources']=_check(resources_ok,observations=resources)
    checks['integrity']=_check(False if integrity['errors'] else None if integrity['unknown'] else True)
    ready=[r for r in rows if r['stage']=='ready']
    end=[r for r in rows if r['stage']=='run_end']
    if len(ready)!=1 or len(end)!=1:
        checks['window']=_check(None, reason='missing/duplicate ready or run_end')
        result['realtime_pass']=conjunction(list(checks.values()))
        return result
    start=ready[0]['monotonic_ns']+5*NS
    ctx_end=context.get('window_end_ns')
    long_window=ctx_end is None
    target=int(ctx_end) if ctx_end is not None else start+145*NS
    stops=[r['monotonic_ns'] for r in rows if r['stage']=='measurement_stop']
    finish=min([target,end[0]['monotonic_ns']]+stops)
    complete=finish==target
    window_sec=(target-start)/NS
    result['window']=dict(ready_ns=ready[0]['monotonic_ns'],start_ns=start,end_ns=finish,target_end_ns=target,
                          elapsed_sec=max(0,finish-start)/NS,complete=complete,
                          window_sec=window_sec,protocol=('legacy_145s' if long_window else 'shared_optimization_window'),
                          first_remaining_progress_sec=context.get('first_remaining_progress_sec'),
                          boundary_policy='[start,end); deadlines <=1s inclusive; no extrapolation')

    def _window_rates(times, legacy_upper_mult=5):
        """Full 5s bins plus a single final tail bin; zero bins are kept so a
        stalled tail is visible instead of being extrapolated away."""
        if long_window:
            return [sum(start+i*5*NS<=t<start+(i+1)*legacy_upper_mult*NS for t in times)/5
                    for i in range(29)], []
        full=int((finish-start)//(5*NS))
        bins=[sum(start+i*5*NS<=t<start+(i+1)*5*NS for t in times)/5 for i in range(full)]
        tail_start=start+full*5*NS; tail_sec=(finish-tail_start)/NS
        tail=[sum(tail_start<=t<finish for t in times)/tail_sec] if tail_sec>0 else []
        return bins, tail
    checks['window']=_check(True if complete else None)
    overruns=[r['event_id'] for r in rows if r['stage']=='optimizer_completed' and r['monotonic_ns']>target]
    checks['optimization_budget']=_check(not overruns,overrun_completed_event_ids=overruns,reason='in-flight CUDA operations are not preemptible; any completion after deadline fails budget')
    checks['integrity']=_check(False if integrity['errors'] else None if integrity['unknown'] else True)
    by=defaultdict(dict)
    for r in rows:
        for oid in row_occurrences(r):
            by[oid].setdefault(r['stage'],r)
    accepted=[(oid,d) for oid,d in by.items() if 'accept_train' in d and start<=d['accept_train']['monotonic_ns']<finish]
    mature=[];censored=[];latencies=[]
    for oid,d in accepted:
        recv=d.get('rgb_received'); accept=d['accept_train']; done=d.get('optimizer_completed')
        replayed=d.get('rgb_replayed')
        replay_domain=bool(replayed is not None
                           and str(replayed.get('domain') or '')=='replay')
        row=dict(occurrence_id=oid,domain='replay' if replay_domain else 'unspecified',
                 accepted_ns=accept['monotonic_ns'],receive_ns=None if not recv else recv['monotonic_ns'],
                 completed_ns=None if not done or done['monotonic_ns']>finish else done['monotonic_ns'])
        row['receive_to_accept_sec']=None if recv is None else (accept['monotonic_ns']-recv['monotonic_ns'])/NS
        row['waiting_sec']=(finish-accept['monotonic_ns'])/NS
        if recv is None:
            # A replay release has no live receive instant; never invent one.
            row['status']=('replay_domain_no_live_receive' if replay_domain
                           else 'unknown_receive');mature.append(row);continue
        if recv['monotonic_ns']>finish-NS:
            row['status']='right_censored_last_second';censored.append(row);continue
        valid=bool(done and done['monotonic_ns']<=finish and done.get('completion_evidence')=='cuda_event_synchronize' and done.get('finite_loss') is True and done.get('effective_gradient') is True)
        row['timely']=valid and done['monotonic_ns']-recv['monotonic_ns']<=NS
        row['status']='completed' if valid else 'right_censored_uncompleted'
        if valid:
            row['receive_to_complete_sec']=(done['monotonic_ns']-recv['monotonic_ns'])/NS
            row['accept_to_complete_sec']=(done['monotonic_ns']-accept['monotonic_ns'])/NS
            latencies.append(row['receive_to_complete_sec'])
        mature.append(row)
    timely=sum(x.get('timely',False) for x in mature)
    result['training']=dict(mature=mature,right_censored_last_second=censored,
                            completed_latency_p50_sec=float(np.quantile(latencies,.5)) if latencies else None,
                            completed_latency_p95_sec=float(np.quantile(latencies,.95)) if latencies else None,
                            completed_coverage=sum(x['status']=='completed' for x in mature)/len(mature) if mature else None)
    checks['train_timely']=_check(None if not mature or any(x['status'] in ('unknown_receive','replay_domain_no_live_receive') for x in mature) else timely/len(mature)>=.95,timely,len(mature),threshold=.95,deadline_sec=1.)
    pubs=[r for r in rows if r['stage']=='preview_published' and start<=r['monotonic_ns']<finish]
    effective=[];last=0;invalid=[];ages=[];publish_delays=[]
    captures=defaultdict(list);renders=defaultdict(list)
    for row in rows:
        if row['stage']=='state_captured':captures[row.get('capture_id')].append(row)
        if row['stage']=='preview_render_completed':renders[row.get('capture_id')].append(row)
    completed_states={r.get('rgb_update_seq'):r for r in rows if r['stage']=='optimizer_completed' and r.get('completion_evidence')=='cuda_event_synchronize' and r.get('finite_loss') is True and r.get('effective_gradient') is True}
    for r in pubs:
        keys=('rgb_update_seq','map_epoch','capture_monotonic_ns','render_complete_monotonic_ns')
        if any(k not in r for k in keys) or not r.get('bound_to_capture',False):
            invalid.append(r['event_id']);continue
        capture_rows=captures.get(r.get('capture_id'),[]);render_rows=renders.get(r.get('capture_id'),[])
        if len(capture_rows)!=1 or len(render_rows)!=1:
            invalid.append(r['event_id']);continue
        independent=capture_rows[0];render_row=render_rows[0]
        if any(k not in independent for k in ('rgb_update_seq','map_epoch','monotonic_ns','event_id')):
            invalid.append(r['event_id']);continue
        if any(r.get(k)!=independent.get(k) for k in ('rgb_update_seq','map_epoch')) or r.get('capture_event_id')!=independent['event_id'] or r.get('render_complete_event_id')!=render_row['event_id'] or r['capture_monotonic_ns']!=independent['monotonic_ns'] or r['render_complete_monotonic_ns']!=render_row['monotonic_ns'] or not independent['event_id']<render_row['event_id']<r['event_id']:
            invalid.append(r['event_id']);continue
        seq=independent['rgb_update_seq']; capture=independent['monotonic_ns']; render=render_row['monotonic_ns']
        state=completed_states.get(seq)
        latest=max((k for k,v in completed_states.items() if isinstance(k,int) and v['monotonic_ns']<=capture),default=0)
        if not isinstance(seq,int) or seq<=last or seq!=latest or not capture<=render<=r['monotonic_ns'] or state is None or state['monotonic_ns']>capture or not isinstance(r['map_epoch'],int) or r['map_epoch']<state.get('map_epoch',0):
            invalid.append(r['event_id']);continue
        last=seq;effective.append(r);ages.append((r['monotonic_ns']-capture)/NS);publish_delays.append((r['monotonic_ns']-state['monotonic_ns'])/NS)
    bins,tail=_window_rates([r['monotonic_ns'] for r in effective]) if complete else ([],[])
    rates=bins+tail
    gaps=np.diff([start]+[r['monotonic_ns'] for r in effective]+[finish])/NS if finish>=start else []
    maxgap=float(max(gaps)) if len(gaps) else None
    p10=float(np.quantile(rates,.1,method='linear')) if rates else None
    fresh=sum(x<=1. for x in ages)
    result['preview']=dict(raw_count=len(pubs),effective_count=len(effective),invalid_or_repeated_event_ids=invalid,
                           rates_29_5s=(bins if long_window else []),rates_full_5s=rates,
                           p10_hz=p10,max_gap_sec=maxgap,ages_sec=ages,update_to_publish_sec=publish_delays)
    checks['preview_integrity']=_check(False if invalid else True if pubs else None,invalid_event_ids=invalid)
    checks['preview_rate']=_check(None if p10 is None else p10>=2.,threshold_hz=2.)
    checks['preview_gap']=_check(None if not complete else maxgap<=2.,threshold_sec=2.)
    checks['preview_freshness']=_check(None if not pubs else fresh/len(pubs)>=.95,fresh,len(pubs),threshold=.95,deadline_sec=1.)
    synced={oid for oid,d in by.items() if 'synced' in d and 'rgb_received' in d and start<=d['synced']['monotonic_ns']<finish}
    lost={oid for oid in synced if any(s in by[oid] and by[oid][s]['monotonic_ns']<=finish for s in ('drop_full','flush'))}
    checks['transport_drop']=_check(None if not synced else len(lost)/len(synced)<=.05,len(lost),len(synced),threshold_max=.05,unique_lost_ids=sorted(lost))
    ctl=context.get('control_accepted_ids')
    candidate={oid for oid,_ in accepted}
    required=context.get('candidate_comparison',False)
    checks['accepted_protection']=_check(None if required and not ctl else len(candidate)/len(set(ctl))>=.95 if required else True,len(candidate),len(set(ctl)) if ctl else None,
        applicable=required,threshold=.95,identity_intersection=sorted(candidate & set(ctl or [])))
    completions=[r['monotonic_ns'] for r in rows if r['stage']=='optimizer_completed' and start<=r['monotonic_ns']<finish]
    obins,otail=_window_rates(completions, legacy_upper_mult=1) if complete else ([],[])
    result['optimizer']=dict(completed_steps=len(completions),rate_hz=len(completions)/((finish-start)/NS) if finish>start else None,
        rates_29_5s=(obins if long_window else []),rates_full_5s=obins+otail,
        longest_zero_update_gap_sec=float(max(np.diff([start]+completions+[finish]))/NS) if finish>=start else None)
    result['max_observed_queue_size']=max((r.get('queue_size',0) for r in rows),default=0)
    result['counter_boundaries']={str(t):dict(Counter(r['stage'] for r in rows if r['monotonic_ns']<t)) for t in (start,finish)}
    result['realtime_pass']=conjunction(list(checks.values()))
    # Synthetic tool assertions never become a real-time measured result.
    result['measured_realtime']=context.get('evidence_kind')=='measured_ros_load' and result['realtime_pass'] is True
    return result


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description='R4 local-service integrity assessment; never starts training')
    parser.add_argument('--events',required=True)
    parser.add_argument('--context',default='')
    parser.add_argument('--out',required=True)
    args=parser.parse_args()
    event_rows=[json.loads(line) for line in Path(args.events).read_text().splitlines() if line.strip()]
    context=json.loads(Path(args.context).read_text()) if args.context else {}
    output=assess(event_rows,context)
    Path(args.out).write_text(json.dumps(output,indent=2,allow_nan=False)+'\n')
    print(json.dumps(dict(realtime_pass=output['realtime_pass'],measured_realtime=output['measured_realtime'],integrity=output['integrity']['status'])))
