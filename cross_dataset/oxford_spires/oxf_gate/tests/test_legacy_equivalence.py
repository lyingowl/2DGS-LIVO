#!/usr/bin/env python3
"""Original provider vs patched default-off provider (real legacy control).

Two independent processes import *different* builds:

1. the read-only original `integration/source/repo` (no patch at all);
2. the assembled runnable working copy with ``oxf_gate_source_continuity``
   left at its default (off) — the provider is constructed without the kwarg.

Each dumps accepted cameras, per-frame causes, `_a6_cache_observation`
arguments, probe events and the final legacy reference.  They must be
identical on four traces, including test frames, cache side effects, low
motion, rate limit, malformed identity and a real outlier.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(GATE, '..', '..', '..'))
SRC_REPO = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires',
                        'integration', 'source', 'repo')
PROBE = os.path.join(HERE, 'provider_trace_probe.py')
TMP = '/tmp/opencode'
FAIL = []


def check(name, cond, detail=''):
    print('[%s] %s %s' % ('PASS' if cond else 'FAIL', name, detail))
    if not cond:
        FAIL.append(name)


def run(scene_root, trace):
    out = subprocess.run(
        [sys.executable, PROBE, '--scene-root', scene_root, '--trace', trace],
        capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit('probe failed (%s/%s):\n%s\n%s'
                         % (scene_root, trace, out.stdout, out.stderr))
    return json.loads(out.stdout)


def main():
    sys.path.insert(0, GATE)
    import build_workcopy
    wc = build_workcopy.assemble(os.path.join(
        tempfile.mkdtemp(prefix='oxf_gate_lc_', dir=TMP), 'repo'))
    traces = ('clean', 'admission_gap', 'messy', 'test_cache')
    for trace in traces:
        original = run(SRC_REPO, trace)
        patched = run(wc, trace)
        check('legacy.%s.default_off' % trace,
              patched['gate_enabled'] is False and
              patched['has_gate_attr'] is True, patched.get('gate_enabled'))
        check('legacy.%s.accepted' % trace,
              original['accepted'] == patched['accepted'],
              (original['accepted'], patched['accepted']))
        check('legacy.%s.causes' % trace,
              original['events'] == patched['events'],
              (original['events'], patched['events']))
        check('legacy.%s.cache_side_effects' % trace,
              original['observed'] == patched['observed'])
        check('legacy.%s.final_reference' % trace,
              original['legacy_ref'] == patched['legacy_ref'],
              (original['legacy_ref'], patched['legacy_ref']))
        check('legacy.%s.no_ingest_error' % trace,
              original['ingest_error'] is None and
              patched['ingest_error'] is None)
    print('\nFAILURES:', FAIL if FAIL else 'none')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
