#!/usr/bin/env python3
"""GS-Q5: one authorized forward-only comparison of three frozen-map cases.

Loads ``terminal_002359.pth`` exactly once and renders all 394 accepted train
cameras + the original fixed-40 eval cameras three times:

* ``original``      – the restored model, byte-identical path to GS-Q4;
* ``mask_2m``       – opacity of the group ``(s > 2.0 m) & (opacity < 0.5)``
                      forced to 0 in the renderer input only;
* ``mask_0p5m``     – opacity of the group ``(s > 0.5 m) & (opacity < 0.5)``
                      forced to 0 in the renderer input only.

``s = (exp(_scaling[:,0]) + exp(_scaling[:,1])) / 2`` in metres and
``opacity = sigmoid(_opacity)`` is the surfel's own opacity.  Nothing is
written back: no logit, scale, coordinate, SH or parameter count changes, and
the checkpoint file is hashed before and after.

No training, no continuation, no ROS node, no bag playback, no parameter
tuning.  ``--dry-run`` is CPU-only: it validates inputs, checkpoint identity
and mask definitions and never imports the CUDA rasterizer.
"""
import argparse
import csv
import hashlib
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

from gs_q4_render_all import (  # noqa: E402  (explicit GS-Q4 reuse)
    EXPECTED_CHECKPOINT_SHA256,
    EXPECTED_ITERATION,
    EXPECTED_N_GAUSSIANS,
    PROGRESS_BINS,
    WORST5_ORDINALS,
    _alpha_stats,
    _camera_from_entry,
    _load_rgb_uint8,
    _md5_uint8,
    _sha256_file,
)

GROUPS = ('original', 'mask_2m', 'mask_0p5m')
MASK_DEFINITIONS = {
    'mask_2m': dict(scale_m=2.0, opacity_lt=0.5,
                    definition='(sx+sy)/2 > 2.0 m and sigmoid(_opacity) < 0.5'),
    'mask_0p5m': dict(scale_m=0.5, opacity_lt=0.5,
                      definition='(sx+sy)/2 > 0.5 m and sigmoid(_opacity) < 0.5'),
}
EXPECTED_MASK_COUNTS = {'mask_2m': 4186, 'mask_0p5m': 17630}
EXPECTED_TRAIN = 394
EXPECTED_EVAL = 40
SUBSET_MARGIN = 4  # RGB difference display gain for the structure panels


# ── small helpers ───────────────────────────────────────────────────────────

def _utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _uint8_chw(tensor):
    return (tensor.detach().clamp(0.0, 1.0).cpu().permute(1, 2, 0).numpy()
            * 255.0).round().astype(np.uint8)


def _uint8_hw(tensor):
    return (tensor.detach().clamp(0.0, 1.0).cpu().numpy().reshape(
        tensor.shape[-2], tensor.shape[-1]) * 255.0).round().astype(np.uint8)


def _save_png(array, path):
    from PIL import Image
    Image.fromarray(array).save(path)


def _tensor_digest(gaussians, names=('_xyz', '_features_dc', '_features_rest',
                                     '_scaling', '_rotation', '_opacity')):
    """Streaming CPU digest of the live parameters (no second GPU copy)."""
    digests = {}
    combined = hashlib.sha256()
    for name in names:
        tensor = getattr(gaussians, name).detach().to(device='cpu', copy=True).contiguous()
        value = hashlib.sha256(tensor.numpy().tobytes()).hexdigest()
        digests[name] = value
        combined.update(value.encode())
        del tensor
    digests['active_sh_degree'] = int(gaussians.active_sh_degree)
    digests['n_gaussians'] = int(gaussians.get_xyz.shape[0])
    combined.update(str(digests['active_sh_degree']).encode())
    combined.update(str(digests['n_gaussians']).encode())
    digests['combined_sha256'] = combined.hexdigest()
    return digests


