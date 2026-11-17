# 论文结论与证据账本

## 1. 用途与维护规则

本文档持续汇总未来论文可用的结论、数据、负结果、被证伪假设、工程评测基础设施和图表素材。它不是实验日志，也不因实现已存在而确认算法有效。每个阶段或支线完成、被否决或收口后，执行 agent 必须将已完成部分的结论、核心指标、产物路径与适用边界整理入本文档，并在 `plan.md` 中仅保留简短摘要，防止重复工作与上下文膨胀；Planner 根据 `plan.md` 验收后调整证据等级。

证据等级固定为：

- **P（Planner 已验收）**：可用于论文的方法背景、系统事实或实验结果，但仍须保留适用范围。
- **R（待评审 / 工程与诊断实测已交付）**：已有实现、测试或在线实测产物，可作为系统分析、消融或工程归因支撑（含干净负结果与中性结果），但尚未构成主表通过的主方法结论，或受限于单 bag/单对/离线口径。
- **H（历史参考，需重验）**：旧实验存在配置、划分或元数据问题，只能形成待验证假设。
- **U（未验证）**：没有足够数据，不得写成项目贡献或实验结论。

新增数值必须同时记录实验 ID、数据切片、seed、硬件、命令或配置、原始产物路径和失败样本。不同切片、分辨率、seed 或硬件的数据不得直接横向比较。

## 2. 论文范围与当前主张边界

目标系统订阅 FAST-LIVO2 的 RGB、世界系当前帧配准点云和位姿，在线训练静态 2DGS 地图；利用低计算量的时空证据产生动态体素，保护 GS 地图，并探索同步删除 FAST-LIVO2 的 LIO `voxel_map_` 与 VIO `feat_map`/关联 feature 中的历史动态内容。

当前实验只支持 M3DGR `Dynamic01.bag` 中**持续移动物体**这一范围。以下主张均为 **U**（或已证实为负结果/无稳定收益）：
- 暂静后复动目标可被可靠删除（**U**）；
- 跨数据集泛化（**U**）；
- 历史地图同步删除对前端 ATE 或静态地图产生稳定净收益（**R-负/未证实**：工程链路在 `SVC-A1` 至 `B2-R8` 已打通且耗时/安全受控，但在 `Dynamic01` 30 s 固定评分区域上 `ΔR=+6`、ATE 无显著差异，28/30 残留格为上游 D5 从未确认，收益未证实，该支线已于 §16 收口）；
- RTX 3060 6 GB 上完整在线系统达到 30 FPS（**P-负结果**：真实在线闭环 E-S6 为 14.1/14.4 Hz，经 O2b/G4 精确向量化去重优化后约 17.1–21.5 Hz，受限于 2DGS 前后向 GPU 算力与 6 GB 显存下同机负载，未达 30 FPS；B11 也**没有**解锁该结论）。

作为工程背景（**不是上述 U 主张**）：阶段 6 后端存在可复现的高速工作基线（**P（工程工作基线选择；不是算法质量/实时性结论）**：Planner 在 Haiku 四项通过后选择 B11 = B10 快配置 + K32 历史回放 p=0.3；在 `Dynamic01` 前 140 s、RTX 3060 6 GB、两 seed 上相对 B8 OFF 的 W 内有效吞吐为 **+50.53%/+50.44%**，fixed40 PSNR 为 **+0.316712/+0.975696**，末段98 PSNR 为 **−0.307766/+0.298224**；仅 seed1 fixed40 PSNR/SSIM 超正门，末段每帧更新下降是真实代价。生产默认不改，B10 保留为回放关备选/历史对照；详见 §21）。

## 3. 已验收的阶段 0 证据（P）

| ID | 等级 | 可支持的结论与数据 | 适用范围与限制 | 原始证据 |
|---|---|---|---|---|
| E0-01 | P | 原始 `Dynamic01.bag` 时长约 175.16 s；`run_002` 含 526 个 keyframe、1667 个 pointcloud，序列约 174.2 s；修复点云截断后 `run_003` 跨度 174.82 s（530 帧，去重后 527 帧） | 单个公共数据集；replay 是系统衍生产物，不是独立数据集 | `docs/dataset_registry.md`、`docs/stage1/manifest_dedup_finding.md` |
| E0-02 | P | 单次稳定窗口中派生话题约为 RGB 20 Hz、pose 20 Hz、cloud 40 Hz；样本数分别为 3466、3467、6933 | dirty FAST-LIVO2 commit `b145cbdd581...` 的一次运行；不是原始传感器频率 | `docs/stage0/dynamic01_runtime_topics.json` |
| E0-03 | P | RGB-pose header 最近邻差 median 8.98 ms、P95 27.24 ms；RGB-cloud median 0.027 ms、P95 0.0448 ms | FAST-LIVO2 用发布时间重写 header；只能说明派生消息发布时间关系，不能证明源观测同步 | 同 E0-02 |
| E0-04 | P | cloud 空帧 78/6933，约 1.125%；同一话题交替出现 LIO-only 8 字段和 VIO-processed 7 字段 schema | 仅当前本地 FAST-LIVO2 修改版本；后续解析必须兼容两种 schema | 同 E0-02、`docs/system_contract.md` §7 |
| E0-05 | P | 526 帧运行内参投影检查通过，最大数值误差约 `4e-12 px`；FAST-LIVO2 `Rcl/Pcl` 数值交叉核对一致 | 证明实现内部的数值与方向约定闭合，不是独立物理标定精度证明 | `docs/stage0/calibration_closure.json` |
| E0-06 | P | 12 个确定性候选中 kf 45/155/232/342 通过 saved-depth 与重新投影 depth 交叉比较；overlap 分别为 703/1121/1473/838 px，median residual 约 `0.086-0.197 um` | 两张 depth 共享 pose、内参和软件假设；只支持软件闭环一致性。7 个候选 overlap<50、1 个缺 depth 被排除 | 同 E0-05、`review.md` §G |
| E0-07 | P | `run_002` 中 404/526 帧满足 `dt<0.3 s`，122 帧被排除（后段点云流在 143.79 s 截断）；`run_003` 修复录制链路后 100% 满足 `dt<=0.3 s` | `run_002` 后段不可用；正式静态与滑窗基线统一使用 `run_003` | `docs/dataset_registry.md`、`docs/stage0/s0_full_protocol_history.md` |

## 4. 候选实验切片与数据集登记

| 切片 | 等级 | 范围与已知数据 | 适用状态与边界 |
|---|---|---|---|
| S-01 (`kf50-149`) | P（否定静态语义） | 100 帧，约 30 s；100% `dt<0.3 s` | 用户逐帧视觉审计确认 W1/W2/W3 均含 `dynamic` 帧，**不合格作为纯静态基线**（`output/S1_1_static_baseline/s01_visual_audit.csv`） |
| W-A (`kf374-405`) | P（近重复排除） | 32 帧视觉静止段 | Split geometry audit 发现 kf389 最近邻平移仅 `0.0448 m < 0.05 m` 门槛，**近重复排除** |
| W-C (`run_003 kf201-232`) | P（合格静态窗口） | 32 帧（28 train + 4 held-out，`test_every=8`） | 视觉+LiDAR+几何去重三重门控通过，用于 S1.1-R2 与 S2.1 |
| W-D (`run_003 kf440-471`) | P（合格静态窗口） | 32 帧（28 train + 4 held-out，`test_every=8`） | 视觉+LiDAR+几何去重三重门控通过，用于 S1.1-R2 与 S2.1 |
| D-01 (`kf150-299`) | P（动态切片） | 150 帧，约 49 s；每 10 帧抽 15 帧代表帧（9 dynamic + 6 static） | 用户确认 9 帧含持续运动人物 LabelMe 框，用于阶段 3/4/5 离线评估 |
| R3 校准集 / 验收集 | R（在线流式评测包） | `r3q0_ctl001` 导出：21 帧 calibration pilot + 40 帧 acceptance pack（零重叠） | 用户手工完成 LabelMe 动态人物多边形标注，用于 E-S6-R3 动态/静态像素分层评测（`docs/stage6/s6_r3q1_acceptance_pack/`） |

`run_001` 点云时间戳全零，禁止用于时序、深度门控或动态体素结论。

## 5. 已验收前置与历史参考结果

### 5.1 S1-preflight / S1-preflight-R1（P，2026-08-17）

commit `fecbbfe` 的配置落盘修复、CPU 测试和 `output/S1_preflight_cfgcheck/slam_cfg.json` 已由 Reviewer 核对：记录值为 M3DGR 607.8 系标定经一次 0.5 缩放后的 `fx/fy ≈ 303.9`，输入为 `320×240`，未出现旧 `458.654` 系值。正向检查真实经过 `train_slam.py` offline replay 配置和 5 个 Camera 构造，Camera、calibration record、`slam_cfg.json` 顶层和嵌套 renderer 内参四方一致；空切片负向检查退出 1，CPU 回归通过。原始产物：`output/S1_preflight_r1/s1_r1_report.json`、`output/S1_preflight_r1_neg/s1_r1_report.json`、完整归档 `docs/stage0/s0_full_protocol_history.md`。

### 5.2 旧 REV baseline（H）与历史负结果假设（H）

- `output/REV_BL01_baseline` 的 `slam_cfg.json` 错记 EuRoC 系内参且存在历史划分问题，只能作历史参考（详见 `docs/stage0/rev_baseline_errata.md`）。
- 历史开发观察（单帧 2D residual 自我失效、加长窗口加重 ghost、全局增量受漂移与厚壳限制）仅作为设计背景（H），以阶段 1–6 的受控实验结论为准。

## 6. 论文实验矩阵与总结状态

| 论文问题 | 最低对照与指标 | 当前状态与核心结论 |
|---|---|---|
| 小静态窗口能否稳定训练？ | 多个小窗口；PSNR/SSIM/LPIPS、Gaussian 数、显存、迭代延迟、失败帧 | **已关闭（S1.1-R2 通过，P，2026-08-31）**：W-C（20.24 dB，极差 0.121 dB）与 W-D（17.21 dB，极差 0.221 dB）多 seed 可复现；iter600 退化归因于首轮 `densify_and_prune`；同刻点云泄漏影响 ≤0.14 dB（详见 §8） |
| 增量滑窗是否优于静态窗口？ | 相同切片/seed/预算；质量曲线、摄取尖峰、帧进出时尺度稳定性 | **已关闭（S2.1 通过，P，2026-08-31）**：离线渐进填充+点云冻结下，W-C/W-D 均值回退仅 −0.134/−0.123 dB（≤0.15 dB），无同集合 >2 dB 负向尖峰（详见 §9） |
| 动态候选漏斗是否有效？ | 关闭/2D residual/depth 门控/深度补全/语义先验；人工 mask P/R、覆盖率、静态误伤 | **已关闭（阶段 3 通过，P，2026-09-06）**：稀疏 LiDAR 覆盖率仅 ~1.1% 锁死 depth 门控 R=0.005（S3.2/3.3 失败）；选项 (b) LRRU 零样本稠密深度因边缘平滑外扩导致全图门控 FP 激增（E-B1/分支 D 失败关闭）；**选项 (a) YOLOv8 + residual AND（E-A1 d5）通过**：2D P=0.6538 / R=0.8139 / F1=0.7251，静态 FP −96%，voxel P=0.1611 首破 0.15；"静止人被 residual 自然滤除"假设被证伪（详见 §10） |
| 时序体素是否抑制 ghost？ | 无时序/多次命中/5 s TTL 门控；体素 P/R、ghost 指标、时延、更新率 | **已关闭（阶段 4 无结论关闭，R-负，2026-09-09）**：原 E-T4 静态纹理重复触发导致体素 P=0.0923 < 2D 0.132（H1 证伪）；E-T4-R2 证明稀疏 LiDAR（0.98%）在 `0.1 m / min_hits=3` 下 high_hit=0（种子饥饿）；E-T4-R3 因 B 臂末帧 `high_hit=546 < 1000` 及评估窗口不对称判无结论，阶段 4 永久关闭（详见 §11） |
| GS 保护策略哪种更稳？ | 无保护/loss mask/软衰减/硬删；静态质量、ghost 指标、可恢复性 | **已通过（阶段 5 E-B2 有条件通过，P，2026-09-15）**：Arm-1（loss-mask）在 GT 静态区 +0.149 dB、未触静态区 +0.336 dB、held-out nonmask +0.059 dB，人工盲评 ghost 改善 14 vs 4（78% vs 22%）；Arm-2（软衰减 −2.50 dB）与 Arm-3（硬删 −4.39 dB）因误伤静态几何导致全局退化失败（详见 §12） |
| 前端过滤与历史删除是否改善系统？ | 同 bag 重复 A/B；ATE、空场残余动态占据 R、静态覆盖、前端耗时 | **已收口（SVC/B2 支线关闭，R，2026-10-29）**：独立点云动态检测器 D5（p95 87.5 ms，≤100 ms 达 96.1%）+ LIO/VIO 保守清理 + 6.0 s warm-up + CPU 确定性回放链路全部打通，前端耗时与 ATE（0.1491→0.1478 m）无退化；但在固定 181 空场格上首对 `ΔR=+6`（OFF=24, ON=30），28/30 残留格为 D5 从未确认，地图净收益未证实（详见 §16） |
| 是否满足实时部署与在线流式训练？ | RTX 3060 6 GB；主循环 FPS、耗时分解、在线动态质量、评测基础设施 | **阶段 6 H6 正式判定未通过（P-负，2026-09-17），后续 E-S6-R2/R3 速度与质量归因已完成（R，2026-10-22）**：E-S6 实测 14.1/14.4 Hz < 30 FPS；O2b 锁外去重提至 17.1–17.2 Hz；G2/G4 `--exact-vectorized-dedup` 迭代耗时 −23%~−24%、wall90 ΔPSNR +0.776 dB；修复 `opacity_reset_value`（0.01→0.1）消除 iter3100 76.5% 误剪枝崩盘（+6.24 dB 恢复）；建立 TMR 流式评测与 KF-STOP 收尾门控（详见 §13–§15）。**B8–B11 后端支线未改变 H6 结论。** |
| 在线 2DGS 后端能否形成可复现的高速工作基线？ | 同 bag/同 seed 的 OFF/ON；W 内有效 iter/s、fixed40/末段98 终点质量、规模/显存 | **已收口（B11 被 Planner 选为阶段 6 后端最终高速工作基线，P-工程，2026-11-04）**：vs B8 OFF 速度 +50.53%/+50.44%；fixed40 PSNR +0.316712/+0.975696（仅 seed1 PSNR/SSIM 超正门）；末段98 PSNR −0.307766/+0.298224；端点 167,521/150,234，显存 2791/2717 MiB。末段19帧每帧更新 14.316/13.947（B10 19.526），是回放替换原路径预算的真实代价。生产默认不改，B10 保留为回放关备选；详见 §21 |

## 7. 更新记录

