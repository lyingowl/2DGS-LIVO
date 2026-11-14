#!/usr/bin/env python3
"""GS-S4 engineering speed probe: 60 s source, R4 off, lock-free exact dedup.

This is a task-local entry only.  It reuses the S3/KF-E publishers and training
command construction, but:

* releases the first 60 s of the same frozen bag (target=60 s, ready+60 s,
  hard limit 70 s, stop margin 0.5 s);
* keeps R3 enabled and drops the R4 tracing switch (``--tmr_r4_dir``), so the
  production R4/lock-free guard is never bypassed;
* enables the reviewed exact vectorized dedup and the existing lock-free
  dedup path (``--lockfree_dedup``);
* enables the stop gate through the explicit probe-only
  ``--tmr_stop_gate_r3_only`` switch, because the probe has no R4 ledger.

No acceptance or paper claim is made here.  The probe is an engineering speed
signal only; counters/timing are read from the existing training logs.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_n5_runner as n5  # noqa: E402

PACKAGE = ROOT / 'output/s6/gs_service_s4/probe/package'
RUN_ID = 'ctl_s0'  # same log prefix as the main run; probe lives in its own package
TARGET_SEC = 60.0
BUDGET_SEC = 60.0
HARD_LIMIT_SEC = 70.0
STOP_MARGIN_SEC = 0.5
SCHEMA = 'gs-s4-probe-v1'


def _read(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


@contextmanager
def _probe_arm_config():
    """Keep the KF-E arm defaults but force the S4 probe values."""
    old = runner._arm_cfg

    def arm_cfg(paths, run_id, cfg, dataset):
        arm = old(paths, run_id, cfg, dataset)
        arm['provider_new_frame_priority_n'] = 1
        arm['publish_dynamic_voxels'] = False
        arm['lockfree_dedup'] = True
        arm['use_exact_vectorized_dedup'] = True
        arm['use_vectorized_dedup'] = False
        arm['tmr_terminal_eval_manifest'] = ''
        arm['tmr_terminal_eval_alternatives'] = ''
        return arm

    runner._arm_cfg = arm_cfg
    try:
        yield
    finally:
        runner._arm_cfg = old


@contextmanager
def _probe_globals():
    """Task-local budget/anchor patch; restored before returning."""
    saved = dict(
        base_targets=base.TARGETS_SEC, base_hard=base.HARD_LIMIT_SEC,
        base_rate=base.RATE, base_build=base.build_release_plan,
        n5_targets=n5.TARGETS_SEC, n5_offset=n5.DEADLINE_OFFSET_SEC,
        runner_targets=runner.TARGETS_SEC,
        runner_offset=runner.DEADLINE_OFFSET_SEC,
        runner_index=runner.PAIR_BAG_INDEX)

    def build_release_plan(facts, run_id, targets_sec=None, rate=base.RATE,
                           hard_limit_sec=HARD_LIMIT_SEC):
        plan = saved['base_build'](
            facts, run_id, targets_sec or (TARGET_SEC,), rate,
            hard_limit_sec=HARD_LIMIT_SEC)
        plan['target_progress_sec'] = TARGET_SEC
        plan['deadline_offset_sec'] = BUDGET_SEC
        plan['hard_limit_sec'] = HARD_LIMIT_SEC
        plan['deadline_definition'] = 'ready + deadline_offset_sec (GS-S4 60 s probe)'
        return plan

    base.TARGETS_SEC = (TARGET_SEC,)
    base.HARD_LIMIT_SEC = HARD_LIMIT_SEC
    base.RATE = 1.0
    base.build_release_plan = build_release_plan
    n5.TARGETS_SEC = (TARGET_SEC,)
    n5.DEADLINE_OFFSET_SEC = BUDGET_SEC
    runner.TARGETS_SEC = (TARGET_SEC,)
    runner.DEADLINE_OFFSET_SEC = BUDGET_SEC
    runner.PAIR_BAG_INDEX = (
        ROOT / 'output/s6/tmr_preflight/kf_submit_pilot/inputs/'
        'bag_index_normalized.json')

    try:
        yield
    finally:
        base.TARGETS_SEC = saved['base_targets']
        base.HARD_LIMIT_SEC = saved['base_hard']
        base.RATE = saved['base_rate']
        base.build_release_plan = saved['base_build']
        n5.TARGETS_SEC = saved['n5_targets']
        n5.DEADLINE_OFFSET_SEC = saved['n5_offset']
        runner.TARGETS_SEC = saved['runner_targets']
        runner.DEADLINE_OFFSET_SEC = saved['runner_offset']
        runner.PAIR_BAG_INDEX = saved['runner_index']


def _probe_config():
    cfg = n5.arm_configs()
    cfg.update(
        seed=0,
        provider_new_frame_priority_n=1,
        publish_dynamic_voxels=False,
        lockfree_dedup=True,
        aux_depth_unknown_policy='skip',
        tmr_terminal_eval_manifest='',
        tmr_terminal_eval_alternatives='',
        tmr_submit_ledger=True,
        tmr_stop_gate=True,
        tmr_stop_margin_sec=STOP_MARGIN_SEC,
    )
    return cfg


def _drop_flag(argv, flag):
    if flag not in argv:
        return argv
    idx = argv.index(flag)
    return argv[:idx] + argv[idx + 2:]


def _materialize(package):
    package = Path(package).resolve()
    facts = base.load_bag_facts()
    identity = n5.load_identity(facts)
    with _probe_globals(), _probe_arm_config():
        written = runner.write_armed_runs(
            (RUN_ID,), _probe_config(), facts, ROOT, package, identity)
        commands = runner.build_commands(written, facts, ROOT)

    cfg_path = Path(written[RUN_ID]['config'])
    cfg = _read(cfg_path)
    cfg.pop('tmr_r4_dir', None)
    cfg.update(
        use_exact_vectorized_dedup=True,
        use_vectorized_dedup=False,
        lockfree_dedup=True,
        provider_new_frame_priority_n=1,
        publish_dynamic_voxels=False,
        tmr_stop_gate=True,
        tmr_stop_gate_r3_only=True,
        tmr_stop_margin_sec=STOP_MARGIN_SEC,
        tmr_submit_ledger=True,
        tmr_terminal_eval_manifest='',
        tmr_terminal_eval_alternatives='',
        tmr_terminal_checkpoint_dir=str(
            Path(written[RUN_ID]['run_dir']) / 'terminal_checkpoint'),
    )
    _write(cfg_path, cfg)

    train = commands['train'][RUN_ID]
    train = _drop_flag(train, '--tmr_r4_dir')
    train = _drop_flag(train, '--tmr_stop_gate_r3_only')
    train += [
        '--lockfree_dedup',
        '--tmr_provider_priority_without_r4',
        '--tmr_submit_ledger',
        '--tmr_stop_gate',
        '--tmr_stop_gate_r3_only',
        '--tmr_stop_margin_sec', '%.9f' % STOP_MARGIN_SEC,
        '--tmr_terminal_checkpoint_dir',
        str(Path(written[RUN_ID]['run_dir']) / 'terminal_checkpoint'),
    ]
    commands['train'][RUN_ID] = train

    publisher = commands['publisher'][RUN_ID]
    # Ensure the publisher's plan carries the probe budget explicitly.
    if '--deadline-offset-sec' not in publisher:
        publisher += ['--deadline-offset-sec', '%.1f' % BUDGET_SEC]
    commands['publisher'][RUN_ID] = publisher
    commands['schema'] = SCHEMA
    commands['probe'] = dict(
        target_progress_sec=TARGET_SEC, deadline_offset_sec=BUDGET_SEC,
        hard_limit_sec=HARD_LIMIT_SEC, stop_margin_sec=STOP_MARGIN_SEC,
        r4=False, lockfree_dedup=True, use_exact_vectorized_dedup=True,
        stop_gate_r3_only=True)
    _write(package / 'commands.json', commands)

    plan = _read(Path(written[RUN_ID]['release_plan']))
    r3 = _read(Path(written[RUN_ID]['r3_manifest']))
    window = base.published_window(facts, TARGET_SEC)
    checks = []
    for field, actual, expected in (
            ('release_plan.target_progress_sec', plan.get('target_progress_sec'), TARGET_SEC),
            ('release_plan.deadline_offset_sec', plan.get('deadline_offset_sec'), BUDGET_SEC),
            ('release_plan.hard_limit_sec', plan.get('hard_limit_sec'), HARD_LIMIT_SEC),
            ('r3.target_progress_sec', r3.get('target_progress_sec'), TARGET_SEC),
            ('r3.wall_budget_sec', r3.get('wall_budget_sec'), BUDGET_SEC),
            ('r3.deadline_offset_sec', r3.get('deadline_offset_sec'), BUDGET_SEC)):
        ok = abs(float(actual) - float(expected)) <= 1e-9
        checks.append(dict(field=field, actual=actual, expected=expected, ok=ok))
        if not ok:
            raise SystemExit('probe budget mismatch %s: %r != %r' % (field, actual, expected))
    argv_checks = dict(
        no_loop_dedup='--loop_dedup' not in train,
        no_use_epoch_dedup='--use_epoch_dedup' not in train,
        no_r4_tracing='--tmr_r4_dir' not in train,
        lockfree_dedup='--lockfree_dedup' in train,
        exact_dedup_effective=cfg.get('use_exact_vectorized_dedup') is True,
        lockfree_config=cfg.get('lockfree_dedup') is True,
        stop_gate='--tmr_stop_gate' in train,
        stop_gate_r3_only='--tmr_stop_gate_r3_only' in train,
        provider_priority=_flag_value(train, '--provider_new_frame_priority_n') == '1',
        provider_priority_without_r4='--tmr_provider_priority_without_r4' in train,
    )
    for key, value in argv_checks.items():
        checks.append(dict(field='argv.' + key, actual=value, expected=True, ok=bool(value)))
        if not value:
            raise SystemExit('probe startup assertion failed: %s' % key)
    if plan.get('target_progress_sec') != TARGET_SEC:
        raise SystemExit('probe release plan target drift')
    report = dict(
        schema=SCHEMA, run_id=RUN_ID, package=str(package),
        facts=facts, input_window=window,
        commands=commands, config=str(cfg_path),
        release_plan=str(written[RUN_ID]['release_plan']),
        r3_manifest=str(written[RUN_ID]['r3_manifest']),
        checks=checks, argv_checks=argv_checks, ok=True,
    )
    _write(package / 'prepare.json', report)
    return report


def _flag_value(argv, flag):
    if flag not in argv:
        raise SystemExit('probe argv lacks %s' % flag)
    return argv[argv.index(flag) + 1]


def _launch(command, log_path):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(log_path, 'ab')
    proc = subprocess.Popen(command, cwd=str(ROOT), stdout=handle,
                            stderr=subprocess.STDOUT)
    proc._gs_log_handle = handle  # keep the handle alive until process exit
    return proc


def run(package=PACKAGE, execute=False):
    if not execute:
        raise SystemExit('refusing to start a GPU/ROS probe without --execute')
    package = Path(package).resolve()
    nonce = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    attempt_root = package / 'attempts' / ('attempt_' + nonce)
    report = _materialize(attempt_root)
    commands = report['commands']
    expected_total = int(report['input_window']['expected_published_total'])
    master = runner._start_task_master(attempt_root)
    result = dict(schema=SCHEMA, execute=True, attempt_root=str(attempt_root),
                  nonce=nonce, probe=commands['probe'],
                  publisher_rc=None, train_rc=None, status=None,
                  handshake=None, no_retry=True)
    try:
        publisher = _launch(commands['publisher'][RUN_ID],
                            attempt_root / 'publisher.log')
        train = _launch(commands['train'][RUN_ID], attempt_root / 'train.log')
        outcome = n5._supervise_with_grace(publisher, train)
        handshake = base.handshake_report_status(
            commands['paths'][RUN_ID], expected_total)
        result.update(outcome)
        result['handshake'] = handshake
        if result.get('status') == 'ok' and not handshake.get('ok'):
            result['status'] = 'handshake_invalid'
    finally:
        master.stop()
    _write(attempt_root / 'run_result.json', result)
    _write(package / 'run_result.json', dict(result, latest_attempt_root=str(attempt_root)))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'run'))
    parser.add_argument('--package', default=str(PACKAGE))
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        result = _materialize(Path(args.package))
    else:
        result = run(Path(args.package), execute=args.execute)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get('ok', True) else 1


if __name__ == '__main__':
    raise SystemExit(main())
