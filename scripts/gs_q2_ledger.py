#!/usr/bin/env python3
"""GS-Q2 read-only ledger: total valid steps, service window, AUX skips, trend.

No ROS, bag, GPU or training is started.  The formal service gate is the
frozen ``tm_service_runtime._service_gate_95``.  When a failed run has no
``run_end`` event (the training process raised after the terminal snapshot),
that gate is reported as unavailable; the same window/maturity rules are then
applied without ``run_end`` and emitted as explicitly observed, not formal.

Total valid update steps use the existing effective-completion definition
(``optimizer_completed`` with ``cuda_event_synchronize`` + finite loss +
effective gradient, unique ``step_token``) over ``[ready, common deadline]``.
Loop iterations, selections and window counts are reported separately and are
never substituted for the total.
"""
import argparse
import csv
import json
import hashlib
import math
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_service_runtime as svc  # noqa: E402

WARMUP_NS = int(svc.SERVICE_WARMUP_SEC * 1e9)
DEADLINE_NS = int(svc.SERVICE_DEADLINE_SEC * 1e9)


def _valid(event):
    return (event.get('completion_evidence') == 'cuda_event_synchronize'
            and event.get('finite_loss') is True
            and event.get('effective_gradient') is True)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _checkpoint_info(path):
    if not path or not Path(path).is_file():
        return dict(status='missing', path=None)
    import torch
    payload = torch.load(str(path), map_location='cpu', weights_only=False)
    model_args, iteration = payload
    return dict(status='present', path=str(Path(path).resolve()),
                sha256=_sha256(path), bytes=Path(path).stat().st_size,
                iteration=int(iteration),
                n_gaussians=int(model_args[1].shape[0]))


def _window(rows):
    """Observed window using the frozen definitions, with run_end optional."""
    ready = [r for r in rows if r.get('stage') == 'ready']
    run_end = [r for r in rows if r.get('stage') == 'run_end']
    deadline_rows = [r for r in rows if r.get('stage') == 'deadline_bound'
                     and r.get('common_deadline_ns') is not None]
    stops = [int(r['monotonic_ns']) for r in rows
             if r.get('stage') == 'measurement_stop']
    if len(ready) != 1 or not deadline_rows:
        return None
    ready_ns = int(ready[0]['monotonic_ns'])
    deadline_ns = int(deadline_rows[-1]['common_deadline_ns'])
    start_ns = ready_ns + WARMUP_NS
    ends = [deadline_ns] + stops + [int(r['monotonic_ns']) for r in run_end]
    finish_ns = min(ends)
    return dict(ready_ns=ready_ns, deadline_ns=deadline_ns,
                start_ns=start_ns, finish_ns=finish_ns,
                window_sec=max(0.0, (finish_ns - start_ns) / 1e9),
                window_complete=(finish_ns == deadline_ns),
                shortfall_sec=(deadline_ns - finish_ns) / 1e9,
                run_end_present=bool(run_end),
                measurement_stop_present=bool(stops))


def _maturity(rows, start_ns, finish_ns):
    by = defaultdict(dict)
    for row in rows:
        occurrence = row.get('occurrence_id')
        stage = row.get('stage')
        if occurrence and stage in ('accept_train', 'rgb_received',
                                    'optimizer_completed'):
            by[occurrence].setdefault(stage, []).append(row)
    mature = timely = late = uncompleted = censored = unknown = 0
    delays = []
    accepted = []
    for oid, stages in by.items():
        accepts = [r for r in stages.get('accept_train', [])
                   if start_ns <= int(r['monotonic_ns']) < finish_ns]
        if not accepts:
            continue
        accepted.append(oid)
        received = stages.get('rgb_received') or []
        if not received:
            unknown += 1
            continue
        first = min(int(r['monotonic_ns']) for r in received)
        if first > finish_ns - DEADLINE_NS:
            censored += 1
            continue
        mature += 1
        done = [r for r in stages.get('optimizer_completed', [])
                if _valid(r) and first <= int(r['monotonic_ns']) < finish_ns]
        if not done:
            uncompleted += 1
            continue
        delay = min(int(r['monotonic_ns']) for r in done) - first
        delays.append(delay / 1e9)
        if delay <= DEADLINE_NS:
            timely += 1
        else:
            late += 1
    delay_stats = None
    if delays:
        ordered = sorted(delays)
        delay_stats = dict(
            min_sec=ordered[0], median_sec=statistics.median(ordered),
            p90_sec=ordered[int(math.ceil(0.9 * len(ordered))) - 1],
            max_sec=ordered[-1], n=len(ordered))
    return dict(accepted_train_in_window=len(accepted), mature=mature,
                timely=timely, late=late, uncompleted=uncompleted,
                censored_last_second=censored, unknown_receive=unknown,
                ratio=(timely / mature if mature else None),
                receive_to_first_completion_sec=delay_stats)


