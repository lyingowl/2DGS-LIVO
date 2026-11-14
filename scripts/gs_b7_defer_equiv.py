#!/usr/bin/env python3
"""GS-B7 B7-2 targeted numerical-equivalence check (GPU, offline micro-harness).

Two consecutive production-shaped steps over the real ``GaussianModel`` and
``gaussian_renderer.render`` with a mid-sequence camera change and a point-count
change.  Three passes:

  OFF-a, OFF-b : identical code/seed, repeated to measure the rasterizer's own
                 repeat error (CUDA backward atomics may be nondeterministic);
  ON           : the B7-2 deferred readbacks (visibility sums, EMA scalars,
                 the constant depth-mask threshold) flushed once at a
                 simulated GPU-completion sync.

Compared: rendered RGB, scalar loss, per-parameter gradients and post-step
parameters.  The acceptance rule is ON-vs-OFF equal to the same tolerance as
OFF-vs-OFF, not an absolute constant.

This harness exercises the same primitives the training loop uses
(``gaussian_renderer.render``, ``DeferredScalars``, ``GaussianModel.optimizer``,
``extend_xyz``); it does not execute ``train_slam.py``'s loop itself.
"""
import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from gaussian_renderer import render  # noqa: E402
from scene.cameras import Camera  # noqa: E402
from scene.gaussian_model import GaussianModel  # noqa: E402
from utils.b7_profile import DeferredScalars  # noqa: E402
from utils.graphics_utils import (  # noqa: E402
    getProjectionMatrix, getWorld2View2)
from utils.loss_utils import l1_loss, ssim  # noqa: E402
from utils.sh_utils import RGB2SH  # noqa: E402
from scene.gaussian_model import BasicPointCloud  # noqa: E402

PIPE = SimpleNamespace(compute_cov3D_python=False, convert_SHs_python=False,
                       depth_ratio=0.0)
OPT = SimpleNamespace(
    percent_dense=0.01, position_lr_init=0.00016, position_lr_final=0.0000016,
    position_lr_delay_mult=0.01, position_lr_max_steps=30_000,
    feature_lr=0.0025, opacity_lr=0.05, scaling_lr=0.005, rotation_lr=0.001,
    use_masked_adam=False, lambda_dssim=0.2)
W, H = 96, 72


def _camera(seed, tx, ty, tz, name):
    g = torch.Generator(device='cpu').manual_seed(seed)
    image = torch.rand((3, H, W), generator=g)
    R = np.eye(3, dtype=np.float32)
    T = np.array([tx, ty, tz], dtype=np.float32)
    w2v = torch.tensor(getWorld2View2(R, T), dtype=torch.float32).transpose(0, 1).cuda()
    fovx = 2 * np.arctan(W / (2 * (W / 2))) / 1.0
    fovy = 2 * np.arctan(H / (2 * (H / 2))) / 1.0
    fovx, fovy = 1.0, 0.8
    proj = getProjectionMatrix(0.01, 100.0, fovx, fovy).transpose(0, 1).cuda()
    full = (w2v.unsqueeze(0).bmm(proj.unsqueeze(0))).squeeze(0)
    center = torch.inverse(w2v)[3, :3]
    cam = Camera(0, R, T, fovx, fovy, image, None, name, seed,
                 intrinsics=(W / 2.0, H / 2.0, (W - 1) / 2.0, (H - 1) / 2.0, W, H))
    cam.world_view_transform = w2v
    cam.projection_matrix = proj
    cam.full_proj_transform = full
    cam.camera_center = center
    cam.original_image = image.cuda()
    return cam


def _pcd(seed, n, offset=0.0):
    g = np.random.default_rng(seed)
    pts = g.uniform(-1.0, 1.0, size=(n, 3)).astype(np.float32)
    pts[:, 2] += 3.0 + offset
    colors = g.uniform(0.2, 0.9, size=(n, 3)).astype(np.float32)
    normals = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (n, 1))
    return BasicPointCloud(points=pts, colors=colors, normals=normals)


