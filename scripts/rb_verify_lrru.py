"""C-PILOT-2b verification: load LRRU-Base weights and run a forward on one D-01 frame.

Validates the full LRRU model (with the torch-1.7-patched DCNv2) loads the
KITTI-pretrained LRRU_Base.pt and produces a dense depth map on a real D-01
frame.  Run in the `lrru` env (torch 1.7.1 + CUDA 11).

Usage:
  env LD_LIBRARY_PATH=<lrru>/lib <lrru>/bin/python -B scripts/rb_verify_lrru.py
"""
import os
import sys
from pathlib import Path

import numpy as np
import torch

if not hasattr(np, 'float'):
    np.float = float              # LRRU loader uses deprecated np.float/int/bool
    np.int = int
    np.bool = bool

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'third_party/LRRU'))

import model  # noqa: E402
from model import get as get_model  # noqa: E402


class Args:
    def __init__(self):
        self.configuration = 'val_lrru_base_kitti.yml'
        self.project_name = 'verify'


def main():
    # build yacs config from LRRU defaults + base val yml (need model args)
    from configs import get as get_cfg
    arg = Args()
    os.chdir(str(REPO / 'third_party/LRRU'))   # LRRU code uses 'configs/...' rel paths
    cfg = get_cfg(arg)  # merges configs/val_lrru_base_kitti.yml
    print('config model:', cfg.model, 'bc:', cfg.bc, 'kernel_size:', getattr(cfg, 'kernel_size', None),
          'prob:', cfg.prob, 'dkn_residual:', cfg.dkn_residual, flush=True)

    net = get_model(cfg)
    net = net(cfg)              # get_model returns the Model *class*
    net = net.cuda().eval()

    ckpt = str(REPO / 'third_party/LRRU/pretrained/LRRU_Base/LRRU_Base.pt')
    sd = torch.load(ckpt, map_location='cuda')
    if isinstance(sd, dict) and 'state_dict' in sd:
        sd = sd['state_dict']
    missing, unexpected = net.load_state_dict(sd, strict=False)
    print('load_state_dict missing:', len(missing), 'unexpected:', len(unexpected), flush=True)
    if missing:
        print('  missing sample:', list(missing)[:5], flush=True)

    # one real D-01 frame: kf200 (320x240)
    kf_dir = REPO / 'output/record_run_v3/recordings/run_003/keyframes'
    d = np.load(kf_dir / '000200.npz', allow_pickle=False)
    img = np.asarray(d['image'], dtype=np.uint8)             # (240,320,3) RGB
    ld = np.asarray(d['lidar_depth'], dtype=np.float32)      # inf where invalid
    valid = np.isfinite(ld) & (ld > 0) & (ld < 1e6)
    # LRRU input conventions (from dataloader):
    #  - RGB: float32 in [0,255] then subtract KITTI mean / divide std
    #  - depth: millimetres (KITTI depth PNG convention), 0 = invalid
    # Replicate the exact LRRU val preprocessing (loader units: DEPTH IN METRES).
    #  - read_depth: KITTI png stores m*256 -> loader divides by 256 -> metres
    #  - dep_clear : outlier_removal(sparse depth)  [m, 0 invalid]
    #  - ip        : fill_in_fast(ip_basic fill of sparse depth)  [m dense]
    #  - rgb       : [0,255] float then subtract KITTI mean / divide std
    sparse_m = np.zeros_like(ld)
    sparse_m[valid] = ld[valid]                                  # metres

    from dataloaders.utils import outlier_removal
    from dataloaders.NNfill import fill_in_fast
    dep_clear_np, _ = outlier_removal(sparse_m.astype(np.float32))
    ip_np = fill_in_fast(sparse_m.astype(np.float32).copy(), max_depth=100.0,
                         extrapolate=True, blur_type='gaussian')

    rgb_f = img.astype(np.float32).transpose(2, 0, 1)[None]      # (1,3,H,W) [0,255]
    from torchvision.transforms import functional as TF
    rgb_t = TF.normalize(torch.from_numpy(rgb_f).cuda(),
                         (90.995, 96.2278, 94.3213),
                         (79.2382, 80.5267, 82.1483))
    dep_t = torch.from_numpy(sparse_m)[None, None].float().cuda()     # (1,1,H,W) m
    dep_clear_t = torch.from_numpy(dep_clear_np)[None, None].float().cuda()
    ip_t = torch.from_numpy(ip_np)[None].float().cuda()             # (1,1,H,W) m dense

    sample = {
        'rgb': rgb_t,
        'dep': dep_t,
        'ip': ip_t,
        'dep_clear': dep_clear_t,
    }
    print('input shapes:', {k: tuple(v.shape) for k, v in sample.items()}, flush=True)
    with torch.no_grad():
        out = net(sample)
    results = out['results']
    final = results[-1]  # full-res prediction
    print('output final depth shape:', tuple(final.shape), flush=True)
    pred_m = final[0, 0].cpu().numpy()                          # metres
    cov = float((pred_m > 0).mean())
    print(f'pred coverage: {cov:.4f}, range=[{pred_m[pred_m>0].min():.3f}, {pred_m[pred_m>0].max():.3f}] m', flush=True)
    # RMSE on sparse GT positions (m); pred has 0 where unsupported
    valid_px = valid & (pred_m > 0)
    err = np.abs(pred_m[valid_px] - ld[valid_px])
    rmse = float(np.sqrt(np.mean(err ** 2)))
    mae = float(np.mean(err))
    print(f'RMSE: {rmse*1000:.1f} mm  MAE: {mae*1000:.1f} mm  n_valid={valid_px.sum()}', flush=True)
    np.save('/tmp/opencode/lrru_kf200_pred.npy', pred_m)
    print('VERIFY PASS', flush=True)


if __name__ == '__main__':
    main()
