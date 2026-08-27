"""T3 (plan.md §7.11.6): four-gate scan and window registry.

Maps user label 'stable' -> 'static' (T2 protocol synonym; documented in registry).
Does not train. CPU-only.

Run:
  conda run -n gs_env python -u scripts/t3_window_registry.py
"""
import csv
import json
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
WINDOW = 32
MARGIN_S = 0.2
DT_GATE_S = 0.3
UNION_GATE = 150000
NEAR8_GATE = 20000
NEAR8_M = 8.0
TEST_EVERY = 8  # 1-indexed (i+1) % 8 == 0 -> local 7,15,23,31

LABEL_MAP = {'stable': 'static', 'static': 'static',
             'dynamic': 'dynamic', 'ambiguous': 'ambiguous'}


def cam_center_w2c(pose):
    pose = np.asarray(pose, dtype=np.float64)
    R, t = pose[:3, :3], pose[:3, 3]
    return (-R.T @ t).astype(np.float64)


def load_kfs(run_dir):
    kfs = {}
    for p in sorted((Path(run_dir) / 'keyframes').glob('*.npz')):
        idx = int(p.stem)
        with np.load(p, allow_pickle=True) as z:
            kfs[idx] = {
                'ts': float(z['ts']),
                'pose': np.asarray(z['pose'], dtype=np.float64),
                'has_lidar_depth': 'lidar_depth' in z.files,
            }
    return kfs


def load_cloud_index(run_dir):
    ts, cnt, paths = [], [], []
    pc_dir = Path(run_dir) / 'pointclouds'
    for p in sorted(pc_dir.glob('*.npz')):
        with np.load(p, allow_pickle=False) as z:
            ts.append(float(z['ts']))
            cnt.append(int(z['count']))
        paths.append(p)
    return np.array(ts, dtype=np.float64), np.array(cnt, dtype=np.int64), paths