def _build(seed):
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    np.random.seed(seed)
    model = GaussianModel(3)
    model.create_from_pcd(_pcd(seed, 900), spatial_lr_scale=1.0)
    model.training_setup(OPT)
    model.optimizer.zero_grad(set_to_none=True)
    return model


def _step(model, cam, iteration, defer):
    model.update_learning_rate(iteration)
    pkg = render(cam, model, PIPE, torch.zeros(3, device='cuda'))
    image = pkg['render']
    gt = cam.original_image.cuda()
    vis = pkg['visibility_filter']

    if defer is None:
        visible = int(vis.sum().item())
    else:
        defer.put('visible_count', vis.sum())
        visible = None

    loss = 0.8 * l1_loss(image, gt) + 0.2 * (1.0 - ssim(image, gt))
    loss.backward()

    if defer is None:
        ema = 0.4 * loss.item()
    else:
        defer.put('loss_scalar', loss)
        ema = None

    with torch.no_grad():
        for param in (model._xyz, model._features_dc, model._features_rest,
                      model._opacity, model._scaling, model._rotation):
            if param.grad is not None:
                param.grad[~vis] = 0.0
    grads = {name: getattr(model, name).grad.detach().clone()
             for name in ('_xyz', '_features_dc', '_features_rest', '_opacity',
                          '_scaling', '_rotation')
             if getattr(model, name).grad is not None}

    model.optimizer.step()
    # Simulated existing GPU-completion sync (R4 gpu_completed in production).
    torch.cuda.synchronize()
    if defer is not None:
        vals = defer.flush()
        ema = 0.4 * float(vals['loss_scalar'])
        visible = int(vals['visible_count'])
    model.optimizer.zero_grad(set_to_none=True)
    params = {name: getattr(model, name).detach().clone()
              for name in ('_xyz', '_features_dc', '_features_rest', '_opacity',
                           '_scaling', '_rotation')}
    return dict(image=image.detach().clone(), loss=float(loss.detach()),
                ema=float(ema), visible=visible, grads=grads, params=params)


def _run(seed, defer_on):
    model = _build(seed)
    cams = [_camera(11, 0.0, 0.0, 0.0, 'c0'), _camera(12, 0.05, -0.03, 0.02, 'c1')]
    out = []
    for step in (1, 2):
        if step == 2:
            model.extend_xyz(_pcd(seed + 7, 60, offset=0.3), 1.0, OPT)
            model.optimizer.zero_grad(set_to_none=True)
        out.append(_step(model, cams[step - 1], step, DeferredScalars() if defer_on else None))
    return out


def _diff(a, b):
    flat = {}
    for key in ('image', 'loss', 'ema', 'visible'):
        if key in ('loss', 'ema', 'visible'):
            flat[key] = abs(float(a[key]) - float(b[key]))
        else:
            flat[key] = float((a[key] - b[key]).abs().max())
    grads = {name: float((a['grads'][name] - b['grads'][name]).abs().max())
             for name in a['grads']}
    params = {name: float((a['params'][name] - b['params'][name]).abs().max())
              for name in a['params']}
    return dict(scalars=flat, grads=grads, params=params)


def _per_quantity(repeat, compare, tol=1e-12):
    """Per-quantity / per-tensor verdict, never a global maximum.

    A quantity passes only if its own ON-vs-OFF difference is within that same
    quantity's OFF self-repeat error.  A global max hides cases where one large
    tensor (rotation) masks a failing smaller one.
    """
    rows = []
    for group in ('scalars', 'grads', 'params'):
        for key in sorted(repeat[group]):
            rep = float(repeat[group][key])
            cmp = float(compare[group][key])
            rows.append(dict(group=group, key=key, off_repeat=rep,
                             on_vs_off=cmp, within=bool(cmp <= rep + tol)))
    return rows


