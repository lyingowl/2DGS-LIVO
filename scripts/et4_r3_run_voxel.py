"""E-T4-R3 臂 A/B 体素累积（docs/stage4/et4_r3_protocol.md §2，冻结参数）。

需 CUDA（渲染 surf_depth）。Seed = E-A1 combined_d5（150 帧，只读复用）；
反投影深度 = S3_D01_train iter1000 的 render() surf_depth（pipe.depth_ratio=0.0）。

  --arm A: ordered=False, max_age=1.0, span=0.0 （复现 E-A1 离线诊断口径）
  --arm B: ordered=True,  max_age=5.0, span=0.01（5 s TTL 窗口；逐评估帧快照）

臂 B 快照：在每个评估帧 kf∈{150,160,...,290} 处理完毕后 confirmed(ts_kf) 存
  output/et4_r3/B_ordered/snapshots/voxel_map_kf{kf}.pkl

运行（gs_env, CUDA）：
  conda run -n gs_env python -B scripts/et4_r3_run_voxel.py --arm A
  conda run -n gs_env python -B scripts/et4_r3_run_voxel.py --arm B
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
from PIL import Image

import train_slam as ts
from gaussian_renderer import render
from scene.gaussian_model import GaussianModel
from replay_bridge import _keyframe_to_camera

MODEL_DIR = REPO / 'output/S3_D01_train'
ITER = 1000
KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
MASKS_DIR = REPO / 'output/ea1/yolo_masks/combined_d5'
OUT = REPO / 'output/et4_r3'
START_KF, N_FRAMES = 150, 150
EVAL_KFS = sorted(range(150, 300, 10))          # 15 个评估帧
VOXEL, MIN_HITS, MIN_DT = 0.1, 3, 0.01
ARM_PARAMS = {'A': dict(ordered=False, max_age=1.0, span=0.0,
                        folder='A_unordered'),
              'B': dict(ordered=True, max_age=5.0, span=0.01,
                        folder='B_ordered')}


def make_pipeline():
    pipe = types.SimpleNamespace()
    pipe.compute_cov3D_python = False
    pipe.convert_SHs_python = False
    pipe.depth_ratio = 0.0
    pipe.debug = False
    return pipe


def dump_voxel_map(voxel_map, path, now_ts):
    centres, confidence, ages = voxel_map.confirmed(now_ts)
    with open(path, 'wb') as f:
        pickle.dump({'centres': centres, 'confidence': confidence, 'ages': ages,
                     'voxel_size': VOXEL, 'min_hits': MIN_HITS,
                     'cells': {key: {'hits': len(c['observation_ts']),
                                     'observation_ts': c['observation_ts']}
                               for key, c in voxel_map.cells.items()}}, f)
    return int(len(centres))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--arm', choices=['A', 'B'], required=True)
    args = ap.parse_args()
    p = ARM_PARAMS[args.arm]
    out_dir = OUT / p['folder']
    out_dir.mkdir(parents=True, exist_ok=True)
    snap_dir = out_dir / 'snapshots'
    if args.arm == 'B':
        snap_dir.mkdir(parents=True, exist_ok=True)

    ply = MODEL_DIR / 'point_cloud' / f'iteration_{ITER}' / 'point_cloud.ply'
    assert ply.exists(), ply
    gaussians = GaussianModel(sh_degree=3)
    gaussians.load_ply(str(ply))
    pipe = make_pipeline()
    bg = torch.zeros(3, device='cuda')
    print(f'[et4-r3-{args.arm}] loaded {gaussians.get_xyz.shape[0]} Gaussians; '
          f'ordered={p["ordered"]} max_age={p["max_age"]} span={p["span"]}', flush=True)

    voxel_map = ts.DynamicVoxelMap(
        voxel_size=VOXEL, min_hits=MIN_HITS, max_age_sec=p['max_age'],
        min_observation_dt=MIN_DT, min_observation_span_sec=p['span'], ordered=p['ordered'])

    per_frame = []
    snap_meta = []
    last_ts = None
    for i, kf in enumerate(range(START_KF, START_KF + N_FRAMES)):
        rec = np.load(KF_DIR / f'{kf:06d}.npz', allow_pickle=False)
        recd = {key: rec[key] for key in rec.files}
        cam = _keyframe_to_camera(recd, cam_id=0, replay_index=kf)
        cam.image = torch.from_numpy(np.asarray(recd['image'], dtype=np.float32) / 255.0
                                     ).permute(2, 0, 1).cuda()
        with torch.no_grad():
            out = render(cam, gaussians, pipe, bg)
        surf_depth = out['surf_depth'].squeeze(0)
        mask = np.asarray(Image.open(MASKS_DIR / f'kf{kf:06d}.png').convert('L')) > 127.5
        points = ts._dynamic_mask_to_world_points(
            torch.from_numpy(mask.astype(bool)).cuda(), surf_depth, cam)
        last_ts = float(cam.ts)
        voxel_map.update(points, observation_ts=last_ts)
        per_frame.append({'kf': int(kf), 'ts': last_ts,
                          'seed_points': int(len(points)),
                          'combined_pixels': int(mask.sum())})
        if args.arm == 'B' and kf in EVAL_KFS:
            n_conf = dump_voxel_map(voxel_map, snap_dir / f'voxel_map_kf{kf}.pkl', last_ts)
            snap_meta.append({'kf': int(kf), 'ts': last_ts,
                              'confirmed_voxels': n_conf})
        if (i + 1) % 25 == 0 or i == N_FRAMES - 1:
            n_high = sum(1 for c in voxel_map.cells.values()
                         if len(c['observation_ts']) >= MIN_HITS)
            print(f'[et4-r3-{args.arm}] frame {i + 1}/{N_FRAMES} kf{kf}: '
                  f'seed_pts={len(points)} high_hit={n_high}', flush=True)

    map_path = out_dir / ('voxel_map.pkl' if args.arm == 'A' else 'voxel_map_last.pkl')
    n_conf_final = dump_voxel_map(voxel_map, map_path, last_ts)
    hit_hist = {}
    for cell in voxel_map.cells.values():
        n = len(cell['observation_ts'])
        hit_hist[n] = hit_hist.get(n, 0) + 1
    stats = {
        'script': 'et4_r3_run_voxel', 'arm': args.arm,
        'seed': 'E-A1 combined_d5',
        'backproject_depth': f'surf_depth (render, model iter{ITER}, depth_ratio=0.0)',
        'window': f'kf{START_KF}-{START_KF + N_FRAMES - 1}', 'n_frames': N_FRAMES,
        'params': {'voxel_size': VOXEL, 'min_hits': MIN_HITS, 'min_observation_dt': MIN_DT,
                   'max_age_sec': p['max_age'], 'min_observation_span_sec': p['span'],
                   'ordered': p['ordered']},
        'total_voxels': int(len(voxel_map.cells)),
        'high_hit_voxels': int(n_conf_final),
        'hit_count_histogram': {str(k): v for k, v in sorted(hit_hist.items())},
        'dropped_invalid_ts': int(voxel_map.dropped_invalid_ts),
        'dropped_out_of_order': int(voxel_map.dropped_out_of_order),
        'accepted_out_of_order': int(voxel_map.accepted_out_of_order),
        'seed_points_total': int(sum(f['seed_points'] for f in per_frame)),
        'per_frame': per_frame,
        'snapshots_meta': snap_meta,
    }
    (out_dir / 'voxel_stats.json').write_text(json.dumps(stats, indent=2, default=str))
    print(f'[et4-r3-{args.arm}] total={len(voxel_map.cells)} high_hit(final)={n_conf_final} '
          f'seed_total={stats["seed_points_total"]} '
          f'out_of_order_dropped={stats["dropped_out_of_order"]}', flush=True)
    print(f'[et4-r3-{args.arm}] wrote {map_path} ' + ('+ snapshots' if snap_meta else ''), flush=True)


if __name__ == '__main__':
    main()
