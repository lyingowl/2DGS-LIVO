# SCHED-B2-R2 — Stage 1 Paired 1-Factor Ablation Report

- **Experiment ID**: `SCHED-B2-R2` (Goal [goal_tree.md](../../research/goal_tree.md) row `G14` / Module B — Innovation II)
- **Pre-registration**: [sched_b2_r2_prereg.md](sched_b2_r2_prereg.md)
- **Architect Landing / Close Checkpoint**: [sched_b2_r2_landing.md](../arch/sched_b2_r2_landing.md) · [sched_b2_r2_checkpoint.md](../arch/sched_b2_r2_checkpoint.md)
- **Dossier**: [SCHED-B2-R2/meta.md](../../research/experiments/closed/SCHED-B2-R2/meta.md)
- **Upstream Pilot Baseline**: [sched_b2_report.md](sched_b2_report.md) · [sched_b2_review.md](sched_b2_review.md) (`b0_r2`, `b1_r2`)
- **Date (UTC)**: 2026-11-26
- **Headline Verdict (`seed=1`, Oxford-Spires `360 s`)**: **Mechanism, anti-starvation, forgetting-tail reduction, and E1/E3 telemetry fixes PASSED; prereg `in23 >= B0` NVS target NOT MET (`G14` stays open)**.
  - **1-factor IS OFF (`B2a` vs `B1`)** disproved the hypothesis that IS weighting caused the `in23` dip: `B2a` scored `in23 = 14.413 dB` (`-0.038 dB` vs `B1`) and *lost* `-0.237 dB` on `out105` (`12.397` vs `12.634 dB` in `B1`), showing clipped IS weighting actually aided `out105`/`all128` generalization.
  - **1-factor `anchor_slots=24` (`B2b` vs `B2a`)** verified our spatial-anchor hypothesis structurally and on forgetting tails: restored `final_pool min_uid = 13` (`E/M/L = 10/5/17` vs `1/6/25` in `B2a`), boosted post-`4800` opacity-reset early replays `178 -> 267`, cut evicted zero-replay to **`1.85%` (`4/216`)** (best of all 4 arms), reduced severe forgetting (`> 1.5 dB`) to **`16.2%`** and P90 $\Delta_{\mathrm{forget}}$ to **`+2.445 dB`** (best of all 4 arms), improved mean $\Delta_{\mathrm{forget}}$ (`-1.170 -> -1.235 -> -1.297 dB`), and lifted `in23` over `B2a`/`B1` (`14.522 dB`, median `16.010 dB`, SSIM `0.5734`). However, `B2b` remained `-0.202 dB` below `B0` (`14.724 dB`) on `in23` and `-0.278 dB` below `B0` on `out105` (`12.241` vs `12.519 dB`).

---

## 1. Epistemic Separation (Tracks A / B / C)

| Track | Scope in This Report | Status |
| --- | --- | --- |
| **Track A (Online Causal GPU, 6 GB Laptop Emulation)** | Paired 360 s Oxford-Spires causal replay (`seed=1`) under user-locked `100.0 W / 1455 MHz` desktop RTX 3060 + `6144 MiB` VRAM cap; zero post-replay offline training; official NVS-128 (`in23` primary per DEC-014, `out105`, `all128`) and online `PSNR_leave -> PSNR_final` (`216/216` evicted frames). | **Measured (`B2a`, `B2b`, 1 seed)** |
| **Track B (Pure-CPU Pre-Gate / Offline Parity)** | [scripts/tests/test_sched_b1.py](../../scripts/tests/test_sched_b1.py) (`7/7` PASS), [scripts/sched_b2_test.py](../../scripts/sched_b2_test.py) (`6/6` PASS), `build_sched_b2_workcopy.py --check`, `code_metrics.py`, `prepare_sched_b2.py` (`cuda_initialized=false`). | **PASS (0 CUDA)** |
| **Track C (Mechanism, Budget & Telemetry)** | Dual-subpool `anchor_slots=24 / rot=8` composition, post-4800 recovery counts, evicted zero-replay, `min_updates`, `b1_leak_watchdog`, `fps_log.csv`, 1 Hz GPU clock/power/VRAM + persisted `torch_cuda_peaks_mib` (fixing E1), `selected` vs `effective` replay labels (fixing E3). | **Measured** |
| **Explicitly `not_measured`** | Stage 1 TLS geometry (`~320 s`, skipped per prereg); Stage 2 M3DGR `D01` (`/media/zcyf/新加卷` unmounted); 3-seed variance (`G8`); `A5` historical gradient projection; combined `anchor_slots=24 + IS ON` arm. | **`not_measured`** |

