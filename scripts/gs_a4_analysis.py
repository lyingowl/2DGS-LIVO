#!/usr/bin/env python3
"""GS-A4 consumption/lag/snapshot/quality analysis (CPU only).

M0 has no A4 ledger by construction; its per-cloud timing is rebuilt from the
R4 flow events (cloud_received / enqueued / dequeued / cloud_outcome), which
use the same monotonic clock.  Q0/F0 use the per-cloud A4 ledger that is the
authoritative record of arrival, batch, sample, filter and commit.
"""
import argparse
import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
A4 = ROOT / 'output/stage_sota/gs_a4'
ARMS = ('M0', 'Q0', 'F0')
RUN_IDS = {'M0': 'a4_m0', 'Q0': 'a4_q0', 'F0': 'a4_f0'}
COMMITTED_REASONS = ('extended', 'pending_aggregate', 'bootstrap')


def _attempt(arm):
    hits = sorted((A4 / ('runs/%s/attempts' % arm)).glob('*'))
    if not hits:
        raise SystemExit('missing attempt for %s' % arm)
    return hits[-1]


def _read_jsonl(path):
    out = []
    if not Path(path).is_file():
        return out
    with open(path) as fh:
        for line in fh:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


def _pct(values, p):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def _stats(values):
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return dict(n=0)
    return dict(n=len(vals), mean=statistics.mean(vals),
                p50=_pct(vals, 0.5), p95=_pct(vals, 0.95),
                max=max(vals))


def _m0_cloud_events(attempt):
    run = attempt / RUN_IDS['M0']
    rows = _read_jsonl(run / 'r4/events.jsonl')
    per = defaultdict(dict)
    for row in rows:
        occ = row.get('occurrence_id') or ''
        if ':cloud:' not in occ:
            continue
        stage = row.get('stage')
        if stage == 'cloud_received':
            per[occ]['source_ts'] = row.get('source_time')
            per[occ]['arrival_ns'] = int(row.get('monotonic_ns') or 0)
        elif stage == 'enqueued':
            per[occ]['enqueued_ns'] = int(row.get('monotonic_ns') or 0)
        elif stage == 'dequeued':
            per[occ]['dequeued_ns'] = int(row.get('monotonic_ns') or 0)
        elif stage == 'cloud_sampled':
            per[occ]['points_in'] = row.get('input_points')
            per[occ]['points_sampled'] = row.get('sampled_points')
        elif stage == 'cloud_outcome':
            per[occ].setdefault('outcomes', []).append(
                dict(reason=row.get('reason'),
                     ns=int(row.get('monotonic_ns') or 0)))
            if row.get('added_points') is not None:
                per[occ]['points_committed'] = row.get('added_points')
        elif stage == 'drop_full':
            per[occ]['dropped'] = True
    clouds = []
    for occ, rec in per.items():
        outcome = None
        for cand in rec.get('outcomes') or []:
            if outcome is None or cand['ns'] > outcome['ns']:
                outcome = cand
        clouds.append(dict(
            occurrence=occ, source_ts=rec.get('source_ts'),
            points_in=rec.get('points_in'),
            points_sampled=rec.get('points_sampled'),
            points_committed=rec.get('points_committed'),
            arrival_ns=rec.get('arrival_ns'), enqueued_ns=rec.get('enqueued_ns'),
            dequeued_ns=rec.get('dequeued_ns'), dropped=bool(rec.get('dropped')),
            reason=(outcome or {}).get('reason'),
            commit_ns=(outcome or {}).get('ns'),
            committed=bool(outcome and (outcome.get('reason') in COMMITTED_REASONS
                                        or str(outcome.get('reason', '')).startswith('batch_')))))
    return clouds, rows


