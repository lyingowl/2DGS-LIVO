# SLAM-POSE-R1 — Pre-registration: Differentiable SE(3) Pose Refinement, Localization Bridge & Oxford/M3DGR Pipeline Fix

- **Experiment ID**: `SLAM-POSE-R1` (mapped to [goal_tree.md](../../research/goal_tree.md) rows `G10` [localization ATE/RPE], `G12` [code health], `G13` [cross-dataset], `G14`, `G15`, `G16`)
- **Architect Landing Note**: [slam_pose_fix_landing.md](../arch/slam_pose_fix_landing.md)
- **Closed Dossier**: [SLAM-POSE-R1/meta.md](../../research/experiments/closed/SLAM-POSE-R1/meta.md)
- **Closed Predecessors**: `DEC-056` (Phase A Freeze Gate F1: `CRED-D3` `PASS — FREEZE`, `DENS-G3` `CONDITIONAL PASS`) · `DEC-057` (Phase B `STAGE2-M3DGR` `REV-STAGE2-M3DGR: PASS` w/ errata `S2-E1..S2-E4`)
- **Date (UTC)**: 2026-11-29
- **Status**: **`active`** (Wave 1 pure-CPU implementation & verification underway; GPU 0 strictly held until `@verifier` posts `[gate PASS]`).

---

## 1. Research Questions & Hypotheses

1. **Q1 — Real Localization Feedback Loop (`G10`, `D02` + `Oxford keble_04`)**: Does online differentiable 2DGS SE(3) pose refinement (`utils/pose_refiner.py`, `--pose_refine_mode keyframe`) exported through `utils/traj_bridge.py` (`trajectory_raw_odom.tum` vs `trajectory_refined.tum`) and scored with rigid Umeyama SE(3) (`utils/traj_eval.py`) improve or maintain trajectory localization accuracy (`ATE RMSE/mean/max`, `RPE trans/rot`) relative to raw FAST-LIVO2 odometry (`D02_FE_first.tum` baseline `APE RMSE = 0.1299 m` vs `D02_GT.tum`; Oxford `gt-tum.txt`) while improving held-out NVS sharpness?
2. **Q2 — Training Health & Module D Raw-Cadence Fix (`G14`/`G15`/`G16`, Closing `S2-E3`)**: On live 1× ROS M3DGR `Dynamic02` (`140 s`), does combining surfel scale clamping (`--slam_scale_clamp`, `max_m = 0.25`), bounded latest-cloud drain (`--slam_latest_cloud_max 4`), tuned densification/regularization cadence (`--densification_interval 150 --opacity_reset_interval 1200 --size_prune_from_iter 800 --position_lr_max_steps 4500 --lambda_dist_from_iter 1000 --lambda_dist 10.0 --lambda_normal_from_iter 1500 --lambda_normal 0.05`), and true ~20 Hz pre-decimation Module D flow (`--cred_d2_raw_cadence`) eliminate `dt_prev_ms = 500 ms` clamping, recover static `q_mean`, improve `fixed40` outside-box/strict-background NVS, and keep `CRED-D3 P95 <= 20.0 ms`?
3. **Q3 — Oxford Spires Static Pipeline Fix (`G7`/`G5`/`G10`, `Oxford keble_04`)**: Applying the verified Oxford white-background overcast-sky fix (`--white_background` in training + `--white-background` in `oxford_eval_run.py` + white-bg in `eval_sched_b2.py`) and BGR→RGB same-domain `raw_virtual` scoring (per [slam_pose_fix_landing.md §6](../arch/slam_pose_fix_landing.md)), how do `oxf_fix_b0` and `oxf_fix_bdg_pose` perform jointly on same-domain `raw_virtual` RGB, official NVS-128, `360 s` TLS surface geometry, and `gt-tum.txt` ATE+RPE under identical `360 s @ 1.0x` Laptop-emulated budgets?

---

## 2. Allowed Scenes, Exclusions & Hardware Contract

