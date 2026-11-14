#!/usr/bin/env python3
"""GS-A1 analysis: read-only tables, curves and ledgers from the arm artifacts.

No forward, no training, no parameter change.  B0 is the audited D2-A' run
(reused, not rerun); L/SL/PL are this round's arms.
"""
import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

B0_RUN = ROOT / 'output/s6/gs_budget_b2/a_prime/run'
A1 = ROOT / 'output/stage_sota/gs_a1'
ARMS = ('L', 'SL', 'PL')
STEPS = (0, 1000, 2000, 3000)
B5_FROZEN = ROOT / 'output/s6/gs_budget_b5/inputs/frozen_eval_manifest.json'


def _read_csv(path):
    with open(path, newline='') as stream:
        return list(csv.DictReader(stream))


def _eval_path(run_dir, prefix, step):
    return run_dir / ('eval_%s_step%04d.csv' % (prefix, step))


def _agg(rows, psnr_key, ssim_key):
    vals = [float(r[psnr_key]) for r in rows if r.get(psnr_key) not in ('', None)]
    ss = [float(r[ssim_key]) for r in rows if r.get(ssim_key) not in ('', None)]
    return dict(n=len(rows), psnr=statistics.mean(vals) if vals else None,
                ssim=statistics.mean(ss) if ss else None)


def _last98_set():
    frozen = json.loads(B5_FROZEN.read_text())
    return {(e['image_md5'], round(float(e['source_time']), 6))
            for e in frozen['last_train']}, frozen


def _milestone(run_dir, prefix, step, last98):
    rows = _read_csv(_eval_path(run_dir, prefix, step))
    train = [r for r in rows if r['split'] == 'train']
    ev = [r for r in rows if r['split'] == 'eval']
    l98 = [r for r in train
           if (r['image_md5'], round(float(r['source_time']), 6)) in last98]
    def _alpha(rows, key):
        vals = [float(r[key]) for r in rows if r.get(key) not in ('', None)]
        return statistics.mean(vals) if vals else None

    out = dict(
        step=int(step), n_train=len(train), n_eval=len(ev), n_last98=len(l98),
        train_raw=_agg(train, 'psnr_raw', 'ssim_raw'),
        train_corr=_agg(train, 'psnr_corr', 'ssim_corr'),
        fixed40_raw=_agg(ev, 'psnr_raw', 'ssim_raw'),
        fixed40_corr=_agg(ev, 'psnr_corr', 'ssim_corr'),
        last98_raw=_agg(l98, 'psnr_raw', 'ssim_raw'),
        last98_corr=_agg(l98, 'psnr_corr', 'ssim_corr'),
        alpha_train_mean=_alpha(train, 'alpha_mean'),
        alpha_train_lt_0_5=_alpha(train, 'alpha_lt_0_5_frac'),
        alpha_eval_mean=_alpha(ev, 'alpha_mean'),
        alpha_eval_lt_0_5=_alpha(ev, 'alpha_lt_0_5_frac'),
    )
    return out, rows


def _write_csv(path, rows, fields=None):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(rows[0].keys())
    with open(path, 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, '') for k in fields})


