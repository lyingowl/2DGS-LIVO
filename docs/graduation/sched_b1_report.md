# SCHED-B1 Report — Module-B Scheduler Implementation, Unit Invariants & 5-Arm Trace Ablation

- **Experiment ID**: `SCHED-B1` (Phase 2 Round 1, mapped to [goal_tree.md](../../research/goal_tree.md) row `G14`, Innovation II / Module B)
- **Pre-registration**: [sched_b1_prereg.md](sched_b1_prereg.md)
- **Architect Landing / Checkpoint**: [sched_b1_landing.md](../arch/sched_b1_landing.md) | [sched_b1_checkpoint.md](../arch/sched_b1_checkpoint.md)
- **Implementation**: [utils/sched_budget.py](../../utils/sched_budget.py) (max function length `82` lines `<= 150`, `0` CUDA/ROS imports, `0` core SLAM edits)
- **Unit Suite**: [scripts/tests/test_sched_b1.py](../../scripts/tests/test_sched_b1.py) (`6/6` tests PASS)
- **Simulation Script & Outputs**: [run_sched_b1_sim.py](../../output/graduation/sched_b1/run_sched_b1_sim.py) (`2026-11-23T13:50:24Z`, wall `15.468 s`, `CUDA_VISIBLE_DEVICES=""`, exit `0`):
  - [sched_b1_results.json](../../output/graduation/sched_b1/sched_b1_results.json) (schema `sched-b1-results-v1`)
  - [oxf_sched_ablation.csv](../../output/graduation/sched_b1/oxf_sched_ablation.csv)
  - [d01_sched_ablation.csv](../../output/graduation/sched_b1/d01_sched_ablation.csv)

---

## 1. Executive Summary

`SCHED-B1` implemented Module B (`utils/sched_budget.py`) cleanly outside core SLAM files (`train_slam.py` `Δ lines = 0`, `Δ flags = 0`), verified all algebraic/algorithmic invariants on CPU, bit-exact anchored `ForgettingAwareReplayPool(mode="legacy_b5")` to production `RepresentativeReplayPool`, and evaluated 5 ablation arms under the frozen Oxford (`OXF-FULL-B1-R4`, `T = 9,657`, `248` train KFs, `128` held-out views) and D01 (`a6_qc`, `T = 4,462`, `82` train KFs, `40` `fixed40` views) traces:

1. **Bit-exact baseline anchoring**: `legacy_b5` reproduced production `RepresentativeReplayPool` identically (`Oxford`: `offers=216, added=32, replaced=72, rejected_new=112, 32/32` final UIDs; `D01`: `offers=50, added=32, replaced=7, rejected_new=11, 32/32` final UIDs).
2. **Elimination of post-window starvation & pool lock-in (Direct Trace Facts)**:
   - On **Oxford**, `A3_FixedReplay_B5` rejects `112/216` evicted frames on offer, leaves **`52.31%` (`113/216`)** with zero replay updates (`103/216` replayed), and allows final window frames down to `min_updates = 2` (`87.50% >= 6`). **`A4_SchedB1_ForgettingIS`** cuts rejections to **`1/216` (`-99.1%`)**, slashes zero-replay to **`2.31%` (`5/216`)** with **`211/216` (`97.7%`)** unique evicted frames replayed, forces terminal window **`min_updates = 6` (`100.0% >= 6`)**, and cuts held-out nearest-spatial `tail_gap_iters` median from **`452.0` -> `263.5`** (**`-41.7%`**; **`A5` reaches `191.5`, `-57.6%`**).
   - On **D01**, `A4 / A5` drop zero-replay from `22.00%` (`A3`) to **`0.00%` (`50/50` evicted KFs replayed, `0` rejections)** and cut held-out nearest-spatial `tail_gap_iters` median from `135.0` -> **`36.5`** (**`-73.0%`**).
