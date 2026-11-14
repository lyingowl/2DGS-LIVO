#!/usr/bin/env python3
"""Render the frozen fixed-40 from a saved terminal checkpoint.

GS-Q1 uses this only after an online run saved the exact terminal map.  The
camera identities, pose, split and watermark come from the existing frozen
manifest; no frame is added, dropped or re-posed.  PSNR uses the same
``utils.rgb_metrics`` contract as the in-run terminal evaluation.  SSIM is the
existing project SSIM implementation on the same clamped RGB tensors.
"""
import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

from gaussian_renderer import render  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from utils import terminal_eval as te  # noqa: E402
from utils.loss_utils import ssim as project_ssim  # noqa: E402
from utils.rgb_metrics import metric_record  # noqa: E402


def _args_defaults():
    class A:
        pass

    a = A()
    # Only values read by restore/render; they do not change the loaded map.
    a.iterations = 30000
    a.position_lr_init = 1.6e-4
    a.position_lr_final = 1.6e-6
    a.position_lr_delay_mult = 0.01
    a.position_lr_max_steps = 30000
    a.feature_lr = 2.5e-3
    a.opacity_lr = 0.05
    a.scaling_lr = 5e-3
    a.rotation_lr = 1e-3
    a.percent_dense = 0.01
    a.lambda_dssim = 0.2
    a.lambda_dist = 0.0
    a.lambda_normal = 0.05
    a.opacity_cull = 0.05
    a.densification_interval = 100
    a.opacity_reset_interval = 3000
    a.densify_from_iter = 500
    a.densify_until_iter = 15000
    a.densify_grad_threshold = 2e-4
    a.merge_pre_densify_stats = False
    a.screen_prune_pre_densify_radii = False
    return a


def _pipe():
    class A:
        pass

    a = A()
    a.convert_SHs_python = False
    a.compute_cov3D_python = False
    a.debug = False
    a.depth_ratio = 0.0
    return a


def _save_rgb(tensor, path):
    arr = (torch.clamp(tensor, 0.0, 1.0).detach().cpu().permute(1, 2, 0).numpy()
           * 255.0).round().astype(np.uint8)
    Image.fromarray(arr).save(path)


