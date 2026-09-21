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
# T-S6-6 sub-timers: a separate line type, emitted right after [TIMING] by the
# same iteration, so it is paired positionally rather than matched by timestamp.
SUB_SEGMENTS = ['raster', 'unpack', 'lidarprep', 'mask', 'rgbloss', 'psnr', 'ssim', 'reg',
                'depthloss', 'other']
TIMING_SUB = re.compile(r'\[TIMING_SUB\]\s*(.*)')
# The lookbehind is load-bearing: without it the trailing ``of_render=97ms``
# would be read as a sub-segment named ``render``.
_SUB_FIELD = re.compile(r'(?<![a-z_])([a-z]+)=(-?[\d.]+)ms')
_SUB_PARENT = re.compile(r'(?<![a-z_])of_render=(-?[\d.]+)ms')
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
    subs = []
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
        ms = TIMING_SUB.search(body)
        if ms:
            vals = {k: float(v) for k, v in _SUB_FIELD.findall(ms.group(1))}
            # ``of_render`` is the parent segment length, not a sub-segment.
            parent = _SUB_PARENT.search(ms.group(1))
            vals = {k: v for k, v in vals.items() if k in SUB_SEGMENTS}
            if vals:
                rec = {'wall_time': ts, 'of_render': float(parent.group(1)) if parent else None,
                       **vals}
                # Residual of the closure identity sum(sub) == of_render. The
                # emitter computes ``other`` to force this to 0; a non-zero
                # residual means the line was truncated or the two sides raced.
                if rec['of_render'] is not None:
                    rec['closure_err_ms'] = sum(vals.values()) - rec['of_render']
                # The sub-line always follows its parent, so the last [TIMING]
                # entry is the one it belongs to.
                if timing:
                    timing[-1]['sub'] = rec
                subs.append(rec)
            continue
        for name, pat in EVENTS.items():
            if pat in body:
                events[name].append(ts)
    return timing, events, subs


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
    All intervals are clipped to [t1, t2] boundaries.
    """
    slow_ts = sorted(t['wall_time'] for t in timing if t['total'] >= slow)
    span = max(1e-9, t2 - t1)
    # Clip intervals to [t1, t2] boundaries
    intervals = sorted((max(t1, s - 0.5), min(t2, s + 0.5)) for s in slow_ts)
    # Remove degenerate intervals (can occur if slow_ts outside [t1, t2])
    intervals = [(a, b) for a, b in intervals if a < b]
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
        # Count events within clipped slow windows
        near = sum(1 for t in sel if any(a <= t <= b for a, b in merged))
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
    """Per-bin mean ``total`` vs per-bin event counts (T-S6-5).

    Boundary semantics (T-S6-5-R1): both timing samples and events are filtered
    to the closed window ``t1 <= t <= t2``; the bin index is
    ``min(nbins-1, int((t-t1)/bin_sec))`` with ``nbins = floor((t2-t1)/bin_sec)``,
    so the **last bin is a closed interval** and any tail shorter than one bin
    (``[t1+nbins*bin_sec, t2]``) folds into it. No sample outside ``[t1, t2]``
    contributes to either series.
    """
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


def sub_segment_stats(timing, slow):
    """Aggregate [TIMING_SUB] and attribute the render segment to sub-timers.

    Two views are produced, because a single median-of-medians does not answer
    the question the T-S6-5 report left open: the p90 iterations are where the
    frame-rate gate is actually lost, and a sub-segment can dominate there while
    being invisible in the overall median. ``share_of_render`` is a ratio of two
    medians, not a cumulative share of total time.

    Caveat on reading ``slow_only``: the slow group is defined by the frozen
    T-S6-5 rule ``total >= p90``, so it is ~10% of iterations by construction. If
    the pathological iterations are a much smaller fraction than 10% (a rare
    stall rather than a heavy tail), the slow group is mostly ordinary
    top-decile variation and its *median* shows nothing -- the signal is in its
    p90/max, contrasted against the p90/max of ``all``. When the slow fraction is
    large (>10%), the contrast inverts: p90 lands on a slow iteration and the
    fast group collapses to the note below. diag001 sits close to the boundary
    (98/822 = 11.9% slow), so both readings are worth checking there.
    """
    paired = [t for t in timing if 'sub' in t]
    if not paired:
        return None

    def agg(records):
        out = {}
        for seg in SUB_SEGMENTS:
            vals = [r[seg] for r in records if seg in r]
            if not vals:
                continue
            out[seg] = {
                'median': st.median(vals), 'p10': pct(vals, 0.10), 'p90': pct(vals, 0.90),
                'mean': sum(vals) / len(vals), 'max': max(vals),
                'share_of_render_median': (st.median(vals) / render_med) if render_med else None,
            }
        return out

    # Parent render length: prefer the [TIMING] line's own render field, which is
    # the same interval the emitter summed. ``of_render`` is that value after
    # %.0f formatting, so it is the fallback rather than the source of truth.
    parents = [t['render'] for t in paired]
    render_med = st.median(parents)
    slow_recs = [t['sub'] for t in paired if t['total'] >= slow]
    fast_recs = [t['sub'] for t in paired if t['total'] < slow]
    closure = [abs(t['sub']['closure_err_ms']) for t in paired
               if 'closure_err_ms' in t['sub']]
    # Each of the ten sub-terms is printed with %.0f, so an exact closure can
    # still show up to half a millisecond of residual per term. A residual
    # beyond this tolerance means a truncated or interleaved line, not rounding.
    tol = 0.5 * (len(SUB_SEGMENTS) + 1)

    result = {
        'n_sub_samples': len(paired),
        'n_timing_without_sub': len(timing) - len(paired),
        'all': agg([t['sub'] for t in paired]),
        'neg_other_fraction': (sum(1 for t in paired if t['sub'].get('other', 0.0) < 0)
                              / len(paired)),
        'closure_check': {
            'n': len(closure),
            'max_abs_err_ms': max(closure) if closure else None,
            'rounding_tolerance_ms': tol,
            'n_beyond_tolerance': sum(1 for c in closure if c > tol),
        },
        'parents': {s: {'median': st.median([t[s] for t in paired])} for s in SEGMENTS},
    }
    if slow_recs:
        result['slow_only'] = {'n': len(slow_recs), 'threshold_total_ms': slow, **agg(slow_recs)}
    if fast_recs:
        result['fast_only'] = {'n': len(fast_recs), **agg(fast_recs)}
    else:
        # p90 of a distribution where >10% of iterations are slow sits on a slow
        # iteration, so ``slow`` and ``fast`` are the same set and the contrast
        # carries no information. Say so instead of emitting a silent zero.
        result['fast_only'] = {'n': 0, 'note': 'p90 falls on a slow iteration; '
                                'slow/fast contrast is degenerate for this window'}
    if slow_recs and fast_recs:
        result['slow_minus_fast_median_ms'] = {
            seg: (st.median([r[seg] for r in slow_recs if seg in r]) -
                  st.median([r[seg] for r in fast_recs if seg in r]))
            for seg in SUB_SEGMENTS
            if any(seg in r for r in slow_recs) and any(seg in r for r in fast_recs)
        }
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='run_diag001')
    ap.add_argument('--window-sec', type=float, default=60.0)
    ap.add_argument('--out', default='output/s6/s6_timing_diagnosis.json')
    ap.add_argument('--log', default=None,
                    help='override the stdin log path (default: docs/stage6/s6_<run>_raw_results/train_stdout.log)')
    ap.add_argument('--t1', type=float, default=None,
                    help='override the window start (Unix epoch); needed with --log for non-E-S6 runs')
    args = ap.parse_args()

    raw = REPO / 'docs/stage6' / f's6_{args.run}_raw_results'
    log = Path(args.log) if args.log else raw / 'train_stdout.log'
    meta = json.load(open(raw / 's6_run_meta.json')) if (raw / 's6_run_meta.json').exists() else {}
    t1 = args.t1 if args.t1 is not None else meta.get('T1_epoch')
    if not log.exists() or not t1:
        raise SystemExit(f'missing {log} or T1 in {raw}')
    t2 = t1 + args.window_sec

    timing_all, events, subs_all = parse_log(log)
    timing = [t for t in timing_all if t1 <= t['wall_time'] <= t2]
    if not timing:
        raise SystemExit('no [TIMING] lines inside the window; was --verbose_slam_logs set?')
    stats = segment_stats(timing)
    slow_threshold = stats['total']['p90']
    alignment = align_events(events, timing, t1, t2, slow_threshold)
    bins = bin_correlation(events, timing, t1, t2)
    sub_stats = sub_segment_stats(timing, slow_threshold)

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
        'n_timing_sub_total': len(subs_all),
        'segment_stats_ms': stats,
        'sub_segment_stats_ms': sub_stats,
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
            'TIMING_SUB sub-timers are host-side time.time() intervals that include any '
            'CUDA synchronization forced by a .item()/quantile inside them, so they do '
            'not sum to render; "other" is a closure term and may be negative, which '
            'indicates a sync inside a sub-segment pulled GPU work forward out of a '
            'neighbouring one. Run-to-run attribution should use the slow-vs-fast '
            'delta, not the absolute sub-medians.',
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
