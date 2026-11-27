#!/usr/bin/env python3
"""SCHED-B1 (G14 / Module B): Credibility- and forgetting-aware keyframe scheduler.

Standalone pure-CPU module with zero CUDA/ROS imports. Provides:
- Normalized priority scoring S_i and clipped importance-sampling weights w_i^IS;
- First-order historical gradient conflict projection (Thesis Sec. 4.4);
- ForgettingAwareReplayPool (duck-type compatible with RepresentativeReplayPool,
  including bit-exact `legacy_b5` mode);
- ThreeTierBudgetScheduler coordinating Tier-1 urgent new-frame floor,
  Tier-2 forgetting/error-aware live window selection, and Tier-3 replay pool.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from scene.representative_replay import (
    DEFAULT_CAPACITY,
    DEFAULT_ROTATION_SCALE_M,
    DEFAULT_ROTATION_UNIT_RAD,
    pose_distance,
    pose_from_camera,
)


DEFAULT_ALPHA = 0.50
DEFAULT_BETA = 0.30
DEFAULT_GAMMA = 0.20
DEFAULT_TAU_0 = 400.0
DEFAULT_U_TARGET = 20
DEFAULT_W_GAP = 0.65
DEFAULT_E_0 = 0.02
DEFAULT_D_0 = 0.50
DEFAULT_EPS = 1e-6
DEFAULT_DELTA = 1e-4
DEFAULT_W_MIN = 0.25
DEFAULT_W_MAX = 2.50


def compute_frame_priority(
    credibility: float,
    iteration: float,
    last_iter: float,
    updates: int,
    error_ema: float,
    min_pose_dist: float,
    cost: float = 1.0,
    *,
    e_ref: float = DEFAULT_E_0,
    tau_0: float = DEFAULT_TAU_0,
    u_target: int = DEFAULT_U_TARGET,
    w_gap: float = DEFAULT_W_GAP,
    d_0: float = DEFAULT_D_0,
    alpha: float = DEFAULT_ALPHA,
    beta: float = DEFAULT_BETA,
    gamma: float = DEFAULT_GAMMA,
    eps: float = DEFAULT_EPS,
) -> Tuple[float, Dict[str, float]]:
    """Compute normalized Module-B priority score S_i in [0, 1] and components."""
    c_val = min(1.0, max(0.0, float(credibility)))
    gap = max(0.0, float(iteration) - float(last_iter))
    f_gap = gap / (gap + max(1e-9, float(tau_0)))
    u_tgt = max(1, int(u_target))
    f_def = max(0.0, 1.0 - float(max(0, int(updates))) / float(u_tgt))
    wg = min(1.0, max(0.0, float(w_gap)))
    f_tilde = wg * f_gap + (1.0 - wg) * f_def

    e_val = max(0.0, float(error_ema))
    e_tilde = e_val / (e_val + max(1e-9, float(e_ref)))
    d_val = max(0.0, float(min_pose_dist))
    n_tilde = d_val / (d_val + max(1e-9, float(d_0)))

    # Normalize alpha+beta+gamma sum so numerator stays bounded in [0, 1].
    w_sum = max(1e-9, float(alpha) + float(beta) + float(gamma))
    numer = c_val * (alpha * f_tilde + beta * e_tilde + gamma * n_tilde) / w_sum
    t_val = max(1e-9, float(cost))
    raw_score = numer / (t_val + float(eps))
    score = min(1.0, max(0.0, raw_score))
    return score, {
        "c_i": c_val,
        "f_gap": f_gap,
        "f_def": f_def,
        "f_tilde": f_tilde,
        "e_tilde": e_tilde,
        "n_tilde": n_tilde,
        "cost": t_val,
        "score": score,
    }


def compute_priority_distribution(
    candidates: Sequence[Dict[str, Any]],
    iteration: float,
    *,
    eta: float = 1.0,
    delta: float = DEFAULT_DELTA,
    w_min: float = DEFAULT_W_MIN,
    w_max: float = DEFAULT_W_MAX,
    e_0: float = DEFAULT_E_0,
    tau_0: float = DEFAULT_TAU_0,
    u_target: int = DEFAULT_U_TARGET,
    w_gap: float = DEFAULT_W_GAP,
    d_0: float = DEFAULT_D_0,
    alpha: float = DEFAULT_ALPHA,
    beta: float = DEFAULT_BETA,
    gamma: float = DEFAULT_GAMMA,
    eps: float = DEFAULT_EPS,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute (scores, probs q_i, raw IS weights w_raw, clipped w_is) over M frames."""
    m = len(candidates)
    if m == 0:
        empty = np.zeros((0,), dtype=np.float64)
        return empty, empty, empty, empty

    errors = [max(0.0, float(c.get("error_ema", 0.0))) for c in candidates]
    e_ref = max(float(np.median(errors)), float(e_0))
    costs = [max(1e-6, float(c.get("cost", 1.0))) for c in candidates]
    c_min = min(costs)

    scores = np.zeros((m,), dtype=np.float64)
    for i, c in enumerate(candidates):
        t_norm = costs[i] / c_min  # >= 1.0 guarantees S_i in [0, 1]
        s_i, _ = compute_frame_priority(
            credibility=float(c.get("credibility", 1.0)),
            iteration=iteration,
            last_iter=float(c.get("last_iter", c.get("entry_iter", 0))),
            updates=int(c.get("updates", 0)),
            error_ema=errors[i],
            min_pose_dist=float(c.get("min_pose_dist", d_0)),
            cost=t_norm,
            e_ref=e_ref,
            tau_0=tau_0,
            u_target=u_target,
            w_gap=w_gap,
            d_0=d_0,
            alpha=alpha,
            beta=beta,
            gamma=gamma,
            eps=eps,
        )
        scores[i] = s_i

    weights = np.power(np.maximum(0.0, scores) + float(delta), float(eta))
    w_total = float(np.sum(weights))
    probs = weights / w_total if w_total > 0.0 else np.full((m,), 1.0 / m, dtype=np.float64)
    w_raw = 1.0 / (float(m) * np.maximum(probs, 1e-15))
    w_is = np.clip(w_raw, float(w_min), float(w_max))
    return scores, probs, w_raw, w_is


