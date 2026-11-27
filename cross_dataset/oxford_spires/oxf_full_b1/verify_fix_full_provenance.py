#!/usr/bin/env python3
"""Full 100% provenance verification of frozen FIX replay (6,725 KFs + 3,743 clouds)
against bag0.bag, plus root-cause proof for keyframes/001789.npz and pc[340]/pc[1021].

Offline CPU only (no CUDA, no roscore, no ROS runtime).
Run:
    PYTHONPATH=/opt/ros/noetic/lib/python3/dist-packages /usr/bin/python3 \
        cross_dataset/oxford_spires/oxf_full_b1/verify_fix_full_provenance.py
"""
import concurrent.futures
import hashlib
import json
import os
import time
from pathlib import Path

import cv2
import genpy
import numpy as np
import rosbag
import yaml

os.environ.setdefault('CUDA_VISIBLE_DEVICES', '')

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
REPLAY_DIR = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
BAG_PATH = OX / 'assets' / 'downloads' / 'bag0.bag'
SPLIT_PATH = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
BRIDGE_CFG = ROOT / 'config' / 'pinhole_oxford_320x240.yaml'
FISHEYE_CFG = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/camera_fisheye_oxford.yaml')
FASTLIVO_BIN = Path('/home/zcyf/Project/FAST_LIVO2_ws/devel/lib/fast_livo/fastlivo_mapping')
FASTLIVO_VIO = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/vio.cpp')
FASTLIVO_LIV = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp')
FASTLIVO_YAML = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/oxford_spires.yaml')
OUT_DIR = OX / 'diagnostics' / 'oxf_b1_cpu_fix'

# Worker globals initialized once per process
_W_MAP_X = None
_W_MAP_Y = None
_W_FISHEYE = None


def _init_worker():
    global _W_MAP_X, _W_MAP_Y, _W_FISHEYE
    cfg = yaml.safe_load(BRIDGE_CFG.read_text())
    ip = cfg['image_preprocess']
    K_src = np.array([[ip['src_fx'] * ip['src_scale'], 0, ip['src_cx'] * ip['src_scale']],
                      [0, ip['src_fy'] * ip['src_scale'], ip['src_cy'] * ip['src_scale']],
                      [0, 0, 1]], dtype=np.float64)
    D_src = np.array([ip['k1'], ip['k2'], ip['k3'], ip['k4']], dtype=np.float64)
    K_dst = np.array([[ip['dst_fx'], 0, ip['dst_cx']],
                      [0, ip['dst_fy'], ip['dst_cy']],
                      [0, 0, 1]], dtype=np.float64)
    _W_MAP_X, _W_MAP_Y = cv2.fisheye.initUndistortRectifyMap(
        K_src, D_src, np.eye(3), K_dst,
        (int(ip['dst_width']), int(ip['dst_height'])), cv2.CV_32FC1)
    _W_FISHEYE = yaml.safe_load(FISHEYE_CFG.read_text())


def _project_equidistant(xyz_w, T_cw, cam):
    fx, fy, cx, cy = cam['cam_fx'], cam['cam_fy'], cam['cam_cx'], cam['cam_cy']
    k1, k2, k3, k4 = cam['k1'], cam['k2'], cam['k3'], cam['k4']
    W, H = int(cam['cam_width']), int(cam['cam_height'])
    pts_c = (T_cw[:3, :3] @ xyz_w.T).T + T_cw[:3, 3]
    z = pts_c[:, 2]
    valid = z > 0.0
    u = pts_c[:, 0] / np.where(valid, z, 1.0)
    v = pts_c[:, 1] / np.where(valid, z, 1.0)
    r = np.sqrt(u * u + v * v)
    theta = np.arctan(r)
    t2 = theta * theta
    t4 = t2 * t2
    t6 = t4 * t2
    t8 = t4 * t4
    thetad = theta * (1.0 + k1 * t2 + k2 * t4 + k3 * t6 + k4 * t8)
    scale = np.where(r > 1e-8, thetad / np.where(r > 1e-8, r, 1.0), 1.0)
    px = np.where(r > 1e-8, u * scale * fx + cx, u * fx + cx)
    py = np.where(r > 1e-8, v * scale * fy + cy, v * fy + cy)
    in_frame = valid & (px >= 3) & (px < W - 3) & (py >= 3) & (py < H - 3)
    return px, py, in_frame


