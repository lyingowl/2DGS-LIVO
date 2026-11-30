# AGENTS.md

This file provides guidance to coding agents working in this repository.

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

### Offline 2DGS pipeline

- Train on a COLMAP or NeRF Synthetic dataset:
  ```bash
  python train.py -s <dataset_path> -m <output_model_path>
  ```
- Train with geometry regularization controls:
  ```bash
  python train.py -s <dataset_path> -m <output_model_path> --lambda_normal 0.05 --lambda_dist 0.0 --depth_ratio 0
  ```
- Resume from a checkpoint:
  ```bash
  python train.py -s <dataset_path> -m <output_model_path> --start_checkpoint <path/to/chkpnt.pth>
  ```
- Render train/test views and extract a bounded mesh:
  ```bash
  python render.py -s <dataset_path> -m <output_model_path>
  ```
- Extract an unbounded mesh:
  ```bash
  python render.py -s <dataset_path> -m <output_model_path> --unbounded --skip_train --skip_test --mesh_res 1024
  ```
- Compute image metrics after renders exist under `<model>/test/...`:
  ```bash
  python metrics.py -m <output_model_path>
  ```
- Launch the SIBR remote viewer separately, then train or view:
  ```bash
  python train.py -s <dataset_path>
  python view.py -s <dataset_path> -m <output_model_path>
  ```

### Dataset preparation and evaluation

- Convert custom images with COLMAP; input images should be under `<dataset>/input`:
  ```bash
  python convert.py -s <dataset_path>
  ```
- Convert and also create downsampled image folders:
  ```bash
  python convert.py -s <dataset_path> --resize
  ```
- MipNeRF360 evaluation:
  ```bash
  python scripts/m360_eval.py -m60 <mipnerf360_dataset_path>
  ```
- DTU geometry evaluation:
  ```bash
  python scripts/dtu_eval.py --dtu <preprocessed_dtu_path> --DTU_Official <official_dtu_path>
  ```
- Tanks and Temples rendering without metrics under Open3D 0.18.0:
  ```bash
  python scripts/tnt_eval.py --TNT_data <preprocessed_tnt_path> --TNT_GT <official_tnt_eval_path> --skip_metrics
  ```

### SLAM/ROS path in this checkout

- Start online SLAM training from ROS topics:
  ```bash
  python train_slam.py -s <placeholder_or_dataset_path> -m <output_model_path> --calib_yaml config/pinhole_m3dgr.yaml
  ```
- Override ROS input topics through ROS params consumed by `ros_bridge.py`: `~image_topic`, `~odom_topic`, `~cloud_topic`, `~time_alignment_mode`, and `~time_offset_sec`.
- Diagnostic toggles include `--freeze_map_after_bootstrap`, `--disable_pointcloud_sampling`, `--use_vectorized_dedup`, `--mixed_batch`, and `--slam_densify_defaults`. Current B/D/G flags are experiment-scoped and normally default off; check their `help=` lifecycle tags and the owning prereg before using them.

### Tests and diagnostics

- Run the current Phase A CPU gates before changing the B/D/G paths:
  ```bash
  python3 scripts/cred_d2_test.py
  python3 scripts/dens_g2_test.py
  python3 scripts/tests/test_sched_b1.py
  ```
- Check offline/online API compatibility and replay isolation when touching scene,
  identity, or replay code:
  ```bash
  python3 scripts/test_offline_scene_api.py
  python3 scripts/test_replay_train_test_split.py
  python3 scripts/test_holdout_cloud_isolation.py
  ```
  `test_offline_scene_api.py` requires CUDA for the full tiny-scene chain and skips
  that chain when CUDA is unavailable.
- Older diagnostics (`scripts/test_masked_adam.py`,
  `archive/debug_scripts/test_training_diagnostic.py`,
  `scripts/virtual_pipeline_sim.py`, `scripts/diagnose_virtual_data.py`) remain
  available for their specific historical paths. MaskedAdam is **not adopted** in
  the current research contract; do not present its flags as recommended defaults.

There is no repository-wide lint or pytest configuration in the current tree. Prefer targeted script-level checks for the code path you changed.

## Architecture overview

This repository is based on 3D Gaussian Splatting but represents geometry as oriented 2D surfel disks and renders them with the custom `diff_surfel_rasterization` CUDA extension.

### Core offline flow

