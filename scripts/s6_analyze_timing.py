"""[T-S6-5, plan.md §12.3] Read-only per-stage timing diagnosis of one online run.

Parses `[TIMING]` lines from `train_stdout.log` inside the pre-registered
[T1, T1+60s] window, reports median/p10/p90 and share-of-total for
wait/render/backward/densify/optstep/dynprune, and time-aligns system-behavior
events (pointcloud queue full / low-motion drop / extend / empty clear cloud)
with slow iterations. Descriptive only: no pass/fail thresholds.

Also compares the diagnostic run's FPS with the frozen T-S6-3 baseline
(run001/run002 in output/s6/s6_analysis.json) to register verbose-log overhead.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/s6_analyze_timing.py \
      --run run_diag001 --out output/s6/s6_timing_diagnosis.json
"""
import argparse
import csv
import json
import re
import statistics as st
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

LOG_LINE = re.compile(r'\[(?:WARN|INFO)\]\s*\[([\d.]+)(?:,\s*[\d.]+)?\]\s*:\s*(.*)')
TIMING = re.compile(
    r'\[TIMING\] wait=([\d.]+)ms render=([\d.]+)ms backward=([\d.]+)ms '
    r'densify=([\d.]+)ms optstep=([\d.]+)ms dynprune=([\d.]+)ms total=([\d.]+)ms')
SEGMENTS = ['wait', 'render', 'backward', 'densify', 'optstep', 'dynprune', 'total']
EVENTS = {
    'pointcloud_queue_full': 'queue full',
    'low_motion_drop': 'Drop low-motion pose',
    'pointcloud_extend': '[EXTEND]',
    'empty_clear_cloud': 'publishing empty clear cloud',
    'frame_flush': 'Flushed',
    'pointcloud_sample': 'Sampled cloud',
}


def parse_log(path):
    timing = []
    events = {k: [] for k in EVENTS}
    for line in path.read_text(errors='ignore').splitlines():
        m = LOG_LINE.search(line)
        if not m:
            continue
        ts = float(m.group(1))
        body = m.group(2)
        mt = TIMING.search(body)
        if mt:
            timing.append({'wall_time': ts,
                           **{s: float(mt.group(i + 1)) for i, s in enumerate(SEGMENTS)}})
            continue
        for name, pat in EVENTS.items():
            if pat in body:
                events[name].append(ts)
    return timing, events


def pct(values, q):
    if not values:
        return None
    s = sorted(values)
    return s[max(0, min(len(s) - 1, int(round(q * (len(s) - 1)))))]


def segment_stats(timing):
    out = {}
    for seg in SEGMENTS:
        vals = [t[seg] for t in timing]
        out[seg] = {'median': st.median(vals), 'p10': pct(vals, 0.10), 'p90': pct(vals, 0.90),
                    'mean': sum(vals) / len(vals), 'max': max(vals)}
    total_med = out['total']['median'] if out['total']['median'] else 1.0
    for seg in SEGMENTS:
        if seg != 'total':
            out[seg]['share_of_total_median'] = out[seg]['median'] / total_med
    return out


def align_events(events, timing, t1, t2, slow):
    """Event rate inside slow-iteration windows vs the overall event rate.

    Slow windows are +-0.5 s around each slow iteration; overlapping windows are
    merged so the coverage is the true union length (not n_slow * 1 s).
    """
    slow_ts = sorted(t['wall_time'] for t in timing if t['total'] >= slow)
    span = max(1e-9, t2 - t1)
    intervals = sorted((s - 0.5, s + 0.5) for s in slow_ts)
    merged = []
    for a, b in intervals:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    coverage = sum(b - a for a, b in merged)
    out = {}
    for name, ts_list in events.items():
        sel = [t for t in ts_list if t1 <= t <= t2]
        if not sel:
            out[name] = {'n_events': 0}
            continue
        near = sum(1 for t in sel if any(abs(t - s) <= 0.5 for s in slow_ts))
        rate_near = near / coverage if coverage > 0 else None
        rate_overall = len(sel) / span
        out[name] = {
            'n_events': len(sel),
            'n_near_slow': near,
            'slow_window_coverage_sec': round(coverage, 2),
            'rate_near_slow_per_sec': round(rate_near, 3) if rate_near is not None else None,
            'rate_overall_per_sec': round(rate_overall, 3),
            'enrichment': (round(rate_near / rate_overall, 3)
                           if rate_near is not None and rate_overall > 0 else None),
        }
    return out


