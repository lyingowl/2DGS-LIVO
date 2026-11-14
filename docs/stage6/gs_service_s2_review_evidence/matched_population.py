#!/usr/bin/env python3
"""Matched-population check: Q2 and S2 timely/selection metrics restricted to
accepted train occurrences whose RGB source progress is <= S2 training watermark.

Read-only CPU.  Q2 events come from its sqlite R4 export (same schema as jsonl).
"""
import json
import sqlite3
import statistics
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
S2 = ROOT / 'output/s6/gs_service_s2/package/attempts/attempt_20261030T124858Z/ctl_s0/r4/events.jsonl'
Q2 = ROOT / 'output/s6/gs_quality_q2/package/attempts/attempt_20261030T092307Z/ctl_s0/r4/events.sqlite3'
NS = 1e9
CUT = 28.607137


def load(path):
    if path.suffix == '.sqlite3':
        con = sqlite3.connect('file:%s?mode=ro' % path, uri=True)
        rows = []
        for eid, stage, oid, ns, payload in con.execute(
                'select event_id,stage,occurrence_id,monotonic_ns,payload from events order by event_id'):
            d = json.loads(payload) if payload else {}
            d.update(event_id=eid, stage=stage, occurrence_id=oid, monotonic_ns=ns)
            rows.append(d)
        return rows
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def valid(e):
    return (e.get('completion_evidence') == 'cuda_event_synchronize'
            and e.get('finite_loss') is True and e.get('effective_gradient') is True)


def run(path, label, cut=CUT):
    rows = load(path)
    ready = [r for r in rows if r['stage'] == 'ready'][0]['monotonic_ns']
    D = [r for r in rows if r['stage'] == 'deadline_bound'][-1]['common_deadline_ns']
    stop = [r['monotonic_ns'] for r in rows if r['stage'] == 'measurement_stop']
    end = [r['monotonic_ns'] for r in rows if r['stage'] == 'run_end']
    finish = min([D] + stop + end)
    start = ready + 5 * 1_000_000_000
    prog, first_recv, occ = {}, {}, {}
    for r in rows:
        oid = r.get('occurrence_id') or ''
        if ':rgb:' not in oid:
            continue
        occ.setdefault(oid, {}).setdefault(r['stage'], []).append(r)
        if r['stage'] == 'rgb_received':
            prog[oid] = float(r['bag_progress_sec'])
            first_recv[oid] = min(prog and [int(x['monotonic_ns']) for x in occ[oid]['rgb_received']])
    first_sel = {}
    for r in rows:
        if r['stage'] == 'selected' and r.get('occurrence_id'):
            first_sel.setdefault(r['occurrence_id'], int(r['monotonic_ns']))
    acc_all = []
    for oid, st in occ.items():
        acc = [int(r['monotonic_ns']) for r in st.get('accept_train', [])
               if start <= int(r['monotonic_ns']) < finish]
        if acc:
            acc_all.append((oid, min(acc)))
    sel_sub = [(oid, a) for oid, a in acc_all if oid in prog and prog[oid] <= cut]
    timely = late = 0
    sel_delay = []
    for oid, acc in sel_sub:
        fr = first_recv[oid]
        if fr > finish - 1e9:
            continue
        done = [int(r['monotonic_ns']) for r in occ[oid].get('optimizer_completed', [])
                if valid(r) and fr <= int(r['monotonic_ns']) < finish]
        if done and min(done) - fr <= 1e9:
            timely += 1
        elif done:
            late += 1
        if oid in first_sel and first_sel[oid] >= acc:
            sel_delay.append((first_sel[oid] - acc) / NS)
    n = timely + late
    print(label, dict(
        cut_progress=cut, accepted_in_W_with_progress_le_cut=len(sel_sub),
        accepted_in_W_all=len(acc_all), mature_with_completion_window=n,
        timely=timely, late=late,
        timely_ratio=round(timely / n, 4) if n else None,
        accept_to_first_selected_p50=round(statistics.median(sel_delay), 4) if sel_delay else None,
        accept_to_first_selected_n=len(sel_delay)))


if __name__ == '__main__':
    run(S2, 'S2')
    run(Q2, 'Q2_same_progress_band')
    run(Q2, 'Q2_all_W', cut=1e9)
