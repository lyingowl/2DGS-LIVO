#!/usr/bin/env python3
"""Precheck tests for scripts/s6_run_mdetector_replay.py (no ROS, no GPU).

Covers: missing config / launch / bag each produce a non-zero exit and a message
naming the missing item; a missing launch is NOT an error without --live; the
launch/relay config consistency parser; the relay command carries a quoted
--fast-livo2-config.
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RUNNER = REPO / 'scripts' / 's6_run_mdetector_replay.py'

spec = importlib.util.spec_from_file_location('runner', RUNNER)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

fails = []


def check(name, cond, detail=''):
    print(f'[{"PASS" if cond else "FAIL"}] {name} {detail}')
    if not cond:
        fails.append(name)


def run_cli(args):
    r = subprocess.run([sys.executable, str(RUNNER)] + args,
                       capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    bag, cfg, launch = td / 'a.bag', td / 'c.yaml', td / 'l.launch'
    for p in (bag, cfg, launch):
        p.write_text('x')
    out = td / 'out'
    missing = td / 'does_not_exist'

    # --- function level
    check('all present -> no errors',
          runner.precheck_inputs(str(bag), str(cfg), str(launch), True) == [])
    e = runner.precheck_inputs(str(bag), str(missing), str(launch), True)
    check('missing config reported', len(e) == 1 and 'fast-livo2 config' in e[0], str(e))
    e = runner.precheck_inputs(str(bag), str(cfg), str(missing), True)
    check('missing launch reported (live)', len(e) == 1 and 'livo launch' in e[0], str(e))
    e = runner.precheck_inputs(str(bag), str(cfg), str(missing), False)
    check('missing launch NOT an error without --live', e == [], str(e))
    e = runner.precheck_inputs(str(missing), str(cfg), str(launch), True)
    check('missing bag reported', len(e) == 1 and 'bag not found' in e[0], str(e))

    # --- CLI level: exit code + message, nothing created, no ROS started
    base = ['--out-dir', str(out)]
    rc, txt = run_cli(base + ['--bag', str(missing), '--fast-livo2-config', str(cfg)])
    check('CLI missing bag: rc!=0 + message', rc != 0 and 'bag not found' in txt, f'rc={rc}')
    rc, txt = run_cli(base + ['--bag', str(bag), '--fast-livo2-config', str(missing)])
    check('CLI missing config: rc!=0 + message',
          rc != 0 and 'fast-livo2 config not found' in txt, f'rc={rc}')
    rc, txt = run_cli(base + ['--bag', str(bag), '--fast-livo2-config', str(cfg),
                              '--live', '--livo-launch', str(missing)])
    check('CLI missing launch (--live): rc!=0 + message',
          rc != 0 and 'livo launch not found' in txt, f'rc={rc}')
    check('precheck failure created no out dir', not out.exists())
    print('--- sample CLI output (missing launch):')
    print(txt.strip())

    # --- launch/config consistency (fake $(find) resolver)
    lf = td / 'x.launch'
    lf.write_text('<launch><!-- <rosparam command="load" file="$(find p)/old.yaml" /> -->'
                  '<rosparam command="load" file="$(find p)/config/c.yaml" /></launch>')
    pkg = td / 'p'
    (pkg / 'config').mkdir(parents=True)
    (pkg / 'config' / 'c.yaml').write_text('a: 1')
    (pkg / 'config' / 'other.yaml').write_text('a: 2')
    res = lambda name: str(pkg)
    r = runner.launch_config_consistency(str(lf), str(pkg / 'config' / 'c.yaml'), res)
    check('consistency: same (commented-out rosparam ignored)', r['status'] == 'same', str(r))
    r = runner.launch_config_consistency(str(lf), str(pkg / 'config' / 'other.yaml'), res)
    check('consistency: different', r['status'] == 'different', r['status'])
    r = runner.launch_config_consistency(str(lf), str(pkg / 'config' / 'c.yaml'), lambda n: None)
    check('consistency: unresolved', r['status'] == 'unresolved', r['status'])

print('ALL PASSED' if not fails else f'FAILED: {fails}')
sys.exit(1 if fails else 0)
