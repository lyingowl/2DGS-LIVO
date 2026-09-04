"""E-B1 C-B1-4 (plan.md §9.4): combined 2D mask -> 3D back-projection ->
temporal voxel accumulation over the D-01 window, back-projected with LRRU
dense depth.

Differences vs scripts/t4_run_voxel_accumulation.py (the E-T4 residual-only
baseline that reached voxel P=0.092):
  - mask seed      = combined = residual(0.7) AND depth_dense_gate(0.3 m)
  - back-projection depth = LRRU dense depth map (C-B1-1), not sparse surf_depth
The training model is the E-B1 dense-trained model (output/eb1/training/model).

Outputs:
  output/eb1/C-B1-4_voxel_map.pkl, voxel_stats.json
Usage (gs_env, CUDA):
  python scripts/eb1_run_voxel.py \
      --model_dir output/eb1/training/model --out_dir output/eb1
"""
import argparse
import json
import pickle
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np
import torch

import train_slam as ts
from gaussian_renderer import render
from scene.gaussian_model import GaussianModel
from replay_bridge import _keyframe_to_camera, _load_dense_depth_map

MODEL_DEFAULT = str(REPO / 'output/eb1/training/model')
KF_DIR_DEFAULT = str(REPO / 'output/record_run_v3/recordings/run_003/keyframes')
DENSE_DIR_DEFAULT = str(REPO / 'output/eb1/dense_depth')


def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def load_keyframe_record(kf_dir, kf):
    d = np.load(str(Path(kf_dir) / f'{kf:06d}.npz'), allow_pickle=True)
    return {k: d[k] for k in d.files}


