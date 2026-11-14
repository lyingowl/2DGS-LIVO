#!/usr/bin/env python3
"""GS-B7 online entry: one 60 s profile + four formal fix ON/OFF arms.

Reuses ``scripts/gs_b6_runner.py`` (prepare/run) and the *B6 OFF*
``commands.json`` structured argv.  B7 changes only:
  * the run/attempt paths and the global seed (as B6 did),
  * the publisher/train budget for the profile arm (60 s input, ready+60,
    hard 70) and the ``--b7_profile`` flag,
  * the independent B7-2 switch ``--b7_defer_readbacks`` on the fix-ON arms.

The B1 contract (0.7 train frames/s, window 32, first-update n=1, exact dedup,
vectorized/lockfree off, R4 on, replay off, loss/topology/SH/reset schedule) is
inherited unchanged from the B6 OFF argv; a set of assertions re-checks it.
"""
import argparse
import json
import os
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

PROFILE_TARGET_SEC = 60.0
PROFILE_DEADLINE_SEC = 60.0
PROFILE_HARD_SEC = 70.0
FORMAL_TARGET_SEC = 140.0
FORMAL_DEADLINE_SEC = 160.0
FORMAL_HARD_SEC = 170.0


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _set_flag(argv, flag, value=None):
    return b6._set_flag(argv, flag, value)


def _check_train_contract(train, source_attempt, expected_source_name):
    checks = []

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    value = b6._flag_value
    check('source_attempt', source_attempt.is_dir() and
          source_attempt.name == expected_source_name)
    check('rate_arg', abs(float(value(train, '--train_accept_min_interval_sec'))
                          - 1.0 / 0.7) < 1e-9)
    check('window32', value(train, '--window_size') == '32')
    check('priority1', value(train, '--provider_new_frame_priority_n') == '1')
    check('r4_on', '--tmr_r4_dir' in train)
    check('lockfree_off', '--lockfree_dedup' not in train)
    check('vectorized_off', '--use_vectorized_dedup' not in train)
    check('replay_off', '--history_replay_enabled' not in train)
    check('reset01', value(train, '--opacity_reset_value') == '0.1')
    check('size_prune3000', value(train, '--size_prune_from_iter') == '3000')
    check('aux_skip', value(train, '--aux_depth_unknown_policy') == 'skip')
    check('stop_margin', value(train, '--tmr_stop_margin_sec') == '0.500000000')
    check('calib', value(train, '--calib_yaml') == 'config/pinhole_m3dgr.yaml')
    return checks


