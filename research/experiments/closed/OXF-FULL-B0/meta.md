# Experiment dossier: OXF-FULL-B0

- Alias: OXF-FULL/B0
- Goal: G6 supports G7。Question: 一次全窗派生能否覆盖最后out test，并保持GATE准入与heldout隔离？
- Arms / metric+denominator / pass criterion: [完整预注册](../../../../docs/graduation/oxf_full_b0_prereg.md)。同一延伸trace/cutoff的legacy与GATE；replay覆盖最后out test、GATE最后真实train准入≥该test，RGB/odom/cloud消费和身份可核，test进入训练/颜色/缓存/回放次数0。探索性支持表不改变通过门。
- Architect: 沿现有接口；接口变化先landing，[轮末checkpoint](../../../../docs/arch/oxf_full_b0_checkpoint.md) ok。
- Status: closed_limited
- Opened / closed (UTC): 2026-11-18 / 2026-11-18
- Plan: [B0](../../../../plan.md#oxf-full-b0)；[before snapshot](../../../archive/plan_history/plan_history_oxf_full_b0_before_20261118.md)。
- Resource: CPU＋ROS/FAST-LIVO2。一次派生与两臂trace墙钟总计≤45min；磁盘上限=旧replay实占×360/旧覆盖秒数×1.5；余量不足不写。禁CUDA/训练/下载，任何重派生须重批。

## Roles and actual tools

实际Coder独立Antigravity gemini-4-hydrogen-high通道14941 exit0；独立Reviewer同模型新通道73931 exit0/ACCEPT_STOP_BEFORE_DERIVATION；Architect checkpoint ok。额外外部猜想无单独材料传送许可，未派发；仅主Planner假设与Architect工程输入，不宣称独立双稿。

## Links

- [Prereg](../../../../docs/graduation/oxf_full_b0_prereg.md)
- [Planner synthesis](../../../../docs/graduation/oxf_hole_planner_synthesis.md)
- [Report](../../../../docs/graduation/oxf_full_b0_report.md); [review](../../../../docs/graduation/oxf_full_b0_review.md)
- Raw: new independent B0 run under `output/cross_dataset/oxford_spires/runs/`; no old replay overwrite/move.

## Facts / interpretation / unknowns

B0 closed_limited / preflight_stop。三路bag header、128留出UID与last-out之后112个360s窗内train候选已核；派生、legacy/GATE trace、隔离审计、探索支持表四项均not_measured，未启动ROS/FAST-LIVO2或写replay。 停止由AGY标准沙箱不可见运行依赖，以及既有14GiB总配额/0.7GiB单轮接线与当前目录存量冲突触发；文件系统物理余量44.127GiB，不是物理磁盘不足。目录与旧replay的_tree_bytes为getsize逻辑字节和，非du物理块占用。Planner可见宿主/opt/ros/noetic/bin/roscore及FAST_LIVO2_ws/devel/setup.bash，但未实跑或验证完整加载。

## Launch ledger

2026-11-18 UTC：实际Antigravity gemini-4-hydrogen-high独立新Coder会话已派发，执行通道14941 running；Reviewer未派发。尚未取得派生结果，不预记科学通过。

2026-11-18 UTC：Coder14941 exit0，预检报告已交，未启动派生。独审Hydrogen新通道73931和Architect /root/oxf_cpu_architect运行。Doc当前链接检查links1471/broken23/new_broken0，无新增断链待修。

2026-11-18 UTC final: 实际Coder独立Antigravity gemini-4-hydrogen-high通道14941 exit0；独立Reviewer同模型新通道73931 exit0/ACCEPT_STOP_BEFORE_DERIVATION；Architect checkpoint ok。额外外部猜想无单独材料传送许可，未派发；仅主Planner假设与Architect工程输入，不宣称独立双稿。 无运行任务。R1草案待批，B1无权限。
