# 2DGS—FAST-LIVO2 当前实施计划

**当前状态**：§26 CROSS-C1 Coder已交付，Gemini独审中（call99新会话，核查GT通道来源，不预判高保真）。§25 EXT-G1已结案（报告勘误与原始记录恢复完成，见 [report_errata.json](../../../output/stage_sota/ext_g1/report_errata.json)）；OFF-Q2内部参照与法向初始化维持硬封板；Gaussian-LIC外部接入后置另批。

**历史入口**：[EXT-G1结案归档](plan_history_ext_g1_close_20261110.md)；[修改前全文及原合同](plan_history_through_a8_20261109.md)；[EXT-G1启动与合同归档](plan_history_ext_g1_launch_20261110.md)；[OFF-Q2合同与过程归档](plan_history_off_q2_close_20261110.md)；[OFF-Q1归档](plan_history_off_q1_close_20261110.md)；[TB-N2归档](plan_history_tb_n2_close_20261109.md)；[TB-N1归档](plan_history_tb_n1_close_20261109.md)；[更早历史](plan_history_before_b6_slim.md)。正文只保留当前有效规则，历史结果以各轮最终报告/独审为准。

## 0. 角色与工作流

- **Planner**：只负责科学决策、任务分配与审核文书，不再直接写项目文档。
- **Doc Editor**（Gemini 3.8 Flash）：仅按 Planner 明确指令执行文档读写/压缩/归档；受管写入权限严格限定为 `plan.md`、`plan_history_*.md`、`progress.md`、`docs/paper_evidence.md` 准确路径，严禁将 `docs/` 泛化为任意共享写区。保持 `plan.md` 严格 <= 20000 字节，不改变科学内容。实验报告由 Coder、独审报告由 Reviewer、架构蓝图由 Architect 各自独立产出交付，Doc Editor 绝不代写抢写。
- **Coder**：仍负责实验实现并交付实验报告；顺位沿用：OpenCode DeepSeek v4.1 Flash Free → GLM 5.3 Flash Free → Go DeepSeek v4.1 Flash → 用户付费 DeepSeek。
- **Reviewer**（Antigravity Gemini）：独立审查报告，提示词明确目的/对象/核项/输出/权限；只裁定现有实验，不设计下一轮、不补设验收门、不重审已通过旧阶段；与猜想使用独立新会话；历史有效证据与角色记录严格保留，不将旧审查改名。
- **Architect**（Codex GPT6.1Terra）：负责分叉盘点、功能模块化与新功能前置最小正交接口，严禁后续继续新建 `gs_a9` 等轮次补丁式代码。架构工作在 CPU 轨道进行，不阻塞已批准的 GPU 实验，严禁修改运行中冻结源码；落地必须经过严格的 CPU 输入输出等价测试且另行获得授权。
- **ARCH-1 任务**：[架构蓝图](../../../docs/arch/arch_1_blueprint.md)已完成（46行只读盘点，实际cwd=`/home/zcyf/Project/2d-gaussian-splatting`，`/root/arch_1`为任务名）。Architect已完成AUDIT10接口蓝图（29行），不阻塞EXT-G1，未批准大重构；指出A8 identity helper已接入TB-N2但filter wiring留待未来迁移核对。蓝图由Architect编写，Doc Editor不代写抢写。
- **失败合同与启动规则**：零优化步启动失败单列 `launch_failure`，累计最多3次不占attempt；第三次启动失败后立即停止；已有优化步或无法确认零优化的失败占attempt且不重跑；修复启动原因后须经CPU复验重冻结再启动。模型断连接续原运行，不重复启动。EXT-G1获明确单次OOM fallback例外授权。
- 一轮审批覆盖明确列出的 CPU 准备和条件门控 GPU 实验；运行前冻结，同轮各臂同版；运行中不改源码。普通追溯不新增 hash。生产默认、前端状态估计和历史地图操作须另获授权。
- 三路头脑风暴：保留主智能体、Claude Code Sonnet 与 Antigravity Gemini 并行独立推理，两代理不互读猜想，各交问题/证据/区分预测/最小验证/失败边界；Planner 审核取舍并由 Doc Editor 录入；后续研究目标必须严格遵守阶段封板约束。

