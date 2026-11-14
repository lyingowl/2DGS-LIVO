# AUDIT-18 / R0 受限结案前合同归档（2026-11-12 UTC）

以下完整保留本轮原§7合同；归档不追认执行全部通过。原单GPU会话门及全部预算、产物、停止条件均保持原文。

## 7. AUDIT-18 / R0：时基与测量补齐（用户已授权执行）

**本轮范围**：独立新副本、新输出；不覆盖生产/冻结源及旧证据。R0-T单次CPU因果重放，R0-F一次≤60s GPU纯渲染，R0-P/B仅CPU。新训练、地图OFF/ON、前端反馈实验、外部完整基线和精修未授权。GRAD-R1暂缓未执行，来源盘点后决定是否值得恢复；[原完整合同](plan_history_audit18_preexecution_20261111.md)保留，不能用简化实现回填旧结论。

### AUDIT-18 五项回应

| 必答 | Planner取舍 |
|---|---|
| R0-T是否立项 | 采纳；保留原odom/TF，旁路记录有身份的源状态与发布时钟，不无条件改一行stamp。 |
| 相对质量与30dB | 部分采纳同协议外部在线相对命题；原文确有超过30dB要求，不能降成仅Replica例值；原目标处置仍确认。 |
| 27.3dB来源 | 尚未识别，交R0-P；数据/分辨率/训练或留出/步数与硬件声明分列，不猜测。 |
| 速度拆分 | 采纳渲染、20Hz输入服务和更新率三分；render达30不顶全流程30FPS。 |
| 验收分层 | 采纳研究交付/原数值两层；不采纳未经确认的期限。 |

### R0-T 源状态轨迹与正式ATE条件（CPU单臂）

- **目标/输入**：补可审计源时间轨迹；采用[时基与基线蓝图](../../../docs/arch/audit18_timebase_and_baseline.md)、现有原始Dynamic01.bag、官方GT与标定。新轨迹只描述本轮LIO发布状态，旧P2正式NA保留。
- **唯一改动**：仅在 `output/graduation/audit18/timebase/` 的独立FAST-LIVO2副本增加 `source_state_stamp/publication_stamp/state_id`、LIO有效性、候选源时刻差、模式/frame IDs及原位姿旁路。生产 `/aft_mapped_to_init`/TF语义不变；核初始化/空IMU早退，源状态时刻不能直接取最新到达扫描header。
- **执行/预算**：CPU定点测试通过后，预先冻结源窗口与命令，私有master、无RViz，单次D01源140s回放。首状态诊断在这次运行内完成，不额外启动有状态短跑。总构建诊断≤30min，真实运行1臂≤210s wall；最多3次已证零状态启动修复，出现状态后不自动重跑。检查实际进程/动态库及GPU监测，实测确认零GPU，不能仅凭源码断言。
- **验收**：逐状态证明时钟域、传播终点、冲突及IMU与GT刚体外参；固定无尺度SE(3)，时间匹配容差≤.02s，报告分母/覆盖及排除理由，不扫τ。缺证时交具体阻断诊断，不能写正式ATE；得到数值不等于定位反馈收益。
- **输出**：`output/graduation/audit18/timebase/{source_freeze.json,states.csv,timebase_audit.json,trajectory_source.tum,ate_summary.json}`；运行/CPU测试/零GPU证据及结论写 `docs/graduation/audit18_report.md`。超预算、已出状态失败或物理对应不能证明时停止该臂，不修旧产物。

### R0-F TB-1终点纯渲染测速（一次GPU会话≤60s）

- **目标/输入**：复用TB1 Q_clean checkpoint、fixed40、完整K及原eval恢复链，按[纯渲染接口](../../../docs/arch/render_benchmark_interface.md)测GPU render-only FPS与同步host wall。模型/相机预加载不计FPS，但计入60s会话预算；恢复链创建optimizer属初始化，测量循环不许step/zero_grad/backward。
- **唯一改动**：新增功能域独立工具 `scripts/benchmark_terminal_render.py` 及CPU测试，不改train/scene/生产或冻结实现；冻结源只读且优先导入。CPU假renderer/时钟/同步夹具先通过。
- **执行/验收**：5帧预热不入统计，3遍fixed40共120次测量；CUDA event render-only与同步host逐帧/总帧÷总秒分列，D2H/写图另列，不以p50倒数当总FPS。记录逐帧p50/p95、N/SH/K/分辨率、设备/软件、peak_alloc与整卡monitor采样/并行负载；未采样字段记未测。GPU忙则等待或先做CPU，不杀用户进程。
- **输出/停止**：`output/graduation/audit18/render_benchmark/{protocol.json,frames.csv,summary.json}`。GPU会话≤60s；不足120帧如实记未完成/超时，不重跑训练、不更冻结源、不建gs_a9按轮次补丁。

