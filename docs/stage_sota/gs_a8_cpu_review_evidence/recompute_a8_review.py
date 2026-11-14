#!/usr/bin/env python3
"""GS-A8 CPU independent recomputation for the Haiku review.

Reads the A7/A6 raw run directories directly (SQLite event log, lifecycle CSV,
history replay log, pair_live JSONL, fixed40 manifest).  Does NOT import the
Coder's analysis generator and does NOT read results/*.csv as input, so the
numbers here are independent of the shipped tables.

Also performs two static/dynamic checks on A8-0 (the real-entry repair):
  * AST: does CameraProvider.__init__ assign the four _a7_train_* attributes?
  * runtime: does a7_runtime_identity(provider) work on an instance whose
    attributes come from the real class definition rather than the test seed?

CPU only.  No GPU, no training, no rendering, no hashing, no ROS node start.
Run:
  source /opt/ros/noetic/setup.bash
  /home/zcyf/anaconda3/envs/gs_env/bin/python \
      docs/stage_sota/gs_a8_cpu_review_evidence/recompute_a8_review.py
"""
from __future__ import annotations

import ast
import csv
import json
import math
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
A8_SRC = ROOT / 'output/stage_sota/gs_a8_cpu/source/repo'
A7_SRC = ROOT / 'output/stage_sota/gs_a7/source/repo'
RUNS = {
    'Arm-2': ROOT / 'output/stage_sota/gs_a7/runs/Arm-2/attempts/attempt_a7_arm2/a7_a2',
    'Q_clean': ROOT / 'output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/a6_qc',
}
SEGMENTS = ((0.0, 35.0), (35.0, 70.0), (70.0, 105.0), (105.0, 140.0))
WINDOWS = (1.0, 2.0, 3.0)
SEG_NAMES = ('[0,35)', '[35,70)', '[70,105)', '[105,140)')


def q(values, p):
    vals = sorted(float(v) for v in values if v is not None)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1.0 - (pos - lo)) + vals[hi] * (pos - lo)


def seg_of(rel):
    for a, b in SEGMENTS:
        if a <= rel < b:
            return '[%d,%d)' % (int(a), int(b))
    return 'out'


def pose_position(w2c):
    r = np.asarray(w2c, dtype=np.float64)[:3, :3]
    t = np.asarray(w2c, dtype=np.float64)[:3, 3]
    return -r.T @ t