def _mask_from_model(gaussians):
    """Authoritative Q5 group definition, evaluated on the restored tensors."""
    scales = gaussians.get_scaling.detach()
    opacity = gaussians.get_opacity.detach().reshape(-1)
    mean_axis = 0.5 * (scales[:, 0] + scales[:, 1])
    return {
        'mask_2m': (mean_axis > 2.0) & (opacity < 0.5),
        'mask_0p5m': (mean_axis > 0.5) & (opacity < 0.5),
    }, mean_axis, opacity


class OpacityOverrideView:
    """Read-only duck-typed view: only ``get_opacity`` is replaced.

    ``gaussian_renderer.render`` reads ``pc.get_opacity`` and otherwise only
    read-only properties (``get_xyz``, ``get_scaling``, ``get_rotation``,
    ``get_features``, ``active_sh_degree``, ``max_sh_degree``).  Everything not
    defined here is delegated to the untouched ``GaussianModel``.
    """

    __slots__ = ('_base', '_opacity')

    def __init__(self, base, opacity):
        object.__setattr__(self, '_base', base)
        object.__setattr__(self, '_opacity', opacity)

    @property
    def get_opacity(self):
        return self._opacity

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, '_base'), name)


# ── CPU-only dry run ────────────────────────────────────────────────────────

