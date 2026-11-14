#!/usr/bin/env python3
"""GS-B2 read-only analysis.

Reuses the S4 service-gate implementation (``tm_service_runtime``) and the S4
effective-completion predicate unchanged.  Everything here is CPU-only:

* 5 s-bucket Gaussian N(t), effective iter/s(t) and the N-vs-iter/s scatter for
  B2, with B1 and S4 recomputed by the *same* method;
* per accepted-train-frame attempts / effective updates / selection tags;
* the under-budget selector log (``[B2][underbudget_*]``);
* real admission age ``measurement_stop - accept_train`` in bands
  ``[0,10]``/``(10,30]``/``>30`` s for S4, B1 and B2;
* identity classification (train / test / unknown / absent) of the frozen
  last-98 and tail-43 sets by ``image_md5 + source_time``;
* B2 endpoint quality regrouped by admission class and age band.

No run, no GPU, no writes outside ``--out-dir``.
"""
import argparse
import collections
import csv
import json
import math
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_b1_analyze as b1a  # noqa: E402
import tm_service_runtime as svc  # noqa: E402

S4_RUN = ROOT / ('output/s6/gs_service_s4/main/package/attempts/'
                 'attempt_20261031T141012Z/ctl_s0')
B1_RUN = ROOT / 'output/s6/gs_budget_b1/attempts/attempt_20261102T031158Z/b1_s0'
B2_RUN = ROOT / 'output/s6/gs_budget_b2/attempts/attempt_20261102T053422Z/b2_s0'
FROZEN = ROOT / 'output/s6/gs_budget_b1/inputs/frozen_eval_manifest.json'
BUCKET_SEC = 5.0
AGE_BANDS = ((0.0, 10.0, '[0,10]'), (10.0, 30.0, '(10,30]'),
             (30.0, float('inf'), '>30'))
TAIL_RANGE = (125.0, 140.0)
UNDERBUDGET_RE = re.compile(r'\[B2\]\[underbudget_(select|exit)\] (.*)')
STATS_MARKER = '[B2] underbudget_stats '


def _json_lines(path):
    return [json.loads(line) for line in open(path)]


def _pct(values, p):
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def _summarize(values):
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    return dict(n=len(vals), min=min(vals) if vals else None,
                p10=_pct(vals, 0.10), median=statistics.median(vals) if vals else None,
                mean=statistics.mean(vals) if vals else None,
                max=max(vals) if vals else None)


