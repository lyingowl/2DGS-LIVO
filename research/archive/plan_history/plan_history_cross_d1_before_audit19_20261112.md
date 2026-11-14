# CROSS-D1：AUDIT-19修订前合同（2026-11-12 UTC）

原§8完整保留如下；Keble-02/固定40/20GiB/230s均为被新合同替代的历史提议，不代表当前执行许可。

## 8. CROSS-D1：Oxford Spires单序列跨数据集验证（待用户审核，未执行）

**目标/预期**：首选 `2024-03-12-keble-college-02`，以已定义GT base原点、可查独立外参链及[官方接入参考](https://github.com/ori-drs/oxford_spires_dataset#localisation-benchmark)推进定位可测性与静态表面/外观跨域。Hesai+鱼眼不是即插即用，6GB未测；无运动标签时不声称动态泛化或动态保护收益。备选[BotanicGarden](https://github.com/robot-pesg/BotanicGarden#data-sequences)只保留，不并行下载。

**审批/所有权**：本稿一次审批覆盖CPU门→一个训练臂及一次独立评测→合并独审；不再CPU报告后二次审批。Architect先定模块化接口，Coder单一run owner实现/运行/交证据；功能命名，不建gs_a9轮次补丁。不自动扩数据、扫参或启动完整外部baseline。

### D1-0 最小数据与模块化入口

- **目标/输入**：Architect先交输入/投影/GT转换与heldout颜色provenance接口，Coder同轮准备。只取该序列 `raw/rosbag/1710255615_2024-03-12-15-00-16_0.bag`（官方5.13GB）、`processed/trajectory/gt-tum.txt`（1.2MB）、`configs/sensor.yaml`及官方FAST-LIVO2 `config-used-OSD`参考；[bag清单](https://huggingface.co/datasets/ori-drs/oxford_spires_dataset/tree/main/sequences/2024-03-12-keble-college-02/raw/rosbag)、[GT清单](https://huggingface.co/datasets/ori-drs/oxford_spires_dataset/tree/main/sequences/2024-03-12-keble-college-02/processed/trajectory)、[标定](https://github.com/ori-drs/oxford_spires_dataset/blob/main/configs/sensor.yaml)。
- **方法/预期/产物**：先核官方许可/访问、文件元数据与磁盘余量，下载/派生/缓存/源码副本/模型/日志统一放 `output/cross_dataset/oxford_spires/`，总≤20GiB；写 `input_manifest.json` 与 `docs/arch/cross_dataset_interface.md`。不下全库/图片包/TLS map，不自动换备选；需新依赖安装先报告，不污染gs_env/生产。
- **验收/停止**：最小文件、来源/身份与预算可复核；准备≤1工作日。下载超30min可保留partial交阻断，不重复全量下载；许可/访问/存储不成立则止下载与GPU。

### D1-1 单前相机、源时间与GT链CPU门

- **目标/输入**：按[传感器说明](https://github.com/ori-drs/oxford_spires_dataset/wiki/Sensors)预期Hesai QT64 10Hz、IMU400Hz、三彩色鱼眼20Hz；实际bag字段优先，核PointCloud2逐点时间/单位、debayered/color话题差异，仅读一个前相机。
- **方法/预期**：用官方鱼眼标定确定性去畸变至320×240虚拟针孔，初值HFOV90°、fx=fy=160、cx=159.5/cy=119.5，输出有效域mask；不沿D01 K，不直接把鱼眼喂针孔。依据[GT定义/base原点](https://github.com/ori-drs/oxford_spires_dataset/wiki/Ground-Truth)及sensor.yaml有方向组合base→IMU链，不在GT轨迹拟外参。
- **输出/验收/停止**：`calibration_contract.json`、9图contactsheet、静态射线/SE(3)正逆/中心边缘点夹具，投影≤.5px；可辨场景/畸变与有效域实看。时间/单位/投影模型/外参链不能证明则停GPU、交具体缺口。

### D1-2 因果前端派生→单臂TB1迁移→独立fixed40评测

- **目标/输入**：复用成熟CROSS-C1派生、训练和离线评测入口，不改巨型train_slam嵌评测；CPU门过后同一审批直通，只有数据/标定/必要接入适配改变。
- **CPU方法/预算**：预冻结源窗；单次无RViz/私有master因果前端，源140s、真实1臂wall≤210s。复用R0源状态旁路，保留生产odom/TF；raw或有效派生不足140s时预记T_valid，训练完成水位同步T_valid−.5s，实际源窗另报。
- **冻结/隔离**：因果前端运行前落本阶段协议/源码补丁/输入/命令；GPU开始前补齐固定40留出manifest。所有test身份不入优化/初始化/回放/颜色初始化，Architect闭合源颜色provenance与输入排除；GT仅离线测量。逐行及时日志，收尾异常保留已测结果，不搭新守护平台。
- **GPU方法/预算**：seed1，1次在线训练attempt（source140/ready160/hard170s）+1次独立fixed40评测（≤60s），预登记最多2个可触CUDA进程、累计≤230s，各阶段单次计时。TB1训练/准入/SH/S1/Latest-K4/回放全不变，不混入新法向/损失/曝光/源滤扫参。两阶段是一个训练臂及独立测量，不称单GPU进程/会话。
- **输出/预期**：`runs/` checkpoint与阶段时钟/尝试账，`eval/` fixed40逐图PSNR/SSIM/LPIPS、GT覆盖与无尺度ATE（独立外参链确认时）、完成events/实际源窗/停止水位/延迟/内存；报告为派生流在线后端模式，不宣称原始流前后端并行全流程实时性。
- **验收/停止**：6GB硬件约束，OOM即止；每阶段触CUDA后失败不自动重跑该阶段，不降分辨率/换窗补通过。仅CPU/import前置错误按既有≤3零状态规则修，完成render后崩溃不得算零状态。单seed仅接入验证，不抵未来多seed或动态泛化。

### D1-3 两项独立CPU收口（可与数据准备并行）

- **M3DGR官方benchmark，≤30min**：核[官方evo协议](https://github.com/sjtuyinjie/M3DGR#6-evaluation)及当前工具匹配/对齐默认，先冻结，再仅用已有R0源轨迹做1次单列benchmark_APE，保留同点IMU精度未证；不扫容差/τ、不重放、不拟合标定、不覆盖R0或旧P2。写 `protocol.json` 的独立M3DGR条目及 `eval/m3dgr_benchmark_ape.json`；缺协议/匹配证据即交阻断，不反复试参数。
- **外部候选选型，Architect≤90min**：首查[GS-LIVM](https://github.com/xieyuser/GS-LIVM)接口/依赖/heldout能力；[CMake](https://github.com/xieyuser/GS-LIVM/blob/main/CMakeLists.txt)列ROS/PCL/Ceres/Sophus/TBB/CUDA/Torch，未见Gaussian-LIC式TensorRT/SPNet构建项，较低移植负担仅待验证假设、不保证6GB能跑。不安装/编译/启动/GPU，不无限盘点Gaussian-LIC；输出 `docs/arch/external_online_selection.md`：一个推荐+最短下一smoke预算，正式外部完整系统对比仍未完成。

### D1-4 合并独审、交付与结案界限

- **输出**：统一 `output/cross_dataset/oxford_spires/{input_manifest.json,calibration_contract.json,protocol.json,runs/,eval/}`、`docs/graduation/cross_d1_report.md`、上述两份架构文档。CPU门与GPU结果合并一次独立Gemini四项审查：输入/物理接口、数值复算、heldout隔离、预算/尝试与结论；角色失败如实替代，不重审TB1已过部分。
- **验收/预期**：源段/单位/标定/GT链/heldout/前置协议有效，两个GPU阶段各单次且产物完整，得到可复核跨数据集质量/定位/资源读数，即接入验证完成；不以未预注册dB提升或5cm强判实验成败，不把接入通过当研究命题全过。真实输入缺口可在CPU停止并交负向/阻断报告，不虚构结果。
- **边界/停止**：低纹理、rolling shutter、去畸变边缘、时钟漂移、运动物体、IMU/GT原点与采样间隙均须保留反例和覆盖；不补窗/调参。独审后Planner+Sonnet+独立Gemini独立头脑风暴，整合下轮待审；本稿先停于用户审核，不下载或派Coder。

## 修订前R0结案摘要（原文）

## 7. AUDIT-18 / R0：受限结案（2026-11-12 UTC）

[完整原合同](plan_history_audit18_r0_close_20261112.md)已无损归档。[执行报告](../../../docs/graduation/audit18_report.md)、[返修响应](../../../docs/graduation/audit18_repair_response.md)、[Codex独审定点关闭](../../../docs/graduation/audit18_review_codex.md#定点关闭2026-11-12-06130614-utc)为有效证据：文书与sim_time字段返修已关闭，原实验不改为全PASS。

- R0-T：单次有状态CPU回放，2800总/2798窗内/2793匹配，重复/冲突/非单调0；注册同点正式ATE仍NA，异原点SE(3)诊断RMSE .145756939m；旧P2不回填。
- R0-F：第二次有效测量120次，事件266.4668FPS/同步host262.6051FPS（320×240、305129点、SH3）；触CUDA2次=有效1+测后失败1，另pre-CUDA失败2。原“一次GPU会话”协议**FAIL**；protocol事后重建、前置冻结/测试时序未证、扩展流覆盖/并行负载unknown；1934MiB仅3样本下界，不外推全流程速度或真峰值。
- R0-P：27.3来源UNRESOLVED；原文PC RTX3060不证明本Laptop，8GB不证明原实验不可能。R0-B：Gaussian-LIC NOT READY，6GB未知，关补全不绕过构造；[就绪性](../../../docs/graduation/external_online_readiness.md)。
- 实际Coder DS Free→GLM Free（429）→Go DS4.1 Flash；实际独审Codex，Gemini420s超时无裁定。猜想[Gemini](../../../docs/graduation/audit18_hypotheses_gemini.md)与[Codex独立备选](../../../docs/graduation/audit18_hypotheses_codex_alternative.md)有效；Sonnet180s+90s超时无稿。无待执行本轮实验，R1暂停未执行。

**整合取舍**：[Planner整合](../../../docs/graduation/audit18_planner_synthesis.md)采纳独立GT原点核查、外部baseline CPU选型及跨数据集验证；不采纳评估轨迹拟外参后证明5cm、唯一误差原因、266FPS推全流程瓶颈、模拟backward新GPU或500行/4.5GB淘汰门。

官方[README评测](https://github.com/sjtuyinjie/M3DGR#6-evaluation)确实建议RTK/Mocap直接 `evo_ape tum GTDynamic01.txt Dynamic01.txt -ap`；[协作者答复](https://github.com/sjtuyinjie/M3DGR/issues/38)称任意输出坐标系可对齐、影响较小，但UGV→IMU追问未见回复；[官方标定](https://github.com/sjtuyinjie/M3DGR/blob/main/calibration.md)未给marker→IMU数值。因此区分官方benchmark对齐APE与同点IMU厘米精度：未知杠杆臂不禁止所有benchmark评价，经验意见也不是5cm严格界；§8拟另报benchmark_APE，不改本轮NA或诊断，不再向用户追索其没有的外参。


## 修订前背景与历史摘要（原文）

# 2DGS—FAST-LIVO2 毕业计划

**当前状态**：§7 AUDIT-18 / R0受限结案，文书及sim_time定点返修关闭，原R0-F单会话协议FAIL保留；无待执行本轮实验。§8 CROSS-D1为下一轮待用户审核稿，未下载、未执行；GRAD-R1暂停未执行。

## 项目背景：研究交付与原数值目标

以FAST-LIVO2图像/位姿/配准云驱动在线2DGS，在RTX3060 Laptop 6GB重建静态表面与外观，研究异构增量建图、法向初始化和动态保护；含运动物体、遮挡、稀疏激光，不含动态光照。

### 第一层：研究交付必需

| 交付 | 完成标准/当前缺口 |
|---|---|
| 可运行系统 | 同机前后端因果接入、可恢复地图/checkpoint、可复现代码环境；输入/合法帧处理/丢帧原因/队列/延迟/显存/停止水位可查。已有在线运行，服务追溯未全核。 |
| 三项研究回答 | 问题/方法/对照/有效测量/结论齐备，正负均可回答，缺证记未测。法向早期已过复用；几何改善/双地图/反馈收益未证，须收窄论文主张或确认范围，不写成已实现。 |
| 主表与公平对照 | 已核≥3seed均值±SD，冻结输入/留出、统一指标并保留失败/负值；至少一个公平外部在线完整系统，或用户/导师明确批准替代。P3协议未全核，外部在线缺失，离线3DGS不替代。 |
| 论文与证据 | 源码/配置身份/逐图事件/消融可视化/独审及完整论文对应主张，影响结论的独审阻断关闭；仍有未完成责任。 |

全部满足才称研究交付完成。用户要求后续用M3DGR外数据；D01/02仅同集迁移，取消仅此替代全部外部数据的提议。自采及研究内容替代仍须范围确认；封板/NA不抵目标通过。

### 第二层：开题数值逐项对账

Planner已核原件 `/media/zcyf/新加卷/Download/2024264666_LWXTBG.docx`：质量写优于SplaTAM等且超过30dB、SSIM0.9。前文Replica引用不能把30判为仅示例或把0.9归到Replica。原目标逐项报达到/未达/未测，不自动作为D01研究交付的全部硬门。

| 原目标 | 当前口径/状态 |
|---|---|
| 定位建图全流程≥30FPS | 未测；D01约20Hz输入不能验证每秒30张新输入全流程。 |
| PSNR>30dB、SSIM>0.9、优于外部方法 | TB1全图17.862dB，绝对门未达；同fixed40/硬件/预算下PSNR/SSIM不低外部在线的相对命题待验证，负值如实报，原目标处置另确认。 |
| ATE<.05m、优于FAST-LIVO2 | 旧P2/R0注册同点门NA；诊断不等于同点精度、反馈收益未测，§8拟另列官方benchmark_APE，不回填。 |
| 初步27.3dB/30000次/8GB | 来源UNRESOLVED，PC RTX3060非已确认本Laptop；不能据8GB否定原实验。 |

速度分别报render-only FPS（≥30只渲染子目标）、约20Hz输入服务（合法处理/丢帧/队列/延迟，不要求全帧训练）、optimizer events/s（唯一完成事件/首末跨度，仅描述）。21+dB仅文献背景，离线单配置非质量上限。

用户确认CCF-B/专利不影响毕业，不跟踪、不调研、不作验收；原表述仅历史保留。[前版验收/R1](plan_history_audit18_preexecution_20261111.md)已归档，128MiB/TTL/基线/标签等合同未简化，R1暂停未执行。

**历史入口**：[R0原合同、结案前全文与更早索引](plan_history_audit18_r0_close_20261112.md)。历史报告与独审仍为原裁定来源。

## 0. 纪律

- Planner 决策/派发/验收，不写代码；Doc Editor Antigravity Gemini 3.8 Flash，机械录入，不改参数/裁定，不设计/编码/派代理；Reviewer 独立 Gemini，只审本轮，不改产物/门槛/下轮；Architect Codex GPT 6.1 Terra，维护 `docs/arch/` 接口、不改科学参数/冻结实现；Coder 实现/CPU/GPU/报告，顺位 DS v4.1 Flash Free → GLM 5.3 Flash Free → Go DS v4.1 Flash → 付费 DS。
- **闭环**：计划→Coder→独审→一次返修/定点关闭→猜想主Planner+Sonnet+独立Gemini并行（互不预读，失败按真实身份记录替代或缺席，不恢复网页端）→取舍→Doc Editor 下一轮初稿→必要用户审批。有运行中代理不得以“已启动”收尾。
- **断流/失败**：先查原 session/产物再续接；一次有限重试后按实际替代或标缺席，不伪造意见。零优化启动失败记 `launch_failure`，最多 3 次不占 attempt，第 3 次停；修复后 CPU 复验重冻结；已有/无法确认零优化失败占 attempt 不重跑。EXT-G1 OOM 例外仅历史。
- **失败总账**：P3 为 2 次已证零优化启动失败 + 6 成功臂 = 8 次训练启动；seed0_tb1 另有 3 次 primary、2 次 strict 评测失败重试。缺日志记 unknown，不重跑、不伪造。
- **交接**：读开头目标与§0/§2/§6/§7/§8；R0受限结案，CROSS-D1待审未执行，R1暂停未执行；目录拟定，不排日期。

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
- 封板禁令针对调参与重跑；P0–P3见§6，R0见§7；下一轮仅§8待审，不自动开训练、下载、地图OFF/ON、外部完整基线或精修。

## 5. 阶段总览

0–4结论见报告/独审及§4；P0–P3见§6；R0受限结案见§7；CROSS-D1待审见§8，R1暂停。

## 6. P0–P3 结果与未完成责任

- P0 `passed（含勘误）`、P0-G `passed_with_gap`；EXT-G1 30000名义/29999实际更新，独立几何参考缺失。
- P1实现偏离，原工程/科学未验收；P2为111冲突组、缺source↔pose映射，正式NA。
- P3 `completed_limited_repeatability`：B11−TB1 full −.701090±.021159、strict −.036749±.006435、out −1.196538±.076743；TB1约28/B11约19.3 events/s。改进包配置差支持，不是单因素或全隔离通过，未核点数比例不新增。
- 失败/GPU活动、入口等价、源码输入冻结、ready/cutoff追溯未全核，unknown不重跑补证。既有独审实际Codex，Gemini未裁定；文书关闭不抵算法验收。
- [完整原摘要/历史入口](plan_history_audit18_r0_close_20261112.md#结案前背景与结果摘要原文)、[报告](../../../docs/graduation/execution_report.md)、[独审](../../../docs/graduation/execution_review_codex.md)。

## 7. AUDIT-18 / R0：受限结案（2026-11-12 UTC）

[完整原合同](plan_history_audit18_r0_close_20261112.md)已无损归档。[执行报告](../../../docs/graduation/audit18_report.md)、[返修响应](../../../docs/graduation/audit18_repair_response.md)、[Codex独审定点关闭](../../../docs/graduation/audit18_review_codex.md#定点关闭2026-11-12-06130614-utc)为有效证据：文书与sim_time字段返修已关闭，原实验不改为全PASS。

- R0-T：单次有状态CPU回放，2800总/2798窗内/2793匹配，重复/冲突/非单调0；注册同点正式ATE仍NA，异原点SE(3)诊断RMSE .145756939m；旧P2不回填。
- R0-F：第二次有效测量120次，事件266.4668FPS/同步host262.6051FPS（320×240、305129点、SH3）；触CUDA2次=有效1+测后失败1，另pre-CUDA失败2。原“一次GPU会话”协议**FAIL**；protocol事后重建、前置冻结/测试时序未证、扩展流覆盖/并行负载unknown；1934MiB仅3样本下界，不外推全流程速度或真峰值。
- R0-P：27.3来源UNRESOLVED；原文PC RTX3060不证明本Laptop，8GB不证明原实验不可能。R0-B：Gaussian-LIC NOT READY，6GB未知，关补全不绕过构造；[就绪性](../../../docs/graduation/external_online_readiness.md)。
- 实际Coder DS Free→GLM Free（429）→Go DS4.1 Flash；实际独审Codex，Gemini420s超时无裁定。猜想[Gemini](../../../docs/graduation/audit18_hypotheses_gemini.md)与[Codex独立备选](../../../docs/graduation/audit18_hypotheses_codex_alternative.md)有效；Sonnet180s+90s超时无稿。无待执行本轮实验，R1暂停未执行。

**整合取舍**：[Planner整合](../../../docs/graduation/audit18_planner_synthesis.md)采纳独立GT原点核查、外部baseline CPU选型及跨数据集验证；不采纳评估轨迹拟外参后证明5cm、唯一误差原因、266FPS推全流程瓶颈、模拟backward新GPU或500行/4.5GB淘汰门。

官方[README评测](https://github.com/sjtuyinjie/M3DGR#6-evaluation)确实建议RTK/Mocap直接 `evo_ape tum GTDynamic01.txt Dynamic01.txt -ap`；[协作者答复](https://github.com/sjtuyinjie/M3DGR/issues/38)称任意输出坐标系可对齐、影响较小，但UGV→IMU追问未见回复；[官方标定](https://github.com/sjtuyinjie/M3DGR/blob/main/calibration.md)未给marker→IMU数值。因此区分官方benchmark对齐APE与同点IMU厘米精度：未知杠杆臂不禁止所有benchmark评价，经验意见也不是5cm严格界；§8拟另报benchmark_APE，不改本轮NA或诊断，不再向用户追索其没有的外参。