| 日期 | 阶段 / 支线 | 更新摘要 | 状态 |
|---|---|---|---|
| 2026-08-16 ~ 08-17 | S0.1–S0.3 / S1-preflight-R1 | 建立证据账本；完成阶段 0 话题/标定/时间门控核查；修复 `slam_cfg.json` 内参落盘并通过正负向集成回归 | **P**（见 §3–§5） |
| 2026-08-31 | 阶段 1（S1.1-R2） | 修复 `run_003` 点云截断与 manifest 去重；W-C（3 seed 极差 0.121 dB）与 W-D（5 seed 极差 0.221 dB）通过；T6 定位 iter600 densify 退化；T7 量化同刻点云泄漏 ≤0.14 dB；T8/T9 修复离线 `Scene` 与 `extend_xyz` 优化器状态 | **P**（阶段 1 通过，见 §8） |
| 2026-08-31 | 阶段 2（S2.1 方案 A） | 渐进滑窗填充+点云冻结下，W-C/W-D 相比静态快照回退仅 −0.134/−0.123 dB（≤0.15 dB），无摄取尖峰 | **P**（阶段 2 通过，见 §9） |
| 2026-09-01 ~ 09-06 | 阶段 3（S3.1–3.3 / R-B / E-B1 / 分支 D / R-A1 / E-A1） | S3.2/3.3 因稀疏 LiDAR 1.1% 覆盖率失败；选项 (b) LRRU 稠密深度在 E-B1（P=0.180）与分支 D（8 配置网格，最优 d3_t10 P=0.238，edge P≈0.04）未通过并关闭；选项 (a) YOLOv8+residual AND 在 E-A1 通过（2D P=0.6538/R=0.8139，voxel P=0.1611，静态 FP −96%），证伪"静止人自然滤除"假设 | **P**（阶段 3 通过，见 §10） |
| 2026-09-01 ~ 09-09 | 阶段 4（E-T4 / E-T4-R2 / E-T4-R3） | 原 E-T4（residual 种子）体素 P=0.0923 证伪无语义下时序过滤假设；E-T4-R2 揭示稀疏 LiDAR 种子饥饿（high_hit=0）；E-T4-R3 因末帧 high_hit=546<1000 及评估口径不对称判无结论，阶段 4 永久关闭 | **R-负/无结论**（阶段 4 关闭，见 §11） |
| 2026-09-15 | 阶段 5（E-B2） | 四臂对照：Arm-1（loss-mask）在 GT 静态 +0.149 dB、未触静态 +0.336 dB、人工盲评 14 vs 4 改善，有条件通过；Arm-2（软衰减 −2.50 dB）与 Arm-3（硬删 −4.39 dB）失败 | **P（有条件）**（阶段 5 通过，见 §12） |
| 2026-09-17 ~ 09-23 | 阶段 6（E-S6）及诊断 T-S6-5/6/7 | 真实在线闭环两次独立 run 主循环 14.1/14.4 Hz < 30 FPS，H6 判定未通过；T-S6-5/6/7 隔离与细分计时定位瓶颈在 `render`（~40 ms）与 `other`（~26 ms，含锁等待与同步），而非 FAST-LIVO2 同机竞争 | **P-负 / R**（阶段 6 未通过关闭，见 §13） |
| 2026-09-23 ~ 09-30 | E-S6-R2（路径 2：18 FPS 工程优化与耗时归因） | Task-O1/O2a 定位 `gaussians_lock` 争用（29 ms/iter，78.6% 在 `copy_dedup`）；Task-O2b Arm D（锁外去重+epoch 复核）将吞吐从 13.9 提至 17.1–17.2 Hz（锁等待 30→0 ms）；Task-O3/O4/O4b CUDA Event 定位 `backward` GPU 12.6 ms 与 `prep_zeros_alloc_ms` 尾部阻塞（p90 27 ms） | **R**（见 §14） |
| 2026-10-05 ~ 10-22 | E-S6-R3（双轴协议、训练质量修复与 TMR 流式评测） | 文献三级对标；Q0 揭示在线三键不可复现并落地 W-1~W-4；Q1/Q1-R 定位 `exclude` 空操作、iter1000 覆盖缺口及 M-detector 5.80% 低召回（降为附录）；Task-S1（MaskedAdam 速度中性）、Task-P1（位姿链缺 `T_li` 0.051 m 标定闭合，PSNR 无显著差异）、Task-G2/G4（`--exact-vectorized-dedup` 提速 ~24% 且 wall90 +0.776 dB）；T-OR/T-M3 修复 `opacity_reset_value`（0.01→0.1）消除 iter3100 崩盘（+6.24 dB）；完成 TMR R0–R4/PF0–PF1/M1–M2V、SCALE-D/V、DEPTH-D、N5-R、KF-D/E/PAIR-LIVE/KF-OBS/KF-STOP | **R**（见 §15） |
| 2026-10-23 ~ 10-29 | 动态体素服务与 FAST-LIVO2 历史地图清理支线（SVC / B2） | SVC-1~2/F1~F3/R1~R2 揭示训练相机路径复用导致时效仅 1.8%（6/337）；SVC-D1~D5 拆出独立点云动态检测器 D5（p50 58 ms / p95 87.5 ms，≤100 ms 达 96.1%）；SVC-A1/B1/B2-L/M/M3/R/R3~R8 完成 LIO/VIO 保守清理、6.0 s warm-up、CPU 确定性回放与 181 空场格评测（首对 `ΔR=+6`，28/30 格未确认），工程链路打通但收益未证实，支线正式收口 | **R**（支线已收口，见 §16） |
| 2026-10-29 | `plan.md` 与 `paper_evidence.md` 结构化整理 | 将 `plan.md` 中阶段 0–5 及阶段 6 已完成支线（§6–§7、§9、§11、§12.1–§12.8.34）完整归档并整理入本文档 §8–§16，`plan.md` 压缩为精简摘要与当前待推进主线（§12.8.35 `GS-Q1`） | 文档结构整理，不改变任何既有实验证据等级 |
| 2026-11-04 | B11 后端高速工作基线收口（S4→B1→B8→B9→B10→B11） | Haiku 四项通过后，Planner 选择 B11（B10 快配置 + K32 回放 p=0.3）为阶段 6 后端最终高速工作基线；两 seed vs B8 OFF 速度 +50.53%/+50.44%，PSNR 主门均过，fixed40 方向正收益（仅 seed1 PSNR/SSIM 超正门），末段98 未获益且每帧更新下降；B10 历史严格“未晋级”裁定不改；生产默认、H6/30 FPS、阶段 7/8 均不变 | **P-工程 / R（见 §21）** |
| 2026-11-10 | EXT-G1 官方 3DGS 外部参照 | 官方 3DGS 同数据 (2429 train / 200k LiDAR / non-central cx/cy) 对齐参照；fixed40 full 20.2259 dB / bg 21.0411 dB / strict 0.69389，vs OFF-Q1 Δ+0.7844/+0.6555/+0.02268 dB，31/40 胜；18.61 min，3818 MiB；Gemini 独审 ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS，记录 29999 步与内存 mask hash 偏离；非纯表征因果，OFF-Q2 硬封板 | **P（外部参照，含偏离，见 §22）** |
| 2026-11-10 | CROSS-C1 Occlusion01 跨序列迁移 | TB-1 无调参单配置跨序列迁移；fixed40 full 27.643978 dB / full SSIM 0.837094；Reviewer 解码原 JPEG 核查确认原相机流为低纹理蓝青平滑流，排除通道错配；高分系低复杂度外观均值预测，非细节重建；异原点 ATE 14.933 cm 为代理；Gemini 独审 ACCEPT_WITH_CITATIONAL_CONSTRAINTS | **P（有条件引用，见 §23）** |

---

## 8. 阶段 1：S1.1-R2 静态局部基线产物（2026-08-31，**P 级，Planner 已验收**）

> **适用范围与口径限定**：全部数值均在 **manifest 去重修复后**（`docs/stage1/manifest_dedup_finding.md`）的 `run_003` 正确注册窗口上重跑；旧错位窗口数字备份于 `output/S1_1_static_baseline/_pre_dedupfix_backup/` 并作废。所有 held-out 指标均为**多传感器同窗辅助渲染**口径（同刻点云初始化未隔离，T7 已量化其影响 ≤0.14 dB），论文引用须注明 `LiDAR/RGB-assisted online rendering`，不得写成纯 RGB 新视角泛化。完整协议历史归档见 `docs/stage1/s1_1_full_protocol_history.md`。

### 8.1 T5 重跑 + T6a：可复现静态 baseline（正确窗口）

| 窗口 | seed 数 | held-out PSNR@1000 (dB) | 均值 (dB) | 极差 (dB) | 判定 |
|---|---|---|---|---|---|
| W-C (`kf201-232`) | 3 (`seed 0,1,2`) | 20.251 / 20.167 / 20.288 | 20.235 | **0.121** | ≤0.5 dB 可复现（通过） |
| W-D (`kf440-471`) | 5 (`seed 0,1,2,4,5`) | 17.301 / 17.227 / 17.094 / 17.107 / 17.316 | 17.209 | **0.221** | ≤0.5 dB 可复现（通过） |

- **机器可读产物**：`output/S1_1_static_baseline/summary_r2.json`、`docs/stage1/s1_1_r2_summary_20260831.md`。
- **硬件与资源**：RTX 3060 Laptop 6 GB；峰值显存 1159–1373 MiB；每迭代耗时 P50/P95 ≈ 10–11 / 14–16 ms；无 OOM/NaN/中断。

### 8.2 T6 held-out 退化归因（P）

- **现象**：W-C 与 W-D 的 held-out PSNR 均在 iter500 见峰，iter600 突降（W-C −1.5~−2.3 dB，W-D ≈ −1.2 dB），随后缓慢回升。
- **主因确认（H1）**：首轮 `densify_and_prune` 恰在 iter600 触发拓扑突变；将 `densify_until_iter=500` 关闭首轮加密后，W-C 单调上升（20.87→21.28 dB）、W-D 稳定平台（17.87→17.86 dB），跳变完全消失。
- **被排除/未证实假设**：H2（单帧异常主导）与 H3（LR/正则相位冲突）已排除；H4（初始几何不足）未获支持/无法解耦证实。
- **证据**：`docs/stage1/heldout_degradation_analysis.md`、`output/S1_1_static_baseline/t6_densify_ablation.json`。

### 8.3 T7 held-out 同刻点云泄漏量化与 T8/T9 技术债修复（P）

- **T7（同刻泄漏量化）**：对比默认同窗点云初始化与排除/中性化 held-out 邻域点云（`exclude`/`neutral`），held-out PSNR@1000 变化仅 W-C `+0.02 ~ +0.14 dB`、W-D `-0.13 ~ -0.03 dB`（`output/S1_1_static_baseline/t7_holdout_rerun.json`）。证明静态窗口 held-out 渲染对同刻点云敏感度极低（≤0.14 dB）。
- **T8（离线 `Scene` API 恢复）**：新增 `scene/offline_scene.py` 并在 `scene/__init__.py` 导出兼容的 `Scene` 类，恢复 `train.py`/`render.py`/`view.py` 传统离线链路（`scripts/test_offline_scene_api.py` PASS）。
- **T9（`extend_xyz` 优化器状态连续性修复）**：修复 `PointCloudProvider._extend()` 重建优化器导致旧高斯 `exp_avg` 清零及丢失 `use_masked_adam` 的缺陷，改为就地 append 张量状态（`scripts/test_extend_optimizer_state.py` PASS）。

---

## 9. 阶段 2：S2.1 相机滑动窗口基线（方案 A，2026-08-31，**P 级，Planner 已验收**）

> **适用范围与限制**：仅覆盖**离线 replay、渐进填充（28 训练帧 < 窗口容量 32，帧只进不出）、bootstrap 后点云全程冻结**。不外推至真实帧退出（稳态滑窗淘汰）、点云增量扩展（方案 B）、在线 ROS 或动态场景。

### 9.1 方案 A 定量结果（对比 S1.1-R2 静态快照）

| 窗口 | S1.1-R2 静态均值 | S2.1 滑窗均值 | Δ 均值 (S2.1 − S1.1) | S2.1 seed 极差 | 判定 |
|---|---|---|---|---|---|
| W-C (`kf201-232`) | 20.235 dB | 20.101 dB | **−0.134 dB** | 0.319 dB | 通过（回退 ≤0.5 dB，极差 ≤0.5 dB） |
| W-D (`kf440-471`) | 17.207 dB | 17.084 dB | **−0.123 dB** | 0.615 dB | 通过（回退 ≤0.5 dB；极差 0.5–1.0 dB 已归因） |

- **核心结论**：在相同 1000 步预算下（`--replay_ingest_every_n_iters=34`），渐进滑窗摄取相比全窗静态快照的 held-out PSNR 均值回退 ≤0.15 dB；全程无同集合 >2 dB 负向摄取尖峰；6/6 run 点云数在 iter100–500 严格恒定（W-C 64978、W-D 65095），确认点云冻结。
- **W-D seed 极差归因**：极差 0.615 dB 主因是首个 held-out 帧 `frame447` 在窗口仅 ~8 帧时过早进入测试集（单帧三 seed 极差 1.87 dB，其余三帧均 <0.7 dB）。
- **产物路径**：`output/S2_1_sliding_window/summary_s2.json`、`docs/stage2/s2_1_experiment_log.md`。

---

## 10. 阶段 3：动态候选漏斗探索与验证（2026-09-01 ~ 2026-09-06，**P 级通过 / 含 R 级负结果支线**）

> **阶段总览**：阶段 3 旨在验证"2D 宽召回 + 深度/语义门控能否在 D-01（`kf150-299`，15 帧人工标注代表帧：9 dynamic + 6 static）上提供有效 3D 动态体素种子（通过线：2D P≥0.3, R≥0.5, voxel P≥0.15）"。经历了三条技术路径的完整实证检验：
> 1. **初始稀疏 LiDAR 深度门控（S3.1–S3.3）**：因单帧 LiDAR 投影覆盖率天花板（~1.1%）导致 Recall 崩溃（0.005），**失败**；
> 2. **选项 (b) 零样本稠密深度补全（R-B → R-B-PILOT → E-B1 → 分支 D）**：覆盖率虽提至 100%，但 LRRU 在物体边缘平滑外扩，全图深度门控引入海量静态边缘假阳性（2D P 最高仅 0.238，edge P ≈ 0.04），**未通过并正式关闭**；
> 3. **选项 (a) 轻量语义检测 + 光度残差交集（R-A1-PILOT → E-A1）**：YOLOv8n 人体框（膨胀 5 px）与光度残差取交集，2D P=0.6538、R=0.8139、voxel P=0.1611，静态误报像素减少 96%，**正式通过（P 级）**。
> 完整协议历史归档见 `docs/stage3/stage3_full_protocol_history.md`。

### 10.1 路径对比总表（D-01 15 帧 pooled，iter 1000）

| 阶段 / 实验变体 | 深度 / 先验来源 | 2D Precision | 2D Recall | 2D F1 | 静态帧 FP (px) | Edge P (R1) | Voxel P | Voxel R | 判定与证据等级 |
|---|---|---|---|---|---|---|---|---|---|
| **S3.1** residual-only | 无门控（quantile=0.7） | 0.1320 | **0.8190** | 0.2280 | 251,782 | — | 0.0923 (E-T4) | 0.9999 | 基线（高召回、极低精度，**R**） |
| **S3.2** depth-only | 稀疏 LiDAR (~1.1% 覆盖) | 0.1600 | 0.0070 | 0.0130 | 815 | — | — | — | 失败（覆盖率物理受限，**P-负**） |
| **S3.3** combined (AND) | 稀疏 LiDAR + residual | 0.1840 | 0.0050 | 0.0110 | 620 | — | — | — | 失败（R<0.3，**P-负**） |
| **E-B1** (LRRU dense) | LRRU 零样本稠密深度 | 0.1800 | 0.5740 | 0.2750 | 100,161 | 0.0410 | 0.1010 | 0.9850 | 失败（2D P<0.2, edge P<0.1，**R-负**） |
| **分支 D** 最优 (`d3_t10`) | LRRU + `depth_thr=1.0 m` | 0.2380 | 0.3530 | 0.2840 | 41,396 | 0.0400 | 0.1320 | 0.9260 | 失败（8 配置网格无一达标，**R-负**） |
| **E-A1 (`d5` 主变体)** | **YOLOv8n (膨胀 5px) ∩ residual** | **0.6538** | **0.8139** | **0.7251** | **3,886** | 0.0330 | **0.1611** | **0.9350** | **通过（P 级，阶段 3 主结论）** |
| **E-A1 (`d0` 对照)** | YOLOv8n (不膨胀) ∩ residual | 0.6822 | 0.8020 | 0.7372 | 3,219 | 0.0110 | 0.1650 | 0.9120 | 对照通过（edge R 仅 0.164 vs d5 0.472） |

### 10.2 已证伪假设与负结果教训（防止重复探索）

1. **稀疏 LiDAR 单帧深度门控不可行（E3-04，P-负）**：Livox Mid-360 单帧投影在 `320×240` 上有效像素仅 ~1.1%（13,075 px / 15 帧），与人体动态框重叠率仅 0.1%–2.3%，任何依赖单帧稀疏 LiDAR 像素交集的门控必然将 2D Recall 压制在 ~0.01。产物：`docs/stage3/s3_experiment_log.md`、`output/stage3_eval/`。
2. **零样本深度补全（LRRU）全图门控与梯度过滤不可行（R-B-PILOT / E-B1 / 分支 D，R-负）**：
   - R-B 文献调研（`docs/stage3/rb_depth_completion_survey.md`）与 R-B-PILOT（`docs/stage3/rb_pilot_report.md`、`output/rb_pilot/`）证实 LRRU-Base 可将覆盖率从 1.31% 提至 100%（稀疏 GT 处 RMSE 0.267 m），但**物体边界存在明显平滑外扩/糊**。
   - E-B1（`output/eb1/`）与分支 D 的 8 配置网格（`output/eb1/branch_d/`：D-1 形态学腐蚀 `k=3,5`、D-2 深度梯度过滤 `0.2, 0.3, 0.5 m/px`、D-3 深度残差阈值 `0.75, 1.0 m`）证明：**D-2 梯度过滤完全无效**（LRRU 的边缘外扩是 `<0.2 m/px` 的平滑渐变，而非阶跃跳变，梯度算子物理上无法分离）；且 R1 边缘评估口径下 `edge P ≥ 0.15` 与 `2D R ≥ 0.3` 存在数学结构性互斥。选项 (b) 永久关闭。
3. **Y-2 深度锚点先验门控失败（review.md §AE，R-负）**：anchor gate 仅 66.67% < 80% 前置门槛，E-Y2 不成立。
4. **C-15.2 深度 Loss 消融（review.md §AF，R）**：证实训练中加入 LiDAR depth loss 可显著改善静态几何（几何 RMSE `1.172 m` vs 无深度 loss `2.001 m`），对 RGB PSNR 影响极小（`-0.166 dB`）。
5. **"静止人被光度残差自然滤除"假设被证伪（E-A1 强制项 1，P-负）**：
   - 在 R-A1-PILOT（`docs/stage3/ra1_pilot_report.md`、`output/ra1_pilot/`）中，YOLOv8n 稳态推理 7–8 ms/帧，Recall=0.8889、AP50=1.0，但因检出场景中站立不动的静止人，字面 Precision=0.4706（<0.7 前置线）。
   - Planner 一次性例外放行 E-A1 以实测"静止人框内光度残差低、取 AND 后自然滤除"假设。**E-A1 实测证伪该假设**：静止人框内的残差覆盖率（`0.72–0.88`）与运动人框（`0.81–0.94`）处于同一量级（因在线窗口训练尚未充分拟合局部人物外观/视角变化），残差交集**不能**自动区分静止人与运动人。
   - **真实生效机制**：E-A1 的 Precision 从 0.132 跃升至 0.6538（3.6×）全部来自**空间面积约束**——YOLOv8 框将全图 30% 的静态背景纹理残差误报压缩到 9% 的人体候选区内（静态帧 FP 从 100,161 降至 3,886，**−96%**）；残余 FP 中 46% 为静止人像素。
6. **遮挡漏检的像素级补偿与膨胀作用（E-A1 强制项 2/3，P）**：`kf240` 运动人被静止人半遮挡导致 bbox 级漏检（IoU=0.138），但邻近框膨胀 5 px 后在像素级覆盖了 87.6% 的真实动态区域；`d5`（膨胀 5 px）相比 `d0` 将边缘召回率从 0.164 提升至 0.472（**2.9×**）。产物：`docs/stage3/ea1_experiment_log.md`、`output/ea1/`。

