"""[T-S6-7b, plan.md §12.6] Read-only render/other breakdown analysis.

Consumes the ``--enable-render-breakdown`` instrumentation in ``train_slam.py``:

* ``[TIMING_SUB]`` lines gain the nested sub-timers ``sched`` / ``gtprep`` /
  ``voxupdate`` / ``convjson`` / ``raster_gpu`` plus a ``sync=N`` counter.
  ``voxupdate`` is nested inside ``mask`` and ``raster_gpu`` inside ``raster``,
  so the emitter's closure term ``other`` excludes them
  (``_SUB_NON_ADDITIVE``).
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
from s6_analyze_timing import LOG_LINE, TIMING, pct  # noqa: E402

BASE_SUB = ['raster', 'unpack', 'lidarprep', 'mask', 'rgbloss', 'psnr', 'ssim', 'reg',
            'depthloss']
BREAKDOWN_SUB = ['sched', 'gtprep', 'voxupdate', 'convjson', 'raster_gpu']
# Nested timers: their span is already owned by a coarser base sub-timer, so
# they are excluded from the closure identity sum(sub) + other == of_render.
NON_ADDITIVE = {'raster_gpu', 'voxupdate'}
SUB_FIELD = re.compile(r'(?<![a-z_])([a-z_]+)=(-?[\d.]+)ms')
SUB_PARENT = re.compile(r'(?<![a-z_])of_render=(-?[\d.]+)ms')
SUB_SYNC = re.compile(r'(?<![a-z_])sync=(\d+)')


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


def gpu_util_stats(path):
    if not path.exists():
        return None
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return None
    util_col = next((c for c in rows[0] if 'util' in c.lower()), None)
    mem_col = next((c for c in rows[0] if 'memory.used' in c.lower() or 'mem_used' in c.lower()),
                   None)
    out = {'n_samples': len(rows)}
    if util_col:
        vals = [v for v in (_num(r.get(util_col)) for r in rows) if v is not None]
        out['utilization_pct'] = stats(vals)
    if mem_col:
        vals = [v for v in (_num(r.get(mem_col)) for r in rows) if v is not None]
        out['memory_used_mib'] = stats(vals)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='rb_diag001',
                    help='run id under output/s6/<run> and docs/stage6/s6_<run>_raw_results')
    ap.add_argument('--window-sec', type=float, default=60.0,
                    help='analysis window length after T1 from s6_run_meta.json (<=0: all lines)')
    ap.add_argument('--out', default='output/s6/s6_render_breakdown.json')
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
        'gpu': gpu_util_stats(raw / 'gpu_mem.csv'),
    }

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
    print(f'wrote {out_path}')


if __name__ == '__main__':
    main()