def _ledger_clouds(attempt, arm):
    path = attempt / RUN_IDS[arm] / 'model/gs_a4_clouds.csv'
    clouds = []
    if not path.is_file():
        return clouds
    with open(path) as fh:
        for row in csv.DictReader(fh):
            def num(k, cast=float):
                v = row.get(k)
                return None if v in (None, '') else cast(float(v))
            clouds.append(dict(
                occurrence=row.get('occurrence_id'), source_ts=num('source_ts'),
                arrival_ns=num('arrival_mono_ns', int),
                dequeued_ns=num('dequeued_mono_ns', int),
                commit_ns=num('commit_wall_mono_ns', int),
                batch_id=int(row['batch_id']) if row.get('batch_id') else None,
                batch_size=int(float(row['batch_size'])) if row.get('batch_size') else None,
                backlog_before=num('backlog_before', int),
                backlog_after=num('backlog_after', int),
                points_in=num('points_in', int),
                points_sampled=num('points_after_sampling', int),
                points_filtered=num('points_after_filter', int),
                points_rejected=num('points_rejected', int),
                snapshot_status=row.get('snapshot_status') or '',
                snapshot_dt=(None if row.get('snapshot_dt') in (None, '')
                             else float(row['snapshot_dt'])),
                filter_reason=row.get('filter_reason') or '',
                reason=row.get('reason') or '',
                committed=str(row.get('committed')).lower() == 'true',
                sample_ms=num('sample_ms'), filter_ms=num('filter_ms'),
                points_committed=num('points_committed', int),
                watermark_after=num('watermark_after')))
    return clouds


def _lag_series(clouds, step_sec=1.0):
    arrivals = sorted([(c['arrival_ns'], c['source_ts']) for c in clouds
                       if c.get('arrival_ns') and c.get('source_ts') is not None])
    commits = sorted([(c['commit_ns'], c['source_ts']) for c in clouds
                      if c.get('commit_ns') and c.get('committed')
                      and c.get('source_ts') is not None])
    if not arrivals or not commits:
        return [], None
    t0 = arrivals[0][0]
    t1 = max([a[0] for a in arrivals] + [c[0] for c in commits])
    series = []
    i = j = 0
    max_arrived = None
    last_committed = None
    t = t0
    while t <= t1:
        while i < len(arrivals) and arrivals[i][0] <= t:
            max_arrived = arrivals[i][1] if max_arrived is None else max(
                max_arrived, arrivals[i][1])
            i += 1
        while j < len(commits) and commits[j][0] <= t:
            last_committed = commits[j][1] if last_committed is None else max(
                last_committed, commits[j][1])
            j += 1
        lag = (None if (max_arrived is None or last_committed is None)
               else max_arrived - last_committed)
        series.append(dict(t_sec=(t - t0) / 1e9,
                           max_arrived_source_ts=max_arrived,
                           last_committed_source_ts=last_committed,
                           source_lag_sec=lag))
        t += int(step_sec * 1e9)
    final = series[-1] if series else None
    return series, final


def _event_point_totals(events):
    """Cross-arm cloud accounting from the shared R4 flow events."""
    sampled = sum(int(r.get('sampled_points') or 0) for r in events
                  if r.get('stage') == 'cloud_sampled')
    added = sum(int(r.get('added_points') or 0) for r in events
                if r.get('stage') == 'cloud_outcome'
                and r.get('added_points') is not None)
    return dict(sampled_points=sampled, points_added_to_map=added)


def _camera_cloud_progress(attempt, arm, clouds):
    """Camera vs cloud source-progress difference from frame_lifecycle.csv."""
    path = attempt / RUN_IDS[arm] / 'model/frame_lifecycle.csv'
    seen = []
    if path.is_file():
        with open(path) as fh:
            for row in csv.DictReader(fh):
                try:
                    ts = float(row.get('header_ts'))
                except (TypeError, ValueError):
                    continue
                if math.isfinite(ts):
                    seen.append(ts)
    committed = [c['source_ts'] for c in clouds if c.get('committed')
                 and c.get('source_ts') is not None]
    if not seen or not committed:
        return None
    return dict(last_camera_source_ts=max(seen),
                last_committed_cloud_source_ts=max(committed),
                camera_minus_cloud_sec=max(seen) - max(committed))


