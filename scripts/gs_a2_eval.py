#!/usr/bin/env python3
"""GS-A2 endpoint evaluation: full-image AND static-background metrics.

Renders each arm's terminal checkpoint on the frozen fixed40 set and the frozen
last-segment-98 train set (Q4 identity convention).  For every image it reports
PSNR/SSIM on the full frame and on the *background only*, where the person
region comes from the frozen prepare-stage detection cache (same boxes the
masked loss used) dilated by 11 px -- never from the GS map.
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
FROZEN = WORKTREE / 'output/s6/gs_budget_b1/inputs/frozen_eval_manifest.json'
FIXED40 = (WORKTREE / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
           'fixed40_eval_manifest.json')
MASK_DILATE_PX = 5  # box dilation; the PNG masks already carry an 11x11 kernel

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
    sse = sum(float(r[sse_key]) for r in rows if r[n_key])
    count = sum(int(r[n_key]) for r in rows if r[n_key])
    return dict(
        n=len(rows),
        mean=statistics.mean([float(r[key]) for r in rows
                              if r[key] is not None and math.isfinite(float(r[key]))]) if rows else None,
        median=statistics.median([float(r[key]) for r in rows
                                  if r[key] is not None and math.isfinite(float(r[key]))]) if rows else None,
        p10=_percentile([float(r[key]) for r in rows
                         if r[key] is not None and math.isfinite(float(r[key]))], 0.10),
        pooled=(-10.0 * math.log10(max(sse / count, 1e-12)) if count else None))


def _ssim_agg(rows, key):
    vals = [float(r[key]) for r in rows
            if r[key] is not None and math.isfinite(float(r[key]))]
    return dict(n=len(vals),
                mean=statistics.mean(vals) if vals else None,
                median=statistics.median(vals) if vals else None,
                p10=_percentile(vals, 0.10))


def _masked_ssim(a, b, background):
    """SSIM map (gaussian 11x11, sigma 1.5) averaged over background pixels.

    The map is computed with valid convolution, so only interior windows whose
    every pixel is background contribute; the result cannot be inflated by the
    excluded person pixels.
    """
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
    smap = ((2 * mu1 * mu2 + c1) * (2 * s12 + c2)) / \
           ((mu1 ** 2 + mu2 ** 2 + c1) * (s1 + s2 + c2))
    inner = background[5:-5, 5:-5].to(smap.device)
    if not bool(inner.any()):
        return None
    return float(smap[0][:, inner].mean())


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


def _decision_for(decisions, md5, source_time):
    cands = [d for d in decisions if d.get('camera_image_md5') == md5]
    if not cands:
        return None
    return min(cands, key=lambda d: abs(float(d.get('camera_header_ts') or 0)
                                        - float(source_time)))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--run-id', default='a2_c')
    parser.add_argument('--tag', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--fixed-ordinals', default='',
                        help='Comma list of fixed40 ordinals (C worst5). When set, '
                             'this is a figures-only pass: only these frames are '
                             'rendered and saved; no CSV/summary is written and no '
                             'metric is recomputed.')
    parser.add_argument('--fixed-out', default='',
                        help='Output directory for the figures-only pass.')
    parser.add_argument('--compose-fixed', default='',
                        help='CPU-only: compose rows + contact sheet from an '
                             'already rendered fixed_c_worst5 directory.')
    args = parser.parse_args(argv)
    if args.compose_fixed:
        return compose_fixed_sheet(args.compose_fixed)

    import torch
    import cv2
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from utils import terminal_eval as te
    from utils.loss_utils import ssim as project_ssim
    from utils.rgb_metrics import metric_record
    from gs_q1_render_quality import _args_defaults, _pipe
    from gs_q4_render_all import _camera_from_entry

    attempt = Path(args.attempt).resolve()
    run_dir = attempt / args.run_id
    result_path = attempt / 'run_result.json'
    run_result = json.loads(result_path.read_text()) if result_path.is_file() else {}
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
    if args.fixed_ordinals:
        return _run_fixed_ordinals(args, fixed_manifest, fixed_cams,
                                   gaussians, pipe, background_rgb, render,
                                   cv2, torch, np)
    rows = []

    def score(split, entry, cam, person_mask, ordinal):
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background_rgb, scaling_modifier=1.0)
        rendered = torch.clamp(rets['render'], 0.0, 1.0)
        gt = torch.clamp(cam.original_image.to(rendered.device), 0.0, 1.0)
        img = rendered.unsqueeze(0)
        gtv = gt.unsqueeze(0)
        bg = ~torch.as_tensor(person_mask, device=rendered.device)
        rec_full = metric_record(rendered, gt, None, mask_id='full',
                                 image_md5=entry['image_md5'])
        rec_bg = metric_record(rendered, gt, bg, mask_id='background',
                               image_md5=entry['image_md5'])
        ssim_full = float(project_ssim(img, gtv).item())
        ssim_bg = _masked_ssim(rendered, gt,
                               torch.as_tensor(person_mask,
                                               device=rendered.device).logical_not())
        total = int(person_mask.size)
        row = dict(
            tag=args.tag, split=split, ordinal=int(ordinal),
            q4_uid=int(entry['q4_uid']), image_md5=entry['image_md5'],
            source_progress_sec=float(entry.get(
                'source_progress_sec', entry.get('rgb_progress_sec', 0.0))),
            source_time=float(entry.get('source_time',
                                        entry.get('header_time_sec', 0.0))),
            person_px=int(person_mask.sum()),
            background_px=int(total - int(person_mask.sum())),
            person_frac=float(person_mask.sum()) / float(total),
            psnr_full=float(rec_full['psnr']),
            sse_full=float(rec_full['sse_rgb']),
            n_full=int(rec_full['n_elements']),
            psnr_bg=float(rec_bg['psnr']),
            sse_bg=float(rec_bg['sse_rgb']),
            n_bg=int(rec_bg['n_elements']),
            ssim_full=ssim_full, ssim_bg=ssim_bg)
        if split == 'last_train':
            d = _decision_for(decisions, entry['image_md5'],
                              entry['source_time'])
            row['run_decision'] = d.get('decision') if d else 'not_seen'
            row['run_reason'] = d.get('reason', '') if d else ''
            row['run_accepted'] = bool(d and d.get('decision') == 'accepted')
        rows.append(row)
        return rendered, gt


    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    panels = []
    started = None
    import time
    started = time.time()
    for entry, cam in zip(fixed_manifest['cameras'], fixed_cams):
        ordinal = int(entry['ordinal'])
        png = EVAL_MASKS / ('person_masks_%02d.png' % ordinal)
        if png.is_file():
            person = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE) > 0
        else:
            person = _boxes_to_person_mask(
                detection_map.get(entry['image_md5']),
                int(entry['height']), int(entry['width']))
        rendered, gt = score('fixed40', dict(entry, q4_uid=entry['ordinal']),
                             cam, person, ordinal)
        panels.append((ordinal, entry['image_md5'], rendered, gt, person))

    for entry in frozen['last_train']:
        cam_entry = dict(entry)
        cam_entry['uid'] = int(entry['q4_uid'])
        cam_entry['split'] = 'train'
        cam = _camera_from_entry(cam_entry, device='cuda')
        person = _boxes_to_person_mask(detection_map.get(entry['image_md5']),
                                       int(entry['height']), int(entry['width']))
        score('last_train', entry, cam, person, -1)


    fields = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with open(out / 'per_image.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k) for k in fields})

    def summarize(selected):
        return dict(
            n=len(selected),
            full=dict(psnr=_agg_psnr(selected, 'psnr_full', 'sse_full', 'n_full'),
                      ssim=_ssim_agg(selected, 'ssim_full')),
            background=dict(psnr=_agg_psnr(selected, 'psnr_bg', 'sse_bg', 'n_bg'),
                            ssim=_ssim_agg(selected, 'ssim_bg')),
            person_frac_mean=statistics.mean([r['person_frac'] for r in selected])
            if selected else None)

    fixed_rows = [r for r in rows if r['split'] == 'fixed40']
    train_rows = [r for r in rows if r['split'] == 'last_train']
    bins = {'105_115': (105.0, 115.0), '115_125': (115.0, 125.0),
            '125_140': (125.0, 140.0)}
    summary = dict(
        schema='gs-a2-endpoint-eval-v1', tag=args.tag, arm=args.tag,
        attempt=str(attempt), run_id=args.run_id,
        run_status=run_result.get('status'),
        checkpoint=dict(path=str(ckpts[0]), iteration=int(iteration),
                        n_gaussians=int(gaussians.get_xyz.shape[0])),
        mask_contract=('background = NOT person; person boxes from the frozen '
                       'prepare/semantic_detections.json cache dilated 11 px; '
                       'fixed40 uses the prepare eval PNGs'),
        fixed40=summarize(fixed_rows),
        last_train=summarize(train_rows),
        last_train_by_progress={name: summarize(
            [r for r in train_rows if lo <= r['source_progress_sec'] < hi])
            for name, (lo, hi) in bins.items()},
        last_train_by_decision={
            'accepted': summarize([r for r in train_rows if r.get('run_accepted')]),
            'rejected': summarize([r for r in train_rows
                                   if not r.get('run_accepted')])},
        elapsed_sec=time.time() - started)
    (out / 'summary.json').write_text(json.dumps(summary, indent=2,
                                                 sort_keys=True) + '\n')


    # panels for the fixed40 extremes (same ordinals reused by every arm)
    fig_dir = out / 'figures'
    fig_dir.mkdir(exist_ok=True)
    ordered = sorted(panels, key=lambda p: next(
        r['psnr_bg'] for r in fixed_rows if r['split'] == 'fixed40'
        and r['ordinal'] == p[0]))
    picks = ordered[:5] + ordered[-3:]
    for ordinal, md5, rendered, gt, person in picks:
        base = (gt.permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
        rend = (rendered.permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
        diff = np.abs(base.astype(np.int16) - rend.astype(np.int16)).astype(np.uint8)
        ov = base.copy()
        ov[person] = (0.35 * ov[person] + 0.65 * np.array(
            [255, 0, 0], dtype=np.float64)[None, :]).astype(np.uint8)
        panel = np.concatenate([base, rend, diff, ov], axis=1)
        from PIL import Image
        Image.fromarray(panel).save(
            fig_dir / ('fixed40_%02d_%s.jpg' % (ordinal, md5[:8])))
    print(json.dumps(dict(tag=args.tag, fixed40=summary['fixed40']['full'],
                          fixed40_bg=summary['fixed40']['background'],
                          last_train=summary['last_train']['full'],
                          last_train_bg=summary['last_train']['background']),
                     indent=2))
    return 0




def _run_fixed_ordinals(args, manifest, cams, gaussians, pipe, background_rgb,
                        render, cv2, torch, np):
    """Figures-only pass: render the fixed cross-arm ordinals for THIS arm.

    Reuses the arm's existing terminal checkpoint, frozen cameras and
    prepare-stage person masks.  Writes per-frame PNGs plus a timing JSON;
    never touches per_image.csv / summary.json and never re-selects ordinals.
    """
    import time
    from PIL import Image
    out = Path(args.fixed_out or (Path(args.out_dir) / 'fixed_c_worst5'))
    out.mkdir(parents=True, exist_ok=True)
    wanted = [int(x) for x in str(args.fixed_ordinals).split(',') if x.strip()]
    by_ord = {int(e['ordinal']): (e, c) for e, c in zip(manifest['cameras'], cams)}
    identity = {}
    for ordinal in wanted:
        entry, cam = by_ord[ordinal]
        identity[str(ordinal)] = entry['image_md5']
        png = EVAL_MASKS / ('person_masks_%02d.png' % ordinal)
        if png.is_file():
            person = cv2.imread(str(png), cv2.IMREAD_GRAYSCALE) > 0
        else:
            person = _boxes_to_person_mask(
                None, int(entry['height']), int(entry['width']))
        t0 = time.perf_counter()
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background_rgb,
                          scaling_modifier=1.0)
        torch.cuda.synchronize()
        render_sec = time.perf_counter() - t0
        rendered = torch.clamp(rets['render'], 0.0, 1.0)
        gt = torch.clamp(cam.original_image.to(rendered.device), 0.0, 1.0)
        base = (gt.permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
        rend = (rendered.permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
        diff = np.abs(base.astype(np.int16) - rend.astype(np.int16)).astype(np.uint8)
        overlay = base.copy()
        overlay[person] = (0.35 * overlay[person] + 0.65 * np.array(
            [255, 0, 0], dtype=np.float64)[None, :]).astype(np.uint8)
        Image.fromarray(base).save(out / ('ord%02d_gt.png' % ordinal))
        Image.fromarray(rend).save(out / ('ord%02d_%s.png' % (ordinal, args.tag)))
        Image.fromarray(diff).save(
            out / ('ord%02d_%s_diff.png' % (ordinal, args.tag)))
        Image.fromarray(overlay).save(
            out / ('ord%02d_personoverlay.png' % ordinal))
        (out / ('ord%02d_%s_render_sec.json' % (ordinal, args.tag))).write_text(
            json.dumps(dict(ordinal=ordinal, tag=args.tag, render_sec=render_sec,
                            checkpoint=str(args.attempt)), indent=1))
    arm_total = sum(json.loads(p.read_text())['render_sec']
                    for p in out.glob('ord*_%s_render_sec.json' % args.tag))
    (out / ('timing_%s.json' % args.tag)).write_text(json.dumps(dict(
        tag=args.tag, attempt=str(args.attempt),
        checkpoint=str(sorted((Path(args.attempt) / args.run_id /
                               'terminal_checkpoint').glob('*.pth'))[0]),
        n_renders=len(wanted), render_sec_total=arm_total,
        render_sec_mean=arm_total / len(wanted) if wanted else None),
        indent=2, sort_keys=True) + '\n')
    (out / 'identity.json').write_text(
        json.dumps(dict(ordinals=wanted, image_md5=identity,
                        note='C fixed worst5 by box-excluded PSNR; selected from '
                             'existing per_image.csv, not from this render'),
                   indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(tag=args.tag, ordinals=wanted, out=str(out))))
    return 0



def compose_fixed_sheet(out_dir, arms=('C', 'S', 'M', 'MF')):
    """CPU-only: build per-ordinal rows and one contact sheet from saved PNGs."""
    from PIL import Image, ImageDraw
    out = Path(out_dir)
    ident = json.loads((out / 'identity.json').read_text())
    ordinals = ident['ordinals']
    rows = []
    for ordinal in ordinals:
        cells = [('GT', out / ('ord%02d_gt.png' % ordinal))]
        for arm in arms:
            cells.append((arm, out / ('ord%02d_%s.png' % (ordinal, arm))))
        cells.append(('|GT-MF|', out / ('ord%02d_MF_diff.png' % ordinal)))
        cells.append(('person box', out / ('ord%02d_personoverlay.png' % ordinal)))
        imgs = [Image.open(p).convert('RGB') for _, p in cells]
        w, h = imgs[0].size
        label_h = 14
        row = Image.new('RGB', (w * len(imgs), h + label_h), (255, 255, 255))
        draw = ImageDraw.Draw(row)
        for i, ((label, _), img) in enumerate(zip(cells, imgs)):
            row.paste(img, (i * w, label_h))
            draw.text((i * w + 3, 1), label, fill=(0, 0, 0))
        draw.text((3, label_h + 2), 'ord %02d  md5 %s'
                  % (ordinal, ident['image_md5'][str(ordinal)][:8]),
                  fill=(255, 255, 255))
        rows.append(row)
        row.save(out / ('row_ord%02d.jpg' % ordinal), quality=95)
    w = max(r.width for r in rows)
    h = sum(r.height for r in rows)
    sheet = Image.new('RGB', (w, h), (255, 255, 255))
    y = 0
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height
    sheet.save(out / 'contact_sheet_fixed_c_worst5.jpg', quality=95)
    manifest = dict(schema='gs-a2-fixed-c-worst5-v1',
                    selection='C fixed40 worst5 by box-excluded PSNR from the '
                              'existing results/C/per_image.csv (not reselected)',
                    ordinals=ordinals, image_md5=ident['image_md5'],
                    arms=list(arms),
                    per_arm={arm: json.loads((out / ('timing_%s.json' % arm)).read_text())
                             for arm in arms},
                    total_render_sec=sum(
                        json.loads((out / ('timing_%s.json' % arm)).read_text())
                        ['render_sec_total'] for arm in arms),
                    note='figures-only complement; existing metrics unchanged')
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2,
                                                  sort_keys=True) + '\n')
    print(json.dumps({k: v for k, v in manifest.items() if k != 'per_arm'},
                     indent=2)[:600])
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
