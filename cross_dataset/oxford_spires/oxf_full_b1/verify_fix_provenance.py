#!/usr/bin/env python3
"""Verify physical image & pointcloud color provenance of FIX replay against bag0.bag.

Offline file reading only (rosbag.Bag + cv2 + numpy; no roscore, no ROS runtime, no CUDA).
Run:
    PYTHONPATH=/opt/ros/noetic/lib/python3/dist-packages /usr/bin/python3 \
        cross_dataset/oxford_spires/oxf_full_b1/verify_fix_provenance.py
"""
import hashlib
import json
import time
from pathlib import Path

import cv2
import genpy
import numpy as np
import rosbag
import yaml

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
REPLAY_DIR = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
BAG_PATH = OX / 'assets' / 'downloads' / 'bag0.bag'
BRIDGE_CFG = ROOT / 'config' / 'pinhole_oxford_320x240.yaml'
FISHEYE_CFG = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/camera_fisheye_oxford.yaml')
FASTLIVO_BIN = Path('/home/zcyf/Project/FAST_LIVO2_ws/devel/lib/fast_livo/fastlivo_mapping')
FASTLIVO_VIO = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/vio.cpp')
FASTLIVO_LIV = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp')
FASTLIVO_YAML = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/oxford_spires.yaml')
OUT_JSON = OX / 'diagnostics' / 'oxf_full_b1' / 'fix_provenance_summary.json'


def project_equidistant(xyz_w, T_cw, cam):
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