def _first_update_support(attempt, arm, events, clouds):
    run = attempt / RUN_IDS[arm]
    mask_csv = run / 'model/gs_a3_mask_frames.csv'
    if not mask_csv.is_file():
        return []
    iter_ns = {}
    for row in events:
        if row.get('stage') == 'optimizer_completed':
            try:
                it = int(row.get('iteration'))
            except (TypeError, ValueError):
                continue
            iter_ns.setdefault(it, int(row.get('monotonic_ns') or 0))
    commits = sorted([(c['commit_ns'], c['source_ts']) for c in clouds
                      if c.get('commit_ns') and c.get('source_ts') is not None
                      and c.get('committed')])
    if not commits or not iter_ns:
        return []
    first = {}
    with open(mask_csv) as fh:
        for row in csv.DictReader(fh):
            uid = int(row['frame_uid'])
            if uid not in first:
                try:
                    ts = float(row['source_ts'])
                except (TypeError, ValueError):
                    ts = float('nan')
                first[uid] = (int(row['iteration']), ts)
    out = []
    for uid, (it, cam_ts) in sorted(first.items()):
        t_ns = iter_ns.get(it)
        if t_ns is None:
            continue
        watermark = None
        for ns, ts in commits:
            if ns <= t_ns:
                watermark = ts if watermark is None else max(watermark, ts)
            else:
                break
        out.append(dict(frame_uid=uid, first_iter=it, camera_source_ts=cam_ts,
                        committed_cloud_ts=watermark,
                        abs_dt_sec=(None if (watermark is None or
                                             not math.isfinite(cam_ts))
                                    else abs(watermark - cam_ts)),
                        recent=bool(watermark is not None
                                    and abs(watermark - cam_ts) <= 0.2)))
    return out


def _snapshot_accounting(attempt, arm, clouds):
    run = attempt / RUN_IDS[arm]
    summary_path = run / 'model/gs_a4_runtime_summary.json'
    summary = {}
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text())
    bridge = (summary.get('bridge_snapshot_stats') or {})
    statuses = Counter(c.get('snapshot_status') or 'none' for c in clouds)
    dt_ok = [c for c in clouds if c.get('snapshot_dt') is not None
             and c['snapshot_dt'] <= 0.1]
    has_box = [c for c in clouds if c.get('filter_reason') == 'filtered'
               or c.get('points_rejected') is not None]
    rejected = sum(c.get('points_rejected') or 0 for c in clouds)
    return dict(
        bridge=bridge, statuses=dict(statuses),
        clouds_total=len(clouds), clouds_dt_ok=len(dt_ok),
        clouds_dt_ok_frac=(len(dt_ok) / len(clouds) if clouds else None),
        clouds_filtered=statuses.get('filtered', 0),
        clouds_no_box=statuses.get('no_box', 0),
        clouds_dt_fail=statuses.get('snapshot_dt_fail', 0),
        clouds_no_obs=statuses.get('snapshot_no_obs', 0),
        clouds_warmup=statuses.get('warmup', 0),
        clouds_bootstrap=statuses.get('bootstrap_no_map', 0),
        points_rejected=rejected,
        points_seen=sum(c.get('points_sampled') or 0 for c in clouds),
        provider=(summary.get('provider') or {}).get('snapshot_filter'))


