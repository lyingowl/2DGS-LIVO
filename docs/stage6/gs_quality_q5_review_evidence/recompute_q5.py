#!/usr/bin/env python
"""GS-Q5 independent CPU recompute (review evidence).

Reads the frozen checkpoint on CPU, recomputes the two masks, and recomputes
all paired/group statistics from the existing per-view CSVs.  No CUDA, no
rasterizer, no render/train/ROS/bag.
"""
import csv
import json
import math
import hashlib
import os
from pathlib import Path

os.environ.setdefault('CUDA_VISIBLE_DEVICES', '')
import numpy as np
import torch

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
CKPT = ROOT / 'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth'
PV = ROOT / 'output/s6/gs_quality_q5/attempts/attempt_20261101T121601Z/per_view.csv'
Q4 = ROOT / 'output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/per_camera.csv'
MASK_IN = ROOT / 'output/s6/gs_quality_q5/inputs/mask_ids.npz'
MASK_GPU = ROOT / 'output/s6/gs_quality_q5/attempts/attempt_20261101T121601Z/mask_ids.npz'
OUT = Path(__file__).with_name('recompute_q5.json')
MASK_THRESH = {'mask_2m': (2.0, 0.5), 'mask_0p5m': (0.5, 0.5)}


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def q(a, p):
    return float(np.quantile(np.asarray(a, dtype=np.float64), p))


