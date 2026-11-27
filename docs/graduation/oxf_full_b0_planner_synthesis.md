# OXF-FULL-B0结案与OXF-FULL-B0-R1待审草案

2026-11-18 UTC。[报告](oxf_full_b0_report.md) · [独审](oxf_full_b0_review.md) · [Architect](../arch/oxf_full_b0_checkpoint.md)。

B0 closed_limited / preflight_stop。三路bag header、128留出UID与last-out之后112个360s窗内train候选已核；派生、legacy/GATE trace、隔离审计、探索支持表四项均not_measured，未启动ROS/FAST-LIVO2或写replay。

停止由AGY标准沙箱不可见运行依赖，以及既有14GiB总配额/0.7GiB单轮接线与当前目录存量冲突触发；文件系统物理余量44.127GiB，不是物理磁盘不足。目录与旧replay的_tree_bytes为getsize逻辑字节和，非du物理块占用。Planner可见宿主/opt/ros/noetic/bin/roscore及FAST_LIVO2_ws/devel/setup.bash，但未实跑或验证完整加载。

## 实际输入与Planner假设

实际Coder独立Antigravity gemini-4-hydrogen-high通道14941 exit0；独立Reviewer同模型新通道73931 exit0/ACCEPT_STOP_BEFORE_DERIVATION；Architect checkpoint ok。额外外部猜想无单独材料传送许可，未派发；仅主Planner假设与Architect工程输入，不宣称独立双稿。

主Planner判断：数据存在性已有有效证据，下一辨别点是修正有界运行配置与合法运行环境后能否实际完成全窗派生；数据header不证明前端生存、准入或隔离通过。复用已审header证据，启动前仅核变动状态。

## OXF-FULL-B0-R1 — 待用户审批，不登记、不执行

**保留合同。** 同一冻结bag、标定、UID/source-time、原科学门与探索表；一次CPU/ROS派生含两臂共≤45min。原四项科学门保持未测，B1不放行。下列预算参数申请替代旧0.7/14GiB接线，其余科学合同保持。

**有限配置申请。** 仅使用既有`--max-gib`，设置为字节换算后不超过本轮上限1,951,143,081 B的对应GiB（以recorder实际int换算结果核实）；`--total-cap-gib`硬上限16.1GiB。完整原Oxford budget root、512MiB＋64MiB reserves与4GiB启动余量均不变。启动时重新snapshot完整root逻辑字节和及free，必须能够容纳本轮全部上限，否则停止，不缩窄root或提高上限。

**运行权限申请。** 指定Hydrogen编写并检查执行脚本，由明确批准的本地宿主执行隔离ROS命令，或在具最小所需可见性的批准运行环境执行。先核必要路径可见与依赖实际加载；不将宿主路径存在视为依赖已加载，不静默绕过AGY沙箱。独立Reviewer另开Hydrogen会话。接口/落点由Architect确认。

**停止与禁令。** 无迁移、删除、下载、GPU；不改冻结数据，不自动启动，不自动重派生。任何实际snapshot余量不足、依赖不可加载、数据断流或原门缺证均按合同停止。

## 原科学门与探索表（沿用）

## B0｜OXF-FULL/B0 · G6 支撑 G7 · C 结案后单独放行

**问题与两臂。** 从冻结 bag 按既有 global8 启动图、标定、UID 和 source-time 合同，在新目录独立派生约360源秒的因果 replay。申请仅本步使用本地 ROS/FAST-LIVO2 和 bridge，禁 CUDA、训练、新下载及覆盖旧 replay。先核 bag 三路实际时间、最后 test 后可用的非 test train 帧和可写空间；以真实 UID/时间戳确定端点，不以四舍五入后的354.4秒判断。复用派生前段连续 bridge 检查，不额外启动独立试跑。对同一延伸 trace、同一 cutoff 比较 legacy 与 GATE，逐帧记录拒因、异常跳变与末准入。只要旧 trace 不同，便不预设旧自锁必然持续到新终点。

**通过与停止。** replay 覆盖首 KF 至最后 out test；GATE 最后一次真实 train 准入时间≥该 test 时间，且可核 RGB/odom/cloud 消费、身份贯通、test 进入训练/颜色/缓存/回放的次数为0（训练回放与原始隔离留存分列）。逐条给出真实相邻源跳变>2 m及拒因，不调门。数据终点不足、输入断流或隔离未证即停，B1不启动。拟一次派生、含两臂 trace 的 CPU/ROS 墙钟≤45 min；输出新 replay 前，以旧 replay 实占×360/旧覆盖秒数×1.5 作为本轮磁盘上限，预检余量不足则不写。任何重派生须重批。输出新 run 的 replay、manifest、逐帧 trace 及 B0 独立报告/审查；不搬移旧轮。使用现有数据路径；接口变化先由 Architect 出 landing。


## B0探索性附表（不改原门）

在原B0同一延伸trace上，列新增GATE准入相机相对旧87相机对out105的最近距离、最小角及同一j满足距离≤10m且角度≤30°的支持变化，原基线0/105；分列时间可达与几何支持，不作画质收益或上游因果证明。无新增启动/训练预算，沿B0原预算；本次用户批准后登记；不增加原预算。


以上是R1申请，原卡中的批准语句仅指已结案B0；R1未获许可。
