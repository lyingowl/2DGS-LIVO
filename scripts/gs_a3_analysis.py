#!/usr/bin/env python3
"""GS-A3 cross-arm analysis from frozen artifacts only (no training/renders).

Emits ``output/stage_sota/gs_a3/results/analysis.json`` with paired endpoint
deltas, mask/clamp/filter ledgers, timing and costs.  MF's wrapper result was
lost to an external connection reset after the run had already completed; the
analysis records that explicitly instead of inventing exit codes.
"""
import collections
import csv
import glob
import json
import math
import os
import statistics
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
A3 = ROOT / 'output/stage_sota/gs_a3'
ARMS = ('C1', 'S1', 'MF')
RUN_IDS = {'C1': 'a3_c1', 'S1': 'a3_s1', 'MF': 'a3_mf'}
T0 = 1732437229.8434126


def _latest(arm):
    hits = sorted(glob.glob(str(A3 / ('runs/%s/attempts/*' % arm))))
    return Path(hits[-1])


def _rows(path):
    p = Path(path)
    return list(csv.DictReader(open(p))) if p.is_file() else []


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _json(path, default=None):
    p = Path(path)
    return json.loads(p.read_text()) if p.is_file() else default


def _stats(values):
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return dict(n=0, mean=None, median=None, sd=None, se=None)
    mean = statistics.mean(vals)
    sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
    return dict(n=len(vals), mean=mean, median=statistics.median(vals),
                sd=sd, se=(sd / math.sqrt(len(vals)) if vals else None))


def _paired(a_rows, b_rows, field):
    a = {str(r['image_md5']): float(r[field]) for r in a_rows}
    b = {str(r['image_md5']): float(r[field]) for r in b_rows}
    keys = sorted(set(a) & set(b))
    d = [b[k] - a[k] for k in keys]
    if not d:
        return dict(n=0)
    mean = statistics.mean(d)
    sd = statistics.stdev(d) if len(d) > 1 else 0.0
    return dict(n=len(d), mean=mean, median=statistics.median(d),
                sd=sd, se=(sd / math.sqrt(len(d))),
                wins=sum(1 for x in d if x > 0),
                losses=sum(1 for x in d if x < 0),
                ties=sum(1 for x in d if x == 0),
                min=min(d), max=max(d))


