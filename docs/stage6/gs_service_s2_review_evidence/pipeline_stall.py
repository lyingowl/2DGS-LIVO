#!/usr/bin/env python3
"""Read-only S2/Q2 pipeline stall check (wall ready-offset and source progress).

Reports, per run: last/first wall offsets of each RGB pipeline stage, gaps >5 s,
and the RGB terminal disposition by ready-offset band.  Q2 comes from its sqlite
R4 export; S2 from jsonl.  No ROS, GPU or training.
"""
import collections
import json
from pathlib import Path

from matched_population import load, S2, Q2

BANDS = [(0, 10), (10, 20), (20, 30), (30, 37.6), (37.6, 60), (60, 90), (90, 120),
         (120, 140), (140, 161)]
TERM = ('accept_train', 'accept_test', 'policy_reject', 'flush', 'sync_observation_lost')


def analyse(path, label):
    rows = load(path)
    ready = [r for r in rows if r['stage'] == 'ready'][0]['monotonic_ns']
    prog = {}
    occ = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows:
        oid = r.get('occurrence_id') or ''
        if ':rgb:' not in oid:
            continue
        occ[oid][r['stage']].append(r)
        if r['stage'] == 'rgb_received':
            prog[oid] = float(r['bag_progress_sec'])
    print(label)
    for stage in ('rgb_received', 'synced', 'enqueued', 'dequeued', 'policy_reject', 'accept_train'):
        ts = sorted(((r['monotonic_ns'] - ready) / 1e9, prog.get(r['occurrence_id']))
                    for r in rows if r['stage'] == stage and ':rgb:' in (r.get('occurrence_id') or ''))
        gaps = [(round(a[0], 2), round(b[0], 2)) for a, b in zip(ts, ts[1:]) if b[0] - a[0] > 5]
        mx = max((p for _, p in ts if p is not None), default=None)
        print('  %-13s n=%4d wall[%s..%s] gaps>5s=%s source_progress_max=%s' % (
            stage, len(ts), round(ts[0][0], 2) if ts else '-', round(ts[-1][0], 2) if ts else '-',
            gaps, round(mx, 3) if mx is not None else '-'))
    tab = collections.defaultdict(collections.Counter)
    for oid, st in occ.items():
        if 'rgb_received' not in st:
            continue
        t = (min(int(r['monotonic_ns']) for r in st['rgb_received']) - ready) / 1e9
        band = next((b for b in BANDS if b[0] <= t < b[1]), (161, 999))
        tab[band]['received'] += 1
        tab[band]['term:' + next((x for x in TERM if x in st), 'none')] += 1
    for band in BANDS:
        if tab[band]:
            print('  band %-10s %s' % (band, dict(tab[band])))


if __name__ == '__main__':
    analyse(S2, 'S2')
    analyse(Q2, 'Q2')
