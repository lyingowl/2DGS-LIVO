#!/usr/bin/env python3
"""GS-Q1-R/GS-Q2: one 160 s online endpoint with terminal checkpoint export.

This is the task-local adapter for plan.md 12.8.36 (GS-Q1-R) and 12.8.41
(GS-Q2).  It reuses the reviewed GS-Q1 entry points and only changes:

* the isolated revision-1 output root (``gs_quality_service_q1_complete/
  revision1/package``), so the failed 2026-10-30 attempt and its prepared
  package are never overwritten;
* the input target stays the GS-Q1 ``140 s`` window (11190 records by the
  publisher's own selection rule), while the training budget is independent:
  ``D = ready + 160.0 s`` and, with the unchanged 0.500 s stop margin,
  ``C = ready + 159.5 s``;
* the publisher argv for ``ctl_s0`` carries ``--deadline-offset-sec 160.0`` so
  the explicit budget survives the attempt-level release-plan rewrite.

GS-Q2 adds one pre-launch self-check inside this same command: it regenerates
the attempt-level release plan / R3 manifest / commands with the real writing
functions, validates the frozen budget (140 s input, ready+160 s deadline and
R3 wall, 170 s hard limit, 0.5 s stop margin), exercises the real publisher
plan writer, and only then allocates one small CUDA tensor plus ``synchronize``
in a short-lived subprocess on the selected device.  A mismatch or CUDA failure
is a non-zero exit before any train/publisher process is started; the budget is
never changed and nothing is retried.

No new scheduler, stop rule, service counter, quality metric or training
strategy is introduced.  The production default remains OFF.
"""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_kf_stop_gate as stop_entry  # noqa: E402
import tm_n5_runner as n5  # noqa: E402
import pf1_handshake as pf1  # noqa: E402
from utils import terminal_eval as te  # noqa: E402
from utils.tmr_boundary import expected_r3_wall_budget_sec  # noqa: E402

PACKAGE = ROOT / 'output/s6/gs_quality_service_q1_complete/revision1/package'
TERMINAL = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
            'fixed40_eval_manifest.json')
ALTERNATIVES = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
                'fixed40_pose_alternatives.json')

INPUT_TARGET_SEC = 140.0
BUDGET_SEC = 160.0
STOP_MARGIN_SEC = 0.500
HARD_LIMIT_SEC = 170.0
RUN_ID = 'ctl_s0'

SCHEMA_SELFCHECK = 'gs-q2-selfcheck-v1'
CUDA_PROBE_MARKER = 'GS_Q2_CUDA_SELFCHECK '

# GS-S2 task-local switches.  Defaults reproduce the reviewed GS-Q2 entry
# exactly (provider priority 0, legacy publish inherited ON, in-run fixed-40
# evaluation ON).  GS-S2 passes the explicit ON command values instead.
DEFAULT_TASK = dict(provider_priority_n=0, publish_dynamic_voxels=True,
                    inrun_terminal_eval=True)


def _task(task=None):
    merged = dict(DEFAULT_TASK)
    if task:
        merged.update(task)
    merged['provider_priority_n'] = int(merged['provider_priority_n'])
    merged['publish_dynamic_voxels'] = bool(merged['publish_dynamic_voxels'])
    merged['inrun_terminal_eval'] = bool(merged['inrun_terminal_eval'])
    return merged


def _set_flag(argv, flag, value):
    if flag in argv:
        argv[argv.index(flag) + 1] = value
    else:
        argv += [flag, value]
    return argv


# The probe is a separate short-lived process so no CUDA context survives in
# the parent and no device memory is held while the real training starts.  It
# uses the interpreter/argv[0] of the generated train command and inherits the
# same environment (including CUDA_VISIBLE_DEVICES).
CUDA_PROBE_CODE = r'''
import json, os, sys, traceback
payload = dict(python=sys.executable,
               cuda_visible_devices=os.environ.get('CUDA_VISIBLE_DEVICES'),
               selected_device=0)
try:
    import torch
    payload['torch'] = torch.__version__
    payload['torch_cuda'] = torch.version.cuda
    payload['is_available'] = bool(torch.cuda.is_available())
    payload['device_count'] = int(torch.cuda.device_count())
    if not payload['is_available']:
        raise RuntimeError('torch.cuda.is_available() is False')
    if payload['device_count'] < 1:
        raise RuntimeError('torch.cuda.device_count() == 0')
    torch.cuda.set_device(0)
    payload['device_name'] = torch.cuda.get_device_name(0)
    tensor = torch.zeros((1,), device='cuda:0', dtype=torch.float32)
    tensor.add_(1.0)
    torch.cuda.synchronize(0)
    payload['tensor_sum'] = float(tensor.item())
    payload['ok'] = bool(payload['tensor_sum'] == 1.0)
    if not payload['ok']:
        raise RuntimeError('unexpected tensor value %r' % payload['tensor_sum'])
except Exception as exc:
    payload['ok'] = False
    payload['error_type'] = type(exc).__name__
    payload['error'] = str(exc)
    payload['traceback'] = traceback.format_exc()
print('GS_Q2_CUDA_SELFCHECK ' + json.dumps(payload, sort_keys=True), flush=True)
sys.exit(0 if payload.get('ok') else 3)
'''


