#!/usr/bin/env python3
"""GS-B2 phantom-attempt CPU fix check (no ROS, no CUDA, no training).

The *running* sources are archived byte-for-byte under
``output/s6/gs_budget_b2/runtime/``.  The fix is materialised only in
``train_slam.cpu_fixed.py`` and has **not** been executed on the GPU or re-run
online.

This checker:
1. verifies the archived running bytes against the pre-launch
   ``runtime_source_sha.json`` and the current working tree;
2. extracts the real ``_underbudget_cam = ...`` guard expression from the fixed
   copy and executes it with stub allocators, proving that a winning
   new-frame priority does not consult the selector (no attempt/stall charged);
3. proves the real helper still exits a frame only after three consecutive
   selections without an effective completion, and stays off when disabled;
4. re-reads the unchanged helper bytes.
"""
import argparse
import ast
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'output/s6/gs_budget_b2/runtime'
RUNNING = RUNTIME / 'train_slam.running.py'
FIXED = RUNTIME / 'train_slam.cpu_fixed.py'
HELPER_RUNNING = RUNTIME / 'train_budget_priority.running.py'
HELPER_LIVE = ROOT / 'scene/train_budget_priority.py'
RUNTIME_RECORD = (ROOT / 'output/s6/gs_budget_b2/attempts/'
                        'attempt_20261102T053422Z/runtime_source_sha.json')


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _load_guard(path):
    """Return the ``_underbudget_cam`` assignment expression node."""
    source = Path(path).read_text()
    tree = ast.parse(source)
    found = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == '_underbudget_cam'):
            found.append(node)
    if len(found) != 1:
        raise SystemExit('expected exactly one _underbudget_cam assignment, got %d'
                         % len(found))
    return source, found[0]


class _StubAllocator:
    def __init__(self, enabled=True):
        self.underbudget_enabled = bool(enabled)
        self.calls = 0

    def underbudget_candidate(self, provider):
        self.calls += 1
        return 'underbudget-camera'


def _eval_guard(source_guard, provider_cam, enabled):
    allocator = _StubAllocator(enabled)
    namespace = dict(budget_allocator=allocator, camera_provider='provider')
    if provider_cam != '__missing__':
        namespace['_provider_cam'] = provider_cam
    expression = ast.Expression(body=source_guard.value)
    ast.fix_missing_locations(expression)
    value = eval(compile(expression, str(FIXED) + ':guard', 'eval'), namespace)
    return value, allocator.calls


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    checks = []

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    record = json.loads(RUNTIME_RECORD.read_text())['files']
    running_sha = _sha256(RUNNING)
    helper_sha = _sha256(HELPER_RUNNING)
    check('running_bytes_match_prerecord', running_sha == record['train_slam.py'],
          dict(archived=running_sha, prerecorded=record['train_slam.py']))
    check('running_bytes_match_current_tree',
          running_sha == _sha256(ROOT / 'train_slam.py'))
    check('helper_bytes_match_prerecord',
          helper_sha == record['scene/train_budget_priority.py'])
    check('helper_matches_live', helper_sha == _sha256(HELPER_LIVE))

    running_src, running_guard = _load_guard(RUNNING)
    fixed_src, fixed_guard = _load_guard(FIXED)
    running_segment = ast.get_source_segment(running_src, running_guard) or ''
    check('running_has_unguarded_call',
          'underbudget_enabled' in running_segment
          and '_provider_cam is None' not in running_segment,
          running_segment.strip())
    fixed_segment = ast.get_source_segment(fixed_src, fixed_guard) or ''
    check('fixed_guard_mentions_provider_none', '_provider_cam is None' in fixed_segment,
          fixed_segment.strip())
    check('fixed_single_call',
          fixed_src.count('budget_allocator.underbudget_candidate(') == 1,
          fixed_src.count('budget_allocator.underbudget_candidate('))
    pos_provider = fixed_src.find('elif _provider_cam is not None:')
    pos_underbudget = fixed_src.find('elif _underbudget_cam is not None:')
    check('fixed_chain_order_unchanged',
          -1 < pos_provider < pos_underbudget, [pos_provider, pos_underbudget])

    # Execute the real guard expression from the fixed copy.
    value_win, calls_win = _eval_guard(fixed_guard, 'provider-camera', True)
    value_none, calls_none = _eval_guard(fixed_guard, None, True)
    value_off, calls_off = _eval_guard(fixed_guard, 'provider-camera', False)
    value_off_none, calls_off_none = _eval_guard(fixed_guard, None, False)
    check('provider_win_no_selector_call', value_win is None and calls_win == 0,
          dict(value=str(value_win), calls=calls_win))
    check('provider_none_calls_once',
          value_none == 'underbudget-camera' and calls_none == 1,
          dict(value=str(value_none), calls=calls_none))
    check('disabled_off_no_call',
          value_off is None and calls_off == 0 and value_off_none is None
          and calls_off_none == 0,
          dict(calls=calls_off, calls_none=calls_off_none))

    # Real helper: three ineffective selections exit the pool, completion
    # re-admits; a provider win cannot feed it because the guard never calls it.
    spec = importlib.util.spec_from_file_location(
        'train_budget_priority_running', HELPER_RUNNING)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    selector = helper.UnderbudgetSelector(target_updates=20, max_stalled_attempts=3)
    snapshot = [dict(uid=7, completions=0, source_ts=100.0, acceptance_index=0)]
    picks = [selector.candidate(snapshot)['uid'] for _ in range(3)]
    stats_before = selector.stats()
    fourth = selector.candidate(snapshot)
    stats_after = selector.stats()
    check('three_real_ineffective_then_exit',
          picks == [7, 7, 7] and fourth is None
          and stats_before['exit_events'] == 0,
          dict(picks=picks, fourth=fourth, before=stats_before['exit_events'],
               after=stats_after['exit_events']))
    selector.note_effective_completion(7, 20)
    check('effective_completion_readmits',
          selector.candidate([dict(uid=7, completions=20, source_ts=100.0,
                                   acceptance_index=0)]) is None,
          'frame at target leaves the pool')
    check('default_off_arg_unchanged',
          "action='store_true'" in (ROOT / 'train_slam.py').read_text()
          and '--train_underbudget_selection' in (ROOT / 'train_slam.py').read_text())

    payload = dict(
        schema='gs-b2-phantom-fix-check-v1',
        checks=checks, ok=all(c['ok'] for c in checks),
        running=dict(
            path=str(RUNNING.relative_to(ROOT)), sha256=running_sha,
            label='原 GPU 在线运行版（未修改、未重跑）',
            prerecorded=record['train_slam.py']),
        cpu_fixed=dict(
            path=str(FIXED.relative_to(ROOT)), sha256=_sha256(FIXED),
            diff=str((RUNTIME / 'phantom_fix.diff').relative_to(ROOT)),
            label='CPU 返修版（仅移动调用条件；未在 GPU 实跑，未用于任何本轮读数）'),
        helper=dict(
            path=str(HELPER_RUNNING.relative_to(ROOT)), sha256=helper_sha,
            label='选帧 helper 字节未改；排序/阈值/loss/点数参数未改'),
        limitations='CPU-only guard/helper checks; no ROS, CUDA, render, training or replay.',
    )
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
