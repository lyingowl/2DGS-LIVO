#!/usr/bin/env python3
"""N5 Provider-priority CPU checks; no CUDA device, no ROS/training process.

The scheduling block, the startup guard and the completion-credit guard are
extracted verbatim from ``train_slam.py`` and executed here, so this test runs
the real production text instead of a re-implementation.  Acceptance/eviction
uses the real ``scene.CameraProvider`` deque and the real ``BudgetAllocator``
methods.  Run with ``CUDA_VISIBLE_DEVICES=""``.

Covered:
* N=0 makes no Provider call and reproduces the legacy sampler/RNG stream.
* A new live train frame outside the cached stack is selected immediately.
* Test frames and evicted frames never become priority candidates.
* One attempt per candidate per bounded round, then legacy fallback.
* Only an R4 ``optimizer_completed`` event credits the N5 quota; skip and
  ``no_parameter_change`` do not.
* Completion counters are weak keys; evicted occurrences leave no history.
* Startup fails closed without the shared R4 ledger; the two knobs are
  mutually exclusive.
"""
from contextlib import contextmanager
from pathlib import Path
import random
import sys
import tempfile
from textwrap import dedent
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts/audit_geom_gate/rostub')]

import numpy as np  # noqa: E402
import torch  # noqa: E402
import scene  # noqa: E402
import train_slam as ts  # noqa: E402

SOURCE = ROOT / 'train_slam.py'
SELECTION_START = "        _budget_tag = ''"
SELECTION_END = "            viewpoint_cam = viewpoint_stack.pop(randint(0, len(viewpoint_stack) - 1))"
CREDIT_START = "                    _r4_completion_event = r4_flow.gpu_completed("
CREDIT_END = "                        budget_allocator.note_effective_completion(viewpoint_cam)"
GUARD_START = "    # N5 counts only real R4 optimizer_completed events."
GUARD_END = "                         '(the shared effective-completion ledger)')"

PASSED = []


def check(name):
    PASSED.append(name)
    print('N5 CPU CHECK PASS: %s' % name)


def region(start_marker, end_marker):
    text = SOURCE.read_text()
    if text.count(start_marker) != 1:
        raise AssertionError('marker is not unique: %r' % start_marker)
    start = text.index(start_marker)
    end = text.index(end_marker, start) + len(end_marker)
    block = text[start:end]
    return dedent(block)


def frame(uid, height=12, width=16):
    # Distinct physical images (>256 UIDs) so MD5 identities do not collapse.
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image.reshape(-1)[:8] = np.frombuffer(int(uid).to_bytes(8, 'little'), dtype=np.uint8)
    return {'image': image, 'pose': np.eye(4, dtype=np.float32),
            'ts': float(uid), 'header_ts': float(uid), 'odom_header_ts': float(uid)}


def make_provider(directory):
    return scene.CameraProvider(
        __import__('queue').Queue(), str(directory), 32., 32., 16., 12., 32, 24,
        window_size=32, test_every=0, frame_lifecycle=None,
        max_keyframe_age_sec=0, history_enabled=False, fixed_review_uids=(),
        min_pose_step_m=0, min_pose_rot_deg=0)


def add(provider, uid, iteration, split='train'):
    cam = scene._keyframe_to_camera(frame(uid), iteration, 32., 32., 16., 12., 32, 24)
    with provider._cameras_lock:
        provider._append_accepted_camera(cam, split == 'test', iteration)
    return cam


@contextmanager
def quiet_provider(directory):
    provider = make_provider(directory)
    try:
        yield provider
    finally:
        provider.shutdown()


def legacy_args(**overrides):
    base = dict(new_frame_priority_n=0, provider_new_frame_priority_n=0,
                history_replay_every=0, mixed_batch=False, mixed_batch_period=10,
                mixed_latest_ratio=0.6, mixed_covisible_ratio=0.2,
                covisible_window=8, recent_sampling_window=0,
                sample_recent_prob=0.0, mixed_batch_debug=False)
    base.update(overrides)
    return SimpleNamespace(**base)


def selection_namespace(allocator, provider, stack, args, iteration=0,
                        rng=random):
    return dict(budget_allocator=allocator, camera_provider=provider,
                viewpoint_stack=stack, slam_args=args, iteration=iteration,
                mixed_batch_step=0, randint=rng.randint, random=rng.random,
                _take_stack_camera=ts._take_stack_camera, rospy=ts.rospy)


def run_selection(namespace):
    exec(compile(region(SELECTION_START, SELECTION_END), '<n5-selection>', 'exec'),
         namespace)
    return namespace


