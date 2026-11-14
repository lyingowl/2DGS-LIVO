#!/usr/bin/env python3
"""GS-B3 online entry for R1 (frozen B1 repeat) and R3 (history replay).

The S4 attempt-level argv remains the source of truth.  Rewrites only the
run/attempt paths, the train script path, and the interval/history flags.
R1 must execute the archived B1 ``train_slam.py`` bytes; R3 executes an
isolated runtime fork (B1 bytes + history-replay patch) so the current
working tree is never overwritten.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_n5_runner as n5  # noqa: E402

SOURCE_ATTEMPT = ROOT / 'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z'
SOURCE_RUN_ID = 'ctl_s0'
MIN_INTERVAL_SEC = 1.0 / 0.7
READY_TIMEOUT_SEC = 120.0
SUBSCRIBER_TIMEOUT_SEC = 60.0
TARGET_SEC = 140.0
DEADLINE_OFFSET_SEC = 160.0
HARD_LIMIT_SEC = 170.0
STOP_MARGIN_SEC = 0.5
B1_SCRIPT_SHA256 = (
    '5b0c7e7c5384260f8a32a6c64c00e7b62e062a7986736ff0089db8bfe9507266')
B1_SCENE_SHA256 = (
    'bb3bb8b7e3cc7b2d5909e2d2f8481c4ab8d8cd8973bd114063a846be5363e43d')
B1_RATE_LIMIT_SHA256 = (
    'ef389e4fc54925ef7e4557e9963d0da74366c8c554bd9897754d5f464e129213')


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _flag_value(argv, flag):
    return argv[argv.index(flag) + 1] if flag in argv else None


def _append_flag(argv, flag, value):
    argv = list(argv)
    if flag in argv:
        argv[argv.index(flag) + 1] = str(value)
    else:
        argv += [flag, str(value)]
    return argv


def _rewrite_argv(argv, old_attempt, old_run_dir, new_attempt, new_run_dir,
                  run_id):
    old_attempt = str(old_attempt)
    old_run_dir = str(old_run_dir)
    new_attempt = str(new_attempt)
    new_run_dir = str(new_run_dir)
    out = []
    for token in argv:
        if token == SOURCE_RUN_ID:
            out.append(run_id)
        elif token.startswith(old_run_dir):
            out.append(new_run_dir + token[len(old_run_dir):])
        elif token.startswith(old_attempt):
            out.append(new_attempt + token[len(old_attempt):])
        else:
            out.append(token)
    return out


def _replace_train_script(argv, script):
    script = str(Path(script).resolve())
    out = list(argv)
    found = False
    for position, token in enumerate(out):
        if token.endswith('/train_slam.py') or token == 'train_slam.py':
            out[position] = script
            found = True
            break
    if not found:
        raise SystemExit('train_slam.py token not found in source train argv')
    return out


def prepare(attempt_root, run_id, train_script, history_prob=None,
            history_log=None, role='R1', source_attempt=SOURCE_ATTEMPT):
    attempt_root = Path(attempt_root).resolve()
    source_attempt = Path(source_attempt).resolve()
    run_dir = attempt_root / run_id
    for sub in ('model', 'ready', 'r4', 'terminal_checkpoint'):
        (run_dir / sub).mkdir(parents=True, exist_ok=True)
    attempt_root.mkdir(parents=True, exist_ok=True)

    source_commands = _read(source_attempt / 'commands.json')
    source_run_dir = source_attempt / SOURCE_RUN_ID
    publisher = _rewrite_argv(source_commands['publisher'][SOURCE_RUN_ID],
                              source_attempt, source_run_dir, attempt_root,
                              run_dir, run_id)
    train = _rewrite_argv(source_commands['train'][SOURCE_RUN_ID],
                          source_attempt, source_run_dir, attempt_root,
                          run_dir, run_id)
    train = _replace_train_script(train, train_script)
    publisher = _append_flag(publisher, '--ready-timeout', '%.1f' % READY_TIMEOUT_SEC)
    publisher = _append_flag(publisher, '--subscriber-timeout', '%.1f' % SUBSCRIBER_TIMEOUT_SEC)
    train = _append_flag(train, '--train_accept_min_interval_sec', '%.10f' % MIN_INTERVAL_SEC)
    if history_prob is not None:
        train = _append_flag(train, '--history_replay_prob', '%.10f' % history_prob)
    if history_log:
        train = _append_flag(train, '--history_replay_log', str(history_log))

    r3 = _read(source_run_dir / 'r3_manifest.json')
    r3['mapping'] = dict(r3.get('mapping') or {})
    r3['mapping']['bag_run_id'] = run_id
    _write(run_dir / 'r3_manifest.json', r3)
    plan = _read(source_run_dir / 'release_plan.json')
    plan['run_id'] = run_id
    plan['prepared_at_unix'] = time.time()
    _write(run_dir / 'release_plan.json', plan)

    commands = {
        'schema': 'gs-b3-commands-v1',
        'dataset': str(ROOT),
        'source_attempt': str(source_attempt),
        'role': role,
        'publisher': {run_id: publisher},
        'train': {run_id: train},
        'paths': {run_id: {
            'run_dir': str(run_dir),
            'model_dir': str(run_dir / 'model'),
            'out_dir': str(run_dir),
            'ready_dir': str(run_dir / 'ready'),
            'r4_dir': str(run_dir / 'r4'),
            'r3_manifest': str(run_dir / 'r3_manifest.json'),
            'bag_provenance': str(run_dir / 'bag_provenance.jsonl'),
            'release_plan': str(run_dir / 'release_plan.json'),
            'config': str(run_dir / 'model/slam_cfg.json'),
            'terminal_checkpoint_dir': str(run_dir / 'terminal_checkpoint'),
        }},
    }
    _write(attempt_root / 'commands.json', commands)

    checks = []
    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))
    cfg = _read(source_run_dir / 'model/slam_cfg.json')
    check('source_attempt_is_s4', source_attempt.name == 'attempt_20261031T141012Z')
    check('r4_on', '--tmr_r4_dir' in train)
    check('lockfree_off', '--lockfree_dedup' not in train)
    check('exact_on_source_config', cfg.get('use_exact_vectorized_dedup') is True)
    check('lockfree_off_source_config', cfg.get('lockfree_dedup') is False)
    check('vectorized_off_source_config', cfg.get('use_vectorized_dedup') is False)
    check('no_loop_dedup', '--loop_dedup' not in train)
    check('no_d3_r3_only_gate', '--tmr_stop_gate_r3_only' not in train)
    check('no_d3_priority_without_r4', '--tmr_provider_priority_without_r4' not in train)
    check('rate_arg', abs(float(_flag_value(train, '--train_accept_min_interval_sec'))
                          - MIN_INTERVAL_SEC) < 1e-9)
    check('budget_target', _flag_value(publisher, '--target-progress') == '140.0')
    check('budget_hard', _flag_value(publisher, '--hard-limit') == '170.0')
    check('budget_deadline', _flag_value(publisher, '--deadline-offset-sec') == '160.0')
    check('ready_timeout', _flag_value(publisher, '--ready-timeout') == '120.0')
    check('normalized_bag_index',
          _flag_value(train, '--pair_live_bag_index') == str(
              ROOT / 'output/s6/tmr_preflight/kf_submit_pilot/inputs/bag_index_normalized.json'))
    check('seed0', _flag_value(train, '--seed') == '0')
    check('window32', _flag_value(train, '--window_size') == '32')
    check('priority1', _flag_value(train, '--provider_new_frame_priority_n') == '1')
    check('aux_skip', _flag_value(train, '--aux_depth_unknown_policy') == 'skip')
    check('reset01', _flag_value(train, '--opacity_reset_value') == '0.1')
    check('size_prune3000', _flag_value(train, '--size_prune_from_iter') == '3000')
    check('p1_calib', _flag_value(train, '--calib_yaml') == 'config/pinhole_m3dgr.yaml')
    check('stop_margin', _flag_value(train, '--tmr_stop_margin_sec') == '0.500000000')
    check('terminal_checkpoint_dir',
          _flag_value(train, '--tmr_terminal_checkpoint_dir') == commands['paths'][run_id]['terminal_checkpoint_dir'])
    check('train_script', _flag_value(train, '--seed') is not None
          and any(token == str(Path(train_script).resolve()) for token in train))
    if role == 'R1':
        check('no_history_prob', '--history_replay_prob' not in train)
        check('b1_script_sha', _sha256(train_script) == B1_SCRIPT_SHA256)
        check('b1_scene_sha', _sha256(ROOT / 'scene/__init__.py') == B1_SCENE_SHA256)
        check('b1_rate_limit_sha',
              _sha256(ROOT / 'scene/train_rate_limit.py') == B1_RATE_LIMIT_SHA256)
    else:
        check('history_prob_0.3',
              abs(float(_flag_value(train, '--history_replay_prob')) - 0.3) < 1e-12)
        check('history_log', _flag_value(train, '--history_replay_log') == str(history_log))
    if not all(c['ok'] for c in checks):
        raise SystemExit('GS-B3 prepare checks failed: %s'
                         % [c['name'] for c in checks if not c['ok']])

    actual = ['# publisher', ' '.join(publisher), '', '# train', ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    report = dict(
        schema='gs-b3-prepare-v1',
        role=role,
        attempt_root=str(attempt_root),
        source_attempt=str(source_attempt),
        source_commands_sha256=_sha256(source_attempt / 'commands.json'),
        source_config_sha256=_sha256(source_run_dir / 'model/slam_cfg.json'),
        source_r3_sha256=_sha256(source_run_dir / 'r3_manifest.json'),
        source_release_plan_sha256=_sha256(source_run_dir / 'release_plan.json'),
        run_id=run_id,
        train_script=str(Path(train_script).resolve()),
        train_script_sha256=_sha256(train_script),
        min_interval_sec=MIN_INTERVAL_SEC,
        history_replay_prob=history_prob,
        history_replay_log=(str(history_log) if history_log else None),
        budget=dict(target_progress_sec=TARGET_SEC,
                    deadline_offset_sec=DEADLINE_OFFSET_SEC,
                    hard_limit_sec=HARD_LIMIT_SEC,
                    stop_margin_sec=STOP_MARGIN_SEC),
        commands=commands,
        checks=checks,
        ok=True,
    )
    _write(attempt_root / 'prepare.json', report)
    return report


def _launch(command, log_path, env=None):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(log_path, 'ab')
    proc = subprocess.Popen(command, cwd=str(ROOT), stdout=handle,
                            stderr=subprocess.STDOUT, env=env)
    proc._gs_b3_log_handle = handle
    return proc


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    commands = _read(attempt_root / 'commands.json')
    run_id = next(iter(commands['train']))
    paths = commands['paths'][run_id]
    import torch
    if not torch.cuda.is_available():
        raise SystemExit('CUDA is not available at GS-B3 entry')
    plan = _read(paths['release_plan'])
    if (float(plan['target_progress_sec']) != TARGET_SEC
            or float(plan['deadline_offset_sec']) != DEADLINE_OFFSET_SEC
            or float(plan['hard_limit_sec']) != HARD_LIMIT_SEC):
        raise SystemExit('budget mismatch at GS-B3 entry')
    if abs(float(_flag_value(commands['train'][run_id],
                             '--train_accept_min_interval_sec'))
           - MIN_INTERVAL_SEC) > 1e-9:
        raise SystemExit('rate interval mismatch at GS-B3 entry')
    if attempt_root == Path('/'):
        raise SystemExit('refusing attempt root /')
    train_script = Path(next(token for token in commands['train'][run_id]
                             if token.endswith('train_slam.py'))).resolve()
    role = commands.get('role')
    scene_path = (Path(ROOT / 'scene/__init__.py') if role == 'R1'
                  else train_script.parent / 'scene/__init__.py')
    rate_limit_path = (Path(ROOT / 'scene/train_rate_limit.py') if role == 'R1'
                       else train_script.parent / 'scene/train_rate_limit.py')
    runtime_sources = {
        'train_script': _sha256(train_script),
        'scene_init': _sha256(scene_path),
        'train_rate_limit': _sha256(rate_limit_path),
    }
    _write(attempt_root / 'runtime_source_sha.json', dict(
        schema='gs-b3-runtime-source-v1', generated_utc=time.strftime(
            '%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        train_script=str(train_script), scene_init=str(scene_path),
        files=runtime_sources))
    environment = dict(
        schema='gs-b3-environment-v1',
        generated_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        user=subprocess.check_output(['whoami'], text=True).strip(),
        uid=os.getuid(), cwd=os.getcwd(), attempt_root=str(attempt_root),
        cuda=dict(available=bool(torch.cuda.is_available()),
                  name=torch.cuda.get_device_name(0),
                  version=torch.version.cuda),
        budget=plan, min_interval_sec=MIN_INTERVAL_SEC,
        role=commands.get('role'),
    )
    _write(attempt_root / 'environment.json', environment)

    expected_total = int(base.published_window(base.load_bag_facts(), TARGET_SEC)
                         ['expected_published_total'])
    master = runner._start_task_master(attempt_root)
    result = dict(schema='gs-b3-run-v1', execute=True,
                  attempt_root=str(attempt_root), run_id=run_id,
                  started_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                  no_retry=False)
    env = dict(os.environ)
    ros_python = '/opt/ros/noetic/lib/python3/dist-packages'
    env['PYTHONPATH'] = ':'.join([
        str(train_script.parent), str(ROOT), ros_python,
        env.get('PYTHONPATH', '')]).rstrip(':')
    try:
        publisher = _launch(commands['publisher'][run_id], attempt_root / 'publisher.log')
        train = _launch(commands['train'][run_id], attempt_root / 'train.log', env=env)
        outcome = n5._supervise_with_grace(publisher, train)
        handshake = base.handshake_report_status(paths, expected_total)
        result.update(outcome)
        result['handshake'] = handshake
        result['finished_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        if result.get('status') == 'ok' and not handshake.get('ok'):
            result['status'] = 'handshake_invalid'
    finally:
        master.stop()
    _write(attempt_root / 'run_result.json', result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'run'))
    parser.add_argument('--attempt-root', required=True)
    parser.add_argument('--run-id')
    parser.add_argument('--train-script')
    parser.add_argument('--role', choices=('R1', 'R3'), default='R1')
    parser.add_argument('--history-prob', type=float, default=None)
    parser.add_argument('--history-log', default=None)
    parser.add_argument('--source-attempt', default=str(SOURCE_ATTEMPT))
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        if not args.run_id or not args.train_script:
            raise SystemExit('--run-id and --train-script are required for prepare')
        result = prepare(args.attempt_root, args.run_id, args.train_script,
                         history_prob=args.history_prob,
                         history_log=args.history_log, role=args.role,
                         source_attempt=args.source_attempt)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    result = run(args.attempt_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
