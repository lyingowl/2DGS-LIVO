# B2-R3 独立审查（Reviewer，2026-10-28）

审查对象：`docs/stage6/tmr_preflight/b2_r3_report.md`、`output/s6/tmr_preflight/b2_r3/task.patch`、单次 ON 原始数据与当期实现。旧已通过阶段和旧实验未重审；R3 不评价收益。本轮未跑 ROS/GPU/rosbag，未改 plan、实现或原始数据。

## 裁定

**通过（无阻断）。** 本次单次 ON 的验收项成立：confirmed 发布消息/格 = 0，主支持删除 = 0，有效输入与 free 更新均为 111。下列为普通建议，建议在交 Planner 或正式引用前修正措辞。

## 已核对（通过）

- **发布主入口。** `detector_node.py:572-578` 在 `result` 非空且 warm-up 活跃时把 `conf/cand` 置空、`state=unknown/warmup`。`_emit_unknown`（733）与 `_stale_loop`（798）只发空云，`cleanup_cells` 仅在 `state=='confirmed'` 时填充（641–644 行）。所有 confirmed 路径均受覆盖。
- **计时与清票调用点。** `_process` 在 `core.process` 前调用 `warmup.update`（483），`start/end` 时调用 `clear_dynamic`（487）。`WarmupGate` 仅在首个已接纳且位姿已解析的输入后武装；会话变化只重置计时器（`WarmupGate.update` 54-58）。
- **C++ 清票范围。** `dynamic_cloud_core.cpp:112-122` 只清 `confirmed/first_confirm/stable_count/hit_n/cand_gen/seed_gen`；`free_marks`、`last_occ`、`occ_streak_start`、heap/LRU 保留，符合“保留 free/占据”。
- **二进制一致性。** `libdynamic_cloud_core.so` 的 sha256 为 `a2413b…`，与 `on/node_summary.json` 的 `core_sha256` 一致，并导出 `dc_clear_dynamic`。
- **实际数据。** `node_frames.jsonl` 中 111 帧全为 `unknown/warmup`，`confirmed_points=0`；core 内部 77 帧有确认、最多 40 格，且均只在 `warmup_core_counts` 中。`counters`：`cloud_messages=221`、`lio_accepted=111`、`processed=111`、`publish_errors=0`、`core_errors=0`。`runs.json` 为 `ok:true`。
- **主支持口径。** `tm_b2_r3_run.py:72` 的 `total − ancestor` 正确。外部 `FAST-LIVO2/include/dyn_cleanup_core.h:63` 注明 `lio_points_removed` 已包含 ancestor copy。
- **CPU 复验。** `cpu_warmup_check.py` 本次复跑输出 `CPU_CHECKS_OK`，与 `cpu_warmup_check.log` 一致。

## 普通建议

1. **CPU 检查未经过 `Detector` 接点。** 证据：`cpu_warmup_check.py` 直接调用 `WarmupGate`、`DynamicCloudCore.clear_dynamic()` 与 `process()`，未进入 `_process` / `_publish`。影响：边界 `end` 分支（`detector_node.py:487` 与 572 行附近）以及边界后的发布门控没有被执行，只由阅读确认。`b2_r3_report.md:36`“边界恢复只由该 CPU 检查覆盖”和 `plan.md:4580`“CPU检查已覆盖…会话重置…”应改为“覆盖 WarmupGate 与 core 绑定层”。最小修法：改措辞；如需增强，可对 `Detector._process` 做一个桩化测试（stub rospy/std_msgs）。
2. **“0–6 s 达标”措辞过宽。** 证据：`summary.json` 显示 warm-up 已历时 `5.5175 s`，`end_header_ts=null`，源水位仅到 `+5.85 s`。`b2_r3_report.md:38` 的“结论仅限：0–6 s 冷启动保护达标”应改为“首个有效输入后 5.52 s 内 0 发布、0 删除”，避免与 bag 源时钟混用。
3. **诊断附件无法复现，来源未标注。** 证据：`early_diagnosis.json` 与 `early_confirmed_*.csv` 中的 `on1–on3` 是旧 B2-R 运行，delivery 内无生成脚本；`b2_r3_report.md:8` 的“首帧到首个 confirmed 平移约 0.046 m”在现有文件中找不到首帧 origin 字段，无法复算。`rel_s` 的时间零点也未说明。最小修法：报告中注明这些数字来自旧 on1–on3，并补一行生成脚本或删去不可复算项。
4. **原因排序只能称假设。** 证据：`b2_r3_report.md:7` 把“首批 confirmed 正好落在 free_min_scans=2 + confirm_hits=3 的最早可满足时段”作为“最可能”原因，但没有消融或反证。最小修法：在报告中标注为待验假设，不作为已确认根因。
5. **清理零值来源。** 证据：`cleanup_executed_*=0` 来自 `tm_b2_r3_run.py:65` 对 `status_executed` 的过滤，本轮 `dyn_cleanup.jsonl` 只有 `status_recv 111 / status_skipped 111`（`decision=none`）。零值成立，但 summary 没有直接记录 skipped 计数。最小修法：报告中引用 skipped 111 与 `decision=none`。
6. **会话切换不重置 core 地图。** 证据：节点在会话切换时只清投票（`detector_node.py:487`），未调用 `core.reset()`；此行为早于 R3。最小修法：在报告中写清“会话切换仅重置计时与动态票，free/占据保留”。

## 结论

实现与数据满足本轮合同：warm-up 期间空间证据更新，confirmed 不发布，边界清动态票，主支持删除为零。R3 仅修改了 confirmed 发布门控与边界清票，没有改变旧收益判断。旧裁定维持：“本轮未见定位退化、空场残留点下降趋势、空间占据两降一升、证据偏弱”；175s、Dynamic02 与扩标继续暂缓。
