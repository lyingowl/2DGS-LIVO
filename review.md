# Review.md — 当前有效审查结论（索引）

> 2026-11-14 瘦身：原 132 KB 累积正文已**逐字**归档至 [review_before_slim_20261114.md](research/archive/legacy/review_before_slim_20261114.md)（更早轮次见 [review_history.md](research/archive/legacy/review_history.md)）。
> 本文件今后只放**最近一轮**独立审查结论的摘要（≤ 1 屏）+ 下表索引；每轮关闭后，把上一轮摘要从这里移入归档并在表中追加一行。
> 自 GS-A5 起各轮完整审稿（GS-A5…A8、TB-N、OFF-Q、EXT-G1、CROSS-*、DYN-V1、AUDIT-18+、Oxford）见 [实验索引](research/experiments/INDEX.md) 与各 `docs/**/*_review*.md`。
> 命名/章节规范见 [research/naming.md](research/naming.md)。

## 最近一轮

**OXF-ENTRY，2026-11-17 UTC：closed_limited / accept_with_limits。** [Gemini初审](docs/graduation/oxf_entry_review_gemini.md)成功；Go月额耗尽后由未参与设计/实现/猜想的[独立Codex定点关闭](docs/graduation/oxf_entry_review_codex_close.md)，非Gemini复审。CPU/账本及单位/时间覆盖解释已关闭。

接收seed1/partial/raw→processed NVS、render-only FPS及独立TLS受限读数；completed4435（旧2139）、历史归属unknown、checkpoint后TypeError/guard124非正常成功、Planner误中断/用户补偿和保守353.170320234<430s限制保留。不支持SOTA/normal因果/全流程FPS。Architect waiver已交，无运行任务。[完整报告/合同与角色链](research/experiments/closed/OXF-ENTRY/meta.md)保留。

