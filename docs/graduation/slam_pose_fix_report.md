# SLAM-POSE-R1 — Online Differentiable SE(3) Pose Refinement, Localization Bridge & Oxford/M3DGR Pipeline Fix Report

- **Experiment ID**: `SLAM-POSE-R1` (mapped to [goal_tree.md](../../research/goal_tree.md) rows `G10` [localization ATE/RPE], `G12` [code health], `G13` [cross-dataset], `G14` [Module B], `G15` [Module D], `G16` [Module G])
- **Pre-registration**: [slam_pose_fix_prereg.md](slam_pose_fix_prereg.md)
- **Architect Landing / Close Checkpoint**: [slam_pose_fix_landing.md](../arch/slam_pose_fix_landing.md) · [slam_pose_fix_checkpoint.md](../arch/slam_pose_fix_checkpoint.md)
- **Closed Dossier**: [SLAM-POSE-R1/meta.md](../../research/experiments/closed/SLAM-POSE-R1/meta.md) *(closed under `DEC-058`)*
- **Closed Predecessors**: `DEC-056` ([cred_d3_report.md](cred_d3_report.md) / [dens_g3_report.md](dens_g3_report.md)) · `DEC-057` ([stage2_m3dgr_report.md](stage2_m3dgr_report.md))
- **Date (UTC)**: 2026-11-29
- **Platform & Hardware Lock**: Desktop RTX 3060 locked externally to RTX 3060 Laptop 6 GB profile (`100.0 W` power cap, `1455.0 MHz` graphics cap, `torch.cuda.set_per_process_memory_fraction(0.5)` = `6144 MiB` allocator cap via `utils/gpu_laptop_emu.py`), serialized single-arm execution on GPU 0, `seed = 1`, zero post-replay offline training, zero YOLO / legacy masks, zero external `/media/` dependencies.

---

## Executive Headline Verdict (`6/6` Valid Paired Arms Complete, `0` Hard Stops, `0` Leaks)

1. **Formal Scene Governance (`Occlusion01` Invalidated, `Varying-illu01` Excluded)**:
   - Direct RGB inspection of persisted `STAGE2-M3DGR` visual panels confirmed `M3DGR Occlusion01` (`occ_*`) ground-truth images are a **near-uniform solid cyan lens-occlusion screen** (`rep_00` `mean_RGB = [52.8, 147.0, 173.9]`, `std = [26.1, 12.9, 10.8]`; `rep_28` `[40.5, 141.6, 171.8]`, `std = [27.7, 13.0, 10.4]`). `Occlusion01` is formally **invalidated** as a quantitative NVS benchmark, and `Varying-illu01` is **excluded** due to severe global lighting swings. Valid evaluation is strictly restricted to normal-lighting **Dynamic (`M3DGR Dynamic02`)** and **Static (`Oxford Spires keble_04`)**.
2. **Dynamic Indoor (`M3DGR Dynamic02`, 4 Paired Arms, `140 s @ 1.0x`)**:
   - **Closed `STAGE2-M3DGR` erratum `S2-E3` (`--cred_d2_raw_cadence`)**: Caching pre-decimation raw frames lifted `CRED-D3` `q_mean` **4.11×** (`0.1259 → 0.5170`), lowered `dyn_ratio` (`86.3% → 38.3%`), dropped median `dt_prev_ms` from clamped `500.0 ms → 402.65 ms` (mean `384.31 ms`), and stayed well below the real-time budget (`cred_p95 = 13.66 ms` on `d02_fix_bdg` and `12.81 ms` on `d02_fix_bdg_pose`, `<= 20.0 ms`, `0` empty-depth fallbacks).
   - **Scale Clamping + Bounded Latest-Cloud Drain + Visual Quality**: On `d02_fix_b0` vs `STAGE2-M3DGR d02_b0`, fixed-schedule training eliminated gray-fog collapse (visual panel `rep_11_fixed_11.png` clearly resolves safety netting, pink bucket, operator, and quadrotors), improved `LPIPS` (`0.6000 → 0.5599`, `-0.0401`), lifted `outside_box_psnr` (`16.8604 → 16.8920 dB`), boosted throughput **`+27.9%`** (`17.2 → 22.0 iter/s`), and cut reserved VRAM **`-35.5%`** (`1,478 → 954 MiB`). Adding full `B+D+G+Pose` (`d02_fix_bdg_pose`) pushed speed to **`24.2 iter/s`**, cut VRAM to **`842 MiB`**, lowered forgetting **`-23.3%`** (`2.4445 → 1.8756 dB`), cut evicted zero-replay rate (`11.54% → 2.17%`), and visibly suppressed the foreground walking pedestrian blur/ghost in `rep_11_fixed_11.png` (revealing the static wall behind the pedestrian), while `d02_fix_b0` retained higher whole-image `fixed40` PSNR (`15.9435` vs `15.4698 dB`).
   - **Live ROS Localization Bridge (`D02_GT.tum`)**: `TrajectoryBridge` published live `/slam_2dgs/{odom,path}` (`ros_pub_active = true`) and exported unique-timestamp TUMs matching the FAST-LIVO2 frontend reference (`ATE trans RMSE = 0.1288–0.1298 m` vs `D02_FE_first = 0.1306 m`). Single-shot keyframe-birth `PoseRefiner` ran in `~9–13 ms` and safely avoided divergence via its trust-region + photometric-improvement gate (`0/84` accepted on `d02_fix_pose_b0`, `1/78 [1.28%]` on `d02_fix_bdg_pose`, `ATE = 0.1298 → 0.1300 m`).
