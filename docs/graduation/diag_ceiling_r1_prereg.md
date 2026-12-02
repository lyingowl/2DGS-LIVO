# DIAG-CEILING-R1 Preregistration — D02 Root-Cause Decomposition & Architecture Ceiling Probe

- **Experiment ID**: `DIAG-CEILING-R1` (`G10 / G14 / G15 / G16`, [goal_tree.md](../../research/goal_tree.md))
- **Date (UTC)**: 2026-12-02
- **Code Boundary**: **Zero edits to core SLAM files** (`train_slam.py`, `scene/__init__.py`, `scene/gaussian_model.py`, `ros_bridge.py`, `replay_bridge.py` untouched; 0 new CLI flags). All scripts live under `scripts/diag_ceiling_r1/` with every function `<= 120` lines.

## 1. Purpose & Questions

1. **Track 1 (0-GPU CPU Audit on `SEED-D02-R1` + `FAST-LIVO2` Frontend Interface)**:
   - Partition `fixed40` RGB squared error into inside-person-box vs outside-box regions across all 6 `SEED-D02-R1` arms.
   - Match `frame_lifecycle.csv` (`split=="train"`) with `forgetting_per_frame.csv` by `frame_uid` across `s1..s3` to verify `pre_exit_updates` (mean/median/P10/min), `post_exit_replays`, `sched_b2_adapter` `anchor_slots=24/32` / `is_weights`, and explain why `BDG` trailed `B0` by `-1.17 dB` at window exit and `-0.281 dB` on `fixed40`.
   - Sweep timestamp shift `dt` in `trajectory_raw_odom.tum` vs `D02_GT.tum` (`utils/traj_eval.py`) to confirm timestamp synchronization at `dt = 0.0 s`, and audit `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp` to document why downstream 2DGS cannot beat standalone `FAST-LIVO2` ATE on `derived_dynamic02.bag`.
2. **Track 2 (GPU Probes on `D02`, `seed=1`, `<= 960 s` total wall clock, `100 W / 1455 MHz`, `6144 MiB` cap)**:
   - **Arm 1 (`d02_dg_ssim_s1`)**: Live 1× ROS `140 s` `D02` (`seed=1`) running `D+G` **with Module B OFF** (`--sched_b2_mode off --sched_b2_anchor_slots 0 --history_replay_enabled --sched_b2_snapshot_every 1`) and **weighted SSIM ON** (`--cred_d2_ssim_weight`), matched to `d02_b0_s1`'s terminal Gaussian cap (`max_gaussians=224706`). Tests whether removing Module B starvation/downweighting and closing the SSIM leakage restores or beats `d02_b0_s1` (`16.935 dB` full / `18.226 dB` outside-box).
   - **Arm 2 (`d02_plateau_s1`)**: Post-stream offline continuation starting from `d02_dg_ssim_s1/terminal_checkpoint/terminal_*.pth` on its admitted `split=="train"` keyframes ONLY (`0` test/fixed40 leakage), holding topology fixed (`~200k` surfels from 140s LiDAR) and optimizing up to `10,000` and `15,000` total iterations with `CRED` soft L1 + `weighted_ssim_loss` + `slam_scale_clamp 0.25 m`, scored on `fixed40` at `iter_start`, `10,000`, and `15,000`.
     - **Mandatory 0-step render parity gate**: Reconstructed `split=="train"` cameras rendered on `terminal_*.pth` BEFORE optimization must match `d02_dg_ssim_s1/eval_stage2_m3dgr/forgetting_per_frame.csv` `psnr_final` within `<= 0.05 dB` mean/median abs diff.
     - *Disclosure*: `d02_plateau_s1` is an **offline optimization continuation probe**, strictly separated from Track A online metrics.

## 2. Proposed Pivot Criterion (Pre-Registered Decision Rule)

We measure (and report honestly without claiming an absolute theoretical ceiling) whether optimizing the current `320×240` `derived_dynamic02.bag` architecture hits diminishing returns:
- If `d02_plateau_s1` marginal `outside_box_psnr` gain from `10k -> 15k` iterations is `< 0.30 dB`, AND total `fixed40` gain at `15k` over online `d02_b0_s1` (`16.935 dB` full / `18.226 dB` outside-box) is `<= 2.5 dB`, with `0.00 cm` localization gain over standalone `FAST-LIVO2`, recommend **halting downstream micro-tuning** and **pivoting to tightly-coupled pre-ESIKF Dynamic `FAST-LIVO2 + 2DGS/3DGS`** on native `640×480` raw bags (`Dynamic01/02/03.bag`).
