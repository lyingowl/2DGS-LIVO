#!/usr/bin/env python3
"""GS-B2 CPU check: under-budget selection (helper + static integration).

Pure helper checks run against ``scene.train_budget_priority`` (no ROS/CUDA).
Static checks read the modified production sources as text and verify the
single insertion point, its order relative to the unchanged provider-priority
and legacy branches, the default-off arguments, and that only an R4
``optimizer_completed`` event can credit a completion.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

# ``scene/__init__.py`` imports rospy at module level, so load the pure helper
# by file path instead of importing the package (CPU check runs without ROS).
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'train_budget_priority', ROOT / 'scene' / 'train_budget_priority.py')
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
DEFAULT_MAX_STALLED_ATTEMPTS = _module.DEFAULT_MAX_STALLED_ATTEMPTS
DEFAULT_TARGET_UPDATES = _module.DEFAULT_TARGET_UPDATES
UnderbudgetSelector = _module.UnderbudgetSelector
choose_underbudget = _module.choose_underbudget


def _snap(uid, completions, source_ts, acceptance_index):
    return dict(uid=uid, completions=completions, source_ts=source_ts,
                acceptance_index=acceptance_index)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    checks = []

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    # ── pure helper ordering ────────────────────────────────────────────────
    check('defaults_target_20', DEFAULT_TARGET_UPDATES == 20)
    check('defaults_stalls_3', DEFAULT_MAX_STALLED_ATTEMPTS == 3)

    rows = [_snap(1, 5, 100.0, 0), _snap(2, 5, 104.0, 1), _snap(3, 3, 101.0, 2),
            _snap(4, 20, 102.0, 3), _snap(5, 21, 103.0, 4)]
    chosen = choose_underbudget(rows, 20, 3)
    check('fewest_completions_wins', chosen and int(chosen['uid']) == 3, chosen)

    rows = [_snap(1, 5, 100.0, 0), _snap(2, 5, 104.0, 1), _snap(3, 5, 104.0, 2)]
    chosen = choose_underbudget(rows, 20, 3)
    check('tie_newer_source_time', chosen and int(chosen['uid']) == 3, chosen)

    rows = [_snap(1, 2, 104.0, 0), _snap(2, 2, 104.0, 1)]
    chosen = choose_underbudget(rows, 20, 3)
    check('full_tie_later_acceptance', chosen and int(chosen['uid']) == 2, chosen)

    rows = [_snap(1, 2, None, 0), _snap(2, 2, 0.0, 1), _snap(3, 2, 50.0, 2)]
    chosen = choose_underbudget(rows, 20, 3)
    check('missing_or_invalid_ts_sorts_oldest', chosen and int(chosen['uid']) == 3, chosen)

    rows = [_snap(1, 19, 100.0, 0), _snap(2, 20, 101.0, 1)]
    chosen = choose_underbudget(rows, 20, 3)
    check('target_boundary_below_20', chosen and int(chosen['uid']) == 1, chosen)

    chosen = choose_underbudget([_snap(1, 20, 100.0, 0), _snap(2, 25, 101.0, 1)], 20, 3)
    check('all_at_or_above_target_returns_none', chosen is None, chosen)

    # ── selector state machine ──────────────────────────────────────────────
    selector = UnderbudgetSelector(target_updates=20, max_stalled_attempts=3)
    snap = [_snap(7, 4, 200.0, 0), _snap(8, 2, 190.0, 1)]
    first = selector.candidate(snap)
    second = selector.candidate(snap)
    check('selector_charges_attempts_without_crediting_progress',
          first and second and int(first['uid']) == 8 and int(second['uid']) == 8, (first, second))
    selector.note_effective_completion(8, completions=3)
    snap = [_snap(7, 4, 200.0, 0), _snap(8, 3, 190.0, 1)]
    third = selector.candidate(snap)
    check('effective_completion_resets_stall', third and int(third['uid']) == 8, third)

    # 3 consecutive attempts without a completion -> excluded from the pool
    selector = UnderbudgetSelector(target_updates=20, max_stalled_attempts=3)
    snap = [_snap(9, 1, 300.0, 0)]
    picks = [selector.candidate(snap) for _ in range(3)]
    after = selector.candidate(snap)
    check('three_stalled_attempts_exit_pool',
          all(p and int(p['uid']) == 9 for p in picks) and after is None,
          dict(picks=picks, after=after))
    stats = selector.stats()
    check('exit_recorded_once', stats['exit_events'] == 1 and stats['exited_now'] == 1, stats)
    selector.note_effective_completion(9, completions=2)
    snap = [_snap(9, 2, 300.0, 0)]
    readmitted = selector.candidate(snap)
    check('completion_readmits_exited_frame',
          readmitted is not None and int(readmitted['uid']) == 9, readmitted)

    selector = UnderbudgetSelector(target_updates=20, max_stalled_attempts=3)
    check('empty_window_returns_none', selector.candidate([]) is None)

    for bad in ((0, 3), (20, 0)):
        try:
            UnderbudgetSelector(target_updates=bad[0], max_stalled_attempts=bad[1])
            ok = False
        except ValueError:
            ok = True
        check('rejects_nonpositive_%s_%s' % bad, ok)

    # ── static integration checks ───────────────────────────────────────────
    src = (ROOT / 'train_slam.py').read_text()
    scene_src = (ROOT / 'scene' / '__init__.py').read_text()

    check('arg_default_off',
          re.search(r"'--train_underbudget_selection', action='store_true',\s*\n\s*default=False", src)
          is not None)
    check('arg_target_default_20',
          re.search(r"'--train_underbudget_target_updates', type=int, default=20", src) is not None)
    check('arg_stall_default_3',
          re.search(r"'--train_underbudget_max_stalled_attempts', type=int, default=3", src)
          is not None)

    pos_provider = src.find("elif _provider_cam is not None:")
    pos_underbudget = src.find("elif _underbudget_cam is not None:")
    pos_forced = src.find("elif _forced_idx is not None:")
    check('hook_after_provider_priority',
          -1 < pos_provider < pos_underbudget, [pos_provider, pos_underbudget])
    check('hook_before_legacy_stack', -1 < pos_underbudget < pos_forced,
          [pos_underbudget, pos_forced])
    check('hook_uses_take_stack_camera',
          "viewpoint_cam = _take_stack_camera(viewpoint_stack, _underbudget_cam)" in src)
    check('hook_tag_underbudget', "_budget_tag = 'underbudget'" in src)
    check('completion_credit_only_on_r4_optimizer_completed',
          re.search(r"_r4_completion_event\.get\('stage'\) == 'optimizer_completed'\):\s*\n\s*"
                    r"budget_allocator\.note_effective_completion\(viewpoint_cam\)", src) is not None)
    check('selector_logs_exit_and_stats',
          "underbudget_exit" in (ROOT / 'scene' / 'train_budget_priority.py').read_text()
          and "[B2] underbudget_stats" in src)
    # Admission/densify must be untouched by this round: the B1 gate is still
    # in the CameraProvider and no new admission call site exists in it.
    check('b1_rate_gate_unchanged',
          scene_src.count('train_accept_rate_decision(') == 1
          and 'train_underbudget' not in scene_src)

    payload = dict(schema='gs-b2-cpu-check-v1', checks=checks,
                   ok=all(c['ok'] for c in checks),
                   limitations='pure helper + static integration text checks; no ROS/CUDA run')
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
