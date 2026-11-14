#!/usr/bin/env python3
"""GS-Q4 CPU-only ledger, coverage, neighborhood and scatter analysis.

Reads the R4 flow ledger and the one forward-render table produced by
``scripts/gs_q4_render_all.py``.  It never starts GPU, training, ROS or a bag
playback.  ``selected`` and effective ``optimizer_completed`` are kept as two
separate columns; a selection is never promoted to a valid update.
"""
import argparse
import bisect
import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np


def _load_json(path):
    return json.loads(Path(path).read_text())


def _load_csv(path):
    with open(path, newline='') as stream:
        return list(csv.DictReader(stream))


def _write_csv(path, rows, fields=None):
    if not rows:
        Path(path).write_text('')
        return
    if fields is None:
        fields = list(rows[0].keys())
    with open(path, 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _valid_completion(event):
    return (event.get('completion_evidence') == 'cuda_event_synchronize'
            and event.get('finite_loss') is True
            and event.get('effective_gradient') is True)


def _ledger_budget(attempt):
    run_dir = Path(attempt) / 'ctl_s0'
    events = []
    for line in open(run_dir / 'r4/events.jsonl'):
        line = line.strip()
        if line:
            events.append(json.loads(line))

    accept = {}
    for event in events:
        if event.get('stage') == 'accept_train':
            accept[event['occurrence_id']] = event
    occurrence_to_uid = {oid: int(event['frame_uid'])
                         for oid, event in accept.items()}

    selected = [e for e in events if e.get('stage') == 'selected']
    completed = [e for e in events if e.get('stage') == 'optimizer_completed']
    valid = [e for e in completed if _valid_completion(e)]

    # Unique step_token de-duplication (the contract, even though this run has
    # no duplicate tokens).
    token_to_event = {}
    for event in valid:
        token = event.get('step_token')
        if token is None:
            continue
        token_to_event.setdefault(token, event)
    valid_unique = list(token_to_event.values())
    duplicate_tokens = len(valid) - len(valid_unique)

    selected_by_uid = Counter()
    selected_event_by_id = {}
    for event in selected:
        oid = event.get('occurrence_id')
        selected_event_by_id[event['event_id']] = event
        if oid in occurrence_to_uid:
            selected_by_uid[occurrence_to_uid[oid]] += 1

    valid_by_uid = Counter()
    tokens_by_uid = defaultdict(set)
    first_valid = {}
    last_valid = {}
    for event in valid_unique:
        participants = event.get('participant_occurrence_ids') or []
        token = event.get('step_token')
        for oid in participants:
            uid = occurrence_to_uid.get(oid)
            if uid is None:
                continue
            valid_by_uid[uid] += 1
            tokens_by_uid[uid].add(token)
            ns = int(event['monotonic_ns'])
            first_valid[uid] = min(first_valid.get(uid, ns), ns)
            last_valid[uid] = max(last_valid.get(uid, ns), ns)

    # Every selected event either references a valid completion or is classified
    # below; nothing is silently dropped.
    completed_selection_ids = set()
    for event in valid_unique:
        for sid in event.get('selection_event_ids') or []:
            completed_selection_ids.add(sid)
    uncompleted = []
    stages_by_occurrence = defaultdict(list)
    for event in events:
        oid = event.get('occurrence_id')
        if oid:
            stages_by_occurrence[oid].append(event)
    for event in selected:
        if event['event_id'] in completed_selection_ids:
            continue
        oid = event.get('occurrence_id')
        later = [e for e in stages_by_occurrence.get(oid, [])
                 if int(e['monotonic_ns']) >= int(event['monotonic_ns'])]
        skip = [e for e in later
                if e.get('stage') == 'skip'
                and e.get('iteration') == event.get('iteration')]
        if skip:
            classification = 'skipped'
            detail = str(skip[0].get('reason') or '')
        elif any(e.get('stage') == 'optimizer_completed'
                 and int(e['monotonic_ns']) > int(event['monotonic_ns'])
                 for e in later):
            classification = 'unassociated_other_completion'
            detail = 'later completion exists but does not reference this selection'
        else:
            classification = 'terminal_incomplete'
            detail = 'no later completion before terminal cut'
        uncompleted.append(dict(
            selection_event_id=int(event['event_id']),
            occurrence_id=oid,
            frame_uid=occurrence_to_uid.get(oid),
            iteration=event.get('iteration'),
            classification=classification,
            detail=detail,
        ))

    selected_occ = {e.get('occurrence_id') for e in selected}
    valid_occ = {oid for e in valid_unique
                 for oid in (e.get('participant_occurrence_ids') or [])}
    global_budget = dict(
        schema='gs-q4-budget-global-v1',
        attempt=str(Path(attempt).resolve()),
        accept_train_events=len(accept),
        accept_train_unique_occurrences=len(accept),
        selected_events=len(selected),
        selected_unique_occurrences=len(selected_occ),
        optimizer_completed_events=len(completed),
        valid_completions_raw=len(valid),
        valid_completions_unique_step_token=len(valid_unique),
        duplicate_step_tokens=duplicate_tokens,
        unique_step_tokens=len({e.get('step_token') for e in valid_unique}),
        selected_not_in_accept=len(selected_occ - set(accept)),
        valid_not_in_accept=len(valid_occ - set(accept)),
        accept_never_selected=len(set(accept) - selected_occ),
        frames_accepted=len(set(occurrence_to_uid.values())),
        frames_with_any_selected=len(selected_by_uid),
        frames_with_any_valid=len(valid_by_uid),
        frames_with_zero_valid=len(set(occurrence_to_uid.values()) - set(valid_by_uid)),
        selected_count_sum=sum(selected_by_uid.values()),
        valid_count_sum=sum(valid_by_uid.values()),
        uncompleted_selected=len(uncompleted),
        uncompleted_by_class=dict(Counter(r['classification'] for r in uncompleted)),
        definition=('selected is the ledger selection count; valid is '
                    'optimizer_completed with cuda_event_synchronize + finite_loss + '
                    'effective_gradient, de-duplicated by unique step_token and '
                    'mapped back through participant_occurrence_ids'),
    )
    return dict(events=events, accept=accept, occurrence_to_uid=occurrence_to_uid,
                selected_by_uid=selected_by_uid, valid_by_uid=valid_by_uid,
                tokens_by_uid=tokens_by_uid, first_valid=first_valid,
                last_valid=last_valid, uncompleted=uncompleted,
                global_budget=global_budget)


def _neighborhood(manifest, budget):
    eval_entries = manifest['eval']
    train = sorted(manifest['train'], key=lambda e: (e['source_time'], e['uid']))
    times = [e['source_time'] for e in train]
    rows = []
    for entry in eval_entries:
        t = entry['source_time']
        lo = bisect.bisect_left(times, t - 2.0)
        hi = bisect.bisect_right(times, t + 2.0)
        neighbors = train[lo:hi]
        selected_sum = sum(int(budget['selected_by_uid'].get(n['uid'], 0))
                           for n in neighbors)
        valid_sum = sum(int(budget['valid_by_uid'].get(n['uid'], 0))
                        for n in neighbors)
        nearest = min(neighbors, key=lambda n: abs(n['source_time'] - t)) if neighbors else None
        if nearest is None:
            pose = dict(nearest_train_uid=None, nearest_abs_time_diff_sec=None,
                        nearest_translation_diff_m=None,
                        nearest_rotation_diff_deg=None)
        else:
            c_eval, r_eval = _center_rotation(entry['w2c'])
            c_train, r_train = _center_rotation(nearest['w2c'])
            pose = dict(
                nearest_train_uid=int(nearest['uid']),
                nearest_abs_time_diff_sec=abs(nearest['source_time'] - t),
                nearest_translation_diff_m=float(np.linalg.norm(c_train - c_eval)),
                nearest_rotation_diff_deg=_rotation_angle_deg(r_eval, r_train),
            )
        rows.append(dict(
            ordinal=int(entry['ordinal']),
            image_md5=entry['image_md5'],
            source_time=t,
            source_progress_sec=entry['source_progress_sec'],
            online_admission=entry.get('online_admission', ''),
            neighbor_train_count=len(neighbors),
            neighbor_selected_sum=selected_sum,
            neighbor_valid_sum=valid_sum,
            **pose,
        ))
    return rows


def _center_rotation(w2c):
    w2c = np.asarray(w2c, dtype=np.float64)
    rot = w2c[:3, :3]
    center = -rot.T @ w2c[:3, 3]
    return center, rot


def _rotation_angle_deg(rot_a, rot_b):
    value = (np.trace(rot_a.T @ rot_b) - 1.0) / 2.0
    value = min(1.0, max(-1.0, float(value)))
    return math.degrees(math.acos(value))


def _correlations(x, y):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(x) < 3 or np.std(x) == 0 or np.std(y) == 0:
        return dict(n=len(x), pearson=None, spearman=None)
    pearson = float(np.corrcoef(x, y)[0, 1])
    try:
        from scipy.stats import spearmanr
        spearman = float(spearmanr(x, y).correlation)
    except Exception:
        order_x = np.argsort(np.argsort(x))
        order_y = np.argsort(np.argsort(y))
        spearman = float(np.corrcoef(order_x, order_y)[0, 1])
    return dict(n=len(x), pearson=pearson, spearman=spearman)


def _render_rows(render_dir):
    path = Path(render_dir) / 'per_camera.csv'
    if not path.is_file():
        return None
    return _load_csv(path)


def _merge_train_budget(manifest, budget, render_rows):
    render_by_uid = {}
    if render_rows is not None:
        render_by_uid = {int(r['uid']): r for r in render_rows if r['split'] == 'train'}
    rows = []
    for entry in sorted(manifest['train'], key=lambda e: (e['source_time'], e['uid'])):
        uid = int(entry['uid'])
        render = render_by_uid.get(uid, {})
        rows.append(dict(
            uid=uid,
            image_md5=entry['image_md5'],
            source_time=entry['source_time'],
            source_progress_sec=entry['source_progress_sec'],
            selected_count=int(budget['selected_by_uid'].get(uid, 0)),
            valid_completed_count=int(budget['valid_by_uid'].get(uid, 0)),
            unique_step_tokens=len(budget['tokens_by_uid'].get(uid, set())),
            first_valid_monotonic_ns=budget['first_valid'].get(uid),
            last_valid_monotonic_ns=budget['last_valid'].get(uid),
            psnr=render.get('psnr', ''),
            ssim=render.get('ssim', ''),
            alpha_mean=render.get('alpha_mean', ''),
            alpha_lt_0_5_frac=render.get('alpha_lt_0_5_frac', ''),
            radii_positive=render.get('radii_positive', ''),
            rgb_std=render.get('rgb_std', ''),
        ))
    return rows


def _q3_crosscheck(render_rows, q3_table):
    if render_rows is None:
        return dict(status='render table missing')
    new = {int(r['ordinal']): r for r in render_rows if r['split'] == 'eval'}
    old = {int(r['ordinal']): r for r in _load_csv(q3_table)}
    rows = []
    for ordinal in sorted(old):
        if ordinal not in new:
            rows.append(dict(ordinal=ordinal, status='missing_new'))
            continue
        delta = float(new[ordinal]['psnr']) - float(old[ordinal]['psnr'])
        rows.append(dict(
            ordinal=ordinal,
            image_md5_old=old[ordinal]['image_md5'],
            image_md5_new=new[ordinal]['image_md5'],
            identity_match=(old[ordinal]['image_md5'] == new[ordinal]['image_md5']),
            psnr_q3=float(old[ordinal]['psnr']),
            psnr_new=float(new[ordinal]['psnr']),
            psnr_delta=delta,
            abs_delta=abs(delta),
            match_1e_4=abs(delta) <= 1e-4,
        ))
    matched = [r for r in rows if 'abs_delta' in r]
    return dict(
        n=len(rows), n_matched=len(matched),
        n_within_1e_4=sum(1 for r in matched if r['match_1e_4']),
        max_abs_delta=max((r['abs_delta'] for r in matched), default=None),
        mean_abs_delta=(statistics.mean(r['abs_delta'] for r in matched)
                        if matched else None),
        all_identity_match=all(r.get('identity_match', False) for r in matched),
        rows=rows,
    )


def _plots(train_rows, eval_rows, out_dir):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    train_x = [int(r['valid_completed_count']) for r in train_rows]
    train_y = [float(r['psnr']) for r in train_rows]
    train_c = [float(r['source_progress_sec']) for r in train_rows]
    train_low = [float(r['alpha_lt_0_5_frac']) for r in train_rows]
    train_size = [18.0 + 42.0 * (1.0 - min(1.0, max(0.0, low)))
                  for low in train_low]
    train_corr = _correlations(train_x, train_y)

    eval_x = [int(r['neighbor_valid_sum']) for r in eval_rows]
    eval_y = [float(r['psnr']) for r in eval_rows]
    eval_c = [float(r['source_progress_sec']) for r in eval_rows]
    eval_low = [float(r['alpha_lt_0_5_frac']) for r in eval_rows]
    eval_size = [40.0 + 110.0 * (1.0 - min(1.0, max(0.0, low)))
                 for low in eval_low]
    eval_corr = _correlations(eval_x, eval_y)

    fig, axes = plt.subplots(1, 2, figsize=(13.2, 5.4), constrained_layout=True)
    sc0 = axes[0].scatter(train_x, train_y, c=train_c, s=train_size,
                          cmap='viridis', alpha=0.82, edgecolors='none')
    axes[0].set_xlabel('train valid optimizer_completed (whole run)')
    axes[0].set_ylabel('terminal PSNR (dB)')
    axes[0].set_title('Train identities (N=%d)\nPearson r=%.3f, Spearman rho=%.3f'
                      % (train_corr['n'], train_corr['pearson'],
                         train_corr['spearman']))
    fig.colorbar(sc0, ax=axes[0], label='source progress (s)')

    sc1 = axes[1].scatter(eval_x, eval_y, c=eval_c, s=eval_size,
                          cmap='viridis', alpha=0.9, edgecolors='black',
                          linewidths=0.4)
    axes[1].set_xlabel('eval neighborhood valid updates (sum over train in t±2 s)')
    axes[1].set_ylabel('eval PSNR (dB)')
    axes[1].set_title('Fixed-40 eval identities (N=%d)\nPearson r=%.3f, Spearman rho=%.3f'
                      % (eval_corr['n'], eval_corr['pearson'],
                         eval_corr['spearman']))
    fig.colorbar(sc1, ax=axes[1], label='source progress (s)')

    fig.suptitle('GS-Q4 terminal map: training budget vs PSNR (descriptive only; '
                 'not a causal training-budget experiment)\n'
                 'point size ∝ 1 − fraction(alpha < 0.5); eval neighborhoods overlap '
                 'and must not be summed into a global step count', fontsize=9)
    fig.savefig(out_dir / 'quality_budget_scatter.png', dpi=170)
    fig.savefig(out_dir / 'quality_budget_scatter.svg')
    plt.close(fig)

    _write_csv(out_dir / 'scatter_train.csv', train_rows)
    _write_csv(out_dir / 'scatter_eval.csv', eval_rows)
    return dict(train=train_corr, eval=eval_corr)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--camera-manifest', required=True)
    parser.add_argument('--render-dir', default='')
    parser.add_argument('--q3-table', default='')
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--budget-only', action='store_true')
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = _load_json(args.camera_manifest)
    budget = _ledger_budget(args.attempt)

    render_rows = None if args.budget_only else _render_rows(args.render_dir)
    if not args.budget_only and render_rows is None:
        raise SystemExit('render per_camera.csv missing under %s' % args.render_dir)

    coverage = dict(
        schema='gs-q4-coverage-v1',
        accepted_train=manifest['coverage']['accepted_train'],
        renderable_train=manifest['coverage']['renderable_train'],
        missing_train=manifest['coverage']['missing_train'],
        accepted_train_with_selected=budget['global_budget']['frames_with_any_selected'],
        accepted_train_with_valid_update=budget['global_budget']['frames_with_any_valid'],
        accepted_train_zero_valid=budget['global_budget']['frames_with_zero_valid'],
        eval_list=manifest['coverage']['eval_list'],
        eval_admitted_test=manifest['coverage']['eval_admitted_test'],
        eval_dropped_low_motion=manifest['coverage']['eval_dropped_low_motion'],
        missing=manifest.get('missing', []),
        note=('accepted is the R4 accept_train population; renderable requires a '
              'recovered image_md5 payload and a finite pair_live pose. Selected and '
              'valid update counts are ledger identities, not render counts.'),
    )
    (out_dir / 'coverage.json').write_text(
        json.dumps(coverage, indent=2, sort_keys=True) + '\n')
    (out_dir / 'budget_global.json').write_text(
        json.dumps(budget['global_budget'], indent=2, sort_keys=True) + '\n')
    _write_csv(out_dir / 'uncompleted_selected.csv', budget['uncompleted'])

    train_rows = _merge_train_budget(manifest, budget, render_rows)
    _write_csv(out_dir / 'budget_per_train.csv', train_rows)

    eval_neighborhood = _neighborhood(manifest, budget)
    _write_csv(out_dir / 'eval_neighborhood.csv', eval_neighborhood)

    analysis = dict(
        schema='gs-q4-analysis-v1',
        generated_utc=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        coverage=coverage,
        budget_global=budget['global_budget'],
        uncompleted_by_class=dict(Counter(r['classification']
                                          for r in budget['uncompleted'])),
        q3_crosscheck=None,
        correlations=None,
        notes=[
            'selected and valid updates are separate ledger quantities; a '
            'selection is not an update.',
            'eval neighborhoods are overlapping windows of the same whole-run '
            'train budget; the 40 neighborhood sums must not be added into a '
            'global step count.',
            'radii>0 is a frustum candidate count, not effective coverage.',
            'correlations are descriptive, not evidence that more steps would '
            'raise PSNR.',
        ],
    )

    if render_rows is not None:
        if args.q3_table:
            analysis['q3_crosscheck'] = _q3_crosscheck(render_rows, args.q3_table)
        eval_render = {int(r['ordinal']): r for r in render_rows if r['split'] == 'eval'}
        for row in eval_neighborhood:
            render = eval_render.get(int(row['ordinal']), {})
            row['psnr'] = render.get('psnr', '')
            row['ssim'] = render.get('ssim', '')
            row['alpha_mean'] = render.get('alpha_mean', '')
            row['alpha_lt_0_5_frac'] = render.get('alpha_lt_0_5_frac', '')
            row['radii_positive'] = render.get('radii_positive', '')
            row['rgb_std'] = render.get('rgb_std', '')
        _write_csv(out_dir / 'eval_neighborhood.csv', eval_neighborhood)
        analysis['correlations'] = _plots(train_rows, eval_neighborhood, out_dir)

    (out_dir / 'analysis_summary.json').write_text(
        json.dumps(analysis, indent=2, sort_keys=True) + '\n')
    print(json.dumps(analysis, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
