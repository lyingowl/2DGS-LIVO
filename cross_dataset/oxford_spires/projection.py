"""Camera models and the frozen virtual-camera mapping for CROSS-D1.

Source camera: Alphasense cam0, OPENCV_FISHEYE (equidistant + even radial
polynomial), 1440x1080, K/D from the official ``configs/sensor.yaml``.

Official NVS image: de-warped PINHOLE, 1000x534, per-camera K from
``transforms_train*.json``.

Virtual camera (frozen): 320x240 pinhole, fx=fy=160, cx=159.5, cy=119.5,
same optical axis as the source/official cam0.  The virtual image is a
central crop because the official/source FOV is wider.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SENSOR = ROOT / "output" / "cross_dataset" / "oxford_spires" / "assets" / "downloads" / "sensor.yaml"

# Frozen virtual intrinsics (pixel-centre convention: centre of pixel 159/119 is 159.5/119.5).
VIRT_W, VIRT_H = 320, 240
VIRT_FX = VIRT_FY = 160.0
VIRT_CX, VIRT_CY = 159.5, 119.5
VIRT_K = np.array([[VIRT_FX, 0.0, VIRT_CX], [0.0, VIRT_FY, VIRT_CY], [0.0, 0.0, 1.0]])


@dataclass(frozen=True)
class Fisheye:
    fx: float
    fy: float
    cx: float
    cy: float
    k1: float
    k2: float
    k3: float
    k4: float
    width: int
    height: int

    def project(self, p: np.ndarray) -> np.ndarray:
        """Camera-frame points (...,3) -> pixels (...,2)."""
        p = np.asarray(p, dtype=np.float64)
        x, y, z = p[..., 0], p[..., 1], p[..., 2]
        r = np.hypot(x, y)
        theta = np.arctan2(r, z)
        t2 = theta * theta
        poly = 1.0 + t2 * (self.k1 + t2 * (self.k2 + t2 * (self.k3 + t2 * self.k4)))
        rd = theta * poly
        scale = np.where(r > 1e-12, rd / np.maximum(r, 1e-12), 1.0)
        u = self.fx * scale * x + self.cx
        v = self.fy * scale * y + self.cy
        return np.stack([u, v], axis=-1)

    def unproject(self, uv: np.ndarray) -> np.ndarray:
        """Pixels (...,2) -> unit camera-frame rays (...,3) with z>0."""
        uv = np.asarray(uv, dtype=np.float64)
        a = (uv[..., 0] - self.cx) / self.fx
        b = (uv[..., 1] - self.cy) / self.fy
        rd = np.hypot(a, b)
        theta = _invert_theta(rd, self.k1, self.k2, self.k3, self.k4)
        s = np.sin(theta)
        rz = np.cos(theta)
        scale = np.where(rd > 1e-12, s / np.maximum(rd, 1e-12), 1.0)
        return np.stack([scale * a, scale * b, rz], axis=-1)


def _invert_theta(rd, k1, k2, k3, k4, iters=30):
    rd = np.asarray(rd, dtype=np.float64)
    theta = np.minimum(rd, np.pi / 2)  # good initial guess for small distortion
    for _ in range(iters):
        t2 = theta * theta
        f = theta * (1.0 + t2 * (k1 + t2 * (k2 + t2 * (k3 + t2 * k4)))) - rd
        df = 1.0 + t2 * (3 * k1 + t2 * (5 * k2 + t2 * (7 * k3 + t2 * 9 * k4)))
        step = f / np.maximum(df, 1e-9)
        theta = theta - step
        theta = np.clip(theta, 0.0, np.pi / 2 - 1e-9)
        if np.max(np.abs(step)) < 1e-14:
            break
    return theta


def load_sensor_cam0(path: Path = SENSOR) -> dict:
    """Minimal parser for the official sensor.yaml cam_front block."""
    import yaml

    d = yaml.safe_load(path.read_text())
    cam = d["sensor"]["cameras"][0]
    intr = cam["intrinsics"]
    extra = cam["extra_params"]
    return {
        "topic": cam["topic"],
        "fx": float(intr[0]), "fy": float(intr[1]), "cx": float(intr[2]), "cy": float(intr[3]),
        "k1": float(extra[0]), "k2": float(extra[1]), "k3": float(extra[2]), "k4": float(extra[3]),
        "width": int(cam["image_width"]), "height": int(cam["image_height"]),
        "T_cam_lidar_t_xyz_q_xyzw": cam["T_cam_lidar_t_xyz_q_xyzw"],
        "T_cam_imu_t_xyz_q_xyzw": cam["T_cam_imu_t_xyz_q_xyzw"],
    }


def fisheye_from_sensor(path: Path = SENSOR) -> Fisheye:
    c = load_sensor_cam0(path)
    return Fisheye(c["fx"], c["fy"], c["cx"], c["cy"], c["k1"], c["k2"], c["k3"], c["k4"], c["width"], c["height"])


def virtual_pixels():
    """Pixel-centre coordinates of the virtual 320x240 grid, shape (H*W,2)."""
    us = np.arange(VIRT_W, dtype=np.float64) + 0.5
    vs = np.arange(VIRT_H, dtype=np.float64) + 0.5
    uu, vv = np.meshgrid(us, vs)
    return np.stack([uu.ravel(), vv.ravel()], axis=-1)


def virtual_rays():
    pix = virtual_pixels()
    x = (pix[:, 0] - VIRT_CX) / VIRT_FX
    y = (pix[:, 1] - VIRT_CY) / VIRT_FY
    return np.stack([x, y, np.ones_like(x)], axis=-1)


def virtual_to_pinhole(K: dict | np.ndarray):
    """Map every virtual pixel to the official pinhole image pixel.

    *K* is a dict with fl_x/fl_y/cx/cy (official metadata) or a 3x3 matrix.
    Returns (pix_uv (N,2), valid (N,)).  Valid means the mapped coordinate is
    inside the target image's pixel-centre domain.
    """
    if isinstance(K, dict):
        fx, fy, cx, cy = K["fl_x"], K["fl_y"], K["cx"], K["cy"]
        w, h = K["w"], K["h"]
    else:
        fx, fy = K[0, 0], K[1, 1]
        cx, cy = K[0, 2], K[1, 2]
        w = h = None
    rays = virtual_rays()
    x = fx * rays[:, 0] + cx
    y = fy * rays[:, 1] + cy
    uv = np.stack([x, y], axis=-1)
    valid = np.ones(len(uv), dtype=bool)
    if w is not None:
        valid &= (x >= 0) & (x <= w - 1) & (y >= 0) & (y <= h - 1)
    return uv, valid


def virtual_to_fisheye(fisheye: Fisheye):
    uv = fisheye.project(virtual_rays())
    x, y = uv[:, 0], uv[:, 1]
    valid = (x >= 0) & (x <= fisheye.width - 1) & (y >= 0) & (y <= fisheye.height - 1)
    # reject rays beyond the calibrated 160 deg field (80 deg half-angle)
    theta = np.arctan2(np.hypot(virtual_rays()[:, 0], virtual_rays()[:, 1]), 1.0)
    valid &= theta < np.deg2rad(79.0)
    return uv, valid


def sample_bilinear(img: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Bilinear sample an HxWxC image at (N,2) pixel-centre coordinates."""
    h, w = img.shape[:2]
    x = np.clip(uv[:, 0], 0, w - 1)
    y = np.clip(uv[:, 1], 0, h - 1)
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    wx = (x - x0)[:, None]
    wy = (y - y0)[:, None]
    if img.ndim == 2:
        img = img[..., None]
    a = img[y0, x0].astype(np.float64)
    b = img[y0, x1].astype(np.float64)
    c = img[y1, x0].astype(np.float64)
    d = img[y1, x1].astype(np.float64)
    out = (a * (1 - wx) + b * wx) * (1 - wy) + (c * (1 - wx) + d * wx) * wy
    return out


