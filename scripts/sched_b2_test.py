#!/usr/bin/env python3
"""SCHED-B2 pure CPU parity, adapter, and code-health test suite.

Zero CUDA / ROS initialization (forces CUDA_VISIBLE_DEVICES="").
Verifies before any GPU launch:
  1. --sched_b2_mode off bit-equivalence with RepresentativeReplayPool and BudgetAllocator.
  2. ForgettingAwareReplayPool & ThreeTierBudgetScheduler adapter integration
     (eviction metadata propagation, Tier-1 u_floor starvation protection,
      Tier-3 priority rotation, zero-replay reduction).
  3. Clipped importance-sampling (IS) loss scaling (--sched_b2_use_is_weights ON vs OFF).
  4. Leave-window PSNR_leave snapshot hook (--sched_b2_snapshot_every) identically
     exercised in both mode='off' (Arm B0) and mode='three_tier' (Arm B1) without
     perturbing RNG/selection or leaking test frames.
  5. AST check: every function in utils/sched_slam_adapter.py is <= 150 lines,
     and train_slam.py exposes all 5 [SCHED-B2, experimental] default-OFF flags.
"""
from __future__ import annotations

import ast
import json
import math
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ["CUDA_VISIBLE_DEVICES"] = ""

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
_ROS_DIST = "/opt/ros/noetic/lib/python3/dist-packages"
if os.path.isdir(_ROS_DIST) and _ROS_DIST not in sys.path:
    sys.path.append(_ROS_DIST)
try:
    import scene as _scene_check  # noqa: F401
except ModuleNotFoundError:
    import types as _types
    _scene_pkg = _types.ModuleType("scene")
    _scene_pkg.__path__ = [str(ROOT / "scene")]
    sys.modules["scene"] = _scene_pkg

import numpy as np
import torch

from scene.representative_replay import RepresentativeReplayPool
from utils import sched_slam_adapter as adapter_mod


class _DummyCam:
    def __init__(self, uid: int, x: float, theta: float = 0.0, ts: float = 0.0):
        c, s = math.cos(theta), math.sin(theta)
        self.frame_uid = int(uid)
        self.uid = int(uid)
        self.header_ts = float(ts)
        self.ts = float(ts)
        self.R = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        self.T = -self.R.T @ np.array([x, 0.0, 0.0], dtype=np.float64)
        self.image_width = 16
        self.image_height = 12
        self.FoVx = 1.0
        self.FoVy = 0.8
        self.oxford_source_uid = f"cam0:{1710256665.0 + ts:.9f}"
        self.image_md5 = f"{uid:032x}"
        self.image_name = f"kf_{uid:04d}"
        # Deterministic per-frame RGB image on CPU
        val = ((uid % 17) + 1) / 20.0
        self.original_image = torch.full((3, 12, 16), val, dtype=torch.float32)


class _DummyProvider:
    def __init__(self, window_size: int = 8, replay_pool=None):
        self.window_size = int(window_size)
        self._window = []
        self._replay_pool = replay_pool

    def admit(self, cam: _DummyCam):
        evicted = None
        if len(self._window) >= self.window_size:
            evicted = self._window.pop(0)
        self._window.append(cam)
        if evicted is not None and self._replay_pool is not None:
            self._replay_pool.offer(evicted)
        return evicted

    def get_train_priority_cameras(self):
        return list(self._window)


