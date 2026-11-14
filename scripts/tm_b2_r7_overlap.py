#!/usr/bin/env python3
"""B2-R7 read-only overlap audit: existing R6 deletions vs fixed M3 grid.

No ROS, GPU, bag replay, or new logs.  The script reads only the existing R6
run products, the M3 fixed 0.1 m reference, and the v2 alignment.  Main map
points and main deletion points are transformed from each run's ``camera_init``
into the common reference frame *before* 0.1 m quantization:

    key(P) = floor((R @ P + t) / 0.1)

``ancestor`` deletion records are reported separately and never added to
``main``.  Requested-cell keys are transformed through their cell centres
(``(key + 0.5) * 0.1``); that is explicitly a cell-level approximation and is
not mixed with the actual deleted-point XYZ counts.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CELL = 0.1
R6 = ROOT / 'output/s6/tmr_preflight/b2_r6'
M3 = ROOT / 'output/s6/tmr_preflight/b2_m3'
DEFAULT_OUT = ROOT / 'output/s6/tmr_preflight/b2_r7'


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def quantize(points: np.ndarray) -> list[tuple[int, int, int]]:
    keys = np.floor(points / CELL).astype(np.int64)
    return [tuple(int(v) for v in row) for row in keys]


def load_free_cells() -> tuple[list[tuple[int, int, int]], set]:
    rows = list(csv.DictReader(open(M3 / 'tables/per_cell.csv', encoding='utf-8')))
    free = [tuple(int(float(r[k])) for k in
                  ('cell_key_x', 'cell_key_y', 'cell_key_z'))
            for r in rows if r['status'] == 'free']
    return free, set(free)


def load_transform(run: str) -> tuple[np.ndarray, np.ndarray, dict]:
    alignment = json.load(open(R6 / 'geometry/alignment.json', encoding='utf-8'))
    entry = alignment['runs'][run]
    rot = np.asarray(entry['rotation_est_to_ref'], dtype=float)
    trans = np.asarray(entry['translation'], dtype=float)
    return rot, trans, alignment


def load_final_main_points(run: str) -> np.ndarray:
    rows = read_jsonl(R6 / run / 'census.json.points.jsonl')
    pts = np.asarray([r['point'] for r in rows if r['role'] == 'main'], dtype=float)
    assert len(pts) > 0, run
    return pts


def load_executed(run: str) -> list[dict]:
    path = R6 / run / 'dyn_cleanup.jsonl'
    return [r for r in read_jsonl(path) if r.get('event') == 'status_executed']


def load_removed(run: str) -> list[dict]:
    path = R6 / run / 'dyn_cleanup.jsonl.removed.jsonl'
    return read_jsonl(path) if path.is_file() else []


def request_cells(executed: list[dict]) -> tuple[list[tuple[int, int, int]], int]:
    """Return requested cells in their own run frame and the event-sum count."""
    out: list[tuple[int, int, int]] = []
    declared = 0
    for row in executed:
        flat = row.get('cells') or []
        assert len(flat) % 3 == 0, row.get('header_seq')
        cells = [tuple(int(float(v)) for v in flat[i:i + 3])
                 for i in range(0, len(flat), 3)]
        n_declared = int(float(row.get('requested_cells', 0)))
        assert len(cells) == n_declared, (row.get('header_seq'), len(cells), n_declared)
        declared += n_declared
        out.extend(cells)
    return out, declared


def transform_cells(cells: list[tuple[int, int, int]],
                    rot: np.ndarray, trans: np.ndarray) -> list[tuple[int, int, int]]:
    centres = (np.asarray(cells, dtype=float) + 0.5) * CELL
    moved = (rot @ centres.T).T + trans
    return quantize(moved)


def audit_completeness(executed: list[dict], removed: list[dict]) -> dict:
    n_records = len(removed)
    audit_records = sum(int(float(r.get('removed_audit_records', 0))) for r in executed)
    lio_total = sum(int(float(r.get('lio_points_removed', 0))) for r in executed)
    main_declared = sum(int(float(r.get('removed_main_points', 0))) for r in executed)
    ancestor_declared = sum(int(float(r.get('lio_ancestor_copy_points_removed', 0)))
                            for r in executed)
    roles = {r: sum(1 for x in removed if x['role'] == r)
             for r in ('main', 'ancestor')}
    complete = all(str(r.get('removed_audit_complete', '')).lower() == 'true'
                   for r in executed)
    by_seq: dict[str, int] = {}
    for rec in removed:
        by_seq[str(rec['header_seq'])] = by_seq.get(str(rec['header_seq']), 0) + 1
    declared_by_seq = {str(r['header_seq']): int(float(r.get('removed_audit_records', 0)))
                       for r in executed}
    per_seq_ok = all(by_seq.get(seq, 0) == n for seq, n in declared_by_seq.items())
    no_orphan = set(by_seq).issubset(set(declared_by_seq))
    per_event_totals_ok = all(
        int(float(r.get('removed_audit_records', 0))) ==
        int(float(r.get('lio_points_removed', 0))) ==
        int(float(r.get('removed_main_points', 0))) +
        int(float(r.get('lio_ancestor_copy_points_removed', 0)))
        for r in executed)
    return {
        'executed_events': len(executed),
        'events_with_audit_records': sum(1 for r in executed
                                         if int(float(r.get('removed_audit_records', 0))) > 0),
        'events_without_audit_records': sum(1 for r in executed
                                            if int(float(r.get('removed_audit_records', 0))) == 0),
        'requested_cell_events': sum(int(float(r.get('requested_cells', 0))) for r in executed),
        'executed_cells_event_sum': sum(int(float(r.get('executed_cells', 0))) for r in executed),
        'removed_audit_records_declared': audit_records,
        'removed_audit_records_seen': n_records,
        'lio_points_removed_declared': lio_total,
        'main_points_declared': main_declared,
        'ancestor_points_declared': ancestor_declared,
        'role_counts_seen': roles,
        'all_removed_audit_complete': complete,
        'per_event_totals_match': per_event_totals_ok,
        'per_header_seq_counts_match': per_seq_ok,
        'no_orphan_audit_seq': no_orphan,
        'audit_complete': bool(audit_records == n_records == lio_total ==
                               roles['main'] + roles['ancestor'] and
                               main_declared == roles['main'] and
                               ancestor_declared == roles['ancestor'] and
                               complete and per_event_totals_ok and per_seq_ok and
                               no_orphan),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    free_list, free = load_free_cells()
    assert len(free) == 181, len(free)
    assert len(free_list) == len(free)

    alignments = json.load(open(R6 / 'geometry/alignment.json', encoding='utf-8'))
    transforms = {run: load_transform(run)[:2] for run in ('off1', 'on1')}

    final = {}
    for run in ('off1', 'on1'):
        rot, trans = transforms[run]
        pts = load_final_main_points(run)
        moved = (rot @ pts.T).T + trans
        all_cells = set(quantize(moved))
        final[run] = {
            'main_points_total': int(len(pts)),
            'unique_main_cells_all': len(all_cells),
            'occupied_181': all_cells & free,
        }
    off = final['off1']['occupied_181']
    on = final['on1']['occupied_181']
    common = off & on
    on_only = on - off
    off_only = off - on

    # Independent reconstruction of the R6 headline counts; fail loudly if the
    # v2 transform/grid is not the one used by the R6 scorer.
    assert len(off) == 24 and len(on) == 30, (len(off), len(on))
    assert len(common) == 15 and len(on_only) == 15 and len(off_only) == 9, (
        len(common), len(on_only), len(off_only))

    executed_off = load_executed('off1')
    executed_on = load_executed('on1')
    removed_off = load_removed('off1')
    removed_on = load_removed('on1')
    assert not executed_off and not removed_off, 'OFF arm must not delete'
    audit = audit_completeness(executed_on, removed_on)
    assert audit['main_points_declared'] == 2782, audit
    assert audit['ancestor_points_declared'] == 366, audit
    assert audit['audit_complete'], audit

    # Requested cells: cell-centre transform, explicitly approximate.
    req_cells, req_declared = request_cells(executed_on)
    assert req_declared == len(req_cells) == audit['requested_cell_events']
    rot_on, trans_on = transforms['on1']
    req_keys = transform_cells(req_cells, rot_on, trans_on)
    req_unique = set(req_keys)

    # Actual main deletion points: XYZ first, quantize after v2 transform.
    main_records = [r for r in removed_on if r['role'] == 'main']
    anc_records = [r for r in removed_on if r['role'] == 'ancestor']
    main_xyz = np.asarray([r['point'] for r in main_records], dtype=float)
    unique_main_points = len({tuple(p) for p in main_xyz.tolist()})
    moved = (rot_on @ main_xyz.T).T + trans_on
    del_keys = quantize(moved)
    del_set = set(del_keys)
    assert len(del_keys) == 2782
    assert len(anc_records) == 366
    n_del_cells = len(del_set)

    def overlaps(keys: list[tuple[int, int, int]], key_set: set) -> dict:
        pts = sum(1 for k in keys if k in key_set)
        cells = len(set(keys) & key_set)
        return {'main_deletion_points': pts, 'main_deletion_unique_cells': cells}

    rows = []
    sets = [
        ('181 fixed free cells', free),
        ('ON final occupied (30)', on),
        ('OFF final occupied (24)', off),
        ('common ON/OFF (15)', common),
        ('ON-only (15)', on_only),
        ('OFF-only (9)', off_only),
    ]
    for label, key_set in sets:
        req_events = sum(1 for k in req_keys if k in key_set)
        req_unique_in = len(req_unique & key_set)
        o = overlaps(del_keys, key_set)
        rows.append({
            'set': label,
            'set_size': len(key_set),
            'request_cell_events': req_events,
            'request_unique_cells_centre_approx': req_unique_in,
            'main_deletion_points': o['main_deletion_points'],
            'main_deletion_unique_cells': o['main_deletion_unique_cells'],
            'main_points_pct_of_total': round(
                100.0 * o['main_deletion_points'] / len(del_keys), 3),
            'main_cells_pct_of_total': round(
                100.0 * o['main_deletion_unique_cells'] / n_del_cells, 3),
        })

    # Per-cell detail for every actual main-deletion cell.
    counts: dict[tuple[int, int, int], int] = {}
    for key in del_keys:
        counts[key] = counts.get(key, 0) + 1
    cell_rows = []
    for key in sorted(counts):
        in181 = key in free
        if key in common:
            cls = 'on-common'
        elif key in on_only:
            cls = 'on-only'
        elif key in off_only:
            cls = 'off-only'
        elif in181:
            cls = 'free-not-occupied'
        else:
            cls = 'outside-181'
        cell_rows.append({
            'cell_x': key[0], 'cell_y': key[1], 'cell_z': key[2],
            'main_deletion_points': counts[key],
            'in_181': int(in181),
            'in_off24': int(key in off),
            'in_on30': int(key in on),
            'class': cls,
        })

    # Consistency checks that keep the three granularities separate.
    assert sum(r['main_deletion_points'] for r in rows[1:3]) == \
        sum(1 for k in del_keys if k in on) + sum(1 for k in del_keys if k in off)
    assert rows[3]['main_deletion_points'] + rows[4]['main_deletion_points'] == \
        rows[1]['main_deletion_points']
    assert rows[3]['main_deletion_points'] + rows[5]['main_deletion_points'] == \
        rows[2]['main_deletion_points']

    inputs = [
        R6 / 'geometry/alignment.json',
        M3 / 'tables/per_cell.csv',
        R6 / 'on1' / 'dyn_cleanup.jsonl',
        R6 / 'on1' / 'dyn_cleanup.jsonl.removed.jsonl',
        R6 / 'on1' / 'census.json.points.jsonl',
        R6 / 'off1' / 'census.json.points.jsonl',
    ]
    payload = {
        'schema': 'tmr-b2-r7-overlap-v1',
        'scope': ('read-only CPU audit of existing B2-R6 logs; no ROS/GPU/bag '
                  'replay, no new observations, no parameter or label change'),
        'grid': {
            'cell_size_m': CELL,
            'key_rule': 'floor((R @ XYZ + t) / 0.1) in the common reference frame',
            'common_reference': alignments['common_reference'],
            'alignment_note': alignments['note'],
        },
        'inputs': [{'path': str(p), 'sha256': sha256(p), 'bytes': p.stat().st_size}
                   for p in inputs],
        'final_occupancy': {
            run: {
                'main_points_total': final[run]['main_points_total'],
                'unique_main_cells_all': final[run]['unique_main_cells_all'],
                'R_181': len(final[run]['occupied_181']),
            } for run in ('off1', 'on1')
        },
        'final_sets': {
            'common': len(common), 'on_only': len(on_only),
            'off_only': len(off_only), 'union': len(off | on),
        },
        'deletion_audit': audit,
        'request_cell_granularity': {
            'requested_cell_events': len(req_keys),
            'unique_requested_cells_own_frame': len(set(req_cells)),
            'unique_requested_cells': len(req_unique),
            'transform': ('requested cells are map cell indices in the ON run frame; '
                          'they are moved with their centres (key+0.5)*0.1 through the '
                          'same v2 SE(3). This is a cell-level approximation, not '
                          'actual deleted-point XYZ.'),
        },
        'actual_main_deletion_granularity': {
            'points': len(del_keys),
            'unique_points': unique_main_points,
            'unique_cells': len(del_set),
            'ancestor_records_excluded': len(anc_records),
            'events_with_main_records': audit['events_with_audit_records'],
        },
        'overlap_table': rows,
        'still_occupied_note': (
            f'Among the {len(del_set & free)} fixed-181 cells hit by a main '
            f'deletion point, {sum(1 for k in (del_set & free) if k in on)} are '
            'occupied by ON main points in the final census, holding '
            f'{sum(1 for k in del_keys if k in free and k in on)} of the '
            f'{rows[0]["main_deletion_points"]} fixed-181 deletion points. '
            'This is an overlap phenomenon only; it does not prove reinsertion, '
            'clearing, or a unique failure cause.'),
        'caveats': [
            'Main deletion records are exact point XYZ from the R6 removed audit; '
            'ancestor copies are separate and never counted as main.',
            'Requested cells are transformed by cell centres and are reported '
            'separately from actual deleted-point XYZ.',
            'ON/OFF final occupancy is recomputed from census main points under the '
            'v2 alignment; it is not copied from the R6 table.',
            'Deletion coverage is local to this 30 s, single-bag, 181-cell region and '
            'does not establish global static safety.',
        ],
    }

    (out / 'overlap_summary.json').write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    with open(out / 'overlap_table.csv', 'w', newline='', encoding='utf-8') as f:
        fields = list(rows[0].keys())
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    with open(out / 'deleted_main_cells.csv', 'w', newline='', encoding='utf-8') as f:
        fields = ['cell_x', 'cell_y', 'cell_z', 'main_deletion_points',
                  'in_181', 'in_off24', 'in_on30', 'class']
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(cell_rows)

    print(json.dumps({
        'final_occupancy': payload['final_occupancy'],
        'final_sets': payload['final_sets'],
        'deletion_audit': audit,
        'request_cell_granularity': payload['request_cell_granularity'],
        'actual_main_deletion_granularity': payload['actual_main_deletion_granularity'],
        'overlap_table': rows,
    }, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
