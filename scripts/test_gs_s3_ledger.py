#!/usr/bin/env python3
"""GS-S3 targeted CPU regression for the FlowLedger WAL/NORMAL fix.

Checks, without a live ROS run and without touching a real attempt ledger:

1. the connection really runs in WAL + synchronous=NORMAL;
2. every event survives a write/read round trip byte-for-byte (stage,
   occurrence, monotonic_ns, payload details) and event_id stays contiguous;
3. concurrent writers still get a gap-free, duplicate-free ordered ledger;
4. the same per-event INSERT+commit is far cheaper than the default journal;
5. ``flow_integrity`` on the WAL ledger is identical to the in-memory rows
   (no counter, ordering or semantic drift).

Run:
  python scripts/test_gs_s3_ledger.py
"""
import json
import os
import sqlite3
import statistics
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from utils.tmr_flow import FlowLedger, SCHEMA, NS, flow_integrity  # noqa: E402


def _tmpdir(name):
    base = os.path.join(tempfile.gettempdir(), 'gs_s3_ledger')
    path = os.path.join(base, name + '_' + str(os.getpid()) + '_' + str(time.time_ns()))
    os.makedirs(path, exist_ok=True)
    return path


def _read_rows(path):
    db = sqlite3.connect('file:%s?mode=ro' % path, uri=True)
    rows = [json.loads(p) for (p,) in db.execute('SELECT payload FROM events ORDER BY event_id')]
    db.close()
    return rows


def _valid_chain():
    """One complete rgb occurrence chain accepted by ``flow_integrity``."""
    rows = []

    def add(stage, oid, t, **kw):
        rows.append(dict(schema=SCHEMA, event_id=len(rows) + 1, stage=stage,
                         occurrence_id=oid, monotonic_ns=int(t * NS),
                         clock='host_monotonic_ns', **kw))

    add('ready', None, 0.0)
    for i in range(4):
        oid = 'run:rgb:%d' % (i + 1)
        t = 6.0 + i
        add('source_published', oid, t - 0.01)
        add('rgb_received', oid, t)
        add('synced', oid, t + 0.01, topic='rgb')
        add('enqueued', oid, t + 0.02, topic='rgb')
        add('dequeued', oid, t + 0.03, topic='rgb')
        add('accept_train', oid, t + 0.04)
        add('selected', oid, t + 0.05, iteration=i + 1)
        token = 'step:%d' % (i + 1)
        selected_id = next(r['event_id'] for r in rows
                           if r['stage'] == 'selected' and r['occurrence_id'] == oid)
        add('optimizer_step_verified', None, t + 0.06, iteration=i + 1,
            step_token=token, changed=True, before_digest='before:%d' % i,
            after_digest='after:%d' % i,
            participant_occurrence_ids=[oid],
            selection_event_ids=[selected_id])
        verified_id = len(rows)
        add('optimizer_completed', oid, t + 0.07, iteration=i + 1,
            rgb_update_seq=i + 1, step_token=token,
            optimizer_verification_event_id=verified_id,
            participant_occurrence_ids=[oid], selection_event_ids=[selected_id],
            completion_evidence='cuda_event_synchronize',
            finite_loss=True, effective_gradient=True, map_epoch=i + 1)
    return rows


