# SVC-D2 revision2 定点复核

- 日期：2026-10-23
- 范围：只审 revision1 审查唯一剩余阻断 `D2-B1-REGRESSION` 的 revision2 修复；B2/B3/B4 及旧通过项未重开。未启动 ROS/GPU/bag/live，未改源码、`plan.md`、旧报告/旧交付；未运行 D1/N5/其他旧套件。
- 输入：`tm_dynamic_order_live_revision2_report.md`、`dynamic_order_live/revision2/delivery.md`、`hash_manifest.json`、`minimal_fix.patch`、`full_patch_vs_original_dirty_baseline.patch`、`replay/`、`results/`。
- 证据：`output/s6/tmr_preflight/dynamic_order_live_revision2_review/`
- 结论：**production_wiring_ready=false；cpu_contracts_ready=false；report_usable=false；real_gpu_budget_validated=false**

提交的 5 个场景独立复跑 **5/5**；`no_pending`/`no_candidates` 在 `recv+120 ms` 的清除、混龄组最早截止、无先前非空不 clear、发布异常不假记已清均通过。但**精确 `recv+100 ms` 等号边界**出现了提交测试未覆盖的新回归：生产 dispatcher 在等号时刻重新发布旧非空组，而不是不动作或 clear；到 `+100 ms+1 ns` 才 clear。该行为与同一 helper 的门控合同（`publish_age ≤ 0.1 s` 仍新鲜）不一致，违反“仍 fresh 不清不重发”。

## 1. 阻断：D2-B1 boundary residual（revision2 新回归）

**生产控制流。** `train_slam.py:1744-1765` 计算 `expiry_mono_ns = min(所有 confirmed cell evidence recv, latest reference recv) + 100 ms`。`train_slam.py:4288-4294` 在非 commit 时用 `_live_expiry_now_ns >= expiry` 触发 helper；`4296` 调同一个 `_publish_dynamic_voxel_snapshot`。但 `utils/evidence_clock.py:143,169` 的 gate 用严格 `>`：`publish_age == 100 ms` 仍然 fresh，只有 `>100 ms` 才 `clock_unbound`/`publish_late` 并 clear。于是等号时刻 dispatcher 已触发，helper 却判定仍安全，**重新发布旧非空组**并重新 arm 同一个已过期的 expiry；`+1 ns` 下一次 poll 才真正 clear。

**独立复现（CPU，真实生产 dispatcher，独立 publisher）。** `boundary_and_exception_checks.py` 用 revision2 测试的 AST 抽取逻辑原样执行 `train_slam.py` 的 `if dynamic_order_live is not None` 块；3 条真实 evidence/commit 后第 3 次 `confirmed_cells=300`、本地发布 300 点，`expiry=185,000,000 ns`：

1. `184,999,999 ns`：`no_pending`，无 metrics，publisher 仍 3 条，armed 仍 `185,000,000`。
2. `185,000,000 ns`：`no_pending`，**新增 1 条宽 300 的非空消息**，`published_cells=300`、`gate_reason=null`、`publish_age=0.1 s`，armed 仍 `185,000,000`。这说明“等号边界 clear”未发生，反而重发了非空组。
3. `185,000,001 ns`：新增 1 条宽 0 的 clear，`published_cells=0`，armed 解除；同一时刻再 poll 无重复消息。

混龄组同样：旧 A 最后 recv `85 ms`、最新 reference `145 ms`，组 expiry 仍为 `185 ms`（不是最新成员会给出的 `245 ms`）。`184,999,999 ns` 无输出；`185,000,000 ns` **重发 2 个旧 A cell**（宽 2，`publish_age=0.1 s`）；`185,000,001 ns` 才 clear（`publish_late`，`publish_age=0.100000001 s`），之后无重复。即**最早截止没有被最新成员续命**，但等号边界仍重发。

**影响。** 在 `publish_age ≤ 0.1 s` 的已接受预算内，源停顿/空候选时会多发一条陈旧非空动态云；revision2 报告“`recv + 100 ms` 清空”实际应为 `>100 ms`（`+1 ns`）。这不是“+120 ms 仍不清”的旧阻断复现，而是修复在等号边界的 off-by-one 重发，属于本轮新的具体回归；提交的 5 场景只覆盖 50 ms、120 ms、180 ms、200 ms，未覆盖 100 ms 等号。

