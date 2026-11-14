# 2DGS—FAST-LIVO2 当前实施计划

**当前状态**：TB-N2四臂及三seed汇总已通过Gemini独审，法向初始化方向封板，不派TB-N3。fixed40早期全图收益+0.805±0.140dB；终点+0.063±0.236dB，seed3为负。三路头脑风暴已整合，OFF-Q1已完成独审与勘误，数值潜力成立、视觉部分改善、21dB未达；AUDIT-09已批准§24 OFF-Q2（cap400k→800k，CPU门通过直接1臂30k，已批准派发）。离线内部参照在OFF-Q2完成后无论正负立即硬封板。[ARCH-1架构蓝图](../../../docs/arch/arch_1_blueprint.md)已完成（46行只读盘点，Planner接受其范围与分步设计，尚未授权重构；实际cwd=/home/zcyf/Project/2d-gaussian-splatting，/root/arch_1为任务名；指出A8 identity helper已接入TB-N2但其他filter wiring helper未被调用，留待未来核对，不阻塞OFF-Q2、不要求Coder额外动作）。

**历史入口**：[修改前全文及原合同](plan_history_through_a8_20261109.md)逐字节保留，包括原 §12.8.35–§12.8.60、§13–§20、过程记录与旧 §21；[更早历史](plan_history_before_b6_slim.md)。正文只保留当前有效规则，历史结果以各轮最终报告/独审为准。

## 0. 角色与工作流

- **Planner**：只负责科学决策、任务分配与审核文书，不再直接写项目文档。
- **Doc Editor**（Gemini 3.8 Flash）：仅按 Planner 明确指令执行文档读写/压缩/归档；受管写入权限严格限定为 `plan.md`、`plan_history_*.md`、`progress.md`、`docs/paper_evidence.md` 准确路径，严禁将 `docs/` 泛化为任意共享写区。保持 `plan.md` 严格 <= 20000 字节，不改变科学内容。实验报告由 Coder、独审报告由 Reviewer、架构蓝图由 Architect 各自独立产出交付，Doc Editor 绝不代写抢写。
- **Coder**：仍负责实验实现并交付实验报告；顺位沿用：OpenCode DeepSeek v4.1 Flash Free → GLM 5.3 Flash Free → Go DeepSeek v4.1 Flash → 用户付费 DeepSeek。
- **Reviewer**（Antigravity Gemini）：独立审查报告，提示词明确目的/对象/核项/输出/权限；只裁定现有实验，不设计下一轮、不补设验收门、不重审已通过旧阶段；与猜想使用独立新会话；历史有效证据与角色记录严格保留，不将旧审查改名。
- **Architect**（Codex GPT6.1Terra）：负责分叉盘点、功能模块化与新功能前置最小正交接口，严禁后续继续新建 `gs_a9` 等轮次补丁式代码。架构工作在 CPU 轨道进行，不阻塞已批准的 GPU 实验，严禁修改运行中冻结源码；落地必须经过严格的 CPU 输入输出等价测试且另行获得授权。
- **ARCH-1 任务**：[架构蓝图](../../../docs/arch/arch_1_blueprint.md)已完成（实测46行，只读盘点根/tb_n2/off_q1源码，实际cwd=`/home/zcyf/Project/2d-gaussian-splatting`，`/root/arch_1`为任务名）。Planner已接受其只读范围与分步设计，尚未授权重构；指出A8 identity helper已接入TB-N2但其他filter wiring helper未被调用，留待未来迁移核对，不阻塞OFF-Q2，不要求Coder额外动作。蓝图由Architect编写，Doc Editor不代写抢写。
- **失败合同与启动规则**：零优化步启动失败单列 `launch_failure`，累计最多3次，不占科学attempt；第三次零优化启动失败后立即停止，绝不进行第4次尝试启动；已有优化步或无法确认零优化的失败占attempt且不重跑；修复启动原因后须经CPU复验、重新冻结源码再启动。此规则向前生效，A7原合同偏离仍保留。模型断连接续原运行，不重复启动。
- 一轮审批覆盖明确列出的 CPU 准备和条件门控 GPU 实验；运行前冻结，同轮各臂同版；运行中不改源码。普通追溯不新增 hash。生产默认、前端状态估计和历史地图操作须另获授权。
- 三路头脑风暴：保留主智能体、Claude Code Sonnet 与 Antigravity Gemini 并行独立推理，两代理不互读猜想，各交问题/证据/区分预测/最小验证/失败边界；Planner 审核取舍并由 Doc Editor 录入；后续研究目标必须严格遵守阶段封板约束。

