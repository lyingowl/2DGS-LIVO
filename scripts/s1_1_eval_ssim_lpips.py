"""Post-hoc SSIM/LPIPS evaluation for S1.1 SLAM-trained checkpoints.

Reuses ReplayCameraProvider (identical to training path) and renders the saved
point_cloud.ply to compute PSNR, SSIM, LPIPS on held-out test cameras.

Usage:
    conda run -n gs_env python scripts/s1_1_eval_ssim_lpips.py \
        --model_dir output/S1_1_static_baseline/W2 \
        --replay_dir output/record_run_v2/recordings/run_002 \
        --calib_yaml config/pinhole_m3dgr.yaml \
        --replay_start_keyframe 82 --replay_max_keyframes 32 \
        --iteration 1000
"""
import argparse
import json
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import numpy as np
import torch


def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model_dir', required=True)
    ap.add_argument('--replay_dir', required=True)
    ap.add_argument('--calib_yaml', required=True)
    ap.add_argument('--replay_start_keyframe', type=int, default=0)
    ap.add_argument('--replay_max_keyframes', type=int, default=0)
    ap.add_argument('--test_every', type=int, default=8)
    ap.add_argument('--iteration', type=int, default=1000)
    ap.add_argument('--window_size', type=int, default=0)
    args = ap.parse_args()

    ply_path = os.path.join(args.model_dir, 'point_cloud',
                            f'iteration_{args.iteration}', 'point_cloud.ply')
    assert os.path.exists(ply_path), f'PLY not found: {ply_path}'

    from replay_bridge import ReplayCameraProvider
    import yaml
    with open(args.calib_yaml) as f:
        cal = yaml.safe_load(f)

    kf_dir = os.path.join(args.replay_dir, 'keyframes')
    files = sorted(f for f in os.listdir(kf_dir) if f.endswith('.npz'))
    indices = [int(os.path.splitext(f)[0]) for f in files]
    peek_idx = next(i for i in indices if i >= args.replay_start_keyframe)
    d0 = np.load(os.path.join(kf_dir, f'{peek_idx:06d}.npz'), allow_pickle=True)
    img_h, img_w = d0['image'].shape[:2]
    print(f'[eval] peeked image size: {img_w}x{img_h}')

    provider = ReplayCameraProvider(
        replay_dir=args.replay_dir,
        window_size=args.window_size,
        test_every=args.test_every,
        max_keyframes=args.replay_max_keyframes,
        start_keyframe=args.replay_start_keyframe,
        ingest_every_n_iters=0,
    )
    test_cams = provider.get_test_cameras()
    train_cams = provider.get_train_cameras()
    print(f'[eval] train={len(train_cams)} test={len(test_cams)}')

    from scene.gaussian_model import GaussianModel
    from gaussian_renderer import render

    gaussians = GaussianModel(sh_degree=3)
    gaussians.load_ply(ply_path)
    print(f'[eval] loaded {gaussians.get_xyz.shape[0]} Gaussians from {ply_path}')

    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')

    from utils.loss_utils import ssim as ssim_fn
    from lpipsPyTorch import lpips as lpips_fn

    def eval_split(cams, label):
        psnrs, ssims, lpipss = [], [], []
        for cam in cams:
            with torch.no_grad():
                out = render(cam, gaussians, pipe, bg)
            render_img = out['render'].unsqueeze(0)  # (1,3,H,W)
            gt = cam.original_image.cuda().unsqueeze(0)
            mse = ((render_img - gt) ** 2).mean()
            psnr_val = float(-10 * torch.log10(mse + 1e-8))
            ssim_val = float(ssim_fn(render_img, gt))
            lpips_val = float(lpips_fn(render_img * 2 - 1, gt * 2 - 1, net_type='vgg'))
            psnrs.append(psnr_val)
            ssims.append(ssim_val)
            lpipss.append(lpips_val)
            print(f'[eval] {label} {cam.image_name}: PSNR={psnr_val:.3f} SSIM={ssim_val:.4f} LPIPS={lpips_val:.4f}')
        if not psnrs:
            return {}
        return {
            'psnr_mean': round(float(np.mean(psnrs)), 4),
            'ssim_mean': round(float(np.mean(ssims)), 5),
            'lpips_mean': round(float(np.mean(lpipss)), 5),
            'n': len(psnrs),
            'per_cam': [{'name': c.image_name, 'psnr': round(p, 4),
                         'ssim': round(s, 5), 'lpips': round(l, 5)}
                        for c, p, s, l in zip(cams, psnrs, ssims, lpipss)]
        }

    test_result = eval_split(test_cams, 'test')
    train_result = eval_split(train_cams, 'train')

    result = {
        'model_dir': args.model_dir,
        'iteration': args.iteration,
        'replay_start_keyframe': args.replay_start_keyframe,
        'replay_max_keyframes': args.replay_max_keyframes,
        'test': test_result,
        'train': train_result,
    }

    out_json = os.path.join(args.model_dir, f'eval_ssim_lpips_iter{args.iteration}.json')
    with open(out_json, 'w') as f:
        json.dump(result, f, indent=2)

    if test_result:
        print(f'\n[eval] SUMMARY test: PSNR={test_result["psnr_mean"]:.3f} '
              f'SSIM={test_result["ssim_mean"]:.4f} LPIPS={test_result["lpips_mean"]:.4f}')
    print(f'[eval] written to {out_json}')


if __name__ == '__main__':
    main()
