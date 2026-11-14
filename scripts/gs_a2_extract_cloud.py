#!/usr/bin/env python3
"""GS-A2 validation helper (ROS python): real cloud -> sparse camera depth.

Read-only pass over the reviewed derived bag.  For the fixed40 frames the mask
validation renders, find the nearest /cloud_registered message, project it with
that frame's manifest w2c/intrinsics, and keep only frames whose real
rgb<->cloud delta is <= 0.1 s (the same-sensor window the A2 gate uses).
"""
import bisect
import json
from pathlib import Path

import numpy as np
import rosbag
from sensor_msgs import point_cloud2 as pc2

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A2_ROOT = WORKTREE / 'output/stage_sota/gs_a2'
FIXED40 = (WORKTREE / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
           'fixed40_eval_manifest.json')
DETECTIONS = A2_ROOT / 'prepare/semantic_detections.json'
OUT = A2_ROOT / 'prepare/validation_lidar'
MAX_DT = 0.1


def project(xyz, w2c, fx, fy, cx, cy, height, width):
    world = np.concatenate([xyz[:, :3], np.ones((len(xyz), 1))], axis=1)
    cam = world @ np.asarray(w2c, dtype=np.float64).T
    z = cam[:, 2]
    front = z > 1e-3
    u = fx * cam[:, 0] / np.where(front, z, 1.0) + cx
    v = fy * cam[:, 1] / np.where(front, z, 1.0) + cy
    inside = front & (u >= 0) & (v >= 0) & (u < width) & (v < height)
    depth = np.zeros((height, width), dtype=np.float32)
    order = np.argsort(z[inside])
    ui = u[inside].astype(np.int32)[order]
    vi = v[inside].astype(np.int32)[order]
    depth[vi, ui] = z[inside].astype(np.float32)[order]
    return depth


def main():
    manifest = json.loads(FIXED40.read_text())
    det = json.loads(DETECTIONS.read_text())['detections']
    entries = manifest['cameras']
    with_boxes = [e for e in entries if det.get(e['image_md5'])]
    box_free = [e for e in entries if not det.get(e['image_md5'])]
    print('fixed40 with boxes', len(with_boxes), 'box free', len(box_free))

    stamps = []
    with rosbag.Bag(str(manifest['bag_path']), 'r') as bag:
        for _, msg, _ in bag.read_messages(topics=['/cloud_registered']):
            stamps.append(float(msg.header.stamp.to_sec()))
    print('cloud messages', len(stamps))

    def nearest(ts):
        i = bisect.bisect_left(stamps, ts)
        cand = [stamps[j] for j in (i - 1, i) if 0 <= j < len(stamps)]
        return min(cand, key=lambda c: abs(c - ts))

    picks, seen = [], set()
    for group in (with_boxes, box_free):
        for e in group:
            if len([p for p in picks if p['group'] == ('semantic' if group is with_boxes else 'fallback')]) >= 3:
                break
            delta = abs(nearest(float(e['header_time_sec'])) - float(e['header_time_sec']))
            if delta > MAX_DT or e['image_md5'] in seen:
                continue
            seen.add(e['image_md5'])
            picks.append(dict(entry=e, delta=delta,
                              group='semantic' if group is with_boxes else 'fallback'))
    if not picks:
        raise SystemExit('no fixed40 frame within the 0.1 s lidar window')

    want = {round(float(p['entry']['header_time_sec']), 6): p for p in picks}
    found = {}
    with rosbag.Bag(str(manifest['bag_path']), 'r') as bag:
        for _, msg, _ in bag.read_messages(topics=['/cloud_registered']):
            ts = float(msg.header.stamp.to_sec())
            for key in list(want):
                if key in found or abs(ts - key) > 1e-6:
                    continue
                xyz = np.array(list(pc2.read_points(
                    msg, field_names=('x', 'y', 'z'), skip_nans=False)),
                    dtype=np.float64)
                found[key] = xyz[np.isfinite(xyz).all(axis=1)]
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for key, pick in want.items():
        e = pick['entry']
        if key not in found:
            rows.append(dict(image_md5=e['image_md5'], group=pick['group'],
                             status='missing'))
            continue
        depth = project(found[key], e['w2c'], float(e['fx']), float(e['fy']),
                        float(e['cx']), float(e['cy']),
                        int(e['height']), int(e['width']))
        path = OUT / (e['image_md5'][:8] + '.npz')
        np.savez_compressed(path, depth=depth, lidar_dt=pick['delta'],
                            n_points=len(found[key]), source_time=key)
        rows.append(dict(image_md5=e['image_md5'], group=pick['group'],
                         status='ok', lidar_dt=pick['delta'],
                         n_points=int(len(found[key])),
                         coverage=float((depth > 0).mean()), path=str(path)))
    (A2_ROOT / 'prepare/validation_lidar_index.json').write_text(
        json.dumps(dict(schema='gs-a2-validation-lidar-v1', rows=rows),
                   indent=2, sort_keys=True) + '\n')
    print(json.dumps(rows, indent=2))


if __name__ == '__main__':
    main()
