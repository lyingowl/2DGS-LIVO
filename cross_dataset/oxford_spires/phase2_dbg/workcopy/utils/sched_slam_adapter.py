#!/usr/bin/env python3
"""SCHED-B2 (G14 / Module B): Online SLAM adapter for sched_budget.py.

Bridges ``ForgettingAwareReplayPool`` and ``ThreeTierBudgetScheduler``
(``utils/sched_budget.py``) into ``train_slam.py`` without modifying
``scene/__init__.py`` or perturbing the default ``--sched_b2_mode off`` path.

All functions are kept <= 150 lines per ``research/code_health.md``.
"""
from __future__ import annotations

import json
import math
import os
import threading
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from scene.representative_replay import RepresentativeReplayPool
from utils.sched_budget import ForgettingAwareReplayPool, ThreeTierBudgetScheduler


VALID_MODES = ("off", "forgetting_pool", "three_tier")


def _uid_of(cam: Any) -> int:
    return int(getattr(cam, "frame_uid", getattr(cam, "uid", -1)))


def _source_ts_of(cam: Any) -> float:
    val = getattr(cam, "header_ts", getattr(cam, "ts", float("nan")))
    try:
        return float(val)
    except (TypeError, ValueError):
        return float("nan")


def _extract_mode(slam_args: Any) -> str:
    mode = str(getattr(slam_args, "sched_b2_mode", "off") or "off")
    if mode not in VALID_MODES:
        raise ValueError(f"unsupported --sched_b2_mode: {mode!r}")
    return mode


