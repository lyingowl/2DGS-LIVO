"""Opt-in submit/lock/completion evidence for KF-END-2.

Disabled by default: no events, no unbounded retention.  When enabled by an
existing R3/R4 diagnostic, records the request/acquire/submit/synchronized
completion chain for one optimizer step.  It never changes scheduling, never
sleeps, never adds a CUDA synchronization, and never sets a guard band.
"""
from collections import OrderedDict


class SubmitLedger:
    def __init__(self, *, enabled=False, sink=None, deadline_ns=None,
                 capacity=4096):
        self.enabled = bool(enabled)
        self.sink = sink if self.enabled else None
        self.deadline_ns = deadline_ns
        self.capacity = int(capacity)
        self.pending = OrderedDict()
        self.seen_tokens = set()
        self.counts = dict(request=0, acquired=0, submit=0, completion=0,
                           rejected=0, cancelled=0, duplicate_token=0,
                           pending_evicted=0, completion_after_deadline=0)
        self.records = []

    def _emit(self, stage, **fields):
        if self.sink is None:
            return None
        try:
            return self.sink(stage, None, **fields)
        except Exception:
            return None

    def _remember(self, record):
        self.records.append(record)
        if len(self.records) > self.capacity:
            self.records = self.records[-self.capacity:]

    def request(self, token, *, iteration=None, request_ns, pending_before=None):
        if not self.enabled:
            return None
        token = str(token)
        self.counts['request'] += 1
        if token in self.seen_tokens:
            self.counts['duplicate_token'] += 1
            self._emit('optimizer_submit_rejected', token=token, iteration=iteration,
                       reason='duplicate_token', request_monotonic_ns=int(request_ns))
            return None
        self.seen_tokens.add(token)
        if len(self.pending) >= self.capacity:
            self.counts['pending_evicted'] += 1
            old_token, _ = self.pending.popitem(last=False)
            self._emit('optimizer_submit_rejected', token=old_token, iteration=iteration,
                       reason='pending_capacity_evicted', request_monotonic_ns=int(request_ns))
        record = dict(token=token, iteration=iteration, request_ns=int(request_ns),
                      acquire_ns=None, submit_ns=None, pending_before=(
                          len(self.pending) if pending_before is None else int(pending_before)),
                      status='requested')
        self.pending[token] = record
        self._remember(record)
        self._emit('optimizer_submit_request', token=token, iteration=iteration,
                   request_monotonic_ns=record['request_ns'],
                   pending_before=record['pending_before'])
        return record

    def acquired(self, token, *, acquire_ns):
        if not self.enabled:
            return None
        token = str(token)
        record = self.pending.get(token)
        if record is None:
            self._emit('optimizer_submit_rejected', token=token,
                       reason='acquire_without_request', acquire_monotonic_ns=int(acquire_ns))
            return None
        record['acquire_ns'] = int(acquire_ns)
        record['status'] = 'lock_acquired'
        self.counts['acquired'] += 1
        self._emit('optimizer_lock_acquired', token=token, acquire_monotonic_ns=int(acquire_ns),
                   lock_request_to_acquire_ns=int(acquire_ns) - record['request_ns'],
                   pending_count=len(self.pending),
                   crossed_deadline=(self.deadline_ns is not None
                                     and int(acquire_ns) >= int(self.deadline_ns)))
        return record

    def submit(self, token, *, submit_ns, iteration=None):
        if not self.enabled:
            return None
        token = str(token)
        record = self.pending.get(token)
        if record is None:
            return None
        record['submit_ns'] = int(submit_ns)
        record['status'] = 'submitted'
        self.counts['submit'] += 1
        self._emit('optimizer_step_submitted', token=token, iteration=iteration,
                   submit_monotonic_ns=int(submit_ns),
                   lock_request_to_submit_ns=int(submit_ns) - record['request_ns'])
        return record

    def completion(self, token, *, completion_ns, evidence='cuda_event_synchronize'):
        if not self.enabled:
            return None
        token = str(token)
        record = self.pending.pop(token, None)
        if record is None:
            return None
        completion = int(completion_ns)
        in_window = (self.deadline_ns is None or completion < int(self.deadline_ns))
        if not in_window:
            self.counts['completion_after_deadline'] += 1
        record.update(completion_ns=completion, in_window=in_window,
                      status='completed_in_window' if in_window else 'completion_after_deadline')
        self.counts['completion'] += 1
        self._emit('optimizer_sync_completed', token=token,
                   iteration=record.get('iteration'),
                   submit_monotonic_ns=record.get('submit_ns'),
                   completion_monotonic_ns=completion,
                   submit_to_completion_ns=(None if record.get('submit_ns') is None
                                            else completion - record['submit_ns']),
                   lock_request_to_completion_ns=completion - record['request_ns'],
                   lock_request_to_acquire_ns=(None if record.get('acquire_ns') is None
                                               else record['acquire_ns'] - record['request_ns']),
                   in_window=in_window, contaminated=not in_window,
                   completion_evidence=evidence)
        return record

    def reject(self, token, *, reason, at_ns, iteration=None):
        if not self.enabled:
            return None
        token = str(token)
        self.pending.pop(token, None)
        self.counts['rejected'] += 1
        self._emit('optimizer_submit_rejected', token=token, iteration=iteration,
                   reason=str(reason), reject_monotonic_ns=int(at_ns))
        return dict(token=token, reason=str(reason), at_ns=int(at_ns))

    def cancel(self, token, *, reason, at_ns):
        if not self.enabled:
            return None
        token = str(token)
        self.pending.pop(token, None)
        self.counts['cancelled'] += 1
        self._emit('optimizer_submit_cancelled', token=token, reason=str(reason),
                   cancel_monotonic_ns=int(at_ns))
        return None

    def drain(self, *, at_ns=None):
        if not self.enabled:
            return None
        pending = list(self.pending.values())
        summary = dict(pending=len(pending), tokens=[r['token'] for r in pending],
                       at_ns=at_ns, counts=dict(self.counts))
        self._emit('optimizer_submit_drained', pending=len(pending),
                   pending_tokens=summary['tokens'], at_monotonic_ns=at_ns)
        return summary


def submit_after_lock(ledger, token, *, iteration, now_ns):
    """Production guard after lock acquisition and before optimizer_step.

    A lock wait that crosses the deadline is rejected, never submitted.  The
    caller must not call optimizer_step when this returns False.
    """
    if not ledger.enabled:
        return True
    record = ledger.pending.get(str(token))
    acquire_ns = None if record is None else record.get('acquire_ns')
    deadline = ledger.deadline_ns
    if deadline is not None and (int(now_ns) >= int(deadline)
                                 or (acquire_ns is not None
                                     and int(acquire_ns) >= int(deadline))):
        ledger.reject(token, reason='lock_wait_or_submit_crossed_deadline',
                      at_ns=now_ns, iteration=iteration)
        return False
    ledger.submit(token, submit_ns=now_ns, iteration=iteration)
    return True
