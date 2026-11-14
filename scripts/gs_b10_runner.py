#!/usr/bin/env python3
"""GS-B10 thin entry: B9 config with the 3000 maintenance node moved to 4800.

Inherits the reviewed B9 entry (B8 dual switches + lockfree + densify interval
160) and only adds two *existing* keys to the structured train argv:
  * ``--opacity_reset_interval 4800`` (``OptimizationParams``, default 3000),
  * ``--size_prune_from_iter 4800`` (``train_slam.py`` slam arg, default 3000).

No training source is modified, no new switch is introduced, the B8 frozen copy
is reused as-is, and the B8 OFF arms remain the cross-round control.  OFF is
never launched here.
"""
import argparse
import ast
import json
import sys
import time
from pathlib import Path

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
B8_SOURCE = WORKTREE / 'output/s6/gs_host_b8/source/repo'

# Import the reviewed B9 thin entry, which itself imports the frozen B8 entry.
sys.path[:0] = [str(B8_SOURCE), str(B8_SOURCE / 'scripts')]
import gs_b9_runner as b9  # noqa: E402

DENSIFY_INTERVAL = 160
OPACITY_RESET_INTERVAL = 4800
SIZE_PRUNE_FROM_ITER = 4800
TARGET_SEC = b9.TARGET_SEC
DEADLINE_OFFSET_SEC = b9.DEADLINE_OFFSET_SEC
HARD_LIMIT_SEC = b9.HARD_LIMIT_SEC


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


def _remove_flag(argv, *names):
    """Remove flags together with the following value token (if any)."""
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


def _maintenance_check(train):
    """Offline wiring proof for both maintenance keys; no online run.

    ``opacity_reset_interval`` is parsed by the real ``OptimizationParams``
    group.  ``size_prune_from_iter`` is a ``train_slam.py`` slam arg; because
    importing train_slam would pull torch/ROS, its declaration/type is read
    from the frozen source AST and post-parse assignments are checked
    statically.
    """
    import argparse as _argparse
    from arguments import OptimizationParams

    guard = _argparse.ArgumentParser()
    opt_group = OptimizationParams(guard)
    parsed = guard.parse_args(
        ['--opacity_reset_interval', str(OPACITY_RESET_INTERVAL)])
    opacity_effective = int(opt_group.extract(parsed).opacity_reset_interval)

    train_slam = (B8_SOURCE / 'train_slam.py').read_text()
    lines = train_slam.splitlines()
    tree = ast.parse(train_slam)

    size_decl = None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute)
                and func.attr == 'add_argument'):
            continue
        constants = [arg.value for arg in node.args
                     if isinstance(arg, ast.Constant)]
        if '--size_prune_from_iter' not in constants:
            continue
        keywords = {kw.arg: kw.value for kw in node.keywords}
        size_decl = dict(
            line=node.lineno,
            type=ast.unparse(keywords['type']) if 'type' in keywords else None,
            default=ast.unparse(keywords['default'])
            if 'default' in keywords else None)

    def post_parse_assignments(needle):
        found = []
        for index, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith('#'):
                continue
            for prefix in ('args.' + needle, 'opt.' + needle,
                           'slam_args.' + needle):
                if stripped.startswith(prefix) and '=' in stripped:
                    found.append(dict(line=index, text=stripped))
        return found

    opacity_assign = post_parse_assignments('opacity_reset_interval')
    size_assign = post_parse_assignments('size_prune_from_iter')

    size_usage = [dict(line=index, text=line.strip())
                  for index, line in enumerate(lines, start=1)
                  if 'slam_args.size_prune_from_iter' in line]
    opacity_usage = [dict(line=index, text=line.strip())
                     for index, line in enumerate(lines, start=1)
                     if 'opt.opacity_reset_interval' in line]

    return dict(
        opacity=dict(
            parser_flag='--opacity_reset_interval',
            argv_value=OPACITY_RESET_INTERVAL,
            parser_effective=opacity_effective,
            parser_ok=bool(opacity_effective == OPACITY_RESET_INTERVAL),
            default=3000,
            post_parse_assignments=opacity_assign,
            no_post_parse_override=bool(not opacity_assign),
            usage=opacity_usage,
            slam_densify_defaults_touches=False),
        size_prune=dict(
            parser_flag='--size_prune_from_iter',
            argv_value=SIZE_PRUNE_FROM_ITER,
            declaration=size_decl,
            declaration_ok=bool(size_decl
                                and size_decl['type'] == 'int'
                                and size_decl['default'] == '3000'),
            post_parse_assignments=size_assign,
            no_post_parse_override=bool(not size_assign),
            usage=size_usage,
            slam_densify_defaults_touches=False),
        slam_densify_defaults_present=('--slam_densify_defaults' in train),
        method=('offline OptimizationParams parse (opacity) + frozen-source AST '
                'declaration/assignment check (size_prune); no online run'),
    )


