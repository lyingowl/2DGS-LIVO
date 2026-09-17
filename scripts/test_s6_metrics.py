"""T-S6-0 / T-S6-1 minimal viability tests (plan.md §12 E-S6).

CPU-only unit checks for the instrumentation, including the review §AW P1
idle-overestimate regression cases:
  - MainLoopRateTracker: steady rate, burst-then-idle (must decay), long stall
    (must be 0), window boundary, cumulative counters
  - DynamicVoxelMap: update()/source-advance rates with idle time included,
    expiry counter, out-of-order and invalid-timestamp accounting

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
    # 11 ticks over a 1.0 s observation window -> 11 events/s (n/elapsed; the
    # boundary event at t=0 makes this 1/elapsed above the interval rate, which
    # is negligible for the >=60 s acceptance window)
    tracker = ts.MainLoopRateTracker(window_sec=5.0, start_time=0.0)
    for i in range(11):
        tracker.tick(iter_total_sec=0.1, data_wait_sec=0.02, points=1000 + i, now=i * 0.1)
    snap = tracker.snapshot(now=1.0)
    assert abs(snap['fps'] - 11.0) < 1e-6, snap
    assert snap['n_iters'] == 11 and snap['n_iters_total'] == 11, snap
    assert abs(snap['iter_ms_mean'] - 100.0) < 1e-6, snap
    assert snap['points_last'] == 1010, snap

    # review §AW P1 regression: burst at t=0/0.1 queried at t=4.9 must NOT
    # report the burst rate (old formula gave 10 FPS); idle is in the denominator.
    burst = ts.MainLoopRateTracker(window_sec=5.0, start_time=0.0)
    burst.tick(0.1, 0.0, 1, now=0.0)
    burst.tick(0.1, 0.0, 1, now=0.1)
    snap_burst = burst.snapshot(now=4.9)
    assert abs(snap_burst['fps'] - 2.0 / 4.9) < 1e-6, snap_burst
    assert snap_burst['fps'] < 1.0, snap_burst

    # long stall: events fall out of the window -> 0 FPS (not a stale rate)
    snap_stall = burst.snapshot(now=100.0)
    assert snap_stall['fps'] == 0.0 and snap_stall['n_iters'] == 0, snap_stall

    # window boundary: event exactly at now-window_sec is retained
    edge = ts.MainLoopRateTracker(window_sec=5.0, start_time=0.0)
    edge.tick(0.1, 0.0, 1, now=0.0)
    edge.tick(0.1, 0.0, 1, now=5.0)
    snap_edge = edge.snapshot(now=5.0)
    assert snap_edge['n_iters'] == 2, snap_edge
    assert abs(snap_edge['fps'] - 2.0 / 5.0) < 1e-6, snap_edge
    print('[test_s6] MainLoopRateTracker PASS (steady/burst-idle/stall/boundary)')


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

        # review §AW P1: idle time is in the denominator (2 events over 4.9 s)
        stats = vm.rate_stats(window_sec=5.0, now=104.9)
        assert abs(stats['voxel_update_hz'] - 2.0 / 4.9) < 1e-6, stats
        assert abs(stats['voxel_source_hz'] - 2.0 / 4.9) < 1e-6, stats
        assert stats['voxel_update_total'] == 2 and stats['voxel_source_total'] == 2, stats
        assert stats['voxel_update_n_window'] == 2, stats
        assert stats['voxel_expired_total'] == 1 and stats['voxel_cells'] == 1, stats

        # long idle: old events pruned -> 0 Hz
        stats_idle = vm.rate_stats(window_sec=5.0, now=200.0)
        assert stats_idle['voxel_update_hz'] == 0.0, stats_idle
        assert stats_idle['voxel_source_hz'] == 0.0, stats_idle

        clock['t'] = 100.2
        assert vm.update(pts_a, 1.5) is False  # out-of-order in ordered mode
        assert vm.dropped_out_of_order == 1, vm.dropped_out_of_order
        assert vm.total_updates == 2, vm.total_updates

        clock['t'] = 100.3
        assert vm.update(pts_a, float('nan')) is False
        assert vm.dropped_invalid_ts == 1, vm.dropped_invalid_ts
        assert vm.total_updates == 2, vm.total_updates
    print('[test_s6] DynamicVoxelMap rate/expiry counters PASS (idle included)')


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
