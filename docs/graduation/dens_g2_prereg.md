# DENS-G2 — GPU Online Integration Pre-registration (Awaiting User Sign-Off)

- **Experiment ID**: `DENS-G2` (Phase 2 GPU Integration Round 3, mapped to [goal_tree.md](../../research/goal_tree.md) row `G16`, Innovation III / Module G)
- **Architect Landing Note**: [dens_g2_landing.md](../arch/dens_g2_landing.md)
- **Dossier**: [DENS-G2/meta.md](../../research/experiments/closed/DENS-G2/meta.md)
- **Date (UTC)**: 2026-11-26
- **Status / Authorization Gate (`protocol.md` §2a)**: **`planned` — AWAITING USER GPU & CORE-EDIT AUTHORIZATION**. Zero core SLAM files (`scene/gaussian_model.py`, `train_slam.py`, `scene/__init__.py`) have been edited and zero GPU runs have started.

---

## 1. Goal & Hypothesis

- **Goal (`G16`)**: Verify in real online causal 2DGS SLAM on the **RTX 3060 Laptop 6 GB emulated profile** (strict `6144 MiB` VRAM cap via `utils/gpu_laptop_emu.py`, 1× ROS/replay cadence) whether curvature-bounded scale initialization, static-credibility + FoV + visibility gated split/clone, oriented-normal flat-region merge, and persistent-ID occlusion-release tracking ([utils/dens_slam_adapter.py](../../utils/dens_slam_adapter.py) wrapping [utils/dens_adaptive.py](../../utils/dens_adaptive.py)) reduce equal-budget geometry error and post-occlusion ghosting while maintaining or improving DEC-014 held-out NVS within a `P95 <= 15 ms` hook budget.
- **Hypothesis**:
  1. **Equal-budget geometry efficiency (Stage 1 Oxford-Spires, isolated G arm, uniform `cred=1.0`)**: Replacing unconstrained `sqrt(distCUDA2)` initialization and unguarded clone/split/merge with `DENS-G2` curvature-bounded init (`e_tol = 0.02 m`), visibility/curvature/anisotropy-gated split/clone under a matched `max_gaussians` cap, and quaternion-oriented flat merge eliminates `> 5 cm` tangent blowups and reduces equal-`N` / equal-budget TLS surface geometry error by **`>= 10%`** (sprint **`>= 20%`**) without degrading DEC-014 `in23` held-out NVS.
  2. **Post-occlusion & dynamic anti-ghosting (Stage 2 M3DGR D01, paired with Module D `q_hat`)**: Enabling Module D `q_hat` gating (`tau_static_spawn = 0.55`, `tau_static_densify = 0.65`) + `DelayedFusionBuffer` quarantine (`confirm_hits = 2`) + persistent-ID `OcclusionReleaseTracker` reduces post-occlusion ghosting by **`>= 30%`** (sprint **`>= 50%`**) while retaining static-surface reconstruction quality.

---

## 2. Target Hardware Profile & Verified Inputs

### Emulated Target Profile (RTX 3060 Laptop 6 GB)
- Host GPU (`RTX 3060 12 GB`) constrained via `utils/gpu_laptop_emu.py`:
  - Strict **`6144 MiB`** per-process VRAM ceiling (`torch.cuda.set_per_process_memory_fraction`);
  - Hardware clock/power lock (`100 W`, `1455 MHz`) if enabled by user, or calibrated step-pacing fallback matching Laptop RTX 3060 6 GB (`OXF-FULL-B1-R4` baseline) with 1 Hz telemetry JSONL logging.

