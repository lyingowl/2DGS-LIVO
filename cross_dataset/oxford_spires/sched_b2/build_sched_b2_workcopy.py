#!/usr/bin/env python3
"""Build the SCHED-B2 isolated runnable working copy layered on OXF-FULL-B1-R3.

Layers strictly on top of ``oxf_full_b1_r3/build_b1_r3_workcopy.py`` without
touching frozen ``output/stage_sota/gs_a6/source/repo`` or
``output/cross_dataset/oxford_spires/integration/source/repo``.

Preserves all R3 guarantees (``source_bag_run_id`` isolation, ``oxford_guard.py``,
``b1_leak_watchdog.py``, ``oxf_gate_pose_continuity.py``) and applies the exact
SCHED-B2 adapter hooks from ``docs/arch/sched_b2_landing.md`` onto the workcopy's
``train_slam.py``, plus bundles ``utils/sched_budget.py``,
``utils/sched_slam_adapter.py``, and ``utils/gpu_laptop_emu.py``.
"""
from __future__ import annotations

import argparse
import difflib
import importlib.util
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
R3_BUILDER = os.path.join(
    ROOT, "cross_dataset", "oxford_spires", "oxf_full_b1_r3", "build_b1_r3_workcopy.py"
)
SRC_REPO = os.path.join(
    ROOT, "output", "cross_dataset", "oxford_spires", "integration", "source", "repo"
)
WORKCOPY = os.path.join(HERE, "workcopy")
PATCH = os.path.join(HERE, "sched_b2_workcopy.patch")

BUNDLED_UTILS = (
    "utils/sched_budget.py",
    "utils/sched_slam_adapter.py",
    "utils/gpu_laptop_emu.py",
)


