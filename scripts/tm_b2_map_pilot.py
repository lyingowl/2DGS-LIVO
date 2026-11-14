#!/usr/bin/env python3
"""B2-M offline pilot: small-region independent reference vs the existing B1 maps.

Reads only the original Dynamic01.bag, the completed human LabelMe JSONs and the
already-written B1 OFF/ON census exports.  No ROS master, no rosbag play, no
GPU replay, no new run.  The map exports contain aggregate 0.1 m cells (counts
only) and plane centres; they do NOT contain per-point support coordinates, so
this tool never fabricates per-point map truth.

Coordinate chain used here (all sources are in the repository / FAST-LIVO2
config, see the report for line references):
  p_cam = Rcl @ (R_wi^T @ (p_world - p_wi) - extrinsic_T) + Pcl
with
  T_lidar_camera = [Rcl, Pcl]              config/pinhole_m3dgr.yaml
  extrinsic_T    = LiDAR -> IMU translation FAST-LIVO2/config/m3dgr_mid360.yaml
  (Rwi, p_wi)    = B1 LIO final state       fastlivo_mat_out.txt row 0/1
The FAST-LIVO2 LIVMapper adds time_offset/img_time_offset (0.1 s) to the image
header before using it as the image time (LIVMapper.cpp:913).  The B1 mat_out
timestamps match image headers + 0.1 s, so the reference poses use that time.

Run:
  /usr/bin/python3 scripts/tm_b2_map_pilot.py
  /usr/bin/python3 scripts/tm_b2_map_pilot.py --self-check
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

REPO = Path(__file__).resolve().parents[1]
BAG_DEFAULT = '/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag'
B1_DEFAULT = REPO / 'output/s6/tmr_preflight/fast_livo_cleanup_b1'
LOC_DEFAULT = REPO / 'output/s6/tmr_preflight/b2_prepare/localization'
ANN_DEFAULT = REPO / 'output/s6/tmr_preflight/b2_prepare/annotation'
OUT_DEFAULT = REPO / 'output/s6/tmr_preflight/b2_map_pilot'

# Calibration (config/pinhole_m3dgr.yaml, identical values to
# FAST-LIVO2/config/camera_pinhole_m3dgr.yaml).
FX, FY = 607.79772949218, 607.83526613281
CX, CY = 328.79772949218, 245.53321838378
K = np.array([[FX, 0.0, CX], [0.0, FY, CY], [0.0, 0.0, 1.0]])
T_LIDAR_CAMERA = np.array([
    [0.0722207, -0.997387, -0.0020542, -0.0442358],
    [0.521005, 0.039482, -0.85264, -0.411712],
    [0.850493, 0.060508, 0.522494, 0.168568],
    [0.0, 0.0, 0.0, 1.0],
])
# FAST-LIVO2/config/m3dgr_mid360.yaml extrin_calib.extrinsic_T (LiDAR -> IMU,
# R = I) and time_offset.img_time_offset.
EXT_T = np.array([-0.011, -0.02329, 0.04412])
IMG_TIME_OFFSET = 0.1
DEPTH_SCALE_M = 0.001
BAG_START_RECORD = 1732437229.399620

LABELLED = [(8.0, 'frame_req08.00_src007.986.json'),
            (10.0, 'frame_req10.00_src009.988.json'),
            (12.0, 'frame_req12.00_src011.992.json'),
            (23.0, 'frame_req23.00_src022.997.json'),
            (25.0, 'frame_req25.00_src025.011.json'),
            (27.0, 'frame_req27.00_src027.010.json')]
# User confirmed 12-24 s has no person.  These are background-only observations;
# no new human label is created.
BACKGROUND = [14.0, 16.0, 18.0, 20.0, 22.0, 24.0]
# Person surfaces that must be gone by the 30 s snapshot.  27 s is the
# stationary person and is deliberately NOT in this list.
PERSON_FRAMES = [8.0, 10.0, 12.0, 25.0]
# Labeled static check sets.  27 s static also covers the stationary person.
STATIC_FRAMES = [23.0, 25.0, 27.0]
ALL_REQ = sorted({r for r, _ in LABELLED} | set(BACKGROUND))


# --------------------------------------------------------------------------
# geometry
# --------------------------------------------------------------------------
def quat_to_R(q):
    x, y, z, w = [float(v) for v in q]
    n = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def load_tum(path):
    a = np.loadtxt(str(path))
    if a.ndim == 1:
        a = a[None, :]
    return a


class Trajectory:
    """B1 LIO source-time trajectory (TUM, absolute stamps)."""

    def __init__(self, path):
        self.a = load_tum(path)
        t = self.a[:, 0]
        if not np.all(np.diff(t) > 0):
            raise ValueError('trajectory time is not strictly increasing: %s' % path)

    def interp(self, t):
        a = self.a
        if t <= a[0, 0]:
            return a[0, 1:4].copy(), quat_to_R(a[0, 4:8]), float(a[0, 0] - t), None
        if t >= a[-1, 0]:
            return a[-1, 1:4].copy(), quat_to_R(a[-1, 4:8]), float(t - a[-1, 0]), None
        i = int(np.searchsorted(a[:, 0], t))
        t0, t1 = float(a[i - 1, 0]), float(a[i, 0])
        u = (t - t0) / (t1 - t0)
        p = (1.0 - u) * a[i - 1, 1:4] + u * a[i, 1:4]
        q0, q1 = a[i - 1, 4:8], a[i, 4:8]
        if np.dot(q0, q1) < 0:
            q1 = -q1
        q = (1.0 - u) * q0 + u * q1
        q = q / np.linalg.norm(q)
        return p, quat_to_R(q), float(min(t - t0, t1 - t)), (i - 1, i)


class CommonPose:
    """Mean of the two B1 LIO trajectories, to avoid favouring one arm."""

    def __init__(self, off_path, on_path):
        self.off = Trajectory(off_path)
        self.on = Trajectory(on_path)

    def at(self, t):
        p1, R1, d1, _ = self.off.interp(t)
        p2, R2, d2, _ = self.on.interp(t)
        p = 0.5 * (p1 + p2)
        # rotations differ by < ~3 deg over the 30 s pair; average the matrices
        # and re-orthonormalise instead of assuming a quaternion convention.
        R = R1 + R2
        U, _, Vt = np.linalg.svd(R)
        R = U @ Vt
        if np.linalg.det(R) < 0:
            U[:, -1] *= -1
            R = U @ Vt
        return p, R, max(d1, d2), (d1, d2)


def pixel_to_world(u, v, z, p_w, R_w_i):
    """World points for camera pixels (u,v) and depth z (m)."""
    x = (u - CX) / FX * z
    y = (v - CY) / FY * z
    Pc = np.stack([x, y, z], axis=1)
    # p_cam = Rcl (Rwi^T (p_w - pwi) - extT) + Pcl
    # => p_w = pwi + Rwi (Rcl^T (p_cam - Pcl) + extT)
    inv = T_LIDAR_CAMERA[:3, :3].T @ (Pc - T_LIDAR_CAMERA[:3, 3]).T
    Pw = (R_w_i @ (inv + EXT_T[:, None])).T + p_w
    return Pw


def world_to_cam(Pw, p_w, R_w_i):
    return (T_LIDAR_CAMERA[:3, :3] @
            (R_w_i.T @ (Pw - p_w).T - EXT_T[:, None])).T + T_LIDAR_CAMERA[:3, 3]


def project(Pc):
    z = Pc[:, 2]
    uv = (K @ Pc.T).T
    with np.errstate(divide='ignore', invalid='ignore'):
        u = uv[:, 0] / uv[:, 2]
        v = uv[:, 1] / uv[:, 2]
    return u, v, z


# --------------------------------------------------------------------------
# bag extraction
# --------------------------------------------------------------------------
def decode_compressed(data):
    arr = np.frombuffer(bytes(data), np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)


def decode_depth(data):
    b = bytes(data)
    i = b.find(b'\x89PNG')
    if i < 0:
        raise ValueError('no PNG payload in compressedDepth')
    return cv2.imdecode(np.frombuffer(b[i:], np.uint8), cv2.IMREAD_UNCHANGED), b[:i]


def extract_frames(bag_path, reqs, out_dir, img_time_offset):
    """Read the *single nearest* RGB/depth frame for each requested second.

    The earlier version wrote every message within 60 ms, so the last one
    silently overwrote the nearest frame.  The cached frames then no longer
    matched the annotation image header.  Keep only the minimum-|dt| candidate
    per (request, topic) and write it after the bag scan.
    """
    import rosbag
    img_dir = out_dir / 'cache' / 'rgb'
    dep_dir = out_dir / 'cache' / 'depth'
    img_dir.mkdir(parents=True, exist_ok=True)
    dep_dir.mkdir(parents=True, exist_ok=True)
    best = {}
    bag = rosbag.Bag(str(bag_path))
    try:
        for topic, msg, rec_t in bag.read_messages(
                topics=['/camera/color/image_raw/compressed',
                        '/camera/aligned_depth_to_color/image_raw/compressedDepth']):
            rel = msg.header.stamp.to_sec() - BAG_START_RECORD
            near = [r for r in reqs if abs(rel - r) <= 0.06]
            if not near:
                continue
            r = min(near, key=lambda x: abs(rel - x))
            key = (r, topic)
            cand = (abs(rel - r), topic, msg, rec_t, rel)
            if key not in best or cand[0] < best[key][0]:
                best[key] = cand
    finally:
        bag.close()
    rows = []
    for (r, topic), (_dt, _topic, msg, rec_t, rel) in sorted(best.items(),
                                                            key=lambda kv: (kv[0][0], kv[0][1])):
        if 'depth' in topic:
            img, _hdr = decode_depth(msg.data)
            cv2.imwrite(str(dep_dir / ('dep_%05.2f.png' % r)), img)
        else:
            img = decode_compressed(msg.data)
            cv2.imwrite(str(img_dir / ('rgb_%05.2f.png' % r)), img)
        rows.append(dict(requested_rel_s=r, header_unix=float(msg.header.stamp.to_sec()),
                         header_rel_s=float(rel), bag_record_unix=float(rec_t.to_sec()),
                         topic=topic, width=int(msg.width) if hasattr(msg, 'width') else None,
                         height=int(msg.height) if hasattr(msg, 'height') else None,
                         format=str(getattr(msg, 'format', ''))))
    rows.sort(key=lambda x: (x['requested_rel_s'], x['topic']))
    return rows


DEPTH_TOPIC = '/camera/aligned_depth_to_color/image_raw/compressedDepth'


def extract_labeled_depths(bag_path, out_dir, args, tol=0.03):
    """Read only the six depth frames that exactly match the annotated images.

    The pre-existing cache was written by the old multi-candidate loop, so its
    PNGs sit at the last message within 60 ms, not at the annotation header.
    This writes a separate ``cache/depth_labeled`` directory and never touches
    the original cache or the annotation JSON.
    """
    import rosbag
    targets = {}
    for r, _fname in LABELLED:
        targets[r] = _source_header(r, args)
    dep_dir = out_dir / 'cache' / 'depth_labeled'
    dep_dir.mkdir(parents=True, exist_ok=True)
    best = {}
    bag = rosbag.Bag(str(bag_path))
    try:
        for topic, msg, rec_t in bag.read_messages(topics=[DEPTH_TOPIC]):
            h = float(msg.header.stamp.to_sec())
            for r, t in targets.items():
                dt = abs(h - t)
                if dt <= tol and (r not in best or dt < best[r][0]):
                    best[r] = (dt, msg, h, rec_t)
    finally:
        bag.close()
    rows = []
    for r in sorted(targets):
        if r not in best:
            raise RuntimeError('no depth message within %.3f s of annotation %.2f s' % (tol, r))
        dt, msg, h, rec_t = best[r]
        img, _hdr = decode_depth(msg.data)
        cv2.imwrite(str(dep_dir / ('dep_%05.2f.png' % r)), img)
        rows.append(dict(requested_rel_s=r, target_header_unix=targets[r],
                         depth_header_unix=h, dt_s=float(h - targets[r]),
                         bag_record_unix=float(rec_t.to_sec()), path=str(dep_dir / ('dep_%05.2f.png' % r))))
    return rows


def _source_row(r, args):
    for row in args.source_rows:
        if abs(float(row['requested_source_rel_s']) - r) < 1e-6:
            return row
    raise RuntimeError('no source_frames row for %.2f s' % r)


def _source_header(r, args):
    return float(_source_row(r, args)['header_stamp_unix'])


def _header_for(r, args):
    """Header time of the actual image used for this request.

    Labeled frames use the annotation image header (the polygons were drawn on
    that exact image).  Background frames use the cached frame header selected
    by the original extraction, recorded as the max candidate per request.
    """
    if r in [x[0] for x in LABELLED]:
        return _source_header(r, args)
    cache = getattr(args, 'cache_headers', {})
    return float(cache.get(r, _source_header(r, args)))


def _depth_path(out_dir, args, r):
    if r in [x[0] for x in LABELLED]:
        return out_dir / 'cache' / 'depth_labeled' / ('dep_%05.2f.png' % r)
    return out_dir / 'cache' / 'depth' / ('dep_%05.2f.png' % r)


def _rgb_path(out_dir, args, r):
    if r in [x[0] for x in LABELLED]:
        return args.ann / _source_row(r, args)['image_relpath']
    return out_dir / 'cache' / 'rgb' / ('rgb_%05.2f.png' % r)


# --------------------------------------------------------------------------
# labels / reference
# --------------------------------------------------------------------------
def load_label(path):
    d = json.loads(Path(path).read_text())
    h, w = int(d['imageHeight']), int(d['imageWidth'])
    masks = {'person': np.zeros((h, w), np.uint8),
             'static': np.zeros((h, w), np.uint8),
             'unknown': np.zeros((h, w), np.uint8)}
    shapes = []
    for s in d.get('shapes') or []:
        lab = str(s.get('label', ''))
        pts = np.asarray(s.get('points') or [], dtype=np.float64)
        if pts.size == 0:
            continue
        shapes.append((lab, pts))
        if lab in masks:
            cv2.fillPoly(masks[lab], [np.round(pts).astype(np.int32)], 1)
    # Unknown wins over person/static, then person over static (the schema
    # says overlaps should be resolved in that order).  Human files here have
    # only person/static, so this is defensive.
    masks['person'][masks['unknown'] > 0] = 0
    masks['static'][(masks['unknown'] > 0) | (masks['person'] > 0)] = 0
    return d, masks, shapes, w, h


def depth_gradient(depth_m):
    gx = np.abs(depth_m[:, 2:] - depth_m[:, :-2])
    gy = np.abs(depth_m[2:, :] - depth_m[:-2, :])
    g = np.zeros_like(depth_m)
    g[:, 1:-1] = np.maximum(g[:, 1:-1], gx)
    g[1:-1, :] = np.maximum(g[1:-1, :], gy)
    return g


def build_reference(out_dir, args, time_offset=None, pose_shift=0.0, depth_scale=None):
    """Back-project all labelled/background frames into the B1 world frame.

    ``time_offset`` / ``pose_shift`` / ``depth_scale`` exist only for the
    sensitivity sweeps; the default call uses the verified values.
    """
    time_offset = args.img_offset if time_offset is None else time_offset
    depth_scale = DEPTH_SCALE_M if depth_scale is None else depth_scale
    rgb_paths = {r: _rgb_path(out_dir, args, r) for r in ALL_REQ}
    dep_paths = {r: _depth_path(out_dir, args, r) for r in ALL_REQ}
    common = CommonPose(args.loc / 'b1_off_lio_recovered_source.tum',
                        args.loc / 'b1_on_lio_recovered_source.tum')
    frame_rows = []
    pixels = defaultdict(list)
    ref = {'person': [], 'static': [], 'background': []}
    meta = defaultdict(list)
    for r in ALL_REQ:
        bgr = cv2.imread(str(rgb_paths[r]), cv2.IMREAD_COLOR)
        dep_raw = cv2.imread(str(dep_paths[r]), cv2.IMREAD_UNCHANGED)
        if bgr is None or dep_raw is None:
            raise RuntimeError('missing cached frame %s' % r)
        depth = dep_raw.astype(np.float64) * depth_scale
        grad = depth_gradient(depth)
        # Labeled frames use the annotation image header; background frames use
        # the header of the frame actually cached.  RGB/depth share a header.
        header = _header_for(r, args)
        t_img = header + time_offset + pose_shift
        p_w, R_w_i, pose_dt, pose_pair = common.at(t_img)
        lab = None
        if r in [x[0] for x in LABELLED]:
            fname = [x[1] for x in LABELLED if x[0] == r][0]
            lab, masks, shapes, w, h = load_label(args.ann / 'completed' / fname)
            # Per the annotation schema, every pixel not covered by person or
            # static is unknown (explicit unknown + unmarked background).
            unknown_ratio = float(1.0 - ((masks['person'] > 0) | (masks['static'] > 0)).mean())
            sets = {'person': masks['person'], 'static': masks['static']}
        else:
            shapes = []
            sets = {'background': np.ones(depth.shape, np.uint8)}
            unknown_ratio = 0.0
        for lab_name, mask in sets.items():
            mask = cv2.erode(mask, np.ones((3, 3), np.uint8))
            ok = (mask > 0) & (depth > 0.3) & (depth < 12.0) & (grad < 0.05)
            v, u = np.nonzero(ok)
            if len(u) == 0:
                continue
            z = depth[v, u]
            Pw = pixel_to_world(u, v, z, p_w, R_w_i)
            ref[lab_name].append(Pw)
            pixels[lab_name].append(np.stack([u, v], 1))
            meta[lab_name].append(dict(req=r, n=len(u), header_unix=header,
                                       img_time=t_img, pose_dt=pose_dt,
                                       cx=float(Pw[:, 0].mean()), cy=float(Pw[:, 1].mean()),
                                       cz=float(Pw[:, 2].mean()),
                                       z_p50=float(np.median(z)),
                                       z_p95=float(np.percentile(z, 95))))
            frame_rows.append(dict(requested_rel_s=r, label=lab_name,
                                   pixels_labeled=int(mask.sum()),
                                   pixels_depth_valid=int(((mask > 0) & (depth > 0)).sum()),
                                   pixels_used=int(len(u)),
                                   pixels_depth_edge=int(((mask > 0) & (depth > 0) & (depth < 12) & (grad >= 0.05)).sum()),
                                   unknown_ratio=unknown_ratio,
                                   header_rel_s=header - BAG_START_RECORD,
                                   img_time_rel_s=t_img - BAG_START_RECORD,
                                   pose_dt_s=pose_dt,
                                   z_p50=float(np.median(z)) if len(z) else None,
                                   z_p95=float(np.percentile(z, 95)) if len(z) else None))
    for k in ref:
        ref[k] = np.concatenate(ref[k], 0) if ref[k] else np.zeros((0, 3))
    # Voxel-downsample reference to 5 cm unique centres for scoring, but keep
    # the raw points for reprojection/visibility checks.
    ref_ds = {k: voxel_downsample(v, 0.05) for k, v in ref.items()}
    return ref, ref_ds, frame_rows, meta, pixels, common


def voxel_downsample(P, cell):
    if len(P) == 0:
        return P
    keys = np.floor(P / cell).astype(np.int64)
    _, idx = np.unique(keys, axis=0, return_index=True)
    return P[idx]


class Nearest:
    """Exact nearest-neighbour distances.

    Uses ``scipy.spatial.cKDTree`` when the selected interpreter has it (the
    existing gs_env does).  The chunked BLAS fallback is kept for a plain
    interpreter without scipy.  Both paths return the same exact distances;
    the KD-tree only removes the O(N*M) 13-minute brute-force scan.
    """

    def __init__(self, R):
        self.R = np.asarray(R, dtype=np.float64)
        self.r2 = np.einsum('ij,ij->i', self.R, self.R) if len(self.R) else np.zeros(0)
        self.tree = None
        if len(self.R):
            try:
                from scipy.spatial import cKDTree
                self.tree = cKDTree(self.R)
            except Exception:
                self.tree = None

    def min_dist(self, Q, maxr=None, chunk=256):
        out, _ = self.min_dist_idx(Q, chunk=chunk)
        if maxr is not None:
            out = np.asarray(out, dtype=np.float64)
            out[out > maxr] = np.inf
        return out

    def has_within(self, Q, radius):
        return self.min_dist(Q, maxr=radius) <= radius

    def min_dist_idx(self, Q, chunk=256):
        """Nearest distance and the index of the nearest reference point."""
        Q = np.atleast_2d(np.asarray(Q, dtype=np.float64))
        out = np.full(len(Q), np.inf)
        idx = np.full(len(Q), -1, dtype=np.int64)
        if not len(self.R) or not len(Q):
            return out, idx
        if self.tree is not None:
            d, j = self.tree.query(Q, k=1, workers=-1)
            return np.asarray(d, dtype=np.float64), np.asarray(j, dtype=np.int64)
        for s in range(0, len(Q), chunk):
            q = Q[s:s + chunk]
            d2 = (np.einsum('ij,ij->i', q, q)[:, None] + self.r2[None, :]
                  - 2.0 * (q @ self.R.T))
            np.maximum(d2, 0.0, out=d2)
            j = d2.argmin(axis=1)
            out[s:s + chunk] = np.sqrt(d2[np.arange(len(q)), j])
            idx[s:s + chunk] = j
        return out, idx


# --------------------------------------------------------------------------
# map exports
# --------------------------------------------------------------------------
def load_map(b1_dir, arm):
    cells = []
    for line in open(b1_dir / arm / 'census.json.cells.jsonl'):
        line = line.strip()
        if line:
            cells.append(json.loads(line))
    planes = []
    for line in open(b1_dir / arm / 'census.json.planes.jsonl'):
        line = line.strip()
        if line:
            planes.append(json.loads(line))
    vio = []
    for line in open(b1_dir / arm / 'census.json.vio_cells.jsonl'):
        line = line.strip()
        if line:
            vio.append(json.loads(line))
    census = json.loads((b1_dir / arm / 'census.json').read_text())
    cell_size = float(census.get('cell_size', 0.1))
    C = np.array([(np.asarray(x['cell'], dtype=np.float64) + 0.5) * cell_size for x in cells])
    Cw = np.array([float(x.get('main_entries', 0)) for x in cells])
    P = np.array([x['center'] for x in planes], dtype=np.float64) if planes else np.zeros((0, 3))
    V = np.array([(np.asarray(x['cell'], dtype=np.float64) + 0.5) * cell_size for x in vio]) if vio else np.zeros((0, 3))
    return dict(cells=C, cell_weights=Cw, cell_size=cell_size, planes=P,
                planes_raw=planes, vio=V, census=census)


# --------------------------------------------------------------------------
# scoring
# --------------------------------------------------------------------------
def stats(v):
    v = np.asarray(v, dtype=np.float64)
    if not len(v):
        return dict(n=0, median=None, p95=None, mean=None, max=None)
    return dict(n=int(len(v)), median=float(np.median(v)),
                p95=float(np.percentile(v, 95)), mean=float(np.mean(v)),
                max=float(np.max(v)))


def arm_distances(mapdata, ref_ds):
    """Compute every nearest-neighbour distance vector once per arm.

    The expensive part of the pilot is the NN search, and it does not depend on
    the tolerance tau, so it is hoisted out of the tau loop.
    """
    person = ref_ds['person']
    static = ref_ds['static']
    bg = ref_ds['background']
    # Background observations are only used to separate "person volume" from
    # "background behind the person"; the labelled-static metric below keeps
    # its own denominator so the two questions stay separate.
    if len(static) and len(bg):
        static_all = np.concatenate([static, bg], 0)
    else:
        static_all = static if len(static) else bg
    cells = mapdata['cells']
    planes = mapdata['planes']
    vio = mapdata['vio']

    person_idx = Nearest(person)
    static_idx = Nearest(static_all)
    cells_idx = Nearest(cells)
    planes_idx = Nearest(planes)

    d = {}
    d['person_cells'] = person_idx.min_dist(cells) if len(person) and len(cells) else np.full(len(cells), np.inf)
    d['static_cells'] = static_idx.min_dist(cells) if len(static_all) and len(cells) else np.full(len(cells), np.inf)
    d['person_planes'] = person_idx.min_dist(planes) if len(person) and len(planes) else np.full(len(planes), np.inf)
    d['static_planes'] = static_idx.min_dist(planes) if len(static_all) and len(planes) else np.full(len(planes), np.inf)
    d['person_vio'] = person_idx.min_dist(vio) if len(person) and len(vio) else np.full(len(vio), np.inf)
    d['static_vio'] = static_idx.min_dist(vio) if len(static_all) and len(vio) else np.full(len(vio), np.inf)

    # Reference -> map: how much of the independently built person surface the
    # B1 export actually retains.
    d['ref_person_cells'] = cells_idx.min_dist(person) if len(person) and len(cells) else np.full(len(person), np.inf)
    d['ref_person_planes'] = planes_idx.min_dist(person) if len(person) and len(planes) else np.full(len(person), np.inf)

    # Static coverage: 0.1 m unique cells so one dense patch cannot dominate.
    static_vox = voxel_downsample(static, 0.1) if len(static) else static
    bg_vox = voxel_downsample(bg, 0.1) if len(bg) else bg
    if len(static_vox) and len(bg_vox):
        static_eval = np.concatenate([static_vox, bg_vox], 0)
    else:
        static_eval = static_vox if len(static_vox) else bg_vox
    if len(cells):
        lo = cells.min(0) - 0.5
        hi = cells.max(0) + 0.5
        in_dom = np.all((static_eval >= lo) & (static_eval <= hi), axis=1)
    else:
        in_dom = np.zeros(len(static_eval), bool)
    d['static_eval'] = static_eval
    d['in_domain'] = in_dom
    d['static_eval_cells'] = cells_idx.min_dist(static_eval) if len(static_eval) and len(cells) else np.full(len(static_eval), np.inf)
    d['static_eval_planes'] = planes_idx.min_dist(static_eval) if len(static_eval) and len(planes) else np.full(len(static_eval), np.inf)

    # Map geometry restricted to the static reference bbox + 0.5 m: is the map
    # displaced, or simply sparse where the reference is dense?
    if len(static_eval):
        lo = static_eval.min(0) - 0.5
        hi = static_eval.max(0) + 0.5
        mc = cells[np.all((cells >= lo) & (cells <= hi), axis=1)] if len(cells) else cells
        mp = planes[np.all((planes >= lo) & (planes <= hi), axis=1)] if len(planes) else planes
        static_eval_idx = Nearest(static_eval)
        d['region_cells_d'] = static_eval_idx.min_dist(mc) if len(mc) else np.array([])
        d['region_planes_d'] = static_eval_idx.min_dist(mp) if len(mp) else np.array([])
        d['n_bbox_cells'] = int(len(mc))
        d['n_bbox_planes'] = int(len(mp))
    else:
        d['region_cells_d'] = np.array([])
        d['region_planes_d'] = np.array([])
        d['n_bbox_cells'] = 0
        d['n_bbox_planes'] = 0
    return d


def reference_views(out_dir, args, common):
    """Depth/pose/static-valid views used only for the map visibility gate."""
    views = []
    for r in ALL_REQ:
        fd = frame_data(out_dir, args, r, common)
        if r in [x[0] for x in LABELLED]:
            fname = [x[1] for x in LABELLED if x[0] == r][0]
            _d, masks, _s, _w, _h = load_label(args.ann / 'completed' / fname)
            valid = masks['static'].copy()
        else:
            valid = np.ones(fd['depth'].shape, np.uint8)
        views.append(dict(depth=fd['depth'], valid=valid, p_w=fd['p_w'], R_w_i=fd['R_w_i']))
    return views


def add_visibility_distances(d, mapdata, ref_ds, views, gate=0.5):
    """Map->reference distances after keeping only map points visible in a reference view.

    The bbox-only version includes map surfaces inside the 3D reference bbox
    that no reference camera ever saw (other rooms, behind walls); those points
    inflate the map->reference median.  A map point counts as visible when it
    projects into a reference image *and* the reference depth at that pixel is
    within ``gate`` metres of the map point depth.  The gate is a visibility
    filter, not a scoring tolerance, and is 5x the 0.1 m census cell.
    """
    bg = ref_ds['background']
    static = ref_ds['static']
    ref_all = np.concatenate([static, bg], 0) if len(static) and len(bg) else (
        static if len(static) else bg)
    if not len(ref_all):
        d['visible_cells_d'] = np.array([])
        d['visible_planes_d'] = np.array([])
        d['n_visible_cells'] = 0
        d['n_visible_planes'] = 0
        d['visibility_gate_m'] = gate
        return d
    idx = Nearest(ref_all)
    lo, hi = ref_all.min(0) - 0.5, ref_all.max(0) + 0.5
    out = {}
    for name in ('cells', 'planes'):
        P = mapdata[name]
        if not len(P):
            out[name] = (np.array([]), 0, 0)
            continue
        inb = P[np.all((P >= lo) & (P <= hi), axis=1)]
        vis = np.zeros(len(inb), bool)
        for view in views:
            Pc = world_to_cam(inb, view['p_w'], view['R_w_i'])
            u, v, z = project(Pc)
            ok = ((z > 0.3) & (z < 12.0) &
                  (u >= 0) & (u < view['depth'].shape[1]) &
                  (v >= 0) & (v < view['depth'].shape[0]))
            if not ok.any():
                continue
            ui = np.clip(np.round(u).astype(np.int64), 0, view['depth'].shape[1] - 1)
            vi = np.clip(np.round(v).astype(np.int64), 0, view['depth'].shape[0] - 1)
            dref = view['depth'][vi, ui]
            ok &= (view['valid'][vi, ui] > 0) & (dref > 0.3) & (dref < 12.0)
            ok &= np.abs(z - dref) <= gate
            vis |= ok
        out[name] = (idx.min_dist(inb[vis]) if vis.any() else np.array([]), int(vis.sum()), int(len(inb)))
    d['visible_cells_d'], d['n_visible_cells'], d['n_bbox_cells_vis'] = out['cells']
    d['visible_planes_d'], d['n_visible_planes'], d['n_bbox_planes_vis'] = out['planes']
    d['visibility_gate_m'] = gate
    return d


def score_arm(mapdata, d, tau):
    """Score one arm at one tolerance from precomputed distances."""
    person = d['ref_person_cells']
    cells = mapdata['cells']
    planes = mapdata['planes']
    vio = mapdata['vio']

    def counts(P, dp, ds):
        if len(P) == 0:
            return dict(gross=0, residual=0, excluded_as_static=0, ratio=None,
                        denom_all=0, denom_region=0)
        gross = dp <= tau
        residual = gross & (ds > tau)
        return dict(gross=int(gross.sum()), residual=int(residual.sum()),
                    excluded_as_static=int((gross & ~(ds > tau)).sum()),
                    ratio=(float(residual.sum()) / float(gross.sum()) if gross.sum() else None),
                    denom_all=int(len(P)), denom_region=int(gross.sum()))

    static_eval = d['static_eval']
    in_dom = d['in_domain']
    cov = dict(n_ref=int(len(static_eval)), n_in_domain=int(in_dom.sum()),
               covered_by_cells=int(((d['static_eval_cells'] <= tau) & in_dom).sum()) if len(static_eval) else 0,
               covered_by_planes=int(((d['static_eval_planes'] <= tau) & in_dom).sum()) if len(static_eval) else 0)
    cov['coverage_cells'] = (float(cov['covered_by_cells']) / float(cov['n_in_domain']) if cov['n_in_domain'] else None)
    cov['coverage_planes'] = (float(cov['covered_by_planes']) / float(cov['n_in_domain']) if cov['n_in_domain'] else None)

    n_person = len(person)
    return dict(
        tau=tau,
        person=dict(cells=counts(cells, d['person_cells'], d['static_cells']),
                    planes=counts(planes, d['person_planes'], d['static_planes']),
                    vio_cells=counts(vio, d['person_vio'], d['static_vio']),
                    reference_coverage=dict(
                        n_ref=n_person,
                        covered_by_cells=int((d['ref_person_cells'] <= tau).sum()) if n_person else 0,
                        covered_by_planes=int((d['ref_person_planes'] <= tau).sum()) if n_person else 0,
                        ratio_cells=(float((d['ref_person_cells'] <= tau).sum()) / n_person if n_person else None),
                        ratio_planes=(float((d['ref_person_planes'] <= tau).sum()) / n_person if n_person else None))),
        static=dict(coverage=cov,
                    map_to_reference=dict(cells=stats(d['region_cells_d']),
                                          planes=stats(d['region_planes_d'])),
                    visible_map_to_reference=dict(
                        cells=stats(d.get('visible_cells_d', [])),
                        planes=stats(d.get('visible_planes_d', [])),
                        n_visible_cells=d.get('n_visible_cells', 0),
                        n_visible_planes=d.get('n_visible_planes', 0),
                        n_bbox_cells=d.get('n_bbox_cells_vis', 0),
                        n_bbox_planes=d.get('n_bbox_planes_vis', 0),
                        visibility_gate_m=d.get('visibility_gate_m')),
                    reference_to_map=dict(cells=stats(d['static_eval_cells']),
                                          planes=stats(d['static_eval_planes']))),
        effective=dict(tau=tau, person_ref_points=int(n_person),
                       static_ref_points=int(len(static_eval)),
                       map_cells=int(len(cells)), map_planes=int(len(planes)),
                       map_vio_cells=int(len(vio))))


def score_sensitivity(arm, scored):
    rows = []
    for tau, sc in sorted(scored.items()):
        rows.append(dict(arm=arm, tau=tau,
                         residual_cells=sc['person']['cells']['residual'],
                         gross_cells=sc['person']['cells']['gross'],
                         residual_planes=sc['person']['planes']['residual'],
                         gross_planes=sc['person']['planes']['gross'],
                         static_coverage_cells=sc['static']['coverage']['coverage_cells'],
                         static_coverage_planes=sc['static']['coverage']['coverage_planes'],
                         static_dist_cells_median=sc['static']['map_to_reference']['cells']['median'],
                         static_dist_cells_p95=sc['static']['map_to_reference']['cells']['p95'],
                         static_dist_planes_median=sc['static']['map_to_reference']['planes']['median'],
                         static_dist_planes_p95=sc['static']['map_to_reference']['planes']['p95'],
                         static_visible_cells_median=sc['static']['visible_map_to_reference']['cells']['median'],
                         static_visible_cells_p95=sc['static']['visible_map_to_reference']['cells']['p95'],
                         static_visible_planes_median=sc['static']['visible_map_to_reference']['planes']['median'],
                         static_visible_planes_p95=sc['static']['visible_map_to_reference']['planes']['p95']))
    return rows


# --------------------------------------------------------------------------
# overlays
# --------------------------------------------------------------------------
def draw_polygons(bgr, shapes):
    out = bgr.copy()
    for lab, pts in shapes:
        color = (0, 0, 255) if lab == 'person' else (255, 0, 0) if lab == 'static' else (0, 255, 255)
        cv2.polylines(out, [np.round(pts).astype(np.int32)], True, color, 2, cv2.LINE_AA)
    return out


def overlay_frame(bgr, shapes, ref_pts, ref_labels, map_planes, map_cells, p_w, R_w_i, title,
                  ref_stride=25):
    out = draw_polygons(bgr, shapes)
    # Reference points from this view (validates back-projection).  Deliberately
    # thinned: a dense depth cloud would hide the map points we are checking.
    if len(ref_pts):
        Pc = world_to_cam(ref_pts, p_w, R_w_i)
        u, v, z = project(Pc)
        ok = (z > 0.2) & (u >= 0) & (u < out.shape[1]) & (v >= 0) & (v < out.shape[0])
        for lab, col in [('person', (0, 0, 255)), ('static', (255, 0, 0)), ('background', (0, 200, 0))]:
            m = ok & (ref_labels == lab)
            for uu, vv in zip(u[m][::ref_stride], v[m][::ref_stride]):
                cv2.circle(out, (int(round(uu)), int(round(vv))), 1, col, -1)
    # Map planes/cells, projected with the same pose.  Draw on top of the
    # reference so a systematic offset is visible as a colour shift.
    for P, col, rad in [(map_planes, (0, 255, 0), 3), (map_cells, (0, 165, 255), 1)]:
        if P is None or not len(P):
            continue
        Pc = world_to_cam(P, p_w, R_w_i)
        u, v, z = project(Pc)
        ok = (z > 0.2) & (u >= 0) & (u < out.shape[1]) & (v >= 0) & (v < out.shape[0])
        for uu, vv in zip(u[ok], v[ok]):
            cv2.circle(out, (int(round(uu)), int(round(vv))), rad, col, -1)
    out = draw_polygons(out, shapes)
    cv2.putText(out, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(out, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    return out


def frame_data(out_dir, args, r, common):
    """RGB/depth/label/polygon/pose for one requested source-relative second."""
    if r in [x[0] for x in LABELLED]:
        fname = [x[1] for x in LABELLED if x[0] == r][0]
        d, masks, shapes, w, h = load_label(args.ann / 'completed' / fname)
        sets = {'person': masks['person'], 'static': masks['static']}
    else:
        shapes = []
        sets = {'background': np.ones((480, 640), np.uint8)}
    bgr = cv2.imread(str(_rgb_path(out_dir, args, r)), cv2.IMREAD_COLOR)
    dep = cv2.imread(str(_depth_path(out_dir, args, r)),
                     cv2.IMREAD_UNCHANGED).astype(np.float64) * DEPTH_SCALE_M
    if bgr is None or dep is None:
        raise RuntimeError('missing cached frame %.2f' % r)
    grad = depth_gradient(dep)
    header = _header_for(r, args)
    p_w, R_w_i = common.at(header + args.img_offset)[:2]
    pts = {}
    for lab, mask in sets.items():
        mask = cv2.erode(mask, np.ones((3, 3), np.uint8))
        ok = (mask > 0) & (dep > 0.3) & (dep < 12.0) & (grad < 0.05)
        v, u = np.nonzero(ok)
        pts[lab] = (pixel_to_world(u, v, dep[v, u], p_w, R_w_i)
                    if len(u) else np.zeros((0, 3)))
    return dict(r=r, bgr=bgr, depth=dep, shapes=shapes, pts=pts,
                p_w=p_w, R_w_i=R_w_i, header=header)


def per_frame_coverage(out_dir, maps, common, args):
    """Coverage/distance per observation frame: localises domain vs registration vs density."""
    rows = []
    ci = {arm: Nearest(maps[arm]['cells']) for arm in maps}
    pi = {arm: Nearest(maps[arm]['planes']) for arm in maps}
    bbox = {arm: (maps[arm]['cells'].min(0), maps[arm]['cells'].max(0)) for arm in maps}
    for r in ALL_REQ:
        fd = frame_data(out_dir, args, r, common)
        for lab, Pw in fd['pts'].items():
            if not len(Pw):
                continue
            for arm in ('off', 'on'):
                dc = ci[arm].min_dist(Pw)
                dp = pi[arm].min_dist(Pw)
                lo, hi = bbox[arm]
                inside = np.all((Pw >= lo) & (Pw <= hi), axis=1)
                rows.append(dict(
                    arm=arm, frame_rel_s=r, label=lab, n_ref=int(len(Pw)),
                    in_map_bbox_ratio=float(inside.mean()),
                    cells_median=float(np.median(dc)), cells_p95=float(np.percentile(dc, 95)),
                    cells_cov_tau010=float((dc <= 0.1).mean()),
                    cells_cov_tau020=float((dc <= 0.2).mean()),
                    planes_median=float(np.median(dp)), planes_p95=float(np.percentile(dp, 95)),
                    planes_cov_tau010=float((dp <= 0.1).mean()),
                    planes_cov_tau020=float((dp <= 0.2).mean())))
    return rows


def ghost_candidates(maps, ref_ds, tau=0.1):
    """Map cells/planes close to the 8/10/12/25 s person reference and not static.

    This is a coarse candidate list, not per-point ghost truth: B1 exports only
    0.1 m cell counts and plane centres, with no support-point XYZ.
    """
    person = Nearest(ref_ds['person'])
    static_all = np.concatenate([ref_ds['static'], ref_ds['background']], 0)
    static = Nearest(static_all)
    rows = []
    for arm in ('off', 'on'):
        for kind, P in [('cell', maps[arm]['cells']), ('plane', maps[arm]['planes'])]:
            if not len(P):
                continue
            dp = person.min_dist(P)
            ds = static.min_dist(P)
            sel = dp <= tau
            for p, a, b in zip(P[sel], dp[sel], ds[sel]):
                rows.append(dict(arm=arm, kind=kind, x=float(p[0]), y=float(p[1]), z=float(p[2]),
                                 d_person=float(a), d_static=float(b),
                                 residual=bool(b > tau), tau=tau))
    return rows


def make_ghost_overlays(out_dir, maps, ref_ds, common, args):
    """Project person-volume map candidates onto the later empty-background frames."""
    ov = out_dir / 'overlays'
    ov.mkdir(parents=True, exist_ok=True)
    person = Nearest(ref_ds['person'])
    static_all = np.concatenate([ref_ds['static'], ref_ds['background']], 0)
    static = Nearest(static_all)
    check = []
    for r in BACKGROUND:
        fd = frame_data(out_dir, args, r, common)
        imgs = {}
        ghost_uv = {}
        for arm in ('off', 'on'):
            C = maps[arm]['cells']
            P = maps[arm]['planes']
            dcp = person.min_dist(C) if len(C) else np.array([])
            dsp = static.min_dist(C) if len(C) else np.array([])
            gcell = C[(dcp <= 0.1) & (dsp > 0.1)] if len(C) else C
            dpp = person.min_dist(P) if len(P) else np.array([])
            dsp2 = static.min_dist(P) if len(P) else np.array([])
            gplane = P[(dpp <= 0.1) & (dsp2 > 0.1)] if len(P) else P
            img = draw_polygons(fd['bgr'], fd['shapes'])
            # Faint map context: all cells in this view, thin orange.
            Pc = world_to_cam(C, fd['p_w'], fd['R_w_i'])
            u, v, z = project(Pc)
            ok = (z > 0.2) & (u >= 0) & (u < img.shape[1]) & (v >= 0) & (v < img.shape[0])
            for uu, vv in zip(u[ok][::4], v[ok][::4]):
                cv2.circle(img, (int(round(uu)), int(round(vv))), 1, (0, 165, 255), -1)
            # Candidate residual person-volume points, highlighted.
            uv = []
            for G, col, rad in [(gcell, (0, 0, 255), 4), (gplane, (255, 0, 255), 5)]:
                if not len(G):
                    continue
                Pc = world_to_cam(G, fd['p_w'], fd['R_w_i'])
                u, v, z = project(Pc)
                ok = (z > 0.2) & (u >= 0) & (u < img.shape[1]) & (v >= 0) & (v < img.shape[0])
                for uu, vv in zip(u[ok], v[ok]):
                    cv2.circle(img, (int(round(uu)), int(round(vv))), rad, col, 2)
                    uv.append((float(uu), float(vv)))
            title = '%s %.0fs ghost cells=%d planes=%d (red/magenta)' % (
                arm.upper(), r, len(gcell), len(gplane))
            cv2.putText(img, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(img, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
            imgs[arm] = img
            ghost_uv[arm] = uv
            check.append(dict(frame_rel_s=r, arm=arm, ghost_cells=int(len(gcell)),
                              ghost_planes=int(len(gplane)), in_view_points=int(len(uv))))
            cv2.imwrite(str(ov / ('background_req%05.2f_%s.png' % (r, arm))), img)
        pair = cv2.hconcat([imgs['off'], imgs['on']])
        cv2.imwrite(str(ov / ('background_req%05.2f_off_vs_on.png' % r)), pair)
        # Zoom on the union of visible ghost projections, if any.
        uv = ghost_uv['off'] + ghost_uv['on']
        if uv:
            xs = [p[0] for p in uv]
            ys = [p[1] for p in uv]
            x0, x1 = max(0, int(min(xs)) - 40), min(640, int(max(xs)) + 40)
            y0, y1 = max(0, int(min(ys)) - 40), min(480, int(max(ys)) + 40)
            crops = {}
            for arm in ('off', 'on'):
                crop = imgs[arm][y0:y1, x0:x1]
                if crop.size:
                    crop = cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_NEAREST)
                    cv2.imwrite(str(ov / ('ghost_zoom_req%05.2f_%s.png' % (r, arm))), crop)
                    crops[arm] = crop
            if len(crops) == 2:
                cv2.imwrite(str(ov / ('ghost_zoom_req%05.2f_off_vs_on.png' % r)),
                            cv2.hconcat([crops['off'], crops['on']]))
    return check


def make_overlays(out_dir, maps, ref, ref_ds, common, args):
    ov = out_dir / 'overlays'
    ov.mkdir(parents=True, exist_ok=True)
    for r in sorted({x[0] for x in LABELLED}):
        fname = [x[1] for x in LABELLED if x[0] == r][0]
        d, masks, shapes, w, h = load_label(args.ann / 'completed' / fname)
        bgr = cv2.imread(str(_rgb_path(out_dir, args, r)), cv2.IMREAD_COLOR)
        header = _header_for(r, args)
        p_w, R_w_i, _, _ = common.at(header + args.img_offset)
        # Per-view reference points (raw, not downsampled) for this frame.
        Pw = np.concatenate([P for P in [ref['person'], ref['static']] if len(P)], 0)
        # The overlay is easier to read if we only use the points that belong
        # to this frame; build them again from the cached frame.
        dep = cv2.imread(str(_depth_path(out_dir, args, r)),
                         cv2.IMREAD_UNCHANGED).astype(np.float64) * DEPTH_SCALE_M
        grad = depth_gradient(dep)
        pts = []
        labs = []
        for lab in ('person', 'static'):
            m = cv2.erode(masks[lab], np.ones((3, 3), np.uint8))
            ok = (m > 0) & (dep > 0.3) & (dep < 12) & (grad < 0.05)
            v, u = np.nonzero(ok)
            if len(u):
                pts.append(pixel_to_world(u, v, dep[v, u], p_w, R_w_i))
                labs += [lab] * len(u)
        pts = np.concatenate(pts, 0) if pts else np.zeros((0, 3))
        labs = np.array(labs)
        for arm in ('off', 'on'):
            img = overlay_frame(bgr, shapes, pts, labs, maps[arm]['planes'], maps[arm]['cells'],
                                p_w, R_w_i,
                                '%s %.0fs planes=%d cells=%d ref=%d' % (
                                    arm.upper(), r, len(maps[arm]['planes']), len(maps[arm]['cells']), len(pts)))
            cv2.imwrite(str(ov / ('frame_req%05.2f_%s.png' % (r, arm))), img)
            img_map = overlay_frame(bgr, shapes, np.zeros((0, 3)), np.array([]),
                                    maps[arm]['planes'], maps[arm]['cells'], p_w, R_w_i,
                                    '%s %.0fs map-only planes=%d cells=%d' % (
                                        arm.upper(), r, len(maps[arm]['planes']), len(maps[arm]['cells'])))
            cv2.imwrite(str(ov / ('frame_req%05.2f_%s_map.png' % (r, arm))), img_map)
    for r in sorted({x[0] for x in LABELLED}):
        for suffix in ('', '_map'):
            a = cv2.imread(str(ov / ('frame_req%05.2f_off%s.png' % (r, suffix))))
            b = cv2.imread(str(ov / ('frame_req%05.2f_on%s.png' % (r, suffix))))
            if a is not None and b is not None:
                cv2.imwrite(str(ov / ('frame_req%05.2f_off_vs_on%s.png' % (r, suffix))),
                            cv2.hconcat([a, b]))
    return ov


# --------------------------------------------------------------------------
# registration diagnostics
# --------------------------------------------------------------------------
def registration_report(meta, ref_ds, mapdata, d, scored, common, args):
    """Cross-source checks that the human reference and the B1 map share a frame."""
    out = {}
    roi = json.loads((args.b1 / 'prepare' / 'rois.json').read_text())
    rois = {r['name']: r for r in roi['regions'] if 'center' in r}
    cents = {float(m['req']): m for m in meta['person']}
    for name, req in [('person_uid31', 10.0), ('person_uid79', 25.0)]:
        if name not in rois or req not in cents:
            continue
        c = rois[name]['center']
        m = cents[req]
        dist = float(np.linalg.norm(np.array([m['cx'], m['cy'], m['cz']]) - np.array(c)))
        out[name] = dict(req=req, ref_centroid=[m['cx'], m['cy'], m['cz']],
                         roi_center=c, roi_radius=rois[name].get('radius'),
                         centroid_to_roi_m=dist,
                         inside_roi=bool(dist <= float(rois[name].get('radius', 0.0))))
    # Map displacement inside the static reference region, in common coordinates.
    # ``arm_distances`` returns flat region_cells_d / region_planes_d vectors;
    # there is no nested ``d['static']`` block (that was the previous crash).
    out['map_to_static_reference'] = dict(
        cells=stats(d['region_cells_d']),
        planes=stats(d['region_planes_d']),
        n_map_cells_in_bbox=d['n_bbox_cells'],
        n_map_planes_in_bbox=d['n_bbox_planes'])
    out['visible_map_to_static_reference'] = dict(
        cells=stats(d.get('visible_cells_d', [])),
        planes=stats(d.get('visible_planes_d', [])),
        n_visible_cells=d.get('n_visible_cells', 0),
        n_visible_planes=d.get('n_visible_planes', 0),
        visibility_gate_m=d.get('visibility_gate_m'))
    # Static reference coverage / person residual at the nominal 0.1 m tolerance.
    out['at_tau_0.1'] = dict(
        static_coverage_cells=scored[0.1]['static']['coverage']['coverage_cells'],
        static_coverage_planes=scored[0.1]['static']['coverage']['coverage_planes'],
        person_ref_covered_by_cells=scored[0.1]['person']['reference_coverage']['covered_by_cells'],
        person_ref_n=scored[0.1]['person']['reference_coverage']['n_ref'])
    # Pose-time stability: how far a fixed 2 m point moves when the image time
    # is shifted by the ICP tolerance (50 ms) and the sensitivity step (20 ms).
    rows = []
    for r in ALL_REQ:
        header = _header_for(r, args)
        t_img = header + args.img_offset
        p_w, R_w_i, _, _ = common.at(t_img)
        Pw = pixel_to_world(np.array([CX]), np.array([CY]), np.array([2.0]), p_w, R_w_i)
        for dts in (-0.05, -0.02, 0.0, 0.02, 0.05):
            p2, R2, _, _ = common.at(t_img + dts)
            shift = float(np.linalg.norm(world_to_cam(Pw, p2, R2) - world_to_cam(Pw, p_w, R_w_i)))
            rows.append(dict(req=r, img_time_rel_s=t_img - BAG_START_RECORD,
                             pose_dt_s=dts, point_shift_m=shift))
    out['pose_time_check'] = {str(k): stats([x['point_shift_m'] for x in rows if x['pose_dt_s'] == k])
                              for k in (-0.05, -0.02, 0.0, 0.02, 0.05)}
    out['_pose_rows'] = rows
    return out


def chain_check(out_dir, args, mapdata, common):
    """Unit / extrinsic consistency of the depth -> world -> map chain.

    A depth frame is lifted with different metric scales and small shifts of the
    LiDAR->IMU translation, then measured against the B1 plane centres.  This is
    a registration sanity check on one static frame, not a scoring input.
    """
    r = 23.0
    fname = [x[1] for x in LABELLED if x[0] == r][0]
    _d, masks, _s, _w, _h = load_label(args.ann / 'completed' / fname)
    dep_raw = cv2.imread(str(_depth_path(out_dir, args, r)),
                         cv2.IMREAD_UNCHANGED)
    header = _header_for(r, args)
    p_w, R_w_i, _, _ = common.at(header + args.img_offset)
    grad = depth_gradient(dep_raw.astype(np.float64) * DEPTH_SCALE_M)
    m = cv2.erode(masks['static'], np.ones((3, 3), np.uint8))
    ok = (m > 0) & (dep_raw > 0) & (grad < 0.05)
    v, u = np.nonzero(ok)
    z_m = dep_raw[v, u].astype(np.float64) * DEPTH_SCALE_M
    keep = (z_m > 0.3) & (z_m < 12.0)
    u, v, z_m = u[keep][::7], v[keep][::7], z_m[keep][::7]   # thin for speed
    planes = mapdata['planes']
    planes_idx = Nearest(planes)
    rows = []
    for scale in (0.001, 1.0):
        Pw = pixel_to_world(u, v, z_m / DEPTH_SCALE_M * scale, p_w, R_w_i)
        dd = planes_idx.min_dist(Pw)
        rows.append(dict(kind='depth_scale', value=scale, n=int(len(Pw)),
                         median_m=float(np.median(dd)),
                         p95_m=float(np.percentile(dd, 95))))
    direction = EXT_T / np.linalg.norm(EXT_T)
    for delta in (-0.1, -0.05, 0.0, 0.05, 0.1):
        ext = EXT_T + direction * delta
        inv = T_LIDAR_CAMERA[:3, :3].T @ (
            np.stack([(u - CX) / FX * z_m, (v - CY) / FY * z_m, z_m], 1)
            - T_LIDAR_CAMERA[:3, 3]).T
        Pw = (R_w_i @ (inv + ext[:, None])).T + p_w
        dd = planes_idx.min_dist(Pw)
        rows.append(dict(kind='extrinsic_T_shift_along_t', value=float(delta),
                         n=int(len(Pw)), median_m=float(np.median(dd)),
                         p95_m=float(np.percentile(dd, 95))))
    return rows


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def write_csv(path, rows, fields=None):
    if not rows:
        Path(path).write_text('')
        return
    fields = fields or list(rows[0].keys())
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k) for k in fields})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bag', default=BAG_DEFAULT)
    ap.add_argument('--b1', type=Path, default=B1_DEFAULT)
    ap.add_argument('--loc', type=Path, default=LOC_DEFAULT)
    ap.add_argument('--ann', type=Path, default=ANN_DEFAULT)
    ap.add_argument('--out', type=Path, default=OUT_DEFAULT)
    ap.add_argument('--img-offset', type=float, default=IMG_TIME_OFFSET)
    ap.add_argument('--no-extract', action='store_true')
    ap.add_argument('--extract-labeled-depth', action='store_true')
    ap.add_argument('--self-check', action='store_true')
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for sub in ('cache/rgb', 'cache/depth', 'refs', 'tables', 'overlays', 'logs'):
        (args.out / sub).mkdir(parents=True, exist_ok=True)

    src_csv = args.ann / 'source_frames.csv'
    args.source_rows = list(csv.DictReader(open(src_csv)))
    # Header of the frame that the pre-existing cache actually holds: the old
    # extraction wrote every message within 60 ms, so the last (max) candidate
    # is the one on disk.  This is only used for unlabelled background frames.
    args.cache_headers = {}
    ext_csv = args.out / 'tables' / 'extraction.csv'
    if ext_csv.is_file():
        for row in csv.DictReader(open(ext_csv)):
            r = float(row['requested_rel_s'])
            args.cache_headers[r] = max(args.cache_headers.get(r, 0.0),
                                        float(row['header_unix']))
    # Prefer the completed human label if present; templates are never used.
    for r, fname in LABELLED:
        if not (args.ann / 'completed' / fname).is_file():
            raise SystemExit('missing completed label: %s' % (args.ann / 'completed' / fname))

    if args.extract_labeled_depth:
        rows = extract_labeled_depths(args.bag, args.out, args)
        write_csv(args.out / 'tables' / 'labeled_depth_extraction.csv', rows)
        print(json.dumps(rows, indent=1))
        return

    if args.no_extract:
        missing = [r for r, _f in LABELLED if not _depth_path(args.out, args, r).is_file()]
        if missing:
            raise SystemExit('missing exact labeled depth for %s; run '
                             '--extract-labeled-depth first' % missing)

    # 1) extract only what is needed
    if not args.no_extract:
        rows = extract_frames(args.bag, ALL_REQ, args.out, args.img_offset)
        write_csv(args.out / 'tables' / 'extraction.csv', rows)
        # Verify one RGB and one depth per requested second.
        have = defaultdict(set)
        for row in rows:
            have[row['requested_rel_s']].add('depth' if 'depth' in row['topic'] else 'rgb')
        bad = [r for r in ALL_REQ if have[r] != {'rgb', 'depth'}]
        if bad:
            raise SystemExit('incomplete RGB/depth extraction for %s' % bad)

    # 2) reference from human labels + user-confirmed empty background
    ref, ref_ds, frame_rows, meta, pixels, common = build_reference(args.out, args)
    for k, P in ref_ds.items():
        np.save(args.out / 'refs' / ('%s_points.npy' % k), P)
    write_csv(args.out / 'tables' / 'reference_frames.csv', frame_rows)
    # Per-frame centroids (registration sanity).
    cent_rows = []
    for lab in ('person', 'static', 'background'):
        for m in meta.get(lab, []):
            cent_rows.append(dict(label=lab, **m))
    write_csv(args.out / 'tables' / 'reference_meta.csv', cent_rows)

    # 3) maps
    maps = {}
    for arm in ('off', 'on'):
        maps[arm] = load_map(args.b1, arm)
        maps[arm]['arm'] = arm
    # 4) scores at 0.05 / 0.1 / 0.2 m (0.5x / 1x / 2x the 0.1 m voxel edge)
    dists = {arm: arm_distances(maps[arm], ref_ds) for arm in maps}
    views = reference_views(args.out, args, common)
    for arm in maps:
        add_visibility_distances(dists[arm], maps[arm], ref_ds, views, gate=0.5)
    np.savez_compressed(
        args.out / 'tables' / 'distances.npz',
        **{('%s_%s' % (arm, k)): np.asarray(v)
           for arm in dists for k, v in dists[arm].items() if isinstance(v, np.ndarray)})
    taus = (0.05, 0.1, 0.2)
    scored = {arm: {tau: score_arm(maps[arm], dists[arm], tau) for tau in taus}
              for arm in maps}
    scores = {arm: scored[arm][0.1] for arm in maps}
    sens = []
    for arm in ('off', 'on'):
        sens += score_sensitivity(arm, scored[arm])
    write_csv(args.out / 'tables' / 'sensitivity.csv', sens)

    # 4b) per-frame diagnostics: separates a too-large domain from registration
    # error and from map-export/visibility sparsity.
    frame_cov = per_frame_coverage(args.out, maps, common, args)
    write_csv(args.out / 'tables' / 'frame_reference_coverage.csv', frame_cov)
    ghost_rows = ghost_candidates(maps, ref_ds, tau=0.1)
    write_csv(args.out / 'tables' / 'ghost_candidates.csv', ghost_rows)
    ghost_check = make_ghost_overlays(args.out, maps, ref_ds, common, args)
    write_csv(args.out / 'tables' / 'ghost_overlay_check.csv', ghost_check)

    reg = {arm: registration_report(meta, ref_ds, maps[arm], dists[arm], scored[arm], common, args)
           for arm in maps}
    pose_rows = reg['off'].pop('_pose_rows')
    reg['on'].pop('_pose_rows')
    write_csv(args.out / 'tables' / 'pose_time_check.csv', pose_rows)
    chain_rows = chain_check(args.out, args, maps['off'], common)
    chain_rows += chain_check(args.out, args, maps['on'], common)
    write_csv(args.out / 'tables' / 'chain_check.csv', chain_rows)

    # 5) tolerance sweeps: image-time offset, pose-time jitter, depth scale
    sweep_rows = []
    for kind, values, kw in [
        ('img_time_offset_s', [0.0, 0.05, 0.1, 0.15, 0.2], lambda v: dict(time_offset=v)),
        ('pose_time_shift_s', [-0.05, -0.02, 0.02, 0.05], lambda v: dict(pose_shift=v)),
        ('depth_scale', [0.0005, 0.001, 0.002], lambda v: dict(depth_scale=v)),
    ]:
        for val in values:
            ref_v, ds_v, *_ = build_reference(args.out, args, **kw(val))
            for arm in ('off', 'on'):
                dv = arm_distances(maps[arm], ds_v)
                sc = score_arm(maps[arm], dv, 0.1)
                sweep_rows.append(dict(
                    kind=kind, value=val, arm=arm,
                    person_residual_cells=sc['person']['cells']['residual'],
                    person_gross_cells=sc['person']['cells']['gross'],
                    person_residual_planes=sc['person']['planes']['residual'],
                    person_gross_planes=sc['person']['planes']['gross'],
                    static_median_cells=sc['static']['map_to_reference']['cells']['median'],
                    static_median_planes=sc['static']['map_to_reference']['planes']['median'],
                    static_coverage_cells=sc['static']['coverage']['coverage_cells']))
    write_csv(args.out / 'tables' / 'tolerance_sweeps.csv', sweep_rows)

    # 6) overlays
    make_overlays(args.out, maps, ref, ref_ds, common, args)

    summary = dict(
        schema='tmr-b2-map-pilot-v1',
        bag=args.bag,
        inputs=dict(b1=str(args.b1), localization=str(args.loc), annotation=str(args.ann)),
        coordinate=dict(
            p_cam='Rcl @ (R_wi^T @ (p_world - p_wi) - extrinsic_T) + Pcl',
            K=dict(fx=FX, fy=FY, cx=CX, cy=CY, width=640, height=480),
            T_lidar_camera=T_LIDAR_CAMERA.tolist(),
            extrinsic_T_lidar_to_imu=EXT_T.tolist(),
            img_time_offset_s=args.img_offset,
            depth_scale_m=DEPTH_SCALE_M,
            map_frame='camera_init',
            map_snapshot_source_s=29.9335,
            map_cell_size_m=0.1,
            note='B1 exports aggregate 0.1 m cells with counts and plane centres; no per-point support coordinates exist in the export.',
        ),
        reference=dict(n_person=int(len(ref_ds['person'])),
                       n_static=int(len(ref_ds['static'])),
                       n_background=int(len(ref_ds['background'])),
                       person_frames=PERSON_FRAMES,
                       static_frames=STATIC_FRAMES,
                       background_frames=BACKGROUND,
                       raw_person=int(len(ref['person'])),
                       raw_static=int(len(ref['static'])),
                       raw_background=int(len(ref['background']))),
        scores=scores,
        sensitivity=sens,
        tolerance_sweeps=sweep_rows,
        chain_check=chain_rows,
        registration=reg,
        frame_reference_coverage=frame_cov,
        ghost_candidates=ghost_rows,
        ghost_overlay_check=ghost_check,
        frame_rows=frame_rows,
    )
    (args.out / 'scores.json').write_text(json.dumps(summary, indent=1))
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: summary[k] for k in ('reference',)}, indent=1))
    for arm in ('off', 'on'):
        s = scores[arm]
        print(arm, 'person residual cells', s['person']['cells']['residual'],
              '/', s['person']['cells']['gross'], 'planes',
              s['person']['planes']['residual'], '/', s['person']['planes']['gross'],
              'static cov', s['static']['coverage']['coverage_cells'],
              'plane dist p50/p95', s['static']['map_to_reference']['planes']['median'],
              s['static']['map_to_reference']['planes']['p95'])
    print('wrote', args.out)


if __name__ == '__main__':
    main()
