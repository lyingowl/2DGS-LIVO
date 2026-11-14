#!/usr/bin/env python3
"""Independent CPU read-only recount for GS-Q2 review (no GPU, no training, no render)."""
import csv
import json
import math
import sqlite3
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[3]
Q2 = ROOT / 'output/s6/gs_quality_q2'
ATT = Q2 / 'package/attempts/attempt_20261030T092307Z'
CTL = ATT / 'ctl_s0'
NS = 1_000_000_000


def load_events():
    con = sqlite3.connect('file:%s?mode=ro' % (CTL / 'r4/events.sqlite3'), uri=True)
    rows = []
    for eid, stage, oid, payload, t in con.execute(
            'select event_id,stage,occurrence_id,payload,monotonic_ns from events order by event_id'):
        rows.append((eid, stage, oid, json.loads(payload) if payload else {}, t))
    return rows


def main():
    ev = load_events()
    ready = [t for _, s, _, _, t in ev if s == 'ready'][0]
    dl = [d for _, s, _, d, _ in ev if s == 'deadline_bound'][0]['common_deadline_ns']
    stop = [t for _, s, _, _, t in ev if s == 'measurement_stop'][0]
    start, finish = ready + 5 * NS, min(dl, stop)

    prog = {}
    for _, s, oid, d, _ in ev:
        if s == 'rgb_received' and d.get('bag_progress_sec') is not None:
            prog[oid] = d['bag_progress_sec']
    rgb_max = {}
    for _, s, oid, d, _ in ev:
        if oid and ':rgb:' in oid and oid in prog:
            rgb_max[s] = max(rgb_max.get(s, -1.0), prog[oid])

    con = sqlite3.connect('file:%s?mode=ro' % (CTL / 'model/tmr_r3/inputs.sqlite3'), uri=True)
    ledger = defaultdict(lambda: [0, None])
    for topic, status, payload in con.execute('select topic,status,payload from inputs'):
        p = json.loads(payload).get('progress')
        ledger[(topic, status)][0] += 1
        if p is not None:
            ledger[(topic, status)][1] = p if ledger[(topic, status)][1] is None else max(ledger[(topic, status)][1], p)

    term = json.load(open(CTL / 'model/tmr_r3/terminal/manifest.json'))
    by = defaultdict(dict)
    for _, s, oid, d, t in ev:
        if oid:
            by[oid].setdefault(s, (t, d))

    done = [(oid, t, d) for _, s, oid, d, t in ev if s == 'optimizer_completed']
    valid = [x for x in done if x[2].get('completion_evidence') == 'cuda_event_synchronize'
             and x[2].get('finite_loss') is True and x[2].get('effective_gradient') is True]
    w_valid = [x for x in valid if start <= x[1] < finish]

    acc = [o for o, v in by.items() if 'accept_train' in v and start <= v['accept_train'][0] < finish]
    mature = timely = late = uncompleted = excluded = 0
    for o in acc:
        v = by[o]
        if 'rgb_received' not in v:
            continue
        rt = v['rgb_received'][0]
        if rt > finish - NS:
            excluded += 1
            continue
        mature += 1
        dn = v.get('optimizer_completed')
        ok = bool(dn and dn[0] <= finish and dn[1].get('completion_evidence') == 'cuda_event_synchronize'
                  and dn[1].get('finite_loss') is True and dn[1].get('effective_gradient') is True)
        if not ok:
            uncompleted += 1
        elif (dn[0] - rt) / NS <= 1.0:
            timely += 1
        else:
            late += 1

    def q(xs):
        xs = sorted(xs)
        return dict(n=len(xs), median=round(st.median(xs), 3), p90=round(xs[int(0.9 * (len(xs) - 1))], 3), max=round(xs[-1], 3))

    lat = defaultdict(list)
    for o in acc:
        v = by[o]
        if 'rgb_received' in v and 'optimizer_completed' in v:
            lat['recv_to_accept'].append((v['accept_train'][0] - v['rgb_received'][0]) / NS)
            lat['accept_to_first_completed'].append((v['optimizer_completed'][0] - v['accept_train'][0]) / NS)

    sel = [(t, oid) for _, s, oid, _, t in ev if s == 'selected']
    first_sel = {}
    for t, oid in sel:
        first_sel.setdefault(oid, t)
    sel_gap, sel_count = [], []
    for o in acc:
        if o in first_sel:
            ta = by[o]['accept_train'][0]
            sel_gap.append((first_sel[o] - ta) / NS)
            sel_count.append(sum(1 for t, x in sel if ta <= t < first_sel[o]))

    ck = torch.load(CTL / 'terminal_checkpoint/terminal_000567.pth', map_location='cpu', weights_only=False)
    model_args = ck[0]

    diag = list(csv.DictReader(open(Q2 / 'fixed40_partial_diagnostic/per_image.csv')))
    psnr = [float(r['psnr']) for r in diag]
    pooled = 10 * math.log10(1.0 / (sum(float(r['sse_rgb']) for r in diag) / sum(float(r['n_elements']) for r in diag)))

    out = dict(
        window=dict(start_ns=start, finish_ns=finish, sec=round((finish - start) / NS, 6), stop_minus_ready_sec=round((stop - ready) / NS, 6)),
        stage_counts_rgb=dict(Counter(s for _, s, o, _, _ in ev if o and ':rgb:' in o)),
        rgb_progress_max_by_stage={k: round(v, 6) for k, v in sorted(rgb_max.items())},
        ledger_admitted_max={f'{k[0]}:{k[1]}': dict(count=v[0], progress_max=None if v[1] is None else round(v[1], 6)) for k, v in sorted(ledger.items())},
        terminal_consumed_progress_max=term['consumed_progress_max'],
        terminal_admitted_progress_max=term['admitted_progress_max'],
        total_valid_completed=len(valid),
        total_completed_rows=len(done),
        w_valid_completed=len(w_valid),
        w_valid_unique_occurrences=len({x[0] for x in w_valid}),
        w_iter_per_sec=round(len(w_valid) / ((finish - start) / NS), 4),
        accept_train_total=sum(1 for v in by.values() if 'accept_train' in v),
        accept_train_in_window=len(acc),
        mature=mature, timely=timely, late=late, uncompleted=uncompleted, excluded_last_sec=excluded,
        timely_ratio=round(timely / mature, 6) if mature else None,
        latency_sec={k: q(v) for k, v in lat.items()},
        accept_to_first_selected_sec=q(sel_gap),
        selections_between_accept_and_first_selected=dict(median=st.median(sel_count), max=max(sel_count)),
        selected_events_total=len(sel),
        checkpoint=dict(iteration=int(ck[1]), n_gaussians_means=int(model_args[1].shape[0])),
        diag_25_psnr=dict(n=len(psnr), mean=round(sum(psnr) / len(psnr), 6), median=round(st.median(psnr), 6),
                          min=round(min(psnr), 6), max=round(max(psnr), 6), pooled=round(pooled, 6)),
    )
    dst = Path(__file__).with_name('recount.json')
    dst.write_text(json.dumps(out, indent=2, ensure_ascii=False) + '\n')
    print(dst)


if __name__ == '__main__':
    main()
