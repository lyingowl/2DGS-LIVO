# OXF-FULL-B0-R1 — approved CPU/ROS preregistration

2026-11-18 UTC。用户批准独立R1。归属G6支撑G7；同冻结数据、原科学全门及探索表，一次派生含legacy/GATE两臂共≤45min。B1/GPU无权，A暂缓。

## 本轮明确批准的变更

批准参数：`--max-gib 1.8171 --total-cap-gib 16.3 --duration-sec 361 --wall-timeout-sec 600`。实际`int(1.8171*2**30)=1,951,096,268 B`，≤原卡上限1,951,143,081 B；用户括注与实际换算相差33 B，执行/账本使用实际值。原完整Oxford budget_root、512MiB＋64MiB reserves、4GiB启动余量不变。16.3GiB替代待审稿16.1GiB；361源秒/600s控制器墙钟不替代整轮一次派生与两臂共≤45min预算。

授权隔离宿主执行：由指定Hydrogen编写/检查脚本，通过明确批准的本地宿主隔离ROS命令执行。启动前核必要路径可见及依赖实际加载；不静默绕过AGY沙箱。重新snapshot完整budget_root逻辑字节和/free，需容纳本轮上限及原reserve/启动余量，否则停；不缩窄root、不提高已批上限。复用已审header/UID证据，仅复核变动状态。

## 保留的原科学合同

以下原卡约360源秒与旧×360磁盘公式为既有目标/上限依据；本轮实际启动明确采用上方361参数，磁盘上限不随之扩大。

## B0｜OXF-FULL/B0 · G6 支撑 G7 · C 结案后单独放行

**问题与两臂。** 从冻结 bag 按既有 global8 启动图、标定、UID 和 source-time 合同，在新目录独立派生约360源秒的因果 replay。申请仅本步使用本地 ROS/FAST-LIVO2 和 bridge，禁 CUDA、训练、新下载及覆盖旧 replay。先核 bag 三路实际时间、最后 test 后可用的非 test train 帧和可写空间；以真实 UID/时间戳确定端点，不以四舍五入后的354.4秒判断。复用派生前段连续 bridge 检查，不额外启动独立试跑。对同一延伸 trace、同一 cutoff 比较 legacy 与 GATE，逐帧记录拒因、异常跳变与末准入。只要旧 trace 不同，便不预设旧自锁必然持续到新终点。

**通过与停止。** replay 覆盖首 KF 至最后 out test；GATE 最后一次真实 train 准入时间≥该 test 时间，且可核 RGB/odom/cloud 消费、身份贯通、test 进入训练/颜色/缓存/回放的次数为0（训练回放与原始隔离留存分列）。逐条给出真实相邻源跳变>2 m及拒因，不调门。数据终点不足、输入断流或隔离未证即停，B1不启动。拟一次派生、含两臂 trace 的 CPU/ROS 墙钟≤45 min；输出新 replay 前，以旧 replay 实占×360/旧覆盖秒数×1.5 作为本轮磁盘上限，预检余量不足则不写。任何重派生须重批。输出新 run 的 replay、manifest、逐帧 trace 及 B0 独立报告/审查；不搬移旧轮。使用现有数据路径；接口变化先由 Architect 出 landing。


## B0探索性附表（不改原门）

在原B0同一延伸trace上，列新增GATE准入相机相对旧87相机对out105的最近距离、最小角及同一j满足距离≤10m且角度≤30°的支持变化，原基线0/105；分列时间可达与几何支持，不作画质收益或上游因果证明。无新增启动/训练预算，沿B0原预算；本次用户批准后登记；不增加原预算。


## Roles and artifacts

Coder及独立Reviewer分别独立Antigravity `gemini-4-hydrogen-high`新会话，尚未派发；模型不可用须请求决定，不自动替换。接口/参数落点由Architect确认，轮末checkpoint与独审必需。新独立R1 run置于`output/cross_dataset/oxford_spires/runs/`，不覆盖旧轮。报告`docs/graduation/oxf_full_b0_r1_report.md`，独审`docs/graduation/oxf_full_b0_r1_review.md`。无迁移/删除/下载/CUDA/训练；仅一次派生，失败如实报，任何重派生再批，不进入B1。
