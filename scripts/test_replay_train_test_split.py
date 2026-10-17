"""Regression test for ReplayCameraProvider's train/test camera partitioning
(replay_bridge.py), covering the fix that replaced sampling test cameras from
the FULL keyframe sequence with a divert-not-duplicate scheme that tracks
actual training coverage.

Context: the original `_load()` computed
    self._test_cameras = [cam for i, cam in enumerate(cameras)
                           if test_every > 0 and (i + 1) % test_every == 0]
against the *entire* keyframe list, independent of how far the training
window (static tail-window or incremental sliding-window) would ever reach.
In short offline-replay runs the incremental window only covers a small
prefix of the sequence, so >90% of "test" frames were pure viewpoint
extrapolation rather than held-out same-distribution evaluation -- this
silently froze test PSNR regardless of any training-side configuration
change, contaminating several rounds of A/B comparisons.

The fix (this test verifies the ACTUAL shipped ReplayCameraProvider /
_keyframe_to_camera code, not a re-derivation of it):
  - static mode: test cameras are held out from within the same tail-window
    slice used for training (train_slice[-window_size:]), not the full
    untrained sequence.
  - incremental mode: frames are diverted to test-vs-train as they stream
    through advance(), so a frame is never in both sets and test coverage
    never outruns actual ingestion progress.

This builds a real on-disk synthetic replay directory (manifest.jsonl +
keyframe .npz files, matching ReplayRecorder's own on-disk format) and
exercises the real ReplayCameraProvider end-to-end. Requires CUDA (Camera
construction moves tensors to .cuda()) and the gs_env conda environment;
does not require simple_knn/diff-surfel-rasterization to be importable
(stubbed out below, same as the other scripts/test_*.py files).

Run with:

    python3 scripts/test_replay_train_test_split.py
"""

import json
import shutil
import sys
import tempfile
import types
from pathlib import Path

import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

if 'simple_knn' not in sys.modules:
    simple_knn_pkg = types.ModuleType('simple_knn')
    simple_knn_c = types.ModuleType('simple_knn._C')
    simple_knn_c.distCUDA2 = lambda x: torch.ones(x.shape[0], device=x.device)
    simple_knn_pkg._C = simple_knn_c
    sys.modules['simple_knn'] = simple_knn_pkg
    sys.modules['simple_knn._C'] = simple_knn_c

from replay_bridge import ReplayCameraProvider  # noqa: E402


def _write_synthetic_replay_dir(replay_dir: Path, n_keyframes: int, img_size=(16, 16)):
    """Write a manifest.jsonl + per-keyframe .npz files matching the on-disk
    format ReplayRecorder.save_keyframe() produces, so _load_manifest() /
    _keyframe_to_camera() run against real files, not mocked data."""
    keyframe_dir = replay_dir / 'keyframes'
    keyframe_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = replay_dir / 'manifest.jsonl'
    h, w = img_size
    entries = []
    with open(manifest_path, 'w', encoding='utf-8') as f:
        for i in range(n_keyframes):
            image = (np.random.RandomState(i).rand(h, w, 3) * 255).astype(np.uint8)
            pose = np.eye(4, dtype=np.float32)
            # Small monotonic translation along x so cameras are distinct and
            # cameras_extent / pose-jump filtering behave sanely.
            pose[0, 3] = float(i) * 0.05
            payload = {
                'image': image,
                'pose': pose,
                'ts': np.float64(i * 0.1),
                'header_ts': np.float64(i * 0.1),
                'recv_ts': np.float64(i * 0.1),
                'lidar_depth_dt': np.float64(float('inf')),
                'lidar_cloud_ts': np.float64(float('nan')),
                'lidar_query_ts': np.float64(float('nan')),
                'fx': np.float32(w),
                'fy': np.float32(h),
                'cx': np.float32(w * 0.5),
                'cy': np.float32(h * 0.5),
                'calib_width': np.int32(w),
                'calib_height': np.int32(h),
                'image_width_input': np.int32(w),
                'image_height_input': np.int32(h),
            }
            path = keyframe_dir / f'{i:06d}.npz'
            np.savez_compressed(path, **payload)
            entry = {'type': 'keyframe', 'idx': i, 'path': str(path.relative_to(replay_dir))}
            entries.append(entry)
            f.write(json.dumps(entry) + '\n')
    return entries


def _frame_indices(cameras):
    return sorted(int(c.replay_index) for c in cameras)


def test_static_mode_train_test_disjoint_and_within_window():
    with tempfile.TemporaryDirectory() as tmp:
        replay_dir = Path(tmp) / 'replay'
        n = 50
        window_size = 20
        test_every = 4
        _write_synthetic_replay_dir(replay_dir, n)

        provider = ReplayCameraProvider(
            str(replay_dir), window_size=window_size, test_every=test_every,
            ingest_every_n_iters=0,
        )
        train = provider.get_train_cameras()
        test = provider.get_test_cameras()
        train_idx = set(_frame_indices(train))
        test_idx = set(_frame_indices(test))

        disjoint = train_idx.isdisjoint(test_idx)
        # Both sets must come from the tail window [n - window_size, n), not
        # from earlier in the sequence (the old bug: test drawn from the
        # FULL 0..n range regardless of window_size).
        window_start = n - window_size
        train_in_window = all(i >= window_start for i in train_idx)
        test_in_window = all(i >= window_start for i in test_idx)
        combined_covers_window = (train_idx | test_idx) == set(range(window_start, n))

        ok = disjoint and train_in_window and test_in_window and combined_covers_window
        detail = (f"disjoint={disjoint} train_in_window={train_in_window} "
                  f"test_in_window={test_in_window} combined_covers_window={combined_covers_window} "
                  f"train_n={len(train_idx)} test_n={len(test_idx)}")
        return ok, detail