## 1. 研究目标与输入

FAST-LIVO2 提供 RGB、世界系 `/cloud_registered` 和 `/aft_mapped_to_init`，2DGS 建静态地图。法向初始化证据已封板，当前优先建立同fixed40的离线质量参照及后续外部基线证据。

- 主数据：M3DGR Dynamic01；RTX 3060 6 GB；源进度前 140 s。
- bag：`output/s6_iso/derived_w1.bag`；对应 manifest：`output/s6/tmr_preflight/pf1_current_bag/manifest.json`。
- 身份划分：`output/s6/tmr_preflight/m2v/identity/identity_split.json`。
- 权威标定：`config/pinhole_m3dgr.yaml`。训练图 320×240，K 为 fx=303.89886474609、fy=303.917633066405、cx=164.39886474609、cy=122.76660919189。
- `/cloud_registered` 是当前配准帧，不是累计地图；源时间、接收时间和 decision 时钟分别记录。
- 全图21+dB为当前研究目标；开题30FPS、30dB、ATE<5cm仍分别标未达/未测，未经用户与导师确认不替换定义。

## 2. TB-1：固定论文参照

选 **A6 Q_clean**，不用尚未证明去残影收益的 P1_clean 作基线。

| 项目 | 固定值 / 入口 |
|---|---|
| 已审质量与服务 | fixed40 框外19.068452dB、全图17.862165dB；28.034768有效事件/s |
| 历史源码 | `output/stage_sota/gs_a6/source/repo` |
| 实际命令 | `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/actual_commands.txt` |
| 训练准入 | 最小间隔1.4285714286s（0.7Hz），位姿门0.10m/5°；test/拒绝不推进限频水位 |
| 窗口 / 回放 | window32；capacity32、probability0.3；new_frame_priority_n=1；recent_window12、recent_prob0.8；mixed_batch=False |
| 消费 / 几何 | Latest-K4，不等凑批，旧云显式superseded；exact-vectorized去重；GS-P1非对称主点投影 |
| 尺度 / 拓扑 | S1出生≤0.15m、step后≤0.25m，截断轴exp_avg清零；densify interval280；reset/size4800、reset值0.10；其他日程沿实际命令 |
| SH | 底层max_sh_degree=3、features_rest=(N,15,3)，沿原1000/2000/3000升阶；active cap3 |
| loss / 源滤 | ROI联合训练掩码保留；源滤off；其他loss/LR沿实际命令，不新增项 |
| 输入 / 预算 | seed1；source140s / ready160s / hard170s，停止margin0.5s |
| 环境 | 训练`/home/zcyf/anaconda3/envs/gs_env/bin/python`；publisher `/usr/bin/python3`，加载`/opt/ros/noetic/setup.bash` |

A8已验收的入口/测量修复位于 `output/stage_sota/gs_a8_cpu/source/repo`，尚未部署根工作树。TB-N1已在实验副本纳入这些修复并保留与TB-1的差分；TB-N2复用该科学实现。

## 3. 评测与服务合同

- fixed40/末段98清单：`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`。fixed40为40个RGB留出身份；末段98是[105,140)s参考集，包含未实际准入帧。配对键为image_md5+source_time。
- Person16沿A2固定身份，包含08/09。人物框外是代理静态域；全图、框外指标分列。
- RGB先clamp到[0,1]，每图RGB全元素MSE→PSNR，再求集合均值。SSIM同时列legacy及严格整窗背景口径。
- 当前有效率＝唯一`optimizer_completed`数/首末完成事件单调时间跨度；raw iter、ready训练时间、导出及总wall另列。旧B系列W窗指标保留原标签，不混算。
- test/fixed40不进入训练、源观测缓存或回放；评测RGB仅用于离线评测。
- 当前单seed结果为探索；论文主表计划≥3seed及均值/标准差。旧B4阈值、B11 seed差不直接充当当前采纳门。

## 4. 有效禁区与未完成责任

