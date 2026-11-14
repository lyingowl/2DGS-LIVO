# 项目上下文包（供网页端 Claude 猜想研究员使用，静态部分）

> 版本：2026-11-08（AUDIT-02 时点）。本包只在**新建对话**时整体发送一次；复用对话时只发送“本轮增量包”。

## 0. 你的角色与纪律
你是本项目的**独立猜想研究员**，不是 Coder、不是 Reviewer，未参与实验执行。你只能看到我粘贴给你的文字，无法读取本地文件、运行代码或查看图像。请遵守：
1. 只依据本包与本轮增量包中的**已审数字**推理；不得编造数字、文件名、论文指标。外部方法的规格、阶数、可比协议一律标注“**需要调研**”。
2. 区分“实测事实 / 推断 / 待验假设”，每条假说必须给出**有区分力的预测**（如果 H 成立应看到 X，不成立应看到 Y），以及用**最少 GPU 运行**检验的方案。
3. 不得建议重开下方“禁区”中的路线，不得建议扫参；单 seed 结果只当探索信号。
4. 输出用中文 Markdown，按文末“输出格式”给出；你的建议需经用户审批才会执行。

## 1. 课题与开题目标（西北工业大学专业硕士，论文题目：面向动态场景实时 3DGS-SLAM 系统）
- 系统：FAST-LIVO2（CPU，ESIKF 激光-惯性-视觉里程计）做前端，GPU 端 2D Gaussian Splatting（2DGS，盘面高斯 + 射线-盘面求交渲染）做在线建图后端，CPU-GPU 异构松耦合。
- 三项研究内容：
  1. 异构闭环架构：后端动态掩膜反哺前端剔除动态点（建图反哺定位）。
  2. 有向 LiDAR 先验的 2D 高斯瓦片初始化：用 FAST-LIVO2 体素平面法向直接构造贴面扁平盘，减少梯度迭代。
  3. 双地图（G_static/G_dynamic）光度-几何联合动态净化，带生命周期管理，不依赖重型分割网络。
- 开题数值目标（多数尚未达成）：全流程 ≥30 FPS；ATE <5 cm 且优于 FAST-LIVO2；PSNR >30 dB、SSIM >0.9；多数据集验证。
- 中期报告（2026-09）承诺：同硬件复现外部系统（如 GS-LIVM、WildGS-SLAM）做同数据对比；补 M3DGR 其他动态/遮挡/光照序列；多随机种子均值方差；动态体素反馈前端并评估定位精度。

## 2. 数据、硬件与输入
- 数据：M3DGR Dynamic01（约 175 s，含行人），实验只用派生包前 140 s；硬件 RTX 3060 6 GB。
- 话题：RGB（派生约 20 Hz）、`/aft_mapped_to_init` 位姿、`/cloud_registered` 世界系当前帧配准点云（约 40 Hz，带 FAST-LIVO2 平面法向字段）。
- 训练分辨率 320×240（标定 K 由 640×480 乘 0.5）。单帧 LiDAR 投影仅覆盖约 1.1% 像素。
- 动态像素占比很低：线上掩膜约 0.4–0.7%（人工标注 40 图包内动态标签约 11%，两者口径不同，不能互换）。

## 3. 评测合同（冻结，不可更改）
- **fixed40**：40 个冻结的 RGB 留出身份（按身份留出，不是时间段留出），主指标。**末段98**：源进度 [105,140) s 固定 train 参考集。**Person16**：fixed40 中有人物框的 16 图子集。
- PSNR：逐图 clamp[0,1] 后 RGB 全元素 MSE→PSNR，再取集合均值。“框外”= 人物检测框膨胀 5px 之外的保守背景域（不是精确静态真值）；SSIM 有 legacy 与 strict（整窗落在背景域内）两种，二者分列。
- 经验噪声门（B4，非显著性证明）：fixed40 PSNR 2s=0.446 dB、SSIM 0.0105；末段98 PSNR 1.358 dB。已知同配置不同 seed 的 fixed40 差可达约 0.8 dB（B11 seed0/1 = 16.56/17.40 dB）。
- 服务指标：有效事件率 = 唯一 optimizer_completed 事件数 ÷ 首尾单调秒数，是“建图训练吞吐”，**不是系统 FPS**。