def _zero_completion(rows, start_ns, finish_ns, mature_uncompleted):
    selected = Counter()
    completed = Counter()
    skipped = Counter()
    for row in rows:
        if not (start_ns <= int(row['monotonic_ns']) < finish_ns):
            continue
        oid = row.get('occurrence_id')
        if row.get('stage') == 'selected':
            selected[oid] += 1
        elif row.get('stage') == 'optimizer_completed' and _valid(row):
            completed[oid] += 1
        elif row.get('stage') == 'skip':
            skipped[oid] += 1
    classes = Counter()
    for oid in mature_uncompleted:
        if not selected[oid]:
            classes['A_never_selected'] += 1
        elif not completed[oid] and skipped[oid]:
            classes['B_selected_all_skip'] += 1
        else:
            classes['C_unterminated'] += 1
    return dict(classes=dict(classes), mature_uncompleted=len(mature_uncompleted))


def _quantiles(values):
    if not values:
        return None
    ordered = sorted(values)
    return dict(n=len(ordered), median_sec=round(statistics.median(ordered), 3),
                p90_sec=round(ordered[int(0.9 * (len(ordered) - 1))], 3),
                max_sec=round(ordered[-1], 3))


def _per_topic(attempt, rows):
    """Per-topic admission and RGB stage watermarks (read-only).

    ``rgb_received`` carries the bag progress of the occurrence; each later RGB
    stage can then be attributed the same progress.  This separates the raw
    ledger scalar (cloud-driven mixed admission) from RGB admission/training.
    """
    rgb_progress = {}
    for row in rows:
        oid = row.get('occurrence_id') or ''
        if (row.get('stage') == 'rgb_received' and ':rgb:' in oid
                and row.get('bag_progress_sec') is not None):
            rgb_progress[oid] = float(row['bag_progress_sec'])
    stage_max = {}
    for row in rows:
        oid = row.get('occurrence_id') or ''
        if oid not in rgb_progress:
            continue
        stage = row.get('stage')
        entry = stage_max.setdefault(stage, dict(count=0, progress_max=-1.0))
        entry['count'] += 1
        entry['progress_max'] = max(entry['progress_max'],
                                    rgb_progress[oid])
    rgb_stage = {key: dict(count=value['count'],
                           progress_max=round(value['progress_max'], 6))
                 for key, value in sorted(stage_max.items())}

    inputs_path = Path(attempt) / 'ctl_s0/model/tmr_r3/inputs.sqlite3'
    ledger_inputs = {}
    if inputs_path.is_file():
        con = sqlite3.connect('file:%s?mode=ro' % inputs_path, uri=True)
        try:
            for topic, status, payload in con.execute(
                    'select topic,status,payload from inputs'):
                entry = ledger_inputs.setdefault(
                    '%s:%s' % (topic, status), dict(count=0, progress_max=None))
                entry['count'] += 1
                try:
                    progress = json.loads(payload).get('progress')
                except (TypeError, ValueError):
                    progress = None
                if progress is not None:
                    entry['progress_max'] = (float(progress)
                                             if entry['progress_max'] is None
                                             else max(entry['progress_max'],
                                                      float(progress)))
        finally:
            con.close()
    for entry in ledger_inputs.values():
        if entry['progress_max'] is not None:
            entry['progress_max'] = round(entry['progress_max'], 6)
    return dict(rgb_stage=rgb_stage,
                ledger_inputs={key: ledger_inputs[key]
                               for key in sorted(ledger_inputs)})