## 1. 研究目标与输入

FAST-LIVO2 提供 RGB、世界系 `/cloud_registered` 和 `/aft_mapped_to_init`，2DGS 建静态地图。法向初始化与离线内部参照已封板，EXT-G1已取得外部参照，CROSS-C1 Occlusion01跨序列迁移 Coder已交付，Gemini独审中。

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
- **离线内部参照已硬封板**：OFF-Q2已结案，离线内部参照正式封板；严禁追加OFF-Q3、reset调参、损失函数或曝光扫参。下一计划直接面向外部基线（GS-LIVM / 3DGS）或 Occlusion01 / Varying-illu01，不自动执行，需另行提案与审批。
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
| CROSS-C1 跨序列迁移 | Coder已交付，Gemini独审中（call99，5054 completed，核查GT通道） |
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
- 离线内部参照探索正式硬封板：无论正负决不开展OFF-Q3、reset调参、损失函数或曝光扫参。
- 历史未执行建议（原reset候选）已归档失效，不保留活动路线；下一阶段转向外部基线。

## 25. EXT-G1：官方3DGS同数据外部参照（已结案，独审接受含偏离）
- [原合同与执行记录](plan_history_ext_g1_close_20261110.md)已无损归档；[实验报告](../../../docs/stage_sota/ext_g1_report.md)（报告勘误及原始记录恢复完成，当前裁定见 [report_errata.json](../../../output/stage_sota/ext_g1/report_errata.json)），[Gemini独审](../../../docs/stage_sota/ext_g1_review.md)最终裁定为 `ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS`。
- 科学裁定：无cap官方配置一次成功无OOM，camera aligned主点探针残差0.000394px；fixed40全图20.2259dB（较OFF-Q1 Δ+0.7844dB）、背景21.0411dB（Δ+0.6555dB）、strict SSIM 0.69389（Δ+0.02268），31/40胜；净训18.61min，GPU peak 3818MiB。
- 偏离核验：官方30k实际29,999次更新偏离合同30k不补跑且影响未测；评测内存mask hash为偏离；20点临时测试未持久化记UNVERIFIED不臆测GPU；eval bug仅修评测未重训。
- 证据边界：官方reader/投影薄适配与点数(1.07M vs 400k)/reset/loss多重混杂，非纯几何表征因果，不作一般SOTA排名；OFF-Q2与法向硬封板维持。

## 26. CROSS-C1：Occlusion01 TB-1 单配置跨序列迁移（Coder已交付，Gemini独审中）

- **方案来源与三路裁决取舍**：
  - 综合 [Sonnet](../../../docs/stage_sota/ext_g1_hypotheses_sonnet.md)、[Gemini](../../../docs/stage_sota/ext_g1_hypotheses_gemini.md) 与 Architect [接口蓝图](../../../docs/arch/next_evidence_interfaces.md)，三路一致优先 Occlusion01 单配置迁移，Gaussian-LIC（可接 `PoseStamped` 但适配成本高）后置另批。
  - 拒绝 Sonnet 尾段 20% 未来预测与吞吐/平庸基线硬门，保留同一源窗口 RGB 留出与 LiDAR 全流；驳回 Gemini 将 reset/法向/体积未隔离多变量当已证主因，法向与离线参照维持硬封板；审定点数以 1,070,521 为准。