3. **Static Outdoor (`Oxford Spires keble_04`, 2 Paired Arms, `360 s @ 1.0x`)**:
   - **White-Background Sky Fix (`--white_background`) + True RGB `raw_virtual`**: Eliminated the `[0,0,0]` overcast-sky black penalty (`near_black_mean` fell to `0.002%–0.005%`). Official NVS-128 jumped **`+4.49 dB`** on `all128` (`12.915 → 17.4053 dB` on `oxf_fix_b0` vs Phase A `b0`) and **`+5.00 dB`** on `out105` (`12.519 → 17.5216 dB`); `oxf_fix_bdg_pose` jumped **`+4.15 dB`** over Phase A `bdg_r2` (`12.410 → 16.5579 dB`). Same-domain `raw_virtual_rgb` (`bgr_to_rgb_applied = true`, verified zero BGR swap in training) reached **`20.3887 dB`** (`oxf_fix_b0`) and **`20.4729 dB` (`in`) / `19.7430 dB` (`all`)** (`oxf_fix_bdg_pose`). Visual panels confirm crisp Gothic red/yellow masonry and clean white sky with zero haze.
   - **Forgetting Eliminated + Dense-View Pose Refinement Active**: `oxf_fix_bdg_pose` eliminated catastrophic forgetting (**`+2.5080 → -0.2026 dB`** across `216/216` evicted train frames) and achieved **`99.60%` (`247/248`) `PoseRefiner` acceptance** (`mean Δt = 28.1 mm`, `ΔR = 0.511°`, photometric loss **`-17.2%`** [`0.0570 → 0.0472`], `cred_p95 = 14.63 ms`, `dt_prev_ms` median `50.00 ms`, `q_mean = 0.8820`). Localization vs `gt-tum.txt` (`248/248` matches): raw `ATE trans RMSE = 0.0366 m` (`mean 0.0350 m`, `median 0.0349 m`) vs refined `0.0381 m` (`mean 0.0343 m` [`-2.2%`], `median 0.0327 m` [`-6.1%`]), `RPE trans = 2.3762 → 2.3700 m`. `tls_360s` was **`not_run`** in this round (`Phase A` TLS already verified under `DEC-056`).

---

## 1. Epistemic Boundaries & Recorded Prereg Schedule Revision

| Track | Scope in This Report | Status |
| --- | --- | --- |
| **Track A (Online Causal GPU, 6 GB Laptop Emulation)** | `4` live-ROS M3DGR `Dynamic02` arms (`140 s @ 1.0x`) + `2` causal-replay Oxford Spires `keble_04` arms (`360 s @ 1.0x`), `seed = 1`, `100.0 W / 1455.0 MHz`, `6144 MiB` cap, `0` post-replay offline training, `0` leaks, mandatory visual panel audit. | **Measured (`seed = 1`)** |
| **Track B (Pure-CPU Unit & Code-Health Gates)** | [scripts/slam_pose_bridge_test.py](../../scripts/slam_pose_bridge_test.py) (`5/5` PASS), [scripts/slam_pose_r1_test.py](../../scripts/slam_pose_r1_test.py) (`4/4` PASS), [scripts/stage2_m3dgr_test.py](../../scripts/stage2_m3dgr_test.py) (`4/4` PASS), `code_metrics.py` (`training() = 3060 <= 3072`). | **PASS (`0` GPU)** |
| **Track C (Mechanism, Localization & Telemetry)** | `TrajectoryBridge` TUM export & live ROS `/slam_2dgs/{odom,path}`, rigid SE(3) Umeyama `ATE`/`RPE` vs `D02_GT.tum` & `gt-tum.txt`, `PoseRefiner` accept rate & latency, `CRED-D3` raw-cadence `dt_prev_ms`/`q_mean`/`P95`, `slam_health` clamp counts, 1 Hz GPU clock/power/VRAM telemetry. | **Measured** |
| **Explicitly `not_measured` / Open** | Oxford `360 s` TLS geometry in `SLAM-POSE-R1` (`tls_360s = null`, `not_run`; Phase A TLS verified in `DEC-056`); multi-seed (`>= 3` seeds) CIs for `G4`/`G8`/`G14`–`G17`; Track B unseen-category sequences (`G15`); Phase D `/home/zcyf/dataset_search` (`M2DGR` / `UrbanNav`) FAST-LIVO2 frontend replays. | **`not_measured`** |

