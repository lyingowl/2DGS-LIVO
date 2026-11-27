# Review.md — 当前有效审查结论（索引）

> 2026-11-14 瘦身：原 132 KB 累积正文已**逐字**归档至 [review_before_slim_20261114.md](review_before_slim_20261114.md)（更早轮次见 [review_history.md](review_history.md)）。
> 本文件今后只放**最近一轮**独立审查结论的摘要（≤ 1 屏）+ 下表索引；每轮关闭后，把上一轮摘要从这里移入归档并在表中追加一行。
> 自 GS-A5 起各轮完整审稿（GS-A5…A8、TB-N、OFF-Q、EXT-G1、CROSS-*、DYN-V1、AUDIT-18+、Oxford）见 [实验索引](../../experiments/INDEX.md) 与各 `docs/**/*_review*.md`。
> 命名/章节规范见 [research/naming.md](../../naming.md)。

## 最近一轮

独立Neon gemini-4-neon-high job job_1795340126293_lwc0zh exit0/125s，会话df577ec6-b267-4b6b-838b-94ff733c01a9，正式裁决PASS_CPU_ENTRY_ONLY / GPU HARD STOP；Architect checkpoint已交。当前无后台、无ROS、0 CUDA，本轮条件480+180额度未消耗。 [正式原文](../../../docs/graduation/oxf_full_b1_r6_review.md)。

OXF-FULL-B1-R6 closed / PASS_CPU_ENTRY_ONLY。Coder d9r2zd外层430s timeout保留；实际脚本80.744s、78/78及持久JSON/报告已交，128 NVS、150梯度相机、双ROI各150与180s guard正常退出/回收已独审核验。此为CPU入口/门禁/分母/回收证据，未测真实GPU训练、全量TLS/LPIPS耗时或恢复。

非阻断勘误：反例拷贝未重绑watermark带来附加失败，不单凭该反例宣称单因素隔离；独审接受且无需重跑。持久JSON路径沿用oxf_full_b1_r5，记录为R6产出，不改名或覆盖。

## 归档索引（原文顺序，标题含日期/审查者/范围）

| 审查 | 原文 |
|---|---|
| R5范围裁决及此前索引 | [archive](review_oxf_full_b1_r6_before_close_20261122.md) |
| R4及此前索引 | [archive](review_oxf_full_b1_r5_before_close_20261122.md) |
| R3补审及此前索引 | [archive](review_oxf_full_b1_r4_before_close_20261122.md) |
| R1宿主尝试及此前索引 | [archive](review_oxf_full_b1_r3_before_close_20261120.md) |
| R2正式CPU签收及此前索引 | [archive](review_before_oxf_full_b1_host_close_20261120.md) |
| R2独审缺失前状态与此前索引 | [archive](review_oxf_full_b1_r2_before_review_20261120.md) |
| R1及此前索引 | [archive](review_oxf_full_b1_r2_before_close_20261119.md) |
| CPU-FIX及此前索引 | [archive](review_oxf_full_b1_r1_before_close_20261119.md) |
| OXF-FULL-B1及此前索引 | [archive](review_oxf_b1_cpu_fix_before_close_20261119.md) |
| FIX及此前索引 | [archive](review_oxf_full_b1_before_close_20261119.md) |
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
