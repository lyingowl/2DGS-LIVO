"""Regression test for the cameras_extent bootstrap fix in ReplayCameraProvider
(replay_bridge.py).

Context: ReplayPointCloudProvider._load() reads camera_provider.cameras_extent
exactly once, at construction time, before any advance() call, and bakes it
into gaussians.spatial_lr_scale via create_from_pcd() -- a value fixed for the
rest of training. Every later densify_and_prune() call, by contrast, uses the
live self.cameras_extent, which ReplayCameraProvider recomputes from the
current local window inside advance().

The bug: ReplayCameraProvider._load() originally seeded self.cameras_extent
from _estimate_cameras_extent(cameras) -- the FULL keyframe sequence -- for
both static and incremental mode, regardless of window_size. Measured against
real replay data (output/record_run_v2/recordings/run_002, 526 keyframes),
this made the frozen bootstrap-time extent up to ~7x larger than the local
window extent used moments later by the first few densify_and_prune() calls,
putting spatial_lr_scale (xyz learning rate) and the densify/prune thresholds
(percent_dense*extent, 0.1*extent) on two permanently inconsistent scales.

The fix: seed self.cameras_extent from the same local slice that will
actually be trained on first -- train_slice (cameras[-window_size:]) in
static mode, cameras[:window_size] in incremental mode -- instead of the
full cameras list. This test verifies the ACTUAL shipped ReplayCameraProvider
code (not a re-derivation of the extent formula): it builds a real on-disk
synthetic replay directory, gives it a trajectory shaped so the full-sequence
extent and the local-window extent are provably different, and checks
provider.cameras_extent matches the local-window computation rather than the
full-sequence one.

Run with:

    python3 scripts/test_cameras_extent_bootstrap.py
"""

import json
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

from replay_bridge import ReplayCameraProvider, _estimate_cameras_extent  # noqa: E402


def _write_synthetic_replay_dir(replay_dir: Path, n_keyframes: int, img_size=(16, 16)):
    """Writes a manifest.jsonl + per-keyframe .npz files matching
    ReplayRecorder's on-disk format. Trajectory spirals outward over time
    (radius grows with frame index) so the full-sequence extent is provably
    larger than any early-window slice's extent -- the exact geometric
    condition the cameras_extent bug depends on."""
    keyframe_dir = replay_dir / 'keyframes'
    keyframe_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = replay_dir / 'manifest.jsonl'
    h, w = img_size
    with open(manifest_path, 'w', encoding='utf-8') as f:
        for i in range(n_keyframes):
            image = (np.random.RandomState(i).rand(h, w, 3) * 255).astype(np.uint8)
            pose = np.eye(4, dtype=np.float32)
            # Outward spiral: translation magnitude grows with i, so a window
            # near the start sees a small local extent while the full
            # sequence's extent is dominated by the later, far-out frames.
            angle = i * 0.3
            radius = float(i) * 0.08
            pose[0, 3] = radius * np.cos(angle)
            pose[1, 3] = radius * np.sin(angle)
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
            f.write(json.dumps(entry) + '\n')


def test_incremental_mode_extent_uses_initial_window_not_full_trajectory():
    with tempfile.TemporaryDirectory() as tmp:
        replay_dir = Path(tmp) / 'replay'
        n = 200
        window_size = 20
        _write_synthetic_replay_dir(replay_dir, n)

        provider = ReplayCameraProvider(
            str(replay_dir), window_size=window_size, test_every=0,
            ingest_every_n_iters=5,
        )

        full_extent = _estimate_cameras_extent(provider._all_cameras)
        expected_initial_window_extent = _estimate_cameras_extent(provider._all_cameras[:window_size])

        matches_local = abs(provider.cameras_extent - expected_initial_window_extent) < 1e-6
        differs_from_full = abs(provider.cameras_extent - full_extent) > 1e-3
        # The synthetic trajectory is constructed so the full trajectory
        # extent is unambiguously larger than the initial-window extent.
        full_is_larger = full_extent > expected_initial_window_extent * 1.5

        ok = matches_local and differs_from_full and full_is_larger
        detail = (f"provider.cameras_extent={provider.cameras_extent:.4f} "
                  f"expected_initial_window={expected_initial_window_extent:.4f} "
                  f"full_extent={full_extent:.4f} matches_local={matches_local} "
                  f"differs_from_full={differs_from_full} full_is_larger={full_is_larger}")
        return ok, detail


