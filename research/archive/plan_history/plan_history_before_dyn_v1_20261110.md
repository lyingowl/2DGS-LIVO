# 2DGS—FAST-LIVO2 当前实施计划

**当前状态**：§27 CROSS-C2已按用户最新研究范围撤回结案（未进行GPU验证，M3DGR跨序列线随本次撤回收口）；§26 CROSS-C1已结案（独审接受，严格限制引用）；§25 EXT-G1已结案（报告勘误与原始记录恢复完成，见 [report_errata.json](../../../output/stage_sota/ext_g1/report_errata.json)）；OFF-Q2内部参照与法向初始化维持硬封板；下一阶段Gaussian-LIC外部在线同口径对照仅待规划/审批，不能自行运行。

**历史入口**：[CROSS-C2撤回前全文与原合同](plan_history_cross_c2_scope_withdrawal_20261110.md)；[CROSS-C2启动归档](plan_history_cross_c2_launch_20261110.md)；[CROSS-C1结案归档](plan_history_cross_c1_close_20261110.md)；[EXT-G1结案归档](plan_history_ext_g1_close_20261110.md)；[修改前全文及原合同](plan_history_through_a8_20261109.md)；[EXT-G1启动与合同归档](plan_history_ext_g1_launch_20261110.md)；[OFF-Q2合同与过程归档](plan_history_off_q2_close_20261110.md)；[OFF-Q1归档](plan_history_off_q1_close_20261110.md)；[TB-N2归档](plan_history_tb_n2_close_20261109.md)；[TB-N1归档](plan_history_tb_n1_close_20261109.md)；[更早历史](plan_history_before_b6_slim.md)。正文只保留当前有效规则，历史结果以各轮最终报告/独审为准。

## 0. Agent 纪律与工作流

### 角色与写区
- **Planner**：科学决策、派发、证据取舍与验收，不写代码；文书交Doc Editor。本轮用户临时授权仅代写 `plan.md`、`progress.md`，完成后恢复分工。
- **Doc Editor（Antigravity Gemini 3.8 Flash）**：仅按指令维护 `plan.md`、`plan_history_*.md`、`progress.md`、`docs/paper_evidence.md`；不改参数/裁定，不代写其他角色产物。计划上限20000字节，结案合同无损归档后压表。
- **Coder**：实现、CPU检查、获批GPU及报告。顺位：OpenCode DeepSeek v4.1 Flash Free → GLM 5.3 Flash Free → Go DeepSeek v4.1 Flash → 用户付费DeepSeek。
- **Reviewer（独立Gemini新会话）**：仅审本轮，只写独审及证据；不改被审产物、加门槛或设计下一轮。
- **Architect（Codex GPT 6.1 Terra）**：维护分叉与功能域蓝图。新增功能沿[已有接口](../../../docs/arch/next_evidence_interfaces.md)，缺接口才设计；CPU架构不阻塞已批准GPU。重构另批并附CPU等价测试，不改运行中冻结源码，不增 `gs_a9` 等轮次模块。[ARCH-1](../../../docs/arch/arch_1_blueprint.md)已交付。

### 轮转与交付
用户批准 → Coder连续完成CPU准备、条件GPU及报告 → 独立Gemini审查 → Planner形成独立猜想，同时Sonnet与另一Gemini并行独立猜想 → Planner取舍 → Doc Editor录下一轮待审计划 → 用户审批再执行。一次审批覆盖约定CPU与条件GPU，不拆CPU独审、二次审批；真实缺口只停受影响工作。网页端流程已停用。

方案写问题/方法/预期/验证；任务列目标/输入/唯一改动/输出/停止条件。数据与方法须先符合研究范围，再查画面可辨性等技术条件。超参给初值及允许调参方向，零扫参合同不扩大；列相关低纹理、运动、遮挡等失败边界，未知标“需要调研”。Reviewer提示词明确目的/对象/核项/权限/输出，核数据协议、因果隔离、指标资源、结论强度与原合同验收；复用有效证据，不重审已过旧阶段、不增无依据兜底或审批门。猜想代理不互读，各交证据/机制/区分预测/最小验证/失败边界，不替代独审。

共享写区或运行只有一个活跃owner；独立副本冻结，保护已有修改与旧入口语义。断流先查原session、进程与产物，再接续；工具超时不等于实验失败，不重复启动。记录命令、身份、时钟、完成事件及产物，普通追溯不新增hash。输入被移走或删除时先停下并报告，不擅自从回收站恢复；用户撤回执行后须确认进程实际停止，不以已发送消息代替停机。生产默认、前端估计器、历史地图等越界操作另批。

