"""T3-4 (plan.md §9.5): post-hoc dynamic-mask extraction at a fixed checkpoint.

Single-model + post-hoc extraction protocol (user-confirmed 2026-09-01):
  1. Train one model on the D-01 slice (kf150-299) with the frozen S1.1 CLI
     (1000 iters, 320x240).  Funnel flags are observation-only in stage 3 (no
     --exclude_dynamic_from_rgb_loss), so mask ablation does not change training.
  2. At the iter-1000 checkpoint, re-render every user-annotated frame and
     recompute the masks with the *same* training-time functions:
       S3.1 residual-only : _build_residual_dynamic_mask(residual_map)
       S3.2 depth-only    : _build_depth_dynamic_mask(surf_depth, lidar_depth)
       S3.3 combined (AND): residual & depth
  3. Save each mask as grayscale PNG and run t3_eval_mask.py against the
     labelme reference masks.

Requires CUDA (renders the checkpoint).  Usage:
  python scripts/t3_extract_masks.py \
      --model_dir output/S3_D01_train/iter1000/model \
      --labels output/stage3_annotation/frames \
      --out_dir output/stage3_eval/s3_masks \
      --iteration 1000
"""
import argparse
import json
import os
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np
import torch

import train_slam as ts


def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def load_keyframe_record(kf_dir, kf):
    d = np.load(os.path.join(kf_dir, f'{kf:06d}.npz'), allow_pickle=True)
    rec = {k: d[k] for k in d.files}
    return rec


def build_camera(kf_dir, kf):
    from replay_bridge import _keyframe_to_camera
    rec = load_keyframe_record(kf_dir, kf)
    cam = _keyframe_to_camera(rec, cam_id=0, replay_index=kf)
    cam.image = torch.from_numpy(
        np.asarray(rec['image'], dtype=np.float32) / 255.0).permute(2, 0, 1).cuda()
    return cam