def _rgb_window_disposition(rows, start_ns, finish_ns):
    """Where each RGB received inside W ends up (exclusive terminal status)."""
    stages = defaultdict(set)
    received = set()
    for row in rows:
        oid = row.get('occurrence_id') or ''
        if ':rgb:' not in oid:
            continue
        stages[oid].add(row.get('stage'))
        if (row.get('stage') == 'rgb_received'
                and start_ns <= int(row['monotonic_ns']) < finish_ns):
            received.add(oid)
    terminal = Counter()
    for oid in received:
        for stage in ('accept_train', 'accept_test', 'policy_reject', 'flush',
                      'sync_observation_lost'):
            if stage in stages[oid]:
                terminal[stage] += 1
                break
        else:
            terminal['other'] += 1
    return dict(received=len(received), by_terminal_status=dict(terminal),
                note='2527 is the received-RGB population, not the mature '
                     'accepted-train denominator; sync_observation_lost is an '
                     'unassociated observation record, not proof of frame loss')


def _latency_decomposition(rows, start_ns, finish_ns):
    """recv->accept and accept->first-selected/first-completed for W accepts."""
    by = defaultdict(dict)
    for row in rows:
        oid, stage = row.get('occurrence_id'), row.get('stage')
        if oid and stage in ('accept_train', 'rgb_received',
                             'optimizer_completed'):
            by[oid].setdefault(stage, []).append(row)
    first_selected = {}
    for row in rows:
        oid = row.get('occurrence_id')
        if row.get('stage') == 'selected' and oid:
            first_selected.setdefault(oid, int(row['monotonic_ns']))
    recv_to_accept, accept_to_selected, accept_to_completed = [], [], []
    for oid, stages in by.items():
        accepts = [r for r in stages.get('accept_train', [])
                   if start_ns <= int(r['monotonic_ns']) < finish_ns]
        if not accepts:
            continue
        accept = min(int(r['monotonic_ns']) for r in accepts)
        received = stages.get('rgb_received') or []
        if received:
            recv = min(int(r['monotonic_ns']) for r in received)
            if recv <= accept:
                recv_to_accept.append((accept - recv) / 1e9)
        if oid in first_selected and first_selected[oid] >= accept:
            accept_to_selected.append((first_selected[oid] - accept) / 1e9)
        done = [r for r in stages.get('optimizer_completed', [])
                if _valid(r) and accept <= int(r['monotonic_ns']) < finish_ns]
        if done:
            accept_to_completed.append(
                (min(int(r['monotonic_ns']) for r in done) - accept) / 1e9)
    return dict(recv_to_accept=_quantiles(recv_to_accept),
                accept_to_first_selected=_quantiles(accept_to_selected),
                accept_to_first_completed=_quantiles(accept_to_completed),
                note='conditioned on accepted train occurrences in W; '
                     'accept->first_selected is not proof of the view-stack '
                     'refresh mechanism (strong correlation only)')


def _trajectory(model_dir):
    path = Path(model_dir) / 'loss_log.csv'
    if not path.is_file():
        return dict(status='missing', reason='loss_log.csv absent')
    frame = pd.read_csv(path)
    frame = frame.assign(iteration=pd.to_numeric(frame.iteration, errors='coerce'),
                         train_psnr=pd.to_numeric(frame.train_psnr, errors='coerce'),
                         loss=pd.to_numeric(frame.loss, errors='coerce'))
    frame = frame[frame.iteration.notna() & frame.train_psnr.notna()]
    groups = {}
    for uid, sub in frame.groupby('view_uid'):
        if len(sub) < 2:
            continue
        sub = sub.sort_values('iteration')
        groups[str(uid)] = dict(
            n=int(len(sub)),
            loop_iteration=[int(v) for v in sub.iteration],
            train_psnr=[float(v) for v in sub.train_psnr],
            loss=[float(v) for v in sub.loss],
            psnr_delta=float(sub.train_psnr.iloc[-1] - sub.train_psnr.iloc[0]))
    return dict(status='present' if groups else 'missing',
                source=str(path), sampled_rows=int(len(frame)),
                x_axis='loop iteration (loss_log.iteration); not an effective '
                       'update count',
                endpoint=dict(loop_iteration=567, valid_updates=566),
                note='existing 10-iteration samples only; no new sampling',
                same_view_series=groups)