**失败合同**：零优化启动失败记 `launch_failure`，最多3次、不占attempt，第三次即停；修复后CPU复验重冻结。已有优化或无法确认零优化的失败占attempt且不重跑。EXT-G1单次OOM例外仅属该历史合同。

### 0.5 新会话极简交接卡
- 先读§0、§2固定TB-1、§13–27结案与记录及 `progress.md` 顶部，按实际session/产物接续。当前撤回收尾已完成，下一实验仍须另批，不恢复C2。
- CROSS-C2已按用户研究范围撤回结案（未进行GPU验证，0 GPU attempt）；M3DGR跨序列迁移线正式收口，不恢复C2、不开C3、不对光照调参。当前无执行中GPU实验。
- 下一阶段Gaussian-LIC外部在线同口径对照仅待规划/审批，不能自行运行，严禁无批复启动；架构收口另批，不预判论文证据齐备。

## 1. 研究目标与输入

FAST-LIVO2 提供 RGB、世界系 `/cloud_registered` 和 `/aft_mapped_to_init`，2DGS 建静态地图。用户明确实验范围不包含动态光照变化；法向初始化与离线内部参照已硬封板，EXT-G1已取得外部参照；CROSS-C1已结案；CROSS-C2已按研究范围撤回结案，M3DGR跨序列迁移线收口。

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

- 历史关闭路线：阶段3稀疏交集/LRRU/体素、低精度3D硬删衰减关闭；SVC/B2/B11收口；不追加队列/调度扫参；`use_vectorized_dedup`旧近似及MaskedAdam不采纳。阶段7/8锁定。
- TB-N2三seed早期方向重复支持已验收，法向方向封板。
- **离线内部参照已硬封板**：OFF-Q2已结案，离线内部参照正式封板；严禁追加OFF-Q3、reset调参、损失函数或曝光扫参。M3DGR跨序列迁移线随CROSS-C2撤回正式收口（不恢复C2/不开C3/不对光照调参）。
- 备案：`/home/zcyf/Gaussian-LIC` 存在，后续在线外部同口径对照 Architect 可优先盘点，仅待规划与审批，当前不安装、不能自行运行。
- 用户关于位姿/normal软化的讨论定性为理论推断，并非已实测证实的主因，不得作为实测主因定论。
- 严禁后续继续新建 `gs_a9` 等轮次补丁式代码分支，功能模块化与正交接口统一由 Architect 进行 CPU 盘点设计。
- H6主循环14.1/14.4Hz未通过30FPS；训练约28事件/s不替代FPS。正式定位ATE仍未闭环，C1仅有异原点代理。论文排期等待用户提供送审/答辩日期。

## 5. 阶段总览

| 阶段 | 当前结论 |
|---|---|
| 0 数据/标定/接口 | 已验收；保持320×240标定及身份时钟 |
| 1 小静态基线 | 已通过：W-C/W-D约20.24/17.21dB |
| 2 增量滑窗 | 仅离线渐进填充、冻结云条件通过 |
| 3/4 动态候选与体素 | E-A1通过；稀疏交集/LRRU及阶段4关闭 |
| 5 GS地图保护 | loss-mask有条件通过；低精度3D硬删/软衰减失败 |
| 6 系统与性能 | H6未通过；B11性能支线收口 |
| Stage-SOTA / 离线参照 | A1–A8/TB-N1/TB-N2已结案；OFF-Q1/OFF-Q2已结案，离线参照硬封板 |
| EXT-G1 外部基线 | 已结案：接受为外部参照(含偏离)，读数+0.78dB成立；不纯表征因果，无新实验 |
| CROSS-C1 跨序列迁移 | 已结案：接受独审(严格限制引用)，读数27.64dB系低纹理平滑流，非细节重建 |
| CROSS-C2 跨序列验证 | 已撤回结案：按用户研究范围撤回（实验不包含动态光照），未进行GPU验证（0 GPU attempt）；非独审通过，跨序列线收口 |
| 7/8 前端与历史清理 | 锁定，另案审批 |

## 13–26. Stage-SOTA 与跨序列已结案汇总

PSNR单位dB，先全图、后框外；差值另标。A1–A5/A7见[历史合同](plan_history_through_a8_20261109.md)；原§21–26全文及细节见[压表前归档](plan_history_cross_c2_launch_20261110.md)。

