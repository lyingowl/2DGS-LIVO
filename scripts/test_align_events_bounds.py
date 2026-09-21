"""[T-S6-5-R1, plan.md §12.5] Boundary tests for align_events() clipping.

The pre-fix implementation built slow windows as ``[s-0.5, s+0.5]`` without
clipping them to the analysis window ``[t1, t2]``, so coverage could exceed
``t2-t1`` and slow iterations outside the window could still contribute. This
script (a) asserts the fixed semantics on four boundary cases and (b) replays
the run_diag001 window through both implementations to record the before/after
alignment values required by plan §12.5.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/test_align_events_bounds.py
  conda run --no-capture-output -n gs_env python -B scripts/test_align_events_bounds.py \
      --run run_diag001 --out output/s6/s6_timing_alignment_before_after.json
"""
import argparse
import json
import statistics as st
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'scripts'))

from s6_analyze_timing import align_events, parse_log  # noqa: E402


def old_align_events(events, timing, t1, t2, slow):
    """Pre-fix implementation (HEAD before T-S6-5-R1), for before/after only."""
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
        out[name] = {'n_events': len(sel), 'n_near_slow': near,
                     'slow_window_coverage_sec': round(coverage, 2),
                     'rate_near_slow_per_sec': round(rate_near, 3) if rate_near is not None else None,
                     'rate_overall_per_sec': round(rate_overall, 3)}
    return out


def _mk_timing(slow_ts, t1, t2):
    timing = [{'wall_time': t, 'total': 100.0} for t in slow_ts]
    # add a fast iteration so p90-based callers are not needed here
    timing.append({'wall_time': (t1 + t2) / 2, 'total': 1.0})
    return timing


def test_boundaries():
    t1, t2 = 100.0, 160.0
    events = {'e': [t1 + 1.0, t1 + 5.2, t2 - 0.1, t2 + 0.05]}  # last one is outside

    # case 1: slow fully inside -> full +-0.5 window retained
    r = align_events(events, _mk_timing([t1 + 5.0], t1, t2), t1, t2, 50.0)
    assert abs(r['e']['slow_window_coverage_sec'] - 1.0) < 1e-9, r
    assert r['e']['n_near_slow'] == 1, r  # only t1+5.2 is within [4.5,5.5]
    assert r['e']['slow_window_coverage_sec'] <= t2 - t1, r

    # case 2: s +- 0.5 crosses T1 -> clipped to [t1, t1+0.7]
    r = align_events(events, _mk_timing([t1 + 0.2], t1, t2), t1, t2, 50.0)
    assert abs(r['e']['slow_window_coverage_sec'] - 0.7) < 1e-9, r
    assert r['e']['n_near_slow'] == 0, r  # t1+1.0 is outside the clipped [t1, t1+0.7]
    assert r['e']['slow_window_coverage_sec'] <= t2 - t1, r

    # case 3: s +- 0.5 crosses T2 -> clipped to [t2-0.7, t2]
    r = align_events(events, _mk_timing([t2 - 0.2], t1, t2), t1, t2, 50.0)
    assert abs(r['e']['slow_window_coverage_sec'] - 0.7) < 1e-9, r
    assert r['e']['n_near_slow'] == 1, r  # t2-0.1 is inside, t2+0.05 is filtered out
    assert r['e']['slow_window_coverage_sec'] <= t2 - t1, r

    # case 4: slow fully outside [t1, t2] -> dropped, no coverage, no near
    r = align_events(events, _mk_timing([t2 + 5.0], t1, t2), t1, t2, 50.0)
    assert r['e']['slow_window_coverage_sec'] == 0.0, r
    assert r['e']['n_near_slow'] == 0, r
    assert r['e']['rate_near_slow_per_sec'] is None, r
    r = align_events(events, _mk_timing([t1 - 5.0], t1, t2), t1, t2, 50.0)
    assert r['e']['slow_window_coverage_sec'] == 0.0, r
    assert r['e']['n_near_slow'] == 0, r

    # overlapping clipped windows merge (two slows 0.4 s apart, one near T1)
    r = align_events(events, _mk_timing([t1 + 0.1, t1 + 0.5], t1, t2), t1, t2, 50.0)
    assert abs(r['e']['slow_window_coverage_sec'] - 1.0) < 1e-9, r  # [t1, t1+1.0]
    assert r['e']['slow_window_coverage_sec'] <= t2 - t1, r

    # demonstrate the pre-fix defect the tests guard against: an out-of-window
    # slow iteration still contributed coverage (and could exceed the window)
    old = old_align_events(events, _mk_timing([t2 + 5.0], t1, t2), t1, t2, 50.0)
    assert old['e']['slow_window_coverage_sec'] == 1.0, old
    many = _mk_timing([t2 + 5.0 + 2.0 * i for i in range(80)], t1, t2)
    old_many = old_align_events(events, many, t1, t2, 50.0)
    assert old_many['e']['slow_window_coverage_sec'] > t2 - t1, old_many
    new_many = align_events(events, many, t1, t2, 50.0)
    assert new_many['e']['slow_window_coverage_sec'] == 0.0, new_many
    print('[test_align] 4 boundary cases + merge PASS (old impl would report '
          f'coverage={old_many["e"]["slow_window_coverage_sec"]}s > window {t2-t1}s)')


def before_after(run_id, out_path):
    raw = REPO / 'docs/stage6' / f's6_{run_id}_raw_results'
    meta = json.load(open(raw / 's6_run_meta.json'))
    t1 = meta['T1_epoch']
    t2 = t1 + 60.0
    timing_all, events, _ = parse_log(raw / 'train_stdout.log')
    timing = [t for t in timing_all if t1 <= t['wall_time'] <= t2]
    totals = sorted(t['total'] for t in timing)
    slow = totals[max(0, int(round(0.9 * (len(totals) - 1))))]  # p90, same as main()
    new = align_events(events, timing, t1, t2, slow)
    old = old_align_events(events, timing, t1, t2, slow)
    rows = {}
    for name in events:
        rows[name] = {
            'coverage_old_sec': old[name].get('slow_window_coverage_sec'),
            'coverage_new_sec': new[name].get('slow_window_coverage_sec'),
            'near_old': old[name].get('n_near_slow'),
            'near_new': new[name].get('n_near_slow'),
            'rate_near_old': old[name].get('rate_near_slow_per_sec'),
            'rate_near_new': new[name].get('rate_near_slow_per_sec'),
        }
    result = {'run': run_id, 't1': t1, 't2': t2, 'slow_threshold_ms': slow,
              'window_sec': t2 - t1, 'rows': rows}
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=1))
    return result


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='')
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    test_boundaries()
    if args.run:
        before_after(args.run, args.out)
    print('[test_align] ALL PASS')
