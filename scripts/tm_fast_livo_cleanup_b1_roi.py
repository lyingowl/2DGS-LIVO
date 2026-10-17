#!/usr/bin/env python3
"""Freeze SVC-B1 person/static reference regions from existing assets.

This is a read-only preparation step.  It reads the human labelme rectangles
from the calibration pack and the already-recorded r3q0 replay LIO world
points, lifts each rectangle to world with the replay keyframe pose, and writes
a fixed ROI contract.  It never reads B1 ON output and never starts ROS.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BAG = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag')
CALIB = ROOT / 'docs/stage6/s6_r3q1_calibration_pack'
REPLAY = ROOT / 'output/s6/r3q0_ctl001/replay'
STATIC_SOURCE = ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/eval_rois.json'
OUT = ROOT / 'output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare'

# First 30 s of the original Dynamic01 bag, using the bag-start lidar stamp
# recorded by the A1 run.  The two human labels inside this window are uid31
# (+10.0006 s) and uid79 (+25.6381 s).
BAG_START = 1732437229.341162
BAG_END = BAG_START + 30.0
PERSON_UIDS = (31, 79)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def read_manifest() -> dict[int, dict]:
    with open(CALIB / 'frames_manifest.csv', newline='') as f:
        rows = list(csv.DictReader(f))
    return {int(r['uid']): r for r in rows}


def nearest_cloud(ts: float):
    best = None
    for path in sorted((REPLAY / 'pointclouds').glob('*.npz')):
        with np.load(path) as d:
            t = float(d['ts'])
            if best is None or abs(t - ts) < best[0]:
                best = (abs(t - ts), path, d['xyz'].astype(np.float64))
    if best is None:
        raise RuntimeError('no replay pointclouds')
    return best


def label_rect(path: Path) -> tuple[float, float, float, float]:
    d = json.loads(path.read_text())
    shapes = [s for s in d.get('shapes', []) if s.get('label') in ('dynamic', 'dynamic_human')]
    if len(shapes) != 1:
        raise RuntimeError(f'{path}: expected one dynamic shape, got {len(shapes)}')
    pts = np.asarray(shapes[0]['points'], dtype=np.float64)
    return float(pts[:, 0].min()), float(pts[:, 1].min()), float(pts[:, 0].max()), float(pts[:, 1].max())


def project_world(kf, xyz: np.ndarray) -> np.ndarray:
    pose = kf['pose'].astype(np.float64)
    hom = np.concatenate([xyz, np.ones((len(xyz), 1))], axis=1)
    cam = (pose @ hom.T)[:3].T
    z = cam[:, 2]
    fx, fy, cx, cy = (float(kf[k]) for k in ('fx', 'fy', 'cx', 'cy'))
    u = np.full(len(xyz), np.nan)
    v = np.full(len(xyz), np.nan)
    ok = z > 1e-9
    u[ok] = fx * cam[ok, 0] / z[ok] + cx
    v[ok] = fy * cam[ok, 1] / z[ok] + cy
    return np.column_stack([u, v, z])


def person_region(uid: int, manifest: dict[int, dict], static_box) -> dict:
    row = manifest[uid]
    rel_sec = float(row['header_ts']) - BAG_START
    if not (0.0 <= rel_sec <= 30.0):
        raise RuntimeError(f'uid{uid} is outside first 30 s: {rel_sec}')
    kf_path = REPLAY / 'keyframes' / f'{uid:06d}.npz'
    kf = np.load(kf_path, allow_pickle=True)
    ts = float(kf['ts'])
    dt, cloud_path, xyz = nearest_cloud(ts)
    x0, y0, x1, y1 = label_rect(CALIB / 'labelme' / f'kf{uid:06d}.json')
    uvz = project_world(kf, xyz)
    u, v, z = uvz[:, 0], uvz[:, 1], uvz[:, 2]
    in_rect = (z > 0) & (u >= x0) & (u <= x1) & (v >= y0) & (v <= y1)
    if in_rect.sum() == 0:
        raise RuntimeError(f'uid{uid}: no world points inside label rectangle')
    depth_p10 = float(np.percentile(z[in_rect], 10))
    near = in_rect & (z <= depth_p10 + 0.7)
    pts = xyz[near]
    center = np.median(pts, axis=0)
    dist = np.linalg.norm(pts - center, axis=1)
    radius = float(min(1.1, max(0.9, float(np.percentile(dist, 95)) + 0.2)))
    sep = []
    for i, (lo, hi) in enumerate(static_box):
        d = 0.0 if lo <= center[i] <= hi else min(abs(center[i] - lo), abs(center[i] - hi))
        sep.append(d)
    return {
        'name': f'person_uid{uid}',
        'kind': 'person_independent',
        'source': ('human labelme rectangle kf%06d + r3q0_ctl001 keyframe pose and '
                   'cloud_registered world points; same lifting rule as D5 eval_rois '
                   '(depth<=p10+0.7, median, radius=min(1.1,max(0.9,p95+0.2)))' % uid),
        'shape': 'sphere',
        'center': [float(x) for x in center],
        'radius': radius,
        'reference_uid': uid,
        'reference_ts': float(row['header_ts']),
        'bag_rel_sec': rel_sec,
        'label_rect_px': [x0, y0, x1, y1],
        'n_rect_points': int(in_rect.sum()),
        'n_near_points': int(near.sum()),
        'depth_p10': depth_p10,
        'label_json_sha256': sha(CALIB / 'labelme' / f'kf{uid:06d}.json'),
        'frame_png_sha256': row['png_sha256'],
        'keyframe_npz_sha256': sha(kf_path),
        'cloud_npz_sha256': sha(cloud_path),
        'cloud_dt_sec': dt,
        'separation_to_static_box_m': float(np.linalg.norm(sep)),
    }


def input_cloud_check(static_box) -> dict:
    """Count input-cloud points in the static box in the frozen 30 s window."""
    n_clouds = 0
    n_points = 0
    n_static = 0
    mins = np.full(3, np.inf)
    maxs = np.full(3, -np.inf)
    for path in sorted((REPLAY / 'pointclouds').glob('*.npz')):
        with np.load(path) as d:
            ts = float(d['ts'])
            if not (BAG_START <= ts <= BAG_END):
                continue
            xyz = d['xyz']
        n_clouds += 1
        n_points += len(xyz)
        if len(xyz):
            mins = np.minimum(mins, xyz.min(axis=0))
            maxs = np.maximum(maxs, xyz.max(axis=0))
        mask = np.ones(len(xyz), dtype=bool)
        for j, (lo, hi) in enumerate(static_box):
            mask &= (xyz[:, j] >= lo) & (xyz[:, j] <= hi)
        n_static += int(mask.sum())
    return {
        'window_bag_rel_sec': [0.0, 30.0],
        'clouds': n_clouds,
        'input_points': n_points,
        'static_box_input_points': n_static,
        'world_bbox': {'min': mins.tolist(), 'max': maxs.tolist()},
        'note': 'input-cloud coverage only; endpoint counts come from the B1 map census',
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(OUT / 'rois.json'))
    ap.add_argument('--qualification', default=str(OUT / 'roi_qualification.json'))
    args = ap.parse_args()

    manifest = read_manifest()
    static_src = json.loads(STATIC_SOURCE.read_text())
    static_box = tuple(tuple(float(x) for x in pair) for pair in static_src['static_roi']['box'])
    persons = [person_region(uid, manifest, static_box) for uid in PERSON_UIDS]
    payload = {
        'schema': 'tmr-b1-roi-v1',
        'world_frame': 'camera_init',
        'cell_size': 0.1,
        'bag': str(BAG),
        'bag_sha256': sha(BAG),
        'bag_start_lidar_stamp': BAG_START,
        'bag_window_sec': [0.0, 30.0],
        'selection_rule': ('fixed before B1: only human labelme dynamic rectangles inside the '
                           'first 30 s; world lifting uses the earlier r3q0 replay, never B1 ON '
                           'deletions or deletion-count ranking'),
        'regions': persons + [{
            'name': 'static_sentinel',
            'kind': 'static',
            'source': ('reused D5 eval_rois static_roi: fixed back-left world box, '
                       '>=1.5 m from every labelled person centre in the earlier ROI set'),
            'shape': 'box',
            'lo': list(static_box[0]),
            'hi': list(static_box[1]),
            'box_lo': [static_box[0][0], static_box[1][0], static_box[2][0]],
            'box_hi': [static_box[0][1], static_box[1][1], static_box[2][1]],
            'source_file': str(STATIC_SOURCE.relative_to(ROOT)),
            'source_file_sha256': sha(STATIC_SOURCE),
        }],
    }
    # The census loader uses lo/hi arrays; keep the box in that exact form.
    for r in payload['regions']:
        if r['shape'] == 'box':
            r.pop('lo', None)
            r.pop('hi', None)
            r['lo'] = r.pop('box_lo')
            r['hi'] = r.pop('box_hi')
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    qual = {
        'schema': 'tmr-b1-roi-qualification-v1',
        'roi_file': str(out),
        'roi_sha256': sha(out),
        'persons': persons,
        'static_box': [list(static_box[0]), list(static_box[1]), list(static_box[2])],
        'input_cloud_check': input_cloud_check(static_box),
        'independence': ('person labels are human rectangles from the pre-existing calibration '
                         'pack; the D5 confirmed-cell domain is a separate conditional domain '
                         'and is never called independent truth'),
    }
    Path(args.qualification).write_text(json.dumps(qual, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'rois': str(out), 'roi_sha256': qual['roi_sha256'],
                      'persons': [{'name': p['name'], 'center': p['center'],
                                   'radius': p['radius'], 'rel_sec': p['bag_rel_sec']}
                                  for p in persons]}, indent=2))


if __name__ == '__main__':
    main()
