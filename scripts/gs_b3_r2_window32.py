#!/usr/bin/env python3
"""GS-B3 R2: A' full-loss continuation with an arrival-aware window-32 sampler.

Everything except the sampling distribution is inherited unchanged from
``scripts/gs_b2_a_prime.py`` (same S4 checkpoint, Adam state, fixed topology,
68476 points, active SH=2, six fixed LRs, full RGB + LiDAR depth loss, 3000
optimization attempts, eval at 0/500/.../3000 on 394 train + 40 eval).

Sampling is frozen before any optimisation:
  * 3000 source times are evenly spaced over [min(train source_time),
    max(train source_time)], both endpoints included.
  * At each time only frames with source_time <= that time may be sampled.
  * The candidate pool is the nearest (latest) <=32 arrived frames; uniform
    draw with one independent CPU generator seeded 0.
  * No future frame can enter, no padding/extra step is added.
"""
import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_b2_a_prime as a  # noqa: E402
import gs_q6d_d2_offline_arms as d2  # noqa: E402

ARM = 'B3_R2'
WINDOW = 32


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path, payload):
    Path(path).write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def build_window_sequence(steps, seed, train_manifest):
    """Arrival-aware nearest-32 uniform sampler; returns rows + boundary rows."""
    import torch
    times = [float(e['source_time']) for e in train_manifest]
    n = len(times)
    t_min, t_max = min(times), max(times)
    order = sorted(range(n), key=lambda i: (times[i], i))
    gen = torch.Generator(device='cpu')
    gen.manual_seed(int(seed))
    rows, boundaries = [], []
    pointer = 0
    for local in range(1, int(steps) + 1):
        if steps == 1:
            t = t_min
        else:
            t = t_min + (t_max - t_min) * (local - 1) / (int(steps) - 1)
        while pointer < n and times[order[pointer]] <= t:
            pointer += 1
        arrived = order[:pointer]
        if not arrived:
            raise SystemExit('no arrived frame at local step %d' % local)
        window = arrived[-WINDOW:]
        position = int(torch.randint(0, len(window), (1,), generator=gen).item())
        index = int(window[position])
        entry = train_manifest[index]
        rows.append(dict(
            local_step=local, global_step=d2.EXPECTED_ITERATION + local,
            train_index=index, uid=int(entry['uid']),
            source_time=float(entry['source_time']),
            source_progress_sec=float(entry.get('source_progress_sec', float('nan'))),
            image_md5=entry['image_md5'],
            sample_time=float(t), n_arrived=int(pointer),
            window_size=int(len(window)),
            window_first_index=int(window[0]), window_last_index=int(window[-1]),
            window_first_source_time=float(times[window[0]]),
            window_last_source_time=float(times[window[-1]]),
        ))
        boundaries.append(dict(
            local_step=local, sample_time=float(t), n_arrived=int(pointer),
            window_size=int(len(window)), future_excluded=bool(
                all(times[i] > t for i in order[pointer:])),
            max_arrived_time=float(times[window[-1]])))
    return rows, boundaries


