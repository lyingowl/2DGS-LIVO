#!/usr/bin/env python3
"""GS-A2 CPU-only service recompute: W effective GPU completions per second.

Reuses the existing B1/B11 common definitions:
  * window: tm_service_runtime._service_gate_95 (ready+5s .. min(deadline,
    run_end, measurement_stop));
  * completion: gs_b1_analyze._valid_completion on R4 `optimizer_completed`
    (cuda_event_synchronize + finite_loss + effective_gradient), unique by
    step_token.

The audits here are R4 ``light`` mode: parameter change is NOT byte-verified,
which is reported explicitly and never upgraded to a byte-level claim.
"""
import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]
import tm_service_runtime as svc  # noqa: E402
from gs_b1_analyze import _valid_completion  # noqa: E402

ARMS = ('C', 'S', 'M', 'MF')


def _arm_dir(arm):
    import glob
    hits = sorted(glob.glob(str(ROOT / ('output/stage_sota/gs_a2/runs/%s/attempts/*'
                                        % arm))))
    return Path(hits[-1])


def _recompute(arm):
    root = _arm_dir(arm)
    run_id = 'a2_' + arm.lower()
    rows = [json.loads(line) for line in
            open(root / run_id / 'r4' / 'events.jsonl')]
    gate = svc._service_gate_95(rows)
    out = dict(arm=arm, attempt=str(root), run_id=run_id,
               gate_status=gate.get('status'), gate_reason=gate.get('reason'),
               window_start_ns=gate.get('start_ns'),
               window_finish_ns=gate.get('finish_ns'))
    if gate.get('start_ns') is None or gate.get('finish_ns') is None:
        out['w_rate'] = None
        out['note'] = 'window unavailable: cannot compute W (no completion-rate claim)'
        return out
    t0, t1 = int(gate['start_ns']), int(gate['finish_ns'])
    comps = [r for r in rows if r.get('stage') == 'optimizer_completed']
    valid = [r for r in comps if _valid_completion(r)]
    seen, in_window = set(), []
    for row in valid:
        token = row.get('step_token')
        if token in seen:
            continue
        seen.add(token)
        ts = int(row['monotonic_ns'])
        if t0 <= ts < t1:
            in_window.append(row)
    window_sec = (t1 - t0) / 1e9
    out.update(
        window_sec=window_sec,
        completions_total=len(comps),
        completions_valid=len(valid),
        w_valid_unique_in_window=len(in_window),
        w_per_sec=(len(in_window) / window_sec if window_sec > 0 else None),
        w_per_min=(60.0 * len(in_window) / window_sec if window_sec > 0 else None),
        audit_modes=dict(collections.Counter(r.get('audit_mode') for r in comps)),
        parameter_change_verified=dict(collections.Counter(
            r.get('parameter_change_verified') for r in comps)),
        accept_train_in_window=sum(
            1 for r in rows if r.get('stage') == 'accept_train'
            and t0 <= int(r['monotonic_ns']) < t1),
        accept_test_in_window=sum(
            1 for r in rows if r.get('stage') == 'accept_test'
            and t0 <= int(r['monotonic_ns']) < t1),
        definition=('W = unique valid R4 optimizer_completed '
                    '(cuda_event_synchronize & finite_loss & effective_gradient) '
                    'with monotonic_ns in [ready+5s, min(deadline, run_end, '
                    'measurement_stop)); rate = W / window_sec'),
        verification=('audit_mode=light: parameter_change_verified=false; '
                      'completion counts are real GPU completions but the '
                      'parameter change is not byte-verified'),
    )
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(
        ROOT / 'output/stage_sota/gs_a2/results/service_recompute.json'))
    args = parser.parse_args(argv)
    payload = {'schema': 'gs-a2-service-recompute-v1',
               'arms': {arm: _recompute(arm) for arm in ARMS}}
    c = payload['arms'].get('C', {})
    s = payload['arms'].get('S', {})
    ratio = None
    if (c.get('w_per_sec') and s.get('w_per_sec')
            and c['w_per_sec'] > 0):
        ratio = s['w_per_sec'] / c['w_per_sec']
    payload['s_over_c_w_rate'] = ratio
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    for arm in ARMS:
        a = payload['arms'][arm]
        print(arm, 'W=%s' % a.get('w_valid_unique_in_window'),
              'win=%.3fs' % (a.get('window_sec') or -1),
              'rate=%s' % (None if a.get('w_per_sec') is None
                           else round(a['w_per_sec'], 4)),
              'gate=%s' % a.get('gate_status'))
    print('S/C rate ratio', None if ratio is None else round(ratio, 4))
    print('out', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
