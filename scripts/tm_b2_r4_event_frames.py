#!/usr/bin/env python3
"""Synchronous event-frame check for B2-R4 (offline bag read only).

For each selected event, choose the original RGB frame whose header + 0.1 s is
within 50 ms of the event source stamp, then the aligned depth frame within
50 ms of that RGB header.  Project with the reference pose at the event time.
No ROS replay, no detector change and no new human label is produced.
"""
from __future__ import annotations

import argparse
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

BAG = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag')
RGB_TOPIC = '/camera/color/image_raw/compressed'
DEPTH_TOPIC = '/camera/aligned_depth_to_color/image_raw/compressedDepth'
CELL = 0.1
TOL = 0.05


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


def event_specs():
    summary = json.loads((ana.OUT / 'summary.json').read_text())
    frames, _ = ana.build_frames(ana.source_map())
    mapping = ana.source_map()
    ref, cand_keys, cand_centers = ana.load_ref()
    run = ana.load_run()
    align = json.loads((ana.OUT / 'alignment.json').read_text())['relation']
    rot = np.array(align['rotation_est_to_ref'])
    trans = np.array(align['translation'])
    events = []

    first = summary['first_confirmed']
    events.append(dict(
        name='first_post_warmup', source_rel_s=first['source_rel_s'],
        header_seq=first['header_seq'],
        points=first['points'], labels=['confirmed'] * len(first['points'])))

    def points_for(seq, mode):
        row = next(r for r in frames
                   if int((r.get('source') or {}).get('header_seq', -1)) == int(seq))
        P = np.asarray(row.get('confirmed_points') or [], dtype=float).reshape(-1, 3)
        Pr = ana.transform(P, rot, trans)
        flags = ana.classify(Pr, ref, cand_keys, cand_centers)
        cats = ana.category(flags)
        if mode == 'person_exact':
            idx = np.nonzero(flags['person'])[0]
        elif mode == 'static_exact':
            idx = np.nonzero(flags['static'])[0]
        elif mode == 'static_near':
            idx = np.nonzero(flags['static_near'])[0]
        else:
            idx = np.arange(len(P))
        return row, P[idx], [str(cats[i]) for i in idx]

    row, P, cats = points_for(278, 'person_exact')
    events.append(dict(
        name='first_person_exact', source_rel_s=row['_source_rel'],
        header_seq=278, points=P.tolist(), labels=cats))
    row, P, cats = points_for(386, 'static_exact')
    events.append(dict(
        name='first_static_exact', source_rel_s=row['_source_rel'],
        header_seq=386, points=P.tolist(), labels=cats))
    row, P, cats = points_for(406, 'static_exact')
    events.append(dict(
        name='static_exact_10p46', source_rel_s=row['_source_rel'],
        header_seq=406, points=P.tolist(), labels=cats))
    row, P, cats = points_for(470, 'static_exact')
    events.append(dict(
        name='static_exact_12p06', source_rel_s=row['_source_rel'],
        header_seq=470, points=P.tolist(), labels=cats))
    row, P, cats = points_for(448, 'static_near')
    events.append(dict(
        name='static_main_removed', source_rel_s=row['_source_rel'],
        header_seq=448, points=P.tolist(), labels=cats))

    # The main deleted point of the 11.525 s event is exactly one point; keep it
    # separately even if the same frame has other near points.
    removed = [r for r in jsonl(ana.RUN / 'dyn_cleanup.jsonl.removed.jsonl')
               if int(r.get('header_seq', -1)) == 448]
    main = [r for r in removed if r.get('role') == 'main']
    if main:
        Pmain = np.asarray([r['point'] for r in main], dtype=float)
        events[-1]['main_points'] = Pmain.tolist()
    return events, ref, cand_keys, cand_centers, rot, trans