def _quality_table(ledger):
    def row(metric, value, status, reason, **extra):
        payload = dict(category=metric.split('.')[0], metric=metric, value=value,
                       status=status, reason=reason)
        payload.update(extra)
        return payload

    service = ledger['service']
    checkpoint = ledger['checkpoint']
    fixed = ledger['fixed40']
    gate = ledger['gate_scalar']
    disposition = ledger['rgb_window_disposition']
    latency = ledger['latency_decomposition']
    rows = [
        row('endpoint.valid', False, 'invalid',
            'terminal fixed-40 watermark gate failed: raw gate scalar '
            '92.724785 s (cloud-driven mixed admission) < reference '
            '138.137329 s; RGB admitted 82.307303 s, trained 81.904899 s'),
        row('endpoint.checkpoint_iteration', checkpoint.get('iteration'),
            'present' if checkpoint.get('status') == 'present' else 'missing', None),
        row('endpoint.n_gaussians', checkpoint.get('n_gaussians'),
            'present' if checkpoint.get('status') == 'present' else 'missing', None),
        row('endpoint.gate_scalar_progress_sec',
            gate.get('raw_consumed_progress_max'), 'present',
            'raw ledger consumed_progress_max == admitted_progress_max; '
            'mixed-topic admission scalar, cloud-driven; not RGB consumption'),
        row('endpoint.rgb_admitted_progress_sec',
            gate.get('rgb_admitted_progress_max'), 'present',
            'rgb:admitted (dequeued), before the low_motion filter'),
        row('endpoint.rgb_trained_progress_sec',
            gate.get('rgb_trained_progress_max'), 'present',
            'last accept_train / optimizer_completed progress'),
        row('endpoint.cloud_admitted_progress_sec',
            gate.get('cloud_admitted_progress_max'), 'present',
            'cloud:admitted, offered before extend'),
        row('endpoint.total_valid_updates', ledger['total']['valid_updates'],
            'present', 'ready..common deadline, unique step_token'),
        row('quality.fixed40_images', f"{fixed['n']}/40", 'missing',
            'fixed-40 endpoint refused by the frozen watermark rule'),
        row('quality.psnr_mean', None, 'missing', 'no valid fixed-40 endpoint'),
        row('quality.psnr_median', None, 'missing', 'no valid fixed-40 endpoint'),
        row('quality.psnr_pooled', None, 'missing', 'no valid fixed-40 endpoint'),
        row('quality.ssim_mean', None, 'missing', 'no valid fixed-40 endpoint'),
        row('quality.partial_diagnostic_images', fixed.get('partial_n'),
            'diagnostic_only', 'NOT the fixed-40 endpoint'),
        row('quality.partial_diagnostic_psnr_mean',
            fixed.get('partial_psnr_mean'), 'diagnostic_only',
            'partial subset <= raw gate scalar; not comparable to 14.5808 dB'),
        row('service.valid_iter_per_sec_observed',
            service['observed']['rate_per_sec'], 'observed',
            'formal gate unavailable: run_end missing after terminal-eval failure',
            numerator=service['observed']['numerator'],
            denominator_sec=service['observed']['window_sec']),
        row('service.first_update_within_1s_observed',
            service['observed']['first_update']['ratio'], 'observed',
            'conditioned on accepted mature train frames in W (late 164, '
            'uncompleted 0); the 2527 received RGB records are not the '
            'denominator; formal gate unavailable: run_end missing',
            numerator=service['observed']['first_update']['timely'],
            denominator=service['observed']['first_update']['mature']),
        row('service.window_received_rgb', disposition.get('received'),
            'present', 'received RGB population in W, not the denominator: '
                       + json.dumps(disposition.get('by_terminal_status'),
                                    sort_keys=True)),
        row('service.sync_observation_lost_rgb',
            ledger['sync_observation_lost'].get('rgb_total'), 'present',
            ledger['sync_observation_lost'].get('note')),
        row('service.recv_to_accept_p50_sec',
            (latency.get('recv_to_accept') or {}).get('median_sec'),
            'present', 'accepted train occurrences in W; n=%s'
                       % ((latency.get('recv_to_accept') or {}).get('n'))),
        row('service.accept_to_first_selected_p50_sec',
            (latency.get('accept_to_first_selected') or {}).get('median_sec'),
            'present', 'accepted train occurrences in W; n=%s; strong '
                       'correlation with view-stack refresh, not proven cause'
                       % ((latency.get('accept_to_first_selected') or {}).get('n'))),
        row('service.aux_unknown_whole_step_skips',
            ledger['aux']['stage_skip_total'], 'present',
            'stage=skip events; none in this run'),
        row('service.low_motion_policy_rejects',
            ledger['aux']['policy_reject_total'], 'present',
            'frame-policy low_motion, not AUX identity unknown'),
        row('trajectory.same_view_groups',
            ledger['trajectory'].get('n_groups'), 'present',
            'x-axis is loop iteration'),
    ]
    return rows


