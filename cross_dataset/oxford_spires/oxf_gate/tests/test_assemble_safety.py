#!/usr/bin/env python3
"""Assembler safety tests (CPU, synthetic fixtures; no repo mutation).

Required properties:
  * a fresh target assembles successfully;
  * an existing directory, file or symlink target is refused and unchanged;
  * the read-only source, an ancestor of it and a path inside it are refused;
  * copied files are independent (``copy2``), so editing the copy never
    changes the source (synthetic fixture and a real assembled-copy check).
"""
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(GATE, '..', '..', '..'))
SRC_REPO = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires',
                        'integration', 'source', 'repo')
TMP = '/tmp/opencode'
FAIL = []


def check(name, cond, detail=''):
    print('[%s] %s %s' % ('PASS' if cond else 'FAIL', name, detail))
    if not cond:
        FAIL.append(name)


def load_builder():
    spec = importlib.util.spec_from_file_location(
        'build_workcopy', os.path.join(GATE, 'build_workcopy.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def same_bytes(a, b):
    with open(a, 'rb') as fa, open(b, 'rb') as fb:
        return fa.read() == fb.read()


def refused(builder, target):
    try:
        builder.assemble(target)
    except SystemExit as exc:
        return True, str(exc)
    return False, ''


def main():
    builder = load_builder()
    parent = tempfile.mkdtemp(prefix='oxf_as_safe_', dir=TMP)

    # 1) fresh target assembles; copied files are independent copies.
    fresh = os.path.join(parent, 'fresh_repo')
    out = builder.assemble(fresh)
    check('assemble.fresh_ok', os.path.isdir(out) and
          os.path.isfile(os.path.join(out, 'scene', '__init__.py')), out)
    src_file = os.path.join(SRC_REPO, 'scene', 'pose_filter_utils.py')
    dst_file = os.path.join(out, 'scene', 'pose_filter_utils.py')
    check('assemble.independent_inode',
          os.stat(src_file).st_ino != os.stat(dst_file).st_ino)
    check('assemble.content_equal', same_bytes(src_file, dst_file))
    copy_files = [os.path.join(r, n) for r, _d, fs in os.walk(out) for n in fs]
    check('assemble.no_bulk_inputs',
          not any(n.endswith(('.bag', '.pth', '.ply', '.pcd')) for n in copy_files),
          [n for n in copy_files if n.endswith(('.bag', '.pth', '.ply', '.pcd'))][:3])

    # 2) existing directory / file / symlink are refused and unchanged.
    existing = os.path.join(parent, 'existing')
    os.makedirs(existing)
    marker = os.path.join(existing, 'keep.txt')
    with open(marker, 'w') as fh:
        fh.write('do not touch')
    ok, why = refused(builder, existing)
    check('assemble.existing_dir_refused', ok, why)
    check('assemble.existing_dir_unchanged',
          open(marker).read() == 'do not touch' and
          os.listdir(existing) == ['keep.txt'], os.listdir(existing))

    afile = os.path.join(parent, 'afile')
    with open(afile, 'w') as fh:
        fh.write('x')
    ok, _why = refused(builder, afile)
    check('assemble.existing_file_refused', ok and open(afile).read() == 'x')

    link = os.path.join(parent, 'link')
    os.symlink(existing, link)
    ok, _why = refused(builder, link)
    check('assemble.existing_symlink_refused', ok and os.path.islink(link))

    # 3) source, ancestor of source and path inside source are refused.
    ok, why = refused(builder, SRC_REPO)
    check('assemble.source_refused', ok, why)
    ok, why = refused(builder, os.path.dirname(SRC_REPO))
    check('assemble.source_ancestor_refused', ok, why)
    ok, why = refused(builder, os.path.join(SRC_REPO, 'scene', 'new_build'))
    check('assemble.inside_source_refused', ok, why)
    check('assemble.source_untouched',
          not os.path.exists(os.path.join(SRC_REPO, 'scene', 'new_build')))

    # 4) editing the copy never changes the source.
    src_before = open(src_file, 'rb').read()
    with open(dst_file, 'a') as fh:
        fh.write('\n# local experiment marker\n')
    check('assemble.edit_copy_does_not_touch_source',
          open(src_file, 'rb').read() == src_before)
    check('assemble.copy_actually_edited',
          open(dst_file, 'rb').read() != open(src_file, 'rb').read())

    # 5) synthetic fixture for the same copy2 property (no repo involved).
    sdir = os.path.join(parent, 'syn_src')
    os.makedirs(sdir)
    with open(os.path.join(sdir, 'a.txt'), 'w') as fh:
        fh.write('original')
    import shutil
    ddir = os.path.join(parent, 'syn_dst')
    os.makedirs(ddir)
    shutil.copy2(os.path.join(sdir, 'a.txt'), os.path.join(ddir, 'a.txt'))
    with open(os.path.join(ddir, 'a.txt'), 'w') as fh:
        fh.write('edited')
    check('assemble.synthetic_copy2_isolated',
          open(os.path.join(sdir, 'a.txt')).read() == 'original' and
          os.stat(os.path.join(sdir, 'a.txt')).st_ino !=
          os.stat(os.path.join(ddir, 'a.txt')).st_ino)

    print('\nFAILURES:', FAIL if FAIL else 'none')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
