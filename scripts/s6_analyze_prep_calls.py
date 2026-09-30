"""[E-S6-R2 Task-O4b, plan.md §12.7.6] Read-only in-prep call-level attribution.

Consumes ``s6_<run>_prep_calls.csv`` (written by ``--enable_prep_call_detail``,
gated behind ``--enable_timing_detail``; the ``[TIMING_DETAIL]`` line itself is
unchanged) over the frozen ``[T1, T1+60s]`` window and reports:

* median/p90/p99 for the five measured calls + the unassigned ``prep_gap_ms``
  and ``render_prep_wall_ms``;
* main determination A: within the tail set ``render_prep_wall >= p90``, the
  median decomposition of the six terms against the tail-set prep median
  (50% single / 70% two-term / else not-located; gap-dominant is its own
  branch by pre-registration);
* cross-check B: ``p90_i / p90(render_prep_wall)``;
* the ``prep_gap >= 0`` fraction (>=95% required by the pre-registration);
* an independent re-check of O4's ``render_prep_wall`` dominance over
  ``render_cpu_wall`` using the ``[TIMING_DETAIL]`` lines.

Descriptive only: no pass/fail thresholds, no H6 re-judgement.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/s6_analyze_prep_calls.py \
      --run rb_diag013 --out output/s6/s6_rb_diag013_prep_calls.json
"""
import argparse
import csv
import json
import statistics as st
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'scripts'))
from s6_analyze_timing_detail import (  # noqa: E402
    locate, parse_detail, pct, stats)

CALL_FIELDS = ['prep_zeros_alloc_ms', 'prep_settings_ctor_ms', 'prep_attr_base_ms',
               'prep_attr_geom_ms', 'prep_features_ms', 'prep_gap_ms']


def load_prep_csv(run_id):
    raw = REPO / 'docs/stage6' / f's6_{run_id}_raw_results'
    path = raw / f's6_{run_id}_prep_calls.csv'
    if not path.exists():
        path = REPO / 'output/s6' / run_id / 'prep_calls.csv'
    if not path.exists():
        raise SystemExit(f'prep_calls CSV not found for {run_id}')
    rows = []
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            try:
                rec = {'wall_time': float(r['wall_time']),
                       'iteration': int(r['iteration']),
                       'render_prep_wall_ms': float(r['render_prep_wall_ms'])}
                for k in CALL_FIELDS:
                    rec[k] = float(r[k])
            except (KeyError, ValueError):
                continue
            rows.append(rec)
    return path, rows


def prune_wall_dominance(log_path, t1, t2, event_sample_every=4):
    """Independent re-check of O4: prep p90 / render_cpu_wall p90."""
    rows = parse_detail(log_path)
    win = [r for r in rows if t1 <= r['wall_time'] <= t2 and r.get('render_prep_wall') is not None]
    if not win:
        return None
    p90_total = pct([r['render_cpu_wall'] for r in win], 0.90)
    p90_prep = pct([r['render_prep_wall'] for r in win], 0.90)
    return {'n': len(win), 'p90_render_cpu_wall_ms': p90_total,
            'p90_render_prep_wall_ms': p90_prep,
            'share': (p90_prep / p90_total) if p90_total else None,
            'dominant': bool(p90_total and p90_prep / p90_total >= 0.50)}


