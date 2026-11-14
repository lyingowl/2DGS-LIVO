#!/usr/bin/env python3
"""GS-B2 offline endpoint evaluation on frozen fixed-40 + last-98 (tail-43 split).

Same frozen identity sets, Q4 image/metric formula, P1 intrinsics and terminal
checkpoint path as ``gs_b1_eval_render.py``.  Renders every selected image once,
reports the 125-140 s tail-43 subset separately, and (optionally) joins the
GS-B1 per-image table by ``image_md5 + source_time`` so the report can quote
B2-vs-B1 paired deltas.  No training and no online evaluation.
"""
import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

TAIL_RANGE = (125.0, 140.0)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _read_decisions(pair_live_path):
    out = []
    for line in open(pair_live_path):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if 'decision' not in row:
            continue
        out.append(dict(
            image_md5=row.get('camera_image_md5'),
            source_time=row.get('camera_header_ts'),
            decision=row.get('decision'),
            reason=row.get('reason'),
            split=row.get('split'),
            uid=row.get('uid'),
            rate_limit_cause=row.get('rate_limit_cause'),
            source_ts=row.get('source_ts'),
            last_accept_source_ts=row.get('last_accept_source_ts'),
        ))
    return out


def _decision_for(decisions, md5, source_time):
    candidates = [d for d in decisions if d['image_md5'] == md5]
    if not candidates:
        return None
    return min(candidates, key=lambda d: abs(float(d['source_time'] or 0) - float(source_time)))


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


def _agg(rows):
    vals = [float(r['psnr']) for r in rows if math.isfinite(float(r['psnr']))]
    ssim = [float(r['ssim']) for r in rows if math.isfinite(float(r['ssim']))]
    sse = sum(float(r['sse_rgb']) for r in rows)
    n = sum(int(r['n_elements']) for r in rows)
    return dict(n=len(rows), n_valid=len(vals),
                psnr_mean=statistics.mean(vals) if vals else None,
                psnr_median=statistics.median(vals) if vals else None,
                psnr_p10=_percentile(vals, 0.10),
                psnr_min=min(vals) if vals else None,
                psnr_max=max(vals) if vals else None,
                psnr_pooled=(-10.0 * math.log10(max(sse / n, 1e-12)) if n else None),
                ssim_mean=statistics.mean(ssim) if ssim else None)


def _paired(rows, base_key, psnr_delta_key, ssim_delta_key):
    ds = [float(r[psnr_delta_key]) for r in rows
          if r.get(base_key) not in (None, '', 'None')
          and r.get(psnr_delta_key) not in (None, '', 'None')]
    dss = [float(r[ssim_delta_key]) for r in rows
           if r.get(base_key) not in (None, '', 'None')
           and r.get(ssim_delta_key) not in (None, '', 'None')]
    return dict(n=len(ds),
                psnr_mean=statistics.mean(ds) if ds else None,
                psnr_median=statistics.median(ds) if ds else None,
                psnr_p10=_percentile(ds, 0.10),
                psnr_min=min(ds) if ds else None,
                psnr_max=max(ds) if ds else None,
                improved=sum(1 for v in ds if v > 1e-6),
                declined=sum(1 for v in ds if v < -1e-6),
                equal=sum(1 for v in ds if abs(v) <= 1e-6),
                ssim_mean_delta=statistics.mean(dss) if dss else None)


_NUMERIC_FIELDS = (
    'source_time', 'source_progress_sec', 'psnr', 'ssim', 'sse_rgb', 'mse_rgb',
    'q4_psnr', 'q4_ssim', 'q4_sse_rgb', 'delta_psnr', 'delta_ssim',
    'b1_psnr', 'b1_ssim', 'delta_psnr_vs_b1', 'delta_ssim_vs_b1',
)
_INT_FIELDS = ('ordinal', 'q4_uid', 'n_elements', 'q4_n_elements')


