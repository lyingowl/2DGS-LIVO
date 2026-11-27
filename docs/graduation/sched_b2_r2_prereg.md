# SCHED-B2-R2 — Follow-Up 1-Factor Ablation Pre-registration

- **Experiment ID**: `SCHED-B2-R2` (Phase 2 GPU Integration Round 1 Follow-Up, mapped to [goal_tree.md](../../research/goal_tree.md) row `G14`, Module B / Innovation II)
- **Architect Landing Note**: [sched_b2_r2_landing.md](../arch/sched_b2_r2_landing.md)
- **Dossier**: [SCHED-B2-R2/meta.md](../../research/experiments/closed/SCHED-B2-R2/meta.md)
- **Upstream Pilot Baseline**: [sched_b2_report.md](sched_b2_report.md) · [sched_b2_review.md](sched_b2_review.md) (`b0_r2` & `b1_r2`)
- **Date (UTC)**: 2026-11-26
- **Status / Authorization**: **`running`** (user explicitly approved `"选择1"` on 2026-11-26).

---

## 1. Diagnosis & Hypothesis

In `SCHED-B2` Stage 1 (`b0_r2` vs `b1_r2`), `Arm B1 (sched_b2_a4)` cut evicted zero-replay from `51.85% -> 3.24%` and lifted terminal window `min_updates` `1 -> 6`, but primary `in23` NVS dipped `-0.273 dB` (`14.724 -> 14.451 dB`) and `early_third` $\mathrm{PSNR}_{\mathrm{final}}$ dropped (`20.026` vs `21.502 dB`). Two structural mechanisms were diagnosed on persisted `b0_r2`/`b1_r2` logs:
1. Unbounded saturation (`sat = 1 / (1 + replay_count / 4)`) evicted early trajectory anchors (`final_pool E/M/L = 2/6/24, min_uid = 35` vs `B0`'s `11/9/12, min_uid = 13`) before global `opacity_reset` at `iter = 4800`, starving early views of post-reset recovery (`201` vs `327` post-4800 early replays).
2. `--sched_b2_use_is_weights` (`w_is in [0.615, 1.761]`) amplified gradient variance on under-converged/noisy frames while down-weighting high-priority frames under Adam + 2DGS densification.

**Hypothesis**:
1. Turning IS loss weighting OFF (`B2a`) isolates the gradient-variance impact of `w_is` relative to `B1` (`b1_r2`).
2. Partitioning the fixed `capacity=32` pool into `anchor_slots=24` (pure spatial farthest-point retention, immune to saturation) + `8` rotating anti-starvation slots (`B2b`, IS OFF) preserves early spatial anchors through `iter=4800` opacity reset while keeping evicted zero-replay `< 5%` (`1.4%` in CPU trace replay), recovering `in23` NVS `>= B0` (`14.724 dB`) and improving mean $\Delta_{\mathrm{forget}}$.

---

## 2. Verified Local Input & Hardware Profile

Identical to [sched_b2_prereg.md](sched_b2_prereg.md) §2:
- Replay: `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay` (`10,468` manifest lines; `source_bag_run_id = 20261119T_oxf_ram_fix`)
- Split manifest: `output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json`
- Platform: Desktop RTX 3060 under active hardware lock (`100.0 W / 1455 MHz`) + `6144 MiB` process VRAM cap (`utils/gpu_laptop_emu.py`), `seed=1`, `360 s @ 1.0x`, `oxford_guard.py` (`work_sec=419`, `hard_sec=480`), `b1_leak_watchdog.py` (`0` leaks), zero post-replay offline training, TLS skipped in Stage 1.

---

## 3. Paired 1-Factor Arms (2 New GPU Runs vs Persisted `b0_r2` & `b1_r2`)

| Arm | Key Flags (`[SCHED-B2, experimental]` / `[SCHED-B2-R2, experimental]`) | Isolation Role |
| --- | --- | --- |
| **`Arm B0`** (persisted `b0_r2`) | `--sched_b2_mode off --history_replay_enabled --history_replay_capacity 32 --history_replay_probability 0.3` | Existing `baseline_b5` reference |
| **`Arm B1`** (persisted `b1_r2`) | `--sched_b2_mode three_tier --sched_b2_use_is_weights --sched_b2_u_floor 6 --sched_b2_p_replay_base 0.35 --sched_b2_anchor_slots 0` | Existing `sched_b2_a4` (IS ON, no anchor reserve) |
| **`Arm B2a (three_tier_no_is)`** *(NEW)* | `--sched_b2_mode three_tier --sched_b2_u_floor 6 --sched_b2_p_replay_base 0.35 --sched_b2_anchor_slots 0` | **1-factor IS OFF** vs `Arm B1` |
| **`Arm B2b (anchor24_rot8_no_is)`** *(NEW)* | `--sched_b2_mode three_tier --sched_b2_u_floor 6 --sched_b2_p_replay_base 0.35 --sched_b2_anchor_slots 24` | **1-factor `anchor_slots=24`** vs `Arm B2a` (and full comparison vs `Arm B0`) |

---

## 4. Pass Criteria & Errata Closure

1. **Anti-starvation & Floor**: Evicted zero-replay rate **`< 5%`** (cf. `51.85%` in `B0`); terminal window `min_updates >= 6`.
2. **Primary NVS (`DEC-014`)**: `in23` PSNR **`>= b0_r2 (14.724 dB)`** AND `out105` / `all128` **`>= b0_r2`** (`12.519` / `12.915 dB`), with zero post-replay offline training.
3. **Online Forgetting**: $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$ mean **`<= 1.5 dB`** and improved relative to `b1_r2 (-1.170 dB)` while retaining median & positive-forgetting gains over `b0_r2`.
4. **Safety, Speed & Errata Fixes**: `0` held-out leaks (`b1_leak_watchdog`), `0` OOM under `6144 MiB` cap, relative median `iter/s` drop `<= 15%` vs `b0_r2`, `torch_cuda_peaks_mib` & `r4/resource_peaks.json` persisted (fixing E1), and `selected` vs `effective` replay counts explicitly labeled (fixing E3).

---

## 5. Budget & Hard Stop Rules

- **Budget**: CPU parity pre-gate `<= 5 min` (`0 GPU`); GPU Stage 1 follow-up `2 × <= 480 s` train + `2 × <= 180 s` NVS eval (`<= 25 min` total wall clock).
- **Hard Stop Rules**:
  - Host `nvidia-smi` lock (`100.0 W / 1455 MHz`) unexpectedly inactive before GPU launch;
  - Any `b1_leak_watchdog > 0` leak violation;
  - Peak GPU VRAM `> 4.5 GB` or CUDA OOM;
  - Relative median `iter/s` drop **`> 15%`** vs `b0_r2`;
  - CPU unit/parity test failure or `code_metrics.py` violation (`train_slam.py > 7359`, `training() > 3109`, `scene/__init__.py != 2201`).
