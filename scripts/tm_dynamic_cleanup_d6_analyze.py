#!/usr/bin/env python3
"""D6 machine summary from the single real cleanup run (no new experiment)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_d6'
ATTEMPT = PACKAGE / 'attempts/attempt_20261025T122606Z'
ARM = ATTEMPT / 'ctl_s0'
MODEL = ARM / 'model'
N0 = ROOT / 'output/s6/tmr_preflight/dynamic_order_live_lock/attempts/attempt_20261025T092519Z/ctl_s0/model'
OUT = PACKAGE / 'analysis'


def read_json(path):
    return json.loads(Path(path).read_text())


def rows(path):
    return list(csv.DictReader(open(path)))


def percentiles(values):
    arr = np.asarray([v for v in values if v is not None], dtype=np.float64)
    return None if arr.size == 0 else [float(v) for v in np.percentile(arr, [50, 95])]


def main():
    cleanup = rows(MODEL / 'dynamic_cleanup_log.csv')
    summary = read_json(MODEL / 'dynamic_cleanup_summary.json')
    resource = read_json(PACKAGE / 'resource.json')
    detector = read_json(ATTEMPT / 'detector/node_summary.json')
    self_check = read_json(PACKAGE / 'self_check.json')
    loss = rows(MODEL / 'loss_log.csv')
    n0_loss = rows(N0 / 'loss_log.csv')
    d6_ms = [float(r['iter_total_sec']) * 1000.0 for r in loss if r.get('iter_total_sec')]
    n0_ms = [float(r['iter_total_sec']) * 1000.0 for r in n0_loss if r.get('iter_total_sec')]
    # Same iteration/point-scale window: D6 ended at iteration 160; N0's first
    # 16 rows also end at iteration 160 with 22293 points (D6 22239).
    n0_same = n0_ms[:len(d6_ms)]
    deleted = [r for r in cleanup if int(r['n_deleted'] or 0) > 0]
    moving_rows = [r for r in cleanup if int(r['moving_roi_match'] or 0) > 0]
    static_rows = [r for r in cleanup if int(r['static_roi_match'] or 0) > 0]
    max_moving = max(moving_rows, key=lambda r: int(r['moving_roi_match']),
                     default=None)
    last_moving = next((r for r in reversed(cleanup)
                        if r['moving_roi_after'] not in ('', None)), None)
    first_cleanup = next(r for r in cleanup if r['n_total'] not in ('', '0'))
    static_initial = int(first_cleanup['static_roi_before'])
    static_cum = int(cleanup[-1]['static_cum_deleted'] or 0)
    payload = dict(
        schema='tmr-d6-cleanup-analysis-v1', task='D6_CLEANUP_20261025',
        attempt=str(ATTEMPT.relative_to(ROOT)),
        input=dict(bag_sha256=self_check['bag_sha256'],
                   frame_id=self_check['frame_id'],
                   target_progress_sec=self_check['target_progress_sec'],
                   wall_budget_sec=self_check['wall_budget_sec'],
                   roi_json=self_check['roi_json'],
                   roi_sha256=self_check['roi_sha256']),
        cleanup=dict(consumed=summary['consumed'],
                     snapshots=summary['snapshots'],
                     replaced_latest_only=summary['replaced'],
                     cleanup_events=summary['cleanup_events'],
                     deleted_total=summary['deleted_total'],
                     moving_deleted_total=summary['moving_deleted_total'],
                     static_deleted_total=summary['static_deleted_total'],
                     guard_rejected_batches=summary['guard_rejected'],
                     guard_rejected_points=summary['guard_rejected_points'],
                     state_skipped=summary['state_skipped'],
                     stale_age_skipped=summary['stale_age'],
                     old_version_skipped=summary['old_version'],
                     frame_mismatch=summary['frame_mismatch'],
                     no_match_versions=summary['no_match_versions'],
                     invalid=summary['invalid'],
                     final_gaussians=summary['final_gaussians'],
                     first_cleanup_n_total=int(first_cleanup['n_total']),
                     cells_max=max(int(r['cells'] or 0) for r in cleanup)),
        moving_roi=dict(
            same_step_drop_max=(None if max_moving is None else dict(
                iteration=int(max_moving['iteration']),
                version=int(max_moving['version']),
                before=int(max_moving['moving_roi_before']),
                deleted=int(max_moving['moving_roi_match']),
                after=int(max_moving['moving_roi_after']),
                drop_fraction=round(int(max_moving['moving_roi_match'])
                                    / float(max_moving['moving_roi_before']), 6))),
            same_step_drop_events=len(moving_rows),
            first_cleanup_count=int(first_cleanup['moving_roi_before']),
            last_cleanup_count=(None if last_moving is None
                                else int(last_moving['moving_roi_after'])),
            last_cleanup_iteration=(None if last_moving is None
                                    else int(last_moving['iteration'])),
            net_change_note='positive net growth is ordinary point-cloud extend; '
                            'the acceptance statistic is the per-cleanup drop',
            total_dynamic_deletions=summary['moving_deleted_total']),
        static_roi=dict(initial=static_initial, cumulative_dynamic_deletions=static_cum,
                        fraction=round(static_cum / float(static_initial), 6),
                        target=0.01, target_met=(static_cum / float(static_initial) <= 0.01),
                        per_batch=[dict(iteration=int(r['iteration']),
                                        before=int(r['static_roi_before']),
                                        deleted=int(r['static_roi_match']),
                                        after=int(r['static_roi_after']))
                                   for r in static_rows]),
        timing=dict(
            d6=dict(rows=len(d6_ms), p50_ms=percentiles(d6_ms)[0],
                    p95_ms=percentiles(d6_ms)[1], points_first=int(loss[0]['points']),
                    points_last=int(loss[-1]['points']), last_iteration=int(loss[-1]['iteration'])),
            n0_same_iteration_window=dict(
                rows=len(n0_same), p50_ms=percentiles(n0_same)[0],
                p95_ms=percentiles(n0_same)[1],
                points_at_same_iteration=int(n0_loss[len(d6_ms) - 1]['points']),
                last_iteration=int(n0_loss[len(d6_ms) - 1]['iteration']),
                source='dynamic_order_live_lock/attempt_20261025T092519Z/ctl_s0'),
            n0_full=dict(rows=len(n0_ms), p50_ms=percentiles(n0_ms)[0],
                         p95_ms=percentiles(n0_ms)[1]),
            p50_delta_percent=round((percentiles(d6_ms)[0]
                                     / percentiles(n0_same)[0] - 1.0) * 100.0, 3),
            p95_delta_percent=round((percentiles(d6_ms)[1]
                                     / percentiles(n0_same)[1] - 1.0) * 100.0, 3),
            p50_target_met=(percentiles(d6_ms)[0]
                            <= percentiles(n0_same)[0] * 1.05),
            p95_target_met=(percentiles(d6_ms)[1]
                            <= percentiles(n0_same)[1] * 1.05),
            note='N0 same iteration window has 22293 points at iter160; D6 22239. '
                 'D6 max iter_total_sec is 261.86 ms.'),
        resource=resource,
        resource_gap='detector CPU/RSS was not sampled: ResourceMonitor never '
                     'attached the detector pid. The detector summary provides '
                     'stage timings only; this is a real measurement gap, not '
                     'a post-hoc probe.',
        detector=dict(counters=detector['counters'], stage_ms=detector['stage_ms'],
                      core_sha256=detector['core_sha256'],
                      calib_sha256=detector['calib_sha256']),
        hashes=dict(roi=self_check['roi_sha256'],
                    bag=self_check['bag_sha256'],
                    source_changes=self_check['source_changes']),
    )
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'summary.json').write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return payload


if __name__ == '__main__':
    main()