def build_camera(kf_dir, kf, dense_depth_dir=None):
    rec = load_keyframe_record(kf_dir, kf)
    cam = _keyframe_to_camera(rec, cam_id=0, replay_index=kf,
                              dense_depth_dir=dense_depth_dir)
    cam.image = torch.from_numpy(
        np.asarray(rec['image'], dtype=np.float32) / 255.0).permute(2, 0, 1).cuda()
    return cam


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model_dir', default=MODEL_DEFAULT)
    ap.add_argument('--iteration', type=int, default=1000)
    ap.add_argument('--kf_dir', default=KF_DIR_DEFAULT)
    ap.add_argument('--dense_depth_dir', default=DENSE_DIR_DEFAULT)
    ap.add_argument('--start_kf', type=int, default=150)
    ap.add_argument('--n_frames', type=int, default=150)
    ap.add_argument('--residual_quantile', type=float, default=0.7)
    ap.add_argument('--residual_dilate', type=int, default=5)
    ap.add_argument('--residual_abs', type=float, default=0.0)
    ap.add_argument('--depth_thr', type=float, default=0.3)
    ap.add_argument('--depth_min_alpha', type=float, default=0.5)
    ap.add_argument('--depth_grad_thr', type=float, default=0.0,
                    help='D-2 (plan.md §9.11): exclude depth pixels with |grad| > thr (m/px) '
                         'from the depth gate (seed mask); 0 = disabled.')
    ap.add_argument('--erode_k', type=int, default=0,
                    help='D-1 (plan.md §9.11): erode the combined seed mask by an odd kernel; '
                         '0/1 = disabled.')
    ap.add_argument('--out_prefix', default='C-B1-4',
                    help='output file prefix (map/stats/metrics filenames); C-B1-4 keeps the '
                         'original E-B1 names, branch-D runs use e.g. voxel_d1_k3.')
    ap.add_argument('--voxel_size', type=float, default=0.1)
    ap.add_argument('--min_hits', type=int, default=3)
    ap.add_argument('--min_observation_dt', type=float, default=0.01)
    ap.add_argument('--min_observation_span_sec', type=float, default=0.0)
    ap.add_argument('--out_dir', default=str(REPO / 'output/eb1'))
    args = ap.parse_args()

    dense_dir = args.dense_depth_dir or None
    ply = str(Path(args.model_dir) / 'point_cloud' / f'iteration_{args.iteration}' / 'point_cloud.ply')
    assert Path(ply).exists(), f'PLY not found: {ply}'

    gaussians = GaussianModel(sh_degree=3)
    gaussians.load_ply(ply)
    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    print(f'[C-B1-4] loaded {gaussians.get_xyz.shape[0]} Gaussians from {ply}', flush=True)
    print(f'[C-B1-4] mask=combined, backprojection depth=LRRU dense ({dense_dir})', flush=True)

    voxel_map = ts.DynamicVoxelMap(
        voxel_size=args.voxel_size, min_hits=args.min_hits, max_age_sec=1.0,
        min_observation_dt=args.min_observation_dt,
        min_observation_span_sec=args.min_observation_span_sec, ordered=False)

    stats_per_frame = []
    last_ts = None
    for i, kf in enumerate(range(args.start_kf, args.start_kf + args.n_frames)):
        cam = build_camera(args.kf_dir, kf, dense_depth_dir=dense_dir)
        dense = getattr(cam, 'lidar_depth', None)          # LRRU dense map (or None)
        with torch.no_grad():
            out = render(cam, gaussians, pipe, bg)
        residual_map = torch.mean(torch.abs(out['render'] - cam.image), dim=0)
        res_mask, res_thr = ts._build_residual_dynamic_mask(
            residual_map, args.residual_quantile, args.residual_dilate, args.residual_abs)
        surf_depth = out['surf_depth'].squeeze(0)
        if dense is not None and dense.shape != surf_depth.shape:
            dense = torch.nn.functional.interpolate(
                dense[None, None], size=surf_depth.shape, mode='nearest').squeeze()
        if dense is not None:
            depth_mask, _, _ = ts._build_depth_dynamic_mask(
                surf_depth, dense, args.depth_thr, 0,
                out['rend_alpha'].squeeze(0), args.depth_min_alpha)
            if float(args.depth_grad_thr) > 0.0:
                z = dense.clone()
                z[~(torch.isfinite(z) & (z > 0.0))] = float('nan')
                gx, gy = torch.gradient(z)
                reliable = (torch.isfinite(z) & torch.isfinite(gx) & torch.isfinite(gy)
                            & (torch.sqrt(gx * gx + gy * gy) <= float(args.depth_grad_thr)))
                depth_mask = depth_mask & reliable
            combined = res_mask & depth_mask
            if int(args.erode_k) > 1:
                k = int(args.erode_k)
                if k % 2 == 0:
                    k += 1
                combined = (-torch.nn.functional.max_pool2d(
                    (-combined.float())[None, None], kernel_size=k, stride=1,
                    padding=k // 2)[0, 0]) > 0.5
            # back-project with the same dense depth used for the gate
            points = ts._dynamic_mask_to_world_points(combined, dense, cam)
        else:
            combined = res_mask
            points = ts._dynamic_mask_to_world_points(combined, surf_depth, cam)
        last_ts = float(cam.ts)
        voxel_map.update(points, observation_ts=last_ts)
        stats_per_frame.append({'kf': int(kf), 'ts': last_ts,
                                'seed_points': int(len(points)),
                                'residual_pixels': int(res_mask.sum().item()),
                                'combined_pixels': int(combined.sum().item())})
        if (i + 1) % 10 == 0 or i == args.n_frames - 1:
            n_high = sum(1 for c in voxel_map.cells.values()
                         if len(c['observation_ts']) >= args.min_hits)
            print(f'[C-B1-4] frame {i + 1}/{args.n_frames} kf{kf}: seed_pts={len(points)} '
                  f'high_hit={n_high}', flush=True)

    centres, confidence, ages = voxel_map.confirmed(last_ts)
    hit_hist = {}
    for cell in voxel_map.cells.values():
        n = len(cell['observation_ts'])
        hit_hist[n] = hit_hist.get(n, 0) + 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = args.out_prefix
    with open(out_dir / f'{prefix}_voxel_map.pkl', 'wb') as f:
        pickle.dump({
            'centres': centres, 'confidence': confidence, 'ages': ages,
            'voxel_size': args.voxel_size, 'min_hits': args.min_hits,
            'cells': {key: {'hits': len(cell['observation_ts']),
                            'observation_ts': cell['observation_ts']}
                     for key, cell in voxel_map.cells.items()},
        }, f)

    stats = {
        'script': 'eb1_run_voxel',
        'out_prefix': prefix,
        'model_dir': args.model_dir, 'iteration': args.iteration,
        'mask_source': f'combined (residual AND dense-depth gate){", eroded k=%d" % args.erode_k if int(args.erode_k) > 1 else ""}',
        'backproject_depth': 'LRRU dense',
        'window': f'kf{args.start_kf}-{args.start_kf + args.n_frames - 1}',
        'n_frames': args.n_frames,
        'funnel_params': {'residual_quantile': args.residual_quantile,
                          'residual_dilate': args.residual_dilate,
                          'residual_abs': args.residual_abs,
                          'depth_thr': args.depth_thr,
                          'depth_min_alpha': args.depth_min_alpha,
                          'depth_grad_thr': args.depth_grad_thr,
                          'erode_k': args.erode_k},
        'voxel_params': {'voxel_size': args.voxel_size, 'min_hits': args.min_hits,
                         'min_observation_dt': args.min_observation_dt,
                         'min_observation_span_sec': args.min_observation_span_sec,
                         'ordered': False},
        'total_voxels': len(voxel_map.cells),
        'high_hit_voxels': int(len(centres)),
        'hit_count_histogram': {str(k): v for k, v in sorted(hit_hist.items())},
        'per_frame': stats_per_frame,
    }
    (out_dir / f'{prefix}_voxel_stats.json').write_text(json.dumps(stats, indent=2, default=str))
    print(f'[C-B1-4] wrote {out_dir}/{prefix}_voxel_map.pkl and {prefix}_voxel_stats.json', flush=True)
    print(f'[C-B1-4] total_voxels={len(voxel_map.cells)} high_hit_voxels={len(centres)}', flush=True)


if __name__ == '__main__':
    main()
