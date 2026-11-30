"""Online SLAM adapter for Module G adaptive 2DGS densification (`DENS-G2`, Goal G16).

Pure CPU Python + NumPy adapter (zero torch / CUDA / ROS hard dependencies)
wrapping hardened `utils/dens_adaptive.py` for future gated wiring into:
  - `scene/gaussian_model.py`: `extend_xyz`, `densify_and_prune`, `_merge_close_points_impl`
  - `scene/__init__.py`: `PointCloudProvider` extend candidate filtering
  - `train_slam.py`: densify/merge dispatch behind `[DENS-G2, experimental]` default-OFF flags

Key contracts:
  1. Exact passthrough when `mode == 'off'` (zero curvature/credibility/merge mutation).
  2. Quaternion-oriented 2DGS surfel normal extraction (local +Z axis, matching
     `GaussianModel._rotation_to_normals` / `utils/general_utils.py:build_rotation`).
  3. Optional Module D (`utils/cred_slam_adapter.py`) `q_hat` credibility interface with
     seamless uniform `1.0` fallback for isolated Module G ablation (`ABL-DBG`).
  4. Deterministic fixed-N / `max_gaussians` budget cap enforcement.
  5. Persistent monotonic surfel ID tracking + deterministic spatial voxel ID fallback
     for camera-motion-invariant `OcclusionReleaseTracker` recovery.
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from scipy.spatial import cKDTree

from utils.dens_adaptive import (
    DelayedFusionBuffer,
    DensificationConfig,
    OcclusionReleaseTracker,
    compute_curvature_adaptive_init_scales,
    estimate_local_geometry_knn,
    filter_extend_spawn_points,
    select_curvature_aware_merge_candidates,
    select_gated_clone_split_masks,
)

VALID_DENS_G2_MODES = ("off", "curv_init", "gated_densify", "full")
VALID_CRED_SOURCES = ("auto", "uniform", "module_d")


@dataclass(frozen=True)
class DensSlamConfig:
    """Configuration for the DENS-G2 online SLAM adapter."""

    mode: str = "off"
    credibility_source: str = "auto"
    max_gaussians: int = 0
    recovery_priority_bonus: float = 1.0
    voxel_id_size_m: float = 0.05
    occlusion_release_thresh: float = 0.70
    occlusion_undermodeled_thresh: float = 0.05
    dens_cfg: DensificationConfig = field(default_factory=DensificationConfig)

    def __post_init__(self) -> None:
        if self.mode not in VALID_DENS_G2_MODES:
            raise ValueError(f"Unsupported dens_g2 mode {self.mode!r}; expected one of {VALID_DENS_G2_MODES}")
        if self.credibility_source not in VALID_CRED_SOURCES:
            raise ValueError(
                f"Unsupported credibility_source {self.credibility_source!r}; expected one of {VALID_CRED_SOURCES}"
            )
        if int(self.max_gaussians) < 0:
            raise ValueError(f"max_gaussians must be >= 0, got {self.max_gaussians}")
        if float(self.dens_cfg.r_max_m) <= 0.0 or float(self.dens_cfg.r_max_m) < float(self.dens_cfg.r_min_m):
            raise ValueError(
                f"dens_cfg.r_max_m ({self.dens_cfg.r_max_m}) must be > 0 and >= r_min_m ({self.dens_cfg.r_min_m})"
            )
        if float(self.dens_cfg.split_require_grad_ratio) < 0.0:
            raise ValueError(
                f"dens_cfg.split_require_grad_ratio must be >= 0, got {self.dens_cfg.split_require_grad_ratio}"
            )

    @classmethod
    def from_args(cls, args: Any) -> "DensSlamConfig":
        """Build `DensSlamConfig` from SLAM CLI namespace, preserving exact OFF/DENS-G2 defaults."""
        if args is None:
            return cls(mode="off")
        dcfg = DensificationConfig(
            e_tol_m=float(getattr(args, "dens_g2_e_tol_m", 0.02)),
            r_max_m=float(getattr(args, "dens_g2_r_max_m", 0.20)),
            tau_static_densify=float(getattr(args, "dens_g2_tau_static_densify", 0.65)),
            quarantine_confirm_hits=int(getattr(args, "dens_g2_quarantine_hits", 2)),
            split_require_grad_ratio=float(getattr(args, "dens_g2_split_grad_ratio", 0.0)),
        )
        return cls(
            mode=str(getattr(args, "dens_g2_mode", "off") or "off"),
            credibility_source=str(getattr(args, "dens_g2_credibility_source", "auto") or "auto"),
            max_gaussians=int(getattr(args, "dens_g2_max_gaussians", 0) or 0),
            dens_cfg=dcfg,
        )


def to_numpy_cpu(value: Any, dtype: Any = np.float64) -> np.ndarray:
    """Convert NumPy array, Python sequence, or duck-typed CPU/GPU tensor without importing torch."""
    if value is None:
        return np.zeros((0,), dtype=dtype)
    obj = value
    if hasattr(obj, "detach"):
        obj = obj.detach()
    if hasattr(obj, "cpu"):
        obj = obj.cpu()
    if hasattr(obj, "numpy"):
        obj = obj.numpy()
    return np.asarray(obj, dtype=dtype)


def quaternions_to_oriented_normals(quats_wxyz: Any) -> np.ndarray:
    """Extract oriented 2DGS surfel normals (local +Z axis) from `[w, x, y, z]` quaternions.

    Matches `utils/general_utils.py:build_rotation(r)[:, :, 2]` and
    `scene/gaussian_model.py:GaussianModel._rotation_to_normals`:
      nx = 2 * (x*z + w*y)
      ny = 2 * (y*z - w*x)
      nz = 1 - 2 * (x*x + y*y)
    """
    q = to_numpy_cpu(quats_wxyz, dtype=np.float64)
    if q.size == 0:
        return np.zeros((0, 3), dtype=np.float64)
    if q.ndim != 2 or q.shape[1] != 4:
        raise ValueError(f"Expected quaternion array of shape (N, 4), got {q.shape}")

    norms = np.linalg.norm(q, axis=1, keepdims=True)
    degenerate = norms[:, 0] < 1e-12
    safe_norms = np.where(norms < 1e-12, 1.0, norms)
    qn = q / safe_norms

    w = qn[:, 0]
    x = qn[:, 1]
    y = qn[:, 2]
    z = qn[:, 3]

    nx = 2.0 * (x * z + w * y)
    ny = 2.0 * (y * z - w * x)
    nz = 1.0 - 2.0 * (x * x + y * y)
    out = np.stack([nx, ny, nz], axis=1)
    if np.any(degenerate):
        out[degenerate] = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    out_norms = np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
    return out / out_norms


def extract_static_credibility(
    cred_input: Any,
    expected_len: Optional[int] = None,
    *,
    credibility_source: str = "auto",
    default_value: float = 1.0,
) -> np.ndarray:
    """Normalize optional Module D (`q_hat`) input into a clipped `[0, 1]` float64 array.

    Accepts `None`, a Module D output dict/object exposing `q_hat` or `static_cred`,
    or a raw ndarray/duck-typed tensor. Forces uniform `1.0` when `credibility_source == 'uniform'`
    for isolated Module G (`ABL-DBG`) ablations, and fails fast with `ValueError` when
    `credibility_source == 'module_d'` receives missing/`None` credibility.
    """
    if credibility_source not in VALID_CRED_SOURCES:
        raise ValueError(
            f"Unsupported credibility_source {credibility_source!r}; expected one of {VALID_CRED_SOURCES}"
        )
    if credibility_source == "uniform":
        if expected_len is None:
            return np.zeros((0,), dtype=np.float64)
        return np.full((int(expected_len),), float(default_value), dtype=np.float64)
    if cred_input is None:
        if credibility_source == "module_d":
            raise ValueError("credibility_source='module_d' requires non-None Module D q_hat/static_cred input")
        if expected_len is None:
            return np.zeros((0,), dtype=np.float64)
        return np.full((int(expected_len),), float(default_value), dtype=np.float64)

    raw = cred_input
    if isinstance(raw, dict):
        if "q_hat" in raw and raw["q_hat"] is not None:
            raw = raw["q_hat"]
        elif "static_cred" in raw and raw["static_cred"] is not None:
            raw = raw["static_cred"]
        else:
            if credibility_source == "module_d":
                raise ValueError("credibility_source='module_d' dict payload lacks non-None 'q_hat'/'static_cred'")
            return extract_static_credibility(
                None, expected_len=expected_len, credibility_source="uniform", default_value=default_value
            )
    elif hasattr(raw, "q_hat") and getattr(raw, "q_hat") is not None:
        raw = getattr(raw, "q_hat")
    elif hasattr(raw, "static_cred") and getattr(raw, "static_cred") is not None:
        raw = getattr(raw, "static_cred")

    arr = np.clip(to_numpy_cpu(raw, dtype=np.float64), 0.0, 1.0)
    if expected_len is not None:
        arr = arr.reshape(-1)
        if arr.shape[0] != int(expected_len):
            raise ValueError(f"Expected credibility length {expected_len}, got {arr.shape[0]}")
    return arr


def resolve_credibility_maps(
    static_cred_maps: Optional[Sequence[Any]],
    cam_hw_list: Sequence[Tuple[int, int]],
    *,
    credibility_source: str = "auto",
) -> Optional[List[np.ndarray]]:
    """Resolve optional per-camera Module D credibility maps (`None` -> uniform 1.0 in auto/uniform)."""
    if credibility_source not in VALID_CRED_SOURCES:
        raise ValueError(
            f"Unsupported credibility_source {credibility_source!r}; expected one of {VALID_CRED_SOURCES}"
        )
    if credibility_source == "uniform":
        return None
    if static_cred_maps is None:
        if credibility_source == "module_d":
            raise ValueError("credibility_source='module_d' requires non-None static_cred_maps")
        return None
    if len(static_cred_maps) != len(cam_hw_list):
        raise ValueError(
            f"static_cred_maps length ({len(static_cred_maps)}) != cam_hw_list length ({len(cam_hw_list)})"
        )
    resolved: List[np.ndarray] = []
    for item, (h, w) in zip(static_cred_maps, cam_hw_list):
        if item is None:
            if credibility_source == "module_d":
                raise ValueError("credibility_source='module_d' received None entry in static_cred_maps")
            resolved.append(np.ones((int(h), int(w)), dtype=np.float32))
            continue
        raw = item
        if isinstance(raw, dict):
            raw = raw.get("q_hat", raw.get("static_cred"))
        elif hasattr(raw, "q_hat") and getattr(raw, "q_hat") is not None:
            raw = getattr(raw, "q_hat")
        elif hasattr(raw, "static_cred") and getattr(raw, "static_cred") is not None:
            raw = getattr(raw, "static_cred")
        if raw is None:
            if credibility_source == "module_d":
                raise ValueError("credibility_source='module_d' map entry lacks non-None 'q_hat'/'static_cred'")
            resolved.append(np.ones((int(h), int(w)), dtype=np.float32))
            continue
        if isinstance(raw, np.ndarray) and np.issubdtype(raw.dtype, np.floating):
            arr = raw
        else:
            arr = to_numpy_cpu(raw, dtype=np.float32)
        if arr.shape != (int(h), int(w)):
            raise ValueError(f"Expected credibility map shape {(int(h), int(w))}, got {arr.shape}")
        resolved.append(arr)
    return resolved


def _estimate_local_geometry_fast(
    xyz: np.ndarray,
    k: int = 16,
    batch_size: int = 50000,
) -> Dict[str, Any]:
    """Batched-matmul equivalent of `estimate_local_geometry_knn` avoiding small-N thread/einsum overhead."""
    pts_all = np.asarray(xyz, dtype=np.float64)
    n = int(pts_all.shape[0])
    if n <= 1:
        return estimate_local_geometry_knn(pts_all, k=k, batch_size=batch_size, workers=1)

    k_eff = min(int(k), max(1, n - 1))
    kd = cKDTree(pts_all)
    workers = 1 if n <= 4096 else 4
    dists, idxs = kd.query(pts_all, k=k_eff + 1, workers=workers)
    nbr_idx = idxs[:, 1:]
    r_k = np.maximum(dists[:, -1], 1e-6)
    r_nn = np.maximum(dists[:, 1], 1e-6)

    lam1 = np.empty(n, dtype=np.float64)
    lam3 = np.empty(n, dtype=np.float64)
    lam_sum = np.empty(n, dtype=np.float64)
    normals = np.empty((n, 3), dtype=np.float64)

    inv_k = 1.0 / float(k_eff)
    for s in range(0, n, batch_size):
        e = min(s + batch_size, n)
        pts = pts_all[nbr_idx[s:e]]
        centered = pts - pts.mean(axis=1, keepdims=True)
        cov = np.matmul(centered.swapaxes(1, 2), centered) * inv_k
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


def _select_oriented_merge_vectorized(
    scales: np.ndarray,
    kappa_geom: np.ndarray,
    normals: np.ndarray,
    group_ids: np.ndarray,
    cfg: DensificationConfig,
) -> Dict[str, Any]:
    """O(N log N) sorted-reduceat equivalent of `select_curvature_aware_merge_candidates(..., align_normal_signs=False)`."""
    n = int(group_ids.shape[0])
    if n == 0:
        return {
            "accepted_groups": [],
            "accepted_flat_relaxed": 0,
            "rejected_curved": 0,
            "rejected_size": 0,
        }
    order = np.argsort(group_ids, kind="mergesort")
    g_sorted = group_ids[order]
    nrm_s = normals[order]
    kg_s = kappa_geom[order]
    r_max_s = np.maximum(scales[order, 0], scales[order, 1])

    boundaries = np.empty(n, dtype=bool)
    boundaries[0] = True
    boundaries[1:] = g_sorted[1:] != g_sorted[:-1]
    starts = np.flatnonzero(boundaries)
    unique_gids = g_sorted[starts]
    counts = np.diff(np.append(starts, n))
    g = int(unique_gids.shape[0])

    sum_nrm = np.add.reduceat(nrm_s, starts, axis=0)
    mean_nrm = sum_nrm / np.maximum(counts[:, None], 1)
    norm_len = np.linalg.norm(mean_nrm, axis=1)
    valid_norm = norm_len >= 1e-8
    unit_mean = np.zeros_like(mean_nrm)
    unit_mean[valid_norm] = mean_nrm[valid_norm] / norm_len[valid_norm, None]

    inv_s = np.repeat(np.arange(g, dtype=np.int64), counts)
    dots = np.sum(nrm_s * unit_mean[inv_s], axis=1)
    min_cos = np.minimum.reduceat(dots, starts)
    group_kappa_max = np.maximum.reduceat(kg_s, starts)
    group_r_max = np.maximum.reduceat(r_max_s, starts)

    multi = counts >= 2
    base_lim = float(cfg.base_merge_scale_m)
    flat_lim = base_lim * float(cfg.flat_merge_scale_mult)

    zero_mean_rej = multi & (~valid_norm)
    cand = multi & valid_norm
    is_flat = cand & (group_kappa_max <= float(cfg.kappa_flat_max)) & (min_cos >= float(cfg.normal_cos_min))
    not_flat = cand & (~is_flat)

    acc_flat = is_flat & (group_r_max <= flat_lim)
    acc_flat_relaxed = acc_flat & (group_r_max > base_lim)
    rej_size = is_flat & (group_r_max > flat_lim)
    acc_curved_small = not_flat & (group_r_max <= base_lim)
    rej_curved = zero_mean_rej | (not_flat & (group_r_max > base_lim))

    accepted_mask = acc_flat | acc_curved_small
    return {
        "accepted_groups": [int(x) for x in unique_gids[accepted_mask].tolist()],
        "accepted_flat_relaxed": int(np.count_nonzero(acc_flat_relaxed)),
        "rejected_curved": int(np.count_nonzero(rej_curved)),
        "rejected_size": int(np.count_nonzero(rej_size)),
    }


def spatial_voxel_ids(xyz: Any, voxel_size_m: float = 0.05) -> np.ndarray:
    """Compute deterministic signed 64-bit spatial voxel IDs for stateless ID tracking."""
    pts = to_numpy_cpu(xyz, dtype=np.float64)
    if pts.size == 0:
        return np.zeros((0,), dtype=np.int64)
    inv_v = 1.0 / max(float(voxel_size_m), 1e-4)
    coords = np.floor(pts * inv_v).astype(np.int64)
    # Biased 21-bit packing per axis covers +/- 1,048,576 voxels (~+/-52 km at 5 cm) collision-free.
    bias = np.int64(1 << 20)
    mask21 = np.int64((1 << 21) - 1)
    vx = (coords[:, 0] + bias) & mask21
    vy = (coords[:, 1] + bias) & mask21
    vz = (coords[:, 2] + bias) & mask21
    return (vx << np.int64(42)) | (vy << np.int64(21)) | vz


class PersistentIdTracker:
    """Thread-safe monotonic persistent surfel ID table aligned with `GaussianModel` rows."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ids = np.zeros((0,), dtype=np.int64)
        self._next_id: int = 1

    def reset(self, n_initial: int = 0) -> np.ndarray:
        with self._lock:
            n = int(n_initial)
            self._ids = np.arange(1, n + 1, dtype=np.int64)
            self._next_id = n + 1
            return self._ids.copy()

    def current_ids(self) -> np.ndarray:
        with self._lock:
            return self._ids.copy()

    def size(self) -> int:
        with self._lock:
            return int(self._ids.shape[0])

    def _alloc(self, count: int) -> np.ndarray:
        c = int(count)
        if c <= 0:
            return np.zeros((0,), dtype=np.int64)
        start = self._next_id
        self._next_id = start + c
        return np.arange(start, start + c, dtype=np.int64)

    def on_extend(self, n_new: int) -> np.ndarray:
        with self._lock:
            added = self._alloc(n_new)
            self._ids = np.concatenate([self._ids, added], axis=0)
            return added

    def on_clone(self, clone_mask: Any) -> np.ndarray:
        mask = to_numpy_cpu(clone_mask, dtype=bool).reshape(-1)
        with self._lock:
            if mask.shape[0] != self._ids.shape[0]:
                raise ValueError(f"clone_mask len {mask.shape[0]} != tracked len {self._ids.shape[0]}")
            added = self._alloc(int(np.count_nonzero(mask)))
            self._ids = np.concatenate([self._ids, added], axis=0)
            return added

    def on_split(self, split_mask: Any, split_n: int = 2) -> np.ndarray:
        mask = to_numpy_cpu(split_mask, dtype=bool).reshape(-1)
        with self._lock:
            if mask.shape[0] != self._ids.shape[0]:
                raise ValueError(f"split_mask len {mask.shape[0]} != tracked len {self._ids.shape[0]}")
            n_parents = int(np.count_nonzero(mask))
            children = self._alloc(n_parents * int(split_n))
            kept = self._ids[~mask]
            self._ids = np.concatenate([kept, children], axis=0)
            return children

    def on_prune(self, prune_mask: Any) -> int:
        mask = to_numpy_cpu(prune_mask, dtype=bool).reshape(-1)
        with self._lock:
            if mask.shape[0] != self._ids.shape[0]:
                raise ValueError(f"prune_mask len {mask.shape[0]} != tracked len {self._ids.shape[0]}")
            removed = int(np.count_nonzero(mask))
            self._ids = self._ids[~mask]
            return removed

    def on_merge(self, remove_mask: Any, n_appended: int) -> np.ndarray:
        mask = to_numpy_cpu(remove_mask, dtype=bool).reshape(-1)
        with self._lock:
            if mask.shape[0] != self._ids.shape[0]:
                raise ValueError(f"remove_mask len {mask.shape[0]} != tracked len {self._ids.shape[0]}")
            added = self._alloc(int(n_appended))
            self._ids = np.concatenate([self._ids[~mask], added], axis=0)
            return added


