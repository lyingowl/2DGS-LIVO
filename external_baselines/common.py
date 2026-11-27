"""Shared, dependency-light helpers for the EXT-G1 3DGS adapter.

Only numpy is required here so the same code runs in the 2DGS ``gs_env`` and
in the isolated official-3DGS virtual environment.  No hashes are computed:
the contract forbids new source/config/image hashes.  Existing manifest
identities (``image_md5``) are reused verbatim.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OFF_Q1 = ROOT / 'output' / 'stage_sota' / 'off_q1'
INPUTS = OFF_Q1 / 'inputs'
EXT_ROOT = ROOT / 'output' / 'stage_sota' / 'ext_g1'
SOURCE_ROOT = EXT_ROOT / 'source'
OFFICIAL_REPO = SOURCE_ROOT / 'gaussian-splatting'
DATASET_ROOT = EXT_ROOT / 'dataset' / 'colmap'
CONFIG_ROOT = EXT_ROOT / 'config'
PATCH_ROOT = EXT_ROOT / 'patches'
PROBE_ROOT = EXT_ROOT / 'probe'
RUN_ROOT = EXT_ROOT / 'run'
EVAL_ROOT = EXT_ROOT / 'eval'
LOG_ROOT = EXT_ROOT / 'logs'

# Frozen OFF-Q1 calibration, scaled to the 320x240 output.
K = {
    'fx': 303.89886474609,
    'fy': 303.917633066405,
    'cx': 164.39886474609,
    'cy': 122.76660919189,
    'width': 320,
    'height': 240,
}

PERSON16 = (1, 3, 8, 9, 10, 14, 15, 16, 21, 22, 23, 28, 29, 33, 34, 35)

# ---------------------------------------------------------------------------
# IO helpers
# ---------------------------------------------------------------------------


def load_json(path):
    with open(path, 'r') as stream:
        return json.load(stream)


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    tmp.replace(path)


def train_manifest():
    return load_json(INPUTS / 'train_manifest.json')['entries']


def fixed40_manifest():
    return load_json(INPUTS / 'fixed40_manifest.json')['entries']


def fit40_manifest():
    return load_json(INPUTS / 'fit40_manifest.json')['entries']


def excluded_identities():
    return load_json(INPUTS / 'excluded_identities.json')


def entry_image_path(entry):
    """Resolve a manifest image path; train paths are relative to OFF-Q1 root."""
    path = Path(entry['image_path'])
    if not path.is_absolute():
        path = OFF_Q1 / path
    return path


def intrinsics_of(entry):
    return {
        'fx': float(entry['fx']),
        'fy': float(entry['fy']),
        'cx': float(entry['cx']),
        'cy': float(entry['cy']),
        'width': int(entry['width']),
        'height': int(entry['height']),
    }


# ---------------------------------------------------------------------------
# COLMAP quaternion / pose roundtrip (verbatim COLMAP conventions)
# ---------------------------------------------------------------------------


def qvec2rotmat(qvec):
    return np.array([
        [1 - 2 * qvec[2] ** 2 - 2 * qvec[3] ** 2,
         2 * qvec[1] * qvec[2] - 2 * qvec[0] * qvec[3],
         2 * qvec[3] * qvec[1] + 2 * qvec[0] * qvec[2]],
        [2 * qvec[1] * qvec[2] + 2 * qvec[0] * qvec[3],
         1 - 2 * qvec[1] ** 2 - 2 * qvec[3] ** 2,
         2 * qvec[2] * qvec[3] - 2 * qvec[0] * qvec[1]],
        [2 * qvec[3] * qvec[1] - 2 * qvec[0] * qvec[2],
         2 * qvec[2] * qvec[3] + 2 * qvec[0] * qvec[1],
         1 - 2 * qvec[1] ** 2 - 2 * qvec[2] ** 2],
    ])


def rotmat2qvec(R):
    Rxx, Ryx, Rzx, Rxy, Ryy, Rzy, Rxz, Ryz, Rzz = np.asarray(R).flat
    K = np.array([
        [Rxx - Ryy - Rzz, 0, 0, 0],
        [Ryx + Rxy, Ryy - Rxx - Rzz, 0, 0],
        [Rzx + Rxz, Rzy + Ryz, Rzz - Rxx - Ryy, 0],
        [Ryz - Rzy, Rzx - Rxz, Rxy - Ryx, Rxx + Ryy + Rzz]]) / 3.0
    eigvals, eigvecs = np.linalg.eigh(K)
    qvec = eigvecs[[3, 0, 1, 2], np.argmax(eigvals)]
    if qvec[0] < 0:
        qvec *= -1
    return qvec


def w2c_to_qvec_tvec(w2c):
    w2c = np.asarray(w2c, dtype=np.float64)
    return rotmat2qvec(w2c[:3, :3]), w2c[:3, 3].copy()


def camera_center_from_w2c(w2c):
    w2c = np.asarray(w2c, dtype=np.float64)
    R = w2c[:3, :3]
    t = w2c[:3, 3]
    return -R.T @ t


# ---------------------------------------------------------------------------
# Pinhole projection helpers (same convention as the project rasterizer)
# ---------------------------------------------------------------------------


def focal2fov(focal, pixels):
    return 2.0 * math.atan(pixels / (2.0 * focal))


def projection_matrix_np(znear, zfar, intrinsics):
    """CPU copy of the project's full-K projection matrix.

    The CUDA kernel uses ``ndc2Pix(v, S) = ((v + 1) * S - 1) / 2`` with pixel
    centres at integers.  For ``u = fx * X / Z + cx`` this requires
    ``P[0, 0] = 2 fx / W`` and ``P[0, 2] = (2 cx + 1 - W) / W``.
    """
    fx = float(intrinsics['fx'])
    fy = float(intrinsics['fy'])
    cx = float(intrinsics['cx'])
    cy = float(intrinsics['cy'])
    width = float(intrinsics['width'])
    height = float(intrinsics['height'])
    P = np.zeros((4, 4), dtype=np.float64)
    P[0, 0] = 2.0 * fx / width
    P[1, 1] = 2.0 * fy / height
    P[0, 2] = (2.0 * cx + 1.0 - width) / width
    P[1, 2] = (2.0 * cy + 1.0 - height) / height
    P[3, 2] = 1.0
    P[2, 2] = zfar / (zfar - znear)
    P[2, 3] = -(zfar * znear) / (zfar - znear)
    return P


def project_camera_point(P, xyz, width, height):
    """Project camera-frame points with a 4x4 matrix and the CUDA pixel rule."""
    xyz = np.asarray(xyz, dtype=np.float64)
    hom = np.concatenate([xyz, np.ones((xyz.shape[0], 1))], axis=1)
    proj = hom @ P.T
    w = proj[:, 3]
    ndc = proj[:, :3] / w[:, None]
    u = ((ndc[:, 0] + 1.0) * width - 1.0) * 0.5
    v = ((ndc[:, 1] + 1.0) * height - 1.0) * 0.5
    return np.stack([u, v], axis=1), ndc[:, 2]


def analytic_pixel(intrinsics, xyz):
    xyz = np.asarray(xyz, dtype=np.float64)
    u = intrinsics['fx'] * xyz[:, 0] / xyz[:, 2] + intrinsics['cx']
    v = intrinsics['fy'] * xyz[:, 1] / xyz[:, 2] + intrinsics['cy']
    return np.stack([u, v], axis=1)
