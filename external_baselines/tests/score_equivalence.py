#!/usr/bin/env python3
"""CPU-gate check 4: thin scorer is numerically identical to frozen OFF-Q1.

Runs with the project root first on sys.path (never with the official 3DGS
repo first), loads the frozen ``off_q1_eval.py`` helpers by AST extraction
(so no 2DGS CUDA import is needed), and compares per-image and group metrics
on deterministic fake RGB.
"""
from __future__ import annotations

import ast
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np
import torch
import cv2

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT))

from utils.rgb_metrics import metric_record  # noqa: E402
from utils.loss_utils import ssim as project_ssim  # noqa: E402
from external_baselines import common  # noqa: E402
from external_baselines import score_renders as ours  # noqa: E402

FROZEN = common.OFF_Q1 / 'source' / 'repo' / 'scripts' / 'off_q1_eval.py'
NAMES = ('ssim_map', 'erode', 'ssim_protocols', 'boxes_to_person_mask',
         'percentile', 'agg_psnr', 'agg_vals', 'summarize')

TOL = 1e-6


def load_frozen_namespace():
    tree = ast.parse(FROZEN.read_text())
    segments = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in NAMES:
            segments[node.name] = ast.get_source_segment(FROZEN.read_text(), node)
    missing = [n for n in NAMES if n not in segments]
    if missing:
        raise SystemExit('missing frozen functions: %r' % missing)
    ns = {
        'torch': torch,
        'np': np,
        'cv2': cv2,
        'math': math,
        'statistics': statistics,
        'metric_record': metric_record,
        'project_ssim': project_ssim,
    }
    for name in NAMES:
        exec(compile(segments[name], str(FROZEN), 'exec'), ns)
    return ns


def q1_score(rendered, gt, person, entry):
    ns = load_frozen_namespace()
    bg = ~person
    rec_full = metric_record(rendered, gt, None, mask_id='full',
                             image_md5=entry.get('image_md5', ''))
    rec_bg = metric_record(rendered, gt, bg, mask_id='background',
                           image_md5=entry.get('image_md5', ''))
    rec_person = metric_record(rendered, gt, person, mask_id='person',
                               image_md5=entry.get('image_md5', ''))
    legacy, strict, legacy_n, strict_n = ns['ssim_protocols'](rendered, gt, bg)
    return dict(
        psnr_full=float(rec_full['psnr']),
        sse_full=float(rec_full['sse_rgb']),
        n_full=int(rec_full['n_elements']),
        psnr_bg=float(rec_bg['psnr']),
        sse_bg=float(rec_bg['sse_rgb']),
        n_bg=int(rec_bg['n_elements']),
        psnr_person=float(rec_person['psnr']),
        sse_person=float(rec_person['sse_rgb']),
        n_person=int(rec_person['n_elements']),
        ssim_full=float(project_ssim(rendered.unsqueeze(0), gt.unsqueeze(0)).item()),
        ssim_bg_legacy=legacy,
        ssim_bg_strict=strict,
        legacy_ssim_px=legacy_n,
        strict_ssim_px=strict_n,
        person_px=int(person.sum()),
        background_px=int(person.numel() - int(person.sum())),
    )


def main(argv=None):
    torch.manual_seed(20261110)
    rows_q1 = []
    rows_ours = []
    fields = ('psnr_full', 'sse_full', 'n_full', 'psnr_bg', 'sse_bg', 'n_bg',
              'psnr_person', 'sse_person', 'n_person', 'ssim_full',
              'ssim_bg_legacy', 'ssim_bg_strict', 'legacy_ssim_px',
              'strict_ssim_px', 'person_px', 'background_px')
    for ordinal in range(40):
        rendered = torch.clamp(torch.rand(3, 240, 320) * 0.8 + 0.1, 0.0, 1.0)
        gt = torch.clamp(torch.rand(3, 240, 320), 0.0, 1.0)
        person = np.zeros((240, 320), dtype=bool)
        x0 = 10 + (ordinal * 7) % 120
        y0 = 5 + (ordinal * 5) % 80
        person[y0:y0 + 40 + (ordinal % 30), x0:x0 + 30 + (ordinal % 25)] = True
        entry = {'record_index': ordinal, 'image_md5': 'fake%02d' % ordinal,
                 'source_time': float(ordinal)}
        a = q1_score(rendered, gt, torch.as_tensor(person), entry)
        b = ours.score_image_arrays(rendered, gt, person, entry, 'fixed40', ordinal, 30000)
        rows_q1.append(dict(a, node=30000, split='fixed40', ordinal=ordinal,
                            person16=ordinal in common.PERSON16))
        rows_ours.append(b)

    diffs = {}
    max_diff = 0.0
    for key in fields:
        for a, b in zip(rows_q1, rows_ours):
            va, vb = a[key], b[key]
            if va is None or vb is None:
                continue
            d = abs(float(va) - float(vb))
            diffs[key] = max(diffs.get(key, 0.0), d)
            max_diff = max(max_diff, d)

    ns = load_frozen_namespace()
    q1_summary = ns['summarize'](rows_q1)
    our_summary = ours.summarize(rows_ours)
    summary_diffs = {}
    for group in ('full', 'background', 'person'):
        if group == 'person':
            pairs = [('psnr', q1_summary[group]['psnr'], our_summary[group]['psnr'])]
        else:
            pairs = [('psnr', q1_summary[group]['psnr'], our_summary[group]['psnr'])]
            if group == 'background':
                pairs.append(('ssim_legacy', q1_summary[group]['ssim_legacy'], our_summary[group]['ssim_legacy']))
                pairs.append(('ssim_strict', q1_summary[group]['ssim_strict'], our_summary[group]['ssim_strict']))
        for name, aa, bb in pairs:
            for stat in ('mean', 'median', 'pooled', 'n'):
                if stat in aa:
                    d = abs(float(aa[stat]) - float(bb[stat]))
                    summary_diffs['%s.%s.%s' % (group, name, stat)] = d
                    max_diff = max(max_diff, d)
    if 'ssim' in q1_summary['full']:
        for stat in ('mean', 'median', 'p10'):
            d = abs(float(q1_summary['full']['ssim'][stat]) - float(our_summary['full']['ssim'][stat]))
            summary_diffs['full.ssim.%s' % stat] = d
            max_diff = max(max_diff, d)

    result = {
        'schema': 'ext-g1-score-equivalence-v1',
        'frozen_file': str(FROZEN),
        'images': 40,
        'tolerance': TOL,
        'per_image_max_abs': max_diff,
        'per_image_diffs': diffs,
        'group_diffs': summary_diffs,
        'pass': bool(max_diff < TOL),
    }
    out = common.EXT_ROOT / 'cpu_gate' / 'score_equivalence.json'
    common.write_json(out, result)
    print(json.dumps({'pass': result['pass'], 'max_abs': max_diff, 'out': str(out)}, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
