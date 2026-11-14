# 2DGS—FAST-LIVO2 毕业计划

**当前状态**：毕业计划；任务/范围/依赖见 **§6**。用户已批准§6，执行中未验收；P3依CPU门，最多6臂；P1-b/新几何评分渲染/7-8未授权。DYN-V1 已结案，仅作证据。

**历史入口**：[DYN-V1前](plan_history_before_dyn_v1_20261110.md)；[A8前](plan_history_through_a8_20261109.md)；[OFF-Q2](plan_history_off_q2_close_20261110.md)；[TB-N2](plan_history_tb_n2_close_20261109.md)；[更早](plan_history_before_b6_slim.md)。正文只留有效规则，历史以报告/独审为准。

## 0. 纪律

- Planner 决策/派发/验收，不写代码；Doc Editor 机械录入，不改参数/裁定，不设计/编码/派代理。
- Architect 既有接口优先；新接口落 `docs/arch/` 由其维护；不改科学参数/冻结实现；CPU 架构不阻已批任务。
- Coder 实现/CPU/GPU/报告；顺位 DS v4.1 Flash Free → GLM 5.3 Flash Free → Go DS v4.1 Flash → 付费 DS。
- Reviewer（Gemini 独立会话）只审本轮，不改产物/门槛/下轮。
批准→Coder→Gemini→Planner→Doc Editor→用户。任务写目标/输入/改动/输出/停止+两硬规则；超参初值不扫参。写区/运行唯一 owner；断流查进程/产物，超时不重跑。
**失败合同**：零优化启动失败记 `launch_failure`，最多 3 次不占 attempt，第 3 次停；修复后 CPU 复验重冻结；已有/无法确认零优化失败占 attempt 不重跑。EXT-G1 OOM 例外仅历史。
**交接**：读 §0/§2/§6；已批§6执行中未验收；P3依CPU门，最多6臂；目录未定，坐标仅规划；不追问日期。

## 1. 研究目标与输入

FAST-LIVO2 提供 RGB、`/cloud_registered`、`/aft_mapped_to_init`；2DGS 建静态地图。法向/离线内部参照硬封板，EXT-G1 取外部参照；CROSS-C1 结案、C2 撤回；原 M3DGR 封板；§28 结束，负收益。

- M3DGR Dynamic01；RTX 3060 6GB；源前 140s。
- bag `output/s6_iso/derived_w1.bag`；manifest `output/s6/tmr_preflight/pf1_current_bag/manifest.json`；身份 `output/s6/tmr_preflight/m2v/identity/identity_split.json`。
- 标定 `config/pinhole_m3dgr.yaml`；320×240，fx=303.89886474609、fy=303.917633066405、cx=164.39886474609、cy=122.76660919189。
- `/cloud_registered` 为当前配准帧非累计地图。21+dB 为来源待核历史表述，不作验收门；已测全图 17.86–20.23dB，非可及上限。30FPS/30dB/ATE<5cm 未达/未测，未经确认不替换；EXT-G1 单配置不足否证 30dB。

## 2. TB-1：固定论文参照

选 **A6 Q_clean**，不用尚未证明去残影收益的 P1_clean 作基线。

| 项目 | 固定值 / 入口 |
|---|---|
| 质量/服务 | fixed40 框外 19.068452dB、全图 17.862165dB；28.034768 有效事件/s |
| 历史源码 | `output/stage_sota/gs_a6/source/repo` |
| 实际命令 | `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/actual_commands.txt` |
| 训练准入 | 最小间隔 1.4285714286s（0.7Hz），位姿门 0.10m/5°；test/拒绝不推进限频水位 |
| 窗口 / 回放 | window32；capacity32、probability0.3；new_frame_priority_n=1；recent_window12、recent_prob0.8；mixed_batch=False |
| 消费 / 几何 | Latest-K4，不等凑批，旧云显式 superseded；exact-vectorized 去重；GS-P1 非对称主点投影 |
| 尺度 / 拓扑 | S1 出生≤0.15m、step 后≤0.25m，截断轴 exp_avg 清零；densify interval280；reset/size4800、reset 值 0.10；其他日程沿实际命令 |
| SH | max_sh_degree=3、features_rest=(N,15,3)，沿原 1000/2000/3000 升阶；active cap3 |
| loss / 源滤 | ROI 联合训练掩码保留；源滤 off；其他 loss/LR 沿实际命令，不新增项 |
| 输入 / 预算 | seed1；source140s / ready160s / hard170s，停止 margin0.5s |

