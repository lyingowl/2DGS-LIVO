"""[分支D] 新增后置处理函数的 CPU 最小回归测试（plan.md §9.11）。

覆盖：
  1. _depth_grad_reliability：平滑区域可靠、高梯度（LRRU 边缘外扩模拟）不可靠、
     NaN 不可靠；grad_thr=0 由调用方禁用（阈值大于 0 才生效）。
  2. _erode_mask：3×3/5×5 腐蚀后 mask 边界收缩、形状保持；kernel=1/偶数自动归 1/奇数。

运行（无 CUDA 依赖）：conda run -n gs_env python -B scripts/test_branch_d_helpers.py
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np
import torch

from t3_extract_masks import _depth_grad_reliability, _erode_mask


def test_grad_reliability():
    # horizontal step 2m->6m over 5 cols; central-diff |gx| at x=1,2 is (6-2)/2=2 m/px
    z = torch.tensor([
        [2.0, 2.0, 6.0, 6.0, 6.0],
        [2.0, 2.0, 6.0, 6.0, 6.0],
        [2.0, 2.0, 6.0, 6.0, 6.0],
    ], dtype=torch.float32)
    reliable = _depth_grad_reliability(z, grad_thr=0.5)
    assert reliable.shape == z.shape
    assert reliable.dtype == torch.bool
    expected = np.array([
        [1, 0, 0, 1, 1],   # |gx| = 2 m/px at x=1,2 -> excluded; one-sided cols 0/4 -> kept
        [1, 0, 0, 1, 1],
        [1, 0, 0, 1, 1],
    ], dtype=bool)
    np.testing.assert_array_equal(reliable.numpy(), expected)
    # smooth map: everything reliable
    zs = torch.full((3, 5), 3.0)
    assert bool(_depth_grad_reliability(zs, 0.5).all())
    # NaN inputs are unreliable
    zn = z.clone(); zn[0, 0] = float('nan')
    rn = _depth_grad_reliability(zn, grad_thr=5.0)
    assert not bool(rn[0, 0])
    print('[test_grad_reliability] PASS')


def test_erode():
    m = torch.zeros(7, 9, dtype=torch.bool)
    m[1:6, 1:8] = True
    e3 = _erode_mask(m, 3)
    assert e3.shape == m.shape
    assert not e3[1, 1] and not e3[1, 7] and not e3[5, 1]      # 1px border gone
    assert e3[2, 2] and e3[4, 6]                               # interior kept
    e5 = _erode_mask(m, 5)
    assert not e5[2, 2] and not e5[4, 6]                       # 2px border gone
    assert e5[3, 4]                                            # centre kept
    e_id = _erode_mask(m, 1)
    assert bool((e_id == m).all())                             # k=1 disabled
    e_even = _erode_mask(m, 4)
    assert bool((e_even == e5).all())                          # 4 -> forced 5
    print('[test_erode] PASS')


if __name__ == '__main__':
    test_grad_reliability()
    test_erode()
    print('all branch-D helper tests passed')
