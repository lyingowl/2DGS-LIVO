#!/usr/bin/env python3
"""B2-R R2 analysis: six 30 s runs on the fixed M3 common reference.

For each run this reads the frozen endpoint census, the exported real main
support XYZ, the existing plane centre/normal/node footprint, the source-time
LIO trajectory and the original VRPN truth.  It never uses one arm to choose a
region and never treats an infinite plane as a static-surface match.

The common reference frame is the B1 OFF `camera_init`, the same frame used by
M3.  Each new run is aligned with poses from before its first real deletion only
(Umeyama SE(3), rotation+translation, no scale).  No ICP or fit on the person or
final map is used.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tm_b2_map_pilot as base  # noqa: E402
import tm_b2_m3 as m3  # noqa: E402

R30 = REPO / 'output/s6/tmr_preflight/b2_r30'
M3 = REPO / 'output/s6/tmr_preflight/b2_m3'
LOC = REPO / 'output/s6/tmr_preflight/b2_prepare/localization'
B1 = REPO / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
OUT = R30
CELL = 0.1
MARGIN = 0.2
PATCH_RAD = 2
PATCH_MIN_VALID = 23
TOL = 0.05
# Conservative guard band below the first executed deletion's source time.
POSE_MARGIN_S = 0.10
RUNS = ('off1', 'on1', 'off2', 'on2', 'off3', 'on3')
ARM = {r: ('on' if r.startswith('on') else 'off') for r in RUNS}
BAG_START = float(json.loads(
    (LOC / 'ape_summary.json').read_text(encoding='utf-8'))['bag_start_unix'])


# ---------------------------------------------------------------------------
# small numeric helpers (same definitions as the B2-L report)
# ---------------------------------------------------------------------------
def umeyama_se3(est_xyz: np.ndarray, ref_xyz: np.ndarray):
    x = np.asarray(est_xyz, dtype=float)
    y = np.asarray(ref_xyz, dtype=float)
    xm = x.mean(axis=0)
    ym = y.mean(axis=0)
    xc = x - xm
    yc = y - ym
    cov = (yc.T @ xc) / float(len(x))
    u, _, vt = np.linalg.svd(cov)
    s = np.eye(3)
    if np.linalg.det(u) * np.linalg.det(vt) < 0.0:
        s[2, 2] = -1.0
    rot = u @ s @ vt
    trans = ym - rot @ xm
    return rot, trans


def match_nearest(est_times, gt_times, tol):
    idx = np.searchsorted(gt_times, est_times)
    idx = np.clip(idx, 1, len(gt_times) - 1)
    left = np.abs(gt_times[idx - 1] - est_times)
    right = np.abs(gt_times[idx] - est_times)
    nearest = np.where(left <= right, idx - 1, idx)
    dt = est_times - gt_times[nearest]
    ok = np.abs(dt) <= tol
    return nearest, dt, ok


def metrics(values):
    a = np.asarray(values, dtype=float)
    if a.size == 0:
        return {'n': 0}
    return {
        'n': int(a.size), 'median': float(np.median(a)),
        'mean': float(a.mean()), 'p95': float(np.percentile(a, 95)),
        'std': float(a.std()), 'min': float(a.min()), 'max': float(a.max()),
    }


def rotation_angle(R):
    v = (np.trace(R) - 1.0) / 2.0
    return float(math.acos(max(-1.0, min(1.0, v))))


def euler_to_R(roll, pitch, yaw):
    # Same degrees -> quaternion -> R convention as the B2-L TUM export.
    r = math.radians(float(roll))
    p = math.radians(float(pitch))
    y = math.radians(float(yaw))
    cr, sr = math.cos(r / 2.0), math.sin(r / 2.0)
    cp, sp = math.cos(p / 2.0), math.sin(p / 2.0)
    cy, sy = math.cos(y / 2.0), math.sin(y / 2.0)
    qx = sr * cp * cy - cr * sp * sy
    qy = cr * sp * cy + sr * cp * sy
    qz = cr * cp * sy - sr * sp * cy
    qw = cr * cp * cy + sr * sp * sy
    return base.quat_to_R(np.array([qx, qy, qz, qw]))


def split_lio_vio(rows):
    lio, vio = [], []
    i = 0
    while i < len(rows):
        key = round(float(rows[i, 0]), 6)
        group = [rows[i]]
        j = i + 1
        while j < len(rows) and round(float(rows[j, 0]), 6) == key:
            group.append(rows[j])
            j += 1
        if len(group) > 2:
            raise RuntimeError('unexpected >2 rows at %.6f' % key)
        lio.append(group[0])
        if len(group) == 2:
            vio.append(group[1])
        i = j
    return np.asarray(lio, dtype=float), np.asarray(vio, dtype=float)


def jsonl(path: Path):
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def _jsonable(obj):
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, np.generic):
        return obj.item()
    raise TypeError('not JSON serializable: %r' % type(obj))


def write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True,
                               default=_jsonable) + '\n', encoding='utf-8')


def write_csv(path: Path, rows: List[dict], fields: Sequence[str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, '') for k in fields})


# ---------------------------------------------------------------------------
# reference sets from M3 (not changed)
# ---------------------------------------------------------------------------
def load_reference():
    per_cell = list(csv.DictReader(open(M3 / 'tables/per_cell.csv', encoding='utf-8')))
    free = [r for r in per_cell if r['status'] == 'free']
    free_keys_list = [tuple(int(float(r[k])) for k in
                            ('cell_key_x', 'cell_key_y', 'cell_key_z')) for r in free]
    free_keys = set(free_keys_list)
    free_centers = np.array([[float(r['center_x']), float(r['center_y']),
                              float(r['center_z'])] for r in free], dtype=float)
    static_cells = [tuple(int(float(r[k])) for k in
                          ('cell_key_x', 'cell_key_y', 'cell_key_z'))
                    for r in csv.DictReader(
                        open(M3 / 'tables/static_reference_cells.csv', encoding='utf-8'))]
    ref_traj = base.Trajectory(LOC / 'b1_off_lio_recovered_source.tum')
    # Recompute the M3 endpoints from the exact depth patch and the same OFF
    # pose, rather than rounding the pixel through the witness CSV.  This is
    # the only way the 390-endpoint / 327-cell reference is reproduced exactly.
    cand = np.load(M3 / 'tables/candidate_cells.npy')
    centers = (cand + 0.5) * CELL
    source = m3.read_source(M3.parent / 'b2_prepare/annotation')
    endpoints = []
    for rel in m3.DEFAULT_FRAMES:
        t = float(source[float(rel)]['header_stamp_unix']) + base.IMG_TIME_OFFSET
        if t < float(ref_traj.a[0, 0]) or t > float(ref_traj.a[-1, 0]):
            raise RuntimeError('static witness pose outside reference trajectory')
        p, R, _dt, _ = ref_traj.interp(t)
        dep = m3.load_depth(M3 / 'cache/depth' / ('dep_%05.2f.png' % rel))
        ev = m3.evaluate_frame(dep, p, R, centers)
        idx = np.nonzero(ev['good'])[0]
        Pw = base.pixel_to_world(ev['u'][idx], ev['v'][idx], ev['med'][idx], p, R)
        for row, (u, v, d) in enumerate(zip(ev['u'][idx], ev['v'][idx], ev['med'][idx])):
            endpoints.append({
                'frame_rel_s': float(rel), 'img_time_unix': t,
                'pixel_u': float(u), 'pixel_v': float(v),
                'depth_m': float(d),
                'x': float(Pw[row, 0]), 'y': float(Pw[row, 1]),
                'z': float(Pw[row, 2]),
            })
    ep = np.array([[e['x'], e['y'], e['z']] for e in endpoints], dtype=float)
    ep_keys = np.floor(ep / CELL).astype(np.int64)
    uniq = {tuple(int(x) for x in k) for k in ep_keys}
    if len(free_keys) != 181 or len(static_cells) != 327 or len(uniq) != 327:
        raise RuntimeError('M3 reference mismatch: free=%d static_cells=%d static_xyz=%d'
                           % (len(free_keys), len(static_cells), len(uniq)))
    if len(endpoints) != 390:
        raise RuntimeError('M3 static endpoint count %d != 390' % len(endpoints))
    return {
        'free_keys': free_keys, 'free_keys_list': free_keys_list,
        'free_centers': free_centers,
        'static_cells': set(static_cells), 'endpoints': endpoints,
        'endpoint_xyz': ep, 'ref_traj': ref_traj,
    }


# ---------------------------------------------------------------------------
# run products
# ---------------------------------------------------------------------------
def first_deletion_clocks(run_dir: Path) -> Optional[dict]:
    """First executed deletion in both clocks, bound to its cloud source time.

    ``playback_rel_s`` is ``publish_unix - run_window.bag_start_unix``: the
    wall-clock basis used only by the 0-6 s deletion windows.
    ``source_rel_s`` is the bag source stamp of the cloud whose ``header_seq``
    equals the executed deletion's ``header_seq``, minus the source bag start.
    That cloud is the frame the cleanup decision was bound to; the mutation
    lands ~1.5 ms after the status receive.  A 0.10 s margin below it therefore
    stays before the delete even if the binding is one status round late.
    """
    run_dir = Path(run_dir)
    clouds = {}
    first = None
    for d in jsonl(run_dir / 'dyn_cleanup.jsonl'):
        ev = d.get('event')
        if ev == 'cloud_published':
            clouds[str(d.get('header_seq'))] = d
        elif ev == 'status_executed' and first is None:
            if (int(float(d.get('lio_points_removed', 0))) > 0 or
                    int(float(d.get('vio_points_removed', 0))) > 0):
                first = d
    if first is None:
        return None
    seq = str(first.get('header_seq'))
    cloud = clouds.get(seq)
    if cloud is None or cloud.get('source_stamp') in (None, ''):
        raise RuntimeError(
            '%s: first executed deletion header_seq %s has no cloud_published '
            'source_stamp; refusing to fall back to the playback clock for '
            'pose alignment' % (run_dir.name, seq))
    src_stamp = float(cloud['source_stamp'])
    window = json.loads((run_dir / 'run_window.json').read_text(encoding='utf-8'))
    bag_start = float(window['bag_start_unix'])
    pub_rel = None
    key = first.get('status_publish_call_mono_ns')
    for d in jsonl(run_dir / 'node_frames.jsonl'):
        if str(d.get('status_publish_call_mono_ns')) == str(key) and d.get('publish_unix'):
            pub_rel = float(d['publish_unix']) - bag_start
            break
    return {
        'header_seq': seq,
        'header_ts': float(first.get('header_ts', 0.0)),
        'cloud_source_stamp': src_stamp,
        'source_rel_s': src_stamp - BAG_START,
        'playback_rel_s': pub_rel,
        'playback_minus_source_s': None if pub_rel is None else pub_rel - (src_stamp - BAG_START),
        'binding': 'status_executed.header_seq -> cloud_published.source_stamp',
    }


def load_run(name: str) -> dict:
    run_dir = OUT / name
    census = json.loads((run_dir / 'census.json').read_text(encoding='utf-8'))
    roles = defaultdict(list)
    for d in jsonl(run_dir / 'census.json.points.jsonl'):
        roles[d['role']].append((float(d['point'][0]), float(d['point'][1]),
                                 float(d['point'][2])))
    planes = []
    for d in jsonl(run_dir / 'census.json.planes.jsonl'):
        planes.append({
            'center': np.array([float(x) for x in d['center']]),
            'normal': np.array([float(x) for x in d['normal']]),
            'node_center': np.array([float(x) for x in d['node_center']]),
            'node_half': float(d['node_half']),
        })
    rows = np.loadtxt(str(run_dir / 'fastlivo_mat_out.txt'))
    if rows.ndim == 1:
        rows = rows[None, :]
    lio, _vio = split_lio_vio(rows)
    t0 = float(census['started_lidar_stamp'])
    source = t0 + lio[:, 0]
    runtime = []
    for d in jsonl(run_dir / 'runtime.jsonl'):
        runtime.append(float(d['wall_ms']))
    cleanup = []
    removed_lio = removed_vio = 0
    executed = 0
    for d in jsonl(run_dir / 'dyn_cleanup.jsonl'):
        if d.get('event') == 'status_executed':
            executed += 1
            cleanup.append(float(d.get('action_ms', 0.0)))
            removed_lio += int(float(d.get('lio_points_removed', 0)))
            removed_vio += int(float(d.get('vio_points_removed', 0)))
    d5 = {}
    d5_path = run_dir / 'node_summary.json'
    if d5_path.is_file():
        d5 = json.loads(d5_path.read_text(encoding='utf-8'))
    window = json.loads((run_dir / 'run_window.json').read_text(encoding='utf-8'))
    return {
        'name': name, 'arm': ARM[name], 'dir': str(run_dir),
        'census': census, 'roles': {k: np.array(v, dtype=float) for k, v in roles.items()},
        'planes': planes, 'lio': lio, 'source': source,
        't0': t0, 'bag_start': BAG_START,
        'playback_start_unix': float(window['bag_start_unix']),
        'runtime_ms': np.array(runtime, dtype=float),
        'cleanup_ms': np.array(cleanup, dtype=float),
        'executed': executed, 'removed_lio': removed_lio, 'removed_vio': removed_vio,
        'd5': d5,
    }


def align_run(run: dict, ref_traj, cutoff_abs: float):
    ref = ref_traj.a
    mask = run['source'] <= cutoff_abs
    src = run['source'][mask]
    xyz = run['lio'][mask, 4:7]
    idx, dt, ok = match_nearest(src, ref[:, 0], 0.01)
    if int(ok.sum()) < 10:
        raise RuntimeError('%s: only %d pre-deletion pose pairs' % (run['name'], int(ok.sum())))
    est = xyz[ok]
    refp = ref[idx[ok], 1:4]
    run_lio = run['lio'][mask]

    # Full-SE(3) relation from attitude too.  Position-only Umeyama is
    # under-constrained on this short near-straight segment: it differs by
    # ~25 deg about the direction of travel for two runs yet fits positions
    # almost equally well.  Rotation averaging over the same pre-deletion pairs
    # is the physical initial-frame relation.
    rel = [base.quat_to_R(ref[idx[j], 4:8]) @
           euler_to_R(*run_lio[j, 1:4]).T for j in np.nonzero(ok)[0]]
    S = sum(rel)
    u, _s, vt = np.linalg.svd(S)
    rot = u @ np.diag([1.0, 1.0, np.linalg.det(u @ vt)]) @ vt
    ts = np.array([refp[k] - rot @ est[k] for k in range(len(est))])
    trans = ts.mean(axis=0)
    aligned = est @ rot.T + trans
    resid = np.linalg.norm(aligned - refp, axis=1)
    spread = [math.degrees(rotation_angle(rot.T @ R)) for R in rel]

    rot_pos, trans_pos = umeyama_se3(est, refp)
    resid_pos = np.linalg.norm(est @ rot_pos.T + trans_pos - refp, axis=1)

    # direct first-pose relation (a single sample of the same constant frame)
    i = int(np.nonzero(ok)[0][0])
    R_ref0 = base.quat_to_R(ref[idx[i], 4:8])
    R_run0 = euler_to_R(*run_lio[i, 1:4])
    R_init = R_ref0 @ R_run0.T
    t_init = refp[0] - R_init @ est[0]
    return {
        'method': 'attitude-average SE(3) on pre-deletion same-source LIO poses; no scale',
        'n_pose_pairs': int(ok.sum()),
        'cutoff_abs_source_unix': cutoff_abs,
        'cutoff_source_rel_s': cutoff_abs - run['bag_start'],
        'source_rel_window_s': [float(src[ok][0] - run['bag_start']),
                                float(src[ok][-1] - run['bag_start'])],
        'pair_dt_ms': metrics(np.abs(dt[ok]) * 1000.0),
        'rotation_est_to_ref': rot.tolist(), 'translation': trans.tolist(),
        'residual_m': metrics(resid),
        'pose_rotation_spread_deg': metrics(spread),
        'position_only_umeyama': {
            'rotation': rot_pos.tolist(), 'translation': trans_pos.tolist(),
            'rotation_angle_deg_vs_attitude_fit': math.degrees(
                rotation_angle(rot_pos.T @ rot)),
            'residual_m': metrics(resid_pos),
            'note': ('position-only rotation is weakly constrained on the short '
                     'near-straight segment and is not used for map scoring'),
        },
        'initial_pose_relation': {
            'rotation': R_init.tolist(), 'translation': t_init.tolist(),
            'rotation_angle_deg_vs_fit': math.degrees(rotation_angle(R_init.T @ rot)),
            'translation_diff_m_vs_fit': float(np.linalg.norm(t_init - trans)),
        },
    }, rot, trans


def keys_array(P: np.ndarray):
    return np.floor(P / CELL).astype(np.int64)


def in_key_set(P: np.ndarray, keys: set):
    if len(P) == 0:
        return np.zeros(0, dtype=bool)
    k = keys_array(P)
    return np.array([tuple(int(x) for x in row) in keys for row in k], dtype=bool)


def roi_metrics(run: dict, rot, trans, ref: dict):
    main = run['roles'].get('main', np.zeros((0, 3)))
    anc = run['roles'].get('ancestor', np.zeros((0, 3)))
    Pc = (rot @ main.T).T + trans if len(main) else main
    Ac = (rot @ anc.T).T + trans if len(anc) else anc
    mask = in_key_set(Pc, ref['free_keys'])
    roi_pts = Pc[mask]
    roi_keys = {tuple(int(x) for x in row) for row in keys_array(roi_pts)} if len(roi_pts) else set()
    anc_keys = {tuple(int(x) for x in row) for row in keys_array(Ac)
                if tuple(int(x) for x in row) in ref['free_keys']} if len(Ac) else set()
    anc_only = anc_keys - roi_keys

    centers = np.array([((rot @ np.array(c)) + trans) for c in
                        ([p['center'] for p in run['planes']])]) if run['planes'] else np.zeros((0, 3))
    plane_cells = set()
    if len(centers):
        # M3 convention: a candidate cell is plane-covered when its centre is
        # within 0.1 m of an existing plane centre (not a NN surface distance).
        d = np.linalg.norm(ref['free_centers'][:, None, :] - centers[None, :, :], axis=2)
        plane_cells = {ref['free_keys_list'][i]
                       for i in np.nonzero(d.min(axis=1) <= 0.1)[0]}
    return {
        'main_points_roi': int(len(roi_pts)),
        'main_cells_roi': len(roi_keys),
        'ancestor_only_cells_roi': len(anc_only),
        'plane_cells_roi': len(plane_cells),
        'plane_centers_common': int(len(centers)),
        'main_cells_set': roi_keys,
        'ancestor_only_cells_set': anc_only,
        'plane_cells_set': plane_cells,
        'roi_points': roi_pts,
    }


def point_level_free(run: dict, rot, trans, ref: dict, roi: dict):
    pts = roi['roi_points']
    if len(pts) == 0:
        return {'roi_points': 0, 'free_evidence_points': 0, 'free_evidence_cells': 0}
    source = m3.read_source(M3.parent / 'b2_prepare/annotation')
    free_point = np.zeros(len(pts), dtype=bool)
    best_margin = np.full(len(pts), -np.inf)
    n_evidence_frames = np.zeros(len(pts), dtype=int)
    for rel in m3.DEFAULT_FRAMES:
        t = float(source[float(rel)]['header_stamp_unix']) + base.IMG_TIME_OFFSET
        p, R, _dt, _ = ref['ref_traj'].interp(t)
        dep_path = M3 / 'cache/depth' / ('dep_%05.2f.png' % rel)
        if not dep_path.is_file():
            continue
        dep = cv2.imread(str(dep_path), cv2.IMREAD_UNCHANGED)
        if dep is None:
            continue
        dep = dep.astype(np.float64) * 0.001
        Pc = base.world_to_cam(pts, p, R)
        u, v, z = base.project(Pc)
        ui = np.round(u).astype(np.int64)
        vi = np.round(v).astype(np.int64)
        inside = ((z > 0.3) & (z < 12.0) & (ui >= PATCH_RAD) & (ui < 640 - PATCH_RAD) &
                  (vi >= PATCH_RAD) & (vi < 480 - PATCH_RAD))
        for i in np.nonzero(inside)[0]:
            patch = dep[vi[i] - PATCH_RAD:vi[i] + PATCH_RAD + 1,
                        ui[i] - PATCH_RAD:ui[i] + PATCH_RAD + 1]
            valid = patch[(patch > 0.3) & (patch < 12.0)]
            if valid.size >= PATCH_MIN_VALID:
                margin = float(valid.min()) - float(z[i])
                best_margin[i] = max(best_margin[i], margin)
                if margin >= MARGIN:
                    free_point[i] = True
                    n_evidence_frames[i] += 1
    seen = np.isfinite(best_margin)
    cells = {tuple(int(x) for x in row) for row in keys_array(pts[free_point])}
    return {'roi_points': int(len(pts)),
            'free_evidence_points': int(free_point.sum()),
            'free_evidence_cells': len(cells),
            'points_with_valid_witness': int(seen.sum()),
            'best_margin_m': metrics(best_margin[seen]),
            'evidence_frames_max': int(n_evidence_frames.max()) if len(pts) else 0,
            'free_evidence_cell_set': cells}


def static_metrics(run: dict, rot, trans, ref: dict):
    ep_common = ref['endpoint_xyz']
    # Move endpoints into the run's own frame; rigid motion preserves distance.
    ep_run = (rot.T @ (ep_common - trans).T).T
    planes = run['planes']
    n_plane = len(planes)
    valid = np.zeros(len(ep_run), dtype=bool)
    dist = np.full(len(ep_run), np.nan)
    if n_plane:
        centers = np.array([p['center'] for p in planes])
        normals = np.array([p['normal'] for p in planes])
        half = np.array([p['node_half'] for p in planes])
        ncenter = np.array([p['node_center'] for p in planes])
        for i, p in enumerate(ep_run):
            inside = np.all(np.abs(p[None, :] - ncenter) <= half[:, None] + 1e-6, axis=1)
            if not np.any(inside):
                continue
            valid[i] = True
            d = np.abs(np.einsum('ij,ij->i', normals[inside], p[None, :] - centers[inside]))
            dist[i] = float(np.min(d))
    main = run['roles'].get('main', np.zeros((0, 3)))
    if len(main):
        from scipy.spatial import cKDTree
        tree = cKDTree(main)
        near, _ = tree.query(ep_run, k=1)
    else:
        near = np.full(len(ep_run), np.inf)
    out = {
        'endpoints': int(len(ep_run)),
        'plane_valid_endpoints': int(valid.sum()),
        'plane_missing_endpoints': int((~valid).sum()),
        'plane_distance_valid_m': metrics(dist[valid]),
        'support_distance_all_m': metrics(near),
        'coverage': {},
        'plane_valid_mask': valid,
        'plane_distance': dist,
        'support_distance': near,
    }
    for tau in (0.05, 0.1, 0.2):
        out['coverage']['plane_%.2f' % tau] = int(np.sum(valid & (dist <= tau)))
        out['coverage']['support_%.2f' % tau] = int(np.sum(near <= tau))
    return out


def ate_run(run: dict):
    gt = np.loadtxt(str(LOC / 'Dynamic01_vrpn_gt_first30s.tum'))
    gt_t = gt[:, 0]
    gt_xyz = gt[:, 1:4]
    nearest, dt, ok = match_nearest(run['source'], gt_t, TOL)
    est = run['lio'][:, 4:7][ok]
    ref = gt_xyz[nearest[ok]]
    rot, trans = umeyama_se3(est, ref)
    err = np.linalg.norm(est @ rot.T + trans - ref, axis=1)
    return {
        'n_estimate': int(len(run['source'])),
        'n_matched': int(ok.sum()),
        'coverage': float(ok.mean()),
        'dt_ms': metrics(np.abs(dt[ok]) * 1000.0),
        'rmse_m': float(np.sqrt(np.mean(err * err))),
        'median_m': float(np.median(err)),
        'p95_m': float(np.percentile(err, 95)),
        'rotation_est_to_ref': rot.tolist(),
        'translation': trans.tolist(),
    }


def summarize_config(values):
    a = np.asarray(values, dtype=float)
    a = a[np.isfinite(a)]
    if a.size == 0:
        return {'n': 0}
    return {'n': int(a.size), 'mean': float(a.mean()), 'median': float(np.median(a)),
            'min': float(a.min()), 'max': float(a.max()),
            'range': float(a.max() - a.min()), 'std': float(a.std())}


def deletion_counts(run_dir: Path) -> dict:
    """Aggregate executed deletions in playback-relative and full-run windows.

    The clock is the same as the old B2-R report: D5/native ``header_ts``
    (publication wall clock) minus ``run_window.bag_start_unix``.  It is not a
    bag source stamp.  ``main = lio_points_removed - ancestor_copy``.
    """
    run_dir = Path(run_dir)
    window = json.loads((run_dir / 'run_window.json').read_text(encoding='utf-8'))
    bag_start = float(window['bag_start_unix'])
    buckets = {'early_0_6s': _empty_deletion_bucket(),
               'full_run': _empty_deletion_bucket()}
    first_rel = None
    last_rel = None
    for row in jsonl(run_dir / 'dyn_cleanup.jsonl'):
        if row.get('event') != 'status_executed':
            continue
        rel = float(row.get('header_ts', 0.0)) - bag_start
        if first_rel is None or rel < first_rel:
            first_rel = rel
        if last_rel is None or rel > last_rel:
            last_rel = rel
        _add_deletion(buckets['full_run'], row)
        if 0.0 <= rel < 6.0:
            _add_deletion(buckets['early_0_6s'], row)
    for bucket in buckets.values():
        main = bucket['lio_total'] - bucket['ancestor']
        bucket['main'] = int(main)
    warmup = {}
    summary_path = run_dir / 'node_summary.json'
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text(encoding='utf-8'))
        raw = summary.get('warmup') or {}
        start = raw.get('start_header_ts')
        end = raw.get('end_header_ts')
        warmup = {
            'seconds': raw.get('seconds'),
            'start_header_ts': start,
            'end_header_ts': end,
            'start_rel_s': None if start is None else float(start) - bag_start,
            'end_rel_s': None if end is None else float(end) - bag_start,
            'first_valid_header_ts': raw.get('first_valid_header_ts'),
            'observed_frames': raw.get('observed_frames'),
            'suppressed_frames': raw.get('suppressed_frames'),
        }
    full_main = buckets['full_run']['main']
    early_main = buckets['early_0_6s']['main']
    return {
        'clock': ('header_ts (publication wall clock) - run_window.bag_start_unix; '
                  'playback-relative, not bag source stamp'),
        'first_executed_rel_s': first_rel,
        'last_executed_rel_s': last_rel,
        'early_window_rel_s': [0.0, 6.0],
        'early_0_6s': buckets['early_0_6s'],
        'full_run': buckets['full_run'],
        'early_main_over_full_main': (float(early_main) / float(full_main)
                                      if full_main else None),
        'warmup': warmup,
        'warmup_note': ('actual warm-up is armed by the first admitted LIO scan and '
                        'runs 6.0 s from that header time; it is not the [0, 6] '
                        'playback window'),
    }


def _empty_deletion_bucket() -> dict:
    return {'events': 0, 'lio_total': 0, 'ancestor': 0, 'vio': 0,
            'executed_cells': 0, 'candidate_nodes': 0, 'eligible_nodes': 0,
            'skipped_incomplete_nodes': 0}


def _add_deletion(bucket: dict, row: dict) -> None:
    bucket['events'] += 1
    bucket['lio_total'] += int(float(row.get('lio_points_removed', 0)))
    bucket['ancestor'] += int(float(row.get('lio_ancestor_copy_points_removed', 0)))
    bucket['vio'] += int(float(row.get('vio_points_removed', 0)))
    bucket['executed_cells'] += int(float(row.get('executed_cells', 0)))
    bucket['candidate_nodes'] += int(float(row.get('candidate_nodes', 0)))
    bucket['eligible_nodes'] += int(float(row.get('eligible_nodes', 0)))
    bucket['skipped_incomplete_nodes'] += int(float(
        row.get('skipped_incomplete_nodes', 0)))


def validate_run_metrics(name: str, roi: dict, static: dict) -> None:
    """Fail loudly if main/ancestor or footprint/unknown are mixed."""
    errors = []
    main_pts = int(roi['main_points_roi'])
    main_cells = int(roi['main_cells_roi'])
    if main_cells != len(roi['main_cells_set']):
        errors.append('main cell count != main cell set size')
    if main_pts < main_cells:
        errors.append('main points %d < main cells %d (not independent counts)'
                      % (main_pts, main_cells))
    if roi['main_cells_set'] & roi['ancestor_only_cells_set']:
        errors.append('ancestor-only cell counted as main support')
    valid = static['plane_valid_mask']
    dist = static['plane_distance']
    if int(valid.sum()) != int(np.isfinite(dist).sum()):
        errors.append('plane footprint valid mask and finite distances differ')
    if int(valid.sum()) + int(static['plane_missing_endpoints']) != int(
            static['endpoints']):
        errors.append('footprint valid + missing != endpoint denominator')
    if int(static['endpoints']) != 390:
        errors.append('static endpoint denominator is not 390')
    if errors:
        raise RuntimeError('%s: scoring assertion failed: %s' % (name, errors))


def main() -> None:
    global OUT, RUNS, ARM
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, default=OUT)
    ap.add_argument('--runs', nargs='+', default=list(RUNS),
                    help='subset of off1/on1/off2/on2/off3/on3 to score')
    args = ap.parse_args()
    out = args.out
    RUNS = tuple(args.runs)
    ARM = {r: ('on' if r.startswith('on') else 'off') for r in RUNS}
    OUT = out
    unknown = [r for r in RUNS if r not in
               ('off1', 'on1', 'off2', 'on2', 'off3', 'on3')]
    if unknown:
        raise SystemExit('unknown run names: %r' % unknown)
    (out / 'analysis').mkdir(parents=True, exist_ok=True)
    (out / 'geometry').mkdir(parents=True, exist_ok=True)

    ref = load_reference()
    write_csv(out / 'geometry/static_endpoints.csv', ref['endpoints'],
              ['frame_rel_s', 'img_time_unix', 'pixel_u', 'pixel_v', 'depth_m',
               'x', 'y', 'z'])

    runs = {name: load_run(name) for name in RUNS}
    on_names = [n for n in RUNS if ARM[n] == 'on']
    first_clocks = {}
    source_cuts = {}
    for name in on_names:
        clk = first_deletion_clocks(out / name)
        if clk is None:
            # No mutation in this arm: it cannot lower the pre-deletion cutoff.
            first_clocks[name] = {
                'note': 'no executed deletion; this arm does not set the cutoff'}
            continue
        first_clocks[name] = clk
        source_cuts[name] = clk['source_rel_s']
    if source_cuts:
        # Source-clock cutoff, not playback-relative: the two differ by a
        # constant ~0.9 s processing lag on this bag.
        cutoff_rel = min(source_cuts.values()) - POSE_MARGIN_S
        if cutoff_rel <= 0.0:
            raise RuntimeError('non-positive pose cutoff %.6f s' % cutoff_rel)
        cutoff_abs = BAG_START + cutoff_rel
    else:
        # No arm mutates the map, so the whole run is legitimately pre-mutation.
        cutoff_abs = max(float(r['source'][-1]) for r in runs.values()) + 1.0
        cutoff_rel = cutoff_abs - BAG_START

    alignment = {}
    metrics_by_run = {}
    for name in RUNS:
        run = runs[name]
        align, rot, trans = align_run(run, ref['ref_traj'], cutoff_abs)
        roi = roi_metrics(run, rot, trans, ref)
        pfree = point_level_free(run, rot, trans, ref, roi)
        static = static_metrics(run, rot, trans, ref)
        ate = ate_run(run)
        validate_run_metrics(name, roi, static)
        alignment[name] = align
        metrics_by_run[name] = {
            'name': name, 'arm': run['arm'],
            'source_rel_s': [float(run['source'][0] - run['bag_start']),
                             float(run['source'][-1] - run['bag_start'])],
            'started_lidar_stamp': float(run['census'].get('started_lidar_stamp', 0.0)),
            'last_source_stamp': float(run['census'].get('last_source_stamp', 0.0)),
            'cloud_publish_count': int(run['census'].get('cloud_publish_count', 0)),
            'map_processing_count': int(run['census'].get('map_processing_count', 0)),
            'totals': run['census'].get('totals', {}),
            'support_points_ms': run['census'].get('support_points_ms'),
            'census_total_ms': run['census'].get('census_total_ms'),
            'runtime_ms': metrics(run['runtime_ms']),
            'cleanup_action_ms': metrics(run['cleanup_ms']),
            'cleanup_executed': run['executed'],
            'lio_points_removed': run['removed_lio'],
            'vio_points_removed': run['removed_vio'],
            'roi': {k: v for k, v in roi.items() if not k.endswith('_set')},
            'point_level': {k: v for k, v in pfree.items() if not k.endswith('_set')},
            'static': {k: v for k, v in static.items()
                       if k not in ('plane_valid_mask', 'plane_distance', 'support_distance')},
            'ate': ate,
            '_sets': {'roi': roi['main_cells_set'], 'plane': roi['plane_cells_set'],
                      'free_points': pfree.get('free_evidence_cell_set', set())},
            '_static': static,
        }
    write_json(out / 'geometry/alignment.json', {
        'schema': 'tmr-b2-r30-alignment-v2',
        'common_reference': 'B1 OFF camera_init / B2-L b1_off_lio_recovered_source.tum',
        'first_deletion_rel_s': {n: c.get('playback_rel_s')
                                 for n, c in first_clocks.items()},
        'first_deletion_note': ('first_deletion_rel_s is playback-relative '
                                'publish/header wall clock for the report windows; '
                                'it is not the pose cutoff'),
        'first_deletion_source_rel_s': source_cuts,
        'first_deletion_source_stamp': {
            n: c['cloud_source_stamp'] for n, c in first_clocks.items()
            if 'cloud_source_stamp' in c},
        'first_deletion_header_seq': {
            n: c['header_seq'] for n, c in first_clocks.items()
            if 'header_seq' in c},
        'first_deletion_playback_minus_source_s': {
            n: c['playback_minus_source_s'] for n, c in first_clocks.items()
            if c.get('playback_minus_source_s') is not None},
        'pose_cutoff_rel_s': cutoff_rel,
        'pose_cutoff_abs_source_unix': cutoff_abs,
        'pose_cutoff_clock': ('bag source stamp: first executed deletion cloud '
                              'source_stamp minus %.2f s' % POSE_MARGIN_S),
        'pose_cutoff_margin_s': POSE_MARGIN_S,
        'pose_cutoff_binding': ('status_executed.header_seq -> '
                                'cloud_published.source_stamp; the 0.10 s margin '
                                'also covers a one-round (~30-80 ms) status lag, '
                                'so no sensor-chain retiming is applied'),
        'note': ('alignment uses only same-source LIO poses before the first '
                 'real deletion; no person/final-map fit. The cutoff is on the '
                 'bag source clock, never on playback-relative header_ts.'),
        'runs': alignment,
    })

    # Set relations inside the common 181-cell ROI.
    names = list(RUNS)
    pair = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            A = metrics_by_run[a]['_sets']['roi']
            B = metrics_by_run[b]['_sets']['roi']
            pair['%s|%s' % (a, b)] = {
                'intersection': len(A & B), 'union': len(A | B),
                'jaccard': float(len(A & B) / len(A | B)) if (A | B) else 0.0,
            }
    all_sets = [metrics_by_run[n]['_sets']['roi'] for n in names]
    off_names = [n for n in RUNS if ARM[n] == 'off']
    def _inter(names_):
        if not names_:
            return None
        return len(set.intersection(
            *[metrics_by_run[n]['_sets']['roi'] for n in names_]))
    sets_summary = {
        'run_set': list(names),
        'per_run_cells': {n: len(metrics_by_run[n]['_sets']['roi']) for n in names},
        'intersection_all': len(set.intersection(*all_sets)),
        'union_all': len(set.union(*all_sets)),
        'off_intersection': _inter(off_names),
        'on_intersection': _inter(on_names),
        'pairwise': pair,
    }

    # Static common valid denominator: endpoints with a plane-footprint candidate
    # in every run.  This is reported separately from the per-run denominator.
    common_valid = np.ones(len(ref['endpoints']), dtype=bool)
    for n in names:
        common_valid &= metrics_by_run[n]['_static']['plane_valid_mask']
    static_common = {'n_endpoints': int(common_valid.sum()),
                     'n_cells': 327, 'per_run': {}}
    for n in names:
        st = metrics_by_run[n]['_static']
        dist = st['plane_distance'][common_valid]
        near = st['support_distance'][common_valid]
        static_common['per_run'][n] = {
            'plane_distance_m': metrics(dist),
            'support_distance_m': metrics(near),
            'plane_coverage': {('%.2f' % t): int(np.sum(dist <= t)) for t in (0.05, 0.1, 0.2)},
            'support_coverage': {('%.2f' % t): int(np.sum(near <= t)) for t in (0.05, 0.1, 0.2)},
        }

    # Same-config variability and paired OFF/ON differences.
    cfg = {}
    for arm in ('off', 'on'):
        ns = [n for n in names if metrics_by_run[n]['arm'] == arm]
        if not ns:
            continue
        cfg[arm] = {
            'roi_main_points': summarize_config([metrics_by_run[n]['roi']['main_points_roi'] for n in ns]),
            'roi_main_cells': summarize_config([metrics_by_run[n]['roi']['main_cells_roi'] for n in ns]),
            'roi_plane_cells': summarize_config([metrics_by_run[n]['roi']['plane_cells_roi'] for n in ns]),
            'free_evidence_points': summarize_config([metrics_by_run[n]['point_level']['free_evidence_points'] for n in ns]),
            'static_plane_coverage_0.1': summarize_config([metrics_by_run[n]['static']['coverage']['plane_0.10'] for n in ns]),
            'static_support_coverage_0.1': summarize_config([metrics_by_run[n]['static']['coverage']['support_0.10'] for n in ns]),
            'ate_rmse_m': summarize_config([metrics_by_run[n]['ate']['rmse_m'] for n in ns]),
            'frontend_p50_ms': summarize_config([metrics_by_run[n]['runtime_ms']['median'] for n in ns]),
            'frontend_p95_ms': summarize_config([metrics_by_run[n]['runtime_ms']['p95'] for n in ns]),
            'cleanup_p50_ms': summarize_config([metrics_by_run[n]['cleanup_action_ms'].get('median', float('nan')) for n in ns]),
        }
    pairs = {}
    for off in off_names:
        on = 'on' + off[3:]
        if on not in metrics_by_run:
            continue
        A = metrics_by_run[off]
        B = metrics_by_run[on]
        pairs['%s|%s' % (off, on)] = {
            'roi_main_cells_diff': B['roi']['main_cells_roi'] - A['roi']['main_cells_roi'],
            'roi_main_points_diff': B['roi']['main_points_roi'] - A['roi']['main_points_roi'],
            'free_evidence_points_diff': (B['point_level']['free_evidence_points'] -
                                          A['point_level']['free_evidence_points']),
            'static_plane_cov_0.1_diff': (B['static']['coverage']['plane_0.10'] -
                                          A['static']['coverage']['plane_0.10']),
            'static_support_cov_0.1_diff': (B['static']['coverage']['support_0.10'] -
                                            A['static']['coverage']['support_0.10']),
            'ate_rmse_diff_m': B['ate']['rmse_m'] - A['ate']['rmse_m'],
            'frontend_p95_diff_ms': B['runtime_ms']['p95'] - A['runtime_ms']['p95'],
        }

    deletions = {n: deletion_counts(out / n) for n in names}
    write_json(out / 'analysis/deletion_counts.json', {
        'schema': 'tmr-b2-r6-deletion-counts-v1',
        'runs': deletions,
        'note': ('main = lio_points_removed - lio_ancestor_copy_points_removed; '
                 'early window [0,6] is playback-relative header_ts minus '
                 'run_window.bag_start_unix, not the actual 6.0 s warm-up'),
    })

    rows = []
    for n in names:
        m = metrics_by_run[n]
        dc = deletions[n]
        rows.append({
            'run': n, 'arm': m['arm'],
            'source_rel_start_s': '%.3f' % m['source_rel_s'][0],
            'source_rel_end_s': '%.3f' % m['source_rel_s'][1],
            'cloud_publish': m['cloud_publish_count'],
            'map_processing': m['map_processing_count'],
            'main_points_roi': m['roi']['main_points_roi'],
            'main_cells_roi': m['roi']['main_cells_roi'],
            'ancestor_only_cells_roi': m['roi']['ancestor_only_cells_roi'],
            'plane_cells_roi': m['roi']['plane_cells_roi'],
            'early_main_deleted': dc['early_0_6s']['main'],
            'full_main_deleted': dc['full_run']['main'],
            'early_over_full_main': dc['early_main_over_full_main'],
            'warmup_start_rel_s': dc['warmup'].get('start_rel_s'),
            'warmup_end_rel_s': dc['warmup'].get('end_rel_s'),
            'free_evidence_points': m['point_level']['free_evidence_points'],
            'static_plane_cov_0.05': m['static']['coverage']['plane_0.05'],
            'static_plane_cov_0.10': m['static']['coverage']['plane_0.10'],
            'static_plane_cov_0.20': m['static']['coverage']['plane_0.20'],
            'static_plane_valid': m['static']['plane_valid_endpoints'],
            'static_plane_median_m': m['static']['plane_distance_valid_m'].get('median', ''),
            'static_plane_p95_m': m['static']['plane_distance_valid_m'].get('p95', ''),
            'static_support_cov_0.10': m['static']['coverage']['support_0.10'],
            'static_support_median_m': m['static']['support_distance_all_m'].get('median', ''),
            'ate_rmse_m': m['ate']['rmse_m'],
            'ate_median_m': m['ate']['median_m'],
            'ate_p95_m': m['ate']['p95_m'],
            'ate_coverage': m['ate']['coverage'],
            'frontend_p50_ms': m['runtime_ms']['median'],
            'frontend_p95_ms': m['runtime_ms']['p95'],
            'cleanup_executed': m['cleanup_executed'],
            'cleanup_p50_ms': m['cleanup_action_ms'].get('median', ''),
            'cleanup_p95_ms': m['cleanup_action_ms'].get('p95', ''),
            'lio_points_removed': m['lio_points_removed'],
            'vio_points_removed': m['vio_points_removed'],
            'support_points_ms': m['support_points_ms'],
        })
    fields = list(rows[0])
    write_csv(out / 'analysis/per_run.csv', rows, fields)
    write_json(out / 'analysis/summary.json', {
        'schema': 'tmr-b2-r30-analysis-v1',
        'run_set': list(names),
        'reference': {
            'free_cells': 181, 'static_cells': 327, 'static_endpoints': 390,
            'frame': 'B1 OFF camera_init (M3 common frame)',
            'cell_m': CELL, 'margin_m': MARGIN,
        },
        'runs': {n: {k: v for k, v in metrics_by_run[n].items()
                     if not k.startswith('_')} for n in names},
        'sets': sets_summary,
        'static_common_valid': static_common,
        'deletion_counts': deletions,
        'config': cfg,
        'paired': pairs,
    })
    write_json(out / 'analysis/sets.json', sets_summary)
    write_json(out / 'analysis/static_common_valid.json', static_common)
    print(json.dumps({'runs': {n: {
        'roi_main_cells': metrics_by_run[n]['roi']['main_cells_roi'],
        'roi_main_points': metrics_by_run[n]['roi']['main_points_roi'],
        'free_evidence_points': metrics_by_run[n]['point_level']['free_evidence_points'],
        'ate_rmse_m': metrics_by_run[n]['ate']['rmse_m'],
        'frontend_p95_ms': metrics_by_run[n]['runtime_ms']['p95'],
        'early_main_deleted': deletions[n]['early_0_6s']['main'],
        'full_main_deleted': deletions[n]['full_run']['main'],
    } for n in names}, 'paired': pairs, 'sets': sets_summary}, indent=2))


if __name__ == '__main__':
    main()
