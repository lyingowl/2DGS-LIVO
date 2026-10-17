#!/usr/bin/env python3
"""Pre-run fixed evaluation ROIs for SVC-D5 (RGB labels used only here).

The detector never reads this file.  The moving-person ROIs are derived before
the run from the existing labelme rectangles and the raw LIO cloud/camera pose;
the static ROI is a fixed world box in the back-left region, away from every
labelled person centre.  All values, hashes and the chosen time window are
written to eval_rois.json before the single replay starts.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CALIB = ROOT / 'config/pinhole_m3dgr.yaml'
FASTLIVO = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml')
PACK = ROOT / 'docs/stage6/s6_r3q1_calibration_pack'
BAG = ROOT / 'output/s6_iso/derived_w1.bag'
START_PROGRESS = 70.0
DURATION = 60.0
STATIC_BOX = ((-2.0, 1.0), (-4.0, -1.0), (0.0, 2.5))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def quat_R(q):
    x, y, z, w = [float(v) for v in q]
    n = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ])


def parse_cloud(msg):
    n = int(msg.width) * int(msg.height)
    raw = np.frombuffer(msg.data, dtype=np.uint8)
    rows = raw[:n * msg.point_step].reshape(n, msg.point_step)
    off = {f.name: f.offset for f in msg.fields}
    xyz = np.stack([np.ascontiguousarray(rows[:, off[k]:off[k] + 4]).view('<f4').reshape(-1)
                    for k in ('x', 'y', 'z')], 1)
    return xyz[np.isfinite(xyz).all(1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    import rosbag
    import yaml

    cfg = yaml.safe_load(open(CALIB))
    K = cfg['intrinsics']
    T_lc = np.asarray(cfg['T_lidar_camera'], dtype=np.float64)
    ext = yaml.safe_load(open(FASTLIVO))['extrin_calib']
    T_il = np.eye(4)
    T_il[:3, :3] = np.asarray(ext['extrinsic_R'], dtype=np.float64).reshape(3, 3)
    T_il[:3, 3] = np.asarray(ext['extrinsic_T'], dtype=np.float64).reshape(3)

    records = list(csv.DictReader(open(PACK / 'converted_records.csv')))
    labels = [(int(r['uid']), float(r['header_ts'])) for r in records
              if int(r['dynamic_pixels']) > 0]
    tmin = min(ts for _, ts in labels)
    tmax = max(ts for _, ts in labels)
    odom = []
    clouds = {}
    for topic, msg, t in rosbag.Bag(str(BAG), 'r').read_messages():
        ts = t.to_sec()
        if ts < tmin - 2 or ts > tmax + 2:
            continue
        if topic == '/aft_mapped_to_init':
            p = msg.pose.pose.position
            q = msg.pose.pose.orientation
            odom.append((msg.header.stamp.to_sec(),
                         np.array([p.x, p.y, p.z]), np.array([q.x, q.y, q.z, q.w])))
        elif topic == '/cloud_registered':
            names = {f.name for f in msg.fields}
            if 'intensity' in names and 'curvature' in names and 'rgb' not in names:
                clouds.setdefault(round(msg.header.stamp.to_sec(), 6), msg)
    odom.sort(key=lambda row: row[0])
    times = np.array([row[0] for row in odom])
    # The bag's first record time is the shared origin used by the replay.
    with rosbag.Bag(str(BAG), 'r') as bag:
        origin = bag.get_start_time()
    window = [origin + START_PROGRESS, origin + START_PROGRESS + DURATION]

    def pose_at(t):
        i = int(np.searchsorted(times, t))
        a = max(0, min(i - 1, len(odom) - 1))
        b = min(len(odom) - 1, max(1, i))
        alpha = 0.0 if times[b] - times[a] < 1e-12 else float(np.clip(
            (t - times[a]) / (times[b] - times[a]), 0, 1))
        p = (1 - alpha) * odom[a][1] + alpha * odom[b][1]
        q = (1 - alpha) * odom[a][2] + alpha * odom[b][2]
        q = q / max(1e-12, np.linalg.norm(q))
        return quat_R(q), p

    moving = []
    for uid, ts in labels:
        if ts < window[0] or ts > window[1]:
            continue
        key = min(clouds, key=lambda k: abs(k - ts))
        if abs(key - ts) > 0.06:
            raise SystemExit('no LIO cloud near label %s: %.3f' % (uid, key - ts))
        xyz = parse_cloud(clouds[key])
        R, t = pose_at(ts)
        Tw = np.eye(4)
        Tw[:3, :3] = R
        Tw[:3, 3] = t
        w2c = T_lc @ np.linalg.inv(T_il) @ np.linalg.inv(Tw)
        pc = (w2c[:3, :3] @ xyz.T + w2c[:3, 3:4]).T
        uv = np.stack([K['fx'] * pc[:, 0] / pc[:, 2] + K['cx'],
                       K['fy'] * pc[:, 1] / pc[:, 2] + K['cy']], 1) * 0.5
        label = json.load(open(PACK / ('labelme/kf%06d.json' % uid)))
        (x0, y0), (x1, y1) = label['shapes'][0]['points']
        mask = ((uv[:, 0] >= min(x0, x1)) & (uv[:, 0] <= max(x0, x1)) &
                (uv[:, 1] >= min(y0, y1)) & (uv[:, 1] <= max(y0, y1)) &
                (pc[:, 2] > 0.8) & (pc[:, 2] < 20.0))
        sel = xyz[mask]
        dep = pc[mask, 2]
        if len(sel) < 20:
            raise SystemExit('too few labelled points for uid %d: %d' % (uid, len(sel)))
        p10 = float(np.percentile(dep, 10))
        near = sel[dep <= p10 + 0.7]
        center = np.median(near, axis=0)
        radius = max(0.9, min(1.1, float(np.percentile(
            np.linalg.norm(near - center, axis=1), 95) + 0.2)))
        moving.append(dict(
            uid=uid, label_header_ts=ts, cloud_header_ts=key,
            center=[round(float(v), 6) for v in center], radius=round(radius, 6),
            time_window=[round(ts - 0.15, 6), round(ts + 0.45, 6)],
            n_rectangle_points=int(len(sel)), n_near_points=int(len(near)),
            depth_p10=round(p10, 6),
            label_json=str((PACK / ('labelme/kf%06d.json' % uid)).relative_to(ROOT)),
            label_json_sha256=sha(PACK / ('labelme/kf%06d.json' % uid)),
            frame_png=str((PACK / ('frames/kf%06d.png' % uid)).relative_to(ROOT)),
            frame_png_sha256=sha(PACK / ('frames/kf%06d.png' % uid)),
            rectangle=[[float(x0), float(y0)], [float(x1), float(y1)]],
        ))

    # Check the static box has returns and is separated from every person ROI.
    def box_distance(center):
        d = 0.0
        for value, (lo, hi) in zip(center, STATIC_BOX):
            if value < lo:
                d += (lo - value) ** 2
            elif value > hi:
                d += (value - hi) ** 2
        return math.sqrt(d)

    static_sep = [dict(uid=row['uid'], distance_m=round(box_distance(row['center']), 3))
                  for row in moving]
    if min(item['distance_m'] for item in static_sep) < 1.5:
        raise SystemExit('static box too close to a labelled person ROI: %r' % static_sep)

    static_counts = []
    n_lio = 0
    for topic, msg, t in rosbag.Bag(str(BAG), 'r').read_messages():
        ts = t.to_sec()
        if ts < window[0] or ts > window[1]:
            continue
        if topic != '/cloud_registered':
            continue
        names = {f.name for f in msg.fields}
        if not ('intensity' in names and 'curvature' in names and 'rgb' not in names):
            continue
        n_lio += 1
        if n_lio % 10:
            continue
        xyz = parse_cloud(msg)
        m = ((xyz[:, 0] >= STATIC_BOX[0][0]) & (xyz[:, 0] <= STATIC_BOX[0][1]) &
             (xyz[:, 1] >= STATIC_BOX[1][0]) & (xyz[:, 1] <= STATIC_BOX[1][1]) &
             (xyz[:, 2] >= STATIC_BOX[2][0]) & (xyz[:, 2] <= STATIC_BOX[2][1]))
        static_counts.append(int(m.sum()))
    static_counts = np.asarray(static_counts, dtype=np.int64) if static_counts else np.zeros(1)
    payload = dict(
        schema='tmr-d5-eval-rois-v1',
        created_unix=__import__('time').time(),
        bag=str(BAG), bag_sha256=sha(BAG), bag_size_bytes=BAG.stat().st_size,
        bag_start_sec=origin, replay_window_bag_sec=window,
        replay_start_progress_sec=START_PROGRESS, replay_duration_sec=DURATION,
        start_progress_rule='fixed before the run from label coverage, not detector output',
        moving_rois=moving, static_roi=dict(
            box=STATIC_BOX, frame_id='camera_init',
            time_window=window,
            sample_n_lio=n_lio, sample_stride=10,
            n_sampled_frames=int(len(static_counts)),
            points_median=int(np.median(static_counts)),
            points_mean=float(static_counts.mean()),
            zero_frame_fraction=float((static_counts == 0).mean()),
            separation_to_moving_rois=static_sep,
            selection='fixed back-left world box, >=1.5 m from every labelled person centre',
        ),
        calibration=dict(calib_yaml=str(CALIB), calib_sha256=sha(CALIB),
                         fastlivo_config=str(FASTLIVO), fastlivo_sha256=sha(FASTLIVO),
                         T_imu_lidar=T_il.tolist(), T_lidar_camera=T_lc.tolist(),
                         intrinsics=K),
        method=('project raw LIO world points at each label header time with '
                'w2c=T_lidar_camera*inv(T_imu_lidar)*inv(T_world_imu), keep the '
                'labelled rectangle, take depth<=p10+0.7m, centre=median, '
                'radius=min(1.1,max(0.9,p95+0.2)); RGB labels are pre-run '
                'evaluation only and are never read by the detector'),
        detector_does_not_read_rois=True,
        note='no detector parameter was selected from these ROIs',
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(schema=payload['schema'], moving=len(moving),
                          window=window, static=payload['static_roi']), indent=2,
                     sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
