#!/usr/bin/env python3
"""GS-Q5 CPU-only analysis of the single three-case forward attempt.

Reads the attempt's ``per_view.csv`` / ``summary.json`` / ``subset_raw`` and
writes paired per-view comparison tables, paired distributions by split and by
source-progress bucket, and fixed-mapping GT/RGB/alpha montages for the GS-Q4
worst-5 eval frames plus their nearest accepted train neighbours.

No CUDA, no renderer import, no model, no training.  Improvement counts are
strict sign counts of the paired PSNR delta; no dB pass line is introduced.
"""
import argparse
import csv
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gs_q4_render_all import PROGRESS_BINS  # noqa: E402

CASES = ('mask_2m', 'mask_0p5m')
DIFF_GAIN = 4.0
SIGNED_GAIN = 8.0


def _utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _quantiles(values):
    if not values:
        return {}
    arr = np.asarray(values, dtype=np.float64)
    return dict(
        mean=float(arr.mean()),
        median=float(np.median(arr)),
        p10=float(np.percentile(arr, 10)),
        p25=float(np.percentile(arr, 25)),
        p75=float(np.percentile(arr, 75)),
        p90=float(np.percentile(arr, 90)),
        min=float(arr.min()),
        max=float(arr.max()),
    )


def _paired_stats(rows):
    psnr = [r['delta_psnr'] for r in rows]
    return dict(
        n=len(rows),
        psnr_delta=_quantiles(psnr),
        improved=int(sum(1 for v in psnr if v > 0.0)),
        degraded=int(sum(1 for v in psnr if v < 0.0)),
        unchanged=int(sum(1 for v in psnr if v == 0.0)),
        ssim_delta=_quantiles([r['delta_ssim'] for r in rows]),
        alpha_mean_delta=_quantiles([r['delta_alpha_mean'] for r in rows]),
        alpha_lt_0_5_frac_delta=_quantiles(
            [r['delta_alpha_lt_0_5_frac'] for r in rows]),
        rgb_std_delta=_quantiles([r['delta_rgb_std'] for r in rows]),
        new_alpha_lt_0_5_views=int(sum(
            1 for r in rows if r['delta_alpha_lt_0_5_frac'] > 0.0)),
        lost_alpha_frac_total=float(sum(
            max(0.0, r['delta_alpha_lt_0_5_frac']) for r in rows)),
    )


def _load_case_panels(subset_raw, key):
    from PIL import Image

    def _arr(name):
        with Image.open(subset_raw / name) as image:
            return np.asarray(image.convert('RGB'), dtype=np.uint8)

    gt = _arr('%s_gt.png' % key)
    panels = {'gt': gt}
    for case in ('original', 'mask_2m', 'mask_0p5m'):
        panels[case] = dict(
            rgb=_arr('%s_%s_rgb.png' % (key, case)),
            alpha=_arr('%s_%s_alpha.png' % (key, case)))
    return panels


def _gray_from_rgb(rgb):
    return rgb.astype(np.float64).mean(axis=2)


def _diff_gray(a, b, gain):
    value = np.abs(a.astype(np.float64) - b.astype(np.float64)) * gain
    return np.clip(value, 0, 255).astype(np.uint8)


def _signed_diff(a, b, gain):
    value = (a.astype(np.float64) - b.astype(np.float64)) * gain + 127.5
    return np.clip(value, 0, 255).astype(np.uint8)


def _alpha_panel(alpha_rgb):
    return alpha_rgb


def _hole_panel(alpha_a, alpha_b):
    """White where either case dropped a pixel below 0.5 alpha."""
    a = alpha_a[..., 0].astype(np.int16)
    b = alpha_b[..., 0].astype(np.int16)
    hole = np.minimum(a, b)
    mask = (hole < 128).astype(np.uint8) * 255
    return np.repeat(mask[:, :, None], 3, axis=2)


def _label(canvas, draw, xy, text):
    draw.text(xy, text, fill=(255, 255, 255))


