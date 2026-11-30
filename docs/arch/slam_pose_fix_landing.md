# Architect Landing Note — SLAM-POSE-R1

- **Task / Experiment ID**: `SLAM-POSE-R1` (Online Differentiable SE(3) Pose Refinement, Localization Bridge & Oxford/M3DGR Pipeline Fix, mapped to [goal_tree.md](../../research/goal_tree.md) rows `G10`, `G12`, `G13`, `G14`, `G15`, `G16`)
- **Date (UTC)**: 2026-11-29
- **Resource Class**: Wave 1 pure-CPU module & hook engineering + CPU verification gates (`0` GPU until `@verifier [gate PASS]`) → Wave 2 serialized RTX 3060 Laptop-emulated (`100.0 W / 1455 MHz`, `6144 MiB` cap) paired runs on M3DGR `Dynamic02` (`4` arms) & Oxford Spires `keble_04` (`2` arms)
- **Pre-registration**: [slam_pose_fix_prereg.md](../graduation/slam_pose_fix_prereg.md)
- **Closed Dossier**: [SLAM-POSE-R1/meta.md](../../research/experiments/closed/SLAM-POSE-R1/meta.md)
- **Closed Predecessors**: [stage2_m3dgr_checkpoint.md](stage2_m3dgr_checkpoint.md) (`DEC-057`, `REV-STAGE2-M3DGR: PASS` w/ `S2-E1..S2-E4`) · [cred_d3_checkpoint.md](cred_d3_checkpoint.md) (`DEC-056`)
- **Governance Gate ([code_health.md](../../research/code_health.md))**: Approves 4 new helper modules (`max_fn_len <= 150`, zero new CUDA compilation) and strictly bounded, opt-in, default-OFF thin core SLAM hooks in `scene/cameras.py`, `scene/gaussian_model.py`, `scene/__init__.py`, and `train_slam.py` with **0 net line growth inside `train_slam.py::training()` (`<= 3072` lines)**. `ros_bridge.py`, `replay_bridge.py`, and frozen reference `output/stage_sota/gs_a6/source/repo` remain untouched (`0` delta).

---

## 1. Baseline Code-Health Metrics (Post-`DEC-057`, `python3 research/tools/code_metrics.py`)

```text
train_slam.py                      lines=  7474 flags= 256 longest=[(3072, 'training'), (372, 'training_report')]
ros_bridge.py                      lines=  1325 flags=   0 longest=[(264, '_pc_callback_impl'), (171, '_sync_callback_impl')]
replay_bridge.py                   lines=   967 flags=   0 longest=[(156, '_load'), (118, '_load')]
scene/__init__.py                  lines=  2210 flags=   0 longest=[(412, '_ingest_loop_impl'), (144, '__init__')]
scene/gaussian_model.py            lines=  1515 flags=   0 longest=[(158, '_merge_close_points_impl'), (118, 'extend_xyz')]
gaussian_renderer/__init__.py      lines=   286 flags=   0 longest=[(199, 'render'), (17, '_get_or_realloc_buffer')]
```

---

## 2. Approved New Modules (`max_fn_len <= 150`, Zero New CUDA Compilation)

