# Independent Review — REV-SCHED-B1

- **Experiment ID**: `SCHED-B1` (Phase 2 Round 1, mapped to [goal_tree.md](../../research/goal_tree.md) row `G14`, Innovation II / Module B)
- **Reviewer**: AGY Independent Read-Only `research` Subagent (`Role`: `Independent Reviewer SCHED-B1`, `conversationId`: `6f75cca0-4947-432a-bd1f-5a1b97522cc9`, `2026-11-23 UTC`)
- **Pre-registration**: [sched_b1_prereg.md](sched_b1_prereg.md)
- **Report Audited**: [sched_b1_report.md](sched_b1_report.md)
- **Architect Landing / Checkpoint**: [sched_b1_landing.md](../arch/sched_b1_landing.md) | [sched_b1_checkpoint.md](../arch/sched_b1_checkpoint.md)
- **Implementation & Artifacts**: [utils/sched_budget.py](../../utils/sched_budget.py), [scripts/tests/test_sched_b1.py](../../scripts/tests/test_sched_b1.py), [run_sched_b1_sim.py](../../output/graduation/sched_b1/run_sched_b1_sim.py), [sched_b1_results.json](../../output/graduation/sched_b1/sched_b1_results.json), [oxf_sched_ablation.csv](../../output/graduation/sched_b1/oxf_sched_ablation.csv), [d01_sched_ablation.csv](../../output/graduation/sched_b1/d01_sched_ablation.csv)
- **Verdict**: **`ACCEPT WITH ERRATA`** (0 blocking defects; all 4 non-blocking errata / `SCHED-B2` readiness notes documented and closed across `sched_b1_report.md`, `sched_b1_checkpoint.md`, `sched_b1_landing.md`, and `sched_b1_prereg.md`)

---

## 1. Independent Verification Summary

The independent read-only `research` subagent (`6f75cca0-4947-432a-bd1f-5a1b97522cc9`) verified all code, mathematical invariants, trace replay outputs, report numbers, and isolation rules without modifying any repository files:

1. **Core-code isolation & code health**:
   - `git status --ignored -s` over `train_slam.py`, `ros_bridge.py`, `replay_bridge.py`, `scene/`, `gaussian_renderer/`, and `output/stage_sota/gs_a6/source/repo`: `0` tracked/untracked edits; frozen `TB-1` repo untouched since `2026-11-06`.
   - `python3 -B research/tools/code_metrics.py`: `train_slam.py lines=7339 flags=241`, `ros_bridge.py=1319`, `replay_bridge.py=967`, `scene/__init__.py=2201`, `scene/gaussian_model.py=1285`, `gaussian_renderer/__init__.py=286` (`0` delta); `utils` modules `41`; `scripts/` entries `380`.
   - `utils/sched_budget.py`: zero direct/transitive `torch`, CUDA, or ROS imports; AST max function length **`82` lines** (`_offer_locked`), followed by `sample_meta` (`65`), `__init__` (`59`), `select_next` (`58`), and `compute_priority_distribution` (`58`), all `<= 150`; `0` new CLI flags.
   - All markdown links across `sched_b1_prereg.md`, `sched_b1_landing.md`, `sched_b1_report.md`, and `sched_b1_checkpoint.md` resolved cleanly (`0` broken links).

2. **Unit suite & mathematical invariants (`scripts/tests/test_sched_b1.py`)**:
   - Independently executed under `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python -B scripts/tests/test_sched_b1.py` -> exit `0`, **`6/6` PASS** (`var_unif=0.06807 -> var_is=0.02342`, `-65.6%`; `final window min_updates=7, pool_replayed=16`).
   - Verified `compute_frame_priority` normalization ($S_i \in [0, 1]$ with `t_norm = costs[i] / c_min >= 1.0`), `compute_priority_distribution` simplex/unbiased identity $\sum q_i w_i^{\text{raw}} \ell_i = \bar\ell$ and clipped $w_i^{\text{IS}} \in [0.25, 2.50]$, `project_historical_gradient` KKT half-space projection, vectorized pose NN distance algebraic equivalence (`pose_distance` vs `np.einsum`), and strict cache invalidation of `_cached_nn` / `_cached_win_nn` on membership mutations.

