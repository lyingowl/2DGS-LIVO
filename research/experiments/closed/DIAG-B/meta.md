# Experiment dossier: DIAG-B

- Goal (research/goal_tree.md row): G14   Step card: Fixed-budget keyframe lifecycle & post-window forgetting stratification diagnostic (`DIAG-B0`)
- Architect: landing note [diag_b_landing.md](../../../../docs/arch/diag_b_landing.md) · close checkpoint [diag_b_checkpoint.md](../../../../docs/arch/diag_b_checkpoint.md) (`ok`, 0 core edits)
- Status: closed
- Opened / closed (UTC): 2026-11-23 / 2026-11-23
- Plan section: `plan.md` `[PHASE1-DIAG]` (`#phase1-diag`)   Snapshot on close: [plan_history_phase1_diag_close_20261123.md](../../../archive/plan_history/plan_history_phase1_diag_close_20261123.md)
- Resource class: CPU   Budget / stop rule: Pure CPU (`CUDA_VISIBLE_DEVICES=""`), `<= 10 min` (actual `0.902 s`), 0 GPU, 0 ROS, 0 core code edits

## Roles and actual tools (record substitutions/absences truthfully)

| Role | Tool / model / session id |
|---|---|
| Planner | AGY Planning Turn (user approved 2026-11-23) |
| Architect | AGY Execution (`code_metrics.py` verified zero core diff) |
| Coder | AGY Execution (current session `952c198c-1d05-4fdf-a33e-12d6ea120a38`) |
| Reviewer | Independent read-only `research` subagent (`3d8c36a3-7342-4dd4-bb15-6b11396474e3`, `ACCEPT WITH ERRATA`, errata resolved) |
| Hypothesis agents | N/A (Phase 1 diagnostic) |

## Links

- Prereg: [diag_b_prereg.md](../../../../docs/graduation/diag_b_prereg.md)
- Interface (docs/arch): [diag_b_landing.md](../../../../docs/arch/diag_b_landing.md) · [diag_b_checkpoint.md](../../../../docs/arch/diag_b_checkpoint.md)
- Report: [diag_b_report.md](../../../../docs/graduation/diag_b_report.md)
- Review (+evidence): [diag_b_review.md](../../../../docs/graduation/diag_b_review.md) (`3d8c36a3-7342-4dd4-bb15-6b11396474e3`)
- Hypotheses / planner synthesis: [thesis_innovation_and_targets_20261122.md](../../../../dissertation/thesis_innovation_and_targets_20261122.md)
- Raw output (`output/…`): `output/graduation/diag_b/` (`run_diag_b.py`, `diag_b_results.json`, 4 CSVs)
- Manifests / ledgers (`artifacts/…`): N/A

## Facts / interpretation / unknowns

- **Facts (measured, 100% verified)**:
  - Oxford `OXF-FULL-B1-R4` (359.4 s, 248 train KFs, 9,657 updates): `32 in_window_at_end` (mean `8.41` updates, min `1`); `216 evicted` -> `32 retained_in_pool` (14.8%), `72 replaced_from_pool` (33.3%, max `tail_gap_iters = 5,848`), `112 rejected_on_offer` (51.9%, strictly `0` post-window replay updates, median total `21.0` updates).
  - Oxford held-out forgetting gradient: `all128` `near(<=10s, n=7)=17.511 dB` -> `mid(10..60s, n=43)=12.114 dB` -> `far(>60s, n=78)=12.573 dB` (SSIM `0.5900 -> 0.5258`, LPIPS `0.5024 -> 0.5608`); `out105` OLS `-2.663 dB / 100 s` (`r=-0.361`). Out-of-window (`n=81`): `retained_in_pool (n=13)` median `14.087 dB` vs `evicted (n=68)` median `12.528 dB` (`+1.559 dB`; `+2.777 dB` on `out105`).
  - D01 `a6_qc` & `P3` (3 seeds × `tb1/b11`): `a6_qc` `by_spatial_pose` (`n=21`) retained (`n=17`) `18.482` vs evicted (`n=4 < 5`) `16.534 dB`, `by_time` (`n=24`) `18.185` vs `18.311 dB`; `P3` `b11` `near - far` `+1.48..+1.84 dB` and `mid (10..60s)` dips to `16.21–16.53 dB` across all 6 P3 runs.
- **Interpretation**: Fixed-capacity pose-distance replay pool (`K=32`, `p=0.3`) fails to protect long-trajectory regions (>85% offers dropped/evicted) while starving the final window (`8.41` updates/frame), directly motivating Module B (`SCHED-*`).
- **Unknown / not measured**: True per-frame $\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$ remains `not_measured` until Phase 2 adds an eviction-time render hook.

## Launch ledger (every launch incl. failed / partial; missing log = unknown)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-11-23T12:12:40Z | `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python output/graduation/diag_b/run_diag_b.py` | 0 (Pure CPU) | exit 0, `0.902 s`, closed (`ACCEPT WITH ERRATA`, errata resolved) |
