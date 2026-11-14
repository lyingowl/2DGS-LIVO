#!/usr/bin/env python3
"""B2-M3: score only the 7-12 s person volume that has a common empty-space witness.

This is a deliberately small offline sample.  It reads the original Dynamic01.bag
(for depth only), the completed human labels, the B1 OFF/ON census exports and
the B2-L OFF trajectory.  It does not replay ROS, does not run the GPU pipeline,
does not change labels and does not use one arm to choose witnesses.

Workflow
--------
1. Build a common 0.1 m candidate grid from the 8/10/12 s human person labels
   and their exact-header depth images, using the common OFF pose.
2. Geometrically scan the user-confirmed empty 0-6 s and 13-24 s RGB frames
   (no depth yet).  The primary witness is the best common view; the other
   selected frames only fill candidates that remain unknown.
3. Extract depth only for the selected frames, matching the selected RGB
   header exactly (minimum |dt|, <= 30 ms; no "last within 60 ms").
4. For every candidate cell and witness frame, record the projected pixel,
   candidate depth, local background depth and reason.  A cell is free only
   when a 5x5 depth patch is valid/stable and its nearest depth is at least
   the 0.2 m margin behind the candidate cell's far side (0.1 m cell half
   diagonal = 0.0866 m).  Everything else is unknown.
5. Compare OFF/ON only on the same free-witness cell set.  main_entries>0 is
   the primary support; ancestor-only entries are listed but excluded.  Plane
   centres are reported separately.  A common 0.1 m static reference is built
   from the witness rays' background endpoints.

Commands
--------
    source /opt/ros/noetic/setup.bash
    /usr/bin/python3 scripts/tm_b2_m3.py --extract-depth
    /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_b2_m3.py --analyze
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tm_b2_map_pilot as base  # noqa: E402  (reuse the verified geometry/IO)

BAG = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag')
B1 = REPO / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
LOC = REPO / 'output/s6/tmr_preflight/b2_prepare/localization'
ANN = REPO / 'output/s6/tmr_preflight/b2_prepare/annotation'
OUT = REPO / 'output/s6/tmr_preflight/b2_m3'
OFF_TUM = LOC / 'b1_off_lio_recovered_source.tum'
DEPTH_LABELED = base.OUT_DEFAULT / 'cache' / 'depth_labeled'

PERSON_FRAMES = (8.0, 10.0, 12.0)
LABEL_FILES = {
    8.0: 'frame_req08.00_src007.986.json',
    10.0: 'frame_req10.00_src009.988.json',
    12.0: 'frame_req12.00_src011.992.json',
    25.0: 'frame_req25.00_src025.011.json',
    27.0: 'frame_req27.00_src027.010.json',
}
EMPTY_FRAMES = (0.0, 2.0, 4.0, 5.0, 6.0) + tuple(float(x) for x in range(13, 25))
# Primary 5 s; 6/13/4 were added only after the 5 s pass left cells unknown.
DEFAULT_FRAMES = (5.0, 6.0, 13.0, 4.0)
CELL = 0.1
HALF_DIAG = 0.5 * CELL * math.sqrt(3.0)  # 0.0866 m
PATCH_RAD = 2                            # 5x5
PATCH_MIN_VALID = 23                     # 23/25
PATCH_MAX_MAD = 0.02                     # m
PATCH_MAX_RANGE = 0.10                   # m
MARGIN = 0.2                             # m, two cells
MARGINS = (0.1, 0.2, 0.3, 0.5)
POSE_MAX_DT = 0.05                       # selected frames must lie inside the OFF TUM


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def write_csv(path, rows, fields=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text('')
        return
    fields = fields or list(rows[0].keys())
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, '') for k in fields})


def read_source(ann):
    rows = {}
    with open(ann / 'source_frames.csv') as f:
        for row in csv.DictReader(f):
            rel = float(row['requested_source_rel_s'])
            rows[rel] = row
    return rows


def _f(row, key):
    return float(row[key])


def pose_at(traj, t):
    """Pose only when t is inside the TUM support; no silent extrapolation."""
    if t < float(traj.a[0, 0]) or t > float(traj.a[-1, 0]):
        return None, None, None, False
    p, R, dt, _ = traj.interp(t)
    return p, R, float(dt), True


def project_cells(C, p, R, width=640, height=480, border=3):
    Pc = base.world_to_cam(C, p, R)
    u, v, z = base.project(Pc)
    inside = ((z > 0.3) & (z < 12.0) &
              (u >= border) & (u < width - border) &
              (v >= border) & (v < height - border))
    ui = np.clip(np.round(u).astype(np.int64), PATCH_RAD, width - 1 - PATCH_RAD)
    vi = np.clip(np.round(v).astype(np.int64), PATCH_RAD, height - 1 - PATCH_RAD)
    return u, v, z, ui, vi, inside


def load_depth(path):
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise RuntimeError('missing depth image: %s' % path)
    if img.dtype != np.uint16:
        raise RuntimeError('depth image is not uint16: %s (%s)' % (path, img.dtype))
    return img.astype(np.float64) * 0.001


def rgb_path(ann, rows, rel):
    p = ann / rows[rel]['image_relpath']
    if not p.is_file():
        raise RuntimeError('missing RGB image: %s' % p)
    return p


# --------------------------------------------------------------------------
# bag depth extraction (only the selected frames)
# --------------------------------------------------------------------------
def extract_depth(args):
    rows = read_source(args.ann)
    targets = {float(r): _f(rows[float(r)], 'header_stamp_unix') for r in args.frames}
    try:
        import rosbag
    except Exception as exc:  # noqa: BLE001
        raise SystemExit('rosbag unavailable here (%s). Run this mode with '
                         '/usr/bin/python3 after sourcing ROS.' % exc)
    best = {}
    bag = rosbag.Bag(str(args.bag))
    try:
        for _topic, msg, rec_t in bag.read_messages(topics=[base.DEPTH_TOPIC]):
            h = float(msg.header.stamp.to_sec())
            for r, target in targets.items():
                dt = abs(h - target)
                if dt <= args.depth_tol and (r not in best or dt < best[r][0]):
                    best[r] = (dt, msg, h, float(rec_t.to_sec()))
    finally:
        bag.close()
    dep_dir = args.out / 'cache' / 'depth'
    dep_dir.mkdir(parents=True, exist_ok=True)
    out_rows = []
    for r in args.frames:
        if r not in best:
            raise SystemExit('no depth message within %.3f s of RGB header for %.2f s'
                             % (args.depth_tol, r))
        dt, msg, h, rec = best[r]
        img, _hdr = base.decode_depth(msg.data)
        if img is None or img.shape != (480, 640):
            raise RuntimeError('unexpected depth image for %.2f s: %s' % (r, getattr(img, 'shape', None)))
        path = dep_dir / ('dep_%05.2f.png' % r)
        cv2.imwrite(str(path), img)
        out_rows.append(dict(
            requested_rel_s=r,
            target_header_unix=targets[r],
            target_header_rel_s=targets[r] - base.BAG_START_RECORD,
            depth_header_unix=h,
            depth_header_rel_s=h - base.BAG_START_RECORD,
            dt_s=float(dt),
            bag_record_unix=rec,
            width=int(img.shape[1]), height=int(img.shape[0]),
            min_raw=int(img.min()), max_raw=int(img.max()),
            path=str(path),
        ))
        print('depth %.2f s  dt=%.6f s  max_raw=%d  %s' % (r, dt, int(img.max()), path))
    write_csv(args.out / 'tables' / 'depth_extraction.csv', out_rows)
    return out_rows


# --------------------------------------------------------------------------
# candidate grid
# --------------------------------------------------------------------------
def load_person_cells(args):
    """0.1 m cells from the 8/10/12 s human labels and exact depth headers."""
    traj = base.Trajectory(args.off_tum)
    rows = read_source(args.ann)
    old_meta = {}
    old_csv = base.OUT_DEFAULT / 'tables' / 'labeled_depth_extraction.csv'
    if old_csv.is_file():
        for row in csv.DictReader(open(old_csv)):
            old_meta[float(row['requested_rel_s'])] = float(row['dt_s'])
    points = []
    keys = []
    frames = []
    for r in PERSON_FRAMES:
        if r in old_meta and abs(old_meta[r]) > 1e-6:
            raise RuntimeError('labeled depth header mismatch at %.2f s: dt=%.6f'
                               % (r, old_meta[r]))
        d, masks, _shapes, _w, _h = base.load_label(args.ann / 'completed' / LABEL_FILES[r])
        depth = load_depth(DEPTH_LABELED / ('dep_%05.2f.png' % r))
        grad = base.depth_gradient(depth)
        mask = cv2.erode(masks['person'], np.ones((3, 3), np.uint8))
        ok = (mask > 0) & (depth > 0.3) & (depth < 12.0) & (grad < 0.05)
        v, u = np.nonzero(ok)
        if not len(u):
            raise RuntimeError('no valid person depth at %.2f s' % r)
        header = _f(rows[r], 'header_stamp_unix')
        t_img = header + args.img_offset
        p, R, dt, ok_pose = pose_at(traj, t_img)
        if not ok_pose:
            raise RuntimeError('OFF pose unavailable for labeled frame %.2f s' % r)
        Pw = base.pixel_to_world(u, v, depth[v, u], p, R)
        points.append(Pw)
        keys.append(np.floor(Pw / CELL).astype(np.int64))
        frames.extend([r] * len(Pw))
        print('candidate source %.2f s: %d px, pose_dt=%.4f s' % (r, len(Pw), dt))
    P = np.concatenate(points, 0)
    K = np.concatenate(keys, 0)
    F = np.asarray(frames, dtype=np.float64)
    uniq, inv, counts = np.unique(K, axis=0, return_inverse=True, return_counts=True)
    src = [set() for _ in range(len(uniq))]
    cent = np.zeros((len(uniq), 3), dtype=np.float64)
    for i in range(len(K)):
        j = int(inv[i])
        src[j].add(float(F[i]))
        cent[j] += P[i]
    cent /= counts[:, None]
    rows_out = []
    for j, key in enumerate(uniq):
        rows_out.append(dict(
            cell_key_x=int(key[0]), cell_key_y=int(key[1]), cell_key_z=int(key[2]),
            center_x=float((key[0] + 0.5) * CELL),
            center_y=float((key[1] + 0.5) * CELL),
            center_z=float((key[2] + 0.5) * CELL),
            centroid_x=float(cent[j, 0]), centroid_y=float(cent[j, 1]), centroid_z=float(cent[j, 2]),
            n_person_points=int(counts[j]),
            source_rel_s=';'.join('%.0f' % x for x in sorted(src[j])),
        ))
    write_csv(args.out / 'tables' / 'candidate_cells_source.csv', rows_out)
    np.save(args.out / 'tables' / 'candidate_cells.npy', uniq)
    centers = (uniq + 0.5) * CELL
    print('candidate grid: %d points -> %d cells (single-point %d)'
          % (len(P), len(uniq), int((counts == 1).sum())))
    return uniq, centers, np.asarray(counts), src, traj, rows


# --------------------------------------------------------------------------
# geometric scan and per-frame witness evaluation
# --------------------------------------------------------------------------
def scan_frames(args, C, traj, rows):
    out = []
    for r in EMPTY_FRAMES:
        if r not in rows:
            continue
        header = _f(rows[r], 'header_stamp_unix')
        t_img = header + args.img_offset
        p, R, dt, ok_pose = pose_at(traj, t_img)
        if not ok_pose:
            out.append(dict(requested_rel_s=r, header_rel_s=header - base.BAG_START_RECORD,
                            header_unix=header, img_time_unix=t_img, pose_dt_s='',
                            pose_available=0, candidates_in_frame=0,
                            group='0-6' if r <= 6 else '13-24', selected=0))
            continue
        _u, _v, _z, _ui, _vi, inside = project_cells(C, p, R)
        out.append(dict(requested_rel_s=r, header_rel_s=header - base.BAG_START_RECORD,
                        header_unix=header, img_time_unix=t_img, pose_dt_s=float(dt),
                        pose_available=1, candidates_in_frame=int(inside.sum()),
                        group='0-6' if r <= 6 else '13-24', selected=0))
    return out


def evaluate_frame(depth, p, R, C, margin=MARGIN):
    """Depth-patch witness for every candidate cell in one frame."""
    h, w = depth.shape
    grad = base.depth_gradient(depth)
    u, v, z, ui, vi, inside = project_cells(C, p, R, w, h)
    patch = np.stack([
        depth[vi + dy, ui + dx]
        for dy in range(-PATCH_RAD, PATCH_RAD + 1)
        for dx in range(-PATCH_RAD, PATCH_RAD + 1)
    ], axis=1)
    valid = (patch > 0.3) & (patch < 12.0)
    n_valid = valid.sum(1)
    center_valid = (depth[vi, ui] > 0.3) & (depth[vi, ui] < 12.0)
    med = np.median(patch, axis=1)
    mad = np.median(np.abs(patch - med[:, None]), axis=1)
    pmin = patch.min(1)
    pmax = patch.max(1)
    rng = pmax - pmin
    good = (inside & center_valid & (n_valid >= PATCH_MIN_VALID) &
            (mad <= PATCH_MAX_MAD) & (rng <= PATCH_MAX_RANGE))
    cell_far = z + HALF_DIAG
    margin_m = pmin - cell_far

    reason = np.full(len(C), 'outside', dtype=object)
    reason[inside & (~center_valid | (n_valid < PATCH_MIN_VALID))] = 'depth_invalid'
    reason[inside & center_valid & (n_valid >= PATCH_MIN_VALID) &
           ((mad > PATCH_MAX_MAD) | (rng > PATCH_MAX_RANGE))] = 'depth_edge'
    reason[good & (margin_m < 0.0)] = 'occluded'
    reason[good & (margin_m >= 0.0) & (margin_m < margin)] = 'margin_below'
    reason[good & (margin_m >= margin)] = 'free'
    return dict(u=u, v=v, z=z, ui=ui, vi=vi, inside=inside, good=good,
                med=med, pmin=pmin, n_valid=n_valid, mad=mad, rng=rng,
                center_grad=grad[vi, ui], margin=margin_m, reason=reason)


def evaluate_selected(args, C, traj, rows, frames):
    ev = {}
    meta = {}
    dep_csv = args.out / 'tables' / 'depth_extraction.csv'
    if dep_csv.is_file():
        for row in csv.DictReader(open(dep_csv)):
            meta[float(row['requested_rel_s'])] = float(row['dt_s'])
    for r in frames:
        header = _f(rows[r], 'header_stamp_unix')
        t_img = header + args.img_offset
        p, R, dt, ok_pose = pose_at(traj, t_img)
        if not ok_pose:
            raise RuntimeError('selected frame %.2f s has no OFF pose' % r)
        if dt > POSE_MAX_DT:
            raise RuntimeError('selected frame %.2f s pose is interpolated by %.6f s' % (r, dt))
        if r not in meta:
            raise RuntimeError('no depth extraction metadata for %.2f s' % r)
        if abs(meta[r]) > 1e-6:
            raise RuntimeError('selected depth is not exact-header matched at %.2f s: dt=%.6f'
                               % (r, meta[r]))
        dep = load_depth(args.out / 'cache' / 'depth' / ('dep_%05.2f.png' % r))
        ev[r] = evaluate_frame(dep, p, R, C)
        ev[r]['header'] = header
        ev[r]['img_time'] = t_img
        ev[r]['pose_dt'] = dt
        ev[r]['depth_dt'] = meta[r]
        ev[r]['p'] = p
        ev[r]['R'] = R
        ev[r]['depth'] = dep
    return ev


# --------------------------------------------------------------------------
# maps, static reference, stationarity check
# --------------------------------------------------------------------------
def load_arm(args, arm):
    main = set()
    anc = set()
    anc_only = set()
    main_centers = []
    for line in open(args.b1 / arm / 'census.json.cells.jsonl'):
        line = line.strip()
        if not line:
            continue
        d = json.loads(line)
        key = tuple(int(x) for x in d['cell'])
        me = int(d.get('main_entries', 0))
        ae = int(d.get('ancestor_entries', 0))
        if me > 0:
            main.add(key)
            main_centers.append((np.asarray(key, dtype=np.float64) + 0.5) * CELL)
        elif ae > 0:
            anc.add(key)
            anc_only.add(key)
    planes = []
    for line in open(args.b1 / arm / 'census.json.planes.jsonl'):
        line = line.strip()
        if line:
            planes.append(json.loads(line)['center'])
    census = json.loads((args.b1 / arm / 'census.json').read_text())
    if abs(float(census.get('cell_size', 0.1)) - CELL) > 1e-9:
        raise RuntimeError('unexpected B1 cell size in %s' % arm)
    main_centers = np.asarray(main_centers, dtype=np.float64)
    planes = np.asarray(planes, dtype=np.float64) if planes else np.zeros((0, 3))
    return dict(arm=arm, main=main, anc=anc, anc_only=anc_only,
                main_centers=main_centers, planes=planes,
                cell_size=float(census['cell_size']))


def build_static_reference(ev, C, frames):
    """0.1 m cells from all valid witness rays' background endpoints."""
    endpoints = {}
    allp = []
    for r in frames:
        x = ev[r]
        idx = np.nonzero(x['good'])[0]
        Pw = base.pixel_to_world(x['u'][idx], x['v'][idx], x['med'][idx], x['p'], x['R'])
        endpoints[r] = Pw
        allp.append(Pw)
    P = np.concatenate(allp, 0)
    keys = np.floor(P / CELL).astype(np.int64)
    uniq, inv, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    frames_by_cell = [set() for _ in range(len(uniq))]
    # map endpoint rows back to their frame
    offset = 0
    for r in frames:
        n = len(endpoints[r])
        for i in range(n):
            frames_by_cell[int(inv[offset + i])].add(r)
        offset += n
    centers = (uniq + 0.5) * CELL
    rows = []
    for j, key in enumerate(uniq):
        rows.append(dict(cell_key_x=int(key[0]), cell_key_y=int(key[1]), cell_key_z=int(key[2]),
                         center_x=float(centers[j, 0]), center_y=float(centers[j, 1]),
                         center_z=float(centers[j, 2]), n_endpoints=int(counts[j]),
                         frames=';'.join('%.0f' % x for x in sorted(frames_by_cell[j]))))
    print('static reference: %d endpoints -> %d cells' % (len(P), len(uniq)))
    return uniq, centers, counts, frames_by_cell, endpoints, rows


