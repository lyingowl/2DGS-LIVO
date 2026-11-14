#!/usr/bin/env python3
"""GS-S3 read-only ledger analysis: admission continuity and per-iteration timing.

Usage:
  python scripts/gs_s3_analyze.py --r4 <attempt>/ctl_s0/r4/events.sqlite3 \
      --loss-log <attempt>/ctl_s0/model/loss_log.csv \
      --out <dir>/ledger.json

Only reads the R4 SQLite ledger (and, optionally, the existing loss_log.csv).
It never writes into an attempt.
"""
import argparse
import collections
import json
import sqlite3


def _rows(path):
    db = sqlite3.connect('file:%s?mode=ro' % path, uri=True)
    rows = [json.loads(p) for (p,) in db.execute('SELECT payload FROM events ORDER BY event_id')]
    db.close()
    return rows


def _pct(values, q):
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[idx]


def admission(rows, ready_ns):
    """5 s bins for every RGB/odom stage, per-topic watermarks and max gaps."""
    stages = ('rgb_received', 'odom_received', 'synced', 'enqueued', 'dequeued',
              'accept_train', 'accept_test', 'policy_reject', 'sync_observation_lost',
              'flush', 'drop_full')
    bins = collections.defaultdict(lambda: collections.Counter())
    for r in rows:
        stage = r['stage']
        if stage not in stages:
            continue
        if stage in ('synced', 'enqueued', 'dequeued', 'flush', 'drop_full',
                     'policy_reject', 'sync_observation_lost') and r.get('topic') not in (None, 'rgb'):
            # cloud rows share these stage names; keep RGB only for the RGB table
            continue
        b = int((r['monotonic_ns'] - ready_ns) / 1e9 // 5) * 5
        bins[b][stage] += 1
    table = [dict(bin_start_sec=b, **bins[b]) for b in sorted(bins)]

    def times(stage, topic=None):
        out = []
        for r in rows:
            if r['stage'] != stage:
                continue
            if topic is not None and r.get('topic') != topic:
                continue
            out.append(r['monotonic_ns'])
        return sorted(out)

    def gaps(ts):
        if len(ts) < 2:
            return None
        return max((b - a) / 1e9 for a, b in zip(ts, ts[1:]))

    rgb_recv = times('rgb_received')
    synced = times('synced', 'rgb')
    enq = times('enqueued', 'rgb')
    deq = times('dequeued', 'rgb')
    acc = times('accept_train')
    done = times('optimizer_completed')

    # Source clock base: earliest observed source_time across all stages, so the
    # watermark is "seconds of source stream processed" and needs no hard-coded
    # absolute epoch.
    source_all = [r['source_time'] for r in rows if r.get('source_time')]
    source_base = min(source_all) if source_all else 0.0

    def source_progress(stage):
        vals = [r['source_time'] for r in rows
                if r['stage'] == stage and r.get('source_time')]
        return None if not vals else max(vals) - source_base

    return dict(
        counts={s: len(times(s, 'rgb' if s in ('synced', 'enqueued', 'dequeued') else None))
                for s in stages},
        five_sec_bins=table,
        max_gap_sec=dict(rgb_received=gaps(rgb_recv), synced_rgb=gaps(synced),
                         enqueued_rgb=gaps(enq), dequeued_rgb=gaps(deq),
                         accept_train=gaps(acc), optimizer_completed=gaps(done)),
        first_last_ready_relative_sec={
            s: [round((t[0] - ready_ns) / 1e9, 3), round((t[-1] - ready_ns) / 1e9, 3)]
            for s, t in (('rgb_received', rgb_recv), ('synced_rgb', synced),
                         ('enqueued_rgb', enq), ('dequeued_rgb', deq),
                         ('accept_train', acc), ('optimizer_completed', done))},
        source_progress_max_sec={
            s: source_progress(s)
            for s in ('rgb_received', 'odom_received', 'synced', 'accept_train',
                      'optimizer_completed')},
        source_base=source_base,
    )


def iteration_timing(rows, ready_ns, window_ns):
    """Disjoint host-monotonic spans across one selection interval.

    Submit-pipeline stages carry ``token`` = ``iter:N``; completion stages carry
    ``step_token``. Both also carry ``iteration``, so the two halves are joined
    by iteration and the selection parent is resolved by ``selection_event_ids``.
    """
    ev = collections.defaultdict(dict)
    for r in rows:
        stage = r['stage']
        if stage in ('selected', 'state_captured', 'optimizer_submit_request',
                     'optimizer_lock_acquired', 'optimizer_sync_completed',
                     'optimizer_step_verified', 'optimizer_step_submitted',
                     'optimizer_completed', 'resources'):
            ev[stage][r['event_id']] = r
    sel = sorted(ev['selected'].values(), key=lambda r: r['monotonic_ns'])

    def by_iter(stage):
        out = {}
        for r in ev[stage].values():
            it = r.get('iteration')
            if it is None and isinstance(r.get('token'), str) and r['token'].startswith('iter:'):
                try:
                    it = int(r['token'].split(':', 1)[1])
                except ValueError:
                    it = None
            if it is not None:
                out[it] = r
        return out

    req = by_iter('optimizer_submit_request')
    lock = by_iter('optimizer_lock_acquired')
    sync = by_iter('optimizer_sync_completed')
    sub = by_iter('optimizer_step_submitted')
    ver = by_iter('optimizer_step_verified')
    comp = by_iter('optimizer_completed')

    # Map each selection event to the completion that names it as parent.
    by_parent = {}
    for r in ev['optimizer_completed'].values():
        for pid in (r.get('selection_event_ids') or []):
            by_parent[pid] = r
    per = []
    for idx, s in enumerate(sel):
        c = by_parent.get(s['event_id'])
        nxt = sel[idx + 1]['monotonic_ns'] if idx + 1 < len(sel) else None
        if c is None:
            per.append(dict(selection_event_id=s['event_id'],
                            iteration=s.get('iteration'), completed=False,
                            loop_to_next_selected_sec=(None if nxt is None
                                                       else (nxt - s['monotonic_ns']) / 1e9)))
            continue
        it = c.get('iteration')
        r_ = req.get(it)
        l_ = lock.get(it)
        b_ = sub.get(it)
        y_ = sync.get(it)
        # Operation timestamps are the true instants; event monotonic_ns is the
        # instant the event was recorded (after the operation completed).
        req_t = r_.get('request_monotonic_ns') if r_ else None
        acq_t = l_.get('acquire_monotonic_ns') if l_ else None
        sub_t = b_.get('submit_monotonic_ns') if b_ else None
        sel_t = s['monotonic_ns']
        cmp_t = c['monotonic_ns']
        sync_t = y_.get('completion_monotonic_ns') if y_ else None
        d = dict(selection_event_id=s['event_id'], iteration=s.get('iteration'),
                 step_token=c.get('step_token'), completed=True,
                 selected_to_submit_request_sec=(None if req_t is None
                                                 else (req_t - sel_t) / 1e9),
                 submit_request_to_lock_acquired_sec=(None if acq_t is None or req_t is None
                                                      else (acq_t - req_t) / 1e9),
                 lock_acquired_to_submit_sec=(None if sub_t is None or acq_t is None
                                              else (sub_t - acq_t) / 1e9),
                 submit_to_completed_event_sec=(None if sub_t is None
                                                else (cmp_t - sub_t) / 1e9),
                 submit_to_sync_completed_sec=(None if sync_t is None or sub_t is None
                                               else (sync_t - sub_t) / 1e9),
                 selected_to_completed_sec=(cmp_t - sel_t) / 1e9,
                 completed_to_next_selected_sec=(None if nxt is None
                                                 else (nxt - cmp_t) / 1e9),
                 interval_sec=(None if nxt is None else (nxt - sel_t) / 1e9),
                 selection_in_window=bool(window_ns[0] <= sel_t < window_ns[1]))
        per.append(d)

    fields = ('selected_to_submit_request_sec', 'submit_request_to_lock_acquired_sec',
              'lock_acquired_to_submit_sec', 'submit_to_completed_event_sec',
              'submit_to_sync_completed_sec', 'selected_to_completed_sec',
              'completed_to_next_selected_sec')
    summary = {}
    for f in fields:
        vals = [p[f] for p in per if p.get(f) is not None and p.get('selection_in_window')]
        summary[f] = dict(n=len(vals), mean=None if not vals else sum(vals) / len(vals),
                          p50=_pct(vals, .5), p90=_pct(vals, .9), max=None if not vals else max(vals))
    return dict(per_selection=per, summary=summary,
                semantics='all spans are disjoint host-monotonic deltas between '
                          'operation instants; completed_to_next_selected covers the '
                          'loop tail (R4 emits, R3/lifecycle, logging, stop gate, '
                          'metrics) and is not double counted; interval_sec is the '
                          'selected-to-next-selected wall interval')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--r4', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--window-start-sec', type=float, default=5.0)
    ap.add_argument('--window-end-sec', type=float, default=None)
    args = ap.parse_args()
    rows = _rows(args.r4)
    ready = next(r for r in rows if r['stage'] == 'ready')['monotonic_ns']
    stops = [r['monotonic_ns'] for r in rows if r['stage'] == 'measurement_stop']
    end = next(r for r in rows if r['stage'] == 'run_end')['monotonic_ns']
    finish = min([end] + stops)
    if args.window_end_sec is not None:
        finish = min(finish, ready + int(args.window_end_sec * 1e9))
    start = ready + int(args.window_start_sec * 1e9)
    out = dict(r4=args.r4, ready_ns=ready,
               window=dict(start_sec=args.window_start_sec,
                           end_ready_relative_sec=(finish - ready) / 1e9,
                           window_sec=(finish - start) / 1e9),
               admission=admission(rows, ready),
               iteration=iteration_timing(rows, ready, (start, finish)))
    comps = [r['monotonic_ns'] for r in rows
             if r['stage'] == 'optimizer_completed' and start <= r['monotonic_ns'] < finish]
    out['effective_completions'] = dict(
        ready_to_end=sum(1 for r in rows if r['stage'] == 'optimizer_completed'
                         and ready <= r['monotonic_ns'] < finish),
        in_window=len(comps),
        window_sec=(finish - start) / 1e9,
        iter_per_sec=(len(comps) / ((finish - start) / 1e9)) if finish > start else None)
    run_end = next(r for r in rows if r['stage'] == 'run_end')
    out['ledger_hook_sec'] = (run_end.get('hook_elapsed_ns') or 0) / 1e9
    out['ledger_events'] = len(rows)
    out['ledger_hook_per_event_ms'] = ((run_end.get('hook_elapsed_ns') or 0) / 1e9
                                       / len(rows) * 1000.0)
    with open(args.out, 'w') as stream:
        json.dump(out, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps(dict(effective_completions=out['effective_completions'],
                          ledger_hook_sec=out['ledger_hook_sec'],
                          ledger_hook_per_event_ms=out['ledger_hook_per_event_ms'],
                          max_gap_sec=out['admission']['max_gap_sec']), indent=2))


if __name__ == '__main__':
    main()