def load_bag_candidates(events):
    import rosbag
    targets = [float(e['source_rel_s']) + ana.BAG_ORIGIN for e in events]
    rgb = {}
    dep_lists = {i: [] for i in range(len(events))}
    dep = {}
    bag = rosbag.Bag(str(BAG))
    stop = max(targets) + 1.0
    try:
        for topic, msg, rec_t in bag.read_messages(topics=[RGB_TOPIC, DEPTH_TOPIC]):
            stamp = float(msg.header.stamp.to_sec())
            if stamp > stop:
                break
            if topic == RGB_TOPIC:
                for i, target in enumerate(targets):
                    dt = stamp - (target - base.IMG_TIME_OFFSET)
                    if abs(dt) <= TOL:
                        old = rgb.get(i)
                        if old is None or abs(dt) < abs(old[0]):
                            rgb[i] = (dt, stamp, msg, float(rec_t.to_sec()))
            else:
                # Depth is aligned to the colour header; collect independently
                # because bag order can put the depth message before RGB.
                for i, target in enumerate(targets):
                    if abs(stamp - (target - base.IMG_TIME_OFFSET)) <= TOL + 0.01:
                        dep_lists[i].append((stamp, msg, float(rec_t.to_sec())))
    finally:
        bag.close()
    for i in range(len(events)):
        if i not in rgb or not dep_lists[i]:
            continue
        rgb_stamp = rgb[i][1]
        cand = min(dep_lists[i], key=lambda x: abs(x[0] - rgb_stamp))
        dt = cand[0] - rgb_stamp
        if abs(dt) <= TOL:
            dep[i] = (dt, cand[0], cand[1], cand[2])
    return rgb, dep


def depth_stats(depth, u, v, rad=2):
    h, w = depth.shape
    ui = int(round(u)); vi = int(round(v))
    if ui < rad or vi < rad or ui >= w - rad or vi >= h - rad:
        return None
    patch = depth[vi - rad:vi + rad + 1, ui - rad:ui + rad + 1] * 0.001
    valid = patch[(patch > 0.3) & (patch < 12.0)]
    if not len(valid):
        return None
    return dict(center=float(depth[vi, ui] * 0.001),
                median=float(np.median(valid)),
                min=float(valid.min()), max=float(valid.max()),
                n_valid=int(len(valid)))


def nearest(P, C):
    if len(C) == 0:
        return float('nan')
    return float(np.sqrt(((P[None, :] - C) ** 2).sum(axis=1)).min())


def classify_point(P_ref, Pc, depth, ref, cand_keys, cand_centers,
                   rgb_ok, depth_ok):
    u, v, z = base.project(Pc[None, :])
    u = float(u[0]); v = float(v[0]); z = float(z[0])
    inside = (depth is not None and z > 0.3 and 0 <= u < depth.shape[1]
              and 0 <= v < depth.shape[0])
    st = depth_stats(depth, u, v) if inside else None
    person_cell = tuple(int(x) for x in np.floor(P_ref / CELL).astype(int)) in cand_keys
    static_cell = tuple(int(x) for x in np.floor(P_ref / CELL).astype(int)) in ref['static_cells']
    person_dist = nearest(P_ref, cand_centers)
    static_dist = nearest(P_ref, ref['endpoint_xyz'])
    person_near = person_cell or person_dist <= 0.1
    static_near = static_cell or static_dist <= 0.1
    visible = False
    occluded = False
    depth_mismatch = False
    if st is not None:
        d = st['median']
        visible = abs(d - z) <= 0.15
        occluded = d < z - 0.15
        depth_mismatch = d > z + 0.15
    if not inside:
        cls = 'unknown_projection_outside_image'
    elif not (rgb_ok and depth_ok and st is not None):
        cls = 'unknown_insufficient_sync'
    elif person_near and static_near:
        cls = 'unknown_overlap'
    elif person_near and visible:
        cls = 'person_visible'
    elif person_near and occluded:
        cls = 'unknown_occluded_by_person'
    elif static_near and visible:
        cls = 'static_candidate_visible'
    elif static_near and occluded:
        cls = 'unknown_occluded_static_candidate'
    elif visible:
        cls = 'unknown_visible_outside_reference'
    elif occluded:
        cls = 'unknown_occluded_outside_reference'
    else:
        cls = 'unknown_depth_mismatch_outside_reference'
    return dict(u=u, v=v, z=z, depth=st, visible=visible, occluded=occluded,
                depth_mismatch=depth_mismatch,
                person_cell=person_cell, static_cell=static_cell,
                person_distance_m=person_dist, static_distance_m=static_dist,
                person_near=person_near, static_near=static_near,
                classification=cls)


