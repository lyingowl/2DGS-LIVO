"""[T-S6-7b, plan.md §12.6; extended by E-S6-R2 O1] Read-only render/other
breakdown analysis.

Consumes the ``--enable-render-breakdown`` instrumentation in ``train_slam.py``:

* ``[TIMING_SUB]`` lines gain the nested sub-timers ``sched`` / ``gtprep`` /
  ``voxupdate`` / ``convjson`` / ``raster_gpu`` plus a ``sync=N`` counter.
  ``voxupdate`` is nested inside ``mask`` and ``raster_gpu`` inside ``raster``,
  so the emitter's closure term ``other`` excludes them
  (``_SUB_NON_ADDITIVE``).
* E-S6-R2 O1 adds ``lock_wait`` (gaussians_lock acquire wait) and ``postgt``
  (gtprep-end → lidarprep-start) as additive timers, and ``dynlock_wait``
  (dynamic voxel lock acquire wait) as a nested timer.
* ``loss_log.csv`` gains the matching ``sub_*_sec`` columns and
  ``sub_sync_count`` (verbose-gated; written every ``--loss_log_interval``).

The report is descriptive only: no pass/fail thresholds, no H6 re-judgement.
When the run has no breakdown fields the script still emits the legacy
``_SUB_SEGMENTS`` view and flags ``breakdown_available: false``.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/s6_analyze_render_breakdown.py \
      --run rb_diag001 --out output/s6/s6_render_breakdown.json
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
from s6_analyze_timing import LOG_LINE, TIMING, pct, parse_log, align_events  # noqa: E402

BASE_SUB = ['raster', 'unpack', 'lidarprep', 'mask', 'rgbloss', 'psnr', 'ssim', 'reg',
            'depthloss']
# E-S6-R2 O1 adds lock_wait / postgt (additive) and dynlock_wait (nested).
BREAKDOWN_SUB = ['sched', 'gtprep', 'lock_wait', 'postgt', 'voxupdate', 'convjson',
                 'raster_gpu', 'dynlock_wait']
# Nested timers: their span is already owned by a coarser base sub-timer, so
# they are excluded from the closure identity sum(sub) + other == of_render.
NON_ADDITIVE = {'raster_gpu', 'voxupdate', 'dynlock_wait'}
SUB_FIELD = re.compile(r'(?<![a-z_])([a-z_]+)=(-?[\d.]+)ms')
SUB_PARENT = re.compile(r'(?<![a-z_])of_render=(-?[\d.]+)ms')
SUB_SYNC = re.compile(r'(?<![a-z_])sync=(\d+)')
# E-S6-R2 Task-O2a per-thread lock accounting (cumulative counters).
LOCK_PROFILE = re.compile(
    r'\[LOCK_PROFILE\]\s*train_hold_ms=(-?[\d.]+)\s+train_hold_n=(\d+)\s+'
    r'ingest_wait_ms=(-?[\d.]+)\s+ingest_wait_n=(\d+)\s+'
    r'ingest_hold_ms=(-?[\d.]+)\s+ingest_hold_n=(\d+)\s+'
    r'extend_ms=(-?[\d.]+)\s+extend_n=(\d+)\s+extend_noop_n=(\d+)\s+'
    r'extend_copy_dedup_ms=(-?[\d.]+)\s+extend_commit_ms=(-?[\d.]+)')
LOCK_PROFILE_FIELDS = ['train_hold_ms', 'train_hold_n', 'ingest_wait_ms', 'ingest_wait_n',
                       'ingest_hold_ms', 'ingest_hold_n', 'extend_ms', 'extend_n',
                       'extend_noop_n', 'extend_copy_dedup_ms', 'extend_commit_ms']
# E-S6-R2 O2b optional tail (absent in O2a-era logs; matched individually so
# the base regex still parses old lines).
LOCK_PROFILE_EXT_FIELDS = ['extend_copy_ms', 'extend_dedup_ms', 'recheck_n']
_LOCK_PROFILE_EXT_RE = {name: re.compile(r'(?<![a-z_])%s=(-?[\d.]+)' % re.escape(name))
                        for name in LOCK_PROFILE_EXT_FIELDS}


def locate(run_id):
    raw = REPO / 'docs/stage6' / f's6_{run_id}_raw_results'
    model = REPO / 'output/s6' / run_id
    log = raw / 'train_stdout.log'
    if not log.exists():
        log = model / 'train_stdout.log'
    return raw, model, log


def parse_paired(log_path):
    """Pair each [TIMING] row with the [TIMING_SUB] row that follows it."""
    timing = []
    subs = []
    for line in log_path.read_text(errors='ignore').splitlines():
        m = LOG_LINE.search(line)
        if not m:
            continue
        ts = float(m.group(1))
        body = m.group(2)
        mt = TIMING.search(body)
        if mt:
            timing.append({'wall_time': ts,
                           'render': float(mt.group(2)), 'total': float(mt.group(7))})
            continue
        ms = re.search(r'\[TIMING_SUB\]\s*(.*)', body)
        if not ms:
            continue
        payload = ms.group(1)
        vals = {k: float(v) for k, v in SUB_FIELD.findall(payload)
                if k != 'of_render'}
        parent = SUB_PARENT.search(payload)
        sync = SUB_SYNC.search(payload)
        rec = {'wall_time': ts, 'sub': vals,
               'of_render': float(parent.group(1)) if parent else None,
               'sync_count': int(sync.group(1)) if sync else None}
        if timing:
            timing[-1]['sub'] = rec
        subs.append(rec)
    return timing, subs


def parse_lock_profile(log_path):
    rows = []
    last_lock_wait = None
    for line in log_path.read_text(errors='ignore').splitlines():
        m = LOG_LINE.search(line)
        if not m:
            continue
        body = m.group(2)
        ms = re.search(r'\[TIMING_SUB\]\s*(.*)', body)
        if ms:
            d = {k: float(v) for k, v in SUB_FIELD.findall(ms.group(1))}
            last_lock_wait = d.get('lock_wait')
            continue
        ml = LOCK_PROFILE.search(body)
        if not ml:
            continue
        rec = {'wall_time': float(m.group(1)), 'paired_lock_wait_ms': last_lock_wait}
        for i, name in enumerate(LOCK_PROFILE_FIELDS):
            rec[name] = float(ml.group(i + 1))
        for name, rx in _LOCK_PROFILE_EXT_RE.items():
            mx = rx.search(body)
            rec[name] = float(mx.group(1)) if mx else None
        rows.append(rec)
    return rows


def gap_closure_per_iteration(lock_rows, t1, t2, tolerance_ms=2.0):
    """§BG constraint 1: per-iteration closure of ``ingest_hold`` vs ``lock_wait``.

    Consecutive ``[LOCK_PROFILE]`` samples differ by exactly one training period
    (one sample per non-skipped iteration, paired with its own ``[TIMING_SUB]``
    ``lock_wait``). For each pair:

      excess_i   = Δingest_hold_i − lock_wait_i
      nonlock_i  = period_i − Δtrain_hold_i − lock_wait_i

    The ingest thread can only hold the lock while the training thread is not
    blocked on the acquire, so the expected relation is ``excess_i <=
    nonlock_i`` (up to sampling/rounding tolerance). The fraction satisfying it
    is the quantitative explanation of the window-level 4.4 s difference.
    """
    rows = [r for r in lock_rows
            if t1 <= r['wall_time'] <= t2 and r.get('paired_lock_wait_ms') is not None]
    if len(rows) < 2:
        return None
    pairs = []
    for prev, cur in zip(rows, rows[1:]):
        period = (cur['wall_time'] - prev['wall_time']) * 1000.0
        d_ing = cur['ingest_hold_ms'] - prev['ingest_hold_ms']
        d_tr = cur['train_hold_ms'] - prev['train_hold_ms']
        d_ev = cur['ingest_hold_n'] - prev['ingest_hold_n']
        lw = cur['paired_lock_wait_ms']
        pairs.append({'period_ms': period, 'd_ingest_hold_ms': d_ing,
                      'd_train_hold_ms': d_tr, 'lock_wait_ms': lw,
                      'd_ingest_events': d_ev,
                      'train_nonlock_ms': period - d_tr - lw,
                      'excess_ms': d_ing - lw})
    excess = [p['excess_ms'] for p in pairs]
    nonlock = [p['train_nonlock_ms'] for p in pairs]
    ok = sum(1 for p in pairs if p['excess_ms'] <= p['train_nonlock_ms'] + tolerance_ms)
    total_excess = sum(excess)
    total_nonlock = sum(nonlock)
    positive = [max(0.0, e - n) for e, n in zip(excess, nonlock)]
    negative = [max(0.0, n - e) for e, n in zip(excess, nonlock)]
    n_neg = sum(1 for n in nonlock if n < 0)
    # Fairer uncovered mass: only count per-iteration budget overruns on pairs
    # whose same-iteration non-lock budget is itself non-negative. Pairs with a
    # negative budget are sampling-boundary artifacts (the cumulative deltas
    # across a sample interval can exceed the wall period) and are reported
    # separately instead of being folded into an unbounded "unexplained" term.
    uncovered_valid = sum(p for p, n in zip(positive, nonlock) if n >= 0)
    ev = [p['d_ingest_events'] for p in pairs]
    return {
        'n_pairs': len(pairs), 'tolerance_ms': tolerance_ms,
        'mean_period_ms': sum(p['period_ms'] for p in pairs) / len(pairs),
        'mean_delta_ingest_hold_ms': sum(p['d_ingest_hold_ms'] for p in pairs) / len(pairs),
        'mean_excess_ms': sum(excess) / len(excess),
        'mean_train_nonlock_ms': sum(nonlock) / len(nonlock),
        'mean_lock_wait_ms': sum(p['lock_wait_ms'] for p in pairs) / len(pairs),
        'mean_delta_train_hold_ms': sum(p['d_train_hold_ms'] for p in pairs) / len(pairs),
        'excess_ms': stats(excess), 'train_nonlock_ms': stats(nonlock),
        'fraction_excess_le_nonlock_tol': ok / len(pairs),
        # §BH: uncovered-mass metrics, not just the +2ms coverage fraction.
        'coverage_by_tolerance': {
            'tol_0ms': sum(1 for e, n in zip(excess, nonlock) if e <= n) / len(pairs),
            'tol_1ms': sum(1 for e, n in zip(excess, nonlock) if e <= n + 1.0) / len(pairs),
            'tol_2ms': sum(1 for e, n in zip(excess, nonlock) if e <= n + 2.0) / len(pairs),
            'tol_5ms': sum(1 for e, n in zip(excess, nonlock) if e <= n + 5.0) / len(pairs),
        },
        'aggregate_excess_ms': total_excess,
        'aggregate_nonlock_ms': total_nonlock,
        'aggregate_covered': total_excess <= total_nonlock,
        'fraction_nonlock_negative': n_neg / len(pairs),
        'positive_part_ms': sum(positive),
        'negative_part_ms': sum(negative),
        'uncovered_excess_in_valid_pairs_ms': uncovered_valid,
        'uncovered_over_total_excess': (uncovered_valid / total_excess
                                        if total_excess > 0 else None),
        'mean_ingest_events_per_interval': sum(ev) / len(ev),
        'fraction_intervals_multi_ingest': sum(1 for v in ev if v > 1) / len(ev),
    }


EXTEND_LINE = re.compile(r'\[EXTEND\]\s*([\d.]+)ms\s+added=(\d+)\s+total=(\d+)')
PC_STATS_LINE = re.compile(
    r'\[PC_STATS\]\s*dq=(\d+)\s+saved=(\d+)\s+rec_err=(\d+)\s+tiny=(\d+)\s+'
    r'samp_empty=(\d+)\s+ext_off=(\d+)\s+loss_skip=(\d+)\s+proc=(\d+)')
PC_STATS_FIELDS = ['dq', 'saved', 'rec_err', 'tiny', 'samp_empty', 'ext_off',
                   'loss_skip', 'proc']
DENSIFY_LINE = re.compile(r'\[densify\]')
PRUNE_LINE = re.compile(r'\[dynamic_voxels\] pruned=(\d+)')
_INTAKE_EVENTS = {
    'queue_full': 'queue full',
    'low_motion_drop': 'Drop low-motion pose',
    'empty_clear_cloud': 'publishing empty clear cloud',
    'extend_disabled': 'Online extend disabled',
    'loss_gate_skip': 'Skipping extend',
    'sampled_empty': 'All points dropped after sampling',
    'merge': '[merge]',
}


def provider_intake_stats(log_path, t1, t2):
    """§BH workload-equivalence counters for the same fixed window.

    Reliable quantities: ``[EXTEND]`` count/added (unthrottled) and the
    cumulative ``[PC_STATS]`` heartbeat deltas (dequeued/processed/dropped).
    Log-throttled event strings (queue full, low-motion, loss gate) are counted
    as logged and compared arm-to-arm only at the same throttle.
    """
    out = {'n_extends': 0, 'sum_added': 0, 'max_total': 0,
           'n_densify_logs': 0, 'n_prune_calls': 0, 'pruned_points': 0,
           'events': {k: 0 for k in _INTAKE_EVENTS}}
    base_stats = None
    end_stats = None
    for line in log_path.read_text(errors='ignore').splitlines():
        m = LOG_LINE.search(line)
        if not m:
            continue
        ts = float(m.group(1))
        body = m.group(2)
        mp = PC_STATS_LINE.search(body)
        if mp:
            rec = {k: int(mp.group(i + 1)) for i, k in enumerate(PC_STATS_FIELDS)}
            if ts <= t1:
                base_stats = rec
            elif ts <= t2:
                end_stats = rec
            continue
        if not (t1 <= ts <= t2):
            continue
        me = EXTEND_LINE.search(body)
        if me:
            out['n_extends'] += 1
            out['sum_added'] += int(me.group(2))
            out['max_total'] = max(out['max_total'], int(me.group(3)))
            continue
        if DENSIFY_LINE.search(body):
            out['n_densify_logs'] += 1
        mpr = PRUNE_LINE.search(body)
        if mpr:
            out['n_prune_calls'] += 1
            out['pruned_points'] += int(mpr.group(1))
        for name, pat in _INTAKE_EVENTS.items():
            if pat in body:
                out['events'][name] += 1
    out['pc_stats'] = None
    if base_stats is not None and end_stats is not None:
        out['pc_stats'] = {k: end_stats[k] - base_stats[k] for k in PC_STATS_FIELDS}
    out['accepted_per_extend'] = (out['sum_added'] / out['n_extends']
                                  if out['n_extends'] else None)
    return out


def lock_profile_window(rows, t1, t2, sum_lock_wait_ms=None, n_lock_wait=None):
    """Window deltas of the cumulative counters + §BF holder-conservation checks.

    ``sum_lock_wait_ms`` is the sum of the per-iteration ``lock_wait`` samples in
    the same window (from [TIMING_SUB]); the ingest hold delta should explain it
    if the PointCloudProvider thread is the holder.
    """
    if not rows or t1 is None:
        return None
    in_win = [r for r in rows if t1 <= r['wall_time'] <= t2]
    before = [r for r in rows if r['wall_time'] <= t1]
    if not in_win:
        return {'n_samples': len(rows), 'n_window_samples': 0}
    base = before[-1] if before else in_win[0]
    end = in_win[-1]
    elapsed = end['wall_time'] - base['wall_time']
    delta = {}
    for k in LOCK_PROFILE_FIELDS + LOCK_PROFILE_EXT_FIELDS:
        if base.get(k) is not None and end.get(k) is not None:
            delta[k] = end[k] - base[k]
    out = {'n_samples': len(rows), 'n_window_samples': len(in_win),
           'baseline_wall_time': base['wall_time'], 'end_wall_time': end['wall_time'],
           'elapsed_sec': elapsed, 'delta': delta}
    if elapsed > 0:
        out['ingest_hold_busy_fraction'] = (delta['ingest_hold_ms'] / (elapsed * 1000.0))
    if sum_lock_wait_ms is not None:
        ingest_hold = delta['ingest_hold_ms']
        out['sum_lock_wait_ms'] = sum_lock_wait_ms
        out['n_lock_wait_samples'] = n_lock_wait
        out['ingest_hold_minus_lock_wait_ms'] = ingest_hold - sum_lock_wait_ms
        out['ingest_hold_over_lock_wait'] = (ingest_hold / sum_lock_wait_ms
                                             if sum_lock_wait_ms > 0 else None)
        train_hold = delta['train_hold_ms']
        out['ingest_wait_over_train_hold'] = (delta['ingest_wait_ms'] / train_hold
                                              if train_hold > 0 else None)
        out['extend_over_ingest_hold'] = (delta['extend_ms'] / ingest_hold
                                          if ingest_hold > 0 else None)
        out['copy_dedup_plus_commit_over_extend'] = (
            (delta['extend_copy_dedup_ms'] + delta['extend_commit_ms']) / delta['extend_ms']
            if delta['extend_ms'] > 0 else None)
        out['commit_over_extend'] = (delta['extend_commit_ms'] / delta['extend_ms']
                                     if delta['extend_ms'] > 0 else None)
        if delta.get('extend_copy_ms') is not None and delta['extend_ms'] > 0:
            out['copy_plus_dedup_subsplit'] = {
                'copy_ms': delta['extend_copy_ms'],
                'dedup_ms': delta.get('extend_dedup_ms'),
                'recheck_n': delta.get('recheck_n'),
                'copy_over_extend': delta['extend_copy_ms'] / delta['extend_ms'],
                'dedup_over_extend': (delta['extend_dedup_ms'] / delta['extend_ms']
                                      if delta.get('extend_dedup_ms') is not None else None),
            }
    return out


def stats(values):
    if not values:
        return None
    return {'n': len(values), 'median': st.median(values), 'p10': pct(values, 0.10),
            'p90': pct(values, 0.90), 'mean': sum(values) / len(values),
            'min': min(values), 'max': max(values)}


def sub_stats(subs, render_med):
    out = {}
    keys = sorted({k for s in subs for k in s['sub']})
    for k in keys:
        vals = [s['sub'][k] for s in subs if k in s['sub']]
        rec = stats(vals)
        rec['share_of_render_median'] = (rec['median'] / render_med) if render_med else None
        rec['nested_non_additive'] = k in NON_ADDITIVE
        out[k] = rec
    return out


def closure_stats(subs):
    """Emitted ``other`` closure term plus the residual of the accounting identity.

    ``other`` itself is a sub-segment value on the line, not part of the additive
    sum; nested timers (``_SUB_NON_ADDITIVE``) are already inside a base timer.
    """
    others = []
    residuals = []
    for s in subs:
        if s['of_render'] is None:
            continue
        additive = sum(v for k, v in s['sub'].items()
                       if k not in NON_ADDITIVE and k != 'other')
        emitted = s['sub'].get('other')
        others.append(emitted if emitted is not None else s['of_render'] - additive)
        residuals.append(s['of_render'] - (additive + (emitted or 0.0)))
    if not others:
        return None
    rec = stats(others)
    rec['n_negative'] = sum(1 for v in others if v < 0)
    rec['n_positive'] = sum(1 for v in others if v > 0)
    rec['closure_residual_ms'] = stats(residuals)
    return rec


def slow_group(subs, timing, quantile=0.90):
    totals = [t['total'] for t in timing]
    if not totals:
        return None
    slow = pct(totals, quantile)
    slow_recs = [t['sub'] for t in timing if t['total'] >= slow and 'sub' in t]
    if not slow_recs:
        return None
    out = {}
    for k in sorted({k for s in slow_recs for k in s['sub']}):
        out[k] = stats([s['sub'][k] for s in slow_recs if k in s['sub']])
    return {'threshold_total_ms': slow, 'quantile': quantile,
            'n_slow': len(slow_recs), 'n_total': len(timing), 'sub': out}


def loss_log_stats(path):
    if not path.exists():
        return None
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return {'n_rows': 0}
    cols = rows[0].keys()
    breakdown_cols = ['sub_%s_sec' % k for k in BREAKDOWN_SUB]
    present = [c for c in breakdown_cols if c in cols]
    out = {'n_rows': len(rows), 'breakdown_columns_present': bool(present),
           'has_sync_count': 'sub_sync_count' in cols,
           'sub_columns': {}}
    for c in ['sub_%s_sec' % k for k in BASE_SUB] + breakdown_cols + ['sub_other_sec',
                                                                      'render_loss_sec']:
        if c not in cols:
            continue
        vals = [float(r[c]) * 1000.0 for r in rows if r.get(c) not in (None, '')]
        out['sub_columns'][c] = stats(vals)
    if 'sub_sync_count' in cols:
        vals = [int(r['sub_sync_count']) for r in rows
                if r.get('sub_sync_count') not in (None, '')]
        out['sync_count'] = stats(vals)
    if 'render_loss_sec' in cols and 'sub_other_sec' in cols:
        others = [float(r['sub_other_sec']) * 1000.0 for r in rows
                  if r.get('sub_other_sec') not in (None, '')]
        out['other_ms'] = stats(others)
    return out


def _num(value):
    m = re.search(r'-?\d+(?:\.\d+)?', str(value))
    return float(m.group(0)) if m else None


def gpu_util_stats(*paths):
    """Merge the runner's gpu_mem.csv / gpu_util.csv 1 Hz samples."""
    util_vals, mem_vals, n = [], [], 0
    for path in paths:
        if not path.exists():
            continue
        with open(path, newline='') as f:
            rows = list(csv.DictReader(f))
        n += len(rows)
        for r in rows:
            for col, val in r.items():
                cl = col.strip().lower()
                if 'utilization.gpu' in cl:
                    x = _num(val)
                    if x is not None:
                        util_vals.append(x)
                elif 'memory.used' in cl:
                    x = _num(val)
                    if x is not None:
                        mem_vals.append(x)
    if not n:
        return None
    out = {'n_samples': n}
    if util_vals:
        out['utilization_pct'] = stats(util_vals)
    if mem_vals:
        out['memory_used_mib'] = stats(mem_vals)
    return out


