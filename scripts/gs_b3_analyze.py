#!/usr/bin/env python3
"""GS-B3 analysis: online R4 extraction, paired endpoint metrics, R2 curves.

Only existing artifacts are read; no forward/GPU work.
"""
import argparse
import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_service_runtime as svc  # noqa: E402


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _pct(values, p):
    vals = sorted(values)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def _dist(values):
    vals = [float(v) for v in values]
    if not vals:
        return dict(n=0)
    return dict(n=len(vals), min=min(vals), p10=_pct(vals, 0.10),
                median=statistics.median(vals), mean=statistics.mean(vals),
                max=max(vals))


def analyze_online(args):
    attempt = Path(args.attempt)
    run_dir = attempt / args.run_id
    events = [json.loads(line) for line in open(run_dir / 'r4/events.jsonl')]
    by_stage = defaultdict(list)
    for event in events:
        by_stage[event.get('stage')].append(event)

    accept_train = by_stage.get('accept_train', [])
    accept_test = by_stage.get('accept_test', [])
    selects = by_stage.get('selected', [])
    completions = [e for e in by_stage.get('optimizer_completed', [])
                   if e.get('completion_evidence') and e.get('finite_loss')
                   and e.get('effective_gradient')]
    unique_tokens = {e.get('step_token') for e in completions if e.get('step_token')}

    # Frozen B1/S4 service window: ready + 5 s warm-up to
    # min(common deadline, run_end, measurement_stop).  This is the only
    # denominator used for the W iter/s in the main table.
    gate = svc._service_gate_95(events)
    w_t0, w_t1 = gate.get('start_ns'), gate.get('finish_ns')
    w_sec = ((w_t1 - w_t0) / 1e9 if w_t0 is not None and w_t1 is not None else None)
    w_valid = 0
    w_seen = set()
    if w_sec:
        for e in completions:
            token = e.get('step_token')
            if token in w_seen:
                continue
            if w_t0 <= int(e['monotonic_ns']) < w_t1:
                w_seen.add(token)
                w_valid += 1

    occ_uid = {e.get('occurrence_id'): int(e.get('frame_uid'))
               for e in accept_train + accept_test if e.get('occurrence_id')}
    attempts = Counter()
    updates = Counter()
    unknown_sel = 0
    for e in selects:
        uid = occ_uid.get(e.get('occurrence_id'))
        if uid is None:
            unknown_sel += 1
        else:
            attempts[uid] += 1
    for e in completions:
        participants = e.get('participant_occurrence_ids') or [e.get('occurrence_id')]
        for occ in participants:
            uid = occ_uid.get(occ)
            if uid is None:
                continue
            updates[uid] += 1

    train_uids = sorted(int(e.get('frame_uid')) for e in accept_train)
    per_frame = [dict(uid=uid, attempts=int(attempts[uid]),
                      effective_updates=int(updates[uid]))
                 for uid in train_uids]

    ready_events = by_stage.get('ready') or [{}]
    stop_events = by_stage.get('measurement_stop') or by_stage.get('run_end') or [{}]
    ready = ready_events[0].get('monotonic_ns')
    stop = stop_events[-1].get('monotonic_ns')
    service_sec = ((stop - ready) / 1e9 if ready and stop else None)

    resources = by_stage.get('resources', [])
    gs = [int(e.get('n_gaussians')) for e in resources if e.get('n_gaussians') is not None]
    reject = Counter(e.get('reason') for e in by_stage.get('policy_reject', []))
    rate_cause = Counter(e.get('rate_limit_cause')
                         for e in by_stage.get('policy_reject', [])
                         if e.get('reason') == 'rate_limit')
    tags = Counter(e.get('budget_tag', '') for e in selects)

    payload = dict(
        schema='gs-b3-online-v1', attempt=str(attempt), run_id=args.run_id,
        accept_train=len(accept_train), accept_test=len(accept_test),
        policy_reject=dict(reject), rate_limit_cause=dict(rate_cause),
        selected=len(selects), selection_tags=dict(tags),
        unknown_selection_occurrences=unknown_sel,
        optimizer_completed_effective=len(completions),
        unique_step_tokens=len(unique_tokens),
        w_service=dict(
            t0_monotonic_ns=w_t0, t1_monotonic_ns=w_t1,
            window_sec=w_sec,
            numerator_unique_valid_completions_in_w=w_valid,
            iter_per_sec=(w_valid / w_sec if w_sec else None),
            t1_definition='min(common deadline, run_end, measurement_stop)',
            warmup_sec=svc.SERVICE_WARMUP_SEC,
            shortfall_sec=((gate.get('target_end_ns') - w_t1) / 1e9
                           if gate.get('target_end_ns') is not None
                           and w_t1 is not None else None),
            window_complete=bool(gate.get('window_complete')),
            definition='ready+5 s <= completion < t1; unique step_token; '
                       'cuda_event_synchronize; finite_loss; effective_gradient'),
        full_run=dict(
            window_sec=service_sec,
            numerator_unique_valid_completions=len(unique_tokens),
            iter_per_sec=(None if not service_sec
                          else len(unique_tokens) / service_sec),
            t0_definition='ready', t1_definition='measurement_stop/run_end',
            note='descriptive full-run denominator; not the frozen B1/S4 W'),
        service_window_sec=service_sec,
        effective_iter_per_sec=(None if not service_sec else len(unique_tokens) / service_sec),
        per_frame_updates=_dist([r['effective_updates'] for r in per_frame]),
        per_frame_attempts=_dist([r['attempts'] for r in per_frame]),
        frames_ge_20=sum(1 for r in per_frame if r['effective_updates'] >= 20),
        frames_with_zero_updates=sum(1 for r in per_frame if r['effective_updates'] == 0),
        per_frame=per_frame,
        n_gaussians_last=(gs[-1] if gs else None),
        n_gaussians_max=(max(gs) if gs else None),
    )
    log_path = run_dir / 'history_replay_log.csv'
    if log_path.is_file():
        rows = list(csv.DictReader(open(log_path)))
        in_window = sum(1 for r in rows if r['in_provider_window'].strip().lower() == 'true')
        payload['history_replay'] = dict(
            selections=len(rows),
            history_tag=sum(1 for r in rows if r['budget_tag'] == 'history'),
            history_fraction=(sum(1 for r in rows if r['budget_tag'] == 'history')
                              / len(rows) if rows else None),
            actual_in_window=in_window,
            actual_outside_window=len(rows) - in_window,
            actual_outside_fraction=((len(rows) - in_window) / len(rows)
                                     if rows else None),
            pool_sizes=_dist([int(r['pool_size']) for r in rows
                              if r['pool_size'] not in ('', 'None')]),
            window_sizes=_dist([int(r['window_size']) for r in rows
                                if r['window_size'] not in ('', 'None')]),
        )
    summary_path = run_dir / 'history_replay_summary.json'
    if summary_path.is_file():
        payload['history_replay_summary'] = json.loads(summary_path.read_text())
    _write(args.out, payload)
    print(json.dumps({k: payload[k] for k in (
        'accept_train', 'accept_test', 'selection_tags', 'per_frame_updates',
        'frames_ge_20', 'effective_iter_per_sec', 'n_gaussians_last')},
        indent=2, sort_keys=True))
    return payload


