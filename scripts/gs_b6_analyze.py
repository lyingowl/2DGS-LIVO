#!/usr/bin/env python3
"""GS-B6 read-only analysis: two independent seed pairs, ON - OFF.

pair0: global seed 0, ON -> OFF; pair1: global seed 1, OFF -> ON.
The B4 full-precision gate is reused unchanged and never re-estimated.
"""
import argparse
import csv
import json
import shutil
import statistics
from pathlib import Path

import gs_b5_analyze as b5

ROOT = Path(__file__).resolve().parents[1]


def _load(path):
    return json.loads(Path(path).read_text())


def _mean(entry):
    return entry['mean'] if entry else None


def _pair_gate(sets, gates):
    fixed = sets['fixed40']
    last = sets['last_train_98']
    conditions = {
        'fixed40_psnr_gt': (_mean(fixed['psnr']) is not None
                            and _mean(fixed['psnr']) > gates[('fixed40', 'psnr')]),
        'fixed40_ssim_ge_neg': (_mean(fixed['ssim']) is not None
                                and _mean(fixed['ssim'])
                                >= -gates[('fixed40', 'ssim')]),
        'last98_psnr_ge_neg': (_mean(last['psnr']) is not None
                               and _mean(last['psnr'])
                               >= -gates[('last_train_98', 'psnr')]),
        'last98_ssim_ge_neg': (_mean(last['ssim']) is not None
                               and _mean(last['ssim'])
                               >= -gates[('last_train_98', 'ssim')]),
    }
    complete = bool(
        fixed['n'] == 40 and last['n'] == 98
        and fixed.get('missing_other', 0) == 0
        and last.get('missing_other', 0) == 0)
    return dict(conditions=conditions, complete=complete,
                passed=bool(complete and all(conditions.values())))


def _update_dist(service):
    rows = service.get('per_accepted_train', {}).get('rows', [])
    values = [float(row['valid_updates']) for row in rows]
    dist = b5._dist(values)
    dist['accepted_train_n'] = len(values)
    dist['zero_update_frames'] = int(sum(1 for value in values if value <= b5.EPS))
    dist['rows_in_W'] = int(sum(1 for row in rows if row.get('in_window') is True))
    dist['valid_updates_in_W'] = int(sum(
        int(row.get('valid_update_in_window') is True) for row in rows))
    return dist


def _load_arm(attempt, eval_dir, service_path):
    attempt = Path(attempt).resolve()
    run_dir = b5._run_dir(attempt)
    service = _load(service_path)
    eval_summary = _load(Path(eval_dir) / 'summary.json')
    return dict(
        attempt=attempt,
        run_dir=run_dir,
        eval_dir=Path(eval_dir).resolve(),
        service=service,
        eval_summary=eval_summary,
        service_metrics=b5._service_metrics(run_dir, service, eval_summary),
        history=b5._history_metrics(run_dir, service),
        update_dist=_update_dist(service),
        run_result=_load(attempt / 'run_result.json'),
    )


