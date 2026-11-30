# STAGE2-M3DGR — Pre-registration: Live ROS M3DGR `Dynamic02` + `Occlusion01` Validation of Frozen Freeze Gate F1 (`B / D / G`)

- **Experiment ID**: `STAGE2-M3DGR` (Phase B — Stage 2 Live Dynamic & Occlusion Validation, mapped to [goal_tree.md](../../research/goal_tree.md) rows `G14`, `G15`, `G16`, `G4` / `G17` single-seed pilot)
- **Architect Landing Note**: [stage2_m3dgr_landing.md](../arch/stage2_m3dgr_landing.md)
- **Dossier**: [STAGE2-M3DGR/meta.md](../../research/experiments/closed/STAGE2-M3DGR/meta.md)
- **Frozen Phase A Reviews (`DEC-056`)**: [cred_d3_review.md](cred_d3_review.md) (`PASS — FREEZE`) · [dens_g3_review.md](dens_g3_review.md) (`CONDITIONAL PASS — FREEZE` w/ Conditions `C1` & `C2`)
- **Date (UTC)**: 2026-11-27
- **Status**: **`active`** (user-approved Phase B under `DEC-056`; `0` core SLAM edits; GPU execution held until pure-CPU harness dry-run `scripts/stage2_m3dgr_test.py` passes independent audit).

---

## 1. Research Questions & Hypotheses