TB-N1/N2 在实验副本纳入；训练环境 `gs_env`，publisher 用系统 Python3 + ROS Noetic。

## 3. 评测与服务合同

- fixed40/末段98：`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`；fixed40=40 RGB 留出，末段98=[105,140)s；配对 image_md5+source_time。
- RGB clamp [0,1]，逐图全元素 MSE→PSNR 后均值；SSIM 列 legacy/严格整窗背景。
- 有效率=唯一 `optimizer_completed` 数/首末单调跨度；raw iter/ready/导出/总 wall 另列。
- test/fixed40 不入训练/缓存/回放；评测 RGB 仅离线。单 seed 探索；主表≥3seed，均值±SD。

## 4. 有效禁区与未完成责任

- 历史关闭：阶段3 稀疏交集/LRRU/体素、低精度3D硬删；SVC/B2/B11 收口；MaskedAdam 不采纳。
- TB-N2 法向封板；OFF-Q2 结案，严禁 OFF-Q3、reset/损失/曝光扫参。
- 原 M3DGR 跨序列随 C2 撤回；不恢复 C2/开 C3/光照调参；仅§28 一次 D02 两臂+条件 CPU+APE，不重放 D03。
- `/home/zcyf/Gaussian-LIC` 后置另批；严禁 `gs_a9` 等分支。
- H6 14.1/14.4Hz 未过 30FPS。
- 封板禁令针对调参与重跑；§6 属证据补齐/协议修复，已批未验收；P3依CPU门，≤6臂。

## 5. 阶段总览

0–6 结论见报告/独审及本节；工作包/依赖见 §6；7/8 锁定另批。

## 6. 毕业工作包与范围裁定

**四包**：P0 数据整理；P1 可逆账本（CPU 证据≠动态成功/前端闭环）；P2 D01 CPU 协议；P3 三 seed。TB1唯一参照；已批未验收；P3依CPU门，≤6臂。

**坐标**：C3.1/C3.2/C4.2/C4.3/C5.1/C5.2/C6.1/C6.2/C6.3 为论文坐标非 plan 节号；目录未定；以后仅编号映射改动，不改协议。

**两硬规则（缺一不派）**
1. 每任务写拟定论文章节号+负结果写法。
2. “动态地图效果”只用预冻结标签的静态/动态分层 PSNR、严格背景 SSIM、离场重访鬼影；全图/框外仅报告。含人物当帧 RGB 非清洁 GT，PSNR 只诊断，不要求去人后更高；静态保护与清洁重访为正向必需。无可靠重访/分层标签则不可判。P1 纯账本判断是组件实验，用下述判断指标，不称地图效果，故不冲突。

**P0：数据整理与口径统一**（C3.1/C6.1/C6.3；0 GPU；CPU≤2h）
- 目标/输入：整理已审终点/预算/吞吐/评测口径为锚点表，不改结论。TB1 17.862165/19.068452、OFFQ1 19.4415/20.3855、EXTG1 20.2259/21.0411。
- 方法：每锚点记数据/身份、分辨率、mask、迭代定义、更新数、源时长、active/ready/wall、导出/评测、硬件/负载、容量/reset/loss/表征，未知 NA；只画终点散点，不连曲线。
- 验收：可引用锚点表；溯源、不可比标注、缺值 NA。PSNR 不用%；全图差 OFF−1.579335、EXT−2.363735dB；误差比只用逐图 MSE 几何均值比 1.43858/1.72335，不冒称算术均值。15% 由 TB1 更新数核算，不借 DYN-V1 4295；799.81s/1116.6s 与 160s 仅预算比 20.00%/14.33%，未统一 wall 不写 1/6；17.86 仅一测点。
- 判断：追加差异事实/不可识别因果/后续算力决策：容量/loss/表征/预算列差，不能由 3 配置分解单因素；当前无预注册收益证据，暂不新增质量扫参，不等于 20.2 上限或放弃已批主表。
- 输出/停止：`docs/graduation/quality_budget.md`、`output/graduation/quality_budget/anchor_table.csv`、`scatter.png`；2h/缺字段交缺口。
- 负结果/依赖：C6.1 写配置权衡/边界，不写失败/普适上限；P3 前置。

