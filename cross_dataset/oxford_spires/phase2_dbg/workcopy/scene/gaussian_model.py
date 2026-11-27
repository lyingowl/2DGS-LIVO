#
# Copyright (C) 2023, Inria
# GRAPHDECO research group, https://team.inria.fr/graphdeco
# All rights reserved.
#
# This software is free for non-commercial, research and evaluation use 
# under the terms of the LICENSE.md file.
#
# For inquiries contact  george.drettakis@inria.fr
#

import torch
from contextlib import nullcontext
from functools import wraps
import hashlib
import time
import uuid
from dataclasses import dataclass
import numpy as np
from utils.general_utils import inverse_sigmoid, get_expon_lr_func, build_rotation
from torch import nn
import os
from utils.system_utils import mkdir_p
from plyfile import PlyData, PlyElement
from utils.sh_utils import RGB2SH
from simple_knn._C import distCUDA2
from utils.graphics_utils import BasicPointCloud
from utils.general_utils import strip_symmetric, build_scaling_rotation
from scene.gs_a2_scale import clamp_birth_log_scales, clamp_runtime as _a2_clamp_runtime
from scene.gs_a3_scale import (
    clamp_birth_log_scales as _a3_birth_clamp,
    clamp_runtime_zero_moment as _a3_runtime_zero_moment,
)

@dataclass(frozen=True)
class OptimizerStepReceipt:
    token: str
    changed: bool
    before_digest: str
    after_digest: str
    participants: tuple
    selection_event_ids: tuple
    iteration: int
    # GS-B8-1b: default-OFF lightweight R4 audit.  ``strict`` keeps the original
    # byte-digest receipt contract; ``light`` records the unique invocation and
    # GPU completion while explicitly stating that per-step parameter change was
    # NOT verified (no digests are fabricated).
    audit_mode: str = 'strict'
    parameter_change_verified: bool = True


# [E-S6-R3/T-OR-1] Prune-category accounting shared by densify_and_prune() and its
# CPU regression test (scripts/test_opacity_prune_counts.py). Kept module-level and
# tensor-device-agnostic so the counting can be exercised without CUDA.
_PRUNE_QUANTILES = (0.05, 0.5, 0.95)


def build_prune_masks(opacity, min_opacity, max_radii2D=None, max_screen_size=None,
                      scaling_max=None, extent=None):
    """Compose the three prune categories exactly as densify_and_prune() applies them.

    opacity     : (N,1) or (N,) activated opacity
    max_radii2D : (N,) largest screen-space radius
    scaling_max : (N,) largest activated scale
    A point satisfying several categories appears in each of them; ``union`` is the
    mask actually handed to prune_points(). The screen/world categories stay disabled
    unless max_screen_size is truthy, which reproduces the legacy gate in
    densify_and_prune().
    """
    m_opacity = opacity.reshape(-1) < min_opacity
    if max_screen_size:
        m_screen = max_radii2D.reshape(-1) > max_screen_size
        m_world = scaling_max.reshape(-1) > 0.1 * extent
    else:
        m_screen = torch.zeros_like(m_opacity)
        m_world = torch.zeros_like(m_opacity)
    return {
        'opacity': m_opacity,
        'screen': m_screen,
        'world': m_world,
        'union': m_opacity | m_screen | m_world,
    }


def opacity_quantiles(opacity):
    """p5/p50/p95 of activated opacity as a 3-element float list (empty map -> all 0.0)."""
    flat = opacity.reshape(-1).float()
    if flat.numel() == 0:
        return [0.0, 0.0, 0.0]
    qs = torch.quantile(flat, torch.tensor(_PRUNE_QUANTILES, device=flat.device, dtype=torch.float32))
    return [float(q) for q in qs]



def _render_signature(model):
    # No tensor copies or device synchronization. .data writes need explicit
    # mark_map_updated(), since PyTorch does not expose their version changes.
    return (model.active_sh_degree, tuple((name, id(getattr(model, name)),
            getattr(model, name)._version, tuple(getattr(model, name).shape))
            for name in ('_xyz', '_features_dc', '_features_rest', '_opacity', '_scaling', '_rotation')))


def _map_writer(method):
    @wraps(method)
    def guarded(self, *args, **kwargs):
        lock = getattr(self, '_r3_map_lock', None)
        if lock is None:
            return method(self, *args, **kwargs)
        with lock:
            if not getattr(self, '_r3_write_allowed', lambda: True)():
                raise RuntimeError('R3 terminal boundary forbids map mutation')
            before, epoch = _render_signature(self), self.map_epoch
            try:
                return method(self, *args, **kwargs)
            finally:
                # Also distinguish a failed partially-mutating operation. Nested
                # structural hooks already advance the single existing epoch.
                if self.map_epoch == epoch and before != _render_signature(self):
                    self.map_epoch += 1
    return guarded

