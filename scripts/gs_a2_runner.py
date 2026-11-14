#!/usr/bin/env python3
"""GS-A2 online thin entry over the frozen B11 B1/B11 configuration.

Four arms C / S / M / M+F, each an independent from-scratch online run on the
same seed 0 and the same frozen B11 inputs.  The thin entry only adds the A2
flags to the B11 structured argv; every other switch, the budget, the replay
pool and the frozen input paths are inherited unchanged:

  C   : no A2 flag (identical B11 behaviour, control for this round)
  S   : --gs_a2_scale_clamp
  M   : --gs_a2_mask_enabled --gs_a2_detection_cache <path>
  MF  : M plus --gs_a2_source_filter

The entry never edits the B8/B11 frozen trees; the A2 training source lives in
``output/stage_sota/gs_a2/source/repo`` (a B8 clone carrying only the A2 modules
and flags above, default OFF elsewhere).
"""
import argparse
import json
import sys
import time
from pathlib import Path

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A2_ROOT = WORKTREE / 'output/stage_sota/gs_a2'
A2_SOURCE = A2_ROOT / 'source/repo'
B11_ATTEMPT = (WORKTREE / 'output/s6/gs_host_b11/runs/seed0_on/attempts/'
               'attempt_20261104T060200Z_b11_s0_on')
B11_RUN_ID = 'b11_s0_on'
DETECTIONS_PATH = A2_ROOT / 'prepare/semantic_detections.json'
TARGET_SEC = 140.0
DEADLINE_OFFSET_SEC = 160.0
HARD_LIMIT_SEC = 170.0
ARMS = ('C', 'S', 'M', 'MF')

sys.path[:0] = [str(A2_SOURCE), str(A2_SOURCE / 'scripts'),
                str(WORKTREE / 'scripts')]
import gs_b6_runner as b6  # noqa: E402  (the A2-source copy; ROOT=A2_SOURCE)


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _flag(argv, name):
    return argv[argv.index(name) + 1] if name in argv else None


def _set(argv, name, value=None):
    argv = list(argv)
    if name in argv:
        if value is None:
            return argv
        argv[argv.index(name) + 1] = str(value)
        return argv
    argv.append(name)
    if value is not None:
        argv.append(str(value))
    return argv


def _drop(argv, *names):
    out = []
    skip = False
    for token in argv:
        if skip:
            skip = False
            continue
        if token in names:
            skip = True
            continue
        out.append(token)
    return out


ARM_FLAGS = {
    'C': (),
    'S': ('--gs_a2_scale_clamp',),
    'M': ('--gs_a2_mask_enabled',),
    'MF': ('--gs_a2_mask_enabled', '--gs_a2_source_filter'),
}


