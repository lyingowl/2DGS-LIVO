# Experiment dossier: SCHED-B1

- Goal (research/goal_tree.md row): G14   Step card: Phase 2 Round 1 — standalone `utils/sched_budget.py` scheduler + pure-CPU unit tests + 5-arm trace-driven ablation on Oxford & D01 (`SCHED-B1`)
- Architect: landing note [sched_b1_landing.md](../../../../docs/arch/sched_b1_landing.md) · close checkpoint [sched_b1_checkpoint.md](../../../../docs/arch/sched_b1_checkpoint.md) (`ok`)
- Status: closed (`measured` — pure-CPU standalone implementation, 6/6 unit tests, 5-arm Oxford/D01 trace ablation & independent review `REV-SCHED-B1` completed; 0 GPU, 0 ROS master, `code_metrics.py` 0 core SLAM edits; real GPU `SCHED-B2` remains `proposed / not_measured`)
- Opened / closed (UTC): 2026-11-23 / 2026-11-23
- Plan section: `plan.md` `[PHASE2-CORE]` (`#phase2-core`)   Snapshot on close: [plan_history_sched_b1_close_20261123.md](../../../archive/plan_history/plan_history_sched_b1_close_20261123.md)
- Resource class: CPU   Budget / stop rule: Pure CPU (`CUDA_VISIBLE_DEVICES=""`), `<= 15 min`, 0 GPU, 0 ROS master, 0 core SLAM code changes (`train_slam.py` Δ=0)

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner | AGY Planning Turn (user approved 2026-11-23) |
| Architect | AGY Execution (current session `952c198c-1d05-4fdf-a33e-12d6ea120a38`) |
| Coder | AGY Execution (current session `952c198c-1d05-4fdf-a33e-12d6ea120a38`) |
| Reviewer | AGY Independent Read-Only `research` Subagent (`REV-SCHED-B1`, `conversationId = 6f75cca0-4947-432a-bd1f-5a1b97522cc9`, `ACCEPT WITH ERRATA` -> 4 errata closed) |
| Hypothesis agents | N/A (Phase 2 Module B Step 1) |

## Links

