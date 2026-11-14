#!/usr/bin/env python3
"""B2-R4 analysis: one 15 s ON run across the 6 s warm-up boundary.

Only the already existing M3 references are used (369 person candidate cells,
327 static reference cells / 390 endpoints).  The new run is aligned to the
common B1 OFF camera_init with the same pre-deletion full-SE(3) attitude
relation used by B2-R; position-only Umeyama is reported but not used.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import tm_b2_map_pilot as base  # noqa: E402
import tm_b2_m3 as m3  # noqa: E402
import tm_b2_r30_analyze as r30  # noqa: E402

R4 = ROOT / 'output/s6/tmr_preflight/b2_r4'
RUN = R4 / 'on'
ANN = ROOT / 'output/s6/tmr_preflight/b2_prepare/annotation'
OUT = R4 / 'analysis'
CELL = 0.1
BAG_ORIGIN = 1732437229.399620
SEGMENT_ORDER = ('protected', 'exit_to_person', 'person',
                 'departure_transition', 'departure')


def jsonl(path: Path):
    if not path.is_file():
        return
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


def write_csv(path: Path, rows, fields=None):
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


def segment_of(rel, warmup_end_rel, warmup_active=False):
    """Actual warm-up flag first; then source-time bands after the real end."""
    if warmup_active:
        return 'protected'
    if rel is None:
        return 'unmapped'
    if warmup_end_rel is None:
        warmup_end_rel = 6.0
    if rel < float(warmup_end_rel) - 1e-9:
        return 'protected'
    if rel < 7.0:
        return 'exit_to_person'
    if rel < 12.0:
        return 'person'
    if rel < 13.0:
        return 'departure_transition'
    return 'departure'


def source_map():
    mapping = {}
    for row in jsonl(RUN / 'dyn_cleanup.jsonl'):
        if row.get('event') != 'cloud_published':
            continue
        seq = int(row.get('header_seq', -1))
        stamp = row.get('source_stamp')
        if stamp is None or float(stamp) <= 0.0 or seq in mapping:
            continue
        mapping[seq] = float(stamp)
    return mapping


def keys_of(P):
    if len(P) == 0:
        return np.zeros((0, 3), dtype=np.int64)
    return np.floor(np.asarray(P, dtype=float) / CELL).astype(np.int64)


def key_set(P):
    return {tuple(int(x) for x in row) for row in keys_of(P)}


def near_flags(P, centers, radius=0.1):
    if len(P) == 0:
        return np.zeros(0, dtype=bool)
    if len(centers) == 0:
        return np.zeros(len(P), dtype=bool)
    d2 = ((P[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
    return np.sqrt(d2.min(axis=1)) <= radius


def nearest_distance(P, centers):
    if len(P) == 0:
        return np.zeros(0, dtype=float)
    if len(centers) == 0:
        return np.full(len(P), np.nan)
    d2 = ((P[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
    return np.sqrt(d2.min(axis=1))


def classify(P_ref, ref, cand_keys, cand_centers):
    """Independent static-reference and person-region flags."""
    K = keys_of(P_ref)
    person = np.array([tuple(int(x) for x in row) in cand_keys for row in K],
                      dtype=bool) if len(K) else np.zeros(0, dtype=bool)
    static = np.array([tuple(int(x) for x in row) in ref['static_cells'] for row in K],
                      dtype=bool) if len(K) else np.zeros(0, dtype=bool)
    person_near = near_flags(P_ref, cand_centers, 0.1)
    static_dist = nearest_distance(P_ref, ref['endpoint_xyz'])
    static_near = static_dist <= 0.1
    return dict(person=person, person_near=person_near,
                static=static, static_near=static_near,
                static_distance=static_dist)


def category(flags):
    return np.where(flags['static'] | flags['static_near'], 'static_ref',
                    np.where(flags['person'] | flags['person_near'],
                             'person_ref', 'unknown'))


def transform(P, rot, trans):
    P = np.asarray(P, dtype=float)
    return (rot @ P.T).T + trans if len(P) else P


def load_ref():
    ref = r30.load_reference()
    cand = np.load(r30.M3 / 'tables/candidate_cells.npy')
    cand_keys = {tuple(int(x) for x in row) for row in cand}
    cand_centers = (cand + 0.5) * CELL
    return ref, cand_keys, cand_centers


def load_run():
    r30.OUT = R4
    r30.ARM = {'on': 'on'}
    run = r30.load_run('on')
    run['bag_start'] = BAG_ORIGIN
    return run


def first_deletion(mapping):
    for row in jsonl(RUN / 'dyn_cleanup.jsonl'):
        if row.get('event') != 'status_executed':
            continue
        if (int(row.get('lio_points_removed') or 0) > 0 or
                int(row.get('vio_points_removed') or 0) > 0):
            seq = int(row.get('header_seq', -1))
            stamp = mapping.get(seq)
            if stamp is None and row.get('last_source_stamp') is not None:
                stamp = float(row['last_source_stamp'])
            return stamp, row
    return None, None


def build_frames(mapping):
    frames = []
    for row in jsonl(RUN / 'node_frames.jsonl'):
        if row.get('kind') != 'frame':
            continue
        seq = int((row.get('source') or {}).get('header_seq', -1))
        stamp = mapping.get(seq)
        row['_source_stamp'] = stamp
        row['_source_rel'] = None if stamp is None else stamp - BAG_ORIGIN
        row['_warmup_active'] = bool((row.get('warmup') or {}).get('active'))
        row['_warmup_state'] = (row.get('warmup') or {}).get('state')
        frames.append(row)
    warmup_end_rel = next((r['_source_rel'] for r in frames
                           if r['_warmup_state'] == 'end'), None)
    if warmup_end_rel is None:
        active = [r['_source_rel'] for r in frames
                  if r['_warmup_active'] and r['_source_rel'] is not None]
        warmup_end_rel = max(active) if active else None
    for row in frames:
        row['_segment'] = segment_of(row['_source_rel'], warmup_end_rel,
                                     row['_warmup_active'])
    return frames, warmup_end_rel


def build_cleanup(mapping, warmup_end_rel):
    events = []
    for row in jsonl(RUN / 'dyn_cleanup.jsonl'):
        if row.get('event') != 'status_executed':
            continue
        seq = int(row.get('header_seq', -1))
        stamp = mapping.get(seq)
        if stamp is None and row.get('last_source_stamp') is not None:
            stamp = float(row['last_source_stamp'])
        rel = None if stamp is None else stamp - BAG_ORIGIN
        main = int(row.get('removed_main_points')
                   if row.get('removed_main_points') is not None
                   else (int(row.get('lio_points_removed') or 0)
                         - int(row.get('lio_ancestor_copy_points_removed') or 0)))
        events.append(dict(
            header_seq=seq, header_ts=row.get('header_ts'),
            source_stamp=stamp, source_rel_s=rel,
            segment=segment_of(rel, warmup_end_rel),
            executed_cells=int(row.get('executed_cells') or 0),
            lio_points_removed=int(row.get('lio_points_removed') or 0),
            ancestor_removed=int(row.get('lio_ancestor_copy_points_removed') or 0),
            main_removed=main,
            vio_points_removed=int(row.get('vio_points_removed') or 0),
            audit_records=int(row.get('removed_audit_records') or 0),
            audit_complete=bool(row.get('removed_audit_complete', False)),
        ))
    return events


def load_removed(mapping, warmup_end_rel):
    rows = []
    for row in jsonl(RUN / 'dyn_cleanup.jsonl.removed.jsonl'):
        if row.get('event') != 'status_executed':
            continue
        seq = int(row.get('header_seq', -1))
        stamp = mapping.get(seq)
        if stamp is None and row.get('source_stamp') is not None:
            stamp = float(row['source_stamp'])
        rel = None if stamp is None else stamp - BAG_ORIGIN
        rows.append(dict(
            header_seq=seq, source_stamp=stamp, source_rel_s=rel,
            segment=segment_of(rel, warmup_end_rel), role=str(row.get('role', '')),
            cell=[int(x) for x in row.get('cell', [])],
            point=[float(x) for x in row.get('point', [])],
        ))
    return rows


def image_row(rel):
    rows = m3.read_source(ANN)
    return rows.get(float(rel))


def pose_for_image(ref, rel):
    row = image_row(rel)
    if row is None:
        return None
    t = float(row['header_stamp_unix']) + base.IMG_TIME_OFFSET
    if t < float(ref['ref_traj'].a[0, 0]) or t > float(ref['ref_traj'].a[-1, 0]):
        return None
    p, R, dt, _ = ref['ref_traj'].interp(t)
    return dict(row=row, t=t, p=p, R=R, dt=dt)


def draw_overlay(rel, P_ref, cats, title, path, max_points=400):
    pose = pose_for_image(REF, rel)
    if pose is None or len(P_ref) == 0:
        return False
    img_path = ANN / pose['row']['image_relpath']
    img = cv2.imread(str(img_path))
    if img is None:
        return False
    Pc = base.world_to_cam(P_ref, pose['p'], pose['R'])
    u, v, z = base.project(Pc)
    ok = (z > 0.3) & (z < 12.0) & (u >= 2) & (u < img.shape[1] - 2) & \
         (v >= 2) & (v < img.shape[0] - 2)
    idx = np.nonzero(ok)[0][:max_points]
    colors = {'static_ref': (0, 0, 255), 'person_ref': (0, 200, 0),
              'unknown': (180, 180, 180)}
    for i in idx:
        cv2.circle(img, (int(round(u[i])), int(round(v[i]))), 4,
                   colors.get(str(cats[i]), (255, 0, 255)), 1)
    counts = {k: int((cats == k).sum()) for k in colors}
    cv2.putText(img, '%s  src=%.3fs  static/person/unknown=%d/%d/%d' % (
        title, rel, counts['static_ref'], counts['person_ref'], counts['unknown']),
        (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, default=OUT)
    args = ap.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / 'overlays').mkdir(parents=True, exist_ok=True)

    global REF
    REF, cand_keys, cand_centers = load_ref()
    mapping = source_map()
    run = load_run()
    frames, warmup_end_rel = build_frames(mapping)
    cleanup = build_cleanup(mapping, warmup_end_rel)
    removed = load_removed(mapping, warmup_end_rel)
    bounds = {
        'protected': (0.0, warmup_end_rel),
        'exit_to_person': (warmup_end_rel, 7.0),
        'person': (7.0, 12.0),
        'departure_transition': (12.0, 13.0),
        'departure': (13.0, 15.0),
    }

    first_stamp, first_del_row = first_deletion(mapping)
    if first_stamp is None:
        cutoff_abs = float(run['source'][-1]) + 1.0
        cutoff_rel = None
    else:
        cutoff_abs = float(first_stamp) - 0.10
        cutoff_rel = float(first_stamp) - BAG_ORIGIN
    align, rot, trans = r30.align_run(run, REF['ref_traj'], cutoff_abs)
    write_json(out / 'alignment.json', {
        'schema': 'tmr-b2-r4-alignment-v1',
        'common_reference': 'B1 OFF camera_init / b2_prepare/localization/'
                            'b1_off_lio_recovered_source.tum',
        'first_deletion_source_rel_s': cutoff_rel,
        'pose_cutoff_abs_source_stamp': cutoff_abs,
        'relation': align,
        'note': ('same-source LIO poses before the first real deletion; full '
                 'attitude-average SE(3), no ICP, no person/final-map fit'),
    })

    # Confirmed frames in source order.
    confirmed_rows = []
    first_confirmed = None
    first_static_confirmed = None
    person_confirmed_by_segment = defaultdict(list)
    person_exact_by_segment = defaultdict(list)
    confirmed_cells = {}
    for row in frames:
        if row.get('state') != 'confirmed':
            continue
        pts = np.asarray(row.get('confirmed_points') or [], dtype=float).reshape(-1, 3)
        if len(pts) == 0:
            continue
        pref = transform(pts, rot, trans)
        flags = classify(pref, REF, cand_keys, cand_centers)
        cats = category(flags)
        cells = keys_of(pref)
        for key, cat, sd, sex, snr, pex, pnr in zip(
                cells, cats, flags['static_distance'], flags['static'],
                flags['static_near'], flags['person'], flags['person_near']):
            k = tuple(int(x) for x in key)
            rec = confirmed_cells.setdefault(k, dict(
                cell=list(k), first_source_rel_s=row['_source_rel'],
                first_header_seq=(row.get('source') or {}).get('header_seq'),
                category=cat, n_frames=0, n_points=0,
                static_exact=False, static_near=False,
                person_exact=False, person_near=False,
                static_distance_m=(None if not np.isfinite(sd) else float(sd))))
            rec['n_frames'] += 1
            rec['n_points'] += 1
            rec['static_exact'] = rec['static_exact'] or bool(sex)
            rec['static_near'] = rec['static_near'] or bool(snr)
            rec['person_exact'] = rec['person_exact'] or bool(pex)
            rec['person_near'] = rec['person_near'] or bool(pnr)
        c = dict(
            header_seq=(row.get('source') or {}).get('header_seq'),
            source_rel_s=row['_source_rel'], segment=row['_segment'],
            header_ts=row.get('header_ts'), publish_unix=row.get('publish_unix'),
            warmup_state=row['_warmup_state'],
            n_points=int(len(pts)),
            n_confirmed_cells=int((row.get('counts') or {}).get('n_confirmed_cells') or 0),
            n_static=int(flags['static'].sum()),
            n_person=int(flags['person'].sum()),
            n_unknown=int((cats == 'unknown').sum()),
            n_static_near=int(flags['static_near'].sum()),
            n_person_near=int(flags['person_near'].sum()),
        )
        confirmed_rows.append(c)
        if first_confirmed is None:
            first_confirmed = dict(c)
            first_confirmed['points'] = pts[:200].tolist()
            first_confirmed['reference_points'] = pref[:200].tolist()
            first_confirmed['categories'] = cats[:200].tolist()
        if c['n_static'] or c['n_static_near']:
            if first_static_confirmed is None:
                first_static_confirmed = dict(c)
                first_static_confirmed['static_points'] = \
                    pts[flags['static']][:50].tolist()
                first_static_confirmed['static_reference_points'] = \
                    pref[flags['static']][:50].tolist()
                first_static_confirmed['static_near_points'] = \
                    pts[flags['static_near']][:50].tolist()
        if c['n_person'] or c['n_person_near']:
            person_confirmed_by_segment[c['segment']].append(c)
        if c['n_person']:
            person_exact_by_segment[c['segment']].append(c)

    # Removed points, classified in the same common reference.
    removed_rows = []
    for row in removed:
        P = np.asarray([row['point']], dtype=float)
        pref = transform(P, rot, trans)
        flags = classify(pref, REF, cand_keys, cand_centers)
        cat = str(category(flags)[0])
        removed_rows.append(dict(
            source_rel_s=row['source_rel_s'], segment=row['segment'],
            header_seq=row['header_seq'], role=row['role'],
            cell=';'.join(str(x) for x in row['cell']),
            x=row['point'][0], y=row['point'][1], z=row['point'][2],
            ref_x=float(pref[0, 0]), ref_y=float(pref[0, 1]), ref_z=float(pref[0, 2]),
            category=cat,
            static_distance_m=float(flags['static_distance'][0]),
        ))

    # Per-segment summary.
    seg = {name: dict(
        segment=name, frames=0, warmup_active_frames=0,
        confirmed_messages=0, confirmed_points=0,
        confirmed_static_messages=0, confirmed_static_messages_exact=0,
        confirmed_person_messages=0, confirmed_person_messages_exact=0,
        confirmed_static_points=0, confirmed_person_points=0,
        confirmed_unknown_points=0,
        cleanup_events=0, main_removed=0, ancestor_removed=0,
        vio_removed=0, removed_static=0, removed_person=0, removed_unknown=0,
        removed_main_static=0, removed_main_person=0, removed_main_unknown=0,
    ) for name in SEGMENT_ORDER}
    seg['unmapped'] = dict(seg['protected'], segment='unmapped')
    for row in frames:
        s = seg[row['_segment']]
        s['frames'] += 1
        if row['_warmup_active']:
            s['warmup_active_frames'] += 1
    for c in confirmed_rows:
        s = seg[c['segment']]
        s['confirmed_messages'] += 1
        s['confirmed_points'] += c['n_points']
        s['confirmed_static_points'] += c['n_static']
        s['confirmed_static_messages'] += int(bool(c['n_static'] or c['n_static_near']))
        s['confirmed_static_messages_exact'] += int(bool(c['n_static']))
        s['confirmed_person_points'] += c['n_person']
        s['confirmed_person_messages'] += int(bool(c['n_person'] or c['n_person_near']))
        s['confirmed_person_messages_exact'] += int(bool(c['n_person']))
        s['confirmed_unknown_points'] += c['n_unknown']
    for e in cleanup:
        s = seg[e['segment']]
        s['cleanup_events'] += 1
        s['main_removed'] += e['main_removed']
        s['ancestor_removed'] += e['ancestor_removed']
        s['vio_removed'] += e['vio_points_removed']
    for row in removed_rows:
        s = seg[row['segment']]
        if row['category'] == 'static_ref':
            s['removed_static'] += 1
            if row['role'] == 'main':
                s['removed_main_static'] += 1
        elif row['category'] == 'person_ref':
            s['removed_person'] += 1
            if row['role'] == 'main':
                s['removed_main_person'] += 1
        else:
            s['removed_unknown'] += 1
            if row['role'] == 'main':
                s['removed_main_unknown'] += 1

    # Unique cell counts by segment/category.
    for name in seg:
        rows = [c for c in confirmed_rows if c['segment'] == name]
        # Recompute unique cells per segment from the original points.
        seg[name]['first_confirmed_source_rel_s'] = (
            None if not rows else min(r['source_rel_s'] for r in rows))
        seg[name]['first_static_confirmed_source_rel_s'] = (
            None if not [r for r in rows if r['n_static'] or r['n_static_near']]
            else min(r['source_rel_s'] for r in rows
                     if r['n_static'] or r['n_static_near']))
        seg[name]['first_person_confirmed_source_rel_s'] = (
            None if not person_exact_by_segment.get(name)
            else person_exact_by_segment[name][0]['source_rel_s'])
        seg[name]['first_person_near_confirmed_source_rel_s'] = (
            None if not person_confirmed_by_segment.get(name)
            else person_confirmed_by_segment[name][0]['source_rel_s'])

    # Unique confirmed/removed cells by segment and category.
    for name in seg:
        cells = defaultdict(set)
        for c in confirmed_rows:
            if c['segment'] != name:
                continue
            # categories are point-level; unique cell classification comes from
            # the union table below by first observation.
        seg_cells = {k: v for k, v in confirmed_cells.items()
                     if v['first_source_rel_s'] is not None and
                     v['first_source_rel_s'] >= bounds.get(name, (0.0, 1e9))[0] and
                     v['first_source_rel_s'] < bounds.get(name, (0.0, 1e9))[1]}
        for cat in ('static_ref', 'person_ref', 'unknown'):
            seg[name]['unique_confirmed_cells_' + cat] = sum(
                1 for v in seg_cells.values() if v['category'] == cat)
        removed_cells = {}
        for row in removed_rows:
            if row['segment'] != name:
                continue
            key = tuple(int(x) for x in rows_of_cell(row['cell']))
            removed_cells.setdefault(key, row['category'])
        for cat in ('static_ref', 'person_ref', 'unknown'):
            seg[name]['unique_removed_cells_' + cat] = sum(
                1 for v in removed_cells.values() if v == cat)

    # First static false-positive evidence (if any).
    first_static_removed = next((r for r in removed_rows
                                 if r['category'] == 'static_ref'), None)
    acceptance = dict(
        recovery=dict(
            same_session_one_start=sum(1 for f in frames
                                       if f['_warmup_state'] == 'start') == 1,
            same_session_one_end=sum(1 for f in frames
                                     if f['_warmup_state'] == 'end') == 1,
            warmup_clears=int((json.loads((RUN / 'node_summary.json').read_text())
                               .get('warmup') or {}).get('clears') or 0),
            post_warmup_valid_frames=sum(1 for f in frames
                                          if not f['_warmup_active']),
            post_warmup_lio_frames=sum(
                1 for f in frames if not f['_warmup_active'] and
                int((f.get('core') or {}).get('n_ray_cells') or 0) > 0),
        ),
        person_response=dict(
            confirmed_messages_person_exact=sum(
                1 for c in confirmed_rows if c['segment'] == 'person' and
                c['n_person']),
            confirmed_messages_person_near=sum(
                1 for c in confirmed_rows if c['segment'] == 'person' and
                c['n_person_near']),
            unique_person_cells_exact=sum(
                1 for v in confirmed_cells.values() if v['person_exact']),
            unique_person_cells_near=sum(
                1 for v in confirmed_cells.values() if v['person_near']),
            first_person_confirmed_source_rel_s=(
                None if not person_exact_by_segment.get('person')
                else person_exact_by_segment['person'][0]['source_rel_s']),
            first_person_near_source_rel_s=(
                None if not person_confirmed_by_segment.get('person')
                else person_confirmed_by_segment['person'][0]['source_rel_s']),
        ),
        static_false_positive=dict(
            confirmed_static_points=sum(c['n_static'] for c in confirmed_rows),
            confirmed_static_near_points=sum(c['n_static_near']
                                             for c in confirmed_rows),
            unique_static_confirmed_cells=sum(
                1 for v in confirmed_cells.values()
                if v['static_exact'] or v['static_near']),
            unique_static_confirmed_cells_exact=sum(
                1 for v in confirmed_cells.values() if v['static_exact']),
            unique_static_confirmed_cells_near_only=sum(
                1 for v in confirmed_cells.values()
                if v['static_near'] and not v['static_exact']),
            removed_static_points=sum(1 for r in removed_rows
                                      if r['category'] == 'static_ref'),
            removed_main_static_points=sum(
                1 for r in removed_rows if r['category'] == 'static_ref' and
                r['role'] == 'main'),
            first_static_confirmed=first_static_confirmed,
            first_static_removed=first_static_removed,
        ),
    )

    write_json(out / 'summary.json', {
        'schema': 'tmr-b2-r4-analysis-v1',
        'run_dir': str(RUN),
        'common_reference': 'B1 OFF camera_init / M3 0.1 m grid',
        'segments': list(SEGMENT_ORDER),
        'segment_defs': [
            dict(segment=name, lo=bounds[name][0], hi=bounds[name][1])
            for name in SEGMENT_ORDER],
        'warmup_end_source_rel_s': warmup_end_rel,
        'segment_table': [seg[name] for name in SEGMENT_ORDER],
        'first_confirmed': first_confirmed,
        'first_static_confirmed': first_static_confirmed,
        'first_static_removed': first_static_removed,
        'acceptance': acceptance,
        'alignment': align,
        'confirmed_frames': len(confirmed_rows),
        'confirmed_cells_union': len(confirmed_cells),
        'cleanup_events': len(cleanup),
        'removed_audit_points': len(removed_rows),
        'removed_audit_complete': all(e['audit_complete'] for e in cleanup)
        if cleanup else True,
        'source_mapping': dict(mapped_header_seqs=len(mapping),
                               unmapped_frames=sum(1 for f in frames
                                                   if f['_source_stamp'] is None)),
    })
    write_csv(out / 'segments.csv', [seg[name] for name in SEGMENT_ORDER])
    write_csv(out / 'confirmed_frames.csv', confirmed_rows)
    write_csv(out / 'confirmed_cells.csv',
              [dict(v) for v in sorted(confirmed_cells.values(),
                                       key=lambda x: (x['first_source_rel_s'] or 0,
                                                      x['cell']))])
    write_csv(out / 'removed_points.csv', removed_rows)

    # Small set of original-image overlays.
    if first_confirmed:
        P = np.asarray(first_confirmed['points'], dtype=float)
        pref = transform(P, rot, trans)
        cats = np.asarray(first_confirmed['categories'])
        draw_overlay(6.0, pref, cats, 'first confirmed @ %.3fs' %
                     first_confirmed['source_rel_s'],
                     out / 'overlays/context_first_confirmed_6s.png')
        draw_overlay(7.0, pref, cats, 'first confirmed @ %.3fs' %
                     first_confirmed['source_rel_s'],
                     out / 'overlays/context_first_confirmed_7s.png')
    if person_exact_by_segment.get('person'):
        c = person_exact_by_segment['person'][0]
        row = next(r for r in frames
                   if int((r.get('source') or {}).get('header_seq', -1)) ==
                   int(c['header_seq']))
        P = np.asarray(row.get('confirmed_points') or [], dtype=float).reshape(-1, 3)
        pref = transform(P, rot, trans)
        flags = classify(pref, REF, cand_keys, cand_centers)
        cats = category(flags)
        for rel in (8.0, 10.0, 12.0):
            draw_overlay(rel, pref, cats, 'person confirm @ %.3fs' %
                         c['source_rel_s'], out / ('overlays/context_person_%02.0fs.png' % rel))
    if first_static_confirmed:
        c = first_static_confirmed
        row = next(r for r in frames
                   if int((r.get('source') or {}).get('header_seq', -1)) ==
                   int(c['header_seq']))
        P = np.asarray(row.get('confirmed_points') or [], dtype=float).reshape(-1, 3)
        pref = transform(P, rot, trans)
        flags = classify(pref, REF, cand_keys, cand_centers)
        cats = category(flags)
        for rel in (10.0, 12.0):
            draw_overlay(rel, pref, cats, 'first static-ref confirm @ %.3fs' %
                         c['source_rel_s'],
                         out / ('overlays/context_static_first_%02.0fs.png' % rel))
    if first_static_removed:
        P = np.asarray([[first_static_removed['ref_x'],
                         first_static_removed['ref_y'],
                         first_static_removed['ref_z']]], dtype=float)
        draw_overlay(12.0, P, np.asarray(['static_ref']),
                     'first static-ref main deletion @ %.3fs' %
                     first_static_removed['source_rel_s'],
                     out / 'overlays/context_static_removed_12s.png')
    # 12-13 s keeps the departure transition; 13-15 s is the empty departure.
    trans_frames = [c for c in confirmed_rows
                    if c['segment'] == 'departure_transition']
    if trans_frames:
        c = trans_frames[0]
        row = next(r for r in frames
                   if int((r.get('source') or {}).get('header_seq', -1)) ==
                   int(c['header_seq']))
        P = np.asarray(row.get('confirmed_points') or [], dtype=float).reshape(-1, 3)
        pref = transform(P, rot, trans)
        flags = classify(pref, REF, cand_keys, cand_centers)
        cats = category(flags)
        draw_overlay(12.0, pref, cats, 'departure-transition confirm @ %.3fs' %
                     c['source_rel_s'], out / 'overlays/context_departure_transition_12s.png')
    dep = [c for c in confirmed_rows if c['segment'] == 'departure']
    if dep:
        c = dep[0]
        row = next(r for r in frames
                   if int((r.get('source') or {}).get('header_seq', -1)) ==
                   int(c['header_seq']))
        P = np.asarray(row.get('confirmed_points') or [], dtype=float).reshape(-1, 3)
        pref = transform(P, rot, trans)
        flags = classify(pref, REF, cand_keys, cand_centers)
        cats = category(flags)
        draw_overlay(13.0, pref, cats, 'departure confirm @ %.3fs' %
                     c['source_rel_s'], out / 'overlays/context_departure_13s.png')

    print(json.dumps({
        'first_confirmed': first_confirmed and {
            k: first_confirmed[k] for k in
            ('source_rel_s', 'segment', 'header_seq', 'n_points',
             'n_static', 'n_person', 'n_unknown')},
        'first_static_confirmed': first_static_confirmed and {
            k: first_static_confirmed[k] for k in
            ('source_rel_s', 'segment', 'header_seq', 'n_static', 'n_static_near')},
        'first_static_removed': first_static_removed,
        'acceptance': acceptance,
        'alignment': {k: align[k] for k in
                      ('n_pose_pairs', 'residual_m', 'pose_rotation_spread_deg',
                       'position_only_umeyama')},
        'segments': [seg[name] for name in SEGMENT_ORDER],
    }, indent=2, default=lambda o: o.tolist() if isinstance(o, np.ndarray) else o.item()))


def rows_of_cell(text):
    return [int(x) for x in str(text).split(';')]


if __name__ == '__main__':
    main()