def prepare(attempt_root, run_id, seed, fix, kind, profile_dir=None,
            source_attempt=B6_OFF_ATTEMPT):
    """``fix`` in {ON, OFF}; ``kind`` in {profile, formal}."""
    attempt_root = Path(attempt_root).resolve()
    report = b6.prepare(attempt_root, run_id, 'OFF', seed,
                        ROOT / 'train_slam.py', source_attempt=source_attempt,
                        expected_source_name=source_attempt.name)
    commands = _read(attempt_root / 'commands.json')
    run_id = next(iter(commands['train']))
    train = commands['train'][run_id]
    publisher = commands['publisher'][run_id]
    paths = commands['paths'][run_id]

    # The B6 runner's source-run id is the S4 ``ctl_s0``; the B6 attempt's run
    # id is ``b6_p0_off``.  ``b6.prepare`` was called with SOURCE_RUN_ID above
    # set by the caller (module-level), so paths are already rewritten.
    train = _set_flag(train, '--b7_defer_readbacks') if fix == 'ON' else train
    if fix == 'OFF':
        train = [token for token in train if token != '--b7_defer_readbacks']
    plan = _read(paths['release_plan'])
    if kind == 'profile':
        target, deadline, hard = (PROFILE_TARGET_SEC, PROFILE_DEADLINE_SEC,
                                  PROFILE_HARD_SEC)
        publisher = _set_flag(publisher, '--target-progress', '%.1f' % target)
        publisher = _set_flag(publisher, '--deadline-offset-sec', '%.1f' % deadline)
        publisher = _set_flag(publisher, '--hard-limit', '%.1f' % hard)
        train = _set_flag(train, '--b7_profile', str(Path(profile_dir).resolve()))
    else:
        target, deadline, hard = (FORMAL_TARGET_SEC, FORMAL_DEADLINE_SEC,
                                  FORMAL_HARD_SEC)
    plan['target_progress_sec'] = target
    plan['deadline_offset_sec'] = deadline
    plan['hard_limit_sec'] = hard
    plan['run_id'] = run_id
    _write(paths['release_plan'], plan)

    commands['train'][run_id] = train
    commands['publisher'][run_id] = publisher
    commands['schema'] = 'gs-b7-commands-v1'
    commands['b7'] = dict(fix=fix, kind=kind, profile_dir=profile_dir,
                          budget=dict(target_sec=target,
                                      deadline_offset_sec=deadline,
                                      hard_limit_sec=hard))
    _write(attempt_root / 'commands.json', commands)

    checks = _check_train_contract(train, source_attempt, source_attempt.name)
    if fix == 'ON':
        checks.append(dict(name='fix_on_flag', ok='--b7_defer_readbacks' in train))
    else:
        checks.append(dict(name='fix_off_absent', ok='--b7_defer_readbacks' not in train))
    checks.append(dict(name='budget_target',
                       ok=b6._flag_value(publisher, '--target-progress') == '%.1f' % target))
    checks.append(dict(name='budget_deadline',
                       ok=b6._flag_value(publisher, '--deadline-offset-sec') == '%.1f' % deadline))
    checks.append(dict(name='budget_hard',
                       ok=b6._flag_value(publisher, '--hard-limit') == '%.1f' % hard))
    checks.append(dict(name='plan_budget',
                       ok=(float(plan['target_progress_sec']) == target
                           and float(plan['deadline_offset_sec']) == deadline
                           and float(plan['hard_limit_sec']) == hard)))
    if not all(c['ok'] for c in checks):
        raise SystemExit('GS-B7 prepare checks failed: %s'
                         % [c['name'] for c in checks if not c['ok']])
    report = dict(report)
    report['b6_checks'] = report.get('checks')
    report.update(schema='gs-b7-prepare-v1', fix=fix, kind=kind,
                  source_attempt=str(source_attempt), checks=checks)
    _write(attempt_root / 'prepare.json', report)
    actual = ['# publisher', ' '.join(publisher), '', '# train', ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    return report


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    commands = _read(attempt_root / 'commands.json')
    kind = (commands.get('b7') or {}).get('kind', 'formal')
    if kind == 'profile':
        b6.TARGET_SEC = PROFILE_TARGET_SEC
        b6.DEADLINE_OFFSET_SEC = PROFILE_DEADLINE_SEC
        b6.HARD_LIMIT_SEC = PROFILE_HARD_SEC
    else:
        b6.TARGET_SEC = FORMAL_TARGET_SEC
        b6.DEADLINE_OFFSET_SEC = FORMAL_DEADLINE_SEC
        b6.HARD_LIMIT_SEC = FORMAL_HARD_SEC
    result = b6.run(attempt_root)
    payload = _read(attempt_root / 'run_result.json')
    payload['schema'] = 'gs-b7-run-v1'
    payload['b7'] = commands.get('b7')
    payload['fix'] = (commands.get('b7') or {}).get('fix')
    payload['kind'] = kind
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
    parser.add_argument('--fix', choices=('ON', 'OFF'))
    parser.add_argument('--kind', choices=('profile', 'formal'), default='formal')
    parser.add_argument('--profile-dir')
    parser.add_argument('--source-attempt', default=str(B6_OFF_ATTEMPT))
    args = parser.parse_args(argv)
    # ``b6.prepare`` rewrites tokens equal to its SOURCE_RUN_ID; the B6 OFF
    # attempt's run id is fixed, so bind it before prepare.
    source_attempt = Path(args.source_attempt)
    if source_attempt.name == B6_OFF_ATTEMPT.name:
        b6.SOURCE_RUN_ID = B6_OFF_RUN_ID
        b6.SOURCE_ATTEMPT = B6_OFF_ATTEMPT
    if args.mode == 'prepare':
        if not args.run_id or args.seed is None or not args.fix:
            raise SystemExit('--run-id, --seed and --fix are required for prepare')
        report = prepare(args.attempt_root, args.run_id, args.seed, args.fix,
                         args.kind, profile_dir=args.profile_dir,
                         source_attempt=source_attempt)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    result = run(args.attempt_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