- 阶段3稀疏LiDAR单帧交集门控、LRRU旧分支、阶段4时序体素路线不重开；低精度3D直接衰减/硬删已失败。
- SVC/B2、后端B11性能支线已收口；不追加FIFO/P5/8192队列、O4c旧变体或调度扫参。
- `use_vectorized_dedup`旧近似方案不采纳；使用exact-vectorized路径。MaskedAdam未获速度收益。
- 阶段7前端过滤、阶段8历史地图清理仍锁定；Quarantine未立项。推荐与导师讨论“双地图”表述调整，用户/导师尚未裁定。
- TB-N2三seed早期方向重复支持已验收，法向方向封板。
- **离线内部参照硬封板**：OFF-Q2 完成后无论结果正负，离线内部参照立即封板；严禁追加 OFF-Q3、reset 调参、损失函数或曝光扫参。下一计划直接面向外部基线（GS-LIVM / 3DGS）或 Occlusion01 / Varying-illu01，不自动执行，需另行提案与审批。
- 用户关于位姿/normal软化的讨论定性为理论推断，并非已实测证实的主因，不得作为实测主因定论。
- 严禁后续继续新建 `gs_a9` 等轮次补丁式代码分支，功能模块化与正交接口统一由 Architect 进行 CPU 盘点设计。
- H6主循环14.1/14.4Hz未通过30FPS；训练约28事件/s不替代FPS。前端ATE仍未测。论文排期等待用户提供送审/答辩日期。

## 5. 阶段总览

| 阶段 | 当前结论 |
|---|---|
| 0 数据/标定/接口 | 已验收；保持320×240标定及身份时钟 |
| 1 小静态基线 | 已通过：W-C/W-D约20.24/17.21dB |
| 2 增量滑窗 | 仅离线渐进填充、冻结云条件通过 |
| 3/4 动态候选与体素 | E-A1通过；稀疏交集/LRRU及阶段4关闭 |
| 5 GS地图保护 | loss-mask有条件通过；低精度3D硬删/软衰减失败 |
| 6 系统与性能 | H6未通过；B11性能支线收口 |
| Stage-SOTA | A1–A8/TB-N1已结案；TB-N2已结案，法向方向封板 |
| 7/8 前端与历史清理 | 锁定，另案审批 |

## 13–20. Stage-SOTA 演进汇总

同一单元格的臂按列内顺序对应。PSNR单位dB；“—”表示本轮未采用该口径或未在此摘录，详见报告。历史W窗与当前全程事件跨度的rate不合并排名。

| 轮次 / 臂 | 核心改动 | fixed40框外 / 全图PSNR | 有效事件率(/s) | 结论与报告 |
|---|---|---|---|---|
| A1 B0/L/SL/PL | 离线几何解锁、尺度、位姿 | — / 18.6361、18.3356、18.2895、18.3090 | 离线，未列 | 未突破；LR混杂、2991有效更新。[报告](../../../docs/stage_sota/gs_a1_report.md) |
| A2 C/S/M/MF | 出生/step双尺度限、ROI、源滤 | 17.217/16.580；18.485/17.669；17.531/16.449；17.366/16.186 | W：19.014/18.613/19.239/19.186 | S正向；源滤时序欠激活。[报告](../../../docs/stage_sota/gs_a2_report.md) |
| A3 C1/S1/MF | 截断轴动量清零、语义源滤 | 17.8413/17.2564；18.1815/17.4049；18.4269/17.3433 | 未摘录 | 主门未过、预算偏离。[报告](../../../docs/stage_sota/gs_a3_report.md) |
| A4 M0/Q0/F0 | 合批与入队快照 | 18.5246/17.3728；18.6653/17.5116；18.6899/17.5441 | W：17.546/25.374/25.451 | lag约21s；冻结/no-drop违约。[报告](../../../docs/stage_sota/gs_a4_report.md) |
| A5 Q_fifo/Q_latest/F_latest | Latest-K4、消费时匹配 | 18.741/17.553；19.059/17.845；19.017/17.808 | 25.836/27.393/27.601 | queue wait约0.13s；匹配仍漏低运动观测。[报告](../../../docs/stage_sota/gs_a5_report.md) |
| A6 Q_clean/F_clean | 完整观测、P1/P2双路径 | 19.068452/17.862165；18.772763/17.632835 | 28.034768/28.374641 | 匹配约98.8%；F净负，Q为TB-1。[报告](../../../docs/stage_sota/gs_a6_report.md) |
| A7 Arm1/Arm2/Arm3 | P1_clean；2Hz/K64/SH1包 | 19.0912/17.8653；18.2971/17.2021；18.4841/17.2984 | 27.7318/27.1730/25.5800 | 静态包失败；P1_clean仅候选，启动预算DEVIATION。[报告](../../../docs/stage_sota/gs_a7_report.md) |
| A8 CPU | 真实入口/接纳统计修复，更新预算复算 | 无新GPU读数 | 复用A6/A7 | 修复验收通过；早期更新下降，原分流门未触发。[报告](../../../docs/stage_sota/gs_a8_cpu_report.md) |