---

## 2. Exact Commands & Laptop-GPU Emulation Configuration

- **Hardware Lock & Emulation**: Desktop RTX 3060 under active `100.0 W / 1455.0 MHz` lock + `utils/gpu_laptop_emu.py --vram-limit-mib 6144 --no-hw-lock` (`fraction=0.5`, `effective_allocator_limit_mib=6018.125`). 1 Hz telemetry confirmed `active_throttle_mode="external_hw_lock"`, `power_limit_w=100.0 W`, `median = max graphics_clock_mhz = 1455.0 MHz` on both `B2a` and `B2b`, with `torch_cuda_peaks_mib` cleanly persisted in `gpu_telemetry_summary.json` and `sched_b2_eval_summary.json`.
- **Commands**:
  ```bash
  PYTHONPATH=/opt/ros/noetic/lib/python3/dist-packages:. CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/tests/test_sched_b1.py
  CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/sched_b2_test.py
  python3 cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py --write
  python3 cross_dataset/oxford_spires/sched_b2/build_sched_b2_workcopy.py --check
  python3 research/tools/code_metrics.py
  /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py --arm b2a --run-id 20261126T_sched_b2_r2_b2a_r2 --run-dir /dev/shm/sched_b2_r2_run/b2a
  /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/prepare_sched_b2.py --arm b2b --run-id 20261126T_sched_b2_r2_b2b --run-dir /dev/shm/sched_b2_r2_run/b2b
  bash cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh --arm b2a --run-id 20261126T_sched_b2_r2_b2a_r2 --run-dir /dev/shm/sched_b2_r2_run/b2a
  /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py --run-dir /dev/shm/sched_b2_r2_run/b2a --arm b2a
  bash cross_dataset/oxford_spires/sched_b2/train_sched_b2.sh --arm b2b --run-id 20261126T_sched_b2_r2_b2b --run-dir /dev/shm/sched_b2_r2_run/b2b
  /home/zcyf/anaconda3/envs/surfel_splatting/bin/python cross_dataset/oxford_spires/sched_b2/eval_sched_b2.py --run-dir /dev/shm/sched_b2_r2_run/b2b --arm b2b
  ```

---

## 3. Launch Ledger

| # | UTC | Target / Arm | Touched CUDA | Outcome | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | 2026-11-26T10:44Z | CPU gates + `prepare_sched_b2.py` (`b2a`, `b2b`) | No (`0 GPU`) | **PASS** | `test_sched_b1.py` 7/7, `sched_b2_test.py` 6/6, `code_metrics.py` clean (`train_slam=7345, training()=3100, flags=242`). |
| 2 | 2026-11-26T10:45Z | `b2a` attempt 1 (`20261126T_sched_b2_r2_b2a`) | No (0.15s) | **FAILED (`exit 1`)** | `AttributeError: __enter__` in `utils/gpu_laptop_emu.py` (`_collect_torch_cuda_peaks_mib` misplaced inside class indentation). Fixed & verified via `sched_b2_gpu_profile_check.py`; failed dir preserved at `output/graduation/sched_b2_r2/b2a_attempt1_emu_bug/`. |
| 3 | 2026-11-26T10:47Z | **Arm B2a (`20261126T_sched_b2_r2_b2a_r2`)** | Yes (`473.45 s`) | **PASS (`exit 0`)** | `consumed=359.996 s`, `7,842` iters (`7,815` eff), `0` leaks, `216/216` snapshots; `eval_sched_b2.py` `23.58 s` (`0` MD5 mismatches). Pre-existing `GS-A5` cloud-drain `integrity=invalid (3)` disclosed below. |
| 4 | 2026-11-26T10:56Z | **Arm B2b (`20261126T_sched_b2_r2_b2b`)** | Yes (`470.60 s`) | **PASS (`exit 0`)** | `consumed=359.996 s`, `7,494` iters (`7,469` eff), `0` leaks, `216/216` snapshots; `eval_sched_b2.py` `30.07 s` (`0` MD5 mismatches). Pre-existing `GS-A5` cloud-drain `integrity=invalid (3)` disclosed below. |

