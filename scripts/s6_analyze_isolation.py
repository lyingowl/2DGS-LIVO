"""[T-S6-6d, plan.md §12.4] Read-only three-arm isolation comparison.

Arms (single-factor contrasts, derived bag recorded during w1):
  w1  livo ON,  Dynamic01 live        (iso_w1)
  w2  livo OFF, derived bag replayed  (iso_w2)
  w3  livo ON,  derived bag replayed  (iso_w3)
  w3-w2 = net co-tenant effect (input fixed)
  w1-w3 = live-vs-replay input path (co-tenant fixed)

Reports per-arm window FPS (median/p10/coverage), [TIMING] segments,
[TIMING_SUB] sub-segments, gpu_util/gpu_mem medians and peaks, system-behavior
counts and TF presence, plus the three pairwise diffs. Descriptive only.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/s6_analyze_isolation.py \
      --out output/s6/s6_isolation.json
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
from s6_analyze_timing import LOG_LINE, TIMING, EVENTS, parse_log  # noqa: E402

ARMS = {'w1': 'iso_w1', 'w2': 'iso_w2', 'w3': 'iso_w3'}


def pct(values, q):
    s = sorted(values)
    return s[max(0, min(len(s) - 1, int(round(q * (len(s) - 1)))))] if s else None


def arm_stats(run_id, window=60.0):
    raw = REPO / 'docs/stage6' / f's6_{run_id}_raw_results'
    meta = json.load(open(raw / 's6_run_meta.json'))
    t1 = meta['T1_epoch']
    t2 = t1 + window
    timing_all, events, _subs = parse_log(raw / 'train_stdout.log')
    timing = [t for t in timing_all if t1 <= t['wall_time'] <= t2]
    subs = [t['sub'] for t in timing if 'sub' in t]

    seg = {}
    for k in ['wait', 'render', 'backward', 'densify', 'optstep', 'dynprune', 'total']:
        vals = [t[k] for t in timing]
        seg[k] = {'median': st.median(vals) if vals else None,
                  'p10': pct(vals, 0.10), 'p90': pct(vals, 0.90)}
    sub = {}
    keys = sorted({k for s in subs for k in s
                   if k not in ('wall_time', 'of_render', 'closure_err_ms')})
    for k in keys:
        vals = [s[k] for s in subs if k in s]
        sub[k] = {'median': st.median(vals) if vals else None,
                  'p90': pct(vals, 0.90), 'max': max(vals) if vals else None}

    fps_rows = [r for r in csv.DictReader(open(raw / 'fps_log.csv'))
                if t1 <= float(r['wall_time']) <= t2]
    fps = [float(r['fps']) for r in fps_rows]
    ts = [float(r['wall_time']) for r in fps_rows]

    def gpu_cols(path):
        if not path.exists():
            return None
        rows = [l for l in path.read_text().splitlines()[1:] if l.strip()]
        util, mem = [], []
        for l in rows:
            m = re.search(r'(\d+)\s*%', l)
            if m:
                util.append(int(m.group(1)))
            m2 = re.search(r'(\d+)\s*MiB', l)
            if m2:
                mem.append(int(m2.group(1)))
        return {'util_median': st.median(util) if util else None,
                'mem_median': st.median(mem) if mem else None,
                'mem_peak': max(mem) if mem else None, 'n': len(rows)}

    counts = {k: len([t for t in v if t1 <= t <= t2]) for k, v in events.items()}
    tf = (raw / 'tf_check.txt')
    return {
        'run_id': run_id, 'T1': t1, 'with_livo': meta.get('with_livo'),
        'derived_bag': meta.get('derived_bag'), 'record_derived': meta.get('record_derived'),
        'fps': {'n_rows': len(fps), 'median': st.median(fps) if fps else None,
                'p10': pct(fps, 0.10), 'coverage': (ts[-1] - ts[0]) / window if len(ts) > 1 else None},
        'timing_segments_ms': seg, 'timing_sub_ms': sub,
        'n_timing_samples': len(timing),
        'gpu_util': gpu_cols(raw / 'gpu_util.csv'), 'gpu_mem': gpu_cols(raw / 'gpu_mem.csv'),
        'system_events': counts,
        'tf_camera_init': tf.exists() and 'camera_init' in tf.read_text(errors='ignore'),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='output/s6/s6_isolation.json')
    args = ap.parse_args()
    arms = {k: arm_stats(v) for k, v in ARMS.items()}
    diffs = {
        'w3_minus_w2_co_tenant_effect': {
            'fps_median': arms['w3']['fps']['median'] - arms['w2']['fps']['median'],
            'render_median_ms': arms['w3']['timing_segments_ms']['render']['median'] -
                                arms['w2']['timing_segments_ms']['render']['median'],
            'gpu_mem_peak_mib': arms['w3']['gpu_mem']['mem_peak'] - arms['w2']['gpu_mem']['mem_peak'],
        },
        'w1_minus_w3_input_path_effect': {
            'fps_median': arms['w1']['fps']['median'] - arms['w3']['fps']['median'],
            'render_median_ms': arms['w1']['timing_segments_ms']['render']['median'] -
                                arms['w3']['timing_segments_ms']['render']['median'],
            'gpu_mem_peak_mib': arms['w1']['gpu_mem']['mem_peak'] - arms['w3']['gpu_mem']['mem_peak'],
        },
        'w1_minus_w2_total': {
            'fps_median': arms['w1']['fps']['median'] - arms['w2']['fps']['median'],
        },
    }
    report = {'arms': arms, 'diffs': diffs,
              'note': 'gpu_util is device-global; per-process attribution unavailable on this host'}
    out = REPO / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    for k, a in arms.items():
        print(f"{k} ({a['run_id']}): fps_med={a['fps']['median']:.2f} p10={a['fps']['p10']:.2f} "
              f"cov={a['fps']['coverage']:.3f} | render={a['timing_segments_ms']['render']['median']}ms "
              f"optstep={a['timing_segments_ms']['optstep']['median']}ms "
              f"backward={a['timing_segments_ms']['backward']['median']}ms | "
              f"gpu_util={a['gpu_util']['util_median']}% mem_peak={a['gpu_mem']['mem_peak']}MiB "
              f"tf={a['tf_camera_init']}")
        print('   sub_medians:', {k: v['median'] for k, v in a['timing_sub_ms'].items()})
        print('   events:', a['system_events'])
    print('diffs:', json.dumps(diffs, indent=1))
    print('->', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
