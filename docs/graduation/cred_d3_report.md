# CRED-D3 Report — Half-Resolution DIS Optical Flow (`fast_dis`), Live-SLAM `P95 <= 20 ms` & Oxford Static NVS Recovery (Phase A Freeze Gate F1)

- **Experiment ID**: `CRED-D3` (Phase A Freeze Gate F1, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15`, Module D / Innovation I, Priority #2)
- **Pre-registration**: [cred_d3_prereg.md](cred_d3_prereg.md)
- **Architect Landing / Close Checkpoint**: [cred_d3_landing.md](../arch/cred_d3_landing.md) · [cred_d3_checkpoint.md](../arch/cred_d3_checkpoint.md)
- **Dossier**: [CRED-D3/meta.md](../../research/experiments/closed/CRED-D3/meta.md)
- **Predecessor Closed Round**: [cred_d2_report.md](cred_d2_report.md) · [cred_d2_review.md](cred_d2_review.md) (`ACCEPT WITH ERRATA` `D-E1..D-E4`)
- **Implementation & CPU Gate**: [cred_dynamic.py](../../utils/cred_dynamic.py) (`max_fn_len = 104 <= 150`) · [cred_slam_adapter.py](../../utils/cred_slam_adapter.py) (`max_fn_len = 123 <= 150`, `0` `torch`/CUDA/ROS imports) · [cred_d2_test.py](../../scripts/cred_d2_test.py) (`7/7` PASS) · [cred_d1_test.py](../../scripts/cred_d1_test.py) (`7/7` PASS)
- **Date (UTC)**: 2026-11-27
- **Round Status & Goal Verdict**: **Phase A Freeze Gate F1 PASS (`0` hard stops, `0` waivers, closes `REV-CRED-D2` errata `D-E1`, `D-E2`, `D-E3`); `G15` remains `open`** (`closed_limited` on Track A Oxford static sanity + pure-CPU D02 gate; Track B unseen categories & Stage 2 M3DGR D01/D02 dynamic anti-ghosting remain **`not_measured`**).
- **Independent Review**: Pending formal `REV-CRED-D3` (`docs/graduation/cred_d3_review.md`).

---

## 1. Executive Summary (Strict Epistemic Separation: A / B / C)

`CRED-D3` directly addressed all three engineering and static-quality errata (`D-E1`, `D-E2`, `D-E3`) logged in [cred_d2_review.md](cred_d2_review.md) by adding a thread-local cached half-resolution OpenCV DIS optical-flow backend (`fast_dis = dis_ultrafast@0.5`, `160×120`) to [cred_dynamic.py](../../utils/cred_dynamic.py) / [cred_slam_adapter.py](../../utils/cred_slam_adapter.py), upgrading `write_log_csv` to write **per-keyframe telemetry rows**, and elevating the static loss floor to `--cred_d2_soft_floor 0.25` in Phase A Oxford `360 s` Laptop-emulated 6 GB GPU runs (`bd_r2` = `B3a + CRED-D3`, `bdg_r2` = `B3a + CRED-D3 + DENS-G3`).

1. **Category A — Verified Measured Facts (All 3 `REV-CRED-D2` Engineering Errata Closed)**:
   - **Pure-CPU D02 Optical-Flow Sweep (`0` GPU, zero semantic prior)**: Locking `fast_dis = dis_ultrafast@0.5` cut flow latency `28x` (`10.89 -> 0.39 ms`) and total pinned 1-thread `320×240` CPU P95 `2.57x` (**`19.78 -> 7.69 ms <= 10.0 ms`** in sweep; `7.64–9.57 ms` across unit test runs), while simultaneously boosting sparse `AUROC_global` **`0.7131 -> 0.7906` (`+0.0775`)**, dense `AUROC_global` **`0.7084 -> 0.8040`**, `Rec@FPR5` **`0.2630 -> 0.4651` (`1.77x`)**, and cutting stationary-pedestrian FP **`-38.8%`** (`3.43% -> 2.10%`).
   - **`D-E1` CLOSED — Live-SLAM concurrent CPU latency strictly `<= 20.0 ms` (0 hard stops, 0 waivers)**: Under full live Oxford `360 s` SLAM load (`100.0 W / 1455 MHz` external lock + `6144 MiB` cap, `cv2/OMP/OPENBLAS=1`), `fast_dis` achieved **`bd_r2 P95 = 16.15 ms`** (`mean=11.51`, `P50=9.67`, `flow P95=1.17 ms`, **`-45.1%`** vs `bd` `29.42 ms`) and **`bdg_r2 P95 = 17.41 ms`** (`mean=11.96`, `P50=10.13`, `flow P95=1.15 ms`, **`-47.0%`** vs `bdg` `32.87 ms`), both clearing the `20.0 ms` Track B ceiling with `2.59–3.85 ms` live-concurrency margin.
   - **`D-E2` CLOSED — `bd_r2` beats `B3a` on ALL Oxford NVS splits while improving throughput & TLS F1**:
     - `in23` PSNR: **`14.583 dB`** (`+0.017 dB` vs `B3a` `14.566`, `+0.229 dB` vs `bd` `14.354`), SSIM `0.5762` (`> B3a 0.5742`), LPIPS `0.5635` (`< B3a 0.5645`).
     - `out105` PSNR: **`12.593 dB`** (`+0.027 dB` vs `B3a` `12.566`), SSIM `0.5648`, LPIPS `0.5412`.
     - `all128` PSNR: **`12.950 dB`** (`+0.025 dB` vs `B3a`, `+0.035 dB` vs `B0`), SSIM `0.5669`, LPIPS `0.5452`.
     - Throughput **`16.80 iter/s` (`+7.0%`** vs `B3a` `15.70`), `7,953` iters (`eff=7,926`, `ledger_closed=True`, `0` cloud errors, `0` leaks, `0` OOM), 360 s TLS `acc -5.79%` (`0.3924 m`) & **`F1@0.10 = 0.4701` (`+0.0258` vs `B3a` `0.4444`)**.
   - **`D-E3` CLOSED & Per-Keyframe `q_mean ≈ 0.445` Physical Root Cause Diagnosed**: Both `bd_r2` and `bdg_r2` wrote **`248` per-keyframe rows** (`10` columns) to `cred_d2_log.csv` alongside `cred_d2_summary.json`. Inspecting those `248` rows immediately exposed that **`dt_prev_ms == 500.0 ms` (clamped from `1,428.6 ms` admitted keyframe stride) on all `243` timed frames**, yielding `q_mean = 0.4436 / 0.4449` (`frame_cred_c = 0.4435 / 0.4447`, `dyn_ratio = 0.485 / 0.484`) across wide-baseline Oxford steps.
   - **3-Module `bdg_r2` (`B3a + CRED-D3 + DENS-G3`) Recovery**: Recovered **`+0.623 dB`** `all128` (`11.787 -> 12.410 dB`, LPIPS `0.5391 < B3a 0.5468`) and **`+0.341 dB`** `in23` (`13.858 -> 14.199 dB`) over `bdg`, closed `gradient_roster` cleanly (`ledger_closed=True`, `0` errors), maintained **`P95 = 17.41 ms <= 20.0 ms`**, cut TLS `acc -15.02%` (`0.3540 m`), `chamfer -3.49%` (`0.6233 m`), `F1@0.10 +0.0117` (`0.4561`), and held $\Delta_{\mathrm{forget}}$ P90 at **`+1.901 dB`** (`-1.019 dB` vs `B3a` `+2.920 dB`). Because `q_mean ≈ 0.445` sat below `dens_g2_tau_static_densify = 0.55` under the `1.43 s` keyframe stride, `bdg_r2` converged at `552,935` surfels (`-6.8%` below the `593,098` cap).
   - **Cold-Start Attempt 1 Disclosed**: Initial `bd_r2` attempt hit the `480 s` hard wall (`exit_code=124` at `479.91 s`, `watermark=359.996 s`, `fast_dis P95=19.18 ms <= 20.0 ms`) due to cold SMR HDD page cache; preserved untouched at `output/graduation/phase2_dbg/bd_r2_attempt1_rc124/` and succeeded cleanly (`470.96 s`, `rc=0`) after page-cache warm-up.
2. **Category B — Hypotheses & Next-Stage Architectural Insight**:
   - The newly logged `cred_d2_log.csv` (`dt_prev_ms = 500.0 ms` clamped from `1,428.6 ms`) proves that computing optical flow between consecutive *admitted* keyframes (`0.7 Hz`) rather than consecutive *raw* RGB frames (`~20–30 Hz`, `dt ≈ 33–50 ms`) artificially depresses static `q_mean` to `~0.445` on wide-baseline walks. Caching the immediately preceding raw RGB frame + pose (`dt ≈ 33–50 ms`) in `CameraProvider` before rate-limit decimation is hypothesized to lift Oxford static `q_mean` from `~0.445` back to `~0.84` (matching frozen D02), eliminating the remaining `-0.367 dB` `in23` gap on `bdg_r2` and maximizing `D+G` synergy on M3DGR D01/D02.
3. **Category C — Unmeasured Targets (`not_measured`, `G15` Stays `open`)**:
   - **Track B unseen-category macro-F1** (`>= 0.60`, `>= +0.08` over class-agnostic baseline): **`not_measured`** (self-collected unknown-category sequences not yet captured).
   - **Track B pixel-accurate known-pedestrian F1** (`>= 0.75`): **`not_measured`**.
   - **Live ROS bag `odom_desawtooth > 0`**: **`not_measured`** (`0/0` under Oxford `--causal_replay_dir`, which bypasses ROS ATS `_sync_callback_impl`).
   - **Stage 2 Track A M3DGR D01/D02 dynamic NVS & anti-ghosting (`>= 3` seeds)**: **`not_measured`** (`/media/zcyf/新加卷` unmounted / `Dynamic01.bag` absent; Oxford-Spires has zero motion labels).

---

## 2. Pure-CPU Frozen D02 Sweep & Unit Gate (`scripts/cred_d2_test.py`)

### 2.1 Frozen D02 5-Preset Optical-Flow Sweep (`OMP=1 OPENBLAS=1 CUDA_VISIBLE_DEVICES=""`, `cv2=1`, `n=84`, `320×240`)

| Candidate Preset | Flow `mean / P95` (ms) | Total `mean / P50 / P90 / P95 / max` (ms) | Sparse `AUROC_g / AUROC_d` | Sparse `Rec@FPR5` (`F1@FPR5`) | Dense `AUROC_g` (`Rec@FPR5`) | `stat42` nom FPR / `%STATIC` | `C_i` `stat42 / dyn42` | Stat-Ped FP mean (`99/195/308/314/316`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `fast_preset` (`fb@1.0`) | `10.89 / 11.27` | `17.53 / 17.15 / 18.15 / 19.78 / 31.07` | `0.7131 / 0.7072` | `0.2630 (0.3187)` | `0.7084 (0.2346)` | `0.1155 / 76.52%` | `0.7534 / 0.7055` | `3.43%` (`1.33/1.03/14.45/0.36/0.00`) |
| `dis_ultrafast@1.0` | `0.82 / 0.94` | `7.55 / 7.35 / 8.20 / 8.80 / 11.01` | `0.7770 / 0.7456` | `0.4565 (0.4202)` | `0.7909 (0.4582)` | `0.0365 / 86.23%` | `0.8557 / 0.7117` | `4.13%` (`1.67/1.03/17.58/0.36/0.00`) |
| **`dis_ultrafast@0.5` (`fast_dis`)** | **`0.39 / 0.48`** | **`6.94 / 6.87 / 7.50 / 7.69 / 8.75`** | **`0.7906 / 0.7523`** | **`0.4651 (0.4130)`** | **`0.8040 (0.4398)`** | `0.0425 / 85.65%` | **`0.8417 / 0.6849`** | **`2.10%`** (`1.33/1.03/7.42/0.73/0.00`) |
| `dis_fast@0.5` | `0.60 / 0.66` | `6.99 / 6.91 / 7.44 / 7.62 / 9.01` | `0.7880 / 0.7488` | `0.4638 (0.4099)` | `0.8004 (0.4406)` | **`0.0313 / 87.20%`** | `0.8551 / 0.7071` | `2.97%` (`1.00/1.03/12.11/0.73/0.00`) |
| `dis_fast@1.0` | `1.62 / 1.82` | `8.29 / 8.14 / 9.03 / 9.11 / 9.92` | `0.7718 / 0.7399` | `0.4593 (0.4164)` | `0.7867 (0.4580)` | `0.0275 / 88.24%` | `0.8699 / 0.7338` | `3.66%` (`1.67/1.03/15.23/0.36/0.00`) |

### 2.2 Pure-CPU Unit Gate Results (`scripts/cred_d2_test.py` + `scripts/cred_d1_test.py`)

- `scripts/cred_d2_test.py`: **`7/7` PASS** (`fast_dis` `n=84` `P95=7.64–9.57 ms <= 10.0 ms`, `AUROC_g=0.7906 >= 0.71`, `Rec@FPR5=0.4651 >= 0.25`, `84` exact 10-column per-frame CSV rows; `mode='off'` `1.71 us/call` + `0` CSV rows; AST `max_fn_len = 123 <= 150`, `0` torch/CUDA/ROS imports).
- `scripts/cred_d1_test.py`: **`7/7` PASS** (all `CRED-D1` defaults bit-identical, `max_fn_len = 104 <= 150`).

---

## 3. Phase A Oxford-Spires `360 s` Track A Verification (`bd_r2`, `bdg_r2`)

All runs executed on identical Oxford `360 s @ 1.0x` causal replay (`seed=1`, `external_hw_lock` `100.0 W / 1455 MHz` + `6144 MiB` VRAM cap, `OMP=1 OPENBLAS=1`, private loopback `roscore`, `oxford_guard.py 480s/419s`, `b1_leak_watchdog.py`, zero post-replay offline training). Raw sources: `output/graduation/phase2_dbg/{bd_r2,bdg_r2}/eval_sched_b2/phase2_dbg_arm_summary.json`, `gpu_telemetry_summary.json`, `model/cred_d2_summary.json`, `cred_d2_log.csv`, and `output/graduation/phase2_dbg/tls_eval/tls_360s_phase_a_summary.json`.

### 3.1 NVS-128, Online $\Delta_{\mathrm{forget}}$, Throughput, VRAM & Live-SLAM `CRED` Latency

| Arm | `in23` PSNR mean/med (dB) | `in23` SSIM/LPIPS | `out105` PSNR mean/med (dB) | `all128` PSNR / SSIM / LPIPS | $\Delta_{\mathrm{forget}}$ (`n=216`) mean/med/P90 (dB) | `0`-replay | Iters (`eff`) / `N_term` | Med/P10 `iter/s` | VRAM `alloc/res` / `smi` (MiB) | `CRED` mean/P50/**P95** (ms) / CSV | R4 closed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `b0_r2` (`B0`) | `14.724/16.375` | `0.5945/0.5309` | `12.519/11.961` | `12.915 / 0.5802 / 0.5152` | `-1.546/-0.892/+2.841` | `51.85%` | `7,213 (7,189) / 613,056` | `16.30/13.86` | `— / 4689` | `off` | `True` |
| `b3a` (`B3a`) | `14.566/16.261` | `0.5742/0.5645` | `12.566/12.236` | `12.925 / 0.5626 / 0.5468` | `-1.397/-0.948/+2.920` | `2.31%` | `7,390 (7,365) / 593,098` | `15.70/13.66` | `1399/3530 / 4263` | `off` | `False`* |
| `bd` (`B3a+D2`) | `14.354/16.271` | `0.5688/0.5757` | `12.167/11.399` | `12.560 / 0.5485 / 0.5670` | `-1.261/-0.834/+1.984` | `3.24%` | `8,129 (8,101) / 619,784` | `17.30/14.26` | `1495/3846 / 4560` | `21.39/19.92/29.42` (`1`) | `True` |
| `bdg` (`B3a+D2+G2`) | `13.858/14.507` | `0.5688/0.5681` | `11.334/10.129` | `11.787 / 0.5555 / 0.5456` | `-1.152/-0.325/+1.699` | `5.56%` | `7,917 (7,890) / 571,080` | `16.20/14.24` | `1377/3408 / 4199` | `22.32/19.93/32.87` (`1`) | `False`* |
| **`bd_r2` (`B3a+D3`)** | **`14.583`**`/16.136` | **`0.5762/0.5635`** | **`12.593`**`/11.982` | **`12.950 / 0.5669 / 0.5452`** | **`-1.430`**`/-0.923/+2.943` | `2.78%` (`6/216`) | `7,953 (7,926) / 616,469` | **`16.80/14.26`** (`+7.0%`) | `1442/3542 / 4711` | `11.51/9.67/`**`16.15`** (`248`) | **`True`** |
| **`bdg_r2` (`B3a+D3+G3`)** | `14.199/15.483` | `0.5738/`**`0.5631`** | `12.018/11.302` | `12.410 / 0.5630 /` **`0.5391`** | `-1.341/-0.610/`**`+1.901`** | `3.70%` (`8/216`) | `7,573 (7,547) / 552,935` | `15.60/13.40` (`-0.6%`) | `1368/3396 / 4642` | `11.96/10.13/`**`17.41`** (`248`) | **`True`** |

*\*Pre-existing `GS-A5` non-RGB `:cloud:` shutdown-drain erratum on `b3a`/`bdg`. Both Phase A `CRED-D3` arms (`bd_r2`, `bdg_r2`) achieved **`ledger_closed=True` (`0` errors)**, **`0` leaks**, **`0` OOM**, and **`0` hard stops**.*

### 3.2 Pure-CPU 360 s TLS Surface Geometry (`tls_360s_phase_a_summary.json`, `248` cams, `32,674,489` TLS pts)

| Arm | `acc` mean / med / P95 (m) | `comp` mean / med / P95 (m) | `chamfer` (m) | `F1@0.05` | `F1@0.10` (`P / R`) | `vox_pts` | Manifest used |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `b0_r2_measured` (`B0` A0) | `0.3577 / 0.0714 / 2.2601` | `0.7859 / 0.1064 / 4.7061` | `0.5718` | `0.2869` | `0.5401` (`0.6186/0.4793`) | `4,419,351` | `gradient_roster.json` (closed) |
| `b3a` (`B3a` ref) | `0.4166 / 0.0980 / 2.6342` | `0.8752 / 0.1351 / 5.3036` | `0.6459` | `0.2109` | `0.4444` (`0.5075/0.3952`) | `4,430,092` | `gradient_roster_rgb_verified_nvs_only.json` |
| `bd` (`B3a+D2`) | `0.3635 / 0.0837 / 2.2253` | `0.8901 / 0.1334 / 5.3551` | `0.6268` | `0.2317` | `0.4699` (`0.5650/0.4022`) | `4,400,295` | `gradient_roster.json` (closed) |
| `bdg` (`B3a+D2+G2`) | `0.2944 / 0.0832 / 1.5045` | `0.8624 / 0.1320 / 5.3381` | `0.5784` | `0.2329` | `0.4720` (`0.5675/0.4040`) | `4,340,139` | `gradient_roster_rgb_verified_nvs_only.json` |
| **`bd_r2` (`B3a+D3`)** | `0.3924 / 0.0856 / 2.5534` (`-5.79%`) | `0.9102 / 0.1307 / 5.5668` (`+4.01%`) | `0.6513` (`+0.85%`) | `0.2296` (`+0.0187`) | **`0.4701`** (`+0.0258`, `0.5578/0.4063`) | `4,419,062` | **`gradient_roster.json` (closed)** |
| **`bdg_r2` (`B3a+D3+G3`)** | **`0.3540 / 0.0906 / 2.0270`** (`-15.02%`) | `0.8926 / 0.1345 / 5.3696` (`+2.00%`) | **`0.6233`** (`-3.49%`) | `0.2195` (`+0.0086`) | **`0.4561`** (`+0.0117`, `0.5367/0.3966`) | `4,389,734` | **`gradient_roster.json` (closed)** |

### 3.3 Per-Keyframe `cred_d2_log.csv` Telemetry Analysis (`248` Rows, `243` Timed LiDAR Frames)

| Per-Keyframe Statistic (`timed_rows = 243`) | `bd_r2` (`B3a+D3`, `floor=0.25`) | `bdg_r2` (`B3a+D3+G3`, `tau=0.55`) |
| --- | ---: | ---: |
| `total_rows` (`bootstrap` / `empty_depth_fallbacks`) | `248` (`1` / `4`; `98.38%` LiDAR) | `248` (`1` / `4`; `98.38%` LiDAR) |
| `flow_ms` (`mean / P50 / P95 / max`) | `0.77 / 0.63 / 1.17 / 18.58 ms` | `0.75 / 0.66 / 1.15 / 5.87 ms` |
| `total_ms` (`mean / P50 / P90 / P95 / max`) | `11.51 / 9.67 / 14.47 /` **`16.15`** `/ 182.66 ms` | `11.96 / 10.13 / 14.56 /` **`17.41`** `/ 128.00 ms` |
| `dt_prev_ms` (`min / mean / max`) | **`500.0 / 500.0 / 500.0 ms`** *(clamped from `1,428.6 ms`)* | **`500.0 / 500.0 / 500.0 ms`** *(clamped from `1,428.6 ms`)* |
| `frame_cred_c` (`timed mean / P10 / P50 / P90`) | `0.4435 / 0.1472 / 0.4911 / 0.6218` | `0.4447 / 0.1472 / 0.4934 / 0.6218` |
| `q_mean` (`timed mean / P10 / P50 / P90`) | `0.4436 / 0.1406 / 0.4934 / 0.6230` | `0.4449 / 0.1406 / 0.4939 / 0.6231` |
| `dyn_ratio / unc_ratio` (`timed mean`) | `0.4853 / 0.1394` | `0.4841 / 0.1388` |
| `odom_accepted / odom_rejected` | `0 / 0` (`causal_replay` bypasses ROS ATS) | `0 / 0` (`causal_replay` bypasses ROS ATS) |
| Module B `is_weights` (`min / mean / med / max`) | `0.320 / 0.9685 / 0.9440 / 2.500` | `0.333 / 0.9670 / 0.9413 / 2.500` |

**Key diagnostic insight from `cred_d2_log.csv`**: Because `CameraProvider` admits train keyframes at `0.7 Hz` (`1,428.6 ms` stride) and `SlamCredibilityAdapter` paired each admitted keyframe with the *previous admitted keyframe*, every single pair had `dt_prev_ms = 500.0 ms` (clamped) and wide-baseline motion, pulling Oxford static `q_mean` to `~0.445` (vs `0.842` on `33–81 ms` D02 pairs). With `--cred_d2_soft_floor 0.25`, `bd_r2` completely neutralized static photometric under-weighting (beating `B3a` on all NVS splits), while `bdg_r2`'s `tau_static_densify = 0.55` still sat slightly above `q_mean = 0.445`, explaining `terminal_N = 552,935` (`-6.8%` below `593,098` cap).

---

## 4. Launch Ledger (Including Cold-Start Attempt 1 Disclosure)

| # | UTC | Command / Arm | Touched CUDA | Outcome |
| --- | --- | --- | --- | --- |
| 1 | 2026-11-27 | Pure-CPU D02 5-preset optical-flow sweep (`OMP=1 OPENBLAS=1 CUDA_VISIBLE_DEVICES=""`) | no (`0 GPU`) | **PASS** — locked `fast_dis = dis_ultrafast@0.5` (`P95=7.69 ms`, `AUROC=0.7906`, `Rec@FPR5=0.4651`, stat-ped FP `2.10%`) |
| 2 | 2026-11-27 | `OMP=1 OPENBLAS=1 CUDA_VISIBLE_DEVICES="" python3 scripts/cred_d2_test.py && python3 scripts/cred_d1_test.py` | no (`0 GPU`) | **PASS** (`7/7` + `7/7`; `fast_dis P95=7.64–9.57 ms <= 10.0 ms`, `84` CSV rows) |
| 3 | 2026-11-27 | `train_phase2_dbg.sh --arm bd_r2` **attempt 1** (`output/graduation/phase2_dbg/bd_r2_attempt1_rc124/`) | yes (`1` GPU run) | **Timeout (`rc=124` at `479.91 s`, cold SMR HDD page cache)**; reached `359.996 s` watermark, `fast_dis P95=19.18 ms <= 20.0 ms`; archived untouched, not evaluated |
| 4 | 2026-11-27 | `train_phase2_dbg.sh --arm bd_r2` (page-cache warmed, `470.96 s` train + `42.22 s` eval) -> `output/graduation/phase2_dbg/bd_r2/` | yes (`1` GPU run) | **PASS (`0` hard stops, `0` leaks, `ledger_closed=True`)** — `P95=16.15 ms`, `in23=14.583 dB`, `all128=12.950 dB`, `16.80 iter/s`, `248` CSV rows |
| 5 | 2026-11-27 | `train_phase2_dbg.sh --arm bdg_r2` (`469.61 s` train + `25.33 s` eval) -> `output/graduation/phase2_dbg/bdg_r2/` | yes (`1` GPU run) | **PASS (`0` hard stops, `0` leaks, `ledger_closed=True`)** — `P95=17.41 ms`, `in23=14.199 dB`, `all128=12.410 dB`, `15.60 iter/s`, `248` CSV rows |
| 6 | 2026-11-27 | Pure-CPU `oxford_eval_geometry.py` (`360s_full_window`, `bd_r2` `170.91 s`, `bdg_r2` `121.22 s`) -> `output/graduation/phase2_dbg/tls_eval/` | no (`0 GPU`) | **PASS** — `bd_r2 F1@0.10=0.4701 / acc -5.79%`; `bdg_r2 F1@0.10=0.4561 / acc -15.02% / chamfer -3.49%` |

---

## 5. Truthful Boundaries & Remaining Requirements to Close `G15`

Per [cred_d3_prereg.md](cred_d3_prereg.md) §4, **`G15` remains `open`** (`CRED-D3` closes `D-E1`, `D-E2`, `D-E3` and clears Freeze Gate F1 on Oxford static sanity + pure-CPU D02):
1. **Track B unseen-category macro-F1** (`>= 0.60`) & **pixel-accurate known-pedestrian F1** (`>= 0.75`): **`not_measured`** (awaiting self-collected unknown-category sequences).
2. **Real ROS bag `odom_desawtooth > 0`**: **`not_measured`** (`0/0` under Oxford `--causal_replay_dir`).
3. **Stage 2 Track A M3DGR D01/D02 dynamic NVS / anti-ghosting (`>= 3` seeds)**: **`not_measured`** (`/media/zcyf/新加卷` unmounted / `Dynamic01.bag` absent).
4. **Optional Phase B improvement (from `cred_d2_log.csv` diagnosis)**: Cache the immediately preceding raw RGB frame (`dt ≈ 33–50 ms`) prior to `train_accept_min_interval_sec` decimation so online wide-baseline static `q_mean` matches D02 (`~0.84` instead of `~0.445`) when paired with Module G (`tau_static_densify = 0.55`).
