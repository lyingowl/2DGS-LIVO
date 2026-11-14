"""GS-A5: latest-window consumption + consumption-time causal source binding.

All capabilities are default OFF.  With the A5 flags absent the frozen A4/B11
path is unchanged.

Q_latest / F_latest
    ``LatestCloudQueue`` is the bridge entry queue.  It accepts every parsed
    cloud (never rejects a new message) but keeps at most ``max_pending``
    pending messages.  When full, the *oldest pending* message is evicted and
    explicitly accounted as ``superseded_by_latest``; the newest message is
    admitted.  The cloud worker atomically takes the newest up to
    ``latest_max`` pending messages, without waiting for a full batch, and
    processes them in original *source-time* order.  In-flight messages are
    counted separately from pending ones.

    At the actual consumption decision (not at enqueue time) every selected
    sub-cloud is matched to the nearest already-arrived, non-test/non-fixed40
    observation within ``abs(source_dt) <= 0.1 s`` from the 2 s observation
    metadata cache.  Arrival causality uses ``arrival_mono <= decision_mono``.
    Q_latest records the match only.  F_latest additionally renders the
    current map at that pose and applies the unchanged A3/A4 ROI/depth gate
    per sub-cloud before the batch is merged.
"""
import math
import threading
import time
from collections import deque

import numpy as np

from scene.gs_a4_pipeline import (
    A4Ledger, A4SnapshotFilter, build_cloud_snapshot, new_batch_watermarks,
)

LATEST_PENDING_MAX = 4
MAX_SOURCE_DT = 0.1


def new_a5_watermarks():
    """A4 watermarks plus A5 latest/matching counters."""
    wm = new_batch_watermarks()
    wm.update(dict(
        clouds_accepted=0, clouds_superseded=0, clouds_selected=0,
        latest_batches=0, latest_take_max=0,
        match_offered=0, match_ok=0, match_dt_fail=0, match_no_obs=0,
        match_malformed=0,
        match_dt_abs_sum=0.0, match_dt_abs_n=0,
        match_ok_after_warmup=0, match_offered_after_warmup=0,
        selected_source_span_sum=0.0, selected_source_span_max=0.0,
        selected_skipped_between_sum=0,
        decision_lag_sec_sum=0.0, decision_lag_sec_max=0.0,
        decision_lag_n=0,
        max_arrived_camera_source_ts=None,
    ))
    return wm