## 4. 演进与当前底座（关键已审数字）
- 阶段 6 后端基线 B11：约 19 有效 iter/s，fixed40 全图 16.56–17.40 dB。后端吞吐/准入/选帧/回放/间隔参数线已收口。
- 离线参照 D2-A′：从 S4 checkpoint 固定拓扑续训 3000 步，fixed40 全图 18.64 dB（**不是收敛上限**，真正离线上限未测）。
- A2：出生尺度 ≤0.15 m、训练期 ≤0.25 m 双上限（S）带来框外约 +1.27 dB，是 A 系列最大单项增益。
- A4/A5：点云消费积压修复，Latest-K4 最新窗口消费使排队等待 18.57 s→0.128 s，有效率约 25→28 事件/s。
- **A6 Q_clean（当前历史底座）**：框外 19.068 dB、全图 17.862 dB、strict SSIM 0.617、28.03 事件/s、观测匹配约 98.8%、零泄漏。配置：0.7 Hz 准入、窗口 32、K32 回放 p=0.3、densify 间隔 280、S1 尺度双上限＋截断轴 Adam 一阶矩清零、ROI loss-mask、Latest-K4、SH 上限 3。
- A6 F_clean（框内 Q25 深度带 P1 ∪ 地图深度 P2 源头拒点）：框外 −0.296 dB，不采纳。
- **A7**（单 seed1）：Arm-1 = Q_clean + P1_clean（conf≥0.55、核心框内缩、k≥12、Q25+0.35 m）：框外 19.091（+0.023 vs Q_clean）；Arm-2 静态包（2 Hz 准入/K64/SH1/源滤关）：框外 18.297（−0.771）、strict −0.028，失败；Arm-3 = Arm-2 + P1_clean：相对 Arm-2 +0.187 dB（中位 +0.098，去掉 top-3 帧后约 +0.03），去残影未证明也未证伪。Arm-2 退化随源时间变化：0–35 s −1.963、35–70 s −0.535、70–105 s −0.120、105–140 s −0.436 dB；末段98 中未训练的 82 帧反而 +0.226 dB。

## 5. 禁区（已证伪或已收口，不要再建议）
- 单帧稀疏 LiDAR 交集做动态门控（召回锁死约 0.005）；LRRU 零样本稠密深度门控；时序体素多帧投票（静态纹理反复触发）。
- 低精度 3D 体素直接软衰减/硬删已有高斯（退化 2.5/4.4 dB）。
- 继续扫准入率/窗口/回放 p 与 K/densify 间隔/选帧策略；凑更新次数（B2 −1.39 dB）；O4c 旧缓冲复用变体；SVC/B2 历史清理支线。
- 纯 2D 残差当动态（曝光/纹理/遮挡/位姿误差都会触发）；调 quantile/加长窗口作主路线。
- 用 tqdm/循环次数冒充有效吞吐；用人物区含人 GT 的 PSNR 判断去残影。

## 6. 当前开放问题（供你优先思考）
1. 全图 17.9 dB 与开题 30 dB 的差距来源：数据上限（曝光/模糊/位姿-时间同步/分辨率）、在线预算，还是表示/优化？目前没有“全帧原分辨率离线 2DGS”上限。
2. 在固定墙钟预算下，覆盖（更多视角）与拟合（每视角更新数）的权衡；早期视角遗忘。
3. 动态净化在动态占比 <1% 的序列上如何被可靠测量（框外 PSNR 分辨力不足）；能否用“隔离-复核”式轻量双地图替代直接删点。
4. 开题研究内容 1/2/3 的最小可证据化路径（前端过滤 ATE、法向初始化消融、双地图）。

## 7. 输出格式
1. 本轮已审事实基准（只复述增量包中的数字，≤10 条）。
2. 2–3 个有区分力的机制假说：每个含“机制 / 支持证据 / 反证或矛盾 / 区分性预测 / 最小检验”。
3. 对 Planner 当前草案的评估：价值、局限、信息增益是否值得其 GPU 成本。
4. 推荐下一轮最小可执行计划（≤2 个在线臂，写清唯一变量、对照、预期、通过/失败/无结论判据），可附一个备选。
5. 需要调研的外部事项清单。
6. 一段 ≤150 字的总结。


---

# 本轮增量包：GS-A8 之后的机制猜想请求（2026-11-08T21:14:14）

请基于此前的项目上下文（若本对话首次出现，则见上方静态包）与以下增量，按“输出格式”完成本轮猜想。只使用这里出现的已审数字；与早先轮次冲突时以本增量为准。

## A. plan.md 当前状态与本轮/后续节

# 2DGS--FAST-LIVO2 在线动态地图实施计划

**接手入口**：先读本文件即可取得当前基线、禁止重复路径、测量合同和下一任务；详细证据按节内链接追溯。
**当前状态**：GS-A7实验、Haiku独审、报告勘误及猜想轮转完成；静态包失败，P1_clean仅候选。Q_clean框外19.068452dB/全图17.862165dB作为论文基线TB-1参照。当前§20仅推进A8-0 CPU修复与A8-0b既有日志预算诊断；原2Hz/K64/SH3 GPU臂暂停，不自动转跑其他臂。下一步按CPU证据选择论文消融，另待用户审批。

## 20. GS-A8：CPU入口修复与早期更新预算诊断（CPU执行；GPU暂停）

目的与取舍｜采纳用户R1/R2，先用已有账回答“早期视角是否实际少更新”。时间段退化不要求SH作用均匀，更新计数差异也不能排除SH交互。撤下原2Hz/K64/SH3单臂执行计划；CPU结果只改变推荐，不自动授予GPU权限。输入为A7已审报告/修订独审、A6 Q_clean必要账本，不重审旧阶段。

