#!/usr/bin/env python3
"""GS-B4 analysis: H/K curves, paired endpoint deltas, recovery ratio.

Reads only finished artifacts.  No forward pass, no checkpoint mutation.
"""
import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

SEGMENTS = (('0_35', 0.0, 35.0), ('35_70', 35.0, 70.0),
            ('70_105', 70.0, 105.0), ('105_140', 105.0, 140.0))
MILESTONES = (0, 500, 1000, 1500, 2000, 2500, 3000)


def _write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _load_csv(path):
    return list(csv.DictReader(open(path)))


def _rows_by_key(rows):
    return {(r['split'], int(r['uid'])): r for r in rows}


def _mean(rows, key):
    return statistics.mean(float(r[key]) for r in rows)


def _segment(progress):
    for name, lo, hi in SEGMENTS:
        if lo <= progress < hi:
            return name
    return 'outside'


def _curve(step, rows, progress):
    train = [r for r in rows if r['split'] == 'train']
    evals = [r for r in rows if r['split'] == 'eval']
    out = dict(step=step, n_train=len(train), n_eval=len(evals),
               train_psnr=_mean(train, 'psnr_raw'),
               eval_psnr=_mean(evals, 'psnr_raw'),
               train_ssim=_mean(train, 'ssim_raw'),
               eval_ssim=_mean(evals, 'ssim_raw'),
               segments={})
    for name, lo, hi in SEGMENTS:
        members = [r for r in train if lo <= progress.get(int(r['uid']), -1.0) < hi]
        out['segments'][name] = dict(
            n=len(members),
            psnr=(_mean(members, 'psnr_raw') if members else None),
            ssim=(_mean(members, 'ssim_raw') if members else None))
    return out


