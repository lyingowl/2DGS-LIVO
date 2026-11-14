#!/usr/bin/env python3
"""GS-S3 targeted CPU check: cost of one R4 ledger event (INSERT+commit).

This reproduces exactly the write pattern of ``utils.tmr_flow.FlowLedger.event``
(same schema, same statement, same per-event ``commit()``) and compares the
current default pragmas with WAL + synchronous=NORMAL, which the S3 fix applies.
It writes only inside the directory given by ``--out-dir`` (a temporary
directory is fine); it never touches a real attempt ledger.

Run:
  python scripts/gs_s3_ledger_cost.py --out-dir /tmp/opencode/gs_s3_ledger
"""
import argparse
import json
import os
import sqlite3
import statistics
import time


def _run(mode, directory, n):
    path = os.path.join(directory, 'cost_%s.sqlite3' % mode)
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path, check_same_thread=False)
    if mode == 'wal_normal':
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA synchronous=NORMAL')
    db.execute('CREATE TABLE IF NOT EXISTS events (event_id INTEGER PRIMARY KEY, '
               'stage TEXT, occurrence_id TEXT, monotonic_ns INTEGER, payload TEXT)')
    samples = []
    for i in range(n):
        row = dict(schema='tmr-r4-flow-v1', event_id=i + 1, stage='rgb_received',
                   occurrence_id='run:rgb:%d' % i, monotonic_ns=time.monotonic_ns(),
                   clock='host_monotonic_ns', source_time=0.0)
        t0 = time.perf_counter_ns()
        db.execute('INSERT INTO events VALUES(?,?,?,?,?)',
                   (i + 1, row['stage'], row['occurrence_id'], row['monotonic_ns'],
                    json.dumps(row, allow_nan=False)))
        db.commit()
        samples.append((time.perf_counter_ns() - t0) / 1e6)
    total = sum(samples)
    db.close()
    return dict(mode=mode, n=n, total_sec=total / 1000.0,
                mean_ms=statistics.mean(samples),
                p50_ms=statistics.median(samples),
                p95_ms=sorted(samples)[int(len(samples) * 0.95) - 1],
                max_ms=max(samples))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--n', type=int, default=300)
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    results = [_run('default', args.out_dir, args.n),
               _run('wal_normal', args.out_dir, args.n)]
    out = dict(note='one INSERT + commit per event, same statement as FlowLedger.event',
               results=results)
    with open(os.path.join(args.out_dir, 'ledger_cost.json'), 'w') as stream:
        json.dump(out, stream, indent=2, sort_keys=True)
        stream.write('\n')
    for r in results:
        print('%-11s n=%d mean=%.3fms p50=%.3fms p95=%.3fms max=%.3fms total=%.2fs'
              % (r['mode'], r['n'], r['mean_ms'], r['p50_ms'], r['p95_ms'],
                 r['max_ms'], r['total_sec']))


if __name__ == '__main__':
    main()
