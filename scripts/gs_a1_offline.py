#!/usr/bin/env python3
"""GS-A1: four-arm offline breakout from the frozen S4 checkpoint (plan §13).

Arms (single seed 0, one 3000-effective-step continuation each from the same
``terminal_002359.pth`` and restored Adam state):

* ``L``  geometry unlock: xyz LR ``1.6e-4*scale -> 1.6e-5*scale`` exponential
  over 3000 steps, local steps 300..2700 every 300 a *pre-budgeted* clone/split
  pass (grad threshold 3e-4, candidate ordering by gradient desc then index,
  hard cap ``N <= 200000``), no opacity reset, no prune, no merge.
* ``SL`` L + start-up shrink of every surfel whose ``max(s1,s2) > 0.3 m`` to
  ``max = 0.15 m`` (both axes scaled by the same factor, log-scale written back,
  Adam moments untouched) and a per-step hard limit ``max(s1,s2) <= 0.25 m``.
* ``PL`` L + one zero-initialised 6-DoF left perturbation ``dxi`` per train
  camera (first train camera anchored). ``Tcw' = exp(dxi^) Tcw``. The dxi only
  receives the RGB+SSIM photometric gradient plus an analytic prior; the GS
  geometry (depth) term is evaluated on the original pose and never touches dxi.
  The CUDA rasteriser backward has no view-matrix gradient, so the pose
  gradient is a 6-direction central finite difference (eps_t=1e-3 m,
  eps_r=1e-4 rad).  ``B0`` is the audited D2-A' arm and is *reused*, not rerun;
  ``--probe-b0`` replays its first N steps only to prove the current source is
  still on the A' path.

Evaluation follows the frozen §12.7 contract: full frames, no mask, per-image
RGB MSE -> PSNR then set mean; SSIM is the project SSIM per image then set mean.
All arms are evaluated on 394 train + fixed-40 at local 0/1000/2000/3000; the
last-98 set of the frozen B1/B2 manifest is a diagnostic only.  No test RGB is
ever used for training, tuning or pose fitting.
"""
import argparse
import bisect
import csv
import hashlib
import json
import math
import statistics
import sys
import time
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_q6d_d2_offline_arms as d2  # noqa: E402

EXPECTED_CHECKPOINT_SHA256 = d2.EXPECTED_CHECKPOINT_SHA256
EXPECTED_ITERATION = d2.EXPECTED_ITERATION
EXPECTED_N_GAUSSIANS = d2.EXPECTED_N_GAUSSIANS
EXPECTED_TRAIN = d2.EXPECTED_TRAIN
EXPECTED_EVAL = d2.EXPECTED_EVAL
EXPECTED_SEQUENCE_SHA256 = (
    'ace3324b988da21569f5f3abf7a9583c46b6154ab0d4750e17cca31940d3827e')
TRAIN_SLAM = ROOT / 'train_slam.py'
DEPTH_FUNC = '_compute_lidar_depth_loss'
LAMBDA_DEPTH_EARLY = 0.1
LAMBDA_DEPTH_LATE = 0.05
LAMBDA_DEPTH_SWITCH_ITER = 3000
DEPTH_DELTA = 0.2
DEPTH_MIN_ALPHA = 0.5

# The checkpoint stores ``spatial_lr_scale = 1.0`` because the online
# ``extend_xyz`` path later overwrote the bootstrap value.  The *effective* S4
# training scale is the one the audited D2-A' runner used:
# ``FIXED_LRS['xyz'] = 1.6e-4 * 3.480994504595828``.  plan §13 A1-2 asks for
# ``1.6e-4*spatial_lr_scale -> 1.6e-5*spatial_lr_scale`` while also keeping
# "the rest of the A' LR unchanged"; using the raw 1.0 field would silently cut
# the L arm's start LR by 3.48x relative to B0, so SPATIAL_LR_SCALE is the
# effective A' scale (reported explicitly in prepare.json).
SPATIAL_LR_SCALE = d2.FIXED_LRS['xyz'] / 1.6e-4
XYZ_LR_INIT = 1.6e-4 * SPATIAL_LR_SCALE
XYZ_LR_FINAL = 1.6e-5 * SPATIAL_LR_SCALE

POINT_BUDGET = 200000
DENSIFY_GRAD_THRESHOLD = 0.0003
DENSIFY_LOCAL_STEPS = tuple(range(300, 2701, 300))
SCENE_EXTENT = d2.S4_EXTENT            # same extent as the audited D2 B/C arms
PERCENT_DENSE = 0.01                   # _args_defaults().percent_dense

SHRINK_ABOVE = 0.30
SHRINK_TO = 0.15
SCALE_HARD_MAX = 0.25

POSE_LR = 1e-4
POSE_PRIOR = 1e-3
POSE_TRANS_SCALE = 0.02               # m
POSE_ROT_SCALE = math.radians(0.5)    # rad
FD_EPS = (1e-3, 1e-3, 1e-3, 1e-4, 1e-4, 1e-4)   # m, m, m, rad, rad, rad

ARM_CONFIG = {
    'L': dict(densify=True, scale=False, pose=False),
    'SL': dict(densify=True, scale=True, pose=False),
    'PL': dict(densify=True, scale=False, pose=True),
    'B0': dict(densify=False, scale=False, pose=False),        # reused artifact
    'B0probe': dict(densify=False, scale=False, pose=False),   # 25-step replay only
}

LOG_FIELDS = [
    'arm', 'local_step', 'global_step', 'train_index', 'uid', 'image_md5',
    'loss_total', 'loss_rgb', 'l1', 'ssim', 'loss_depth_huber', 'lambda_depth',
    'depth_valid_pixels', 'depth_skipped', 'finite_loss', 'finite_grad',
    'gaussian_grad_present', 'gaussian_updated', 'n_gaussians', 'xyz_lr',
    'max_scale_axis01', 'scale_hard_hits', 'fd_sec', 'pose_grad_t', 'pose_grad_r',
    'pose_delta_t', 'pose_delta_r', 'pose_prior', 'step_sec',
    'cuda_allocated_bytes', 'cuda_reserved_bytes', 'topology_event',
]
TOPO_FIELDS = [
    'arm', 'local_step', 'global_step', 'n_before', 'n_candidates',
    'n_cand_clone', 'n_cand_split', 'n_allowed', 'n_clone', 'n_split_parents',
    'n_split_new', 'n_after', 'net_gain', 'capped',
]
EVAL_FIELDS = [
    'arm', 'step', 'split', 'uid', 'ordinal', 'image_md5', 'source_time',
    'psnr_raw', 'ssim_raw', 'mse_raw', 'sse_raw', 'n_elements',
    'psnr_corr', 'ssim_corr', 'mse_corr', 'sse_corr',
    'pose_left_uid', 'pose_right_uid', 'pose_weight', 'pose_source',
    'alpha_mean', 'alpha_p50', 'alpha_lt_0_5_frac',
]


def _utc_now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path, payload):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _dist(values):
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if not vals:
        return dict(n=0)
    return dict(n=len(vals), min=min(vals), median=statistics.median(vals),
                mean=statistics.mean(vals), max=max(vals))


def _extract_depth_loss(path):
    import ast
    source = Path(path).read_text()
    tree = ast.parse(source)
    nodes = [n for n in tree.body
             if isinstance(n, ast.FunctionDef) and n.name == DEPTH_FUNC]
    if len(nodes) != 1:
        raise SystemExit('expected exactly one %s in %s' % (DEPTH_FUNC, path))
    segment = ast.get_source_segment(source, nodes[0])
    namespace = {}
    exec(compile('import torch\n\n' + segment + '\n', str(path) + ':ast', 'exec'), namespace)
    return namespace[DEPTH_FUNC], hashlib.sha256(segment.encode()).hexdigest()


