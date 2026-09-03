"""C-B1-1: LRRU-Base dense depth completion over the full D-01 window (kf150-299).

Completes the remaining 135 frames of D-01 (15 already done in R-B-PILOT) so the
full 150-frame window has dense depth for E-B1 training / masking / voxel use.

Input : run_003 keyframe npz (image RGB + lidar_depth m, 0/inf invalid)
Output: output/eb1/dense_depth/kf{id:06d}_dense.npy (150 frames) + report json.

Reuses the exact LRRU preprocessing validated in rb_verify_lrru.py:
  dep = sparse lidar (metres, 0 invalid)
  ip  = fill_in_fast (ip_basic dense fill)   <- REQUIRED (sparse collapses to ~[0,1])
  dep_clear = outlier_removal(sparse)
  rgb = KITTI mean/std normalised ([0,255] domain)

Run in the `lrru` env (torch 1.7.1 + CUDA 11):
  env LD_LIBRARY_PATH=<lrru>/lib <lrru>/bin/python -B scripts/eb1_lrru_inference.py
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

KF_DIR = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
OUT_DIR = REPO / 'output/eb1/dense_depth'
REPORT_PATH = REPO / 'output/eb1/C-B1-1_inference_report.json'
START_KF = 150
END_KF = 299          # inclusive


class Args:
    def __init__(self):
        self.configuration = 'val_lrru_base_kitti.yml'
        self.project_name = 'eb1'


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
    """sparse_m (H,W) metres, 0 invalid; rgb (H,W,3) uint8. LRRU sample tensors."""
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


def main():
    net = load_model()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    per_frame = []
    times = []
    n_fail = 0
    frame_ids = list(range(START_KF, END_KF + 1))
    for fid in frame_ids:
        npz_path = KF_DIR / f'{fid:06d}.npz'
        if not npz_path.exists():
            print(f'kf{fid:06d}: MISSING npz, skipped', flush=True)
            n_fail += 1
            continue
        d = np.load(npz_path, allow_pickle=False)
        img = np.asarray(d['image'], dtype=np.uint8)
        ld = np.asarray(d['lidar_depth'], dtype=np.float32)
        valid = np.isfinite(ld) & (ld > 0) & (ld < 1e6)
        sparse_m = np.zeros_like(ld)
        sparse_m[valid] = ld[valid]

        t0 = time.time()
        try:
            with torch.no_grad():
                out = net(preprocess(sparse_m, img))
        except Exception as e:
            print(f'kf{fid:06d}: INFERENCE FAILED: {type(e).__name__}: {e}', flush=True)
            n_fail += 1
            continue
        dt = time.time() - t0
        times.append(dt)

        pred = out['results'][-1][0, 0].cpu().numpy()       # metres
        coverage = float((pred > 0).mean())
        pos = pred > 0

        rmse = mae = float('nan')
        nv = 0
        vp = valid & pos
        if vp.sum() > 0:
            err = np.abs(pred[vp] - ld[vp])
            rmse = float(np.sqrt(np.mean(err ** 2)))
            mae = float(np.mean(err))
            nv = int(vp.sum())
        empty = int(valid.sum()) == 0

        np.save(OUT_DIR / f'kf{fid:06d}_dense.npy', pred)

        if empty:
            print(f'kf{fid:06d}: NO SPARSE SUPPORT (cov={coverage:.3f}, output left all-zero)', flush=True)
        else:
            print(f'kf{fid:06d}: cov={coverage:.3f} RMSE={rmse*1000:.0f}mm '
                  f'range=[{pred[pos].min():.2f},{pred[pos].max():.2f}]m time={dt*1000:.0f}ms', flush=True)

        per_frame.append({
            'frame_id': fid,
            'no_sparse_support': empty,
            'coverage': coverage,
            'rmse_m': rmse,
            'mae_m': mae,
            'n_valid': nv,
            'dense_npy': str(OUT_DIR / f'kf{fid:06d}_dense.npy'),
            'time_s': dt,
        })

    covs = [r['coverage'] for r in per_frame]
    rmses = [r['rmse_m'] for r in per_frame if r.get('rmse_m') == r['rmse_m']]
    summary = {
        'model': 'LRRU-Base',
        'task': 'E-B1 C-B1-1',
        'window': f'kf{START_KF}-{END_KF}',
        'frames_requested': len(frame_ids),
        'num_frames': len(per_frame),
        'n_failed': n_fail,
        'avg_coverage': float(np.mean(covs)) if covs else None,
        'median_coverage': float(np.median(covs)) if covs else None,
        'avg_rmse_m': float(np.mean(rmses)) if rmses else None,
        'avg_mae_m': float(np.mean([r['mae_m'] for r in per_frame
                                    if r['mae_m'] == r['mae_m']])) if rmses else None,
        'avg_infer_ms': float(np.mean(times) * 1000) if times else None,
        'per_frame': per_frame,
    }
    with open(REPORT_PATH, 'w') as f:
        json.dump(summary, f, indent=2)
    print(f'\n=== Summary ===\nframes ok={len(per_frame)}/{len(frame_ids)} failed={n_fail} '
          f'avg cov={summary["avg_coverage"]:.1%} avg RMSE={summary["avg_rmse_m"]*1000:.0f}mm '
          f'avg infer={summary["avg_infer_ms"]:.0f}ms', flush=True)
    print(f'report -> {REPORT_PATH}', flush=True)


if __name__ == '__main__':
    main()
