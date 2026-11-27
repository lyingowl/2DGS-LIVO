# OXF-HOLE Planner整合与B0待审草案

2026-11-18 UTC。[报告](oxf_hole_report.md) · [独审](oxf_hole_review.md) · [Architect](../arch/oxf_hole_checkpoint.md)。

Gate1近黑掩码125/128达标；首/中/末三训练相机alpha掩码IoU均1。全部128帧2,690,940近黑像素中a无有效投影77.75%、b低累计不透明度22.18%、c高不透明度近黑0.07%，a+b99.93%；全体和达标帧敏感性均coverage-dominated。结论限冻结checkpoint近黑区域，不识别截断、准入或局部几何等上游原因；DOMAIN域归因仍not_measured。

## 实际角色与猜想输入

Coder实际Antigravity gemini-4-hydrogen-high：通道55990未获headless命令权限、零实验；通道3838完成实现和分析并交报告，服务重启后未取得CLI exit，状态码unknown，不填exit0。独立Reviewer同模型新会话12764，exit0/ACCEPT；Architect checkpoint为ok。额外Sonnet/Gemini猜想因外部材料传送权限不足未取得可用稿，记实际缺席；由主Planner完成取舍。

## Planner取舍

Planner优先建议B0验证全窗可达，并探索新增准入相机对原out105支持0/105的几何变化；此探索不增加或替换B0原通过门。B0仅待审草案，未登记/未执行；B1另批，A暂缓。

## B0｜OXF-FULL/B0 · G6 支撑 G7 · C 结案后单独放行

**问题与两臂。** 从冻结 bag 按既有 global8 启动图、标定、UID 和 source-time 合同，在新目录独立派生约360源秒的因果 replay。申请仅本步使用本地 ROS/FAST-LIVO2 和 bridge，禁 CUDA、训练、新下载及覆盖旧 replay。先核 bag 三路实际时间、最后 test 后可用的非 test train 帧和可写空间；以真实 UID/时间戳确定端点，不以四舍五入后的354.4秒判断。复用派生前段连续 bridge 检查，不额外启动独立试跑。对同一延伸 trace、同一 cutoff 比较 legacy 与 GATE，逐帧记录拒因、异常跳变与末准入。只要旧 trace 不同，便不预设旧自锁必然持续到新终点。

**通过与停止。** replay 覆盖首 KF 至最后 out test；GATE 最后一次真实 train 准入时间≥该 test 时间，且可核 RGB/odom/cloud 消费、身份贯通、test 进入训练/颜色/缓存/回放的次数为0（训练回放与原始隔离留存分列）。逐条给出真实相邻源跳变>2 m及拒因，不调门。数据终点不足、输入断流或隔离未证即停，B1不启动。拟一次派生、含两臂 trace 的 CPU/ROS 墙钟≤45 min；输出新 replay 前，以旧 replay 实占×360/旧覆盖秒数×1.5 作为本轮磁盘上限，预检余量不足则不写。任何重派生须重批。输出新 run 的 replay、manifest、逐帧 trace 及 B0 独立报告/审查；不搬移旧轮。使用现有数据路径；接口变化先由 Architect 出 landing。


## B0探索性附表（不改原门）

在原B0同一延伸trace上，列新增GATE准入相机相对旧87相机对out105的最近距离、最小角及同一j满足距离≤10m且角度≤30°的支持变化，原基线0/105；分列时间可达与几何支持，不作画质收益或上游因果证明。无新增启动/训练预算，沿B0原预算；等待用户审阅后才登记及派发。
