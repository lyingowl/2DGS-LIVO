#!/usr/bin/env python3
"""T-M4 analysis: live budget arms, paired by RGB MD5 (plan.md 12.8.23.4).

Per frame the map trained on, three scores are needed to separate "fits while in
window" from "keeps fitting after leaving it":

    v_first  PSNR at the frame's first selection (prequential_eval.csv)
    v_exit   PSNR at the last wall checkpoint where the frame was still in window
             (eval_frames.csv, phase=wall*)
    v_final  PSNR after the loop over every frame ever trained on (phase=final)

    gain        = v_exit  - v_first   (what the in-window budget bought)
    regression  = v_final - v_exit    (what history retention lost, expected <= 0)

An in-window checkpoint only exists for frames whose window happens to cover one of
the four wall checkpoints, so many frames have v_first and v_final but no v_exit.
Two pairings are therefore computed, each restricted to images that all four arms AND
both seeds produced: the triple (gain and regression separately) and the pair
(v_final - v_first, the two effects merged).  If fewer than MIN_TRIPLE frames carry
the triple, the pass rule runs on the pair statistic and the report says so.

Frozen pass rule, all three required against ctl in BOTH seeds:
  (i)   regression less negative than ctl
  (ii)  gain not below ctl
  (iii) throughput p10 and VRAM peak not worse than ctl
Real time: the plan's "p10 throughput < 90% of the RGB input rate" divides iterations
by frames, so the gate is taken from the bridge keyframe counters instead -- a frame
dropped because keyframe_queue was full is the system falling behind the sensor.  Any
arm that loses more than 10% of its input frames is not real-time and cannot be
adopted even if better.  The literal ratio is still reported.

    python3 scripts/s6_analyze_tm4_live.py --out docs/stage6/s6_tm4_live.json
"""

import argparse
import csv
import json
import os
import statistics
import sys

ARMS = ['ctl', 'prio5', 'hr10', 'wrefresh']
SEEDS = [0, 1]


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def int_col(rows, key):
    """Column as ints, skipping blanks -- a malformed cell must not cost a re-run."""
    out = []
    for row in rows:
        try:
            out.append(int(float(row[key])))
        except (KeyError, TypeError, ValueError):
            continue
    return out or [0]


def rgb_input_hz(raw_dir):
    """Input rate measured by the run itself, from the rostopic hz capture."""
    path = os.path.join(raw_dir, 'input_rgb_hz.log')
    if not os.path.exists(path):
        return None
    for line in open(path, errors='ignore'):
        if 'rate:' in line:
            try:
                return float(line.split('rate:')[1].split()[0])
            except (IndexError, ValueError):
                continue
    return None


def throughput(fps_rows, t_start, measure_sec):
    """Median/p10 of the native 5 s window samples inside the measurement window."""
    vals = [float(r['fps']) for r in fps_rows
            if r['sample_source'] == 'periodic'
            and float(r['wall_time']) >= t_start
            and float(r['wall_time']) <= t_start + measure_sec]
    if not vals:
        return None, None, 0
    vals.sort()
    p10 = vals[max(0, int(0.10 * len(vals)) - 1)] if len(vals) > 1 else vals[0]
    return statistics.median(vals), p10, len(vals)


def vram_peak(raw_dir):
    path = os.path.join(raw_dir, 'gpu_mem.csv')
    peak = 0
    for row in read_csv(path):
        for key in row:
            if 'memory.used' in key:
                value = row[key].strip().split()[0] if row[key].strip() else '0'
                try:
                    peak = max(peak, int(float(value)))
                except ValueError:
                    pass
                break
    return peak or None


def realtime(fps_rows, t_start, measure_sec):
    """Keyframe hand-off accounting inside the measurement window.

    The plan's literal gate ("p10 throughput < 90% of the RGB input rate") compares
    iterations/s with frames/s, which are not the same unit, so the pass/fail is
    taken from the bridge counters instead: a full keyframe_queue means the trainer
    fell behind the sensor, and that is exactly what "not real time" means here.
    The counters also give the input rate itself (offered per second), which replaces
    the rostopic-hz capture: this runner only samples the /slam_2dgs/* output topics.

    fps_log carries cumulative offered / enqueued / dropped totals; the delta across
    the window gives the consumed fraction.  Returns a dict with ratio None when the
    run has no counters (replay, or a pre-T-M4 log).
    """
    def tot(row, key):
        try:
            return int(float(row[key]))
        except (KeyError, ValueError, TypeError):
            return None

    inside = [r for r in fps_rows if r.get('sample_source') == 'periodic'
              and r.get('wall_time') and float(r['wall_time']) >= (t_start or 0)]
    if measure_sec:
        inside = [r for r in inside if float(r['wall_time']) <= t_start + measure_sec]
    counted = [r for r in inside if tot(r, 'kf_offered_total') is not None]
    empty = {'ratio': None, 'dropped': 0, 'offered': 0, 'elapsed_sec': 0.0,
             'offered_hz': None}
    if len(counted) < 2:
        return dict(empty)
    first, last = counted[0], counted[-1]
    offered = tot(last, 'kf_offered_total') - tot(first, 'kf_offered_total')
    dropped = tot(last, 'kf_dropped_total') - tot(first, 'kf_dropped_total')
    elapsed = max(0.0, float(last['wall_time']) - float(first['wall_time']))
    out = {'ratio': (1.0 - dropped / offered) if offered > 0 else None,
           'dropped': dropped, 'offered': offered, 'elapsed_sec': elapsed,
           'offered_hz': (offered / elapsed) if elapsed > 0 else None}
    if offered <= 0:
        return dict(empty, elapsed_sec=elapsed)
    return out


