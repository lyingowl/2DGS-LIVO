# 2DGS—FAST-LIVO2 当前实施计划

**当前状态**：OFF-Q2已结案并完成报告勘误，离线内部参照探索正式硬封板，无OFF-Q3。AUDIT-10已批准派发§25 EXT-G1单臂官方3DGS同数据外部基线（两级相机适配、隔离环境、无cap优先与OOM触发cap400k fallback授权；最多2次无优化探针与2次attempt）。尚未批准任何大重构或生产部署。

**历史入口**：[修改前全文及原合同](plan_history_through_a8_20261109.md)；[OFF-Q2合同与过程归档](plan_history_off_q2_close_20261110.md)；[OFF-Q1归档](plan_history_off_q1_close_20261110.md)；[TB-N2归档](plan_history_tb_n2_close_20261109.md)；[TB-N1归档](plan_history_tb_n1_close_20261109.md)；[更早历史](plan_history_before_b6_slim.md)。正文只保留当前有效规则，历史结果以各轮最终报告/独审为准。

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
| EXT-G1 外部基线 | 已批准派发：官方3DGS同数据适配，两级相机/环境隔离/cap400k fallback授权 |
| 7/8 前端与历史清理 | 锁定，另案审批 |

## 13–20. Stage-SOTA 演进汇总

PSNR单位dB；A1–A5早期探索详见[历史归档](plan_history_through_a8_20261109.md)，此处保留核心演进与基线锚点。

| 轮次 / 臂 | 核心改动 | fixed40框外 / 全图PSNR | 有效事件率(/s) | 结论与报告 |
|---|---|---|---|---|
| A1–A3 | 解锁/双尺度/动量清零/源滤 | 最高全图 17.669dB / 框外 18.485dB | 早期探索 | 主门未过；[A1](../../../docs/stage_sota/gs_a1_report.md)/[A2](../../../docs/stage_sota/gs_a2_report.md)/[A3](../../../docs/stage_sota/gs_a3_report.md) |
| A4–A5 | 入队快照 / Latest-K4 | 最高全图 17.845dB / 框外 19.059dB | ~27/s | 匹配漏运动；[A4](../../../docs/stage_sota/gs_a4_report.md)/[A5](../../../docs/stage_sota/gs_a5_report.md) |
| A6 Q_clean/F_clean | 完整观测、P1/P2双路径 | 19.068452/17.862165；18.772763/17.632835 | 28.034768/28.374641 | 匹配约98.8%；F净负，Q为TB-1。[报告](../../../docs/stage_sota/gs_a6_report.md) |
| A7 Arm1/Arm2/Arm3 | P1_clean；2Hz/K64/SH1包 | 19.0912/17.8653；18.2971/17.2021；18.4841/17.2984 | 27.7318/27.1730/25.5800 | 静态包失败；P1_clean仅候选，启动预算DEVIATION。[报告](../../../docs/stage_sota/gs_a7_report.md) |
| A8 CPU | 真实入口/接纳统计修复，更新预算复算 | 无新GPU读数 | 复用A6/A7 | 修复验收通过；早期更新下降，原分流门未触发。[报告](../../../docs/stage_sota/gs_a8_cpu_report.md) |

### A8 最终结论
- [x] A8-0/0b/0c/0d：构造/身份/评测修复验收通过；更新4313/4447；双≤0.70分流门未触发；[独审](../../../docs/stage_sota/gs_a8_cpu_review.md)与[网页猜想](../../../docs/stage_sota/gs_a8_hypotheses_web.md)完成，详见[报告](../../../docs/stage_sota/gs_a8_cpu_report.md)。

## 21. TB-N1：法向初始化消融（已结案）
- 在线N臂法向采用率82.96%（CPU预扫89.31%）；[原合同与过程](plan_history_tb_n1_close_20261109.md)无损归档；[报告](../../../docs/stage_sota/tb_n1_report.md)与[Gemini独审](../../../docs/stage_sota/tb_n1_review.md)完成。
- fixed40全图N−I：500/1000/2000/终点为+1.234/+0.858/+0.105/+0.084dB（早期均值+0.7322dB）；T_early早期+0.5325dB、终点+0.142dB。
- AUDIT-07追认4次启动失败与回退逻辑，保留偏离事实，不重跑seed1、不改生产默认。

## 外部审核回应与后续责任
- 历史审核原则（D1–D4 / AUDIT-01/02）：保持论文证据优先、TB-1固定、单轮条件审批及更新预算检查；详见[TB-N1归档](plan_history_tb_n1_close_20261109.md)。开题ATE与双地图表述待决；已知差距见§4。