**P0 附：吞吐口径勘误**（C3.1）
- DOCX 21.6–24.4 与 `paper_evidence` §14 O2b/§15 G4 两套来源；映射表记 run/window/count/aggregation/reset/load/clock；不改 DOCX/历史，不追认；C3.1 写不可合并原因。

**P0-G：C4.3 几何证据可行性盘点**（C4.3；CPU≤30min 单独预算；0 新训练/0 新渲染）
- 范围：仅索引既有已审 TB-N1/N2 产物路径，不重审数值、不读 checkpoint 张量。
- 清单：预测 normal/depth、LiDAR 参考/时钟/K/pose/masks、early/end 配对是否齐；齐则另预注册 CPU 评分（角度 `acos(clamp(abs(dot)))` 无向口径需标定方向、深度绝对/相对残差、共同可见静态域/覆盖；输入同源只叫一致性非独立几何精度）；只有 checkpoint 则渲染通常需 GPU，不称零 GPU；2D surfel 无厚度轴，2D 尺度不当厚度；平面离散度另需表面参考。
- 输出/缺证：`output/graduation/geometry/artifact_inventory.csv`、`geometry_feasibility.md`；缺字段给证据缺口与最小预算，不静默加 GPU。负结果 C4.3 写早期 RGB 收益不证明几何精度。

**P1：可逆置信账本（候选）**（C5.1/C5.2；CPU 1–2 工作日；0 GPU/不接生产/不改前端；仅预注册）
- 目标/输入：保留被拒观测恢复机会；非改 DYN-V1 阈值/复活旧硬删。reset/硬删仅风险证据，不证删除不可逆。CPU 账本非可渲染场，属替代申请，接口≠研究内容1闭环。仅合法 train 观测/位姿/候选 provenance，test 不入账；无逐点 provenance 用 synthetic 标真实覆盖未测。
- 方法：shadow candidate→quarantine→promotable/rejected/expired；存原始点/法向/时间/稳定点 ID/来源/独立视角证据/理由；静态 GS/优化器/前端零修改；promotable 仅建议，extend/前端反馈另批。体素 0.10m 仅索引，簇分存，不一体素一票。
- source 帧＝0.7Hz 实际准入 train RGB 身份及其因果绑定 LiDAR 观测；一帧多点/多训练步/重复云不增独立票。3 帧跨度天然≥2.857s，删 .5s 门；TTL 10s。基线 .10m 或 5°、3D 一致 .10m、反证 2 独立射线 clearance>max(.15m,.03z)；仅 rejected 留因，不删已发布静态点；遮挡/未观测不作反证，late/future 禁改过去。50000 条/128MiB 为安全硬限非工作点；Python 对象/索引内存实测，不按 60B 猜；容量/TTL 分支合成强制触发，不要求真实触顶。语义无框不足判静态。
- 工程验收：状态守恒/无泄漏/独立票/幂等/容量测试。只评状态账。
- 科学验收（仅离线评分）：已有 40 帧人工验收包；先核同源、身份、源时钟、K/pose、可见性与遮挡，有唯一候选↔像素关联才评分；评测 RGB/标签绝不参与账本决策/阈值选择。算法输入仍 train-only；标签帧若驱动账本会破坏隔离，停该评分交缺口。二维动/静标签只证可见时刻局部类别，不代表 3D 永久运动；边界/遮挡/关联不确定标 unscorable 并报覆盖。
- 判据：冻结每候选首次终态 promote/reject，uniqueID 计数，重复观测不当独立样本；人工标签可见于未来仅离线评真，不回流。报混淆表；记 P=promote、R=reject、S=可评分、D=dyn、T=static：误晋升率=|P∩D∩S|/|P∩S|；误拒绝率=|R∩T∩S|/|R∩S|；静态恢复率=|P∩T∩S|/|T∩S|；动态拒绝召回=|R∩D∩S|/|D∩S|；另报 unknown/expired 与总覆盖。unknown 计入类召回分母，分母 0 记 NA；静态晋升比例不叫误晋升。以同候选“全部永久拒绝”CPU 基线作可逆恢复对照（非新训练）。
- 初始探索支持门：可评分静态恢复率>0 且可评分误晋升率≤5%、promote/reject 各≥20 唯一可评分候选且≥3 独立时段；不足记证据不足，不择样/扫阈值；完整报告覆盖与计数，不称显著/总体有效。5% 为本轮建议容忍门，非历史实测。
- 输出：output/graduation/ledger/ledger_decisions.csv、label_join.csv、confusion.json 及 CPU 报告；阈值冻结后不随标签调。
- P1-b（未来接口，非本轮验收/无执行授权）：P1 不适用 PSNR/鬼影，不产地图改善；未来地图效果至少需真实 promote 接线+固定分层/清洁重访+配对地图证据；单次离线合并只证局部效应非在线长期效果；现不加 GPU 预算。
- 负结果：C5.1/C5.2 写生命周期正确性、可分性/coverage/unknown 边界与稀疏观测不可辨识界限，不自动称生命周期科学有效；研究内容1仍未验证。
- 停止：1–2 工作日或预算/身份错配交缺口；零扫参；误晋升增帧/收紧基线，漏静态延 TTL/放距离须独立证据再审批。

