"""E-T4-R2 Day 2：体素累积（docs/stage4/et4_r2_protocol.md §2/§7，冻结参数）。

Seed: output/et4_r2/combined_masks_d5/（E-A1 combined d5）
深度: output/et4_r2/lidar_sparse_depth/（run_003 keyframes lidar_depth，稀疏）
体素: voxel_size=0.1, min_hits=3, max_age_sec=5.0, min_observation_dt=0.01,
      min_observation_span_sec=0.01, ordered=True   (half-life=5 → max_age_sec=5.0)

统计：confirmed voxels、high_hit(>=3)、trim/拒绝计数（dropped_invalid_ts /
dropped_out_of_order / accepted_out_of_order）。

运行（gs_env, CUDA 无需——纯 numpy/CPU）：
  conda run -n gs_env python -B scripts/et4_r2_run_voxel.py
"""
import json
import pickle
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np
import torch
from PIL import Image

import train_slam as ts
from replay_bridge import _keyframe_to_camera

OUT = REPO / 'output/et4_r2'
KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
START_KF, N_FRAMES = 150, 150
VOXEL, MIN_HITS, MAX_AGE, MIN_DT, SPAN = 0.1, 3, 5.0, 0.01, 0.01


def main():
    print(f'[et4-r2-voxel] params voxel={VOXEL} min_hits={MIN_HITS} '
          f'max_age={MAX_AGE} min_dt={MIN_DT} span={SPAN} ordered=True', flush=True)
    voxel_map = ts.DynamicVoxelMap(
        voxel_size=VOXEL, min_hits=MIN_HITS, max_age_sec=MAX_AGE,
        min_observation_dt=MIN_DT, min_observation_span_sec=SPAN, ordered=True)

    stats = []
    last_ts = None
    for i, kf in enumerate(range(START_KF, START_KF + N_FRAMES)):
        mask = np.asarray(Image.open(OUT / 'combined_masks_d5' / f'kf{kf:06d}.png')
                          .convert('L')) > 127.5
        ld = np.load(OUT / 'lidar_sparse_depth' / f'kf{kf:06d}.npy', allow_pickle=False)
        rec = np.load(KF_DIR / f'{kf:06d}.npz', allow_pickle=False)
        recd = {key: rec[key] for key in rec.files}
        cam = _keyframe_to_camera(recd, cam_id=0, replay_index=kf)
        ts_ = float(cam.ts)
        # LiDAR 稀疏深度 → 只保留有深度支撑的种子像素，反投影（与 E-T4 同 w2c 约定）
        ld_t = torch.from_numpy(np.asarray(ld, dtype=np.float32))
        mask_t = torch.from_numpy(np.asarray(mask, dtype=bool))
        points = ts._dynamic_mask_to_world_points(mask_t, ld_t, cam)
        last_ts = ts_
        voxel_map.update(points, observation_ts=ts_)
        stats.append({'kf': int(kf), 'ts': ts_,
                      'seed_points': int(len(points)),
                      'combined_pixels': int(mask.sum())})
        if (i + 1) % 25 == 0 or i == N_FRAMES - 1:
            n_high = sum(1 for c in voxel_map.cells.values()
                         if len(c['observation_ts']) >= MIN_HITS)
            print(f'[et4-r2-voxel] frame {i + 1}/{N_FRAMES} kf{kf}: '
                  f'seed_pts={len(points)} high_hit={n_high}', flush=True)

    centres, confidence, ages = voxel_map.confirmed(last_ts)
    hit_hist = {}
    for cell in voxel_map.cells.values():
        n = len(cell['observation_ts'])
        hit_hist[n] = hit_hist.get(n, 0) + 1

    with open(OUT / 'voxel_map_et4_r2.pkl', 'wb') as f:
        pickle.dump({'centres': centres, 'confidence': confidence, 'ages': ages,
                     'voxel_size': VOXEL, 'min_hits': MIN_HITS,
                     'cells': {key: {'hits': len(c['observation_ts']),
                                     'observation_ts': c['observation_ts']}
                               for key, c in voxel_map.cells.items()}}, f)
    summary = {
        'script': 'et4_r2_run_voxel', 'date': '2026-09-06',
        'mask_seed': 'E-A1 combined_d5 (residual AND YOLO semantic d5)',
        'backproject_depth': 'LiDAR sparse (run_003 keyframes lidar_depth)',
        'window': f'kf{START_KF}-{START_KF + N_FRAMES - 1}', 'n_frames': N_FRAMES,
        'voxel_params': {'voxel_size': VOXEL, 'min_hits': MIN_HITS,
                         'max_age_sec': MAX_AGE, 'min_observation_dt': MIN_DT,
                         'min_observation_span_sec': SPAN, 'ordered': True},
        'total_voxels': int(len(voxel_map.cells)),
        'high_hit_voxels': int(len(centres)),
        'hit_count_histogram': {str(k): v for k, v in sorted(hit_hist.items())},
        'dropped_invalid_ts': int(voxel_map.dropped_invalid_ts),
        'dropped_out_of_order': int(voxel_map.dropped_out_of_order),
        'accepted_out_of_order': int(voxel_map.accepted_out_of_order),
        'per_frame': stats,
    }
    (OUT / 'voxel_et4_r2_stats.json').write_text(json.dumps(summary, indent=2, default=str))
    print(f'[et4-r2-voxel] total={len(voxel_map.cells)} high_hit={len(centres)} '
          f'out_of_order_dropped={summary["dropped_out_of_order"]} '
          f'invalid_ts_dropped={summary["dropped_invalid_ts"]}', flush=True)
    print(f'[et4-r2-voxel] -> {OUT}/voxel_map_et4_r2.pkl / voxel_et4_r2_stats.json', flush=True)


if __name__ == '__main__':
    main()
