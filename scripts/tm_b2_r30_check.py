#!/usr/bin/env python3
"""Minimal field checks for the B2-R read-only geometry export.

Checks the actual run products (no synthetic map): point/node/role identity,
the point's exported 0.1 m cell, finite plane normals and the node footprint
constraint, and that the runner's argv and output directory are the real ones.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import List, Optional


def read_jsonl(path: Path):
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def finite3(v) -> bool:
    return len(v) == 3 and all(math.isfinite(float(x)) for x in v)


def check_run(run_dir: Path, name: Optional[str] = None) -> dict:
    run_dir = Path(run_dir)
    errors = []  # type: List[str]
    warnings = []  # type: List[str]
    info: dict = {'run_dir': str(run_dir), 'name': name or run_dir.name}

    required = ['census.json', 'census.json.cells.jsonl',
                'census.json.planes.jsonl', 'census.json.points.jsonl',
                'dyn_cleanup.jsonl', 'runtime.jsonl', 'fastlivo_mat_out.txt',
                'commands.json', 'run_window.json']
    missing = [p for p in required if not (run_dir / p).is_file()]
    if missing:
        errors.append('missing files: %s' % missing)
        return {'ok': False, 'errors': errors, 'warnings': warnings, 'info': info}

    census = json.loads((run_dir / 'census.json').read_text(encoding='utf-8'))
    info['schema'] = census.get('schema')
    if census.get('schema') != 'tmr-b1-map-census-v1':
        errors.append('unexpected census schema')
    if census.get('support_points_ms') is None:
        errors.append('support_points_ms missing')
    if not str(census.get('support_points_file', '')).endswith('.points.jsonl'):
        errors.append('support_points_file missing')
    cell_size = float(census.get('cell_size', 0.0))
    if abs(cell_size - 0.1) > 1e-9:
        errors.append('unexpected cell_size %r' % cell_size)

    totals = census.get('totals') or {}
    nodes = int(totals.get('nodes', 0))
    if nodes <= 0:
        errors.append('empty endpoint map')

    # Point rows: identity, role consistency, finite values and exported cell.
    role_counts = defaultdict(int)
    cell_counts = defaultdict(lambda: {'main_entries': 0,
                                       'ancestor_entries': 0,
                                       'incomplete_entries': 0})
    node_ids = set()
    n_points = 0
    n_cell_mismatch = 0
    n_cell_boundary = 0
    for row in read_jsonl(run_dir / 'census.json.points.jsonl'):
        n_points += 1
        p = row.get('point')
        key = row.get('cell')
        role = row.get('role')
        if not finite3(p) or len(key) != 3:
            errors.append('non-finite point/cell at row %d' % n_points)
            break
        role_counts[role] += 1
        node_ids.add(int(row.get('node_id', -1)))
        complete = bool(row.get('supports_complete'))
        children = bool(row.get('has_children'))
        expected = 'incomplete' if not complete else ('ancestor' if children else 'main')
        if role != expected:
            errors.append('role inconsistency at row %d' % n_points)
            break
        if not (float(row.get('node_half', 0.0)) > 0.0):
            errors.append('node_half not positive at row %d' % n_points)
            break
        if not finite3(row.get('node_center')):
            errors.append('node_center not finite at row %d' % n_points)
            break
        ikey = tuple(int(x) for x in key)
        want = tuple(int(math.floor(float(x) / cell_size)) for x in p)
        if ikey != want:
            dist = min(abs(float(p[i]) / cell_size - round(float(p[i]) / cell_size))
                       for i in range(3))
            if dist < 1e-7:
                n_cell_boundary += 1
            else:
                n_cell_mismatch += 1
        bucket = 'main_entries' if role == 'main' else (
            'ancestor_entries' if role == 'ancestor' else 'incomplete_entries')
        cell_counts[ikey][bucket] += 1
    if n_cell_mismatch:
        errors.append('%d point cells disagree with floor(point/0.1)' % n_cell_mismatch)
    info.update({
        'points': n_points,
        'roles': dict(role_counts),
        'nodes_with_points': len(node_ids),
        'cell_boundary_rounding': n_cell_boundary,
    })
    if n_points != (int(totals.get('support_entries', -1))):
        errors.append('point rows %d != totals.support_entries %r'
                      % (n_points, totals.get('support_entries')))
    for role, key in (('main', 'main_support_entries'),
                      ('ancestor', 'ancestor_copy_entries'),
                      ('incomplete', 'incomplete_support_entries')):
        if int(role_counts.get(role, 0)) != int(totals.get(key, -1)):
            errors.append('%s point count %d != totals.%s %r'
                          % (role, role_counts.get(role, 0), key, totals.get(key)))

    # Aggregated cell file must be the same partition of the same point rows.
    cells = {tuple(int(x) for x in d['cell']): d
             for d in read_jsonl(run_dir / 'census.json.cells.jsonl')}
    info['cells'] = len(cells)
    if set(cells) != set(cell_counts):
        errors.append('cell keys differ between points and cells export')
    else:
        for key, agg in cell_counts.items():
            row = cells[key]
            for field in ('main_entries', 'ancestor_entries', 'incomplete_entries'):
                if int(row.get(field, -1)) != agg[field]:
                    errors.append('cell %r %s mismatch' % (key, field))
                    break
            if errors and errors[-1].startswith('cell '):
                break

    # Planes: finite unit-ish normals, plane center inside its node footprint.
    plane_count = 0
    bad_norm = 0
    bad_footprint = 0
    for row in read_jsonl(run_dir / 'census.json.planes.jsonl'):
        plane_count += 1
        c = row.get('center')
        n = row.get('normal')
        half = float(row.get('node_half', 0.0))
        nc = row.get('node_center')
        if not (finite3(c) and finite3(n) and finite3(nc)) or not half > 0.0:
            errors.append('bad plane geometry at row %d' % plane_count)
            break
        norm = math.sqrt(sum(float(x) * float(x) for x in n))
        if norm < 0.5 or abs(norm - float(row.get('normal_norm', norm))) > 1e-6:
            bad_norm += 1
        if any(abs(float(c[i]) - float(nc[i])) > half + 1e-6 for i in range(3)):
            bad_footprint += 1
    if bad_norm:
        errors.append('%d planes have invalid normals' % bad_norm)
    if bad_footprint:
        errors.append('%d plane centers lie outside their node AABB' % bad_footprint)
    if plane_count != int(totals.get('planes', -1)):
        errors.append('plane rows %d != totals.planes %r'
                      % (plane_count, totals.get('planes')))
    info['planes'] = plane_count

    # The real argv/output root, not a reused B1 directory.
    commands = json.loads((run_dir / 'commands.json').read_text(encoding='utf-8'))
    root = str(run_dir.parent.resolve())
    expected_dir = str((run_dir.parent / (name or run_dir.name)).resolve())
    if str(Path(commands.get('run_dir', '')).resolve()) != expected_dir:
        errors.append('commands.run_dir is not this run directory')
    if not expected_dir.startswith(root + '/'):
        errors.append('run directory is outside its output root')
    if ('dyn_cleanup_apply:=%s' % ('true' if commands.get('apply') else 'false')) not in commands.get('launch', ''):
        errors.append('launch argv does not carry the requested apply flag')
    if name and ('--run-id %s' % ('b2r30-' + name)) not in ' '.join(commands.get('d5', [])):
        warnings.append('D5 run id differs from b2r30-<run>')
    info['argv_ok'] = True

    result = {'ok': not errors, 'errors': errors, 'warnings': warnings,
              'info': info}
    (run_dir / 'check.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('run_dir', type=Path, nargs='+')
    args = ap.parse_args()
    failed = False
    for run_dir in args.run_dir:
        result = check_run(run_dir)
        print(json.dumps(result, indent=2, sort_keys=True))
        failed = failed or not result['ok']
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
