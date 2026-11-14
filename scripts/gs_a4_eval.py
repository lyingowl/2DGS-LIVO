#!/usr/bin/env python3
"""GS-A4 endpoint evaluation over the frozen A2 40/98 identities.

For every rendered image it writes:
  * full-frame and background (person-box-outside) PSNR/SSE/n,
  * the A2/A3 *legacy* center-only background SSIM (unchanged operator),
  * the *strict* background SSIM where every 11x11 window must lie in the
    frozen background domain (background eroded by 5 px, valid-11 centres),
  * person-domain pooled inputs, and saved RGB/GT/mask PNGs.

Person-16 is a frozen identity list: the A2 fixed40 images whose frozen
person mask has person_px>0.  It is read from the A2 result CSV and never
re-selected from this round's renders or scores.
"""
import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np

WORKTREE = Path('/home/zcyf/Project/2d-gaussian-splatting')
A2_ROOT = WORKTREE / 'output/stage_sota/gs_a2'
A2_SOURCE = A2_ROOT / 'source/repo'
DET_TEMPLATE = A2_ROOT / 'prepare/semantic_detections.json'
EVAL_MASKS = A2_ROOT / 'prepare/eval_masks'
A2_RESULTS = A2_ROOT / 'results'
FROZEN = WORKTREE / 'output/s6/gs_budget_b1/inputs/frozen_eval_manifest.json'
FIXED40 = (WORKTREE / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
           'fixed40_eval_manifest.json')

sys.path[:0] = [str(A2_SOURCE), str(A2_SOURCE / 'scripts'), str(WORKTREE),
                str(WORKTREE / 'scripts')]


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


def _agg_psnr(rows, key, sse_key, n_key):
    vals = [float(r[key]) for r in rows
            if r[key] is not None and math.isfinite(float(r[key]))]
    sse = sum(float(r[sse_key]) for r in rows if int(r[n_key]))
    count = sum(int(r[n_key]) for r in rows if int(r[n_key]))
    return dict(n=len(vals),
                mean=statistics.mean(vals) if vals else None,
                median=statistics.median(vals) if vals else None,
                p10=_percentile(vals, 0.10),
                pooled=(-10.0 * math.log10(max(sse / count, 1e-12))
                        if count else None))


def _agg_vals(rows, key):
    vals = [float(r[key]) for r in rows
            if r.get(key) is not None and math.isfinite(float(r[key]))]
    return dict(n=len(vals),
                mean=statistics.mean(vals) if vals else None,
                median=statistics.median(vals) if vals else None,
                p10=_percentile(vals, 0.10))


def _ssim_map(a, b):
    import torch
    import torch.nn.functional as F
    coords = torch.arange(11, dtype=torch.float32, device=a.device) - 5
    window = torch.exp(-(coords ** 2) / (2 * 1.5 ** 2))
    window = (window / window.sum()).to(a.device)
    kern = (window[:, None] * window[None, :])[None, None]
    kern = kern.repeat(a.shape[0], 1, 1, 1)
    a4 = a.unsqueeze(0)
    b4 = b.unsqueeze(0)
    mu1 = F.conv2d(a4, kern, groups=a.shape[0])
    mu2 = F.conv2d(b4, kern, groups=a.shape[0])
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    s1 = F.conv2d(a4 * a4, kern, groups=a.shape[0]) - mu1 ** 2
    s2 = F.conv2d(b4 * b4, kern, groups=a.shape[0]) - mu2 ** 2
    s12 = F.conv2d(a4 * b4, kern, groups=a.shape[0]) - mu1 * mu2
    return ((2 * mu1 * mu2 + c1) * (2 * s12 + c2)) / \
           ((mu1 ** 2 + mu2 ** 2 + c1) * (s1 + s2 + c2))


def _ssim_protocols(a, b, background, torch):
    """Legacy (A2/A3) centre-only and strict whole-window background SSIM."""
    smap = _ssim_map(a, b)[0]
    legacy_inner = background[5:-5, 5:-5].to(smap.device)
    legacy = (float(smap[:, legacy_inner].mean())
              if bool(legacy_inner.any()) else None)
    strict_bg = _erode(background, 5)
    strict_inner = strict_bg[5:-5, 5:-5].to(smap.device)
    strict = (float(smap[:, strict_inner].mean())
              if bool(strict_inner.any()) else None)
    return legacy, strict, int(legacy_inner.sum()), int(strict_inner.sum())


def _erode(mask, radius):
    import cv2
    m = mask.detach().cpu().numpy().astype(np.uint8)
    k = 2 * int(radius) + 1
    out = cv2.erode(m, np.ones((k, k), np.uint8), iterations=1)
    import torch
    return torch.as_tensor(out > 0, device=mask.device)


def _boxes_to_person_mask(boxes, height, width):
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


