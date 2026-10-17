#!/usr/bin/env python3
"""CPU behavior tests for the PF1 prefix/ready handshake (no ROS, no GPU).

Covers: normal prefix->ready->1x, delayed ready (no early release), ready
timeout, stale run id, duplicate ready releasing once, early EOF, shared origin
across topics with duplicate headers, and new-target parameterization.  Also
exercises the prefix chooser and the ready-marker round trip.
"""
import argparse
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

from pf1_handshake import handshake_exit_code  # noqa: E402
from utils.tmr_handshake import (  # noqa: E402
    BagMessageStream, BagRecord, PrefixReplayHandshake, HandshakeError, choose_prefix_end,
    build_manifest, write_ready_marker, poll_ready_marker, TOPIC_ORDER,
)


class FakeClock:
    def __init__(self, start=0.0):
        self.value = float(start)

    def __call__(self):
        return self.value

    def advance(self, dt):
        self.value += float(dt)


class Recorder:
    def __init__(self):
        self.published = []

    def __call__(self, record):
        self.published.append(record)


def make_records(rows):
    out = []
    for index, (topic, bag_time, header_time) in enumerate(rows):
        out.append(BagRecord(index=index, topic=topic, bag_time_sec=bag_time, header_time_sec=header_time))
    return out


RGB = '/rgb_img'
ODOM = '/aft_mapped_to_init'
CLOUD = '/cloud_registered'


def standard_prefix():
    return make_records([
        (CLOUD, 100.00, 100.00),
        (ODOM, 100.00, 100.00),
        (RGB, 100.02, 100.02),
    ])


def standard_remaining(offset=3):
    rows = [
        (CLOUD, 100.50, 100.50),
        (ODOM, 100.50, 100.50),
        (RGB, 101.00, 101.00),
    ]
    records = make_records(rows)
    for record in records:
        record.index += offset
    return records


