# Oxford：空洞归因与延长训练窗口｜Planner 审批稿，2026-11-17 UTC

2026-11-17用户批准C；2026-11-18 OXF-HOLE已closed并获独审ACCEPT，见[结案与B0待审草案](oxf_hole_planner_synthesis.md)。B0/B1仍须单独批准。顺序为 C → B0 → 条件性 B1。A暂缓。依据：[rev3 报告](oxf_cpu_diagnostics_report.md)、[最终独审](oxf_cpu_diagnostics_review.md)、[指标协议](../metrics_protocol.md)。

冻结参照：seed1、virtual320、黑背景、128 个官方留出 UID。全体 PSNR 逐帧均值 9.508 dB、中位数 8.244 dB；官方 in23/out105 中位数分别为 11.455/7.823 dB。按修正后的光轴和同一实际梯度相机 j（距离≤10 m 且夹角≤30°）计算，支持数分别为 17/23 和 0/105。out 时间为首个 replay KF 后 +212.4975 至 +354.39597 s；旧 trace 末样本约 +137.6484 s，checkpoint watermark +137.6984 s。时间和空间支持分列。近黑平均面积 27.4%，PNG 重算逐帧 SSE 份额均值 66.2%。覆盖不足是优先检验的解释；域贡献仍未测，0.771 dB 不能给它设上限。

## C｜OXF-HOLE · G7 · 已结案（以下保留批准卡）

**问题和对照。** 单一 CPU 诊断：固定 terminal_004450.pth、原128张 PNG、相机、已审 Sim3、SH 阶数、黑背景和评测分辨率，近黑预测有多少由低累计不透明度解释？以冻结 PNG 为对应参照，不训练、不改变背景或以 GT 调整参数。checkpoint 仅加载至 CPU。脚本位于 cross_dataset/oxford_spires/oxf_hole/；不改核心或加 flag。只读既有数据接口；如需新数据路径或核心改动，先停在 Architect landing 门前。

**对应门。** 按冻结 rasterizer 的投影、有效贡献截断、前后顺序、SH 视向与合成规则构造 CPU 近似，同时得到 RGB 和累计不透明度 A=1−∏(1−αᵢ)。投影覆盖指至少一项通过同一有效 footprint/贡献规则，不以包围盒相交计数。用 maxRGB<8/255 定义近黑；逐帧比较 CPU 与保存 PNG 的掩码，交并比≥0.80 至少120/128帧；空并集单列、不计达标。用冻结实现解析合成与遮挡样例；复用已有实际训练相机保存的 alpha 作独立交叉检查（同姿态、同 checkpoint；不得代作 test alpha）。建议冻结为首/中/末三张实际训练相机，每张 A≥0.5 掩码 IoU≥0.90；若参照缺失、不可比或任一门未过，机制 verdict=not_measured。RGB 掩码一致本身不能区分暗色与透明。

**分母和读法。** 对全部128张冻结 PNG 的每一个近黑像素，用 CPU 结果互斥分为 a 无有效投影、b 有投影且 A<0.5、c 有投影且 A≥0.5。主表按像素汇总，不丢未达逐帧 IoU 的帧；另列仅达标帧敏感性、in23/out105 及最近训练相机距离 <2、[2,5)、[5,10)、≥10 m 分层，空组标 NA。若全体与达标帧判别不同，记 mixed/不稳定。两门通过时，a+b≥70% 为 coverage-dominated；c≥50% 为 colour-dominated（高不透明度近黑代理）；其余 mixed。同时列各类在近黑像素上对官方 GT 的 RGB 平方误差和及份额，区分“多数像素”与“多数误差”。只解释此 checkpoint 的近黑区域。

**资源与交付。** Coder 实现＋验证≤45 min，新增输出≤100 MiB，无 CUDA/ROS/下载。先用冻结样本估算成本再处理全体；超限或对应失败即交 partial，不降分辨率或放宽门槛。输出 diagnostics/oxf_hole/（Oxford output 下），含逐帧计数、两项对应检查、配置与有限示例；docs/graduation/oxf_hole_{prereg,report,review}.md。

## B0｜OXF-FULL/B0 · G6 支撑 G7 · C 结案后单独放行

**问题与两臂。** 从冻结 bag 按既有 global8 启动图、标定、UID 和 source-time 合同，在新目录独立派生约360源秒的因果 replay。申请仅本步使用本地 ROS/FAST-LIVO2 和 bridge，禁 CUDA、训练、新下载及覆盖旧 replay。先核 bag 三路实际时间、最后 test 后可用的非 test train 帧和可写空间；以真实 UID/时间戳确定端点，不以四舍五入后的354.4秒判断。复用派生前段连续 bridge 检查，不额外启动独立试跑。对同一延伸 trace、同一 cutoff 比较 legacy 与 GATE，逐帧记录拒因、异常跳变与末准入。只要旧 trace 不同，便不预设旧自锁必然持续到新终点。