- Prereg: [sched_b1_prereg.md](../../../../docs/graduation/sched_b1_prereg.md)
- Interface (docs/arch): [sched_b1_landing.md](../../../../docs/arch/sched_b1_landing.md) · [sched_b1_checkpoint.md](../../../../docs/arch/sched_b1_checkpoint.md)
- Module implementation: [sched_budget.py](../../../../utils/sched_budget.py)
- Unit test suite: [test_sched_b1.py](../../../../scripts/tests/test_sched_b1.py)
- Simulation script & output (`output/…`): [run_sched_b1_sim.py](../../../../output/graduation/sched_b1/run_sched_b1_sim.py), [sched_b1_results.json](../../../../output/graduation/sched_b1/sched_b1_results.json), [oxf_sched_ablation.csv](../../../../output/graduation/sched_b1/oxf_sched_ablation.csv), [d01_sched_ablation.csv](../../../../output/graduation/sched_b1/d01_sched_ablation.csv)
- Report: [sched_b1_report.md](../../../../docs/graduation/sched_b1_report.md)
- Review (+evidence): [sched_b1_review.md](../../../../docs/graduation/sched_b1_review.md) (`REV-SCHED-B1` `6f75cca0-4947-432a-bd1f-5a1b97522cc9`)
- Decision: [DEC-049](../../../decisions.md#dec-049-phase-2-round-1-模块-b-纯-cpu-调度器与离线轨迹消融sched-b1独立审查结案)
- Hypotheses / planner synthesis: [thesis_innovation_and_targets_20261122.md](../../../../dissertation/thesis_innovation_and_targets_20261122.md), [diag_b_report.md](../../../../docs/graduation/diag_b_report.md)

## Facts / interpretation / unknowns

- **Facts (measured, with artifact)**:
  - `scripts/tests/test_sched_b1.py`: `6/6` PASS (`CUDA_VISIBLE_DEVICES=""`, exit `0`), verifying `0` CUDA/ROS imports, $S_i \in [0, 1]$ & monotonicity, unbiased IS variance reduction `0.06807 -> 0.02342` (`-65.6%`), non-conflict gradient projection, `legacy_b5` parity + duplicate-pose replacement, and terminal window floor `min_updates=7, pool_replayed=16`.
  - `run_sched_b1_sim.py` (`2026-11-23T13:50:24Z`, wall `15.468 s`, `CUDA_VISIBLE_DEVICES=""`, exit `0`):
    - **Bit-exact `legacy_b5` anchor**: matches `RepresentativeReplayPool` & `model/history_replay_summary.json` identically on Oxford (`offers=216, added=32, replaced=72, rejected_new=112, 32/32` final UIDs) and D01 (`offers=50, added=32, replaced=7, rejected_new=11, 32/32` final UIDs).
    - **Oxford (`OXF-FULL-B1-R4`, `T=9,657`, `248` KFs, `216` evicted, `128` held-out)**: `A3` leaves `52.31%` (`113/216`) zero-replay (`112` rejected), `window min_updates=2` (`87.50% >= 6`), `ho_sp_tail_gap` med `452.0`. `A4` cuts rejections to `1/216`, zero-replay to `2.31%` (`211/216` replayed), enforces `min_updates=6` (`100.0% >= 6`), and drops `ho_sp_tail_gap` med to `263.5` (`A5`: `191.5`, `-57.6%`, projecting `2,996 = 31.02%` conflicting `w_model` steps).
    - **D01 (`a6_qc`, `T=4,462`, `82` KFs, `50` evicted, `40` `fixed40`)**: `A3` `22.00%` zero-replay (`11/50` rejected), `ho_sp_tail_gap` med `135.0`; `A4`/`A5` drop zero-replay to `0.00%` (`50/50` replayed, `0` rejected) and `ho_sp_tail_gap` med to `36.5` (`-73.0%`), `A5` projecting `976 = 21.87%` steps.
    - **CPU overhead**: `ThreeTierBudgetScheduler.select_next + note_update` (`W=32, K=32`) `mean = 155.193 us, P50 = 150.498 us, P95 = 176.442 us/step`; `project_historical_gradient` (`float32`) `21.720 us` (`D=10^4`) / `254.929 us` (`D=10^5`).
    - **Isolation**: `code_metrics.py` confirms `0` edits to `train_slam.py` (`7339` lines, `241` flags) and all core SLAM files (`max fn = 82 <= 150`).
- **Interpretation**: Post-window zero-replay lock-in (`52.3%`) and window starvation (`min=1..2`) are structurally eliminated at `< 0.2 ms/step` CPU cost by forgetting-aware pool rotation + 3-tier starvation guard; pure rotation spreads updates across `2×` more frames, while `A5` first-order gradient projection targets step interference. In the calibrated quality surrogate `Q`, `A5` uses a proxy `0.55x` forgetting-scale factor (`REV-SCHED-B1` Erratum #1) and reaches surrogate `ho_psnr = 18.9243 dB` / `Δ_forget = 4.0914 dB` (Oxford) and `22.4063 dB` / `0.4922 dB` (D01).
- **Unknown / not measured**: Real 2DGS GPU rendering PSNR / SSIM / LPIPS and real online $\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ (`G14`) remain **`not_measured`** until user-approved Phase 2 GPU round `SCHED-B2`.

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-23 | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tests/test_sched_b1.py` | no (`0 GPU`) | exit `0`, `6/6` PASS (`ALL SCHED-B1 UNIT TESTS PASSED`) |
| 2 | 2026-11-23T13:50:24Z | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python output/graduation/sched_b1/run_sched_b1_sim.py` (`task-623`) | no (`0 GPU`) | exit `0`, wall `15.468 s` -> `sched_b1_results.json`, `oxf_sched_ablation.csv`, `d01_sched_ablation.csv` |
