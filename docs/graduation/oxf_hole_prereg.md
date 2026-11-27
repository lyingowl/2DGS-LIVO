# OXF-HOLE — approved CPU preregistration

2026-11-17 UTC。用户批准C，归属G7；以下冻结C卡原文，包括两项对应门。B0/B1未获执行许可，A暂缓。

**问题和对照。** 单一 CPU 诊断：固定 terminal_004450.pth、原128张 PNG、相机、已审 Sim3、SH 阶数、黑背景和评测分辨率，近黑预测有多少由低累计不透明度解释？以冻结 PNG 为对应参照，不训练、不改变背景或以 GT 调整参数。checkpoint 仅加载至 CPU。脚本位于 cross_dataset/oxford_spires/oxf_hole/；不改核心或加 flag。只读既有数据接口；如需新数据路径或核心改动，先停在 Architect landing 门前。

**对应门。** 按冻结 rasterizer 的投影、有效贡献截断、前后顺序、SH 视向与合成规则构造 CPU 近似，同时得到 RGB 和累计不透明度 A=1−∏(1−αᵢ)。投影覆盖指至少一项通过同一有效 footprint/贡献规则，不以包围盒相交计数。用 maxRGB<8/255 定义近黑；逐帧比较 CPU 与保存 PNG 的掩码，交并比≥0.80 至少120/128帧；空并集单列、不计达标。用冻结实现解析合成与遮挡样例；复用已有实际训练相机保存的 alpha 作独立交叉检查（同姿态、同 checkpoint；不得代作 test alpha）。建议冻结为首/中/末三张实际训练相机，每张 A≥0.5 掩码 IoU≥0.90；若参照缺失、不可比或任一门未过，机制 verdict=not_measured。RGB 掩码一致本身不能区分暗色与透明。

**分母和读法。** 对全部128张冻结 PNG 的每一个近黑像素，用 CPU 结果互斥分为 a 无有效投影、b 有投影且 A<0.5、c 有投影且 A≥0.5。主表按像素汇总，不丢未达逐帧 IoU 的帧；另列仅达标帧敏感性、in23/out105 及最近训练相机距离 <2、[2,5)、[5,10)、≥10 m 分层，空组标 NA。若全体与达标帧判别不同，记 mixed/不稳定。两门通过时，a+b≥70% 为 coverage-dominated；c≥50% 为 colour-dominated（高不透明度近黑代理）；其余 mixed。同时列各类在近黑像素上对官方 GT 的 RGB 平方误差和及份额，区分“多数像素”与“多数误差”。只解释此 checkpoint 的近黑区域。

**资源与交付。** Coder 实现＋验证≤45 min，新增输出≤100 MiB，无 CUDA/ROS/下载。先用冻结样本估算成本再处理全体；超限或对应失败即交 partial，不降分辨率或放宽门槛。输出 diagnostics/oxf_hole/（Oxford output 下），含逐帧计数、两项对应检查、配置与有限示例；docs/graduation/oxf_hole_{prereg,report,review}.md。

## Roles and authorization

Coder与独立Reviewer均指定Antigravity `gemini-4-hydrogen-high`，分别使用独立新会话；当前均未派发。指定模型不可用须记录并请求决定，不自动替换。Planner决策/验收；Doc机械登记。只读既有数据接口，不改核心或加flag；若需要新数据路径或核心改动，先停在Architect landing门前。轮末独审和Architect checkpoint按protocol执行。
