#!/usr/bin/env python3
"""Build the OXF-FULL-B1-R3 isolated runnable working copy and diff patch.

Layers strictly on top of the read-only ``oxf_full_b1.build_b1_workcopy.build()``
output (which itself layers on ``oxf_gate`` and frozen ``integration/source/repo``)
without touching root core files, frozen A6, integration source, reviewed
OXF-B1-CPU-FIX workcopy, or any prior run directory.

What this R3 layer adds (Python interface only, zero new CLI flags, 0 net lines
added to ``train_slam.py`` / ``training()``):
1. ``utils/causal_replay.py``:
   - Adds optional ``source_bag_run_id=None`` to ``CausalReplayBridge.__init__``.
   - When omitted (``None``), ``_provenance()['bag_run_id']`` falls back to
     ``self.run_id or None`` (exact legacy equivalence).
   - When provided, validates it is a non-empty string (fail-closed; never
     falls back to ``run_id`` or emits ``None`` to bypass R3) and uses it ONLY
     for ``_provenance()['bag_run_id']``, leaving ``self.run_id``, READY marker
     ``run_id``, and R4 occurrence IDs unchanged.
   - Adds ``resolve_release_plan_source_bag_run_id(release_plan, r3_probe=None)``
     which preserves legacy release plans that omit ``source_bag_run_id``, fails
     closed if an explicit ``source_bag_run_id`` is empty/whitespace/null, and
     enforces an exact match against ``r3_probe.ledger.bag_run_id`` when R3 is
     active (refusing ``None`` relaxation of R3).
2. ``train_slam.py``:
   - Passes ``source_bag_run_id=resolve_release_plan_source_bag_run_id(_release_plan, r3_probe)``
     into ``CausalReplayBridge(...)`` while keeping ``run_id`` as the training
     run's own ID.

Usage::
    python cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py --write
    python cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py --check
    python cross_dataset/oxford_spires/oxf_full_b1_r3/build_b1_r3_workcopy.py --assemble /tmp/b1_r3_wc
"""
import argparse
import difflib
import importlib.util
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
B1_BUILDER = os.path.join(
    ROOT, 'cross_dataset', 'oxford_spires', 'oxf_full_b1', 'build_b1_workcopy.py')
SRC_REPO = os.path.join(
    ROOT, 'output', 'cross_dataset', 'oxford_spires',
    'integration', 'source', 'repo')
WORKCOPY = os.path.join(HERE, 'workcopy')
PATCH = os.path.join(HERE, 'oxf_b1_r3_workcopy.patch')


