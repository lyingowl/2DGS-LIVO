# Experiment dossier: DENS-G1

- Goal (research/goal_tree.md row): G16   Step card: Phase 2 Round 3 — standalone `utils/dens_adaptive.py` curvature & credibility-gated 2DGS densification + pure-CPU unit tests + 5-arm frozen Oxford/D01 benchmark (`DENS-G1`)
- Architect: landing note [dens_g1_landing.md](../../../../docs/arch/dens_g1_landing.md) · close checkpoint [dens_g1_checkpoint.md](../../../../docs/arch/dens_g1_checkpoint.md) (`ok`)
- Status: closed (`measured` — pure-CPU standalone implementation, 6/6 unit tests, 5-arm frozen Oxford/D01 benchmark & independent review `REV-DENS-G1` completed; 0 GPU, 0 ROS master, `code_metrics.py` 0 core SLAM edits; GPU `DENS-G2` remains `not_measured`)
- Opened / closed (UTC): 2026-11-24 / 2026-11-24
- Plan section: `plan.md` `[PHASE2-CORE]` (`#phase2-core`)   Snapshot on close: [plan_history_dens_g1_close_20261124.md](../../../archive/plan_history/plan_history_dens_g1_close_20261124.md)
- Resource class: CPU   Budget / stop rule: Pure CPU (`CUDA_VISIBLE_DEVICES=""`), `<= 15 min`, 0 GPU, 0 ROS master, 0 core SLAM code changes (`train_slam.py` Δ=0)

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner | AGY Planning Turn (Orchestrator / Neon approved execution scope 2026-11-24 UTC) |
| Architect | AGY Execution (current session `952c198c-1d05-4fdf-a33e-12d6ea120a38`) |
| Coder | AGY Execution (current session `952c198c-1d05-4fdf-a33e-12d6ea120a38`; `utils/dens_adaptive.py` & `dens_g1_test.py` drafted concurrently while `REV-CRED-D1` ran) |
| Reviewer | AGY Independent Read-Only `research` Subagent (`REV-DENS-G1`, `conversationId = 54068810-5696-4c64-9bbf-7895163dfb4b`, `ACCEPT WITH ERRATA` -> 4 errata closed) |
| Hypothesis agents | N/A (Phase 2 Module G Step 1 following `DIAG-G`) |

## Links

