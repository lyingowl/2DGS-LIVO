#!/usr/bin/env python3
"""GS-B2 / D2-A': offline continuation with the S4 *full* loss.

Starts from the frozen S4 ``terminal_002359.pth`` (unchanged identity), keeps the
68476-point topology, active SH=2, the restored Adam state, the six fixed
learning rates and the *original* 3000-step with-replacement sequence from
GS-Q6-D2.  Only one arm is produced:

* RGB loss is identical to the D2 arm A: ``0.8*L1 + 0.2*(1-SSIM)``.
* On top of it the S4 LiDAR depth term is added, executed through the
  production ``_compute_lidar_depth_loss`` body extracted with ``ast``:
  ``huber(delta=0.2)`` over ``alpha >= 0.5`` valid pixels, weight 0.1 while the
  global S4 iteration is below 3000 and 0.05 afterwards.
* ``lambda_normal`` is 0 because the S4 cfg only activates it after global
  iteration 7000 (this run ends at 5359); ``lambda_dist`` is 0.0 in the cfg.

The per-train depth maps are the exact-binding replay built by
``gs_b2_build_depth.py`` (S4 recorded cloud timestamp + w2c + intrinsics,
production projection).  Depth values are recomputed, not the saved online
tensors, and the report labels that limitation explicitly.

Evaluations at local 0, 500, ..., 3000 render all 394 train + 40 eval
identities; step 0 must reproduce Q4 / D2-A.
"""
import argparse
import ast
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

import gs_q6d_d2_offline_arms as d2  # noqa: E402

EXPECTED_CHECKPOINT_SHA256 = d2.EXPECTED_CHECKPOINT_SHA256
EXPECTED_ITERATION = d2.EXPECTED_ITERATION
EXPECTED_N_GAUSSIANS = d2.EXPECTED_N_GAUSSIANS
EXPECTED_SEQUENCE_SHA256 = (
    'ace3324b988da21569f5f3abf7a9583c46b6154ab0d4750e17cca31940d3827e')
TRAIN_SLAM = ROOT / 'train_slam.py'
DEPTH_FUNC = '_compute_lidar_depth_loss'
LAMBDA_DEPTH_EARLY = 0.1
LAMBDA_DEPTH_LATE = 0.05
LAMBDA_DEPTH_SWITCH_ITER = 3000
DEPTH_DELTA = 0.2
DEPTH_MIN_ALPHA = 0.5
ARM = 'A_prime'


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path, payload):
    Path(path).write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _extract_depth_loss(path):
    """Compile the production depth-loss consumer from ``train_slam.py``."""
    source = Path(path).read_text()
    tree = ast.parse(source)
    nodes = [node for node in tree.body
             if isinstance(node, ast.FunctionDef) and node.name == DEPTH_FUNC]
    if len(nodes) != 1:
        raise SystemExit('expected exactly one %s in %s' % (DEPTH_FUNC, path))
    segment = ast.get_source_segment(source, nodes[0])
    module_src = 'import torch\n\n' + segment + '\n'
    namespace = {}
    exec(compile(module_src, str(path) + ':ast', 'exec'), namespace)
    func_sha = hashlib.sha256(segment.encode()).hexdigest()
    return namespace[DEPTH_FUNC], func_sha


def _load_depth(depth_dir, manifest):
    depth_dir = Path(depth_dir)
    summary = json.loads((depth_dir / 'summary.json').read_text())
    rows = [json.loads(line) for line in open(depth_dir / 'per_frame.jsonl')]
    npz = np.load(depth_dir / 'depth_maps.npz')
    depths = npz['depth']
    validity = npz['valid']
    if len(rows) != len(manifest['train']) or depths.shape[0] != len(rows):
        raise SystemExit('depth frames do not cover the 394 train cameras')
    by_index = {}
    for position, row in enumerate(rows):
        index = int(row['train_index'])
        entry = manifest['train'][index]
        if row['image_md5'] != entry['image_md5']:
            raise SystemExit('depth image md5 mismatch at train_index %d' % index)
        by_index[index] = dict(
            position=position, uid=int(row['uid']),
            lidar_cloud_ts=float(row['lidar_cloud_ts']),
            lidar_depth_dt=float(row['lidar_depth_dt']),
            valid_pixels=int(row['valid_pixels']),
            depth=depths[position], valid=validity[position])
    if sorted(by_index) != list(range(len(manifest['train']))):
        raise SystemExit('depth train_index coverage is not contiguous')
    return summary, by_index


