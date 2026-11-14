#!/usr/bin/env python3
"""GS-B4 CPU-only validity audit of the corrected offline round.

Reads the frozen sequences, the two arm summaries/logs and the R2 clock.  It
never imports torch, never queries CUDA and never touches a checkpoint tensor.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MILESTONES = (0, 500, 1000, 1500, 2000, 2500, 3000)
STEPS = 3000
EXPECTED_POINTS = 68476


def _load_csv(path):
    return list(csv.DictReader(open(path)))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out-dir', default=str(ROOT / 'output/s6/gs_budget_b4'))
    parser.add_argument('--run-subdir', default='run_corrected')
    parser.add_argument('--inputs-subdir', default='inputs_corrected')
    parser.add_argument('--output', default=None)
    args = parser.parse_args(argv)
    out = Path(args.out_dir)
    run = out / args.run_subdir
    inputs = out / args.inputs_subdir
    problems = []
    checks = {}

    freeze = json.loads((out / 'analysis/b4_freeze_checks.json').read_text())
    seq = freeze['sequences']
    checks['freeze_ok'] = freeze['ok']
    checks['p_u_independent'] = seq['p_u_independent']
    checks['p_ref_exact'] = seq['p_ref_exact']
    checks['u_ref_exact'] = seq['u_ref_exact']
    checks['shared_draws_equal'] = seq['shared_draws_equal']
    checks['clocks_equal_to_r2'] = seq['clocks_equal']
    checks['non_replay_matches_r2_H'] = seq['H']['non_replay_matches_r2']
    checks['non_replay_matches_r2_K'] = seq['K']['non_replay_matches_r2']
    checks['K_pool_at_most_32'] = seq['K']['pool_sizes']['max'] <= 32
    checks['K_pool_problems'] = seq['K']['pool_problems']
    checks['hit_u_diagnostic'] = seq['hit_u_diagnostic']
    if not freeze['ok']:
        problems.append('freeze checks are not ok')

    summaries = {}
    for arm in ('B4_H', 'B4_K'):
        summary = json.loads((run / arm / ('summary_%s.json' % arm)).read_text())
        log = _load_csv(run / arm / ('train_log_%s.csv' % arm))
        summaries[arm] = summary
        checks[arm] = dict(
            status=summary['status'],
            steps_completed=summary['steps_completed'],
            actual_gaussian_updates=summary['actual_gaussian_updates'],
            finite_loss_steps=summary['finite_loss_steps'],
            finite_grad_steps=summary['finite_grad_steps'],
            depth_skipped_steps=summary['depth_skipped_steps'],
            final_gaussians=summary['final_gaussians'],
            log_rows=len(log),
            log_all_updated=all(
                str(r['gaussian_updated']).strip().lower() == 'true' for r in log),
            log_all_finite=all(
                str(r['finite_loss']).strip().lower() == 'true'
                and str(r['finite_grad']).strip().lower() == 'true' for r in log),
            log_points_constant=len({int(r['n_gaussians']) for r in log}) == 1,
            log_points_value=sorted({int(r['n_gaussians']) for r in log}),
            step0_repro_r2=summary['step0_repro_r2'],
            eval_steps=sorted(int(e['step']) for e in summary['eval_summaries']),
            eval_rows=[e['train']['n_frames'] + e['eval']['n_frames']
                       for e in summary['eval_summaries']],
            replay=summary['replay'],
            initial_adam_digest=summary['initial_adam_digest'],
            initial_tensor_digest=summary['initial_digest']['combined_sha256'],
        )
        if summary['steps_completed'] != STEPS:
            problems.append('%s steps_completed != 3000' % arm)
        if summary['actual_gaussian_updates'] != STEPS:
            problems.append('%s actual updates != 3000' % arm)
        if summary['depth_skipped_steps'] != 0:
            problems.append('%s depth skips != 0' % arm)
        if summary['final_gaussians'] != EXPECTED_POINTS:
            problems.append('%s final points != 68476' % arm)
        if len(log) != STEPS:
            problems.append('%s train log rows != 3000' % arm)
        if not checks[arm]['log_all_updated'] or not checks[arm]['log_all_finite']:
            problems.append('%s has non-updated or non-finite rows' % arm)
        if not checks[arm]['log_points_constant'] or checks[arm]['log_points_value'] != [EXPECTED_POINTS]:
            problems.append('%s point count changed' % arm)
        if summary['step0_repro_r2']['max_abs_psnr'] > 1e-6 \
                or summary['step0_repro_r2']['max_abs_ssim'] > 1e-6:
            problems.append('%s step 0 does not reproduce R2' % arm)
        if checks[arm]['eval_steps'] != list(MILESTONES):
            problems.append('%s eval steps are not 0/500/.../3000' % arm)
        if any(n != 434 for n in checks[arm]['eval_rows']):
            problems.append('%s eval rows are not 434 per milestone' % arm)

    checks['adam_equal_across_arms'] = bool(
        summaries['B4_H']['initial_adam_digest']
        == summaries['B4_K']['initial_adam_digest'])
    checks['tensor_equal_across_arms'] = bool(
        summaries['B4_H']['initial_digest']['combined_sha256']
        == summaries['B4_K']['initial_digest']['combined_sha256'])
    if not checks['adam_equal_across_arms']:
        problems.append('initial Adam differs across arms')
    if not checks['tensor_equal_across_arms']:
        problems.append('initial tensors differ across arms')

    # corrected sequences must be the ones consumed by the corrected run
    for arm in ('H', 'K'):
        rows = _load_csv(inputs / ('sequence_B4_%s.csv' % arm))
        log = _load_csv(run / ('B4_%s' % arm) / ('train_log_B4_%s.csv' % arm))
        if len(rows) != STEPS:
            problems.append('sequence_B4_%s rows != 3000' % arm)
        mismatches = sum(
            1 for a, b in zip(rows, log)
            if int(a['train_index']) != int(b['train_index'])
            or int(a['uid']) != int(b['uid']))
        checks['sequence_matches_log_' + arm] = mismatches
        if mismatches:
            problems.append('sequence_B4_%s differs from consumed log' % arm)

    payload = dict(
        schema='gs-b4-cpu-check-v1',
        run_dir=str(run), inputs_dir=str(inputs),
        milestones=list(MILESTONES),
        checks=checks, problems=problems, ok=not problems)
    output = Path(args.output) if args.output else (
        out / 'analysis/b4_cpu_check_corrected.json')
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(ok=payload['ok'], problems=problems), indent=2))
    return 0 if payload['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
