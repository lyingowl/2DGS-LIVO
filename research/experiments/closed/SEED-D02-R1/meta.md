# Experiment dossier: SEED-D02-R1

- Goal (`research/goal_tree.md` row): `G8 / G14 / G15 / G16` (with `G12` checkpoint note)   Step card: 修复 `PointCloudProvider` 点云抽样随机种子并在 D02 执行 `seed=1,2,3` `B0` 对 `BDG`（等高斯上限、500 点、原始 FAST-LIVO2 定位）成对基准
- Architect: landing note [seed_d02_r1_landing.md](../../../../docs/arch/seed_d02_r1_landing.md) · close checkpoint `refactor-needed`（脚本侧长函数 `_verify_arm_gates` 已拆分并复用字节一致验证；`train_slam.py` 0 改动）
- Status: closed (`PASS WITH ERRATA`)
- Opened / closed (UTC): 2026-12-02 / 2026-12-02
- Plan section: `plan.md` top block (`SEED-D02-R1`)   Snapshot on close: `research/archive/plan_history/plan_history_seed_d02_r1_before_20261202.md`
- Resource class: GPU   Budget / stop rule: 单个 systemd 用户服务顺序执行 6 组训练 + 6 组评测（`seed=1,2,3` × `{b0,bdg}`），分析器统计批次耗时 `1,155.793 s`（`19 min 15.793 s`，systemd 服务墙钟 `19min 15.913s` ≤ 1,560 s 预算）；6144 MiB 显存、0 泄漏、9/9 门限全过。

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner | Antigravity (planning turn) |
| Architect | Antigravity (landing note) / Codex (`codex_ask` read-only close checkpoint: `refactor-needed`) |
| Coder | Antigravity (execution turn) |
| Reviewer | Codex (`codex_ask` read-only review: `PASS WITH ERRATA`, 4 项口径勘误已全数回写报告) |
| Hypothesis agents | n/a (user-approved continuation) |

## Links

- Prereg: [seed_d02_r1_prereg.md](../../../../docs/graduation/seed_d02_r1_prereg.md)
- Interface (`docs/arch`): [seed_d02_r1_landing.md](../../../../docs/arch/seed_d02_r1_landing.md)
- Report: [seed_d02_r1_report.md](../../../../docs/graduation/seed_d02_r1_report.md)
- Review (+evidence): [seed_d02_r1_review.md](../../../../docs/graduation/seed_d02_r1_review.md)
- Raw output (`output/…`): `output/graduation/seed_d02_r1/` (`analysis.json` 等)

## Launch ledger (every launch incl. failed / partial)

| # | UTC | Command snapshot | Touched CUDA | Outcome |
|---|---|---|---|---|
| 1 | 2026-12-02 | `systemd-run --user --wait --unit=seed-d02-r1 ... python scripts/seed_d02_r1/run.py --out output/graduation/seed_d02_r1` (pre-run commit `a3625df`) | yes (6 train + 6 eval on D02 `140 s @ 1.0x`) | `exit 0`, `1,155.793 s`（`19 min 15.793 s`，systemd 墙钟 `19min 15.913s`）, 6/6 arms complete, 9/9 gates `true`, `gaps: []`; `BDG` vs `B0`: `Δ_forget` `0.058 vs 1.332 dB` (`−1.275 ± 0.360 dB`), zero-replay `0.72% vs 8.38%`, `updates/s` `+6.71% ± 4.45%` (`24.44 vs 22.91`), `fixed40 PSNR` `16.573 vs 16.853 dB` (`−0.281 ± 0.155 dB`, `DEC-014` gap `−5.427 / −5.147 dB`) |