class SelfCheckError(RuntimeError):
    """A pre-launch check failed; carries the audit fields, never retries."""

    def __init__(self, stage, field, actual, expected, message, extra=None):
        super().__init__(message)
        self.payload = dict(
            schema=SCHEMA_SELFCHECK, ok=False, stage=stage, field=field,
            actual=actual, expected=expected, message=str(message),
            extra=dict(extra or {}))
        self.payload['failure'] = self.payload['message']


def _read(path):
    return json.loads(Path(path).read_text())


def _flag_value(argv, flag):
    if flag not in argv:
        raise SelfCheckError('budget', flag, None, 'present',
                             'argv lacks %s' % flag, dict(argv=list(argv)))
    try:
        return argv[argv.index(flag) + 1]
    except IndexError:
        raise SelfCheckError('budget', flag, None, 'value after flag',
                             'argv has %s without a value' % flag,
                             dict(argv=list(argv)))


def _check_equal(field, actual, expected, stage='budget', extra=None):
    ok = actual == expected
    if isinstance(expected, float) or isinstance(actual, float):
        try:
            ok = abs(float(actual) - float(expected)) <= 1e-9
        except (TypeError, ValueError):
            ok = False
    if not ok:
        raise SelfCheckError(stage, field, actual, expected,
                             'budget self-check failed: %s actual=%r expected=%r'
                             % (field, actual, expected), extra)
    return dict(field=field, actual=actual, expected=expected, ok=True)


def _check_close(field, actual, expected, tolerance=1e-6, stage='budget',
                 extra=None):
    try:
        ok = abs(float(actual) - float(expected)) <= float(tolerance)
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise SelfCheckError(stage, field, actual, expected,
                             'budget self-check failed: %s actual=%r expected=%r'
                             % (field, actual, expected), extra)
    return dict(field=field, actual=actual, expected=expected, ok=True,
                tolerance=float(tolerance))


def _check_true(field, actual, stage='budget', extra=None):
    if actual is not True:
        raise SelfCheckError(stage, field, actual, True,
                             'budget self-check failed: %s is not true' % field,
                             extra)
    return dict(field=field, actual=actual, expected=True, ok=True)


def _record(bag_time_sec, index):
    class _Record:
        pass

    rec = _Record()
    rec.bag_time_sec = float(bag_time_sec)
    rec.index = int(index)
    return rec


def _publisher_stub_records(facts):
    """Minimal record stubs for the real publisher plan writer.

    ``write_release_plan`` only reads ``bag_time_sec``/``index`` of the prefix
    tail and the first/last remaining record, so the self-check can exercise the
    production writer without a bag pass (the frozen facts carry those values).
    """
    origin = float(facts['origin_sec'])
    prefix = [_record(origin + float(facts['prefix_end_progress_sec']),
                      facts['prefix_last_index'])]
    first = _record(origin + float(facts['first_remaining_progress_sec']),
                    facts['first_remaining_index'])
    last = _record(origin + float(facts['last_remaining_progress_sec']),
                   facts['record_count'] - 1)
    return prefix, [first, last]


