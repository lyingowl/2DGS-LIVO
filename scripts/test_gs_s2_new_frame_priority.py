#!/usr/bin/env python3
"""GS-S2 targeted CPU checks for the N=1 new-frame single priority attempt.

No CUDA device, ROS master, bag replay or training process is started.  The
production selection block is extracted verbatim from ``train_slam.py`` and
executed against the real ``scene.CameraProvider`` deque and the real
``BudgetAllocator``.  Run with ``CUDA_VISIBLE_DEVICES=""``.

Covered:
* a newly accepted live frame is visible on the very next selection even when
  the cached ``viewpoint_stack`` is non-empty;
* N=1 gives each occurrence one priority attempt only; a skip/cancel does not
  credit a completion and does not let the same frame preempt again;
* a real ``optimizer_completed`` credits the quota and ends priority eligibility;
* test frames and evicted frames are never candidates, and the UID attempt set
  is pruned when the window moves;
* N=0 never calls the Provider priority API and preserves the legacy path;
* N>1 keeps the original per-round rotation (compatibility).
"""
from contextlib import contextmanager
from pathlib import Path
import queue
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

PASSED = []


def check(name):
    PASSED.append(name)
    print('GS-S2 CPU CHECK PASS: %s' % name)


def region(start_marker, end_marker):
    text = SOURCE.read_text()
    if text.count(start_marker) != 1:
        raise AssertionError('marker is not unique: %r' % start_marker)
    start = text.index(start_marker)
    end = text.index(end_marker, start) + len(end_marker)
    return dedent(text[start:end])


def frame(uid, height=12, width=16):
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image.reshape(-1)[:8] = np.frombuffer(int(uid).to_bytes(8, 'little'), dtype=np.uint8)
    return {'image': image, 'pose': np.eye(4, dtype=np.float32),
            'ts': float(uid), 'header_ts': float(uid), 'odom_header_ts': float(uid)}


def make_provider(directory):
    return scene.CameraProvider(
        queue.Queue(), str(directory), 32., 32., 16., 12., 32, 24,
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


def args(**overrides):
    base = dict(new_frame_priority_n=0, provider_new_frame_priority_n=0,
                history_replay_every=0, mixed_batch=False, mixed_batch_period=10,
                mixed_latest_ratio=0.6, mixed_covisible_ratio=0.2,
                covisible_window=8, recent_sampling_window=0,
                sample_recent_prob=0.0, mixed_batch_debug=False)
    base.update(overrides)
    return SimpleNamespace(**base)


def run_selection(allocator, provider, stack, slam_args, seed=0):
    namespace = dict(budget_allocator=allocator, camera_provider=provider,
                     viewpoint_stack=stack, slam_args=slam_args, iteration=0,
                     mixed_batch_step=0, randint=random.Random(seed).randint,
                     random=random.Random(seed).random,
                     _take_stack_camera=ts._take_stack_camera, rospy=ts.rospy)
    exec(compile(region(SELECTION_START, SELECTION_END), '<gs-s2-selection>', 'exec'),
         namespace)
    return namespace


def credit(allocator, cam, event):
    calls = []

    def gpu_completed(*unused, **unused_kw):
        calls.append(1)
        return event

    namespace = dict(
        budget_allocator=allocator, viewpoint_cam=cam,
        r4_flow=SimpleNamespace(gpu_completed=gpu_completed),
        gaussians=SimpleNamespace(_r3_last_optimizer_result=object()),
        loss=torch.tensor(0.0), _r4_effective=True, iteration=0,
        _r4_selection={'event_id': 1}, torch=torch)
    exec(compile(region(CREDIT_START, CREDIT_END), '<gs-s2-credit>', 'exec'),
         namespace)
    assert calls, 'production credit block was not exercised'


def uid(cam):
    return ts.BudgetAllocator._uid(cam)


def test_nonempty_stack_new_frame_is_next():
    allocator = ts.BudgetAllocator(args(provider_new_frame_priority_n=1))
    with tempfile.TemporaryDirectory(prefix='gs-s2-visible-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(8):
            add(provider, i, i)
        # Give every older frame its one effective update; the old cached stack
        # is still non-empty, so this is exactly the GS-Q2 wait condition.
        for cam in provider.get_train_priority_cameras():
            allocator.note_effective_completion(cam)
        stack = provider.get_train_cameras()
        assert [uid(c) for c in stack] == list(range(8))
        add(provider, 8, 8)
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=1))
        assert uid(ns['viewpoint_cam']) == 8, uid(ns['viewpoint_cam'])
        assert ns['_budget_tag'] == 'provider_priority'
        assert len(stack) == 8, 'the old cached stack must remain usable'
    check('non-empty cached stack: the new live frame is selected next')


def test_single_attempt_after_skip():
    allocator = ts.BudgetAllocator(args(provider_new_frame_priority_n=1))
    with tempfile.TemporaryDirectory(prefix='gs-s2-skip-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(8):
            add(provider, i, i)
        for cam in provider.get_train_priority_cameras():
            allocator.note_effective_completion(cam)
        stack = provider.get_train_cameras()
        add(provider, 8, 8)
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=1))
        first = ns['viewpoint_cam']
        assert uid(first) == 8
        # Skip and no_parameter_change are not effective completions.
        credit(allocator, first, {'stage': 'skip', 'reason': 'no_parameter_change'})
        assert allocator._provider_count(first)[0] == 0
        assert 8 in allocator._provider_attempted_lifetime
        # The failed frame must not preempt again; the legacy path is used.
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=1))
        assert ns['_budget_tag'] == '', ns['_budget_tag']
        assert uid(ns['viewpoint_cam']) != 8, 'skipped frame preempted again'
        # A stop/cancel is also a non-completion: no retry on the next call.
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=1))
        assert uid(ns['viewpoint_cam']) != 8
        assert allocator._provider_attempted_lifetime == {8}
    check('N=1: skip/cancel consumes the single attempt; no repeated preemption')


