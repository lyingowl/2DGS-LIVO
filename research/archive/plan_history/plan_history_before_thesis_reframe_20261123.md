# 2DGS—FAST-LIVO2 毕业计划

> 导航：流程规范 [research/protocol.md](../../protocol.md)｜实验索引 [research/experiments/INDEX.md](../../experiments/INDEX.md)｜时间线 [research/timeline.md](../../timeline.md)｜历史快照 [research/archive/plan_history/](.)｜文档地图 [docs/README.md](../../../docs/README.md)。（2026-11-14 整理仅增此导航行与链接路径，合同内容未改。）

**当前状态**：R4真实宿主 closed_limited / PARTIAL；离线CPU几何补充评测 OXF-FULL-B1-SUPP closed / measured。训练467.669669s/exit0，评测179.959578s/exit124，两触CUDA阶段647.629247s；9624有效优化、248唯一梯度相机，最晚参与完成优化的相机源时比last out晚4.950s。真实NVS128已接受，in23均值13.963dB（距22dB差8.037）；纯CPU补充测量333.34s落盘双ROI表面几何基线（140s F1@0.10m=0.5981、360s F1@0.10m=0.5699，精度中位~6.3cm），定位原180s超时瓶颈为cKDTree双向查询净耗时320.80s。原180s未过、不重裁、不补跑。无后台运行任务。

## 项目背景：研究交付与原数值目标

以FAST-LIVO2图像/位姿/配准云驱动在线2DGS，在RTX3060 Laptop 6GB研究异构建图、法向初始化及动态保护；场景含运动物体/遮挡/稀疏激光，不含动态光照。后续必须用M3DGR外数据，D01/02仅同集迁移；自采与研究内容替代仍须范围确认。

**研究交付完成条件**：可运行且可恢复的因果系统；三项研究均有问题/方法/对照/有效测量/结论；已核≥3seed主表和公平外部在线完整系统对照（或用户/导师明确批准替代）；可复现源码/配置/逐图事件/消融可视化/独审/完整论文对应主张，影响结论的独审阻断关闭。正负均可回答问题，缺证只记未测；几何/双地图/反馈未验证须收窄论文主张或确认范围，不能当已实现。离线3DGS不抵外部在线，封板/NA不抵目标通过。

**原数值逐项对账**：Planner已核原件 `/media/zcyf/新加卷/Download/2024264666_LWXTBG.docx`；质量要求优于SplaTAM等且超过30dB、SSIM0.9。用户现说明开题30dB/0.9来自SLAM训练帧（Replica）口径，与本项目留出帧不可直接比较；原件及此前解读保留于[本次前快照](plan_history_oxf_hole_before_20261117.md)，不改历史数值或裁定。

| 原目标 | 状态/边界 |
|---|---|
| 全流程≥30FPS | 未测；D01约20Hz输入不能验证30张新输入全流程。 |
| PSNR>30dB/SSIM>0.9、优于外部 | 历史TB1全图17.862dB不变；按用户说明，开题训练帧30dB/0.9与现留出帧不可直接比较。当前质量通过定义见下文；同协议外部相对命题仍待验证。 |
| ATE<.05m、优于FAST-LIVO2 | 旧P2/R0同点门NA，诊断不等于同点精度；无反馈即未测后端定位收益，ATE仅前端背景。 |

当前领先命题限在线因果LiDAR-视觉2DGS/6GB，不借Oxford无运动标签外推动态SOTA；动态旧正负结论保留。render-only FPS、约20Hz输入服务（非全帧训练）及optimizer events/s分列，不互换。21+dB仅文献背景，离线单配置非质量上限。

用户确认CCF-B/专利不影响毕业，不跟踪/调研/作验收。R1暂停未执行，[原合同](plan_history_audit18_preexecution_20261111.md)的128MiB/TTL/基线/标签未简化；[历史全文/更早索引](plan_history_audit18_r0_close_20261112.md)保留。

## 当前质量主口径（2026-11-17用户确认）

