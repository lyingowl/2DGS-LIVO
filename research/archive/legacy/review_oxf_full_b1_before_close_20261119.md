# Review.md — 当前有效审查结论（索引）

> 2026-11-14 瘦身：原 132 KB 累积正文已**逐字**归档至 [review_before_slim_20261114.md](review_before_slim_20261114.md)（更早轮次见 [review_history.md](review_history.md)）。
> 本文件今后只放**最近一轮**独立审查结论的摘要（≤ 1 屏）+ 下表索引；每轮关闭后，把上一轮摘要从这里移入归档并在表中追加一行。
> 自 GS-A5 起各轮完整审稿（GS-A5…A8、TB-N、OFF-Q、EXT-G1、CROSS-*、DYN-V1、AUDIT-18+、Oxford）见 [实验索引](../../experiments/INDEX.md) 与各 `docs/**/*_review*.md`。
> 命名/章节规范见 [research/naming.md](../../naming.md)。

## 最近一轮

2026-11-19 UTC，**OXF-RAM-FIX closed**。[独立只读审查](../../../docs/graduation/oxf_ram_fix_review.md)（子代理 `824b1afb-8d30-4a9d-8efe-e76a38c48a57`）裁定 **`ACCEPT`**（[oxf_ram_fix_report.md](../../../docs/graduation/oxf_ram_fix_report.md) 正文与原始 JSON 100% 数值对齐，零勘误）。科学裁定：确认 `FAST-LIVO2` 线性匿名堆增长主因为 `Feature::img_` 在无淘汰 `VIOManager::feat_map` 中锚定整帧 `1440×1080` `cv::Mat`（叠加 `!add_flag` `patch_temp` 与 `!normal_en` `warp_map` 泄漏及 `vio.cpp:1854` 形参遮蔽）；显式 opt-in `vio/feat_map_max_frame_age=400`（默认 `0` 关闭，向后兼容）+ `malloc_trim(0)` 在单次 `361 s` 受控运行（`20261119T_oxf_ram_fix`，`exit 0`）中将 `fast_livo` 峰值 `Pss` 从 `11,210.132 MiB` 压至 `1,279.691 MiB`（`-88.6%`）、晚段斜率 `-0.0218 MiB/s`、最低 `MemAvailable = 9,069.645 MiB`，且前 `0–287 s` 轨迹 SE3 对齐 RMSE 仅 `7.42 mm`。同次运行完整通过 B0 全窗口派生（`6,725` KF / `3,743` clouds，覆盖 `first_kf` 至 `last_out`）、同流双臂 trace（Legacy `180` 自锁 vs GATE `249` 直达末尾）与 `128/128` 留出帧 replay 元数据零泄漏；训练期缓存隔离、跨运行几何与 B1 GPU 训练仍为 `not_measured`（待 Planner/用户另批）。[Architect checkpoint](../../../docs/arch/oxf_ram_fix_checkpoint.md) `ok`。

## 归档索引（原文顺序，标题含日期/审查者/范围）