---

## 4. Four-Arm Quantitative Comparison (`B0` vs `B1` vs `B2a` vs `B2b`)

All 4 arms ran identically on `seed=1`, Oxford `360 s @ 1.0x`, hardware-locked `100.0 W / 1455.0 MHz` + `6144 MiB` cap, zero post-replay offline training (`B0`/`B1` persisted from `SCHED-B2`).

### 4.1 Mechanism, Pool Structure & Efficiency (Track C)

| Metric | `B0 (baseline_b5)` | `B1 (a4, IS ON)` | `B2a (no IS, anc=0)` | `B2b (no IS, anc=24)` |
| --- | ---: | ---: | ---: | ---: |
| Total iters / eff opt steps | `7,213` / `7,189` | **`7,884` / `7,857`** | `7,842` / `7,815` | `7,494` / `7,469` |
| Evicted zero-replay (`n=216`) | `112` (`51.85%`) | `7` (`3.24%`) | `7` (`3.24%`) | **`4` (`1.85%`)** |
| Terminal window `min / p10 / med` | `1 / 2.1 / 7.5` | `6 / 6.1 / 9.0` | `6 / 6.0 / 9.0` | **`6 / 7.0 / 10.0`** |
| Final 32-slot pool `min_uid` / `E/M/L` | `13` / `11/9/12` | `35` / `2/6/24` | `34` / `1/6/25` | **`13` / `10/5/17`** |
| Post-`4800` reset replays `E/M/L` | `327 / 277 / 102` | `201 / 495 / 256` | `178 / 504 / 267` | **`267 / 349 / 215`** |
| `fps_log` med / P10 / mean (`iter/s`) | `16.30 / 13.86 / 17.17` | `16.30 / 13.46 / 18.77` | `16.30 / 14.06 / 18.67` | `15.20 / 13.20 / 17.84` |
| `nvidia-smi` VRAM med / peak (`MiB`) | `2631.5 / 4689.0` | **`2517.0 / 4071.0`** | `2668.0 / 4240.0` | `2872.5 / 4294.0` |
| `torch_cuda_peaks_mib` alloc / res | `unverified_in_r4` | `unverified_in_r4` | `1455.7 / 3450.0` | **`1390.7`** / `3484.0` |
| `b1_leak_watchdog` leaks | `0` | `0` | `0` | `0` |

### 4.2 Official Held-Out NVS-128 & Online $\Delta_{\mathrm{forget}}$ (Track A/C)

| Metric | `B0 (baseline_b5)` | `B1 (a4, IS ON)` | `B2a (no IS, anc=0)` | `B2b (no IS, anc=24)` |
| --- | ---: | ---: | ---: | ---: |
| **`in23` PSNR mean / med (dB)** | **`14.724` / `16.375`** | `14.451` / `15.461` | `14.413` / `15.360` | `14.522` / `16.010` |
| **`in23` strict SSIM / LPIPS ↓** | **`0.5945` / `0.5309`** | `0.5558` / `0.5657` | `0.5565` / `0.5637` | `0.5734` / `0.5627` |
| **`out105` PSNR mean (dB)** | `12.519` | **`12.634`** | `12.397` | `12.241` |
| **`out105` strict SSIM / LPIPS ↓** | **`0.5771` / `0.5117`** | `0.5628` / `0.5430` | `0.5549` / `0.5524` | `0.5585` / `0.5386` |
| **`all128` PSNR mean / med (dB)** | `12.915` / `12.450` | **`12.960` / `12.723`** | `12.759` / `12.421` | `12.651` / `12.514` |
| $\Delta_{\mathrm{forget}}$ mean / med (dB) ↓ | **`-1.546`** / `-0.892` | `-1.170` / **`-1.053`** | `-1.235` / `-0.981` | `-1.297` / `-0.851` |
| $\Delta_{\mathrm{forget}}$ P90 (dB) ↓ | `+2.841` | `+3.556` | `+2.977` | **`+2.445`** |
| Positive / Severe (`>1.5 dB`) forgetting | `26.4%` / `18.1%` | **`22.2%`** / `17.1%` | `25.0%` / `17.1%` | **`22.2%` / `16.2%`** |
| `PSNR_final` `E/M/L` thirds (dB) | `21.50 / 17.54 / 14.89` | `20.03 / 17.31 / 15.50` | `20.14 / 17.34 / 15.27` | `20.60 / 16.91 / 14.85` |

