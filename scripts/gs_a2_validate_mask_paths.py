#!/usr/bin/env python3
"""GS-A2 gate: prove semantic + fallback mask paths on real bag frames.

Renders a few real frames with the frozen B11 terminal map (inference only, no
optimizer step) and runs the exact scene.gs_a2_dynamic_mask.build_train_mask
that the M/M+F arms consume.  LiDAR depth comes from the real derived bag
(prepare/validation_lidar), never synthetic.
"""
import json
import sys
from pathlib import Path

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A2_ROOT = WORKTREE / 'output/stage_sota/gs_a2'
A2_SOURCE = A2_ROOT / 'source/repo'
B11_ATTEMPT = (WORKTREE / 'output/s6/gs_host_b11/runs/seed0_on/attempts/'
               'attempt_20261104T060200Z_b11_s0_on')
FIXED40 = (WORKTREE / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
           'fixed40_eval_manifest.json')
OUT = A2_ROOT / 'prepare'
sys.path[:0] = [str(A2_SOURCE), str(A2_SOURCE / 'scripts'), str(WORKTREE)]


def _args_defaults():
    class A:
        pass
    a = A()
    for k, v in dict(
            iterations=30000, position_lr_init=1.6e-4, position_lr_final=1.6e-6,
            position_lr_delay_mult=0.01, position_lr_max_steps=30000,
            feature_lr=2.5e-3, opacity_lr=0.05, scaling_lr=5e-3,
            rotation_lr=1e-3, percent_dense=0.01, lambda_dssim=0.2,
            lambda_dist=0.0, lambda_normal=0.05, opacity_cull=0.05,
            densification_interval=100, opacity_reset_interval=3000,
            densify_from_iter=500, densify_until_iter=15000,
            densify_grad_threshold=2e-4, merge_pre_densify_stats=False,
            screen_prune_pre_densify_radii=False).items():
        setattr(a, k, v)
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


def main():
    import numpy as np
    import torch
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from scene.gs_a2_dynamic_mask import build_train_mask
    from utils import terminal_eval as te

    torch.manual_seed(0)
    manifest = json.loads(FIXED40.read_text())
    detections = json.loads(
        (A2_ROOT / 'prepare/semantic_detections.json').read_text())['detections']
    lidar_index = json.loads(
        (A2_ROOT / 'prepare/validation_lidar_index.json').read_text())['rows']
    lidar_index = [r for r in lidar_index if r['status'] == 'ok']
    czkpts = sorted((B11_ATTEMPT / 'b11_s0_on/terminal_checkpoint').glob('*.pth'))
    if len(czkpts) != 1:
        raise SystemExit('expected one terminal checkpoint: %s' % czkpts)
    model_args, iteration = torch.load(str(czkpts[0]), map_location='cuda',
                                       weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')

    fixed = te.load_manifest(str(FIXED40), verify_images=True)
    cameras = {e['image_md5']: (e, c)
               for e, c in zip(fixed['cameras'], te.build_cameras(fixed, device='cuda'))}
    rows = []
    for sample in lidar_index:
        group = sample['group']
        entry, cam = cameras[sample['image_md5']]
        lidar = np.load(sample['path'])['depth']
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
        rendered = torch.clamp(rets['render'], 0.0, 1.0)
        gt = torch.clamp(cam.original_image.to(rendered.device), 0.0, 1.0)
        boxes = list(detections.get(sample['image_md5']) or [])
        if group == 'fallback':
            boxes = []
        mask, stats = build_train_mask(rendered, gt, rets['surf_depth'].squeeze(),
                                       rets['rend_alpha'].squeeze(), lidar,
                                       sample['lidar_dt'], boxes)
        stats = dict(stats)
        stats.update(image_md5=sample['image_md5'], group=group,
                     lidar_points=int((lidar > 0).sum()),
                     lidar_dt=sample['lidar_dt'],
                     expected_mode='semantic' if group == 'semantic' else 'fallback_cc')
        stats['ok'] = (stats['mode'] == stats['expected_mode'] and stats['pixels'] > 0)
        rows.append(stats)
        print(group, sample['image_md5'][:8], stats['mode'], stats['pixels'],
              'ok=%s' % stats['ok'])
        _save_panel(entry, gt, mask, group)
    report = dict(schema='gs-a2-mask-validation-v1', samples=len(rows),
                  all_paths_ok=all(r['ok'] for r in rows),
                  checkpoint=str(czkpts[0]), checkpoint_iteration=int(iteration),
                  n_gaussians=int(gaussians.get_xyz.shape[0]), rows=rows)
    (OUT / 'mask_validation_report.json').write_text(
        json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(all_paths_ok=report['all_paths_ok'],
                          samples=report['samples'])))
    return 0 if report['all_paths_ok'] else 1


def _save_panel(entry, gt, mask, group):
    import numpy as np
    from PIL import Image
    base = (gt.permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
    overlay = base.copy()
    overlay[mask] = (0.35 * overlay[mask]
                     + 0.65 * np.array([255, 0, 0], dtype=np.float64)[None, :]).astype(np.uint8)
    panel = np.concatenate([base, overlay], axis=1)
    Image.fromarray(panel).save(
        OUT / ('mask_validation_%s_%s.jpg'
               % (group[:2], entry['image_md5'][:8])))


if __name__ == '__main__':
    raise SystemExit(main())
