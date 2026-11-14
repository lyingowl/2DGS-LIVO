#!/usr/bin/env python3
"""GS-S1 read-only service-window accounting for existing N0 R4 runs.

Reuses the frozen GS-Q1/SVC service window (``tm_service_runtime._service_gate_95``):

  W = [ready + 5 s, min(common deadline, run_end, measurement_stop))

For that same window it reports, without any new run, ROS, bag, GPU or timing
platform:

  * skip events by reason / auxiliary status, and the KF-D zero-completion
    classes (A never selected, B selected then all-skip, C unterminated);
  * wall time split at ``selected`` event boundaries by cycle outcome
    (valid completion / aux skip / other), with the pre-terminal and
    post-terminal halves reported separately;
  * timing coverage: iteration time recorded per completed iteration
    (TensorBoard ``iter_time`` and ``loss_log`` components) versus loop wall
    and the full window, plus the fps_log loop counter;
  * learning trend from repeated-view samples only.

Nested timers are never added to loop-level wall.  Unmeasured spans stay
unmeasured (they are reported as a coverage gap, not as zero).

Usage:
  CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
      scripts/gs_s1_service_window.py \
      --attempt output/s6/tmr_preflight/service_runtime_r1/attempts/attempt_20261023T073003Z \
      --cross output/s6/tmr_preflight/kf_stop_gate/attempts/attempt_20261022T143722Z \
      --out output/s6/gs_service_s1/analysis/service_window.json
"""
import argparse
import glob
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_service_runtime as svc  # noqa: E402


def _valid(event):
    return (event.get('completion_evidence') == 'cuda_event_synchronize'
            and event.get('finite_loss') is True
            and event.get('effective_gradient') is True)


def _iter_time_series(model_dir):
    """TensorBoard ``iter_time`` scalars: one sample per recorded iteration."""
    paths = sorted(glob.glob(str(model_dir / 'events.out.tfevents.*')))
    if not paths:
        return None, 'missing_tfevents'
    try:
        from tensorboard.backend.event_processing.event_accumulator import (
            EventAccumulator)
    except Exception as exc:  # pragma: no cover - environment dependent
        return None, 'tensorboard_unavailable:%s' % exc
    acc = EventAccumulator(paths[0], size_guidance={'scalars': 0})
    acc.Reload()
    if 'iter_time' not in acc.Tags().get('scalars', []):
        return None, 'iter_time_tag_missing'
    values = acc.Scalars('iter_time')
    return dict(iteration=[int(v.step) for v in values],
                ms=[float(v.value) for v in values]), None