def pose_angle_deg(a, b):
    ra = np.asarray(a, dtype=np.float64)[:3, :3]
    rb = np.asarray(b, dtype=np.float64)[:3, :3]
    c = (np.trace(ra @ rb.T) - 1.0) / 2.0
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def load_run(run_dir, t0):
    entries = {}
    with open(run_dir / 'model/frame_lifecycle_events.csv') as fh:
        for row in csv.DictReader(fh):
            if row['event'] == 'entry' and row['split'] == 'train':
                uid = int(row['frame_uid'])
                entries[uid] = dict(image_md5=row['image_md5'],
                                    source_ts=float(row['header_ts']))

    con = sqlite3.connect(str(run_dir / 'r4/events.sqlite3'))
    stages = defaultdict(list)
    for stage, event_id, mono_ns, payload in con.execute(
            'select stage, event_id, monotonic_ns, payload from events'):
        try:
            body = json.loads(payload)
        except Exception:
            body = {}
        body.update(event_id=int(event_id), mono=mono_ns)
        stages[stage].append(body)
    con.close()

    accept = {}
    accept_train = accept_test = 0
    for stage in ('accept_train', 'accept_test'):
        for d in stages.get(stage, []):
            if stage == 'accept_train':
                accept_train += 1
            else:
                accept_test += 1
            occ = d.get('occurrence_id')
            if occ is not None:
                accept[occ] = d.get('frame_uid')

    selected = {d['event_id']: d for d in stages.get('selected', [])}
    completed = stages.get('optimizer_completed', [])
    # Every receipt must name exactly one selection and one participant; if a
    # batch ever carried several, counting receipts would under-count updates.
    sel_arity = Counter(len(d.get('selection_event_ids') or []) for d in completed)
    part_arity = Counter(len(d.get('participant_occurrence_ids') or []) for d in completed)

    done = defaultdict(int)
    last = {}
    first = {}
    for d in completed:
        for sid in (d.get('selection_event_ids') or []):
            s = selected.get(int(sid))
            if s is None:
                continue
            u = accept.get(s.get('occurrence_id'))
            if u is None:
                continue
            u = int(u)
            done[u] += 1
            if u not in last or d['mono'] > last[u]:
                last[u] = d['mono']
            if u not in first or d['mono'] < first[u]:
                first[u] = d['mono']

    stop = max([d['mono'] for d in stages.get('measurement_stop', [])] or [0])
    run_end = max([d['mono'] for d in stages.get('run_end', [])] or [0])
    ready = min([d['mono'] for d in stages.get('ready', [])] or [0])

    replay = Counter()
    with open(run_dir / 'history_replay_log.csv') as fh:
        for row in csv.DictReader(fh):
            try:
                uid = int(row['uid'])
            except (TypeError, ValueError):
                continue
            if str(row.get('replay')).lower() == 'true':
                replay[uid] += 1

    poses = {}
    pairs = {}
    for line in open(run_dir / 'pair_live.jsonl'):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if str(d.get('schema') or '').endswith('pair-v1'):
            pairs[d.get('pair_id')] = d
        if d.get('decision') == 'accepted' and d.get('split') == 'train':
            p = pairs.get(d.get('pair_id'))
            try:
                poses[int(d['uid'])] = np.asarray(p['odom_asset']['w2c'], float)
            except Exception:
                pass

    rows = []
    for uid, e in entries.items():
        rel = e['source_ts'] - t0
        rows.append(dict(
            identity_key='%s@%.6f' % (e['image_md5'], e['source_ts']),
            frame_uid=uid, image_md5=e['image_md5'], source_ts=e['source_ts'],
            source_rel_sec=rel, segment=seg_of(rel),
            completed_updates=done.get(uid, 0),
            replay_selections=replay.get(uid, 0),
            last_to_stop=((stop - last[uid]) / 1e9 if uid in last else None),
            last_to_run_end=((run_end - last[uid]) / 1e9 if uid in last else None),
        ))
    return dict(entries=entries, rows=rows, poses=poses, stop=stop,
                run_end=run_end, ready=ready, accept_train=accept_train,
                accept_test=accept_test, selected=len(selected),
                completed_receipts=len(completed),
                sel_arity=dict(sel_arity), part_arity=dict(part_arity),
                replay_rows=0)