def _montage(panels, path, key, meta):
    from PIL import Image, ImageDraw

    gt = panels['gt']
    original = panels['original']
    m2 = panels['mask_2m']
    m05 = panels['mask_0p5m']

    gt_gray = _gray_from_rgb(gt)
    grid = [
        [('GT', gt),
         ('original', original['rgb']),
         ('mask s>2.0m o<0.5', m2['rgb']),
         ('mask s>0.5m o<0.5', m05['rgb'])],
        [('alpha original', original['alpha']),
         ('alpha s>2.0m', m2['alpha']),
         ('alpha s>0.5m', m05['alpha']),
         ('alpha<0.5 either (white)', _hole_panel(m2['alpha'], m05['alpha']))],
        [('|s>2.0m - orig| x%g' % DIFF_GAIN,
          _diff_gray(m2['rgb'], original['rgb'], DIFF_GAIN)),
         ('|s>0.5m - orig| x%g' % DIFF_GAIN,
          _diff_gray(m05['rgb'], original['rgb'], DIFF_GAIN)),
         ('signed s>2.0m - orig x%g' % SIGNED_GAIN,
          _signed_diff(m2['rgb'], original['rgb'], SIGNED_GAIN)),
         ('signed s>0.5m - orig x%g' % SIGNED_GAIN,
          _signed_diff(m05['rgb'], original['rgb'], SIGNED_GAIN))],
    ]
    h, w = gt.shape[:2]
    gap, bar = 4, 15
    cols, rows = 4, 3
    canvas = Image.new('RGB', (cols * w + (cols - 1) * gap,
                               rows * (h + bar) + (rows - 1) * gap + 30),
                       (24, 24, 24))
    draw = ImageDraw.Draw(canvas)
    for row_index, row in enumerate(grid):
        for col_index, (name, arr) in enumerate(row):
            x = col_index * (w + gap)
            y = row_index * (h + bar + gap)
            canvas.paste(Image.fromarray(arr), (x, y + bar))
            _label(canvas, draw, (x + 2, y + 1), name)
    banner = ('%s | gt gray mean %.1f | fixed mapping: RGB clamp[0,1], diff gain %g, '
              'signed gain %g | psnr orig %.3f / 2m %.3f / 0.5m %.3f'
              % (key, float(gt_gray.mean()), DIFF_GAIN, SIGNED_GAIN,
                 meta['cases']['original']['psnr'],
                 meta['cases']['mask_2m']['psnr'],
                 meta['cases']['mask_0p5m']['psnr']))
    _label(canvas, draw, (2, canvas.height - 13), banner)
    canvas.save(path)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt-dir', required=True)
    parser.add_argument('--analysis-dir', required=True)
    parser.add_argument('--q4-per-camera', required=True)
    args = parser.parse_args(argv)

    attempt = Path(args.attempt_dir).resolve()
    analysis = Path(args.analysis_dir).resolve()
    analysis.mkdir(parents=True, exist_ok=True)
    subset_raw = attempt / 'subset_raw'
    subset_montage = analysis / 'subset_montage'
    subset_montage.mkdir(exist_ok=True)

    rows = []
    with open(attempt / 'per_view.csv', newline='') as stream:
        for row in csv.DictReader(stream):
            rows.append(row)
    if len(rows) != 3 * 434:
        raise SystemExit('per_view.csv has %d rows, expected 1302' % len(rows))
    summary = json.loads((attempt / 'summary.json').read_text())
    mask_summary = json.loads((attempt / 'mask_summary.json').read_text())
    subset_index = json.loads((attempt / 'subset_index.json').read_text())

    by_key = {}
    for row in rows:
        key = (row['case'], row['split'], int(row['uid']))
        if key in by_key:
            raise SystemExit('duplicate row %s' % (key,))
        by_key[key] = row

    comparison = []
    for split in ('train', 'eval'):
        uids = sorted({int(r['uid']) for r in rows if r['split'] == split})
        for uid in uids:
            base = by_key[('original', split, uid)]
            item = dict(
                split=split, uid=uid, ordinal=int(base['ordinal']),
                image_md5=base['image_md5'],
                source_progress_sec=float(base['source_progress_sec']),
                online_admission=base['online_admission'],
                psnr_original=float(base['psnr']),
                ssim_original=float(base['ssim']),
                alpha_mean_original=float(base['alpha_mean']),
                alpha_lt_0_5_frac_original=float(base['alpha_lt_0_5_frac']),
                rgb_std_original=float(base['rgb_std']),
                rgb_mean_original=float(base['rgb_mean']),
                radii_positive_original=int(base['radii_positive']),
            )
            for case in CASES:
                row = by_key[(case, split, uid)]
                item.update({
                    'psnr_%s' % case: float(row['psnr']),
                    'delta_psnr_%s' % case: float(row['psnr']) - float(base['psnr']),
                    'ssim_%s' % case: float(row['ssim']),
                    'delta_ssim_%s' % case: float(row['ssim']) - float(base['ssim']),
                    'alpha_mean_%s' % case: float(row['alpha_mean']),
                    'delta_alpha_mean_%s' % case: (
                        float(row['alpha_mean']) - float(base['alpha_mean'])),
                    'alpha_lt_0_5_frac_%s' % case: float(row['alpha_lt_0_5_frac']),
                    'delta_alpha_lt_0_5_frac_%s' % case: (
                        float(row['alpha_lt_0_5_frac'])
                        - float(base['alpha_lt_0_5_frac'])),
                    'rgb_std_%s' % case: float(row['rgb_std']),
                    'delta_rgb_std_%s' % case: (
                        float(row['rgb_std']) - float(base['rgb_std'])),
                    'radii_positive_%s' % case: int(row['radii_positive']),
                })
            comparison.append(item)
    if len(comparison) != 434:
        raise SystemExit('comparison has %d rows' % len(comparison))

    fields = list(comparison[0].keys())
    with open(analysis / 'comparison.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(comparison)

    paired = dict(schema='gs-q5-paired-summary-v1', generated_utc=_utc_now(),
                  note='delta = case - original on the same camera and model; '
                       'positive PSNR/SSIM is better. Strict sign counts only; '
                       'no dB pass line.')
    for case in CASES:
        delta_key = 'delta_psnr_%s' % case
        ssim_key = 'delta_ssim_%s' % case
        alpha_key = 'delta_alpha_mean_%s' % case
        frac_key = 'delta_alpha_lt_0_5_frac_%s' % case
        std_key = 'delta_rgb_std_%s' % case
        view = dict(
            split={},
            by_progress={},
        )
        for split in ('train', 'eval'):
            subset = [{k: r[k] for k in (
                'delta_psnr', 'delta_ssim', 'delta_alpha_mean',
                'delta_alpha_lt_0_5_frac', 'delta_rgb_std')}
                for r in _relabel(comparison, split, delta_key, ssim_key,
                                  alpha_key, frac_key, std_key)]
            view['split'][split] = _paired_stats(subset)
        for lo, hi in PROGRESS_BINS:
            label = '%g_%g' % (lo, hi)
            for split in ('train', 'eval'):
                rows_in = [r for r in comparison
                           if r['split'] == split and _in_bucket(
                               r['source_progress_sec'], lo, hi)]
                view['by_progress']['%s/%s' % (split, label)] = _paired_stats(
                    _relabel(rows_in, split, delta_key, ssim_key, alpha_key,
                             frac_key, std_key))
        paired[case] = view

    (analysis / 'paired_summary.json').write_text(
        json.dumps(paired, indent=2, sort_keys=True) + '\n')

    prog_fields = ['case', 'split', 'progress_bucket', 'n', 'psnr_delta_mean',
                   'psnr_delta_median', 'psnr_delta_p10', 'psnr_delta_p25',
                   'psnr_delta_p75', 'psnr_delta_p90', 'psnr_delta_min',
                   'psnr_delta_max', 'improved', 'degraded', 'unchanged',
                   'alpha_mean_delta_mean', 'alpha_lt_0_5_frac_delta_mean',
                   'rgb_std_delta_mean', 'new_alpha_lt_0_5_views']
    prog_rows = []
    for case in CASES:
        for key, stats in paired[case]['by_progress'].items():
            split, bucket = key.split('/', 1)
            prog_rows.append(_flatten(case, split, bucket, stats, prog_fields))
        for split, stats in paired[case]['split'].items():
            prog_rows.append(_flatten(case, split, 'all', stats, prog_fields))
    with open(analysis / 'paired_by_progress.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=prog_fields)
        writer.writeheader()
        writer.writerows(prog_rows)

    # Descriptive strata by baseline quality (not a pass line; the bands are
    # fixed before looking at deltas and only group the same paired rows).
    bands = ((0.0, 15.0), (15.0, 18.0), (18.0, 40.0))
    band_summary = {}
    for case in CASES:
        delta_key = 'delta_psnr_%s' % case
        band_summary[case] = {}
        for split in ('train', 'eval'):
            for lo, hi in bands:
                sel = [r for r in comparison
                       if r['split'] == split
                       and lo <= r['psnr_original'] < hi]
                label = '%s/%g_%g' % (split, lo, hi)
                band_summary[case][label] = dict(
                    n=len(sel),
                    psnr_delta_mean=float(np.mean(
                        [r[delta_key] for r in sel])) if sel else None,
                    psnr_delta_median=float(np.median(
                        [r[delta_key] for r in sel])) if sel else None,
                    improved=int(sum(1 for r in sel if r[delta_key] > 0)),
                    degraded=int(sum(1 for r in sel if r[delta_key] < 0)),
                )
        correlations = {}
        for split in ('train', 'eval'):
            base = [r['psnr_original'] for r in comparison if r['split'] == split]
            delta = [r[delta_key] for r in comparison if r['split'] == split]
            correlations[split] = dict(
                pearson=float(np.corrcoef(base, delta)[0, 1]),
                n=len(base))
        band_summary[case]['correlation_baseline_vs_delta'] = correlations

    # Group-level totals for quick reading (same aggregation contract as Q4).
    group_rows = []
    for case in ('original',) + CASES:
        for split in ('train', 'eval'):
            stats = summary['groups'][case][split]
            group_rows.append(dict(
                case=case, split=split, n=stats['n'],
                psnr_mean=stats['psnr_mean'], psnr_median=stats['psnr_median'],
                psnr_pooled=stats['psnr_pooled'], psnr_min=stats['psnr_min'],
                psnr_max=stats['psnr_max'], ssim_mean=stats['ssim_mean'],
                alpha_mean=stats['alpha_mean'],
                alpha_p10_mean=stats['alpha_p10_mean'],
                alpha_p50_mean=stats['alpha_p50_mean'],
                alpha_p90_mean=stats['alpha_p90_mean'],
                alpha_lt_0_5_frac_mean=stats['alpha_lt_0_5_frac_mean'],
                alpha_lt_0_5_frac_max=stats['alpha_lt_0_5_frac_max'],
                rgb_std_mean=stats['rgb_std_mean'],
                radii_positive_mean=stats['radii_positive_mean'],
            ))
    with open(analysis / 'group_summary.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(group_rows[0].keys()))
        writer.writeheader()
        writer.writerows(group_rows)

    # Fixed-mapping montages for the 15 reused GS-Q4 tags.
    for key, meta in sorted(subset_index['tags'].items()):
        panels = _load_case_panels(subset_raw, key)
        _montage(panels, subset_montage / ('%s_montage.png' % key), key, meta)

    # Q4 baseline crosscheck echo.
    crosscheck = summary.get('q4_baseline_crosscheck', {})
    out = dict(
        schema='gs-q5-analysis-summary-v1',
        generated_utc=_utc_now(),
        attempt=str(attempt),
        rows=dict(per_view=len(rows), comparison=len(comparison)),
        masks=mask_summary['groups'],
        group_summary=group_rows,
        paired=paired,
        baseline_quality_bands=band_summary,
        q4_baseline_crosscheck=crosscheck,
        model_integrity=summary.get('model_integrity'),
        checkpoint=summary.get('checkpoint'),
        montages=sorted(p.name for p in subset_montage.glob('*_montage.png')),
        gains=dict(diff=DIFF_GAIN, signed=SIGNED_GAIN),
        note='Montage mapping is fixed across all tags: RGB clamped to [0,1], '
             'absolute difference multiplied by the same gain, signed difference '
             'centred at 127.5 with the same gain. No per-image auto-contrast.',
    )
    (analysis / 'analysis_summary.json').write_text(
        json.dumps(out, indent=2, sort_keys=True) + '\n')
    print(json.dumps({case: paired[case]['split'] for case in CASES},
                     indent=2, sort_keys=True))
    print('[GS-Q5] wrote %s' % analysis)
    return 0


def _in_bucket(value, lo, hi):
    return lo <= value < hi or (hi == 140.0 and value == 140.0)


def _relabel(rows, split, delta_key, ssim_key, alpha_key, frac_key, std_key):
    """Yield dicts with generic delta names for the paired statistics helper."""
    out = []
    for row in rows:
        if row['split'] != split:
            continue
        out.append(dict(
            delta_psnr=row[delta_key],
            delta_ssim=row[ssim_key],
            delta_alpha_mean=row[alpha_key],
            delta_alpha_lt_0_5_frac=row[frac_key],
            delta_rgb_std=row[std_key],
        ))
    return out


def _flatten(case, split, bucket, stats, fields):
    row = dict(case=case, split=split, progress_bucket=bucket,
               n=stats.get('n', 0), improved=stats.get('improved', 0),
               degraded=stats.get('degraded', 0),
               unchanged=stats.get('unchanged', 0),
               new_alpha_lt_0_5_views=stats.get('new_alpha_lt_0_5_views', 0))
    for key, target in (('psnr_delta', 'psnr_delta'),
                        ('alpha_mean_delta', 'alpha_mean_delta'),
                        ('alpha_lt_0_5_frac_delta', 'alpha_lt_0_5_frac_delta'),
                        ('rgb_std_delta', 'rgb_std_delta')):
        for stat in ('mean', 'median', 'min', 'max'):
            row['%s_%s' % (target, stat)] = stats.get(key, {}).get(stat, '')
        if key == 'psnr_delta':
            for stat in ('p10', 'p25', 'p75', 'p90'):
                row['%s_%s' % (target, stat)] = stats.get(key, {}).get(stat, '')
    return {field: row.get(field, '') for field in fields}


if __name__ == '__main__':
    raise SystemExit(main())