def validate_budget_documents(plan, publisher_plan, r3, commands, window, facts,
                             fixed40, task=None):
    """Pure validation of the exact attempt-level budget documents.

    ``plan`` comes from the attempt writer, ``publisher_plan`` from the real
    publisher writer (``pf1_handshake.write_run_plan``), and ``r3`` from the R3
    manifest writer.  Any drift is a hard failure with actual/expected fields.
    ``task`` carries the GS-S2 ON values; its default is the GS-Q2 baseline.
    """
    task = _task(task)
    checks = []
    for field, actual, expected in (
            ('release_plan.target_progress_sec', plan.get('target_progress_sec'),
             INPUT_TARGET_SEC),
            ('release_plan.deadline_offset_sec', plan.get('deadline_offset_sec'),
             BUDGET_SEC),
            ('release_plan.hard_limit_sec', plan.get('hard_limit_sec'),
             HARD_LIMIT_SEC),
            ('release_plan.rate', plan.get('rate'), base.RATE),
            ('publisher_plan.target_progress_sec',
             publisher_plan.get('target_progress_sec'), INPUT_TARGET_SEC),
            ('publisher_plan.deadline_offset_sec',
             publisher_plan.get('deadline_offset_sec'), BUDGET_SEC),
            ('publisher_plan.hard_limit_sec',
             publisher_plan.get('hard_limit_sec'), HARD_LIMIT_SEC),
            ('r3.target_progress_sec', r3.get('target_progress_sec'),
             INPUT_TARGET_SEC),
            ('r3.deadline_offset_sec', r3.get('deadline_offset_sec'), BUDGET_SEC),
            ('r3.wall_budget_sec', r3.get('wall_budget_sec'), BUDGET_SEC),
            ('r3.expected_wall_budget_sec',
             expected_r3_wall_budget_sec(r3), BUDGET_SEC),
            ('stop_gate.MARGIN_SEC', stop_entry.MARGIN_SEC, STOP_MARGIN_SEC),
            ('input_window.target_progress_sec',
             window.get('target_progress_sec'), INPUT_TARGET_SEC),
            ('fixed40.n_cameras', fixed40.get('n'), 40)):
        checks.append(_check_equal(field, actual, expected))
    reconciles = (int(window.get('expected_published_total', -1))
                  + int(window.get('excluded_after_target', -1))
                  == int(window.get('full_bag_record_count', -2)))
    checks.append(_check_true('input_window.reconciles_with_full_bag', reconciles))
    first_excluded = window.get('first_excluded_progress_sec')
    if first_excluded is not None and float(first_excluded) <= INPUT_TARGET_SEC:
        raise SelfCheckError(
            'budget', 'input_window.first_excluded_progress_sec', first_excluded,
            '> %.6f' % INPUT_TARGET_SEC,
            'published 140 s window does not stop before the first excluded record')
    checks.append(_check_close(
        'publisher_plan.first_remaining_progress_sec',
        publisher_plan.get('first_remaining_progress_sec'),
        facts['first_remaining_progress_sec'], tolerance=1e-6))
    checks.append(_check_equal('r3.targets_sec', list(r3.get('targets_sec') or []),
                               [INPUT_TARGET_SEC]))
    checks.append(_check_equal('r3.checkpoint_targets_sec',
                               list(r3.get('checkpoint_targets_sec') or []),
                               [INPUT_TARGET_SEC]))
    checks.append(_check_true('r3.terminal_snapshot',
                              r3.get('terminal_snapshot') is True))

    # Fixed-40 references must lie inside the released 140 s window.
    for label in ('max_rgb_progress_sec', 'max_odom_progress_sec'):
        value = float(fixed40[label])
        if value > INPUT_TARGET_SEC + 1e-9:
            raise SelfCheckError(
                'budget', 'fixed40.%s' % label, value, '<= %.6f' % INPUT_TARGET_SEC,
                'fixed-40 reference progress exceeds the released input window',
                dict(reference_manifest=fixed40.get('path')))

    publisher = commands['publisher'][RUN_ID]
    train = commands['train'][RUN_ID]
    _check_equal('publisher.argv.target_progress',
                 float(_flag_value(publisher, '--target-progress')),
                 INPUT_TARGET_SEC)
    _check_equal('publisher.argv.deadline_offset',
                 float(_flag_value(publisher, '--deadline-offset-sec')),
                 BUDGET_SEC)
    _check_equal('publisher.argv.hard_limit',
                 float(_flag_value(publisher, '--hard-limit')), HARD_LIMIT_SEC)
    _check_equal('train.argv.stop_margin',
                 float(_flag_value(train, '--tmr_stop_margin_sec')),
                 STOP_MARGIN_SEC)
    _check_equal('train.argv.window_size',
                 int(_flag_value(train, '--window_size')), 32)
    _check_equal('train.argv.opacity_reset_value',
                 float(_flag_value(train, '--opacity_reset_value')), 0.1)
    _check_equal('train.argv.seed', int(_flag_value(train, '--seed')), 0)
    _check_equal('train.argv.aux_depth_unknown_policy',
                 _flag_value(train, '--aux_depth_unknown_policy'), 'skip')
    _check_equal('train.argv.provider_new_frame_priority_n',
                 int(_flag_value(train, '--provider_new_frame_priority_n')),
                 task['provider_priority_n'])
    _check_equal('train.argv.time_alignment_mode',
                 _flag_value(train, '--tmr_time_alignment_mode'), 'recv')
    # GS-S4: make the reviewed dedup path visible at the real launch gate.
    # The exact vectorized path is the T-M4 baseline; the in-lock loop fallback
    # and the R4-incompatible lock-free path must both be absent from argv.
    _check_true('train.argv.no_loop_dedup', '--loop_dedup' not in train,
                extra=dict(train=list(train)))
    _check_true('train.argv.no_lockfree_dedup',
                ('--lockfree_dedup' not in train
                 and '--use_epoch_dedup' not in train),
                extra=dict(train=list(train)))
    _check_true('train.argv.r4_tracing_on', '--tmr_r4_dir' in train,
                extra=dict(train=list(train)))
    arm_cfg = _read(commands['paths'][RUN_ID]['config'])
    _check_true('slam_cfg.use_exact_vectorized_dedup',
                arm_cfg.get('use_exact_vectorized_dedup') is True,
                extra=dict(config=commands['paths'][RUN_ID]['config']))
    _check_equal('slam_cfg.lockfree_dedup', arm_cfg.get('lockfree_dedup'), False)
    _check_equal('slam_cfg.use_vectorized_dedup',
                 arm_cfg.get('use_vectorized_dedup'), False)
    publish_flag = '--publish_dynamic_voxels' in train
    _check_equal('train.argv.publish_dynamic_voxels', publish_flag,
                 task['publish_dynamic_voxels'])
    if task['inrun_terminal_eval']:
        if not _flag_value(train, '--tmr_terminal_eval_manifest'):
            raise SelfCheckError(
                'budget', 'train.argv.tmr_terminal_eval_manifest', '',
                'non-empty reference manifest',
                'in-run terminal evaluation is ON but no manifest is passed')
    else:
        _check_equal('train.argv.tmr_terminal_eval_manifest',
                     _flag_value(train, '--tmr_terminal_eval_manifest'), '')
        _check_equal('train.argv.tmr_terminal_eval_alternatives',
                     _flag_value(train, '--tmr_terminal_eval_alternatives'), '')
    for flag in ('--tmr_stop_gate', '--tmr_submit_ledger',
                 '--tmr_release_plan', '--tmr_r3_manifest',
                 '--tmr_terminal_eval_manifest', '--tmr_terminal_checkpoint_dir'):
        _check_true('train.argv.%s' % flag, flag in train)
    checkpoint_dir = Path(_flag_value(train, '--tmr_terminal_checkpoint_dir'))
    if not str(checkpoint_dir.resolve()).startswith(
            str(Path(commands['paths'][RUN_ID]['run_dir']).resolve())):
        raise SelfCheckError(
            'budget', 'train.argv.tmr_terminal_checkpoint_dir',
            str(checkpoint_dir), 'inside %s' % commands['paths'][RUN_ID]['run_dir'],
            'terminal checkpoint directory is outside the attempt run dir')
    return dict(
        ok=True, checks=checks, task=task,
        target_progress_sec=INPUT_TARGET_SEC, deadline_offset_sec=BUDGET_SEC,
        hard_limit_sec=HARD_LIMIT_SEC, stop_margin_sec=STOP_MARGIN_SEC,
        input_window=window,
        fixed40=dict(path=fixed40.get('path'), n=fixed40.get('n'),
                     max_rgb_progress_sec=fixed40['max_rgb_progress_sec'],
                     max_odom_progress_sec=fixed40['max_odom_progress_sec']),
        publisher_argv=publisher, train_argv=train,
        train_python=train[0])


