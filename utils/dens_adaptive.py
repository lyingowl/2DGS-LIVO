"""Static-credibility & curvature-adaptive 2DGS densification (`DENS-G1`, Goal G16).

Pure CPU Python + NumPy + SciPy (`cKDTree`) module (zero torch / CUDA / ROS imports)
implementing Phase 2 Module G algorithms:
  1. k-NN local PCA curvature, normal, and surface density estimation.
  2. Curvature-bounded scale initialization keeping e_geom = 0.5 * kappa * r^2 <= e_tol.
  3. Variational Holder-optimal density target n*(x) proportional to (W * kappa^2)^(1/3).
  4. Static-credibility-, visibility-, anisotropy-, and curvature-gated clone/split selection.
  5. Multi-view FoV spawn filter + RLock-protected delayed-fusion quarantine buffer.
  6. Flat-region curvature-aware merge gating + occlusion-release tracker (E1 hook).
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.spatial import cKDTree


@dataclass(frozen=True)
class DensificationConfig:
    """Configuration for curvature- & credibility-adaptive 2DGS densification."""

    k_neighbors: int = 16
    e_tol_m: float = 0.02
    r_min_m: float = 0.005
    r_max_m: float = 0.20
    kappa_min: float = 0.05
    kappa_flat_max: float = 2.0
    aniso_max: float = 4.0
    grad_base: float = 2e-4
    curv_grad_boost: float = 2.5
    tau_static_densify: float = 0.65
    tau_static_spawn: float = 0.55
    min_fov_views: int = 1
    min_spawn_depth_m: float = 0.2
    max_spawn_depth_m: float = 20.0
    quarantine_confirm_hits: int = 2
    quarantine_max_age: int = 20
    quarantine_voxel_m: float = 0.05
    flat_merge_scale_mult: float = 2.0
    base_merge_scale_m: float = 0.05
    normal_cos_min: float = 0.92
    split_require_grad_ratio: float = 0.0


def estimate_local_geometry_knn(
    xyz: np.ndarray,
    k: int = 16,
    batch_size: int = 50000,
    tree: Optional[cKDTree] = None,
    workers: int = 4,
) -> Dict[str, Any]:
    """Estimate local tangent normals, curvature proxy kappa_geom, and density via cKDTree PCA."""
    pts_all = np.asarray(xyz, dtype=np.float64)
    n = int(pts_all.shape[0])
    if n == 0:
        empty3 = np.zeros((0, 3), dtype=np.float64)
        empty1 = np.zeros((0,), dtype=np.float64)
        return {
            "tree": None,
            "normals": empty3,
            "kappa_geom": empty1,
            "kappa_var": empty1,
            "r_k": empty1,
            "r_nn": empty1,
            "density": empty1,
        }
    if n == 1:
        kd_one = tree if tree is not None else cKDTree(pts_all)
        return {
            "tree": kd_one,
            "normals": np.array([[0.0, 0.0, 1.0]], dtype=np.float64),
            "kappa_geom": np.zeros((1,), dtype=np.float64),
            "kappa_var": np.zeros((1,), dtype=np.float64),
            "r_k": np.full((1,), 1e-6, dtype=np.float64),
            "r_nn": np.full((1,), 1e-6, dtype=np.float64),
            "density": np.zeros((1,), dtype=np.float64),
        }

    k_eff = min(int(k), max(1, n - 1))
    kd = tree if tree is not None else cKDTree(pts_all)
    dists, idxs = kd.query(pts_all, k=k_eff + 1, workers=workers)
    nbr_idx = idxs[:, 1:]
    r_k = np.maximum(dists[:, -1], 1e-6)
    r_nn = np.maximum(dists[:, 1], 1e-6)

    lam1 = np.empty(n, dtype=np.float64)
    lam3 = np.empty(n, dtype=np.float64)
    lam_sum = np.empty(n, dtype=np.float64)
    normals = np.empty((n, 3), dtype=np.float64)

    for s in range(0, n, batch_size):
        e = min(s + batch_size, n)
        pts = pts_all[nbr_idx[s:e]]
        centered = pts - pts.mean(axis=1, keepdims=True)
        cov = np.einsum("bki,bkj->bij", centered, centered) / float(k_eff)
        evals, evecs = np.linalg.eigh(cov)
        evals = np.maximum(evals, 0.0)
        lam1[s:e] = evals[:, 0]
        lam3[s:e] = evals[:, 2]
        lam_sum[s:e] = np.maximum(evals.sum(axis=1), 1e-12)
        nrm = evecs[:, :, 0]
        nrm_norm = np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
        normals[s:e] = nrm / nrm_norm

    kappa_var = lam1 / lam_sum
    kappa_geom = np.sqrt(lam1) / np.maximum(lam3, 1e-6)
    density = float(k_eff) / (math.pi * (r_k ** 2))
    return {
        "tree": kd,
        "normals": normals,
        "kappa_geom": kappa_geom,
        "kappa_var": kappa_var,
        "r_k": r_k,
        "r_nn": r_nn,
        "density": density,
    }


def compute_curvature_adaptive_init_scales(
    xyz: np.ndarray,
    knn_scales: Optional[np.ndarray] = None,
    cfg: Optional[DensificationConfig] = None,
    geom: Optional[Dict[str, Any]] = None,
) -> Dict[str, np.ndarray]:
    """Compute bounded isotropic 2D surfel scales obeying 0.5 * kappa * r^2 <= e_tol when unclamped."""
    c = cfg if cfg is not None else DensificationConfig()
    g = geom if geom is not None else estimate_local_geometry_knn(xyz, k=c.k_neighbors)
    kg = np.asarray(g["kappa_geom"], dtype=np.float64)
    if knn_scales is not None:
        s_loc = np.asarray(knn_scales, dtype=np.float64).reshape(-1)
    else:
        s_loc = np.maximum(g["r_k"] / math.sqrt(max(float(c.k_neighbors), 1.0)), 1e-6)

    r_curv = np.sqrt((2.0 * float(c.e_tol_m)) / np.maximum(kg, float(c.kappa_min)))
    r_raw = np.minimum(s_loc, r_curv)
    r_init = np.clip(r_raw, float(c.r_min_m), float(c.r_max_m))
    scales_2d = np.stack([r_init, r_init], axis=1)
    e_geom = 0.5 * kg * (r_init ** 2)
    return {
        "r_init": r_init,
        "r_curv": r_curv,
        "scales_2d": scales_2d,
        "e_geom": e_geom,
        "kappa_geom": kg,
        "normals": g["normals"],
    }


def compute_optimal_density_target(
    kappa_geom: np.ndarray,
    total_budget: float,
    weights: Optional[np.ndarray] = None,
    kappa_floor: float = 0.05,
) -> np.ndarray:
    """Compute variational optimal density n*(x) proportional to (W * kappa^2)^(1/3) under sum(n) = B."""
    kg = np.maximum(np.asarray(kappa_geom, dtype=np.float64), float(kappa_floor))
    if kg.size == 0:
        return np.zeros((0,), dtype=np.float64)
    w = np.ones_like(kg) if weights is None else np.maximum(np.asarray(weights, dtype=np.float64), 1e-12)
    raw = np.power(w * (kg ** 2), 1.0 / 3.0)
    raw_sum = float(np.sum(raw))
    if raw_sum <= 0.0:
        return np.full_like(kg, float(total_budget) / float(kg.size))
    return raw * (float(total_budget) / raw_sum)


def weighted_geom_error_bound(
    kappa_geom: np.ndarray, density: np.ndarray, weights: Optional[np.ndarray] = None
) -> float:
    """Compute weighted squared tangent-plane error bound sum W_i * kappa_i^2 / n_i^2."""
    kg = np.asarray(kappa_geom, dtype=np.float64)
    dens = np.maximum(np.asarray(density, dtype=np.float64), 1e-12)
    w = np.ones_like(kg) if weights is None else np.maximum(np.asarray(weights, dtype=np.float64), 0.0)
    return float(np.sum(w * (kg ** 2) / (dens ** 2)))


def select_gated_clone_split_masks(
    grads: np.ndarray,
    scales: np.ndarray,
    kappa_geom: np.ndarray,
    static_cred: np.ndarray,
    visible_views: np.ndarray,
    scene_extent: float,
    percent_dense: float = 0.01,
    cfg: Optional[DensificationConfig] = None,
) -> Dict[str, np.ndarray]:
    """Select static-credibility-, visibility-, anisotropy-, and curvature-gated clone & split masks."""
    c = cfg if cfg is not None else DensificationConfig()
    g_arr = np.asarray(grads, dtype=np.float64).reshape(-1)
    sc = np.asarray(scales, dtype=np.float64)
    kg = np.asarray(kappa_geom, dtype=np.float64).reshape(-1)
    cred = np.asarray(static_cred, dtype=np.float64).reshape(-1)
    vis = np.asarray(visible_views, dtype=np.int64).reshape(-1)

    r_max = np.maximum(sc[:, 0], sc[:, 1])
    r_min = np.maximum(np.minimum(sc[:, 0], sc[:, 1]), 1e-8)
    aniso = r_max / r_min
    e_geom = 0.5 * kg * (r_max ** 2)

    gate_mask = (vis >= int(c.min_fov_views)) & (cred >= float(c.tau_static_densify))
    curv_excess = np.clip((e_geom - float(c.e_tol_m)) / max(float(c.e_tol_m), 1e-6), 0.0, 1.0)
    curv_mult = 1.0 + (float(c.curv_grad_boost) - 1.0) * curv_excess
    eff_grad = g_arr * curv_mult

    scale_cut = float(percent_dense) * float(scene_extent)
    clone_mask = gate_mask & (eff_grad >= float(c.grad_base)) & (r_max <= scale_cut)
    split_trigger = (
        (eff_grad >= float(c.grad_base)) | (e_geom > float(c.e_tol_m)) | (aniso > float(c.aniso_max))
    )
    if float(c.split_require_grad_ratio) > 0.0:
        split_trigger = split_trigger & (eff_grad >= float(c.split_require_grad_ratio) * float(c.grad_base))
    split_mask = gate_mask & split_trigger & (r_max > scale_cut)
    return {
        "clone_mask": clone_mask,
        "split_mask": split_mask,
        "gate_mask": gate_mask,
        "eff_grad": eff_grad,
        "aniso": aniso,
        "e_geom": e_geom,
    }


def filter_extend_spawn_points(
    xyz_new: np.ndarray,
    cam_w2c_list: Sequence[np.ndarray],
    cam_K_list: Sequence[np.ndarray],
    cam_hw_list: Sequence[Tuple[int, int]],
    static_cred_maps: Optional[Sequence[np.ndarray]] = None,
    cfg: Optional[DensificationConfig] = None,
) -> Dict[str, np.ndarray]:
    """Project candidate extend points into training cameras; reject out-of-FoV and split dynamic."""
    c = cfg if cfg is not None else DensificationConfig()
    pts = np.asarray(xyz_new, dtype=np.float64)
    m = int(pts.shape[0])
    view_counts = np.zeros(m, dtype=np.int32)
    cred_sum = np.zeros(m, dtype=np.float64)

    for idx_cam, (w2c, K, (h, w)) in enumerate(zip(cam_w2c_list, cam_K_list, cam_hw_list)):
        T_cw = np.asarray(w2c, dtype=np.float64)
        xc = pts @ T_cw[:3, :3].T + T_cw[:3, 3]
        z = xc[:, 2]
        in_z = (z > float(c.min_spawn_depth_m)) & (z < float(c.max_spawn_depth_m))
        idx_z = np.flatnonzero(in_z)
        if idx_z.size == 0:
            continue
        fx, fy, cx, cy = float(K[0, 0]), float(K[1, 1]), float(K[0, 2]), float(K[1, 2])
        u = fx * (xc[idx_z, 0] / z[idx_z]) + cx
        v = fy * (xc[idx_z, 1] / z[idx_z]) + cy
        in_img = (u >= 0.0) & (u < float(w)) & (v >= 0.0) & (v < float(h))
        hits = idx_z[in_img]
        if hits.size == 0:
            continue
        view_counts[hits] += 1
        if static_cred_maps is not None:
            cmap = np.asarray(static_cred_maps[idx_cam], dtype=np.float64)
            ui = np.clip(np.floor(u[in_img]).astype(np.int64), 0, int(w) - 1)
            vi = np.clip(np.floor(v[in_img]).astype(np.int64), 0, int(h) - 1)
            cred_sum[hits] += cmap[vi, ui]
        else:
            cred_sum[hits] += 1.0

    in_fov = view_counts >= int(c.min_fov_views)
    mean_cred = np.where(view_counts > 0, cred_sum / np.maximum(view_counts, 1), 0.0)
    admit_static = in_fov & (mean_cred >= float(c.tau_static_spawn))
    quarantine_dyn = in_fov & (mean_cred < float(c.tau_static_spawn))
    return {
        "view_counts": view_counts,
        "mean_cred": mean_cred,
        "in_fov_mask": in_fov,
        "admit_static_mask": admit_static,
        "quarantine_mask": quarantine_dyn,
        "reject_out_fov_mask": ~in_fov,
    }


class DelayedFusionBuffer:
    """Thread-safe voxel-keyed quarantine buffer delaying uncertain points until confirmed static."""

    def __init__(self, cfg: Optional[DensificationConfig] = None) -> None:
        c = cfg if cfg is not None else DensificationConfig()
        self.cfg = c
        self._lock = threading.RLock()
        self._entries: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
        self.total_queued: int = 0
        self.total_promoted: int = 0
        self.total_expired: int = 0

    def reset(self) -> None:
        with self._lock:
            self._entries.clear()
            self.total_queued = 0
            self.total_promoted = 0
            self.total_expired = 0

    def size(self) -> int:
        with self._lock:
            return len(self._entries)

    def _voxel_key(self, pt: np.ndarray) -> Tuple[int, int, int]:
        inv_v = 1.0 / max(float(self.cfg.quarantine_voxel_m), 1e-4)
        return (int(math.floor(pt[0] * inv_v)), int(math.floor(pt[1] * inv_v)), int(math.floor(pt[2] * inv_v)))

    def step(
        self,
        xyz_candidates: np.ndarray,
        cred_candidates: np.ndarray,
        frame_step: int,
    ) -> Dict[str, Any]:
        """Update quarantine buffer with candidate observations; return promoted points & counts."""
        pts = np.asarray(xyz_candidates, dtype=np.float64)
        creds = np.asarray(cred_candidates, dtype=np.float64).reshape(-1)
        promoted_pts: List[np.ndarray] = []
        expired_now = 0

        with self._lock:
            seen_in_step: set[Tuple[int, int, int]] = set()
            for pt, cr in zip(pts, creds):
                key = self._voxel_key(pt)
                is_static_obs = float(cr) >= float(self.cfg.tau_static_spawn)
                already_seen = key in seen_in_step
                seen_in_step.add(key)
                rec = self._entries.get(key)
                if rec is None:
                    self._entries[key] = {
                        "xyz": pt.copy(),
                        "hits": 1 if is_static_obs else 0,
                        "last_step": int(frame_step),
                    }
                    self.total_queued += 1
                else:
                    if is_static_obs:
                        if not already_seen:
                            rec["hits"] += 1
                        rec["xyz"] = 0.5 * rec["xyz"] + 0.5 * pt
                    rec["last_step"] = int(frame_step)

                rec_now = self._entries.get(key)
                if rec_now is not None and rec_now["hits"] >= int(self.cfg.quarantine_confirm_hits):
                    promoted_pts.append(rec_now["xyz"])
                    del self._entries[key]
                    self.total_promoted += 1

            stale_keys = [
                k for k, v in self._entries.items() if (int(frame_step) - v["last_step"]) >= int(self.cfg.quarantine_max_age)
            ]
            for k in stale_keys:
                del self._entries[k]
                expired_now += 1
                self.total_expired += 1
            buf_size = len(self._entries)

        promoted_arr = np.vstack(promoted_pts) if promoted_pts else np.zeros((0, 3), dtype=np.float64)
        return {
            "promoted_xyz": promoted_arr,
            "promoted_count": int(promoted_arr.shape[0]),
            "expired_count": expired_now,
            "buffer_size": buf_size,
        }


def select_curvature_aware_merge_candidates(
    scales: np.ndarray,
    kappa_geom: np.ndarray,
    normals: np.ndarray,
    group_ids: np.ndarray,
    cfg: Optional[DensificationConfig] = None,
    *,
    align_normal_signs: bool = False,
) -> Dict[str, Any]:
    """Allow relaxed merge scale on verified flat normal-consistent groups while guarding curved edges."""
    c = cfg if cfg is not None else DensificationConfig()
    sc = np.asarray(scales, dtype=np.float64)
    r_max = np.maximum(sc[:, 0], sc[:, 1])
    kg = np.asarray(kappa_geom, dtype=np.float64)
    nrms = np.asarray(normals, dtype=np.float64)
    gids = np.asarray(group_ids, dtype=np.int64).reshape(-1)

    flat_limit = float(c.base_merge_scale_m) * float(c.flat_merge_scale_mult)
    accepted_groups: List[int] = []
    rejected_curved = 0
    rejected_size = 0
    accepted_flat_relaxed = 0

    for gid in np.unique(gids):
        mask = gids == gid
        if int(np.count_nonzero(mask)) < 2:
            continue
        grp_nrm = nrms[mask]
        if align_normal_signs:
            dots = grp_nrm @ grp_nrm[0]
            grp_nrm = np.where(dots[:, None] < 0.0, -grp_nrm, grp_nrm)
        mean_nrm = np.mean(grp_nrm, axis=0)
        norm_len = float(np.linalg.norm(mean_nrm))
        if norm_len < 1e-8:
            rejected_curved += 1
            continue
        mean_nrm /= norm_len
        min_cos = float(np.min(grp_nrm @ mean_nrm))
        group_kappa_max = float(np.max(kg[mask]))
        group_r_max = float(np.max(r_max[mask]))
        is_flat = (group_kappa_max <= float(c.kappa_flat_max)) and (min_cos >= float(c.normal_cos_min))
        if is_flat:
            if group_r_max <= flat_limit:
                accepted_groups.append(int(gid))
                if group_r_max > float(c.base_merge_scale_m):
                    accepted_flat_relaxed += 1
            else:
                rejected_size += 1
        else:
            if group_r_max <= float(c.base_merge_scale_m):
                accepted_groups.append(int(gid))
            else:
                rejected_curved += 1

    return {
        "accepted_groups": accepted_groups,
        "accepted_flat_relaxed": accepted_flat_relaxed,
        "rejected_curved": rejected_curved,
        "rejected_size": rejected_size,
    }


class OcclusionReleaseTracker:
    """Thread-safe E1 hook flagging confirmed static recovery pixels or IDs after occlusion clears."""

    def __init__(self, static_release_thresh: float = 0.70, undermodeled_thresh: float = 0.05) -> None:
        self.static_release_thresh = float(static_release_thresh)
        self.undermodeled_thresh = float(undermodeled_thresh)
        self._lock = threading.RLock()
        self._was_occluded: Optional[np.ndarray] = None
        self._occluded_ids: set[int] = set()

    def reset(self) -> None:
        with self._lock:
            self._was_occluded = None
            self._occluded_ids.clear()

    def update(
        self,
        is_dynamic_now: np.ndarray,
        q_static_now: np.ndarray,
        photo_residual: np.ndarray,
        observed_mask: np.ndarray,
        *,
        remap_xy: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]] = None,
    ) -> Dict[str, Any]:
        """Update pixel-grid occlusion state; optional remap_xy=(map_x, map_y, in_view) warps prev->curr."""
        dyn_now = np.asarray(is_dynamic_now, dtype=bool)
        q_arr = np.asarray(q_static_now, dtype=np.float64)
        res = np.asarray(photo_residual, dtype=np.float64)
        obs = np.asarray(observed_mask, dtype=bool)

        with self._lock:
            if self._was_occluded is None or (remap_xy is None and self._was_occluded.shape != dyn_now.shape):
                self._was_occluded = dyn_now.copy()
                empty = np.zeros_like(dyn_now, dtype=bool)
                return {
                    "release_mask": empty,
                    "recovery_priority_mask": empty,
                    "occluded_count": int(np.count_nonzero(dyn_now)),
                }

            if remap_xy is not None:
                map_x, map_y, in_view = remap_xy
                h_prev, w_prev = self._was_occluded.shape
                ix = np.clip(np.rint(np.asarray(map_x, dtype=np.float64)).astype(np.int64), 0, w_prev - 1)
                iy = np.clip(np.rint(np.asarray(map_y, dtype=np.float64)).astype(np.int64), 0, h_prev - 1)
                was_occ = np.asarray(in_view, dtype=bool) & self._was_occluded[iy, ix]
            else:
                was_occ = self._was_occluded

            release_mask = was_occ & (~dyn_now) & obs & (q_arr >= self.static_release_thresh)
            recovery_priority_mask = release_mask & (res >= self.undermodeled_thresh)
            self._was_occluded = (was_occ | dyn_now) & (~release_mask)
            occluded_count = int(np.count_nonzero(self._was_occluded))

        return {
            "release_mask": release_mask,
            "recovery_priority_mask": recovery_priority_mask,
            "occluded_count": occluded_count,
        }

    def update_by_ids(
        self,
        ids: np.ndarray,
        is_dynamic_now: np.ndarray,
        q_static_now: np.ndarray,
        photo_residual: np.ndarray,
        observed_mask: np.ndarray,
    ) -> Dict[str, Any]:
        """Track occlusion-release events keyed by persistent surfel or spatial voxel IDs."""
        ids_arr = np.asarray(ids, dtype=np.int64).reshape(-1)
        dyn_now = np.asarray(is_dynamic_now, dtype=bool).reshape(-1)
        q_arr = np.asarray(q_static_now, dtype=np.float64).reshape(-1)
        res = np.asarray(photo_residual, dtype=np.float64).reshape(-1)
        obs = np.asarray(observed_mask, dtype=bool).reshape(-1)

        with self._lock:
            was_occ = np.array([int(uid) in self._occluded_ids for uid in ids_arr], dtype=bool)
            release_mask = was_occ & (~dyn_now) & obs & (q_arr >= self.static_release_thresh)
            recovery_priority_mask = release_mask & (res >= self.undermodeled_thresh)
            for uid, dyn, rel in zip(ids_arr, dyn_now, release_mask):
                key = int(uid)
                if rel:
                    self._occluded_ids.discard(key)
                elif dyn:
                    self._occluded_ids.add(key)
            occluded_count = len(self._occluded_ids)

        return {
            "release_mask": release_mask,
            "recovery_priority_mask": recovery_priority_mask,
            "released_ids": ids_arr[release_mask],
            "occluded_count": occluded_count,
        }
