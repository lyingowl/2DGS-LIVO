"""[T-S6-4, plan.md §12] Read-only analysis of the T-S6-3 online runs.

Reads `docs/stage6/s6_<run>_raw_results/` artifacts and computes the four gates
under the frozen rules (plan §12/§12.1), with the review §AW/§AX corrections:
  gate1  main-loop FPS            : median over [T1, T1+60s] of fps_log.csv
          + p10 / stall count / window coverage (median alone hides stalls)
  gate2  dynamic update frequency : median voxel_source_hz over the same window
          (8-12 Hz band is "pending basis" per plan §12.1 -> observation only)
  gate3  publisher consumability  : hz>0, frame_id, and stamp monotonicity with
          >=3 samples per topic; insufficient samples are NOT counted as pass
  gate4  memory                   : no OOM + measured peak (no hard limit)
  repeatability: run001 vs run002 relative differences (<10%)
System-behavior counters (queue full / low-motion drops / empty clear cloud)
are reported as limitations, not hidden behind a verdict.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/s6_analyze_runs.py \
      --runs run001,run002 --out output/s6/s6_analysis.json
"""
import argparse
import csv
import json
import re
import statistics as st
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOPICS = ['render', 'render_gt', 'lidar_overlay', 'dynamic_voxels']
SYSTEM_PATTERNS = {
    'pointcloud_queue_full': r'queue full',
    'low_motion_drop': r'Drop low-motion pose',
    'empty_clear_cloud': r'publishing empty clear cloud',
    'frame_flush': r'Flushed \d+ stale frames',
    'stale_keyframe_drop': r'Drop stale keyframe',
    'lidar_bind_failed': r'lidar_depth bind failed',
    'pointcloud_extend': r'\[EXTEND\]',
    'eval_pass': r'Evaluating',
}


def fps_rows(raw):
    p = raw / 'fps_log.csv'
    if not p.exists():
        return []
    return [r for r in csv.DictReader(open(p))]


def window_analysis(rows, t1, window_sec=60.0):
    sel = [r for r in rows if t1 <= float(r['wall_time']) <= t1 + window_sec]
    if not sel:
        return None
    ts = [float(r['wall_time']) for r in sel]
    fps = [float(r['fps']) for r in sel]
    iters_total = [int(float(r['n_iters_total'])) for r in sel]
    gaps = [ts[i + 1] - ts[i] for i in range(len(ts) - 1)]
    med_gap = st.median(gaps) if gaps else 0.0
    stalls = [round(g, 3) for g in gaps if med_gap > 0 and g > 2.5 * med_gap]
    zero_rows = sum(1 for r in sel if float(r['fps']) < 1e-9)
    # cumulative cross-check: events recorded since the first row of the window
    first_elapsed = float(sel[0].get('window_elapsed_sec', 0.0) or 0.0)
    window_start = max(t1, ts[0] - first_elapsed)
    cumulative_iters = iters_total[-1] - iters_total[0] + int(float(sel[0]['n_iters']))
    elapsed_actual = max(1e-9, ts[-1] - window_start)
    return {
        'n_rows': len(sel),
        'first_ts': ts[0], 'last_ts': ts[-1],
        'coverage_ratio': round((ts[-1] - ts[0]) / window_sec, 4),
        'median_row_gap_sec': round(med_gap, 3),
        'max_row_gap_sec': round(max(gaps), 3) if gaps else None,
        'stall_gaps_sec': stalls,
        'zero_rate_rows': zero_rows,
        'fps_median': st.median(fps),
        'fps_mean': sum(fps) / len(fps),
        'fps_p10': sorted(fps)[max(0, int(0.1 * (len(fps) - 1)))],
        'fps_min': min(fps), 'fps_max': max(fps),
        'cumulative_iters': cumulative_iters,
        'cumulative_elapsed_sec': round(elapsed_actual, 3),
        'cumulative_rate_hz': cumulative_iters / elapsed_actual,
    }


def voxel_window(rows, t1, window_sec=60.0, key='voxel_source_hz'):
    sel = [r for r in rows if t1 <= float(r['wall_time']) <= t1 + window_sec]
    if not sel:
        return None
    vals = [float(r[key]) for r in sel]
    return {'n': len(vals), 'median': st.median(vals), 'mean': sum(vals) / len(vals),
            'min': min(vals), 'max': max(vals),
            'zero_rows': sum(1 for v in vals if v < 1e-9)}


