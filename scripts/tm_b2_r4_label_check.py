#!/usr/bin/env python3
"""Minimal 8/10/12 s label check for B2-R4.

For each already-labelled RGB image, choose the nearest confirmed D5 frame whose
native source stamp is within 50 ms of RGB header + 0.1 s.  Project that frame's
confirmed XYZ into the existing person and static masks and compare with the
same-frame licensed depth.  All static polygons in the completed JSON are
rasterized; person wins on overlap and outside both masks is unknown.  No label
is invented and 3D static distance < 0.1 m is only an auxiliary candidate flag.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import tm_b2_map_pilot as base  # noqa: E402
import tm_b2_m3 as m3  # noqa: E402
import tm_b2_r4_analyze as ana  # noqa: E402

ANN = Path('output/s6/tmr_preflight/b2_prepare/annotation')
DEPTH = Path('output/s6/tmr_preflight/b2_map_pilot/cache/depth_labeled')
OUT = ana.OUT / 'label_check'
FRAMES = (8.0, 10.0, 12.0)
TOL = 0.05
PATCH_RAD = 2
PATCH_MIN_VALID = 23
PATCH_MAX_MAD = 0.02
PATCH_MAX_RANGE = 0.10
DEPTH_TOL = 0.10


def jsonl(path: Path):
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True,
                               default=lambda o: o.tolist()
                               if isinstance(o, np.ndarray) else o.item()) + '\n')


def depth_patch(depth, u, v):
    h, w = depth.shape
    ui = int(round(u)); vi = int(round(v))
    if ui < PATCH_RAD or vi < PATCH_RAD or ui >= w - PATCH_RAD or vi >= h - PATCH_RAD:
        return None
    p = depth[vi - PATCH_RAD:vi + PATCH_RAD + 1,
              ui - PATCH_RAD:ui + PATCH_RAD + 1]
    valid = p[(p > 0.3) & (p < 12.0)]
    if len(valid) < PATCH_MIN_VALID:
        return None
    med = float(np.median(valid))
    mad = float(np.median(np.abs(valid - med)))
    rng = float(valid.max() - valid.min())
    if mad > PATCH_MAX_MAD or rng > PATCH_MAX_RANGE:
        return None
    return dict(center=float(depth[vi, ui]), median=med, mad=mad, rng=rng,
                n_valid=int(len(valid)))


def nearest(P, C):
    if len(C) == 0:
        return float('nan')
    return float(np.sqrt(((P[None, :] - C) ** 2).sum(axis=1)).min())


def select_frame(frames, target):
    cand = [f for f in frames
            if f.get('state') == 'confirmed' and f['_source_stamp'] is not None
            and abs(f['_source_stamp'] - target) <= TOL]
    cand.sort(key=lambda f: (-len(f.get('confirmed_points') or []),
                             abs(f['_source_stamp'] - target),
                             f['_source_stamp']))
    return cand[0] if cand else None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'overlays').mkdir(parents=True, exist_ok=True)
    ref, cand_keys, cand_centers = ana.load_ref()
    alignment = json.loads((ana.OUT / 'alignment.json').read_text())['relation']
    rot = np.asarray(alignment['rotation_est_to_ref'])
    trans = np.asarray(alignment['translation'])
    frames, _ = ana.build_frames(ana.source_map())
    source = m3.read_source(ANN)
    rows = []
    events = []
    for rel in FRAMES:
        row = source[rel]
        target = float(row['header_stamp_unix']) + base.IMG_TIME_OFFSET
        frame = select_frame(frames, target)
        rec = dict(label_rel_s=rel, label_header_unix=float(row['header_stamp_unix']),
                   label_source_target_unix=target,
                   label_image=str(ANN / row['image_relpath']))
        if frame is None:
            rec['status'] = 'missing_no_confirmed_frame_within_50ms'
            events.append(rec)
            continue
        dt = float(frame['_source_stamp']) - target
        rec.update(status='matched', d5_source_rel_s=frame['_source_rel'],
                   d5_source_unix=float(frame['_source_stamp']),
                   d5_header_seq=(frame.get('source') or {}).get('header_seq'),
                   dt_ms=dt * 1e3,
                   n_confirmed_points=len(frame.get('confirmed_points') or []),
                   n_confirmed_cells=int((frame.get('counts') or {}).get(
                       'n_confirmed_cells') or 0))
        img = cv2.imread(str(ANN / row['image_relpath']))
        depth = m3.load_depth(DEPTH / ('dep_%05.2f.png' % rel))
        depth_rows = depth if depth is not None else None
        _d, masks, _shapes, _w, _h = base.load_label(ANN / 'completed' /
                                                     m3.LABEL_FILES[rel])
        pm = masks.get('person')
        sm = masks.get('static')
        if pm is None:
            pm = np.zeros((480, 640), np.uint8)
        if sm is None:
            sm = np.zeros((480, 640), np.uint8)
        person = pm > 0
        # The loader already gives person priority over static.  Keep the
        # explicit AND as a guard; outside both masks is never auto-static.
        static = (sm > 0) & ~person
        kernel = np.ones((5, 5), np.uint8)
        labels_any = (person | static).astype(np.uint8)
        boundary = (cv2.dilate(labels_any, kernel) -
                    cv2.erode(labels_any, kernel)) > 0
        t = target
        if t < float(ref['ref_traj'].a[0, 0]) or t > float(ref['ref_traj'].a[-1, 0]):
            rec['status'] = 'missing_reference_pose'
            events.append(rec)
            continue
        p, R, pose_dt, _ = ref['ref_traj'].interp(t)
        rec['pose_dt_s'] = pose_dt
        P = np.asarray(frame.get('confirmed_points') or [], dtype=float).reshape(-1, 3)
        counts = dict(person_valid=0, person_occluded=0, person_depth_mismatch=0,
                      static_valid=0, static_occluded=0, static_depth_mismatch=0,
                      outside_label_visible=0, outside_label_occluded=0,
                      outside_label_depth_mismatch=0, depth_edge=0,
                      projection_outside=0, mask_edge=0)
        pts = []
        if img is not None:
            for k in range(len(P)):
                Pr = rot @ P[k] + trans
                Pc = base.world_to_cam(Pr[None, :], p, R)[0]
                u, v, z = base.project(Pc[None, :])
                u = float(u[0]); v = float(v[0]); z = float(z[0])
                inside = (z > 0.3 and 0 <= u < img.shape[1] and 0 <= v < img.shape[0])
                if not inside:
                    cls = 'unknown_projection_outside'
                    counts['projection_outside'] += 1
                    st = None
                    in_person = False
                    in_static = False
                    edge = False
                else:
                    vi = int(round(v)); ui = int(round(u))
                    st = depth_patch(depth_rows, u, v) if depth_rows is not None else None
                    in_person = bool(person[vi, ui])
                    in_static = bool(static[vi, ui])
                    edge = bool(boundary[vi, ui])
                    if st is None:
                        cls = 'unknown_depth_edge'
                        counts['depth_edge'] += 1
                    elif edge:
                        cls = 'unknown_mask_edge'
                        counts['mask_edge'] += 1
                    else:
                        d = st['median']
                        if in_person:
                            if abs(d - z) <= DEPTH_TOL:
                                cls = 'person_valid'
                                counts['person_valid'] += 1
                            elif d < z - DEPTH_TOL:
                                cls = 'unknown_person_occluded'
                                counts['person_occluded'] += 1
                            else:
                                cls = 'unknown_person_depth_mismatch'
                                counts['person_depth_mismatch'] += 1
                        elif in_static:
                            if abs(d - z) <= DEPTH_TOL:
                                cls = 'static_valid'
                                counts['static_valid'] += 1
                            elif d < z - DEPTH_TOL:
                                cls = 'unknown_static_occluded'
                                counts['static_occluded'] += 1
                            else:
                                cls = 'unknown_static_depth_mismatch'
                                counts['static_depth_mismatch'] += 1
                        else:
                            if abs(d - z) <= DEPTH_TOL:
                                cls = 'unknown_outside_label_visible'
                                counts['outside_label_visible'] += 1
                            elif d < z - DEPTH_TOL:
                                cls = 'unknown_outside_label_occluded'
                                counts['outside_label_occluded'] += 1
                            else:
                                cls = 'unknown_outside_label_depth_mismatch'
                                counts['outside_label_depth_mismatch'] += 1
                sd = nearest(Pr, ref['endpoint_xyz'])
                pd = nearest(Pr, cand_centers)
                pts.append(dict(classification=cls, u=u, v=v, z=z,
                                depth=None if st is None else st['median'],
                                depth_minus_z=(None if st is None else st['median'] - z),
                                in_person_mask=in_person, in_static_mask=in_static, mask_edge=edge,
                                person_distance_m=pd, static_distance_m=sd,
                                static_candidate_3d=bool(sd <= 0.1),
                                point_run=P[k].tolist(), point_ref=Pr.tolist()))
        rec['counts'] = counts
        rec['points'] = pts
        events.append(rec)
        for pt in pts:
            rows.append(dict(label_rel_s=rel, d5_source_rel_s=rec['d5_source_rel_s'],
                             dt_ms=rec['dt_ms'], header_seq=rec['d5_header_seq'],
                             **{k: pt[k] for k in
                                ('classification', 'u', 'v', 'z', 'depth',
                                 'depth_minus_z', 'in_person_mask', 'in_static_mask', 'mask_edge',
                                 'person_distance_m', 'static_distance_m',
                                 'static_candidate_3d')}))
        if rel in (8.0, 10.0):
            draw = img.copy() if img is not None else None
            if draw is not None:
                contours, _ = cv2.findContours(person.astype(np.uint8),
                                               cv2.RETR_EXTERNAL,
                                               cv2.CHAIN_APPROX_SIMPLE)
                cv2.drawContours(draw, contours, -1, (0, 255, 255), 1)
                contours, _ = cv2.findContours(static.astype(np.uint8),
                                               cv2.RETR_EXTERNAL,
                                               cv2.CHAIN_APPROX_SIMPLE)
                cv2.drawContours(draw, contours, -1, (255, 255, 0), 1)
                colors = {'person_valid': (0, 200, 0),
                          'static_valid': (0, 0, 255),
                          'unknown_outside_label_visible': (150, 150, 150),
                          'unknown_outside_label_occluded': (200, 120, 0),
                          'unknown_depth_edge': (0, 0, 255),
                          'unknown_mask_edge': (0, 0, 255)}
                for pt in pts:
                    if 0 <= pt['u'] < draw.shape[1] and 0 <= pt['v'] < draw.shape[0]:
                        color = colors.get(pt['classification'], (180, 180, 180))
                        cv2.circle(draw, (int(round(pt['u'])), int(round(pt['v']))),
                                   5, color, 2)
                cv2.putText(draw, '%g s label check: D5 src=%.3fs dt=%+.1fms' %
                            (rel, rec['d5_source_rel_s'], rec['dt_ms']),
                            (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                            (0, 255, 255), 1)
                overlay = OUT / 'overlays' / ('%gs_label_check.png' % rel)
                cv2.imwrite(str(overlay), draw)
                rec['overlay'] = str(overlay)
    write_json(OUT / 'label_check.json', {
        'schema': 'tmr-b2-r4-label-check-v1',
        'note': '8/10/12 completed JSON contains person and static polygons; '
                'both are rasterized, person wins on overlap, and outside both '
                'masks is unknown (never auto-static). 3D static distance <0.1 m '
                'is an auxiliary candidate flag only.',
        'selection_rule': 'D5 confirmed frame within 50 ms of RGB header + 0.1 s; '
                          'prefer more confirmed points, then nearest.',
        'frames': events})
    if rows:
        with open(OUT / 'label_check.csv', 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader(); w.writerows(rows)
    print(json.dumps({e['label_rel_s']: {k: e.get(k) for k in
        ('status', 'dt_ms', 'd5_source_rel_s', 'header_seq', 'counts')}
        for e in events}, indent=2))


if __name__ == '__main__':
    main()
