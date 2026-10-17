"""Versioned RGB PSNR contract, shared by production evaluation entry points.

CHW is one image; NCHW is a batch of images.  Reduction always includes all
three channels before taking a logarithm.  A boolean mask selects *pixels*.
No training loss or rendered RGB is modified by this module.
"""
import csv
import hashlib
import math
import os
import statistics
import uuid

import torch

METRIC_VERSION = 'rgb_sse_v1'
METRIC_SCHEMA = 2
MSE_FLOOR = 1e-12
METRIC_FIELDS = ('metric_schema', 'metric_version', 'sse_rgb', 'n_elements',
                 'mse_rgb', 'valid', 'mask_id', 'mask_hash', 'image_md5',
                 'eval_event_id')
AGGREGATE_FIELDS = ('psnr_mean', 'psnr_median', 'psnr_pooled', 'n_valid_frames')


def rgb_error_tensors(image, gt, selector=None):
    """Return (per-image SSE, element count), accumulating in float64."""
    if image.shape != gt.shape or image.ndim not in (3, 4):
        raise ValueError('RGB tensors must have equal CHW or NCHW shapes')
    if image.shape[-3] != 3 or not image.is_floating_point() or not gt.is_floating_point():
        raise ValueError('expected float RGB tensors')
    image, gt = image.unsqueeze(0) if image.ndim == 3 else image, gt.unsqueeze(0) if gt.ndim == 3 else gt
    # Convert before subtraction as well as reduction: both entry points have
    # identical rounding for the same input, including float32 render tensors.
    errors = (image.double() - gt.double()).square()
    if selector is None:
        selector = torch.ones(image.shape[0:1] + image.shape[-2:],
                              dtype=torch.bool, device=image.device)
    else:
        selector = selector.to(device=image.device, dtype=torch.bool)
        if selector.ndim == 2:
            selector = selector.unsqueeze(0).expand(image.shape[0], -1, -1)
        if selector.shape != image.shape[0:1] + image.shape[-2:]:
            raise ValueError('pixel mask shape does not match RGB image')
    # masked_select avoids NaN * 0 in excluded pixels.
    sse = torch.stack([e[:, m].sum() for e, m in zip(errors, selector)])
    counts = selector.flatten(1).sum(1) * 3
    return sse, counts


def rgb_psnr(image, gt, selector=None):
    """Per-image PSNR as Nx1; empty/invalid domains yield NaN, equality 120 dB."""
    sse, counts = rgb_error_tensors(image, gt, selector)
    mse = sse / counts.clamp_min(1)
    result = -10.0 * torch.log10(mse.clamp_min(MSE_FLOOR))
    valid = (counts > 0) & torch.isfinite(sse)
    return torch.where(valid, result, torch.full_like(result, float('nan'))).unsqueeze(1)


def metric_record(image, gt, selector=None, *, mask_id='full', image_md5='', eval_event_id=None):
    """Sufficient statistics and provenance for one CHW image/domain."""
    if image.ndim != 3:
        raise ValueError('metric_record requires one CHW image')
    sse, counts = rgb_error_tensors(image, gt, selector)
    n, total = int(counts.item()), float(sse.item())
    valid = n > 0 and math.isfinite(total)
    mse = total / n if valid else float('nan')
    if selector is None:
        payload = ('full:%dx%d' % tuple(image.shape[-2:])).encode()
    else:
        mask = selector.detach().to(device='cpu', dtype=torch.uint8).contiguous()
        payload = str(tuple(mask.shape)).encode() + mask.numpy().tobytes()
    return {'metric_schema': METRIC_SCHEMA, 'metric_version': METRIC_VERSION,
            'sse_rgb': total, 'n_elements': n, 'mse_rgb': mse, 'valid': valid,
            'psnr': -10 * math.log10(max(mse, MSE_FLOOR)) if valid else float('nan'),
            'mask_id': mask_id, 'mask_hash': hashlib.sha256(payload).hexdigest(),
            'image_md5': image_md5, 'eval_event_id': eval_event_id or uuid.uuid4().hex}


def aggregate_records(records, *, mask_id='full', eval_event_id=None):
    """Keep mean/median of per-frame dB separate from pooled SSE PSNR."""
    records = list(records)
    good = [r for r in records if r['valid'] and math.isfinite(r['psnr'])]
    total = sum(r['sse_rgb'] for r in good)
    n = sum(r['n_elements'] for r in good)
    mse = total / n if n else float('nan')
    vals = [r['psnr'] for r in good]
    pooled = -10 * math.log10(max(mse, MSE_FLOOR)) if n else float('nan')
    return {'metric_schema': METRIC_SCHEMA, 'metric_version': METRIC_VERSION,
            'sse_rgb': total, 'n_elements': n, 'mse_rgb': mse,
            'valid': bool(records) and len(good) == len(records),
            'mask_id': mask_id,
            'mask_hash': hashlib.sha256('|'.join(r['mask_hash'] for r in records).encode()).hexdigest(),
            'image_md5': '', 'eval_event_id': eval_event_id or uuid.uuid4().hex,
            'psnr_mean': statistics.mean(vals) if vals else float('nan'),
            'psnr_median': statistics.median(vals) if vals else float('nan'),
            'psnr_pooled': pooled, 'n_valid_frames': len(good)}


def ensure_csv_schema(path, fields):
    """Never append new metrics beneath an old header or mix contract versions."""
    if os.path.exists(path) and os.path.getsize(path):
        with open(path, newline='') as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != list(fields):
                raise ValueError('CSV schema mismatch; use a new output file: %s' % path)
            first = next(reader, None)
            if first and 'metric_version' in fields and first.get('metric_version') != METRIC_VERSION:
                raise ValueError('metric version mismatch; use a new output file: %s' % path)
