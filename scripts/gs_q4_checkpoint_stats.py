#!/usr/bin/env python3
"""GS-Q4 read-only CPU characterization of the frozen terminal checkpoint.

Reproduces exactly the numbers reported in
``output/s6/gs_quality_q4/analysis/checkpoint_stats.json`` (GS-Q4 report §7).

It does **not** start GPU, CUDA, training, ROS or a renderer: it only loads the
saved ``.pth`` on CPU and summarizes tensors.  No parameter is mutated and no
optimizer state is touched.

Definitions (all values are scene units = metres unless stated otherwise):

* ``scale_axis_x`` / ``scale_axis_y`` -- ``exp(scaling[:, i])``, i.e. the two
  in-plane half-axes of each 2D surfel.  The distribution is taken over the
  68 476 surfels, one axis at a time.
* ``scale_mean_over_axes`` -- mean of ``exp(scaling)`` over both axes and all
  surfels.
* ``scale_area`` -- per-surfel product ``exp(sx) * exp(sy)`` in m^2.  This is a
  geometric disk-area proxy, **not** a rendered footprint.
* ``frac_scale_gt_0_5m`` / ``frac_scale_gt_2m`` -- fraction of surfels whose
  per-surfel mean axis ``(exp(sx) + exp(sy)) / 2`` exceeds the threshold.
* ``opacity`` -- ``sigmoid(opacity_raw)`` per surfel.
* ``max_radii2D_px`` -- the **historical running maximum** 2D radius recorded
  during training (``max_radii2D`` buffer), in pixels.  It is a training-time
  statistic and is **not** the current per-view footprint or contribution of a
  surfel.
* ``xyz_extent_m`` -- axis-aligned bounding-box extent of the centers.

Interpretation boundary: these are descriptive facts about the saved map.  They
do not by themselves establish a root cause for the low-frequency renders, and
no occlusion/contribution ablation was performed.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch

DEFAULT_CHECKPOINT = (
    'output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/'
    'ctl_s0/terminal_checkpoint/terminal_002359.pth'
)
EXPECTED_SHA256 = '0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521'

DEFINITION = (
    'Read-only CPU characterization of the frozen terminal checkpoint. No GPU, no '
    'training, no parameter mutation. Descriptive context for the low-frequency '
    '(hazy) renders only; not a root-cause attribution.'
)


def _np(tensor):
    return tensor if isinstance(tensor, np.ndarray) else tensor.detach().numpy()


def _quantiles(values):
    values = np.asarray(values, dtype=np.float64).ravel()
    return {
        'min': float(values.min()),
        'p10': float(np.percentile(values, 10)),
        'median': float(np.median(values)),
        'mean': float(values.mean()),
        'p90': float(np.percentile(values, 90)),
        'max': float(values.max()),
    }


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def collect(checkpoint_path):
    path = Path(checkpoint_path)
    sha = _sha256(path)
    if sha != EXPECTED_SHA256:
        raise SystemExit('checkpoint sha256 mismatch: %s != %s' % (sha, EXPECTED_SHA256))

    payload = torch.load(path, map_location='cpu', weights_only=False)
    fields = payload[0]
    iteration = int(payload[1])
    xyz = _np(fields[1])
    features_rest = _np(fields[3])
    scaling = _np(fields[4])
    opacity_raw = _np(fields[6])
    max_radii2d = _np(fields[7])

    scale = np.exp(scaling)
    opacity = 1.0 / (1.0 + np.exp(-opacity_raw.ravel()))
    per_surfel_mean_axis = scale.mean(axis=1)

    return {
        'schema': 'gs-q4-checkpoint-stats-v1',
        'definition': DEFINITION,
        'checkpoint': {
            'path': str(path),
            'sha256': sha,
            'iteration': iteration,
            'n_gaussians': int(xyz.shape[0]),
        },
        'sh_rest_shape': list(features_rest.shape),
        'scale_axis_x': _quantiles(scale[:, 0]),
        'scale_axis_y': _quantiles(scale[:, 1]),
        'scale_mean_over_axes': float(scale.mean()),
        'scale_area': _quantiles(scale[:, 0] * scale[:, 1]),
        'scale_max_global': float(scale.max()),
        'frac_scale_gt_0_5m': float((per_surfel_mean_axis > 0.5).mean()),
        'frac_scale_gt_2m': float((per_surfel_mean_axis > 2.0).mean()),
        'opacity': _quantiles(opacity),
        'frac_opacity_lt_0_5': float((opacity < 0.5).mean()),
        'xyz_extent_m': [float(v) for v in (xyz.max(axis=0) - xyz.min(axis=0))],
        'xyz_min': [float(v) for v in xyz.min(axis=0)],
        'xyz_max': [float(v) for v in xyz.max(axis=0)],
        'max_radii2D_px': _quantiles(max_radii2d),
        'frac_max_radii2D_gt_240': float((max_radii2d > 240).mean()),
        'frac_max_radii2D_gt_1000': float((max_radii2d > 1000).mean()),
        'generated_utc': None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkpoint', default=DEFAULT_CHECKPOINT)
    parser.add_argument('--out', default='')
    parser.add_argument('--generated-utc', default='')
    args = parser.parse_args()

    stats = collect(args.checkpoint)
    stats['generated_utc'] = args.generated_utc or datetime.now(timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')
    text = json.dumps(stats, indent=1) + '\n'
    if args.out:
        Path(args.out).write_text(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