def _r4_stage_present(run_dir, stage):
    """Read-only check for one R4 stage; returns (present, error)."""
    path = Path(run_dir) / 'r4' / 'events.sqlite3'
    if not path.is_file():
        return False, 'missing_r4_ledger'
    try:
        con = sqlite3.connect('file:%s?mode=ro' % path, uri=True)
        try:
            row = con.execute(
                'SELECT 1 FROM events WHERE stage=? LIMIT 1', (stage,)).fetchone()
        finally:
            con.close()
    except sqlite3.Error as exc:
        return False, 'r4_read_error:%s' % exc
    return bool(row), None


def _read_r3_terminal_event(run_dir):
    """Last R3 ``terminal_watermark`` event, if any (independent map_epoch source)."""
    path = Path(run_dir) / 'model' / 'tmr_r3' / 'events.jsonl'
    if not path.is_file():
        return None
    found = None
    with open(path) as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get('event') == 'terminal_watermark':
                found = row
    return found


def _offline_subset_fixed40_side(run_dir, terminal):
    """GS-S2 offline-subset terminal check (no in-run fixed-40 manifest).

    The in-run fixed-40 callback is intentionally absent for this mode, so the
    missing ``terminal_fixed40/manifest.json`` is not a failure.  The check is:

    * R4 has a ``run_end`` event (the ledger closed);
    * the terminal checkpoint exists and its own iteration equals the terminal
      manifest iteration;
    * the R3 ``terminal_watermark`` iteration equals the same terminal iteration;
    * terminal manifest ``map_epoch`` equals the R3 terminal ``map_epoch``.

    Iteration and map_epoch are never compared to each other.  Any missing
    source or conflicting value fails closed.  The default/ON in-run fixed-40
    branch is untouched because this function is only installed when
    ``inrun_terminal_eval`` is False.
    """
    run_dir = Path(run_dir)
    checks, reasons, details = {}, [], {}
    terminal = terminal if isinstance(terminal, dict) else {}

    manifest_path = run_dir / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json'
    manifest = None
    if not manifest_path.is_file():
        reasons.append('missing_terminal_manifest')
    else:
        try:
            manifest = json.loads(manifest_path.read_text())
        except (OSError, ValueError) as exc:
            reasons.append('unreadable_terminal_manifest:%s' % exc)
    checks['terminal_status_ok'] = bool(terminal.get('ok') is True)

    run_end, run_end_error = _r4_stage_present(run_dir, 'run_end')
    checks['run_end_present'] = run_end
    if run_end_error:
        reasons.append(run_end_error)

    terminal_iteration = (None if manifest is None
                          else manifest.get('iteration'))
    terminal_epoch = (None if manifest is None else manifest.get('map_epoch'))
    details['terminal_iteration'] = terminal_iteration
    details['terminal_map_epoch'] = terminal_epoch

    checkpoint_path = None
    if terminal_iteration is not None:
        exact = (run_dir / 'terminal_checkpoint'
                 / ('terminal_%06d.pth' % int(terminal_iteration)))
        if exact.is_file():
            checkpoint_path = exact
    if checkpoint_path is None and (run_dir / 'terminal_checkpoint').is_dir():
        files = sorted((run_dir / 'terminal_checkpoint').glob('terminal_*.pth'))
        if len(files) == 1:
            checkpoint_path = files[0]
    checks['checkpoint_present'] = checkpoint_path is not None
    details['checkpoint_path'] = (None if checkpoint_path is None
                                  else str(checkpoint_path))

    checkpoint_iteration = None
    if checkpoint_path is not None:
        try:
            import torch
            payload = torch.load(str(checkpoint_path), map_location='cpu',
                                 weights_only=False)
            if isinstance(payload, (tuple, list)) and len(payload) > 1:
                checkpoint_iteration = int(payload[1])
        except Exception as exc:  # noqa: BLE001 - recorded as a failed check
            reasons.append('checkpoint_unreadable:%s' % exc)
    checks['checkpoint_iteration_present'] = checkpoint_iteration is not None
    checks['checkpoint_iteration_matches_terminal'] = (
        checkpoint_iteration is not None and terminal_iteration is not None
        and int(checkpoint_iteration) == int(terminal_iteration))
    details['checkpoint_iteration'] = checkpoint_iteration

    r3_terminal = _read_r3_terminal_event(run_dir)
    r3_iteration = (None if r3_terminal is None
                    else r3_terminal.get('iteration'))
    r3_epoch = (None if r3_terminal is None else r3_terminal.get('map_epoch'))
    checks['r3_terminal_event_present'] = r3_terminal is not None
    checks['r3_terminal_iteration_present'] = r3_iteration is not None
    checks['r3_terminal_map_epoch_present'] = r3_epoch is not None
    checks['r3_terminal_iteration_matches_terminal'] = (
        r3_iteration is not None and terminal_iteration is not None
        and int(r3_iteration) == int(terminal_iteration))
    checks['map_epoch_matches_r3_terminal'] = (
        r3_epoch is not None and terminal_epoch is not None
        and str(r3_epoch) == str(terminal_epoch))
    details['r3_terminal_iteration'] = r3_iteration
    details['r3_terminal_map_epoch'] = r3_epoch

    for name, value in checks.items():
        if not value:
            reasons.append(name)
    return dict(ok=all(checks.values()), checks=checks, reasons=reasons,
                manifest_path=None, manifest=None,
                mode='offline_subset_no_inrun_eval',
                checkpoint_path=(None if checkpoint_path is None
                                 else str(checkpoint_path)),
                details=details)