---

## 11. 阶段 4：时序动态体素累积与过滤（2026-09-01 ~ 2026-09-09，**已关闭：H1 证伪 / 独立因果无结论**）

> **阶段总览**：阶段 4 检验假设 **H1**："在 3D 体素网格（`voxel_size=0.1 m`、`min_hits=3`、`5.0 s TTL`）中按时间累积动态种子，能否滤除偶发静态误报、提升体素 Precision 并保持 Recall"。三轮实验（原 E-T4、E-T4-R2、E-T4-R3）完成后，Planner 于 2026-09-09 裁定**阶段 4 永久关闭**，论文矩阵中登记为："在当前两轮预注册协议下，复合 5 s TTL 时序体素策略未能提供可用于论文的独立因果增益证据"。

### 11.1 三轮实验结果与关闭依据

| 实验轮次 | 输入种子与深度通道 | 时序配置 (`DynamicVoxelMap`) | 核心量化结果 (D-01 15 帧 pooled) | 判定与根因归因 | 原始产物路径 |
|---|---|---|---|---|---|
| **原 E-T4** (2026-09-01) | S3.1 residual-only (`q=0.7`) + 渲染 `surf_depth` | `0.1 m`, `min_hits=3`, `unordered` | Voxel P=**0.0923** (vs 2D 0.132), R=**0.9999**, F1=0.169；53.7% 体素命中 ≥3 次 | **失败（H1 证伪，R-负）**：静态高对比纹理与几何边缘在多帧下稳定重复触发残差并反投影到同一 3D 体素，单纯靠 `min_hits≥3` 反而锁定静态误报 | `output/stage4_voxel/t4_voxel_pr.json` |
| **E-T4-R2** (2026-09-09) | E-A1 `combined_d5` + **稀疏 LiDAR depth** (0.98% 覆盖) | `0.1 m`, `min_hits=3`, `ordered=True`, `max_age=5.0 s` | `total_cells=197`, **`high_hit=0`**, Voxel P=0, R=0；150 帧总种子点仅 13,670（均值 91.1 点/帧，55 帧为 0） | **协议前提失效（无结论，工程事实 R）**：证明**稀疏 LiDAR 通道（0.98% 覆盖）在 `0.1 m / min_hits=3` 下严重种子饥饿**，无法支撑 3D 体素累积 | `docs/stage4/et4_r2_protocol.md`, `output/et4_r2/` |
| **E-T4-R3** (2026-09-09) | E-A1 `combined_d5` + 渲染 `surf_depth` | 臂 A：`unordered` 全窗累积；臂 B：`ordered=True`, `max_age=5.0 s`, `span=0.01` 逐帧快照 | 臂 A：Voxel P=0.1611, R=0.9355, FP=86,198 (`high_hit=21,402`)；臂 B：Voxel P=**0.1835**, R=**0.8780**, FP=64,347，但末帧 `high_hit=546 < 1000` | **按冻结条款判无结论并关闭阶段 4（R）**：(1) 臂 B 末帧 `high_hit=546` 触发预注册 `<1000` 无结论条款（拒绝事后改用累计快照和 6024 的申请）；(2) 臂 A 用全窗未来帧累积地图评全 15 帧、臂 B 用当前帧 5 s 窗口评单帧，**评估时间视野不对称**；(3) 臂 B 同时改变 `ordered`、`max_age`、`min_time_span` 三变量，无法归因单一机制 | `docs/stage4/et4_r3_protocol.md`, `docs/stage4/et4_r3_report.md`, `output/et4_r3/` |

- **重要工程与方法论边界**：
  - `DynamicVoxelMap` 的 `ordered=True` 实现是 **5 s TTL 硬过期窗口 + 最小时间跨度 `min_time_span`**，代码中不存在指数半衰期权重衰减（旧文档"half-life=5"为命名误导，已在 E-T4-R3 统一更正为 `5 s TTL`）。
  - 严禁将 E-T4-R3 臂 B 的 `P=0.1835 vs 0.1611` 写成"5 s TTL 时序过滤优于无时序"的因果证明，因为该提升混杂了"单帧局部 5 s 视野 vs 全窗 49 s 累积视野"的评估分母差异。

---

## 12. 阶段 5：GS 静态地图保护策略对照（E-B2，2026-09-15，**P 级有条件通过**）

> **阶段总览**：阶段 5 在 D-01（`kf150-299`）上固定使用阶段 3 已验证的 `E-A1 combined_d5` 2D 掩膜（P=0.654, R=0.814），系统对比 4 种 GS 地图保护策略（Arm-0 无保护基线、Arm-1 光度 Loss Mask、Arm-2 3D 体素驱动软衰减 Opacity Decay、Arm-3 3D 体素驱动硬删除 Hard Prune）。Planner 于 2026-09-15 裁定 **H2 有条件通过**：**Arm-1（loss-mask）为唯一静态背景非负且人工盲评显著减少伪影的策略**；Arm-2 与 Arm-3 因 3D 反投影/体素误伤静态几何导致全局严重退化而被否决。完整协议历史归档见 `docs/stage5/s5_full_protocol_history.md`。

### 12.1 四臂定量与分层评估总表（D-01 `kf150-299`，iter 1000，seed 0）

| 评估维度 / 指标 | **Arm-0** (无保护基线) | **Arm-1 (2D Loss-Mask)** | **Arm-2** (3D Soft Decay) | **Arm-3** (3D Hard Prune) | 结论与物理归因 |
|---|---|---|---|---|---|
| **Held-out 全图 PSNR (dB)** | **17.420** | 16.935 (`−0.485`) | 14.918 (`−2.502`) | 13.030 (`−4.390`) | Arm-1 全图下降来自被屏蔽动态人物区欠拟合；Arm-2/3 远超 `−0.6 dB` 失败线 |
| **Held-out Non-Mask PSNR (dB)** | 17.429 | **17.488 (`+0.059`)** | 14.925 (`−2.504`) | 13.036 (`−4.393`) | 排除预测掩膜像素后，**仅 Arm-1 优于基线**（SSIM `−0.020`） |
| **GT 静态区 PSNR (dB)** (15 帧标注框外) | 16.410 | **16.559 (`+0.149`)** | 13.841 (`−2.569`) | 12.502 (`−3.908`) | **Arm-1 改善真实静态背景**（SLAM 核心目标） |
| **未触静态区 PSNR (dB)** (`~GT ∩ ~Pred`) | 16.467 | **16.803 (`+0.336`)** | 13.848 (`−2.619`) | 12.487 (`−3.980`) | 消除动态梯度拉扯后，Arm-1 纯净静态背景提升 `+0.336 dB` |
| **静态误报区 PSNR (dB)** (`~GT ∩ Pred`) | 15.656 | 14.122 (`−1.534`) | 13.739 (`−1.917`) | 12.712 (`−2.944`) | Arm-1 在 4% 误报像素上欠监督；Arm-2/3 在未触静态区退化比误报区更差（全局崩坏） |
| **GT 动态人物区 PSNR (dB)** | 15.541 | 14.131 (`−1.410`) | 13.218 (`−2.323`) | 12.311 (`−3.230`) | Loss-mask 主动放弃拟合运动人物，符合设计预期 |
| **用户盲评 Ghost Montage** (18 帧) | 基准 | **11 better / 3 same / 4 worse** (`14 vs 4`, **78% 占优**) | 严重几何空洞 / 模糊 | 严重几何空洞 / 崩溃 | Arm-1 满足 `improved (better+same > worse)` 门槛 |

- **关键发现與负结果教训**：
  1. **为什么全图 PSNR 会惩罚正确的动态过滤（T-B2-3 分层证据，P）**：在含运动物体的测试帧上，无保护基线（Arm-0）通过产生半透明残影（ghost）强行拟合运动人体，从而在动态像素上获得较高 PSNR（15.54 dB），但污染了静态背景；Arm-1 屏蔽动态像素梯度后，动态区 PSNR 降为 14.13 dB（拉低全图均值 `-0.485 dB`），但**未触静态背景提升 `+0.336 dB`、GT 静态背景提升 `+0.149 dB`**。因此论文主表必须同时报告**静态分层 PSNR（GT-static / Non-mask）**与全图 PSNR。
  2. **为什么直接基于粗糙 3D 体素执行软衰减/硬删会毁坏静态地图（Arm-2/3 失败归因，P-负）**：当体素 Precision 仅 ~0.16 时，大量误报体素落在静态背景表面或相机近处视锥内；对落入体素的高斯直接乘衰减因子（Arm-2）或硬删除（Arm-3）会破坏静态几何锚点并引发后续 densify 连锁失控（未触静态区退化达 `-2.62 / -3.98 dB`）。
- **适用范围与有条件边界**：结论严格限定于 D-01 同窗离线回放、固定 2D 掩膜（`E-A1 combined_d5`）、单 seed；不直接外推至在线 ROS 或 FAST-LIVO2 前端地图清理。
- **原始产物路径**：`docs/stage5/eb2_protocol.md`、`docs/stage5/eb2_report.md`、`docs/stage5/eb2_stratified_analysis.md`、`output/eb2/`。

---

## 13. 阶段 6：ROS 在线闭环验收（E-S6）与瓶颈隔离诊断（T-S6-5~7，2026-09-15 ~ 2026-09-23）

> **阶段总览**：阶段 6 检验假设 **H6**："在 RTX 3060 Laptop 6 GB 上，与 FAST-LIVO2 同机在线闭环运行时，主循环吞吐 ≥30 FPS、动态体素更新 8–12 Hz、四发布者可消费、峰值显存 <5.8 GB"。经 `aa2557b` 两次独立 sim-clock 正式运行，**主循环吞吐为 14.1 / 14.4 Hz（远低于 30 FPS），Planner 于 2026-09-17 正式裁定阶段 6 未通过并关闭（P-负结果）**。随后执行 T-S6-5、T-S6-6、T-S6-7 三轮纯诊断实验，完成主机/GPU 耗时分解与同机租户隔离对照。完整协议与历史归档见 `docs/stage6/s6_full_protocol_history.md` 与 `docs/stage6/s6_e_s6_r2_r3_full_protocol_history.md`。

### 13.1 E-S6 正式四门槛验收结果（commit `aa2557b`，sim-clock，**P-负结果**）

| 验收门槛 | 预注册目标 | `run001` 实测 (`[T1, T1+60s]`) | `run002` 实测 (`[T1, T1+60s]`) | 两次波动 | 正式裁定与说明 |
|---|---|---|---|---|---|
| **① 主循环吞吐 FPS** | ≥ 30.0 FPS | **14.1 Hz** (p10: 11.0 Hz) | **14.4 Hz** (p10: 10.2 Hz) | 2.08% (<10%) | **未通过（P-负）**：稳定受限于 ~60–70 ms/iter，构成 H6 未通过的独立充分依据 |
| **② 动态体素更新率** (`voxel_source_hz`) | 8–12 Hz (待定依据) | **1.1 Hz** (`update_hz` 14.1 Hz) | **1.0 Hz** (`update_hz` 14.4 Hz) | 9.52% | **无结论（工程观察）**：8–12 Hz 区间本身缺乏预注册文献/物理推导（T-S6-7a 事后推导被 review §BD 拒收），记为无结论 |
| **③ 四发布者可消费性** (`/slam_2dgs/*`) | `hz>0`、时间戳单调、`camera_init` | 4 话题 `hz>0`，10/10 stamp 单调递增 | 4 话题 `hz>0`，10/10 stamp 单调递增 | 一致 | **通过（附登记限制）**：`dynamic_voxels` 因发布前 0.1 s 时延门控（实际源时延中位 1.59/1.52 s）恒发布空清云；发布时钟混用 wall-clock 与 LiDAR 源时钟已登记 |
| **④ 峰值显存** (RTX 3060 6 GB) | < 5.8 GB (5939 MiB) | **2197 MiB** (无 OOM) | **2145 MiB** (无 OOM) | 2.40% | **通过（P）** |

- **时间戳链路修复记录（`aa2557b`）**：修复了此前在线路径 `cam.lidar_cloud_ts` 未赋值导致 `observation_ts` 静默回落 RGB `header_ts` 的缺陷（`scene/__init__.py` 经 `get_lidar_depth_with_metadata` 赋值，`run001/002` 实测 `dropped_invalid_ts=0`）。
- **产物路径**：`docs/stage6/s6_analysis.md`、`docs/stage6/s6_run001_raw_results/`、`docs/stage6/s6_run002_raw_results/`。

### 13.2 T-S6-5 / T-S6-6 / T-S6-7 瓶颈定位与同机隔离诊断（2026-09-17 ~ 2026-09-23，**R 级诊断结论**）

| 诊断任务 | 实验设计与方法 | 关键量化发现 (`[T1, T1+60s]` 窗口中位数) | 结论边界与产物路径 |
|---|---|---|---|
| **T-S6-5** (`run_diag001` + `R1` 边界裁剪修正) | 开启 `--verbose_slam_logs` 采集 `[TIMING]` 分段，并对齐慢迭代（>100 ms）与系统事件 | `total` **56.0 ms**（~14.3 Hz）：其中粗粒度 `render`（含前向+loss+掩膜）**39.5 ms (70.5%)**，`backward` **13.2 ms (23.6%)**，`optstep` **1.8 ms**，`densify`/`dynprune`/`wait` 中位均为 **0.0 ms**。慢迭代与 `pointcloud_extend` 存在局部共现 | 排除 `densify`/`dynprune` 为常态主瓶颈；`scripts/test_align_events_bounds.py` 修复了窗边界裁剪。产物：`docs/stage6/s6_timing_diagnosis.md` |
| **T-S6-6** (`iso_w1/w2/w3` + `R1/R2` 措辞修正) | 三臂对照：`w1`（FAST-LIVO2 在线+实时 bag）、`w2`（无 LIVO+回放派生 bag）、`w3`（有 LIVO+回放派生 bag） | 主循环 FPS：`w1` **14.05 Hz**、`w2` **14.65 Hz**、`w3` **14.55 Hz**；总差异 `w1−w2 = −0.60 Hz`（含实时输入、满载租户与录制 I/O 的总上界）。子计时中 `rasterize` ~9.6 ms、`loss` ~2.5 ms、`backward` ~13.0 ms，**最大余项为未归因 `other`（中位 25.0–26.5 ms）** | 在粗粒度主机计时下**未见显著同机租户差异**（不构成严格满负载无竞争因果证明，因首帧点数 6318/7980/3706 未对齐且无逐进程 GPU 利用率）。产物：`docs/stage6/s6_isolation_diagnosis.md` |
| **T-S6-7b / 7c** (`rb_diag001` 细分计时 + 路径 1 评估) | 新增 `--enable_render_breakdown`（`sched`/`gtprep`/`voxupdate`/`convjson`/`raster_gpu` + 同步计数 `inc_sync`），修复热路径 `loginfo_throttle` f-string 同步 bug | 粗粒度 `render` 中位数 **44.1 ms**，`other` 余项 **31.8 ms**（位于视角采样后至 `raster` 前，指向 **`with gaussians_lock:` 锁等待**）；GPU 同步 `raster_gpu` 中位数仅 **6.97 ms**（而主机侧 `raster` wall-clock 中位数 9.8 ms、p90 **41.6 ms**），每迭代含 8 次 `.item()` 同步 | 定位两大优化靶点：① 主循环等待后台点云扩展线程释放 `gaussians_lock`；② 主机侧 `raster` 尾部膨胀。产物：`docs/stage6/s6_render_breakdown.md`、`docs/stage6/s6_path1_assessment.md` |

---

## 14. 阶段 6 路径 2：E-S6-R2 速度归因与锁外去重优化（2026-09-23 ~ 2026-09-30，**R 级**）

> **支线总览**：基于 T-S6-7c 诊断，用户于 2026-09-23 裁定放弃不切实际的 30 FPS 原目标，启动路径 2（E-S6-R2），将工程目标调整为 **18 FPS**（单卡 RTX 3060 6 GB 同机运行 FAST-LIVO2 + 2DGS 在线训练），并按 O1 → O2a → O2b → Phase 3 → O3 → O4/O4b → O4c 推进。本支线成功消除了后台点云扩展的锁争用（吞吐从 ~14.0 Hz 提升至 **17.1–17.2 Hz**，距离 18.0 Hz 仅差 0.8–0.9 Hz），并用硬件级 CUDA Event 将剩余瓶颈精确定位到 `diff-surfel-rasterization` C++ 扩展内部的 `torch::zeros` 缓存分配器阻塞（`prep_zeros_alloc_ms` p90 约 27 ms）。

### 14.1 Task-O1 / O2a / O2b / Phase 3：消除 `gaussians_lock` 争用（R）