def _prepare(args):
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    checkpoint = Path(args.checkpoint)
    ckpt_sha = _sha256_file(checkpoint)
    problems = []
    if ckpt_sha != EXPECTED_CHECKPOINT_SHA256:
        problems.append('checkpoint sha256 mismatch: %s' % ckpt_sha)
    import torch
    model_args, iteration = torch.load(str(checkpoint), map_location='cpu',
                                       weights_only=False)
    if int(iteration) != EXPECTED_ITERATION:
        problems.append('checkpoint iteration %s != %s' % (iteration, EXPECTED_ITERATION))
    if int(model_args[1].shape[0]) != EXPECTED_N_GAUSSIANS:
        problems.append('checkpoint Gaussian count %s != %s'
                        % (model_args[1].shape[0], EXPECTED_N_GAUSSIANS))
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
    sequence = d2._make_sequence(int(args.steps), int(args.seed), manifest['train'])
    sequence_sha = hashlib.sha256(
        ','.join(str(r['train_index']) for r in sequence).encode()).hexdigest()
    if sequence_sha != EXPECTED_SEQUENCE_SHA256:
        problems.append('sequence sha256 mismatch: %s' % sequence_sha)
    depth_summary, depth_by_index = _load_depth(args.depth_dir, manifest)
    depth_loss_fn, depth_func_sha = _extract_depth_loss(TRAIN_SLAM)
    raw_valid = [depth_by_index[i]['valid_pixels'] for i in range(len(manifest['train']))]
    report = dict(
        schema='gs-b2-a-prime-prepare-v1',
        generated_utc=d2._utc_now(),
        checkpoint=dict(path=str(checkpoint.resolve()), sha256=ckpt_sha,
                        iteration=int(iteration), n_gaussians=int(model_args[1].shape[0]),
                        active_sh_degree_target=2),
        manifest=dict(path=str(Path(args.camera_manifest).resolve()),
                      train=len(manifest['train']), eval=len(manifest['eval'])),
        sequence=dict(n=len(sequence), seed=int(args.seed), sha256=sequence_sha,
                      expected_sha256=EXPECTED_SEQUENCE_SHA256,
                      first_two=[sequence[0]['uid'], sequence[1]['uid']],
                      last=sequence[-1]['uid']),
        depth=dict(dir=str(Path(args.depth_dir).resolve()),
                   schema=depth_summary.get('schema'),
                   frames=depth_summary.get('frames'),
                   zero_valid_frames=depth_summary.get('frames_zero_valid'),
                   valid_pixels=depth_summary.get('valid_pixels'),
                   projection_sha256=depth_summary.get('projection', {}).get('source_sha256'),
                   function_sha256=depth_summary.get('projection', {}).get('functions_sha256'),
                   loss_log_validation={k: v for k, v in
                                        depth_summary.get('loss_log_validation', {}).items()
                                        if k != 'rows'},
                   per_frame_valid_min=int(min(raw_valid)),
                   per_frame_valid_median=float(statistics.median(raw_valid)),
                   per_frame_valid_max=int(max(raw_valid))),
        depth_loss=dict(function=DEPTH_FUNC,
                        train_slam_sha256=_sha256_file(TRAIN_SLAM),
                        function_sha256=depth_func_sha,
                        delta=DEPTH_DELTA, min_alpha=DEPTH_MIN_ALPHA,
                        lambda_early=LAMBDA_DEPTH_EARLY,
                        lambda_late=LAMBDA_DEPTH_LATE,
                        switch_iter=LAMBDA_DEPTH_SWITCH_ITER,
                        lambda_normal=0.0, lambda_dist=0.0,
                        rgb='0.8*L1 + 0.2*(1-SSIM) (same as D2 arm A)'),
        config=dict(arm=ARM, steps=int(args.steps), eval_every=int(args.eval_every),
                    seed=int(args.seed), fixed_lrs=d2.FIXED_LRS,
                    topology_frozen=True, active_sh_degree=2,
                    opacity_reset='OFF', wall_limit_sec=float(args.wall_limit)),
        problems=problems, ok=not problems,
    )
    _write_json(out / 'prepare.json', report)
    _write_json(out / 'runtime_source_sha.json', dict(
        schema='gs-b2-a-prime-runtime-source-v1',
        generated_utc=d2._utc_now(),
        files={rel: _sha256_file(ROOT / rel) for rel in (
            'train_slam.py', 'scripts/gs_b2_a_prime.py',
            'scripts/gs_q6d_d2_offline_arms.py', 'scene/gaussian_model.py',
            'gaussian_renderer/__init__.py', 'utils/loss_utils.py')}))
    if problems:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2
    return 0