def _load_depth(depth_dir, manifest):
    depth_dir = Path(depth_dir)
    summary = json.loads((depth_dir / 'summary.json').read_text())
    rows = [json.loads(line) for line in open(depth_dir / 'per_frame.jsonl')]
    npz = np.load(depth_dir / 'depth_maps.npz')
    depths = npz['depth']
    validity = npz['valid']
    if len(rows) != len(manifest['train']) or depths.shape[0] != len(rows):
        raise SystemExit('depth frames do not cover the 394 train cameras')
    by_index = {}
    for position, row in enumerate(rows):
        index = int(row['train_index'])
        entry = manifest['train'][index]
        if row['image_md5'] != entry['image_md5']:
            raise SystemExit('depth image md5 mismatch at train_index %d' % index)
        by_index[index] = dict(depth=depths[position], valid=validity[position],
                               valid_pixels=int(row['valid_pixels']))
    if sorted(by_index) != list(range(len(manifest['train']))):
        raise SystemExit('depth train_index coverage is not contiguous')
    return summary, by_index


def _sequence_sha(sequence):
    return hashlib.sha256(
        ','.join(str(r['train_index']) for r in sequence).encode()).hexdigest()


def _checkpoint_identity(checkpoint):
    import torch
    ckpt_sha = _sha256_file(checkpoint)
    model_args, iteration = torch.load(str(checkpoint), map_location='cpu', weights_only=False)
    return dict(ckpt_sha=ckpt_sha, iteration=int(iteration),
                n_gaussians=int(model_args[1].shape[0]),
                stored_spatial_lr_scale=float(model_args[11]))


def _prepare(args):
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    problems = []
    ident = _checkpoint_identity(args.checkpoint)
    if ident['ckpt_sha'] != EXPECTED_CHECKPOINT_SHA256:
        problems.append('checkpoint sha256 mismatch: %s' % ident['ckpt_sha'])
    if ident['iteration'] != EXPECTED_ITERATION:
        problems.append('checkpoint iteration %s != %s'
                        % (ident['iteration'], EXPECTED_ITERATION))
    if ident['n_gaussians'] != EXPECTED_N_GAUSSIANS:
        problems.append('checkpoint Gaussian count %s != %s'
                        % (ident['n_gaussians'], EXPECTED_N_GAUSSIANS))
    manifest = json.loads(Path(args.camera_manifest).read_text())
    if len(manifest['train']) != EXPECTED_TRAIN or len(manifest['eval']) != EXPECTED_EVAL:
        problems.append('camera manifest is not 394 train + 40 eval')
    for split in ('train', 'eval'):
        for entry in manifest[split]:
            path = Path(entry['image_path'])
            if not path.is_file():
                problems.append('%s image missing %s' % (split, entry.get('uid')))
            elif d2._md5_uint8(d2._load_rgb(path)) != entry['image_md5']:
                problems.append('%s image md5 mismatch %s' % (split, entry.get('uid')))
    sequence = d2._make_sequence(int(args.steps), int(args.seed), manifest['train'])
    seq_sha = _sequence_sha(sequence)
    if seq_sha != EXPECTED_SEQUENCE_SHA256:
        problems.append('sequence sha256 mismatch: %s' % seq_sha)
    depth_summary, _depth = _load_depth(args.depth_dir, manifest)
    _fn, depth_func_sha = _extract_depth_loss(TRAIN_SLAM)
    fixed = json.loads(Path(args.fixed40_manifest).read_text())
    if len(fixed.get('cameras', [])) != EXPECTED_EVAL:
        problems.append('fixed40 manifest is not 40 cameras')

    # D2-A' artifacts reused as B0 (never regenerated).
    a_run = Path(args.a_prime_run)
    a_files = {name: a_run / name for name in (
        'train_log_A_prime.csv', 'eval_A_prime_step0000.csv',
        'eval_A_prime_step1000.csv', 'eval_A_prime_step2000.csv',
        'eval_A_prime_step3000.csv', 'summary_A_prime.json',
        'final_A_prime.pth')}
    a_hashes = {}
    for name, path in a_files.items():
        if not path.is_file():
            problems.append('A-prime artifact missing: %s' % name)
        else:
            a_hashes[name] = _sha256_file(path)
    report = dict(
        schema='gs-a1-prepare-v1', generated_utc=_utc_now(),
        checkpoint=dict(path=str(Path(args.checkpoint).resolve()), **ident,
                        active_sh_degree_target=2),
        manifest=dict(path=str(Path(args.camera_manifest).resolve()),
                      train=len(manifest['train']), eval=len(manifest['eval'])),
        sequence=dict(n=len(sequence), seed=int(args.seed), sha256=seq_sha,
                      expected_sha256=EXPECTED_SEQUENCE_SHA256,
                      first_two=[sequence[0]['uid'], sequence[1]['uid']],
                      last=sequence[-1]['uid']),
        depth=dict(dir=str(Path(args.depth_dir).resolve()),
                   schema=depth_summary.get('schema'),
                   frames=depth_summary.get('frames'),
                   zero_valid_frames=depth_summary.get('frames_zero_valid')),
        depth_loss=dict(function=DEPTH_FUNC, function_sha256=depth_func_sha,
                        train_slam_sha256=_sha256_file(TRAIN_SLAM),
                        delta=DEPTH_DELTA, min_alpha=DEPTH_MIN_ALPHA,
                        lambda_early=LAMBDA_DEPTH_EARLY, lambda_late=LAMBDA_DEPTH_LATE,
                        switch_iter=LAMBDA_DEPTH_SWITCH_ITER,
                        lambda_normal=0.0, lambda_dist=0.0,
                        rgb='0.8*L1 + 0.2*(1-SSIM)'),
        lr=dict(spatial_lr_scale=SPATIAL_LR_SCALE,
                checkpoint_stored_spatial_lr_scale=ident['stored_spatial_lr_scale'],
                xyz_lr_init=XYZ_LR_INIT, xyz_lr_final=XYZ_LR_FINAL,
                schedule='exponential over local steps 1..%d' % int(args.steps),
                other=d2.FIXED_LRS),
        topology=dict(point_budget=POINT_BUDGET,
                      densify_grad_threshold=DENSIFY_GRAD_THRESHOLD,
                      local_steps=list(DENSIFY_LOCAL_STEPS),
                      scene_extent=SCENE_EXTENT, percent_dense=PERCENT_DENSE,
                      split_ratio='original densify_and_split N=2 / 0.8N scaling',
                      prune='NONE', merge='NONE', opacity_reset='OFF'),
        scale=dict(shrink_above=SHRINK_ABOVE, shrink_to=SHRINK_TO,
                   hard_max=SCALE_HARD_MAX),
        pose=dict(lr=POSE_LR, prior=POSE_PRIOR, trans_scale=POSE_TRANS_SCALE,
                  rot_scale_deg=0.5, fd_eps=FD_EPS, anchor_index=0,
                  gradient='6-direction central finite difference (rasteriser has no '
                           'viewmatrix gradient)'),
        a_prime_reuse=dict(run_dir=str(a_run.resolve()), sha256=a_hashes),
        problems=problems, ok=not problems,
    )
    _write_json(out / 'prepare.json', report)
    _write_json(out / 'runtime_source_sha.json', dict(
        schema='gs-a1-runtime-source-v1', generated_utc=_utc_now(),
        files={rel: _sha256_file(ROOT / rel) for rel in (
            'train_slam.py', 'scripts/gs_a1_offline.py',
            'scripts/gs_q6d_d2_offline_arms.py',
            'scripts/gs_q4_render_all.py', 'scripts/gs_q1_render_quality.py',
            'scene/gaussian_model.py', 'scene/cameras.py',
            'gaussian_renderer/__init__.py', 'utils/loss_utils.py',
            'utils/point_utils.py')}))
    if problems:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2
    return 0


# --------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------
def _skew(w):
    import torch
    zero = torch.zeros((), device=w.device, dtype=w.dtype)
    return torch.stack([
        torch.stack([zero, -w[2], w[1]]),
        torch.stack([w[2], zero, -w[0]]),
        torch.stack([-w[1], w[0], zero]),
    ])


def _rotation_from_rotvec(w):
    import torch
    theta = torch.sqrt((w * w).sum())
    if float(theta) < 1e-8:
        return torch.eye(3, device=w.device, dtype=w.dtype) + _skew(w)
    axis = w / theta
    K = _skew(axis)
    return (torch.eye(3, device=w.device, dtype=w.dtype)
            + torch.sin(theta) * K + (1.0 - torch.cos(theta)) * (K @ K))


