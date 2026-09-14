"""Floater/ghost side-by-side review material (C-15.2-e legacy on/off + T-B2-4 four-arm).

Two modes:

1) Legacy on/off (plan §15.2): `--on DIR --off DIR` produces one 2x2 montage per
   held-out frame ([on-RGB|off-RGB] / [on-Depth|off-Depth]) and an empty
   `floater_annotation_template.csv` (frame_id, image_path, label, notes).

2) T-B2-4 four-arm (plan §11.4 T-B2-4, 2026-09-14): `--groups name=dir,...`
   produces one 4x2 montage per held-out frame (4 arms x [RGB / Depth]),
   with the panel order randomized per frame using a fixed seed (position-bias
   control), and an EMPTY annotation template `annotation_template.csv`
   (frame_id, arm_id, label, notes; one row per non-reference arm per frame,
   label 100% empty for the USER to fill better/same/worse/inconclusive).
   A `panel_order.csv` records the randomized mapping for traceability.

Usage:
  # legacy
  conda run -n gs_env python -B scripts/eval_floater_montage.py \
      --on output/S3_D01_train --off output/S3_D01_train_offloss \
      --replay_dir output/record_run_v3/recordings/run_003 \
      --out_dir output/stage3_eval/floater_review

  # T-B2-4 four-arm
  conda run -n gs_env python -B scripts/eval_floater_montage.py \
      --groups arm0=output/S3_D01_train,arm1=output/eb2/arm1_loss_mask,arm2=output/eb2/arm2_soft_decay,arm3=output/eb2/arm3_hard_prune \
      --reference_arm arm0 --seed 0 \
      --replay_dir output/record_run_v3/recordings/run_003 \
      --out_dir output/eb2/floater_review
"""
import argparse
import csv
import os
import random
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


def to_uint8(arr):
    return (np.clip(arr, 0, 1) * 255).astype(np.uint8)


def depth_to_rgb(depth_tensor, vmin, vmax):
    d = depth_tensor.detach().cpu().numpy().squeeze()
    d = np.nan_to_num(d, nan=np.inf, posinf=np.inf)
    finite = np.isfinite(d)
    rgb = np.zeros(d.shape + (3,), dtype=np.uint8)
    if not finite.any():
        return rgb
    norm = np.clip((d - vmin) / (vmax - vmin), 0, 1)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    rgb[finite] = (plt.get_cmap('turbo')(norm[finite])[..., :3] * 255).astype(np.uint8)
    return rgb


def shared_depth_range(depths):
    vals = []
    for t in depths:
        d = t.detach().cpu().numpy().squeeze()
        d = np.nan_to_num(d, nan=np.inf, posinf=np.inf)
        finite = np.isfinite(d)
        if finite.any():
            vals.append(d[finite])
    if not vals:
        return 0.0, 1.0
    allv = np.concatenate(vals)
    vmin = float(np.percentile(allv, 1))
    vmax = float(np.percentile(allv, 99))
    if vmax <= vmin:
        vmax = vmin + 1e-6
    return vmin, vmax


def draw_panel_label(img, xy, text):
    from PIL import ImageDraw
    draw = ImageDraw.Draw(img)
    try:
        bbox = draw.textbbox(xy, text)
    except Exception:
        bbox = (xy[0], xy[1], xy[0] + 8 * len(text), xy[1] + 11)
    draw.rectangle([bbox[0] - 2, bbox[1] - 1, bbox[2] + 2, bbox[3] + 1], fill=(0, 0, 0))
    draw.text(xy, text, fill=(255, 255, 0))


def build_provider(args):
    from replay_bridge import ReplayCameraProvider
    provider = ReplayCameraProvider(
        replay_dir=args.replay_dir, window_size=args.window_size,
        test_every=args.test_every, max_keyframes=args.replay_max_keyframes,
        start_keyframe=args.replay_start_keyframe, ingest_every_n_iters=0,
    )
    test_cams = provider.get_test_cameras()
    if args.limit > 0:
        test_cams = test_cams[:args.limit]
    return test_cams