def enforce_densify_budget_cap(
    clone_mask: np.ndarray,
    split_mask: np.ndarray,
    priority_scores: np.ndarray,
    current_n: int,
    max_gaussians: int,
    *,
    split_n: int = 2,
) -> Dict[str, Any]:
    """Enforce `current_n + n_clone + (split_n - 1) * n_split <= max_gaussians` deterministically."""
    c_mask = np.asarray(clone_mask, dtype=bool).copy()
    s_mask = np.asarray(split_mask, dtype=bool).copy()
    scores = np.asarray(priority_scores, dtype=np.float64).reshape(-1)
    n_now = int(current_n)
    cap = int(max_gaussians)
    split_cost = max(1, int(split_n) - 1)

    n_clone_raw = int(np.count_nonzero(c_mask))
    n_split_raw = int(np.count_nonzero(s_mask))
    net_raw = n_clone_raw + split_cost * n_split_raw

    if cap <= 0 or (n_now + net_raw) <= cap:
        return {
            "clone_mask": c_mask,
            "split_mask": s_mask,
            "budget_capped": False,
            "budget_headroom": max(0, cap - n_now) if cap > 0 else -1,
            "net_added": net_raw,
        }

    headroom = max(0, cap - n_now)
    new_clone = np.zeros_like(c_mask, dtype=bool)
    new_split = np.zeros_like(s_mask, dtype=bool)
    if headroom == 0:
        return {
            "clone_mask": new_clone,
            "split_mask": new_split,
            "budget_capped": True,
            "budget_headroom": 0,
            "net_added": 0,
        }

    cand_idx = np.flatnonzero(c_mask | s_mask)
    cand_scores = scores[cand_idx]
    if split_cost == 1 and cand_idx.size > 4096 and headroom < cand_idx.size:
        # O(M) selection with exact deterministic lower-index tie-breaking at the score threshold.
        part = np.argpartition(-cand_scores, headroom - 1)
        thresh = float(cand_scores[part[headroom - 1]])
        strict_local = np.flatnonzero(cand_scores > thresh)
        chosen_parts: List[np.ndarray] = [cand_idx[strict_local]]
        rem = headroom - int(strict_local.size)
        if rem > 0:
            tie_local = np.flatnonzero(cand_scores == thresh)
            tie_idx = cand_idx[tie_local]
            chosen_parts.append(np.sort(tie_idx)[:rem])
        chosen = np.concatenate(chosen_parts, axis=0) if len(chosen_parts) > 1 else chosen_parts[0]
        chosen_is_split = s_mask[chosen]
        new_split[chosen[chosen_is_split]] = True
        new_clone[chosen[~chosen_is_split]] = True
        used = int(chosen.size)
    else:
        # Stable descending sort by score, tie-breaking deterministically on lower index.
        order = np.lexsort((cand_idx, -cand_scores))
        used = 0
        for idx in cand_idx[order]:
            cost = split_cost if s_mask[idx] else 1
            if used + cost <= headroom:
                if s_mask[idx]:
                    new_split[idx] = True
                else:
                    new_clone[idx] = True
                used += cost
                if used >= headroom:
                    break

    return {
        "clone_mask": new_clone,
        "split_mask": new_split,
        "budget_capped": True,
        "budget_headroom": headroom,
        "net_added": used,
    }