1. **Q1 — Live ROS Dynamic Scene Robustness (`D02`, Zero Semantic Prior, `G15`)**: On live 1× ROS playback of M3DGR `Dynamic02` (`140 s`, moving pedestrians, zero YOLO / zero legacy dynamic masks), does frozen `CRED-D3` (`fast_dis = dis_ultrafast@0.5`, `--cred_d2_soft_floor 0.25`, `--cred_d2_odom_desawtooth`, `--cred_d2_loss_weight`) improve held-out `fixed40` outside-box static PSNR / strict background SSIM and inside-box ghost suppression over `d02_b0` while actively de-sawtoothing live `/aft_mapped_to_init` duplicate headers (`odom_rejected > 0`) and staying strictly within **`P95 <= 20.0 ms`**?
2. **Q2 — Anti-Forgetting Scheduling + Credibility Handoff (`D02` & `OCC01`, `G14` + `G15`)**: Under identical 140 s 1× causal budgets (zero post-replay offline training), does `B3a` (`three_tier` + IS weights + `anchor_slots=24`) and `B3a + CRED-D3` (`--cred_d2_feed_sched_b`) cut evicted zero-replay starvation (`< 5%`), lower online forgetting $\Delta_{\mathrm{forget}}$ (mean & P90 tail), and maintain or improve `fixed40` held-out NVS on both `D02` and `OCC01`?
3. **Q3 — `REV-DENS-G3` Condition `(C2)` Nominal-Stride Coupling Check (`D02` & `OCC01`, `G16` + `G17`)**: On live ~20 Hz M3DGR streams (contrasting with Oxford's `1.43 s` sparse stride that clamped `dt_prev_ms = 500.0 ms` and depressed `q_mean` to `0.445`), does frozen 3-module `B3a + CRED-D3 + DENS-G3` (`0.035 / 0.50 / 0.5`, `tau_static_densify = 0.55`, `module_d`) achieve nominal `q_mean`, healthy `terminal_N` cap utilization (`<= max_gaussians`), improved static/occlusion quality, and `P95 <= 20.0 ms` without retuning any Freeze Gate F1 parameter?

---

## 2. Frozen Datasets, Pose Chains & Hardware Contract

- **Platform & Emulation (identical across all 8 arms)**: Desktop RTX 3060 locked to Laptop RTX 3060 6 GB profile (`external_hw_lock` `100.0 W`, `1455 MHz` graphics cap, `torch.cuda.set_per_process_memory_fraction(0.5)` = `6144 MiB` hard cap via `utils/gpu_laptop_emu.py`), private loopback `roscore`, `seed = 1`, `140.0 s @ 1.0x` causal live ROS replay, **zero post-replay offline training** ([metrics_protocol.md §7](../metrics_protocol.md)), **zero YOLO / zero legacy dynamic masks**, **zero external `/media/` dependencies**.
- **M3DGR `Dynamic02` (`D02`)**:
  - Bag: `output/stage_sota/dyn_v1/replay/run/derived_dynamic02.bag` (`144.52 s`, `2,890` RGB, `2,891` odom w/ `214` dup headers, `5,781` clouds).
  - Manifests: `output/stage_sota/dyn_v1/input/{derived_bag_manifest.json,identity_split.json,fixed40_eval_manifest.json}` (`2,449` train / `350` test / `40` `fixed40`; **`pose_chain = imu_fastlivo`**, `320×240` `config/pinhole_m3dgr.yaml`).
  - Post-hoc evaluation boxes (strictly eval-only, never seen by training): `output/stage_sota/dyn_v1/final_eval/eval_boxes/fixed40_eval_boxes.json` (`20` boxed frames / `30` boxes + `20` empty frames).
- **M3DGR `Occlusion01` (`OCC01`)**:
  - Bag: `output/stage_sota/cross_c1/replay/run/derived_occlusion01.bag` (`141.99 s`, `2,840` RGB, `2,841` odom w/ `246` dup headers, `5,681` clouds).
  - Manifests: `output/stage_sota/cross_c1/input/{derived_bag_manifest.json,identity_split.json,fixed40_eval_manifest.json}` (`2,441` train / `349` test / `40` `fixed40`; **`pose_chain = lidar_legacy`**, `320×240` `config/pinhole_m3dgr.yaml`).

---

## 3. Exact 8 Paired Arms (Frozen Freeze Gate F1 Parameters, Zero Mid-Round Tuning)

Fixed module flag bundles:
- **`B0` (FIFO baseline)**: `--sched_b2_mode off --history_replay_enabled --history_replay_capacity 32 --history_replay_probability 0.3 --sched_b2_snapshot_every 1`
- **`B3a` (Module B frozen)**: `--sched_b2_mode three_tier --sched_b2_use_is_weights --sched_b2_u_floor 6 --sched_b2_p_replay_base 0.35 --sched_b2_anchor_slots 24 --history_replay_capacity 32 --sched_b2_snapshot_every 1`
- **`CRED-D3` (Module D frozen, `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`)**: `--cred_d2_mode fast_dis --cred_d2_odom_desawtooth --cred_d2_loss_weight --cred_d2_soft_floor 0.25 --cred_d2_log_csv <run>/cred_d2_log.csv` (plus `--cred_d2_feed_sched_b` whenever paired with `B3a`)
- **`DENS-G3` (Module G frozen)**: `--dens_g2_mode full --dens_g2_credibility_source module_d --dens_g2_e_tol_m 0.035 --dens_g2_r_max_m 0.50 --dens_g2_split_grad_ratio 0.5 --dens_g2_tau_static_densify 0.55 --dens_g2_quarantine_hits 2 --dens_g2_max_gaussians <cap>`

### 3.1 M3DGR `Dynamic02` (`D02` — 5 Arms, `pose_chain = imu_fastlivo`)

| # | Arm ID | Configuration | Fixed-`N` Cap | Primary Role |
| --- | --- | --- | --- | --- |
| 1 | **`d02_b0`** | `B0` (`CRED` off, `DENS` off) | none -> pins `N_D02_B0` | Clean FIFO + legacy replay baseline |
| 2 | **`d02_b3a`** | `B3a` (`CRED` off, `DENS` off) | none -> pins `N_D02_B3a` | Isolate Module B anti-forgetting on D02 |
| 3 | **`d02_d3`** | `B0` + `CRED-D3` (no `feed_sched_b`) | none | Isolate Module D dynamic credibility + odom desawtooth on D02 |
| 4 | **`d02_bd3`** | `B3a` + `CRED-D3` + `--cred_d2_feed_sched_b` | none | Measure `B + D` synergy (`C_i -> Module B` + soft loss weighting) |
| 5 | **`d02_bdg3`** | `B3a` + `CRED-D3` + `--cred_d2_feed_sched_b` + `DENS-G3` | `max_gaussians = N_D02_B3a` | Full 3-module `B+D+G` equal-`N` vs `d02_b3a` + Condition `(C2)` check |

### 3.2 M3DGR `Occlusion01` (`OCC01` — 3 Arms, `pose_chain = lidar_legacy`)

| # | Arm ID | Configuration | Fixed-`N` Cap | Primary Role |
| --- | --- | --- | --- | --- |
| 6 | **`occ_b0`** | `B0` (`CRED` off, `DENS` off) | none -> pins `N_OCC_B0` | Clean FIFO baseline on occlusion-heavy trajectory |
| 7 | **`occ_bd3`** | `B3a` + `CRED-D3` + `--cred_d2_feed_sched_b` | none | Measure `B + D` occlusion resilience & live odom desawtooth (`246` dup headers) |
| 8 | **`occ_bdg3`** | `B3a` + `CRED-D3` + `--cred_d2_feed_sched_b` + `DENS-G3` | `max_gaussians = N_OCC_B0` | Full 3-module `B+D+G` equal-`N` vs `occ_b0` + Condition `(C2)` check |

---

## 4. Metrics, Pass Criteria & Hard Stop Rules

### Primary & Diagnostic Metrics
1. **DEC-014 Held-Out NVS (`fixed40`, `n=40` on both `D02` and `OCC01`)**:
   - Full-image PSNR / SSIM / LPIPS (mean & median);
   - On `D02` additionally (auxiliary dynamic-dataset columns per DEC-014, from `fixed40_eval_boxes.json`): `outside_box_psnr`, `strict_bg_ssim`, and `inside_box_psnr`.
2. **Online Anti-Forgetting (`G14`)**:
   - $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$ (mean, median, P90), evicted zero-replay rate (`< 5%` on `B3a` arms), and terminal window `min_updates >= 6`.
3. **Live ROS Module D Verification (`G15`, Closing `REV-CRED-D3` `D3-E2`)**:
   - Live ROS ATS de-sawtoothing actively exercised: **`odom_accepted > 0` and `odom_rejected > 0`** on both `D02` (`214` dup headers) and `OCC01` (`246` dup headers);
   - Per-keyframe `cred_d2_log.csv` (`10` columns): live-SLAM concurrent **`P95 <= 20.0 ms`** (`0` waivers), `flow_ms`, `dt_prev_ms`, `q_mean` (both `timed` and `all` denominators reported explicitly), `dyn_ratio`, `C_i`.
4. **Condition `(C2)` Nominal-Stride Cap Audit (`REV-DENS-G3`, `G16`)**:
   - Verify `q_mean` vs `tau_static_densify = 0.55` (and `0.65` reference) and `terminal_N <= max_gaussians` cap utilization (`N_term / cap`) under M3DGR's ~20 Hz stream.
5. **Resource, Efficiency & Isolation**:
   - `0` held-out test leaks against `identity_split.json`;
   - `0` CUDA OOM, `torch_reserved <= 4.5 GB`, `nvidia-smi peak <= 6144 MiB`;
   - Median `iter/s` drop `<= 15%` vs paired baseline (`d02_b0` / `d02_b3a` / `occ_b0`).

### Hard Stop Rules
- Any test-frame leakage (`> 0` held-out frames entering training/replay/credibility);
- Any CUDA OOM or `torch_reserved > 4.5 GB`;
- Live-SLAM `cred_p95_ms > 20.0 ms` on any `CRED-D3` arm (halt and escalate to coordinator — zero silent waivers);
- Median `iter/s` drop `> 15%` vs paired baseline;
- Any failure of pure-CPU dry-run `scripts/stage2_m3dgr_test.py` before GPU 0 is touched.

---

## 5. Truthful Epistemic Boundaries (`A / B / C`)

- **Single-seed pilot scope (`seed = 1`)**: `STAGE2-M3DGR` provides the first real live-ROS dynamic & occlusion paired measurements of frozen `B/D/G`, but **cannot by itself close multi-seed goals**:
  - **`G4` / `G8`** (`>= 3`-seed dynamic paired CIs & DEC-014 3-seed `>= 22 dB` absolute line): remain **`open` (`not_measured` for 3 seeds)** until multi-seed expansion;
  - **`G15` Track B** (unseen non-pedestrian dynamic categories macro-F1 `>= 0.60`, pixel-accurate known-pedestrian F1 `>= 0.75`): remains **`open` (`not_measured`)** until Phase C self-collected sequences are captured & frozen;
  - **`G17`** (full 8-arm $2^3$ factorial across `>= 3` seeds on locked multi-dataset benchmark): remains **`open`**.
- **No external baseline over-claiming**: All comparisons are internal paired ablations (`B0` vs `B3a` / `D3` / `BD3` / `BDG3`) under identical live ROS 1× budget and 6 GB Laptop emulation.