def _perturbed_camera(cam, delta, copy_attrs=True):
    """Return a camera-like object with ``Tcw' = exp(delta^) Tcw``.

    ``delta`` is a 6-vector ``[dt(3), dtheta(3)]``; rotation first, then the
    metric translation (left Jacobian ~ I at our 1e-3 m / 1e-4 rad scale).
    A zero delta returns the original camera object unchanged so that step 0 /
    raw evaluation is byte-identical to the A' path.
    """
    import torch
    if float(delta.abs().max()) == 0.0:
        return cam
    w2c = cam.world_view_transform.detach().T.to(torch.float32)
    rot = _rotation_from_rotvec(delta[3:6].to(torch.float32))
    step = torch.eye(4, device=w2c.device, dtype=torch.float32)
    step[:3, :3] = rot
    step[:3, 3] = delta[:3].to(torch.float32)
    w2c = step @ w2c
    out = types.SimpleNamespace()
    for name in ('FoVx', 'FoVy', 'image_height', 'image_width', 'original_image',
                 'znear', 'zfar', 'image_name', 'uid', 'intrinsics', 'frame_uid',
                 'image_md5', 'ts', 'header_ts', 'odom_header_ts'):
        if hasattr(cam, name):
            setattr(out, name, getattr(cam, name))
    out.world_view_transform = w2c.T.contiguous()
    out.full_proj_transform = out.world_view_transform @ cam.projection_matrix
    out.camera_center = torch.linalg.inv(out.world_view_transform)[3, :3]
    return out


class PoseTable:
    """One zero-initialised 6-DoF left perturbation per train camera."""

    def __init__(self, n_train, anchor_index=0, device='cuda'):
        import torch
        from torch import nn
        self.n_train = int(n_train)
        self.anchor_index = int(anchor_index)
        self.params = {}
        for index in range(self.n_train):
            if index == self.anchor_index:
                continue
            self.params[index] = nn.Parameter(torch.zeros(6, device=device))
        self.optimizer = torch.optim.Adam(list(self.params.values()), lr=POSE_LR)

    def delta(self, index):
        import torch
        if index == self.anchor_index:
            return torch.zeros(6, device='cuda')
        return self.params[index]

    def apply(self, cam, index):
        return _perturbed_camera(cam, self.delta(index))

    def prior(self, index):
        import torch
        if index == self.anchor_index:
            return torch.zeros((), device='cuda')
        params = self.params[index]
        return POSE_PRIOR * torch.mean(
            (params[:3] / POSE_TRANS_SCALE) ** 2
            + (params[3:] / POSE_ROT_SCALE) ** 2)

    def stats(self):
        import torch
        if not self.params:
            return dict(n=0)
        deltas = torch.stack([p.detach() for p in self.params.values()])
        trans = deltas[:, :3].norm(dim=1)
        rot = deltas[:, 3:].norm(dim=1)
        return dict(
            n=int(deltas.shape[0]),
            anchor_index=int(self.anchor_index),
            trans_norm=_dist(trans.cpu().tolist()),
            rot_norm_rad=_dist(rot.cpu().tolist()),
            rot_norm_deg=_dist((rot * 180.0 / math.pi).cpu().tolist()),
            trans_max_index=int(trans.argmax().item()),
            rot_max_index=int(rot.argmax().item()),
            over_5cm=int((trans > 0.05).sum().item()),
            over_2deg=int((rot > math.radians(2.0)).sum().item()),
            nonzero=int((deltas.abs().max(dim=1).values > 0).sum().item()),
        )

    def save(self, path):
        import torch
        torch.save(dict(
            anchor_index=int(self.anchor_index),
            deltas={int(i): p.detach().cpu() for i, p in self.params.items()},
        ), str(path))


def _pose_interpolation(eval_times, train_manifest, pose_table):
    """Linear interpolation of the same left delta by source time; clamp outside."""
    times = [float(e['source_time']) for e in train_manifest]
    assoc = []
    for ordinal, raw_t in enumerate(eval_times):
        t = float(raw_t)
        if t <= times[0]:
            left = right = 0
            weight = 0.0
        elif t >= times[-1]:
            left = right = len(times) - 1
            weight = 0.0
        else:
            right = bisect.bisect_left(times, t)
            if right < len(times) and abs(times[right] - t) < 1e-12:
                left = right
                weight = 0.0
            else:
                left = right - 1
                weight = (t - times[left]) / (times[right] - times[left])
        assoc.append(dict(ordinal=ordinal, t=t, left_index=left, right_index=right,
                          weight=weight, left_uid=int(train_manifest[left]['uid']),
                          right_uid=int(train_manifest[right]['uid']),
                          source=('left' if left == right else 'interpolated')))
    return assoc


def _interpolated_delta(pose_table, assoc):
    import torch
    left, right, weight = assoc['left_index'], assoc['right_index'], assoc['weight']
    if left == right or float(weight) == 0.0:
        return pose_table.delta(left)
    return (1.0 - float(weight)) * pose_table.delta(left) + float(weight) * pose_table.delta(right)


def _alpha_stats(alpha):
    arr = alpha.detach().float().cpu().numpy().reshape(-1)
    return dict(alpha_mean=float(arr.mean()), alpha_p50=float(np.percentile(arr, 50)),
                alpha_lt_0_5_frac=float((arr < 0.5).mean()))


def _scale_stats(gaussians):
    import torch
    with torch.no_grad():
        scale = gaussians.get_scaling
        axis = scale[:, :2].max(dim=1).values
        vals = axis.detach().float().cpu().numpy()
    return dict(
        n=int(vals.shape[0]),
        axis01_min=float(vals.min()), axis01_median=float(np.median(vals)),
        axis01_p95=float(np.percentile(vals, 95)),
        axis01_p99=float(np.percentile(vals, 99)), axis01_max=float(vals.max()),
        frac_gt_0_30=float((vals > SHRINK_ABOVE).mean()),
        frac_gt_0_25=float((vals > SCALE_HARD_MAX).mean()),
        frac_gt_0_15=float((vals > SHRINK_TO).mean()),
    )


def _initial_scale_shrink(gaussians):
    import torch
    with torch.no_grad():
        before = _scale_stats(gaussians)
        scale = gaussians.get_scaling[:, :2]
        mx = scale.max(dim=1).values
        mask = mx > SHRINK_ABOVE
        n = int(mask.sum().item())
        if n:
            factor = SHRINK_TO / mx[mask]
            new_axes = scale[mask] * factor[:, None]
            gaussians._scaling.data[mask, :2] = gaussians.scaling_inverse_activation(new_axes)
        after = _scale_stats(gaussians)
    return dict(n_shrunk=n, frac_shrunk=float(n / before['n']), before=before, after=after)


def _hard_scale_limit(gaussians):
    import torch
    with torch.no_grad():
        scale = gaussians.get_scaling[:, :2]
        mx = scale.max(dim=1).values
        mask = mx > SCALE_HARD_MAX
        n = int(mask.sum().item())
        if n:
            factor = SCALE_HARD_MAX / mx[mask]
            gaussians._scaling.data[mask, :2] = gaussians.scaling_inverse_activation(
                scale[mask] * factor[:, None])
        current_max = float(mx.max().item()) if mx.numel() else 0.0
    return n, current_max


def _controlled_densify(gaussians, step, budget):
    """Pre-budgeted clone/split with no prune, ordered by grad desc then index."""
    import torch
    n_before = int(gaussians.get_xyz.shape[0])
    grads = gaussians.xyz_gradient_accum / gaussians.denom
    grads = torch.nan_to_num(grads, nan=0.0, posinf=0.0, neginf=0.0)
    flat = grads.reshape(-1)
    selected = flat >= DENSIFY_GRAD_THRESHOLD
    scale_max = gaussians.get_scaling.max(dim=1).values
    split_type = scale_max > PERCENT_DENSE * SCENE_EXTENT
    cand_clone = int((selected & ~split_type).sum().item())
    cand_split = int((selected & split_type).sum().item())
    n_candidates = cand_clone + cand_split
    allowed = max(0, int(budget) - n_before)
    cand_index = torch.nonzero(selected, as_tuple=False).flatten()
    if cand_index.numel() and allowed > 0:
        order = torch.argsort(flat[cand_index], descending=True, stable=True)
        chosen = cand_index[order][:allowed]
    else:
        chosen = cand_index[:0]
    masked = torch.zeros_like(flat)
    masked[chosen] = flat[chosen]
    masked = masked.reshape(-1, 1)
    n_clone = int(gaussians.densify_and_clone(masked, DENSIFY_GRAD_THRESHOLD, SCENE_EXTENT))
    n_split_parents, n_split_new = gaussians.densify_and_split(
        masked, DENSIFY_GRAD_THRESHOLD, SCENE_EXTENT)
    n_after = int(gaussians.get_xyz.shape[0])
    return dict(
        arm=None, local_step=int(step), global_step=EXPECTED_ITERATION + int(step),
        n_before=n_before, n_candidates=n_candidates, n_cand_clone=cand_clone,
        n_cand_split=cand_split, n_allowed=allowed, n_clone=n_clone,
        n_split_parents=int(n_split_parents), n_split_new=int(n_split_new),
        n_after=n_after, net_gain=n_after - n_before,
        capped=bool(n_candidates > allowed),
    )


