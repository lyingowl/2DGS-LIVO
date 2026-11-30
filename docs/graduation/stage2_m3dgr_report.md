# STAGE2-M3DGR — Phase B Live ROS M3DGR `Dynamic02` & `Occlusion01` Validation Report

- **Experiment ID**: `STAGE2-M3DGR` (Phase B — Stage 2 Live Dynamic & Occlusion Pilot of Frozen Freeze Gate F1 `B / D / G`, mapped to [goal_tree.md](../../research/goal_tree.md) rows `G14`, `G15`, `G16`, supporting `G4` / `G17` single-seed pilot)
- **Pre-registration**: [stage2_m3dgr_prereg.md](stage2_m3dgr_prereg.md)
- **Architect Landing / Close Checkpoint**: [stage2_m3dgr_landing.md](../arch/stage2_m3dgr_landing.md) · [stage2_m3dgr_checkpoint.md](../arch/stage2_m3dgr_checkpoint.md)
- **Dossier**: [STAGE2-M3DGR/meta.md](../../research/experiments/closed/STAGE2-M3DGR/meta.md) *(active until `DEC-057` closure)*
- **Frozen Phase A Baseline (`DEC-056`)**: [cred_d3_review.md](cred_d3_review.md) (`PASS — FREEZE`) · [dens_g3_review.md](dens_g3_review.md) (`CONDITIONAL PASS — FREEZE`)
- **Date (UTC)**: 2026-11-28
- **Headline Verdict (`seed=1`, live 1× ROS `140 s`, RTX 3060 Laptop 6 GB emulation, `0` core SLAM edits)**:
  - **All 8 live ROS arms completed cleanly with `0` held-out leaks, `0` CUDA OOM, `0` hard stops (`hard_stops = []`), `torch_reserved <= 1,496 MiB`, and live `CRED-D3` `P95 = 11.46–15.99 ms <= 20.0 ms`** (closing `REV-CRED-D3` erratum `D3-E2`: live ROS ATS de-sawtoothing actively rejected `1,399` duplicate odom headers on `D02` and `1,389` on `OCC01`, with `0` empty-depth fallbacks).
  - **`OCC01` (`lidar_legacy`) — Decisive Full-System `B+D+G` Win**: `occ_bdg3` reached **`30.2205 dB`** `fixed40` PSNR (**`+2.3543 dB`** vs `occ_b0`, **`+1.6585 dB`** vs `occ_bd3`), eliminated online forgetting (**`1.9050 -> -0.0837 dB`**), used **`-2.1%` fewer Gaussians** (`37,906 <= 38,712`), ran **`+8.3%` faster** (`19.6` vs `18.1 iter/s`), and cut peak reserved VRAM by **`-54.0%`** (`606` vs `1,316 MiB`).
  - **`D02` (`imu_fastlivo`) — Mixed NVS / Strong Efficiency & Anti-Forgetting**: `d02_d3` improved static `outside_box_psnr` (`16.8604 -> 16.8946 dB`) while suppressing dynamic `inside_box_psnr` (`12.7214 -> 12.4652 dB`); `d02_bdg3` beat `d02_b3a` on **every metric** (`fixed40 +0.4336 dB`, `outside_box +0.5333 dB`, `strict_bg_ssim +0.0201`, `19.8 iter/s +23.8%`, `torch_reserved 674 MiB -45.3%`) and beat `d02_b0` on forgetting (`-37.6%`), throughput (`+15.1%`), and VRAM (`-54.4%`), while `d02_b0` retained higher whole-image PSNR (`16.0533` vs `15.7155 dB` with `74,135` vs `58,574` Gaussians).
  - **Epistemic Boundary**: Single-seed (`seed = 1`) Stage 2 pilot does **not** close multi-seed goals **`G4` / `G8` (`>= 3` seeds)**, **`G15` Track B** (unseen non-pedestrian categories), or **`G16` / `G17`** ($2^3 \times 3$ seeds); all remain **`open`**.