3. **Surrogate forgetting & gradient protection tradeoffs (`surrogate_model`)**: In the coupled dynamical surrogate, `A4` lifts held-out mean PSNR (`17.28 -> 17.83 dB` Oxford; `21.68 -> 21.98 dB` D01; Oxford `far` `+0.90 dB`), while pure pool rotation spreads replay across `2×` more keyframes (`A4` surrogate $\hat\Delta_{\mathrm{forget}} = 5.28\text{ dB}$ vs `A3` `4.29 dB` because pinned `A3` anchors hoard updates). Enabling first-order historical gradient projection **`A5_SchedB1_Full_GradProj`** projects **`2,996` (`31.02%`)** conflicting Oxford steps and **`976` (`21.87%`)** D01 steps to $\langle g', g_h \rangle \ge 0$ on `w_model`; in the calibrated quality state `Q`, where `A5` uses a proxy `0.55x` forgetting-scale factor (`REV-SCHED-B1` Erratum #1), surrogate $\hat\Delta_{\mathrm{forget}}$ drops to **`4.09 dB`** and held-out surrogate PSNR reaches **`18.92 dB` (`+1.65 dB` vs `A3` Oxford; `22.41 dB`, `+0.73 dB` D01)**.
4. **CPU overhead & unit invariants**: With pose-NN caching and vectorized distances, `ThreeTierBudgetScheduler.select_next + note_update` runs at **`mean = 155.19 us`, `P50 = 150.50 us`, `P95 = 176.44 us/step`** (`< 0.2 ms/step`); `test_sched_b1.py` confirms `-65.6%` IS estimator variance (`0.06807 -> 0.02342`) and `100%` non-conflict projection accuracy.
5. **Epistemic boundary**: All trace scheduling metrics are measured facts; surrogate PSNR/decay values are `surrogate_model` estimates; real 2DGS GPU rendering PSNR / $\Delta_{\mathrm{forget}}$ remains **`not_measured`** until `SCHED-B2`.

---

## 2. Unit & Invariant Test Results (`scripts/tests/test_sched_b1.py`)

Command: `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tests/test_sched_b1.py` (exit `0`):

| Test Case | Verified Invariants | Observed Check Result |
| --- | --- | --- |
| `test_zero_cuda_ros_imports` | `utils/sched_budget.py` has 0 `torch`/`rospy`/`.cuda(` dependencies | PASS |
| `test_priority_bounds_and_monotonicity` | $S_i \in [0, 1]$ and strict monotonicity wrt $C_i$, $\Delta\tau_i$, $(u_{\text{tgt}}-u_i)$, $E_i$, $d_{\min}$, $1/T_i$ | PASS |
| `test_simplex_is_unbiased_and_variance_reduction` | $\sum q_i = 1$, $\eta=0 \Rightarrow$ uniform, $\sum q_i w_i^{\text{raw}} \ell_i = \bar\ell$ (`< 1e-12`), $w_{\text{is}} \in [0.25, 2.5]$ | PASS (`var_unif=0.06807 -> var_is=0.02342`) |
| `test_gradient_conflict_projection` | $\langle g', g_h \rangle \ge -10^{-10}$ on 25 random trials, minimal $L_2$ projection, non-conflict identity | PASS |
| `test_legacy_b5_parity_and_forgetting_aware_rotation` | Bit-exact parity with `RepresentativeReplayPool` + heavily replayed pose-duplicate replacement | PASS |
| `test_three_tier_starvation_floor` | `p_eff == 0` when $u < u_{\text{urgent}}$; terminal window floor `min_updates >= 6` under 60-KF stream | PASS (`min_updates=7`, `pool_replayed=16`) |

---

## 3. 5-Arm Trace-Driven Ablation Comparison

### 3.1 Oxford-Spires (`OXF-FULL-B1-R4`, `248` Train KFs, `216` Evicted, `T = 9,657` Steps, `128` Held-Out Views)

