# Architect Close Checkpoint — SLAM-POSE-R1

- **Task / Experiment ID**: `SLAM-POSE-R1` (Online Differentiable SE(3) Pose Refinement, Localization Bridge & Oxford/M3DGR Pipeline Fix)
- **Date (UTC)**: 2026-11-29
- **Landing Note**: [slam_pose_fix_landing.md](slam_pose_fix_landing.md)
- **Pre-registration**: [slam_pose_fix_prereg.md](../graduation/slam_pose_fix_prereg.md)
- **Report**: [slam_pose_fix_report.md](../graduation/slam_pose_fix_report.md)
- **Closed Dossier**: [SLAM-POSE-R1/meta.md](../../research/experiments/closed/SLAM-POSE-R1/meta.md) *(closed under `DEC-058`)*
- **Verdict**: **`ok`** (`train_slam.py::training()` **shrank `3072 → 3060` lines** [`-12` net, strictly `<= 3072`, zero waiver needed]; all `15` new CLI flags are tagged `[SLAM-POSE-R1, experimental]` and default OFF; `ros_bridge.py`, `replay_bridge.py`, `gaussian_renderer/__init__.py`, and frozen `output/stage_sota/gs_a6/source/repo` have **`0` delta**; every function across all 10 new/modified helper, runner, evaluator, and test files has AST `max_fn_len <= 139 <= 150`; `utils/traj_eval.py` has `0` torch/CUDA/ROS imports; all pure-CPU gates PASS).

---

## 1. Code-Health Metrics Diff (`python3 research/tools/code_metrics.py`)

Directly verified at `SLAM-POSE-R1` close (`2026-11-29`):

```text
train_slam.py                      lines=  7516 flags= 271 longest=[(3060, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2229 flags=   0 longest=[(420, '_ingest_loop_impl'), (146, '__init__')]
scene/gaussian_model.py            lines=  1523 flags=   0 longest=[(158, '_merge_close_points_impl'), (123, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
scripts/ {'entries': 391, 'tests': 92, 'runners': 19} utils modules 51
```

| File / Metric | Landing Baseline (`DEC-057`) | Close Checkpoint (`SLAM-POSE-R1`) | Delta | Budget / Invariant ([slam_pose_fix_landing.md](slam_pose_fix_landing.md)) | Status |
| --- | ---: | ---: | ---: | --- | --- |
| `train_slam.py` total lines | `7474` | `7516` | `+42` | Thin delegation + 15 CLI flag defs | **PASS** |
| **`train_slam.py::training()` lines** | `3072` | **`3060`** | **`-12`** | **`<= 3072` (zero net growth)** | **PASS** |
| `train_slam.py` CLI flags | `256` | `271` | `+15` | `15/15` `[SLAM-POSE-R1, experimental]`, default OFF | **PASS** |
| `scene/cameras.py` (`Camera.update_pose`) | `100` | `113` | `+13` | Opt-in pose update helper (`0` `__init__` change) | **PASS** |
| `scene/gaussian_model.py` (`_merge` / `extend_xyz`) | `1515` (`158` / `118`) | `1523` (`158` / `123`) | `+8` (`0` / `+5`) | `_merge == 158`, `extend_xyz <= 124`, opt-in birth clamp | **PASS** |
| `scene/__init__.py` | `2210` | `2229` | `+19` | Opt-in `cred_raw_cadence` (train-only, `0` leak) & `latest_cloud_max` | **PASS** |
| `ros_bridge.py` / `replay_bridge.py` / `gaussian_renderer/__init__.py` | `1325` / `967` / `286` | **`1325` / `967` / `286`** | **`0` / `0` / `0`** | Frozen (`0` delta) | **PASS** |
| `utils/` module count | `47` | `51` | `+4` | `pose_refiner`, `traj_bridge`, `traj_eval`, `slam_health` | **PASS** |
| `scripts/` entries | `388` | `391` | `+3` | `scripts/slam_pose_r1/`, `slam_pose_bridge_test.py`, `slam_pose_r1_test.py` | **PASS** |
| Frozen repos (`gs_a6/source/repo`, `oxford_spires/integration/source/repo`, `sched_b2/`) | Frozen | Frozen | **`0`** | Immutability invariant | **PASS** |