**P2：D01 CPU 协议修复（有条件）**（C3.2；总 CPU≤30min，其中时基诊断≤10min；0 GPU/0 ROS/不重放前端）
- 目标/输入：给 D01 正式位置 APE 或明确不可计算结论。D01 `derived_w1`+官方 GT+现成 evo1.38.1 与 dyn_v1 轨迹清单；D01 冲突 114。
- 时基链：`docs/system_contract` §7.4 及 manifest 支持 published 时间不是传感器源时间；header 重复不是时基偏差证据；cloud1746 不能推导 odom114 原因；`img_offset.1` 不自动当位姿 offset。主指标要独立可信 source↔pose timestamp 映射，无法证明仍 NA。
- 方法：冻结同 §2 源原点 140s 窗∩GT，窗内重清点冲突，完全重复去重、稳定排序；同 stamp 不同位姿非完全重复。追溯来源/消息语义定唯一合法估计序列，只在证据支持发布重复或明确 stream identity 时选择。元数据缺失/矛盾不解则正式 NA 并列外部证据；不用 first/last、平均、加 epsilon、拟合时延。算误差前冻结规则，不反改 DYN-V1 诊断。
- 时基诊断：先有合法唯一估计轨迹，否则只交时基/冲突表，不选 first/last 凑曲线。τ∈[-.25,.25]s 步 .005 共 101 点；所有 τ 共用冻结 140s 窗内同一估计样本集合（每偏移均可配对）、maxdt .020、不外推、报匹配分母，SE3 各 τ 同求解口径。定义 `t_est_shift=t_est+τ`；拟合极小仅 diagnostic，不校正主读数，不作源时钟认证。平坦/边界最小/多峰→无法识别；唯一最小也不自动可信。|τ|×速度只是敏感性量级，绝不称上界；严格界需独立时偏界与连续速度上界，旋转杆臂另计，缺证则未量化。主 offset0 及不拟合时延限制仅主指标；诊断不回流，不改变旧 DYN-V1 正式 NA。
- 评测/验收：合法才 evo SE3 trans_part、scale1、offset0、maxdt .020；报匹配分母与覆盖。官方位置 APE 可报告；未知 UGV→IMU 外参不得称严格同点 ATE。输出评测/冲突来源/不可计算原因。
- 停止/负结果：30min 上限，超时/缺元数据交缺口；C3.2 写协议边界与缺数据，不捏造 ATE。

**P3：三 seed 稳健性**（C6.2；已批，依CPU门；半天预算上限）
- 目标/前置：统一口径给 TB1/B11 三 seed 重复性与同 seed 配对差，兑现均值±SD；不采纳新参数。P0 后 CPU 证明输入/评测/计时同口径，只许测量适配；无法共同口径则分别报重复性，不做算法差因果。优先复用已审同版 seed（严格同配置/数据/预算/测量，记日期）；否则预注册 seed0/1/2 各 A=TB1、B=B11 一对。
- 方法：同会话相邻配对且同负载记录才做主同 seed 差；跨会话只重复性表；同会话仍不保证纯因果，report 负载/时钟差。s0 A→B、s1 B→A、s2 A→B；冻结运行表不挑 seed；每配置≥3 seed，最多 6 新训练臂；旧不合条件单列不凑 n。每臂 source140/ready160/hard170（B11 须原合同 CPU 等价确认，否则不比较）；训练 hard≤1020s，评测≤10min/臂、≤60min，整批 wall≤4h。失败循 §0；缺 seed 不补第四。
- 验收/输出：每 seed PSNR/strict SSIM/有效 events 与资源；均值±SD(ddof1)、同 seed 差值；40 帧≠40 seed；n=3 不证显著/普适。
- 停止/负结果：半天/4h wall 即停，失败按 §0，不扫参；C6.2 写速度-质量折中与 seed 稳定性，TB1 不换；动态裁决不借配置差支持账本。