def main():
    fixed = sorted(json.load(open(
        ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
               'fixed40_eval_manifest.json'))['cameras'],
        key=lambda c: int(c['ordinal']))
    t0 = min(float(c['header_time_sec']) for c in fixed)
    runs = {name: load_run(path, t0) for name, path in RUNS.items()}

    out = dict(schema='gs-a8-cpu-review-recompute-v1',
               source_origin_sec=t0, arms={}, common={}, neighborhood={},
               a8_0_real_entry={})

    for name, run in runs.items():
        vals = [r['completed_updates'] for r in run['rows']]
        out['arms'][name] = dict(
            identities=len(run['rows']),
            accept_train=run['accept_train'],
            accept_test=run['accept_test'],
            selected=run['selected'],
            completed_receipts=run['completed_receipts'],
            completed_sum=sum(vals),
            selected_not_completed=run['selected'] - run['completed_receipts'],
            zero_update=sum(1 for v in vals if v == 0),
            duplicate_identity_keys=sum(
                1 for c in Counter(r['identity_key'] for r in run['rows']).values() if c > 1),
            selection_arity=run['sel_arity'],
            participant_arity=run['part_arity'],
            ready_to_stop_sec=(run['stop'] - run['ready']) / 1e9,
            stop_minus_run_end_sec=(run['stop'] - run['run_end']) / 1e9,
            segments={seg: dict(
                identities=sum(1 for r in run['rows'] if r['segment'] == seg),
                completed=sum(r['completed_updates'] for r in run['rows']
                              if r['segment'] == seg),
                median=q([r['completed_updates'] for r in run['rows']
                          if r['segment'] == seg], 0.50),
                median_last_to_stop=q([r['last_to_stop'] for r in run['rows']
                                       if r['segment'] == seg], 0.50),
                replayed=sum(1 for r in run['rows']
                             if r['segment'] == seg and r['replay_selections']),
            ) for seg in SEG_NAMES},
        )

    a_by = {r['identity_key']: r for r in runs['Arm-2']['rows']}
    b_by = {r['identity_key']: r for r in runs['Q_clean']['rows']}
    common_keys = sorted(set(a_by) & set(b_by),
                         key=lambda k: a_by[k]['source_ts'])
    out['common']['count'] = len(common_keys)
    out['common']['unique_arm2'] = len(set(a_by) - set(b_by))
    out['common']['unique_qclean'] = len(set(b_by) - set(a_by))
    early = [k for k in common_keys if a_by[k]['segment'] == '[0,35)']
    au = [a_by[k]['completed_updates'] for k in early]
    bu = [b_by[k]['completed_updates'] for k in early]
    la = [a_by[k]['last_to_stop'] for k in early]
    lb = [b_by[k]['last_to_stop'] for k in early]
    lae = [a_by[k]['last_to_run_end'] for k in early]
    lbe = [b_by[k]['last_to_run_end'] for k in early]
    out['common']['early'] = dict(
        identities=len(early),
        arm2_updates=sorted(au), qclean_updates=sorted(bu),
        arm2_total=sum(au), qclean_total=sum(bu),
        total_ratio=sum(au) / sum(bu),
        median_arm2=q(au, 0.50), median_qclean=q(bu, 0.50),
        median_ratio=q(au, 0.50) / q(bu, 0.50),
        median_pair_ratio=q([a_by[k]['completed_updates'] /
                             b_by[k]['completed_updates'] for k in early], 0.50),
        last_to_stop_median_arm2=q(la, 0.50),
        last_to_stop_median_qclean=q(lb, 0.50),
        last_to_run_end_median_arm2=q(lae, 0.50),
        last_to_run_end_median_qclean=q(lbe, 0.50),
    )

    for win in WINDOWS:
        entry = {}
        for name in ('Arm-2', 'Q_clean'):
            run = runs[name]
            union = {}
            mult = 0
            ncams = 0
            poses = run['poses']
            pos = []
            ang = []
            for cam in fixed:
                cts = float(cam['header_time_sec'])
                crel = cts - t0
                if not (0.0 <= crel < 35.0):
                    continue
                ncams += 1
                cw = np.asarray(cam['w2c'], float)
                same = [r for r in run['rows']
                        if abs(r['source_rel_sec'] - crel) <= win + 1e-9
                        and 0.0 <= r['source_rel_sec'] < 35.0]
                # per-camera nearest neighbour, then median across cameras
                # (this is the definition used by the Coder's table)
                cam_pos = []
                cam_ang = []
                for r in same:
                    union[r['identity_key']] = r['completed_updates']
                    mult += r['completed_updates']
                    pw = poses.get(r['frame_uid'])
                    if pw is not None:
                        cam_pos.append(float(np.linalg.norm(
                            pose_position(pw) - pose_position(cw))))
                        cam_ang.append(float(pose_angle_deg(pw, cw)))
                if cam_pos:
                    pos.append(min(cam_pos))
                if cam_ang:
                    ang.append(min(cam_ang))
            s = sum(union.values())
            entry[name] = dict(
                n_cameras=ncams, n_identities=len(union),
                unique_completed=s, multiplicity_completed=mult,
                mean_per_identity=(s / len(union) if union else None),
                median_nearest_position_m=q(pos, 0.50),
                median_nearest_angle_deg=q(ang, 0.50),
            )
        a, b = entry['Arm-2'], entry['Q_clean']
        entry['ratios'] = dict(
            multiplicity_total=a['multiplicity_completed'] / b['multiplicity_completed'],
            unique_total=a['unique_completed'] / b['unique_completed'],
            mean_per_identity=a['mean_per_identity'] / b['mean_per_identity'],
        )
        out['neighborhood']['%gs' % win] = entry

    # ── A8-0 real-entry checks (static + real construction) ────────────────
    check = out['a8_0_real_entry']
    src = (A8_SRC / 'scene/__init__.py').read_text()
    tree = ast.parse(src)
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}

    def init_owns_a7(cls_node):
        """True when __init__ either assigns the four fields or calls the
        shared initializer that does."""
        init = next(f for f in cls_node.body
                    if isinstance(f, ast.FunctionDef) and f.name == '__init__')
        assigns = set()
        calls_helper = False
        for node in ast.walk(init):
            if (isinstance(node, ast.Attribute)
                    and isinstance(node.ctx, ast.Store)
                    and node.attr.startswith('_a7_train_')):
                assigns.add(node.attr)
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == '_init_a7_train_state'):
                calls_helper = True
        # What does the shared helper itself assign?
        helper_assigns = set()
        helper = next((n for n in tree.body
                       if isinstance(n, ast.FunctionDef)
                       and n.name == '_init_a7_train_state'), None)
        if helper is not None:
            for node in ast.walk(helper):
                if (isinstance(node, ast.Attribute)
                        and isinstance(node.ctx, ast.Store)
                        and node.attr.startswith('_a7_train_')):
                    helper_assigns.add(node.attr)
        return sorted(assigns | (helper_assigns if calls_helper else set())), calls_helper

    for cname in ('CameraProvider', 'PointCloudProvider'):
        owned, helper = init_owns_a7(classes[cname])
        check[cname + '_init_owns_a7_state'] = owned
        check[cname + '_init_calls_shared_initializer'] = helper

    # Real construction: __init__ must leave a usable, empty A7 ledger.
    sys.path.insert(0, str(A8_SRC))
    import queue as _queue
    import tempfile
    from scene import CameraProvider  # noqa: E402
    from scene.gs_a8_entry import (  # noqa: E402
        a7_runtime_identity, a7_runtime_identity_checked)

    with tempfile.TemporaryDirectory(prefix='a8_review_init_') as td:
        provider = CameraProvider(
            keyframe_queue=_queue.Queue(), model_path=td,
            fx=100.0, fy=100.0, cx=50.0, cy=50.0,
            width=100, height=100, window_size=1)
        provider.stop_ingest(timeout=5.0)
        four = ('_a7_train_events', '_a7_train_rows',
                '_a7_train_seen_md5', '_a7_train_seen_uid')
        check['real_init_present'] = {n: hasattr(provider, n) for n in four}
        try:
            summary = a7_runtime_identity(provider)
            check['runtime_summary_on_real_init'] = (
                'OK' if summary is not None else 'None (unexpected)')
            check['real_init_summary_empty'] = (
                summary is not None
                and summary['train_admitted_events'] == 0
                and summary['frozen_split_counts'] == {})
        except Exception as exc:
            check['runtime_summary_on_real_init'] = '%s: %s' % (
                type(exc).__name__, exc)
        ledger = Path(td) / 'ids.csv'
        try:
            provider.write_a7_train_ledger(ledger)
            check['real_init_ledger_header_only'] = (
                ledger.read_text().strip().count('\n') == 0)
        except Exception as exc:
            check['real_init_ledger_header_only'] = '%s: %s' % (
                type(exc).__name__, exc)

    # Error isolation is a property of the real write path, not the helper;
    # that is checked separately in check_write_path_isolation.py.
    class _Raising:
        def a7_summary(self):
            raise RuntimeError('boom')

    _s, _e = a7_runtime_identity_checked(_Raising())
    check['checked_helper_returns_error'] = (_s is None and _e == 'RuntimeError: boom')

    dst = Path(__file__).resolve().parent / 'recompute_a8_review.json'
    dst.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str))


if __name__ == '__main__':
    main()
