#!/usr/bin/env python3
"""CPU mirror of the frozen 2DGS diff-surfel-rasterization forward pass.

Compiles ``cpu_surfel_rasterizer.cpp`` once on demand using the system g++
compiler (no CUDA, no ROS, no pip installs, no edits to core repo files).
"""
import ctypes
import math
import os
import subprocess
import sys

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
CPP_PATH = os.path.join(HERE, 'cpu_surfel_rasterizer.cpp')
SO_PATH = os.path.join(HERE, 'cpu_surfel_rasterizer.so')

_LIB = None


def _ensure_lib():
    global _LIB
    if _LIB is not None:
        return _LIB
    need_build = (not os.path.exists(SO_PATH)
                  or os.path.getmtime(CPP_PATH) > os.path.getmtime(SO_PATH))
    if need_build:
        cmd = [
            'g++', '-O3', '-std=c++17', '-fopenmp', '-shared', '-fPIC',
            CPP_PATH, '-o', SO_PATH,
        ]
        subprocess.run(cmd, check=True)
    lib = ctypes.CDLL(SO_PATH)
    f32p = np.ctypeslib.ndpointer(dtype=np.float32, flags='C_CONTIGUOUS')
    i32p = np.ctypeslib.ndpointer(dtype=np.int32, flags='C_CONTIGUOUS')
    lib.render_2dgs_cpu.argtypes = [
        ctypes.c_int,     # P
        ctypes.c_int,     # sh_degree
        ctypes.c_int,     # max_coeffs
        ctypes.c_int,     # W
        ctypes.c_int,     # H
        f32p,             # means3D
        f32p,             # scales
        ctypes.c_float,   # scale_modifier
        f32p,             # rotations
        f32p,             # opacities
        ctypes.c_void_p,  # shs (or NULL)
        ctypes.c_void_p,  # colors_precomp (or NULL)
        f32p,             # viewmatrix
        f32p,             # projmatrix
        f32p,             # campos
        f32p,             # bg_color
        f32p,             # out_rgb (3, H, W)
        f32p,             # out_alpha (H, W)
        i32p,             # out_n_eff (H, W)
        i32p,             # out_n_tile (H, W)
    ]
    lib.render_2dgs_cpu.restype = ctypes.c_int
    _LIB = lib
    return lib


def build_camera_matrices(w2c, width, height, fx, fy, cx, cy,
                          znear=0.01, zfar=100.0):
    """Build CPU viewmatrix, projmatrix, and campos matching scene/cameras.py."""
    w2c = np.asarray(w2c, dtype=np.float32)
    world_view_transform = np.ascontiguousarray(w2c.T, dtype=np.float32)

    P = np.zeros((4, 4), dtype=np.float32)
    P[0, 0] = 2.0 * float(fx) / float(width)
    P[1, 1] = 2.0 * float(fy) / float(height)
    P[0, 2] = (2.0 * float(cx) + 1.0 - float(width)) / float(width)
    P[1, 2] = (2.0 * float(cy) + 1.0 - float(height)) / float(height)
    P[3, 2] = 1.0
    P[2, 2] = float(zfar) / float(zfar - znear)
    P[2, 3] = -(float(zfar) * float(znear)) / float(zfar - znear)

    projection_matrix = np.ascontiguousarray(P.T, dtype=np.float32)
    full_proj_transform = np.ascontiguousarray(
        world_view_transform @ projection_matrix, dtype=np.float32)

    c2w = np.linalg.inv(np.asarray(w2c, dtype=np.float64))
    campos = np.ascontiguousarray(c2w[:3, 3], dtype=np.float32)
    return world_view_transform, full_proj_transform, campos