@contextmanager
def _task_arm_config(task):
    """Force the task arm values only for this process's config writer."""
    task = _task(task)
    original = runner._arm_cfg
    original_fixed40 = runner._fixed40_side

    def arm_cfg(paths, run_id, cfg, dataset):
        arm = original(paths, run_id, cfg, dataset)
        arm['provider_new_frame_priority_n'] = task['provider_priority_n']
        arm['publish_dynamic_voxels'] = task['publish_dynamic_voxels']
        if not task['inrun_terminal_eval']:
            arm['tmr_terminal_eval_manifest'] = ''
            arm['tmr_terminal_eval_alternatives'] = ''
        return arm

    runner._arm_cfg = arm_cfg
    if not task['inrun_terminal_eval']:
        runner._fixed40_side = _offline_subset_fixed40_side
    try:
        yield
    finally:
        runner._arm_cfg = original
        runner._fixed40_side = original_fixed40


def _materialize_budget_documents(package, scratch):
    """Rebuild the attempt documents with the same writers ``run`` uses."""
    package = Path(package)
    facts = base.load_bag_facts()
    identity = n5.load_identity(facts)
    base_commands = _read(package / 'commands.json')
    arm_paths = base_commands['paths'][RUN_ID]
    ref_path = Path(arm_paths['terminal_eval_manifest'])
    alt_path = Path(arm_paths.get('pose_alternatives') or '')
    dataset = base_commands.get('dataset') or str(ROOT)
    cfg = n5.arm_configs()
    cfg.update(aux_depth_unknown_policy='skip',
               tmr_terminal_eval_manifest=str(ref_path),
               tmr_terminal_eval_alternatives=(str(alt_path) if str(alt_path) else ''))
    written = runner.write_armed_runs((RUN_ID,), cfg, facts, dataset,
                                      Path(scratch), identity)
    commands = runner.build_commands(written, facts, dataset)

    plan = _read(Path(written[RUN_ID]['release_plan']))
    r3 = _read(Path(written[RUN_ID]['r3_manifest']))

    # Exercise the real runtime publisher writer (the step that previously
    # dropped the explicit deadline offset at attempt level).
    publisher_argv = commands['publisher'][RUN_ID]
    pub_args = pf1.parse_args(publisher_argv[2:])
    prefix, remaining = _publisher_stub_records(facts)
    pf1.write_run_plan(pub_args, prefix, remaining, facts['origin_sec'])
    publisher_plan = _read(Path(pub_args.out_dir) / 'release_plan.json')

    manifest = te.load_manifest(str(ref_path), frozen_manifest=te.FROZEN_MANIFEST,
                                verify_images=True)
    fixed40 = dict(path=str(ref_path), n=len(manifest['cameras']),
                   max_rgb_progress_sec=float(manifest['_max_rgb_progress_sec']),
                   max_odom_progress_sec=float(manifest['_max_odom_progress_sec']))
    window = base.published_window(facts, INPUT_TARGET_SEC)
    return dict(plan=plan, publisher_plan=publisher_plan, r3=r3,
                commands=commands, window=window, facts=facts,
                fixed40=fixed40)


