# SVC-D2 revision3 定点复核

- 日期：2026-10-23
- 范围：只核 revision2 审查唯一阻断 `D2-B1-REGRESSION-BOUNDARY` 与 `R2-E3` 交付合同勘误；B2/B3/B4、D1/N5、旧套件、旧报告/`plan.md` 未重开。未启动 ROS/GPU/bag/live，未改源码/`plan.md`/旧交付。
- 输入：`tm_dynamic_order_live_revision3_report.md`、`dynamic_order_live/revision3/{delivery.md,source_contract.json,hash_manifest.json,minimal_fix.patch,results/}`，以及 `tm_dynamic_order_live_revision2_review.md`。
- 证据：`output/s6/tmr_preflight/dynamic_order_live_revision3_review/`
- 结论：**production_wiring_ready=true；cpu_contracts_ready=true；report_usable=true；real_gpu_budget_validated=false**

## 1. 生产改动（独立确认）

revision3 `before_edit` 到当前树只差两处：

1. `train_slam.py`：既有非 commit 到期比较 `_live_expiry_now_ns >= int(expiry)` 改为严格 `>`，并更新对应注释；
2. 新增 `scripts/test_dynamic_order_live_revision3.py`。

其余 9 个受控源文件与 `revision3/before_edit` 逐字节相同。没有新线程、定时器、固定频率发布，`utils/evidence_clock.py` 的 `publish_age <= 0.1 s` 合同未改。

## 2. 新增 3 场景独立复跑（只跑一次）

命令：`CUDA_VISIBLE_DEVICES="" python scripts/test_dynamic_order_live_revision3.py`。测试用 AST 抽取当前 `train_slam.py` 的真实 production dispatcher，未手工调用 helper 冒充 clear。

| 组 | expiry-1 ns | expiry（等号） | expiry+1 ns | 同刻重复 poll |
| --- | --- | --- | --- | --- |
| 3-hit 非空单组（300 cells, expiry=185,000,000 ns） | 无消息、armed=185,000,000 | 无消息、armed=185,000,000 | 1 条宽 0 clear（`clock_unbound`），解除 armed | 无消息 |
| 混龄组（旧 A 85 ms + 最新 reference 145 ms） | 无消息、armed=185,000,000 | 无消息、armed=185,000,000 | 1 条宽 0 clear（`publish_late`, 0.100000001 s），解除 armed | 无消息 |

独立结果 **3 passed / 0 failed / 3 total**。混龄组到期仍是 **185 ms**（最早成员），不是最新成员会给出的 **245 ms**。这正是上一轮 `D2-B1-REGRESSION-BOUNDARY` 要求的等号安静、`+1 ns` 一次 clear、重复不 clear。单组 `+1 ns` 走 `clock_unbound`（其 reference 同时超过 100 ms）、混龄组走 `publish_late`，都是 gate 的 `>100 ms` 晚到分支；报告表格与实际一致。

## 3. hash、最小 patch 与源码合同（独立重算）

| 检查 | 结果 |
| --- | --- |
| `hash_manifest.json`（63 文件 + 外部报告 1） | 64/64 一致，0 坏项 |
| `before_edit_hashes.json` | 9/9 一致 |
| `revision1/before_edit` + rev1 minimal → `revision2/before_edit` | 8/8 字节一致 |
| `revision2/before_edit` + rev2 minimal → `revision3/before_edit` | 9/9 字节一致 |
| `revision3/before_edit` + rev3 minimal → 当前树 | 10/10 字节一致（直接应用亦 10/10） |

权威应用合同与报告第 3 节、`source_contract.json` 完全一致。旧 `full_patch_vs_original_dirty_baseline.patch` 未改动（revision1 sha `29386a4b…`、revision2 sha `dabc2de7…`），合同明确其只对早期 `baseline/files` 部分快照有效、非权威；该快照确实缺 `utils/service_runtime_probe.py`，而报告与合同也明确说明该文件在 SVC-R 已存在并由 `revision1/before_edit` 保留，没有被误记为“原不存在”。`R2-E3` 勘误已闭环。

## 4. 既有证据（未重跑）

- revision2 五场景回归：`revision3/results/revision2_five_scenario_rerun.json` 为 5/5；按指令未重跑。
- 旧 publish 异常不假记 clear：上一轮已通过，未重测。

## 5. 边界与结论

关键帧 low-motion 适用域、真实 GPU/ROS 预算与 0.1 s 真实可达性仍是已声明边界，不是本轮新阻断。本轮没有发现新的具体回归。

即：**关闭本 revision**，`production_wiring_ready=true`、`cpu_contracts_ready=true`、`report_usable=true`、`real_gpu_budget_validated=false`。无必需后续动作。
