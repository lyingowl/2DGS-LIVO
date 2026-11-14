#!/usr/bin/env python3
"""CPU-only replay of a D5 detector recording.

No ROS master, ROS message, FAST-LIVO2 process, camera or GPU is used.  The
same compiled C++ core and the same ``WarmupGate`` code as the online node are
run over the recorded inputs in their original processing order.

Examples
--------
Compare the whole recording and query one cell:

    python scripts/tm_dynamic_cloud_d5/replay_offline.py \\
        --record-dir output/s6/tmr_preflight/b2_r5/on/recording \\
        --out output/s6/tmr_preflight/b2_r5/replay \\
        --query-xyz 6.23 1.89 4.51 --query-window 0,15

Change a detector parameter for an offline experiment (production default is
untouched):

    python scripts/tm_dynamic_cloud_d5/replay_offline.py \\
        --record-dir <recording> --out <dir> --set confirm_hits=4

The query window is in seconds relative to the first recorded observation time
(``recv_unix``).  ``--query-cell`` takes integer 0.1 m voxel indices; the voxel
size is the effective replay voxel size, not a hard-coded value.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.tm_dynamic_cloud_d5.core_binding import (  # noqa: E402
    DEFAULT_CONFIG, DynamicCloudCore)
from scripts.tm_dynamic_cloud_d5.detector_node import WarmupGate  # noqa: E402
from scripts.tm_dynamic_cloud_d5.recording import RecordingReader  # noqa: E402

REPLAY_SCHEMA = 'tmr-d5-offline-replay-v1'


def write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True,
                               default=lambda o: o.tolist()
                               if isinstance(o, np.ndarray) else o.item()) + '\n')


def cell_key(row):
    return tuple(int(v) for v in row)


def parse_overrides(items):
    out = {}
    for item in items or []:
        if '=' not in item:
            raise SystemExit('--set expects key=value, got %r' % item)
        key, value = item.split('=', 1)
        key = key.strip()
        if key not in DEFAULT_CONFIG:
            raise SystemExit('unknown core parameter %r (allowed: %s)'
                             % (key, ', '.join(sorted(DEFAULT_CONFIG))))
        default = DEFAULT_CONFIG[key]
        try:
            out[key] = int(value) if isinstance(default, int) else float(value)
        except ValueError:
            raise SystemExit('bad value for %s: %r' % (key, value))
    return out


def parse_cell(text):
    parts = [p.strip() for p in text.split(',')]
    if len(parts) != 3:
        raise SystemExit('--query-cell expects ix,iy,iz, got %r' % text)
    return tuple(int(float(p)) for p in parts)


def parse_xyz(text):
    parts = [p.strip() for p in text.split(',')]
    if len(parts) != 3:
        raise SystemExit('--query-xyz expects x,y,z, got %r' % text)
    return tuple(float(p) for p in parts)


def update_order(trace):
    """Describe same-scan update order from the real core event counters."""
    out = []
    if trace.get('seed'):
        out.append('seed')
    if trace.get('n_free_rays'):
        out.append('free_rays:%d(first_ray=%d)' %
                   (trace['n_free_rays'], trace['first_free_ray_index']))
    if trace.get('n_occ_points'):
        out.append('occupancy:%d(first_point=%d)' %
                   (trace['n_occ_points'], trace['first_occ_point_index']))
    if trace.get('candidate'):
        out.append('candidate')
    if trace.get('hit_n_after') != trace.get('hit_n_before'):
        out.append('hit:%d->%d' % (trace['hit_n_before'], trace['hit_n_after']))
    if trace.get('confirmed_before') == 0 and trace.get('confirmed_after'):
        out.append('confirmed')
    if trace.get('confirmed_before') and not trace.get('confirmed_after'):
        out.append('revoked')
    if not out and not trace.get('present'):
        out.append('absent')
    return out


def clean_trace(trace):
    if trace is None:
        return None
    row = dict(trace)
    row['free_scan_ids'] = [int(v) for v in trace['free_scan_ids'] if int(v) >= 0]
    row['free_ts'] = [float(v) for v, sid in
                      zip(trace['free_ts'], trace['free_scan_ids'])
                      if int(sid) >= 0]
    row['hit_scan_ids'] = [int(v) for v in trace['hit_scan_ids'] if int(v) >= 0]
    row['hit_ts'] = [float(v) for v, sid in
                     zip(trace['hit_ts'], trace['hit_scan_ids'])
                     if int(sid) >= 0]
    row['occupied'] = bool(trace.get('occupied_this_scan'))
    row['update_order'] = update_order(trace)
    return row


def core_view(stats):
    keep = ('n_input_points', 'n_roi_points', 'n_seeds', 'n_candidate_cells',
            'n_confirmed_cells', 'n_candidate_points', 'n_confirmed_points',
            'n_unknown_cells', 'n_revoked', 'n_revoked_frame', 'n_evicted',
            'n_tracked_cells', 'n_occupied_cells', 'n_high_conf_free_cells',
            'n_rays_cast', 'n_ray_cells', 'n_truncated_conf_pts',
            'n_truncated_cand_pts', 'n_truncated_conf_cells',
            'n_truncated_cand_cells')
    return {k: stats.get(k) for k in keep}


def run_pass(reader, core_lib, cfg, warmup_seconds, query_cells=None,
             query_window=None):
    """One deterministic replay.  ``query_cells`` are traced during this pass."""
    core = DynamicCloudCore(lib_path=core_lib, **cfg)
    gate = WarmupGate(warmup_seconds)
    if query_cells:
        core.set_trace_cell(*query_cells[0])
    base_unix = float(reader.frames[0]['recv_unix']) if reader.frames else 0.0
    traces = {key: [] for key in (query_cells or [])}
    rows = []
    try:
        for expected, frame in enumerate(reader.frames):
            if int(frame.get('index', expected)) != expected:
                raise RuntimeError('non-sequential frame index at %d' % expected)
            points = reader.points(frame)
            if points.shape[0] != int(frame['points']['count']):
                raise RuntimeError('point count mismatch at frame %d' % expected)
            source = frame.get('source') or {}
            state = gate.update(frame['header_ts'], frame.get('session_id'))
            clears = False
            if state in ('start', 'end'):
                core.clear_dynamic()
                clears = True
            warmup_active = state in ('start', 'active')
            result = core.process(points, frame['origin'],
                                  frame['recv_unix'], frame['scan_id'])
            replay_cells = set() if warmup_active else {
                cell_key(c) for c in result['confirmed_cells']}
            online_cells = {cell_key(c)
                            for c in frame.get('effective_confirmed_cells') or []}
            published_cells = {cell_key(c)
                               for c in (frame.get('published') or {}).get(
                                   'confirmed_cells') or []}
            row = dict(
                index=expected, scan_id=int(frame['scan_id']),
                header_ts=float(frame['header_ts']),
                recv_unix=float(frame['recv_unix']),
                rel_s=float(frame['recv_unix']) - base_unix,
                warmup_state=state,
                recorded_warmup_state=(frame.get('warmup') or {}).get('state'),
                clear=bool(clears),
                n_points=int(points.shape[0]),
                n_confirmed_cells=int(len(replay_cells)),
                online_confirmed_cells=int(len(online_cells)),
                published_confirmed_cells=int(len(published_cells)),
                only_online=len(online_cells - replay_cells),
                only_replay=len(replay_cells - online_cells),
                same_core=bool(online_cells == replay_cells),
                same_published=bool(published_cells == replay_cells),
                published_state=(frame.get('published') or {}).get('state'),
                published_reason=(frame.get('published') or {}).get('reason'),
                published_valid=(frame.get('published') or {}).get('valid'),
                published_timely=(frame.get('published') or {}).get('timely'),
                core=core_view(result['stats']),
                online_core=(frame.get('core') or {}),
            )
            # Config/parameter-independent core counters must also match.
            mismatched_counts = sorted(
                k for k, v in row['core'].items()
                if row['online_core'].get(k) is not None
                and int(row['online_core'][k]) != int(v))
            row['count_mismatches'] = mismatched_counts
            rows.append(row)
            for key in traces:
                if key != query_cells[0]:
                    continue
                in_window = True
                if query_window is not None:
                    in_window = (query_window[0] - 1e-9 <= row['rel_s']
                                 <= query_window[1] + 1e-9)
                if not in_window:
                    continue
                trace = clean_trace(core.trace_cell())
                if trace is None:
                    continue
                traces[key].append(dict(
                    index=expected, scan_id=row['scan_id'],
                    header_ts=row['header_ts'], recv_unix=row['recv_unix'],
                    rel_s=row['rel_s'], warmup_state=state,
                    cell=list(key), trace=trace))
        effective = core.config_dict()
    finally:
        core.close()
    return rows, traces, effective


def summarize_query(key, frames, voxel_size, query_window, base_unix):
    present = [f for f in frames if f['trace'].get('present')]
    occupied = [f for f in frames if f['trace'].get('occupied')]
    seeded = [f for f in frames if f['trace'].get('seed')]
    cand = [f for f in frames if f['trace'].get('candidate')]
    confirmed = [f for f in frames if f['trace'].get('confirmed_after')]
    free_scans = sorted({sid for f in frames
                         for sid in f['trace'].get('free_scan_ids', [])})
    hit_scans = sorted({sid for f in frames
                        for sid in f['trace'].get('hit_scan_ids', [])})
    occ_scans = sorted({f['scan_id'] for f in occupied})
    first_occ = occupied[0] if occupied else None
    first_conf = confirmed[0] if confirmed else None
    return dict(
        cell=[int(v) for v in key],
        cell_center=[(float(v) + 0.5) * float(voxel_size) for v in key],
        voxel_size=float(voxel_size),
        window_rel_s=list(query_window) if query_window else None,
        window_base_unix=base_unix,
        frames_in_window=len(frames),
        frames_present=len(present),
        frames_occupied=len(occupied),
        frames_seed=len(seeded),
        frames_candidate=len(cand),
        frames_confirmed=len(confirmed),
        first_occupied_rel_s=None if first_occ is None else first_occ['rel_s'],
        first_occupied_scan_id=None if first_occ is None else first_occ['scan_id'],
        first_confirmed_rel_s=None if first_conf is None else first_conf['rel_s'],
        first_confirmed_scan_id=None if first_conf is None else first_conf['scan_id'],
        free_scan_ids=free_scans,
        occupancy_scan_ids=occ_scans,
        hit_scan_ids=hit_scans,
        independent_free_scans=len(free_scans),
        independent_occupancy_scans=len(occ_scans),
        independent_hit_scans=len(hit_scans),
        free_scan_ids_at_first_occupancy=(
            [] if first_occ is None
            else first_occ['trace'].get('free_scan_ids', [])),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--record-dir', required=True)
    ap.add_argument('--out', default=None,
                    help='output directory (default: <record>/replay)')
    ap.add_argument('--core-lib', default=None)
    ap.add_argument('--set', dest='overrides', action='append', default=[],
                    metavar='KEY=VALUE')
    ap.add_argument('--warmup-sec', type=float, default=None)
    ap.add_argument('--query-cell', action='append', default=[],
                    metavar='IX,IY,IZ')
    ap.add_argument('--query-xyz', action='append', default=[],
                    metavar='X,Y,Z')
    ap.add_argument('--query-window', default=None,
                    metavar='START,END',
                    help='seconds relative to the first recorded recv_unix')
    ap.add_argument('--no-frame-csv', action='store_true')
    args = ap.parse_args()

    reader = RecordingReader(args.record_dir)
    manifest = reader.manifest
    if not reader.frames:
        raise SystemExit('recording has no frames: %s' % args.record_dir)
    if manifest.get('complete') is False:
        raise SystemExit('recording is not marked complete: %s' % args.record_dir)
    out = Path(args.out) if args.out else reader.directory / 'replay'
    out.mkdir(parents=True, exist_ok=True)

    cfg = dict(DEFAULT_CONFIG)
    cfg.update(manifest.get('core_config') or {})
    cfg.update(parse_overrides(args.overrides))
    warmup_seconds = (float(manifest.get('warmup_seconds', 6.0))
                      if args.warmup_sec is None else float(args.warmup_sec))
    core_lib = Path(args.core_lib or manifest.get('core_lib') or
                    (ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/bin/'
                            'libdynamic_cloud_core.so'))
    if not core_lib.is_file():
        raise SystemExit('core library not found: %s' % core_lib)
    base_unix = float(reader.frames[0]['recv_unix'])

    query_window = None
    if args.query_window:
        parts = [p.strip() for p in args.query_window.split(',')]
        if len(parts) != 2:
            raise SystemExit('--query-window expects START,END')
        query_window = (float(parts[0]), float(parts[1]))

    query_cells = [parse_cell(t) for t in args.query_cell]
    query_cells += [tuple(int(math.floor(v / float(cfg['voxel_size'])))
                          for v in parse_xyz(t)) for t in args.query_xyz]
    # de-duplicate while preserving order
    query_cells = list(dict.fromkeys(query_cells))

    rows, traces, effective = run_pass(
        reader, core_lib, cfg, warmup_seconds,
        query_cells=query_cells[:1], query_window=query_window)

    mismatches = [r for r in rows if not r['same_core']]
    count_mismatches = [r for r in rows if r['count_mismatches']]
    published_mismatches = [r for r in rows if not r['same_published']]
    warmup_mismatches = [r for r in rows
                         if r['warmup_state'] != r['recorded_warmup_state']]
    order_ok = all(r['index'] == i for i, r in enumerate(rows))
    scan_ids = [r['scan_id'] for r in rows]
    header_ts = [r['header_ts'] for r in rows]
    obs_time = [r['recv_unix'] for r in rows]
    summary = dict(
        schema=REPLAY_SCHEMA,
        record_dir=str(reader.directory),
        out_dir=str(out),
        run_id=manifest.get('run_id'),
        frames=len(rows),
        points_total=sum(r['n_points'] for r in rows),
        points_total_manifest=manifest.get('points_total'),
        input_order_identical=bool(order_ok and scan_ids == [
            int(f['scan_id']) for f in reader.frames]),
        scan_ids_unique=bool(len(set(scan_ids)) == len(scan_ids)),
        header_ts_monotonic_non_decreasing=bool(
            all(b >= a - 1e-9 for a, b in zip(header_ts, header_ts[1:]))),
        obs_time_monotonic_increasing=bool(
            all(b > a for a, b in zip(obs_time, obs_time[1:]))),
        warmup_seconds=warmup_seconds,
        warmup_states=[r['warmup_state'] for r in rows][:20],
        warmup_clear_frames=[r['index'] for r in rows if r['clear']],
        warmup_state_mismatches=len(warmup_mismatches),
        core_config_requested=cfg,
        core_config_effective=effective,
        config_overrides=parse_overrides(args.overrides),
        core_lib=str(core_lib),
        core_lib_manifest=str(manifest.get('core_lib')),
        core_sha256_manifest=manifest.get('core_sha256'),
        confirmed=dict(
            frames_with_cells_online=sum(
                1 for r in rows if r['online_confirmed_cells'] > 0),
            frames_with_cells_replay=sum(
                1 for r in rows if r['n_confirmed_cells'] > 0),
            frames_equal=len(rows) - len(mismatches),
            frames_different=len(mismatches),
            cell_symmetric_difference_total=sum(
                r['only_online'] + r['only_replay'] for r in rows),
            first_mismatch=None if not mismatches else dict(
                index=mismatches[0]['index'],
                header_ts=mismatches[0]['header_ts'],
                rel_s=mismatches[0]['rel_s'],
                online=mismatches[0]['online_confirmed_cells'],
                replay=mismatches[0]['n_confirmed_cells'],
                only_online=mismatches[0]['only_online'],
                only_replay=mismatches[0]['only_replay']),
            mismatches=[dict(index=r['index'], header_ts=r['header_ts'],
                             rel_s=r['rel_s'],
                             online=r['online_confirmed_cells'],
                             replay=r['n_confirmed_cells'],
                             only_online=r['only_online'],
                             only_replay=r['only_replay'])
                        for r in mismatches[:50]],
        ),
        core_counter_mismatch_frames=len(count_mismatches),
        core_counter_mismatches=[dict(index=r['index'],
                                      keys=r['count_mismatches'])
                                 for r in count_mismatches[:50]],
        published_vs_replay=dict(
            frames_different=len(published_mismatches),
            reasons={},
            first=[dict(index=r['index'], rel_s=r['rel_s'],
                        state=r['published_state'],
                        reason=r['published_reason'],
                        timed_out=not r['published_timely'],
                        published=r['published_confirmed_cells'],
                        replay=r['n_confirmed_cells'])
                   for r in published_mismatches[:20]],
        ),
        queries=[],
    )
    for row in published_mismatches:
        key = '%s/%s' % (row['published_state'], row['published_reason'])
        summary['published_vs_replay']['reasons'][key] = (
            summary['published_vs_replay']['reasons'].get(key, 0) + 1)

    if not args.no_frame_csv:
        with open(out / 'frame_diff.csv', 'w', newline='') as stream:
            fields = ('index', 'scan_id', 'header_ts', 'recv_unix', 'rel_s',
                      'warmup_state', 'recorded_warmup_state', 'clear',
                      'n_points', 'online_confirmed_cells',
                      'n_confirmed_cells', 'published_confirmed_cells',
                      'only_online', 'only_replay', 'same_core',
                      'same_published', 'published_state', 'published_reason',
                      'published_valid', 'published_timely',
                      'count_mismatches')
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: (';'.join(row[k]) if k == 'count_mismatches'
                                    else row[k]) for k in fields})

    # Query cells are traced in one deterministic pass each.  The core, the
    # input order and the warm-up events are identical to the pass above.
    for key in query_cells:
        qrows, qtraces, _eff = run_pass(
            reader, core_lib, cfg, warmup_seconds,
            query_cells=[key], query_window=query_window)
        frames = qtraces[key]
        result = summarize_query(key, frames, effective['voxel_size'],
                                 query_window, base_unix)
        with open(out / ('query_%d_%d_%d.jsonl'
                         % tuple(int(v) for v in key)), 'w') as stream:
            for row in frames:
                stream.write(json.dumps(row, sort_keys=True) + '\n')
        summary['queries'].append(result)
        _ = qrows

    write_json(out / 'replay_summary.json', summary)
    print(json.dumps({k: summary[k] for k in (
        'frames', 'points_total', 'input_order_identical',
        'warmup_seconds', 'warmup_clear_frames', 'warmup_state_mismatches',
        'core_config_effective', 'confirmed', 'core_counter_mismatch_frames',
        'published_vs_replay', 'queries')}, indent=2))
    reader.close()
    return 0 if (summary['confirmed']['frames_different'] == 0 and
                 summary['input_order_identical'] and
                 summary['warmup_state_mismatches'] == 0) else 1


if __name__ == '__main__':
    raise SystemExit(main())
