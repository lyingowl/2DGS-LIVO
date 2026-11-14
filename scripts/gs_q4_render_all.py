#!/usr/bin/env python3
"""GS-Q4: one authorized forward-only pass over the frozen terminal map.

Loads ``terminal_002359.pth`` exactly once and renders:

* the original fixed-40 eval identities through the existing
  ``utils.terminal_eval`` camera construction, and
* every accepted training identity recovered by
  ``scripts/gs_q4_extract_inputs.py``.

No training, no continuation, no parameter change, no ROS/bag playback.  The
only GPU work is the forward render.  ``--dry-run`` is CPU-only and validates
inputs/checkpoint/identity coverage without importing the CUDA rasterizer.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

EXPECTED_CHECKPOINT_SHA256 = (
    '0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521')
EXPECTED_ITERATION = 2359
EXPECTED_N_GAUSSIANS = 68476
WORST5_ORDINALS = (32, 18, 6, 21, 33)
BANNER_NORMAL = 'world-space rend_normal | (n+1)/2 | unnormalized'
BANNER_ALPHA = 'rend_alpha | [0,1] grayscale'
PROGRESS_BINS = ((0.0, 35.0), (35.0, 70.0), (70.0, 105.0), (105.0, 140.0))


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _md5_uint8(image_np):
    arr = np.ascontiguousarray(np.asarray(image_np, dtype=np.uint8))
    return hashlib.md5(arr.tobytes()).hexdigest()


def _load_rgb_uint8(path):
    with Image.open(path) as image:
        return np.asarray(image.convert('RGB'), dtype=np.uint8)


def _camera_from_entry(entry, device='cuda'):
    """Mirror scene/__init__.py ``_make_camera`` exactly."""
    import torch
    from scene.cameras import Camera

    rgb = _load_rgb_uint8(entry['image_path'])
    md5 = _md5_uint8(rgb)
    if md5 != entry['image_md5']:
        raise ValueError('image_md5 mismatch for uid %s: %s != %s'
                         % (entry.get('uid'), md5, entry['image_md5']))
    image_tensor = torch.from_numpy(rgb.astype(np.float32) / 255.0).permute(2, 0, 1).contiguous()
    width, height = int(entry['width']), int(entry['height'])
    fx, fy = float(entry['fx']), float(entry['fy'])
    cx, cy = float(entry['cx']), float(entry['cy'])
    w2c = np.asarray(entry['w2c'], dtype=np.float32)
    cam = Camera(
        colmap_id=int(entry['uid']),
        R=w2c[:3, :3].T,
        T=w2c[:3, 3],
        FoVx=2.0 * math.atan(width / (2.0 * fx)),
        FoVy=2.0 * math.atan(height / (2.0 * fy)),
        image=image_tensor, gt_alpha_mask=None,
        image_name='%s_%06d_%s.png' % (entry['split'], int(entry['uid']),
                                       entry['image_md5'][:8]),
        uid=int(entry['uid']), data_device=device,
        intrinsics={'fx': fx, 'fy': fy, 'cx': cx, 'cy': cy,
                    'width': width, 'height': height})
    cam.frame_uid = int(entry['uid'])
    cam.image_md5 = entry['image_md5']
    cam.ts = float(entry['source_time'])
    cam.header_ts = float(entry['source_time'])
    cam.odom_header_ts = float(entry.get('odom_source_time') or 0.0)
    return cam


def _alpha_stats(alpha):
    arr = alpha.detach().float().cpu().numpy().reshape(-1)
    return dict(
        alpha_mean=float(arr.mean()),
        alpha_p10=float(np.percentile(arr, 10)),
        alpha_p50=float(np.percentile(arr, 50)),
        alpha_p90=float(np.percentile(arr, 90)),
        alpha_lt_0_5_frac=float((arr < 0.5).mean()),
    )


def _to_uint8_rgb(tensor):
    return (tensor.detach().clamp(0.0, 1.0).cpu().permute(1, 2, 0).numpy()
            * 255.0).round().astype(np.uint8)


def _save_rgb(tensor, path):
    Image.fromarray(_to_uint8_rgb(tensor)).save(path)


def _save_alpha(alpha, path, label=BANNER_ALPHA):
    arr = (alpha.detach().clamp(0.0, 1.0).cpu().numpy().reshape(
        alpha.shape[-2], alpha.shape[-1]) * 255.0).round().astype(np.uint8)
    base = Image.fromarray(arr, mode='L').convert('RGB')
    canvas = Image.new('RGB', (base.width, base.height + 14), (0, 0, 0))
    canvas.paste(base, (0, 14))
    ImageDraw.Draw(canvas).text((2, 1), label, fill=(255, 255, 255))
    canvas.save(path)


def _save_normal(normal, path, label=BANNER_NORMAL):
    vis = ((normal.detach().clamp(-1.0, 1.0).cpu().permute(1, 2, 0).numpy()
            * 0.5 + 0.5) * 255.0).round().astype(np.uint8)
    base = Image.fromarray(vis)
    canvas = Image.new('RGB', (base.width, base.height + 14), (0, 0, 0))
    canvas.paste(base, (0, 14))
    ImageDraw.Draw(canvas).text((2, 1), label, fill=(255, 255, 255))
    canvas.save(path)


def _montage(gt, rendered, alpha, normal, path, label):
    panels = [
        ('GT', _to_uint8_rgb(gt)),
        ('render', _to_uint8_rgb(rendered)),
        ('alpha [0,1]', np.repeat(
            (alpha.detach().clamp(0.0, 1.0).cpu().numpy().reshape(
                alpha.shape[-2], alpha.shape[-1]) * 255.0).round().astype(np.uint8)[:, :, None],
            3, axis=2)),
        ('normal world (n+1)/2', ((normal.detach().clamp(-1.0, 1.0).cpu().permute(
            1, 2, 0).numpy() * 0.5 + 0.5) * 255.0).round().astype(np.uint8)),
    ]
    h, w = panels[0][1].shape[:2]
    gap, bar = 4, 16
    canvas = Image.new('RGB', (w * 2 + gap, (h + bar) * 2 + gap), (32, 32, 32))
    draw = ImageDraw.Draw(canvas)
    for index, (name, arr) in enumerate(panels):
        col, row = index % 2, index // 2
        x = col * (w + gap)
        y = row * (h + bar + gap)
        canvas.paste(Image.fromarray(arr), (x, y + bar))
        draw.text((x + 2, y + 1), name, fill=(255, 255, 255))
    draw.text((2, canvas.height - 13), label, fill=(255, 255, 255))
    canvas.save(path)


def _camera_center_and_rotation(w2c):
    w2c = np.asarray(w2c, dtype=np.float64)
    rot = w2c[:3, :3]
    trans = w2c[:3, 3]
    center = -rot.T @ trans
    return center, rot


def _rotation_angle_deg(rot_a, rot_b):
    delta = rot_a.T @ rot_b
    value = (np.trace(delta) - 1.0) / 2.0
    value = min(1.0, max(-1.0, float(value)))
    return math.degrees(math.acos(value))


def _select_subset(manifest):
    """Worst-5 eval ordinals + nearest accepted train before/after each."""
    eval_by_ordinal = {int(e['ordinal']): e for e in manifest['eval']}
    train = sorted(manifest['train'], key=lambda e: (e['source_time'], e['uid']))
    times = [e['source_time'] for e in train]
    import bisect
    pairs = []
    neighbor_uids = set()
    eval_ordinals = []
    for ordinal in WORST5_ORDINALS:
        entry = eval_by_ordinal[ordinal]
        eval_ordinals.append(ordinal)
        t = entry['source_time']
        before = train[bisect.bisect_left(times, t) - 1] if bisect.bisect_left(times, t) > 0 else None
        after_index = bisect.bisect_right(times, t)
        after = train[after_index] if after_index < len(train) else None
        for side, neighbor in (('before', before), ('after', after)):
            if neighbor is None:
                pairs.append(dict(ordinal=ordinal, side=side, train_uid=None))
                continue
            neighbor_uids.add(int(neighbor['uid']))
            c_eval, r_eval = _camera_center_and_rotation(entry['w2c'])
            c_train, r_train = _camera_center_and_rotation(neighbor['w2c'])
            pairs.append(dict(
                ordinal=ordinal, side=side, train_uid=int(neighbor['uid']),
                eval_source_time=entry['source_time'],
                train_source_time=neighbor['source_time'],
                time_diff_sec=neighbor['source_time'] - entry['source_time'],
                translation_diff_m=float(np.linalg.norm(c_train - c_eval)),
                rotation_diff_deg=_rotation_angle_deg(r_eval, r_train),
                eval_progress_sec=entry['source_progress_sec'],
                train_progress_sec=neighbor['source_progress_sec'],
            ))
    return dict(worst5_ordinals=list(WORST5_ORDINALS),
                eval_ordinals=eval_ordinals,
                neighbor_train_uids=sorted(neighbor_uids),
                pairs=pairs)


def _dry_run(args, out_dir, camera_manifest):
    """CPU-only validation; never imports the CUDA rasterizer."""
    import torch

    checkpoint = Path(args.checkpoint)
    if not checkpoint.is_file():
        raise SystemExit('checkpoint missing: %s' % checkpoint)
    ckpt_sha = _sha256_file(checkpoint)
    if ckpt_sha != EXPECTED_CHECKPOINT_SHA256:
        raise SystemExit('checkpoint sha256 mismatch: %s' % ckpt_sha)
    model_args, iteration = torch.load(str(checkpoint), map_location='cpu',
                                       weights_only=False)
    n_gaussians = int(model_args[1].shape[0])
    if int(iteration) != EXPECTED_ITERATION or n_gaussians != EXPECTED_N_GAUSSIANS:
        raise SystemExit('checkpoint identity mismatch: iter=%s n=%s'
                         % (iteration, n_gaussians))

    from utils import terminal_eval as te
    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    if len(fixed['cameras']) != 40:
        raise SystemExit('fixed-40 manifest is not 40 cameras')

    errors = []
    for split in ('eval', 'train'):
        for entry in camera_manifest[split]:
            path = Path(entry['image_path'])
            if not path.is_file():
                errors.append(dict(split=split, uid=entry.get('uid'),
                                   reason='image missing'))
                continue
            md5 = _md5_uint8(_load_rgb_uint8(path))
            if md5 != entry['image_md5']:
                errors.append(dict(split=split, uid=entry.get('uid'),
                                   reason='image_md5 mismatch'))
            w2c = np.asarray(entry['w2c'], dtype=np.float64)
            if not np.isfinite(w2c).all() or abs(np.linalg.det(w2c[:3, :3])) < 0.99:
                errors.append(dict(split=split, uid=entry.get('uid'),
                                   reason='invalid SE(3) pose'))
            if int(entry['width']) != 320 or int(entry['height']) != 240:
                errors.append(dict(split=split, uid=entry.get('uid'),
                                   reason='unexpected image size'))
    subset = _select_subset(camera_manifest)
    report = dict(
        schema='gs-q4-dry-run-v1',
        checkpoint=dict(path=str(checkpoint), sha256=ckpt_sha,
                        iteration=int(iteration), n_gaussians=n_gaussians),
        fixed40=dict(path=str(Path(args.fixed40_manifest).resolve()),
                     sha256=_sha256_file(args.fixed40_manifest),
                     n=len(fixed['cameras'])),
        camera_manifest=dict(path=str(Path(args.camera_manifest).resolve()),
                             sha256=_sha256_file(args.camera_manifest),
                             eval=len(camera_manifest['eval']),
                             train=len(camera_manifest['train'])),
        subset=subset,
        errors=errors,
        ok=not errors,
    )
    (out_dir / 'dry_run.json').write_text(
        json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if not errors else 2


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--camera-manifest', required=True)
    parser.add_argument('--checkpoint', required=True)
    parser.add_argument('--fixed40-manifest', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    camera_manifest = json.loads(Path(args.camera_manifest).read_text())
    if args.dry_run:
        return _dry_run(args, out_dir, camera_manifest)
    subset_dir = out_dir / 'subset'
    subset_dir.mkdir(exist_ok=True)

    import torch
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from utils import terminal_eval as te
    from utils.loss_utils import ssim as project_ssim
    from utils.rgb_metrics import metric_record
    from gs_q1_render_quality import _args_defaults, _pipe

    checkpoint = Path(args.checkpoint)
    ckpt_sha = _sha256_file(checkpoint)
    if ckpt_sha != EXPECTED_CHECKPOINT_SHA256:
        raise SystemExit('checkpoint sha256 mismatch: %s' % ckpt_sha)
    ckpt = torch.load(str(checkpoint), map_location='cuda', weights_only=False)
    model_args, checkpoint_iteration = ckpt
    if int(checkpoint_iteration) != EXPECTED_ITERATION:
        raise SystemExit('checkpoint iteration mismatch: %s' % checkpoint_iteration)
    if int(model_args[1].shape[0]) != EXPECTED_N_GAUSSIANS:
        raise SystemExit('checkpoint Gaussian count mismatch')

    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')

    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    eval_cameras = te.build_cameras(fixed, device='cuda')
    train_cameras = [_camera_from_entry(entry, device='cuda')
                     for entry in camera_manifest['train']]

    subset = _select_subset(camera_manifest)
    subset_eval = {int(ordinal) for ordinal in subset['eval_ordinals']}
    subset_train = {int(uid) for uid in subset['neighbor_train_uids']}

    rows = []
    started = time.time()
    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'unknown'

    def _process(split, uid, ordinal, entry, cam, online_admission=''):
        t0 = time.time()
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            rendered = torch.clamp(rets['render'], 0.0, 1.0)
            gt = torch.clamp(cam.original_image.to(rendered.device), 0.0, 1.0)
            rec = metric_record(rendered, gt, mask_id='full',
                                image_md5=entry['image_md5'])
            ssim_value = float(project_ssim(rendered[None], gt[None]).item())
            alpha = rets['rend_alpha']
            stats = _alpha_stats(alpha)
            radii_positive = int((rets['radii'] > 0).sum().item())
            rgb_std = float(rendered.std().item())
            rgb_mean = float(rendered.mean().item())
            row = dict(
                split=split, uid=int(uid), ordinal=int(ordinal),
                image_md5=entry['image_md5'],
                source_time=float(entry['source_time']),
                source_progress_sec=float(entry['source_progress_sec']),
                online_admission=online_admission,
                psnr=float(rec['psnr']), ssim=ssim_value,
                mse_rgb=float(rec['mse_rgb']), sse_rgb=float(rec['sse_rgb']),
                n_elements=int(rec['n_elements']),
                radii_positive=radii_positive,
                rgb_std=rgb_std, rgb_mean=rgb_mean,
                render_ms=(time.time() - t0) * 1000.0,
                checkpoint_iteration=int(checkpoint_iteration),
                n_gaussians=int(model_args[1].shape[0]), error='',
                **stats)
        tag = '%s_%06d_%s' % (split, int(uid), entry['image_md5'][:8])
        if (split == 'eval' and int(ordinal) in subset_eval) or \
                (split == 'train' and int(uid) in subset_train):
            _save_rgb(gt, subset_dir / (tag + '_gt.png'))
            _save_rgb(rendered, subset_dir / (tag + '_render.png'))
            _save_alpha(alpha, subset_dir / (tag + '_alpha.png'))
            _save_normal(rets['rend_normal'], subset_dir / (tag + '_normal.png'))
            _montage(gt, rendered, alpha, rets['rend_normal'],
                     subset_dir / (tag + '_montage.png'), tag)
        print('[GS-Q4] %s uid=%s ordinal=%s psnr=%.6f alpha=%.4f low=%.4f radii>0=%d'
              % (split, uid, ordinal, row['psnr'], row['alpha_mean'],
                 row['alpha_lt_0_5_frac'], radii_positive), flush=True)
        return row

    for entry, cam in zip(fixed['cameras'], eval_cameras):
        ordinal = int(entry['ordinal'])
        meta = next(e for e in camera_manifest['eval']
                    if int(e['ordinal']) == ordinal)
        rows.append(_process('eval', ordinal, ordinal, meta, cam,
                             online_admission=meta.get('online_admission', '')))
    for entry, cam in zip(camera_manifest['train'], train_cameras):
        rows.append(_process('train', int(entry['uid']), -1, entry, cam))

    fields = list(rows[0].keys())
    with open(out_dir / 'per_camera.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    def _aggregate(selected):
        values = [r for r in selected if not r['error']]
        if not values:
            return dict(n=0)
        psnrs = [r['psnr'] for r in values]
        sse = sum(r['sse_rgb'] for r in values)
        n = sum(r['n_elements'] for r in values)
        return dict(
            n=len(values),
            psnr_mean=float(np.mean(psnrs)),
            psnr_median=float(np.median(psnrs)),
            psnr_min=float(np.min(psnrs)),
            psnr_max=float(np.max(psnrs)),
            psnr_pooled=float(-10.0 * math.log10(max(sse / n, 1e-12))),
            ssim_mean=float(np.mean([r['ssim'] for r in values])),
            alpha_mean=float(np.mean([r['alpha_mean'] for r in values])),
            alpha_p10_mean=float(np.mean([r['alpha_p10'] for r in values])),
            alpha_p50_mean=float(np.mean([r['alpha_p50'] for r in values])),
            alpha_p90_mean=float(np.mean([r['alpha_p90'] for r in values])),
            alpha_lt_0_5_frac_mean=float(np.mean([r['alpha_lt_0_5_frac'] for r in values])),
            radii_positive_mean=float(np.mean([r['radii_positive'] for r in values])),
            rgb_std_mean=float(np.mean([r['rgb_std'] for r in values])),
        )

    def _by_progress(selected):
        out = {}
        for lo, hi in PROGRESS_BINS:
            bucket = [r for r in selected
                      if lo <= r['source_progress_sec'] < hi
                      or (hi == 140.0 and r['source_progress_sec'] == 140.0)]
            out['%g_%g' % (lo, hi)] = _aggregate(bucket)
        return out

    eval_rows = [r for r in rows if r['split'] == 'eval']
    train_rows = [r for r in rows if r['split'] == 'train']
    summary = dict(
        schema='gs-q4-render-summary-v1',
        generated_utc=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        command=sys.argv,
        python=sys.executable,
        torch_version=torch.__version__,
        cuda_available=bool(torch.cuda.is_available()),
        gpu_name=gpu_name,
        checkpoint=dict(path=str(checkpoint), sha256=ckpt_sha,
                        iteration=int(checkpoint_iteration),
                        n_gaussians=int(model_args[1].shape[0])),
        camera_manifest=dict(path=str(Path(args.camera_manifest).resolve()),
                             sha256=_sha256_file(args.camera_manifest)),
        fixed40_manifest=dict(path=str(Path(args.fixed40_manifest).resolve()),
                              sha256=_sha256_file(args.fixed40_manifest)),
        render_settings=dict(width=320, height=240, scaling_modifier=1.0,
                             background='black', depth_ratio=0.0,
                             convert_SHs_python=False,
                             compute_cov3D_python=False,
                             sh_degree=3, device='cuda'),
        counts=dict(eval=len(eval_rows), train=len(train_rows),
                    rendered=len([r for r in rows if not r['error']]),
                    errors=len([r for r in rows if r['error']])),
        eval=_aggregate(eval_rows),
        train=_aggregate(train_rows),
        eval_by_progress=_by_progress(eval_rows),
        train_by_progress=_by_progress(train_rows),
        subset=subset,
        elapsed_sec=time.time() - started,
    )
    (out_dir / 'summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + '\n')
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