def _xyz_lr_for_step(step, steps):
    frac = float(step) / float(steps)
    return XYZ_LR_INIT * (XYZ_LR_FINAL / XYZ_LR_INIT) ** frac


def _set_xyz_lr(gaussians, lr):
    for group in gaussians.optimizer.param_groups:
        if group['name'] == 'xyz':
            group['lr'] = lr
            return
    raise RuntimeError('no xyz parameter group')


def _photometric_loss(raw, gt):
    from utils.loss_utils import ssim as project_ssim
    l1 = (raw - gt).abs().mean()
    ssim_value = project_ssim(raw[None], gt[None])
    return d2.LAMBDA_L1 * l1 + d2.LAMBDA_DSSIM * (1.0 - ssim_value), l1, ssim_value


def _finite_gaussian_grads(gaussians):
    import torch
    for group in gaussians.optimizer.param_groups:
        for param in group['params']:
            if param.grad is not None and not bool(torch.isfinite(param.grad).all().item()):
                return False
    return True


# --------------------------------------------------------------------------
# evaluation (frozen §12.7 contract: full frame, per-image MSE -> PSNR mean)
# --------------------------------------------------------------------------
def _agg(rows, psnr_key='psnr_raw', ssim_key='ssim_raw', sse_key='sse_raw'):
    vals = [float(r[psnr_key]) for r in rows if r.get(psnr_key) not in ('', None)]
    ssim_vals = [float(r[ssim_key]) for r in rows if r.get(ssim_key) not in ('', None)]
    sse = sum(float(r[sse_key]) for r in rows if r.get(sse_key) not in ('', None))
    n = sum(int(r['n_elements']) for r in rows)
    return dict(
        n_frames=len(rows),
        psnr_mean=statistics.mean(vals) if vals else None,
        psnr_median=statistics.median(vals) if vals else None,
        psnr_min=min(vals) if vals else None,
        psnr_max=max(vals) if vals else None,
        ssim_mean=statistics.mean(ssim_vals) if ssim_vals else None,
        psnr_pooled=(-10.0 * math.log10(sse / n)) if n else None,
    )


def _metric_row(raw, gt, corrected, *, split, uid, ordinal, entry, arm, step,
                pose_info, alpha):
    import torch
    from utils.rgb_metrics import metric_record
    from utils.loss_utils import ssim as project_ssim
    raw_c = torch.clamp(raw, 0.0, 1.0)
    gt_c = torch.clamp(gt, 0.0, 1.0)
    rec = metric_record(raw_c, gt_c, mask_id='full', image_md5=entry['image_md5'])
    source_time = float(entry.get('source_time', entry.get('header_time_sec', 0.0)))
    row = dict(
        arm=arm, step=int(step), split=split, uid=int(uid), ordinal=int(ordinal),
        image_md5=entry['image_md5'], source_time=source_time,
        psnr_raw=float(rec['psnr']),
        ssim_raw=float(project_ssim(raw_c[None], gt_c[None]).item()),
        mse_raw=float(rec['mse_rgb']), sse_raw=float(rec['sse_rgb']),
        n_elements=int(rec['n_elements']),
        alpha_mean=alpha['alpha_mean'], alpha_p50=alpha['alpha_p50'],
        alpha_lt_0_5_frac=alpha['alpha_lt_0_5_frac'],
    )
    if corrected is None:
        target = raw_c
    else:
        target = torch.clamp(corrected, 0.0, 1.0)
    rec_c = metric_record(target, gt_c, mask_id='full', image_md5=entry['image_md5'])
    row.update(
        psnr_corr=float(rec_c['psnr']),
        ssim_corr=float(project_ssim(target[None], gt_c[None]).item()),
        mse_corr=float(rec_c['mse_rgb']), sse_corr=float(rec_c['sse_rgb']),
    )
    if pose_info is None:
        row.update(pose_left_uid='', pose_right_uid='', pose_weight='', pose_source='none')
    else:
        row.update(pose_left_uid=int(pose_info['left_uid']),
                   pose_right_uid=int(pose_info['right_uid']),
                   pose_weight=float(pose_info['weight']),
                   pose_source=str(pose_info['source']))
    return row


