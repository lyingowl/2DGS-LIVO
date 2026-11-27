# Experiment dossier: DIAG-G

- Goal (research/goal_tree.md row): G16   Step card: Gaussian scale, local curvature & dynamic/static mis-densification distribution diagnostic (`DIAG-G`)
- Architect: landing note [diag_g_landing.md](../../../../docs/arch/diag_g_landing.md) · close checkpoint [diag_g_checkpoint.md](../../../../docs/arch/diag_g_checkpoint.md)
- Status: closed
- Opened / closed (UTC): 2026-11-23 / 2026-11-23
- Plan section: `plan.md` `[PHASE1-DIAG]` (`#phase1-diag`)   Snapshot on close: [plan_history_phase1_diag_close_20261123.md](../../../archive/plan_history/plan_history_phase1_diag_close_20261123.md)
- Resource class: CPU   Budget / stop rule: Pure CPU (`CUDA_VISIBLE_DEVICES=""`), `<= 15 min`, 0 GPU, 0 ROS, 0 core code edits

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner | AGY Planning Turn (user approved 2026-11-23) |
| Architect | AGY Execution ([diag_g_landing.md](../../../../docs/arch/diag_g_landing.md), [diag_g_checkpoint.md](../../../../docs/arch/diag_g_checkpoint.md), `code_metrics.py` delta=0) |
| Coder | AGY Execution (current session `952c198c-1d05-4fdf-a33e-7cad4d7f9944`) |
| Reviewer | `REV-DIAG-G`: AGY Independent Read-Only `research` Subagent (`35e80c56-0ef7-4483-a53e-7cad4d7f9944`) — `ACCEPT WITH ERRATA` |
| Hypothesis agents | N/A (Phase 1 diagnostic) |

## Links

- Prereg: [diag_g_prereg.md](../../../../docs/graduation/diag_g_prereg.md)
- Interface (docs/arch): [diag_g_landing.md](../../../../docs/arch/diag_g_landing.md) · [diag_g_checkpoint.md](../../../../docs/arch/diag_g_checkpoint.md)
- Report: [diag_g_report.md](../../../../docs/graduation/diag_g_report.md)
- Review (+evidence): [diag_g_review.md](../../../../docs/graduation/diag_g_review.md)
- Hypotheses / planner synthesis: [thesis_innovation_and_targets_20261122.md](../../../../dissertation/thesis_innovation_and_targets_20261122.md)
- Raw output (`output/…`): [run_diag_g.py](../../../../output/graduation/diag_g/run_diag_g.py), [diag_g_results.json](../../../../output/graduation/diag_g/diag_g_results.json), [diag_g_summary.csv](../../../../output/graduation/diag_g/diag_g_summary.csv)
- Manifests / ledgers (`artifacts/…`): N/A

## Facts / interpretation / unknowns

- Facts (measured, with artifact):
  - **Oxford (`OXF-FULL-B1-R4`, `terminal_009657.pth`, `N=644,947`) decoupled curvature–density deficit**: Under fixed-radius ball `R=0.60 m` (`49,192 / 50,000` valid), log-log density–curvature slope is `0.304215` ($r=0.193875$) vs theoretical `2/3` (`0.666667`); across curvature tertiles `Q1 -> Q2 -> Q3`, median density goes `52.17 -> 85.77 -> 80.46 /m^2` (drops at Q3), `actual_over_optimal_density_ratio` falls to `0.7441`, and `e_geom > 0.05 m` at Q3 is `8.21%` (`R=0.40 m` Q3: `31.66%`; full `k=16` population: `27.53%`).
  - **Oxford scale clamp & prune churn**: `1,544,746` initial extend clamps (`max_before=38.9860 m`), `20,536,626` step clamps (`max_before=0.375 -> 0.25 m`), `61.79%` terminal surfels at `r_max >= 0.1499 m`, `8.78%` at `>= 0.2499 m` (`6.72%` strict float32 `>=0.25 m`), `1,352,663` historical opacity prunes, `98.30%` (`1,992,357 / 2,026,842`) merge candidate size rejections.
  - **D01 (`a6_qc`, `terminal_004462.pth`, `N=305,129`) dynamic cone & unprojected extend ghosts**: `dyn_cone_ge3_hits` (`117,881`, `38.63%`) shows `11.35%` `aniso > 4` vs `5.93%` in `static_in_boxed_cam_fov_0_box_hits` (`75,145`, `24.63%`) and median density `628.91` vs `1,221.81 /m^2` (`pos_grad` med `4.866e-5` vs `4.955e-5`). Outside all 82 train cam FOV: `11,607` (`3.80%`) with `r_max` med `0.150000 m`, `87.62%` `opacity < 0.1`, `28.50%` `grad_denom == 0`.
- Interpretation: Motivates curvature-guided capacity allocation (`G16`), dynamic view-consistency masking, and projection-gated extend birth.
- Unknown / not measured: Foreground depth-culled foreground-vs-background split inside D01 2D YOLO cones (2D frustum includes background static walls, making cone contrast conservative); direct counterfactual PSNR/chamfer gain pending GPU Track B implementation.

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-23T12:22:06Z | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python output/graduation/diag_g/run_diag_g.py` | No | Exit 0 (`wall=15.645s`), wrote `diag_g_results.json` & `diag_g_summary.csv`; `REV-DIAG-G` `ACCEPT WITH ERRATA` (resolved) |