[两张下一CPU卡](docs/graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package)待用户批准，未执行；2026-11-17已按真实外接归档清单恢复5处引用，当前全局new_broken=0；审查当时5缺口保留为历史，见[DEC-011](research/decisions.md#dec-011-先恢复外接归档引用再提交git)。

## 归档索引（原文顺序，标题含日期/审查者/范围）

| 审查 | 原文 |
|---|---|
| GS-B8 独立审查：Arm D 解锁 + 轻量 R4，两 seed 四跑（2026-11-03，只读 CPU，四项，无算法阻断） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b8-独立审查arm-d-解锁--轻量-r4两-seed-四跑2026-11-03只读-cpu四项无算法阻断) |
| GS-B6 独立审查：两 seed、两对四跑（2026-11-03，只读 CPU，四项限缩，无算法阻断） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b6-独立审查两-seed两对四跑2026-11-03只读-cpu四项限缩无算法阻断) |
| GS-B5 独立审查：在线 32 代表视角回放与 B1 重复对照（2026-11-02，只读 CPU，无算法阻断；四项文档返修已定点关闭） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b5-独立审查在线-32-代表视角回放与-b1-重复对照2026-11-02只读-cpu无算法阻断四项文档返修已定点关闭) |
| GS-B4 独立审查：噪声修正 + 全历史/代表池离线回放（2026-11-02，只读 CPU，条件通过 → 同会话返修关闭） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b4-独立审查噪声修正--全历史代表池离线回放2026-11-02只读-cpu条件通过--同会话返修关闭) |
| GS-B3 R1/R2/R3 独立审查（2026-11-02，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b3-r1r2r3-独立审查2026-11-02只读-cpu) |
| GS-B2 + D2-A′ 独立审查（2026-11-02，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b2--d2-a-独立审查2026-11-02只读-cpu) |
| GS-B1 独立审查（2026-11-02，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b1-独立审查2026-11-02只读-cpu) |
| GS-Q6-D 独立审查（2026-11-02，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-q6-d-独立审查2026-11-02只读-cpu) |
| GS-Q5 大尺度低 opacity 盘片贡献对照独立审查（2026-11-01，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-q5-大尺度低-opacity-盘片贡献对照独立审查2026-11-01只读-cpu) |
| GS-Q4 固定终点全图诊断独立审查（2026-11-01，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-q4-固定终点全图诊断独立审查2026-11-01只读-cpu) |
| GS-Q3 同终点质量读数独立审查（2026-10-31，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-q3-同终点质量读数独立审查2026-10-31只读-cpu) |
| GS-S3 同轮返修关闭（2026-10-30，CPU-only） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-s3-同轮返修关闭2026-10-30cpu-only) |
| GS-S2 新帧单次首更优先独立审查（2026-10-30） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-s2-新帧单次首更优先独立审查2026-10-30) |
| GS-Q2 修后固定40图质量基线独立审查（2026-10-30） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-q2-修后固定40图质量基线独立审查2026-10-30) |
| GS-P1 标定主点投影独立审查（2026-10-30） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-p1-标定主点投影独立审查2026-10-30) |
| GS-Q1-R2 CUDA 就绪后单次补齐独立复核（2026-10-30） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-q1-r2-cuda-就绪后单次补齐独立复核2026-10-30) |
| GS-Q1-R 160 s 端点补齐独立复核（2026-10-30） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-q1-r-160-s-端点补齐独立复核2026-10-30) |
| GS-Q1 独立复核摘要（2026-10-29） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-q1-独立复核摘要2026-10-29) |
| B2-R8 收口摘要（2026-10-29） | [archive](research/archive/legacy/review_before_slim_20261114.md#b2-r8-收口摘要2026-10-29) |
| B2-R7 最新审查（2026-10-29） | [archive](research/archive/legacy/review_before_slim_20261114.md#b2-r7-最新审查2026-10-29) |
| B2-R6 最新审查（2026-10-29，最终） | [archive](research/archive/legacy/review_before_slim_20261114.md#b2-r6-最新审查2026-10-29最终) |
| B2-R5 最新审查（2026-10-28） | [archive](research/archive/legacy/review_before_slim_20261114.md#b2-r5-最新审查2026-10-28) |
| B2-R4 最新审查（2026-10-28） | [archive](research/archive/legacy/review_before_slim_20261114.md#b2-r4-最新审查2026-10-28) |
| B2-R3 审查（2026-10-28，历史） | [archive](research/archive/legacy/review_before_slim_20261114.md#b2-r3-审查2026-10-28历史) |
| T-M1～T-M4 最新Coder交付复审（2026-10-17） | [archive](research/archive/legacy/review_before_slim_20261114.md#t-m1t-m4-最新coder交付复审2026-10-17) |
| 训练失效归因审查（2026-10-15） | [archive](research/archive/legacy/review_before_slim_20261114.md#训练失效归因审查2026-10-15) |
| E-S6-R3/T-OR 最新修改独立复审（2026-10-15） | [archive](research/archive/legacy/review_before_slim_20261114.md#e-s6-r3t-or-最新修改独立复审2026-10-15) |
| Q1-R 与遗忘分层最新复审（2026-10-09） | [archive](research/archive/legacy/review_before_slim_20261114.md#q1-r-与遗忘分层最新复审2026-10-09) |
| E-S6-R3/G1 补充实验独立复审（2026-10-14） | [archive](research/archive/legacy/review_before_slim_20261114.md#e-s6-r3g1-补充实验独立复审2026-10-14) |
| Q1-R 之前的审查 | [archive](research/archive/legacy/review_before_slim_20261114.md#q1-r-之前的审查) |
| 仍有效的历史边界 | [archive](research/archive/legacy/review_before_slim_20261114.md#仍有效的历史边界) |
| Q0 W1–W4 返工复审（2026-10-07） | [archive](research/archive/legacy/review_before_slim_20261114.md#q0-w1w4-返工复审2026-10-07) |
| Q1 序贯评测实现复审（2026-10-07） | [archive](research/archive/legacy/review_before_slim_20261114.md#q1-序贯评测实现复审2026-10-07) |
| 现行方法论底线 | [archive](research/archive/legacy/review_before_slim_20261114.md#现行方法论底线) |
| GS-S1 独立审查（2026-10-30，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-s1-独立审查2026-10-30只读-cpu) |
| GS-S4 独立审查（2026-10-31，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-s4-独立审查2026-10-31只读-cpu) |
| GS-B7 独立四项审查（2026-11-03，Claude Sonnet 5.5，只读） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b7-独立四项审查2026-11-03claude-sonnet-55只读) |
| GS-B9 独立四项审查（2026-11-03，Claude Code Haiku 5.5，safe-mode，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b9-独立四项审查2026-11-03claude-code-haiku-55safe-mode只读-cpu) |
| GS-B10 独立四项审查（2026-11-03，Claude Code Haiku 5.5，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-b10-独立四项审查2026-11-03claude-code-haiku-55只读-cpu) |
| GS-A1 独立审查（2026-11-04，Claude Code Haiku，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-a1-独立审查2026-11-04claude-code-haiku只读-cpu) |
| GS-A2 独立四项审查（2026-11-05，临时代权：agy Gemini 3.8 Flash，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-a2-独立四项审查2026-11-05临时代权agy-gemini-38-flash只读-cpu) |
| GS-A3 独立四项审查（2026-11-05，临时代权：agy Gemini 3.8 Flash，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-a3-独立四项审查2026-11-05临时代权agy-gemini-38-flash只读-cpu) |
| GS-A4 独立四项审查（2026-11-06，临时代权：agy Gemini 3.8 Flash，只读 CPU） | [archive](research/archive/legacy/review_before_slim_20261114.md#gs-a4-独立四项审查2026-11-06临时代权agy-gemini-38-flash只读-cpu) |