def draw_rgb(img, rows, title, path):
    out = img.copy()
    colors = {
        'person_visible': (0, 200, 0),
        'static_candidate_visible': (0, 0, 255),
        'unknown_occluded_static_candidate': (0, 128, 255),
        'unknown_occluded_by_person': (255, 0, 255),
        'unknown_visible_outside_reference': (180, 180, 180),
        'unknown_insufficient_sync': (0, 0, 0),
        'unknown_overlap': (255, 255, 0),
    }
    for r in rows:
        color = colors.get(r['classification'], (200, 200, 200))
        cv2.circle(out, (int(round(r['u'])), int(round(r['v']))), 5, color, 2)
        cv2.drawMarker(out, (int(round(r['u'])), int(round(r['v']))),
                       color, cv2.MARKER_CROSS, 8, 1)
    cv2.putText(out, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                (0, 255, 255), 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), out)


def draw_depth(depth, rows, title, path):
    vis = np.clip(depth * 0.001 / 6.0, 0.0, 1.0)
    vis = (vis * 255.0).astype(np.uint8)
    out = cv2.applyColorMap(vis, cv2.COLORMAP_TURBO)
    for r in rows:
        cv2.circle(out, (int(round(r['u'])), int(round(r['v']))), 5, (255, 255, 255), 2)
    cv2.putText(out, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                (255, 255, 255), 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, default=ana.OUT / 'event_frames')
    args = ap.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    events, ref, cand_keys, cand_centers, rot, trans = event_specs()
    rgb, dep = load_bag_candidates(events)
    result = dict(schema='tmr-b2-r4-event-projection-v1',
                  bag=str(BAG), rgb_topic=RGB_TOPIC, depth_topic=DEPTH_TOPIC,
                  binding='RGB header + 0.1 s matched to native source stamp, '
                          'tolerance 0.05 s; depth matched to RGB header, '
                          'tolerance 0.05 s',
                  events=[])
    for i, ev in enumerate(events):
        rec = dict(name=ev['name'], source_rel_s=ev['source_rel_s'],
                   header_seq=ev['header_seq'])
        rget = rgb.get(i)
        dget = dep.get(i)
        rec['rgb_ok'] = bool(rget is not None and abs(rget[0]) <= TOL)
        rec['depth_ok'] = bool(dget is not None and abs(dget[0]) <= TOL)
        if rget is not None:
            rec['rgb_header_unix'] = rget[1]
            rec['rgb_header_plus_0p1_minus_source_s'] = rget[0]
            rec['rgb_dt_s'] = rget[0]
        if dget is not None:
            rec['depth_header_unix'] = dget[1]
            rec['depth_minus_rgb_s'] = dget[0]
        if not (rget and dget):
            rec['classification'] = 'unknown_no_synchronous_frame'
            result['events'].append(rec)
            continue
        img = base.decode_compressed(rget[2].data)
        dimg, _hdr = base.decode_depth(dget[2].data)
        if img is None or dimg is None:
            rec['classification'] = 'unknown_decode_failed'
            result['events'].append(rec)
            continue
        rgb_path = out / ('%s_rgb.png' % ev['name'])
        depth_path = out / ('%s_depth.png' % ev['name'])
        cv2.imwrite(str(rgb_path), img)
        cv2.imwrite(str(depth_path), dimg)
        rec['rgb_path'] = str(rgb_path)
        rec['depth_path'] = str(depth_path)

        t_event = ev['source_rel_s'] + ana.BAG_ORIGIN
        p, R, pose_dt, _ = ref['ref_traj'].interp(t_event)
        rec['pose_dt_s'] = pose_dt
        rows = []
        for label, P in zip(ev.get('labels', []), ev['points']):
            P = np.asarray(P, dtype=float)
            P_ref = rot @ P + trans
            Pc = base.world_to_cam(P_ref[None, :], p, R)[0]
            c = classify_point(P_ref, Pc, dimg, ref, cand_keys, cand_centers,
                               rec['rgb_ok'], rec['depth_ok'])
            c.update(label=label, point_run=P.tolist(), point_ref=P_ref.tolist())
            rows.append(c)
        if ev.get('main_points'):
            for P in ev['main_points']:
                P = np.asarray(P, dtype=float)
                P_ref = rot @ P + trans
                Pc = base.world_to_cam(P_ref[None, :], p, R)[0]
                c = classify_point(P_ref, Pc, dimg, ref, cand_keys, cand_centers,
                                   rec['rgb_ok'], rec['depth_ok'])
                c.update(label='main_removed', point_run=P.tolist(),
                         point_ref=P_ref.tolist())
                rows.append(c)
        rec['points'] = rows
        rec['classification'] = sorted({r['classification'] for r in rows})
        rec['n_static_candidate_visible'] = sum(
            1 for r in rows if r['classification'] == 'static_candidate_visible')
        rec['n_occluded_static_candidate'] = sum(
            1 for r in rows if r['classification'] == 'unknown_occluded_static_candidate')
        rec['n_person_visible'] = sum(
            1 for r in rows if r['classification'] == 'person_visible')
        rec['n_unknown'] = sum(
            1 for r in rows if r['classification'].startswith('unknown'))
        title = '%s src=%.3fs rgb_dt=%+.1fms depth_dt=%+.1fms' % (
            ev['name'], ev['source_rel_s'], rec['rgb_dt_s'] * 1e3,
            rec['depth_minus_rgb_s'] * 1e3)
        draw_rgb(img, rows, title, out / ('%s_projection.png' % ev['name']))
        draw_depth(dimg, rows, title, out / ('%s_depth_projection.png' % ev['name']))
        result['events'].append(rec)
    write_json(out / 'event_projection.json', result)
    rows = []
    for ev in result['events']:
        for p in ev.get('points', []):
            rows.append(dict(
                event=ev['name'], source_rel_s=ev['source_rel_s'],
                header_seq=ev['header_seq'], label=p['label'],
                classification=p['classification'], u=p['u'], v=p['v'],
                camera_z_m=p['z'],
                depth_median_m=(None if p['depth'] is None else p['depth']['median']),
                depth_min_m=(None if p['depth'] is None else p['depth']['min']),
                depth_minus_z_m=(None if p['depth'] is None
                                 else p['depth']['median'] - p['z']),
                person_distance_m=p['person_distance_m'],
                static_distance_m=p['static_distance_m'],
                person_cell=p['person_cell'], static_cell=p['static_cell'],
                point_run=';'.join('%.6f' % x for x in p['point_run']),
                point_ref=';'.join('%.6f' % x for x in p['point_ref']),
            ))
    if rows:
        with open(out / 'event_projection.csv', 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print(json.dumps({e['name']: {
        'src': e['source_rel_s'], 'rgb_dt_s': e.get('rgb_dt_s'),
        'depth_minus_rgb_s': e.get('depth_minus_rgb_s'),
        'classification': e.get('classification'),
        'points': [{k: p.get(k) for k in
                    ('label', 'classification', 'u', 'v', 'z', 'depth',
                     'person_distance_m', 'static_distance_m',
                     'person_cell', 'static_cell')}
                   for p in e.get('points', [])]}
        for e in result['events']}, indent=2, default=lambda o: o.item()
        if isinstance(o, np.generic) else o))


if __name__ == '__main__':
    main()