def analyze(run_id, window_sec=60.0):
    raw, _, log = locate(run_id)
    meta_path = raw / 's6_run_meta.json'
    meta = json.load(open(meta_path)) if meta_path.exists() else {}
    t1 = meta.get('T1_epoch')
    t2 = t1 + window_sec if t1 is not None else None
    path, rows = load_prep_csv(run_id)
    win = [r for r in rows if t1 is None or t1 <= r['wall_time'] <= t2]
    if not win:
        return {'run_id': run_id, 'csv_path': str(path), 'n_rows': len(rows),
                'n_window_rows': 0}
    out = {'run_id': run_id, 'csv_path': str(path), 'n_rows': len(rows),
           'n_window_rows': len(win),
           'window': {'t1': t1, 't2': t2, 'length_sec': window_sec}}
    prep = [r['render_prep_wall_ms'] for r in win]
    out['timings_ms'] = {k: stats([r[k] for r in win])
                         for k in CALL_FIELDS + ['render_prep_wall_ms']}
    # closure / gap checks
    gap = [r['prep_gap_ms'] for r in win]
    out['gap_nonneg_fraction'] = sum(1 for v in gap if v >= 0) / len(gap)
    out['gap_stats'] = stats(gap)
    # main determination A: tail-set median decomposition
    thr = pct(prep, 0.90)
    tail = [r for r in win if r['render_prep_wall_ms'] >= thr]
    tail_prep_med = st.median([r['render_prep_wall_ms'] for r in tail])
    tail_med = {k: st.median([r[k] for r in tail]) for k in CALL_FIELDS}
    tail_share = {k: (v / tail_prep_med if tail_prep_med else None)
                  for k, v in tail_med.items()}
    ranked = sorted(tail_share.items(), key=lambda kv: -(kv[1] or 0))
    if ranked and (ranked[0][1] or 0) >= 0.50:
        status_a, chosen_a = 'located', ranked[0][0]
        if chosen_a == 'prep_gap_ms':
            status_a = 'gap_dominant'
    elif (ranked[0][1] or 0) + (ranked[1][1] or 0) >= 0.70:
        status_a, chosen_a = 'partial', [ranked[0][0], ranked[1][0]]
    else:
        status_a, chosen_a = 'not_located', None
    out['determination_a'] = {
        'status': status_a, 'component': chosen_a,
        'p90_threshold_ms': thr, 'n_tail': len(tail),
        'tail_prep_median_ms': tail_prep_med,
        'tail_medians_ms': tail_med, 'tail_shares': tail_share,
    }
    # determination B: p90 share
    p90_prep = pct(prep, 0.90)
    p90_share = {k: (pct([r[k] for r in win], 0.90) / p90_prep if p90_prep else None)
                 for k in CALL_FIELDS}
    ranked_b = sorted(p90_share.items(), key=lambda kv: -(kv[1] or 0))
    out['determination_b'] = {
        'p90_prep_ms': p90_prep, 'p90_shares': p90_share,
        'top': ranked_b[0][0] if ranked_b else None,
        'agrees_with_a': (ranked_b[0][0] == chosen_a) if ranked_b and chosen_a else None,
    }
    out['o4_dominance_recheck'] = prune_wall_dominance(log, t1, t2) if t2 else None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', default='rb_diag013')
    ap.add_argument('--window-sec', type=float, default=60.0)
    ap.add_argument('--out', default='output/s6/s6_prep_calls.json')
    args = ap.parse_args()

    result = analyze(args.run, args.window_sec)
    out_path = REPO / args.out if not Path(args.out).is_absolute() else Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(result, f, indent=2, sort_keys=True)

    print(f'run={args.run} rows={result.get("n_rows")} '
          f'window_rows={result.get("n_window_rows")}')
    t = result.get('timings_ms') or {}
    for k in CALL_FIELDS:
        if k in t:
            print(f'  {k:<22} median={t[k]["median"]:.3f} p90={t[k]["p90"]:.3f} '
                  f'p99={t[k]["p99"]:.3f} max={t[k]["max"]:.3f} ms')
    if 'render_prep_wall_ms' in t:
        print(f'  {"render_prep_wall":<22} median={t["render_prep_wall_ms"]["median"]:.3f} '
              f'p90={t["render_prep_wall_ms"]["p90"]:.3f} ms')
    if 'gap_nonneg_fraction' in result:
        print(f'  prep_gap>=0 fraction={result["gap_nonneg_fraction"]:.1%}')
    a = result.get('determination_a')
    if a:
        print(f'  A (tail set n={a["n_tail"]}, prep tail median={a["tail_prep_median_ms"]:.2f}ms): '
              f'status={a["status"]} component={a["component"]}')
        for k, v in sorted(a['tail_shares'].items(), key=lambda kv: -(kv[1] or 0)):
            print(f'    {k:<22} tail_median={a["tail_medians_ms"][k]:.2f} share={v:.1%}')
    b = result.get('determination_b')
    if b:
        print(f'  B (p90 prep={b["p90_prep_ms"]:.2f}ms): top={b["top"]} '
              f'agrees_with_a={b["agrees_with_a"]}')
    o = result.get('o4_dominance_recheck')
    if o:
        print(f'  O4 recheck: prep p90={o["p90_render_prep_wall_ms"]:.2f}ms / '
              f'render_cpu_wall p90={o["p90_render_cpu_wall_ms"]:.2f}ms = '
              f'{o["share"]:.1%} dominant={o["dominant"]}')
    print(f'wrote {out_path}')


if __name__ == '__main__':
    main()