def _load_b1_builder():
    spec = importlib.util.spec_from_file_location('oxf_b1_build_workcopy', B1_BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _replace(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise SystemExit(
            'replacement %s: expected 1 occurrence, found %d' % (label, count))
    return text.replace(old, new)


# ── utils/causal_replay.py ──────────────────────────────────────────────────
REPLAY_INIT_OLD = """    def __init__(self, replay_dir, split_index, keyframe_queue,
                 pointcloud_queue, speed=1.0, max_events=0,
                 max_source_sec=0.0, bootstrap_pause=False,
                 ready_path=None, run_id='', bootstrap_timeout_sec=300.0,
                 source_first=None, flow=None):"""
REPLAY_INIT_NEW = """    def __init__(self, replay_dir, split_index, keyframe_queue,
                 pointcloud_queue, speed=1.0, max_events=0,
                 max_source_sec=0.0, bootstrap_pause=False,
                 ready_path=None, run_id='', bootstrap_timeout_sec=300.0,
                 source_first=None, flow=None, source_bag_run_id=None):"""

REPLAY_RUN_ID_OLD = """        self.run_id = str(run_id or '')"""
REPLAY_RUN_ID_NEW = """        self.run_id = str(run_id or '')
        if source_bag_run_id is None:
            self.source_bag_run_id = self.run_id or None
        else:
            if (not isinstance(source_bag_run_id, str)
                    or not source_bag_run_id.strip()
                    or source_bag_run_id != source_bag_run_id.strip()):
                raise CausalReplayError(
                    'source_bag_run_id must be a non-empty string without surrounding whitespace')
            self.source_bag_run_id = source_bag_run_id"""

REPLAY_PROV_OLD = """            'bag_run_id': self.run_id or None,"""
REPLAY_PROV_NEW = """            'bag_run_id': self.source_bag_run_id,"""

REPLAY_HELPER_OLD = """_SCHEMA = 'oxford-causal-replay-ready-runtime-v1'"""
REPLAY_HELPER_NEW = """_SCHEMA = 'oxford-causal-replay-ready-runtime-v1'


def resolve_release_plan_source_bag_run_id(release_plan, r3_probe=None):
    \"\"\"Resolve provenance bag_run_id from release_plan without conflating run_id.

    Legacy release plans omit ``source_bag_run_id``; returning ``None`` keeps
    ``CausalReplayBridge``'s legacy fallback to ``run_id``.  When the key is
    explicitly present, empty/null/whitespace values fail closed (never falling
    back to ``run_id`` or passing ``None`` to bypass R3), and when R3 is active
    its ``mapping.bag_run_id`` must be a matching non-empty string.
    \"\"\"
    if release_plan is None or 'source_bag_run_id' not in release_plan:
        return None
    val = release_plan.get('source_bag_run_id')
    if not isinstance(val, str) or not val.strip() or val != val.strip():
        raise CausalReplayError(
            'release_plan.source_bag_run_id must be a non-empty string when present')
    if r3_probe is not None:
        r3_bag_id = getattr(getattr(r3_probe, 'ledger', None), 'bag_run_id', None)
        if not isinstance(r3_bag_id, str) or not r3_bag_id.strip():
            raise CausalReplayError(
                'R3 mapping.bag_run_id must be non-empty when source_bag_run_id is specified')
        if val != r3_bag_id:
            raise CausalReplayError(
                'release_plan.source_bag_run_id %r != R3 mapping.bag_run_id %r'
                % (val, r3_bag_id))
    return val"""

# ── train_slam.py ───────────────────────────────────────────────────────────
TRAIN_IMPORT_OLD = """            from utils.causal_replay import CausalReplayBridge"""
TRAIN_IMPORT_NEW = """            from utils.causal_replay import CausalReplayBridge, resolve_release_plan_source_bag_run_id"""

TRAIN_BRIDGE_OLD = """                run_id=(None if _release_plan is None
                        else _release_plan.get('run_id', '')),
                source_first=(None if _release_plan is None
                              else _release_plan.get('source_first')),"""
TRAIN_BRIDGE_NEW = """                run_id=(None if _release_plan is None else _release_plan.get('run_id', '')),
                source_bag_run_id=resolve_release_plan_source_bag_run_id(
                    _release_plan, r3_probe),
                source_first=(None if _release_plan is None else _release_plan.get('source_first')),"""


def build():
    b1_builder = _load_b1_builder()
    out = b1_builder.build()

    with open(os.path.join(SRC_REPO, 'utils', 'causal_replay.py')) as fh:
        replay = fh.read()
    replay = _replace(replay, REPLAY_HELPER_OLD, REPLAY_HELPER_NEW, 'causal_replay.helper')
    replay = _replace(replay, REPLAY_INIT_OLD, REPLAY_INIT_NEW, 'causal_replay.init')
    replay = _replace(replay, REPLAY_RUN_ID_OLD, REPLAY_RUN_ID_NEW, 'causal_replay.run_id')
    replay = _replace(replay, REPLAY_PROV_OLD, REPLAY_PROV_NEW, 'causal_replay.prov')
    out['utils/causal_replay.py'] = replay

    train = out['train_slam.py']
    train = _replace(train, TRAIN_IMPORT_OLD, TRAIN_IMPORT_NEW, 'train_slam.import')
    train = _replace(train, TRAIN_BRIDGE_OLD, TRAIN_BRIDGE_NEW, 'train_slam.bridge')
    out['train_slam.py'] = train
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
    """Materialise a complete, independent copy of integration repo + B1-R3 layer."""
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
        raise SystemExit(
            'target parent does not exist: %s' % os.path.dirname(target_real))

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
        print('assembled B1-R3 runnable copy:', args.assemble)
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
        print('b1-r3 workcopy written: %d files, patch %d bytes' % (len(built), len(patch)))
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
    print('b1-r3 workcopy/patch consistent' if ok else 'b1-r3 workcopy/patch NOT consistent')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