def credit(namespace, allocator, cam, event):
    calls = []

    def gpu_completed(*args, **kwargs):
        calls.append((args, kwargs))
        return event

    namespace.update(
        budget_allocator=allocator, viewpoint_cam=cam,
        r4_flow=SimpleNamespace(gpu_completed=gpu_completed),
        gaussians=SimpleNamespace(_r3_last_optimizer_result=object()),
        loss=torch.tensor(0.0), _r4_effective=True, iteration=0,
        _r4_selection={'event_id': 1}, torch=torch)
    exec(compile(region(CREDIT_START, CREDIT_END), '<n5-credit>', 'exec'), namespace)
    return calls


def startup_guard(allocator, r4_flow):
    namespace = dict(budget_allocator=allocator, r4_flow=r4_flow)
    exec(compile(region(GUARD_START, GUARD_END), '<n5-startup>', 'exec'), namespace)


def uids(cams):
    return [ts.BudgetAllocator._uid(cam) for cam in cams]


def legacy_pick(stack, args):
    """The exact frozen N5 ctl sampler branch (recent-bias, no Provider)."""
    if (args.recent_sampling_window > 0
            and random.random() < args.sample_recent_prob
            and stack):
        k = min(int(args.recent_sampling_window), len(stack))
        start = len(stack) - k
        pick = random.randint(start, len(stack) - 1)
    else:
        pick = random.randint(0, len(stack) - 1)
    return stack.pop(pick)