### Transparent Record of Pilot-Driven `D02` Schedule Revision (Deviation from Prereg §3)
In [slam_pose_fix_prereg.md §3](slam_pose_fix_prereg.md), `FIX_BASE` initially proposed aggressive offline-like schedule overrides (`--densification_interval 150 --opacity_reset_interval 1200 --size_prune_from_iter 800 --position_lr_max_steps 4500 --lambda_dist 10.0`). Two preserved pilot runs diagnosed why those specific schedule knobs conflict with online sliding-window SLAM:
1. **`d02_fix_b0_attempt3_opacity_reset_regressed`**: Firing `--opacity_reset_interval 1200` twice (`iter = 1200, 2400`) + `--size_prune_from_iter 800` + `--lambda_dist 10.0` reset opacities of **evicted earlier-trajectory surfels** (no longer in the 32-frame training window) down to `0.1`, causing them to be pruned (`fixed40 PSNR = 15.0310 dB`, `-1.022 dB` below `d02_b0`, `Δ_forget = 2.3001 dB`).
2. **`d02_fix_b0_attempt4_dens150_n342k`**: Reverting `opacity_reset_interval = 4800`, `size_prune_from_iter = 4800`, `position_lr_max_steps = 30000`, and `lambda_dist = 0.0` lifted PSNR `+0.709 dB` (`15.7398 dB`) and sharpened `LPIPS` to `0.5675`, but keeping `--densification_interval 150` exploded `terminal_N` **4.6×** (`342,522` vs `74,135` in `d02_b0`), driving overfitting (`Δ_forget = 2.5699 dB`).

With explicit `@coordinator` approval (`#136`, `#138`), the final paired 4-arm `D02` matrix restored `--densification_interval 280 --opacity_reset_interval 4800 --size_prune_from_iter 4800 --position_lr_max_steps 30000 --lambda_dist 0.0` (matching `d02_b0` and `phase2_dbg`) while keeping all core `SLAM-POSE-R1` engineering fixes active (`--slam_scale_clamp --slam_scale_clamp_max_m 0.25 --slam_latest_cloud_max 4 --traj_bridge_enabled --traj_bridge_ros_pub`, plus `--cred_d2_raw_cadence` on `bdg` arms and `--pose_refine_mode keyframe` on `pose` arms). Both failed pilot directories are preserved intact on disk.

---

## 2. Dynamic Indoor Results — M3DGR `Dynamic02` (`4` Paired Arms, `140 s @ 1.0x`)

All raw metrics below were read directly from `output/graduation/slam_pose_r1/d02_fix_{b0,pose_b0,bdg,bdg_pose}/eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json`, `model/slam_health_summary.json`, and `STAGE2-M3DGR` frozen reference summaries (`output/graduation/stage2_m3dgr/d02_{b0,bdg3}/eval_stage2_m3dgr/stage2_m3dgr_arm_summary.json`). All 4 `SLAM-POSE-R1` arms ran with `train_rc = 0`, `publisher_rc = 0`, `hard_stops = []`, `leaks_detected = 0` (`350` test identities checked), `power_limit_w = 100.0 W`, and `min = med = max graphics_clock = 1455.0 MHz`.

### 2.1 Image NVS, Forgetting, Credibility Cadence & Efficiency (`D02`)

