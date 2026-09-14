"""[T-B2-3, plan.md §11.4] Four-arm held-out static quality + recoverability evaluation.

Renders the same held-out test cameras (test_every=8, kf150--299) for all four
E-B2 arms (Arm-0 baseline / Arm-1 loss-mask / Arm-2 soft-decay / Arm-3 hard-prune)
and reports PSNR / SSIM / LPIPS plus region-wise PSNR:
  - held-out mask / non-mask regions (E-A1 combined_d5 fixed 2D masks)
  - E-A1 annotation frames (kf150..290 step 10, 9 with GT dynamic boxes + 6
    GT-static frames): GT dynamic box region, GT static background, and the
    mask false-positive region (predicted dynamic on GT static, i.e. the
    static-person / mask-error cost) vs untouched static.
Also writes the point-count recovery curve (n_points vs iteration) from the
training logs: Arm-0 from output/S3_D01_train/run.log, Arm-1/2/3 from
loss_log.csv.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/eb2_eval_quality.py \
    --groups arm0=output/S3_D01_train,arm1=output/eb2/arm1_loss_mask,arm2=output/eb2/arm2_soft_decay,arm3=output/eb2/arm3_hard_prune \
    --replay_dir output/record_run_v3/recordings/run_003 \
    --out output/eb2/eb2_quality_summary.csv
"""
import argparse
import csv
import json
import os
import re
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'scripts'))

import numpy as np
import torch
import torch.nn.functional as F

from PIL import Image
from scene.gaussian_model import GaussianModel
from gaussian_renderer import render
from utils.image_utils import psnr as psnr_fn
from utils.loss_utils import ssim as ssim_fn, create_window
from lpipsPyTorch import lpips as lpips_fn
from t3_eval_mask import rasterize_labelme

ANN_FRAMES = list(range(150, 300, 10))
REGION_KEYS = ['gt_dyn', 'gt_static', 'gt_static_mask_fp', 'gt_static_untouched',
               'gt_dyn_mask_hit', 'gt_dyn_miss', 'mask', 'nonmask']


def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def load_model(model_dir, iteration):
    ply = Path(model_dir) / 'point_cloud' / f'iteration_{iteration}' / 'point_cloud.ply'
    if not ply.exists():
        raise SystemExit(f'[eb2-quality] missing PLY: {ply}')
    g = GaussianModel(sh_degree=3)
    g.load_ply(str(ply))
    return g


def load_bool_mask(path):
    return np.asarray(Image.open(path).convert('L')) > 127.5


def region_psnr(img, gt, mask_np):
    if mask_np is None or not mask_np.any():
        return None
    m = torch.from_numpy(mask_np).to(img.device)
    diff = (img - gt)[:, m]
    mse = (diff ** 2).mean().clamp_min(1e-10)
    return float(-10.0 * torch.log10(mse))


