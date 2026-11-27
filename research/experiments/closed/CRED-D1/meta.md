# Experiment dossier: CRED-D1

- Goal (research/goal_tree.md row): G15   Step card: Phase 2 Round 2 — standalone `utils/cred_dynamic.py` spatiotemporal credibility module + pure-CPU unit tests + 5-arm frozen D02 benchmark (`CRED-D1`)
- Architect: landing note [cred_d1_landing.md](../../../../docs/arch/cred_d1_landing.md) · close checkpoint [cred_d1_checkpoint.md](../../../../docs/arch/cred_d1_checkpoint.md) (`ok`)
- Status: closed (`measured` — pure-CPU standalone implementation, 6/6 unit tests, 5-arm zero-semantic D02 benchmark & independent review `REV-CRED-D1` completed; 0 GPU, 0 ROS master, `code_metrics.py` 0 core SLAM edits; GPU `CRED-D2` & unseen non-pedestrian macro-F1 remain `not_measured`)
- Opened / closed (UTC): 2026-11-24 / 2026-11-24
- Plan section: `plan.md` `[PHASE2-CORE]` (`#phase2-core`)   Snapshot on close: [plan_history_cred_d1_close_20261124.md](../../../archive/plan_history/plan_history_cred_d1_close_20261124.md)
- Resource class: CPU   Budget / stop rule: Pure CPU (`CUDA_VISIBLE_DEVICES=""`), `<= 15 min`, 0 GPU, 0 ROS master, 0 core SLAM code changes (`train_slam.py` Δ=0), `C5 P95 <= 20.0 ms`

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner | AGY Planning Turn (Orchestrator / Neon approved execution scope 2026-11-24 UTC) |
| Architect | AGY Execution (current session `952c198c-1d05-4fdf-a33e-12d6ea120a38`) |
| Coder | AGY Execution (current session `952c198c-1d05-4fdf-a33e-12d6ea120a38`) |
| Reviewer | AGY Independent Read-Only `research` Subagent (`REV-CRED-D1`, `conversationId = 0b046073-3858-44d3-8254-8ebb1d137a3b`, `ACCEPT WITH ERRATA` -> 3 errata closed) |
| Hypothesis agents | N/A (Phase 2 Module D Step 1 following `DIAG-D`) |

## Links