- [ ] A8-0 真实入口与接纳测量修复。Coder目标：关闭attach_render入口测试缺口、runtime train_admitted空值。读取实际调用链及当前变更，在新工作版本修正接纳身份的所有者/调用，不改A7冻结源；测试必须穿过真实构造和attach_render接线，覆盖off不构造filter、p1_clean不构造render_fn且零源渲染、旧布尔兼容。输出CPU测试与代码差分、真实accept_train和运行时身份汇总一致的fixture。预期消除已知启动错误及缺数；不得复制实现写伪入口测试，不启动ROS在线/GPU探针。M1 kept聚合与M3全量逐框账留下一次ON实验前修，不扩本轮。

- [ ] A8-0b 旧日志CPU预算核对。Coder目标：比较Arm-2与Q_clean早期身份实际获得的更新和最近更新时间。输入为各自accept_train/采样/optimizer_completed/history replay账及冻结身份/源时间映射；输出每身份接纳、实际参与完成更新次数、首末更新时刻、是否回放、证据缺失量。以真实完成事件关联实际训练身份，同步区分batch参与次数与optimizer事件数，去重按原唯一事件定义；不以总步数÷接纳数代替实际更新，不将selected当completed。报告源时间[0,35)、[35,70)、[70,105)、[105,140]s固定分段的身份数、总更新、每身份中位数/分位数、零更新比例、最后更新距终点时间。两臂训练集合不同，另列共同身份配对与独有身份，避免新增帧拉低均值便判旧帧饥饿。

- [ ] A8-0c fixed40邻域与分流判据。用已有标定/位姿可直接映射时优先报相机位置/角度距离；轻量时间代理固定每个fixed40源时间±2.0s内合法训练身份，报告邻域实际更新总数和身份数，无邻域单列缺覆盖，不得跨段补近邻。±1s/±3s仅CPU敏感性检查，不按结果挑窗口；时间邻近不保证空间可见性。若早期共同身份更新中位比Arm2/Q≤0.70，且2s邻域总更新也≤0.70、1/3s方向一致，记“早期更新预算明显减少”，取消救2Hz/K64的GPU建议；若共同身份及邻域均在0.90–1.10且无明显末更时间恶化，记“未见明显计数稀释”，SH解释保留。其余或关键日志不能关联则无定论，不强行补证、不追加GPU。0.70与±10%为本次资源分流操作阈值，非因果显著性门；报告连续数值优先，失配分母公开。

- [ ] A8-0d 交付与独审。Coder交docs/stage_sota/gs_a8_cpu_report.md与output/stage_sota/gs_a8_cpu/（CPU测试、逐身份/分段/邻域CSV、可复算脚本及缺口）。Haiku核真实入口、身份关联、完成次数/分母和结论；无GPU、无训练或新渲染、无hash。Planner整合后提交下一GPU任务，不把CPU分析当作证明遗忘或SH无效。

下一GPU取舍｜优先把预算用于TB-1法向初始化消融的准备：先确认实际初始化法向有效率与采用率，再定义单位四元数对照及相同尺度、种子、训练/评测合同，避免把旋转与尺度同时改动。R3（0.7Hz/K32/SH1/off对Q_clean SH3历史参照）作为确有SH研究问题时的替代；历史单seed探索结果不能直接充当论文最终主表。R4全帧离线上限有价值，但必须排除fixed40/test训练泄漏并明确训练步数、分辨率和预算，30k离线不是一次短在线运行的等价成本。本轮两者均未授权执行。

### 外部审核回应（AUDIT-01/02，2026-11-08）
采纳论文证据优先转向、R1/R2/R5；R6仅向前生效，不追认A7。部分采纳R3/R4：优先准备法向消融，不同时开多条GPU线；不采纳“SH退化必均匀”“更新数减少就坐实唯一根因”。文档历史迁移暂不做，Planner仅有plan.md写权限且搬迁不是本轮科学阻塞。

AUDIT-01 F1–F2：接受从局部调参转论文证据。TB-1选A6 Q_clean，不选尚无终点去残影收益的Arm-1；源码参照 `output/stage_sota/gs_a6/source/repo`、实际命令 `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/actual_commands.txt`，0.7Hz/K32/SH3/off、interval280/S1/ROI/Latest-K4固定；A8工程修复另列差分，不能冒称历史同版本。论文主表计划≥3seed报均值/标准差，当前单seed只探索；B系列0.84dB不直接当A系列噪声估计。

F3：法向初始化在线采用率尚未有本轮可用计数，不把外审“87%有效”当采用率；下一证据任务先核有效/采用/回退分母再提消融。F4：不采纳直接把Quarantine写成已选实现，前序时序体素失败与新方法差异尚未证；推荐与导师申请将方法表述调整为已有源头过滤+loss-mask及其适用边界，是否接受变更由用户/导师裁定，阶段7/8不自行解锁。

