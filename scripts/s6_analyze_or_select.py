#!/usr/bin/env python3
"""T-OR-2 selector: R0-R3 arm metrics and the frozen §12.8.21.7 decision rule.

Reads the three artifacts every arm run produces (prune_log.csv, prequential_eval.csv,
loss_log.csv) and emits docs/stage6/s6_or_select_summary.json plus a printed table.

Why prune_log.csv is the input at all: the collapse is a two-step event that the point
trajectory in loss_log.csv cannot express -- reset_opacity() caps every Gaussian at
--opacity_reset_value, and the map only loses points one densification cycle later, when
those capped points still sit below --opacity_cull. §12.8.21.6 also needs the three prune
categories kept apart, since "the reset pruned them" and "size pruning removed them" are
different explanations.

Three measurement notes that change the numbers if ignored:

1. The collapse ratio is read off the densify row at iteration size_prune_from_iter+100
   (3100 by default), because §12.8.21.7 states the rule on that row literally. R3 turns
   resets off (--opacity_reset_interval 100000), so a "first prune cycle after the last
   reset" definition would be undefined for exactly the arm that needs no special case.
   Both readings are reported when a reset exists.
2. The denominator is that row's own n_before, not the previous cycle's n_after: with
   merge_every=5 (default) a Gaussian merge can run inside the same iteration as the reset
   (densify cycle 25 = iter 3000), and the merge -- not a prune -- is what makes the reset
   row's n_before differ from the 3000 prune row's n_after.
3. The pre/post split uses the run's recorded size_prune_from_iter, not
   opacity_reset_interval, since §12.8.21.4 fixes size pruning at iter>3000 for every arm
   while R3 pushes opacity_reset_interval out to 100000.

Run with:

    python3 scripts/s6_analyze_or_select.py \
        --run R0:0=output/s6/r3or_R0_s0 --run R0:1=output/s6/r3or_R0_s1 ... \
        --masks docs/stage6/s6_r3q1_calibration_pack/masks --out docs/stage6/s6_or_select_summary.json
"""

import argparse
import csv
import glob
import json
import os
import statistics
import sys

# §12.8.21.7 pre-registered numbers. Named constants so a change has to be an explicit edit
# to this file, not a flag added while looking at a single report run.
#
# Rule 1 amendment (ruled 2026-10-15, registered in plan.md §12.8.21.7-R1a): the frozen
# "R0 ratio < 0.2" was calibrated on the audit config that carried
# --prequential_point_cloud_ingest, which §12.8.21.5 forbids here. The control runs show it:
# same replay/seed/arms, ingest ON gives 0.069/0.054 and 19188/14995 survivors (matching the
# audit's recorded "残存 1.1–1.6 万点"), ingest OFF gives 0.275/0.257. So validity is now the
# quality reading the point ratio was only proxying: R0 must lose >= 5 dB post vs pre.
# The point ratio is still computed and reported for every arm, just no longer as the gate.
COLLAPSE_DROP_DB = 5.0             # rule 1 (amended): R0 pre-minus-post PSNR_full median
SUPERSEDED_POINT_RATIO = 0.2       # rule 1 (original frozen text, kept for the audit trail)
ELIMINATION_RATIO = 0.5            # rule 2: an arm BELOW this at iter 3100 still collapses -> eliminated
TIE_DB = 0.5                       # rule 3: differences below this count as a tie
ARM_PRECEDENCE = ['R1', 'R2', 'R3']  # rule 3 tie-break: keeping the reset beats bypassing it
SPEED_FLAG_PCT = 15.0              # rule 3: flag it, never let it change the selection
CALIBRATION_FRAMES = 21
DENSIFY_INTERVAL_FALLBACK = 100


def _median(values):
    vals = [v for v in values if v is not None]
    return statistics.median(vals) if vals else None


def _read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return list(csv.DictReader(f))