class GaussianModel:

    def setup_functions(self):
        def build_covariance_from_scaling_rotation(center, scaling, scaling_modifier, rotation):
            RS = build_scaling_rotation(torch.cat([scaling * scaling_modifier, torch.ones_like(scaling)], dim=-1), rotation).permute(0,2,1)
            trans = torch.zeros((center.shape[0], 4, 4), dtype=torch.float, device="cuda")
            trans[:,:3,:3] = RS
            trans[:, 3,:3] = center
            trans[:, 3, 3] = 1
            return trans
        
        self.scaling_activation = torch.exp
        self.scaling_inverse_activation = torch.log

        self.covariance_activation = build_covariance_from_scaling_rotation
        self.opacity_activation = torch.sigmoid
        self.inverse_opacity_activation = inverse_sigmoid
        self.rotation_activation = torch.nn.functional.normalize


    def __init__(self, sh_degree : int):
        self.active_sh_degree = 0
        self.max_sh_degree = sh_degree  
        self._xyz = torch.empty(0)
        self._features_dc = torch.empty(0)
        self._features_rest = torch.empty(0)
        self._scaling = torch.empty(0)
        self._rotation = torch.empty(0)
        self._opacity = torch.empty(0)
        self.max_radii2D = torch.empty(0)
        self.xyz_gradient_accum = torch.empty(0)
        self.denom = torch.empty(0)
        # GS-A2 scale double limit (default OFF; None keeps the original path).
        self._a2_birth_max_scale = None
        self._a2_step_max_scale = None
        self._a2_clamp_records = []
        # GS-A3 S1: same double limit, but exp_avg is zeroed on truncated axes.
        self._a3_birth_max_scale = None
        self._a3_step_max_scale = None
        self._a3_clamp_records = []
        self._a3_step_index = 0
        # ── [T-M2, plan.md §12.8.23.2] statistics lifecycle gates (default OFF) ──
        # merge_grad_accum/denom mirror the densification statistics but are NOT
        # cleared by densification_postfix(); they are propagated through
        # clone/split/append/prune so a merge that runs right after a densify still
        # sees the pre-densification gradients.  Without this, the "only merge
        # low-gradient points" filter reads all-zero statistics and does nothing.
        self.merge_grad_accum = None
        self.merge_grad_denom = None
        # Screen-size pruning snapshot of max_radii2D taken before postfix() zeroes
        # it.  None outside a single densify_and_prune() call.
        self.prune_radii = None
        self.merge_pre_densify_stats = False
        self.screen_prune_pre_densify_radii = False
        self.merge_cycle_id = 0
        self.merge_last_boundary = None
        self.merge_densify_since_call = 0
        self.last_merge_counts = None
        self.optimizer = None
        self.percent_dense = 0
        self.spatial_lr_scale = 0
        # E-S6-R2 O2b: monotonic counter of structural changes (point-set
        # length/content mutations). Used by PointCloudProvider's lock-external
        # dedup to detect a stale snapshot; in-place optimizer updates of xyz
        # do not bump it (the point set is unchanged).
        self._r3_map_lock = None  # opt-in; shared with all production R3 writers
        self.map_epoch = 0
        # GS-B8-1b: default-OFF light R4 audit (no per-step full-parameter D2H
        # digest).  When True, optimizer_step still records the unique receipt
        # identity and conservatively advances map_epoch, but it does not claim
        # a verified parameter change.
        self._r4_light_audit = False
        # E-S6-R2 Task-O3: xyz-append epoch, bumped only by extend_xyz (used to
        # bin raster tail-latency samples against structural changes).
        self._xyz_epoch = 0
        # [DENS-G2, experimental] default-OFF Module G adapter & aligned buffers
        self._dens_g2_adapter = None
        self._surfel_ids = None
        self._visible_views = None
        self._surfel_kappa = None
        self.setup_functions()

    # ── GS-A2 scale double limit (default OFF) ──────────────────────────────
    def enable_gs_a2_scale_limits(self, birth_max=None, step_max=None):
        """Enable the birth/runtime physical-scale limits (None = off)."""
        self._a2_birth_max_scale = birth_max
        self._a2_step_max_scale = step_max

    def _a2_apply_birth_clamp(self, scales_log, kind):
        if self._a2_birth_max_scale is None:
            return scales_log
        clamped, hits = clamp_birth_log_scales(
            scales_log, self._a2_birth_max_scale)
        if hits.get('n_hit_rows'):
            hits = dict(hits)
            hits['kind'] = kind
            hits['map_epoch'] = int(getattr(self, 'map_epoch', 0))
            self._a2_clamp_records.append(hits)
        return clamped

    def _a2_apply_step_clamp(self, iteration=None):
        if self._a2_step_max_scale is None:
            return None
        state = None
        try:
            if self.optimizer is not None:
                state = self.optimizer.state
        except Exception:
            state = None
        rec = _a2_clamp_runtime(self, self._a2_step_max_scale,
                                optimizer_state=state)
        if rec.get('n_hit_rows'):
            rec = dict(rec)
            rec['iteration'] = iteration
            self._a2_clamp_records.append(rec)
        return rec

    # ── GS-A3 S1 scale double limit (default OFF) ───────────────────────────
    def enable_gs_a3_scale_limits(self, birth_max=None, step_max=None):
        """Enable birth/runtime limits with post-step exp_avg reset on hits."""
        self._a3_birth_max_scale = birth_max
        self._a3_step_max_scale = step_max

    def _a3_apply_birth_clamp(self, scales_log, kind):
        if self._a3_birth_max_scale is None:
            return scales_log
        clamped, hits = _a3_birth_clamp(
            scales_log, self._a3_birth_max_scale)
        if hits.get('n_hit_rows'):
            hits = dict(hits)
            hits['kind'] = kind
            hits['map_epoch'] = int(getattr(self, 'map_epoch', 0))
            self._a3_clamp_records.append(hits)
        return clamped

    def _a3_apply_step_clamp(self, iteration=None):
        if self._a3_step_max_scale is None:
            return None
        self._a3_step_index += 1
        state = None
        try:
            if self.optimizer is not None:
                state = self.optimizer.state
        except Exception:
            state = None
        rec = _a3_runtime_zero_moment(self, self._a3_step_max_scale,
                                      optimizer_state=state)
        if rec.get('n_hit_rows'):
            rec = dict(rec)
            rec['iteration'] = iteration
            rec['step_index'] = int(self._a3_step_index)
            self._a3_clamp_records.append(rec)
        return rec

    def optimizer_step(self, _r4_context=None, **kwargs):
        lock = self._r3_map_lock
        if lock is None:
            if _r4_context is not None:
                raise RuntimeError('R4 optimizer receipts require the R3 diagnostic lock')
            return self.optimizer.step(**kwargs)
        with lock:
            if not getattr(self, '_r3_write_allowed', lambda: True)():
                raise RuntimeError('R3 terminal boundary forbids optimizer update')
            # Diagnostic only: Adam may execute with zero effective change,
            # and MaskedAdam writes through .data without version increments.
            # Stream CPU checksums one parameter at a time; no second GPU map.
            def digest():
                checksum=hashlib.sha256()
                for name in ('_xyz','_features_dc','_features_rest','_opacity','_scaling','_rotation'):
                    tensor=getattr(self,name).detach().to(device='cpu',copy=True).contiguous()
                    checksum.update(tensor.numpy().tobytes())
                    del tensor
                return checksum.digest()
            # Invalidate prior receipts BEFORE another step, including failures.
            self._r3_last_optimizer_result = None
            self._r3_optimizer_receipt_consumed = False
            step_index = getattr(self, '_r3_optimizer_step_index', 0) + 1
            self._r3_optimizer_step_index = step_index
            if not hasattr(self, '_r3_optimizer_run_token'):
                self._r3_optimizer_run_token = uuid.uuid4().hex
            # GS-B7 B7-1: optional nested timer for the R4 receipt digest
            # (descriptive only; it is a subset of the optimizer host span).
            _b7_hook = getattr(self, '_b7_profile_hook', None)
            _light = bool(getattr(self, '_r4_light_audit', False))
            started=time.monotonic_ns()
            if _light:
                # GS-B8-1b: no full-parameter GPU->CPU copy and no byte digest.
                # Conservative safety: in-place xyz updates move points without a
                # structural epoch, so every executed step advances map_epoch for
                # concurrent dedup.  Parameter change is explicitly unverified.
                result=self.optimizer.step(**kwargs)
                self._a2_apply_step_clamp()
                self._a3_apply_step_clamp()
                self.map_epoch += 1
                changed = None
            else:
                _b7_t_digest = time.monotonic() if _b7_hook is not None else None
                before=digest()
                if _b7_hook is not None:
                    _b7_hook.sub('r4_digest', _b7_t_digest)
                    _b7_t_digest = time.monotonic()
                result=self.optimizer.step(**kwargs)
                self._a2_apply_step_clamp()
                self._a3_apply_step_clamp()
                after = digest()
                if _b7_hook is not None:
                    _b7_hook.sub('r4_digest', _b7_t_digest)
                changed = before != after
                if changed:
                    self.map_epoch += 1
            if _r4_context is not None:
                if _light:
                    self._r3_last_optimizer_result = OptimizerStepReceipt(
                        self._r3_optimizer_run_token + ':' + str(step_index), None,
                        '', '', tuple(_r4_context['participants']),
                        tuple(_r4_context['selection_event_ids']),
                        int(_r4_context['iteration']), audit_mode='light',
                        parameter_change_verified=False)
                else:
                    self._r3_last_optimizer_result = OptimizerStepReceipt(
                        self._r3_optimizer_run_token + ':' + str(step_index), changed,
                        before.hex(), after.hex(), tuple(_r4_context['participants']),
                        tuple(_r4_context['selection_event_ids']), int(_r4_context['iteration']))
            self._r3_optimizer_verification_ms=(time.monotonic_ns()-started)/1e6
            return result

    def claim_optimizer_receipt(self, receipt, participants, selections, iteration):
        """Claim the current invocation once; copied/self-reported tokens fail."""
        if self._r3_map_lock is None:
            return False
        with self._r3_map_lock:
            if (receipt is None or receipt is not getattr(self, '_r3_last_optimizer_result', None)
                    or getattr(self, '_r3_optimizer_receipt_consumed', True)
                    or receipt.participants != tuple(participants)
                    or receipt.selection_event_ids != tuple(selections)
                    or receipt.iteration != int(iteration)):
                return False
            self._r3_optimizer_receipt_consumed = True
            return True

    def capture(self):
        return (
            self.active_sh_degree,
            self._xyz,
            self._features_dc,
            self._features_rest,
            self._scaling,
            self._rotation,
            self._opacity,
            self.max_radii2D,
            self.xyz_gradient_accum,
            self.denom,
            self.optimizer.state_dict(),
            self.spatial_lr_scale,
            {
                'stats_version': 'tmr-r2-v1',
                'merge_pre_densify_stats': self.merge_pre_densify_stats,
                'screen_prune_pre_densify_radii': self.screen_prune_pre_densify_radii,
                'merge_grad_accum': self.merge_grad_accum,
                'merge_grad_denom': self.merge_grad_denom,
                'prune_radii': self.prune_radii,
                'merge_cycle_id': self.merge_cycle_id,
                'merge_last_boundary': self.merge_last_boundary,
                'merge_densify_since_call': self.merge_densify_since_call,
            },
        )
    
    @_map_writer
    def restore(self, model_args, training_args):
        # Legacy 12-field captures cannot supply continuous gated statistics.
        if len(model_args) not in (12, 13):
            raise ValueError('unsupported Gaussian checkpoint field count')
        stats = model_args[12] if len(model_args) == 13 else None
        gates = ('merge_pre_densify_stats', 'screen_prune_pre_densify_radii')
        if stats is not None and stats.get('stats_version') != 'tmr-r2-v1':
            raise ValueError('unsupported Gaussian statistics checkpoint version')
        for gate in gates:
            if getattr(training_args, gate, False) and (stats is None or not stats.get(gate)):
                raise ValueError('checkpoint lacks continuous statistics for ' + gate)
        if stats is not None:
            n = model_args[1].shape[0]
            if stats.get('merge_pre_densify_stats'):
                for key in ('merge_grad_accum', 'merge_grad_denom'):
                    if not isinstance(stats.get(key), torch.Tensor) or stats[key].shape != (n, 1):
                        raise ValueError('invalid checkpoint ' + key)
            radius = stats.get('prune_radii')
            if radius is not None and radius.shape != (n,):
                raise ValueError('invalid checkpoint prune_radii')
            for key in ('merge_cycle_id', 'merge_densify_since_call'):
                if not isinstance(stats.get(key), int) or stats[key] < 0:
                    raise ValueError('invalid checkpoint ' + key)
        (self.active_sh_degree, 
        self._xyz, 
        self._features_dc, 
        self._features_rest,
        self._scaling, 
        self._rotation, 
        self._opacity,
        self.max_radii2D, 
        xyz_gradient_accum, 
        denom,
        opt_dict, 
        self.spatial_lr_scale) = model_args[:12]
        self.training_setup(training_args)
        self.xyz_gradient_accum = xyz_gradient_accum
        self.denom = denom
        self.optimizer.load_state_dict(opt_dict)
        if stats is not None:
            if self.merge_pre_densify_stats:
                self.merge_grad_accum = stats['merge_grad_accum'].clone()
                self.merge_grad_denom = stats['merge_grad_denom'].clone()
            if self.screen_prune_pre_densify_radii and stats['prune_radii'] is not None:
                self.prune_radii = stats['prune_radii'].clone()
            self.merge_cycle_id = stats['merge_cycle_id']
            self.merge_last_boundary = stats['merge_last_boundary']
            self.merge_densify_since_call = stats['merge_densify_since_call']

    @property
    def get_scaling(self):
        return self.scaling_activation(self._scaling) #.clamp(max=1)
    
    @property
    def get_rotation(self):
        return self.rotation_activation(self._rotation)
    
    @property
    def get_xyz(self):
        return self._xyz
    
    @property
    def get_features(self):
        features_dc = self._features_dc
        features_rest = self._features_rest
        return torch.cat((features_dc, features_rest), dim=1)
    
    @property
    def get_opacity(self):
        return self.opacity_activation(self._opacity)
    
    def get_covariance(self, scaling_modifier = 1):
        return self.covariance_activation(self.get_xyz, self.get_scaling, scaling_modifier, self._rotation)

    @_map_writer
    def oneupSHdegree(self):
        if self.active_sh_degree < self.max_sh_degree:
            self.active_sh_degree += 1

    @staticmethod
    def normals_to_quaternions(normals):
        # Build an orthonormal basis with `normal` as local Z, then convert
        # the resulting rotation matrix to a (w,x,y,z) quaternion (Shepperd's method),
        # matching the `build_rotation` convention in utils/general_utils.py.
        normals = normals / torch.clamp_min(torch.norm(normals, dim=-1, keepdim=True), 1e-8)

        reference = torch.tensor([1.0, 0.0, 0.0], device=normals.device, dtype=normals.dtype).expand_as(normals).clone()
        is_parallel = torch.abs((normals * reference).sum(dim=-1)) > 0.999
        reference[is_parallel] = torch.tensor([0.0, 1.0, 0.0], device=normals.device, dtype=normals.dtype)

        x_axis = torch.cross(reference, normals, dim=-1)
        x_axis = x_axis / torch.clamp_min(torch.norm(x_axis, dim=-1, keepdim=True), 1e-8)
        y_axis = torch.cross(normals, x_axis, dim=-1)

        R = torch.stack((x_axis, y_axis, normals), dim=-1)  # columns: x, y, z(=normal)

        m00, m01, m02 = R[:, 0, 0], R[:, 0, 1], R[:, 0, 2]
        m10, m11, m12 = R[:, 1, 0], R[:, 1, 1], R[:, 1, 2]
        m20, m21, m22 = R[:, 2, 0], R[:, 2, 1], R[:, 2, 2]

        trace = m00 + m11 + m22
        q = torch.zeros((R.shape[0], 4), device=normals.device, dtype=normals.dtype)

        cond0 = trace > 0
        cond1 = (~cond0) & (m00 > m11) & (m00 > m22)
        cond2 = (~cond0) & (~cond1) & (m11 > m22)
        cond3 = (~cond0) & (~cond1) & (~cond2)

        if cond0.any():
            s = torch.sqrt(trace[cond0] + 1.0) * 2
            q[cond0, 0] = 0.25 * s
            q[cond0, 1] = (m21[cond0] - m12[cond0]) / s
            q[cond0, 2] = (m02[cond0] - m20[cond0]) / s
            q[cond0, 3] = (m10[cond0] - m01[cond0]) / s
        if cond1.any():
            s = torch.sqrt(1.0 + m00[cond1] - m11[cond1] - m22[cond1]) * 2
            q[cond1, 0] = (m21[cond1] - m12[cond1]) / s
            q[cond1, 1] = 0.25 * s
            q[cond1, 2] = (m01[cond1] + m10[cond1]) / s
            q[cond1, 3] = (m02[cond1] + m20[cond1]) / s
        if cond2.any():
            s = torch.sqrt(1.0 + m11[cond2] - m00[cond2] - m22[cond2]) * 2
            q[cond2, 0] = (m02[cond2] - m20[cond2]) / s
            q[cond2, 1] = (m01[cond2] + m10[cond2]) / s
            q[cond2, 2] = 0.25 * s
            q[cond2, 3] = (m12[cond2] + m21[cond2]) / s
        if cond3.any():
            s = torch.sqrt(1.0 + m22[cond3] - m00[cond3] - m11[cond3]) * 2
            q[cond3, 0] = (m10[cond3] - m01[cond3]) / s
            q[cond3, 1] = (m02[cond3] + m20[cond3]) / s
            q[cond3, 2] = (m12[cond3] + m21[cond3]) / s
            q[cond3, 3] = 0.25 * s

        return torch.nn.functional.normalize(q, dim=-1)

    def _rotation_to_normals(self, rotation):
        # 2DGS convention: the surfel normal is the 3rd column of the rotation matrix.
        return build_rotation(rotation)[:, :, 2]

    def _dens_g2_active(self):
        return (self._dens_g2_adapter is not None
                and bool(getattr(self._dens_g2_adapter, 'enabled', False)))

    def set_dens_g2_adapter(self, adapter):
        """Attach or detach a DENS-G2 DensificationSlamAdapter (None or mode='off' -> passthrough)."""
        self._dens_g2_adapter = adapter
        if not self._dens_g2_active():
            self._surfel_ids = None
            self._visible_views = None
            self._surfel_kappa = None
            return
        n = int(self._xyz.shape[0]) if isinstance(self._xyz, torch.Tensor) and self._xyz.ndim >= 1 else 0
        self._sync_dens_g2_buffers(n)

    def _sync_dens_g2_buffers(self, n, kappa=None):
        if not self._dens_g2_active():
            self._surfel_ids = None
            self._visible_views = None
            self._surfel_kappa = None
            return
        dev = self._xyz.device if isinstance(self._xyz, torch.Tensor) else torch.device('cpu')
        ids_np = self._dens_g2_adapter.id_tracker.reset(int(n))
        self._surfel_ids = torch.as_tensor(ids_np, dtype=torch.int64, device=dev)
        self._visible_views = torch.zeros((int(n),), dtype=torch.int32, device=dev)
        if kappa is not None:
            self._surfel_kappa = torch.as_tensor(kappa, dtype=torch.float32, device=dev).reshape(int(n))
        elif int(n) > 0 and getattr(self._dens_g2_adapter.cfg, 'mode', 'off') in ('curv_init', 'full'):
            out = self._dens_g2_adapter.adapt_extend_init_scales(self._xyz)
            kg = out.get('kappa_geom')
            self._surfel_kappa = (
                torch.as_tensor(kg, dtype=torch.float32, device=dev).reshape(int(n))
                if kg is not None else torch.zeros((int(n),), dtype=torch.float32, device=dev)
            )
        else:
            self._surfel_kappa = torch.zeros((int(n),), dtype=torch.float32, device=dev)

    def _dens_g2_init_scales(self, points_np, default_log_scales):
        if not self._dens_g2_active():
            return default_log_scales, None
        n = int(default_log_scales.shape[0])
        if n == 0:
            return default_log_scales, torch.zeros((0,), dtype=torch.float32, device=default_log_scales.device)
        knn_scales = torch.exp(default_log_scales[:, 0].detach()).cpu().numpy()
        out = self._dens_g2_adapter.adapt_extend_init_scales(points_np, knn_scales=knn_scales)
        kg = out.get('kappa_geom')
        kappa_t = (
            torch.as_tensor(kg, dtype=torch.float32, device=default_log_scales.device).reshape(n)
            if kg is not None else torch.zeros((n,), dtype=torch.float32, device=default_log_scales.device)
        )
        if not out.get('passthrough', True) and out.get('log_scales_2d') is not None:
            log_s = torch.as_tensor(
                out['log_scales_2d'], dtype=default_log_scales.dtype, device=default_log_scales.device
            )
            return log_s, kappa_t
        return default_log_scales, kappa_t

    def _dens_g2_on_append(self, n_new, inherited_kappa=None, device=None):
        if not self._dens_g2_active():
            return
        dev = self._xyz.device if device is None else device
        n_new = int(n_new)
        if self._surfel_ids is None:
            self._sync_dens_g2_buffers(int(self.get_xyz.shape[0]))
            return
        if n_new <= 0:
            return
        new_ids = torch.as_tensor(self._dens_g2_adapter.id_tracker.on_extend(n_new), dtype=torch.int64, device=dev)
        new_vis = torch.zeros((n_new,), dtype=torch.int32, device=dev)
        if inherited_kappa is None:
            new_kap = torch.zeros((n_new,), dtype=torch.float32, device=dev)
        else:
            new_kap = torch.as_tensor(inherited_kappa, dtype=torch.float32, device=dev).reshape(n_new)
        self._surfel_ids = torch.cat((self._surfel_ids, new_ids), dim=0)
        self._visible_views = torch.cat((self._visible_views, new_vis), dim=0)
        self._surfel_kappa = torch.cat((self._surfel_kappa, new_kap), dim=0)

    def _dens_g2_on_prune(self, mask):
        if not self._dens_g2_active() or self._surfel_ids is None:
            return
        valid = ~mask
        self._surfel_ids = self._surfel_ids[valid]
        self._visible_views = self._visible_views[valid]
        self._surfel_kappa = self._surfel_kappa[valid]
        tracked = self._dens_g2_adapter.id_tracker.current_ids()
        if tracked.shape[0] == int(mask.shape[0]):
            self._dens_g2_adapter.id_tracker.on_prune(mask)
        else:
            self._dens_g2_adapter.id_tracker.reset(int(self._surfel_ids.shape[0]))

    def _sample_surfel_credibility(self, static_cred, current_camera):
        """Resolve per-surfel (N,) credibility from direct 1D input or 2D camera q_hat."""
        q_map = None
        if static_cred is not None:
            raw = static_cred
            if isinstance(raw, dict):
                raw = raw.get('q_hat', raw.get('static_cred'))
            elif hasattr(raw, 'q_hat') and getattr(raw, 'q_hat') is not None:
                raw = getattr(raw, 'q_hat')
            if isinstance(raw, (np.ndarray, torch.Tensor)) and raw.ndim == 2:
                q_map = raw
            else:
                return static_cred
        if q_map is None and current_camera is not None:
            q_map = getattr(current_camera, 'cred_q_hat', getattr(current_camera, 'q_hat', None))
        if q_map is None or current_camera is None:
            return static_cred
        xyz = self.get_xyz.detach()
        n = int(xyz.shape[0])
        if n == 0:
            return np.zeros((0,), dtype=np.float32)
        dev = xyz.device
        q_t = torch.as_tensor(q_map, dtype=torch.float32, device=dev)
        h, w = int(q_t.shape[0]), int(q_t.shape[1])
        w2v = current_camera.world_view_transform.to(device=dev, dtype=xyz.dtype)
        pts_cam = xyz @ w2v[:3, :3] + w2v[3, :3]
        z = pts_cam[:, 2]
        intr = getattr(current_camera, 'intrinsics', None)
        if intr is not None:
            fx, fy, cx, cy = float(intr['fx']), float(intr['fy']), float(intr['cx']), float(intr['cy'])
        elif hasattr(current_camera, 'fx'):
            fx, fy = float(current_camera.fx), float(current_camera.fy)
            cx, cy = float(current_camera.cx), float(current_camera.cy)
        else:
            fx = 0.5 * w / max(float(np.tan(0.5 * float(current_camera.FoVx))), 1e-6)
            fy = 0.5 * h / max(float(np.tan(0.5 * float(current_camera.FoVy))), 1e-6)
            cx, cy = 0.5 * w, 0.5 * h
        valid_z = z > 1e-3
        u = torch.floor(fx * (pts_cam[:, 0] / torch.clamp_min(z, 1e-3)) + cx).to(torch.int64)
        v = torch.floor(fy * (pts_cam[:, 1] / torch.clamp_min(z, 1e-3)) + cy).to(torch.int64)
        in_img = valid_z & (u >= 0) & (u < w) & (v >= 0) & (v < h)
        cred = torch.ones((n,), dtype=torch.float32, device=dev)
        if bool(in_img.any()):
            cred[in_img] = q_t[v[in_img], u[in_img]]
        return cred

    def _apply_merge_normal_filter(self, candidate_idx, inverse, counts, n_groups,
                                   keep_group, reject_normal, scaling, rotation,
                                   normal_consistency_threshold):
        if normal_consistency_threshold > 0:
            order = torch.argsort(inverse)
            sorted_positions = order
            group_sizes = counts.to(torch.int64)
            group_offsets = torch.zeros(n_groups + 1, dtype=torch.int64, device=inverse.device)
            group_offsets[1:] = torch.cumsum(group_sizes, dim=0)
            for g in torch.nonzero(keep_group, as_tuple=False).squeeze(-1).tolist():
                start, end = int(group_offsets[g].item()), int(group_offsets[g + 1].item())
                member_positions = sorted_positions[start:end]
                group_global_idx = candidate_idx[member_positions]
                normals_group = self._rotation_to_normals(rotation[group_global_idx])
                if not self._merge_group_normal_consistent(normals_group, normal_consistency_threshold):
                    keep_group[g] = False
                    reject_normal[g] = True
        if (self._dens_g2_active()
                and getattr(self._dens_g2_adapter.cfg, 'mode', 'off') in ('gated_densify', 'full')
                and bool(keep_group.any())):
            local_keep = keep_group[inverse]
            if bool(local_keep.any()):
                cand_keep = candidate_idx[local_keep]
                gids_keep = inverse[local_keep]
                kappa_keep = (
                    self._surfel_kappa[cand_keep]
                    if self._surfel_kappa is not None
                    else torch.zeros((cand_keep.shape[0],), dtype=torch.float32, device=cand_keep.device)
                )
                out = self._dens_g2_adapter.adapt_merge_candidates(
                    scaling[cand_keep], kappa_keep, rotation[cand_keep], gids_keep
                )
                if not out.get('passthrough', True):
                    acc = torch.zeros(n_groups, dtype=torch.bool, device=keep_group.device)
                    if out['accepted_groups']:
                        acc_idx = torch.as_tensor(out['accepted_groups'], dtype=torch.int64, device=keep_group.device)
                        acc[acc_idx] = True
                    rejected_g2 = keep_group & (~acc)
                    keep_group = keep_group & acc
                    reject_normal = reject_normal | rejected_g2
        return keep_group, reject_normal

    @_map_writer
    def create_from_pcd(self, pcd : BasicPointCloud, spatial_lr_scale : float, scale_multiplier : float = 1.0):
        self.spatial_lr_scale = spatial_lr_scale
        fused_point_cloud = torch.tensor(np.asarray(pcd.points)).float().cuda()
        fused_color = RGB2SH(torch.tensor(np.asarray(pcd.colors)).float().cuda())
        features = torch.zeros((fused_color.shape[0], 3, (self.max_sh_degree + 1) ** 2)).float().cuda()
        features[:, :3, 0 ] = fused_color
        features[:, 3:, 1:] = 0.0

        print("Number of points at initialisation : ", fused_point_cloud.shape[0])

        dist2 = torch.clamp_min(distCUDA2(torch.from_numpy(np.asarray(pcd.points)).float().cuda()), 0.0000001)
        scales = torch.log(torch.sqrt(dist2) * scale_multiplier)[...,None].repeat(1, 2)
        scales, _g2_kappa = self._dens_g2_init_scales(pcd.points, scales)
        scales = self._a2_apply_birth_clamp(scales.detach(), 'bootstrap')
        if self._a3_birth_max_scale is not None:
            scales = self._a3_apply_birth_clamp(scales, 'bootstrap')

        pcd_normals = getattr(pcd, "normals", None)
        if pcd_normals is not None and np.linalg.norm(np.asarray(pcd_normals), axis=1).sum() > 0:
            normals_t = torch.from_numpy(np.asarray(pcd_normals)).float().cuda()
            rots = self.normals_to_quaternions(normals_t)
        else:
            rots = torch.zeros((fused_point_cloud.shape[0], 4), device="cuda")
            rots[:, 0] = 1

        opacities = self.inverse_opacity_activation(0.1 * torch.ones((fused_point_cloud.shape[0], 1), dtype=torch.float, device="cuda"))

        self._xyz = nn.Parameter(fused_point_cloud.requires_grad_(True))
        self._features_dc = nn.Parameter(features[:,:,0:1].transpose(1, 2).contiguous().requires_grad_(True))
        self._features_rest = nn.Parameter(features[:,:,1:].transpose(1, 2).contiguous().requires_grad_(True))
        self._scaling = nn.Parameter(scales.requires_grad_(True))
        self._rotation = nn.Parameter(rots.requires_grad_(True))
        self._opacity = nn.Parameter(opacities.requires_grad_(True))
        self.max_radii2D = torch.zeros((self.get_xyz.shape[0]), device="cuda")
        if self._dens_g2_active():
            self._sync_dens_g2_buffers(self.get_xyz.shape[0], kappa=_g2_kappa)
        self.map_epoch += 1   # E-S6-R2 O2b: structural change

    @_map_writer
    def extend_xyz(self, pcd : BasicPointCloud, spatial_lr_scale : float, training_args):
        pts_np = np.asarray(pcd.points)
        colors_np = np.asarray(pcd.colors)
        pcd_normals = getattr(pcd, "normals", None)
        if pts_np.shape[0] == 0:
            return
        if self._dens_g2_active():
            cap = int(getattr(self._dens_g2_adapter.cfg, 'max_gaussians', 0))
            if cap > 0:
                headroom = max(0, cap - int(self.get_xyz.shape[0]))
                if headroom == 0:
                    return
                if pts_np.shape[0] > headroom:
                    pts_np = pts_np[:headroom]
                    colors_np = colors_np[:headroom]
                    if pcd_normals is not None:
                        pcd_normals = np.asarray(pcd_normals)[:headroom]

        new_xyz = torch.tensor(pts_np).float().cuda()
        new_color = RGB2SH(torch.tensor(colors_np).float().cuda())
        features = torch.zeros((new_color.shape[0], 3, (self.max_sh_degree + 1) ** 2)).float().cuda()
        features[:, :3, 0] = new_color
        features[:, 3:, 1:] = 0.0

        n_new = new_xyz.shape[0]
        if n_new < 4:
            if n_new > 1:
                pair = torch.cdist(new_xyz, new_xyz).pow(2)
                pair.fill_diagonal_(float('inf'))
                dist2 = pair.topk(min(3, n_new - 1), dim=1, largest=False).values.mean(dim=1)
                new_scales = torch.log(torch.sqrt(torch.clamp_min(dist2, 0.0000001)))[..., None].repeat(1, 2)
            else:
                fallback = self.get_scaling.detach()
                fallback = fallback[torch.isfinite(fallback)]
                if fallback.numel() == 0:
                    fallback = torch.tensor(max(1e-6, 0.01 * spatial_lr_scale),
                                            dtype=new_xyz.dtype, device=new_xyz.device)
                else:
                    fallback = fallback.median()
                new_scales = torch.log(torch.clamp_min(fallback, 1e-6)).reshape(1, 1).repeat(1, 2)
        else:
            dist2 = torch.clamp_min(distCUDA2(torch.from_numpy(pts_np).float().cuda()), 0.0000001)
            new_scales = torch.log(torch.sqrt(dist2))[..., None].repeat(1, 2)
        new_scales, _g2_kappa = self._dens_g2_init_scales(pts_np, new_scales)

        new_scales = self._a2_apply_birth_clamp(new_scales.detach(), 'extend')
        if self._a3_birth_max_scale is not None:
            new_scales = self._a3_apply_birth_clamp(new_scales, 'extend')
        if pcd_normals is not None and np.linalg.norm(np.asarray(pcd_normals), axis=1).sum() > 0:
            normals_t = torch.from_numpy(np.asarray(pcd_normals)).float().cuda()
            new_rots = self.normals_to_quaternions(normals_t)
        else:
            new_rots = torch.zeros((new_xyz.shape[0], 4), device="cuda")
            new_rots[:, 0] = 1

        new_opacities = self.inverse_opacity_activation(0.1 * torch.ones((new_xyz.shape[0], 1), dtype=torch.float, device="cuda"))

        new_features_dc = features[:, :, 0:1].transpose(1, 2).contiguous()
        new_features_rest = features[:, :, 1:].transpose(1, 2).contiguous()

        self.spatial_lr_scale = spatial_lr_scale

        # [T9] Append to the existing optimizer state instead of rebuilding it.
        # The old implementation concatenated the new parameters and then called
        # training_setup(), which re-created *all* Adam/MaskedAdam state (so every
        # existing Gaussian lost its exp_avg / exp_avg_sq momentum and, if
        # training_args lacked use_masked_adam, the optimizer silently flipped back
        # from MaskedAdam to plain Adam).  cat_tensors_to_optimizer() appends the
        # new rows with zeroed momentum while leaving the old rows' state intact,
        # and keeps the same optimizer object (so the class and the LR scheduler
        # `xyz_scheduler_args` are preserved and stay continuous).
        if self.optimizer is not None:
            d = {
                "xyz": new_xyz,
                "f_dc": new_features_dc,
                "f_rest": new_features_rest,
                "opacity": new_opacities,
                "scaling": new_scales,
                "rotation": new_rots,
            }
            optimizable_tensors = self.cat_tensors_to_optimizer(d)
            self._xyz = optimizable_tensors["xyz"]
            self._features_dc = optimizable_tensors["f_dc"]
            self._features_rest = optimizable_tensors["f_rest"]
            self._opacity = optimizable_tensors["opacity"]
            self._scaling = optimizable_tensors["scaling"]
            self._rotation = optimizable_tensors["rotation"]
            self.xyz_gradient_accum = torch.cat(
                (self.xyz_gradient_accum, torch.zeros((n_new, 1), device="cuda")), dim=0)
            self.denom = torch.cat(
                (self.denom, torch.zeros((n_new, 1), device="cuda")), dim=0)
            self.max_radii2D = torch.cat(
                (self.max_radii2D, torch.zeros(n_new, device="cuda")), dim=0)
            # [T-M2] map-extended points are not observed by any camera yet, so
            # they enter the merge statistics with zero gradient AND zero
            # observations; the denom>0 eligibility filter is what keeps them from
            # being treated as stable low-gradient points.
            if self.merge_grad_accum is not None:
                self.merge_grad_accum = torch.cat(
                    (self.merge_grad_accum, torch.zeros((n_new, 1), device="cuda")), dim=0)
                self.merge_grad_denom = torch.cat(
                    (self.merge_grad_denom, torch.zeros((n_new, 1), device="cuda")), dim=0)
            if self.prune_radii is not None:
                self.prune_radii = torch.cat(
                    (self.prune_radii, torch.zeros(n_new, device="cuda")), dim=0)
            self._dens_g2_on_append(n_new, inherited_kappa=_g2_kappa, device=new_xyz.device)
        else:
            # No optimizer yet (shouldn't happen in the normal SLAM flow where
            # bootstrap always calls training_setup first): fall back to a plain
            # concat and leave optimizer creation to the caller, mirroring the
            # old behaviour for this defensive branch.
            self._xyz = nn.Parameter(torch.cat((self._xyz, new_xyz), dim=0).requires_grad_(True))
            self._features_dc = nn.Parameter(torch.cat((self._features_dc, new_features_dc), dim=0).requires_grad_(True))
            self._features_rest = nn.Parameter(torch.cat((self._features_rest, new_features_rest), dim=0).requires_grad_(True))
            self._scaling = nn.Parameter(torch.cat((self._scaling, new_scales), dim=0).requires_grad_(True))
            self._rotation = nn.Parameter(torch.cat((self._rotation, new_rots), dim=0).requires_grad_(True))
            self._opacity = nn.Parameter(torch.cat((self._opacity, new_opacities), dim=0).requires_grad_(True))
            self.max_radii2D = torch.zeros((self.get_xyz.shape[0]), device="cuda")
            self._dens_g2_on_append(n_new, inherited_kappa=_g2_kappa, device=new_xyz.device)
        self.map_epoch += 1   # E-S6-R2 O2b: structural change
        self._xyz_epoch += 1  # E-S6-R2 Task-O3: xyz append epoch

    def training_setup(self, training_args):
        self.percent_dense = training_args.percent_dense
        self.xyz_gradient_accum = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
        self.denom = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
        if self._dens_g2_active() and (
            self._surfel_ids is None or self._surfel_ids.shape[0] != self.get_xyz.shape[0]
        ):
            self._sync_dens_g2_buffers(self.get_xyz.shape[0])
        # [T-M2] gates live on OptimizationParams so they arrive as CLI flags and
        # are recorded in cfg_args; both default to OFF, which leaves every buffer
        # below as None and the behaviour identical to before T-M2.
        self.merge_pre_densify_stats = bool(getattr(training_args, 'merge_pre_densify_stats', False))
        self.screen_prune_pre_densify_radii = bool(
            getattr(training_args, 'screen_prune_pre_densify_radii', False))
        if self.merge_pre_densify_stats:
            self.merge_grad_accum = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
            self.merge_grad_denom = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
        else:
            self.merge_grad_accum = None
            self.merge_grad_denom = None
        self.prune_radii = None
        self.merge_cycle_id = 0
        self.merge_last_boundary = None
        self.merge_densify_since_call = 0
        self.last_merge_counts = None

        l = [
            {'params': [self._xyz], 'lr': training_args.position_lr_init * self.spatial_lr_scale, "name": "xyz"},
            {'params': [self._features_dc], 'lr': training_args.feature_lr, "name": "f_dc"},
            {'params': [self._features_rest], 'lr': training_args.feature_lr / 20.0, "name": "f_rest"},
            {'params': [self._opacity], 'lr': training_args.opacity_lr, "name": "opacity"},
            {'params': [self._scaling], 'lr': training_args.scaling_lr, "name": "scaling"},
            {'params': [self._rotation], 'lr': training_args.rotation_lr, "name": "rotation"}
        ]

        use_masked = bool(getattr(training_args, 'use_masked_adam', False))
        if use_masked:
            from scene.masked_adam import MaskedAdam
            self.optimizer = MaskedAdam(l, lr=0.0, eps=1e-15)
        else:
            self.optimizer = torch.optim.Adam(l, lr=0.0, eps=1e-15)
        self.xyz_scheduler_args = get_expon_lr_func(lr_init=training_args.position_lr_init*self.spatial_lr_scale,
                                                    lr_final=training_args.position_lr_final*self.spatial_lr_scale,
                                                    lr_delay_mult=training_args.position_lr_delay_mult,
                                                    max_steps=training_args.position_lr_max_steps)

    def update_learning_rate(self, iteration):
        ''' Learning rate scheduling per step '''
        for param_group in self.optimizer.param_groups:
            if param_group["name"] == "xyz":
                lr = self.xyz_scheduler_args(iteration)
                param_group['lr'] = lr
                return lr

    def construct_list_of_attributes(self):
        l = ['x', 'y', 'z', 'nx', 'ny', 'nz']
        # All channels except the 3 DC
        for i in range(self._features_dc.shape[1]*self._features_dc.shape[2]):
            l.append('f_dc_{}'.format(i))
        for i in range(self._features_rest.shape[1]*self._features_rest.shape[2]):
            l.append('f_rest_{}'.format(i))
        l.append('opacity')
        for i in range(self._scaling.shape[1]):
            l.append('scale_{}'.format(i))
        for i in range(self._rotation.shape[1]):
            l.append('rot_{}'.format(i))
        return l

    def save_ply(self, path):
        mkdir_p(os.path.dirname(path))

        xyz = self._xyz.detach().cpu().numpy()
        normals = np.zeros_like(xyz)
        f_dc = self._features_dc.detach().transpose(1, 2).flatten(start_dim=1).contiguous().cpu().numpy()
        f_rest = self._features_rest.detach().transpose(1, 2).flatten(start_dim=1).contiguous().cpu().numpy()
        opacities = self._opacity.detach().cpu().numpy()
        scale = self._scaling.detach().cpu().numpy()
        rotation = self._rotation.detach().cpu().numpy()

        dtype_full = [(attribute, 'f4') for attribute in self.construct_list_of_attributes()]

        elements = np.empty(xyz.shape[0], dtype=dtype_full)
        attributes = np.concatenate((xyz, normals, f_dc, f_rest, opacities, scale, rotation), axis=1)
        elements[:] = list(map(tuple, attributes))
        el = PlyElement.describe(elements, 'vertex')
        PlyData([el]).write(path)

    @_map_writer
    def reset_opacity(self, value=0.01):
        # [E-S6-R3/T-OR-1] The 0.01 cap is now a parameter so the R2 arm (plan.md
        # §12.8.21.4) can raise it. Default keeps the pre-T-OR behaviour identical.
        opacities_new = self.inverse_opacity_activation(torch.min(self.get_opacity, torch.ones_like(self.get_opacity)*value))
        optimizable_tensors = self.replace_tensor_to_optimizer(opacities_new, "opacity")
        self._opacity = optimizable_tensors["opacity"]

    @_map_writer
    def decay_opacity(self, mask, decay_rate: float):
        # In-place multiplicative opacity decay for selected Gaussians. Unlike
        # reset_opacity (which goes through replace_tensor_to_optimizer and
        # zeroes Adam momentum for the *entire* opacity parameter), this
        # mutates the existing Parameter's data directly and leaves
        # exp_avg/exp_avg_sq untouched for every point, decayed or not. Used
        # as a soft alternative to prune_points() for provisionally-dynamic
        # Gaussians: repeated small decays let a point recover if a voxel's
        # dynamic confirmation lapses, instead of an irreversible hard delete
        # that has to fully regrow via densification once mistakenly triggered.
        if mask is None or not bool(mask.any()):
            return
        with torch.no_grad():
            decayed = torch.clamp(self.get_opacity[mask] * float(decay_rate), 1e-6, 1 - 1e-6)
            self._opacity.data[mask] = self.inverse_opacity_activation(decayed)
            if self._r3_map_lock is not None:
                self.map_epoch += 1

    @_map_writer
    def load_ply(self, path):
        plydata = PlyData.read(path)

        xyz = np.stack((np.asarray(plydata.elements[0]["x"]),
                        np.asarray(plydata.elements[0]["y"]),
                        np.asarray(plydata.elements[0]["z"])),  axis=1)
        opacities = np.asarray(plydata.elements[0]["opacity"])[..., np.newaxis]

        features_dc = np.zeros((xyz.shape[0], 3, 1))
        features_dc[:, 0, 0] = np.asarray(plydata.elements[0]["f_dc_0"])
        features_dc[:, 1, 0] = np.asarray(plydata.elements[0]["f_dc_1"])
        features_dc[:, 2, 0] = np.asarray(plydata.elements[0]["f_dc_2"])

        extra_f_names = [p.name for p in plydata.elements[0].properties if p.name.startswith("f_rest_")]
        extra_f_names = sorted(extra_f_names, key = lambda x: int(x.split('_')[-1]))
        assert len(extra_f_names)==3*(self.max_sh_degree + 1) ** 2 - 3
        features_extra = np.zeros((xyz.shape[0], len(extra_f_names)))
        for idx, attr_name in enumerate(extra_f_names):
            features_extra[:, idx] = np.asarray(plydata.elements[0][attr_name])
        # Reshape (P,F*SH_coeffs) to (P, F, SH_coeffs except DC)
        features_extra = features_extra.reshape((features_extra.shape[0], 3, (self.max_sh_degree + 1) ** 2 - 1))

        scale_names = [p.name for p in plydata.elements[0].properties if p.name.startswith("scale_")]
        scale_names = sorted(scale_names, key = lambda x: int(x.split('_')[-1]))
        scales = np.zeros((xyz.shape[0], len(scale_names)))
        for idx, attr_name in enumerate(scale_names):
            scales[:, idx] = np.asarray(plydata.elements[0][attr_name])

        rot_names = [p.name for p in plydata.elements[0].properties if p.name.startswith("rot")]
        rot_names = sorted(rot_names, key = lambda x: int(x.split('_')[-1]))
        rots = np.zeros((xyz.shape[0], len(rot_names)))
        for idx, attr_name in enumerate(rot_names):
            rots[:, idx] = np.asarray(plydata.elements[0][attr_name])

        self._xyz = nn.Parameter(torch.tensor(xyz, dtype=torch.float, device="cuda").requires_grad_(True))
        self._features_dc = nn.Parameter(torch.tensor(features_dc, dtype=torch.float, device="cuda").transpose(1, 2).contiguous().requires_grad_(True))
        self._features_rest = nn.Parameter(torch.tensor(features_extra, dtype=torch.float, device="cuda").transpose(1, 2).contiguous().requires_grad_(True))
        self._opacity = nn.Parameter(torch.tensor(opacities, dtype=torch.float, device="cuda").requires_grad_(True))
        self._scaling = nn.Parameter(torch.tensor(scales, dtype=torch.float, device="cuda").requires_grad_(True))
        self._rotation = nn.Parameter(torch.tensor(rots, dtype=torch.float, device="cuda").requires_grad_(True))

        self.active_sh_degree = self.max_sh_degree

    @_map_writer
    def replace_tensor_to_optimizer(self, tensor, name):
        optimizable_tensors = {}
        for group in self.optimizer.param_groups:
            if group["name"] == name:
                stored_state = self.optimizer.state.get(group['params'][0], None)
                stored_state["exp_avg"] = torch.zeros_like(tensor)
                stored_state["exp_avg_sq"] = torch.zeros_like(tensor)

                del self.optimizer.state[group['params'][0]]
                group["params"][0] = nn.Parameter(tensor.requires_grad_(True))
                self.optimizer.state[group['params'][0]] = stored_state

                optimizable_tensors[group["name"]] = group["params"][0]
        return optimizable_tensors

    def _prune_optimizer(self, mask):
        optimizable_tensors = {}
        for group in self.optimizer.param_groups:
            old_param = group['params'][0]
            stored_state = self.optimizer.state.get(old_param, None)
            if stored_state is not None:
                stored_state["exp_avg"] = stored_state["exp_avg"][mask]
                stored_state["exp_avg_sq"] = stored_state["exp_avg_sq"][mask]

                if old_param in self.optimizer.state:
                    del self.optimizer.state[old_param]
                group["params"][0] = nn.Parameter((group["params"][0][mask].requires_grad_(True)))
                self.optimizer.state[group['params'][0]] = stored_state

                optimizable_tensors[group["name"]] = group["params"][0]
            else:
                group["params"][0] = nn.Parameter(group["params"][0][mask].requires_grad_(True))
                optimizable_tensors[group["name"]] = group["params"][0]
        return optimizable_tensors

    @_map_writer
    def prune_points(self, mask):
        valid_points_mask = ~mask
        optimizable_tensors = self._prune_optimizer(valid_points_mask)

        self._xyz = optimizable_tensors["xyz"]
        self._features_dc = optimizable_tensors["f_dc"]
        self._features_rest = optimizable_tensors["f_rest"]
        self._opacity = optimizable_tensors["opacity"]
        self._scaling = optimizable_tensors["scaling"]
        self._rotation = optimizable_tensors["rotation"]

        self.xyz_gradient_accum = self.xyz_gradient_accum[valid_points_mask]

        self.denom = self.denom[valid_points_mask]
        self.max_radii2D = self.max_radii2D[valid_points_mask]
        # [T-M2] every parallel statistic must be sliced by the same mask, or the
        # merge/prune buffers silently lose index alignment with the points.
        if self.merge_grad_accum is not None:
            self.merge_grad_accum = self.merge_grad_accum[valid_points_mask]
            self.merge_grad_denom = self.merge_grad_denom[valid_points_mask]
        if self.prune_radii is not None:
            self.prune_radii = self.prune_radii[valid_points_mask]
        self._dens_g2_on_prune(mask)
        self.map_epoch += 1   # E-S6-R2 O2b: structural change

    @_map_writer
    def cat_tensors_to_optimizer(self, tensors_dict):
        optimizable_tensors = {}
        for group in self.optimizer.param_groups:
            assert len(group["params"]) == 1
            extension_tensor = tensors_dict[group["name"]]
            stored_state = self.optimizer.state.get(group['params'][0], None)
            if stored_state is not None:

                stored_state["exp_avg"] = torch.cat((stored_state["exp_avg"], torch.zeros_like(extension_tensor)), dim=0)
                stored_state["exp_avg_sq"] = torch.cat((stored_state["exp_avg_sq"], torch.zeros_like(extension_tensor)), dim=0)

                del self.optimizer.state[group['params'][0]]
                group["params"][0] = nn.Parameter(torch.cat((group["params"][0], extension_tensor), dim=0).requires_grad_(True))
                self.optimizer.state[group['params'][0]] = stored_state

                optimizable_tensors[group["name"]] = group["params"][0]
            else:
                group["params"][0] = nn.Parameter(torch.cat((group["params"][0], extension_tensor), dim=0).requires_grad_(True))
                optimizable_tensors[group["name"]] = group["params"][0]

        return optimizable_tensors

    @_map_writer
    def densification_postfix(self, new_xyz, new_features_dc, new_features_rest, new_opacities,
                              new_scaling, new_rotation, inherited_merge_stats=None,
                              reset_merge_stats=False, dens_g2_kappa=None):
        d = {"xyz": new_xyz,
        "f_dc": new_features_dc,
        "f_rest": new_features_rest,
        "opacity": new_opacities,
        "scaling" : new_scaling,
        "rotation" : new_rotation}

        optimizable_tensors = self.cat_tensors_to_optimizer(d)
        self._xyz = optimizable_tensors["xyz"]
        self._features_dc = optimizable_tensors["f_dc"]
        self._features_rest = optimizable_tensors["f_rest"]
        self._opacity = optimizable_tensors["opacity"]
        self._scaling = optimizable_tensors["scaling"]
        self._rotation = optimizable_tensors["rotation"]

        self.xyz_gradient_accum = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
        self.denom = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
        self.max_radii2D = torch.zeros((self.get_xyz.shape[0]), device="cuda")

        # [T-M2] The merge statistics deliberately do NOT follow the three lines
        # above: they survive densification so a merge run afterwards still sees
        # the gradients that produced this densification.  Cloned/split rows
        # inherit their parent's statistics, which is the same value the parent
        # contributed to being selected in the first place.
        n_new = new_xyz.shape[0]
        if self.merge_grad_accum is not None:
            if reset_merge_stats:
                self.merge_grad_accum = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
                self.merge_grad_denom = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
            else:
                if inherited_merge_stats is None:
                    accum = torch.zeros((n_new, 1), device="cuda")
                    denom = torch.zeros((n_new, 1), device="cuda")
                else:
                    accum, denom = inherited_merge_stats
                    if accum.shape[0] != n_new:
                        raise RuntimeError(
                            'inherited merge stats have %d rows but %d points were '
                            'appended' % (accum.shape[0], n_new))
                self.merge_grad_accum = torch.cat((self.merge_grad_accum, accum), dim=0)
                self.merge_grad_denom = torch.cat((self.merge_grad_denom, denom), dim=0)
            if self.merge_grad_accum.shape[0] != self.get_xyz.shape[0]:
                raise RuntimeError(
                    'merge statistics length %d does not match point count %d'
                    % (self.merge_grad_accum.shape[0], self.get_xyz.shape[0]))
        # Screen-prune snapshot keeps the pre-densification radii for surviving
        # points; freshly created ones have never been rendered, so they start at 0.
        if self.prune_radii is not None:
            self.prune_radii = torch.cat(
                (self.prune_radii, torch.zeros(n_new, device="cuda")), dim=0)
        self._dens_g2_on_append(n_new, inherited_kappa=dens_g2_kappa, device=new_xyz.device)

    def _inherit_merge_stats(self, mask, repeat=1):
        """Statistics handed to freshly created points (T-M2, gate OFF -> None)."""
        if self.merge_grad_accum is None:
            return None
        accum = self.merge_grad_accum[mask]
        denom = self.merge_grad_denom[mask]
        if repeat > 1:
            accum = accum.repeat(repeat, 1)
            denom = denom.repeat(repeat, 1)
        return accum, denom

    @_map_writer
    def densify_and_split(self, grads, grad_threshold, scene_extent, N=2, selected_mask=None):
        n_init_points = self.get_xyz.shape[0]
        if selected_mask is not None:
            selected_pts_mask = selected_mask.to(device=self._xyz.device, dtype=torch.bool)
        else:
            # Extract points that satisfy the gradient condition
            padded_grad = torch.zeros((n_init_points), device="cuda")
            padded_grad[:grads.shape[0]] = grads.squeeze()
            selected_pts_mask = torch.where(padded_grad >= grad_threshold, True, False)
            selected_pts_mask = torch.logical_and(selected_pts_mask,
                                                  torch.max(self.get_scaling, dim=1).values > self.percent_dense*scene_extent)

        stds = self.get_scaling[selected_pts_mask].repeat(N,1)
        stds = torch.cat([stds, 0 * torch.ones_like(stds[:,:1])], dim=-1)
        means = torch.zeros_like(stds)
        samples = torch.normal(mean=means, std=stds)
        rots = build_rotation(self._rotation[selected_pts_mask]).repeat(N,1,1)
        new_xyz = torch.bmm(rots, samples.unsqueeze(-1)).squeeze(-1) + self.get_xyz[selected_pts_mask].repeat(N, 1)
        new_scaling = self.scaling_inverse_activation(self.get_scaling[selected_pts_mask].repeat(N,1) / (0.8*N))
        new_rotation = self._rotation[selected_pts_mask].repeat(N,1)
        new_features_dc = self._features_dc[selected_pts_mask].repeat(N,1,1)
        new_features_rest = self._features_rest[selected_pts_mask].repeat(N,1,1)
        new_opacity = self._opacity[selected_pts_mask].repeat(N,1)
        inh_kappa = (self._surfel_kappa[selected_pts_mask].repeat(N)
                     if self._surfel_kappa is not None else None)

        self.densification_postfix(new_xyz, new_features_dc, new_features_rest, new_opacity, new_scaling, new_rotation,
                                   inherited_merge_stats=self._inherit_merge_stats(selected_pts_mask, N),
                                   dens_g2_kappa=inh_kappa)

        prune_filter = torch.cat((selected_pts_mask, torch.zeros(N * selected_pts_mask.sum(), device="cuda", dtype=bool)))
        self.prune_points(prune_filter)

        return int(selected_pts_mask.sum()), int(new_xyz.shape[0])

    @_map_writer
    def densify_and_clone(self, grads, grad_threshold, scene_extent, selected_mask=None):
        if selected_mask is not None:
            selected_pts_mask = selected_mask.to(device=self._xyz.device, dtype=torch.bool)
        else:
            # Extract points that satisfy the gradient condition
            selected_pts_mask = torch.where(torch.norm(grads, dim=-1) >= grad_threshold, True, False)
            selected_pts_mask = torch.logical_and(selected_pts_mask,
                                                  torch.max(self.get_scaling, dim=1).values <= self.percent_dense*scene_extent)
        
        new_xyz = self._xyz[selected_pts_mask]
        new_features_dc = self._features_dc[selected_pts_mask]
        new_features_rest = self._features_rest[selected_pts_mask]
        new_opacities = self._opacity[selected_pts_mask]
        new_scaling = self._scaling[selected_pts_mask]
        new_rotation = self._rotation[selected_pts_mask]
        inh_kappa = self._surfel_kappa[selected_pts_mask] if self._surfel_kappa is not None else None

        self.densification_postfix(new_xyz, new_features_dc, new_features_rest, new_opacities, new_scaling, new_rotation,
                                   inherited_merge_stats=self._inherit_merge_stats(selected_pts_mask),
                                   dens_g2_kappa=inh_kappa)

        return int(new_xyz.shape[0])

    @_map_writer
    def densify_and_prune(self, max_grad, min_opacity, extent, max_screen_size,
                          static_cred=None, visible_views=None, current_camera=None):
        grads = self.xyz_gradient_accum / self.denom
        grads[grads.isnan()] = 0.0

        n_before = self.get_xyz.shape[0]
        op_p0 = opacity_quantiles(self.get_opacity)

        # [T-M2 gate B] capture the screen radii accumulated so far BEFORE
        # clone/split clear them. densification_postfix() extends the snapshot with
        # zeros for new points and prune_points() slices it with the same mask, so
        # it stays index-aligned with the point set. Without this the screen-size
        # category reads the just-cleared buffer and can never fire (T-OR-2
        # measured n_prune_screen == 0 in every run).
        if self.screen_prune_pre_densify_radii:
            self.prune_radii = self.max_radii2D.clone()

        if (self._dens_g2_active()
                and getattr(self._dens_g2_adapter.cfg, 'mode', 'off') in ('gated_densify', 'full')):
            cred_in = self._sample_surfel_credibility(static_cred, current_camera)
            vis_in = self._visible_views if visible_views is None else visible_views
            g2_res = self._dens_g2_adapter.adapt_densify_masks(
                grads, self.get_scaling, kappa_geom=self._surfel_kappa,
                static_cred=cred_in, visible_views=vis_in, scene_extent=extent,
                percent_dense=self.percent_dense, grad_threshold=max_grad,
                current_n=n_before, surfel_ids=self._surfel_ids,
            )
            clone_mask_t = torch.as_tensor(g2_res['clone_mask'], dtype=torch.bool, device=self._xyz.device)
            split_mask_pre = torch.as_tensor(g2_res['split_mask'], dtype=torch.bool, device=self._xyz.device)
            n_clone = self.densify_and_clone(grads, max_grad, extent, selected_mask=clone_mask_t)
            split_mask_t = torch.cat(
                (split_mask_pre, torch.zeros(n_clone, dtype=torch.bool, device=self._xyz.device)), dim=0
            )
            n_split_parents, n_split = self.densify_and_split(grads, max_grad, extent, selected_mask=split_mask_t)
        else:
            n_clone = self.densify_and_clone(grads, max_grad, extent)
            n_split_parents, n_split = self.densify_and_split(grads, max_grad, extent)

        radii_for_prune = self.max_radii2D
        if self.screen_prune_pre_densify_radii:
            radii_for_prune = self.prune_radii
            n_now = self.get_xyz.shape[0]
            if radii_for_prune is None or radii_for_prune.shape[0] != n_now:
                self.prune_radii = None
                raise RuntimeError(
                    'screen-prune radius snapshot has %s rows but the point set has %d'
                    % (None if radii_for_prune is None else radii_for_prune.shape[0], n_now))

        masks = build_prune_masks(
            self.get_opacity, min_opacity,
            max_radii2D=radii_for_prune,
            max_screen_size=max_screen_size,
            scaling_max=self.get_scaling.max(dim=1).values,
            extent=extent,
        )
        n_prune_opacity = int(masks['opacity'].sum())
        n_prune_screen = int(masks['screen'].sum())
        n_prune_world = int(masks['world'].sum())
        n_prune_union = int(masks['union'].sum())
        # The union is exactly what the pre-T-OR chained logical_or produced.
        self.prune_points(masks['union'])
        # The snapshot only describes this densification cycle; max_radii2D itself
        # keeps its original clearing schedule so the next interval restarts.
        self.prune_radii = None
        n_after = self.get_xyz.shape[0]
        op_p1 = opacity_quantiles(self.get_opacity)

        torch.cuda.empty_cache()

        return {
            'n_before': n_before,
            'n_clone': n_clone,
            'n_split': n_split,
            'n_split_parents': n_split_parents,
            'n_prune_opacity': n_prune_opacity,
            'n_prune_screen': n_prune_screen,
            'n_prune_world': n_prune_world,
            'n_prune_union': n_prune_union,
            'n_after': n_after,
            'op_p5_before': op_p0[0], 'op_p50_before': op_p0[1], 'op_p95_before': op_p0[2],
            'op_p5_after': op_p1[0], 'op_p50_after': op_p1[1], 'op_p95_after': op_p1[2],
        }

    def add_densification_stats(self, viewspace_point_tensor, update_filter):
        grad_norm = torch.norm(viewspace_point_tensor.grad[update_filter], dim=-1, keepdim=True)
        self.xyz_gradient_accum[update_filter] += grad_norm
        self.denom[update_filter] += 1
        # [T-M2] the merge keeps its own running copy so it still has the
        # pre-densification values after xyz_gradient_accum is cleared.
        if self.merge_grad_accum is not None:
            self.merge_grad_accum[update_filter] += grad_norm
            self.merge_grad_denom[update_filter] += 1
        if self._visible_views is not None:
            self._visible_views[update_filter] += 1

    def _merge_group_normal_consistent(self, normals_group, threshold):
        if threshold <= 0:
            return True
        normals_group = torch.nn.functional.normalize(normals_group, dim=-1)
        sim = normals_group @ normals_group.t()
        return bool(sim.min().item() >= threshold)

    def _average_rotation_quaternion(self, quats):
        reference = quats[0:1]
        signs = torch.sign((quats * reference).sum(dim=-1, keepdim=True))
        signs[signs == 0] = 1
        aligned = quats * signs
        avg = aligned.mean(dim=0)
        return torch.nn.functional.normalize(avg, dim=0)

    @_map_writer
    def append_merged_points(self, xyz, scaling, rotation, opacity, features_dc, features_rest,
                             reset_momentum=False, dens_g2_kappa=None):
        if xyz.shape[0] == 0:
            return

        scaling_param = self.scaling_inverse_activation(torch.clamp_min(scaling, 1e-6))
        opacity_param = self.inverse_opacity_activation(torch.clamp(opacity, 1e-4, 1 - 1e-4))

        n_before = self.get_xyz.shape[0]
        self.densification_postfix(xyz, features_dc, features_rest, opacity_param, scaling_param, rotation,
                                   reset_merge_stats=True, dens_g2_kappa=dens_g2_kappa)

        if reset_momentum:
            n_after = self.get_xyz.shape[0]
            appended_mask = torch.zeros(n_after, dtype=torch.bool, device=self.get_xyz.device)
            appended_mask[n_before:] = True
            for group in self.optimizer.param_groups:
                state = self.optimizer.state.get(group['params'][0], None)
                if state is not None and "exp_avg" in state:
                    state["exp_avg"][appended_mask] = 0
                    state["exp_avg_sq"][appended_mask] = 0

    def _merge_close_points_impl(self, candidate_idx, voxel_size, grad_threshold, min_group_points,
                                  radius_scale, max_spread_ratio, reset_momentum, debug,
                                  normal_consistency_threshold, avg_attributes):
        """Vectorized voxel-group merge.

        The previous implementation ran a Python `for g in range(n_groups)`
        loop, and every iteration's `.item()`/boolean-tensor branch forced a
        GPU sync. With thousands of voxel groups per call this measured as
        multi-second stalls (up to ~11.5s) dwarfing the ~30ms steady-state
        iteration cost and blocking real-time training. Grouped reductions
        below (count/centroid/spread/grad-mean/representative-index/averaged
        attributes) use `scatter_reduce_`, so the common path (normal
        consistency disabled, the default) does zero per-group Python work.
        The optional normal-consistency check keeps its exact pairwise-min
        semantics but only runs over groups that already passed the cheap
        vectorized filters, using one presorted pass instead of a
        `torch.nonzero` call per group.
        """
        result = dict(n_groups=0, n_reject_unobserved=0, n_reject_grad=0,
                      n_reject_size=0, n_reject_spread=0, n_reject_normal=0,
                      n_reject_union=0, n_merged_groups=0, n_removed=0, n_appended=0)
        if candidate_idx.numel() == 0:
            return result

        xyz = self.get_xyz
        n_total = xyz.shape[0]
        cand_xyz = xyz[candidate_idx]
        device = xyz.device
        dtype = cand_xyz.dtype
        n_cand = candidate_idx.shape[0]

        voxel_coords = torch.floor(cand_xyz / voxel_size).to(torch.int64)
        _, inverse = torch.unique(voxel_coords, dim=0, return_inverse=True)
        n_groups = int(inverse.max().item()) + 1 if inverse.numel() > 0 else 0
        if n_groups == 0:
            return result
        result['n_groups'] = n_groups

        def group_reduce(values, reduce, include_self=False, fill=0.0):
            flat = values.reshape(n_cand, -1)
            out = torch.full((n_groups, flat.shape[1]), fill, device=device, dtype=flat.dtype)
            idx = inverse.unsqueeze(-1).expand(-1, flat.shape[1])
            out.scatter_reduce_(0, idx, flat, reduce=reduce, include_self=include_self)
            return out.reshape((n_groups,) + values.shape[1:])

        counts = group_reduce(torch.ones(n_cand, device=device, dtype=dtype), 'sum', include_self=True)
        counts = counts.squeeze(-1)
        centroid = group_reduce(cand_xyz, 'mean')

        dist_to_centroid = torch.norm(cand_xyz - centroid[inverse], dim=-1)
        spread = group_reduce(dist_to_centroid.unsqueeze(-1), 'amax',
                               include_self=True, fill=float('-inf')).squeeze(-1)

        reject_size = ~(counts >= min_group_points)
        reject_spread = ~(spread <= max_spread_ratio * voxel_size)
        reject_unobserved = torch.zeros(n_groups, dtype=torch.bool, device=device)
        if self.merge_pre_densify_stats:
            # Form groups on the COMPLETE candidate domain, then reject a whole
            # voxel if even one member lacks observations (never drop members).
            unobserved = (self.merge_grad_denom[candidate_idx] <= 0).to(dtype)
            reject_unobserved = group_reduce(unobserved, 'amax').squeeze(-1) > 0
        reject_grad = torch.zeros_like(reject_unobserved)
        keep_group = ~(reject_size | reject_spread | reject_unobserved)

        # [T-M2] With the gate on, read the statistics that survived densification.
        # Reading xyz_gradient_accum here (the pre-T-M2 behaviour) always sees the
        # zeros that densification_postfix() just wrote, so the gradient condition
        # accepted every group and filtered nothing.
        if self.merge_pre_densify_stats and self.merge_grad_accum is not None:
            grad_accum = self.merge_grad_accum
            grad_denom = self.merge_grad_denom
        else:
            grad_accum = self.xyz_gradient_accum
            grad_denom = self.denom
        grads = grad_accum / torch.clamp_min(grad_denom, 1)
        grads[grads.isnan()] = 0.0
        grads = grads.squeeze(-1)
        if grad_threshold is not None and grad_threshold > 0:
            cand_grad = grads[candidate_idx]
            grad_mean = group_reduce(cand_grad.unsqueeze(-1), 'mean').squeeze(-1)
            reject_grad = ~(grad_mean <= grad_threshold) & ~reject_unobserved
            keep_group &= ~reject_grad

        # Representative point per group: the candidate with the smallest
        # position in candidate_idx, matching the original loop's
        # `group_global_idx[0]` (torch.nonzero preserves ascending order).
        positions = torch.arange(n_cand, device=device, dtype=torch.int64)
        rep_position = group_reduce(positions.unsqueeze(-1).to(dtype), 'amin',
                                     include_self=True, fill=float('inf')).squeeze(-1).to(torch.int64)
        rep_global = candidate_idx[rep_position]

        rotation = self._rotation
        opacity = self.get_opacity
        f_dc = self._features_dc
        f_rest = self._features_rest
        scaling = self.get_scaling

        reject_normal = torch.zeros_like(keep_group)
        keep_group, reject_normal = self._apply_merge_normal_filter(
            candidate_idx, inverse, counts, n_groups, keep_group, reject_normal,
            scaling, rotation, normal_consistency_threshold)

        for name, mask in (('unobserved', reject_unobserved), ('grad', reject_grad),
                           ('size', reject_size), ('spread', reject_spread),
                           ('normal', reject_normal), ('union', ~keep_group)):
            result['n_reject_' + name] = int(mask.sum().item())
        keep_idx = torch.nonzero(keep_group, as_tuple=False).squeeze(-1)
        if keep_idx.numel() == 0:
            return result

        new_xyz = centroid[keep_idx]
        merged_scale_all = group_reduce(scaling[candidate_idx], 'amax',
                                         include_self=True, fill=float('-inf'))
        new_scaling = merged_scale_all[keep_idx] * radius_scale

        if avg_attributes:
            reference = rotation[rep_global]
            cand_rotation = rotation[candidate_idx]
            signs = torch.sign((cand_rotation * reference[inverse]).sum(dim=-1, keepdim=True))
            signs[signs == 0] = 1
            aligned_rotation = cand_rotation * signs
            avg_rotation_all = group_reduce(aligned_rotation, 'mean')
            new_rotation = torch.nn.functional.normalize(avg_rotation_all[keep_idx], dim=-1)
            new_opacity = group_reduce(opacity[candidate_idx], 'mean')[keep_idx]
            new_fdc = group_reduce(f_dc[candidate_idx], 'mean')[keep_idx]
            new_frest = group_reduce(f_rest[candidate_idx], 'mean')[keep_idx]
        else:
            new_rotation = rotation[rep_global][keep_idx]
            new_opacity = opacity[rep_global][keep_idx]
            new_fdc = f_dc[rep_global][keep_idx]
            new_frest = f_rest[rep_global][keep_idx]

        if debug:
            for i in keep_idx.tolist():
                print(f"[merge] group_size={int(counts[i].item())} "
                      f"centroid={centroid[i].tolist()} scale={(merged_scale_all[i] * radius_scale).tolist()}")

        remove_local_mask = torch.isin(inverse, keep_idx)
        remove_global_idx = candidate_idx[remove_local_mask]
        prune_mask = torch.zeros(n_total, dtype=torch.bool, device=device)
        prune_mask[remove_global_idx] = True

        merged_kappa = None
        if self._surfel_kappa is not None:
            merged_kappa = group_reduce(self._surfel_kappa[candidate_idx].unsqueeze(-1), 'amax',
                                        include_self=True, fill=float('-inf')).squeeze(-1)[keep_idx]
        self.append_merged_points(new_xyz, new_scaling, new_rotation, new_opacity, new_fdc, new_frest,
                                   reset_momentum=reset_momentum, dens_g2_kappa=merged_kappa)

        if self.get_xyz.shape[0] > n_total:
            extra = self.get_xyz.shape[0] - n_total
            prune_mask = torch.cat([prune_mask, torch.zeros(extra, dtype=torch.bool, device=device)], dim=0)

        self.prune_points(prune_mask)
        result.update(n_merged_groups=int(keep_idx.numel()),
                      n_removed=int(remove_global_idx.numel()),
                      n_appended=int(new_xyz.shape[0]))
        return result

    def _merge_candidate_index(self, visible_mask):
        """Point indices to consider for merging, validated against the point set.

        The caller in train_slam.py hands in the current iteration's
        ``visibility_filter``, but a merge runs right after ``densify_and_prune()``
        has changed the point count, so a stale mask indexes the wrong points (or
        runs off the end).  Failing loudly is the only safe option here.
        """
        n_total = self.get_xyz.shape[0]
        if visible_mask is None:
            return torch.arange(n_total, device=self.get_xyz.device)
        if visible_mask.ndim != 1 or visible_mask.dtype != torch.bool:
            raise RuntimeError('merge visible_mask must be a one-dimensional bool tensor')
        if visible_mask.shape[0] != n_total:
            raise RuntimeError(
                'merge visible_mask has %d entries but the model holds %d points; '
                'the mask comes from a render taken before the last densification'
                % (visible_mask.shape[0], n_total))
        return torch.nonzero(visible_mask, as_tuple=False).squeeze(-1)

    def _scheduled_merge(self, voxel_size, grad_threshold, min_group_points,
                         radius_scale, max_spread_ratio, reset_momentum, debug,
                         visible_mask, normal_consistency_threshold, avg_attributes,
                         boundary_iteration, fov):
        # Exceptions deliberately leave this cycle uncommitted; the caller must
        # abort rather than continue with possibly partially mutated model state.
        if self.merge_pre_densify_stats:
            n = self.get_xyz.shape[0]
            if (self.merge_grad_accum is None or self.merge_grad_denom is None
                    or self.merge_grad_accum.shape != (n, 1)
                    or self.merge_grad_denom.shape != (n, 1)):
                raise RuntimeError('merge statistics are missing or misaligned')
        candidates = (torch.empty(0, dtype=torch.long, device=self.get_xyz.device)
                      if fov and visible_mask is None
                      else self._merge_candidate_index(visible_mask))
        result = self._merge_close_points_impl(
            candidates, voxel_size, grad_threshold, min_group_points, radius_scale,
            max_spread_ratio, reset_momentum, debug, normal_consistency_threshold,
            avg_attributes)
        cycle = self.merge_cycle_id
        result.update(merge_call=cycle + 1, cycle_id=cycle,
                      previous_boundary=self.merge_last_boundary,
                      boundary_iteration=boundary_iteration,
                      voxel_size=voxel_size, grad_threshold=grad_threshold,
                      min_group_points=min_group_points, radius_scale=radius_scale,
                      max_spread_ratio=max_spread_ratio,
                      normal_consistency_threshold=normal_consistency_threshold,
                      avg_attributes=bool(avg_attributes), reset_momentum=bool(reset_momentum),
                      merge_pre_densify_stats=self.merge_pre_densify_stats,
                      screen_prune_pre_densify_radii=self.screen_prune_pre_densify_radii,
                      mode='fov' if fov else 'global', stats_version='tmr-r2-v1')
        if self.merge_grad_accum is not None:
            self.merge_grad_accum.zero_()
            self.merge_grad_denom.zero_()
        self.merge_cycle_id += 1
        self.merge_last_boundary = boundary_iteration
        self.merge_densify_since_call = 0
        self.last_merge_counts = result
        return result

    @_map_writer
    def merge_close_points(self, voxel_size, grad_threshold, min_group_points, radius_scale,
                           max_spread_ratio, reset_momentum, debug=False, visible_mask=None,
                           normal_consistency_threshold=0.0, avg_attributes=False,
                           boundary_iteration=None):
        return self._scheduled_merge(
            voxel_size, grad_threshold, min_group_points, radius_scale, max_spread_ratio,
            reset_momentum, debug, visible_mask, normal_consistency_threshold,
            avg_attributes, boundary_iteration, False)

    @_map_writer
    def merge_close_points_FOV(self, voxel_size, grad_threshold, min_group_points, radius_scale,
                              max_spread_ratio, reset_momentum, debug=False, visible_mask=None,
                              normal_consistency_threshold=0.0, avg_attributes=False,
                              boundary_iteration=None):
        return self._scheduled_merge(
            voxel_size, grad_threshold, min_group_points, radius_scale, max_spread_ratio,
            reset_momentum, debug, visible_mask, normal_consistency_threshold,
            avg_attributes, boundary_iteration, True)
