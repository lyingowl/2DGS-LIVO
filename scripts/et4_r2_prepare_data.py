"""E-T4-R2 Day 1：数据准备（docs/stage4/et4_r2_protocol.md §4/§7）。

1. 从 output/ea1/yolo_masks/combined_d5/ 复制 150 帧 combined masks → output/et4_r2/combined_masks_d5/
2. 提取 LiDAR 稀疏深度（协议§2「LiDAR 稀疏，覆盖率 1.1%，单帧反投影」）：
   run_003 keyframes npz 的 `lidar_depth` 字段（150 帧）→ output/et4_r2/lidar_sparse_depth/kf{id}.npy
   【澄清记录】协议文本写「S3_D01_train point_cloud/iteration_1000/*.npz」，但该目录仅含
   point_cloud.ply；S3/STATIC 全链路使用的单帧稀疏 LiDAR 位于 keyframes/lidar_depth
   （覆盖率实测 ~1.1%），本脚本据此实现，来源写明于报告。
3. 一致性校验：150/150 帧、每帧 sparse 覆盖、时间戳单调性（ordered=True 依赖）。

运行（gs_env）：
  conda run -n gs_env python -B scripts/et4_r2_prepare_data.py
"""
import csv
import json
import shutil
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent

EA1_MASKS = REPO / 'output/ea1/yolo_masks/combined_d5'
KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
OUT = REPO / 'output/et4_r2'
START_KF, N_FRAMES = 150, 150


def main():
    (OUT / 'combined_masks_d5').mkdir(parents=True, exist_ok=True)
    (OUT / 'lidar_sparse_depth').mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    rows = []
    ts_list = []
    missing = []
    for kf in range(START_KF, START_KF + N_FRAMES):
        src = EA1_MASKS / f'kf{kf:06d}.png'
        if not src.exists():
            missing.append(kf)
            continue
        shutil.copy(src, OUT / 'combined_masks_d5' / f'kf{kf:06d}.png')
        rec = np.load(KF_DIR / f'{kf:06d}.npz', allow_pickle=False)
        ts = float(rec['ts'])
        ts_list.append((kf, ts))
        ld = np.asarray(rec['lidar_depth'] if 'lidar_depth' in rec.files
                        else np.asarray([], dtype=np.float32), dtype=np.float32)
        np.save(OUT / 'lidar_sparse_depth' / f'kf{kf:06d}.npy', ld)
        valid = np.isfinite(ld) & (ld > 0) & (ld < 1e6)
        rows.append({'kf': kf, 'ts': ts, 'lidar_valid_px': int(valid.sum()),
                     'coverage': round(float(valid.mean()), 6)})

    # 时间戳单调性
    nonmono = [(t0k, t0ts, t1k, t1ts) for (t0k, t0ts), (t1k, t1ts)
               in zip(ts_list, ts_list[1:]) if t1ts <= t0ts]
    coverages = [r['coverage'] for r in rows]
    report = {
        'date': time.strftime('%Y-%m-%d'),
        'source_masks': str(EA1_MASKS), 'source_depth': str(KF_DIR) + '/*.npz?lidar_depth',
        'note_depth_clarification': (
            'protocol §2 lists S3_D01_train/point_cloud/iteration_1000/*.npz as sparse depth '
            'source, but that dir contains only point_cloud.ply; the single-frame sparse LiDAR '
            'depth used across S3/STATIC pipeline lives in run_003 keyframes npz `lidar_depth` '
            '(measured coverage ~1.1%). 本实现以 lidar_depth 为准。'),
        'n_frames_copied': len(rows), 'missing_kf': missing,
        'avg_coverage': round(float(np.mean(coverages)), 6)
        if coverages else None, 'min_coverage': round(float(np.min(coverages)), 6)
        if coverages else None, 'max_coverage': round(float(np.max(coverages)), 6)
        if coverages else None,
        'n_frame_pairs_ts_nonmonotonic': len(nonmono),
        'ts_nonmonotonic_details': nonmono[:10],
        'per_frame': rows,
        'wall_time_s': round(time.time() - t0, 1),
    }
    (OUT / 'et4_r2_data_preparation_report.json').write_text(
        json.dumps(report, indent=2, default=str))
    print(f'[et4-r2-prep] frames={len(rows)} missing={missing} '
          f'avg_cov={report["avg_coverage"]:.4f} ts_nonmono={len(nonmono)}', flush=True)
    for r in nonmono[:5]:
        print('  ts_nonmono:', r, flush=True)
    print(f'[et4-r2-prep] -> {OUT}/et4_r2_data_preparation_report.json', flush=True)


if __name__ == '__main__':
    main()