- **可检验假设（Hypothesis）**：在不重调 TB-1 算法配置的前提下，可以在 Occlusion01 单序列上完成有效建图与 RGB 留出评测；若出现实际失败或低质量读数，则按本协议客观记录边界，不声称动态改善或算法优越性。
- **C1 目标与审批范围**：检验第二序列输入/建图/留出评测协议可迁移性，交付真实质量与服务读数。一次性审批涵盖 CPU 输入派生 + 1 次在线 GPU 运行 + 必要终点评测，不单开 CPU 审查轮。
- **C1-0 CPU/前端准备（因果回放与输入权限）**：
  - 原始 bag 路径：`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Occlusion01.bag`，严格检查实际 topic、时长、分辨率、rig 标定与源时钟；
  - 复用已可用同版配置 FAST-LIVO2 前端因果回放一次，生成 `rgb_img`、`aft_mapped_to_init`、`cloud_registered` 及源时间映射，不改前端估计器，不装外部未知系统；回放限时 30 min；
  - **输入权限**：前端可用全流（含 holdout RGB）定位；GS 后端训练/缓存/回放/loss 严禁消费 test RGB；地图可消费同段全部合法配准点云（几何通道非 RGB 泄漏）；不用未来帧回填 GS 决定；真实缺口（标定不符/无有效位姿）停在 CPU 门，不凭猜想硬跑。
- **C1-1 数据身份、K 标定与 holdout 切分（消除时长死门，冻结清单）**：
  - 时长消除无意义死门：取派生后首个合法源时刻起最多 140 s；若有效连续源流不足 140 s（如前端冷启动损失数秒），则使用实际完整可用段并冻结其时长与停止水位，明确报告数据差异；无有效位姿、不足 40 留出或无配准云等真实缺口仍停机；
  - 图像统一 $320\times 240$；相机内参 $K$ 按实际原始宽高分别缩放 $f_x/c_x$ 与 $f_y/c_y$（保留已知裁剪坐标，如有；仅在实际等比 resize 时等比，避免未查尺寸先许诺等比）；身份元组 `(topic, source_ns, frame_index)`，无新 hash；源时间顺序每 8 个有效 RGB 身份中 `index % 8 == 0` 为 test，余为 train；
  - `fixed40` 从 test 集按等间隔索引（`linspace`）选取 40 个唯一身份，规则事前冻结，严禁事后挑图；不足 40 身份则停；列明剔除原因；
  - 冻结清单，严禁复用 Dynamic01 mask/Person16；主报全图 full PSNR/SSIM，仅有合法验证 mask 才另报背景，不额外调 GPU 检测；
  - 独立评分桥约束：代码归属 `cross_sequence/` 薄适配层，不得直接调用会隐式计算 mask SHA 的 `metric_record`，复用无 hash 的 PSNR/SSIM 数值路径；CPU 夹具检验时间/位姿/K/正交/排除/逐图及汇总口径等价，不改变评分公式；不修旧冻结实验代码，不重评 EXT-G1，不改核心。
- **C1-2 GPU 运行条件（严格继承 TB-1，单 attempt）**：
  - 完全沿用 A6 Q_clean TB-1 副本配置：准入 1.4285714286s（0.7 Hz）、window32、K32 p=0.3、Latest-K4、S1、interval 280、reset 4800、SH3、ROI；仅允许新源/标定/身份/接线正交修改并列 diff；无检测缓存时 ROI 实际无 mask（记录为数据差异，不偷加框）；
  - 单一 attempt：seed1、source 指该实际冻结片段（最多 140 s，不补未来数据）、ready160s、hard170s、margin 0.5s 预算不延长；首个点云按 TB-1 原生 bootstrap，不用未来点云；
  - 启动失败按 §0，已有优化失败不重跑；不与 Varying-illu01 串跑，不调参/seed/加臂；终点评测预算 10 min，无新 GPU 探针（CPU 验证新 K）。
- **C1-3 验收交付与证据边界**：
  - 验收：CPU 门通过、单 attempt 结束、fixed40 完整可评、GS 零 test RGB 泄露、守恒与完成事件闭合、无非有限数值；
  - 实报指标：全图 PSNR/SSIM、逐图、代表图 GT/render/diff、完成步数、跨度、显存、高斯数、lag、准入及无 mask 比例；无继承 19/21 dB 门槛或新吞吐带；
  - 交付报告 [`docs/stage_sota/cross_c1_report.md`](../../../docs/stage_sota/cross_c1_report.md) 及 `output/stage_sota/cross_c1/`，Gemini 独审后交三路讨论；不宣称 ATE 提升或战胜外部系统。
