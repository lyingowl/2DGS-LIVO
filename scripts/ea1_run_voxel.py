"""E-A1 体素累积（与 E-B1 C-B1-4 同协议；plan §9.15 阶段 2 + §9.13.1 裁判）。

- mask seed   = combined = residual(S3.1 q0.7 dil5) AND semantic_d5（磁盘产物，ea1_run 产出）
- 反投影深度 = LRRU dense（`output/eb1/dense_depth/kf{id:06d}_dense.npy`，E-B1 遗留产物，
  只读复用——与 C-B1-4 同源，保证 voxel P/R 直接可比）
- voxel 参数 = voxel_size=0.1, min_hits=3, max_age_sec=1.0, min_observation_dt=0.01,
  min_observation_span_sec=0.0, ordered=False（C-B1-4 协议，同 E-B1）
- 评估：scripts/t4_eval_voxel_pr.py

运行（gs_env, CUDA）：
  conda run --no-capture-output -n gs_env python -B scripts/ea1_run_voxel.py
"""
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

MODEL_DIR = REPO / 'output/S3_D01_train'
ITER = 1000
KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
MASKS_DIR = REPO / 'output/ea1/yolo_masks/combined_d5'
DENSE_DIR = REPO / 'output/eb1/dense_depth'
OUT_DIR = REPO / 'output/ea1'
START_KF, N_FRAMES = 150, 150


def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def main():
    ply = MODEL_DIR / 'point_cloud' / f'iteration_{ITER}' / 'point_cloud.ply'
    assert ply.exists(), ply
    gaussians = GaussianModel(sh_degree=3)
    gaussians.load_ply(str(ply))
    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    print(f'[ea1-voxel] loaded {gaussians.get_xyz.shape[0]} Gaussians from {ply}', flush=True)

    voxel_map = ts.DynamicVoxelMap(
        voxel_size=0.1, min_hits=3, max_age_sec=1.0,
        min_observation_dt=0.01, min_observation_span_sec=0.0, ordered=False)

    stats_per_frame = []
    last_ts = None
    for i, kf in enumerate(range(START_KF, START_KF + N_FRAMES)):
        rec = np.load(KF_DIR / f'{kf:06d}.npz', allow_pickle=True)
        recd = {k: rec[k] for k in rec.files}
        cam = _keyframe_to_camera(recd, cam_id=0, replay_index=kf)
        cam.image = torch.from_numpy(np.asarray(recd['image'], dtype=np.float32) / 255.0
                                     ).permute(2, 0, 1).cuda()
        with torch.no_grad():
            out = render(cam, gaussians, pipe, bg)

        mask_png = MASKS_DIR / f'kf{kf:06d}.png'
        from PIL import Image
        combined = np.asarray(Image.open(mask_png).convert('L')) > 127.5
        dense_np = np.load(DENSE_DIR / f'kf{kf:06d}_dense.npy', allow_pickle=False)
        dense = torch.from_numpy(np.asarray(dense_np, dtype=np.float32)).cuda()
        comb_t = torch.from_numpy(combined).cuda()
        points = ts._dynamic_mask_to_world_points(comb_t, dense, cam)
        last_ts = float(cam.ts)
        voxel_map.update(points, observation_ts=last_ts)
        stats_per_frame.append({'kf': int(kf), 'ts': last_ts,
                                'seed_points': int(len(points)),
                                'combined_pixels': int(combined.sum())})
        if (i + 1) % 25 == 0 or i == N_FRAMES - 1:
            n_high = sum(1 for c in voxel_map.cells.values()
                         if len(c['observation_ts']) >= 3)
            print(f'[ea1-voxel] frame {i + 1}/{N_FRAMES} kf{kf}: seed_pts={len(points)} '
                  f'high_hit={n_high}', flush=True)

    centres, confidence, ages = voxel_map.confirmed(last_ts)
    hit_hist = {}
    for cell in voxel_map.cells.values():
        n = len(cell['observation_ts'])
        hit_hist[n] = hit_hist.get(n, 0) + 1

    with open(OUT_DIR / 'voxel_map_ea1.pkl', 'wb') as f:
        pickle.dump({'centres': centres, 'confidence': confidence, 'ages': ages,
                     'voxel_size': 0.1, 'min_hits': 3,
                     'cells': {key: {'hits': len(c['observation_ts']),
                                     'observation_ts': c['observation_ts']}
                               for key, c in voxel_map.cells.items()}}, f)
    stats = {
        'script': 'ea1_run_voxel', 'date': '2026-09-06',
        'mask_seed': 'combined_d5 (residual S3.1 AND semantic_d5 YOLOv8n-pose)',
        'backproject_depth': 'LRRU dense (output/eb1/dense_depth, E-B1 legacy, reused read-only)',
        'window': f'kf{START_KF}-{START_KF + N_FRAMES - 1}', 'n_frames': N_FRAMES,
        'voxel_params': {'voxel_size': 0.1, 'min_hits': 3, 'max_age_sec': 1.0,
                         'min_observation_dt': 0.01, 'min_observation_span_sec': 0.0,
                         'ordered': False},
        'total_voxels': len(voxel_map.cells), 'high_hit_voxels': int(len(centres)),
        'hit_count_histogram': {str(k): v for k, v in sorted(hit_hist.items())},
        'per_frame': stats_per_frame,
    }
    (OUT_DIR / 'voxel_ea1_stats.json').write_text(json.dumps(stats, indent=2, default=str))
    print(f'[ea1-voxel] wrote voxel_map_ea1.pkl / voxel_ea1_stats.json '
          f'(total={len(voxel_map.cells)} high_hit={len(centres)})', flush=True)


if __name__ == '__main__':
    main()
