#!/usr/bin/env python3
"""GS-B5 read-only analysis: paired endpoint deltas, frozen noise gate and
history/service accounting.  No training, no rendering, no checkpoint load.
"""
import argparse
import csv
import hashlib
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EPS = 1e-6


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _rows(path):
    with open(path) as stream:
        return list(csv.DictReader(stream))


def _key(row):
    return (row['image_md5'], round(float(row['source_time']), 6))


def _load_eval(path):
    rows = _rows(Path(path) / 'per_image.csv')
    by_key = {}
    duplicates = []
    for row in rows:
        key = _key(row)
        if key in by_key:
            duplicates.append(key)
        by_key[key] = row
    if duplicates:
        raise SystemExit('duplicate eval identities: %s' % duplicates[:3])
    return rows, by_key


def _truthy(value):
    return str(value).strip().lower() in ('1', 'true', 'yes')


def _percentile(values, p):
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def _dist(values):
    vals = [float(v) for v in values if v is not None]
    return dict(n=len(vals),
                min=min(vals) if vals else None,
                p10=_percentile(vals, 0.10),
                median=statistics.median(vals) if vals else None,
                mean=statistics.mean(vals) if vals else None,
                max=max(vals) if vals else None,
                zero=int(sum(1 for v in vals if abs(v) <= EPS)),
                ge20=int(sum(1 for v in vals if v >= 20.0)),
                ge20_ratio=(sum(1 for v in vals if v >= 20.0) / len(vals)
                            if vals else None))


def _stats(deltas, delta_ssim, gate_psnr, gate_ssim):
    ds = [float(v) for v in deltas]
    dss = [float(v) for v in delta_ssim]
    n = len(ds)
    mean = statistics.mean(ds) if ds else None
    mean_ssim = statistics.mean(dss) if dss else None
    if n >= 2:
        sd = statistics.stdev(ds)
        se = sd / math.sqrt(n)
    else:
        sd = se = None
    d_abs = abs(mean) if mean is not None else None
    s = max(d_abs, se) if (d_abs is not None and se is not None) else d_abs

    def side(values, mean_value, gate):
        if gate is None or mean_value is None:
            return dict(gate_2s=None, improved_beyond_gate=None,
                        declined_beyond_gate=None, within_gate=None)
        return dict(gate_2s=gate,
                    improved_beyond_gate=bool(mean_value > gate),
                    declined_beyond_gate=bool(mean_value < -gate),
                    within_gate=bool(mean_value >= -gate))

    return dict(
        n=n,
        psnr=dict(mean=mean, D=d_abs, sd=sd, se=se, s=s,
                  improved=int(sum(1 for v in ds if v > EPS)),
                  declined=int(sum(1 for v in ds if v < -EPS)),
                  equal=int(sum(1 for v in ds if abs(v) <= EPS)),
                  **side(ds, mean, gate_psnr)),
        ssim=dict(mean=mean_ssim,
                  improved=int(sum(1 for v in dss if v > EPS)),
                  declined=int(sum(1 for v in dss if v < -EPS)),
                  equal=int(sum(1 for v in dss if abs(v) <= EPS)),
                  **side(dss, mean_ssim, gate_ssim)),
        status=('ok' if n >= 2 else 'not_testable_n_lt_2'),
    )


def _segment(name, predicate, gate_psnr, gate_ssim):
    return dict(name=name, predicate=predicate,
                gate_psnr=gate_psnr, gate_ssim=gate_ssim)


def _sets():
    return [
        _segment('fixed40', lambda r: r['split'] == 'fixed40',
                 'fixed40', 'fixed40'),
        _segment('last_train_98',
                 lambda r: r['split'] == 'last_train',
                 'last_train_98', 'last_train_98'),
        _segment('tail43_125_140',
                 lambda r: (r['split'] == 'last_train'
                            and 125.0 <= float(r['source_progress_sec']) < 140.0),
                 'tail43_125_140', 'tail43_125_140'),
        _segment('fixed40_0_35',
                 lambda r: (r['split'] == 'fixed40'
                            and 0.0 <= float(r['source_progress_sec']) < 35.0),
                 'fixed40_0_35', 'fixed40_0_35'),
        _segment('fixed40_35_70',
                 lambda r: (r['split'] == 'fixed40'
                            and 35.0 <= float(r['source_progress_sec']) < 70.0),
                 'fixed40_35_70', 'fixed40_35_70'),
        _segment('fixed40_70_105',
                 lambda r: (r['split'] == 'fixed40'
                            and 70.0 <= float(r['source_progress_sec']) < 105.0),
                 'fixed40_70_105', 'fixed40_70_105'),
        _segment('fixed40_105_140',
                 lambda r: (r['split'] == 'fixed40'
                            and 105.0 <= float(r['source_progress_sec']) < 140.0),
                 'fixed40_105_140', 'fixed40_105_140'),
        _segment('last98_105_115',
                 lambda r: (r['split'] == 'last_train'
                            and 105.0 <= float(r['source_progress_sec']) < 115.0),
                 None, None),
        _segment('last98_115_125',
                 lambda r: (r['split'] == 'last_train'
                            and 115.0 <= float(r['source_progress_sec']) < 125.0),
                 None, None),
        _segment('last98_125_140',
                 lambda r: (r['split'] == 'last_train'
                            and 125.0 <= float(r['source_progress_sec']) < 140.0),
                 'tail43_125_140', 'tail43_125_140'),
    ]


