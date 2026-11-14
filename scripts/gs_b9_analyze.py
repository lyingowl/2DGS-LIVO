#!/usr/bin/env python3
"""GS-B9 read-only analysis: two new ON runs vs reviewed B8 OFF arms.

Cross-round reuse is explicit: OFF W/quality/events/config come from the B8
analysis/endpoint files produced by the four-arm B8 round; this script does not
rerun or rehash OFF.  ON is measured with the same frozen B8 test source.
"""
import argparse
import collections
import csv
import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_b5_analyze as b5  # noqa: E402
import gs_b8_analyze as b8  # noqa: E402

B8_ROOT = ROOT / 'output/s6/gs_host_b8'
B8_ANALYSIS = B8_ROOT / 'analysis/b8_analysis.json'
B8_OFF = {
    0: B8_ROOT / 'runs/pair0_off/attempts/attempt_20261103T130143Z_p0_off',
    1: B8_ROOT / 'runs/pair1_off/attempts/attempt_20261103T130143Z_p1_off',
}
FROZEN_MANIFEST = ROOT / 'output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json'
NOISE = ROOT / 'output/s6/gs_budget_b4/noise/b4_noise_gate.json'
SPEED_GAIN = 0.35
SCALE_MIN, SCALE_MAX = 120000, 170000

CONTROL_KEYS = (
    'seed', 'train_accept_min_interval_sec', 'window_size',
    'provider_new_frame_priority_n', 'recent_sampling_window',
    'sample_recent_prob', 'mixed_batch', 'history_replay_enabled',
    'use_exact_vectorized_dedup', 'use_vectorized_dedup', 'lockfree_dedup',
    'b8_unlock_lockfree_r4', 'b8_light_r4_audit', 'lambda_dssim',
    'lambda_normal', 'lambda_dist', 'opacity_cull', 'opacity_reset_value',
    'opacity_reset_interval', 'densify_from_iter', 'densify_until_iter',
    'densification_interval', 'densify_grad_threshold', 'size_prune_from_iter',
    'b7_profile', 'b7_defer_readbacks', 'slam_densify_defaults',
    'use_masked_adam', 'sh_degree',
)


