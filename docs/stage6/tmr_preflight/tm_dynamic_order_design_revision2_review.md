# SVC-D1 revision 2 定点独立复核

- 日期：2026-10-23
- 角色：独立 Reviewer（只读复核；仅新增本证据目录与审查文件）
- 输入：`tm_dynamic_order_design_revision2_report.md`、`dynamic_order_design/revision2/{delivery.md,hash_manifest.json,revision2_task.patch,...}`、`tm_dynamic_order_design_revision1_review.md/json`
- 边界：只审 revision 1 的最后两项 F5 sidecar 阻断（B1/B2）与 F3 预截断标志（B3）；设计、核心调度、来源许可、commit 语义已通过，未重开。未启动 ROS/GPU/bag/live/renderer；未改源码、plan、旧报告/review/旧交付。

## 0. 裁定

| 门 | 结果 |
| --- | --- |
| `design_ready` | **true**（维持已通过结论） |
| `prototype_ready` | **true** |
| `live_implementation_ready` | **false** |
| `overall` | `accepted_d1_scope_live_deferred` |

B1、B2 阻断已关闭，B3 字段语义已按返工合同对齐；未发现新的可复现回归。未接真实 `CameraProvider`、UID lease、GPU 预算属于已声明的 D2 边界，不据此否定 D1 设计或 CPU 原型范围。

## 1. B1：sidecar 严格 bool、必需字段、计数、矛盾拒绝

**通过。**

- 原反例 `{"schema":"tmr-dynamic-order-trace-terminal-v1","trace_complete":"false"}` 现返回 `complete=false`、`reason=invalid_terminal_marker`。
- `trace_complete` 为 `"false"`/`"true"`/`1`/`0` 均 incomplete；只有真实 `bool True` 可为 complete。
- 矛盾状态（complete 同时 `trace_error` 非空、`trace_stopped=true`、或 `trace_stop_reason` 非空/空串）均 incomplete。
- 必需字段缺失、计数非非负整数/bool、`trace_rows > trace_max_rows`、`trace_bytes > trace_max_bytes`、非法 budget/digest 均 incomplete。
- 真实审计写出的合法完整 marker 仍读为 `complete=true, reason=null`；删除可选 `trace_path_sha256`/`terminal_path_sha256` 后仍为 complete，未出现“全部拒绝”。

独立用例：4 个非 bool、4 个矛盾、18 个缺失/非法（高于套件内 4/4/9，额外覆盖 budget 与 digest）。

## 2. B2：实际 UTF-8 sidecar <= 1024

**通过。**

- 837 字符合法长路径（记录套件为 832；临时目录前缀不同）：marker 422 B，计数器 422 B，`complete=true`。
- 688 UTF-8 字节 Unicode 路径（记录为 680）加 1200 UTF-8 字节错误文本：marker 1016 B，计数器 1016 B，`trace_error=1`，`complete=false`。
- 两种情况均满足 `st_size <= 1024` 且 `trace_terminal_marker_bytes == st_size`；路径改为固定 sha256 摘要后不再随路径长度膨胀。

## 3. B3：truncated 对应 incomplete

**通过。**

- 10 行 + `cell_summary_total=20`：`truncated=true`、`incomplete=true`、`total_conflict=false`。
- 65 行截到 64：两项均 true；64 行完整：两项均 false；显式 total 冲突仍两项均 true。
- 未改变 64 容量、scope、hit window 或 total 下界语义。

## 4. 独立运行与来源证据

- `python scripts/test_dynamic_order_design.py` 单次：**48 passed / 0 failed / 48 total**；checks、limits、计数与 `terminal_measurements` 与 `cpu_results.json` 完全一致（仅计时字段变化）。
- `hash_manifest.json`：20/20 文件 sha256 与字节数匹配当前树。
- `pre_edit_manifest.json`：两个 pre-edit 快照匹配，两个当前源码均不同于 pre-edit，五个 revision-1/baseline 参考文件未被修改。
- 三段 patch 从空目录重放：`dynamic_order_task.patch` → `revision1_task.patch` → `revision2_task.patch`，三阶段 rc=0，两文件逐字节等于快照/当前树（`89185f6d…`/`20dacee4…` → `b6bc2224…`/`78591852…` → `b9a6070b…`/`8b944229…`）。

## 5. 不宣称

- 不宣称 SVC-D1 live 接线、真实 `CameraProvider` 接纳 adapter、train-only UID lease、GPU 完成/锁序或 0.1 s 预算可达；`live_implementation_ready=false`。
- 不宣称任意绕过新入口直接调用旧 `DynamicVoxelMap.update` 已被保护；不宣称 unknown provenance 根因；未重开 SVC-F/STOP/fixed40 或旧 CPU 集合。
- 不追加源码扫描或泛化测试；本轮只运行 48 项一次及 B1/B2/B3 定点反例。

## 6. 证据

`output/s6/tmr_preflight/dynamic_order_design_revision2_review/`

- `independent_checks.py` / `independent_checks.json`：B1/B2/B3、manifest、patch replay
- `cpu_output_rerun.txt` / `cpu_rerun.json`：48 项单次复跑与记录结果对比
- `reviewer_checks.txt`：命令、结果、边界摘要
- `review_evidence_manifest.json`：证据文件 sha256 清单
