"""R-B-PILOT C-PILOT-3: batch LRRU-Base zero-shot depth completion on D-01 frames.

Reuses the validated preprocessing pipeline from rb_verify_lrru.py (torch-1.7 env):

  - sparse depth  : metres, 0 = invalid  (from kf{id}_sparse.npy)
  - RGB           : [0,255] float then subtract KITTI mean / divide std
  - ip (dense)    : fill_in_fast (ip_basic fill) of the sparse depth
  - dep_clear     : outlier_removal(sparse depth)

Writes per-frame dense depth (npy + 16-bit png metres*256, KITTI convention)
plus a summary pilot_results.json with coverage / RMSE / MAE.

Usage:
  env LD_LIBRARY_PATH=<lrru>/lib <lrru>/bin/python -B scripts/rb_pilot_inference.py
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

if not hasattr(np, 'float'):
    np.float = float              # LRRU loader uses deprecated np.float/int/bool
    np.int = int
    np.bool = bool

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'third_party/LRRU'))

import model  # noqa: E402
from model import get as get_model  # noqa: E402

INPUT_DIR = REPO / 'output/rb_pilot/input_data'
OUT_DIR = REPO / 'output/rb_pilot/output'
VIS_DIR = REPO / 'output/rb_pilot/visualizations'
RESULTS_PATH = REPO / 'output/rb_pilot/pilot_results.json'
FRAME_IDS = [150, 160, 170, 180, 190, 200, 210, 220, 230, 240, 250, 260, 270, 280, 290]


class Args:
    def __init__(self):
        self.configuration = 'val_lrru_base_kitti.yml'
        self.project_name = 'pilot'


def load_model():
    from configs import get as get_cfg
    os.chdir(str(REPO / 'third_party/LRRU'))   # LRRU uses 'configs/...' rel paths
    cfg = get_cfg(Args())
    net = get_model(cfg)
    net = net(cfg)
    net = net.cuda().eval()
    ckpt = str(REPO / 'third_party/LRRU/pretrained/LRRU_Base/LRRU_Base.pt')
    sd = torch.load(ckpt, map_location='cuda')
    if isinstance(sd, dict) and 'state_dict' in sd:
        sd = sd['state_dict']
    missing, unexpected = net.load_state_dict(sd, strict=False)
    print('config:', cfg.model, 'bc:', cfg.bc, 'ks:', getattr(cfg, 'kernel_size', None),
          'load missing:', len(missing), 'unexpected:', len(unexpected), flush=True)
    return net


def preprocess(sparse_m, rgb):
    """sparse_m (H,W) metres; rgb (H,W,3) uint8. Returns LRRU sample tensors."""
    from dataloaders.utils import outlier_removal
    from dataloaders.NNfill import fill_in_fast
    from torchvision.transforms import functional as TF

    dep_clear_np, _ = outlier_removal(sparse_m.astype(np.float32))
    ip_np = fill_in_fast(sparse_m.astype(np.float32).copy(), max_depth=100.0,
                         extrapolate=True, blur_type='gaussian')

    rgb_f = rgb.astype(np.float32).transpose(2, 0, 1)[None]
    rgb_t = TF.normalize(torch.from_numpy(rgb_f).cuda(),
                         (90.995, 96.2278, 94.3213),
                         (79.2382, 80.5267, 82.1483))
    dep_t = torch.from_numpy(sparse_m)[None, None].float().cuda()
    dep_clear_t = torch.from_numpy(dep_clear_np)[None, None].float().cuda()
    ip_t = torch.from_numpy(ip_np)[None].float().cuda()
    return {'rgb': rgb_t, 'dep': dep_t, 'ip': ip_t, 'dep_clear': dep_clear_t}


def save_depth_png(depth_m, path):
    """KITTI depth completion convention: metres * 256 stored as 16-bit."""
    arr = np.round(np.clip(depth_m, 0, 65535.0 / 256.0) * 256.0).astype(np.uint16)
    Image.fromarray(arr).save(path)


def main():
    net = load_model()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    VIS_DIR.mkdir(parents=True, exist_ok=True)

    per_frame = []
    times = []
    for fid in FRAME_IDS:
        rgb_path = INPUT_DIR / f'kf{fid:06d}_rgb.png'
        sparse_path = INPUT_DIR / f'kf{fid:06d}_sparse.npy'
        if not (rgb_path.exists() and sparse_path.exists()):
            print(f'kf{fid:06d}: MISSING input, skipped', flush=True)
            continue
        rgb = np.asarray(Image.open(rgb_path).convert('RGB'), dtype=np.uint8)
        sparse = np.load(sparse_path)                       # (H,W) float32 metres
        gt_valid = (sparse > 0) & np.isfinite(sparse)

        t0 = time.time()
        with torch.no_grad():
            out = net(preprocess(sparse, rgb))
        dt = time.time() - t0
        times.append(dt)

        final = out['results'][-1]
        pred = final[0, 0].cpu().numpy()                    # metres
        coverage = float((pred > 0).mean())

        rmse = mae = float('nan')
        nv = 0
        mp = pred > 0
        vp = gt_valid & mp
        if vp.sum() > 0:
            err = np.abs(pred[vp] - sparse[vp])
            rmse = float(np.sqrt(np.mean(err ** 2)))
            mae = float(np.mean(err))
            nv = int(vp.sum())

        np.save(OUT_DIR / f'kf{fid:06d}_dense.npy', pred)
        save_depth_png(pred, OUT_DIR / f'kf{fid:06d}_dense.png')

        print(f'kf{fid:06d}: cov={coverage:.3f} RMSE={rmse*1000:.0f}mm MAE={mae*1000:.0f}mm '
              f'range=[{pred[pred>0].min():.2f},{pred[pred>0].max():.2f}]m n_valid={nv} '
              f'time={dt*1000:.0f}ms', flush=True)

        per_frame.append({
            'frame_id': fid,
            'coverage': coverage,
            'rmse_m': rmse,
            'mae_m': mae,
            'n_valid': nv,
            'dense_npy': str(OUT_DIR / f'kf{fid:06d}_dense.npy'),
            'dense_png': str(OUT_DIR / f'kf{fid:06d}_dense.png'),
            'time_s': dt,
        })

    covs = [r['coverage'] for r in per_frame]
    rmses = [r['rmse_m'] for r in per_frame if r['n_valid'] > 0]
    summary = {
        'model': 'LRRU-Base',
        'task': 'R-B-PILOT C-PILOT-3',
        'num_frames': len(per_frame),
        'avg_coverage': float(np.mean(covs)),
        'median_coverage': float(np.median(covs)),
        'min_coverage': float(np.min(covs)),
        'avg_rmse_m': float(np.mean(rmses)) if rmses else None,
        'avg_mae_m': float(np.mean([r['mae_m'] for r in per_frame if r['n_valid'] > 0])) if rmses else None,
        'avg_infer_ms': float(np.mean(times) * 1000) if times else None,
        'per_frame': per_frame,
    }
    with open(RESULTS_PATH, 'w') as f:
        json.dump(summary, f, indent=2)
    print(f'\n=== Summary ===\navg coverage={summary["avg_coverage"]:.1%} '
          f'avg RMSE={summary["avg_rmse_m"]*1000:.0f}mm '
          f'avg MAE={summary["avg_mae_m"]*1000:.0f}mm avg infer={summary["avg_infer_ms"]:.0f}ms/frame', flush=True)
    print(f'results -> {RESULTS_PATH}', flush=True)


if __name__ == '__main__':
    main()