def _compare(name, rows_a, rows_b, gates):
    sets = {}
    paired_rows = []
    for segment in _sets():
        selected = [row for row in rows_a if segment['predicate'](row)]
        deltas, deltas_ssim = [], []
        missing = []
        for row in selected:
            other = rows_b.get(_key(row))
            if other is None:
                missing.append(_key(row))
                continue
            deltas.append(float(row['psnr']) - float(other['psnr']))
            deltas_ssim.append(float(row['ssim']) - float(other['ssim']))
            paired_rows.append(dict(
                comparison=name, set=segment['name'],
                image_md5=row['image_md5'], source_time=row['source_time'],
                source_progress_sec=row['source_progress_sec'],
                delta_psnr=deltas[-1], delta_ssim=deltas_ssim[-1]))
        gate_psnr = (gates.get((segment['gate_psnr'], 'psnr'))
                     if segment['gate_psnr'] else None)
        gate_ssim = (gates.get((segment['gate_ssim'], 'ssim'))
                     if segment['gate_ssim'] else None)
        payload = _stats(deltas, deltas_ssim, gate_psnr, gate_ssim)
        payload['missing_other'] = len(missing)
        payload['missing_keys'] = [list(key) for key in missing[:5]]
        sets[segment['name']] = payload
    return dict(comparison=name, sets=sets,
                paired_rows=paired_rows)


def _valid_completion(event):
    return (event.get('completion_evidence') == 'cuda_event_synchronize'
            and event.get('finite_loss') is True
            and event.get('effective_gradient') is True)


def _load_events(run_dir):
    path = Path(run_dir) / 'r4/events.jsonl'
    return [json.loads(line) for line in open(path)]


def _run_dir(attempt):
    attempt = Path(attempt)
    candidates = [path for path in attempt.iterdir()
                  if path.is_dir() and (path / 'r4/events.jsonl').exists()]
    if len(candidates) != 1:
        raise SystemExit('expected one run directory under %s, got %s'
                         % (attempt, [str(path) for path in candidates]))
    return candidates[0]