def load_checkpoint_cpu(ckpt_path):
    """Load GaussianModel state strictly on CPU without touching CUDA."""
    model_args, iteration = torch.load(
        str(ckpt_path), map_location='cpu', weights_only=False)
    active_sh_degree = int(model_args[0])
    xyz = model_args[1].detach().cpu().float()
    features_dc = model_args[2].detach().cpu().float()
    features_rest = model_args[3].detach().cpu().float()
    raw_scaling = model_args[4].detach().cpu().float()
    raw_rotation = model_args[5].detach().cpu().float()
    raw_opacity = model_args[6].detach().cpu().float()

    shs = torch.cat((features_dc, features_rest), dim=1).contiguous()
    scales = torch.exp(raw_scaling).contiguous()
    rotations = torch.nn.functional.normalize(raw_rotation, dim=-1).contiguous()
    opacities = torch.sigmoid(raw_opacity).reshape(-1).contiguous()

    return {
        'iteration': int(iteration),
        'active_sh_degree': active_sh_degree,
        'max_coeffs': int(shs.shape[1]),
        'n_gaussians': int(xyz.shape[0]),
        'means3D': np.ascontiguousarray(xyz.numpy(), dtype=np.float32),
        'scales': np.ascontiguousarray(scales.numpy(), dtype=np.float32),
        'rotations': np.ascontiguousarray(rotations.numpy(), dtype=np.float32),
        'opacities': np.ascontiguousarray(opacities.numpy(), dtype=np.float32),
        'shs': np.ascontiguousarray(shs.numpy(), dtype=np.float32),
    }


def render_cpu(gaussians, w2c, width, height, fx, fy, cx, cy,
               bg_color=(0.0, 0.0, 0.0), scale_modifier=1.0,
               colors_precomp=None):
    """Render RGB (3, H, W), accum_alpha (H, W), n_eff (H, W), n_tile (H, W)."""
    lib = _ensure_lib()
    W, H = int(width), int(height)
    viewmatrix, projmatrix, campos = build_camera_matrices(
        w2c, W, H, fx, fy, cx, cy)
    bg = np.ascontiguousarray(bg_color, dtype=np.float32)

    means3D = np.ascontiguousarray(gaussians['means3D'], dtype=np.float32)
    scales = np.ascontiguousarray(gaussians['scales'], dtype=np.float32)
    rotations = np.ascontiguousarray(gaussians['rotations'], dtype=np.float32)
    opacities = np.ascontiguousarray(gaussians['opacities'], dtype=np.float32)
    P = int(means3D.shape[0])

    shs_ptr = ctypes.c_void_p(0)
    col_ptr = ctypes.c_void_p(0)
    max_coeffs = int(gaussians.get('max_coeffs', 16))
    sh_degree = int(gaussians.get('active_sh_degree', 3))
    if colors_precomp is not None:
        col_arr = np.ascontiguousarray(colors_precomp, dtype=np.float32)
        col_ptr = col_arr.ctypes.data_as(ctypes.c_void_p)
    else:
        shs_arr = np.ascontiguousarray(gaussians['shs'], dtype=np.float32)
        shs_ptr = shs_arr.ctypes.data_as(ctypes.c_void_p)

    out_rgb = np.zeros((3, H, W), dtype=np.float32)
    out_alpha = np.zeros((H, W), dtype=np.float32)
    out_n_eff = np.zeros((H, W), dtype=np.int32)
    out_n_tile = np.zeros((H, W), dtype=np.int32)

    rc = lib.render_2dgs_cpu(
        P, sh_degree, max_coeffs, W, H,
        means3D, scales, float(scale_modifier), rotations, opacities,
        shs_ptr, col_ptr,
        viewmatrix, projmatrix, campos, bg,
        out_rgb, out_alpha, out_n_eff, out_n_tile,
    )
    if rc != 0:
        raise RuntimeError(f'render_2dgs_cpu failed with code {rc}')

    return {
        'rgb_raw': out_rgb,
        'rgb': np.clip(out_rgb, 0.0, 1.0),
        'alpha': out_alpha,
        'n_eff': out_n_eff,
        'n_tile': out_n_tile,
    }
