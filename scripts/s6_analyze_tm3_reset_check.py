#!/usr/bin/env python3
"""T-M3 analysis: is R2's gain real? Fixed-UID re-check (plan.md 12.8.23.3).

Same 21 CAL21 images, scored at three phases around the collapse:

    pre_reset   2999  (opacity_reset_interval=3000, one iteration before it fires)
    post_prune  3101  (the first densify_and_prune with a non-null size threshold is 3100)
    recovery    3400  (that prune + 300)

Frozen decision rule: arm-level gain is real only if the per-MD5 paired delta
(reset01 - reset001) has the SAME SIGN at post_prune and recovery AND the same sign
in both seeds.  The --opacity_reset_value default only moves from 0.01 to 0.1 if, on
top of that, the recovery-phase median gain is >= 0.5 dB and the holdout side does
not regress.  Anything less leaves the default where it is.

    python3 scripts/s6_analyze_tm3_reset_check.py --out docs/stage6/s6_tm3_reset_check.json
"""

import argparse
import csv
import json
import os
import statistics
import sys

PHASES = {'pre_reset': 2999, 'post_prune': 3101, 'recovery': 3400, 'final': 5000}
ARMS = ['reset001', 'reset01']
SEEDS = [0, 1]


def frame_scores(run_dir, iteration, split):
    path = os.path.join(run_dir, 'eval_frames.csv')
    if not os.path.exists(path):
        raise SystemExit('missing %s (run the suite first)' % path)
    out = {}
    with open(path, newline='') as f:
        for row in csv.DictReader(f):
            if (row['split'] == split and int(row['iteration']) == iteration
                    and row['image_md5']):
                out[row['image_md5']] = float(row['psnr'])
    return out


def paired_delta(base, arm):
    shared = sorted(set(base) & set(arm))
    if not shared:
        return None, 0
    diffs = sorted(arm[m] - base[m] for m in shared)
    return statistics.median(diffs), len(shared)


def prune_log(run_dir):
    rows = []
    path = os.path.join(run_dir, 'prune_log.csv')
    if os.path.exists(path):
        with open(path, newline='') as f:
            rows = [r for r in csv.DictReader(f)]
    return rows


def prune_around(run_dir, iteration, window=1):
    for row in prune_log(run_dir):
        if row['kind'] != 'densify_and_prune':
            continue
        if abs(int(row['iteration']) - iteration) <= window:
            return {k: int(row[k] or 0) for k in
                    ('n_before', 'n_after', 'n_prune_opacity', 'n_prune_screen',
                     'n_prune_world', 'n_prune_union')}
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--runs', default='output/s6')
    p.add_argument('--out', default='docs/stage6/s6_tm3_reset_check.json')
    args = p.parse_args()

    report = {'phases': PHASES, 'per_seed': {}, 'summary': {}}
    for seed in SEEDS:
        runs = {arm: os.path.join(args.runs, 'tm3_%s_s%d' % (arm, seed)) for arm in ARMS}
        entry = {}
        for phase, iteration in PHASES.items():
            base = frame_scores(runs['reset001'], iteration, 'fixed_set')
            arm = frame_scores(runs['reset01'], iteration, 'fixed_set')
            median_delta, n = paired_delta(base, arm)
            holdout_base = frame_scores(runs['reset001'], iteration, 'test')
            holdout_arm = frame_scores(runs['reset01'], iteration, 'test')
            holdout_delta, n_holdout = paired_delta(holdout_base, holdout_arm)
            entry[phase] = {
                'iteration': iteration,
                'fixed_frames': n,
                'median_psnr_reset001': statistics.median(base.values()) if base else None,
                'median_psnr_reset01': statistics.median(arm.values()) if arm else None,
                'paired_median_delta_reset01_minus_reset001': median_delta,
                'holdout_frames': n_holdout,
                'holdout_paired_median_delta': holdout_delta,
                'prune_row_reset001': prune_around(runs['reset001'], iteration),
                'prune_row_reset01': prune_around(runs['reset01'], iteration),
            }
        report['per_seed'][str(seed)] = entry

    # Decision rule, straight from 12.8.23.3.
    signs = {}
    for phase in ('post_prune', 'recovery'):
        signs[phase] = [
            None if report['per_seed'][str(seed)][phase][
                'paired_median_delta_reset01_minus_reset001'] is None
            else (report['per_seed'][str(seed)][phase][
                'paired_median_delta_reset01_minus_reset001'] > 0)
            for seed in SEEDS
        ]
    post, recovery = signs['post_prune'], signs['recovery']
    consistent_per_phase = all(None not in v and len(set(v)) == 1 for v in (post, recovery))
    both_phases_same_sign = consistent_per_phase and post[0] == recovery[0]
    recovery_gains = [report['per_seed'][str(seed)]['recovery'][
        'paired_median_delta_reset01_minus_reset001'] for seed in SEEDS]
    recovery_gain_ge_0p5 = all(g is not None and g >= 0.5 for g in recovery_gains)
    holdout_ok = all(
        report['per_seed'][str(seed)][phase]['holdout_paired_median_delta'] is not None
        and report['per_seed'][str(seed)][phase]['holdout_paired_median_delta'] >= 0.0
        for seed in SEEDS for phase in ('post_prune', 'recovery'))

    gain_real = bool(consistent_per_phase and both_phases_same_sign and post[0] is True)
    report['summary'] = {
        'sign_post_prune_per_seed': signs['post_prune'],
        'sign_recovery_per_seed': signs['recovery'],
        'recovery_gain_db_per_seed': recovery_gains,
        'gain_is_real_per_frozen_rule': gain_real,
        'holdout_not_regressing': holdout_ok,
        'recovery_gain_at_least_0p5_db': recovery_gain_ge_0p5,
        'change_opacity_reset_value_default_to_0p1': bool(
            gain_real and recovery_gain_ge_0p5 and holdout_ok),
        'decision': ('keep --opacity_reset_value default at 0.01'
                     if not (gain_real and recovery_gain_ge_0p5 and holdout_ok)
                     else 'raise --opacity_reset_value default to 0.1'),
    }

    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    with open(args.out, 'w') as f:
        json.dump(report, f, indent=2, sort_keys=True)

    for seed in SEEDS:
        print('seed %d' % seed)
        for phase in PHASES:
            d = report['per_seed'][str(seed)][phase]
            print('  %-11s iter %5d  n=%3d  reset001 %7s  reset01 %7s  delta %s  '
                  'holdout delta %s'
                  % (phase, d['iteration'], d['fixed_frames'],
                     ('%.3f' % d['median_psnr_reset001'])
                     if d['median_psnr_reset001'] is not None else 'n/a',
                     ('%.3f' % d['median_psnr_reset01'])
                     if d['median_psnr_reset01'] is not None else 'n/a',
                     ('%+0.3f' % d['paired_median_delta_reset01_minus_reset001'])
                     if d['paired_median_delta_reset01_minus_reset001'] is not None
                     else 'n/a',
                     ('%+0.3f' % d['holdout_paired_median_delta'])
                     if d['holdout_paired_median_delta'] is not None else 'n/a'))
    print('\nsummary: %s' % json.dumps(report['summary'], indent=2, sort_keys=True))
    print('-> %s' % args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