def _arm(arm):
    root = _latest(arm)
    run_id = RUN_IDS[arm]
    run = root / run_id
    result = _json(root / 'run_result.json', {}) or {}
    summary = _json(run / 'model/gs_a3_runtime_summary.json', {}) or {}
    handshake = _json(run / 'handshake_report.json', {}) or {}
    pair = _json(run / 'pair_live.jsonl.summary.json', {}) or {}
    cfg = _json(run / 'model/slam_cfg.json', {}) or {}
    life = _rows(run / 'model/frame_lifecycle.csv')
    fps = _rows(run / 'model/fps_log.csv')
    mask_rows = _rows(run / 'model/gs_a3_mask_frames.csv')
    metrics = _json(A3 / ('results/%s/summary.json' % arm), {}) or {}
    pi = _rows(A3 / ('results/%s/per_image.csv' % arm))
    fixed = [r for r in pi if r.get('split') == 'fixed40']
    last = [r for r in pi if r.get('split') == 'last_train']
    resources = _rows(root / 'resources.csv')
    dev = [_f(r.get('device_mem_mb')) for r in resources]
    dev = [v for v in dev if v is not None]
    train_rows = [r for r in life if r.get('split') == 'train']
    test_rows = [r for r in life if r.get('split') == 'test']
    updated = [r for r in train_rows if int(_f(r.get('n_updates')) or 0) > 0]
    revisit = [r for r in train_rows if int(_f(r.get('n_selections')) or 0) > 1]
    trig = [r for r in mask_rows if r.get('mode') not in (None, 'summary')]
    trig_px = [int(_f(r.get('pixels')) or 0) for r in trig]
    ratios = [_f(r.get('ratio_full')) for r in trig
              if _f(r.get('ratio_full')) is not None]
    accepted_px = [x for x in trig_px if x > 0]
    stop_prog = (float(handshake['stop_bag_time_sec']) - T0
                 if handshake.get('stop_bag_time_sec') else None)
    loss = _rows(run / 'model/loss_log.csv')
    first_update = None
    for r in loss:
        if r.get('iteration') not in (None, '') and r.get('loss') not in (None, ''):
            first_update = int(_f(r.get('iteration')) or 0)
            break
    src = summary.get('source_filter_stats') or {}
    clouds_seen = int(src.get('clouds_seen') or 0)
    dt_ok = int(src.get('clouds_dt_ok') or 0)
    return dict(
        arm=arm, attempt=str(root), run_id=run_id,
        wrapper_result_present=bool(result),
        status=result.get('status') or ('complete_wrapper_result_missing'
                                        if 'Training complete.' in
                                        (root / 'train.log').read_text(errors='ignore')
                                        else 'unknown'),
        seed=int(cfg.get('seed') or -1),
        flags=dict(scale=bool(cfg.get('gs_a3_scale_clamp')),
                   mask=bool(cfg.get('gs_a3_mask_enabled')),
                   source_filter=bool(cfg.get('gs_a3_source_filter'))),
        frozen=dict(window=cfg.get('window_size'),
                    interval=cfg.get('densification_interval'),
                    opacity_reset=cfg.get('opacity_reset_interval'),
                    size_prune=cfg.get('size_prune_from_iter'),
                    rate=cfg.get('train_accept_min_interval_sec'),
                    replay_probability=cfg.get('history_replay_probability'),
                    history_capacity=cfg.get('history_replay_capacity')),
        budget=dict(stop_progress_sec=stop_prog,
                    published_total=handshake.get('published_total'),
                    expected_published_total=handshake.get('window_expected_published_total'),
                    handshake_ok=bool(handshake.get('failure') is None
                                      and handshake.get('phase') == 'complete')),
        wall_sec=(_f(result.get('entry_wall_sec'))
                  or _f(result.get('elapsed_sec'))),
        gpu_mem_mb_max=(max(dev) if dev else None),
        frames=dict(train_unique=len(train_rows), train_updated=len(updated),
                    test_unique=len(test_rows), revisit_rows=len(revisit),
                    first_update_iteration=first_update),
        timing=dict(iter_ms_median=statistics.median(
                        [_f(r.get('iter_ms_mean')) for r in fps
                         if _f(r.get('iter_ms_mean')) is not None] or [0]) or None,
                    fps_median=statistics.median(
                        [_f(r.get('fps')) for r in fps
                         if _f(r.get('fps')) is not None] or [0]) or None,
                    final_points=int(_f(fps[-1]['points'])) if fps else None),
        metrics=dict(fixed40=metrics.get('fixed40'),
                     last_train=metrics.get('last_train')),
        eval_rows=dict(fixed40=fixed, last_train=last),
        mask=dict(enabled=bool(cfg.get('gs_a3_mask_enabled')),
                  rows=len(trig), trigger_rows=len(accepted_px),
                  trigger_fraction=(len(accepted_px) / len(trig) if trig else None),
                  ratio_full=_stats(ratios),
                  ratio_full_mean_accepted=_stats(
                      [_f(r.get('ratio_full')) for r in trig
                       if int(_f(r.get('pixels')) or 0) > 0]),
                  pixels_mean_accepted=(statistics.mean(accepted_px)
                                        if accepted_px else None),
                  outside_roi_total=summary.get('mask_outside_roi_total'),
                  inside_roi_total=summary.get('mask_inside_roi_total'),
                  cache_status=dict(collections.Counter(
                      r.get('cache_status') for r in trig)),
                  modes=dict(collections.Counter(r.get('mode') for r in trig))),
        clamp=dict(enabled=bool(cfg.get('gs_a3_scale_clamp')),
                   step_records=summary.get('scale_step_records'),
                   step_hit_params=summary.get('scale_step_hit_params'),
                   step_adam_zeroed=summary.get('scale_step_adam_zeroed'),
                   exp_avg_sq_unchanged=summary.get('scale_step_exp_avg_sq_unchanged'),
                   step_unchanged=summary.get('scale_step_step_unchanged'),
                   birth_records=len(summary.get('scale_birth_records') or []),
                   tail=summary.get('scale_step_tail') or []),
        source_filter=dict(
            enabled=bool(cfg.get('gs_a3_source_filter')),
            stats=src,
            clouds_seen=clouds_seen, dt_ok=dt_ok,
            dt_match_rate=(dt_ok / clouds_seen if clouds_seen else None),
            no_box=src.get('clouds_no_box'), no_depth=src.get('clouds_no_depth'),
            usable=src.get('clouds_usable'),
            points_rejected=src.get('points_rejected'),
            render_calls=src.get('render_calls'),
            render_ms_total=src.get('render_ms_total'),
            render_ms_mean=(src.get('render_ms_total', 0.0) / src['render_calls']
                            if src.get('render_calls') else None),
            effective_updates=summary.get('source_effective_updates'),
            min_effective_updates=summary.get('min_effective_updates'),
            queue=src.get('queue'),
            fixed40_excluded_md5=summary.get('fixed40_excluded_md5')),
    )


