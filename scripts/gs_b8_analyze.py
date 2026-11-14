#!/usr/bin/env python3
"""GS-B8 read-only analysis: common ON/OFF throughput + frozen quality gates.

Common completion definition (both arms): a unique optimizer invocation with
finite loss, effective gradient, a real optimizer call and actual GPU
completion.  OFF byte-unchanged invocations are included through the added
finite/effective fields on the ``no_parameter_change`` skip row; the original
OFF byte-verified count is reported separately and never mixed into the rate.

No training, no GPU, no re-estimated gate.
"""
import argparse
import collections
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_b5_analyze as b5  # noqa: E402
import tm_service_runtime as svc  # noqa: E402
from utils.tmr_flow import flow_integrity  # noqa: E402

TARGET_SEC = 140.0
SPEED_GAIN = 0.25


def _load(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _events(run_dir):
    return [json.loads(line) for line in
            open(Path(run_dir) / 'r4/events.jsonl')]


def _run_dir(attempt):
    attempt = Path(attempt)
    dirs = [p for p in attempt.iterdir()
            if p.is_dir() and (p / 'r4/events.jsonl').exists()]
    if len(dirs) != 1:
        raise SystemExit('expected one run dir under %s, got %s'
                         % (attempt, [str(p) for p in dirs]))
    return dirs[0]


def _valid_gpu(row):
    return (row.get('completion_evidence') == 'cuda_event_synchronize'
            and row.get('finite_loss') is True
            and row.get('effective_gradient') is True)


def _common_completion(row):
    """GPU-completed invocation with finite loss + effective gradient.

    OFF: changed steps are ``optimizer_completed``; byte-unchanged steps are
    ``skip/no_parameter_change`` carrying the same two flags.  A skip row is
    emitted only after the CUDA event synchronize, so it is a completed
    invocation; when ``completion_evidence`` is absent (early B8 runs) the
    presence of ``optimizer_verification_event_id`` is the completion anchor.
    ON light: all finite/effective GPU completions are ``optimizer_completed``.
    """
    if row.get('stage') == 'optimizer_completed':
        return _valid_gpu(row)
    return (row.get('stage') == 'skip'
            and row.get('reason') == 'no_parameter_change'
            and row.get('finite_loss') is True
            and row.get('effective_gradient') is True
            and (row.get('completion_evidence') == 'cuda_event_synchronize'
                 or row.get('optimizer_verification_event_id') is not None))


def _unique(rows, predicate, t0, t1):
    seen = {}
    for row in rows:
        if not predicate(row):
            continue
        token = row.get('step_token')
        if not token:
            continue
        seen.setdefault(token, row)
    in_w = [row for row in seen.values()
            if t0 <= int(row['monotonic_ns']) < t1]
    return len(seen), in_w


def _dist(values):
    vals = sorted(float(v) for v in values)
    if not vals:
        return dict(n=0)
    def pct(p):
        if len(vals) == 1:
            return vals[0]
        pos = p * (len(vals) - 1)
        lo = int(math.floor(pos))
        hi = min(lo + 1, len(vals) - 1)
        return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)
    return dict(n=len(vals), min=vals[0], p10=pct(0.10),
                median=statistics.median(vals), mean=statistics.mean(vals),
                max=vals[-1], zero=int(sum(v <= 0 for v in vals)),
                ge20=int(sum(v >= 20 for v in vals)))


def _fps(run_dir, events):
    path = Path(run_dir) / 'model/fps_log.csv'
    rows = b5._rows(path) if path.exists() else []
    selected = {int(r['iteration']): r for r in events
                if r.get('stage') == 'selected'
                and r.get('iteration') is not None}
    points = []
    for row in rows:
        if int(row['iteration']) in selected and row.get('points') not in ('', None):
            points.append(float(row['points']))
    return dict(rows=len(rows), points_min=min(points) if points else None,
                points_max=max(points) if points else None,
                points_last=points[-1] if points else None,
                source='fps_log.points (Gaussian count)')


