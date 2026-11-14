#!/usr/bin/env python3
"""GS-S3 CPU regression: poll_checkpoint no-work fast path.

Proves that an ordinary poll with no deadline / wall-budget / pending-snapshot
work does not take ``map_lock``, while every due branch still enters the
original locked body in the original order.  No ROS, GPU, training or run is
started.
"""
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from utils.tmr_boundary import R3Probe


class CountingLock:
    def __init__(self, order=None):
        self.enters = 0
        self._lock = threading.RLock()
        self._order = order

    def __enter__(self):
        self.enters += 1
        if self._order is not None:
            self._order.append('lock')
        self._lock.acquire()
        return self

    def __exit__(self, *exc):
        self._lock.release()
        return False


def make_probe(**overrides):
    probe = object.__new__(R3Probe)
    now = time.monotonic_ns()
    probe.common_deadline_ns = None
    probe.before_terminal = None
    probe.map_lock = CountingLock()
    probe.frozen = False
    probe.ready_monotonic_ns = now
    probe.started_monotonic_ns = now
    probe.wall_budget_sec = 160.0
    probe.pending_topics = {'rgb'}
    probe.stop_gate = None
    probe.terminal_enabled = False
    probe.targets = [140.0]
    probe.target_index = 0
    probe.manifest = {}
    probe.checkpoint_calls = 0
    probe.frozen_calls = 0
    probe.events = []

    def checkpoint(cameras):
        probe.checkpoint_calls += 1
        return ['checkpoint']

    def finalize(reason):
        probe.frozen = True
        probe.frozen_calls += 1

    probe.checkpoint = checkpoint
    probe._finalize_missing_targets = finalize
    probe.capture_terminal = lambda cameras: None
    probe.archived_cameras = lambda: []
    probe._write_manifest = lambda: None
    probe._event = lambda event, **extra: probe.events.append((event, extra))
    for key, value in overrides.items():
        setattr(probe, key, value)
    return probe


class PollFastPathTest(unittest.TestCase):
    def test_no_work_skips_map_lock(self):
        probe = make_probe()
        self.assertIsNone(probe.poll_checkpoint())
        self.assertEqual(probe.map_lock.enters, 0)
        self.assertEqual(probe.checkpoint_calls, 0)

    def test_future_deadline_without_pending_skips_map_lock(self):
        probe = make_probe(common_deadline_ns=time.monotonic_ns() + 10 ** 9)
        self.assertIsNone(probe.poll_checkpoint())
        self.assertEqual(probe.map_lock.enters, 0)

    def test_frozen_without_deadline_skips_map_lock(self):
        probe = make_probe(frozen=True, pending_topics={'rgb', 'cloud'})
        self.assertIsNone(probe.poll_checkpoint())
        self.assertEqual(probe.map_lock.enters, 0)

    def test_deadline_still_locks_and_checkpoints(self):
        order = []

        def before():
            order.append('before_terminal')

        probe = make_probe(
            common_deadline_ns=time.monotonic_ns() - 1,
            before_terminal=before,
            pending_topics={'rgb', 'cloud'},
            map_lock=CountingLock(order=order),
        )
        self.assertEqual(probe.poll_checkpoint(), ['checkpoint'])
        self.assertEqual(probe.map_lock.enters, 1)
        self.assertEqual(probe.checkpoint_calls, 1)
        # D4_LOCK order: ingest join happens before the map lock is taken.
        self.assertEqual(order, ['before_terminal', 'lock'])

    def test_wall_budget_still_locks_and_freezes(self):
        probe = make_probe(
            ready_monotonic_ns=time.monotonic_ns() - 200 * 10 ** 9,
            wall_budget_sec=160.0,
        )
        self.assertEqual(probe.poll_checkpoint(), [])
        self.assertEqual(probe.map_lock.enters, 1)
        self.assertTrue(probe.frozen)
        self.assertEqual(probe.events[0][0], 'measurement_stopped')

    def test_pending_snapshot_still_locks_and_checkpoints(self):
        probe = make_probe(ready_monotonic_ns=time.monotonic_ns(),
                           pending_topics={'rgb', 'cloud'})
        self.assertEqual(probe.poll_checkpoint(), ['checkpoint'])
        self.assertEqual(probe.map_lock.enters, 1)
        self.assertEqual(probe.checkpoint_calls, 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
