#!/usr/bin/env python3
"""GS-A2 cross-arm analysis: budget, timing, mask coverage, clamp, filter.

Reads only the frozen run artifacts of each arm (no training, no renders) and
emits ``results/analysis.json`` used by docs/stage_sota/gs_a2_a2report.md.
"""
import collections
import csv
import glob
import json
import statistics
import sys
from pathlib import Path

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A2 = WORKTREE / 'output/stage_sota/gs_a2'
T0 = 1732437229.8434126  # first RGB header time of the reviewed bag


def _latest(arm):
    roots = sorted(glob.glob(str(A2 / ('runs/%s/attempts/*' % arm))))
    if not roots:
        return None
    return Path(roots[-1])


def _rows(path):
    p = Path(path)
    if not p.is_file():
        return []
    return list(csv.DictReader(open(p)))


def _f(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _arm_entry(arm):
    root = _latest(arm)
    if root is None:
        return None
    run_id = 'a2_' + arm.lower()
    run_dir = root / run_id
    result = json.loads((root / 'run_result.json').read_text()) \
        if (root / 'run_result.json').is_file() else {}
    handshake = json.loads((run_dir / 'handshake_report.json').read_text()) \
        if (run_dir / 'handshake_report.json').is_file() else {}
    summary = json.loads((run_dir / 'pair_live.jsonl.summary.json').read_text()) \
        if (run_dir / 'pair_live.jsonl.summary.json').is_file() else {}
    life = _rows(run_dir / 'model/frame_lifecycle.csv')
    fps = _rows(run_dir / 'model/fps_log.csv')
    mask = _rows(run_dir / 'model/gs_a2_mask_frames.csv')
    a2 = json.loads((run_dir / 'model/gs_a2_runtime_summary.json').read_text()) \
        if (run_dir / 'model/gs_a2_runtime_summary.json').is_file() else {}
    eval_summary = A2 / ('results/%s/summary.json' % arm)
    metrics = json.loads(eval_summary.read_text()) if eval_summary.is_file() else {}
    return dict(arm=arm, attempt=str(root), run_id=run_id, result=result,
                handshake=handshake, pair_summary=summary, life=life, fps=fps,
                mask=mask, a2_summary=a2, metrics=metrics)


def analyze_arm(entry):
    life = entry['life']
    updated = [r for r in life if int(_f(r.get('n_updates')) or 0) > 0]
    accepted = len(life)
    fps = entry['fps']
    it = [_f(r.get('iter_ms_mean')) for r in fps if _f(r.get('iter_ms_mean'))]
    wait = [_f(r.get('data_wait_ms_mean')) for r in fps if _f(r.get('data_wait_ms_mean')) is not None]
    fvals = [_f(r.get('fps')) for r in fps if _f(r.get('fps'))]
    mask = entry['mask']
    modes = collections.Counter(r.get('mode') for r in mask if r.get('mode') != 'summary')
    cache_status = collections.Counter(r.get('cache_status') for r in mask
                                       if r.get('mode') not in (None, 'summary'))
    trig = [r for r in mask if r.get('mode') not in (None, 'summary')]
    trig_px = [int(_f(r.get('pixels')) or 0) for r in trig]
    uid_seen = {str(r.get('frame_uid')) for r in trig}
    uid_trig = {str(r.get('frame_uid')) for r in trig if int(_f(r.get('pixels')) or 0) > 0}
    life_uids = {str(r.get('frame_uid')) for r in life}
    summary = entry['a2_summary']
    h = entry['handshake']
    prog = None
    if h.get('window_stop_bag_time_sec'):
        prog = float(h['window_stop_bag_time_sec']) - T0
    return dict(
        arm=entry['arm'],
        attempt=entry['attempt'],
        run_id=entry['run_id'],
        status=entry['result'].get('status'),
        train_rc=entry['result'].get('train_rc'),
        started_utc=entry['result'].get('started_utc'),
        finished_utc=entry['result'].get('finished_utc'),
        budget=dict(target_sec=140.0, deadline_offset_sec=160.0,
                    hard_limit_sec=170.0, stop_progress_sec=prog,
                    accepted_decisions=entry['pair_summary'].get('decision_accepted'),
                    rejected_decisions=entry['pair_summary'].get('decision_rejected'),
                    decisions=entry['pair_summary'].get('decisions'),
                    published_total=h.get('published_total')),
        timing=dict(windows=len(fps),
                    iter_ms_median=statistics.median(it) if it else None,
                    iter_ms_p90=(sorted(it)[int(0.9 * (len(it) - 1))] if it else None),
                    data_wait_ms_median=statistics.median(wait) if wait else None,
                    fps_median=statistics.median(fvals) if fvals else None,
                    final_points=int(fps[-1]['points']) if fps else None),
        accepted_coverage=dict(
            accepted_frames=accepted,
            updated_frames=len(updated),
            accepted_fraction_of_decisions=(accepted / entry['pair_summary']['decisions']
                                            if entry['pair_summary'].get('decisions') else None),
            accepted_with_mask_rows=len(uid_seen & life_uids),
            accepted_with_trigger=len(uid_trig & life_uids),
            mask_row_frames=len(uid_seen),
            trigger_frames=len(uid_trig)),
        mask=dict(rows=len(trig), modes=dict(modes), cache_status=dict(cache_status),
                  trigger_rows=sum(1 for v in trig_px if v > 0),
                  trigger_pixels_total=int(sum(trig_px)),
                  trigger_pixels_mean=(statistics.mean([v for v in trig_px if v > 0])
                                       if any(trig_px) else 0.0),
                  ratio_full_mean=(statistics.mean([_f(r.get('ratio_full')) for r in trig
                                                    if _f(r.get('ratio_full')) is not None])
                                   if trig else None)),
        scale_clamp=dict(enabled=bool(summary.get('scale_clamp')),
                         records=int(summary.get('scale_clamp_records') or 0),
                         tail=summary.get('scale_clamp_tail') or []),
        source_filter=dict(enabled=bool(summary.get('source_filter_enabled')),
                           stats=summary.get('source_filter_stats'),
                           effective_updates=summary.get('source_effective_updates')),
        metrics=entry['metrics'])


def main():
    out = {}
    for arm in ('C', 'S', 'M', 'MF'):
        entry = _arm_entry(arm)
        if entry is None:
            out[arm] = None
            continue
        out[arm] = analyze_arm(entry)
    payload = dict(schema='gs-a2-analysis-v1', arms=out)
    (A2 / 'results').mkdir(parents=True, exist_ok=True)
    (A2 / 'results/analysis.json').write_text(
        json.dumps(payload, indent=2, sort_keys=True) + '\n')
    for arm, info in out.items():
        if not info:
            print(arm, 'missing')
            continue
        print(arm, info['status'], 'prog=%.2f' % (info['budget']['stop_progress_sec'] or -1),
              'acc=%s' % info['budget']['accepted_decisions'],
              'iter_ms=%.1f' % (info['timing']['iter_ms_median'] or -1),
              'fps=%.2f' % (info['timing']['fps_median'] or -1),
              'pts=%s' % info['timing']['final_points'],
              'mask_rows=%s trig=%s' % (info['mask']['rows'],
                                        info['accepted_coverage']['trigger_frames']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