SEGMENTS = (('0_35', 0.0, 35.0), ('35_70', 35.0, 70.0),
            ('70_105', 70.0, 105.0), ('105_140', 105.0, 140.0))


def _seg(progress):
    for name, lo, hi in SEGMENTS:
        if lo <= progress < hi:
            return name
    return 'outside'


def _pair_rows(cand, ref):
    ref_by = {(r['image_md5'], float(r['source_time'])): r for r in ref}
    pairs = []
    missing = []
    for row in cand:
        key = (row['image_md5'], float(row['source_time']))
        base = ref_by.get(key)
        if base is None:
            missing.append(key)
            continue
        pairs.append(dict(
            split=row['split'], image_md5=row['image_md5'],
            source_progress_sec=float(row['source_progress_sec']),
            psnr_cand=float(row['psnr']), ssim_cand=float(row['ssim']),
            psnr_ref=float(base['psnr']), ssim_ref=float(base['ssim'])))
    return pairs, missing


def _set_summary(pairs):
    if not pairs:
        return dict(n=0)
    d_psnr = [p['psnr_cand'] - p['psnr_ref'] for p in pairs]
    d_ssim = [p['ssim_cand'] - p['ssim_ref'] for p in pairs]
    return dict(
        n=len(pairs),
        cand_psnr_mean=statistics.mean(p['psnr_cand'] for p in pairs),
        ref_psnr_mean=statistics.mean(p['psnr_ref'] for p in pairs),
        cand_ssim_mean=statistics.mean(p['ssim_cand'] for p in pairs),
        ref_ssim_mean=statistics.mean(p['ssim_ref'] for p in pairs),
        mean_delta_psnr=statistics.mean(d_psnr),
        mean_abs_delta_psnr=statistics.mean(abs(v) for v in d_psnr),
        max_abs_delta_psnr=max(abs(v) for v in d_psnr),
        mean_delta_ssim=statistics.mean(d_ssim),
        mean_abs_delta_ssim=statistics.mean(abs(v) for v in d_ssim),
        max_abs_delta_ssim=max(abs(v) for v in d_ssim),
        improved_psnr=sum(1 for v in d_psnr if v > 1e-6),
        declined_psnr=sum(1 for v in d_psnr if v < -1e-6),
        equal_psnr=sum(1 for v in d_psnr if abs(v) <= 1e-6),
    )


