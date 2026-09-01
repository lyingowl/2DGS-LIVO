"""C-15.2-e (plan.md §15.2): floater/ghost side-by-side review material.

Renders the on/off groups on the same held-out test cameras and produces, per
frame, one 2x2 montage PNG:
    [ on-RGB   | off-RGB   ]
    [ on-Depth | off-Depth ]
plus an EMPTY annotation CSV (frame_id, image_path, label, notes) for the USER
to label better/worse/same.  The label column must be 100% empty — no auto
scores, no pre-filled suggestions (plan §15.2 / feedback_visual_confirmation).

Usage:
  conda run -n gs_env python -B scripts/eval_floater_montage.py \
      --on output/S3_D01_train --off output/S3_D01_train_offloss \
      --replay_dir output/record_run_v3/recordings/run_003 \
      --replay_start_keyframe 150 --replay_max_keyframes 150 \
      --window_size 150 --test_every 8 \
      --out_dir output/stage3_eval/floater_review
"""
import argparse
import csv
import os
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'scripts'))

import numpy as np
import torch
from PIL import Image

from scene.gaussian_model import GaussianModel
from utils.general_utils import colormap


def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def load_gaussians(model_dir, iteration=1000):
    ply = os.path.join(model_dir, 'point_cloud', f'iteration_{iteration}', 'point_cloud.ply')
    g = GaussianModel(3)
    if os.path.exists(ply):
        g.load_ply(ply)
        return g, iteration
    ckpt = os.path.join(model_dir, f'chkpnt{iteration}.pth')
    (mdl, it) = torch.load(ckpt, weights_only=False)
    from arguments import OptimizationParams
    opt = OptimizationParams(types.SimpleNamespace())
    g.restore(mdl, opt)
    return g, it


def camera_for_kf(kf_dir, kf):
    d = np.load(os.path.join(kf_dir, f'{kf:06d}.npz'), allow_pickle=False)
    rec = {k: d[k] for k in d.files}
    from replay_bridge import _keyframe_to_camera
    c = _keyframe_to_camera(rec, cam_id=0, replay_index=kf)
    c.image = torch.from_numpy(np.asarray(rec['image'], dtype=np.float32) / 255.0).permute(2, 0, 1).cuda()
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--on', required=True)
    ap.add_argument('--off', required=True)
    ap.add_argument('--replay_dir', required=True)
    ap.add_argument('--replay_start_keyframe', type=int, default=150)
    ap.add_argument('--replay_max_keyframes', type=int, default=150)
    ap.add_argument('--window_size', type=int, default=150)
    ap.add_argument('--test_every', type=int, default=8)
    ap.add_argument('--iteration', type=int, default=1000)
    ap.add_argument('--out_dir', required=True)
    args = ap.parse_args()

    from replay_bridge import ReplayCameraProvider
    provider = ReplayCameraProvider(
        replay_dir=args.replay_dir, window_size=args.window_size,
        test_every=args.test_every, max_keyframes=args.replay_max_keyframes,
        start_keyframe=args.replay_start_keyframe, ingest_every_n_iters=0,
    )
    test_cams = provider.get_test_cameras()
    test_ids = sorted(c.replay_index for c in test_cams)
    print(f'[floater-montage] test frames: {test_ids}', flush=True)

    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    kf_dir = os.path.join(args.replay_dir, 'keyframes')

    g_on, _ = load_gaussians(args.on, args.iteration)
    g_off, _ = load_gaussians(args.off, args.iteration)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    from gaussian_renderer import render

    annotation_rows = []
    for kf in test_ids:
        cam = camera_for_kf(kf_dir, kf)
        with torch.no_grad():
            r_on = render(cam, g_on, pipe, bg)
            r_off = render(cam, g_off, pipe, bg)
        def depth_colormap(depth_tensor):
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            d = depth_tensor.detach().cpu().numpy().squeeze()  # (H, W)
            d = np.nan_to_num(d, nan=np.inf, posinf=np.inf)
            finite = np.isfinite(d)
            if not finite.any():
                return np.zeros(d.shape + (3,), dtype=np.uint8)
            vmin = float(np.percentile(d[finite], 1))
            vmax = float(np.percentile(d[finite], 99))
            if vmax <= vmin:
                vmax = vmin + 1e-6
            norm = np.clip((d - vmin) / (vmax - vmin), 0, 1)
            cmap = plt.get_cmap('turbo')
            rgb = (cmap(norm)[..., :3] * 255).astype(np.uint8)
            rgb[~finite] = 0
            return rgb

        img_on = r_on['render'].clamp(0, 1).permute(1, 2, 0).cpu().numpy()
        img_off = r_off['render'].clamp(0, 1).permute(1, 2, 0).cpu().numpy()
        d_on = depth_colormap(r_on['surf_depth'])
        d_off = depth_colormap(r_off['surf_depth'])

        def to_uint8(arr):
            return (np.clip(arr, 0, 1) * 255).astype(np.uint8)

        H, W = img_on.shape[:2]
        montage = Image.new('RGB', (2 * W, 2 * H))
        montage.paste(Image.fromarray(to_uint8(img_on)), (0, 0))
        montage.paste(Image.fromarray(to_uint8(img_off)), (W, 0))
        montage.paste(Image.fromarray(d_on), (0, H))
        montage.paste(Image.fromarray(d_off), (W, H))

        # label tiles so the user can tell on/off apart (no other hints)
        from PIL import ImageDraw
        draw = ImageDraw.Draw(montage)
        draw.text((8, 8), 'on', fill=(255, 0, 0))
        draw.text((W + 8, 8), 'off', fill=(255, 0, 0))
        draw.text((8, H + 8), 'on-depth', fill=(255, 0, 0))
        draw.text((W + 8, H + 8), 'off-depth', fill=(255, 0, 0))

        png_path = out_dir / f'test_kf{kf:06d}_on_vs_off.png'
        montage.save(png_path)
        annotation_rows.append({
            'frame_id': kf,
            'image_path': str(png_path),
            'label': '',   # MUST stay empty for user annotation
            'notes': '',
        })
        print(f'[floater-montage] kf{kf} -> {png_path.name}', flush=True)

    csv_path = out_dir / 'floater_annotation_template.csv'
    with open(csv_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['frame_id', 'image_path', 'label', 'notes'])
        w.writeheader()
        w.writerows(annotation_rows)
    # acceptance: label column must be 100% empty
    assert all(r['label'] == '' for r in annotation_rows)
    print(f'[floater-montage] wrote {csv_path} ({len(annotation_rows)} rows, labels empty)', flush=True)
    print('[floater-montage] USER ACTION: fill label=better/worse/same per frame', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
