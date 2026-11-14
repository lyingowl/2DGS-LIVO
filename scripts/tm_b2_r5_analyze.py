#!/usr/bin/env python3
"""B2-R5 analysis: replay consistency, label-time counts and two cell queries.

It reuses the existing R4/M3 geometry and label helpers without changing the
labels.  The run is aligned to the common B1 OFF ``camera_init`` with the same
pre-deletion attitude-average SE(3) relation as R4.  Query cells are taken from
the new run's own confirmed point coordinates; the old R4 cell is only printed
for comparison.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import tm_b2_r4_analyze as ana  # noqa: E402
import tm_b2_r4_label_check as lc  # noqa: E402
import tm_b2_r30_analyze as r30  # noqa: E402

OUT = ROOT / 'output/s6/tmr_preflight/b2_r5'
RUN = OUT / 'on'
ANALYSIS = OUT / 'analysis'
BAG_ORIGIN = 1732437229.399620
CELL = 0.1
OLD_R4_CELL = (62, 18, 45)
REPLAY = OUT / 'replay'


def jsonl(path: Path):
    if not path.is_file():
        return
    with open(path, encoding='utf-8') as stream:
        for line in stream:
            line = line.strip()
            if line:
                yield json.loads(line)


def write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True,
                               default=lambda o: o.tolist()
                               if isinstance(o, np.ndarray) else o.item()) + '\n')


def cell_of(point):
    return tuple(int(math.floor(float(v) / CELL)) for v in point)


def setup_reference():
    """Point the existing R4 analysis at this run and write its alignment."""
    global REF
    ana.RUN = RUN
    ana.OUT = ANALYSIS
    ana.BAG_ORIGIN = BAG_ORIGIN
    REF, cand_keys, cand_centers = ana.load_ref()
    r30.OUT = OUT
    r30.ARM = {'on': 'on'}
    run = r30.load_run('on')
    run['bag_start'] = BAG_ORIGIN
    mapping = ana.source_map()
    frames, warmup_end_rel = ana.build_frames(mapping)
    first_stamp, first_row = ana.first_deletion(mapping)
    if first_stamp is None:
        cutoff_abs = float(run['source'][-1]) + 1.0
        cutoff_rel = None
    else:
        cutoff_abs = float(first_stamp) - 0.10
        cutoff_rel = float(first_stamp) - BAG_ORIGIN
    align, rot, trans = r30.align_run(run, REF['ref_traj'], cutoff_abs)
    write_json(ANALYSIS / 'alignment.json', {
        'schema': 'tmr-b2-r5-alignment-v1',
        'common_reference': 'B1 OFF camera_init / b2_prepare/localization/'
                            'b1_off_lio_recovered_source.tum',
        'first_deletion_source_rel_s': cutoff_rel,
        'pose_cutoff_abs_source_stamp': cutoff_abs,
        'relation': align,
        'note': ('same-source LIO poses before the first real deletion; full '
                 'attitude-average SE(3), no ICP, no label or final-map fit'),
    })
    return dict(run=run, mapping=mapping, frames=frames,
                warmup_end_rel=warmup_end_rel, align=align,
                cand_keys=cand_keys, cand_centers=cand_centers)


def window_confirmed(frames):
    confirmed = [f for f in frames if f.get('state') == 'confirmed']
    cells = set()
    points = 0
    for row in confirmed:
        pts = row.get('confirmed_points') or []
        points += len(pts)
        for cell in row.get('_cells') or []:
            cells.add(tuple(int(v) for v in cell))
    return dict(messages=len(confirmed), points=points, cells_union=len(cells))


def collect_cells(frames):
    """Attach exact 0.1 m cells to every confirmed point of every frame."""
    for row in frames:
        row['_cells'] = [cell_of(p) for p in (row.get('confirmed_points') or [])]
    return frames


def run_replay_query(cells):
    cmd = [sys.executable,
           str(ROOT / 'scripts/tm_dynamic_cloud_d5/replay_offline.py'),
           '--record-dir', str(RUN / 'recording'),
           '--out', str(REPLAY),
           '--query-window', '0,15']
    for cell in cells:
        cmd += ['--query-cell', ','.join(str(int(v)) for v in cell)]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True)
    summary_path = REPLAY / 'replay_summary.json'
    if not summary_path.is_file():
        raise RuntimeError('replay failed: %s\n%s' % (proc.returncode, proc.stdout))
    return proc, json.loads(summary_path.read_text())


def query_detail(cell):
    path = REPLAY / ('query_%d_%d_%d.jsonl' % tuple(int(v) for v in cell))
    rows = list(jsonl(path))
    free = [r for r in rows if r['trace'].get('n_free_rays') or
            r['trace'].get('free_scan_ids')]
    occupied = [r for r in rows if r['trace'].get('occupied')]
    confirmed = [r for r in rows if r['trace'].get('confirmed_after')]
    seeded = [r for r in rows if r['trace'].get('seed')]
    first_occ = occupied[0] if occupied else None
    first_conf = confirmed[0] if confirmed else None
    return dict(
        cell=list(int(v) for v in cell),
        frames=len(rows),
        free_visits=[dict(index=r['index'], scan_id=r['scan_id'],
                          rel_s=r['rel_s'], n_free_rays=r['trace']['n_free_rays'],
                          free_scan_ids=r['trace']['free_scan_ids'])
                     for r in free],
        occupancy=[dict(index=r['index'], scan_id=r['scan_id'],
                        rel_s=r['rel_s'], points=r['trace']['n_occ_points'],
                        first_point=r['trace']['first_occ_point_index'],
                        update_order=r['trace']['update_order'])
                   for r in occupied],
        seeded=[dict(index=r['index'], scan_id=r['scan_id'], rel_s=r['rel_s'],
                     free_scan_ids=r['trace']['free_scan_ids'])
                for r in seeded],
        confirmed=[dict(index=r['index'], scan_id=r['scan_id'], rel_s=r['rel_s'],
                        hit_scan_ids=r['trace']['hit_scan_ids'],
                        update_order=r['trace']['update_order'])
                   for r in confirmed],
        first_occupancy=None if first_occ is None else dict(
            index=first_occ['index'], scan_id=first_occ['scan_id'],
            rel_s=first_occ['rel_s'],
            free_scan_ids=first_occ['trace']['free_scan_ids'],
            n_occ_points=first_occ['trace']['n_occ_points'],
            update_order=first_occ['trace']['update_order']),
        first_confirmation=None if first_conf is None else dict(
            index=first_conf['index'], scan_id=first_conf['scan_id'],
            rel_s=first_conf['rel_s'],
            hit_scan_ids=first_conf['trace']['hit_scan_ids'],
            update_order=first_conf['trace']['update_order']),
    )


def pick_point(label_check, rel, classification):
    for frame in label_check.get('frames') or []:
        if float(frame.get('label_rel_s', -1)) != float(rel):
            continue
        for point in frame.get('points') or []:
            if point.get('classification') == classification:
                return dict(frame=frame, point=point)
    return None


def main():
    ANALYSIS.mkdir(parents=True, exist_ok=True)
    ctx = setup_reference()
    frames = collect_cells(ctx['frames'])
    lc.OUT = ANALYSIS / 'label_check'
    ana.OUT = ANALYSIS
    ana.RUN = RUN
    lc.main()
    label_check = json.loads((lc.OUT / 'label_check.json').read_text())

    label_times = []
    for frame in label_check.get('frames') or []:
        if float(frame.get('label_rel_s', -1)) not in (8.0, 10.0, 12.0):
            continue
        counts = frame.get('counts') or {}
        label_times.append(dict(
            label_rel_s=frame.get('label_rel_s'),
            status=frame.get('status'),
            matched_source_rel_s=frame.get('d5_source_rel_s'),
            dt_ms=frame.get('dt_ms'),
            header_seq=frame.get('d5_header_seq'),
            n_confirmed_points=frame.get('n_confirmed_points'),
            n_confirmed_cells=frame.get('n_confirmed_cells'),
            static_valid=counts.get('static_valid', 0),
            person_valid=counts.get('person_valid', 0),
            unknown=max(0, frame.get('n_confirmed_points', 0)
                        - counts.get('static_valid', 0)
                        - counts.get('person_valid', 0)),
            all_confirmed=frame.get('n_confirmed_points', 0),
        ))

    static = pick_point(label_check, 8.0, 'static_valid')
    person = pick_point(label_check, 10.0, 'person_valid')
    queries = []
    picked = {}
    for name, hit in (('static_8s', static), ('person_10s', person)):
        if hit is None:
            picked[name] = None
            continue
        point = hit['point']
        run_xyz = [float(v) for v in point['point_run']]
        cell = cell_of(run_xyz)
        picked[name] = dict(run_xyz=run_xyz, ref_xyz=point['point_ref'],
                            cell=[int(v) for v in cell],
                            u=point['u'], v=point['v'], z=point['z'],
                            depth=point['depth'],
                            depth_minus_z=point['depth_minus_z'],
                            in_static_mask=point['in_static_mask'],
                            in_person_mask=point['in_person_mask'],
                            person_distance_m=point['person_distance_m'],
                            static_distance_m=point['static_distance_m'])
        queries.append(cell)

    proc, replay = run_replay_query(queries)
    for name, cell in zip(('static_8s', 'person_10s'), queries):
        picked[name]['query'] = query_detail(cell)
    picked['static_8s']['old_r4_cell'] = list(OLD_R4_CELL)
    picked['static_8s']['same_cell_as_r4'] = bool(
        list(OLD_R4_CELL) == list(picked['static_8s']['cell']))

    # Whole-window confirmed counts and the source-time span of this recording.
    window = window_confirmed(frames)
    rel = [f['_source_rel'] for f in frames if f.get('_source_rel') is not None]
    payload = dict(
        schema='tmr-b2-r5-analysis-v1',
        run_dir=str(RUN),
        recording_dir=str(RUN / 'recording'),
        replay_exit=proc.returncode,
        replay_summary=dict(
            frames=replay['frames'], points_total=replay['points_total'],
            input_order_identical=replay['input_order_identical'],
            warmup_seconds=replay['warmup_seconds'],
            warmup_clear_frames=replay['warmup_clear_frames'],
            warmup_state_mismatches=replay['warmup_state_mismatches'],
            confirmed=replay['confirmed'],
            core_counter_mismatch_frames=replay['core_counter_mismatch_frames'],
            published_vs_replay=replay['published_vs_replay'],
        ),
        warmup=dict(
            start_rel_s=None if not rel else min(rel),
            end_source_rel_s=ctx.get('warmup_end_rel'),
            observed_frames=len(frames),
            source_rel_min=None if not rel else min(rel),
            source_rel_max=None if not rel else max(rel),
        ),
        label_times=label_times,
        window_confirmed=window,
        static_8s=picked.get('static_8s'),
        person_10s=picked.get('person_10s'),
        old_r4_first_static=dict(
            header_seq=310, u=115.6886, v=117.182, depth=4.8,
            run_xyz=[6.2277002335, 1.8899999857, 4.5085000992],
            cell=list(OLD_R4_CELL)),
    )
    write_json(ANALYSIS / 'summary.json', payload)
    print(json.dumps({k: payload[k] for k in (
        'replay_summary', 'warmup', 'label_times', 'window_confirmed',
        'static_8s', 'person_10s')}, indent=2))
    return 0 if proc.returncode == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