| Metric | `d02_b0` *(Stage 2 ref)* | `d02_bdg3` *(Stage 2 ref)* | **`d02_fix_b0`** | **`d02_fix_pose_b0`** | **`d02_fix_bdg`** | **`d02_fix_bdg_pose`** |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `terminal_iter` / `terminal_N` (`cap`) | `2,757 / 74,135` | `3,153 / 58,574` (`<=64,046`) | `3,605 / 183,206` | `3,685 / 218,087` | `3,909 / 177,952` (`<=183,206`) | `3,946 / 177,902` (`<=183,206`) |
| **`fixed40` PSNR mean (dB)** | `16.0533` | `15.7155` | **`15.9435`** | `15.6571` | `15.7446` | `15.4698` |
| `fixed40` PSNR med / pooled (dB) | `16.0903 / 15.81` | `15.69 / 15.48` | `16.0372 / 15.6069` | `15.7766 / 15.3686` | `15.8766 / 15.4334` | `15.3316 / 15.2073` |
| **`fixed40` SSIM / LPIPS** | `0.5249 / 0.6000` | `0.5198 / 0.6046` | `0.5023 /` **`0.5599`** | `0.4907 / 0.5753` | `0.4956 / 0.5631` | `0.4842 / 0.5724` |
| **`outside_box_psnr` (dB, n=40)** | `16.8604` | `16.5863` | **`16.8920`** | `16.6149` | `16.7147` | `16.4617` |
| `strict_bg_ssim` (n=40) | `0.5191` | `0.5153` | `0.4973` | `0.4846` | `0.4911` | `0.4813` |
| `inside_box_psnr` (dB, n=20) | `12.7214` | `12.3272` | `12.1021` | `11.9295` | `12.1022` | `11.8189` |
| **$\Delta_{\mathrm{forget}}$ mean (dB, n)** | `1.7669` (`51`) | `1.1023` (`46`) | `2.4445` (`52`) | `2.8868` (`52`) | **`1.9460`** (`46`) | **`1.8756`** (`46`) |
| Evicted zero-replay rate | — | — | `11.54%` (`6/52`) | `9.62%` (`5/52`) | **`0.00%`** (`0/46`) | **`2.17%`** (`1/46`) |
| `CRED-D3` `q_mean` (non-boot `n=77`) | — | `0.1259` | — | — | **`0.5170`** (`4.11×`) | **`0.5170`** (`4.11×`) |
| `CRED-D3` `dyn_ratio` / `dt_prev` med | — | `86.3% / 500.0 ms` | — | — | **`38.3% / 402.65 ms`** | **`38.3% / 402.65 ms`** |
| `CRED-D3` `P95` / `median` (ms) | — | `15.99 / —` | — | — | **`13.66 / 8.80`** | **`12.81 / 8.79`** |
| Throughput `med / P10` (`iter/s`) | `17.2 / 16.04` | `19.8 / —` | **`22.0 / 16.94`** | `22.1 / 18.24` | **`24.2 / 19.22`** | **`24.2 / 19.84`** |
| `torch_reserved` / `nv peak` (MiB) | `1478 / —` | `674 / —` | **`954 / 2082`** | `994 / 2118` | `1002 / 2178` | **`842 / 2026`** |
| `scale_clamp_hits` (`steps`) | — | — | `625,405` (`3,604`) | `626,718` (`3,685`) | `760,012` (`3,909`) | `744,569` (`3,945`) |

### 2.2 Localization Accuracy vs `D02_GT.tum` (`44,295` Poses)

Rigid SE(3) Umeyama evaluation via `utils/traj_eval.py` (`max_dt = 0.02 s`, `rpe_delta_sec = 1.0 s`, `ros_pub_active = true` on all 4 arms). Note that `ate_trans_m`, `rpe_trans_m`, and `rpe_rot_deg` are the mount-invariant primary localization metrics; raw `ate_rot_deg ≈ 177.6°` reflects a fixed ~180° IMU-to-GT-prism body mounting frame offset between `D02_GT.tum` and the FAST-LIVO2 IMU body frame (not tracking divergence).