1. **Task-O1（锁等待直接测量，`rb_diag002`）**：在 `with gaussians_lock:` 前后插桩 `lock_wait`，实测 `other` 余项中位数从 31.8 ms 降至 **0.10 ms**，而 `lock_wait` 均值达 **29.0 ms/iter**（占帧周期 40%），100% 证实 T-S6-7b 的 `other` 余项即为 `PointCloudProvider` 后台线程持有 `gaussians_lock` 造成的阻塞。产物：`docs/stage6/s6_o1_lock_attribution.md`。
2. **Task-O2a（锁持有精细分解，`rb_diag003`）**：60 s 窗口内后台线程共触发 46 次 `extend`，累计持有 `gaussians_lock` **26.20 s**（占窗口墙钟 43.7%！单次中位数 571 ms、p90 831 ms）。锁内耗时分解：**`copy_dedup`（CPU 3×3×3 邻域体素去重循环 + 网格更新）占 78.6%（20.59 s）**，`gpu_cat`（`extend_xyz` GPU 张量拼接与优化器扩容）仅占 14.7%（3.85 s），`downsample` 占 6.7%。产物：`docs/stage6/s6_o2a_lock_hold_breakdown.md`。
3. **Task-O2b（锁外去重方案对照：Arm D vs Arm V）**：
   - **Arm D（`--out-of-lock-dedup`，被采纳）**：将纯 CPU 的 `downsample` 与 `copy_dedup` 移出 `gaussians_lock`，基于锁外快照筛选新点，再进入锁内对照 `_dedup_epoch` 增量补验窗口期新增点并执行 `extend_xyz`。**与基线在数学上逐点等价**。实测（`rb_diag004`）：单次锁持有中位数从 571 ms 暴降至 **28.5 ms（−95.0%）**，主循环 `lock_wait` p90 降至 **0.00 ms**，FPS 提升至 **17.2 Hz**。
   - **Arm V（旧 `--use_vectorized_dedup`，被否决）**：虽快，但改变去重算法语义（floor 量化 + 仅查同体素而非 27 邻域），导致场景高斯总数膨胀 **+31%（37k→48.5k）**，拖慢光栅化，净 FPS 仅 15.6 Hz。
   - 产物：`docs/stage6/s6_o2b_dedup_optimization.md`。
4. **Phase 3 正式两轮运行与质量守卫（`r2_formal001/002` vs `r2_base001/002`）**：
   - 吞吐：`r2_formal001` **17.1 Hz**（p10 14.2 Hz）、`r2_formal002` **17.2 Hz**（p10 14.0 Hz），对比基线 13.9 / 14.1 Hz **净提升 +3.15 Hz (+22.5%)**，波动 0.58%；但距 18.0 Hz 门槛仍差 0.8–0.9 Hz。
   - 离线同轨迹质量守卫（1000 步，D-01）：因锁外去重改变了异步线程完成时刻与主循环消费点云的微时序，held-out PSNR 出现 `-0.416 / -0.551 dB` 波动（略超预注册 `±0.3 dB` 线）。因此按冻结规则**不宣称 18 FPS 达标，不解锁阶段 7**。产物：`docs/stage6/e_s6_r2_analysis.md`。

### 14.2 Task-O3 / O4 / O4b / O4c：CUDA Event 硬件计时与 C++ 光栅化分配器归因（R）

| 诊断任务 | 测量层级与配置 | 核心实测数据 (`[T1, T1+60s]` 窗口) | 关键工程结论与产物路径 |
|---|---|---|---|
| **Task-O3** (`rb_diag005/006`, 0 synchronization) | `cudaEventRecord` 零额外阻塞测量 `raster` / `loss` / `backward` / `optstep` 的真实 GPU kernel 耗时 vs CPU wall-clock | **GPU 侧中位数**：`backward_gpu` **12.58 ms**（真 GPU 最大项）、`raster_gpu` **4.18 ms**、`loss_gpu` **1.89 ms**、`optstep_gpu` **1.42 ms**（GPU 合计仅 ~20.1 ms）。但 **CPU 侧 `render_cpu_wall` p90 高达 41.2–42.1 ms**（`raster_cpu_to_gpu_gap` p90 达 **35.8 ms**！） | 推翻 T-S6-7b "前向光栅化是 GPU 瓶颈"的假象：前向 GPU 仅 4.2 ms，真正拖慢迭代的是 **CPU 调起 `rasterizer()` 时的主机侧同步阻塞（p90 36 ms）** 与 **反向传播 GPU 计算（12.6 ms）**。产物：`docs/stage6/s6_o3_gpu_event_attribution.md` |
| **Task-O4** (`rb_diag007/008`) & **Task-O4b** (`rb_diag009/010`) | 在 `gaussian_renderer/__init__.py` 与 C++ `rasterize_points.cu` (`RasterizeGaussiansCUDA`) 内部打点 8 个子阶段 | 慢迭代（`raster_call_cpu > 20 ms`，占 28.4%）中，C++ 扩展首部 **`prep_zeros_alloc_ms`（5 个 `torch::zeros`/`empty` 分配返回张量）p90 高达 27.85 / 26.85 ms**，单次最大 195 ms，占尾部膨胀的 **69.2% / 78.6%**；而真正的 CUDA C++ `forward_wrapper_cpu_ms` 中位数仅 **0.22 ms**（p90 0.35 ms） | **定位真凶**：当 PyTorch CUDACachingAllocator 发生块拆分或与同机进程/后台线程交互时，C++ 扩展内的 `torch::zeros` 触发隐式 `cudaFree`/`cudaMalloc` 全局设备同步，阻塞主机线程 25–30 ms。产物：`docs/stage6/s6_o4_render_call_breakdown.md`、`docs/stage6/s6_o4b_cpp_raster_breakdown.md` |
| **Task-O4c** (`s6_o4c_preregistration.md`) | 预注册复用前向输出缓冲区（消除每步 `torch::zeros` 重复分配）的 B-A-B-A 交错协议 | 完成代码门控 `--reuse-raster-buffers` 与预注册文档冻结；后因转入 E-S6-R3 双轴全局路线，未单独跑 O4c 验收 | 预注册存档：`docs/stage6/s6_o4c_preregistration.md` |

---

## 15. 阶段 6 路径 C：E-S6-R3 双轴（速度 + 动态质量）与训练质量/评测体系重构（2026-10-05 ~ 2026-10-22，**R 级**）

> **支线总览**：为全面回答论文层面的"在线速度 vs 动态场景渲染质量"权衡，E-S6-R3 启动双轴路线（轴一：速度消融；轴二：基于人工标注与 prequential 首评的动态/静态分层质量），并在推进中发现并修复了多项影响 2DGS 在线训练质量与评测可信度的核心问题（包括：**`opacity_reset_value` 0.01 vs 0.05 误剪枝导致 iter3100 崩盘至 6.4 dB**、**`merge` 与 `screen_prune` 读被清零统计量**、**`simple-knn` N<4 产生 `+inf` 尺度**、**`--exact-vectorized-dedup` 消除 GIL 争用提速 24%**、以及 **TMR 流式评测与 KF-STOP 收尾门控**）。完整记录归档于 `docs/stage6/s6_e_s6_r2_r3_full_protocol_history.md`。

### 15.1 文献三级对标与硬件基准校准（P 级文献事实，`docs/stage6/e_s6_r3_literature_survey.md`）

1. **PSNR 评估口径三级分化（严禁跨级直接对比）**：
   - **第一级（训练帧复现 / 事后充足离线重训，25–31 dB）**：如 Photo-SLAM（Replica ~31 dB）、Splat-SLAM、Gaussian-SLAM，在纯静态场景用数千步离线优化同一组视角，不可与在线流式未见帧相比。
   - **第二级（在线流式未见帧 / Held-out 新视角，15–24 dB）**：在真实含动态/大尺度外景（如 Waymo / ScanNet++ / M3DGR）且严格隔离训练与测试帧时，诚实的在线 held-out PSNR 普遍落在 **15–24 dB** 区间（本项目 W-C 20.2 dB、W-D 17.2 dB、acceptance 静态 17.2 dB 正处于该区间中段）。
   - **第三级（运动人物像素区，11–14 dB）**：当静态地图主动通过 loss-mask 拒绝拟合运动物体时，拿含运动人物的原图真值计算该区域 PSNR 必然为 11–14 dB（反映背景与人物外观差异，而非地图损坏）。
2. **硬件约束定位**：现有 3DGS/2DGS SLAM 文献普遍使用 **RTX 3090 / 4090（24 GB）或桌面级 8–16 GB 显卡**，且多为纯视觉或离线预处理位姿；本项目在 **RTX 3060 Laptop（6 GB 显存，105 W）上同机实时运行 FAST-LIVO2 + 2DGS 训练**，显存预算低于全部已发表基线，且 2DGS（surfel 法向/深度正则与求交）单步计算开销天然约为 3DGS 的 **1.3–2.0×（速度 0.5–0.8×）**。

### 15.2 在线评测协议修复：Q0 不可复现性、Q1/Q1-R 与 M-detector 附录降级（R）

| 任务 / 节点 | 发现的系统缺陷或实验结果 | 修复方案与工程结论 | 产物路径 |
|---|---|---|---|
| **Q0 & W-1~W-4** (`r3q0_run001/002`, `r3q0_ctl001/002`) | 在线 ROS 两次独立运行间，按 `(kf_idx, header_ts, image_md5)` 三键匹配的测试集重叠率仅 **11.1%（7/63）**，因异步帧到达微小抖动导致 `kf_idx % 8 == 0` 抽到完全不同的物理图像帧 | 落地 **W-1~W-4**：基于物理源时间戳水位分桶确定性划分 train/test，使跨运行测试帧对齐，并提供 `--save-online-Switch` 录制在线真实到达序列供离线确定性重放 | `docs/stage6/e_s6_r3_q0_report.md`, `docs/stage6/e_s6_r3_w1_w4_report.md` |
| **Q1 & Q1-R** (`r3q1_run001/002`, 21 帧 calibration pilot) | ① `--holdout_pointcloud_policy exclude` 在在线路径中是空操作（no-op）；② `iter1000` 评测停顿 ~10 s 导致期间到达的 **114 / 113 个测试帧错失 prequential 首评**；③ 在线开启评测额外引入 `+2.69 / +2.21 ms/iter` 开销 | 修复 `exclude` 策略使其在在线摄取时真实过滤测试帧邻域点云；撤回旧 §12.8.16 中未区分首评缺口的过强结论；明确 21 帧仅作 calibration pilot，另建零重叠 **40 帧 acceptance pack** | `docs/stage6/e_s6_r3_q1_report.md`, `docs/stage6/e_s6_r3_q1r_report.md`, `docs/stage6/s6_r3q1_acceptance_pack/` |
| **遗忘分层 F** (`e_s6_r3_forgetting_strata.md`) | 按训练窗口距离分层（近层 ≤10 s / 中层 / 远层）检验 `iter1000` vs `iter2000` 遗忘效应 | 近层有效样本数 `<5`（结构性受限于 10 s 滑窗与 `test_every=8`），且属横截面相关而非纵向追踪，**正式判定 F 无结论**，停止追加 GPU run | `docs/stage6/e_s6_r3_forgetting_strata.md` |
| **M-detector 评估与附录 F0–F3** (`r3q1_mdetector`) | M-detector 在 D-01/在线回放上对人体动态像素的 **Recall 仅 5.80%**（固定域参数对步行人体点云极不敏感）；且旧 relay 存在 `T_imu_lidar`（平移 `0.051088 m`）重复变换与最近邻里程计抖动 | **用户于 2026-10-09 裁定（§12.8.19）**：轴二动态质量以 **人工标注（human mask）为唯一主表口径**，M-detector 全部降为附录（F0–F3 完成坐标核查与 `verify_uid_map` 主线保护，不再阻塞主线） | `docs/stage6/e_s6_r3_appendix_f1_report.md` ~ `f3_report.md` |

### 15.3 速度轴与位姿链消融：Task-S1 / Task-P1 / Task-G1~G4（R）

| 实验 ID | 检验假设与改动 | 配对实验设计 (B-A-B-A) | 核心量化结果 | 最终判定与采纳状态 | 原始产物路径 |
|---|---|---|---|---|---|
| **Task-S1** (`use_masked_adam`) | 仅更新当前视锥可见高斯的 `MaskedAdam` 能否降低优化器耗时并提升在线 FPS | `rb_diag028–031` (2 对在线 B-A-B-A) + 离线数值对拍 | 数值对拍误差 `<1e-6` PASS；在线 `fallback=0`，但主机侧 `optimizer_host` 中位数 **`+0.45 ms`（略变慢）**，两对吞吐差 `+0.09 / -0.22 it/s`（方向不一致），ΔPSNR `-0.103 dB` | **速度中性，不称优化成功**（因可见掩膜构造与稀疏索引抵消了 37k 小规模高斯的更新节省） | `docs/stage6/e_s6_r3_task_s1_report.md`, `docs/stage6/s6_s1_summary.json` |
| **Task-P1** (`--pose_chain imu_fastlivo`) | 补齐 `ros_bridge.py` 位姿链缺失的 `T_li`（`mid360→imu` 平移 `[-0.011, -0.02329, 0.04412] m`，范数 `5.11 cm`）能否改善渲染质量 | `rb_p1_001–004` (2 对在线 B-A-B-A) | M3DGR 官方 `calibration.md` 证实 `T_lidar_camera` 为 `camera←LiDAR` 而里程计为 IMU 位姿，**物理推导证实旧链确缺 `T_li`**；但在线 `iter1000` ΔPSNR 为 `+0.023 / -0.161 dB` | **物理标定事实确认（P），但在线 PSNR 无法区分（R）**（5 cm 平移在室内 3–8 m 尺度下被高斯位置优化吸收） | `docs/stage6/e_s6_r3_pose_chain_audit.md`, `docs/stage6/e_s6_r3_task_p1_report.md` |
| **Task-G1** (live vs replay 差距归因) | 为何同代码离线 replay 每步仅 `15.7 ms`，而在线 live 需 `47–67 ms`？ | 三臂对照：live 正常 vs live 冻结 extend vs 离线 replay | `iter_total` 中位：live **47.3 ms**，live 冻结 extend 降至 **20.1 ms**，replay **16.9 ms**（解释比例 `f=0.895`） | 证实 **live 变慢的 89.5% 源于后台点云 `extend` 线程**（纯 Python 27 邻域循环持有 GIL 并引发内存分配争用） | `docs/stage6/e_s6_r3_live_replay_gap.md`, `docs/stage6/e_s6_r3_task_g1_report.md` |
| **Task-G2 / G3 / G4** (`--exact-vectorized-dedup`) | 用 NumPy 广播精确复现截断量化 + 3×3×3 邻域去重（`--exact-vectorized-dedup`），消除 Python 循环 GIL 争用 | G2 (`rb_g2_001–004`), G3 (`wall120`), **G4 (`rb_g4_001–004`, `wall90` 快速完整评测)** | 8 边界用例+61 帧真实点云逐元素 100% 一致；`extend_copy_dedup` 从 54 s 降至 24 s；**每步耗时降低 `−24.4% / −23.6%`**，总迭代从 ~1780 增至 ~2910；G4 `wall90` 同集合 37 测试帧 **ΔPSNR `+0.606 / +0.946 dB`（均值 `+0.776 dB`）** | **正式通过（R/P 级工程改进）**：在完全不改算法结果的前提下消除 Python 循环瓶颈，速度提升 ~24% 且同墙钟质量提升 +0.78 dB | `docs/stage6/e_s6_r3_task_g2_report.md`, `docs/stage6/e_s6_r3_task_g4_report.md` |

### 15.4 训练崩溃根因修复：T-OR（Opacity Reset 误剪枝崩盘）与 T-M1~T-M4（R/P）

1. **T-OR-1~4 & T-M3：发现并根治 `opacity_reset` 引发的 iter 3100 地图崩盘（核心工程发现，P）**：
   - **崩溃现象**：在线或长程训练一旦跨过 `iter 3000`，在 `iter 3100` 处高斯点数瞬间暴跌 **76.5%（从 47,208 骤降至 11,105）**，全图 PSNR 从 ~16.5 dB **崩盘至 ~6.4 dB**。
   - **根因定位（T-OR-1）**：`train_slam.py` 在 `iter 3000` 执行 `reset_opacity()` 时，将所有高斯的导电不透明度重置为 `opacity_reset_value = 0.01`；而仅隔 100 步（`iter 3100`）触发常规 `densify_and_prune` 时，剪枝阈值卻设为 `opacity_cull = 0.05`！在滑动窗口随机抽样下，100 步内未被频繁抽中并把 opacity 从 0.01 训回 >0.05 的绝大多数静态背景高斯被当作"透明废点"一次性误杀！
   - **修复与实证（T-OR-2~4 & T-M3）**：对比 R1（重置后豁免窗口）、**R2（将 `opacity_reset_value` 从 `0.01` 提高到 `0.10` > `0.05`）**、R3（提高重置间隔）。在 **T-M3** 实测中，**R2（`opacity_reset_value = 0.10`）完全消除了 iter 3100 误剪枝，使后期 PSNR 恢复 `+6.24 / +5.98 dB`**，恢复正常收敛。
   - **40 帧 Acceptance 正式复测（`r3q1c`）**：合入修复后，在零重叠 40 帧人工验收包上，**静态背景 PSNR 达 `17.14 / 17.25 dB`、动态人物区 `12.01 / 12.15 dB`、全图 `16.27 / 16.19 dB`**。产物：`docs/stage6/e_s6_r3_t_or_report.md`、`docs/stage6/e_s6_r3_tm3_report.md`。
2. **10-16 PSNR 审计与 T-M1 / T-M2 / T-M4（R）**：
   - **T-M1 / T-M2（修复 `merge` 与 `screen_prune` 读零统计量 bug）**：代码审计发现 `densify_and_prune` 先调用 `reset_densification_stats()` 清零梯度累积与最大 2D 屏幕半径 `max_radii2D`，随后紧接着调用的 `merge_and_prune` 与 `screen_prune` 读到全零张量而长期失效！已在 T-M2 中通过门控修复调用顺序并验证。
   - **T-M4（窗口采样策略 8 次在线运行对照）**：测试新帧优先采样 `prio5`、高频刷新 `hr10`、窗口重刷 `wrefresh` 共 8 次 live run，相比默认均匀随机采样未见显著稳健收益，**未采纳为默认**。产物：`docs/stage6/e_s6_r3_tm4_report.md`。

### 15.5 TMR 流式评测重构、尺度/深度修复与收尾门控（2026-10-17 ~ 2026-10-22，R）