### A8 最终结论
- [x] A8-0：真实构造、attach_render及身份记录修复；Haiku F1–F4复核通过，交付在A8工作副本。
- [x] A8-0b：完成更新4313/4447；早期共同身份中位29/91、末更距终点62.76/1.54s，数字独立复现。
- [x] A8-0c：邻域总比0.7574、唯一总比0.7243、每身份均值比0.3431；原双≤0.70分流门未触发，2Hz/K64仍暂停。
- [x] A8-0d：[独审](../../../docs/stage_sota/gs_a8_cpu_review.md)与[网页猜想](../../../docs/stage_sota/gs_a8_hypotheses_web.md)完成；下一方向为法向初始化消融。

## 21. TB-N1：法向初始化消融（已结案）
- 在线N臂法向采用率82.96%（CPU预扫89.31%）；原合同完整保存在[本次归档](plan_history_tb_n1_close_20261109.md)。
- fixed40全图N−I：500/1000/2000/终点为+1.234/+0.858/+0.105/+0.084dB，早期均值+0.7322dB。
- T_early全图N−I：+1.155/+0.314/+0.129/+0.142dB，早期均值+0.5325dB。
- [报告](../../../docs/stage_sota/tb_n1_report.md)与[Gemini独审](../../../docs/stage_sota/tb_n1_review.md)支持单seed候选；在线采样随机差异仍记录。
- AUDIT-07已接受本消融系列norm>0.1/无效点identity回退并追认4次启动失败；保留历史偏离事实，不重跑seed1、不改生产默认。

## 外部审核回应与后续责任

- 本次D1–D4全部采纳：TB-N1一次条件审批、同版双臂、固定两集合四节点、直接bag采样统计；去掉单独CPU审查轮与旧日志考古。历史无损归档，取消每节固定行数，正文上限20KB。
- AUDIT-01/02：采纳论文证据优先、TB-1固定、多seed主表目标及实际更新预算检查；不将时间相关或每帧均值变化当作唯一因果。A7预算偏离不追溯改PASS。
- 开题研究内容1的前端ATE/反哺、内容3双地图方法变更、30FPS/30dB/5cm目标处置仍需用户/导师决策；已知差距见§4。外部对照和跨序列先核资源/协议，不把未授权任务排成已执行。
- TB-N1原合同留档，下一任务见§22。


## 22. TB-N2：三seed配对重复（已结案）
- I2→N2→N3→I3四臂成功、零启动失败，复用seed1；[原合同及过程记录](plan_history_tb_n2_close_20261109.md)无损归档。
- fixed40早期全图N−I为+0.805±0.140dB，3/3 seed为正；终点+0.063±0.236dB，seed3为−0.1819dB。
- T_early早期+0.576±0.236dB、终点−0.051±0.712dB；采用率约83%指出生候选分支比例。
- [报告](../../../docs/stage_sota/tb_n2_report.md)与[独审](../../../docs/stage_sota/tb_n2_review.md)支持早期方向重复，不支持稳定终点增益。
- 法向方向正式封板，不派TB-N3；三路建议取舍为单臂离线定标，不展开三臂归因矩阵，详见归档。

## 23. OFF-Q1：离线质量参照（已结案）
- [原合同与过程记录](plan_history_off_q1_close_20261110.md)无损归档；[报告](../../../docs/stage_sota/off_q1_report.md)、[Gemini独审](../../../docs/stage_sota/off_q1_review.md)与审后勘误完成，单臂30k/799.81s，0训练失败。
- fixed40全图19.4415dB、框外20.3855dB，较TB-1分别+1.5793/+1.3171dB，strict+0.0540；21dB目标未达，数值潜力成立、视觉部分改善。
- Person16/检测未见人物24图全图增益+1.448/+1.667dB；35/40全图胜、5负，低频结构改善与高频软化并存。
- 9次reset=.10即时无倒挂；3100步opacity剪枝96,011点，非已证误删或软化原因。cap400k命中109次、最终397,512；12.35epoch与cap命中均为事实，非独立因果证据。
- 额外image/source/config hash均属未授权纪律偏离，报告已撤销豁免说法；数据与源码证据保留、不补算。7个nearest ATS相机回退与screen剪枝恒0的继承行为在报告列明。