class HandshakeTests(unittest.TestCase):
    def _machine(self, clock, recorder, remaining=None, **kw):
        prefix = standard_prefix()
        rem = standard_remaining() if remaining is None else remaining
        return PrefixReplayHandshake(prefix, rem, recorder, clock, run_id='runA', **kw)

    def test_normal_prefix_ready_1x(self):
        clock = FakeClock()
        rec = Recorder()
        machine = self._machine(clock, rec)
        self.assertEqual(machine.start(), 'waiting_ready')
        self.assertEqual([r.index for r in rec.published], [0, 1, 2])
        self.assertEqual(machine.on_ready('runA', now=clock.value), 'released')
        # At t=0 both remaining records sharing the base bag time are due.
        self.assertEqual([r.index for r in rec.published], [0, 1, 2, 3, 4])
        clock.advance(0.1)
        machine.tick()
        self.assertEqual(len(rec.published), 5)  # 3rd remaining due at +0.5
        clock.advance(0.4)
        machine.tick()
        self.assertEqual([r.index for r in rec.published], [0, 1, 2, 3, 4, 5])
        self.assertEqual(machine.phase, 'complete')

    def test_delayed_ready_no_early_release(self):
        clock = FakeClock()
        rec = Recorder()
        machine = self._machine(clock, rec)
        machine.start()
        for _ in range(20):
            clock.advance(0.5)
            machine.tick()
        self.assertEqual(len(rec.published), 3)  # only prefix, nothing released
        self.assertEqual(machine.phase, 'waiting_ready')
        machine.on_ready('runA', now=clock.value)
        self.assertGreater(len(rec.published), 3)

    def test_timeout_fails_without_release(self):
        clock = FakeClock()
        rec = Recorder()
        machine = self._machine(clock, rec, ready_timeout_sec=5.0)
        machine.start()
        clock.advance(5.1)
        machine.tick()
        self.assertEqual(machine.phase, 'failed')
        self.assertIn('timeout', machine.failure)
        self.assertEqual(len(rec.published), 3)
        self.assertFalse(machine.released)
        self.assertEqual(machine.on_ready('runA'), 'failed')

    def test_stale_run_id_ignored_then_match(self):
        clock = FakeClock()
        rec = Recorder()
        machine = self._machine(clock, rec)
        machine.start()
        self.assertEqual(machine.on_ready('old-run'), 'stale')
        self.assertEqual(len(rec.published), 3)
        self.assertFalse(machine.released)
        self.assertEqual(machine.on_ready('runA'), 'released')
        self.assertTrue(machine.released)

    def test_duplicate_ready_releases_once(self):
        clock = FakeClock()
        rec = Recorder()
        machine = self._machine(clock, rec)
        machine.start()
        self.assertEqual(machine.on_ready('runA'), 'released')
        first = list(rec.published)
        self.assertEqual(machine.on_ready('runA'), 'duplicate')
        self.assertEqual(machine.on_ready('runA'), 'duplicate')
        # No duplicate publications were emitted by the repeated signals.
        self.assertEqual(len(rec.published), len(first))
        clock.advance(100)
        machine.tick()
        # The remaining records were each published at most once.
        indices = [r.index for r in rec.published]
        self.assertEqual(len(indices), len(set(indices)))
        self.assertEqual(sorted(indices), list(range(6)))

    def test_early_eof_prefix_only_completes(self):
        clock = FakeClock()
        rec = Recorder()
        machine = PrefixReplayHandshake(standard_prefix(), [], rec, clock, run_id='runA')
        self.assertEqual(machine.start(), 'complete')
        self.assertEqual(len(rec.published), 3)
        self.assertEqual(machine.on_ready('runA'), 'duplicate')
        self.assertEqual(machine.phase, 'complete')

    def test_prefix_missing_topic_fails_init(self):
        rec = Recorder()
        bad_prefix = make_records([(RGB, 100.0, 100.0), (RGB, 100.02, 100.02)])
        with self.assertRaises(HandshakeError):
            PrefixReplayHandshake(bad_prefix, [], rec, FakeClock(), run_id='runA')

    def test_ready_ignored_before_start(self):
        rec = Recorder()
        machine = self._machine(FakeClock(), rec)
        self.assertEqual(machine.on_ready('runA'), 'ignored')
        self.assertEqual(machine.phase, 'created')

    def test_ready_strictly_after_deadline_before_tick_fails(self):
        # The flagged race: ready is observed after the deadline but handled
        # before tick().  No remaining input may be released on either path.
        clock = FakeClock()
        rec = Recorder()
        machine = self._machine(clock, rec, ready_timeout_sec=5.0)
        machine.start()
        clock.advance(5.5)
        self.assertEqual(machine.on_ready('runA', now=clock.value), 'failed')
        self.assertEqual(machine.phase, 'failed')
        self.assertFalse(machine.released)
        self.assertEqual(len(rec.published), 3)  # prefix only
        self.assertIn('timeout', machine.failure)

    def test_tick_before_ready_after_deadline_same_result(self):
        clock = FakeClock()
        rec = Recorder()
        machine = self._machine(clock, rec, ready_timeout_sec=5.0)
        machine.start()
        clock.advance(5.5)
        self.assertEqual(machine.tick(clock.value), 'failed')
        self.assertEqual(machine.on_ready('runA', now=clock.value), 'failed')
        self.assertFalse(machine.released)
        self.assertEqual(len(rec.published), 3)

    def test_ready_at_exact_deadline_releases(self):
        # Both paths compare with '>', so now == deadline is allowed identically.
        clock = FakeClock()
        rec = Recorder()
        machine = self._machine(clock, rec, ready_timeout_sec=5.0)
        machine.start()
        clock.advance(5.0)
        self.assertEqual(machine.on_ready('runA', now=clock.value), 'released')
        self.assertTrue(machine.released)
        self.assertGreater(len(rec.published), 3)
        self.assertEqual(machine.on_ready('runA', now=clock.value), 'duplicate')

    def test_ready_before_deadline_releases(self):
        clock = FakeClock()
        rec = Recorder()
        machine = self._machine(clock, rec, ready_timeout_sec=5.0)
        machine.start()
        clock.advance(4.999)
        self.assertEqual(machine.on_ready('runA', now=clock.value), 'released')
        self.assertTrue(machine.released)


