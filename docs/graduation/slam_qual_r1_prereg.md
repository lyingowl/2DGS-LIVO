# Pre-registration — `SLAM-QUAL-R1`: Online Visual & Quantitative Quality Fix + Dual NVS/ATE/TLS Verification

- **Goal tree mapping**: `G5` (TLS geometry), `G10` (online rendering sharpness + localization `ATE`/`RPE` closed loop), `G12` (code health), `G14`/`G15`/`G16` (Modules `B`/`D`/`G`, `seed = 1` paired validation).
- **Architect Landing Note**: [slam_qual_r1_landing.md](../arch/slam_qual_r1_landing.md)
- **Hardware & Protocol Lock**: Desktop RTX 3060 locked externally to Laptop 6 GB profile (`100.0 W` power limit, `1455.0 MHz` graphics clock lock, `6144 MiB` process VRAM cap via `utils/gpu_laptop_emu.py`), serialized single-arm execution on GPU 0, `seed = 1`, zero post-replay offline training, zero YOLO/legacy masks, normal-lighting valid scenes only (`M3DGR Dynamic02` + `Oxford Spires keble_04`).

## 1. Empirical Root Causes Addressed (From `Step 0` & `Step 0b`)
1. `eval_stage2_m3dgr.py` omitted calibrated `intrinsics={fx,fy,cx,cy}` (`-1.082 dB` shift error on `D02`).
2. Default `--screen_prune_pre_densify_radii=False` disabled `20 px` oversized-splat pruning; `--size_prune_from_iter 4800` never triggered on `D02` (`3,605` iters); `--slam_scale_clamp_max_m 0.25` hit `21.1M` axis clamps on Oxford; `--sh_upgrade_interval 1000` withheld SH degree 3 until late online training; `--lambda_normal_from_iter 7000` and `--lambda_dist 0.0` disabled 2DGS geometry regularization.
3. Unweighted full-frame SSIM leaked pedestrian motion gradients in `CRED-D2`; `10`-step `PoseRefiner` consumed `~66.6 s` on Oxford (`PR1-E4`).

## 2. Paired Arm Matrix (`4` Arms, `seed = 1`)

| Arm | Sequence (`1.0×`) | Active Flags Beyond Legacy |
| --- | --- | --- |
| `d02_qual_b0` | `M3DGR Dynamic02` (`140 s`) | `--screen_prune_pre_densify_radii --sh_upgrade_interval 400 --lambda_normal_from_iter 1000 --lambda_dist 10.0 --lambda_dist_from_iter 1000 --slam_extend_init_opacity 0.25 --slam_latest_cloud_max 4 --densification_interval 280 --opacity_reset_interval 4800 --size_prune_from_iter 1000 --position_lr_max_steps 10000 --slam_scale_clamp --slam_scale_clamp_max_m 0.50 --traj_bridge_enabled --traj_bridge_ros_pub --sched_b2_mode off --history_replay_enabled ...` |
| `d02_qual_bdg_pose` | `M3DGR Dynamic02` (`140 s`) | Above quality schedule + `B+D+G` (`--cred_d2_raw_cadence --cred_d2_ssim_weight`) + fast `PoseRefiner` (`--pose_refine_mode keyframe --pose_refine_steps 5`) |
| `oxf_qual_b0` | `Oxford keble_04` (`360 s`) | Same online quality schedule + `--white_background --size_prune_from_iter 1200 --slam_scale_clamp --slam_scale_clamp_max_m 1.0` + `b0` history replay |
| `oxf_qual_bdg_pose` | `Oxford keble_04` (`360 s`) | Same Oxford quality schedule + `B+D+G` (`--cred_d2_ssim_weight`) + fast `PoseRefiner` (`--pose_refine_steps 5`) |

## 3. Pass / Decision Criteria (Evaluated After Execution, No Mid-Run Retuning)
- **Track B (CPU & Health Gate)**: `slam_qual_r1_test.py` + `slam_pose_bridge_test.py` + `slam_pose_r1_test.py` + `stage2_m3dgr_test.py` + Phase A CPU gates all PASS; `train_slam.py::training() <= 3072`; `check_links.py` `0` new broken links.
- **Track A (NVS, Visual & Resource)**: `0` identity leaks, `0` OOM (`<= 6144 MiB`), `hard_stops == []`, `CRED-D3 P95 <= 20 ms`, clear visual sharpening confirmed by direct RGB panel inspection, held-out NVS improved over `SLAM-POSE-R1` (`D02` true-intrinsics `17.03 dB` / `Oxford` `20.39 dB raw_virtual_rgb`), `Oxford tls_360s` evaluated and non-regressive vs Phase A, localization `ATE`/`RPE` exported & audited (`TrajectoryBridge`).
