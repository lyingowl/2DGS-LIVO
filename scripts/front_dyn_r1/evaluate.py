"""Evaluate all arms on the intersection of valid 10 Hz GT/estimate timestamps."""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

ARMS = ('A', 'B', 'C78', 'C150', 'C300', 'Dvisual', 'Dlaser', 'Dboth')


def unique_pose(rows):
    if len(rows) < 2 or not np.isfinite(rows).all() or (np.diff(rows[:, 0]) < 0).any():
        raise ValueError("invalid or out-of-order poses")
    return rows[np.r_[np.diff(rows[:, 0]) > 0, True]]


def brackets(poses, grid):
    stamps = poses[:, 0]
    hi = np.searchsorted(stamps, grid).clip(1, len(stamps)-1)
    return ((grid >= stamps[0]) & (grid <= stamps[-1]) &
            ((stamps[hi] - stamps[hi-1]) <= .25))


def interpolate(poses, grid):
    stamps = poses[:, 0]
    xyz = np.column_stack([np.interp(grid, stamps, poses[:, i]) for i in (1, 2, 3)])
    rotations = Slerp(stamps, Rotation.from_quat(poses[:, 4:8]))(grid)
    return xyz, rotations


def rmse(values):
    return float(np.sqrt(np.mean(values**2)))


def evaluate(gt_path, attempt):
    gt = np.loadtxt(gt_path)
    # Exported VRPN files can contain repeated or out-of-order acquisition times.
    gt = unique_pose(gt[np.argsort(gt[:, 0], kind='stable')])
    ticks = np.arange(np.ceil(gt[0, 0]*10), np.floor(gt[-1, 0]*10)+1, dtype=np.int64)
    common = brackets(gt, ticks/10)
    trajectories, stats = {}, {}
    for arm in ARMS:
        data = np.loadtxt(attempt / arm / 'state.txt', dtype=str, ndmin=2)
        poses = unique_pose(data[:, :8].astype(float))
        common &= brackets(poses, ticks/10)
        trajectories[arm] = poses
        diffs = np.diff(poses[:, 0])
        stats[arm] = dict(start=float(poses[0, 0]), end=float(poses[-1, 0]),
                          gap_max_s=float(diffs.max()), gaps_gt_1s=int(sum(diffs > 1)),
                          missing_start_s=float(poses[0, 0]-gt[0, 0]),
                          missing_tail_s=float(gt[-1, 0]-poses[-1, 0]))
        for mode in ('L', 'V'):
            subset = data[data[:, 8] == mode]
            if not len(subset):
                continue
            accepted, removed, latency = subset[:, 9:12].astype(float).T
            stats[arm][mode] = dict(frames=len(subset), accepted=int(accepted.sum()),
                                    mean_accepted=float(accepted.mean()), empty=int(sum(accepted == 0)),
                                    rejected_by_gate=int(removed.sum()), median_ms=float(np.median(latency)),
                                    p95_ms=float(np.percentile(latency, 95)))
    times = ticks[common]/10
    target, target_rot = interpolate(gt, times)
    _, left, right = np.intersect1d(ticks[common]+10, ticks[common], return_indices=True)
    gt_delta = target_rot[left].inv().apply(target[right]-target[left])
    gt_rel = target_rot[left].inv()*target_rot[right]
    for arm, poses in trajectories.items():
        xyz, rot = interpolate(poses, times)
        x, y = xyz-xyz.mean(axis=0), target-target.mean(axis=0)
        u, _, vt = np.linalg.svd(x.T @ y)
        sign = np.linalg.det(u @ vt)
        aligned = x @ u @ np.diag([1., 1., sign]) @ vt
        delta = rot[left].inv().apply(xyz[right]-xyz[left])
        relative_rot = rot[left].inv()*rot[right]
        stats[arm].update(ate_cm=100*rmse(np.linalg.norm(aligned-y, axis=1)),
                          rpe_cm=100*rmse(np.linalg.norm(delta-gt_delta, axis=1)),
                          rpe_deg=rmse(np.rad2deg((gt_rel.inv()*relative_rot).magnitude())))
    return dict(common=len(times), requested=len(ticks), pairs_1s=len(left),
                first=times[0], last=times[-1], arms=stats)


if __name__ == '__main__':
    print(json.dumps(evaluate(sys.argv[1], Path(sys.argv[2])), indent=2, allow_nan=False))
