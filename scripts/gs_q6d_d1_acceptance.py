#!/usr/bin/env python3
"""GS-Q6-D1: one forward pass on the original human-40 acceptance pack.

Protocol
--------
* frozen S4 terminal checkpoint ``terminal_002359.pth`` (sha256 0bf04911...);
* original 40-frame human pack under ``docs/stage6/s6_r3q1_acceptance_pack``;
* original camera identity/pose from the same-bag replay
  (``output/s6/r3q0_ctl001/replay/keyframes``), verified pixel-identical to
  the pack PNGs;
* original r3q1c three-column formula from
  ``utils/prequential_eval.evaluate_render_metrics``:
  per-frame PSNR on full / static (0) / dynamic (1) pixels, unknown (2)
  excluded, then the same median/mean/p10 aggregate.

The old r3q1c numbers were *prequential* first-selection evaluations from a
different 5000-iteration run.  This script renders the frozen S4 terminal map
instead, so the comparison is same-pack/same-formula but not same-time-protocol.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import statistics
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

EXPECTED_CHECKPOINT_SHA256 = (
    '0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521')
EXPECTED_ITERATION = 2359
EXPECTED_N_GAUSSIANS = 68476
EXPECTED_HUMAN = 40


def _utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _md5_uint8(arr):
    return hashlib.md5(np.ascontiguousarray(arr, dtype=np.uint8).tobytes()).hexdigest()


def _load_rgb(path):
    with Image.open(path) as image:
        return np.asarray(image.convert('RGB'), dtype=np.uint8)


def _load_mask(path):
    with Image.open(path) as image:
        arr = np.asarray(image.convert('L'), dtype=np.uint8)
    values = set(int(v) for v in np.unique(arr).tolist())
    if not values.issubset({0, 1, 2}):
        raise SystemExit('mask %s has invalid values %s' % (path, sorted(values)))
    return arr


def _median(values):
    return statistics.median(values) if values else None


def _p10(values):
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    pos = 0.1 * (len(vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] * (1 - (pos - lo)) + vals[hi] * (pos - lo)


def _agg(rows, psnr_key, sse_key, n_key, n_pixels_key):
    values = [float(r[psnr_key]) for r in rows
              if r.get(psnr_key) not in ('', None) and math.isfinite(float(r[psnr_key]))]
    sse_values = [float(r[sse_key]) for r in rows
                  if r.get(sse_key) not in ('', None)
                  and math.isfinite(float(r[sse_key]))]
    sse = sum(sse_values) if sse_values else None
    n_values = [int(r[n_key]) for r in rows if r.get(n_key) not in ('', None)]
    n = sum(n_values) if n_values else None
    n_pix = sum(int(r[n_pixels_key]) for r in rows if r.get(n_pixels_key) not in ('', None))
    mse = (sse / n) if (sse is not None and n) else None
    return {
        'n_frames_valid': len(values),
        'psnr_mean': statistics.mean(values) if values else None,
        'psnr_median': _median(values),
        'psnr_p10': _p10(values),
        'psnr_min': min(values) if values else None,
        'psnr_max': max(values) if values else None,
        'sse_rgb': sse,
        'n_elements': n,
        'n_pixels': n_pix,
        'mse_rgb': mse,
        'psnr_pooled': (-10.0 * math.log10(max(mse, 1e-12))) if mse is not None else None,
    }


def _old_rows(path):
    rows = [r for r in csv.DictReader(open(path))
            if str(r.get('mask_found', '0')) == '1']
    return rows


def _delta_stats(new_rows, old_rows):
    old = {int(r['uid']): r for r in old_rows}
    out = {}
    for dom in ('full', 'static', 'dynamic'):
        values, better, worse, equal = [], 0, 0, 0
        for r in new_rows:
            uid = int(r['uid'])
            old_value = old[uid].get('psnr_' + dom)
            new_value = r.get('psnr_' + dom)
            if old_value in ('', None) or new_value in ('', None):
                continue
            try:
                old_f, new_f = float(old_value), float(new_value)
            except (TypeError, ValueError):
                continue
            if not (math.isfinite(old_f) and math.isfinite(new_f)):
                continue
            dv = new_f - old_f
            values.append(dv)
            if dv > 1e-6:
                better += 1
            elif dv < -1e-6:
                worse += 1
            else:
                equal += 1
        out[dom] = {
            'n_pairs': len(values),
            'delta_mean': statistics.mean(values) if values else None,
            'delta_median': _median(values),
            'delta_p10': _p10(values),
            'delta_min': min(values) if values else None,
            'delta_max': max(values) if values else None,
            'improved': better, 'declined': worse, 'equal': equal,
        }
    return out


def _entry_from_pack(row, pack_dir, keyframe):
    uid = int(row['uid'])
    png = pack_dir / row['png_path']
    rgb = _load_rgb(png)
    md5 = _md5_uint8(rgb)
    # ``png_sha256`` is the file hash; the pixel md5 is checked against the
    # replay keyframe in the dry run.
    return dict(
        uid=uid, split='human', image_path=str(png), image_md5=md5,
        source_time=float(keyframe['ts']), source_progress_sec=0.0,
        w2c=np.asarray(keyframe['pose'], dtype=np.float64).tolist(),
        fx=float(keyframe['fx']), fy=float(keyframe['fy']),
        cx=float(keyframe['cx']), cy=float(keyframe['cy']),
        width=int(rgb.shape[1]), height=int(rgb.shape[0]),
    )


def keyframe_md5(keyframe):
    return _md5_uint8(np.asarray(keyframe['image'], dtype=np.uint8))


def _dry_run(args, out_dir):
    checkpoint = Path(args.checkpoint)
    ckpt_sha = _sha256_file(checkpoint)
    if ckpt_sha != EXPECTED_CHECKPOINT_SHA256:
        raise SystemExit('checkpoint sha256 mismatch: %s' % ckpt_sha)
    import torch
    model_args, iteration = torch.load(str(checkpoint), map_location='cpu',
                                       weights_only=False)
    if int(iteration) != EXPECTED_ITERATION or int(model_args[1].shape[0]) != EXPECTED_N_GAUSSIANS:
        raise SystemExit('checkpoint identity mismatch')
    pack_dir = Path(args.acceptance_pack)
    rows = list(csv.DictReader(open(pack_dir / 'frames_manifest.csv')))
    if len(rows) != EXPECTED_HUMAN:
        raise SystemExit('human pack is not 40 frames')
    problems = []
    for row in rows:
        uid = int(row['uid'])
        keyfile = Path(args.replay_dir) / 'keyframes' / ('%06d.npz' % uid)
        if not keyfile.is_file():
            problems.append(dict(uid=uid, reason='keyframe missing'))
            continue
        keyframe = np.load(keyfile, allow_pickle=True)
        rgb = _load_rgb(pack_dir / row['png_path'])
        if _md5_uint8(rgb) != keyframe_md5(keyframe):
            problems.append(dict(uid=uid, reason='pack/replay pixels differ'))
        mask_path = pack_dir / 'masks' / ('kf%06d.png' % uid)
        if not mask_path.is_file():
            problems.append(dict(uid=uid, reason='mask missing'))
            continue
        mask = _load_mask(mask_path)
        if mask.shape != rgb.shape[:2]:
            problems.append(dict(uid=uid, reason='mask shape mismatch'))
        pose = np.asarray(keyframe['pose'], dtype=np.float64)
        if pose.shape != (4, 4) or not np.isfinite(pose).all():
            problems.append(dict(uid=uid, reason='invalid pose'))
    old_status = {}
    for spec in args.old_run:
        label, path = spec.split('=', 1)
        old = _old_rows(path)
        old_status[label] = dict(
            path=path, n_masked=len(old),
            uids=[int(r['uid']) for r in old],
            iterations=[int(r['iteration']) for r in old],
            mask_sources=sorted({r.get('mask_source', '') for r in old}),
            run_ids=sorted({r.get('run_id', '') for r in old}),
        )
    report = dict(
        schema='gs-q6d-d1-dry-run-v1', generated_utc=_utc_now(),
        checkpoint=dict(path=str(checkpoint), sha256=ckpt_sha,
                        iteration=int(iteration), n_gaussians=int(model_args[1].shape[0])),
        human_pack=dict(path=str(pack_dir), n=len(rows),
                        uids=[int(r['uid']) for r in rows]),
        replay_dir=str(Path(args.replay_dir).resolve()),
        old_runs=old_status, problems=problems, ok=not problems,
    )
    (out_dir / 'dry_run.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if not problems else 2


def _render_all(args, out_dir):
    import torch
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from utils.prequential_eval import evaluate_render_metrics
    from gs_q1_render_quality import _args_defaults, _pipe
    from gs_q4_render_all import _camera_from_entry

    checkpoint = Path(args.checkpoint)
    ckpt_sha = _sha256_file(checkpoint)
    if ckpt_sha != EXPECTED_CHECKPOINT_SHA256:
        raise SystemExit('checkpoint sha256 mismatch: %s' % ckpt_sha)
    ckpt = torch.load(str(checkpoint), map_location='cuda', weights_only=False)
    model_args, checkpoint_iteration = ckpt
    if int(checkpoint_iteration) != EXPECTED_ITERATION:
        raise SystemExit('checkpoint iteration mismatch')
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    if int(gaussians.active_sh_degree) != 2:
        raise SystemExit('active SH is not 2')
    before_digest = _tensor_digest(gaussians)
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')

    pack_dir = Path(args.acceptance_pack)
    rows = list(csv.DictReader(open(pack_dir / 'frames_manifest.csv')))
    out_rows = []
    images_dir = out_dir / 'images'
    images_dir.mkdir(exist_ok=True)
    started = time.time()
    for row in rows:
        uid = int(row['uid'])
        keyframe = np.load(Path(args.replay_dir) / 'keyframes' / ('%06d.npz' % uid),
                           allow_pickle=True)
        entry = _entry_from_pack(row, pack_dir, keyframe)
        cam = _camera_from_entry(entry, device='cuda')
        mask = _load_mask(pack_dir / 'masks' / ('kf%06d.png' % uid))
        t0 = time.time()
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            rendered = rets['render']
            gt = cam.original_image.to(rendered.device)
            metrics = evaluate_render_metrics(
                rendered, gt, mask_np=mask,
                mask_source='r3q1_acceptance_pack')
        rec = dict(
            uid=uid, ts=float(keyframe['ts']), image_md5=entry['image_md5'],
            mask_sha256=hashlib.sha256(mask.tobytes()).hexdigest(),
            n_static_pixels=int(metrics['n_static_pixels']),
            n_dynamic_pixels=int(metrics['n_dynamic_pixels']),
            n_unknown_pixels=int(metrics['n_unknown_pixels']),
            n_total_pixels=int(metrics['n_total_pixels']),
            full_sse_rgb=float(metrics['sse_rgb']),
            full_n_elements=int(metrics['n_elements']),
            full_mse_rgb=float(metrics['mse_rgb']),
            psnr_full=float(metrics['psnr_full']),
            static_sse_rgb=float(metrics.get('static_sse_rgb', float('nan'))),
            static_n_elements=int(metrics.get('static_n_elements', 0)),
            static_mse_rgb=float(metrics.get('static_mse_rgb', float('nan'))),
            psnr_static=metrics.get('psnr_static'),
            dynamic_sse_rgb=float(metrics.get('dynamic_sse_rgb', float('nan'))),
            dynamic_n_elements=int(metrics.get('dynamic_n_elements', 0)),
            dynamic_mse_rgb=float(metrics.get('dynamic_mse_rgb', float('nan'))),
            psnr_dynamic=metrics.get('psnr_dynamic'),
            render_ms=float((time.time() - t0) * 1000.0),
            n_gaussians=int(gaussians.get_xyz.shape[0]),
        )
        # Keep only a few small comparison panels: worst full PSNR after sort.
        out_rows.append(rec)
        tag = 'human_%06d_%s' % (uid, entry['image_md5'][:8])
        if args.save_images:
            gt_np = (gt.clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
            r_np = (rendered.clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
            canvas = np.concatenate([gt_np, np.full((gt_np.shape[0], 4, 3), 255, np.uint8), r_np], axis=1)
            Image.fromarray(canvas).save(images_dir / (tag + '_gt_render.png'))
    after_digest = _tensor_digest(gaussians)

    fields = list(out_rows[0].keys())
    with open(out_dir / 'per_image.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(out_rows)

    agg = {
        'full': _agg(out_rows, 'psnr_full', 'full_sse_rgb', 'full_n_elements', 'n_total_pixels'),
        'static': _agg(out_rows, 'psnr_static', 'static_sse_rgb', 'static_n_elements', 'n_static_pixels'),
        'dynamic': _agg(out_rows, 'psnr_dynamic', 'dynamic_sse_rgb', 'dynamic_n_elements', 'n_dynamic_pixels'),
        'pixel_counts': {
            'n_static': sum(r['n_static_pixels'] for r in out_rows),
            'n_dynamic': sum(r['n_dynamic_pixels'] for r in out_rows),
            'n_unknown': sum(r['n_unknown_pixels'] for r in out_rows),
            'n_total': sum(r['n_total_pixels'] for r in out_rows),
        },
    }
    agg['pixel_ratios'] = {
        'static': agg['pixel_counts']['n_static'] / agg['pixel_counts']['n_total'],
        'dynamic': agg['pixel_counts']['n_dynamic'] / agg['pixel_counts']['n_total'],
        'unknown': agg['pixel_counts']['n_unknown'] / agg['pixel_counts']['n_total'],
    }

    comparisons = {}
    old_meta = {}
    for spec in args.old_run:
        label, path = spec.split('=', 1)
        old = _old_rows(path)
        old_meta[label] = dict(
            path=path, n_masked=len(old),
            iterations=[int(r['iteration']) for r in old],
            iteration_min=min(int(r['iteration']) for r in old),
            iteration_max=max(int(r['iteration']) for r in old),
            run_ids=sorted({r.get('run_id', '') for r in old}),
            mask_sources=sorted({r.get('mask_source', '') for r in old}),
            protocol='prequential first-selection evaluation (old r3q1c run); NOT endpoint render',
        )
        comparisons[label] = {
            'delta': _delta_stats(out_rows, old),
            'old_aggregate': {
                'full': _agg(old, 'psnr_full', 'sse_rgb', 'n_elements', 'n_total_pixels'),
                'static': _agg(old, 'psnr_static', 'static_sse_rgb', 'static_n_elements', 'n_static_pixels'),
                'dynamic': _agg(old, 'psnr_dynamic', 'dynamic_sse_rgb', 'dynamic_n_elements', 'n_dynamic_pixels'),
            },
        }

    summary = dict(
        schema='gs-q6d-d1-v1', generated_utc=_utc_now(),
        checkpoint=dict(path=str(checkpoint), sha256=ckpt_sha,
                        iteration=int(checkpoint_iteration),
                        n_gaussians=int(gaussians.get_xyz.shape[0]),
                        active_sh_degree=int(gaussians.active_sh_degree)),
        human_pack=dict(path=str(pack_dir.resolve()), n=len(rows),
                        uids=[int(r['uid']) for r in rows]),
        replay_dir=str(Path(args.replay_dir).resolve()),
        metric=dict(
            module='utils.prequential_eval.evaluate_render_metrics',
            formula='PSNR=-10*log10(max(SSE/n_elements,1e-12)); image and GT clamped to [0,1]',
            domains='full=all pixels; static=mask 0; dynamic=mask 1; unknown=mask 2 excluded',
            aggregate='per-frame mean/median/p10/min/max plus pooled SSE/n_elements PSNR',
        ),
        new_aggregate=agg,
        old_runs=old_meta,
        comparisons=comparisons,
        model_digest_before=before_digest,
        model_digest_after=after_digest,
        model_unchanged=before_digest['combined_sha256'] == after_digest['combined_sha256'],
        elapsed_sec=time.time() - started,
        limitations=[
            'old r3q1c values are prequential first-selection evaluations from a different 5000-iteration run, not endpoint renders of this checkpoint',
            'same pack/formula/identity/pose, but not same training run or time protocol',
            '12/40 human frames are exact S4 train identities; 20 share uid but are different frames; 8 are absent from S4 train; not a strict held-out set',
        ],
    )
    (out_dir / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    print(json.dumps(summary, indent=2, sort_keys=True))
    return summary


def _tensor_digest(gaussians):
    names = ('_xyz', '_features_dc', '_features_rest', '_scaling', '_rotation', '_opacity')
    combined = hashlib.sha256()
    out = {}
    for name in names:
        tensor = getattr(gaussians, name).detach().to(device='cpu', copy=True).contiguous()
        value = hashlib.sha256(tensor.numpy().tobytes()).hexdigest()
        out[name] = value
        combined.update(value.encode())
        del tensor
    out['active_sh_degree'] = int(gaussians.active_sh_degree)
    out['n_gaussians'] = int(gaussians.get_xyz.shape[0])
    combined.update(str(out['active_sh_degree']).encode())
    combined.update(str(out['n_gaussians']).encode())
    out['combined_sha256'] = combined.hexdigest()
    return out


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--checkpoint', default=str(
        ROOT / 'output/s6/gs_service_s4/main/package/attempts/'
               'attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth'))
    parser.add_argument('--acceptance-pack',
                        default=str(ROOT / 'docs/stage6/s6_r3q1_acceptance_pack'))
    parser.add_argument('--replay-dir',
                        default=str(ROOT / 'output/s6/r3q0_ctl001/replay'))
    parser.add_argument('--old-run', action='append', default=None)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--save-images', action='store_true')
    args = parser.parse_args(argv)
    if args.old_run is None:
        args.old_run = [
            'human_s0=' + str(ROOT / 'output/s6/r3q1c_human_s0/prequential_eval.csv'),
            'human_s1=' + str(ROOT / 'output/s6/r3q1c_human_s1/prequential_eval.csv'),
        ]
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.dry_run:
        return _dry_run(args, out_dir)
    _render_all(args, out_dir)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
