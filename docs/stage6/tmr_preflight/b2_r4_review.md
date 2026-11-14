# B2-R4 独立审查（Reviewer，2026-10-28）

> 入口：比例补充（2/72、5/72、21/2634、两点判断）的短审查见 `b2_r4_ratio_review.md`，裁定“通过，需小幅文字修正”。下文为前次全面审查，保持不变。

审查对象：`docs/stage6/tmr_preflight/b2_r4_report.md`、`output/s6/tmr_preflight/b2_r4/{task.patch,native_task.patch,on/,runs.json,summary.json,analysis/}`，以及当期 `scripts/tm_b2_r4_*.py` 与 FAST-LIVO2 `src/`（只读）。旧 R3/旧阶段未重审。未改实现、实验数据、plan、paper_evidence；未 git 操作、未 ROS/GPU/回放、未装包。复算仅为只读 CPU 计数与时间差检验。

## 裁定

**测量交付通过（无阻断）。** 报告需先按下文 4 项修正措辞再交 Planner；不需要重跑，也不需要新标签或新 bag。

| 项 | 结论 | 依据 |
| --- | --- | --- |
| warm-up 恢复链路 | **通过** | `runs.json` 唯一 ON 且 `ok`；start/end 各 1，clears 2，退出 6.2496 s（seq 238）；`ready` seq 240；首个 confirmed seq 246（6.4495 s）；free 119 + 有效 172 = LIO 291。 |
| 人物响应 | **通过** | 10 s 人工 person 掩膜内 3 个 `person_valid` 点，深度差 −0.031/−0.077/−0.087 m，dt −33.6 ms（`label_check.csv`）。7.25 s 精确人物为自动投影，无人工标签，只作佐证。 |
| 已知静态处确认/main 删除目标 0 | **未通过** | 8 s 人工 static 掩膜内 2 个 `static_valid` 点（d−z −0.068/−0.094 m）。第一点余量 32 mm，第二点余量仅 6 mm。 |

## 已核对（通过）

- **审计只在真实删除时写入。** `native_task.patch` 的 `removed_points` 写在 eligible 且 `swap` 之后（FAST-LIVO2 `src/dyn_cleanup_core.cpp:150–158`）。记录数 1157 = main 1041 + ancestor 116，`removed_audit_complete=true`。`executed_cells` 与 prune 区域仍只对 main 写入，ancestor 不扩展，语义未变；`requested_cells` 未被当作删除量。
- **检测与 warm-up 未改。** `prepare/dirty_baseline.json` 中 detector/core/LIVMapper 哈希不变，仅 `dyn_cleanup*` 三个文件变化，与 native 补丁一致。`WARMUP_SEC=6.0`、投票与清理未变。
- **标签读取规则正确。** `scripts/tm_b2_r4_label_check.py:134` 为 `static=(sm>0)&~person`；person 优先；边缘用 5×5 膨胀腐蚀（`:137–138`）；深度 patch 要求 ≥23 有效、MAD≤0.02、极差≤0.1 m，比较容差 0.1 m（`:37`，`:181–210`）；位姿按图像时间插值（`:144`）。外部复算 8/10/12 s 计数与报告表完全一致。
- **匹配。** D5 与 `RGB header+0.1` 差 −33.3/−33.6/−33.3 ms，均在 50 ms 内。±50 ms 内每个标签只有 1 个候选（10/12 s 的另一候选距目标 >50 ms），“点数最多”规则实际未生效。

## 必要修正（文档层，非阻断）

1. **source-seq 关联语义过强（报告 `:16`、`:43`；plan §B2-R4 “581 条…对应”）。** `LIVMapper.cpp:334/494` 在 `stateEstimationAndMapping()` 内调用 `publish_frame_world`，随后 `noteCloudPublished` 写入 `source_stamp = last_source_stamp_`（FAST-LIVO2 `src/dyn_cleanup.cpp:144–149`）。该值只在 `LIVMapper.cpp:613` 的每轮末尾 `noteSourceStamp` 中更新。因此发布时拿到的是上一轮完成的 LIO 时间，可能滞后一拍。数据上，581 个 seq 只有 435 个不同 source；与 `fastlivo_mat_out.txt` 对齐时，位移 0 仅约 50%，位移 ±1 各约 75%，无法判定。报告 `:43` 的 “0.0 ms” 是构造性结果：VIO 迭代的 source 即图像时间+0.1 s，不能证明关联正确。
   *修法：* 报告改为“发布时最近完成的 LIO 源时间，可能滞后 ≤1 轮（相邻差 ≤67 ms）”，删除“同源对应”，并不把 0.0 ms 当同步证据。
   *影响：* 三项结论不变。8 s 静态点不随 33–67 ms 移动；标签位姿按图像时间取；warm-up 退出由 D5 自身 header 计数（free 119）独立一致。

2. **遗漏一条 ancestor 静态参考删除（报告 `:25`、`:53–64`）。** `analysis/removed_points.csv`：13.1587 s，seq 514，departure 段，role=ancestor，cell `64;-6;26`，距静态参考 0.092 m。`summary.json` 的 `removed_static_points=2`（main 1 + ancestor 1）。
   *修法：* 单列为“疑似、无同刻人工标签”，与 main@11.525 同等处理。

3. **掩膜统计措辞不准（报告 `:37–39`、`:63`）。** 12 s static 掩膜内 5 点为 3 个深度边缘 unknown + 2 个深度不匹配，不是“均为深度不匹配”；10 s static 掩膜内 5 点为 3 个深度不匹配 + 2 个深度边缘；8 s static 掩膜内 4 点为 2 个 static_valid + 2 个深度边缘。深度边缘点按规则计 unknown，报告应注明它们不计入误报。

4. **“直接确认静态点”改为“按 0.1 m 规则判 static_valid”（报告 `:39`、`:63`；plan 表“至少一个点距人物三维参考约 1.51 m”）。** 第二点余量仅 6 mm，且其距人物参考为 0.164 m（`label_check.csv`）。两点距离都应列出。

另：事件分类 `scripts/tm_b2_r4_event_frames.py:193–195` 用 0.15 m，标签核对用 0.1 m，报告应注明各自容差。

## 静态安全目标（分列）

- **已标帧 8 s：** 至少 1 个确认静态误报（−0.068 m，稳健）；按 0.1 m 规则共 2 个。**目标 0 未达成。**
- **10 s、12 s：** `static_valid`=0，无标签支持的静态误报。
- **3D 邻域：** 21 点 / 14 消息 / 17 唯一格（4 精确 + 13 近邻）不计为已证误报。3D 参考（M3 327 格 / 390 端点，0.1 m）不覆盖 8 s 两点（距 0.26/0.52 m），因此不能作为负证据。2D 人工静态范围与 3D 参考语义不同，报告应明说。
- **main@11.525 与 ancestor@13.159：** 疑似，未证。
- **6.45–7.0 s：** 10 条 confirmed 消息 / 86 点，无人工标签，记 unknown，不判。

## 后续

本轮不修改实现或数据。若 Planner 决定下一轮消除 source 滞后，最小修法是在 `LIVMapper` 发布前记录本轮的 `last_lio_update_time`（或把 `noteSourceStamp` 提前到 `stateEstimationAndMapping()` 之前），再开新一轮 ON。该决定属于 Planner，本审查不要求。
