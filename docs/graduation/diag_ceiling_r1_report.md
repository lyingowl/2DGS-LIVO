# DIAG-CEILING-R1 Report — D02 Root-Cause Decomposition & Downstream Pipeline Ceiling

- **Experiment ID**: `DIAG-CEILING-R1` (`G10 / G14 / G15 / G16`, [goal_tree.md](../../research/goal_tree.md))
- **Status**: `closed (PASS WITH ERRATA — PIVOT RULE MET)`
- **Date (UTC)**: 2026-12-02
- **Code Boundary**: **Zero core SLAM edits** (`train_slam.py=7544`, `training()=3059`, `flags=278`, `scene/__init__.py=2317`, `scene/gaussian_model.py=1524`, `ros_bridge.py=1325`, `replay_bridge.py=967` — identical to `5c89791`). All new diagnostic tools reside under [`scripts/diag_ceiling_r1/`](../../scripts/diag_ceiling_r1/).
- **Summary Decision**: **Pre-registered pivot rule MET (`pivot_rule_met = true`)**. The downstream `320×240` `derived_dynamic02.bag` 2DGS architecture has verifiable diminishing PSNR returns (`+0.0791 dB` outside-box from `10k -> 15k` iterations; `+0.5986 dB` full / `+0.5335 dB` outside-box total over online `d02_b0_s1`) and `0.00 cm` localization improvement over standalone `FAST-LIVO2` (`12.83–12.98 cm` vs GT). We recommend halting downstream micro-tuning and requesting user approval to pivot to **pre-ESIKF synchronous dynamic gating inside `FAST-LIVO2` + static 2DGS/3DGS map prior** on native `640×480` raw bags, starting with a 5-minute frontend localization diagnostic.

---

## 1. Pure-CPU Root-Cause Decomposition (`SEED-D02-R1` & `FAST-LIVO2` Frontend)

Source artifact: [`cpu_audit.json`](../../output/graduation/diag_ceiling_r1/cpu_audit.json) (aggregated in [`analysis.json`](../../output/graduation/diag_ceiling_r1/analysis.json)).

### 1.1 Why Overall `fixed40` PSNR Is Low (~16.3–16.9 dB)

1. **Unmasked Moving-Pedestrian Penalty (`35%–37%` of SSE in `13%` of pixels)**:
   Across all 6 `SEED-D02-R1` arms on frozen `fixed40`, annotated person bounding boxes cover `12.98%` of image pixels (`box_area_frac = 0.1298`) yet generate **`34.97%–36.82%` of total squared RGB error** under `B0` (`MSE_inside = 0.0621–0.0657`, pooled `11.83–12.07 dB` vs `MSE_outside = 0.0167–0.0177`, pooled `17.53–17.77 dB`):

   | Arm | `box_area_frac` | `sse_inside_frac` | Pooled Full (dB) | Pooled Outside-Box (dB) | Pooled Inside-Box (dB) |
   |---|---:|---:|---:|---:|---:|
   | `d02_b0_s1` | `0.1298` | `0.3497` | `16.371` | `17.636` | `12.068` |
   | `d02_b0_s2` | `0.1298` | `0.3569` | `16.219` | `17.532` | `11.827` |
   | `d02_b0_s3` | `0.1298` | `0.3682` | `16.379` | `17.770` | `11.852` |
   | `d02_bdg_s1` | `0.1298` | `0.3466` | `15.959` | `17.203` | `11.694` |
   | `d02_bdg_s2` | `0.1298` | `0.3460` | `16.030` | `17.270` | `11.773` |
   | `d02_bdg_s3` | `0.1298` | `0.3675` | `16.237` | `17.623` | `11.718` |
   | `d02_dg_ssim_s1` (`DIAG-CEILING-R1`) | `0.1298` | `0.3499` | `15.909` | `17.175` | `11.603` |