def _arm(attempt, eval_dir):
    attempt = Path(attempt).resolve()
    run_dir = _run_dir(attempt)
    rows = _events(run_dir)
    gate = svc._service_gate_95(rows)
    t0, t1 = gate.get('start_ns'), gate.get('finish_ns')
    if t0 is None or t1 is None:
        raise SystemExit('service window unavailable for %s: %s'
                         % (attempt, gate.get('reason')))
    window_sec = (t1 - t0) / 1e9

    common_total, common_w = _unique(rows, _common_completion, t0, t1)
    strict_total, strict_w = _unique(
        rows, lambda r: r.get('stage') == 'optimizer_step_verified'
        and r.get('changed') is True, t0, t1)
    light_total, light_w = _unique(
        rows, lambda r: r.get('stage') == 'optimizer_completed'
        and r.get('audit_mode') == 'light', t0, t1)
    nochange_total, nochange_w = _unique(
        rows, lambda r: r.get('stage') == 'skip'
        and r.get('reason') == 'no_parameter_change'
        and r.get('finite_loss') is True
        and r.get('effective_gradient') is True, t0, t1)

    accept = [r for r in rows if r.get('stage') == 'accept_train']
    accept_w = [r for r in accept if t0 <= int(r['monotonic_ns']) < t1]
    valid_by_occ = collections.Counter(
        r.get('occurrence_id') for r in rows
        if r.get('stage') == 'optimizer_completed' and _valid_gpu(r))
    common_by_occ = collections.Counter()
    for token, row in ((r.get('step_token'), r) for r in rows
                       if _common_completion(r)):
        if token:
            common_by_occ[row.get('occurrence_id')] += 1
    per_frame = []
    receive = {r.get('occurrence_id'): r for r in rows
               if r.get('stage') == 'rgb_received'}
    for row in sorted(accept, key=lambda r: int(r['monotonic_ns'])):
        occ = row.get('occurrence_id')
        per_frame.append(dict(
            occurrence_id=occ, frame_uid=row.get('frame_uid'),
            source_time=receive.get(occ, {}).get('source_time'),
            source_progress_sec=receive.get(occ, {}).get('bag_progress_sec'),
            in_window=bool(t0 <= int(row['monotonic_ns']) < t1),
            strict_updates=int(valid_by_occ.get(occ, 0)),
            common_updates=int(common_by_occ.get(occ, 0))))
    outcomes = collections.Counter(
        r.get('reason') for r in rows if r.get('stage') == 'cloud_outcome')
    outcome_occ = collections.Counter(
        r.get('occurrence_id') for r in rows if r.get('stage') == 'cloud_outcome')

    config = _load(run_dir / 'model/slam_cfg.json')
    run_result = _load(attempt / 'run_result.json')
    eval_rows, eval_by_key = b5._load_eval(Path(eval_dir))
    integrity_full = flow_integrity(rows)
    integrity = dict(status=integrity_full['status'],
                     errors=integrity_full['errors'],
                     unknown_count=len(integrity_full['unknown']),
                     conservation_residual=integrity_full.get(
                         'conservation_residual'),
                     by_topic=integrity_full.get('by_topic'),
                     source_to_receive_status=integrity_full.get(
                         'source_to_receive_status'))
    return dict(
        attempt=str(attempt), run_dir=str(run_dir),
        eval_dir=str(Path(eval_dir).resolve()),
        config=dict(lockfree_dedup=config.get('lockfree_dedup'),
                    b8_unlock_lockfree_r4=config.get('b8_unlock_lockfree_r4'),
                    b8_light_r4_audit=config.get('b8_light_r4_audit'),
                    use_exact_vectorized_dedup=config.get(
                        'use_exact_vectorized_dedup'),
                    use_vectorized_dedup=config.get('use_vectorized_dedup'),
                    history_replay_enabled=config.get(
                        'history_replay_enabled'),
                    seed=config.get('seed')),
        window=dict(t0_monotonic_ns=t0, t1_monotonic_ns=t1,
                    window_sec=window_sec,
                    window_complete=bool(gate.get('window_complete')),
                    t1_definition='min(common deadline, run_end, measurement_stop)',
                    gate=gate),
        integrity=integrity,
        common=dict(total_unique=common_total,
                    in_window=len(common_w),
                    rate=len(common_w) / window_sec if window_sec else None,
                    definition='unique step_token; finite_loss; '
                               'effective_gradient; optimizer called; '
                               'GPU cuda_event_synchronize completed'),
        strict=dict(total_byte_verified=strict_total,
                    in_window=len(strict_w),
                    rate=len(strict_w) / window_sec if window_sec else None,
                    mode='strict_byte_digest' if not light_total
                    else 'light_no_byte_digest',
                    light_total=light_total, light_in_window=len(light_w),
                    nochange_common_total=nochange_total,
                    nochange_common_in_window=len(nochange_w)),
        per_frame=dict(accepted_total=len(accept),
                       accepted_in_window=len(accept_w),
                       rows=per_frame,
                       strict_dist=_dist([r['strict_updates'] for r in per_frame]),
                       common_dist=_dist([r['common_updates'] for r in per_frame])),
        cloud_outcomes=dict(by_reason=dict(outcomes),
                            duplicate_occurrences=int(sum(
                                1 for count in outcome_occ.values()
                                if count > 1))),
        resources=run_result.get('resources'),
        run=dict(status=run_result.get('status'),
                 handshake_ok=bool(run_result.get('handshake', {}).get('ok')),
                 train_rc=run_result.get('train_rc'),
                 publisher_rc=run_result.get('publisher_rc')),
        points=_fps(run_dir, rows),
        eval_summary=_load(Path(eval_dir) / 'summary.json'),
        _eval_rows=eval_rows, _eval_by_key=eval_by_key)


def _classify(delta, gate):
    if delta is None or gate is None:
        return 'unavailable'
    if delta > gate:
        return 'benefit'
    if delta < -gate:
        return 'regression'
    return 'within_gate'