def prepare(attempt_root, run_id, arm):
    if arm not in ARMS:
        raise SystemExit('A2 arm must be one of %s' % (ARMS,))
    attempt_root = Path(attempt_root).resolve()
    seed = 0
    b6.SOURCE_RUN_ID = B11_RUN_ID
    b6.SOURCE_ATTEMPT = B11_ATTEMPT
    b6.TARGET_SEC = TARGET_SEC
    b6.DEADLINE_OFFSET_SEC = DEADLINE_OFFSET_SEC
    b6.HARD_LIMIT_SEC = HARD_LIMIT_SEC
    report = b6.prepare(
        attempt_root, run_id, 'ON', seed,
        train_script=str(A2_SOURCE / 'train_slam.py'),
        source_attempt=B11_ATTEMPT,
        expected_source_name=B11_ATTEMPT.name)
    commands = _read(attempt_root / 'commands.json')
    rid = next(iter(commands['train']))
    train = list(commands['train'][rid])
    publisher = list(commands['publisher'][rid])
    paths = commands['paths'][rid]

    if arm == 'C':
        train = _drop(train, '--gs_a2_scale_clamp', '--gs_a2_mask_enabled',
                      '--gs_a2_detection_cache', '--gs_a2_source_filter')
    else:
        for flag in ARM_FLAGS[arm]:
            train = _set(train, flag)
        train = _set(train, '--gs_a2_detection_cache', str(DETECTIONS_PATH))

    # GS-A2 checks evaluated on the final argv (b6's own checks live above).
    checks = []
    for flag, present in [
            ('--gs_a2_scale_clamp', '--gs_a2_scale_clamp' in train),
            ('--gs_a2_mask_enabled', '--gs_a2_mask_enabled' in train),
            ('--gs_a2_source_filter', '--gs_a2_source_filter' in train)]:
        want = flag in ARM_FLAGS[arm]
        checks.append(dict(name='a2_%s_presence' % flag.lstrip('-'),
                           ok=(want == present), want=want, present=present))
    checks.append(dict(name='a2_c_has_no_flags', ok=(arm != 'C' or
                   not any(f in train for f in ('--gs_a2_scale_clamp',
                                                '--gs_a2_mask_enabled',
                                                '--gs_a2_source_filter')))))
    checks.append(dict(name='a2_mask_cache_path',
                       ok=arm == 'C' or str(_flag(train, '--gs_a2_detection_cache'))
                       == str(DETECTIONS_PATH),
                       path=str(DETECTIONS_PATH)))
    checks.append(dict(name='a2_replay_on', ok='--history_replay_enabled' in train))
    checks.append(dict(name='a2_lockfree_on', ok='--lockfree_dedup' in train))
    checks.append(dict(name='a2_b8_light_on', ok='--b8_light_r4_audit' in train))
    checks.append(dict(name='a2_interval_160', ok=_flag(train, '--densification_interval') == '160'))
    checks.append(dict(name='a2_reset_size_4800',
                       ok=_flag(train, '--opacity_reset_interval') == '4800'
                       and _flag(train, '--size_prune_from_iter') == '4800'))
    checks.append(dict(name='a2_seed0', ok=_flag(train, '--seed') == '0'))
    checks.append(dict(name='a2_rate_arg', ok=_flag(train, '--train_accept_min_interval_sec')
                       == '1.4285714286'))
    checks.append(dict(name='a2_train_script_is_a2_source',
                       ok=_flag_train_script_is_a2(train)))
    if arm in ('M', 'MF') and not DETECTIONS_PATH.is_file():
        checks.append(dict(name='a2_detection_cache_exists', ok=False,
                           path=str(DETECTIONS_PATH)))
    failed = [c['name'] for c in checks if not c.get('ok')]
    if failed:
        raise SystemExit('GS-A2 prepare checks failed: %s' % failed)

    commands['train'][rid] = train
    commands['schema'] = 'gs-a2-commands-v1'
    commands['arm'] = arm
    commands['global_seed'] = seed
    commands['a2'] = dict(
        arm=arm, global_seed=seed,
        flags=list(ARM_FLAGS[arm]),
        detection_cache=str(DETECTIONS_PATH),
        source=[('B11 attempt', str(B11_ATTEMPT)),
                ('A2 source', str(A2_SOURCE))],
        budget=dict(target_sec=TARGET_SEC, deadline_offset_sec=DEADLINE_OFFSET_SEC,
                    hard_limit_sec=HARD_LIMIT_SEC, stop_margin_sec=0.5),
        forbidden=dict(profile=False, defer_readbacks=False,
                       slam_densify_defaults=False,
                       scale_on_non_s=(arm != 'S' and arm != 'C')),
        checks=checks)
    _write(attempt_root / 'commands.json', commands)

    report = dict(report)
    report.update(schema='gs-a2-prepare-v1', arm=arm, global_seed=seed,
                  checks=report.get('checks') or [], a2=commands['a2'],
                  commands=commands)
    _write(attempt_root / 'prepare.json', report)
    actual = ['# publisher', ' '.join(publisher), '', '# train',
              ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    return report


def _flag_train_script_is_a2(train):
    token = next((t for t in train if t.endswith('train_slam.py')), None)
    return bool(token) and str(Path(token).resolve()) == str(A2_SOURCE / 'train_slam.py')


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    started_wall = time.time()
    result = b6.run(attempt_root)
    payload = _read(attempt_root / 'run_result.json')
    commands = _read(attempt_root / 'commands.json')
    payload['schema'] = 'gs-a2-run-v1'
    payload['a2'] = commands.get('a2')
    payload['arm'] = commands.get('arm')
    payload['global_seed'] = int(commands.get('global_seed'))
    payload['recorded_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    payload['entry_wall_sec'] = round(time.time() - started_wall, 3)
    _write(attempt_root / 'run_result.json', payload)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'run'))
    parser.add_argument('--attempt-root', required=True)
    parser.add_argument('--run-id')
    parser.add_argument('--arm', choices=ARMS)
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        if not args.run_id or not args.arm:
            raise SystemExit('--run-id and --arm are required for prepare')
        report = prepare(args.attempt_root, args.run_id, args.arm)
        print(json.dumps(dict(ok=True, arm=args.arm, run_id=args.run_id,
                              a2=report.get('a2')), indent=2, sort_keys=True))
        return 0
    result = run(args.attempt_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if str(result.get('status')) == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
