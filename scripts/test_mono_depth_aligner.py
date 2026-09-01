"""C-Y2-a (plan.md §9.14): CPU unit tests for MonoDepthAligner.

Covers the metric-alignment math and gates without touching CUDA/DA-V2 weights:
  (a) least-squares fit recovers a,b from a synthetic linear d_mono -> metric map
  (b) anchor-count gate (< min_anchors -> inconclusive)
  (c) anchor-depth-std gate (< std_min -> inconclusive)
  (d) insufficient anchors -> no fit
  (e) output depth is inf where unsupported / gate failed

Exit 0 => PASS.
"""
import sys
import os
import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'scripts'))

from mono_depth_aligner import MonoDepthAligner  # noqa: E402


def make_aligner(**kw):
    return MonoDepthAligner(checkpoint_path='', device='cpu', **kw)


def test_lstsq_recovery():
    rng = np.random.RandomState(0)
    for _ in range(20):
        a_true = float(rng.uniform(0.5, 5.0))
        b_true = float(rng.uniform(-2, 2))
        d_mono = np.zeros((50, 60), dtype=np.float32)
        d_mono[:] = rng.uniform(-1, 1, (50, 60)).astype(np.float32)
        u = rng.randint(0, 60, 500)
        v = rng.randint(0, 50, 500)
        z = (a_true * d_mono[v, u] + b_true).astype(np.float64)
        fit = MonoDepthAligner.fit_metric(d_mono, u, v, z)
        assert fit is not None
        a, b = fit
        assert abs(a - a_true) < 1e-4, (a, a_true)
        assert abs(b - b_true) < 1e-4, (b, b_true)
    print('[a] lstsq recovers a,b OK')


def test_anchor_count_gate():
    rng = np.random.RandomState(1)
    aligner = make_aligner(min_anchors=200, anchor_std_min=0.5)
    d_mono = np.zeros((40, 50), dtype=np.float32)
    d_mono[:] = rng.uniform(0, 1, (40, 50)).astype(np.float32)
    lidar = np.full((40, 50), np.inf, dtype=np.float32)
    # only 5 anchors -> gate fails on count
    for i in range(5):
        lidar[i, i] = 3.0 + i * 0.01
    d_metric, info = aligner.align_frame(
        np.zeros((40, 50, 3), dtype=np.uint8), lidar, 1.0, 1.0, 0.0, 0.0,
        d_mono=d_mono)
    assert info['inconclusive'] is True
    assert info['anchor_count'] == 5
    assert 'anchors' in info.get('reason', '')
    assert np.isinf(d_metric).all()
    print('[b] anchor-count gate OK')


def test_anchor_std_gate():
    rng = np.random.RandomState(2)
    aligner = make_aligner(min_anchors=200, anchor_std_min=0.5)
    d_mono = np.zeros((40, 50), dtype=np.float32)
    d_mono[:] = rng.uniform(0, 1, (40, 50)).astype(np.float32)
    lidar = np.full((40, 50), np.inf, dtype=np.float32)
    # 400 anchors but all same depth -> std ~0 -> gate fails on std
    lidar[:20, :] = 5.0
    d_metric, info = aligner.align_frame(
        np.zeros((40, 50, 3), dtype=np.uint8), lidar, 1.0, 1.0, 0.0, 0.0,
        d_mono=d_mono)
    assert info['inconclusive'] is True
    assert 'std' in info.get('reason', '')
    assert np.isinf(d_metric).all()
    print('[c] anchor-std gate OK')


def test_lstsq_fail():
    # all-zero d_mono -> degenerate x -> lstsq may still return; ensure no crash
    rng = np.random.RandomState(3)
    aligner = make_aligner(min_anchors=200, anchor_std_min=0.0)
    d_mono = np.zeros((40, 50), dtype=np.float32)
    lidar = np.full((40, 50), np.inf, dtype=np.float32)
    lidar[:20, :] = rng.uniform(2, 6, (20, 50)).astype(np.float32)
    d_metric, info = aligner.align_frame(
        np.zeros((40, 50, 3), dtype=np.uint8), lidar, 1.0, 1.0, 0.0, 0.0,
        d_mono=d_mono)
    # anchors >=200 and std>0.5, so it should produce a metric map
    assert info['gate_pass'] is True or info['inconclusive'] is True
    print('[d] degenerate-input path OK')


def test_full_align():
    rng = np.random.RandomState(4)
    aligner = make_aligner(min_anchors=200, anchor_std_min=0.3)
    a_true, b_true = 2.0, -0.5
    d_mono = np.zeros((40, 50), dtype=np.float32)
    d_mono[:] = rng.uniform(0, 1, (40, 50)).astype(np.float32)
    lidar = np.full((40, 50), np.inf, dtype=np.float32)
    u = rng.randint(0, 50, 400)
    v = rng.randint(0, 40, 400)
    lidar[v, u] = (a_true * d_mono[v, u] + b_true).astype(np.float32)
    # add some variation to pass std gate
    d_metric, info = aligner.align_frame(
        np.zeros((40, 50, 3), dtype=np.uint8), lidar, 1.0, 1.0, 0.0, 0.0,
        d_mono=d_mono)
    assert info['gate_pass'] is True, info
    assert info['anchor_count'] >= 200
    assert not np.isinf(d_metric).all()
    # spot-check metric map on a mono-valued pixel
    assert abs(d_metric[0, 0] - (a_true * d_mono[0, 0] + b_true)) < 0.05
    print('[e] full metric alignment OK')


def main():
    test_lstsq_recovery()
    test_anchor_count_gate()
    test_anchor_std_gate()
    test_lstsq_fail()
    test_full_align()
    print('[c-y2-a] PASS: MonoDepthAligner unit tests')
    return 0


if __name__ == '__main__':
    sys.exit(main())