def load_labels(csv_path):
    labels, reasons = {}, {}
    with open(csv_path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            idx = int(row['kf_idx'])
            raw = (row.get('label') or '').strip().lower()
            labels[idx] = LABEL_MAP.get(raw, raw)
            reasons[idx] = row.get('reason', '')
    return labels, reasons


def held_out_indices(start):
    return [start + i for i in range(WINDOW) if (i + 1) % TEST_EVERY == 0]


def near8_counts(kfs, idxs, pc_ts, pc_paths, lo, hi):
    sel = np.where((pc_ts >= lo) & (pc_ts <= hi))[0]
    chunks = []
    for j in sel:
        with np.load(pc_paths[j], allow_pickle=False) as z:
            chunks.append(np.asarray(z['xyz'], dtype=np.float32))
    stacked = np.concatenate(chunks, axis=0) if chunks else np.zeros((0, 3), np.float32)
    out = []
    for i in idxs:
        c = cam_center_w2c(kfs[i]['pose'])
        if stacked.shape[0] == 0:
            out.append(0)
            continue
        d = np.linalg.norm(stacked.astype(np.float64) - c[None, :], axis=1)
        out.append(int((d <= NEAR8_M).sum()))
    return out


def eval_window(start, kfs, pc_ts, pc_cnt, pc_paths, labels=None, compute_near8=True):
    idxs = list(range(start, start + WINDOW))
    if any(i not in kfs for i in idxs):
        return None
    ts = [kfs[i]['ts'] for i in idxs]
    lo, hi = min(ts) - MARGIN_S, max(ts) + MARGIN_S
    sel = (pc_ts >= lo) & (pc_ts <= hi)
    union = int(pc_cnt[sel].sum()) if len(pc_ts) else 0
    dts, depths = [], []
    for i in idxs:
        t = kfs[i]['ts']
        dt = float(np.min(np.abs(pc_ts - t))) if len(pc_ts) else float('inf')
        dts.append(dt)
        depths.append(bool(kfs[i]['has_lidar_depth']))

    vis = None
    if labels is not None:
        labs = [labels.get(i, '') for i in idxs]
        n_dyn = sum(1 for x in labs if x == 'dynamic')
        n_amb = sum(1 for x in labs if x == 'ambiguous')
        n_sta = sum(1 for x in labs if x == 'static')
        ho = held_out_indices(start)
        ho_ok = all(labels.get(i) == 'static' for i in ho)
        vis = {
            'n_dynamic': n_dyn,
            'n_ambiguous': n_amb,
            'n_static': n_sta,
            'held_out_kf': ho,
            'held_out_labels': [labels.get(i, '') for i in ho],
            'held_out_all_static': ho_ok,
            'pass': n_dyn == 0 and ho_ok and (n_sta + n_amb == WINDOW),
        }

    time_ok = all(d <= DT_GATE_S for d in dts)
    depth_ok = all(depths)
    near8 = None
    dens_ok = union >= UNION_GATE
    if compute_near8 and dens_ok:
        near8 = near8_counts(kfs, idxs, pc_ts, pc_paths, lo, hi)
        dens_ok = dens_ok and min(near8) >= NEAR8_GATE
    elif compute_near8:
        near8 = [None] * WINDOW

    vis_pass = vis['pass'] if vis else False
    overall = bool(time_ok and dens_ok and depth_ok and vis_pass)
    return {
        'start_kf': start,
        'end_kf': start + WINDOW - 1,
        'kf_range': f'{start}-{start + WINDOW - 1}',
        'held_out_kf': held_out_indices(start),
        'train_kf': [start + i for i in range(WINDOW) if (i + 1) % TEST_EVERY != 0],
        'gates': {
            'visual': vis,
            'lidar_time': {
                'pass': time_ok,
                'n_dt_le_0.3s': int(sum(d <= DT_GATE_S for d in dts)),
                'max_dt_s': float(max(dts)),
                'min_dt_s': float(min(dts)),
            },
            'lidar_density': {
                'pass': dens_ok,
                'union_points': int(union),
                'min_near8m': (int(min(near8)) if near8 and near8[0] is not None else None),
                'max_near8m': (int(max(near8)) if near8 and near8[0] is not None else None),
            },
            'depth': {
                'pass': depth_ok,
                'n_with_lidar_depth': int(sum(depths)),
            },
        },
        'pass': overall,
        'fail_reasons': [k for k, ok in (
            ('visual', vis_pass),
            ('lidar_time', time_ok),
            ('lidar_density', dens_ok),
            ('depth', depth_ok),
        ) if not ok],
    }


def consecutive_static_runs(labels, lo, hi):
    runs, cur = [], None
    for i in range(lo, hi + 1):
        if labels.get(i) == 'static':
            if cur is None:
                cur = [i, i]
            else:
                cur[1] = i
        else:
            if cur:
                runs.append((cur[0], cur[1], cur[1] - cur[0] + 1))
            cur = None
    if cur:
        runs.append((cur[0], cur[1], cur[1] - cur[0] + 1))
    return runs


def main():
    out_path = REPO / 'output/S1_1_static_baseline/window_registry.json'
    label_csv = REPO / 'output/S1_1_static_baseline/s00_visual_audit_template.csv'
    run_002 = REPO / 'output/record_run_v2/recordings/run_002'
    run_003 = REPO / 'output/record_run_v3/recordings/run_003'
    cov003 = json.loads((REPO / 'output/S1_1_static_baseline/run003_coverage.json').read_text())

    labels, _ = load_labels(label_csv)
    raw_counts = {}
    with open(label_csv, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            raw_counts[row['label']] = raw_counts.get(row['label'], 0) + 1

    print('[t3] loading run_002 keyframes+cloud index ...', flush=True)
    kfs2 = load_kfs(run_002)
    pc_ts2, pc_cnt2, pc_paths2 = load_cloud_index(run_002)
    print(f'[t3] run_002 kfs={len(kfs2)} clouds={len(pc_ts2)}', flush=True)

    s00_cands = []
    for start in range(0, 50 - WINDOW + 1):
        rec = eval_window(start, kfs2, pc_ts2, pc_cnt2, pc_paths2, labels, compute_near8=True)
        if rec:
            s00_cands.append(rec)
            print(f'  s00 {rec["kf_range"]} pass={rec["pass"]} fail={rec["fail_reasons"]} '
                  f'vis_dyn={rec["gates"]["visual"]["n_dynamic"]} '
                  f'dt={rec["gates"]["lidar_time"]["n_dt_le_0.3s"]}/32 '
                  f'union={rec["gates"]["lidar_density"]["union_points"]} '
                  f'depth={rec["gates"]["depth"]["n_with_lidar_depth"]}/32', flush=True)

    print('[t3] W-A recheck ...', flush=True)
    wa = eval_window(374, kfs2, pc_ts2, pc_cnt2, pc_paths2, labels=None, compute_near8=True)
    wa['id'] = 'W-A'
    wa['status'] = 'registered_prior'
    wa['note'] = 'plan.md §7.11.4; visual from s02_visual_audit_2026823.csv (static kf374-405)'
    wa['gates']['visual'] = {
        'n_dynamic': 0, 'n_ambiguous': 0, 'n_static': 32,
        'held_out_kf': held_out_indices(374),
        'held_out_all_static': True,
        'pass': True,
        'source': 's02_visual_audit_2026823.csv',
    }
    wa['fail_reasons'] = [r for r in wa['fail_reasons'] if r != 'visual']
    wa['pass'] = wa['gates']['lidar_time']['pass'] and wa['gates']['lidar_density']['pass'] and wa['gates']['depth']['pass']
    print(f'  W-A pass={wa["pass"]} fail={wa["fail_reasons"]} '
          f'union={wa["gates"]["lidar_density"]["union_points"]} '
          f'min8={wa["gates"]["lidar_density"]["min_near8m"]}', flush=True)

    # run_003: time/union/depth from coverage json (no xyz load)
    rows = {r['kf_idx']: r for r in cov003['keyframes']}
    lidar_ok_003 = []
    max_start = max(rows) - WINDOW + 1
    for start in range(0, max_start + 1):
        idxs = list(range(start, start + WINDOW))
        if any(i not in rows for i in idxs):
            continue
        dts = [rows[i]['nearest_pc_dt_s'] for i in idxs]
        depths = [rows[i]['has_lidar_depth'] for i in idxs]
        union = rows[start]['pc_union_points_32f']
        time_ok = all(d is not None and d <= DT_GATE_S for d in dts)
        depth_ok = all(depths)
        dens_union_ok = union is not None and union >= UNION_GATE
        if time_ok and depth_ok and dens_union_ok:
            lidar_ok_003.append({
                'start_kf': start,
                'end_kf': start + WINDOW - 1,
                'union_points': int(union),
                'max_dt_s': float(max(dts)),
                'visual_status': 'unlabeled_blocked',
            })

    runs = consecutive_static_runs(labels, 0, 49)
    passed_s00 = [r for r in s00_cands if r['pass']]
    registered = [{
        'id': 'W-A',
        'kf_range': '374-405',
        'replay_dir': 'output/record_run_v2/recordings/run_002',
        'held_out_kf': held_out_indices(374),
        'train_kf': [374 + i for i in range(WINDOW) if (i + 1) % TEST_EVERY != 0],
        'status': 'registered',
        'gates': wa['gates'],
    }]
    verdict = 'second_window_registered' if passed_s00 else 'no_second_window_from_kf0_49'

    registry = {
        'date': '2026-08-27',
        'step': 'S1.1-R2/T3',
        'label_source': str(label_csv.relative_to(REPO)),
        'label_protocol_note': (
            "T2 required label in {static,dynamic,ambiguous}; user filled 'stable'. "
            "T3 maps stable->static because reasons are '环境无运动物体' / '人离开画面'. "
            "Original CSV left unchanged."
        ),
        'raw_label_counts': raw_counts,
        'mapped_label_counts': {
            'static': sum(1 for v in labels.values() if v == 'static'),
            'dynamic': sum(1 for v in labels.values() if v == 'dynamic'),
            'ambiguous': sum(1 for v in labels.values() if v == 'ambiguous'),
        },
        'consecutive_static_runs_kf0_49': [
            {'start': a, 'end': b, 'n': n} for a, b, n in runs
        ],
        'max_consecutive_static_kf0_49': max((n for _, _, n in runs), default=0),
        'constants': {
            'window': WINDOW, 'margin_s': MARGIN_S, 'dt_gate_s': DT_GATE_S,
            'union_gate_points': UNION_GATE, 'near8m_gate_points': NEAR8_GATE,
            'test_every': TEST_EVERY,
        },
        'W_A_recheck': wa,
        's00_candidates': s00_cands,
        's00_n_pass': len(passed_s00),
        'run_003_lidar_time_union_depth_qualified_windows': len(lidar_ok_003),
        'run_003_lidar_qualified_starts_head': [r['start_kf'] for r in lidar_ok_003[:15]],
        'run_003_lidar_qualified_starts_tail': [r['start_kf'] for r in lidar_ok_003[-15:]],
        'run_003_visual': 'blocked_pending_user_labels (plan.md §7.11.8 / T2)',
        'registered_windows': registered,
        'verdict': verdict,
        'no_conclusion_exit': verdict != 'second_window_registered',
        'next': (
            'kf0-49 cannot form a 32-frame 0-dynamic window. '
            'Generate run_003 visual-audit materials for LiDAR-qualified segments and wait for user labels. '
            'Do not train. Do not relax §7.11.3.'
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(registry, f, indent=2, ensure_ascii=False)

    print(f'raw labels: {raw_counts}', flush=True)
    print(f'consecutive static runs: {runs}', flush=True)
    print(f's00 candidates={len(s00_cands)} pass={len(passed_s00)}', flush=True)
    print(f'run_003 lidar-qualified (time+union+depth, 8m not yet): {len(lidar_ok_003)}', flush=True)
    print(f'verdict: {verdict}', flush=True)
    print(f'wrote {out_path}', flush=True)


if __name__ == '__main__':
    main()