def _coerce_rows(rows):
    out = []
    for raw in rows:
        row = dict(raw)
        for key in _NUMERIC_FIELDS:
            if key in row:
                value = row[key]
                row[key] = (None if value in ('', 'None', None) else float(value))
        for key in _INT_FIELDS:
            if key in row:
                value = row[key]
                row[key] = (None if value in ('', 'None', None) else int(float(value)))
        if 'run_accepted' in row and isinstance(row['run_accepted'], str):
            row['run_accepted'] = row['run_accepted'].strip().lower() == 'true'
        out.append(row)
    return out


def _summarize_payload(rows, checkpoint_meta, frozen, run_id, attempt,
                       elapsed_sec, forward_counts):
    rows = _coerce_rows(rows)

    def summarize(selected):
        return dict(
            new=_agg(selected),
            q4=_agg([{**r, 'psnr': r['q4_psnr'], 'ssim': r['q4_ssim'],
                      'sse_rgb': r['q4_sse_rgb'], 'n_elements': r['q4_n_elements']}
                     for r in selected if r['q4_psnr'] is not None]),
            paired_vs_q4=_paired(selected, 'q4_psnr', 'delta_psnr', 'delta_ssim'),
            paired_vs_b1=_paired(selected, 'b1_psnr', 'delta_psnr_vs_b1',
                                 'delta_ssim_vs_b1'),
        )

    fixed_rows = [r for r in rows if r['split'] == 'fixed40']
    train_rows = [r for r in rows if r['split'] == 'last_train']
    tail_rows = [r for r in train_rows
                 if TAIL_RANGE[0] <= r['source_progress_sec'] < TAIL_RANGE[1]]
    bins = {'105_115': (105.0, 115.0), '115_125': (115.0, 125.0),
            '125_140': TAIL_RANGE}
    by_bin = {}
    for name, (lo, hi) in bins.items():
        by_bin[name] = summarize([r for r in train_rows
                                  if lo <= r['source_progress_sec'] < hi])
    by_decision = {}
    for name in ('accepted', 'rate_limit', 'low_motion', 'other', 'not_seen'):
        if name == 'accepted':
            selected = [r for r in train_rows if r['run_accepted']]
        elif name == 'not_seen':
            selected = [r for r in train_rows if r['run_decision'] == 'not_seen']
        elif name == 'other':
            selected = [r for r in train_rows if (not r['run_accepted'])
                        and r['run_decision'] != 'not_seen'
                        and r['run_reason'] not in ('rate_limit', 'low_motion')]
        else:
            selected = [r for r in train_rows if r['run_reason'] == name]
        by_decision[name] = summarize(selected)
    return dict(
        schema='gs-b2-endpoint-eval-v1',
        attempt=attempt, run_id=run_id,
        checkpoint=checkpoint_meta,
        frozen_counts=frozen['counts'],
        formula='Q4/terminal-eval metric_record + project_ssim; image and GT clamped [0,1]; '
                'P1 intrinsics from frozen manifests',
        forward_counts=forward_counts,
        fixed40=summarize(fixed_rows),
        last_train=summarize(train_rows),
        last_train_by_progress=by_bin,
        tail43=dict(range_sec=list(TAIL_RANGE), **summarize(tail_rows)),
        last_train_by_run_decision=by_decision,
        decision_counts={
            'accepted': len([r for r in train_rows if r['run_accepted']]),
            'rate_limit': len([r for r in train_rows if r['run_reason'] == 'rate_limit']),
            'low_motion': len([r for r in train_rows if r['run_reason'] == 'low_motion']),
            'other': len([r for r in train_rows if (not r['run_accepted'])
                          and r['run_decision'] != 'not_seen'
                          and r['run_reason'] not in ('rate_limit', 'low_motion')]),
            'not_seen': len([r for r in train_rows if r['run_decision'] == 'not_seen']),
        },
        elapsed_sec=elapsed_sec,
        note='Identity keys are image_md5 + source_time. run_frame_uid is run-local and '
             'is not used to join against Q4/B1 identities. B1 joins use the same keys.',
    )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempt', required=True)
    parser.add_argument('--run-id', default='b2_s0')
    parser.add_argument('--frozen', default=str(
        ROOT / 'output/s6/gs_budget_b1/inputs/frozen_eval_manifest.json'))
    parser.add_argument('--q4-per-camera', default=str(
        ROOT / 'output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/per_camera.csv'))
    parser.add_argument('--q4-subset', default=str(
        ROOT / 'output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/subset/subset_pairs.json'))
    parser.add_argument('--b1-per-image', default=str(
        ROOT / 'output/s6/gs_budget_b1/attempts/attempt_20261102T031158Z/endpoint_eval/per_image.csv'))
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--resummarize', action='store_true',
                        help='Rebuild summary.json from an existing per_image.csv; '
                             'no render is performed (used after an aggregate-only bug).')
    args = parser.parse_args(argv)

    attempt = Path(args.attempt).resolve()
    run_dir = attempt / args.run_id
    frozen = json.loads(Path(args.frozen).read_text())
    if args.resummarize:
        out = Path(args.out_dir)
        prior_path = out / 'summary.json'
        prior = json.loads(prior_path.read_text())
        prior_sha = _sha256(prior_path)
        rows = list(csv.DictReader(open(out / 'per_image.csv')))
        summary = _summarize_payload(rows, prior['checkpoint'], frozen, args.run_id,
                                     str(attempt), prior['elapsed_sec'],
                                     prior['forward_counts'])
        summary['resummarize'] = dict(
            note='paired_vs_b1 aggregate rebuilt from the existing per_image.csv '
                 'delta_psnr_vs_b1/delta_ssim_vs_b1 columns; no forward was repeated.',
            prior_summary_sha256=prior_sha,
            per_image_sha256=_sha256(out / 'per_image.csv'),
            rows=len(rows))
        prior_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
        print(json.dumps({k: summary[k] for k in ('fixed40', 'last_train', 'tail43')},
                         indent=2, sort_keys=True))
        return 0
    q4 = {(r['split'], int(r['uid'])): r for r in csv.DictReader(open(args.q4_per_camera))}
    decisions = _read_decisions(run_dir / 'pair_live.jsonl')
    b1 = None
    if args.b1_per_image and Path(args.b1_per_image).is_file():
        b1 = {}
        for r in csv.DictReader(open(args.b1_per_image)):
            b1[(r['split'], r['image_md5'], round(float(r['source_time']), 6))] = r

    import torch
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from utils import terminal_eval as te
    from utils.loss_utils import ssim as project_ssim
    from utils.rgb_metrics import metric_record
    from gs_q1_render_quality import _args_defaults, _pipe
    from gs_q4_render_all import _camera_from_entry

    ckpts = list((run_dir / 'terminal_checkpoint').glob('*.pth'))
    if len(ckpts) != 1:
        raise SystemExit('expected one terminal checkpoint, got %s' % ckpts)
    checkpoint = ckpts[0]
    ckpt_sha = _sha256(checkpoint)
    model_args, iteration = torch.load(str(checkpoint), map_location='cuda', weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # fixed40 uses the same terminal-eval camera path as Q4.
    fixed_manifest = te.load_manifest(
        str(ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'),
        verify_images=True)
    fixed_cameras = te.build_cameras(fixed_manifest, device='cuda')
    fixed_cam_by_ordinal = {int(e['ordinal']): cam
                            for e, cam in zip(fixed_manifest['cameras'], fixed_cameras)}
    last_train = frozen['last_train']

    rows = []
    forwards = [0]

    def process(split, entry, cam, q4_key, ordinal):
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            forwards[0] += 1
            rendered = torch.clamp(rets['render'], 0.0, 1.0)
            gt = torch.clamp(cam.original_image.to(rendered.device), 0.0, 1.0)
            rec = metric_record(rendered, gt, mask_id='full', image_md5=entry['image_md5'])
            ssim_value = float(project_ssim(rendered[None], gt[None]).item())
        decision = _decision_for(decisions, entry['image_md5'], entry['source_time'])
        base = q4.get(q4_key)
        key = (split, entry['image_md5'], round(float(entry['source_time']), 6))
        prior = b1.get(key) if b1 is not None else None
        row = dict(
            split=split, ordinal=int(ordinal), q4_uid=int(entry['q4_uid']),
            image_md5=entry['image_md5'], source_time=float(entry['source_time']),
            source_progress_sec=float(entry['source_progress_sec']),
            run_decision=(decision['decision'] if decision else 'not_seen'),
            run_reason=(decision['reason'] if decision else ''),
            run_rate_limit_cause=(decision['rate_limit_cause'] if decision else ''),
            run_frame_uid=(decision['uid'] if decision else ''),
            run_accepted=bool(decision and decision['decision'] == 'accepted'),
            psnr=float(rec['psnr']), ssim=ssim_value,
            sse_rgb=float(rec['sse_rgb']), n_elements=int(rec['n_elements']),
            mse_rgb=float(rec['mse_rgb']),
            q4_psnr=float(base['psnr']) if base else None,
            q4_ssim=float(base['ssim']) if base else None,
            q4_sse_rgb=float(base['sse_rgb']) if base else None,
            q4_n_elements=int(base['n_elements']) if base else None,
            delta_psnr=(float(rec['psnr']) - float(base['psnr'])) if base else None,
            delta_ssim=(ssim_value - float(base['ssim'])) if base else None,
            b1_psnr=(float(prior['psnr']) if prior else None),
            b1_ssim=(float(prior['ssim']) if prior else None),
            delta_psnr_vs_b1=((float(rec['psnr']) - float(prior['psnr'])) if prior else None),
            delta_ssim_vs_b1=((ssim_value - float(prior['ssim'])) if prior else None),
        )
        rows.append(row)
        return rendered, gt

    started = time.time()
    for entry, cam in zip(fixed_manifest['cameras'], fixed_cameras):
        ordinal = int(entry['ordinal'])
        meta = next(e for e in frozen['fixed40'] if int(e['ordinal']) == ordinal)
        process('fixed40', meta, cam, ('eval', ordinal), ordinal)
    for entry in last_train:
        cam_entry = dict(entry)
        cam_entry['uid'] = int(entry['q4_uid'])
        cam_entry['split'] = 'train'
        cam = _camera_from_entry(cam_entry, device='cuda')
        process('last_train', entry, cam, ('train', int(entry['q4_uid'])), -1)

    fields = list(rows[0].keys())
    with open(out / 'per_image.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    summary = _summarize_payload(
        rows, dict(path=str(checkpoint), sha256=ckpt_sha, iteration=int(iteration),
                   n_gaussians=int(gaussians.get_xyz.shape[0])),
        frozen, args.run_id, str(attempt), time.time() - started,
        dict(rendered_once=len(rows), panel_rerenders=5,
             total_forward=int(forwards[0] + 5)))
    (out / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')

    # Only the original worst-5 fixed40 panel: S4 start + GS-B1 end + GT.
    subset = json.loads(Path(args.q4_subset).read_text())
    worst = [int(x) for x in subset['worst5_ordinals']]
    img_dir = out / 'worst5'
    img_dir.mkdir(exist_ok=True)
    from PIL import Image
    for ordinal in worst:
        row = next(r for r in fixed_rows if int(r['ordinal']) == ordinal)
        # Re-render once for the panel (only 5 images; no extra set).
        cam = fixed_cam_by_ordinal[ordinal]
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            render_np = (rets['render'].clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
            gt_np = (cam.original_image.clamp(0, 1).permute(1, 2, 0).cpu().numpy() * 255).round().astype(np.uint8)
        entry = next(e for e in subset['eval'] if int(e['ordinal']) == ordinal)
        start_path = Path(args.q4_subset).parent / entry['files']['render']
        start_np = None
        if start_path.is_file():
            start_np = np.asarray(Image.open(start_path).convert('RGB'), dtype=np.uint8)
        panels = [gt_np]
        if start_np is not None:
            panels.append(start_np)
        panels.append(render_np)
        h = gt_np.shape[0]
        canvas = np.full((h, sum(p.shape[1] for p in panels) + 4 * (len(panels) - 1), 3), 255, np.uint8)
        x = 0
        for panel in panels:
            canvas[:, x:x + panel.shape[1]] = panel
            x += panel.shape[1] + 4
        Image.fromarray(canvas).save(img_dir / ('worst5_%02d_%s_gt_start_end.png'
                                                % (ordinal, row['image_md5'][:8])))

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