### Allowed Scenes (Strictly Normal-Lighting Dynamic + Static)
1. **Dynamic — M3DGR `Dynamic02` (`D02`, `pose_chain = imu_fastlivo`)**:
   - Bag: `output/stage_sota/dyn_v1/replay/run/derived_dynamic02.bag` (`144.52 s`, `2,890` RGB, `2,891` odom, `5,781` clouds).
   - Manifests & Eval Boxes (strictly post-hoc eval-only): `output/stage_sota/dyn_v1/input/{derived_bag_manifest.json,identity_split.json,fixed40_eval_manifest.json}` (`320×240` `config/pinhole_m3dgr.yaml`) and `output/stage_sota/dyn_v1/final_eval/eval_boxes/fixed40_eval_boxes.json`.
   - Localization GT: `output/stage_sota/dyn_v1/ate/D02_GT.tum` (`44,295` poses, `t ∈ [1732437479.527, 1732437629.697]`, `150.17 s`). Frontend reference `output/stage_sota/dyn_v1/ate/D02_FE_first.tum` (`2,677` poses, `evo` `APE RMSE = 0.129905 m`).
2. **Static — Oxford Spires `keble_04` (`Oxford`, `pose_chain = imu_fastlivo`)**:
   - Replay & Split: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay` (`6,725` train KFs, `3,743` train clouds), `output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json`, `config/pinhole_oxford_320x240.yaml` (`320×240`, `fx=fy=160, cx=159.5, cy=119.5`).
   - Photometric References: (a) Same-domain `output/cross_dataset/oxford_spires/diagnostics/oxf_domain/raw_virtual/*.npz` (`127/128` frames, **MUST flip `d['virtual'][:, :, ::-1]` BGR→RGB**); (b) Official NVS-128 `manifest_official_cam0_128.json` (`in23` + `out105`).
   - Geometry & Localization GT: `360 s` TLS reference (`geometry_b1_360s/reference_trajectory_360s.npy`) and `output/cross_dataset/oxford_spires/assets/downloads/gt-tum.txt` (`17,439` poses, `t ∈ [1710256665.029, 1710257345.836]`, `680.81 s`).

### Explicitly Invalidated / Excluded Scenes
- **`M3DGR Occlusion01` (`occ_*`)**: **INVALIDATED** as a quantitative NVS benchmark because ground-truth frames are verified near-uniform cyan screen (`rep_00` `mean_RGB = [52.8, 147.0, 173.9]`, `std = [26.1, 12.9, 10.8]`; [slam_pose_fix_landing.md §5](../arch/slam_pose_fix_landing.md)).
- **`M3DGR Varying-illu01`**: **EXCLUDED** due to severe global lighting/exposure changes confounding normal-lighting dynamic & photometric pose-refinement attribution.

### Frozen Platform & Emulation Contract
- Desktop RTX 3060 locked to Laptop RTX 3060 6 GB profile (`100.0 W` power cap, `1455 MHz` graphics cap, `torch.cuda.set_per_process_memory_fraction(0.5)` = `6144 MiB` hard cap via `utils/gpu_laptop_emu.py`), serialized single-arm execution on GPU 0, private ephemeral loopback `roscore`, `seed = 1`, **zero post-replay offline training**, **zero YOLO / zero legacy dynamic masks**, **zero external `/media/` dependencies**.

---

## 3. Exact Paired Arm Matrix (`6` Arms Total)

### Shared Fixed Training Health & Localization Bundle (`FIX_BASE`)
```text
--slam_scale_clamp --slam_scale_clamp_max_m 0.25 --slam_latest_cloud_max 4
--densification_interval 150 --opacity_reset_interval 1200 --size_prune_from_iter 800
--position_lr_max_steps 4500 --lambda_dist_from_iter 1000 --lambda_dist 10.0
--lambda_normal_from_iter 1500 --lambda_normal 0.05
--traj_bridge_enabled --traj_bridge_ros_pub
```
- **Frozen `B0` bundle**: `--sched_b2_mode off --history_replay_enabled --history_replay_capacity 32 --history_replay_probability 0.3 --sched_b2_snapshot_every 1`
- **Frozen `BDG` bundle (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`)**: `B3a` (`three_tier`, `use_is_weights`, `u_floor=6`, `p_replay_base=0.35`, `anchor_slots=24`, `history_replay_capacity=32`) + `CRED-D3` (`fast_dis`, `odom_desawtooth`, `loss_weight`, `soft_floor=0.25`, `feed_sched_b`, `--cred_d2_raw_cadence`, `cred_d2_log.csv`) + `DENS-G3` (`full`, `module_d`, `e_tol_m=0.035`, `r_max_m=0.50`, `split_grad_ratio=0.5`, `tau_static_densify=0.55`, `quarantine_hits=2`, equal-`N` cap pinned to paired baseline)
- **Pose refinement bundle (`POSE`)**: `--pose_refine_mode keyframe --pose_refine_steps 10 --pose_refine_lr_rot 1e-3 --pose_refine_lr_trans 3e-3 --pose_refine_prior_weight 0.05 --pose_refine_depth_weight 0.1 --pose_refine_max_trans_m 0.15 --pose_refine_max_rot_deg 5.0 --pose_refine_from_iter 200`

### 3.1 M3DGR `Dynamic02` (`4` Arms, `140 s @ 1.0x`, `seed = 1`)

| # | Arm ID | Configuration | Primary Role |
| --- | --- | --- | --- |
| 1 | **`d02_fix_b0`** | `FIX_BASE` + `B0` (`POSE` off, `BDG` off) | Clean fixed-schedule FIFO baseline (pins equal-`N` cap & raw-odom ATE/RPE baseline) |
| 2 | **`d02_fix_pose_b0`** | `FIX_BASE` + `B0` + `POSE` | Isolate SE(3) pose refinement on top of `d02_fix_b0` |
| 3 | **`d02_fix_bdg`** | `FIX_BASE` + `BDG` (`--cred_d2_raw_cadence`, `POSE` off) | Isolate raw-cadence `B+D+G` under fixed schedule |
| 4 | **`d02_fix_bdg_pose`** | `FIX_BASE` + `BDG` (`--cred_d2_raw_cadence`) + `POSE` | Full credibility-weighted pose refinement + `B+D+G` synergy |

### 3.2 Static Oxford Spires `keble_04` (`2` Arms, `360 s @ 1.0x`, `seed = 1`)

| # | Arm ID | Configuration | Primary Role |
| --- | --- | --- | --- |
| 5 | **`oxf_fix_b0`** | `FIX_BASE` + `B0` + `--white_background` (train & eval) | Static Oxford baseline with verified white-sky fix + `TrajectoryBridge` + `raw_virtual` RGB + NVS-128 + 360 s TLS |
| 6 | **`oxf_fix_bdg_pose`** | `FIX_BASE` + `BDG` (`--cred_d2_raw_cadence`) + `POSE` + `--white_background` | Full `B+D+G+Pose` static Oxford arm under identical budget & white-sky fix |

---

## 4. Primary Metrics, Visual Gate & Hard Stop Rules

1. **Image NVS Quality**:
   - `D02`: `fixed40` (`n=40`) full PSNR / SSIM / LPIPS + box-stratified `outside_box_psnr`, `strict_bg_ssim`, `inside_box_psnr` (`fixed40_eval_boxes.json`).
   - `Oxford`: (a) Same-domain `raw_virtual` RGB (`d['virtual'][:, :, ::-1]`, `in`/`out`/`all`); (b) Official processed NVS-128 (`in23`/`out105`/`all128`, `--white-background`); (c) `360 s` TLS geometry (`accuracy`, `completeness`, `chamfer`, `F1@0.10m`).
2. **Localization Accuracy (`TrajectoryBridge` + `utils/traj_eval.py`)**:
   - Rigid SE(3) Umeyama `ATE trans` (`rmse, mean, median, max` in meters), `ATE rot` (`rmse, mean, max` in deg), `RPE trans` (`m` over `1.0 s`), `RPE rot` (`deg` over `1.0 s`), `matches`, `coverage_frac`, and `pose_refine_summary.json` (`accepted_rate`, median `delta_trans_m`/`delta_rot_deg`, `elapsed_ms`) for both `trajectory_raw_odom.tum` and `trajectory_refined.tum` against `D02_GT.tum` and Oxford `gt-tum.txt`.
3. **Online Forgetting, Credibility Cadence & Efficiency**:
   - $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$, evicted zero-replay rate;
   - `cred_d2_log.csv`: live `P95 <= 20.0 ms`, verified raw-cadence `dt_prev_ms` (`~50 ms`, no longer 100% clamped at `500 ms`), `q_mean`;
   - Throughput (`iter/s` median/P10), `torch_reserved <= 4.5 GB`, `nvidia-smi peak <= 6144 MiB`, `0` test leaks, `0` OOM.
4. **Mandatory Visual Panel Check**:
   - Every arm MUST emit representative GT / Render / Error visual panels that are inspected before any quantitative result is accepted; any blank/cyan/collapsed render triggers immediate invalidation.

### Hard Stop Rules
- Failure of Wave 1 pure-CPU gates (`scripts/slam_pose_bridge_test.py`, `scripts/slam_pose_r1_test.py`, `scripts/cred_d2_test.py`, `scripts/dens_g2_test.py`, `scripts/tests/test_sched_b1.py`, `code_metrics.py` `training() <= 3072`) or missing `@verifier [gate PASS]` before touching GPU 0;
- Any test-frame leakage (`> 0` held-out frames in training/replay/credibility);
- Any CUDA OOM or `torch_reserved > 4.5 GB`;
- Live-SLAM `CRED-D3 P95 > 20.0 ms` on any `BDG` arm (zero silent waivers);
- Severe pose-refinement divergence (`ATE RMSE` degrades `> +50%` vs `trajectory_raw_odom.tum` or acceptance rate collapses with NaN poses).

---

## 5. Phase D Raw-Sensor Candidate Inventory (`/home/zcyf/dataset_search`)

Verified on local disk (`2026-11-29 UTC`, read-only `ls -lh`). All items below are **raw-sensor bags/archives** requiring a dedicated FAST-LIVO2 frontend replay stage before 2DGS ingestion; none are converted or evaluated in `SLAM-POSE-R1` (`not_measured`):

| Dataset | File / Directory (`/home/zcyf/dataset_search/...`) | Verified Size / Status | Phase D Role |
| --- | --- | --- | --- |
| **M2DGR** | `M2DGR/sequences/door_01.bag` | `5.7 GiB` (complete) | Indoor–outdoor doorway transition candidate |
| **M2DGR** | `M2DGR/sequences/street_01.bag` | `5.9 GiB` (complete) | Outdoor urban street candidate |
| **M2DGR** | `M2DGR/sequences/walk_01.bag.partial` | `6.9 GiB` (**partial download — incomplete**) | Blocked until download completed & verified via `verify_all_bags.py` |
| **M2DGR** | `M2DGR/ground_truth/{door_01.txt, street_01.txt, walk_01.txt}` | `114 KiB`, `10 MiB`, `3.0 MiB` | TUM/trajectory localization GT |
| **M2DGR** | `M2DGR/calib/calibration_results.txt` | `6.1 KiB` | Sensor extrinsics & intrinsics calibration |
| **UrbanNav** | `UrbanNav/sequences/UrbanNav-HK-Medium-Urban-1.bag` | `30 GiB` (complete) | High-dynamic urban Hong Kong street candidate |
| **UrbanNav** | `UrbanNav/sequences/{UrbanNav-HK-Deep-Urban-1, UrbanNav-HK-Harsh-Urban-1}/` | Directories present | Additional deep/harsh urban canyon candidates |
| **UrbanNav** | `UrbanNav/ground_truth/{UrbanNav-HK-Medium-Urban-1_GT_raw.txt, UrbanNav-HK-Deep-Urban-1_GT_raw.txt, UrbanNav-HK-Harsh-Urban-1_GT_part_raw.txt}` | `138 KiB`, `268 KiB`, `403 KiB` | Raw GNSS/INS ground truth (requires TUM conversion + frame alignment) |

---

## 6. Truthful Epistemic Boundaries (`A / B / C`)

- **Category A (Verified Facts)**: Post-`DEC-057` `code_metrics` baseline, `Occlusion01` cyan-screen pixel statistics, Oxford Spires white-background SSE share / BGR-in-`raw_virtual` / raw-sensor green tint / `+0.5` remap offset, and `/home/zcyf/dataset_search` file inventory.
- **Category B (Hypotheses)**: Whether `--pose_refine_mode keyframe`, `--cred_d2_raw_cadence`, `--slam_scale_clamp`, and Oxford `--white_background` improve `D02` and `Oxford` NVS & ATE/RPE under fixed causal 1× budgets.
- **Category C (`not_measured`)**: All `SLAM-POSE-R1` GPU arm metrics (0 GPU runs executed yet), multi-seed (`>= 3` seeds) CIs for `G4`/`G8`/`G14`–`G17`, Track B unseen-category self-collected sequences, and Phase D `M2DGR`/`UrbanNav` frontend replays. Single-seed `seed = 1` results cannot by themselves close multi-seed goals.
