#!/usr/bin/env python3
"""Build the OXF-GATE source working copy and the maintainable patch.

The measurement source (``integration/source/repo``) is read-only.  This script
applies the documented text replacements to a *new* working copy under
``workcopy/`` and emits ``oxf_gate.patch`` (unified diff against the read-only
measurement source).  It is deterministic, so the patch and the checked-in
working copy can always be re-derived and compared.

Usage::

    python cross_dataset/oxford_spires/oxf_gate/build_workcopy.py --check
    python cross_dataset/oxford_spires/oxf_gate/build_workcopy.py --write
"""
import argparse
import difflib
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
SRC_REPO = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires',
                        'integration', 'source', 'repo')
WORKCOPY = os.path.join(HERE, 'workcopy')
PATCH = os.path.join(HERE, 'oxf_gate.patch')

MODULE_SRC = os.path.join(HERE, 'oxf_gate_pose_continuity.py')
MODULE_REL = os.path.join('scene', 'oxf_gate_pose_continuity.py')

FILES = {
    'scene/__init__.py': None,
    'train_slam.py': None,
}

# ── scene/__init__.py ───────────────────────────────────────────────────────
SCENE_R1_OLD = """        oxford_split_manifest=None,
        pair_live=None,
"""
SCENE_R1_NEW = """        oxford_split_manifest=None,
        oxf_gate_source_continuity=False,
        pair_live=None,
"""

SCENE_R2_OLD = """        self._prev_cam_center: Optional[np.ndarray] = None
        self._prev_w2c_R: Optional[np.ndarray] = None
"""
SCENE_R2_NEW = """        self._prev_cam_center: Optional[np.ndarray] = None
        self._prev_w2c_R: Optional[np.ndarray] = None
        # [OXF-GATE, experimental] Oxford-only source-continuity reference.
        # None (default) keeps the legacy admission path unchanged.
        self._oxf_gate = None
        if oxf_gate_source_continuity:
            from scene.oxf_gate_pose_continuity import OxfGateContinuity
            self._oxf_gate = OxfGateContinuity(
                max_step_m=self._max_pose_step_m,
                max_rot_deg=self._max_pose_rot_deg,
                min_step_m=self._min_pose_step_m,
                min_rot_deg=self._min_pose_rot_deg,
            )
"""

SCENE_IDENTITY_BLOCK = """                split = None
                identity_reason = None
                if (self._identity_split is not None
                            or getattr(self, '_oxford_split', None) is not None):
                    split, identity_reason = self._resolve_frame_split(cam)
                    if split is not None:
                        is_test_frame = split == 'test'
                else:
                    is_test_frame = (self._test_every > 0
                                     and (self._total_ingested + 1) % self._test_every == 0)
"""

# The original identity block is NOT moved: the legacy path keeps its exact
# order and side effects.  The opt-in branch resolves identity locally.
SCENE_R3_OLD = None
SCENE_R3_NEW = None

# Insert the identity resolution + the opt-in branch above the legacy gate.
SCENE_R4_OLD = """                if self._prev_cam_center is not None:
                    step = float(np.linalg.norm(cur_center - self._prev_cam_center))
"""
SCENE_R4_NEW = ("""                # [OXF-GATE] identity is resolved locally for the opt-in path
                # so it can key on a real train source; with the option off the
                # legacy block below runs exactly as before.
                split = None
                identity_reason = None
                if self._oxf_gate is not None:
                    if (self._identity_split is not None
                                or getattr(self, '_oxford_split', None) is not None):
                        split, identity_reason = self._resolve_frame_split(cam)
                if self._oxf_gate is not None and split == 'train':
                    _oxf_rec = self._oxf_gate.decide(
                        cur_center, cur_w2c_R, kf.get('header_ts'))
                    if not _oxf_rec['keep']:
                        pose_drop_reason = _oxf_rec['reason']
                        if _oxf_rec['reason'] == 'outlier':
                            rospy.logwarn_throttle(
                                1.0,
                                '[CameraProvider] [OXF-GATE] Drop source outlier: '
                                'step=%.4f m rot=%.2f deg dt=%.3f s '
                                '(limits: %.3f m / %.2f deg)',
                                _oxf_rec['step_source_m'] or 0.0,
                                _oxf_rec['rot_source_deg'] or 0.0,
                                _oxf_rec['dt_source_sec'] or -1.0,
                                self._max_pose_step_m, self._max_pose_rot_deg,
                            )
                        else:
                            rospy.logwarn_throttle(
                                1.0,
                                '[CameraProvider] [OXF-GATE] Drop %s: '
                                'train_step=%.4f train_rot=%.2f deg',
                                _oxf_rec['reason'],
                                _oxf_rec['step_train_m'] or 0.0,
                                _oxf_rec['rot_train_deg'] or 0.0,
                            )
                elif self._prev_cam_center is not None:
                    step = float(np.linalg.norm(cur_center - self._prev_cam_center))
""")

