"""[E-S6-R2 Task-O3, plan.md §12.7.6] Read-only analysis of ``[TIMING_DETAIL]``.

Consumes the ``--enable_timing_detail`` instrumentation (requires
``--enable_render_breakdown``) and reports, over the frozen ``[T1, T1+60s]``
window:

* median/p90/p99/max for ``raster_gpu_event`` (CUDA event around the
  rasterizer), ``backward_gpu_event``, ``optimizer_host`` and
  ``render_cpu_wall``, plus the CPU-GPU sync overhead
  ``render_cpu_wall - raster_gpu_event``;
* slow-step binning (``raster_gpu_event >= p90``) against ``gaussian_count``,
  ``visible_count``, ``extend_epoch`` changes and ``gpu_mem_allocated_mb``;
* Pearson correlations (and the epoch-change point-biserial) to decide whether
  the raster tail is representation-driven, structure-driven, memory-driven or
  none of them (<0.3 -> deeper profiler / stream/GIL investigation);
* instrumentation-overhead comparison against a same-arm no-detail run.

Descriptive only: no pass/fail thresholds, no H6 re-judgement.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/s6_analyze_timing_detail.py \
      --run rb_diag005 --compare-run phase3_r1 --out output/s6/s6_timing_detail.json
"""
import argparse
import csv
import json
import re
import statistics as st
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'scripts'))
from s6_analyze_timing import LOG_LINE, pct  # noqa: E402

DETAIL = re.compile(
    r'\[TIMING_DETAIL\] iter=(\d+) raster_gpu_event=(-?[\d.]+) '
    r'backward_gpu_event=(-?[\d.]+) optimizer_host=(-?[\d.]+) '
    r'render_cpu_wall=(-?[\d.]+) gaussian_count=(\d+) visible_count=(\d+) '
    r'extend_epoch=(\d+) gpu_mem_allocated_mb=(-?[\d.]+)')
FIELDS = ['iteration', 'raster_gpu_event', 'backward_gpu_event', 'optimizer_host',
          'render_cpu_wall', 'gaussian_count', 'visible_count', 'extend_epoch',
          'gpu_mem_allocated_mb']
CORR_KEYS = ['gaussian_count', 'visible_count', 'gpu_mem_allocated_mb']


def locate(run_id):
    raw = REPO / 'docs/stage6' / f's6_{run_id}_raw_results'
    model = REPO / 'output/s6' / run_id
    log = raw / 'train_stdout.log'
    if not log.exists():
        log = model / 'train_stdout.log'
    return raw, model, log


def parse_detail(log_path):
    rows = []
    for line in log_path.read_text(errors='ignore').splitlines():
        m = LOG_LINE.search(line)
        if not m:
            continue
        md = DETAIL.search(m.group(2))
        if not md:
            continue
        rec = {'wall_time': float(m.group(1))}
        for i, name in enumerate(FIELDS):
            rec[name] = float(md.group(i + 1)) if name != 'iteration' else int(md.group(i + 1))
        rec['iteration'] = int(md.group(1))
        rows.append(rec)
    return rows


def stats(values):
    if not values:
        return None
    return {'n': len(values), 'median': st.median(values), 'p10': pct(values, 0.10),
            'p90': pct(values, 0.90), 'p99': pct(values, 0.99),
            'mean': sum(values) / len(values), 'min': min(values), 'max': max(values)}


def pearson(xs, ys):
    if len(xs) < 3:
        return None
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(len(xs)))
    den = (sum((xs[i] - mx) ** 2 for i in range(len(xs))) *
           sum((ys[i] - my) ** 2 for i in range(len(ys)))) ** 0.5
    return round(num / den, 3) if den else None


def fps_window(path, t1, t2):
    if not path.exists() or t1 is None:
        return None
    rows = list(csv.DictReader(open(path)))
    sel = [r for r in rows
           if r.get('wall_time') not in (None, '') and t1 <= float(r['wall_time']) <= t2]
    vals = [float(r['fps']) for r in sel]
    ims = [float(r['iter_ms_mean']) for r in sel if float(r['iter_ms_mean']) > 0]
    if not vals:
        return None
    return {'fps_median': st.median(vals), 'fps_samples': vals,
            'iter_ms_mean_median': st.median(ims) if ims else None}


