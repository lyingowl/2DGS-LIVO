#!/usr/bin/env python3
"""GS-B2 one-run entry: GS-B1 configuration + under-budget frame selection.

The source of truth is the *actual* S4 attempt-level argv, exactly as in
``gs_b1_runner.py``.  Only two things are added on top of the frozen B1 setup:

* the B1 admission interval ``1.0 / 0.7`` stays byte-identical, and
* ``--train_underbudget_selection`` (with target 20 / three stalled attempts) is
  appended.

Everything else -- R4 on, lockfree off, exact dedup on, one provider priority
attempt, original loss/densify/merge/reset, legacy publication, D5 cleanup off --
is inherited from the rewritten S4 argv and checked before launch.  No extra
rate/nonce/attempt guard is added.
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
RUN_ID = 'b2_s0'
MIN_INTERVAL_SEC = 1.0 / 0.7
UNDERBUDGET_TARGET_UPDATES = 20
UNDERBUDGET_MAX_STALLED_ATTEMPTS = 3
READY_TIMEOUT_SEC = 120.0
SUBSCRIBER_TIMEOUT_SEC = 60.0
TARGET_SEC = 140.0
DEADLINE_OFFSET_SEC = 160.0
HARD_LIMIT_SEC = 170.0
STOP_MARGIN_SEC = 0.5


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


def _append_switch(argv, flag):
    argv = list(argv)
    if flag not in argv:
        argv.append(flag)
    return argv


def _rewrite_argv(argv, old_attempt, old_run_dir, new_attempt, new_run_dir):
    old_attempt = str(old_attempt)
    old_run_dir = str(old_run_dir)
    new_attempt = str(new_attempt)
    new_run_dir = str(new_run_dir)
    out = []
    for token in argv:
        if token == SOURCE_RUN_ID:
            out.append(RUN_ID)
        elif token.startswith(old_run_dir):
            out.append(new_run_dir + token[len(old_run_dir):])
        elif token.startswith(old_attempt):
            out.append(new_attempt + token[len(old_attempt):])
        else:
            out.append(token)
    return out


def _underbudget_self_check():
    """Exercise the production selector once; no CUDA, no training loop."""
    import importlib.util
    path = ROOT / 'scene/train_budget_priority.py'
    spec = importlib.util.spec_from_file_location('train_budget_priority', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    selector = module.UnderbudgetSelector(target_updates=20,
                                          max_stalled_attempts=3)
    snapshot = [
        dict(uid=1, completions=0, source_ts=100.0, acceptance_index=0),
        dict(uid=2, completions=0, source_ts=101.0, acceptance_index=1),
        dict(uid=3, completions=5, source_ts=102.0, acceptance_index=2),
    ]
    # Ties go to the newer source time (uid 2), and a frame is re-attempted
    # until it either completes or hits three consecutive stalled attempts.
    picks = [selector.candidate(snapshot)['uid'] for _ in range(4)]
    saturated = module.choose_underbudget(
        [dict(uid=9, completions=20, stalled_attempts=0, source_ts=1.0,
              acceptance_index=0)], 20, 3)
    stats = selector.stats()
    ok = (picks == [2, 2, 2, 1] and saturated is None
          and stats['exit_events'] == 1)
    return dict(schema='gs-b2-underbudget-selfcheck-v1', ok=bool(ok),
                module=str(path), module_sha256=_sha256(path),
                picks=picks, exit_events=stats['exit_events'],
                saturated_is_none=saturated is None)


def prepare(attempt_root, source_attempt=SOURCE_ATTEMPT):
    attempt_root = Path(attempt_root).resolve()
    source_attempt = Path(source_attempt).resolve()
    run_dir = attempt_root / RUN_ID
    for sub in ('model', 'ready', 'r4', 'terminal_checkpoint'):
        (run_dir / sub).mkdir(parents=True, exist_ok=True)
    attempt_root.mkdir(parents=True, exist_ok=True)

    source_commands = _read(source_attempt / 'commands.json')
    source_run_dir = source_attempt / SOURCE_RUN_ID
    publisher = _rewrite_argv(source_commands['publisher'][SOURCE_RUN_ID],
                              source_attempt, source_run_dir, attempt_root, run_dir)
    train = _rewrite_argv(source_commands['train'][SOURCE_RUN_ID],
                          source_attempt, source_run_dir, attempt_root, run_dir)
    publisher = _append_flag(publisher, '--ready-timeout', '%.1f' % READY_TIMEOUT_SEC)
    publisher = _append_flag(publisher, '--subscriber-timeout', '%.1f' % SUBSCRIBER_TIMEOUT_SEC)
    # B1 admission rate is frozen; GS-B2 changes selection only.
    train = _append_flag(train, '--train_accept_min_interval_sec', '%.10f' % MIN_INTERVAL_SEC)
    train = _append_switch(train, '--train_underbudget_selection')
    train = _append_flag(train, '--train_underbudget_target_updates',
                         UNDERBUDGET_TARGET_UPDATES)
    train = _append_flag(train, '--train_underbudget_max_stalled_attempts',
                         UNDERBUDGET_MAX_STALLED_ATTEMPTS)

    # R3/release metadata: same S4 frozen content, run id updated.  The
    # publisher rewrites the release plan at startup; pre-writing it lets train
    # read the same explicit 160 s deadline immediately.
    r3 = _read(source_run_dir / 'r3_manifest.json')
    r3['mapping'] = dict(r3.get('mapping') or {})
    r3['mapping']['bag_run_id'] = RUN_ID
    _write(run_dir / 'r3_manifest.json', r3)
    plan = _read(source_run_dir / 'release_plan.json')
    plan['run_id'] = RUN_ID
    plan['prepared_at_unix'] = time.time()
    _write(run_dir / 'release_plan.json', plan)

    commands = {
        'schema': 'gs-b2-commands-v1',
        'dataset': str(ROOT),
        'source_attempt': str(source_attempt),
        'publisher': {RUN_ID: publisher},
        'train': {RUN_ID: train},
        'paths': {RUN_ID: {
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
    check('underbudget_on', '--train_underbudget_selection' in train)
    check('underbudget_target',
          _flag_value(train, '--train_underbudget_target_updates')
          == str(UNDERBUDGET_TARGET_UPDATES))
    check('underbudget_stalls',
          _flag_value(train, '--train_underbudget_max_stalled_attempts')
          == str(UNDERBUDGET_MAX_STALLED_ATTEMPTS))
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
          _flag_value(train, '--tmr_terminal_checkpoint_dir') == commands['paths'][RUN_ID]['terminal_checkpoint_dir'])
    if not all(c['ok'] for c in checks):
        raise SystemExit('GS-B2 prepare checks failed: %s'
                         % [c['name'] for c in checks if not c['ok']])

    actual = ['# publisher', ' '.join(publisher), '', '# train', ' '.join(train), '']
    (attempt_root / 'actual_commands.txt').write_text('\n'.join(actual))
    report = dict(
        schema='gs-b2-prepare-v1',
        attempt_root=str(attempt_root),
        source_attempt=str(source_attempt),
        source_commands_sha256=_sha256(source_attempt / 'commands.json'),
        source_config_sha256=_sha256(source_run_dir / 'model/slam_cfg.json'),
        source_r3_sha256=_sha256(source_run_dir / 'r3_manifest.json'),
        source_release_plan_sha256=_sha256(source_run_dir / 'release_plan.json'),
        run_id=RUN_ID,
        min_interval_sec=MIN_INTERVAL_SEC,
        underbudget=dict(selection=True,
                         target_updates=UNDERBUDGET_TARGET_UPDATES,
                         max_stalled_attempts=UNDERBUDGET_MAX_STALLED_ATTEMPTS),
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


def _launch(command, log_path):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(log_path, 'ab')
    proc = subprocess.Popen(command, cwd=str(ROOT), stdout=handle,
                            stderr=subprocess.STDOUT)
    proc._gs_b2_log_handle = handle
    return proc


def run(attempt_root):
    attempt_root = Path(attempt_root).resolve()
    if not (attempt_root / 'commands.json').exists():
        prepare(attempt_root)
    commands = _read(attempt_root / 'commands.json')
    paths = commands['paths'][RUN_ID]
    import torch
    if not torch.cuda.is_available():
        raise SystemExit('CUDA is not available at GS-B2 entry')
    plan = _read(paths['release_plan'])
    if (float(plan['target_progress_sec']) != TARGET_SEC
            or float(plan['deadline_offset_sec']) != DEADLINE_OFFSET_SEC
            or float(plan['hard_limit_sec']) != HARD_LIMIT_SEC):
        raise SystemExit('budget mismatch at GS-B2 entry')
    train_argv = commands['train'][RUN_ID]
    if abs(float(_flag_value(train_argv, '--train_accept_min_interval_sec'))
           - MIN_INTERVAL_SEC) > 1e-9:
        raise SystemExit('rate interval mismatch at GS-B2 entry')
    if '--train_underbudget_selection' not in train_argv:
        raise SystemExit('under-budget selection missing at GS-B2 entry')
    if attempt_root == Path('/'):
        raise SystemExit('refusing attempt root /')
    self_check = _underbudget_self_check()
    if not self_check['ok']:
        raise SystemExit('GS-B2 under-budget self-check failed')
    runtime_sources = {}
    for rel in ('scene/__init__.py', 'scene/train_rate_limit.py',
                'scene/train_budget_priority.py', 'train_slam.py'):
        runtime_sources[rel] = _sha256(ROOT / rel)
    _write(attempt_root / 'runtime_source_sha.json', dict(
        schema='gs-b2-runtime-source-v1', generated_utc=time.strftime(
            '%Y-%m-%dT%H:%M:%SZ', time.gmtime()), files=runtime_sources))
    environment = dict(
        schema='gs-b2-environment-v1',
        generated_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        user=subprocess.check_output(['whoami'], text=True).strip(),
        uid=os.getuid(), cwd=os.getcwd(), attempt_root=str(attempt_root),
        cuda=dict(available=bool(torch.cuda.is_available()),
                  name=torch.cuda.get_device_name(0),
                  version=torch.version.cuda),
        budget=plan, min_interval_sec=MIN_INTERVAL_SEC,
        underbudget=self_check,
        actual_argv=dict(rate=_flag_value(train_argv, '--train_accept_min_interval_sec'),
                         target=_flag_value(train_argv, '--train_underbudget_target_updates'),
                         max_stalled=_flag_value(train_argv, '--train_underbudget_max_stalled_attempts'),
                         selection='--train_underbudget_selection' in train_argv),
    )
    _write(attempt_root / 'environment.json', environment)

    expected_total = int(base.published_window(base.load_bag_facts(), TARGET_SEC)
                         ['expected_published_total'])
    master = runner._start_task_master(attempt_root)
    result = dict(schema='gs-b2-run-v1', execute=True,
                  attempt_root=str(attempt_root), run_id=RUN_ID,
                  started_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                  no_retry=False)
    try:
        publisher = _launch(commands['publisher'][RUN_ID], attempt_root / 'publisher.log')
        train = _launch(commands['train'][RUN_ID], attempt_root / 'train.log')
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
    parser.add_argument('--source-attempt', default=str(SOURCE_ATTEMPT))
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        result = prepare(args.attempt_root, args.source_attempt)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    result = run(args.attempt_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