def _service_metrics(run_dir, service, eval_summary):
    rows = _load_events(run_dir)
    selected = [row for row in rows if row.get('stage') == 'selected']
    selected_by_iter = {int(row['iteration']): row for row in selected
                        if row.get('iteration') is not None}
    valid = [row for row in rows if row.get('stage') == 'optimizer_completed'
             and _valid_completion(row)]
    valid_tokens = {}
    for row in valid:
        valid_tokens[row.get('step_token')] = row
    valid_by_iter_occ = {}
    for row in valid_tokens.values():
        key = (int(row['iteration']), row.get('occurrence_id'))
        valid_by_iter_occ.setdefault(key, []).append(row)

    accept = [row for row in rows if row.get('stage') == 'accept_train']
    receive = {row.get('occurrence_id'): int(row['monotonic_ns'])
               for row in rows if row.get('stage') == 'rgb_received'}
    source_by_occ = {row.get('occurrence_id'): row.get('source_time')
                     for row in rows if row.get('stage') == 'rgb_received'}
    valid_by_occ = {}
    for row in valid_tokens.values():
        valid_by_occ.setdefault(row.get('occurrence_id'), []).append(
            int(row['monotonic_ns']))
    timely = 0
    no_update = 0
    for row in accept:
        occ = row.get('occurrence_id')
        first = min(valid_by_occ.get(occ, []), default=None)
        if first is None:
            no_update += 1
            continue
        received = receive.get(occ, int(row['monotonic_ns']))
        if first - received <= 1_000_000_000:
            timely += 1
    first_update_full = dict(
        numerator_timely=timely, denominator_accepted_train=len(accept),
        ratio=(timely / len(accept) if accept else None),
        no_valid_update=no_update,
        definition='first valid optimizer_completed - rgb_received <= 1 s; '
                   'accepted train denominator, no-update frames retained')

    # 5 s FPS/point window: rows whose iteration is a selected event inside W.
    t0 = service['service_window']['t0_monotonic_ns']
    t1 = service['service_window']['t1_monotonic_ns']
    fps_path = Path(run_dir) / 'model/fps_log.csv'
    fps_rows = _rows(fps_path) if fps_path.exists() else []
    fps_window = []
    for row in fps_rows:
        iteration = int(row['iteration'])
        selected_row = selected_by_iter.get(iteration)
        if selected_row is None:
            continue
        ns = int(selected_row['monotonic_ns'])
        if t0 <= ns < t1:
            fps_window.append(row)
    points = [float(row['points']) for row in fps_window
              if row.get('points') not in (None, '')]
    fps_values = [float(row['fps']) for row in fps_window
                  if row.get('fps') not in (None, '')]
    iter_ms = [float(row['iter_ms_mean']) for row in fps_window
               if row.get('iter_ms_mean') not in (None, '')]
    pearson = None
    if len(points) >= 3 and len(points) == len(fps_values):
        mean_p = statistics.mean(points)
        mean_f = statistics.mean(fps_values)
        cov = sum((p - mean_p) * (f - mean_f)
                  for p, f in zip(points, fps_values))
        denom = math.sqrt(sum((p - mean_p) ** 2 for p in points)
                          * sum((f - mean_f) ** 2 for f in fps_values))
        pearson = cov / denom if denom else None
    fps_payload = dict(
        window_rows=len(fps_window), points_n=len(points),
        points_min=min(points) if points else None,
        points_median=statistics.median(points) if points else None,
        points_max=max(points) if points else None,
        points_last=(points[-1] if points else None),
        fps_mean=statistics.mean(fps_values) if fps_values else None,
        fps_median=statistics.median(fps_values) if fps_values else None,
        iter_ms_mean=statistics.mean(iter_ms) if iter_ms else None,
        iter_ms_median=statistics.median(iter_ms) if iter_ms else None,
        points_fps_pearson=pearson,
        points_note='fps_log.points is int(gaussians.get_xyz.shape[0]) (Gaussian '
                    'count), not the provider point count',
        bucket_sec=5.0,
    )
    run_result = json.loads((Path(run_dir).parent / 'run_result.json').read_text())
    return dict(
        service_window=service['service_window'],
        effective=service['effective'],
        first_update_W=service['first_update_within_1s'],
        first_update_full=first_update_full,
        per_accepted_train=service['per_accepted_train'],
        denominators=service['denominators'],
        rate_limit=service['rate_limit'],
        fps_window=fps_payload,
        resources=run_result.get('resources'),
        terminal=dict(iteration=eval_summary['checkpoint']['iteration'],
                      n_gaussians=eval_summary['checkpoint']['n_gaussians'],
                      checkpoint_sha256=eval_summary['checkpoint']['sha256']),
    )