3. **Trace-driven simulation, bit-exact `A3` anchoring & zero future leakage (`run_sched_b1_sim.py`)**:
   - Independently verified across ALL eviction events against both `RepresentativeReplayPool` and frozen `model/history_replay_summary.json`:
     - **Oxford (`OXF-FULL-B1-R4`)**: `184/184` eviction events (`new_uid`, `evicted_uid`, `tie_rule`) matched (`max |Δmin_distance| = 1.20e-14`), `offers=216, added=32, replaced=72, rejected_new=112`, `32/32` final member UIDs match; exact aggregate trace counts (`total_replay_iters=2219`, `unique_replayed_kfs=103`, `zero_replay_count=113`).
     - **D01 (`a6_qc`)**: `18/18` eviction events matched (`max |Δmin_distance| = 4.44e-06`), `offers=50, added=32, replaced=7, rejected_new=11`, `32/32` final member UIDs match; exact aggregate counts (`879`, `39`, `11`).
   - Confirmed fixed identical step budgets across all 5 arms (`T = 9,657` Oxford, `T = 4,462` D01), causal keyframe admission (`max(1, entry_iter) <= it`, zero future visibility), and bit-for-bit reproduction of `sched_b1_results.json`, `oxf_sched_ablation.csv`, and `d01_sched_ablation.csv`.

4. **Numerical fidelity & epistemic separation**:
   - Verified every table and inline figure in `sched_b1_report.md` and `sched_b1_checkpoint.md` matches `sched_b1_results.json` and the CSVs (`0` transcription/rounding errors).
   - Confirmed direct trace metrics are separated from `surrogate_model` estimates and real 2DGS GPU rendering PSNR / $\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ remains explicitly marked `not_measured` until `SCHED-B2`.

---

## 2. Non-Blocking Errata & `SCHED-B2` Readiness Actions (Resolved)

1. **Surrogate coupling of `A5` decay ([run_sched_b1_sim.py](../../output/graduation/sched_b1/run_sched_b1_sim.py#L400))**: While `project_historical_gradient` executes genuinely on the coupled linear vector `w_model` (`2,996` / `976` projected conflicts), synthetic quality state `Q` (feeding `error_ema` and *surrogate* `Δ_forget` / held-out PSNR) uses a hardcoded `0.55x` forgetting-scale factor rather than reading `w_model`.
   - **Resolution**: Explicitly disclosed in [sched_b1_report.md](sched_b1_report.md) (§1 & §3) and [sched_b1_checkpoint.md](../arch/sched_b1_checkpoint.md) (§4) so `SCHED-B2` does not assume `0.55x` decay reduction on real 2DGS parameters.
2. **Projection denominator & `float32` telemetry ([utils/sched_budget.py](../../utils/sched_budget.py#L178-L196))**: `scale = dot_before / (n2_h + float(eps))` retains `+ float(eps)` despite `n2_h > eps` already checked, and `dot_after` is evaluated in `float64` prior to `float32` casting.
   - **Resolution**: Logged in `sched_b1_checkpoint.md` §4 & `sched_b1_report.md` §5 as a mandatory pre-wiring cleanup before `SCHED-B2`.
3. **Thread safety scope (`docs/arch/sched_b1_landing.md:42` vs `utils/sched_budget.py:311-315, 577-761`)**: `ForgettingAwareReplayPool` mutating/sampling paths acquire `threading.RLock`, whereas `ForgettingAwareReplayPool.size()/uids()` and `ThreeTierBudgetScheduler` do not use an `RLock` in single-threaded `SCHED-B1`.
   - **Resolution**: Clarified accurately in [sched_b1_landing.md](../arch/sched_b1_landing.md) (§4 item 2) and gated in [sched_b1_checkpoint.md](../arch/sched_b1_checkpoint.md) (§4) for `SCHED-B2`.
4. **Hygiene & parameter forwarding notes**:
   - Clarified in [sched_b1_prereg.md](sched_b1_prereg.md) (§1 item 2) that `51.9%` (`112/216`) is `DIAG-B` rejected-on-offer rate whereas `52.31%` (`113/216`) is actual `history_replay_log.csv` / `A3` zero-replay rate.
   - Logged forwarding `self.pool` hyperparameters (`alpha/beta/gamma/tau_0/w_gap/d_0/e_0/w_min/w_max`) inside `ThreeTierBudgetScheduler.select_next` (`718-720`), guarding `min_pose_dist = inf` if `compute_frame_priority` is called standalone, and the `scripts/tests/` subdirectory placement (`scripts/ entries: 379 -> 380`) in `sched_b1_checkpoint.md` §4.
