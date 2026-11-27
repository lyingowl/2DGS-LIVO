# Architect landing — OXF-RAM-FIX — 2026-11-19 UTC

## 1. Code-health baseline (2d-gaussian-splatting repo)

Baseline via `python3 research/tools/code_metrics.py`:
- `train_slam.py`: `7339` lines, `241` flags, longest `training()` `3109` lines
- `ros_bridge.py`: `1319` lines, `0` flags; `replay_bridge.py`: `967` lines, `0` flags
- `scene/__init__.py`: `2201` lines, longest `_ingest_loop_impl` `404` lines
- `scripts/`: `379` entries; `utils/`: `40` modules

This round makes **zero** edits and adds **zero** CLI flags to `2d-gaussian-splatting` core SLAM files (`train_slam.py`, `scene/__init__.py`, `ros_bridge.py`, `replay_bridge.py`), `output/stage_sota/gs_a6/source/repo`, or frozen Oxford integration tools (`output/cross_dataset/oxford_spires/integration/`).

## 2. Surgical landing places

### A. External frontend repo (`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/`)
1. `include/vio.h` & `src/vio.cpp`:
   - Add opt-in parameters `int feat_map_max_frame_age = 0;` and `int feat_map_prune_interval = 20;` (default `0` = disabled, preserving legacy M3DGR and all other configs bit-for-bit).
   - Add `void VIOManager::pruneVisualMapByFrameAge()` invoked at the very end of `VIOManager::processFrame()` (after `updateReferencePatch` and `dumpDataForColmap`, when `visual_submap` and `retrieve_voxel_points` are no longer dereferenced until reset on the next frame). Clears `visual_submap->voxel_points` and `retrieve_voxel_points`, deletes `Feature*` with `id_ < cur_id - feat_map_max_frame_age`, deletes empty `VisualPoint*` and empty `VOXEL_POINTS*` buckets, and calls `malloc_trim(0)` under `#ifdef __GLIBC__`.
   - Fix unconditional leak of `float *patch_temp` in `VIOManager::updateVisualMapPoints()` (move allocation and `getImagePatch` inside `if (add_flag)`).
   - Fix `Warp*` leak in `VIOManager::retrieveFromVisualSparseMap()` when `!normal_en` (delete pointers before `warp_map.clear()`).
2. `src/visual_point.cpp`:
   - In `VisualPoint::deleteFeatureRef(Feature *ftr)`, also reset `is_converged_ = false` when `ref_patch == ftr`, preventing stale convergence flag on a point whose reference patch was evicted.
3. `include/LIVMapper.h` & `src/LIVMapper.cpp`:
   - Read `vio/feat_map_max_frame_age` (default `0`) and `vio/feat_map_prune_interval` (default `20`), forward to `vio_manager`.
4. `config/oxford_spires.yaml`:
   - Explicitly opt in: `feat_map_max_frame_age: 400`, `feat_map_prune_interval: 20` under `vio:`. Preserves `1440x1080` resolution, `scale: 1.0`, extrinsics, and `/rgb_img`/`/aft_mapped_to_init`/`/cloud_registered`/`/slam_2dgs/source_meta` topic contracts unchanged.

### B. Verification scripts (`cross_dataset/oxford_spires/oxf_ram_fix/`)
- `run_ram_fix_host.sh`: Launches single `361 s` controlled run into `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix` with `--max-gib 1.8171 --total-cap-gib 18.1 --duration-sec 361 --wall-timeout-sec 600` wrapped by `cross_dataset/oxford_spires/oxf_ram_obs/observe_ram_obs.py`.
- `verify_ram_fix.py`: Reuses `oxf_ram_obs/analyze_ram_obs.py` plus runs full-window endpoint, legacy-vs-GATE two-arm trace, replay metadata isolation (+ counterexample fixture), and `0–287 s` trajectory comparison against `OXF-RAM-OBS`.

## 3. Equivalence and safety checks

- `catkin_make` builds cleanly with zero errors; existing unit test `test_dyn_cleanup` (if runnable) passes.
- Default `feat_map_max_frame_age = 0` keeps legacy path disabled.
- `python3 research/tools/code_metrics.py` verified unchanged at round close.