def _load(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _run_dir(attempt):
    attempt = Path(attempt)
    dirs = [p for p in attempt.iterdir()
            if p.is_dir() and (p / 'model/slam_cfg.json').exists()]
    if len(dirs) != 1:
        raise SystemExit('expected one run dir under %s' % attempt)
    return dirs[0]


def _densify_stats(run_dir):
    run_dir = Path(run_dir)
    prune = run_dir / 'model/prune_log.csv'
    rows = list(csv.DictReader(open(prune))) if prune.exists() else []
    den = [r for r in rows if r.get('kind') == 'densify_and_prune']
    reset = [r for r in rows if r.get('kind') == 'opacity_reset']
    merge_path = run_dir / 'model/merge_log.csv'
    merge = list(csv.DictReader(open(merge_path))) if merge_path.exists() else []
    log = run_dir.parent / 'train.log'
    extends = []
    if log.exists():
        pattern = re.compile(r'\[EXTEND\].*added=(\d+)')
        for line in open(log, errors='replace'):
            match = pattern.search(line)
            if match:
                extends.append(int(match.group(1)))
    return dict(
        densify_triggers=len(den),
        densify_iterations=[int(r['iteration']) for r in den],
        clone_sum=int(sum(int(r['n_clone']) for r in den)),
        split_sum=int(sum(int(r['n_split']) for r in den)),
        prune_union_sum=int(sum(int(r['n_prune_union']) for r in den)),
        size_prune_iters=[int(r['iteration']) for r in den
                          if str(r.get('size_threshold') or '') == '20'],
        opacity_reset_iterations=[int(r['iteration']) for r in reset],
        merge_rows=len(merge),
        merge_removed_sum=int(sum(int(r.get('n_removed') or 0) for r in merge)),
        merge_appended_sum=int(sum(int(r.get('n_appended') or 0) for r in merge)),
        merge_interval_values=sorted({
            str(r.get('densification_interval')) for r in merge}),
        cloud_extend_events=len(extends),
        cloud_added_points_sum=int(sum(extends)),
    )


def _source_identity(attempt):
    attempt = Path(attempt)
    events = [json.loads(line) for line in
              open(attempt / next(p.name for p in attempt.iterdir()
                                  if p.is_dir() and (p / 'r4/events.jsonl').exists())
                   / 'r4/events.jsonl')]
    recv = {r.get('occurrence_id'): r.get('source_time') for r in events
            if r.get('stage') == 'rgb_received'}
    manifest = _load(FROZEN_MANIFEST)
    fixed = {round(float(e['source_time']), 6) for e in manifest['fixed40']}
    last = {round(float(e['source_time']), 6) for e in manifest['last_train']}
    counts = dict(fixed40_accept_train=0, fixed40_accept_test=0,
                  last98_accept_train=0, last98_accept_test=0)
    for stage, key in (('accept_train', 'train'), ('accept_test', 'test')):
        for row in (r for r in events if r.get('stage') == stage):
            source_time = recv.get(row.get('occurrence_id'))
            if source_time is None:
                continue
            key_time = round(float(source_time), 6)
            if key_time in fixed:
                counts['fixed40_accept_' + key] += 1
            if key_time in last:
                counts['last98_accept_' + key] += 1
    return counts


def _control_diff(on_cfg, off_cfg):
    keys = sorted(set(CONTROL_KEYS) | set(on_cfg) | set(off_cfg))
    diffs = {}
    for key in keys:
        if on_cfg.get(key) != off_cfg.get(key):
            diffs[key] = dict(ON=on_cfg.get(key), OFF=off_cfg.get(key))
    return diffs


def _core_diff(on_cfg, off_cfg):
    """Non-path/non-run-id differences only; paths are explained separately."""
    skip_tokens = ('path', 'dir', 'run_id', 'file', 'manifest',
                   'release_plan', 'provenance')
    diffs = {}
    for key, value in _control_diff(on_cfg, off_cfg).items():
        if any(token in key for token in skip_tokens):
            continue
        diffs[key] = value
    return diffs


def _coverage(per_frame):
    values = [float(r['source_progress_sec']) for r in per_frame['rows']
              if r.get('source_progress_sec') is not None]
    return dict(min=min(values) if values else None,
                max=max(values) if values else None, n=len(values))


def _absolute(summary):
    return dict(
        fixed40_psnr=summary['fixed40']['new']['psnr_mean'],
        fixed40_ssim=summary['fixed40']['new']['ssim_mean'],
        last98_psnr=summary['last_train']['new']['psnr_mean'],
        last98_ssim=summary['last_train']['new']['ssim_mean'],
        n_fixed40=summary['fixed40']['new']['n'],
        n_last98=summary['last_train']['new']['n'])


def _arm(seed, attempt, eval_dir):
    attempt = Path(attempt).resolve()
    run_dir = _run_dir(attempt)
    arm = b8._arm(attempt, eval_dir)
    rows, by_key = b5._load_eval(Path(eval_dir))
    arm['_eval_rows'] = rows
    arm['_eval_by_key'] = by_key
    arm['attempt'] = str(attempt)
    arm['run_dir'] = str(run_dir)
    arm['cfg'] = _load(run_dir / 'model/slam_cfg.json')
    arm['densify'] = _densify_stats(run_dir)
    arm['identity'] = _source_identity(attempt)
    arm['runtime_source_sha'] = _load(attempt / 'runtime_source_sha.json')
    arm['commands'] = _load(attempt / 'commands.json')
    arm['scale_n'] = int(arm['eval_summary']['checkpoint']['n_gaussians'])
    return arm


def _pair(seed, on, off, gates):
    comparison = b5._compare('ON_minus_OFF', on['_eval_rows'],
                             off['_eval_by_key'], gates)
    sets = comparison['sets']
    metrics = {}
    for set_name in ('fixed40', 'last_train_98'):
        for metric in ('psnr', 'ssim'):
            payload = sets[set_name][metric]
            gate = gates.get((set_name, metric))
            metrics[set_name + '_' + metric] = dict(
                mean_delta=payload['mean'], gate_2s=gate,
                verdict=b8._classify(payload['mean'], gate),
                improved=payload['improved'], declined=payload['declined'])
    complete = (sets['fixed40']['n'] == 40
                and sets['last_train_98']['n'] == 98
                and sets['fixed40']['missing_other'] == 0
                and sets['last_train_98']['missing_other'] == 0)
    tail = sets['tail43_125_140']
    tail43 = dict(
        n=tail['n'],
        psnr=dict(mean_delta=tail['psnr']['mean'],
                  gate_2s=tail['psnr'].get('gate_2s'),
                  verdict=b8._classify(tail['psnr']['mean'],
                                       tail['psnr'].get('gate_2s'))),
        ssim=dict(mean_delta=tail['ssim']['mean'],
                  gate_2s=tail['ssim'].get('gate_2s'),
                  verdict=b8._classify(tail['ssim']['mean'],
                                       tail['ssim'].get('gate_2s'))))
    on_rate = on['common']['rate']
    off_rate = off['common']['rate']
    gain = on_rate / off_rate - 1.0
    return dict(
        seed=int(seed),
        speed=dict(ON_rate=on_rate, OFF_rate=off_rate,
                   ON_numerator=on['common']['in_window'],
                   OFF_numerator=off['common']['in_window'],
                   ON_window_sec=on['window']['window_sec'],
                   OFF_window_sec=off['window']['window_sec'],
                   relative_gain=gain, threshold=SPEED_GAIN,
                   passed=bool(gain >= SPEED_GAIN - 1e-12),
                   OFF_strict_total=off['strict']['total_byte_verified'],
                   OFF_strict_in_window=off['strict']['in_window']),
        scale=dict(n=on['scale_n'], min=SCALE_MIN, max=SCALE_MAX,
                   passed=bool(SCALE_MIN <= on['scale_n'] <= SCALE_MAX)),
        quality=dict(sets=sets, metrics=metrics, complete=complete,
                     any_regression=any(m['verdict'] == 'regression'
                                        for m in metrics.values()),
                     any_benefit=any(m['verdict'] == 'benefit'
                                     for m in metrics.values()),
                     passed=bool(complete and not any(
                         m['verdict'] == 'regression' for m in metrics.values())),
                     absolute_means=dict(ON=_absolute(on['eval_summary']),
                                         OFF=_absolute(off['eval_summary'])),
                     tail43_diagnostic=tail43),
        coverage=dict(ON=_coverage(on['per_frame']),
                      OFF=_coverage(off['per_frame'])),
        ON=on, OFF=off,
        paired_rows=comparison['paired_rows'],
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed0-on-attempt', required=True)
    parser.add_argument('--seed1-on-attempt', required=True)
    parser.add_argument('--seed0-on-eval', required=True)
    parser.add_argument('--seed1-on-eval', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)

    noise = _load(NOISE)
    gates = {(row['set_or_segment'], row['metric']): row['threshold_2s']
             for row in noise['table']}
    b8doc = _load(B8_ANALYSIS)
    pairs = {}
    for seed, on_attempt, on_eval, off_pair in (
            (0, args.seed0_on_attempt, args.seed0_on_eval, 'pair0'),
            (1, args.seed1_on_attempt, args.seed1_on_eval, 'pair1')):
        off_ref = b8doc['pairs'][off_pair]['arms']['OFF']
        off_eval_dir = Path(off_ref['eval_dir'])
        off_rows, off_by_key = b5._load_eval(off_eval_dir)
        off = dict(off_ref)
        off['_eval_rows'] = off_rows
        off['_eval_by_key'] = off_by_key
        off['cfg'] = _load(_run_dir(B8_OFF[seed]) / 'model/slam_cfg.json')
        off['densify'] = _densify_stats(_run_dir(B8_OFF[seed]))
        off['identity'] = _source_identity(B8_OFF[seed])
        off['runtime_source_sha'] = _load(B8_OFF[seed] / 'runtime_source_sha.json')
        off['commands'] = _load(B8_OFF[seed] / 'commands.json')
        off['scale_n'] = None
        on = _arm(seed, on_attempt, on_eval)
        pair = _pair(seed, on, off, gates)
        for arm in (on, off):
            arm.pop('_eval_rows', None)
            arm.pop('_eval_by_key', None)
        pair['source_hash_equal'] = bool(
            on['runtime_source_sha']['files'] == off['runtime_source_sha']['files'])
        pair['config_diff'] = _control_diff(on['cfg'], off['cfg'])
        pair['config_diff_core'] = _core_diff(on['cfg'], off['cfg'])
        pairs['seed%d' % seed] = pair

    speed = all(p['speed']['passed'] for p in pairs.values())
    scale = all(p['scale']['passed'] for p in pairs.values())
    quality = all(p['quality']['passed'] for p in pairs.values())
    payload = dict(
        schema='gs-b9-analysis-v1',
        scope='two new ON runs vs reviewed B8 OFF arms (cross-round reuse)',
        source='B8 frozen training copy; no OFF rerun, no new freeze/hash',
        speed_rule=dict(threshold=SPEED_GAIN,
                        definition='unique finite/effective GPU-completed '
                                   'optimizer invocation in W; OFF byte count '
                                   'reported separately'),
        scale_rule=dict(min=SCALE_MIN, max=SCALE_MAX, source='checkpoint n_gaussians'),
        gates={('%s_%s' % k): v for k, v in gates.items()},
        gate_source=str(NOISE),
        identity_manifest=str(FROZEN_MANIFEST),
        pairs=pairs,
        labels=dict(speed_both=speed,
                    scale_both=scale,
                    quality_both=quality,
                    overall=bool(speed and scale and quality),
                    note='Any failed criterion blocks the candidate; no gate '
                         'or scale range is relaxed.'))
    _write(args.out, payload)
    print(json.dumps({k: v for k, v in payload['labels'].items()},
                     indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