F5：30FPS、30dB、ATE5cm均保留原目标及未达/未测状态，训练28事件/s不替代FPS；分层实时指标用于解释，不自动改验收定义。离线上限要同holdout、同分辨率比较，不由低上限直接断言数据是唯一原因。F6：外部对照优先评估同传感器GS-LIVM与离线原生2DGS的协议/6GB可行性，尚需调研；不能保证零成本。WildGS-SLAM及Occlusion01/Varying-illu01列待核资源和数据协议，未批准启动；具体排期需用户提供送审/答辩截止日期。

AUDIT-01 C3–C6：隔离复核和前端ATE暂不立项，不将检测缓存前置过滤自动称为后端反哺闭环，也不保证CPU-only。采纳“人物离场后背景重访”作为未来去残影证据方向；轨迹体内高斯计数含静态背景，不能直接叫鬼影真值，须有可见性与静态参照。全图21+dB研究目标与开题30dB差距分别列示，不用框外指标替换。

### 网页端独立猜想流程（下一次独审后启用）
按docs/web_hypothesis/driver_runbook.md，由opencode computer_use + mimo-v2.6-flash-free驱动Chrome的Claude Sonnet Medium；账户Padlo→maryam，按脚本15万字符/<4轮决定同账户复用，额度耗尽exhaust后重新build，不跨账户复用。产物docs/stage_sota/gs_<r>_hypotheses_web.md仅为猜想，Planner选择性采纳，不能代替Haiku独审。驱动仅可执行手册所列打包脚本子命令及操作claude.ai，不改plan/源码/报告/审查，不上传本地文件。

账户选择（用户已澄清）：直接向mimo指定Chrome启动页用户名Padlo→maryam，由mimo视觉确认所选Chrome用户，并在claude.ai核实当前账户；registry的chrome_profile占位不再是执行前置，不要求用户另填映射。若视觉名称不符或登录失效则停报，不猜账户。首次运行仍按用户要求人工旁观。

轮转依赖：A8 CPU修订已通过Haiku F1–F4定点复核，报告与独审使用gs_a8_cpu_*；打包脚本已支持标准路径优先、CPU路径回退及来源标注（7/7路径测试）。发送前重新build并确认最终修订结论在包内，不能发送缺失或截断关键结论的包。账户已可按可见用户名选择，不阻塞R1/R2或后续派发。


### A8 CPU交接（2026-11-08，待独审）
Coder session `ses_e41d3650fffeUDaPtM5CbVcwCL` 已交 `docs/stage_sota/gs_a8_cpu_report.md`、`output/stage_sota/gs_a8_cpu/`。免费DeepSeek断连后按顺位GLM免费（额度耗尽）→Go DeepSeek接续；无GPU。报告记录真实入口14/14、原合同20/20 CPU通过，修复runtime train_admitted并完成旧日志分析。待独审读数：早期共同身份8个，完成更新中位Arm2/Q=29/91（比0.3187）；末更距停止62.76/1.54s；2s邻域总更新比0.7574，1/3s为0.7333/0.7632。未满足预注册双≤0.70分流条件，也未满足0.90–1.10近似条件，保留连续下降事实，机制未定；不因此自动重启SH GPU臂。
Haiku已派审（调用cell `16`），尚待报告 `docs/stage_sota/gs_a8_cpu_review.md`；下一步接收审查、处理必要勘误，再交mimo网页猜想。账号Padlo已由Coder同步registry/runbook/打包脚本，未运行网页；首次仍须用户旁观。

A8 CPU验收更新｜Haiku session `3c2283ff-c713-4172-a3db-dd1681b7805e` 已完成F1–F4定点复核：真实构造初始化、实际摘要写出故障隔离、fixture与估算量解释全部通过；首版失败证据保留。A8-0修复仅在 `output/stage_sota/gs_a8_cpu/source/repo` 工作副本，未部署根工作树或启动GPU。共同身份与邻域预算下降及末更提前数值采信；0.343均值比不能替换0.7574邻域总比，形式分流未定。该门未触发不等于必须运行救2Hz实验，Planner仍可依据论文价值选择不投入；最终推荐待网页猜想整合。网页轮使用Padlo→maryam，产物gs_a8_hypotheses_web.md，下一步派mimo。

网页轮派发结果｜mimo-v2.6-flash-free session `ses_e4148b251ffeXD2UemZcT3dZtr` 在任何工具动作前返回 `Free usage limit reached`。未启动Chrome、未发送上下文、未切账户；这属于OpenCode驱动模型额度，不是Claude网页Padlo额度，不执行exhaust或切maryam。待mimo额度恢复或用户授权替代驱动模型后接续同一网页轮；不得以本地猜想冒充网页产物。CPU验收和GPU暂停结论不受影响。

## B. 独立审查（Reviewer）摘录

（来源：docs/stage_sota/gs_a8_cpu_review.md；性质：CPU 分析轮）

## 0. 裁定摘要

