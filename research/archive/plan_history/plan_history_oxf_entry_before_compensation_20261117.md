# 2DGS—FAST-LIVO2 毕业计划

> 导航：流程规范 [research/protocol.md](../../protocol.md)｜实验索引 [research/experiments/INDEX.md](../../experiments/INDEX.md)｜时间线 [research/timeline.md](../../timeline.md)｜历史快照 [research/archive/plan_history/](.)｜文档地图 [docs/README.md](../../../docs/README.md)。（2026-11-14 整理仅增此导航行与链接路径，合同内容未改。）

**当前状态**：OXF-ENTRY全部五项/guard符合性获Architect关闭，唯一O-2科学job执行中（非科学PASS）；原FreeDS同session train→条件eval→CPU TLS。先前CUDA0，本次实际消耗待phase ledger；NVS/FPS/G5 TLS not_measured。global8保留，不重前端/无global9，原预算/旧FAIL/入口mono限制不变。

## 项目背景：研究交付与原数值目标

以FAST-LIVO2图像/位姿/配准云驱动在线2DGS，在RTX3060 Laptop 6GB研究异构建图、法向初始化及动态保护；场景含运动物体/遮挡/稀疏激光，不含动态光照。后续必须用M3DGR外数据，D01/02仅同集迁移；自采与研究内容替代仍须范围确认。

**研究交付完成条件**：可运行且可恢复的因果系统；三项研究均有问题/方法/对照/有效测量/结论；已核≥3seed主表和公平外部在线完整系统对照（或用户/导师明确批准替代）；可复现源码/配置/逐图事件/消融可视化/独审/完整论文对应主张，影响结论的独审阻断关闭。正负均可回答问题，缺证只记未测；几何/双地图/反馈未验证须收窄论文主张或确认范围，不能当已实现。离线3DGS不抵外部在线，封板/NA不抵目标通过。

**原数值逐项对账**：Planner已核原件 `/media/zcyf/新加卷/Download/2024264666_LWXTBG.docx`；质量要求优于SplaTAM等且超过30dB、SSIM0.9。Replica引用不使30仅为示例或使0.9专属Replica。原目标不自动作为D01研究交付全部硬门。

| 原目标 | 状态/边界 |
|---|---|
| 全流程≥30FPS | 未测；D01约20Hz输入不能验证30张新输入全流程。 |
| PSNR>30dB/SSIM>0.9、优于外部 | TB1全图17.862dB未达；同协议外部相对命题待验证，负值如实报，原目标处置另确认。 |
| ATE<.05m、优于FAST-LIVO2 | 旧P2/R0同点门NA，诊断不等于同点精度；无反馈即未测后端定位收益，ATE仅前端背景。 |

当前领先命题限在线因果LiDAR-视觉2DGS/6GB，不借Oxford无运动标签外推动态SOTA；动态旧正负结论保留。render-only FPS、约20Hz输入服务（非全帧训练）及optimizer events/s分列，不互换。21+dB仅文献背景，离线单配置非质量上限。

用户确认CCF-B/专利不影响毕业，不跟踪/调研/作验收。R1暂停未执行，[原合同](plan_history_audit18_preexecution_20261111.md)的128MiB/TTL/基线/标签未简化；[历史全文/更早索引](plan_history_audit18_r0_close_20261112.md)保留。

## 0. 纪律

