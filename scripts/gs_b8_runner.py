#!/usr/bin/env python3
"""GS-B8 online entry: Arm-D lock-free dedup under R4 + light R4 audit.

Two independent default-OFF switches:
  * ``--b8_unlock_lockfree_r4`` (B8-1a) allows ``--lockfree_dedup`` together
    with the R4 cloud ledger;
  * ``--b8_light_r4_audit`` (B8-1b) removes the per-step full-parameter byte
    digest while keeping the unique invocation/selection identity, finite
    loss/effective gradient, real optimizer call, GPU completion and a
    conservative ``map_epoch``.

Each arm reuses the frozen *B6 OFF* ``commands.json`` structured argv; only
run/attempt paths, the global seed and the B8 switches change.  The B1 contract
(0.7 train frames/s, window 32, first-update n=1, exact dedup, vectorized off,
R4 on, no history replay, loss/topology/SH/reset schedule) is inherited and
re-asserted.  ON arms additionally enable ``--lockfree_dedup``.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_b6_runner as b6  # noqa: E402

# B6 OFF pair0 attempt: the frozen B1 structured argv source.
B6_OFF_ATTEMPT = Path(
    '/home/zcyf/Project/2d-gaussian-splatting/output/s6/gs_budget_b6/runs/'
    'pair0_off/attempts/attempt_20261103T013708Z_p0_off')
B6_OFF_RUN_ID = 'b6_p0_off'

TARGET_SEC = 140.0
DEADLINE_OFFSET_SEC = 160.0
HARD_LIMIT_SEC = 170.0
STOP_MARGIN_SEC = 0.5
SWITCHES = ('--b8_unlock_lockfree_r4', '--b8_light_r4_audit')


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _set_flag(argv, flag, value=None):
    return b6._set_flag(argv, flag, value)


def _drop(argv, *flags):
    return [token for token in argv if token not in flags]


def _checks(train, publisher, plan, source_attempt, arm, seed):
    checks = []

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    value = b6._flag_value
    check('source_attempt', source_attempt.is_dir() and
          source_attempt.name == B6_OFF_ATTEMPT.name)
    check('rate_arg', abs(float(value(train, '--train_accept_min_interval_sec'))
                          - 1.0 / 0.7) < 1e-9)
    check('window32', value(train, '--window_size') == '32')
    check('priority1', value(train, '--provider_new_frame_priority_n') == '1')
    check('r4_on', '--tmr_r4_dir' in train)
    check('exact_on', '--loop_dedup' not in train)
    check('vectorized_off', '--use_vectorized_dedup' not in train)
    check('replay_off', '--history_replay_enabled' not in train)
    check('b7_profile_off', '--b7_profile' not in train)
    check('b7_defer_off', '--b7_defer_readbacks' not in train)
    check('reset01', value(train, '--opacity_reset_value') == '0.1')
    check('size_prune3000', value(train, '--size_prune_from_iter') == '3000')
    check('aux_skip', value(train, '--aux_depth_unknown_policy') == 'skip')
    check('stop_margin', value(train, '--tmr_stop_margin_sec') == '0.500000000')
    check('calib', value(train, '--calib_yaml') == 'config/pinhole_m3dgr.yaml')
    check('seed', value(train, '--seed') == str(int(seed)))
    check('budget_target', value(publisher, '--target-progress') == '140.0')
    check('budget_deadline',
          value(publisher, '--deadline-offset-sec') == '160.0')
    check('budget_hard', value(publisher, '--hard-limit') == '170.0')
    check('plan_budget', (float(plan['target_progress_sec']) == TARGET_SEC
                          and float(plan['deadline_offset_sec']) == DEADLINE_OFFSET_SEC
                          and float(plan['hard_limit_sec']) == HARD_LIMIT_SEC))
    for flag in SWITCHES:
        check('on_' + flag.lstrip('-'),
              (flag in train) if arm == 'ON' else (flag not in train))
    check('on_lockfree',
          ('--lockfree_dedup' in train) if arm == 'ON'
          else ('--lockfree_dedup' not in train))
    return checks


def prepare(attempt_root, run_id, seed, arm,
            source_attempt=B6_OFF_ATTEMPT):
    if arm not in ('ON', 'OFF'):
        raise SystemExit('B8 arm must be ON or OFF')
    attempt_root = Path(attempt_root).resolve()
    source_attempt = Path(source_attempt).resolve()
    report = b6.prepare(attempt_root, run_id, 'OFF', int(seed),
                        ROOT / 'train_slam.py', source_attempt=source_attempt,
                        expected_source_name=source_attempt.name)
    commands = _read(attempt_root / 'commands.json')
    run_id = next(iter(commands['train']))
    train = list(commands['train'][run_id])
    publisher = list(commands['publisher'][run_id])
    paths = commands['paths'][run_id]

    # Explicit OFF/ON combinations; never inherit a probe/replay flag.
    train = _drop(train, '--b7_profile', '--b7_defer_readbacks',
                  '--history_replay_enabled', '--history_replay_probability',
                  '--history_replay_capacity', '--history_replay_log',
                  '--lockfree_dedup', *SWITCHES)
    if arm == 'ON':
        train = _set_flag(train, '--lockfree_dedup')
        for flag in SWITCHES:
            train = _set_flag(train, flag)

    publisher = _set_flag(publisher, '--target-progress', '%.1f' % TARGET_SEC)
    publisher = _set_flag(publisher, '--deadline-offset-sec',
                          '%.1f' % DEADLINE_OFFSET_SEC)
    publisher = _set_flag(publisher, '--hard-limit', '%.1f' % HARD_LIMIT_SEC)
    plan = _read(paths['release_plan'])
    plan['target_progress_sec'] = TARGET_SEC
    plan['deadline_offset_sec'] = DEADLINE_OFFSET_SEC
    plan['hard_limit_sec'] = HARD_LIMIT_SEC
    plan['run_id'] = run_id
    _write(paths['release_plan'], plan)

    commands['train'][run_id] = train
    commands['publisher'][run_id] = publisher
    commands['schema'] = 'gs-b8-commands-v1'
    commands['arm'] = arm
    commands['global_seed'] = int(seed)
    commands['b8'] = dict(
        arm=arm, global_seed=int(seed),
        switches={flag: (arm == 'ON') for flag in SWITCHES},
        lockfree_dedup=(arm == 'ON'),
        r4_audit_mode=('light' if arm == 'ON' else 'strict'),
        budget=dict(target_sec=TARGET_SEC,
                    deadline_offset_sec=DEADLINE_OFFSET_SEC,
                    hard_limit_sec=HARD_LIMIT_SEC,
                    stop_margin_sec=STOP_MARGIN_SEC),
        forbidden=dict(profile=False, defer_readbacks=False,
                       history_replay=False))
    _write(attempt_root / 'commands.json', commands)

    checks = _checks(train, publisher, plan, source_attempt, arm, seed)
    if not all(c['ok'] for c in checks):
        raise SystemExit('GS-B8 prepare checks failed: %s'
                         % [c['name'] for c in checks if not c['ok']])
    report = dict(report)
    report['b6_checks'] = report.get('checks')
    report.update(schema='gs-b8-prepare-v1', arm=arm,
                  global_seed=int(seed), source_attempt=str(source_attempt),
                  checks=checks, b8=commands['b8'])
    _write(attempt_root / 'prepare.json', report)
    actual = ['# publisher', ' '.join(publisher), '', '# train', ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    return report


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    b6.TARGET_SEC = TARGET_SEC
    b6.DEADLINE_OFFSET_SEC = DEADLINE_OFFSET_SEC
    b6.HARD_LIMIT_SEC = HARD_LIMIT_SEC
    result = b6.run(attempt_root)
    payload = _read(attempt_root / 'run_result.json')
    commands = _read(attempt_root / 'commands.json')
    payload['schema'] = 'gs-b8-run-v1'
    payload['b8'] = commands.get('b8')
    payload['arm'] = commands.get('arm')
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
    parser.add_argument('--arm', choices=('ON', 'OFF'))
    parser.add_argument('--source-attempt', default=str(B6_OFF_ATTEMPT))
    args = parser.parse_args(argv)
    source_attempt = Path(args.source_attempt)
    if source_attempt.name == B6_OFF_ATTEMPT.name:
        b6.SOURCE_RUN_ID = B6_OFF_RUN_ID
        b6.SOURCE_ATTEMPT = B6_OFF_ATTEMPT
    if args.mode == 'prepare':
        if not args.run_id or args.seed is None or not args.arm:
            raise SystemExit('--run-id, --seed and --arm are required for prepare')
        report = prepare(args.attempt_root, args.run_id, args.seed, args.arm,
                         source_attempt=source_attempt)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    result = run(args.attempt_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