def bin_correlation(events, timing, t1, t2, bin_sec=5.0):
    nbins = int((t2 - t1) / bin_sec)
    means = [None] * nbins
    counts = {k: [0] * nbins for k in events}
    for t in timing:
        i = min(nbins - 1, int((t['wall_time'] - t1) / bin_sec))
        means[i] = t['total'] if means[i] is None else (means[i] + t['total'])
    # recompute means properly
    sums = [0.0] * nbins
    ns = [0] * nbins
    for t in timing:
        i = min(nbins - 1, int((t['wall_time'] - t1) / bin_sec))
        sums[i] += t['total']
        ns[i] += 1
    means = [sums[i] / ns[i] if ns[i] else 0.0 for i in range(nbins)]
    for name, ts_list in events.items():
        for t in ts_list:
            if t1 <= t <= t2:
                i = min(nbins - 1, int((t - t1) / bin_sec))
                counts[name][i] += 1
    corr = {}
    valid = [i for i in range(nbins) if ns[i] >= 5]  # ignore sparse bins in the correlation
    for name, c in counts.items():
        xs = [c[i] for i in valid]
        ys = [means[i] for i in valid]
        if len(valid) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
            corr[name] = None
            continue
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        num = sum((xs[i] - mx) * (ys[i] - my) for i in range(len(xs)))
        den = (sum((xs[i] - mx) ** 2 for i in range(len(xs))) *
               sum((ys[i] - my) ** 2 for i in range(len(ys)))) ** 0.5
        corr[name] = round(num / den, 3) if den else None
    return {'bin_sec': bin_sec, 'bin_mean_total_ms': [round(x, 1) for x in means],
            'bin_n_samples': ns, 'min_bin_samples_for_corr': 5,
            'bin_event_counts': counts, 'pearson_r_total_vs_count': corr}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='run_diag001')
    ap.add_argument('--window-sec', type=float, default=60.0)
    ap.add_argument('--out', default='output/s6/s6_timing_diagnosis.json')
    args = ap.parse_args()

    raw = REPO / 'docs/stage6' / f's6_{args.run}_raw_results'
    log = raw / 'train_stdout.log'
    meta = json.load(open(raw / 's6_run_meta.json')) if (raw / 's6_run_meta.json').exists() else {}
    t1 = meta.get('T1_epoch')
    if not log.exists() or not t1:
        raise SystemExit(f'missing {log} or T1 in {raw}')
    t2 = t1 + args.window_sec

    timing_all, events = parse_log(log)
    timing = [t for t in timing_all if t1 <= t['wall_time'] <= t2]
    if not timing:
        raise SystemExit('no [TIMING] lines inside the window; was --verbose_slam_logs set?')
    stats = segment_stats(timing)
    slow_threshold = stats['total']['p90']
    alignment = align_events(events, timing, t1, t2, slow_threshold)
    bins = bin_correlation(events, timing, t1, t2)

    fps_rows = [r for r in csv.DictReader(open(raw / 'fps_log.csv'))] if (raw / 'fps_log.csv').exists() else []
    fps_win = [float(r['fps']) for r in fps_rows if t1 <= float(r['wall_time']) <= t2]
    diag_fps = st.median(fps_win) if fps_win else None

    baseline = {}
    base_path = REPO / 'output/s6/s6_analysis.json'
    if base_path.exists():
        b = json.load(open(base_path))
        for rid, d in b.get('runs', {}).items():
            if d.get('fps_window'):
                baseline[rid] = d['fps_window']['fps_median']
    iter_ms_med = None
    if fps_win:
        iter_ms = [float(r['iter_ms_mean']) for r in fps_rows
                   if t1 <= float(r['wall_time']) <= t2]
        iter_ms_med = st.median(iter_ms) if iter_ms else None

    report = {
        'run': args.run, 'window': {'T1': t1, 'T2': t2, 'sec': args.window_sec},
        'n_timing_samples': len(timing), 'n_timing_total': len(timing_all),
        'segment_stats_ms': stats,
        'slow_definition': {'total_p90_ms': slow_threshold, 'n_slow': sum(
            1 for t in timing if t['total'] >= slow_threshold)},
        'event_alignment': alignment,
        'bin_correlation': bins,
        'fps': {'diag_median': diag_fps, 'baseline': baseline,
                'iter_ms_median_from_fps_log': iter_ms_med,
                'timing_total_median_vs_iter_ms': {
                    'timing_total_ms': stats['total']['median'],
                    'iter_ms': iter_ms_med,
                    'unaccounted_ms': (iter_ms_med - stats['total']['median'])
                    if iter_ms_med else None}},
        'limitations': [
            'TIMING total covers _t0->_t3 (render..optimizer); post-step work '
            '(loss CSV/TensorBoard logging, ROS publish, network_gui) is excluded '
            'and shows up as iter_ms - timing_total.',
            '--verbose_slam_logs adds one rospy.logwarn per iteration; overhead is '
            'assessed by comparing diag FPS with the frozen run001/run002 baseline.',
        ],
    }
    out = REPO / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=1))
    print('->', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
