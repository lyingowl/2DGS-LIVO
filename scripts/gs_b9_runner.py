#!/usr/bin/env python3
"""GS-B9 thin entry: B8 dual-switch ON + explicit densify interval 160.

This does not create a new training platform.  It imports the frozen B8 entry
from ``output/s6/gs_host_b8/source/repo/scripts`` and only:
  * prepares an ON attempt with the B8 runner (same frozen train_slam.py),
  * inserts ``--densification_interval 160`` (existing OptimizationParams key),
  * performs an offline argv->effective-config check before any online run,
  * keeps the B8 OFF attempts as the cross-round control (no OFF rerun).

OFF is never launched here.  Budget, seed, B1 switches and R4 remain inherited.
"""
import argparse
import json
import sys
import time
from pathlib import Path

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
B8_SOURCE = WORKTREE / 'output/s6/gs_host_b8/source/repo'
B8_RUNS = WORKTREE / 'output/s6/gs_host_b8/runs'
B9_ROOT = WORKTREE / 'output/s6/gs_host_b9'

# Import the frozen B8 entry, not the worktree copy.
sys.path[:0] = [str(B8_SOURCE), str(B8_SOURCE / 'scripts')]
import gs_b8_runner as b8  # noqa: E402

DENSIFY_INTERVAL = 160
TARGET_SEC = 140.0
DEADLINE_OFFSET_SEC = 160.0
HARD_LIMIT_SEC = 170.0
REUSE_OFF = {
    0: B8_RUNS / 'pair0_off/attempts/attempt_20261103T130143Z_p0_off',
    1: B8_RUNS / 'pair1_off/attempts/attempt_20261103T130143Z_p1_off',
}


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _flag(argv, name):
    return argv[argv.index(name) + 1] if name in argv else None


def _set(argv, name, value):
    argv = list(argv)
    if name in argv:
        argv[argv.index(name) + 1] = str(value)
        return argv
    return argv + [name, str(value)]


def _drop(argv, *names):
    return [token for token in argv if token not in names]


def _interval_check(argv):
    """Offline proof that 160 is the effective OptimizationParams value.

    No training, ROS or CUDA run: parse the real argument group from the frozen
    source and check that the only post-parse override is gated by
    ``--slam_densify_defaults`` (absent from this argv).
    """
    import argparse as _argparse
    from arguments import OptimizationParams

    guard = _argparse.ArgumentParser()
    opt_group = OptimizationParams(guard)
    parsed = guard.parse_args(['--densification_interval', str(DENSIFY_INTERVAL)])
    effective = int(opt_group.extract(parsed).densification_interval)
    source = (B8_SOURCE / 'train_slam.py').read_text().splitlines()
    assignments = [(i + 1, line.strip()) for i, line in enumerate(source)
                   if 'densification_interval' in line
                   and '=' in line
                   and not line.strip().startswith('#')]
    override_guarded = False
    for lineno, line in assignments:
        window = '\n'.join(source[max(0, lineno - 4):lineno])
        if 'args.densification_interval' in line:
            override_guarded = 'if args.slam_densify_defaults:' in window
    return dict(
        parser_flag='--densification_interval',
        argv_value=effective,
        expected=DENSIFY_INTERVAL,
        parser_effective=bool(effective == DENSIFY_INTERVAL),
        slam_densify_defaults_present=('--slam_densify_defaults' in argv),
        source_assignments=[dict(line=line, text=text) for line, text in assignments],
        only_override_guarded=bool(override_guarded),
        method='offline OptimizationParams parse + static guard check; no online run',
    )


