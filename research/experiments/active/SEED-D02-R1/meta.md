# Experiment dossier: SEED-D02-R1

- Goal (research/goal_tree.md row): G8 / G14 / G15 / G16   Step card: 修复 `PointCloudProvider` 点云抽样随机种子并在 D02 执行 `seed=1,2,3` `B0` 对 `BDG`（等高斯上限、500 点、原始 FAST-LIVO2 定位）成对基准
- Architect: landing note `docs/arch/seed_d02_r1_landing.md` · close checkpoint pending
- Status: planned
- Opened / closed (UTC): 2026-12-02 / pending
- Plan section: `plan.md` top block (`SEED-D02-R1`)   Snapshot on close: pending (`before` snapshot: `research/archive/plan_history/plan_history_seed_d02_r1_before_20261202.md`)
- Resource class: GPU   Budget / stop rule: 单个 systemd 用户服务顺序执行 6 组训练 + 6 组评测（`seed=1,2,3` × `{b0,bdg}`），总预算 ≤ 26 min（1,560 s）；6144 MiB 显存、0 泄漏、每种子 `terminal_N(bdg) <= terminal_N(b0)`。

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner | Antigravity (planning turn) |
| Architect | Antigravity (landing note) / Codex (`codex_ask` close checkpoint pending) |
| Coder | Antigravity (execution turn) |
| Reviewer | Codex (`codex_ask` read-only review pending) |
| Hypothesis agents | n/a (user-approved continuation) |

## Links

- Prereg: `docs/graduation/seed_d02_r1_prereg.md`
- Interface (docs/arch): `docs/arch/seed_d02_r1_landing.md`
- Report: pending
- Review (+evidence): pending
- Raw output (`output/…`): `output/graduation/seed_d02_r1/` (pending)

## Launch ledger (every launch incl. failed / partial)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
