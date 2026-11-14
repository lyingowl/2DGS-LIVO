#!/usr/bin/env python3
"""CROSS-C1 endpoint evaluation: 40 frozen test cameras, no masks, no hash.

Loads the terminal checkpoint from the single authorized attempt, renders the
40 pre-declared fixed cameras, and reports full-frame per-image PSNR and SSIM
with the no-hash bridge in ``cross_sequence.score``.  Float renders are kept as
``.npy``; PNGs and uniform GT/render/diff panels are for inspection only.
"""
import argparse
import csv
import json
import math
import os
import sys
import time

import numpy as np
import torch


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--frozen-repo', required=True)
    parser.add_argument('--checkpoint', required=True)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--gt-dir', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--background', choices=('black', 'white'), default='black')
    args = parser.parse_args(argv)

    sys.path.insert(0, args.frozen_repo)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    sys.path.insert(0, os.path.join(args.frozen_repo, 'scripts'))
    from gaussian_renderer import render
    from scene.cameras import Camera
    from scene.gaussian_model import GaussianModel
    from gs_q1_render_quality import _args_defaults, _pipe
    from cross_sequence import score
    from PIL import Image

    manifest = json.load(open(args.manifest))
    cameras = manifest['cameras']
    if len(cameras) != 40:
        raise SystemExit('expected 40 cameras, got %d' % len(cameras))
    K = manifest['calibration']
    out = args.out_dir
    os.makedirs(os.path.join(out, 'renders'), exist_ok=True)
    os.makedirs(os.path.join(out, 'panels'), exist_ok=True)

    model_args, iteration = torch.load(args.checkpoint, map_location='cuda',
                                       weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    bg = torch.tensor([1.0, 1.0, 1.0] if args.background == 'white' else [0.0, 0.0, 0.0],
                      device='cuda')

    rows = []
    started = time.time()
    for cam_entry in cameras:
        ordinal = int(cam_entry['fixed_ordinal'])
        gt_u8 = np.load(os.path.join(args.gt_dir, 'fixed_%02d.npy' % ordinal))
        gt = torch.from_numpy(gt_u8.astype(np.float32) / 255.0).permute(2, 0, 1).cuda()
        w2c = np.asarray(cam_entry['w2c'], dtype=np.float32)
        cam = Camera(
            colmap_id=ordinal, R=w2c[:3, :3].T, T=w2c[:3, 3],
            FoVx=2 * math.atan(float(cam_entry['width']) / (2 * float(cam_entry['fx']))),
            FoVy=2 * math.atan(float(cam_entry['height']) / (2 * float(cam_entry['fy']))),
            image=gt, gt_alpha_mask=None,
            image_name='fixed_%02d' % ordinal, uid=ordinal,
            intrinsics={k: float(cam_entry[k]) for k in
                        ('fx', 'fy', 'cx', 'cy', 'width', 'height')},
            data_device='cuda')
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, bg, scaling_modifier=1.0)
        rendered = torch.clamp(rets['render'].detach().float(), 0.0, 1.0)
        rec = score.image_psnr(rendered, gt)
        ssim = score.image_ssim(rendered, gt)
        diff = (gt - rendered).abs()
        np.save(os.path.join(out, 'renders', 'fixed_%02d.npy' % ordinal),
                rendered.cpu().permute(1, 2, 0).numpy().astype(np.float32))
        r_u8 = (rendered.cpu().permute(1, 2, 0).numpy() * 255.0).round().astype(np.uint8)
        g_u8 = (gt.cpu().permute(1, 2, 0).numpy() * 255.0).round().astype(np.uint8)
        d_u8 = (diff.cpu().permute(1, 2, 0).numpy() * 255.0).round().astype(np.uint8)
        Image.fromarray(r_u8).save(os.path.join(out, 'renders', 'fixed_%02d.png' % ordinal))
        Image.fromarray(d_u8).save(os.path.join(out, 'renders', 'fixed_%02d_diff.png' % ordinal))
        rows.append(dict(
            fixed_ordinal=ordinal,
            frame_index=int(cam_entry['frame_index']),
            record_index=int(cam_entry['record_index']),
            source_ns=int(cam_entry['source_ns']),
            source_header_sec=float(cam_entry['source_header_sec']),
            bag_progress_sec=float(cam_entry['bag_progress_sec']),
            psnr=rec['psnr'], sse_rgb=rec['sse_rgb'], n_elements=rec['n_elements'],
            mse=rec['mse'], ssim=ssim))
        del cam, gt, rendered, diff
    torch.cuda.synchronize()

    summary = score.summarize(rows)
    # uniform representative panels: 8 equally spaced fixed ordinals
    reps = np.linspace(0, len(rows) - 1, 8)
    reps = sorted(set(np.floor(reps + 0.5).astype(int).tolist()))
    for idx in reps:
        row = rows[idx]
        ordinal = row['fixed_ordinal']
        g_u8 = (np.load(os.path.join(args.gt_dir, 'fixed_%02d.npy' % ordinal)))
        r = np.load(os.path.join(out, 'renders', 'fixed_%02d.npy' % ordinal))
        r_u8 = (np.clip(r, 0, 1) * 255.0).round().astype(np.uint8)
        d_u8 = np.abs(g_u8.astype(np.int16) - r_u8.astype(np.int16)).astype(np.uint8)
        h, w, _ = g_u8.shape
        canvas = np.full((h, w * 3 + 12, 3), 255, dtype=np.uint8)
        canvas[:, :w] = g_u8
        canvas[:, w + 6:2 * w + 6] = r_u8
        canvas[:, 2 * w + 12:] = d_u8
        Image.fromarray(canvas).save(os.path.join(
            out, 'panels', 'rep_%02d_fixed_%02d_GT_render_diff.png' % (idx, ordinal)))

    with open(os.path.join(out, 'per_image.csv'), 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    payload = {
        'schema': 'cross-c1-endpoint-eval-v1',
        'checkpoint': os.path.abspath(args.checkpoint),
        'iteration': int(iteration),
        'n_gaussians': int(gaussians.get_xyz.shape[0]),
        'background': args.background,
        'mask': 'none (full frame; Occlusion01 has no frozen legal ROI in this round)',
        'scoring': 'clamp[0,1]; per-image all-element RGB MSE->PSNR; mean over 40; project SSIM',
        'no_hash': 'cross_sequence.score (metric_record not called)',
        'fixed40': summary,
        'per_image': rows,
        'elapsed_sec': time.time() - started,
        'cuda_max_memory_allocated_mb': float(torch.cuda.max_memory_allocated() / 2**20),
        'representative_ordinals': [rows[i]['fixed_ordinal'] for i in reps],
    }
    with open(os.path.join(out, 'summary.json'), 'w') as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'iteration': payload['iteration'],
                      'n_gaussians': payload['n_gaussians'],
                      'fixed40': summary, 'elapsed_sec': payload['elapsed_sec'],
                      'cuda_max_memory_allocated_mb': payload['cuda_max_memory_allocated_mb']},
                     indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