def _classify(summary, noise):
    out = {}
    for metric in ('psnr', 'ssim'):
        n = noise.get('mean_abs_delta_' + metric)
        d = summary.get('mean_delta_' + metric)
        if n is None or d is None:
            out[metric] = None
            continue
        threshold = 2.0 * n
        if abs(d) < threshold:
            verdict = 'no_conclusion'
        elif d > 0:
            verdict = 'above_noise_improved'
        else:
            verdict = 'above_noise_declined'
        out[metric] = dict(mean_delta=d, noise_n=n, threshold_2n=threshold,
                           verdict=verdict,
                           near_zero_noise=bool(n <= 1e-12))
    return out


def analyze_pair(args):
    cand = list(csv.DictReader(open(args.candidate_per_image)))
    ref = list(csv.DictReader(open(args.reference_per_image)))
    pairs, missing = _pair_rows(cand, ref)
    groups = {
        'fixed40': [p for p in pairs if p['split'] == 'fixed40'],
        'fixed40_first_segment': [p for p in pairs if p['split'] == 'fixed40'
                                  and p['source_progress_sec'] < 35.0],
        'last_train_98': [p for p in pairs if p['split'] == 'last_train'],
        'tail43_125_140': [p for p in pairs if p['split'] == 'last_train'
                           and 125.0 <= p['source_progress_sec'] < 140.0],
    }
    for name, lo, hi in SEGMENTS:
        groups['fixed40_' + name] = [
            p for p in pairs if p['split'] == 'fixed40'
            and lo <= p['source_progress_sec'] < hi]
        groups['last_train_' + name] = [
            p for p in pairs if p['split'] == 'last_train'
            and lo <= p['source_progress_sec'] < hi]
    noise = json.loads(Path(args.noise).read_text()) if args.noise else None
    out_groups = {}
    for name, rows in groups.items():
        summary = _set_summary(rows)
        if noise and name in noise.get('groups', {}):
            summary['classification'] = _classify(
                summary, noise['groups'][name])
        out_groups[name] = summary
    payload = dict(
        schema='gs-b3-pair-v1', candidate=str(args.candidate_per_image),
        reference=str(args.reference_per_image),
        paired=len(pairs), missing=len(missing),
        missing_examples=[list(m) for m in missing[:5]],
        groups=out_groups,
        noise_reference=(str(args.noise) if args.noise else None))
    _write(args.out, payload)
    print(json.dumps({k: (v.get('n'), v.get('mean_delta_psnr'),
                          v.get('mean_abs_delta_psnr'),
                          v.get('classification'))
                      for k, v in out_groups.items()}, indent=2, sort_keys=True))
    return payload


