#!/usr/bin/env python3
"""Thin, Q1-equivalent RGB scoring for EXT-G1 renders.

The image-level functions below are verbatim copies of the frozen OFF-Q1
``off_q1_eval.py`` helpers (``ssim_map``, ``erode``, ``ssim_protocols``,
``boxes_to_person_mask``, ``percentile``, ``agg_psnr``, ``agg_vals``,
``summarize``).  The shared sufficient-statistics routine
``utils.rgb_metrics.metric_record`` is imported directly from the project.

A separate CPU-gate test loads the same functions from the frozen Q1 file and
compares per-image outputs on deterministic fake RGB to <1e-6.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np
import torch

from external_baselines import common

# Make the project's shared metric modules importable.  This module is never
# imported by the official-3DGS renderer, so project ``utils`` and official
# ``utils`` do not collide.
if str(common.ROOT) not in sys.path:
    sys.path.insert(0, str(common.ROOT))
from utils.rgb_metrics import metric_record  # noqa: E402
from utils.loss_utils import ssim as project_ssim  # noqa: E402

PERSON16 = common.PERSON16
DET_PATH = common.ROOT / 'output/stage_sota/gs_a2/prepare/semantic_detections.json'
MASK_DIR = common.ROOT / 'output/stage_sota/gs_a2/prepare/eval_masks'


def utc_now():
    import time
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


# ---------------------------------------------------------------------------
# Verbatim OFF-Q1 metric helpers
# ---------------------------------------------------------------------------


def ssim_map(a, b):
    import torch.nn.functional as F
    coords = torch.arange(11, dtype=torch.float32, device=a.device) - 5
    window = torch.exp(-(coords ** 2) / (2 * 1.5 ** 2))
    window = (window / window.sum()).to(a.device)
    kern = (window[:, None] * window[None, :])[None, None]
    kern = kern.repeat(a.shape[0], 1, 1, 1)
    a4, b4 = a.unsqueeze(0), b.unsqueeze(0)
    mu1 = F.conv2d(a4, kern, groups=a.shape[0])
    mu2 = F.conv2d(b4, kern, groups=a.shape[0])
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    s1 = F.conv2d(a4 * a4, kern, groups=a.shape[0]) - mu1 ** 2
    s2 = F.conv2d(b4 * b4, kern, groups=a.shape[0]) - mu2 ** 2
    s12 = F.conv2d(a4 * b4, kern, groups=a.shape[0]) - mu1 * mu2
    return ((2 * mu1 * mu2 + c1) * (2 * s12 + c2)) / \
           ((mu1 ** 2 + mu2 ** 2 + c1) * (s1 + s2 + c2))


def erode(mask, radius):
    import cv2
    m = mask.detach().cpu().numpy().astype(np.uint8)
    k = 2 * int(radius) + 1
    out = cv2.erode(m, np.ones((k, k), np.uint8), iterations=1)
    return torch.as_tensor(out > 0, device=mask.device)


def ssim_protocols(a, b, background):
    smap = ssim_map(a, b)[0]
    legacy_inner = background[5:-5, 5:-5].to(smap.device)
    legacy = (float(smap[:, legacy_inner].mean())
              if bool(legacy_inner.any()) else None)
    strict_bg = erode(background, 5)
    strict_inner = strict_bg[5:-5, 5:-5].to(smap.device)
    strict = (float(smap[:, strict_inner].mean())
              if bool(strict_inner.any()) else None)
    return legacy, strict, int(legacy_inner.sum()), int(strict_inner.sum())


def boxes_to_person_mask(boxes, height, width):
    import cv2
    mask = np.zeros((height, width), dtype=np.uint8)
    for box in boxes or []:
        x0 = int(max(0, np.floor(float(box[0]))))
        y0 = int(max(0, np.floor(float(box[1]))))
        x1 = int(min(width - 1, np.ceil(float(box[2]))))
        y1 = int(min(height - 1, np.ceil(float(box[3]))))
        if x1 >= x0 and y1 >= y0:
            cv2.rectangle(mask, (x0, y0), (x1, y1), 1, -1)
    if mask.any():
        mask = cv2.dilate(mask, np.ones((11, 11), np.uint8), iterations=1)
    return mask.astype(bool)


def percentile(values, p):
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    pos = p * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def agg_psnr(rows, key, sse_key, n_key):
    vals = [float(r[key]) for r in rows
            if r[key] is not None and math.isfinite(float(r[key]))]
    sse = sum(float(r[sse_key]) for r in rows if int(r[n_key]))
    count = sum(int(r[n_key]) for r in rows if int(r[n_key]))
    return dict(
        n=len(vals),
        mean=statistics.mean(vals) if vals else None,
        median=statistics.median(vals) if vals else None,
        p10=percentile(vals, 0.10),
        pooled=(-10.0 * math.log10(max(sse / count, 1e-12))
                if count else None),
    )


def agg_vals(rows, key):
    vals = [float(r[key]) for r in rows
            if r.get(key) is not None and math.isfinite(float(r[key]))]
    return dict(n=len(vals),
                mean=statistics.mean(vals) if vals else None,
                median=statistics.median(vals) if vals else None,
                p10=percentile(vals, 0.10))


def summarize(rows):
    return dict(
        n=len(rows),
        full=dict(psnr=agg_psnr(rows, 'psnr_full', 'sse_full', 'n_full'),
                  ssim=agg_vals(rows, 'ssim_full')),
        background=dict(
            psnr=agg_psnr(rows, 'psnr_bg', 'sse_bg', 'n_bg'),
            ssim_legacy=agg_vals(rows, 'ssim_bg_legacy'),
            ssim_strict=agg_vals(rows, 'ssim_bg_strict')),
        person=dict(psnr=agg_psnr(rows, 'psnr_person', 'sse_person', 'n_person')),
        legacy_ssim_px_mean=(statistics.mean(
            [r['legacy_ssim_px'] for r in rows]) if rows else None),
        strict_ssim_px_mean=(statistics.mean(
            [r['strict_ssim_px'] for r in rows]) if rows else None),
        person_frac_mean=(statistics.mean(
            [r['person_px'] / max(1, r['person_px'] + r['background_px'])
             for r in rows]) if rows else None),
    )


# ---------------------------------------------------------------------------
# Scoring of float render arrays
# ---------------------------------------------------------------------------


def score_image_arrays(rendered, gt, person, entry, split, ordinal, node):
    rendered = torch.clamp(torch.as_tensor(rendered, dtype=torch.float32), 0.0, 1.0)
    gt = torch.clamp(torch.as_tensor(gt, dtype=torch.float32), 0.0, 1.0)
    person_t = torch.as_tensor(person, dtype=torch.bool)
    bg = ~person_t
    rec_full = metric_record(rendered, gt, None, mask_id='full',
                             image_md5=entry.get('image_md5', ''))
    rec_bg = metric_record(rendered, gt, bg, mask_id='background',
                           image_md5=entry.get('image_md5', ''))
    rec_person = metric_record(rendered, gt, person_t, mask_id='person',
                               image_md5=entry.get('image_md5', ''))
    legacy, strict, legacy_n, strict_n = ssim_protocols(rendered, gt, bg)
    return dict(
        node=int(node),
        split=split,
        ordinal=int(ordinal),
        record_index=int(entry['record_index']),
        image_md5=entry.get('image_md5', ''),
        source_time=float(entry.get('source_time', 0.0)),
        person_px=int(person_t.sum()),
        background_px=int(person_t.numel() - int(person_t.sum())),
        legacy_ssim_px=legacy_n,
        strict_ssim_px=strict_n,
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
        person16=bool(int(ordinal) in PERSON16) if split == 'fixed40' else None,
    )


def load_rgb(path):
    from PIL import Image
    with Image.open(str(path)) as image:
        arr = np.asarray(image.convert('RGB'), dtype=np.float32) / 255.0
    return torch.from_numpy(np.ascontiguousarray(arr)).permute(2, 0, 1).contiguous()


def load_fixed_masks():
    import cv2
    masks = {}
    for ordinal in range(40):
        path = MASK_DIR / ('person_masks_%02d.png' % ordinal)
        mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if mask is None or mask.shape != (240, 320):
            raise SystemExit('bad fixed40 person mask: %s' % path)
        masks[ordinal] = mask > 0
    return masks


def load_fit_masks(fit_entries):
    detections = common.load_json(DET_PATH)['detections']
    return [boxes_to_person_mask(detections.get(e.get('image_md5')),
                                 int(e['height']), int(e['width']))
            for e in fit_entries]


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def _delta_rows(ext_rows, q1_rows, key, split=None, node=None):
    q1 = {(int(r['node']), r['split'], int(r['ordinal'])): r for r in q1_rows}
    ext = {(int(r['node']), r['split'], int(r['ordinal'])): r for r in ext_rows}
    keys = sorted(set(ext) & set(q1))
    if split is not None:
        keys = [k for k in keys if k[1] == split]
    if node is not None:
        keys = [k for k in keys if k[0] == int(node)]
    per = []
    for k in keys:
        a = ext[k].get(key)
        b = q1[k].get(key)
        if a is None or b is None:
            continue
        a, b = float(a), float(b)
        if not (math.isfinite(a) and math.isfinite(b)):
            continue
        per.append({'node': k[0], 'split': k[1], 'ordinal': k[2],
                    'ext': a, 'q1': b, 'delta': a - b})
    d = [r['delta'] for r in per]
    if not d:
        return {'n': 0}
    return {
        'n': len(d),
        'mean': statistics.mean(d),
        'median': statistics.median(d),
        'wins': sum(1 for v in d if v > 0),
        'losses': sum(1 for v in d if v < 0),
        'ties': sum(1 for v in d if v == 0),
        'min': min(d),
        'max': max(d),
    }


def read_csv(path):
    with open(path, newline='') as stream:
        return list(csv.DictReader(stream))


def main(argv=None):
    parser = argparse.ArgumentParser(description='Score EXT-G1 renders with Q1-equivalent metrics')
    parser.add_argument('--eval-root', default=str(common.EVAL_ROOT))
    parser.add_argument('--nodes', nargs='+', type=int, default=[5000, 10000, 20000, 30000])
    parser.add_argument('--q1-eval', default=str(common.OFF_Q1 / 'eval'))
    args = parser.parse_args(argv)

    eval_root = Path(args.eval_root)
    fixed = common.fixed40_manifest()
    fit = common.fit40_manifest()
    fixed_masks = load_fixed_masks()
    fit_masks = load_fit_masks(fit)

    all_rows = []
    node_summaries = []
    for node in args.nodes:
        node_dir = eval_root / 'renders' / ('node_%06d' % node)
        if not node_dir.is_dir():
            raise SystemExit('missing node render dir: %s' % node_dir)
        node_rows = []
        for split, entries, masks, prefix in (
                ('fixed40', fixed, fixed_masks, 'fixed'),
                ('fit40', fit, fit_masks, 'fit')):
            for idx, entry in enumerate(entries):
                ordinal = int(entry['ordinal'])
                person = masks[ordinal] if split == 'fixed40' else masks[idx]
                rendered = torch.from_numpy(np.load(node_dir / ('%s_%02d_render.npy' % (prefix, ordinal))))
                gt = load_rgb(common.entry_image_path(entry))
                row = score_image_arrays(rendered, gt, person, entry, split, ordinal, node)
                node_rows.append(row)
                all_rows.append(row)
        fixed_rows = [r for r in node_rows if r['split'] == 'fixed40']
        fit_rows = [r for r in node_rows if r['split'] == 'fit40']
        node_summaries.append({
            'iteration': node,
            'fixed40': summarize(fixed_rows),
            'fixed40_person16': summarize([r for r in fixed_rows if r['person16']]),
            'fixed40_remaining24_unseen_person': summarize([r for r in fixed_rows if not r['person16']]),
            'fit40': summarize(fit_rows),
        })

    eval_root.mkdir(parents=True, exist_ok=True)
    fields = []
    for row in all_rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with open(eval_root / 'per_image.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)

    q1_dir = Path(args.q1_eval)
    q1_rows = read_csv(q1_dir / 'per_image.csv') if (q1_dir / 'per_image.csv').is_file() else []
    deltas = {}
    if q1_rows:
        deltas['per_image'] = {
            'psnr_full': _delta_rows(all_rows, q1_rows, 'psnr_full'),
            'psnr_bg': _delta_rows(all_rows, q1_rows, 'psnr_bg'),
            'ssim_bg_strict': _delta_rows(all_rows, q1_rows, 'ssim_bg_strict'),
            'ssim_full': _delta_rows(all_rows, q1_rows, 'ssim_full'),
        }
        deltas['by_split'] = {}
        for split in ('fixed40', 'fit40'):
            deltas['by_split'][split] = {
                'psnr_full': _delta_rows(all_rows, q1_rows, 'psnr_full', split=split),
                'psnr_bg': _delta_rows(all_rows, q1_rows, 'psnr_bg', split=split),
                'ssim_bg_strict': _delta_rows(all_rows, q1_rows, 'ssim_bg_strict', split=split),
                'ssim_full': _delta_rows(all_rows, q1_rows, 'ssim_full', split=split),
            }
        deltas['node_30000_by_split'] = {}
        for split in ('fixed40', 'fit40'):
            deltas['node_30000_by_split'][split] = {
                'psnr_full': _delta_rows(all_rows, q1_rows, 'psnr_full', split=split, node=30000),
                'psnr_bg': _delta_rows(all_rows, q1_rows, 'psnr_bg', split=split, node=30000),
                'ssim_bg_strict': _delta_rows(all_rows, q1_rows, 'ssim_bg_strict', split=split, node=30000),
                'ssim_full': _delta_rows(all_rows, q1_rows, 'ssim_full', split=split, node=30000),
            }
        q1_summary = common.load_json(q1_dir / 'summary.json')
        q1_nodes = {int(n['iteration']): n for n in q1_summary['nodes']}
        group_delta = []
        for node in node_summaries:
            qn = q1_nodes.get(int(node['iteration']))
            if not qn:
                continue
            group_delta.append({
                'iteration': int(node['iteration']),
                'fixed40_full_psnr_delta': node['fixed40']['full']['psnr']['mean'] - qn['fixed40']['full']['psnr']['mean'],
                'fixed40_bg_psnr_delta': node['fixed40']['background']['psnr']['mean'] - qn['fixed40']['background']['psnr']['mean'],
                'fixed40_strict_ssim_delta': node['fixed40']['background']['ssim_strict']['mean'] - qn['fixed40']['background']['ssim_strict']['mean'],
                'fixed40_legacy_ssim_delta': node['fixed40']['background']['ssim_legacy']['mean'] - qn['fixed40']['background']['ssim_legacy']['mean'],
                'fit40_full_psnr_delta': node['fit40']['full']['psnr']['mean'] - qn['fit40']['full']['psnr']['mean'],
                'fixed40_person16_full_psnr_delta': node['fixed40_person16']['full']['psnr']['mean'] - qn['fixed40_person16']['full']['psnr']['mean'],
                'fixed40_remaining24_full_psnr_delta': node['fixed40_remaining24_unseen_person']['full']['psnr']['mean'] - qn['fixed40_remaining24_unseen_person']['full']['psnr']['mean'],
            })
        deltas['group'] = group_delta

    summary = {
        'schema': 'ext-g1-eval-v1',
        'created_utc': utc_now(),
        'metric_version': 'rgb_sse_v1 / OFF-Q1 copied helpers',
        'protocol': {
            'nodes': list(args.nodes),
            'fixed40_count': len(fixed),
            'fit40_count': len(fit),
            'person16_ordinals': list(PERSON16),
            'background_definition': 'fixed40 background = NOT(frozen A2 person mask)',
            'ssim_legacy': 'A2/A3 centre-only background SSIM over the 11x11 valid map',
            'ssim_strict': 'background eroded 5 px so every 11x11 window lies outside the person domain',
            'fixed_poses': 'authoritative frozen ATS w2c; no optimisation',
            'fit40_is_train_subset': True,
            'no_test_selection': True,
            'shared_renders': 'Person16 and remaining24 reuse the same fixed40 renders',
        },
        'nodes': node_summaries,
        'delta_vs_off_q1': deltas,
    }
    common.write_json(eval_root / 'summary.json', summary)
    print(json.dumps({
        'out': str(eval_root / 'summary.json'),
        'nodes': [{
            'iteration': n['iteration'],
            'fixed40_full_psnr_mean': n['fixed40']['full']['psnr']['mean'],
            'fixed40_bg_psnr_mean': n['fixed40']['background']['psnr']['mean'],
            'fixed40_strict_ssim_mean': n['fixed40']['background']['ssim_strict']['mean'],
        } for n in node_summaries],
        'delta': deltas.get('per_image', {}),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