| 项 | 独立裁定 |
|---|---|
| A8-0b 全部数值（4,313/4,447、14/15、193/82、31 common） | **采信**——从原始日志独立复算，逐位一致 |
| A8-0b 身份关联 / 去重 / batch 次数语义 | **采信**——0 重复键，每个完成回执恰 1 selection + 1 participant |
| A8-0b 分段、共同身份、末更时钟、位姿距离 | **采信**（分段分母 50/50/48/45 vs 22/21/20/19 复现；末更用 `measurement_stop` 正确） |
| A8-0c ±2 s 邻域 0.7574 / ±1 s 0.7333 / ±3 s 0.7632 | **数值采信**；三估算量已并列（多重 0.7574 / 唯一 0.7243 / 每身份均值 0.3431）。**每身份均值回答不同问题，不得替换邻域总比使 conjunction 通过**（见 §3.2、§9.4） |
| “去掉最大正增益”之外的分流阈值不替换因果 | **采信**——报告明确写 0.70 为资源分流阈值、非因果门，连续值优先 |
| A8-0 真实入口修复（off 零构造 / p1_clean 零渲染 / 旧布尔） | **采信**——逐项复核成立 |
| **A8-0 消除 runtime `train_admitted` 空值** | **首版阻断（F1）→ 修订后采信**：`__init__` 经共享 initializer 拥有四字段，真实摘要非空；真实写出路径错误隔离已独立验证（§9.1） |
| **A8-0 train_admitted 真实所有者** | **首版阻断 → 修订后采信**：`CameraProvider.__init__` 第 364 行调用 `_init_a7_train_state(self)`，与 `PointCloudProvider` 共用同一 initializer |
| 结论 `undetermined_by_operational_thresholds` | **采信**——在报告自己声明的阈值下推导正确，且与连续值一致 |
| “Independent recomputation PASS 66/66” | **首版降级 → 修订后采信改名**：现为 “derived-table internal consistency 70/70”，报告与 schema 均已更正（F2） |

一句话：**A8-0b/0c 的分析数字可信、可独立复算，分流结论 `undetermined` 成立，且连续稀释证据（共同中位 0.3187、邻域均值 0.3431 等）保留有效；首版阻断缺陷 F1 已在修订版修复 —— 真实 `CameraProvider.__init__` 现在经共享 initializer 初始化四个身份字段，真实写出路径在单字段故障时只写入 `train_admitted_error` 而不再丢失整段摘要。F1–F4 验收通过。**

---

## 1. A8-0：真实入口修复（首版阻断缺陷 F1；已在修订版修复，见 §9.1）

> 本节为首版（2026-11-08 首轮）发现原文，保留为失败证据与修复依据。
> 当前代码状态以下方 §9.1 为准：该缺陷已修复并验收通过。

### 1.1 事实

`scene/__init__.py` 中四个身份属性**只在 `PointCloudProvider.__init__` 赋值**：

```
scene/__init__.py:1389   self._a7_train_events = 0        # PointCloudProvider.__init__
scene/__init__.py:1390   self._a7_train_rows = []
scene/__init__.py:1391   self._a7_train_seen_md5 = set()
scene/__init__.py:1392   self._a7_train_seen_uid = set()
```

`CameraProvider`（`class` 起于 286 行）的 `__init__` 里**没有任何 `_a7_*` 赋值**（AST 检查：`CameraProvider_init_assigns_a7_state = []`，`PointCloudProvider = [4 个属性]`）。而 A8 把 `a7_summary()` / `write_a7_train_ledger()` 加到了 `CameraProvider`（649/653 行），读取的正是这四者；同时 `CameraProvider._append_accepted_camera`（584 行）在第 602–611 行写入它们。写入者与初始化者仍然错位。

### 1.2 实测后果（`probe_provider_a7_state.log`）

```
A7 frozen  CameraProvider has a7_summary = False
A7 frozen    -> hasattr()==False 兜底，train_admitted 保持 None，运行末摘要仍写出
A7 frozen    accept-branch increment raises AttributeError (swallowed by bare except: pass)
A8 working CameraProvider has a7_summary = True
A8 working   -> RAISES AttributeError: 'CameraProvider' object has no attribute '_a7_train_rows'
A8 working   accept-branch increment raises AttributeError (swallowed by bare except: pass)
```

三点结论：

1. **A8-0 目标未达成且反向恶化。** A7 时 `hasattr` 守卫使 `train_admitted=None`、摘要文件照常落盘；A8 去掉了守卫，同一输入变成 `AttributeError`。
2. **回归范围超出单字段。** `train_slam.py:7125` 的 `_a5_summary = dict(...)` 是**一次性字典构造**，`train_admitted=a7_runtime_identity(camera_provider)` 在 7146 行位于其中；外层 `try` 起于 7085、`except Exception as _a5_summary_error` 在 7260 行仅 `rospy.logwarn`。因此该异常会跳过 7085–7260 整段：`gs_a5/gs_a6/gs_a7_runtime_summary.json`、`gs_a7_train_identities.csv`（7238）、`gs_a7_batches.csv`（7246）、`gs_a7_loaded_paths.json`、`gs_a7_observations.csv`（7186–7192）全部不写。复算脚本已动态验证：`a5_summary_construction = "AttributeError -> 整段跳过"`。
3. **即使摘要不抛错，接纳记录仍是空的。** 602 行 `self._a7_train_events += 1` 同样抛 `AttributeError`，被 573–574 的 `except Exception: pass` 吞掉，因此 `_a7_train_rows` 永远不会追加任何一行。两条路径都坏。