## 22. TB-N2：三seed配对重复（已结案）
- 四臂成功零启动失败；[原合同及过程记录](plan_history_tb_n2_close_20261109.md)无损归档；[报告](../../../docs/stage_sota/tb_n2_report.md)与[独审](../../../docs/stage_sota/tb_n2_review.md)完成。
- fixed40早期全图N−I为+0.805±0.140dB（3/3为正）；终点+0.063±0.236dB（seed3为-0.1819dB）。法向方向正式封板，不派TB-N3。

## 23. OFF-Q1：离线质量参照（已结案）
- [原合同与过程记录](plan_history_off_q1_close_20261110.md)无损归档；[报告](../../../docs/stage_sota/off_q1_report.md)、[Gemini独审](../../../docs/stage_sota/off_q1_review.md)与勘误完成，单臂30k/799.81s，0失败。
- fixed40全图19.4415dB、框外20.3855dB，较TB-1分别+1.5793/+1.3171dB，strict+0.0540；21dB未达。
- Person16/未见人物24图全图+1.448/+1.667dB；35胜5负。9次reset=.10即时无倒挂；cap400k命中109次；7个nearest ATS相机回退已列明。

## 24. OFF-Q2：单次容量对照（已结案，硬封板）
- [原合同与过程记录](plan_history_off_q2_close_20261110.md)无损归档；[报告](../../../docs/stage_sota/off_q2_report.md)与[Gemini独审](../../../docs/stage_sota/off_q2_review.md)通过负结果，单臂30k/15.92min，零失败。
- fixed40全图18.2108 vs Q1 19.4415 Δ-1.2307dB；框外bg 18.9980 vs 20.3855 Δ-1.3875dB，strict SSIM Δ-0.03452。
- 逐图11胜29负，扩cap假说未获支持，增大容量未改善高频细节软化。
- 离线内部参照探索正式硬封板：无论正负决不开展OFF-Q3、reset调参、损失函数或曝光扫参。
- 历史未执行建议（原reset候选）已归档失效，不保留活动路线；下一阶段转向外部基线。

## 25. EXT-G1：官方3DGS同数据外部基线（AUDIT-10已批准派发执行）

