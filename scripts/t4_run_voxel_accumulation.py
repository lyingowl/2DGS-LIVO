"""C-T4-2 (plan.md §10.5): residual-only 2D mask -> 3D back-projection ->
temporal voxel accumulation over the full D-01 window (kf150-299, 150 frames).

Unlike scripts/t3_extract_masks.py (which only re-renders the 15 user-annotated
frames), this script re-renders every frame in the window so the voxel map
gets a real hit-count signal across the whole replay, not just the labelled
subset.

Uses DynamicVoxelMap in its unordered/offline mode (ordered=False): per the
class docstring, offline replay samples fixed keyframes and should accumulate
distinct source-time hits over the full window rather than apply the live
recency/out-of-order gating meant for streaming ingestion. Confirmation is by
hit-count (+ optional source-time span) alone; no per-frame decay/pruning.

Usage:
  python scripts/t4_run_voxel_accumulation.py \
      --model_dir output/S3_D01_train --out_dir output/stage4_voxel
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
from replay_bridge import _keyframe_to_camera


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


def build_camera(kf_dir, kf):
    rec = load_keyframe_record(kf_dir, kf)
    cam = _keyframe_to_camera(rec, cam_id=0, replay_index=kf)
    cam.image = torch.from_numpy(
        np.asarray(rec['image'], dtype=np.float32) / 255.0).permute(2, 0, 1).cuda()
    return cam


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model_dir', default=str(REPO / 'output/S3_D01_train'))
    ap.add_argument('--iteration', type=int, default=1000)
    ap.add_argument('--kf_dir',
                    default=str(REPO / 'output/record_run_v3/recordings/run_003/keyframes'))
    ap.add_argument('--start_kf', type=int, default=150)
    ap.add_argument('--n_frames', type=int, default=150)
    # frozen to match S3.1 exactly (plan.md §10.3)
    ap.add_argument('--residual_quantile', type=float, default=0.7)
    ap.add_argument('--residual_dilate', type=int, default=5)
    ap.add_argument('--residual_abs', type=float, default=0.0)
    # voxel params (first round, plan.md §10.3)
    ap.add_argument('--voxel_size', type=float, default=0.1)
    ap.add_argument('--min_hits', type=int, default=3)
    ap.add_argument('--min_observation_dt', type=float, default=0.01)
    ap.add_argument('--min_observation_span_sec', type=float, default=0.0)
    ap.add_argument('--out_dir', default=str(REPO / 'output/stage4_voxel'))
    args = ap.parse_args()

    ply = str(Path(args.model_dir) / 'point_cloud' / f'iteration_{args.iteration}' / 'point_cloud.ply')
    assert Path(ply).exists(), f'PLY not found: {ply}'

    gaussians = GaussianModel(sh_degree=3)
    gaussians.load_ply(ply)
    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    print(f'[t4] loaded {gaussians.get_xyz.shape[0]} Gaussians from {ply}', flush=True)

    # max_age_sec is a required positive constructor arg but is not used for
    # trimming/pruning in unordered mode (see DynamicVoxelMap._trim_observations
    # and ._is_confirmed) -- confirmation here is hit-count + span only.
    voxel_map = ts.DynamicVoxelMap(
        voxel_size=args.voxel_size, min_hits=args.min_hits, max_age_sec=1.0,
        min_observation_dt=args.min_observation_dt,
        min_observation_span_sec=args.min_observation_span_sec, ordered=False)

    stats_per_frame = []
    last_ts = None
    for i, kf in enumerate(range(args.start_kf, args.start_kf + args.n_frames)):
        cam = build_camera(args.kf_dir, kf)
        with torch.no_grad():
            out = render(cam, gaussians, pipe, bg)
        render_img = out['render']
        gt = cam.image
        residual_map = torch.mean(torch.abs(render_img - gt), dim=0)
        res_mask, res_thr = ts._build_residual_dynamic_mask(
            residual_map, args.residual_quantile, args.residual_dilate, args.residual_abs)
        surf_depth = out['surf_depth'].squeeze(0)
        points = ts._dynamic_mask_to_world_points(res_mask, surf_depth, cam)
        last_ts = float(cam.ts)
        voxel_map.update(points, observation_ts=last_ts)

        stats_per_frame.append({'kf': int(kf), 'ts': last_ts,
                                'seed_points': int(len(points)),
                                'residual_pixels': int(res_mask.sum().item())})
        if (i + 1) % 10 == 0 or i == args.n_frames - 1:
            n_total = len(voxel_map.cells)
            n_high = sum(1 for c in voxel_map.cells.values()
                        if len(c['observation_ts']) >= args.min_hits)
            print(f'[t4] frame {i + 1}/{args.n_frames} kf{kf}: seed_pts={len(points)} '
                  f'total_voxels={n_total} high_hit={n_high}', flush=True)

    centres, confidence, ages = voxel_map.confirmed(last_ts)

    hit_hist = {}
    for cell in voxel_map.cells.values():
        n = len(cell['observation_ts'])
        hit_hist[n] = hit_hist.get(n, 0) + 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / 'voxel_map.pkl', 'wb') as f:
        pickle.dump({
            'centres': centres, 'confidence': confidence, 'ages': ages,
            'voxel_size': args.voxel_size, 'min_hits': args.min_hits,
            'cells': {key: {'hits': len(cell['observation_ts']),
                            'observation_ts': cell['observation_ts']}
                     for key, cell in voxel_map.cells.items()},
        }, f)

    stats = {
        'script': 't4_run_voxel_accumulation',
        'model_dir': args.model_dir, 'iteration': args.iteration,
        'window': f'kf{args.start_kf}-{args.start_kf + args.n_frames - 1}',
        'n_frames': args.n_frames,
        'funnel_params': {'residual_quantile': args.residual_quantile,
                          'residual_dilate': args.residual_dilate,
                          'residual_abs': args.residual_abs},
        'voxel_params': {'voxel_size': args.voxel_size, 'min_hits': args.min_hits,
                         'min_observation_dt': args.min_observation_dt,
                         'min_observation_span_sec': args.min_observation_span_sec,
                         'ordered': False},
        'total_voxels': len(voxel_map.cells),
        'high_hit_voxels': int(len(centres)),
        'hit_count_histogram': {str(k): v for k, v in sorted(hit_hist.items())},
        'dropped_invalid_ts': int(voxel_map.dropped_invalid_ts),
        'accepted_out_of_order': int(voxel_map.accepted_out_of_order),
        'per_frame': stats_per_frame,
    }
    (out_dir / 'voxel_stats.json').write_text(json.dumps(stats, indent=2, default=str))
    print(f'[t4] wrote {out_dir / "voxel_map.pkl"} and voxel_stats.json', flush=True)
    print(f'[t4] total_voxels={len(voxel_map.cells)} high_hit_voxels={len(centres)}', flush=True)


if __name__ == '__main__':
    main()