def _run_analysis(run_dir):
    run_dir = Path(run_dir)
    rows = b1a._rows(run_dir)
    gate = svc._service_gate_95(rows)
    t0, t1 = gate.get('start_ns'), gate.get('finish_ns')
    if t0 is None or t1 is None:
        raise SystemExit('service window unavailable for %s: %s'
                         % (run_dir, gate.get('reason')))
    completions = [r for r in rows if r.get('stage') == 'optimizer_completed']
    valid = [r for r in completions if b1a._valid_completion(r)]
    valid_in_w, seen = [], set()
    for row in valid:
        ts = int(row['monotonic_ns'])
        token = row.get('step_token')
        if token in seen:
            continue
        if t0 <= ts < t1:
            seen.add(token)
            valid_in_w.append(row)
    resources = [r for r in rows if r.get('stage') == 'resources']
    accept_train = [r for r in rows if r.get('stage') == 'accept_train']
    accept_test = [r for r in rows if r.get('stage') == 'accept_test']
    stop = next((r for r in rows if r.get('stage') == 'measurement_stop'), None)
    stop_ns = int(stop['monotonic_ns']) if stop else None
    if stop_ns is None:
        end = next((r for r in rows if r.get('stage') == 'run_end'), None)
        stop_ns = int(end['monotonic_ns']) if end else t1

    # 5 s buckets aligned to the service window.
    window_sec = (t1 - t0) / 1e9
    n_buckets = max(1, int(math.ceil(window_sec / BUCKET_SEC)))
    buckets = []
    for k in range(n_buckets):
        lo = t0 + int(k * BUCKET_SEC * 1e9)
        hi = min(t1, t0 + int((k + 1) * BUCKET_SEC * 1e9))
        span = max((hi - lo) / 1e9, 1e-9)
        comps = [r for r in valid_in_w if lo <= int(r['monotonic_ns']) < hi]
        ngs = [int(r['n_gaussians']) for r in resources
               if lo <= int(r['monotonic_ns']) < hi]
        if not ngs:
            prior = [int(r['n_gaussians']) for r in resources
                     if int(r['monotonic_ns']) < hi]
            ngs = prior[-1:] if prior else []
        buckets.append(dict(
            bucket=k, start_offset_sec=(lo - t0) / 1e9, span_sec=span,
            valid_completions=len(comps),
            effective_iter_per_sec=len(comps) / span,
            n_gaussians_mean=(statistics.mean(ngs) if ngs else None),
            n_gaussians_last=(ngs[-1] if ngs else None)))

    by_occ = collections.defaultdict(dict)
    for row in rows:
        occ = row.get('occurrence_id')
        if occ:
            by_occ[occ].setdefault(row['stage'], row)
    selected_counts = collections.Counter(r.get('occurrence_id') for r in rows
                                          if r.get('stage') == 'selected')
    valid_counts = collections.Counter(r.get('occurrence_id') for r in valid)
    tags = collections.Counter(r.get('budget_tag') for r in rows
                               if r.get('stage') == 'selected')
    per_frame = []
    for row in sorted(accept_train, key=lambda r: int(r['monotonic_ns'])):
        occ = row.get('occurrence_id')
        accept_ns = int(row['monotonic_ns'])
        per_frame.append(dict(
            occurrence_id=occ, frame_uid=row.get('frame_uid'),
            accept_ns=accept_ns,
            accept_offset_sec=(accept_ns - t0) / 1e9,
            selected=int(selected_counts.get(occ, 0)),
            valid_updates=int(valid_counts.get(occ, 0)),
            admission_age_sec=(stop_ns - accept_ns) / 1e9,
        ))
    ages = [r['admission_age_sec'] for r in per_frame]
    age_bands = {}
    for lo, hi, name in AGE_BANDS:
        selected = [a for a in ages if lo <= a < hi]
        age_bands[name] = dict(n=len(selected), mean=(statistics.mean(selected)
                                                      if selected else None))

    return dict(
        run_dir=str(run_dir),
        service_window=dict(t0_monotonic_ns=int(t0), t1_monotonic_ns=int(t1),
                            window_sec=window_sec,
                            t1_definition='min(common deadline, run_end, measurement_stop)',
                            stop_monotonic_ns=stop_ns),
        effective=dict(window_sec=window_sec,
                       unique_valid_completions_in_w=len(valid_in_w),
                       iter_per_sec=len(valid_in_w) / window_sec,
                       total_valid_completions=len(valid),
                       total_optimizer_completed=len(completions),
                       definition='unique step_token; completion_evidence=cuda_event_synchronize; '
                                  'finite_loss=true; effective_gradient=true; time in W'),
        buckets=buckets,
        selection_tags=dict(tags),
        accepted_train=len(accept_train),
        accepted_test=len(accept_test),
        per_frame=per_frame,
        admission_age=_summarize(ages),
        admission_age_bands=age_bands,
    )


def _classify_sets(run, frozen, sets):
    out = {}
    for name, entries in sets.items():
        counts = collections.Counter()
        reasons = collections.Counter()
        rows = []
        for entry in entries:
            cls = _classify_entry(run, entry)
            counts[cls['cls']] += 1
            if cls['cls'] == 'not_admitted_known':
                reasons[str(cls.get('reason'))] += 1
            elif cls['cls'] == 'unknown':
                reasons[str(cls.get('reason'))] += 1
            rows.append(dict(image_md5=entry['image_md5'],
                             source_time=float(entry['source_time']),
                             source_progress_sec=float(entry['source_progress_sec']),
                             cls=cls['cls'], run_uid=cls['uid'], reason=cls['reason'],
                             admission_age_sec=cls.get('admission_age_sec')))
        out[name] = dict(counts=dict(counts), reasons=dict(reasons), rows=rows)
    return out