1. `arguments/__init__.py` defines the three shared argument groups:
   - `ModelParams`: dataset/model paths, images folder, resolution, SH degree, background, eval mode.
   - `PipelineParams`: renderer switches such as Python covariance computation and `depth_ratio`.
   - `OptimizationParams`: training iterations, learning rates, densification schedule, regularization weights, and initialization scale.
2. `train.py` constructs `GaussianModel`, loads data through `Scene`, renders random training cameras, computes photometric plus normal/depth-distortion losses, then densifies/prunes the Gaussian set and saves checkpoints/PLY point clouds.
3. `render.py` reloads a trained model, renders train/test/path views, and uses `utils.mesh_utils.GaussianExtractor` with Open3D TSDF fusion for bounded or unbounded mesh extraction.
4. `metrics.py` evaluates rendered test images with SSIM, PSNR, and LPIPS.

### Data loading and scene state

- `scene/dataset_readers.py` supports COLMAP scenes under `sparse/0` plus NeRF Synthetic `transforms_train.json` / `transforms_test.json` scenes.
- For COLMAP input, it converts `points3D.bin` or `points3D.txt` to `points3D.ply` on first load.
- Camera objects are built in `scene/cameras.py` / `utils/camera_utils.py` and carry image tensors plus world/view/projection transforms used by the rasterizer.
- `scene/__init__.py` defines the online `CameraProvider` and `PointCloudProvider`, and re-exports the offline `Scene` class from `scene/offline_scene.py`. `train.py`, `render.py`, and `view.py` still import `Scene` from `scene`; preserve that compatibility API (`getTrainCameras`, `getTestCameras`, `save`, `loaded_iter`). The file `scene/__init__（复件）.py` is only a backup-like artifact, not the source of truth.

### Gaussian representation and rendering

- `scene/gaussian_model.py` owns all learnable tensors: xyz centers, SH features, 2D scaling, rotation quaternions, opacity, optimizer state, densification statistics, PLY save/load, and point append/prune hooks.
- `GaussianModel.create_from_pcd()` initializes surfels from a `BasicPointCloud`; normals can initialize rotations, otherwise identity rotations are used.
- `GaussianModel.training_setup()` creates optimizer parameter groups. This checkout also has optional MaskedAdam support via `scene/masked_adam.py`.
- `gaussian_renderer/__init__.py` wraps `GaussianRasterizer`. It returns RGB plus auxiliary maps used by training and meshing: alpha, rendered normals, expected/median depth, depth distortion, pseudo surface depth, and pseudo normals.
- `utils/point_utils.py`, `utils/graphics_utils.py`, `utils/sh_utils.py`, and `utils/loss_utils.py` provide geometry transforms, spherical harmonics, normal/depth conversion, and image losses.

### Online SLAM additions

- `ros_bridge.py` subscribes to synchronized RGB image and odometry topics plus an asynchronous point cloud topic, converts ROS messages into numpy data, and queues keyframes/point clouds.
- `train_slam.py` replaces filesystem scene loading with ROS data flow. It initializes `SLAMDataBridge`, creates `CameraProvider` and `PointCloudProvider`, waits for the first point cloud and camera frame, then trains continuously until ROS shutdown.
- `CameraProvider` maintains a sliding window of training cameras, sparse test cameras, pose-jump filtering, and optional LiDAR depth binding.
- `PointCloudProvider` bootstraps Gaussians from the first point cloud, optionally extends the map with deduplicated/sampled new points, and shares a lock with the training loop to protect Gaussian tensor and optimizer mutations.
- `replay_bridge.py` records and replays frozen RGB/odometry/cloud streams through replay-specific camera and point-cloud providers. Keep live, replay, and offline evidence separate; replay must not expose future frames or test frames to training.
- `utils/source_identity.py` and `utils/image_identity.py` carry source identity through ingestion and replay. Do not infer source continuity from last-admitted state or from filenames alone.
- SLAM output includes ROS image publishers for rendered previews (`/slam_2dgs/render`, `/slam_2dgs/render_gt`, `/slam_2dgs/lidar_overlay`).

### Current research modules (B/D/G)

The active research line is observation credibility (`D`) → fixed-budget,
forgetting-aware scheduling (`B`) → static-credibility-gated densification (`G`).
The pure-CPU algorithm modules should remain independent of torch/CUDA/ROS where
their contracts require it; SLAM adapters own argument translation and wiring.

