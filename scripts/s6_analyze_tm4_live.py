#!/usr/bin/env python3
"""T-MR R0 versioned acceptance (plan.md 12.8.24.2).

Legacy CSVs remain readable as descriptive observations. A wall checkpoint is
never an exit event, and final-first never replaces the two independent primary
metrics. New adoption uses same-seed ctl/candidate paired per-image differences,
strictly improved D=exit-final and nondecreasing G=exit-first, with complete
resource, map-size, integrity and frozen real-time conditions in both seeds.
Unknown prerequisites propagate as null unless an independently valid condition
is already false. Old review decisions are retained separately.
"""

import argparse
import csv
import json
import os
import statistics
import math
import numpy as np
import sys
from pathlib import Path

sys_path_root = str(Path(__file__).resolve().parents[1])
if sys_path_root not in sys.path:
    sys.path.insert(0, sys_path_root)
from utils.rgb_metrics import METRIC_VERSION, MSE_FLOOR
from utils.run_integrity import audit_run_integrity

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
    p10 = float(np.quantile(vals, 0.10, method='linear'))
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
    """Descriptive synchronized-queue hand-off accounting, never service realtime.

    Counts neither Provider flush/selection nor optimizer completion or output
    freshness. The observed sample span (rather than requested window length)
    supplies the rate denominator. Missing counters remain unknown.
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


MIN_TRIPLE = 20
ACCEPTANCE_VERSION = 'tmr_r0_v1'


def finite(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def tri_verdict(conditions):
    """Known false dominates unknown; no truthiness coercion of missing values."""
    values = [item['pass'] for item in conditions.values()]
    if any(value is False for value in values):
        return {'adopt': False, 'status': 'rejected'}
    if not values or any(value is not True for value in values):
        return {'adopt': None, 'status': 'insufficient'}
    return {'adopt': True, 'status': 'accepted'}


def condition(value, reason, **evidence):
    return dict({'pass': value, 'reason': reason}, **evidence)


def score_record(row, key):
    """A scalar dB alone cannot establish the new metric contract."""
    if str(row.get('metric_schema')) != '2' or row.get('metric_version') != METRIC_VERSION or row.get('valid') not in ('True', 'true', '1', True):
        return None
    sse, n, mse, score = [finite(row.get(k)) for k in ('sse_rgb', 'n_elements', 'mse_rgb', key)]
    if any(v is None for v in (sse, n, mse, score)) or sse < 0 or n <= 0 or n != int(n):
        return None
    expected = -10 * math.log10(max(sse / n, MSE_FLOOR))
    if not math.isclose(mse, sse / n, rel_tol=1e-9, abs_tol=1e-12) or abs(score - expected) > 1e-6:
        return None
    if not row.get('mask_id') or not row.get('mask_hash') or not row.get('eval_event_id'):
        return None
    return score


def frame_values(run_dir):
    """Read both schemas; only direct, ordered, versioned triples are legal."""
    life_rows = read_csv(os.path.join(run_dir, 'frame_lifecycle.csv'))
    eval_rows = read_csv(os.path.join(run_dir, 'eval_frames.csv'))
    first_rows = read_csv(os.path.join(run_dir, 'prequential_eval.csv'))
    audit = audit_run_integrity(run_dir, require_first=True)
    errors = audit['errors']
    batch_valid = audit['pass']
    life = {r['image_md5']: r for r in life_rows if r.get('image_md5') and r.get('split') == 'train'}
    first = {r.get('image_md5'): r for r in first_rows if r.get('first_eval') in ('1', 'True', 'true')}
    by_phase = {}
    for row in eval_rows:
        phase = row.get('phase')
        if phase in ('exit', 'final'):
            key = (row.get('image_md5'), phase)
            if key in by_phase:
                errors.append('ambiguous repeated ' + str(key))
            by_phase[key] = row
    out = {}
    for md5, lifecycle in life.items():
        start, end = first.get(md5), by_phase.get((md5, 'final'))
        if not start or not end:
            continue
        a, c = finite(start.get('psnr_full')), finite(end.get('psnr'))
        row = {'n_updates': finite(lifecycle.get('n_updates')), 'metric_valid': False}
        # Explicitly labelled old observation; never participates in acceptance.
        if a is not None and c is not None:
            row['legacy_descriptive_final_minus_first'] = c - a
        a_new, c_new = score_record(start, 'psnr_full'), score_record(end, 'psnr')
        if a_new is not None and c_new is not None and start['mask_hash'] == end['mask_hash'] and batch_valid:
            row.update(v_first=a_new, v_final=c_new, final_minus_first=c_new - a_new)
        exit_row = by_phase.get((md5, 'exit'))
        b_new = score_record(exit_row, 'psnr') if exit_row else None
        if b_new is not None and 'v_first' in row:
            try:
                entry_seq = int(lifecycle['entry_seq'])
                first_seq, exit_seq, final_seq = [int(r['event_seq']) for r in (start, exit_row, end)]
                ordered = entry_seq <= first_seq < exit_seq <= final_seq
                snapshots = all(r.get('snapshot_mode') in ('frozen_copy', 'batch_lock', 'external_lock', 'training_lock')
                                and finite(r.get('map_epoch')) is not None for r in (start, exit_row, end))
                masks = len({r['mask_hash'] for r in (start, exit_row, end)}) == 1
            except (KeyError, TypeError, ValueError):
                ordered = snapshots = masks = False
            if ordered and snapshots and masks:
                row.update(v_exit=b_new, G=b_new - a_new, D=b_new - c_new,
                           metric_valid=True, mask_hash=start['mask_hash'])
        out[md5] = row
    return {'frames': out, 'identity_errors': errors, 'run_integrity': audit,
            'raw_counts': {'lifecycle': len(life_rows), 'first': len(first_rows), 'evaluation': len(eval_rows)}}


def paired_seed_checks(ctl, candidate):
    """The median is over paired differences, never a difference of medians."""
    checks = {}
    if ctl is None or candidate is None:
        return {'integrity': condition(None, 'missing seed/control/candidate run')}
    common = sorted(m for m in set(ctl['frames']) & set(candidate['frames'])
                    if ctl['frames'][m].get('metric_valid') and candidate['frames'][m].get('metric_valid')
                    and ctl['frames'][m].get('mask_hash') == candidate['frames'][m].get('mask_hash'))
    legal = (len(common) >= MIN_TRIPLE and not ctl['identity_errors'] and not candidate['identity_errors']
             and all(run.get('run_integrity', {}).get('pass') is True for run in (ctl, candidate)))
    checks['integrity'] = condition(True if legal else None,
                                   'legal same-image triples' if legal else 'invalid/missing metric, identity, exit, snapshot or coverage',
                                   n=len(common), minimum=MIN_TRIPLE, image_md5=common,
                                   ctl_errors=ctl['identity_errors'], candidate_errors=candidate['identity_errors'],
                                   ctl_audit=ctl.get('run_integrity'), candidate_audit=candidate.get('run_integrity'))
    for key, name, strict in [('D', 'regression_strictly_smaller', True), ('G', 'gain_not_below_ctl', False)]:
        deltas = [candidate['frames'][m][key] - ctl['frames'][m][key] for m in common]
        median = statistics.median(deltas) if legal else None
        passed = ((median < 0) if strict else (median >= 0)) if median is not None else None
        checks[name] = condition(passed, 'paired median(candidate-ctl), D=exit-final; G=exit-first',
                                 median_delta=median, n=len(common), per_image_delta=dict(zip(common, deltas)))
    for key, name, direction in [('throughput_p10', 'p10_not_worse_than_ctl', 'ge'),
                                  ('vram_peak_mib', 'vram_not_worse_than_ctl', 'le')]:
        a, b = finite(candidate.get(key)), finite(ctl.get(key))
        passed = None if a is None or b is None else (a >= b if direction == 'ge' else a <= b)
        checks[name] = condition(passed, 'measured resource comparison', candidate=a, ctl=b, n=1 if passed is not None else 0)
    size_points = []
    for progress in ('120', '150'):
        a, b = candidate.get('map_sizes', {}).get(progress), ctl.get('map_sizes', {}).get(progress)
        ratio = None
        if a and b and a.get('information_watermark') and a.get('information_watermark') == b.get('information_watermark'):
            na, nb = finite(a.get('n_gaussians')), finite(b.get('n_gaussians'))
            if na is not None and nb is not None and na > 0 and nb > 0:
                ratio = na / nb
        size_points.append({'progress_sec': int(progress), 'ratio': ratio, 'limit': 1.0})
    sizes = [p['ratio'] for p in size_points]
    size_pass = False if any(r is not None and r > 1.0 for r in sizes) else (True if all(r is not None for r in sizes) else None)
    checks['map_size_not_expanded'] = condition(size_pass, 'same-watermark map ratio <=1.00 at 120/150 bag seconds', points=size_points, n=sum(r is not None for r in sizes))
    service = candidate.get('service_acceptance', {})
    rt = service.get('pass') if (service.get('threshold_version') == 'planner_v1'
                                 and service.get('r3_complete') is True and service.get('r4_complete') is True
                                 and service.get('complete') is True) else None
    if rt is not True and rt is not False:
        rt = None
    checks['frozen_realtime'] = condition(rt, 'R3/R4 and Planner v1 measured service gates required', evidence=service)
    return checks


def adoption_checks(per):
    verdicts = {}
    for arm in ARMS[1:]:
        seeds = {str(seed): paired_seed_checks(per.get(('ctl', seed)), per.get((arm, seed))) for seed in SEEDS}
        conditions = {'s%s.%s' % (seed, name): value for seed, checks in seeds.items() for name, value in checks.items()}
        verdicts[arm] = dict(tri_verdict(conditions), per_seed=seeds,
                            failed=[k for k, v in conditions.items() if v['pass'] is False],
                            unknown=[k for k, v in conditions.items() if v['pass'] is None])
    return verdicts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', default='output/s6')
    parser.add_argument('--raw', default='docs/stage6')
    parser.add_argument('--out', default='docs/stage6/s6_tm4_live.json')
    args = parser.parse_args()
    per, summaries = {}, {}
    for arm in ARMS:
        for seed in SEEDS:
            run_id = 'tm4_%s_s%d' % (arm, seed)
            run_dir = os.path.join(args.runs, run_id)
            raw_dir = os.path.join(args.raw, 's6_%s_raw_results' % run_id)
            if not os.path.isdir(run_dir):
                continue
            meta_path = os.path.join(raw_dir, 's6_run_meta.json')
            meta = json.load(open(meta_path)) if os.path.isfile(meta_path) else {}
            fps = read_csv(os.path.join(run_dir, 'fps_log.csv')) or read_csv(os.path.join(raw_dir, 'fps_log.csv'))
            t1, measure = meta.get('T1_epoch'), meta.get('measure_sec') or 145
            med, p10, n = throughput(fps, t1, measure) if t1 else (None, None, 0)
            values = frame_values(run_dir)
            # Future R3/R4 integration writes explicit complete evidence; its
            # absence is unknown, never a queue-full substitute for real time.
            acceptance_path = os.path.join(run_dir, 'tmr_acceptance_inputs.json')
            acceptance = json.load(open(acceptance_path)) if os.path.isfile(acceptance_path) else {}
            entry = dict(values, throughput_p10=p10, vram_peak_mib=vram_peak(raw_dir),
                         map_sizes=acceptance.get('map_sizes', {}),
                         service_acceptance=acceptance.get('service_acceptance', {}))
            per[(arm, seed)] = entry
            summaries.setdefault(arm, {})[str(seed)] = {
                'run_id': run_id, 'throughput_median': med, 'throughput_p10': p10,
                'throughput_samples': n, 'vram_peak_mib': entry['vram_peak_mib'],
                'queue_handoff_only': realtime(fps, t1, measure),
                'identity_errors': values['identity_errors'], 'run_integrity': values['run_integrity'], 'raw_counts': values['raw_counts'],
                'legal_triples': sum(r.get('metric_valid', False) for r in values['frames'].values()),
                'new_metric_pairs': sum('final_minus_first' in r for r in values['frames'].values()),
                'legacy_descriptive_pairs': sum('legacy_descriptive_final_minus_first' in r for r in values['frames'].values()),
                'realtime_pass': None,
            }
    if not per:
        raise SystemExit('no T-M4 live runs found under %s' % args.runs)
    report = {'acceptance_version': ACCEPTANCE_VERSION, 'metric_version': METRIC_VERSION,
              'primary_statistics': ['paired_delta_D', 'paired_delta_G'],
              'substituted_primary': False,
              'legacy_review_decision': '2026-10-17 candidates remain OFF / not adopted; no retroactive validation',
              'arms': summaries, 'verdicts': adoption_checks(per)}
    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    with open(args.out, 'w') as f:
        json.dump(report, f, indent=2, sort_keys=True, allow_nan=False)
    for arm, verdict in report['verdicts'].items():
        print('%s: adopt=%s status=%s failed=%s unknown=%s' %
              (arm, verdict['adopt'], verdict['status'], verdict['failed'], verdict['unknown']))
    print('-> ' + args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