def _classify_entry(run, entry):
    decisions = run['_decisions']
    by_md5 = run['_by_md5']
    uid_accept = run['_uid_accept']
    uid_accept_test = run['_uid_accept_test']
    candidates = by_md5.get(entry['image_md5'], [])
    if not candidates:
        return dict(cls='unknown', uid=None, reason='identity_not_seen')
    row = min(candidates, key=lambda d: abs(float(d['source_time'] or 0)
                                           - float(entry['source_time'])))
    if abs(float(row['source_time'] or 0) - float(entry['source_time'])) > 0.5:
        return dict(cls='unknown', uid=None, reason='timestamp_mismatch')
    uid = int(row['uid']) if row['uid'] is not None else None
    if row['decision'] == 'accepted' and row['split'] == 'train':
        return dict(cls='train', uid=uid, reason=row['reason'],
                    admission_age_sec=((run['service_window']['stop_monotonic_ns']
                                        - uid_accept[uid]) / 1e9
                                       if uid in uid_accept else None))
    if row['decision'] == 'accepted' and row['split'] == 'test':
        return dict(cls='test', uid=uid, reason=row['reason'])
    # Seen this identity but not admitted: a *known* rejection reason
    # (rate_limit / low_motion / ...), not a missing identity.
    return dict(cls='not_admitted_known', uid=uid, reason=row['reason'])


def _attach_decisions(run):
    decisions = []
    for line in open(Path(run['run_dir']) / 'pair_live.jsonl'):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if 'decision' not in row:
            continue
        decisions.append(dict(md5=row.get('camera_image_md5'),
                              source_time=row.get('camera_header_ts'),
                              decision=row.get('decision'), reason=row.get('reason'),
                              split=row.get('split'), uid=row.get('uid')))
    by_md5 = collections.defaultdict(list)
    for row in decisions:
        by_md5[row['md5']].append(row)
    rows = b1a._rows(run['run_dir'])
    accept_train = [r for r in rows if r.get('stage') == 'accept_train']
    accept_test = [r for r in rows if r.get('stage') == 'accept_test']
    run['_decisions'] = decisions
    run['_by_md5'] = by_md5
    run['_uid_accept'] = {int(r['frame_uid']): int(r['monotonic_ns'])
                          for r in accept_train if r.get('frame_uid') is not None}
    run['_uid_accept_test'] = {int(r['frame_uid']): int(r['monotonic_ns'])
                               for r in accept_test if r.get('frame_uid') is not None}


def _underbudget_log(log_path):
    selects, exits, stats = [], [], None
    for line in open(log_path, errors='replace'):
        if STATS_MARKER in line:
            payload = line.split(STATS_MARKER, 1)[1].strip()
            try:
                stats = json.loads(payload)
            except Exception:
                stats = dict(parse_error=payload[:200])
            continue
        match = UNDERBUDGET_RE.search(line)
        if not match:
            continue
        kind, body = match.group(1), match.group(2)
        fields = dict(re.findall(r'(\w+)=(-?\d+)', body))
        rec = {k: int(v) for k, v in fields.items()}
        (selects if kind == 'select' else exits).append(rec)
    return dict(schema='gs-b2-underbudget-log-v1', selects=selects, exits=exits,
                stats=stats, select_count=len(selects), exit_count=len(exits))


def _quality_by_group(per_image_csv, group_of):
    rows = list(csv.DictReader(open(per_image_csv)))
    groups = collections.defaultdict(list)
    for row in rows:
        key = group_of(row)
        if key is None:
            continue
        groups[key].append(row)
    out = {}
    for key, selected in sorted(groups.items(), key=lambda kv: str(kv[0])):
        psnr = [float(r['psnr']) for r in selected]
        delta = [float(r['delta_psnr']) for r in selected
                 if r.get('delta_psnr') not in ('', None)]
        out[str(key)] = dict(n=len(selected),
                             psnr_mean=statistics.mean(psnr),
                             q4_psnr_mean=(statistics.mean(float(r['q4_psnr'])
                                                           for r in selected)
                                           if selected and selected[0]['q4_psnr'] else None),
                             delta_psnr_mean=(statistics.mean(delta) if delta else None))
    return out


def _fps_vs_points(path):
    rows = list(csv.DictReader(open(path)))
    series = []
    for row in rows:
        try:
            series.append(dict(wall_time=float(row['wall_time']),
                               iteration=int(float(row['iteration'])),
                               fps=float(row['fps']),
                               points=int(float(row['points']))))
        except (KeyError, ValueError):
            continue
    xs = [r['points'] for r in series]
    ys = [r['fps'] for r in series]
    pearson = None
    if len(xs) > 2:
        mx, my = statistics.mean(xs), statistics.mean(ys)
        cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        den = math.sqrt(sum((x - mx) ** 2 for x in xs)
                        * sum((y - my) ** 2 for y in ys))
        pearson = cov / den if den else None
    return dict(source=str(path), n=len(series), pearson=pearson,
                fps_mean=statistics.mean(ys) if ys else None,
                fps_min=min(ys) if ys else None,
                fps_max=max(ys) if ys else None,
                points_mean=statistics.mean(xs) if xs else None,
                points_note="the fps_log 'points' column is int(gaussians.get_xyz.shape[0]) "
                            "(current Gaussian count; train_slam.py tracker tick), not the "
                            "provider point count and not the N(t) bucket mean in buckets_*.csv",
                series=series)


