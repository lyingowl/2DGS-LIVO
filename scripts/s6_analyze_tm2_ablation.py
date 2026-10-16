#!/usr/bin/env python3
"""T-M2 analysis: per-gate ablation on the CAL21 fixed review set (plan.md 12.8.23.2).

Rules are the frozen ones, applied verbatim:

  primary    median PSNR over the CAL21 fixed set at iteration 5000, relative to ctl
  pass       BOTH seeds non-negative vs ctl AND not worse than the no-merge reference
  eliminate  n_gaussians >= 2x ctl AND no quality gain
  extra      the radii gate must report n_prune_screen and the historical regression,
             because switching it on adds a pruning source that never fired before

The regression figure is the CAL21 median change from iteration 3000 to 5000.  These
arms did not run --final_reeval, so it is a checkpoint difference on identical
images, not the exact window-exit -> end-of-run statistic; that distinction is
carried into the output so nobody reads it as the other thing.

    python3 scripts/s6_analyze_tm2_ablation.py --out docs/stage6/s6_tm2_ablation.json
"""

import argparse
import csv
import json
import os
import statistics
import sys

ARMS = ['ctl', 'mergegate', 'radiigate', 'nomerge']
SEEDS = [0, 1]
PRIMARY_ITER = 5000
EARLIER_ITER = 3000


def fixed_set_rows(run_dir, iteration):
    path = os.path.join(run_dir, 'eval_frames.csv')
    if not os.path.exists(path):
        raise SystemExit('missing %s (run the suite first)' % path)
    with open(path, newline='') as f:
        rows = [r for r in csv.DictReader(f)
                if r['split'] == 'fixed_set' and int(r['iteration']) == iteration]
    return {r['image_md5']: float(r['psnr']) for r in rows}


def final_point_count(run_dir):
    """Last logged point count for the run (fps_log carries the trajectory)."""
    path = os.path.join(run_dir, 'fps_log.csv')
    last = 0
    if os.path.exists(path):
        with open(path, newline='') as f:
            for row in csv.DictReader(f):
                try:
                    last = max(last, int(float(row['points'])))
                except (KeyError, ValueError, TypeError):
                    continue
    if last:
        return last
    with open(os.path.join(run_dir, 'loss_log.csv'), newline='') as f:
        for row in csv.DictReader(f):
            last = max(last, int(row['points']))
    return last


def prune_totals(run_dir):
    totals = {'n_prune_opacity': 0, 'n_prune_screen': 0, 'n_prune_world': 0,
              'n_prune_union': 0}
    path = os.path.join(run_dir, 'prune_log.csv')
    if os.path.exists(path):
        with open(path, newline='') as f:
            for row in csv.DictReader(f):
                if row['kind'] != 'densify_and_prune':
                    continue
                for key in totals:
                    totals[key] += int(row[key] or 0)
    return totals


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--runs', default='output/s6')
    p.add_argument('--out', default='docs/stage6/s6_tm2_ablation.json')
    args = p.parse_args()

    per_arm = {}
    for arm in ARMS:
        per_arm[arm] = {}
        for seed in SEEDS:
            run = os.path.join(args.runs, 'tm2_%s_s%d' % (arm, seed))
            late = fixed_set_rows(run, PRIMARY_ITER)
            early = fixed_set_rows(run, EARLIER_ITER)
            per_arm[arm][seed] = {
                'run': run,
                'n_fixed_frames': len(late),
                'median_psnr': statistics.median(late.values()),
                'mean_psnr': sum(late.values()) / len(late),
                'median_psnr_at_%d' % EARLIER_ITER: statistics.median(early.values()),
                'regression_3000_to_5000': (statistics.median(late.values())
                                            - statistics.median(early.values())),
                'peak_points': final_point_count(run),
                'prune_totals': prune_totals(run),
            }

    report = {'arms': per_arm, 'rule': {
        'primary_metric': 'median PSNR over the CAL21 fixed review set at iter %d'
                          % PRIMARY_ITER,
        'pass': 'both seeds non-negative vs ctl AND not worse than nomerge',
        'eliminate': 'peak points >= 2x ctl AND no quality gain',
        'regression_measure': 'CAL21 median PSNR(5000) - PSNR(3000); these arms ran '
                              'without --final_reeval, so it is a checkpoint '
                              'difference on identical images, not the exact '
                              'window-exit -> end statistic',
    }}

    for arm in ARMS:
        verdict = {}
        for seed in SEEDS:
            ctl = per_arm['ctl'][seed]
            nomerge = per_arm['nomerge'][seed]
            me = per_arm[arm][seed]
            verdict[str(seed)] = {
                'delta_vs_ctl': me['median_psnr'] - ctl['median_psnr'],
                'delta_vs_nomerge': me['median_psnr'] - nomerge['median_psnr'],
                'points_ratio_vs_ctl': (me['peak_points'] / ctl['peak_points']
                                         if ctl['peak_points'] else None),
            }
        deltas = [v['delta_vs_ctl'] for v in verdict.values()]
        non_neg = all(d >= 0 for d in deltas)
        not_worse_than_nomerge = all(
            v['delta_vs_nomerge'] >= 0 for v in verdict.values())
        blown_up = all((v['points_ratio_vs_ctl'] or 1.0) >= 2.0 and d <= 0
                       for d, v in zip(deltas, verdict.values()))
        report.setdefault('verdicts', {})[arm] = {
            'per_seed': verdict,
            'pass_gate': bool(non_neg and not_worse_than_nomerge),
            'both_seeds_non_negative_vs_ctl': non_neg,
            'not_worse_than_nomerge': not_worse_than_nomerge,
            'eliminated_by_point_blowup': blown_up,
        }

    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    with open(args.out, 'w') as f:
        json.dump(report, f, indent=2, sort_keys=True)

    print('arm          seed  fixed  medianPSNR  d_vs_ctl  d_vs_nomerge  '
          'points   screen  world   reg_3k_to_5k')
    for arm in ARMS:
        for seed in SEEDS:
            d = per_arm[arm][seed]
            ctl = per_arm['ctl'][seed]
            nom = per_arm['nomerge'][seed]
            print('%-12s %d    %3d   %9.3f  %+8.3f  %+11.3f  %7d  %6d  %5d  %+8.3f'
                  % (arm, seed, d['n_fixed_frames'], d['median_psnr'],
                     d['median_psnr'] - ctl['median_psnr'],
                     d['median_psnr'] - nom['median_psnr'],
                     d['peak_points'], d['prune_totals']['n_prune_screen'],
                     d['prune_totals']['n_prune_world'],
                     d['regression_3000_to_5000']))
    print()
    for arm in ARMS:
        v = report['verdicts'][arm]
        print('%-12s gate_pass=%s non_neg=%s not_worse_than_nomerge=%s blown_up=%s'
              % (arm, v['pass_gate'], v['both_seeds_non_negative_vs_ctl'],
                 v['not_worse_than_nomerge'], v['eliminated_by_point_blowup']))
    print('\n-> %s' % args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
