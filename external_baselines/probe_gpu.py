#!/usr/bin/env python3
"""One-shot synthetic GPU projection probe (zero optimisation steps, <=60 s).

A single isotropic 3D Gaussian is placed at a known camera-frame point.  The
official CUDA rasterizer renders it through the EXT-G1 patched Camera whose
projection matrix encodes the full non-centred K.  The measured intensity
centroid is compared with the analytic pinhole pixel.

The probe never uses fixed40 ground truth and never runs an optimiser or a
backward pass.  It runs exactly once; the wall clock is asserted < 60 s.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from torch import nn
import torch

from external_baselines import common


def make_camera(K):
    repo = str(common.OFFICIAL_REPO)
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from scene.cameras import Camera

    image = Image.new('RGB', (K['width'], K['height']), (0, 0, 0))
    cam = Camera(
        resolution=(K['width'], K['height']),
        colmap_id=0,
        R=np.eye(3, dtype=np.float32),
        T=np.zeros(3, dtype=np.float32),
        FoVx=common.focal2fov(K['fx'], K['width']),
        FoVy=common.focal2fov(K['fy'], K['height']),
        depth_params=None,
        image=image,
        invdepthmap=None,
        image_name='probe.png',
        uid=0,
        data_device='cpu',
        intrinsics=K,
    )
    return cam


def make_gaussian():
    repo = str(common.OFFICIAL_REPO)
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from scene.gaussian_model import GaussianModel

    g = GaussianModel(0)
    g._xyz = nn.Parameter(torch.zeros((1, 3), device='cuda'))
    # SH DC for white: RGB2SH(1.0) = (1 - 0.5) / 0.28209479177387814
    white = (1.0 - 0.5) / 0.28209479177387814
    g._features_dc = nn.Parameter(torch.full((1, 1, 3), white, device='cuda'))
    g._features_rest = nn.Parameter(torch.zeros((1, 0, 3), device='cuda'))
    g._scaling = nn.Parameter(torch.zeros((1, 3), device='cuda'))
    g._rotation = nn.Parameter(torch.tensor([[1.0, 0.0, 0.0, 0.0]], device='cuda'))
    g._opacity = nn.Parameter(torch.tensor([[6.0]], device='cuda'))
    g.max_sh_degree = 0
    g.active_sh_degree = 0
    return g


def centroid(image):
    # image: 3xHxW float tensor in [0,1], black background
    weights = image.sum(dim=0)
    total = weights.sum()
    if float(total) <= 0.0:
        return None
    yy = torch.arange(weights.shape[0], dtype=torch.float64, device=weights.device)
    xx = torch.arange(weights.shape[1], dtype=torch.float64, device=weights.device)
    w = weights.double()
    u = (w.sum(dim=0) * xx).sum() / total.double()
    v = (w.sum(dim=1) * yy).sum() / total.double()
    return float(u.item()), float(v.item())


def main():
    started = time.time()
    K = common.K
    out_dir = common.PROBE_ROOT
    out_dir.mkdir(parents=True, exist_ok=True)

    cam = make_camera(K)
    g = make_gaussian()

    repo = str(common.OFFICIAL_REPO)
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from gaussian_renderer import render

    P_expected = common.projection_matrix_np(0.01, 100.0, K)
    # Camera stores projection_matrix transposed for the CUDA row-vector path.
    P_actual = cam.projection_matrix.detach().cpu().numpy().T
    matrix_max_abs = float(np.max(np.abs(P_actual - P_expected)))

    pipe = type('Pipe', (), {
        'convert_SHs_python': False,
        'compute_cov3D_python': False,
        'debug': False,
        'antialiasing': False,
    })()
    background = torch.zeros(3, device='cuda')

    probes = [
        ('centre_d1', K['cx'], K['cy'], 1.0),
        ('centre_d2p5', K['cx'], K['cy'], 2.5),
        ('centre_d5', K['cx'], K['cy'], 5.0),
        ('tl', 20.0, 20.0, 2.5),
        ('tr', 300.0, 20.0, 2.5),
        ('bl', 20.0, 220.0, 2.5),
        ('br', 300.0, 220.0, 2.5),
        ('mid_left', 40.0, 120.0, 2.5),
        ('mid_right', 280.0, 120.0, 2.5),
    ]

    rows = []
    with torch.no_grad():
        for name, u, v, z in probes:
            # Constant ~2 px projected sigma, well inside the frame margins.
            sigma_world = 2.0 * z / K['fx']
            x = (u - K['cx']) * z / K['fx']
            y = (v - K['cy']) * z / K['fy']
            g._xyz.data = torch.tensor([[x, y, z]], device='cuda', dtype=torch.float32)
            g._scaling.data = torch.full((1, 3), float(np.log(sigma_world)),
                                         device='cuda', dtype=torch.float32)
            pkg = render(cam, g, pipe, background, scaling_modifier=1.0, separate_sh=False)
            image = torch.clamp(pkg['render'], 0.0, 1.0)
            measured = centroid(image)
            if measured is None:
                raise SystemExit('probe %s rendered an empty image' % name)
            residual = float(np.hypot(measured[0] - u, measured[1] - v))
            rows.append({
                'name': name,
                'depth': z,
                'expected_px': [u, v],
                'measured_px': [measured[0], measured[1]],
                'residual_px': residual,
                'camera_frame_xyz': [x, y, z],
                'sigma_world': sigma_world,
            })
            arr = (image.permute(1, 2, 0).cpu().numpy() * 255.0).round().astype(np.uint8)
            Image.fromarray(arr).save(out_dir / ('probe_%s.png' % name))

    max_residual = max(row['residual_px'] for row in rows)
    wall = time.time() - started
    result = {
        'schema': 'ext-g1-gpu-probe-v1',
        'purpose': 'synthetic single-Gaussian projection check; zero optimisation',
        'official_repo': str(common.OFFICIAL_REPO),
        'intrinsics': K,
        'projection_matrix_expected': P_expected.tolist(),
        'projection_matrix_camera_transposed_back': P_actual.tolist(),
        'projection_matrix_max_abs': matrix_max_abs,
        'threshold_px': 0.5,
        'max_residual_px': max_residual,
        'aligned': bool(max_residual <= 0.5 and matrix_max_abs <= 1e-6),
        'optimizer_steps': 0,
        'backward_calls': 0,
        'gt_calibration_used': False,
        'wall_sec': wall,
        'rows': rows,
    }
    common.write_json(out_dir / 'probe_result.json', result)
    print(json.dumps({
        'max_residual_px': max_residual,
        'matrix_max_abs': matrix_max_abs,
        'aligned': result['aligned'],
        'wall_sec': wall,
    }, indent=2))
    if wall > 60.0:
        raise SystemExit('probe exceeded 60 s: %.3f' % wall)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
