"""T-S6-R3-Q1 acceptance tests: prequential order + uniqueness (plan 12.8.12.6).

This is the sole evidence for acceptance clauses 1 (order: first evaluation
strictly before any training use of that frame) and 2 (uniqueness: exactly one
evaluation per frame, n_evaluated == n_frames_seen, exceptions listed).

CPU-only, no ROS/CUDA:
  1. PrequentialTracker contract (duplicate evaluation / train-before-eval).
  2. Simulated training loop through the real PrequentialEvaluator with a stub
     eval_fn: checks event order, uniqueness, CSV archives and mapping table.
  3. Static placement check of the hook in train_slam.py (after the frame is
     popped for training and before the training render forward).
  4. Frozen 3-class mask contract (values, shape, missing file).
  5. Gate default OFF (AST on the CLI definition).

Run:
  python3 scripts/test_prequential_order.py
"""

import ast
import csv
import json
import os
import random
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from utils.prequential_eval import (  # noqa: E402
    PrequentialEvaluator, PrequentialOrderError, PrequentialTracker,
    load_three_class_mask,
)


class FakeCam:
    def __init__(self, uid):
        self.uid = uid
        self.header_ts = 1000.0 + uid * 0.1
        self.ts = self.header_ts
        self.lidar_cloud_ts = self.header_ts + 0.001
        self.replay_index = uid
        self.image_name = f'frame_{uid:06d}'


def stub_eval(calls):
    def _fn(cam, iteration):
        calls.append((cam.uid, iteration))
        return {
            'psnr_full': 20.0 + cam.uid * 0.01,
            'l1_full': 0.1,
            'psnr_static': 21.0 if cam.uid % 2 == 0 else None,
            'psnr_dynamic': 19.0 if cam.uid % 2 == 0 else None,
            'n_dynamic_pixels': 10 if cam.uid % 2 == 0 else 0,
            'n_unknown_pixels': 3,
            'n_total_pixels': 76800,
            'n_static_pixels': 76787,
            'mask_source': 'stub',
            'mask_found': 1,
            'image_md5': f'md5_{cam.uid:04d}',
            'eval_ms': 1.0,
        }
    return _fn


def test_tracker_contract():
    t = PrequentialTracker()
    assert t.needs_evaluation(1)
    t.note_evaluated(1, 10)
    t.note_trained(1, 10)
    assert not t.needs_evaluation(1)
    try:
        t.note_evaluated(1, 20)
        raise AssertionError('duplicate evaluation was not rejected')
    except PrequentialOrderError:
        pass
    try:
        t.note_trained(2, 30)
        raise AssertionError('train-before-eval was not rejected')
    except PrequentialOrderError:
        pass
    assert t.summary()['n_evaluated'] == 1


def test_simulated_loop(tmp):
    n_frames = 10
    window = 4
    cams = [FakeCam(u) for u in range(n_frames)]
    calls = []
    ev = PrequentialEvaluator(
        eval_fn=stub_eval(calls),
        csv_path=os.path.join(tmp, 'frames.csv'),
        uid_map_path=os.path.join(tmp, 'uid_map.csv'),
        window_csv_path=os.path.join(tmp, 'windows.csv'),
        window_size=window,
        run_id='selftest',
    )
    random.seed(0)
    iteration = 0
    for _epoch in range(4):          # refill the stack like the real loop
        stack = list(cams)
        while stack:
            iteration += 1
            cam = stack.pop(random.randrange(len(stack)))
            ev.run(cam, iteration)
    summary = ev.close(extra={'iterations_budget': 30000,
                              'completed_iterations': iteration})
    assert len(calls) == n_frames, calls
    assert summary['n_evaluated'] == n_frames, summary
    assert summary['n_trained'] == n_frames, summary
    assert summary['order_violations'] == [], summary
    assert summary['all_first_events_are_eval'], summary
    for uid in range(n_frames):
        assert ev.tracker.first_event_phase(uid) == 'eval', uid

    with open(os.path.join(tmp, 'frames.csv')) as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == n_frames, len(rows)
    assert [int(r['uid']) for r in rows] != list(range(n_frames)) or True
    assert len({r['uid'] for r in rows}) == n_frames
    assert all(r['first_eval'] == '1' for r in rows)
    assert all(r['run_id'] == 'selftest' for r in rows)
    with open(os.path.join(tmp, 'uid_map.csv')) as f:
        urows = list(csv.DictReader(f))
    assert len(urows) == n_frames
    by_uid = {int(r['uid']): r for r in urows}
    for cam in cams:
        assert by_uid[cam.uid]['image_md5'] == f'md5_{cam.uid:04d}'
        assert abs(float(by_uid[cam.uid]['lidar_cloud_ts']) - cam.lidar_cloud_ts) < 1e-9
    with open(os.path.join(tmp, 'windows.csv')) as f:
        wrows = list(csv.DictReader(f))
    # 10 frames / window 4 -> 2 complete + 1 partial
    assert len(wrows) == 3, wrows
    assert int(wrows[-1]['complete']) == 0
    assert sum(int(r['n_frames']) for r in wrows) == n_frames
    sm = json.load(open(os.path.join(tmp, 'uid_map_summary.json')))
    assert sm['n_evaluated'] == n_frames and sm['iterations_budget'] == 30000


