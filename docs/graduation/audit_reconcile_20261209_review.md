# 独立审计与台账纠偏复核记录（`AUDIT-RECONCILE-20261209`）

- **审查对象**：Step 1 全链条结论纠偏与研究台账统一清理（`DEC-062`，纯 CPU + 只读核查，`0` GPU 运行，`0` 核心 SLAM 修改）
- **独立审查工具 / 模型**：OpenAI Codex CLI（`codex-cli 0.175.0`，MCP `codex_ask`，`sandbox="read-only"`，`effort="high"`，`timeout_s=240`）
- **流程角色声明**（按 [research/protocol.md](../../research/protocol.md) §2a）：Antigravity 负责勘误核实脚本与台账修改执行，独立外部 GPT/Codex 只读子代理逐里程碑执行对抗性交叉验收，直至零遗漏后签收 `PASS`。

---

## 一、Milestone 1 独立审查：纯 CPU 复算与勘误总表（Round 3 **`PASS`**）

- **审查范围**：
  - [scripts/audit_reconcile_20261209/verify_errata.py](../../scripts/audit_reconcile_20261209/verify_errata.py)
  - [research/evidence/audit_reconcile_20261209.json](../../research/evidence/audit_reconcile_20261209.json)
  - [docs/graduation/audit_reconcile_20261209_errata.md](audit_reconcile_20261209_errata.md)
  - [docs/graduation/next_round_upgrade_proposal_draft.md](next_round_upgrade_proposal_draft.md)
- **迭代历程**：
  - **Round 1 (`FAIL`)**：指出 `E1` 阈值为 `n_cur - 500`、区分首帧 bootstrap `0.1` 与扩展 `0.40`、明确 `Oxford` 全程 0 支撑不得仅靠事后构造性直方图绝对反推单因、核实 `5c89791..HEAD` 为 `23` 个提交并补充 `FAST_LIVO2_ws` 工作区已有非本轮未提交状态，以及补全 `backend_zero_r1_prereg.md:37` 已写 `170 W` 但未在前轮结案交接声明的精确表述。
  - **Round 2 (`FAIL`)**：复查 `E3` 时要求在 `verify_errata.py` 与勘误/草案中明确 `dx/dy` 2D 网格延拓至 `+2.0` 验证内点极值、声明 `in23` 为主测试集收缩（诊断仅分解用）以及标注 `0.66%` 为 LiDAR 查询点命中率，并清理草案对临时 scratch 文件的引用。
  - **Round 3 (`PASS`)**：独立只读重跑 `verify_errata.py`（`/home/zcyf/anaconda3/envs/surfel_splatting/bin/python`，退出码 `0`）并逐项核对 `E1`–`E3` / `P1`–`P5` 代码行号、JSON 确定性字段与草案修正，**正式签收 `PASS`**。

---

## 二、Milestone 2 独立审查：核心决策、主张账本与目标树台账对齐（Round 2 **`PASS`**）

- **审查范围**：
  - [research/decisions.md](../../research/decisions.md)（新增 `DEC-059..DEC-062`）
  - [research/claims/claim_ledger.md](../../research/claims/claim_ledger.md)（新增 `A-27..A-31` 及 §B.1 同步）
  - [research/goal_tree.md](../../research/goal_tree.md)（`G4/G8/G10/G11/G12/G14..G17` 状态与证据口径）
  - 6 份结案档案补记节 `## 2026-12-09 独立审计补正索引`（`DIAG-CEILING-R1`、`FRONT-BASE-R1`、`FRONT-ZERO-R1`、`FRONT-ZERO-R2`、`BACKEND-ZERO-R1`、`SEED-OXF-R1`）
- **迭代历程**：
  - **Round 1 (`FAIL`)**：发现历史锚定与只追加边界仍需细化（包含保留 `DEC-001..058` / `A-01..A-26` 原意及修正 `goal_tree.md` 锚定说明 `since 2026-12-01 (after edge_map_r1_checkpoint.md on 2026-11-30)`）。
  - **Round 2 (`PASS`)**：逐项验证历史裁决未被篡改、新增条目精确引用 `E1`–`E3` 与 `P1`–`P5` 证据数字及闭环边界、未更改任何闭环报告/复核/预注册原文，**正式签收 `PASS`**。

