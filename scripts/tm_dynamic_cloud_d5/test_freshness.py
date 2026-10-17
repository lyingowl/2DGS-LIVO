#!/usr/bin/env python3
"""Minimal CPU regression for the D5 publish freshness gate.

No ROS, no bag, no GPU, no core call.  It covers exactly:
  1. a fresh confirmed result is armed and publishes as valid;
  2. a 110 ms result becomes unknown/stale_drop (no valid confirmation);
  3. an old non-empty group is cleared at its ORIGINAL recv +100 ms, once;
  4. a later stale_drop does not extend or clear the older group's deadline.
"""
from __future__ import annotations

import json
import resource
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.detector_node import (  # noqa: E402
    PublishFreshness, decide_output, zero_counts,
)


class FakeClock:
    def __init__(self):
        self.ns = 0

    def __call__(self):
        return self.ns


class FakePublisher:
    def __init__(self):
        self.messages = []

    def publish(self, status, reason, counts, group=None):
        self.messages.append(dict(
            status=status, reason=reason, counts=counts,
            source=(None if group is None else group.get('source')),
            recv_mono_ns=(None if group is None else group.get('recv_mono_ns')),
            header_ts=(None if group is None else group.get('header_ts')),
            frame_id=(None if group is None else group.get('frame_id')),
        ))
        return self.messages[-1]


def group(recv_ns, index=7, header_ts=100.0):
    return dict(source={'bag_record_index': index, 'header_seq': 3},
                recv_unix=1000.0, recv_mono_ns=recv_ns, header_ts=header_ts,
                frame_id='camera_init', state='confirmed', latency_ms=50.0)


COUNTS = dict(n_confirmed_cells=1, n_confirmed_points=3,
              n_candidate_cells=2, n_candidate_points=5,
              n_unknown_cells=0, n_seeds=2)


def main():
    out = Path(sys.argv[sys.argv.index('--out') + 1]) if '--out' in sys.argv else None
    clock = FakeClock()
    gate = PublishFreshness(clock_ns=clock)
    pub = FakePublisher()
    checks = {}

    # 1. Fresh result: valid, armed, not stale at 99 ms, clears at recv+100 ms.
    clock.ns = 50_000_000
    d = decide_output(gate, 0, clock.ns, 'confirmed', 'confirmed_cells', COUNTS)
    checks['fresh_publish_valid'] = bool(d['publish_valid']) and d['state'] == 'confirmed'
    checks['fresh_counts_preserved'] = d['counts']['n_confirmed_cells'] == 1
    checks['fresh_not_dropped'] = d['dropped_counts'] is None
    if d['publish_valid']:
        g = group(0)
        pub.publish(d['state'], d['reason'], d['counts'], g)
        gate.arm(g)
    checks['fresh_armed'] = gate.valid_group is not None
    checks['fresh_not_clear_at_99ms'] = gate.expired_group(99_000_000) is None
    cleared = gate.expired_group(100_000_001)
    checks['fresh_clears_at_recv_plus_100ms'] = (cleared is not None
                                                 and cleared['recv_mono_ns'] == 0)
    checks['fresh_clear_disarmed'] = gate.expired_group(200_000_000) is None
    if cleared is not None:
        pub.publish('unknown', 'stale_output', 0, cleared)

    # 2. 110 ms result: stale_drop, no valid confirmation, no arm.
    gate.disarm()
    clock.ns = 110_000_000
    d = decide_output(gate, 0, clock.ns, 'confirmed', 'confirmed_cells', COUNTS)
    checks['late_110ms_is_stale_drop'] = (not d['publish_valid']
                                          and d['state'] == 'unknown'
                                          and d['reason'] == 'stale_drop')
    checks['late_110ms_counts_zero'] = d['counts']['n_confirmed_cells'] == 0
    checks['late_110ms_dropped_counts_kept'] = (d['dropped_counts'] is not None
                                                and d['dropped_counts']['n_confirmed_cells'] == 1)
    if d['reason'] == 'stale_drop':
        pub.publish('unknown', 'stale_drop', d['counts'], None)
    checks['late_110ms_not_armed'] = gate.valid_group is None

    # 3. Old non-empty group clears at its original recv deadline, once.
    gate.disarm()
    old = group(0, index=11, header_ts=200.0)
    clock.ns = 10_000_000
    gate.arm(old)
    pub.publish('confirmed', 'confirmed_cells', COUNTS, old)
    checks['old_not_clear_at_99ms'] = gate.expired_group(99_000_000) is None
    old_clear = gate.expired_group(100_000_001)
    checks['old_clears_at_original_recv_plus_100ms'] = (old_clear is not None
                                                        and old_clear['source']['bag_record_index'] == 11
                                                        and old_clear['header_ts'] == 200.0)
    if old_clear is not None:
        pub.publish('unknown', 'stale_output', zero_counts(), old_clear)
    checks['old_clear_once'] = gate.expired_group(300_000_000) is None

    # 4. A later stale_drop for a different frame must not extend/clear the
    #    older group; the old deadline still fires.
    gate.disarm()
    old = group(0, index=12, header_ts=300.0)
    gate.arm(old)
    clock.ns = 150_000_000
    d = decide_output(gate, 40_000_000, clock.ns, 'confirmed', 'confirmed_cells', COUNTS)
    checks['stale_drop_detected'] = d['reason'] == 'stale_drop'
    checks['stale_drop_leaves_old_group'] = (gate.valid_group is not None
                                             and gate.valid_group['recv_mono_ns'] == 0)
    old_clear = gate.expired_group(100_000_001)
    checks['stale_drop_does_not_extend_old'] = (old_clear is not None
                                                and old_clear['source']['bag_record_index'] == 12)
    if old_clear is not None:
        pub.publish('unknown', 'stale_output', zero_counts(), old_clear)

    # Stale clear metadata must carry source/recv/header for traceability.
    stale_msgs = [m for m in pub.messages if m['reason'] == 'stale_output']
    checks['stale_status_has_source_recv_header'] = bool(stale_msgs) and all(
        m['source'] is not None and m['recv_mono_ns'] is not None
        and m['header_ts'] is not None for m in stale_msgs)
    checks['stale_clear_count_is_three'] = len(stale_msgs) == 3

    # Minimal CPU cost measurement (pure gate/decision; no ROS/bag/GPU).
    n = 200_000
    gate2 = PublishFreshness(clock_ns=lambda: 50_000_000)
    gate2.arm(group(0))
    rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    t0 = time.process_time()
    for _ in range(n):
        decide_output(gate2, 0, 50_000_000, 'confirmed', 'confirmed_cells', COUNTS)
        gate2.expired_group(50_000_000)
    cpu = time.process_time() - t0
    rss_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    checks['cpu_cost_below_5us_per_iter'] = (cpu / n) * 1e6 < 5.0

    payload = dict(
        schema='tmr-d5-freshness-test-v1', ok=all(checks.values()),
        checks=checks, messages=pub.messages,
        cpu=dict(iterations=n, process_cpu_sec=cpu,
                 us_per_iter=(cpu / n) * 1e6,
                 maxrss_kb=max(rss_before, rss_after),
                 maxrss_mb=max(rss_before, rss_after) / 1024.0),
        note='CPU-only fake-clock/fake-publisher test; no ROS, bag, GPU or core call',
    )
    text = json.dumps(payload, indent=2, sort_keys=True) + '\n'
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
    print(text)
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