A7 三臂与 Q_clean 都是 **live ROS 运行**（`actual_commands.txt` 无 `offline_replay_dir`，且带 `--gs_a5_latest_enabled`），走的就是 `CameraProvider` 分支（4220 行），所以该缺陷会在下一次 live 运行上直接生效，**不是死代码**。

### 1.3 为什么 14/14 没抓到

`scripts/test_gs_a8_entry.py:155` 用 `CameraProvider.__new__(CameraProvider)`（跳过 `__init__`），紧接着 157–160 行**手工写入**四个属性：

```
155  provider = CameraProvider.__new__(CameraProvider)
157  provider._a7_train_events = 0
158  provider._a7_train_rows = []
159  provider._a7_train_seen_md5 = set()
160  provider._a7_train_seen_uid = set()
```

`runtime_summary_non_null`、`accept_train_matches_runtime_summary`、`provider_owned_csv_matches_summary` 三项因此只证明了 helper 与 CSV 写盘逻辑自洽，**没有证明真实构造路径**。这与 A7 那次“直接构造 filter 而未走 `attach_render`”是同一类测试保真度缺口，只是搬到了身份统计上。报告 §1.3 把 fixture 描述为“feeds … through the real `CameraProvider._append_accepted_camera` branch”本身不假（确实调用了真实方法），但未披露前置播种，读者会误以为覆盖了 `__init__`。

### 1.4 应当被采信的部分

A8-0 的另三项确实修好，逐项复核通过：

- `resolve_a7_filter_mode`：`None+False→off`、`None+True→p1p2`、显式优先、非法值 `SystemExit`（`test_gs_a8_entry.log` 前 4 行 + 我复核 `scene/gs_a8_entry.py`）。
- OFF 不构造、不 import：子进程探针输出 `True False`，与 `gs_a8_entry.py` 的惰性 import 一致。
- `p1_clean` 零源渲染：`render_fn` 为 `None`；把抛错哨兵塞进 `render_fn` 后 `union_rejected=12, render_calls=0`。`scene/gs_a7_source_filter.py:134` 对 `MODE_P1_CLEAN` 直接 `return None`，语义闭合。
- `attach_render` 接线：`attach_a7_snapshot` 单点调用，A4/A6/A7 三个 filter 均有该方法（`gs_a4_pipeline.py:252`、`gs_a6_source_filter.py:81`、`gs_a7_source_filter.py:115`）。

---

## C. Coder 报告摘录

（来源：docs/stage_sota/gs_a8_cpu_report.md；性质：CPU 分析轮）

# GS-A8 CPU report: real-entry repair and early update-budget reconciliation

Date: 2026-11-08
Revision: post-review F1–F4 corrections (real `__init__`, checked summary,
derived-table consistency, estimand disclosure)
Plan contract: `plan.md` §20, A8-0 … A8-0d
Evidence root: `output/stage_sota/gs_a8_cpu/`
Working source: `output/stage_sota/gs_a8_cpu/source/repo/`
Frozen reference (read-only): `output/stage_sota/gs_a7/source/repo/`

**Verdict in one paragraph.** The first A8-0 submission failed independent
review: `CameraProvider` received `a7_summary()` but its real `__init__` never
initialized the four `_a7_train_*` fields, so the call raised `AttributeError`
inside the shared run-end summary block, and the 14/14 test hid this by using
`__new__` plus manual seeding. This is now repaired in the A8 working copy:
`CameraProvider.__init__` owns the four state fields through a shared
initializer, the summary call is locally checked and records
`train_admitted_error` without skipping the rest of the summary, and the test
constructs the provider through the real `__init__`. The fixed real-entry suite
passes **18/18**, the A7 contract suite **20/20**, and the derived-table
internal-consistency check **70/70**. On the existing logs, Arm-2 completed
**4,313** optimizer updates across **193** train identities versus Q_clean
**4,447** across **82**; selected but uncompleted events are **14** and **15**
and are reported separately. Early common identities (8) received a median of
**29.0** versus **91.0** updates (ratio **0.3187**), while the early fixed40
±2.0 s **multiplicity-counted neighborhood total** ratio is **0.7574**, above
the plan's **≤0.70** conjunction. The same neighborhood has unique-total ratio
**0.7243** and per-identity mean ratio **0.3431**; these are different
estimands, and the per-identity mean does not replace the multiplicity total.
The early last-update time is also worse for Arm-2 (**62.76 s** versus
**1.54 s** to measurement stop; **66.43 s** versus **5.73 s** to run end).
The operational verdict remains
**`undetermined_by_operational_thresholds`**: continuous dilution evidence is
valid, but the pre-declared conjunction does not pass and the result is far
outside the “no obvious dilution” band. No GPU run, no forced supplemental
evidence, no new rendering and no training were performed.