- Prereg: [dens_g1_prereg.md](../../../../docs/graduation/dens_g1_prereg.md)
- Interface (docs/arch): [dens_g1_landing.md](../../../../docs/arch/dens_g1_landing.md) · [dens_g1_checkpoint.md](../../../../docs/arch/dens_g1_checkpoint.md)
- Module implementation: [dens_adaptive.py](../../../../utils/dens_adaptive.py)
- Unit test suite: [dens_g1_test.py](../../../../scripts/dens_g1_test.py)
- Benchmark output (`output/…`): [run_dens_g1_bench.py](../../../../output/graduation/dens_g1/run_dens_g1_bench.py), [dens_g1_results.json](../../../../output/graduation/dens_g1/dens_g1_results.json), [oxf_dens_ablation.csv](../../../../output/graduation/dens_g1/oxf_dens_ablation.csv), [d01_dens_ablation.csv](../../../../output/graduation/dens_g1/d01_dens_ablation.csv)
- Report: [dens_g1_report.md](../../../../docs/graduation/dens_g1_report.md)
- Review (+evidence): [dens_g1_review.md](../../../../docs/graduation/dens_g1_review.md) (`REV-DENS-G1` `54068810-5696-4c64-9bbf-7895163dfb4b`)
- Decision: [DEC-051](../../../decisions.md#dec-051-phase-2-round-3-模块-g-纯-cpu-曲率与静态可信度自适应增密模块与冻结基准dens-g1独立审查结案)
- Hypotheses / planner synthesis: [thesis_innovation_and_targets_20261122.md](../../../../dissertation/thesis_innovation_and_targets_20261122.md), [diag_g_report.md](../../../../docs/graduation/diag_g_report.md)

## Facts / interpretation / unknowns

- **Facts (measured, with artifact)**:
  - `scripts/dens_g1_test.py`: `6/6` PASS (`CUDA_VISIBLE_DEVICES=""`, exit `0`; AST `max_fn_len = 61 <= 150`, `0` `torch`/CUDA/ROS imports, `r_plane=0.1500 / r_cyl=0.0730`, variational `slope = 0.666667` with `E_opt/E_unif = 0.6239`).
  - `run_dens_g1_bench.py` (`2026-11-24T02:54:36Z`, wall `47.893 s`, exit `0`):
    - **Exact `DIAG-G` anchors (`0.0` diff)**: Oxford `R=0.60 m` `slope = 0.304215`, `k16 e_geom > 0.05m = 0.275322`, `r_max >= 0.1499m = 61.79%`; D01 `R=0.25 m` `slope = 1.031833`, `11,607` out-of-FOV surfels under `15.0 m` bound.
    - **`G2_CurvAdaptiveInitScale`**: eliminates `k16 e_geom > 0.05 m` (`27.53% -> 0.00%` Oxford; `3.16% -> 0.00%` D01), cuts `r_max >= 0.1499 m` (`61.79% -> 27.49%` Oxford; `4.91% -> 2.38%` D01), and plunges decoupled `Q3 e_geom > 0.05m` (`3.635% -> 0.024%` Oxford; `0.357% -> 0.0061%` D01).
    - **Equal-`N` reallocation (`G3` & `G5`, strict `total_n` conserved)**: Oxford (`644,947`, `62,031` = `9.62%` slots) lifts `R=0.60 m` slope **`0.304215 -> 0.575782`** ($+89.3\%$, `86.4%` of `2/3`), `Q3` density `80.46 -> 86.65 /m^2` (`ratio 0.7441 -> 0.7903`), cuts `E_bound` **`-12.09%`** (`65.0486 -> 57.1813`, `G5` `Q3` `e_geom_med = 0.00665 m`); D01 (`305,129`, `9,276` slots) cuts `E_bound` **`-9.14%`** (`7.9989 -> 7.2676`).
    - **`G4` D01 82-cam frustum & cone gating**: blocks **`11,607 / 11,607` (`100%`, `3.804%`)** out-of-FOV ghosts (`out_fov` triggers `2,579 -> 0`), quarantines `6,344` dynamic-cone spawns (`mean_cred < 0.55`), blocks **`1,624 -> 0` (`-100%`)** dynamic-cone densify triggers and `3,983` borderline `[0.55, 0.65)` triggers while keeping `57,819 / 61,802` (`93.56%`) high-confidence static-FoV triggers.
    - **CPU overhead**: `init_scales_2k`: `10.06 / 15.013 ms`; `fov_filter_2k_x_32cams`: `1.93 / 2.06 ms`; `gated_clone_split_305k`: `3.27 / 3.94 ms`.
- **Interpretation**: Curvature-bounded scale initialization, variational capacity reallocation at equal `N`, and static-credibility/FoV gating mathematically and empirically close `DIAG-G`'s identified structural gaps on frozen checkpoints without touching core SLAM code or GPU.
- **Unknown / not measured**: Online 2DGS GPU rendering `PSNR / SSIM / LPIPS` and Oxford TLS surface F1 remain **`not_measured`** until Phase 2 GPU integration round `DENS-G2`.

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-24 | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/dens_g1_test.py` (draft 1) | no (`0 GPU`) | exit `1`: synthetic cylinder `rad=0.25m, e_tol=0.02m` had `r_curv > 0.15m`; tightened to `rad=0.10m, e_tol=0.01m` |
| 2 | 2026-11-24 | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/dens_g1_test.py` | no (`0 GPU`) | exit `0`, `6/6` PASS (`ALL DENS-G1 UNIT TESTS PASSED`) |
| 3 | 2026-11-24T02:50:50Z | `CUDA_VISIBLE_DEVICES="" ... run_dens_g1_bench.py` (`task-942`) | no (`0 GPU`) | exit `1`: Oxford passed, D01 assertion got `11,410` vs `11,607` due to `max_spawn_depth_m=20.0` vs `DIAG-G` `15.0 m` |
| 4 | 2026-11-24T02:54:36Z | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python output/graduation/dens_g1/run_dens_g1_bench.py` (`task-972`) | no (`0 GPU`) | exit `0`, wall `47.893 s` -> `dens_g1_results.json`, `oxf_dens_ablation.csv`, `d01_dens_ablation.csv` |