### R0-P 27.3dB与输入服务来源（CPU≤1h）

- **目标/输入**：只查已有元数据、原报告及原件，辨明27.3dB的数据、分辨率、训练/留出、30000次来源与原文8GB显存说法；整理约20Hz合法帧处理/丢帧原因/有界队列/延迟证据。
- **改动/输出**：只读追溯，写 `output/graduation/audit18/provenance/{claim_27_3.json,service_evidence.csv}`，逐字段给来源与可证范围。
- **验收/停止**：能连到原实验才确认；1h或找不到即记unresolved，不猜相近数字、不重跑补数。

### R0-B 外部在线系统最短接入盘点（CPU≤1h）

- **目标/输入**：按[架构蓝图](../../../docs/arch/audit18_timebase_and_baseline.md)盘点本机Gaussian-LIC的依赖/权重/接口，核四路源时间、相机外参/完整K、固定测试身份排除与指定相机渲染入口。
- **改动/输出**：只读盘点至 `docs/graduation/external_online_readiness.md`；不安装/下载/编译/启动系统，不用GPU。6GB适配未知，Large_300/SPNet等缺失如实记录。
- **验收/停止**：给已证能力、真正阻断与最短下一smoke需求；1h止，不用“已有源码”代替运行可行性，不自动冒烟或完整baseline。

### R0-I 独立审查与下一轮（Planner负责）

Coder交齐本轮证据后，独立Gemini只审本轮：①新源码与架构落点；②源状态/时钟/坐标物理正确性；③逐项测量数值与分母；④协议隔离、预算及结论。不得改门或重审旧已过部分。正式ATE有数不是本轮交付通过前提；真实阻断与诊断证据可构成合格交付，不能把未测科学主张写成已证。

独审关闭后，Planner、Sonnet与独立Gemini基于结果各自头脑风暴，Planner整合为下一轮待审计划；不自动启动训练、地图OFF/ON、外部完整baseline或精修。本轮结束条件为四项任务已测或按真实阻断收口、独审结论及未完成责任入账。

## 结案前背景与结果摘要（原文）

# 2DGS—FAST-LIVO2 毕业计划

**当前状态**：用户已授权 §7 **AUDIT-18 / R0**：源状态时基单臂回放、终点纯渲染测速、既有证据追溯及外部在线基线CPU盘点。架构接口已交；Coder正在独审定点返修，无新实验。独审实际Codex，Gemini超时无裁定；主Planner与Sonnet/Gemini猜想进行中，尚未结案。GRAD-R1暂缓且未执行，原合同归档保留。

## 项目背景：研究交付与原数值目标

以 FAST-LIVO2 的图像、位姿与配准云驱动在线 2DGS，在 RTX3060 Laptop 6GB 单机重建静态表面与外观，研究异构增量建图、法向初始化和动态地图保护。场景含运动物体、遮挡及稀疏激光，动态光照不在本次范围。本阶段分别验收研究交付、核对开题数值。

### 第一层：研究交付必需

| 交付 | 完成标准 | 当前状态 |
|---|---|---|
| 可运行系统 | 同机前后端因果流式接入，输出可恢复地图/checkpoint；记录输入、合法帧处理/丢帧原因、有界队列、延迟、显存及停止水位，代码入口与环境可复现。 | 已有在线运行；服务与追溯字段尚须核验。 |
| 三项研究内容的回答 | 每项都有可证伪问题、方法、合适对照、有效测量及结论；正/负结果均可完成问题回答，缺证只能记未测。对未验证的几何改善、双地图生命周期或前端反馈，须收窄论文主张或明确确认范围，不能写成已实现/有效。 | 法向早期收敛已过并复用；独立几何、双地图与反馈收益未证。 |
| 主表与公平对照 | 已核验的≥3seed均值±SD主表；冻结输入/留出、同口径质量与资源测量，完整保留负值和失败。至少一个公平外部在线完整系统对比，或用户/导师明确批准替代。 | P3有稳定配置差但协议未全核；外部在线尚缺，离线3DGS不替代。 |
| 证据与论文 | 源码、配置/身份、逐图与事件证据、消融/可视化、独审和完整学位论文对应到主张；影响结论的独审阻断已关闭。 | 部分证据齐备；论文及未关闭责任继续跟踪。 |

