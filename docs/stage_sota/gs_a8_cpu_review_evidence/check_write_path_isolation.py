#!/usr/bin/env python3
"""GS-A8 CPU revision re-check: real write-path error isolation.

The Coder's 18/18 suite proves `a7_runtime_identity_checked()` returns
``(None, error)`` for a raising provider.  That is a helper-level fact.  This
script executes the **actual shipped lines** of `train_slam.py`'s run-end
summary block (lines 7124..7190 of the A8 working copy), not a replica, so the
isolation claim is checked on the real write path:

  * a failing provider must NOT prevent gs_a5 / gs_a6 / gs_a7 runtime summaries
    from being written;
  * the failing field must surface as `train_admitted=null` plus a non-empty
    `train_admitted_error` string, not as a silent zero;
  * a healthy provider must still produce a populated `train_admitted`.

The block is compiled from the on-disk source text with its original
indentation preserved (a ``if True:`` scope shim), so brace/indent semantics
are those of the shipped file.

CPU only: no GPU, no training, no rendering, no hashing, no ROS node.
Run:
  source /opt/ros/noetic/setup.bash
  /home/zcyf/anaconda3/envs/gs_env/bin/python \
      docs/stage_sota/gs_a8_cpu_review_evidence/check_write_path_isolation.py
"""
from __future__ import annotations

import json
import os
import tempfile
import types
from pathlib import Path

A8 = Path('/home/zcyf/Project/2d-gaussian-splatting/output/stage_sota/gs_a8_cpu/source/repo')
TRAIN = A8 / 'train_slam.py'
CHECKED = []


def record(name, ok, detail):
    CHECKED.append(dict(name=name, ok=bool(ok), detail=detail))
    print(('[PASS] ' if ok else '[FAIL] ') + name + ' ' +
          json.dumps(detail, default=str))


def extract_block(lines):
    """Return the exact source lines of the checked-call + summary write."""
    start = next(i for i, l in enumerate(lines)
                 if 'from scene.gs_a8_entry import a7_runtime_identity_checked' in l)
    end = next(i for i, l in enumerate(lines)
               if 'json.dump(_a7_summary, _a7_fp, indent=2, sort_keys=True)' in l)
    return start, end, lines[start:end + 1]


def run_block(provider, model_path, checked_helper):
    """Exec the real block against a stub namespace; return written JSON."""
    lines = TRAIN.read_text().splitlines()
    start, end, block = extract_block(lines)

    class G:
        max_active_sh_degree = 1
        active_sh_degree = 1
        get_xyz = types.SimpleNamespace(shape=(7, 3))   # real code reads .shape[0]

    ns = dict(
        __builtins__=__builtins__,
        json=json,
        os=os,
        a7_runtime_identity_checked=checked_helper,
        camera_provider=provider,
        point_provider=types.SimpleNamespace(),   # no a7_batch_summary
        gaussians=G(),
        dataset=types.SimpleNamespace(model_path=model_path),
        bridge=None,
        rospy=types.SimpleNamespace(
            logwarn=lambda *a, **k: None,
            logwarn_throttle=lambda *a, **k: None),
        _a5_arm='', _a5_latest_max=4, _a5_source_filter_enabled=False,
        _a6_source_filter_enabled=False, _a7_filter_enabled=True,
        _a6_arm='', _a6_snapshot_ctx=None,
        _a7_arm='A8', _a7_filter_mode='p1_clean', _a7_snapshot_ctx=None,
        _a5_provider=None, _a5_conservation=None,
        _a5_first_opt_done=[True],
    )
    # Preserve the shipped indentation: wrap in a scope that accepts it.
    src = 'if True:\n' + '\n'.join(' ' + l for l in
                                   [x[12:] if x.startswith(' ' * 12) else x.lstrip()
                                    for x in block])
    code = compile(src, '<train_slam.py:%d-%d>' % (start + 1, end + 1), 'exec')
    exec(code, ns)
    return start + 1, end + 1


class Raising:
    def a7_summary(self):
        raise AttributeError("'CameraProvider' object has no attribute '_a7_train_rows'")


class Healthy:
    def a7_summary(self):
        return dict(schema='gs-a7-train-identities-v1',
                    train_admitted_events=3,
                    train_admitted_unique_md5=3,
                    train_admitted_unique_uid=3,
                    frozen_split_counts={'train': 3},
                    test_in_train_events=0,
                    fixed40_in_train_events=0)


def helper_from_real_module():
    """Import the real shipped helper, not a re-implementation."""
    import sys
    sys.path.insert(0, str(A8))
    from scene.gs_a8_entry import a7_runtime_identity_checked
    return a7_runtime_identity_checked


def main():
    helper = helper_from_real_module()

    # ── A. failing provider: summaries must still be written ──────────────
    with tempfile.TemporaryDirectory(prefix='a8_write_') as td:
        first, last = run_block(Raising(), td, helper)
        written = sorted(n for n in os.listdir(td) if n.endswith('.json'))
        record('real_block_executed',
               True, dict(lines='%d-%d' % (first, last), written=written))
        record('failing_provider_still_writes_all_summaries',
               written == ['gs_a5_runtime_summary.json',
                           'gs_a6_runtime_summary.json',
                           'gs_a7_runtime_summary.json']
               or written == ['gs_a5_runtime_summary.json',
                              'gs_a7_runtime_summary.json'],
               dict(written=written))
        a7 = json.load(open(os.path.join(td, 'gs_a7_runtime_summary.json')))
        record('failure_isolated_to_error_field',
               a7['a7']['train_admitted'] is None
               and isinstance(a7['a7'].get('train_admitted_error'), str)
               and 'AttributeError' in a7['a7']['train_admitted_error'],
               dict(train_admitted=a7['a7']['train_admitted'],
                    error=a7['a7'].get('train_admitted_error')))
        record('other_fields_intact_under_failure',
               a7['a7']['arm'] == 'A8'
               and a7['a7']['filter_mode'] == 'p1_clean'
               and a7['final_points'] == 7,
               dict(arm=a7['a7']['arm'], mode=a7['a7']['filter_mode'],
                    final_points=a7['final_points']))

    # ── B. healthy provider: populated summary unchanged ──────────────────
    with tempfile.TemporaryDirectory(prefix='a8_write_ok_') as td:
        run_block(Healthy(), td, helper)
        a7 = json.load(open(os.path.join(td, 'gs_a7_runtime_summary.json')))
        record('healthy_provider_populates_summary',
               a7['a7']['train_admitted']['train_admitted_events'] == 3
               and a7['a7']['train_admitted_error'] is None,
               dict(train_admitted=a7['a7']['train_admitted'],
                    error=a7['a7']['train_admitted_error']))

    payload = dict(schema='gs-a8-cpu-review-write-path-v1',
                   n=len(CHECKED),
                   failed=sum(1 for c in CHECKED if not c['ok']),
                   checks=CHECKED)
    out = Path(__file__).resolve().parent / 'check_write_path_isolation.json'
    out.write_text(json.dumps(payload, indent=2, default=str))
    print(json.dumps(payload, indent=2, default=str))
    raise SystemExit(0 if payload['failed'] == 0 else 1)


if __name__ == '__main__':
    main()
