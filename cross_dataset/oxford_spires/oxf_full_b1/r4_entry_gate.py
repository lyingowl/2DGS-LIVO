#!/usr/bin/env python3
"""OXF-FULL-B1-R4/R5 thin entry adapter & fail-closed gate around R3 artifacts.

Delegates config construction, config/replay identity validation, R3 workcopy
checks, and post-train evaluation gating to ``oxf_full_b1_r3/config_and_gate_r3.py``
and ``oxf_full_b1_r3/build_b1_r3_workcopy.py`` without copying or relaxing R3
rules, and without modifying read-only R3 reference files.
"""
from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
R3_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1_r3'
R3_CFG_PATH = R3_DIR / 'config_and_gate_r3.py'
R3_BUILDER_PATH = R3_DIR / 'build_b1_r3_workcopy.py'

R1_FIXED_RUN_ID = '20261119T_oxf_full_b1_r1'
DEFAULT_R4_RUN_ID = '20261122T_oxf_full_b1_r4'
DEFAULT_SOURCE_BAG_RUN_ID = '20261119T_oxf_ram_fix'
DEFAULT_HARD_LIMIT_SEC = 480.0
DEFAULT_WORK_BUDGET_SEC = 419.0
DEFAULT_TARGET_PROGRESS_SEC = 360.0
DEFAULT_STOP_MARGIN_SEC = 0.5
DEFAULT_EVAL_BUDGET_SEC = 180.0

VALID_WATERMARK_KEYS = ('consumed_progress_max', 'admitted_progress_max', 'target_progress_sec')
BAD_STOP_STATUS_PREFIXES = ('insufficient', 'diagnostic_stop', 'stopped', 'abort', 'fail', 'error')


def load_r3_config_module():
    spec = importlib.util.spec_from_file_location('config_and_gate_r3', str(R3_CFG_PATH))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_r3_builder_module():
    spec = importlib.util.spec_from_file_location('build_b1_r3_workcopy', str(R3_BUILDER_PATH))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def verify_r3_workcopy_layout(workcopy_dir: str | Path) -> dict:
    """Verify an assembled workcopy contains the R3 source_bag_run_id interface."""
    wc = Path(workcopy_dir)
    causal_py = wc / 'utils' / 'causal_replay.py'
    train_py = wc / 'train_slam.py'
    tmr_py = wc / 'utils' / 'tmr_boundary.py'
    for req in (
        causal_py,
        train_py,
        tmr_py,
        wc / 'scene' / '__init__.py',
        wc / 'scene' / 'oxf_gate_pose_continuity.py',
    ):
        if not req.is_file():
            raise SystemExit(f'missing required R3 workcopy file: {req}')

    causal_txt = causal_py.read_text()
    train_txt = train_py.read_text()
    if 'resolve_release_plan_source_bag_run_id' not in causal_txt:
        raise SystemExit(f'stale non-R3 workcopy (missing resolver in {causal_py})')
    if 'resolve_release_plan_source_bag_run_id' not in train_txt:
        raise SystemExit(f'stale non-R3 workcopy (train_slam.py not wired to R3 resolver in {train_py})')

    spec = importlib.util.spec_from_file_location('_r4_wc_causal_replay', str(causal_py))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sig = inspect.signature(mod.CausalReplayBridge.__init__)
    if 'source_bag_run_id' not in sig.parameters:
        raise SystemExit('CausalReplayBridge.__init__ missing source_bag_run_id parameter')
    return {
        'workcopy': str(wc),
        'has_resolver': True,
        'has_source_bag_run_id_param': True,
    }


def _reject_reserved_r4_run_id(run_id: str, source_bag_run_id: str, cfg_mod):
    if not isinstance(run_id, str) or not run_id.strip() or run_id != run_id.strip():
        raise cfg_mod.ConfigValidationError(f'invalid R4 run_id: {run_id!r}')
    if run_id == R1_FIXED_RUN_ID:
        raise cfg_mod.ConfigValidationError(
            f'R1 fixed run_id {R1_FIXED_RUN_ID!r} must not be used for R4')
    if run_id == source_bag_run_id or run_id == DEFAULT_SOURCE_BAG_RUN_ID:
        raise cfg_mod.ConfigValidationError(
            f'training run_id {run_id!r} must not equal source_bag_run_id {DEFAULT_SOURCE_BAG_RUN_ID!r}')


