# SLAM-POSE-R6 Architect landing note

2026-12-01 · G10 · [preregistration](../graduation/slam_pose_r6_prereg.md)

Baseline (`python3 research/tools/code_metrics.py`): `train_slam.py` 7,542 lines, `training()` 3,059 lines, 277 flags; `scene/__init__.py` 2,289 lines; `scripts/` 401 entries, `utils/` 53 modules. No net growth in `training()`, and never edit `output/stage_sota/gs_a6/source/repo`.

- **Landing**:
  - New standalone pure-CPU module `utils/map_sidecar_loc.py` (0 `torch`/CUDA/ROS, every function `<= 150` lines) owning bounded async worker queue (`maxsize=128`), private `np.random.default_rng(seed)`, 2D LK tracking on verified non-test frames, causal 2-view static LiDAR+`q_hat` landmark promotion, deterministic PnP-RANSAC + regularized Gauss-Newton trust-region refinement, exact raw fallback, and `trajectory_sidecar.tum` / JSON / JSONL export.
  - Thin lifecycle integration in `utils/slam_health.py` (`SlamPoseRuntime.sidecar_loc`, initialized in `init_pose_and_traj_bridge`, exported in `finalize_traj_bridge`).
  - Non-blocking lock-free handoff in `scene/__init__.py` (`CameraProvider._ingest_loop_impl`): `return_cpu_points=True` when `_cred_on or _sidecar_on`; track-only handoff on rate-limited non-test frames after split verification (`not is_test_frame`); keyframe handoff outside `_cameras_lock` **after** `_cred_adapter.process_keyframe` finishes; `stop_ingest()` drains `sidecar_loc` after thread join.
  - `train_slam.py`: pass `sidecar_loc=_slam_health.sidecar_loc` on existing `CameraProvider(...)` line (`training()` net delta `0`: `3059 -> 3059`), plus one flag `--map_loc_sidecar` (`default=False`, help tagged `[SLAM-POSE-R6, experimental]`).
- **Verification & Isolation**:
  - CPU unit tests (`scripts/slam_pose_r6/test_sidecar.py`) pinning OFF equivalence, `imu_fastlivo` / `lidar_legacy` extrinsic roundtrip, causal `t_landmark < t_query`, dynamic `q_hat` rejection, trust-region fallback exactness, and zero mutation of inputs or global RNG.
  - Existing Phase A CPU gates (`cred_d2_test.py`, `dens_g2_test.py`, `test_sched_b1.py`) and isolation checks (`test_replay_train_test_split.py`, `test_holdout_cloud_isolation.py`, `test_offline_scene_api.py`).
  - Paired runner & analyzer (`scripts/slam_pose_r6/run.py`, `analyze.py`) verifying identical published inputs, `leak_audit` clean, `trajectory_refined == trajectory_raw_odom`, causal timestamps, localization ATE/RPE (`2.0 s` primary + `1.0 s` descriptive), throughput, `fixed40` PSNR, and VRAM.
- **Close gate**: run `python3 research/tools/code_metrics.py`, record baseline→final metrics, `--map_loc_sidecar` lifecycle (`experimental` or `rejected` if negative), dead code, and Architect verdict after independent review.