def _evaluate(arm, step, gaussians, train_cameras, eval_cameras, eval_times,
              train_manifest, eval_manifest, pose, pose_assoc, out_dir, pipe,
              background):
    import torch
    from gaussian_renderer import render
    rows = []
    for entry, cam in zip(train_manifest, train_cameras):
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            raw = rets['render']
            gt = cam.original_image.to(raw.device)
            alpha = _alpha_stats(rets['rend_alpha'])
            corrected = None
            pose_info = None
            if pose is not None:
                index = int(entry['_index'])
                params = pose.delta(index)
                pose_info = dict(left_uid=int(entry['uid']), right_uid=int(entry['uid']),
                                 weight=1.0, source='own')
                if float(params.abs().max()) > 0.0:
                    pcam = _perturbed_camera(cam, params)
                    corrected = render(pcam, gaussians, pipe, background,
                                       scaling_modifier=1.0)['render']
            row = _metric_row(raw, gt, corrected, split='train', uid=int(entry['uid']),
                              ordinal=-1, entry=entry, arm=arm, step=step,
                              pose_info=pose_info, alpha=alpha)
        rows.append(row)
    for ordinal, (entry, cam) in enumerate(zip(eval_manifest['cameras'], eval_cameras)):
        with torch.no_grad():
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            raw = rets['render']
            gt = cam.original_image.to(raw.device)
            alpha = _alpha_stats(rets['rend_alpha'])
            corrected = None
            pose_info = None
            if pose is not None:
                assoc = pose_assoc[ordinal]
                pose_info = assoc
                params = _interpolated_delta(pose, assoc)
                if float(params.abs().max()) > 0.0:
                    pcam = _perturbed_camera(cam, params)
                    corrected = render(pcam, gaussians, pipe, background,
                                       scaling_modifier=1.0)['render']
            row = _metric_row(raw, gt, corrected, split='eval', uid=ordinal,
                              ordinal=ordinal, entry=entry, arm=arm, step=step,
                              pose_info=pose_info, alpha=alpha)
        rows.append(row)
    with open(out_dir / ('eval_%s_step%04d.csv' % (arm, step)), 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=EVAL_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    train_rows = [r for r in rows if r['split'] == 'train']
    eval_rows = [r for r in rows if r['split'] == 'eval']
    summary = dict(
        arm=arm, step=int(step), n_gaussians=int(gaussians.get_xyz.shape[0]),
        train_raw=_agg(train_rows, 'psnr_raw', 'ssim_raw', 'sse_raw'),
        train_corr=_agg(train_rows, 'psnr_corr', 'ssim_corr', 'sse_corr'),
        eval_raw=_agg(eval_rows, 'psnr_raw', 'ssim_raw', 'sse_raw'),
        eval_corr=_agg(eval_rows, 'psnr_corr', 'ssim_corr', 'sse_corr'),
        scale=_scale_stats(gaussians),
        alpha_train=dict(mean=statistics.mean(r['alpha_mean'] for r in train_rows),
                         lt_0_5_frac=statistics.mean(r['alpha_lt_0_5_frac'] for r in train_rows)),
        alpha_eval=dict(mean=statistics.mean(r['alpha_mean'] for r in eval_rows),
                        lt_0_5_frac=statistics.mean(r['alpha_lt_0_5_frac'] for r in eval_rows)),
    )
    return summary


# --------------------------------------------------------------------------
# pose finite-difference gradient
# --------------------------------------------------------------------------
def _pose_gradient(pose, index, cam, gt, gaussians, pipe, background):
    """6-direction central difference of the RGB+SSIM loss w.r.t. dxi.

    The CUDA rasteriser has no view-matrix gradient, so the parameter gradient
    is measured, never read from ``requires_grad`` plumbing.
    """
    import torch
    from gaussian_renderer import render
    started = time.time()
    param = pose.params[index]
    base = param.detach()
    grads = torch.zeros(6, device='cuda')
    with torch.no_grad():
        for j in range(6):
            for sign in (1.0, -1.0):
                delta = base.clone()
                delta[j] += sign * FD_EPS[j]
                pcam = _perturbed_camera(cam, delta)
                raw = render(pcam, gaussians, pipe, background,
                             scaling_modifier=1.0)['render']
                loss, _l1, _ssim = _photometric_loss(raw, gt.to(raw.device))
                grads[j] += (sign * float(loss.item())) / (2.0 * FD_EPS[j])
    param.grad = grads
    prior = pose.prior(index)
    prior.backward()
    return grads, float(prior.detach().item()), time.time() - started


# --------------------------------------------------------------------------
# one arm
# --------------------------------------------------------------------------
def _train_arm(arm, args, manifest, train_cameras, eval_cameras, eval_manifest,
               sequence, out_dir, depth_by_index, depth_loss_fn, pipe, background):
    import torch
    from gaussian_renderer import render
    cfg = ARM_CONFIG[arm]
    d2._set_seed(int(args.seed))
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    gaussians, checkpoint_iteration = d2._load_model(args)
    if int(gaussians.active_sh_degree) != 2:
        raise SystemExit('active SH is not 2 after restore')
    initial_digest = d2._tensor_digest(gaussians)
    shrink_report = _initial_scale_shrink(gaussians) if cfg['scale'] else None
    pose = PoseTable(EXPECTED_TRAIN) if cfg['pose'] else None
    eval_times = [float(e['header_time_sec']) for e in eval_manifest['cameras']]
    pose_assoc = _pose_interpolation(eval_times, manifest['train'], pose) if pose else None
    if pose_assoc is not None:
        with open(out_dir / ('pose_interpolation_%s.csv' % arm), 'w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(pose_assoc[0].keys()))
            writer.writeheader()
            writer.writerows(pose_assoc)

    log_rows = []
    topology_rows = []
    eval_summaries = []
    digest_rows = []
    depth_tensors = {}
    scale_hits_total = 0
    arm_started = time.time()
    eval_sec = 0.0
    train_sec = 0.0
    fd_sec_total = 0.0

    log_stream = open(out_dir / ('train_log_%s.csv' % arm), 'w', newline='')
    log_writer = csv.DictWriter(log_stream, fieldnames=LOG_FIELDS)
    log_writer.writeheader()
    topo_stream = open(out_dir / ('topology_%s.csv' % arm), 'w', newline='')
    topo_writer = csv.DictWriter(topo_stream, fieldnames=TOPO_FIELDS)
    topo_writer.writeheader()

    eval_steps = set(int(s) for s in args.eval_steps)

    def _eval(step):
        nonlocal eval_sec
        t0 = time.time()
        summary = _evaluate(arm, step, gaussians, train_cameras, eval_cameras,
                            eval_times, manifest['train'], eval_manifest, pose,
                            pose_assoc, out_dir, pipe, background)
        summary['eval_sec'] = time.time() - t0
        summary['cuda'] = dict(allocated=int(torch.cuda.memory_allocated()),
                               reserved=int(torch.cuda.memory_reserved()),
                               peak_allocated=int(torch.cuda.max_memory_allocated()),
                               peak_reserved=int(torch.cuda.max_memory_reserved()))
        summary['pose'] = pose.stats() if pose is not None else None
        summary['scale_hits_total'] = int(scale_hits_total)
        eval_sec += summary['eval_sec']
        eval_summaries.append(summary)
        digest = d2._tensor_digest(gaussians)
        previous = (digest_rows[-1]['gaussian_digest']['combined_sha256']
                    if digest_rows else None)
        digest_rows.append(dict(step=int(step), gaussian_digest=digest,
                                changed_since_previous=(None if previous is None
                                                        else digest['combined_sha256'] != previous),
                                pose_norms=(pose.stats() if pose is not None else None)))
        return summary

    try:
        if 0 in eval_steps:
            _eval(0)
        for local in range(1, int(args.steps) + 1):
            if time.time() > args._deadline:
                raise SystemExit('wall limit reached at local step %d' % local)
            seq_row = sequence[local - 1]
            index = int(seq_row['train_index'])
            cam = train_cameras[index]
            entry = manifest['train'][index]
            global_step = EXPECTED_ITERATION + local
            xyz_lr = (d2.FIXED_LRS['xyz'] if arm in ('B0', 'B0probe')
                      else _xyz_lr_for_step(local, int(args.steps)))
            _set_xyz_lr(gaussians, xyz_lr)
            if index not in depth_tensors:
                depth_tensors[index] = torch.from_numpy(
                    np.ascontiguousarray(depth_by_index[index]['depth'], dtype=np.float32)).cuda()
            lidar_depth = depth_tensors[index]
            t0 = time.time()
            gt = cam.original_image
            if cfg['pose']:
                pcam = _perturbed_camera(cam, pose.delta(index))
                rets = render(pcam, gaussians, pipe, background, scaling_modifier=1.0)
                raw = rets['render']
                rgb_loss, l1, ssim_value = _photometric_loss(raw, gt.to(raw.device))
                geo = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
                depth_state = depth_loss_fn(
                    geo['surf_depth'], lidar_depth, geo['rend_alpha'].squeeze(0),
                    enabled=True, min_alpha=DEPTH_MIN_ALPHA, static_mask=None,
                    delta=DEPTH_DELTA)
            else:
                rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
                raw = rets['render']
                rgb_loss, l1, ssim_value = _photometric_loss(raw, gt.to(raw.device))
                depth_state = depth_loss_fn(
                    rets['surf_depth'], lidar_depth, rets['rend_alpha'].squeeze(0),
                    enabled=True, min_alpha=DEPTH_MIN_ALPHA, static_mask=None,
                    delta=DEPTH_DELTA)
            lambda_depth = (LAMBDA_DEPTH_EARLY if global_step < LAMBDA_DEPTH_SWITCH_ITER
                            else LAMBDA_DEPTH_LATE)
            total_loss = rgb_loss + lambda_depth * depth_state['loss']
            total_loss.backward()

            finite_loss = bool(torch.isfinite(total_loss).item())
            grad_finite = _finite_gaussian_grads(gaussians)
            if not finite_loss or not grad_finite:
                raise SystemExit('non-finite loss/grad at local step %d' % local)

            # pose gradient: FD on RGB+SSIM, analytic prior; never the depth term
            fd_sec = 0.0
            grad_t = grad_r = delta_t = delta_r = prior_value = 0.0
            if cfg['pose'] and index != pose.anchor_index:
                grads, prior_value, fd_sec = _pose_gradient(
                    pose, index, cam, gt, gaussians, pipe, background)
                fd_sec_total += fd_sec
                grad_t = float(grads[:3].norm().item())
                grad_r = float(grads[3:].norm().item())

            # densification statistics + pre-budgeted clone/split (no prune)
            topology_event = False
            if cfg['densify']:
                vis = rets['visibility_filter']
                radii = rets['radii']
                with torch.no_grad():
                    gaussians.max_radii2D[vis] = torch.max(gaussians.max_radii2D[vis],
                                                           radii[vis])
                gaussians.add_densification_stats(rets['viewspace_points'], vis)
                if local in DENSIFY_LOCAL_STEPS:
                    event = _controlled_densify(gaussians, local, POINT_BUDGET)
                    event['arm'] = arm
                    topology_rows.append(event)
                    topo_writer.writerow(event)
                    topo_stream.flush()
                    topology_event = True

            if cfg['pose'] and index != pose.anchor_index:
                pose.optimizer.step()
                pose.optimizer.zero_grad(set_to_none=True)
                params = pose.params[index].detach()
                delta_t = float(params[:3].norm().item())
                delta_r = float(params[3:].norm().item())

            # match the online standard-Adam path: invisible points get zero grad
            vis = rets['visibility_filter']
            gaussian_grad_present = False
            for group in gaussians.optimizer.param_groups:
                for param in group['params']:
                    if param.grad is not None:
                        if param.grad.shape[0] == vis.shape[0]:
                            param.grad[~vis] = 0.0
                        gaussian_grad_present = True
            gaussians.optimizer.step()
            gaussians.optimizer.zero_grad(set_to_none=True)

            hard_hits = 0
            current_max = 0.0
            if cfg['scale']:
                hard_hits, current_max = _hard_scale_limit(gaussians)
                scale_hits_total += hard_hits
            else:
                with torch.no_grad():
                    current_max = float(gaussians.get_scaling[:, :2].max().item())
            train_sec += time.time() - t0

            row = dict(
                arm=arm, local_step=local, global_step=global_step,
                train_index=index, uid=int(entry['uid']), image_md5=entry['image_md5'],
                loss_total=float(total_loss.detach().item()),
                loss_rgb=float(rgb_loss.detach().item()),
                l1=float(l1.detach().item()), ssim=float(ssim_value.detach().item()),
                loss_depth_huber=float(depth_state['loss'].detach().item()),
                lambda_depth=float(lambda_depth),
                depth_valid_pixels=int(depth_state['valid_pixels']),
                depth_skipped=bool(depth_state['valid_pixels'] == 0),
                finite_loss=finite_loss, finite_grad=grad_finite,
                gaussian_grad_present=gaussian_grad_present,
                gaussian_updated=bool(gaussian_grad_present),
                n_gaussians=int(gaussians.get_xyz.shape[0]),
                xyz_lr=float(xyz_lr), max_scale_axis01=float(current_max),
                scale_hard_hits=int(hard_hits), fd_sec=float(fd_sec),
                pose_grad_t=float(grad_t), pose_grad_r=float(grad_r),
                pose_delta_t=float(delta_t), pose_delta_r=float(delta_r),
                pose_prior=float(prior_value),
                step_sec=time.time() - t0,
                cuda_allocated_bytes=int(torch.cuda.memory_allocated()),
                cuda_reserved_bytes=int(torch.cuda.memory_reserved()),
                topology_event=bool(topology_event),
            )
            log_rows.append(row)
            log_writer.writerow(row)
            if local % 50 == 0:
                log_stream.flush()
            if local in eval_steps:
                _eval(local)
    except Exception as exc:
        log_stream.close()
        topo_stream.close()
        try:
            torch.save((gaussians.capture(), EXPECTED_ITERATION + len(log_rows)),
                       str(out_dir / ('partial_%s.pth' % arm)))
            if pose is not None:
                pose.save(out_dir / ('pose_%s_partial.pt' % arm))
        except Exception:
            pass
        _write_json(out_dir / ('failure_%s.json' % arm), dict(
            schema='gs-a1-arm-failure-v1', arm=arm,
            completed_steps=len(log_rows), attempted_steps=int(args.steps),
            error='%s: %s' % (type(exc).__name__, exc),
            train_sec=train_sec, eval_sec=eval_sec, fd_sec_total=fd_sec_total,
            wall_sec=time.time() - arm_started,
            n_gaussians=int(gaussians.get_xyz.shape[0]),
        ))
        raise
    finally:
        log_stream.close()
        topo_stream.close()

    final_digest = d2._tensor_digest(gaussians)
    peak = dict(allocated=int(torch.cuda.max_memory_allocated()),
                reserved=int(torch.cuda.max_memory_reserved()))
    torch.save((gaussians.capture(), EXPECTED_ITERATION + len(log_rows)),
               str(out_dir / ('final_%s.pth' % arm)))
    if pose is not None:
        pose.save(out_dir / ('pose_%s.pt' % arm))

    per_uid = {}
    for row in log_rows:
        rec = per_uid.setdefault(int(row['uid']), dict(
            uid=int(row['uid']), attempts=0, gaussian_updates=0,
            n_gaussians_last=None))
        rec['attempts'] += 1
        rec['gaussian_updates'] += int(bool(row['gaussian_updated']))
        rec['n_gaussians_last'] = int(row['n_gaussians'])
    with open(out_dir / ('per_camera_%s.csv' % arm), 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            'uid', 'attempts', 'gaussian_updates', 'n_gaussians_last'])
        writer.writeheader()
        for uid in sorted(per_uid):
            writer.writerow(per_uid[uid])

    n_values = [r['n_gaussians'] for r in log_rows]
    summary = dict(
        schema='gs-a1-arm-v1', arm=arm, status='ok',
        checkpoint_iteration=int(checkpoint_iteration),
        steps_attempted=int(args.steps), steps_completed=int(len(log_rows)),
        effective_steps=int(args.steps),
        actual_gaussian_updates=int(sum(1 for r in log_rows if r['gaussian_updated'])),
        finite_loss_steps=int(sum(1 for r in log_rows if r['finite_loss'])),
        finite_grad_steps=int(sum(1 for r in log_rows if r['finite_grad'])),
        depth_skipped_steps=int(sum(1 for r in log_rows if r['depth_skipped'])),
        initial_gaussians=int(initial_digest['n_gaussians']),
        final_gaussians=int(final_digest['n_gaussians']),
        max_gaussians=int(max(n_values)) if n_values else int(initial_digest['n_gaussians']),
        point_budget=POINT_BUDGET, budget_respected=bool(
            (max(n_values) if n_values else initial_digest['n_gaussians']) <= POINT_BUDGET),
        initial_digest=initial_digest, final_digest=final_digest,
        digest_steps=digest_rows, eval_summaries=eval_summaries,
        topology_events=len(topology_rows), topology=topology_rows,
        scale_shrink=shrink_report,
        scale_hard_hits_total=int(scale_hits_total),
        scale_final=_scale_stats(gaussians),
        pose_stats=(pose.stats() if pose is not None else None),
        xyz_lr=dict(init=XYZ_LR_INIT, final=XYZ_LR_FINAL,
                    first_step=float(log_rows[0]['xyz_lr']) if log_rows else None,
                    last_step=float(log_rows[-1]['xyz_lr']) if log_rows else None,
                    schedule='exponential over local 1..%d' % int(args.steps)),
        train_sec=train_sec, eval_sec=eval_sec, fd_sec_total=fd_sec_total,
        wall_sec=time.time() - arm_started, peak_gpu_bytes=peak,
        config=dict(arm=arm, **cfg, steps=int(args.steps), seed=int(args.seed),
                    eval_steps=sorted(eval_steps), fixed_lrs=d2.FIXED_LRS,
                    spatial_lr_scale=SPATIAL_LR_SCALE,
                    xyz_lr_init=XYZ_LR_INIT, xyz_lr_final=XYZ_LR_FINAL,
                    lambda_l1=d2.LAMBDA_L1, lambda_dssim=d2.LAMBDA_DSSIM,
                    lambda_depth=dict(early=LAMBDA_DEPTH_EARLY, late=LAMBDA_DEPTH_LATE,
                                      switch_global_iter=LAMBDA_DEPTH_SWITCH_ITER),
                    lambda_normal=0.0, lambda_dist=0.0,
                    depth_huber_delta=DEPTH_DELTA, depth_min_alpha=DEPTH_MIN_ALPHA,
                    depth_static_mask=None, opacity_reset='OFF',
                    densify_grad_threshold=DENSIFY_GRAD_THRESHOLD,
                    point_budget=POINT_BUDGET, prune='NONE', merge='NONE',
                    scale_shrink_above=SHRINK_ABOVE, scale_shrink_to=SHRINK_TO,
                    scale_hard_max=SCALE_HARD_MAX,
                    pose_lr=POSE_LR, pose_prior=POSE_PRIOR,
                    pose_fd_eps=FD_EPS,
                    invisible_gradient_zeroing='online standard-Adam path'),
    )
    _write_json(out_dir / ('summary_%s.json' % arm), summary)
    del gaussians
    del pose
    torch.cuda.empty_cache()
    return summary


# --------------------------------------------------------------------------
# B0 path-equivalence replay (first N steps only; never a 5th training arm)
# --------------------------------------------------------------------------
def _compare_eval_rows(rows, ref_rows):
    """Max |delta| between two A1/D2-style eval CSVs on the same (split, uid)."""
    refs = {(r['split'], int(r['uid'])): r for r in ref_rows}
    max_psnr = max_ssim = max_sse = 0.0
    mismatches = []
    for row in rows:
        key = (row['split'], int(row['uid']))
        ref = refs.get(key)
        if ref is None:
            mismatches.append(dict(key=list(key), reason='missing in reference'))
            continue
        d_psnr = abs(float(row['psnr_raw']) - float(ref['psnr_raw']))
        d_ssim = abs(float(row['ssim_raw']) - float(ref['ssim_raw']))
        d_sse = abs(float(row['sse_raw']) - float(ref['sse_raw']))
        max_psnr, max_ssim, max_sse = (max(max_psnr, d_psnr), max(max_ssim, d_ssim),
                                       max(max_sse, d_sse))
        if d_psnr > 1e-6 or d_sse > 1e-4 or d_ssim > 1e-6:
            mismatches.append(dict(key=list(key), d_psnr=d_psnr, d_ssim=d_ssim,
                                   d_sse=d_sse))
    return dict(max_abs_psnr=max_psnr, max_abs_ssim=max_ssim, max_abs_sse=max_sse,
                mismatch_count=len(mismatches), mismatches=mismatches[:20])


def _compare_logs(probe_rows, a_rows, steps):
    fields = ('loss_total', 'loss_rgb', 'l1', 'ssim', 'loss_depth_huber',
              'depth_valid_pixels', 'lambda_depth')
    out = {}
    for name in fields:
        if name in ('depth_valid_pixels', 'lambda_depth'):
            diffs = [abs(int(float(p[name])) - int(float(a[name])))
                     for p, a in zip(probe_rows, a_rows)]
            out[name] = dict(max_abs=float(max(diffs)) if diffs else 0.0,
                             identical=bool(all(d == 0 for d in diffs)))
        else:
            diffs = [abs(float(p[name]) - float(a[name]))
                     for p, a in zip(probe_rows, a_rows)]
            out[name] = dict(max_abs=max(diffs) if diffs else 0.0,
                             identical=bool(all(d == 0.0 for d in diffs)))
    out['n_compared'] = len(probe_rows)
    out['uid_sequence_identical'] = bool(
        all(int(p['uid']) == int(a['uid']) for p, a in zip(probe_rows, a_rows)))
    out['image_md5_sequence_identical'] = bool(
        all(p['image_md5'] == a['image_md5'] for p, a in zip(probe_rows, a_rows)))
    return out


def _probe_b0(args, out_dir):
    import csv
    out_dir.mkdir(parents=True, exist_ok=True)
    prep = argparse.Namespace(**vars(args))
    prep.steps = 3000
    status = _prepare(prep)
    if status != 0:
        return status
    import torch
    from gs_q1_render_quality import _pipe
    from utils import terminal_eval as te
    started = time.time()
    args._deadline = started + float(args.wall_limit)
    manifest = json.loads(Path(args.camera_manifest).read_text())
    for index, entry in enumerate(manifest['train']):
        entry['_index'] = index
    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    train_cameras = [d2._camera_from_entry(e, device='cuda') for e in manifest['train']]
    eval_cameras = te.build_cameras(fixed, device='cuda')
    full_sequence = d2._make_sequence(3000, int(args.seed), manifest['train'])
    sequence = full_sequence[:int(args.probe_steps)]
    probe_sha = _sequence_sha(sequence)
    _depth_summary, depth_by_index = _load_depth(args.depth_dir, manifest)
    depth_loss_fn, _fn_sha = _extract_depth_loss(TRAIN_SLAM)
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')
    args.steps = int(args.probe_steps)
    args.eval_steps = [0]
    summary = _train_arm('B0probe', args, manifest, train_cameras, eval_cameras,
                         fixed, sequence, out_dir, depth_by_index, depth_loss_fn,
                         pipe, background)
    probe_rows = list(csv.DictReader(open(out_dir / 'train_log_B0probe.csv')))
    a_all = list(csv.DictReader(open(Path(args.a_prime_run) / 'train_log_A_prime.csv')))
    a_rows = a_all[:len(probe_rows)]
    log_compare = _compare_logs(probe_rows, a_rows, len(probe_rows))
    step0_rows = list(csv.DictReader(open(out_dir / 'eval_B0probe_step0000.csv')))
    a_step0 = list(csv.DictReader(open(Path(args.a_prime_run) / 'eval_A_prime_step0000.csv')))
    step0_compare = _compare_eval_rows(step0_rows, a_step0)
    prefix_ok = bool(sequence == full_sequence[:int(args.probe_steps)])
    report = dict(
        schema='gs-a1-b0-probe-v1', generated_utc=_utc_now(),
        purpose='replay the first N A-prime steps with the *current* working tree to '
                'show the training path/configuration is still numerically equivalent; '
                'this is not a fifth training arm and its checkpoint is not B0',
        probe_steps=len(probe_rows), sequence_sha256=probe_sha,
        sequence_prefix_matches_a_prime=prefix_ok,
        a_prime_train_log=str(Path(args.a_prime_run) / 'train_log_A_prime.csv'),
        per_step=log_compare,
        step0_eval_434=step0_compare,
        max_abs_psnr_step0=step0_compare['max_abs_psnr'],
        max_abs_ssim_step0=step0_compare['max_abs_ssim'],
        max_abs_sse_step0=step0_compare['max_abs_sse'],
        step0_mismatch_count=step0_compare['mismatch_count'],
        step0_rows=len(step0_rows),
        probe_train_sec=summary['train_sec'], probe_wall_sec=summary['wall_sec'],
        equivalent=bool(log_compare['uid_sequence_identical']
                        and log_compare['image_md5_sequence_identical']
                        and all(log_compare[f]['identical'] for f in
                                ('loss_total', 'loss_rgb', 'l1', 'ssim',
                                 'loss_depth_huber', 'depth_valid_pixels'))
                        and step0_compare['mismatch_count'] == 0),
    )
    _write_json(out_dir / 'b0_equivalence.json', report)
    print(json.dumps({k: report[k] for k in (
        'probe_steps', 'equivalent', 'step0_mismatch_count', 'probe_wall_sec')},
        indent=2, sort_keys=True))
    return 0


# --------------------------------------------------------------------------
# small-sample pose gradient validation (fixed map, no GS update)
# --------------------------------------------------------------------------
def _fd_gradient(cam, gt, gaussians, pipe, background, base, eps_scale=1.0):
    import torch
    from gaussian_renderer import render
    grads = torch.zeros(6, device='cuda')
    with torch.no_grad():
        for j in range(6):
            for sign in (1.0, -1.0):
                delta = base.clone()
                delta[j] += sign * FD_EPS[j] * eps_scale
                pcam = _perturbed_camera(cam, delta)
                raw = render(pcam, gaussians, pipe, background,
                             scaling_modifier=1.0)['render']
                loss, _l1, _ssim = _photometric_loss(raw, gt.to(raw.device))
                grads[j] += (sign * float(loss.item())) / (2.0 * FD_EPS[j] * eps_scale)
    return grads


def _pose_validation(args, out_dir):
    import torch
    from gaussian_renderer import render
    from gs_q1_render_quality import _pipe
    out_dir.mkdir(parents=True, exist_ok=True)
    status = _prepare(args)
    if status != 0:
        return status
    manifest = json.loads(Path(args.camera_manifest).read_text())
    torch.cuda.empty_cache()
    gaussians, _it = d2._load_model(args)
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')
    sample_indices = [312, 100, 5, 250]
    results = []
    total_fd = 0.0
    for index in sample_indices:
        entry = manifest['train'][index]
        cam = d2._camera_from_entry(entry, device='cuda')
        gt = cam.original_image
        with torch.no_grad():
            base_loss = float(_photometric_loss(
                render(cam, gaussians, pipe, background, scaling_modifier=1.0)['render'],
                gt.to('cuda'))[0].item())
        t0 = time.time()
        g = _fd_gradient(cam, gt, gaussians, pipe, background, torch.zeros(6, device='cuda'))
        g_half = _fd_gradient(cam, gt, gaussians, pipe, background,
                              torch.zeros(6, device='cuda'), eps_scale=0.5)
        fd_sec = time.time() - t0
        total_fd += fd_sec
        cos = float(torch.nn.functional.cosine_similarity(
            g[None], g_half[None]).item())
        signs = [float(torch.sign(g[j]).item()) == float(torch.sign(g_half[j]).item())
                 for j in range(6) if abs(float(g[j])) > 1e-9]
        # directional derivative along the measured gradient direction, using a
        # per-component epsilon so translation (m) and rotation (rad) stay in
        # their own units; for a locally linear loss dL/dt = g . step_vec
        direction = g / g.norm()
        step_vec = direction * torch.tensor(FD_EPS, device='cuda')
        with torch.no_grad():
            plus = _photometric_loss(render(
                _perturbed_camera(cam, step_vec), gaussians, pipe,
                background, scaling_modifier=1.0)['render'], gt.to('cuda'))[0]
            minus = _photometric_loss(render(
                _perturbed_camera(cam, -step_vec), gaussians, pipe,
                background, scaling_modifier=1.0)['render'], gt.to('cuda'))[0]
        direction_fd = float(((plus - minus) / 2.0).item())
        direction_pred = float((g * step_vec).sum().item())
        # small-step descent: 10 Adam steps (lr=1e-4) on this camera, fixed map
        param = torch.nn.Parameter(torch.zeros(6, device='cuda'))
        opt = torch.optim.Adam([param], lr=POSE_LR)
        trajectory = [base_loss]
        for _ in range(10):
            gr = _fd_gradient(cam, gt, gaussians, pipe, background, param.detach())
            param.grad = gr
            opt.step()
            opt.zero_grad(set_to_none=True)
            with torch.no_grad():
                trajectory.append(float(_photometric_loss(render(
                    _perturbed_camera(cam, param.detach()), gaussians, pipe,
                    background, scaling_modifier=1.0)['render'], gt.to('cuda'))[0].item()))
        results.append(dict(
            train_index=int(index), uid=int(entry['uid']),
            base_loss=base_loss,
            grad=g.detach().cpu().tolist(),
            grad_norm=float(g.norm().item()),
            grad_norm_half_eps=float(g_half.norm().item()),
            cosine_vs_half_eps=cos,
            sign_agreement=float(sum(signs) / len(signs)) if signs else None,
            directional_fd=direction_fd, directional_grad_norm=direction_pred,
            directional_rel_error=(abs(direction_fd - direction_pred)
                                   / max(abs(direction_pred), 1e-12)),
            descent_trajectory=trajectory,
            descent_improved=bool(trajectory[-1] < trajectory[0]),
            fd_sec=fd_sec, fd_forwards_per_gradient=12,
        ))
    # requires_grad is not gradient evidence: show the matrices require grad but
    # the rasteriser returns no view-matrix gradient
    entry = manifest['train'][312]
    cam = d2._camera_from_entry(entry, device='cuda')
    delta = torch.tensor([1e-3, 0.0, 0.0, 0.0, 0.0, 0.0], device='cuda',
                         requires_grad=True)
    pcam = _perturbed_camera(cam, delta)
    wvt_requires_grad = bool(pcam.world_view_transform.requires_grad)
    rets = render(pcam, gaussians, pipe, background, scaling_modifier=1.0)
    loss, _l1, _ssim = _photometric_loss(rets['render'],
                                         pcam.original_image.to('cuda'))
    loss.backward()
    report = dict(
        schema='gs-a1-pose-validation-v1', generated_utc=_utc_now(),
        fixed_map=True, gs_optimizer_steps=0, sample_indices=sample_indices,
        fd_eps=FD_EPS, pose_lr=POSE_LR, prior=POSE_PRIOR,
        results=results,
        total_fd_sec=total_fd,
        matrix_requires_grad=wvt_requires_grad,
        delta_grad_is_none=bool(delta.grad is None),
        note='a differentiable matrix that still yields delta.grad=None proves the '
             'CUDA backward has no viewmatrix path; the training gradient is the '
             'measured 6-direction central difference above, not requires_grad',
    )
    _write_json(out_dir / 'pose_validation.json', report)
    print(json.dumps({k: report[k] for k in (
        'matrix_requires_grad', 'delta_grad_is_none', 'total_fd_sec')}, indent=2))
    return 0


# --------------------------------------------------------------------------
def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--checkpoint', default=str(
        ROOT / 'output/s6/gs_service_s4/main/package/attempts/'
               'attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth'))
    parser.add_argument('--camera-manifest',
                        default=str(ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json'))
    parser.add_argument('--fixed40-manifest', default=str(
        ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json'))
    parser.add_argument('--depth-dir', default=str(
        ROOT / 'output/s6/gs_budget_b2/a_prime/depth'))
    parser.add_argument('--a-prime-run', default=str(
        ROOT / 'output/s6/gs_budget_b2/a_prime/run'))
    parser.add_argument('--out-dir', required=True)
    parser.add_argument('--arm', default=None, choices=['L', 'SL', 'PL'])
    parser.add_argument('--steps', type=int, default=3000)
    parser.add_argument('--eval-steps', default='0,1000,2000,3000')
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--wall-limit', type=float, default=3600.0)
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--probe-b0', action='store_true')
    parser.add_argument('--probe-steps', type=int, default=25)
    parser.add_argument('--pose-validation', action='store_true')
    args = parser.parse_args(argv)
    args.eval_steps = [int(s) for s in str(args.eval_steps).split(',') if s.strip()]
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.prepare_only:
        return _prepare(args)
    if not torch_cuda_available():
        raise SystemExit('CUDA is not available')
    if args.probe_b0:
        return _probe_b0(args, out_dir)
    if args.pose_validation:
        return _pose_validation(args, out_dir)
    if args.arm is None:
        raise SystemExit('one of --arm/--probe-b0/--pose-validation/--prepare-only is required')
    if int(args.steps) != 3000:
        raise SystemExit('this task fixes steps=3000')
    if _prepare(args) != 0:
        raise SystemExit('prepare problems; see prepare.json')
    from gs_q1_render_quality import _pipe
    from utils import terminal_eval as te
    import torch
    started = time.time()
    args._deadline = started + float(args.wall_limit)
    manifest = json.loads(Path(args.camera_manifest).read_text())
    for index, entry in enumerate(manifest['train']):
        entry['_index'] = index
    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    train_cameras = [d2._camera_from_entry(e, device='cuda') for e in manifest['train']]
    eval_cameras = te.build_cameras(fixed, device='cuda')
    sequence = d2._make_sequence(int(args.steps), int(args.seed), manifest['train'])
    if _sequence_sha(sequence) != EXPECTED_SEQUENCE_SHA256:
        raise SystemExit('sequence sha256 mismatch')
    with open(out_dir / 'train_sequence.csv', 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(sequence[0].keys()))
        writer.writeheader()
        writer.writerows(sequence)
    _depth_summary, depth_by_index = _load_depth(args.depth_dir, manifest)
    depth_loss_fn, _fn_sha = _extract_depth_loss(TRAIN_SLAM)
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')
    run = dict(
        schema='gs-a1-run-v1', generated_utc=_utc_now(),
        checkpoint=dict(path=str(Path(args.checkpoint).resolve()),
                        sha256=_sha256_file(args.checkpoint)),
        arm=args.arm, sequence_hash=_sequence_sha(sequence),
        wall_limit_sec=float(args.wall_limit), started_unix=started)
    _write_json(out_dir / 'run_summary.json', run)
    summary = _train_arm(args.arm, args, manifest, train_cameras, eval_cameras, fixed,
                         sequence, out_dir, depth_by_index, depth_loss_fn, pipe,
                         background)
    run.update(status=summary['status'], finished_unix=time.time(),
               total_wall_sec=time.time() - started,
               summary_path=str(out_dir / ('summary_%s.json' % args.arm)))
    _write_json(out_dir / 'run_summary.json', run)
    print(json.dumps({k: summary[k] for k in (
        'status', 'steps_completed', 'initial_gaussians', 'final_gaussians',
        'max_gaussians', 'budget_respected', 'train_sec', 'eval_sec',
        'fd_sec_total', 'wall_sec', 'peak_gpu_bytes')}, indent=2, sort_keys=True))
    return 0


def torch_cuda_available():
    import torch
    return torch.cuda.is_available()


if __name__ == '__main__':
    raise SystemExit(main())