def run_groups(args):
    groups = {}
    for item in args.groups.split(','):
        name, path = item.split('=')
        groups[name] = path
    arms = list(groups)
    if args.reference_arm not in groups:
        raise SystemExit(f'[floater-montage] reference arm {args.reference_arm} not in groups {arms}')
    if len(arms) < 2:
        raise SystemExit('[floater-montage] need at least 2 groups')

    test_cams = build_provider(args)
    test_ids = sorted(c.replay_index for c in test_cams)
    print(f'[floater-montage] test frames: {test_ids}', flush=True)

    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    kf_dir = os.path.join(args.replay_dir, 'keyframes')
    from gaussian_renderer import render

    gaussians = {}
    for name, model_dir in groups.items():
        g, _ = load_gaussians(model_dir, args.iteration)
        gaussians[name] = g
        print(f'[floater-montage] loaded {name}: {g.get_xyz.shape[0]} Gaussians from {model_dir}',
              flush=True)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)

    panel_rows = []
    montage_paths = {}
    for kf in test_ids:
        cam = camera_for_kf(kf_dir, kf)
        renders = {}
        for name in arms:
            with torch.no_grad():
                renders[name] = render(cam, gaussians[name], pipe, bg)
        vmin, vmax = shared_depth_range([renders[a]['surf_depth'] for a in arms])

        order = rng.sample(arms, len(arms))
        panel_rows.append({'frame_id': kf, 'panel_order_seed': args.seed,
                           'order': '>'.join(order)})
        for pos, name in enumerate(order):
            panel_rows[-1][f'panel_{chr(ord("A") + pos)}'] = name

        W, H = renders[arms[0]]['render'].shape[-1], renders[arms[0]]['render'].shape[-2]
        header_h = 22
        montage = Image.new('RGB', (len(arms) * W, header_h + 2 * H), (0, 0, 0))
        for pos, name in enumerate(order):
            img = renders[name]['render'].clamp(0, 1).permute(1, 2, 0).cpu().numpy()
            depth = depth_to_rgb(renders[name]['surf_depth'], vmin, vmax)
            x = pos * W
            montage.paste(Image.fromarray(to_uint8(img)), (x, header_h))
            montage.paste(Image.fromarray(depth), (x, header_h + H))
            draw_panel_label(montage, (x + 6, header_h + 6), f'{name} RGB')
            draw_panel_label(montage, (x + 6, header_h + H + 6), f'{name} depth')
        draw_panel_label(montage, (6, 5),
                         f'kf{kf:06d} | held-out test | panel order randomized (seed={args.seed})')

        png_path = out_dir / f'montage_{kf:06d}.png'
        montage.save(png_path)
        montage_paths[kf] = png_path
        print(f'[floater-montage] kf{kf} order={order} -> {png_path.name}', flush=True)

    annotation_rows = []
    if len(arms) == 2:
        for kf in test_ids:
            annotation_rows.append({'frame_id': kf, 'label': '', 'notes': ''})
        ann_fields = ['frame_id', 'label', 'notes']
    else:
        for kf in test_ids:
            for name in arms:
                if name == args.reference_arm:
                    continue
                annotation_rows.append({'frame_id': kf, 'arm_id': name, 'label': '', 'notes': ''})
        ann_fields = ['frame_id', 'arm_id', 'label', 'notes']

    ann_path = out_dir / 'annotation_template.csv'
    with open(ann_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=ann_fields)
        w.writeheader()
        w.writerows(annotation_rows)

    order_path = out_dir / 'panel_order.csv'
    with open(order_path, 'w', newline='') as f:
        fieldnames = (['frame_id', 'panel_order_seed', 'order'] +
                      [f'panel_{chr(ord("A") + i)}' for i in range(len(arms))])
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(panel_rows)

    if len(arms) == 2:
        target = [a for a in arms if a != args.reference_arm][0]
        readme = out_dir / 'README_annotation.md'
        readme.write_text(
            '# T-B2-4 ghost montage 用户标注说明（Arm-0 vs Arm-1 二路对比）\n\n'
            f'- 帧集合：held-out 全集（test_every={args.test_every}，共 {len(test_ids)} 帧），不得只挑“ghost 明显帧”。\n'
            f'- 每帧一张 2x2 montage：上排 RGB、下排共享色标 depth；左右面板顺序每帧随机（seed={args.seed}），\n'
            '  面板左上角标注 arm 名，映射同时记录在 `panel_order.csv`。\n'
            f'- 请逐帧对比 {target} 相对 {args.reference_arm}（基线），在 `annotation_template.csv` 的 `label` 列填写\n'
            '  `better` / `same` / `worse` / `inconclusive`（模糊或不确定），不得留自动分数替代。\n'
            '- 判定规则（plan §11.5）：better+same 帧数 > worse 帧数视为 ghost 改善；\n'
            '  inconclusive 帧不计入分子分母；inconclusive >30% held-out 总数（18 帧的 30% = 5.4，即 ≥6 帧）触发无结论。\n'
            '- 请在 notes 列区分“ghost 残留”与“删除后未及时重建的空洞”（plan §11.6）。\n'
            '- 本文件由脚本生成；label 列必须由用户手工填写，Coder/Reviewer 不得代填。\n')
    else:
        readme = out_dir / 'README_annotation.md'
        readme.write_text(
            '# T-B2-4 ghost montage 用户标注说明（多臂）\n\n'
            f'- 帧集合：held-out 全集（test_every={args.test_every}，共 {len(test_ids)} 帧）。\n'
            f'- 每帧一张多面板 montage；面板顺序每帧随机（seed={args.seed}），映射见 `panel_order.csv`。\n'
            '- 请在 `annotation_template.csv` 的 `label` 列逐 (frame, arm) 填 better/same/worse/inconclusive。\n')

    assert len(montage_paths) == len(test_ids), 'montage coverage mismatch'
    assert len(annotation_rows) == (len(arms) - 1) * len(test_ids), 'annotation row count mismatch'
    assert all(r['label'] == '' for r in annotation_rows), 'label column must stay empty'
    for kf, p in montage_paths.items():
        assert p.exists() and p.stat().st_size > 0, f'empty montage {p}'
    print(f'[floater-montage] montages: {len(montage_paths)} -> {out_dir}', flush=True)
    print(f'[floater-montage] annotation template: {ann_path} ({len(annotation_rows)} rows, labels empty)',
          flush=True)
    print(f'[floater-montage] panel order: {order_path}', flush=True)
    print('[floater-montage] USER ACTION: fill label=better/same/worse/inconclusive per (frame, arm)',
          flush=True)
    return 0