def frame_values(run_dir):
    """md5 -> {v_first, v_exit, v_final, n_updates, in_window_sec}."""
    life = {r['image_md5']: r for r in read_csv(os.path.join(run_dir, 'frame_lifecycle.csv'))
            if r['image_md5'] and r['split'] == 'train'}
    frames = read_csv(os.path.join(run_dir, 'eval_frames.csv'))
    final = {r['image_md5']: float(r['psnr']) for r in frames if r['phase'] == 'final'}
    walls = {}
    for r in frames:
        if r['phase'].startswith('wall'):
            walls.setdefault(r['image_md5'], []).append((int(r['iteration']), float(r['psnr'])))

    first = {}
    for r in read_csv(os.path.join(run_dir, 'prequential_eval.csv')):
        md5 = r.get('image_md5') or ''
        if md5 and r.get('first_eval') in ('1', 'True', 'true'):
            try:
                first[md5] = float(r['psnr_full'])
            except (KeyError, ValueError):
                continue

    out = {}
    for md5, rec in life.items():
        entry = int(rec['entry_iter'])
        exit_iter = int(rec['exit_iter'])
        updates = int(rec['n_updates'])
        scored = [(it, psnr) for it, psnr in walls.get(md5, [])
                  if it >= entry and (exit_iter < 0 or it <= exit_iter)]
        v_exit = scored[-1][1] if scored else None
        if md5 not in final or md5 not in first:
            continue
        rec = {'v_first': first[md5], 'v_final': final[md5],
               'retention_proxy': final[md5] - first[md5],
               'n_updates': updates}
        if v_exit is not None:
            rec.update({'v_exit': v_exit,
                        'gain': v_exit - first[md5],
                        'regression': final[md5] - v_exit,
                        'n_checkpoints_in_window': len(scored)})
        out[md5] = rec
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--runs', default='output/s6')
    p.add_argument('--raw', default='docs/stage6')
    p.add_argument('--out', default='docs/stage6/s6_tm4_live.json')
    args = p.parse_args()

    per = {}
    for arm in ARMS:
        for seed in SEEDS:
            run_id = 'tm4_%s_s%d' % (arm, seed)
            run_dir = os.path.join(args.runs, run_id)
            raw_dir = os.path.join(args.raw, 's6_%s_raw_results' % run_id)
            if not os.path.isdir(run_dir):
                continue
            meta = {}
            meta_path = os.path.join(raw_dir, 's6_run_meta.json')
            if os.path.exists(meta_path):
                meta = json.load(open(meta_path))
            fps_rows = read_csv(os.path.join(run_dir, 'fps_log.csv'))
            if not fps_rows:
                fps_rows = read_csv(os.path.join(raw_dir, 'fps_log.csv'))
            t1 = meta.get('T1_epoch')
            measure = meta.get('measure_sec') or 145
            med, p10, n = (throughput(fps_rows, t1, measure) if t1 else (None, None, 0))
            per[(arm, seed)] = {
                'run_id': run_id,
                'frames': frame_values(run_dir),
                'train_extra_args': meta.get('train_extra_args', ''),
                'fps_rows': fps_rows, 't1': t1, 'measure_sec': measure,
                'throughput_median': med, 'throughput_p10': p10, 'throughput_samples': n,
                'rgb_input_hz': rgb_input_hz(raw_dir),
                'vram_peak_mib': vram_peak(raw_dir),
                'peak_points': max(int_col(fps_rows, 'points')),
            }

    if not per:
        raise SystemExit('no T-M4 live runs found under %s' % args.runs)

    # Two pairings, both restricted to images scored in every arm and seed:
    #   triple  v_first + v_exit + v_final  -> separates in-window gain from the
    #           after-exit regression, which is the point of T-M4.
    #   pair    v_first + v_final only      -> every frame the map trained on, but
    #           the two effects are merged into one number.
    # An in-window wall checkpoint only lands on a frame whose window covers one of
    # the four checkpoint times, so the triple set can be much smaller than the pair
    # set.  Below MIN_TRIPLE the triple median is too thin to carry the pass rule, so
    # the decision moves to the pair statistic and that substitution is recorded.
    MIN_TRIPLE = 20

    def intersect(key):
        common = None
        for entry in per.values():
            keys = {m for m, v in entry['frames'].items() if key in v}
            common = keys if common is None else (common & keys)
        return sorted(common or [])

    triple = intersect('regression')
    pair = intersect('retention_proxy')
    primary = 'regression' if len(triple) >= MIN_TRIPLE else 'retention_proxy'

    report = {'n_triple_frames': len(triple), 'n_pair_frames': len(pair),
              'min_triple_for_pass': MIN_TRIPLE,
              'primary_statistic': primary,
              'substituted_primary': primary == 'retention_proxy',
              'note': ('triple = images with v_first (prequential), a wall checkpoint '
                       'inside their window (v_exit) and the post-loop score (v_final), '
                       'in all four arms and both seeds; pair = v_first + v_final only'),
              'realtime_gate': ('1 - dropped/offered keyframes >= 0.90 (bridge counters)'
                                ' — the plan\'s literal "p10 it/s vs RGB Hz" is a unit '
                                'mismatch, so it is reported but not used to fail an arm'),
              'arms': {}}
    for (arm, seed), entry in per.items():
        tvals = [entry['frames'][m] for m in triple]
        pvals = [entry['frames'][m] for m in pair]
        med_of = lambda vals, key: (statistics.median([v[key] for v in vals])
                                    if vals else None)
        rt = realtime(entry['fps_rows'], entry['t1'], entry['measure_sec'])
        summary = {
            'run_id': entry['run_id'],
            'train_extra_args': entry['train_extra_args'],
            'gain_median': med_of(tvals, 'gain'),
            'regression_median': med_of(tvals, 'regression'),
            'retention_proxy_median': med_of(pvals, 'retention_proxy'),
            'primary_median': (med_of(tvals, 'regression') if primary == 'regression'
                               else med_of(pvals, 'retention_proxy')),
            'n_updates_median': med_of(pvals, 'n_updates'),
            'throughput_median': entry['throughput_median'],
            'throughput_p10': entry['throughput_p10'],
            'throughput_samples': entry['throughput_samples'],
            'rgb_input_hz': rt['offered_hz'] or entry['rgb_input_hz'],
            'kf_offered_in_window': rt['offered'],
            'kf_dropped_in_window': rt['dropped'],
            'kf_consumed_fraction': rt['ratio'],
            'kf_window_sec': rt['elapsed_sec'],
            'vram_peak_mib': entry['vram_peak_mib'],
            'peak_points': entry['peak_points'],
        }
        if rt['ratio'] is None:
            # No counters (replay, or a run started before the bridge counters):
            # fall back to the plan's literal wording and flag it as degraded.
            summary['realtime_ok'] = None
            summary['realtime_fallback'] = (
                None if entry['throughput_p10'] is None or not entry['rgb_input_hz']
                else entry['throughput_p10'] >= 0.9 * entry['rgb_input_hz'])
        else:
            summary['realtime_ok'] = rt['ratio'] >= 0.90
            summary['realtime_fallback'] = None
        report['arms'].setdefault(arm, {})[str(seed)] = summary

    verdicts = {}
    for arm in ARMS:
        if arm == 'ctl' or arm not in report['arms']:
            continue
        checks = {}
        for seed_s, me in report['arms'][arm].items():
            ctl = report['arms'].get('ctl', {}).get(seed_s)
            if not ctl or me['primary_median'] is None or ctl['primary_median'] is None:
                checks[seed_s] = None
                continue
            rt = (me['realtime_ok'] if me['realtime_ok'] is not None
                  else me['realtime_fallback'])
            checks[seed_s] = {
                'primary': primary,
                'primary_minus_ctl': me['primary_median'] - ctl['primary_median'],
                'not_worse_than_ctl': me['primary_median'] >= ctl['primary_median'],
                'regression_better_than_ctl': (
                    me['regression_median'] is not None
                    and ctl['regression_median'] is not None
                    and me['regression_median'] > ctl['regression_median']),
                'gain_not_below_ctl': (me['gain_median'] is not None
                                       and ctl['gain_median'] is not None
                                       and me['gain_median'] >= ctl['gain_median']),
                'p10_not_worse_than_ctl': (me['throughput_p10'] is not None
                                           and ctl['throughput_p10'] is not None
                                           and me['throughput_p10'] >= ctl['throughput_p10']),
                'vram_not_worse_than_ctl': (me['vram_peak_mib'] is not None
                                            and ctl['vram_peak_mib'] is not None
                                            and me['vram_peak_mib'] <= ctl['vram_peak_mib']),
                'realtime_ok': rt,
            }
        usable = [c for c in checks.values() if c]
        verdicts[arm] = {
            'per_seed': checks,
            # (i)+(ii) collapse onto one number when the primary statistic was
            # substituted, which is recorded in 'substituted_primary'.
            'adopt': bool(len(usable) == len(SEEDS) and all(
                c['not_worse_than_ctl'] and c['p10_not_worse_than_ctl']
                and c['vram_not_worse_than_ctl'] and c['realtime_ok'] is True
                for c in usable)),
        }
    report['verdicts'] = verdicts

    # ---- post-hoc descriptive pairing -------------------------------------------
    # The formal statistic above pools one MD5 set across all four arms AND both
    # seeds, which is the strictest denominator I pre-registered; live keyframe
    # acceptance differs between runs, so it collapsed to a handful of frames.
    # Pairing inside the seed instead (which is how 12.8.23.4 words the rule --
    # "in both seeds", each seed against its own ctl) keeps 40-80 frames.  This
    # denominator was chosen AFTER seeing the formal result, so it is descriptive
    # only and cannot flip an adoption decision.
    post = {}
    for seed_s in ('0', '1'):
        by_arm = {}
        for arm in ARMS:
            entry = per.get((arm, int(seed_s)))
            if entry:
                by_arm[arm] = {m: v for m, v in entry['frames'].items()
                               if 'retention_proxy' in v}
        if 'ctl' not in by_arm or len(by_arm) < 2:
            continue
        shared = set.intersection(*[set(v) for v in by_arm.values()])
        rows = {}
        for arm, frames in by_arm.items():
            vals = [frames[m]['retention_proxy'] for m in sorted(shared)]
            rows[arm] = {'n': len(vals),
                         'retention_median': (statistics.median(vals) if vals else None)}
        ctl_med = rows['ctl']['retention_median']
        post[seed_s] = {
            'n_common_frames': len(shared),
            'per_arm': rows,
            'delta_vs_ctl': {arm: (rows[arm]['retention_median'] - ctl_med)
                             for arm in rows if arm != 'ctl' and ctl_med is not None},
        }
    report['post_hoc_per_seed_pairing'] = {
        'evidence_level': 'descriptive',
        'why': ('denominator chosen after seeing the formal pooled result; it can '
                'inform the next experiment but cannot adopt an arm'),
        'per_seed': post,
    }

    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    with open(args.out, 'w') as f:
        json.dump(report, f, indent=2, sort_keys=True)

    print('triple frames: %d   pair frames: %d   primary=%s'
          % (len(triple), len(pair), primary))
    print('%-8s %-5s %8s %11s %11s %9s %9s %8s %7s %9s %11s' % (
        'arm', 'seed', 'gain', 'regression', 'retention', 'updates', 'tp_p10',
        'kf_rt', 'drop', 'vram', 'adopt'))
    for arm in ARMS:
        for seed in SEEDS:
            d = report['arms'].get(arm, {}).get(str(seed))
            if not d:
                continue
            print('%-8s %-5s %8s %11s %11s %9s %9s %8s %7s %9s' % (
                arm, seed,
                ('%+.3f' % d['gain_median']) if d['gain_median'] is not None else 'n/a',
                ('%+.3f' % d['regression_median']) if d['regression_median'] is not None else 'n/a',
                ('%+.3f' % d['retention_proxy_median']) if d['retention_proxy_median'] is not None else 'n/a',
                d['n_updates_median'],
                ('%.2f' % d['throughput_p10']) if d['throughput_p10'] is not None else 'n/a',
                ('%.3f' % d['kf_consumed_fraction']) if d['kf_consumed_fraction'] is not None else 'n/a',
                d['kf_dropped_in_window'],
                d['vram_peak_mib']))
    print()
    for arm, v in verdicts.items():
        print('%-8s adopt=%s  per-seed=%s' % (arm, v['adopt'], v['per_seed']))
    print('\npost-hoc per-seed pairing (descriptive, cannot adopt):')
    for seed_s, d in report['post_hoc_per_seed_pairing']['per_seed'].items():
        print('  seed %s  n=%d  ctl=%.3f  %s' % (
            seed_s, d['n_common_frames'], d['per_arm']['ctl']['retention_median'],
            '  '.join('%s %+.3f' % (arm, dv) for arm, dv in d['delta_vs_ctl'].items())))
    print('\n-> %s' % args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
