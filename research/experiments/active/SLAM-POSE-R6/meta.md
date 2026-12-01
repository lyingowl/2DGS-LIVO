# Experiment dossier: SLAM-POSE-R6

- Goal (research/goal_tree.md row): G10   Step card: D02 地图辅助旁路定位（静态多视角特征 PnP vs FAST-LIVO2 原始定位；含全部回退帧 ATE RMSE / RPE 2.0s / 更新率 / fixed40 PSNR / 资源与因果隔离）
- Architect: landing note `docs/arch/slam_pose_r6_landing.md` · close checkpoint pending
- Status: planned
- Opened / closed (UTC): 2026-12-01 / pending
- Plan section: `plan.md` top block (`SLAM-POSE-R6`)   Snapshot on close: pending (`before` snapshot: `research/archive/plan_history/plan_history_slam_pose_r6_before_20261201.md`)
- Resource class: GPU   Budget / stop rule: 单个 systemd 用户服务（d02_baseline + d02_sidecar 含 fixed40 评测）≤ 18 min（1080 s）；6144 MiB 显存、0 泄漏、因果零回写。

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner | Antigravity (planning turn) |
| Architect | Antigravity (landing note) / Codex (`codex_ask` close checkpoint pending) |
| Coder | Antigravity (execution turn) |
| Reviewer | Codex (`codex_ask` read-only review pending) |
| Hypothesis agents | n/a (user-approved continuation) |

## Links

- Prereg: `docs/graduation/slam_pose_r6_prereg.md`
- Interface (docs/arch): `docs/arch/slam_pose_r6_landing.md`
- Report: pending
- Review (+evidence): pending
- Raw output (`output/…`): `output/graduation/slam_pose_r6/` (pending)

## Launch ledger (every launch incl. failed / partial)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