def _arm_consumption(attempt, arm, events, clouds):
    lag_series, final_lag = _lag_series(clouds)
    waits = [(c['dequeued_ns'] - c['arrival_ns']) / 1e6 for c in clouds
             if c.get('dequeued_ns') and c.get('arrival_ns')]
    commits = [(c['commit_ns'] - c['arrival_ns']) / 1e6 for c in clouds
               if c.get('commit_ns') and c.get('arrival_ns')]
    batches = defaultdict(list)
    for c in clouds:
        if c.get('batch_id') is not None and c.get('commit_ns'):
            batches[c['batch_id']].append(c)
    cycle = []
    for bid, rows in batches.items():
        dq = min(r['dequeued_ns'] for r in rows if r.get('dequeued_ns')) \
            if any(r.get('dequeued_ns') for r in rows) else None
        cm = max(r['commit_ns'] for r in rows)
        if dq and cm:
            cycle.append((cm - dq) / 1e6)
    lag_vals = [s['source_lag_sec'] for s in lag_series
                if s.get('source_lag_sec') is not None]
    within = sum(1 for v in lag_vals if v <= 0.2)
    counts = Counter(c.get('reason') for c in clouds)
    return dict(
        arm=arm, attempt=str(attempt), run_id=RUN_IDS[arm],
        clouds=dict(total=len(clouds),
                    committed=sum(1 for c in clouds if c.get('committed')),
                    dropped=sum(1 for c in clouds if c.get('dropped')),
                    reasons={str(k): v for k, v in counts.items()}),
        event_points=_event_point_totals(events),
        points=dict(
            input=sum(c.get('points_in') or 0 for c in clouds),
            sampled=sum(c.get('points_sampled') or 0 for c in clouds),
            after_filter=sum(c.get('points_filtered') or 0 for c in clouds),
            rejected=sum(c.get('points_rejected') or 0 for c in clouds),
            committed=sum(c.get('points_committed') or 0 for c in clouds)),
        batch=dict(n=len(batches),
                   size_hist={str(k): v for k, v in Counter(len(v) for v in batches.values()).items()},
                   cycle_ms=_stats(cycle)),
        queue_wait_ms=_stats(waits),
        arrival_to_commit_ms=_stats(commits),
        lag=dict(final_sec=(final_lag or {}).get('source_lag_sec'),
                 max_sec=(max(lag_vals) if lag_vals else None),
                 p95_sec=_pct(lag_vals, 0.95),
                 frac_le_0p2=(within / len(lag_vals) if lag_vals else None),
                 n_bins=len(lag_vals)),
        camera_cloud=_camera_cloud_progress(attempt, arm, clouds),
        final_watermark=(final_lag or {}).get('last_committed_source_ts'),
        final_arrived=(final_lag or {}).get('max_arrived_source_ts'))


