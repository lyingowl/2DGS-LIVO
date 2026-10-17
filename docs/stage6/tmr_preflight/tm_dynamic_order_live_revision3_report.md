# SVC-D2 revision3 报告（严格过期边界 + 交付合同）

- 日期：2026-10-23
- 范围：只修 `D2-B1-REGRESSION-BOUNDARY`（revision2 审查唯一阻断）与 `R2-E3` 交付合同勘误；B2/B3/B4、D1/N5、旧套件、旧报告/`plan.md` 未重开，未改源码其他部分。
- 结论：**CPU 边界合同通过；GPU 预算仍未验证**。未启动 ROS/GPU/bag/live，未 commit/push。

## 1. 生产改动（唯一）

`train_slam.py` 既有 live 循环非 commit 到期比较由 `>= expiry` 改为严格 `> expiry`：

- 等号 `expiry = 最早 cell/reference recv + 100 ms` 时，共享 gate 合同 `publish_age <= 0.1 s` 仍判 fresh，不再调用快照 helper，因此**不重发旧非空组**，armed 保持不变。
- `expiry + 1 ns` 时 gate 进入 `>0.1 s` 的晚到分支，只在既有循环里新增一次空 clear 并解除 armed。
- `utils/evidence_clock.py` 的 `> 100 ms` 晚到判定与 `publish_age <= 0.1 s` 合同未改；没有新线程、定时器或固定频率发布。

## 2. CPU 精确反例（真实生产 AST dispatcher）

`scripts/test_dynamic_order_live_revision3.py` 复用 revision2 的 CPU harness，执行 `train_slam.py` 中 `if dynamic_order_live is not None` 块（AST 抽取），不手工调用 helper 冒充生产 clear。

| 组 | expiry-1 ns | expiry（等号） | expiry+1 ns | 重复 poll |
| --- | --- | --- | --- | --- |
| 3-hit 非空单组（300 cells） | 无消息、armed=185,000,000 | 无消息、armed=185,000,000 | 1 条宽 0 clear，解除 armed | 无重复 |
| 混龄组（旧 A 85 ms + 最新 reference 145 ms） | 无消息、armed=185,000,000 | 无消息、armed=185,000,000 | 1 条宽 0 clear（`publish_late`, 0.100000001 s），解除 armed | 无重复 |

混龄组到期仍取最早成员 `185 ms`，不是最新成员会给出的 `245 ms`。

机器输出：

- revision3 精确反例：**3 passed / 0 failed / 3 total** → `output/s6/tmr_preflight/dynamic_order_live/revision3/results/cpu_revision3.json` 与 `cpu_revision3_stdout.txt`。
- 原 revision2 五场景回归（只跑一次）：**5 passed / 0 failed / 5 total** → `output/s6/tmr_preflight/dynamic_order_live/revision3/results/revision2_five_scenario_rerun.json` 与 `.txt`。

## 3. 补丁与 source contract（R2-E3）

权威应用合同是**已有 checkpoint 的逐段最小 patch 链**，不是对早期部分快照的一次性 full patch：

1. `revision1/before_edit` + `revision1/minimal_fix.patch` → `revision2/before_edit`（8/8 字节一致）
2. `revision2/before_edit` + `revision2/minimal_fix.patch` → `revision3/before_edit`（9/9）
3. `revision3/before_edit` + `revision3/minimal_fix.patch` → 当前源（10/10）

逐段重放结果见 `revision3/replay/chain_replay.json`；直接从 revision3 `before_edit` 应用最小 patch 为 10/10 字节一致（`replay/replay_check.json`）。

**早期 full patch 勘误。** `revision1|revision2/full_patch_vs_original_dirty_baseline.patch` 保持原文件不动，仅作为早期辅助重放产物：它们只对旧的 `dynamic_order_live/baseline/files` 有效，该快照缺少 `utils/service_runtime_probe.py`、`utils/dynamic_order_live.py` 及审计/测试文件。**不得据此声称原脏树没有这些文件**；`utils/service_runtime_probe.py` 在 SVC-R 已存在，并由 `revision1/before_edit` checkpoint 保留。所需文件在各 checkpoint 的原 hash 记录在 `revision3/source_contract.json`，未重造旧 baseline。

**原 D2 首次任务 patch 说明。** 如需从最初任务重放：先应用真实 D2 首次交付，再从 `revision1/before_edit` checkpoint 继续上述最小 patch 链，并保留既有 untracked 依赖；不要删除或重建 `utils/service_runtime_probe.py` 等文件。

## 4. 证据与 hash

- 编辑前快照：`revision3/before_edit/`；hash：`revision3/before_edit_hashes.json`。
- 最小修复 patch：`revision3/minimal_fix.patch`（对 revision3 `before_edit`）。
- 源合同：`revision3/source_contract.json`；全目录 hash：`revision3/hash_manifest.json`（程序生成，含本报告外部 hash）。
- revision3 结果与 CPU 输出均在 `revision3/results/`。

## 5. 明确不宣称

不宣称真实 GPU 成本、0.1 s 真实可达、ROS 端到端时延、外部 ACK、动态确认率或 95% 服务；不把 CPU 边界结果当作 GPU 预算验证；不重开 D1/SVC-F/STOP/fixed40 或旧 unknown 根因。
