#!/usr/bin/env python3
"""Build the OXF-B1-CPU-FIX isolated runnable working copy and diff patch.

Layers strictly on top of the read-only ``oxf_gate.build_workcopy.build()``
output (derived from frozen ``integration/source/repo``) without touching root
repo files, frozen A6, frozen integration source, or OXF-GATE artifacts.

What this layer adds (strictly opt-in / default OFF, zero new CLI flags):
1. ``CameraProvider``: when BOTH ``oxf_gate_source_continuity`` (``self._oxf_gate``)
   and ``oxford_split_manifest`` (``self._oxford_split``) are active, any frame
   whose resolved split != 'train' (e.g., bypassed official in/out 'test' or
   'unknown') is rejected BEFORE ``_a6_cache_observation`` and BEFORE
   ``_append_accepted_camera`` (never enters ``_a3_queue``, ``_test_cameras``,
   ``_train_cameras``, ``_history``, or ``_replay_pool``).
2. ``PointCloudProvider``: adds optional ``oxford_split_index=None`` (and, when
   ``slam_args.oxf_gate_source_continuity`` and ``slam_args.oxford_split_manifest``
   are both enabled, loads ``Cam0SplitIndex`` automatically). Enforces
   ``cloud_source_gate`` BEFORE ``bootstrap`` / ``extend`` / ``_a4_classify_batch`` /
   ``_a5_attach_matches`` / ``_a4_commit_batch``.

Usage::
    python cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py --write
    python cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py --check
    python cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py --assemble /tmp/b1_wc
"""
import argparse
import difflib
import importlib.util
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
OXF_GATE_DIR = os.path.join(ROOT, 'cross_dataset', 'oxford_spires', 'oxf_gate')
SRC_REPO = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires',
                        'integration', 'source', 'repo')
WORKCOPY = os.path.join(HERE, 'workcopy')
PATCH = os.path.join(HERE, 'oxf_b1_workcopy.patch')


