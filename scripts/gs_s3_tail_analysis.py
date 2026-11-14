#!/usr/bin/env python3
"""GS-S3 read-only tail grouping inside the single verified run window.

The completed->next-selected tail is split by whether an R4 ``resources``
event falls inside it (the 1 Hz whole-card sample).  The same rows are linked
to the R3 ``optimizer_completed`` event by iteration, so the R4 completion ->
R3 completion -> next selection pieces are reported separately instead of
charging the whole tail to R3.

Outputs JSON + CSV only; no training, ROS, GPU or rendering is started.
"""
import argparse
import csv
import json
import sqlite3
from collections import Counter
from pathlib import Path


def _r4_rows(path):
    db = sqlite3.connect('file:%s?mode=ro' % path, uri=True)
    rows = [json.loads(p) for (p,) in
            db.execute('SELECT payload FROM events ORDER BY event_id')]
    db.close()
    return rows


def _r3_rows(path):
    rows = []
    with open(path) as stream:
        for line in stream:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _pct(values, q):
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[idx]


def _stats(values):
    if not values:
        return dict(n=0, mean=None, p50=None, p90=None, min=None, max=None)
    return dict(n=len(values), mean=sum(values) / len(values),
                p50=_pct(values, .5), p90=_pct(values, .9),
                min=min(values), max=max(values))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--r4', required=True)
    ap.add_argument('--r3-events', required=True)
    ap.add_argument('--loss-log', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--csv', required=True)
    ap.add_argument('--window-start-sec', type=float, default=5.0)
    args = ap.parse_args()

    rows = _r4_rows(args.r4)
    ready = next(r for r in rows if r['stage'] == 'ready')['monotonic_ns']
    stops = [r['monotonic_ns'] for r in rows if r['stage'] == 'measurement_stop']
    run_end = next(r for r in rows if r['stage'] == 'run_end')['monotonic_ns']
    finish = min([run_end] + stops)
    start = ready + int(args.window_start_sec * 1e9)

    selected = sorted((r for r in rows if r['stage'] == 'selected'),
                      key=lambda r: r['monotonic_ns'])
    completed = {r['event_id']: r for r in rows
                 if r['stage'] == 'optimizer_completed'}
    by_parent = {}
    for r in completed.values():
        for pid in (r.get('selection_event_ids') or []):
            by_parent[pid] = r
    resources = sorted(r['monotonic_ns'] for r in rows
                       if r['stage'] == 'resources')
    preview = sorted(r['monotonic_ns'] for r in rows
                     if r['stage'] in ('preview_render_completed',
                                       'preview_published'))
    selected_ns = [r['monotonic_ns'] for r in selected]

    r3_completion = {}
    for r in _r3_rows(args.r3_events):
        if r.get('event') != 'optimizer_completed':
            continue
        iteration = r.get('iteration')
        t = r.get('completion_monotonic_ns', r.get('monotonic_ns'))
        if iteration is not None and t is not None:
            r3_completion[int(iteration)] = int(t)

    loss_iterations = set()
    with open(args.loss_log) as stream:
        for row in csv.DictReader(stream):
            try:
                loss_iterations.add(int(row['iteration']))
            except (KeyError, TypeError, ValueError):
                pass

    per = []
    for idx, sel in enumerate(selected):
        if idx + 1 >= len(selected):
            continue
        nxt = selected_ns[idx + 1]
        sel_t = sel['monotonic_ns']
        if not (start <= sel_t < finish):
            continue
        comp = by_parent.get(sel['event_id'])
        if comp is None:
            continue
        cmp_t = comp['monotonic_ns']
        tail = (nxt - cmp_t) / 1e9
        if tail < 0:
            continue
        resources_in_tail = sum(1 for t in resources if cmp_t < t <= nxt)
        preview_in_tail = sum(1 for t in preview if cmp_t < t <= nxt)
        iteration = comp.get('iteration', sel.get('iteration'))
        r3_t = r3_completion.get(int(iteration)) if iteration is not None else None
        per.append(dict(
            iteration=iteration,
            selected_ns=sel_t,
            completed_ns=cmp_t,
            next_selected_ns=nxt,
            tail_sec=tail,
            resources_in_tail=resources_in_tail,
            preview_in_tail=preview_in_tail,
            loss_logged=int(iteration in loss_iterations) if iteration is not None else 0,
            r4_to_r3_completion_sec=(None if r3_t is None else (r3_t - cmp_t) / 1e9),
            r3_completion_to_next_selected_sec=(None if r3_t is None
                                                else (nxt - r3_t) / 1e9),
        ))

    with_res = [p for p in per if p['resources_in_tail']]
    without_res = [p for p in per if not p['resources_in_tail']]
    logged = [p for p in per if p['loss_logged']]
    unlogged = [p for p in per if not p['loss_logged']]
    previewed = [p for p in per if p['preview_in_tail']]
    unpreviewed = [p for p in per if not p['preview_in_tail']]

    def group(name, subset):
        return dict(
            name=name,
            n=len(subset),
            tail_sec=_stats([p['tail_sec'] for p in subset]),
            r4_to_r3_completion_sec=_stats(
                [p['r4_to_r3_completion_sec'] for p in subset
                 if p['r4_to_r3_completion_sec'] is not None]),
            r3_completion_to_next_selected_sec=_stats(
                [p['r3_completion_to_next_selected_sec'] for p in subset
                 if p['r3_completion_to_next_selected_sec'] is not None]),
        )

    out = dict(
        schema='gs-s3-tail-groups-v1',
        window=dict(ready_ns=ready, start_ns=start, finish_ns=finish,
                    start_ready_relative_sec=(start - ready) / 1e9,
                    finish_ready_relative_sec=(finish - ready) / 1e9,
                    window_sec=(finish - start) / 1e9),
        counts=dict(intervals=len(per),
                    with_resources=len(with_res),
                    without_resources=len(without_res),
                    loss_logged=len(logged),
                    loss_unlogged=len(unlogged),
                    resources_events_total=len(resources),
                    preview_events_total=len(preview)),
        groups=dict(
            resources=group('resources_in_tail', with_res),
            no_resources=group('no_resources_in_tail', without_res),
            loss_logged=group('loss_logged_iteration', logged),
            loss_unlogged=group('not_loss_logged_iteration', unlogged),
            preview_in_tail=group('preview_in_tail', previewed),
            no_preview_in_tail=group('no_preview_in_tail', unpreviewed),
            resources_and_loss=group('resources_and_loss_logged',
                                     [p for p in per
                                      if p['resources_in_tail'] and p['loss_logged']]),
            resources_only=group('resources_only',
                                 [p for p in per
                                  if p['resources_in_tail'] and not p['loss_logged']]),
            loss_only=group('loss_logged_only',
                            [p for p in per
                             if not p['resources_in_tail'] and p['loss_logged']]),
            neither=group('neither',
                          [p for p in per
                           if not p['resources_in_tail'] and not p['loss_logged']]),
        ),
        semantics=(
            'tail = R4 optimizer_completed event -> next R4 selected event. '
            'resources_in_tail counts R4 resources events strictly inside that '
            'interval; the 1 Hz sample runs on the training main thread, so the '
            'group difference is a strong correlation with the sampler, not a '
            'proof of exclusive causality. r4_to_r3_completion is the R4 emit -> '
            'R3 note_gpu_completion delta matched by iteration; the remaining '
            'r3_completion_to_next_selected piece is reported separately. The '
            'cross-thread ledger hook total is not a serial share of the tail.'
        ),
        per_interval=per,
    )
    Path(args.out).write_text(json.dumps(out, indent=2) + '\n')
    with open(args.csv, 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(per[0].keys()) if per else [
            'iteration', 'tail_sec', 'resources_in_tail'])
        writer.writeheader()
        writer.writerows(per)

    print(json.dumps(dict(window=out['window'], counts=out['counts'],
                          groups={k: dict(n=v['n'],
                                          tail_mean_ms=None if v['tail_sec']['mean'] is None
                                          else v['tail_sec']['mean'] * 1e3,
                                          r4_to_r3_mean_ms=None if v['r4_to_r3_completion_sec']['mean'] is None
                                          else v['r4_to_r3_completion_sec']['mean'] * 1e3,
                                          r3_to_next_mean_ms=None if v['r3_completion_to_next_selected_sec']['mean'] is None
                                          else v['r3_completion_to_next_selected_sec']['mean'] * 1e3)
                                  for k, v in out['groups'].items()}), indent=2))


if __name__ == '__main__':
    main()