def project_historical_gradient(
    g_new: np.ndarray,
    g_hist: np.ndarray,
    eps: float = 1e-12,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """First-order historical loss protection (Thesis Sec. 4.4).

    If <g_new, g_hist> < 0, project g_new onto {g : <g, g_hist> >= 0}:
        g' = g_new - (<g_new, g_hist> / (||g_hist||^2 + eps)) * g_hist.
    """
    gn_arr = np.asarray(g_new)
    gh_arr = np.asarray(g_hist)
    orig_shape = gn_arr.shape
    orig_dtype = gn_arr.dtype
    gn = gn_arr.reshape(-1).astype(np.float64, copy=False)
    gh = gh_arr.reshape(-1).astype(np.float64, copy=False)

    n2_h = float(np.dot(gh, gh))
    n2_g = float(np.dot(gn, gn))
    dot_before = float(np.dot(gn, gh))
    denom_cos = math.sqrt(max(0.0, n2_g * n2_h))
    cos_before = (dot_before / denom_cos) if denom_cos > eps else 0.0

    if dot_before < 0.0 and n2_h > eps:
        scale = dot_before / n2_h
        gp = gn - scale * gh
        out = gp.reshape(orig_shape)
        if orig_dtype == np.float32:
            out = out.astype(np.float32)
        out_flat = out.reshape(-1).astype(np.float64, copy=False)
        dot_after = float(np.dot(out_flat, gh))
        n2_p = float(np.dot(out_flat, out_flat))
        denom_p = math.sqrt(max(0.0, n2_p * n2_h))
        cos_after = (dot_after / denom_p) if denom_p > eps else 0.0
        return out, {
            "conflict": True,
            "dot_before": dot_before,
            "dot_after": dot_after,
            "cos_before": cos_before,
            "cos_after": cos_after,
            "norm_before": math.sqrt(max(0.0, n2_g)),
            "norm_after": math.sqrt(max(0.0, n2_p)),
        }

    return gn_arr.copy(), {
        "conflict": False,
        "dot_before": dot_before,
        "dot_after": dot_before,
        "cos_before": cos_before,
        "cos_after": cos_before,
        "norm_before": math.sqrt(max(0.0, n2_g)),
        "norm_after": math.sqrt(max(0.0, n2_g)),
    }


def _nearest_neighbor_distances(
    members: Sequence[Dict[str, Any]],
    rotation_scale_m: float,
    rotation_unit_rad: float,
) -> Dict[int, float]:
    """Vectorized pairwise nearest-neighbor pose distance inside a candidate list."""
    n = len(members)
    if n == 0:
        return {}
    if n == 1:
        return {int(members[0]["uid"]): float("inf")}

    centers = np.stack([m["center"] for m in members], axis=0)  # (N, 3)
    rots = np.stack([m["rotation"] for m in members], axis=0)   # (N, 3, 3)
    diff = centers[:, None, :] - centers[None, :, :]
    metres = np.linalg.norm(diff, axis=-1)
    # trace(Ra^T @ Rb) = sum_{i,j} Ra[i,j] * Rb[i,j]
    traces = np.einsum("aik,bik->ab", rots, rots)
    cos = np.clip((traces - 1.0) * 0.5, -1.0, 1.0)
    thetas = np.arccos(cos)
    dmat = metres + float(rotation_scale_m) * thetas / float(rotation_unit_rad)
    np.fill_diagonal(dmat, np.inf)
    nn_vals = np.min(dmat, axis=1)
    return {int(members[i]["uid"]): float(nn_vals[i]) for i in range(n)}


class ForgettingAwareReplayPool:
    """Bounded replay pool supporting `legacy_b5` parity and `forgetting_aware` rotation."""

    def __init__(
        self,
        capacity: int = DEFAULT_CAPACITY,
        mode: str = "forgetting_aware",
        rotation_scale_m: float = DEFAULT_ROTATION_SCALE_M,
        rotation_unit_rad: float = DEFAULT_ROTATION_UNIT_RAD,
        *,
        eta: float = 1.0,
        alpha: float = DEFAULT_ALPHA,
        beta: float = DEFAULT_BETA,
        gamma: float = DEFAULT_GAMMA,
        tau_0: float = DEFAULT_TAU_0,
        u_target: int = DEFAULT_U_TARGET,
        w_gap: float = DEFAULT_W_GAP,
        d_0: float = DEFAULT_D_0,
        e_0: float = DEFAULT_E_0,
        n_replay_sat: float = 4.0,
        lambda_def: float = 0.50,
        w_min: float = DEFAULT_W_MIN,
        w_max: float = DEFAULT_W_MAX,
        anchor_slots: int = 0,
        log: Any = None,
    ):
        self.capacity = int(capacity)
        if self.capacity <= 0:
            raise ValueError("capacity must be positive")
        if mode not in ("legacy_b5", "forgetting_aware"):
            raise ValueError(f"unsupported pool mode: {mode!r}")
        self.anchor_slots = int(anchor_slots)
        if self.anchor_slots < 0 or self.anchor_slots >= self.capacity:
            raise ValueError(f"anchor_slots must satisfy 0 <= anchor_slots < capacity ({self.capacity})")
        self.mode = mode
        self.rotation_scale_m = float(rotation_scale_m)
        self.rotation_unit_rad = float(rotation_unit_rad)
        self.eta = float(eta)
        self.alpha = float(alpha)
        self.beta = float(beta)
        self.gamma = float(gamma)
        self.tau_0 = float(tau_0)
        self.u_target = int(u_target)
        self.w_gap = float(w_gap)
        self.d_0 = float(d_0)
        self.e_0 = float(e_0)
        self.n_replay_sat = max(1e-6, float(n_replay_sat))
        self.lambda_def = float(lambda_def)
        self.w_min = float(w_min)
        self.w_max = float(w_max)
        self._log = log

        self._lock = threading.RLock()
        self._members: List[Dict[str, Any]] = []
        self._by_uid: Dict[int, Dict[str, Any]] = {}
        self._uids: set[int] = set()
        self._anchor_uids: set[int] = set()
        self._max_iter_seen: int = 0
        self._last_sample_info: Optional[Dict[str, Any]] = None
        self._stats = dict(
            offers=0, added=0, replaced=0, rejected_new=0, duplicate_offers=0,
            sample_calls=0, sample_hits=0, sample_empty=0, max_size=0,
            evictions=0, unique_uids=0,
        )
        self._events: List[Dict[str, Any]] = []
        self._rejections: List[Dict[str, Any]] = []
        self._cached_nn: Optional[Dict[int, float]] = None

    @staticmethod
    def uid_of(camera: Any) -> int:
        return int(getattr(camera, "frame_uid", getattr(camera, "uid", -1)))

    @staticmethod
    def source_time_of(camera: Any) -> float:
        value = getattr(camera, "header_ts", getattr(camera, "ts", None))
        try:
            value = float(value)
        except (TypeError, ValueError):
            return float("inf")
        return value if math.isfinite(value) else float("inf")

    def size(self) -> int:
        with self._lock:
            return len(self._members)

    def uids(self) -> set[int]:
        with self._lock:
            return set(self._uids)

    def _sort_key(self, m: Dict[str, Any]) -> Tuple[float, int]:
        return (m["source_time"], m["uid"])

    def _score_eviction(
        self, candidates: List[Dict[str, Any]], new_uid: int
    ) -> Tuple[Dict[str, Any], float, str, Dict[int, float]]:
        nn = _nearest_neighbor_distances(candidates, self.rotation_scale_m, self.rotation_unit_rad)
        if self.mode == "legacy_b5":
            util = nn
        else:
            util = {}
            for c in candidates:
                uid = int(c["uid"])
                sat = 1.0 / (1.0 + float(c.get("replay_count", 0)) / self.n_replay_sat)
                deficit = max(0.0, 1.0 - float(c.get("updates", 0)) / float(max(1, self.u_target)))
                # Keep infinitesimal distance floor so zero-distance pairs still rotate out saturated members.
                d_eff = max(float(nn[uid]), 1e-3)
                util[uid] = d_eff * sat * (1.0 + self.lambda_def * deficit)

        best = min(util.values())
        tied = [c for c in candidates if abs(util[int(c["uid"])] - best) <= 1e-12]
        if any(int(c["uid"]) == new_uid for c in tied):
            victim = next(c for c in tied if int(c["uid"]) == new_uid)
            tie_rule = "new_frame"
        else:
            victim = min(tied, key=self._sort_key)
            tie_rule = "old_source_time_uid"
        return victim, best, tie_rule, util

    def offer(
        self,
        camera: Any,
        *,
        updates: int = 0,
        last_iter: int = 0,
        error_ema: float = 0.05,
        credibility: float = 1.0,
        cost: float = 1.0,
    ) -> Dict[str, Any]:
        """Offer an evicted accepted train camera into the bounded replay pool."""
        with self._lock:
            return self._offer_locked(
                camera,
                updates=updates,
                last_iter=last_iter,
                error_ema=error_ema,
                credibility=credibility,
                cost=cost,
            )

    def _offer_locked(
        self,
        camera: Any,
        *,
        updates: int,
        last_iter: int,
        error_ema: float,
        credibility: float,
        cost: float,
    ) -> Dict[str, Any]:
        uid = self.uid_of(camera)
        source_time = self.source_time_of(camera)
        self._max_iter_seen = max(self._max_iter_seen, int(last_iter))
        if uid in self._uids:
            self._stats["duplicate_offers"] += 1
            return dict(action="duplicate", uid=uid, pool_size=self.size())

        self._stats["offers"] += 1
        center, rotation = pose_from_camera(camera)
        member = dict(
            uid=uid,
            source_time=source_time,
            center=center,
            rotation=rotation,
            camera=camera,
            updates=int(updates),
            replay_count=0,
            last_iter=int(last_iter),
            error_ema=float(error_ema),
            credibility=float(credibility),
            cost=float(cost),
        )
        if self.mode == "forgetting_aware" and self.anchor_slots > 0:
            return self._offer_dual_subpool_locked(member)

        if len(self._members) < self.capacity:
            self._members.append(member)
            self._members.sort(key=self._sort_key)
            self._uids.add(uid)
            self._by_uid[uid] = member
            self._cached_nn = None
            self._stats["added"] += 1
            self._stats["max_size"] = max(self._stats["max_size"], self.size())
            self._stats["unique_uids"] = len(self._uids)
            return dict(action="add", uid=uid, source_time=source_time,
                        pool_size=self.size(), pool_capacity=self.capacity)

        candidates = self._members + [member]
        victim, best, tie_rule, metric_map = self._score_eviction(candidates, uid)
        event = dict(
            new_uid=uid,
            new_source_time=source_time,
            pool_size_before=self.capacity,
            min_distance=best,
            tie_rule=tie_rule,
            evicted_uid=victim["uid"],
            evicted_is_new=bool(victim["uid"] == uid),
            candidates=[
                dict(uid=c["uid"], source_time=c["source_time"], nearest_distance=metric_map[c["uid"]])
                for c in candidates
            ],
        )
        self._events.append(event)
        self._stats["evictions"] += 1
        if victim["uid"] == uid:
            self._stats["rejected_new"] += 1
            self._rejections.append(event)
            return dict(action="reject_new", uid=uid, evicted_uid=uid,
                        min_distance=best, tie_rule=tie_rule,
                        pool_size=self.size(), pool_capacity=self.capacity)

        removed_uid = int(victim["uid"])
        self._members = [c for c in self._members if c["uid"] != removed_uid]
        self._uids.discard(removed_uid)
        self._by_uid.pop(removed_uid, None)
        self._members.append(member)
        self._members.sort(key=self._sort_key)
        self._uids.add(uid)
        self._by_uid[uid] = member
        self._cached_nn = None
        self._stats["replaced"] += 1
        self._stats["unique_uids"] = len(self._uids)
        return dict(action="replace", uid=uid, evicted_uid=removed_uid,
                    min_distance=best, tie_rule=tie_rule,
                    pool_size=self.size(), pool_capacity=self.capacity)

    def _sync_union_locked(self) -> None:
        self._members.sort(key=self._sort_key)
        self._uids = {int(m["uid"]) for m in self._members}
        self._by_uid = {int(m["uid"]): m for m in self._members}
        self._cached_nn = None
        self._stats["max_size"] = max(self._stats["max_size"], len(self._members))
        self._stats["unique_uids"] = len(self._uids)

    def _offer_dual_subpool_locked(self, member: Dict[str, Any]) -> Dict[str, Any]:
        """Partition capacity into spatial anchors (`legacy_b5` nn) + rotating anti-starvation slots."""
        uid = int(member["uid"])
        source_time = float(member["source_time"])
        anchors = [m for m in self._members if int(m["uid"]) in self._anchor_uids]
        rotating = [m for m in self._members if int(m["uid"]) not in self._anchor_uids]
        rot_cap = self.capacity - self.anchor_slots

        if len(anchors) < self.anchor_slots:
            self._anchor_uids.add(uid)
            self._members.append(member)
            self._sync_union_locked()
            self._stats["added"] += 1
            return dict(action="add", subpool="anchor", uid=uid, source_time=source_time,
                        pool_size=len(self._members), pool_capacity=self.capacity)

        cands = anchors + [member]
        nn = _nearest_neighbor_distances(cands, self.rotation_scale_m, self.rotation_unit_rad)
        best = min(nn.values())
        tied = [c for c in cands if abs(nn[int(c["uid"])] - best) <= 1e-12]
        if any(int(c["uid"]) == uid for c in tied):
            victim_anchor = member
            tie_rule = "new_frame"
        else:
            victim_anchor = min(tied, key=self._sort_key)
            tie_rule = "old_source_time_uid"

        self._stats["evictions"] += 1
        displaced: Optional[Dict[str, Any]] = None
        if int(victim_anchor["uid"]) == uid:
            rot_candidate = member
            evicted_uid = uid
        else:
            old_anc_uid = int(victim_anchor["uid"])
            self._anchor_uids.discard(old_anc_uid)
            self._anchor_uids.add(uid)
            anchors = [m for m in anchors if int(m["uid"]) != old_anc_uid] + [member]
            rot_candidate = victim_anchor if int(victim_anchor.get("replay_count", 0)) == 0 else None
            displaced = None if rot_candidate is not None else victim_anchor
            evicted_uid = old_anc_uid

        if rot_candidate is not None and rot_cap > 0:
            if len(rotating) >= rot_cap:
                rot_victim = max(
                    rotating,
                    key=lambda m: (int(m.get("replay_count", 0)), -float(m["source_time"]), -int(m["uid"])),
                )
                rotating = [m for m in rotating if int(m["uid"]) != int(rot_victim["uid"])]
                displaced = rot_victim
            rotating.append(rot_candidate)
            action = "replace" if displaced is not None else "add_rotating"
        else:
            action = "reject_new" if int(victim_anchor["uid"]) == uid else "replace"

        self._members = anchors + rotating
        self._sync_union_locked()
        if action in ("replace", "add_rotating"):
            self._stats["replaced"] += 1
        else:
            self._stats["rejected_new"] += 1
        ev_id = int(displaced["uid"]) if displaced is not None else evicted_uid
        return dict(action=action, uid=uid, evicted_uid=ev_id, min_distance=best,
                    tie_rule=tie_rule, pool_size=len(self._members), pool_capacity=self.capacity)

    def note_update(
        self,
        uid: int,
        iteration: int,
        error_ema: Optional[float] = None,
        credibility: Optional[float] = None,
        in_replay: bool = True,
    ) -> None:
        with self._lock:
            self._max_iter_seen = max(self._max_iter_seen, int(iteration))
            m = self._by_uid.get(int(uid))
            if m is None:
                return
            m["updates"] += 1
            if in_replay:
                m["replay_count"] += 1
            m["last_iter"] = int(iteration)
            if error_ema is not None:
                m["error_ema"] = float(error_ema)
            if credibility is not None:
                m["credibility"] = float(credibility)

    def sample(self, u: float, iteration: Optional[int] = None) -> Any:
        return self.sample_meta(u, iteration=iteration)[0]

    def sample_meta(
        self, u: float, iteration: Optional[int] = None
    ) -> Tuple[Any, Optional[int], int]:
        """Select a pool member via uniform (`legacy_b5`) or priority CDF (`forgetting_aware`)."""
        with self._lock:
            self._stats["sample_calls"] += 1
            if not self._members:
                self._stats["sample_empty"] += 1
                self._last_sample_info = None
                return None, None, 0

            value = float(u)
            if not math.isfinite(value):
                value = 0.0
            value = min(max(value, 0.0), 1.0 - 1e-12)
            size = len(self._members)
            if self.mode == "legacy_b5":
                index = min(int(math.floor(value * size)), size - 1)
                self._stats["sample_hits"] += 1
                m = self._members[index]
                self._last_sample_info = {
                    "uid": m["uid"], "index": index, "size": size,
                    "prob": 1.0 / size, "is_weight": 1.0, "raw_weight": 1.0, "score": 1.0,
                }
                return m["camera"], index, size

            it_now = int(iteration) if iteration is not None else self._max_iter_seen
            if self._cached_nn is None:
                self._cached_nn = _nearest_neighbor_distances(
                    self._members, self.rotation_scale_m, self.rotation_unit_rad
                )
            nn = self._cached_nn
            cands = []
            for m in self._members:
                uid = int(m["uid"])
                d_val = nn[uid] if math.isfinite(nn[uid]) else self.d_0
                cands.append({
                    "uid": uid,
                    "last_iter": m["last_iter"],
                    "updates": m["updates"],
                    "error_ema": m["error_ema"],
                    "credibility": m["credibility"],
                    "min_pose_dist": d_val,
                    "cost": m["cost"],
                })
            scores, probs, w_raw, w_is = compute_priority_distribution(
                cands, it_now, eta=self.eta, w_min=self.w_min, w_max=self.w_max,
                e_0=self.e_0, tau_0=self.tau_0, u_target=self.u_target,
                w_gap=self.w_gap, d_0=self.d_0, alpha=self.alpha,
                beta=self.beta, gamma=self.gamma,
            )
            cdf = np.cumsum(probs)
            index = min(int(np.searchsorted(cdf, value, side="right")), size - 1)
            self._stats["sample_hits"] += 1
            m = self._members[index]
            self._last_sample_info = {
                "uid": m["uid"],
                "index": index,
                "size": size,
                "prob": float(probs[index]),
                "raw_weight": float(w_raw[index]),
                "is_weight": float(w_is[index]),
                "score": float(scores[index]),
            }
            return m["camera"], index, size

    def last_sample_info(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            return dict(self._last_sample_info) if self._last_sample_info is not None else None

    def members(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                dict(
                    uid=m["uid"],
                    source_time=m["source_time"],
                    center=m["center"].tolist(),
                    rotation=m["rotation"].tolist(),
                    updates=m["updates"],
                    replay_count=m["replay_count"],
                )
                for m in self._members
            ]

    def events(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._events)

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            return dict(
                schema=f"sched-b1-pool-{self.mode}-v1",
                capacity=self.capacity,
                mode=self.mode,
                anchor_slots=self.anchor_slots,
                anchor_uids_count=len(self._anchor_uids),
                rotating_uids_count=max(0, len(self._members) - len(self._anchor_uids)),
                stats=dict(self._stats),
                final_pool_size=self.size(),
                final_members=self.members(),
                eviction_events=self.events(),
                rejected_new_events=list(self._rejections),
            )


class ThreeTierBudgetScheduler:
    """Three-tier fixed-budget scheduler with starvation guard and IS weights.

    Tier 1: Urgent / floor protection on newly admitted window frames (u < u_floor).
    Tier 2: Priority-weighted sampling across active live window frames.
    Tier 3: ForgettingAwareReplayPool for representative evicted keyframes.
    """

    def __init__(
        self,
        pool: Optional[ForgettingAwareReplayPool] = None,
        *,
        p_replay_base: float = 0.35,
        p_min_ratio: float = 0.20,
        u_urgent: int = 2,
        u_floor: int = 6,
        u_target: int = DEFAULT_U_TARGET,
        eta_window: float = 1.0,
        rotation_scale_m: float = DEFAULT_ROTATION_SCALE_M,
        rotation_unit_rad: float = DEFAULT_ROTATION_UNIT_RAD,
    ):
        self.pool = pool if pool is not None else ForgettingAwareReplayPool(capacity=DEFAULT_CAPACITY)
        self.p_replay_base = float(p_replay_base)
        self.p_min_ratio = float(p_min_ratio)
        self.u_urgent = int(u_urgent)
        self.u_floor = int(u_floor)
        self.u_target = int(u_target)
        self.eta_window = float(eta_window)
        self.rotation_scale_m = float(rotation_scale_m)
        self.rotation_unit_rad = float(rotation_unit_rad)

        self._lock = threading.RLock()
        self._window: Dict[int, Dict[str, Any]] = {}
        self._window_order: List[int] = []
        self._cached_win_nn: Optional[Dict[int, float]] = None
        self._stats = dict(tier1_urgent=0, tier1_floor=0, tier2_window=0, tier3_replay=0)

    def admit_window_frame(
        self,
        camera: Any,
        iteration: int,
        *,
        error_ema: float = 0.05,
        credibility: float = 1.0,
        cost: float = 1.0,
    ) -> None:
        uid = ForgettingAwareReplayPool.uid_of(camera)
        center, rotation = pose_from_camera(camera)
        source_time = ForgettingAwareReplayPool.source_time_of(camera)
        with self._lock:
            if uid in self._window:
                return
            self._window[uid] = dict(
                uid=uid,
                camera=camera,
                source_time=source_time,
                center=center,
                rotation=rotation,
                entry_iter=int(iteration),
                last_iter=int(iteration),
                updates=0,
                error_ema=float(error_ema),
                credibility=float(credibility),
                cost=float(cost),
            )
            self._window_order.append(uid)
            self._cached_win_nn = None

    def evict_window_frame(self, uid: int, iteration: int) -> Optional[Dict[str, Any]]:
        uid = int(uid)
        with self._lock:
            rec = self._window.pop(uid, None)
            if uid in self._window_order:
                self._window_order.remove(uid)
            self._cached_win_nn = None
            if rec is None:
                return None
            return self.pool.offer(
                rec["camera"],
                updates=rec["updates"],
                last_iter=rec["last_iter"],
                error_ema=rec["error_ema"],
                credibility=rec["credibility"],
                cost=rec["cost"],
            )

    def effective_replay_prob(self) -> float:
        with self._lock:
            if not self._window or self.pool.size() == 0:
                return 0.0
            if any(rec["updates"] < self.u_urgent for rec in self._window.values()):
                return 0.0
            n_starved = sum(1 for rec in self._window.values() if rec["updates"] < self.u_floor)
            frac_ok = 1.0 - float(n_starved) / float(max(1, len(self._window)))
            return self.p_replay_base * max(self.p_min_ratio, frac_ok)

    def select_next(
        self,
        iteration: int,
        p_draw: float,
        u_draw: float,
    ) -> Tuple[Optional[int], Any, str, float]:
        """Choose next keyframe: returns (uid, camera, tier_tag, is_weight)."""
        with self._lock:
            if not self._window and self.pool.size() == 0:
                return None, None, "empty", 1.0

            urgent = [r for r in self._window.values() if r["updates"] < self.u_urgent]
            if urgent:
                chosen = min(urgent, key=lambda r: (r["updates"], r["entry_iter"], r["uid"]))
                self._stats["tier1_urgent"] += 1
                return chosen["uid"], chosen["camera"], "tier1_urgent", 1.0

            p_eff = self.effective_replay_prob()
            if self.pool.size() > 0 and float(p_draw) < p_eff:
                cam, _, _ = self.pool.sample_meta(u_draw, iteration=iteration)
                if cam is not None:
                    info = self.pool.last_sample_info() or {}
                    self._stats["tier3_replay"] += 1
                    return self.pool.uid_of(cam), cam, "tier3_replay", float(info.get("is_weight", 1.0))

            floor_cands = [r for r in self._window.values() if r["updates"] < self.u_floor]
            if floor_cands:
                chosen = min(floor_cands, key=lambda r: (r["updates"], r["last_iter"], -r["entry_iter"], r["uid"]))
                self._stats["tier1_floor"] += 1
                return chosen["uid"], chosen["camera"], "tier1_floor", 1.0

            win_list = [self._window[u] for u in self._window_order if u in self._window]
            if not win_list:
                return None, None, "empty", 1.0
            if self._cached_win_nn is None:
                self._cached_win_nn = _nearest_neighbor_distances(
                    win_list, self.rotation_scale_m, self.rotation_unit_rad
                )
            nn = self._cached_win_nn
            cands = []
            for r in win_list:
                d_val = nn[r["uid"]] if math.isfinite(nn[r["uid"]]) else self.pool.d_0
                cands.append({
                    "uid": r["uid"],
                    "last_iter": r["last_iter"],
                    "updates": r["updates"],
                    "error_ema": r["error_ema"],
                    "credibility": r["credibility"],
                    "min_pose_dist": d_val,
                    "cost": r["cost"],
                })
            _, probs, _, w_is = compute_priority_distribution(
                cands,
                iteration,
                eta=self.eta_window,
                w_min=self.pool.w_min,
                w_max=self.pool.w_max,
                e_0=self.pool.e_0,
                tau_0=self.pool.tau_0,
                u_target=self.u_target,
                w_gap=self.pool.w_gap,
                d_0=self.pool.d_0,
                alpha=self.pool.alpha,
                beta=self.pool.beta,
                gamma=self.pool.gamma,
            )
            u_clamped = min(max(float(u_draw), 0.0), 1.0 - 1e-12)
            idx = min(int(np.searchsorted(np.cumsum(probs), u_clamped, side="right")), len(win_list) - 1)
            chosen = win_list[idx]
            self._stats["tier2_window"] += 1
            return chosen["uid"], chosen["camera"], "tier2_window", float(w_is[idx])

    def note_update(
        self,
        uid: int,
        iteration: int,
        *,
        in_replay: bool = False,
        error_ema: Optional[float] = None,
        credibility: Optional[float] = None,
    ) -> None:
        uid = int(uid)
        with self._lock:
            rec = self._window.get(uid)
            if rec is not None and not in_replay:
                rec["updates"] += 1
                rec["last_iter"] = int(iteration)
                if error_ema is not None:
                    rec["error_ema"] = float(error_ema)
                if credibility is not None:
                    rec["credibility"] = float(credibility)
            else:
                self.pool.note_update(
                    uid, iteration, error_ema=error_ema, credibility=credibility, in_replay=True
                )

    def window_uids(self) -> List[int]:
        with self._lock:
            return list(self._window_order)

    def window_updates(self) -> Dict[int, int]:
        with self._lock:
            return {uid: int(r["updates"]) for uid, r in self._window.items()}

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "window_size": len(self._window),
                "pool_size": self.pool.size(),
                "tier_counts": dict(self._stats),
            }