- Planner 决策/派发/验收，不写代码；Doc Editor Antigravity Gemini 3.8 Flash，机械录入，不改参数/裁定，不设计/编码/派代理；Reviewer 独立 Gemini，只审本轮，不改产物/门槛/下轮；Architect Codex GPT 6.1 Terra，维护 `docs/arch/` 接口、不改科学参数/冻结实现；Coder 实现/CPU/GPU/报告，顺位 DS v4.1 Flash Free → GLM 5.3 Flash Free → Go DS v4.1 Flash → 付费 DS。
- **闭环**：计划→Coder→独审→一次返修/定点关闭→猜想主Planner+Sonnet+独立Gemini并行（互不预读，失败按真实身份记录替代或缺席，不恢复网页端）→取舍→Doc Editor 下一轮初稿→必要用户审批。有运行中代理不得以“已启动”收尾。
- **断流/失败**：先查原session/产物再续接，一次有限重试后如实替代/缺席。零优化失败记launch_failure，最多3次、第3次停，修后CPU复验重冻结；已有/无法确认零优化失败占attempt不重跑。历史第6/改批第7不重置旧FAIL；当前[OXF-ENTRY](#oxf-entry)为既有用户授权，后续全球编号仍如实记8，非旧CLK任务。EXT-G1 OOM例外仅历史。
- **失败总账**：逐轮保留全部启动/触CUDA/partial/failed，缺日志记unknown，不重跑补证；旧P3总账见历史全文。
- **交接**：继续[OXF-ENTRY](#oxf-entry)，先[landing](../../../docs/arch/oxf_entry_landing.md)/[五项接口返修](../../../docs/arch/oxford_causal_replay_conformance.md)。FreeDS同session科学job `job_1794899616695_4sq61p`执行中；CPU63PASS及Architect全部符合性关闭，先前CUDA0/本次以ledger为准，Reviewer未执行。本轮Doc实际Codex替代，agy两次argv解析失败/零tools，非认证失败；详[角色台账](../../experiments/closed/OXF-ENTRY/meta.md)。旧GRAD-R1仍暂停。

### 换数据集一次接入合同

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

法向TB-N1/N2早期收敛已过并复用，独立几何未测；OFF-Q2关闭，严禁OFF-Q3/reset/损失/曝光扫参。CROSS-C1结案、C2撤回，不恢复C2/C3/光照线；SVC/B2/B11、稀疏交集/LRRU/体素/低精度3D硬删关闭，MaskedAdam不采纳。DYN-V1负收益仅证据，H6未过30FPS；完整数值/裁定见[归档](plan_history_cross_d1_before_audit19_20261112.md#修订前背景与历史摘要原文)。
R0受限结案，CROSS-D1记录归档不封板；旧第6/7均失败；[OXF-ENTRY](#oxf-entry)为用户已批Oxford入口工作，不开D01 OFF/ON/外部完整baseline/精修。旧R1暂停，不建gs_a9补丁。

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
- [旧CLK-1](plan_history_clk1_withdrawn_20261113.md)撤回不执行；原NVS/TLS/FPS未完成，由当前[OXF-ENTRY](#oxf-entry)承接，不重开旧诊断专题。

<a id="oxf-entry"></a>

## [OXF-ENTRY] Oxford输入与原科学实验 — running

**当前依赖**：global8 source140.098s已正常派生；最终inventory2582KF+1461cloud=4043，status2581KF为结束前快照。Architect已关闭全部五项/guard接口，唯一科学job执行中，未产指标；先前CUDA0、本次实际消耗待phase ledger。内部R3/R4在workdeadline停优化自然收尾，外部不在此TERM/KILL，绝对launch+170限全部收尾；非科学PASS。已交[landing](../../../docs/arch/oxf_entry_landing.md)，[预注册](../../../docs/graduation/oxf_entry_prereg.md)/[dossier](../../experiments/closed/OXF-ENTRY/meta.md)补齐本次未消耗O-2，不能追称global8已有。原输入/READY/队列有效CPU证据复用，不重前端/无global9。

### OXF-ENTRY/O-0 必要适配与CPU确认（准备目标≤45min）

- **目标/输入**：外部用户`/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/launch/mapping_oxford_spires.launch`及`config/{oxford_spires,camera_fisheye_oxford}.yaml`；root新`config/pinhole_oxford.yaml`、`ros_bridge.py/train_slam.py`和架构接口。launch含image_transport解压、use_sim_time默认false，遵循用户正常入口，不强制旧`--clock`。
- **方法/唯一改动**：以`output/stage_sota/gs_a6/source/repo`新实验副本为TB1核心，只移植用户dataset预处理/标定/topics/source元数据薄层，原冻结不动。root长期版缺A3/LatestK4/A6 flags，不能直接替TB1；保留冻结bridge的`pointcloud_queue`注入及LatestK4选择，保留原M3DGR无预处理调用、默认和pose允许条件。
- **时间/几何合同**：三个输出publication now不能当源。图传播实际VIO源header/UID，odom传播对应估计状态时刻，world cloud带扫描范围/参考时刻/实际采色UID，必要有界sidecar稳定ID绑定，publication另列。`T_ab`为b→a，T_wi与T_cl/T_il方向按架构闭合、world点不重复变换；实测QT64字段/秒与IMU单位，不只信配置数字。
- **相机/隔离**：用户640×480/fx320本身不判错；可直接remap到320×240或一致缩图与K，核像素中心/有效域、避免重复去畸变，CPU纸面投影与真实像素链一致。官方NVS processed相机域独立；test不拟K/颜色。保留真实sourceUID/采色来源，学习前最早消费入口拒test/unknown整cloud，记所弃点数/几何变化，核bootstrap/extend/cache/replay负例。
- **预期/验证/输出/停**：CPU核实际XML/YAML/pkg/include/namespace/binary来源、参数加载、真消息格式与单位、pose/投影、源时间和UID/test、A6参数解析及LatestK4真实注入；Architect复核仅适配差异。产物为Oxford新版本输入合同/topic表、配置/源码补丁/构建与命令快照及CPU记录。外部修改必须经实际`require_escalated`许可，未获准保持只读、不绕权限。45min不足交真实缺口，不扩诊断矩阵，不假写已适配。

### OXF-ENTRY/O-1 单次正常派生与同次桥接验收（已执行global8，非重跑许可）

- **目标/方法**：新用户授权的唯一正常前端派生，全球后续编号如实记8，source140s/wall≤210s，私有组、无RViz；按实际用户launch构建/运行。**同一次**前10–15源秒CPU bridge-only实际订阅RGB/odom/cloud，核source时刻/UID、编码、尺寸/K、world frame、转换/入队/真实消费与有界缓存；不建GaussianModel、不触CUDA，不另开smoke/多轮诊断回放。
- **预期/验收/停止**：三流数据与桥接合同闭合则不中断继续同次140s；失败立即留真实输入/错误/ledger，禁盲重试、无自动第9。主机MemAvailable<1GiB仅停本次私有组防OOM，非6GB GPU科学门；新增≤14GiB/free≥4GiB。记录正常派生input、record起点、实际T_valid及缺失前缀，完成水位T_valid−.5s，不假填140s。

### OXF-ENTRY/O-2 有效派生后原未消耗科学实验

- **本次接入决定**：原记录只读，以轻量overlay/事件索引按已录`recv_ts`回调/处理壁钟作有界因果释放，注入原online CameraProvider/PointCloudProvider、LatestK4及history，不用A6 offline分支；源时间独立取image header/cloud actualreference_ns，不用publication。cloud严格入口recvmono未保存、采样位置混合及次序限制报告，不称逐包复现或前后端并发速度。CPU实测实际消费/容量/水位/无未来，不以参数名替通过。仅本次新生成可再生的完整`replay_training`副本明确可移除，以留512MiB科学预留；不全量复制、不清旧/唯一资产。
- **条件/方法**：程序正常且数据契约闭合后，实际学习前补原真实消费隔离/9解析射线≤.5px/世界→TLS和COLMAP训练参考链，非前端专题前置。仅TB1-static seed1：sourcefilterOFF/dynamicROIoff，S1及其它优化/准入/SH/回放不变，不以GT/COLMAP pose喂online，不扫参、不新GPU臂。
- **预算/输出/验收**：单seed1训练source140目标、READY+160工作截止与launch绝对hard170取更早，launch至进程组结束≤170s（含初始化/READY等待/收尾grace，不另加宽限）；1独立评测launch至结束≤180s，最多2CUDA阶段共≤350s。source不足140如实partial，不压缩/延期/补跑，触CUDA后失败不重跑。完整[官方cam0 in23/out105 NVS、TLS深度表面、FPS原合同](plan_history_cross_d1_cpu_close_20261112.md)不缩；Oxford新attempt/checkpoint/逐图指标/表面与资源计时/报告增量保存，标实际T_valid/颜色有效域。正常数据接入不抵科学质量通过，缺门交未完成；交一次独审与后续猜想，不自动扩数据/预算。

<!-- end retained snapshot -->