def _cuda_selfcheck(interpreter, timeout_sec=180.0):
    """Allocate one tensor + synchronize on the selected device, then exit."""
    env = os.environ.copy()
    try:
        proc = subprocess.run([str(interpreter), '-c', CUDA_PROBE_CODE],
                              cwd=str(ROOT), env=env, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=float(timeout_sec))
    except subprocess.TimeoutExpired as exc:
        raise SelfCheckError(
            'cuda', 'subprocess.timeout', '%.1f s' % float(timeout_sec),
            'finite', 'CUDA self-check timed out',
            dict(interpreter=str(interpreter),
                 cuda_visible_devices=env.get('CUDA_VISIBLE_DEVICES'),
                 stdout=(exc.stdout or ''), stderr=(exc.stderr or '')))
    probe = None
    for line in (proc.stdout or '').splitlines():
        if line.startswith(CUDA_PROBE_MARKER):
            try:
                probe = json.loads(line[len(CUDA_PROBE_MARKER):])
            except ValueError:
                probe = None
    if probe is None:
        raise SelfCheckError(
            'cuda', 'probe.output', 'missing', 'JSON probe line',
            'CUDA self-check produced no parseable probe result',
            dict(interpreter=str(interpreter), returncode=proc.returncode,
                 cuda_visible_devices=env.get('CUDA_VISIBLE_DEVICES'),
                 stdout=(proc.stdout or '')[-4000:],
                 stderr=(proc.stderr or '')[-4000:]))
    probe['returncode'] = proc.returncode
    probe['stderr_tail'] = (proc.stderr or '')[-4000:]
    if proc.returncode != 0 or probe.get('ok') is not True:
        raise SelfCheckError(
            'cuda', 'allocation+synchronize',
            dict(returncode=proc.returncode,
                 error_type=probe.get('error_type'),
                 error=probe.get('error'),
                 tensor_sum=probe.get('tensor_sum')),
            dict(returncode=0, tensor_sum=1.0),
            'CUDA self-check failed on device %r'
            % (probe.get('cuda_visible_devices') or probe.get('selected_device')),
            dict(probe=probe, interpreter=str(interpreter),
                 traceback=probe.get('traceback')))
    return probe


