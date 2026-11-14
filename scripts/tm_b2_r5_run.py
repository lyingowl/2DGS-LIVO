#!/usr/bin/env python3
"""B2-R5: one 15 s Dynamic01 ON run with the D5 input recorder enabled.

The D5 detector, ``WARMUP_SEC=6.0``, voting and cleanup policy are unchanged.
The only addition is ``--record-dir`` on the D5 process; every existing launch
argument, bag duration and arm is reused from the B1 launcher.  There is no
retry: the runner refuses any duration other than 15 s.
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

OUT = ROOT / 'output/s6/tmr_preflight/b2_r5'
B1_ROOT = ROOT / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
FASTLIVO = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2')
DURATION = 15.0
BAG_ORIGIN_STAMP = 1732437229.399620
ARM = {'on': {'apply': 'true', 'port': 11571, 'run_id': 'b2r5-on1'}}
RECORDING = OUT / 'on' / 'recording'
D5_DIR = ROOT / 'scripts/tm_dynamic_cloud_d5'
D5_FILES = [
    D5_DIR / 'detector_node.py', D5_DIR / 'core_binding.py',
    D5_DIR / 'dynamic_cloud_core.cpp', D5_DIR / 'dynamic_cloud_core.h',
    D5_DIR / 'recording.py', D5_DIR / 'replay_offline.py',
]
NATIVE_FILES = [
    FASTLIVO / 'include/dyn_cleanup_core.h',
    FASTLIVO / 'include/dyn_cleanup.h',
    FASTLIVO / 'src/dyn_cleanup_core.cpp',
    FASTLIVO / 'src/dyn_cleanup.cpp',
    FASTLIVO / 'src/LIVMapper.cpp',
]


def configure() -> None:
    b1.OUT_ROOT = OUT
    b1.ROI = B1_ROOT / 'prepare/rois.json'
    b1.ARM = ARM
    b1.CODE_FILES = list(dict.fromkeys(
        list(b1.CODE_FILES) + D5_FILES + NATIVE_FILES + [Path(__file__)]))
    original = b1.build_commands

    def with_record(arm, duration):
        commands = original(arm, duration)
        if arm == 'on':
            commands['d5'] = list(commands['d5']) + [
                '--record-dir', str(RECORDING)]
            commands['recording_dir'] = str(RECORDING)
        return commands

    b1.build_commands = with_record


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def recording_check() -> dict:
    manifest_path = RECORDING / 'manifest.json'
    if not manifest_path.is_file():
        return dict(ok=False, reason='recording manifest missing')
    manifest = json.loads(manifest_path.read_text())
    points = RECORDING / 'points.bin'
    frames = RECORDING / 'frames.jsonl'
    n_frames = sum(1 for line in frames.read_text().splitlines() if line.strip()) \
        if frames.is_file() else 0
    size_ok = points.is_file() and points.stat().st_size == int(
        manifest.get('points_bytes') or -1)
    ok = bool(manifest.get('complete')) and n_frames > 0 and size_ok and \
        n_frames == int(manifest.get('frame_count') or -1)
    return dict(ok=ok, frame_count=n_frames,
                points_total=manifest.get('points_total'),
                points_bytes=manifest.get('points_bytes'),
                points_size_ok=size_ok,
                complete=manifest.get('complete'),
                core_config=manifest.get('core_config'),
                warmup_seconds=manifest.get('warmup_seconds'),
                reason=None if ok else 'recording is incomplete')


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--duration', type=float, default=DURATION)
    ap.add_argument('--exit-timeout', type=float, default=30.0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if abs(args.duration - DURATION) > 1e-9:
        raise SystemExit('B2-R5 is a fixed single %.1f s ON run' % DURATION)
    configure()
    OUT.mkdir(parents=True, exist_ok=True)
    commands = b1.build_commands('on', args.duration)
    write_json(OUT / 'prepare/commands_on.json', commands)
    write_json(OUT / 'prepare/recording_dir.json', {
        'schema': 'tmr-b2-r5-recording-dir-v1',
        'recording_dir': str(RECORDING),
        'exists_before': RECORDING.exists(),
        'command_has_record_dir': '--record-dir' in commands['d5'],
    })
    if args.dry_run:
        write_json(OUT / 'prepare/dry_run.json', {
            'schema': 'tmr-b2-r5-dry-run-v1', 'ok': True,
            'actual_argv': sys.argv, 'duration_sec': args.duration,
            'sequence': ['on'], 'recording_dir': str(RECORDING),
            'note': 'commands only; no ROS/rosbag started'})
        print(json.dumps(commands, indent=2))
        return
    if RECORDING.exists() and any(RECORDING.iterdir()):
        raise SystemExit('recording directory already has data, refusing to '
                         'overwrite: %s' % RECORDING)
    write_json(OUT / 'manifest.json', {
        'schema': 'tmr-b2-r5-manifest-v1', 'actual_argv': sys.argv,
        'sequence': ['on'], 'duration_sec': args.duration,
        'recording_dir': str(RECORDING),
        'bag': str(b1.BAG), 'output_root': str(OUT), 'started_unix': time.time()})
    result = b1.execute('on', args.duration, args.exit_timeout)
    rec = recording_check()
    result['recording'] = rec
    if not rec.get('ok') and result.get('ok'):
        result['ok'] = False
        result['reason'] = rec.get('reason')
    write_json(OUT / 'runs.json', {
        'schema': 'tmr-b2-r5-runs-v1',
        'status': 'complete' if result.get('ok') else 'stopped_on_failure',
        'sequence': ['on'], 'results': [result], 'recording': rec,
        'ended_unix': time.time()})
    print(json.dumps({'run_ok': result.get('ok'), 'reason': result.get('reason'),
                      'recording': rec,
                      'run_dir': commands['run_dir']}, indent=2))
    raise SystemExit(0 if result.get('ok') else 1)


if __name__ == '__main__':
    main()