def _reject_non_frozen_source_id(source_bag_run_id: str, cfg_mod):
    if not isinstance(source_bag_run_id, str) or not source_bag_run_id.strip() or source_bag_run_id != source_bag_run_id.strip():
        raise cfg_mod.ConfigValidationError(f'invalid source_bag_run_id: {source_bag_run_id!r}')
    if source_bag_run_id != DEFAULT_SOURCE_BAG_RUN_ID:
        raise cfg_mod.ConfigValidationError(
            f'source_bag_run_id {source_bag_run_id!r} != frozen FIX {DEFAULT_SOURCE_BAG_RUN_ID!r}')


def build_and_validate_r4_configs(
    rp_cand: dict,
    r3_cand: dict,
    *,
    run_id: str,
    source_bag_run_id: str,
    replay_dir: str | Path,
    split_path: str | Path,
    hard_limit_sec: float = DEFAULT_HARD_LIMIT_SEC,
    expected_r3_wall_budget_fn=None,
) -> tuple[dict, dict, dict]:
    """Construct & strictly validate R4 configs via config_and_gate_r3."""
    cfg_mod = load_r3_config_module()
    _reject_non_frozen_source_id(source_bag_run_id, cfg_mod)
    _reject_reserved_r4_run_id(run_id, source_bag_run_id, cfg_mod)

    if not isinstance(r3_cand, dict) or not isinstance(r3_cand.get('mapping'), dict) or not r3_cand['mapping']:
        raise cfg_mod.ConfigValidationError('r3_manifest_candidate missing non-empty mapping')
    if not isinstance(rp_cand, dict) or not isinstance(rp_cand.get('replay_dir'), str) or not rp_cand['replay_dir'].strip():
        raise cfg_mod.ConfigValidationError('release_plan_candidate missing replay_dir')

    cand_replay_resolved = Path(rp_cand['replay_dir']).resolve()
    req_replay_resolved = Path(replay_dir).resolve()
    if cand_replay_resolved != req_replay_resolved:
        raise cfg_mod.ConfigValidationError(
            f'release_plan_candidate.replay_dir {rp_cand["replay_dir"]!r} != replay_dir {str(replay_dir)!r}')

    cand_split = r3_cand.get('identity_split_manifest')
    if cand_split:
        if Path(str(cand_split)).resolve() != Path(split_path).resolve():
            raise cfg_mod.ConfigValidationError(
                f'r3_manifest_candidate.identity_split_manifest {cand_split!r} != {str(split_path)!r}')

    rp_in = dict(rp_cand)
    rp_in['replay_dir'] = str(replay_dir)

    rp, r3 = cfg_mod.build_b1_r3_configs(
        rp_in,
        r3_cand,
        run_id=run_id,
        source_bag_run_id=DEFAULT_SOURCE_BAG_RUN_ID,
        hard_limit_sec=float(hard_limit_sec),
    )
    actual_replay = cfg_mod.validate_b1_r3_configs(
        rp,
        r3,
        replay_dir,
        split_path,
        expected_source_bag_run_id=DEFAULT_SOURCE_BAG_RUN_ID,
        expected_r3_wall_budget_fn=expected_r3_wall_budget_fn,
    )
    return rp, r3, actual_replay


def validate_existing_r4_run_configs(
    run_dir: str | Path,
    replay_dir: str | Path,
    split_path: str | Path,
    *,
    expected_run_id: str,
    expected_source_bag_run_id: str = DEFAULT_SOURCE_BAG_RUN_ID,
) -> dict:
    """Validate prepared R4 workcopy and governance configs before train launch."""
    rdir = Path(run_dir)
    wc = rdir / 'workcopy'
    gov = rdir / 'governance'
    cfg_mod = load_r3_config_module()
    _reject_non_frozen_source_id(expected_source_bag_run_id, cfg_mod)
    _reject_reserved_r4_run_id(expected_run_id, expected_source_bag_run_id, cfg_mod)
    wc_info = verify_r3_workcopy_layout(wc)

    rp_path = gov / 'release_plan.json'
    r3_path = gov / 'r3_manifest.json'
    if not rp_path.is_file() or not r3_path.is_file():
        raise cfg_mod.ConfigValidationError(f'missing release_plan.json or r3_manifest.json under {gov}')
    rp = json.loads(rp_path.read_text())
    r3 = json.loads(r3_path.read_text())
    if rp.get('run_id') != expected_run_id:
        raise cfg_mod.ConfigValidationError(
            f'release_plan.run_id {rp.get("run_id")!r} != expected {expected_run_id!r}')

    sys.path.insert(0, str(wc))
    try:
        from utils.tmr_boundary import expected_r3_wall_budget_sec
        actual_replay = cfg_mod.validate_b1_r3_configs(
            rp,
            r3,
            replay_dir,
            split_path,
            expected_source_bag_run_id=DEFAULT_SOURCE_BAG_RUN_ID,
            expected_r3_wall_budget_fn=expected_r3_wall_budget_sec,
        )
    finally:
        if sys.path and sys.path[0] == str(wc):
            sys.path.pop(0)

    return {
        'run_id': expected_run_id,
        'source_bag_run_id': rp['source_bag_run_id'],
        'workcopy': wc_info,
        'replay_identity': actual_replay,
    }


