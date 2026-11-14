#!/usr/bin/env python3
"""GS-P1 single-shot GPU acceptance: one known surfel, one real forward render.

Production objects only:
  * scene.cameras.Camera with the actual 320x240 calibrated K
  * scene.gaussian_model.GaussianModel with one fronto-parallel 2D surfel
  * gaussian_renderer.render (one call, exactly one forward)

Expected pixel comes from the independent pinhole oracle
``u = fx*X/Z + cx``.  The symmetric-FoV landing point is also reported to show
that this test would fail if the principal point were dropped.

One command:
    /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_gs_projection_p1_gpu.py

The script performs no smoke/pre-check render, no old-P render and no retry.
"""

import json
import math
import os
import sys
import traceback
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / 'output' / 's6' / 'gs_projection_p1'

# config/pinhole_m3dgr.yaml scaled once to the actual 320x240 input.
CAL = dict(fx=607.79772949218, fy=607.83526613281,
           cx=328.79772949218, cy=245.53321838378, width=640, height=480)
SCALE = 0.5
W, H = 320, 240
FX = CAL['fx'] * SCALE
FY = CAL['fy'] * SCALE
CX = CAL['cx'] * SCALE
CY = CAL['cy'] * SCALE

# One fronto-parallel disk at a known camera-space position.
X, Y, Z = 0.05, -0.03, 2.0
RADIUS_PX = 4.0
OPACITY = 0.995
SH_C0 = 0.28209479177387814


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    result = {
        'task': 'GS-P1 plan 12.8.40',
        'agent_provider': 'opencode-go',
        'agent_model': 'deepseek-v4.1-flash',
        'torch': torch.__version__,
        'cuda': torch.version.cuda,
        'device': torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        'intrinsics_320x240': {'fx': FX, 'fy': FY, 'cx': CX, 'cy': CY,
                               'width': W, 'height': H},
        'surfel': {'xyz': [X, Y, Z], 'radius_px': RADIUS_PX,
                   'opacity': OPACITY, 'normal': [0.0, 0.0, 1.0]},
    }
    expected = np.array([FX * X / Z + CX, FY * Y / Z + CY])
    sym = np.array([FX * X / Z + (W - 1) / 2.0,
                    FY * Y / Z + (H - 1) / 2.0])
    result['expected_px'] = expected.tolist()
    result['symmetric_P_landing_px'] = sym.tolist()
    result['symmetric_minus_expected_px'] = (sym - expected).tolist()

    try:
        if not torch.cuda.is_available():
            raise RuntimeError('CUDA is not available')

        from argparse import ArgumentParser
        from arguments import PipelineParams
        from gaussian_renderer import render
        from scene.cameras import Camera
        from scene.gaussian_model import GaussianModel
        from utils.general_utils import inverse_sigmoid

        pipe = PipelineParams(ArgumentParser(add_help=False))
        background = torch.zeros(3, dtype=torch.float32, device='cuda')

        fovx = 2.0 * math.atan(W / (2.0 * FX))
        fovy = 2.0 * math.atan(H / (2.0 * FY))
        image = torch.zeros((3, H, W), dtype=torch.float32)
        cam = Camera(
            colmap_id=0, R=np.eye(3, dtype=np.float32),
            T=np.zeros(3, dtype=np.float32),
            FoVx=fovx, FoVy=fovy, image=image, gt_alpha_mask=None,
            image_name='gs_p1_single_surfel', uid=0, data_device='cuda',
            intrinsics={'fx': FX, 'fy': FY, 'cx': CX, 'cy': CY,
                        'width': W, 'height': H})

        # Production Camera projection -> pixel (matrix math only, no render).
        m = cam.full_proj_transform.reshape(-1)
        px, py, pz, pw = X, Y, Z, 1.0
        xc = (m[0] * px + m[4] * py + m[8] * pz + m[12] * pw)
        yc = (m[1] * px + m[5] * py + m[9] * pz + m[13] * pw)
        wc = (m[3] * px + m[7] * py + m[11] * pz + m[15] * pw)
        camera_px = np.array([
            ((float(xc / wc) + 1.0) * W - 1.0) * 0.5,
            ((float(yc / wc) + 1.0) * H - 1.0) * 0.5])
        result['camera_projection_px'] = camera_px.tolist()
        result['camera_projection_error_px'] = (camera_px - expected).tolist()

        gaussians = GaussianModel(sh_degree=0)
        s = RADIUS_PX * Z / FX  # world radius for ~RADIUS_PX pixels
        gaussians._xyz = torch.tensor([[X, Y, Z]], dtype=torch.float32, device='cuda')
        gaussians._features_dc = torch.full((1, 1, 3), (1.0 - 0.5) / SH_C0,
                                            dtype=torch.float32, device='cuda')
        gaussians._features_rest = torch.zeros((1, 0, 3), dtype=torch.float32,
                                               device='cuda')
        gaussians._scaling = torch.log(torch.tensor([[s, s]], dtype=torch.float32,
                                                    device='cuda'))
        gaussians._rotation = torch.tensor([[1.0, 0.0, 0.0, 0.0]],
                                           dtype=torch.float32, device='cuda')
        gaussians._opacity = inverse_sigmoid(
            torch.tensor([[OPACITY]], dtype=torch.float32, device='cuda'))
        gaussians.active_sh_degree = 0
        result['world_scale'] = float(s)

        # The one and only forward render.
        with torch.no_grad():
            out = render(cam, gaussians, pipe, background)
        result['render_calls'] = 1

        rgb = out['render']
        alpha = out['rend_alpha']
        result['rgb_shape'] = list(rgb.shape)
        result['alpha_shape'] = list(alpha.shape)
        result['rgb_finite'] = bool(torch.isfinite(rgb).all().item())
        result['alpha_finite'] = bool(torch.isfinite(alpha).all().item())
        result['rgb_min'] = float(rgb.min().item())
        result['rgb_max'] = float(rgb.max().item())
        result['alpha_min'] = float(alpha.min().item())
        result['alpha_max'] = float(alpha.max().item())

        flat = int(torch.argmax(alpha).item())
        peak_v, peak_u = divmod(flat, W)
        peak = np.array([float(peak_u), float(peak_v)])
        err = peak - expected
        result['peak_px'] = peak.tolist()
        result['peak_error_px'] = err.tolist()
        result['nonempty'] = bool(float(alpha.max().item()) > 0.5)
        result['peak_within_0.501'] = bool(np.abs(err).max() <= 0.501)
        result['symmetric_would_fail'] = bool(np.abs(sym - expected).max() > 0.501)

        if not result['rgb_finite'] or not result['alpha_finite']:
            raise AssertionError('non-finite render output')
        if not result['nonempty']:
            raise AssertionError('empty render: alpha max=%.6f' % result['alpha_max'])
        if not result['peak_within_0.501']:
            raise AssertionError('peak %r vs expected %r (err %r)'
                                 % (peak.tolist(), expected.tolist(), err.tolist()))

        rgb_np = rgb.detach().cpu().numpy()
        alpha_np = alpha.detach().cpu().numpy()
        np.save(OUT_DIR / 'gpu_single_surfel.npy', rgb_np.astype(np.float32))
        np.save(OUT_DIR / 'gpu_single_surfel_alpha.npy', alpha_np.astype(np.float32))
        from PIL import Image
        Image.fromarray((np.clip(rgb_np.transpose(1, 2, 0), 0, 1) * 255)
                        .round().astype(np.uint8), 'RGB').save(
                            OUT_DIR / 'gpu_single_surfel.png')
        crop_l = int(max(0, math.floor(min(peak_u, expected[0]) - 12)))
        crop_r = int(min(W, math.ceil(max(peak_u, expected[0]) + 12)))
        crop_t = int(max(0, math.floor(min(peak_v, expected[1]) - 12)))
        crop_b = int(min(H, math.ceil(max(peak_v, expected[1]) + 12)))
        Image.fromarray((np.clip(rgb_np[:, crop_t:crop_b, crop_l:crop_r]
                                 .transpose(1, 2, 0), 0, 1) * 255)
                        .round().astype(np.uint8), 'RGB').save(
                            OUT_DIR / 'gpu_single_surfel_crop.png')

        result['status'] = 'PASS'
    except BaseException as exc:
        result['status'] = 'ERROR'
        result['error'] = '%s: %s' % (type(exc).__name__, exc)
        result['traceback'] = traceback.format_exc()
        (OUT_DIR / 'gpu_results.json').write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2))
        raise

    (OUT_DIR / 'gpu_results.json').write_text(json.dumps(result, indent=2))
    print('GS-P1 GPU single-surfel acceptance PASS')
    print('expected px', expected.tolist(), 'peak px', result['peak_px'],
          'error px', result['peak_error_px'])
    print('symmetric-P landing', sym.tolist(), 'delta', (sym - expected).tolist())
    print('saved', OUT_DIR)


if __name__ == '__main__':
    main()