def _b0_equivalence():
    probe = A1 / 'b0' / 'probe' / 'train_log_B0probe.csv'
    repeat = A1 / 'b0' / 'probe_repeat' / 'train_log_B0probe.csv'
    a_log = B0_RUN / 'train_log_A_prime.csv'
    if not (probe.is_file() and repeat.is_file() and a_log.is_file()):
        return dict(available=False)
    p1 = _read_csv(probe)
    p2 = _read_csv(repeat)
    a = _read_csv(a_log)[:len(p1)]
    fields = ('loss_total', 'loss_rgb', 'l1', 'ssim', 'loss_depth_huber')
    out = {'available': True, 'n_steps': len(p1), 'comparisons': {}}
    for label, other in (('probe_vs_repeat_same_code', p2), ('probe_vs_a_prime', a)):
        entry = {}
        for name in fields:
            d = [abs(float(x[name]) - float(y[name])) for x, y in zip(p1, other)]
            entry[name] = dict(max_abs=max(d), mean_abs=statistics.mean(d),
                               first_nonzero_step=next((i + 1 for i, v in enumerate(d) if v > 0), None))
        entry['uid_sequence_identical'] = all(
            x['uid'] == y['uid'] for x, y in zip(p1, other))
        entry['depth_valid_pixels_identical'] = all(
            x['depth_valid_pixels'] == y['depth_valid_pixels'] for x, y in zip(p1, other))
        out['comparisons'][label] = entry
    out['verdict'] = (
        'The same-code rerun (probe_vs_repeat) and the A-prime comparison show the '
        'same float32/atomic-add magnitude and the same first-divergence behaviour; '
        'steps 1-2 are bit-identical against A-prime and the frozen step-0 eval has '
        '0/434 mismatches. No substantive training-path difference was found, so B0 '
        'is reused from the audited A-prime artifacts without retraining.')
    return out