def _plot_fps(curves, out_path):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except Exception:
        return False
    fig, ax = plt.subplots(figsize=(6, 4.2))
    for label, series, color in curves:
        if not series:
            continue
        ax.scatter([r['points'] for r in series], [r['fps'] for r in series],
                   label=label, color=color, s=14)
    ax.set_xlabel('Gaussian count (fps_log points = get_xyz.shape[0])')
    ax.set_ylabel('fps (5 s window)')
    ax.set_title('fps vs Gaussian count (descriptive, per 5 s window)')
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)
    return True


def _plot(curves, out_path):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except Exception:
        return False
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.2))
    for label, rows, color in curves:
        xs = [r['start_offset_sec'] + r['span_sec'] / 2 for r in rows]
        axes[0].plot(xs, [r['n_gaussians_last'] for r in rows], label=label, color=color)
        axes[1].plot(xs, [r['effective_iter_per_sec'] for r in rows], label=label, color=color)
        axes[2].scatter([r['n_gaussians_mean'] for r in rows
                         if r['n_gaussians_mean'] is not None],
                        [r['effective_iter_per_sec'] for r in rows
                         if r['n_gaussians_mean'] is not None],
                        label=label, color=color, s=12)
    axes[0].set_title('N(t) 5 s buckets')
    axes[0].set_xlabel('service window (s)')
    axes[0].set_ylabel('Gaussians')
    axes[1].set_title('effective iter/s 5 s buckets')
    axes[1].set_xlabel('service window (s)')
    axes[2].set_title('iter/s vs N')
    axes[2].set_xlabel('mean Gaussians')
    axes[2].set_ylabel('effective iter/s')
    for ax in axes:
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)
    return True


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--b2-run', default=str(B2_RUN))
    parser.add_argument('--b1-run', default=str(B1_RUN))
    parser.add_argument('--s4-run', default=str(S4_RUN))
    parser.add_argument('--frozen', default=str(FROZEN))
    parser.add_argument('--b2-per-image', default=str(
        Path(B2_RUN).parent / 'endpoint_eval' / 'per_image.csv'))
    parser.add_argument('--b2-train-log', default=str(
        Path(B2_RUN).parent / 'train.log'))
    args = parser.parse_args(argv)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    frozen = json.loads(Path(args.frozen).read_text())
    sets = dict(last98=frozen['last_train'],
                tail43=[e for e in frozen['last_train']
                        if TAIL_RANGE[0] <= float(e['source_progress_sec']) < TAIL_RANGE[1]],
                fixed40=frozen['fixed40'])

    runs = {}
    for name, path in (('S4', args.s4_run), ('B1', args.b1_run), ('B2', args.b2_run)):
        if not Path(path).exists():
            continue
        runs[name] = _run_analysis(path)

    for name, run in runs.items():
        _attach_decisions(run)
        run['classify'] = _classify_sets(run, frozen, sets)

    quality = None
    b2 = runs.get('B2')
    if b2 is not None and Path(args.b2_per_image).is_file():
        entry_by_key = {}
        for name, entries in sets.items():
            for entry in entries:
                entry_by_key[('last98' if name in ('last98', 'tail43') else 'fixed40',
                              entry['image_md5'], round(float(entry['source_time']), 6))] = entry
        cls_by_key = {}
        for name, payload in b2['classify'].items():
            for row in payload['rows']:
                key = ('last98' if name in ('last98', 'tail43') else 'fixed40',
                       row['image_md5'], round(row['source_time'], 6))
                cls_by_key[key] = row
        per_image = list(csv.DictReader(open(args.b2_per_image)))
        last_rows = [r for r in per_image if r['split'] == 'last_train']
        last_by_key = {(r['image_md5'], round(float(r['source_time']), 6)): r
                       for r in last_rows}
        quality = dict(
            by_class={},
            by_admission_band={},
            tail43_by_class={},
        )
        class_groups = collections.defaultdict(list)
        band_groups = collections.defaultdict(list)
        tail_groups = collections.defaultdict(list)
        for entry in sets['last98']:
            key = (entry['image_md5'], round(float(entry['source_time']), 6))
            row = last_by_key.get(key)
            cls = cls_by_key.get(('last98', key[0], key[1]))
            if row is None or cls is None:
                continue
            class_groups[cls['cls']].append(row)
            if cls['cls'] == 'train' and cls.get('admission_age_sec') is not None:
                age = cls['admission_age_sec']
                for lo, hi, name in AGE_BANDS:
                    if lo <= age < hi:
                        band_groups[name].append(row)
                        break
            if TAIL_RANGE[0] <= float(entry['source_progress_sec']) < TAIL_RANGE[1]:
                tail_groups[cls['cls']].append(row)

        def agg(rows):
            if not rows:
                return dict(n=0)
            return dict(n=len(rows),
                        psnr_mean=statistics.mean(float(r['psnr']) for r in rows),
                        q4_psnr_mean=statistics.mean(float(r['q4_psnr']) for r in rows),
                        delta_psnr_mean=statistics.mean(float(r['delta_psnr']) for r in rows))

        quality['by_class'] = {k: agg(v) for k, v in sorted(class_groups.items())}
        quality['by_admission_band'] = {k: agg(v) for k, v in sorted(band_groups.items())}
        quality['tail43_by_class'] = {k: agg(v) for k, v in sorted(tail_groups.items())}
        quality['rows_total'] = len(last_rows)

        fixed_by_key = {(r['image_md5'], round(float(r['source_time']), 6)): r
                        for r in per_image if r['split'] == 'fixed40'}
        fixed_groups = collections.defaultdict(list)
        for entry in sets['fixed40']:
            key = (entry['image_md5'], round(float(entry['source_time']), 6))
            row = fixed_by_key.get(key)
            cls = cls_by_key.get(('fixed40', key[0], key[1]))
            if row is not None and cls is not None:
                fixed_groups[cls['cls']].append(row)
        quality['fixed40_by_class'] = {k: agg(v) for k, v in sorted(fixed_groups.items())}

        train_detail = []
        for entry in sets['last98']:
            key = (entry['image_md5'], round(float(entry['source_time']), 6))
            row = last_by_key.get(key)
            cls = cls_by_key.get(('last98', key[0], key[1]))
            if row is None or cls is None or cls['cls'] != 'train':
                continue
            train_detail.append(dict(
                image_md5=entry['image_md5'],
                source_progress_sec=float(entry['source_progress_sec']),
                run_uid=cls.get('run_uid'),
                admission_age_sec=cls.get('admission_age_sec'),
                psnr=float(row['psnr']), q4_psnr=float(row['q4_psnr']),
                b1_psnr=(float(row['b1_psnr']) if row.get('b1_psnr') else None),
                delta_psnr=float(row['delta_psnr']),
                delta_psnr_vs_b1=(float(row['delta_psnr_vs_b1'])
                                  if row.get('delta_psnr_vs_b1') else None)))
        quality['train_admitted_rows'] = train_detail

    underbudget = (_underbudget_log(args.b2_train_log)
                   if Path(args.b2_train_log).is_file() else None)

    accounting = None
    if underbudget is not None and Path(args.b2_run).exists():
        rows = b1a._rows(args.b2_run)
        occ_uid = {r['occurrence_id']: int(r['frame_uid'])
                   for r in rows if r.get('stage') == 'accept_train'
                   and r.get('frame_uid') is not None}
        total_by_uid = collections.Counter(occ_uid.get(r.get('occurrence_id'))
                                           for r in rows if r.get('stage') == 'selected')
        under_by_uid = collections.Counter(
            occ_uid.get(r.get('occurrence_id')) for r in rows
            if r.get('stage') == 'selected' and r.get('budget_tag') == 'underbudget')
        stats = underbudget.get('stats') or {}
        records = stats.get('records') or []
        attempts = {int(r['uid']): int(r['attempts']) for r in records}
        diffs = [attempts.get(uid, 0) - under_by_uid.get(uid, 0)
                 for uid in sorted(attempts)]
        accounting = dict(
            schema='gs-b2-selection-accounting-v1',
            module_selected=int(stats.get('selected') or 0),
            r4_selected_total=sum(total_by_uid.values()),
            r4_selected_by_tag=dict(collections.Counter(
                r.get('budget_tag') for r in rows if r.get('stage') == 'selected')),
            r4_underbudget_by_uid=dict(under_by_uid),
            module_attempts_by_uid=attempts,
            module_attempts_minus_r4_underbudget=_summarize(diffs),
            per_uid_attempts=_summarize(list(attempts.values())),
            module_attempts_total=sum(attempts.values()),
            exit_events=int(stats.get('exit_events') or 0),
            note=('The under-budget selector is consulted every iteration before the '
                  'priority chain; on iterations where the unchanged new-frame priority '
                  'wins it still charges one attempt.  module_attempts_total minus the '
                  'R4 underbudget-tagged selections equals that count.  No frame exited '
                  '(exit_events=0), so the extra bookkeeping did not change any choice.'),
        )

    payload_extra = {}
    if accounting is not None:
        payload_extra['selection_accounting'] = accounting
    fps = {}
    fps_curves = []
    colors = {'S4': '#888888', 'B1': '#1f77b4', 'B2': '#d62728'}
    for name, run in runs.items():
        path = Path(run['run_dir']) / 'model' / 'fps_log.csv'
        if path.is_file():
            fps[name] = _fps_vs_points(path)
            fps_curves.append((name, fps[name]['series'], colors.get(name, '#000000')))
    payload_extra['fps_vs_points'] = fps

    payload = dict(
        schema='gs-b2-analysis-v1',
        revision=dict(
            round='haiku-review-20261102-corrections',
            corrections=[
                'identity classes: train / test / not_admitted_known (known reject '
                'reason preserved) / unknown (identity not seen or timestamp mismatch); '
                'prior output merged known rejects into "unknown" and "absent"',
                "fps_log points semantics: int(gaussians.get_xyz.shape[0]), not provider "
                "point count; axis relabelled and figure redrawn from the same raw csv",
            ],
            archived_originals=('output/s6/gs_budget_b2/archive/'
                                'original_20261102_review1/'),
            original_values_touched=False,
            note='only derived labels/notes were corrected; R4, CSV/PNG maps, '
                 'checkpoints and depth tensors are unchanged'),
        classification_scheme=dict(
            train='accepted train occurrence in this run',
            test='accepted test occurrence only',
            not_admitted_known='identity seen in this run but not admitted; known reason '
                               '(rate_limit/low_motion/...) kept in reasons',
            unknown='identity not seen in this run, or md5 matched at a mismatched '
                    'source time',
        ),
        bucket_sec=BUCKET_SEC,
        age_bands=[name for _, _, name in AGE_BANDS],
        runs={name: {k: v for k, v in run.items()
                     if not k.startswith('_')} for name, run in runs.items()},
        underbudget_log=underbudget,
        endpoint_quality=quality,
        **payload_extra,
        confounders=[
            'Gaussian count, densification clock and map growth are outputs of the '
            'same run; the N-vs-iter/s relation is not causal.',
            'Window composition / visibility (which accepted frames are live) changes '
            'over source time and is not controlled here.',
            'Test-frame publication and queue stalls interleave with training; a 5 s '
            'bucket can contain idle gaps.',
            'B2 changes only selection order; admission set, densify and map-extension '
            'code are unchanged from B1.',
        ],
    )
    (out / 'analysis.json').write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    for name, run in runs.items():
        with open(out / ('buckets_%s.csv' % name), 'w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(run['buckets'][0].keys()))
            writer.writeheader()
            writer.writerows(run['buckets'])
        with open(out / ('per_frame_%s.csv' % name), 'w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(run['per_frame'][0].keys()))
            writer.writeheader()
            writer.writerows(run['per_frame'])
    plotted = _plot([(name, run['buckets'], colors.get(name, '#000000'))
                     for name, run in runs.items()], out / 'service_curves.png')
    fps_plotted = _plot_fps(fps_curves, out / 'fps_vs_points.png')
    payload['plot_written'] = plotted
    payload['fps_plot_written'] = fps_plotted
    (out / 'analysis.json').write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps({name: dict(effective=run['effective'],
                                 admission_age=run['admission_age'],
                                 admission_age_bands=run['admission_age_bands'],
                                 selection_tags=run['selection_tags'])
                      for name, run in runs.items()}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