def prepare(attempt_root, run_id, seed, reuse_off=None):
    attempt_root = Path(attempt_root).resolve()
    seed = int(seed)
    # B9 prepare already binds the B8 frozen source, sets interval 160 and
    # validates the reviewed B8 OFF arm for this seed.
    report = b9.prepare(attempt_root, run_id, seed, reuse_off=reuse_off)

    commands = _read(attempt_root / 'commands.json')
    run_id = next(iter(commands['train']))
    train = list(commands['train'][run_id])
    train = _drop(train, '--slam_densify_defaults')
    train = _remove_flag(train, '--opacity_reset_interval',
                         '--size_prune_from_iter')
    train = _set(train, '--densification_interval', DENSIFY_INTERVAL)
    train = _set(train, '--opacity_reset_interval', OPACITY_RESET_INTERVAL)
    train = _set(train, '--size_prune_from_iter', SIZE_PRUNE_FROM_ITER)

    maintenance = _maintenance_check(train)
    checks = list(report.get('checks') or [])

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    off_cfg = b9._off_config(seed)
    check('interval_argv', _flag(train, '--densification_interval') == '160')
    check('opacity_reset_argv',
          _flag(train, '--opacity_reset_interval') == str(OPACITY_RESET_INTERVAL))
    check('size_prune_argv',
          _flag(train, '--size_prune_from_iter') == str(SIZE_PRUNE_FROM_ITER))
    check('maintenance_flags_once',
          train.count('--size_prune_from_iter') == 1
          and train.count('--opacity_reset_interval') == 1
          and train.count('--densification_interval') == 1)
    check('opacity_parser_effective',
          maintenance['opacity']['parser_ok'] is True)
    check('opacity_no_post_parse_override',
          maintenance['opacity']['no_post_parse_override'] is True)
    check('size_prune_declaration',
          maintenance['size_prune']['declaration_ok'] is True)
    check('size_prune_no_post_parse_override',
          maintenance['size_prune']['no_post_parse_override'] is True)
    check('no_slam_densify_defaults', '--slam_densify_defaults' not in train)
    check('b8_flags_on',
          all(name in train for name in (
              '--lockfree_dedup', '--b8_unlock_lockfree_r4',
              '--b8_light_r4_audit')))
    check('reuse_b8_off_config_opacity_3000',
          off_cfg['optimization']['opacity_reset_interval'] == 3000)
    check('reuse_b8_off_config_size_prune_3000',
          off_cfg.get('size_prune_from_iter') == 3000)
    check('reuse_b8_off_config_interval_100',
          off_cfg['optimization']['densification_interval'] == 100)
    check('reset_value_unchanged',
          _flag(train, '--opacity_reset_value') == '0.1')
    # B9 appended its own copies of a few names; keep the last (B10-final) entry.
    deduped = {}
    for item in checks:
        deduped[item['name']] = item
    checks = list(deduped.values())
    if not all(item['ok'] for item in checks):
        raise SystemExit('GS-B10 prepare checks failed: %s'
                         % [item['name'] for item in checks if not item['ok']])

    commands['train'][run_id] = train
    commands['schema'] = 'gs-b10-commands-v1'
    commands['arm'] = 'ON'
    commands['global_seed'] = seed
    commands['b10'] = dict(
        arm='ON', global_seed=seed,
        densification_interval=DENSIFY_INTERVAL,
        opacity_reset_interval=OPACITY_RESET_INTERVAL,
        size_prune_from_iter=SIZE_PRUNE_FROM_ITER,
        keys=dict(densification='--densification_interval',
                  opacity_reset='--opacity_reset_interval',
                  size_prune='--size_prune_from_iter'),
        inherited='B9 thin entry over the B8 frozen source; cross-round OFF',
        reused_off=str(b9.REUSE_OFF[seed]),
        budget=dict(target_sec=TARGET_SEC,
                    deadline_offset_sec=DEADLINE_OFFSET_SEC,
                    hard_limit_sec=HARD_LIMIT_SEC, stop_margin_sec=0.5),
        maintenance_check=maintenance,
        forbidden=dict(profile=False, defer_readbacks=False,
                       history_replay=False, slam_densify_defaults=False),
    )
    _write(attempt_root / 'commands.json', commands)

    report = dict(report)
    report.update(
        schema='gs-b10-prepare-v1', arm='ON', global_seed=seed,
        checks=checks, b10=commands['b10'],
        maintenance_check=maintenance, commands=commands,
        inherited_checks_note=(
            'The B8/B9 inherited check lists were evaluated on the source argv '
            'before the B10 maintenance overrides; the final `checks` list is '
            'evaluated on the actual B10 train argv.'))
    _write(attempt_root / 'prepare.json', report)
    publisher = list(commands['publisher'][run_id])
    actual = ['# publisher', ' '.join(publisher), '', '# train', ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    return report


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    result = b9.run(attempt_root)
    payload = _read(attempt_root / 'run_result.json')
    commands = _read(attempt_root / 'commands.json')
    payload['schema'] = 'gs-b10-run-v1'
    payload['b10'] = commands.get('b10')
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