LOG_FIELDS = [
    'arm', 'local_step', 'global_step', 'train_index', 'uid', 'image_md5',
    'loss_total', 'loss_rgb', 'l1', 'ssim', 'loss_depth_huber',
    'lambda_depth', 'depth_raw_valid_pixels', 'depth_valid_pixels',
    'depth_skipped', 'finite_loss', 'finite_grad', 'gaussian_grad_present',
    'gaussian_updated', 'n_gaussians', 'step_sec',
    'cuda_allocated_bytes', 'cuda_reserved_bytes',
]


def _train(args, manifest, train_cameras, eval_cameras, eval_manifest, sequence,
           out_dir, depth_by_index, depth_loss_fn, q4_rows, subset_eval,
           subset_train, a_rows):
    import torch
    from gaussian_renderer import render
    from utils.loss_utils import ssim as project_ssim
    from gs_q1_render_quality import _pipe

    d2._set_seed(int(args.seed))
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    gaussians, checkpoint_iteration = d2._load_model(args)
    if int(gaussians.active_sh_degree) != 2:
        raise SystemExit('active SH is not 2 after restore')
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')

    initial_digest = d2._tensor_digest(gaussians)
    log_rows = []
    eval_summaries = []
    digest_rows = []
    depth_tensors = {}
    started = time.time()
    eval_sec = 0.0
    train_sec = 0.0

    log_stream = open(out_dir / ('train_log_%s.csv' % ARM), 'w', newline='')
    log_writer = csv.DictWriter(log_stream, fieldnames=LOG_FIELDS)
    log_writer.writeheader()

    def _eval(step):
        nonlocal eval_sec
        t0 = time.time()
        summary = d2._evaluate(ARM, step, gaussians, train_cameras, eval_cameras,
                               [float(e['header_time_sec']) for e in eval_manifest['cameras']],
                               manifest['train'], eval_manifest, None, None,
                               out_dir, q4_rows, args.save_images,
                               subset_eval, subset_train, pipe, background)
        summary['eval_sec'] = time.time() - t0
        summary['cuda'] = dict(allocated=int(torch.cuda.memory_allocated()),
                               reserved=int(torch.cuda.memory_reserved()),
                               peak_allocated=int(torch.cuda.max_memory_allocated()),
                               peak_reserved=int(torch.cuda.max_memory_reserved()))
        eval_sec += summary['eval_sec']
        eval_summaries.append(summary)
        digest = d2._tensor_digest(gaussians)
        previous = (digest_rows[-1]['gaussian_digest']['combined_sha256']
                    if digest_rows else None)
        digest_rows.append(dict(
            step=int(step), gaussian_digest=digest,
            changed_since_previous=(None if previous is None
                                    else digest['combined_sha256'] != previous)))
        return summary

    try:
        _eval(0)
        for local in range(1, int(args.steps) + 1):
            if time.time() > args._deadline:
                raise SystemExit('wall limit reached at local step %d' % local)
            seq_row = sequence[local - 1]
            index = int(seq_row['train_index'])
            cam = train_cameras[index]
            entry = manifest['train'][index]
            global_step = EXPECTED_ITERATION + local
            if index not in depth_tensors:
                rec = depth_by_index[index]
                depth_tensors[index] = torch.from_numpy(
                    np.ascontiguousarray(rec['depth'], dtype=np.float32)).cuda()
            lidar_depth = depth_tensors[index]
            t0 = time.time()
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            raw = rets['render']
            gt = cam.original_image.to(raw.device)
            l1 = (raw - gt).abs().mean()
            ssim_value = project_ssim(raw[None], gt[None])
            rgb_loss = d2.LAMBDA_L1 * l1 + d2.LAMBDA_DSSIM * (1.0 - ssim_value)
            depth_state = depth_loss_fn(
                rets['surf_depth'], lidar_depth, rets['rend_alpha'].squeeze(0),
                enabled=True, min_alpha=DEPTH_MIN_ALPHA, static_mask=None,
                delta=DEPTH_DELTA)
            lambda_depth = (LAMBDA_DEPTH_EARLY if global_step < LAMBDA_DEPTH_SWITCH_ITER
                            else LAMBDA_DEPTH_LATE)
            total_loss = rgb_loss + lambda_depth * depth_state['loss']
            total_loss.backward()

            finite_loss = bool(torch.isfinite(total_loss).item())
            grad_finite = True
            for group in gaussians.optimizer.param_groups:
                for param in group['params']:
                    if param.grad is not None and not bool(torch.isfinite(param.grad).all().item()):
                        grad_finite = False
            if not finite_loss or not grad_finite:
                raise SystemExit('non-finite loss/grad at local step %d' % local)

            vis = rets['visibility_filter']
            gaussian_grad_present = False
            for group in gaussians.optimizer.param_groups:
                for param in group['params']:
                    if param.grad is not None:
                        if param.grad.shape[0] == vis.shape[0]:
                            param.grad[~vis] = 0.0
                        gaussian_grad_present = True
            gaussians.optimizer.step()
            gaussians.optimizer.zero_grad(set_to_none=True)
            train_sec += time.time() - t0

            raw_valid = int(((lidar_depth < 1e6) & torch.isfinite(lidar_depth)).sum().item())
            row = dict(
                arm=ARM, local_step=local, global_step=global_step,
                train_index=index, uid=int(entry['uid']), image_md5=entry['image_md5'],
                loss_total=float(total_loss.detach().item()),
                loss_rgb=float(rgb_loss.detach().item()),
                l1=float(l1.detach().item()), ssim=float(ssim_value.detach().item()),
                loss_depth_huber=float(depth_state['loss'].detach().item()),
                lambda_depth=float(lambda_depth),
                depth_raw_valid_pixels=raw_valid,
                depth_valid_pixels=int(depth_state['valid_pixels']),
                depth_skipped=bool(depth_state['valid_pixels'] == 0),
                finite_loss=finite_loss, finite_grad=grad_finite,
                gaussian_grad_present=gaussian_grad_present,
                gaussian_updated=bool(gaussian_grad_present),
                n_gaussians=int(gaussians.get_xyz.shape[0]),
                step_sec=time.time() - t0,
                cuda_allocated_bytes=int(torch.cuda.memory_allocated()),
                cuda_reserved_bytes=int(torch.cuda.memory_reserved()),
            )
            log_rows.append(row)
            log_writer.writerow(row)
            if local % 50 == 0:
                log_stream.flush()
            if local % int(args.eval_every) == 0:
                _eval(local)
        del depth_tensors
        depth_tensors = {}
        if int(args.steps) % int(args.eval_every) != 0:
            _eval(int(args.steps))
    finally:
        log_stream.close()

    final_digest = d2._tensor_digest(gaussians)
    peak = dict(allocated=int(torch.cuda.max_memory_allocated()),
                reserved=int(torch.cuda.max_memory_reserved()))
    torch.save((gaussians.capture(), EXPECTED_ITERATION + len(log_rows)),
               str(out_dir / ('final_%s.pth' % ARM)))

    step0_path = out_dir / ('eval_%s_step0000.csv' % ARM)
    step0_repro = d2._compare_q4(list(csv.DictReader(open(step0_path))), q4_rows)
    a_step0 = None
    if a_rows:
        a_step0 = d2._compare_q4(list(csv.DictReader(open(step0_path))), a_rows)

    def _dist(values):
        vals = [float(v) for v in values]
        if not vals:
            return dict(n=0)
        return dict(n=len(vals), min=min(vals), median=statistics.median(vals),
                    mean=statistics.mean(vals), max=max(vals))

    per_uid = {}
    for row in log_rows:
        rec = per_uid.setdefault(int(row['uid']), dict(
            uid=int(row['uid']), attempts=0, depth_valid_total=0,
            depth_skipped=0, n_gaussians_last=None))
        rec['attempts'] += 1
        rec['depth_valid_total'] += int(row['depth_valid_pixels'])
        rec['depth_skipped'] += int(bool(row['depth_skipped']))
        rec['n_gaussians_last'] = int(row['n_gaussians'])
    with open(out_dir / ('per_camera_%s.csv' % ARM), 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            'uid', 'attempts', 'depth_valid_total', 'depth_skipped',
            'n_gaussians_last'])
        writer.writeheader()
        for uid in sorted(per_uid):
            writer.writerow(per_uid[uid])

    summary = dict(
        schema='gs-b2-a-prime-v1', arm=ARM, status='ok',
        checkpoint_iteration=int(checkpoint_iteration),
        steps_attempted=int(args.steps), steps_completed=int(len(log_rows)),
        actual_gaussian_updates=int(sum(1 for r in log_rows if r['gaussian_updated'])),
        finite_loss_steps=int(sum(1 for r in log_rows if r['finite_loss'])),
        finite_grad_steps=int(sum(1 for r in log_rows if r['finite_grad'])),
        depth_skipped_steps=int(sum(1 for r in log_rows if r['depth_skipped'])),
        depth_valid_pixels=_dist([r['depth_valid_pixels'] for r in log_rows]),
        depth_raw_valid_pixels=_dist([r['depth_raw_valid_pixels'] for r in log_rows]),
        loss_depth_huber=_dist([r['loss_depth_huber'] for r in log_rows]),
        lambda_depth_early_steps=int(sum(1 for r in log_rows
                                         if r['global_step'] < LAMBDA_DEPTH_SWITCH_ITER)),
        lambda_depth_late_steps=int(sum(1 for r in log_rows
                                        if r['global_step'] >= LAMBDA_DEPTH_SWITCH_ITER)),
        initial_gaussians=int(initial_digest['n_gaussians']),
        final_gaussians=int(final_digest['n_gaussians']),
        initial_digest=initial_digest, final_digest=final_digest,
        digest_steps=digest_rows, eval_summaries=eval_summaries,
        step0_repro_q4=step0_repro, step0_repro_d2_a=a_step0,
        train_sec=train_sec, eval_sec=eval_sec, wall_sec=time.time() - started,
        peak_gpu_bytes=peak,
        config=dict(active_sh_degree=2, fixed_lrs=d2.FIXED_LRS, seed=int(args.seed),
                    steps=int(args.steps), eval_every=int(args.eval_every),
                    lambda_l1=d2.LAMBDA_L1, lambda_dssim=d2.LAMBDA_DSSIM,
                    lambda_depth=dict(early=LAMBDA_DEPTH_EARLY,
                                      late=LAMBDA_DEPTH_LATE,
                                      switch_global_iter=LAMBDA_DEPTH_SWITCH_ITER),
                    lambda_normal=0.0, lambda_dist=0.0,
                    depth_huber_delta=DEPTH_DELTA, depth_min_alpha=DEPTH_MIN_ALPHA,
                    depth_static_mask=None,
                    opacity_reset='OFF', topology_frozen=True,
                    invisible_gradient_zeroing='online standard-Adam path'),
    )
    _write_json(out_dir / ('summary_%s.json' % ARM), summary)
    return summary