def _load_json_dict(path: Path, missing_reason: str, corrupt_reason: str) -> tuple[dict | None, list[str]]:
    if not path.is_file():
        return None, [missing_reason]
    try:
        obj = json.loads(path.read_text())
    except Exception:
        return None, [corrupt_reason]
    if not isinstance(obj, dict):
        return None, [corrupt_reason]
    return obj, []


def _is_finite_number(val) -> bool:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def _inspect_r4_closure(rdir: Path) -> tuple[str | None, list[str]]:
    """Structurally inspect r4/events.jsonl (and integrity_service.json if present)."""
    r4_events = rdir / 'r4' / 'events.jsonl'
    if not r4_events.is_file() or r4_events.stat().st_size == 0:
        return None, ['missing_or_empty_r4_events_jsonl']

    closure_stage = None
    reasons = []
    for ln in r4_events.read_text().splitlines():
        if not ln.strip():
            continue
        try:
            row = json.loads(ln)
        except Exception:
            reasons.append('corrupt_r4_event_line')
            break
        if not isinstance(row, dict):
            reasons.append('corrupt_r4_event_line')
            break
        stage = row.get('stage')
        if stage in ('run_end', 'flow_closed'):
            closure_stage = stage

    if not reasons and closure_stage is None:
        reasons.append('r4_events_not_closed')

    integrity_path = rdir / 'r4' / 'integrity_service.json'
    if integrity_path.is_file():
        _, int_reasons = _load_json_dict(integrity_path, 'missing_r4_integrity', 'corrupt_r4_integrity_service')
        reasons.extend(int_reasons)

    return closure_stage, reasons


def _verify_terminal_manifest(rdir: Path) -> tuple[dict | None, list[str]]:
    term_path = rdir / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json'
    term, reasons = _load_json_dict(term_path, 'missing_r3_terminal_manifest', 'unreadable_r3_terminal_manifest')
    if term is None:
        return None, reasons
    if term.get('schema') != 'tmr-terminal-v1':
        reasons.append(f'invalid_r3_terminal_schema:{term.get("schema")}')
    if term.get('deadline_known') is not True:
        reasons.append('r3_terminal_deadline_unknown')
    if term.get('deadline_reached') is not True:
        reasons.append('r3_terminal_deadline_not_reached')
    if term.get('stop_gate_valid') is False:
        reasons.append('r3_terminal_stop_gate_invalid')
    cmax = term.get('consumed_progress_max')
    if not _is_finite_number(cmax) or float(cmax) <= 0.0:
        reasons.append('r3_terminal_invalid_consumed_progress_max')
    return term, reasons


