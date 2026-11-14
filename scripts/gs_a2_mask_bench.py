#!/usr/bin/env python3
"""GS-A2 isolated GPU cost of the new modules (no training, no ROS).

Times, on the real validation frames and the real S-arm terminal map:
  * one forward render (reference cost of a frame),
  * build_train_mask on the same render (the M-arm per-arrival extra work),
  * clamp_runtime on the map (the S-arm per-step extra work).
Reported as median ms over repeated runs with explicit cuda synchronisation;
no data-wait is involved, so the numbers are GPU-only.
"""
import json
import statistics
import sys
import time
from pathlib import Path

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A2 = WORKTREE / 'output/stage_sota/gs_a2'
A2_SOURCE = A2 / 'source/repo'
B11 = (WORKTREE / 'output/s6/gs_host_b11/runs/seed0_on/attempts/'
       'attempt_20261104T060200Z_b11_s0_on/b11_s0_on/terminal_checkpoint')
FIXED40 = (WORKTREE / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
           'fixed40_eval_manifest.json')
REPEATS = 30
sys.path[:0] = [str(A2_SOURCE), str(A2_SOURCE / 'scripts'), str(WORKTREE)]


def main():
    import numpy as np
    import torch
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from scene.gs_a2_dynamic_mask import build_train_mask
    from scene.gs_a2_scale import clamp_runtime
    from utils import terminal_eval as te
    from gs_q1_render_quality import _args_defaults, _pipe

    ckpts = sorted(B11.glob('*.pth'))
    model_args, _ = torch.load(str(ckpts[0]), map_location='cuda',
                               weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    bg = torch.zeros(3, device='cuda')
    fixed = te.load_manifest(str(FIXED40), verify_images=True)
    cams = te.build_cameras(fixed, device='cuda')
    det = json.loads((A2 / 'prepare/semantic_detections.json').read_text())['detections']
    lidx = [r for r in json.loads(
        (A2 / 'prepare/validation_lidar_index.json').read_text())['rows']
        if r['status'] == 'ok']


    def timed(fn, reps=REPEATS):
        torch.cuda.synchronize()
        out = []
        for _ in range(reps):
            t0 = time.perf_counter()
            fn()
            torch.cuda.synchronize()
            out.append((time.perf_counter() - t0) * 1000.0)
        out.sort()
        return dict(median_ms=statistics.median(out),
                    p10_ms=out[int(0.1 * (len(out) - 1))],
                    p90_ms=out[int(0.9 * (len(out) - 1))])

    rows = []
    by_md5 = {c.image_md5: c for c in cams}
    for sample in lidx:
        cam = by_md5[sample['image_md5']]
        lidar = torch.from_numpy(np.load(sample['path'])['depth']).cuda()
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, bg, scaling_modifier=1.0)
            rendered = torch.clamp(rets['render'], 0.0, 1.0)
            gt = torch.clamp(cam.original_image, 0.0, 1.0)
            depth = rets['surf_depth'].squeeze()
            alpha = rets['rend_alpha'].squeeze()
        boxes = list(det.get(sample['image_md5']) or [])
        timing = dict(
            image_md5=sample['image_md5'], group=sample['group'],
            render=timed(lambda: render(cam, gaussians, pipe, bg,
                                        scaling_modifier=1.0)),
            mask_semantic=timed(lambda: build_train_mask(
                rendered, gt, depth, alpha, lidar, 0.0, boxes)),
            mask_fallback=timed(lambda: build_train_mask(
                rendered, gt, depth, alpha, lidar, 0.0, [])),
        )
        rows.append(timing)
    clamp = timed(lambda: clamp_runtime(gaussians, 0.25))
    report = dict(
        schema='gs-a2-mask-bench-v1', repeats=REPEATS,
        checkpoint=str(ckpts[0]), n_gaussians=int(gaussians.get_xyz.shape[0]),
        frames=rows, clamp_runtime=clamp,
        render_median_ms=statistics.median([r['render']['median_ms'] for r in rows]),
        mask_semantic_median_ms=statistics.median(
            [r['mask_semantic']['median_ms'] for r in rows]),
        mask_fallback_median_ms=statistics.median(
            [r['mask_fallback']['median_ms'] for r in rows]))
    (A2 / 'results/mask_bench.json').write_text(
        json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'frames'}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