| 审查 | 原文 |
|---|---|
| OXF-RAM-OBS及此前索引 | [archive](review_oxf_ram_fix_before_close_20261119.md) |
| OXF-RAM及此前索引 | [archive](review_oxf_ram_obs_before_close_20261118.md) |
| R1及此前索引 | [archive](review_oxf_ram_before_close_20261118.md) |
| B0预检停及此前索引 | [archive](review_oxf_full_b0_r1_before_close_20261118.md) |
| OXF-HOLE及此前索引 | [archive](review_oxf_full_b0_before_close_20261118.md) |
| OXF-GATE/DOMAIN及结案前索引 | [archive](review_oxf_hole_before_close_20261118.md) |
| OXF-ENTRY及结案前索引 | [archive](review_oxf_cpu_before_close_20261117.md) |
| GS-B8 独立审查：Arm D 解锁 + 轻量 R4，两 seed 四跑（2026-11-03，只读 CPU，四项，无算法阻断） | [archive](review_before_slim_20261114.md#gs-b8-独立审查arm-d-解锁--轻量-r4两-seed-四跑2026-11-03只读-cpu四项无算法阻断) |
| GS-B6 独立审查：两 seed、两对四跑（2026-11-03，只读 CPU，四项限缩，无算法阻断） | [archive](review_before_slim_20261114.md#gs-b6-独立审查两-seed两对四跑2026-11-03只读-cpu四项限缩无算法阻断) |
| GS-B5 独立审查：在线 32 代表视角回放与 B1 重复对照（2026-11-02，只读 CPU，无算法阻断；四项文档返修已定点关闭） | [archive](review_before_slim_20261114.md#gs-b5-独立审查在线-32-代表视角回放与-b1-重复对照2026-11-02只读-cpu无算法阻断四项文档返修已定点关闭) |
| GS-B4 独立审查：噪声修正 + 全历史/代表池离线回放（2026-11-02，只读 CPU，条件通过 → 同会话返修关闭） | [archive](review_before_slim_20261114.md#gs-b4-独立审查噪声修正--全历史代表池离线回放2026-11-02只读-cpu条件通过--同会话返修关闭) |
| GS-B3 R1/R2/R3 独立审查（2026-11-02，只读 CPU） | [archive](review_before_slim_20261114.md#gs-b3-r1r2r3-独立审查2026-11-02只读-cpu) |
| GS-B2 + D2-A′ 独立审查（2026-11-02，只读 CPU） | [archive](review_before_slim_20261114.md#gs-b2--d2-a-独立审查2026-11-02只读-cpu) |
| GS-B1 独立审查（2026-11-02，只读 CPU） | [archive](review_before_slim_20261114.md#gs-b1-独立审查2026-11-02只读-cpu) |
| GS-Q6-D 独立审查（2026-11-02，只读 CPU） | [archive](review_before_slim_20261114.md#gs-q6-d-独立审查2026-11-02只读-cpu) |
| GS-Q5 大尺度低 opacity 盘片贡献对照独立审查（2026-11-01，只读 CPU） | [archive](review_before_slim_20261114.md#gs-q5-大尺度低-opacity-盘片贡献对照独立审查2026-11-01只读-cpu) |
| GS-Q4 固定终点全图诊断独立审查（2026-11-01，只读 CPU） | [archive](review_before_slim_20261114.md#gs-q4-固定终点全图诊断独立审查2026-11-01只读-cpu) |
| GS-Q3 同终点质量读数独立审查（2026-10-31，只读 CPU） | [archive](review_before_slim_20261114.md#gs-q3-同终点质量读数独立审查2026-10-31只读-cpu) |
| GS-S3 同轮返修关闭（2026-10-30，CPU-only） | [archive](review_before_slim_20261114.md#gs-s3-同轮返修关闭2026-10-30cpu-only) |
| GS-S2 新帧单次首更优先独立审查（2026-10-30） | [archive](review_before_slim_20261114.md#gs-s2-新帧单次首更优先独立审查2026-10-30) |
| GS-Q2 修后固定40图质量基线独立审查（2026-10-30） | [archive](review_before_slim_20261114.md#gs-q2-修后固定40图质量基线独立审查2026-10-30) |
| GS-P1 标定主点投影独立审查（2026-10-30） | [archive](review_before_slim_20261114.md#gs-p1-标定主点投影独立审查2026-10-30) |
| GS-Q1-R2 CUDA 就绪后单次补齐独立复核（2026-10-30） | [archive](review_before_slim_20261114.md#gs-q1-r2-cuda-就绪后单次补齐独立复核2026-10-30) |
| GS-Q1-R 160 s 端点补齐独立复核（2026-10-30） | [archive](review_before_slim_20261114.md#gs-q1-r-160-s-端点补齐独立复核2026-10-30) |
| GS-Q1 独立复核摘要（2026-10-29） | [archive](review_before_slim_20261114.md#gs-q1-独立复核摘要2026-10-29) |
| B2-R8 收口摘要（2026-10-29） | [archive](review_before_slim_20261114.md#b2-r8-收口摘要2026-10-29) |
| B2-R7 最新审查（2026-10-29） | [archive](review_before_slim_20261114.md#b2-r7-最新审查2026-10-29) |
| B2-R6 最新审查（2026-10-29，最终） | [archive](review_before_slim_20261114.md#b2-r6-最新审查2026-10-29最终) |
| B2-R5 最新审查（2026-10-28） | [archive](review_before_slim_20261114.md#b2-r5-最新审查2026-10-28) |
| B2-R4 最新审查（2026-10-28） | [archive](review_before_slim_20261114.md#b2-r4-最新审查2026-10-28) |
| B2-R3 审查（2026-10-28，历史） | [archive](review_before_slim_20261114.md#b2-r3-审查2026-10-28历史) |
| T-M1～T-M4 最新Coder交付复审（2026-10-17） | [archive](review_before_slim_20261114.md#t-m1t-m4-最新coder交付复审2026-10-17) |
| 训练失效归因审查（2026-10-15） | [archive](review_before_slim_20261114.md#训练失效归因审查2026-10-15) |
| E-S6-R3/T-OR 最新修改独立复审（2026-10-15） | [archive](review_before_slim_20261114.md#e-s6-r3t-or-最新修改独立复审2026-10-15) |
| Q1-R 与遗忘分层最新复审（2026-10-09） | [archive](review_before_slim_20261114.md#q1-r-与遗忘分层最新复审2026-10-09) |
| E-S6-R3/G1 补充实验独立复审（2026-10-14） | [archive](review_before_slim_20261114.md#e-s6-r3g1-补充实验独立复审2026-10-14) |
| Q1-R 之前的审查 | [archive](review_before_slim_20261114.md#q1-r-之前的审查) |
| 仍有效的历史边界 | [archive](review_before_slim_20261114.md#仍有效的历史边界) |
| Q0 W1–W4 返工复审（2026-10-07） | [archive](review_before_slim_20261114.md#q0-w1w4-返工复审2026-10-07) |
| Q1 序贯评测实现复审（2026-10-07） | [archive](review_before_slim_20261114.md#q1-序贯评测实现复审2026-10-07) |
| 现行方法论底线 | [archive](review_before_slim_20261114.md#现行方法论底线) |
| GS-S1 独立审查（2026-10-30，只读 CPU） | [archive](review_before_slim_20261114.md#gs-s1-独立审查2026-10-30只读-cpu) |
| GS-S4 独立审查（2026-10-31，只读 CPU） | [archive](review_before_slim_20261114.md#gs-s4-独立审查2026-10-31只读-cpu) |
| GS-B7 独立四项审查（2026-11-03，Claude Sonnet 5.5，只读） | [archive](review_before_slim_20261114.md#gs-b7-独立四项审查2026-11-03claude-sonnet-55只读) |
| GS-B9 独立四项审查（2026-11-03，Claude Code Haiku 5.5，safe-mode，只读 CPU） | [archive](review_before_slim_20261114.md#gs-b9-独立四项审查2026-11-03claude-code-haiku-55safe-mode只读-cpu) |
| GS-B10 独立四项审查（2026-11-03，Claude Code Haiku 5.5，只读 CPU） | [archive](review_before_slim_20261114.md#gs-b10-独立四项审查2026-11-03claude-code-haiku-55只读-cpu) |
| GS-A1 独立审查（2026-11-04，Claude Code Haiku，只读 CPU） | [archive](review_before_slim_20261114.md#gs-a1-独立审查2026-11-04claude-code-haiku只读-cpu) |
| GS-A2 独立四项审查（2026-11-05，临时代权：agy Gemini 3.8 Flash，只读 CPU） | [archive](review_before_slim_20261114.md#gs-a2-独立四项审查2026-11-05临时代权agy-gemini-38-flash只读-cpu) |
| GS-A3 独立四项审查（2026-11-05，临时代权：agy Gemini 3.8 Flash，只读 CPU） | [archive](review_before_slim_20261114.md#gs-a3-独立四项审查2026-11-05临时代权agy-gemini-38-flash只读-cpu) |
| GS-A4 独立四项审查（2026-11-06，临时代权：agy Gemini 3.8 Flash，只读 CPU） | [archive](review_before_slim_20261114.md#gs-a4-独立四项审查2026-11-06临时代权agy-gemini-38-flash只读-cpu) |