为解决"在线边训边评干扰训练吞吐、测试帧在退出滑窗时训练步数不足（68.5% 测试帧被训 0 次）、以及收尾阶段新帧涌入导致欠训崩溃"三大评测与调度问题，完成了以下基础架构建设：

1. **TMR（Test-Measurement Rework）R0–R4、PF0–PF1、M1–M2V**：
   - **R0–R4**：统一全链路 PSNR 计算口径（R0 含三态采纳判定）；实现有界历史相机缓存（R1）与周期性合并/断点续训支持（R2）；实现模型快照落盘与训练退出评测分离（R3a/R3b）；建立分层话题流量监控与 PLY 往返无损校验（R4，误差 `<1e-6`）。
   - **PF0–PF1 & M1–M2V**：实现训练器与评测器的预检握手（PF0/PF1），将测试帧评测解耦为基于冻结 split 与终态/快照模型的确定性评测（M1/M2/M2V），消除在线评测停顿对主循环的污染。产物：`docs/stage6/tmr_r0_report.md` ~ `tmr_r4_report.md`。
2. **SCALE-D / SCALE-V（修复 `simple-knn` 少点 `+inf` 尺度崩溃，P 级 bug 修复）**：
   - **根因**：当单次点云扩展传入点数 `N < 4` 时，`simple-knn` CUDA 核寻找 3 个最近邻会把未填充槽位保留为 `FLT_MAX`，导致 `distCUDA2` 输出 `+inf`、`torch.log(torch.sqrt(dist2))` 产生 `+inf` 尺度，進而在光栅化时制造巨型纯色圆盘遮挡全图！
   - **修复与验证（SCALE-V）**：在 `create_from_pcd` 与 `extend_xyz` 中对 `N < 4` 或非有限距离做安全截断与回退，100% 根除 `+inf` 尺度。产物：`docs/stage6/tmr_preflight/scale_dv_report.md`。
3. **ARCH-Q & DEPTH-D（架构队列与深度绑定时钟修复，R）**：
   - 修复了 `CameraProvider` 为关键帧绑定 LiDAR 深度时混用 `recv_ts`（主机接收时间）与 `source_timestamp`（传感器源时间）的时序错位问题（DEPTH-D）。
4. **M3-P / N5-R、RUN-END、KF-D、KF-E / PAIR-LIVE、KF-OBS-P/R、KF-STOP（关键帧训练完成度与收尾门控，R）**：
   - **问题诊断（N5-R / RUN-END / KF-D）**：统计发现，由于在线循环中大量迭代因缺少有效辅助深度而提前跳过或集中于旧帧，高达 **68.5%（248/254 帧）的关键帧在滑窗存活期内实际完成的有效训练步数为 0**；且测试真实施加在 `Provider` 层的 `N=5` 新帧优先策略（N5-R）在 seed0 上 ΔPSNR 为 `-0.307 dB`，未采纳。
   - **PAIR-LIVE（40/40 在线参考相机包）**：导出在线 40 个验收关键帧的完整相机与深度包，支持跨运行严格同视角配对比较。
   - **KF-OBS-P/R & KF-STOP（统一收尾停止门控）**：观察到 bag 结束前最后 0.5 s 内进入窗口的新关键帧来不及获得足够迭代即遭遇训练停止（导致尾帧 PSNR 低谷）。落地 **KF-STOP 统一停止门控**：设停止水位 `C = D - 0.500 s`（`D` 为源数据结束时刻），在 `t > C` 后冻结新关键帧入窗，将收尾剩余迭代集中用于收敛窗口内已有帧，实测 `post-D completions = 0`，消除了尾帧欠训伪影。产物：`docs/stage6/tmr_preflight/kf_stop_report.md`。
5. **待后续在 2DGS 主线按需评估的延迟候选（§12.8.24.25，U，尚未执行；历史建议，已由 B11 收官终止）**：
   - `KF-P`（关键帧准入与保底训练预算）、`OP-P`（优化器与剪枝协同策略）、`MAP-P`（高斯地图容量与冗余合并）、`DYN-P`（在线轻量动态掩膜接入）。当时的下一步是切回 §12.8.35 `GS-Q1` 待用户放行；该“待放行”状态已历史化。B11 收官后整条后端吞吐/准入/选帧/回放线行政关闭，不再追因/重启/B12。

---

## 16. 动态体素服务与 FAST-LIVO2 历史地图清理支线（SVC / B2，2026-10-23 ~ 2026-10-29，**R 级，已正式收口**）

> **支线总览**：本支线从"把动态体素作为实时 ROS 服务输出给下游（2DGS 与 FAST-LIVO2 前端地图）"出发，完成了**时钟契约修复（SVC-F1~F3）→ 训练相机路径低时效归因（SVC-R1~R2 / D1~D4）→ 独立 C++ 点云动态检测器 D5（SVC-D5，≤100 ms 达 96.1%）→ GS 端与 FAST-LIVO2 LIO/VIO 端历史动态点清理集成（SVC-D6 / SVC-A1）→ 6.0 s 冷启动保护（B2-R3/R4）→ CPU 确定性回放（B2-R5）→ 30 s 固定 181 空场格与 VRPN ATE 评测（SVC-B1 / B2-L / B2-M / M3 / B2-R / B2-R6~R8）**的全链路闭环。
> **最终收口裁定（§12.8.34，2026-10-29）**：**工程链路打通、耗时与安全受控（前端耗时与 ATE 0.1491→0.1478 m 无退化），但地图清理净收益未证实（固定 181 格首对 `ΔR=+6`，ON 终图 30 个占据格中 28 个为上游 D5 从未确认）**。本支线正式收口停止追因，主线切回 2DGS（§12.8.35 `GS-Q1`）。

### 16.1 动态体素服务时效诊断与独立 C++ 点云检测器（SVC-1~2 / F1~F3 / R1~R2 / D1~D8，R）

| 阶段 / 任务 | 诊断发现或工程改动 | 核心量化指标 (`Dynamic01` 实测) | 结论与产物路径 |
|---|---|---|---|
| **SVC-1~2 & SVC-F1~F3** (时钟契约与 91 列 CSV) | 旧日志把 `monotonic` 单调时钟与 ROS `header_ts` 纪元时间戳相减，产生 **`60.24M s` 虚假超大延迟**；且丢帧去向不明 | 冻结 91 列 CSV 契约（F1）；严格分离单调时钟 `publish_age` 与源时钟 `source_age`（F2）；为所有消息建立含 `unknown_provenance` 的完备终态去向审计（F3） | 消除虚假延迟读数，使跨进程端到端时效可精确计量。产物：`docs/stage6/tmr_preflight/svc_f1_f3_report.md` |
| **SVC-R1~R2 & SVC-D1~D4** (相机路径低时效归因) | 在 2DGS 训练主循环中顺带提取并发布动态体素时，**1.0 s 时效达标率仅 1.78%（6/337）**，且发生 **360 次乱序丢弃（out-of-order drops）** | D1–D4 逐段分解证实：训练循环随机抽样历史窗口帧导致源时间来回倒退；即使改为新帧优先，相机路径 `recv→accept` 排队等待仍高达 **136.6 ms** | **否定"耦合在 2DGS 训练循环内输出实时动态体素"的架构**：训练循环受限于 ~40–60 ms/iter 与历史帧重访，无法充当 <100 ms 的低延迟前端服务。产物：`docs/stage6/tmr_preflight/svc_r1_r2_report.md`, `svc_d1_d4_report.md` |
| **SVC-D5** (独立点云动态检测器) | 剥离 2DGS 渲染依赖，构建独立订阅配准点云的轻量 C++ 动态体素检测器（`0.1 m` 体素、`3 hits / 0.5 s` 确认） | 端到端延迟 **p50 = 57.96 ms、p95 = 87.48 ms、max = 109.55 ms**；**`≤100 ms` 实时达标率达 96.08%**（对比相机路径 1.78% 质的飞跃） | **工程打通（R/P 级架构结论）**：实时动态体素服务必须与后端 GS 迭代解耦，在点云流上独立运行。产物：`docs/stage6/tmr_preflight/svc_d5_report.md` |
| **SVC-D6 ~ D8** (2DGS 侧在线清理闭合) | 将 D5 确认的动态体素接入 2DGS 在线清理（D6 实测删除 130 个落在动态体素内的高斯），并在 D7/D8 评估视觉残影改善 | D6 链路可稳定运行且不崩；但受限于在线视角覆盖与 D5 稀疏确认范围，D7/D8 **未能在测试帧上证实稳定的视觉残影（ghost）净收益** | D6–D8 记为"GS 侧在线体素清理链路打通、视觉净收益未证实"，转入 FAST-LIVO2 前端地图清理评估。产物：`docs/stage6/tmr_preflight/svc_d6_d8_report.md` |

### 16.2 FAST-LIVO2 历史地图保守清理与冷启动保护（SVC-A1 / B1 / B2-L / B2-M / M3 / B2-R / B2-R3~R4，R）

1. **SVC-A1（FAST-LIVO2 LIO `voxel_map_` + VIO `feat_map` 保守同步清理实现）**：
   - 在不破坏八叉树静态平面拟合的前提下，对落入 D5 已确认动态体素的 LIO 历史点与关联父节点缓存、以及 VIO 视觉特征点执行安全摘除。
   - 在线实测：清理接收时效达标率 **92.96%**，单轮累计安全删除 **3,191 个 LIO main 点 + 363 个 ancestor 缓存点 + 110 个 VIO 特征点**，程序无崩溃、无悬空指针或平面协方差 NaN。产物：`docs/stage6/tmr_preflight/svc_a1_report.md`。
2. **SVC-B1 & B2-L（30 s OFF/ON 配对与 VRPN 真值定位评估）**：
   - 完成 `Dynamic01.bag` 前 30 s 的清理 OFF vs ON 配对运行（SVC-B1），并打通 VRPN 动捕轨迹的时间偏移搜索与 `SE(3)` 空间对齐评估（B2-L）。
   - 实测 **ATE RMSE：OFF = `0.1481 m` vs ON = `0.1471 m`**（差异仅 `1.0 mm`），证明**在线删除数千个 LIO/VIO 历史点不会引起前端里程计漂移或退化（定位安全性确认）**，但单次前 30 s 亦无显著定位精度提升。产物：`docs/stage6/tmr_preflight/b2_l_report.md`。
3. **B2-M & M3（181 个共视空场动态污染格与 390 个静态参考点基准建立）**：
   - 为避免用全图点数变化代替真实清理质量，建立独立几何评分基准 **M3**：在共同参考系下划定 **181 个经多帧自由空间射线穿过确认的"应当为空"的动态污染候选格（0.1 m 体素）**，以终图中仍被 LIO `main` 点占据的格数 `R`（越小越好，`ΔR = R_ON - R_OFF < 0` 为改善）作为主指标，同时监控 **390 个静态结构端点**的覆盖与最近邻距离以防误删静态墙面。产物：`docs/stage6/tmr_preflight/b2_m3_report.md`。
4. **B2-R（首轮 3 对 OFF/ON 对照）与 B2-R3 / B2-R4（6.0 s 冷启动保护门控）**：
   - **B2-R 发现冷启动误删**：在未加启动保护的 3 对运行中，机器人启动前 6 s（传感器微动/初始化期）发生的大量静态背景点被 D5 误判为动态并删除（0–6 s 内误删 451–523 个 main 点，占全程删除量的 **13.7%–15.2%**）。
   - **B2-R3 & B2-R4（落地 `WARMUP_SEC = 6.0 s` 门控并验证恢复）**：在 D5 中引入 6.0 s 冷启动保护期（期间只建图不发布确认删除），**将 0–6 s 静态误删率精准降至 `0.00%`（0 点）**；B2-R4 验证跨过 6.0 s 后第 8 s 首次真实动态命中（`seq 310` / 格 `[62,18,45]`）正常恢复删除。产物：`docs/stage6/tmr_preflight/b2_r3_report.md`、`b2_r4_report.md`。

### 16.3 B2-R5 ~ B2-R8：确定性回放、30 s 方向筛选与残留占据三类核对（2026-10-28 ~ 2026-10-29，R，收口证据）

#### 16.3.1 B2-R5：通用录制与 CPU 确定性回放能力（2026-10-28，R）
- 执行 1 次真实 `Dynamic01` 0–15 s、清理 ON 采集（291 帧 / 1,400,388 点；`--record-dir` 默认关闭）。CPU 回放复用同一 D5 C++ core，**291 帧逐帧 confirmed、输入顺序、published、warm-up 状态及 16 项 core 计数与在线差异全部为 0**（Reviewer 独立重算 4 项 `n_truncated_*` 亦为 0）。8 s 第一静态点映射到 `seq 310` / 格 `[62,18,45]`，与 R4 完全一致。
- 产物：`docs/stage6/tmr_preflight/b2_r5_report.md`、`output/s6/tmr_preflight/b2_r5/`。

#### 16.3.2 B2-R6：现行 6.0 s warm-up 下 30 s 方向筛选（2026-10-29，R，首对无改善停机）
- 在 `Dynamic01.bag` 前 30 s、1×、固定 M3 181 个空场格 / 390 个静态端点上，执行首对 `OFF1 → ON1`（两臂 bag/core/ROI hash、`started_lidar_stamp`、`last_source_stamp` 与 1185 次发布完全一致）。
- **核心结果**：181 格内真实 `main` 支持的残余占据格 **`R`：OFF = 24、ON = 30，`ΔR = +6 ≥ 0`（无改善方向）**，按预注册止损规则停在首对（不跑第 2、3 对）。
- **安全性与辅助指标**：0–6 s `main` 删除为 **0**（冷启动保护 100% 生效），全 30 s 删除 `main` 2,782 点 + `ancestor` 366 点；**ATE RMSE `0.14909 → 0.14780 m`**，前端耗时 p95 `21.59 → 20.45 ms`，静态端点覆盖 `320/390` 不变（距离微调 `<0.1 mm`）。Rev1 修正对齐截止时间至首删前 `6.283 s`（120 个位姿对残差 `0.008 mm`，截止前 242 行位姿逐位一致），`R/ΔR` 仍为 `24/30/+6`。
- 产物：`docs/stage6/tmr_preflight/b2_r6_report.md`、`output/s6/tmr_preflight/b2_r6/`。

#### 16.3.3 B2-R7：现有删除与固定 181 评分区域的几何重叠核查（2026-10-29，R，只读）
- 只读分析 R6 数据（v2 变换对齐到共同参考系，0.1 m 量化）：全程 2,782 条实际 `main` 删除点分布在 499 个唯一体素格中；其中 **156 条删除点（5.61%）/ 24 个唯一格落入固定 181 评分格内（空间重叠率 `24/181 = 13.26%`）**。
- 在这 24 个发生过真实删除的评分格中，**22 格（91.7%）在 ON 终图中已被成功清空且未再被占据**，仅 2 个格（共同格 `(41,2,22)` 11 点、仅 ON 格 `(34,0,16)` 3 点）在终图中仍有 `main` 点占据。逐点审计 `3,148 = main 2,782 + ancestor 366` 100% 闭合。
- 产物：`docs/stage6/tmr_preflight/b2_r7_report.md`、`scripts/tm_b2_r7_overlap.py`、`output/s6/tmr_preflight/b2_r7/`。

#### 16.3.4 B2-R8：ON 终图 30 个残留占据格的三类归因核对与支线收口（2026-10-29，R，只读）
- 对 R6 `on1` 终图中仍被占据的 30 个评分格逐一核对全链路日志，按"① D5 从未确认 / ② D5 已确认但未收到或被跳过 / ③ D5 已确认且已执行 `main` 删除"三类归因：
  - **① 从未确认：28 / 30 格（93.3%）**——全部 28 个未命中格在 D5 端从未达到 `3 hits / 0.5 s` 确认门槛；
  - **② 确认但漏收/跳过：0 / 30 格（0.0%）**——虽有 15/386 个 confirmed 事件（3.89%）未被收到，但其空间位置距这 28 个目标格最近 Chebyshev 距离达 14–20 格，无任何交集；412 个 skipped 事件全部为 `n_cells=0`；
  - **③ 确认且已清理：2 / 30 格（6.7%）**——即 `(34,0,16)` 与 `(41,2,22)`，确已执行 3 条与 11 条 `main` 删除。
- **支线最终结论**：清理执行链路本身（D5 发布 → FAST-LIVO2 接收 → 八叉树安全删除，已删 24 格清空 22 格）工作正常且不伤定位/帧率；181 格上 `ΔR=+6` 的直接原因是 **上游 D5 点云检测器在该区域的确认覆盖不足（28/30 格从未确认）以及删除触发微时序差异**。鉴于继续调参或扩窗的边际科研价值低，本支线于 R8 正式收口，不再追加对照或调参任务。
- 产物：`docs/stage6/tmr_preflight/b2_r8_report.md`、`scripts/tm_b2_r8_classify.py`、`output/s6/tmr_preflight/b2_r8/`。

---

## 17. GS-Q1 在线 2DGS 质量与训练服务（2026-10-29，复用优先）