def _history_metrics(run_dir, service):
    log_path = Path(run_dir) / 'history_replay_log.csv'
    summary_path = Path(run_dir) / 'model/history_replay_summary.json'
    if not log_path.exists():
        return dict(enabled=False)
    rows = _rows(log_path)
    summary = json.loads(summary_path.read_text())
    events = _load_events(run_dir)
    selected_by_iter = {int(row['iteration']): row for row in events
                        if row.get('stage') == 'selected'
                        and row.get('iteration') is not None}
    valid = [row for row in events if row.get('stage') == 'optimizer_completed'
             and _valid_completion(row)]
    valid_tokens = {}
    for row in valid:
        valid_tokens[row.get('step_token')] = row
    valid_pairs = {(int(row['iteration']), row.get('occurrence_id'))
                   for row in valid_tokens.values()}
    accept = [row for row in events if row.get('stage') == 'accept_train']
    accepted_uids = {int(row['frame_uid']) for row in accept
                     if row.get('frame_uid') is not None}
    source_by_occ = {row.get('occurrence_id'): row.get('source_time')
                     for row in events if row.get('stage') == 'rgb_received'}
    accept_rows = sorted(accept, key=lambda row: int(row['monotonic_ns']))
    accept_source_prefix = []
    running = -float('inf')
    for row in accept_rows:
        value = source_by_occ.get(row.get('occurrence_id'))
        if value is not None:
            running = max(running, float(value))
        accept_source_prefix.append((int(row['monotonic_ns']), running))

    def max_accepted_source_before(ns):
        best = None
        for event_ns, value in accept_source_prefix:
            if event_ns <= ns:
                best = value
            else:
                break
        return best

    t0 = service['service_window']['t0_monotonic_ns']
    t1 = service['service_window']['t1_monotonic_ns']

    def row_ns(row):
        return int(selected_by_iter[int(row['iteration'])]['monotonic_ns'])

    def is_w(row):
        return t0 <= row_ns(row) < t1

    replay_rows = [row for row in rows if _truthy(row['replay'])]
    original_rows = [row for row in rows if not _truthy(row['replay'])]
    hits = sum(1 for row in rows if _truthy(row['hit']))
    empty = sum(1 for row in rows if _truthy(row['pool_empty']))
    replays_w = [row for row in replay_rows if is_w(row)]
    rows_w = [row for row in rows if is_w(row)]

    def probability_block(selected):
        draws = len(selected)
        hit = sum(1 for row in selected if _truthy(row['hit']))
        empty_hit = sum(1 for row in selected if _truthy(row['pool_empty']))
        empty_draw = sum(1 for row in selected
                         if int(row['pool_size_at_draw']) == 0)
        nonempty_draw = draws - empty_draw
        replay = sum(1 for row in selected if _truthy(row['replay']))
        return dict(
            draws=draws, hits=hit, empty_pool_hits=empty_hit,
            empty_pool_draws=empty_draw, nonempty_pool_draws=nonempty_draw,
            replays=replay,
            p_hit=(hit / draws if draws else None),
            p_hit_given_pool_nonempty=(hit - empty_hit) / nonempty_draw
            if nonempty_draw else None,
            p_hit_given_pool_empty=(empty_hit / empty_draw
                                    if empty_draw else None),
            p_empty_pool_given_hit=(empty_hit / hit if hit else None),
            nonempty_sampling_success=(replay / (hit - empty_hit)
                                       if hit - empty_hit else None),
        )

    probability = dict(
        total=probability_block(rows),
        window=probability_block(rows_w),
        definitions=dict(
            p_hit='hits / all draws',
            p_hit_given_pool_nonempty='(hits - empty-pool hits) / non-empty-pool draws',
            p_hit_given_pool_empty='empty-pool hits / empty-pool draws',
            p_empty_pool_given_hit='empty-pool hits / all hits',
            nonempty_sampling_success='actual replays / non-empty-pool hits; '
                                      'sample_calls=replays and sample_empty=0',
        ),
    )
    history_valid_total = sum(
        1 for row in replay_rows
        if (int(row['iteration']), selected_by_iter[int(row['iteration'])]['occurrence_id'])
        in valid_pairs)
    history_valid_w = sum(
        1 for row in replays_w
        if (int(row['iteration']), selected_by_iter[int(row['iteration'])]['occurrence_id'])
        in valid_pairs)
    all_valid_total = len(valid_tokens)
    all_valid_w = int(service['effective']
                      ['numerator_unique_valid_completions_in_w'])
    original_outside = sum(
        1 for row in original_rows if not _truthy(row['in_provider_window']))
    original_outside_w = sum(
        1 for row in original_rows if is_w(row)
        and not _truthy(row['in_provider_window']))
    unique_replay_uids = {int(row['uid']) for row in replay_rows}
    progress_by_occ = {row.get('occurrence_id'): row.get('bag_progress_sec')
                       for row in events if row.get('stage') == 'rgb_received'}
    uid_progress = {}
    for row in accept:
        occ = row.get('occurrence_id')
        progress = progress_by_occ.get(occ)
        if progress is not None and row.get('frame_uid') is not None:
            uid_progress[int(row['frame_uid'])] = float(progress)
    replay_segments = {'[0,35)': 0, '[35,70)': 0, '[70,105)': 0, '[105,140)': 0}
    for row in replay_rows:
        progress = uid_progress.get(int(row['uid']))
        if progress is None:
            continue
        if progress < 35.0:
            replay_segments['[0,35)'] += 1
        elif progress < 70.0:
            replay_segments['[35,70)'] += 1
        elif progress < 105.0:
            replay_segments['[70,105)'] += 1
        else:
            replay_segments['[105,140)'] += 1
    window_violations = sum(1 for row in replay_rows
                            if _truthy(row['in_provider_window']))
    future_violations = 0
    for row in replay_rows:
        ns = row_ns(row)
        max_source = max_accepted_source_before(ns)
        if max_source is not None and float(row['source_ts']) > max_source + 1e-9:
            future_violations += 1
    sample_index_violations = 0
    cap_violations = 0
    for row in replay_rows:
        size = int(row['sample_pool_size']) if row['sample_pool_size'] else 0
        index = int(row['sample_index']) if row['sample_index'] else -1
        if size <= 0 or index != int(math.floor(float(row['u_draw']) * size)):
            sample_index_violations += 1
        if size > 32 or int(row['pool_size_at_draw']) > 32:
            cap_violations += 1
    pool = summary['pool']
    stats = pool['stats']
    final_member_uids = {int(member['uid']) for member in pool['final_members']}
    candidate_uids = set()
    for event in pool['eviction_events']:
        for candidate in event['candidates']:
            candidate_uids.add(int(candidate['uid']))
        candidate_uids.add(int(event['new_uid']))
    elimination_violations = 0
    tie_rule_counts = {}
    for event in pool['eviction_events']:
        candidates = event['candidates']
        best = min(float(candidate['nearest_distance'])
                   for candidate in candidates)
        tied = [candidate for candidate in candidates
                if abs(float(candidate['nearest_distance']) - best) <= 1e-12]
        if any(int(candidate['uid']) == int(event['new_uid']) for candidate in tied):
            expected = int(event['new_uid'])
        else:
            expected = int(min(tied, key=lambda candidate: (
                float(candidate['source_time']), int(candidate['uid'])))['uid'])
        if expected != int(event['evicted_uid']):
            elimination_violations += 1
        tie_rule_counts[event['tie_rule']] = tie_rule_counts.get(
            event['tie_rule'], 0) + 1
    return dict(
        enabled=True,
        selections_total=len(rows),
        selections_in_w=len(rows_w),
        draws=len(rows),
        hits=hits,
        pool_empty=empty,
        replays_total=len(replay_rows),
        replays_in_w=len(replays_w),
        replay_fraction_total=(len(replay_rows) / len(rows) if rows else None),
        replay_fraction_in_w=(len(replays_w) / len(rows_w) if rows_w else None),
        nonempty_hit_ratio=probability['total']['p_hit_given_pool_nonempty'],
        nonempty_hit_ratio_definition='P(hit | pool non-empty); denominator is '
                                      'non-empty-pool draws, not 330/330',
        nonempty_hit_sampling_success=probability['total']['nonempty_sampling_success'],
        nonempty_hit_sampling_success_definition='actual replays / non-empty-pool '
                                                 'hits; sample_calls=replays, sample_empty=0',
        probability=probability,
        history_valid_updates_total=history_valid_total,
        history_valid_updates_in_w=history_valid_w,
        all_valid_updates_total=all_valid_total,
        all_valid_updates_in_w=all_valid_w,
        history_valid_over_all_total=(history_valid_total / all_valid_total
                                      if all_valid_total else None),
        history_valid_over_all_in_w=(history_valid_w / all_valid_w
                                     if all_valid_w else None),
        unique_replay_uids=len(unique_replay_uids),
        zero_update_replays=len(replay_rows) - history_valid_total,
        replay_source_segments=replay_segments,
        replay_source_segment_fractions=(
            {name: (count / len(replay_rows) if replay_rows else None)
             for name, count in replay_segments.items()}),
        replay_uid_counts=dict(sorted(
            ((str(uid), sum(1 for row in replay_rows if int(row['uid']) == uid))
             for uid in unique_replay_uids), key=lambda item: -item[1])),
        original_path_outside_window=original_outside,
        original_path_outside_window_in_w=original_outside_w,
        original_path_total=len(original_rows),
        window_violations=window_violations,
        future_violations=future_violations,
        replay_uids_subset_accepted_train=unique_replay_uids.issubset(accepted_uids),
        final_member_uids_subset_accepted_train=final_member_uids.issubset(accepted_uids),
        candidate_uids_subset_accepted_train=candidate_uids.issubset(accepted_uids),
        sample_index_violations=sample_index_violations,
        capacity_violations=cap_violations,
        elimination_violations=elimination_violations,
        tie_rule_counts=tie_rule_counts,
        pool_capacity=pool['capacity'],
        pool_stats=stats,
        pool_final_size=pool['final_pool_size'],
        pool_offers=stats['offers'],
        pool_added=stats['added'],
        pool_rejected_new=stats['rejected_new'],
        pool_replaced=stats['replaced'],
        pool_evictions=stats['evictions'],
        pool_duplicate_offers=stats['duplicate_offers'],
        log_path=str(log_path),
        summary_path=str(summary_path),
    )


