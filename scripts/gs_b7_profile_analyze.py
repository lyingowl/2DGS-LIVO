#!/usr/bin/env python3
"""GS-B7 B7-1 profile analysis: exclusive host ranking, p50/p95, closure.

Reads ``<profile_dir>/profile_attempts.csv`` + ``profile_summary.json`` and
writes ``profile_analysis.json`` (+ ``profile_categories.csv``).  Host/GUP are
kept separate: host columns are exclusive spans; ``raster_gpu_ms`` /
``backward_gpu_ms`` are CUDA-event times and are never added into the host
closure.  ``r4_digest_ms`` is a nested descriptive subset of the optimizer
span (R4 receipt machinery) and is reported, not double-added.
"""
import argparse
import csv
import json
from pathlib import Path

HOST = ('select_lock_ms', 'render_prep_ms', 'post_render_ms', 'loss_ms',
        'backward_host_ms', 'optimizer_ms', 'r4_ms', 'maintenance_ms',
        'tail_ms')
NESTED = ('prep_zeros_alloc_ms', 'r4_digest_ms')
GPU = ('raster_gpu_ms', 'backward_gpu_ms')


def _stats(values):
    values = sorted(float(v) for v in values)
    n = len(values)
    if not n:
        return dict(n=0, mean=None, p50=None, p95=None, max=None)
    def pct(q):
        k = (n - 1) * q
        lo, hi = int(k), min(int(k) + 1, n - 1)
        return values[lo] + (values[hi] - values[lo]) * (k - lo)
    return dict(n=n, mean=sum(values) / n, p50=pct(0.5), p95=pct(0.95),
                max=values[-1])


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--profile-dir', required=True)
    parser.add_argument('--out', default='')
    args = parser.parse_args(argv)
    root = Path(args.profile_dir)
    with open(root / 'profile_attempts.csv', newline='') as stream:
        rows = list(csv.DictReader(stream))
    summary = json.loads((root / 'profile_summary.json').read_text())
    rows = [{k: (float(v) if v not in ('', None) and k.endswith('_ms') else v)
             for k, v in row.items()} for row in rows]

    categories = {}
    for name in HOST:
        categories[name.replace('_ms', '')] = _stats(
            [row[name] for row in rows if row.get(name) not in ('', None)])
    nested = {}
    for name in NESTED:
        nested[name.replace('_ms', '')] = _stats(
            [row[name] for row in rows if row.get(name) not in ('', None)])
    gpu = {}
    for name in GPU:
        gpu[name.replace('_ms', '')] = _stats(
            [row[name] for row in rows
             if row.get(name) not in ('', None) and float(row[name]) >= 0])

    cycle = _stats([row['cycle_ms'] for row in rows])
    # Exclusive ranking: attribute the R4 receipt digest (nested inside the
    # optimizer span) to the R4 category, so the top-N list matches the plan's
    # host categories without double counting.
    digest_mean = nested['r4_digest']['mean'] or 0.0
    ranking = []
    for name, stats in categories.items():
        exclusive_mean = stats['mean'] or 0.0
        if name == 'optimizer':
            exclusive_mean -= digest_mean
        ranking.append(dict(category=name, exclusive_mean_ms=exclusive_mean,
                            host_p50_ms=stats['p50'], host_p95_ms=stats['p95']))
    ranking.sort(key=lambda item: item['exclusive_mean_ms'], reverse=True)
    for item in ranking:
        if item['category'] == 'r4':
            item['exclusive_mean_ms'] += digest_mean
            item['includes_nested_r4_digest_ms'] = digest_mean
    ranking.sort(key=lambda item: item['exclusive_mean_ms'], reverse=True)

    optimized = [row for row in rows if str(row.get('optimized')) in ('True', '1')]
    valid = [row for row in rows if str(row.get('valid_completion')) in ('True', '1')]
    pay = dict(
        schema='gs-b7-profile-analysis-v1',
        profile_dir=str(root),
        summary=summary,
        attempts=len(rows),
        optimized_attempts=len(optimized),
        valid_completions=len(valid),
        cycle=cycle,
        host_categories=categories,
        nested=nested,
        gpu=gpu,
        ranking=ranking,
        top2=[item['category'] for item in ranking[:2]],
        closure_mean_ms=cycle['mean'],
        host_sum_mean_ms=sum(item['exclusive_mean_ms'] for item in ranking),
        closure_residual_mean_ms=(cycle['mean'] or 0.0) - sum(
            item['exclusive_mean_ms'] for item in ranking),
        notes=[
            'host categories are exclusive time.monotonic spans',
            'raster_gpu/backward_gpu are CUDA-event times read once at finalize; not added to host closure',
            'r4_digest is nested inside the optimizer span and attributed to R4 in the ranking',
            'ranking is by exclusive host mean over recorded attempts',
        ])
    out = Path(args.out) if args.out else root / 'profile_analysis.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(pay, indent=2, sort_keys=True) + '\n')
    with open(root / 'profile_categories.csv', 'w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['category', 'n', 'mean_ms', 'p50_ms', 'p95_ms',
                         'max_ms', 'exclusive_mean_ms'])
        for item in ranking:
            stats = categories[item['category']]
            writer.writerow([item['category'], stats['n'], stats['mean'],
                             stats['p50'], stats['p95'], stats['max'],
                             item['exclusive_mean_ms']])
    print(json.dumps({'top2': pay['top2'], 'cycle_mean_ms': cycle['mean'],
                      'closure_residual_mean_ms': pay['closure_residual_mean_ms'],
                      'out': str(out)}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
