# 2DGS—FAST-LIVO2 当前实施计划

**当前状态**：§27 CROSS-C2待审批（Varying-illu01 冻结TB-1单配置验证，尚不执行）；§26 CROSS-C1已结案（独审接受，严格限制引用）；§25 EXT-G1已结案（报告勘误与原始记录恢复完成，见 [report_errata.json](../../../output/stage_sota/ext_g1/report_errata.json)）；OFF-Q2内部参照与法向初始化维持硬封板；Gaussian-LIC外部接入后置另批。

**历史入口**：[CROSS-C1结案归档](plan_history_cross_c1_close_20261110.md)；[EXT-G1结案归档](plan_history_ext_g1_close_20261110.md)；[修改前全文及原合同](plan_history_through_a8_20261109.md)；[EXT-G1启动与合同归档](plan_history_ext_g1_launch_20261110.md)；[OFF-Q2合同与过程归档](plan_history_off_q2_close_20261110.md)；[OFF-Q1归档](plan_history_off_q1_close_20261110.md)；[TB-N2归档](plan_history_tb_n2_close_20261109.md)；[TB-N1归档](plan_history_tb_n1_close_20261109.md)；[更早历史](plan_history_before_b6_slim.md)。正文只保留当前有效规则，历史结果以各轮最终报告/独审为准。

## 0. 角色与工作流

- **Planner**：只负责科学决策、任务分配与审核文书，不再直接写项目文档。
- **Doc Editor**（Gemini 3.8 Flash）：仅按 Planner 明确指令执行文档读写/压缩/归档；受管写入权限严格限定为 `plan.md`、`plan_history_*.md`、`progress.md`、`docs/paper_evidence.md` 准确路径，严禁将 `docs/` 泛化为任意共享写区。保持 `plan.md` 严格 <= 20000 字节，不改变科学内容。实验报告由 Coder、独审报告由 Reviewer、架构蓝图由 Architect 各自独立产出交付，Doc Editor 绝不代写抢写。
- **Coder**：仍负责实验实现并交付实验报告；顺位沿用：OpenCode DeepSeek v4.1 Flash Free → GLM 5.3 Flash Free → Go DeepSeek v4.1 Flash → 用户付费 DeepSeek。
- **Reviewer**（Antigravity Gemini）：独立审查报告，提示词明确目的/对象/核项/输出/权限；只裁定现有实验，不设计下一轮、不补设验收门、不重审已通过旧阶段；与猜想使用独立新会话；历史有效证据与角色记录严格保留，不将旧审查改名。
- **Architect**（Codex GPT6.1Terra）：负责分叉盘点、功能模块化与新功能前置最小正交接口，严禁后续继续新建 `gs_a9` 等轮次补丁式代码。架构工作在 CPU 轨道进行，不阻塞已批准的 GPU 实验，严禁修改运行中冻结源码；落地必须经过严格的 CPU 输入输出等价测试且另行获得授权。
- **ARCH-1 任务**：[架构蓝图](../../../docs/arch/arch_1_blueprint.md)与[AUDIT10接口蓝图](../../../docs/arch/next_evidence_interfaces.md)已完成；不阻塞GPU实验，未批准大重构；指出A8 identity helper已接入TB-N2但filter wiring留待迁移核对。Doc Editor不代写。
- **失败合同与启动规则**：零优化步启动失败单列 `launch_failure`，累计最多3次不占attempt；第三次启动失败后立即停止；已有优化步或无法确认零优化的失败占attempt且不重跑；修复启动原因后须经CPU复验重冻结再启动。模型断连接续原运行，不重复启动。EXT-G1获明确单次OOM fallback例外授权。
- 一轮审批覆盖明确列出的 CPU 准备和条件门控 GPU 实验；运行前冻结，同轮各臂同版；运行中不改源码。普通追溯不新增 hash。生产默认、前端状态估计和历史地图操作须另获授权。
- 三路头脑风暴：保留主智能体、Claude Code Sonnet 与 Antigravity Gemini 并行独立推理，两代理不互读猜想，各交问题/证据/区分预测/最小验证/失败边界；Planner 审核取舍并由 Doc Editor 录入；后续研究目标必须严格遵守阶段封板约束。

## 1. 研究目标与输入

