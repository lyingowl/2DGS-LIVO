"""Optional, OOM-only densification cap for the EXT-G1 fallback attempt.

The primary run is the unmodified official densification schedule.  If and
only if that run hits a real CUDA OOM, the approved fallback caps the *net
increase* before clone/split so that ``N + n_clone + n_split <= 400000``.
A split replaces one point by two (net +1), a clone adds one point (net +1);
therefore the budget used here is exactly the 3DGS net increase.

The patch is applied by monkeypatching ``GaussianModel.densify_and_prune`` at
runtime; no optimisation code is edited on disk.  Candidates are ranked by
gradient magnitude (stable tie-break by index); dropped candidates get a zero
gradient so the official clone/split code selects exactly the kept set.
"""
from __future__ import annotations

import json
import os

import torch


def install(cap, log_path=None):
    from scene.gaussian_model import GaussianModel

    original = GaussianModel.densify_and_prune

    def capped(self, max_grad, min_opacity, extent, max_screen_size, radii):
        grads = self.xyz_gradient_accum / self.denom
        grads[grads.isnan()] = 0.0

        n_before = int(self.get_xyz.shape[0])
        if n_before >= cap:
            budget = 0
        else:
            budget = cap - n_before

        scores = torch.norm(grads, dim=-1)
        max_scaling = torch.max(self.get_scaling, dim=1).values
        clone_mask = (scores >= max_grad) & (max_scaling <= self.percent_dense * extent)
        split_mask = (scores >= max_grad) & (max_scaling > self.percent_dense * extent)
        n_clone = int(clone_mask.sum().item())
        n_split = int(split_mask.sum().item())
        requested = n_clone + n_split

        kept_clone, kept_split = n_clone, n_split
        if requested > budget:
            candidate = clone_mask | split_mask
            idx = torch.nonzero(candidate, as_tuple=False).flatten()
            order = idx[torch.argsort(scores[idx], descending=True, stable=True)]
            drop = order[budget:]
            if drop.numel():
                grads[drop] = 0.0
            kept = order[:budget]
            kept_clone = int(clone_mask[kept].sum().item())
            kept_split = int(split_mask[kept].sum().item())

        self.tmp_radii = radii
        self.densify_and_clone(grads, max_grad, extent)
        self.densify_and_split(grads, max_grad, extent)

        prune_mask = (self.get_opacity < min_opacity).squeeze()
        if max_screen_size:
            big_points_vs = self.max_radii2D > max_screen_size
            big_points_ws = self.get_scaling.max(dim=1).values > 0.1 * extent
            prune_mask = torch.logical_or(torch.logical_or(prune_mask, big_points_vs), big_points_ws)
        self.prune_points(prune_mask)
        self.tmp_radii = None
        torch.cuda.empty_cache()

        if log_path:
            row = {
                'event': 'densify_cap',
                'cap': int(cap),
                'n_before': n_before,
                'n_after': int(self.get_xyz.shape[0]),
                'requested_clone': n_clone,
                'requested_split': n_split,
                'requested_net_increase': requested,
                'budget': int(budget),
                'kept_clone': kept_clone,
                'kept_split': kept_split,
                'kept_net_increase': kept_clone + kept_split,
                'capped': bool(requested > budget),
            }
            with open(log_path, 'a') as stream:
                stream.write(json.dumps(row, sort_keys=True) + '\n')

    GaussianModel.densify_and_prune = capped
    return {'original': original, 'cap': cap}