def analyze(attempt, checkpoint=None, partial_summary=None):
    attempt = Path(attempt).resolve()
    rows = svc._r4_rows(attempt)
    if not rows:
        raise SystemExit('no R4 events for %s' % attempt)
    formal = svc._service_gate_95(rows)
    window = _window(rows)
    if window is None:
        raise SystemExit('no ready/deadline rows; cannot build the ledger')

    valid = [r for r in rows if r.get('stage') == 'optimizer_completed' and _valid(r)]
    tokens = [r.get('step_token') for r in valid]
    duplicates = len(tokens) - len(set(tokens))
    total = [r for r in valid
             if window['ready_ns'] <= int(r['monotonic_ns']) <= window['deadline_ns']]
    in_window = [r for r in valid
                 if window['start_ns'] <= int(r['monotonic_ns']) < window['finish_ns']]
    warmup = [r for r in valid if int(r['monotonic_ns']) < window['start_ns']]
    after = [r for r in valid if int(r['monotonic_ns']) >= window['finish_ns']]

    maturity = _maturity(rows, window['start_ns'], window['finish_ns'])
    if maturity['uncompleted']:
        mature_uncompleted = []
        by = defaultdict(dict)
        for row in rows:
            oid, stage = row.get('occurrence_id'), row.get('stage')
            if oid and stage in ('accept_train', 'rgb_received', 'optimizer_completed'):
                by[oid].setdefault(stage, []).append(row)
        for oid, stages in by.items():
            accepts = [r for r in stages.get('accept_train', [])
                       if window['start_ns'] <= int(r['monotonic_ns']) < window['finish_ns']]
            if not accepts:
                continue
            received = stages.get('rgb_received') or []
            if not received:
                continue
            first = min(int(r['monotonic_ns']) for r in received)
            if first > window['finish_ns'] - DEADLINE_NS:
                continue
            done = [r for r in stages.get('optimizer_completed', [])
                    if _valid(r) and first <= int(r['monotonic_ns']) < window['finish_ns']]
            if not done:
                mature_uncompleted.append(oid)
    else:
        mature_uncompleted = []
    zero = _zero_completion(rows, window['start_ns'], window['finish_ns'],
                            mature_uncompleted)

    aux_rows = [r for r in rows if r.get('stage') in ('skip', 'aux_depth_dropped')]
    policy = Counter(r.get('reason') for r in rows if r.get('stage') == 'policy_reject')
    cancelled = Counter(r.get('reason') for r in rows
                        if r.get('stage') == 'optimizer_submit_cancelled')
    aux = dict(
        stage_skip_total=sum(1 for r in rows if r.get('stage') == 'skip'),
        stage_skip_in_window=sum(1 for r in rows if r.get('stage') == 'skip'
                                 and window['start_ns'] <= int(r['monotonic_ns']) < window['finish_ns']),
        skip_by_reason=dict(Counter(r.get('reason') for r in aux_rows
                                    if r.get('stage') == 'skip')),
        skip_by_auxiliary_status=dict(Counter(r.get('auxiliary_status') for r in aux_rows
                                              if r.get('stage') == 'skip')),
        aux_depth_dropped_total=sum(1 for r in rows if r.get('stage') == 'aux_depth_dropped'),
        policy_reject_total=sum(policy.values()),
        policy_reject_by_reason=dict(policy),
        policy_note='low_motion is the frame-policy gate, not AUX identity unknown',
        submit_cancelled_by_reason=dict(cancelled),
        accept_train_total=sum(1 for r in rows if r.get('stage') == 'accept_train'),
        accept_train_in_window=maturity['accepted_train_in_window'],
        selected_total=sum(1 for r in rows if r.get('stage') == 'selected'),
        policy='skip (frozen N0)')

    terminal_path = attempt / 'ctl_s0/model/tmr_r3/terminal/manifest.json'
    terminal = json.loads(terminal_path.read_text()) if terminal_path.is_file() else {}
    release_path = attempt / 'ctl_s0/release_plan.json'
    r3_path = attempt / 'ctl_s0/r3_manifest.json'
    release = json.loads(release_path.read_text()) if release_path.is_file() else {}
    r3 = json.loads(r3_path.read_text()) if r3_path.is_file() else {}
    documents = dict(
        release_plan=dict(path=str(release_path),
                          target_progress_sec=release.get('target_progress_sec'),
                          deadline_offset_sec=release.get('deadline_offset_sec'),
                          hard_limit_sec=release.get('hard_limit_sec'),
                          rate=release.get('rate')),
        r3_manifest=dict(path=str(r3_path),
                         target_progress_sec=r3.get('target_progress_sec'),
                         deadline_offset_sec=r3.get('deadline_offset_sec'),
                         wall_budget_sec=r3.get('wall_budget_sec'),
                         terminal_snapshot=r3.get('terminal_snapshot')),
        matches_selfcheck_budget=(
            release.get('target_progress_sec') == 140.0
            and release.get('deadline_offset_sec') == 160.0
            and release.get('hard_limit_sec') == 170.0
            and r3.get('target_progress_sec') == 140.0
            and r3.get('deadline_offset_sec') == 160.0
            and r3.get('wall_budget_sec') == 160.0
            and r3.get('terminal_snapshot') is True))
    ckpt = _checkpoint_info(checkpoint)
    partial = json.loads(Path(partial_summary).read_text()) if partial_summary and Path(partial_summary).is_file() else {}
    trajectory = _trajectory(attempt / 'ctl_s0/model')
    per_topic = _per_topic(attempt, rows)
    disposition = _rgb_window_disposition(rows, window['start_ns'],
                                          window['finish_ns'])
    latency = _latency_decomposition(rows, window['start_ns'],
                                     window['finish_ns'])
    inputs = per_topic['ledger_inputs']
    rgb_stage = per_topic['rgb_stage']
    gate_scalar = dict(
        raw_consumed_progress_max=terminal.get('consumed_progress_max'),
        raw_admitted_progress_max=terminal.get('admitted_progress_max'),
        consumed_equals_admitted=(
            terminal.get('consumed_progress_max')
            == terminal.get('admitted_progress_max')),
        semantics=('raw ledger admission scalar: maximum progress over all '
                   'admitted topics; rgb admission happens before the '
                   'low_motion filter and cloud offer happens before extend, '
                   'so this is not actual RGB consumption'),
        cloud_admitted_progress_max=inputs.get('cloud:admitted', {}).get(
            'progress_max'),
        rgb_admitted_progress_max=inputs.get('rgb:admitted', {}).get(
            'progress_max'),
        rgb_trained_progress_max=rgb_stage.get('accept_train', {}).get(
            'progress_max'),
        rgb_last_received_progress_max=rgb_stage.get('rgb_received', {}).get(
            'progress_max'),
        rgb_last_synced_progress_max=rgb_stage.get('synced', {}).get(
            'progress_max'))
    cfg_path = attempt / 'ctl_s0/model/slam_cfg.json'
    cfg = json.loads(cfg_path.read_text()) if cfg_path.is_file() else {}
    config = dict(
        seed=cfg.get('seed'), window_size=cfg.get('window_size'),
        opacity_reset_value=cfg.get('opacity_reset_value'),
        aux_depth_unknown_policy=cfg.get('aux_depth_unknown_policy'),
        provider_new_frame_priority_n=cfg.get('provider_new_frame_priority_n'),
        tmr_time_alignment_mode=cfg.get('tmr_time_alignment_mode'),
        publish_dynamic_voxels=cfg.get('publish_dynamic_voxels'),
        dynamic_voxel_publish_interval=cfg.get('dynamic_voxel_publish_interval'),
        publish_dynamic_voxels_note=(
            'inherited legacy S6/TM publish path (default interval 1), not D5 '
            'and not the cleanup path; per-iteration cost not measured'))
    sync_lost = [r for r in rows if r.get('stage') == 'sync_observation_lost']
    sync_rgb = [r for r in sync_lost
                if ':rgb:' in (r.get('occurrence_id') or '')]
    sync_semantics = dict(
        total=len(sync_lost),
        rgb_total=len(sync_rgb),
        rgb_by_reason=dict(Counter(str(r.get('reason')) for r in sync_rgb
                                   if r.get('reason'))),
        note=('sync_observation_lost marks receive-tap cache eviction / object '
              'ID reuse with an unassociated ATS outcome; it is not proof of a '
              'real dropped frame or queue backlog'))

    observed = dict(
        formal_status=formal.get('status'), formal_reason=formal.get('reason'),
        window_sec=window['window_sec'], window_complete=window['window_complete'],
        t0_definition='R4 ready + 5 s (frozen warm-up)',
        t1_definition=('min(common deadline, measurement_stop); run_end missing, '
                       'so this is observed, not the formal gate'),
        numerator=len(in_window),
        rate_per_sec=(len(in_window) / window['window_sec']
                      if window['window_sec'] else None),
        warmup_excluded=len(warmup), after_window=len(after),
        first_update=dict(timely=maturity['timely'], mature=maturity['mature'],
                          ratio=maturity['ratio'],
                          late=maturity['late'],
                          uncompleted=maturity['uncompleted'],
                          censored_last_second=maturity['censored_last_second'],
                          unknown_receive=maturity['unknown_receive'],
                          receive_to_first_completion_sec=maturity[
                              'receive_to_first_completion_sec']))

    ledger = dict(
        schema='gs-q2-ledger-v1',
        generated_utc=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        attempt=str(attempt),
        source=dict(ledger=str(attempt / 'ctl_s0/r4/events.sqlite3'),
                    ledger_sha256=_sha256(attempt / 'ctl_s0/r4/events.sqlite3'),
                    terminal_manifest=str(terminal_path)),
        window=window,
        documents=documents,
        gate_scalar=gate_scalar,
        per_topic=per_topic,
        rgb_window_disposition=disposition,
        latency_decomposition=latency,
        config=config,
        sync_observation_lost=sync_semantics,
        total=dict(valid_updates=len(total), unique_tokens=len({r.get('step_token') for r in total}),
                   duplicate_tokens=duplicates,
                   all_valid_completions=len(valid),
                   optimizer_completed_events=sum(1 for r in rows
                                                  if r.get('stage') == 'optimizer_completed'),
                   definition='optimizer_completed with cuda_event_synchronize + '
                              'finite_loss + effective_gradient, unique step_token, '
                              'ready <= t <= common deadline'),
        service=dict(formal=formal, observed=observed),
        checkpoint=ckpt,
        terminal=dict(
            iteration=terminal.get('iteration'),
            n_gaussians=terminal.get('n_gaussians'),
            map_epoch=terminal.get('map_epoch'),
            snapshot_digest=terminal.get('snapshot_digest'),
            consumed_progress_max=terminal.get('consumed_progress_max'),
            admitted_progress_max=terminal.get('admitted_progress_max'),
            deadline_reached=terminal.get('deadline_reached'),
            deadline_known=terminal.get('deadline_known'),
            stop_gate_enabled=terminal.get('stop_gate_enabled'),
            stop_gate_valid=terminal.get('stop_gate_valid'),
            terminal_measurements_nonempty=terminal.get('terminal_measurements_nonempty'),
            run_end_recorded=False),
        fixed40=dict(n=0, expected=40, endpoint=False,
                     status='missing',
                     reason='terminal fixed-40 watermark 138.137329 > raw gate '
                            'scalar 92.724785 (cloud-driven mixed admission; '
                            'RGB admitted 82.307303, trained 81.904899); no '
                            'frame deletion allowed',
                     partial_n=int(partial.get('n', 0)),
                     partial_psnr_mean=partial.get('psnr_mean'),
                     partial_ssim_mean=partial.get('ssim_mean'),
                     partial_summary=(str(Path(partial_summary).resolve())
                                      if partial_summary else None),
                     partial_endpoint=partial.get('endpoint')),
        aux=aux,
        zero_completion=zero,
        trajectory=dict(trajectory,
                        n_groups=len(trajectory.get('same_view_series') or {})),
    )
    return ledger, _quality_table(ledger)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--table', required=True)
    parser.add_argument('--checkpoint', default='')
    parser.add_argument('--partial-summary', default='')
    args = parser.parse_args(argv)
    ledger, table = analyze(args.attempt, args.checkpoint or None,
                            args.partial_summary or None)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ledger, indent=2, sort_keys=True, allow_nan=False) + '\n')
    with open(args.table, 'w', newline='') as stream:
        fields = []
        for row in table:
            for key in row:
                if key not in fields:
                    fields.append(key)
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(table)
    print(json.dumps(dict(window=ledger['window'], total=ledger['total'],
                          observed=ledger['service']['observed'],
                          aux=ledger['aux'], fixed40=ledger['fixed40']),
                     indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