def _dry_run(args):
    import torch

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    inputs_dir = Path(args.inputs_dir).resolve()
    inputs_dir.mkdir(parents=True, exist_ok=True)

    checkpoint = Path(args.checkpoint)
    ckpt_sha = _sha256_file(checkpoint)
    if ckpt_sha != EXPECTED_CHECKPOINT_SHA256:
        raise SystemExit('checkpoint sha256 mismatch: %s' % ckpt_sha)
    model_args, iteration = torch.load(str(checkpoint), map_location='cpu',
                                       weights_only=False)
    n_gaussians = int(model_args[1].shape[0])
    if int(iteration) != EXPECTED_ITERATION or n_gaussians != EXPECTED_N_GAUSSIANS:
        raise SystemExit('checkpoint identity mismatch: iter=%s n=%s'
                         % (iteration, n_gaussians))

    scaling = torch.exp(model_args[4].detach().cpu().double())
    opacity = torch.sigmoid(model_args[6].detach().cpu().double()).reshape(-1)
    mean_axis = 0.5 * (scaling[:, 0] + scaling[:, 1])
    masks = {}
    for name, spec in MASK_DEFINITIONS.items():
        mask = (mean_axis > spec['scale_m']) & (opacity < spec['opacity_lt'])
        masks[name] = mask
    counts = {name: int(mask.sum()) for name, mask in masks.items()}
    fractions = {name: float(mask.double().mean()) for name, mask in masks.items()}
    ids = {name: np.flatnonzero(mask.numpy()).astype(np.int32) for name, mask in masks.items()}
    np.savez_compressed(inputs_dir / 'mask_ids.npz', **ids)

    # Cross-device float stability check: float32 vs float64 masks.
    scaling32 = torch.exp(model_args[4].detach().cpu())
    opacity32 = torch.sigmoid(model_args[6].detach().cpu()).reshape(-1)
    mean32 = 0.5 * (scaling32[:, 0] + scaling32[:, 1])
    symdiff = {}
    for name, spec in MASK_DEFINITIONS.items():
        mask32 = (mean32 > spec['scale_m']) & (opacity32 < spec['opacity_lt'])
        symdiff[name] = int((mask32 ^ masks[name]).sum())

    mask_summary = dict(
        schema='gs-q5-mask-summary-v1',
        generated_utc=_utc_now(),
        checkpoint=dict(path=str(checkpoint), sha256=ckpt_sha,
                        iteration=int(iteration), n_gaussians=n_gaussians),
        scale_definition='s = (exp(_scaling[:,0]) + exp(_scaling[:,1])) / 2, metres',
        opacity_definition='o = sigmoid(_opacity), the surfel own opacity (not screen alpha)',
        groups={name: dict(
            definition=spec['definition'],
            scale_threshold_m=spec['scale_m'],
            opacity_threshold=spec['opacity_lt'],
            count=counts[name],
            fraction=round(fractions[name], 8),
            expected_count=EXPECTED_MASK_COUNTS[name],
            matches_expected=bool(counts[name] == EXPECTED_MASK_COUNTS[name]),
            float32_float64_symmetric_difference=symdiff[name],
            ids_sha256=hashlib.sha256(ids[name].tobytes()).hexdigest(),
            ids_file='mask_ids.npz:%s' % name,
        ) for name in MASK_DEFINITIONS},
        note='The group is defined on the checkpoint tensors. Rendering only '
             'replaces the opacity handed to the rasterizer; no tensor is written.',
    )
    (inputs_dir / 'mask_summary.json').write_text(
        json.dumps(mask_summary, indent=2, sort_keys=True) + '\n')

    camera_manifest = json.loads(Path(args.camera_manifest).read_text())
    errors = []
    if len(camera_manifest['eval']) != EXPECTED_EVAL:
        errors.append('eval manifest is %d, expected %d'
                      % (len(camera_manifest['eval']), EXPECTED_EVAL))
    if len(camera_manifest['train']) != EXPECTED_TRAIN:
        errors.append('train manifest is %d, expected %d'
                      % (len(camera_manifest['train']), EXPECTED_TRAIN))
    seen = set()
    for split in ('eval', 'train'):
        for entry in camera_manifest[split]:
            key = (split, int(entry['uid']))
            if key in seen:
                errors.append('duplicate identity %s' % (key,))
            seen.add(key)
            path = Path(entry['image_path'])
            if not path.is_file():
                errors.append('missing image %s' % path)
                continue
            md5 = _md5_uint8(_load_rgb_uint8(path))
            if md5 != entry['image_md5']:
                errors.append('image_md5 mismatch %s %s' % (key, path))
            w2c = np.asarray(entry['w2c'], dtype=np.float64)
            if not np.isfinite(w2c).all() or abs(np.linalg.det(w2c[:3, :3])) < 0.99:
                errors.append('invalid pose %s' % (key,))

    from utils import terminal_eval as te
    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    if len(fixed['cameras']) != EXPECTED_EVAL:
        errors.append('fixed40 manifest is %d' % len(fixed['cameras']))

    q4_rows = {}
    with open(args.q4_per_camera, newline='') as stream:
        for row in csv.DictReader(stream):
            q4_rows[(row['split'], int(row['uid']))] = row
    if len(q4_rows) != EXPECTED_EVAL + EXPECTED_TRAIN:
        errors.append('Q4 per_camera has %d rows' % len(q4_rows))
    for split in ('eval', 'train'):
        for entry in camera_manifest[split]:
            row = q4_rows.get((split, int(entry['uid'])))
            if row is None:
                errors.append('Q4 row missing for %s uid=%s' % (split, entry['uid']))
            elif row['image_md5'] != entry['image_md5']:
                errors.append('Q4 identity differs for %s uid=%s'
                              % (split, entry['uid']))

    subset_index = json.loads(Path(args.q4_subset_index).read_text())
    worst5 = [int(v) for v in subset_index['worst5_ordinals']]
    if worst5 != list(WORST5_ORDINALS):
        errors.append('worst5 ordinals differ from Q4 constants: %s' % worst5)
    neighbor_uids = [int(t['uid']) for t in subset_index['train']]
    expected_neighbors = [371, 372, 209, 210, 66, 67, 248, 249, 379, 380]
    if sorted(neighbor_uids) != sorted(expected_neighbors):
        errors.append('Q4 neighbor train uids differ: %s' % neighbor_uids)

    dry = dict(
        schema='gs-q5-dry-run-v1',
        generated_utc=_utc_now(),
        checkpoint=mask_summary['checkpoint'],
        cameras=dict(eval=len(camera_manifest['eval']),
                     train=len(camera_manifest['train']),
                     fixed40=len(fixed['cameras']),
                     q4_rows=len(q4_rows)),
        masks=counts,
        mask_fractions=fractions,
        mask_float32_float64_symdiff=symdiff,
        worst5_ordinals=worst5,
        neighbor_train_uids=neighbor_uids,
        errors=errors,
        ok=not errors,
    )
    (out_dir / 'dry_run.json').write_text(json.dumps(dry, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dry, indent=2, sort_keys=True))
    return 0 if not errors else 2