- **来源与同终点关联**：复用 Dynamic01 的 N0/window32/reset cap0.1/AUX skip `ctl_s0` 两次运行。主表 `service_runtime_r1`（SVC-R2，consumed 139.2037 s，32,940 Gaussians，fixed40 40/40）与交叉核对 `kf_stop_gate`（KF-STOP-3，138.6000 s，31,706 Gaussians，40/40）各自把固定40、R4 服务事件和 terminal 关联到同一快照；固定40清单沿用 `fixed40_eval_manifest.json` / `frozen_test40.json`，未重做协议。
- **服务（原 R4 窗口 `[ready+5 s, finish)`）**：主表有效完成 **465/134.4512 s = 3.4585 iter/s**；成熟 train occurrence 首次有效更新 ≤1 s 为 **6/337 = 1.7804%**，成熟未完成 215 仍在分母。交叉核对为 **419/134.4180 s = 3.1171 iter/s** 与 **7/338 = 2.0710%**。两窗均不完整（较 deadline 短 0.4181/0.4513 s）；原 95% 服务门均 fail，未新增门槛。
- **质量（固定40 PSNR，`rgb_sse_v1` 全图）**：主终点 mean/median/pooled = **14.5808/14.3576/14.4109 dB**，min/max 12.4109/17.7317；交叉核对为 **14.1923/14.4886/13.9809 dB**。两次旧终点都只存 PSNR/SSE，未存 checkpoint 或渲染，**SSIM 与同终点 GT/渲染对照不可得**；未用分数推断视觉类型。
- **最差5与失败新跑**：主终点最差5为 ordinal 32/4/17/29/14，终点初标均为 `unknown`（无同终点渲染）。唯一一次为补 SSIM/图像而启动的新在线运行在固定40前失败：`train_rc=1`，参考 RGB 水位 138.137 s > 实际 consumed 131.110 s；冻结握手 `window_expected_published_total=published_total=11,190`，即 140 s 窗口内完整；整 bag 为 11,718 条，另 528 条（index 11190–11717，进度 140.009371–146.516043 s）在 140 s 窗口之外。当时工具报 `published_total_matches=false` 是因为用整 bag 11,718 作期望（2026-10-30 更正），**不是发布漏失或缺 528 条输入**；该 attempt 不用于同终点比较；按首失败规则未重试。其 131.110 s checkpoint 只作非终点诊断（36/40 可见），实际看图呈全画面严重模糊、结构缺块；该诊断图不用于终点标签。
- **下一项证据方向（当时建议；已由 B11 收官终止）**：成熟 train occurrence 中仅 6/337 在 1 s 内完成首次有效更新、215 个成熟未完成，且有效完成仅 3.46 iter/s；结合低 PSNR 与诊断渲染的模糊/缺块，当时建议优先验证**在线训练机会不足**（关键帧准入/保底训练机会与每步开销，KF-P 方向），不优先动态清理或图像后处理。该假设同时依据服务与质量读数，单凭 PSNR 不作因果归因；当前没有同40的原始 `train.py` 离线结果，不能把现有 18/7 帧离线结果当作上限。该方向是历史下一步；B11 收官已行政终止整条后端吞吐/准入/选帧/回放线，机制仍未解释，但不再追因/重启/B12。
- **边界**：服务窗均不完整；旧终点无 SSIM/渲染；新跑失败且未重试；无同40离线对照；结论仅限 Dynamic01 该在线配置。产物：`output/s6/gs_quality_service_q1/`、`docs/stage6/gs_quality_service_q1_report.md`。
- **GS-Q1-R2（2026-10-30，失败停机）**：在与训练相同的 `gs_env`+ROS noetic 环境下先做唯一一次 CUDA 张量创建/`torch.cuda.synchronize` 预检，`rc=0`、`is_available=True`、`cuda:0` 同步成功。随后按批准的 140 s 输入/11190 条、`D=ready+160 s`、`C=ready+159.5 s` 启动唯一一次在线运行 `attempt_20261030T024149Z`；train 在 `train_slam.py:3421` 以 `ValueError: R4 requires R3 wall_budget_sec=150; refusing incompatible budget` 停止，未到 `ready`、未产生 checkpoint/固定40/服务读数。attempt 级 `release_plan.json` 已保留 `target_progress_sec=140.0`、`deadline_offset_sec=160.0`，说明 publisher 覆盖后 160 s 字段未丢失；失败来自 R3 manifest `wall_budget_sec=170.0` 与 R4 入口硬编码 `150.0` 的预算守卫不一致。按单次失败规则未重试、未改清单、未补臂。产物：`docs/stage6/gs_quality_service_q1_ready_report.md`、`output/s6/gs_quality_service_q1_ready/`。
- **GS-Q1-R2 同轮 CPU 返修（2026-10-30，未实跑）**：把显式 `deadline_offset_sec` 接入 R3 manifest 的 `wall_budget_sec`，并让 `train_slam` startup 与 `R3Probe.bind_r4_ready` 共用一个 CPU helper（显式值优先、缺省 150、坏值拒绝）。隔离包 `output/s6/gs_quality_service_q1_ready/revision1/package/` 的真实 prepare 读出：release plan `target=140.0 / deadline_offset=160.0 / hard_limit=170.0`，R3 manifest `deadline_offset=160.0 / wall_budget_sec=160.0`，输入窗 `11190/11718`；无显式字段的旧路径仍为 `wall=150.0` 且无字段。3 项 CPU unittest 通过（150 接受/140 拒绝、160+wall160 接受/170 拒绝、假时钟 ready+150 不冻结/ready+160 结束、坏字段拒绝）。未新增 GPU/ROS/训练/渲染，修复未实跑，质量与服务仍 N/A。


---

## 18. GS-S1 评测相机链 / 学习趋势 / 同窗服务核对（2026-10-30，只读 CPU；2026-10-30 返修收紧）

- **来源**：复用 GS-Q1 两条已有 N0 `ctl_s0`（`service_runtime_r1` 主表、`kf_stop_gate` 交叉）的 R4 事件、`loss_log`、`tmr_r3/cameras` 转储与固定 40 参考包；未训练、未渲染、未探测 GPU。脚本 `scripts/gs_s1_check_cameras.py`、`scripts/gs_s1_service_window.py`，产物 `output/s6/gs_service_s1/`。
- **相机链（R，只读复算）**：40/40 评测相机与生产 ATS 记录的同一 RGB/odom 对一致——max\|Δw2c\| `8.88e-16`、**四键缩放内参 fx/fy/cx/cy 最大差 `0.0`**（不再混算 raw 640×480 与 320×240；`calib/scaled=2.0` 有断言）、记录号与 header 时间差 `0`、image_md5 `0` 不一致、`pose_chain=lidar_legacy`；两次运行训练侧各 7 个同身份相机逐字段一致（max\|ΔR\| `2.76e-8`/`2.95e-8`、max\|ΔT\| `9.70e-8`/`2.74e-8` = float32 存储精度；四键内参差 `0.0`、320×240 一致、解码 RGB 7/7 逐像素相等）。符号约定：manifest 存 `odom−rgb header`、训练 `sync_delta_sec=rgb−odom`，ordinal 0 为 `+0.0201177597` vs `−0.0201177597 s`，同一 odom/RGB 记录。该结果只证明"同一源记录 → 两侧共用构造路径"，不证明物理标定正确；33/40 身份无该次运行的训练侧相机对照，7 个身份均 `split=test, n_updates=0`。
- **共有主点遗漏（R，登记）**：两侧投影都由 FoV 构造且左右/上下对称（`utils/graphics_utils.py:51-71`，相机与光栅化设置无主点字段），相对记录内参偏移 `+4.3989/+2.7666 px`（320×240）。训练与评测同向，故不构成两侧错位，但**两侧共同偏离标定 K，影响未量化**，不能因"两侧一致"排除；不以任何"平移 GT 的 PSNR"当可达上界或扣分，不为此新增渲染。当时的两个待核项（主点遗漏与 0.5 px 像素中心/角点约定）后续均由 **GS-P1** 解决：`plan.md` §6、§12.8.40、`docs/stage6/gs_projection_p1_report.md`（47 项 CPU 断言 + 一次 GPU 单点验收）。本节保留当时的数据限制；不把该修复记作 B11 新修复。
- **学习趋势（R，同视图才判）**：`loss_log` 抽样中同 `view_uid` 的 4 对全部同向改善（loss `−0.0152~−0.0273`，train PSNR `+0.53/+1.69/+1.75/+0.71 dB`）；其 `iteration` 是**循环序号**（门控前自增，skip 也占号），不是完成更新数。只表明同视图重复采样时误差有改善，**不能证明收敛**，也不能排除地图增量与采样变化；混合随机视角 loss 无单调趋势。14.58 dB 不能判"未学习"或"已达上限"。
- **同窗服务（R，W 与 GS-Q1 一致）**：主运行 W=`134.4512 s`（短 0.418 s），有效完成 465（`3.4585 iter/s`），成熟 337、1 s 内首更新 6；交叉 W=`134.4180 s`，419（`3.1171 iter/s`）、成熟 338、及时 7。按相邻 `selected` 切分的同窗周期表闭合：主运行完成 464 循环 / `74.47 s`（55.4%）、**aux unknown/future skip 945 循环 / `59.21 s`（44.0%）**、`no_parameter_change` 3 / `0.59 s`；交叉 418/`67.93 s` vs 958/`65.53 s`。**59.21 s 是对应 skip 的循环 wall，含 `gaussians_lock` 获取等待与通用循环开销（未单独计时），不是门控自身耗时，也不能称可回收**；当前模块级计时不足以在 render/锁/IO/densify 之间精确排序。上版的"iter_time 29.6% of W"（分子为整次运行样本）与"loss_log 抽样 39.1% / 未覆盖 60.9%"（抽样外推为 W 精确值）已撤回，`fps_log`（140 s）仅作独立参考、不与 W 比较。465 vs 464 已到事件级：主运行唯一跨界完成 `rgb:180`，selected 早于 t0 `106.090 ms`、完成晚于 t0 `15.012 ms`；交叉为 `rgb:172`（完成晚 `78.307 ms`）。215 个成熟未完成中 205 个为"被选后全部 aux skip"（881 次），10 个 A 类全在窗口最后 8.1 s 接纳；465 个完成落在 126 个不同帧上。
- **候选边界（R，未定案、不实施）**：`drop_depth_continue_rgb` 候选（`train_slam.py` 509–546 决策、4567–4600 调用、6280–6284 开关，默认 `skip`）收益未知：启用会改变耗时结构与选帧序列，旧 `first_selected` 不能作新策略反事实；不给出精确收益或上界，不宣称能否达到 95% 服务门。若日后重启，验证必须是同代码/同输入/同预算的 OFF/ON 一对，历史 14.58 dB 不能作新 ON 的控制。深度消费点未闭合：`_dynamic_order_live_render`（约 `:3996-4035`）读共享 `camera.lidar_depth`，该路径仅在 `--dynamic_order_live` 开启时生效，N0 当前未开启（配置无该键）；这是其他组合的风险，不是本次 N0 已消费 unknown 的证据，恢复提案前应先隔离或修正。cloud 原因在事件中记为 `unknown_provenance`/`source_association_status=unknown`（1538 条），`missing bag record provenance` 是 `utils/tmr_boundary.py` 分类器返回文本（未落盘，代码推断）；重复 header（cloud 5859/4113 唯一/1432 组/3178 条）到 skip 仍是机制级推断，不重算旧 KF-D。该候选未实施，仅作当时风险记录；B11 收官后随整条后端线关闭，不再重启。
- **下一方向（当时计划；后续已由 GS-P1 解决）**：当时计划核实主点投影支持——确认光栅化内核能否消费非对称投影（left/right/top/bottom 由 `cx,cy,fx,fy,W,H` 推出）、`tanfovx/tanfovy` 是否依赖对称假设、0.5 px 像素中心/角点约定。该问题后续由 **GS-P1** 完成：`plan.md` §6、§12.8.40、`docs/stage6/gs_projection_p1_report.md`（审查 `docs/stage6/gs_projection_p1_review.md` 已关闭），47 项 CPU 断言与一次 GPU 单点投影通过。B11 不是主点修复实验，但 B11 训练/评测基线已包含该几何修复；旧 `service_runtime_r1` 无 checkpoint、131.1 s 诊断 checkpoint 非终点的数据限制仍保留。
- **边界（当时读数）**：33/40 无训练侧对照；主点影响在当时未量化（后续 GS-P1 已修复几何，旧读数限制保留）；SSIM/同终点渲染仍缺；门控与锁等待不可分离；两次窗口均不完整；结论仅限 Dynamic01 N0 该在线配置。报告 `docs/stage6/gs_service_s1_report.md`。

---

## 19. GS-B5 在线 32 代表视角回放与 B1 重复对照（2026-11-02，Coder 交付；**Haiku 核心审查与文档返修已关闭；本轮主比较支持，跨重复稳健性未定；流程偏离与追溯限制保留**）

- **状态与范围**：仅执行 `plan.md` §12.8.54 的 OFF（B1 原样）与 ON（K=32、p=0.3、独立 p seed0/u seed1）各一次；两臂同 bag 前 140 s、seed0、ready+160 s/hard170 s/margin0.5 s、window32、0.7 train 帧/s、原 loss/拓扑/R4 on/lockfree off/exact on。未扫 p/K、未加中途评测、未执行 1.2 帧/s、未解锁 H6/阶段 7/8。Coder 实际模型 `opencode-go/deepseek-v4.1-flash`，会话 `ses_e637d3c6dffed8qJCI4FlQI9ig`；此前两路免费路由均 `Free usage limit reached`，零 token/工具/实验。
- **实现**：新增 `scene/representative_replay.py`，只接收 Provider 真实离窗 accepted train Camera；`offer` 保存最多 32 个 CPU 位姿，`sample(u)` 不抽随机数。距离 `||Ca−Cb||₂ + 1m·θ/(π/6)`，33 候选删最近邻最小者，平局删新再按 `(source_time,uid)` 最旧。训练侧仅在显式开关下每选帧抽一次 p、一次 u（空池/未命中/命中都推进），在 provider-priority 之前命中才回放；默认关闭不建池、不抽回放随机数、不写日志。CPU 检查 41/41 通过；实际 ON 日志 2,067 行与 seed0/seed1 参考逐位一致，窗口/未来/索引/容量/淘汰违规 0。
- **实际执行**：OFF `attempt_20261102T140057Z_off`，2,123 iter / 165,781 GS；ON `attempt_20261102T140446Z_on`，2,067 iter / 135,096 GS；两臂 handshake 均 11,190/11,190。两臂 accepted train/test 身份集合相同（82/236，按 `image_md5+source_time`）。全任务实际启动 4 次：2 次失败启动（0 optimizer step）+ 有效 OFF + 有效 ON。第 1 次失败是 roscore 环境未 source；第 2 次是 **Coder runner 代码缺陷**（在 task master 前快照 env，train 继承 localhost:11311），不属基础设施；0 步不豁免。相对“一次训练前/基础设施故障重试”多出 1 次启动，不能称完全按预算；结果产生后无重跑。
- **主比较（ON−本轮 OFF，B4 R1−B1 2s 门）**：fixed40 n=40，**ΔPSNR +1.043891 dB**（门 0.446203，改善/下降 29/11），**ΔSSIM +0.031606**（门 0.010494，36/4）；末段 98 n=98，**ΔPSNR +0.166645 dB**（门 1.358365，54/44），**ΔSSIM +0.010231**（门 0.041235，71/27）；尾 43 n=43，ΔPSNR +0.102565 dB（门 0.698864，24/19），ΔSSIM +0.011722（门 0.033281，33/10）。四项保留条件满足：fixed40 PSNR 与 SSIM **均超正向门**（+1.043891 > 0.446203；+0.031606 > 0.010494），末段 98 两指标未破负门。
- **跨重复限定**：本轮 OFF 相对旧 B1 的 fixed40 SSIM 为 **−0.012966**，超过 0.010494 门（PSNR −0.284056 在门内，末段 98 −0.314847/−0.014280 在门内）。按用户规则登记为**“本轮主比较支持，跨重复稳健性未定”**；这不是无条件通过、等效或可推广。旧 B1/R1 只作漂移/稳健性参考，不用其替代主口径。
- **服务/回放**：OFF W=154.590828 s、2,028 有效完成、13.1185 iter/s；ON W=154.625189 s、1,972、12.7534 iter/s。ON 实际回放 330/2,067=15.97%（W 330/1,986=16.62%），历史有效更新 328/2,052=15.98%（W 328/1,972=16.63%）；非空命中后采样成功率 330/330=1.0。概率口径：全程 P(hit|池非空)=330/1,175=0.280851、P(hit)=596/2,067=0.288341、P(hit|池空)=266/892=0.298206；W 为 330/1,175、580/1,986、250/811。唯一回放 UID 39，池上限 32，原路径窗外 29/1,737；名义 p=0.3 不等于实际回放比例。OFF/ON 每帧有效更新中位 22 vs 16、mean 25.695 vs 25.024；首更 ≤1 s W 79/79、全程 82/82 两臂相同。105–140 s 的 19 个 accepted train 更新 mean 10.421→6.316（median 10→6），尾 43 质量未检出超门下降，只支持更新机会转移、不证明质量损失。
- **G1–G3（有限描述，未验证）**：回放 UID top1 38/330（11.5%）、top5 35.2%，265/330 来自 [0,35)；fixed40 各源段 +2.156/+0.906/+0.348/+0.728 dB，收益不只出现在早期，不能证明代表性是原因。ON 终点 GS 低于 OFF（135,096 vs 165,781），W 吞吐略低，不支持“点数扩张抹平收益”；吞吐差不能与池维护/调度/拓扑分离。
- **阈值依据**：主门直接复用 GS-B4 由 R1−B1 配对差计算的 `D=|mean|`、`SE=SD(ddof=1)/√n`、`s=max(D,SE)`、门 `2s`（fixed40 0.446203/0.010494；末段 98 1.358365/0.041235；尾 43 0.698864/0.033281）；不从 ON 差值重定，不是置信区间或显著性检验。
- **产物与边界**：`output/s6/gs_budget_b5/`（source/inputs/runs/analysis/commands、`task.diff`=`task.patch`、`provenance.json`、`SHA256SUMS.txt`）；报告 `docs/stage6/gs_budget_b5_report.md`。未测 ATE/前端 p95/真实地图覆盖；K=32 只限候选池，不证明总内存有界；两臂独立从零开始，关闭开关不能撤销 ON 已造成的模型/优化器变化。Haiku 核心审查与文档返修已关闭；本轮结论保持上述限缩，不写“通过/推广”。
- **runner/导入证据限缩**：两臂启动前没有分别保存 runner 字节快照/hash；当前 runner mtime 2026-11-02 14:04:10 UTC 落在 OFF 结束 14:03:52 与 ON 开始 14:04:49 之间，只能说明该区间被写过，不能证明两臂 runner 字节一致或具体行变化。实际 argv 与 `slam_cfg` 已核对，除 run id/输出路径和候选开关外无差异；`source/runner_postrun/` 只是 postrun 快照，不是历史运行版。OFF 首次导入探针使用 ROOT cwd，事后 candidate 探针不能反推历史完整导入闭包；只能说明执行脚本为 candidate 副本、OFF 未触发回放（无 history 日志/summary/`[B5]` 标记、argv 无开关）。