def _side_by_side(gt, rendered, path, gap=6):
    a = (torch.clamp(gt, 0.0, 1.0).detach().cpu().permute(1, 2, 0).numpy()
         * 255.0).round().astype(np.uint8)
    b = (torch.clamp(rendered, 0.0, 1.0).detach().cpu().permute(1, 2, 0).numpy()
         * 255.0).round().astype(np.uint8)
    h, w, _ = a.shape
    canvas = np.full((h, w * 2 + gap, 3), 255, dtype=np.uint8)
    canvas[:, :w] = a
    canvas[:, w + gap:] = b
    Image.fromarray(canvas).save(path)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--checkpoint', required=True)
    parser.add_argument('--terminal-manifest', required=True)
    parser.add_argument('--fixed40-manifest', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--allow-partial', action='store_true',
                        help='Diagnostic only: render frames at/below the actual '
                             'watermark. Never use this output as the fixed-40 endpoint.')
    parser.add_argument('--progress-limit', type=float, default=None,
                        help='Diagnostic partial-render watermark in seconds.')
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    terminal = json.loads(Path(args.terminal_manifest).read_text())
    if terminal.get('map_mutation_failed') or terminal.get('overrun_contaminated'):
        raise SystemExit('refusing invalid terminal map')
    if (terminal.get('stop_gate_enabled') is True
            and terminal.get('stop_gate_valid') is not True):
        raise SystemExit('refusing invalid terminal stop gate')

    manifest = te.load_manifest(
        args.fixed40_manifest, frozen_manifest=te.FROZEN_MANIFEST,
        verify_images=True)
    diagnostic_only = bool(args.allow_partial)
    if not diagnostic_only:
        te.check_arm_watermark(manifest, terminal)
    else:
        limit = (float(args.progress_limit) if args.progress_limit is not None
                 else float(terminal['consumed_progress_max']))
        manifest = dict(manifest)
        manifest['cameras'] = [
            entry for entry in manifest['cameras']
            if float(entry['rgb_progress_sec']) <= limit + 1e-9
        ]
        manifest['_cameras_by_md5'] = {
            entry['image_md5']: entry for entry in manifest['cameras']
        }
        if not manifest['cameras']:
            raise SystemExit('no fixed-40 frame lies at/below the diagnostic watermark')

    ckpt = torch.load(args.checkpoint, map_location='cuda', weights_only=False)
    model_args, checkpoint_iteration = ckpt
    if int(checkpoint_iteration) != int(terminal.get('iteration')):
        raise SystemExit('checkpoint iteration %s != terminal iteration %s'
                         % (checkpoint_iteration, terminal.get('iteration')))

    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')

    cameras = te.build_cameras(manifest, device='cuda')
    rows = []
    with torch.no_grad():
        for ordinal, cam in enumerate(cameras):
            rgb = render(cam, gaussians, pipe, background,
                         scaling_modifier=1.0)['render']
            rendered = torch.clamp(rgb, 0.0, 1.0)
            gt = torch.clamp(cam.original_image.to(rendered.device), 0.0, 1.0)
            rec = metric_record(rendered, gt, mask_id='full',
                                image_md5=cam.image_md5)
            ssim_value = float(project_ssim(rendered[None], gt[None]).item())
            entry = manifest['_cameras_by_md5'][cam.image_md5]
            row = dict(
                ordinal=int(entry['ordinal']),
                frame_uid=int(cam.frame_uid),
                image_md5=cam.image_md5,
                split=str(entry.get('split', 'test')),
                psnr=float(rec['psnr']),
                ssim=ssim_value,
                mse_rgb=float(rec['mse_rgb']),
                sse_rgb=float(rec['sse_rgb']),
                n_elements=int(rec['n_elements']),
                rgb_progress_sec=float(entry['rgb_progress_sec']),
                odom_progress_sec=float(entry['odom_progress_sec']),
                checkpoint_iteration=int(checkpoint_iteration),
                terminal_map_epoch=terminal.get('map_epoch'),
                terminal_n_gaussians=terminal.get('n_gaussians'),
                terminal_snapshot_digest=terminal.get('snapshot_digest'),
            )
            rows.append(row)
            _save_rgb(gt, out_dir / ('%02d_%s_gt.png' % (row['ordinal'], row['image_md5'][:8])))
            _save_rgb(rendered, out_dir / ('%02d_%s_render.png' % (row['ordinal'], row['image_md5'][:8])))
            print('[GS-Q1] %02d %s psnr=%.6f ssim=%.6f'
                  % (row['ordinal'], row['image_md5'][:8], row['psnr'], row['ssim']),
                  flush=True)
            del rgb, rendered, gt

    rows.sort(key=lambda r: r['ordinal'])
    if not diagnostic_only and len(rows) != 40:
        raise SystemExit('fixed-40 endpoint requires 40 rows, got %d' % len(rows))
    fields = list(rows[0])
    with open(out_dir / 'per_image.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    worst = sorted(rows, key=lambda r: r['psnr'])[:5]
    for row in worst:
        entry = manifest['_cameras_by_md5'][row['image_md5']]
        with Image.open(entry['_image_path']) as im:
            gt = torch.from_numpy(
                np.asarray(im.convert('RGB'), dtype=np.float32) / 255.0
            ).permute(2, 0, 1).contiguous()
        rendered_path = out_dir / ('%02d_%s_render.png'
                                   % (row['ordinal'], row['image_md5'][:8]))
        with Image.open(rendered_path) as im:
            rendered = torch.from_numpy(
                np.asarray(im.convert('RGB'), dtype=np.float32) / 255.0
            ).permute(2, 0, 1).contiguous()
        _side_by_side(gt, rendered,
                      out_dir / ('worst_%02d_%s_compare.png'
                                 % (row['ordinal'], row['image_md5'][:8])))

    psnrs = [r['psnr'] for r in rows]
    ssims = [r['ssim'] for r in rows]
    sse = sum(r['sse_rgb'] for r in rows)
    n = sum(r['n_elements'] for r in rows)
    summary = dict(
        schema='gs-q1-quality-v1',
        n=len(rows),
        expected=40,
        diagnostic_only=diagnostic_only,
        diagnostic_progress_limit=(float(terminal['consumed_progress_max'])
                                   if diagnostic_only else None),
        endpoint=('fixed-40 full endpoint' if not diagnostic_only
                  else 'NOT the fixed-40 endpoint; partial diagnostic only'),
        checkpoint=str(Path(args.checkpoint).resolve()),
        checkpoint_iteration=int(checkpoint_iteration),
        terminal_manifest=str(Path(args.terminal_manifest).resolve()),
        fixed40_manifest=str(Path(args.fixed40_manifest).resolve()),
        fixed40_manifest_sha256=te.sha256_file(args.fixed40_manifest),
        terminal_snapshot_digest=terminal.get('snapshot_digest'),
        terminal_map_content_digest=terminal.get('map_content_digest'),
        terminal_map_epoch=terminal.get('map_epoch'),
        terminal_n_gaussians=terminal.get('n_gaussians'),
        terminal_consumed_progress_sec=terminal.get('consumed_progress_max'),
        psnr_mean=statistics.mean(psnrs),
        psnr_median=statistics.median(psnrs),
        psnr_min=min(psnrs),
        psnr_max=max(psnrs),
        psnr_pooled=-10.0 * math.log10(max(sse / n, 1e-12)),
        ssim_mean=statistics.mean(ssims),
        ssim_median=statistics.median(ssims),
        ssim_min=min(ssims),
        ssim_max=max(ssims),
        worst5=[dict(ordinal=r['ordinal'], image_md5=r['image_md5'],
                     psnr=r['psnr'], ssim=r['ssim'],
                     compare=('worst_%02d_%s_compare.png'
                              % (r['ordinal'], r['image_md5'][:8])))
                for r in worst],
        ssim_impl='utils.loss_utils.ssim (11x11, size_average=True)',
        psnr_impl='utils.rgb_metrics.metric_record (rgb_sse_v1, full image)',
    )
    (out_dir / 'summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n')
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