def extract_for_frame(gaussians, cam, pipe, bg,
                      residual_q, residual_dilate, residual_abs,
                      depth_thr, depth_min_alpha, depth_dilate,
                      depth_source='single_frame', mf_integrator=None,
                      mono_aligner=None):
    from gaussian_renderer import render
    with torch.no_grad():
        out = render(cam, gaussians, pipe, bg)
    render_img = out['render']
    gt = cam.image
    residual_map = torch.mean(torch.abs(render_img - gt), dim=0)
    # S3.1 residual-only mask (same call as train_slam main loop)
    res_mask, res_thr = ts._build_residual_dynamic_mask(
        residual_map, residual_q, residual_dilate, residual_abs)
    # S3.2 depth-only mask (needs surf_depth + time-gated lidar_depth)
    surf_depth = out['surf_depth'].squeeze(0)
    lidar_depth = getattr(cam, 'lidar_depth', None)
    if depth_source == 'multiframe_integrated' and mf_integrator is not None:
        # C-Y2/C-Y4: replace sparse single-frame LiDAR projection with the
        # multi-frame integrated depth (coverage >= 20%, plan §9.13).
        mf_depth, mf_nc, mf_np = mf_integrator.integrate(
            float(getattr(cam, 'ts', 0.0)), ts._camera_w2c(cam),
            float(cam.fx), float(cam.fy), float(cam.cx), float(cam.cy),
            int(surf_depth.shape[0]), int(surf_depth.shape[1]))
        if torch.isfinite(mf_depth).any():
            lidar_depth = mf_depth
    if depth_source == 'monocular' and mono_aligner is not None:
        # C-Y2-b/C-Y2-d (plan §9.14): dense monocular depth metric-aligned to
        # the frame's single-frame sparse LiDAR. Replaces the gate depth input
        # only; back-projection / depth loss stay on the original LiDAR path.
        mono_aligner_info = {}
        img_rgb = (gt.permute(1, 2, 0).cpu().numpy() * 255.0).astype(np.uint8)
        m_depth, mono_aligner_info = mono_aligner.align_frame(
            img_rgb, getattr(cam, 'lidar_depth', None).cpu().numpy()
            if getattr(cam, 'lidar_depth', None) is not None else None,
            float(cam.fx), float(cam.fy), float(cam.cx), float(cam.cy))
        if mono_aligner_info.get('gate_pass'):
            lidar_depth = torch.from_numpy(m_depth).cuda()
    depth_valid = torch.zeros(residual_map.shape, dtype=torch.bool, device=residual_map.device)
    depth_mask = torch.zeros(residual_map.shape, dtype=torch.bool, device=residual_map.device)
    if lidar_depth is not None:
        if depth_source in ('multiframe_integrated', 'monocular'):
            lidar_depth = lidar_depth.cuda()
        depth_mask, depth_err, depth_valid = ts._build_depth_dynamic_mask(
            surf_depth, lidar_depth,
            depth_thr, depth_dilate,
            out['rend_alpha'].squeeze(0), depth_min_alpha)
    # S3.3 combined = AND
    combined = res_mask & depth_mask
    return {
        'residual': res_mask.cpu().numpy(),
        'depth': depth_mask.cpu().numpy(),
        'combined': combined.cpu().numpy(),
        'residual_threshold': float(res_thr),
        'depth_valid_ratio': float(depth_valid.float().mean().item()),
        'depth_valid_pixels': int(depth_valid.sum().item()),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model_dir', required=True)
    ap.add_argument('--kf_dir', default=str(REPO / 'output/record_run_v3/recordings/run_003/keyframes'))
    ap.add_argument('--labels', required=True, help='stage3_annotation/frames dir (CSV+labelme JSON)')
    ap.add_argument('--out_dir', required=True)
    ap.add_argument('--iteration', type=int, default=1000)
    # funnel params (must match train_slam defaults for the S3 main path)
    ap.add_argument('--residual_quantile', type=float, default=0.7)
    ap.add_argument('--residual_dilate', type=int, default=5)
    ap.add_argument('--residual_abs', type=float, default=0.0)
    ap.add_argument('--depth_thr', type=float, default=0.3)
    ap.add_argument('--depth_dilate', type=int, default=0)
    ap.add_argument('--depth_min_alpha', type=float, default=0.5)
    ap.add_argument('--depth_source', type=str, default='single_frame',
                    choices=['single_frame', 'multiframe_integrated', 'monocular'])
    ap.add_argument('--replay_dir', default=str(REPO / 'output/record_run_v3/recordings/run_003'),
                    help='replay dir for multiframe integration (manifest+pointclouds)')
    ap.add_argument('--integration_window_sec', type=float, default=3.0)
    ap.add_argument('--integration_max_m', type=float, default=15.0)
    ap.add_argument('--mono_checkpoint', default='',
                    help='Depth Anything V2 checkpoint .pth; defaults to checkpoints/depth_anything_v2_vits.pth')
    ap.add_argument('--mono_encoder', type=str, default='vits', choices=['vits', 'vitb', 'vitl'])
    ap.add_argument('--mono_min_anchors', type=int, default=200)
    ap.add_argument('--mono_anchor_std_min', type=float, default=0.5)
    args = ap.parse_args()

    ply = os.path.join(args.model_dir, 'point_cloud', f'iteration_{args.iteration}', 'point_cloud.ply')
    assert os.path.exists(ply), f'PLY not found: {ply}'

    from scene.gaussian_model import GaussianModel
    gaussians = GaussianModel(sh_degree=3)
    gaussians.load_ply(ply)
    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    print(f'[t3-4] loaded {gaussians.get_xyz.shape[0]} Gaussians from {ply}')

    mf_integrator = None
    if args.depth_source == 'multiframe_integrated':
        from scripts.multiframe_lidar_integrator import MultiFrameLiDARIntegrator
        mf_integrator = MultiFrameLiDARIntegrator(
            args.replay_dir, window_sec=args.integration_window_sec,
            max_depth_m=args.integration_max_m)
        print(f'[t3-4] multiframe depth source ready (window={args.integration_window_sec}s)')

    mono_aligner = None
    if args.depth_source == 'monocular':
        from mono_depth_aligner import MonoDepthAligner, default_checkpoint
        ckpt = args.mono_checkpoint or default_checkpoint(args.mono_encoder)
        mono_aligner = MonoDepthAligner(
            ckpt, encoder=args.mono_encoder, device='cuda',
            min_anchors=args.mono_min_anchors,
            anchor_std_min=args.mono_anchor_std_min)
        print(f'[t3-4] monocular depth source ready (encoder={args.mono_encoder})')

    import csv
    out_dir = Path(args.out_dir)
    for sub in ('residual', 'depth', 'combined'):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    rows = []
    csv_path = Path(args.labels) / 'stage3_annotation_template.csv'
    with open(csv_path, newline='') as f:
        for r in csv.DictReader(f):
            rows.append({'kf': int(r['kf']), 'sem': r['dynamic_semantics']})

    per_frame = []
    for row in rows:
        kf = row['kf']
        cam = build_camera(args.kf_dir, kf)
        res = extract_for_frame(gaussians, cam, pipe, bg,
                                args.residual_quantile, args.residual_dilate, args.residual_abs,
                                args.depth_thr, args.depth_min_alpha, args.depth_dilate,
                                depth_source=args.depth_source, mf_integrator=mf_integrator,
                                mono_aligner=mono_aligner)
        # write PNGs (grayscale 0/1 like _save_dynamic_mask)
        for key in ('residual', 'depth', 'combined'):
            p = out_dir / key / f'kf{kf:06d}.png'
            arr = (res[key].astype(np.float32) * 255).astype(np.uint8)
            from PIL import Image
            Image.fromarray(arr).save(p)
        rec = {'kf': kf, 'sem': row['sem'],
               'residual_threshold': res['residual_threshold'],
               'depth_valid_ratio': res['depth_valid_ratio'],
               'depth_valid_pixels': res['depth_valid_pixels'],
               'residual_pixels': int(res['residual'].sum()),
               'depth_pixels': int(res['depth'].sum()),
               'combined_pixels': int(res['combined'].sum())}
        per_frame.append(rec)
        print(f'  kf{kf}: res={rec["residual_pixels"]} depth={rec["depth_pixels"]} '
              f'comb={rec["combined_pixels"]} depth_valid={rec["depth_valid_ratio"]:.4f}', flush=True)

    (out_dir / 's3_mask_extract.json').write_text(json.dumps(
        {'model_dir': args.model_dir, 'iteration': args.iteration,
         'depth_source': args.depth_source,
         'funnel_params': {'residual_quantile': args.residual_quantile,
                           'residual_dilate': args.residual_dilate,
                           'residual_abs': args.residual_abs,
                           'depth_thr': args.depth_thr,
                           'depth_min_alpha': args.depth_min_alpha},
         'per_frame': per_frame}, indent=2, default=str))
    print(f'[t3-4] wrote masks to {out_dir} (residual/depth/combined), '
          f'run t3_eval_mask.py per subdir next', flush=True)


if __name__ == '__main__':
    main()