- Prereg: [cred_d1_prereg.md](../../../../docs/graduation/cred_d1_prereg.md)
- Interface (docs/arch): [cred_d1_landing.md](../../../../docs/arch/cred_d1_landing.md) · [cred_d1_checkpoint.md](../../../../docs/arch/cred_d1_checkpoint.md)
- Module implementation: [cred_dynamic.py](../../../../utils/cred_dynamic.py)
- Unit test suite: [cred_d1_test.py](../../../../scripts/cred_d1_test.py)
- Raw output (`output/…`): [run_cred_d1_bench.py](../../../../output/graduation/cred_d1/run_cred_d1_bench.py), [cred_d1_results.json](../../../../output/graduation/cred_d1/cred_d1_results.json), [cred_d1_arm_comparison.csv](../../../../output/graduation/cred_d1/cred_d1_arm_comparison.csv), [cred_d1_frame_metrics.csv](../../../../output/graduation/cred_d1/cred_d1_frame_metrics.csv)
- Report: [cred_d1_report.md](../../../../docs/graduation/cred_d1_report.md)
- Review (+evidence): [cred_d1_review.md](../../../../docs/graduation/cred_d1_review.md) (`REV-CRED-D1` `0b046073-3858-44d3-8254-8ebb1d137a3b`)
- Decision: [DEC-050](../../../decisions.md#dec-050-phase-2-round-2-模块-d-纯-cpu-时空动态可信度模块与-d02-基准cred-d1独立审查结案)
- Hypotheses / planner synthesis: [thesis_innovation_and_targets_20261122.md](../../../../dissertation/thesis_innovation_and_targets_20261122.md), [diag_d_report.md](../../../../docs/graduation/diag_d_report.md)

## Facts / interpretation / unknowns

- **Facts (measured, with artifact)**:
  - `scripts/cred_d1_test.py`: `6/6` PASS (`CUDA_VISIBLE_DEVICES=""`, exit `0`; `max_fn_len = 105 <= 150`, `fd_err = 5.94e-05`, 50k MC `fpr95 = 0.0493`, §4.2 bound `0.00072 <= 0.15879`, 4-thread `RLock` stress).
  - `run_cred_d1_bench.py` (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 CUDA_VISIBLE_DEVICES=""`, `cv2.setNumThreads(1)` timed, wall `14.987 s`, exit `0`):
    - **Exact `DIAG-D` anchor (`C1`)**: `sparse_lidar` `AUROC_global = 0.6917` (`6.9e-6` diff), `fpr_stat42@chi2_95 = 0.1251` (`1.71e-5` diff); `dense_voronoi_full` `0.6978` / `0.1679`.
    - **`C2_AdaptiveCov_Chi2`**: cuts static $\chi^2_{95}$ FPR `0.1251 -> 0.0795` (`-36.44%` sparse) & `0.1679 -> 0.1070` (`-36.29%` dense), cuts `uid=128` pan outlier background FPR `0.8508 -> 0.1270` (`-85.1%`), lifts `AUROC_global` to `0.7141` / `0.7249`, nearly doubles `at_fpr05_recall` (`0.1068 -> 0.2112` sparse; `0.0918 -> 0.1894` dense).
    - **`C3` & `C4`**: `C3` (+ warp-photo L1) lifts `AUROC_global` to `0.7205` sparse / `0.7312` dense (`at_fpr05_recall = 0.2467`); `C4` (+ causal 3-state filter) reaches `AUROC_global = 0.7231`, `at_fpr05_recall = 0.2771` (`2.59x`), `at_fpr05_f1_global = 0.3311` (`2.19x`), nominal `STATE_DYNAMIC` `F1 = 0.3452 / 0.4347` (`78.39%` `stat42` `STATE_STATIC`).
    - **`C5_FastPreset_TemporalCred` timing & accuracy**: `mean = 14.01 ms, P50 = 13.71 ms, P90 = 15.18 ms, P95 = 15.44 ms` (`REV-CRED-D1` independent re-run `13.72 / 15.16 ms`), clearing Track B `<= 20.0 ms P95`; preserves stationary pedestrians (`0.00%–14.45%` dynamic) and emits scalar frame credibility `C_i` (`stat42_mean = 0.7534` vs `dyn42_mean = 0.7055`).
- **Interpretation**: Zero-semantic adaptive covariance + warped photometric complementarity + causal 3-state log-odds accumulation structurally fixes `DIAG-D`'s skipped-frame rotational false alarms while keeping full spatiotemporal CPU inference under `15.5 ms` P95 (`w=11, it=2, OMP=1/OPENBLAS=1/cv2=1`).
- **Unknown / not measured**: Cross-category unseen dynamic object macro-F1 (boxes/chairs/carts on self-collected Track B benchmark) and online 2DGS GPU mapping PSNR/ghost reduction remain **`not_measured`** until `CRED-D2`.

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-24 | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/cred_d1_test.py` | no (`0 GPU`) | exit `0`, `6/6` PASS (`ALL CRED-D1 UNIT TESTS PASSED`) |
| 2 | 2026-11-24T02:05:42Z | `CUDA_VISIBLE_DEVICES="" ... run_cred_d1_bench.py` (`task-814`, unpinned 16 threads) | no (`0 GPU`) | exit `0`, `19.105 s`, accuracy matched, P95 `22.69 ms` (`>20 ms` contention) |
| 3 | 2026-11-24T02:42:32Z | `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python output/graduation/cred_d1/run_cred_d1_bench.py` (`task-895`) | no (`0 GPU`) | exit `0`, wall `14.987 s`, `C5 P95 = 15.44 ms` (`<= 20.0 ms` PASS) -> `cred_d1_results.json`, CSVs |
