#!/usr/bin/env python3
"""GS-B11 thin entry: B10 fast configuration + existing K32 history replay.

Inherits the reviewed B10 entry unchanged (B8 dual switches + lockfree +
densify interval 160 + opacity reset / size prune 4800) and only adds the four
*existing* B5/B6 replay keys to the structured train argv:

  * ``--history_replay_enabled`` (store_true, default False),
  * ``--history_replay_probability 0.3`` (default 0.3),
  * ``--history_replay_capacity 32`` (default 32, the K used by B5/B6),
  * ``--history_replay_log <run_dir>/history_replay_log.csv``.

The replay policy, representative pool, uniform sampling and pose maintenance
are the frozen B5/B6 implementation; nothing is rewritten and no new training
switch is added.  The B8 OFF arms remain the promotion reference and the B10
ON arms are the replay-off incremental reference; neither is rerun here.
"""
import argparse
import ast
import json
import sys
import time
from pathlib import Path

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
B8_SOURCE = WORKTREE / 'output/s6/gs_host_b8/source/repo'
B10_ROOT = WORKTREE / 'output/s6/gs_host_b10'

sys.path[:0] = [str(WORKTREE / 'scripts'), str(B8_SOURCE),
                str(B8_SOURCE / 'scripts')]
import gs_b10_runner as b10  # noqa: E402

REPLAY_ENABLED = True
REPLAY_PROBABILITY = 0.3
REPLAY_CAPACITY = 32
REPLAY_FLAGS = ('--history_replay_enabled', '--history_replay_probability',
                '--history_replay_capacity', '--history_replay_log')
TARGET_SEC = b10.TARGET_SEC
DEADLINE_OFFSET_SEC = b10.DEADLINE_OFFSET_SEC
HARD_LIMIT_SEC = b10.HARD_LIMIT_SEC
STOP_MARGIN_SEC = 0.5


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


def _remove_flag(argv, *names):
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


def _declarations():
    """Static declarations of the existing replay keys in frozen train_slam."""
    tree = ast.parse((B8_SOURCE / 'train_slam.py').read_text())
    declarations = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute)
                and func.attr == 'add_argument'):
            continue
        constants = [arg.value for arg in node.args
                     if isinstance(arg, ast.Constant)]
        for name in REPLAY_FLAGS:
            if name not in constants:
                continue
            keywords = {kw.arg: kw.value for kw in node.keywords}

            def literal(value):
                try:
                    return ast.literal_eval(value)
                except (ValueError, SyntaxError):
                    return ast.unparse(value)

            declarations[name] = dict(
                line=node.lineno,
                action=literal(keywords['action'])
                if 'action' in keywords else None,
                type=(ast.unparse(keywords['type']) if 'type' in keywords
                      else None),
                default=(ast.unparse(keywords['default'])
                         if 'default' in keywords else None))
    return declarations


def _config_writer_check():
    """slam_cfg.json is ``dict(vars(slam_args))`` (plus calibration/optim)."""
    source = (B8_SOURCE / 'utils/calib_utils.py').read_text()
    payload_ok = 'payload = dict(slam_args_vars)' in source
    train = (B8_SOURCE / 'train_slam.py').read_text()
    writer_ok = ("build_slam_cfg_payload(" in train
                 and "'slam_cfg.json'" in train)
    return dict(
        writer='utils/calib_utils.build_slam_cfg_payload -> dict(vars(slam_args))',
        payload_from_vars=bool(payload_ok),
        train_writes_slam_cfg=bool(writer_ok),
        note='no replay alias; the four parsed attributes are persisted as-is')


def _replay_check(argv):
    """Offline argv -> declaration check; no online run."""
    decl = _declarations()
    checks = {}
    for name in REPLAY_FLAGS:
        item = decl.get(name)
        checks[name] = dict(declaration=item,
                            argv_present=name in argv)
    return dict(
        declarations=checks,
        all_declared=bool(all(decl.get(name) for name in REPLAY_FLAGS)),
        enabled_action=bool(decl.get('--history_replay_enabled', {}).get(
            'action') == 'store_true'),
        enabled_default_false=bool(decl.get('--history_replay_enabled', {}).get(
            'default') == 'False'),
        probability_type=decl.get('--history_replay_probability', {}).get('type'),
        probability_default=decl.get(
            '--history_replay_probability', {}).get('default'),
        capacity_type=decl.get('--history_replay_capacity', {}).get('type'),
        capacity_default=decl.get(
            '--history_replay_capacity', {}).get('default'),
        writer=_config_writer_check(),
        method='offline frozen-source AST declaration + config-writer check; '
               'actual runtime cfg is re-read after the run')