### 三路头脑风暴与路线取舍
- 主智能体与 [Sonnet](../../../docs/stage_sota/off_q2_hypotheses_sonnet.md)、[Gemini](../../../docs/stage_sota/off_q2_hypotheses_gemini.md) 猜想一致推荐官方 3DGS 同数据适配作为首选外部基线参照。
- 不选 [GS-LIVM](https://github.com/xieyuser/GS-LIVM) 优先：自带 LIVO 且固定 ATS 位姿注入未核实（不判定接口绝对不存在或对比必不公），成本更高；跨序列保留后续。
- 猜想约束：Sonnet 提议冒烟不得比较 2DGS 与 3DGS 初始 RGB 相等（几何表示不同）；$|\Delta| < 0.5\text{ dB}$ 不能证明等价/天花板；预算门非显著性。
- 官方源与硬件：[官方 3DGS](https://github.com/graphdeco-inria/gaussian-splatting) 论文建议 24GB 但支持低显存，本场景 6GB 可行性未知。

### G1-0 目的与输入定义
- **目标**：首次获取外部官方实现同数据、同位姿下的质量与资源基准读数，目标是外部实现参照，不重开内部调参。
- **输入**：复用 OFF-Q1 固定输入：2429 训练帧、200k LiDAR 点云（xyz/颜色）、fixed40/fit40，严格排除全部 test 身份；不重新做 SfM。
- **几何与初始化**：不沿用 2DGS N1 旋转或四元数；完全采用官方 3DGS 自身初始化逻辑。

### G1-1 接口实现与主点两级策略（单 Coder 按 Architect 蓝图）
- **功能域与隔离**：单 Coder 按 [Architect 蓝图](../../../docs/arch/external_baseline_interface.md) 在 `external_baselines/` 域实现导出器 `export_3dgs.py`、独立渲染 `render_3dgs.py` 与薄层评分 `score_renders.py`；严禁修改根在线核心与历史冻结源码。
- **主点两级策略**：导出与 CPU 评分相机完整标定 $K$ 不动 $(c_x=164.39886474609, c_y=122.76660919189)$。Python 3DGS 投影先注入 $c_x, c_y$。合成单高斯探针测量实际像素位置（不预填偏差，不称 ndc2Pix 必不支持）：
  1. 若误差 $\le 0.5\text{ px}$，直接按对齐版推进；
  2. 否则优先在实验副本做最小 CUDA 主点传入适配，并允许 1 次 $\le 60\text{s}$ 无优化复测；
  3. 若不选择或无法适配，则保留官方原始 CUDA 投影并记录实测偏差继续 30k 训练，不因上游相机限制停止训练，显式标记为 `camera_protocol_limited`（报告说明不能严格同相机比较，严禁使用 GT 校偏）。
- **CPU 验证容差门（严格执行，区分 renderer 偏差）**：
  1. 身份与位姿 roundtrip 恢复且训练帧严格不包含 test；严禁 `every-8` 等隐式重划分；
  2. 完整 $K$ 导出投影中心与边缘像素重投影误差 $< 1\times 10^{-4}\text{ px}$（不得以相机降级掩盖导出错误，图像/位姿/点云/身份错误仍需修复）；
  3. 200k 点云 xyz 与归一化颜色浮点容差 $< 1\times 10^{-6}$；
  4. 假 RGB 输入在薄层评分与原 Q1 评分函数逐图容差 $< 1\times 10^{-6}$。

### G1-2 隔离环境构建与官方配置锁定
- **隔离环境构建**：允许在项目内使用 `python -m venv --system-site-packages` 复用 `gs_env` 已有的 torch/CUDA，或使用 `--target` 独立 PYTHONPATH；仅在隔离区安装/编译官方 `diff-gaussian-rasterization` 及必要依赖，严禁 pip 写入 `gs_env` 或覆盖 `simple_knn` 等原包；严禁 sudo 或修改系统环境。
- **源码与配置锁定**：从官方仓库克隆，锁定可复现 commit 与 submodule 版本 ID（不计算新 hash）；核验 LICENSE 学术条款；依赖或许可不满足则停报。严格采用官方 3DGS 原始默认优化配置（锁定源码逐项列数值并冻结解析参数表，LR、SH日程、densify、reset、cull 默认）；关闭曝光补偿、深度正则化、抗锯齿等可选增强；若无法提供原始配置停报不自行换方法。不添加自有 cap800k、S1、ROI 或 LiDAR 损失。

### G1-3 运行预算、GPU 探针与 CUDA OOM Fallback 规则
- **单次 GPU 接口探针**：允许最多 2 次各 $\le 60\text{s}$、0 优化步的单高斯合成投影检查（仅在需要 CUDA 适配时进行复测），对已知 3D 中心解析像素位置验证；严禁接触 fixed40 GT 校参。
- **训练策略与 Fallback 授权（最多 2 次 scientific attempts）**：
  1. **首选官方无 cap 30k**：seed 1，指定 `data_device=cpu`，迭代内严禁执行 test 评测。
  2. **CUDA OOM Fallback 明确例外**：若且仅若发生真实 CUDA OOM，立即结束并保存原 run、错误日志、中断步数与 peak 显存（不自动称完成）。明确授权在独立新目录以 `cap400000` 从原 200k 初值从头启动 30k（严格复用 seed、数据、LR 与日程；cap 按 Q1 clone/split 前总点数容量约束语义，对 3DGS 自身 split 净增成本正确核算，实现需经 CPU 测试；严禁从 OOM 部分模型继续）。
  3. **终止与预算上限**：第二次运行若再发生 OOM 或遇到非 OOM 错误立即停止报障，不扩大实验矩阵。两次累计净训练硬停 2 小时、离线评测 30 分钟；未跑满 30k 记未完成，不保证必得结果。
- **评测与数据呈现**：保存 5k/10k/20k/30k 快照，最终以唯一 30k 交付（不选 best）；4 节点 fixed40/fit40 及 16/24 同评分。报告必须将无 cap 失败记录与 cap 受限 3DGS 读数分列展示，严禁冒充原官方无约束结果。
- **执行记录（2026-11-10）**：前序免费顺位（OpenCode DeepSeek / GLM）均额度耗尽无工具动作；EXT-G1已由Go DeepSeek v4.1 Flash接手执行（session: `ses_e3bd3f3faffel5B1J1nOSz2k2G`，cell53）。Architect已交付AUDIT10接口蓝图（29行）。

### G1-4 判据与交付
- **判据约束与分支交付**：完成 holdout/预算并获 30k 读数即有效交付外部参照，不设打赢门。完成判据区分：主点对齐分支为严格同相机参照；`camera_protocol_limited` 分支仍是有效执行交付，但只能作相机协议受限的外部结果，不能以前置“同相机”作为交付失败条件。$\Delta = \text{G1} - \text{Q1}$ 报告逐图均值、中位数、胜负计数、strict SSIM 及视觉定性。单 seed 有限配置对照不作为纯表征因果归因，不用 $\pm 0.5\text{ dB}$ 称平价；21 dB 仅作观察；OOM 仅代表 6GB 下该配置未完成而非算法能力判决。
- **交付产物**：`docs/stage_sota/ext_g1_report.md`、`output/stage_sota/ext_g1/`（记录 peak 总显存/torch 显存、wall、点数、方法版本/适配 diff、额外初始化先验及与 Q1 不同的 loss/拓扑规则）。经 Gemini 独审与三路猜想后再提下一轮审批。