SCENE_R5_OLD = """                    self._append_accepted_camera(cam, is_test_frame, self._lf_iteration())
                    if not is_test_frame and rate_limit_source_ts is not None:
"""
SCENE_R5_NEW = """                    self._append_accepted_camera(cam, is_test_frame, self._lf_iteration())
                    if not is_test_frame and self._oxf_gate is not None:
                        # [OXF-GATE] the train reference advances only after a
                        # real training append returned.
                        self._oxf_gate.note_train_admitted(
                            cur_center, cur_w2c_R, kf.get('header_ts'))
                    if not is_test_frame and rate_limit_source_ts is not None:
"""

# ── train_slam.py ───────────────────────────────────────────────────────────
TRAIN_R1_OLD = """    parser.add_argument('--oxford_split_manifest', type=str, default='',
                        help='Official Oxford cam0 in/out split JSON; unknown UIDs fail closed.')
"""
TRAIN_R1_NEW = TRAIN_R1_OLD + """    parser.add_argument('--oxf_gate_source_continuity', action='store_true',
                        help='[OXF-GATE, experimental] Oxford-only source-continuity '
                             'pose reference; default OFF keeps legacy admission.')
"""

TRAIN_R2_OLD = """            oxford_split_manifest=(_oxford_split_path or None),
            pair_live=pair_live,
"""
TRAIN_R2_NEW = """            oxford_split_manifest=(_oxford_split_path or None),
            oxf_gate_source_continuity=bool(getattr(slam_args, 'oxf_gate_source_continuity', False)),
            pair_live=pair_live,
"""


def _replace(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise SystemExit('replacement %s: expected 1 occurrence, found %d'
                         % (label, count))
    return text.replace(old, new)


def build():
    """Return {relative path: new text} for the working copy."""
    out = {}
    with open(os.path.join(SRC_REPO, 'scene', '__init__.py')) as fh:
        scene = fh.read()
    scene = _replace(scene, SCENE_R1_OLD, SCENE_R1_NEW, 'scene.R1')
    scene = _replace(scene, SCENE_R2_OLD, SCENE_R2_NEW, 'scene.R2')
    scene = _replace(scene, SCENE_R4_OLD, SCENE_R4_NEW, 'scene.R4')
    scene = _replace(scene, SCENE_R5_OLD, SCENE_R5_NEW, 'scene.R5')
    out['scene/__init__.py'] = scene

    with open(os.path.join(SRC_REPO, 'train_slam.py')) as fh:
        train = fh.read()
    train = _replace(train, TRAIN_R1_OLD, TRAIN_R1_NEW, 'train.R1')
    train = _replace(train, TRAIN_R2_OLD, TRAIN_R2_NEW, 'train.R2')
    out['train_slam.py'] = train

    with open(MODULE_SRC) as fh:
        out[MODULE_REL.replace(os.sep, '/')] = fh.read()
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
    """Materialise a complete, runnable copy of the read-only measurement repo.

    Safety rules (no destructive operation):
    * the target must not exist in any form (file, directory or symlink);
    * the target and the read-only source must not contain one another
      (so the source itself, an ancestor of the source, or a path inside the
      source are all refused);
    * every file is an independent ``shutil.copy2`` copy, never a hard link to
      the read-only source, so editing the copy can never touch the source.
      Only repository files are copied: no bag, no model, no output.

    Refusals raise ``SystemExit`` and leave both paths untouched.
    """
    target = os.path.abspath(dst)
    src_real = os.path.realpath(SRC_REPO)
    if os.path.lexists(target):
        raise SystemExit('refusing to assemble into an existing path: %s' % target)
    target_real = os.path.realpath(target)
    if (target_real == src_real or
            target_real.startswith(src_real + os.sep) or
            src_real.startswith(target_real + os.sep)):
        raise SystemExit('refusing target that contains or is inside the '
                         'read-only source: %s' % target)
    if not os.path.isdir(os.path.dirname(target_real)):
        raise SystemExit('target parent does not exist: %s'
                         % os.path.dirname(target_real))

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
            # copy2: independent inode + metadata, never a link to the source.
            shutil.copy2(os.path.join(root, name),
                         os.path.join(target_root, name))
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
    g.add_argument('--assemble', metavar='DIR',
                   help='materialise a complete runnable copy in DIR')
    args = ap.parse_args(argv)

    if args.assemble:
        assemble(args.assemble)
        print('assembled runnable copy: %s' % args.assemble)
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
        print('workcopy written: %d files, patch %d bytes' % (len(built), len(patch)))
        return 0

    ok = True
    for rel, text in built.items():
        dst = os.path.join(WORKCOPY, rel)
        if not os.path.exists(dst):
            print('MISSING workcopy file: %s' % dst)
            ok = False
            continue
        with open(dst) as fh:
            have = fh.read()
        if have != text:
            print('STALE workcopy file: %s' % dst)
            ok = False
    if not os.path.exists(PATCH):
        print('MISSING patch: %s' % PATCH)
        ok = False
    else:
        with open(PATCH) as fh:
            have = fh.read()
        if have != patch:
            print('STALE patch: %s' % PATCH)
            ok = False
    print('workcopy/patch consistent' if ok else 'workcopy/patch NOT consistent')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