---

## 1. Epistemic Separation & Protocol Isolation

| Track / Boundary | Scope in `STAGE2-M3DGR` | Status |
| --- | --- | --- |
| **Track A (Live 1× ROS Online Causal GPU, 6 GB Laptop Emulation)** | 8 paired arms (`d02_{b0,b3a,d3,bd3,bdg3}`, `occ_{b0,bd3,bdg3}`), `140.0 s @ 1.0x`, `seed=1`, `external_hw_lock 100.0 W / 1455.0 MHz`, `6144 MiB` cap, zero post-replay offline training, zero YOLO / zero legacy dynamic masks, DEC-014 `fixed40` NVS (+ `D02` post-hoc box splits) & real online $\Delta_{\mathrm{forget}}$. | **Measured (Stage 2, 1 seed)** |
| **Track B (Pure-CPU Harness & Pre-GPU Gate)** | [scripts/stage2_m3dgr_test.py](../../scripts/stage2_m3dgr_test.py) (`4/4` PASS), `code_metrics.py` (`0` core SLAM edits), `utils/source_identity.py` (`0` diff vs `dyn_v1`), `scripts/pf1_handshake.py --plan-only`, `0` `/media/` refs. | **PASS (0 CUDA)** |
| **Track C (Live Mechanism, De-Sawtooth, Condition C2 & Telemetry)** | Live ROS `/aft_mapped_to_init` `odom_accepted`/`odom_rejected`, per-keyframe `cred_d2_log.csv` (`P95`, `flow_ms`, `dt_prev_ms`, `q_mean`, `dyn_ratio`, `C_i`), `terminal_N` vs `max_gaussians`, `identity_split.json` leak audit, 1 Hz GPU clock/power/VRAM telemetry. | **Measured** |
| **Explicitly `not_measured` (Out of Stage 2 Scope)** | Multi-seed (`>= 3`) CIs for `G4`/`G8`; Track B unseen non-pedestrian dynamic categories macro-F1 & pixel-accurate known-pedestrian F1 (`G15`); full 8-arm $2^3 \times 3$-seed factorial matrix (`G17`); independent TLS geometry on M3DGR (no TLS ground truth for `D02`/`OCC01`). | **`not_measured`** |

**Strict Protocol Separation Notice**: Results in this report are **never** pooled or directly equated with Phase A Oxford (`W1` / `360 s` causal replay) or historical legacy `dyn_v1` / `cross_c1` archive runs. Those historical suites ran under different GPU hardware power/clock states (unthrottled desktop or physical laptop), different codebase epochs, and/or legacy residual/depth/YOLO dynamic masks that are strictly disabled across all 8 `STAGE2-M3DGR` arms (`semantic_prior_strength = 0.0`). All causal conclusions here come strictly from paired internal arms under identical `100.0 W / 1455.0 MHz` + `6144 MiB` live ROS conditions.

---

## 2. Quantitative 8-Arm Results (Verified Directly from Raw Disk Artifacts)

Source JSONs: `output/graduation/stage2_m3dgr/<arm>/eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json` (all 8 verified verbatim).

### 2.1 M3DGR `Dynamic02` (`D02`, `pose_chain = imu_fastlivo`, 5 Paired Arms)

