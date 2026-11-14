#!/usr/bin/env python3
"""B2-R8 read-only classification of the 30 ON final cells.

Only existing B2-R6 logs are read.  No ROS/GPU/bag replay, no new logs, no
parameter or label changes.  The 30 ON final occupied cells (2 main-deletion
hits + 28 unhit) are classified per cell as:

  1 never_confirmed
  2 confirmed_not_received_or_skipped
  3 confirmed_cleaned           (requires an actual ``role=main`` deletion)
  unknown

The only "confirmed" source used here is the outward cleanup status
(``status_recv.status_state == confirmed`` with a non-empty cell list); the D5
internal per-frame ``counts.n_confirmed_cells`` and warm-up counts are not
treated as outward confirmation.  The target cell set and coordinate scoring
are rebuilt from the R7 helpers (same v2 SE(3), 0.1 m quantization).
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
R6 = ROOT / 'output/s6/tmr_preflight/b2_r6'
M3 = ROOT / 'output/s6/tmr_preflight/b2_m3'
DEFAULT_OUT = ROOT / 'output/s6/tmr_preflight/b2_r8'
CELL = 0.1


def load_r7():
    path = ROOT / 'scripts/tm_b2_r7_overlap.py'
    spec = importlib.util.spec_from_file_location('tm_b2_r7_overlap', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def quantize(points) -> list[tuple[int, int, int]]:
    arr = np.asarray(points, dtype=float)
    return [tuple(int(v) for v in row)
            for row in np.floor(arr / CELL).astype(np.int64)]


def status_cells(row: dict) -> list[tuple[int, int, int]]:
    flat = row.get('cells') or []
    assert len(flat) % 3 == 0, row.get('header_seq')
    cells = [tuple(int(float(v)) for v in flat[i:i + 3])
             for i in range(0, len(flat), 3)]
    assert len(cells) == int(float(row.get('n_cells', 0))), (
        row.get('header_seq'), len(cells), row.get('n_cells'))
    return cells


def cheb(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return max(abs(a[i] - b[i]) for i in range(3))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    r7 = load_r7()

    # ---- target set: same reconstruction as R7 -------------------------
    free_list, free = r7.load_free_cells()
    assert len(free) == 181 and len(free_list) == 181
    rot, trans, alignment = r7.load_transform('on1')

    on_pts = r7.load_final_main_points('on1')
    on_raw = set(quantize(on_pts))
    on_moved = set(quantize((rot @ on_pts.T).T + trans))
    on30 = on_moved & free
    assert len(on30) == 30, len(on30)
    # The v2 transform is near identity; the scored ON set is unchanged.
    assert (on_raw & free) == on30, 'transform changed the scored ON set'

    removed = r7.load_removed('on1')
    main_records = [r for r in removed if r['role'] == 'main']
    anc_records = [r for r in removed if r['role'] == 'ancestor']
    main_xyz = np.asarray([r['point'] for r in main_records], dtype=float)
    main_keys = quantize((rot @ main_xyz.T).T + trans)
    del_counts = collections.Counter(main_keys)
    main_del_cells = set(del_counts)
    assert len(main_keys) == 2782 and len(main_del_cells) == 499
    assert len(anc_records) == 366

    hit = on30 & main_del_cells
    target = on30 - main_del_cells
    assert hit == {(34, 0, 16), (41, 2, 22)}, sorted(hit)
    assert len(target) == 28
    assert del_counts[(34, 0, 16)] == 3
    assert del_counts[(41, 2, 22)] == 11

    executed = r7.load_executed('on1')
    audit = r7.audit_completeness(executed, removed)
    assert audit['audit_complete'] and audit['main_points_declared'] == 2782
    assert audit['ancestor_points_declared'] == 366

    # Requested cells (same records as the status cells consumed by cleanup).
    req_cells_raw, req_declared = r7.request_cells(executed)
    assert req_declared == len(req_cells_raw) == audit['requested_cell_events'] == 4237
    req_keys = r7.transform_cells(req_cells_raw, rot, trans)
    req_unique = set(req_keys)
    assert len(req_unique) == 2100

    # ---- completeness of the D5 publication / cleanup records ----------
    node_rows = read_jsonl(R6 / 'on1' / 'node_frames.jsonl')
    frames = [r for r in node_rows if r['kind'] == 'frame']
    stale = [r for r in node_rows if r['kind'] == 'stale_clear']
    rejects = [r for r in node_rows if r['kind'] == 'reject']
    assert (len(frames), len(stale), len(rejects)) == (589, 209, 592)
    assert all(r['status_publish_return_mono_ns'] >
               r['status_publish_call_mono_ns'] > 0 for r in frames + stale)
    node_summary = json.load(open(R6 / 'on1' / 'node_summary.json', encoding='utf-8'))
    counters = node_summary['counters']
    assert counters['processed'] == 589
    assert counters['confirmed_nonempty'] == counters['confirmed_nonempty_timely'] == 386
    assert counters['stale_clears'] == 209
    assert counters['timely'] == 586 and counters['late'] == 3
    assert counters['core_errors'] == counters['publish_errors'] == 0
    confirmed_frames = [r for r in frames if r.get('state') == 'confirmed']
    assert len(confirmed_frames) == 386
    assert all(r['reason'] == 'confirmed_cells' and
               r['counts']['n_confirmed_cells'] > 0 for r in confirmed_frames)
    # Output buffers are far above the observed maxima, so no cell/point
    # truncation can explain a missing confirmation in this run.
    max_cells = max(r['counts']['n_confirmed_cells'] for r in confirmed_frames)
    max_points = max(len(r['confirmed_points']) for r in confirmed_frames)
    assert max_cells == 42 and max_points == 54
    assert max_cells < 20000 and max_points < 40000

    cleanup = read_jsonl(R6 / 'on1' / 'dyn_cleanup.jsonl')
    recv = [r for r in cleanup if r.get('event') == 'status_recv']
    skipped = [r for r in cleanup if r.get('event') == 'status_skipped']
    exec_rows = [r for r in cleanup if r.get('event') == 'status_executed']
    assert (len(recv), len(skipped), len(exec_rows)) == (783, 412, 371)

    recv_conf = [r for r in recv if r.get('status_state') == 'confirmed']
    assert len(recv_conf) == 371
    assert all(r['status_reason'] == 'confirmed_cells' for r in recv_conf)
    assert len({r['header_seq'] for r in recv_conf}) == 371
    # Every received confirmed status was executed; no confirmed skip exists.
    assert {r['header_seq'] for r in recv_conf} == {r['header_seq'] for r in exec_rows}
    assert all(r['decision'] == 'execute' for r in exec_rows)
    assert all(int(float(r.get('n_cells', 0))) == 0 for r in skipped)
    assert all(r.get('status_state') != 'confirmed' for r in skipped)

    # The 209 duplicate status_recv rows are the stale_clear republications.
    by_seq = collections.defaultdict(list)
    for r in recv:
        by_seq[int(r['header_seq'])].append(r)
    dups = {k: v for k, v in by_seq.items() if len(v) > 1}
    assert len(dups) == 209
    assert all(len(v) == 2 for v in dups.values())
    assert all(sum(1 for x in v if x['status_reason'] == 'stale_output') == 1
               for v in dups.values())

    recv_seqs = set(by_seq)
    missing = [r for r in confirmed_frames
               if int(r['source']['header_seq']) not in recv_seqs]
    assert len(missing) == 386 - 371 == 15
    assert all(r['status_publish_return_mono_ns'] > 0 and
               len(r['confirmed_points']) > 0 for r in missing)

    # ---- outward confirmed cells and the point/cell invariant ----------
    # For every directly received confirmed status, each published cell is at
    # most one 0.1 m cell away from a logged confirmed point.  The one-cell
    # offset is the float/double boundary convention; it is the only observed
    # discrepancy and it is used as a conservative bound below.
    invariant = collections.Counter()
    for r in recv_conf:
        seq = int(r['header_seq'])
        cell_keys = status_cells(r)
        point_keys = set(quantize(np.asarray(frames_by_seq(frames, seq)['confirmed_points'],
                                             dtype=float)))
        assert point_keys, seq
        for c in cell_keys:
            d = min(cheb(c, p) for p in point_keys)
            assert d <= 1, (seq, c, d)
            invariant[d] += 1
    assert invariant[1] == 7 and invariant[0] == 4230, invariant

    conf_cells_raw = [c for r in recv_conf for c in status_cells(r)]
    conf_cells = r7.transform_cells(conf_cells_raw, rot, trans)
    # The cell-centre transform moves no received status cell in this run.
    assert conf_cells == conf_cells_raw
    assert set(conf_cells) == req_unique
    assert not (set(conf_cells) & target)
    assert not (req_unique & target)

    # Missing confirmed statuses: cell lists were not logged.  Bound them with
    # their confirmed points; no target cell may be within one cell of any such
    # point (a published cell is within one cell of a confirmed point).
    missing_info = []
    missing_cell_sets = []
    for r in missing:
        seq = int(r['source']['header_seq'])
        p = np.asarray(r['confirmed_points'], dtype=float)
        moved = (rot @ p.T).T + trans
        cells_moved = quantize(moved)
        cells_raw = quantize(p)
        missing_cell_sets.append(set(cells_moved))
        min_d = min(cheb(c, t) for c in cells_moved for t in target)
        min_d_raw = min(cheb(c, t) for c in cells_raw for t in target)
        assert min(min_d, min_d_raw) >= 2, (seq, min_d, min_d_raw)
        missing_info.append({
            'header_seq': seq,
            'header_ts': float(r['source']['header_ts']),
            'n_confirmed_cells': int(r['counts']['n_confirmed_cells']),
            'n_confirmed_points': len(p),
            'unique_point_cells': len(set(cells_moved)),
            'min_chebyshev_to_target': int(min(min_d, min_d_raw)),
            'target_cell_possible': False,
        })

    # ---- per-cell classification ---------------------------------------
    executed_by_seq = {r['header_seq']: r for r in exec_rows}
    cell_rows = []
    counts = collections.Counter()
    for cell in sorted(on30):
        cell_recv = [r for r in recv_conf if cell in set(status_cells(r))]
        # All received confirmed statuses are executed.  Record the shortest
        # executed event and whether it removed any actual main point.
        executed_events = [executed_by_seq[r['header_seq']] for r in cell_recv]
        skipped_events = [r for r in skipped if cell in set(status_cells(r))]
        missing_min = min((cheb(cell, c) for cells in missing_cell_sets for c in cells),
                          default=999)
        missing_possible = missing_min <= 1
        main_pts = del_counts.get(cell, 0)
        deleted_seqs = sorted({int(r['header_seq']) for r in main_records
                               if tuple(int(v) for v in np.floor(
                                   (rot @ np.asarray(r['point'], dtype=float) + trans) / CELL))
                               == cell})
        if main_pts > 0 and cell_recv:
            cls = '3_confirmed_cleaned'
        elif main_pts > 0:
            cls = 'unknown_deleted_without_received_confirmation'
        elif cell_recv:
            # Received and executed, but no actual main deletion in this cell.
            cls = 'unknown_confirmed_no_main_deletion'
        elif skipped_events or missing_possible:
            cls = '2_confirmed_not_received_or_skipped'
        else:
            cls = '1_never_confirmed'
        counts[cls] += 1

        shortest = None
        if deleted_seqs:
            seq = str(deleted_seqs[0])
            ev = executed_by_seq[seq]
            shortest = {
                'source': 'dyn_cleanup.jsonl status_executed',
                'header_seq': int(seq),
                'header_ts': float(ev['header_ts']),
                'last_source_stamp': float(ev['last_source_stamp']),
                'removed_main_points_event': int(float(ev['removed_main_points'])),
            }
        cell_rows.append({
            'cell_x': cell[0], 'cell_y': cell[1], 'cell_z': cell[2],
            'in_on30': 1,
            'is_reference_hit': int(cell in hit),
            'main_deletion_points': main_pts,
            'main_deletion_events': len(deleted_seqs),
            'received_confirmed_events': len(cell_recv),
            'received_confirmed_seqs': ';'.join(str(r['header_seq']) for r in cell_recv),
            'received_skipped_events': len(skipped_events),
            'executed_events': len(executed_events),
            'missing_confirmed_possible': int(missing_possible),
            'missing_min_chebyshev': missing_min,
            'class': cls,
            'shortest_event': json.dumps(shortest, ensure_ascii=False) if shortest else '',
        })

    target_rows = [r for r in cell_rows if not r['is_reference_hit']]
    assert len(target_rows) == 28
    assert all(r['class'] == '1_never_confirmed' for r in target_rows), \
        collections.Counter(r['class'] for r in target_rows)
    assert sum(1 for r in cell_rows if r['class'] == '3_confirmed_cleaned') == 2
    assert not any(r['class'].startswith('2_') for r in cell_rows)

    summary_rows = [
        {
            'set': '28 unhit ON cells (focus)',
            'cells': 28,
            'class1_never_confirmed': sum(1 for r in target_rows
                                          if r['class'] == '1_never_confirmed'),
            'class2_confirmed_not_received_or_skipped': sum(
                1 for r in target_rows if r['class'].startswith('2_')),
            'class3_confirmed_cleaned': sum(1 for r in target_rows
                                            if r['class'] == '3_'),
            'unknown': sum(1 for r in target_rows if r['class'].startswith('unknown')),
        },
        {
            'set': '30 ON final cells incl. 2 reference hits',
            'cells': 30,
            'class1_never_confirmed': sum(1 for r in cell_rows
                                          if r['class'] == '1_never_confirmed'),
            'class2_confirmed_not_received_or_skipped': sum(
                1 for r in cell_rows if r['class'].startswith('2_')),
            'class3_confirmed_cleaned': sum(1 for r in cell_rows
                                            if r['class'].startswith('3_')),
            'unknown': sum(1 for r in cell_rows if r['class'].startswith('unknown')),
        },
    ]

    # ---- write outputs ---------------------------------------------------
    inputs = [
        R6 / 'geometry/alignment.json',
        M3 / 'tables/per_cell.csv',
        R6 / 'on1' / 'node_frames.jsonl',
        R6 / 'on1' / 'node_summary.json',
        R6 / 'on1' / 'dyn_cleanup.jsonl',
        R6 / 'on1' / 'dyn_cleanup.jsonl.removed.jsonl',
        R6 / 'on1' / 'census.json.points.jsonl',
    ]
    payload = {
        'schema': 'tmr-b2-r8-classification-v1',
        'scope': ('read-only CPU classification of existing B2-R6 logs; no ROS/GPU/'
                  'bag replay, no new logs, no parameter/label change'),
        'route': 'opencode-go/deepseek-v4.1-flash',
        'inputs': [{'path': str(p.relative_to(ROOT)), 'sha256': sha256(p),
                    'bytes': p.stat().st_size} for p in inputs],
        'grid': {
            'cell_size_m': CELL,
            'key_rule': 'floor((R @ XYZ + t) / 0.1) in the common reference frame',
            'alignment_note': alignment['note'],
        },
        'sets': {
            'on_final_occupied': len(on30),
            'on_reference_hits': sorted(list(hit)),
            'on_unhit_focus': len(target),
            'on_unhit_focus_cells': [list(c) for c in sorted(target)],
            'confirmed_unique_cells_received': len(set(conf_cells)),
            'requested_unique_cells': len(req_unique),
        },
        'completeness': {
            'node_frame_records': len(frames),
            'node_stale_clear_records': len(stale),
            'status_publications_expected': len(frames) + len(stale),
            'status_recv_events': len(recv),
            'status_recv_unique_seqs': len(recv_seqs),
            'status_recv_stale_duplicates': len(dups),
            'confirmed_frames': len(confirmed_frames),
            'confirmed_received': len(recv_conf),
            'confirmed_not_received': len(missing),
            'confirmed_received_but_skipped': 0,
            'skipped_events_total': len(skipped),
            'skipped_events_with_cells': sum(1 for r in skipped
                                             if int(float(r.get('n_cells', 0))) > 0),
            'max_confirmed_cells_in_frame': max_cells,
            'max_confirmed_points_in_frame': max_points,
            'max_cells_output_buffer': 20000,
            'max_points_output_buffer': 40000,
            'audit_complete': audit['audit_complete'],
            'main_deletion_points': len(main_keys),
            'ancestor_deletion_records_excluded': len(anc_records),
            'status_cell_to_point_invariant': {
                'status_cells_checked': sum(invariant.values()),
                'exact_match': invariant[0],
                'one_cell_offset': invariant[1],
                'max_offset': max(invariant),
            },
            'status_cell_transform_changed_cells': 0,
            'score_on_set_unchanged_by_transform': True,
        },
        'missing_confirmed_publications': missing_info,
        'summary': summary_rows,
        'per_cell': cell_rows,
        'caveats': [
            'Only the outward cleanup status (state=confirmed with non-empty cells) '
            'counts as confirmation; internal n_confirmed_cells and warm-up counts '
            'are not used as outward confirmation.',
            'The 15 confirmed statuses not received by cleanup have no logged cell '
            'list. They are bounded by their confirmed points: every received '
            'published cell is within one 0.1 m cell of a confirmed point, and no '
            'missing confirmed point is within one cell of a target cell.',
            'Class 3 requires an actual role=main removed point in the cell; an '
            'executed event without a main deletion is not counted as cleaned.',
            'Single bag, 30 s, one fixed 181-cell region; no global static-safety, '
            'map-benefit or causality claim.',
        ],
    }
    (out / 'classification_summary.json').write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    with open(out / 'classification_table.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
        w.writeheader()
        w.writerows(summary_rows)
    with open(out / 'per_cell_classification.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(cell_rows[0].keys()))
        w.writeheader()
        w.writerows(cell_rows)
    with open(out / 'missing_confirmed_events.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(missing_info[0].keys()))
        w.writeheader()
        w.writerows(missing_info)

    print(json.dumps({
        'summary': summary_rows,
        'completeness': payload['completeness'],
        'missing_confirmed_publications': missing_info,
        'reference_hits': [r for r in cell_rows if r['is_reference_hit']],
    }, indent=2, ensure_ascii=False))


def frames_by_seq(rows: list[dict], seq: int) -> dict:
    for r in rows:
        if r['kind'] == 'frame':
            if int(r['source']['header_seq']) == seq:
                return r
        elif int(r.get('source', {}).get('header_seq', -1)) == seq:
            return r
    raise KeyError(seq)


if __name__ == '__main__':
    main()
