# SVC-D1 revision 2：F5 两个阻断与 F3 预截断字段的最小修复

- 日期：2026-10-23
- 角色：Coder（仅定点修复 revision 1 审查的三个差异）
- 输入：`tm_dynamic_order_design_revision1_review.md/json` 的 B1、B2 及 B3 note；`utils/dynamic_order.py`、`scripts/test_dynamic_order_design.py`、revision 1 证据
- 边界：未启动 ROS/GPU/bag/live/renderer；未改 `plan.md`、旧报告、旧 review、旧交付、旧生产 API；未 commit/push

## 0. 结论

只修复 revision 1 审查的两个 F5 阻断和 F3 预截断字段，不重开已通过的 `design_ready`、核心调度、许可与 commit 语义。`live_implementation_ready` 仍为 **false**。

CPU 单次运行 **48/48 PASS**：原 38 项全部保留并通过，新增 10 项针对这三个差异的真实 helper 反例。未重跑旧实验或旧 CPU 集合（未运行 revision 1 的独立 review 脚本）。

## 1. B1：terminal marker 严格类型与语义

位置：`utils/dynamic_order.py::read_trace_terminal`。

- 只有 `trace_complete` 是真实 `bool` 且为 `True` 才可能 complete；字符串 `"true"`/`"false"`、`0`/`1`、缺失字段一律 incomplete。
- 必需字段必须存在：`trace_complete`、`trace_stopped`、`trace_stop_reason`、`trace_error`、四个 rows/bytes/max 计数、`marker_budget_bytes`；两个路径摘要是可选的有界身份，出现时校验 64 位小写十六进制格式。
- 计数必须是非负、非 bool 的整数，且 `trace_rows <= trace_max_rows`、`trace_bytes <= trace_max_bytes`；负值、bool、越界、缺失均 incomplete。
- `trace_complete=True` 时若 `trace_stopped=True`、`trace_stop_reason` 非 `None`、或 `trace_error` 非 `None`，判为矛盾并返回 incomplete。
- 缺失 marker、非法 JSON、错误 schema 仍返回 incomplete；IO 异常仍不穿透（原 F4 路径未改）。
- 正常审计运行写出的合法完整 marker 仍可读为 complete；不带可选路径摘要、但语义/计数完整的 marker 也可读，避免“全部拒绝”。反例覆盖 4 个非 bool 值、4 个矛盾组合、9 个非法计数/缺字段组合。

## 2. B2：sidecar 按实际 UTF-8 字节 <= 1024

位置：`utils/dynamic_order.py::DynamicOrderAudit._write_terminal_locked` 及新增的有界序列化 helper。

- 不再写入无界的 `trace_path`/`terminal_path` 绝对路径；改存固定 64 字符的 `trace_path_sha256` 和 `terminal_path_sha256`，路径长度不再影响 marker 大小。
- 使用 `ensure_ascii=False` 的 UTF-8 JSON；`trace_error` 通过实际序列化字节数二分收缩，必要时退到紧凑 fallback。预算常量仍为 1024，未增加。
- 写盘前后 `trace_terminal_marker_bytes` 与文件 `st_size` 一致；超限不会再发生。
- 实测：正常停止 marker 429 B；审查所用 832 字符合法路径 marker 422 B；680 UTF-8 字节 Unicode 路径加 1200 UTF-8 字节错误文本的 marker 1016 B，均 <= 1024。
- `read_trace_terminal` 在路径摘要出现时校验其格式；`DynamicOrderAudit` 的 docstring 已改为“至多 1 KiB UTF-8 字节”的真实表述。

## 3. B3：预截断摘要同时标 incomplete

位置：`utils/dynamic_order.py::DynamicOrderAudit.record`。

- `cell_summaries_incomplete` 改为 `bool(total_conflict or truncated)`，不再只由 total 冲突决定。
- 10 行 + `cell_summary_total=20`：`cell_summaries_truncated=True`、`cell_summaries_incomplete=True`。
- 65 行截到 64：两项均为 true；64 行完整：两项均为 false；显式 total 冲突仍为 true。
- 未改 64 容量、scope、hit window 或 total 下界语义。

## 4. CPU 结果

命令：

```bash
python scripts/test_dynamic_order_design.py
```

机器结果：**48 passed / 0 failed / 48 total**；原始 JSON 在 `cpu_results.json`，stdout 在 `cpu_output.txt`。

新增 10 项：

- `terminal_valid_complete_marker_reads_complete`
- `terminal_complete_marker_without_optional_digests_reads_complete`
- `terminal_non_bool_complete_incomplete`
- `terminal_contradictory_complete_incomplete`
- `terminal_missing_or_invalid_counts_incomplete`
- `terminal_long_legal_path_within_budget`
- `terminal_unicode_path_and_error_within_budget`
- `pretruncated_summary_sets_incomplete`
- `truncated_65_summary_sets_incomplete`
- `complete_64_summary_not_incomplete`

仍使用真实 `DynamicVoxelMap`、`build_evidence`、`StopGate/run_guarded`、`admit_train_frame`、`commit_admitted_observation`、`DynamicOrderAudit`；未 mock 被测 helper，未启动 ROS/GPU/bag。

## 5. 交付、快照与可顺序重放

证据目录：`output/s6/tmr_preflight/dynamic_order_design/revision2/`

- `original_snapshot/` + `pre_edit_manifest.json`：编辑前两源码快照与程序生成 SHA-256/字节数。
- `revision2_task.patch`：相对 revision 1 两源码的最小修复 patch。
- `patch_replay.txt`：从空目录依次重放 `dynamic_order_task.patch` → `revision1_task.patch` → `revision2_task.patch`，三个阶段的 rc=0，且每阶段两文件 SHA-256 与快照/当前树逐字节相等。
- `cpu_results.json` / `cpu_output.txt`：48/48 机器结果与原始 stdout。
- `source_snapshot_after/`：修复后源码与报告快照。
- `hash_manifest.json`：程序生成的交付清单与 SHA-256（不含 manifest 自身和 stdout）。
- `delivery.md`：简短交接。

未覆盖或修改首版 `dynamic_order_design/`、revision 1 目录、revision 1 报告/review、`plan.md` 或原 dirty 基线。

## 6. 明确不宣称

- 不宣称 SVC-D1 完成、prototype 全部关闭、live 接线完成、GPU/0.1 s 预算可达或动态候选质量改善。
- 不宣称绕过新入口直接调用 `DynamicVoxelMap.update` 已被保护；D2 条件保持。
- 不宣称 unknown provenance 根因；未重开 SVC-F/STOP/fixed40。
- `live_implementation_ready=false` 保持不变；本轮仅 CPU、patch 与证据。
