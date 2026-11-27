#!/usr/bin/env python3
"""Launch the locked official 3DGS train.py inside the EXT-G1 environment.

This wrapper only installs the optional OOM fallback monkeypatch when
``EXT_G1_DENSIFY_CAP`` is set; otherwise the official training path is used
verbatim.  It must run from the project root so that ``external_baselines`` is
importable.
"""
from __future__ import annotations

import os
import runpy
import sys


def main():
    repo = os.environ.get('EXT_G1_OFFICIAL_REPO')
    if not repo or not os.path.isdir(repo):
        raise SystemExit('EXT_G1_OFFICIAL_REPO is not a directory: %r' % repo)
    sys.path.insert(0, repo)

    cap = int(os.environ.get('EXT_G1_DENSIFY_CAP', '0') or '0')
    if cap > 0:
        from external_baselines.cap_densify import install
        install(cap, os.environ.get('EXT_G1_CAP_LOG'))
        print('EXT-G1: densification cap enabled at %d net points' % cap)

    train_py = os.path.join(repo, 'train.py')
    sys.argv = ['train.py'] + sys.argv[1:]
    runpy.run_path(train_py, run_name='__main__')


if __name__ == '__main__':
    main()