def static_consistency(ev, endpoints, frames):
    """Project each frame's static endpoints into the other selected frames."""
    rows = []
    for a in frames:
        for b in frames:
            if a == b:
                continue
            Pw = endpoints[a]
            if not len(Pw):
                continue
            ub, vb, zb, uib, vib, inside = project_cells(Pw, ev[b]['p'], ev[b]['R'])
            db = ev[b]['depth'][vib, uib]
            ok = inside & (db > 0.3) & (db < 12.0)
            if not ok.any():
                rows.append(dict(frame_a=a, frame_b=b, n_projected=0, n_valid=0,
                                 median_signed_m='', median_abs_m='',
                                 frac_abs_0_05='', frac_abs_0_1='', frac_abs_0_2='',
                                 frac_b_nearer='', frac_b_farther=''))
                continue
            res = zb[ok] - db[ok]
            ares = np.abs(res)
            rows.append(dict(
                frame_a=a, frame_b=b, n_projected=int(len(Pw)), n_valid=int(ok.sum()),
                median_signed_m=float(np.median(res)), median_abs_m=float(np.median(ares)),
                frac_abs_0_05=float((ares <= 0.05).mean()),
                frac_abs_0_1=float((ares <= 0.1).mean()),
                frac_abs_0_2=float((ares <= 0.2).mean()),
                frac_b_nearer=float((res > 0.1).mean()),
                frac_b_farther=float((res < -0.1).mean()),
            ))
    return rows