def test_static_mode_extent_uses_train_slice_not_full_trajectory():
    with tempfile.TemporaryDirectory() as tmp:
        replay_dir = Path(tmp) / 'replay'
        n = 200
        window_size = 20
        _write_synthetic_replay_dir(replay_dir, n)

        provider = ReplayCameraProvider(
            str(replay_dir), window_size=window_size, test_every=0,
            ingest_every_n_iters=0,
        )

        full_extent = _estimate_cameras_extent(provider._all_cameras)
        train_slice = provider._all_cameras[-window_size:]
        expected_train_slice_extent = _estimate_cameras_extent(train_slice)

        matches_local = abs(provider.cameras_extent - expected_train_slice_extent) < 1e-6
        differs_from_full = abs(provider.cameras_extent - full_extent) > 1e-3
        # Static mode's train_slice is the TAIL of the outward spiral, so its
        # extent is closer to (but still smaller than or equal to) the full
        # trajectory extent -- this branch mainly guards against
        # accidentally reading the full `cameras` list instead of
        # `train_slice`, so just assert it doesn't silently match the full
        # value while genuinely being a strict tail subset.
        ok = matches_local and differs_from_full
        detail = (f"provider.cameras_extent={provider.cameras_extent:.4f} "
                  f"expected_train_slice={expected_train_slice_extent:.4f} "
                  f"full_extent={full_extent:.4f} matches_local={matches_local} "
                  f"differs_from_full={differs_from_full}")
        return ok, detail


def test_extent_recomputed_by_advance_stays_consistent_with_bootstrap_formula():
    """Not a behavior change, but a regression guard: advance()'s own
    window-based recompute (existing code, unchanged by this fix) should
    use the identical _estimate_cameras_extent formula as the new bootstrap
    seeding, so the two stay on the same scale regime going forward instead
    of just agreeing once at t=0."""
    with tempfile.TemporaryDirectory() as tmp:
        replay_dir = Path(tmp) / 'replay'
        n = 100
        window_size = 10
        _write_synthetic_replay_dir(replay_dir, n)

        provider = ReplayCameraProvider(
            str(replay_dir), window_size=window_size, test_every=0,
            ingest_every_n_iters=1,
        )
        bootstrap_extent = provider.cameras_extent

        for it in range(1, 60):
            provider.advance(it)

        after_extent = _estimate_cameras_extent(list(provider._window))
        matches = abs(provider.cameras_extent - after_extent) < 1e-6
        detail = (f"bootstrap_extent={bootstrap_extent:.4f} "
                  f"provider.cameras_extent_after_advance={provider.cameras_extent:.4f} "
                  f"recomputed_from_window={after_extent:.4f} matches={matches}")
        return matches, detail


def main():
    if not torch.cuda.is_available():
        print("SKIP: CUDA not available (scene.cameras.Camera requires cuda tensors)")
        sys.exit(0)

    print("Running cameras_extent bootstrap regression")
    cases = [
        ("incremental mode: bootstrap extent uses initial window, not full trajectory",
         test_incremental_mode_extent_uses_initial_window_not_full_trajectory),
        ("static mode: bootstrap extent uses train_slice, not full trajectory",
         test_static_mode_extent_uses_train_slice_not_full_trajectory),
        ("advance()'s window recompute stays formula-consistent with bootstrap seeding",
         test_extent_recomputed_by_advance_stays_consistent_with_bootstrap_formula),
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
        print("cameras_extent bootstrap regression test passed")
    else:
        print("cameras_extent bootstrap regression test FAILED")
        sys.exit(1)


if __name__ == "__main__":
    main()