def _digest_from_checkpoint(path):
    """Same tensor digest as ``d2._tensor_digest`` but from a saved tuple."""
    import torch
    model_args, iteration = torch.load(str(path), map_location='cpu', weights_only=False)
    names = ('_xyz', '_features_dc', '_features_rest', '_scaling', '_rotation', '_opacity')
    combined = hashlib.sha256()
    out = {}
    for name, tensor in zip(names, model_args[1:]):
        value = hashlib.sha256(
            tensor.detach().cpu().contiguous().numpy().tobytes()).hexdigest()
        out[name] = value
        combined.update(value.encode())
        del tensor
    out['active_sh_degree'] = int(model_args[0])
    out['n_gaussians'] = int(model_args[1].shape[0])
    combined.update(str(out['active_sh_degree']).encode())
    combined.update(str(out['n_gaussians']).encode())
    out['combined_sha256'] = combined.hexdigest()
    out['iteration'] = int(iteration)
    return out


def _compare_eval_rows(rows, ref_rows):
    """Max |delta| between two D2-style eval CSVs on the same (split, uid)."""
    refs = {(r['split'], int(r['uid'])): r for r in ref_rows}
    max_psnr = max_ssim = max_sse = 0.0
    mismatches = []
    for row in rows:
        key = (row['split'], int(row['uid']))
        ref = refs.get(key)
        if ref is None:
            mismatches.append(dict(key=list(key), reason='missing in reference'))
            continue
        d_psnr = abs(float(row['psnr_raw']) - float(ref['psnr_raw']))
        d_ssim = abs(float(row['ssim_raw']) - float(ref['ssim_raw']))
        d_sse = abs(float(row['sse_raw']) - float(ref['sse_raw']))
        max_psnr, max_ssim, max_sse = (max(max_psnr, d_psnr),
                                       max(max_ssim, d_ssim),
                                       max(max_sse, d_sse))
        if d_psnr > 1e-6 or d_sse > 1e-4:
            mismatches.append(dict(key=list(key), d_psnr=d_psnr, d_ssim=d_ssim,
                                   d_sse=d_sse))
    return dict(max_abs_psnr=max_psnr, max_abs_ssim=max_ssim, max_abs_sse=max_sse,
                mismatch_count=len(mismatches), mismatches=mismatches[:20])