---

## 20. GS-B6 两 seed、两对四跑（2026-11-03，Coder 交付；**Haiku 四项审查完成，报告分母/措辞按已核结论同步，结论为“重复支持不足”**）

- **状态与范围**：仅执行 `plan.md` §12.8.55 的四个独立在线 run（pair0：seed0 ON→OFF；pair1：seed1 OFF→ON）及每臂一次固定 40/98 终点评测；p=0.3、K=32、0.7 帧/s 准入、window32、140 s 输入、ready160/hard170/margin0.5、原 loss/拓扑/R4 on/lockfree off/exact on、B5 固定 40/98 清单未重选。每臂从原起点新建，无共享 checkpoint；尾 43 由 98 按 `source_progress_sec∈[125,140)` 派生。未扫 p/K、未改 split、未改生产默认值。
- **执行与冻结**：源码副本 `output/s6/gs_budget_b6/source/repo/`（782 文件、758 `.py`，总 hash `c6af2b4455008e3cbbb0dea6f8d22af8577e565092a9ebb7f04624ec3ba210b7`）；四跑 `runtime_source_sha.json` 的 11/11 关键文件与该包一致。全局 seed 在模型构造前写入 `random`/`numpy`/`torch`（CPU+CUDA），回放子流为 `(seed,seed+1)`，OFF 不分配回放 RNG；CPU 检查 27/27（含 seed0 对 B5 序列等价、seed1 `(1,2)`）。四臂 handshake 均 11,190/11,190；iter 2,047/2,097/2,072/2,106，终点 GS 139,239/142,505/142,165/155,837。
- **主比较（同 pair ON−OFF，B4 R1−B1 2s 门）**：
  - pair0（seed0）：fixed40 n=40，**ΔPSNR +0.368811 dB**（门须 > +0.446203，21 改善/19 下降）、**ΔSSIM +0.017056**（经验负门 −0.010494，未检出超门下降）；末段 98 n=98，**ΔPSNR −0.308832 dB**（经验负门 ≥ −1.358365，未检出超门下降）、**ΔSSIM −0.006476**（经验负门 ≥ −0.041235，未检出超门下降）；尾 43 ΔPSNR −0.096251、ΔSSIM −0.002557（诊断）。
  - pair1（seed1）：fixed40 **ΔPSNR +0.207385 dB**（21/19）、**ΔSSIM −0.003741**（经验负门 −0.010494，未检出超门下降）；末段 98 **ΔPSNR −0.436660 dB**（经验负门 ≥ −1.358365，未检出超门下降）、**ΔSSIM −0.017977**（经验负门 ≥ −0.041235，未检出超门下降）；尾 43 ΔPSNR −0.262209、ΔSSIM −0.019320（诊断）。
  - **裁决：`insufficient_repeat_support`（重复支持不足）**。两对均完整且均只差 fixed40 PSNR 的正向门；fixed40 PSNR 仍为正、末段 98 略负但均未检出超过经验负门的下降，故是“正向增益未稳定复现”，不是已证实的质量退化。2s 是单次重复经验尺，不能证明等效或非劣。
- **与 B5 的漂移**：B5 ON−OFF fixed40 为 +1.043891 dB / +0.031606；本轮同 seed0/p=0.3 的 pair0 仅 +0.368811 / +0.017056，pair1 为 +0.207385 / −0.003741。pair0 ON 相对 B5 ON 的 fixed40 PSNR 为 −0.403940 dB，pair1 ON 为 −0.615027 dB；两 OFF 相对 B5 OFF 为 +0.271140 / +0.221479 dB。旧 B1/R1/B5 只作参照，不参与主门重定。
- **服务/回放**：四臂 W=154.577–154.666 s，W 内/全程有效完成 1,951/2,032、2,002/2,081、1,975/2,057、2,009/2,090；iter/s 只用 W 内有效完成/W，为 12.6215/12.9459/12.7707/12.9893。四臂 `window_complete=false`，窗口比目标短 0.334–0.423 s（原服务窗读数，不新增门）。ON 按“历史选择/全部选择”实际回放 320/2,047=15.63%（pair0）与 359/2,106=17.05%（pair1），零更新回放 2/4；OFF 无 history 日志/摘要。每帧分母为全程 82、W 内 79；每帧有效更新 median 15–22 / mean 24.8–25.5；资源峰值 RSS 1.89–2.12 GB、显存 2.52–2.60 GB，无 OOM。
- **完整性与一处非门控差异**：回放 p/u 全序列逐位匹配 seed/seed+1，hit 规则、`floor(u·size)`、池/窗口≤32、回放 UID⊆accepted train、无未来/淘汰/容量违规均通过；四臂 accepted train 身份集合相同（82/82）且与 B5 两臂相同，pair0 OFF 的 accepted test 也与 B5 OFF 相同。pair0 ON 的 accepted test 为 235 vs OFF 236：缺 test-only 帧 `abb5a95b…`（uid 275，header 1732437351.468），ON 的 `pair_live` 中无该行（非 rejected/flushed），是一次投递缺失；该帧不进训练、不改变冻结分母，但使 `integrity_checks.json` 的 pair0 `accepted_test_equal=false`，pair1 为 ok。保留不补跑。
- **失败/重试**：零优化步启动失败累计 **4 项**（两次副本内数据路径：`manifest.json`、`record_coverage.csv`；一次 shell 重定向早于 attempt 目录创建；一次 pair1 OFF 误用 base Python 3.13，CUDA 入口守卫拒绝，0 子进程/0 帧/0 优化步），四项均按允许的启动/入口事件登记，事件本身不据此判为流程违规，均 0 optimizer step 并保留原始日志。累计已超过上限 3，本应及时触发停止上报，但该条件未及时触发，故不声称完全按停止条件执行；发现后所有后续线上运行已停止。修复仅改 `scripts/gs_b6_runner.py` 后重冻结；已有优化步的 run 均未重跑，无结果驱动补跑。
- **结论与边界**：**重复支持不足，不把“0.7 帧/s 准入 + K32、p=0.3 回放”设为工作基线，不解锁 H6/阶段 7/8。** 每个 seed 对仅一次重复；在线墙钟/投递顺序使同 seed 也非逐位确定；fixed40 为 Q4 冻结身份，末段 98 含该 run 未必接纳的 train 帧（分母固定 98）；未测 ATE/几何/长期漂移；2s 是单次重复经验尺，不是置信区间/显著性检验。“优先解释 B5→B6 同 seed 漂移、而非继续扫 p/K”是当时建议；B11 收官决策已终止整条后端追因线，不再重启/扫参/B12，机制仍未解释、不改成已证实。
- **产物**：`output/s6/gs_budget_b6/`（source/inputs/runs/analysis、实际 argv、日志、checkpoint、逐图表、资源与服务统计）；报告 `docs/stage6/gs_budget_b6_report.md`。

---

## 21. 阶段 6 后端高速工作基线收口：S4→B1→B8→B9→B10→B11（2026-11-04）

**状态与选择。** Haiku 四项独立核实通过（`output/s6/gs_host_b11/review/b11_review_verdict.json`），Planner 正式选择 **B11 = B10 快配置 + K32 历史回放 p=0.3** 为阶段 6 后端最终高速工作基线。该选择是**工程工作基线选择**；B10（同冻结源、仅回放关）保留为独立新 run 备选/历史对照。最终配置见 `config/stage6_backend_final.json`，操作复现见 `output/s6/gs_host_b11/final_baseline.md`，报告见 `docs/stage6/gs_host_b11_report.md`。

**适用边界（集中一次）。** 仅 `Dynamic01` 前 140 s、RTX 3060 6 GB、两 seed；B8 OFF/B10 ON/B11 ON 为**跨轮、非交错**运行，主机热/负载未受控。W 约 154.6 s、`window_complete=false`，率是 W 内有效 iter/s，不是系统 FPS，不外推 160 s。S4/B1 的 strict 计数与 B8/B11 的 common/light 语义不同；B8 OFF 是唯一正式统一加速分母，B11 无逐步 byte 证明。H6 30 FPS 仍未通过，阶段 7/8 未解锁，SVC/B2 不因本轮复活。

### 21.1 证据链（保留每一环的旧裁定）

1. **S4 / Q4：同 checkpoint 完整重渲染的质量参照。** S4 主运行 W **2270/154.626844113 s = 14.680504 iter/s**；fixed40 PSNR/SSIM **14.5924/0.542857**；终点 **68,476** GS。Q4 对同一终点完成 **434/434** 张重渲染（40 eval + 394 accepted train），作为 S4 质量依据。来源：`docs/stage6/gs_quality_q4_report.md`。
2. **B1：准入限频改变训练机会。** B1 首跑 **12.9105 iter/s**，fixed40 **16.5057/~0.5659**，较 S4 fixed40 PSNR **+1.9133 dB**；后续 OFF 约 **12.6** 是不同运行。B8 OFF 的正式统一加速分母为 **12.6430/12.5967 iter/s**（seed0/seed1，W 内有效完成/W）。来源：`docs/stage6/gs_budget_b1_report.md`、`docs/stage6/gs_host_b8_report.md`。
3. **B8：双开关联合提速成立，拓扑膨胀下质量失败。** 相对同 seed OFF，B8 ON 速度 **+42.61%/+40.82%**；fixed40 PSNR/SSIM 两 seed 均超负门退化，因此不登记工程提速通过。B8 ON 终点 **314,739/292,181** 对 OFF **146,643/145,375**；点膨胀与质量退化的因果未证。两开关（`--b8_unlock_lockfree_r4`、`--b8_light_r4_audit`）只证明联合配置，不能拆成单项贡献；B7 `defer` 仅诊断背景、未采纳。来源：`docs/stage6/gs_host_b8_report.md`、`docs/stage6/gs_host_b7_report.md`。
4. **B9：间隔 160 跨过 3000/3040 维护节点后质量失败。** B9 ON 速度 **+52.53%/+51.57%**，保留 3000 opacity reset、3040 size prune；终点 iteration **3089/3058**，执行 reset/`size_threshold=20` prune 后 fixed40 seed0 SSIM **−0.016129**、seed1 PSNR **−0.948294**、SSIM **−0.045332**，质量未过。此为该联合配置的观察，不能拆成 reset 或 size prune 单项因果。终点 GS **135,519/124,358**。来源：`docs/stage6/gs_host_b9_report.md`。
5. **B10：reset/size 同步延后到 4800，旧严格规则仍未晋级。** B10 速度 **+49.79%/+49.76%**；终点 **160,460/161,930**；终点 iteration **3033/3025**，未到 4800，故只记录“该节点未触发”。seed0 四项门内；seed1 fixed40 SSIM **−0.016456** 超负门，**历史严格规则“未晋级”原裁定保留**。B10 在 B11 新速度+PSNR 规则下仍是候选，不改写旧裁定。来源：`docs/stage6/gs_host_b10_report.md`。
6. **B11：在 B10 上只加 K32 历史回放，作为最终工作基线。** 同冻结源、仅 `history_replay_enabled` 由 False→True（另含回放 log 路径）；p=0.3、K=32，seed0 `p/u` 子流 `0/1`，seed1 `1/2`。回放只从离窗 accepted train 姿态池采样，不取 test、不取未来帧。

### 21.2 B11 两 seed 最终表（相对 B8 OFF 晋级参照）

| seed | W 分子/W 秒 = iter/s | vs B8 OFF | fixed40 PSNR 绝对值 / Δ | fixed40 SSIM 绝对值 / Δ | 末段98 PSNR 绝对值 / Δ | 末段98 SSIM 绝对值 / Δ | 终点点数 / 显存 | 回放选择 / 有效（W 有效比） |
|---:|---|---:|---|---|---|---|---:|---|
| 0 | 2943 / 154.638007 = **19.0315** | **+50.5303%** | 16.562678 / **+0.316712** | 0.567837 / +0.003966 | 15.583496 / **−0.307766** | 0.529122 / −0.008839 | **167,521** / 2791 MiB | **573 / 569**（**19.33%**） |
| 1 | 2930 / 154.616868 = **18.9501** | **+50.4369%** | 17.402811 / **+0.975696** | 0.598354 / **+0.032864** | 16.123561 / **+0.298224** | 0.548842 / +0.012318 | **150,234** / 2717 MiB | **607 / 604**（**20.61%**） |

- **门与判定**：B11 新规则按用户批准改为**速度 ≥35% + 两项 PSNR 负门**；两 seed 均通过。fixed40 PSNR 负门 **0.446203**、末段98 PSNR 负门 **1.358365**，未重估。SSIM 原门 **0.010494/0.041235** 完整披露，作为监测/择优参考，不是单 seed 否决门；这是用户审批的政策变更，不是重新估计噪声。
- **对 B8 OFF 的正门收益**：仅 seed1 fixed40 PSNR **+0.975696**（其 SSIM **+0.032864**）超正门；seed0 fixed40 PSNR/SSIM 均门内。**不是两个 seed 都超正门，也不是双集合质量突破。**
- **末段98**：seed0 PSNR **−0.307766**、SSIM **−0.008839**；seed1 PSNR **+0.298224**、SSIM **+0.012318**，均在负门内。末段98 是固定 **train** 参考集，不是跨场景泛化集；fixed40 是**身份留出**，不是时间留出；40/98 帧与训练帧近邻，不构成跨场景/长期泛化证据。
- **B11−B10 跨轮增量（回放关→开，不是晋级门）**：速度仅 **+0.494%/+0.450%**；fixed40 PSNR/SSIM **+0.344150/+0.012253**、**+1.260833/+0.049320**；末段98 PSNR/SSIM **−0.702137/−0.012479**、**−0.047615/+0.007903**。fixed40 有 **3** 个正门单元：seed0 SSIM，以及 seed1 PSNR 与 SSIM **同时**超门；末段98 四项均在门内。该描述不建立回放因果。

### 21.3 回放实际行为与末段代价

- 实际历史选择 **573/607**，有效更新 **569/604**（零更新回放 4/3）；选择占全部 iter **18.78%/20.00%**，有效更新占全程 **18.75%/20.01%**、占 W **19.33%/20.61%**。名义 p=0.3 ≠ 实际比例，空池命中 309/294。
- 回放来源全部在 `[0,35)` **441/466**、`[35,70)` **118/123**、`[70,105)` **14/18**，**`[105,140)` 为 0**。池容量 32，全程唯一回放 UID 39（替换并集，不是同时驻留 39 个）；无 test UID、无在窗/未来/容量/采样索引违规。K32 只限候选池，不代表整个系统内存有界。
- 实际接纳 train **82** 帧；W 内新接纳 cohort **79** 帧；末段 `[105,140)` **19** 帧。末段 19 帧每帧更新均值从 B10 的 **19.526/19.526** 降到 B11 的 **14.316/13.947**；总有效更新与 B10 基本持平（3034 vs 3017、3019 vs 3009）。回放替换原路径预算且末段未获得回放，约多 900 步不等于末段无争用或已补偿。
- 共同完成计数只计有 `optimizer_completed` 的唯一完成步；densify 边界另有 submitted/GPU-synced 但无 `optimizer_completed` 的步，B11 **16/15**、B10 **15/15**、B8 OFF **15/15**（seed0/seed1）在所有臂对称排除。submitted/verified 不混为 common；light 不证明逐步参数 byte 变化。

### 21.4 维护、视觉、GS-P1 与收口

- B11 维护：seed0 densify 触发 **16** 次（640…3040），3040 行的 size/world 剪枝未触发；seed1 **15** 次（640…2880）。两 seed 终点 **3051/3035**，均未到 4800，reset/size 4800 **未实际触发**；常规 opacity 低值剪枝与 3 次 merge 照常发生。
- B11 训练/评测链已包含 **GS-P1** 已完成的非对称主点/半像素修复（`plan.md` §6、§12.8.40；47 项 CPU + 一次 GPU 单点验收）。B11 不是主点修复实验，该修复不记作 B11 新贡献。
- Planner 已查看两 seed worst5（同一组 fixed40 ordinal **06/18/21/32/33**）：**细节/边缘仍模糊、失真**；未据图确认漂浮物；本账本没有做盲评，也不称高质量重建或绝对突破。路径：`output/s6/gs_host_b11/runs/seed{0,1}_on/endpoint_eval/worst5/`。
- 未定位 fixed40 收益与末段98 差值的机制根因；未建立“回放补早中”或“末段无争用”的因果闭环；未测 ATE、真实几何覆盖、长期漂移或跨数据集。B11 的跨轮速度/质量差不能全部分配给回放开关。
- **历史负结果与旧裁定保留**：S4/B1/B8/B9/B10 的失败或未晋级结论均不因 B11 抹去；B10 的旧严格 seed1 fixed40 SSIM 超负门与“未晋级”仍是历史事实。
- **正式收口**：后端吞吐/准入/选帧/回放支线正式关闭，机制仍未解释但不再追因、不重启、不开 B12，不再迭代 p/K/间隔/选帧；宏观下一阶段只指向 `plan.md` §13 待用户决策。未来另开新轮整体需用户批准，不属于本支线续跑。