def stationary_check(args, C, traj, rows):
    """Distances from candidates to the later 25 s walker and 27 s static person."""
    out = {}
    for r, label, mask_name in ((25.0, 'person', 'person'), (27.0, 'static', 'static')):
        d, masks, _shapes, _w, _h = base.load_label(args.ann / 'completed' / LABEL_FILES[r])
        depth = load_depth(DEPTH_LABELED / ('dep_%05.2f.png' % r))
        grad = base.depth_gradient(depth)
        mask = cv2.erode(masks[mask_name], np.ones((3, 3), np.uint8))
        ok = (mask > 0) & (depth > 0.3) & (depth < 12.0) & (grad < 0.05)
        v, u = np.nonzero(ok)
        if not len(u):
            raise RuntimeError('no valid %s depth at %.2f s' % (mask_name, r))
        header = _f(rows[r], 'header_stamp_unix')
        p, R, dt, ok_pose = pose_at(traj, header + args.img_offset)
        if not ok_pose:
            raise RuntimeError('OFF pose unavailable for %.2f s' % r)
        Pw = base.pixel_to_world(u, v, depth[v, u], p, R)
        from scipy.spatial import cKDTree
        dmin, _ = cKDTree(Pw).query(C)
        out[r] = dmin
        print('stationary check %.2f s %s: %d points, candidate NN min/median %.3f/%.3f m'
              % (r, mask_name, len(Pw), dmin.min(), np.median(dmin)))
    return out


