#!/usr/bin/env python3
"""B2-R R2: six repeated 30 s OFF/ON runs with read-only geometry export.

The B1 runner already owns the ROS-clock, D5 readiness, exit and census gates.
This wrapper only rebinds its output root and per-run arm table, so the six
runs use unique directories under b2_r30/ and the old B1 products are untouched.

Sequence: OFF1, ON1, OFF2, ON2, OFF3, ON3.  A failed run is preserved and the
sequence stops; there is no automatic retry or segment replacement.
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

OUT = ROOT / 'output/s6/tmr_preflight/b2_r30'
B1_ROOT = ROOT / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
RUNS = (
    ('off1', False, 11551),
    ('on1', True, 11552),
    ('off2', False, 11553),
    ('on2', True, 11554),
    ('off3', False, 11555),
    ('on3', True, 11556),
)
CHECKER = ROOT / 'scripts/tm_b2_r30_check.py'
ANALYZER = ROOT / 'scripts/tm_b2_r30_analyze.py'


def configure() -> None:
    b1.OUT_ROOT = OUT
    b1.ROI = B1_ROOT / 'prepare/rois.json'
    b1.ARM = {
        name: {
            'apply': 'true' if apply_ else 'false',
            'port': port,
            'run_id': 'b2r30-' + name,
        }
        for name, apply_, port in RUNS
    }
    extra = [Path(__file__), CHECKER, ANALYZER]
    b1.CODE_FILES = list(dict.fromkeys(list(b1.CODE_FILES) + extra))


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def dry_run(duration: float) -> None:
    configure()
    prepare = OUT / 'prepare'
    prepare.mkdir(parents=True, exist_ok=True)
    commands = {}
    for name, apply_, port in RUNS:
        payload = b1.build_commands(name, duration)
        write_json(prepare / ('commands_%s.json' % name), payload)
        commands[name] = payload
    dirs = [commands[name]['run_dir'] for name, _, _ in RUNS]
    root_prefix = str(OUT.resolve()) + '/'
    isolation = {
        'schema': 'tmr-b2-r30-root-isolation-v1',
        'output_root': str(OUT),
        'run_dirs': dirs,
        'all_under_root': all(str(Path(d).resolve()).startswith(root_prefix) for d in dirs),
        'all_unique': len(set(dirs)) == len(dirs),
        'runs': [
            {
                'name': name, 'apply': apply_, 'port': port,
                'run_dir': commands[name]['run_dir'],
                'master_uri': commands[name]['master_uri'],
                'launch_argv': commands[name]['launch'],
                'd5_argv': commands[name]['d5'],
                'bag_argv': commands[name]['bag'],
            }
            for name, apply_, port in RUNS
        ],
    }
    write_json(prepare / 'root_isolation.json', isolation)
    write_json(prepare / 'code_hashes.json', {
        'schema': 'tmr-b2-r30-code-hashes-v1',
        'two_dgs_head': b1.subprocess.run(
            ['git', 'rev-parse', 'HEAD'], cwd=str(ROOT),
            stdout=b1.subprocess.PIPE, text=True).stdout.strip(),
        'fastlivo_head': b1.subprocess.run(
            ['git', 'rev-parse', 'HEAD'], cwd=str(b1.FASTLIVO),
            stdout=b1.subprocess.PIPE, text=True).stdout.strip(),
        'files': b1.code_hashes(),
    })
    write_json(prepare / 'input_hashes.json', {
        'schema': 'tmr-b2-r30-input-hashes-v1', 'inputs': b1.input_hashes()})
    write_json(prepare / 'dry_run.json', {
        'schema': 'tmr-b2-r30-dry-run-v1', 'ok': True,
        'duration_sec': duration, 'sequence': [r[0] for r in RUNS],
        'note': 'commands and hashes only; no ROS/rosbag/replay started',
        'generated_unix': time.time(),
    })
    print(json.dumps(isolation, indent=2))


def check_run(name: str, run_dir: Path) -> dict:
    sys.path.insert(0, str(CHECKER.parent))
    import tm_b2_r30_check as checker  # noqa: PLC0415
    return checker.check_run(run_dir, name)


def execute_all(duration: float, exit_timeout: float) -> int:
    configure()
    OUT.mkdir(parents=True, exist_ok=True)
    write_json(OUT / 'manifest.json', {
        'schema': 'tmr-b2-r30-manifest-v1',
        'sequence': [r[0] for r in RUNS],
        'duration_sec': duration,
        'bag': str(b1.BAG),
        'output_root': str(OUT),
        'actual_argv': sys.argv,
        'started_unix': time.time(),
    })
    results = []
    status = 'running'
    code = 0
    for name, apply_, _port in RUNS:
        run_dir = OUT / name
        result = b1.execute(name, duration, exit_timeout)
        result['check'] = check_run(name, run_dir) if result.get('ok') else None
        if result.get('ok') and not (result['check'] or {}).get('ok'):
            result['ok'] = False
            result['reason'] = 'field check failed: %s' % (
                (result.get('check') or {}).get('errors'))
        results.append(result)
        write_json(OUT / 'runs.json', {
            'schema': 'tmr-b2-r30-runs-v1', 'status': status,
            'sequence': [r[0] for r in RUNS], 'results': results,
        })
        print(json.dumps({k: result.get(k) for k in
                          ('arm', 'ok', 'reason', 'wall_sec', 'ended_unix')},
                         indent=2))
        if not result.get('ok'):
            status = 'stopped_on_failure'
            code = 1
            break
    if status == 'running':
        status = 'complete'
    write_json(OUT / 'runs.json', {
        'schema': 'tmr-b2-r30-runs-v1', 'status': status,
        'sequence': [r[0] for r in RUNS], 'results': results,
        'ended_unix': time.time(),
    })
    return code


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--duration', type=float, default=30.0)
    ap.add_argument('--exit-timeout', type=float, default=30.0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if args.dry_run:
        dry_run(args.duration)
        return
    raise SystemExit(execute_all(args.duration, args.exit_timeout))


if __name__ == '__main__':
    main()
