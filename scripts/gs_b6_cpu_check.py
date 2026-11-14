#!/usr/bin/env python3
"""GS-B6 minimal CPU wiring check (no CUDA training, no ROS graph, no bag).

Scope is deliberately narrow: seed0 replay equivalence to B5, seed1 global and
substream wiring, OFF no-RNG, and source-copy entry.  It does not retest the
already-reviewed B5 pool/selection algorithm.
"""
import argparse
import ast
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), '/opt/ros/noetic/lib/python3/dist-packages']
sys.path.insert(0, str(ROOT / 'scripts'))

import numpy as np  # noqa: E402
import torch  # noqa: E402

import train_slam  # noqa: E402
from scene.representative_replay import RepresentativeReplayPool  # noqa: E402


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
        seed=0,
    )
    values.update(overrides)
    return type('Args', (), values)()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    parser.add_argument('--expected-root', default=str(ROOT))
    args = parser.parse_args(argv)
    expected_root = Path(args.expected_root).resolve()
    checks = []

    def check(name, ok, detail=None):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    # ── 1. source-copy entry ───────────────────────────────────────────────
    module_path = Path(train_slam.__file__).resolve()
    check('entry_train_slam_in_copy', module_path == (ROOT / 'train_slam.py').resolve(),
          str(module_path))
    check('root_is_expected_copy', ROOT.resolve() == expected_root, str(ROOT))
    check('copy_calib_exists', (ROOT / 'config/pinhole_m3dgr.yaml').is_file())
    check('copy_runner_exists', (ROOT / 'scripts/gs_b6_runner.py').is_file())
    check('copy_eval_exists', (ROOT / 'scripts/gs_b1_eval_render.py').is_file())

    # ── 2. global seed actually reaches torch/numpy/random ────────────────
    for seed in (0, 1):
        train_slam._apply_global_seed(seed)
        torch_ok = torch.initial_seed() == seed
        np_state = np.random.get_state()
        py_state = random.getstate()
        # Recompute independent references after resetting to the same seed.
        np.random.seed(seed)
        expected_np = np.random.get_state()
        random.seed(seed)
        expected_py = random.getstate()
        np.random.set_state(np_state)
        random.setstate(py_state)
        check('global_seed_%d_torch' % seed, torch_ok, torch.initial_seed())
        check('global_seed_%d_numpy' % seed,
              np.array_equal(np_state[1], expected_np[1]))
        check('global_seed_%d_random' % seed, py_state == expected_py)

    source = (ROOT / 'train_slam.py').read_text()
    tree = ast.parse(source)
    apply_fn = next((node for node in ast.walk(tree)
                     if isinstance(node, ast.FunctionDef)
                     and node.name == '_apply_global_seed'), None)
    calls = []
    if apply_fn is not None:
        for node in ast.walk(apply_fn):
            if isinstance(node, ast.Call):
                calls.append(ast.unparse(node.func))
    check('global_seed_helper_uses_four_rngs',
          sorted(calls) == sorted(['int', 'torch.manual_seed',
                                   'torch.cuda.manual_seed_all',
                                   'np.random.seed', 'random_seed']), calls)
    call_lines = [node.lineno for node in ast.walk(tree)
                  if isinstance(node, ast.Call)
                  and isinstance(node.func, ast.Name)
                  and node.func.id == '_apply_global_seed']
    training_lines = [node.lineno for node in ast.walk(tree)
                      if isinstance(node, ast.Call)
                      and isinstance(node.func, ast.Name)
                      and node.func.id == 'training']
    check('global_seed_before_training',
          bool(call_lines) and bool(training_lines)
          and min(call_lines) < max(training_lines),
          dict(seed_calls=call_lines, training_calls=training_lines))
    check('seed_call_uses_args_seed',
          '_apply_global_seed(args.seed)' in source)

    # ── 3. replay substreams: seed0 == B5, seed1 == (1, 2) ────────────────
    def draws(seed, count=20):
        alloc = train_slam.BudgetAllocator(
            args_namespace(history_replay_enabled=True,
                           history_replay_log='', seed=seed),
            replay_pool=RepresentativeReplayPool(capacity=32))
        out = [alloc.history_replay_draw() for _ in range(count)]
        return alloc, out

    for seed, p_seed, u_seed in ((0, 0, 1), (1, 1, 2)):
        alloc, got = draws(seed)
        ref_p = random.Random(p_seed)
        ref_u = random.Random(u_seed)
        p_ok = all(abs(row['p'] - ref_p.random()) < 1e-15 for row in got)
        u_ok = all(abs(row['u'] - ref_u.random()) < 1e-15 for row in got)
        check('seed%d_p_stream' % seed, p_ok, p_seed)
        check('seed%d_u_stream' % seed, u_ok, u_seed)
        check('seed%d_substreams_differ' % seed,
              [row['p'] for row in got] != [row['u'] for row in got])
        check('seed%d_stats_seed' % seed,
              alloc._replay_seed == seed
              and alloc.history_replay_stats()['seed']['p_stream'] == p_seed
              and alloc.history_replay_stats()['seed']['u_stream'] == u_seed)

    alloc0, got0 = draws(0)
    b5_p = random.Random(0)
    b5_u = random.Random(1)
    check('seed0_equals_b5_sequence',
          [row['p'] for row in got0] == [b5_p.random() for _ in range(20)]
          and [row['u'] for row in got0] == [b5_u.random() for _ in range(20)])

    # ── 4. OFF: no replay RNG and no global RNG consumption ───────────────
    off_alloc = train_slam.BudgetAllocator(
        args_namespace(history_replay_enabled=False, seed=1), replay_pool=None)
    check('off_no_replay_rng',
          off_alloc._replay_p_rng is None and off_alloc._replay_u_rng is None)
    state_before = random.getstate()
    check('off_draw_none',
          all(off_alloc.history_replay_draw() is None for _ in range(50)))
    check('off_does_not_consume_rng', random.getstate() == state_before)
    check('off_stats_absent', off_alloc.history_replay_stats() is None)

    payload = dict(
        schema='gs-b6-cpu-check-v1',
        checks=checks,
        passed=sum(1 for item in checks if item['ok']),
        failed=[item['name'] for item in checks if not item['ok']],
        total=len(checks),
        limitations=[
            'Synthetic empty pool; no CUDA/ROS graph/bag.',
            'Only seed wiring and source-copy entry are checked; the B5 pool '
            'geometry/elimination behavior is already reviewed and not retested.',
            'This does not prove statistical equivalence or run-level identity.',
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
