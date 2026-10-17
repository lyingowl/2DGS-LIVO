#!/usr/bin/env python3
"""录制后自检:确认 replay 数据同时具备 lidar_depth 和正确(非零/单调)点云时间戳。

用法:
    python scripts/check_replay_data.py <replay_dir>
例如:
    python scripts/check_replay_data.py output/record_run_v3/recordings/run_003
"""
import sys
import glob
import os
import numpy as np


def main(replay_dir):
    kf_files = sorted(glob.glob(os.path.join(replay_dir, 'keyframes', '*.npz')))
    pc_files = sorted(glob.glob(os.path.join(replay_dir, 'pointclouds', '*.npz')))
    print(f'[check] replay_dir={replay_dir}')
    print(f'[check] keyframes={len(kf_files)} pointclouds={len(pc_files)}')
    if not kf_files or not pc_files:
        print('[FAIL] 缺少 keyframe 或 pointcloud 文件')
        return 1

    # 1) keyframe 是否带 lidar_depth,以及有效像素比例
    depth_present = 0
    depth_valid_ratios = []
    for f in kf_files:
        d = np.load(f)
        if 'lidar_depth' in d.files:
            depth_present += 1
            ld = d['lidar_depth']
            valid = np.isfinite(ld) & (ld > 0) & (ld < 1e6)
            depth_valid_ratios.append(float(valid.mean()))
    print(f'[check] keyframes with lidar_depth: {depth_present}/{len(kf_files)}')
    if depth_present == 0:
        print('[FAIL] 没有任何 keyframe 带 lidar_depth —— 动态剔除无法用深度检测')
        return 1
    if depth_valid_ratios:
        print(f'[check] lidar_depth valid-pixel ratio: '
              f'min={min(depth_valid_ratios):.4f} '
              f'mean={np.mean(depth_valid_ratios):.4f} '
              f'max={max(depth_valid_ratios):.4f}')

    # 2) 点云时间戳是否非零、是否单调递增(在线录制应该单调)
    pc_ts = []
    for f in pc_files:
        d = np.load(f)
        pc_ts.append(float(d['ts']) if 'ts' in d.files else 0.0)
    pc_ts = np.asarray(pc_ts)
    n_zero = int((pc_ts == 0.0).sum())
    n_unique = len(np.unique(pc_ts))
    diffs = np.diff(pc_ts)
    n_nonmono = int((diffs < 0).sum())
    print(f'[check] pointcloud ts: zero={n_zero}/{len(pc_ts)} '
          f'unique={n_unique}/{len(pc_ts)} non_monotonic_steps={n_nonmono}')
    print(f'[check] pointcloud ts span: {pc_ts.min():.3f} .. {pc_ts.max():.3f} '
          f'({pc_ts.max()-pc_ts.min():.3f} s)')

    ok = True
    if n_zero > len(pc_ts) * 0.5:
        print('[FAIL] 超过一半点云 ts=0.0 —— 时间戳仍然是坏的')
        ok = False
    if n_unique < len(pc_ts) * 0.5:
        print('[WARN] 点云 ts 去重后数量偏少,可能有大量重复时间戳')

    # 3) keyframe 时间戳范围与点云范围是否重叠(否则"最近点云"匹配会失败)
    kf_ts = np.asarray([float(np.load(f)['ts']) for f in kf_files])
    overlap_lo = max(kf_ts.min(), pc_ts.min())
    overlap_hi = min(kf_ts.max(), pc_ts.max())
    print(f'[check] keyframe ts span: {kf_ts.min():.3f} .. {kf_ts.max():.3f}')
    print(f'[check] kf/pc time overlap: {max(0.0, overlap_hi-overlap_lo):.3f} s')
    if overlap_hi <= overlap_lo:
        print('[FAIL] keyframe 与 pointcloud 时间范围不重叠 —— 深度对齐会全部失效')
        ok = False

    # 4) lidar_depth 时间偏差:检查深度是否与点云时间同步
    # LIDAR_DEPTH_MAX_DT 应与 train_slam.py 的默认 lidar_depth_max_dt 保持一致
    LIDAR_DEPTH_MAX_DT = 0.1

    # Pre-compute finite cloud timestamps for recovery when dt is missing
    finite_cloud_ts = pc_ts[np.isfinite(pc_ts)]

    lidar_depth_dts = []
    n_stored = 0
    n_recovered = 0
    for f in kf_files:
        d = np.load(f)
        if 'lidar_depth_dt' in d.files:
            dt_val = float(d['lidar_depth_dt'])
            if np.isfinite(dt_val):
                lidar_depth_dts.append(dt_val)
                n_stored += 1
        elif 'ts' in d.files and finite_cloud_ts.size > 0:
            # Recover dt by finding nearest point cloud timestamp
            kf_ts_val = float(d['ts'])
            dt_val = float(np.min(np.abs(finite_cloud_ts - kf_ts_val)))
            lidar_depth_dts.append(dt_val)
            n_recovered += 1

    msg_recovered = f' (recovered={n_recovered})' if n_recovered > 0 else ''
    print(f'[check] keyframes with lidar_depth_dt: {len(lidar_depth_dts)}/{len(kf_files)}{msg_recovered}')
    if len(lidar_depth_dts) == 0:
        print('[WARN] 无法获取 lidar_depth_dt —— 无法验证深度与点云的时间同步')
    else:
        lidar_depth_dts = np.asarray(lidar_depth_dts)
        print(f'[check] lidar_depth_dt: '
              f'min={np.min(lidar_depth_dts):.3f}s '
              f'mean={np.mean(lidar_depth_dts):.3f}s '
              f'median={np.median(lidar_depth_dts):.3f}s '
              f'max={np.max(lidar_depth_dts):.3f}s')
        n_within_gate = int((lidar_depth_dts <= LIDAR_DEPTH_MAX_DT).sum())
        print(f'[check] lidar_depth_dt <= 0.1s (可用于深度检测): {n_within_gate}/{len(lidar_depth_dts)}')
        median_dt = np.median(lidar_depth_dts)
        if median_dt > LIDAR_DEPTH_MAX_DT:
            print(f'[FAIL] 深度时间对齐差:中位数 dt={median_dt:.3f}s > 0.1s —— 深度检测会被完全门控关闭,无点被剔除')
            ok = False
        elif n_within_gate < len(lidar_depth_dts) * 0.5:
            print(f'[WARN] 仅 {n_within_gate}/{len(lidar_depth_dts)} 帧可用于深度检测')

    print('[OK] 数据可用于动态点剔除实验' if ok else '[FAIL] 数据不满足动态剔除前提,请检查录制')
    return 0 if ok else 1


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