### Stage 1 — Local Oxford-Spires (`360 s @ 1.0x`, `seed=1`, matching `OXF-FULL-B1-R4`)
Verified present and readable locally before execution:
- **Replay directory**: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay` (`10,468` manifest lines; `6,725` KFs / `3,743` clouds);
- **Split manifest**: `output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json` (`in23` primary per DEC-014; `out105` & `all128` reported alongside);
- **Calibration & runtime contract**: `config/pinhole_oxford_320x240.yaml`, `--pose_chain imu_fastlivo`, `--window_size 32`, `--densification_interval 280`, `--opacity_reset_interval 4800`, `--size_prune_from_iter 4800`, `--gs_a6_arm Q_clean`, `--seed 1`, guarded by `oxford_guard.py` (`work_sec=419`, `hard_sec=480`) and `b1_leak_watchdog.py` (`0` held-out leakage tolerance);
- **TLS geometry evaluation**: Official `OXF-FULL-B1-SUPP` dual-ROI TLS surface accuracy/Chamfer/`F1@0.10m` protocol (CPU post-run, excluded from online train wall-clock budget);
- **No post-replay offline training**: Online metrics evaluated strictly at terminal `360 s` (`docs/metrics_protocol.md` §7).

### Stage 2 Deferral Notice — M3DGR Dynamic01 (`D01`, Dynamic Occlusion & Ghosting)
- Derived M3DGR Dynamic01 bags and frozen manifests (`output/s6_iso/derived_w1.bag`, `output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`) reside on the **unmounted external archive `/media/zcyf/新加卷`**, and raw `Dynamic01.bag` (`FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag`) is also **not present locally on this desktop host** (consistent with [cred_d2_prereg.md](cred_d2_prereg.md) §2.2).
- Consequently, `DENS-G2` **Stage 1** runs on local Oxford-Spires (isolated G arm with uniform `cred=1.0`, directly supplying the `G` arm for `ABL-DBG`); **Stage 2** (`D01` paired with Module D `q_hat` from `utils/cred_slam_adapter.py` for post-occlusion ghosting measurement) executes only after Stage 1 passes AND either `/media/zcyf/新加卷` is mounted or a manifest-pinned D01 replay is derived from the user's archive under an approved Stage 2 addendum.

---

## 3. Paired Experimental Arms (Identical Seed, Workcopy & Laptop 6 GB Profile)

| Stage & Arm | Flags (`[DENS-G2, experimental]`) | Credibility Input | Purpose |
| --- | --- | --- | --- |
| **Stage 1 `Arm G0` (`default_densify`)** | `--dens_g2_mode off` | N/A (`passthrough`) | Paired baseline default 2DGS densification (`extend_xyz` + `densify_and_prune` + scheduled merge) on RTX 3060 6 GB emulated profile; pins terminal Gaussian budget `N_G0` |
| **Stage 1 `Arm G1` (`dens_g2_isolated`)** | `--dens_g2_mode full --dens_g2_credibility_source uniform --dens_g2_e_tol_m 0.02 --dens_g2_max_gaussians <N_G0>` | Uniform `1.0` (`ABL-DBG` isolated G) | Tests curvature-bounded init + FoV/visibility/curvature/anisotropy-gated split/clone + quaternion-oriented flat merge at matched equal-`N` / equal-GPU budget |
| **Stage 2 `Arm G0_D01`** *(deferred)* | `--dens_g2_mode off` | N/A | Paired dynamic-scene baseline on D01 |
| **Stage 2 `Arm G2_D01` (`dens_g2_cred_full`)** *(deferred)* | `--dens_g2_mode full --dens_g2_credibility_source module_d --dens_g2_e_tol_m 0.02 --dens_g2_tau_static_densify 0.65 --dens_g2_quarantine_hits 2` | Module D `q_hat` (`utils/cred_slam_adapter.py`) | Tests full static-credibility-gated spawn/densify + `DelayedFusionBuffer` + persistent-ID `OcclusionReleaseTracker` post-occlusion ghosting reduction |

---

## 4. Primary Metrics & Pass Criteria

1. **Equal-`N` / Equal-Budget Geometry Error (Stage 1 Oxford TLS)**:
   - Official TLS surface accuracy error (median/mean point-to-surface distance & `F1@0.10m` across 140 s & 360 s ROIs) at terminal Gaussian count `N_G1 <= N_G0` and equal 6 GB GPU profile: **`>= 10%` error reduction target** (sprint **`>= 20%`**) vs `Arm G0`.
   - Auxiliary tangent-plane blowup diagnostic (`k=16 e_geom > 0.05 m`): substantial reduction consistent with `DENS-G1` offline bound (`27.53% -> < 5%`).
2. **Post-Occlusion Ghosting (Stage 2 D01)**:
   - Dynamic-cone / post-occlusion ghost surfel ratio and occluded-region artifact error: **`>= 30%` reduction target** (sprint **`>= 50%`**) vs `Arm G0_D01` (explicitly **`not_measured`** in Stage 1 until D01 Stage 2 executes).
3. **DEC-014 Held-Out NVS (Track A)**:
   - Oxford `in23` primary (`out105` & `all128` reported alongside); D01 `fixed40` in Stage 2 — PSNR / SSIM / LPIPS at terminal online checkpoint (zero post-replay offline training): improved or non-degraded (`>= Arm G0 - 0.10 dB` tolerance if geometry gain passes; primary positive target `> Arm G0`).
4. **Hook Overhead, Efficiency & Isolation**:
   - Module G adapter overhead **`P95 <= 15.0 ms`** per call (pinned 1-thread CPU pre-gate verified: `init_2k` P95 `7.75 ms`, `fov_2kx32` P95 `5.97 ms`, `densify_100k` P95 `3.54 ms`, `merge_20k` P95 `4.41 ms`);
   - Peak GPU VRAM **`<= 3.0 GB`** under `6144 MiB` laptop cap;
   - Median online `iter/s` drop **`<= 15%`** vs `Arm G0`;
   - `b1_leak_watchdog`: **`0` held-out leakage events**;
   - Pre-GPU CPU parity gate: `--dens_g2_mode off` exact passthrough (`scripts/dens_g2_test.py`).

---

## 5. Resource Budget & Stop Rules

- **Budget**:
  1. Pure-CPU adapter & parity gate (completed): `<= 5 min` (`0 GPU`, `scripts/dens_g2_test.py`).
  2. Stage 1 GPU pilot (awaiting approval): `2 × <= 480 s` online train + `2 × <= 180 s` NVS eval + `2 × <= 360 s` CPU TLS geometry eval (`<= 35 min` total wall clock).
- **Hard Stop Rules**:
  - Any `b1_leak_watchdog` test-frame leakage violation (`> 0` leaks);
  - Peak GPU VRAM `> 4.5 GB` or CUDA OOM under the `6144 MiB` laptop cap;
  - `Arm G1` median `iter/s` drops **`> 15%`** vs `Arm G0` or online hook P95 exceeds `15.0 ms` persistently;
  - `Arm G1` terminal Gaussian count exceeds matched `N_G0` cap (`budget_cap` violation);
  - Pre-GPU CPU test suite (`scripts/dens_g2_test.py`) fails any invariant.
- **Governance Rule (`protocol.md` §2a)**: **Execution stops after pre-GPU CPU preparation (`dens_g2_landing.md`, `dens_g2_prereg.md`, `DENS-G2/meta.md`, `utils/dens_slam_adapter.py`, `scripts/dens_g2_test.py`). Zero edits to core SLAM files and zero GPU launches occur until explicit user authorization.**