def run_legacy(args):
    if not (args.on and args.off):
        raise SystemExit('[floater-montage] either --groups or both --on/--off are required')
    test_cams = build_provider(args)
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
            d = depth_tensor.detach().cpu().numpy().squeeze()
            d = np.nan_to_num(d, nan=np.inf, posinf=np.inf)
            finite = np.isfinite(d)
            if not finite.any():
                return np.zeros(d.shape + (3,), dtype=np.uint8)
            vmin = float(np.percentile(d[finite], 1))
            vmax = float(np.percentile(d[finite], 99))
            if vmax <= vmin:
                vmax = vmin + 1e-6
            norm = np.clip((d - vmin) / (vmax - vmin), 0, 1)
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            cmap = plt.get_cmap('turbo')
            rgb = (cmap(norm)[..., :3] * 255).astype(np.uint8)
            rgb[~finite] = 0
            return rgb

        img_on = r_on['render'].clamp(0, 1).permute(1, 2, 0).cpu().numpy()
        img_off = r_off['render'].clamp(0, 1).permute(1, 2, 0).cpu().numpy()
        d_on = depth_colormap(r_on['surf_depth'])
        d_off = depth_colormap(r_off['surf_depth'])

        H, W = img_on.shape[:2]
        montage = Image.new('RGB', (2 * W, 2 * H))
        montage.paste(Image.fromarray(to_uint8(img_on)), (0, 0))
        montage.paste(Image.fromarray(to_uint8(img_off)), (W, 0))
        montage.paste(Image.fromarray(d_on), (0, H))
        montage.paste(Image.fromarray(d_off), (W, H))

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
            'label': '',
            'notes': '',
        })
        print(f'[floater-montage] kf{kf} -> {png_path.name}', flush=True)

    csv_path = out_dir / 'floater_annotation_template.csv'
    with open(csv_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['frame_id', 'image_path', 'label', 'notes'])
        w.writeheader()
        w.writerows(annotation_rows)
    assert all(r['label'] == '' for r in annotation_rows)
    print(f'[floater-montage] wrote {csv_path} ({len(annotation_rows)} rows, labels empty)', flush=True)
    print('[floater-montage] USER ACTION: fill label=better/worse/same per frame', flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--on', default='', help='legacy on group model dir')
    ap.add_argument('--off', default='', help='legacy off group model dir')
    ap.add_argument('--groups', default='',
                    help='T-B2-4: comma-separated name=model_dir pairs; first/reference arm is the baseline')
    ap.add_argument('--reference_arm', default='arm0',
                    help='T-B2-4: group name treated as Arm-0 baseline (excluded from annotation rows)')
    ap.add_argument('--seed', type=int, default=0,
                    help='T-B2-4: fixed seed for per-frame panel-order randomization')
    ap.add_argument('--replay_dir', required=True)
    ap.add_argument('--replay_start_keyframe', type=int, default=150)
    ap.add_argument('--replay_max_keyframes', type=int, default=150)
    ap.add_argument('--window_size', type=int, default=150)
    ap.add_argument('--test_every', type=int, default=8)
    ap.add_argument('--iteration', type=int, default=1000)
    ap.add_argument('--out_dir', required=True)
    ap.add_argument('--limit', type=int, default=0, help='smoke test: cap held-out frame count')
    args = ap.parse_args()
    if args.groups:
        return run_groups(args)
    return run_legacy(args)


if __name__ == '__main__':
    sys.exit(main())