def test_effective_completion_ends_priority():
    allocator = ts.BudgetAllocator(args(provider_new_frame_priority_n=1))
    with tempfile.TemporaryDirectory(prefix='gs-s2-done-') as directory, \
            quiet_provider(directory) as provider:
        add(provider, 0, 0)
        for cam in provider.get_train_priority_cameras():
            allocator.note_effective_completion(cam)
        stack = provider.get_train_cameras()
        add(provider, 1, 1)
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=1))
        assert uid(ns['viewpoint_cam']) == 1
        credit(allocator, ns['viewpoint_cam'], {'stage': 'optimizer_completed'})
        assert allocator._provider_count(ns['viewpoint_cam'])[0] == 1
        # Quota reached: the frame is no longer a priority candidate.
        assert 1 not in {uid(c) for c in provider.get_train_priority_cameras()
                         if allocator._provider_count(c)[0] < 1}
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=1))
        assert ns['_budget_tag'] == ''
        assert uid(ns['viewpoint_cam']) == 0
    check('N=1: only optimizer_completed credits and ends eligibility')


def test_test_and_evicted_isolation():
    allocator = ts.BudgetAllocator(args(provider_new_frame_priority_n=1))
    with tempfile.TemporaryDirectory(prefix='gs-s2-window-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(32):
            add(provider, i, i)
        for cam in provider.get_train_priority_cameras():
            allocator.note_effective_completion(cam)
        add(provider, 1000, 100, split='test')
        add(provider, 1001, 101, split='test')
        # Evict the oldest 8 by accepting 8 newer train frames.
        for i in range(32, 40):
            add(provider, i, i)
        live = [uid(c) for c in provider.get_train_priority_cameras()]
        assert live == list(range(8, 40)), live
        assert 1000 not in live and 1001 not in live
        stack = provider.get_train_cameras()
        seen = set()
        for _ in range(8):
            ns = run_selection(allocator, provider, stack, args(
                provider_new_frame_priority_n=1))
            if ns['_budget_tag'] == 'provider_priority':
                seen.add(uid(ns['viewpoint_cam']))
            credit(allocator, ns['viewpoint_cam'], {'stage': 'optimizer_completed'})
            stack = provider.get_train_cameras()
        assert seen <= set(range(8, 40)), seen
        assert 1000 not in seen and 1001 not in seen
        assert allocator._provider_attempted_lifetime <= set(range(8, 40))
    check('test/evicted frames are never priority candidates; UID set is pruned')


def test_n0_preserves_legacy():
    allocator = ts.BudgetAllocator(args())
    with tempfile.TemporaryDirectory(prefix='gs-s2-n0-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(8):
            add(provider, i, i)
        calls = []
        provider.get_train_priority_cameras = lambda: calls.append(1) or []
        stack = provider.get_train_cameras()
        ns = run_selection(allocator, provider, stack, args())
        assert calls == []
        assert ns['_budget_tag'] == ''
        assert allocator._provider_completions is None
        assert allocator._provider_attempted_lifetime is None
    check('N=0 makes no Provider call and keeps the legacy path')


def test_n5_round_rotation_compatibility():
    allocator = ts.BudgetAllocator(args(provider_new_frame_priority_n=5))
    with tempfile.TemporaryDirectory(prefix='gs-s2-n5-') as directory, \
            quiet_provider(directory) as provider:
        for i in range(3):
            add(provider, i, i)
        stack = provider.get_train_cameras()
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=5))
        assert uid(ns['viewpoint_cam']) == 0
        credit(allocator, ns['viewpoint_cam'], {'stage': 'skip'})
        # N>1 keeps the per-round rotation: the next candidate follows in order.
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=5))
        assert uid(ns['viewpoint_cam']) == 1
        assert allocator._provider_attempted_lifetime is None
        credit(allocator, ns['viewpoint_cam'], {'stage': 'skip'})
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=5))
        assert uid(ns['viewpoint_cam']) == 2
        credit(allocator, ns['viewpoint_cam'], {'stage': 'skip'})
        # Round exhausted -> fallback, then the next round restarts at uid 0.
        stack = provider.get_train_cameras()  # production refills when empty
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=5))
        assert ns['_budget_tag'] == ''
        assert allocator._provider_attempted == set()
        ns = run_selection(allocator, provider, stack, args(
            provider_new_frame_priority_n=5))
        assert uid(ns['viewpoint_cam']) == 0
    check('N>1 keeps the original round rotation')


def main():
    torch.manual_seed(0)
    assert not torch.cuda.is_available(), 'this check must run without a CUDA device'
    with mock.patch.object(torch.Tensor, 'cuda', lambda value, *a, **k: value):
        test_nonempty_stack_new_frame_is_next()
        test_single_attempt_after_skip()
        test_effective_completion_ends_priority()
        test_test_and_evicted_isolation()
        test_n0_preserves_legacy()
        test_n5_round_rotation_compatibility()
    print('GS-S2 CPU CHECKS PASSED: %d' % len(PASSED))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