class DensificationSlamAdapter:
    """Thread-safe CPU adapter bridging `utils/dens_adaptive.py` to online 2DGS SLAM hooks."""

    def __init__(self, cfg: Optional[DensSlamConfig] = None) -> None:
        self.cfg = cfg if cfg is not None else DensSlamConfig()
        self._lock = threading.RLock()
        self.quarantine_buffer = DelayedFusionBuffer(self.cfg.dens_cfg)
        self.occlusion_tracker = OcclusionReleaseTracker(
            static_release_thresh=self.cfg.occlusion_release_thresh,
            undermodeled_thresh=self.cfg.occlusion_undermodeled_thresh,
        )
        self.id_tracker = PersistentIdTracker()
        self._active_recovery_ids: set[int] = set()

    @property
    def enabled(self) -> bool:
        return self.cfg.mode != "off"

    def reset(self, n_initial: int = 0) -> None:
        with self._lock:
            self.quarantine_buffer.reset()
            self.occlusion_tracker.reset()
            self.id_tracker.reset(n_initial)
            self._active_recovery_ids.clear()

    def adapt_extend_init_scales(
        self,
        xyz: Any,
        knn_scales: Any = None,
        geom: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Curvature-adaptive initial scale adapter for `GaussianModel.extend_xyz`."""
        pts = to_numpy_cpu(xyz, dtype=np.float64)
        n = int(pts.shape[0])
        if self.cfg.mode in ("off", "gated_densify"):
            if knn_scales is None:
                return {"passthrough": True, "r_init": None, "scales_2d": None, "log_scales_2d": None}
            s_arr = to_numpy_cpu(knn_scales, dtype=np.float64).reshape(-1)
            scales_2d = np.stack([s_arr, s_arr], axis=1)
            return {
                "passthrough": True,
                "r_init": s_arr.copy(),
                "scales_2d": scales_2d,
                "log_scales_2d": np.log(np.maximum(scales_2d, 1e-8)),
            }

        if n == 0:
            empty1 = np.zeros((0,), dtype=np.float64)
            empty2 = np.zeros((0, 2), dtype=np.float64)
            return {
                "passthrough": False,
                "r_init": empty1,
                "scales_2d": empty2,
                "log_scales_2d": empty2,
                "e_geom": empty1,
                "kappa_geom": empty1,
                "normals": np.zeros((0, 3), dtype=np.float64),
            }

        s_loc = None if knn_scales is None else to_numpy_cpu(knn_scales, dtype=np.float64).reshape(-1)
        g_use = geom if geom is not None else _estimate_local_geometry_fast(pts, k=self.cfg.dens_cfg.k_neighbors)
        out = compute_curvature_adaptive_init_scales(pts, knn_scales=s_loc, cfg=self.cfg.dens_cfg, geom=g_use)
        out["log_scales_2d"] = np.log(np.maximum(out["scales_2d"], 1e-8))
        out["passthrough"] = False
        return out

    def filter_extend_candidates(
        self,
        xyz_new: Any,
        cam_w2c_list: Sequence[Any],
        cam_K_list: Sequence[Any],
        cam_hw_list: Sequence[Tuple[int, int]],
        static_cred_maps: Optional[Sequence[Any]] = None,
        *,
        frame_step: int = 0,
        use_quarantine: bool = True,
        current_n: Optional[int] = None,
        max_gaussians: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Frustum + credibility extend filter with delayed-fusion quarantine and budget headroom."""
        pts = to_numpy_cpu(xyz_new, dtype=np.float64)
        m = int(pts.shape[0])
        if self.cfg.mode in ("off", "curv_init"):
            all_true = np.ones(m, dtype=bool)
            all_false = np.zeros(m, dtype=bool)
            return {
                "passthrough": True,
                "admit_static_mask": all_true,
                "quarantine_mask": all_false,
                "reject_out_fov_mask": all_false,
                "admit_xyz": pts.copy(),
                "promoted_xyz": np.zeros((0, 3), dtype=np.float64),
                "promoted_count": 0,
                "expired_count": 0,
                "buffer_size": self.quarantine_buffer.size(),
                "budget_capped": False,
            }

        w2cs = [to_numpy_cpu(t, dtype=np.float64) for t in cam_w2c_list]
        ks = [to_numpy_cpu(k, dtype=np.float64) for k in cam_K_list]
        cmaps = resolve_credibility_maps(
            static_cred_maps, cam_hw_list, credibility_source=self.cfg.credibility_source
        )
        filt = filter_extend_spawn_points(pts, w2cs, ks, cam_hw_list, cmaps, cfg=self.cfg.dens_cfg)

        promoted_xyz = np.zeros((0, 3), dtype=np.float64)
        promoted_count = 0
        expired_count = 0
        buf_size = self.quarantine_buffer.size()
        if use_quarantine:
            q_mask = filt["quarantine_mask"]
            q_res = self.quarantine_buffer.step(pts[q_mask], filt["mean_cred"][q_mask], frame_step=int(frame_step))
            promoted_xyz = q_res["promoted_xyz"]
            promoted_count = int(q_res["promoted_count"])
            expired_count = int(q_res["expired_count"])
            buf_size = int(q_res["buffer_size"])

        direct_xyz = pts[filt["admit_static_mask"]]
        admit_xyz = np.vstack([direct_xyz, promoted_xyz]) if promoted_count > 0 else direct_xyz
        cap = int(self.cfg.max_gaussians if max_gaussians is None else max_gaussians)
        budget_capped = False
        if cap > 0 and current_n is not None:
            headroom = max(0, cap - int(current_n))
            if admit_xyz.shape[0] > headroom:
                admit_xyz = admit_xyz[:headroom]
                budget_capped = True

        filt.update(
            {
                "passthrough": False,
                "admit_xyz": admit_xyz,
                "promoted_xyz": promoted_xyz,
                "promoted_count": promoted_count,
                "expired_count": expired_count,
                "buffer_size": buf_size,
                "budget_capped": budget_capped,
            }
        )
        return filt

    def adapt_densify_masks(
        self,
        grads: Any,
        scales: Any,
        *,
        kappa_geom: Any = None,
        xyz: Any = None,
        static_cred: Any = None,
        visible_views: Any = None,
        scene_extent: float = 1.0,
        percent_dense: float = 0.01,
        grad_threshold: Optional[float] = None,
        current_n: Optional[int] = None,
        max_gaussians: Optional[int] = None,
        split_n: int = 2,
        surfel_ids: Any = None,
        recovery_ids: Optional[Iterable[int]] = None,
    ) -> Dict[str, Any]:
        """Static-credibility + FoV/visibility + curvature gated clone/split mask adapter."""
        g_arr = to_numpy_cpu(grads, dtype=np.float64).reshape(-1)
        sc = to_numpy_cpu(scales, dtype=np.float64)
        n = int(g_arr.shape[0])
        thr = float(self.cfg.dens_cfg.grad_base if grad_threshold is None else grad_threshold)

        if self.cfg.mode in ("off", "curv_init"):
            r_max = np.maximum(sc[:, 0], sc[:, 1]) if n > 0 else np.zeros((0,), dtype=np.float64)
            scale_cut = float(percent_dense) * float(scene_extent)
            clone_mask = (g_arr >= thr) & (r_max <= scale_cut)
            split_mask = (g_arr >= thr) & (r_max > scale_cut)
            return {
                "passthrough": True,
                "clone_mask": clone_mask,
                "split_mask": split_mask,
                "gate_mask": np.ones(n, dtype=bool),
                "eff_grad": g_arr.copy(),
                "budget_capped": False,
                "budget_headroom": -1,
                "net_added": int(np.count_nonzero(clone_mask))
                + max(1, int(split_n) - 1) * int(np.count_nonzero(split_mask)),
            }

        cred = extract_static_credibility(
            static_cred, expected_len=n, credibility_source=self.cfg.credibility_source, default_value=1.0
        )
        if visible_views is None:
            vis = np.ones(n, dtype=np.int64)
        else:
            vis = to_numpy_cpu(visible_views, dtype=np.int64).reshape(-1)
        if kappa_geom is not None:
            kg = to_numpy_cpu(kappa_geom, dtype=np.float64).reshape(-1)
        elif xyz is not None:
            kg = estimate_local_geometry_knn(to_numpy_cpu(xyz, dtype=np.float64), k=self.cfg.dens_cfg.k_neighbors)[
                "kappa_geom"
            ]
        else:
            kg = np.zeros(n, dtype=np.float64)

        cfg_eff = self.cfg.dens_cfg
        if grad_threshold is not None and abs(thr - float(cfg_eff.grad_base)) > 0.0:
            cfg_eff = DensificationConfig(**{**cfg_eff.__dict__, "grad_base": thr})

        res = select_gated_clone_split_masks(
            g_arr, sc, kg, cred, vis, scene_extent=float(scene_extent), percent_dense=float(percent_dense), cfg=cfg_eff
        )
        priority = (res["eff_grad"] / max(thr, 1e-12)) + (res["e_geom"] / max(float(cfg_eff.e_tol_m), 1e-6))

        rec_set = set(int(x) for x in recovery_ids) if recovery_ids is not None else set(self._active_recovery_ids)
        if rec_set and surfel_ids is not None:
            sids = to_numpy_cpu(surfel_ids, dtype=np.int64).reshape(-1)
            rec_hit = np.isin(sids, np.fromiter(rec_set, dtype=np.int64))
            priority = priority + np.where(rec_hit, float(self.cfg.recovery_priority_bonus), 0.0)

        cap = int(self.cfg.max_gaussians if max_gaussians is None else max_gaussians)
        capped = enforce_densify_budget_cap(
            res["clone_mask"],
            res["split_mask"],
            priority,
            current_n=int(n if current_n is None else current_n),
            max_gaussians=cap,
            split_n=int(split_n),
        )
        res.update(capped)
        res["priority_scores"] = priority
        res["passthrough"] = False
        return res

    def adapt_merge_candidates(
        self,
        scales: Any,
        kappa_geom: Any,
        rotations_wxyz: Any,
        group_ids: Any,
        *,
        normals_override: Any = None,
    ) -> Dict[str, Any]:
        """Oriented-normal curvature-aware merge gating adapter for `_merge_close_points_impl`."""
        gids = to_numpy_cpu(group_ids, dtype=np.int64).reshape(-1)
        unique_gids, counts = np.unique(gids, return_counts=True) if gids.size > 0 else (np.zeros((0,), np.int64), np.zeros((0,), np.int64))
        if self.cfg.mode in ("off", "curv_init"):
            accepted = [int(g) for g, c in zip(unique_gids, counts) if int(c) >= 2]
            accepted_arr = np.asarray(accepted, dtype=np.int64)
            return {
                "passthrough": True,
                "accepted_groups": accepted,
                "accepted_flat_relaxed": 0,
                "rejected_curved": 0,
                "rejected_size": 0,
                "candidate_accept_mask": np.isin(gids, accepted_arr) if gids.size > 0 else np.zeros((0,), dtype=bool),
                "oriented_normals": None,
            }

        sc = to_numpy_cpu(scales, dtype=np.float64)
        kg = to_numpy_cpu(kappa_geom, dtype=np.float64).reshape(-1)
        if normals_override is not None:
            normals = to_numpy_cpu(normals_override, dtype=np.float64)
        else:
            normals = quaternions_to_oriented_normals(rotations_wxyz)

        # Quaternion-derived normals are genuinely oriented: do NOT flip anti-parallel faces!
        # Vectorized O(N) path is bit-exact with `select_curvature_aware_merge_candidates(..., align_normal_signs=False)`.
        if gids.size <= 256:
            out = select_curvature_aware_merge_candidates(
                sc, kg, normals, gids, cfg=self.cfg.dens_cfg, align_normal_signs=False
            )
        else:
            out = _select_oriented_merge_vectorized(sc, kg, normals, gids, self.cfg.dens_cfg)
        accepted_arr = np.asarray(out["accepted_groups"], dtype=np.int64)
        out["candidate_accept_mask"] = np.isin(gids, accepted_arr) if gids.size > 0 else np.zeros((0,), dtype=bool)
        out["oriented_normals"] = normals
        out["passthrough"] = False
        return out

    def track_occlusion_release(
        self,
        is_dynamic_now: Any,
        q_static_now: Any,
        photo_residual: Any,
        observed_mask: Any,
        *,
        surfel_ids: Any = None,
        xyz: Any = None,
    ) -> Dict[str, Any]:
        """Track occlusion-release recovery keyed by persistent surfel IDs or spatial voxel IDs."""
        dyn = to_numpy_cpu(is_dynamic_now, dtype=bool).reshape(-1)
        n = int(dyn.shape[0])
        if self.cfg.mode in ("off", "curv_init"):
            empty_bool = np.zeros(n, dtype=bool)
            return {
                "passthrough": True,
                "release_mask": empty_bool,
                "recovery_priority_mask": empty_bool,
                "released_ids": np.zeros((0,), dtype=np.int64),
                "occluded_count": 0,
            }

        if surfel_ids is not None:
            ids = to_numpy_cpu(surfel_ids, dtype=np.int64).reshape(-1)
        elif xyz is not None:
            ids = spatial_voxel_ids(xyz, voxel_size_m=self.cfg.voxel_id_size_m)
        else:
            ids = self.id_tracker.current_ids()
            if ids.shape[0] != n:
                raise ValueError(f"surfel_ids/xyz omitted and tracked ID count {ids.shape[0]} != {n}")

        q_arr = extract_static_credibility(
            q_static_now, expected_len=n, credibility_source=self.cfg.credibility_source, default_value=1.0
        )
        res = to_numpy_cpu(photo_residual, dtype=np.float64).reshape(-1)
        obs = to_numpy_cpu(observed_mask, dtype=bool).reshape(-1)

        out = self.occlusion_tracker.update_by_ids(ids, dyn, q_arr, res, obs)
        with self._lock:
            prio_ids = ids[out["recovery_priority_mask"]]
            for uid in prio_ids.tolist():
                self._active_recovery_ids.add(int(uid))
        out["passthrough"] = False
        return out