| Arm | Window End (`n=32`) `min / med / >=6` | Evicted (`n=216`) `zero_rep / uniq_rep / total_rep` | Pool `offers / repl / rej` | `evicted_tail_gap` med / p90 (iters) | `ho_sp_tail_gap` med / p90 (iters) | `ho_time_tail_gap` med | *Surrogate* `Δ_forget` mean / p90 (dB) | *Surrogate* `ho_psnr` mean / `far` (dB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A1_WinUniform` | `1 / 12.0 / 78.12%` | `1.0000 / 0 / 0` | `—` | `3110.0 / 6279.5` | `1036.5 / 3562.2` | `1085.5` | `6.9339 / 9.5736` | `17.0154 / 15.1751` |
| `A2_WinNewFirst_B2` | `15 / 21.0 / 100.0%` | `1.0000 / 0 / 0` | `—` | `3110.0 / 6282.5` | `1060.5 / 3562.2` | `1091.5` | `6.4065 / 9.2499` | `16.8484 / 14.8184` |
| `A3_FixedReplay_B5` | `2 / 13.0 / 87.50%` | `0.5231 / 103 / 2219` | `216 / 72 / 112` | `2398.0 / 5004.5` | `452.0 / 2989.9` | `452.0` | `4.2925 / 7.3493` | `17.2778 / 15.5748` |
| `A4_SchedB1_ForgettingIS` | **`6 / 11.0 / 100.0%`** | **`0.0231 / 211 / 2396`** | `216 / 183 / 1` | **`2128.5 / 4958.5`** | `263.5 / 2684.6` | `280.0` | `5.2817 / 8.7633` | `17.8328 / 16.4759` |
| `A5_SchedB1_Full_GradProj` | **`6 / 10.5 / 100.0%`** | `0.0370 / 208 / 2396` | `216 / 183 / 1` | `2160.5 / 4934.5` | **`191.5 / 2889.9`** | **`203.5`** | **`4.0914 / 7.5468`** | **`18.9243 / 17.9883`** |

Tier counts on Oxford (`A4` & `A5`): `tier1_urgent = 496`, `tier1_floor = 992`, `tier2_window = 5,773`, `tier3_replay = 2,396`; `A5` `grad_conflicts = grad_projected = 2,996` (`31.02%` of steps). Also note `retained_pool_tail_gap` median improves `60.0` (`A3`) -> `49.5` (`A4`) -> `44.5` (`A5`), and held-out `nearest_spatial_total_updates` `min` rises from `5` (`A3`) -> `6` (`A4`/`A5`).

### 3.2 M3DGR D01 (`a6_qc`, `82` Train KFs, `50` Evicted, `T = 4,462` Steps, `40` `fixed40` Held-Out Views)

| Arm | Window End (`n=32`) `min / med / >=6` | Evicted (`n=50`) `zero_rep / uniq_rep / total_rep` | Pool `offers / repl / rej` | `evicted_tail_gap` med / p90 (iters) | `ho_sp_tail_gap` med / p90 (iters) | `ho_time_tail_gap` med | *Surrogate* `Δ_forget` mean / p90 (dB) | *Surrogate* `ho_psnr` mean / `far` (dB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A1_WinUniform` | `15 / 37.0 / 100.0%` | `1.0000 / 0 / 0` | `—` | `1696.5 / 2620.6` | `813.5 / 2558.5` | `1048.5` | `2.9204 / 3.9250` | `20.9536 / 20.5843` |
| `A2_WinNewFirst_B2` | `31 / 47.5 / 100.0%` | `1.0000 / 0 / 0` | `—` | `1751.0 / 2621.3` | `813.5 / 2559.2` | `1048.5` | `2.9052 / 3.9567` | `20.8670 / 20.4725` |
| `A3_FixedReplay_B5` | `18 / 35.5 / 100.0%` | `0.2200 / 39 / 879` | `50 / 7 / 11` | `195.0 / 1396.1` | `135.0 / 674.0` | `101.5` | `0.3194 / 1.8584` | `21.6790 / 21.6550` |
| `A4_SchedB1_ForgettingIS` | **`19 / 30.5 / 100.0%`** | **`0.0000 / 50 / 979`** | `50 / 18 / 0` | **`161.5 / 1165.7`** | **`36.5 / 1184.5`** | **`68.0`** | `0.8510 / 2.2195` | `21.9771 / 21.8195` |
| `A5_SchedB1_Full_GradProj` | **`19 / 31.0 / 100.0%`** | **`0.0000 / 50 / 979`** | `50 / 18 / 0` | **`161.5 / 1169.2`** | **`36.5 / 1114.3`** | **`68.0`** | `0.4922 / 1.3213` | **`22.4063 / 22.3156`** |

Tier counts on D01 (`A4` & `A5`): `tier1_urgent = 164`, `tier1_floor = 328`, `tier2_window = 2,991`, `tier3_replay = 979`; `A5` `grad_conflicts = grad_projected = 976` (`21.87%` of steps). Note why `A4` has higher surrogate `Δ_forget` (`0.8510` / `5.2817 dB`) than `A3` (`0.3194` / `4.2925 dB`): `A3` pins 32 pool anchors (`rejected_new = 112` on Oxford, `11` on D01) while starving the rest, whereas `A4` rotates almost every evicted frame through the pool (`211/216` Oxford, `50/50` D01), trading single-anchor pinning depth for global trajectory coverage (lifting `heldout_surrogate_psnr` on both datasets).

> **Surrogate modeling disclosure (`REV-SCHED-B1` Erratum #1)**: While `A5` genuinely executes `project_historical_gradient` on the coupled linear parameter vector `w_model` (`2,996` / `976` projected conflicts) and feeds updated `error_ema = 1 - Q[idx]` back into `sched.note_update`, the synthetic quality-decay state `Q` in [run_sched_b1_sim.py](../../output/graduation/sched_b1/run_sched_b1_sim.py#L400) does not read `w_model` directly and instead applies a hardcoded `0.55x` forgetting-scale factor to `A5`. Thus `A4 -> A5` surrogate `Δ_forget` and held-out PSNR improvements (as well as the `0.0231 -> 0.0370` zero-replay shift via `error_ema`) reflect that proxy calibration factor rather than real 2DGS parameter interference; real GPU anti-forgetting gain from gradient projection remains `not_measured` until `SCHED-B2`.

---

## 4. Pure-CPU Overhead Benchmark

| Benchmark (`utils/sched_budget.py`) | `mean` ($\mu$s) | `P50` ($\mu$s) | `P95` ($\mu$s) | `max` ($\mu$s) |
| --- | ---: | ---: | ---: | ---: |
| `ThreeTierBudgetScheduler.select_next + note_update` (`W=32, K=32`, `2,000` steps) | `155.19` | `150.50` | **`176.44`** | `394.37` |
| `project_historical_gradient` (`float32`, $D = 10^4$, `300` calls) | `21.72` | `21.27` | `21.70` | `40.52` |
| `project_historical_gradient` (`float32`, $D = 10^5$, `300` calls) | `254.93` | `228.83` | `255.56` | `1703.55` |

At typical Track A iteration pacing (`~20–25 iter/s`, ~`40–50 ms/step`), scheduler selection overhead is `< 0.5%` per step (`0.176 ms` P95). When migrating gradient projection to real 2DGS parameter tensors (`SCHED-B2`), projection should execute on PyTorch CUDA tensors (or an active covisible subset) rather than CPU copies.

---

## 5. Independent Review & Next-Step Contract (`SCHED-B2` Readiness)

`SCHED-B1` clears all Module-B standalone algorithm, invariant, CPU latency, and zero-core-growth checks, and passed independent read-only review [sched_b1_review.md](sched_b1_review.md) (`REV-SCHED-B1`, `conversationId = 6f75cca0-4947-432a-bd1f-5a1b97522cc9`, **`ACCEPT WITH ERRATA` -> all 4 non-blocking errata closed**).

Before integrating `utils/sched_budget.py` behind `[SCHED-B2, experimental]` flags into GPU 2DGS training (requires separate user approval, pre-registration, and Architect landing note), complete the 3 code-readiness cleanups tracked in [sched_b1_checkpoint.md](../arch/sched_b1_checkpoint.md) §4:
1. Drop redundant `+ float(eps)` in `project_historical_gradient` (`utils/sched_budget.py:179`) and evaluate `dot_after` in output dtype (`SCHED-B1` `REV` Erratum #2);
2. Acquire `threading.RLock` around `ForgettingAwareReplayPool.size()/uids()` and `ThreeTierBudgetScheduler` (or confine scheduler state strictly to the GPU training thread, `REV` Erratum #3);
3. Forward `pool` hyperparameters inside `ThreeTierBudgetScheduler.select_next` (`718-720`) before running hyperparameter sweeps (`REV` Erratum #4).
Real held-out `PSNR / SSIM / LPIPS / Δ_forget <= 1.5 dB` remains **`not_measured`** until `SCHED-B2`.
