# Independent Scientific & Code-Health Review: `STAGE2-M3DGR` (`REV-STAGE2-M3DGR`)

- **Review ID**: `REV-STAGE2-M3DGR`
- **Target Round**: `STAGE2-M3DGR` (Phase B — Live 1× ROS M3DGR `Dynamic02` & `Occlusion01` Single-Seed Validation of Frozen Freeze Gate F1 `B / D / G`, Goals `G14`, `G15`, `G16`, supporting `G4` / `G17` pilot)
- **Reviewer**: Independent `@verifier` (strict read-only audit per [protocol.md](../../research/protocol.md); zero edits to authors' code, configs, reports, checkpoints, raw outputs, or global ledgers)
- **Review Date (UTC)**: 2026-11-28
- **Artifacts Audited**:
  - Pre-registration: [stage2_m3dgr_prereg.md](./stage2_m3dgr_prereg.md)
  - Architect Landing & Close Checkpoint: [stage2_m3dgr_landing.md](../arch/stage2_m3dgr_landing.md) · [stage2_m3dgr_checkpoint.md](../arch/stage2_m3dgr_checkpoint.md)
  - Experiment Report & Active Dossier: [stage2_m3dgr_report.md](./stage2_m3dgr_report.md) · [STAGE2-M3DGR/meta.md](../../research/experiments/closed/STAGE2-M3DGR/meta.md)
  - Harness & Backport Code: [run_stage2_m3dgr_arm.py](../../scripts/stage2_m3dgr/run_stage2_m3dgr_arm.py) · [eval_stage2_m3dgr.py](../../scripts/stage2_m3dgr/eval_stage2_m3dgr.py) · [stage2_m3dgr_test.py](../../scripts/stage2_m3dgr_test.py) · [source_identity.py](../../utils/source_identity.py)
  - Raw On-Disk Outputs: `output/graduation/stage2_m3dgr/{d02_b0,d02_b3a,d02_d3,d02_bd3,d02_bdg3,occ_b0,occ_bd3,occ_bdg3}`, `launch_ledger.jsonl`, and all 4 preserved failed attempts (`d02_b0_attempt1_schema_fail`, `d02_b0_attempt2_cold_cuda_4p26s`, `d02_b3a_attempt1_release_plan_race`, `d02_b3a_attempt2_cold_cuda_4p12s`)
- **Formal Review Verdict**: **`PASS`** *(with 4 documented non-blocking errata / `DEC-057` follow-up notes `S2-E1..S2-E4`; zero blocking report errors — cleared for immediate `DEC-057` closure)*

---

## 1. Executive Summary

All 8 live 1× ROS `STAGE2-M3DGR` arms (`d02_{b0,b3a,d3,bd3,bdg3}` and `occ_{b0,bd3,bdg3}`) and all 4 preserved preflight failure directories were independently audited directly from raw checkpoints (`terminal_*.pth`), raw flow/lifecycle logs (`r4/events.jsonl`, `model/frame_lifecycle.csv`), per-keyframe `cred_d2_log.csv`, `gpu_telemetry_summary.json`, `run_result.json`, `launch_ledger.jsonl`, and `stage2_m3dgr_arm_summary.json`.

- **100% Numeric & Safety Integrity**: Every headline metric, delta, cap check (`d02_bdg3`: `58,574 <= 64,046`; `occ_bdg3`: `37,906 <= 38,712`), hardware-lock value (`external_hw_lock 100.0 W`, `min=med=max=1455.0 MHz`, `6144 MiB` cap, `torch_reserved <= 1,496 MiB`), latency (`CRED-D3` `P95 = 11.46–15.99 ms <= 20.0 ms`, `0` waivers), and failed-attempt root cause in [stage2_m3dgr_report.md](./stage2_m3dgr_report.md) and [stage2_m3dgr_checkpoint.md](../arch/stage2_m3dgr_checkpoint.md) matches raw disk evidence verbatim.
- **Independent Raw Zero-Leak Audit**: Independently scanning raw `model/frame_lifecycle.csv` (`78–86` train keyframes/arm) AND raw `r4/events.jsonl` (`2,530–3,142` `optimizer_completed` events/arm) against all `350` (`D02`) and `349` (`OCC01`) frozen test identities (`derived_header_ns`, `source_ns`, `record_index`) confirmed **`0` held-out test leaks across all 8 arms**.
- **Scientific Picture (Honest & Unbiased)**:
  - On `OCC01` (`lidar_legacy`), frozen 3-module `occ_bdg3` delivers a decisive system win (**`30.2205 dB`**, `+2.3543 dB` vs `occ_b0`, `+1.6585 dB` vs `occ_bd3`, forgetting eliminated `1.9050 -> -0.0837 dB`, `-2.1%` fewer Gaussians, `+8.3%` faster `iter/s`, `-54.0%` peak reserved VRAM).
  - On `D02` (`imu_fastlivo`), `d02_d3` yields modest static/dynamic separation (`outside_box +0.0342 dB`, `inside_box -0.2562 dB`); `d02_bdg3` dominates `d02_b3a` on every metric (`+0.4336 dB` fixed40, `+0.5333 dB` outside_box, `+23.8%` `iter/s`, `-45.3%` reserved VRAM) and beats `d02_b0` on forgetting (`-37.6%`), throughput (`+15.1%`), and VRAM (`-54.4%`), while `d02_b0` retains `+0.3378 dB` higher whole-image PSNR (`16.0533` vs `15.7155 dB` at `74,135` vs `58,574` Gaussians).
- **Zero Code-Health Regression**: Zero core SLAM edits (`train_slam.py=7474 / training()=3072 / flags=256`), `diff -u utils/source_identity.py output/stage_sota/dyn_v1/source/repo/utils/source_identity.py` is empty (`0` bytes), `scripts/stage2_m3dgr_test.py` passes `4/4`, AST `max_fn_len <= 139 <= 150`, and `check_links.py` reports `0` new broken links.

---

## 2. Independent Code, Harness & Pre-GPU Gate Audit

| Check | Requirement | Independently Verified Result | Status |
|---|---|---|---|
| `python3 research/tools/code_metrics.py` | `0` edits to core SLAM files & flags (`7474 / 3072 / 256`) | `train_slam.py=7474` (`training()=3072`, `flags=256`), `ros_bridge.py=1325`, `replay_bridge.py=967`, `scene/__init__.py=2210`, `scene/gaussian_model.py=1515` (`_merge=158`), `gaussian_renderer/__init__.py=286`, `utils=47`, `scripts=388` (`+2` `<id>_*`) | **PASS** |
| `utils/source_identity.py` backport | Exact parity with audited `dyn_v1` `CROSS_SCHEMA` (`+33` lines) | `diff -u utils/source_identity.py output/stage_sota/dyn_v1/source/repo/utils/source_identity.py`: **empty (`0` bytes, `99` lines, AST `max_fn=29`)** | **PASS** |
| Harness hardening (`run_stage2_m3dgr_arm.py`) | `_wait_file` race fix & `_prewarm_and_exec_train_slam` scoped inside `6144 MiB` cap w/ `reset_peak_memory_stats()` | Verified `L349-357` (`_wait_file`) & `L513-533` (`_prewarm_and_exec_train_slam`: runs inside `gpu_laptop_emu --vram-limit-mib 6144`, 16-pt `distCUDA2` + `cross` warm, `empty_cache()` + `reset_peak_memory_stats()`, then `runpy.run_path(TRAIN_SCRIPT)` — `0` edits to `train_slam.py`) | **PASS** |
| AST max function length | `<= 150` lines/fn | `run_stage2_m3dgr_arm.py`: `132` (`run_live`); `eval_stage2_m3dgr.py`: `139` (`_eval_fixed40_and_forgetting`); `stage2_m3dgr_test.py`: `61`; `utils/source_identity.py`: `29` | **PASS** |
| Pure-CPU test suite | `CUDA_VISIBLE_DEVICES="" python3 scripts/stage2_m3dgr_test.py` | **PASSED `4/4`** (`8/8` dry-runs w/ frozen `DEC-056` flags, `0` legacy YOLO/dynamic masks, `D02`+`OCC01` `cross-c1` + `tmr-v2` parity, `0` `/media/` refs) | **PASS** |
| Link check (`check_links.py`) | `0` new broken links beyond 5 pre-existing `/media/zcyf/新加卷` archive refs | Verified clean (`new_broken=5` — only the 5 pre-existing unmounted archive links) | **PASS** |

---

## 3. Independently Recomputed 8-Arm Verification Tables

All numbers below were independently recomputed from raw `terminal_*.pth`, `model/frame_lifecycle.csv`, `r4/events.jsonl`, `cred_d2_log.csv`, `eval_stage2_m3dgr/forgetting_per_frame.csv`, `gpu_telemetry_summary.json`, `run_result.json`, and `stage2_m3dgr_arm_summary.json`.

### 3.1 M3DGR `Dynamic02` (`D02`, `imu_fastlivo`) — Deltas vs `d02_b0` and `d02_b3a`

| Arm | `N_pth` (`cap`) / `it_pth` | Ind. Leaks (`fl` / `r4`) | `fixed40` PSNR (`Δ vs b0` / `Δ vs b3a`) | `outside_box` PSNR (`Δ vs b0`) | `inside_box` PSNR (`Δ vs b0`) | $\Delta_{\mathrm{forget}}$ mean / P90 (`n`, `0`-rep) | `iter/s` med (`drop`) | `torch_res` / `nvsmi_pk` (MiB) | `cred P95` (ms) / `q_timed (all)` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`d02_b0`** | `74,135` (`—`) / `2,757` | `0` (`83` / `2,748`) | `16.0533` (`ref` / `+0.7714`) | `16.8604` (`ref`) | `12.7214` (`ref`) | `1.7669 / 3.6140` (`51`, `9.80%`) | `17.2` (`ref`) | `1,478 / 2,501` | — |
| **`d02_b3a`** | `64,046` (`—`) / `2,538` | `0` (`82` / `2,530`) | `15.2819` (`-0.7714` / `ref`) | `16.0530` (`-0.8074`) | `12.1130` (`-0.6084`) | `1.2388 / 2.5287` (`50`, `0.00%`) | `16.0` (`-6.98%`) | `1,232 / 2,230` | — |
| **`d02_d3`** | `71,213` (`—`) / `2,744` | `0` (`78` / `2,735`) | `16.0272` (`-0.0261` / `+0.7453`) | **`16.8946`** (`+0.0342`) | `12.4652` (`-0.2562`) | `1.8370 / 3.7199` (`46`, `4.35%`) | `17.4` (`+1.16%`) | `1,422 / 2,542` | `15.99` / `0.1259 (0.1371)` |
| **`d02_bd3`** | `61,230` (`—`) / `2,798` | `0` (`78` / `2,789`) | `15.3307` (`-0.7226` / `+0.0488`) | `16.1178` (`-0.7426`) | `11.9891` (`-0.7323`) | **`1.0678`** `/ 3.0682` (`46`, `8.70%`) | `17.6` (`+2.33%`) | `1,496 / 2,538` | `11.67` / `0.1259 (0.1371)` |
| **`d02_bdg3`** | **`58,574`** (`<=64,046`, `91.5%`) / `3,153` | `0` (`78` / `3,142`) | `15.7155` (`-0.3378` / **`+0.4336`**) | `16.5863` (`-0.2741` / **`+0.5333`**) | `12.3272` (`-0.3942`) | `1.1023 / 3.1314` (`46`, `2.17%`) | **`19.8`** (`+15.12%`) | **`674 / 1,692`** | `12.69` / `0.1259 (0.1371)` |

### 3.2 M3DGR `Occlusion01` (`OCC01`, `lidar_legacy`) — Deltas vs `occ_b0`

| Arm | `N_pth` (`cap`) / `it_pth` | Ind. Leaks (`fl` / `r4`) | `fixed40` PSNR (`Δ vs b0`) | SSIM / LPIPS | $\Delta_{\mathrm{forget}}$ mean / med / P90 (`n`, `0`-rep) | `iter/s` med (`Δ vs b0`) | `torch_res` / `nvsmi_pk` (MiB) | `cred P95` (ms) / `q_timed (all)` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`occ_b0`** | `38,712` (`—`) / `2,834` | `0` (`86` / `2,824`) | `27.8662` (`ref`) | `0.8501 / 0.3653` | `1.9050 / 1.9910 / 5.4140` (`54`, `11.11%`) | `18.1` (`ref`) | `1,316 / 2,182` | — |
| **`occ_bd3`** | `40,940` (`—`) / `3,032` | `0` (`85` / `3,022`) | `28.5620` (`+0.6958`) | `0.8508 / 0.3592` | `0.4906 / 0.5513 / 4.6559` (`53`, `0.00%`) | `19.2` (`+6.08%`) | `1,246 / 2,331` | `12.20` / `0.0767 (0.0876)` |
| **`occ_bdg3`** | **`37,906`** (`<=38,712`, `97.9%`) / `3,148` | `0` (`85` / `3,137`) | **`30.2205`** (**`+2.3543`**) | **`0.8585 / 0.3533`** | **`-0.0837 / -0.0714 / 2.5364`** (`53`, `3.77%`) | **`19.6`** (`+8.29%`) | **`606 / 1,728`** | `11.46` / `0.0767 (0.0876)` |

### 3.3 Hardware Lock & Preserved Failed Attempts Audit

- **Hardware lock across all 8 passing arms**: `active_throttle_mode = "external_hw_lock"`, `power_limit_w = 100.0 W`, `min = median = max_graphics_clock_mhz = 1455.0 MHz`, `hard_stops = []`, `missing_bag_frames = 0`, `train_rc = 0`, `publisher_rc = 0`.
- **All 4 failed attempts preserved & accounted for in `launch_ledger.jsonl` (`24` lines = `12` launches × start/finished)**:
  1. `d02_b0_attempt1_schema_fail` (`24.61 s`, `train_rc=1`): `ValueError: unsupported source identity schema` -> resolved by audited 33-line `utils/source_identity.py` backport.
  2. `d02_b0_attempt2_cold_cuda_4p26s` (`25.99 s`, `train_rc=1`): `recv clock preflight failed` (`4.261 s > 4.000 s`).
  3. `d02_b3a_attempt1_release_plan_race` (`60.79 s`, `train_rc=1`): `cannot read --tmr_release_plan` (`FileNotFoundError`) -> resolved by `_wait_file`.
  4. `d02_b3a_attempt2_cold_cuda_4p12s` (`27.77 s`, `train_rc=1`): `recv clock preflight failed` (`4.125 s > 4.000 s`) -> resolved by `_prewarm_and_exec_train_slam`.

---

## 4. Concrete Errata & `DEC-057` Follow-Up Notes (Non-Blocking)

1. **Erratum `S2-E1` (Mechanism of `1,399 / 1,399` and `1,401 / 1,389` Odom Rejections — ATS `20 Hz RGB × 10 Hz Odom` Pairing)**:
   - Independently verified in `ros_bridge.py:698` and `utils/cred_slam_adapter.py:314-324`: `accept_odom_stamp()` gates inside `_sync_callback_impl()` *after* ROS `ApproximateTimeSynchronizer` pairs `~20 Hz` `/rgb_img` with `~10 Hz` `/aft_mapped_to_init` unique timestamps. Consequently, `~50%` of ATS callbacks (`1,399 / 2,798` on `D02`; `1,389 / 2,790` on `OCC01`) share an already-seen odom stamp — encompassing both the `214`/`246` raw bag duplicate odom headers **and** the ~`1,185`/`1,143` second-RGB-frame ATS pairings per 10 Hz odom scan.
   - As a direct side effect, `CRED-D3` arms admitted `78` train keyframes (`46` evicted) on `D02` vs `83`/`82` (`51`/`50` evicted) on `d02_b0`/`d02_b3a` (and `85` vs `86` on `OCC01`). In thesis Ch.4/Ch.6, describe `1,399`/`1,389` precisely as *"non-monotonic / repeated odom-stamp ATS callbacks rejected"* rather than implying all `1,399` were raw bag duplicate headers.
2. **Erratum `S2-E2` (`d02_bd3` Evicted Zero-Replay Rate `8.70% > 5.0%` & `D02` Replay-vs-Recency Balance)**:
   - While 4 of 5 `B3a` arms cleared `< 5.0%` evicted zero-replay (`d02_b3a 0.00%`, `d02_bdg3 2.17%`, `occ_bd3 0.00%`, `occ_bdg3 3.77%`), `d02_bd3` recorded `4/46 = 8.70%` (`> 5.0%` prereg bar) and `d02_b3a`/`d02_bd3` trailed `d02_b0` on whole-image PSNR (`-0.771 / -0.723 dB`) because `p_replay_base=0.35` lowered `psnr_leave_mean` (`17.22–17.24` vs `18.52 dB`) on the short `140 s` dynamic run. Honestly disclosed in [stage2_m3dgr_report.md](./stage2_m3dgr_report.md) §2.1 & §5.
3. **Erratum `S2-E3` (`Condition C2` — `0.7 Hz` Keyframe Acceptance Clamped `dt_prev_ms = 500.0 ms` on `100%` of Timed Frames)**:
   - Verified directly from `cred_d2_log.csv`: `dt_prev_ms == 500.0 ms` on `77/77` (`D02`) and `84/84` (`OCC01`) non-bootstrap frames (`q_mean = 0.1259 / 0.0767`, `dyn_ratio = 86.3% / 92.8%`). Although `soft_floor = 0.25` and `tau_static_densify = 0.55` still allowed `91.5% / 97.9%` cap utilization and `+2.354 dB` on `OCC01`, **decoupling Module D's optical-flow reference frame cadence (`5–10 Hz`) from `CameraProvider`'s `0.7 Hz` training acceptance** is the top priority architectural follow-up before multi-seed Phase C/D scaling.
4. **Erratum `S2-E4` (Prewarm Rollout Order Across Attempt 3 of `d02_b0` vs Arms 2–8)**:
   - `d02_b0` succeeded on attempt 3 prior to `_prewarm_and_exec_train_slam`, while arms 2–8 (`d02_b3a` through `occ_bdg3`) ran with `_prewarm_and_exec_train_slam` + `_wait_file`. Because prewarm runs only a 16-pt kernel load prior to ROS subscribe and immediately calls `torch.cuda.empty_cache()` + `torch.cuda.reset_peak_memory_stats()`, it introduces zero optimization or VRAM-peak bias.

---

## 5. Epistemic Boundary Audit & Closure Recommendation

- **Protocol Separation (`PASS`)**: [stage2_m3dgr_report.md](./stage2_m3dgr_report.md) §1 strictly separates Stage 2 from Phase A Oxford `W1` and historical legacy `dyn_v1`/`cross_c1` runs (no pooled numbers, no conflated hardware locks or legacy dynamic masks).
- **Open Goals Preserved Truthfully (`PASS`)**: Because `STAGE2-M3DGR` is a single-seed (`seed = 1`) pilot on pedestrian-only / occlusion M3DGR bags without TLS ground truth, **`G4`**, **`G8`** (`>= 3` seeds), **`G14`**, **`G15`** (Track B unseen non-pedestrian categories), **`G16`**, and **`G17`** (full $2^3 \times 3$ seeds) all accurately remain **`open`**.
- **Closure Decision**: **No report corrections are required before `DEC-057` closure.** Record `S2-E1..S2-E4` in `DEC-057` and `research/experiments/closed/STAGE2-M3DGR/meta.md` when `@gpu-emu` executes global ledger closure.