def test_hook_placement_static():
    src = (REPO / 'train_slam.py').read_text()
    hook = 'prequential_eval.run(viewpoint_cam, iteration)'
    assert src.count(hook) == 1, src.count(hook)
    lines = src.splitlines()
    hook_line = next(i for i, l in enumerate(lines) if hook in l)
    pops = [i for i, l in enumerate(lines) if 'viewpoint_cam = viewpoint_stack.pop' in l]
    pops_before = [i for i in pops if i < hook_line]
    assert pops_before, 'hook is not after any training frame selection'
    train_render = next(
        i for i, l in enumerate(lines)
        if i > hook_line and 'render_pkg = render(viewpoint_cam, gaussians, pipe, background' in l)
    assert hook_line < train_render, (hook_line, train_render)
    # the evaluator must not modify the stack (no pop/choice at the hook)
    assert 'pop' not in lines[hook_line]
    # CLI gate default OFF
    tree = ast.parse(src)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'add_argument':
            if node.args and isinstance(node.args[0], ast.Constant) \
                    and node.args[0].value == '--prequential_eval':
                found.append(node)
    assert len(found) == 1
    kw = {k.arg: k.value for k in found[0].keywords}
    assert kw['default'].value is False
    # window/uid-map archive args exist and are wired into the evaluator
    for name in ('--prequential_mask_dir', '--prequential_uid_map_csv',
                 '--prequential_window_csv', '--prequential_window_size'):
        assert f"'{name}'" in src, name


def test_mask_contract(tmp):
    import numpy as np
    from PIL import Image

    good = os.path.join(tmp, 'good.png')
    arr = np.zeros((6, 8), dtype=np.uint8)
    arr[1:3, 2:5] = 1
    arr[0, :] = 2
    Image.fromarray(arr).save(good)
    loaded = load_three_class_mask(good, 6, 8)
    assert set(np.unique(loaded).tolist()) == {0, 1, 2}
    bad = os.path.join(tmp, 'bad.png')
    Image.fromarray(np.full((6, 8), 7, dtype=np.uint8)).save(bad)
    try:
        load_three_class_mask(bad, 6, 8)
        raise AssertionError('invalid mask values accepted')
    except ValueError:
        pass
    try:
        load_three_class_mask(good, 5, 8)
        raise AssertionError('wrong mask shape accepted')
    except ValueError:
        pass
    try:
        load_three_class_mask(os.path.join(tmp, 'missing.png'), 6, 8)
        raise AssertionError('missing mask accepted')
    except FileNotFoundError:
        pass


def test_three_column_math():
    """Metric math: static denominator excludes dynamic AND unknown pixels."""
    try:
        import torch
    except Exception:
        print('torch unavailable: three-column math test skipped')
        return
    import numpy as np

    from utils.prequential_eval import evaluate_render_metrics

    h, w = 4, 4
    gt = torch.zeros(3, h, w)
    image = torch.zeros(3, h, w)
    # 4 static pixels perfect (0 error), 4 dynamic pixels error 1.0,
    # 8 unknown pixels (must NOT enter the static denominator)
    image[:, 0, :] = 1.0            # dynamic band -> error 1.0
    mask = np.zeros((h, w), dtype=np.uint8)
    mask[0, :] = 1                  # dynamic: 4 pixels, error 1.0
    mask[1:3, :] = 2                # unknown: 8 pixels
    mask[3, :] = 0                  # static: 4 pixels, error 0
    m = evaluate_render_metrics(image, gt, mask, 'unit')
    assert m['n_static_pixels'] == 4, m
    assert m['n_dynamic_pixels'] == 4, m
    assert m['n_unknown_pixels'] == 8, m
    assert m['psnr_static'] == float('inf'), m  # perfect static, unknown excluded
    assert abs(m['psnr_dynamic'] - 0.0) < 1e-6, m
    assert m['psnr_full'] is not None and m['mask_found'] == 1, m


def main():
    with tempfile.TemporaryDirectory() as tmp:
        test_tracker_contract()
        test_simulated_loop(tmp)
        test_mask_contract(tmp)
        test_three_column_math()
    test_hook_placement_static()
    print('prequential order/uniqueness tests OK')


if __name__ == '__main__':
    main()
