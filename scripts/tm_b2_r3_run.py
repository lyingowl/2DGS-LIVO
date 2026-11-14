#!/usr/bin/env python3
"""B2-R3: one 6 s Dynamic01 ON run of the warm-up-protected D5.

This is deliberately a single-arm wrapper around the B1 launcher.  It does not
loop over OFF/ON, does not retry, and refuses any duration other than 6 s.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import tm_fast_livo_cleanup_b1_run as b1  # noqa: E402

OUT = ROOT / 'output/s6/tmr_preflight/b2_r3'
B1_ROOT = ROOT / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
DURATION = 6.0
BAG_ORIGIN_STAMP = 1732437229.399620  # rosbag get_start_time() for Dynamic01.bag
ARM = {'on': {'apply': 'true', 'port': 11561, 'run_id': 'b2r3-on1'}}
D5_FILES = [
    ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py',
    ROOT / 'scripts/tm_dynamic_cloud_d5/core_binding.py',
    ROOT / 'scripts/tm_dynamic_cloud_d5/dynamic_cloud_core.cpp',
    ROOT / 'scripts/tm_dynamic_cloud_d5/dynamic_cloud_core.h',
]


def configure() -> None:
    b1.OUT_ROOT = OUT
    b1.ROI = B1_ROOT / 'prepare/rois.json'
    b1.ARM = ARM
    b1.CODE_FILES = list(dict.fromkeys(list(b1.CODE_FILES) + D5_FILES + [Path(__file__)]))


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def relative(ts, start):
    return None if ts is None else float(ts) - float(start)


def summarize(run_dir: Path, result: dict) -> dict:
    window = json.loads((run_dir / 'run_window.json').read_text())
    bag_start = float(window['bag_start_unix'])
    node = json.loads((run_dir / 'node_summary.json').read_text())
    census = json.loads((run_dir / 'census.json').read_text())
    frames = []
    for line in (run_dir / 'node_frames.jsonl').read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get('kind') == 'frame':
            frames.append(row)
    cleanup = []
    for line in (run_dir / 'dyn_cleanup.jsonl').read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get('event') == 'status_executed':
            cleanup.append(row)
    confirmed = [f for f in frames if f.get('state') == 'confirmed']
    confirmed_cells = set()
    for f in confirmed:
        for c in (f.get('confirmed_points') or []):
            confirmed_cells.add(tuple(round(float(v), 3) for v in c))
    main_removed = sum(int(c.get('lio_points_removed', 0))
                       - int(c.get('lio_ancestor_copy_points_removed', 0))
                       for c in cleanup)
    ancestor_removed = sum(int(c.get('lio_ancestor_copy_points_removed', 0))
                           for c in cleanup)
    first = frames[0] if frames else {}
    last = frames[-1] if frames else {}
    warm = node.get('warmup') or {}
    census_started = float(census.get('started_lidar_stamp') or 0.0)
    census_last = float(census.get('last_source_stamp') or 0.0)
    return dict(
        schema='tmr-b2-r3-summary-v1',
        run_ok=bool(result.get('ok')),
        reason=result.get('reason'),
        duration_sec=window.get('duration_sec'),
        bag_start_unix=bag_start,
        session_id=(node.get('session') or {}).get('active', {}).get('session_id'),
        counters=node.get('counters'),
        warmup=warm,
        observation_time_field='cloud header_ts (ROS publication wall clock at 1x)',
        first_publication_header_ts=first.get('header_ts'),
        last_publication_header_ts=last.get('header_ts'),
        first_publication_header_rel_playback_s=relative(first.get('header_ts'), bag_start),
        last_publication_header_rel_playback_s=relative(last.get('header_ts'), bag_start),
        bag_source_watermarks=dict(
            bag_origin_stamp=BAG_ORIGIN_STAMP,
            census_started_lidar_stamp=census_started,
            census_last_source_stamp=census_last,
            census_started_rel_origin_s=census_started - BAG_ORIGIN_STAMP,
            census_last_rel_origin_s=census_last - BAG_ORIGIN_STAMP,
        ),
        processed_frames=len(frames),
        valid_input_frames=int((node.get('counters') or {}).get('processed', 0)),
        free_frames=sum(1 for f in frames
                        if int((f.get('core') or {}).get('n_ray_cells') or 0) > 0),
        ray_cells_total=sum(int((f.get('core') or {}).get('n_ray_cells') or 0)
                            for f in frames),
        confirmed_messages=len(confirmed),
        confirmed_cells_union=len(confirmed_cells),
        confirmed_cell_frames=sum(int((f.get('counts') or {}).get('n_confirmed_cells') or 0)
                                  for f in frames),
        warmup_frames=sum(1 for f in frames if (f.get('warmup') or {}).get('active')),
        cleanup_executed_events=len(cleanup),
        cleanup_executed_cells=sum(int(c.get('executed_cells') or 0) for c in cleanup),
        lio_points_removed_total=sum(int(c.get('lio_points_removed') or 0) for c in cleanup),
        lio_ancestor_copy_points_removed=ancestor_removed,
        main_support_points_removed=main_removed,
        vio_points_removed=sum(int(c.get('vio_points_removed') or 0) for c in cleanup),
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--duration', type=float, default=DURATION)
    ap.add_argument('--exit-timeout', type=float, default=30.0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if abs(args.duration - DURATION) > 1e-9:
        raise SystemExit('B2-R3 is a fixed single %.1f s ON run' % DURATION)
    configure()
    OUT.mkdir(parents=True, exist_ok=True)
    commands = b1.build_commands('on', args.duration)
    isolation = {
        'schema': 'tmr-b2-r3-root-isolation-v1',
        'output_root': str(OUT),
        'run_dir': commands['run_dir'],
        'under_root': str(Path(commands['run_dir']).resolve()).startswith(
            str(OUT.resolve()) + '/'),
        'arms': ['on'],
        'duration_sec': args.duration,
    }
    write_json(OUT / 'prepare/root_isolation.json', isolation)
    write_json(OUT / 'prepare/commands_on.json', commands)
    if args.dry_run:
        write_json(OUT / 'prepare/dry_run.json', {
            'schema': 'tmr-b2-r3-dry-run-v1', 'ok': True,
            'actual_argv': sys.argv, 'duration_sec': args.duration,
            'sequence': ['on'], 'note': 'commands only; no ROS/rosbag started'})
        print(json.dumps(isolation, indent=2))
        return
    write_json(OUT / 'manifest.json', {
        'schema': 'tmr-b2-r3-manifest-v1', 'actual_argv': sys.argv,
        'sequence': ['on'], 'duration_sec': args.duration,
        'bag': str(b1.BAG), 'output_root': str(OUT), 'started_unix': time.time()})
    result = b1.execute('on', args.duration, args.exit_timeout)
    write_json(OUT / 'runs.json', {
        'schema': 'tmr-b2-r3-runs-v1',
        'status': 'complete' if result.get('ok') else 'stopped_on_failure',
        'sequence': ['on'], 'results': [result], 'ended_unix': time.time()})
    try:
        summary = summarize(OUT / 'on', result)
    except Exception as exc:
        summary = dict(schema='tmr-b2-r3-summary-v1', run_ok=False,
                       reason='summary parse failed: %s' % exc)
    write_json(OUT / 'summary.json', summary)
    print(json.dumps({k: summary.get(k) for k in (
        'run_ok', 'reason', 'first_publication_header_rel_playback_s',
        'last_publication_header_rel_playback_s', 'bag_source_watermarks',
        'processed_frames', 'confirmed_messages', 'confirmed_cells_union',
        'main_support_points_removed', 'ray_cells_total')}, indent=2))
    raise SystemExit(0 if result.get('ok') else 1)


if __name__ == '__main__':
    main()