def _pair(name, on, off, gates):
    comparison = b5._compare('ON_minus_OFF', on['_eval_rows'],
                             off['_eval_by_key'], gates)
    sets = comparison['sets']
    metrics = {}
    for set_name in ('fixed40', 'last_train_98'):
        for metric in ('psnr', 'ssim'):
            payload = sets[set_name][metric]
            gate = gates.get((set_name, metric))
            metrics[set_name + '_' + metric] = dict(
                mean_delta=payload['mean'], gate_2s=gate,
                verdict=_classify(payload['mean'], gate),
                improved=payload['improved'], declined=payload['declined'],
                s=payload.get('s', payload.get('D')),
                n=sets[set_name]['n'])
    complete = (sets['fixed40']['n'] == 40
                and sets['last_train_98']['n'] == 98
                and sets['fixed40']['missing_other'] == 0
                and sets['last_train_98']['missing_other'] == 0)
    on_rate = on['common']['rate']
    off_rate = off['common']['rate']
    gain = (on_rate / off_rate - 1.0) if on_rate and off_rate else None
    return dict(name=name,
                seeds=dict(ON=on['config']['seed'], OFF=off['config']['seed']),
                speed=dict(ON_rate=on_rate, OFF_rate=off_rate,
                           ON_numerator=on['common']['in_window'],
                           OFF_numerator=off['common']['in_window'],
                           ON_window_sec=on['window']['window_sec'],
                           OFF_window_sec=off['window']['window_sec'],
                           relative_gain=gain,
                           threshold=SPEED_GAIN,
                           passed=bool(gain is not None
                                       and gain >= SPEED_GAIN - 1e-12)),
                quality=dict(sets=sets, metrics=metrics,
                             complete=complete,
                             any_regression=any(
                                 m['verdict'] == 'regression'
                                 for m in metrics.values()),
                             any_benefit=any(
                                 m['verdict'] == 'benefit'
                                 for m in metrics.values())),
                per_frame=dict(ON=on['per_frame'], OFF=off['per_frame']),
                cloud_outcomes=dict(ON=on['cloud_outcomes'],
                                    OFF=off['cloud_outcomes']),
                points=dict(ON=on['points'], OFF=off['points']),
                resources=dict(ON=on['resources'], OFF=off['resources']),
                status=dict(ON=on['run'], OFF=off['run']),
                paired_rows=comparison['paired_rows'])


def main(argv=None):
    parser = argparse.ArgumentParser()
    for name in ('p0-on', 'p0-off', 'p1-on', 'p1-off'):
        parser.add_argument('--%s-attempt' % name, required=True)
        parser.add_argument('--%s-eval' % name, required=True)
    parser.add_argument('--noise', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)

    noise = _load(args.noise)
    gates = {(row['set_or_segment'], row['metric']): row['threshold_2s']
             for row in noise['table']}
    eval_dirs = {}
    pairs = {}
    for pair, on_name, off_name in (('pair0', 'p0-on', 'p0-off'),
                                    ('pair1', 'p1-on', 'p1-off')):
        on = _arm(getattr(args, on_name.replace('-', '_') + '_attempt'),
                  getattr(args, on_name.replace('-', '_') + '_eval'))
        off = _arm(getattr(args, off_name.replace('-', '_') + '_attempt'),
                   getattr(args, off_name.replace('-', '_') + '_eval'))
        eval_dirs[pair] = dict(ON=on['eval_dir'], OFF=off['eval_dir'])
        pairs[pair] = _pair(pair, on, off, gates)
        # Drop in-memory eval rows from the JSON payload.
        for arm in (on, off):
            arm.pop('_eval_rows', None)
            arm.pop('_eval_by_key', None)
        pairs[pair]['arms'] = dict(ON=on, OFF=off)

    speed_pass = all(p['speed']['passed'] for p in pairs.values())
    no_regression = all(not p['quality']['any_regression'] for p in pairs.values())
    complete = all(p['quality']['complete'] for p in pairs.values())
    engineering = bool(speed_pass and no_regression and complete)
    payload = dict(
        schema='gs-b8-analysis-v1',
        gates={('%s_%s' % key): value for key, value in gates.items()},
        gate_source=str(Path(args.noise).resolve()),
        speed_rule=dict(relative_gain='(ON common iter/s)/(OFF common iter/s)-1',
                        threshold=SPEED_GAIN,
                        common_definition='unique finite/effective GPU-completed '
                                          'optimizer invocation in W; OFF '
                                          'byte-nochange included; OFF strict '
                                          'byte count kept separate'),
        pairs=pairs,
        labels=dict(
            speed_both_seeds_pass=speed_pass,
            four_metric_no_regression=no_regression,
            quality_eval_complete=complete,
            engineering_speedup=engineering,
            note=('Engineering speedup is registered only when both seeds pass '
                  'the paired speed gate and no quality metric regresses beyond '
                  'its frozen 2s gate. Metrics above the positive gate are the '
                  'only allowed quality-benefit claims; within-gate results are '
                  'not evidence of no effect.')))
    _write(args.out, payload)
    print(json.dumps(dict(labels=payload['labels'], pairs={
        name: dict(speed=pair['speed'],
                   metrics={k: v['verdict'] for k, v in pair['quality']['metrics'].items()})
        for name, pair in pairs.items()}), indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