def _runtime_replay_state(attempt_root):
    """Post-run read of the persisted effective cfg and pool summary."""
    attempt_root = Path(attempt_root).resolve()
    run_dirs = [p for p in attempt_root.iterdir()
                if p.is_dir() and (p / 'model/slam_cfg.json').exists()]
    if len(run_dirs) != 1:
        return dict(available=False, reason='run_dir_not_found')
    run_dir = run_dirs[0]
    cfg = _read(run_dir / 'model/slam_cfg.json')
    summary_path = run_dir / 'model/history_replay_summary.json'
    log_path = run_dir / 'history_replay_log.csv'
    summary = _read(summary_path) if summary_path.exists() else None
    pool = (summary or {}).get('pool') or {}
    return dict(
        available=True,
        run_dir=str(run_dir),
        cfg=dict(enabled=cfg.get('history_replay_enabled'),
                 probability=cfg.get('history_replay_probability'),
                 capacity=cfg.get('history_replay_capacity'),
                 log=cfg.get('history_replay_log'),
                 history_replay_every=cfg.get('history_replay_every'),
                 seed=cfg.get('seed')),
        log_exists=bool(log_path.exists()),
        summary_exists=bool(summary_path.exists()),
        seed_streams=(summary or {}).get('seed'),
        pool_capacity=pool.get('capacity'),
        pool_final_size=pool.get('final_pool_size'),
        pool_stats=pool.get('stats'),
        capacity_ok=bool(pool.get('capacity', 0) <= REPLAY_CAPACITY),
        cfg_ok=bool(cfg.get('history_replay_enabled') is True
                    and abs(float(cfg.get('history_replay_probability') or 0)
                            - REPLAY_PROBABILITY) < 1e-12
                    and int(cfg.get('history_replay_capacity') or 0)
                    == REPLAY_CAPACITY
                    and int(cfg.get('history_replay_every') or 0) == 0),
        log_matches_cfg=bool(str(cfg.get('history_replay_log') or '')
                             == str(log_path)))


