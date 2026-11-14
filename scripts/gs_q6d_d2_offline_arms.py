#!/usr/bin/env python3
"""GS-Q6-D2: one offline job, A/B/C continuation from the frozen S4 map.

All three arms restore the *same* ``terminal_002359.pth`` (Gaussian tensors and
Adam state), use active SH=2, fixed checkpoint learning rates, opacity reset
OFF, seed 0 and the same pre-generated 394-frame with-replacement sequence.

Loss is RGB only::

    0.8 * L1(render, gt) + 0.2 * (1 - SSIM(render, gt))

A: topology frozen (no densify/prune).
B: A + the original online densify/prune call schedule (global 2359+step,
   every 100, gradient threshold 2e-4, opacity cull 0.05, extent 1.0,
   size threshold 20 after global iteration 3000).
C: B + per-train-camera learnable 3x3 matrix and 3-vector, initialised to
   I/0, Adam LR 1e-3, regulariser 1e-3*(mean((M-I)^2)+mean(b^2)).  The first
   source-time train camera is fixed at I/0 as the gauge anchor.

Evaluations at local 0, 500, ..., 3000 render all 394 train + 40 eval
identities.  C reports both raw and exposure-corrected metrics; eval exposure
is interpolated between neighbouring train cameras by source time and never
calibrated on evaluation GT.

This is an RGB fitting diagnostic, not a reproduction of the online budget or
an upper bound on the online trainer.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

EXPECTED_CHECKPOINT_SHA256 = (
    '0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521')
EXPECTED_ITERATION = 2359
EXPECTED_N_GAUSSIANS = 68476
EXPECTED_TRAIN = 394
EXPECTED_EVAL = 40
FIXED_LRS = {
    'xyz': 0.0005569591207353325,
    'f_dc': 0.0025,
    'f_rest': 0.000125,
    'opacity': 0.05,
    'scaling': 0.005,
    'rotation': 0.001,
}
LAMBDA_L1 = 0.8
LAMBDA_DSSIM = 0.2
S4_EXTENT = 1.0
DENSIFY_GRAD_THRESHOLD = 0.0002
OPACITY_CULL = 0.05
DENSIFY_FROM_ITER = 500
DENSIFY_UNTIL_ITER = 15000
DENSIFY_INTERVAL = 100
SIZE_PRUNE_FROM_ITER = 3000
SIZE_THRESHOLD = 20
EXPOSURE_LR = 0.001
EXPOSURE_REG = 0.001
ARMS = ('A', 'B', 'C')


class ArmFailure(RuntimeError):
    pass


def _utc_now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path, payload):
    Path(path).write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _load_rgb(path):
    from PIL import Image
    with Image.open(path) as image:
        return np.asarray(image.convert('RGB'), dtype=np.uint8)


def _md5_uint8(arr):
    return hashlib.md5(np.ascontiguousarray(arr, dtype=np.uint8).tobytes()).hexdigest()


def _camera_from_entry(entry, device='cuda'):
    from gs_q4_render_all import _camera_from_entry as build
    return build(entry, device=device)


def _load_cameras(args):
    import torch
    from utils import terminal_eval as te
    manifest = json.loads(Path(args.camera_manifest).read_text())
    if len(manifest['train']) != EXPECTED_TRAIN or len(manifest['eval']) != EXPECTED_EVAL:
        raise SystemExit('camera manifest is not 394 train + 40 eval')
    train_cameras = [_camera_from_entry(e, device='cuda') for e in manifest['train']]
    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    eval_cameras = te.build_cameras(fixed, device='cuda')
    if len(eval_cameras) != EXPECTED_EVAL:
        raise SystemExit('fixed-40 manifest did not build 40 cameras')
    return manifest, train_cameras, eval_cameras, fixed


def _load_model(args):
    import torch
    from scene.gaussian_model import GaussianModel
    from gs_q1_render_quality import _args_defaults
    checkpoint = Path(args.checkpoint)
    ckpt = torch.load(str(checkpoint), map_location='cuda', weights_only=False)
    model_args, iteration = ckpt
    if int(iteration) != EXPECTED_ITERATION:
        raise SystemExit('checkpoint iteration mismatch')
    if int(model_args[1].shape[0]) != EXPECTED_N_GAUSSIANS:
        raise SystemExit('checkpoint Gaussian count mismatch')
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    gaussians.active_sh_degree = 2
    if int(gaussians.active_sh_degree) != 2:
        raise SystemExit('active SH is not 2')
    for group in gaussians.optimizer.param_groups:
        group['lr'] = FIXED_LRS[group['name']]
    return gaussians, int(iteration)


def _tensor_digest(gaussians):
    names = ('_xyz', '_features_dc', '_features_rest', '_scaling', '_rotation', '_opacity')
    combined = hashlib.sha256()
    out = {}
    for name in names:
        tensor = getattr(gaussians, name).detach().to(device='cpu', copy=True).contiguous()
        value = hashlib.sha256(tensor.numpy().tobytes()).hexdigest()
        out[name] = value
        combined.update(value.encode())
        del tensor
    out['active_sh_degree'] = int(gaussians.active_sh_degree)
    out['n_gaussians'] = int(gaussians.get_xyz.shape[0])
    combined.update(str(out['active_sh_degree']).encode())
    combined.update(str(out['n_gaussians']).encode())
    out['combined_sha256'] = combined.hexdigest()
    return out


def _set_seed(seed):
    import random
    import torch
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _make_sequence(steps, seed, train_manifest):
    import torch
    gen = torch.Generator(device='cpu')
    gen.manual_seed(int(seed))
    indices = torch.randint(0, EXPECTED_TRAIN, (int(steps),), generator=gen).tolist()
    rows = []
    for local, index in enumerate(indices, start=1):
        entry = train_manifest[index]
        rows.append(dict(local_step=local, global_step=EXPECTED_ITERATION + local,
                         train_index=int(index), uid=int(entry['uid']),
                         source_time=float(entry['source_time']),
                         image_md5=entry['image_md5']))
    return rows


def _metric_row(raw, gt, *, split, uid, ordinal, entry, arm, step,
                corrected=None, exposure=None):
    import torch
    from utils.rgb_metrics import metric_record
    from utils.loss_utils import ssim as project_ssim
    raw_c = torch.clamp(raw, 0.0, 1.0)
    gt_c = torch.clamp(gt, 0.0, 1.0)
    rec = metric_record(raw_c, gt_c, mask_id='full', image_md5=entry['image_md5'])
    row = dict(
        arm=arm, step=int(step), split=split, uid=int(uid), ordinal=int(ordinal),
        image_md5=entry['image_md5'],
        source_time=float(entry.get('source_time', entry.get('header_time_sec', 0.0))),
        psnr_raw=float(rec['psnr']), ssim_raw=float(project_ssim(raw_c[None], gt_c[None]).item()),
        mse_raw=float(rec['mse_rgb']), sse_raw=float(rec['sse_rgb']),
        n_elements=int(rec['n_elements']),
    )
    if corrected is not None:
        corr_c = torch.clamp(corrected, 0.0, 1.0)
        rec_c = metric_record(corr_c, gt_c, mask_id='full', image_md5=entry['image_md5'])
        row.update(
            psnr_corrected=float(rec_c['psnr']),
            ssim_corrected=float(project_ssim(corr_c[None], gt_c[None]).item()),
            mse_corrected=float(rec_c['mse_rgb']),
            sse_corrected=float(rec_c['sse_rgb']),
        )
        if exposure is not None:
            row.update(exposure_left_uid=int(exposure['left_uid']),
                       exposure_right_uid=int(exposure['right_uid']),
                       exposure_weight=float(exposure['weight']),
                       exposure_source=str(exposure['source']))
    else:
        row.update(psnr_corrected='', ssim_corrected='', mse_corrected='', sse_corrected='',
                   exposure_left_uid='', exposure_right_uid='', exposure_weight='',
                   exposure_source='')
    return row


def _aggregate(rows, value_key, sse_key='sse_raw', ssim_key='ssim_raw'):
    vals = [float(r[value_key]) for r in rows
            if r.get(value_key) not in ('', None) and math.isfinite(float(r[value_key]))]
    sse = sum(float(r[sse_key]) for r in rows if r.get(sse_key) not in ('', None))
    n = sum(int(r['n_elements']) for r in rows)
    out = {
        'n_frames': len(rows),
        'n_valid': len(vals),
        'psnr_mean': statistics.mean(vals) if vals else None,
        'psnr_median': statistics.median(vals) if vals else None,
        'psnr_min': min(vals) if vals else None,
        'psnr_max': max(vals) if vals else None,
        'psnr_pooled': -10.0 * math.log10(max(sse / n, 1e-12)) if n else None,
    }
    if ssim_key in rows[0]:
        ssim_vals = [float(r[ssim_key]) for r in rows
                     if r.get(ssim_key) not in ('', None)]
        out['ssim_mean'] = statistics.mean(ssim_vals) if ssim_vals else None
    return out


def _save_panel(path, gt, raw, corrected=None):
    from PIL import Image
    gt_np = (gt.detach().clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
    raw_np = (raw.detach().clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
    panels = [gt_np, raw_np]
    if corrected is not None:
        corr_np = (corrected.detach().clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
        panels.append(corr_np)
    h = gt_np.shape[0]
    canvas = np.full((h, sum(p.shape[1] for p in panels) + 4 * (len(panels) - 1), 3), 255, np.uint8)
    x = 0
    for panel in panels:
        canvas[:, x:x + panel.shape[1]] = panel
        x += panel.shape[1] + 4
    Image.fromarray(canvas).save(path)


class ExposureTable:
    """Per-train-camera 3x3 + 3 exposure parameters; first train camera fixed."""

    def __init__(self, train_manifest, device='cuda'):
        import torch
        self.device = device
        self.train_manifest = train_manifest
        self.anchor_index = 0  # manifest train is source-time sorted
        self.matrices = []
        self.biases = []
        self.optimizers = []
        self.identity = torch.eye(3, device=device)
        for index in range(len(train_manifest)):
            if index == self.anchor_index:
                self.matrices.append(torch.eye(3, device=device))
                self.biases.append(torch.zeros(3, device=device))
                self.optimizers.append(None)
            else:
                matrix = torch.nn.Parameter(torch.eye(3, device=device))
                bias = torch.nn.Parameter(torch.zeros(3, device=device))
                self.matrices.append(matrix)
                self.biases.append(bias)
                self.optimizers.append(torch.optim.Adam([matrix, bias], lr=EXPOSURE_LR))

    def get(self, index):
        return self.matrices[index], self.biases[index]

    def apply(self, index, render):
        import torch
        matrix, bias = self.get(index)
        return torch.einsum('ij,jhw->ihw', matrix, render) + bias[:, None, None]

    def regularizer(self, index):
        import torch
        if index == self.anchor_index:
            return self.matrices[index].new_zeros(())
        matrix, bias = self.get(index)
        return EXPOSURE_REG * (torch.mean((matrix - self.identity) ** 2)
                               + torch.mean(bias ** 2))

    def step(self, index):
        opt = self.optimizers[index]
        if opt is not None:
            opt.step()
            opt.zero_grad(set_to_none=True)

    def zero_grad(self, index):
        opt = self.optimizers[index]
        if opt is not None:
            opt.zero_grad(set_to_none=True)

    def norms(self):
        import torch
        if len(self.matrices) == 1:
            return dict(m_minus_i_mean=0.0, m_minus_i_max=0.0, b_mean=0.0, b_max=0.0,
                        anchor_index=0)
        mats = torch.stack([m.detach() for m in self.matrices], dim=0)
        biases = torch.stack([b.detach() for b in self.biases], dim=0)
        mi = (mats - self.identity[None]).reshape(len(self.matrices), -1)
        return dict(
            m_minus_i_mean=float(mi.norm(dim=1).mean()),
            m_minus_i_max=float(mi.norm(dim=1).max()),
            b_mean=float(biases.norm(dim=1).mean()),
            b_max=float(biases.norm(dim=1).max()),
            anchor_index=int(self.anchor_index),
        )

    def save(self, path):
        import torch
        torch.save(dict(
            anchor_index=int(self.anchor_index),
            matrices=[m.detach().cpu() for m in self.matrices],
            biases=[b.detach().cpu() for b in self.biases],
        ), str(path))


def _eval_exposure(table, eval_times, train_manifest):
    """Build (M,b,association) for the 40 fixed eval cameras by source time."""
    times = [float(e['source_time']) for e in train_manifest]
    assoc = []
    for ordinal, t in enumerate(eval_times):
        t = float(t)
        if t <= times[0]:
            left = right = 0
            w = 0.0
        elif t >= times[-1]:
            left = right = len(times) - 1
            w = 0.0
        else:
            import bisect
            right = bisect.bisect_left(times, t)
            if right < len(times) and abs(times[right] - t) < 1e-12:
                left = right
                w = 0.0
            else:
                left = right - 1
                w = (t - times[left]) / (times[right] - times[left])
        assoc.append(dict(
            ordinal=ordinal, t=t, left_index=left, right_index=right, weight=w,
            left_uid=int(train_manifest[left]['uid']),
            right_uid=int(train_manifest[right]['uid']),
            source=('left' if left == right else 'interpolated'),
        ))
    return assoc


def _apply_interpolated(table, assoc_entry, render):
    import torch
    left, right, w = assoc_entry['left_index'], assoc_entry['right_index'], assoc_entry['weight']
    m0, b0 = table.get(left)
    if left == right:
        matrix, bias = m0, b0
    else:
        m1, b1 = table.get(right)
        matrix = (1.0 - w) * m0 + w * m1
        bias = (1.0 - w) * b0 + w * b1
    return torch.einsum('ij,jhw->ihw', matrix, render) + bias[:, None, None]


def _evaluate(arm, step, gaussians, train_cameras, eval_cameras, eval_times,
              train_manifest, eval_manifest, table, exposure_assoc, out_dir,
              q4_rows, save_images, subset_eval, subset_train, pipe, background):
    import torch
    from gaussian_renderer import render
    rows = []
    images_dir = out_dir / 'images'
    images_dir.mkdir(exist_ok=True)
    for entry, cam in zip(train_manifest, train_cameras):
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            raw = rets['render']
            gt = cam.original_image.to(raw.device)
            corrected = None
            exposure = None
            if arm == 'C':
                # Train cameras use their own exposure; the anchor stays I/0.
                corrected = table.apply(int(entry['_index']), raw)
                exposure = dict(left_uid=int(entry['uid']), right_uid=int(entry['uid']),
                                weight=1.0, source='own')
            row = _metric_row(raw, gt, split='train', uid=int(entry['uid']),
                              ordinal=-1, entry=entry, arm=arm, step=step,
                              corrected=corrected, exposure=exposure)
        rows.append(row)
        if save_images and step in (0, 3000) and int(entry['uid']) in subset_train:
            tag = 'step%04d_%s_train_%06d_%s' % (step, arm, int(entry['uid']), entry['image_md5'][:8])
            _save_panel(images_dir / (tag + '.png'), gt, raw, corrected)
    for ordinal, (entry, cam) in enumerate(zip(eval_manifest['cameras'], eval_cameras)):
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            raw = rets['render']
            gt = cam.original_image.to(raw.device)
            corrected = None
            exposure = None
            if arm == 'C':
                assoc = exposure_assoc[ordinal]
                corrected = _apply_interpolated(table, assoc, raw)
                exposure = dict(left_uid=assoc['left_uid'], right_uid=assoc['right_uid'],
                                weight=assoc['weight'], source=assoc['source'])
            row = _metric_row(raw, gt, split='eval', uid=ordinal, ordinal=ordinal,
                              entry=entry, arm=arm, step=step, corrected=corrected,
                              exposure=exposure)
        rows.append(row)
        if save_images and step in (0, 3000) and ordinal in subset_eval:
            tag = 'step%04d_%s_eval_%06d_%s' % (step, arm, ordinal, entry['image_md5'][:8])
            _save_panel(images_dir / (tag + '.png'), gt, raw, corrected)
    fields = list(rows[0].keys())
    path = out_dir / ('eval_%s_step%04d.csv' % (arm, step))
    with open(path, 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    train_rows = [r for r in rows if r['split'] == 'train']
    eval_rows = [r for r in rows if r['split'] == 'eval']
    summary = dict(
        arm=arm, step=int(step), n_gaussians=int(gaussians.get_xyz.shape[0]),
        train=_aggregate(train_rows, 'psnr_raw'),
        eval=_aggregate(eval_rows, 'psnr_raw'),
        raw={'train': _aggregate(train_rows, 'psnr_raw'), 'eval': _aggregate(eval_rows, 'psnr_raw')},
    )
    if arm == 'C':
        summary['corrected'] = {
            'train': _aggregate(train_rows, 'psnr_corrected'),
            'eval': _aggregate(eval_rows, 'psnr_corrected'),
        }
        summary['exposure_norms'] = table.norms()
    if step == 0:
        summary['q4_repro'] = _compare_q4(rows, q4_rows)
    return summary


def _compare_q4(rows, q4_rows):
    q4 = {(r['split'], int(r['uid'])): r for r in q4_rows}
    max_psnr = 0.0
    max_ssim = 0.0
    max_sse = 0.0
    mismatches = []
    for row in rows:
        key = (row['split'], int(row['uid']))
        ref = q4.get(key)
        if ref is None:
            mismatches.append(dict(key=key, reason='missing in Q4'))
            continue
        d_psnr = abs(float(row['psnr_raw']) - float(ref['psnr']))
        d_ssim = abs(float(row['ssim_raw']) - float(ref['ssim']))
        d_sse = abs(float(row['sse_raw']) - float(ref['sse_rgb']))
        max_psnr = max(max_psnr, d_psnr)
        max_ssim = max(max_ssim, d_ssim)
        max_sse = max(max_sse, d_sse)
        if d_psnr > 1e-6 or d_sse > 1e-4:
            mismatches.append(dict(key=key, d_psnr=d_psnr, d_ssim=d_ssim, d_sse=d_sse))
    return dict(max_abs_psnr=max_psnr, max_abs_ssim=max_ssim, max_abs_sse=max_sse,
                mismatch_count=len(mismatches), mismatches=mismatches[:20])


LOG_FIELDS = [
    'arm', 'local_step', 'global_step', 'train_index', 'uid', 'image_md5',
    'loss', 'l1', 'ssim', 'exposure_reg', 'finite_loss', 'finite_grad',
    'gaussian_grad_present', 'gaussian_updated', 'exposure_updated',
    'n_gaussians', 'step_sec', 'topology_event',
]
TOPO_FIELDS = [
    'arm', 'local_step', 'global_step', 'size_threshold', 'n_before',
    'n_clone', 'n_split', 'n_split_parents', 'n_prune_opacity',
    'n_prune_screen', 'n_prune_world', 'n_prune_union', 'n_after',
    'op_p5_before', 'op_p50_before', 'op_p95_before',
    'op_p5_after', 'op_p50_after', 'op_p95_after',
]


def _train_arm(arm, args, manifest, train_cameras, eval_cameras, eval_manifest,
               sequence, out_dir, deadline, q4_rows, subset_eval, subset_train):
    import torch
    from gaussian_renderer import render
    from utils.loss_utils import ssim as project_ssim
    from gs_q1_render_quality import _pipe

    _set_seed(int(args.seed))
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    gaussians, checkpoint_iteration = _load_model(args)
    if int(gaussians.active_sh_degree) != 2:
        raise ArmFailure('active SH is not 2 after restore')
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')
    table = ExposureTable(manifest['train']) if arm == 'C' else None
    eval_times = [float(e['header_time_sec']) for e in eval_manifest['cameras']]
    exposure_assoc = _eval_exposure(table, eval_times, manifest['train']) if arm == 'C' else None
    if arm == 'C':
        with open(out_dir / 'eval_exposure_association.csv', 'w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(exposure_assoc[0].keys()))
            writer.writeheader()
            writer.writerows(exposure_assoc)

    initial_digest = _tensor_digest(gaussians)
    log_rows = []
    topology_rows = []
    eval_summaries = []
    digest_rows = []
    arm_started = time.time()
    eval_sec = 0.0
    train_sec = 0.0

    log_stream = open(out_dir / ('train_log_%s.csv' % arm), 'w', newline='')
    log_writer = csv.DictWriter(log_stream, fieldnames=LOG_FIELDS)
    log_writer.writeheader()
    topo_stream = open(out_dir / ('topology_%s.csv' % arm), 'w', newline='')
    topo_writer = csv.DictWriter(topo_stream, fieldnames=TOPO_FIELDS)
    topo_writer.writeheader()

    def _eval(step):
        nonlocal eval_sec
        t0 = time.time()
        summary = _evaluate(arm, step, gaussians, train_cameras, eval_cameras,
                            eval_times, manifest['train'], eval_manifest, table,
                            exposure_assoc, out_dir, q4_rows, args.save_images,
                            subset_eval, subset_train, pipe, background)
        summary['eval_sec'] = time.time() - t0
        eval_sec += summary['eval_sec']
        eval_summaries.append(summary)
        digest = _tensor_digest(gaussians)
        previous = (digest_rows[-1]['gaussian_digest']['combined_sha256']
                    if digest_rows else None)
        digest_rows.append(dict(
            step=int(step), gaussian_digest=digest,
            changed_since_previous=(None if previous is None
                                    else digest['combined_sha256'] != previous),
            exposure_norms=(table.norms() if arm == 'C' else None),
        ))
        return summary

    try:
        _eval(0)
        if time.time() > deadline:
            raise ArmFailure('wall limit reached before training')

        for local in range(1, int(args.steps) + 1):
            if time.time() > deadline:
                raise ArmFailure('wall limit reached at local step %d' % local)
            seq_row = sequence[local - 1]
            index = int(seq_row['train_index'])
            cam = train_cameras[index]
            entry = manifest['train'][index]
            global_step = EXPECTED_ITERATION + local
            t0 = time.time()
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            raw = rets['render']
            gt = cam.original_image.to(raw.device)
            corrected = None
            reg = None
            if arm == 'C':
                corrected = table.apply(index, raw)
                reg = table.regularizer(index)
                pred = corrected
            else:
                pred = raw
            l1 = (pred - gt).abs().mean()
            ssim_value = project_ssim(pred[None], gt[None])
            loss = LAMBDA_L1 * l1 + LAMBDA_DSSIM * (1.0 - ssim_value)
            if reg is not None:
                loss = loss + reg
            loss.backward()

            finite_loss = bool(torch.isfinite(loss).item())
            grad_finite = True
            for group in gaussians.optimizer.param_groups:
                for param in group['params']:
                    if param.grad is not None and not bool(torch.isfinite(param.grad).all().item()):
                        grad_finite = False
            if arm == 'C' and table.optimizers[index] is not None:
                for param in (table.matrices[index], table.biases[index]):
                    if param.grad is not None and not bool(torch.isfinite(param.grad).all().item()):
                        grad_finite = False
            if not finite_loss or not grad_finite:
                raise ArmFailure('non-finite loss/grad at local step %d (loss_finite=%s grad_finite=%s)'
                                 % (local, finite_loss, grad_finite))

            topology_event = None
            if arm in ('B', 'C'):
                vis = rets['visibility_filter']
                radii = rets['radii']
                if global_step < DENSIFY_UNTIL_ITER:
                    gaussians.max_radii2D[vis] = torch.max(
                        gaussians.max_radii2D[vis], radii[vis])
                    gaussians.add_densification_stats(rets['viewspace_points'], vis)
                    if (global_step > DENSIFY_FROM_ITER
                            and global_step % DENSIFY_INTERVAL == 0):
                        size_threshold = (SIZE_THRESHOLD
                                          if global_step > SIZE_PRUNE_FROM_ITER else None)
                        stats = gaussians.densify_and_prune(
                            DENSIFY_GRAD_THRESHOLD, OPACITY_CULL, S4_EXTENT,
                            size_threshold)
                        topology_event = dict(
                            arm=arm, local_step=local, global_step=global_step,
                            size_threshold=size_threshold, **stats)
                        topology_rows.append(topology_event)
                        topo_writer.writerow(topology_event)
                        topo_stream.flush()

            # Match the online standard-Adam path: invisible points get zero grad.
            vis = rets['visibility_filter']
            gaussian_grad_present = False
            for group in gaussians.optimizer.param_groups:
                for param in group['params']:
                    if param.grad is not None:
                        if param.grad.shape[0] == vis.shape[0]:
                            param.grad[~vis] = 0.0
                        gaussian_grad_present = True
            gaussians.optimizer.step()
            exposure_updated = False
            if arm == 'C' and table.optimizers[index] is not None:
                table.step(index)
                exposure_updated = True
            gaussians.optimizer.zero_grad(set_to_none=True)
            if arm == 'C' and table.optimizers[index] is not None:
                table.zero_grad(index)
            train_sec += time.time() - t0

            row = dict(
                arm=arm, local_step=local, global_step=global_step,
                train_index=index, uid=int(entry['uid']), image_md5=entry['image_md5'],
                loss=float(loss.detach().item()), l1=float(l1.detach().item()),
                ssim=float(ssim_value.detach().item()),
                exposure_reg=(float(reg.detach().item()) if reg is not None else 0.0),
                finite_loss=finite_loss, finite_grad=grad_finite,
                gaussian_grad_present=gaussian_grad_present,
                gaussian_updated=bool(gaussian_grad_present),
                exposure_updated=exposure_updated,
                n_gaussians=int(gaussians.get_xyz.shape[0]),
                step_sec=time.time() - t0,
                topology_event=bool(topology_event is not None),
            )
            log_rows.append(row)
            log_writer.writerow(row)
            if local % 50 == 0:
                log_stream.flush()

            if local % int(args.eval_every) == 0:
                _eval(local)

        if int(args.steps) % int(args.eval_every) != 0:
            _eval(int(args.steps))
    except Exception as exc:
        log_stream.close()
        topo_stream.close()
        try:
            torch.save((gaussians.capture(), EXPECTED_ITERATION + len(log_rows)),
                       str(out_dir / ('partial_%s.pth' % arm)))
            if arm == 'C':
                table.save(out_dir / 'exposure_C_partial.pt')
        except Exception:
            pass
        _write_json(out_dir / ('failure_%s.json' % arm), dict(
            schema='gs-q6d-d2-arm-failure-v1', arm=arm,
            completed_steps=len(log_rows), attempted_steps=int(args.steps),
            error='%s: %s' % (type(exc).__name__, exc),
            train_sec=train_sec, eval_sec=eval_sec,
            wall_sec=time.time() - arm_started,
            n_gaussians=int(gaussians.get_xyz.shape[0]),
        ))
        raise
    log_stream.close()
    topo_stream.close()

    final_digest = _tensor_digest(gaussians)
    peak_mem = int(torch.cuda.max_memory_allocated())
    model_args = gaussians.capture()
    torch.save((model_args, EXPECTED_ITERATION + int(args.steps)),
               str(out_dir / ('final_%s.pth' % arm)))
    if arm == 'C':
        table.save(out_dir / 'exposure_C.pt')

    per_camera = {}
    for row in log_rows:
        rec = per_camera.setdefault(int(row['train_index']), dict(
            uid=int(row['uid']), attempts=0, gaussian_updates=0,
            exposure_updates=0, n_gaussians_first=None, n_gaussians_last=None))
        rec['attempts'] += 1
        rec['gaussian_updates'] += int(bool(row['gaussian_updated']))
        rec['exposure_updates'] += int(bool(row['exposure_updated']))
        if rec['n_gaussians_first'] is None:
            rec['n_gaussians_first'] = int(row['n_gaussians'])
        rec['n_gaussians_last'] = int(row['n_gaussians'])
    with open(out_dir / ('per_camera_%s.csv' % arm), 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            'train_index', 'uid', 'attempts', 'gaussian_updates',
            'exposure_updates', 'n_gaussians_first', 'n_gaussians_last'])
        writer.writeheader()
        for index in sorted(per_camera):
            writer.writerow(dict(train_index=index, **per_camera[index]))

    summary = dict(
        arm=arm, status='ok', checkpoint_iteration=int(checkpoint_iteration),
        steps_attempted=int(args.steps), steps_completed=int(len(log_rows)),
        actual_gaussian_updates=int(sum(1 for r in log_rows if r['gaussian_updated'])),
        actual_exposure_updates=int(sum(1 for r in log_rows if r['exposure_updated'])),
        finite_loss_steps=int(sum(1 for r in log_rows if r['finite_loss'])),
        finite_grad_steps=int(sum(1 for r in log_rows if r['finite_grad'])),
        topology_events=int(len(topology_rows)),
        initial_gaussians=int(initial_digest['n_gaussians']),
        final_gaussians=int(final_digest['n_gaussians']),
        initial_digest=initial_digest, final_digest=final_digest,
        digest_steps=digest_rows,
        eval_summaries=eval_summaries,
        per_camera=per_camera,
        train_sec=train_sec, eval_sec=eval_sec, wall_sec=time.time() - arm_started,
        peak_gpu_bytes=peak_mem,
        exposure_norms_final=(table.norms() if arm == 'C' else None),
        config=dict(
            active_sh_degree=2, fixed_lrs=FIXED_LRS, seed=int(args.seed),
            steps=int(args.steps), eval_every=int(args.eval_every),
            lambda_l1=LAMBDA_L1, lambda_dssim=LAMBDA_DSSIM,
            opacity_reset='OFF', densify=(arm in ('B', 'C')),
            densify_from_iter=DENSIFY_FROM_ITER,
            densify_until_iter=DENSIFY_UNTIL_ITER,
            densification_interval=DENSIFY_INTERVAL,
            densify_grad_threshold=DENSIFY_GRAD_THRESHOLD,
            opacity_cull=OPACITY_CULL, extent=S4_EXTENT,
            size_prune_from_iter=SIZE_PRUNE_FROM_ITER,
            size_threshold=SIZE_THRESHOLD,
            invisible_gradient_zeroing='online standard-Adam path',
            exposure=dict(enabled=(arm == 'C'), lr=EXPOSURE_LR,
                          regularization=EXPOSURE_REG,
                          anchor_index=0,
                          eval_interpolation='adjacent train source_time; clamp outside'),
        ),
    )
    _write_json(out_dir / ('summary_%s.json' % arm), summary)
    del gaussians
    del table
    torch.cuda.empty_cache()
    return summary


def _dry_run(args, out_dir):
    checkpoint = Path(args.checkpoint)
    ckpt_sha = _sha256_file(checkpoint)
    if ckpt_sha != EXPECTED_CHECKPOINT_SHA256:
        raise SystemExit('checkpoint sha256 mismatch: %s' % ckpt_sha)
    import torch
    model_args, iteration = torch.load(str(checkpoint), map_location='cpu',
                                       weights_only=False)
    if int(iteration) != EXPECTED_ITERATION or int(model_args[1].shape[0]) != EXPECTED_N_GAUSSIANS:
        raise SystemExit('checkpoint identity mismatch')
    manifest = json.loads(Path(args.camera_manifest).read_text())
    problems = []
    if len(manifest['train']) != EXPECTED_TRAIN or len(manifest['eval']) != EXPECTED_EVAL:
        problems.append('manifest counts')
    for split in ('train', 'eval'):
        for entry in manifest[split]:
            path = Path(entry['image_path'])
            if not path.is_file():
                problems.append('%s image missing %s' % (split, entry.get('uid')))
                continue
            if _md5_uint8(_load_rgb(path)) != entry['image_md5']:
                problems.append('%s image md5 mismatch %s' % (split, entry.get('uid')))
    fixed = json.loads(Path(args.fixed40_manifest).read_text())
    if len(fixed.get('cameras', [])) != EXPECTED_EVAL:
        problems.append('fixed40 manifest count')
    sequence = _make_sequence(int(args.steps), int(args.seed), manifest['train'])
    report = dict(
        schema='gs-q6d-d2-dry-run-v1', generated_utc=_utc_now(),
        checkpoint=dict(path=str(checkpoint), sha256=ckpt_sha,
                        iteration=int(iteration), n_gaussians=int(model_args[1].shape[0]),
                        active_sh_degree=int(model_args[0])),
        manifest=dict(path=str(Path(args.camera_manifest).resolve()),
                      train=len(manifest['train']), eval=len(manifest['eval'])),
        fixed40=dict(path=str(Path(args.fixed40_manifest).resolve()),
                     n=len(fixed.get('cameras', []))),
        sequence=dict(n=len(sequence), seed=int(args.seed),
                      first=[sequence[0]['uid'], sequence[1]['uid']],
                      last=sequence[-1]['uid'],
                      hash=hashlib.sha256(
                          ','.join(str(r['train_index']) for r in sequence).encode()).hexdigest()),
        config=dict(steps=int(args.steps), eval_every=int(args.eval_every),
                    fixed_lrs=FIXED_LRS, extent=S4_EXTENT,
                    densify_from_iter=DENSIFY_FROM_ITER,
                    densify_until_iter=DENSIFY_UNTIL_ITER,
                    densification_interval=DENSIFY_INTERVAL,
                    densify_grad_threshold=DENSIFY_GRAD_THRESHOLD,
                    opacity_cull=OPACITY_CULL,
                    size_prune_from_iter=SIZE_PRUNE_FROM_ITER,
                    size_threshold=SIZE_THRESHOLD,
                    opacity_reset='OFF', arms=list(ARMS)),
        problems=problems, ok=not problems,
    )
    _write_json(out_dir / 'dry_run.json', report)
    if problems:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2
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
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--steps', type=int, default=3000)
    parser.add_argument('--eval-every', type=int, default=500)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--wall-limit', type=float, default=3600.0)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--no-images', action='store_true')
    parser.add_argument('--arms', default='A,B,C')
    args = parser.parse_args(argv)
    args.save_images = not bool(args.no_images)
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.dry_run:
        return _dry_run(args, out_dir)

    import torch
    if not torch.cuda.is_available():
        raise SystemExit('CUDA is not available')
    if args.steps != 3000 or args.eval_every != 500:
        raise SystemExit('this task fixes steps=3000 and eval_every=500')
    started = time.time()
    deadline = started + float(args.wall_limit)
    manifest, train_cameras, eval_cameras, fixed = _load_cameras(args)
    for index, entry in enumerate(manifest['train']):
        entry['_index'] = index
    eval_manifest = fixed
    sequence = _make_sequence(int(args.steps), int(args.seed), manifest['train'])
    with open(out_dir / 'train_sequence.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(sequence[0].keys()))
        writer.writeheader()
        writer.writerows(sequence)
    q4_rows = list(csv.DictReader(open(args.q4_per_camera)))
    subset = json.loads(Path(args.q4_subset).read_text())
    subset_eval = {int(o) for o in subset['worst5_ordinals']}
    subset_train = {int(e['uid']) for e in subset['train']}

    run_summary = dict(
        schema='gs-q6d-d2-v1', generated_utc=_utc_now(),
        checkpoint=dict(path=str(Path(args.checkpoint).resolve()),
                        sha256=_sha256_file(args.checkpoint)),
        wall_limit_sec=float(args.wall_limit), seed=int(args.seed),
        sequence_hash=hashlib.sha256(
            ','.join(str(r['train_index']) for r in sequence).encode()).hexdigest(),
        arms_requested=[a for a in args.arms.split(',') if a],
        arm_results={}, errors={}, total_wall_sec=None,
    )
    for arm in run_summary['arms_requested']:
        if arm not in ARMS:
            raise SystemExit('unknown arm %s' % arm)
        if time.time() > deadline:
            run_summary['errors'][arm] = 'wall limit reached before arm start'
            continue
        arm_dir = out_dir / arm
        arm_dir.mkdir(exist_ok=True)
        try:
            result = _train_arm(arm, args, manifest, train_cameras, eval_cameras,
                                eval_manifest, sequence, arm_dir, deadline,
                                q4_rows, subset_eval, subset_train)
            run_summary['arm_results'][arm] = result
        except torch.cuda.OutOfMemoryError as exc:
            run_summary['errors'][arm] = 'OOM: %s' % exc
            torch.cuda.empty_cache()
        except ArmFailure as exc:
            run_summary['errors'][arm] = str(exc)
            torch.cuda.empty_cache()
        except Exception as exc:
            run_summary['errors'][arm] = '%s: %s' % (type(exc).__name__, exc)
            torch.cuda.empty_cache()
        _write_json(out_dir / 'run_summary.json', run_summary)
    run_summary['total_wall_sec'] = time.time() - started
    _write_json(out_dir / 'run_summary.json', run_summary)
    print(json.dumps(run_summary, indent=2, sort_keys=True))
    return 0 if not run_summary['errors'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