def _rebuild_summary(args, out_dir):
    """Rebuild the post-training summary from artifacts after an aggregate bug.

    Training (3000 steps) and all seven evaluations were already executed in
    this attempt; only the final aggregation crashed.  No forward is repeated
    here: per-step logs, per-eval CSVs and the saved final checkpoint are read
    back and summarised.
    """
    import torch
    q4_rows = list(csv.DictReader(open(args.q4_per_camera)))
    a_rows = (list(csv.DictReader(open(args.d2_a_eval)))
              if Path(args.d2_a_eval).is_file() else None)
    log_rows = []
    for raw in csv.DictReader(open(out_dir / ('train_log_%s.csv' % ARM))):
        row = dict(raw)
        for key in ('local_step', 'global_step', 'train_index', 'uid', 'n_gaussians',
                    'depth_raw_valid_pixels', 'depth_valid_pixels',
                    'cuda_allocated_bytes', 'cuda_reserved_bytes'):
            row[key] = int(float(row[key]))
        for key in ('loss_total', 'loss_rgb', 'l1', 'ssim', 'loss_depth_huber',
                    'lambda_depth', 'step_sec'):
            row[key] = float(row[key])
        for key in ('depth_skipped', 'finite_loss', 'finite_grad',
                    'gaussian_grad_present', 'gaussian_updated'):
            row[key] = str(row[key]).strip().lower() == 'true'
        log_rows.append(row)
    eval_summaries = []
    for path in sorted(out_dir.glob('eval_%s_step*.csv' % ARM)):
        step = int(path.stem.split('step')[-1])
        rows = list(csv.DictReader(open(path)))
        train_rows = [r for r in rows if r['split'] == 'train']
        eval_rows = [r for r in rows if r['split'] == 'eval']
        summary = dict(
            arm=ARM, step=step, n_gaussians=d2.EXPECTED_N_GAUSSIANS,
            train=d2._aggregate(train_rows, 'psnr_raw'),
            eval=d2._aggregate(eval_rows, 'psnr_raw'),
            raw={'train': d2._aggregate(train_rows, 'psnr_raw'),
                 'eval': d2._aggregate(eval_rows, 'psnr_raw')},
            eval_sec=None, rebuilt_from_csv=True)
        if step == 0:
            summary['q4_repro'] = d2._compare_q4(rows, q4_rows)
            if a_rows:
                summary['d2_a_step0_repro'] = _compare_eval_rows(rows, a_rows)
        eval_summaries.append(summary)

    final_path = out_dir / ('final_%s.pth' % ARM)
    initial_digest = _digest_from_checkpoint(args.checkpoint)
    final_digest = _digest_from_checkpoint(final_path)
    reference = None
    a_summary_path = Path(args.d2_a_eval).parent / 'summary_A.json'
    if a_summary_path.is_file():
        reference = json.loads(a_summary_path.read_text()).get('initial_digest')
    step0_rows = list(csv.DictReader(open(out_dir / ('eval_%s_step0000.csv' % ARM))))
    step0_repro = d2._compare_q4(step0_rows, q4_rows)
    a_step0 = _compare_eval_rows(step0_rows, a_rows) if a_rows else None

    def _dist(values):
        vals = [float(v) for v in values]
        if not vals:
            return dict(n=0)
        return dict(n=len(vals), min=min(vals), median=statistics.median(vals),
                    mean=statistics.mean(vals), max=max(vals))

    per_uid = {}
    for row in log_rows:
        rec = per_uid.setdefault(int(row['uid']), dict(
            uid=int(row['uid']), attempts=0, depth_valid_total=0,
            depth_skipped=0, n_gaussians_last=None))
        rec['attempts'] += 1
        rec['depth_valid_total'] += int(row['depth_valid_pixels'])
        rec['depth_skipped'] += int(bool(row['depth_skipped']))
        rec['n_gaussians_last'] = int(row['n_gaussians'])
    with open(out_dir / ('per_camera_%s.csv' % ARM), 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            'uid', 'attempts', 'depth_valid_total', 'depth_skipped',
            'n_gaussians_last'])
        writer.writeheader()
        for uid in sorted(per_uid):
            writer.writerow(per_uid[uid])

    train_sec = sum(float(r['step_sec']) for r in log_rows)
    run = json.loads((out_dir / 'run_summary.json').read_text())
    wall_bound = None
    if run.get('started_unix') and final_path.is_file():
        wall_bound = final_path.stat().st_mtime - float(run['started_unix'])
    wall_limit = float(run.get('wall_limit_sec') or args.wall_limit)
    summary = dict(
        schema='gs-b2-a-prime-v1', arm=ARM, status='ok',
        checkpoint_iteration=d2.EXPECTED_ITERATION,
        steps_attempted=int(args.steps),
        steps_completed=int(len(log_rows)),
        actual_gaussian_updates=int(sum(1 for r in log_rows if r['gaussian_updated'])),
        finite_loss_steps=int(sum(1 for r in log_rows if r['finite_loss'])),
        finite_grad_steps=int(sum(1 for r in log_rows if r['finite_grad'])),
        depth_skipped_steps=int(sum(1 for r in log_rows if r['depth_skipped'])),
        depth_valid_pixels=_dist([r['depth_valid_pixels'] for r in log_rows]),
        depth_raw_valid_pixels=_dist([r['depth_raw_valid_pixels'] for r in log_rows]),
        loss_depth_huber=_dist([r['loss_depth_huber'] for r in log_rows]),
        lambda_depth_early_steps=int(sum(1 for r in log_rows
                                         if r['global_step'] < LAMBDA_DEPTH_SWITCH_ITER)),
        lambda_depth_late_steps=int(sum(1 for r in log_rows
                                        if r['global_step'] >= LAMBDA_DEPTH_SWITCH_ITER)),
        initial_gaussians=int(initial_digest['n_gaussians']),
        final_gaussians=int(final_digest['n_gaussians']),
        initial_digest=initial_digest, final_digest=final_digest,
        initial_digest_matches_d2_a=(None if reference is None
                                     else reference['combined_sha256']
                                     == initial_digest['combined_sha256']),
        digest_steps=[dict(step=int(args.steps), gaussian_digest=final_digest,
                           changed_since_previous=None,
                           note='rebuilt from the saved final checkpoint; '
                                'intermediate digests were not persisted')],
        eval_summaries=eval_summaries,
        step0_repro_q4=step0_repro, step0_repro_d2_a=a_step0,
        train_sec=train_sec, eval_sec=None,
        wall_sec=wall_bound, wall_sec_note=(
            'lower-bound estimate: saved final checkpoint mtime minus the recorded '
            'started_unix; evaluation wall time is included, summary rebuild is not'),
        wall_limit_sec=wall_limit, wall_within_limit=(None if wall_bound is None
                                                      else wall_bound <= wall_limit),
        peak_gpu_bytes=None,
        peak_gpu_note='not persisted because the post-training summary crashed; '
                      'per-step cuda_allocated/cuda_reserved are in the train log',
        rebuilt=dict(
            reason='post-training summary crashed on a Path %-format precedence bug '
                   'after 3000 steps and all 7 evaluations had completed',
            from_artifacts=['train_log_A_prime.csv', 'eval_A_prime_step*.csv',
                            'final_A_prime.pth'],
            no_forward_repeated=True),
        config=dict(active_sh_degree=2, fixed_lrs=d2.FIXED_LRS, seed=int(args.seed),
                    steps=int(args.steps), eval_every=int(args.eval_every),
                    lambda_l1=d2.LAMBDA_L1, lambda_dssim=d2.LAMBDA_DSSIM,
                    lambda_depth=dict(early=LAMBDA_DEPTH_EARLY,
                                      late=LAMBDA_DEPTH_LATE,
                                      switch_global_iter=LAMBDA_DEPTH_SWITCH_ITER),
                    lambda_normal=0.0, lambda_dist=0.0,
                    depth_huber_delta=DEPTH_DELTA, depth_min_alpha=DEPTH_MIN_ALPHA,
                    depth_static_mask=None,
                    opacity_reset='OFF', topology_frozen=True,
                    invisible_gradient_zeroing='online standard-Adam path'),
    )
    _write_json(out_dir / ('summary_%s.json' % ARM), summary)
    run.update(status='ok_rebuilt_summary', finished_unix=time.time(),
               total_wall_sec=wall_bound,
               summary_path=str(out_dir / ('summary_%s.json' % ARM)),
               rebuilt_summary=True)
    _write_json(out_dir / 'run_summary.json', run)
    print(json.dumps({k: summary[k] for k in (
        'status', 'steps_completed', 'initial_gaussians', 'final_gaussians',
        'depth_skipped_steps', 'train_sec', 'wall_sec', 'wall_within_limit',
        'initial_digest_matches_d2_a')}, indent=2, sort_keys=True))
    return 0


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
    parser.add_argument('--d2-a-eval', default=str(
        ROOT / 'output/s6/gs_quality_speed_d/d2/attempt_20261102T023330Z/A/eval_A_step0000.csv'))
    parser.add_argument('--depth-dir', default=str(
        ROOT / 'output/s6/gs_budget_b2/a_prime/depth'))
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--steps', type=int, default=3000)
    parser.add_argument('--eval-every', type=int, default=500)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--wall-limit', type=float, default=1800.0)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--rebuild-summary', action='store_true',
                        help='Recompute summary/per_camera from artifacts of an '
                             'already-finished attempt; performs no forward/step.')
    parser.add_argument('--no-images', action='store_true')
    args = parser.parse_args(argv)
    args.save_images = not bool(args.no_images)
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.dry_run:
        return _prepare(args)
    if args.rebuild_summary:
        return _rebuild_summary(args, out_dir)

    import torch
    if not torch.cuda.is_available():
        raise SystemExit('CUDA is not available')
    if args.steps != 3000 or args.eval_every != 500:
        raise SystemExit('this task fixes steps=3000 and eval_every=500')
    if _prepare_ok(args) is not True:
        raise SystemExit('A-prime prepare problems; see prepare.json')
    started = time.time()
    args._deadline = started + float(args.wall_limit)
    manifest = json.loads(Path(args.camera_manifest).read_text())
    for index, entry in enumerate(manifest['train']):
        entry['_index'] = index
    from utils import terminal_eval as te
    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    train_cameras = [d2._camera_from_entry(e, device='cuda') for e in manifest['train']]
    eval_cameras = te.build_cameras(fixed, device='cuda')
    sequence = d2._make_sequence(int(args.steps), int(args.seed), manifest['train'])
    sequence_sha = hashlib.sha256(
        ','.join(str(r['train_index']) for r in sequence).encode()).hexdigest()
    if sequence_sha != EXPECTED_SEQUENCE_SHA256:
        raise SystemExit('sequence sha256 mismatch at A-prime run')
    with open(out_dir / 'train_sequence.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(sequence[0].keys()))
        writer.writeheader()
        writer.writerows(sequence)
    q4_rows = list(csv.DictReader(open(args.q4_per_camera)))
    a_rows = (list(csv.DictReader(open(args.d2_a_eval)))
              if Path(args.d2_a_eval).is_file() else None)
    subset = json.loads(Path(args.q4_subset).read_text())
    subset_eval = {int(o) for o in subset['worst5_ordinals']}
    subset_train = {int(e['uid']) for e in subset['train']}
    depth_summary, depth_by_index = _load_depth(args.depth_dir, manifest)
    depth_loss_fn, _sha = _extract_depth_loss(TRAIN_SLAM)

    run = dict(
        schema='gs-b2-a-prime-run-v1', generated_utc=d2._utc_now(),
        checkpoint=dict(path=str(Path(args.checkpoint).resolve()),
                        sha256=_sha256_file(args.checkpoint)),
        sequence_hash=sequence_sha, wall_limit_sec=float(args.wall_limit),
        started_unix=started)
    _write_json(out_dir / 'run_summary.json', run)
    summary = _train(args, manifest, train_cameras, eval_cameras, fixed, sequence,
                     out_dir, depth_by_index, depth_loss_fn, q4_rows, subset_eval,
                     subset_train, a_rows)
    run.update(status=summary['status'], finished_unix=time.time(),
               total_wall_sec=time.time() - started,
               summary_path=str(out_dir / ('summary_%s.json' % ARM)))
    _write_json(out_dir / 'run_summary.json', run)
    print(json.dumps({k: summary[k] for k in (
        'status', 'steps_completed', 'initial_gaussians', 'final_gaussians',
        'depth_skipped_steps', 'train_sec', 'eval_sec', 'wall_sec',
        'peak_gpu_bytes')}, indent=2, sort_keys=True))
    return 0


def _prepare_ok(args):
    status = _prepare(args)
    return True if status == 0 else False


if __name__ == '__main__':
    raise SystemExit(main())