主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 单seed只报距22dB线差值，不能判数据集通过；B1草案主读数为in23达标情况与out105改善。原目标/历史裁定不追改。[完整六条原话](../../decisions.md#dec-014-批准oxf-hole与六条主口径)。

## 0. 纪律

**当前工作流覆盖（2026-11-22立即生效）**：2026-11-22用户批准，立即生效：Antigravity Neon（实际模型`gemini-4-neon-high`）独立托管intake、审核与轮次放行；仅在已授权范围内自动推进低风险步骤。Neon标记关键节点并提交用户检查，至少包括首次宿主GPU、科学合同/指标/对照变化、预算变化及重大架构变化；用户检查放行前不得触GPU或执行相应关键动作。角色分离继续：Coder不得自审，科学Reviewer须独立于实现；Architect landing/code-health门、预注册、独审原稿和失败账本/历史留档全部保留。工具故障修复不能代替科学签收，实际模型/会话/缺席如实记录。 [协议](../../protocol.md#2a-current-approved-workflow-overlay--neon-stewardship) · [可写执行说明](../../workflow.md)。以下旧角色名单仅在不冲突处沿用。

- Planner 决策/派发/验收，不写代码；Doc Editor Antigravity Gemini 3.8 Flash，机械录入，不改参数/裁定，不设计/编码/派代理；Reviewer 独立 Gemini，只审本轮，不改产物/门槛/下轮；Architect Codex GPT 6.1 Terra，维护 `docs/arch/` 接口、不改科学参数/冻结实现；Coder 实现/CPU/GPU/报告，顺位 DS v4.1 Flash Free → GLM 5.3 Flash Free → Go DS v4.1 Flash → 付费 DS。
- **本轮角色覆盖**：OXF-FULL-B1的Coder和独立Reviewer均用Antigravity `gemini-4-hydrogen-high`独立新会话；不可用请求决定，不自动走旧Coder替代顺位。
- **闭环**：计划→Coder→独审→一次返修/定点关闭→猜想主Planner+Sonnet+独立Gemini并行（互不预读，失败按真实身份记录替代或缺席，不恢复网页端）→取舍→Doc Editor 下一轮初稿→必要用户审批。有运行中代理不得以“已启动”收尾。
- **断流/失败**：先查原session/产物再续接，一次有限重试后如实替代/缺席。零优化失败记launch_failure，最多3次、第3次停，修后CPU复验重冻结；已有/无法确认零优化失败占attempt不重跑。历史第6/改批第7不重置旧FAIL；OXF-ENTRY/global8已结案，旧授权不重置新预算。EXT-G1 OOM例外仅历史。
- **存储**：本机仅留最新完整一轮，旧大产物保留`output/...`入口；执行[唯一存储规则](../../protocol.md#storage-policy)，当前用[已确认外接归档映射](../../handoff.md#archive-map)，不算hash、不清唯一副本。
- **失败总账**：逐轮保留全部启动/触CUDA/partial/failed，缺日志记unknown，不重跑补证；旧P3总账见历史全文。
- **交接**：读[本轮结果/限制](#oxf-entry)、[最终复核](../../../docs/graduation/oxf_entry_review_codex_close.md)及[原CPU包卡](../../../docs/graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package)。本轮Code/独审/Architect均已交，无运行任务；原Gemini初审保留、点闭实际Codex，Doc实际Codex替代，角色与失败顺位见[closed dossier](../../experiments/closed/OXF-ENTRY/meta.md)。两CPU卡已独审结案；OXF-HOLE已结案；B0预检停已结案，R1已受限结案、A暂缓；B1现按新FIX输入条件批准，CPU门未过不得GPU。

### 换数据集一次接入合同

补记本轮实测风险：声明raw/processed颜色链与相机域、native gauge/metre单位；域贡献不能直接当纯颜色原因。sourceUID是源身份，native occurrence是本次接收/释放发生；source连续性参考与training准入参考须分别声明更新条件，不能把last-admitted自动当连续性。

Architect先核用户launch/include/namespace、pkg解析与实际binary构建来源；Coder只修必要薄层。建立raw→frontend输出→backend最终订阅表，逐项记录topic/type/encoding/fields单位/frame/source/time；核鱼眼/针孔、分辨率/K缩放/像素中心、去畸变仅一次，pose为IMU/LiDAR/camera及T_ab方向、world点不再乘T_wl。source header、bag record、publication与monotonic分列；真实sourceUID/采色来源贯通，test不入训练/颜色/缓存/回放，核真实bridge消费。官方划分按manifest核实，名称/producer声明不替身份判定；in23/out105均heldout。存储域为bridge后320无损RGB/world云进A6原生replay、pose=T_cw，live warp一次、replay不再warp，不重录1440RGB。

先CPU验证真消息/实际加载参数/标定与旧调用兼容，再在**同一次正常140s派生前10–15源秒**用无GaussianModel/无CUDA的bridge-only核RGB/odom/cloud转换入队消费，合格不中断继续。文件/节点存在不算成功；变更只重验影响项，未变profile证据复用，不每轮重复诊断回放。新profile显式启用、缓存有界，保留M3DGR原入口/默认和允许条件，不新造通用平台。派生回放核实际执行分支，仍用原online provider/Latest/history、有界按可用时间释放、未来不可见；参数存在不算通过，未变接口证据复用。

## 1. 历史输入（仅D01参照）

D01前140s原bag/manifest/身份/K与封板状态见[原输入全文](plan_history_cross_d1_before_audit19_20261112.md#修订前背景与历史摘要原文)；FAST-LIVO2仍提供RGB、当前帧非累计cloud_registered及odom。新Oxford不得沿D01 K/身份/缓存，原Oxford要求由[OXF-ENTRY](#oxf-entry)及架构接口承接。

## 2. TB-1：固定论文参照

选 **A6 Q_clean**，不用尚未证明去残影收益的 P1_clean 作基线。

| 项目 | 固定值 / 入口 |
|---|---|
| 质量/服务 | fixed40 框外 19.068452dB、全图 17.862165dB；28.034768 有效事件/s |
| 历史源码 | `output/stage_sota/gs_a6/source/repo` |
| 实际命令 | `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/actual_commands.txt` |
| 训练准入 | 最小间隔 1.4285714286s（0.7Hz），位姿门 0.10m/5°；test/拒绝不推进限频水位 |
| 窗口 / 回放 | window32；history replay 启用（capacity32、probability0.3）；new_frame_priority_n=1；recent_window12、recent_prob0.8；mixed_batch=False |
| 消费 / 几何 | Latest-K4，不等凑批，旧云显式 superseded；exact-vectorized 去重；GS-P1 非对称主点投影 |
| 尺度 / 拓扑 | S1 出生≤0.15m、step 后≤0.25m，截断轴 exp_avg 清零；densify interval280；reset/size4800、reset 值 0.10；其他日程沿实际命令 |
| SH | max_sh_degree=3、features_rest=(N,15,3)，沿 1000/2000/3000 升阶；active cap3 |
| loss / 源滤 | ROI 联合训练掩码保留；源滤 off；其他 loss/LR 沿实际命令，不新增项 |
| 输入 / 预算 | seed1；source140s / ready160s / hard170s，停止 margin0.5s |

TB-N1/N2 在实验副本纳入；训练环境 `gs_env`，publisher 用系统 Python3 + ROS Noetic。

## 3. D01评测参照（Oxford见[OXF-ENTRY](#oxf-entry)）

- fixed40/末段98：`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`；fixed40=40 RGB 留出，末段98=[105,140)s；配对 image_md5+source_time。
- RGB clamp [0,1]，逐图全元素 MSE→PSNR 后均值；SSIM 列 legacy/严格整窗背景。
- 有效率=唯一 `optimizer_completed` 数/首末单调跨度；raw iter/ready/导出/总 wall 另列。
- test/fixed40 不入训练/缓存/回放；评测 RGB 仅离线。单 seed 探索；主表≥3seed，均值±SD。

## 4–5. 封板与阶段状态

法向TB-N1/N2早期收敛已过并复用，法向几何因果未测（独立TLS受限测量见OXF-ENTRY）；OFF-Q2关闭，严禁OFF-Q3/reset/损失/曝光扫参。CROSS-C1结案、C2撤回，不恢复C2/C3/光照线；SVC/B2/B11、稀疏交集/LRRU/体素/低精度3D硬删关闭，MaskedAdam不采纳。DYN-V1负收益仅证据，H6未过30FPS；完整数值/裁定见[归档](plan_history_cross_d1_before_audit19_20261112.md#修订前背景与历史摘要原文)。
R0受限结案，CROSS-D1记录归档不封板；旧第6/7均失败；[OXF-ENTRY](#oxf-entry)已受限结案，不开D01 OFF/ON/外部完整baseline/精修。旧R1暂停，不建gs_a9补丁。

## 6. P0–P3历史证据

P0 `passed（含勘误）`、P0-G `passed_with_gap`；P1实现偏离，原工程/科学未验收；P2为111冲突组、正式NA。P3 `completed_limited_repeatability`：三seed TB1改进包较B11全图+.701090±.021159dB，不能升级为单因素因果/全隔离通过。未核追溯记unknown，不重跑补证。
[完整数值、分区、事件率、失败与原报告/独审入口](plan_history_cross_d1_before_audit19_20261112.md#修订前背景与历史摘要原文)保留全部历史结论；EXT-G1须区分30000名义/29999实际更新。

## 7. AUDIT-18 / R0：受限结案（2026-11-12 UTC）

[报告](../../../docs/graduation/audit18_report.md)、[返修](../../../docs/graduation/audit18_repair_response.md)、[Codex定点关闭](../../../docs/graduation/audit18_review_codex.md#定点关闭2026-11-12-06130614-utc)：文书/sim_time已关闭，不等于原合同全PASS；[完整合同/历史](plan_history_audit18_r0_close_20261112.md)、[原结案摘要](plan_history_cross_d1_before_audit19_20261112.md#修订前r0结案摘要原文)。

R0-T：单次CPU，2800总/2798窗内/2793匹配，重复/冲突/非单调0；同点ATE NA、异原点诊断RMSE .145756939m，不回填P2。
R0-F：120有效测量，266.4668 event/262.6051 host FPS，320×240/305129点/SH3；触CUDA2=有效1+测后失败1，另pre-CUDA2，原单会话协议**FAIL**。事后重建/前置时序未证、扩展流/负载unknown，1934MiB仅3样本下界，不顶全流程。
27.3来源UNRESOLVED，PC RTX3060未确认本Laptop，8GB不否定原实验；Gaussian-LIC NOT READY/6GB未知，关补全不绕构造。
[Planner整合与实际模型身份](../../../docs/graduation/audit18_planner_synthesis.md)保留Codex独审、Gemini猜想/Codex备选及Sonnet无稿，官方benchmark与同点厘米精度分开，不在评估轨迹拟标定。R0无待执行实验，R1暂停。

## 8–9. 旧Oxford入口失败（历史）

- 全球前7次均零odom/cloud/state；旧5次超≤3启动门、FE7为主机RAM OOM（非CUDA），FAIL/冻结缺证不追认，global8正常接入不抵科学通过。
- [原报告](../../../docs/graduation/cross_d1_report.md)/[独审](../../../docs/graduation/cross_d1_review_codex.md)/[返修](../../../docs/graduation/cross_d1_repair_response.md)与[6/7报告](../../../docs/graduation/cross_d1_r_report.md)/[Codex独审](../../../docs/graduation/cross_d1_r_review_codex.md)/[返修](../../../docs/graduation/cross_d1_r_repair_response.md)仅文书受限关闭；[完整历史/原合同/ledger入口及实际身份](plan_history_oxford_entry_before_rollup_20261113.md)无损保留。
- [旧CLK-1](plan_history_clk1_withdrawn_20261113.md)撤回不执行；当时未完成的NVS/TLS/FPS后由[OXF-ENTRY](#oxf-entry)交付受限测量，不重开旧诊断专题。

<a id="oxf-entry"></a>

## [OXF-ENTRY] Oxford输入与原科学实验 — closed_limited

**结果**：accept_with_limits；seed1/virtual320/raw→processed/137.698s partial，NVS all/in/out9.508/12.495/8.854dB、render-only177.638FPS、TLS F1@.10m=.358736，非目标质量PASS。
**限制**：completed4435（旧2139）、历史occurrence归属unknown；checkpoint后TypeError/exit124非正常退出，旧Planner误中断及三CUDA/保守353.170320234<430s例外保留，posegate风险未修/画质贡献未测。
**全文链**：[报告](../../../docs/graduation/oxford_user_entry_run_report.md#10-2026-11-17-o-2-execution-real-training-evaluation-and-tls-results) · [Gemini初审](../../../docs/graduation/oxf_entry_review_gemini.md) · [Codex点闭](../../../docs/graduation/oxf_entry_review_codex_close.md) · [完整原合同/anchor/DEC-008归档](plan_history_oxf_entry_close_20261117.md#oxf-entry) · [closed dossier](../../experiments/closed/OXF-ENTRY/meta.md) · [Architect waiver](../../../docs/arch/oxf_entry_landing.md)。

**后续CPU包已结案**：[报告](../../../docs/graduation/oxf_cpu_diagnostics_report.md)与[独审](../../../docs/graduation/oxf_cpu_diagnostics_review.md)。

## [OXF-GATE] CPU准入修复 — closed

固定真实trace：2582 available、2529 cutoff内，准入87→95、异常拒绝181→0。原版与patched default-off等价已核，固定2m/45°不扩门、无自动恢复；新flag experimental/default off，未测画质收益。 [完整合同快照](plan_history_oxf_cpu_close_20261117.md)、[独审](../../../docs/graduation/oxf_cpu_diagnostics_review.md)。

## [OXF-DOMAIN] 固定预测诊断 — closed_limited

raw127/128，两对应门失败，域归因not_measured；联合支持17/128、近黑PNG逐帧SSE份额均值66.2%。[报告](../../../docs/graduation/oxf_cpu_diagnostics_report.md)。raw映射差异方向A暂缓；OXF-HOLE已结案，无GPU许可。

<a id="oxf-hole"></a>

## [OXF-HOLE] 近黑与不透明度CPU诊断 — closed

125/128近黑对应通过、三alpha IoU=1，a+b99.93%，coverage-dominated；仅冻结checkpoint近黑直接机制，不识别上游因果。[报告](../../../docs/graduation/oxf_hole_report.md) · [独审](../../../docs/graduation/oxf_hole_review.md) · [完整合同快照](plan_history_oxf_hole_close_20261118.md)。

B0已受限结案；[R1预注册](../../../docs/graduation/oxf_full_b0_r1_prereg.md)已执行并受限结案，B1另批、A暂缓。

<a id="oxf-full-b0"></a>

## [OXF-FULL-B0] 全窗预检 — closed_limited

B0 closed_limited / preflight_stop。三路bag header、128留出UID与last-out之后112个360s窗内train候选已核；派生、legacy/GATE trace、隔离审计、探索支持表四项均not_measured，未启动ROS/FAST-LIVO2或写replay。 [报告](../../../docs/graduation/oxf_full_b0_report.md) · [独审](../../../docs/graduation/oxf_full_b0_review.md) · [原合同快照](plan_history_oxf_full_b0_close_20261118.md)。

[R1预注册](../../../docs/graduation/oxf_full_b0_r1_prereg.md)已执行并受限结案，以新参数完成一次派生并受限结案。B1不放行。

<a id="oxf-full-b0-r1"></a>

## [OXF-FULL-B0-R1] 全窗派生 — closed_limited

R1 closed_limited：唯一派生05:59:38→06:04:38 UTC、300s，MemAvailable<1GiB安全保护停止、exit1，非已证OOM。部分replay4658KF/2717cloud，跨度259.146994634s；派生及两臂终点failed。离线trace legacy146/GATE177、outlier782/0仅部分候选；元数据范围test/unknown违规0。完整训练/cache/物理图像来源隔离与跨run几何not_measured，54/105已撤回，B1禁止。 [报告](../../../docs/graduation/oxf_full_b0_r1_report.md) · [独审](../../../docs/graduation/oxf_full_b0_r1_review.md) · [合同快照](plan_history_oxf_full_b0_r1_close_20261118.md)。

[OXF-RAM预注册](../../../docs/graduation/oxf_ram_prereg.md)已执行结案，无重派/GPU许可。

<a id="oxf-ram"></a>

## [OXF-RAM] RAM停止离线定位 — closed

OXF-RAM closed：完成现有证据定位，组件物理RAM归属unknown。Sparse Map Size4733条、3638→95172为逻辑桶计数，不能折算物理RAM；MetaCache4096有界且驱逐14784、pending末值0不证明进程驻留或页缓存有界。缺起点/分进程PSS与匿名驻留/系统缓存脏页时序，单1GiB门命中不证明组件泄漏。 [报告](../../../docs/graduation/oxf_ram_report.md) · [独审](../../../docs/graduation/oxf_ram_review.md) · [合同快照](plan_history_oxf_ram_close_20261118.md)。

[OXF-RAM-OBS待审卡](../../../docs/graduation/oxf_ram_planner_synthesis.md)已批准并冻结于[OXF-RAM-OBS预注册](../../../docs/graduation/oxf_ram_obs_prereg.md)。

<a id="oxf-ram-obs"></a>

## [OXF-RAM-OBS] 单次受控内存观测 — closed_limited

2026-11-18 UTC：`349.014 s` 墙钟/`287.097 s` 源时命中 `MemAvailable < 1 GiB` 停机（`exit 1`，非 OOM）。`354` 条 1 Hz `/proc` 采样（`0` 丢帧、`1.56 MiB`）证实实验进程树峰值 `Pss = 11,558.697 MiB`，其中 **`fast_livo` 单进程 `11,210.132 MiB`（97.0%，`Anonymous 11,199.883 MiB`）**主导耗尽（退出后 2 s 立即回收 `+11,446.832 MiB`），且早/晚段均保持 `~32.6–33.0 MiB/s` 墙钟线性增长（同期 `Sparse Map Size` 放缓 4.5×）；其余进程均平稳有界，非页缓存/脏页/外部进程所致。`287.45 s` 后未测，B1/GPU 仍禁止。[预注册](../../../docs/graduation/oxf_ram_obs_prereg.md) · [报告](../../../docs/graduation/oxf_ram_obs_report.md) · [独审](../../../docs/graduation/oxf_ram_obs_review.md) · [Architect](../../../docs/arch/oxf_ram_obs_checkpoint.md) · [合同快照](plan_history_oxf_ram_obs_close_20261118.md)。

<a id="oxf-ram-fix"></a>

## [OXF-RAM-FIX] FAST-LIVO2 前端内存有界修复与 361 s 全窗验证 — closed

2026-11-19 UTC：定位出 `fastlivo_mapping` 线性匿名堆增长主因为每个 `Feature::img_` 持有 `1440×1080` 灰度 `cv::Mat`（`1.483 MiB`）且 `VIOManager::feat_map` 无淘汰（`vio.cpp:1854` `"Sparse Map Size"` 实为形参遮蔽下的 LIO `voxel_map_.size()`），另有 `vio.cpp:927` `patch_temp`（`!add_flag`）与 `vio.cpp:369` `warp_map`（`!normal_en`）两处泄漏。通过新增默认关闭的 `vio/feat_map_max_frame_age`（默认 `0`，仅 `oxford_spires.yaml` 设 `400` 帧 / `prune_interval=20`）+ `malloc_trim(0)` 及 `is_converged_` 复位，单次宿主受控运行 `20261119T_oxf_ram_fix`（`428.004 s` 墙钟/`361.146 s` 源时，`exit 0`）实现：`fast_livo` 峰值 `Pss` **`11,210.132 → 1,279.691 MiB`（`-88.6%`）**、晚段墙钟斜率 **`+33.0117 → -0.0218 MiB/s`**、整机最低 `MemAvailable` **`1,040.648 → 9,069.645 MiB`**、树 `Swap = 0.000 MiB`；前 `0–287 s` 与未裁剪 `OXF-RAM-OBS` 公共 `5,150` 帧 SE3 对齐 RMSE 仅 `7.42 mm`（`0.414°`）。同次运行闭合 B0 全窗口派生（`6,725` KF + `3,743` clouds，跨度 `361.196 s`，覆盖 `first_kf` 至 `last_out`）、同流双臂 trace（真实相邻步长 `>2 m` 为 `0`；Legacy `180` 帧在 `idx=4902` 自锁 vs GATE `249` 帧、`0` outlier、末准入 `cam0:1710257026.124746684 >= last_out`）及全窗口 `128/128` 留出 UID 的 replay 元数据零泄漏（`0` test / `0` unknown，`fixture_passed=true`）。训练期 `CameraProvider` 缓存隔离、跨运行公共坐标系几何与 B1 GPU 训练仍为 `not_measured`（待 Planner/用户另批）。[预注册](../../../docs/graduation/oxf_ram_fix_prereg.md) · [解决报告](../../../docs/graduation/oxf_ram_fix_report.md) · [独审](../../../docs/graduation/oxf_ram_fix_review.md) · [Architect](../../../docs/arch/oxf_ram_fix_checkpoint.md) · [合同快照](plan_history_oxf_ram_fix_close_20261119.md)。

<a id="oxf-full-b1"></a>

## [OXF-FULL-B1] FIX全窗单臂CPU预门 — closed_limited

OXF-FULL-B1 closed_limited / CPU_NO_GO，未启动训练，不是训练失败。1x/360源秒计划释放READY+416.807294s，原420s仅余3.192706s，缺可靠初始化/收尾余量；10.592s为CPU索引实测参考，非物理下界。正式420+180≤600s/2阶段不改，候选450+180未批且不保证完成。 隔离证据仅真实bridge全量加载10,468事件与官方128 UID零交集＋合成provider/cache反例，不是全链PASS。来源27/27精确像素匹配为分层抽样；14云中2个尾部偏差未归因，1帧publication stamp缺失未闭环；这些异常不直接证明泄漏，unknown不得升级PASS。 [报告](../../../docs/graduation/oxf_full_b1_report.md) · [独审](../../../docs/graduation/oxf_full_b1_review.md) · [合同快照](plan_history_oxf_full_b1_close_20261119.md)。

[下一CPU来源/配置定点卡](../../../docs/graduation/oxf_full_b1_planner_synthesis.md)已由CPU-FIX完成；B1-R1现按新660s合同批准。

<a id="oxf-b1-cpu-fix"></a>

## [OXF-B1-CPU-FIX] FIX 全量来源核验、Provider 旁路闭合与 B1 预算拆解 — closed

2026-11-19 UTC：`OXF-B1-CPU-FIX` 完成全部纯 CPU 核验并结案（0 CUDA、零重录、主仓库/冻结 `A6`/`OXF-GATE`/FIX replay 零修改）。全量 `6,725/6,725` KF（`001789.npz` 先发图后发 sidecar 竞态）与 `3,743/3,743` 点云（`pc[340]`/`pc[1021]` 及 `1,385` 帧 Pre/Post-VIO 步进尾差）获 `bag0.bag` 100% 来源认证与零泄漏验证；[B1 工作副本](../../../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py) 以 opt-in（默认 OFF、零新增 CLI flag）闭合 `CameraProvider` 与 `PointCloudProvider` 双路径直连旁路，[`verify_b1_cpu_fix.py`](../../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_cpu_fix.py) 全项通过；端到端 `434.06–442.71 s` 预算分解排除 `420 s` 并产出不含 `140/160/170` 残留的候选草稿配置。独立只读 Reviewer（`0c6f4c0c-695e-4be9-86fc-3ad23315178c`）裁定 `ACCEPT WITH ERRATA`，4 项勘误已闭环修毕；`B1-R1`现由用户明确批准480+180=660s，执行仍须Architect确认实际命令。[解决报告](../../../docs/graduation/oxf_b1_cpu_fix_report.md) · [独审](../../../docs/graduation/oxf_b1_cpu_fix_review.md) · [Architect checkpoint](../../../docs/arch/oxf_b1_cpu_fix_checkpoint.md) · [DEC-029](../../decisions.md#dec-029-oxf-b1-cpu-fix独审结案与b1-r1-gpu预算交接) · [合同快照](plan_history_oxf_b1_cpu_fix_close_20261119.md)。

<a id="oxf-full-b1-r1"></a>

## [OXF-FULL-B1-R1] CPU准备停止 — closed_limited

OXF-FULL-B1-R1 closed_limited / CPU_NO_GO，非训练失败。prepare/train/watchdog/TLS准备及eval_prepare的b1-grad-roster/b1-fit候选已存在，但producer→真实梯度名册未验证；eval_run三个参数仅声明未接线，run/geometry的128训练深度cap仍在，独立180s评测入口与CPU闭环测试未交。语法检查仅证明语法，不标可运行；保留实际工作树，不回退。 [Planner报告](../../../docs/graduation/oxf_full_b1_r1_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r1_review.md) · [合同快照](plan_history_oxf_full_b1_r1_close_20261119.md)。

[R2 CPU预注册](../../../docs/graduation/oxf_full_b1_r2_prereg.md)两交件已批准；原480+180/两阶段额度未消耗，时限/窗口不重批，CPU与独审完成前不接受宿主启动。

<a id="oxf-full-b1-r2"></a>

### 2026-11-20 宿主唯一尝试追加（不覆盖原CPU记录）

B1-R1唯一宿主尝试启动失败、未到READY：guard child_exit/exit0、315.487717s、group_reaped=true，但iteration0、0有效梯度、无checkpoint/R4 close，评测未启动。首RGB/云因bag run id mismatch被R3拒收，无点云bootstrap。训练run ID被混作FIX采集身份，不能放宽来源校验；相机构造实际.cuda路径已走，计1触CUDA阶段/315.487717s，唯一训练机会已使用，不能用剩余额度补跑。 [独立宿主报告](../../../docs/graduation/oxf_full_b1_r1_host_attempt_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r1_host_attempt_review.md)。

[R3已批准CPU卡](../../../docs/graduation/oxf_full_b1_r3_prereg.md)已登记并派发；≤20min分离训练身份与FIX源身份，以真实首图/云正反例核bootstrap/READY并核深度绑定语义。即便CPU通过，也不授权再次宿主训练；重跑须另批完整单次480+180与新鲜run。

## [OXF-FULL-B1-R2] CPU评测闭环 — closed (`ACCEPT WITH ERRATA`)

OXF-FULL-B1-R2 CPU 候选闭环通过（A807s/141 项、B867s/40 项 CPU mock，B 返修及 `verify_b1_r2_b_fixups.py` 36/36 exit 0；真实 CUDA 性能/末梯度留待运行期）。前序 MCP 独审失败（`f07d3i` EOF exit 1、`ovi06w` 空返回）后，已由独立只读 Hydrogen Reviewer（`research` 子代理 `95672aa0-aed0-4fbd-89e3-e64e48bad2fa`）对同一保留候选完成逐文件交叉审查并签收 **`ACCEPT WITH ERRATA`**（3 项非阻断勘误不要求重跑 CPU 检查）。0 CUDA、480+180/≤2 阶段额度未消耗；宿主训练前仍须完成 Architect launch-ready 最终签收、授权 `prepare_b1_r1.py` 物化运行目录及隔离私有 ROS master 启动/清理配置。[汇总](../../../docs/graduation/oxf_full_b1_r2_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r2_review.md) · [Architect](../../../docs/arch/oxf_full_b1_r2_checkpoint.md) · [DEC-034](../../decisions.md#dec-034-oxf-full-b1-r2独立hydrogen审查签收与宿主启动前条件) · [合同快照](plan_history_oxf_full_b1_r2_close_20261119.md)。

<a id="oxf-full-b1-r3"></a>

## [OXF-FULL-B1-R3] CPU身份修复 — closed_limited

OXF-FULL-B1-R3 closed_limited / CPU_FIX_VERIFIED_REVIEW_MISSING。Coder1052s exit0、51/51 CPU替身检查；Architect工程限定ok，身份分离与bootstrap/READY接口已有CPU证据。正式独立审查缺失，不能记科学PASS。旧宿主入口尚未调用R3 builder/config/评测放行门，不是launch-ready；第二次运行未授权。 [报告](../../../docs/graduation/oxf_full_b1_r3_report.md) · [Architect](../../../docs/arch/oxf_full_b1_r3_checkpoint.md) · [合同快照](plan_history_oxf_full_b1_r3_close_20261120.md)。

[OXF-FULL-B1-R4已批准预注册](../../../docs/graduation/oxf_full_b1_r4_prereg.md)合并≤20min真实入口接线与条件性480+180宿主申请；必须先补同一R3修复独审及最终新入口独审，指定Hydrogen不可用须用户授权替代。R4已登记planned，前门未过不CUDA，不自动补跑。

<a id="oxf-full-b1-r4"></a>

2026-11-22追加：[独立补审](../../../docs/graduation/oxf_full_b1_r3_review.md)cmamn2签收CPU身份接口与门禁逻辑，历史缺稿保留；不代表宿主launch-ready或真实GPU通过。R4入口尚须治理文件必存在、run ID边界及最终独审。

## [OXF-FULL-B1-R4] 宿主入口候选 — closed_limited

OXF-FULL-B1-R4 closed_limited / CPU_NO_GO。Coder e2he7u在1120s CPU预算超时，无最终汇总/报告；实际入口候选已落盘。临时fixture日志记录150梯度roster、128图CPU LPIPS 34.426s，但无双几何、guard终态/最终汇总，不能称全套或端到端通过。评测门尚缺release_plan/guard必存在、guard正常终态/回收/watermark校验；Architect及最终独审NO-GO。 [Planner报告](../../../docs/graduation/oxf_full_b1_r4_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r4_review.md) · [合同快照](plan_history_oxf_full_b1_r4_close_20261122.md)。

[R5预注册](../../../docs/graduation/oxf_full_b1_r5_prereg.md)已执行并受限结案。补门、完整落盘CPU结果及Architect/独审签收后才可按既有条件授权用未消耗480+180额度，当前不启动宿主。

<a id="oxf-full-b1-r5"></a>

## [OXF-FULL-B1-R5] CPU入口定点收口 — closed_limited

OXF-FULL-B1-R5 closed_limited：Coder 8b9yra在850s限时停止，留真实shell 128/150与360 ROI部分日志，无最终汇总、完整终态及最终技术独审，不能判通过；无ROS/CUDA。Neon ieqh7d exit0交正式范围裁决，接受受限结案，不构成技术PASS。 [报告](../../../docs/graduation/oxf_full_b1_r5_report.md)。

<a id="oxf-full-b1-r6"></a>

## [OXF-FULL-B1-R6] 稀疏有效深度fixture单次收口 — closed

OXF-FULL-B1-R6 closed / PASS_CPU_ENTRY_ONLY。Coder d9r2zd外层430s timeout保留；实际脚本80.744s、78/78及持久JSON/报告已交，128 NVS、150梯度相机、双ROI各150与180s guard正常退出/回收已独审核验。此为CPU入口/门禁/分母/回收证据，未测真实GPU训练、全量TLS/LPIPS耗时或恢复。 [报告](../../../docs/graduation/oxf_full_b1_r6_report.md) · [独审](../../../docs/graduation/oxf_full_b1_r6_review.md) · [Architect](../../../docs/arch/oxf_full_b1_r6_checkpoint.md) · [原合同快照](plan_history_oxf_full_b1_r6_close_20261122.md)。

独立Neon gemini-4-neon-high job job_1795340126293_lwc0zh exit0/125s，会话df577ec6-b267-4b6b-838b-94ff733c01a9，正式裁决PASS_CPU_ENTRY_ONLY / GPU HARD STOP；Architect checkpoint已交。R6结案时无后台、无ROS、0 CUDA；后续宿主状态见下文。

非阻断勘误：反例拷贝未重绑watermark带来附加失败，不单凭该反例宣称单因素隔离；独审接受且无需重跑。持久JSON路径沿用oxf_full_b1_r5，记录为R6产出，不改名或覆盖。

### R4真实宿主追加收口（不覆盖CPU历史）

R4真实宿主 closed_limited / PARTIAL。训练467.669669s/exit0，评测179.959578s/exit124，两触CUDA阶段647.629247s；9624有效优化、248唯一梯度相机，最晚参与完成优化的相机源时比last out晚4.950s。真实NVS128已接受，in23均值13.963dB（距22dB差8.037）；单seed组合效果，不判数据集达标或单因素收益。双ROI几何not_measured (timeout)，原180s未过、不重裁、不补跑。 [宿主报告](../../../docs/graduation/oxf_full_b1_r4_host_result.md) · [独审](../../../docs/graduation/oxf_full_b1_r4_host_result_review.md) · [合同快照](plan_history_oxf_full_b1_r4_host_close_20261122.md)。

Neon首次rur6lf 300s超时无稿；定点54qc6a exit0/91s，会话a9d40f3b-fe3e-4213-a1a6-dedf67546e41，基于提供的已核实物摘录正式接受受限NVS与PARTIAL裁定，未独立重查仓库/主机。训练/评测/私有master均已退出，无运行中代理或后端进程，不再动GPU。watchdog零泄漏限其监控范围。

额外20min CPU几何补评由Neon裁定为预算关键节点，必须等待用户批准。仅提待审草案，不登记新实验或执行；原run与180s失败裁定保持。 [待审卡](../../../docs/graduation/oxf_full_b1_geometry_supplement_intake.md)。

<a id="oxf-full-b1-supp"></a>

## [OXF-FULL-B1-SUPP] CPU几何补充测量 — closed

2026-11-23 UTC。用户明确批准关键停点预算，授权执行纯离线CPU几何补充评测，闭合G5（支持G7）表面几何指标。

- **执行与资源**：纯CPU（`CUDA_VISIBLE_DEVICES=""`），总耗时 333.34 秒，未超 ≤20 分钟预算（消耗 27.8%）；0 GPU、0 ROS、0 重新训练、0 重新渲染。
- **原判定保持**：原宿主 `20261122T_oxf_full_b1_r4` 训练 467.67s / exit 0、评测 179.96s / exit 124 超时及整卡 `closed_limited / PARTIAL` 裁定永久保持，离线结果单列为补充测量。
- **双ROI几何基线**：
  - 360s 全窗口：F1@0.10m = **0.5699**，中位数精度 **0.0637 m**，完成度中位数 **0.1025 m**；
  - 140s 历史窗口：F1@0.10m = **0.5981**（较历史 0.3587 大幅跃升 +0.2394），中位数精度 **0.0631 m**，完成度中位数 **0.0912 m**。
- **超时物理瓶颈**：分段耗时证实反投影与体素降采样耗时 <13s，核心瓶颈为 cKDTree 双向查询净耗时 **320.80 秒**（360s 窗 211.41s + 140s 窗 109.39s），确认原 180s 看门狗必然超时的物理机理。
- **文书闭环**：[解决报告](../../../docs/graduation/oxf_full_b1_geometry_supplement_report.md) · [独立审查](../../../docs/graduation/oxf_full_b1_geometry_supplement_review.md) · [Architect检查点](../../../docs/arch/oxf_full_b1_geometry_supplement_checkpoint.md) · [closed dossier](../../experiments/closed/OXF-FULL-B1-SUPP/meta.md) · [DEC-046](../../decisions.md#dec-046-用户批准b1既有产物离线cpu几何补充评测结案)。
