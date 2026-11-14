#!/usr/bin/env python3
"""GS-B1 read-only analysis: R4 service window, rate gating and per-frame updates.

Uses the S4 service gate implementation (``tm_service_runtime._service_gate_95``)
and the S4 effective-completion predicate unchanged.  No run, no GPU.
"""
import argparse
import collections
import csv
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_service_runtime as svc  # noqa: E402

MIN_INTERVAL_SEC = 1.0 / 0.7


def _valid_completion(event):
    return (event.get('completion_evidence') == 'cuda_event_synchronize'
            and event.get('finite_loss') is True
            and event.get('effective_gradient') is True)


def _rows(run_dir):
    path = Path(run_dir) / 'r4' / 'events.jsonl'
    return [json.loads(line) for line in open(path)]


def _pct(values, p):
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def _dist(values):
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    return dict(n=len(vals),
                min=min(vals) if vals else None,
                p10=_pct(vals, 0.10),
                median=statistics.median(vals) if vals else None,
                mean=statistics.mean(vals) if vals else None,
                max=max(vals) if vals else None,
                ge20=int(sum(1 for v in vals if v >= 20)),
                ge20_ratio=(sum(1 for v in vals if v >= 20) / len(vals) if vals else None))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--run-id', default='b1_s0')
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    attempt = Path(args.attempt).resolve()
    run_dir = attempt / args.run_id
    rows = _rows(run_dir)

    gate = svc._service_gate_95(rows)
    t0, t1 = gate.get('start_ns'), gate.get('finish_ns')
    if t0 is None or t1 is None:
        raise SystemExit('service window unavailable: %s' % gate.get('reason'))
    window_sec = (t1 - t0) / 1e9

    completions = [r for r in rows if r.get('stage') == 'optimizer_completed']
    valid = [r for r in completions if _valid_completion(r)]
    valid_in_w, seen = [], set()
    for row in valid:
        ts = int(row['monotonic_ns'])
        token = row.get('step_token')
        if token in seen:
            continue
        if t0 <= ts < t1:
            seen.add(token)
            valid_in_w.append(row)

    by_occ = collections.defaultdict(dict)
    for row in rows:
        occ = row.get('occurrence_id')
        if occ:
            by_occ[occ].setdefault(row['stage'], row)

    accept_train = [r for r in rows if r.get('stage') == 'accept_train']
    accept_train_w = [r for r in accept_train if t0 <= int(r['monotonic_ns']) < t1]
    accept_test = [r for r in rows if r.get('stage') == 'accept_test']
    reject_reasons = collections.Counter(r.get('reason') for r in rows
                                         if r.get('stage') == 'policy_reject')
    rate_causes = collections.Counter(r.get('rate_limit_cause') for r in rows
                                      if r.get('stage') == 'policy_reject'
                                      and r.get('reason') == 'rate_limit')

    def source_of(row):
        rec = by_occ.get(row.get('occurrence_id'), {}).get('rgb_received')
        if rec is None:
            return None, None
        return rec.get('source_time'), rec.get('bag_progress_sec')

    # Accepted train source-time intervals in accept order.
    accepted = []
    for row in sorted(accept_train, key=lambda r: int(r['monotonic_ns'])):
        st, prog = source_of(row)
        accepted.append(dict(occurrence_id=row.get('occurrence_id'),
                             frame_uid=row.get('frame_uid'),
                             accept_ns=int(row['monotonic_ns']),
                             source_time=st, bag_progress_sec=prog,
                             in_window=t0 <= int(row['monotonic_ns']) < t1))
    accepted_times = [r['source_time'] for r in accepted if r['source_time'] is not None]
    intervals = [b - a for a, b in zip(accepted_times, accepted_times[1:])]
    interval_dist = _dist(intervals)
    interval_dist['min_required_sec'] = MIN_INTERVAL_SEC
    interval_dist['violations'] = sum(1 for v in intervals if v < MIN_INTERVAL_SEC - 1e-9)

    # Per accepted-train attempt/update counts from R4 receipts.
    per_frame = []
    for row in accepted:
        occ = row['occurrence_id']
        stages = by_occ.get(occ, {})
        selected = stages.get('selected')
        done = stages.get('optimizer_completed')
        valid_done = bool(done and _valid_completion(done))
        per_frame.append(dict(
            occurrence_id=occ, frame_uid=row['frame_uid'],
            source_time=row['source_time'], bag_progress_sec=row['bag_progress_sec'],
            in_window=row['in_window'],
            selected=1 if selected is not None else 0,
            valid_updates=1 if valid_done else 0,
            valid_update_in_window=bool(valid_done and t0 <= int(done['monotonic_ns']) < t1),
        ))
    # A frame may be selected more than once; count all selected events.
    selected_counts = collections.Counter(r.get('occurrence_id') for r in rows
                                          if r.get('stage') == 'selected')
    valid_counts = collections.Counter(r.get('occurrence_id') for r in valid)
    for row in per_frame:
        row['selected'] = int(selected_counts.get(row['occurrence_id'], 0))
        row['valid_updates'] = int(valid_counts.get(row['occurrence_id'], 0))
    update_dist = _dist([r['valid_updates'] for r in per_frame])
    attempt_dist = _dist([r['selected'] for r in per_frame])

    # Rate-limit rejects: source times from the same RGB occurrence.
    rate_rows = []
    for row in rows:
        if row.get('stage') != 'policy_reject' or row.get('reason') != 'rate_limit':
            continue
        st, prog = source_of(row)
        rate_rows.append(dict(occurrence_id=row.get('occurrence_id'),
                              source_time=st, bag_progress_sec=prog,
                              cause=row.get('rate_limit_cause')))
    rate_times = [r['source_time'] for r in rate_rows if r['source_time'] is not None]
    rate_dist = dict(n=len(rate_rows), with_source_time=len(rate_times),
                     min_source_progress=min([r['bag_progress_sec'] for r in rate_rows
                                              if r['bag_progress_sec'] is not None], default=None),
                     max_source_progress=max([r['bag_progress_sec'] for r in rate_rows
                                              if r['bag_progress_sec'] is not None], default=None),
                     causes=dict(rate_causes))

    payload = dict(
        schema='gs-b1-analysis-v1',
        attempt=str(attempt), run_id=args.run_id,
        service_window=dict(
            t0_monotonic_ns=int(t0), t1_monotonic_ns=int(t1),
            window_sec=window_sec, window_complete=bool(gate.get('window_complete')),
            t1_definition='min(common deadline, run_end, measurement_stop)',
            target_end_ns=gate.get('target_end_ns'),
            shortfall_sec=(gate.get('target_end_ns') - t1) / 1e9
                          if gate.get('target_end_ns') is not None else None,
        ),
        effective=dict(
            numerator_unique_valid_completions_in_w=len(valid_in_w),
            window_sec=window_sec,
            value_per_sec=(len(valid_in_w) / window_sec if window_sec else None),
            total_valid_completions=len(valid),
            total_optimizer_completed=len(completions),
            warmup_valid_before_t0=int(sum(1 for r in valid if int(r['monotonic_ns']) < t0)),
            definition='unique step_token; completion_evidence=cuda_event_synchronize; '
                       'finite_loss=true; effective_gradient=true; time in W',
        ),
        first_update_within_1s=dict(
            numerator_timely=int(gate.get('timely', 0)),
            denominator_mature_train=int(gate.get('mature', 0)),
            ratio=gate.get('ratio'),
            accepted_train_in_w=int(gate.get('accepted_train', 0)),
            accepted_train_total=len(accept_train),
            excluded_last_second_by_receive=int(gate.get('excluded_last_second_by_receive', 0)),
            mature_uncompleted=int(gate.get('mature_uncompleted', 0)),
            unknown_receive=int(gate.get('unknown_receive', 0)),
            status=gate.get('status'),
            threshold=gate.get('threshold'),
        ),
        denominators=dict(
            rgb_received=int(sum(1 for r in rows if r.get('stage') == 'rgb_received')),
            accept_train_total=len(accept_train),
            accept_train_in_w=len(accept_train_w),
            accept_test_total=len(accept_test),
            policy_reject_total=int(sum(1 for r in rows if r.get('stage') == 'policy_reject')),
            policy_reject_reasons=dict(reject_reasons),
            rate_limit_total=int(reject_reasons.get('rate_limit', 0)),
            rate_limit_causes=dict(rate_causes),
            optimizer_completed_total=len(completions),
            optimizer_completed_valid=len(valid),
            skips=int(sum(1 for r in rows if r.get('stage') == 'skip')),
        ),
        rate_limit=dict(
            interval_required_sec=MIN_INTERVAL_SEC,
            accepted_train_intervals=interval_dist,
            accepted_train_source_progress=dict(
                min=min([r['bag_progress_sec'] for r in accepted
                         if r['bag_progress_sec'] is not None], default=None),
                max=max([r['bag_progress_sec'] for r in accepted
                         if r['bag_progress_sec'] is not None], default=None),
            ),
            rate_rejects=rate_dist,
        ),
        per_accepted_train=dict(
            denominator=len(per_frame),
            valid_updates=update_dist,
            selected_attempts=attempt_dist,
            in_window=int(sum(1 for r in per_frame if r['in_window'])),
            rows=per_frame,
        ),
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    with open(out.with_name(out.stem + '_accepted_train.csv'), 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(per_frame[0].keys()))
        writer.writeheader()
        writer.writerows(per_frame)
    with open(out.with_name(out.stem + '_rate_rejects.csv'), 'w', newline='') as stream:
        fields = list(rate_rows[0].keys()) if rate_rows else [
            'occurrence_id', 'source_time', 'bag_progress_sec', 'cause']
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rate_rows)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