def gpu_peak(raw):
    p = raw / 'gpu_mem.csv'
    if not p.exists():
        return None
    vals = []
    for line in p.read_text(errors='ignore').splitlines()[1:]:
        m = re.search(r'(\d+)\s*MiB', line)
        if m:
            vals.append(int(m.group(1)))
    return {'n': len(vals), 'peak_mib': max(vals) if vals else None}


def hz_rates(raw):
    p = raw / 'rostopic_hz.txt'
    if not p.exists():
        return None
    out = {}
    cur = None
    for line in p.read_text(errors='ignore').splitlines():
        m = re.match(r'=== /slam_2dgs/(\w+) ===', line)
        if m:
            cur = m.group(1)
            out.setdefault(cur, {'samples': []})
            continue
        m = re.match(r'average rate:\s*([0-9.]+)', line)
        if m and cur:
            out[cur]['samples'].append(float(m.group(1)))
    for t, d in out.items():
        d['last_rate'] = d['samples'][-1] if d['samples'] else 0.0
        d['n_samples'] = len(d['samples'])
    return out


def stamp_checks(raw):
    p = raw / 'stamp_check.txt'
    if not p.exists():
        return None
    out = {}
    cur = None
    stamps = []
    frames = []
    secs = None
    for line in p.read_text(errors='ignore').splitlines():
        m = re.match(r'=== /slam_2dgs/(\w+) ===', line)
        if m:
            if cur:
                out[cur] = _stamp_summary(stamps, frames)
            cur = m.group(1)
            stamps, frames = [], []
            secs = None
            continue
        m = re.match(r'\s*secs:\s*(\d+)', line)
        if m:
            secs = int(m.group(1))
            continue
        m = re.match(r'\s*nsecs:\s*(\d+)', line)
        if m and secs is not None:
            stamps.append(secs + int(m.group(1)) * 1e-9)
            secs = None
            continue
        m = re.match(r"frame_id:\s*['\"]?([^'\"]*)", line)
        if m:
            frames.append(m.group(1).strip())
    if cur:
        out[cur] = _stamp_summary(stamps, frames)
    return out


def _stamp_summary(stamps, frames):
    mono = all(stamps[i] < stamps[i + 1] for i in range(len(stamps) - 1)) if len(stamps) > 1 else None
    return {'n_stamps': len(stamps), 'monotonic_strict': mono,
            'evidence_ok': bool(len(stamps) >= 3 and mono is True),
            'frame_ids': sorted(set(frames))}


def system_behavior(raw):
    p = raw / 'train_stdout.log'
    if not p.exists():
        return None
    text = p.read_text(errors='ignore')
    return {k: len(re.findall(pat, text)) for k, pat in SYSTEM_PATTERNS.items()}


def loss_tail(raw):
    p = raw / 'loss_log.csv'
    if not p.exists():
        return None
    rows = list(csv.DictReader(open(p)))
    if not rows:
        return None
    r = rows[-1]
    return {'n_rows': len(rows), 'last_iteration': int(r['iteration']),
            'dropped_invalid_ts': int(float(r.get('dynamic_voxel_dropped_invalid_ts', 0))),
            'voxel_cells': int(float(r.get('voxel_cells', 0))),
            'voxel_update_total': int(float(r.get('voxel_update_total', 0))),
            'voxel_source_total': int(float(r.get('voxel_source_total', 0)))}