def _person16_identity():
    """Frozen A2 fixed40 identities with person_px>0 (never re-selected)."""
    ids = {}
    if not A2_RESULTS.is_dir():
        return ids
    for path in sorted(A2_RESULTS.glob('*/per_image.csv')):
        with open(path) as fh:
            for row in csv.DictReader(fh):
                if row.get('split') != 'fixed40':
                    continue
                if int(float(row.get('person_px') or 0)) > 0:
                    ids.setdefault(int(row['ordinal']),
                                   row['image_md5'])
        if ids:
            break
    return ids


def _decision_for(decisions, md5, source_time):
    cands = [d for d in decisions if d.get('camera_image_md5') == md5]
    if not cands:
        return None
    return min(cands, key=lambda d: abs(float(d.get('camera_header_ts') or 0)
                                        - float(source_time)))


def _read_decisions(path):
    out = []
    if not Path(path).is_file():
        return out
    for line in open(path):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if 'decision' in row:
            out.append(row)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--run-id', default='a4_m0')
    parser.add_argument('--tag', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--fixed-ordinals', default='')
    parser.add_argument('--fixed-out', default='')
    parser.add_argument('--max-last-train', type=int, default=0)
    args = parser.parse_args(argv)

    import time
    import torch
    import cv2
    from PIL import Image
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from utils import terminal_eval as te
    from utils.loss_utils import ssim as project_ssim
    from utils.rgb_metrics import metric_record
    from gs_q1_render_quality import _args_defaults, _pipe
    from gs_q4_render_all import _camera_from_entry

    attempt = Path(args.attempt).resolve()
    run_dir = attempt / args.run_id
    ckpts = sorted((run_dir / 'terminal_checkpoint').glob('*.pth'))
    if len(ckpts) != 1:
        raise SystemExit('expected one terminal checkpoint, got %s' % ckpts)
    model_args, iteration = torch.load(str(ckpts[0]), map_location='cuda',
                                      weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    background_rgb = torch.zeros(3, device='cuda')
    detection_map = json.loads(DET_TEMPLATE.read_text())['detections']
    frozen = json.loads(FROZEN.read_text())
    decisions = _read_decisions(run_dir / 'pair_live.jsonl')
    fixed_manifest = te.load_manifest(str(FIXED40), verify_images=True)
    fixed_cams = te.build_cameras(fixed_manifest, device='cuda')
    person16 = _person16_identity()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    imgdir = out / 'images'
    imgdir.mkdir(exist_ok=True)
    rows = []
    started = time.time()

    def score(split, entry, cam, person_mask, ordinal):
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background_rgb,
                          scaling_modifier=1.0)
        rendered = torch.clamp(rets['render'], 0.0, 1.0)
        gt = torch.clamp(cam.original_image.to(rendered.device), 0.0, 1.0)
        bg = ~torch.as_tensor(person_mask, device=rendered.device)
        rec_full = metric_record(rendered, gt, None, mask_id='full',
                                 image_md5=entry['image_md5'])
        rec_bg = metric_record(rendered, gt, bg, mask_id='background',
                               image_md5=entry['image_md5'])
        rec_person = metric_record(rendered, gt, ~bg, mask_id='person',
                                   image_md5=entry['image_md5'])
        ssim_full = float(project_ssim(rendered.unsqueeze(0),
                                       gt.unsqueeze(0)).item())
        legacy, strict, legacy_n, strict_n = _ssim_protocols(
            rendered, gt, bg, torch)
        row = dict(
            tag=args.tag, split=split, ordinal=int(ordinal),
            image_md5=entry['image_md5'],
            source_progress_sec=float(entry.get(
                'source_progress_sec', entry.get('rgb_progress_sec', 0.0))),
            source_time=float(entry.get('source_time',
                                        entry.get('header_time_sec', 0.0))),
            person_px=int(person_mask.sum()),
            background_px=int(person_mask.size - int(person_mask.sum())),
            legacy_ssim_px=legacy_n, strict_ssim_px=strict_n,
            psnr_full=float(rec_full['psnr']), sse_full=float(rec_full['sse_rgb']),
            n_full=int(rec_full['n_elements']),
            psnr_bg=float(rec_bg['psnr']), sse_bg=float(rec_bg['sse_rgb']),
            n_bg=int(rec_bg['n_elements']),
            psnr_person=float(rec_person['psnr']),
            sse_person=float(rec_person['sse_rgb']),
            n_person=int(rec_person['n_elements']),
            ssim_full=ssim_full, ssim_bg_legacy=legacy, ssim_bg_strict=strict,
            person16=bool(int(ordinal) in person16))
        if split == 'last_train':
            d = _decision_for(decisions, entry['image_md5'],
                              entry['source_time'])
            row['run_decision'] = d.get('decision') if d else 'not_seen'
            row['run_reason'] = d.get('reason', '') if d else ''
        rows.append(row)
        return rendered, gt, person_mask

    def save_images(prefix, rendered, gt, person):
        rend = (rendered.permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
        base = (gt.permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
        diff = np.abs(base.astype(np.int16) - rend.astype(np.int16)).astype(np.uint8)
        Image.fromarray(rend).save(imgdir / ('%s_render.png' % prefix))
        Image.fromarray(base).save(imgdir / ('%s_gt.png' % prefix))
        Image.fromarray((person.astype(np.uint8) * 255)).save(
            imgdir / ('%s_personmask.png' % prefix))
        Image.fromarray(diff).save(imgdir / ('%s_diff.png' % prefix))

    # fixed 40
    for entry, cam in zip(fixed_manifest['cameras'], fixed_cams):
        ordinal = int(entry['ordinal'])
        png = EVAL_MASKS / ('person_masks_%02d.png' % ordinal)
        if png.is_file():
            person = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE) > 0
        else:
            person = _boxes_to_person_mask(
                detection_map.get(entry['image_md5']),
                int(entry['height']), int(entry['width']))
        rendered, gt, person = score('fixed40', entry, cam, person, ordinal)
        save_images('fixed_%02d' % ordinal, rendered, gt, person)

    # last 98 train frames
    last_train = frozen['last_train']
    if args.max_last_train:
        last_train = last_train[-int(args.max_last_train):]
    for entry in last_train:
        cam_entry = dict(entry)
        cam_entry['uid'] = int(entry['q4_uid'])
        cam_entry['split'] = 'train'
        cam = _camera_from_entry(cam_entry, device='cuda')
        person = _boxes_to_person_mask(detection_map.get(entry['image_md5']),
                                       int(entry['height']), int(entry['width']))
        rendered, gt, person = score('last_train', entry, cam, person,
                                     int(entry['q4_uid']))
        save_images('last_%05d' % int(entry['q4_uid']), rendered, gt, person)

    fields = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with open(out / 'per_image.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    def summarize(selected):
        return dict(
            n=len(selected),
            full=dict(psnr=_agg_psnr(selected, 'psnr_full', 'sse_full', 'n_full'),
                      ssim=_agg_vals(selected, 'ssim_full')),
            background=dict(
                psnr=_agg_psnr(selected, 'psnr_bg', 'sse_bg', 'n_bg'),
                ssim_legacy=_agg_vals(selected, 'ssim_bg_legacy'),
                ssim_strict=_agg_vals(selected, 'ssim_bg_strict')),
            person=dict(psnr=_agg_psnr(selected, 'psnr_person', 'sse_person',
                                       'n_person')),
            legacy_ssim_px_mean=(statistics.mean(
                [r['legacy_ssim_px'] for r in selected]) if selected else None),
            strict_ssim_px_mean=(statistics.mean(
                [r['strict_ssim_px'] for r in selected]) if selected else None),
            person_frac_mean=(statistics.mean(
                [r['person_px'] / max(1, r['person_px'] + r['background_px'])
                 for r in selected]) if selected else None))

    fixed_rows = [r for r in rows if r['split'] == 'fixed40']
    train_rows = [r for r in rows if r['split'] == 'last_train']
    bins = {'105_115': (105.0, 115.0), '115_125': (115.0, 125.0),
            '125_140': (125.0, 140.0),
            'last_28s': (112.0, 140.0)}
    summary = dict(
        schema='gs-a4-endpoint-eval-v1', tag=args.tag, arm=args.tag,
        attempt=str(attempt), run_id=args.run_id,
        checkpoint=dict(path=str(ckpts[0]), iteration=int(iteration),
                        n_gaussians=int(gaussians.get_xyz.shape[0])),
        mask_contract=('background = NOT(dilate11 person boxes) from the frozen '
                       'prepare detection cache / eval PNGs; legacy SSIM = A2/A3 '
                       'centre-only; strict SSIM = background eroded 5 px so the '
                       'whole 11x11 window is outside the person domain'),
        person16_ordinals=sorted(person16),
        person16_identity_md5={str(k): v for k, v in sorted(person16.items())},
        fixed40=summarize(fixed_rows),
        fixed40_person16=summarize([r for r in fixed_rows if r['person16']]),
        last_train=summarize(train_rows),
        last_train_person16=summarize(
            [r for r in train_rows if r['person16']]),
        last_train_by_progress={name: summarize(
            [r for r in train_rows
             if lo <= r['source_progress_sec'] < hi or
             (hi == 140.0 and r['source_progress_sec'] >= lo)])
            for name, (lo, hi) in bins.items()},
        elapsed_sec=time.time() - started)
    (out / 'summary.json').write_text(json.dumps(summary, indent=2,
                                                 sort_keys=True) + '\n')
    print(json.dumps(dict(tag=args.tag,
                          fixed40_full=summary['fixed40']['full'],
                          fixed40_bg=summary['fixed40']['background'],
                          person16_bg=summary['fixed40_person16']['background'],
                          last98_bg=summary['last_train']['background']),
                     indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