class _DummyBudgetAllocator:
    """Minimal pure-CPU replica of train_slam.BudgetAllocator for parity testing."""

    def __init__(self, slam_args, replay_pool):
        from random import Random

        mode = str(getattr(slam_args, "sched_b2_mode", "off") or "off")
        self.history_replay_enabled = bool(
            getattr(slam_args, "history_replay_enabled", False) or mode != "off"
        )
        self.history_replay_probability = float(
            getattr(slam_args, "history_replay_probability", 0.3)
        )
        self._replay_pool = replay_pool
        seed = int(getattr(slam_args, "seed", 0) or 0)
        self._replay_p_rng = Random(seed) if self.history_replay_enabled else None
        self._replay_u_rng = Random(seed + 1) if self.history_replay_enabled else None
        self._replay_stats = dict(draws=0, hits=0, pool_empty=0, selected=0, original_outside_window=0)
        self._sched_adapter = adapter_mod.build_adapter(slam_args, replay_pool)

    def history_replay_draw(self):
        if not self.history_replay_enabled:
            return None
        p_draw = self._replay_p_rng.random()
        u_draw = self._replay_u_rng.random()
        pool_size = int(self._replay_pool.size())
        hit = bool(p_draw < self.history_replay_probability)
        self._replay_stats["draws"] += 1
        if hit:
            self._replay_stats["hits"] += 1
            if pool_size == 0:
                self._replay_stats["pool_empty"] += 1
        return dict(
            p=p_draw, u=u_draw, hit=hit, pool_size=pool_size,
            pool_empty=bool(hit and pool_size == 0),
            sample_index=None, sample_pool_size=None,
        )

    def history_replay_camera(self, draw, iteration=None):
        if not self.history_replay_enabled or draw is None:
            return None
        if not draw["hit"] or draw["pool_size"] <= 0:
            if self._sched_adapter is not None:
                self._sched_adapter.note_pool_sample(None)
            return None
        kw = {"iteration": iteration} if (self._sched_adapter is not None and self._sched_adapter.active) else {}
        cam, idx, size = self._replay_pool.sample_meta(draw["u"], **kw)
        draw["sample_index"] = idx
        draw["sample_pool_size"] = size
        if cam is not None:
            self._replay_stats["selected"] += 1
        if self._sched_adapter is not None:
            self._sched_adapter.note_pool_sample(cam)
        return cam


def _take_stack(stack, cam):
    uid = cam.frame_uid
    for i, c in enumerate(stack):
        if c.frame_uid == uid:
            stack.pop(i)
            break
    return cam


def _fake_render(camera, gaussians, pipe, background):
    # Deterministic rendered RGB offset by 0.05 from camera's gt image -> known PSNR ~26.02 dB
    pred = (camera.original_image + 0.05).clamp(0.0, 1.0)
    return {"render": pred}


