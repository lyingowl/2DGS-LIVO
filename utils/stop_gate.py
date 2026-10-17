"""Shared budget admission/drain gate for the opt-in KF-STOP protocol.

This module is deliberately CPU-only.  It does not import ROS, torch, or any
training code.  The production caller supplies the already-bound common
deadline from the R3/R4 release plan; this gate derives the admission cutoff
``C = D - margin`` and only records admission/completion evidence.

Default use is disabled.  When enabled, a gate must be bound to both a ready
instant and the common deadline before ordinary training operations start.
Pre-bound map writes are allowed only for the startup/bootstrap domain; their
events are marked ``PRE_BOUND`` and never claim a C/D decision.
"""
from dataclasses import dataclass
import json
from pathlib import Path
import threading
import time
from typing import Optional

STATES = ('OPEN', 'DRAINING', 'CLOSED')
SCHEMA = 'tmr-kf-stop-gate-v1'


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    token: Optional[str]
    state: str
    reason: str


class StopGate:
    """Monotonic OPEN -> DRAINING -> CLOSED admission gate.

    ``try_begin`` must be called under the production shared writer lock.  It
    re-evaluates the state on every call, so a lock wait that crosses C is
    rejected.  ``complete`` records the real caller evidence; it never performs
    a CUDA synchronization itself.
    """

    def __init__(self, *, enabled=False, margin_ns=None, directory=None,
                 clock=None, sleep=None):
        self.enabled = bool(enabled)
        self.margin_ns = None if margin_ns is None else int(margin_ns)
        self.directory = None if directory is None else Path(directory)
        self.clock = clock or time.monotonic_ns
        self._sleep = sleep or time.sleep
        self.lock = threading.RLock()
        self.ready_ns = None
        self.deadline_ns = None
        self.cutoff_ns = None
        self._last_state = 'DISABLED' if not self.enabled else 'PRE_BOUND'
        self._closed = False
        self._seq = 0
        self._active = {}
        self._state_events = []
        self._counts = {
            'started': 0, 'completed': 0, 'failed': 0, 'aborted': 0,
            'rejected': 0, 'unknown_completion': 0,
            'pre_bound_started': 0, 'completion_after_c': 0,
            'completion_after_d': 0, 'rejected_after_c': 0,
            'rejected_after_d': 0, 'max_active': 0,
        }
        self._by_kind = {}
        self._cutoff_active = None
        self._deadline_active = None
        self._drain_wait_ms = None
        self._path = None
        self._stream = None
        if self.enabled:
            if self.margin_ns is None or self.margin_ns <= 0:
                raise ValueError('stop gate requires a positive margin_ns')
            if self.directory is not None:
                self.directory.mkdir(parents=True, exist_ok=True)
                self._path = self.directory / 'stop_gate.jsonl'
                self._stream = open(self._path, 'a', encoding='utf-8')

    @property
    def bound(self):
        return self.deadline_ns is not None and self.cutoff_ns is not None

    @property
    def frozen(self):
        return self._closed

    def _kind_counts(self, kind):
        return self._by_kind.setdefault(str(kind), {
            'started': 0, 'completed': 0, 'failed': 0, 'aborted': 0,
            'rejected': 0, 'pre_bound_started': 0,
            'completion_after_c': 0, 'completion_after_d': 0,
            'rejected_after_c': 0, 'rejected_after_d': 0,
        })

    def _event(self, stage, *, state=None, kind=None, token=None, **fields):
        if not self.enabled:
            return None
        self._seq += 1
        row = {
            'schema': SCHEMA,
            'seq': self._seq,
            'stage': stage,
            'monotonic_ns': int(self.clock()),
            'state': state,
            'kind': kind,
            'token': token,
            'active': len(self._active),
            'ready_ns': self.ready_ns,
            'deadline_ns': self.deadline_ns,
            'cutoff_ns': self.cutoff_ns,
            'margin_ns': self.margin_ns,
        }
        row.update(fields)
        if self._stream is not None:
            self._stream.write(json.dumps(row, sort_keys=True) + '\n')
            self._stream.flush()
        return row

    def bind(self, ready_ns, deadline_ns, *, now=None):
        """Bind D from R3/R4 and derive C; reject invalid support domains."""
        if not self.enabled:
            return None
        ready_ns = int(ready_ns)
        deadline_ns = int(deadline_ns)
        if self.bound:
            raise RuntimeError('stop gate already bound')
        if deadline_ns <= ready_ns:
            raise ValueError('stop gate deadline must be after ready')
        if self.margin_ns is None or self.margin_ns <= 0:
            raise ValueError('stop gate margin must be positive')
        cutoff_ns = deadline_ns - int(self.margin_ns)
        if cutoff_ns <= ready_ns:
            raise ValueError('stop gate cutoff must be after ready')
        now = int(self.clock() if now is None else now)
        with self.lock:
            self.ready_ns, self.deadline_ns, self.cutoff_ns = ready_ns, deadline_ns, cutoff_ns
            self._last_state = 'OPEN'
            self._event('bound', state='OPEN', ready_ns=ready_ns,
                        deadline_ns=deadline_ns, cutoff_ns=cutoff_ns,
                        margin_ns=self.margin_ns)
            self.observe(now=now)
        return self.summary()

    def state_at(self, now=None):
        if not self.enabled:
            return 'DISABLED'
        if not self.bound:
            return 'PRE_BOUND'
        now = int(self.clock() if now is None else now)
        if now >= int(self.deadline_ns):
            return 'CLOSED'
        if now >= int(self.cutoff_ns):
            return 'DRAINING'
        return 'OPEN'

    def observe(self, now=None):
        """Record a monotonic state transition (idempotent)."""
        if not self.enabled or not self.bound:
            return self.state_at(now)
        now = int(self.clock() if now is None else now)
        with self.lock:
            state = self.state_at(now)
            if state != self._last_state:
                active = len(self._active)
                if state == 'DRAINING':
                    self._cutoff_active = active
                elif state == 'CLOSED':
                    self._deadline_active = active
                self._last_state = state
                self._state_events.append({'state': state, 'monotonic_ns': now,
                                           'active': active})
                self._event('state', state=state, active=active,
                            transition_from=self._state_events[-2]['state']
                            if len(self._state_events) > 1 else 'OPEN')
            return state

    def reject_reason(self, now=None):
        """Return a stable reason for provider admission checks, or None."""
        if not self.enabled:
            return None
        state = self.state_at(now)
        if state in ('DRAINING', 'CLOSED'):
            return 'stop_gate_' + state.lower()
        return None

    def try_begin(self, kind, *, token=None, parent=None,
                  allow_unbound=True, now=None):
        """Admit one top-level operation; call under the shared writer lock."""
        if not self.enabled:
            return GateDecision(True, None, 'DISABLED', '')
        now = int(self.clock() if now is None else now)
        with self.lock:
            state = self.observe(now=now)
            if state == 'PRE_BOUND':
                if not allow_unbound:
                    self._counts['rejected'] += 1
                    self._kind_counts(kind)['rejected'] += 1
                    self._event('rejected', state=state, kind=kind, token=token,
                                reason='stop_gate_pre_bound')
                    return GateDecision(False, None, state, 'stop_gate_pre_bound')
                self._seq += 1
                token = token or ('pre_bound:%d' % self._seq)
                self._active[token] = {
                    'kind': str(kind), 'parent': parent, 'start_ns': now,
                    'state': state, 'start_index': self._seq,
                }
                self._counts['started'] += 1
                self._counts['pre_bound_started'] += 1
                self._kind_counts(kind)['started'] += 1
                self._kind_counts(kind)['pre_bound_started'] += 1
                self._counts['max_active'] = max(self._counts['max_active'],
                                                 len(self._active))
                self._event('started', state=state, kind=kind, token=token,
                            parent=parent, reason='pre_bound_bootstrap_domain')
                return GateDecision(True, token, state, '')
            if self._closed or state != 'OPEN':
                self._counts['rejected'] += 1
                self._kind_counts(kind)['rejected'] += 1
                if state == 'DRAINING':
                    self._counts['rejected_after_c'] += 1
                    self._kind_counts(kind)['rejected_after_c'] += 1
                elif state == 'CLOSED':
                    self._counts['rejected_after_d'] += 1
                    self._kind_counts(kind)['rejected_after_d'] += 1
                reason = 'stop_gate_' + state.lower()
                self._event('rejected', state=state, kind=kind, token=token,
                            reason=reason)
                return GateDecision(False, None, state, reason)
            if token is not None and token in self._active:
                self._counts['rejected'] += 1
                self._kind_counts(kind)['rejected'] += 1
                self._event('rejected', state=state, kind=kind, token=token,
                            reason='duplicate_active_token')
                return GateDecision(False, None, state, 'duplicate_active_token')
            self._seq += 1
            token = token or ('gate:%d' % self._seq)
            self._active[token] = {
                'kind': str(kind), 'parent': parent, 'start_ns': now,
                'state': state, 'start_index': self._seq,
            }
            self._counts['started'] += 1
            self._kind_counts(kind)['started'] += 1
            self._counts['max_active'] = max(self._counts['max_active'],
                                             len(self._active))
            self._event('started', state=state, kind=kind, token=token,
                        parent=parent)
            return GateDecision(True, token, state, '')

    def complete(self, token, *, success=True, evidence='', error=None,
                 now=None):
        """Close an admitted operation; never synthesize a completion."""
        if not self.enabled or token is None:
            return None
        now = int(self.clock() if now is None else now)
        with self.lock:
            record = self._active.pop(str(token), None)
            if record is None:
                self._counts['unknown_completion'] += 1
                self._event('unknown_completion', state=self.state_at(now),
                            kind=None, token=str(token), success=bool(success),
                            reason='completion_without_active_admission')
                return None
            kind = record['kind']
            state = self.state_at(now)
            after_c = bool(self.bound and now >= self.cutoff_ns)
            after_d = bool(self.bound and now >= self.deadline_ns)
            if after_c:
                self._counts['completion_after_c'] += 1
                self._kind_counts(kind)['completion_after_c'] += 1
            if after_d:
                self._counts['completion_after_d'] += 1
                self._kind_counts(kind)['completion_after_d'] += 1
            if success:
                self._counts['completed'] += 1
                self._kind_counts(kind)['completed'] += 1
                stage = 'completed'
            else:
                self._counts['failed'] += 1
                self._kind_counts(kind)['failed'] += 1
                stage = 'failed'
            self._event(stage, state=state, kind=kind, token=str(token),
                        parent=record.get('parent'),
                        start_ns=record['start_ns'],
                        duration_ns=now - int(record['start_ns']),
                        success=bool(success), evidence=str(evidence or ''),
                        error=None if error is None else str(error),
                        completion_after_c=after_c,
                        completion_after_d=after_d)
            if self._closed:
                self._write_summary(self.summary(now=now))
            return record

    def abort(self, token, *, reason, now=None):
        """Release an admitted but never-submitted operation without completing it."""
        if not self.enabled or token is None:
            return None
        now = int(self.clock() if now is None else now)
        with self.lock:
            record = self._active.pop(str(token), None)
            if record is None:
                return None
            self._counts['aborted'] += 1
            self._kind_counts(record['kind'])['aborted'] += 1
            self._event('aborted', state=self.state_at(now), kind=record['kind'],
                        token=str(token), parent=record.get('parent'),
                        start_ns=record['start_ns'],
                        duration_ns=now - int(record['start_ns']),
                        reason=str(reason))
            if self._closed:
                self._write_summary(self.summary(now=now))
            return record

    def wait_until_deadline(self, now=None):
        """Wait for the original D without admitting or mutating render state."""
        if not self.enabled or not self.bound:
            return 0.0
        start = int(self.clock() if now is None else now)
        remaining = int(self.deadline_ns) - start
        if remaining > 0:
            # Bounded, deadline-only wait; no new operation is admitted.
            self._sleep(remaining / 1e9)
        end = int(self.clock())
        self._drain_wait_ms = max(0.0, (end - start) / 1e6)
        self._event('drain_wait_complete', state=self.state_at(end),
                    duration_ns=end - start)
        return self._drain_wait_ms

    def close(self, now=None):
        """Seal the gate after D; retain active records for failure accounting."""
        if not self.enabled:
            return None
        now = int(self.clock() if now is None else now)
        with self.lock:
            self.observe(now=now)
            if not self._closed:
                self._closed = True
                self._event('closed', state=self.state_at(now),
                            active=len(self._active),
                            active_tokens=sorted(self._active),
                            drain_wait_ms=self._drain_wait_ms)
            summary = self.summary(now=now)
        self._write_summary(summary)
        return summary

    def summary(self, now=None):
        now = int(self.clock() if now is None else now)
        state = self.state_at(now)
        return {
            'schema': SCHEMA,
            'enabled': bool(self.enabled),
            'bound': bool(self.bound),
            'state': state,
            'ready_ns': self.ready_ns,
            'deadline_ns': self.deadline_ns,
            'cutoff_ns': self.cutoff_ns,
            'margin_ns': self.margin_ns,
            'closed': bool(self._closed),
            'counts': dict(self._counts),
            'by_kind': {k: dict(v) for k, v in sorted(self._by_kind.items())},
            'active_count': len(self._active),
            'active_tokens': sorted(self._active),
            'active_at_cutoff': self._cutoff_active,
            'active_at_deadline': self._deadline_active,
            'drain_wait_ms': self._drain_wait_ms,
            'state_events': list(self._state_events),
            'event_log': None if self._path is None else str(self._path),
        }

    def terminal_status(self, now=None):
        """Live final status consumed by the R3 terminal under its shared lock.

        This is not an after-the-fact analyzer: active, failed, or late
        completions make the terminal fail closed before fixed-40.
        """
        now = int(self.clock() if now is None else now)
        with self.lock:
            summary = self.summary(now=now)
            counts = summary.get('counts', {})
            valid = bool(
                summary.get('enabled') is True
                and summary.get('bound') is True
                and summary.get('closed') is True
                and summary.get('state') == 'CLOSED'
                and summary.get('active_count') == 0
                and counts.get('failed', 0) == 0
                and counts.get('completion_after_d', 0) == 0
            )
            return {
                'valid': valid,
                'summary': summary,
                'checks': dict(
                    enabled=summary.get('enabled') is True,
                    bound=summary.get('bound') is True,
                    closed=summary.get('closed') is True,
                    state_closed=summary.get('state') == 'CLOSED',
                    active_zero=summary.get('active_count') == 0,
                    failed_zero=counts.get('failed', 0) == 0,
                    completion_after_d_zero=counts.get('completion_after_d', 0) == 0,
                ),
            }

    def _write_summary(self, summary):
        if self.directory is None:
            return
        target = self.directory / 'stop_gate.json'
        tmp = self.directory / 'stop_gate.json.tmp'
        tmp.write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
        tmp.replace(target)

    def close_stream(self):
        if self._stream is not None:
            self._stream.close()
            self._stream = None


def run_guarded(gate, kind, fn, *, token=None, allow_unbound=False,
                evidence='host_no_cuda'):
    """Execute one small host-side mutation under an admission gate.

    Used by production SH-degree and voxel-update call sites.  The caller still
    owns the shared writer lock; this helper never takes a different lock.
    """
    if gate is None or not getattr(gate, 'enabled', False):
        return True, fn()
    decision = gate.try_begin(kind, token=token, allow_unbound=allow_unbound)
    if not decision.allowed:
        return False, None
    try:
        result = fn()
    except BaseException as exc:
        gate.complete(decision.token, success=False, evidence=evidence,
                      error=exc)
        raise
    gate.complete(decision.token, success=True, evidence=evidence)
    return True, result