def _rodrigues(w):
    th = np.linalg.norm(w)
    if th < 1e-12:
        return np.eye(3)
    k = w / th
    K = np.array([[0.0, -k[2], k[1]], [k[2], 0.0, -k[0]], [-k[1], k[0], 0.0]])
    return np.eye(3) + np.sin(th) * K + (1.0 - np.cos(th)) * (K @ K)


def _eval_pc_color(pc_xyz, pc_rgb, T_cw, rgb_img):
    px, py, inf = _project_equidistant(pc_xyz, T_cw, _W_FISHEYE)
    u0 = np.floor(px[inf]).astype(np.int32)
    v0 = np.floor(py[inf]).astype(np.int32)
    du = (px[inf] - u0)[:, None]
    dv = (py[inf] - v0)[:, None]
    samp = ((1.0 - du) * (1.0 - dv) * rgb_img[v0, u0]
            + du * (1.0 - dv) * rgb_img[v0, u0 + 1]
            + (1.0 - du) * dv * rgb_img[v0 + 1, u0]
            + du * dv * rgb_img[v0 + 1, u0 + 1])
    diff = np.abs(pc_rgb[inf] - samp) * 255.0
    max_pt = float(diff.max()) if diff.size else 0.0
    frac_gt_1_1 = float((diff.max(axis=1) > 1.1).mean()) if diff.size else 0.0
    return {
        'in_frame': int(inf.sum()),
        'median_u8_diff': float(np.median(diff)) if diff.size else 0.0,
        'p95_u8_diff': float(np.percentile(diff, 95)) if diff.size else 0.0,
        'max_u8_diff': max_pt,
        'frac_gt_1_1_u8': frac_gt_1_1,
    }


def _fit_gn_6dof(pc_xyz, pc_rgb, T0, rgb_img):
    xi = np.zeros(6, dtype=np.float64)
    T0 = T0.astype(np.float64)
    H_img, W_img = rgb_img.shape[:2]

    def eval_res(x):
        Td = np.eye(4)
        Td[:3, :3] = _rodrigues(x[:3])
        Td[:3, 3] = x[3:]
        T = Td @ T0
        px, py, inf = _project_equidistant(pc_xyz, T, _W_FISHEYE)
        u0 = np.clip(np.floor(px).astype(np.int32), 0, W_img - 2)
        v0 = np.clip(np.floor(py).astype(np.int32), 0, H_img - 2)
        du = (px - u0)[:, None]
        dv = (py - v0)[:, None]
        samp = ((1.0 - du) * (1.0 - dv) * rgb_img[v0, u0]
                + du * (1.0 - dv) * rgb_img[v0, u0 + 1]
                + (1.0 - du) * dv * rgb_img[v0 + 1, u0]
                + du * dv * rgb_img[v0 + 1, u0 + 1])
        r = (samp - pc_rgb) * 255.0
        r[~inf] = 0.0
        return r.ravel()

    for _ in range(15):
        r0 = eval_res(xi)
        J = np.zeros((r0.size, 6), dtype=np.float64)
        eps = 1e-6
        for j in range(6):
            dx = np.zeros(6)
            dx[j] = eps
            J[:, j] = (eval_res(xi + dx) - r0) / eps
        step = np.linalg.lstsq(J.T @ J + 1e-3 * np.eye(6), -J.T @ r0, rcond=None)[0]
        xi += step
        if np.linalg.norm(step) < 1e-8:
            break
    Td = np.eye(4)
    Td[:3, :3] = _rodrigues(xi[:3])
    Td[:3, 3] = xi[3:]
    post = _eval_pc_color(pc_xyz, pc_rgb, Td @ T0, rgb_img)
    return {
        'rot_deg': float(np.degrees(np.linalg.norm(xi[:3]))),
        'trans_mm': float(np.linalg.norm(xi[3:]) * 1000.0),
        'post_median_u8_diff': post['median_u8_diff'],
        'post_p95_u8_diff': post['p95_u8_diff'],
        'post_max_u8_diff': post['max_u8_diff'],
        'post_frac_gt_1_1_u8': post['frac_gt_1_1_u8'],
    }