---

## 2. Module AST Audit & Dependency Boundaries (`max_fn_len <= 150`)

Directly audited via Python `ast.parse` on `2026-11-29`:

| File | Total Lines | Longest Function (`lines`) | Dependency / Architecture Check | Status |
| --- | ---: | --- | --- | --- |
| [utils/pose_refiner.py](../../utils/pose_refiner.py) | `559` | `refine_camera_pose` (`136`) | PyTorch + NumPy, `0` ROS dep, CPU & CUDA compatible, detached proxy (`0` grad leakage on `gaussians`) | **PASS** |
| [utils/traj_bridge.py](../../utils/traj_bridge.py) | `356` | `export` (`46`) | Pure CPU safe when `rospy` absent; exact inverse of `ros_bridge.compose_w2c` (`err <= 3.72e-15 m`) | **PASS** |
| [utils/traj_eval.py](../../utils/traj_eval.py) | `289` | `evaluate_trajectory` (`70`) | **Pure NumPy/SciPy (`0` torch/CUDA/ROS imports)**; `evo 1.38.1` `D02` parity `2.16e-15 m` | **PASS** |
| [utils/slam_health.py](../../utils/slam_health.py) | `367` | `maybe_refine_camera_and_record` (`64`) | Scale clamp (`exp_avg`-only zeroing on hits), bounded cloud drain, `train_slam.py` lifecycle helpers | **PASS** |
| [scripts/slam_pose_r1/run_slam_pose_r1.py](../../scripts/slam_pose_r1/run_slam_pose_r1.py) | `460` | `build_arm_commands` (`126`) | Unified 6-arm runner (`D02` + `Oxford`), `0` `/media/` refs, `0` legacy dynamic masks | **PASS** |
| [scripts/slam_pose_r1/eval_oxf_pose_r1.py](../../scripts/slam_pose_r1/eval_oxf_pose_r1.py) | `451` | `main` (`110`) | `--white-background` NVS-128, `raw_virtual` BGR→RGB, white-bg forgetting, `gt-tum.txt` ATE/RPE | **PASS** |
| [scripts/slam_pose_r1/build_oxf_pose_workcopy.py](../../scripts/slam_pose_r1/build_oxf_pose_workcopy.py) | `260` | `_patch_train_slam` (`71`) | Isolated workcopy builder (`0` edits to frozen `phase2_dbg/` or `sched_b2/`) | **PASS** |
| [scripts/stage2_m3dgr/eval_stage2_m3dgr.py](../../scripts/stage2_m3dgr/eval_stage2_m3dgr.py) | `662` | `_eval_fixed40_and_forgetting` (`139`) | Extended with `d02_fix_*` & `eval_localization_tum` against `D02_GT.tum` | **PASS** |
| [scripts/slam_pose_bridge_test.py](../../scripts/slam_pose_bridge_test.py) | `448` | `test_2_synthetic_pose_refinement` (`112`) | `5/5` pure-CPU unit gate | **PASS** |
| [scripts/slam_pose_r1_test.py](../../scripts/slam_pose_r1_test.py) | `278` | `test_camera_update_pose_and_slam_health` (`68`) | `4/4` pure-CPU integration/AST/dry-run gate | **PASS** |

### Core SLAM Hook Verification (`git diff --stat`)
- `scene/cameras.py` (`+13`): added `Camera.update_pose(self, R, T)` recomputing `world_view_transform`, `full_proj_transform`, and `camera_center`.
- `scene/gaussian_model.py` (`+10/-?`, net `+8`): opt-in `_slam_max_birth_scale` clamp in `create_from_pcd` and `extend_xyz`.
- `scene/__init__.py` (`+23/-?`, net `+19`): opt-in `cred_raw_cadence` pre-decimation train-only raw frame cache (`0` test leakage) + opt-in `latest_cloud_max` bounded drain via `utils.slam_health.drain_latest_clouds`.
- `train_slam.py` (`135` changed lines across hook delegation, 15 CLI flags, and extraction of `_run_terminal_fixed40_eval` + AB-BA lock-order fix passing `all_cameras=None` inside `with gaussians_lock:`), resulting in **`training() = 3060 <= 3072`**.

---