FAST-LIVO2 提供 RGB、世界系 `/cloud_registered` 和 `/aft_mapped_to_init`，2DGS 建静态地图。法向初始化与离线内部参照已硬封板，EXT-G1已取得外部参照；CROSS-C1已结案；当前方案为 §27 CROSS-C2 Varying-illu01 冻结TB-1单配置验证（待审批，尚不执行）。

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
- **离线内部参照已硬封板**：OFF-Q2已结案，离线内部参照正式封板；严禁追加OFF-Q3、reset调参、损失函数或曝光扫参。下一计划面向外部基线或跨序列验证，不自动执行，需另行审批。
- 备案：`/home/zcyf/Gaussian-LIC` 存在，后续在线外部对比 Architect 可优先盘点，当前不安装、不运行。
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
| Stage-SOTA / 离线参照 | A1–A8/TB-N1/TB-N2已结案；OFF-Q1/OFF-Q2已结案，离线参照硬封板 |
| EXT-G1 外部基线 | 已结案：接受为外部参照(含偏离)，读数+0.78dB成立；不纯表征因果，无新实验 |
| CROSS-C1 跨序列迁移 | 已结案：接受独审(严格限制引用)，读数27.64dB系低纹理平滑流，非细节重建 |
| CROSS-C2 跨序列验证 | 待审批：Varying-illu01 冻结TB-1单配置验证，先核输入后条件一臂，尚不执行 |
| 7/8 前端与历史清理 | 锁定，另案审批 |

## 13–20. Stage-SOTA 演进汇总

PSNR单位dB；A1–A5/A7早期探索详见[历史归档](plan_history_through_a8_20261109.md)。
- **A6 Q_clean（TB-1）**：完整观测P1路径，fixed40 19.0685/17.8622dB，有效事件率28.03/s，匹配约98.8%。[报告](../../../docs/stage_sota/gs_a6_report.md)。
- **A8 CPU验收**：构造/身份/评测修复通过；更新4313/4447；双≤0.70分流门未触发；[报告](../../../docs/stage_sota/gs_a8_cpu_report.md)/[独审](../../../docs/stage_sota/gs_a8_cpu_review.md)。

## 21. TB-N1：法向初始化消融（已结案）
- [原合同与过程](plan_history_tb_n1_close_20261109.md)无损归档；[报告](../../../docs/stage_sota/tb_n1_report.md)与[Gemini独审](../../../docs/stage_sota/tb_n1_review.md)完成；在线N臂采用率82.96%，早期均值+0.7322dB，终点+0.084dB。AUDIT-07追认偏离。

## 22. TB-N2：三seed配对重复（已结案）
- [原合同及过程记录](plan_history_tb_n2_close_20261109.md)无损归档；[报告](../../../docs/stage_sota/tb_n2_report.md)与[独审](../../../docs/stage_sota/tb_n2_review.md)完成；早期全图N−I为+0.805±0.140dB，终点+0.063±0.236dB。法向方向正式硬封板。

## 23. OFF-Q1：离线质量参照（已结案）
- [原合同与过程记录](plan_history_off_q1_close_20261110.md)无损归档；[报告](../../../docs/stage_sota/off_q1_report.md)与[Gemini独审](../../../docs/stage_sota/off_q1_review.md)完成；30k/799.81s，fixed40全图19.4415dB、框外20.3855dB，较TB-1分别+1.5793/+1.3171dB，strict+0.0540；21dB未达；35胜5负。9次reset=.10即时无倒挂；cap400k命中109次；7个nearest ATS相机回退已列明。

## 24. OFF-Q2：单次容量对照（已结案，硬封板）
- [原合同与过程记录](plan_history_off_q2_close_20261110.md)无损归档；[报告](../../../docs/stage_sota/off_q2_report.md)与[Gemini独审](../../../docs/stage_sota/off_q2_review.md)通过负结果，单臂30k/15.92min，零失败。
- fixed40全图18.2108 vs Q1 19.4415 Δ-1.2307dB；框外bg 18.9980 vs 20.3855 Δ-1.3875dB，strict SSIM Δ-0.03452。
- 逐图11胜29负，扩cap假说未获支持，增大容量未改善高频细节软化。
- 离线内部参照探索正式硬封板：无论正负决不开展OFF-Q3、reset调参、损失函数或曝光扫参；原reset候选失效，转向外部基线。