# ── GPU forward pass ───────────────────────────────────────────────────────

def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--camera-manifest', required=True)
    parser.add_argument('--checkpoint', required=True)
    parser.add_argument('--fixed40-manifest', required=True)
    parser.add_argument('--q4-per-camera', required=True)
    parser.add_argument('--q4-subset-index', required=True)
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--inputs-dir', default=None,
                        help='CPU-only artifact dir for --dry-run')
    parser.add_argument('--verify-mask-ids', default=None,
                        help='mask_ids.npz written by the CPU dry run')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)

    if args.dry_run:
        if args.inputs_dir is None:
            raise SystemExit('--dry-run requires --inputs-dir')
        return _dry_run(args)

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    subset_dir = out_dir / 'subset_raw'
    subset_dir.mkdir(exist_ok=True)

    import torch
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from utils import terminal_eval as te
    from utils.loss_utils import ssim as project_ssim
    from utils.rgb_metrics import metric_record
    from gs_q1_render_quality import _args_defaults, _pipe

    camera_manifest = json.loads(Path(args.camera_manifest).read_text())

    checkpoint = Path(args.checkpoint)
    ckpt_sha_before = _sha256_file(checkpoint)
    if ckpt_sha_before != EXPECTED_CHECKPOINT_SHA256:
        raise SystemExit('checkpoint sha256 mismatch before load: %s' % ckpt_sha_before)

    ckpt = torch.load(str(checkpoint), map_location='cuda', weights_only=False)
    model_args, checkpoint_iteration = ckpt
    if int(checkpoint_iteration) != EXPECTED_ITERATION:
        raise SystemExit('checkpoint iteration mismatch: %s' % checkpoint_iteration)
    if int(model_args[1].shape[0]) != EXPECTED_N_GAUSSIANS:
        raise SystemExit('checkpoint Gaussian count mismatch')

    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')

    masks, mean_axis, opacity = _mask_from_model(gaussians)
    counts = {name: int(mask.sum().item()) for name, mask in masks.items()}
    ids = {name: np.flatnonzero(mask.detach().cpu().numpy()).astype(np.int32)
           for name, mask in masks.items()}
    np.savez_compressed(out_dir / 'mask_ids.npz', **ids)

    verify = dict(loaded_from_cpu_dry_run=False, symmetric_difference={},
                  ids_equal={})
    if args.verify_mask_ids:
        cpu_masks = np.load(args.verify_mask_ids)
        verify['loaded_from_cpu_dry_run'] = True
        for name in MASK_DEFINITIONS:
            cpu_ids = cpu_masks[name].astype(np.int64)
            gpu_ids = ids[name].astype(np.int64)
            only_cpu = np.setdiff1d(cpu_ids, gpu_ids, assume_unique=True)
            only_gpu = np.setdiff1d(gpu_ids, cpu_ids, assume_unique=True)
            verify['symmetric_difference'][name] = int(only_cpu.size + only_gpu.size)
            verify['ids_equal'][name] = bool(only_cpu.size == 0 and only_gpu.size == 0)

    mask_summary = dict(
        schema='gs-q5-applied-masks-v1',
        generated_utc=_utc_now(),
        checkpoint=dict(path=str(checkpoint), sha256=ckpt_sha_before,
                        iteration=int(checkpoint_iteration),
                        n_gaussians=int(model_args[1].shape[0])),
        scale_definition='s = (exp(_scaling[:,0]) + exp(_scaling[:,1])) / 2, metres',
        opacity_definition='o = sigmoid(_opacity), the surfel own opacity',
        groups={name: dict(
            definition=MASK_DEFINITIONS[name]['definition'],
            count=counts[name],
            expected_count=EXPECTED_MASK_COUNTS[name],
            fraction=round(float(masks[name].double().mean().item()), 8),
            ids_sha256=hashlib.sha256(ids[name].tobytes()).hexdigest(),
            ids_file='mask_ids.npz:%s' % name,
        ) for name in MASK_DEFINITIONS},
        model_side_check=dict(
            mean_axis_stats=dict(
                median=float(mean_axis.median()), mean=float(mean_axis.mean()),
                p90=float(torch.quantile(mean_axis, 0.9)),
                max=float(mean_axis.max())),
            opacity_stats=dict(
                median=float(opacity.median()), mean=float(opacity.mean()),
                p90=float(torch.quantile(opacity, 0.9)),
                frac_lt_0_5=float((opacity < 0.5).double().mean())),
        ),
        cpu_dry_run_crosscheck=verify,
        note='IDs index the checkpoint Gaussian order. The renderer receives a '
             'separate opacity tensor; the model tensors are untouched.',
    )
    (out_dir / 'mask_summary.json').write_text(
        json.dumps(mask_summary, indent=2, sort_keys=True) + '\n')

    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    eval_cameras = te.build_cameras(fixed, device='cuda')
    train_cameras = [_camera_from_entry(entry, device='cuda')
                     for entry in camera_manifest['train']]
    if len(eval_cameras) != EXPECTED_EVAL or len(train_cameras) != EXPECTED_TRAIN:
        raise SystemExit('camera denominator changed: eval=%d train=%d'
                         % (len(eval_cameras), len(train_cameras)))

    # Opacity tensors used by the renderer (never written back to the model).
    override_opacity = {}
    for name in MASK_DEFINITIONS:
        mask = masks[name].reshape(-1, 1)
        with torch.no_grad():
            value = torch.where(mask, torch.zeros_like(opacity.reshape(-1, 1)),
                                opacity.reshape(-1, 1))
        if int((value[mask.reshape(-1)] != 0).sum().item()) != 0:
            raise SystemExit('masked opacity is not exactly zero for %s' % name)
        unmasked_same = bool(torch.equal(value[~mask.reshape(-1)],
                                         opacity.reshape(-1, 1)[~mask.reshape(-1)]))
        override_opacity[name] = value
        mask_summary['groups'][name]['unmasked_opacity_bit_identical'] = unmasked_same
        mask_summary['groups'][name]['masked_rows_exactly_zero'] = True
    (out_dir / 'mask_summary.json').write_text(
        json.dumps(mask_summary, indent=2, sort_keys=True) + '\n')

    # Subset tags reused verbatim from GS-Q4.
    subset_index = json.loads(Path(args.q4_subset_index).read_text())
    worst5 = [int(v) for v in subset_index['worst5_ordinals']]
    neighbor_uids = {int(t['uid']) for t in subset_index['train']}
    eval_by_ordinal = {int(e['ordinal']): e for e in camera_manifest['eval']}
    subset_eval_ordinals = set(worst5)
    if subset_eval_ordinals - set(eval_by_ordinal):
        raise SystemExit('worst5 ordinals not present in eval manifest')
    train_uid_set = {int(e['uid']) for e in camera_manifest['train']}
    if neighbor_uids - train_uid_set:
        raise SystemExit('neighbor train uids not present in train manifest')

    digest_before = _tensor_digest(gaussians)
    started = time.time()
    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'unknown'

    rows = []
    subset_raw = {}

    def _tag(split, uid, entry):
        return '%s_%06d_%s' % (split, int(uid), entry['image_md5'][:8])

    def _subset_key(split, uid, ordinal):
        if split == 'eval' and int(ordinal) in subset_eval_ordinals:
            return 'eval_%06d_%s' % (int(uid), eval_by_ordinal[int(ordinal)]['image_md5'][:8])
        if split == 'train' and int(uid) in neighbor_uids:
            entry = next(e for e in camera_manifest['train'] if int(e['uid']) == int(uid))
            return 'train_%06d_%s' % (int(uid), entry['image_md5'][:8])
        return None

    def _process(case, split, uid, ordinal, entry, cam, pc):
        t0 = time.time()
        with torch.no_grad():
            rets = render(cam, pc, pipe, background, scaling_modifier=1.0)
            rendered = torch.clamp(rets['render'], 0.0, 1.0)
            gt = torch.clamp(cam.original_image.to(rendered.device), 0.0, 1.0)
            rec = metric_record(rendered, gt, mask_id='full',
                                image_md5=entry['image_md5'])
            ssim_value = float(project_ssim(rendered[None], gt[None]).item())
            alpha = rets['rend_alpha']
            stats = _alpha_stats(alpha)
            row = dict(
                case=case, split=split, uid=int(uid), ordinal=int(ordinal),
                image_md5=entry['image_md5'],
                source_time=float(entry['source_time']),
                source_progress_sec=float(entry['source_progress_sec']),
                online_admission=entry.get('online_admission', ''),
                psnr=float(rec['psnr']), ssim=ssim_value,
                mse_rgb=float(rec['mse_rgb']), sse_rgb=float(rec['sse_rgb']),
                n_elements=int(rec['n_elements']),
                radii_positive=int((rets['radii'] > 0).sum().item()),
                rgb_std=float(rendered.std().item()),
                rgb_mean=float(rendered.mean().item()),
                render_ms=(time.time() - t0) * 1000.0,
                checkpoint_iteration=int(checkpoint_iteration),
                n_gaussians=int(model_args[1].shape[0]), error='',
                **stats)
        key = _subset_key(split, uid, ordinal)
        if key is not None:
            store = subset_raw.setdefault(key, {'meta': dict(
                split=split, uid=int(uid), ordinal=int(ordinal),
                image_md5=entry['image_md5'],
                source_progress_sec=float(entry['source_progress_sec'])), 'groups': {}})
            store['groups'][case] = dict(
                rgb=_uint8_chw(rendered), alpha=_uint8_hw(alpha),
                psnr=row['psnr'], ssim=row['ssim'],
                alpha_mean=row['alpha_mean'],
                alpha_lt_0_5_frac=row['alpha_lt_0_5_frac'],
                rgb_std=row['rgb_std'])
            if 'gt' not in store:
                store['gt'] = _uint8_chw(gt)
        print('[GS-Q5] %-9s %s uid=%s ordinal=%s psnr=%.6f alpha=%.5f low=%.5f '
              'rgbstd=%.4f radii>0=%d' % (
                  case, split, uid, ordinal, row['psnr'], row['alpha_mean'],
                  row['alpha_lt_0_5_frac'], row['rgb_std'],
                  row['radii_positive']), flush=True)
        return row

    for case in GROUPS:
        base = gaussians if case == 'original' else OpacityOverrideView(
            gaussians, override_opacity[case])
        for entry, cam in zip(fixed['cameras'], eval_cameras):
            ordinal = int(entry['ordinal'])
            meta = next(e for e in camera_manifest['eval']
                        if int(e['ordinal']) == ordinal)
            rows.append(_process(case, 'eval', ordinal, ordinal, meta, cam, base))
        for entry, cam in zip(camera_manifest['train'], train_cameras):
            rows.append(_process(case, 'train', int(entry['uid']), -1,
                                 entry, cam, base))

    digest_after = _tensor_digest(gaussians)
    ckpt_sha_after = _sha256_file(checkpoint)
    model_unchanged = bool(digest_before['combined_sha256']
                           == digest_after['combined_sha256'])

    # Persist the subset RAW panels (RGB + alpha, one PNG per case).
    for key, store in sorted(subset_raw.items()):
        _save_png(store['gt'], subset_dir / ('%s_gt.png' % key))
        for case, item in store['groups'].items():
            _save_png(item['rgb'], subset_dir / ('%s_%s_rgb.png' % (key, case)))
            _save_png(item['alpha'], subset_dir / ('%s_%s_alpha.png' % (key, case)))
    subset_index_out = dict(
        schema='gs-q5-subset-index-v1',
        definition='GS-Q4 worst-5 eval ordinals plus the same nearest accepted '
                   'train cameras before/after each, reused unchanged. Panels are '
                   'GT, the three cases and their fixed-gain structure differences.',
        worst5_ordinals=worst5,
        neighbor_train_uids=sorted(neighbor_uids),
        tags={key: dict(store['meta'], cases={
            case: dict(psnr=item['psnr'], ssim=item['ssim'],
                       alpha_mean=item['alpha_mean'],
                       alpha_lt_0_5_frac=item['alpha_lt_0_5_frac'],
                       rgb_std=item['rgb_std'])
            for case, item in store['groups'].items()})
            for key, store in subset_raw.items()},
    )
    (out_dir / 'subset_index.json').write_text(
        json.dumps(subset_index_out, indent=2, sort_keys=True) + '\n')

    fields = list(rows[0].keys())
    with open(out_dir / 'per_view.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    def _aggregate(selected):
        values = [r for r in selected if not r['error']]
        if not values:
            return dict(n=0)
        psnrs = [r['psnr'] for r in values]
        sse = sum(r['sse_rgb'] for r in values)
        n = sum(r['n_elements'] for r in values)
        return dict(
            n=len(values),
            psnr_mean=float(np.mean(psnrs)),
            psnr_median=float(np.median(psnrs)),
            psnr_min=float(np.min(psnrs)),
            psnr_max=float(np.max(psnrs)),
            psnr_pooled=float(-10.0 * math.log10(max(sse / n, 1e-12))),
            ssim_mean=float(np.mean([r['ssim'] for r in values])),
            alpha_mean=float(np.mean([r['alpha_mean'] for r in values])),
            alpha_p10_mean=float(np.mean([r['alpha_p10'] for r in values])),
            alpha_p50_mean=float(np.mean([r['alpha_p50'] for r in values])),
            alpha_p90_mean=float(np.mean([r['alpha_p90'] for r in values])),
            alpha_lt_0_5_frac_mean=float(np.mean(
                [r['alpha_lt_0_5_frac'] for r in values])),
            alpha_lt_0_5_frac_max=float(np.max(
                [r['alpha_lt_0_5_frac'] for r in values])),
            radii_positive_mean=float(np.mean([r['radii_positive'] for r in values])),
            rgb_std_mean=float(np.mean([r['rgb_std'] for r in values])),
        )

    def _by_progress(selected):
        out = {}
        for lo, hi in PROGRESS_BINS:
            bucket = [r for r in selected
                      if lo <= r['source_progress_sec'] < hi
                      or (hi == 140.0 and r['source_progress_sec'] == 140.0)]
            out['%g_%g' % (lo, hi)] = _aggregate(bucket)
        return out

    # Baseline crosscheck against GS-Q4 (same checkpoint, same cameras).
    q4_rows = {}
    with open(args.q4_per_camera, newline='') as stream:
        for row in csv.DictReader(stream):
            q4_rows[(row['split'], int(row['uid']))] = row
    crosscheck = dict(
        schema='gs-q5-q4-baseline-crosscheck-v1',
        fields=('psnr', 'ssim', 'mse_rgb', 'sse_rgb'),
        compared=0, missing=[], max_abs_diff={}, mismatched=[],
    )
    for name in crosscheck['fields']:
        crosscheck['max_abs_diff'][name] = 0.0
    for row in rows:
        if row['case'] != 'original':
            continue
        ref = q4_rows.get((row['split'], row['uid']))
        if ref is None:
            crosscheck['missing'].append(dict(split=row['split'], uid=row['uid']))
            continue
        crosscheck['compared'] += 1
        for name in crosscheck['fields']:
            delta = abs(float(row[name]) - float(ref[name]))
            crosscheck['max_abs_diff'][name] = max(
                crosscheck['max_abs_diff'][name], delta)
            if delta > 1e-9:
                crosscheck['mismatched'].append(dict(
                    split=row['split'], uid=row['uid'], field=name, delta=delta))
    crosscheck['byte_identical_within_1e-9'] = not crosscheck['mismatched']

    summary = dict(
        schema='gs-q5-render-summary-v1',
        generated_utc=_utc_now(),
        command=sys.argv,
        python=sys.executable,
        torch_version=torch.__version__,
        cuda_available=bool(torch.cuda.is_available()),
        gpu_name=gpu_name,
        checkpoint=dict(path=str(checkpoint), sha256_before=ckpt_sha_before,
                        sha256_after=ckpt_sha_after,
                        sha256_unchanged=bool(ckpt_sha_before == ckpt_sha_after),
                        iteration=int(checkpoint_iteration),
                        n_gaussians=int(model_args[1].shape[0]),
                        active_sh_degree=int(gaussians.active_sh_degree),
                        construction_sh_degree=3),
        camera_manifest=dict(path=str(Path(args.camera_manifest).resolve()),
                             sha256=_sha256_file(args.camera_manifest)),
        fixed40_manifest=dict(path=str(Path(args.fixed40_manifest).resolve()),
                              sha256=_sha256_file(args.fixed40_manifest)),
        q4_per_camera=dict(path=str(Path(args.q4_per_camera).resolve()),
                           sha256=_sha256_file(args.q4_per_camera)),
        render_settings=dict(width=320, height=240, scaling_modifier=1.0,
                             background='black', depth_ratio=0.0,
                             convert_SHs_python=False,
                             compute_cov3D_python=False,
                             sh_degree=3, device='cuda'),
        groups={case: dict(
            eval=_aggregate([r for r in rows if r['case'] == case and r['split'] == 'eval']),
            train=_aggregate([r for r in rows if r['case'] == case and r['split'] == 'train']),
            eval_by_progress=_by_progress(
                [r for r in rows if r['case'] == case and r['split'] == 'eval']),
            train_by_progress=_by_progress(
                [r for r in rows if r['case'] == case and r['split'] == 'train']),
        ) for case in GROUPS},
        counts=dict(rows=len(rows), expected=len(GROUPS) * (EXPECTED_EVAL + EXPECTED_TRAIN),
                    errors=len([r for r in rows if r['error']])),
        model_integrity=dict(
            digest_before=digest_before, digest_after=digest_after,
            unchanged=model_unchanged,
            note='SHA-256 over CPU copies of _xyz/_features_dc/_features_rest/'
                 '_scaling/_rotation/_opacity plus active_sh_degree and N, taken '
                 'before the first and after the last forward. No write occurred.'),
        masks=mask_summary,
        q4_baseline_crosscheck=crosscheck,
        subset=subset_index_out,
        elapsed_sec=time.time() - started,
    )
    if not model_unchanged:
        summary['error'] = 'model tensors changed during the forward pass'
    if not crosscheck['byte_identical_within_1e-9']:
        summary['baseline_note'] = ('baseline differs from GS-Q4 beyond 1e-9; '
                                    'check the entry path before any reading')
    (out_dir / 'summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + '\n')
    print(json.dumps({k: summary[k] for k in (
        'counts', 'model_integrity', 'q4_baseline_crosscheck')},
        indent=2, sort_keys=True))
    print('[GS-Q5] wrote %s' % out_dir)
    return 0 if model_unchanged else 3


if __name__ == '__main__':
    raise SystemExit(main())