def _prepare(args):
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    checkpoint = Path(args.checkpoint)
    ckpt_sha = _sha256_file(checkpoint)
    problems = []
    if ckpt_sha != d2.EXPECTED_CHECKPOINT_SHA256:
        problems.append('checkpoint sha256 mismatch: %s' % ckpt_sha)
    import torch
    model_args, iteration = torch.load(str(checkpoint), map_location='cpu',
                                       weights_only=False)
    if int(iteration) != d2.EXPECTED_ITERATION:
        problems.append('checkpoint iteration %s != %s'
                        % (iteration, d2.EXPECTED_ITERATION))
    if int(model_args[1].shape[0]) != d2.EXPECTED_N_GAUSSIANS:
        problems.append('checkpoint Gaussian count %s != %s'
                        % (model_args[1].shape[0], d2.EXPECTED_N_GAUSSIANS))
    manifest = json.loads(Path(args.camera_manifest).read_text())
    if len(manifest['train']) != d2.EXPECTED_TRAIN or len(manifest['eval']) != d2.EXPECTED_EVAL:
        problems.append('camera manifest is not 394 train + 40 eval')
    for split in ('train', 'eval'):
        for entry in manifest[split]:
            path = Path(entry['image_path'])
            if not path.is_file():
                problems.append('%s image missing %s' % (split, entry.get('uid')))
            elif d2._md5_uint8(d2._load_rgb(path)) != entry['image_md5']:
                problems.append('%s image md5 mismatch %s' % (split, entry.get('uid')))
    sequence, boundaries = build_window_sequence(int(args.steps), int(args.seed),
                                                 manifest['train'])
    seq_sha = hashlib.sha256(
        ','.join(str(r['train_index']) for r in sequence).encode()).hexdigest()
    clock_sha = hashlib.sha256(
        ','.join('%.6f' % r['sample_time'] for r in sequence).encode()).hexdigest()
    times = [float(e['source_time']) for e in manifest['train']]
    checks = dict(
        steps=len(sequence),
        first_sample_time=float(sequence[0]['sample_time']),
        last_sample_time=float(sequence[-1]['sample_time']),
        train_min_time=float(min(times)), train_max_time=float(max(times)),
        endpoints_match=bool(abs(sequence[0]['sample_time'] - min(times)) < 1e-9
                             and abs(sequence[-1]['sample_time'] - max(times)) < 1e-9),
        monotonic_sample_time=all(b['sample_time'] >= a_['sample_time']
                                  for a_, b in zip(boundaries, boundaries[1:])),
        window_le_32=all(r['window_size'] <= WINDOW for r in sequence),
        no_future=all(b['future_excluded'] for b in boundaries),
        last_window_full=bool(sequence[-1]['window_size'] == WINDOW),
        first_window_size=int(sequence[0]['window_size']),
    )
    if not all(v for k, v in checks.items()
               if k in ('endpoints_match', 'monotonic_sample_time', 'window_le_32',
                        'no_future', 'last_window_full')):
        problems.append('window-sampler CPU check failed: %s' % checks)
    depth_summary, depth_by_index = a._load_depth(args.depth_dir, manifest)
    depth_loss_fn, depth_func_sha = a._extract_depth_loss(a.TRAIN_SLAM)
    raw_valid = [depth_by_index[i]['valid_pixels'] for i in range(len(manifest['train']))]
    report = dict(
        schema='gs-b3-r2-prepare-v1',
        generated_utc=d2._utc_now(),
        sampler=dict(
            mode='arrival-aware nearest-32 uniform', window=WINDOW,
            steps=int(args.steps), seed=int(args.seed),
            timeline='3000 source times evenly spaced over train min..max, endpoints included',
            rng='independent torch.Generator(device=cpu) seeded %d' % int(args.seed),
            sequence_sha256=seq_sha, clock_sha256=clock_sha,
            first_uid=int(sequence[0]['uid']), last_uid=int(sequence[-1]['uid']),
            checks=checks),
        checkpoint=dict(path=str(checkpoint.resolve()), sha256=ckpt_sha,
                        iteration=int(iteration),
                        n_gaussians=int(model_args[1].shape[0]),
                        active_sh_degree_target=2),
        manifest=dict(path=str(Path(args.camera_manifest).resolve()),
                      train=len(manifest['train']), eval=len(manifest['eval'])),
        depth=dict(dir=str(Path(args.depth_dir).resolve()),
                   schema=depth_summary.get('schema'),
                   frames=depth_summary.get('frames'),
                   zero_valid_frames=depth_summary.get('frames_zero_valid'),
                   per_frame_valid_min=int(min(raw_valid)),
                   per_frame_valid_median=float(statistics.median(raw_valid)),
                   per_frame_valid_max=int(max(raw_valid))),
        depth_loss=dict(function=a.DEPTH_FUNC,
                        train_slam_sha256=_sha256_file(a.TRAIN_SLAM),
                        function_sha256=depth_func_sha,
                        delta=a.DEPTH_DELTA, min_alpha=a.DEPTH_MIN_ALPHA,
                        lambda_early=a.LAMBDA_DEPTH_EARLY,
                        lambda_late=a.LAMBDA_DEPTH_LATE,
                        switch_iter=a.LAMBDA_DEPTH_SWITCH_ITER,
                        lambda_normal=0.0, lambda_dist=0.0),
        config=dict(arm=ARM, steps=int(args.steps), eval_every=int(args.eval_every),
                    seed=int(args.seed), fixed_lrs=d2.FIXED_LRS,
                    topology_frozen=True, active_sh_degree=2,
                    opacity_reset='OFF', wall_limit_sec=float(args.wall_limit)),
        problems=problems, ok=not problems,
    )
    _write_json(out / 'prepare.json', report)
    _write_json(out / 'runtime_source_sha.json', dict(
        schema='gs-b3-r2-runtime-source-v1',
        generated_utc=d2._utc_now(),
        files={rel: _sha256_file(ROOT / rel) for rel in (
            'train_slam.py', 'scripts/gs_b3_r2_window32.py',
            'scripts/gs_b2_a_prime.py', 'scripts/gs_q6d_d2_offline_arms.py',
            'scene/gaussian_model.py', 'gaussian_renderer/__init__.py',
            'utils/loss_utils.py')}))
    with open(out / 'window_boundaries.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(boundaries[0].keys()))
        writer.writeheader()
        writer.writerows(boundaries)
    return report, sequence


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--checkpoint', default=str(
        ROOT / 'output/s6/gs_service_s4/main/package/attempts/'
               'attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth'))
    parser.add_argument('--camera-manifest',
                        default=str(ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json'))
    parser.add_argument('--fixed40-manifest', default=str(
        ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'))
    parser.add_argument('--q4-per-camera', default=str(
        ROOT / 'output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/per_camera.csv'))
    parser.add_argument('--q4-subset', default=str(
        ROOT / 'output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/subset/subset_pairs.json'))
    parser.add_argument('--a-prime-eval', default=str(
        ROOT / 'output/s6/gs_budget_b2/a_prime/run/eval_A_prime_step0000.csv'))
    parser.add_argument('--depth-dir', default=str(
        ROOT / 'output/s6/gs_budget_b2/a_prime/depth'))
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--steps', type=int, default=3000)
    parser.add_argument('--eval-every', type=int, default=500)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--wall-limit', type=float, default=1800.0)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--rebuild-summary', action='store_true',
                        help='Recompute the summary/per-camera from finished '
                             'artifacts; performs no forward or optimizer step.')
    parser.add_argument('--no-images', action='store_true')
    args = parser.parse_args(argv)
    args.save_images = not bool(args.no_images)
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.rebuild_summary:
        a.ARM = ARM
        args.d2_a_eval = args.a_prime_eval
        rc = a._rebuild_summary(args, out_dir)
        summary_path = out_dir / ('summary_%s.json' % ARM)
        if summary_path.is_file():
            summary = json.loads(summary_path.read_text())
            summary['schema'] = 'gs-b3-r2-v1'
            summary['sampler'] = dict(
                mode='arrival-aware nearest-32 uniform', window=WINDOW,
                steps=int(args.steps), seed=int(args.seed))
            summary['config']['sampler'] = summary['sampler']
            summary['step0_repro_a_prime'] = summary.get('step0_repro_d2_a')
            a_summary = (Path(args.a_prime_eval).parent / 'summary_A_prime.json')
            if a_summary.is_file():
                reference = json.loads(a_summary.read_text()).get('initial_digest')
                summary['initial_digest_matches_a_prime'] = bool(
                    reference and reference.get('combined_sha256')
                    == summary['initial_digest']['combined_sha256'])
            summary['rebuilt'] = dict(
                reason='post-training aggregation hit the inherited A-prime '
                       'A-eval schema check (ref["psnr"] vs psnr_raw) after all '
                       '3000 steps, 7 evaluations and the final checkpoint had '
                       'completed; the summary was rebuilt from artifacts',
                from_artifacts=['train_log_B3_R2.csv', 'eval_B3_R2_step*.csv',
                                'final_B3_R2.pth'],
                no_forward_repeated=True)
            summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
        return rc

    report, sequence = _prepare(args)
    if args.dry_run:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report['ok'] else 2
    if not report['ok']:
        raise SystemExit('R2 prepare problems; see prepare.json')
    if args.steps != 3000 or args.eval_every != 500:
        raise SystemExit('this task fixes steps=3000 and eval_every=500')
    import torch
    if not torch.cuda.is_available():
        raise SystemExit('CUDA is not available')

    started = time.time()
    args._deadline = started + float(args.wall_limit)
    manifest = json.loads(Path(args.camera_manifest).read_text())
    for index, entry in enumerate(manifest['train']):
        entry['_index'] = index
    from utils import terminal_eval as te
    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    train_cameras = [d2._camera_from_entry(e, device='cuda')
                     for e in manifest['train']]
    eval_cameras = te.build_cameras(fixed, device='cuda')
    with open(out_dir / 'train_sequence.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(sequence[0].keys()))
        writer.writeheader()
        writer.writerows(sequence)
    q4_rows = list(csv.DictReader(open(args.q4_per_camera)))
    # A' eval CSVs use psnr_raw; the inherited A-prime post-check expects the
    # Q4 per_camera schema.  Keep it out of _train and compare after training.
    a_rows = None
    a_prime_rows = (list(csv.DictReader(open(args.a_prime_eval)))
                    if Path(args.a_prime_eval).is_file() else None)
    subset = json.loads(Path(args.q4_subset).read_text())
    subset_eval = {int(o) for o in subset['worst5_ordinals']}
    subset_train = {int(e['uid']) for e in subset['train']}
    depth_summary, depth_by_index = a._load_depth(args.depth_dir, manifest)
    depth_loss_fn, _sha = a._extract_depth_loss(a.TRAIN_SLAM)

    run = dict(
        schema='gs-b3-r2-run-v1', generated_utc=d2._utc_now(),
        checkpoint=dict(path=str(Path(args.checkpoint).resolve()),
                        sha256=_sha256_file(args.checkpoint)),
        sequence_hash=report['sampler']['sequence_sha256'],
        clock_hash=report['sampler']['clock_sha256'],
        window=WINDOW, wall_limit_sec=float(args.wall_limit),
        started_unix=started)
    _write_json(out_dir / 'run_summary.json', run)

    a.ARM = ARM
    summary = a._train(args, manifest, train_cameras, eval_cameras, fixed,
                       sequence, out_dir, depth_by_index, depth_loss_fn,
                       q4_rows, subset_eval, subset_train, a_rows)
    if a_prime_rows:
        summary['step0_repro_a_prime'] = a._compare_eval_rows(
            list(csv.DictReader(open(out_dir / ('eval_%s_step0000.csv' % ARM)))),
            a_prime_rows)
        summary['sampler'] = dict(
            mode='arrival-aware nearest-32 uniform', window=WINDOW,
            steps=int(args.steps), seed=int(args.seed),
            sequence_sha256=report['sampler']['sequence_sha256'])
        _write_json(out_dir / ('summary_%s.json' % ARM), summary)
    run.update(status=summary['status'], finished_unix=time.time(),
               total_wall_sec=time.time() - started,
               summary_path=str(out_dir / ('summary_%s.json' % ARM)))
    _write_json(out_dir / 'run_summary.json', run)
    print(json.dumps({k: summary[k] for k in (
        'status', 'steps_completed', 'initial_gaussians', 'final_gaussians',
        'depth_skipped_steps', 'train_sec', 'eval_sec', 'wall_sec',
        'peak_gpu_bytes')}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