class HandshakeExitCodeTests(unittest.TestCase):
    """The publisher main entry must fail when the handshake did not complete."""

    def test_complete_report_exits_zero(self):
        self.assertEqual(handshake_exit_code(
            dict(phase='complete', failure=None, released=True)), 0)

    def test_failed_or_incomplete_report_exits_nonzero(self):
        self.assertEqual(handshake_exit_code(
            dict(phase='failed', failure='ready timeout after 30.0s', released=False)), 1)
        self.assertEqual(handshake_exit_code(
            dict(phase='waiting_ready', failure=None, released=False)), 1)
        self.assertEqual(handshake_exit_code(
            dict(phase='complete', failure='late failure', released=True)), 1)
        self.assertEqual(handshake_exit_code(None), 1)


class CountingBag:
    """Minimal bag stand-in counting each payload yielded by ``read_messages``."""

    def __init__(self, messages):
        self._messages = list(messages)
        self.reads = 0
        self.closed = False

    def read_messages(self):
        # rosbag yields (topic, message, bag_time); only the payload is counted.
        for index, message in enumerate(self._messages):
            self.reads += 1
            yield '/fixture', message, float(index)

    def close(self):
        self.closed = True


class BagMessageStreamTests(unittest.TestCase):
    def test_prefix_only_then_sequential_release_and_eof(self):
        bag = CountingBag(['m%d' % i for i in range(20)])
        stream = BagMessageStream('memory.bag', open_reader=lambda path: bag)
        for index in range(8):          # startup prefix: 8 payloads, nothing more
            self.assertEqual(stream.take(index), 'm%d' % index)
        self.assertEqual(stream.read_count, 8)
        self.assertEqual(bag.reads, 8)  # waiting for ready reads no further payload
        for index in range(8, 20):      # release: one read per index, in order
            self.assertEqual(stream.take(index), 'm%d' % index)
        self.assertEqual(bag.reads, 20)
        self.assertEqual(stream.read_count, 20)
        with self.assertRaises(EOFError):
            stream.take(20)
        stream.close()
        self.assertTrue(bag.closed)

    def test_skip_and_replay_rejected(self):
        bag = CountingBag(['a', 'b', 'c'])
        stream = BagMessageStream('memory.bag', open_reader=lambda path: bag)
        with self.assertRaises(ValueError):
            stream.take(1)              # skip ahead
        self.assertEqual(stream.take(0), 'a')
        with self.assertRaises(ValueError):
            stream.take(0)              # replay of an already-read index
        self.assertEqual(stream.take(1), 'b')
        self.assertEqual(bag.reads, 2)

    def test_handshake_publisher_streams_prefix_then_release_in_order(self):
        # Integration through the real state machine publish callback.
        bag = CountingBag(['m%d' % i for i in range(10)])
        stream = BagMessageStream('memory.bag', open_reader=lambda path: bag)
        prefix = make_records([
            (CLOUD, 100.0, 100.0), (ODOM, 100.0, 100.0), (RGB, 100.02, 100.02),
            (CLOUD, 100.1, 100.1), (ODOM, 100.1, 100.1), (RGB, 100.12, 100.12),
            (CLOUD, 100.2, 100.2), (ODOM, 100.2, 100.2),
        ])
        remaining = make_records([(RGB, 100.5, 100.5), (CLOUD, 100.5, 100.5)])
        for record in remaining:
            record.index += len(prefix)
        published = []

        def publish(record):
            published.append((record.index, stream.take(record.index)))

        clock = FakeClock()
        machine = PrefixReplayHandshake(prefix, remaining, publish, clock, run_id='runA')
        machine.start()
        self.assertEqual([index for index, _ in published], list(range(8)))
        self.assertEqual(bag.reads, 8)          # only the prefix while waiting
        self.assertEqual(machine.phase, 'waiting_ready')
        self.assertEqual(machine.on_ready('runA', now=clock.value), 'released')
        self.assertEqual([index for index, _ in published], list(range(10)))
        self.assertEqual(bag.reads, 10)
        self.assertEqual(len({index for index, _ in published}), 10)  # no leak/dup
        stream.close()