def _verify_guard_and_watermark(rdir: Path, term: dict | None) -> tuple[dict | None, list[str]]:
    guard_path = rdir / 'governance' / 'guard_status.json'
    guard, reasons = _load_json_dict(guard_path, 'missing_guard_status', 'unreadable_guard_status')
    if guard is None:
        return None, reasons

    if guard.get('schema') != 'oxford-guard-status-v2':
        reasons.append(f'invalid_guard_schema:{guard.get("schema")}')
    state = guard.get('state')
    if state != 'child_exit':
        if state == 'terminated':
            reasons.append('guard_terminated')
        else:
            reasons.append(f'guard_state_not_child_exit:{state}')
    exit_code = guard.get('exit_code')
    if type(exit_code) is not int or exit_code != 0:
        reasons.append(f'guard_exit_code_not_zero:{exit_code}')
    if guard.get('termination_reason') is not None:
        reasons.append(f'guard_termination_reason_present:{guard.get("termination_reason")}')
    if guard.get('group_reaped') is not True:
        reasons.append('guard_group_not_reaped')
    ready_wall = guard.get('ready_wall_sec')
    if not _is_finite_number(ready_wall) or float(ready_wall) <= 0.0:
        reasons.append('guard_ready_wall_missing')

    expected_term_path = (rdir / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json').resolve()
    wm_path_field = guard.get('watermark_path')
    if wm_path_field:
        try:
            if Path(str(wm_path_field)).resolve() != expected_term_path:
                reasons.append('guard_watermark_path_mismatch')
        except Exception:
            reasons.append('guard_watermark_path_invalid')

    wm = guard.get('watermark')
    if not isinstance(wm, dict):
        reasons.append('guard_watermark_missing')
        return guard, reasons

    wm_status = wm.get('status')
    if wm_status != 'ok':
        reasons.append(f'guard_watermark_not_ok:{wm_status}')
        return guard, reasons

    wm_inner_path = wm.get('path')
    if not isinstance(wm_inner_path, str) or not wm_inner_path.strip():
        reasons.append('guard_watermark_inner_path_missing')
    else:
        try:
            if Path(wm_inner_path).resolve() != expected_term_path:
                reasons.append('guard_watermark_inner_path_mismatch')
        except Exception:
            reasons.append('guard_watermark_inner_path_invalid')

    source_key = wm.get('source_key')
    if source_key not in VALID_WATERMARK_KEYS:
        reasons.append(f'guard_watermark_invalid_source_key:{source_key}')
        return guard, reasons

    wm_val = wm.get('value')
    if not _is_finite_number(wm_val) or float(wm_val) <= 0.0:
        reasons.append(f'guard_watermark_invalid_value:{wm_val}')
        return guard, reasons

    if term is not None:
        term_val = term.get(source_key)
        if not _is_finite_number(term_val) or float(term_val) <= 0.0:
            reasons.append('guard_watermark_terminal_key_invalid')
        elif abs(float(term_val) - float(wm_val)) > 1e-6:
            reasons.append('guard_watermark_value_mismatch')

    return guard, reasons


def _verify_checkpoint_cpu(rdir: Path) -> tuple[list[str], str, list[str]]:
    ckpt_dir = rdir / 'terminal_checkpoint'
    pths = sorted(ckpt_dir.glob('*.pth')) if ckpt_dir.is_dir() else []
    if not pths:
        return [], 'none', ['missing_recoverable_checkpoint']
    if len(pths) > 1:
        return [p.name for p in pths], 'ambiguous', ['ambiguous_multiple_checkpoints']
    ckpt = pths[0]
    if ckpt.stat().st_size <= 0:
        return [ckpt.name], 'empty', ['empty_checkpoint_file']

    import torch
    try:
        try:
            payload = torch.load(str(ckpt), map_location='cpu', weights_only=False)
        except TypeError:
            payload = torch.load(str(ckpt), map_location='cpu')
    except Exception:
        return [ckpt.name], 'torch_load_failed', ['unreadable_or_invalid_checkpoint']

    if (not isinstance(payload, (tuple, list))
            or len(payload) != 2
            or not isinstance(payload[0], (tuple, list))
            or len(payload[0]) == 0
            or type(payload[1]) is not int
            or payload[1] <= 0):
        return [ckpt.name], 'invalid_tuple_schema', ['unreadable_or_invalid_checkpoint']

    return [ckpt.name], 'torch_load_cpu_tuple_verified', []


def check_train_run_ready_for_eval_r4(run_dir: str | Path) -> dict:
    """Post-train R4/R5 evaluation readiness gate (strict fail-closed).

    Enforces:
      - Mandatory ``governance/release_plan.json`` and ``governance/r3_manifest.json``
        validated through ``config_and_gate_r3.validate_b1_r3_configs`` against the
        frozen FIX replay and non-R1/non-source ``run_id``.
      - Mandatory ``governance/guard_status.json`` (``oxford-guard-status-v2``,
        ``state == 'child_exit'``, ``exit_code == 0``, ``termination_reason is None``,
        ``group_reaped is True``, finite ``ready_wall_sec``, and ``watermark.status == 'ok'``
        matching ``model/tmr_r3/terminal/manifest.json``).
      - Clean leak watchdog, valid runtime READY matching ``release_plan.run_id``,
        non-stopped R3 events/manifest, valid ``tmr-terminal-v1`` terminal manifest,
        CPU-loadable ``(model_args, iteration)`` checkpoint, and structurally closed
        ``r4/events.jsonl`` (``run_end`` or ``flow_closed`` with zero corrupt lines).
    """
    rdir = Path(run_dir)
    cfg_mod = load_r3_config_module()
    reasons: list[str] = []

    if (rdir / 'LEAK_STOP_ABORT.json').exists():
        reasons.append('leak_stop_abort_present')

    wd, wd_reasons = _load_json_dict(
        rdir / 'governance' / 'leak_watchdog_status.json',
        'missing_leak_watchdog_status',
        'unreadable_leak_watchdog_status',
    )
    reasons.extend(wd_reasons)
    if wd is not None:
        try:
            if wd.get('status') != 'clean' or int(wd.get('leaks_detected', 1)) != 0:
                reasons.append('watchdog_not_clean')
        except Exception:
            reasons.append('unreadable_leak_watchdog_status')

    rp, rp_reasons = _load_json_dict(
        rdir / 'governance' / 'release_plan.json',
        'missing_release_plan',
        'unreadable_release_plan',
    )
    reasons.extend(rp_reasons)

    r3_cfg, r3_cfg_reasons = _load_json_dict(
        rdir / 'governance' / 'r3_manifest.json',
        'missing_r3_manifest_config',
        'unreadable_r3_manifest_config',
    )
    reasons.extend(r3_cfg_reasons)

    replay_identity = None
    if rp is not None and r3_cfg is not None:
        try:
            _reject_non_frozen_source_id(rp.get('source_bag_run_id'), cfg_mod)
            _reject_reserved_r4_run_id(rp.get('run_id'), rp.get('source_bag_run_id'), cfg_mod)
            rp_replay = rp.get('replay_dir')
            r3_split = r3_cfg.get('identity_split_manifest')
            if not isinstance(rp_replay, str) or not rp_replay.strip():
                raise cfg_mod.ConfigValidationError('release_plan missing replay_dir')
            if not isinstance(r3_split, str) or not r3_split.strip():
                raise cfg_mod.ConfigValidationError('r3_manifest missing identity_split_manifest')
            expected_budget_fn = None
            wc = rdir / 'workcopy'
            wc_tmr = wc / 'utils' / 'tmr_boundary.py'
            if wc_tmr.is_file():
                sys.path.insert(0, str(wc))
                try:
                    spec = importlib.util.spec_from_file_location('_r4_gate_wc_tmr', str(wc_tmr))
                    tmr_mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(tmr_mod)
                    expected_budget_fn = tmr_mod.expected_r3_wall_budget_sec
                finally:
                    if sys.path and sys.path[0] == str(wc):
                        sys.path.pop(0)
            replay_identity = cfg_mod.validate_b1_r3_configs(
                rp,
                r3_cfg,
                rp_replay,
                r3_split,
                expected_source_bag_run_id=DEFAULT_SOURCE_BAG_RUN_ID,
                expected_r3_wall_budget_fn=expected_budget_fn,
            )
        except Exception as exc:
            reasons.append(f'r4_config_invalid:{exc}')

    ready, ready_reasons = _load_json_dict(
        rdir / 'governance' / 'ready_runtime.json',
        'missing_ready_runtime',
        'unreadable_ready_runtime',
    )
    reasons.extend(ready_reasons)
    if ready is not None:
        try:
            if ready.get('state') != 'runtime-ready':
                reasons.append(f'invalid_ready_state:{ready.get("state")}')
            if bool(ready.get('bootstrap_timeout', False)):
                reasons.append('ready_bootstrap_timeout')
            if int(ready.get('prefix_released_events') or 0) < 2:
                reasons.append('insufficient_prefix_released_events')
            ready_run_id = ready.get('run_id')
            if not isinstance(ready_run_id, str) or not ready_run_id.strip():
                reasons.append('ready_missing_run_id')
            else:
                if ready_run_id == DEFAULT_SOURCE_BAG_RUN_ID or ready_run_id == R1_FIXED_RUN_ID:
                    reasons.append('ready_run_id_conflated_with_source')
                if rp is not None and rp.get('run_id') and ready_run_id != rp.get('run_id'):
                    reasons.append('ready_run_id_mismatch')
        except Exception:
            reasons.append('unreadable_ready_runtime')

    r3_events_path = rdir / 'model' / 'tmr_r3' / 'events.jsonl'
    if not r3_events_path.is_file():
        reasons.append('missing_r3_events')
    else:
        ev_lines = [ln for ln in r3_events_path.read_text().splitlines() if ln.strip()]
        if not ev_lines:
            reasons.append('empty_r3_events')
        else:
            for ln in ev_lines:
                try:
                    ev = json.loads(ln)
                except Exception:
                    reasons.append('corrupt_r3_event')
                    break
                if not isinstance(ev, dict):
                    reasons.append('corrupt_r3_event')
                    break
                if ev.get('event') == 'measurement_stopped':
                    reasons.append('r3_measurement_stopped')
                    break

    r3m, r3m_reasons = _load_json_dict(
        rdir / 'model' / 'tmr_r3' / 'manifest.json',
        'missing_r3_manifest',
        'unreadable_r3_manifest',
    )
    reasons.extend(r3m_reasons)
    if r3m is not None:
        ss = str(r3m.get('stop_status') or '').strip()
        ss_low = ss.lower()
        if not ss or any(ss_low.startswith(p) for p in BAD_STOP_STATUS_PREFIXES) or 'measurement_stopped' in ss_low:
            reasons.append(f'r3_stop_status:{ss or "missing"}')
        if r3m.get('terminal_missing') is not None:
            reasons.append('r3_terminal_missing_recorded')
        sg = r3m.get('stop_gate')
        if isinstance(sg, dict) and sg.get('enabled') is True and sg.get('valid') is not True:
            reasons.append('r3_stop_gate_invalid')

    term_manifest, term_reasons = _verify_terminal_manifest(rdir)
    reasons.extend(term_reasons)

    guard, guard_reasons = _verify_guard_and_watermark(rdir, term_manifest)
    reasons.extend(guard_reasons)

    ckpt_names, ckpt_method, ckpt_reasons = _verify_checkpoint_cpu(rdir)
    reasons.extend(ckpt_reasons)

    closure_stage, r4_reasons = _inspect_r4_closure(rdir)
    reasons.extend(r4_reasons)

    # Also cross-check upstream R3 gate directly: only 'r4_events_not_closed' is
    # tolerated when our structural R4 check verified real FlowLedger 'run_end'.
    if not reasons:
        try:
            cfg_mod.check_train_run_ready_for_eval(rdir)
        except cfg_mod.EvalGateError as exc:
            msg = str(exc)
            prefix = f'refusing evaluation for {rdir}: '
            if not msg.startswith(prefix):
                raise
            r3_reasons = [r.strip() for r in msg[len(prefix):].split(',') if r.strip()]
            if closure_stage == 'run_end' and r3_reasons == ['r4_events_not_closed']:
                pass
            else:
                raise

    if reasons:
        raise cfg_mod.EvalGateError(f'refusing evaluation for {rdir}: ' + ', '.join(reasons))

    return {
        'run_dir': str(rdir),
        'run_id': rp['run_id'],
        'source_bag_run_id': rp['source_bag_run_id'],
        'replay_identity': replay_identity,
        'guard': {
            'schema': guard.get('schema'),
            'state': guard.get('state'),
            'exit_code': guard.get('exit_code'),
            'group_reaped': guard.get('group_reaped'),
            'ready_wall_sec': guard.get('ready_wall_sec'),
            'watermark': guard.get('watermark'),
        },
        'ready': ready,
        'watchdog': wd,
        'checkpoints': ckpt_names,
        'checkpoint_verification': ckpt_method,
        'r4_closure_stage': closure_stage,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description='OXF-FULL-B1-R4/R5 entry gate CLI')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_tr = sub.add_parser('check-train')
    p_tr.add_argument('--run-dir', required=True)
    p_tr.add_argument('--replay-dir', required=True)
    p_tr.add_argument('--split', required=True)
    p_tr.add_argument('--run-id', required=True)
    p_tr.add_argument('--source-bag-run-id', default=DEFAULT_SOURCE_BAG_RUN_ID)

    p_ev = sub.add_parser('check-eval')
    p_ev.add_argument('--run-dir', required=True)

    args = ap.parse_args(argv)
    try:
        if args.cmd == 'check-train':
            res = validate_existing_r4_run_configs(
                args.run_dir,
                args.replay_dir,
                args.split,
                expected_run_id=args.run_id,
                expected_source_bag_run_id=args.source_bag_run_id,
            )
            print(json.dumps(res, sort_keys=True))
            return 0
        if args.cmd == 'check-eval':
            res = check_train_run_ready_for_eval_r4(args.run_dir)
            print(json.dumps(res, sort_keys=True))
            return 0
    except Exception as exc:
        print(f'[R4-GATE] ERROR: {exc}', file=sys.stderr)
        return 2
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
