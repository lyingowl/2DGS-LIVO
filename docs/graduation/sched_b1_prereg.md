# SCHED-B1 — Approved Pure-CPU Pre-registration

- **Experiment ID**: `SCHED-B1` (Phase 2 Round 1, mapped to [goal_tree.md](../../research/goal_tree.md) row `G14`, Module B / Innovation II)
- **Architect Landing**: [sched_b1_landing.md](../arch/sched_b1_landing.md)
- **Date (UTC)**: 2026-11-23
- **Resource & Isolation Contract**: Standalone module `utils/sched_budget.py` (`<= 150` lines/fn) + pure-CPU unit suite + pure-CPU offline 5-arm trace simulation (`<= 15 min`, `CUDA_VISIBLE_DEVICES=""`, **0 GPU, 0 ROS master, 0 core SLAM code changes**).

---

## 1. Research Questions

1. **Mathematical & algorithmic invariants**: Does the implemented scheduler ([sched_budget.py](../../utils/sched_budget.py)) strictly satisfy score normalization $S_i \in [0, 1]$ and monotonicity, simplex and unbiased importance-sampling weights ($\mathbb{E}_{q}[w_i^{\text{raw}} \ell_i] = \frac{1}{M}\sum_i \ell_i$), first-order historical gradient non-conflict ($\langle g', g_{\text{hist}} \rangle \ge 0$), bit-exact `legacy_b5` pool parity, and window starvation protection?
2. **Trace-driven fixed-budget scheduling gains (Oxford `OXF-FULL-B1-R4` & D01 `a6_qc`)**: Under the exact frozen admission/eviction stream and identical total optimization step count ($T = 9,657$ on Oxford; $T = 4,462$ on D01), to what extent does `ThreeTierBudgetScheduler` + `ForgettingAwareReplayPool` reduce (a) evicted zero-replay rate (`51.9%` / `112/216` rejected on offer in `DIAG-B`; `52.31%` / `113/216` actual zero-replay updates in `history_replay_log.csv`), (b) out-of-window `tail_gap_iters`, and (c) terminal-window starvation (`min_updates = 1` baseline), while keeping per-step CPU overhead negligible (`<< 1 ms/step`)?
3. **Calibrated forgetting surrogate**: Under an empirical forgetting-dynamics surrogate calibrated to `DIAG-B`'s decay slope, how much of the surrogate quality drop $\hat\Delta_{\mathrm{forget}}$ do forgetting-aware scheduling + clipped IS + first-order gradient projection mitigate?

---

## 2. Frozen Trace Inputs (Read-Only)

- **Oxford-Spires (`OXF-FULL-B1-R4`, `359.4 s`, `T = 9,657`, `248` train KFs, `128` held-out views)**:
  - `output/cross_dataset/oxford_spires/runs/20261122T_oxf_full_b1_r4/model/frame_lifecycle.csv`, `history_replay_log.csv`, `model/history_replay_summary.json`, `eval_b1/nvs_and_depth/per_image.csv`, `eval_b1/references_360s.json`
  - `output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/manifest.jsonl`
  - `output/cross_dataset/oxford_spires/eval/o2/manifest_official_cam0_128.json`
- **M3DGR D01 (`a6_qc`, `T = 4,462`, `82` train KFs, `40` `fixed40` held-out views)**:
  - `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/a6_qc/model/frame_lifecycle.csv`, `pair_live.jsonl`, `history_replay_log.csv`, `model/history_replay_summary.json`
  - `output/stage_sota/gs_a6/runs/Q_clean/results/q_clean/per_image.csv`, `output/graduation/p3/p3_fixed40_manifest.json`

---

## 3. Method Formulation (`utils/sched_budget.py`)

- **Normalized Priority Score**:
  $$\tilde F_{\text{gap},i} = \frac{\Delta \tau_i}{\Delta \tau_i + \tau_0}, \quad \tilde F_{\text{def},i} = \max\!\left(0, 1 - \frac{u_i}{u_{\text{target}}}\right), \quad \tilde F_i = w_{\text{gap}} \tilde F_{\text{gap},i} + (1 - w_{\text{gap}}) \tilde F_{\text{def},i}$$
  $$\tilde E_i = \frac{E_i}{E_i + E_{\text{ref}}}, \quad \tilde N_i = \frac{d_{\min}(i)}{d_{\min}(i) + d_0}, \quad S_i = \frac{C_i(\alpha \tilde F_i + \beta \tilde E_i + \gamma \tilde N_i)}{\tilde T_i + \varepsilon} \in [0, 1]$$
  with defaults $\tau_0 = 400.0$, $u_{\text{target}} = 20$, $w_{\text{gap}} = 0.65$, $E_0 = 0.02$, $d_0 = 0.5\text{ m}$, $\alpha = 0.50$, $\beta = 0.30$, $\gamma = 0.20$, $\varepsilon = 10^{-6}$.
- **Sampling Distribution & Clipped Importance Weights**:
  $$q_i = \frac{(S_i + \delta)^\eta}{\sum_{j=1}^M (S_j + \delta)^\eta}, \quad w_i^{\text{raw}} = \frac{1}{M q_i}, \quad w_i^{\text{IS}} = \text{clip}(w_i^{\text{raw}}, w_{\min}, w_{\max})$$
  with $\delta = 10^{-4}$, $w_{\min} = 0.25$, $w_{\max} = 2.5$.
- **Forgetting-Aware Eviction (`ForgettingAwareReplayPool`)**: Modulates nearest-neighbor pose redundancy with replay saturation penalty $1 / (1 + n_{\text{replay}}(k) / n_0)$ ($n_0 = 4.0$) and update deficit bonus $1 + \lambda_{\text{def}} \max(0, 1 - u_k / u_{\text{target}})$ so over-sampled redundant pool anchors rotate cleanly while unique trajectory coverage is retained.
- **Starvation-Guarded 3-Tier Budget (`ThreeTierBudgetScheduler`)**: Protects urgent newly admitted frames ($u_i < u_{\text{urgent}} = 2$) and window floor ($u_{\text{floor}} = 6$) by throttling replay probability $p_{\text{eff}}(t)$ when live window frames are starved.
- **First-Order Gradient Protection (`project_historical_gradient`)**: Projects $g_{\text{new}}$ onto the half-space $\langle g', g_{\text{hist}} \rangle \ge 0$ whenever $\langle g_{\text{new}}, g_{\text{hist}} \rangle < 0$.

---

## 4. 5 Ablation Arms (Same Iteration Budget `T`)

1. **`A1_WinUniform`**: Live sliding window ($W=32$) uniform random sampling ($p_{\text{replay}} = 0$).
2. **`A2_WinNewFirst_B2`**: Live sliding window + `N=1` new-frame priority + `UnderbudgetSelector(target=20)` ($p_{\text{replay}} = 0$).
3. **`A3_FixedReplay_B5`**: Production `GS-B5` baseline (`N=1` + uniform representative replay pool $K=32$, fixed $p=0.30$).
4. **`A4_SchedB1_ForgettingIS`**: `ThreeTierBudgetScheduler` + `ForgettingAwareReplayPool(K=32)` + priority $S_i$ + adaptive starvation guard + clipped IS weights $w_i^{\text{IS}}$.
5. **`A5_SchedB1_Full_GradProj`**: `A4` + `project_historical_gradient` on conflicting optimization steps.

---

## 5. Stop Rules, Budget & Epistemic Boundary

- **Stop rules**: Abort and report discrepancy if (i) `A3_FixedReplay_B5` fails bit-exact anchor reproduction of `RepresentativeReplayPool` on Oxford (`offers=216, replaced=72, rejected_new=112, 32/32 members`) or D01 (`offers=50, replaced=7, rejected_new=11, 32/32 members`), (ii) any function in `utils/sched_budget.py` exceeds `150` lines, or (iii) any core SLAM file changes.
- **CPU budget**: `<= 15 min` total wall clock (`0 GPU`).
- **Epistemic boundary**: Trace-derived iteration distributions, `zero_replay_frac`, `tail_gap_iters`, and `min_window_updates` are direct factual measurements under the frozen admission timeline; the multi-region quality-decay model outputs **calibrated surrogate $\hat\Delta_{\mathrm{forget}}$** (`surrogate_model` only). Real 2DGS online rendering PSNR / $\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ (`G14` online pass gate) remains **`not_measured`** until Phase 2 GPU round `SCHED-B2`.