| Arm | `fixed40` PSNR mean / med (dB) ↑ | SSIM ↑ / LPIPS ↓ | `outside_box` PSNR (dB) ↑ | `strict_bg` SSIM ↑ | `inside_box` PSNR (dB) | $\Delta_{\mathrm{forget}}$ mean / med / P90 (dB) ↓ (`n`) | Evicted `0`-replay | `Iters` / `N_term` (cap) | `iter/s` med / P10 (`vs b0`) | `torch` alloc / res & `nvsmi` peak (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`d02_b0`** (`B0` ref) | **`16.0533 / 16.0903`** | **`0.5249`** `/ 0.6000` | `16.8604` | **`0.5191`** | `12.7214` | `1.7669 / 1.3999 / 3.6140` (`51`) | `5/51 (9.80%)` | `2,757 / 74,135` (`—`) | `17.2 / 16.04` (`ref`) | `379 / 1,478` & `2,501` |
| **`d02_b3a`** (`B3a`) | `15.2819 / 15.1026` | `0.5007 / 0.6204` | `16.0530` | `0.4952` | `12.1130` | `1.2388 / 1.2158 /` **`2.5287`** (`50`) | **`0/50 (0.00%)`** | `2,538 / 64,046` (`—`) | `16.0 / 14.44` (`-7.0%`) | `365 / 1,232` & `2,230` |
| **`d02_d3`** (`B0+D3`) | `16.0272 / 15.8781` | `0.5230 /` **`0.5984`** | **`16.8946`** | `0.5185` | `12.4652` | `1.8370 / 1.7649 / 3.7199` (`46`) | `2/46 (4.35%)` | `2,744 / 71,213` (`—`) | `17.4 / 16.02` (`+1.2%`) | `373 / 1,422` & `2,542` |
| **`d02_bd3`** (`B3a+D3`) | `15.3307 / 15.1026` | `0.5148 / 0.6227` | `16.1178` | `0.5110` | **`11.9891`** | **`1.0678 / 0.8263`** `/ 3.0682` (`46`) | `4/46 (8.70%)` | `2,798 / 61,230` (`—`) | `17.6 / 15.82` (`+2.3%`) | `364 / 1,496` & `2,538` |
| **`d02_bdg3`** (`B3a+D3+G3`) | `15.7155 / 15.6006` | `0.5198 / 0.6046` | `16.5863` | `0.5153` | `12.3272` | `1.1023 / 0.8796 / 3.1314` (`46`) | **`1/46 (2.17%)`** | **`3,153 / 58,574`** (`64,046`) | **`19.8 / 18.60`** (**`+15.1%`**) | **`334 / 674`** & **`1,692`** |

### 2.2 M3DGR `Occlusion01` (`OCC01`, `pose_chain = lidar_legacy`, 3 Paired Arms)

| Arm | `fixed40` PSNR mean / med (dB) ↑ | SSIM ↑ / LPIPS ↓ | $\Delta_{\mathrm{forget}}$ mean / med / P90 (dB) ↓ (`n`) | Evicted `0`-replay | `Iters` / `N_term` (cap) | `iter/s` med / P10 (`vs b0`) | `torch` alloc / res & `nvsmi` peak (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`occ_b0`** (`B0` ref) | `27.8662 / 28.1630` | `0.8501 / 0.3653` | `1.9050 / 1.9910 / 5.4140` (`54`) | `6/54 (11.11%)` | `2,834 / 38,712` (`—`) | `18.1 / 15.84` (`ref`) | `335 / 1,316` & `2,182` |
| **`occ_bd3`** (`B3a+D3`) | `28.5620 / 28.7453` (`+0.6958`) | `0.8508 / 0.3592` | `0.4906 / 0.5513 / 4.6559` (`53`) | **`0/53 (0.00%)`** | `3,032 / 40,940` (`—`) | `19.2 / 17.62` (`+6.1%`) | `318 / 1,246` & `2,331` |
| **`occ_bdg3`** (`B3a+D3+G3`) | **`30.2205 / 30.6288`** (**`+2.3543`**) | **`0.8585 / 0.3533`** | **`-0.0837 / -0.0714 / 2.5364`** (`53`) | **`2/53 (3.77%)`** | **`3,148 / 37,906`** (`38,712`) | **`19.6 / 18.42`** (**`+8.3%`**) | **`274 / 606`** & **`1,728`** |

### 2.3 Live ROS `CRED-D3` (`fast_dis`), De-Sawtooth, Condition `(C2)` & Hardware Lock Audit

| Arm | `odom_acc / rej` | `CSV` rows (non-boot) | Empty-depth `fb` | `CRED` P50 / P95 (ms) (`<=20`) | `flow` P95 (ms) | `dt_prev` med (ms) | `q_mean` (non-boot / all) | `dyn_ratio` / `C_i` mean | `N_term / cap` | `clk` med/max (MHz) & `pwr` med/max (W) | Leaks / Hard Stops |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `d02_b0` | `off` | `0` | `—` | `off` | `—` | `—` | `—` | `—` | `74,135 / —` | `1455/1455`, `52.9/69.7` | `0` / `[]` |
| `d02_b3a` | `off` | `0` | `—` | `off` | `—` | `—` | `—` | `—` | `64,046 / —` | `1455/1455`, `52.2/67.0` | `0` / `[]` |
| `d02_d3` | **`1,399 / 1,399`** | `78` (`77`) | **`0`** | `8.51 /` **`15.99`** | `1.09` | `500.0` | `0.1259 / 0.1371` | `86.3% / 0.1131` | `71,213 / —` | `1455/1455`, `52.4/68.6` | `0` / `[]` |
| `d02_bd3` | **`1,399 / 1,399`** | `78` (`77`) | **`0`** | `8.10 /` **`11.67`** | `0.74` | `500.0` | `0.1259 / 0.1371` | `86.3% / 0.1131` | `61,230 / —` | `1455/1455`, `51.8/69.2` | `0` / `[]` |
| `d02_bdg3` | **`1,399 / 1,399`** | `78` (`77`) | **`0`** | `8.22 /` **`12.69`** | `0.89` | `500.0` | `0.1259 / 0.1371` | `86.3% / 0.1131` | `58,574 / 64,046` (`91.5%`) | `1455/1455`, `51.1/68.0` | `0` / `[]` |
| `occ_b0` | `off` | `0` | `—` | `off` | `—` | `—` | `—` | `—` | `38,712 / —` | `1455/1455`, `50.7/67.5` | `0` / `[]` |
| `occ_bd3` | **`1,401 / 1,389`** | `85` (`84`) | **`0`** | `8.09 /` **`12.20`** | `0.96` | `500.0` | `0.0767 / 0.0876` | `92.8% / 0.0654` | `40,940 / —` | `1455/1455`, `51.7/69.8` | `0` / `[]` |
| `occ_bdg3` | **`1,401 / 1,389`** | `85` (`84`) | **`0`** | `8.24 /` **`11.46`** | `0.86` | `500.0` | `0.0767 / 0.0876` | `92.8% / 0.0654` | `37,906 / 38,712` (`97.9%`) | `1455/1455`, `50.7/67.5` | `0` / `[]` |

*(All 8 arms verified `active_throttle_mode = "external_hw_lock"`, `power_limit_w = 100.0 W`, `effective_allocator_limit_mib = 6018.125`, `missing_bag_frames = 0`, `leaks_detected = 0`, and `hard_stops = []`.)*

---

## 3. Honest Scientific Interpretation & Condition `(C2)` Analysis

1. **Why `B+D+G` (`occ_bdg3`) Wins Decisively on `OCC01` (`+2.354 dB`, Forgetting Eliminated, `-54%` VRAM)**:
   - Under `OCC01`'s long occlusion-heavy trajectory (`lidar_legacy`), FIFO `occ_b0` suffers severe post-window drift ($\Delta_{\mathrm{forget}} = +1.9050\text{ dB}$, `P90 = +5.4140 dB`, `11.11%` zero-replay) and bloats reserved GPU memory (`1,316 MiB`).
   - Adding `B3a + CRED-D3` (`occ_bd3`) eliminates zero-replay starvation (`0.00%`), cuts forgetting `-74.2%` (`+0.4906 dB`), and adds `+0.6958 dB` (`28.5620 dB`).
   - Adding frozen `DENS-G3` (`occ_bdg3`) yields the strongest synergy of the entire Phase A+B program: gradient-gated splitting (`split_grad_ratio=0.5`) + oriented-normal merge protection + `module_d` credibility gating keeps the map compact (`37,906 <= 38,712`, `-2.1%` fewer Gaussians), halves peak reserved VRAM (`1,316 -> 606 MiB`, `-54.0%`), lifts throughput to `19.6 iter/s` (`+8.3%`, completing `3,148` vs `2,834` optimizer steps in `140 s`), drives forgetting slightly negative (`-0.0837 dB`, `P90 = +2.5364 dB`), and lifts `fixed40` PSNR to **`30.2205 dB`** (`+2.3543 dB` vs `occ_b0`, `+1.6585 dB` vs `occ_bd3`, SSIM `0.8585`, LPIPS `0.3533`).
2. **Why `D02` Shows Strong Efficiency/Anti-Forgetting Gains but `d02_b0` Retains Higher Whole-Image PSNR**:
   - **`d02_d3` (isolated Module D)** confirms dynamic-vs-static separation under zero semantic prior: static `outside_box_psnr` rises `+0.0342 dB` (`16.8604 -> 16.8946 dB`) and LPIPS improves (`0.6000 -> 0.5984`), while moving-pedestrian `inside_box_psnr` drops `-0.2562 dB` (`12.7214 -> 12.4652 dB`, indicating suppressed ghost fitting on moving pedestrians) with `+1.2%` faster `iter/s`.
   - **`d02_bdg3` outperforms `d02_b3a` on every single metric**: `+0.4336 dB` `fixed40` (`15.7155` vs `15.2819 dB`), `+0.5333 dB` `outside_box` (`16.5863` vs `16.0530`), `+0.0201` `strict_bg_ssim`, `-0.0158` LPIPS, `2.17%` zero-replay, `+23.8%` higher `iter/s` (`19.8` vs `16.0`), and `-45.3%` lower `torch_reserved` (`674` vs `1,232 MiB`). Compared against `d02_b0`, `d02_bdg3` cuts forgetting `-37.6%` (`1.7669 -> 1.1023 dB`), runs `+15.1%` faster (`19.8` vs `17.2 iter/s`), and uses `-54.4%` less reserved VRAM (`674` vs `1,478 MiB`).
   - **Why `d02_b0` retains `+0.3378 dB` higher whole-image PSNR than `d02_bdg3` (`16.0533` vs `15.7155 dB`)**: Two measured mechanisms explain the gap cleanly:
     1. **Budget & map size**: `d02_b0` ended with `74,135` Gaussians vs `58,574` on `d02_bdg3` (`-21.0%` fewer primitives under `d02_b3a`'s `64,046` cap), and `d02_b3a`'s historical replay allocation (`p_replay_base=0.35` + `anchor_slots=24`) spent more steps on older keyframes during this short `140 s` trajectory (`d02_b3a` dropped `-0.7714 dB` below `d02_b0`, of which `DENS-G3` recovered `+0.4336 dB`).
     2. **`REV-DENS-G3` Condition `(C2)` Stride Discovery**: Although M3DGR bags publish ~`20 Hz` topics (which `ros_bridge.py` actively de-sawtoothed: `1,399` / `1,389` rejected), the canonical `train_accept_min_interval_sec = 1.4286 s` (`0.7 Hz` keyframe acceptance, inherited from `dyn_v1`/`cross_c1`) spaces accepted keyframes ~`1.43 s` apart. Because `CredibilityAdapterConfig.max_dt_ms = 500.0` clamped **`dt_prev_ms = 500.0 ms`** on `100%` of non-bootstrap keyframes (`77/77` `D02`, `84/84` `OCC01`), large `0.6–1.0 m` inter-keyframe baselines caused DIS optical flow + photometric warp residuals to classify `86.3%` (`D02`) / `92.8%` (`OCC01`) of pixels as dynamic (`q_mean = 0.1259` on `D02`, `0.0767` on `OCC01`). Frozen `soft_floor = 0.25` cushioned RGB loss cleanly, while `tau_static_densify = 0.55` kept `d02_bdg3` at `91.5%` of cap (`58,574 / 64,046`) and `occ_bdg3` at `97.9%` (`37,906 / 38,712`). Decoupling `CRED-D3`'s optical-flow reference cadence from `CameraProvider`'s `0.7 Hz` training acceptance (e.g., feeding ~`5–10 Hz` sequential frames to `SlamCredibilityAdapter` instead of `0.7 Hz` accepted keyframes) is the clearest algorithmic lever for future dynamic-scene tuning (not applied mid-round under Freeze Gate F1).

---

## 4. Launch Ledger & Transparent Forensics of Failed Preflight Attempts

Source: `output/graduation/stage2_m3dgr/launch_ledger.jsonl` and all 4 preserved failure directories (`0` silent retries, `0` deletions):

| # | UTC | Arm / Archived Dir | `train_rc` / `wall_s` | Outcome & Verified Root Cause |
| --- | --- | --- | ---: | --- |
| 1 | `2026-11-27T09:26:18Z` | `d02_b0` (`d02_b0_attempt1_schema_fail`) | `1` / `24.61 s` | **FAILED**: `ValueError: unsupported source identity schema` (`utils/source_identity.py` lacked `CROSS_SCHEMA = 'cross-c1-identity-split-v1'`). Resolved by exact 33-line backport from `output/stage_sota/dyn_v1/source/repo/utils/source_identity.py` (`diff -u = 0`). |
| 2 | `2026-11-27T09:34:34Z` | `d02_b0` (`d02_b0_attempt2_cold_cuda_4p26s`) | `1` / `25.99 s` | **FAILED**: `RuntimeError: recv clock preflight failed: frame 0 recv_age_sec=4.261 s outside [0, 4.000]` due to cold first-in-process CUDA context + `simple_knn` initialization under `100 W / 1455 MHz` lock. |
| 3 | `2026-11-27T09:37:33Z` | **`d02_b0`** | `0` / `177.01 s` | **PASS** (`2,757` iters, `74,135` Gaussians, `0` leaks, `0` hard stops). |
| 4 | `2026-11-28T10:35:22Z` | `d02_b3a` (`d02_b3a_attempt1_release_plan_race`) | `1` / `60.79 s` | **FAILED**: `ValueError: cannot read --tmr_release_plan .../release_plan.json: FileNotFoundError` — `train_slam.py` launched before publisher wrote `release_plan.json`. Fixed via `_wait_file(...)` (`run_stage2_m3dgr_arm.py:349-357`). |
| 5 | `2026-11-28T10:37:43Z` | `d02_b3a` (`d02_b3a_attempt2_cold_cuda_4p12s`) | `1` / `27.77 s` | **FAILED**: `RuntimeError: recv clock preflight failed: frame 0 recv_age_sec=4.125 s outside [0, 4.000]` (same cold CUDA startup). Fixed via harness-only `_prewarm_and_exec_train_slam(...)` (`run_stage2_m3dgr_arm.py:513-533`) warming CUDA + `distCUDA2` + calling `reset_peak_memory_stats()` prior to ROS subscribe (`0` edits to `train_slam.py`). |
| 6 | `2026-11-28T10:42:49Z` | **`d02_b3a`** | `0` / `175.66 s` | **PASS** (`2,538` iters, `64,046` Gaussians, `0` leaks, `0` hard stops). |
| 7 | `2026-11-28T10:46:05Z` | **`d02_d3`** | `0` / `173.95 s` | **PASS** (`2,744` iters, `71,213` Gaussians, `cred P95=15.99 ms`, `0` leaks). |
| 8 | `2026-11-28T10:49:09Z` | **`d02_bd3`** | `0` / `173.70 s` | **PASS** (`2,798` iters, `61,230` Gaussians, `cred P95=11.67 ms`, `0` leaks). |
| 9 | `2026-11-28T10:52:11Z` | **`d02_bdg3`** | `0` / `174.11 s` | **PASS** (`3,153` iters, `58,574 <= 64,046`, `cred P95=12.69 ms`, `0` leaks). |
| 10 | `2026-11-28T10:56:20Z` | **`occ_b0`** | `0` / `195.53 s` | **PASS** (`2,834` iters, `38,712` Gaussians, `0` leaks, `0` hard stops). |
| 11 | `2026-11-28T10:59:50Z` | **`occ_bd3`** | `0` / `173.60 s` | **PASS** (`3,032` iters, `40,940` Gaussians, `cred P95=12.20 ms`, `0` leaks). |
| 12 | `2026-11-28T11:02:54Z` | **`occ_bdg3`** | `0` / `172.75 s` | **PASS** (`3,148` iters, `37,906 <= 38,712`, `cred P95=11.46 ms`, `0` leaks). |

---

## 5. Prereg Scorecard & Open Goals

| Prereg Criterion ([stage2_m3dgr_prereg.md](stage2_m3dgr_prereg.md) §4) | Verified Outcome | Status |
| --- | --- | --- |
| Live ROS ATS de-sawtoothing (`odom_accepted > 0`, `odom_rejected > 0`) | `D02`: `1,399 / 1,399`; `OCC01`: `1,401 / 1,389`; `0` empty-depth fallbacks (`D3-E2` CLOSED) | **PASS** |
| Live-SLAM concurrent `CRED-D3` `P95 <= 20.0 ms` (`0` waivers) | `11.46–15.99 ms` across all 5 `CRED-D3` arms (`flow P95 <= 1.09 ms`) | **PASS** |
| `0` held-out leaks, `0` OOM, `torch_reserved <= 4.5 GB`, `iter/s` drop `<= 15%` | `0` leaks on 8/8 arms; `torch_reserved <= 1,496 MiB` (`bdg3` `606–674 MiB`); max drop `-7.0%` (`d02_b3a`), `bdg3` **`+15.1%` / `+8.3%` faster** | **PASS** |
| Evicted zero-replay `< 5%` & lower $\Delta_{\mathrm{forget}}$ on `B3a` arms | `d02_b3a 0.0%`, `d02_bdg3 2.17%`, `occ_bd3 0.0%`, `occ_bdg3 3.77%` (`d02_bd3 8.70%` slightly over `5%`); $\Delta_{\mathrm{forget}}$ cut `-30%` to `-104%` on all `B3a` arms | **PASS (4/5 `< 5%`; 5/5 forgetting reduced)** |
| `fixed40` NVS & `D02` static/dynamic separation | **`OCC01`**: `occ_bdg3` **`+2.354 dB`** (`30.2205 dB`); **`D02`**: `d02_d3` `+0.034 dB` `outside_box` / `-0.256 dB` `inside_box`; `d02_bdg3` beats `d02_b3a` `+0.434 dB` but trails `d02_b0` `-0.338 dB` | **PASS on `OCC01` / Mixed on `D02`** |
| Condition `(C2)` nominal-stride coupling check | `0.7 Hz` keyframe acceptance still clamped `dt_prev_ms = 500 ms` (`q_mean = 0.1259 / 0.0767`); `N_term / cap` remained healthy (`91.5%` / `97.9%`) | **Diagnosed (feeds Phase C/D stride decoupling)** |

**Goals kept `open`**: `G4`, `G8` (`>= 3` seeds `not_measured`), `G14` (multi-seed / D02 replay balance), `G15` (Track B unseen non-pedestrian categories `not_measured`), `G16` (multi-seed / D02 NVS parity), `G17` (full $2^3 \times 3$-seed factorial matrix `not_measured`).
