# Timeline (append-only)

One line per material event: `date (UTC) | ID | event | evidence link`.
Dates before 2026-11-08 are coarse and reconstructed from file names/mtimes during the
2026-11-14 reorganization (`~` = approximate); verify against the linked record.
Add new events at the **bottom**.

| Date | ID | Event | Evidence |
|---|---|---|---|
| ~2026-07 | repo | 2DGS fork; SLAM/ROS path added (`train_slam.py`, `ros_bridge.py`) | `CLAUDE.md` |
| ~2026-08/09 | STAGE0–5 | calibration, static/sliding-window baselines, stage3–5 experiments | `docs/stage0` … `docs/stage5` |
| ~2026-10 | E-S6-R2/R3 | stage-6 backend, budget, TM-R preflight work | `docs/stage6` |
| 2026-11-02 | docs | `plan.md` slimmed before B6 (snapshot kept) | [snapshot](archive/plan_history/plan_history_before_b6_slim.md) |
| 2026-11-08/09 | GS-A1…A8 | online dynamic-map line closed; A6 Q_clean fixed as TB-1 | [through A8](archive/plan_history/plan_history_through_a8_20261109.md) |
| 2026-11-09 | TB-N1, TB-N2 | closed | [N1](archive/plan_history/plan_history_tb_n1_close_20261109.md), [N2](archive/plan_history/plan_history_tb_n2_close_20261109.md) |
| 2026-11-10 | OFF-Q1, OFF-Q2 | closed | [Q1](archive/plan_history/plan_history_off_q1_close_20261110.md), [Q2](archive/plan_history/plan_history_off_q2_close_20261110.md) |
| 2026-11-10 | EXT-G1 | launched and closed | [launch](archive/plan_history/plan_history_ext_g1_launch_20261110.md), [close](archive/plan_history/plan_history_ext_g1_close_20261110.md) |
| 2026-11-10 | CROSS-C1/C2 | C1 closed; C2 launched then scope-withdrawn | [C1](archive/plan_history/plan_history_cross_c1_close_20261110.md), [C2 withdrawal](archive/plan_history/plan_history_cross_c2_scope_withdrawal_20261110.md) |
| 2026-11-10 | DYN-V1 | plan snapshot before DYN-V1 (negative gain recorded) | [snapshot](archive/plan_history/plan_history_before_dyn_v1_20261110.md) |
| 2026-11-11 | GRAD / AUDIT-18 | graduation plan P0–P3 snapshot; AUDIT-18 pre-execution contract; acceptance draft | [P0–P3](archive/plan_history/plan_history_graduation_p0_p3_20261112.md), [pre-exec](archive/plan_history/plan_history_audit18_preexecution_20261111.md) |
| 2026-11-12 | AUDIT-18/R0 | R0 limited closure; R1 paused | [R0 close](archive/plan_history/plan_history_audit18_r0_close_20261112.md) |
| 2026-11-12 | CROSS-D1, CROSS-D1-R | CPU close; global runs 6/7 (FE7 host OOM); contract reallocations | [D1 CPU](archive/plan_history/plan_history_cross_d1_cpu_close_20261112.md), [D1-R](archive/plan_history/plan_history_cross_d1_r_close_20261112.md) |
| 2026-11-13 | CLK-1 | withdrawn | [withdrawn](archive/plan_history/plan_history_clk1_withdrawn_20261113.md) |
| 2026-11-13 | OXFORD-ENTRY | global8 normal derivation completed; plan rolled up to §10 | [before rollup](archive/plan_history/plan_history_oxford_entry_before_rollup_20261113.md), `progress.md` |
| 2026-11-14 | repo | research-memory layer (`research/`, `.opencode/`) added | `research/decisions.md` DEC-000/001 |
| 2026-11-14 | repo | workspace reorganized; protocol v1, INDEX, timeline, archive | `research/decisions.md` DEC-002 |
| 2026-11-14 | repo | review/progress slimmed; naming.md adopted; stale worktrees removed; work paused (model quota) | `research/decisions.md` DEC-003 |
| 2026-11-14 | repo | goal tree, code-health budgets, architect agent, change-request intake added (DEC-004, awaiting confirmation) | `research/goal_tree.md`, `research/code_health.md` |
| 2026-11-14 | goal tree | G4/G9 criteria accepted; G10 quality target ≈22 dB stated (scope TBD) | `research/decisions.md` DEC-005 |
| 2026-11-15 | goal tree | G9 basis, G10/G13 dataset scope, localization-claim rule recorded | `research/decisions.md` DEC-006 |