def _compare_pair(name, on, off, gates, reference_evals):
    on_rows, on_by_key = b5._load_eval(on['eval_dir'])
    off_rows, off_by_key = b5._load_eval(off['eval_dir'])
    comparison = b5._compare('ON_minus_OFF', on_rows, off_by_key, gates)
    sets = comparison['sets']
    gate = _pair_gate(sets, gates)
    refs = {}
    for ref_name, (ref_eval, ref_rows, ref_by_key) in reference_evals.items():
        refs[ref_name] = {
            'ON': b5._compare('ON_minus_' + ref_name, on_rows, ref_by_key,
                              gates)['sets'],
            'OFF': b5._compare('OFF_minus_' + ref_name, off_rows, ref_by_key,
                               gates)['sets'],
        }
    return dict(
        name=name,
        seeds=dict(ON=int(on['run_result'].get('global_seed')),
                   OFF=int(off['run_result'].get('global_seed'))),
        comparison={key: value for key, value in comparison.items()
                    if key != 'paired_rows'},
        paired_rows=comparison['paired_rows'],
        pair_gate=gate,
        service=dict(ON=on['service_metrics'], OFF=off['service_metrics']),
        history=dict(ON=on['history'], OFF=off['history']),
        updates=dict(ON=on['update_dist'], OFF=off['update_dist']),
        status=dict(
            ON=dict(status=on['run_result'].get('status'),
                    handshake_ok=bool(on['run_result'].get('handshake', {}).get('ok')),
                    checkpoint=on['eval_summary']['checkpoint']),
            OFF=dict(status=off['run_result'].get('status'),
                     handshake_ok=bool(off['run_result'].get('handshake', {}).get('ok')),
                     checkpoint=off['eval_summary']['checkpoint']),
        ),
        references=refs,
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--pair0-on-attempt', required=True)
    parser.add_argument('--pair0-off-attempt', required=True)
    parser.add_argument('--pair1-on-attempt', required=True)
    parser.add_argument('--pair1-off-attempt', required=True)
    parser.add_argument('--pair0-on-eval', required=True)
    parser.add_argument('--pair0-off-eval', required=True)
    parser.add_argument('--pair1-on-eval', required=True)
    parser.add_argument('--pair1-off-eval', required=True)
    parser.add_argument('--pair0-on-service', required=True)
    parser.add_argument('--pair0-off-service', required=True)
    parser.add_argument('--pair1-on-service', required=True)
    parser.add_argument('--pair1-off-service', required=True)
    parser.add_argument('--noise', required=True)
    parser.add_argument('--b1-eval', default='')
    parser.add_argument('--r1-eval', default='')
    parser.add_argument('--b5-off-eval', default='')
    parser.add_argument('--b5-on-eval', default='')
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    noise = _load(args.noise)
    gates = {(row['set_or_segment'], row['metric']): row['threshold_2s']
             for row in noise['table']}
    gate_rows = [dict(set_or_segment=row['set_or_segment'],
                      metric=row['metric'],
                      threshold_2s=row['threshold_2s'],
                      n=row['n'], status=row['status'])
                 for row in noise['table']]

    reference_evals = {}
    reference_meta = {}
    for name, path in (('B1', args.b1_eval), ('R1', args.r1_eval),
                       ('B5_OFF', args.b5_off_eval), ('B5_ON', args.b5_on_eval)):
        if path and Path(path).is_dir():
            rows, by_key = b5._load_eval(path)
            reference_evals[name] = (Path(path).resolve(), rows, by_key)
            reference_meta[name] = dict(path=str(Path(path).resolve()),
                                        n_rows=len(rows))

    pair0 = _compare_pair(
        'pair0_seed0',
        _load_arm(args.pair0_on_attempt, args.pair0_on_eval,
                  args.pair0_on_service),
        _load_arm(args.pair0_off_attempt, args.pair0_off_eval,
                  args.pair0_off_service),
        gates, reference_evals)
    pair1 = _compare_pair(
        'pair1_seed1',
        _load_arm(args.pair1_on_attempt, args.pair1_on_eval,
                  args.pair1_on_service),
        _load_arm(args.pair1_off_attempt, args.pair1_off_eval,
                  args.pair1_off_service),
        gates, reference_evals)

    pairs = dict(pair0=pair0, pair1=pair1)
    complete = all(pair['pair_gate']['complete'] for pair in pairs.values())
    passed = [name for name, pair in pairs.items()
              if pair['pair_gate']['complete'] and pair['pair_gate']['passed']]
    if not complete:
        label = 'no_conclusion'
        reason = 'at least one pair lacks a complete valid ON/OFF endpoint set'
    elif len(passed) == 2:
        label = 'two_seed_supported'
        reason = 'both pairs satisfy the frozen B4 full-precision gate'
    elif len(passed) == 1:
        label = 'partial_support'
        reason = 'exactly one pair satisfies the frozen B4 gate'
    else:
        label = 'insufficient_repeat_support'
        reason = 'neither pair satisfies the frozen B4 gate'

    with open(out / 'b6_paired_rows.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(
            stream, fieldnames=['pair', 'comparison', 'set', 'image_md5',
                                'source_time', 'source_progress_sec',
                                'delta_psnr', 'delta_ssim'])
        writer.writeheader()
        for pair_name, pair in pairs.items():
            for row in pair['paired_rows']:
                writer.writerow(dict(pair=pair_name, **row))

    for pair_name, pair, on_eval, off_eval in (
            ('pair0', pair0, args.pair0_on_eval, args.pair0_off_eval),
            ('pair1', pair1, args.pair1_on_eval, args.pair1_off_eval)):
        for arm, path in (('ON', on_eval), ('OFF', off_eval)):
            shutil.copyfile(Path(path) / 'per_image.csv',
                            out / ('per_frame_%s_%s.csv'
                                   % (pair_name, arm.lower())))

    payload = dict(
        schema='gs-b6-analysis-v1',
        inputs=dict(
            pair0=dict(on_attempt=str(Path(args.pair0_on_attempt).resolve()),
                       off_attempt=str(Path(args.pair0_off_attempt).resolve()),
                       on_eval=str(Path(args.pair0_on_eval).resolve()),
                       off_eval=str(Path(args.pair0_off_eval).resolve())),
            pair1=dict(on_attempt=str(Path(args.pair1_on_attempt).resolve()),
                       off_attempt=str(Path(args.pair1_off_attempt).resolve()),
                       on_eval=str(Path(args.pair1_on_eval).resolve()),
                       off_eval=str(Path(args.pair1_off_eval).resolve())),
            noise=str(Path(args.noise).resolve()),
            noise_sha256=b5._sha256(args.noise),
            references=reference_meta,
        ),
        pairing=dict(key='image_md5 + source_time (rounded to 6 decimals)',
                     tail43_rule='derived from last_train_98 with '
                                 'source_progress_sec in [125,140)',
                     note='run-local uid/occurrence_id are never used to join runs'),
        gates=gate_rows,
        gate_source=noise.get('scale_rule'),
        gate_repeat=noise.get('repeat'),
        gate_rule=dict(
            fixed40_psnr='> +threshold_2s',
            fixed40_ssim='>= -threshold_2s',
            last98_psnr='>= -threshold_2s',
            last98_ssim='>= -threshold_2s',
            tail43='diagnostic only, no gate decision',
        ),
        pairs={name: {key: value for key, value in pair.items()
                      if key != 'paired_rows'}
               for name, pair in pairs.items()},
        decision=dict(label=label, reason=reason,
                      passing_pairs=passed, complete=complete,
                      rule='two pairs pass -> two_seed_supported; exactly one -> '
                           'partial_support; neither -> insufficient_repeat_support; '
                           'missing complete pair -> no_conclusion'),
        notes=[
            'Main comparison is ON - this-round OFF within each seed pair.',
            'B1/R1/B5 values are drift references only and add no gate.',
            'Zero-update replay/selection rows stay in their denominators.',
            'W and full-run service windows are reported separately.',
            'Within-gate means no difference beyond the empirical gate, not '
            'equivalence or statistical significance.',
        ],
    )
    (out / 'b6_analysis.json').write_text(
        json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(decision=payload['decision'],
                          pair0=pair0['pair_gate'],
                          pair1=pair1['pair_gate']),
                     indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
