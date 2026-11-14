#!/usr/bin/env python3
"""B2-R4: one 15 s Dynamic01 ON run across the warm-up boundary.

This is a fixed single-arm wrapper around the B1 launcher.  It refuses any
duration other than 15 s, writes only under b2_r4/, and never retries.  The
D5 detector, WARMUP_SEC=6.0, voting and cleanup policy are unchanged.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import tm_fast_livo_cleanup_b1_run as b1  # noqa: E402

OUT = ROOT / 'output/s6/tmr_preflight/b2_r4'
B1_ROOT = ROOT / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
FASTLIVO = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2')
DURATION = 15.0
BAG_ORIGIN_STAMP = 1732437229.399620  # rosbag get_start_time() for Dynamic01.bag
ARM = {'on': {'apply': 'true', 'port': 11561, 'run_id': 'b2r4-on1'}}
D5_FILES = [
    ROOT / 'scripts/tm_dynamic_cloud_d5/detector_node.py',
    ROOT / 'scripts/tm_dynamic_cloud_d5/core_binding.py',
    ROOT / 'scripts/tm_dynamic_cloud_d5/dynamic_cloud_core.cpp',
    ROOT / 'scripts/tm_dynamic_cloud_d5/dynamic_cloud_core.h',
]
NATIVE_FILES = [
    FASTLIVO / 'include/dyn_cleanup_core.h',
    FASTLIVO / 'include/dyn_cleanup.h',
    FASTLIVO / 'src/dyn_cleanup_core.cpp',
    FASTLIVO / 'src/dyn_cleanup.cpp',
]
SEGMENT_ORDER = ('protected', 'exit_to_person', 'person',
                 'departure_transition', 'departure')


def configure() -> None:
    b1.OUT_ROOT = OUT
    b1.ROI = B1_ROOT / 'prepare/rois.json'
    b1.ARM = ARM
    b1.CODE_FILES = list(dict.fromkeys(
        list(b1.CODE_FILES) + D5_FILES + NATIVE_FILES + [Path(__file__)]))


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def jsonl(path: Path):
    if not path.is_file():
        return
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def source_map(run_dir: Path):
    """header_seq -> bag/source stamp from the read-only native log."""
    mapping = {}
    duplicates = 0
    for row in jsonl(run_dir / 'dyn_cleanup.jsonl'):
        if row.get('event') != 'cloud_published':
            continue
        seq = int(row.get('header_seq', -1))
        stamp = row.get('source_stamp')
        if stamp is None or float(stamp) <= 0.0:
            continue
        if seq in mapping:
            duplicates += 1
            continue
        mapping[seq] = float(stamp)
    return mapping, duplicates


def segment_of(rel, warmup_end_rel, warmup_active=False):
    if warmup_active:
        return 'protected'
    if rel is None:
        return 'unmapped'
    if warmup_end_rel is None:
        warmup_end_rel = 6.0
    if rel < float(warmup_end_rel) - 1e-9:
        return 'protected'
    if rel < 7.0:
        return 'exit_to_person'
    if rel < 12.0:
        return 'person'
    if rel < 13.0:
        return 'departure_transition'
    return 'departure'


def summarize(run_dir: Path, result: dict) -> dict:
    window = json.loads((run_dir / 'run_window.json').read_text())
    bag_start = float(window['bag_start_unix'])
    node = json.loads((run_dir / 'node_summary.json').read_text())
    census = json.loads((run_dir / 'census.json').read_text())
    mapping, duplicate_mappings = source_map(run_dir)

    frames = [r for r in jsonl(run_dir / 'node_frames.jsonl')
              if r.get('kind') == 'frame']
    for row in frames:
        seq = int((row.get('source') or {}).get('header_seq', -1))
        stamp = mapping.get(seq)
        row['_source_stamp'] = stamp
        row['_source_rel'] = None if stamp is None else stamp - BAG_ORIGIN_STAMP
        row['_warmup_state'] = (row.get('warmup') or {}).get('state')
        row['_warmup_active'] = bool((row.get('warmup') or {}).get('active'))
    warmup_end_rel = next((r['_source_rel'] for r in frames
                           if r['_warmup_state'] == 'end'), None)
    if warmup_end_rel is None:
        active = [r['_source_rel'] for r in frames
                  if r['_warmup_active'] and r['_source_rel'] is not None]
        warmup_end_rel = max(active) if active else None
    for row in frames:
        row['_segment'] = segment_of(row['_source_rel'], warmup_end_rel,
                                     row['_warmup_active'])

    confirmed = [r for r in frames if r.get('state') == 'confirmed']
    confirmed_cells = set()
    for row in confirmed:
        for c in (row.get('confirmed_points') or []):
            confirmed_cells.add(tuple(int(math.floor(float(v) / 0.1)) for v in c))
    first_confirmed = None
    for row in confirmed:
        pts = row.get('confirmed_points') or []
        if pts and (not row['_warmup_active'] or row['_warmup_state'] == 'end'):
            first_confirmed = dict(
                header_seq=(row.get('source') or {}).get('header_seq'),
                header_ts=row.get('header_ts'),
                source_stamp=row['_source_stamp'],
                source_rel_s=row['_source_rel'],
                segment=row['_segment'],
                warmup_state=row['_warmup_state'],
                publish_unix=row.get('publish_unix'),
                n_confirmed_cells=len(pts),
                n_candidate_cells=int((row.get('counts') or {}).get('n_candidate_cells') or 0),
                confirmed_points=pts[:200],
            )
            break

    executed = []
    for row in jsonl(run_dir / 'dyn_cleanup.jsonl'):
        if row.get('event') != 'status_executed':
            continue
        seq = int(row.get('header_seq', -1))
        stamp = mapping.get(seq)
        if stamp is None and row.get('last_source_stamp') is not None:
            stamp = float(row['last_source_stamp'])
        rel = None if stamp is None else float(stamp) - BAG_ORIGIN_STAMP
        executed.append(dict(
            header_seq=seq,
            header_ts=row.get('header_ts'),
            source_stamp=stamp,
            source_rel_s=rel,
            segment=segment_of(rel, warmup_end_rel),
            requested_cells=int(row.get('requested_cells') or 0),
            executed_cells=int(row.get('executed_cells') or 0),
            lio_points_removed=int(row.get('lio_points_removed') or 0),
            ancestor_removed=int(row.get('lio_ancestor_copy_points_removed') or 0),
            main_removed=int(row.get('removed_main_points')
                             if row.get('removed_main_points') is not None
                             else (int(row.get('lio_points_removed') or 0)
                                   - int(row.get('lio_ancestor_copy_points_removed') or 0))),
            audit_records=int(row.get('removed_audit_records') or 0),
            audit_complete=bool(row.get('removed_audit_complete', False)),
            vio_points_removed=int(row.get('vio_points_removed') or 0),
        ))

    def empty_segment():
        return dict(frames=0, lio_frames=0, warmup_active_frames=0,
                    confirmed_messages=0, confirmed_cells=0,
                    cleanup_events=0, main_points_removed=0,
                    ancestor_points_removed=0, vio_points_removed=0)

    segments = {name: empty_segment() for name in SEGMENT_ORDER}
    segments['unmapped'] = empty_segment()
    for row in frames:
        s = segments[row['_segment']]
        s['frames'] += 1
        if int((row.get('core') or {}).get('n_ray_cells') or 0) > 0:
            s['lio_frames'] += 1
        if row['_warmup_active']:
            s['warmup_active_frames'] += 1
        if row.get('state') == 'confirmed':
            s['confirmed_messages'] += 1
            s['confirmed_cells'] += int((row.get('counts') or {}).get('n_confirmed_cells') or 0)
    for row in executed:
        s = segments[row['segment']]
        s['cleanup_events'] += 1
        s['main_points_removed'] += row['main_removed']
        s['ancestor_points_removed'] += row['ancestor_removed']
        s['vio_points_removed'] += row['vio_points_removed']

    warm = node.get('warmup') or {}
    start_frame = next((r for r in frames if r['_warmup_state'] == 'start'), None)
    end_frame = next((r for r in frames if r['_warmup_state'] == 'end'), None)
    first = frames[0] if frames else {}
    last = frames[-1] if frames else {}
    census_started = float(census.get('started_lidar_stamp') or 0.0)
    census_last = float(census.get('last_source_stamp') or 0.0)
    post = [r for r in frames if not r['_warmup_active']]

    return dict(
        schema='tmr-b2-r4-summary-v1',
        run_ok=bool(result.get('ok')),
        reason=result.get('reason'),
        duration_sec=window.get('duration_sec'),
        bag_start_unix=bag_start,
        bag_origin_stamp=BAG_ORIGIN_STAMP,
        session_id=(node.get('session') or {}).get('active', {}).get('session_id'),
        counters=node.get('counters'),
        warmup=dict(
            seconds=warm.get('seconds'),
            session_id=warm.get('session_id'),
            start_header_ts=warm.get('start_header_ts'),
            end_header_ts=warm.get('end_header_ts'),
            clears=warm.get('clears'),
            active_at_exit=warm.get('active'),
            observed_frames=warm.get('observed_frames'),
            suppressed_frames=warm.get('suppressed_frames'),
            free_frames=warm.get('free_frames'),
            start_source_rel_s=(None if start_frame is None
                                else start_frame['_source_rel']),
            end_source_rel_s=(None if end_frame is None
                              else end_frame['_source_rel']),
            end_frame_header_ts=(None if end_frame is None
                                 else end_frame.get('header_ts')),
            start_frame_header_ts=(None if start_frame is None
                                   else start_frame.get('header_ts')),
            same_session_one_start=(start_frame is not None and
                                    sum(1 for r in frames
                                        if r['_warmup_state'] == 'start') == 1),
            same_session_one_end=(end_frame is not None and
                                  sum(1 for r in frames
                                      if r['_warmup_state'] == 'end') == 1),
        ),
        observation_time_field=(
            'bag source stamp from native cloud_published.source_stamp, '
            'mapped by cloud header_seq; publication header is wall clock'),
        warmup_end_source_rel_s=warmup_end_rel,
        source_seq_mapping=dict(
            mapped_header_seqs=len(mapping), duplicates=duplicate_mappings,
            unmapped_frames=sum(1 for r in frames if r['_source_stamp'] is None),
        ),
        first_publication_header_ts=first.get('header_ts'),
        last_publication_header_ts=last.get('header_ts'),
        first_publication_header_rel_playback_s=(
            None if first.get('header_ts') is None
            else float(first['header_ts']) - bag_start),
        last_publication_header_rel_playback_s=(
            None if last.get('header_ts') is None
            else float(last['header_ts']) - bag_start),
        first_frame_source_rel_s=first.get('_source_rel'),
        last_frame_source_rel_s=last.get('_source_rel'),
        bag_source_watermarks=dict(
            census_started_lidar_stamp=census_started,
            census_last_source_stamp=census_last,
            census_started_rel_origin_s=census_started - BAG_ORIGIN_STAMP,
            census_last_rel_origin_s=census_last - BAG_ORIGIN_STAMP,
        ),
        processed_frames=len(frames),
        valid_input_frames=int((node.get('counters') or {}).get('processed', 0)),
        post_warmup_valid_frames=len(post),
        post_warmup_lio_frames=sum(
            1 for r in post if int((r.get('core') or {}).get('n_ray_cells') or 0) > 0),
        free_frames=sum(1 for r in frames
                        if int((r.get('core') or {}).get('n_ray_cells') or 0) > 0),
        ray_cells_total=sum(int((r.get('core') or {}).get('n_ray_cells') or 0)
                            for r in frames),
        confirmed_messages=len(confirmed),
        confirmed_point_records=sum(len(r.get('confirmed_points') or [])
                                     for r in confirmed),
        confirmed_cells_union=len(confirmed_cells),
        confirmed_cell_frames=sum(int((r.get('counts') or {}).get('n_confirmed_cells') or 0)
                                  for r in frames),
        first_post_warmup_confirmed=first_confirmed,
        warmup_frames=sum(1 for r in frames if r['_warmup_active']),
        cleanup_executed_events=len(executed),
        cleanup_executed_cells=sum(r['executed_cells'] for r in executed),
        lio_points_removed_total=sum(r['lio_points_removed'] for r in executed),
        lio_ancestor_copy_points_removed=sum(r['ancestor_removed'] for r in executed),
        main_support_points_removed=sum(r['main_removed'] for r in executed),
        deleted_audit_records=sum(r['audit_records'] for r in executed),
        deleted_audit_complete=all(r['audit_complete'] for r in executed) if executed else True,
        vio_points_removed=sum(r['vio_points_removed'] for r in executed),
        segments=segments,
        cleanup_events=executed,
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--duration', type=float, default=DURATION)
    ap.add_argument('--exit-timeout', type=float, default=30.0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if abs(args.duration - DURATION) > 1e-9:
        raise SystemExit('B2-R4 is a fixed single %.1f s ON run' % DURATION)
    configure()
    OUT.mkdir(parents=True, exist_ok=True)
    commands = b1.build_commands('on', args.duration)
    isolation = {
        'schema': 'tmr-b2-r4-root-isolation-v1',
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
            'schema': 'tmr-b2-r4-dry-run-v1', 'ok': True,
            'actual_argv': sys.argv, 'duration_sec': args.duration,
            'sequence': ['on'], 'note': 'commands only; no ROS/rosbag started'})
        print(json.dumps(isolation, indent=2))
        return
    write_json(OUT / 'manifest.json', {
        'schema': 'tmr-b2-r4-manifest-v1', 'actual_argv': sys.argv,
        'sequence': ['on'], 'duration_sec': args.duration,
        'bag': str(b1.BAG), 'output_root': str(OUT), 'started_unix': time.time()})
    result = b1.execute('on', args.duration, args.exit_timeout)
    write_json(OUT / 'runs.json', {
        'schema': 'tmr-b2-r4-runs-v1',
        'status': 'complete' if result.get('ok') else 'stopped_on_failure',
        'sequence': ['on'], 'results': [result], 'ended_unix': time.time()})
    try:
        summary = summarize(OUT / 'on', result)
    except Exception as exc:
        summary = dict(schema='tmr-b2-r4-summary-v1', run_ok=False,
                       reason='summary parse failed: %s' % exc)
    write_json(OUT / 'summary.json', summary)
    print(json.dumps({k: summary.get(k) for k in (
        'run_ok', 'reason', 'warmup', 'first_post_warmup_confirmed',
        'post_warmup_valid_frames', 'confirmed_messages', 'confirmed_cells_union',
        'cleanup_executed_events', 'main_support_points_removed',
        'segments')}, indent=2))
    raise SystemExit(0 if result.get('ok') else 1)


if __name__ == '__main__':
    main()