def main():
    cfg = yaml.safe_load(BRIDGE_CFG.read_text())
    ip = cfg['image_preprocess']
    K_src = np.array([[ip['src_fx'] * ip['src_scale'], 0, ip['src_cx'] * ip['src_scale']],
                      [0, ip['src_fy'] * ip['src_scale'], ip['src_cy'] * ip['src_scale']],
                      [0, 0, 1]], dtype=np.float64)
    D_src = np.array([ip['k1'], ip['k2'], ip['k3'], ip['k4']], dtype=np.float64)
    K_dst = np.array([[ip['dst_fx'], 0, ip['dst_cx']],
                      [0, ip['dst_fy'], ip['dst_cy']],
                      [0, 0, 1]], dtype=np.float64)
    map_x, map_y = cv2.fisheye.initUndistortRectifyMap(
        K_src, D_src, np.eye(3), K_dst,
        (int(ip['dst_width']), int(ip['dst_height'])), cv2.CV_32FC1)
    fisheye_cfg = yaml.safe_load(FISHEYE_CFG.read_text())

    rows = [json.loads(l) for l in (REPLAY_DIR / 'manifest.jsonl').read_text().splitlines() if l.strip()]
    kf_rows = [r for r in rows if r['type'] == 'keyframe']
    pc_rows = [r for r in rows if r['type'] == 'pointcloud']
    kf_by_uid = {r['source_uid']: r for r in kf_rows}

    # Stratified 24 keyframe sample + 12 pointcloud sample across 0..361s
    kf_idxs = sorted(set([0, 1, 2, len(kf_rows) - 2, len(kf_rows) - 1]
                         + [int(round(i * (len(kf_rows) - 1) / 23.0)) for i in range(24)]))
    pc_idxs = sorted(set([0, 1, len(pc_rows) - 2, len(pc_rows) - 1]
                         + [int(round(i * (len(pc_rows) - 1) / 11.0)) for i in range(12)]))

    kf_checks = []
    pc_checks = []
    with rosbag.Bag(str(BAG_PATH), 'r') as bag:
        def fetch_cam0_raw(ns):
            t_sec = ns / 1e9
            for _topic, msg, _t in bag.read_messages(
                    topics=['/alphasense_driver_ros/cam0/debayered/image/compressed'],
                    start_time=genpy.Time.from_sec(t_sec - 0.5),
                    end_time=genpy.Time.from_sec(t_sec + 1.5)):
                if int(msg.header.stamp.to_nsec()) == ns:
                    arr = np.frombuffer(msg.data, dtype=np.uint8)
                    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    return bgr, str(msg.format)
            return None, None

        for i in kf_idxs:
            r = kf_rows[i]
            d = np.load(REPLAY_DIR / r['path'], allow_pickle=False)
            ns = int(d['oxford_source_header_ns'])
            img_npz = d['image']
            md5_ok = hashlib.md5(img_npz.tobytes()).hexdigest() == str(d['image_md5'])
            bgr, fmt = fetch_cam0_raw(ns)
            if bgr is None:
                kf_checks.append({'idx': i, 'uid': str(d['oxford_source_uid']), 'found_in_bag': False})
                continue
            rgb = bgr[:, :, ::-1].copy()
            virt = cv2.remap(rgb, map_x, map_y, interpolation=cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
            diff = np.abs(img_npz.astype(np.int16) - virt.astype(np.int16))
            kf_checks.append({
                'idx': i,
                'uid': str(d['oxford_source_uid']),
                'found_in_bag': True,
                'bag_format': fmt,
                'raw_shape': list(bgr.shape),
                'md5_ok': bool(md5_ok),
                'max_uint8_diff': int(diff.max()),
                'mean_uint8_diff': float(diff.mean()),
                'exact_byte_equal': bool(np.array_equal(img_npz, virt)),
            })

        for i in pc_idxs:
            pr = pc_rows[i]
            pc = np.load(REPLAY_DIR / pr['path'], allow_pickle=False)
            cuid = str(pc['oxford_color_source_uid'])
            kr = kf_by_uid[cuid]
            kf = np.load(REPLAY_DIR / kr['path'], allow_pickle=False)
            ns = int(kf['oxford_source_header_ns'])
            bgr, _ = fetch_cam0_raw(ns)
            rgb_img = bgr[:, :, ::-1].astype(np.float32) / 255.0
            px, py, in_frame = project_equidistant(pc['xyz'], kf['pose'], fisheye_cfg)
            u0 = np.floor(px[in_frame]).astype(np.int32)
            v0 = np.floor(py[in_frame]).astype(np.int32)
            du = (px[in_frame] - u0)[:, None]
            dv = (py[in_frame] - v0)[:, None]
            samp = ((1 - du) * (1 - dv) * rgb_img[v0, u0]
                    + du * (1 - dv) * rgb_img[v0, u0 + 1]
                    + (1 - du) * dv * rgb_img[v0 + 1, u0]
                    + du * dv * rgb_img[v0 + 1, u0 + 1])
            diff = np.abs(pc['rgb'][in_frame] - samp) * 255.0
            max_pt = float(diff.max()) if diff.size else 0.0
            frac_gt1_1 = float((diff.max(axis=1) > 1.1).mean()) if diff.size else 0.0
            pc_checks.append({
                'idx': i,
                'color_source_uid': cuid,
                'points_total': int(len(pc['xyz'])),
                'in_frame': int(in_frame.sum()),
                'median_u8_diff': float(np.median(diff)),
                'p95_u8_diff': float(np.percentile(diff, 95)),
                'max_u8_diff': max_pt,
                'frac_pts_gt_1_1_u8': frac_gt1_1,
            })

    summary = {
        'schema': 'oxf-full-b1-fix-provenance-v1',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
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
        'sampled_keyframes': len(kf_checks),
        'all_sampled_keyframes_exact': all(c.get('exact_byte_equal') and c.get('md5_ok') for c in kf_checks),
        'kf_checks': kf_checks,
        'sampled_pointclouds': len(pc_checks),
        'all_sampled_clouds_median_le_1u8': all(c['median_u8_diff'] <= 1.0 for c in pc_checks),
        'pc_checks': pc_checks,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    print(json.dumps({
        'binary_newer_than_sources': summary['build_mtimes_epoch']['binary_newer_than_sources'],
        'sampled_keyframes': summary['sampled_keyframes'],
        'all_sampled_keyframes_exact': summary['all_sampled_keyframes_exact'],
        'sampled_pointclouds': summary['sampled_pointclouds'],
        'all_sampled_clouds_median_le_1u8': summary['all_sampled_clouds_median_le_1u8'],
        'pc_medians': [round(c['median_u8_diff'], 3) for c in pc_checks],
        'pc_p95s': [round(c['p95_u8_diff'], 3) for c in pc_checks],
    }, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