# --------------------------------------------------------------------------
# scoring
# --------------------------------------------------------------------------
def score_set(sel_keys, sel_centers, maps, static):
    fk = [tuple(int(x) for x in k) for k in sel_keys]
    centers = sel_centers
    out = {}
    for arm, m in maps.items():
        exact = sum(1 for k in fk if k in m['main'])
        anc = sum(1 for k in fk if k in m['anc_only'])
        from scipy.spatial import cKDTree
        pc = cKDTree(m['planes']).query(centers)[0] if len(m['planes']) else np.full(len(centers), np.inf)
        cc = cKDTree(m['main_centers']).query(centers)[0] if len(m['main_centers']) else np.full(len(centers), np.inf)
        static_exact = sum(1 for k in static['keys'] if tuple(int(x) for x in k) in m['main'])
        static_nn = cKDTree(m['main_centers']).query(static['centers'])[0] if len(m['main_centers']) else np.full(len(static['centers']), np.inf)
        out[arm] = dict(
            n=int(len(sel_keys)), exact_main=int(exact), ancestor_only=int(anc),
            plane_0_05=int((pc <= 0.05).sum()), plane_0_1=int((pc <= 0.1).sum()),
            plane_0_2=int((pc <= 0.2).sum()), cell_nn_0_1=int((cc <= 0.1).sum()),
            static_exact=int(static_exact),
            static_nn_0_1=int((static_nn <= 0.1).sum()),
            static_nn_0_2=int((static_nn <= 0.2).sum()),
        )
    off = set(k for k in fk if k in maps['off']['main'])
    on = set(k for k in fk if k in maps['on']['main'])
    out['overlap'] = dict(both=len(off & on), off_only=len(off - on), on_only=len(on - off))
    return out


