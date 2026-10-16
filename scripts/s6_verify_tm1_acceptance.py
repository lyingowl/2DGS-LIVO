#!/usr/bin/env python3
"""T-M1 acceptance checks A1/A2/A3 (plan.md 12.8.23.1).

Everything here is post-processing of artifacts a training run already wrote; no
training is executed, so the checks can be re-run without a GPU.

    python3 scripts/s6_verify_tm1_acceptance.py \
        --head output/s6/tm1_headbase_s0 --head2 output/s6/r3q1c_human_s0 \
        --after output/s6/tm1_afterbase_s0 --meas output/s6/tm1_meas_s0 \
        --reload output/s6/tm1_reload_s0 \
        --out docs/stage6/s6_tm1_acceptance.json

A1  The measurement entry must not change training.  Literal criterion was
    "points trajectory identical line-by-line", which turned out to be
    unattainable on this GPU for any change at all: two runs of UNCHANGED code
    with the same seed diverge in the same way (see the HEAD-vs-HEAD numbers it
    reports).  So A1 is decided on the registered fallback: identical sampling
    sequence, identical divergence signature, and no new artifact on the default
    path.
A2  Reload then re-evaluate: per-frame PSNR must match the in-training number.
A3  Image identity must be stable and the splits must not leak.
"""

import argparse
import csv
import json
import os
import sys
from collections import defaultdict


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
    """A1 on the registered fallback (see the module docstring).

    Literal criterion: the ``points`` trajectory must be line-for-line identical.
    Measured fact: two runs of UNCHANGED code with the same seed are not identical
    either, because the first ``densify_and_prune`` amplifies GPU float
    nondeterminism into different clone/split selections.  So "identical" cannot be
    a gate on this machine, and the decision moves to the divergence SIGNATURE:
    same sampling sequence, same onset row, and a cross-code divergence no larger
    than the same-code reproduction spread.
    """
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
    # Deliberately NOT gated on max relative divergence: that statistic is set by
    # which points cross the densification threshold, so a single same-code pair
    # cannot bound it.  What decides A1 instead is that the divergence starts at
    # the first densify_and_prune cycle, well before any measurement code of T-M1
    # runs at all (the first checkpoint evaluation is at iteration 1000).
    res['divergence_onset_iteration'] = (10 * (min(spread_onset) + 1)
                                         if spread_onset else None)
    res['pass'] = bool(
        res['sampling_sequence_identical']
        and not extra
        and res['cross_code_within_row_spread']
        and onset_ok
    )
    return res


def check_a2(meas, reload_dir, out):
    final_by_md5, final_rows = load_frames(meas, 'final')
    reload_by_md5, reload_rows = load_frames(reload_dir, 'reload')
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
        'pass': bool(shared) and max(deltas) < 1e-4 and len(shared) == len(final_by_md5),
    }
    out_path = os.path.join(os.path.dirname(out), 's6_tm1_a2_per_frame_roundtrip.csv')
    with open(out_path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(per_frame[0].keys()))
        writer.writeheader()
        writer.writerows(per_frame)
    res['per_frame_csv'] = out_path
    return res


def check_a3(meas, reload_dir, archived_uid_map):
    final_by_md5, _ = load_frames(meas, 'final')
    reload_by_md5, _ = load_frames(reload_dir, 'reload')
    life = read_csv(os.path.join(meas, 'frame_lifecycle.csv'))
    life_by_md5 = {r['image_md5']: r for r in life}

    def mapping(rows_by_md5):
        return {md5: row['frame_uid'] for md5, row in rows_by_md5.items()}

    meas_map = mapping(final_by_md5)
    reload_map = mapping(reload_by_md5)
    archived = {}
    if archived_uid_map and os.path.isfile(archived_uid_map):
        for row in read_csv(archived_uid_map):
            if row['image_md5']:
                archived[row['image_md5']] = row['uid']

    shared_reload = set(meas_map) & set(reload_map)
    drift_reload = {m: (meas_map[m], reload_map[m]) for m in shared_reload
                    if meas_map[m] != reload_map[m]}
    shared_arch = set(meas_map) & set(archived)
    drift_arch = {m: (meas_map[m], archived[m]) for m in shared_arch
                  if meas_map[m] != archived[m]}

    train_md5 = {m for m, r in life_by_md5.items() if r['split'] == 'train'}
    test_md5 = {m for m, r in life_by_md5.items() if r['split'] == 'test'}
    leak = sorted(train_md5 & test_md5)
    trained_holdout = sorted(m for m in test_md5 if int(life_by_md5[m]['n_updates']) != 0)

    res = {
        'frames_in_lifecycle': len(life_by_md5),
        'mapping_compared_reload': len(shared_reload),
        'uid_drift_vs_reload': len(drift_reload),
        'mapping_compared_archived': len(shared_arch),
        'uid_drift_vs_archived_run': len(drift_arch),
        'train_frames': len(train_md5),
        'test_frames': len(test_md5),
        'train_test_intersection': len(leak),
        'holdout_frames_with_updates': len(trained_holdout),
        'pass': bool(not drift_reload and not drift_arch and not leak and not trained_holdout
                     and shared_arch and len(shared_arch) == len(meas_map)),
    }
    if drift_arch:
        res['sample_drift'] = list(drift_arch.items())[:5]
    if leak:
        res['leaked_md5'] = leak[:5]
    return res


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