def analyze(attempt):
    attempt = Path(attempt).resolve()
    rows = svc._r4_rows(attempt)
    gate = svc._service_gate_95(rows)
    t0, t1 = int(gate['start_ns']), int(gate['finish_ns'])
    ns = 1e9
    window_sec = (t1 - t0) / ns
    model_dir = attempt / 'ctl_s0' / 'model'

    # ---- events inside W -------------------------------------------------
    skip_by_reason = Counter()
    skip_by_status = Counter()
    skip_occ = Counter()
    selected_by_occ = Counter()
    completed_by_occ = Counter()
    selected_timeline = []
    for row in rows:
        ts = int(row['monotonic_ns'])
        if not (t0 <= ts < t1):
            continue
        stage = row['stage']
        oid = row.get('occurrence_id')
        if stage == 'skip':
            skip_by_reason[row.get('reason')] += 1
            skip_by_status[row.get('auxiliary_status')] += 1
            if oid:
                skip_occ[oid] += 1
        elif stage == 'selected':
            selected_by_occ[oid] += 1
            selected_timeline.append((ts, oid, row.get('event_id')))
        elif stage == 'optimizer_completed' and _valid(row):
            completed_by_occ[oid] += 1
    selected_timeline.sort()

    # ---- completions whose selection precedes W (465 vs 464 evidence) ------
    sel_ts_by_event = {row.get('event_id'): int(row['monotonic_ns'])
                       for row in rows
                       if row['stage'] == 'selected' and row.get('event_id')}
    pre_window_completions = []
    for row in rows:
        ts = int(row['monotonic_ns'])
        if not (t0 <= ts < t1) or row['stage'] != 'optimizer_completed':
            continue
        if not _valid(row):
            continue
        for sid in row.get('selection_event_ids') or []:
            sts = sel_ts_by_event.get(sid)
            if sts is not None and sts < t0:
                pre_window_completions.append(dict(
                    occurrence_id=row.get('occurrence_id'),
                    selection_event_id=sid,
                    selection_before_t0_ms=(t0 - sts) / 1e6,
                    completion_after_t0_ms=(ts - t0) / 1e6))
                break

    # ---- KF-D zero-completion classification -----------------------------
    mature = [r for r in gate.get('mature_rows') or []
              if r['status'] == 'mature_uncompleted_right_censored']
    classes = Counter()
    class_reasons = Counter()
    class_selection_counts = []
    accept_uid = {}
    for row in rows:
        if row['stage'] == 'accept_train' and row.get('occurrence_id'):
            accept_uid.setdefault(row['occurrence_id'], row.get('frame_uid'))
    for row in mature:
        oid = row['occurrence_id']
        n_sel = selected_by_occ[oid]
        if n_sel == 0:
            classes['A_never_selected'] += 1
            continue
        if completed_by_occ[oid] == 0 and skip_occ[oid] > 0:
            classes['B_selected_all_skip'] += 1
            class_selection_counts.append(n_sel)
            continue
        classes['C_unterminated'] += 1
    b_reasons = Counter()
    b_frames = {r['occurrence_id'] for r in mature
                if selected_by_occ[r['occurrence_id']] > 0
                and completed_by_occ[r['occurrence_id']] == 0
                and skip_occ[r['occurrence_id']] > 0}
    for row in rows:
        if row['stage'] == 'skip' and row.get('occurrence_id') in b_frames:
            b_reasons[row.get('reason')] += 1

    zero_completion = dict(
        mature_train=gate.get('mature'),
        mature_uncompleted=gate.get('mature_uncompleted'),
        classes=dict(classes),
        b_frame_count=len(b_frames),
        b_selection_count=int(sum(selected_by_occ[f] for f in b_frames)),
        b_skip_counts={str(k): v for k, v in b_reasons.items()},
    )

    # ---- cycle-level wall split at ``selected`` boundaries ---------------
    def terminal(oid, after_ns):
        for row in rows_by_occ.get(oid, ()):
            ts = int(row['monotonic_ns'])
            if ts >= after_ns and row['stage'] in (
                    'skip', 'optimizer_completed', 'optimizer_submit_cancelled'):
                return row
        return None

    rows_by_occ = defaultdict(list)
    for row in rows:
        oid = row.get('occurrence_id')
        if oid:
            rows_by_occ[oid].append(row)
    for oid in rows_by_occ:
        rows_by_occ[oid].sort(key=lambda r: int(r['monotonic_ns']))

    cycles = defaultdict(list)
    pre = defaultdict(list)
    post = defaultdict(list)
    for idx, (ts, oid, _eid) in enumerate(selected_timeline):
        nxt = selected_timeline[idx + 1][0] if idx + 1 < len(selected_timeline) else t1
        end = terminal(oid, ts)
        if end is None:
            key = 'no_terminal_event'
            end_ts = nxt
        else:
            end_ts = int(end['monotonic_ns'])
            if end['stage'] == 'optimizer_completed':
                key = ('completed_valid' if _valid(end)
                       else 'completed_invalid')
            elif end['stage'] == 'skip':
                key = 'skip:%s' % end.get('reason')
            else:
                key = 'submit_cancelled:%s' % end.get('reason')
        total = (nxt - ts) / 1e6
        cycles[key].append(total)
        pre[key].append((end_ts - ts) / 1e6)
        post[key].append((nxt - end_ts) / 1e6)

    def _agg(values):
        arr = np.asarray(values, dtype=float)
        if arr.size == 0:
            return None
        return dict(n=int(arr.size), sum_sec=float(arr.sum() / 1000.0),
                    mean_ms=float(arr.mean()), p50_ms=float(np.median(arr)),
                    p90_ms=float(np.percentile(arr, 90)),
                    max_ms=float(arr.max()))

    cycle_table = {}
    for key, values in cycles.items():
        cycle_table[key] = dict(
            total=_agg(values), selected_to_terminal=_agg(pre[key]),
            terminal_to_next_selected=_agg(post[key]))
    cycle_total_sec = sum(v['total']['sum_sec'] for v in cycle_table.values())

    # ---- timing coverage -------------------------------------------------
    loss_log = model_dir / 'loss_log.csv'
    timing = {}
    if loss_log.is_file():
        df = pd.read_csv(loss_log)
        comp = dict(iter_total_sec=float(df.iter_total_sec.mean()),
                    data_wait_sec=float(df.data_wait_sec.mean()),
                    render_loss_sec=float(df.render_loss_sec.mean()),
                    backward_sec=float(df.backward_sec.mean()),
                    densify_merge_sec=float(df.densify_merge_sec.mean()),
                    optimizer_step_sec=float(df.optimizer_step_sec.mean()),
                    dynamic_prune_sec=float(df.dynamic_prune_sec.mean()))
        timing['loss_log_rows'] = int(len(df))
        timing['loss_log_component_mean_ms'] = {
            k: round(v * 1000.0, 3) for k, v in comp.items()}
        timing['loss_log_component_sum_ms'] = round(
            1000.0 * sum(comp[k] for k in comp if k != 'iter_total_sec'), 3)
        timing['loss_log_iter_total_vs_component_sum_ms'] = round(
            1000.0 * (comp['iter_total_sec']
                      - sum(comp[k] for k in comp if k != 'iter_total_sec')), 3)
        timing['loss_log_note'] = (
            'sampled rows from the whole run (written only when an iteration '
            'completes); component means are not a W total and must not be '
            'scaled to W; nested CUDA/sync spans are not separated')
    series, why = _iter_time_series(model_dir)
    if series:
        vals = np.asarray(series['ms'], dtype=float)
        timing['iter_time_samples'] = int(vals.size)
        timing['iter_time_sum_sec'] = float(vals.sum() / 1000.0)
        timing['iter_time_mean_ms'] = float(vals.mean())
        timing['iter_time_note'] = (
            'TensorBoard iter_time samples cover the whole run, not the service '
            'window (samples are not step-aligned to W here), so no W share is '
            'computed; the span ends at backward and does not include the step')
    else:
        timing['iter_time_series'] = why
    fps_path = model_dir / 'fps_log.csv'
    if fps_path.is_file():
        fps = pd.read_csv(fps_path)
        elapsed = float(fps.window_elapsed_sec.sum())
        timing['fps_log'] = dict(
            windows=int(len(fps)), elapsed_sec=elapsed,
            n_iters=int(fps.n_iters.sum()),
            loop_fps=float(fps.n_iters.sum() / elapsed) if elapsed else None,
            iter_ms_mean=float(fps.iter_ms_mean.mean()),
            accounted_sec=float((fps.n_iters * fps.iter_ms_mean).sum() / 1000.0),
            note=('independent whole-run reference only: the fps_log span is '
                  '140 s, not the service window, so it is never compared with '
                  'or normalized by W; loop FPS counts iterations, not valid '
                  'completions'))

    # ---- learning trend (repeated views only) ----------------------------
    learning = {}
    if loss_log.is_file():
        df = pd.read_csv(loss_log)
        raw_rows = len(df)
        df = df.assign(iteration=pd.to_numeric(df.iteration, errors='coerce'),
                       loss=pd.to_numeric(df.loss, errors='coerce'),
                       train_psnr=pd.to_numeric(df.train_psnr, errors='coerce'))
        df = df[df.iteration.notna() & df.loss.notna()]
        learning['loss_log_rows_used'] = int(len(df))
        learning['loss_log_rows_dropped_non_numeric'] = int(raw_rows - len(df))
        grouped = {}
        for uid, sub in df.groupby('view_uid'):
            if len(sub) >= 2:
                sub = sub.sort_values('iteration')
                grouped[int(uid)] = dict(
                    n=int(len(sub)),
                    loop_ordinals=[int(v) for v in sub.iteration],
                    loss=[float(v) for v in sub.loss],
                    train_psnr=[float(v) for v in sub.train_psnr],
                    loss_delta=float(sub.loss.iloc[-1] - sub.loss.iloc[0]),
                    psnr_delta=float(sub.train_psnr.iloc[-1]
                                     - sub.train_psnr.iloc[0]))
        learning['same_view_series'] = grouped
        learning['ordinal_note'] = ('iterations below are loop ordinals '
                                    '(train_slam.py increments before the gate, so '
                                    'skipped cycles consume them); they are not '
                                    'completed-update counts')
        learning['n_same_view_groups'] = len(grouped)
        learning['rows_in_same_view_groups'] = int(
            sum(v['n'] for v in grouped.values()))
        learning['loss_log_rows'] = int(len(df))
        if len(df):
            learning['loss_first_last'] = [float(df.loss.iloc[0]),
                                           float(df.loss.iloc[-1])]
            learning['train_psnr_first_last'] = [float(df.train_psnr.iloc[0]),
                                                 float(df.train_psnr.iloc[-1])]
    if series:
        acc_loss = None
    return dict(
        attempt=str(attempt),
        window=dict(t0_ns=t0, t1_ns=t1, sec=window_sec,
                    complete=bool(gate.get('window_complete')),
                    shortfall_sec=((gate.get('target_end_ns') - t1) / ns
                                   if gate.get('target_end_ns') else None),
                    t0_definition='R4 ready + 5 s',
                    t1_definition='min(deadline, run_end, measurement_stop)'),
        service=dict(
            mature_train=gate.get('mature'),
            timely_within_1s=gate.get('timely'),
            ratio=gate.get('ratio'),
            valid_completions=int(sum(completed_by_occ.values())),
            loop_selections=len(selected_timeline),
            selected_emitted=int(sum(selected_by_occ.values())),
            rate_per_sec=float(sum(completed_by_occ.values()) / window_sec
                               if window_sec else 0.0),
            valid_completion_events_in_window=sum(
                1 for row in rows
                if row['stage'] == 'optimizer_completed'
                and _valid(row) and t0 <= int(row['monotonic_ns']) < t1),
            completions_with_selection_before_t0=pre_window_completions,
        ),
        skips=dict(by_reason={str(k): v for k, v in skip_by_reason.items()},
                   by_auxiliary_status={str(k): v for k, v in skip_by_status.items()},
                   distinct_frames_skipped=len(skip_occ)),
        zero_completion=zero_completion,
        cycle_wall=dict(table=cycle_table,
                        n_cycles=len(selected_timeline),
                        accounted_sec=cycle_total_sec,
                        window_sec=window_sec,
                        residual_sec=window_sec - cycle_total_sec,
                        semantics=('boundaries are consecutive `selected` events; '
                                   'total includes everything between them. '
                                   'selected_to_terminal = pre-terminal half, '
                                   'terminal_to_next_selected = post-terminal half. '
                                   'Skip classes are the cycles whose terminal event '
                                   'is a skip: they include the gaussians_lock '
                                   'acquisition wait, the in-memory gate and the '
                                   'generic per-cycle overhead, which are not '
                                   'separately timed. They are NOT the gate cost '
                                   'and are NOT shown to be recoverable. Nested '
                                   'timers are not added to these totals.')),
        timing_coverage=timing,
        learning=learning,
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--cross', default=None)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    result = dict(schema='gs-s1-service-window-v1',
                  primary=analyze(args.attempt))
    if args.cross:
        result['cross'] = analyze(args.cross)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True,
                                         allow_nan=False) + '\n')
    print(json.dumps({k: v for k, v in result['primary'].items()
                      if k in ('window', 'service', 'skips', 'zero_completion')},
                     indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
