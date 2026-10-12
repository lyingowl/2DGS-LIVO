"""Offline equivalence + speed test: exact vectorised 3x3x3 dedup vs the loop path.

No GPU / ROS. Uses recorded clouds from output/s6/r3q0_run001/replay/pointclouds.
"""
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from scene import PointCloudProvider, _neighbourhood_novel_mask  # noqa: E402

PC_DIR = REPO / 'output/s6/r3q0_run001/replay/pointclouds'


def make(exact):
    p = PointCloudProvider.__new__(PointCloudProvider)
    p._use_vectorized_dedup = False
    p._use_exact_vectorized_dedup = exact
    return p


LOOP, EXACT = make(False), make(True)


def check(name, existing, incoming, radius=0.05):
    existing = np.asarray(existing, dtype=np.float32)
    incoming = np.asarray(incoming, dtype=np.float32)
    rgb = np.random.rand(len(incoming), 3).astype(np.float32)
    nrm = np.random.rand(len(incoming), 3).astype(np.float32)
    t0 = time.perf_counter()
    a = LOOP._deduplicate(existing, incoming, rgb, nrm, radius)
    t1 = time.perf_counter()
    b = EXACT._deduplicate(existing, incoming, rgb, nrm, radius)
    t2 = time.perf_counter()
    for x, y in zip(a, b):
        assert x.shape == y.shape and np.array_equal(x, y), f'{name}: mismatch {x.shape} vs {y.shape}'
    print(f'[{name}] OK M={len(existing)} N={len(incoming)} kept={len(a[0])} '
          f'loop={1e3*(t1-t0):.1f}ms exact={1e3*(t2-t1):.2f}ms')
    return t1 - t0, t2 - t1


def main():
    rng = np.random.default_rng(0)
    # 截断量化：-0.04/0.05 与 0.04/0.05 同落 0 号体素，floor 实现会在此出错。
    check('trunc_near_zero', [[0.04, 0.0, 0.0]], [[-0.04, 0.0, 0.0], [-0.12, 0.0, 0.0], [0.16, 0, 0]])
    check('negative_coords', rng.uniform(-3, -1, (2000, 3)), rng.uniform(-3.2, -0.8, (3000, 3)))
    check('mixed_sign', rng.uniform(-1, 1, (5000, 3)), rng.uniform(-1.2, 1.2, (5000, 3)))
    check('all_duplicate', [[1, 1, 1]], [[1.01, 1.0, 1.0], [1.04, 0.99, 1.02]])
    check('none_overlap', rng.uniform(0, 1, (100, 3)), rng.uniform(10, 11, (100, 3)))
    check('empty_incoming', rng.uniform(0, 1, (10, 3)), np.zeros((0, 3)))
    a = LOOP._deduplicate(np.zeros((0, 3), np.float32), np.ones((4, 3), np.float32),
                          np.ones((4, 3), np.float32), np.ones((4, 3), np.float32))
    b = EXACT._deduplicate(np.zeros((0, 3), np.float32), np.ones((4, 3), np.float32),
                           np.ones((4, 3), np.float32), np.ones((4, 3), np.float32))
    assert all(np.array_equal(x, y) for x, y in zip(a, b))
    print('[empty_existing] OK')
    # 超出 int64 打包范围时返回 None，_deduplicate 回落到循环路径。
    # 键在 int32 内（约 ±2e9）但三轴都宽，乘积超出 2^62。
    wide_e = np.array([[-2e5, -2e5, -2e5]], np.float32)
    wide_i = np.array([[2e5, 2e5, 2e5], [-2e5, -2e5, -2e5]], np.float32)
    assert _neighbourhood_novel_mask(wide_e, wide_i, 1e-4) is None
    check('fallback_wide_range', wide_e, wide_i, radius=1e-4)

    files = sorted(PC_DIR.glob('*.npz'))
    assert files, f'no clouds in {PC_DIR}'
    step = max(1, len(files) // 60)
    existing = np.load(files[0])['xyz'].astype(np.float32)
    t_loop = t_exact = 0.0
    for f in files[step::step]:
        inc = np.load(f)['xyz'].astype(np.float32)
        tl, te = check(f'real:{f.stem}', existing, inc)
        t_loop += tl
        t_exact += te
        kept = LOOP._deduplicate(existing, inc, inc, inc)[0]
        existing = np.concatenate([existing, kept])
    print(f'[real_total] loop={t_loop:.2f}s exact={t_exact:.3f}s speedup={t_loop / t_exact:.0f}x '
          f'final_map={len(existing)}')
    print('ALL PASSED')


if __name__ == '__main__':
    main()