## 24. OFF-Q2：单次容量对照，检验离线软化的容量因素（AUDIT-09已批准派发）

### 三路头脑风暴取舍
主智能体提出低reset/cull联动与停止15k后reset两候选；[Sonnet](../../../docs/stage_sota/off_q1_hypotheses_sonnet.md)优先cap800k，[Gemini](../../../docs/stage_sota/off_q1_hypotheses_gemini.md)提出正则/多视角冲突/容量并建议收口。首选仅扩cap：Q1从2k起反复触上限，改变单一容量参数能直接检验是否牺牲了离线参照质量；原reset候选降为历史未执行建议，不保留活动后续路线。本轮完成后无论正负立即硬封板，严禁展开OFF-Q3、reset、损失函数或曝光扫参。

不采纳“fit40低于fixed40证明冲突/未过拟合”“亮度曲线直接证明曝光”“无人物24图排除动态影响”；两集合难度不同、相机运动会改变亮度，地图受历史观测影响。拉普拉斯方差可能响应噪声，必须与GT细节及PSNR/SSIM并看；5k/10k不能定位7k因果。Gemini同时关normal和改depth_ratio不是单变量，外部方法也不必绑定COLMAP，不能据此取消论文外部基线责任。Sonnet用Q1−TB1跨图SD推导新臂阈值无运行噪声依据，下面0.5/0.2仅作资源决策初值。用户关于位姿或normal软化的讨论定性为理论推断，非实测主因。

### Q2-0 同轮CPU准备
- **目标/输入**：复用Q1冻结源码、2429 train、200k LiDAR初值、epoch序列及四点评测身份，不重建数据、不重跑Q1。
- **唯一改动**：AUDIT-09已批准容量400,000→800,000。clone/split前截断策略、reset=.10/cull=.05、所有loss/LR/SH/densify日程均保持Q1；配置单键diff及容量边界CPU测试通过即直接启动单臂30k，状态为已批准派发。
- **输出/停止**：说明显存资源估算及当前可用量。Q1峰值只能作粗估，不能按每点线性比例保证800k可行；不GPU预跑。入口不兼容或容量限制实际还在400k时停报，不另改参数补救。

### Q2-1 单次30k运行与评测
- **预算**：seed1，从头1次科学attempt，30k有效更新。14min仅为估计不是硬停，现有净训练硬停2小时、必要评测30分钟预算保持不变；5k/10k/20k/30k快照。OOM/NaN/硬停保留失败，不降cap/改分辨率重跑，不按test选best。
- **输出**：固定40/fit40及Person16/其余24图同协议逐图、曲线、RGB/GT/差图；记录cap命中/候选截断、点数、显存、剪枝原因和reset事件。只改变容量，不通过调整初始化点数消耗新容量。
- **对照**：Q2−已审Q1，历史单seed对照，源码差分仅cap接线；报告运行差异，不宣称完全确定性或因果已确证。
- **执行记录（2026-11-10）**：前序免费顺位（OpenCode DeepSeek / GLM）均额度耗尽未调用工具；OFF-Q2已由Go DeepSeek v4.1 Flash实际接手执行（session: `ses_e3c943379ffeKpNCucEc9sunmU`，cell26）。

### Q2-2 判据与硬封板
- **预期**：若400k限制了有效细节，较Q1的fixed40全图增益目标≥0.5dB，框外/strict同向且已有代表视角纹理更接近GT；21dB绝对目标另列，不强求同一次达成。
- **判断**：达上述目标则支持提高本离线配置容量；≤+0.2dB且无可见细节恢复则不支持该容量调整；中间或指标冲突记混合。不单凭更多高斯/拉普拉斯方差上升判成功，不扩大本轮预算追门。
- **交付与硬封板**：交付 `docs/stage_sota/off_q2_report.md`、`output/stage_sota/off_q2/`；Gemini按当前合同独审，再进行三路头脑风暴。OFF-Q2完成后无论正负，离线内部参照探索立即硬封板，无OFF-Q3、reset调参、损失函数或曝光扫参。下一计划直接面向外部基线（GS-LIVM / 3DGS）或 Occlusion01 / Varying-illu01，不自动执行，需另案提审。

**历史未执行建议归档（原reset候选）**：原低reset与cull成对联动（0.01/0.005）及拓扑稳定期后停止reset候选，降级为历史未执行建议留档，不保留活动后续路线；不能以删点数量替代旧地图效用或浮点清理证据。
