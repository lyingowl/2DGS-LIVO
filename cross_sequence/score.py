#!/usr/bin/env python3
"""CROSS-C1 no-hash RGB scoring bridge.

Deliberately does **not** import or call ``utils.rgb_metrics.metric_record``:
that path computes an implicit mask SHA.  Only the numeric definitions are
reused:

  * clamp RGB to [0, 1];
  * per image, MSE over every RGB element -> PSNR;
  * the reported full-frame PSNR is the arithmetic mean of per-image PSNR,
    with the SSE-pooled value also reported for audit;
  * full-frame SSIM uses the project's existing Gaussian-window SSIM
    (``utils.loss_utils.ssim``), unchanged.

No masks are applied (Occlusion01 has no frozen legal ROI in this round).
"""
import math
import statistics

import torch


def _percentile(values, p):
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def image_psnr(rendered, gt):
    """Full-frame RGB PSNR for one image pair (C,H,W float tensors)."""
    a = torch.clamp(rendered.detach().float(), 0.0, 1.0)
    b = torch.clamp(gt.detach().float(), 0.0, 1.0)
    diff = a - b
    sse = float((diff * diff).sum().item())
    n = int(diff.numel())
    mse = sse / float(n)
    psnr = (-10.0 * math.log10(mse)) if mse > 0.0 else float('inf')
    return dict(psnr=psnr, sse_rgb=sse, n_elements=n, mse=mse)


def image_ssim(rendered, gt):
    from utils.loss_utils import ssim as project_ssim
    a = torch.clamp(rendered.detach().float(), 0.0, 1.0)
    b = torch.clamp(gt.detach().float(), 0.0, 1.0)
    value = project_ssim(a.unsqueeze(0), b.unsqueeze(0))
    return float(value.item())


def summarize(rows):
    """Aggregate per-image rows; mean is the contract headline."""
    psnrs = [float(r['psnr']) for r in rows if r.get('psnr') is not None]
    ssims = [float(r['ssim']) for r in rows if r.get('ssim') is not None]
    sse = sum(float(r['sse_rgb']) for r in rows)
    n = sum(int(r['n_elements']) for r in rows)
    pooled = (-10.0 * math.log10(sse / n)) if n and sse > 0 else None
    return {
        'n': len(rows),
        'psnr': {
            'mean': statistics.mean(psnrs) if psnrs else None,
            'median': statistics.median(psnrs) if psnrs else None,
            'p10': _percentile(psnrs, 0.10),
            'min': min(psnrs) if psnrs else None,
            'max': max(psnrs) if psnrs else None,
            'pooled': pooled,
            'sse_rgb': sse,
            'n_elements': n,
        },
        'ssim': {
            'mean': statistics.mean(ssims) if ssims else None,
            'median': statistics.median(ssims) if ssims else None,
            'p10': _percentile(ssims, 0.10),
            'min': min(ssims) if ssims else None,
            'max': max(ssims) if ssims else None,
        },
    }