def resample_to_virtual(img: np.ndarray, mode: str, fisheye: Fisheye | None = None, K: dict | None = None):
    """Resample a source image to the virtual 320x240 grid.

    mode="fisheye" uses the equidistant model; mode="pinhole" uses official K.
    Returns (H,W,C) float image and (H,W) boolean validity mask.
    """
    if mode == "fisheye":
        assert fisheye is not None
        uv, valid = virtual_to_fisheye(fisheye)
    elif mode == "pinhole":
        assert K is not None
        uv, valid = virtual_to_pinhole(K)
    else:
        raise ValueError(mode)
    out = sample_bilinear(img, uv)
    if out.shape[1] == 1 and img.ndim == 2:
        out = out[..., 0]
    return out.reshape(VIRT_H, VIRT_W, -1), valid.reshape(VIRT_H, VIRT_W)


def gl_to_cv(T: np.ndarray) -> np.ndarray:
    """Convert a nerfstudio/OpenGL camera-to-world matrix to OpenCV camera frame."""
    F = np.diag([1.0, -1.0, -1.0, 1.0])
    return np.asarray(T, dtype=np.float64) @ F


def quat_xyzw_to_R(q) -> np.ndarray:
    x, y, z, w = np.asarray(q, dtype=np.float64)
    n = np.linalg.norm([x, y, z, w])
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * z * w, 2 * x * z + 2 * y * w],
        [2 * x * y + 2 * z * w, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * x * w],
        [2 * x * z - 2 * y * w, 2 * y * z + 2 * x * w, 1 - 2 * x * x - 2 * y * y],
    ])
