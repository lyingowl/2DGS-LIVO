#!/usr/bin/env python3
"""GS-A1 worst-5 image panels: native 320x240 GT / render / |diff|x4 + 4x nearest.

Read-only forward renders from the saved final checkpoints.  B0 is the audited
D2-A' checkpoint.  For PL the interpolated-pose variant is rendered with the
same source-time interpolation as the metric table (never fitted on GT).
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import torch  # noqa: E402
import gs_q6d_d2_offline_arms as d2  # noqa: E402
import gs_a1_offline as a1  # noqa: E402
from gaussian_renderer import render  # noqa: E402
from gs_q1_render_quality import _pipe  # noqa: E402
from utils import terminal_eval as te  # noqa: E402

FIXED40 = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'
B0_CKPT = ROOT / 'output/s6/gs_budget_b2/a_prime/run/final_A_prime.pth'
A1 = ROOT / 'output/stage_sota/gs_a1'
DIFF_GAIN = 4.0


def _load_any(checkpoint):
    from scene.gaussian_model import GaussianModel
    from gs_q1_render_quality import _args_defaults
    model_args, iteration = torch.load(str(checkpoint), map_location='cuda', weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    gaussians.active_sh_degree = 2
    return gaussians, int(iteration)


class _LoadedPose:
    def __init__(self, payload):
        self.anchor_index = int(payload['anchor_index'])
        self.deltas = {int(k): v for k, v in payload['deltas'].items()}

    def delta(self, index):
        if index == self.anchor_index or index not in self.deltas:
            return torch.zeros(6, device='cuda')
        return self.deltas[index].to('cuda')


def _to_uint8(tensor):
    return (tensor.detach().clamp(0.0, 1.0).permute(1, 2, 0).cpu().numpy()
            * 255.0).round().astype(np.uint8)


def _panel(images, gap=4):
    h = images[0].shape[0]
    w = sum(im.shape[1] for im in images) + gap * (len(images) - 1)
    canvas = np.full((h, w, 3), 255, np.uint8)
    x = 0
    for im in images:
        canvas[:, x:x + im.shape[1]] = im
        x += im.shape[1] + gap
    return canvas


def _save_upscale(panel, path, factor=4):
    image = Image.fromarray(panel)
    image.resize((image.width * factor, image.height * factor), Image.NEAREST).save(path)


def _render_one(gaussians, cam):
    with torch.no_grad():
        return render(cam, gaussians, _pipe(), torch.zeros(3, device='cuda'),
                      scaling_modifier=1.0)['render']


def _arm_worst5(run_dir, prefix):
    rows = list(csv.DictReader(open(run_dir / ('eval_%s_step3000.csv' % prefix))))
    ev = [r for r in rows if r['split'] == 'eval']
    return [int(r['ordinal']) for r in sorted(ev, key=lambda r: float(r['psnr_raw']))[:5]]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out-dir', default=str(A1 / 'images'))
    parser.add_argument('--fixed', default=str(A1 / 'analysis' / 'worst5_and_good_views.json'))
    args = parser.parse_args(argv)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fixed_info = json.loads(Path(args.fixed).read_text())
    fixed_ord = [w['ordinal'] for w in fixed_info['fixed_worst5']]
    print('fixed B0 worst5 ordinals', fixed_ord)

    manifest = te.load_manifest(FIXED40, verify_images=True)
    cameras = te.build_cameras(manifest, device='cuda')
    gt_by_ord = {}
    for cam in cameras:
        gt_by_ord[int(cam.uid)] = cam.original_image.detach().clone()

    pose = _LoadedPose(torch.load(str(A1 / 'PL' / 'pose_PL.pt'), map_location='cpu',
                                 weights_only=False)) if (A1 / 'PL' / 'pose_PL.pt').is_file() else None
    train_manifest = json.loads((ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json').read_text())
    assoc = a1._pose_interpolation([float(e['header_time_sec']) for e in manifest['cameras']],
                                   train_manifest['train'], pose) if pose else None

    sources = [
        ('B0', B0_CKPT, None, None),
        ('L', A1 / 'L' / 'final_L.pth', None, None),
        ('SL', A1 / 'SL' / 'final_SL.pth', None, None),
        ('PL', A1 / 'PL' / 'final_PL.pth', None, None),
        ('PL_interp', A1 / 'PL' / 'final_PL.pth', pose, assoc),
    ]
    index_rows = []
    own = {arm: _arm_worst5(A1 / arm, arm) for arm in ('L', 'SL', 'PL')}
    print('own worst5', own)

    cache = {}
    for name, checkpoint, pose_table, pose_assoc in sources:
        if not Path(checkpoint).is_file():
            print('[skip] missing checkpoint', checkpoint)
            continue
        key = str(checkpoint)
        if key not in cache:
            cache[key], iteration = _load_any(checkpoint)
            print('loaded', name, 'iter', iteration,
                  'N', int(cache[key].get_xyz.shape[0]))
        gaussians = cache[key]
        ordinals = sorted(set(fixed_ord) | set(own.get(name if name != 'PL_interp' else 'PL', [])))
        for ordinal in ordinals:
            cam = cameras[ordinal]
            gt = gt_by_ord[ordinal]
            use_cam = cam
            if pose_table is not None:
                params = a1._interpolated_delta(pose_table, pose_assoc[ordinal])
                use_cam = a1._perturbed_camera(cam, params)
            raw = _render_one(gaussians, use_cam)
            gt_np = _to_uint8(gt)
            raw_np = _to_uint8(raw)
            diff = (np.abs(raw_np.astype(np.int16) - gt_np.astype(np.int16))
                    * DIFF_GAIN).clip(0, 255).astype(np.uint8)
            subset = 'fixed_worst5' if ordinal in fixed_ord else 'own_worst5'
            folder = out / subset
            folder.mkdir(parents=True, exist_ok=True)
            tag = '%s_ord%03d' % (name, ordinal)
            Image.fromarray(gt_np).save(folder / (tag + '_gt.png'))
            Image.fromarray(raw_np).save(folder / (tag + '_render.png'))
            Image.fromarray(diff).save(folder / (tag + '_diff_x%d.png' % int(DIFF_GAIN)))
            panel = _panel([gt_np, raw_np, diff])
            Image.fromarray(panel).save(folder / (tag + '_panel_native.png'))
            Image.fromarray(panel).resize(
                (panel.shape[1] * 4, panel.shape[0] * 4), Image.NEAREST).save(
                    folder / (tag + '_panel_up4x_nearest.png'))
            index_rows.append(dict(source=name, subset=subset, ordinal=ordinal,
                                   image_md5=cam.image_md5,
                                   pose='interpolated' if name == 'PL_interp' else 'original',
                                   diff_gain=DIFF_GAIN))

    # one cross-arm montage per fixed worst-5 identity (GT, B0, L, SL, PL, PL_interp)
    for ordinal in fixed_ord:
        panels = []
        labels = []
        for name in ('B0', 'L', 'SL', 'PL', 'PL_interp'):
            path = out / 'fixed_worst5' / ('%s_ord%03d_render.png' % (name, ordinal))
            if path.is_file():
                panels.append(np.asarray(Image.open(path).convert('RGB')))
                labels.append(name)
        if panels:
            gt = np.asarray(Image.open(out / 'fixed_worst5' / ('B0_ord%03d_gt.png' % ordinal)).convert('RGB'))
            canvas = _panel([gt] + panels)
            Image.fromarray(canvas).save(out / 'fixed_worst5' / ('montage_ord%03d.png' % ordinal))
            Image.fromarray(canvas).resize(
                (canvas.shape[1] * 3, canvas.shape[0] * 3), Image.NEAREST).save(
                    out / 'fixed_worst5' / ('montage_ord%03d_up3x_nearest.png' % ordinal))

    with open(out / 'render_index.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=['source', 'subset', 'ordinal',
                                                    'image_md5', 'pose', 'diff_gain'])
        writer.writeheader()
        writer.writerows(index_rows)
    print('wrote', len(index_rows), 'renders to', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