def _summarise(raw_steps):
    pairs = []
    failures = []
    for index, step in enumerate(raw_steps):
        rep = step['off_repeat']
        cmp = step['on_vs_off']
        rows = _per_quantity(rep, cmp)
        step_failures = [row for row in rows if not row['within']]
        failures.extend(dict(step=index + 1, **row) for row in step_failures)
        pairs.append(dict(
            step=step.get('step', index + 1), off_repeat=rep, on_vs_off=cmp,
            quantities=rows,
            failures=[dict(group=row['group'], key=row['key'],
                           off_repeat=row['off_repeat'],
                           on_vs_off=row['on_vs_off']) for row in step_failures],
            all_quantities_within=not step_failures,
            visible_off=step.get('visible_off'),
            visible_on=step.get('visible_on'),
            visible_exact=step.get('visible_off') == step.get('visible_on'),
            # descriptive only: kept for continuity with the raw file
            off_repeat_global_max=step.get('off_repeat_max'),
            on_vs_off_global_max=step.get('on_vs_off_max'),
        ))
    return pairs, failures


def _write(payload, out, ok):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps({k: payload[k] for k in
                      ('ok', 'verdict', 'failing_quantity_count')},
                     indent=2, sort_keys=True))
    return 0 if ok else 1


def _revise_from_json(path, out):
    """Derive the per-quantity verdict from a raw run, without any new run."""
    raw = json.loads(Path(path).read_text())
    pairs, failures = _summarise(raw['steps'])
    payload = dict(
        schema='gs-b7-defer-equiv-revised-v1',
        source_raw=str(Path(path).resolve()),
        derived_without_new_run=True,
        steps=pairs,
        failing_quantities=failures,
        failing_quantity_count=len(failures),
        ok=not failures,
        verdict=('per-quantity check failed: ON-vs-OFF exceeds the same '
                 "quantity's OFF self-repeat error for at least one quantity"
                 if failures else
                 'every quantity is within its own OFF self-repeat error'),
        visible_counts_exact=all(step['visible_exact'] for step in pairs),
        note=('visible counts are exactly equal; other quantities are not. This '
              'harness exercises render/DeferredScalars/GaussianModel optimizer/'
              'extend_xyz, but it does not execute the train_slam.py loop, so a '
              'passing per-quantity check would still be insufficient to accept '
              'the training wiring.'),
    )
    return _write(payload, out, payload['ok'])


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(ROOT / 'output/s6/gs_host_b7/'
                                             'analysis/b7_defer_equiv.json'))
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--from-json', default='',
                        help='derive the per-quantity verdict from an existing '
                             'raw JSON instead of running the GPU harness')
    args = parser.parse_args(argv)
    if args.from_json:
        return _revise_from_json(args.from_json, args.out)
    if not torch.cuda.is_available():
        raise SystemExit('CUDA required for the equivalence harness')
    off_a = _run(args.seed, False)
    off_b = _run(args.seed, False)
    on = _run(args.seed, True)
    raw_steps = []
    for step in range(2):
        raw_steps.append(dict(
            step=step + 1,
            off_repeat=_diff(off_a[step], off_b[step]),
            on_vs_off=_diff(off_a[step], on[step]),
            visible_off=off_a[step]['visible'],
            visible_on=on[step]['visible']))
    pairs, failures = _summarise(raw_steps)
    payload = dict(
        schema='gs-b7-defer-equiv-v1', seed=args.seed,
        torch=torch.__version__, device=torch.cuda.get_device_name(0),
        steps=pairs, failing_quantities=failures,
        failing_quantity_count=len(failures),
        ok=not failures,
        verdict=('per-quantity check failed for at least one quantity'
                 if failures else
                 'every quantity is within its own OFF self-repeat error'),
        note=('per-quantity rule: ON-vs-OFF must not exceed the same quantity\'s '
              'OFF self-repeat error; a global maximum is invalid because rotation '
              'dominates it. Visible counts are reported separately.'),
    )
    return _write(payload, args.out, payload['ok'])


if __name__ == '__main__':
    raise SystemExit(main())