def wall_clock(model, meta):
    loss_path = model / 'loss_log.csv'
    if not loss_path.exists():
        return None
    rows = list(csv.DictReader(open(loss_path)))
    if not rows:
        return None
    last = int(rows[-1]['iteration'])
    t1 = meta.get('T1_epoch')
    end = meta.get('end_epoch')
    wall = (end - t1) if (t1 is not None and end is not None) else None
    return {'completed_iterations': last,
            'wall_sec': round(wall, 1) if wall else None,
            'throughput_per_sec': round(last / wall, 2) if wall else None}


def analyze(run_id, window_sec=60.0, event_sample_every=1):
    raw, model, log = locate(run_id)
    if not log.exists():
        raise SystemExit(f'train_stdout.log not found for {run_id}')
    meta_path = raw / 's6_run_meta.json'
    meta = json.load(open(meta_path)) if meta_path.exists() else {}
    rows = parse_detail(log)
    t1 = meta.get('T1_epoch')
    t2 = t1 + window_sec if t1 is not None else None
    win = [r for r in rows if t1 <= r['wall_time'] <= t2] if t2 else rows
    if not win:
        return {'run_id': run_id, 'n_detail_lines': len(rows), 'n_window_samples': 0}
    k = max(1, int(event_sample_every))
    # Event fields are only fresh on iterations divisible by the sample period
    # (the emitter reads CUDA events every K iterations to bound sync overhead);
    # host timers and bin dimensions are per-iteration.
    event_rows = [r for r in win if r['iteration'] % k == 0]
    out = {'run_id': run_id, 'n_detail_lines': len(rows),
           'n_window_samples': len(win), 'event_sample_every': k,
           'n_event_samples': len(event_rows),
           'window': {'t1': t1, 't2': t2, 'length_sec': window_sec}}
    raster = [r['raster_gpu_event'] for r in event_rows]
    out['timings_ms'] = {
        'raster_gpu_event': stats(raster),
        'backward_gpu_event': stats([r['backward_gpu_event'] for r in event_rows]),
        'optimizer_host': stats([r['optimizer_host'] for r in win]),
        'render_cpu_wall': stats([r['render_cpu_wall'] for r in win]),
    }
    sync = [r['render_cpu_wall'] - r['raster_gpu_event'] for r in win]
    out['cpu_gpu_sync_ms'] = stats(sync)
    # slow-step binning (raster >= p90) on the event-sampled rows
    thr = pct(raster, 0.90)
    slow = [r for r in event_rows if r['raster_gpu_event'] >= thr]
    out['raster_p90_threshold_ms'] = thr
    bins = {}
    for kk in CORR_KEYS:
        all_vals = [r[kk] for r in event_rows]
        slow_vals = [r[kk] for r in slow]
        bins[kk] = {
            'all_median': st.median(all_vals),
            'slow_median': st.median(slow_vals),
            'ratio': (st.median(slow_vals) / st.median(all_vals)
                      if st.median(all_vals) else None),
            'pearson_vs_raster': pearson(raster, all_vals),
        }
    out['slow_bins'] = bins
    # epoch change within the iteration interval (delta from previous sample)
    epoch_changed = [0]
    for a, b in zip(event_rows, event_rows[1:]):
        epoch_changed.append(1 if b['extend_epoch'] != a['extend_epoch'] else 0)
    n_changed = sum(epoch_changed)
    slow_ids = set(id(r) for r in slow)
    slow_changed = sum(1 for r, c in zip(event_rows, epoch_changed)
                       if c and id(r) in slow_ids)
    out['extend_epoch'] = {
        'n_epoch_changes': n_changed,
        'fraction_changed_all': n_changed / len(event_rows),
        'fraction_changed_slow': slow_changed / len(slow) if slow else None,
        'pearson_vs_raster': pearson(raster, [float(c) for c in epoch_changed]),
    }
    out['fps'] = fps_window(raw / 'fps_log.csv', t1, t2)
    out['throughput'] = wall_clock(model, meta)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='rb_diag005')
    ap.add_argument('--window-sec', type=float, default=60.0)
    ap.add_argument('--compare-run', default='',
                    help='same-arm no-detail run for the instrumentation-overhead check '
                         '(e.g. phase3_r1)')
    ap.add_argument('--event-sample-every', type=int, default=1,
                    help='CUDA-event sampling period used by the emitter '
                         '(rb_diag005: 1; K-sampled runs: pass K, e.g. 4)')
    ap.add_argument('--out', default='output/s6/s6_timing_detail.json')
    args = ap.parse_args()

    result = analyze(args.run, args.window_sec,
                     event_sample_every=args.event_sample_every)
    if args.compare_run:
        result['overhead_vs'] = args.compare_run
        result['reference'] = analyze_no_detail(args.compare_run, args.window_sec)

    out_path = REPO / args.out if not Path(args.out).is_absolute() else Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(result, f, indent=2, sort_keys=True)

    print(f'run={args.run} n_detail={result.get("n_detail_lines")} '
          f'n_window={result.get("n_window_samples")} '
          f'n_event_samples={result.get("n_event_samples")} '
          f'(sample_every={result.get("event_sample_every")})')
    t = result.get('timings_ms')
    if t:
        for k, v in t.items():
            print(f'  {k:<20} median={v["median"]:.2f} p90={v["p90"]:.2f} '
                  f'p99={v["p99"]:.2f} max={v["max"]:.2f} ms')
        s = result['cpu_gpu_sync_ms']
        print(f'  {"cpu_gpu_sync":<20} median={s["median"]:.2f} p90={s["p90"]:.2f} ms')
    for k, v in (result.get('slow_bins') or {}).items():
        print(f'  slow-bin {k:<18} all={v["all_median"]:.1f} slow={v["slow_median"]:.1f} '
              f'ratio={v["ratio"]:.2f} pearson={v["pearson_vs_raster"]}')
    e = result.get('extend_epoch')
    if e:
        print(f'  extend_epoch changes={e["n_epoch_changes"]} '
              f'frac_all={e["fraction_changed_all"]:.3f} '
              f'frac_slow={e["fraction_changed_slow"]} '
              f'pearson={e["pearson_vs_raster"]}')
    if result.get('fps'):
        print(f'  fps median={result["fps"]["fps_median"]:.2f} '
              f'iter_ms_mean_median={result["fps"]["iter_ms_mean_median"]:.1f}ms')
    if result.get('throughput'):
        tp = result['throughput']
        print(f'  wall={tp["wall_sec"]}s iters={tp["completed_iterations"]} '
              f'rate={tp["throughput_per_sec"]}/s')
    if result.get('reference'):
        r = result['reference']
        if r.get('fps') and result.get('fps'):
            print(f'  overhead vs {result["overhead_vs"]}: fps '
                  f'{result["fps"]["fps_median"]:.2f} vs {r["fps"]["fps_median"]:.2f} '
                  f'(d={result["fps"]["fps_median"]-r["fps"]["fps_median"]:+.2f} Hz), '
                  f'iter_ms_mean '
                  f'{result["fps"]["iter_ms_mean_median"]:.1f} vs '
                  f'{r["fps"]["iter_ms_mean_median"]:.1f} ms, wall '
                  f'{result["throughput"]["wall_sec"]} vs {r["throughput"]["wall_sec"]} s')
    print(f'wrote {out_path}')


def analyze_no_detail(run_id, window_sec=60.0):
    """Reduced analysis for a run without [TIMING_DETAIL] (overhead reference)."""
    raw, model, log = locate(run_id)
    meta_path = raw / 's6_run_meta.json'
    meta = json.load(open(meta_path)) if meta_path.exists() else {}
    t1 = meta.get('T1_epoch')
    t2 = t1 + window_sec if t1 is not None else None
    return {'run_id': run_id, 'fps': fps_window(raw / 'fps_log.csv', t1, t2),
            'throughput': wall_clock(model, meta)}


if __name__ == '__main__':
    main()
