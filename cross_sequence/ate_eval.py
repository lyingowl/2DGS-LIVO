#!/usr/bin/env python3
"""CROSS-C1 CPU ATE proxy: estimated vs VRPN UGV trajectory.

Additional description only, NOT a C1 acceptance gate.

* Estimated poses: ``/aft_mapped_to_init`` from the actual derived bag
  (FAST-LIVO2 IMU pose in ``camera_init``; metres/radians).
* GT poses: ``/vrpn_client_node/UGV/pose`` from the original bag
  (``world`` frame, UGV rigid body; metres, xyzw quaternion, ~300 Hz).

The UGV rigid-body origin and the estimator's IMU/camera origin are not the
same physical point and no verified lever arm is available in this round, so
the result is labelled **异原点轨迹对齐误差代理（外参未核实）**, never a formal
localization ATE and never a <5 cm claim.

Matching is deterministic nearest time with |dt| <= 20 ms.  Alignment is one
global SE(3) rigid transform (Umeyama, scale fixed to 1).  No per-segment
alignment, no time-delay search, no scale estimation.
"""
import argparse
import csv
import json
import math
import os
import sys

import numpy as np


def _quat_xyzw_to_R(q):
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n <= 0:
        raise ValueError('zero quaternion')
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ])


def _load_estimate(bag_path):
    import rosbag
    rows = []
    with rosbag.Bag(bag_path, 'r') as bag:
        for _topic, msg, _t in bag.read_messages(topics=['/aft_mapped_to_init']):
            p = msg.pose.pose.position
            q = msg.pose.pose.orientation
            rows.append(dict(
                time_sec=float(msg.header.stamp.to_sec()),
                frame_id=str(msg.header.frame_id),
                child_frame_id=str(getattr(msg, 'child_frame_id', '')),
                x=float(p.x), y=float(p.y), z=float(p.z),
                qx=float(q.x), qy=float(q.y), qz=float(q.z), qw=float(q.w)))
    rows.sort(key=lambda r: r['time_sec'])
    return rows


def _load_gt(bag_path):
    import rosbag
    rows = []
    with rosbag.Bag(bag_path, 'r') as bag:
        for _topic, msg, _t in bag.read_messages(topics=['/vrpn_client_node/UGV/pose']):
            p = msg.pose.position
            q = msg.pose.orientation
            rows.append(dict(
                time_sec=float(msg.header.stamp.to_sec()),
                frame_id=str(msg.header.frame_id),
                x=float(p.x), y=float(p.y), z=float(p.z),
                qx=float(q.x), qy=float(q.y), qz=float(q.z), qw=float(q.w)))
    rows.sort(key=lambda r: r['time_sec'])
    return rows


def _umeyama_no_scale(src, dst):
    """Return R, t minimizing ||dst - (R src + t)||^2 (scale fixed to 1)."""
    mu_s = src.mean(axis=0)
    mu_d = dst.mean(axis=0)
    cov = (dst - mu_d).T @ (src - mu_s) / len(src)
    u, _s, vt = np.linalg.svd(cov)
    d = np.sign(np.linalg.det(u @ vt))
    S = np.eye(3)
    S[2, 2] = d
    R = u @ S @ vt
    t = mu_d - R @ mu_s
    return R, t


