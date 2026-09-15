"""T-S6-0 / T-S6-1 minimal viability tests (plan.md §12 E-S6).

CPU-only unit checks for the two new instrumentation pieces:
  - MainLoopRateTracker: rolling-window FPS from synthetic iteration stamps
  - DynamicVoxelMap: update()/source-advance rate counters, expiry counter,
    out-of-order and invalid-timestamp accounting

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/test_s6_metrics.py
"""
import os
import sys
import time as _time
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np

import train_slam as ts


def test_main_loop_tracker():
    tracker = ts.MainLoopRateTracker(window_sec=5.0)
    for i in range(11):
        tracker.tick(iter_total_sec=0.1, data_wait_sec=0.02, points=1000 + i, now=i * 0.1)
    snap = tracker.snapshot(now=1.0)
    assert abs(snap['fps'] - 10.0) < 1e-6, snap
    assert snap['n_iters'] == 11, snap
    assert abs(snap['iter_ms_mean'] - 100.0) < 1e-6, snap
    assert abs(snap['data_wait_ms_mean'] - 20.0) < 1e-6, snap
    assert snap['points_last'] == 1010, snap
    # window pruning: samples older than window are dropped
    snap2 = tracker.snapshot(now=20.0)
    assert snap2['n_iters'] == 0 and snap2['fps'] == 0.0, snap2
    print('[test_s6] MainLoopRateTracker PASS')


def test_voxel_map_counters():
    clock = {'t': 100.0}
    with mock.patch.object(_time, 'monotonic', side_effect=lambda: clock['t']):
        vm = ts.DynamicVoxelMap(voxel_size=0.1, min_hits=3, max_age_sec=0.5,
                                min_observation_dt=0.0, min_observation_span_sec=0.0,
                                observation_window_sec=0.5, ordered=True)
        pts_a = np.array([[0.0, 0.0, 0.0]], dtype=np.float32)
        pts_b = np.array([[10.0, 0.0, 0.0]], dtype=np.float32)
        assert vm.update(pts_a, 1.0) is True
        clock['t'] = 100.1
        assert vm.update(pts_b, 2.0) is True  # 1.0s gap > max_age -> cell A expired
        assert vm.total_updates == 2, vm.total_updates
        assert vm.total_source_advances == 2, vm.total_source_advances
        assert vm.total_expired_removals == 1, vm.total_expired_removals
        stats = vm.rate_stats(window_sec=5.0, now=100.1)
        assert abs(stats['voxel_update_hz'] - 10.0) < 1e-6, stats
        assert abs(stats['voxel_source_hz'] - 10.0) < 1e-6, stats
        assert stats['voxel_expired_total'] == 1 and stats['voxel_cells'] == 1, stats

        clock['t'] = 100.2
        assert vm.update(pts_a, 1.5) is False  # out-of-order in ordered mode
        assert vm.dropped_out_of_order == 1, vm.dropped_out_of_order
        assert vm.total_updates == 2, vm.total_updates

        clock['t'] = 100.3
        assert vm.update(pts_a, float('nan')) is False
        assert vm.dropped_invalid_ts == 1, vm.dropped_invalid_ts
        assert vm.total_updates == 2, vm.total_updates

        # window pruning: old samples fall out
        clock['t'] = 200.0
        stats2 = vm.rate_stats(window_sec=5.0, now=200.0)
        assert stats2['voxel_update_hz'] == 0.0 and stats2['voxel_source_hz'] == 0.0, stats2
    print('[test_s6] DynamicVoxelMap rate/expiry counters PASS')


def test_cli_flags_exist():
    import subprocess
    r = subprocess.run([sys.executable, '-B', 'train_slam.py', '--help'],
                       cwd=str(REPO), capture_output=True, text=True)
    out = r.stdout + r.stderr
    for flag in ('--fps_log_interval_sec', '--fps_window_sec', '--fps_log_path'):
        assert flag in out, f'missing {flag}'
    print('[test_s6] CLI flags PASS')


if __name__ == '__main__':
    test_main_loop_tracker()
    test_voxel_map_counters()
    test_cli_flags_exist()
    print('[test_s6] ALL PASS')
