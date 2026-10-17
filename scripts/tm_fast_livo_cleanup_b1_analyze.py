#!/usr/bin/env python3
"""Analyze one SVC-B1 OFF/ON pair without replaying anything.

Reads only the artifacts written by scripts/tm_fast_livo_cleanup_b1_run.py.
Three readable outputs are produced: person/static map census, localization
qualification (ATE is explicitly unverified when the truth contract is not
established), and front-end/cleanup timing plus CPU/RSS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = ROOT / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
REQUIRED_REGION_NAMES = {'person_uid31', 'person_uid79', 'static_sentinel'}
BAG_START = 1732437229.341162
R3Q0 = ROOT / 'output/s6/r3q0_ctl001/replay/keyframes'
EVAL_ROIS = ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/eval_rois.json'


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def load_jsonl(path: Path):
    rows = []
    if not path.is_file():
        return rows
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


def num(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return default


def pct(values, q):
    if not values:
        return None
    return float(np.percentile(np.asarray(values, dtype=np.float64), q))


def stats(values):
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if not vals:
        return {'n': 0, 'p50': None, 'p95': None, 'max': None, 'mean': None}
    return {'n': len(vals), 'p50': pct(vals, 50), 'p95': pct(vals, 95),
            'max': max(vals), 'mean': float(np.mean(vals))}


def cell_key(x, y, z):
    return (int(x), int(y), int(z))


def load_cells(path: Path):
    out = {}
    for row in load_jsonl(path):
        c = row.get('cell')
        if not c or len(c) != 3:
            continue
        out[cell_key(*c)] = {
            'main_entries': int(row.get('main_entries', 0)),
            'ancestor_entries': int(row.get('ancestor_entries', 0)),
            'incomplete_entries': int(row.get('incomplete_entries', 0)),
        }
    return out


def load_planes(path: Path):
    return load_jsonl(path)


def arm_logs(arm_dir: Path) -> dict:
    dyn = load_jsonl(arm_dir / 'dyn_cleanup.jsonl')
    frames = load_jsonl(arm_dir / 'node_frames.jsonl')
    summary = load_json(arm_dir / 'node_summary.json', {}) or {}
    census = load_json(arm_dir / 'census.json', {}) or {}
    runtime = load_jsonl(arm_dir / 'runtime.jsonl')
    resources = load_jsonl(arm_dir / 'resource_samples.jsonl')
    return {'dyn': dyn, 'frames': frames, 'summary': summary, 'census': census,
            'runtime': runtime, 'resources': resources,
            'commands': load_json(arm_dir / 'commands.json', {}) or {},
            'exit': load_json(arm_dir / 'exit.json', {}) or {},
            'revalidation': load_json(arm_dir / 'resource_revalidation.json', None),
            'cells': load_cells(arm_dir / 'census.json.cells.jsonl'),
            'planes': load_planes(arm_dir / 'census.json.planes.jsonl'),
            'vio_cells': load_cells(arm_dir / 'census.json.vio_cells.jsonl')}


def ledger(logs: dict) -> dict:
    recv = [r for r in logs['dyn'] if r.get('event') == 'status_recv']
    confirmed_recv = [r for r in recv if r.get('status_state') == 'confirmed']
    executed = [r for r in logs['dyn'] if r.get('event') == 'status_executed']
    off_skipped = [r for r in logs['dyn'] if r.get('event') == 'status_off_skipped']
    skipped = [r for r in logs['dyn'] if r.get('event') == 'status_skipped']
    unconsumed = [r for r in logs['dyn'] if r.get('event') == 'status_unconsumed']
    decisions = {}
    for r in skipped:
        decisions[r.get('decision', 'unknown')] = decisions.get(r.get('decision', 'unknown'), 0) + 1
    published_value = logs['summary'].get('counters', {}).get('confirmed_nonempty')
    published = int(published_value) if published_value is not None else None
    return {
        'published_confirmed': published,
        'received_confirmed_events': len(confirmed_recv),
        'executed_or_would_execute': len(executed) + len(off_skipped),
        'executed': len(executed),
        'off_skipped': len(off_skipped),
        'skipped': len(skipped),
        'skipped_by_decision': decisions,
        'unconsumed': len(unconsumed),
        'missing_confirmed_events': (published - len(confirmed_recv)
                                     if published is not None else None),
        'note': ('event counts are receive-side snapshots; missing is descriptive and its cause '
                 'remains unproven (no queue-drop claim)'),
    }


def timing(logs: dict) -> dict:
    executed = [r for r in logs['dyn'] if r.get('event') == 'status_executed']
    off = [r for r in logs['dyn'] if r.get('event') == 'status_off_skipped']
    action = [num(r.get('post_decision_action_ms', r.get('action_ms'))) for r in executed + off]
    total_age = [num(r.get('total_age_ms')) for r in executed + off]
    pub_action = [num(r.get('publish_to_action_ms')) for r in executed + off]
    lio = [num(r.get('wall_ms')) for r in logs['runtime'] if int(r.get('lio_vio_flag', -1)) == 2]
    vio = [num(r.get('wall_ms')) for r in logs['runtime'] if int(r.get('lio_vio_flag', -1)) == 1]
    all_map = [num(r.get('wall_ms')) for r in logs['runtime']]
    res_f = {'cpu': [], 'rss': []}
    res_d = {'cpu': [], 'rss': []}
    for row in logs['resources']:
        for name, bucket in (('fastlivo', res_f), ('d5', res_d)):
            cpu = row.get(f'{name}_cpu_pct')
            rss = row.get(f'{name}_rss_kb')
            if cpu is not None and math.isfinite(float(cpu)):
                bucket['cpu'].append(float(cpu))
            if rss is not None:
                bucket['rss'].append(float(rss))
    return {
        'available': bool(logs['runtime']),
        'cleanup_post_decision_action_ms': stats(action),
        'cleanup_total_age_ms': stats(total_age),
        'publish_to_action_ms': stats(pub_action),
        'frontend_map_processing_ms': {
            'all': stats(all_map), 'lio': stats(lio), 'vio': stats(vio),
            'events': len(all_map),
            'total_ms': float(sum(all_map)) if all_map else 0.0,
            'definition': 'wall time of stateEstimationAndMapping() per synchronized package; excludes sync wait',
        },
        'census_map_ms': logs['census'].get('census_map_ms', logs['census'].get('census_ms')),
        'census_total_ms': logs['census'].get('census_total_ms'),
        'resources': {
            'fastlivo_cpu_pct': stats(res_f['cpu']),
            'fastlivo_rss_kb': stats(res_f['rss']),
            'd5_cpu_pct': stats(res_d['cpu']),
            'd5_rss_kb': stats(res_d['rss']),
        },
    }


def region_table(logs: dict) -> dict:
    return {r['name']: r for r in logs['census'].get('regions', [])}


def map_delta(off: dict, on: dict) -> dict:
    out = {}
    for name in sorted(set(off) | set(on)):
        a = off.get(name, {})
        b = on.get(name, {})
        row = {}
        for field in ('support_entries', 'main_support_entries', 'ancestor_copy_entries',
                      'incomplete_support_entries', 'cells_with_support',
                      'plane_centers_in_region', 'plane_nodes_intersecting',
                      'visual_points', 'unavailable_terminal_nodes'):
            av = a.get(field)
            bv = b.get(field)
            if av is None or bv is None:
                row[field] = {'off': av, 'on': bv, 'diff': None, 'rel': None}
            else:
                av = int(av)
                bv = int(bv)
                row[field] = {'off': av, 'on': bv, 'diff': bv - av,
                              'rel': (bv - av) / av if av else None}
        row['kind'] = b.get('kind') or a.get('kind')
        out[name] = row
    return out


def conditional_domain(off_logs: dict, off_cells: dict, on_cells: dict,
                       off_planes: list, on_planes: list) -> dict:
    """Fixed D5 conditional cell set from the OFF arm, joined to both maps."""
    cells = set()
    for r in off_logs['dyn']:
        if r.get('event') != 'status_recv' or r.get('status_state') != 'confirmed':
            continue
        flat = r.get('cells') or []
        if isinstance(flat, list):
            if flat and isinstance(flat[0], list):
                for c in flat:
                    if len(c) == 3:
                        cells.add(cell_key(*c))
            elif len(flat) % 3 == 0:
                for i in range(0, len(flat), 3):
                    cells.add(cell_key(flat[i], flat[i + 1], flat[i + 2]))

    def sum_cells(table):
        main = ancestor = incomplete = 0
        present = 0
        for c in cells:
            row = table.get(c)
            if not row:
                continue
            present += 1
            main += row.get('main_entries', 0)
            ancestor += row.get('ancestor_entries', 0)
            incomplete += row.get('incomplete_entries', 0)
        return {'cells_in_domain': len(cells), 'cells_with_support': present,
                'main_entries': main, 'ancestor_entries': ancestor,
                'incomplete_entries': incomplete,
                'support_entries': main + ancestor + incomplete}

    def plane_count(planes):
        return sum(1 for p in planes
                   if len(p.get('center', [])) == 3 and
                   cell_key(*[int(math.floor(float(v) / 0.1)) for v in p['center']]) in cells)

    off_sum = sum_cells(off_cells)
    on_sum = sum_cells(on_cells)
    available = bool(cells) and bool(off_cells) and bool(on_cells)
    if available:
        delta = {k: on_sum[k] - off_sum[k] for k in off_sum}
    else:
        delta = {k: None for k in off_sum}
        off_sum = {k: None for k in off_sum}
        on_sum = {k: None for k in on_sum}
    return {
        'available': available,
        'definition': ('union of cleanup cells in OFF-arm status_recv confirmed messages; '
                       'fixed after OFF and before ON; this is a detector-conditional domain, '
                       'not independent human truth'),
        'off': off_sum,
        'on': on_sum,
        'delta': delta,
        'planes_center_in_domain': {'off': plane_count(off_planes),
                                    'on': plane_count(on_planes),
                                    'note': 'plane centre must fall in a conditional 0.1 m cell'},
    }


def load_traj(path: Path):
    rows = []
    raw = 0
    nonfinite = 0
    if not path.is_file():
        return np.zeros((0, 4)), raw, nonfinite
    for line in path.read_text(errors='ignore').splitlines():
        parts = line.split()
        if len(parts) < 7:
            continue
        raw += 1
        try:
            vals = [float(parts[0]), float(parts[4]), float(parts[5]), float(parts[6])]
        except Exception:
            nonfinite += 1
            continue
        if not all(math.isfinite(v) for v in vals):
            nonfinite += 1
            continue
        rows.append(vals)
    return np.asarray(rows, dtype=np.float64), raw, nonfinite


def roi_alignment(off_dir: Path) -> dict:
    """Compare B1 OFF IMU trajectory with r3q0 pose-transferred positions."""
    off_traj, _, _ = load_traj(off_dir / 'fastlivo_mat_out.txt')
    if len(off_traj) < 2:
        return {'available': False, 'reason': 'B1 OFF trajectory unavailable'}
    try:
        calib = json.loads(EVAL_ROIS.read_text())['calibration']
        t_imu_lidar = np.asarray(calib['T_imu_lidar'], dtype=np.float64)
        t_lidar_camera = np.asarray(calib['T_lidar_camera'], dtype=np.float64)
        t_cam_imu = t_lidar_camera @ t_imu_lidar
    except Exception as exc:
        return {'available': False, 'reason': 'calibration unreadable: %s' % exc}
    rows = []
    for path in sorted(R3Q0.glob('*.npz')):
        try:
            with np.load(path) as d:
                rel = float(d['ts']) - BAG_START
                if not (0.0 <= rel <= 30.0):
                    continue
                pose = d['pose'].astype(np.float64)
                pos = (np.linalg.inv(pose) @ t_cam_imu)[:3, 3]
                rows.append([rel, float(pos[0]), float(pos[1]), float(pos[2])])
        except Exception:
            continue
    if len(rows) < 2:
        return {'available': False, 'reason': 'r3q0 keyframes unavailable'}
    ref = np.asarray(rows, dtype=np.float64)
    common = (ref[:, 0] >= off_traj[0, 0]) & (ref[:, 0] <= off_traj[-1, 0])
    ref = ref[common]
    if len(ref) < 2:
        return {'available': False, 'reason': 'no common time span'}
    interp = np.column_stack([np.interp(ref[:, 0], off_traj[:, 0], off_traj[:, i])
                              for i in (1, 2, 3)])
    dist = np.linalg.norm(ref[:, 1:4] - interp, axis=1)
    p95 = float(np.percentile(dist, 95))
    return {
        'available': True,
        'n': int(len(dist)),
        'p50_m': float(np.percentile(dist, 50)),
        'p95_m': p95,
        'max_m': float(dist.max()),
        'threshold_m': 0.2,
        'pass': p95 <= 0.2,
        'method': ('r3q0 keyframe T_cam_world + fixed T_cam_imu from eval_rois, '
                   'interpolated to B1 OFF relative time; check only, no ROI change'),
    }


def trajectory_engineering(off_dir: Path, on_dir: Path) -> dict:
    a, raw_a, nonfinite_a = load_traj(off_dir / 'fastlivo_mat_out.txt')
    b, raw_b, nonfinite_b = load_traj(on_dir / 'fastlivo_mat_out.txt')
    out = {
        'ate_status': 'unverified',
        'ate_rmse_m': None,
        'drift_status': 'unverified',
        'reasons': [
            '/vrpn_client_node/UGV/pose coordinate convention, rigid extrinsic and source-time coverage are not verified',
            'no independent loop-closure or static-segment reference was established for this 30 s window',
            'derived publication time is not used as truth time',
        ],
        'engineering_only': True,
    }
    if len(a) < 2 or len(b) < 2:
        out.update({'n_off': int(len(a)), 'n_on': int(len(b)),
                    'raw_rows_off': raw_a, 'raw_rows_on': raw_b,
                    'nonfinite_off': nonfinite_a, 'nonfinite_on': nonfinite_b,
                    'note': 'trajectory log unavailable'})
        return out
    common = (a[:, 0] >= max(a[0, 0], b[0, 0])) & (a[:, 0] <= min(a[-1, 0], b[-1, 0]))
    ta = a[common]
    if len(ta) < 2:
        out.update({'n_off': int(len(a)), 'n_on': int(len(b)), 'note': 'no common time span'})
        return out
    interp = np.column_stack([np.interp(ta[:, 0], b[:, 0], b[:, i]) for i in (1, 2, 3)])
    d = np.linalg.norm(ta[:, 1:4] - interp, axis=1)
    step_a = np.linalg.norm(np.diff(a[:, 1:4], axis=0), axis=1)
    step_b = np.linalg.norm(np.diff(b[:, 1:4], axis=0), axis=1)
    out.update({
        'n_off': int(len(a)), 'n_on': int(len(b)), 'n_common': int(len(ta)),
        'raw_rows_off': raw_a, 'raw_rows_on': raw_b,
        'common_time_sec': [float(ta[0, 0]), float(ta[-1, 0])],
        'position_difference_m': stats(d.tolist()),
        'endpoint_difference_m': float(d[-1]),
        'max_step_off_m': float(step_a.max()) if len(step_a) else None,
        'max_step_on_m': float(step_b.max()) if len(step_b) else None,
        'nonfinite_off': nonfinite_a,
        'nonfinite_on': nonfinite_b,
        'note': ('relative trajectory difference only; both arms are expressed in their own '
                 'camera_init session and this is not ATE, drift or a non-inferiority test'),
    })
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def off_revalidation_ok(arm_dir: Path, logs: dict) -> bool:
    """Accept only this saved OFF exit hash + resource hash, and only the
    specific resource-gate false negative.  This is not a general override."""
    exit_info = logs.get('exit') or {}
    if exit_info.get('ok'):
        return True
    rv = logs.get('revalidation')
    if not isinstance(rv, dict):
        return False
    if rv.get('schema') != 'tmr-b1-resource-revalidation-v1':
        return False
    if rv.get('original_reason') != 'FAST-LIVO2 resource samples missing':
        return False
    exit_path = arm_dir / 'exit.json'
    res_path = arm_dir / 'resource_samples.jsonl'
    if not exit_path.is_file() or not res_path.is_file():
        return False
    if rv.get('original_exit_sha256') != sha256_file(exit_path):
        return False
    if rv.get('resource_samples_sha256') != sha256_file(res_path):
        return False
    for key in ('resource_gate_pass', 'all_other_gates_pass', 'accepted_for_pair'):
        if rv.get(key) is not True:
            return False
    samples = logs.get('resources', [])
    actual = {
        'fastlivo_pid_rows': sum(1 for s in samples if s.get('fastlivo_pid')),
        'fastlivo_rss_rows': sum(1 for s in samples if s.get('fastlivo_rss_kb') is not None),
        'fastlivo_cpu_n': sum(1 for s in samples
                              if s.get('fastlivo_cpu_pct') is not None
                              and math.isfinite(float(s.get('fastlivo_cpu_pct')))),
        'd5_pid_rows': sum(1 for s in samples if s.get('d5_pid')),
        'd5_rss_rows': sum(1 for s in samples if s.get('d5_rss_kb') is not None),
        'd5_cpu_n': sum(1 for s in samples
                         if s.get('d5_cpu_pct') is not None
                         and math.isfinite(float(s.get('d5_cpu_pct')))),
    }
    for key, value in actual.items():
        if int(rv.get(key, -1)) != value:
            return False
    return True


def validate_pair(root: Path, off: dict, on: dict) -> dict:
    errors = []
    warnings = []
    required = {
        'commands.json', 'exit.json', 'census.json', 'census.json.cells.jsonl',
        'census.json.planes.jsonl', 'census.json.vio_cells.jsonl',
        'dyn_cleanup.jsonl', 'node_summary.json', 'runtime.jsonl',
        'resource_samples.jsonl',
    }
    for arm, logs in (('off', off), ('on', on)):
        arm_dir = root / arm
        missing = sorted(name for name in required if not (arm_dir / name).is_file())
        if missing:
            errors.append('%s missing: %s' % (arm, ', '.join(missing)))
        exit_info = logs.get('exit') or {}
        if not exit_info.get('ok'):
            # The only allowed exception is this saved OFF resource-gate false
            # negative, bound to the exact exit/resource hashes and verified
            # counts.  ON has no such exception.
            if arm == 'off' and off_revalidation_ok(arm_dir, logs):
                warnings.append('off exit.ok=false accepted only via exact resource revalidation')
            else:
                errors.append('%s exit.json ok is not true' % arm)
        census = logs.get('census') or {}
        commands = logs.get('commands') or {}
        if str(census.get('census_rois_ok')).lower() != 'true':
            errors.append('%s census_rois_ok is not true' % arm)
        if str(census.get('apply')).lower() != str(commands.get('apply')).lower():
            errors.append('%s census apply does not match commands' % arm)
        names = {r.get('name') for r in census.get('regions', [])}
        if names != REQUIRED_REGION_NAMES:
            errors.append('%s regions %r != required %r' % (arm, sorted(names), sorted(REQUIRED_REGION_NAMES)))
        required_fields = ('support_entries', 'main_support_entries', 'ancestor_copy_entries',
                           'incomplete_support_entries', 'cells_with_support',
                           'plane_centers_in_region', 'plane_nodes_intersecting',
                           'visual_points', 'unavailable_terminal_nodes',
                           'planes_on_unavailable_terminal_nodes')
        for region in census.get('regions', []):
            absent = [f for f in required_fields if f not in region]
            if absent:
                errors.append('%s %s missing fields: %s' % (arm, region.get('name'), ', '.join(absent)))
        started = exit_info.get('started_unix')
        if started is not None and float(census.get('census_unix', 0.0)) < float(started):
            errors.append('%s census is older than the attempt' % arm)
        for key in ('cloud_publish_count', 'map_processing_count'):
            if int(census.get(key, 0)) <= 0:
                errors.append('%s census %s is zero' % (arm, key))
        for key in ('started_lidar_stamp', 'last_source_stamp'):
            if float(census.get(key, 0.0)) <= 0.0:
                errors.append('%s census %s is missing' % (arm, key))
        if int((census.get('totals') or {}).get('nodes', 0)) <= 0:
            errors.append('%s census totals.nodes is zero' % arm)
        if census.get('census_total_ms') is None:
            errors.append('%s census_total_ms missing' % arm)
        counters = (logs.get('summary') or {}).get('counters', {})
        if int(counters.get('cloud_messages', 0)) <= 0:
            errors.append('%s D5 cloud_messages is zero' % arm)
        if int(counters.get('processed', 0)) <= 0:
            errors.append('%s D5 processed is zero' % arm)
        if int(counters.get('core_errors', 0)) != 0:
            errors.append('%s D5 core_errors is nonzero' % arm)
        if int(counters.get('publish_errors', 0)) != 0:
            errors.append('%s D5 publish_errors is nonzero' % arm)
        if not (arm_dir / 'runtime.jsonl').is_file() or \
                not any(line.strip() for line in (arm_dir / 'runtime.jsonl').read_text().splitlines()):
            errors.append('%s runtime.jsonl is empty' % arm)
        samples = logs.get('resources', [])
        if not any(s.get('fastlivo_pid') and s.get('fastlivo_rss_kb') is not None for s in samples):
            errors.append('%s FAST-LIVO2 resource samples missing' % arm)
        if not any(s.get('d5_pid') and s.get('d5_rss_kb') is not None for s in samples):
            errors.append('%s D5 resource samples missing' % arm)
        if not (arm_dir / 'fastlivo_mat_out.txt').is_file():
            warnings.append('%s fastlivo_mat_out.txt missing; localization/ROI alignment unavailable' % arm)

    off_c = off.get('census') or {}
    on_c = on.get('census') or {}
    try:
        start_delta = abs(float(off_c['started_lidar_stamp']) - float(on_c['started_lidar_stamp']))
        end_delta = abs(float(off_c['last_source_stamp']) - float(on_c['last_source_stamp']))
    except Exception:
        start_delta = end_delta = None
        errors.append('source watermarks missing for pair comparison')
    if start_delta is not None and start_delta > 0.1:
        errors.append('pair started_lidar_stamp delta %.3f s > 0.1 s' % start_delta)
    if end_delta is not None and end_delta > 0.1:
        errors.append('pair last_source_stamp delta %.3f s > 0.1 s' % end_delta)
    try:
        off_cloud = int(off_c.get('cloud_publish_count', 0))
        on_cloud = int(on_c.get('cloud_publish_count', 0))
        cloud_ratio = (max(off_cloud, on_cloud) / min(off_cloud, on_cloud)
                       if min(off_cloud, on_cloud) > 0 else None)
        if cloud_ratio is None or not (0.5 <= cloud_ratio <= 2.0):
            errors.append('pair cloud_publish_count ratio %r outside [0.5, 2.0]' % cloud_ratio)
        off_map = int(off_c.get('map_processing_count', 0))
        on_map = int(on_c.get('map_processing_count', 0))
        map_ratio = (max(off_map, on_map) / min(off_map, on_map)
                     if min(off_map, on_map) > 0 else None)
        if map_ratio is None or not (0.5 <= map_ratio <= 2.0):
            errors.append('pair map_processing_count ratio %r outside [0.5, 2.0]' % map_ratio)
    except Exception:
        cloud_ratio = map_ratio = None
        off_cloud = on_cloud = off_map = on_map = None
        errors.append('coverage counters missing for pair comparison')
    return {
        'valid': not errors,
        'errors': errors,
        'warnings': warnings,
        'off_resource_revalidation': off.get('revalidation'),
        'watermarks': {
            'started_lidar_stamp': [off_c.get('started_lidar_stamp'), on_c.get('started_lidar_stamp')],
            'last_source_stamp': [off_c.get('last_source_stamp'), on_c.get('last_source_stamp')],
            'start_delta_s': start_delta,
            'end_delta_s': end_delta,
            'cloud_publish_count': [off_cloud, on_cloud],
            'cloud_ratio': cloud_ratio,
            'map_processing_count': [off_map, on_map],
            'map_ratio': map_ratio,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=str(DEFAULT_ROOT))
    args = ap.parse_args()
    root = Path(args.root)
    off_dir, on_dir = root / 'off', root / 'on'
    off, on = arm_logs(off_dir), arm_logs(on_dir)
    validation = validate_pair(root, off, on)
    out_dir = root / 'analysis'
    out_dir.mkdir(parents=True, exist_ok=True)
    if not validation['valid']:
        result = {'schema': 'tmr-b1-analysis-v1', 'root': str(root),
                  'valid': False, 'validation': validation,
                  'note': 'required artifacts/watermarks invalid; no conclusion table emitted'}
        (out_dir / 'analysis.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
        (out_dir / 'summary.md').write_text(
            '# SVC-B1 成对分析：不可分析\n\n'
            '本对运行未通过必需产物/源水位/覆盖率门，未生成三项结论表。\n\n'
            + '\n'.join('- ' + e for e in validation['errors']) + '\n')
        print(json.dumps({'analysis': str(out_dir / 'analysis.json'), 'valid': False,
                          'errors': validation['errors']}, indent=2))
        raise SystemExit(1)
    off_regions = region_table(off)
    person_off_support = sum(int(r.get('support_entries', 0))
                             for name, r in off_regions.items()
                             if r.get('kind') == 'person_independent')
    alignment = roi_alignment(off_dir)
    person_domain_usable = bool(alignment.get('available') and alignment.get('pass'))
    result = {
        'schema': 'tmr-b1-analysis-v1',
        'root': str(root),
        'valid': True,
        'validation': validation,
        'off_commands': load_json(off_dir / 'commands.json', {}),
        'on_commands': load_json(on_dir / 'commands.json', {}),
        'd5': {
            'off': off['summary'].get('counters', {}),
            'on': on['summary'].get('counters', {}),
        },
        'ledger': {'off': ledger(off), 'on': ledger(on)},
        'timing': {'off': timing(off), 'on': timing(on)},
        'map_census': {
            'off_totals': off['census'].get('totals', {}),
            'on_totals': on['census'].get('totals', {}),
            'regions': map_delta(off_regions, region_table(on)),
            'roi_testability': {
                'off_person_support_entries': person_off_support,
                'testable': person_off_support > 0,
                'person_domain_kind': 'conditional_human_label_sphere',
                'person_domain_usable': person_domain_usable,
                'roi_alignment': alignment,
                'note': ('person domains are human-label, pose-transferred spheres; they are '
                         'independent of D5 but not a real 3D person truth. If alignment fails, '
                         'only the D5 conditional domain remains usable.'),
            },
            'static_sentinel_is_not_a_score': True,
        },
        'conditional_d5_domain': conditional_domain(
            off, off['cells'], on['cells'], off['planes'], on['planes']),
        'localization': trajectory_engineering(off_dir, on_dir),
    }
    (out_dir / 'analysis.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    lines = ['# SVC-B1 成对分析（自动生成）', '',
             '本文件由 `scripts/tm_fast_livo_cleanup_b1_analyze.py` 生成；只读取两臂产物。', '',
             '## 事项状态', '']
    lines.append('- 地图 census：可计算；人物条件球域与静态哨兵均在 `map_census.regions`。')
    rt = result['map_census']['roi_testability']
    lines.append('- 人物域可检验性：OFF 支持条目 %d，%s；类型 `%s`，可用=%s。' % (
        rt['off_person_support_entries'], '可检验' if rt['testable'] else '不可检验/空间对齐不合格',
        rt['person_domain_kind'], rt['person_domain_usable']))
    al = rt['roi_alignment']
    lines.append('- ROI 对齐检查：available=%s，p95=%s m，阈值 0.2 m，pass=%s。' % (
        al.get('available'), al.get('p95_m'), al.get('pass')))
    lines.append('- D5 条件域：可计算，但属于检测器条件域，不是独立真值。')
    lines.append('- 定位：**未验证**；未计算 ATE/漂移，原因见 `localization.reasons`。')
    lines.append('- 运行时间：见 `timing`，含 action、front-end processing、census 导出与 CPU/RSS。')
    lines += ['', '## 账本', '',
              '| 臂 | published confirmed | received | executed/would | skipped | missing |',
              '| --- | ---: | ---: | ---: | ---: | ---: |']
    for arm in ('off', 'on'):
        l = result['ledger'][arm]
        lines.append('| %s | %d | %d | %d | %d | %d |' % (
            arm, l['published_confirmed'], l['received_confirmed_events'],
            l['executed_or_would_execute'], l['skipped'], l['missing_confirmed_events']))
    lines += ['', '## 地图 census 变化（ON - OFF）', '',
              '主指标用 `main_support_entries`；`support_entries` 是含祖先副本和不完整支持的总条目。'
              '不可得终端节点及其可观测平面在 `analysis.json` 的 `unavailable_terminal_nodes` / '
              '`planes_on_unavailable_terminal_nodes` 单列，不并入 0 点；平面中心是节点平面计数，'
              '不是人物点数。', '',
              '| 区域 | 总条目 | 主支持 | 祖先副本 | 不完整 | 平面中心 | VIO 点 |',
              '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for name, row in result['map_census']['regions'].items():
        lines.append('| %s | %+d | %+d | %+d | %+d | %+d | %+d |' % (
            name, row['support_entries']['diff'], row['main_support_entries']['diff'],
            row['ancestor_copy_entries']['diff'], row['incomplete_support_entries']['diff'],
            row['plane_centers_in_region']['diff'], row['visual_points']['diff']))
    cond = result['conditional_d5_domain']
    lines += ['', '## D5 条件域（非独立真值）', '']
    if not cond.get('available'):
        lines.append('条件域不可用：OFF confirmed cells 或两臂 cell 导出缺失。')
    else:
        lines += ['| 臂 | 域内 cell | 有支持 cell | 主支持条目 | 祖先副本 | 不完整 |',
                  '| --- | ---: | ---: | ---: | ---: | ---: |']
        for arm in ('off', 'on'):
            c = cond[arm]
            lines.append('| %s | %d | %d | %d | %d | %d |' % (
                arm, c['cells_in_domain'], c['cells_with_support'],
                c['main_entries'], c['ancestor_entries'], c['incomplete_entries']))
    lines += ['', '## 运行时间（ms）', '',
              '| 臂 | post-decision action p50/p95/max | front-end all p50/p95/max | total front-end ms | census map/total ms |',
              '| --- | --- | --- | ---: | ---: |']
    for arm in ('off', 'on'):
        t = result['timing'][arm]
        a, f = t['cleanup_post_decision_action_ms'], t['frontend_map_processing_ms']['all']
        lines.append('| %s | %s/%s/%s | %s/%s/%s | %.3f | %s/%s |' % (
            arm, a['p50'], a['p95'], a['max'], f['p50'], f['p95'], f['max'],
            t['frontend_map_processing_ms']['total_ms'],
            t['census_map_ms'], t['census_total_ms']))
    lines += ['', '## 定位', '',
              '- 状态：%s；ATE：%s；漂移：%s。' % (
                  result['localization']['ate_status'],
                  result['localization']['ate_rmse_m'],
                  result['localization']['drift_status']),
              '- 仅报告工程轨迹差异：`%s`。' % json.dumps(
                  result['localization'].get('position_difference_m'), ensure_ascii=False),
              '', '> 不能把两轨迹接近、起终点距离或正常退出解释为无定位伤害。']
    (out_dir / 'summary.md').write_text('\n'.join(lines) + '\n')
    print(json.dumps({'analysis': str(out_dir / 'analysis.json'),
                      'summary': str(out_dir / 'summary.md')}, indent=2))


if __name__ == '__main__':
    main()