def _nearest(gt_times, t):
    import bisect
    i = bisect.bisect_left(gt_times, t)
    best = None
    for j in (i - 1, i):
        if 0 <= j < len(gt_times):
            dt = abs(gt_times[j] - t)
            if best is None or dt < best[0]:
                best = (dt, j)
    return best


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--derived-bag', required=True)
    parser.add_argument('--gt-bag', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--max-dt', type=float, default=0.020)
    args = parser.parse_args(argv)

    est = _load_estimate(args.derived_bag)
    gt = _load_gt(args.gt_bag)
    if not est or not gt:
        raise SystemExit('missing estimate or GT trajectory')
    gt_times = [r['time_sec'] for r in gt]

    matches = []
    for row in est:
        hit = _nearest(gt_times, row['time_sec'])
        if hit is None or hit[0] > args.max_dt:
            continue
        g = gt[hit[1]]
        matches.append(dict(est=row, gt=g, dt=row['time_sec'] - g['time_sec']))
    if len(matches) < 3:
        raise SystemExit('fewer than 3 time matches')

    src = np.asarray([[m['est']['x'], m['est']['y'], m['est']['z']] for m in matches])
    dst = np.asarray([[m['gt']['x'], m['gt']['y'], m['gt']['z']] for m in matches])
    R, t = _umeyama_no_scale(src, dst)
    aligned = (R @ src.T).T + t
    err = np.linalg.norm(aligned - dst, axis=1)
    rmse = float(np.sqrt(np.mean(err ** 2)))
    dt = np.asarray([m['dt'] for m in matches])

    os.makedirs(os.path.join(args.out_dir, 'raw'), exist_ok=True)
    for name, rows in (('trajectory_estimate.csv', est), ('trajectory_gt.csv', gt)):
        with open(os.path.join(args.out_dir, 'raw', name), 'w', newline='') as stream:
            fields = ['time_sec', 'frame_id', 'child_frame_id', 'x', 'y', 'z',
                      'qx', 'qy', 'qz', 'qw']
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
    with open(os.path.join(args.out_dir, 'ate_matches.csv'), 'w', newline='') as stream:
        fields = ['est_time_sec', 'gt_time_sec', 'dt_sec', 'est_x', 'est_y', 'est_z',
                  'gt_x', 'gt_y', 'gt_z', 'aligned_x', 'aligned_y', 'aligned_z',
                  'error_m']
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for m, a, e in zip(matches, aligned, err):
            writer.writerow(dict(
                est_time_sec=m['est']['time_sec'], gt_time_sec=m['gt']['time_sec'],
                dt_sec=m['dt'], est_x=m['est']['x'], est_y=m['est']['y'],
                est_z=m['est']['z'], gt_x=m['gt']['x'], gt_y=m['gt']['y'],
                gt_z=m['gt']['z'], aligned_x=float(a[0]), aligned_y=float(a[1]),
                aligned_z=float(a[2]), error_m=float(e)))

    est_span = est[-1]['time_sec'] - est[0]['time_sec']
    matched_span = matches[-1]['est']['time_sec'] - matches[0]['est']['time_sec']
    summary = {
        'schema': 'cross-c1-ate-proxy-v1',
        'label': '异原点轨迹对齐误差代理（外参未核实）',
        'not_a_formal_ate': True,
        'not_a_5cm_claim': True,
        'estimate': {
            'topic': '/aft_mapped_to_init',
            'source': 'actual FAST-LIVO2 derived bag',
            'frame_id': est[0]['frame_id'],
            'child_frame_id': est[0]['child_frame_id'],
            'count': len(est),
            'time_span_sec': est_span,
            'first_time_sec': est[0]['time_sec'],
            'last_time_sec': est[-1]['time_sec'],
            'origin_note': 'camera_init / IMU body origin; metres, radians',
        },
        'gt': {
            'topic': '/vrpn_client_node/UGV/pose',
            'source': 'original Occlusion01 bag',
            'frame_id': gt[0]['frame_id'],
            'count': len(gt),
            'time_span_sec': gt[-1]['time_sec'] - gt[0]['time_sec'],
            'first_time_sec': gt[0]['time_sec'],
            'last_time_sec': gt[-1]['time_sec'],
            'origin_note': 'VRPN world / UGV rigid body origin; metres, xyzw',
        },
        'matching': {
            'rule': 'nearest time, |dt| <= %.6f s; no delay search' % args.max_dt,
            'matched': len(matches),
            'estimate_count': len(est),
            'coverage_of_estimate': len(matches) / len(est),
            'matched_span_sec': matched_span,
            'coverage_of_estimate_span': matched_span / est_span if est_span else None,
            'dt_median_sec': float(np.median(dt)),
            'dt_p90_abs_sec': float(np.percentile(np.abs(dt), 90)),
            'dt_max_abs_sec': float(np.abs(dt).max()),
        },
        'alignment': {
            'method': 'single global SE(3) Umeyama rigid alignment, scale fixed to 1',
            'per_segment': False,
            'time_delay_search': False,
            'R': R.tolist(),
            't': t.tolist(),
            'det_R': float(np.linalg.det(R)),
        },
        'rmse_cm': rmse * 100.0,
        'mean_cm': float(err.mean() * 100.0),
        'median_cm': float(np.median(err) * 100.0),
        'p90_cm': float(np.percentile(err, 90) * 100.0),
        'max_cm': float(err.max() * 100.0),
        'extrinsic_status': ('UGV rigid-body to IMU/camera lever arm is not verified in this '
                             'round; no guess was inserted. The number is an aligned '
                             'trajectory-shape proxy across different origins.'),
    }
    with open(os.path.join(args.out_dir, 'ate_summary.json'), 'w') as stream:
        json.dump(summary, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({k: summary[k] for k in
                      ('label', 'matching', 'rmse_cm', 'mean_cm', 'median_cm',
                       'p90_cm', 'max_cm')}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
