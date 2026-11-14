#!/usr/bin/env python3
"""Minimal A/B probe: A7 frozen vs A8 working, a7_summary ownership.

Shows that in the A7 frozen source CameraProvider has no a7_summary, so the
A7 runner's `hasattr` guard yields train_admitted=None and the surrounding
run-end summary is still written.  In the A8 working copy CameraProvider DOES
have a7_summary but __init__ never seeds the four _a7_train_* attributes, so
calling it raises AttributeError -- and because the call is inside the shared
_a5_summary dict construction, the entire run-end summary block is skipped.

Constructs with __new__ only: no ROS node, no ingest thread, no GPU.
Run:
  source /opt/ros/noetic/setup.bash
  /home/zcyf/anaconda3/envs/gs_env/bin/python \
      docs/stage_sota/gs_a8_cpu_review_evidence/probe_provider_a7_state.py
"""
import sys

ROOTS = [
    ('A7 frozen ', '/home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/gs_a7/source/repo'),
    ('A8 working', '/home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/gs_a8_cpu/source/repo'),
]


def probe(label, root):
    for mod in [k for k in list(sys.modules)
                if k == 'scene' or k.startswith('scene.') or k == 'utils'
                or k.startswith('utils.')]:
        del sys.modules[mod]
    sys.path.insert(0, root)
    try:
        from scene import CameraProvider
        p = CameraProvider.__new__(CameraProvider)
        p._a3_exclude_md5 = frozenset()
        has = hasattr(p, 'a7_summary')
        print('%s CameraProvider has a7_summary = %s' % (label, has))
        if has:
            try:
                p.a7_summary()
                print('%s   -> summary OK' % label)
            except Exception as exc:
                print('%s   -> RAISES %s: %s' % (label, type(exc).__name__, exc))
        else:
            print('%s   -> legacy hasattr()==False guard, train_admitted stays None,'
                  ' run-end summary is still written' % label)
        try:
            p._a7_train_events += 1
            print('%s   accept-branch increment OK' % label)
        except Exception as exc:
            print('%s   accept-branch increment raises %s (swallowed by bare except: pass)'
                  % (label, type(exc).__name__))
    finally:
        sys.path.pop(0)


for label, root in ROOTS:
    probe(label, root)