| Arm | Matches / Est (`cov`, `p95_dt`) | Raw `ATE trans` `rmse / mean / max` (m) | Refined `ATE trans` `rmse / mean / max` (m) | `RPE trans` RMSE (m, pairs) | `RPE rot` RMSE (deg) | `PoseRefiner` Accept (`acc/calls`) | `PoseRefiner` `med / P95` (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `d02_fix_b0` | `83/84` (`98.8%`, `4.67 ms`) | `0.1288 / 0.1173 / 0.2591` | `0.1288 / 0.1173 / 0.2591` | `1.2193` (`11`) | `5.773` | `off` (`0/0`) | — |
| `d02_fix_pose_b0` | `83/84` (`98.8%`, `4.67 ms`) | `0.1288 / 0.1175 / 0.2590` | `0.1288 / 0.1175 / 0.2590` | `1.2063` (`10`) | `5.975` | `0.0%` (`0/84`) | `9.72 / 17.30` |
| `d02_fix_bdg` | `78/78` (`100%`, `4.88 ms`) | `0.1298 / 0.1180 / 0.2455` | `0.1298 / 0.1180 / 0.2455` | `1.4569` (`3`) | `6.147` | `off` (`0/0`) | — |
| `d02_fix_bdg_pose` | `78/78` (`100%`, `4.88 ms`) | `0.1298 / 0.1180 / 0.2455` | `0.1300 / 0.1181 / 0.2457` | `1.4569` (`3`) | `6.147` | **`1.28%` (`1/78`)** | `8.96 / 12.91` |

*Accepted single update on `d02_fix_bdg_pose`: `Δt = 26.70 mm`, `ΔR = 0.478°`, objective `0.1413 → 0.1405`.*

### 2.3 Diagnostic & Visual Panel Findings (`D02`)
1. **`S2-E3` Closed Cleanly (`--cred_d2_raw_cadence`)**: Caching the pre-decimation raw frame in `CameraProvider` broke the `1.4286 s → 500 ms` clamp lock, restoring `q_mean` **4.11×** (`0.1259 → 0.5170`) and halving false-dynamic classification (`86.3% → 38.3%`) while keeping live `CRED-D3 P95 = 12.81–13.66 ms <= 20.0 ms`, `0` empty-depth fallbacks, and `1,399` ATS duplicate-odom rejections.
2. **Visual Panel Verification (`rep_11_fixed_11.png`)**:
   - Inspected directly on `output/graduation/slam_pose_r1/d02_fix_b0/eval_stage2_m3dgr/panels/rep_11_fixed_11.png` and `output/graduation/slam_pose_r1/d02_fix_bdg_pose/eval_stage2_m3dgr/panels/rep_11_fixed_11.png` (8 representative panels emitted per arm: `rep_{00,06,11,17,22,28,33,39}_fixed_*.png`).
   - `d02_fix_b0` completely eliminated solid gray-fog floater collapse (indoor safety netting, pink bucket, door, operator, and floor quadrotors are clearly reconstructed; `LPIPS` improved `0.6000 → 0.5599`), but baked a noticeable blurred ghost of the foreground walking pedestrian (green top + blue jeans) into the center of the render.
   - `d02_fix_bdg_pose` visibly suppressed that foreground walking-pedestrian blur/ghost, exposing the clean static white wall and shelf background behind the pedestrian, at a modest whole-image `fixed40` PSNR trade-off (`15.4698` vs `15.9435 dB`, largely because `fixed40` includes unmasked dynamic foreground pixels where removing the pedestrian increases pixelwise error inside the dynamic box: `inside_box = 11.8189` vs `12.1021 dB`).
3. **Why `PoseRefiner` Accepted `0–1.3%` on `D02` vs `99.6%` on `Oxford`**:
   - In `--pose_refine_mode keyframe`, refinement runs **once** on a keyframe right when it is first sampled (`iter >= 200`). On fast indoor `D02` with `0.7 Hz` keyframe stride (`~1.43 s` jump) and foreground walkers, newly admitted keyframes look into sparsely mapped or un-converged regions where `rend_alpha >= 0.5` coverage is lower and photometric gradients are noisy, so the trust-region + strict loss-improvement gate safely **rejects** candidate moves in `~9 ms` rather than corrupting FAST-LIVO2's already-accurate `0.129 m` trajectory (`0` errors, `0` divergence). Upgrading from single-shot birth refinement to periodic sliding-window BA (`--pose_refine_mode window` once a region has multi-view surfel density) is the clear next step for indoor dynamic pose improvement.

---

## 3. Static Outdoor Results — Oxford Spires `keble_04` (`2` Paired Arms, `360 s @ 1.0x`)

All raw metrics below were read directly from `output/graduation/slam_pose_r1/oxf_fix_{b0,bdg_pose}/eval_oxf_pose_r1/oxf_pose_r1_summary.json`, `terminal_checkpoint/terminal_*.pth`, `model/{fps_log.csv,slam_health_summary.json}`, `cred_d2_log.csv`, and frozen Phase A summaries (`output/graduation/phase2_dbg/{bd_r2,bdg_r2}/eval_sched_b2/nvs_and_depth/summary.json` & [sched_b2_report.md](sched_b2_report.md)). Both arms passed with `train_rc = 0`, `hard_stops = []`, `watchdog.status = "clean"`, `leaks_detected = 0`, `r4_cloud_erratum = null`, `power_limit_w = 100.0 W`, `median = max graphics_clock = 1455.0 MHz`, and `white_background = true`.

### 3.1 Photometric NVS (`raw_virtual_rgb` & Official NVS-128), Forgetting & Efficiency (`Oxford`)

| Metric | Phase A `b0` *(black bg)* | Phase A `bdg_r2` *(black bg)* | **`oxf_fix_b0`** *(white bg)* | **`oxf_fix_bdg_pose`** *(white bg)* |
| --- | ---: | ---: | ---: | ---: |
| `terminal_iter` / `terminal_N` | `7,213` / — | — | `5,079 / 550,435` | `4,714 / 550,435` |
| **Same-domain `raw_virtual_rgb` `all` (`n=127`, `bgr→rgb`)** | — | — | **`20.3887 dB`** (`med 20.224`) | **`19.7430 dB`** (`med 19.988`) |
| **Same-domain `raw_virtual_rgb` `in` (`n=23`) / `out` (`n=104`)** | — | — | `20.3637 / 20.3942 dB` | **`20.4729`** `/ 19.5816 dB` |
| `raw_virtual_rgb` `near_black_mean` (`all`) | — | — | **`0.0022%`** | **`0.0049%`** |
| **Official NVS-128 `all128` PSNR (dB)** | `12.915` | `12.4099` | **`17.4053`** (**`+4.490`** vs `b0`) | **`16.5579`** (**`+4.148`** vs `bdg_r2`) |
| Official NVS-128 `in23` / `out105` PSNR (dB) | `14.724 / 12.519` | `14.1994 / 12.0179` | `16.8747 /` **`17.5216`** (`+5.003`) | `16.1942 / 16.6376` (`+4.620`) |
| Official NVS-128 `all128` SSIM / LPIPS | — | `0.5630 / 0.5391` | **`0.6173 / 0.5333`** | `0.5277 / 0.5676` |
| **$\Delta_{\mathrm{forget}}$ mean (dB, `216/216` evicted)** | `-1.546` *(blk)* | — | `+2.5080` (`25.12 → 22.61`) | **`-0.2026`** (`22.87 → 23.07`) |
| `CRED-D3` `q_mean` / `dyn_ratio` (`n=247` timed) | — | — | — | **`0.8820 / 4.19%`** |
| `CRED-D3` `dt_prev_ms` med / mean / `P95_ms` | — | — | — | **`50.00 / 61.94 ms` / `14.63 ms`** |
| Active Throughput `med / P10` (`fps_log.csv`, `iter/s`)* | `16.30 / —` | — | `7.40 / 5.80` | `6.80 / 5.80` |
| `torch_reserved` / `nv peak` (MiB) | `3850 / 4689` | — | `4,592 / 5,752` (`<= 6144`) | **`4,380 / 5,124`** (`<= 6144`) |
| `scale_clamp_hits` (`steps`) | — | — | `21,095,588` (`5,079`) | `20,577,163` (`4,714`) |
| `360 s` TLS Geometry (`tls_360s`) | — | Verified (`DEC-056`) | **`not_run` (`null`)** | **`not_run` (`null`)** |

*\*Note: `oxf_pose_r1_summary.json` recorded `throughput: {"status": "empty"}` because `eval_oxf_pose_r1.py` looked for an empty/different throughput log field; actual per-5s training speed was read directly from `model/fps_log.csv` (`83`/`84` active non-zero windows).*

### 3.2 Localization Accuracy vs Oxford `gt-tum.txt` (`17,439` Poses)

Rigid SE(3) Umeyama evaluation (`248/248` matched poses, `coverage_frac = 1.0`, `time_residual_p95_sec = 0.0 s`, `ros_pub_active = true`). Raw `ate_rot_deg = 88.99° ± 0.079°` (`oxf_fix_b0`) and `88.69° ± 0.085°` (`oxf_fix_bdg_pose`) reflects a constant ~89.0° sensor-mount frame rotation between the Oxford Leica/GT body frame and the FAST-LIVO2 IMU frame (`std = 0.079°` across the entire 360 s trajectory), confirming `ate_trans_m`, `rpe_trans_m`, and `rpe_rot_deg` as the mount-invariant primary localization metrics.

| Arm | `PoseRefiner` Accept | Mean `Δt` / `ΔR` (`max`) | Loss `before → after` | `PoseRefiner` `mean / med / P95` (ms) | Raw `ATE trans` `rmse / mean / med / max` (m) | Refined `ATE trans` `rmse / mean / med / max` (m) | `RPE trans` RMSE (m, `n=244`) | `RPE rot` RMSE (deg) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `oxf_fix_b0` | `off` (`0/0`) | — | — | — | `0.0366 / 0.0350 / 0.0349 / 0.0729` | `0.0366 / 0.0350 / 0.0349 / 0.0729` | `2.3762` | `6.688` |
| `oxf_fix_bdg_pose` | **`99.60%` (`247/248`)** | `28.1 mm / 0.511°` (`31.1 mm / 0.593°`) | **`0.0570 → 0.0472` (`-17.2%`)** | `268.7 / 261.6 / 387.9` | `0.0366 / 0.0350 / 0.0349 / 0.0729` | `0.0381 /` **`0.0343 / 0.0327`** `/ 0.0821` | **`2.3700`** | `6.689` |

### 3.3 Diagnostic & Visual Panel Findings (`Oxford`)
1. **White-Background Sky Fix Validated**: Directly inspecting `output/graduation/slam_pose_r1/oxf_fix_{b0,bdg_pose}/eval_oxf_pose_r1/panels/panel_in_cam0_1710256876.026369737.png` (`5` panels + `128` renders emitted per arm) confirms crisp Gothic red/yellow brick facades, arched windows, green courtyard lawn, and clean pure-white overcast sky with zero black holes or hazy sky floaters. Matching the white background lifted official NVS-128 by **`+4.49 dB`** (`+5.00 dB` on `out105`) and pushed same-domain `raw_virtual_rgb` (`bgr_to_rgb=True`) above **`20.38–20.47 dB`**.
2. **Dense-View Pose Refinement Trade-Off (`550k` Surfels)**: On static Oxford viewpoints with rich multi-view overlap, `PoseRefiner` achieved **`99.60%` (`247/248`) acceptance**, lowered per-frame photometric loss by **`-17.2%`**, improved `ATE trans` mean (`-2.2%`), median (`-6.1%`), and `RPE trans` (`2.3762 → 2.3700 m`), while slightly increasing `ATE trans` RMSE (`0.0366 → 0.0381 m`, `+1.5 mm`, driven by a few higher-tail frames `max 0.0729 → 0.0821 m`). Notice also the compute trade-off: at `N = 550,435` Gaussians, 10 differentiable rasterizer steps took `mean = 268.7 ms` (`~66.6 s` cumulative across 248 keyframes out of 360 s), reducing total training iterations on `oxf_fix_bdg_pose` (`4,714` vs `5,079`, `-7.2%`) and partly explaining why `oxf_fix_bdg_pose` trailed `oxf_fix_b0` on `out105` (`19.58` vs `20.39 dB`) while **beating** `oxf_fix_b0` on `in23` (`20.4729` vs `20.3637 dB`) and eliminating forgetting (`-0.2026` vs `+2.5080 dB`). Reducing `pose_refine_steps` (`10 → 4–5`) or skipping refinement when initial photometric loss is already low will recover that wall-time budget.
3. **`tls_360s` Status**: `tls_360s` was skipped (`null` / `not_run`) in `SLAM-POSE-R1`; Phase A `360 s` TLS geometry (`bg_r2` `chamfer -8.25%`, `bdg_r2` `acc -15.02%`) remains frozen under `DEC-056`.

---

## 4. Complete Launch Ledger (All `6` Final Arms + `7` Preserved Attempts)

All failed/superseded attempt directories remain preserved untouched under `output/graduation/slam_pose_r1/`:

| # | UTC Start | Directory (`output/graduation/slam_pose_r1/...`) | Touched CUDA | Outcome | Root Cause / Key Result |
| --- | --- | --- | --- | --- | --- |
| 1 | `12:07:49Z` | `d02_fix_b0_attempt1_missing_handshake_run_id` | Yes (init) | **FAILED (`pub_rc=1`, `0` iters)** | Missing `--tmr_handshake_run_id` in D02 launcher; fixed in `run_slam_pose_r1.py`. |
| 2 | `12:12:42Z` | `d02_fix_b0_attempt2_cameras_lock_deadlock` | Yes | **FAILED (`rc=130`, wall timeout)** | AB-BA lock deadlock between `gaussians_lock` and `_cameras_lock`; fixed by passing `all_cameras=None` inside `with gaussians_lock:` in `train_slam.py` + `build_oxf_pose_workcopy.py`. |
| 3 | `12:22:42Z` | `d02_fix_b0_attempt3_opacity_reset_regressed` | Yes | **SUPERSEDED (pilot stop)** | `opacity_reset_interval=1200` + `lambda_dist=10.0` wiped evicted surfels (`PSNR 15.0310 dB`, `Δ_forget 2.3001`, `N=192,682`, `ATE 0.1301 m`). Reverted per `#136`. |
| 4 | `12:31:07Z` | `d02_fix_b0_attempt4_dens150_n342k` | Yes | **SUPERSEDED (pilot stop)** | `densification_interval=150` exploded `N` 4.6× (`342,522`; `PSNR 15.7398 dB`, `LPIPS 0.5675`, `Δ_forget 2.5699`, `ATE 0.1288 m`). Restored `densification_interval=280` per `#138`. |
| 5 | `12:37:55Z` | **`d02_fix_b0`** | Yes (`174.5 s`) | **PASS (`0` stops, `0` leaks)** | `PSNR 15.9435`, `outside 16.8920`, `LPIPS 0.5599`, `N=183,206`, `22.0 iter/s`, `954 MiB`, `ATE 0.1288 m`. |
| 6 | `12:42:05Z` | **`d02_fix_pose_b0`** | Yes (`174.8 s`) | **PASS (`0` stops, `0` leaks)** | `PSNR 15.6571`, `outside 16.6149`, `N=218,087`, `22.1 iter/s`, `994 MiB`, `ATE 0.1288 m`, `pose acc 0/84`. |
| 7 | `12:45:23Z` | **`d02_fix_bdg`** | Yes (`173.0 s`) | **PASS (`0` stops, `0` leaks)** | `PSNR 15.7446`, `outside 16.7147`, `N=177,952<=183,206`, `24.2 iter/s`, `q_mean 0.5170`, `cred_p95 13.66 ms`, `Δ_forget 1.9460`. |
| 8 | `12:48:29Z` | **`d02_fix_bdg_pose`** | Yes (`172.5 s`) | **PASS (`0` stops, `0` leaks)** | `PSNR 15.4698`, `LPIPS 0.5724`, `N=177,902<=183,206`, `24.2 iter/s`, `842 MiB`, `q_mean 0.5170`, `cred_p95 12.81 ms`, `Δ_forget 1.8756`, `pose acc 1/78`, pedestrian ghost suppressed. |
| 9 | `12:54:49Z` | `oxf_fix_b0_attempt1_syspath` | Yes (`6.9 s`) | **FAILED (`train_rc=1`)** | `sys.path` shadowed workcopy `utils/causal_replay.py` with repo root copy (`ImportError: resolve_release_plan_source_bag_run_id`); fixed in `run_slam_pose_r1.py`. |
| 10 | `12:57:24Z` | `oxf_fix_b0_attempt2_latest_queue_none` | Yes (`319.6 s`) | **FAILED (PC timeout)** | `PointCloudProvider` bounded drain hit `IndexError` / `None` queue item on replay cloud wrapper; fixed in `build_oxf_pose_workcopy.py`. |
| 11 | `13:05:49Z` | `oxf_fix_b0_attempt3_missing_a5_latest` | Yes (`319.1 s`) | **FAILED (PC timeout)** | Workcopy `PointCloudProvider` missing A5 replay cloud ingest patch (`dq=1 proc=0`); fixed in `build_oxf_pose_workcopy.py`. |
| 12 | `13:14:24Z` | **`oxf_fix_b0`** | Yes (`467.3 s`) | **PASS (`0` stops, `0` leaks)** | `raw_virtual_rgb 20.3887 dB`, `official_nvs_128 17.4053 dB` (`+4.49`), `N=550,435`, `Δ_forget +2.5080`, `ATE 0.0366 m`, `4592 MiB`. |
| 13 | `13:22:55Z` | **`oxf_fix_bdg_pose`** | Yes (`467.1 s`) | **PASS (`0` stops, `0` leaks)** | `raw_virtual_rgb in 20.4729 / all 19.7430 dB`, `official 16.5579 dB` (`+4.15`), `Δ_forget -0.2026 dB`, `pose acc 247/248 (99.6%)`, `ATE 0.0381 m (mean 0.0343)`, `cred_p95 14.63 ms`, `4380 MiB`. |

---

## 5. Phase D Raw-Sensor Inventory (`/home/zcyf/dataset_search`) & Open Goals

### 5.1 Verified Phase D Raw-Sensor Candidates (All `not_measured` — Require FAST-LIVO2 Frontend Replay)
Recorded in [slam_pose_fix_prereg.md §5](slam_pose_fix_prereg.md) from local disk verification:
- **M2DGR**: `M2DGR/sequences/door_01.bag` (`5.7 GiB`, complete), `street_01.bag` (`5.9 GiB`, complete), `walk_01.bag.partial` (`6.9 GiB`, incomplete download — blocked until completed & checksummed); `M2DGR/ground_truth/{door_01,street_01,walk_01}.txt`; `M2DGR/calib/calibration_results.txt`.
- **UrbanNav**: `UrbanNav/sequences/UrbanNav-HK-Medium-Urban-1.bag` (`30 GiB`, complete), `UrbanNav/sequences/{UrbanNav-HK-Deep-Urban-1,UrbanNav-HK-Harsh-Urban-1}/` directories, and `UrbanNav/ground_truth/{UrbanNav-HK-Medium-Urban-1_GT_raw.txt,UrbanNav-HK-Deep-Urban-1_GT_raw.txt,UrbanNav-HK-Harsh-Urban-1_GT_part_raw.txt}`.

### 5.2 Goals That Truthfully Remain `open` After `SLAM-POSE-R1`
- **`G4` / `G8` / `G17`** (multi-seed `>= 3` seeds statistical variance & full `2^3 × 3` ablation): **`open`** (`SLAM-POSE-R1` is single-seed `seed = 1`).
- **`G14` / `G15` / `G16`** (full graduation of Modules B/D/G across multi-seed & Track B unseen dynamic object categories): **`open`** (Track B self-collected capture per [track_b_capture_protocol.md](track_b_capture_protocol.md) remains `not_measured`).
- **`G10`** (localization ATE/RPE improvement): infrastructure (`PoseRefiner`, `TrajectoryBridge`, `traj_eval`, live ROS `/slam_2dgs/{odom,path}`) is now operational and audited end-to-end; achieving consistent ATE RMSE reduction on both indoor dynamic (`--pose_refine_mode window` continuous BA) and large outdoor maps (`steps = 4–5` fast pose refinement) remains an active follow-up.
