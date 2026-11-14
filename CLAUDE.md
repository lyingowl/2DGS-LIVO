# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Environment and dependencies

- Create the main conda environment from the checked-in spec:
  ```bash
  conda env create --file environment.yml
  conda activate surfel_splatting
  ```
- The environment installs CUDA/PyTorch dependencies plus the local CUDA extensions from:
  - `submodules/diff-surfel-rasterization`
  - `submodules/simple-knn`
- If the rasterizer submodule changes, rebuild it with:
  ```bash
  git submodule update --remote
  pip install submodules/diff-surfel-rasterization
  ```
- TNT metric evaluation has a version caveat from the README: rendering can use Open3D 0.18.0, but the official TNT metric path historically requires Open3D 0.10.0.

## Common commands

See `README.md` for the standard `train.py` / `render.py` / `metrics.py` / `convert.py` / eval-script invocations and flags — they match the upstream 2DGS usage.

### SLAM/ROS path in this checkout

- Start online SLAM training from ROS topics:
  ```bash
  python train_slam.py -s <placeholder_or_dataset_path> -m <output_model_path> --calib_yaml config/pinhole_m3dgr.yaml
  ```
- Override ROS input topics through ROS params consumed by `ros_bridge.py`: `~image_topic`, `~odom_topic`, `~cloud_topic`, `~time_alignment_mode`, and `~time_offset_sec`.
- Useful diagnostic toggles include `--freeze_map_after_bootstrap`, `--disable_pointcloud_sampling`, `--use_masked_adam`, `--use_vectorized_dedup`, `--mixed_batch`, and `--slam_densify_defaults`.

### Tests and diagnostics

- Run the MaskedAdam smoke test:
  ```bash
  python scripts/test_masked_adam.py
  ```
- Run the top-level training diagnostic if needed:
  ```bash
  python archive/debug_scripts/test_training_diagnostic.py
  ```
- Run virtual/diagnostic scripts directly:
  ```bash
  python scripts/virtual_pipeline_sim.py
  python scripts/diagnose_virtual_data.py
  ```

There is no repository-wide lint or pytest configuration in the current tree. Prefer targeted script-level checks for the code path you changed.

## Architecture overview

This repository is based on 3D Gaussian Splatting but represents geometry as oriented 2D surfel disks and renders them with the custom `diff_surfel_rasterization` CUDA extension. The offline flow (`train.py` / `render.py` / `metrics.py`) and core data structures (`scene/dataset_readers.py`, `scene/cameras.py`, `scene/gaussian_model.py`, `gaussian_renderer/__init__.py`, `utils/*`) follow the standard 2DGS layout — read those files directly for their structure.

- The current `scene/__init__.py` has been rewritten for online SLAM providers (`CameraProvider`, `PointCloudProvider`) rather than the original offline `Scene` class. There is a backup-like file named `scene/__init__（复件）.py` that contains a `Scene` class. Be careful when changing imports used by `train.py`, `render.py`, and `view.py`, because those scripts expect the original `Scene` API (`getTrainCameras`, `getTestCameras`, `save`, `loaded_iter`).
- This checkout also has optional MaskedAdam support via `scene/masked_adam.py`.

### Online SLAM additions

- `ros_bridge.py` subscribes to synchronized RGB image and odometry topics plus an asynchronous point cloud topic, converts ROS messages into numpy data, and queues keyframes/point clouds.
- `train_slam.py` replaces filesystem scene loading with ROS data flow. It initializes `SLAMDataBridge`, creates `CameraProvider` and `PointCloudProvider`, waits for the first point cloud and camera frame, then trains continuously until ROS shutdown.
- `CameraProvider` maintains a sliding window of training cameras, sparse test cameras, pose-jump filtering, and optional LiDAR depth binding.
- `PointCloudProvider` bootstraps Gaussians from the first point cloud, optionally extends the map with deduplicated/sampled new points, and shares a lock with the training loop to protect Gaussian tensor and optimizer mutations.
- SLAM output includes ROS image publishers for rendered previews (`/slam_2dgs/render`, `/slam_2dgs/render_gt`, `/slam_2dgs/lidar_overlay`).

## Important implementation notes

- Most scripts assume CUDA is available; tensors and rasterizer inputs are moved directly to `cuda`.
- `PipelineParams.depth_ratio` chooses expected depth (`0`) versus median depth (`1`) for pseudo-surface depth. The README recommends expected depth for unbounded/large scenes and median depth for bounded scenes such as DTU.
- The renderer currently forces `pipe.convert_SHs_python = False` inside `gaussian_renderer.render`, so SH-to-RGB normally happens in the CUDA rasterizer.
- `get_combined_args()` merges command-line arguments with the saved `<model_path>/cfg_args`; render/evaluation commands may inherit training-time settings from the model directory.
- Do not assume the current working tree is the pristine upstream 2DGS layout: this checkout contains ROS/SLAM modifications, MaskedAdam work, diagnostics, and a replaced `scene/__init__.py`.

## Recent fixes and repository organization (2026-07-16)

- **`DynamicVoxelMap` ordered/unordered mode** (`train_slam.py`): added an `ordered` constructor parameter. Live ROS ingestion (`ordered=True`, the default) keeps the original monotonic-time semantics — trimming old observations, rejecting out-of-order updates, and wiping stale cells. Offline replay (`ordered=not bool(offline_replay_dir)`) disables all three, since replay samples arrive out of time order and would otherwise have most of their evidence incorrectly rejected as "stale" or "out of order."
- **`DynamicVoxelMap.contains()` vectorization**: per-point voxel membership checks now pack voxel coordinates into int64 keys and use `np.isin` instead of a per-point Python loop, removing a GPU-sync stall on this path.
- **`GaussianModel._merge_close_points_impl` vectorization** (`scene/gaussian_model.py`): rewritten from a `for g in range(n_groups)` Python loop to a `scatter_reduce_`-based implementation that does no per-group Python work on the common path (`normal_consistency_threshold == 0`). This eliminated multi-second stalls (up to ~11.5s) seen with `--use_fov_merge` during offline-replay training. Verified behaviorally identical to the original loop-based implementation via `scripts/test_merge_vectorized.py`.
- **New regression test**: `scripts/test_merge_vectorized.py` runs the real shipped `_merge_close_points_impl` (called unbound-method-style on a duck-typed fake `self`) against a verbatim reference re-implementation of the old loop-based logic, across randomized configs and edge cases (16 cases total). Run with:
  ```bash
  python scripts/test_merge_vectorized.py
  ```
  Requires the `gs_env` conda environment (torch + CUDA); it stubs `simple_knn._C` so the compiled rasterizer/knn extensions do not need to be importable.
- **Repository organization**: ad-hoc debug scripts and dated, point-in-time change-summary docs were moved out of the repo root into `archive/`:
  - `archive/debug_scripts/` — `analyze_loss.py`, `angel_cal.py`, `test_training_diagnostic.py`, `code_advice.txt`, and old session-transcript `.txt` files.
  - `archive/transitional_docs/` — `GRADIENT_FIX_NOTES.md`, `MODIFICATION_SUMMARY.md`, `MERGE_CHANGE_SUMMARY_20260630.md`, `EXPERIMENT_PLAN_GPU_RECOVERY.md`.
  The "Run the top-level training diagnostic" command above reflects the new path (`archive/debug_scripts/test_training_diagnostic.py`).

## Research workflow and documentation layout

See `AGENTS.md` ("Research workflow and documentation layout") and `research/protocol.md`. History moved from the repo root to `research/archive/` on 2026-11-14 (`research/archive/MOVES_20261114.md`).
