#!/usr/bin/env python3
"""T-M1 acceptance checks A1/A2/A3 (plan.md 12.8.23.1).

Everything here is post-processing of artifacts a training run already wrote; no
training is executed, so the checks can be re-run without a GPU.

    python3 scripts/s6_verify_tm1_acceptance.py \
        --head output/s6/tm1_headbase_s0 --head2 output/s6/r3q1c_human_s0 \
        --after output/s6/tm1_afterbase_s0 --meas output/s6/tm1_meas_s0 \
        --reload output/s6/tm1_reload_s0 \
        --out docs/stage6/s6_tm1_acceptance.json

A1 checks the original line-by-line trajectory criterion. The historical
    fallback is retained as descriptive evidence, never as the original pass.
A2 preserves checkpoint-only round-trip observations; PLY remains unverified.
A3 validates raw identities, split separation, complete joins and actual update
    events. Missing old events yield insufficient, never a vacuous pass.
"""

import argparse
import csv
import json
import math
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.run_integrity import audit_run_integrity, validate_identity_rows


def read_csv(path):
    if not os.path.isfile(path):
        raise SystemExit('missing artifact: %s' % path)
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def column(rows, name):
    return [row[name] for row in rows]


def first_difference(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    return -1


def count_differences(a, b):
    return sum(1 for x, y in zip(a, b) if x != y)


def relative_divergence(a, b):
    worst = 0.0
    for x, y in zip(a, b):
        try:
            xf, yf = float(x), float(y)
        except ValueError:
            continue
        if xf > 0:
            worst = max(worst, abs(yf - xf) / xf)
    return worst


def load_frames(run_dir, phase):
    rows = [r for r in read_csv(os.path.join(run_dir, 'eval_frames.csv'))
            if r['phase'] == phase]
    return {r['image_md5']: r for r in rows}, rows


def check_a1(head, head2, after, after2, out):
    """Original A1 gate, plus a separately labelled descriptive fallback."""
    def load(run):
        rows = read_csv(os.path.join(run, 'loss_log.csv'))
        return column(rows, 'points'), column(rows, 'view_uid')

    hp, hu = load(head)
    h2p, _ = load(head2)
    ap, au = load(after)
    a2p, _ = load(after2)

    same_code = {
        'head_vs_head': (count_differences(hp, h2p), relative_divergence(hp, h2p),
                         first_difference(hp, h2p)),
        'after_vs_after': (count_differences(ap, a2p), relative_divergence(ap, a2p),
                           first_difference(ap, a2p)),
    }
    cross_code = {
        'head1_vs_after1': (count_differences(hp, ap), relative_divergence(hp, ap),
                            first_difference(hp, ap)),
        'head1_vs_after2': (count_differences(hp, a2p), relative_divergence(hp, a2p),
                            first_difference(hp, a2p)),
        'head2_vs_after1': (count_differences(h2p, ap), relative_divergence(h2p, ap),
                            first_difference(h2p, ap)),
        'head2_vs_after2': (count_differences(h2p, a2p), relative_divergence(h2p, a2p),
                            first_difference(h2p, a2p)),
    }
    spread_rows = max(v[0] for v in same_code.values())
    spread_rel = max(v[1] for v in same_code.values())
    spread_onset = {v[2] for v in same_code.values()}
    onset_ok = all(v[2] in spread_onset for v in cross_code.values())
    extra = [name for name in ('eval_frames.csv', 'eval_window_summary.csv',
                              'frame_lifecycle.csv')
             if os.path.exists(os.path.join(after, name))]

    res = {
        'rows': len(hp),
        'same_code_divergence': {k: {'differing_rows': v[0], 'max_relative': round(v[1], 6),
                                     'first_divergent_row': v[2]} for k, v in same_code.items()},
        'cross_code_divergence': {k: {'differing_rows': v[0], 'max_relative': round(v[1], 6),
                                      'first_divergent_row': v[2]} for k, v in cross_code.items()},
        'same_code_spread_rows': spread_rows,
        'same_code_spread_max_relative': round(spread_rel, 6),
        'cross_code_within_row_spread': all(v[0] <= spread_rows for v in cross_code.values()),
        'divergence_onset_matches_same_code': onset_ok,
        'sampling_sequence_identical': hu == au,
        'new_artifacts_on_default_path': extra,
    }
    # Historical fallback statistics are retained for traceability; they cannot
    # change the original line-by-line trajectory criterion below.
    res['divergence_onset_iteration'] = (10 * (min(spread_onset) + 1)
                                         if spread_onset else None)
    res['descriptive_fallback_pass'] = bool(
        res['sampling_sequence_identical']
        and not extra
        and res['cross_code_within_row_spread']
        and onset_ok
    )
    res['pass'] = hp == ap and hu == au and not extra
    res['status'] = 'pass' if res['pass'] else 'failed_original_criterion'
    return res


def check_a2(meas, reload_dir, out):
    final_by_md5, final_rows = load_frames(meas, 'final')
    reload_by_md5, reload_rows = load_frames(reload_dir, 'reload')
    identity_errors = (validate_identity_rows(final_rows, 'A2-final')['errors']
                       + validate_identity_rows(reload_rows, 'A2-reload')['errors'])
    shared = sorted(set(final_by_md5) & set(reload_by_md5))
    deltas = []
    per_frame = []
    for md5 in shared:
        a = float(final_by_md5[md5]['psnr'])
        b = float(reload_by_md5[md5]['psnr'])
        deltas.append(abs(a - b))
        per_frame.append({'image_md5': md5, 'frame_uid': reload_by_md5[md5]['frame_uid'],
                          'split': reload_by_md5[md5]['split'],
                          'psnr_in_training': a, 'psnr_after_reload': b, 'abs_error': abs(a - b)})
    res = {
        'frames_in_training_final': len(final_by_md5),
        'frames_after_reload': len(reload_by_md5),
        'frames_compared': len(shared),
        'max_abs_psnr_error': max(deltas) if deltas else None,
        'mean_abs_psnr_error': (sum(deltas) / len(deltas)) if deltas else None,
        'tolerance': 1e-4,
        'identity_errors': identity_errors,
        'serialization': 'checkpoint_only_PLY_unverified',
        'original_ply_pass': None,
        'pass': bool(shared) and not identity_errors and all(math.isfinite(d) for d in deltas) and max(deltas) < 1e-4 and len(shared) == len(final_by_md5) == len(reload_by_md5),
    }
    os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
    out_path = os.path.join(os.path.dirname(out), 's6_tm1_a2_per_frame_roundtrip.csv')
    with open(out_path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(per_frame[0].keys()) if per_frame else ['image_md5', 'frame_uid', 'split', 'psnr_in_training', 'psnr_after_reload', 'abs_error'])
        writer.writeheader()
        writer.writerows(per_frame)
    res['per_frame_csv'] = out_path
    return res



def check_a3(meas, reload_dir, archived_uid_map):
    return audit_run_integrity(meas, reload_dir=reload_dir,
                               archived_uid_map=archived_uid_map)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--head', default='output/s6/tm1_headbase_s0')
    p.add_argument('--head2', default='output/s6/r3q1c_human_s0')
    p.add_argument('--after', default='output/s6/tm1_afterbase_s0')
    p.add_argument('--after2', default='output/s6/tm1_afterbase2_s0')
    p.add_argument('--meas', default='output/s6/tm1_meas_s0')
    p.add_argument('--reload', default='output/s6/tm1_reload_s0')
    p.add_argument('--archived-uid-map',
                   default='docs/stage6/s6_r3q1_replay_raw_results/human_s0/'
                           'prequential_uid_map.csv')
    p.add_argument('--out', default='docs/stage6/s6_tm1_acceptance.json')
    args = p.parse_args()

    report = {
        'runs': {'head': args.head, 'head2': args.head2, 'after': args.after,
                 'after2': args.after2, 'meas': args.meas, 'reload': args.reload},
        'A1_training_path_unchanged': check_a1(args.head, args.head2, args.after,
                                               args.after2, args.out),
        'A2_reload_roundtrip': check_a2(args.meas, args.reload, args.out),
        'A3_identity_stability': check_a3(args.meas, args.reload, args.archived_uid_map),
    }
    checks = ('A1_training_path_unchanged', 'A2_reload_roundtrip', 'A3_identity_stability')
    report['all_pass'] = all(report[key]['pass'] for key in checks)
    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    with open(args.out, 'w') as f:
        json.dump(report, f, indent=2, sort_keys=True)

    for key in ('A1_training_path_unchanged', 'A2_reload_roundtrip', 'A3_identity_stability'):
        section = report[key]
        print('%s: %s' % (key, 'PASS' if section['pass'] else 'FAIL'))
        for name, value in sorted(section.items()):
            if name == 'pass':
                continue
            print('    %-42s %s' % (name, value))
    print('\noverall: %s -> %s' % ('PASS' if report['all_pass'] else 'FAIL', args.out))
    return 0 if report['all_pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
