"""C-Y2-a (plan.md §9.14): monocular depth estimation + metric alignment.

Path Y-2 replaces the depth source of the S3 depth dynamic mask with a dense
pre-trained monocular depth estimate (Depth Anything V2) that is metric-aligned
to each frame's *single-frame* sparse LiDAR projection.  The single-frame LiDAR
is chosen as the scale/offset anchor precisely because it has no multi-frame
ghost error (C-Y1's ghost was a primary S3-Y1 failure contributor, §14.3).

Design:
  - Depth Anything V2 (Small/Base/Large), inference-only, no fine-tuning
    (§14.4: fine-tuning on D-01 is test-distribution leakage -> invalid).
  - Per frame: DA-V2 relative depth d_mono (H,W) in [-1,1] normalized; single
    frame sparse LiDAR projection anchors (u,v,z); least-squares fit
    d_metric = a * d_mono + b  on anchor pixels.
  - Anchor gate (§14.3): anchor count >= 200 valid px AND anchor depth range
    std >= 0.5 m; else frame marked "inconclusive".
  - Output d_metric (H,W) float32, inf where unsupported (matches
    _build_depth_dynamic_mask validity: isfinite & >0 & <1e6).

CUDA for DA-V2 inference; CPU-only path for the alignment math (testable).
"""
import os
import sys
from pathlib import Path

import numpy as np
import torch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'scripts'))

MODEL_CONFIGS = {
    'vits': {'encoder': 'vits', 'features': 64, 'out_channels': [48, 96, 192, 384]},
    'vitb': {'encoder': 'vitb', 'features': 128, 'out_channels': [96, 192, 384, 768]},
    'vitl': {'encoder': 'vitl', 'features': 256, 'out_channels': [256, 512, 1024, 1024]},
}


def _load_model(checkpoint_path, encoder='vits', device='cuda'):
    from depth_anything_v2.dpt import DepthAnythingV2
    cfg = MODEL_CONFIGS[encoder]
    model = DepthAnythingV2(**cfg)
    sd = torch.load(checkpoint_path, map_location='cpu')
    model.load_state_dict(sd)
    model = model.to(device).eval()
    return model


class MonoDepthAligner:
    """Dense monocular depth + per-frame metric alignment to single-frame LiDAR."""

    def __init__(self, checkpoint_path, encoder='vits', device='cuda',
                 min_anchors=200, anchor_std_min=0.5, input_size=518):
        self.device = device
        self.encoder = encoder
        self.min_anchors = int(min_anchors)
        self.anchor_std_min = float(anchor_std_min)
        self.input_size = int(input_size)
        self.model = None
        if checkpoint_path and os.path.exists(checkpoint_path):
            self.model = _load_model(checkpoint_path, encoder, device)
        else:
            print(f'[mono] WARNING: checkpoint {checkpoint_path} not found; '
                  f'model lazy-loaded on first use', flush=True)

    def _ensure_model(self):
        if self.model is None:
            raise RuntimeError('MonoDepthAligner has no checkpoint; cannot run inference')

    def infer_mono(self, image_rgb):
        """image_rgb: (H,W,3) uint8 in RGB order. Returns (H,W) float32 relative depth."""
        import cv2
        self._ensure_model()
        img_bgr = cv2.cvtColor(np.ascontiguousarray(image_rgb, dtype=np.uint8), cv2.COLOR_RGB2BGR)
        with torch.no_grad():
            d = self.model.infer_image(img_bgr, input_size=self.input_size)
        return np.asarray(d, dtype=np.float32)

    @staticmethod
    def fit_metric(d_mono, anchor_u, anchor_v, anchor_z):
        """Least-squares fit d_metric = a*d_mono[anchor] + b from anchor depths.

        Returns (a, b) or None if insufficient anchors.
        """
        n = int(anchor_z.shape[0])
        if n < 2:
            return None
        x = np.asarray(d_mono[anchor_v, anchor_u], dtype=np.float64)
        y = np.asarray(anchor_z, dtype=np.float64)
        if not (np.isfinite(x).all() and np.isfinite(y).all()):
            return None
        A = np.stack([x, np.ones_like(x)], axis=1)
        try:
            coef, *_ = np.linalg.lstsq(A, y, rcond=None)
        except np.linalg.LinAlgError:
            return None
        return float(coef[0]), float(coef[1])

    def align_frame(self, image_rgb, lidar_depth, fx, fy, cx, cy, d_mono=None):
        """Return (d_metric, info) where info carries gates and coverage.

        lidar_depth: (H,W) float32, inf where no LiDAR (single-frame projection).
        d_mono: optional precomputed relative depth (H,W); used by CPU unit tests
                to exercise the alignment math without CUDA/DA-V2 inference.
        d_metric: (H,W) float32, inf where no mono coverage / gate failed.
        info: dict with keys:
          mono_valid_ratio, anchor_count, anchor_z_std, anchor_z_range_m,
          gate_pass, a, b, inconclusive
        """
        if d_mono is None:
            d_mono = self.infer_mono(image_rgb)
        H, W = image_rgb.shape[:2]
        # single-frame sparse LiDAR anchors (same validity as _build_depth_dynamic_mask)
        lidar_valid = np.isfinite(lidar_depth) & (lidar_depth > 0.0) & (lidar_depth < 1e6)
        v, u = np.where(lidar_valid)
        z = lidar_depth[v, u]
        info = {
            'mono_valid_ratio': float(np.isfinite(d_mono).mean()),
            'anchor_count': int(len(z)),
            'anchor_z_std': float(np.std(z)) if len(z) else 0.0,
            'anchor_z_range_m': float(np.max(z) - np.min(z)) if len(z) else 0.0,
            'gate_pass': False, 'a': None, 'b': None, 'inconclusive': False,
        }
        d_metric = np.full((H, W), np.inf, dtype=np.float32)
        if len(z) < self.min_anchors:
            info['inconclusive'] = True
            info['reason'] = f'anchors {len(z)} < {self.min_anchors}'
            return d_metric, info
        if float(np.std(z)) < self.anchor_std_min:
            info['inconclusive'] = True
            info['reason'] = f'anchor std {np.std(z):.3f} < {self.anchor_std_min}'
            return d_metric, info
        fit = self.fit_metric(d_mono, u, v, z)
        if fit is None:
            info['inconclusive'] = True
            info['reason'] = 'lstsq failed'
            return d_metric, info
        a, b = fit
        info['a'], info['b'] = a, b
        info['gate_pass'] = True
        d_metric = (a * d_mono + b).astype(np.float32)
        # mono is dense; keep all finite values (no natural invalid mask)
        d_metric[~np.isfinite(d_metric)] = np.inf
        return d_metric, info


def default_checkpoint(encoder='vits'):
    return str(REPO / 'checkpoints' / f'depth_anything_v2_{encoder}.pth')
