#!/usr/bin/env python3
"""GS-A3 online thin entry over the frozen B11 configuration.

Exactly three independent from-scratch arms, all seed 1:

  C1 : no A3 flag (identical B11 behaviour, control for this round)
  S1 : --gs_a3_scale_clamp
  MF : S1 + --gs_a3_mask_enabled --gs_a3_source_filter
       (plus the frozen A2 detection cache and fixed40 holdout manifest)

The entry only adds the ordered A3 flags to the B11 structured argv; every
other switch, the budget (140 s target / 160 s deadline / 170 s hard limit),
the replay pool and the frozen input paths are inherited unchanged.  The A3
training source lives in ``output/stage_sota/gs_a3/source/repo`` and keeps all
new features default OFF, so C1 is byte-for-byte the frozen B11 behaviour.
"""
import argparse
import json
import sys
import time
from pathlib import Path

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A3_ROOT = WORKTREE / 'output/stage_sota/gs_a3'
A3_SOURCE = A3_ROOT / 'source/repo'
B11_ATTEMPT = (WORKTREE / 'output/s6/gs_host_b11/runs/seed0_on/attempts/'
               'attempt_20261104T060200Z_b11_s0_on')
B11_RUN_ID = 'b11_s0_on'
DETECTIONS_PATH = (WORKTREE / 'output/stage_sota/gs_a2/prepare/'
                   'semantic_detections.json')
FIXED40_MANIFEST = (WORKTREE / 'output/s6/tmr_preflight/kf_e_execution_prepare/'
                    'reference/fixed40_eval_manifest.json')
TARGET_SEC = 140.0
DEADLINE_OFFSET_SEC = 160.0
HARD_LIMIT_SEC = 170.0
GLOBAL_SEED = 1
ARMS = ('C1', 'S1', 'MF')
RUN_IDS = {'C1': 'a3_c1', 'S1': 'a3_s1', 'MF': 'a3_mf'}

sys.path[:0] = [str(A3_SOURCE), str(A3_SOURCE / 'scripts'),
                str(WORKTREE / 'scripts')]
import gs_b6_runner as b6  # noqa: E402  (the A3-source copy; ROOT=A3_SOURCE)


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


A3_FLAGS = ('--gs_a3_scale_clamp', '--gs_a3_mask_enabled',
            '--gs_a3_source_filter')
ARM_FLAGS = {
    'C1': (),
    'S1': ('--gs_a3_scale_clamp',),
    # The third arm is S1 + MF_fix, not MF_fix in isolation.
    'MF': ('--gs_a3_scale_clamp', '--gs_a3_mask_enabled',
           '--gs_a3_source_filter'),
}