def _num(row, key, cast=float):
    raw = row.get(key, '')
    if raw in (None, '', 'nan', 'inf'):
        return None
    try:
        return cast(float(raw))
    except ValueError:
        return None


def _fmt(value, spec='{:.3f}', dash='-'):
    return spec.format(value) if value is not None else dash


def _collapse_fields(row):
    if not row:
        return None
    nb, na = _num(row, 'n_before', int), _num(row, 'n_after', int)
    return {
        'iteration': int(float(row['iteration'])),
        'n_before': nb,
        'n_after': na,
        'ratio': (na / nb) if (nb and na is not None) else None,
        'n_clone': _num(row, 'n_clone', int),
        'n_split': _num(row, 'n_split', int),
        'n_split_parents': _num(row, 'n_split_parents', int),
        'n_prune_opacity': _num(row, 'n_prune_opacity', int),
        'n_prune_screen': _num(row, 'n_prune_screen', int),
        'n_prune_world': _num(row, 'n_prune_world', int),
        'n_prune_union': _num(row, 'n_prune_union', int),
        'size_threshold': _num(row, 'size_threshold', int),
    }


def _post_row_detail(rows):
    """Per-frame post-group values. §12.8.21.6's median over ~5 frames is floor-dominated
    (a collapsed map renders held-out views as pure background), so the median alone hides
    which frames are at the floor; report every row."""
    return [{'uid': r['uid'], 'iteration': _num(r, 'iteration', int),
             'psnr_full': _num(r, 'psnr_full'), 'psnr_static': _num(r, 'psnr_static'),
             'psnr_dynamic': _num(r, 'psnr_dynamic'),
             'n_dynamic_pixels': _num(r, 'n_dynamic_pixels', int)} for r in rows]


