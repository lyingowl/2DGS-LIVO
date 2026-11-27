# CRED-D2 Report — Module-D Core SLAM Integration, Oxford 360 s Static Sanity & 3-Module (`B+D+G`) Interoperability

- **Experiment ID**: `CRED-D2` (Phase 2 Integration Round 2, mapped to [goal_tree.md](../../research/goal_tree.md) row `G15`, Module D / Innovation I, Priority #2)
- **Pre-registration**: [cred_d2_prereg.md](cred_d2_prereg.md)
- **Architect Landing / Close Checkpoint**: [cred_d2_landing.md](../arch/cred_d2_landing.md) · [cred_d2_checkpoint.md](../arch/cred_d2_checkpoint.md)
- **Dossier**: [CRED-D2/meta.md](../../research/experiments/closed/CRED-D2/meta.md)
- **Upstream Completed Round**: [cred_d1_report.md](cred_d1_report.md) · [cred_d1_checkpoint.md](../arch/cred_d1_checkpoint.md)
- **Implementation & Unit Gate**: [cred_slam_adapter.py](../../utils/cred_slam_adapter.py) (`max_fn_len = 112 <= 150`, `0` `torch`/CUDA/ROS imports) · [cred_d2_test.py](../../scripts/cred_d2_test.py) (`6/6` PASS)
- **Date (UTC)**: 2026-11-26
- **Round Status & Goal Verdict**: **`closed_limited` on Track A Oxford static sanity & pre-GPU D02 CPU gate; `G15` remains `open`** (Track B unseen-category macro-F1, pixel-accurate known-pedestrian F1, and Track A M3DGR D01/D02 dynamic anti-ghosting remain **`not_measured`**).
- **Independent Review**: Pending formal `REV-CRED-D2` (`docs/graduation/cred_d2_review.md`).

---

## 1. Executive Summary (Strict Epistemic Separation: A / B / C)

Following user authorization of Phase 2 Option 1, Module D ([cred_dynamic.py](../../utils/cred_dynamic.py) wrapped by [cred_slam_adapter.py](../../utils/cred_slam_adapter.py)) was wired behind 6 default-OFF `[CRED-D2, experimental]` flags into `ros_bridge.py` (`+6` net lines), `scene/__init__.py` (`+9` net lines), and `train_slam.py` (`training()` net `-37` lines across joint Phase 2 wiring), validated on pure CPU (`6/6` PASS), and executed on the 6 GB Laptop-emulated RTX 3060 profile (`100.0 W / 1455 MHz` external hardware lock + `6144 MiB` per-process VRAM cap) on Oxford-Spires `360 s` causal replay (`seed=1`, `0` test leaks, `0` OOM, zero post-replay offline training) in two arms: **`bd` (`B3a + CRED-D2`)** and **`bdg` (`B3a + CRED-D2 + DENS-G2 module_d`)**.

1. **Category A — Measured Facts (Track A Oxford Static Sanity & 3-Module Interoperability)**:
   - **End-to-end stability & isolation**: Both `bd` (`ledger_closed=True`, `0` cloud errors) and `bdg` (`248/248` verified RGB cameras; pre-existing non-RGB `GS-A5` `:cloud:` shutdown-drain erratum in raw `gradient_roster.json`) completed `359.996 s` source watermark with **`0` held-out test leaks**, **`0` OOM**, and `torch` peak allocated VRAM `1494.8 MiB` (`bd`) / `1376.5 MiB` (`bdg`).
   - **Real LiDAR & cross-module handoff verified**: Across `248` accepted train keyframes (`1` bootstrap, `4` empty-depth fail-open fallbacks), `243/247` (`98.38%`) executed full pure-CPU sparse LiDAR credibility estimation (`q_hat` + `C_i`). Active `C_i -> Module B` handoff broadened `sched_b2` importance weights from `B3a`'s `[0.6302, 1.5444]` (mean `0.9980`) to `[0.2500, 2.5000]` (mean `0.9387` `bd`, `0.9385` `bdg`), cutting online forgetting tail $\Delta_{\mathrm{forget}}$ **P90** from **`+2.920 dB` (`B3a`) -> `+1.984 dB` (`bd`, `-0.936 dB`) -> `+1.699 dB` (`bdg`, `-1.221 dB`, best across all 6 arms)**.
   - **Throughput improved despite CPU credibility load**: Because `0.7 Hz` (`1,428 ms` period) credibility runs outside `_cameras_lock`, training median throughput rose from `15.70 iter/s` (`B3a`) to **`17.30 iter/s` (`bd`, `+10.2%`)** and **`16.20 iter/s` (`bdg`, `+3.2%`)**, with `8,129` (`bd`) and `7,917` (`bdg`) optimizer steps vs `7,390` (`B3a`).
   - **360 s TLS surface geometry improved strongly**: Paired against `B3a` (`acc=0.4166 m`, `chamfer=0.6459 m`, `F1@0.10=0.4444`), **`bd`** reduced mean surface accuracy error by **`-12.7%`** (`0.3635 m`) and lifted `F1@0.10` **`+0.0256`** (`0.4699`); **`bdg` (`B3a+D+G`, `571,080 <= 593,098` Gaussians)** reduced mean accuracy error by **`-29.3%`** (`0.2944 m`, P95 `2.6342 -> 1.5045 m` **`-42.9%`**), cut Chamfer **`-10.44%`** (`0.5784 m`), and raised `F1@0.10` **`+0.0276`** (`0.4720`), beating `B3a` on every TLS geometry metric with fewer Gaussians.
   - **Honest Static NVS Trade-off & Latency Erratum**:
     - On Oxford `in23` (DEC-014 primary held-out split, static scene), `bd` mean PSNR was `14.354 dB` (`-0.212 dB` vs `B3a` `14.566 dB`; exceeding the `<= 0.10 dB` prereg static non-regression tolerance on mean while median PSNR rose `16.261 -> 16.271 dB`, `+0.010 dB`), and `bdg` was `13.858 dB` (`-0.708 dB` mean, while `all128` LPIPS improved slightly `0.5468 -> 0.5456`).
     - **Hard-stop CPU latency miss under live SLAM concurrency**: While idle pinned 1-thread `320×240` D02 CPU P95 passed (`18.38 ms` in author `cred_d2_test.py`, `18.66 ms` in gate check `<= 20.0 ms`), live-SLAM GIL/CPU contention stretched P95 to **`29.42 ms` (`bd`, triggered hard stop)** and **`32.87 ms` (`bdg`, waived per coordinator `#58` solely to complete the 4-arm matrix)**.
2. **Category B — Hypotheses & Interpretation**:
   - The `-0.212 dB` `in23` mean dip alongside `-12.7%` TLS accuracy gain on `bd` (and `-29.3%` on `bdg`) suggests that soft `q_hat` weighting (`--cred_d2_soft_floor 0.05`) down-weights high-parallax / transient-lighting / foliage edge pixels across Oxford's `1.43 s` keyframe intervals, suppressing floating geometric outliers at the cost of slight photometric under-fitting on static foliage. Validating whether raising `soft_weight_floor` (e.g., `0.20–0.35`) or moving optical flow to half-resolution DIS (`160×120` -> `< 10 ms` P95) recovers both static NVS and `< 20 ms` live-SLAM P95 remains a hypothesis for follow-up.
3. **Category C — Unmeasured Targets (`not_measured`)**:
   - **Track B unseen-category macro-F1** (`>= 0.60` target, `>= +0.08` over class-agnostic baseline): **`not_measured`** (self-collected unknown-category sequences not yet captured).
   - **Track B pixel-accurate known-pedestrian F1** (`>= 0.75`) & pixel-level stationary-pedestrian FP `-30%` benchmark: **`not_measured`** (only D02 YOLO-box proxy evaluated in `CRED-D1`).
   - **Track A dynamic-scene NVS / anti-ghosting (`M3DGR D01/D02`, `>= 3` seeds)**: **`not_measured`** (`/media/zcyf/新加卷` unmounted and `Dynamic01.bag` absent on this host; Oxford-Spires has zero motion labels and is strictly a static-scene sanity check per [cred_d2_prereg.md](cred_d2_prereg.md) §2.2).

---

## 2. Pre-GPU CPU Gate & Core-Hook Parity (`scripts/cred_d2_test.py`)

Command: `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 CUDA_VISIBLE_DEVICES="" python3 scripts/cred_d2_test.py && OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 CUDA_VISIBLE_DEVICES="" python3 scripts/cred_d1_test.py` (exit `0`, `0` GPU):

| Suite / Test | Verified Contract | Measured Result |
| --- | --- | --- |
| `test_ast_zero_deps_and_core_hook_presence` | `0` `torch`/CUDA/ROS imports in `utils/cred_slam_adapter.py`; AST `max_fn_len <= 150`; `ros_bridge.py` (`cred_adapter=None`, `return_cpu_points=False`, `accept_odom_stamp`) & `scene/__init__.py` (`cred_adapter=None`, `not is_test_frame`, strictly outside `_cameras_lock`) | **PASS** (`max_fn_len = 112`) |
| `test_mode_off_exact_passthrough` | `mode='off'` returns `None`/`True`/`1.0`, zero `cv2` thread mutation, `< 0.1 ms/call` | **PASS** (`1.90 us/call`) |
| `test_core_hook_off_passthrough_and_train_only_isolation` | `None`/`off` never drop odom stamps; active mode drops `dt <= 25 ms` dual-branch odom; `is_test_frame=True` never enters `TemporalCredibilityMap` | **PASS** |
| `test_synthetic_sequence_contracts_and_module_b_handoff` | Pure-CPU LiDAR z-buffer, `q_hat` `(H, W)` float32 `[0, 1]`, `C_i` handoff into `ForgettingAwareReplayPool` + `ThreeTierBudgetScheduler`, empty/inf depth fail-open guard | **PASS** (`static_C=0.982`, `dyn_C=0.874`, `box_q=0.018`, `bg_q=0.982`) |
| `test_thread_safety_concurrent_calls` | 4-thread concurrent `RLock` stress (`24` calls, bounded `qhat_cache=16`) | **PASS** (`0` errors) |
| `test_real_d02_pinned_1thread_cpu_latency` | Real frozen `d02_eval_pairs.npz` (`320×240`, `n=84`, `cv2_threads=1`) `P95 <= 20.0 ms` | **PASS** (`mean=17.18 ms`, `P50=17.04 ms`, `P90=17.83 ms`, **`P95=18.38 ms`** [gate re-run `18.66 ms`], `max=19.41 ms`, `C_i_mean=0.7295`) |
| `scripts/cred_d1_test.py` | Upstream `utils/cred_dynamic.py` invariants (`J_d`, $\chi^2_2$, §4.2 bound, hysteresis) | **PASS** (`7/7`) |

---

## 3. Track A Oxford-Spires 360 s Static Sanity & `B+D+G` Interoperability Results

All arms ran on identical Oxford-Spires `360 s @ 1.0x` causal replay (`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay`, `official_cam0_split.json`, `seed=1`, `window_size=32`, private loopback `roscore`, `oxford_guard.py 480s/419s`, `b1_leak_watchdog.py`), Laptop RTX 3060 6 GB emulation (`external_hw_lock` `100.0 W / 1455 MHz` + `6144 MiB` cap), and pinned `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1` on `bd`/`bdg` via [train_phase2_dbg.sh](../../cross_dataset/oxford_spires/phase2_dbg/train_phase2_dbg.sh).

### 3.1 NVS-128, Online Forgetting ($\Delta_{\mathrm{forget}}$), Throughput & Resource Summary

Raw sources: `output/graduation/sched_b2/b0_r2/eval_sched_b2/sched_b2_eval_summary.json`, `output/graduation/sched_b2_r3/b3a/eval_sched_b2/sched_b2_eval_summary.json`, `output/graduation/phase2_dbg/{bd,bdg}/eval_sched_b2/phase2_dbg_arm_summary.json`, and `output/graduation/phase2_dbg/{bd,bdg}/gpu_telemetry_summary.json`.

| Arm | `in23` PSNR mean / med (dB) | `in23` SSIM / LPIPS | `out105` PSNR mean / med (dB) | `all128` PSNR / SSIM / LPIPS | $\Delta_{\mathrm{forget}}$ (`n=216`) mean / med / **P90** (dB) | Evicted `0`-replay | Iters (`eff`) / `terminal_N` | Median / P10 `iter/s` | VRAM `alloc/res` / `smi` (MiB) | Leaks / Ledger |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `b0_r2` (`B0` ref) | `14.724 / 16.375` | `0.5945 / 0.5309` | `12.519 / 11.961` | `12.915 / 0.5802 / 0.5152` | `-1.546 / -0.892 / +2.841` | `112/216` (`51.85%`) | `7,213 (7,189) / 613,056` | `16.30 / 13.86` | `— / 4689.0` | `0` / closed |
| `b3a` (`B3a` ref) | `14.566 / 16.261` | `0.5742 / 0.5645` | `12.566 / 12.236` | `12.925 / 0.5626 / 0.5468` | `-1.397 / -0.948 / +2.920` | `5/216` (`2.31%`) | `7,390 (7,365) / 593,098` | `15.70 / 13.66` | `1399.4/3530.0 / 4263.0` | `0` / `False`* |
| **`bd` (`B3a+D`)** | `14.354 /` **`16.271`** | `0.5688 / 0.5757` | `12.167 / 11.399` | `12.560 / 0.5485 / 0.5670` | `-1.261 / -0.834 /` **`+1.984`** | `7/216` (`3.24%`) | `8,129 (8,101) / 619,784` | **`17.30 / 14.26`** (`+10.2%`) | `1494.8/3846.0 / 4560.0` | `0` / **`True`** |
| **`bdg` (`B3a+D+G`)** | `13.858 / 14.507` | `0.5688 / 0.5681` | `11.334 / 10.129` | `11.787 / 0.5555 /` **`0.5456`** | `-1.152 / -0.325 /` **`+1.699`** | `12/216` (`5.56%`) | `7,917 (7,890) / 571,080` (`<=593k`) | **`16.20 / 14.24`** (`+3.2%`) | `1376.5/3408.0 / 4199.0` | `0` / `False`* |

*\*Pre-existing `GS-A5` non-RGB `:cloud:` shutdown-drain erratum (`3` integrity lines in raw `gradient_roster.json`; all `248/248` RGB cameras verified clean with `0` conflicts/leaks; raw `gradient_roster.json` preserved untouched). `bd` closed completely cleanly (`ledger_closed=True`, `0` errors).*

### 3.2 Post-GPU Pure-CPU 360 s TLS Surface Geometry (`360s_full_window`, `0.02 m` Voxel, `32,674,489` TLS Points)

Raw source: `output/graduation/phase2_dbg/tls_eval/tls_360s_summary.json` (`CUDA_VISIBLE_DEVICES=""`, official `oxford_eval_geometry.py`).

| Arm | Status | `acc` mean / med / P95 (m) | `comp` mean / med (m) | `chamfer` (m) | `F1@0.05` | `F1@0.10` (`P / R`) | `cams / vox_pts` | Manifest used |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `OXF-FULL-B1-SUPP` (prior ref) | measured | `0.3646 / 0.0637 / —` | `1.0271 / 0.1025` | `0.6959` | `0.3031` | `0.5699` (`0.6768/0.4921`) | `248 / 4,269,705` | `gradient_roster.json` |
| `b0_r2` (`B0`) | **`not_measured`** | `—` | `—` | `—` | `—` | `—` | `0` NPZs | depth export skipped in Stage 1 |
| `b3a` (`B3a` ref) | measured | `0.4166 / 0.0980 / 2.6342` | `0.8752 / 0.1351` | `0.6459` | `0.2109` | `0.4444` (`0.5075/0.3952`) | `248 / 4,430,092` | `gradient_roster_rgb_verified_nvs_only.json` |
| **`bd` (`B3a+D`)** | measured | `0.3635 / 0.0837 / 2.2253` (**`-12.7%`**) | `0.8901 / 0.1334` | `0.6268` (`-3.0%`) | `0.2317` | **`0.4699`** (`0.5650/0.4022`) | `248 / 4,400,295` | **`gradient_roster.json` (closed)** |
| **`bdg` (`B3a+D+G`)** | measured | **`0.2944 / 0.0832 / 1.5045`** (**`-29.3%`**) | **`0.8624 / 0.1320`** (`-1.5%`) | **`0.5784`** (**`-10.44%`**) | **`0.2329`** | **`0.4720`** (`0.5675/0.4040`) | `248 / 4,340,139` | `gradient_roster_rgb_verified_nvs_only.json` |

### 3.3 Module-D Telemetry, De-Sawtooth Path & `C_i` / `q_hat` Interoperability Audit

Raw sources: `output/graduation/phase2_dbg/{bd,bdg}/model/cred_d2_summary.json`, `output/graduation/phase2_dbg/{bd,bdg}/cred_d2_log.csv`, and `output/graduation/phase2_dbg/{bd,bdg}/eval_sched_b2/phase2_dbg_arm_summary.json`.

| Telemetry Metric | Idle D02 Pure-CPU (`cred_d2_test.py`) | Live SLAM `bd` (`B3a+D`) | Live SLAM `bdg` (`B3a+D+G`) |
| --- | ---: | ---: | ---: |
| Mode & thread pin (`cv2 / OMP / OPENBLAS`) | `fast_preset` (`1 / 1 / 1`) | `fast_preset` (`1 / 1 / 1`) | `fast_preset` (`1 / 1 / 1`) |
| `frames_processed` (`bootstrap` / `empty_depth_fallbacks`) | `84` (`0` / `0`) | `248` (`1` / `4`; `243/247 = 98.38%` LiDAR) | `248` (`1` / `4`; `243/247 = 98.38%` LiDAR) |
| `cred_cache_size` / `qhat_cache_size` (LRU cap `4096/64`) | `84 / 64` | `248 / 64` | `248 / 64` |
| `odom_accepted / odom_rejected` (`ros_bridge` ATS hook) | `3 / 2` (unit test) | `0 / 0` (`causal_replay` bypasses live ATS)* | `0 / 0` (`causal_replay` bypasses live ATS)* |
| CPU latency `mean / P50 / P90` (ms) | `17.18 / 17.04 / 17.83` | `21.39 / 19.92 / 23.91` | `22.32 / 19.93 / 29.41` |
| CPU latency **`P95` / `max`** (ms) (budget `<= 20.0 ms`) | **`18.38`** (`18.66` gate) / `19.41` (**PASS**) | **`29.42`** / `55.12` (**HARD-STOP ERRATUM**) | **`32.87`** / `99.12` (**WAIVED ERRATUM**) |
| Active `C_i -> Module B` IS weight range / mean / med | `N/A` | `[0.25, 2.50]` / `0.9387` / `0.8758` (`n=8,129`) | `[0.25, 2.50]` / `0.9385` / `0.8760` (`n=7,917`) |
| `q_hat -> Module G` (`dens_g2_credibility_source`) | `N/A` | `off` (`dens_g2_mode=off`) | `module_d` (`tau_static_densify=0.65`, `quarantine_hits=2`) |

*\*Disclosures*:
1. **Odom de-sawtooth path (`0 / 0` on Oxford replay)**: `--cred_d2_odom_desawtooth` was enabled on both `bd` and `bdg`, and its `ros_bridge.py` `_sync_callback_impl` gate is verified in `scripts/cred_d2_test.py`. Because Oxford `360 s` runs use `--causal_replay_dir` (`mode=causal_replay`, pre-paired keyframes bypassing ROS ATS `/aft_mapped_to_init`), the live ROS ATS counter remained `0/0`; real FAST-LIVO2 dual-branch de-sawtoothing will engage on live ROS / derived M3DGR D01/D02 bag replay.
2. **Per-frame `C_i` CSV granularity**: `cred_d2_log.csv` currently writes a 1-row run-level summary (`mode`, counters, latency quantiles) rather than per-keyframe `C_i` / dynamic-ratio rows; active non-uniform `C_i` propagation into Module B is independently evidenced by `sched_b2_adapter.is_weights` shifting from `B3a`'s `[0.630, 1.544]` (median `1.000`) to `[0.250, 2.500]` (median `0.876`) under identical `B3a` scheduler settings.

---

## 4. Honest Latency Erratum & Live-SLAM Concurrency Attribution

- **Finding**: Under isolated pure-CPU execution (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`, `cv2.setNumThreads(1)`), `SlamCredibilityAdapter(mode='fast_preset')` clears the Track B `<= 20.0 ms` P95 budget on `320×240` D02 frames (`18.38 ms` author run, `18.66 ms` gate verification; standalone `CRED-D1` `15.44 ms` / `15.16 ms`). Under full live-SLAM concurrency (`train_slam.py` GPU training loop + lock-free KD-tree/voxel dedup thread + `CameraProvider` ingest thread sharing Python's GIL and CPU cores), `P50` sits right at the `20 ms` line (`19.92 ms` `bd`, `19.93 ms` `bdg`), while **`P95` stretches to `29.42 ms` (`bd`) and `32.87 ms` (`bdg`)**, violating the preregistered `<= 20.0 ms` stop rule.
- **Operational impact**: Because admitted train keyframes arrive at `0.7 Hz` (`1,428.6 ms` minimum interval) and `process_keyframe` executes strictly outside `_cameras_lock` and `gaussians_lock`, `29.4–32.9 ms` represents only a **`~2.1%–2.3%` CPU duty cycle** on the ingest thread and caused **zero training slowdown** (`bd` ran `+10.2%` faster and `bdg` ran `+3.2%` faster than `B3a`).
- **Engineering follow-up (for next round, not modified mid-round)**: To clear `P95 <= 20.0 ms` even under live-SLAM GIL/CPU contention, replace `320×240` Farneback (`~8.9 ms` base) with `160×120` half-resolution DIS (`cv2.DISOpticalFlow_create(DISOPTICAL_FLOW_PRESET_ULTRAFAST)`) or downsampled Farneback + per-frame `C_i` CSV logging in a dedicated `CRED-D3` optimization round.

---

## 5. Launch Ledger (`CRED-D2` CPU Gate + Track A Oxford GPU + TLS)

| # | UTC | Arm / Command | Touched CUDA | Outcome |
| --- | --- | --- | --- | --- |
| 1 | 2026-11-26 | `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 CUDA_VISIBLE_DEVICES="" python3 scripts/cred_d2_test.py && python3 scripts/cred_d1_test.py` (pre-wiring + post-wiring CPU gate) | no (`0 GPU`) | **PASS** (`6/6` `cred_d2_test.py`, D02 `P95=18.38 ms` [gate `18.66 ms`] `<= 20.0 ms`; `7/7` `cred_d1_test.py`) |
| 2 | 2026-11-26 | `train_phase2_dbg.sh --arm bd` + `eval_sched_b2.py` (`output/graduation/phase2_dbg/bd/`, `100 W / 1455 MHz` lock + `6144 MiB` cap, `468.92 s` train + `23.82 s` eval) | yes (`1` GPU run) | **Completed with hard-stop erratum** (`cred_p95_ms=29.42 > 20.0 ms`; `0` leaks, `0` OOM, `ledger_closed=True`, `in23=14.354 dB`, `17.30 iter/s`) |
| 3 | 2026-11-26 | `train_phase2_dbg.sh --arm bdg` + `eval_sched_b2.py` (`output/graduation/phase2_dbg/bdg/`, `cred_p95_ms` waived per `#58`, `468.51 s` train + `23.96 s` eval) | yes (`1` GPU run) | **Completed with waived latency erratum** (`cred_p95_ms=32.87 > 20.0 ms`; `0` leaks, `0` OOM, `in23=13.858 dB`, `16.20 iter/s`, `terminal_N=571,080`) |
| 4 | 2026-11-26 | `CUDA_VISIBLE_DEVICES=""` `oxford_eval_geometry.py` (`360s_full_window`, `bd` `137.28 s` & `bdg` `84.01 s`, `output/graduation/phase2_dbg/tls_eval/`) | no (`0 GPU`) | **PASS** (`bd` `acc=0.3635 m / F1@0.10=0.4699`; `bdg` `acc=0.2944 m / chamfer=0.5784 m / F1@0.10=0.4720`) |

---

## 6. Epistemic Boundaries & Next-Step Requirements to Close `G15`

Per [cred_d2_prereg.md](cred_d2_prereg.md) §2 and [goal_tree.md](../../research/goal_tree.md) (`G15`), **`G15` remains `open`** until all three remaining evidence gaps are measured:
1. **Track B unseen-category dynamic generalization (`not_measured`)**: Capture and freeze `4–6` self-collected unseen non-pedestrian dynamic sequences (`300–500` pixel-annotated frames) to evaluate macro-F1 `>= 0.60` (`>= +0.08` vs strongest class-agnostic baseline) with `semantic_prior_strength = 0.0`.
2. **Track A M3DGR D01/D02 dynamic online mapping (`not_measured`)**: Mount `/media/zcyf/新加卷` (or regenerate manifest-pinned derived replay from `Dynamic01.bag` / `Dynamic02.bag`) to run paired `A0 (cred_off)` vs `A1 (cred_loss)` vs `A2 (cred+sched_b)` across `>= 3` seeds for real dynamic-region PSNR/SSIM and anti-ghosting metrics.
3. **Live-SLAM CPU latency & static-floor tuning**: Reduce live-SLAM concurrent `P95` from `29.4–32.9 ms` back to `<= 20.0 ms` (e.g., half-res DIS optical flow + per-frame `C_i` logging) and ablate `--cred_d2_soft_floor` so static-scene `in23` mean PSNR clears the `<= 0.10 dB` non-regression bar while preserving the `-12.7%` to `-29.3%` TLS surface accuracy gain.
