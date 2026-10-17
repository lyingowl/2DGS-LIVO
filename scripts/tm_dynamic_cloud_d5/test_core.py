#!/usr/bin/env python3
"""Real C++ core checks: synthetic static background, moving cluster, pause.

The same compiled shared library used by the ROS node is exercised here; the
scene is synthetic but the free-ray history, seed, 0.2 m cluster, 3-hit
confirmation and pause revocation are the real C++ paths.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.core_binding import DynamicCloudCore  # noqa: E402

DT = 0.05


def wall_points(y_n=81, z_n=41):
    ys = np.linspace(-2.0, 2.0, y_n)
    zs = np.linspace(-1.0, 1.0, z_n)
    out = []
    for y in ys:
        for z in zs:
            out.append((5.0, float(y), float(z)))
    return np.asarray(out, dtype=np.float32)


def occluded(points, object_xyz, radius=0.25):
    """Drop background returns hidden by the moving object (real LiDAR does this)."""
    if object_xyz is None:
        return points
    ox, oy, oz = object_xyz
    scale = ox / 5.0
    keep = []
    for x, y, z in points:
        # Ray from origin through the wall point passes x=ox at (y*scale, z*scale).
        if math.hypot(y * scale - oy, z * scale - oz) < radius:
            continue
        keep.append((x, y, z))
    return np.asarray(keep, dtype=np.float32)


def blob(center, n=3):
    cx, cy, cz = center
    offsets = [(0.0, 0.0, 0.0), (0.02, 0.01, 0.0), (-0.01, -0.02, 0.01)]
    return np.asarray([(cx + dx, cy + dy, cz + dz) for dx, dy, dz in offsets[:n]],
                      dtype=np.float32)


def frame(core, t, scan_id, object_center=None, wall=None):
    pts = occluded(wall, object_center if object_center is not None else None)
    if object_center is not None:
        pts = np.vstack([pts, blob(object_center)])
    return core.process(pts, (0.0, 0.0, 0.0), t, scan_id)


def run_confirm():
    core = DynamicCloudCore()
    wall = wall_points()
    try:
        rows = []
        for k in range(2):
            r = frame(core, 0.05 * (k + 1), 100 + k, None, wall)
            rows.append(('background', r['stats']['n_confirmed_cells'], r['stats']['n_candidate_cells']))
        for k in range(4):
            r = frame(core, 0.2 + DT * k, 200 + k, (3.0, 0.0, 0.0), wall)
            rows.append(('move', r['stats']['n_confirmed_cells'], r['stats']['n_candidate_cells']))
        for k in range(3):
            r = frame(core, 0.4 + DT * k, 300 + k, None, wall)
            rows.append(('after', r['stats']['n_confirmed_cells'], r['stats']['n_candidate_cells']))
        return rows
    finally:
        core.close()


def run_duplicate():
    core = DynamicCloudCore()
    wall = wall_points()
    try:
        for k in range(2):
            frame(core, 0.05 * (k + 1), 110 + k, None, wall)
        r1 = frame(core, 0.2, 210, (3.0, 0.0, 0.0), wall)
        r2 = frame(core, 0.2, 210, (3.0, 0.0, 0.0), wall)  # exact same source scan
        r3 = frame(core, 0.25, 211, (3.0, 0.0, 0.0), wall)
        r4 = frame(core, 0.30, 212, (3.0, 0.0, 0.0), wall)
        return [r['stats']['n_confirmed_cells'] for r in (r1, r2, r3, r4)]
    finally:
        core.close()


def run_pause():
    core = DynamicCloudCore()
    wall = wall_points()
    try:
        for k in range(2):
            frame(core, 0.05 * (k + 1), 120 + k, None, wall)
        seq = []
        first_conf = None
        last_conf = None
        for k in range(30):
            t = 0.2 + DT * k
            r = frame(core, t, 320 + k, (3.0, 0.0, 0.0), wall)
            nc = r['stats']['n_confirmed_cells']
            if nc and first_conf is None:
                first_conf = t
            if nc:
                last_conf = t
            seq.append((round(t, 3), int(nc), int(r['stats']['n_revoked']),
                        int(r['stats']['n_revoked_frame'])))
        return dict(first_conf=first_conf, last_conf=last_conf, last_t=round(seq[-1][0], 3),
                    final_confirmed=seq[-1][1], revoked=seq[-1][2],
                    revoked_frame=max(row[3] for row in seq), seq=seq)
    finally:
        core.close()


def run_schema_core():
    """Same-cell 3 distinct scans / min_span / duplicate source scan."""
    core = DynamicCloudCore()
    wall = wall_points()
    try:
        for k in range(2):
            frame(core, 0.05 * (k + 1), 130 + k, None, wall)
        a = frame(core, 0.2, 230, (3.0, 0.0, 0.0), wall)['stats']['n_confirmed_cells']
        b = frame(core, 0.2, 230, (3.0, 0.0, 0.0), wall)['stats']['n_confirmed_cells']
        c = frame(core, 0.25, 231, (3.0, 0.0, 0.0), wall)['stats']['n_confirmed_cells']
        d = frame(core, 0.30, 232, (3.0, 0.0, 0.0), wall)['stats']['n_confirmed_cells']
        return dict(two_distinct=[a, b, c], third=d)
    finally:
        core.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    confirm_rows = run_confirm()
    dup = run_duplicate()
    pause = run_pause()
    schema = run_schema_core()
    checks = {
        'static_no_false_positive': all(c == 0 and k == 0 for _, c, k in confirm_rows[:2]),
        'moving_cluster_confirmed': any(c > 0 for _, c, _ in confirm_rows[2:6]),
        'confirmation_first_frame_index': next((i for i, (_, c, _) in enumerate(confirm_rows) if c > 0), None),
        'after_leaving_confirmed_clears': all(c == 0 for _, c, _ in confirm_rows[6:]),
        'duplicate_source_does_not_hit': dup[1] == 0 and dup[2] == 0,
        'third_distinct_confirms': dup[3] > 0,
        'pause_revokes': pause['revoked'] > 0 and pause['final_confirmed'] == 0,
        'pause_first_confirm': pause['first_conf'],
        'pause_last_confirm': pause['last_conf'],
        'pause_last_t': pause['last_t'],
        'schema_two_distinct_no_confirm': schema['two_distinct'] == [0, 0, 0],
        'schema_third_confirms': schema['third'] > 0,
    }
    payload = dict(schema='tmr-d5-core-synthetic-v1',
                   confirm_rows=confirm_rows, duplicate_confirmed=dup,
                   pause=pause, schema_core=schema, checks=checks,
                   ok=all(v for k, v in checks.items()
                          if isinstance(v, bool) and k != 'ok'))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