def test_mode_off_bit_exact_parity():
    """Test 1: --sched_b2_mode off is bit-identical to RepresentativeReplayPool / BudgetAllocator."""
    args_off = SimpleNamespace(
        sched_b2_mode="off",
        sched_b2_use_is_weights=False,
        sched_b2_u_floor=6,
        sched_b2_p_replay_base=0.35,
        sched_b2_snapshot_every=0,
        history_replay_enabled=True,
        history_replay_capacity=8,
        history_replay_probability=0.3,
        seed=1,
    )
    pool_adapter = adapter_mod.build_replay_pool(args_off)
    assert isinstance(pool_adapter, RepresentativeReplayPool), "mode=off snap=0 must return plain RepresentativeReplayPool"
    ba_adapter = _DummyBudgetAllocator(args_off, pool_adapter)
    assert ba_adapter._sched_adapter is None, "mode=off snap=0 must allocate no adapter"

    # Reference pre-wiring pool & RNGs
    pool_ref = RepresentativeReplayPool(capacity=8)
    ba_ref = _DummyBudgetAllocator(args_off, pool_ref)

    # Also test mode=off WITH snapshot_every=1 (Arm B0): selection/eviction must STILL be bit-identical!
    args_b0 = SimpleNamespace(**vars(args_off))
    args_b0.sched_b2_snapshot_every = 1
    pool_b0 = adapter_mod.build_replay_pool(args_b0)
    ba_b0 = _DummyBudgetAllocator(args_b0, pool_b0)
    assert ba_b0._sched_adapter is not None and not ba_b0._sched_adapter.active

    cams = [_DummyCam(i, x=0.5 * i + 0.05 * (i % 3), theta=0.1 * i, ts=float(i)) for i in range(40)]
    for cam in cams[:20]:
        r1 = pool_ref.offer(cam)
        r2 = pool_adapter.offer(cam)
        r3 = pool_b0.offer(cam)
        assert r1 == r2 == r3, f"offer mismatch: {r1} vs {r2} vs {r3}"

    for it in range(1, 201):
        if it % 10 == 0 and (20 + it // 10 - 1) < len(cams):
            c = cams[20 + it // 10 - 1]
            assert pool_ref.offer(c) == pool_adapter.offer(c) == pool_b0.offer(c)
        d1 = ba_ref.history_replay_draw()
        d2 = ba_adapter.history_replay_draw()
        d3 = ba_b0.history_replay_draw()
        assert d1 == d2 == d3
        c1 = ba_ref.history_replay_camera(d1, iteration=it)
        c2 = ba_adapter.history_replay_camera(d2, iteration=it)
        c3 = ba_b0.history_replay_camera(d3, iteration=it)
        u1 = c1.frame_uid if c1 else None
        u2 = c2.frame_uid if c2 else None
        u3 = c3.frame_uid if c3 else None
        assert u1 == u2 == u3, f"iter {it}: uid mismatch {u1} vs {u2} vs {u3}"
        # Loss scaling must be a pure identity passthrough in mode=off
        t = torch.tensor(0.25, requires_grad=True)
        assert adapter_mod.scale_loss(ba_adapter._sched_adapter, t) is t
        assert adapter_mod.scale_loss(ba_b0._sched_adapter, t) is t

    assert pool_ref.uids() == pool_adapter.uids() == pool_b0.uids()
    assert pool_ref.stats() == pool_adapter.stats() == pool_b0.stats()

    # Also test mode=off AND history_replay_enabled=False -> returns None
    args_none = SimpleNamespace(**vars(args_off))
    args_none.history_replay_enabled = False
    assert adapter_mod.build_replay_pool(args_none) is None


def test_three_tier_adapter_and_is_weights():
    """Test 2 & 3: three_tier enforces u_floor, rotates replay pool, and applies clipped IS weights."""
    args_b1 = SimpleNamespace(
        sched_b2_mode="three_tier",
        sched_b2_use_is_weights=True,
        sched_b2_u_floor=6,
        sched_b2_p_replay_base=0.35,
        sched_b2_snapshot_every=1,
        history_replay_enabled=False,  # must auto-enable when sched_b2_mode != off
        history_replay_capacity=8,
        history_replay_probability=0.3,
        seed=1,
    )
    pool = adapter_mod.build_replay_pool(args_b1)
    ba = _DummyBudgetAllocator(args_b1, pool)
    ba._sched_adapter._render_fn = _fake_render
    prov = _DummyProvider(window_size=8, replay_pool=pool)

    with tempfile.TemporaryDirectory() as tmpdir:
        next_uid = 0
        # Admit initial 8 frames
        for _ in range(8):
            prov.admit(_DummyCam(next_uid, x=0.4 * next_uid, theta=0.05 * next_uid, ts=float(next_uid)))
            next_uid += 1

        stack = []
        is_weights_seen = []
        for it in range(1, 661):
            if it >= 60 and it % 20 == 0 and next_uid < 30:
                prov.admit(_DummyCam(next_uid, x=0.4 * next_uid, theta=0.05 * next_uid, ts=float(next_uid)))
                next_uid += 1
            pick = ba._sched_adapter.choose_camera(ba, prov, stack, 0, it, _take_stack)
            assert pick is not None
            cam, btag, _, draw = pick
            loss = torch.tensor(0.08 + 0.01 * (cam.frame_uid % 5), requires_grad=True)
            scaled = adapter_mod.scale_loss(ba._sched_adapter, loss)
            w_eff = float((scaled / loss).item())
            assert 0.25 - 1e-6 <= w_eff <= 2.50 + 1e-6, f"IS weight out of bounds: {w_eff}"
            is_weights_seen.append(w_eff)
            ba._sched_adapter.note_step(
                cam, it, btag, loss, None, None, None, tmpdir, effective=True
            )

        st = ba._sched_adapter.stats()
        ba._sched_adapter.close()

        assert st["mode"] == "three_tier"
        assert st["evictions_total"] == 22  # 30 admitted - 8 window = 22 evicted
        assert st["replay_updates_total"] > 50
        assert st["terminal_window"]["min_updates"] >= 6, f"u_floor violated: {st['terminal_window']}"
        assert st["scheduler"]["tier_counts"]["tier1_urgent"] > 0
        assert st["scheduler"]["tier_counts"]["tier1_floor"] > 0
        assert st["scheduler"]["tier_counts"]["tier2_window"] > 0
        assert st["scheduler"]["tier_counts"]["tier3_replay"] > 0
        assert any(abs(w - 1.0) > 1e-4 for w in is_weights_seen), "IS weights never varied from 1.0"

        # Verify leave-window snapshots were recorded cleanly
        snap_path = Path(tmpdir) / "sched_b2_leave_snapshots.jsonl"
        assert snap_path.is_file()
        rows = [json.loads(line) for line in snap_path.read_text().splitlines() if line.strip()]
        assert len(rows) == 22, f"expected 22 leave snapshots, got {len(rows)}"
        expected_psnr = 10.0 * math.log10(1.0 / (0.05 ** 2))
        for r in rows:
            assert abs(r["psnr_leave"] - expected_psnr) < 1e-2, f"bad psnr_leave: {r}"
            assert r["updates_at_leave"] >= 6, f"evicted frame starved before leave: {r}"
            assert len(r["R"]) == 3 and len(r["T"]) == 3


def test_forgetting_pool_mode_no_double_draw():
    """Test 4: forgetting_pool mode advances RNG once per step and tracks IS weights."""
    args_fp = SimpleNamespace(
        sched_b2_mode="forgetting_pool",
        sched_b2_use_is_weights=True,
        sched_b2_u_floor=6,
        sched_b2_p_replay_base=0.35,
        sched_b2_snapshot_every=2,
        history_replay_enabled=True,
        history_replay_capacity=6,
        history_replay_probability=0.4,
        seed=7,
    )
    pool = adapter_mod.build_replay_pool(args_fp)
    ba = _DummyBudgetAllocator(args_fp, pool)
    ba._sched_adapter._render_fn = _fake_render
    prov = _DummyProvider(window_size=4, replay_pool=pool)
    for i in range(12):
        prov.admit(_DummyCam(i, x=0.6 * i, ts=float(i)))

    # choose_camera must return None in forgetting_pool mode (no double RNG draw)
    assert ba._sched_adapter.choose_camera(ba, prov, [], 0, 1, _take_stack) is None
    with tempfile.TemporaryDirectory() as tmpdir:
        hits = 0
        for it in range(1, 51):
            d = ba.history_replay_draw()
            cam = ba.history_replay_camera(d, iteration=it)
            if cam is not None:
                hits += 1
                ba._sched_adapter.note_step(cam, it, "history", 0.05, None, None, None, tmpdir, effective=True)
        assert hits > 0
        assert ba._replay_stats["draws"] == 50
        st = ba._sched_adapter.stats()
        ba._sched_adapter.close()
        assert st["leave_snapshots"]["written"] == 4  # 8 evictions / snapshot_every=2


def test_b0_leave_snapshot_parity():
    """Test 5: Arm B0 (mode='off', snapshot_every=1) writes valid PSNR_leave JSONL."""
    args_b0 = SimpleNamespace(
        sched_b2_mode="off",
        sched_b2_use_is_weights=False,
        sched_b2_u_floor=6,
        sched_b2_p_replay_base=0.35,
        sched_b2_snapshot_every=1,
        history_replay_enabled=True,
        history_replay_capacity=4,
        history_replay_probability=0.3,
        seed=1,
    )
    pool = adapter_mod.build_replay_pool(args_b0)
    ba = _DummyBudgetAllocator(args_b0, pool)
    ba._sched_adapter._render_fn = _fake_render
    prov = _DummyProvider(window_size=4, replay_pool=pool)
    with tempfile.TemporaryDirectory() as tmpdir:
        for i in range(10):
            prov.admit(_DummyCam(i, x=0.5 * i, ts=float(i)))
            ba._sched_adapter.note_step(prov._window[-1], i + 1, "", 0.1, None, None, None, tmpdir, effective=True)
        st = ba._sched_adapter.stats()
        ba._sched_adapter.close()
        assert st["evictions_total"] == 6
        assert st["leave_snapshots"]["written"] == 6
        assert st["leave_snapshots"]["errors"] == 0


def test_ast_and_cli_flags_health():
    """Test 6: AST <= 150 lines/fn on adapter and 5 [SCHED-B2, experimental] flags in train_slam.py."""
    adapter_path = ROOT / "utils" / "sched_slam_adapter.py"
    tree = ast.parse(adapter_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            n_lines = node.end_lineno - node.lineno + 1
            assert n_lines <= 150, f"{node.name} has {n_lines} lines (> 150 cap)"

    train_src = (ROOT / "train_slam.py").read_text(encoding="utf-8")
    expected_flags = [
        ("--sched_b2_mode", "[SCHED-B2, experimental]"),
        ("--sched_b2_use_is_weights", "[SCHED-B2, experimental]"),
        ("--sched_b2_u_floor", "[SCHED-B2, experimental]"),
        ("--sched_b2_p_replay_base", "[SCHED-B2, experimental]"),
        ("--sched_b2_snapshot_every", "[SCHED-B2, experimental]"),
        ("--sched_b2_anchor_slots", "[SCHED-B2-R2, experimental]"),
    ]
    for flag, tag in expected_flags:
        idx = train_src.find(flag)
        assert idx != -1, f"missing CLI flag {flag} in train_slam.py"
        snippet = train_src[idx : idx + 280]
        assert tag in snippet, f"flag {flag} missing {tag} tag"

    assert not torch.cuda.is_initialized(), "CUDA must not be initialized in pure-CPU test"


def test_dual_subpool_anchor_reserve():
    """Test 6: anchor_slots=0 parity & anchor_slots=24 spatial anchor protection + <5% zero-replay."""
    from utils.sched_budget import ForgettingAwareReplayPool

    cams = [_DummyCam(i, x=0.6 * i + 0.05 * (i % 3), theta=0.05 * i, ts=float(i)) for i in range(60)]
    p_zero = ForgettingAwareReplayPool(capacity=32, mode="forgetting_aware", anchor_slots=0)
    p_orig = ForgettingAwareReplayPool(capacity=32, mode="forgetting_aware")
    for c in cams:
        assert p_zero.offer(c) == p_orig.offer(c)
    assert p_zero.uids() == p_orig.uids()

    args_b2b = SimpleNamespace(
        sched_b2_mode="three_tier",
        sched_b2_use_is_weights=False,
        sched_b2_u_floor=6,
        sched_b2_p_replay_base=0.35,
        sched_b2_snapshot_every=0,
        sched_b2_anchor_slots=24,
        history_replay_enabled=False,
        history_replay_capacity=32,
        history_replay_probability=0.35,
        seed=1,
    )
    pool = adapter_mod.build_replay_pool(args_b2b)
    ba = _DummyBudgetAllocator(args_b2b, pool)
    prov = _DummyProvider(window_size=8, replay_pool=pool)
    next_uid = 0
    for _ in range(8):
        prov.admit(cams[next_uid])
        next_uid += 1
    stack = []
    for it in range(1, 2201):
        if it >= 40 and it % 35 == 0 and next_uid < len(cams):
            prov.admit(cams[next_uid])
            next_uid += 1
        pick = ba._sched_adapter.choose_camera(ba, prov, stack, 0, it, _take_stack)
        assert pick is not None
        cam, btag, _, _ = pick
        # IS weights OFF must pass loss unchanged
        t = torch.tensor(0.12, requires_grad=True)
        assert adapter_mod.scale_loss(ba._sched_adapter, t) is t
        ba._sched_adapter.note_step(cam, it, btag, t, None, None, None, "", effective=True)

    st = ba._sched_adapter.stats()
    assert st["anchor_slots"] == 24
    assert st["replay_updates_effective_total"] == st["replay_updates_total"]
    assert pool.size() == 32
    assert st["evictions_total"] == len(cams) - 8
    assert st["evicted_zero_replay_rate"] < 0.05, f"zero-replay rate too high: {st['evicted_zero_replay_rate']}"
    assert st["terminal_window"]["min_updates"] >= 6
    # Early spatial anchor (uid < 15) must remain protected in pool
    assert any(u < 15 for u in pool.uids()), f"no early anchors retained: {sorted(pool.uids())}"


def main() -> int:
    tests = [
        test_mode_off_bit_exact_parity,
        test_three_tier_adapter_and_is_weights,
        test_forgetting_pool_mode_no_double_draw,
        test_b0_leave_snapshot_parity,
        test_ast_and_cli_flags_health,
        test_dual_subpool_anchor_reserve,
    ]
    for fn in tests:
        fn()
        print(f"[PASS] {fn.__name__}")
    print(f"SCHED-B2 CPU tests: {len(tests)}/{len(tests)} PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