def fps_window_stats(path, t1, t2):
    if not path.exists() or t1 is None:
        return None
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    vals = [float(r['fps']) for r in rows
            if r.get('wall_time') not in (None, '') and t1 <= float(r['wall_time']) <= t2]
    if not vals:
        return None
    rec = stats(vals)
    rec['samples'] = vals
    return rec


def key_event_enrichment(log_path, subs, key, t1, t2, quantile=0.90):
    """Rate of system events near iterations where sub-timer ``key`` is heavy.

    Used for ``other`` (T-S6-7b) and ``lock_wait`` (E-S6-R2 O1).
    """
    vals = [s['sub'][key] for s in subs if key in s['sub']]
    if not vals:
        return None
    _, events, _ = parse_log(log_path)
    if t1 is None:
        t1 = min(s['wall_time'] for s in subs)
        t2 = max(s['wall_time'] for s in subs)
    threshold = pct(vals, quantile)
    synthetic = [{'wall_time': s['wall_time'], 'total': s['sub'][key]}
                 for s in subs if key in s['sub']]
    enrich = align_events(events, synthetic, t1, t2, threshold)
    return {'key': key, 'quantile': quantile,
            'threshold_ms': threshold,
            'n_heavy': sum(1 for v in vals if v >= threshold), 'events': enrich}