class LatestCloudQueue:
    """Bounded latest-value bridge queue with explicit supersede accounting.

    ``put`` never rejects a new message.  ``take_latest`` returns the newest
    up-to-``n`` pending messages (arrival order) sorted by original source time;
    it never blocks or waits for the queue to fill.  The inflight count covers
    a batch from ``take_latest`` until the worker calls ``mark_done``.
    """

    def __init__(self, max_pending=LATEST_PENDING_MAX):
        self.maxsize = max(1, int(max_pending))
        self._max_pending = max(1, int(max_pending))
        self._pending = deque()
        self._lock = threading.Lock()
        self._inflight = 0
        self._supersede_cb = None
        self._flow = None
        self._pending_evicted = []
        self.stats = dict(
            recv=0, accepted=0, superseded=0, peaks_pending=0,
            pending=0, inflight=0, taken=0, batches=0,
            max_source_ts=None, min_source_ts=None,
            last_put_mono_ns=None, last_take_mono_ns=None)

    def set_flow(self, flow):
        self._flow = flow

    def set_supersede_callback(self, callback):
        """Install the provider ledger writer and flush early evictions."""
        with self._lock:
            self._supersede_cb = callback
            early = self._pending_evicted
            self._pending_evicted = []
        for pc, reason in early:
            try:
                callback(pc, reason)
            except Exception:
                pass

    def full(self):
        # A5 entry never rejects a new message; it evicts the oldest pending.
        return False

    def empty(self):
        with self._lock:
            return not self._pending

    def qsize(self):
        with self._lock:
            return len(self._pending)

    def pending_snapshot(self):
        with self._lock:
            return list(self._pending)

    def put(self, pc_data, block=True, timeout=None):
        now_ns = time.monotonic_ns()
        with self._lock:
            self.stats['recv'] += 1
            self.stats['last_put_mono_ns'] = now_ns
            evicted = None
            if len(self._pending) >= self._max_pending:
                evicted = self._pending.popleft()
                self.stats['superseded'] += 1
            self._pending.append(pc_data)
            self.stats['accepted'] += 1
            self.stats['pending'] = len(self._pending)
            self.stats['peaks_pending'] = max(self.stats['peaks_pending'],
                                              len(self._pending))
            ts = pc_data.get('ts') if isinstance(pc_data, dict) else None
            if ts is not None:
                try:
                    ts = float(ts)
                    if self.stats['max_source_ts'] is None:
                        self.stats['max_source_ts'] = ts
                        self.stats['min_source_ts'] = ts
                    else:
                        self.stats['max_source_ts'] = max(
                            self.stats['max_source_ts'], ts)
                        self.stats['min_source_ts'] = min(
                            self.stats['min_source_ts'], ts)
                except (TypeError, ValueError):
                    pass
            cb = self._supersede_cb
            if evicted is not None and cb is None:
                self._pending_evicted.append((evicted, 'superseded_by_latest'))
        if evicted is not None:
            self._emit_superseded(evicted, cb)
        return True

    def _emit_superseded(self, pc, cb):
        try:
            from utils.tmr_flow import emit
            emit(self._flow, 'superseded_by_latest', pc, topic='cloud',
                 point_count=int(pc.get('count') or 0),
                 source_time=float(pc.get('ts', 0.)))
        except Exception:
            pass
        if cb is not None:
            try:
                cb(pc, 'superseded_by_latest')
            except Exception:
                pass

    def get(self, block=True, timeout=None):
        """Compatibility get: oldest pending, or None (never blocks)."""
        with self._lock:
            if not self._pending:
                return None
            return self._pending.popleft()

    def take_latest(self, n):
        """Atomically take the newest up-to-``n`` pending messages.

        Returned messages are in original source-time order.  No wait/fill.
        """
        now_ns = time.monotonic_ns()
        with self._lock:
            count = min(max(0, int(n)), len(self._pending))
            if count <= 0:
                return []
            batch = list(self._pending)[-count:]
            for _ in range(count):
                self._pending.pop()
            batch.sort(key=lambda pc: float(pc.get('ts', 0.0) or 0.0))
            self._inflight += count
            self.stats['taken'] += count
            self.stats['batches'] += 1
            self.stats['pending'] = len(self._pending)
            self.stats['inflight'] = self._inflight
            self.stats['last_take_mono_ns'] = now_ns
            return batch

    def mark_done(self, batch):
        with self._lock:
            self._inflight = max(0, self._inflight - len(batch))
            self.stats['inflight'] = self._inflight

    def snapshot_stats(self):
        with self._lock:
            out = dict(self.stats)
            out['pending'] = len(self._pending)
            out['inflight'] = self._inflight
            out['max_pending'] = self._max_pending
            out['pending_source_ts'] = [
                (None if pc.get('ts') is None else float(pc.get('ts')))
                for pc in self._pending]
            return out


def build_consumption_snapshot(observation_queue, cloud_ts, decision_mono,
                               max_dt=MAX_SOURCE_DT):
    """Consumption-time match snapshot.

    This is intentionally the same causal operator as the A4 enqueue snapshot
    but called at the batch consumption decision.  It accepts observations on
    either source side and never uses a frame whose ``arrival_mono`` is after
    ``decision_mono``.
    """
    snap = build_cloud_snapshot(
        observation_queue, cloud_ts, decision_mono=decision_mono, max_dt=max_dt)
    snap['decision_phase'] = 'consumption'
    return snap


def observation_stats(queue):
    if queue is None:
        return {}
    try:
        return dict(queue.stats)
    except Exception:
        return {}


def match_ledger_fields(snapshot, decision_mono_ns=None):
    """Flatten one match snapshot into A5 ledger fields."""
    snap = snapshot or {}
    obs = snap.get('obs') or {}
    dt = snap.get('dt')
    decision_ns = (int(decision_mono_ns) if decision_mono_ns is not None
                   else snap.get('decision_mono_ns'))
    return dict(
        a5_match_status=str(snap.get('status') or ''),
        a5_match_dt=(None if dt is None else float(dt)),
        a5_obs_uid=obs.get('frame_uid'),
        a5_obs_source_ts=obs.get('source_ts'),
        a5_obs_callback_mono_ns=obs.get('callback_mono_ns'),
        a5_obs_ready_mono_ns=obs.get('arrival_mono_ns'),
        a5_decision_mono_ns=decision_ns,
        a5_obs_md5=obs.get('image_md5'),
        a5_obs_boxes=len(obs.get('boxes') or ()),
    )