以上全部完成才称研究交付完成。D01主序列/D02迁移替代原其他公开与自采范围、研究内容替代均仍须范围确认，不能以本次R0授权默认为已批准。

### 第二层：开题数值目标逐项对账

Planner已核原件 `/media/zcyf/新加卷/Download/2024264666_LWXTBG.docx`：PSNR写“优于SplaTAM等现有方法，超过30dB”，SSIM为0.9；前文SplaTAM引用Replica，不足以把30判成仅示例、或把0.9归到Replica。原数值保留，逐项报达到/未达/未测，不自动成为D01研究交付的全部硬门。

| 原目标/待验证命题 | 本项目口径与当前状态 |
|---|---|
| 定位与建图全流程≥30FPS | 未测。D01输入约20Hz，不能验证每秒30张新输入图的全流程处理。 |
| PSNR>30dB、SSIM>0.9，优于SplaTAM等 | D01 TB1全图17.862dB，绝对质量未达；外部在线相对目标未测。相同fixed40/硬件/预算下PSNR与SSIM不低于外部在线基线，作为待验证相对命题，负向结果如实保留。原目标处置另行确认。 |
| ATE RMSE<.05m、定位优于FAST-LIVO2 | 旧正式ATE为NA。R0-T只评价本次LIO发布状态，不测反馈收益；优于FAST-LIVO2仍未测。 |
| 初步27.3dB、RTX3060/30000次与8GB显存说法 | 原文未述数据/划分；R0-P追溯原始来源，不以相近数猜测。 |

速度分三栏：**render-only GPU FPS**（≥30仅渲染子目标）；**约20Hz输入服务能力**（合法帧处理、丢帧原因、队列与延迟，不要求全帧入训练）；**optimizer events/s**（唯一完成事件/首末跨度，仅描述）。三者互不替换。21+dB只作文献背景，单配置离线结果不构成质量上限。

用户确认CCF-B/专利不影响毕业，本阶段不跟踪、不调研、不列验收门，开题原表述仅历史保留。

前版A1–A8全硬门、A5鬼影10%/静态−.10dB及完整R1合同已[无损归档](plan_history_audit18_preexecution_20261111.md)，不再作为当前验收门；R1的128MiB/TTL/基线/标签规则未被简化，恢复须另行决定。

**历史入口**：[本轮 P0–P3 完整§6合同](plan_history_graduation_p0_p3_20261112.md)；[DYN-V1前](plan_history_before_dyn_v1_20261110.md)；[A8前](plan_history_through_a8_20261109.md)；[OFF-Q2](plan_history_off_q2_close_20261110.md)；[TB-N2](plan_history_tb_n2_close_20261109.md)；[更早](plan_history_before_b6_slim.md)。正文只留有效规则，历史以报告/独审为准。

## 0. 纪律

- Planner 决策/派发/验收，不写代码；Doc Editor Antigravity Gemini 3.8 Flash，机械录入，不改参数/裁定，不设计/编码/派代理；Reviewer 独立 Gemini，只审本轮，不改产物/门槛/下轮；Architect Codex GPT 6.1 Terra，维护 `docs/arch/` 接口、不改科学参数/冻结实现；Coder 实现/CPU/GPU/报告，顺位 DS v4.1 Flash Free → GLM 5.3 Flash Free → Go DS v4.1 Flash → 付费 DS。
- **闭环**：计划→Coder→独审→一次返修/定点关闭→猜想主Planner+Sonnet+独立Gemini并行（互不预读，失败按真实身份记录替代或缺席，不恢复网页端）→取舍→Doc Editor 下一轮初稿→必要用户审批。有运行中代理不得以“已启动”收尾。
- **断流/失败**：先查原 session/产物再续接；一次有限重试后按实际替代或标缺席，不伪造意见。零优化启动失败记 `launch_failure`，最多 3 次不占 attempt，第 3 次停；修复后 CPU 复验重冻结；已有/无法确认零优化失败占 attempt 不重跑。EXT-G1 OOM 例外仅历史。
- **失败总账**：P3 为 2 次已证零优化启动失败 + 6 成功臂 = 8 次训练启动；seed0_tb1 另有 3 次 primary、2 次 strict 评测失败重试。缺日志记 unknown，不重跑、不伪造。
- **交接**：读开头研究交付/原数值目标与§0/§2/§6/§7；R0已授权，R1暂缓未执行；目录拟定，不排日期。