---

## 三、Milestone 3 独立审查：全局收口、归档、断链检查与终审（Round 4 **`PASS`**）

- **审查范围**：
  - [plan.md](../../plan.md)、[progress.md](../../progress.md)、[review.md](../../review.md)、[research/current_state.md](../../research/current_state.md)、[research/handoff.md](../../research/handoff.md)
  - [research/experiments/INDEX.md](../../research/experiments/INDEX.md)、[research/timeline.md](../../research/timeline.md)
  - [research/archive/MOVES_20261209.md](../../research/archive/MOVES_20261209.md) 及 3 份原件归档快照；14 个空目录 `research/experiments/active/*` 移除
  - 互链完整性与只读/受保护路径核查（`check_links.py`、`code_metrics.py`、核心 CPU 测试、表格/锚点一致性与 `git status`/`diff` 边界）
- **迭代历程**：
  - **Round 1 (`FAIL`)**：指出 `research/timeline.md:137` 存在空行分隔已有表格与新补行，导致 GFM 将 138–156 行解析为段落（其余保护路径、`code_metrics`、3 份快照、`INDEX`、空目录清理与 `check_links` 边界均核验通过）。
  - **Round 2 (`FAIL` — 边界与提示词收口)**：核实 `research/timeline.md` L108–155 已连为一体，同时指出无挂载外盘 `output/s6` 导致的 `new_broken=5` 退出码边界需按仓内规则显式区分。
  - **Round 3 (`FAIL`)**：进一步查出 `research/experiments/INDEX.md` 第 25–51 行之间历史遗留的 12 处空行破坏全表连续性，以及 `research/decisions.md:535` 与 `audit_reconcile_20261209_errata.md:83` 中的升级草案优先级 `P1/P2` 需与审计发现编号 `P1–P5` 明确区分（其余全部主项通过）。
  - **Round 4 (`PASS`)**：只读核实 `research/experiments/INDEX.md` L9–81 连续无空行、`decisions.md:535` 与 `errata.md:83` 已消除 `P1/P2` 编号歧义、`HEAD` 仍为 `9197d27`（`0` 核心 SLAM 与 `0` 结案报告/复核/预注册修改）、`code_metrics.py` 一致（`7544/3059/278`、`2317`、`1524`、`417`）、`check_links.py --list` `broken=28 / new_broken=5`（`0` 处位于本轮新建/修改/2026-12-09 归档文件）且 M3 签收前无提前标 `PASS` 越界，**正式签收 `PASS`**。
- **独立闭环验证汇总（CPU 测试无核心改动）**：
  - `CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/audit_reconcile_20261209/verify_errata.py --output research/evidence/audit_reconcile_20261209.json`：退出码 `0`（`E1/E2/E3 = verified`）。
  - `CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/cred_d2_test.py`：退出码 `0`（`P95=19.99 ms <= 20.0 ms`, `fast_dis P95=9.19 ms <= 10.0 ms`, `AUROC_g=0.7906`）。
  - `CUDA_VISIBLE_DEVICES="" python3 scripts/dens_g2_test.py`：退出码 `0`（`ALL DENS-G2 CPU ADAPTER TESTS PASSED`）。
  - `CUDA_VISIBLE_DEVICES="" PYTHONPATH=/opt/ros/noetic/lib/python3/dist-packages /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/tests/test_sched_b1.py`：退出码 `0`（`ALL SCHED-B1 UNIT TESTS PASSED`）。
- **最终裁定**：`AUDIT-RECONCILE-20261209`（`DEC-062`）经 Milestone 1（Round 3）、Milestone 2（Round 2）、Milestone 3（Round 4）三阶段独立 Codex（`effort="high"`, read-only）验收，**全部 `PASS` 结案**。