def test_incremental_mode_test_never_outruns_window():
    with tempfile.TemporaryDirectory() as tmp:
        replay_dir = Path(tmp) / 'replay'
        n = 60
        window_size = 16
        test_every = 5
        ingest_every_n_iters = 3
        _write_synthetic_replay_dir(replay_dir, n)

        provider = ReplayCameraProvider(
            str(replay_dir), window_size=window_size, test_every=test_every,
            ingest_every_n_iters=ingest_every_n_iters,
            # No pose filter thresholds -> nothing gets dropped, so we can
            # reason exactly about which replay indices end up where.
        )

        # Drive advance() as train_slam.py's main loop would: call once per
        # iteration, only every `ingest_every_n_iters` iterations actually
        # ingests a new frame.
        max_iters = 400
        for it in range(1, max_iters + 1):
            provider.advance(it)
            if provider._replay_cursor >= n:
                break

        train = provider.get_train_cameras()
        test = provider.get_test_cameras()
        train_idx = set(_frame_indices(train))
        test_idx = set(_frame_indices(test))
        ingested_idx = set(range(provider._replay_cursor))

        disjoint = train_idx.isdisjoint(test_idx)
        # Every train/test frame must have actually been ingested already --
        # this is the core property the fix guarantees (the old code could
        # place frames far beyond the ingested prefix into the test set).
        train_within_ingested = train_idx.issubset(ingested_idx)
        test_within_ingested = test_idx.issubset(ingested_idx)
        # Train window never exceeds its maxlen.
        window_bounded = len(train) <= window_size
        # With test_every=5 and no pose-filter drops, cursor advanced fully
        # (n frames), so we expect close to n/test_every test frames exactly
        # at the (k*test_every - 1) 0-based replay indices.
        expected_test_idx = {i for i in range(n) if (i + 1) % test_every == 0}
        test_matches_expected = test_idx == expected_test_idx

        ok = (disjoint and train_within_ingested and test_within_ingested
              and window_bounded and test_matches_expected)
        detail = (f"disjoint={disjoint} train_within_ingested={train_within_ingested} "
                  f"test_within_ingested={test_within_ingested} window_bounded={window_bounded} "
                  f"test_matches_expected={test_matches_expected} "
                  f"cursor={provider._replay_cursor} train_n={len(train)} test_n={len(test)}")
        return ok, detail


def test_incremental_mode_partial_run_test_set_stays_small():
    """The exact scenario that motivated the fix: a short run where the
    window only covers a small prefix of the full sequence. Test coverage
    must track that prefix, not the full untrained tail of the sequence."""
    with tempfile.TemporaryDirectory() as tmp:
        replay_dir = Path(tmp) / 'replay'
        n = 526  # matches the real run_002 manifest keyframe count on disk
        window_size = 32
        test_every = 8
        ingest_every_n_iters = 20
        _write_synthetic_replay_dir(replay_dir, n)

        provider = ReplayCameraProvider(
            str(replay_dir), window_size=window_size, test_every=test_every,
            ingest_every_n_iters=ingest_every_n_iters,
        )
        # Mirrors the actual 1000-iteration experiment budget from the prior
        # analysis: only ~47 frames of the 526-frame sequence get ingested.
        for it in range(1, 1001):
            provider.advance(it)

        train_idx = set(_frame_indices(provider.get_train_cameras()))
        test_idx = set(_frame_indices(provider.get_test_cameras()))
        max_ingested = provider._replay_cursor

        # The bug this guards against: previously test_idx would include
        # indices all the way up to n-1 (526), no matter how far training
        # actually got. Now it must stay bounded by what has been ingested.
        test_bounded = all(i < max_ingested for i in test_idx) if test_idx else True
        no_far_future_leakage = max(test_idx, default=-1) < max_ingested

        ok = test_bounded and no_far_future_leakage and max_ingested < n
        detail = (f"max_ingested={max_ingested}/{n} test_n={len(test_idx)} "
                  f"test_bounded={test_bounded} max_test_idx={max(test_idx, default=None)}")
        return ok, detail


def main():
    if not torch.cuda.is_available():
        print("SKIP: CUDA not available (scene.cameras.Camera requires cuda tensors)")
        sys.exit(0)

    print("Running ReplayCameraProvider train/test split regression")
    cases = [
        ("static mode: train/test disjoint and both within the tail window",
         test_static_mode_train_test_disjoint_and_within_window),
        ("incremental mode: test never outruns ingested prefix",
         test_incremental_mode_test_never_outruns_window),
        ("incremental mode: partial run keeps test set bounded to ingested prefix (regression case)",
         test_incremental_mode_partial_run_test_set_stays_small),
    ]

    all_ok = True
    for label, fn in cases:
        try:
            ok, detail = fn()
        except Exception as exc:  # surface as a FAIL, not a crash, for a clean report
            ok, detail = False, f"EXCEPTION: {exc!r}"
        status = 'PASS' if ok else 'FAIL'
        print(f"[{status}] {label}: {detail}")
        all_ok &= ok

    if all_ok:
        print("replay train/test split regression test passed")
    else:
        print("replay train/test split regression test FAILED")
        sys.exit(1)


if __name__ == "__main__":
    main()
