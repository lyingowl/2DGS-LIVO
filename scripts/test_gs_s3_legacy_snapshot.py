#!/usr/bin/env python3
"""GS-S3 CPU regression: legacy dynamic-voxel snapshot only when needed.

Proves that with ``publish_dynamic_voxels=false`` and a non-log iteration the
legacy tail does not call ``_publish_dynamic_voxel_snapshot`` and therefore
does not take the shared dynamic-voxel/Gaussian lock; a real publish or a
loss-row iteration still calls it.  Also checks that the ordered map's lazy
confirmation trim gives identical ``confirmed_with_evidence``/``contains``
results with or without the intermediate reads.

No ROS master, GPU, training or rendering is started.
"""
import sys
import threading
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts/audit_geom_gate/rostub'), str(ROOT)]

import train_slam as ts


class CountingLock:
    def __init__(self):
        self.enters = 0
        self._lock = threading.RLock()

    def __enter__(self):
        self.enters += 1
        self._lock.acquire()
        return self

    def __exit__(self, *exc):
        self._lock.release()
        return False


def fake_snapshot(record):
    def snapshot(**kwargs):
        record.append(kwargs)
        return dict(confirmed_cells=7,
                    source_to_publish_latency_sec=0.0123,
                    frontend_clock_safe=1,
                    gate_reason='ok')
    return snapshot


def make_map_and_clock(observations=(1.0, 1.5), base=None):
    clock_domain = ts.PROCESS_CLOCK_DOMAIN
    voxel_map = ts.DynamicVoxelMap(
        voxel_size=0.1, min_hits=2, max_age_sec=10.0,
        min_observation_dt=0.01, observation_window_sec=2.0,
        ordered=True, clock_domain=clock_domain,
        expected_stream_id='stream', pair_max_dt_sec=0.1)
    base = time.monotonic_ns() if base is None else int(base)
    points = np.array([[0.05, 0.05, 0.05]], dtype=np.float32)
    for index, source_ts in enumerate(observations):
        evidence = dict(
            evidence_id='e%d' % index,
            recv_mono_ns=base + index * 1_000_000,
            clock_domain=clock_domain,
            source_ts=source_ts,
            stream_id='stream',
            pair_source_ts=source_ts,
            pair_max_dt_sec=0.1)
        assert voxel_map.update(points, source_ts, evidence=evidence)
    return voxel_map, base


SNAPSHOT_KWARGS = dict(
    last_stamp=[0.0], max_publish_age_sec=0.1, frame_id='camera_init',
    clock_domain=ts.PROCESS_CLOCK_DOMAIN, offline_replay_dir='',
    svc_runtime_probe=None, logwarn=None)


