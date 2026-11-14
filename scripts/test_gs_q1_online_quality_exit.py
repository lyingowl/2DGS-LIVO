#!/usr/bin/env python3
"""Minimal CPU-only check for GS-Q1 runner exit-code propagation.

Mocks ``run``; never starts ROS/GPU/bag or calls ``run --execute`` for real.
"""
import json
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_q1_online_quality as entry  # noqa: E402


def main():
    checks = []

    with mock.patch.object(entry, 'run', return_value={'ok': True}):
        rc_ok = entry.main(['run', '--execute'])
    checks.append(dict(name='run_ok_true_exit_0', value=rc_ok == 0, rc=rc_ok))

    with mock.patch.object(entry, 'run', return_value={'ok': False}):
        rc_fail = entry.main(['run', '--execute'])
    checks.append(dict(name='run_ok_false_exit_1', value=rc_fail == 1, rc=rc_fail))

    if not all(item['value'] for item in checks):
        raise SystemExit('GS-Q1 exit-code check failed: %s'
                         % json.dumps(checks, sort_keys=True))
    print(json.dumps(dict(ok=True, checks=checks), indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