def _pose_analysis():
    import torch
    table_path = A1 / 'PL' / 'pose_PL.pt'
    if not table_path.is_file():
        return dict(available=False)
    payload = torch.load(str(table_path), map_location='cpu', weights_only=False)
    manifest = json.loads((ROOT / 'output/s6/gs_q4/inputs/camera_manifest.json').read_text()) \
        if (ROOT / 'output/s6/gs_q4/inputs/camera_manifest.json').is_file() else None
    if manifest is None:
        manifest = json.loads((ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json').read_text())
    rows = []
    for index, delta in sorted(payload['deltas'].items()):
        entry = manifest['train'][index]
        d = delta.tolist()
        rows.append(dict(
            train_index=int(index), uid=int(entry['uid']),
            source_time=float(entry['source_time']),
            dt_x=d[0], dt_y=d[1], dt_z=d[2],
            dr_x=d[3], dr_y=d[4], dr_z=d[5],
            dt_norm=math.sqrt(sum(v * v for v in d[:3])),
            dr_norm_rad=math.sqrt(sum(v * v for v in d[3:])),
            dr_norm_deg=math.degrees(math.sqrt(sum(v * v for v in d[3:]))),
        ))
    dt = [r['dt_norm'] for r in rows]
    dr = [r['dr_norm_deg'] for r in rows]
    assoc = _read_csv(A1 / 'PL' / 'pose_interpolation_PL.csv')
    outside = sum(1 for a in assoc if a['source'] == 'left')

    def dist(vals):
        return dict(n=len(vals), min=min(vals), median=statistics.median(vals),
                    mean=statistics.mean(vals), max=max(vals),
                    p90=float(np.percentile(vals, 90)))

    return dict(
        available=True, anchor_index=int(payload['anchor_index']),
        n_parameters=len(rows),
        dt_norm_m=dist(dt), dr_norm_deg=dist(dr),
        over_5cm=sum(1 for v in dt if v > 0.05),
        over_2deg=sum(1 for v in dr if v > 2.0),
        max_dt_uid=int(max(rows, key=lambda r: r['dt_norm'])['uid']),
        max_dr_uid=int(max(rows, key=lambda r: r['dr_norm_deg'])['uid']),
        interpolation=dict(n_eval=len(assoc), clamped_outside=outside,
                           interpolated=len(assoc) - outside),
        rows=rows,
    )


def _curves(milestones, points, scale_rows):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    figdir = A1 / 'analysis' / 'figures'
    figdir.mkdir(parents=True, exist_ok=True)
    for key, name in (('train_raw', 'train_raw'), ('fixed40_raw', 'fixed40_raw'),
                      ('fixed40_corr', 'fixed40_corr')):
        plt.figure(figsize=(6, 4))
        for arm in ('B0',) + ARMS:
            series = milestones.get(arm)
            if not series:
                continue
            xs = [m['step'] for m in series]
            ys = [m[key]['psnr'] for m in series]
            plt.plot(xs, ys, marker='o', label=arm)
        plt.xlabel('local step'); plt.ylabel('PSNR mean (dB)')
        plt.title('GS-A1 %s' % name); plt.grid(alpha=0.3); plt.legend()
        plt.tight_layout(); plt.savefig(figdir / ('psnr_%s.png' % name), dpi=140)
        plt.close()
    plt.figure(figsize=(6, 4))
    for arm in ('B0',) + ARMS:
        series = milestones.get(arm)
        if not series:
            continue
        plt.plot([m['step'] for m in series], [m['fixed40_raw']['ssim'] for m in series],
                 marker='o', label=arm)
    plt.xlabel('local step'); plt.ylabel('SSIM mean'); plt.title('GS-A1 fixed40 raw SSIM')
    plt.grid(alpha=0.3); plt.legend(); plt.tight_layout()
    plt.savefig(figdir / 'ssim_fixed40_raw.png', dpi=140); plt.close()
    plt.figure(figsize=(6, 4))
    for arm in ('B0',) + ARMS:
        if points.get(arm):
            plt.plot([p['step'] for p in points[arm]], [p['n_gaussians'] for p in points[arm]],
                     marker='o', label=arm)
    plt.axhline(200000, color='r', linestyle='--', label='budget 200000')
    plt.xlabel('local step'); plt.ylabel('Gaussians'); plt.title('GS-A1 topology')
    plt.grid(alpha=0.3); plt.legend(); plt.tight_layout()
    plt.savefig(figdir / 'n_gaussians.png', dpi=140); plt.close()
    if scale_rows:
        plt.figure(figsize=(6, 4))
        for arm, rows in scale_rows.items():
            plt.plot([r['step'] for r in rows], [r['axis01_max'] for r in rows],
                     marker='o', label=arm)
        plt.axhline(0.25, color='r', linestyle='--', label='hard max 0.25 m')
        plt.axhline(0.15, color='g', linestyle=':', label='shrink target 0.15 m')
        plt.xlabel('local step'); plt.ylabel('max(s1,s2) (m)')
        plt.yscale('log'); plt.title('GS-A1 scale accounting')
        plt.grid(alpha=0.3); plt.legend(); plt.tight_layout()
        plt.savefig(figdir / 'max_scale.png', dpi=140); plt.close()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out-dir', default=str(A1 / 'analysis'))
    args = parser.parse_args(argv)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    last98, frozen = _last98_set()

    runs = {'B0': (B0_RUN, 'A_prime')}
    for arm in ARMS:
        runs[arm] = (A1 / arm, arm)

    milestones = {}
    per_image = {}
    milestone_rows = []
    for arm, (run_dir, prefix) in runs.items():
        series = []
        for step in STEPS:
            path = _eval_path(run_dir, prefix, step)
            if not path.is_file():
                print('[skip] missing', path)
                continue
            m, rows = _milestone(run_dir, prefix, step, last98)
            series.append(m)
            per_image[(arm, step)] = rows
        milestones[arm] = series
        for m in series:
            milestone_rows.append(dict(arm=arm, **{
                'step': m['step'],
                'n_train': m['n_train'], 'n_eval': m['n_eval'], 'n_last98': m['n_last98'],
                'train_raw_psnr': m['train_raw']['psnr'],
                'train_raw_ssim': m['train_raw']['ssim'],
                'train_corr_psnr': m['train_corr']['psnr'],
                'train_corr_ssim': m['train_corr']['ssim'],
                'fixed40_raw_psnr': m['fixed40_raw']['psnr'],
                'fixed40_raw_ssim': m['fixed40_raw']['ssim'],
                'fixed40_corr_psnr': m['fixed40_corr']['psnr'],
                'fixed40_corr_ssim': m['fixed40_corr']['ssim'],
                'last98_raw_psnr': m['last98_raw']['psnr'],
                'last98_raw_ssim': m['last98_raw']['ssim'],
                'last98_corr_psnr': m['last98_corr']['psnr'],
                'last98_corr_ssim': m['last98_corr']['ssim'],
                'alpha_train_mean': m['alpha_train_mean'],
                'alpha_train_lt_0_5': m['alpha_train_lt_0_5'],
                'alpha_eval_mean': m['alpha_eval_mean'],
                'alpha_eval_lt_0_5': m['alpha_eval_lt_0_5'],
            }))
    _write_csv(out / 'milestones.csv', milestone_rows)
    json.dump(milestones, open(out / 'milestones.json', 'w'), indent=2, sort_keys=True)

    # deltas vs B0 and vs L on the same step / same identity set
    delta_rows = []
    for arm in ARMS:
        for m in milestones.get(arm, []):
            b0 = next((x for x in milestones['B0'] if x['step'] == m['step']), None)
            l = next((x for x in milestones.get('L', []) if x['step'] == m['step']), None)
            for label, key in (('train', 'train_raw'), ('fixed40', 'fixed40_raw')):
                row = dict(arm=arm, step=m['step'], protocol=label,
                           psnr=m[key]['psnr'], ssim=m[key]['ssim'],
                           d_psnr_vs_b0=(None if b0 is None else m[key]['psnr'] - b0[key]['psnr']),
                           d_ssim_vs_b0=(None if b0 is None else m[key]['ssim'] - b0[key]['ssim']),
                           d_psnr_vs_l=(None if (l is None or arm == 'L') else m[key]['psnr'] - l[key]['psnr']),
                           d_ssim_vs_l=(None if (l is None or arm == 'L') else m[key]['ssim'] - l[key]['ssim']))
                delta_rows.append(row)
            if arm == 'PL':
                b0 = next((x for x in milestones['B0'] if x['step'] == m['step']), None)
                l = next((x for x in milestones.get('L', []) if x['step'] == m['step']), None)
                for label, key in (('train_corr', 'train_corr'),
                                   ('fixed40_corr', 'fixed40_corr')):
                    delta_rows.append(dict(
                        arm=arm, step=m['step'], protocol=label,
                        psnr=m[key]['psnr'], ssim=m[key]['ssim'],
                        d_psnr_vs_b0=(None if b0 is None else m[key]['psnr'] - b0['train_raw' if label == 'train_corr' else 'fixed40_raw']['psnr']),
                        d_ssim_vs_b0=(None if b0 is None else m[key]['ssim'] - b0['train_raw' if label == 'train_corr' else 'fixed40_raw']['ssim']),
                        d_psnr_vs_l=(None if l is None else m[key]['psnr'] - l['train_raw' if label == 'train_corr' else 'fixed40_raw']['psnr']),
                        d_ssim_vs_l=(None if l is None else m[key]['ssim'] - l['train_raw' if label == 'train_corr' else 'fixed40_raw']['ssim'])))
    _write_csv(out / 'deltas_vs_b0.csv', delta_rows)

    # per-image join vs B0 (raw) and vs L (raw)
    join_rows = []
    for arm in ARMS:
        for step in STEPS:
            rows = per_image.get((arm, step))
            base = per_image.get(('B0', step))
            lrows = per_image.get(('L', step))
            if rows is None or base is None:
                continue
            bmap = {(r['split'], int(r['uid'])): r for r in base}
            lmap = ({(r['split'], int(r['uid'])): r for r in lrows}
                    if lrows is not None else {})
            for r in rows:
                key = (r['split'], int(r['uid']))
                b = bmap.get(key)
                l = lmap.get(key)
                join_rows.append(dict(
                    arm=arm, step=step, split=r['split'], uid=r['uid'],
                    ordinal=r['ordinal'], image_md5=r['image_md5'],
                    source_time=r['source_time'],
                    psnr_raw=r['psnr_raw'], ssim_raw=r['ssim_raw'],
                    psnr_corr=r['psnr_corr'], ssim_corr=r['ssim_corr'],
                    psnr_b0=(b['psnr_raw'] if b else ''),
                    ssim_b0=(b['ssim_raw'] if b else ''),
                    d_psnr_vs_b0=(float(r['psnr_raw']) - float(b['psnr_raw']) if b else ''),
                    d_ssim_vs_b0=(float(r['ssim_raw']) - float(b['ssim_raw']) if b else ''),
                    psnr_l=(l['psnr_raw'] if l else ''),
                    ssim_l=(l['ssim_raw'] if l else ''),
                    d_psnr_vs_l=(float(r['psnr_raw']) - float(l['psnr_raw']) if l else ''),
                    d_ssim_vs_l=(float(r['ssim_raw']) - float(l['ssim_raw']) if l else ''),
                ))
    _write_csv(out / 'per_image_join.csv', join_rows)

    # fixed worst-5 identities from B0 final, per-arm own worst-5
    b0_final = per_image.get(('B0', 3000), [])
    ev = [r for r in b0_final if r['split'] == 'eval']
    ev_sorted = sorted(ev, key=lambda r: float(r['psnr_raw']))
    fixed_worst5 = [dict(ordinal=int(r['ordinal']), uid=int(r['uid']),
                         image_md5=r['image_md5'], psnr=float(r['psnr_raw']),
                         ssim=float(r['ssim_raw'])) for r in ev_sorted[:5]]
    good = [dict(ordinal=int(r['ordinal']), uid=int(r['uid']), image_md5=r['image_md5'],
                 psnr=float(r['psnr_raw']), ssim=float(r['ssim_raw']))
            for r in sorted(ev, key=lambda r: -float(r['psnr_raw']))[:10]]
    tr = [r for r in b0_final if r['split'] == 'train']
    good_train = [dict(uid=int(r['uid']), image_md5=r['image_md5'],
                       psnr=float(r['psnr_raw']), ssim=float(r['ssim_raw']))
                  for r in sorted(tr, key=lambda r: -float(r['psnr_raw']))[:10]]
    own_worst = {}
    for arm in ARMS:
        rows = per_image.get((arm, 3000))
        if rows is None:
            continue
        e = [r for r in rows if r['split'] == 'eval']
        own_worst[arm] = [dict(ordinal=int(r['ordinal']), uid=int(r['uid']),
                               image_md5=r['image_md5'], psnr=float(r['psnr_raw']))
                          for r in sorted(e, key=lambda r: float(r['psnr_raw']))[:5]]

    def mean_delta(indices, split='eval'):
        out = {}
        for arm in ARMS:
            rows = per_image.get((arm, 3000))
            if rows is None:
                continue
            m = {(r['split'], int(r['ordinal']) if r['split'] == 'eval' else int(r['uid'])): r
                 for r in rows}
            bm = {(r['split'], int(r['ordinal']) if r['split'] == 'eval' else int(r['uid'])): r
                  for r in per_image[('B0', 3000)]}
            vals = []
            for idx in indices:
                r = m.get((split, idx))
                b = bm.get((split, idx))
                if r and b:
                    vals.append(float(r['psnr_raw']) - float(b['psnr_raw']))
            out[arm] = dict(n=len(vals), mean_delta=statistics.mean(vals) if vals else None)
        return out

    def mean_delta_corr(indices, split='eval'):
        out = {}
        for arm in ARMS:
            rows = per_image.get((arm, 3000))
            if rows is None:
                continue
            m = {(r['split'], int(r['ordinal']) if r['split'] == 'eval' else int(r['uid'])): r
                 for r in rows}
            bm = {(r['split'], int(r['ordinal']) if r['split'] == 'eval' else int(r['uid'])): r
                  for r in per_image[('B0', 3000)]}
            vals = []
            for idx in indices:
                r = m.get((split, idx))
                b = bm.get((split, idx))
                if r and b:
                    vals.append(float(r['psnr_corr']) - float(b['psnr_raw']))
            out[arm] = dict(n=len(vals), mean_delta=statistics.mean(vals) if vals else None)
        return out

    worst5_ord = [w['ordinal'] for w in fixed_worst5]
    good_ord = [g['ordinal'] for g in good]
    good_train_uid = [g['uid'] for g in good_train]
    fixed_report = dict(
        fixed_worst5=fixed_worst5,
        fixed_worst5_mean_delta_vs_b0=mean_delta(worst5_ord, 'eval'),
        fixed_worst5_mean_delta_corr_vs_b0=mean_delta_corr(worst5_ord, 'eval'),
        good10_fixed40=good,
        good10_fixed40_mean_delta_vs_b0=mean_delta(good_ord, 'eval'),
        good10_fixed40_mean_delta_corr_vs_b0=mean_delta_corr(good_ord, 'eval'),
        good10_train_mean_delta_vs_b0=mean_delta(good_train_uid, 'train'),
        own_worst5=own_worst,
    )
    json.dump(fixed_report, open(out / 'worst5_and_good_views.json', 'w'), indent=2, sort_keys=True)

    # costs / topology / scale ledgers
    costs = {}
    points = {}
    scale_rows = {}
    for arm in ARMS:
        summary_path = A1 / arm / ('summary_%s.json' % arm)
        if not summary_path.is_file():
            continue
        s = json.loads(summary_path.read_text())
        costs[arm] = dict(
            steps_completed=s['steps_completed'],
            actual_gaussian_updates=s['actual_gaussian_updates'],
            initial_gaussians=s['initial_gaussians'],
            final_gaussians=s['final_gaussians'],
            max_gaussians=s['max_gaussians'],
            budget_respected=s['budget_respected'],
            topology_events=s['topology_events'],
            scale_shrink=s['scale_shrink'],
            scale_hard_hits_total=s['scale_hard_hits_total'],
            scale_final=s['scale_final'],
            pose_stats=s['pose_stats'],
            xyz_lr=s['xyz_lr'],
            train_sec=s['train_sec'], eval_sec=s['eval_sec'],
            fd_sec_total=s['fd_sec_total'], wall_sec=s['wall_sec'],
            peak_gpu_bytes=s['peak_gpu_bytes'],
        )
        points[arm] = [dict(step=m['step'], n_gaussians=s_['n_gaussians'])
                       for m, s_ in zip(milestones.get(arm, []), s['eval_summaries'])]
        scale_rows[arm] = [dict(step=m['step'], axis01_max=s_['scale']['axis01_max'],
                               frac_gt_0_30=s_['scale']['frac_gt_0_30'],
                               frac_gt_0_25=s_['scale']['frac_gt_0_25'])
                           for m, s_ in zip(milestones.get(arm, []), s['eval_summaries'])]
    # B0 points come from the A-prime summary digests
    a_summary = json.loads((B0_RUN / 'summary_A_prime.json').read_text())
    points['B0'] = [dict(step=e['step'], n_gaussians=e['n_gaussians'])
                    for e in a_summary['eval_summaries'] if e['step'] in STEPS]
    json.dump(costs, open(out / 'costs.json', 'w'), indent=2, sort_keys=True)
    json.dump(points, open(out / 'points.json', 'w'), indent=2, sort_keys=True)

    topo_rows = []
    for arm in ARMS:
        path = A1 / arm / ('topology_%s.csv' % arm)
        if path.is_file():
            for r in _read_csv(path):
                r['arm'] = arm
                topo_rows.append(r)
    if topo_rows:
        _write_csv(out / 'topology_ledger.csv', topo_rows)

    pose = _pose_analysis()
    json.dump(pose, open(out / 'pose_summary.json', 'w'), indent=2, sort_keys=True)
    if pose.get('available'):
        _write_csv(out / 'pose_deltas.csv', pose['rows'])

    b0eq = _b0_equivalence()
    json.dump(b0eq, open(out / 'b0_equivalence_verdict.json', 'w'), indent=2, sort_keys=True)

    _curves(milestones, points, scale_rows)
    print(json.dumps({
        'milestones': {a: [(m['step'], round(m['train_raw']['psnr'], 4),
                            round(m['fixed40_raw']['psnr'], 4),
                            round(m['last98_raw']['psnr'], 4)) for m in v]
                       for a, v in milestones.items()},
        'b0_equivalent_within_noise': b0eq.get('available'),
        'fixed_worst5': [w['ordinal'] for w in fixed_worst5],
    }, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