def load_run(arm, seed, path, mask_uids):
    cfg = {}
    cfg_path = os.path.join(path, 'slam_cfg.json')
    if os.path.exists(cfg_path):
        with open(cfg_path) as f:
            j = json.load(f)
        optimization = j.get('optimization') or {}
        cfg = {
            'opacity_reset_value': j.get('opacity_reset_value'),
            'size_prune_from_iter': j.get('size_prune_from_iter'),
            'opacity_cull': j.get('opacity_cull'),
            'opacity_reset_interval': optimization.get('opacity_reset_interval'),
            'densification_interval': optimization.get('densification_interval'),
            'iterations': optimization.get('iterations'),
        }

    size_prune_from = cfg.get('size_prune_from_iter') or 3000
    interval = cfg.get('densification_interval') or DENSIFY_INTERVAL_FALLBACK
    target_iteration = size_prune_from + interval

    rows = _read_csv(os.path.join(path, 'prune_log.csv'))
    densify = [r for r in rows if r.get('kind') == 'densify_and_prune']
    resets = [r for r in rows if r.get('kind') == 'opacity_reset']

    # Rule 1/2 read the row at iter 3100, which exists in every arm.
    at_target = [r for r in densify if int(float(r['iteration'])) == target_iteration]
    gate = _collapse_fields(at_target[0] if at_target else None)

    # Descriptive only: the same cycle plus the reset it came out of.
    around_reset = None
    if resets and gate:
        prior = [r for r in resets if int(float(r['iteration'])) <= gate['iteration']]
        if prior:
            reset_row = prior[-1]
            around_reset = {
                'reset_iteration': int(float(reset_row['iteration'])),
                'op_p50_pre_reset': _num(reset_row, 'op_p50_before'),
                'op_p50_post_reset': _num(reset_row, 'op_p50_after'),
                'n_before_reset_row': _num(reset_row, 'n_before', int),
                'op_p50_after_gate_prune': _num(at_target[0], 'op_p50_after'),
                'op_p95_after_gate_prune': _num(at_target[0], 'op_p95_after'),
            }
    recovery = [{'iteration': int(float(r['iteration'])), 'n_after': _num(r, 'n_after', int)}
                for r in densify
                if gate and gate['iteration'] <= int(float(r['iteration'])) <= gate['iteration'] + 900]

    pq = _read_csv(os.path.join(path, 'prequential_eval.csv'))
    calib = [r for r in pq if r.get('uid') in mask_uids and r.get('first_eval') == '1'
             and r.get('mask_found') == '1']
    pre = [r for r in calib if (_num(r, 'iteration', int) or 0) < size_prune_from]
    post = [r for r in calib if (_num(r, 'iteration', int) or 0) >= target_iteration]
    between = len(calib) - len(pre) - len(post)
    pre_psnr_median = _median([_num(r, 'psnr_full') for r in pre])
    post_psnr_median = _median([_num(r, 'psnr_full') for r in post])
    quality_delta_db = (pre_psnr_median - post_psnr_median
                        if None not in (pre_psnr_median, post_psnr_median) else None)

    loss = _read_csv(os.path.join(path, 'loss_log.csv'))

    def _iter_ms_median(lo, hi):
        med = _median([_num(r, 'iter_total_sec') for r in loss
                       if _num(r, 'iteration', int) is not None and lo <= _num(r, 'iteration', int) <= hi])
        return med * 1000.0 if med is not None else None

    return {
        'arm': arm, 'seed': seed, 'path': path, 'params': cfg,
        'gate_iteration': target_iteration,
        'prune_rows': len(rows), 'reset_rows': len(resets),
        'gate': gate, 'gate_plus_reset_context': around_reset,
        'recovery_trajectory': recovery,
        'quality_delta_pre_minus_post_db': quality_delta_db,
        'calibration': {
            'n_first_eval_rows': len(calib),
            'n_pre': len(pre), 'n_post': len(post), 'n_between_pre_and_post': between,
            'psnr_full_pre_median': pre_psnr_median,
            'psnr_full_post_median': post_psnr_median,
            'psnr_static_pre_median': _median([_num(r, 'psnr_static') for r in pre]),
            'psnr_static_post_median': _median([_num(r, 'psnr_static') for r in post]),
            'psnr_dynamic_pre_median': _median([_num(r, 'psnr_dynamic') for r in pre]),
            'psnr_dynamic_post_median': _median([_num(r, 'psnr_dynamic') for r in post]),
            'first_eval_iterations': sorted({_num(r, 'iteration', int) for r in calib}),
            'post_rows': _post_row_detail(post),
            'pre_rows': _post_row_detail(pre),
        },
        'timing': {
            'iter_total_median_200_3000_ms': _iter_ms_median(200, 3000),
            'iter_total_median_3100_end_ms': _iter_ms_median(target_iteration, 10 ** 9),
        },
        'points': {
            'median': _median([_num(r, 'points', int) for r in loss]),
            'peak': max([_num(r, 'points', int) for r in loss if _num(r, 'points', int)] or [0]),
        },
    }


