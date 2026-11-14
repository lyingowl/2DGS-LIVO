#!/usr/bin/env python3
"""GS-B5 minimal CPU check: pool rules, OFF compatibility and wiring order.

No CUDA training, no ROS graph and no bag.  It imports the two task modules and
uses synthetic Camera-like objects; it does not touch checkpoints or output
images.  Run with the gs environment plus the ROS Python path.
"""
import argparse
import ast
import csv
import importlib.util
import json
import math
import random
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), '/opt/ros/noetic/lib/python3/dist-packages']
sys.path.insert(0, str(ROOT / 'scripts'))

import train_slam  # noqa: E402


def _load_pool_module():
    spec = importlib.util.spec_from_file_location(
        'gs_b5_representative_replay', ROOT / 'scene/representative_replay.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REP = _load_pool_module()


class StubCamera:
    def __init__(self, uid, source_time, rotation=None, center=(0.0, 0.0, 0.0)):
        self.uid = int(uid)
        self.frame_uid = int(uid)
        self.header_ts = float(source_time)
        self.ts = float(source_time)
        rotation = np.eye(3) if rotation is None else np.asarray(rotation, float)
        # Project Camera convention: center = -R @ T, c2w rotation = R.
        self.R = rotation
        self.T = -rotation.T @ np.asarray(center, float)


def rz(degrees):
    angle = math.radians(degrees)
    return np.array([[math.cos(angle), -math.sin(angle), 0.0],
                     [math.sin(angle), math.cos(angle), 0.0],
                     [0.0, 0.0, 1.0]])


class StubProvider:
    def __init__(self, stack):
        self._stack = list(stack)
        self.priority_calls = 0

    def get_train_priority_cameras(self):
        return list(self._stack)

    def get_train_cameras(self):
        return list(self._stack)


def args_namespace(**overrides):
    values = dict(
        new_frame_priority_n=0,
        provider_new_frame_priority_n=0,
        train_underbudget_selection=False,
        train_underbudget_target_updates=20,
        train_underbudget_max_stalled_attempts=3,
        history_replay_every=0,
        history_replay_enabled=False,
        history_replay_probability=0.3,
        history_replay_capacity=32,
        history_replay_log='',
        mixed_batch=False,
        mixed_batch_period=10,
        mixed_latest_ratio=0.6,
        mixed_covisible_ratio=0.2,
        mixed_batch_debug=False,
        covisible_window=8,
        recent_sampling_window=0,
        sample_recent_prob=0.0,
    )
    values.update(overrides)
    return type('Args', (), values)()


def original_chain(args, provider, stack):
    """Byte-for-byte replica of the pre-B5 legacy sampler used by the check."""
    forced_idx = None
    if (args.recent_sampling_window > 0
            and random.random() < args.sample_recent_prob
            and len(stack) > 0):
        k = min(int(args.recent_sampling_window), len(stack))
        start = len(stack) - k
        pick = random.randint(start, len(stack) - 1)
        return stack.pop(pick)
    return stack.pop(random.randint(0, len(stack) - 1))


def find_function(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    return None


def calls_in(node, attr_name):
    return [child for child in ast.walk(node)
            if isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and child.func.attr == attr_name]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)

    checks = []

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    # ── 1. geometry: CPU centre/rotation and the 30 deg == 1 m rule ────────
    w2c_rotation = rz(30.0)
    translation = np.array([1.0, 2.0, 3.0])
    cam = StubCamera(0, 0.0, rotation=w2c_rotation.T,
                     center=-w2c_rotation.T @ translation)
    center, rotation = REP.pose_from_camera(cam)
    check('pose_center_matches_w2c',
          np.allclose(center, -w2c_rotation.T @ translation, atol=1e-12),
          dict(center=center.tolist()))
    check('pose_rotation_matches_c2w',
          np.allclose(rotation, w2c_rotation.T, atol=1e-12))
    identity = dict(center=np.zeros(3), rotation=np.eye(3))
    d30 = REP.pose_distance(identity, dict(center=np.zeros(3), rotation=rz(30.0)))
    d180 = REP.pose_distance(identity, dict(center=np.zeros(3), rotation=rz(180.0)))
    d345 = REP.pose_distance(identity, dict(center=np.array([3.0, 4.0, 0.0]),
                                            rotation=np.eye(3)))
    check('distance_30deg_is_1m', abs(d30 - 1.0) < 1e-9, d30)
    check('distance_180deg_is_6m', abs(d180 - 6.0) < 1e-9, d180)
    check('distance_3_4_5_is_5m', abs(d345 - 5.0) < 1e-9, d345)

    # ── 2. pool empty / add / duplicate / 33-candidate elimination ─────────
    pool = REP.RepresentativeReplayPool(capacity=32)
    check('empty_sample_none', pool.sample(0.5) is None)
    check('empty_sample_counted', pool.stats()['stats']['sample_empty'] == 1)
    for index in range(32):
        action = pool.offer(StubCamera(index, float(index),
                                       rotation=rz(index * 11.0),
                                       center=(float(index), 0.0, 0.0)))
        if action['action'] != 'add':
            check('pool_add_%d' % index, False, action)
            break
    check('pool_fills_to_32', pool.size() == 32)
    duplicate = pool.offer(StubCamera(0, 32.0))
    check('duplicate_offer_ignored', duplicate['action'] == 'duplicate')
    exact = pool.offer(StubCamera(200, 33.0, rotation=rz(0.0), center=(0.0, 0.0, 0.0)))
    check('exact_duplicate_pose_rejects_new',
          exact['action'] == 'reject_new' and exact['tie_rule'] == 'new_frame',
          exact)
    check('pool_never_exceeds_capacity', pool.size() == 32)
    near = pool.offer(StubCamera(201, 34.0, rotation=rz(180.0), center=(50.0, 0.0, 0.0)))
    check('distinct_offer_replaces_old',
          near['action'] == 'replace' and near['evicted_uid'] != 201, near)
    check('pool_still_32', pool.size() == 32)

    # Independent recomputation of the 33-candidate rule on a fresh pool.
    pool2 = REP.RepresentativeReplayPool(capacity=4)
    for index in range(4):
        pool2.offer(StubCamera(10 + index, float(index),
                               rotation=rz(index * 20.0),
                               center=(float(index), 0.0, 0.0)))
    new_cam = StubCamera(20, 10.0, rotation=rz(40.0), center=(4.0, 0.0, 0.0))
    before = pool2.members()
    event = pool2.offer(new_cam)
    expected_candidates = []
    for candidate in before:
        expected_candidates.append(dict(
            uid=int(candidate['uid']), source_time=float(candidate['source_time']),
            center=np.asarray(candidate['center'], float),
            rotation=np.asarray(candidate['rotation'], float)))
    new_center, new_rotation = REP.pose_from_camera(new_cam)
    expected_candidates.append(dict(uid=20, source_time=10.0,
                                    center=new_center, rotation=new_rotation))
    expected_nearest = {}
    for candidate in expected_candidates:
        expected_nearest[candidate['uid']] = min(
            REP.pose_distance(candidate, other)
            for other in expected_candidates if other is not candidate)
    best = min(expected_nearest.values())
    tied = [uid for uid, value in expected_nearest.items()
            if abs(value - best) <= 1e-12]
    expected_victim = 20 if 20 in tied else min(
        tied, key=lambda uid: next((c['source_time'], c['uid'])
                                   for c in expected_candidates
                                   if c['uid'] == uid))
    check('33_candidate_victim_matches_b4',
          int(event['evicted_uid']) == int(expected_victim),
          dict(event=event, expected_victim=expected_victim,
               nearest=expected_nearest))
    check('33_candidate_min_distance_matches',
          abs(float(event['min_distance']) - best) < 1e-12)

    # Tie between old members: delete the oldest (source_time, uid).
    tie_pool = REP.RepresentativeReplayPool(capacity=2)
    tie_pool.offer(StubCamera(1, 5.0, rotation=np.eye(3), center=(0.0, 0.0, 0.0)))
    tie_pool.offer(StubCamera(2, 1.0, rotation=np.eye(3), center=(0.0, 0.0, 0.0)))
    tie_event = tie_pool.offer(StubCamera(3, 9.0, rotation=rz(90.0),
                                         center=(9.0, 0.0, 0.0)))
    check('oldest_tie_deleted',
          tie_event['action'] == 'replace'
          and int(tie_event['evicted_uid']) == 2
          and tie_event['tie_rule'] == 'old_source_time_uid',
          tie_event)

    # Uniform index, no RNG consumption.
    index_pool = REP.RepresentativeReplayPool(capacity=5)
    for index in range(5):
        index_pool.offer(StubCamera(index, float(index)))
    state_before = random.getstate()
    got = []
    for value in (0.0, 0.5, 0.999999, 1.0, -0.2):
        member, index, size = index_pool.sample_meta(value)
        got.append((int(member.uid), index, size))
    check('uniform_floor_index',
          got[0][1] == 0 and got[1][1] == 2 and got[2][1] == 4
          and got[3][1] == 4 and got[4][1] == 0,
          got)
    check('pool_does_not_consume_rng', random.getstate() == state_before)

    # ── 3. OFF: no pool, no RNG, exact legacy chain ─────────────────────────
    off_args = args_namespace(history_replay_enabled=False)
    off_alloc = train_slam.BudgetAllocator(off_args, replay_pool=None)
    check('off_no_pool', off_alloc._replay_pool is None)
    check('off_no_replay_rng',
          off_alloc._replay_p_rng is None and off_alloc._replay_u_rng is None)
    state_before = random.getstate()
    draws = [off_alloc.history_replay_draw() for _ in range(100)]
    check('off_draw_none', all(value is None for value in draws))
    check('off_draw_does_not_consume_rng', random.getstate() == state_before)
    check('off_history_stats_zero',
          all(value == 0 for value in off_alloc._replay_stats.values()),
          off_alloc._replay_stats)

    chain_ok = True
    chain_detail = []
    for seed_value in range(10):
        stack_a = [StubCamera(100 + index, float(index)) for index in range(5)]
        stack_b = [StubCamera(100 + index, float(index)) for index in range(5)]
        random.seed(seed_value)
        expected = original_chain(off_args, None, stack_a)
        expected_state = random.getstate()
        random.seed(seed_value)
        alloc = train_slam.BudgetAllocator(off_args, replay_pool=None)
        cam, tag, mixed_step, draw = train_slam._choose_viewpoint_camera(
            off_args, alloc, StubProvider(stack_b), stack_b, 0, 1)
        chain_ok = chain_ok and (int(cam.uid) == int(expected.uid)
                                 and random.getstate() == expected_state
                                 and tag == '' and draw is None)
        chain_detail.append(dict(seed=seed_value, expected=expected.uid,
                                 got=cam.uid, tag=tag))
    check('off_chain_identical_to_b1', chain_ok, chain_detail)

    # B1/S4 default recent-bias branch (window 12, probability 0.8).
    recent_args = args_namespace(history_replay_enabled=False,
                                 recent_sampling_window=12,
                                 sample_recent_prob=0.8)
    recent_ok = True
    recent_detail = []
    for seed_value in range(20):
        stack_a = [StubCamera(200 + index, float(index)) for index in range(20)]
        stack_b = [StubCamera(200 + index, float(index)) for index in range(20)]
        random.seed(seed_value)
        expected = original_chain(recent_args, None, stack_a)
        expected_state = random.getstate()
        random.seed(seed_value)
        alloc = train_slam.BudgetAllocator(recent_args, replay_pool=None)
        cam, tag, mixed_step, draw = train_slam._choose_viewpoint_camera(
            recent_args, alloc, StubProvider(stack_b), stack_b, 0, 1)
        recent_ok = recent_ok and (int(cam.uid) == int(expected.uid)
                                   and random.getstate() == expected_state
                                   and tag == '' and draw is None)
        recent_detail.append(dict(seed=seed_value, expected=expected.uid,
                                  got=cam.uid))
    check('off_recent_branch_identical_to_b1', recent_ok, recent_detail)
    check('off_no_log_path', off_args.history_replay_log == '')

    # ── 4. ON: independent seed0/seed1 streams, empty pool advances both ──
    on_args = args_namespace(history_replay_enabled=True,
                             history_replay_probability=0.3,
                             history_replay_log='')
    empty_pool = REP.RepresentativeReplayPool(capacity=32)
    on_alloc = train_slam.BudgetAllocator(on_args, replay_pool=empty_pool)
    ref_p = random.Random(0)
    ref_u = random.Random(1)
    p_values, u_values = [], []
    for _ in range(20):
        draw = on_alloc.history_replay_draw()
        p_values.append(draw['p'])
        u_values.append(draw['u'])
        check_empty = (draw['hit'] == (draw['p'] < 0.3))
        if not check_empty:
            check('hit_rule', False)
    check('independent_seed0_seed1',
          p_values == [ref_p.random() for _ in range(20)]
          and u_values == [ref_u.random() for _ in range(20)])
    check('p_u_streams_differ', p_values != u_values)
    check('empty_pool_advances_both',
          on_alloc._replay_stats['draws'] == 20
          and on_alloc._replay_stats['selected'] == 0)
    check('empty_hits_counted',
          on_alloc._replay_stats['pool_empty']
          == sum(1 for value in p_values if value < 0.3))
    state_before = random.getstate()
    on_alloc.history_replay_draw()
    check('on_draw_does_not_consume_legacy_rng', random.getstate() == state_before)

    # One-member pool + probability 1: hit returns that member, provider not called.
    one_pool = REP.RepresentativeReplayPool(capacity=32)
    one_cam = StubCamera(777, 1.0)
    one_pool.offer(one_cam)
    forced_args = args_namespace(history_replay_enabled=True,
                                 history_replay_probability=1.0,
                                 provider_new_frame_priority_n=1,
                                 history_replay_log='')
    forced_alloc = train_slam.BudgetAllocator(forced_args, replay_pool=one_pool)
    forced_alloc._provider_completions = __import__('weakref').WeakKeyDictionary()
    provider = StubProvider([StubCamera(1, 0.0)])
    calls = []
    forced_alloc.provider_priority_candidate = (
        lambda *a, **k: calls.append(1) or None)
    stack = [StubCamera(1, 0.0), StubCamera(2, 2.0)]
    cam, tag, mixed_step, draw = train_slam._choose_viewpoint_camera(
        forced_args, forced_alloc, provider, stack, 0, 1)
    check('hit_returns_pool_member', int(cam.uid) == 777 and tag == 'history')
    check('hit_does_not_prefetch_provider', calls == [],
          dict(provider_calls=len(calls)))
    check('hit_sample_index_matches_floor',
          draw['sample_index'] == int(math.floor(draw['u'] * draw['sample_pool_size'])))

    with tempfile.TemporaryDirectory() as temp_dir:
        log_path = Path(temp_dir) / 'history.csv'
        forced_alloc._replay_log_path = str(log_path)
        forced_alloc.note_history_replay(1, cam, tag, draw, provider)
        rows = list(csv.DictReader(open(log_path)))
        forced_alloc.close_history_replay_log()
        check('history_log_written',
              len(rows) == 1 and rows[0]['replay'] == 'True'
              and int(rows[0]['sample_index']) == draw['sample_index'],
              rows)

    # OFF provider path must not offer: static AST gate.
    scene_tree = ast.parse((ROOT / 'scene/__init__.py').read_text())
    append_fn = find_function(scene_tree, '_append_accepted_camera')
    offer_calls = calls_in(append_fn, 'offer') if append_fn is not None else []
    offer_lines = [node.lineno for node in offer_calls]
    split_if = None
    for node in ast.walk(append_fn or ast.Module(body=[], type_ignores=[])):
        if isinstance(node, ast.If):
            try:
                source = ast.unparse(node.test)
            except Exception:
                continue
            if source == 'is_test_frame':
                split_if = node
                break
    train_branch_offer = False
    test_branch_offer = False
    if split_if is not None and offer_calls:
        for node in offer_calls:
            in_test = any(min(getattr(n, 'lineno', 10**9) for n in ast.walk(stmt)) <= node.lineno
                          <= max(getattr(n, 'lineno', 0) for n in ast.walk(stmt))
                          for stmt in split_if.body)
            in_train = any(min(getattr(n, 'lineno', 10**9) for n in ast.walk(stmt)) <= node.lineno
                           <= max(getattr(n, 'lineno', 0) for n in ast.walk(stmt))
                           for stmt in split_if.orelse)
            test_branch_offer = test_branch_offer or in_test
            train_branch_offer = train_branch_offer or in_train
    check('offer_only_in_train_branch',
          bool(offer_calls) and train_branch_offer and not test_branch_offer,
          dict(offer_lines=offer_lines))

    # Selection order: history draw must be before the Provider-priority call.
    train_tree = ast.parse((ROOT / 'train_slam.py').read_text())
    choose_fn = find_function(train_tree, '_choose_viewpoint_camera')
    draw_lines = [node.lineno for node in calls_in(choose_fn, 'history_replay_draw')]
    provider_lines = [node.lineno for node in calls_in(
        choose_fn, 'provider_priority_candidate')]
    check('history_before_provider_priority',
          bool(draw_lines) and bool(provider_lines)
          and min(draw_lines) < min(provider_lines),
          dict(draw=draw_lines, provider=provider_lines))
    draw_fn = find_function(train_tree, 'history_replay_draw')
    draw_body = list(draw_fn.body) if draw_fn is not None else []
    if draw_body and isinstance(draw_body[0], ast.Expr) and isinstance(
            getattr(draw_body[0], 'value', None), ast.Constant):
        draw_body = draw_body[1:]
    guard = ast.unparse(draw_body[0]) if draw_body else ''
    check('draw_guarded_by_enabled_flag',
          'history_replay_enabled' in guard and 'return' in guard, guard)
    argparse_text = (ROOT / 'train_slam.py').read_text()
    check('argparse_default_off',
          "'--history_replay_enabled', action='store_true', default=False"
          in argparse_text)
    allocator_class = next((node for node in ast.walk(train_tree)
                            if isinstance(node, ast.ClassDef)
                            and node.name == 'BudgetAllocator'), None)
    allocator_init = next((node for node in (allocator_class.body if allocator_class else [])
                           if isinstance(node, ast.FunctionDef)
                           and node.name == '__init__'), None)
    init_source = ast.get_source_segment(argparse_text, allocator_init) if allocator_init else ''
    check('allocator_accepts_pool',
          'replay_pool=None' in init_source
          and 'replay_pool=_replay_pool' in argparse_text)
    check('lazy_pool_import',
          'from scene.representative_replay import RepresentativeReplayPool'
          in argparse_text)

    payload = dict(
        schema='gs-b5-cpu-check-v1',
        checks=checks,
        passed=sum(1 for item in checks if item['ok']),
        failed=[item['name'] for item in checks if not item['ok']],
        total=len(checks),
        limitations=[
            'Synthetic Camera-like objects; no CUDA/ROS graph/bag.',
            'Provider offer placement is checked by AST, not by an online run.',
            'A single CPU check does not prove statistical equivalence; it only '
            'checks the frozen module rules and OFF path.',
        ],
    )
    payload['ok'] = not payload['failed']
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