# --------------------------------------------------------------------------
# overlays
# --------------------------------------------------------------------------
def _color_for(i, free, off, on, marg):
    if not free[i]:
        return (120, 120, 120), 2, False
    if marg[i] < 0.5:
        return (0, 165, 255), 5, False
    if off[i] and on[i]:
        return (255, 0, 255), 4, True
    if off[i]:
        return (0, 0, 255), 4, True
    if on[i]:
        return (255, 0, 0), 4, True
    return (0, 200, 0), 3, False


def draw_projection(img, ev, free, off, on, marg, title, path):
    out = img.copy()
    x = ev
    for i in range(len(free)):
        if not x['inside'][i]:
            continue
        col, rad, filled = _color_for(i, free, off, on, marg)
        pt = (int(round(x['u'][i])), int(round(x['v'][i])))
        if filled:
            cv2.circle(out, pt, rad, col, -1, cv2.LINE_AA)
        else:
            cv2.circle(out, pt, rad, col, 1, cv2.LINE_AA)
    cv2.putText(out, title, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(out, title, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    legend = 'gray unknown | green free | red OFF | blue ON | magenta both | orange margin<0.5'
    cv2.putText(out, legend, (8, 462), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(out, legend, (8, 462), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.imwrite(str(path), out)
    return out


def draw_zoom(img, ev, free, off, on, marg, title, path, pad=20, scale=2):
    pts = np.stack([ev['u'][free], ev['v'][free]], 1)
    if not len(pts):
        return
    x0 = max(0, int(np.floor(pts[:, 0].min())) - pad)
    x1 = min(img.shape[1], int(np.ceil(pts[:, 0].max())) + pad)
    y0 = max(0, int(np.floor(pts[:, 1].min())) - pad)
    y1 = min(img.shape[0], int(np.ceil(pts[:, 1].max())) + pad)
    crop = img[y0:y1, x0:x1].copy()
    # draw in the crop with local coordinates
    for i in range(len(free)):
        if not free[i] or not ev['inside'][i]:
            continue
        u, v = int(round(ev['u'][i])) - x0, int(round(ev['v'][i])) - y0
        if not (0 <= u < crop.shape[1] and 0 <= v < crop.shape[0]):
            continue
        col, rad, filled = _color_for(i, free, off, on, marg)
        if filled:
            cv2.circle(crop, (u, v), rad, col, -1, cv2.LINE_AA)
        else:
            cv2.circle(crop, (u, v), rad, col, 1, cv2.LINE_AA)
    crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    cv2.putText(crop, title, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(crop, title, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.imwrite(str(path), crop)


def draw_depth(depth, ev, free, off, on, marg, title, path):
    d = depth.copy()
    d[~np.isfinite(d)] = 0.0
    vis = np.zeros(d.shape, np.uint8)
    ok = (d > 0.3) & (d < 10.0)
    vis[ok] = np.clip((d[ok] - 0.3) / (10.0 - 0.3) * 255.0, 0, 255).astype(np.uint8)
    out = cv2.applyColorMap(vis, cv2.COLORMAP_JET)
    out[~ok] = (0, 0, 0)
    for i in range(len(free)):
        if not ev['inside'][i]:
            continue
        col, rad, filled = _color_for(i, free, off, on, marg)
        pt = (int(round(ev['u'][i])), int(round(ev['v'][i])))
        cv2.circle(out, pt, max(2, rad - 1), col, -1 if filled else 1, cv2.LINE_AA)
    cv2.putText(out, title, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(out, title, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.imwrite(str(path), out)


def make_overlays(args, ev, free, off, on, marg, static):
    ov = args.out / 'overlays'
    ov.mkdir(parents=True, exist_ok=True)
    for r in args.frames:
        img = cv2.imread(str(rgb_path(args.ann, args.rows, r)), cv2.IMREAD_COLOR)
        x = ev[r]
        title = '%.0f s  free %d  OFF %d  ON %d' % (
            r, int(free.sum()), int((free & off).sum()), int((free & on).sum()))
        draw_projection(img, x, free, off, on, marg, title, ov / ('witness_%05.2f_projection.png' % r))
        draw_depth(x['depth'], x, free, off, on, marg, title, ov / ('witness_%05.2f_depth.png' % r))
        if r in (args.frames[0], 13.0):
            draw_zoom(img, x, free, off, on, marg, title + ' zoom', ov / ('witness_%05.2f_zoom.png' % r))
    # common static reference on the primary view
    r = args.frames[0]
    img = cv2.imread(str(rgb_path(args.ann, args.rows, r)), cv2.IMREAD_COLOR)
    x = ev[r]
    Pc = base.world_to_cam(static['centers'], x['p'], x['R'])
    u, v, z = base.project(Pc)
    ok = (z > 0.3) & (z < 12.0) & (u >= 0) & (u < 640) & (v >= 0) & (v < 480)
    for uu, vv in zip(u[ok], v[ok]):
        cv2.circle(img, (int(round(uu)), int(round(vv))), 1, (255, 255, 0), -1, cv2.LINE_AA)
    cv2.putText(img, 'static reference cells on %.0f s (cyan)' % r, (8, 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(img, 'static reference cells on %.0f s (cyan)' % r, (8, 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.imwrite(str(ov / 'static_reference_primary.png'), img)


# --------------------------------------------------------------------------
# main analysis
# --------------------------------------------------------------------------
def analyze(args):
    args.rows = read_source(args.ann)
    for r in args.frames:
        if r not in args.rows:
            raise SystemExit('selected frame %.2f s is absent from source_frames.csv' % r)
        if not (args.out / 'cache' / 'depth' / ('dep_%05.2f.png' % r)).is_file():
            raise SystemExit('missing exact depth for %.2f s; run --extract-depth first' % r)

    keys, C, counts, src, traj, rows = load_person_cells(args)
    frames = list(args.frames)
    scan = scan_frames(args, C, traj, args.rows)
    for row in scan:
        row['selected'] = int(float(row['requested_rel_s']) in frames)
    write_csv(args.out / 'tables' / 'frame_scan.csv', scan)

    ev = evaluate_selected(args, C, traj, args.rows, frames)
    n = len(C)
    # union at the primary margin
    free_by_m = {}
    for m in MARGINS:
        free_by_m[m] = np.zeros(n, dtype=bool)
        for r in frames:
            free_by_m[m] |= ev[r]['good'] & (ev[r]['margin'] >= m)
    free = free_by_m[MARGIN]
    # contribution of the selected frames in selection order (primary first)
    incremental_free = []
    seen = np.zeros(n, dtype=bool)
    for r in frames:
        f = ev[r]['good'] & (ev[r]['margin'] >= MARGIN)
        incremental_free.append(dict(frame_rel_s=r, free=int(f.sum()),
                                      new_cells=int((f & ~seen).sum()),
                                      cumulative=int((seen | f).sum())))
        seen |= f

    # best witness (largest margin among good attempts) and cell-level reasons
    best_margin = np.full(n, -np.inf)
    best_frame = np.full(n, -1)
    for r in frames:
        x = ev[r]
        upd = x['good'] & (x['margin'] > best_margin)
        best_margin[upd] = x['margin'][upd]
        best_frame[upd] = r
    reason = np.full(n, 'unknown', dtype=object)
    for i in range(n):
        if free[i]:
            reason[i] = 'free'
            continue
        attempts = [(ev[r]['margin'][i], ev[r]['reason'][i]) for r in frames
                    if ev[r]['good'][i]]
        if attempts:
            reason[i] = max(attempts)[1]
        else:
            rs = [ev[r]['reason'][i] for r in frames]
            if 'depth_edge' in rs:
                reason[i] = 'depth_edge'
            elif 'depth_invalid' in rs:
                reason[i] = 'depth_invalid'
            elif all(x == 'outside' for x in rs):
                reason[i] = 'outside_all'
            else:
                reason[i] = rs[0]

    # long witness table
    wit = []
    for i in range(n):
        for r in frames:
            x = ev[r]
            wit.append(dict(
                cell_key_x=int(keys[i, 0]), cell_key_y=int(keys[i, 1]), cell_key_z=int(keys[i, 2]),
                frame_rel_s=r, frame_header_unix=x['header'], img_time_unix=x['img_time'],
                pose_dt_s=x['pose_dt'], depth_extract_dt_s=x['depth_dt'],
                pixel_u=int(round(x['u'][i])), pixel_v=int(round(x['v'][i])),
                cell_depth_m=float(x['z'][i]),
                background_depth_min_m=float(x['pmin'][i]),
                background_depth_median_m=float(x['med'][i]),
                margin_m=float(x['margin'][i]),
                patch_valid=int(x['n_valid'][i]), patch_mad_m=float(x['mad'][i]),
                patch_range_m=float(x['rng'][i]),
                inside=int(x['inside'][i]), good=int(x['good'][i]),
                free_at_margin=int(x['good'][i] and x['margin'][i] >= MARGIN),
                reason=str(x['reason'][i]),
            ))
    write_csv(args.out / 'tables' / 'witnesses.csv', wit)

    # static reference and consistency
    static_keys, static_centers, static_counts, static_frames, endpoints, static_rows = \
        build_static_reference(ev, C, frames)
    write_csv(args.out / 'tables' / 'static_reference_cells.csv', static_rows)
    cons = static_consistency(ev, endpoints, frames)
    write_csv(args.out / 'tables' / 'static_consistency.csv', cons)
    static = dict(keys=static_keys, centers=static_centers, counts=static_counts,
                  frames=static_frames, rows=static_rows, endpoints=endpoints)

    # maps and scores
    maps = {arm: load_arm(args, arm) for arm in ('off', 'on')}
    args.stationary = stationary_check(args, C, traj, args.rows)
    from scipy.spatial import cKDTree
    plane_dist = {arm: (cKDTree(maps[arm]['planes']).query(C)[0]
                        if len(maps[arm]['planes']) else np.full(n, np.inf))
                  for arm in ('off', 'on')}
    arm_rows = []
    scored = {}
    for m in MARGINS:
        sel = free_by_m[m]
        sc = score_set(keys[sel], C[sel], maps, static)
        scored[m] = sc
        for arm in ('off', 'on'):
            row = dict(margin_m=m, arm=arm, **sc[arm])
            row.update(overlap_both=sc['overlap']['both'],
                       overlap_off_only=sc['overlap']['off_only'],
                       overlap_on_only=sc['overlap']['on_only'])
            arm_rows.append(row)
    write_csv(args.out / 'tables' / 'arm_table.csv', arm_rows)

    # per-cell table
    off_keys = maps['off']['main']
    on_keys = maps['on']['main']
    static_key_set = set(tuple(int(x) for x in k) for k in static_keys)
    per = []
    for i in range(n):
        k = tuple(int(x) for x in keys[i])
        x = ev[int(best_frame[i])] if best_frame[i] >= 0 else None
        # use the best attempt for audit fields; if no good patch use the first frame
        if x is None:
            x = ev[frames[0]]
        attempts = [(ev[r]['margin'][i], r) for r in frames if ev[r]['good'][i]]
        if attempts:
            _bm, br = max(attempts)
            x = ev[br]
            bi = i
            bu, bv = int(round(x['u'][bi])), int(round(x['v'][bi]))
            bz, bmin, bmed, bm = float(x['z'][bi]), float(x['pmin'][bi]), float(x['med'][bi]), float(x['margin'][bi])
            bvalid, bmad, brng = int(x['n_valid'][bi]), float(x['mad'][bi]), float(x['rng'][bi])
            bgrad = float(x['center_grad'][bi]) if 'center_grad' in x else ''
            bframe = br
        else:
            bframe = ''
            bu = bv = bz = bmin = bmed = bm = bvalid = bmad = brng = bgrad = ''
        per.append(dict(
            cell_key_x=k[0], cell_key_y=k[1], cell_key_z=k[2],
            center_x=float(C[i, 0]), center_y=float(C[i, 1]), center_z=float(C[i, 2]),
            n_person_points=int(counts[i]), source_rel_s=';'.join('%.0f' % z for z in sorted(src[i])),
            status='free' if free[i] else 'unknown', reason=str(reason[i]),
            best_frame_rel_s=bframe,
            best_frame_header_unix=float(ev[bframe]['header']) if bframe != '' else '',
            best_pixel_u=bu, best_pixel_v=bv,
            cell_depth_m=bz, background_depth_min_m=bmin, background_depth_median_m=bmed,
            margin_m=bm, patch_valid=bvalid, patch_mad_m=bmad, patch_range_m=brng,
            center_grad_m=bgrad,
            free_frames=';'.join('%.0f' % r for r in frames if free_by_m[MARGIN][i] and ev[r]['good'][i] and ev[r]['margin'][i] >= MARGIN),
            free_frame_count=int(sum(1 for r in frames if ev[r]['good'][i] and ev[r]['margin'][i] >= MARGIN)),
            witness_count=int(sum(1 for r in frames if ev[r]['good'][i])),
            n_outside=int(sum(1 for r in frames if ev[r]['reason'][i] == 'outside')),
            n_depth_invalid=int(sum(1 for r in frames if ev[r]['reason'][i] == 'depth_invalid')),
            n_depth_edge=int(sum(1 for r in frames if ev[r]['reason'][i] == 'depth_edge')),
            n_occluded=int(sum(1 for r in frames if ev[r]['reason'][i] == 'occluded')),
            n_margin_below=int(sum(1 for r in frames if ev[r]['reason'][i] == 'margin_below')),
            low_margin_0_5=int(free[i] and best_margin[i] < 0.5),
            off_exact_main=int(k in off_keys), off_ancestor_only=int(k in maps['off']['anc_only']),
            on_exact_main=int(k in on_keys), on_ancestor_only=int(k in maps['on']['anc_only']),
            off_plane_dist_m=float(plane_dist['off'][i]),
            on_plane_dist_m=float(plane_dist['on'][i]),
            off_plane_0_1=int(plane_dist['off'][i] <= 0.1),
            on_plane_0_1=int(plane_dist['on'][i] <= 0.1),
            static_ref_cell=int(k in static_key_set),
            d25_person_m=float(args.stationary[25.0][i]),
            d27_static_m=float(args.stationary[27.0][i]),
            stationary_conflict=int(min(args.stationary[25.0][i], args.stationary[27.0][i]) < 0.5),
        ))
    write_csv(args.out / 'tables' / 'per_cell.csv', per)

    # unknown reasons
    reasons = Counter(str(reason[i]) for i in range(n) if not free[i])
    write_csv(args.out / 'tables' / 'unknown_reasons.csv',
              [dict(reason=k, cells=v) for k, v in sorted(reasons.items())])

    # overlays
    off_mask = np.array([tuple(int(x) for x in k) in off_keys for k in keys])
    on_mask = np.array([tuple(int(x) for x in k) in on_keys for k in keys])
    make_overlays(args, ev, free, off_mask, on_mask, best_margin, static)

    # summary
    summary = dict(
        schema='tmr-b2-m3-v1',
        date='2026-10-28',
        inputs=dict(bag=str(args.bag), b1=str(args.b1), localization=str(args.loc),
                    annotation=str(args.ann), off_tum=str(args.off_tum)),
        parameters=dict(cell_m=CELL, half_diagonal_m=HALF_DIAG, patch='5x5',
                        patch_min_valid=PATCH_MIN_VALID, patch_max_mad_m=PATCH_MAX_MAD,
                        patch_max_range_m=PATCH_MAX_RANGE, margin_m=MARGIN,
                        margins=list(MARGINS), img_time_offset_s=args.img_offset,
                        depth_scale_m=0.001),
        candidate=dict(n_points=int(sum(counts)), n_cells=int(n),
                       single_point_cells=int((counts == 1).sum()),
                       person_frames=list(PERSON_FRAMES)),
        selected_frames=list(frames),
        frame_scan=scan,
        coverage=dict(n_cells=int(n), free=int(free.sum()), unknown=int(n - free.sum()),
                      free_ratio=float(free.sum()) / n,
                      free_by_margin={str(m): int(free_by_m[m].sum()) for m in MARGINS},
                      free_by_frame={str(r): int((ev[r]['good'] & (ev[r]['margin'] >= MARGIN)).sum()) for r in frames},
                      incremental_free=incremental_free),
        unknown_reasons=dict(reasons),
        arms={str(m): scored[m] for m in MARGINS},
        arm_table=arm_rows,
        static=dict(n_cells=int(len(static_keys)), n_endpoints=int(sum(len(v) for v in endpoints.values())),
                    exact_coverage={arm: int(scored[MARGIN][arm]['static_exact']) for arm in ('off', 'on')},
                    nn_0_1={arm: int(scored[MARGIN][arm]['static_nn_0_1']) for arm in ('off', 'on')},
                    nn_0_2={arm: int(scored[MARGIN][arm]['static_nn_0_2']) for arm in ('off', 'on')},
                    consistency=cons),
        stationarity=dict(
            user_fact='27-33 s stationary person is at a different location from the 7-12 s walking person (user confirmation, 2026-10-28).',
            min_distance_25s_person_m=float(args.stationary[25.0].min()),
            min_distance_27s_static_m=float(args.stationary[27.0].min()),
            conflict_cells=int(sum(min(args.stationary[25.0][i], args.stationary[27.0][i]) < 0.5 for i in range(n))),
            note='No candidate is marked unknown for the later stationary person; this is based on the user-confirmed distinct location plus the 25/27 s label distances.'),
        low_margin_0_5=int(sum(1 for i in range(n) if free[i] and best_margin[i] < 0.5)),
    )
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=1))

    # minimal self-checks
    checks = []
    checks.append(('candidate_cells', n > 0))
    checks.append(('free_plus_unknown', int(free.sum()) + int((~free).sum()) == n))
    checks.append(('same_denominator', scored[MARGIN]['off']['n'] == scored[MARGIN]['on']['n'] == int(free.sum())))
    checks.append(('depth_headers_exact', all(abs(ev[r]['header'] - float(args.rows[r]['header_stamp_unix'])) < 1e-6 for r in frames)))
    checks.append(('depth_extract_exact', all(abs(ev[r]['depth_dt']) < 1e-6 for r in frames)))
    checks.append(('no_stationary_conflict', summary['stationarity']['conflict_cells'] == 0))
    checks.append(('overlays_exist', all((args.out / 'overlays' / f).is_file() for f in
                                         ['witness_%05.2f_projection.png' % frames[0],
                                          'witness_%05.2f_depth.png' % frames[0],
                                          'witness_%05.2f_zoom.png' % frames[0]])))
    # one manual margin recomputation for the first free cell
    i0 = int(np.nonzero(free)[0][0])
    r0 = next(r for r in frames if ev[r]['good'][i0] and ev[r]['margin'][i0] >= MARGIN)
    x0 = ev[r0]
    patch = np.array([x0['depth'][x0['vi'][i0] + dy, x0['ui'][i0] + dx]
                      for dy in range(-PATCH_RAD, PATCH_RAD + 1)
                      for dx in range(-PATCH_RAD, PATCH_RAD + 1)])
    manual = float(patch.min() - (x0['z'][i0] + HALF_DIAG))
    checks.append(('manual_margin', abs(manual - float(x0['margin'][i0])) < 1e-9))
    for name, ok in checks:
        print('check %-24s %s' % (name, 'OK' if ok else 'FAIL'))
        if not ok:
            raise SystemExit('self-check failed: %s' % name)

    print('\nfree %d / %d, unknown %d' % (free.sum(), n, n - free.sum()))
    print('unknown reasons:', dict(reasons))
    for m in MARGINS:
        s = scored[m]
        print('margin %.1f N=%d  OFF exact/plane0.1 %d/%d  ON %d/%d  static0.1 %d/%d'
              % (m, s['off']['n'], s['off']['exact_main'], s['off']['plane_0_1'],
                 s['on']['exact_main'], s['on']['plane_0_1'],
                 s['off']['static_nn_0_1'], s['on']['static_nn_0_1']))
    print('wrote', args.out)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bag', type=Path, default=BAG)
    ap.add_argument('--b1', type=Path, default=B1)
    ap.add_argument('--loc', type=Path, default=LOC)
    ap.add_argument('--ann', type=Path, default=ANN)
    ap.add_argument('--out', type=Path, default=OUT)
    ap.add_argument('--off-tum', type=Path, default=OFF_TUM)
    ap.add_argument('--img-offset', type=float, default=base.IMG_TIME_OFFSET)
    ap.add_argument('--frames', default=','.join('%.0f' % x for x in DEFAULT_FRAMES),
                    help='selected empty witness frames (default 5,6,13,4)')
    ap.add_argument('--depth-tol', type=float, default=0.03)
    ap.add_argument('--extract-depth', action='store_true')
    ap.add_argument('--analyze', action='store_true')
    args = ap.parse_args()
    args.frames = tuple(float(x) for x in args.frames.split(',') if x.strip())
    for sub in ('cache/depth', 'tables', 'overlays', 'logs'):
        (args.out / sub).mkdir(parents=True, exist_ok=True)
    if args.extract_depth:
        extract_depth(args)
        return
    # analysis is the default
    analyze(args)


if __name__ == '__main__':
    main()