def main():
    arms = {a: _arm(a) for a in ARMS}
    comps = {}
    for a, b in (('C1', 'S1'), ('S1', 'MF'), ('C1', 'MF')):
        A, B = arms[a], arms[b]
        comps['%s_to_%s' % (a, b)] = dict(
            fixed40_bg_psnr=_paired(A['eval_rows']['fixed40'],
                                    B['eval_rows']['fixed40'], 'psnr_bg'),
            fixed40_bg_ssim=_paired(A['eval_rows']['fixed40'],
                                    B['eval_rows']['fixed40'], 'ssim_bg'),
            fixed40_full_psnr=_paired(A['eval_rows']['fixed40'],
                                      B['eval_rows']['fixed40'], 'psnr_full'),
            fixed40_full_ssim=_paired(A['eval_rows']['fixed40'],
                                      B['eval_rows']['fixed40'], 'ssim_full'),
            last_train_bg_psnr=_paired(A['eval_rows']['last_train'],
                                       B['eval_rows']['last_train'], 'psnr_bg'),
            last_train_bg_ssim=_paired(A['eval_rows']['last_train'],
                                       B['eval_rows']['last_train'], 'ssim_bg'),
            last_train_full_psnr=_paired(A['eval_rows']['last_train'],
                                         B['eval_rows']['last_train'], 'psnr_full'),
            last_train_full_ssim=_paired(A['eval_rows']['last_train'],
                                         B['eval_rows']['last_train'], 'ssim_full'),
        )
    service = _json(A3 / 'results/service_recompute.json', {})
    payload = dict(schema='gs-a3-analysis-v1', arms={k: {
        key: val for key, val in v.items() if key != 'eval_rows'
    } for k, v in arms.items()}, paired=comps,
        service_recompute=service)
    out = A3 / 'results/analysis.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    for a in ARMS:
        x = arms[a]
        print(a, x['status'], 'prog=%.2f' % (x['budget']['stop_progress_sec'] or -1),
              'train=%s test=%s pts=%s' % (x['frames']['train_unique'],
                                           x['frames']['test_unique'],
                                           x['timing']['final_points']),
              'fixed_bg_psnr=%.3f ssim=%.4f' % (
                  x['metrics']['fixed40']['background']['psnr']['mean'],
                  x['metrics']['fixed40']['background']['ssim']['mean']))
    for k, v in comps.items():
        print(k, 'bg_psnr %+.4f (W/L=%d/%d)' % (
            v['fixed40_bg_psnr']['mean'], v['fixed40_bg_psnr']['wins'],
            v['fixed40_bg_psnr']['losses']),
            'bg_ssim %+.5f (W/L=%d/%d)' % (
            v['fixed40_bg_ssim']['mean'], v['fixed40_bg_ssim']['wins'],
            v['fixed40_bg_ssim']['losses']))
    print('out', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
