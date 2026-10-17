"""Shared D7 bag/camera helpers for offline projection and snapshot rendering."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CALIB = ROOT / 'config/pinhole_m3dgr.yaml'
FASTLIVO = Path('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml')
BAG = ROOT / 'output/s6_iso/derived_w1.bag'


def quat_R(q):
    x, y, z, w = [float(v) for v in q]
    n = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ])


def load_calib():
    import yaml
    cfg = yaml.safe_load(open(CALIB))
    K = dict(cfg['intrinsics'])
    # D6 training ran at 320x240 with the camera config scaled by 0.5.
    K.update(fx=float(K['fx']) * 0.5, fy=float(K['fy']) * 0.5,
             cx=float(K['cx']) * 0.5, cy=float(K['cy']) * 0.5,
             width=int(K['width']) // 2, height=int(K['height']) // 2)
    T_lc = np.asarray(cfg['T_lidar_camera'], dtype=np.float64)
    ext = yaml.safe_load(open(FASTLIVO))['extrin_calib']
    T_il = np.eye(4)
    T_il[:3, :3] = np.asarray(ext['extrinsic_R'], dtype=np.float64).reshape(3, 3)
    T_il[:3, 3] = np.asarray(ext['extrinsic_T'], dtype=np.float64).reshape(3)
    return K, T_lc, T_il


def read_bag_index(want_rgb=True):
    """Read odom and (optionally) all RGB frames once."""
    import rosbag
    odom = []
    rgb = []
    with rosbag.Bag(str(BAG), 'r') as bag:
        origin = bag.get_start_time()
        for topic, msg, t in bag.read_messages(topics=['/aft_mapped_to_init',
                                                       '/rgb_img']):
            ts = float(t.to_sec())
            if topic == '/aft_mapped_to_init':
                p = msg.pose.pose.position
                q = msg.pose.pose.orientation
                odom.append((float(msg.header.stamp.to_sec()),
                             np.array([p.x, p.y, p.z], dtype=np.float64),
                             np.array([q.x, q.y, q.z, q.w], dtype=np.float64)))
            elif want_rgb:
                rgb.append((ts, msg))
    odom.sort(key=lambda row: row[0])
    rgb.sort(key=lambda row: row[0])
    return dict(origin=origin, odom=odom, rgb=rgb,
                odom_times=np.asarray([row[0] for row in odom]) if odom else np.zeros(0))


def pose_at(index, ts):
    odom = index['odom']
    times = index['odom_times']
    i = int(np.searchsorted(times, ts))
    a = max(0, min(i - 1, len(odom) - 1))
    b = min(len(odom) - 1, max(1, i))
    alpha = 0.0 if times[b] - times[a] < 1e-12 else float(np.clip(
        (ts - times[a]) / (times[b] - times[a]), 0, 1))
    p = (1 - alpha) * odom[a][1] + alpha * odom[b][1]
    q = (1 - alpha) * odom[a][2] + alpha * odom[b][2]
    q = q / max(1e-12, np.linalg.norm(q))
    return quat_R(q), p


def w2c_at(index, K, T_lc, T_il, ts, pose_chain='lidar_legacy'):
    """Match the training/runtime pose chain; D6/D7 used lidar_legacy.

    lidar_legacy: w2c = T_lidar_camera @ inv(T_world_lidar)
    imu_fastlivo: w2c = T_lidar_camera @ inv(T_imu_lidar) @ inv(T_world_imu)
    """
    R, t = pose_at(index, ts)
    Tw = np.eye(4)
    Tw[:3, :3] = R
    Tw[:3, 3] = t
    if pose_chain == 'lidar_legacy':
        return T_lc @ np.linalg.inv(Tw)
    if pose_chain == 'imu_fastlivo':
        return T_lc @ np.linalg.inv(T_il) @ np.linalg.inv(Tw)
    raise ValueError('unknown pose_chain %r' % pose_chain)


def project(points, w2c, K):
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    pc = (w2c[:3, :3] @ pts.T + w2c[:3, 3:4]).T
    z = pc[:, 2]
    uv = np.stack([K['fx'] * pc[:, 0] / np.maximum(z, 1e-9) + K['cx'],
                   K['fy'] * pc[:, 1] / np.maximum(z, 1e-9) + K['cy']], 1)
    valid = (z > 0.1) & np.isfinite(uv).all(axis=1)
    uv[~valid] = -1e6
    return uv, z, valid


def rgb_near(index, ts):
    rows = index['rgb']
    if not rows:
        return None, None
    i = int(np.argmin([abs(row[0] - ts) for row in rows]))
    msg = rows[i][1]
    data = np.frombuffer(msg.data, dtype=np.uint8)
    if msg.encoding == 'bgr8':
        img = data.reshape(msg.height, msg.width, 3)[:, :, ::-1].copy()
    elif msg.encoding == 'rgb8':
        img = data.reshape(msg.height, msg.width, 3).copy()
    else:
        raise ValueError('unsupported RGB encoding %r' % msg.encoding)
    return img, float(rows[i][0])


def load_label_rgb(path):
    from PIL import Image
    return np.asarray(Image.open(path).convert('RGB'))


def make_camera(rgb, w2c, K, name='d7', uid=0):
    import torch
    from scene.cameras import Camera
    from utils.graphics_utils import focal2fov
    R = w2c[:3, :3].T.astype(np.float64)
    T = w2c[:3, 3].astype(np.float64)
    image = torch.from_numpy(np.array(rgb, copy=True)).permute(2, 0, 1).float() / 255.0
    FoVx = focal2fov(K['fx'], K['width'])
    FoVy = focal2fov(K['fy'], K['height'])
    return Camera(0, R, T, FoVx, FoVy, image, None, name, uid)


def load_cached_index(package):
    """Load the small /usr/bin/python3-extracted odom/RGB cache."""
    package = Path(package)
    cache = json.loads((package / 'bag_cache/index.json').read_text())
    data = np.load(cache['odom'])
    odom = [(float(t), np.asarray(p, dtype=np.float64),
             np.asarray(q, dtype=np.float64))
            for t, p, q in zip(data['times'], data['pos'], data['quat'])]
    return dict(origin=float(cache['origin']), odom=odom,
                odom_times=np.asarray(data['times'], dtype=np.float64),
                rgb_cache=cache.get('rgb', {}))