| Module | Owner | Dependency Boundary | Public Contract |
| --- | --- | --- | --- |
| `utils/pose_refiner.py` | Wave 1B (`@dens-g2-prep`) | PyTorch + NumPy (`0` ROS hard dep; works on CPU & CUDA) | `se3_exp(xi)` (differentiable Rodrigues w/ Taylor branch `theta < 1e-5`), `rotmat_to_quat(R)`, `quat_mul(q1, q2)` (`wxyz` matching `scene/gaussian_model.py`), `transform_gaussians_for_camera_delta(xyz, rot, w2c, dR, dt)` (applies $\Delta T_{\mathrm{world}} = T_{cw}^{-1}\Delta T\,T_{cw}$ to detached copies while holding `viewmatrix` fixed so `diff_surfel_rasterization` backprops exact gradients to `xi` with zero gradient accumulation on `gaussians`), `PoseRefinerConfig`, `PoseRefiner.refine_camera_pose(...)` (Adam on `xi`, credibility-weighted RGB L1 on `alpha >= min_valid_alpha` + optional Huber depth vs `lidar_depth` + L2 prior, trust-region clamps `max_trans_m`/`max_rot_rad`, strict loss-improvement accept/reject gate). |
| `utils/traj_bridge.py` | Wave 1B (`@dens-g2-prep`) | Pure CPU compatible when `rospy` absent; optional ROS pubs | `w2c_to_world_body(R_cam_T, T_cw, T_lidar_camera, pose_chain='lidar_legacy', T_imu_lidar=None) -> (pos_xyz, quat_xyzw)` exact mathematical inverse of [ros_bridge.py](../../ros_bridge.py#L90-L98) `compose_w2c`; `TrajectoryBridge` with optional `/slam_2dgs/odom` (`nav_msgs/Odometry`) and `/slam_2dgs/path` (`nav_msgs/Path`) when `enable_ros_pub=True`, `record_raw(...)`, `record_refined(...)`, and `export(out_dir)` writing strictly sorted unique-timestamp `trajectory_raw_odom.tum`, `trajectory_refined.tum`, and `pose_refine_summary.json`. |
| `utils/traj_eval.py` | Wave 1B (`@dens-g2-prep`) | Pure NumPy/SciPy (`0` torch/CUDA/ROS deps) | `load_tum(path)`, `associate_timestamps(ts_est, ts_gt, max_dt=0.02)`, rigid `umeyama_se3(src_pts, dst_pts)` ($\det(R)=+1$, scale fixed at `1.0`), `evaluate_trajectory(est_tum_path, gt_tum_path, max_dt=0.02, rpe_delta_sec=1.0)` returning `ate_trans_m` (`rmse, mean, median, std, min, max`), `ate_rot_deg`, `rpe_trans_m`, `rpe_rot_deg`, `matches`, `est_total`, `gt_total`, `coverage_frac`, `time_residual_p95_sec`. |
| `utils/slam_health.py` | Wave 1C (`@sched-b2`) | PyTorch + NumPy (`0` ROS hard dep) | `apply_scale_clamp(gaussians, max_scale_m=0.25, zero_clamped_exp_avg=True)` (clamps log-scales in-place & zeroes Adam `exp_avg` only on clamped axes), `drain_latest_clouds(queue, max_take=4)` (bounded latest-K drain preventing `qsize=499` lock starvation), and thin `train_slam.py` orchestration helpers `init_pose_and_traj_bridge(...)`, `maybe_refine_camera_and_record(...)`, `finalize_traj_bridge(...)`. |

---

## 3. Approved Core SLAM Thin Hooks & Exact Line Ranges

Every hook below is **strictly opt-in** (default OFF = bit-exact legacy behavior). No other core SLAM files may be edited.

| Core File | Exact Hook Line Range | Approved Change & Budget |
| --- | --- | --- |
| [scene/cameras.py](../../scene/cameras.py#L81-L87) | End of `Camera.__init__` (`L86`) | Add `Camera.update_pose(self, R, T)` (~10 lines): updates `self.R`, `self.T` and recomputes `world_view_transform`, `full_proj_transform`, `camera_center` on the same device as `self.world_view_transform` using `getWorld2View2(R, T, self.trans, self.scale)`. Zero changes to `__init__` or `MiniCam`. |
| [scene/gaussian_model.py](../../scene/gaussian_model.py#L618-L700) | `create_from_pcd` (`L629-630`) & `extend_xyz` (`L684-697`) | Optional `max_birth_scale: Optional[float] = None` (default `None` = unchanged; also read from `getattr(training_args, 'slam_scale_clamp_max_m', None)` when `getattr(training_args, 'slam_scale_clamp', False)` is True): clamp birth log-scales via `scales.clamp_max_(math.log(max_birth_scale))` immediately after `dist2`/curvature init (~6 net lines total; `create_from_pcd <= 40` lines, `extend_xyz <= 124` lines, `_merge_close_points_impl` untouched at `158`). |
| [scene/\_\_init\_\_.py](../../scene/__init__.py#L296-L325) & [L989-1082](../../scene/__init__.py#L989-L1082) | `CameraProvider.__init__` (`L318-322`), pre-decimation gate (`L989-1019`), CRED-D2 hook (`L1072-1081`) | Add opt-in `cred_raw_cadence: bool = False` (default `False`). When enabled, cache the immediately preceding raw RGB frame + pose (`_last_raw_frame`) **before** `train_accept_min_interval_sec` rejection (`L990-1019`) and pass that consecutive ~20 Hz (`~50 ms`) previous frame into `self._cred_adapter.process_keyframe(...)` (or feed a lightweight raw-frame cache helper) so Module D DIS optical flow no longer clamps `dt_prev_ms = 500.0 ms` on `0.7 Hz` decimated train keyframes (directly closing `STAGE2-M3DGR` erratum `S2-E3`). Must stay outside `_cameras_lock` and skip `is_test_frame` (`0` test leakage). |
| [scene/\_\_init\_\_.py](../../scene/__init__.py#L1204-L1235) & [L1370-1382](../../scene/__init__.py#L1370-L1382) | `PointCloudProvider.__init__` (`L1228-1232`) & `_ingest_loop` (`L1376-1381`) | Add opt-in `latest_cloud_max: int = 0` (default `0` = legacy single-`get()` FIFO unchanged). When `latest_cloud_max > 0`, drain queued clouds via `utils.slam_health.drain_latest_clouds(self._pc_queue, max_take=self._latest_cloud_max)` while preserving recorder integrity (only non-recorded or latest clouds superseded cleanly; recorder still sees raw clouds if enabled). |
| [train_slam.py](../../train_slam.py#L4201-L4260), [L5269-5278](../../train_slam.py#L5269-L5278), [L5809-5814](../../train_slam.py#L5809-L5814), [L6507](../../train_slam.py#L6507), [L7415](../../train_slam.py#L7415) | Provider init (`L4229`, `L4259`), pose/traj init, training loop (`L5270`, `L5810`), shutdown (`L6507`), CLI args (`L7415`) | **(1)** Add the 15 opt-in CLI flags listed in §4 (all default OFF, all tagged `[SLAM-POSE-R1, experimental]`). **(2)** Delegate all runtime logic to 1-line helper calls in `utils/slam_health.py` (`init_pose_and_traj_bridge`, `maybe_refine_camera_and_record`, `apply_scale_clamp`, `finalize_traj_bridge`). **(3)** **Strict `training() <= 3072` lines (0 net growth)**: offset the ~6–8 hook lines inside `training()` by extracting one small self-contained existing block out of `training()` (e.g., [L6550-6572](../../train_slam.py#L6550-L6572) `_run_terminal_fixed40_eval(...)`, 22 lines, or [L6661-6670](../../train_slam.py#L6661-L6670) `_log_s4_timing(...)`, 10 lines) into a module-level helper so `code_metrics.py` reports `training() <= 3072` with zero waiver needed. |
| `ros_bridge.py`, `replay_bridge.py`, `output/stage_sota/gs_a6/source/repo` | Untouched (`0` lines) | Frozen reference & bridge contracts remain byte-for-byte unchanged. |

---

## 4. New CLI Flag Lifecycle (`15` Opt-In Flags, All Default OFF)

Every flag below MUST include `[SLAM-POSE-R1, experimental]` in `help=` at [train_slam.py](../../train_slam.py#L7415) and preserve legacy behavior when omitted:

| Flag | Type / Choices | Default | Purpose |
| --- | --- | --- | --- |
| `--slam_scale_clamp` | `store_true` | `False` | Enable birth + post-step surfel scale clamping via `utils/slam_health.py`. |
| `--slam_scale_clamp_max_m` | `float` | `0.25` | Max surfel radius in meters when `--slam_scale_clamp` is active. |
| `--slam_latest_cloud_max` | `int` | `0` | Bounded latest-cloud drain cap in `PointCloudProvider` (`0` = legacy FIFO). |
| `--cred_d2_raw_cadence` | `store_true` | `False` | Cache pre-decimation raw RGB+pose frame in `CameraProvider` for ~20 Hz Module D flow. |
| `--pose_refine_mode` | `off \| keyframe \| window` | `'off'` | Differentiable SE(3) 2DGS camera pose refinement mode. |
| `--pose_refine_steps` | `int` | `10` | Max Adam iterations per refinement call. |
| `--pose_refine_lr_rot` | `float` | `1e-3` | Rotation (`so(3)`) learning rate for `PoseRefiner`. |
| `--pose_refine_lr_trans` | `float` | `3e-3` | Translation learning rate for `PoseRefiner`. |
| `--pose_refine_prior_weight` | `float` | `0.05` | L2 odometry-prior regularization weight on $\|\omega\|^2 + \|t\|^2$. |
| `--pose_refine_depth_weight` | `float` | `0.1` | Optional Huber depth loss weight against valid `lidar_depth`. |
| `--pose_refine_max_trans_m` | `float` | `0.15` | Trust-region translation clamp in meters. |
| `--pose_refine_max_rot_deg` | `float` | `5.0` | Trust-region rotation clamp in degrees (`~0.087 rad`). |
| `--pose_refine_from_iter` | `int` | `200` | First training iteration at which pose refinement may run. |
| `--traj_bridge_enabled` | `store_true` | `False` | Record raw & refined poses via `TrajectoryBridge` and export TUM + summary JSON. |
| `--traj_bridge_ros_pub` | `store_true` | `False` | Publish `/slam_2dgs/odom` and `/slam_2dgs/path` when `TrajectoryBridge` & ROS are active. |

---

## 5. Dataset Invalidation & Exclusion Rationale

1. **`M3DGR Occlusion01` (`occ_b0`, `occ_bd3`, `occ_bdg3`) — INVALIDATED as a Quantitative NVS Benchmark**:
   - Direct RGB inspection of persisted `STAGE2-M3DGR` visual panels (`output/graduation/stage2_m3dgr/occ_b0/eval_stage2_m3dgr/panels/rep_00_fixed_00.png` and `rep_28_fixed_28.png`) confirms that the ground-truth images are a **near-uniform solid cyan screen** (physical lens occlusion):
     - `rep_00` GT (left third): `mean_RGB = [52.8, 147.0, 173.9]`, `std = [26.1, 12.9, 10.8]`;
     - `rep_28` GT (left third): `mean_RGB = [40.5, 141.6, 171.8]`, `std = [27.7, 13.0, 10.4]` (contrasted with natural `D02` `rep_00` `mean_RGB = [97.3, 99.2, 99.0]`, `std = [67.2, 68.8, 69.5]`).
   - Fitting a nearly constant cyan plane trivially inflates PSNR to `27.87–30.22 dB` (`SSIM 0.850–0.858`) without reconstructing real 3D scene geometry. Historical `STAGE2-M3DGR` numbers remain archived as factual execution history, but `Occlusion01` MUST NOT be used to claim NVS/mapping quality in `SLAM-POSE-R1` or thesis main tables.
2. **`M3DGR Varying-illu01` — EXCLUDED**:
   - Severe global illumination/exposure swings violate static-radiance 2DGS photometric assumptions and confound dynamic-object credibility (`Module D`) and photometric SE(3) pose refinement (`PoseRefiner`). `SLAM-POSE-R1` restricts evaluation strictly to normal-lighting **Dynamic (`M3DGR Dynamic02`)** and **Static (`Oxford Spires keble_04`)**.

---

## 6. Oxford Spires Color / BGR / Sky-Background / Remap / FOV Root-Cause Diagnosis (CPU-Verified)

Inspected directly on:
- Replay keyframes: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/keyframes/000000.npz` (`cam0:1710256665.278851035`), `000001.npz` (`cam0:1710256665.328850535`), and mid-sequence neighbors `003819.npz` / `003820.npz` (`±50 ms` of test frame `cam0:1710256867.276465037`);
- Raw virtual archive: `output/cross_dataset/oxford_spires/diagnostics/oxf_domain/raw_virtual/cam0_1710256867.276465037.npz`;
- Official processed JPEG: `output/cross_dataset/oxford_spires/assets/nvs/nvs_keble_04/images_train_eval/alphasense_driver_ros_cam0_debayered_image_compressed/train_1710256867.276465037.jpg`;
- Frozen Phase A renders: `output/graduation/phase2_dbg/{bd_r2,bdg_r2}/eval_sched_b2/nvs_and_depth/renders/`;
- Pipeline code: [virtual_camera_node.py](../../cross_dataset/oxford_spires/adapter/virtual_camera_node.py), [extract_raw_virtual.py](../../cross_dataset/oxford_spires/oxf_domain/extract_raw_virtual.py), [oxf_domain_diagnostics.py](../../cross_dataset/oxford_spires/oxf_domain/oxf_domain_diagnostics.py), [projection.py](../../cross_dataset/oxford_spires/projection.py), [ros_bridge.py](../../ros_bridge.py), [image_identity.py](../../utils/image_identity.py), [causal_replay.py](../../utils/causal_replay.py), [train_phase2_dbg.sh](../../cross_dataset/oxford_spires/phase2_dbg/train_phase2_dbg.sh), [oxford_eval_run.py](../../cross_dataset/oxford_spires/oxford_eval_run.py), [eval_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py).

### Root Cause 1 — **Black `[0, 0, 0]` Background on Overcast White Sky (PRIMARY NVS LOSS — Actionable Fix)**
- **Exact Code Locations**:
  - Training: [train_phase2_dbg.sh](../../cross_dataset/oxford_spires/phase2_dbg/train_phase2_dbg.sh#L260-L300) omits `--white_background` → [train_slam.py](../../train_slam.py#L4420) sets `bg_color = [0, 0, 0]`.
  - Official NVS-128 eval: [oxford_eval_run.py](../../cross_dataset/oxford_spires/oxford_eval_run.py#L289) (`--white-background`, default `False`) → [L349-350](../../cross_dataset/oxford_spires/oxford_eval_run.py#L349-L350) sets `background = [0., 0., 0.]`.
  - Forgetting eval: [eval_sched_b2.py](../../cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py#L123) hardcodes `bg = torch.tensor([0.0, 0.0, 0.0])`.
- **Measured Damage**:
  - `keble_04` is an outdoor courtyard under bright overcast white sky (`official` sky pixels `n=6,747`: `mean_RGB = [0.964, 0.971, 0.979]`; `raw_virtual` RGB sky: `[0.899, 0.940, 0.881]`) where LiDAR has zero returns.
  - In `OXF-ENTRY` (`domain_summary.json:78-79`), near-black render pixels (`max_RGB < 8/255`) were `27.37%` of pixels and caused **`66.19%` of total SSE** (`0.0%` near-black in official GT).
  - Even on frozen Phase A `bd_r2` (evaluated against official NVS-128):
    - `in` (`n=23`): `2.17%` near-black pixels cause **`25.8%` of total SSE** (`gt_mean_on_nb = 0.723`); replacing just those near-black pixels with `[1,1,1]` raises `in` PSNR from **`14.583 → 16.359 dB (+1.777 dB)`**.
    - `out` (`n=105`): `5.45%` near-black pixels cause **`46.3%` of total SSE** (`gt_mean_on_nb = 0.933`); replacing them with `[1,1,1]` raises `out` PSNR from **`12.592 → 16.635 dB (+4.042 dB)`**.
  - Against same-domain `raw_virtual` RGB (`n=23` in / `104` out): near-black pixels cause **`31.1%` (`in`) / `51.9%` (`out`)** of total SSE on `bd_r2` (`36.6%` / `57.2%` on `bdg_r2`).
- **Required Fix (`@sched-b2`)**: Pass `--white_background` to Oxford `train_slam.py`, pass `--white-background` to `oxford_eval_run.py`, and use matching `[1.0, 1.0, 1.0]` background in `eval_sched_b2.py` (controlled via `--white-background` flag so legacy black-bg runs remain reproducible).

### Root Cause 2 — **`BGR` vs `RGB` Channel Convention: Training Pipeline is Clean RGB; `raw_virtual/*.npz` Stores OpenCV BGR**
- **Exact Provenance Trace**:
  - Training/replay path is **consistent RGB end-to-end**: [virtual_camera_node.py:50,72](../../cross_dataset/oxford_spires/adapter/virtual_camera_node.py#L50-L72) publishes `encoding="bgr8"` → [ros_bridge.py:466](../../ros_bridge.py#L466) calls [image_identity.py:49-50](../../utils/image_identity.py#L49-L50) (`image[:, :, ::-1]`, BGR→RGB) → `oxford_replay.py` saves uint8 **RGB** (`kf[3819]` `mean = [0.273, 0.333, 0.211]`; replay pointclouds also match `G > R > B`: `pc[500] mean = [0.235, 0.290, 0.147]`) → [causal_replay.py:221](../../utils/causal_replay.py#L221) loads RGB → `train_slam.py` trains RGB → [oxford_eval_run.py:443-444](../../cross_dataset/oxford_spires/oxford_eval_run.py#L443-L444) writes RGB PNGs (`bd_r2` mid `mean = [0.289, 0.352, 0.222]`).
  - Chroma-anchor verification on `cam0:1710256867.276465037` confirms R is Red and B is Blue after reversing `raw_virtual`: on red-brick pixels (`official R - B > 0.15`, `n=49`), `official = [0.618, 0.512, 0.460]`, `raw_virtual[:, :, ::-1]` (RGB) `= [0.437, 0.485, 0.209]` (`R >> B`), whereas unreversed `raw_virtual` (BGR) `= [0.209, 0.485, 0.437]` (inverted).
  - **Where the BGR trap occurs**: [extract_raw_virtual.py:66-76](../../cross_dataset/oxford_spires/oxf_domain/extract_raw_virtual.py#L66-L76) writes `cv2.imdecode(..., cv2.IMREAD_COLOR)` directly to `raw_virtual/*.npz['virtual']` **in OpenCV BGR order** (explicitly reversed back in [oxf_domain_diagnostics.py:204-208](../../cross_dataset/oxford_spires/oxf_domain/oxf_domain_diagnostics.py#L204-L208)). Comparing RGB renders against unreversed `raw_virtual['virtual']` artificially penalizes `bd_r2` by **`-1.302 dB` on `in` (`17.244 → 15.942 dB`)** and **`-0.855 dB` on `out` (`14.610 → 13.755 dB`)** (`mid` frame: `20.401 → 18.843 dB`).
- **Required Fix (`@sched-b2`)**: Do **NOT** flip replay/training images (they are already RGB!). In the Oxford same-domain `raw_virtual` evaluator, ALWAYS convert `d['virtual'][:, :, ::-1]` (BGR→RGB) before scoring against RGB renders!

### Root Cause 3 — **Un-White-Balanced Raw Sensor Tint vs ISP-Processed Official NVS-128 JPEGs (Intrinsic Domain Ceiling)**
- **Measured Quantification (`cam0:1710256867.276465037`)**:
  - Bag raw debayered RGB (`raw_virtual` RGB) has strong native CMOS green dominance: `mean = [R=0.2706, G=0.3306, B=0.2092]`.
  - Official processed JPEG (`images_train_eval/.../train_1710256867.276465037.jpg`, resampled onto `virtual320`) is white-balanced & tone-mapped: `mean = [R=0.3598, G=0.3510, B=0.3771]`.
  - Even **GT `raw_virtual(RGB)` vs GT `official_resampled_virtual320`** caps at **`17.356 dB` PSNR**! Per-channel white-balance gains `[R×1.329, G×1.062, B×1.802]` lift GT-vs-GT to **`21.986 dB (+4.630 dB)`**, and an affine 3×3+bias CCM lifts it to **`23.538 dB (+6.182 dB)`**.
- **Required Fix (`@sched-b2`)**: Never fit test-time color transforms. Report **same-domain `raw_virtual` RGB (`d['virtual'][:, :, ::-1]`)** as the primary photometric NVS metric alongside **official NVS-128** (for continuity with Phase A `bd_r2`/`bdg_r2`), **360 s TLS geometry**, and **`gt-tum.txt` ATE+RPE**.

### Root Cause 4 — **2–3 px Fisheye Remap Half-Pixel Convention Mismatch (`projection.py` vs `ros_bridge.py`) & Official FOV Crop**
- **Exact Code Mismatch**: [projection.py:111-112](../../cross_dataset/oxford_spires/projection.py#L111-L112) adds `+ 0.5` to virtual pixel coordinates (`np.arange(VIRT_W) + 0.5`, `np.arange(VIRT_H) + 0.5`) when generating `virtual_to_fisheye_maps.npz` (used by `extract_raw_virtual.py`), whereas [ros_bridge.py:431](../../ros_bridge.py#L431) calls `cv2.fisheye.initUndistortRectifyMap(..., (320, 240))` on integer coordinates `(0..319, 0..239)` using [config/pinhole_oxford_320x240.yaml](../../config/pinhole_oxford_320x240.yaml). This produces a measured **`map_x max=2.34 px / mean=1.52 px`** and **`map_y max=3.22 px / mean=2.72 px`** offset (~`0.5–1.0` virtual pixel), which explains why `domain_summary.json:28` (`train_input_checks`) previously failed (`maxdiff = 215`, `meanabs = 5.89/255`, dropping to `3.69/255` under a `dy=-1` shift).
- **Official FOV Crop**: `virtual320` (`fx=fy=160, cx=159.5, cy=119.5`) projects strictly inside the `1000×534` official processed image at `u ∈ [228.8, 763.2]` (`53.4%` width) and `v ∈ [75.9, 475.9]` (`74.9%` height), `valid_fraction = 1.0`.
- **Recommendation**: Preserve the frozen replay NPZs (`20261119T_oxf_ram_fix/replay`) unchanged for fair comparability; note the sub-pixel `+0.5` remap offset between `virtual_to_fisheye_maps.npz` and `ros_bridge.py` in the `raw_virtual` evaluator metadata (or optionally re-extract `raw_virtual` with `cv2.fisheye.initUndistortRectifyMap` matching `pinhole_oxford_320x240.yaml` for exact `0`-pixel parity).