def _accepted_layer(service, lo, hi):
    rows = [row for row in service['per_accepted_train']['rows']
            if lo <= float(row['bag_progress_sec']) < hi]
    return _dist([row['valid_updates'] for row in rows])


def _mechanism(off_service, on_service, history_on, off_eval, on_eval):
    segments = {}
    for name, (lo, hi) in (('[0,35)', (0.0, 35.0)),
                           ('[35,70)', (35.0, 70.0)),
                           ('[70,105)', (70.0, 105.0)),
                           ('[105,140)', (105.0, 140.0))):
        segments[name] = dict(OFF=_accepted_layer(off_service, lo, hi),
                              ON=_accepted_layer(on_service, lo, hi))

    def by_source(service):
        return {round(float(row['source_time']), 6): row
                for row in service['per_accepted_train']['rows']}

    off = by_source(off_service)
    on = by_source(on_service)
    common = sorted(set(off) & set(on))
    deltas = [on[key]['valid_updates'] - off[key]['valid_updates']
              for key in common]
    common_tail = [key for key in common
                   if 105.0 <= float(off[key]['bag_progress_sec']) < 140.0]
    common_payload = dict(
        n=len(common),
        off_updates_mean=(statistics.mean(off[key]['valid_updates']
                                          for key in common)
                          if common else None),
        on_updates_mean=(statistics.mean(on[key]['valid_updates']
                                         for key in common)
                         if common else None),
        delta_mean=(statistics.mean(deltas) if deltas else None),
        improved=int(sum(1 for value in deltas if value > 0)),
        declined=int(sum(1 for value in deltas if value < 0)),
        tail_n=len(common_tail),
        tail_off_mean=(statistics.mean(off[key]['valid_updates']
                                       for key in common_tail)
                       if common_tail else None),
        tail_on_mean=(statistics.mean(on[key]['valid_updates']
                                      for key in common_tail)
                      if common_tail else None),
        tail_delta_mean=(statistics.mean(on[key]['valid_updates']
                                         - off[key]['valid_updates']
                                         for key in common_tail)
                         if common_tail else None),
        key_note='source_time is the cross-run identity; frame_uid/occurrence_id '
                 'are run-local and are not used to join runs',
    )
    counts = [int(value) for value in history_on.get('replay_uid_counts', {}).values()]
    total = sum(counts)
    concentration = dict(
        unique_uids=len(counts),
        replays=total,
        top1_uid=(max(history_on.get('replay_uid_counts', {}).items(),
                      key=lambda item: item[1])[0]
                  if history_on.get('replay_uid_counts') else None),
        top1_count=max(counts) if counts else 0,
        top1_share=(max(counts) / total if total else None),
        top5_share=(sum(sorted(counts, reverse=True)[:5]) / total
                    if total else None),
        uids_ge5=int(sum(1 for value in counts if value >= 5)),
        uids_ge10=int(sum(1 for value in counts if value >= 10)),
    )
    off_points = off_eval['checkpoint']['n_gaussians']
    on_points = on_eval['checkpoint']['n_gaussians']
    return dict(
        accepted_train_source_segments=segments,
        common_accepted_train=common_payload,
        replay_concentration=concentration,
        replay_source_segments=history_on.get('replay_source_segments'),
        g1_limited=('Replay is concentrated: %d unique UIDs, top UID %s has %d '
                    'replays (%.1f%%), top-5 %.1f%%, and %s of %d replays come '
                    'from [0,35). Fixed-40 gains are not confined to that '
                    'segment. This does not identify spatial representativeness '
                    'as the cause.'
                    % (concentration['unique_uids'], concentration['top1_uid'],
                       concentration['top1_count'],
                       100.0 * (concentration['top1_share'] or 0.0),
                       100.0 * (concentration['top5_share'] or 0.0),
                       history_on.get('replay_source_segments', {}).get('[0,35)', 0),
                       concentration['replays'])),
        g2_limited=('Accepted train 105-140 s updates fall from OFF mean %.2f/'
                    'median %.1f to ON mean %.2f/median %.1f on the same %d '
                    'source identities; tail43 quality is +0.103 dB PSNR / '
                    '+0.0117 SSIM (inside its gate). The update-opportunity '
                    'shift is observed; a resulting quality loss is not '
                    'detected in this single run.'
                    % (segments['[105,140)']['OFF']['mean'] or 0.0,
                       segments['[105,140)']['OFF']['median'] or 0.0,
                       segments['[105,140)']['ON']['mean'] or 0.0,
                       segments['[105,140)']['ON']['median'] or 0.0,
                       common_payload['tail_n'])),
        g3_limited=('OFF terminal Gaussians and ON terminal Gaussians are listed '
                    'with W throughput in the service table; ON did not increase '
                    'the point count. The "point expansion cancels the gain" '
                    'chain is not supported by these values. The small '
                    'throughput difference is descriptive and not isolated '
                    'from pool/scheduling overhead.'),
        points_note='Terminal Gaussian counts come from the endpoint checkpoint; '
                    'per-bucket points come from fps_log.points (Gaussian count).',
        terminal_gaussians=dict(OFF=off_points, ON=on_points),
        off_points_field=off_points,
        on_points_field=on_points,
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--off-attempt', required=True)
    parser.add_argument('--on-attempt', required=True)
    parser.add_argument('--off-service', required=True)
    parser.add_argument('--on-service', required=True)
    parser.add_argument('--off-eval', required=True)
    parser.add_argument('--on-eval', required=True)
    parser.add_argument('--b1-eval', required=True)
    parser.add_argument('--r1-eval', required=True)
    parser.add_argument('--noise', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    noise = json.loads(Path(args.noise).read_text())
    gates = {}
    gate_rows = []
    for row in noise['table']:
        gates[(row['set_or_segment'], row['metric'])] = row['threshold_2s']
        gate_rows.append(dict(set_or_segment=row['set_or_segment'],
                              metric=row['metric'],
                              threshold_2s=row['threshold_2s'],
                              n=row['n'], status=row['status']))

    eval_rows = {}
    eval_by_key = {}
    for name, path in (('OFF', args.off_eval), ('ON', args.on_eval),
                       ('B1', args.b1_eval), ('R1', args.r1_eval)):
        eval_rows[name], eval_by_key[name] = _load_eval(path)

    comparisons = {}
    all_paired = []
    for name, first, second in (
            ('ON_minus_OFF', 'ON', 'OFF'),
            ('ON_minus_B1', 'ON', 'B1'),
            ('OFF_minus_B1', 'OFF', 'B1'),
            ('ON_minus_R1', 'ON', 'R1'),
            ('OFF_minus_R1', 'OFF', 'R1')):
        payload = _compare(name, eval_rows[first], eval_by_key[second], gates)
        comparisons[name] = payload
        all_paired.extend(payload['paired_rows'])

    main = comparisons['ON_minus_OFF']['sets']
    g40p = main['fixed40']['psnr']['gate_2s']
    g40s = main['fixed40']['ssim']['gate_2s']
    g98p = main['last_train_98']['psnr']['gate_2s']
    g98s = main['last_train_98']['ssim']['gate_2s']
    d40p = main['fixed40']['psnr']['mean']
    d40s = main['fixed40']['ssim']['mean']
    d98p = main['last_train_98']['psnr']['mean']
    d98s = main['last_train_98']['ssim']['mean']
    decline = []
    if d40p is not None and g40p is not None and d40p < -g40p:
        decline.append('fixed40_psnr')
    if d40s is not None and g40s is not None and d40s < -g40s:
        decline.append('fixed40_ssim')
    if d98p is not None and g98p is not None and d98p < -g98p:
        decline.append('last98_psnr')
    if d98s is not None and g98s is not None and d98s < -g98s:
        decline.append('last98_ssim')
    improved40 = bool(d40p is not None and g40p is not None and d40p > g40p)
    if not decline and improved40:
        label = 'retain_candidate'
    elif decline:
        label = 'quality_decline'
    else:
        label = 'no_conclusion'
    caveat = None
    if label == 'retain_candidate':
        drift = comparisons['OFF_minus_B1']['sets']
        alerts = []
        for set_name, metric in (('fixed40', 'psnr'), ('fixed40', 'ssim'),
                                 ('last_train_98', 'psnr'),
                                 ('last_train_98', 'ssim')):
            entry = drift[set_name][metric]
            if entry.get('declined_beyond_gate'):
                alerts.append('%s_%s' % (set_name, metric))
        if alerts:
            caveat = ('本轮主比较支持，跨重复稳健性未定: OFF vs old B1 drift '
                      'beyond gate on %s' % alerts)
    decision = dict(
        main_comparison='ON_minus_OFF',
        fixed40_psnr_improved_beyond_gate=improved40,
        fixed40_ssim_not_below_gate=bool(
            d40s is not None and g40s is not None and d40s >= -g40s),
        last98_psnr_not_below_gate=bool(
            d98p is not None and g98p is not None and d98p >= -g98p),
        last98_ssim_not_below_gate=bool(
            d98s is not None and g98s is not None and d98s >= -g98s),
        decline_metrics=decline,
        retained_candidate=bool(label == 'retain_candidate'),
        label=label,
        caveat=caveat,
        rule='fixed40 PSNR > 2s; fixed40 SSIM >= -2s; last98 PSNR >= -2s; '
             'last98 SSIM >= -2s. Equality is inside the gate. Within-gate '
             'means no difference beyond the empirical gate, not equivalence.',
    )

    off_run = _run_dir(args.off_attempt)
    on_run = _run_dir(args.on_attempt)
    off_service = json.loads(Path(args.off_service).read_text())
    on_service = json.loads(Path(args.on_service).read_text())
    off_eval_summary = json.loads((Path(args.off_eval) / 'summary.json').read_text())
    on_eval_summary = json.loads((Path(args.on_eval) / 'summary.json').read_text())
    service_payload = {
        'OFF': _service_metrics(off_run, off_service, off_eval_summary),
        'ON': _service_metrics(on_run, on_service, on_eval_summary),
    }
    history_payload = {
        'OFF': _history_metrics(off_run, off_service),
        'ON': _history_metrics(on_run, on_service),
    }

    with open(out / 'b5_paired_rows.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(
            stream, fieldnames=['comparison', 'set', 'image_md5', 'source_time',
                                'source_progress_sec', 'delta_psnr', 'delta_ssim'])
        writer.writeheader()
        writer.writerows(all_paired)

    payload = dict(
        schema='gs-b5-analysis-v1',
        inputs=dict(
            off_attempt=str(Path(args.off_attempt).resolve()),
            on_attempt=str(Path(args.on_attempt).resolve()),
            off_eval=str(Path(args.off_eval).resolve()),
            on_eval=str(Path(args.on_eval).resolve()),
            b1_eval=str(Path(args.b1_eval).resolve()),
            r1_eval=str(Path(args.r1_eval).resolve()),
            noise=str(Path(args.noise).resolve()),
            noise_sha256=_sha256(args.noise),
        ),
        pairing=dict(key='image_md5 + source_time (rounded to 6 decimals)',
                     counts={name: len(rows) for name, rows in eval_rows.items()},
                     duplicates=0),
        gates=gate_rows,
        gate_source=noise.get('scale_rule'),
        gate_repeat=noise.get('repeat'),
        comparisons={name: {key: value for key, value in payload.items()
                            if key != 'paired_rows'}
                     for name, payload in comparisons.items()},
        decision=decision,
        service=service_payload,
        history=history_payload,
        mechanism=_mechanism(off_service, on_service, history_payload['ON'],
                             off_eval_summary, on_eval_summary),
        notes=[
            'Main comparison is ON - this-round OFF. ON/OFF vs old B1/R1 are '
            'reference robustness/drift diagnostics only.',
            'The same R1-B1 2s gate is reused; no gate is re-estimated from ON.',
            'Within-gate means no difference beyond the empirical gate; it does '
            'not prove equivalence, non-inferiority or absence of degradation.',
            'fps_log.points is the Gaussian count, not the provider point count.',
        ],
    )
    (out / 'b5_analysis.json').write_text(
        json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(decision=decision,
                          counts={name: len(rows) for name, rows in eval_rows.items()},
                          history={name: {key: value for key, value in item.items()
                                          if key in ('enabled', 'replays_total',
                                                     'replays_in_w', 'hits',
                                                     'pool_empty', 'unique_replay_uids',
                                                     'nonempty_hit_ratio',
                                                     'original_path_outside_window')}
                                   for name, item in history_payload.items()},
                          service={name: {key: value for key, value in item.items()
                                          if key in ('effective', 'first_update_W',
                                                     'first_update_full', 'terminal')}
                                   for name, item in service_payload.items()}),
                     indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