**通过与停止。** replay 覆盖首 KF 至最后 out test；GATE 最后一次真实 train 准入时间≥该 test 时间，且可核 RGB/odom/cloud 消费、身份贯通、test 进入训练/颜色/缓存/回放的次数为0（训练回放与原始隔离留存分列）。逐条给出真实相邻源跳变>2 m及拒因，不调门。数据终点不足、输入断流或隔离未证即停，B1不启动。拟一次派生、含两臂 trace 的 CPU/ROS 墙钟≤45 min；输出新 replay 前，以旧 replay 实占×360/旧覆盖秒数×1.5 作为本轮磁盘上限，预检余量不足则不写。任何重派生须重批。输出新 run 的 replay、manifest、逐帧 trace 及 B0 独立报告/审查；不搬移旧轮。使用现有数据路径；接口变化先由 Architect 出 landing。

## B1｜OXF-FULL/B1 · G7 · GPU 预算申请，非启动许可

**放行条件。** B0 全门通过且独审关闭；C 完成独审，有明确 verdict（not_measured 也须提交用户选择是否继续）；用户看到两轮结果后批准 B1 预注册与预算。Architect 先确认 GATE-on 装配副本、无新增 flag、training() 无净增长。冻结6GB设备、seed1、原评测集与原配置，改变 GATE 开关与训练时段/预算两项。此臂与历史截断臂估计组合差异，不能估计 GATE 单因素收益。

**指标和判别。** 正常退出并可恢复；核真实实际梯度相机覆盖到最后 test，held-out 泄漏0，128张预测、TLS 与计时分母齐全。缺项如实 partial。按原协议报 all128/in23/out105 的 PSNR、SSIM、LPIPS 和逐 UID 配对差；PSNR 均值与中位分列。主读数改为in23达标情况与out105是否改善：in23全图逐帧PSNR均值按3个seed取均值≥22dB，方可判数据集通过；本B1草案仍仅seed1，故只报实测及距22dB差值。out105单列泛化改善（联合支持数相对0/105增加、该组中位PSNR相对7.823dB方向），不参与22dB判定；all128仅汇总参考。列支持数的绝对变化及同 UID 增减，不用17/128作 out 基线。单seed仅记距目标线及泛化变化，不能判22dB质量通过；3seed质量判定待另行获批的测量。近黑定义同 DOMAIN，C 若支持低覆盖主导，则列为主机制读数（预期占比下降），否则为次读数。报 TLS F1@0.10m（原0.358736，沿同一坐标、ROI及过滤，另列训练视角数量变化）、原口径 render-only FPS、实际优化次数、峰值显存及源时间/墙钟。

**预算和停止。** 拟训练目标360源秒（B0 先证实可用），训练 CUDA 阶段硬墙钟≤420 s，含初始化、排空和 checkpoint；评测 CUDA 阶段≤180 s。合计≤600 s、≤2次触 CUDA、同一 seed 各一臂；源秒不抵墙钟。阶段触 CUDA 后失败也占次及累计墙钟；按既有 launch_failure 规程登记，确认零优化的 pre-CUDA 启动最多3次，不能突破本卡阶段上限或自动补偿。证据显示时限不足则报 partial，不延时。新 run 独立输出；docs/graduation/oxf_full_{prereg,report,review}.md 分 B0/B1 留不可覆盖的轮次记录，各轮独立验收。

## 角色、收口和待决口径

每轮由 Planner 决策与验收。Coder 与 Reviewer 均指定 **Antigravity `gemini-4-hydrogen-high`**，须使用独立新会话：Reviewer 读取冻结合同、产物和证据，不继承实现对话，不修改实现。指定模型不可用则记录并请求决定，不自动替换。每轮依次完成预注册、执行/报告、独审、必要返修和定点关闭、Architect checkpoint、按 plan 纪律独立提出下一步猜想、Planner 取舍、Doc Editor 归档及拟下一轮 plan，提交用户审批后才登记放行。后续卡可预审，不连续自动开跑。

A暂缓，不登记。用户已确认六条主口径，原文见[DEC-014](../../research/decisions.md#dec-014-批准oxf-hole与六条主口径)。主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 用户说明开题30dB/0.9来自Replica SLAM训练帧，不能与留出帧直接比较；历史原件/数值/裁定不变。G9替代范围仍须用户/导师决定。G8在B1后冻结配置再申请3seeds；B0/B1及600s上限未获执行许可。