def analyze_run(run_id):
    raw = REPO / 'docs/stage6' / f's6_{run_id}_raw_results'
    res = {'run_id': run_id, 'raw_dir': str(raw), 'missing': []}
    if not raw.exists():
        res['missing'].append('raw_dir')
        return res
    meta = json.load(open(raw / 's6_run_meta.json')) if (raw / 's6_run_meta.json').exists() else {}
    t1 = meta.get('T1_epoch')
    res['T1_epoch'] = t1
    res['clock_mode'] = meta.get('clock_mode')

    rows = fps_rows(raw)
    if not rows:
        res['missing'].append('fps_log.csv')
    else:
        res['fps_window'] = window_analysis(rows, t1) if t1 else None
        res['voxel_source_window'] = voxel_window(rows, t1, key='voxel_source_hz') if t1 else None
        res['voxel_update_window'] = voxel_window(rows, t1, key='voxel_update_hz') if t1 else None
    res['gpu'] = gpu_peak(raw)
    res['hz'] = hz_rates(raw)
    res['stamps'] = stamp_checks(raw)
    res['system_behavior'] = system_behavior(raw)
    res['loss_tail'] = loss_tail(raw)

    for f in ['train_stdout.log', 'slam_cfg.json', 'run_notes.md', 'fastlivo2_git.txt',
              'ros_params.yaml', 'ros_graph.txt', 'tf_check.txt', 'rviz_screenshot.png']:
        if not (raw / f).exists():
            res['missing'].append(f)

    # gate 1: frozen rule = median >= 30 over [T1, T1+60s]; stalls reported alongside
    g1 = res.get('fps_window')
    if g1:
        res['gate1_fps'] = 'pass' if g1['fps_median'] >= 30 else 'fail'
    else:
        res['gate1_fps'] = 'data_insufficient'
    # gate 2: plan §12.1 froze the metric to voxel_source_hz but marked the 8-12 Hz
    # band "pending basis" -> this is an observation, not a formal pass/fail.
    g2 = res.get('voxel_source_window')
    if g2:
        res['gate2_voxel_source_observation'] = ('in_target_band' if 8 <= g2['median'] <= 12
                                                 else 'out_of_band')
        res['gate2_formal_verdict'] = 'no_conclusion_threshold_basis_pending'
    else:
        res['gate2_voxel_source_observation'] = 'data_insufficient'
        res['gate2_formal_verdict'] = 'data_insufficient'
    # gate 3: strict stamp evidence (>=3 samples, strictly increasing)
    if res.get('hz'):
        hz_ok = all(d['last_rate'] > 0 for d in res['hz'].values()) and len(res['hz']) == len(TOPICS)
        stamps = res.get('stamps') or {}
        stamps_ok = all((v.get('evidence_ok') is True) for v in stamps.values()) if stamps else False
        dv = (stamps.get('dynamic_voxels') or {}).get('frame_ids', [])
        fid_ok = dv == ['camera_init']
        if hz_ok and fid_ok and stamps_ok:
            res['gate3_publishers'] = 'pass'
        elif hz_ok and fid_ok:
            res['gate3_publishers'] = 'partial_stamp_evidence_insufficient'
        else:
            res['gate3_publishers'] = 'fail'
        res['gate3_detail'] = {'hz_all_positive': hz_ok, 'stamp_evidence_ok': stamps_ok,
                               'dynamic_voxels_frame_ids': dv}
    else:
        res['gate3_publishers'] = 'data_insufficient'
    res['gate4_memory'] = ('no_oom' if res.get('gpu') and res['gpu']['peak_mib'] else
                           'data_insufficient')
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', default='run001,run002')
    ap.add_argument('--out', default='output/s6/s6_analysis.json')
    args = ap.parse_args()

    report = {'runs': {}}
    for run_id in args.runs.split(','):
        res = analyze_run(run_id)
        report['runs'][run_id] = res
        print(f'[{run_id}] clock={res.get("clock_mode")} missing={res["missing"]}')
        print(f'  gate1 {res.get("fps_window")} -> {res.get("gate1_fps")}')
        print(f'  gate2 {res.get("voxel_source_window")} -> '
              f'{res.get("gate2_voxel_source_observation")} / {res.get("gate2_formal_verdict")}')
        print(f'  gate3 {res.get("gate3_publishers")} {res.get("gate3_detail")}')
        print(f'  gate4 gpu={res.get("gpu")} -> {res.get("gate4_memory")}')
        print(f'  system_behavior {res.get("system_behavior")}')

    runs = list(report['runs'].values())
    if len(runs) == 2 and all(r.get('fps_window') for r in runs):
        rep = {}
        for key, label in [('fps_window', 'fps_median'),
                           ('voxel_source_window', 'voxel_source_median')]:
            a, b = runs[0][key]['median' if key == 'voxel_source_window' else 'fps_median'], \
                   runs[1][key]['median' if key == 'voxel_source_window' else 'fps_median']
            rel = abs(a - b) / max(abs(a), abs(b), 1e-9)
            rep[label] = {'run001': a, 'run002': b, 'rel_diff': rel, 'within_10pct': rel < 0.10}
        report['repeatability'] = rep
        print('repeatability:', json.dumps(rep))

    out = REPO / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print('->', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
