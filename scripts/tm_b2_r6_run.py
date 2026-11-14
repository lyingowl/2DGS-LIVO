#!/usr/bin/env python3
"""B2-R6: one 30 s OFF/ON pair per invocation, in an isolated output root.

The B1 runner already owns the ROS clock, D5 readiness, exit and census gates.
This wrapper only rebinds its output root and the selected pair's arm table.  It
also asserts that the two arms really consumed the same source prefix and the
same source endpoint before a pair is accepted; a mismatch stops the pair and
is preserved, with no retry or replacement arm.

Only one pair is run per invocation so the first-pair signal can be inspected
before the optional second/third pairs.  Detection, cleanup parameters and
``WARMUP_SEC=6.0`` are not changed here.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import tm_fast_livo_cleanup_b1_run as b1  # noqa: E402

OUT = ROOT / 'output/s6/tmr_preflight/b2_r6'
B1_ROOT = ROOT / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
FASTLIVO = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2')
RUNS = (
    ('off1', False, 11651, 'on1', True, 11652),
    ('off2', False, 11653, 'on2', True, 11654),
    ('off3', False, 11655, 'on3', True, 11656),
)
CHECKER = ROOT / 'scripts/tm_b2_r30_check.py'
ANALYZER = ROOT / 'scripts/tm_b2_r30_analyze.py'
R6_REFERENCE = ROOT / 'scripts/tm_b2_r6_reference.py'
D5_DIR = ROOT / 'scripts/tm_dynamic_cloud_d5'
D5_CORE = ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/bin/libdynamic_cloud_core.so'
REQUIRED_CORE = {
    'voxel_size': 0.1,
    'confirm_hits': 3,
    'confirm_window': 0.5,
}
REQUIRED_WARMUP_SEC = 6.0
DURATION = 30.0


def pair_arms(pair: int):
    off = RUNS[pair - 1][:3]
    on = RUNS[pair - 1][3:]
    return off, on


def configure(pair: int) -> None:
    off, on = pair_arms(pair)
    b1.OUT_ROOT = OUT
    b1.ROI = B1_ROOT / 'prepare/rois.json'
    b1.ARM = {
        name: {'apply': 'true' if apply_ else 'false',
               'port': port, 'run_id': 'b2r6-' + name}
        for name, apply_, port in (off, on)
    }
    b1.CODE_FILES = list(dict.fromkeys(
        list(b1.CODE_FILES) + [Path(__file__), CHECKER, ANALYZER,
                               R6_REFERENCE]))


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def source_identity(run_dir: Path) -> dict:
    census = json.loads((run_dir / 'census.json').read_text(encoding='utf-8'))
    summary = json.loads((run_dir / 'node_summary.json').read_text(encoding='utf-8'))
    commands = json.loads((run_dir / 'commands.json').read_text(encoding='utf-8'))
    warmup = summary.get('warmup') or {}
    return {
        'run_dir': str(run_dir),
        'apply': bool(commands.get('apply')),
        'started_lidar_stamp': float(census.get('started_lidar_stamp', 0.0)),
        'last_source_stamp': float(census.get('last_source_stamp', 0.0)),
        'cloud_publish_count': int(census.get('cloud_publish_count', -1)),
        'run_id_session': census.get('run_id_session'),
        'bag_sha256': summary.get('bag_sha256'),
        'core_sha256': summary.get('core_sha256'),
        'warmup_seconds': warmup.get('seconds'),
        'warmup_start_header_ts': warmup.get('start_header_ts'),
        'warmup_end_header_ts': warmup.get('end_header_ts'),
    }


def assert_pair_prefix(off_dir: Path, on_dir: Path) -> dict:
    """Require both arms to have consumed the same bag prefix and endpoint."""
    errors = []
    off = source_identity(off_dir)
    on = source_identity(on_dir)
    for key in ('started_lidar_stamp', 'last_source_stamp'):
        if abs(off[key] - on[key]) > 1e-6:
            errors.append('%s differs: off=%r on=%r' % (key, off[key], on[key]))
    if off['bag_sha256'] != on['bag_sha256']:
        errors.append('bag sha differs')
    if off['core_sha256'] != on['core_sha256']:
        errors.append('D5 core sha differs')
    if off['cloud_publish_count'] != on['cloud_publish_count']:
        errors.append('cloud_publish_count differs: off=%d on=%d'
                      % (off['cloud_publish_count'], on['cloud_publish_count']))
    if off['apply'] or not on['apply']:
        errors.append('arm apply flags are not OFF/ON')
    if not off['run_id_session'] or off['run_id_session'] == on['run_id_session']:
        errors.append('arms do not have two distinct map sessions')
    for arm in (off, on):
        if abs(float(arm['warmup_seconds'] or 0.0) - REQUIRED_WARMUP_SEC) > 1e-9:
            errors.append('%s warmup seconds %r != %.1f'
                          % (Path(arm['run_dir']).name, arm['warmup_seconds'],
                             REQUIRED_WARMUP_SEC))
    return {
        'schema': 'tmr-b2-r6-prefix-check-v1',
        'ok': not errors,
        'errors': errors,
        'off': off,
        'on': on,
        'note': ('started_lidar_stamp / last_source_stamp come from the native '
                 'map census, not from the D5 publish log; cloud_publish_count '
                 'must also match so a mid-run input drop cannot pass as a pair'),
    }


def check_run(name: str, run_dir: Path) -> dict:
    sys.path.insert(0, str(CHECKER.parent))
    import tm_b2_r30_check as checker  # noqa: PLC0415
    return checker.check_run(run_dir, name)


def selfcheck(pair: int, duration: float) -> dict:
    configure(pair)
    off, on = pair_arms(pair)
    prepare = OUT / 'prepare'
    prepare.mkdir(parents=True, exist_ok=True)
    commands = {}
    for arm in (off, on):
        name = arm[0]
        payload = b1.build_commands(name, duration)
        write_json(prepare / ('commands_%s.json' % name), payload)
        commands[name] = payload
    errors = []
    notes = []

    run_dirs = [Path(commands[n]['run_dir']) for n in commands]
    root = str(OUT.resolve()) + '/'
    if not all(str(d.resolve()).startswith(root) for d in run_dirs):
        errors.append('run directory outside isolated output root')
    if len(set(run_dirs)) != len(run_dirs):
        errors.append('run directories are not unique')

    for label, path in (('bag', b1.BAG), ('d5 core', D5_CORE),
                        ('d5 calib', b1.D5_CALIB), ('roi', b1.ROI),
                        ('M3 per_cell', ROOT / 'output/s6/tmr_preflight/b2_m3/tables/per_cell.csv'),
                        ('M3 static cells', ROOT / 'output/s6/tmr_preflight/b2_m3/tables/static_reference_cells.csv'),
                        ('M3 candidate cells', ROOT / 'output/s6/tmr_preflight/b2_m3/tables/candidate_cells.npy'),
                        ('M3 depth cache', ROOT / 'output/s6/tmr_preflight/b2_m3/cache/depth/dep_05.00.png'),
                        ('reference traj', ROOT / 'output/s6/tmr_preflight/b2_prepare/localization/b1_off_lio_recovered_source.tum'),
                        ('ape summary', ROOT / 'output/s6/tmr_preflight/b2_prepare/localization/ape_summary.json'),
                        ('ROS setup', Path('/opt/ros/noetic/setup.bash')),
                        ('FAST-LIVO2 setup', FASTLIVO.parent.parent / 'devel/setup.bash')):
        if not path.is_file():
            errors.append('%s missing: %s' % (label, path))

    warmup_text = (D5_DIR / 'detector_node.py').read_text(encoding='utf-8')
    match = re.search(r'^WARMUP_SEC\s*=\s*([0-9.]+)', warmup_text, re.M)
    warmup = float(match.group(1)) if match else None
    if warmup is None or abs(warmup - REQUIRED_WARMUP_SEC) > 1e-9:
        errors.append('WARMUP_SEC is %r, expected %.1f'
                      % (warmup, REQUIRED_WARMUP_SEC))

    sys.path.insert(0, str(ROOT))
    from scripts.tm_dynamic_cloud_d5.core_binding import DEFAULT_CONFIG  # noqa: PLC0415
    core_config = {k: DEFAULT_CONFIG[k] for k in REQUIRED_CORE}
    for key, want in REQUIRED_CORE.items():
        got = float(DEFAULT_CONFIG[key])
        if abs(got - float(want)) > 1e-9:
            errors.append('core %s=%r, expected %r' % (key, got, want))
    notes.append('core defaults read from core_binding.DEFAULT_CONFIG')

    # Load the actual built core once and read back its initialised config.
    from scripts.tm_dynamic_cloud_d5.core_binding import DynamicCloudCore  # noqa: PLC0415
    core = DynamicCloudCore()
    actual_core = core.config_dict()
    core.close()
    for key, want in REQUIRED_CORE.items():
        if abs(float(actual_core[key]) - float(want)) > 1e-9:
            errors.append('built core %s=%r, expected %r'
                          % (key, actual_core[key], want))

    payload = {
        'schema': 'tmr-b2-r6-selfcheck-v1',
        'ok': not errors,
        'errors': errors,
        'notes': notes,
        'pair': pair,
        'duration_sec': duration,
        'sequence': [off[0], on[0]],
        'output_root': str(OUT),
        'run_dirs': [str(d) for d in run_dirs],
        'all_under_root': all(str(d.resolve()).startswith(root) for d in run_dirs),
        'all_unique': len(set(run_dirs)) == len(run_dirs),
        'warmup_sec': warmup,
        'core_defaults': core_config,
        'core_actual': {k: actual_core[k] for k in REQUIRED_CORE},
        'core_sha256': b1.sha(D5_CORE),
        'actual_argv': sys.argv,
        'generated_unix': time.time(),
    }
    write_json(prepare / ('selfcheck_pair%d.json' % pair), payload)
    write_json(prepare / 'code_hashes.json', {
        'schema': 'tmr-b2-r6-code-hashes-v1',
        'two_dgs_head': b1.subprocess.run(
            ['git', 'rev-parse', 'HEAD'], cwd=str(ROOT),
            stdout=b1.subprocess.PIPE, text=True).stdout.strip(),
        'fastlivo_head': b1.subprocess.run(
            ['git', 'rev-parse', 'HEAD'], cwd=str(FASTLIVO),
            stdout=b1.subprocess.PIPE, text=True).stdout.strip(),
        'files': b1.code_hashes(),
    })
    write_json(prepare / 'input_hashes.json', {
        'schema': 'tmr-b2-r6-input-hashes-v1', 'inputs': b1.input_hashes()})
    return payload


def execute_pair(pair: int, duration: float, exit_timeout: float) -> int:
    configure(pair)
    off, on = pair_arms(pair)
    OUT.mkdir(parents=True, exist_ok=True)
    write_json(OUT / 'manifest.json', {
        'schema': 'tmr-b2-r6-manifest-v1',
        'pair': pair,
        'sequence': [off[0], on[0]],
        'duration_sec': duration,
        'bag': str(b1.BAG),
        'output_root': str(OUT),
        'actual_argv': sys.argv,
        'started_unix': time.time(),
    })
    results = []
    status = 'running'
    code = 0
    for name, _apply, _port in (off, on):
        run_dir = OUT / name
        result = b1.execute(name, duration, exit_timeout)
        result['check'] = check_run(name, run_dir) if result.get('ok') else None
        if result.get('ok') and not (result['check'] or {}).get('ok'):
            result['ok'] = False
            result['reason'] = 'field check failed: %s' % (
                (result.get('check') or {}).get('errors'))
        results.append(result)
        write_json(OUT / 'runs.json', {
            'schema': 'tmr-b2-r6-runs-v1', 'status': status, 'pair': pair,
            'sequence': [off[0], on[0]], 'results': results,
        })
        print(json.dumps({k: result.get(k) for k in
                          ('arm', 'ok', 'reason', 'wall_sec', 'ended_unix')},
                         indent=2))
        if not result.get('ok'):
            status = 'stopped_on_failure'
            code = 1
            break
    prefix = None
    if status == 'running':
        prefix = assert_pair_prefix(OUT / off[0], OUT / on[0])
        write_json(OUT / 'prefix_check.json', prefix)
        print(json.dumps({'prefix_ok': prefix['ok'],
                          'errors': prefix['errors']}, indent=2))
        if not prefix['ok']:
            status = 'stopped_on_prefix_mismatch'
            code = 1
    if status == 'running':
        status = 'complete'
    write_json(OUT / 'runs.json', {
        'schema': 'tmr-b2-r6-runs-v1', 'status': status, 'pair': pair,
        'sequence': [off[0], on[0]], 'results': results,
        'prefix_ok': None if prefix is None else prefix['ok'],
        'ended_unix': time.time(),
    })
    return code


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--pair', type=int, choices=(1, 2, 3), default=1)
    ap.add_argument('--duration', type=float, default=DURATION)
    ap.add_argument('--exit-timeout', type=float, default=30.0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    if abs(float(args.duration) - DURATION) > 1e-9:
        raise SystemExit('B2-R6 is a fixed %.1f s OFF/ON pair' % DURATION)
    if args.dry_run:
        payload = selfcheck(args.pair, args.duration)
        print(json.dumps(payload, indent=2))
        raise SystemExit(0 if payload['ok'] else 1)
    raise SystemExit(execute_pair(args.pair, args.duration, args.exit_timeout))


if __name__ == '__main__':
    main()