def decide(runs):
    """Apply §12.8.21.7 rule by rule, recording every rule's inputs."""
    out = {'validity': {}, 'eliminated': [], 'selected_arm': None, 'decision': []}
    by_arm = {}
    for r in runs:
        by_arm.setdefault(r['arm'], []).append(r)

    # Rule 1: validity of the whole group.
    checks = [{'arm': r['arm'], 'seed': r['seed'],
               'calibration_rows_21': r['calibration']['n_first_eval_rows'] == CALIBRATION_FRAMES,
               'has_gate_iteration_row': r['gate'] is not None} for r in runs]
    r0_runs = by_arm.get('R0', [])
    r0_ratios = [r['gate']['ratio'] if r['gate'] else None for r in r0_runs]
    r0_deltas = [r['quality_delta_pre_minus_post_db'] for r in r0_runs]
    group_valid = (all(c['calibration_rows_21'] and c['has_gate_iteration_row'] for c in checks)
                   and all(d is not None and d >= COLLAPSE_DROP_DB for d in r0_deltas))
    out['validity'] = {
        'per_run': checks,
        'r0_quality_delta_db': r0_deltas,
        'r0_must_lose_at_least_db': COLLAPSE_DROP_DB,
        'criterion': 'amended §12.8.21.7 rule 1: R0 post-group PSNR_full median must fall '
                     '>= %.1f dB below its pre-group median (see §12.8.21.7-R1a)' % COLLAPSE_DROP_DB,
        'r0_gate_ratios_descriptive': [None if v is None else round(v, 4) for v in r0_ratios],
        'original_frozen_point_ratio': SUPERSEDED_POINT_RATIO,
        'group_valid': group_valid,
    }
    out['decision'].append(
        'rule 1 (amended): group_valid=%s r0_pre-minus-post_db=%s (need >= %.1f); point ratios '
        'kept as descriptive: %s'
        % (group_valid, [None if d is None else round(d, 2) for d in r0_deltas],
           COLLAPSE_DROP_DB, [None if v is None else round(v, 4) for v in r0_ratios]))
    if not group_valid:
        out['decision'].append('NO ARM SELECTED (rule 1: R0 did not reproduce the collapse)')
        return out

    # Rule 2: an arm is eliminated if ANY seed still collapses at iter 3100, i.e. if its
    # n_after/n_before is BELOW 0.5 (§12.8.21.7 wording: "n_after/n_before < 0.5 的臂淘汰").
    # No arm gets a carve-out: R3 never resets, so its ratio stays near 1 and it survives
    # rule 2 by construction -- the plan's "R3 不作为首选修法" is expressed by the tie-break
    # precedence R1 > R2 > R3 in rule 3, not by exempting it here.
    survivors = {}
    for arm in sorted(by_arm):
        if arm == 'R0':
            continue
        ratios = [r['gate']['ratio'] for r in by_arm[arm] if r['gate'] and r['gate']['ratio'] is not None]
        if not ratios:
            out['decision'].append('rule 2: %s has no gate ratio, cannot judge' % arm)
            continue
        if any(v < ELIMINATION_RATIO for v in ratios):
            out['eliminated'].append({'arm': arm, 'ratios': [round(v, 4) for v in ratios]})
            out['decision'].append('rule 2: eliminated %s ratios=%s' % (arm, [round(v, 4) for v in ratios]))
        else:
            survivors[arm] = by_arm[arm]
            out['decision'].append('rule 2: %s kept ratios=%s' % (arm, [round(v, 4) for v in ratios]))

    if not survivors:
        out['decision'].append('NO ARM SELECTED (rule 2 eliminated every arm)')
        return out

    # Rule 3: highest post-group PSNR_full median averaged over seeds; ties -> precedence.
    scored = []
    for arm in sorted(survivors):
        vals = [r['calibration']['psnr_full_post_median'] for r in survivors[arm]
                if r['calibration']['psnr_full_post_median'] is not None]
        scored.append({'arm': arm,
                       'post_psnr_full_mean_of_seed_medians': (sum(vals) / len(vals)) if vals else None,
                       'per_seed': vals})
    scored = [s for s in scored if s['post_psnr_full_mean_of_seed_medians'] is not None]
    scored.sort(key=lambda s: -s['post_psnr_full_mean_of_seed_medians'])
    out['scored'] = scored
    if not scored:
        out['decision'].append('NO ARM SELECTED (no post-group PSNR available)')
        return out
    best = scored[0]
    tied = [s['arm'] for s in scored
            if best['post_psnr_full_mean_of_seed_medians']
            - s['post_psnr_full_mean_of_seed_medians'] < TIE_DB]
    chosen = next((a for a in ARM_PRECEDENCE if a in tied), best['arm'])
    out['selected_arm'] = chosen
    out['tied_arms'] = tied
    out['decision'].append(
        'rule 3: top=%s %.3f dB, tied within %.1f dB=%s, precedence %s -> selected %s'
        % (best['arm'], best['post_psnr_full_mean_of_seed_medians'], TIE_DB, tied, ARM_PRECEDENCE, chosen))

    # Speed note: flag only, never changes the selection.
    ctl = _median([r['timing']['iter_total_median_200_3000_ms'] for r in by_arm.get('R0', [])])
    for s in scored:
        if s['arm'] != chosen:
            continue
        cand = _median([r['timing']['iter_total_median_200_3000_ms'] for r in survivors[s['arm']]])
        if ctl and cand:
            pct = 100.0 * (cand - ctl) / ctl
            out['speed_flag'] = {'selected_ms_median': cand, 'r0_ms_median': ctl,
                                 'delta_pct': pct, 'flagged': pct > SPEED_FLAG_PCT}
            out['decision'].append(
                'speed: %s %.2f ms vs R0 %.2f ms = %+.1f%% (%s)'
                % (s['arm'], cand, ctl, pct,
                   'FLAGGED, reported only' if pct > SPEED_FLAG_PCT else 'within tolerance'))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', action='append', required=True, metavar='ARM:SEED=DIR',
                    help='e.g. R0:0=output/s6/r3or_R0_s0 (repeat for every arm/seed)')
    ap.add_argument('--masks', default='docs/stage6/s6_r3q1_calibration_pack/masks',
                    help='calibration mask dir; its kf{uid:06d}.png set defines the 21 frames')
    ap.add_argument('--out', default='docs/stage6/s6_or_select_summary.json')
    args = ap.parse_args()

    # Mask files are kf000007.png while prequential_eval.csv stores uid as a bare int.
    mask_uids = {str(int(os.path.basename(p)[2:-4]))
                 for p in glob.glob(os.path.join(args.masks, 'kf*.png'))}
    if len(mask_uids) != CALIBRATION_FRAMES:
        print('WARNING: mask dir has %d uids, §12.8.21.7 rule 1 expects %d'
              % (len(mask_uids), CALIBRATION_FRAMES), file=sys.stderr)

    runs = []
    for spec in args.run:
        label, _, path = spec.partition('=')
        arm, _, seed = label.partition(':')
        runs.append(load_run(arm, int(seed), path, mask_uids))

    summary = {'mask_uids': len(mask_uids), 'runs': runs, 'selection': decide(runs)}
    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, 'w') as f:
        json.dump(summary, f, indent=2, sort_keys=True)

    header = ('%-5s%-5s%10s%9s%9s%9s%9s%8s%9s%8s%9s%10s'
              % ('arm', 'seed', 'ratio@3100', 'op', 'screen', 'world', 'union',
                 'pre dB', 'post dB', 'Δ dB', 'ms 2-3k', 'peak pts'))
    print(header)
    for r in runs:
        g = r['gate'] or {}
        cal = r['calibration']
        t = r['timing']
        print('%-5s%-5s%10s%9s%9s%9s%9s%8s%9s%8s%9s%10s' % (
            r['arm'], r['seed'],
            _fmt(g.get('ratio')),
            _fmt(g.get('n_prune_opacity'), '{:.0f}'),
            _fmt(g.get('n_prune_screen'), '{:.0f}'),
            _fmt(g.get('n_prune_world'), '{:.0f}'),
            _fmt(g.get('n_prune_union'), '{:.0f}'),
            _fmt(cal['psnr_full_pre_median'], '{:.2f}'),
            _fmt(cal['psnr_full_post_median'], '{:.2f}'),
            _fmt(r['quality_delta_pre_minus_post_db'], '{:.2f}'),
            _fmt(t['iter_total_median_200_3000_ms'], '{:.1f}'),
            _fmt(r['points']['peak'], '{:.0f}')))
    for line in summary['selection']['decision']:
        print('  * ' + line)
    print('summary -> %s' % args.out)


if __name__ == '__main__':
    main()