**最小修复。** 仍只改既有 live 循环：把 `_live_expiry_now_ns >= expiry` 改为严格 `>`（或 arm 时 `+1 ns`），使等号仍按 gate 判 fresh、不调用 helper，`+1 ns` 才 clear；不要改 `evidence_clock` 的 `≤0.1 s` 合同，不新增线程/固定频率。补 CPU 正例：`expiry-1 ns` 无输出、`expiry` 无输出且 armed 不变、`expiry+1 ns` 一次 clear，含混龄组。

## 2. 已独立通过的部分（不重开 B2/B3/B4）

- 提交的 revision2 5 场景独立复跑 **5/5**：`no_pending` 与 `no_candidates` 在 `recv+120 ms` 各新增 1 条宽 0 clear，下一 poll 无重复；`+50 ms` fresh 不清；混龄 `180 ms` 不清、`200 ms` 清且 expiry=`185 ms`；无先前非空 0 消息；静态接线 dispatch `4269-4327`、live publish `4296` 早于 no-camera `4347` 与 AUX `4502/4517`，legacy `5347` 仍在其后。
- 发布异常：在 `expiry+120 ms` 注入 `publisher.publish` 首次抛错，dispatcher 捕获后 metrics 为 None、armed 仍 `185,000,000`、publisher 0 消息；同刻重试成功 clear 1 条宽 0，`local_publish_ok=true`，随后解除 armed 且无重复。**未假记已清**。
- B2/B3/B4、D1/N5、旧 unknown 根因未重开，也未用本轮结果重新宣称。

## 3. hash、最小 patch 与完整 patch 范围

- `hash_manifest.json` 66 个文件 + 外部报告独立重算 0 不一致；`before_edit_hashes.json` 8/8 一致；当前树与 `source_snapshot_after` 9/9 字节一致。
- `minimal_fix.patch` 对 revision2 `before_edit` 独立 `patch -p1` 重放 **9/9** 字节一致。
- 正确的增量链独立验证：`revision1/before_edit` + `revision1/minimal_fix.patch` → `revision2/before_edit`（8 个既有文件一致；revision2 新测试两边均缺失，不算差异），再 + `revision2/minimal_fix.patch` → 当前树 **9/9**。
- **完整 patch 勘误。** `full_patch_vs_original_dirty_baseline.patch` 只对旧的 `dynamic_order_live/baseline/files` 有效：该基线没有 `utils/service_runtime_probe.py`、`utils/dynamic_order_live.py` 及 4 个审计/测试文件，所以 patch 把它们当新增（6 个 `---` 头为 1970-01-01）。它不是 revision2 起点的真实 dirty baseline；对 `revision2/before_edit` 应用会因文件已存在/反向 hunk 返回 **rc=1**。报告第 5 节“原 dirty 基线完整增量”应改为“对早期保留基线的辅助完整增量”，并以最小 patch 链作为正式应用合同；不需改旧快照或重复代码验收。

## 4. 机器结果

| 检查 | 结果 |
| --- | ---: |
| revision2 提交 5 场景独立复跑 | 5 / 5 |
| `recv+120 ms` stall/empty clear + 下一 poll 去重 | 通过 |
| fresh `+50 ms` 不清 | 通过 |
| 混龄最早 expiry `185 ms`，非 `245 ms` | 通过 |
| **精确 `expiry` 等号无重发** | **失败：重发 300 点（混龄 2 点）** |
| `expiry+1 ns` clear | 通过 |
| 无先前非空不 clear | 通过 |
| 发布异常不假记已清 | 通过 |
| hash / minimal / chain / full(旧基线) | 0 坏项，9/9、9/9、9/9 |

## 5. 明确不宣称

不宣称真实 GPU 成本、0.1 s 真实可达、ROS 端到端时延、外部订阅 ACK、动态确认率或 95% 服务；不把本轮 CPU 结果当真实 GPU 预算验证；不重开 D1/SVC-F/STOP/fixed40 或旧 unknown 根因。

## 6. 最小下一步

只把 live 循环的到期比较改为严格 `>`（或 arm `+1 ns`），补 `expiry-1/expiry/expiry+1` 的 CPU 正例（含混龄组），重跑 revision2 专项；同时按第 3 节修正完整 patch 的基线措辞/应用合同。除此之外不泛化追加测试。