2. **Input Resolution & Unmodeled Auto-Exposure**:
   - [`camera_pinhole_m3dgr.yaml`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/camera_pinhole_m3dgr.yaml#L4) sets `scale: 0.5`, halving raw `640×480` RGB images down to `320×240` before downstream 2DGS ever sees them.
   - [`LIVMapper.cpp`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L1300) comments out exposure export (`inv_expo_time`), leaving downstream 2DGS without photometric exposure alignment.

### 1.2 Why `BDG` Trailed `B0` by `-0.281 dB` Despite Eliminating Forgetting (`Δ_forget`: `1.332 -> 0.058 dB`)

Matching `model/frame_lifecycle.csv` (`split=="train"`) against `eval_stage2_m3dgr/forgetting_per_frame.csv` by `frame_uid` across `s1..s3` reveals the exact trade-off:
- **`BDG` left the active window `-1.17 dB` weaker than `B0` (`psnr_leave_mean`)**:
  - `B0`: `19.152 / 19.406 / 19.455 dB` (`mean 19.338 dB` at window exit) → decayed to `18.182 / 17.778 / 18.057 dB` (`mean 18.006 dB` final).
  - `BDG`: only **`18.125 / 18.071 / 18.315 dB`** (`mean 18.170 dB` at window exit) → maintained/finished at `18.017 / 17.968 / 18.353 dB` (`mean 18.113 dB` final).
  - Even on UID-paired commonly evicted keyframes (`15 / 24 / 22` matched UIDs), `psnr_leave (BDG - B0)` was **`-1.475 / -1.595 / -1.135 dB`**.
- **Low-update tail & IS downweighting**:
  - With `anchor_slots=24/32` (leaving 8 rotating slots), `BDG` suffered low pre-exit tails (`pre_exit_updates` `P10=15–18`, `min=7–8` vs `B0` `P10=23–24`, `min=22–23`).
  - `is_weights` ranged down to `min = 0.403–0.448`, and `--cred_d2_ssim_weight` defaults `False` in `train_slam.py`, leaving the 20% SSIM loss unweighted over dynamic pedestrians.

### 1.3 Why Downstream 2DGS Never Beat Standalone `FAST-LIVO2` ATE (`12.83–12.98 cm`)

1. **Zero constant clock-offset artifact**: Sweeping `dt ∈ [-0.25, +0.25] s` on `d02_b0_s1/model/trajectory_raw_odom.tum` vs `D02_GT.tum` confirms `dt = 0.00 s` is the exact error minimum (`12.830 cm` RMSE, `11.206 cm` median across `82` matches; `±0.05 s` worsens to `13.007–13.009 cm`).
2. **Verified frontend interface & VIO bottlenecks in `FAST-LIVO2`**:
   - [`LIVMapper.cpp:439`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L439) vs [`:358`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L358): `publish_odometry(pubOdomAftMapped)` is called **only inside `handleLIO()`** — **`handleVIO()` updates `_state` with the camera image and never publishes the VIO-refined pose** to `/aft_mapped_to_init`.
   - [`LIVMapper.cpp:1263,1575`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/src/LIVMapper.cpp#L1263): When `oxford_source_meta_en_ == false`, M3DGR RGB/odom publish paths stamp `ros::Time::now()`.
   - [`m3dgr_mid360.yaml:46`](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml#L46): `vio/outlier_threshold: 1000` (loose threshold allows moving pedestrian patches into the VIO ESIKF update).
3. **Why downstream fixes (`R2..R6`, async cleanup) could not fix frontend drift**: Post-hoc backend `PoseRefiner` (`R4`: `13.04 -> 15.71 / 17.03 cm`), sparse PnP sidecar (`R6`: `0/78` accepted, `12.67 cm`), and async cleanup (`SVC-A1..B2`, `58–88 ms` latency) all operate after `FAST-LIVO2` has already fused dynamic points/patches into the current ESIKF state.

---

## 2. Track A Online Probe (`d02_dg_ssim_s1`)

Run with Module B OFF (`--sched_b2_mode off --sched_b2_anchor_slots 0`), `D+G` ON, and `--cred_d2_ssim_weight` ON on `D02` `seed=1` (`140 s @ 1.0x`, `100 W / 1455 MHz` external lock, `6144 MiB` cap, `0` leaks):

| Arm (`seed=1`) | Train KFs | Terminal `N` | Terminal Iter | Updates / `140 s` stream *(note 1)* | `fixed40` Full (dB) | `outside_box` (dB) | `inside_box` (dB) | SSIM | LPIPS | `Δ_forget` (dB) | Raw ATE RMSE (cm) | Peak VRAM (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `d02_b0_s1` (`SEED-D02-R1`) | `82` | `224,706` | `3,898` | `27.84` | **`16.935`** | **`18.226`** | **`12.605`** | **`0.5752`** | **`0.5223`** | `+0.970` | `12.83` | `2,026` |
| `d02_bdg_s1` (`SEED-D02-R1`) | `78` | `209,839` | `4,042` | `28.87` | `16.496` | `17.952` | `12.104` | `0.5665` | `0.5459` | `+0.108` | `12.98` | `1,949` |
| `d02_dg_ssim_s1` (`DIAG-CEILING-R1`) | **`51`** *(stall)* | `128,361` | `2,961` | `21.15` *(16.77/wall)* | **`16.315`** | **`17.580`** | **`12.008`** | `0.5581` | `0.5520` | `-0.515` *(19 KFs)* | `12.92` | `1,599` |

- **Caveat / Confound (honest disclosure)**: Despite passing preflight after warm-up, `d02_dg_ssim_s1` experienced an early `34 s` stall between iteration `0` and `1` ([`train.log`](../../output/graduation/diag_ceiling_r1/d02_dg_ssim_s1/train.log)), reducing admitted training keyframes to `51` (vs `82`) and updates to `2,961` (vs `3,898`), and producing a smaller evicted cohort (`19` vs `50` snapshots). Note also `cred_p95_ms = 28.48 ms` tripped the soft `20 ms` telemetry flag in `stage2_m3dgr_arm_summary.json`. Thus `d02_dg_ssim_s1` cannot isolate SSIM weighting cleanly, though neither `outside_box` nor `inside_box` improved.
- *Denominator note 1*: `21.15` divides `2,961` by the `140.0 s` stream window; over end-to-end process wall time (`176.61 s`), rate is `16.77 updates/s`.

---

## 3. Track B Offline Convergence Plateau Probe (`d02_plateau_s1`)

> **Track Separation Disclosure**: `d02_plateau_s1` is an **offline post-stream continuation probe** (`--no-hw-lock`, `1,510 MiB` peak VRAM, `193.568 s` optimization loop / `5m 1.788 s` service runtime), explicitly excluded from Track A online metrics.

Because Attempt #2 Stage 2 timed out inside pure-Python `pc2.read_points` bag decoding, Attempt #3 ran [`scripts/diag_ceiling_r1/plateau.py`](../../scripts/diag_ceiling_r1/plateau.py) (`e6645e3`) directly on the completed `SEED-D02-R1/d02_b0_s1` terminal state (`iter_start = 3,898`, fixed `224,706` surfels, unweighted `B0` loss over the `82` admitted `split=="train"` frames ONLY, **`0` leaks** verified against `identity_split.json`, `fixed40_gt`, and `frame_lifecycle.csv` test MD5s).
- **Mandatory 0-step render parity gate (`50` matched evicted frames)**: `mean_abs_diff = 0.0000477 dB`, `median = 0.0000282 dB`, `max = 0.000304 dB` (`<= 0.05 dB` PASS).

| Stage (Base: `d02_b0_s1`) | Iter | Surfels `N` | `fixed40` Full (dB) | `outside_box` (dB) | `inside_box` (dB) | SSIM | `strict_bg_ssim` | LPIPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `iter_start` | `3,898` | `224,706` | `16.9351` | `18.2265` | `12.6049` | `0.5752` | `0.5809` | `0.5223` |
| `iter_10000` | `10,000` | `224,706` | `17.4309` | `18.6809` | `12.7746` | `0.5872` | `0.5949` | `0.4738` |
| `iter_15000` | `15,000` | `224,706` | **`17.5336`** | **`18.7600`** | **`12.8193`** | `0.5868` | `0.5945` | **`0.4657`** |

- **Margins & Pivot Decision**:
  - `10k -> 15k` marginal `outside_box` gain: **`+0.0791 dB`** (`< 0.30 dB` threshold — fixed-surfel `PSNR` is virtually flat, though `LPIPS` edged down `0.4738 -> 0.4657`).
  - `15k - b0_s1` total gain: **`+0.5986 dB` full** (`16.9351 -> 17.5336 dB`), **`+0.5335 dB` outside-box** (`18.2265 -> 18.7600 dB`) (`<= 2.50 dB` threshold).
  - Separate offline 30k densification references on `320×240` `Dynamic01` ([`quality_budget.md`](quality_budget.md)): `OFF-Q1 = 19.44 dB` full / `20.39 dB` outside-box (`398k` surfels) and `EXT-G1 = 20.23 dB` full / `21.04 dB` outside-box (`1.07M` Gaussians).
  - **`pivot_rule_met = true`**: Pushing optimizer steps alone on these `320×240` derived inputs delivers `< +0.6 dB` and `0.00 cm` ATE gain.

---

## 4. Launch Ledger & Non-Blocking Errata

1. **Attempt #1** (`43d1cc5`): `exit 1` (`34.259 s`, `0` steps) — cold D/G CUDA init pushed frame 0 recv age to `4.157 s > 4.000 s`; preserved as `d02_dg_ssim_s1_attempt1_cold_cuda_4p16s`.
2. **Attempt #2** (`3c23908`): `exit 1` (`15m 48.5 s`) — Stage 1 `d02_dg_ssim_s1` succeeded cleanly; Stage 2 timed out at `944 s` in pure-Python `pc2.read_points` decoding `/cloud_registered`; preserved as `d02_plateau_s1_attempt2_timeout` and `plateau_attempt2.log`.
3. **Attempt #3** (`e6645e3`): `exit 0` (`5m 1.788 s`, GPU loop `193.568 s`, `--no-hw-lock`) — standalone RGB-only continuation on `d02_b0_s1` completed with `0` leaks and `4.77e-5 dB` 0-step parity.
4. **Metadata Swap Erratum (preserved artifact + code fixed)**: In Attempt #3 [`plateau_summary.json`](../../output/graduation/diag_ceiling_r1/d02_plateau_s1/plateau_summary.json), `_eval_ckpt_fixed40` unpacked `(iteration, n_gaussians)` in swapped order, writing `"iteration": 224706, "n_gaussians": 3898 / 10000 / 15000`. True values are `iteration = 3,898 / 10,000 / 15,000` with `n_gaussians = 224,706`. The unpack bug and stronger finite/non-empty validation guards are fixed in [`plateau.py`](../../scripts/diag_ceiling_r1/plateau.py), [`analyze.py`](../../scripts/diag_ceiling_r1/analyze.py) normalizes those fields when reading the verbatim Attempt #3 JSON, and `plateau_summary.json` is preserved unmodified on disk.

---

## 5. Proposed Next Direction (Awaiting User Approval)

To achieve the project's true goal (**combining 3DGS/2DGS with SLAM to improve dynamic-scene localization accuracy AND maintain high-precision static mapping**):
- **Target Architecture**: **Pre-ESIKF Synchronous Dynamic Gating inside `FAST-LIVO2` + Static 2DGS/3DGS Map Prior** operating directly on native `640×480` raw M3DGR bags (`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag`, `Dynamic02.bag`, `Dynamic03.bag` with RealSense depth and 300 Hz VRPN GT), exporting `VIO`-updated poses and `inv_expo_time` directly.
- **Immediate Gate Before Full Coupling (`~5 min` Frontend Localization Probe — awaiting approval)**:
  1. Benchmark standalone `FAST-LIVO2` on the native `640×480` raw M3DGR segment (`LIO-only` vs raw `LIVO` vs `handleVIO` pose published + `vio/outlier_threshold` tightened + pre-ESIKF dynamic gating on VIO/LIO/both).
  2. Log matched-timestamp post-update filter poses (`ATE/RPE` vs VRPN GT), accepted visual/LiDAR measurement counts, and per-frame filter latency.
  3. Only after verifying measurable `ATE` reduction over standalone `FAST-LIVO2` does a subsequent stage add the static 2DGS/3DGS map prior (evaluated independently of the trajectory segment as a separate increment).