def prepare(attempt_root, run_id, seed):
    attempt_root = Path(attempt_root).resolve()
    seed = int(seed)
    # B10 prepare binds the frozen B8 source, sets the fast config and checks
    # the reviewed B8 OFF arm for this seed.
    report = b10.prepare(attempt_root, run_id, seed)

    commands = _read(attempt_root / 'commands.json')
    run_id = next(iter(commands['train']))
    run_dir = Path(commands['paths'][run_id]['run_dir'])
    log_path = run_dir / 'history_replay_log.csv'
    train = list(commands['train'][run_id])
    train = _remove_flag(train, *REPLAY_FLAGS)
    train = _set(train, '--history_replay_enabled')
    train = _set(train, '--history_replay_probability',
                 '%.12g' % REPLAY_PROBABILITY)
    train = _set(train, '--history_replay_capacity', str(REPLAY_CAPACITY))
    train = _set(train, '--history_replay_log', str(log_path))

    replay = _replay_check(train)
    checks = list(report.get('checks') or [])

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    check('replay_flags_once',
          all(train.count(name) == 1 for name in REPLAY_FLAGS))
    check('replay_enabled_argv', '--history_replay_enabled' in train)
    check('replay_probability_argv',
          abs(float(_flag(train, '--history_replay_probability'))
              - REPLAY_PROBABILITY) < 1e-12)
    check('replay_capacity_argv',
          int(_flag(train, '--history_replay_capacity')) == REPLAY_CAPACITY)
    check('replay_log_argv',
          _flag(train, '--history_replay_log') == str(log_path))
    check('replay_declarations', replay['all_declared'] is True)
    check('replay_enabled_store_true', replay['enabled_action'] is True)
    check('replay_enabled_default_off',
          replay['enabled_default_false'] is True)
    check('replay_probability_type', replay['probability_type'] == 'float')
    check('replay_capacity_type', replay['capacity_type'] == 'int')
    check('replay_capacity_default32', replay['capacity_default'] == '32')
    check('cfg_writer_from_vars',
          replay['writer']['payload_from_vars'] is True
          and replay['writer']['train_writes_slam_cfg'] is True)
    check('no_history_replay_every', '--history_replay_every' not in train)
    check('no_offline_replay_dir', '--offline_replay_dir' not in train)
    check('b10_maintenance_kept',
          _flag(train, '--densification_interval') == '160'
          and _flag(train, '--opacity_reset_interval') == '4800'
          and _flag(train, '--size_prune_from_iter') == '4800'
          and _flag(train, '--opacity_reset_value') == '0.1')
    check('b8_flags_on',
          all(name in train for name in (
              '--lockfree_dedup', '--b8_unlock_lockfree_r4',
              '--b8_light_r4_audit')))
    check('b7_off', '--b7_profile' not in train
          and '--b7_defer_readbacks' not in train)
    check('seed', _flag(train, '--seed') == str(seed))
    check('replay_off_arm_seed0', _flag(train, '--seed') == '0'
          or _flag(train, '--seed') == '1')

    deduped = {}
    for item in checks:
        deduped[item['name']] = item
    checks = list(deduped.values())
    if not all(item['ok'] for item in checks):
        raise SystemExit('GS-B11 prepare checks failed: %s'
                         % [item['name'] for item in checks if not item['ok']])

    commands['train'][run_id] = train
    commands['paths'][run_id]['history_replay_log'] = str(log_path)
    commands['schema'] = 'gs-b11-commands-v1'
    commands['arm'] = 'ON'
    commands['global_seed'] = seed
    commands['b11'] = dict(
        arm='ON', global_seed=seed,
        inherited='B10 thin entry over the B8 frozen source; also reuses the '
                  'reviewed B8 OFF arm and the B10 ON arm as references',
        replay=dict(
            enabled=True, probability=REPLAY_PROBABILITY,
            capacity=REPLAY_CAPACITY, log=str(log_path),
            p_stream_seed=seed, u_stream_seed=seed + 1,
            source='frozen B5/B6 RepresentativeReplayPool + BudgetAllocator',
            semantics='off-window accepted-train representative pool, uniform '
                      'sample by u draw, original pose maintained',
            flags=list(REPLAY_FLAGS)),
        check=replay,
        budget=dict(target_sec=TARGET_SEC,
                    deadline_offset_sec=DEADLINE_OFFSET_SEC,
                    hard_limit_sec=HARD_LIMIT_SEC,
                    stop_margin_sec=STOP_MARGIN_SEC),
        forbidden=dict(profile=False, defer_readbacks=False,
                       history_replay_every=False,
                       offline_replay=False, slam_densify_defaults=False),
        references=dict(promotion='B8 OFF same seed (reviewed, cross-round)',
                        incremental='B10 ON same seed (replay off)'))
    _write(attempt_root / 'commands.json', commands)

    report = dict(report)
    report.update(schema='gs-b11-prepare-v1', arm='ON', global_seed=seed,
                  checks=checks, b11=commands['b11'], replay_check=replay,
                  commands=commands,
                  inherited_checks_note=(
                      'B8/B9/B10 inherited checks were evaluated before the '
                      'B11 replay keys were appended; the final `checks` list '
                      'is evaluated on the actual B11 train argv.'))
    _write(attempt_root / 'prepare.json', report)
    actual = ['# publisher',
              ' '.join(commands['publisher'][run_id]), '',
              '# train', ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    return report


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    result = b10.run(attempt_root)
    payload = _read(attempt_root / 'run_result.json')
    commands = _read(attempt_root / 'commands.json')
    runtime = _runtime_replay_state(attempt_root)
    checks = dict(
        replay_cfg=runtime.get('cfg_ok') is True,
        replay_pool_capacity=runtime.get('capacity_ok') is True,
        replay_log_present=runtime.get('log_exists') is True,
        replay_summary_present=runtime.get('summary_exists') is True,
        replay_log_matches_cfg=runtime.get('log_matches_cfg') is True)
    payload['schema'] = 'gs-b11-run-v1'
    payload['b11'] = commands.get('b11')
    payload['b11_runtime'] = runtime
    payload['b11_checks'] = checks
    payload['arm'] = 'ON'
    payload['global_seed'] = int(commands.get('global_seed'))
    payload['recorded_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    if not all(checks.values()):
        payload['status'] = 'replay_check_failed'
    _write(attempt_root / 'run_result.json', payload)
    if not all(checks.values()):
        return dict(status='replay_check_failed', checks=checks,
                    runtime=runtime)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'run'))
    parser.add_argument('--attempt-root', required=True)
    parser.add_argument('--run-id')
    parser.add_argument('--seed', type=int)
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        if not args.run_id or args.seed is None:
            raise SystemExit('--run-id and --seed are required for prepare')
        report = prepare(args.attempt_root, args.run_id, args.seed)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    result = run(args.attempt_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