---

## 5. Errata & Next-Step Analysis

1. **Errata E1 & E3 Closure**:
   - `E1`: Both `B2a` and `B2b` persisted exact PyTorch CUDA allocator peaks (`torch_cuda_peaks_mib` inside `gpu_telemetry_summary.json` and `sched_b2_eval_summary.json`). `r4/resource_peaks.json` stayed empty (`events_sampled=0`) because `r4/events.jsonl` does not log `torch_alloc_mb` keys, which is harmless since `gpu_laptop_emu.py` now records the true end-of-process PyTorch peaks directly.
   - `E3`: `forgetting_per_frame.csv` now explicitly adds `replays_after_leave_selected` (`selected` counts `1,905` for `B2a` and `1,802` for `B2b`), while `sched_b2_adapter` explicitly distinguishes `replay_updates_effective_total` (`1,898` and `1,796`).
2. **Pre-Existing `GS-A5` Cloud-Drain Erratum (`B2a` & `B2b`)**:
   - Identical to `B1`, `r4/integrity_service.json` logged 3 non-RGB cloud shutdown-drain errors (`integrity.status="invalid"`) on both `B2a` and `B2b`, leaving raw `gradient_roster.json` with `ledger_closed=false` while all RGB gradient steps (`7,815/7,815` on `B2a`, `7,469/7,469` on `B2b`, `248` unique cameras, `0` missing/conflicts/chain errors/leaks) passed cleanly and produced the identical `official_to_online` Sim3 (`scale=10.496032`, `n=13`).
3. **Why `G14` Remains Open & Candidate `SCHED-B2-R3` / Parallel Priority Decision**:
   - `B2b` (`anchor24_rot8_no_is`) cut zero-replay to `1.85%`, cut severe forgetting to `16.2%`, and lifted `in23` over `B2a`/`B1`, yet remained `-0.202 dB` below `B0` (`14.522` vs `14.724 dB`) and `-0.278 dB` on `out105` (`12.241` vs `12.519 dB`).
   - Meanwhile, **`B1` (with IS ON)** actually won `out105` (`12.634 dB`) and `all128` (`12.960 dB`), and `B2b` spent `1,494` forced Tier-1 steps (`20%` of total) on `u_floor=6` while losing `-388` effective optimizer steps (`-390` total iterations) vs `B1`. Testing `anchor24_rot8 + IS ON` (`u_floor=4`) or integrating **Module D (`CRED-D2`)** / **Module G (`DENS-G2`)** (notice absolute Oxford `14.7 dB` is dominated by dynamic/missing-geometry/representation errors rather than scheduling alone!) is the clean scientific next step for planner/user prioritization.

---

## 6. Persisted Artifacts

- Failed non-CUDA 0.15s attempt: `output/graduation/sched_b2_r2/b2a_attempt1_emu_bug/`
- Arm B2a: `output/graduation/sched_b2_r2/b2a/` (`eval_sched_b2/sched_b2_eval_summary.json`, `gpu_telemetry_summary.json`, `terminal_checkpoint/terminal_007842.pth`)
- Arm B2b: `output/graduation/sched_b2_r2/b2b/` (`eval_sched_b2/sched_b2_eval_summary.json`, `gpu_telemetry_summary.json`, `terminal_checkpoint/terminal_007494.pth`)
- Code: [utils/sched_budget.py](../../utils/sched_budget.py), [utils/sched_slam_adapter.py](../../utils/sched_slam_adapter.py), [utils/gpu_laptop_emu.py](../../utils/gpu_laptop_emu.py), [train_slam.py](../../train_slam.py), [scripts/sched_b2_test.py](../../scripts/sched_b2_test.py), [cross_dataset/oxford_spires/sched_b2/](../../cross_dataset/oxford_spires/sched_b2/).