def _load_oxf_gate_builder():
    spec = importlib.util.spec_from_file_location(
        'oxf_gate_build_workcopy',
        os.path.join(OXF_GATE_DIR, 'build_workcopy.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _replace(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise SystemExit('replacement %s: expected 1 occurrence, found %d'
                         % (label, count))
    return text.replace(old, new)


# ── Additions over OXF-GATE (strictly opt-in, default OFF) ──────────────────
GATE_MOD_OLD = """            'nonfinite': 0,
        }
        self.trace = []"""
GATE_MOD_NEW = """            'nonfinite': 0,
            'bypass_rejected': 0,
        }
        self.trace = []"""

GATE_MOD_METHOD_OLD = """    def note_train_admitted(self, center, R, source_ts):"""
GATE_MOD_METHOD_NEW = """    def note_bypass_rejected(self, reason=None):
        \"\"\"Count a non-train/unknown bypass frame rejected at CameraProvider.\"\"\"
        self.stats['bypass_rejected'] = int(self.stats.get('bypass_rejected', 0)) + 1

    def note_train_admitted(self, center, R, source_ts):"""

CAM_BYPASS_OLD = """                if self._oxf_gate is not None:
                    if (self._identity_split is not None
                                or getattr(self, '_oxford_split', None) is not None):
                        split, identity_reason = self._resolve_frame_split(cam)
                if self._oxf_gate is not None and split == 'train':"""
CAM_BYPASS_NEW = """                if self._oxf_gate is not None:
                    if (self._identity_split is not None
                                or getattr(self, '_oxford_split', None) is not None):
                        split, identity_reason = self._resolve_frame_split(cam)
                if (self._oxf_gate is not None
                        and getattr(self, '_oxford_split', None) is not None
                        and split != 'train'):
                    _rej_reason = ('oxford_bypass_test_frame_rejected'
                                   if split == 'test'
                                   else 'identity_' + str(identity_reason))
                    self._oxf_gate.note_bypass_rejected(_rej_reason)
                    emit(flow, 'policy_reject', kf, reason=_rej_reason)
                    self._pair_note(kf, 'rejected', reason=_rej_reason, cam=cam)
                    if self._probe is not None:
                        self._probe.record_drop(_rej_reason, kf)
                    continue
                if self._oxf_gate is not None and split == 'train':"""

PC_INIT_OLD = """        a5_source_filter=None,
        a5_observation_queue=None,
    ):"""
PC_INIT_NEW = """        a5_source_filter=None,
        a5_observation_queue=None,
        oxford_split_index=None,
    ):"""

PC_SPLIT_SETUP_OLD = """        self._a5_source_filter_enabled = bool(a5_source_filter)
        self._a5_observation_queue = a5_observation_queue"""
PC_SPLIT_SETUP_NEW = """        self._a5_source_filter_enabled = bool(a5_source_filter)
        self._a5_observation_queue = a5_observation_queue
        if oxford_split_index is None and slam_args is not None:
            if (bool(getattr(slam_args, 'oxf_gate_source_continuity', False))
                    and str(getattr(slam_args, 'oxford_split_manifest', '') or '')):
                from utils.oxford_source import Cam0SplitIndex as _Cam0SplitIndex
                oxford_split_index = _Cam0SplitIndex.load(
                    str(getattr(slam_args, 'oxford_split_manifest')))
        self._oxford_split_index = oxford_split_index"""

PC_STATS_OLD = """            'loss_gate_skip': 0,      # EMA loss 超阈值导致的跳过数
            'processed': 0,           # 完整走完 bootstrap/extend 路径的数量"""
PC_STATS_NEW = """            'loss_gate_skip': 0,      # EMA loss 超阈值导致的跳过数
            'skipped_oxford_gate': 0, # [OXF-B1-CPU-FIX] opt-in cloud_source_gate 拒收数
            'processed': 0,           # 完整走完 bootstrap/extend 路径的数量"""

PC_HELPER_OLD = """    def _cloud_terminal_seen(self, pc_data):"""
PC_HELPER_NEW = """    def _oxford_cloud_allowed(self, pc_data, *, pre_dequeued=False):
        \"\"\"Opt-in Oxford cloud gate before queue/bootstrap/extend.\"\"\"
        split_idx = getattr(self, '_oxford_split_index', None)
        if split_idx is None:
            return True
        from utils.oxford_source import cloud_source_gate
        ok, reason = cloud_source_gate(pc_data, split_index=split_idx)
        if ok:
            return True
        self._stats['skipped_oxford_gate'] = int(self._stats.get('skipped_oxford_gate', 0)) + 1
        rtag = 'oxford_bypass_' + str(reason)
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        self._emit_cloud_terminal(flow, pc_data, reason=rtag)
        if self._a4_batch_enabled or self._a5_latest_enabled:
            self._a4_note_no_commit(pc_data, rtag)
        if self._a5_latest_enabled:
            self._a5_write_outcome(pc_data, rtag)
        return False

    def _cloud_terminal_seen(self, pc_data):"""

PC_PROC_OLD = """    def _process_cloud(self, pc_data: Dict[str, Any]):
        from utils.tmr_flow import emit
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        if self._cloud_terminal_seen(pc_data):
            return"""
PC_PROC_NEW = """    def _process_cloud(self, pc_data: Dict[str, Any]):
        from utils.tmr_flow import emit
        flow = getattr(getattr(self, 'gaussians', None), '_r4_flow', None)
        if self._cloud_terminal_seen(pc_data):
            return
        if not self._oxford_cloud_allowed(pc_data, pre_dequeued=True):
            return"""

PC_BATCH_OLD = """    def _process_a4_batch(self, batch):
        \"\"\"GS-A4 Q0/F0: merged consumption for the oldest queued clouds.\"\"\"
        from utils.tmr_flow import emit
        wm = self._a4_watermarks
        probe = getattr(self, '_r3_probe', None)"""
PC_BATCH_NEW = """    def _process_a4_batch(self, batch):
        \"\"\"GS-A4 Q0/F0: merged consumption for the oldest queued clouds.\"\"\"
        from utils.tmr_flow import emit
        if getattr(self, '_oxford_split_index', None) is not None:
            batch = [pc for pc in batch if self._oxford_cloud_allowed(pc, pre_dequeued=True)]
            if not batch:
                return
        wm = self._a4_watermarks
        probe = getattr(self, '_r3_probe', None)"""


def build():
    gate_builder = _load_oxf_gate_builder()
    out = gate_builder.build()

    gate_mod = out['scene/oxf_gate_pose_continuity.py']
    gate_mod = _replace(gate_mod, GATE_MOD_OLD, GATE_MOD_NEW, 'gate_mod.stats')
    gate_mod = _replace(gate_mod, GATE_MOD_METHOD_OLD, GATE_MOD_METHOD_NEW, 'gate_mod.method')
    out['scene/oxf_gate_pose_continuity.py'] = gate_mod

    scene = out['scene/__init__.py']
    scene = _replace(scene, CAM_BYPASS_OLD, CAM_BYPASS_NEW, 'scene.cam_bypass')
    scene = _replace(scene, PC_INIT_OLD, PC_INIT_NEW, 'scene.pc_init')
    scene = _replace(scene, PC_SPLIT_SETUP_OLD, PC_SPLIT_SETUP_NEW, 'scene.pc_split_setup')
    scene = _replace(scene, PC_STATS_OLD, PC_STATS_NEW, 'scene.pc_stats')
    scene = _replace(scene, PC_HELPER_OLD, PC_HELPER_NEW, 'scene.pc_helper')
    scene = _replace(scene, PC_PROC_OLD, PC_PROC_NEW, 'scene.pc_proc')
    scene = _replace(scene, PC_BATCH_OLD, PC_BATCH_NEW, 'scene.pc_batch')
    out['scene/__init__.py'] = scene
    return out


def diff(built):
    chunks = []
    for rel in sorted(built):
        src_path = os.path.join(SRC_REPO, rel)
        src = ''
        if os.path.exists(src_path):
            with open(src_path) as fh:
                src = fh.read()
        d = difflib.unified_diff(
            src.splitlines(True), built[rel].splitlines(True),
            fromfile='a/%s' % rel, tofile='b/%s' % rel, n=3)
        chunks.extend(d)
    return ''.join(chunks)


def assemble(dst):
    """Materialise a complete, independent copy of integration repo + B1 layer."""
    target = os.path.abspath(dst)
    src_real = os.path.realpath(SRC_REPO)
    if os.path.lexists(target):
        raise SystemExit('refusing to assemble into an existing path: %s' % target)
    target_real = os.path.realpath(target)
    if (target_real == src_real or
            target_real.startswith(src_real + os.sep) or
            src_real.startswith(target_real + os.sep)):
        raise SystemExit('refusing target inside read-only source: %s' % target)
    if not os.path.isdir(os.path.dirname(target_real)):
        raise SystemExit('target parent does not exist: %s' % os.path.dirname(target_real))

    built = build()
    os.makedirs(target, exist_ok=False)
    for root, dirs, files in os.walk(SRC_REPO):
        dirs[:] = [d for d in dirs if d not in ('__pycache__', '.git')]
        rel_root = os.path.relpath(root, SRC_REPO)
        target_root = target if rel_root == '.' else os.path.join(target, rel_root)
        os.makedirs(target_root, exist_ok=True)
        for name in files:
            if name.endswith(('.pyc', '.pyo')):
                continue
            rel = os.path.normpath(os.path.join(rel_root, name)).replace(os.sep, '/')
            if rel in built:
                continue
            shutil.copy2(os.path.join(root, name), os.path.join(target_root, name))
    for rel, text in built.items():
        path = os.path.join(target, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(text)
    return target


def main(argv=None):
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--write', action='store_true')
    g.add_argument('--check', action='store_true')
    g.add_argument('--assemble', metavar='DIR')
    args = ap.parse_args(argv)

    if args.assemble:
        assemble(args.assemble)
        print('assembled B1 runnable copy:', args.assemble)
        return 0

    built = build()
    patch = diff(built)
    if args.write:
        for rel, text in built.items():
            dst = os.path.join(WORKCOPY, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, 'w') as fh:
                fh.write(text)
        with open(PATCH, 'w') as fh:
            fh.write(patch)
        print('b1 workcopy written: %d files, patch %d bytes' % (len(built), len(patch)))
        return 0

    ok = True
    for rel, text in built.items():
        dst = os.path.join(WORKCOPY, rel)
        if not os.path.exists(dst):
            print('MISSING workcopy file:', dst)
            ok = False
            continue
        with open(dst) as fh:
            if fh.read() != text:
                print('STALE workcopy file:', dst)
                ok = False
    if not os.path.exists(PATCH) or open(PATCH).read() != patch:
        print('MISSING or STALE patch:', PATCH)
        ok = False
    print('b1 workcopy/patch consistent' if ok else 'b1 workcopy/patch NOT consistent')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