def analyze_r2(args):
    run = Path(args.run_dir)
    manifest = json.loads(Path(args.camera_manifest).read_text())
    progress = {int(e['uid']): float(e['source_progress_sec'])
                for e in manifest['train']}
    rows = list(csv.DictReader(open(run / 'train_log_B3_R2.csv')))
    attempts = Counter(int(r['train_index']) for r in rows)
    updates = Counter(int(r['train_index']) for r in rows
                      if str(r.get('gaussian_updated', '')).strip().lower() == 'true')
    per_index = {}
    for position, entry in enumerate(manifest['train']):
        per_index[position] = dict(
            uid=int(entry['uid']), source_progress_sec=float(entry['source_progress_sec']),
            attempts=int(attempts[position]), updates=int(updates[position]))
    attempts_dist = _dist([v['attempts'] for v in per_index.values()])
    updates_dist = _dist([v['updates'] for v in per_index.values()])
    never = sum(1 for v in per_index.values() if v['attempts'] == 0)
    zero_update = sum(1 for v in per_index.values() if v['updates'] == 0)
    for name, lo, hi in SEGMENTS:
        members = [v for v in per_index.values() if lo <= v['source_progress_sec'] < hi]
        for v in members:
            v['segment'] = name
    segment_attempts = {}
    for name, lo, hi in SEGMENTS:
        members = [v for v in per_index.values() if lo <= v['source_progress_sec'] < hi]
        segment_attempts[name] = dict(
            frames=len(members), attempts=sum(v['attempts'] for v in members),
            updates=sum(v['updates'] for v in members),
            mean_attempts_per_frame=(statistics.mean(v['attempts'] for v in members)
                                     if members else None),
            mean_updates_per_frame=(statistics.mean(v['updates'] for v in members)
                                    if members else None))

    eval_files = sorted(run.glob('eval_B3_R2_step*.csv'))
    curves = []
    per_frame_psnr = defaultdict(dict)
    for path in eval_files:
        step = int(path.stem.split('step')[-1])
        eval_rows = list(csv.DictReader(open(path)))
        train_rows = [r for r in eval_rows if r['split'] == 'train']
        eval_only = [r for r in eval_rows if r['split'] == 'eval']
        curve = dict(step=step, train_psnr_mean=statistics.mean(
            float(r['psnr_raw']) for r in train_rows),
            eval_psnr_mean=statistics.mean(float(r['psnr_raw']) for r in eval_only),
            train_ssim_mean=statistics.mean(
                float(r['ssim_raw']) for r in train_rows),
            eval_ssim_mean=statistics.mean(float(r['ssim_raw']) for r in eval_only),
            segments={})
        for name, lo, hi in SEGMENTS:
            members = [r for r in train_rows
                       if lo <= progress.get(int(r['uid']), -1.0) < hi]
            curve['segments'][name] = dict(
                n=len(members),
                psnr_mean=(statistics.mean(float(r['psnr_raw']) for r in members)
                           if members else None),
                ssim_mean=(statistics.mean(float(r['ssim_raw']) for r in members)
                           if members else None))
        for r in train_rows:
            per_frame_psnr[int(r['uid'])][step] = float(r['psnr_raw'])
        curves.append(curve)

    a_dir = Path(args.a_prime_dir)
    a_curves = []
    for path in sorted(a_dir.glob('eval_A_prime_step*.csv')):
        step = int(path.stem.split('step')[-1])
        a_rows = list(csv.DictReader(open(path)))
        a_curves.append(dict(
            step=step,
            train_psnr_mean=statistics.mean(
                float(r['psnr_raw']) for r in a_rows if r['split'] == 'train'),
            eval_psnr_mean=statistics.mean(
                float(r['psnr_raw']) for r in a_rows if r['split'] == 'eval')))

    steps = sorted({s for traj in per_frame_psnr.values() for s in traj})
    forget = []
    for uid, traj in per_frame_psnr.items():
        if len(traj) < 2:
            continue
        peak_step = max(traj, key=traj.get)
        final = traj[max(traj)]
        forget.append(dict(uid=uid, segment=_seg(progress.get(uid, -1.0)),
                           peak_step=peak_step, peak_psnr=traj[peak_step],
                           final_step=max(traj), final_psnr=final,
                           drop_from_peak=traj[peak_step] - final))
    forget_by_segment = {}
    for name, lo, hi in SEGMENTS:
        members = [f for f in forget if f['segment'] == name]
        forget_by_segment[name] = dict(
            frames=len(members),
            peak_before_final=sum(1 for f in members if f['peak_step'] < f['final_step']),
            drop_gt_0p5db=sum(1 for f in members if f['drop_from_peak'] > 0.5),
            median_drop_from_peak=(statistics.median(f['drop_from_peak'] for f in members)
                                   if members else None))

    final = curves[-1] if curves else {}
    a_final = a_curves[-1] if a_curves else {}
    payload = dict(
        schema='gs-b3-r2-analysis-v1', run_dir=str(run),
        steps_completed=len(rows), attempts_distribution=attempts_dist,
        updates_distribution=updates_dist,
        never_sampled_frames=never, zero_update_frames=zero_update,
        segment_attempts=segment_attempts,
        curves=curves, a_prime_curves=a_curves,
        final_delta_vs_a_prime=dict(
            train_psnr_mean=(final.get('train_psnr_mean')
                             - a_final.get('train_psnr_mean')
                             if final and a_final else None),
            eval_psnr_mean=(final.get('eval_psnr_mean')
                            - a_final.get('eval_psnr_mean')
                            if final and a_final else None)),
        per_frame_forgetting=forget_by_segment,
        forgetting_frames=forget,
    )
    _write(args.out, payload)
    print(json.dumps(dict(attempts=attempts_dist, never=never,
                          final_delta=payload['final_delta_vs_a_prime'],
                          forgetting=forget_by_segment), indent=2, sort_keys=True))
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    p1 = sub.add_parser('online')
    p1.add_argument('--attempt', required=True)
    p1.add_argument('--run-id', required=True)
    p1.add_argument('--out', required=True)
    p2 = sub.add_parser('pair')
    p2.add_argument('--candidate-per-image', required=True)
    p2.add_argument('--reference-per-image', required=True)
    p2.add_argument('--noise', default=None)
    p2.add_argument('--out', required=True)
    p3 = sub.add_parser('r2')
    p3.add_argument('--run-dir', required=True)
    p3.add_argument('--out', required=True)
    p3.add_argument('--camera-manifest', default=str(
        ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json'))
    p3.add_argument('--a-prime-dir', default=str(
        ROOT / 'output/s6/gs_budget_b2/a_prime/run'))
    args = parser.parse_args(argv)
    if args.command == 'online':
        analyze_online(args)
    elif args.command == 'pair':
        analyze_pair(args)
    else:
        analyze_r2(args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