---

## 1. A8-0: real-entry construction, attach and runtime identity

### 1.1 Root causes

1. **A7 owner mismatch.** `train_slam.py` called
   `camera_provider.a7_summary()`, but A7 defined `a7_summary` on
   `PointCloudProvider`. `CameraProvider` had no such method, so the call
   returned `None` in all three A7 arms.
2. **The real `attach_render` entry was untested.** The A7 CPU suite
   constructed `A7SourceFilter` directly and called `filter_points`; it never
   executed the `train_slam.py` construction → `attach_render` path. The missing
   `attach_render` method was consequently found only at the A7 r3 launch.
3. **First A8 attempt: method moved, state not moved (review F1).** A8 added
   `a7_summary()` to `CameraProvider`, but the four fields it reads
   (`_a7_train_events`, `_a7_train_rows`, `_a7_train_seen_md5`,
   `_a7_train_seen_uid`) were still initialized only in
   `PointCloudProvider.__init__`. The real `CameraProvider` therefore raised
   `AttributeError`; because the call sat inside the shared
   `_a5_summary = dict(...)` construction, the exception skipped the whole
   run-end summary/CSV block. The 14/14 test used `CameraProvider.__new__` plus
   manual attribute seeding and did not exercise `__init__`.

### 1.2 Repair (A8 working copy only)

New shared module `scene/gs_a8_entry.py` (79 lines):

- `resolve_a7_filter_mode(mode_raw, legacy_bool)`: explicit mode wins; absent
  mode maps the old boolean to `p1p2`; otherwise `off`.
- `construct_a7_filter(...)`: returns `None` for `off` or no observation queue;
  otherwise constructs `A7SourceFilter` with `render_fn=None`. The filter module
  is imported lazily only for a non-OFF mode.
- `attach_a7_snapshot(ctx, pipe, background, logger)`: calls the real
  `ctx.attach_render(pipe, background)` exactly once.
- `a7_runtime_identity(provider)`: calls the provider-owned `a7_summary`.
- `a7_runtime_identity_checked(provider)`: returns `(summary, error)` and
  isolates a single failing summary without hiding it.

`train_slam.py` now uses those helpers at the real runner sites and no longer
contains an inline `A7SourceFilter(...)` construction or an inline
`_a4_snapshot_ctx.attach_render(...)` call. The summary call is evaluated once,
before the shared dictionary, and both the A5 and A7 summaries record
`train_admitted_error` (null on success) while the rest of the summary block
continues to write.

`scene/__init__.py` now has module-level `_init_a7_train_state(owner)`,
`_a7_train_summary(owner)` and `_write_a7_train_ledger(owner, path)` helpers.
`CameraProvider.__init__` calls `_init_a7_train_state(self)` next to
`self._flow = flow`, so the provider that owns `a7_summary()` also owns the
four state fields. `PointCloudProvider` calls the same initializer. A failure
while appending a single accepted-train row is now logged instead of swallowed
by a bare `except: pass`.

Diff against the A7 frozen source (`diff/diffstat.txt`):

| File | Change |
|---|---|
| `scene/gs_a8_entry.py` | new, 79 lines |
| `scene/__init__.py` | +65 / −37 |
| `train_slam.py` | +24 / −19 |

The A7 frozen source was not edited. No production default was changed; the
A8 code is a working copy under `output/stage_sota/gs_a8_cpu/source/repo/`.

### 1.3 CPU tests actually executed

Command:

```bash
source /opt/ros/noetic/setup.bash
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  output/stage_sota/gs_a8_cpu/scripts/test_gs_a8_entry.py
```

Result: **18/18 PASS** (`tests/test_gs_a8_entry_v2.log`,
`tests/test_summary.json`). Covered:

