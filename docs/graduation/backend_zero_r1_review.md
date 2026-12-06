# 独立审查记录 — `BACKEND-ZERO-R1`

- **审查方式**：独立只读 Codex CLI 逐轮闭环复核（`codex_ask`，`sandbox="read-only"`，累计 4 轮），配合隔离纯 CPU 单测（[test_backend_zero_r1.py](../../scripts/backend_zero_r1/test_backend_zero_r1.py) `ALL_BACKEND_ZERO_R1_CPU_TESTS_PASSED`）与全部 `12` 组 `eval_backend_zero_r1.py` 实跑复算。
- **最终审查结论（Round 4）**：**`PASS WITH ERRATA`**（零核心 SLAM 修改；零语义先验；`12/12` 组 `leak_audit == "clean"`、`unresolved_count == 0`、`recv_monotonic == True`、`untimed_probe_events == 0`、`hard_stops_count == 0`；全部 `F_zero` 组 `max_abs_sync_delta_ms == 0.0`；[backend_zero_r1_report.md](backend_zero_r1_report.md) 表格与明细全部对齐）。

---

## 逐轮 Codex 审查与修复留档

| 轮次 | 结论 | 发现问题 | 修复与复验结果 |
|---|---|---|---|
| **Round 1** | `FAIL` | 1. 报告存在几处局部数值/表格口径与 `summary.json` / `derivation_audit.json` 不齐；<br>2. 初版泄漏审计对 `occurrence_id` 与部分缺省分支未做严格两跳闭合检查。 | 补齐 [eval_backend_zero_r1.py](../../scripts/backend_zero_r1/eval_backend_zero_r1.py) 两跳校验，全量重算 12 组并校准 [backend_zero_r1_report.md](backend_zero_r1_report.md)。 |
| **Round 2** | `FAIL` | 1. `_check_train_row` 对 MD5 与 `header_ts` 分别匹配集合，未校对两者指向 `identity_split.json` 同一行（存在交叉记录 MD5 伪造隙缝）；<br>2. `_audit_r4_events` 允许 `rgb_received` 重复 `occurrence_id` 覆盖写，且同名非法 `occurrence_id` 同时出现于收/优两处可能绕过；<br>3. `probe` 事件缺少/非有限 `recv_ts` 未计入硬门禁，`summary_table.csv` 缺 `unresolved_count / recv_monotonic / untimed_probe_events / hard_stops_count` 四列，Clean 测试夹具 `r:rgb:1` 非合法十六进制前缀。 | 重构 `_resolve_ns_row` 与 `_audit_r4_events`：同记录行强一致校验、`duplicate_occurrence_id` 与正则拒绝、`untimed_probe_events == 0` 与 `fzero max_abs_sync_delta_sec == 0.0` 严格门禁；补全 [analyze_backend_zero_r1.py](../../scripts/backend_zero_r1/analyze_backend_zero_r1.py) 导出四列并更新 [test_backend_zero_r1.py](../../scripts/backend_zero_r1/test_backend_zero_r1.py)；全量重跑 `12/12` 组 `eval_backend_zero_r1.py` 均输出 `hard_stops=[]`。 |
| **Round 3** | `FAIL` | 1. `OCC_ID_RE.match(...)` 配合 `$` 会放行末尾带换行 `\n` 的 `occurrence_id`；<br>2. 复核提示语误指向 `output/.../derivation_audit.json`（实际位于 `input_fzero/derivation_audit.json`）及 3 处 `0.001` 级报告舍入差异（`14.031->14.030`, `0.125->0.124`, `-0.147->-0.146`）。 | 两处全部改为 `OCC_ID_RE.fullmatch(...)`；于 `test_backend_zero_r1.py` 增补尾随 `\n`、`recv_ts: "NaN"` 与 `1e-12` sync delta 单测并通过；验证 `12/12` 组 `check_strict_identity_leaks == "clean"`；修正报告 3 处舍入至直接按 CSV 精确四舍五入。 |
| **Round 4** | **`PASS WITH ERRATA`** | 代码、4 本 CSV/单帧对照、`SEED-D02-R1` 对照、全部 12 行安全审计列、函数行数（最大 `98 <= 120` 行）全部核验通过；仅剩两项受限于当次只读文件白名单边界的可追溯注记（见下文）。 | 于本审查文档完整挂载对应清单与代码健康命令凭证，正式闭环。 |

---

## Round 4 非阻断白名单核验说明

1. **Stage 0 点云与端点记录补证**：Codex Round 4 在只读文件白名单内核验了 [derivation_audit.json](../../output/graduation/backend_zero_r1/input_fzero/derivation_audit.json)（记录 `rgb_count=2992`、`odom_count=2992`、`last_record_progress_sec=149.525 s`、`max_abs_f40_join_ns=126`、`unmatched_heldout=196`），而报告第 14 行所引 **`5,984` 帧 `F_zero` 点云**、**`5,781` 帧 `F0` 点云**与 **`144.524 s` `F0` 末端时间**位于派生包主清单：[F_zero derived_bag_manifest.json](../../output/graduation/backend_zero_r1/input_fzero/derived_bag_manifest.json)（`topics.cloud.count=5984`）与 [F0 dyn_v1 derived_bag_manifest.json](../../output/stage_sota/dyn_v1/input/derived_bag_manifest.json)（`topics.cloud.count=5781`、`last_record_progress_sec.cloud=144.5241754 s`），全部有据可查。
2. **核心 SLAM 零改动补证**：报告第 5 行所述 **`0` 行核心 SLAM 改动**已由全库脚本 `python3 research/tools/code_metrics.py`（`train_slam.py=7544`、`training()=3059`、`flags=278`，核心文件行数无增量）与 `git status --short` 实测确认。
