#!/usr/bin/env python3
"""Strict CPU configuration & caller evaluation gates for OXF-FULL-B1-R3.

Pure CPU, zero CUDA/ROS side effects. Provides:
1. ``build_b1_r3_configs``: materializes release_plan & r3_manifest from the
   approved CPU-FIX candidates with ``source_bag_run_id`` explicitly separated
   from training ``run_id``.
2. ``validate_b1_r3_configs``: fail-closed check rejecting empty/missing
   ``source_bag_run_id``, relaxed R3 ``mapping.bag_run_id`` (``None`` or
   training ``run_id``), conflated ``run_id == source_bag_run_id``, or mismatched
   actual replay identity on disk (e.g., global8 vs FIX).
3. ``check_train_run_ready_for_eval``: strict caller/evaluation gate that never
   authorizes evaluation from ``exit_code == 0`` alone; enforces leak-clean
   status, runtime READY marker, absence of R3 ``measurement_stopped``, closed
   R4 ``events.jsonl``, and recoverable ``terminal_checkpoint/*.pth``.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

FROZEN_FIX_BAG_RUN_ID = '20261119T_oxf_ram_fix'
STALE_BUDGET_NUMS = {140.0, 160.0, 170.0}


class ConfigValidationError(ValueError):
    pass


class EvalGateError(RuntimeError):
    pass


def _check_not_stale_num(val, label):
    if val is None or isinstance(val, bool):
        return
    try:
        num = float(val)
    except (TypeError, ValueError):
        return
    if not math.isfinite(num) or num in STALE_BUDGET_NUMS:
        raise ConfigValidationError(f'stale/invalid budget value in {label}: {val!r}')


def inspect_replay_identity(replay_dir: Path) -> dict:
    """Inspect actual replay directory manifest & first records without CUDA."""
    rdir = Path(replay_dir)
    manifest = rdir / 'manifest.jsonl'
    if not manifest.is_file():
        raise ConfigValidationError(f'missing replay manifest: {manifest}')
    rows = [json.loads(ln) for ln in manifest.read_text().splitlines() if ln.strip()]
    kfs = [r for r in rows if r.get('type') == 'keyframe']
    pcs = [r for r in rows if r.get('type') == 'pointcloud']
    if not kfs or not pcs:
        raise ConfigValidationError(f'incomplete replay streams in {rdir}: kf={len(kfs)} pc={len(pcs)}')

    with np.load(rdir / kfs[0]['path'], allow_pickle=False) as d0:
        kf0_src = float(d0['header_ts'])
        kf0_recv = float(d0['recv_ts'])
        kf0_uid = str(d0['oxford_source_uid'])
    with np.load(rdir / pcs[0]['path'], allow_pickle=False) as p0:
        pc0_src = float(int(p0['oxford_reference_ns'])) / 1e9
        pc0_recv = float(p0['recv_ts'])
        pc0_cuid = str(p0['oxford_color_source_uid'])

    parent = rdir.resolve().parent
    bridge_replay_dir = None
    bs_path = parent / 'bridge_status.json'
    if bs_path.is_file():
        bs = json.loads(bs_path.read_text())
        bridge_replay_dir = bs.get('replay_dir')

    return {
        'parent_run_name': parent.name,
        'bridge_replay_dir': bridge_replay_dir,
        'events_total': len(kfs) + len(pcs),
        'keyframes_total': len(kfs),
        'clouds_total': len(pcs),
        'source_first_head': min(kf0_src, pc0_src),
        'kf0_uid': kf0_uid,
        'kf0_recv_ts': kf0_recv,
        'pc0_color_uid': pc0_cuid,
        'pc0_recv_ts': pc0_recv,
    }


def build_b1_r3_configs(
    rp_cand: dict,
    r3_cand: dict,
    *,
    run_id: str,
    source_bag_run_id: str = FROZEN_FIX_BAG_RUN_ID,
    hard_limit_sec: float = 480.0,
) -> tuple[dict, dict]:
    """Build B1-R3 release_plan and r3_manifest keeping run_id != source_bag_run_id."""
    if not isinstance(run_id, str) or not run_id.strip():
        raise ConfigValidationError('run_id must be a non-empty string')
    if not isinstance(source_bag_run_id, str) or not source_bag_run_id.strip():
        raise ConfigValidationError('source_bag_run_id must be a non-empty string')
    if run_id == source_bag_run_id:
        raise ConfigValidationError('training run_id must not equal frozen source_bag_run_id')

    rp = dict(rp_cand)
    rp.pop('recommended_safe_hard_limit_sec', None)
    rp.update({
        'status': 'APPROVED_FOR_OXF_FULL_B1_R3',
        'run_id': run_id,
        'source_bag_run_id': source_bag_run_id,
        'target_progress_sec': 360.0,
        'rate': 1.0,
        'ready_budget_sec': 419.0,
        'hard_limit_sec': float(hard_limit_sec),
        'stop_margin_sec': 0.5,
        'deadline_offset_sec': 419.0,
        'deadline_definition': (
            'internal R3/R4 StopGate closes new work at C = real READY + 418.5 s '
            'and shared terminal deadline D = real READY + 419.0 s (after replay end READY + 418.039 s); '
            f'binding external guard hard limit is launch + {float(hard_limit_sec):.1f} s'
        ),
        'first_remaining_progress_sec': None,
    })

    r3 = dict(r3_cand)
    mapping = dict(r3.get('mapping') or {})
    mapping['bag_run_id'] = source_bag_run_id
    r3.update({
        'status': 'APPROVED_FOR_OXF_FULL_B1_R3',
        'run_id': run_id,
        'mapping': mapping,
        'target_progress_sec': 360.0,
        'targets_sec': [360.0],
        'checkpoint_targets_sec': [360.0],
        'wall_budget_sec': 419.0,
        'deadline_offset_sec': 419.0,
        'external_guard_hard_limit_sec': float(hard_limit_sec),
        'external_guard_anchor': 'process_launch_monotonic',
    })
    return rp, r3


def validate_b1_r3_configs(
    rp: dict,
    r3: dict,
    replay_dir: str | Path,
    split_path: str | Path,
    *,
    expected_source_bag_run_id: str = FROZEN_FIX_BAG_RUN_ID,
    expected_r3_wall_budget_fn=None,
) -> dict:
    """Strict fail-closed validator for B1-R3 release_plan, r3_manifest, and replay identity."""
    replay_path = Path(replay_dir)
    split_p = Path(split_path)
    if not split_p.is_file():
        raise ConfigValidationError(f'missing split manifest: {split_p}')

    for name, obj in (('release_plan', rp), ('r3_manifest', r3)):
        st = str(obj.get('status', ''))
        if 'DRAFT' in st.upper() or 'UNAPPROVED' in st.upper() or not st.startswith('APPROVED_'):
            raise ConfigValidationError(f'{name} not approved: status={st!r}')

    rp_run_id = rp.get('run_id')
    r3_run_id = r3.get('run_id')
    if not isinstance(rp_run_id, str) or not rp_run_id.strip():
        raise ConfigValidationError(f'invalid release_plan.run_id: {rp_run_id!r}')
    if rp_run_id != r3_run_id:
        raise ConfigValidationError(f'run_id mismatch: release_plan={rp_run_id!r} vs r3={r3_run_id!r}')

    if 'source_bag_run_id' not in rp:
        raise ConfigValidationError('release_plan missing explicit source_bag_run_id')
    src_bag_id = rp.get('source_bag_run_id')
    if not isinstance(src_bag_id, str) or not src_bag_id.strip() or src_bag_id != src_bag_id.strip():
        raise ConfigValidationError(f'release_plan.source_bag_run_id invalid/empty: {src_bag_id!r}')
    if src_bag_id != expected_source_bag_run_id:
        raise ConfigValidationError(
            f'release_plan.source_bag_run_id {src_bag_id!r} != frozen FIX {expected_source_bag_run_id!r}')
    if rp_run_id == src_bag_id:
        raise ConfigValidationError(
            f'training run_id {rp_run_id!r} must not equal frozen source_bag_run_id {src_bag_id!r}')

    r3_bag_id = (r3.get('mapping') or {}).get('bag_run_id')
    if not isinstance(r3_bag_id, str) or not r3_bag_id.strip():
        raise ConfigValidationError(f'r3_manifest.mapping.bag_run_id must not be null/empty: {r3_bag_id!r}')
    if r3_bag_id != src_bag_id:
        raise ConfigValidationError(
            f'r3_manifest.mapping.bag_run_id {r3_bag_id!r} != release_plan.source_bag_run_id {src_bag_id!r}')

    if rp.get('replay_dir') != str(replay_path):
        raise ConfigValidationError(
            f'release_plan.replay_dir {rp.get("replay_dir")!r} != {str(replay_path)!r}')
    if r3.get('identity_split_manifest') != str(split_p):
        raise ConfigValidationError('r3_manifest.identity_split_manifest mismatch')
    if r3.get('runtime_ready_required') is not True:
        raise ConfigValidationError('r3_manifest.runtime_ready_required must be True')

    if float(rp.get('hard_limit_sec', 0)) != 480.0:
        raise ConfigValidationError(f'release_plan.hard_limit_sec must be 480.0, got {rp.get("hard_limit_sec")!r}')
    if float(rp.get('ready_budget_sec', 0)) != 419.0 or float(rp.get('deadline_offset_sec', 0)) != 419.0:
        raise ConfigValidationError('release_plan ready_budget_sec / deadline_offset_sec must be 419.0')
    if float(rp.get('target_progress_sec', 0)) != 360.0 or float(rp.get('rate', 0)) != 1.0:
        raise ConfigValidationError('release_plan target_progress_sec=360.0 and rate=1.0 required')
    if rp.get('first_remaining_progress_sec') is not None:
        raise ConfigValidationError('release_plan.first_remaining_progress_sec must be null before READY')
    if float(r3.get('wall_budget_sec', 0)) != 419.0 or float(r3.get('deadline_offset_sec', 0)) != 419.0:
        raise ConfigValidationError('r3_manifest wall_budget_sec / deadline_offset_sec must be 419.0')
    if float(r3.get('target_progress_sec', 0)) != 360.0:
        raise ConfigValidationError('r3_manifest.target_progress_sec must be 360.0')
    if r3.get('targets_sec') != [360.0] or r3.get('checkpoint_targets_sec') != [360.0]:
        raise ConfigValidationError('r3_manifest targets_sec and checkpoint_targets_sec must be [360.0]')
    if float(r3.get('external_guard_hard_limit_sec', 0)) != 480.0:
        raise ConfigValidationError('r3_manifest.external_guard_hard_limit_sec must be 480.0')

    for key in ('target_progress_sec', 'ready_budget_sec', 'deadline_offset_sec',
                'hard_limit_sec', 'ready_sec', 'work_sec', 'budget_sec',
                'wall_budget_sec', 'external_guard_hard_limit_sec'):
        _check_not_stale_num(rp.get(key), f'release_plan.{key}')
        _check_not_stale_num(r3.get(key), f'r3_manifest.{key}')
    for seq_key in ('targets_sec', 'checkpoint_targets_sec'):
        for item in (rp.get(seq_key) or []):
            _check_not_stale_num(item, f'release_plan.{seq_key}')
        for item in (r3.get(seq_key) or []):
            _check_not_stale_num(item, f'r3_manifest.{seq_key}')

    if expected_r3_wall_budget_fn is not None:
        if float(expected_r3_wall_budget_fn(r3)) != 419.0:
            raise ConfigValidationError('expected_r3_wall_budget_sec(r3) != 419.0')

    # Verify actual replay directory identity & counts match FIX provenance
    actual_replay = inspect_replay_identity(replay_path)
    if actual_replay['parent_run_name'] != src_bag_id:
        raise ConfigValidationError(
            f'actual replay parent {actual_replay["parent_run_name"]!r} != source_bag_run_id {src_bag_id!r}')
    if (actual_replay['bridge_replay_dir']
            and Path(actual_replay['bridge_replay_dir']).resolve() != replay_path.resolve()):
        raise ConfigValidationError(
            f'replay bridge_status dir {actual_replay["bridge_replay_dir"]!r} != {str(replay_path)!r}')
    if int(rp.get('events_total', -1)) != actual_replay['events_total']:
        raise ConfigValidationError(
            f'events_total mismatch: release_plan={rp.get("events_total")} vs replay={actual_replay["events_total"]}')
    if int(rp.get('keyframes_total', -1)) != actual_replay['keyframes_total']:
        raise ConfigValidationError(
            f'keyframes_total mismatch: release_plan={rp.get("keyframes_total")} vs replay={actual_replay["keyframes_total"]}')
    if int(rp.get('clouds_total', -1)) != actual_replay['clouds_total']:
        raise ConfigValidationError(
            f'clouds_total mismatch: release_plan={rp.get("clouds_total")} vs replay={actual_replay["clouds_total"]}')
    origin = float((r3.get('mapping') or {}).get('publication_origin_sec', float('nan')))
    rp_sf = float(rp.get('source_first', float('nan')))
    if (not math.isfinite(origin) or not math.isfinite(rp_sf)
            or abs(origin - rp_sf) > 1e-6
            or abs(actual_replay['source_first_head'] - rp_sf) > 1e-6):
        raise ConfigValidationError(
            f'source_first mismatch: replay={actual_replay["source_first_head"]} rp={rp_sf} r3_origin={origin}')

    return actual_replay


def check_train_run_ready_for_eval(run_dir: str | Path) -> dict:
    """Caller decision gate before launching evaluation.

    Never trusts process ``exit_code == 0`` alone. Requires:
      1. Leak-clean watchdog status and absence of ``LEAK_STOP_ABORT.json``.
      2. Valid runtime READY marker (``state == 'runtime-ready'``,
         ``bootstrap_timeout is False``, ``prefix_released_events >= 2``, and
         matching non-source training ``run_id``) + non-null guard READY when
         ``guard_status.json`` is present.
      3. R3 ``events.jsonl`` without ``measurement_stopped`` and R3 manifest
         without insufficient/diagnostic stop, plus terminal manifest.
      4. Recoverable ``terminal_checkpoint/*.pth`` file present and non-empty.
      5. Closed non-empty ``r4/events.jsonl`` with ``flow_closed`` event.
    """
    rdir = Path(run_dir)
    reasons = []

    if (rdir / 'LEAK_STOP_ABORT.json').exists():
        reasons.append('leak_stop_abort_present')

    wd_path = rdir / 'governance' / 'leak_watchdog_status.json'
    wd = None
    if not wd_path.is_file():
        reasons.append('missing_leak_watchdog_status')
    else:
        try:
            wd = json.loads(wd_path.read_text())
            if wd.get('status') != 'clean' or int(wd.get('leaks_detected', 1)) != 0:
                reasons.append('watchdog_not_clean')
        except Exception:
            reasons.append('unreadable_leak_watchdog_status')

    rp_path = rdir / 'governance' / 'release_plan.json'
    rp = json.loads(rp_path.read_text()) if rp_path.is_file() else {}

    ready_path = rdir / 'governance' / 'ready_runtime.json'
    ready = None
    if not ready_path.is_file():
        reasons.append('missing_ready_runtime')
    else:
        try:
            ready = json.loads(ready_path.read_text())
            if ready.get('state') != 'runtime-ready':
                reasons.append(f'invalid_ready_state:{ready.get("state")}')
            if bool(ready.get('bootstrap_timeout', False)):
                reasons.append('ready_bootstrap_timeout')
            if int(ready.get('prefix_released_events') or 0) < 2:
                reasons.append('insufficient_prefix_released_events')
            if not str(ready.get('run_id') or '').strip():
                reasons.append('ready_missing_run_id')
            elif rp.get('run_id') and ready.get('run_id') != rp.get('run_id'):
                reasons.append('ready_run_id_mismatch')
            if rp.get('source_bag_run_id') and ready.get('run_id') == rp.get('source_bag_run_id'):
                reasons.append('ready_run_id_conflated_with_source')
        except Exception:
            reasons.append('unreadable_ready_runtime')

    guard_path = rdir / 'governance' / 'guard_status.json'
    if guard_path.is_file():
        try:
            guard = json.loads(guard_path.read_text())
            if guard.get('ready_wall_sec') is None:
                reasons.append('guard_ready_wall_missing')
        except Exception:
            reasons.append('unreadable_guard_status')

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
                if ev.get('event') == 'measurement_stopped':
                    reasons.append('r3_measurement_stopped')
                    break

    r3_manifest_path = rdir / 'model' / 'tmr_r3' / 'manifest.json'
    if not r3_manifest_path.is_file():
        reasons.append('missing_r3_manifest')
    else:
        try:
            r3m = json.loads(r3_manifest_path.read_text())
            ss = str(r3m.get('stop_status') or '')
            if ss.startswith('insufficient') or ss.startswith('diagnostic_stop'):
                reasons.append(f'r3_stop_status:{ss}')
        except Exception:
            reasons.append('unreadable_r3_manifest')

    if not (rdir / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json').is_file():
        reasons.append('missing_r3_terminal_manifest')

    ckpt_dir = rdir / 'terminal_checkpoint'
    pths = sorted(ckpt_dir.glob('*.pth')) if ckpt_dir.is_dir() else []
    if not pths or not any(p.stat().st_size > 0 for p in pths):
        reasons.append('missing_recoverable_checkpoint')

    r4_path = rdir / 'r4' / 'events.jsonl'
    if not r4_path.is_file() or r4_path.stat().st_size == 0:
        reasons.append('missing_or_empty_r4_events_jsonl')
    else:
        has_closed = False
        for ln in r4_path.read_text().splitlines():
            if not ln.strip():
                continue
            try:
                if json.loads(ln).get('stage') == 'flow_closed':
                    has_closed = True
                    break
            except Exception:
                pass
        if not has_closed:
            reasons.append('r4_events_not_closed')

    if reasons:
        raise EvalGateError('refusing evaluation for %s: %s' % (rdir, ', '.join(reasons)))
    return {
        'run_dir': str(rdir),
        'ready': ready,
        'watchdog': wd,
        'checkpoints': [p.name for p in pths],
    }
