#!/usr/bin/env python3
"""Read-only GS-Q1 service summary from an existing R4 attempt.

Reuses the original SVC-R service-window and maturity rules:
  W = [ready + 5 s, finish), finish = min(deadline, run_end, measurement_stop)
  mature = accept_train in W and RGB receive < finish - 1 s
  timely = first valid optimizer completion within 1 s of receive
  mature-but-uncompleted remains in the denominator (right-censored)

The two GS-Q1 main-table values are printed explicitly.  No event is invented,
no missing counter is back-filled, and no run is started here.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_service_runtime as svc  # noqa: E402


def _valid_completion(event):
    return (event.get('completion_evidence') == 'cuda_event_synchronize'
            and event.get('finite_loss') is True
            and event.get('effective_gradient') is True)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)

    attempt = Path(args.attempt).resolve()
    rows = svc._r4_rows(attempt)
    gate = svc._service_gate_95(rows)
    t0, t1 = gate.get('start_ns'), gate.get('finish_ns')
    if t0 is None or t1 is None:
        raise SystemExit('service window unavailable')
    completions = [r for r in rows if r.get('stage') == 'optimizer_completed']
    valid_in_window = []
    seen = set()
    for row in completions:
        if not _valid_completion(row):
            continue
        ts = int(row['monotonic_ns'])
        if not (t0 <= ts < t1):
            continue
        token = row.get('step_token')
        if token in seen:
            continue
        seen.add(token)
        valid_in_window.append(row)
    window_sec = (t1 - t0) / 1e9
    result = dict(
        schema='gs-q1-service-v1',
        attempt=str(attempt),
        window=dict(
            t0_monotonic_ns=int(t0), t1_monotonic_ns=int(t1),
            t0_definition='R4 ready + 5 s (original warm-up)',
            t1_definition='min(common deadline, run_end, measurement_stop)',
            window_sec=window_sec,
            window_complete=bool(gate.get('window_complete')),
            target_deadline_ns=gate.get('target_end_ns'),
            shortfall_sec=((gate.get('target_end_ns') - t1) / 1e9
                           if gate.get('target_end_ns') is not None else None)),
        metric_1_valid_completion_rate=dict(
            numerator_valid_completions=len(valid_in_window),
            denominator_window_sec=window_sec,
            value_per_sec=(len(valid_in_window) / window_sec if window_sec else None),
            all_valid_completions=int(sum(1 for r in completions if _valid_completion(r))),
            warmup_excluded=int(sum(1 for r in completions
                                    if _valid_completion(r)
                                    and int(r['monotonic_ns']) < t0)),
            definition=('unique optimizer_completed events with '
                        'completion_evidence=cuda_event_synchronize, '
                        'finite_loss=true, effective_gradient=true, '
                        'completion time in W')),
        metric_2_first_update_within_1s=dict(
            numerator_timely=int(gate.get('timely', 0)),
            denominator_mature_train=int(gate.get('mature', 0)),
            ratio=gate.get('ratio'),
            accepted_train=int(gate.get('accepted_train', 0)),
            excluded_last_second_by_receive=int(
                gate.get('excluded_last_second_by_receive', 0)),
            mature_uncompleted=int(gate.get('mature_uncompleted', 0)),
            unknown_receive=int(gate.get('unknown_receive', 0)),
            definition=('mature train occurrence: accept_train in W, RGB '
                        'receive < t1 - 1 s; timely iff first valid optimizer '
                        'completion minus receive <= 1 s; mature-but-'
                        'uncompleted stays in denominator')),
        first_update_failure=dict(
            status=gate.get('status'), gate_95=gate.get('gate'),
            threshold=gate.get('threshold'),
            note='not a new threshold; reported with the original SVC-R contract'),
        source_semantics=(
            'R4 host-monotonic events; selected/optimizer-submit counts are not '
            'substituted for valid completions'),
    )
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