class FlowLedgerS3Test(unittest.TestCase):
    def test_pragma_wal_normal(self):
        directory = _tmpdir('pragma')
        ledger = FlowLedger(directory)
        self.assertEqual(ledger.db.execute('PRAGMA journal_mode').fetchone()[0].lower(), 'wal')
        self.assertEqual(int(ledger.db.execute('PRAGMA synchronous').fetchone()[0]), 1)
        ledger.close({})

    def test_round_trip_preserves_every_field(self):
        directory = _tmpdir('roundtrip')
        ledger = FlowLedger(directory, run_id='rt')
        written = []
        for i in range(200):
            row = ledger.event('rgb_received', 'rt:rgb:%d' % i,
                               at_ns=10 ** 15 + i, source_time=1.5 + i, extra_field=i)
            written.append(row)
        ledger.close({})
        got = _read_rows(os.path.join(directory, 'events.sqlite3'))
        # close() appends whole_card_sampling_summary + run_end.
        self.assertEqual(len(got), len(written) + 2)
        self.assertEqual([r['event_id'] for r in got], list(range(1, len(got) + 1)))
        for src, dst in zip(written, got):
            self.assertEqual(src['event_id'], dst['event_id'])
            self.assertEqual(src['stage'], dst['stage'])
            self.assertEqual(src['occurrence_id'], dst['occurrence_id'])
            self.assertEqual(src['monotonic_ns'], dst['monotonic_ns'])
            self.assertEqual(src['source_time'], dst['source_time'])
            self.assertEqual(src['extra_field'], dst['extra_field'])
        # events.jsonl carries the same rows.
        with open(os.path.join(directory, 'events.jsonl')) as stream:
            jsonl = [json.loads(line) for line in stream]
        self.assertEqual(jsonl, got)

    def test_concurrent_writers_no_loss_no_duplicate(self):
        directory = _tmpdir('concurrent')
        ledger = FlowLedger(directory, run_id='cc')
        threads, per_thread = 8, 250
        errors = []

        def worker(k):
            try:
                for i in range(per_thread):
                    ledger.event('rgb_received', 'cc:%d:%d' % (k, i),
                                 at_ns=10 ** 15 + k * 10 ** 6 + i)
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(repr(exc))

        workers = [threading.Thread(target=worker, args=(k,)) for k in range(threads)]
        t0 = time.perf_counter()
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        elapsed = time.perf_counter() - t0
        ledger.close({})
        got = _read_rows(os.path.join(directory, 'events.sqlite3'))
        self.assertEqual(errors, [])
        # close() appends whole_card_sampling_summary + run_end.
        self.assertEqual(len(got), threads * per_thread + 2)
        self.assertEqual([r['event_id'] for r in got], list(range(1, len(got) + 1)))
        keys = {(r['occurrence_id'], r['monotonic_ns']) for r in got
                if r.get('occurrence_id')}
        self.assertEqual(len(keys), threads * per_thread)
        # Sanity bound: WAL commits are sub-millisecond on this host.
        self.assertLess(elapsed / (threads * per_thread), 0.005)

    def test_wal_commit_is_far_cheaper_than_default(self):
        base = _tmpdir('cost')

        def run(mode, n):
            path = os.path.join(base, 'c_%s.sqlite3' % mode)
            if os.path.exists(path):
                os.remove(path)
            db = sqlite3.connect(path, check_same_thread=False)
            if mode == 'wal':
                db.execute('PRAGMA journal_mode=WAL')
                db.execute('PRAGMA synchronous=NORMAL')
            db.execute('CREATE TABLE IF NOT EXISTS events (event_id INTEGER PRIMARY KEY, '
                       'stage TEXT, occurrence_id TEXT, monotonic_ns INTEGER, payload TEXT)')
            samples = []
            for i in range(n):
                payload = json.dumps({'schema': SCHEMA, 'event_id': i + 1,
                                      'stage': 'rgb_received', 'monotonic_ns': i})
                t0 = time.perf_counter_ns()
                db.execute('INSERT INTO events VALUES(?,?,?,?,?)',
                           (i + 1, 'rgb_received', 'o:%d' % i, i, payload))
                db.commit()
                samples.append((time.perf_counter_ns() - t0) / 1e6)
            db.close()
            return statistics.mean(samples)

        default_ms = run('default', 150)
        wal_ms = run('wal', 150)
        self.assertLess(wal_ms * 5.0, default_ms,
                        'WAL mean %.4fms is not >=5x faster than default %.4fms'
                        % (wal_ms, default_ms))

    def test_integrity_matches_in_memory_rows(self):
        rows = _valid_chain()
        self.assertEqual(flow_integrity(rows)['errors'], [])
        self.assertEqual(flow_integrity(rows)['status'], 'complete')

        directory = _tmpdir('integrity')
        ledger = FlowLedger(directory, run_id='run')
        # Replay the same chain through the real ledger; the ledger owns event_id.
        for r in rows:
            details = {k: v for k, v in r.items()
                       if k not in ('schema', 'event_id', 'stage', 'occurrence_id',
                                    'monotonic_ns', 'clock')}
            ledger.event(r['stage'], r['occurrence_id'], at_ns=r['monotonic_ns'], **details)
        ledger.close({})
        got = _read_rows(os.path.join(directory, 'events.sqlite3'))
        # close() appends whole_card_sampling_summary + run_end.
        self.assertEqual(len(got), len(rows) + 2)
        self.assertEqual(flow_integrity(got)['errors'], [])
        self.assertEqual(flow_integrity(got)['status'], 'complete')
        # Same accounting as the in-memory rows.
        self.assertEqual(flow_integrity(got)['by_topic'], flow_integrity(rows)['by_topic'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