def test_n0_preserves_legacy():
    # Frozen N5 ctl branch: recent_sampling_window=12, sample_recent_prob=0.8.
    args = legacy_args(recent_sampling_window=12, sample_recent_prob=0.8)
    allocator = ts.BudgetAllocator(args)
    assert allocator.provider_priority_n == 0
    assert allocator._provider_completions is None and not allocator._provider_attempted
    calls = []
    with tempfile.TemporaryDirectory(prefix='n5-n0-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(16):
            add(provider, i, i)
        provider.get_train_priority_cameras = lambda: calls.append(1) or []
        base_stack = provider.get_train_cameras()
        real = uids(base_stack)

        observations = []
        for _ in range(64):
            stack = list(base_stack)
            random.seed(1234)
            ns = run_selection(selection_namespace(allocator, provider, stack, args))
            observations.append((ts.BudgetAllocator._uid(ns['viewpoint_cam']),
                                 random.getstate(), uids(stack),
                                 ns['_budget_tag']))
            assert len(stack) == len(base_stack) - 1

        legacy = []
        for _ in range(64):
            stack = list(base_stack)
            random.seed(1234)
            cam = legacy_pick(stack, args)
            legacy.append((ts.BudgetAllocator._uid(cam), random.getstate(),
                           uids(stack), ''))
        assert calls == [], 'N=0 must not call the Provider priority API'
        assert observations == legacy, 'N=0 selection/RNG stream differs from legacy'
        assert real == uids(base_stack)
    check('N=0 no Provider call, byte-identical legacy recent-bias selection/RNG stream')


def test_live_candidate_and_bounded_rotation():
    args = legacy_args(provider_new_frame_priority_n=5)
    allocator = ts.BudgetAllocator(args)
    with tempfile.TemporaryDirectory(prefix='n5-live-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(32):
            add(provider, i, i)
        stack = provider.get_train_cameras()
        assert set(uids(stack)) == set(range(32))
        for i in range(32, 40):
            add(provider, i, i)
        add(provider, 1000, 100, split='test')
        add(provider, 1001, 101, split='test')

        live = uids(provider.get_train_priority_cameras())
        assert live == list(range(8, 40)), live
        assert 1000 not in live and 1001 not in live, 'test frames entered the train window'
        assert 0 not in live and 7 not in live, 'evicted frames remained in the train window'

        # The earliest live deficit frame is eligible even though it is cached.
        ns = run_selection(selection_namespace(allocator, provider, stack, args))
        first = ns['viewpoint_cam']
        assert ts.BudgetAllocator._uid(first) == 8, uids([first])
        assert ns['_budget_tag'] == 'provider_priority'
        assert 8 not in uids(stack), '_take_stack_camera did not remove the cached occurrence'

        # A skip does not credit; the same candidate rotates out for this round.
        calls = credit(ns, allocator, first,
                       {'stage': 'skip', 'reason': 'no_parameter_change'})
        assert calls and calls[-1][0][0] is first, 'production assignment was not exercised'
        assert allocator._provider_count(first)[0] == 0
        ns = run_selection(selection_namespace(allocator, provider, stack, args))
        assert ts.BudgetAllocator._uid(ns['viewpoint_cam']) == 9

        # Every live candidate is attempted at most once per bounded round, in
        # acceptance order.  Refill the cache so every selection has a fallback.
        attempted = {8, 9}
        for expected in range(10, 40):
            ns = run_selection(selection_namespace(allocator, provider, stack, args))
            assert ns['_budget_tag'] == 'provider_priority'
            assert ts.BudgetAllocator._uid(ns['viewpoint_cam']) == expected
            attempted.add(expected)
            stack = provider.get_train_cameras()
        assert attempted == set(range(8, 40)), attempted
        ns = run_selection(selection_namespace(allocator, provider, stack, args))
        assert ns['_budget_tag'] != 'provider_priority', 'round did not fall back after all blocked'
        assert allocator._provider_attempted == set(), 'round was not reset'
        # The next round starts again from the earliest deficit frame: no loop ever
        # forces five completions and no candidate is starved permanently.
        ns = run_selection(selection_namespace(allocator, provider, stack, args))
        assert ts.BudgetAllocator._uid(ns['viewpoint_cam']) == 8

        # Requested UIDs never include test/evicted occurrences.
        seen = set()
        for _ in range(80):
            ns = run_selection(selection_namespace(allocator, provider, stack, args))
            if ns['_budget_tag'] == 'provider_priority':
                seen.add(ts.BudgetAllocator._uid(ns['viewpoint_cam']))
            stack = provider.get_train_cameras()
        assert seen <= set(range(8, 40)), 'priority selected a test/evicted occurrence: %s' % seen
        assert 1000 not in seen and 1001 not in seen

        # Real credit guard: five optimizer_completed events exhaust the quota.
        # Selection alone and skips never advance it.
        target = provider.get_train_cameras()[0]
        uid = ts.BudgetAllocator._uid(target)
        for index in range(5):
            credit(ns, allocator, target, {'stage': 'skip', 'reason': 'nonfinite'})
            assert allocator._provider_count(target)[0] == index
            credit(ns, allocator, target, {'stage': 'optimizer_completed'})
        assert allocator._provider_count(target)[0] == 5
        stats = allocator.provider_priority_stats()
        assert stats['completed'] >= 1 and stats['quota'] == 5
        ns = run_selection(selection_namespace(allocator, provider, stack, args))
        if ns['_budget_tag'] == 'provider_priority':
            assert ts.BudgetAllocator._uid(ns['viewpoint_cam']) != uid, 'exhausted frame re-selected'
    check('in-stack/out-of-stack live candidates, isolation, bounded round, completion-only quota')


def test_in_stack_deficit_and_new_arrival_order():
    """In-stack deficit frames are served; a new arrival never jumps an earlier debt."""
    args = legacy_args(provider_new_frame_priority_n=5)
    allocator = ts.BudgetAllocator(args)
    with tempfile.TemporaryDirectory(prefix='n5-stack-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(12):
            add(provider, i, i)
        stack = provider.get_train_cameras()
        assert set(uids(stack)) == set(range(12))

        # The first eleven in-stack deficit frames are selected in acceptance
        # order and removed from the cached stack once each.
        selected = []
        for expected in range(11):
            ns = run_selection(selection_namespace(allocator, provider, stack, args))
            assert ns['_budget_tag'] == 'provider_priority'
            assert ts.BudgetAllocator._uid(ns['viewpoint_cam']) == expected
            selected.append(expected)
            credit(ns, allocator, ns['viewpoint_cam'], {'stage': 'skip'})
            assert expected not in uids(stack)
        assert selected == list(range(11))
        assert set(uids(stack)) == {11}

        # A newly accepted frame is eligible in this round only after the earlier
        # in-stack debt (uid 11) has been attempted.
        add(provider, 12, 12)
        ns = run_selection(selection_namespace(allocator, provider, stack, args))
        assert ts.BudgetAllocator._uid(ns['viewpoint_cam']) == 11
        credit(ns, allocator, ns['viewpoint_cam'], {'stage': 'skip'})
        ns = run_selection(selection_namespace(allocator, provider, stack, args))
        assert ts.BudgetAllocator._uid(ns['viewpoint_cam']) == 12
        assert ns['_budget_tag'] == 'provider_priority'
        credit(ns, allocator, ns['viewpoint_cam'], {'stage': 'skip'})

        # All live frames attempted once: fall back for this iteration, clear the
        # round, and start the next round at the earliest deficit again.
        stack = provider.get_train_cameras()
        ns = run_selection(selection_namespace(allocator, provider, stack, args))
        assert ns['_budget_tag'] != 'provider_priority'
        assert allocator._provider_attempted == set()
        ns = run_selection(selection_namespace(allocator, provider, stack, args))
        assert ts.BudgetAllocator._uid(ns['viewpoint_cam']) == 0
    check('in-stack deficit served once; new arrival waits for earlier debt; round fallback')


def test_credit_return_contract():
    from utils import tmr_flow

    class FakeFlow:
        def event(self, stage, occurrence_id=None, **details):
            return dict(stage=stage, occurrence_id=occurrence_id, **details)

    row = tmr_flow.emit(FakeFlow(), 'optimizer_completed', None, iteration=7)
    assert row['stage'] == 'optimizer_completed', row
    source = Path(tmr_flow.__file__).read_text()
    start = source.index('    def gpu_completed(')
    end = source.index('    def capture(', start)
    block = source[start:end]
    assert block.count("'optimizer_completed'") == 1
    assert (block.index('if not step_result.changed:')
            < block.index('if finite_loss and effective_gradient:')
            < block.index('self.rgb_update_seq += 1'))
    check('emit/gpu_completed return contract: only changed+finite+effective completes')


def test_weak_completion_history():
    allocator = ts.BudgetAllocator(legacy_args(provider_new_frame_priority_n=5))
    ns = {}
    with tempfile.TemporaryDirectory(prefix='n5-weak-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(32):
            add(provider, i, i)
        for cam in provider.get_train_priority_cameras()[:8]:
            credit(ns, allocator, cam, {'stage': 'optimizer_completed'})
        del cam  # the loop variable itself would keep the last occurrence alive
        for key in ('viewpoint_cam', 'r4_flow', 'gaussians', 'loss', '_r4_selection'):
            ns.pop(key, None)  # closure/call arguments would also keep occurrences
        assert allocator.provider_priority_stats()['n'] == 8
        assert provider._history is None, 'test unexpectedly enabled disk history'
        for i in range(32, 72):
            add(provider, i, i)
        import gc
        gc.collect()
        remaining = {ts.BudgetAllocator._uid(cam) for cam in allocator._provider_completions}
        assert not (remaining & set(range(40))), 'evicted occurrences retained: %s' % remaining
        allocator.provider_priority_candidate(provider, provider.get_train_cameras())
        live = set(uids(provider.get_train_priority_cameras()))
        assert allocator._provider_attempted <= live
    check('weak completion keys and UID-only rotation retain no evicted image/history')


def test_startup_guard_and_knob_exclusivity():
    allocator = ts.BudgetAllocator(legacy_args(provider_new_frame_priority_n=5))
    failed = False
    try:
        startup_guard(allocator, None)
    except ValueError as exc:
        failed = '--tmr_r4_dir' in str(exc)
    if not failed:
        raise AssertionError('N5 startup guard did not fail closed without --tmr_r4_dir')
    startup_guard(ts.BudgetAllocator(legacy_args()), None)  # N=0 is allowed
    startup_guard(ts.BudgetAllocator(legacy_args(provider_new_frame_priority_n=5)),
                  object())  # ledger present is allowed
    try:
        ts.BudgetAllocator(legacy_args(new_frame_priority_n=1,
                                       provider_new_frame_priority_n=5))
        raise AssertionError('legacy and Provider quotas were both accepted')
    except ValueError as exc:
        assert 'mutually exclusive' in str(exc)
    from tm_budget_v2_runner import _train_effective_args
    effective = _train_effective_args(['--provider_new_frame_priority_n', '5'])
    assert effective['provider_new_frame_priority_n'] == 5
    assert _train_effective_args([])['provider_new_frame_priority_n'] == 0
    check('startup fails closed without R4 ledger; knobs exclusive; argv effective')


def test_take_stack_camera():
    with tempfile.TemporaryDirectory(prefix='n5-take-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(4):
            add(provider, i, i)
        stack = provider.get_train_cameras()
        target = stack[2]
        kept = ts._take_stack_camera(stack, target)
        assert kept is target
        assert uids(stack) == [0, 1, 3], uids(stack)
        missing = add(provider, 9, 9)
        assert ts._take_stack_camera(stack, missing) is missing
        assert uids(stack) == [0, 1, 3]
    check('_take_stack_camera removes exactly the selected cached occurrence')


def main():
    torch.manual_seed(0)
    assert not torch.cuda.is_available(), 'this check must run without a CUDA device'
    # Test-local device shim: Camera.__init__ calls Tensor.cuda(); identity keeps
    # the real Camera/Provider code on CPU and never initialises CUDA.
    with mock.patch.object(torch.Tensor, 'cuda', lambda value, *a, **k: value):
        test_n0_preserves_legacy()
        test_live_candidate_and_bounded_rotation()
        test_in_stack_deficit_and_new_arrival_order()
        test_weak_completion_history()
        test_startup_guard_and_knob_exclusivity()
        test_credit_return_contract()
        test_take_stack_camera()
    print('N5 CPU CHECKS PASSED: %d' % len(PASSED))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
