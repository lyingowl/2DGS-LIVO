#!/usr/bin/env python3
"""T-S6-R3-Q1: aggregate prequential CSV into the three-column report.

Reads ``prequential_eval.csv`` from one or more replay runs (same mask source)
and produces, for the rows WITH a 3-class mask (``mask_found=1``):
  PSNR_static / PSNR_dynamic / PSNR_full, pixel ratios
  (n_static / n_dynamic / n_unknown / n_total) and n_frames;
plus the full-only rows (mask_found=0) for PSNR_full context.

Multiple runs (seeds) are aggregated by pooling per-frame metrics; the
seed-to-seed median PSNR difference is reported for the stop-condition check
(>10% -> descriptive only).

Usage:
  python3 scripts/s6_analyze_prequential_three_columns.py \
      --run label=path/to/prequential_eval.csv [--run ...] \
      --out report.json
"""

import argparse
import csv
import json
import math
import statistics
import sys


def median(values):
    return statistics.median(values) if values else None


def p10(values):
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    pos = 0.1 * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def load(path):
    rows = list(csv.DictReader(open(path)))
    masked, full_only = [], []
    for r in rows:
        if str(r.get('mask_found', '0')) == '1':
            masked.append(r)
        else:
            full_only.append(r)
    return masked, full_only


def agg(rows):
    def vals(key):
        out = []
        for r in rows:
            v = r.get(key, '')
            if v not in ('', None):
                out.append(float(v))
        return out
    psnr_full, psnr_static, psnr_dynamic = (vals('psnr_full'), vals('psnr_static'),
                                            vals('psnr_dynamic'))
    n_dyn = sum(int(r['n_dynamic_pixels']) for r in rows)
    n_unk = sum(int(r['n_unknown_pixels']) for r in rows)
    n_stat = sum(int(r['n_static_pixels']) for r in rows)
    n_tot = sum(int(r['n_total_pixels']) for r in rows)
    return {
        'n_frames': len(rows),
        'psnr_full': {'mean': statistics.mean(psnr_full) if psnr_full else None,
                      'median': median(psnr_full), 'p10': p10(psnr_full),
                      'min': min(psnr_full) if psnr_full else None,
                      'max': max(psnr_full) if psnr_full else None},
        'psnr_static': {'mean': statistics.mean(psnr_static) if psnr_static else None,
                        'median': median(psnr_static), 'p10': p10(psnr_static)},
        'psnr_dynamic': {'mean': statistics.mean(psnr_dynamic) if psnr_dynamic else None,
                         'median': median(psnr_dynamic), 'p10': p10(psnr_dynamic)},
        'pixel_counts': {'n_static': n_stat, 'n_dynamic': n_dyn,
                         'n_unknown': n_unk, 'n_total': n_tot},
        'pixel_ratios': {
            'static': n_stat / n_tot if n_tot else None,
            'dynamic': n_dyn / n_tot if n_tot else None,
            'unknown': n_unk / n_tot if n_tot else None,
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', action='append', required=True,
                    help='label=path/to/prequential_eval.csv')
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    runs = {}
    for spec in args.run:
        label, path = spec.split('=', 1)
        masked, full_only = load(path)
        runs[label] = {
            'csv': path,
            'masked_rows': agg(masked),
            'full_only_rows': agg(full_only) if full_only else None,
        }
    medians = [v['masked_rows']['psnr_full']['median'] for v in runs.values()
               if v['masked_rows']['psnr_full']['median'] is not None]
    seed_spread = None
    if len(medians) >= 2:
        lo, hi = min(medians), max(medians)
        seed_spread = {'min': lo, 'max': hi,
                       'relative_diff': (hi - lo) / lo if lo else None}
    report = {
        'schema': 1,
        'runs': runs,
        'seed_median_psnr_full_spread': seed_spread,
        'stop_condition_relative_diff_gt_10pct':
            (seed_spread is not None
             and seed_spread['relative_diff'] is not None
             and seed_spread['relative_diff'] > 0.10),
        'notes': [
            'three columns computed only on rows with a loaded 3-class mask',
            'unknown pixels are reported separately and never folded into static',
            'pixel ratios are pooled over all masked frames',
        ],
    }
    with open(args.out, 'w') as f:
        json.dump(report, f, indent=2, sort_keys=True)
    print(json.dumps(report, indent=2, sort_keys=True)[:4000])
    return 0


if __name__ == '__main__':
    sys.exit(main())
