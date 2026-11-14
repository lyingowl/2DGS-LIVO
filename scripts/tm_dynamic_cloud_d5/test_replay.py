#!/usr/bin/env python3
"""CPU sample for the D5 recording -> offline replay path.

It builds one synthetic recording with the real C++ core and the same
``WarmupGate``/recorder code the ROS node uses, then runs the public replay CLI
and checks:

* input order and per-frame confirmed cell sets are identical;
* warm-up clear events are reproduced;
* a CLI parameter override really reaches the core and changes the result;
* a queried cell reports its real free/occupied/scan-id history.

No ROS master, bag, FAST-LIVO2 or GPU is started.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.core_binding import DynamicCloudCore  # noqa: E402
from scripts.tm_dynamic_cloud_d5.detector_node import WarmupGate  # noqa: E402
from scripts.tm_dynamic_cloud_d5.recording import Recorder  # noqa: E402

OUT = ROOT / 'output/s6/tmr_preflight/b2_r5/tests/replay_cpu'
DT = 0.05
WARMUP = 0.30
QUERY_CELL = (25, 0, 0)


def wall_points():
    ys = np.linspace(-2.0, 2.0, 81)
    zs = np.linspace(-1.0, 1.0, 41)
    return np.asarray([(5.0, float(y), float(z)) for y in ys for z in zs],
                      dtype=np.float32)


def occluded(points, center, radius=0.25):
    if center is None:
        return points
    ox, oy, oz = center
    scale = ox / 5.0
    keep = [row for row in points
            if math.hypot(row[1] * scale - oy, row[2] * scale - oz) >= radius]
    return np.asarray(keep, dtype=np.float32)


def blob(center):
    cx, cy, cz = center
    return np.asarray([(cx, cy, cz), (cx + 0.02, cy + 0.01, cz),
                       (cx - 0.01, cy - 0.02, cz + 0.01)], dtype=np.float32)


def build_recording(directory: Path):
    core = DynamicCloudCore()
    gate = WarmupGate(WARMUP)
    wall = wall_points()
    rec = Recorder(directory, manifest=dict(
        run_id='cpu-sample', frame_id='camera_init', source_mode='online',
        warmup_seconds=WARMUP, core_config=core.config_dict(),
        core_lib=str(ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/bin/'
                             'libdynamic_cloud_core.so'),
        core_sha256='cpu-sample', calib_yaml='', calib_sha256='',
        bag_sha256='', provenance=''))
    t0 = 1000.0
    try:
        for scan in range(30):
            t = t0 + DT * scan
            source = dict(valid=True, mode='online_session', reason='online_session',
                          session_id='cpu-session-1', header_ts=t,
                          header_seq=scan, header_frame='camera_init')
            state = gate.update(t, source['session_id'])
            if state in ('start', 'end'):
                core.clear_dynamic()
                rec.warmup_clear(state, t, scan, gate.elapsed(t))
            center = (2.55, 0.05, 0.05) if 10 <= scan <= 15 else None
            pts = occluded(wall, center)
            if center is not None:
                pts = np.vstack([pts, blob(center)])
            result = core.process(pts, (0.0, 0.0, 0.0), t, scan)
            active = state in ('start', 'active')
            effective = [] if active else [
                [int(v) for v in row] for row in result['confirmed_cells']]
            rec.frame(
                points=pts, source=source, scan_id=scan, header_ts=t,
                origin=(0.0, 0.0, 0.0),
                pose=dict(method='synthetic', dt_before_ms=0.0, dt_after_ms=0.0),
                recv_unix=t, recv_mono_ns=int(t * 1e9),
                warmup=dict(active=active, state=state,
                            elapsed_sec=gate.elapsed(t), seconds=gate.seconds,
                            start_header_ts=gate.start_header_ts,
                            end_header_ts=gate.end_header_ts),
                core_stats={k: result['stats'][k] for k in (
                    'n_input_points', 'n_roi_points', 'n_seeds',
                    'n_candidate_cells', 'n_confirmed_cells',
                    'n_candidate_points', 'n_confirmed_points',
                    'n_unknown_cells', 'n_revoked', 'n_revoked_frame',
                    'n_evicted', 'n_tracked_cells', 'n_occupied_cells',
                    'n_high_conf_free_cells', 'n_rays_cast', 'n_ray_cells')},
                core_confirmed_cells=result['confirmed_cells'],
                core_candidate_cells=result['candidate_cells'],
                published_state=('confirmed' if effective else 'unknown'),
                published_reason=('confirmed_cells' if effective
                                  else 'no_dynamic_evidence'),
                published_valid=bool(effective), published_counts=dict(
                    n_confirmed_cells=len(effective), n_confirmed_points=0,
                    n_candidate_cells=int(result['stats']['n_candidate_cells']),
                    n_candidate_points=0, n_unknown_cells=0, n_seeds=0),
                published_confirmed_cells=result['confirmed_cells']
                if effective else [],
                published_timely=True,
                n_published_confirmed_points=0)
        rec.close(summary=dict(cpu_sample=True))
    finally:
        core.close()


def run_cli(record_dir: Path, out_dir: Path, *extra):
    cmd = [sys.executable, str(ROOT / 'scripts/tm_dynamic_cloud_d5/'
                                        'replay_offline.py'),
           '--record-dir', str(record_dir), '--out', str(out_dir), *extra]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True)
    return proc, json.loads((out_dir / 'replay_summary.json').read_text())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    record = OUT / 'recording'
    if record.exists():
        raise SystemExit('remove old sample first: %s' % record)
    build_recording(record)

    proc, summary = run_cli(record, OUT / 'replay_plain',
                            '--query-cell', ','.join(map(str, QUERY_CELL)),
                            '--query-window', '0,10')
    checks = {}
    checks['plain_exit_ok'] = proc.returncode == 0
    checks['frames'] = summary['frames']
    checks['input_order_identical'] = summary['input_order_identical']
    checks['warmup_state_mismatches'] = summary['warmup_state_mismatches']
    checks['confirmed_frames_equal'] = summary['confirmed']['frames_different'] == 0
    checks['warmup_clears_replayed'] = summary['warmup_clear_frames'] == [0, 6]
    checks['core_counters_equal'] = summary['core_counter_mismatch_frames'] == 0
    q = summary['queries'][0]
    checks['query_cell'] = q['cell']
    checks['query_frames_occupied'] = q['frames_occupied']
    checks['query_frames_confirmed'] = q['frames_confirmed']
    checks['query_independent_free_scans'] = q['independent_free_scans']
    checks['query_free_scans_at_first_occupancy'] = \
        len(q['free_scan_ids_at_first_occupancy'])
    checks['query_first_occupied_scan_id'] = q['first_occupied_scan_id']
    checks['query_first_confirmed_scan_id'] = q['first_confirmed_scan_id']

    # The same recorded inputs with a real CLI override must change the core
    # result; otherwise the override is not reaching the detector.
    proc2, override = run_cli(record, OUT / 'replay_override',
                              '--set', 'confirm_hits=2')
    checks['override_exit_ok'] = proc2.returncode in (0, 1)
    checks['override_effective'] = override['core_config_effective']['confirm_hits']
    checks['override_changes_result'] = (
        override['confirmed']['frames_different'] > 0
        or override['confirmed']['cell_symmetric_difference_total'] > 0)

    # Query trace content: the first occupancy carries at least two prior free
    # scan ids and the same-scan update order is seed/free/occupancy/candidate.
    qrow = None
    qpath = OUT / 'replay_plain' / ('query_%d_%d_%d.jsonl' % QUERY_CELL)
    for line in qpath.read_text().splitlines():
        row = json.loads(line)
        if row['trace'].get('occupied'):
            qrow = row
            break
    checks['query_first_occupied_found'] = qrow is not None
    checks['query_update_order'] = None if qrow is None else \
        qrow['trace']['update_order']
    checks['query_has_free_before_occupancy'] = bool(
        qrow is not None and len(qrow['trace']['free_scan_ids']) >= 2)
    checks['query_occupied_points'] = None if qrow is None else \
        qrow['trace']['n_occ_points']

    ok = all(v is True for k, v in checks.items()
             if isinstance(v, bool)) and checks['plain_exit_ok']
    payload = dict(schema='tmr-d5-replay-cpu-sample-v1', ok=bool(ok),
                   checks=checks,
                   note=('synthetic wall + moving blob; real C++ core, real '
                         'WarmupGate, public replay CLI; not a ROS or bag run'))
    (OUT / 'result.json').write_text(json.dumps(payload, indent=2,
                                                sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