class ManifestTests(unittest.TestCase):
    def test_shared_origin_and_duplicate_headers(self):
        records = make_records([
            (CLOUD, 10.0, 10.0),
            (CLOUD, 10.0, 10.0),          # duplicate header
            (CLOUD, 10.0, 9.0),           # nonmonotonic header
            (ODOM, 10.2, 10.2),
            (RGB, 10.4, 10.4),
            (RGB, 130.0, 130.0),
        ])
        manifest = build_manifest(records, bag_path='mem', bag_sha256='x',
                                  bag_size_bytes=1, targets_sec=(120.0, 140.0))
        # Shared origin is the earliest first-record across topics (cloud 10.0).
        self.assertAlmostEqual(manifest['publication_origin_sec'], 10.0)
        self.assertEqual(manifest['topics']['cloud']['header_duplicate'], 1)
        self.assertEqual(manifest['topics']['cloud']['header_nonmonotonic'], 1)
        # rgb reaches 120 but not 140; cloud/odom do not reach 120.
        self.assertTrue(manifest['target_alignment']['120']['rgb'])
        self.assertFalse(manifest['target_alignment']['140']['rgb'])
        self.assertFalse(manifest['target_alignment']['120']['cloud'])

    def test_target_parameterization(self):
        records = make_records([
            (CLOUD, 0.0, 0.0), (ODOM, 0.0, 0.0), (RGB, 0.02, 0.02),
            (RGB, 60.0, 60.0),
        ])
        m1 = build_manifest(records, bag_path='m', targets_sec=(120.0, 140.0))
        m2 = build_manifest(records, bag_path='m', targets_sec=(50.0, 55.0))
        self.assertEqual(sorted(m1['target_alignment'].keys()), ['120', '140'])
        self.assertEqual(sorted(m2['target_alignment'].keys()), ['50', '55'])
        self.assertFalse(m1['target_alignment']['120']['rgb'])
        self.assertTrue(m2['target_alignment']['50']['rgb'])
        self.assertTrue(m2['target_alignment']['55']['rgb'])

    def test_prefix_chooser_count_margin_and_ceiling(self):
        records = make_records([
            (CLOUD, 0.0, 0.0), (ODOM, 0.0, 0.0), (RGB, 0.02, 0.02),
            (CLOUD, 0.10, 0.10), (ODOM, 0.10, 0.10), (RGB, 0.12, 0.12),
            (CLOUD, 3.00, 3.00),
        ])
        chosen = choose_prefix_end(records, ceiling_sec=2.0, min_counts={'rgb': 2, 'odom': 2, 'cloud': 2})
        self.assertEqual(chosen['end_record_index'], 5)
        self.assertTrue(chosen['initialization_ok'])
        capped = choose_prefix_end(records, ceiling_sec=0.05, min_counts={'rgb': 1, 'odom': 1, 'cloud': 1})
        self.assertLessEqual(records[capped['end_record_index']].bag_time_sec, 0.05)

    def test_ready_marker_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(poll_ready_marker(tmp, 'runA'))
            write_ready_marker(tmp, 'runA', monotonic_ns=123, wall_sec=1.0)
            self.assertEqual(poll_ready_marker(tmp, 'runA'), 'runA')
            self.assertIsNone(poll_ready_marker(tmp, 'runB'))
            self.assertEqual(poll_ready_marker(tmp), 'runA')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default='')
    args, _ = parser.parse_known_args()
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, 'test_results.json'), 'w') as stream:
            json.dump(dict(testsRun=result.testsRun, failures=len(result.failures),
                           errors=len(result.errors), skipped=len(result.skipped)), stream, indent=2)
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == '__main__':
    main()