| Requirement | Test evidence |
|---|---|
| OFF constructs no filter | `off_no_construct_no_import`: `construct_a7_filter` returns `None`; fresh interpreter confirms `scene.gs_a7_source_filter` is not imported |
| `p1_clean` builds no `render_fn` | `p1_clean_constructs_with_render_fn_none`: `A7SourceFilter`, `mode=p1_clean`, `render_fn=None` |
| Real `attach_render` wiring | `real_attach_render_entry`: shared helper binds `pipe`/`background` and the object actually has `attach_render` |
| Zero source renders | `p1_clean_zero_source_render`: a throwing sentinel is installed as `render_fn`; filter reports `union_rejected=12`, `render_calls=0` |
| Runner uses the shared entry | `runner_uses_shared_real_entry` (AST scan finds the shared helpers) and `runner_has_no_inline_filter_construct` |
| Summary failure is not silent | `runtime_summary_failure_isolated`: a raising provider returns `(None, "RuntimeError: boom")`; `runner_records_identity_summary_error` confirms the field is written |
| Real `CameraProvider.__init__` owns state | `provider_init_owns_a7_state`: all four fields exist on a freshly constructed provider; `p

…（报告摘录 已截断，原长 25105 字符）


## D. 外部战略审核意见（供参考，可反驳）

## AUDIT-02｜审核对象：plan.md §20 GS-A8 草案（sha1 `59cbd51`，mtime 2026-11-08 18:07）

### 总体看法
A8-0 的 CPU 修复值得做；A8-1 用一次 GPU 去救一个已失败的配置（2Hz/K64），**按现有证据看，成功概率低、对论文的价值也低**。另外 plan.md 没有回应 AUDIT-01；即使全部不采纳，也建议简短说明理由。

### 建议菜单（按推荐度排序，可单选或组合）

| ID | 建议 | 成本 | 预期收益 | 推荐度 |
|---|---|---|---|---|
| R1 | **A8-0 照做**（train_admitted 修复、真实入口 attach_render 测试） | CPU | 关掉 A7 启动失败的根因，后续所有 ON 臂都受益 | ★★★ 直接采纳 |
| R2 | **在 A8-1 前加零 GPU 判别门 A8-0b**（见下文“证据推理”）：用 A7 Arm-2 与 A6 Q_clean 已有的接纳/采样/optimizer 账，算 fixed40 各时间段邻近训练身份的**真实更新次数与最后更新时刻**。若 Arm-2 早期身份更新数明显低于 Q_clean → 预算/覆盖稀释已基本坐实，A8-1 取消或降级；若两者接近 → SH 解释才有足够先验，再跑 A8-1 | CPU，约半天 | 可能省掉一次 GPU 运行，并直接得出机制结论 | ★★★ |
| R3 | **如果仍要测 SH，改在 Q_clean 底座上做 SH1-vs-SH3**（0.7Hz/K32/SH1/off 单臂，对 Q_clean 历史参照） | 1 次 GPU，与 A8-1 相同 | 结果是“已采纳底座上的 SH 阶数消融”，可直接写进论文消融表；A8-1 的结论只适用于已失败的配置 | ★★ 作为 A8-1 的替代 |
| R4 | **用这次 GPU 预算换成论文证据**：法向初始化消融的第一臂（Q_clean 底座，出生旋转改为单位四元数，其余不变），或上限阶梯 L0（全帧离线 2DGS） | 1 次 GPU | 对应开题研究内容 2 / 30 dB 目标定标，目前完全空缺 | ★★（与 R3 二选一） |
| R5 | **文档卫生**：第 4 行“当前状态”和 §5 总览中 Stage-SOTA 一行仍停在 A6/A7 待审批，与 §19/§20 矛盾；建议更新为“A7 结案、A8 待审批”。§12.8.35–§18 可迁入历史文件 | 几分钟 | 接手人不被旧状态误导 | ★★ |
| R6 | **A7 预算偏差的规则修订**：零优化步的启动失败按“≤3 次、只记录、不计 attempt”写入 §0，A8-1 中“任何启动失败立即停报”与之统一 | 文档 | 避免 A7 那样的口径争议再次出现 | ★ 可选 |

### 证据推理（R2/R3 的依据，供 Planner 判断）
- Haiku 复算的分段结果：Arm-2−Q_clean 框外在 0–35 s 为 **−1.963 dB**，35–70 s −0.535，70–105 s −0.120，105–140 s −0.436；last98 中 Arm-2 **未训练的 82 帧反而 +0.226 dB**。
- 如果主因是 SH1 欠拟合，退化应在各时间段大致均匀，而且不太可能让末段未训练视角变好。实际看到的是**早期大幅退化、末段持平甚至改善**，这更像固定墙钟预算下“新帧密集准入挤占早期视角回放/拟合”。B2（凑次数）、B11（回放挤占末段）都出现过同一规律。
- 因此 A8-1 最可能的结果落在 A8-3 的“中间值/混合结果”区间，仍需下一轮才能裁定。R2 能在不花 GPU 的情况下先回答“早期视角是否真的少更新”。
- 需要注意：上面只是基于分段数据的推断，SH 与准入可能存在交互，R2 正是用来检验这一点的；如果 R2 显示更新数接近，A8-1 的理由反而更充分。

### 延续 AUDIT-01、仍建议 Planner 给出取舍的事项（不要求本轮执行）
1. **论文基线 TB-1 冻结**（建议 Q_clean 或 Arm-1）。A 系列已连续 8 轮各改一点，没有冻结点，论文消融表无法统一参照。
2. **统计门**：论文主表至少 3 seed。A7 的 P1_clean +0.187 dB（中位 +0.098）低于已知同配置 seed 间差（约 0.8 dB）。
3. **开题三项研究内容的去向**：法向初始化消融、双地图（或“隔离-复核”轻量版）、前端过滤 ATE，各自是做、改写还是向导师申请变更。
4. **中期承诺的外部对比与跨序列实验**（GS-LIVM / WildGS-SLAM、Occlusion01 / Varying-illu01）何时启动。

---