**依赖、范围与出口**
- 依赖：P0 先；P1 CPU 与 P2 可独立；P3 需口径统一；动态实验需 P1 状态验证+冻结分层证据+另案 GPU 批准。
- 出口：P0 交付时 Planner 必须列外部对比/自采/论文专利范围决策单并提请用户，不按沉默默认免除，日期不追问；独立记录前端反馈 owner Planner+Architect 接口/后续单独因果实验待批，不能账本自动完成；早期法向归 P0 证据表，几何归 P0-G，吞吐归 P0，稳健性 P3。四包合规交付或明确 NA/原因=>本轮证据整理收口，不等于毕业实验齐备；后续只能针对该决策单具体缺口预注册，不自动微消融。
- 研究内容：法向早期已支持（TB-N2 三 seed 早期 +0.805±.140dB；终点未证等效不否定早期；不扩为几何/FPS 已证；不重跑法向）；账本替代/前端反馈待证；外部对照/自采/CCFB 专利列决策单待用户确认。CCFB/专利/数据集承诺待核，写“待确认责任”；SSIM .9 如属开题需核原文。
- 目标/议程：30dB/30FPS/5cm 保留未达/未测；EXTG1 单配置不足证明 30dB 不可能。导师 15min 议程（不发消息、不建会）：原目标、现证据、保留/范围变更/限制、CPU 账本能否替代双高斯场、前端反馈与外部对比/自采是否必须、论文专利是否硬要求。用户/导师确认；未确认不阻 P0/负结果。
- 不新增第五种算法；不设日历排期/送审日。
- 外部审核回应：账本判据采纳但修正分母/可见性；时基诊断部分采纳，非偏差上界；21+ 退出有效门；P0 差异解释采纳但不宣称上限；几何先盘点不承诺零 GPU。预算已批；目录未定；本轮执行未验收。

## 13–27. Stage-SOTA 汇总

A1–A5/A7 见[历史合同](plan_history_through_a8_20261109.md)，§21–26 [归档](plan_history_cross_c2_launch_20261110.md)，§27 [撤回](plan_history_cross_c2_scope_withdrawal_20261110.md)。TB-N1 早期+0.7322、终点+0.084；TB-N2 早期+0.805±.140、终点+.063±.236（[报告](../../../docs/stage_sota/tb_n2_report.md)/[独审](../../../docs/stage_sota/tb_n2_review.md)）；OFF-Q2 18.2108/18.9980（[报告](../../../docs/stage_sota/off_q2_report.md)/[独审](../../../docs/stage_sota/off_q2_review.md)）；C1 [报告](../../../docs/stage_sota/cross_c1_report.md)；C2 撤回（[报告](../../../docs/stage_sota/cross_c2_report.md)/[原合同](plan_history_cross_c2_scope_withdrawal_20261110.md)）。

## 28. DYN-V1：D02 双臂与官方 GT 位置评测（已结案）

D02 两臂 A→B；D03 样本 CPU；D01 既有轨迹 CPU APE；TB1 seed1 唯一差异 `geom_seeded_cc`；输出 `output/stage_sota/dyn_v1/`。

- 结果：B−A 全图 −0.154261、框外 −0.227648dB，严格背景 SSIM −0.005094；A/B 有效 4295/3987；收益未通过。
- 边界：正式 APE NA；D02/D01 冲突 214/114，冲突停该指标；raw/first/last 仅合同外诊断；机制空间证据缺。
- 追溯：[报告](../../../docs/stage_sota/dyn_v1_report.md)/[独审](../../../docs/stage_sota/dyn_v1_review.md)。
