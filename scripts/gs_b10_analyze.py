#!/usr/bin/env python3
"""GS-B10 read-only analysis: two new ON runs vs reviewed B8 OFF arms.

Cross-round reuse is explicit: OFF W/quality/events/config come from the B8
analysis/endpoint files produced by the four-arm B8 round; this script does not
rerun or rehash OFF.  ON is measured with the same frozen B8 test source.

Compared with GS-B9 this only moves the maintenance node (opacity reset and
size prune) from 3000 to 4800 and widens the approved scale ceiling to 180000.
B10-B9 deltas are reported as cross-round references, never as a formal gate.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_b5_analyze as b5  # noqa: E402
import gs_b8_analyze as b8  # noqa: E402
import gs_b9_analyze as b9  # noqa: E402

B8_ROOT = ROOT / 'output/s6/gs_host_b8'
B8_ANALYSIS = B8_ROOT / 'analysis/b8_analysis.json'
B8_OFF = b9.B8_OFF
B9_ON = {
    0: (ROOT / 'output/s6/gs_host_b9/runs/seed0_on/attempts/'
        'attempt_20261104T012116Z_b9_s0_on',
        ROOT / 'output/s6/gs_host_b9/runs/seed0_on/endpoint_eval'),
    1: (ROOT / 'output/s6/gs_host_b9/runs/seed1_on/attempts/'
        'attempt_20261104T012116Z_b9_s1_on',
        ROOT / 'output/s6/gs_host_b9/runs/seed1_on/endpoint_eval'),
}
FROZEN_MANIFEST = ROOT / 'output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json'
NOISE = ROOT / 'output/s6/gs_budget_b4/noise/b4_noise_gate.json'
SPEED_GAIN = 0.35
SCALE_MIN, SCALE_MAX = 120000, 180000
LAST_SEG = (105.0, 140.0)


def _load(path):
    return json.loads(Path(path).read_text())


def _write(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _last_segment(row):
    progress = row.get('source_progress_sec')
    if progress is None:
        return False
    return LAST_SEG[0] <= float(progress) < LAST_SEG[1]


def _updates(rows):
    return b8._dist([int(r['common_updates']) for r in rows])


def _update_budget(per_frame):
    rows = per_frame['rows']
    whole = rows
    window = [r for r in rows if r['in_window']]
    last_whole = [r for r in rows if _last_segment(r)]
    last_window = [r for r in last_whole if r['in_window']]
    return dict(
        denominator='actual accepted train frames, zero-update frames kept',
        all_train_whole_run=_updates(whole),
        all_train_in_W=_updates(window),
        last_seg_105_140_whole_run=_updates(last_whole),
        last_seg_105_140_in_W=_updates(last_window),
        window_definition='ready+5s to min(deadline, run_end, measurement_stop)',
        progress_definition=str(LAST_SEG) + ' seconds of source progress')


def _int_or_none(value):
    return int(value) if value not in ('', None) else None


def _maintenance(run_dir, terminal_iteration):
    prune = Path(run_dir) / 'model/prune_log.csv'
    rows = list(csv.DictReader(open(prune))) if prune.exists() else []
    densify = [r for r in rows if r.get('kind') == 'densify_and_prune']
    reset = [r for r in rows if r.get('kind') == 'opacity_reset']
    size_rows = [r for r in densify
                 if str(r.get('size_threshold') or '') == '20']
    around = [dict(iteration=int(r['iteration']),
                   kind=r.get('kind'),
                   n_before=_int_or_none(r.get('n_before')),
                   n_clone=_int_or_none(r.get('n_clone')),
                   n_split=_int_or_none(r.get('n_split')),
                   n_prune_opacity=_int_or_none(r.get('n_prune_opacity')),
                   n_prune_screen=_int_or_none(r.get('n_prune_screen')),
                   n_prune_world=_int_or_none(r.get('n_prune_world')),
                   n_prune_union=_int_or_none(r.get('n_prune_union')),
                   n_after=_int_or_none(r.get('n_after')),
                   size_threshold=r.get('size_threshold'))
              for r in rows if 2880 <= int(r['iteration']) <= 3120]
    return dict(
        densify_iterations=[int(r['iteration']) for r in densify],
        densify_triggers=len(densify),
        size_prune_iterations=[int(r['iteration']) for r in size_rows],
        opacity_reset_iterations=[int(r['iteration']) for r in reset],
        opacity_prunes_per_densify=[
            dict(iteration=int(r['iteration']),
                 n_prune_opacity=int(r['n_prune_opacity']),
                 n_prune_world=int(r['n_prune_world']))
            for r in densify],
        no_reset_at_3000=bool(not any(int(r['iteration']) == 3000
                                      for r in reset)),
        no_size_prune_at_3040=bool(not any(int(r['iteration']) == 3040
                                           for r in size_rows)),
        reached_4800=bool(any(int(r['iteration']) >= 4800 for r in rows)),
        terminal_iteration=int(terminal_iteration),
        steps_to_configured_reset=4800 - int(terminal_iteration),
        steps_to_configured_size_prune=4800 - int(terminal_iteration),
        rows_2880_3120=around,
        note=('Routine densify opacity-cull pruning continues; only the '
              'scheduled opacity reset and the world/size prune are deferred.'))


def _peak(run_dir):
    fps = Path(run_dir) / 'model/fps_log.csv'
    points = []
    if fps.exists():
        for row in csv.DictReader(open(fps)):
            if row.get('points') not in ('', None):
                points.append((int(row['iteration']), float(row['points'])))
    prune = Path(run_dir) / 'model/prune_log.csv'
    after = []
    if prune.exists():
        for row in csv.DictReader(open(prune)):
            if row.get('n_after') not in ('', None):
                after.append((int(row['iteration']), int(row['n_after'])))
    return dict(
        fps_log_max=(max(points, key=lambda x: x[1]) if points else None),
        prune_log_n_after_max=(max(after, key=lambda x: x[1]) if after else None),
        definition='sampled fps_log points / prune_log n_after; endpoint '
                   'checkpoint count is reported separately and is the gate')


def _arm(seed, attempt, eval_dir):
    attempt = Path(attempt).resolve()
    run_dir = b9._run_dir(attempt)
    arm = b9._arm(seed, attempt, eval_dir)
    arm['maintenance'] = _maintenance(
        run_dir, arm['eval_summary']['checkpoint']['iteration'])
    arm['peak'] = _peak(run_dir)
    arm['update_budget'] = _update_budget(arm['per_frame'])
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
                         m['verdict'] == 'regression'
                         for m in metrics.values())),
                     absolute_means=dict(ON=b9._absolute(on['eval_summary']),
                                         OFF=b9._absolute(off['eval_summary'])),
                     tail43_diagnostic=tail43),
        coverage=dict(ON=b9._coverage(on['per_frame']),
                      OFF=b9._coverage(off['per_frame'])),
        ON=on, OFF=off,
        paired_rows=comparison['paired_rows'],
    )


def _reference_delta(name, on, other, gates):
    """Descriptive paired deltas against another ON arm; not an acceptance gate."""
    comparison = b5._compare(name, on['_eval_rows'],
                             other['_eval_by_key'], gates)
    sets = {}
    for set_name in ('fixed40', 'last_train_98'):
        sets[set_name] = {}
        for metric in ('psnr', 'ssim'):
            payload = comparison['sets'][set_name][metric]
            sets[set_name][metric] = dict(
                mean_delta=payload['mean'], n=comparison['sets'][set_name]['n'],
                improved=payload['improved'], declined=payload['declined'],
                gate_2s=gates.get((set_name, metric)),
                context_verdict=b8._classify(
                    payload['mean'], gates.get((set_name, metric))))
    return dict(
        comparison=name, role='cross-round reference, not an acceptance gate',
        sets=sets,
        absolute_means=dict(A=b9._absolute(on['eval_summary']),
                            B=b9._absolute(other['eval_summary'])))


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
        off['cfg'] = _load(b9._run_dir(B8_OFF[seed]) / 'model/slam_cfg.json')
        off['densify'] = b9._densify_stats(b9._run_dir(B8_OFF[seed]))
        off['identity'] = b9._source_identity(B8_OFF[seed])
        off['runtime_source_sha'] = _load(B8_OFF[seed] / 'runtime_source_sha.json')
        off['commands'] = _load(B8_OFF[seed] / 'commands.json')
        off['scale_n'] = None
        on = _arm(seed, on_attempt, on_eval)
        pair = _pair(seed, on, off, gates)

        # B10 ON vs the B9 ON of the same seed (cross-round reference only).
        b9_attempt, b9_eval = B9_ON[seed]
        b9_on = _arm(seed, b9_attempt, b9_eval)
        pair['b10_minus_b9'] = _reference_delta(
            'B10_ON_minus_B9_ON', on, b9_on, gates)

        for arm in (on, off):
            arm.pop('_eval_rows', None)
            arm.pop('_eval_by_key', None)
        b9_on.pop('_eval_rows', None)
        b9_on.pop('_eval_by_key', None)
        pair['source_hash_equal'] = bool(
            on['runtime_source_sha']['files'] == off['runtime_source_sha']['files'])
        pair['source_hash_equal_vs_b9'] = bool(
            on['runtime_source_sha']['files'] == b9_on['runtime_source_sha']['files'])
        pair['config_diff'] = b9._control_diff(on['cfg'], off['cfg'])
        pair['config_diff_core'] = b9._core_diff(on['cfg'], off['cfg'])
        pair['config_diff_vs_b9'] = b9._core_diff(on['cfg'], b9_on['cfg'])
        pair['b9_reference'] = b9_on
        pairs['seed%d' % seed] = pair

    speed = all(p['speed']['passed'] for p in pairs.values())
    scale = all(p['scale']['passed'] for p in pairs.values())
    quality = all(p['quality']['passed'] for p in pairs.values())
    payload = dict(
        schema='gs-b10-analysis-v1',
        scope='two new ON runs vs reviewed B8 OFF arms (cross-round reuse)',
        source='B8 frozen training copy; no OFF rerun, no new freeze/hash',
        intervention=dict(
            densification_interval=160,
            opacity_reset_interval=4800,
            size_prune_from_iter=4800,
            opacity_reset_value=0.10,
            jointly_deferred='opacity reset and size/world prune moved together; '
                             'single-item causality is not separated'),
        speed_rule=dict(threshold=SPEED_GAIN,
                        definition='unique finite/effective GPU-completed '
                                   'optimizer invocation in W; OFF byte count '
                                   'reported separately'),
        scale_rule=dict(min=SCALE_MIN, max=SCALE_MAX,
                        source='terminal checkpoint n_gaussians; ceiling '
                               'widened to 180000 by this round approval'),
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