def _paired(per_arm_rows, base, arm):
    a = {int(r['ordinal']): r for r in per_arm_rows[base]
         if r['split'] == 'fixed40'}
    b = {int(r['ordinal']): r for r in per_arm_rows[arm]
         if r['split'] == 'fixed40'}
    out = {}
    for key, field in (('psnr_full', 'psnr_full'), ('psnr_bg', 'psnr_bg'),
                       ('psnr_person', 'psnr_person'),
                       ('ssim_bg_legacy', 'ssim_bg_legacy'),
                       ('ssim_bg_strict', 'ssim_bg_strict'),
                       ('ssim_full', 'ssim_full')):
        diffs = [float(b[o][field]) - float(a[o][field]) for o in sorted(a)
                 if o in b and a[o].get(field) not in (None, '')
                 and b[o].get(field) not in (None, '')
                 and math.isfinite(float(a[o][field]))
                 and math.isfinite(float(b[o][field]))]
        if not diffs:
            continue
        se = (statistics.stdev(diffs) / math.sqrt(len(diffs))
              if len(diffs) > 1 else None)
        out[key] = dict(mean=statistics.mean(diffs), se=se,
                        n=len(diffs),
                        wins=sum(1 for d in diffs if d > 0),
                        losses=sum(1 for d in diffs if d < 0))
    # last-98 frame-level (ordinal is q4_uid there, still a unique identity)
    ta = {int(r['ordinal']): r for r in per_arm_rows[base]
          if r['split'] == 'last_train'}
    tb = {int(r['ordinal']): r for r in per_arm_rows[arm]
          if r['split'] == 'last_train'}
    for key, field in (('psnr_bg', 'psnr_bg'),
                       ('ssim_bg_legacy', 'ssim_bg_legacy'),
                       ('ssim_bg_strict', 'ssim_bg_strict')):
        diffs = [float(tb[o][field]) - float(ta[o][field]) for o in sorted(ta)
                 if o in tb and ta[o].get(field) not in (None, '')
                 and tb[o].get(field) not in (None, '')
                 and math.isfinite(float(ta[o][field]))
                 and math.isfinite(float(tb[o][field]))]
        if not diffs:
            continue
        out['last98_' + key] = dict(
            mean=statistics.mean(diffs),
            se=(statistics.stdev(diffs) / math.sqrt(len(diffs))
                if len(diffs) > 1 else None),
            n=len(diffs), wins=sum(1 for d in diffs if d > 0),
            losses=sum(1 for d in diffs if d < 0))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out-root', default=str(A4 / 'results'))
    args = parser.parse_args(argv)
    out = Path(args.out_root)
    out.mkdir(parents=True, exist_ok=True)
    payload = dict(schema='gs-a4-consumption-v1', arms={},
                   lag_series={})
    per_arm_rows = {}
    for arm in ARMS:
        attempt = _attempt(arm)
        if arm == 'M0':
            clouds, events = _m0_cloud_events(attempt)
        else:
            clouds = _ledger_clouds(attempt, arm)
            events = _read_jsonl(attempt / RUN_IDS[arm] / 'r4/events.jsonl')
        summary = _arm_consumption(attempt, arm, events, clouds)
        if arm == 'F0':
            summary['filter'] = _snapshot_accounting(attempt, arm, clouds)
        fu = _first_update_support(attempt, arm, events, clouds)
        summary['first_update'] = dict(
            n=len(fu),
            recent=sum(1 for r in fu if r['recent']),
            frac_recent=(sum(1 for r in fu if r['recent']) / len(fu)
                         if fu else None),
            abs_dt_sec=_stats([r['abs_dt_sec'] for r in fu]))
        payload['arms'][arm] = summary
        series, _ = _lag_series(clouds)
        payload['lag_series'][arm] = series
        with open(out / ('first_update_%s.csv' % arm), 'w', newline='') as fh:
            fields = ['frame_uid', 'first_iter', 'camera_source_ts',
                      'committed_cloud_ts', 'abs_dt_sec', 'recent']
            writer = csv.DictWriter(fh, fieldnames=fields)
            writer.writeheader()
            for row in fu:
                writer.writerow(row)
        for arm2 in (arm,):
            p = A4 / ('runs/%s/results/%s/per_image.csv' % (arm2, arm2.lower()))
            if p.is_file():
                per_arm_rows[arm2] = list(csv.DictReader(open(p)))
    (out / 'consumption.json').write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=str) + '\n')
    deltas = {}
    if 'M0' in per_arm_rows and 'Q0' in per_arm_rows:
        deltas['Q0-M0'] = _paired(per_arm_rows, 'M0', 'Q0')
    if 'Q0' in per_arm_rows and 'F0' in per_arm_rows:
        deltas['F0-Q0'] = _paired(per_arm_rows, 'Q0', 'F0')
    if deltas:
        (out / 'paired_deltas.json').write_text(
            json.dumps(dict(schema='gs-a4-paired-v1', deltas=deltas),
                       indent=2, sort_keys=True, default=str) + '\n')
    print(json.dumps({arm: dict(final_lag=payload['arms'][arm]['lag']['final_sec'],
                                max_lag=payload['arms'][arm]['lag']['max_sec'],
                                recent=payload['arms'][arm]['first_update']['frac_recent'],
                                dropped=payload['arms'][arm]['clouds']['dropped'])
                      for arm in ARMS}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