def main():
    out = {}
    out['ckpt_sha256'] = sha256(CKPT)
    model_args, iteration = torch.load(str(CKPT), map_location='cpu', weights_only=False)
    scaling = torch.exp(model_args[4].detach().cpu().double())
    opacity = torch.sigmoid(model_args[6].detach().cpu().double()).reshape(-1)
    s = 0.5 * (scaling[:, 0] + scaling[:, 1])
    o = opacity

    masks = {
        'mask_2m': (s > 2.0) & (o < 0.5),
        'mask_0p5m': (s > 0.5) & (o < 0.5),
    }
    out['checkpoint'] = dict(
        iteration=int(iteration), n_gaussians=int(model_args[1].shape[0]),
        active_sh_degree_note='read from attempt summary; not stored in ckpt tuple',
        scale_mean_axis_stats=dict(
            median=float(s.median()), mean=float(s.mean()), p90=float(torch.quantile(s, 0.9)),
            max=float(s.max()), min=float(s.min()),
            frac_gt_2m=float((s > 2.0).double().mean()),
            frac_gt_0p5m=float((s > 0.5).double().mean())),
        opacity_stats=dict(
            median=float(o.median()), mean=float(o.mean()),
            frac_lt_0p5=float((o < 0.5).double().mean())),
    )

    # Counts/IDs: CPU recompute vs CPU precheck npz vs GPU-applied npz.
    cpu_npz = np.load(MASK_IN)
    gpu_npz = np.load(MASK_GPU)
    mask_out = {}
    for name, m in masks.items():
        ids = np.flatnonzero(m.numpy()).astype(np.int64)
        cpu_ids = cpu_npz[name].astype(np.int64)
        gpu_ids = gpu_npz[name].astype(np.int64)
        mask_out[name] = dict(
            count=int(m.sum()), fraction=float(m.double().mean()),
            ids_sha256=hashlib.sha256(ids.astype(np.int32).tobytes()).hexdigest(),
            cpu_precheck_symdiff=int(np.setdiff1d(ids, cpu_ids).size + np.setdiff1d(cpu_ids, ids).size),
            gpu_applied_symdiff=int(np.setdiff1d(ids, gpu_ids).size + np.setdiff1d(gpu_ids, ids).size),
            gpu_ids_sha256=hashlib.sha256(gpu_ids.astype(np.int32).tobytes()).hexdigest(),
            opacity_in_group=dict(
                median=float(o[m].median()), mean=float(o[m].mean()),
                p90=float(torch.quantile(o[m], 0.9)), max=float(o[m].max())),
            scale_in_group=dict(
                median=float(s[m].median()), mean=float(s[m].mean()),
                p90=float(torch.quantile(s[m], 0.9)), max=float(s[m].max())),
        )
    mask_out['nesting'] = dict(
        only_in_2m_not_0p5m=int((masks['mask_2m'] & ~masks['mask_0p5m']).sum()),
        only_in_0p5m_not_2m=int((masks['mask_0p5m'] & ~masks['mask_2m']).sum()),
        subset_ok=bool((masks['mask_2m'] & ~masks['mask_0p5m']).sum() == 0),
    )
    # Q4's 74.3% figure: fraction with opacity<0.5 among s>2m.
    mask_out['q4_consistency'] = dict(
        s_gt_2m_total=int((s > 2.0).sum()),
        s_gt_2m_opacity_lt_0p5_fraction=float(((s > 2.0) & (o < 0.5)).sum() / (s > 2.0).sum()),
        s_gt_2m_opacity_median=float(o[s > 2.0].median()),
        max_axis_instead_of_mean_delta_note='mask uses (sx+sy)/2 per Q5 definition',
    )
    # Float32 vs float64 mask stability (CPU only).
    scaling32 = torch.exp(model_args[4].detach().cpu())
    opacity32 = torch.sigmoid(model_args[6].detach().cpu()).reshape(-1)
    mean32 = 0.5 * (scaling32[:, 0] + scaling32[:, 1])
    precision = {}
    for name in masks:
        mask32 = (mean32 > MASK_THRESH[name][0]) & (opacity32 < MASK_THRESH[name][1])
        precision[name] = int((mask32 ^ masks[name]).sum())
    out['precision_float32_vs_float64_symdiff'] = precision

    out['masks'] = mask_out

    # Baseline reproduction against Q4.
    q4 = {}
    with open(Q4, newline='') as f:
        for r in csv.DictReader(f):
            q4[(r['split'], int(r['uid']))] = r
    rows = list(csv.DictReader(open(PV, newline='')))
    out['per_view_rows'] = len(rows)
    by_case = {}
    for r in rows:
        by_case.setdefault(r['case'], {}).setdefault(r['split'], []).append(r)
    base_diff = {}
    compared = 0
    for r in by_case['original']['train'] + by_case['original']['eval']:
        ref = q4[(r['split'], int(r['uid']))]
        for k in ('psnr', 'ssim', 'mse_rgb', 'sse_rgb'):
            d = abs(float(r[k]) - float(ref[k]))
            base_diff[k] = max(base_diff.get(k, 0.0), d)
        compared += 1
    out['q4_baseline_crosscheck'] = dict(compared=compared, max_abs_diff=base_diff)

    def agg(vals):
        a = np.asarray(vals, dtype=np.float64)
        return dict(n=int(a.size), mean=float(a.mean()), median=float(np.median(a)),
                    p10=q(a, .1), p25=q(a, .25), p75=q(a, .75), p90=q(a, .9),
                    min=float(a.min()), max=float(a.max()))

    group = {}
    paired = {}
    for case, splits in by_case.items():
        for split, rs in splits.items():
            group[f'{case}/{split}'] = dict(
                n=len(rs),
                psnr=agg([float(r['psnr']) for r in rs]),
                ssim=agg([float(r['ssim']) for r in rs]),
                alpha_mean=agg([float(r['alpha_mean']) for r in rs]),
                alpha_lt_0_5=agg([float(r['alpha_lt_0_5_frac']) for r in rs]),
                rgb_std=agg([float(r['rgb_std']) for r in rs]),
                radii_positive_mean=float(np.mean([float(r['radii_positive']) for r in rs])),
            )
            if case == 'original':
                continue
            deltas, ssimd, alphad, lowd, stdd = [], [], [], [], []
            improved = degraded = 0
            for r in rs:
                b = next(x for x in by_case['original'][split] if int(x['uid']) == int(r['uid']))
                d = float(r['psnr']) - float(b['psnr'])
                deltas.append(d)
                ssimd.append(float(r['ssim']) - float(b['ssim']))
                alphad.append(float(r['alpha_mean']) - float(b['alpha_mean']))
                lowd.append(float(r['alpha_lt_0_5_frac']) - float(b['alpha_lt_0_5_frac']))
                stdd.append(float(r['rgb_std']) - float(b['rgb_std']))
                improved += d > 0
                degraded += d < 0
            paired[f'{case}/{split}'] = dict(
                psnr_delta=agg(deltas), improved=int(improved), degraded=int(degraded),
                unchanged=int(len(deltas) - improved - degraded),
                ssim_delta_mean=float(np.mean(ssimd)),
                alpha_mean_delta_mean=float(np.mean(alphad)),
                alpha_lt_0_5_delta_max=float(np.max(lowd)),
                rgb_std_delta_mean=float(np.mean(stdd)),
                max_new_alpha_lt_0_5=max(float(r['alpha_lt_0_5_frac']) for r in rs),
            )
    out['group'] = group
    out['paired'] = paired

    # Progress bins exactly as the report.
    bins = [(0, 35), (35, 70), (70, 105), (105, 140)]
    prog = {}
    for case in ('mask_2m', 'mask_0p5m'):
        for split in ('train', 'eval'):
            rs = by_case[case][split]
            for lo, hi in bins:
                sel = [r for r in rs if lo <= float(r['source_progress_sec']) < hi
                       or (hi == 140 and float(r['source_progress_sec']) == 140.0)]
                ds = []
                imp = deg = 0
                for r in sel:
                    b = next(x for x in by_case['original'][split] if int(x['uid']) == int(r['uid']))
                    d = float(r['psnr']) - float(b['psnr'])
                    ds.append(d)
                    imp += d > 0
                    deg += d < 0
                prog[f'{case}/{split}/{lo}_{hi}'] = dict(
                    n=len(sel), mean=float(np.mean(ds)) if ds else None,
                    median=float(np.median(ds)) if ds else None,
                    improved=imp, degraded=deg)
    out['by_progress'] = prog

    # Baseline quality bands and Pearson (report §4.2).
    bands = {}
    for case in ('mask_2m', 'mask_0p5m'):
        for split in ('train', 'eval'):
            bs, ds = [], []
            for r in by_case[case][split]:
                b = next(x for x in by_case['original'][split] if int(x['uid']) == int(r['uid']))
                bp, d = float(b['psnr']), float(r['psnr']) - float(b['psnr'])
                bs.append(bp); ds.append(d)
            row = {}
            for name, lo, hi in (('<15', -1e9, 15), ('15-18', 15, 18), ('>=18', 18, 1e9)):
                sel = [i for i, v in enumerate(bs) if lo <= v < hi]
                sd = [ds[i] for i in sel]
                row[name] = dict(n=len(sel), mean=float(np.mean(sd)) if sd else None,
                                 improved=int(sum(x > 0 for x in sd)),
                                 degraded=int(sum(x < 0 for x in sd)))
            row['pearson_baseline_vs_delta'] = (
                float(np.corrcoef(bs, ds)[0, 1]) if len(bs) > 1 else None)
            bands[f'{case}/{split}'] = row
    out['baseline_bands'] = bands

    # Extremes and the specific values cited in the report.
    ext = {}
    for case in ('mask_2m', 'mask_0p5m'):
        for split in ('train', 'eval'):
            recs = []
            for r in by_case[case][split]:
                b = next(x for x in by_case['original'][split] if int(x['uid']) == int(r['uid']))
                recs.append(dict(split=split, uid=int(r['uid']), ordinal=int(r['ordinal']),
                                 baseline=float(b['psnr']), psnr=float(r['psnr']),
                                 delta=float(r['psnr']) - float(b['psnr'])))
            recs.sort(key=lambda x: x['delta'])
            ext[f'{case}/{split}'] = dict(worst3=recs[:3], best3=recs[-3:][::-1])
    out['extremes'] = ext
    # eval #32 and uid 359 cited in the report
    cited = {}
    for case in ('mask_2m', 'mask_0p5m'):
        for r in rows:
            if r['case'] != case:
                continue
            if r['split'] == 'eval' and int(r['ordinal']) == 32:
                b = next(x for x in by_case['original']['eval'] if int(x['uid']) == int(r['uid']))
                cited[f'{case}/eval32'] = dict(uid=int(r['uid']), baseline=float(b['psnr']),
                                               psnr=float(r['psnr']))
            if r['split'] == 'train' and int(r['uid']) == 359:
                b = next(x for x in by_case['original']['train'] if int(x['uid']) == int(r['uid']))
                cited[f'{case}/train359'] = dict(baseline=float(b['psnr']), psnr=float(r['psnr']),
                                                 delta=float(r['psnr']) - float(b['psnr']))
    out['cited'] = cited

    # Alpha claims.
    out['alpha_claims'] = dict(
        max_alpha_lt_0_5=float(max(float(r['alpha_lt_0_5_frac']) for r in rows)),
        min_alpha_mean=float(min(float(r['alpha_mean']) for r in rows)),
        min_alpha_p10=float(min(float(r['alpha_p10']) for r in rows)),
    )

    # Original wall clock (only UTC stamps; no render-loop claim).
    started = (ROOT / 'output/s6/gs_quality_q5/attempts/attempt_20261101T121601Z/started_utc.txt').read_text().strip()
    finished = (ROOT / 'output/s6/gs_quality_q5/attempts/attempt_20261101T121601Z/finished_utc.txt').read_text().strip()
    out['attempt'] = dict(exit=int((ROOT / 'output/s6/gs_quality_q5/attempts/attempt_20261101T121601Z/exit_code.txt').read_text().strip()),
                          stderr_bytes=(ROOT / 'output/s6/gs_quality_q5/attempts/attempt_20261101T121601Z/stderr.log').stat().st_size,
                          started_utc=started, finished_utc=finished,
                          note='UTC stamps only; script render-loop elapsed is not used here')

    OUT.write_text(json.dumps(out, indent=2, sort_keys=True) + '\n')
    print(json.dumps(out, indent=2, sort_keys=True)[:6000])


if __name__ == '__main__':
    main()