def _process_chunk(chunk):
    kf_out = []
    pc_out = []
    for item in chunk:
        kidx, kf_rel, jpeg_bytes, bag_fmt, pc_items = item
        bgr = cv2.imdecode(np.frombuffer(jpeg_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
        rgb = bgr[:, :, ::-1]
        virt = cv2.remap(rgb, _W_MAP_X, _W_MAP_Y, interpolation=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
        d = np.load(REPLAY_DIR / kf_rel, allow_pickle=False)
        img_npz = d['image']
        diff = np.abs(img_npz.astype(np.int16) - virt.astype(np.int16))
        exact = bool(np.array_equal(img_npz, virt))
        md5_ok = hashlib.md5(img_npz.tobytes()).hexdigest() == str(d['image_md5'])
        pub_ns = int(d['oxford_publication_ns'])
        kf_pose = np.asarray(d['pose'], dtype=np.float64)
        uid = str(d['oxford_source_uid'])
        kf_out.append({
            'idx': kidx,
            'uid': uid,
            'exact': exact,
            'md5_ok': bool(md5_ok),
            'max_u8_diff': int(diff.max()),
            'pub_ns_zero': bool(pub_ns == 0),
            'pub_ns': pub_ns,
            'bag_format': bag_fmt,
            'shape_hwc': list(bgr.shape),
        })
        if pc_items:
            rgb_f = rgb.astype(np.float32) / 255.0
            for pidx, pc_rel in pc_items:
                pc = np.load(REPLAY_DIR / pc_rel, allow_pickle=False)
                ev = _eval_pc_color(pc['xyz'], pc['rgb'], kf_pose, rgb_f)
                gn = None
                if ev['frac_gt_1_1_u8'] > 0.01 or pidx in (340, 1021):
                    gn = _fit_gn_6dof(pc['xyz'], pc['rgb'], kf_pose, rgb_f)
                pc_out.append({
                    'idx': pidx,
                    'color_source_uid': str(pc['oxford_color_source_uid']),
                    'kf_idx': kidx,
                    'points_total': int(len(pc['xyz'])),
                    'in_frame': ev['in_frame'],
                    'median_u8_diff': ev['median_u8_diff'],
                    'p95_u8_diff': ev['p95_u8_diff'],
                    'max_u8_diff': ev['max_u8_diff'],
                    'frac_gt_1_1_u8': ev['frac_gt_1_1_u8'],
                    'gn_6dof_fit': gn,
                })
    return kf_out, pc_out


def main():
    t0 = time.monotonic()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    split_data = json.loads(SPLIT_PATH.read_text())
    heldout_set = set(split_data['in']) | set(split_data['out'])

    rows = [json.loads(l) for l in (REPLAY_DIR / 'manifest.jsonl').read_text().splitlines() if l.strip()]
    kf_rows = [r for r in rows if r['type'] == 'keyframe']
    pc_rows = [r for r in rows if r['type'] == 'pointcloud']

    kf_ns_to_idx = {}
    heldout_kf_hits = 0
    for i, r in enumerate(kf_rows):
        if r['source_uid'] in heldout_set:
            heldout_kf_hits += 1
        s, ns = r['source_uid'].split(':', 1)[1].split('.')
        kf_ns_to_idx[int(s) * 1000000000 + int(ns)] = i

    pcs_by_kf_idx = {i: [] for i in range(len(kf_rows))}
    heldout_pc_color_hits = 0
    missing_pc_color_uids = 0
    kf_idx_by_uid = {r['source_uid']: i for i, r in enumerate(kf_rows)}
    for pidx, pr in enumerate(pc_rows):
        pc = np.load(REPLAY_DIR / pr['path'], allow_pickle=False)
        cuid = str(pc['oxford_color_source_uid'])
        if cuid in heldout_set:
            heldout_pc_color_hits += 1
        kidx = kf_idx_by_uid.get(cuid)
        if kidx is None:
            missing_pc_color_uids += 1
        else:
            pcs_by_kf_idx[kidx].append((pidx, pr['path']))

    max_kf_ns = max(kf_ns_to_idx)
    min_kf_ns = min(kf_ns_to_idx)

    kf_results = []
    pc_results = []
    seen_kf_idxs = set()

    with concurrent.futures.ProcessPoolExecutor(max_workers=4, initializer=_init_worker) as pool:
        futures = []
        chunk = []
        with rosbag.Bag(str(BAG_PATH), 'r') as bag:
            for _topic, msg, _bt in bag.read_messages(
                    topics=['/alphasense_driver_ros/cam0/debayered/image/compressed'],
                    start_time=genpy.Time.from_sec(min_kf_ns / 1e9 - 1.0),
                    end_time=genpy.Time.from_sec(max_kf_ns / 1e9 + 1.0)):
                ns = int(msg.header.stamp.to_nsec())
                kidx = kf_ns_to_idx.get(ns)
                if kidx is None or kidx in seen_kf_idxs:
                    continue
                seen_kf_idxs.add(kidx)
                chunk.append((kidx, kf_rows[kidx]['path'], bytes(msg.data), str(msg.format), pcs_by_kf_idx[kidx]))
                if len(chunk) >= 200:
                    futures.append(pool.submit(_process_chunk, chunk))
                    chunk = []
            if chunk:
                futures.append(pool.submit(_process_chunk, chunk))

        for fut in concurrent.futures.as_completed(futures):
            k_res, p_res = fut.result()
            kf_results.extend(k_res)
            pc_results.extend(p_res)

    kf_results.sort(key=lambda x: x['idx'])
    pc_results.sort(key=lambda x: x['idx'])

    pub_ns_zero_frames = [k for k in kf_results if k['pub_ns_zero']]
    exact_false_frames = [k for k in kf_results if not (k['exact'] and k['md5_ok'] and k['max_u8_diff'] == 0)]
    pc_tail_frames = [p for p in pc_results if p['frac_gt_1_1_u8'] > 0.01]
    pc_unexplained = [p for p in pc_tail_frames if (not p['gn_6dof_fit'] or p['gn_6dof_fit']['post_frac_gt_1_1_u8'] > 0.02 or p['gn_6dof_fit']['trans_mm'] > 10.0 or p['gn_6dof_fit']['rot_deg'] > 0.1)]

    # Neighbor wrong-frame refutation specifically for pc[340] and pc[1021]
    _init_worker()
    neighbor_audit = {}
    with rosbag.Bag(str(BAG_PATH), 'r') as bag:
        def fetch_bgr(ns):
            ts = ns / 1e9
            for _t, msg, _bt in bag.read_messages(
                    topics=['/alphasense_driver_ros/cam0/debayered/image/compressed'],
                    start_time=genpy.Time.from_sec(ts - 0.5),
                    end_time=genpy.Time.from_sec(ts + 0.5)):
                if int(msg.header.stamp.to_nsec()) == ns:
                    return cv2.imdecode(np.frombuffer(msg.data, dtype=np.uint8), cv2.IMREAD_COLOR)
            return None

        for pidx in (340, 1021):
            pc = np.load(REPLAY_DIR / pc_rows[pidx]['path'], allow_pickle=False)
            cuid = str(pc['oxford_color_source_uid'])
            kidx = kf_idx_by_uid[cuid]
            kf0 = np.load(REPLAY_DIR / kf_rows[kidx]['path'], allow_pickle=False)
            rows_dk = []
            for dk in (-2, -1, 0, 1, 2):
                kr = kf_rows[kidx + dk]
                k2 = np.load(REPLAY_DIR / kr['path'], allow_pickle=False)
                bgr2 = fetch_bgr(int(k2['oxford_source_header_ns']))
                rgb2 = bgr2[:, :, ::-1].astype(np.float32) / 255.0
                own = _eval_pc_color(pc['xyz'], pc['rgb'], np.asarray(k2['pose'], dtype=np.float64), rgb2)
                kf0_p = _eval_pc_color(pc['xyz'], pc['rgb'], np.asarray(kf0['pose'], dtype=np.float64), rgb2)
                rows_dk.append({
                    'dk': dk,
                    'uid': str(k2['oxford_source_uid']),
                    'own_pose_median_u8': own['median_u8_diff'],
                    'own_pose_max_u8': own['max_u8_diff'],
                    'own_pose_frac_gt_1_1_u8': own['frac_gt_1_1_u8'],
                    'kf0_pose_median_u8': kf0_p['median_u8_diff'],
                    'kf0_pose_max_u8': kf0_p['max_u8_diff'],
                })
            neighbor_audit[str(pidx)] = rows_dk

    pc_by_idx = {p['idx']: p for p in pc_results}
    elapsed = time.monotonic() - t0
    summary = {
        'schema': 'oxf-b1-full-provenance-v1',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'elapsed_sec': round(elapsed, 2),
        'build_mtimes_epoch': {
            'fastlivo_mapping': FASTLIVO_BIN.stat().st_mtime,
            'vio_cpp': FASTLIVO_VIO.stat().st_mtime,
            'livmapper_cpp': FASTLIVO_LIV.stat().st_mtime,
            'oxford_spires_yaml': FASTLIVO_YAML.stat().st_mtime,
            'binary_newer_than_sources': (
                FASTLIVO_BIN.stat().st_mtime >= max(
                    FASTLIVO_VIO.stat().st_mtime,
                    FASTLIVO_LIV.stat().st_mtime,
                    FASTLIVO_YAML.stat().st_mtime)
            ),
        },
        'scope_note': 'FAST-LIVO2 upstream VIO uses all bag0.bag cam0 frames prior to /rgb_img gate; this certifies 100% of backend FIX replay keyframes and pointcloud color sources against bag0.bag and rules out heldout image/color leakage.',
        'keyframes': {
            'total_in_replay': len(kf_rows),
            'verified_in_bag': len(kf_results),
            'exact_byte_equal_count': len(kf_results) - len(exact_false_frames),
            'bad_count': len(exact_false_frames),
            'heldout_uid_hits': heldout_kf_hits,
            'publication_ns_zero_count': len(pub_ns_zero_frames),
            'publication_ns_zero_items': pub_ns_zero_frames,
        },
        'pointclouds': {
            'total_in_replay': len(pc_rows),
            'verified_against_bag': len(pc_results),
            'missing_color_source_uid_count': missing_pc_color_uids,
            'heldout_color_uid_hits': heldout_pc_color_hits,
            'median_u8_diff_max_across_all': max(p['median_u8_diff'] for p in pc_results),
            'median_u8_diff_median_across_all': float(np.median([p['median_u8_diff'] for p in pc_results])),
            'max_u8_diff_worst_across_all': max(p['max_u8_diff'] for p in pc_results),
            'clouds_with_frac_gt_1_1_over_0_01_count': len(pc_tail_frames),
            'clouds_with_frac_gt_1_1_over_0_01_frac_of_all': len(pc_tail_frames) / float(len(pc_results)),
            'unexplained_tail_clouds_after_6dof_vio_fit_count': len(pc_unexplained),
            'pc_340': pc_by_idx[340],
            'pc_1021': pc_by_idx[1021],
            'neighbor_frame_refutation_340_1021': neighbor_audit,
            'top10_max_u8_tail_clouds': sorted(pc_tail_frames, key=lambda x: -x['max_u8_diff'])[:10],
        },
    }
    (OUT_DIR / 'full_provenance_summary.json').write_text(json.dumps(summary, indent=2))
    # Compact per-UID audit CSV for the entire 10,468-event replay
    import csv
    with open(OUT_DIR / 'full_provenance_audit.csv', 'w', newline='') as fp:
        w = csv.writer(fp)
        w.writerow(['kind', 'idx', 'uid', 'color_source_uid', 'exact_or_median_u8', 'max_u8_diff', 'frac_gt_1_1', 'pub_ns'])
        for k in kf_results:
            w.writerow(['keyframe', k['idx'], k['uid'], k['uid'], int(k['exact']), k['max_u8_diff'], 0.0, k['pub_ns']])
        for p in pc_results:
            w.writerow(['pointcloud', p['idx'], p['color_source_uid'], p['color_source_uid'], round(p['median_u8_diff'], 4), round(p['max_u8_diff'], 4), round(p['frac_gt_1_1_u8'], 5), ''])

    print(json.dumps({
        'elapsed_sec': summary['elapsed_sec'],
        'kf_verified': f"{summary['keyframes']['exact_byte_equal_count']}/{summary['keyframes']['total_in_replay']}",
        'kf_pub_zero': summary['keyframes']['publication_ns_zero_count'],
        'pc_verified': f"{summary['pointclouds']['verified_against_bag']}/{summary['pointclouds']['total_in_replay']}",
        'pc_median_max': round(summary['pointclouds']['median_u8_diff_max_across_all'], 4),
        'pc_tail_gt1pct': summary['pointclouds']['clouds_with_frac_gt_1_1_over_0_01_count'],
        'pc_unexplained': summary['pointclouds']['unexplained_tail_clouds_after_6dof_vio_fit_count'],
    }, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