## 1. 固定输入与历史状态

- FAST-LIVO2 提供 RGB、`/cloud_registered`、`/aft_mapped_to_init`；2DGS 建静态地图。法向/离线内部参照硬封板，EXT-G1 取外部参照；CROSS-C1 结案、C2 撤回；原 M3DGR 封板；§28 结束，负收益。
- M3DGR Dynamic01；RTX 3060 6GB；源前 140s。
- bag `output/s6_iso/derived_w1.bag`；manifest `output/s6/tmr_preflight/pf1_current_bag/manifest.json`；身份 `output/s6/tmr_preflight/m2v/identity/identity_split.json`。
- 标定 `config/pinhole_m3dgr.yaml`；320×240，fx=303.89886474609、fy=303.917633066405、cx=164.39886474609、cy=122.76660919189。
- `/cloud_registered` 为当前配准帧非累计地图；EXT-G1为单配置离线参照。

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

## 3. 评测与服务合同

- fixed40/末段98：`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json`；fixed40=40 RGB 留出，末段98=[105,140)s；配对 image_md5+source_time。
- RGB clamp [0,1]，逐图全元素 MSE→PSNR 后均值；SSIM 列 legacy/严格整窗背景。
- 有效率=唯一 `optimizer_completed` 数/首末单调跨度；raw iter/ready/导出/总 wall 另列。
- test/fixed40 不入训练/缓存/回放；评测 RGB 仅离线。单 seed 探索；主表≥3seed，均值±SD。

## 4. 封板摘要与有效禁区

- TB-N1 早期+0.7322、终点+0.084；TB-N2 早期+0.805±.140、终点+.063±.236，法向封板；OFF-Q2 18.2108/18.9980 结案，严禁 OFF-Q3/reset/损失/曝光扫参。
- CROSS-C1 结案、C2 撤回；原 M3DGR 跨序列随 C2 撤回，不恢复 C2/开 C3/光照调参；SVC/B2/B11 收口；阶段3 稀疏交集/LRRU/体素、低精度3D硬删关闭；MaskedAdam 不采纳。
- DYN-V1：B−A 全图 −0.154261、框外 −0.227648dB、严格背景 SSIM −0.005094；A/B 有效 4295/3987；正式 APE NA；D02/D01 冲突 214/114；raw/first/last 仅合同外诊断。
- H6 14.1/14.4Hz 未过 30FPS；`/home/zcyf/Gaussian-LIC` 后置另批；严禁 `gs_a9` 分支。
- 封板禁令针对调参与重跑；P0–P3状态见§6；§7仅授权R0指定时基/测速/追溯/盘点，不自动开训练、地图OFF/ON、外部完整基线或精修。

## 5. 阶段总览

0–4结论见报告/独审及§4；P0–P3见§6；当前R0见§7；R1暂缓，其他扩展另批。

## 6. P0–P3 结果与未完成责任（已执行，未验收）

- P0 `passed（含勘误）`；P0-G `passed_with_gap`：EXT-G1为30000名义循环/29999实际更新；独立几何参考仍缺。
- P1 实现偏离，原工程/科学未验收；旧混淆仅诊断，坐标/射线/时序/标签/128MiB门须纠正。
- P2 `blocked→正式NA`：111冲突组，缺独立source↔pose映射。
- P3 `completed_limited_repeatability`：B11−TB1 full Δ−.701090±.021159、strict −.036749±.006435、out −1.196538±.076743；等价正向表述为TB1改进包较B11更优。TB1约28、B11约19.3 events/s；未升级为全隔离/单因素因果，审核新增点数比例未独核不入账。
- 评测失败/GPU活动、入口等价、源码输入冻结及ready/cutoff追溯未全核，缺日志记unknown；不重跑补证。独审实际Codex，Gemini未裁定；文书勘误关闭不等于算法验收。
- [完整结案与AUDIT-17回应原文](plan_history_acceptance_draft_20261111.md)；[原合同](plan_history_graduation_p0_p3_20261112.md)；[报告](../../../docs/graduation/execution_report.md)；[独审](../../../docs/graduation/execution_review_codex.md)。