def run_selfcheck(package=PACKAGE, out_dir=None, task=None, _cuda_check=None,
                  _materialize=None):
    """Budget + real-CUDA pre-launch self-check; never starts training."""
    task = _task(task)
    out_dir = Path(out_dir) if out_dir else Path(package).resolve().parent / 'selfcheck'
    out_dir.mkdir(parents=True, exist_ok=True)
    result = dict(schema=SCHEMA_SELFCHECK, ok=False, stage=None, task=task,
                  package=str(Path(package).resolve()))
    scratch = Path(tempfile.mkdtemp(prefix='gs_q2_selfcheck_', dir=str(out_dir)))
    try:
        with stop_entry._stop_patches(stop_entry.INDEX):
            with _task_arm_config(task), _task_train_command(task):
                materialize = _materialize or _materialize_budget_documents
                docs = materialize(Path(package), scratch / 'attempt')
        budget = validate_budget_documents(
            docs['plan'], docs['publisher_plan'], docs['r3'], docs['commands'],
            docs['window'], docs['facts'], docs['fixed40'], task=task)
        result.update(stage='cuda', budget=budget,
                      device=os.environ.get('CUDA_VISIBLE_DEVICES') or '0')
        cuda_check = _cuda_check or _cuda_selfcheck
        result['cuda'] = cuda_check(budget['train_python'])
        result.update(ok=True, stage='passed')
    except SelfCheckError as exc:
        result['error'] = exc.payload
        if result.get('stage') is None:
            result['stage'] = exc.payload.get('stage')
    except Exception as exc:  # noqa: BLE001 - recorded, never retried
        import traceback
        result['error'] = dict(
            schema=SCHEMA_SELFCHECK, ok=False, stage=result.get('stage') or 'budget',
            field='unexpected_exception', actual=type(exc).__name__,
            expected='no exception', message=str(exc),
            failure=str(exc), traceback=traceback.format_exc())
    finally:
        import shutil
        shutil.rmtree(scratch, ignore_errors=True)
    (out_dir / 'selfcheck.json').write_text(
        json.dumps(result, indent=2, sort_keys=True) + '\n')
    if not result.get('ok'):
        err = result.get('error') or {}
        sys.stderr.write('[GS-Q2 selfcheck] FAILED stage=%s field=%s '
                         'actual=%r expected=%r: %s\n'
                         % (result.get('stage'), err.get('field'),
                            err.get('actual'), err.get('expected'),
                            err.get('message')))
    return result


def _task_build_release_plan(facts, run_id, targets_sec=None, rate=base.RATE,
                             hard_limit_sec=HARD_LIMIT_SEC):
    """Keep the 140 s input target and add the explicit 160 s train budget."""
    if targets_sec is None:
        targets_sec = (INPUT_TARGET_SEC,)
    plan = _ORIGINAL_BUILD_RELEASE_PLAN(
        facts, run_id, targets_sec, rate, hard_limit_sec=HARD_LIMIT_SEC)
    plan['deadline_offset_sec'] = BUDGET_SEC
    plan['deadline_definition'] = 'ready + deadline_offset_sec (explicit 160 s budget)'
    return plan


def _task_build_commands(written, facts, dataset):
    """Add the explicit budget only to the ctl_s0 publisher argv."""
    commands = _ORIGINAL_BUILD_COMMANDS(written, facts, dataset)
    publisher = commands['publisher'].get('ctl_s0')
    if publisher is not None:
        publisher += ['--deadline-offset-sec', '%.1f' % BUDGET_SEC]
    return commands


# Task-local, process-wide wiring.  It only changes this adapter's imports; the
# production modules keep their defaults for every other caller.
_ORIGINAL_BUILD_RELEASE_PLAN = base.build_release_plan
_ORIGINAL_BUILD_COMMANDS = runner.build_commands
runner.TARGETS_SEC = (INPUT_TARGET_SEC,)
runner.DEADLINE_OFFSET_SEC = BUDGET_SEC
n5.TARGETS_SEC = (INPUT_TARGET_SEC,)
n5.DEADLINE_OFFSET_SEC = BUDGET_SEC
base.HARD_LIMIT_SEC = HARD_LIMIT_SEC
base.build_release_plan = _task_build_release_plan
runner.build_commands = _task_build_commands


def input_window(facts=None):
    """Expected released records for the unchanged 140 s input window."""
    facts = facts or base.load_bag_facts()
    return base.published_window(facts, INPUT_TARGET_SEC)