def region_ssim(img, gt, mask_np, window_size=11):
    if mask_np is None or not mask_np.any():
        return None
    channel = img.size(0)
    window = create_window(window_size, channel).to(img.device).type_as(img)
    img_b, gt_b = img[None], gt[None]
    mu1 = F.conv2d(img_b, window, padding=window_size // 2, groups=channel)
    mu2 = F.conv2d(gt_b, window, padding=window_size // 2, groups=channel)
    mu1_sq, mu2_sq, mu1_mu2 = mu1.pow(2), mu2.pow(2), mu1 * mu2
    sigma1_sq = F.conv2d(img_b * img_b, window, padding=window_size // 2, groups=channel) - mu1_sq
    sigma2_sq = F.conv2d(gt_b * gt_b, window, padding=window_size // 2, groups=channel) - mu2_sq
    sigma12 = F.conv2d(img_b * gt_b, window, padding=window_size // 2, groups=channel) - mu1_mu2
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    ssim_map = (((2 * mu1_mu2 + c1) * (2 * sigma12 + c2)) /
                ((mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2)))[0]
    m = torch.from_numpy(mask_np).to(img.device)
    return float(ssim_map[:, m].mean())


def render_metrics(cam, g, pipe, bg, regions):
    with torch.no_grad():
        out = render(cam, g, pipe, bg)
    img = torch.clamp(out['render'], 0.0, 1.0)
    gt = torch.clamp(cam.original_image.cuda(), 0.0, 1.0)
    mse = float(((img - gt) ** 2).mean().item())
    row = {
        'psnr': float(psnr_fn(img[None], gt[None]).item()),
        'ssim': float(ssim_fn(img[None], gt[None]).item()),
        'lpips': float(lpips_fn(img[None] * 2 - 1, gt[None] * 2 - 1, net_type='vgg').item()),
        'mse': mse,
    }
    for name, mask_np in regions.items():
        row[f'psnr_{name}'] = region_psnr(img, gt, mask_np)
        row[f'ssim_{name}'] = region_ssim(img, gt, mask_np)
        row[f'n_{name}_px'] = int(mask_np.sum()) if mask_np is not None else 0
    del out, img, gt
    return row


def build_regions(kf, masks_dir, labels_dir, width, height, ann_frames=ANN_FRAMES):
    mask_path = Path(masks_dir) / f'kf{kf:06d}.png'
    if not mask_path.exists():
        raise SystemExit(f'[eb2-quality] missing E-A1 mask: {mask_path}')
    pred = load_bool_mask(mask_path)
    regions = {'mask': pred, 'nonmask': ~pred}
    if kf in ann_frames:
        gt_dyn = rasterize_labelme(str(Path(labels_dir) / f'kf{kf:06d}_rgb.json'), width, height)
        gt_static = ~gt_dyn
        regions.update({
            'gt_dyn': gt_dyn,
            'gt_static': gt_static,
            'gt_static_mask_fp': gt_static & pred,
            'gt_static_untouched': gt_static & ~pred,
            'gt_dyn_mask_hit': gt_dyn & pred,
            'gt_dyn_miss': gt_dyn & ~pred,
        })
    return regions


def parse_points_arm0(run_log):
    pat = re.compile(r'SLAM-2DGS Training:\s*(\d+)iter.*?Points=(\d+)')
    points = {}
    for line in Path(run_log).read_text(errors='ignore').splitlines():
        m = pat.search(line)
        if m:
            points[int(m.group(1))] = int(m.group(2))
    return sorted(points.items())


def points_curve(groups, out_csv, out_png):
    rows = []
    run_log = Path(groups.get('arm0', '')) / 'run.log'
    if run_log.exists():
        for it, p in parse_points_arm0(run_log):
            rows.append({'arm': 'arm0', 'iteration': it, 'points': p, 'source': 'run.log'})
    for arm, model_dir in groups.items():
        if arm == 'arm0':
            continue
        log = Path(model_dir) / 'loss_log.csv'
        if not log.exists():
            continue
        for r in csv.DictReader(open(log)):
            rows.append({'arm': arm, 'iteration': int(r['iteration']),
                         'points': int(r['points']), 'source': 'loss_log.csv'})
    Path(out_csv).parent.mkdir(parents=True, exist_ok=True)
    with open(out_csv, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['arm', 'iteration', 'points', 'source'])
        w.writeheader()
        w.writerows(rows)
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(8, 4.5), dpi=130)
        for arm in groups:
            pts = [(r['iteration'], r['points']) for r in rows if r['arm'] == arm]
            if pts:
                ax.plot([p[0] for p in pts], [p[1] for p in pts], label=arm, lw=1.4)
        ax.set_xlabel('iteration')
        ax.set_ylabel('n_points')
        ax.set_title('E-B2 point-count recovery curves (Arm-0 from run.log, Arm-1/2/3 from loss_log)')
        ax.grid(alpha=0.3)
        ax.legend()
        fig.tight_layout()
        fig.savefig(out_png)
        plt.close(fig)
        print(f'[eb2-quality] points curve -> {out_png}', flush=True)
    except Exception as e:
        print(f'[eb2-quality] points plot skipped: {e}', flush=True)
    print(f'[eb2-quality] points csv -> {out_csv} ({len(rows)} rows)', flush=True)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--groups', required=True,
                    help='comma-separated name=model_dir pairs; first is the reference arm')
    ap.add_argument('--replay_dir', required=True)
    ap.add_argument('--replay_start_keyframe', type=int, default=150)
    ap.add_argument('--replay_max_keyframes', type=int, default=150)
    ap.add_argument('--window_size', type=int, default=150)
    ap.add_argument('--test_every', type=int, default=8)
    ap.add_argument('--iteration', type=int, default=1000)
    ap.add_argument('--labels_dir', default='output/stage3_annotation/frames')
    ap.add_argument('--masks_dir', default='output/ea1/yolo_masks/combined_d5')
    ap.add_argument('--out', required=True)
    ap.add_argument('--per_frame_out', default='output/eb2/eb2_quality_per_frame.csv')
    ap.add_argument('--stratified_out', default='output/eb2/eb2_quality_stratified.csv')
    ap.add_argument('--deltas_out', default='output/eb2/eb2_quality_deltas.json')
    ap.add_argument('--points_csv', default='output/eb2/eb2_points_curve.csv')
    ap.add_argument('--points_png', default='output/eb2/eb2_points_curve.png')
    ap.add_argument('--limit', type=int, default=0,
                    help='smoke test: cap test/train/ann frame counts (0 = full)')
    args = ap.parse_args()

    groups = {}
    for item in args.groups.split(','):
        name, path = item.split('=')
        groups[name] = path
    ref_name = next(iter(groups))

    from replay_bridge import ReplayCameraProvider
    provider = ReplayCameraProvider(
        replay_dir=args.replay_dir, window_size=args.window_size,
        test_every=args.test_every, max_keyframes=args.replay_max_keyframes,
        start_keyframe=args.replay_start_keyframe, ingest_every_n_iters=0,
    )
    test_cams = provider.get_test_cameras()
    train_cams = provider.get_train_cameras()
    train_sample = [train_cams[i % len(train_cams)] for i in range(5, 30, 5)]
    ann_frames = list(ANN_FRAMES)
    if args.limit > 0:
        test_cams = test_cams[:args.limit]
        train_sample = train_sample[:args.limit]
        ann_frames = ann_frames[:args.limit]
    test_ids = sorted(c.replay_index for c in test_cams)
    print(f'[eb2-quality] test n={len(test_cams)} ids={test_ids}', flush=True)
    print(f'[eb2-quality] train_sample ids={[c.replay_index for c in train_sample]}', flush=True)

    cams = {}
    for c in train_cams + test_cams:
        cams[c.replay_index] = c
    missing = [kf for kf in ann_frames if kf not in cams]
    if missing:
        raise SystemExit(f'[eb2-quality] annotation frames missing from replay: {missing}')

    W, H = 320, 240
    regions_by_frame = {}
    for kf in sorted(set([c.replay_index for c in test_cams] + [c.replay_index for c in train_sample] + ann_frames)):
        regions_by_frame[kf] = build_regions(kf, args.masks_dir, args.labels_dir, W, H, ann_frames)

    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    rows = []
    for name, model_dir in groups.items():
        print(f'[eb2-quality] === {name} ({model_dir}) ===', flush=True)
        g = load_model(model_dir, args.iteration)
        print(f'[eb2-quality] {name}: {g.get_xyz.shape[0]} Gaussians', flush=True)
        work = ([('test', c) for c in test_cams] +
                [('train_sample', c) for c in train_sample] +
                [('ann', cams[kf]) for kf in ann_frames])
        for split, cam in work:
            kf = cam.replay_index
            m = render_metrics(cam, g, pipe, bg, regions_by_frame[kf])
            row = {'arm': name, 'split': split, 'frame_id': kf}
            row.update(m)
            rows.append(row)
            print(f'[eb2-quality] {name} {split} kf{kf}: PSNR={m["psnr"]:.3f} '
                  f'SSIM={m["ssim"]:.4f} LPIPS={m["lpips"]:.4f} '
                  f'psnr_mask={m.get("psnr_mask")} psnr_nonmask={m.get("psnr_nonmask")}',
                  flush=True)
        del g
        torch.cuda.empty_cache()

    Path(args.per_frame_out).parent.mkdir(parents=True, exist_ok=True)
    base_fields = ['arm', 'split', 'frame_id', 'psnr', 'ssim', 'lpips', 'mse']
    region_fields = ([f'psnr_{k}' for k in REGION_KEYS] + [f'ssim_{k}' for k in REGION_KEYS] +
                     [f'n_{k}_px' for k in REGION_KEYS])
    with open(args.per_frame_out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=base_fields + region_fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    print(f'[eb2-quality] per-frame -> {args.per_frame_out}', flush=True)

    def mean(vals):
        vals = [v for v in vals if v is not None]
        return float(np.mean(vals)) if vals else None

    def arm_rows(arm, split):
        return [r for r in rows if r['arm'] == arm and r['split'] == split]

    summary = []
    for name in groups:
        test = arm_rows(name, 'test')
        train = arm_rows(name, 'train_sample')
        ann = arm_rows(name, 'ann')
        s = {
            'arm': name,
            'n_test': len(test),
            'psnr_test': mean([r['psnr'] for r in test]),
            'ssim_test': mean([r['ssim'] for r in test]),
            'lpips_test': mean([r['lpips'] for r in test]),
            'psnr_test_std': float(np.std([r['psnr'] for r in test])),
            'psnr_train': mean([r['psnr'] for r in train]),
            'ssim_train': mean([r['ssim'] for r in train]),
            'lpips_train': mean([r['lpips'] for r in train]),
        }
        for k in REGION_KEYS:
            s[f'psnr_test_{k}'] = mean([r.get(f'psnr_{k}') for r in test])
            s[f'psnr_ann_{k}'] = mean([r.get(f'psnr_{k}') for r in ann])
            s[f'ssim_test_{k}'] = mean([r.get(f'ssim_{k}') for r in test])
            s[f'ssim_ann_{k}'] = mean([r.get(f'ssim_{k}') for r in ann])
        summary.append(s)

    with open(args.out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)
    print(f'[eb2-quality] summary -> {args.out}', flush=True)

    strat = []
    for name in groups:
        for split in ('test', 'ann'):
            for k in REGION_KEYS:
                vals = [r.get(f'psnr_{k}') for r in arm_rows(name, split)]
                svals = [r.get(f'ssim_{k}') for r in arm_rows(name, split)]
                px = [r.get(f'n_{k}_px', 0) for r in arm_rows(name, split)]
                strat.append({
                    'arm': name, 'split': split, 'region': k,
                    'n_frames_with_region': sum(1 for v in vals if v is not None),
                    'n_pixels_total': int(sum(px)),
                    'psnr_mean': mean(vals),
                    'ssim_mean': mean(svals),
                })
    with open(args.stratified_out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['arm', 'split', 'region', 'n_frames_with_region',
                                          'n_pixels_total', 'psnr_mean', 'ssim_mean'])
        w.writeheader()
        w.writerows(strat)
    print(f'[eb2-quality] stratified -> {args.stratified_out}', flush=True)

    ref = next(s for s in summary if s['arm'] == ref_name)
    deltas = {'reference_arm': ref_name,
              'overall': {s['arm']: {
                  'psnr_test_delta': (s['psnr_test'] - ref['psnr_test']),
                  'ssim_test_delta': (s['ssim_test'] - ref['ssim_test']),
                  'lpips_test_delta': (s['lpips_test'] - ref['lpips_test']),
                  'psnr_train_delta': (s['psnr_train'] - ref['psnr_train']),
              } for s in summary},
              'per_frame_test_psnr_delta': {}, 'region_test_psnr_delta': {},
              'region_ann_psnr_delta': {}, 'region_test_ssim_delta': {},
              'region_ann_ssim_delta': {}}
    for s in summary:
        if s['arm'] == ref_name:
            continue
        arm = s['arm']
        ref_by_frame = {r['frame_id']: r['psnr'] for r in arm_rows(ref_name, 'test')}
        deltas['per_frame_test_psnr_delta'][arm] = {
            r['frame_id']: round(r['psnr'] - ref_by_frame[r['frame_id']], 4)
            for r in arm_rows(arm, 'test')}
        deltas['region_test_psnr_delta'][arm] = {
            k: (None if s[f'psnr_test_{k}'] is None or ref[f'psnr_test_{k}'] is None
                else round(s[f'psnr_test_{k}'] - ref[f'psnr_test_{k}'], 4))
            for k in REGION_KEYS}
        deltas['region_ann_psnr_delta'][arm] = {
            k: (None if s[f'psnr_ann_{k}'] is None or ref[f'psnr_ann_{k}'] is None
                else round(s[f'psnr_ann_{k}'] - ref[f'psnr_ann_{k}'], 4))
            for k in REGION_KEYS}
        deltas['region_test_ssim_delta'][arm] = {
            k: (None if s[f'ssim_test_{k}'] is None or ref[f'ssim_test_{k}'] is None
                else round(s[f'ssim_test_{k}'] - ref[f'ssim_test_{k}'], 5))
            for k in REGION_KEYS}
        deltas['region_ann_ssim_delta'][arm] = {
            k: (None if s[f'ssim_ann_{k}'] is None or ref[f'ssim_ann_{k}'] is None
                else round(s[f'ssim_ann_{k}'] - ref[f'ssim_ann_{k}'], 5))
            for k in REGION_KEYS}
    Path(args.deltas_out).write_text(json.dumps(deltas, indent=2))
    print(f'[eb2-quality] deltas -> {args.deltas_out}', flush=True)
    print(json.dumps(deltas['overall'], indent=1), flush=True)

    points_curve(groups, args.points_csv, args.points_png)
    return 0


if __name__ == '__main__':
    sys.exit(main())