## 25. EXT-G1：官方3DGS同数据外部参照（已结案，独审接受含偏离）
- [原合同与执行记录](plan_history_ext_g1_close_20261110.md)已无损归档；[实验报告](../../../docs/stage_sota/ext_g1_report.md)（报告勘误及原始记录恢复完成，当前裁定见 [report_errata.json](../../../output/stage_sota/ext_g1/report_errata.json)），[Gemini独审](../../../docs/stage_sota/ext_g1_review.md)最终裁定为 `ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS`。
- 科学裁定：无cap官方配置一次成功无OOM，camera aligned主点探针残差0.000394px；fixed40全图20.2259dB（较OFF-Q1 Δ+0.7844dB）、背景21.0411dB（Δ+0.6555dB）、strict SSIM 0.69389（Δ+0.02268），31/40胜；净训18.61min，GPU peak 3818MiB。
- 偏离核验：官方30k实际29,999次更新偏离合同30k不补跑且影响未测；评测内存mask hash为偏离；20点临时测试未持久化记UNVERIFIED不臆测GPU；eval bug仅修评测未重训。
- 证据边界：官方reader/投影薄适配与点数(1.07M vs 400k)/reset/loss多重混杂，非纯几何表征因果，不作一般SOTA排名；OFF-Q2与法向硬封板维持。

## 26. CROSS-C1：Occlusion01 TB-1 单配置跨序列迁移（已结案）
- [原合同与过程记录](plan_history_cross_c1_close_20261110.md)已完整无损归档；[实验报告](../../../docs/stage_sota/cross_c1_report.md)与[Gemini独立审查](../../../docs/stage_sota/cross_c1_review.md)（裁定 `ACCEPT_WITH_CITATIONAL_CONSTRAINTS`，会话 `92d7f4c7-7b22-4938-af21-395a0681e5cf`）已交付。
- 执行概况：140s源流切分2441 train+349 test，1次零优化启动失败修复后唯一正式attempt成功；5054 completed / 158.915492s = 31.803067事件/s（非渲染FPS），基元数N=33,288，显存采样峰值1505MiB。
- 评测读数：事前冻结fixed40全图PSNR为27.643978 dB，Full SSIM为0.837094；无检测框（原生无mask全图loss）。
- 证据边界：零test RGB泄露与各环节守恒闭合；原bag核实低纹理蓝青平滑流，高分反映低复杂度外观预测误差，不是场景细节重建证据，不替代Dynamic01全图21dB目标；物理镜头遮挡未证。
- 轨迹核实：SE(3)轨迹对比RMSE为14.933cm，系里程计与VRPN异原点外参未核实下的对齐误差代理，非正式定位ATE；下一轮方案已转向 §27 CROSS-C2 待审批。

## 27. CROSS-C2：Varying-illu01 冻结TB-1单配置验证（待审批，尚不执行）

- **方向与取舍**：主Planner依据C1的真实低纹理输入，选择先核实Varying-illu01场景内容，再复用TB-1条件执行一臂；与[Sonnet](../../../docs/stage_sota/cross_c1_hypotheses_sonnet.md)、[Gemini](../../../docs/stage_sota/cross_c1_hypotheses_gemini.md)首选一致，接口沿[Architect蓝图](../../../docs/arch/next_evidence_interfaces.md)，Gaussian-LIC后置。候选数值门、test均值oracle前置和杆臂定因不采纳，不重审C1。
- **可检验假设与方案简述**：
  - **问题与方法**：补C1无法提供的可辨场景外观证据；复用已审cross_sequence无hash输入/身份/评测链与TB-1配置，不调算法；交付完整RGB留出质量、均匀实际图与资源服务。
  - **可检验假设**：输入含可辨场景时，固定TB1能否在相同在线预算下产生可评的外观重建；运行失败/渲染仍无可辨内容/低质量均实报为系统边界，不设PSNR预测区间。质量读数与C1/Dynamic01不作跨序列提升对比；Dynamic01全图21dB目标未被本轮替代。