class LegacySnapshotTest(unittest.TestCase):
    def test_publish_off_and_log_not_due_skips_snapshot(self):
        calls = []
        lock = CountingLock()
        fields = ts._legacy_dynamic_voxel_log_fields(
            dynamic_voxel_map=None, dynamic_voxel_lock=lock, publisher=None,
            iteration=5, publish_interval=1, loss_log_interval=10,
            snapshot_fn=fake_snapshot(calls))
        self.assertEqual(fields, (0, 0.0, 0, None))
        self.assertEqual(calls, [])
        self.assertEqual(lock.enters, 0)

    def test_log_due_calls_snapshot_without_publisher(self):
        calls = []
        lock = CountingLock()
        fields = ts._legacy_dynamic_voxel_log_fields(
            dynamic_voxel_map=None, dynamic_voxel_lock=lock, publisher=None,
            iteration=10, publish_interval=1, loss_log_interval=10,
            snapshot_fn=fake_snapshot(calls))
        self.assertEqual(fields, (7, 0.0123, 1, 'ok'))
        self.assertEqual(len(calls), 1)
        self.assertIsNone(calls[0]['publisher'])
        self.assertEqual(calls[0]['iteration'], 10)

    def test_publish_due_calls_snapshot_with_publisher(self):
        calls = []
        publisher = object()
        fields = ts._legacy_dynamic_voxel_log_fields(
            dynamic_voxel_map=None, dynamic_voxel_lock=CountingLock(),
            publisher=publisher, iteration=6, publish_interval=2,
            loss_log_interval=10, snapshot_fn=fake_snapshot(calls))
        self.assertEqual(fields, (7, 0.0123, 1, 'ok'))
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0]['publisher'], publisher)

    def test_publish_on_non_publish_non_log_skips_snapshot(self):
        calls = []
        fields = ts._legacy_dynamic_voxel_log_fields(
            dynamic_voxel_map=None, dynamic_voxel_lock=CountingLock(),
            publisher=object(), iteration=7, publish_interval=2,
            loss_log_interval=10, snapshot_fn=fake_snapshot(calls))
        self.assertEqual(fields, (0, 0.0, 0, None))
        self.assertEqual(calls, [])

    def test_real_log_due_reads_under_lock_and_matches_direct_call(self):
        voxel_map, base = make_map_and_clock()
        lock = CountingLock()
        publish_clock = lambda: base + 1_000_000
        kwargs = dict(SNAPSHOT_KWARGS)
        kwargs['publish_clock'] = publish_clock
        fields = ts._legacy_dynamic_voxel_log_fields(
            dynamic_voxel_map=voxel_map, dynamic_voxel_lock=lock,
            publisher=None, iteration=10, publish_interval=1,
            loss_log_interval=10, **kwargs)
        self.assertEqual(lock.enters, 1)
        self.assertEqual(fields[0], 1)
        self.assertEqual(fields[2], 1)
        direct = ts._publish_dynamic_voxel_snapshot(
            dynamic_voxel_map=voxel_map, dynamic_voxel_lock=CountingLock(),
            publisher=None, iteration=10, publish_clock=publish_clock,
            **SNAPSHOT_KWARGS)
        self.assertEqual(fields[0], int(direct['confirmed_cells']))
        self.assertEqual(fields[1], float(direct['source_to_publish_latency_sec']))
        self.assertEqual(fields[2], int(direct['frontend_clock_safe']))

    def test_real_not_due_does_not_take_lock(self):
        voxel_map, _ = make_map_and_clock()
        lock = CountingLock()
        fields = ts._legacy_dynamic_voxel_log_fields(
            dynamic_voxel_map=voxel_map, dynamic_voxel_lock=lock,
            publisher=None, iteration=5, publish_interval=1,
            loss_log_interval=10, **SNAPSHOT_KWARGS)
        self.assertEqual(fields, (0, 0.0, 0, None))
        self.assertEqual(lock.enters, 0)

    def test_ordered_lazy_trim_equivalence(self):
        points = np.array([[0.05, 0.05, 0.05]], dtype=np.float32)

        def build():
            voxel_map, _ = make_map_and_clock()
            return voxel_map

        # A: intermediate confirmation/contains reads before the final log.
        a = build()
        a.confirmed_with_evidence(3.0)
        a.contains(points, 3.0)
        a.confirmed_with_evidence(3.6)
        a_centres, a_conf, a_ages, a_evidence = a.confirmed_with_evidence(3.6)
        a_contains = a.contains(points, 3.6)

        # B: no intermediate reads at all.
        b = build()
        b_centres, b_conf, b_ages, b_evidence = b.confirmed_with_evidence(3.6)
        b_contains = b.contains(points, 3.6)

        self.assertEqual(a_centres.shape, b_centres.shape)
        np.testing.assert_array_equal(a_centres, b_centres)
        np.testing.assert_array_equal(a_conf, b_conf)
        np.testing.assert_array_equal(a_ages, b_ages)
        self.assertEqual(len(a_evidence), len(b_evidence))
        np.testing.assert_array_equal(a_contains, b_contains)
        # At 3.6 both observations (1.0, 1.5) are older than now-window=1.6.
        self.assertEqual(a_centres.shape[0], 0)
        self.assertFalse(bool(a_contains.any()))

    def test_ordered_confirm_still_true_inside_window(self):
        voxel_map, _ = make_map_and_clock()
        centres, _, _, evidence = voxel_map.confirmed_with_evidence(3.0)
        self.assertEqual(centres.shape[0], 1)
        self.assertEqual(len(evidence), 1)
        self.assertTrue(bool(voxel_map.contains(
            np.array([[0.05, 0.05, 0.05]], dtype=np.float32), 3.0)[0]))

    def test_ordered_mid_read_nonempty_equivalence(self):
        """Both final confirmed and contains must be non-empty.

        Observations at 0.5/1.0/1.5/2.0, window 2.0.  The mid-read at 2.6
        trims only 0.5; the final read at 3.1 trims 0.5/1.0 and leaves
        [1.5, 2.0] (>= min_hits=2), so the final result is non-empty on both
        the mid-read and no-read maps.
        """
        points = np.array([[0.05, 0.05, 0.05]], dtype=np.float32)
        observations = (0.5, 1.0, 1.5, 2.0)
        base = time.monotonic_ns()

        a, _ = make_map_and_clock(observations, base=base)
        mid_centres, _, _, _ = a.confirmed_with_evidence(2.6)
        self.assertEqual(mid_centres.shape[0], 1)  # 0.5 trimmed, still confirmed
        a.contains(points, 2.6)
        a_centres, a_conf, a_ages, a_evidence = a.confirmed_with_evidence(3.1)
        a_contains = a.contains(points, 3.1)

        b, _ = make_map_and_clock(observations, base=base)
        b_centres, b_conf, b_ages, b_evidence = b.confirmed_with_evidence(3.1)
        b_contains = b.contains(points, 3.1)

        self.assertEqual(a_centres.shape[0], 1)
        self.assertEqual(b_centres.shape[0], 1)
        np.testing.assert_array_equal(a_centres, b_centres)
        np.testing.assert_array_equal(a_conf, b_conf)
        np.testing.assert_array_equal(a_ages, b_ages)
        self.assertEqual(len(a_evidence), 1)
        self.assertEqual(len(b_evidence), 1)
        self.assertEqual(a_evidence, b_evidence)
        np.testing.assert_array_equal(a_contains, b_contains)
        self.assertTrue(bool(a_contains[0]))
        self.assertTrue(bool(b_contains[0]))
        # Both maps keep exactly the two observations inside the final window.
        key = (0, 0, 0)
        self.assertEqual(a.cells[key]['observation_ts'], [1.5, 2.0])
        self.assertEqual(b.cells[key]['observation_ts'], [1.5, 2.0])


if __name__ == '__main__':
    unittest.main(verbosity=2)