def _render_leave_psnr(
    camera: Any,
    gaussians: Any,
    pipe: Any,
    background: Any,
    render_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Optional[Dict[str, float]]:
    """Render one evicted train camera under torch.no_grad() for PSNR_leave."""
    if render_fn is None:
        from gaussian_renderer import render as _default_render
        render_fn = _default_render
    import torch

    with torch.no_grad():
        pkg = render_fn(camera, gaussians, pipe, background)
        pred = pkg["render"].clamp(0.0, 1.0)
        gt = camera.original_image.to(device=pred.device, dtype=pred.dtype).clamp(0.0, 1.0)
        diff = pred - gt
        mse = float(torch.mean(diff * diff).item())
        l1 = float(torch.mean(torch.abs(diff)).item())
        psnr = 10.0 * math.log10(1.0 / max(mse, 1e-12))
    return {"psnr_leave": float(psnr), "l1_leave": float(l1), "mse_leave": float(mse)}


def _serialize_leave_record(
    eviction_seq: int,
    uid: int,
    camera: Any,
    leave_iteration: int,
    updates_at_leave: int,
    in_pool: bool,
    metrics: Dict[str, float],
) -> Dict[str, Any]:
    R = np.asarray(camera.R, dtype=np.float64).tolist()
    T = np.asarray(camera.T, dtype=np.float64).tolist()
    return {
        "schema": "sched-b2-leave-snapshot-v1",
        "eviction_seq": int(eviction_seq),
        "uid": int(uid),
        "oxford_source_uid": str(getattr(camera, "oxford_source_uid", "") or ""),
        "image_md5": str(getattr(camera, "image_md5", "") or ""),
        "image_name": str(getattr(camera, "image_name", "") or ""),
        "source_ts": _source_ts_of(camera),
        "leave_iteration": int(leave_iteration),
        "updates_at_leave": int(updates_at_leave),
        "in_pool_at_leave": bool(in_pool),
        "width": int(getattr(camera, "image_width", 0)),
        "height": int(getattr(camera, "image_height", 0)),
        "FoVx": float(getattr(camera, "FoVx", 0.0)),
        "FoVy": float(getattr(camera, "FoVy", 0.0)),
        "R": R,
        "T": T,
        **metrics,
    }


class SchedPoolFacade:
    """Duck-type proxy for CameraProvider._replay_pool (zero edits to scene/__init__.py).

    Wraps either ``RepresentativeReplayPool`` (mode='off' with snapshots) or
    ``ForgettingAwareReplayPool`` (mode in {'forgetting_pool', 'three_tier'}).
    Captures every eviction offered by ``CameraProvider`` and feeds metadata and
    leave-window snapshot queues cleanly across the ingestion/training threads.
    """

    def __init__(
        self,
        inner_pool: Any,
        *,
        mode: str,
        snapshot_every: int = 0,
        max_pending_snapshots: int = 32,
    ):
        self._inner = inner_pool
        self.mode = mode
        self.capacity = int(inner_pool.capacity)
        self.snapshot_every = max(0, int(snapshot_every))
        self._lock = threading.RLock()
        self._adapter: Optional[SchedSlamAdapter] = None
        self._eviction_seq = 0
        self._evicted_uids: Dict[int, int] = {}
        self._pending_snapshots: deque = deque(maxlen=max(1, int(max_pending_snapshots)))
        self._dropped_snapshots = 0

    def bind_adapter(self, adapter: "SchedSlamAdapter") -> None:
        with self._lock:
            self._adapter = adapter

    @staticmethod
    def uid_of(camera: Any) -> int:
        return _uid_of(camera)

    @staticmethod
    def source_time_of(camera: Any) -> float:
        return _source_ts_of(camera)

    def size(self) -> int:
        return int(self._inner.size())

    def uids(self) -> set[int]:
        return set(self._inner.uids())

    def offer(self, camera: Any) -> Dict[str, Any]:
        uid = _uid_of(camera)
        adapter = self._adapter
        if self.mode == "off":
            res = self._inner.offer(camera)
            updates_at_leave = adapter.get_uid_updates(uid) if adapter is not None else 0
        else:
            res, updates_at_leave = self._offer_sched(camera, uid, adapter)

        with self._lock:
            self._eviction_seq += 1
            seq = self._eviction_seq
            self._evicted_uids[uid] = updates_at_leave
            if self.snapshot_every > 0 and (seq % self.snapshot_every == 0):
                if len(self._pending_snapshots) == self._pending_snapshots.maxlen:
                    self._dropped_snapshots += 1
                in_pool = uid in self._inner.uids()
                self._pending_snapshots.append((seq, uid, camera, updates_at_leave, in_pool))
        return res

    def _offer_sched(
        self, camera: Any, uid: int, adapter: Optional["SchedSlamAdapter"]
    ) -> Tuple[Dict[str, Any], int]:
        if adapter is not None and adapter.scheduler is not None:
            res = adapter.evict_from_window(camera, uid)
            updates = adapter.get_uid_updates(uid)
            return res, updates
        if adapter is not None:
            st = adapter.get_frame_state(uid)
            res = self._inner.offer(
                camera,
                updates=st["updates"],
                last_iter=st["last_iter"],
                error_ema=st["error_ema"],
                credibility=st["credibility"],
            )
            return res, st["updates"]
        return self._inner.offer(camera), 0

    def pop_pending_snapshot(self) -> Optional[Tuple[int, int, Any, int, bool]]:
        with self._lock:
            if not self._pending_snapshots:
                return None
            return self._pending_snapshots.popleft()

    def sample(self, u: float, iteration: Optional[int] = None) -> Any:
        if self.mode == "off":
            return self._inner.sample(u)
        return self._inner.sample(u, iteration=iteration)

    def sample_meta(
        self, u: float, iteration: Optional[int] = None
    ) -> Tuple[Any, Optional[int], int]:
        if self.mode == "off":
            return self._inner.sample_meta(u)
        return self._inner.sample_meta(u, iteration=iteration)

    def last_sample_info(self) -> Optional[Dict[str, Any]]:
        if hasattr(self._inner, "last_sample_info"):
            return self._inner.last_sample_info()
        return None

    def members(self) -> List[Dict[str, Any]]:
        return self._inner.members()

    def events(self) -> List[Dict[str, Any]]:
        return self._inner.events()

    def stats(self) -> Dict[str, Any]:
        return self._inner.stats()

    def eviction_summary(self) -> Tuple[int, Dict[int, int], int]:
        with self._lock:
            return self._eviction_seq, dict(self._evicted_uids), self._dropped_snapshots


class SchedSlamAdapter:
    """Coordinates Module-B scheduling, IS loss weighting, and leave snapshots."""

    def __init__(
        self,
        slam_args: Any,
        replay_pool: Any,
        render_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    ):
        self.mode = _extract_mode(slam_args)
        self.use_is_weights = bool(getattr(slam_args, "sched_b2_use_is_weights", False))
        self.u_floor = max(1, int(getattr(slam_args, "sched_b2_u_floor", 6) or 6))
        self.p_replay_base = float(getattr(slam_args, "sched_b2_p_replay_base", 0.35) or 0.35)
        self.snapshot_every = max(0, int(getattr(slam_args, "sched_b2_snapshot_every", 0) or 0))
        self.anchor_slots = max(0, int(getattr(slam_args, "sched_b2_anchor_slots", 0) or 0))
        self.active = self.mode != "off"
        self._pool = replay_pool
        self._render_fn = render_fn

        self._lock = threading.RLock()
        self._last_iter = 0
        self._current_is_weight = 1.0
        self._is_weights_seen: List[float] = []
        self._frame_state: Dict[int, Dict[str, Any]] = {}
        self._replay_updates: Dict[int, int] = {}
        self._window_uids_last: List[int] = []
        self._snapshot_handle: Any = None
        self._snapshot_path: str = ""
        self._snapshots_written = 0
        self._snapshot_errors = 0
        self._cred_adapter: Any = None
        self._pacer: Any = None
        _pace_hz = float(os.environ.get("SCHED_B2_PACE_ITER_S", "0") or 0.0)
        if _pace_hz > 0.0:
            from utils.gpu_laptop_emu import CalibratedStepPacer
            self._pacer = CalibratedStepPacer(target_iter_per_sec=_pace_hz, enabled=True)

        self.scheduler: Optional[ThreeTierBudgetScheduler] = None
        if self.mode == "three_tier":
            inner = replay_pool._inner if isinstance(replay_pool, SchedPoolFacade) else replay_pool
            self.scheduler = ThreeTierBudgetScheduler(
                pool=inner,
                p_replay_base=self.p_replay_base,
                u_floor=self.u_floor,
            )

        if isinstance(replay_pool, SchedPoolFacade):
            replay_pool.bind_adapter(self)

    def get_uid_updates(self, uid: int) -> int:
        with self._lock:
            st = self._frame_state.get(int(uid))
            return int(st["updates"]) if st is not None else 0

    def get_frame_state(self, uid: int) -> Dict[str, Any]:
        with self._lock:
            st = self._frame_state.get(int(uid))
            if st is None:
                return {"updates": 0, "last_iter": self._last_iter, "error_ema": 0.05, "credibility": 1.0}
            return dict(st)

    def bind_cred_adapter(self, cred_adapter: Any) -> None:
        """Bind optional Module D credibility adapter for `--cred_d2_feed_sched_b`."""
        with self._lock:
            self._cred_adapter = cred_adapter

    def _resolve_credibility(self, cam: Any, uid: int) -> float:
        ca = self._cred_adapter
        if ca is None or not getattr(ca, "enabled", False):
            return 1.0
        val = getattr(cam, "cred_frame_c", None)
        if val is None and hasattr(ca, "get_frame_credibility"):
            val = ca.get_frame_credibility(int(uid), default=1.0)
        try:
            f = float(val)
            return min(1.0, max(0.0, f)) if math.isfinite(f) else 1.0
        except (TypeError, ValueError):
            return 1.0

    def evict_from_window(self, camera: Any, uid: int) -> Dict[str, Any]:
        """Called on ingestion thread when CameraProvider evicts a train frame."""
        if self.scheduler is None:
            return self._pool._inner.offer(camera)
        with self._lock:
            it_now = self._last_iter
            st = self._frame_state.get(int(uid))
        res = self.scheduler.evict_window_frame(uid, it_now)
        if res is not None:
            return res
        updates = int(st["updates"]) if st is not None else 0
        last_iter = int(st["last_iter"]) if st is not None else it_now
        err = float(st["error_ema"]) if st is not None else 0.05
        cred = self._resolve_credibility(camera, uid)
        return self.scheduler.pool.offer(
            camera, updates=updates, last_iter=last_iter, error_ema=err, credibility=cred
        )

    def _sync_window_with_provider(self, camera_provider: Any, iteration: int) -> List[Any]:
        snapshot = list(camera_provider.get_train_priority_cameras())
        live_uids = [_uid_of(c) for c in snapshot]
        live_set = set(live_uids)
        with self._lock:
            self._last_iter = int(iteration)
            self._window_uids_last = live_uids
        if self.scheduler is None:
            return snapshot
        cur_win = set(self.scheduler.window_uids())
        for old_uid in cur_win - live_set:
            self.scheduler.evict_window_frame(old_uid, iteration)
        for cam, uid in zip(snapshot, live_uids):
            if uid not in cur_win:
                cred = self._resolve_credibility(cam, uid)
                self.scheduler.admit_window_frame(cam, iteration, credibility=cred)
        return snapshot

    def note_window_uids(self, window_uids: Any) -> None:
        with self._lock:
            self._window_uids_last = [int(u) for u in window_uids]

    def note_pool_sample(self, cam: Any) -> None:
        if cam is None:
            self._current_is_weight = 1.0
            return
        info = self._pool.last_sample_info() if hasattr(self._pool, "last_sample_info") else None
        w_is = float((info or {}).get("is_weight", 1.0))
        self._record_is_weight(w_is)

    def choose_camera(
        self,
        budget_allocator: Any,
        camera_provider: Any,
        viewpoint_stack: List[Any],
        mixed_batch_step: int,
        iteration: int,
        take_stack_fn: Callable[[List[Any], Any], Any],
    ) -> Optional[Tuple[Any, str, int, Dict[str, Any]]]:
        """Select next keyframe for `three_tier` mode (returns None for other modes)."""
        if self.mode != "three_tier" or self.scheduler is None:
            return None

        self._sync_window_with_provider(camera_provider, iteration)
        p_draw = budget_allocator._replay_p_rng.random()
        u_draw = budget_allocator._replay_u_rng.random()
        pool_size = int(self.scheduler.pool.size())
        p_eff = float(self.scheduler.effective_replay_prob())

        uid, cam, tier_tag, is_weight = self.scheduler.select_next(iteration, p_draw, u_draw)
        if cam is None:
            self._current_is_weight = 1.0
            return None

        is_replay = tier_tag == "tier3_replay"
        info = self.scheduler.pool.last_sample_info() if is_replay else None
        budget_allocator._replay_stats["draws"] += 1
        if is_replay:
            budget_allocator._replay_stats["hits"] += 1
            budget_allocator._replay_stats["selected"] += 1
        elif pool_size == 0 and p_draw < p_eff:
            budget_allocator._replay_stats["pool_empty"] += 1

        self._record_is_weight(float(is_weight))
        draw = {
            "p": p_draw,
            "u": u_draw,
            "hit": bool(is_replay),
            "pool_size": pool_size,
            "pool_empty": bool(pool_size == 0),
            "sample_index": (info.get("index") if info else None),
            "sample_pool_size": (info.get("size") if info else None),
            "tier_tag": tier_tag,
            "is_weight": float(is_weight),
        }
        budget_tag = "history" if is_replay else str(tier_tag)
        return take_stack_fn(viewpoint_stack, cam), budget_tag, mixed_batch_step, draw

    def _record_is_weight(self, weight: float) -> None:
        w = float(weight) if math.isfinite(weight) else 1.0
        self._current_is_weight = w
        if len(self._is_weights_seen) < 100000:
            self._is_weights_seen.append(w)

    def scale_loss(self, total_loss: Any) -> Any:
        if not self.active or not self.use_is_weights:
            return total_loss
        w = float(self._current_is_weight)
        if abs(w - 1.0) <= 1e-12:
            return total_loss
        return total_loss * w

    def note_step(
        self,
        cam: Any,
        iteration: int,
        budget_tag: str,
        loss: Any,
        gaussians: Any,
        pipe: Any,
        background: Any,
        model_path: str,
        *,
        effective: bool = True,
    ) -> None:
        uid = _uid_of(cam)
        is_replay = str(budget_tag) == "history"
        loss_val: Optional[float] = None
        if effective and loss is not None:
            try:
                lv = float(loss.detach().item() if hasattr(loss, "detach") else loss)
                if math.isfinite(lv):
                    loss_val = lv
            except Exception:
                loss_val = None

        if effective:
            with self._lock:
                self._last_iter = int(iteration)
                st = self._frame_state.get(uid)
                if st is None:
                    err = loss_val if loss_val is not None else 0.05
                    st = {"updates": 0, "last_iter": int(iteration), "error_ema": err, "credibility": 1.0}
                    self._frame_state[uid] = st
                st["updates"] += 1
                st["last_iter"] = int(iteration)
                if loss_val is not None:
                    st["error_ema"] = 0.3 * loss_val + 0.7 * float(st["error_ema"])
                if is_replay:
                    self._replay_updates[uid] = self._replay_updates.get(uid, 0) + 1
                err_now = float(st["error_ema"])
                cred_now = self._resolve_credibility(cam, uid)
                st["credibility"] = cred_now

            if self.scheduler is not None:
                self.scheduler.note_update(
                    uid, int(iteration), in_replay=is_replay, error_ema=err_now, credibility=cred_now
                )
            elif self.mode == "forgetting_pool" and is_replay:
                inner = self._pool._inner if isinstance(self._pool, SchedPoolFacade) else self._pool
                inner.note_update(
                    uid, int(iteration), error_ema=err_now, credibility=cred_now, in_replay=True
                )

        if self.snapshot_every > 0 and isinstance(self._pool, SchedPoolFacade):
            self._drain_one_snapshot(int(iteration), gaussians, pipe, background, model_path)
        if self._pacer is not None:
            self._pacer.end_step()
            self._pacer.begin_step()

    def _drain_one_snapshot(
        self,
        iteration: int,
        gaussians: Any,
        pipe: Any,
        background: Any,
        model_path: str,
    ) -> None:
        item = self._pool.pop_pending_snapshot()
        if item is None:
            return
        seq, uid, cam, updates_at_leave, in_pool = item
        try:
            metrics = _render_leave_psnr(cam, gaussians, pipe, background, render_fn=self._render_fn)
            if metrics is None:
                return
            rec = _serialize_leave_record(seq, uid, cam, iteration, updates_at_leave, in_pool, metrics)
            self._write_snapshot_row(model_path, rec)
        except Exception:
            self._snapshot_errors += 1

    def _write_snapshot_row(self, model_path: str, rec: Dict[str, Any]) -> None:
        if self._snapshot_handle is None:
            os.makedirs(model_path, exist_ok=True)
            self._snapshot_path = os.path.join(model_path, "sched_b2_leave_snapshots.jsonl")
            self._snapshot_handle = open(self._snapshot_path, "a", encoding="utf-8")
        self._snapshot_handle.write(json.dumps(rec, sort_keys=True) + "\n")
        self._snapshot_handle.flush()
        self._snapshots_written += 1

    def stats(self) -> Dict[str, Any]:
        ev_total, ev_map, dropped = (
            self._pool.eviction_summary()
            if isinstance(self._pool, SchedPoolFacade)
            else (0, {}, 0)
        )
        with self._lock:
            zero_replay = sum(1 for u in ev_map if self._replay_updates.get(u, 0) == 0)
            ev_n = len(ev_map)
            win_uids = (
                self.scheduler.window_uids()
                if self.scheduler is not None
                else list(self._window_uids_last)
            )
            win_updates = [
                int(self._frame_state.get(u, {}).get("updates", 0)) for u in win_uids
            ]
            w_arr = np.asarray(self._is_weights_seen, dtype=np.float64)
            is_summary = (
                {
                    "count": int(w_arr.size),
                    "min": float(np.min(w_arr)),
                    "median": float(np.median(w_arr)),
                    "mean": float(np.mean(w_arr)),
                    "max": float(np.max(w_arr)),
                }
                if w_arr.size > 0
                else {"count": 0}
            )
            win_summary = (
                {
                    "size": len(win_updates),
                    "min_updates": int(min(win_updates)),
                    "p10_updates": float(np.percentile(win_updates, 10)),
                    "median_updates": float(np.median(win_updates)),
                    "max_updates": int(max(win_updates)),
                }
                if win_updates
                else {"size": 0}
            )
            replay_total = int(sum(self._replay_updates.values()))
            replayed_unique = int(sum(1 for v in self._replay_updates.values() if v > 0))

        return {
            "schema": "sched-b2-adapter-stats-v1",
            "mode": self.mode,
            "use_is_weights": self.use_is_weights,
            "u_floor": self.u_floor,
            "p_replay_base": self.p_replay_base,
            "snapshot_every": self.snapshot_every,
            "anchor_slots": self.anchor_slots,
            "evictions_total": int(ev_total),
            "evicted_unique": int(ev_n),
            "evicted_zero_replay_count": int(zero_replay),
            "evicted_zero_replay_rate": (float(zero_replay) / float(ev_n) if ev_n > 0 else None),
            "replay_updates_total": replay_total,
            "replay_updates_effective_total": replay_total,
            "replayed_unique_uids": replayed_unique,
            "terminal_window": win_summary,
            "scheduler": (self.scheduler.stats() if self.scheduler is not None else None),
            "is_weights": is_summary,
            "leave_snapshots": {
                "path": self._snapshot_path,
                "written": int(self._snapshots_written),
                "dropped": int(dropped),
                "errors": int(self._snapshot_errors),
            },
            "step_pacer": (self._pacer.summary() if self._pacer is not None else None),
        }

    def close(self) -> None:
        if self._snapshot_handle is not None:
            self._snapshot_handle.flush()
            self._snapshot_handle.close()
            self._snapshot_handle = None


def build_replay_pool(
    slam_args: Any,
    offline_replay_dir: str = "",
    log: Optional[Callable[..., Any]] = None,
) -> Any:
    """Hook (a): construct replay pool for train_slam.training() in 1 line.

    When ``--sched_b2_mode off`` and ``--sched_b2_snapshot_every 0``, returns
    the exact original ``RepresentativeReplayPool`` (or ``None`` if replay OFF)
    for 100% bit-identical pre-wiring behavior.
    """
    mode = _extract_mode(slam_args)
    hist_on = bool(getattr(slam_args, "history_replay_enabled", False))
    snap_every = max(0, int(getattr(slam_args, "sched_b2_snapshot_every", 0) or 0))
    cap = int(getattr(slam_args, "history_replay_capacity", 32) or 32)

    if mode == "off" and not hist_on:
        return None
    if offline_replay_dir:
        raise SystemExit(
            "--history_replay_enabled / --sched_b2_mode requires the online "
            "CameraProvider (offline replay is not supported)"
        )

    if mode == "off":
        pool = RepresentativeReplayPool(capacity=cap)
        if log is not None:
            log(
                "[B5] representative replay ON capacity=%d probability=%.9f",
                pool.capacity,
                float(getattr(slam_args, "history_replay_probability", 0.3)),
            )
        if snap_every > 0:
            return SchedPoolFacade(pool, mode="off", snapshot_every=snap_every)
        return pool

    anchor_slots = max(0, int(getattr(slam_args, "sched_b2_anchor_slots", 0) or 0))
    inner = ForgettingAwareReplayPool(capacity=cap, mode="forgetting_aware", anchor_slots=anchor_slots)
    facade = SchedPoolFacade(inner, mode=mode, snapshot_every=snap_every)
    if log is not None:
        log(
            "[SCHED-B2] pool ON mode=%s capacity=%d anchor_slots=%d u_floor=%d p_replay_base=%.4f "
            "use_is=%s snapshot_every=%d",
            mode,
            cap,
            anchor_slots,
            int(getattr(slam_args, "sched_b2_u_floor", 6) or 6),
            float(getattr(slam_args, "sched_b2_p_replay_base", 0.35) or 0.35),
            bool(getattr(slam_args, "sched_b2_use_is_weights", False)),
            snap_every,
        )
    return facade


def build_adapter(slam_args: Any, replay_pool: Any) -> Optional[SchedSlamAdapter]:
    """Build adapter when sched_b2_mode != off OR leave snapshots are requested."""
    mode = _extract_mode(slam_args)
    snap_every = max(0, int(getattr(slam_args, "sched_b2_snapshot_every", 0) or 0))
    if mode == "off" and snap_every <= 0:
        return None
    if replay_pool is None:
        return None
    return SchedSlamAdapter(slam_args, replay_pool)


def scale_loss(adapter: Optional[SchedSlamAdapter], total_loss: Any) -> Any:
    if adapter is None:
        return total_loss
    return adapter.scale_loss(total_loss)


def attach_stats(payload: Dict[str, Any], adapter: Optional[SchedSlamAdapter]) -> Dict[str, Any]:
    if adapter is not None:
        payload["sched_b2"] = adapter.stats()
    return payload