## 3. Pure-CPU Verification Gate Results (`CUDA_VISIBLE_DEVICES=""`)

Directly re-executed at close (`2026-11-29`):
1. `CUDA_VISIBLE_DEVICES="" python3 scripts/slam_pose_r1_test.py`: **`4/4 PASS`** (`test_camera_update_pose_and_slam_health`, `test_eval_localization_and_oxford_bgr` [`6,725` Oxford KFs indexed + TLS/CLI checks], `test_dry_run_all_6_arms_and_oxf_workcopy` [`6/6` arms + Oxford workcopy AST parity], `test_code_health_ast_and_flag_tags` [`training=3060<=3072`, `flags=271`, `max_fn=139<=150`]).
2. `CUDA_VISIBLE_DEVICES="" python3 scripts/slam_pose_bridge_test.py`: **`5/5 PASS`** (`se3_exp` ortho `3.33e-16` / autograd `3.74e-10`; synthetic pose recovery `0.576 mm / 0.0077 deg` & dynamic outlier resistance `cred=0.62 mm` vs `uniform=24.26 mm`; `w2c_to_world_body` round-trip `3.72e-15 m`; `TrajectoryBridge` + `traj_eval` vs `evo 1.38.1` `D02_FE_first` `max_stat_diff=2.16e-15 m`; AST `max_fn=136 <= 150`).
3. `CUDA_VISIBLE_DEVICES="" python3 scripts/stage2_m3dgr_test.py`: **`4/4 PASS`** (`8/8` Stage 2 arms, box/leak/cred helpers, `source_identity` parity, AST `max_fn=139<=150`, `training=3060<=3072`).
4. Pre-GPU Wave 1 regression suites verified by `@sched-b2` & `@verifier` (`#130`, `#133`): `scripts/cred_d2_test.py`, `scripts/dens_g2_test.py`, `scripts/tests/test_sched_b1.py`, `scripts/sched_b2_test.py`, `scripts/test_replay_train_test_split.py`, `scripts/test_holdout_cloud_isolation.py` — all **PASS**.

---

## 4. CLI Flag Lifecycle (`15` New Experimental Flags) & Technical Debt Notes

- **All `15` new flags in `train_slam.py`** are verified tagged `[SLAM-POSE-R1, experimental]` and default OFF (`False` / `off` / `0`):
  `--slam_scale_clamp`, `--slam_scale_clamp_max_m`, `--slam_latest_cloud_max`, `--cred_d2_raw_cadence`, `--pose_refine_mode`, `--pose_refine_steps`, `--pose_refine_lr_rot`, `--pose_refine_lr_trans`, `--pose_refine_prior_weight`, `--pose_refine_depth_weight`, `--pose_refine_max_trans_m`, `--pose_refine_max_rot_deg`, `--pose_refine_from_iter`, `--traj_bridge_enabled`, `--traj_bridge_ros_pub`.
- **Minor Technical Debt & Follow-Up Items (Non-Blocking)**:
  1. **`eval_oxf_pose_r1.py` throughput parser**: Recorded `throughput: {"last_N": null, "status": "empty"}` in `oxf_pose_r1_summary.json` even though `model/fps_log.csv` has `86`/`87` valid rows (`active_med = 7.40 / 6.80 iter/s`). Fix path/column lookup in `eval_oxf_pose_r1.py` before next Oxford sweep.
  2. **`PoseRefiner` wall-time budget on large outdoor maps (`N ≈ 550k`)**: At `steps = 10` on `550,435` surfels, per-call refinement averaged `268.7 ms` (`~66.6 s` over `248` keyframes). Supporting `steps = 4–5` or early skipping on already-low photometric error will preserve iteration count on outdoor runs.
  3. **Indoor dynamic pose refinement cadence**: Single-shot birth refinement (`--pose_refine_mode keyframe`) on `0.7 Hz` sparse indoor `D02` views was safely rejected (`0–1.3%` accept). Evaluating periodic sliding-window refinement (`--pose_refine_mode window`) once multi-view surfel density stabilizes is the natural next step for `G10`.
  4. **Oxford `tls_360s`**: Not executed during `SLAM-POSE-R1` (`tls_360s = null`); re-enable `--run-tls` in future multi-seed Oxford runs.