| 轮次 | 核心变化 | fixed40全图 / 框外PSNR | 有效事件率或离线耗时 | 结论与报告/独审 |
|---|---|---|---|---|
| A6 Q_clean / TB-1 | 完整观测缓存，源滤off | 17.862165 / 19.068452 | 28.034768/s | 固定在线参照；[报告](../../../docs/stage_sota/gs_a6_report.md) |
| A8 CPU | 构造、身份与测量修复 | 非新GPU质量臂 | — | CPU验收；[报告](../../../docs/stage_sota/gs_a8_cpu_report.md)/[独审](../../../docs/stage_sota/gs_a8_cpu_review.md) |
| TB-N1 | 法向消融，采用率82.96% | 早期Δ+0.7322；终点Δ+0.084 | 见报告 | AUDIT-07追认偏离；[报告](../../../docs/stage_sota/tb_n1_report.md)/[独审](../../../docs/stage_sota/tb_n1_review.md) |
| TB-N2 | 三seed配对 | 早期全图Δ+0.805±0.140；终点Δ+0.063±0.236 | 见报告 | 法向线封板，终点未证等效；[报告](../../../docs/stage_sota/tb_n2_report.md)/[独审](../../../docs/stage_sota/tb_n2_review.md) |
| OFF-Q1 | 离线30k，cap400k | 19.4415 / 20.3855 | 离线799.81s | 已测配置参照；[报告](../../../docs/stage_sota/off_q1_report.md)/[独审](../../../docs/stage_sota/off_q1_review.md) |
| OFF-Q2 | cap400k→800k | 18.2108 / 18.9980 | 离线15.92min | 全图Δ−1.2307；内部参照封板；[报告](../../../docs/stage_sota/off_q2_report.md)/[独审](../../../docs/stage_sota/off_q2_review.md) |
| EXT-G1 | 官方3DGS，无cap，主点对齐 | 20.2259 / 21.0411 | 离线18.61min | 接受外部参照含偏离；[报告](../../../docs/stage_sota/ext_g1_report.md)/[独审](../../../docs/stage_sota/ext_g1_review.md) |
| CROSS-C1 | Occlusion01，TB-1+身份薄适配 | 27.643978 / 无合法mask | 31.803067/s | 接受受限引用，非细节重建；[报告](../../../docs/stage_sota/cross_c1_report.md)/[独审](../../../docs/stage_sota/cross_c1_review.md) |

EXT-G1的30k循环实际29999次更新；内存mask hash为偏离，20点临时测试为UNVERIFIED，未补跑；当前裁定见[勘误旁注](../../../output/stage_sota/ext_g1/report_errata.json)。容量、reset、loss不同，属外部实现参照，非纯表征因果或普适质量上限。

C1零test RGB泄露、账本闭合，2441 train+349 test；5054完成事件/158.915492s，N33288、采样1505MiB，Full SSIM .837094。原bag为低纹理蓝青流，物理遮挡未证，不充当场景细节或Dynamic01全图21dB目标证据。14.933cm仅异原点轨迹代理，正式ATE未闭环；事件率非FPS。

## 27. CROSS-C2：结案记录（按用户研究范围撤回，未进行GPU验证）

- **撤回背景与性质**：用户最新明确“实验场景不包含动态光照”。Planner判定选用Varying-illu01属于研究范围选择错误，依据范围撤回原§27后续执行。停机原因并非9图视觉门失败（实看第0/2/5/7帧清楚可见室内实验室场景，其余帧偏暗仍属同一序列），亦非GPU质量负结果。本轮撤回不等于独审通过，不作科学质量通过结论。原已批合同全文见[撤回前归档](plan_history_cross_c2_scope_withdrawal_20261110.md)。
- **实际完成范围与零GPU状态**：
  - Coder完成CPU原始bag核查（`Varying-illu01.bag` 154.092990s，RGB 4619帧、MID-360 LiDAR 1541、MID-360 IMU 30817、`/odom` 3082、VRPN 45242）。
  - 完成9图解码前冻结规则采样与contactsheet真实外观核查（保存9张640×480原图与3×3 contactsheet及尺寸/通道/std/梯度统计）。
  - 完成一次私有master下151.870419s FAST-LIVO2因果前端回放，生成派生bag（1,455,424,840 bytes），但未做源映射或切分。
  - **未开始** source map / 身份切分 / fixed40 冻结，未建 C2 科学源码副本。
  - **未启动** publisher / ready handshake / GS 训练 / optimizer（optimizer steps = 0）。
  - **未运行** 终点评测 / panels / 指标计算，scientific GPU attempt = 0。未产生渲染质量指标，也未计算ATE。
- **报告与产物链接**：
  - 停机报告：[`docs/stage_sota/cross_c2_report.md`](../../../docs/stage_sota/cross_c2_report.md)
  - 产物目录：`output/stage_sota/cross_c2/`（含 `contactsheet/`、`cpu/`、`replay/run/`、`scripts/` 等）
- **收口规则**：
  - M3DGR跨序列迁移线随本次撤回正式收口：不恢复C2，不开CROSS-C3，不对光照变化进行任何调参；这不是独审通过。
  - 下一Gaussian-LIC外部在线同口径对照仅待规划/审批，不能自行运行，严禁无批复启动。