- **Module B / scheduling:** `utils/sched_budget.py` contains the standalone
  scheduler; `utils/sched_slam_adapter.py` connects it to `train_slam.py`.
- **Module D / dynamic credibility:** `utils/cred_dynamic.py` contains the
  zero-semantic spatiotemporal estimator; `utils/cred_slam_adapter.py` owns SLAM
  integration and telemetry.
- **Module G / adaptive densification:** `utils/dens_adaptive.py` contains the
  geometry/credibility logic; `utils/dens_slam_adapter.py` owns configuration,
  and `scene/gaussian_model.py` contains the integration hooks.
- **Oxford execution harness:** `cross_dataset/oxford_spires/phase2_dbg/`
  builds isolated workcopies and runs the frozen Phase A arms. Treat generated
  workcopies and frozen reference repositories as derived artifacts, not the
  primary editing surface.

## Important implementation notes

- Most scripts assume CUDA is available; tensors and rasterizer inputs are moved directly to `cuda`.
- `PipelineParams.depth_ratio` chooses expected depth (`0`) versus median depth (`1`) for pseudo-surface depth. The README recommends expected depth for unbounded/large scenes and median depth for bounded scenes such as DTU.
- The renderer currently forces `pipe.convert_SHs_python = False` inside `gaussian_renderer.render`, so SH-to-RGB normally happens in the CUDA rasterizer.
- `get_combined_args()` merges command-line arguments with the saved `<model_path>/cfg_args`; render/evaluation commands may inherit training-time settings from the model directory.
- Do not assume the current working tree is the pristine upstream 2DGS layout: this checkout contains ROS/SLAM and replay paths, source-identity enforcement, B/D/G research modules, diagnostics, and legacy MaskedAdam code that is not adopted by the current research contract.

## Research workflow and documentation layout

- This file is the canonical agent guide. `CLAUDE.md` is a compatibility pointer;
  do not maintain a second copy of these instructions.
- Orientation order: `research/README.md` → `research/objective.md` →
  `research/current_state.md` → `research/handoff.md` → `plan.md` →
  `research/goal_tree.md` → `research/experiments/INDEX.md`. Use `progress.md` and
  `review.md` for the latest round, not as substitutes for current state.
- Claim and metric boundaries: `research/claims/claim_ledger.md`,
  `docs/metrics_protocol.md`, and `docs/system_contract.md`. Experiment lookup:
  `research/experiments/INDEX.md`; chronology: `research/timeline.md`; docs map:
  `docs/README.md`.
- Process rules, roles, experiment lifecycle and naming: `research/protocol.md`.
  Superseded plan snapshots, old audit/review logs and old root logs live under
  `research/archive/` (read-only history, not current state). Do not add new files
  to the repo root.
- After editing markdown links or moving docs, run
  `python3 research/tools/check_links.py`. Repository-owned documentation should
  report `new_broken=0`. If failures point to external `output/s6/...` archives,
  consult `current_state.md` and `handoff.md`; restore the authentic mount and
  rerun the check rather than changing historical links or suppressing failures.
- **Goal-first & intake invariant**: Every experiment or code round must map to a
  node in `research/goal_tree.md` with an explicit question and pass criterion
  (`TBD` / `not_measured` cannot be claimed as passed). New user directions go
  through the step-card intake (`research/protocol.md` §8) before execution.
- **Architect & code-health gate**: Before editing core SLAM files
  (`train_slam.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `ros_bridge.py`,
  `replay_bridge.py`) or adding CLI flags/data paths, follow
  `research/code_health.md`: obtain an Architect landing note
  (`docs/arch/<id>_landing.md`), tag every new CLI flag
  `[ID, experimental|adopted|rejected]` in `help=`, avoid net growth in
  `training()` without a waiver, and run
  `python3 research/tools/code_metrics.py` at round close. Never edit
  `output/stage_sota/gs_a6/source/repo`.
- **Naming & plan hygiene**: Follow `research/naming.md` — use immutable
  `FAMILY-TOPIC[-Rn]` IDs and `Ch.N` for thesis chapters (never bare `§N` for new
  sections or cross-doc links). Keep `plan.md` as live contract only and
  `review.md`/`progress.md` scoped to the latest round + archive index.
- **Truthful state**: Never end a session with unrecorded running jobs
  (`research/current_state.md` "In flight"); keep online, replay, and offline
  evidence separate; update `current_state.md`, `timeline.md`, `INDEX.md`, and
  `handoff.md` on closure.