def _paired(cand_rows, ref_rows, keys):
    c = _rows_by_key(cand_rows)
    r = _rows_by_key(ref_rows)
    psnr, ssim = [], []
    for key in keys:
        a = c.get(key); b = r.get(key)
        if a is None or b is None:
            raise SystemExit('paired key missing: %s' % (key,))
        psnr.append(float(a['psnr_raw']) - float(b['psnr_raw']))
        ssim.append(float(a['ssim_raw']) - float(b['ssim_raw']))
    return dict(
        n=len(psnr),
        mean_delta_psnr=statistics.mean(psnr),
        mean_abs_delta_psnr=statistics.mean(abs(v) for v in psnr),
        max_abs_delta_psnr=max(abs(v) for v in psnr),
        improved_psnr=sum(1 for v in psnr if v > 1e-9),
        declined_psnr=sum(1 for v in psnr if v < -1e-9),
        mean_delta_ssim=statistics.mean(ssim),
        mean_abs_delta_ssim=statistics.mean(abs(v) for v in ssim),
        max_abs_delta_ssim=max(abs(v) for v in ssim),
        improved_ssim=sum(1 for v in ssim if v > 1e-9),
        declined_ssim=sum(1 for v in ssim if v < -1e-9))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out-dir', default=str(ROOT / 'output/s6/gs_budget_b4'))
    parser.add_argument('--run-dir', default=None,
                        help='defaults to <out-dir>/run; the corrected round uses run_corrected')
    parser.add_argument('--output', default=None,
                        help='defaults to <out-dir>/analysis/b4_analysis.json')
    parser.add_argument('--r2-run', default=str(ROOT / 'output/s6/gs_budget_b3/r2/run'))
    parser.add_argument('--a-prime-run', default=str(ROOT / 'output/s6/gs_budget_b2/a_prime/run'))
    parser.add_argument('--camera-manifest', default=str(
        ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json'))
    parser.add_argument('--frozen-manifest', default=str(
        ROOT / 'output/s6/gs_budget_b1/inputs/frozen_eval_manifest.json'))
    args = parser.parse_args(argv)
    out_dir = Path(args.out_dir)
    run_dir = Path(args.run_dir) if args.run_dir else out_dir / 'run'
    r2_dir = Path(args.r2_run)
    a_dir = Path(args.a_prime_run)

    manifest = json.loads(Path(args.camera_manifest).read_text())
    progress = {int(e['uid']): float(e['source_progress_sec'])
                for e in manifest['train']}
    frozen = json.loads(Path(args.frozen_manifest).read_text())
    last98_keys = {(str(e['split']), int(e['q4_uid'])) for e in frozen['last_train']}
    tail43_keys = {(str(e['split']), int(e['q4_uid'])) for e in frozen['last_train']
                   if 125.0 <= float(e['source_progress_sec']) < 140.0}

    arms = {}
    for arm in ('B4_H', 'B4_K'):
        arm_dir = run_dir / arm
        rises = {}
        for step in MILESTONES:
            path = arm_dir / ('eval_%s_step%04d.csv' % (arm, step))
            rises[step] = _load_csv(path)
        arms[arm] = dict(rows=rises,
                         summary=json.loads((arm_dir / ('summary_%s.json' % arm)).read_text()),
                         curve=[_curve(step, rises[step], progress) for step in MILESTONES])
    r2_rows = {step: _load_csv(r2_dir / ('eval_B3_R2_step%04d.csv' % step))
               for step in MILESTONES}
    r2_curve = [_curve(step, r2_rows[step], progress) for step in MILESTONES]
    a_rows = {step: _load_csv(a_dir / ('eval_A_prime_step%04d.csv' % step))
              for step in MILESTONES}
    a_curve = [_curve(step, a_rows[step], progress) for step in MILESTONES]

    end = 3000
    r2_eval_final = r2_curve[-1]['eval_psnr']
    a_eval_final = a_curve[-1]['eval_psnr']
    r2_train_final = r2_curve[-1]['train_psnr']
    a_train_final = a_curve[-1]['train_psnr']
    denominator_eval = a_eval_final - r2_eval_final
    denominator_train = a_train_final - r2_train_final

    end_keys = list(_rows_by_key(arms['B4_H']['rows'][end]).keys())
    train_keys = [k for k in end_keys if k[0] == 'train']
    eval_keys = [k for k in end_keys if k[0] == 'eval']

    def key_segments(keys):
        out = {}
        for name, lo, hi in SEGMENTS:
            out[name] = [k for k in keys if k[0] == 'train'
                         and lo <= progress.get(k[1], -1.0) < hi]
        return out

    seg_keys = key_segments(train_keys)
    pairs = {}
    comparisons = (('B4_H_vs_R2', 'B4_H', 'R2'), ('B4_K_vs_R2', 'B4_K', 'R2'),
                   ('B4_H_vs_B4_K', 'B4_H', 'B4_K'))
    all_rows = {'B4_H': arms['B4_H']['rows'][end], 'B4_K': arms['B4_K']['rows'][end],
                'R2': r2_rows[end]}
    for cid, cand, ref in comparisons:
        block = dict(
            all=_paired(all_rows[cand], all_rows[ref], end_keys),
            eval40=_paired(all_rows[cand], all_rows[ref], eval_keys),
            last98=_paired(all_rows[cand], all_rows[ref],
                           [k for k in train_keys if k in last98_keys]),
            tail43=_paired(all_rows[cand], all_rows[ref],
                           [k for k in train_keys if k in tail43_keys]),
            segments={name: _paired(all_rows[cand], all_rows[ref], keys)
                      for name, keys in seg_keys.items() if keys})
        pairs[cid] = block

    recovery = {}
    for arm in ('B4_H', 'B4_K'):
        final = arms[arm]['curve'][-1]
        recovery[arm] = dict(
            eval_final=final['eval_psnr'], r2_eval_final=r2_eval_final,
            a_prime_eval_final=a_eval_final,
            eval_gap_recovered=final['eval_psnr'] - r2_eval_final,
            eval_denominator=denominator_eval,
            eval_recovery_ratio=(final['eval_psnr'] - r2_eval_final) / denominator_eval,
            train_final=final['train_psnr'], r2_train_final=r2_train_final,
            a_prime_train_final=a_train_final,
            train_gap_recovered=final['train_psnr'] - r2_train_final,
            train_denominator=denominator_train,
            train_recovery_ratio=(final['train_psnr'] - r2_train_final) / denominator_train)

    # fixed milestone forgetting: first [0,35) at 1000 -> 3000, mid at 1500 -> 3000
    milestones = {}
    for arm in ('B4_H', 'B4_K'):
        curve = arms[arm]['curve']
        by_step = {c['step']: c for c in curve}
        milestones[arm] = dict(
            first_0_35_step1000=by_step[1000]['segments']['0_35']['psnr'],
            first_0_35_step3000=by_step[3000]['segments']['0_35']['psnr'],
            first_drop=by_step[1000]['segments']['0_35']['psnr']
            - by_step[3000]['segments']['0_35']['psnr'],
            mid_35_70_step1500=by_step[1500]['segments']['35_70']['psnr'],
            mid_35_70_step3000=by_step[3000]['segments']['35_70']['psnr'],
            mid_drop=by_step[1500]['segments']['35_70']['psnr']
            - by_step[3000]['segments']['35_70']['psnr'],
            tail_105_140_step1000=by_step[1000]['segments']['105_140']['psnr'],
            tail_105_140_step3000=by_step[3000]['segments']['105_140']['psnr'])
    r2_by_step = {c['step']: c for c in r2_curve}
    r2_milestones = dict(
        first_0_35_step1000=r2_by_step[1000]['segments']['0_35']['psnr'],
        first_0_35_step3000=r2_by_step[3000]['segments']['0_35']['psnr'],
        first_drop=r2_by_step[1000]['segments']['0_35']['psnr']
        - r2_by_step[3000]['segments']['0_35']['psnr'],
        mid_35_70_step1500=r2_by_step[1500]['segments']['35_70']['psnr'],
        mid_35_70_step3000=r2_by_step[3000]['segments']['35_70']['psnr'],
        mid_drop=r2_by_step[1500]['segments']['35_70']['psnr']
        - r2_by_step[3000]['segments']['35_70']['psnr'],
        tail_105_140_step1000=r2_by_step[1000]['segments']['105_140']['psnr'],
        tail_105_140_step3000=r2_by_step[3000]['segments']['105_140']['psnr'])
    a_by_step = {c['step']: c for c in a_curve}
    a_milestones = dict(
        first_0_35_step1000=a_by_step[1000]['segments']['0_35']['psnr'],
        first_0_35_step3000=a_by_step[3000]['segments']['0_35']['psnr'],
        first_drop=a_by_step[1000]['segments']['0_35']['psnr']
        - a_by_step[3000]['segments']['0_35']['psnr'],
        mid_35_70_step1500=a_by_step[1500]['segments']['35_70']['psnr'],
        mid_35_70_step3000=a_by_step[3000]['segments']['35_70']['psnr'],
        mid_drop=a_by_step[1500]['segments']['35_70']['psnr']
        - a_by_step[3000]['segments']['35_70']['psnr'],
        tail_105_140_step1000=a_by_step[1000]['segments']['105_140']['psnr'],
        tail_105_140_step3000=a_by_step[3000]['segments']['105_140']['psnr'])

    payload = dict(
        schema='gs-b4-analysis-v1',
        inputs=dict(r2=str(r2_dir), a_prime=str(a_dir), run=str(run_dir),
                    camera_manifest=str(Path(args.camera_manifest).resolve()),
                    frozen_manifest=str(Path(args.frozen_manifest).resolve())),
        milestones=list(MILESTONES),
        curves=dict(B4_H=arms['B4_H']['curve'], B4_K=arms['B4_K']['curve'],
                    R2=r2_curve, A_prime=a_curve),
        paired_endpoint=pairs,
        recovery=recovery,
        forgetting_milestones=dict(B4_H=milestones['B4_H'],
                                   B4_K=milestones['B4_K'], R2=r2_milestones,
                                   A_prime=a_milestones),
        arms={arm: dict(
            final_gaussians=arms[arm]['summary']['final_gaussians'],
            steps_completed=arms[arm]['summary']['steps_completed'],
            actual_gaussian_updates=arms[arm]['summary']['actual_gaussian_updates'],
            depth_skipped_steps=arms[arm]['summary']['depth_skipped_steps'],
            step0_repro_r2=arms[arm]['summary']['step0_repro_r2'],
            train_sec=arms[arm]['summary']['train_sec'],
            eval_sec=arms[arm]['summary']['eval_sec'],
            wall_sec=arms[arm]['summary']['wall_sec'],
            steps_per_sec=(arms[arm]['summary']['steps_completed']
                           / arms[arm]['summary']['train_sec']),
            replay=arms[arm]['summary']['replay'],
            per_frame_updates=arms[arm]['summary']['per_frame_updates'],
            per_frame_attempts=arms[arm]['summary']['per_frame_attempts'],
            frames_ge_20=arms[arm]['summary']['frames_ge_20'],
            frames_with_zero_updates=arms[arm]['summary']['frames_with_zero_updates'],
            segments=arms[arm]['summary']['segments'],
            replay_segments=arms[arm]['summary']['replay_segments'])
            for arm in ('B4_H', 'B4_K')},
        support_rule=dict(
            text='early/mid regression eased AND at least half of the original '
                 'overall eval gap recovered (~1.0 dB of ~2.0 dB)',
            half_gap_eval=denominator_eval / 2.0,
            half_gap_train=denominator_train / 2.0),
    )
    _write_json(Path(args.output) if args.output else
                out_dir / 'analysis/b4_analysis.json', payload)
    print(json.dumps(dict(
        curves={arm: [(c['step'], round(c['train_psnr'], 4), round(c['eval_psnr'], 4))
                      for c in arms[arm]['curve']] for arm in ('B4_H', 'B4_K')},
        recovery=recovery, forgetting=milestones,
        paired={k: {g: round(v['mean_delta_psnr'], 4)
                    for g, v in d.items() if isinstance(v, dict) and 'mean_delta_psnr' in v}
                for k, d in pairs.items()}), indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
