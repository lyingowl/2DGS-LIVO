"""[T-S6-4, plan.md §12] Read-only analysis of the T-S6-3 online runs.

Reads `docs/stage6/<run>_raw_results/` artifacts and computes the four gates
under the frozen rules (plan §12/§12.1):
  gate1  main-loop FPS            : median over [T1, T1+60s] of fps_log.csv
  gate2  dynamic update frequency : median voxel_source_hz over the same window
  gate3  publisher consumability  : rostopic hz>0, stamp monotonic, frame_id
  gate4  memory                   : no OOM + measured peak (no hard limit)
  repeatability: run001 vs run002 relative differences (<10%)
Missing artifacts -> "data_insufficient" for the affected gate (no verdict).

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


def fps_rows(raw):
    p = raw / 'fps_log.csv'
    if not p.exists():
        return []
    return [r for r in csv.DictReader(open(p))]


def window_stats(rows, t1, sec=60.0, key='fps'):
    vals = [float(r[key]) for r in rows
            if float(r['wall_time']) >= t1 and float(r['wall_time']) <= t1 + sec]
    if not vals:
        return None
    return {'n': len(vals), 'median': st.median(vals), 'mean': sum(vals) / len(vals),
            'min': min(vals), 'max': max(vals)}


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
            'frame_ids': sorted(set(frames))}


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
            'voxel_source_hz_last': float(r.get('voxel_source_hz', 0.0))}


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
        res['fps_60s'] = window_stats(rows, t1) if t1 else None
        res['voxel_source_60s'] = window_stats(rows, t1, key='voxel_source_hz') if t1 else None
        res['voxel_update_60s'] = window_stats(rows, t1, key='voxel_update_hz') if t1 else None
    res['gpu'] = gpu_peak(raw)
    res['hz'] = hz_rates(raw)
    res['stamps'] = stamp_checks(raw)
    res['loss_tail'] = loss_tail(raw)

    for f in ['train_stdout.log', 'slam_cfg.json', 'run_notes.md', 'fastlivo2_git.txt',
              'ros_params.yaml', 'ros_graph.txt', 'tf_check.txt', 'rviz_screenshot.png']:
        if not (raw / f).exists():
            res['missing'].append(f)
    # gate verdicts (frozen rules)
    g1 = res.get('fps_60s')
    res['gate1_fps'] = ('pass' if g1 and g1['median'] >= 30 else
                        'fail' if g1 else 'data_insufficient')
    g2 = res.get('voxel_source_60s')
    res['gate2_voxel_source'] = ('in_target_band' if g2 and 8 <= g2['median'] <= 12 else
                                 'out_of_band' if g2 else 'data_insufficient')
    if res.get('hz'):
        hz_ok = all(d['last_rate'] > 0 for d in res['hz'].values()) and len(res['hz']) == len(TOPICS)
        mono = res.get('stamps') or {}
        mono_ok = all((v.get('monotonic_strict') is not False) for v in mono.values())
        dv = (mono.get('dynamic_voxels') or {}).get('frame_ids', [])
        fid_ok = dv == ['camera_init']
        res['gate3_publishers'] = 'pass' if (hz_ok and mono_ok and fid_ok) else 'fail'
        res['gate3_detail'] = {'hz_all_positive': hz_ok, 'stamp_monotonic': mono_ok,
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
        print(f'  gate1 fps60={res.get("fps_60s")} -> {res.get("gate1_fps")}')
        print(f'  gate2 voxel_source60={res.get("voxel_source_60s")} -> {res.get("gate2_voxel_source")}')
        print(f'  gate3 {res.get("gate3_publishers")} {res.get("gate3_detail")}')
        print(f'  gate4 gpu={res.get("gpu")} -> {res.get("gate4_memory")}')

    runs = list(report['runs'].values())
    if len(runs) == 2 and all(r.get('fps_60s') for r in runs):
        rep = {}
        for key, label in [('fps_60s', 'fps'), ('voxel_source_60s', 'voxel_source')]:
            a, b = runs[0][key]['median'], runs[1][key]['median']
            rel = abs(a - b) / max(abs(a), abs(b), 1e-9)
            rep[label] = {'run001': a, 'run002': b, 'rel_diff': rel,
                          'within_10pct': rel < 0.10}
        report['repeatability'] = rep
        print('repeatability:', json.dumps(rep))

    out = REPO / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print('->', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