def prepare(attempt_root, run_id, arm):
    if arm not in ARMS:
        raise SystemExit('A3 arm must be one of %s' % (ARMS,))
    attempt_root = Path(attempt_root).resolve()
    b6.SOURCE_RUN_ID = B11_RUN_ID
    b6.SOURCE_ATTEMPT = B11_ATTEMPT
    b6.TARGET_SEC = TARGET_SEC
    b6.DEADLINE_OFFSET_SEC = DEADLINE_OFFSET_SEC
    b6.HARD_LIMIT_SEC = HARD_LIMIT_SEC
    report = b6.prepare(
        attempt_root, run_id, 'ON', GLOBAL_SEED,
        train_script=str(A3_SOURCE / 'train_slam.py'),
        source_attempt=B11_ATTEMPT,
        expected_source_name=B11_ATTEMPT.name)
    commands = _read(attempt_root / 'commands.json')
    rid = next(iter(commands['train']))
    train = list(commands['train'][rid])
    publisher = list(commands['publisher'][rid])
    paths = commands['paths'][rid]

    # Any legacy A2 flag is forbidden in this round; the A3 source also keeps
    # every one of them default OFF.
    train = _drop(train, '--gs_a2_scale_clamp', '--gs_a2_mask_enabled',
                  '--gs_a2_detection_cache', '--gs_a2_source_filter')
    for flag in A3_FLAGS:
        if flag in train:
            train = _drop(train, flag)
    for flag in ARM_FLAGS[arm]:
        train = _set(train, flag)
    if arm == 'MF':
        train = _set(train, '--gs_a3_detection_cache', str(DETECTIONS_PATH))
        train = _set(train, '--gs_a3_fixed40_manifest', str(FIXED40_MANIFEST))

    checks = []

    def check(name, ok, **detail):
        checks.append(dict(name=name, ok=bool(ok), **detail))

    for flag in A3_FLAGS:
        want = flag in ARM_FLAGS[arm]
        present = flag in train
        check('a3_%s_presence' % flag.lstrip('-'), want == present,
              want=want, present=present)
    check('a3_c1_has_no_feature_flags', arm != 'C1' or not any(
        f in train for f in A3_FLAGS))
    check('a3_s1_is_only_scale', arm != 'S1' or (
        '--gs_a3_scale_clamp' in train
        and '--gs_a3_mask_enabled' not in train
        and '--gs_a3_source_filter' not in train))
    check('a3_mf_is_s1_plus_fix', arm != 'MF' or (
        all(f in train for f in A3_FLAGS)))
    for flag in ('--gs_a2_scale_clamp', '--gs_a2_mask_enabled',
                 '--gs_a2_source_filter', '--gs_a2_detection_cache'):
        check('a3_legacy_%s_absent' % flag.lstrip('-'), flag not in train)
    check('a3_seed1', _flag(train, '--seed') == '1',
          seed=_flag(train, '--seed'))
    check('a3_replay_on', '--history_replay_enabled' in train)
    check('a3_lockfree_on', '--lockfree_dedup' in train)
    check('a3_b8_light_on', '--b8_light_r4_audit' in train)
    check('a3_window_32', _flag(train, '--history_replay_capacity') == '32')
    check('a3_interval_160',
          _flag(train, '--densification_interval') == '160')
    check('a3_reset_size_4800',
          _flag(train, '--opacity_reset_interval') == '4800'
          and _flag(train, '--size_prune_from_iter') == '4800')
    check('a3_rate_arg',
          _flag(train, '--train_accept_min_interval_sec') == '1.4285714286')
    check('a3_train_script_is_a3_source', _train_script_is_a3(train))
    if arm == 'MF':
        check('a3_detection_cache_exists', DETECTIONS_PATH.is_file(),
              path=str(DETECTIONS_PATH))
        check('a3_detection_cache_path',
              str(_flag(train, '--gs_a3_detection_cache')) ==
              str(DETECTIONS_PATH), path=str(DETECTIONS_PATH))
        check('a3_fixed40_manifest_exists', FIXED40_MANIFEST.is_file(),
              path=str(FIXED40_MANIFEST))
        check('a3_fixed40_manifest_path',
              str(_flag(train, '--gs_a3_fixed40_manifest')) ==
              str(FIXED40_MANIFEST), path=str(FIXED40_MANIFEST))
    check('a3_budget', (TARGET_SEC, DEADLINE_OFFSET_SEC, HARD_LIMIT_SEC) ==
          (140.0, 160.0, 170.0))
    failed = [c['name'] for c in checks if not c.get('ok')]
    if failed:
        raise SystemExit('GS-A3 prepare checks failed: %s' % failed)

    commands['train'][rid] = train
    commands['schema'] = 'gs-a3-commands-v1'
    commands['arm'] = arm
    commands['global_seed'] = GLOBAL_SEED
    commands['a3'] = dict(
        arm=arm, run_id=run_id, global_seed=GLOBAL_SEED,
        flags=list(ARM_FLAGS[arm]),
        detection_cache=str(DETECTIONS_PATH),
        fixed40_manifest=str(FIXED40_MANIFEST),
        source=[('B11 attempt', str(B11_ATTEMPT)),
                ('A3 source', str(A3_SOURCE))],
        budget=dict(target_sec=TARGET_SEC,
                    deadline_offset_sec=DEADLINE_OFFSET_SEC,
                    hard_limit_sec=HARD_LIMIT_SEC, stop_margin_sec=0.5),
        fixed_config=dict(window=32, replay_probability=0.3,
                          densification_interval=160,
                          opacity_reset_interval=4800,
                          size_prune_from_iter=4800,
                          train_accept_min_interval_sec=1.4285714286),
        forbidden=dict(profile=False, defer_readbacks=False,
                       slam_densify_defaults=False),
        checks=checks)
    _write(attempt_root / 'commands.json', commands)

    report = dict(report)
    report.update(schema='gs-a3-prepare-v1', arm=arm,
                  global_seed=GLOBAL_SEED,
                  checks=report.get('checks') or [], a3=commands['a3'],
                  commands=commands)
    _write(attempt_root / 'prepare.json', report)
    actual = ['# publisher', ' '.join(publisher), '', '# train',
              ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    return report


def _train_script_is_a3(train):
    token = next((t for t in train if t.endswith('train_slam.py')), None)
    return bool(token) and str(Path(token).resolve()) == str(
        A3_SOURCE / 'train_slam.py')


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    started_wall = time.time()
    result = b6.run(attempt_root)
    payload = _read(attempt_root / 'run_result.json')
    commands = _read(attempt_root / 'commands.json')
    payload['schema'] = 'gs-a3-run-v1'
    payload['a3'] = commands.get('a3')
    payload['arm'] = commands.get('arm')
    payload['global_seed'] = int(commands.get('global_seed'))
    payload['recorded_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ',
                                            time.gmtime())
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
                              a3=report.get('a3')),
                         indent=2, sort_keys=True))
        return 0
    result = run(args.attempt_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if str(result.get('status')) == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