---

## 22. EXT-G1：官方 3DGS 同数据外部参照（2026-11-10，Coder 交付 / Gemini 独审裁定；ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS）

- **状态与范围**：仅执行 `plan.md` §25 的官方 3DGS 外部参照对比；复用 OFF-Q1 相同的 2,429 训练帧（严格排除全部 387 个 test 身份）、相同的 200k LiDAR 浮点初值（误差 0.0）、冻结位姿（含 7 次 nearest-ATS 回退）与完整相机内参 $K$。无重新 SfM、无新点云采样。报告勘误及原始记录恢复完成，当前裁定见 [report_errata.json](../output/stage_sota/ext_g1/report_errata.json)，Gemini 独审裁决为 **`ACCEPT_AS_EXTERNAL_REFERENCE_WITH_DEVIATIONS`（接受为外部基线参照，记录偏差）**。
- **相机几何与探针验证**：保留非中心主点 $(c_x=164.39886, c_y=122.76661)$，Python 投影矩阵注入适配；真实 CUDA 单高斯 9 点空间探针实测光强质心重投影残差为 **0.000394 px**（远低于 0.5 px 阈值），耗时 0.298 s（0 优化步、未接触 fixed40 GT），确定走 strictly camera-aligned 分支，同相机比较成立。
- **执行过程与资源**：官方无 cap 配置一次执行成功，无 OOM、未触发 fallback 重跑；净训练 **18.61 min**，最终成功评测43.24 s（渲染29.79 s＋评分13.45 s）；总 GPU 峰值 **3818 MiB**，PyTorch peak 1667 MiB；CPU 门 30/30 验证全部通过。终点高斯点数 1,070,521。
- **评测读数（fixed40 留出集）**：
  - 全图 PSNR：**20.2259 dB**（较 OFF-Q1 19.4415 dB，**$\Delta +0.7844\text{ dB}$**，逐图 31 胜 9 负）；全图 21 dB 研究目标未达成（NOT REACHED）。
  - 框外背景 PSNR：**21.0411 dB**（较 OFF-Q1 20.3855 dB，**$\Delta +0.6555\text{ dB}$**），背景突破 21 dB。
  - 严格 SSIM：**0.69389**（较 OFF-Q1 0.67121，**$\Delta +0.02268$**）。
- **合同偏离与审查核实**：
  1. 优化步数：官方 30k 循环实际执行 29,999 次 optimizer 更新，偏离合同字面 30k 步；少 1 步更新影响未测、效应量未知，上游循环限制不补跑；
  2. 新 hash 约束：评测调用链中执行了内存 `hashlib.sha256` 计算，虽未序列化写盘但仍属触发新 hash，判定为偏离（DEVIATION）；
  3. 探针设备：20 点 fallback 单元测试未持久化且缺乏设备日志，判定为证据缺失 UNVERIFIED，不臆测 GPU 行为；因未触发 fallback，模型未受污染；
  4. 评测 bug：fixed40 mask 索引 bug 仅修复离线评测脚本，训练阶段完全冻结，无 GPU 重训。
- **科学归因与证据边界**：EXT-G1 的 +0.7844 dB 读数反映官方 3DGS 默认工程配置下的外部参照水平，**严禁归因为“3D 高斯椭球优于 2D 高斯冲浪板”的纯几何表征因果**；两者存在点数容量（1.07M vs 400k，多出 2.69 倍）、分裂频率（每 100 步 vs 2DGS 日程）、opacity reset（4 次 vs 9 次）、学习率与损失函数（纯光度 vs 几何正则）多重混杂。不作一般性 SOTA 排名。OFF-Q2 离线参照与法向初始化维持硬封板。
- **原始产物与凭据**：`output/stage_sota/ext_g1/`（source, patches, config, commands, probe, run, eval, logs）；报告 `docs/stage_sota/ext_g1_report.md`；独审 `docs/stage_sota/ext_g1_review.md`；证据固化 `output/stage_sota/ext_g1/review/review_evidence.json`。

---

## 23. CROSS-C1：Occlusion01 TB-1 单配置跨序列迁移（2026-11-10，Coder 交付 / Gemini 独审裁定；ACCEPT_WITH_CITATIONAL_CONSTRAINTS）

- **状态与范围**：执行 `plan.md` §26 合同，在不改动 TB-1 算法与系统配置前提下验证向第二序列（Occlusion01）的无调参迁移；原始 bag 142.47 s、释放有效源流 139.90 s（冷启动损耗 0.24 s），切分为 2441 train + 349 test；事前冻结 fixed40 40 个唯一测试身份。经历 1 次零优化启动失败修复重冻结后，唯一正式 attempt `attempt_20261110T090900Z` 成功完成；Gemini 独立审查（会话 `92d7f4c7-7b22-4938-af21-395a0681e5cf`）裁定为 **`ACCEPT_WITH_CITATIONAL_CONSTRAINTS`（接受交付，履约合规，附带严格引用强度限制）**。
- **执行过程与资源**：有效完成优化步数 `optimizer_completed` **5054** 步，首末跨度 158.915492 s，有效完成事件率 **31.803067 /s**（明确为优化完成事件率，严禁标注或暗示为渲染 FPS）；显存周期采样峰值 **1505 MiB**（NVML 采样），进程 RSS 峰值 2019 MiB；终点高斯基元数 $N = 33,288$。零 test RGB 训练/缓存/回放，点云与发布账本守恒完全闭合。
- **评测读数（fixed40 留出集）**：
  - **Full-frame PSNR**：逐图均值 **27.643978 dB**（Pooled PSNR 26.684660 dB）；
  - **Full-frame SSIM**：逐图均值 **0.837094**；（**口径限定**：此处为全图 Full SSIM，与历史带 mask 的 `strict-SSIM` 评测域不同，不可混同）；
  - 训练与评测过程无目标检测缓存，原生无框（`unmasked=1.0`，全图 loss），仅报告全图指标，不报告背景指标。
- **图像通道核查与证据边界**：
  - Reviewer 从原始 bag `/camera/color/image_raw/compressed` 提取对应源时间 JPEG 原图（640×480）解码通道统计（R/G/B 均值约 35–50 / 130–148 / 162–178），双线性缩放至 320×240 与评测 GT 逐像素绝对差仅 0.55–0.61/255（整型截断误差），**确凿排除了 RGB/BGR 通道错配、解码损坏或 GT 导出错漏**。
  - **事实与指标定性**：Occlusion01 相机流客观上属于大面积蓝青色、低空间方差与极低平均梯度的平滑视觉流；低复杂度外观限制了高分数的重建含义，具体物理录制条件未知；27.64 dB 衡量的是模型预测平滑色块均值的能力，**不可作为高保真场景细节重建证据，亦不替代 Dynamic01 全图 21+ dB 目标**；未记录的物理遮挡猜想（如人工遮挡镜头）未经实测证实。
- **轨迹与 ATE 代理**：
  - 基于 FAST-LIVO2 里程计 `/aft_mapped_to_init`（2841 帧）与原 bag VRPN UGV 动捕（42832 帧），全局 SE(3) 刚体对齐（尺度固定 1.0）复算 RMSE 为 **14.933 cm**（匹配率 99.82%，覆盖 2836 对）；
  - 因传感器原点与动捕标记点存在未标定外参/杆臂，该误差仅作为**异原点轨迹对齐误差代理**，非正式定位 ATE，不构成对开题 ATE < 5 cm 目标的实测闭环。
- **原始产物与凭据链接**：
  - 实验报告：[`docs/stage_sota/cross_c1_report.md`](stage_sota/cross_c1_report.md)；
  - 独立审查报告：[`docs/stage_sota/cross_c1_review.md`](stage_sota/cross_c1_review.md)；
  - 产物目录：`output/stage_sota/cross_c1/`（含 replay, freeze, run, final_eval, logs）；
  - 独审复算与 ATE 证据：`output/stage_sota/cross_c1/review/`（含 `recomputed_metrics.json`、`recomputed_ate.json`、`gt_source_check.json`）。

---

## 24. CROSS-D1：Keble-04 CPU接入失败与部分参照（2026-11-12 UTC，R）

**证据等级R：工程/诊断交付，失败报告受限收口，不构成本方法主表或跨数据集质量通过。** [Coder报告](graduation/cross_d1_report.md)、[返修响应](graduation/cross_d1_repair_response.md)、[Codex独审及定点关闭](graduation/cross_d1_review_codex.md)为依据；实际Coder Go DeepSeek，Gemini auth-required失败、实际Reviewer Codex。Sonnet猜想180s/exit143无稿，[Codex独立备选](graduation/cross_d1_hypotheses_codex.md)不是Gemini意见；[Planner整合](graduation/cross_d1_planner_synthesis.md)。

- **实验身份/配置**：Oxford Spires `2024-03-12-keble-college-04` 首bag，原计划源140s，另含20s诊断；本机RTX3060 Laptop 6GB但本轮无CUDA/训练、seed未用于学习。实际前端参数/每次命令与输出见 `output/cross_dataset/oxford_spires/runs/frontend/{attempts,diagnostics}/` 及报告；commands有spawn前留存，每次源码/配置冻结不全、前三构建日志缺失，不追认同版或预冻结。
- **启动失败**：5次全部0 odom/cloud/state，wall总366.393s；≤3零状态门超2次，FAIL不可擦除，diagnostic不免计数。主Planner中断并核无残留私有ROS/前端；无可用本方法地图/checkpoint，因此本方法NVS双集合、TLS表面/FPS均未测，H_N未检验，A4未关闭。该失败不证明算法质量好坏。
- **身份及保存面板参照**：官方cam0 in23/out105，128面板左GT与身份交叉核验；`identity_manifest.json`、`identity_panel_verification.json`。官方保存GT/预测面板按指定虚拟320×240映射重采样，PSNR为20.31519/20.51251dB，SSIM为.614223/.590962（in/out），LPIPS未测；见 `eval/official_baseline_same_ray.json`。不是同协议新渲染/官方全相机复现，不证明cam0更易或out全面更好，不可据此宣布本方法领先。
- **相机/隔离仍缺**：原光度PSNR漏峰值255已勘误为18.39858950/18.57777547dB；保留 `offline_fixtures.json` 与新增 `offline_fixtures_errata.json`，不从PSNR选K或断言射线等价/不等价。真实相机/颜色/像素中心/世界链未闭；14数学/静态身份fixture不是物理门通过。执行级heldout标NOT_IMPLEMENTED/UNVERIFIED；无学习产物，不据此追认已发生学习泄漏。
- **独立参考预处理/前端背景**：TLS预处理28,718,341点（`geometry/tls_prepare.json`）不抵表面重建或F1/accuracy/completeness/Chamfer。M3DGR官方benchmark APE .145689875m、2787配对（`eval/m3dgr_benchmark_ape.json`）仅FAST-LIVO2背景、非同点IMU厘米精度，不给后端定位或反馈收益。No point只为空门观测，持续零状态根因未证。
- **独审关闭范围**：文书/派生字段/PSNR函数小CPU修复已关闭，非科学PASS；启动停止门FAIL、物理根因、真实相机/颜色/坐标与执行隔离缺口保留。未重跑128面板/大TLS/ROS/GPU补证。完整原合同与记录见 [归档](../research/archive/plan_history/plan_history_cross_d1_cpu_close_20261112.md)；原NVS/TLS/FPS任务未封板/未取消，下一条件式修复须用户批准，不能以CPU启动或资产取得视为完成。


## 25. CROSS-D1-R：第6/7次失败与时钟归因反证（2026-11-12 UTC，R）

**R，工程/诊断受限证据。** [Coder报告](graduation/cross_d1_r_report.md)、[返修](graduation/cross_d1_r_repair_response.md)、[Codex独审及定点关闭](graduation/cross_d1_r_review_codex.md)：全部文书/字段返修关闭、无剩余项，原REQUEST CHANGES为历史裁定；原失败、根因未知和科学缺口保留，不构成系统科学PASS或新执行许可。实际Coder为Go DeepSeek，独审/临时文书为Codex替代未恢复认证的Gemini；Sonnet新job d-a67a1c7d 120s/exit143无稿，[独立Codex备选](graduation/cross_d1_r_hypotheses_codex.md)/[Planner整合](graduation/cross_d1_r_planner_synthesis.md)按真实身份登记。

Oxford Spires Keble-04原首bag，请求源140s，official LIVO img_en1；本机RTX3060 Laptop 6GB，本轮无CUDA/训练、无学习seed结果。FE6 `recovery/attempts/20261112T120306Z_fe6` 实际181.669s、RGB/odom/cloud/state全0，有adapter toNSec API错误；FE7 `recovery/attempts/20261112T122415Z_fe7` 实际170.599s，adapter raw2784/virtual1392，derived286840225B仅1392RGB，无odom/cloud/state。真实单scan61802→60389/.00399388s仅证给定输入的预处理返回。路径均相对 `output/cross_dataset/oxford_spires/`；命令、冻结配置/binary绑定、monitor/watchdog/probe及kernel证据保留，前5次FAIL/缺冻结不抹，7个前端额度耗尽。

[官方Noetic roscpp实现](https://raw.githubusercontent.com/ros/ros_comm/noetic-devel/clients/roscpp/src/libros/init.cpp)的/clock使用独立internal queue/thread，反证“主不spin→clock必停→Rate死锁”通用解释。FE6关闭Rate栈仅是当时等待位置，FE7无存活期全线程栈；外部watchdog在12:24:32首值后停至12:26:50跳138.103源秒，probe81仅首末累计，不能声称外部持续健康、只有CPP失效。慢graph查询、无效publisher解析与candidate覆盖/迟取栈是已披露监测缺陷；rev3 WallRate/guard未构建运行，不作已验证修复。

内核host RAM OOM anon11919792KiB=11.36759949GiB已证，非CUDA OOM。全程raw payload约12.09698GiB仅量级，非OOM时队列深度/具体分配测量。两个synthetic clock小环境累计198/196回调、只保存首10样本，不证明真实场景连续时钟；第二次为无有证修正的普通复验/协议偏差。archive为构建后FE6前而非构建前冻结；fixture/sourceSnapshot额外hash如实保留不复算。12:50:42Z output12.696708GiB/free7.398708GiB仅当前盘点，非历史峰值。

无本方法checkpoint/NVS双集合/TLS表面/FPS；真实test/unknown消费隔离、9射线/世界坐标链仍未完成，不能从失败判VIO或GS质量。完整合同/实态见[归档](../research/archive/plan_history/plan_history_cross_d1_r_close_20261112.md)；[CLK-1待审](../plan.md#10-clk-1多端时钟与监督器定位待用户批准未派发)不等于执行授权，不以文书关闭封板原质量目标。

## [OXF-ENTRY] Oxford单seed受限NVS/TLS/render测量（2026-11-17 UTC）

本轮`closed_limited / accept_with_limits`：[执行报告](graduation/oxford_user_entry_run_report.md)、[Gemini初审原文](graduation/oxf_entry_review_gemini.md)、[独立Codex点闭](graduation/oxf_entry_review_codex_close.md)、[完整合同含补偿例外](../research/archive/plan_history/plan_history_oxf_entry_close_20261117.md#oxf-entry)、[closed dossier](../research/experiments/closed/OXF-ENTRY/meta.md)。接收以下限定测量，不升级现有动态/normal因果/多seed/全流程实时主张。

Oxford Spires Keble-04，RTX3060 Laptop6GB，TB1-static seed1，真实online provider/LatestK4/history按已记录处理壁钟1×释放；源137.6984055/140s partial，checkpoint004450/N423142，87实际准入训练相机。完整官方cam0留出128（in23/out105）、同virtual320/raw训练→official processed GT：all PSNR9.5082246dB、strictSSIM.2847086、LPIPS-VGG.6262178，in12.4953/out8.8539dB。5warmup不计，CUDA event render-only177.638/同步host175.361FPS，非在线全流程或前后端并发速度。

87实际训练相机expected-depth表面，alpha≥.5/depth[.3,60]m/stride2/voxel.02m、训练侧25m公共ROI、独立scale1 TLS链，recon1,565,845/TLS28,718,341点：accuracy均值.379762m、completeness1.538752m、Chamfer.959257m（双向均值平均，m非平方），F1@.05=.156734/@.10=.358736。此为G5独立几何读数，不是法向正则收益证明。

真实有效completed补偿4435/skip14/cancel1，旧2139/skip6，不以checkpoint4450/raw2145替代。有效checkpoint之后R4 TypeError、guard124的异常训练终态保留；CPU未来producer修复不回填4435个历史NULL occurrence，单步归属/跨阶段守恒unknown/insufficient。strict cloud入口mono未保存；raw/processed光度链未知，native NVS gauge不能当米制bbox，时间out不证明空间全未覆盖。已定位last-admitted pose参考耦合风险未在本轮修改、画质贡献未测。

原Planner误取消训练及用户唯一补偿责任/授权、3前CUDA失败、原2phase/350s合同保留；实际3CUDA，guard169.93316556与wrapper171s分列，旧精确exitunknown，严格保守累计353.170320234s<430，观测活动259.019525s不是精确总账。CPU归属/单位/测试入口返修和Architect最终waiver已关闭，不形成新GPU成功运行。未来[两张CPU卡](graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package)仅待审，未登记/执行，不以oracle增益/填白或新mask替换本轮成绩；约22dB×约5数据集的具体口径TBD不因本轮结案通过。2026-11-17按真实外接归档清单恢复5处原引用，当前new_broken=0；原审查当时的缺口事实不改，见[DEC-011](../research/decisions.md#dec-011-先恢复外接归档引用再提交git)。
