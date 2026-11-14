#!/usr/bin/env python3
"""GS-B2 review fix: first effective update within 1 s, CPU recomputation.

Two definitions are reported separately and never mixed:

* ``service_gate_W`` -- the frozen production gate
  (``tm_service_runtime._service_gate_95``): warm-up 5 s, receive inside the
  window, deadline 1 s inclusive measured receive -> valid optimizer completion.
* ``full_run`` -- every accepted-train occurrence in the run, accept -> first
  valid completion within 1 s, independent of the service window.

B2's 82/82 value is the full-run number and must not be compared with B1's
W-gate denominator.  Only R4 events are read; no ROS/CUDA/render.
"""
import argparse
import collections
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_service_runtime as svc  # noqa: E402

RUNS = {
    'S4': ROOT / ('output/s6/gs_service_s4/main/package/attempts/'
                  'attempt_20261031T141012Z/ctl_s0/r4/events.jsonl'),
    'B1': ROOT / 'output/s6/gs_budget_b1/attempts/attempt_20261102T031158Z/b1_s0/r4/events.jsonl',
    'B2': ROOT / 'output/s6/gs_budget_b2/attempts/attempt_20261102T053422Z/b2_s0/r4/events.jsonl',
}
DEADLINE_SEC = 1.0


def _valid(done):
    return bool(done
                and done.get('completion_evidence') == 'cuda_event_synchronize'
                and done.get('finite_loss') is True
                and done.get('effective_gradient') is True)


def _percentiles(values):
    vals = sorted(values)
    if not vals:
        return dict(n=0)
    def pct(p):
        pos = p * (len(vals) - 1)
        lo = int(pos)
        hi = min(lo + 1, len(vals) - 1)
        return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)
    return dict(n=len(vals), min=vals[0], p50=statistics.median(vals),
                p90=pct(0.90), max=vals[-1])


def _run(path):
    rows = [json.loads(line) for line in open(path)]
    gate = svc._service_gate_95(rows)
    by = collections.defaultdict(dict)
    for row in rows:
        occ = row.get('occurrence_id')
        if occ:
            by[occ].setdefault(row['stage'], row)
    accept_rows = []
    for occ, stages in by.items():
        accept = stages.get('accept_train')
        if accept is None:
            continue
        receive = stages.get('rgb_received')
        done = stages.get('optimizer_completed')
        accept_rows.append(dict(
            occurrence_id=occ,
            accept_ns=int(accept['monotonic_ns']),
            receive_ns=(None if receive is None else int(receive['monotonic_ns'])),
            completed_ns=(int(done['monotonic_ns']) if _valid(done) else None),
        ))
    accept_dur, receive_dur = [], []
    for row in accept_rows:
        if row['completed_ns'] is None:
            continue
        accept_dur.append((row['completed_ns'] - row['accept_ns']) / 1e9)
        if row['receive_ns'] is not None:
            receive_dur.append((row['completed_ns'] - row['receive_ns']) / 1e9)
    return dict(
        gate=dict(
            accepted_train=int(gate.get('accepted_train') or 0),
            mature=int(gate.get('mature') or 0),
            timely=int(gate.get('timely') or 0),
            ratio=gate.get('ratio'),
            status=gate.get('status'),
            excluded_last_second_by_receive=int(
                gate.get('excluded_last_second_by_receive') or 0),
            unknown_receive=int(gate.get('unknown_receive') or 0),
            mature_uncompleted=int(gate.get('mature_uncompleted') or 0),
            definition='receive -> valid completion <= 1 s inside W',
        ),
        full_run=dict(
            accepted_train=len(accept_rows),
            completed=len(accept_dur),
            timely_accept_to_done=int(sum(1 for v in accept_dur if v <= DEADLINE_SEC)),
            timely_receive_to_done=(int(sum(1 for v in receive_dur if v <= DEADLINE_SEC))
                                    if receive_dur else 0),
            ratio_accept_to_done=(sum(1 for v in accept_dur if v <= DEADLINE_SEC)
                                  / len(accept_rows) if accept_rows else None),
            accept_to_first_valid_sec=_percentiles(accept_dur),
            receive_to_first_valid_sec=_percentiles(receive_dur),
            definition='accept -> first valid completion <= 1 s over all accepted train',
        ),
        note='W and full-run denominators are different; do not compare 82/82 with 77/79.',
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(
        schema='gs-b2-first-update-1s-v1',
        deadline_sec=DEADLINE_SEC,
        runs={name: _run(path) for name, path in RUNS.items()},
        note='CPU-only; R4 events and the frozen service gate unchanged.',
    )
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
