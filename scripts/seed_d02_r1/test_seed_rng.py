#!/usr/bin/env python3
"""CPU unit tests for PointCloudProvider seed-controlled sampling (`SEED-D02-R1`)."""
from __future__ import annotations

import os
import random
import sys
import threading
from queue import Queue
from types import SimpleNamespace

import numpy as np
import rospy

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scene import PointCloudProvider


def _make_provider(slam_args=None, seed=None) -> PointCloudProvider:
    return PointCloudProvider(
        pointcloud_queue=Queue(),
        gaussians=None,
        gaussians_lock=threading.Lock(),
        cameras_extent_fn=lambda: 5.0,
        opt=SimpleNamespace(),
        enable_online_extend=False,
        enable_pointcloud_sampling=True,
        pointcloud_voxel_size=0.05,
        pointcloud_near_keep_prob=1.0,
        pointcloud_mid_keep_prob=0.6,
        pointcloud_far_keep_prob=0.3,
        pointcloud_gray_keep_prob=0.5,
        pointcloud_gray_std_thresh=0.02,
        slam_args=slam_args,
        seed=seed,
    )


def _synthetic_cloud(idx: int, n: int = 2000):
    rng = np.random.default_rng(1000 + idx)
    xyz = rng.uniform(-10.0, 10.0, size=(n, 3)).astype(np.float32)
    rgb = rng.uniform(0.0, 1.0, size=(n, 3)).astype(np.float32)
    normals = np.zeros((n, 3), dtype=np.float32)
    normals[:, 2] = 1.0
    return xyz, rgb, normals


def test_same_seed_reproducibility() -> None:
    py_state = random.getstate()
    np_state = np.random.get_state()

    p_a = _make_provider(slam_args=SimpleNamespace(seed=2))
    p_b = _make_provider(slam_args=SimpleNamespace(seed=2))
    try:
        for i in range(5):
            xyz, rgb, normals = _synthetic_cloud(i)
            xa, ra, na = p_a._sample_pointcloud(xyz.copy(), rgb.copy(), normals.copy(), 5.0)
            xb, rb, nb = p_b._sample_pointcloud(xyz.copy(), rgb.copy(), normals.copy(), 5.0)
            assert np.array_equal(xa, xb), f"xyz mismatch on cloud {i} for identical seed=2"
            assert np.array_equal(ra, rb), f"rgb mismatch on cloud {i} for identical seed=2"
            assert np.array_equal(na, nb), f"normals mismatch on cloud {i} for identical seed=2"
    finally:
        p_a.stop_ingest(timeout=2.0)
        p_b.stop_ingest(timeout=2.0)

    assert random.getstate() == py_state, "global python random state mutated"
    assert np.array_equal(np.random.get_state()[1], np_state[1]), "global numpy RNG state mutated"


def test_distinct_seeds_diverge() -> None:
    xyz, rgb, normals = _synthetic_cloud(0, n=3000)
    outputs = {}
    for s in (1, 2, 3):
        p = _make_provider(slam_args=SimpleNamespace(seed=s))
        try:
            xs, _, _ = p._sample_pointcloud(xyz.copy(), rgb.copy(), normals.copy(), 5.0)
        finally:
            p.stop_ingest(timeout=2.0)
        outputs[s] = xs
        assert 0 < len(xs) < len(xyz), f"unexpected sampled count {len(xs)} for seed={s}"
    assert not np.array_equal(outputs[1], outputs[2]), "seed=1 and seed=2 produced identical clouds"
    assert not np.array_equal(outputs[1], outputs[3]), "seed=1 and seed=3 produced identical clouds"
    assert not np.array_equal(outputs[2], outputs[3]), "seed=2 and seed=3 produced identical clouds"


def test_unseeded_fallback_and_explicit_override() -> None:
    xyz, rgb, normals = _synthetic_cloud(1, n=500)
    p_none = _make_provider(slam_args=None, seed=None)
    p_ovr = _make_provider(slam_args=SimpleNamespace(seed=1), seed=3)
    p_ref = _make_provider(slam_args=SimpleNamespace(seed=3))
    try:
        xs, _, _ = p_none._sample_pointcloud(xyz.copy(), rgb.copy(), normals.copy(), 5.0)
        assert 0 < len(xs) <= len(xyz)
        xo, _, _ = p_ovr._sample_pointcloud(xyz.copy(), rgb.copy(), normals.copy(), 5.0)
        xr, _, _ = p_ref._sample_pointcloud(xyz.copy(), rgb.copy(), normals.copy(), 5.0)
        assert np.array_equal(xo, xr), "explicit seed parameter did not override slam_args.seed"
    finally:
        p_none.stop_ingest(timeout=2.0)
        p_ovr.stop_ingest(timeout=2.0)
        p_ref.stop_ingest(timeout=2.0)


def main() -> int:
    rospy.loginfo_throttle = lambda *args, **kwargs: None
    test_same_seed_reproducibility()
    test_distinct_seeds_diverge()
    test_unseeded_fallback_and_explicit_override()
    print("[PASS] test_seed_rng: same_seed_reproducible, seeds_1_2_3_distinct, unseeded_fallback, override")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