def pearson(xs, ys):
    if len(xs) < 3:
        return None
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(len(xs)))
    den = (sum((xs[i] - mx) ** 2 for i in range(len(xs))) *
           sum((ys[i] - my) ** 2 for i in range(len(ys)))) ** 0.5
    return round(num / den, 3) if den else None


def loss_log_correlations(path, key_col, pair_cols):
    """Pearson r between ``key_col`` and each of ``pair_cols`` (same-row pairing)."""
    if not path.exists():
        return None
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    out = {}
    for pair in pair_cols:
        xs, ys = [], []
        for r in rows:
            a, b = r.get(key_col), r.get(pair)
            if a in (None, '') or b in (None, ''):
                continue
            try:
                xs.append(float(a))
                ys.append(float(b))
            except ValueError:
                continue
        out[pair] = {'n': len(xs), 'pearson_r': pearson(xs, ys)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='rb_diag001',
                    help='run id under output/s6/<run> and docs/stage6/s6_<run>_raw_results')
    ap.add_argument('--window-sec', type=float, default=60.0,
                    help='analysis window length after T1 from s6_run_meta.json (<=0: all lines)')
    ap.add_argument('--out', default='output/s6/s6_render_breakdown.json')
    ap.add_argument('--compare-run', default='',
                    help='optional reference run id (e.g. iso_w1, no breakdown) analysed over '
                         'the same fixed window for FPS/other comparison')
    args = ap.parse_args()

    raw, model, log_path = locate(args.run)
    if not log_path.exists():
        raise SystemExit(f'train_stdout.log not found for run {args.run}')
    timing, subs = parse_paired(log_path)

    meta_path = raw / 's6_run_meta.json'
    meta = json.load(open(meta_path)) if meta_path.exists() else {}
    t1 = meta.get('T1_epoch')
    window = None
    if t1 is not None and args.window_sec > 0:
        t2 = t1 + args.window_sec
        window = {'t1_epoch': t1, 't2_epoch': t2, 'length_sec': args.window_sec}
        timing = [t for t in timing if t1 <= t['wall_time'] <= t2]
        subs = [s for s in subs if t1 <= s['wall_time'] <= t2]

    render_med = st.median([t['render'] for t in timing]) if timing else None
    present_breakdown = [k for k in BREAKDOWN_SUB
                         if any(k in s['sub'] for s in subs)]
    result = {
        'run_id': args.run,
        'log_path': str(log_path),
        'window': window,
        'n_timing_lines': len(timing),
        'n_timing_sub_lines': len(subs),
        'breakdown_available': bool(present_breakdown),
        'breakdown_segments_seen': present_breakdown,
        'render_segment_ms': stats([t['render'] for t in timing]),
        'sub_segments': sub_stats(subs, render_med),
        'other_ms': closure_stats(subs),
        'slow_group': slow_group(subs, timing),
        'loss_log': loss_log_stats(model / 'loss_log.csv'),
        'gpu': gpu_util_stats(raw / 'gpu_mem.csv', raw / 'gpu_util.csv'),
    }
    if window:
        result['fps'] = fps_window_stats(raw / 'fps_log.csv', window['t1_epoch'],
                                         window['t2_epoch'])
        result['other_event_enrichment'] = key_event_enrichment(
            log_path, subs, 'other', window['t1_epoch'], window['t2_epoch'])
        if any('lock_wait' in s['sub'] for s in subs):
            result['lock_wait_event_enrichment'] = key_event_enrichment(
                log_path, subs, 'lock_wait', window['t1_epoch'], window['t2_epoch'])
        if any('postgt' in s['sub'] for s in subs):
            result['postgt_event_enrichment'] = key_event_enrichment(
                log_path, subs, 'postgt', window['t1_epoch'], window['t2_epoch'])
        corr = loss_log_correlations(
            model / 'loss_log.csv', 'sub_lock_wait_sec',
            ['points', 'visible_points', 'voxel_update_hz', 'iter_total_sec'])
        if corr:
            result['lock_wait_correlations'] = corr
        lock_rows = parse_lock_profile(log_path)
        if lock_rows:
            lw_vals = [s['sub']['lock_wait'] for s in subs if 'lock_wait' in s['sub']]
            result['lock_profile'] = lock_profile_window(
                lock_rows, window['t1_epoch'], window['t2_epoch'],
                sum_lock_wait_ms=sum(lw_vals) if lw_vals else None,
                n_lock_wait=len(lw_vals) if lw_vals else None)
            result['gap_closure'] = gap_closure_per_iteration(
                lock_rows, window['t1_epoch'], window['t2_epoch'])
            result['intake'] = provider_intake_stats(
                log_path, window['t1_epoch'], window['t2_epoch'])

    if 'raster' in result['sub_segments'] and 'raster_gpu' in result['sub_segments']:
        r = [s['sub']['raster'] for s in subs if 'raster' in s['sub']]
        g = [s['sub']['raster_gpu'] for s in subs if 'raster_gpu' in s['sub']]
        pairs = [(s['sub']['raster'], s['sub']['raster_gpu']) for s in subs
                 if 'raster' in s['sub'] and 'raster_gpu' in s['sub']]
        host_overhead = [a - b for a, b in pairs]
        result['gpu_sync'] = {
            'raster_median_ms': st.median(r) if r else None,
            'raster_gpu_median_ms': st.median(g) if g else None,
            'raster_gpu_share_of_raster_median': (st.median(g) / st.median(r))
            if r and g and st.median(r) else None,
            'host_overhead_ms': stats(host_overhead),
        }
    if subs and subs[0].get('sync_count') is not None:
        result['sync_count'] = stats([s['sync_count'] for s in subs
                                      if s.get('sync_count') is not None])

    if args.compare_run:
        craw, _, clog = locate(args.compare_run)
        ctiming, csubs = parse_paired(clog)
        cmeta_path = craw / 's6_run_meta.json'
        cmeta = json.load(open(cmeta_path)) if cmeta_path.exists() else {}
        ct1 = cmeta.get('T1_epoch')
        ct2 = None
        if ct1 is not None and args.window_sec > 0:
            ct2 = ct1 + args.window_sec
            ctiming = [t for t in ctiming if ct1 <= t['wall_time'] <= ct2]
            csubs = [s for s in csubs if ct1 <= s['wall_time'] <= ct2]
        crender = st.median([t['render'] for t in ctiming]) if ctiming else None
        result['comparison'] = {
            'run_id': args.compare_run,
            'breakdown_available': any(k in s['sub'] for s in csubs for k in BREAKDOWN_SUB),
            'n_timing_sub_lines': len(csubs),
            'render_segment_ms': stats([t['render'] for t in ctiming]),
            'sub_segments': sub_stats(csubs, crender),
            'other_ms': closure_stats(csubs),
            'fps': fps_window_stats(craw / 'fps_log.csv', ct1, ct2) if ct1 else None,
        }

    out_path = REPO / args.out if not Path(args.out).is_absolute() else Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(result, f, indent=2, sort_keys=True)

    print(f'run={args.run} breakdown_available={result["breakdown_available"]} '
          f'n_timing={len(timing)} n_sub={len(subs)}')
    if result['render_segment_ms']:
        rs = result['render_segment_ms']
        print(f'render segment ms: median={rs["median"]:.1f} p90={rs["p90"]:.1f}')
    for k, v in result['sub_segments'].items():
        tag = ' [nested]' if v.get('nested_non_additive') else ''
        share = f' share={v["share_of_render_median"]:.1%}' if v.get('share_of_render_median') \
            else ''
        print(f'  sub.{k:<12} median={v["median"]:.1f}ms p90={v["p90"]:.1f}ms{share}{tag}')
    if result['other_ms']:
        o = result['other_ms']
        print(f'  other        median={o["median"]:.1f}ms p90={o["p90"]:.1f}ms '
              f'min={o["min"]:.1f} n_neg={o["n_negative"]}')
    if 'gpu_sync' in result:
        g = result['gpu_sync']
        print(f'  raster host={g["raster_median_ms"]:.1f}ms gpu={g["raster_gpu_median_ms"]:.1f}ms '
              f'host_overhead_median={g["host_overhead_ms"]["median"]:.1f}ms')
    if result.get('sync_count'):
        print(f'  sync_count median={result["sync_count"]["median"]} '
              f'max={result["sync_count"]["max"]}')
    if result['loss_log']:
        ll = result['loss_log']
        print(f'  loss_log rows={ll["n_rows"]} breakdown_columns={ll["breakdown_columns_present"]}')
    if result.get('fps'):
        f = result['fps']
        print(f'  fps median={f["median"]:.2f} p10={f["p10"]:.2f} p90={f["p90"]:.2f} n={f["n"]}')
    if result.get('other_event_enrichment'):
        e = result['other_event_enrichment']
        if e and e.get('events'):
            print(f'  other-heavy (>= {e["threshold_ms"]:.0f}ms, n={e["n_heavy"]}) '
                  f'event enrichment:')
            for name, v in e['events'].items():
                if v.get('n_events'):
                    print(f'    {name:<24} n={v["n_events"]:>4} '
                          f'enrichment={v.get("enrichment")}')
    for key in ('lock_wait_event_enrichment', 'postgt_event_enrichment'):
        e = result.get(key)
        if e and e.get('events'):
            print(f'  {e["key"]}-heavy (>= {e["threshold_ms"]:.0f}ms, n={e["n_heavy"]}) '
                  f'event enrichment:')
            for name, v in e['events'].items():
                if v.get('n_events'):
                    print(f'    {name:<24} n={v["n_events"]:>4} '
                          f'enrichment={v.get("enrichment")}')
    if result.get('lock_wait_correlations'):
        print('  lock_wait correlations (loss_log rows):')
        for pair, v in result['lock_wait_correlations'].items():
            print(f'    vs {pair:<18} n={v["n"]:>4} pearson_r={v["pearson_r"]}')
    gc = result.get('gap_closure')
    if gc:
        print(f'  gap closure per iter ({gc["n_pairs"]} pairs): period={gc["mean_period_ms"]:.1f}ms '
              f'd_ingest_hold={gc["mean_delta_ingest_hold_ms"]:.1f}ms '
              f'lock_wait={gc["mean_lock_wait_ms"]:.1f}ms '
              f'train_hold={gc["mean_delta_train_hold_ms"]:.1f}ms '
              f'nonlock={gc["mean_train_nonlock_ms"]:.1f}ms excess={gc["mean_excess_ms"]:.1f}ms '
              f'excess<=nonlock+tol: {gc["fraction_excess_le_nonlock_tol"]:.1%}')
        cov = gc.get('coverage_by_tolerance', {})
        print(f'    coverage tol0/1/2/5ms='
              f'{cov.get("tol_0ms", 0):.1%}/{cov.get("tol_1ms", 0):.1%}/'
              f'{cov.get("tol_2ms", 0):.1%}/{cov.get("tol_5ms", 0):.1%} '
              f'agg_excess={gc.get("aggregate_excess_ms", 0):.0f}ms '
              f'agg_nonlock={gc.get("aggregate_nonlock_ms", 0):.0f}ms '
              f'covered={gc.get("aggregate_covered")} '
              f'nonlock_neg={gc.get("fraction_nonlock_negative", 0):.1%} '
              f'uncovered_valid={gc.get("uncovered_excess_in_valid_pairs_ms", 0):.0f}ms '
              f'({(gc.get("uncovered_over_total_excess") or 0):.1%} of excess) '
              f'multi-event={gc.get("fraction_intervals_multi_ingest", 0):.1%}')
    intake = result.get('intake')
    if intake:
        ev = intake['events']
        ps = intake.get('pc_stats') or {}
        print(f'  intake: extends={intake["n_extends"]} added={intake["sum_added"]} '
              f'acc/extend={(intake["accepted_per_extend"] or 0):.1f} '
              f'pc_dq={ps.get("dq")} pc_proc={ps.get("proc")} '
              f'pc_samp_empty={ps.get("samp_empty")} pc_loss_skip={ps.get("loss_skip")} '
              f'pc_ext_off={ps.get("ext_off")}')
        print(f'    events(logged): queue_full={ev["queue_full"]} low_motion={ev["low_motion_drop"]} '
              f'empty_clear={ev["empty_clear_cloud"]} loss_skip={ev["loss_gate_skip"]} '
              f'sampled_empty={ev["sampled_empty"]} merge={ev["merge"]} '
              f'densify_logs={intake["n_densify_logs"]} pruned_flagged={intake["pruned_points"]}')
    lp = result.get('lock_profile')
    if lp:
        if not lp.get('n_window_samples'):
            print(f'  lock_profile: n_samples={lp.get("n_samples")} no window samples')
        else:
            d = lp['delta']
            print(f'  lock_profile window ({lp["n_window_samples"]} samples, '
                  f'{lp["elapsed_sec"]:.1f}s): train_hold={d["train_hold_ms"]:.0f}ms/'
                  f'{int(d["train_hold_n"])} ingest_hold={d["ingest_hold_ms"]:.0f}ms/'
                  f'{int(d["ingest_hold_n"])} ingest_wait={d["ingest_wait_ms"]:.0f}ms '
                  f'extend={d["extend_ms"]:.0f}ms/{int(d["extend_n"])} '
                  f'(copy_dedup={d["extend_copy_dedup_ms"]:.0f}ms '
                  f'commit={d["extend_commit_ms"]:.0f}ms)')
            if 'ingest_hold_over_lock_wait' in lp:
                def _fmt(v, spec='.2f', suffix=''):
                    return format(v, spec) + suffix if v is not None else 'n/a'
                print(f'    sum_lock_wait={lp["sum_lock_wait_ms"]:.0f}ms '
                      f'ingest_hold/sum_lock_wait={_fmt(lp["ingest_hold_over_lock_wait"])} '
                      f'ingest_wait/train_hold={_fmt(lp["ingest_wait_over_train_hold"], ".3f")} '
                      f'extend/ingest_hold={_fmt(lp["extend_over_ingest_hold"])} '
                      f'commit/extend={_fmt(lp["commit_over_extend"])} '
                      f'ingest_hold_busy={lp["ingest_hold_busy_fraction"]:.2%}')
    if result.get('comparison'):
        c = result['comparison']
        co = c.get('other_ms') or {}
        cf = c.get('fps') or {}
        cr = c.get('render_segment_ms') or {}
        print(f'  compare {c["run_id"]}: render_median={cr.get("median")} '
              f'other_median={co.get("median")} fps_median={cf.get("median")} '
              f'breakdown={c["breakdown_available"]}')
    print(f'wrote {out_path}')


if __name__ == '__main__':
    main()
