# SCHED-B2 — GPU Online Integration Pre-registration (Awaiting User Sign-Off)

- **Experiment ID**: `SCHED-B2` (Phase 2 GPU Integration Round 1, mapped to [goal_tree.md](../../research/goal_tree.md) row `G14`, Module B / Innovation II)
- **Architect Landing Note**: [sched_b2_landing.md](../arch/sched_b2_landing.md)
- **Dossier**: [SCHED-B2/meta.md](../../research/experiments/closed/SCHED-B2/meta.md)
- **Date (UTC)**: 2026-11-24
- **Status / Authorization Gate (`protocol.md` §2a)**: **`planned` — AWAITING USER GPU & CORE-EDIT AUTHORIZATION**. No core SLAM file (`train_slam.py`, etc.) has been edited and zero GPU runs have started.

---

## 1. Goal & Hypothesis

- **Goal (`G14`)**: Verify in real online causal 2DGS SLAM on RTX 3060 Laptop (6 GB, ROS 1× ~1× replay) whether credibility- and forgetting-aware three-tier budget scheduling (`ForgettingAwareReplayPool` + `ThreeTierBudgetScheduler` + optional clipped IS weights, [utils/sched_budget.py](../../utils/sched_budget.py)) reduces post-window forgetting $\Delta_{\mathrm{forget}}$ and eliminates evicted zero-replay starvation without degrading optimization throughput or leaking test frames.
- **Hypothesis**: Replacing `RepresentativeReplayPool(K=32, p=0.3)` with `ThreeTierBudgetScheduler` + `ForgettingAwareReplayPool(K=32, u_floor=6, p_replay_base=0.35)` and clipped IS weighting (`--sched_b2_use_is_weights`) cuts offline-calibrated `52.31%` evicted zero-replay to `< 5%` and reduces measured online $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$ on Oxford `360 s` to `<= 1.5 dB` (or `>= 0.8 dB` lower than paired `Arm B0`) while maintaining median `iter/s >= 20` and peak VRAM `<= 3.0 GB`.

---

## 2. Verified Local Input Dataset & Stage Separation

### Pilot Stage 1 — Oxford-Spires (`360 s @ 1.0x`, `seed=1`, matching `OXF-FULL-B1-R4`)
Verified present and readable locally before execution:
- **Replay directory (`10,468` manifest lines; `6,725` KFs / `3,743` clouds)**:
  `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay`
- **Split manifest**:
  `output/cross_dataset/oxford_spires/integration/inputs/official_cam0_split.json` (`in23` primary per DEC-014; `out105` forgetting generalization; `all128` summary)
- **Camera calibration & runtime contract**:
  `config/pinhole_oxford_320x240.yaml`, `--pose_chain imu_fastlivo`, `--window_size 32`, `--densification_interval 280`, `--opacity_reset_interval 4800`, `--size_prune_from_iter 4800`, `--gs_a6_arm Q_clean`, `--seed 1`, guarded by `oxford_guard.py` (`work_sec=419`, `hard_sec=480`) and `b1_leak_watchdog.py` (`0` held-out leakage tolerance).
- **No post-replay offline refinement**: online main metrics are evaluated strictly at terminal `360 s` without extra post-bag training (`docs/metrics_protocol.md` §7).

### Stage 2 Deferral Notice — M3DGR Dynamic01 (`D01`)
- Raw `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag` (`2.2G`) is present locally, whereas `output/s6_iso/derived_w1.bag`, `output/s6/tmr_preflight/pf1_current_bag/manifest.json`, and `output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json` reside on the unmounted external archive `/media/zcyf/新加卷`.
- Consequently, `SCHED-B2` Pilot **Stage 1** runs strictly on local Oxford-Spires; Stage 2 (D01) and 3-seed extension (`G8`) will be scheduled only after Stage 1 passes AND either `/media/zcyf/新加卷` is mounted or a manifest-pinned D01 replay is prepared under an approved Stage 2 addendum.

---

## 3. Pilot Stage 1 Paired Arms (2 GPU Runs, Identical Seed/Guard/Workcopy)

| Arm | Flags (`[SCHED-B2, experimental]`) | Purpose |
| --- | --- | --- |
| **`Arm B0 (baseline_b5)`** | `--sched_b2_mode off --history_replay_enabled --history_replay_capacity 32 --history_replay_probability 0.3` + leave-window snapshot hook | Reproduce `OXF-FULL-B1-R4` baseline (`K=32, p=0.3`) under identical adapter wrapper & record paired $\mathrm{PSNR}_{\mathrm{leave}}$ baseline |
| **`Arm B1 (sched_b2_a4)`** | `--sched_b2_mode three_tier --sched_b2_use_is_weights --sched_b2_u_floor 6 --sched_b2_p_replay_base 0.35` + leave-window snapshot hook | Evaluate `A4` (`ForgettingAwareReplayPool` + `ThreeTierBudgetScheduler` + clipped IS weights) in real GPU training; **`A5` gradient projection intentionally deferred** until `A4` wall-clock/VRAM/$\Delta_{\mathrm{forget}}$ are measured |

---

## 4. Metrics & Pass Criteria

1. **Primary NVS & Anti-Forgetting (`Track A / C`)**:
   - DEC-014 held-out `in23` (`out105` & `all128` reported alongside) PSNR / SSIM / LPIPS (`eval_b1` NVS + leave-window snapshots);
   - Measured online forgetting gap $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$: pass target **`<= 1.5 dB`** OR **`>= 0.8 dB` reduction vs paired `Arm B0`**, with zero post-replay offline training.
2. **Budget & Coverage**:
   - Evicted zero-replay rate **`< 5%`** (cf. `52.31%` in `B0` / `OXF-FULL-B1-R4`), live window terminal `min_updates >= u_floor` (when window settled >= `u_floor` steps).
3. **Efficiency, Resource & Isolation**:
   - Throughput median **`>= 20 iter/s`** (`P10 >= 15`);
   - Peak GPU VRAM **`<= 3.0 GB`** (RTX 3060 6 GB);
   - `b1_leak_watchdog`: **`0` held-out leakage events**;
   - CPU pre-gate: `--sched_b2_mode off` bit-identical to pre-wiring `RepresentativeReplayPool` / `BudgetAllocator` (`scripts/sched_b2_test.py`).

---

## 5. Resource Budget & Stop Rules

- **Budget**:
  1. CPU parity pre-gate: `<= 5 min` (`0 GPU`, `scripts/sched_b2_test.py` + dry-run wiring check).
  2. GPU Pilot Stage 1: `2 × <= 480 s` train guard + `2 × <= 180 s` NVS-only evaluation (`<= 25 min` total wall clock). Notice `~320 s` CPU cKDTree TLS geometry evaluation (`OXF-FULL-B1-SUPP`) is explicitly skipped in Stage 1 until NVS & $\Delta_{\mathrm{forget}}$ pass.
- **Hard Stop Rules**:
  - Any `b1_leak_watchdog` test-frame leakage violation (`> 0` leaks);
  - Peak GPU VRAM `> 4.5 GB` or CUDA OOM;
  - `Arm B1` median `iter/s` drops **`> 15%`** relative to `Arm B0`;
  - `--sched_b2_mode off` parity test fails on CPU before GPU launch.
- **Governance Rule (`protocol.md` §2a)**: **Execution stops after registering this prereg, landing note, and dossier. Zero edits to `train_slam.py` and zero GPU launches occur until explicit user approval.**