def prepare(package=PACKAGE, task=None):
    task = _task(task)
    package = Path(package).resolve()
    with _task_arm_config(task), _task_train_command(task):
        report = runner.prepare(
            package=package,
            terminal_eval_manifest=TERMINAL,
            dataset=ROOT,
            run_ids=('ctl_s0',),
            pose_alternatives=ALTERNATIVES,
        )
    # Record the terminal checkpoint path in the arm config for audit.
    cfg_path = package / 'runs' / 'ctl_s0' / 'slam_cfg.json'
    cfg = _read(cfg_path)
    cfg['tmr_terminal_checkpoint_dir'] = str(
        package / 'runs' / 'ctl_s0' / 'terminal_checkpoint')
    cfg['provider_new_frame_priority_n'] = task['provider_priority_n']
    cfg['publish_dynamic_voxels'] = task['publish_dynamic_voxels']
    if not task['inrun_terminal_eval']:
        cfg['tmr_terminal_eval_manifest'] = ''
        cfg['tmr_terminal_eval_alternatives'] = ''
    cfg_path.write_text(json.dumps(cfg, indent=2, sort_keys=True) + '\n')

    plan = _read(package / 'runs' / 'ctl_s0' / 'release_plan.json')
    if float(plan.get('target_progress_sec')) != INPUT_TARGET_SEC:
        raise SystemExit('release plan input target is not %.3f s' % INPUT_TARGET_SEC)
    if float(plan.get('deadline_offset_sec')) != BUDGET_SEC:
        raise SystemExit('release plan deadline offset is not %.3f s' % BUDGET_SEC)
    if float(plan.get('hard_limit_sec')) != HARD_LIMIT_SEC:
        raise SystemExit('release plan hard limit is not %.3f s' % HARD_LIMIT_SEC)
    commands = _read(package / 'commands.json')
    publisher = commands['publisher']['ctl_s0']
    if publisher[publisher.index('--target-progress') + 1] != '%.1f' % INPUT_TARGET_SEC:
        raise SystemExit('publisher target is not %.1f s' % INPUT_TARGET_SEC)
    if publisher[publisher.index('--deadline-offset-sec') + 1] != '%.1f' % BUDGET_SEC:
        raise SystemExit('publisher deadline offset is not %.1f s' % BUDGET_SEC)

    window = report['input_window']
    if window['expected_published_total'] + window['excluded_after_target'] != \
            window['full_bag_record_count']:
        raise SystemExit('published window does not reconcile with the full bag')
    return report


@contextmanager
def _task_train_command(task=None):
    """Append the terminal checkpoint path on top of the stop-gate wrapper."""
    task = _task(task)
    old_train = runner._train_command

    def train_command(dataset, paths, cfg, run_id):
        cmd = old_train(dataset, paths, cfg, run_id)
        if not task['inrun_terminal_eval']:
            # GS-S2: the frozen watermark refusal is not allowed to abort the
            # training process before FlowLedger.close().  The real check is
            # untouched; this run simply uses the offline subset path below.
            _set_flag(cmd, '--tmr_terminal_eval_manifest', '')
            _set_flag(cmd, '--tmr_terminal_eval_alternatives', '')
        cmd += [
            '--tmr_terminal_checkpoint_dir',
            str(Path(paths['run_dir']) / 'terminal_checkpoint'),
        ]
        return cmd

    runner._train_command = train_command
    try:
        yield
    finally:
        runner._train_command = old_train


def run(package=PACKAGE, execute=False, selfcheck_out=None, task=None,
        _selfcheck=None, _runner_run=None):
    if not execute:
        raise SystemExit('refusing to start a GPU/ROS run without --execute')
    task = _task(task)
    package = Path(package).resolve()
    window = input_window()

    # Pre-launch gate: budget documents first, then a real CUDA allocation on
    # the selected device.  A failure exits non-zero without starting any
    # publisher/train process; nothing is retried or re-budgeted.
    if _selfcheck is not None:
        check = _selfcheck(package)
    else:
        check = run_selfcheck(package, out_dir=selfcheck_out, task=task)
    if check.get('ok') is not True:
        return dict(ok=False, status='selfcheck_failed', task=task,
                    stage=check.get('stage'), selfcheck=check,
                    first_failure_stops=True, no_retry=True,
                    training_started=False)

    # The stop gate still owns C = D - 0.500 s.  Only the task-local margin
    # patch is reused; no stop semantics are changed.
    execute_run = _runner_run or runner.run
    with stop_entry._stop_patches(stop_entry.INDEX), \
            _task_arm_config(task), _task_train_command(task):
        result = execute_run(
            package=package, execute=True, arm=RUN_ID,
            expected_published_total=window['expected_published_total'])
    result = dict(result)
    result.setdefault('selfcheck', check)
    result['task'] = task
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'run', 'window'))
    parser.add_argument('--package', default=str(PACKAGE))
    parser.add_argument('--selfcheck-out', default='',
                        help='directory for the pre-launch selfcheck JSON '
                             '(default <package>/../selfcheck)')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--provider-priority-n', type=int, default=0,
                        help='GS-S2 ON value (default 0 keeps GS-Q2 behavior)')
    parser.add_argument('--publish-dynamic-voxels', choices=('on', 'off'),
                        default='on')
    parser.add_argument('--inrun-terminal-eval', choices=('on', 'off'),
                        default='on')
    args = parser.parse_args(argv)
    task = _task(dict(
        provider_priority_n=args.provider_priority_n,
        publish_dynamic_voxels=args.publish_dynamic_voxels == 'on',
        inrun_terminal_eval=args.inrun_terminal_eval == 'on'))
    exit_code = 0
    if args.mode == 'prepare':
        result = prepare(Path(args.package), task=task)
    elif args.mode == 'window':
        result = input_window()
    else:
        result = run(Path(args.package), execute=args.execute, task=task,
                     selfcheck_out=(Path(args.selfcheck_out)
                                    if args.selfcheck_out else None))
        exit_code = 0 if result.get('ok') is True else 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