def _load_r3_builder():
    spec = importlib.util.spec_from_file_location("oxf_b1_r3_build_workcopy", R3_BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _replace(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"replacement {label}: expected 1 occurrence, found {count}")
    return text.replace(old, new)


# ── Exact SCHED-B2 patches for R3 train_slam.py (mirroring root train_slam.py) ─
IMPORT_OLD = """from argparse import ArgumentParser, Namespace"""
IMPORT_NEW = """from argparse import ArgumentParser, Namespace
from utils import sched_slam_adapter as _sched_b2"""

BA_ENABLE_OLD = """        self.history_replay_enabled = bool(
            getattr(slam_args, 'history_replay_enabled', False))"""
BA_ENABLE_NEW = """        self.history_replay_enabled = bool(
            getattr(slam_args, 'history_replay_enabled', False)
            or str(getattr(slam_args, 'sched_b2_mode', 'off') or 'off') != 'off')"""

BA_ADAPTER_OLD = """        self._replay_log = None
        self._replay_log_writer = None"""
BA_ADAPTER_NEW = """        self._replay_log = None
        self._replay_log_writer = None
        self._sched_adapter = _sched_b2.build_adapter(slam_args, replay_pool)"""

BA_CAM_OLD = """    def history_replay_camera(self, draw):
        \"\"\"Sample one pool member on a non-empty hit; otherwise return None.\"\"\"
        if not self.history_replay_enabled or draw is None:
            return None
        if not draw['hit'] or draw['pool_size'] <= 0:
            return None
        cam, index, size = self._replay_pool.sample_meta(draw['u'])
        draw['sample_index'] = index
        draw['sample_pool_size'] = size
        if cam is not None:
            self._replay_stats['selected'] += 1
        return cam

    def note_history_replay(self, iteration, cam, budget_tag, draw,
                            camera_provider):
        \"\"\"Per-selection audit row; no decision or RNG has any side effect.\"\"\"
        if not self.history_replay_enabled or draw is None:
            return
        window_uids = {self._uid(c)
                       for c in camera_provider.get_train_priority_cameras()}"""

BA_CAM_NEW = """    def history_replay_camera(self, draw, iteration=None):
        \"\"\"Sample one pool member on a non-empty hit; otherwise return None.\"\"\"
        if not self.history_replay_enabled or draw is None:
            return None
        if not draw['hit'] or draw['pool_size'] <= 0:
            if self._sched_adapter is not None:
                self._sched_adapter.note_pool_sample(None)
            return None
        _kw = {'iteration': iteration} if (self._sched_adapter is not None and self._sched_adapter.active) else {}
        cam, index, size = self._replay_pool.sample_meta(draw['u'], **_kw)
        draw['sample_index'] = index
        draw['sample_pool_size'] = size
        if cam is not None:
            self._replay_stats['selected'] += 1
        if self._sched_adapter is not None:
            self._sched_adapter.note_pool_sample(cam)
        return cam

    def note_history_replay(self, iteration, cam, budget_tag, draw,
                            camera_provider):
        \"\"\"Per-selection audit row; no decision or RNG has any side effect.\"\"\"
        if not self.history_replay_enabled or draw is None:
            return
        window_uids = {self._uid(c)
                       for c in camera_provider.get_train_priority_cameras()}
        if self._sched_adapter is not None:
            self._sched_adapter.note_window_uids(window_uids)"""

BA_STATS_OLD = """    def history_replay_stats(self):
        if not self.history_replay_enabled:
            return None
        return dict(selection=dict(self._replay_stats),
                    pool=self._replay_pool.stats(),
                    probability=self.history_replay_probability,
                    seed=dict(global_seed=self._replay_seed,
                              p_stream=self._replay_seed,
                              u_stream=self._replay_seed + 1),
                    log_path=self._replay_log_path)

    def close_history_replay_log(self):
        if self._replay_log is not None:
            self._replay_log.close()
            self._replay_log = None"""

BA_STATS_NEW = """    def history_replay_stats(self):
        if not self.history_replay_enabled:
            return None
        return _sched_b2.attach_stats(dict(
            selection=dict(self._replay_stats), pool=self._replay_pool.stats(),
            probability=self.history_replay_probability,
            seed=dict(global_seed=self._replay_seed,
                      p_stream=self._replay_seed, u_stream=self._replay_seed + 1),
            log_path=self._replay_log_path), self._sched_adapter)

    def close_history_replay_log(self):
        if self._replay_log is not None:
            self._replay_log.close()
            self._replay_log = None
        if self._sched_adapter is not None:
            self._sched_adapter.close()"""

CHOOSE_OLD = """    _replay_draw = budget_allocator.history_replay_draw()
    _replay_cam = budget_allocator.history_replay_camera(_replay_draw)"""
CHOOSE_NEW = """    if budget_allocator._sched_adapter is not None and budget_allocator._sched_adapter.active:
        _sched_pick = budget_allocator._sched_adapter.choose_camera(
            budget_allocator, camera_provider, viewpoint_stack, mixed_batch_step, iteration, _take_stack_camera)
        if _sched_pick is not None:
            return _sched_pick
    _replay_draw = budget_allocator.history_replay_draw()
    _replay_cam = budget_allocator.history_replay_camera(_replay_draw, iteration=iteration)"""

POOL_INIT_OLD = """    _replay_pool = None
    if bool(getattr(slam_args, 'history_replay_enabled', False)):
        if offline_replay_dir:
            raise SystemExit('--history_replay_enabled requires the online '
                             'CameraProvider (offline replay is not supported)')
        from scene.representative_replay import RepresentativeReplayPool
        _replay_pool = RepresentativeReplayPool(
            capacity=int(getattr(slam_args, 'history_replay_capacity', 32)))
        rospy.loginfo('[B5] representative replay ON capacity=%d probability=%.9f',
                      _replay_pool.capacity,
                      float(getattr(slam_args,
                                    'history_replay_probability', 0.3)))"""
POOL_INIT_NEW = """    _replay_pool = _sched_b2.build_replay_pool(slam_args, offline_replay_dir, log=rospy.loginfo)"""

BWD_OLD = """                total_loss.backward()"""
BWD_NEW = """                _sched_b2.scale_loss(budget_allocator._sched_adapter, total_loss).backward()"""

STEP_OLD = """                        budget_allocator.note_effective_completion(viewpoint_cam)
                gaussians.optimizer.zero_grad(set_to_none=True)"""
STEP_NEW = """                        budget_allocator.note_effective_completion(viewpoint_cam)
                gaussians.optimizer.zero_grad(set_to_none=True)
                if budget_allocator._sched_adapter is not None:
                    budget_allocator._sched_adapter.note_step(viewpoint_cam, iteration, _budget_tag, loss, gaussians, pipe, background, dataset.model_path, effective=(True if r4_flow is None else (_r4_completion_event is not None and _r4_completion_event.get('stage') == 'optimizer_completed')))"""

CLI_OLD = """    parser.add_argument('--history_replay_log', default='',
                        help='GS-B5 optional per-selection CSV audit path.')"""
CLI_NEW = """    parser.add_argument('--history_replay_log', default='',
                        help='GS-B5 optional per-selection CSV audit path.')
    parser.add_argument('--sched_b2_mode', choices=['off', 'forgetting_pool', 'three_tier'], default='off',
                        help='[SCHED-B2, experimental] Keyframe scheduling mode (default off preserves GS-B5/B1).')
    parser.add_argument('--sched_b2_use_is_weights', action='store_true', default=False,
                        help='[SCHED-B2, experimental] Scale training loss by clipped importance-sampling weight w_is.')
    parser.add_argument('--sched_b2_u_floor', type=int, default=6,
                        help='[SCHED-B2, experimental] Tier-1 per-keyframe update floor before Tier-2/3.')
    parser.add_argument('--sched_b2_p_replay_base', type=float, default=0.35,
                        help='[SCHED-B2, experimental] Base Tier-3 replay probability when window is healthy.')
    parser.add_argument('--sched_b2_snapshot_every', type=int, default=0,
                        help='[SCHED-B2, experimental] Record leave-window PSNR_leave every N evictions (0 disables).')
    parser.add_argument('--sched_b2_anchor_slots', type=int, default=0,
                        help='[SCHED-B2-R2, experimental] Protected spatial anchor slots inside replay capacity (0=off).')"""


def build():
    r3_builder = _load_r3_builder()
    out = r3_builder.build()
    train = out["train_slam.py"]
    for label, old, new in (
        ("import", IMPORT_OLD, IMPORT_NEW),
        ("ba_enable", BA_ENABLE_OLD, BA_ENABLE_NEW),
        ("ba_adapter", BA_ADAPTER_OLD, BA_ADAPTER_NEW),
        ("ba_cam", BA_CAM_OLD, BA_CAM_NEW),
        ("ba_stats", BA_STATS_OLD, BA_STATS_NEW),
        ("choose", CHOOSE_OLD, CHOOSE_NEW),
        ("pool_init", POOL_INIT_OLD, POOL_INIT_NEW),
        ("backward", BWD_OLD, BWD_NEW),
        ("note_step", STEP_OLD, STEP_NEW),
        ("cli", CLI_OLD, CLI_NEW),
    ):
        train = _replace(train, old, new, label)
    out["train_slam.py"] = train

    for rel in BUNDLED_UTILS:
        src_p = os.path.join(ROOT, rel)
        with open(src_p, encoding="utf-8") as fh:
            out[rel] = fh.read()
    return out


def diff(built):
    chunks = []
    for rel in sorted(built):
        src_path = os.path.join(SRC_REPO, rel)
        src = ""
        if os.path.exists(src_path):
            with open(src_path, encoding="utf-8") as fh:
                src = fh.read()
        chunks.extend(
            difflib.unified_diff(
                src.splitlines(True),
                built[rel].splitlines(True),
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
                n=3,
            )
        )
    return "".join(chunks)


def assemble(dst: str) -> str:
    target = os.path.abspath(dst)
    src_real = os.path.realpath(SRC_REPO)
    if os.path.lexists(target):
        raise SystemExit(f"refusing to assemble into existing path: {target}")
    target_real = os.path.realpath(target)
    if (
        target_real == src_real
        or target_real.startswith(src_real + os.sep)
        or src_real.startswith(target_real + os.sep)
    ):
        raise SystemExit(f"refusing target inside read-only source: {target}")
    if not os.path.isdir(os.path.dirname(target_real)):
        raise SystemExit(f"target parent does not exist: {os.path.dirname(target_real)}")

    built = build()
    os.makedirs(target, exist_ok=False)
    for root, dirs, files in os.walk(SRC_REPO):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
        rel_root = os.path.relpath(root, SRC_REPO)
        target_root = target if rel_root == "." else os.path.join(target, rel_root)
        os.makedirs(target_root, exist_ok=True)
        for name in files:
            if name.endswith((".pyc", ".pyo")):
                continue
            rel = os.path.normpath(os.path.join(rel_root, name)).replace(os.sep, "/")
            if rel in built:
                continue
            shutil.copy2(os.path.join(root, name), os.path.join(target_root, name))
    for rel, text in built.items():
        path = os.path.join(target, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--assemble", metavar="DIR")
    args = ap.parse_args(argv)

    if args.assemble:
        assemble(args.assemble)
        print("assembled SCHED-B2 runnable copy:", args.assemble)
        return 0

    built = build()
    patch = diff(built)
    if args.write:
        for rel, text in built.items():
            dst = os.path.join(WORKCOPY, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "w", encoding="utf-8") as fh:
                fh.write(text)
        with open(PATCH, "w", encoding="utf-8") as fh:
            fh.write(patch)
        print(f"sched_b2 workcopy written: {len(built)} files, patch {len(patch)} bytes")
        return 0

    ok = True
    for rel, text in built.items():
        dst = os.path.join(WORKCOPY, rel)
        if not os.path.exists(dst) or open(dst, encoding="utf-8").read() != text:
            print("MISSING or STALE workcopy file:", dst)
            ok = False
    if not os.path.exists(PATCH) or open(PATCH, encoding="utf-8").read() != patch:
        print("MISSING or STALE patch:", PATCH)
        ok = False
    print("sched_b2 workcopy/patch consistent" if ok else "sched_b2 workcopy/patch NOT consistent")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