def prepare(attempt_root, run_id, seed, reuse_off=None):
    attempt_root = Path(attempt_root).resolve()
    seed = int(seed)
    if seed not in REUSE_OFF:
        raise SystemExit('B9 only supports seed 0/1 with a reviewed B8 OFF arm')
    if reuse_off is not None and Path(reuse_off).resolve() != REUSE_OFF[seed].resolve():
        raise SystemExit('B9 must reuse the reviewed B8 OFF arm for this seed')
    # Bind the B6 OFF source run id expected by the frozen B8 prepare.
    b8.b6.SOURCE_RUN_ID = b8.B6_OFF_RUN_ID
    b8.b6.SOURCE_ATTEMPT = b8.B6_OFF_ATTEMPT
    report = b8.prepare(attempt_root, run_id, seed, 'ON')

    commands = _read(attempt_root / 'commands.json')
    run_id = next(iter(commands['train']))
    train = list(commands['train'][run_id])
    publisher = list(commands['publisher'][run_id])
    train = _drop(train, '--densification_interval',
                  '--slam_densify_defaults')
    train = _set(train, '--densification_interval', DENSIFY_INTERVAL)

    interval_check = _interval_check(train)
    checks = list(report.get('checks') or [])

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    check('interval_argv', _flag(train, '--densification_interval') == '160')
    check('no_slam_densify_defaults', '--slam_densify_defaults' not in train)
    check('interval_parser_effective',
          interval_check['parser_effective'] is True)
    check('interval_override_guarded',
          interval_check['only_override_guarded'] is True)
    check('reuse_b8_off_seed',
          REUSE_OFF[seed].is_dir()
          and _read(REUSE_OFF[seed] / 'run_result.json').get('global_seed') == seed)
    check('reuse_b8_off_config_interval_100',
          _off_config(seed)['densification_interval'] == 100)
    check('b8_flags_on',
          all(name in train for name in (
              '--lockfree_dedup', '--b8_unlock_lockfree_r4',
              '--b8_light_r4_audit')))
    if not all(item['ok'] for item in checks):
        raise SystemExit('GS-B9 prepare checks failed: %s'
                         % [item['name'] for item in checks if not item['ok']])

    plan = _read(commands['paths'][run_id]['release_plan'])
    plan['target_progress_sec'] = TARGET_SEC
    plan['deadline_offset_sec'] = DEADLINE_OFFSET_SEC
    plan['hard_limit_sec'] = HARD_LIMIT_SEC
    plan['run_id'] = run_id
    _write(commands['paths'][run_id]['release_plan'], plan)

    commands['train'][run_id] = train
    commands['publisher'][run_id] = publisher
    commands['schema'] = 'gs-b9-commands-v1'
    commands['arm'] = 'ON'
    commands['global_seed'] = seed
    commands['b9'] = dict(
        arm='ON', global_seed=seed,
        densification_interval=DENSIFY_INTERVAL,
        densification_key='--densification_interval',
        source='B8 frozen source; cross-round OFF control',
        reused_off=str(REUSE_OFF[seed]),
        budget=dict(target_sec=TARGET_SEC,
                    deadline_offset_sec=DEADLINE_OFFSET_SEC,
                    hard_limit_sec=HARD_LIMIT_SEC, stop_margin_sec=0.5),
        interval_check=interval_check,
        forbidden=dict(profile=False, defer_readbacks=False,
                       history_replay=False, slam_densify_defaults=False),
    )
    _write(attempt_root / 'commands.json', commands)
    report = dict(report)
    report.update(schema='gs-b9-prepare-v1', arm='ON', global_seed=seed,
                  checks=checks, b9=commands['b9'],
                  interval_check=interval_check, commands=commands)
    _write(attempt_root / 'prepare.json', report)
    actual = ['# publisher', ' '.join(publisher), '', '# train', ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    return report


def _off_run_dir(seed):
    attempt = REUSE_OFF[seed]
    return next(path for path in attempt.iterdir()
                if path.is_dir() and (path / 'model/slam_cfg.json').exists())


def _off_config(seed):
    return _read(_off_run_dir(seed) / 'model/slam_cfg.json')


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    b8.b6.TARGET_SEC = TARGET_SEC
    b8.b6.DEADLINE_OFFSET_SEC = DEADLINE_OFFSET_SEC
    b8.b6.HARD_LIMIT_SEC = HARD_LIMIT_SEC
    result = b8.run(attempt_root)
    payload = _read(attempt_root / 'run_result.json')
    commands = _read(attempt_root / 'commands.json')
    payload['schema'] = 'gs-b9-run-v1'
    payload['b9'] = commands.get('b9')
    payload['arm'] = 'ON'
    payload['global_seed'] = int(commands.get('global_seed'))
    payload['recorded_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    _write(attempt_root / 'run_result.json', payload)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'run'))
    parser.add_argument('--attempt-root', required=True)
    parser.add_argument('--run-id')
    parser.add_argument('--seed', type=int)
    parser.add_argument('--reuse-off')
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        if not args.run_id or args.seed is None:
            raise SystemExit('--run-id and --seed are required for prepare')
        report = prepare(args.attempt_root, args.run_id, args.seed,
                         reuse_off=args.reuse_off)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    result = run(args.attempt_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