- **C2-0 输入CPU与一次因果派生（短任务5字段）**：
  - **目标**：完成Varying-illu01登记、9图contactsheet真实外观核查、同版FAST-LIVO2因果回放派生、无hash身份划分与fixed40事前冻结。
  - **输入**：`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Varying-illu01.bag`（本地存在，实际时长/topic/内容待核，不能写154s已测）。
  - **唯一改动**：序列配置/路径/真实K与源身份，不碰估计器；修改cross_sequence序列参数化/配置薄层，保持既有C1 CLI/数据语义兼容，不新建gs_a*补丁、不大重构，落于Architect现有功能域蓝图。
  - **输出**：`output/stage_sota/cross_c2/inputs/`及`contactsheet/`（从原始相机首时刻起前140s（不足则全段）取9个等间隔时刻对应的最近唯一源RGB，取样规则先于看图冻结；报告9图尺寸/通道/空间std/梯度统计）、`manifest.json`、`split.json`、真实标定K、`frozen_eval_manifest.json`（40唯一身份）、`segment_info.json`、CPU夹具测试记录、代码diff与冻结运行命令。
  - **停止条件**：①9图全为近纯色平滑流且无可辨场景即停CPU交图，不跑第二个同类GPU；含可辨内容则全段继续，不按质量删阶段/挑图；②物理/接口缺口（标定/位姿/云/不足40留出）停CPU报条件；③回放wall>30min超时停。
  - **派生细则**：派生首合法源时刻取最多140s；不足140用实际连续T_valid，共享source原点及完成水位T_valid-.5，ready160/hard170/.5不延长；有效RGB按`index%8==0`切test余train，test按linspace选40唯一身份事前冻结；320x240的K按实际resize/crop变换；前端全传感器可用，GS训练/缓存/回放/loss排testRGB，同段合法LiDAR几何允许，不未来回填；复用C1真实入口排除/ATS相机/评分无hash CPU检查。
- **C2-1 唯一在线GPU运行（短任务5字段）**：
  - **目标**：不重调TB-1算法与系统配置，执行Varying-illu01单臂在线建图与终点评测，测定真实在线质量与服务指标。
  - **输入**：C2-0通过与已审C1科学副本（`output/stage_sota/cross_c1/source/repo`，A6仅身份适配差分），新copy至`output/stage_sota/cross_c2/source/repo`；运行前冻结，运行中不改。
  - **唯一改动**：仅换用C2-0输入路径与配置，TB-1算法零改动（严格继承seed1、准入1.4285714286s、window32/history32 p.3、LatestK4/S1、interval280、reset4800值.10、SH3/filteroff，其余沿TB1命令；首实际云bootstrap，无未来全段初值；无检测缓存原生无框全图，不新检测GPU）。
  - **输出**：guard检查记录、唯一attempt产物、事件账本、采样资源、终点checkpoint、40张原floatGT/render、逐图指标、8张均匀GT-render-diff panels。
  - **停止条件**：①source实际T_valid<=140、ready160/hard170/.5超时硬停；②零优化启动失败累计最多3按§0，优化后失败不重跑；③无OOM重跑例外，不加臂/seed/调参/其他序列/新GPU探针；终点评测GPU<=10min。
- **C2-2 报告、验收与显式边界（短任务5字段）**：
  - **目标**：交付本轮外观与服务证据并交Gemini独审。
  - **输入**：C2-0输入及C2-1实际产物（若CPU停则其停机证据）。
  - **唯一改动**：只汇总本轮与均匀panels，不调算法/重算未知ATE/增实验。
  - **输出**：[`docs/stage_sota/cross_c2_report.md`](../../../docs/stage_sota/cross_c2_report.md)与`output/stage_sota/cross_c2/`完整产物；全图PSNR/fullSSIM、8张均匀GT-render-diff panels、每图GT内容统计、admitted/completed/span/events/s/N/采样VRAM/lag/unmasked等实报指标。
  - **停止条件**：证据缺口、泄露/守恒/非有限/缺帧或预算问题如实报告并交Reviewer，不用补跑掩盖；CPU停时不得虚列GPU指标。
  - **验收条件与边界**：CPU输入与切分通过、预算与attempt合规、零testRGB、云/发布守恒、40完整可评且finite。用8张uniform panels判断是否重现可辨外观结构，严禁用RGB图证明几何精度；低分/平滑失真照实报告、不救参；不增赢分门、30FPS宣称、dB百分比或GT均值oracle前置；不拟合杆臂/时延或重复未知原点ATE代理；本轮不开GaussianLIC、不回旧封板线；光照变化、运动/遮挡、低纹理、前端失配、无mask均为显式边界。
