# 论文结论与证据账本

## 1. 用途与维护规则

本文档持续汇总未来论文可用的结论、数据、负结果和图表素材。它不是实验日志，也不因实现已存在而确认算法有效。每个阶段完成或被否决后，执行 agent 必须更新对应条目；Planner 根据 `plan.md` 验收后调整证据等级。

证据等级固定为：

- **P（Planner 已验收）**：可用于论文的方法背景、系统事实或实验结果，但仍须保留适用范围。
- **R（待评审）**：已有实现或产物，尚未由 Planner 按当前步骤门槛验收。
- **H（历史参考，需重验）**：旧实验存在配置、划分或元数据问题，只能形成待验证假设。
- **U（未验证）**：没有足够数据，不得写成项目贡献或实验结论。

新增数值必须同时记录实验 ID、数据切片、seed、硬件、命令或配置、原始产物路径和失败样本。不同切片、分辨率、seed 或硬件的数据不得直接横向比较。

## 2. 论文范围与当前主张边界

目标系统订阅 FAST-LIVO2 的 RGB、世界系当前帧配准点云和位姿，在线训练静态 2DGS 地图；利用低计算量的时空证据产生动态体素，保护 GS 地图，并同步删除 FAST-LIVO2 的 LIO `voxel_map_` 与 VIO `feat_map`/关联 feature 中的历史动态内容。

当前实验只支持 M3DGR `Dynamic01.bag` 中**持续移动物体**这一范围。以下主张均为 **U**：暂静后复动目标可被可靠删除、跨数据集泛化、VRPN 真值可直接用于 ATE、历史地图同步删除安全有效、RTX 3060 6 GB 上完整系统达到 30 FPS。

## 3. 已验收的阶段 0 证据

| ID | 等级 | 可支持的结论与数据 | 适用范围与限制 | 原始证据 |
|---|---|---|---|---|
| E0-01 | P | 原始 `Dynamic01.bag` 时长约 175.16 s；`run_002` 含 526 个 keyframe、1667 个 pointcloud，序列约 174.2 s | 单个公共数据集；replay 是系统衍生产物，不是独立数据集 | `docs/dataset_registry.md` |
| E0-02 | P | 单次稳定窗口中派生话题约为 RGB 20 Hz、pose 20 Hz、cloud 40 Hz；样本数分别为 3466、3467、6933 | dirty FAST-LIVO2 commit `b145cbdd581...` 的一次运行；不是原始传感器频率 | `docs/stage0/dynamic01_runtime_topics.json` |
| E0-03 | P | RGB-pose header 最近邻差 median 8.98 ms、P95 27.24 ms；RGB-cloud median 0.027 ms、P95 0.0448 ms | FAST-LIVO2 用发布时间重写 header；只能说明派生消息发布时间关系，不能证明源观测同步 | 同 E0-02 |
| E0-04 | P | cloud 空帧 78/6933，约 1.125%；同一话题交替出现 LIO-only 8 字段和 VIO-processed 7 字段 schema | 仅当前本地 FAST-LIVO2 修改版本；后续解析必须兼容两种 schema | 同 E0-02、`docs/system_contract.md` §7 |
| E0-05 | P | 526 帧运行内参投影检查通过，最大数值误差约 `4e-12 px`；FAST-LIVO2 `Rcl/Pcl` 数值交叉核对一致 | 证明实现内部的数值与方向约定闭合，不是独立物理标定精度证明 | `docs/stage0/calibration_closure.json` |
| E0-06 | P | 12 个确定性候选中 kf 45/155/232/342 通过 saved-depth 与重新投影 depth 交叉比较；overlap 分别为 703/1121/1473/838 px，median residual 约 `0.086-0.197 um` | 两张 depth 共享 pose、内参和软件假设；只支持软件闭环一致性。7 个候选 overlap<50、1 个缺 depth 被排除 | 同 E0-05、`review.md` §G |
| E0-07 | P | `run_002` 中 404/526 帧满足 `dt<0.3 s`，122 帧被排除；523/526 帧含 `lidar_depth` | 排除集中在后段，最大最近点云时间差约 30 s；不得将全序列视为稳定深度源 | `docs/dataset_registry.md`、`docs/stage0/calibration_closure.json` |

## 4. 候选实验切片

| 切片 | 等级 | 范围与已知数据 | 进入实验前仍需确认 |
|---|---|---|---|
| S-01 | P（时间/depth 条件）；U（静态语义） | kf 50-149，约 30 s；100/100 通过 `dt<0.3 s`，100/100 含 depth | 逐帧视觉确认不存在显著动态遮挡，才能称为静态基线切片 |
| D-01 | P（时间/depth 条件）；U（动态语义） | kf 150-299，约 49 s；150/150 通过时间门控并含 depth | 人工确认持续运动区间；抽取代表帧制作 2D mask，必要时生成深度支持的 3D 参考 |

`run_001` 点云时间戳全零，禁止用于时序、深度门控或动态体素结论。

## 5. 已验收前置与历史结果

### 5.1 S1-preflight / S1-preflight-R1（P）

commit `fecbbfe` 的配置落盘修复、CPU 测试和 `output/S1_preflight_cfgcheck/slam_cfg.json` 已由 Reviewer 核对：记录值为 M3DGR 607.8 系标定经一次 0.5 缩放后的 fx/fy≈303.9，输入为 320x240，未出现旧 458.654 系值。`archive/s1_preflight_scope/` 的旧 pyc 指令级比对还支持“改动限于标定记录路径”。

S1-preflight-R1 已由 Planner 于 2026-08-17 验收：正向检查真实经过 `train_slam.py` offline replay 配置和 5 个 Camera 构造，在训练前退出 0；Camera、calibration record、`slam_cfg.json` 顶层和嵌套 renderer 内参四方一致。空切片负向检查退出 1，CPU 回归通过。原始产物为 `output/S1_preflight_r1/s1_r1_report.json`、`output/S1_preflight_r1_neg/s1_r1_report.json` 和两目录内的 `slam_cfg.json`。该证据只支持配置落盘与软件相机构造一致，不独立证明真实物理标定精度，也不是训练质量结果。

### 5.2 旧 REV baseline（H）

`output/REV_BL01_baseline` 的 iteration-20 gate fail 与完整训练质量必须分开：旧记录显示 8000 步期间 held-out PSNR 约在 17.8-18.4 停滞，但其 `slam_cfg.json` 错记 EuRoC 系内参，且既有评估还存在历史划分问题。因此只能形成“当前在线训练质量可能受限”的重验假设，不能作为方法优劣或阶段 1 baseline 的论文数据。详见 `docs/stage0/rev_baseline_errata.md`。

### 5.3 历史负结果假设（H）

- 纯单帧 2D residual mask 可能在 ghost 被静态地图吸收后自我失效。
- 加长窗口可能增加动态观测冲突并加重 ghost/smear。
- 全局增量训练可能受 pose 漂移、时间同步误差、点云厚壳和局部覆盖不足共同限制。

这些观察来自历史开发总结，尚未在正确配置、固定切片、固定 seed 和量化指标下重验。论文可以据此设计消融，不能将其直接写成已证实结论。

## 6. 论文实验矩阵与缺口

| 论文问题 | 最低对照与指标 | 当前缺口 |
|---|---|---|
| 小静态窗口能否稳定训练？ | 多个小窗口；PSNR/SSIM/LPIPS、Gaussian 数、显存、迭代延迟、失败帧 | **已关闭（S1.1-R2 通过，2026-08-31）**：W-C/W-D 两窗口 × 多 seed 可复现，退化现象已归因 densify 首轮，范围限定见 §8 |
| 增量滑窗是否优于静态窗口？ | 相同切片/seed/预算；质量曲线、摄取尖峰、帧进出时尺度稳定性 | **已关闭（S2.1 通过，2026-08-31，范围限定"离线 replay、渐进填充、点云冻结"）**：W-C/W-D 均值回退 ≤0.15 dB，无摄取尖峰，见 §9 |
| 动态候选是否有效？ | 关闭/2D residual/depth 门控；人工 mask precision/recall、覆盖率、静态误伤率 | **已关闭（S3→E-A1 通过，2026-09-06）**：选项(a)语义路径（YOLOv8+residual AND）combined P=0.654/R=0.814/voxelP=0.161（vs baseline 0.132/0.819/0.092），静态FP−96%；选项(b)dense depth（E-B1+分支D）precision未改善已关闭；见 §11 E-A1 |
| 时序体素是否抑制 ghost？ | 无时序/多次命中/5 s TTL 门控；体素 precision/recall、ghost 指标、时延、更新率 | **已关闭（阶段 4，2026-09-09）**：E-T4-R3 判"按冻结条款应为无结论"（B 臂末帧 high_hit=546<1000，事后改判据不采纳；A/B 评估口径不对称+三变量同改，因果不可用）；阶段 4 永久关闭，登记为"当前两轮预注册协议下，复合 5 s TTL 时序体素策略未能提供可用于论文的独立因果证据"，不做进一步网格重测 |
| GS 保护策略哪种更稳？ | 无保护/loss mask/软衰减/硬删；静态质量、ghost 指标、可恢复性 | **已通过（阶段 5，有条件，2026-09-15）**：loss-mask（Arm-1）静态背景改善（GT 静态 +0.149 dB、未触静态 +0.336 dB、held-out nonmask +0.059 dB）且 ghost 减少占优（用户标注 14 improved vs 4 worsened，78% vs 22%）；软衰减/硬删（Arm-2/3）静态质量大幅失败（−2.50/−4.39 dB）。**证据范围严格限定**：D-01 kf150-299 同窗、离线固定 2D 掩膜（E-A1 combined_d5）、loss-mask 策略；不外推到在线 ROS、3D 体素可信度、FAST-LIVO2 地图清理 |
| 前端过滤与历史删除是否改善系统？ | 同 bag 重复 A/B；ATE、拒点率、静态约束退化、运行时间、引用一致性 | VRPN 时空对齐未验证；删除协议未实现/验收 |
| 是否满足实时部署？ | RTX 3060 6 GB；优化 FPS、渲染 FPS、动态更新 Hz、删除 Hz、端到端 P50/P95、峰值显存 | **已关闭（阶段 6/H6 未通过，2026-09-17）**：真实在线闭环（sim-clock，两次独立 run，commit `aa2557b`，`docs/stage6/s6_analysis.md`）主循环 FPS 中位 14.1/14.4 Hz，远低于有据的 ≥30 FPS（`docs/metrics_protocol.md §4`），可复现（相对差 2.08%）；动态更新 `voxel_source_hz` 1.1/1.0 Hz，因 8–12 Hz 目标区间本身无追溯依据（plan.md §12.1），**记为无结论，不判失败**；四发布者 hz/时间戳/frame_id 通过，但 `dynamic_voxels` 内容因发布前门限恒为空清云（登记限制）；显存不 OOM（峰值 2197/2145 MiB）。判定详见 plan.md §12.2；阶段 7 不得激活 |

建议论文图表至少包括：系统数据流与双速率结构图、标定/时间门控示意、静态窗口收敛曲线、窗口长度消融、动态 mask/3D 体素定量与可视化、ghost 清理前后对比、前端 ATE/拒点率表、RTX 3060 6 GB 延迟和显存分解表。任何图表都必须能追溯到机器可读原始产物。

## 7. 更新记录

| 日期 | 阶段 | 更新 | Planner 状态 |
|---|---|---|---|
| 2026-08-16 | S0.3 后 | 建立证据账本；录入阶段 0 已验收事实、候选切片、历史负结果和论文实验缺口 | 已建档；不改变 S1-preflight 状态 |
| 2026-08-16 | S1-preflight review | 录入正确配置数值、CPU 测试和独立改动范围证据；保留行为级集成缺口 | R；S1-preflight 暂不通过，进入 S1-preflight-R1 补证 |
| 2026-08-17 | S1-preflight-R1 | 正/负行为级集成检查与 CPU 回归通过；四方内参一致，旧内参不存在 | P；关闭 B-3，激活 S1.1 静态局部 baseline |
| 2026-08-31 | S1.1-R2 T5 重跑/T6a/T6/T7/T8/T9 | 见 §8（Coder 执行，Planner 未验收） | R；S1.1-R2 是否通过由 Planner 依据 plan.md §7.11.7 裁定 |
| 2026-08-31 | S1.1-R2 Planner 独立核验（T10/T11/T12 完成） | §8 数值全部经 Planner 独立重算/重跑确认；范围限定见 §8 前言 | **P**；S1.1-R2 通过；阶段 2 解锁 |
| 2026-08-31 | S2.1 方案 A Planner 裁定 | W-C/W-D 均值回退 ≤0.15 dB，无摄取尖峰，点云冻结经 Planner 独立核验全 6 run；W-D seed 极差 0.615 dB 归因明确；范围：离线 replay、渐进填充、点云冻结。新增 §9。 | **P**；S2.1 通过；阶段 3 解锁 |
| 2026-09-01 | S3 T3-1 准备产物 | D-01（kf150–299）按每 10 帧导出 15 个 RGB/深度对，生成接触表和标注模板；模板已有用户填写的动态/静态标签及 9 个 LabelMe 框文件，但来源核验、像素级评估和 3D 体素统计尚未完成 | **R/U**；仅证明标注准备已完成，不支持动态检测性能结论 |
| 2026-09-02 | `plan.md` 修复（工作树异常） | `plan.md` 在一次工作树异常中被回退到不含阶段 2/3/4 的更早快照；Planner 已按本文件 §8–§11、`docs/stageN/*.md`、`review.md` 逐条核实，重新补全 `plan.md` §7.11.12/§8/§9/§10/§11；阶段 3/4 历史子章节的原始编号与逐字措辞未能字面复原，已在 `plan.md` §9 前言与 §13 注明 | 无新证据产生，本行仅记录文档完整性修复；各阶段裁定状态不变 |
| 2026-09-02 | `plan.md` §0 新增阶段压缩规则并对已通过阶段执行压缩 | 新增"阶段压缩规则（节省上下文）"：已通过阶段须先逐段原文迁移到归档文件，确认可打开且完整后，`plan.md` 内才压缩为阶段名称+工作概况+归档链接。已对阶段 0（原 §6）、阶段 1/S1.1-R2（原 §7）执行首次压缩，完整原文分别原文迁移至新建的 `docs/stage0/s0_full_protocol_history.md`、`docs/stage1/s1_1_full_protocol_history.md`；阶段 2（§8）沿用已有的 `docs/stage2/*.md` 归档，仅裁剪 `plan.md` 内文本。阶段 3/§9、阶段 4/§10 均非"已通过"阶段，未压缩，保留完整明细。 | 无新证据产生，仅文档结构变更；各阶段裁定状态不变 |
| 2026-09-02 | R-B 调研完成（选项 b LiDAR 引导深度补全） | Research agent 完成文献调研，产物 `docs/stage3/rb_depth_completion_survey.md`（577 行）。5 个候选方法（EfficientPENet/LRRU/CompletionFormer/PENet/SPNet），4 个有开源代码+预训练权重。实时性：EfficientPENet 满足（20.51ms@48.76 FPS）。覆盖率：论文未报告百分比，但 KITTI 深度补全标准为稠密输出（从 ~5% → >90%）。精度：KITTI RMSE 631-730mm。**关键风险**：(1) 传感器不匹配（高）——所有方法在 Velodyne 训练，Livox NRCS 泛化未知；(2) 静态边缘放大（中-高）——RGB 纹理引导在静态边缘输出高置信度稠密深度，体素累积误报可能加剧（precision 从 0.092 进一步降低）；(3) 动态物体深度可信度不确定（中）。Planner 裁定：**有条件可行**，需前置零样本测试（R-B-PILOT）验证 Livox 适配性（RMSE <0.5m, 覆盖率 >20%）；通过则进入完整实验，失败则放弃选项 (b)。 | **R/U**（待前置测试）；调研本身为 P 级（文献证据充分），但选项 (b) 整体可行性仍为 U（Livox 泛化未验证）；详见 `plan.md` §10.5 |
| 2026-09-02 | review.md §AE/§AF 复核意见集成到规划 | §AE 独立确认 Y-2 anchor gate 失败（66.67% < 80%），E-Y2 前置不满足，正式 P/R 无结论，不得包装为通过或激活阶段 4。§AF 确认 C-15.2 深度 loss 消融主要证据已交付（几何 RMSE 1.172 vs 2.001m，RGB PSNR 差 -0.166 dB），但 1e-6 验收因实现偏差未严格满足。对 R-B-PILOT 影响：Y-2 失败和 Stage 3 主路径失败进一步强化 R-B-PILOT 必要性，单帧 1.1% 覆盖率是根本瓶颈；C-15.2 证明 depth loss 有利于几何，与深度补全可行性正交；review.md 单 model 单 seed 限制提醒适用于 R-B-PILOT。`plan.md` §10.6 已更新集成意见。 | R（规划更新）；不改变 R-B-PILOT 执行协议，但明确其为当前唯一活跃探索路径 |
| 2026-09-02 | R-B-PILOT C-PILOT-1 数据准备完成 | 从 D-01 kf150-290 提取 15 帧（每 10 帧）：RGB PNG 320×240、稀疏深度 NPY (240,320) float32、可视化 PNG、metadata.json。覆盖率统计：均值 1008 点/帧（1.31%），范围 121-1575 点（0.16-2.05%），深度范围 1.11-9.77m。格式转换：原始 inf→0（标准深度补全输入）。验收：15/15 RGB 完整、15/15 sparse NPY 完整、所有帧含非零 LiDAR 点、metadata 有效、无损坏文件。产物：`output/rb_pilot/input_data/`（46 文件）、`output/rb_pilot/C-PILOT-1_completion_report.md`（130 行）。 | **R**（数据准备）；验证通过，C-PILOT-2 已解锁 |
| 2026-09-02 | R-B-PILOT C-PILOT-2/3/4 完成，判定中间状态 | LRRU-Base 零样本推理完成（C-PILOT-2: 环境配置+DCNv2 编译，C-PILOT-3: 15 帧推理，C-PILOT-4: 可视化+伪影检测）。量化指标：覆盖率 100%（15/15 帧稠密输出），RMSE 0.267m（均值，<0.5m 门槛），MAE 0.075m，推理 113ms/帧，无 Velodyne 条纹/网格。**用户人工复核（15/15 帧）：边缘明显外扩/糊，深度不贴合物体轮廓**。门槛判定：覆盖率✓、RMSE✓、规则伪影✓、边缘贴合✗。**最终判定：中间状态** → 分支 C（测试 PENet 对照）。关键发现：覆盖率从 1.31% → 100% 突破瓶颈，NRCS 泛化基本可行，但边缘外扩/糊可能放大阶段 4 失败根因（静态边缘几何锁定）。产物：`output/rb_pilot/pilot_results.json`、15 帧稠密深度、`docs/stage3/rb_pilot_report.md`（152 行）。 | **R**（中间状态，待 PENet 对照）；量化门槛已达成，唯一障碍是边缘贴合质量；不改变"选项 (b) 可行性待验证 U 级"状态 |
| 2026-09-03 | E-B1 启动（Planner 裁决进入完整实验） | R-B-PILOT 中间状态后，Planner 裁决**有条件通过，进入 E-B1**。裁决理由：(1) 核心价值已验证（覆盖率突破瓶颈，NRCS 泛化可行），(2) 分支 C（PENet 对照）成本效益不足（无法量化边缘影响是否致命），(3) 边缘影响需在完整流程中量化（D-01 全窗 + 体素后 P/R），(4) 单模型单 seed 限制可接受（前置测试阶段）。E-B1 协议：假设用 LRRU 稠密深度替代稀疏 LiDAR，D-01 全窗 150 帧训练，边缘区域单独统计，通过线为 combined 2D precision ≥0.3 且体素后 precision ≥0.15 且边缘 precision ≥0.2。任务：C-B1-1（补全 135 帧 LRRU 推理），C-B1-2（训练 + 三种 mask 提取），C-B1-3（边缘专项 P/R），C-B1-4（体素后 P/R）。Timebox 3 天。**数据源澄清（review.md §AG）：实际使用 run_003（manifest-deduped），文档中 run_002 为历史命名不一致。独立稠密 GT 不存在（§AH）。** `plan.md` §9 已创建完整协议（文件曾被回退，2026-09-03 重新写入）。 | R（规划裁决）；E-B1 进行中，C-B1-1 已解锁 |
| 2026-09-03 | E-B1 执行完成 + 路径 B（C-B1-3-R1）执行 + Planner 正式裁定 E-B1 失败，激活分支 D | C-B1-1 至 C-B1-4 全部产物完成（`output/eb1/`）。**量化结果（15 帧 pooled）**：combined 2D P=0.180（<0.2 失败线）、R=0.574（115× 改善）；edge P=0.011（原始，定义偏离）；voxel P=0.101（>baseline 0.092，<0.15 通过线）、R=0.985。**C-B1-3-R1 修正后**（`output/eb1/C-B1-3-R1_edge_metrics.json`）：FP 定义改为 `pred & ref`（ref interior only），edge P=0.041，仍 < 0.1 失败线。**Planner 正式裁定（2026-09-03）**：E-B1 在有效评估口径下确认失败；combined 2D P=0.180 < 0.2 且 edge P=0.041 < 0.1，双触发失败线；跳过路径 C（体素参数偏离影响有限）；**激活 §9.11 分支 D（边缘专项处理）**。阶段 3 保持进行中，阶段 4/5 不激活。归因：LRRU 边缘外扩 + dense depth gate 全图覆盖引入海量 FP；覆盖率突破与 recall 改善（combined 0.005→0.574）真实但 precision 未改善。 | **R**（Planner 已裁定；E-B1 失败确认；分支 D 已激活；等待分支 D 任务执行） |
| 2026-09-04 | 分支 D 执行完成 + Planner 正式裁定分支 D 未通过，关闭分支 D，转向选项 (a) | **8 配置网格完成**（`output/eb1/branch_d/`）：bl_repro（基线复现与 E-B1 一致）+ D-1 erosion×2 + D-2 梯度过滤×3 + D-3 depth 阈值×2。**最优配置 d3_t10**（depth_thr=1.0）：combined 2D P=0.238/R=0.353、edge P=0.040/R=0.251、voxel P=0.132（唯一跨 0.12 通过线）/R=0.926；静态 FP −59%（100161→41396）。**无配置满足 §9.11 通过线**（放宽线：2D P≥0.25 且 edge P≥0.15 且 voxel P≥0.12；原线：2D P≥0.3）。**核心发现**：(1) D-3 唯一有效单变量（2D P +0.058, voxel P 破 0.12），D-1 提升 P 但伤 R 与 edge P，D-2 梯度过滤确认无效（LRRU 外扩是平滑渐变 <0.2 m/px，梯度检测物理上找不到）；(2) edge P 全网格 [0.034, 0.041] 完全不敏感；(3) **R1 边缘口径结构性互斥**（新证据）：pred∩ref 计为 FP，数学上"edge P≥0.15 且 2D R≥0.3"几乎互斥（R 窄带 0.30-0.33）。**Planner 四条裁决（2026-09-04）**：(1) 接受 R1 口径，记录互斥为固有限制，不重算；(2) 接受 voxel 协议偏离（与 E-B1 同协议诊断），不重跑；(3) 选择路径 A：关闭分支 D，转 §9.6 选项 (a) 语义/光流漏斗；(4) 归因修正为"边缘外扩 + 全图门控 + 评估口径共同作用"。**最终判定**：分支 D 在预注册网格下未找到可行配置，关闭；选项 (b) dense depth 路径（E-B1 + 分支 D）未通过；阶段 3 保持进行中（待选项 (a) 执行），阶段 4/5 不激活。 | **R**（Planner 已裁定；分支 D 未通过确认；选项 (a) 待激活；适用范围：D-01 单片、LRRU 零样本、R1 口径、离线 unordered voxel） |
| 2026-09-04 | 选项 (a) 激活：优先语义路径（YOLOv8），光流作为备选 | **Planner 决策**：优先执行选项 (a-1) 语义路径（YOLOv8 人检测 + residual AND），光流（RAFT）作为备选（仅当语义未通过时启动）。**理由**：YOLOv8n 实时性可行（~5-8 ms/帧），COCO 预训练人检测 AP>0.8（precision 上限明确），实现简单（零样本测试成本 < 1天）。**两阶段协议**：(1) R-A1-PILOT（零样本前置测试，15 帧，门槛 P≥0.7 且 R≥0.5）；(2) E-A1（完整实验，150 帧，通过线 2D P≥0.3 且 R≥0.5，voxel P≥0.15）。**假设**：YOLOv8 语义先验比 dense depth gate 更干净（不受 LRRU 边缘外扩污染），与 residual AND 后 precision 因语义过滤提升。**对照基线**：S3.1 residual-only P=0.132/R=0.819，E-B1 P=0.180/R=0.574，分支 D 最优 P=0.238/R=0.353。协议详见 `plan.md` §9.15。 | **U**（选项 (a) 已激活，R-A1-PILOT 待执行） |
| 2026-09-06 | R-A1-PILOT 执行完成 + Planner 裁定对 §9.15 失败线一次性例外，放行 E-A1 | **量化结果（15 帧 pooled）**：pooled P=0.4706/R=0.8889（tp=8,fp=9,gt=9），dynamic-only P=0.5333，AP50 均值=1.0，稳态时延 7-8ms/帧。**按 §9.15 冻结门槛字面判定：失败**（P=0.4706<0.7）。**用户逐帧核验后的归因**：9 个 FP 中 6-7 个为参考语义外的静止人真实检测（非误检）、2 个纹理误检（kf170/200，conf≤0.32）、1 个嵌套重复（kf270，uncertain）；17 个检测中 15 个落在真实人体上；唯一真实召回损失为 kf240（运动人被邻近静止人遮挡漏检）。**结论**：检测器泛化能力合格（R=0.889、AP50=1.0），P 低主因是标注协议语义边界（静止人不计入参考 GT），非 YOLO 泛化性不足。**Planner 裁决（2026-09-06）**：不按字面转 R-A2-PILOT；对 §9.15 失败线判定一次性例外，有条件放行 E-A1。理由：(1) 失败线本意筛"泛化不足"假设，已被 R/AP50/命中率反证；(2) 光流备选同样无法区分静止/动态人且无类别语义，预期更差；(3) "静止人被 residual 滤除"是 E-A1 本身要验证的机制，用无法验证该假设的前置测试否决 E-A1 是循环论证；(4) 例外代价有界（2 天）。**强制约束**：R-A1-PILOT 结果永久记录为字面失败（不改判）；E-A1 须新增 4 项追加实测（semantic∩residual 交集统计、kf240 类遮挡 FN 模式、bbox 膨胀 5px 对照、GT/pred 像素边界统一）；E-A1 未达其自身通过线则立即转 R-A2-PILOT，不再二次例外。详见 `plan.md` §9.16。 | **R**（Planner 已裁定例外放行；E-A1 待执行；R-A1-PILOT 本身结果仍为 U/失败，不作为选项(a)通过证据） |
| 2026-09-06 | E-A1 执行完成 + Planner 裁决正式通过，选项(a)语义路径完成，阶段3关闭，阶段4条件性预案 | **量化结果（15帧pooled，d5=膨胀5px主变体）**：combined 2D P=0.6538/R=0.8139/F1=0.725（vs S3.1 0.132/0.819，E-B1 0.180/0.574，分支D 0.238/0.353）；static FP 3886 px（vs E-B1 100161，**−96%**）；edge P/R(R1)=0.033/0.472；voxel P/R/F1=0.161/0.935/0.275（vs E-T4 0.092/1.0/0.169，E-B1 0.101/0.985/0.183，分支D 0.132/0.926/0.247），high_hit=21402。**按预注册判定线：通过**（P≥0.3✓ R≥0.5✓ voxelP≥0.15✓）。**强制项实测**：(1)静止人过滤验证→**假设证伪**：静止人框res-cov 0.72-0.88与动态人0.81-0.94同量级，"自然滤除"**不成立**，precision收益来自面积约束（residual 30%→combined 9%）；静止人FP占46%。(2)kf240类FN→**像素级缓解**：bbox IoU=0.138（漏检）但combined覆盖GT=0.876（87.6%），代价FP 3480px。(3)dilation 5px vs 0px→整体F1差异小（0.725 vs 0.737），但edge R显著（0.472 vs 0.164，**×2.9**）。(4)裁剪约定统一为[0,319]×[0,239]含端点。**Planner裁决（2026-09-06）**：E-A1在限定范围内正式通过，选项(a)视为完成。理由：量化门槛全满足（P改善**3.6×**，R保持0.81，voxelP **首破0.15**），静态FP−96%；静止人假设虽证伪但不影响结论有效性（精度收益来自面积约束，实测支持）；相对其他路径优势明确（vs depth门控recall +162×，vs E-B1 precision +3.6×）；残余风险已明确边界（同窗评估/离线unordered/单seed/静止人语义边界）。**裁决条款**：(1)证据登记**P级**但须限定适用范围（同窗多传感器辅助/离线unordered voxel/单seed零样本/静止人假设证伪须写入论文）；(2)**阶段3正式关闭**（选项a完成，选项b已关闭§9.13，选项c不启动）；(3)**条件性激活阶段4预案**（E-A1 voxelP=0.161>0.15满足进入条件，但协议差异需重审假设；方案A轻量ghost指标/B完整E-T4重测/C暂缓补强，待Planner后续单独裁决，Coder不得自行启动）；(4)论文矩阵更新："动态候选"已关闭（E-A1通过），"时序体素"预案待裁决。**适用范围**：D-01持续移动物体/离线replay/同窗辅助渲染（T7≤0.14dB）/离线unordered voxel/单seed零样本/静止人语义边界/5px经验值。**不适用**：跨场景/独立测试集/RGB-only新视角/在线ROS/严格时序/静止人自然滤除/边缘质量通过（edgeP=0.033受R1限制）。详见`plan.md`§9.17。 | **P**（Planner已裁决通过，须标注适用范围与不适用声明；阶段3关闭；阶段4预案待裁决；静止人假设证伪须写入论文） |
| 2026-09-06 | 阶段4方案B（E-T4-R2完整重测）激活 | **Planner裁决（2026-09-06）**：选择方案B（完整E-T4重测），理由：(1)E-A1 voxelP=0.161首次跨0.15但使用LRRU dense+unordered，与原E-T4（LiDAR稀疏+ordered）差异巨大；(2)需验证"更好的种子（combined P=0.654）+真实时序参数"能否实现H1（时序累积/衰减滤除静态误报）；(3)方案A（轻量ghost指标）无法回答核心问题，方案C（暂缓）推迟关键验证。**冻结方法**：Seed=E-A1 combined mask（d5膨胀5px，150帧），深度=LiDAR稀疏（覆盖率1.1%，从S3_D01_train iter1000提取），体素=voxel_size 0.1m/min_hits 3/max_age 5.0s/span 0.01/ordered True。**冻结判定线**：通过=voxel P≥0.161（不低于E-A1 unordered）且R≥0.8且static FP不显著高于E-A1（3886px）；中间状态=P≥0.15且<0.161（时序有轻微负收益但达标）；失败=P<0.15或R<0.7或static FP显著高于E-A1。**Timebox 3天**：Day1数据准备，Day2体素累积，Day3评估与判定。**下一步决策**：若通过→阶段4正式通过，进入阶段5（GS保护策略）；若中间状态→Planner裁定；若失败→阶段4记为否定证据，论文矩阵"时序体素"记为否，转阶段5。协议`docs/stage4/et4_r2_protocol.md`（已预注册冻结，2026-09-06）。边界：继承E-A1边界（D-01同窗/单seed零样本/静止人语义边界）+新增（深度固定LiDAR稀疏/时序固定half-life=5+ordered/离线replay与ordered兼容性/不外推在线ROS）。 | **已被 2026-09-09 行取代**（协议前提错误，见下行） |
| 2026-09-09 | E-T4-R2 结果 + Planner 裁决"协议前提失效，无结论"；E-T4-R3 重新预注册 | **E-T4-R2 结果（Reviewer §AM 独立复现）**：total cells=197，high_hit=0，voxel P=0/R=0（TP=0, FP=0, FN=103954），seed_points 精确和 13670（mean 91.13/帧，55 帧为 0），深度有效覆盖率 0.9792%，0 乱序拒绝。**前提错误（Planner 接受）**：(1) 协议称"深度=LiDAR 稀疏，与原 E-T4 相同"，事实原 E-T4 用渲染 surf_depth（kf150 seed 40522，约 440×），且协议引用的 npz 路径不存在，Coder 事后改用 keyframes lidar_depth；(2) 原 E-T4 亦为 ordered=False，R2 同时改了 seed 与 ordered；(3) DynamicVoxelMap ordered 模式是 5 s TTL 保留窗口+过期删除，无半衰期衰减权重。另：lidar_depth_dt=0.0 为门控结果非实测同步；脚本非 CPU 可执行；summary 无生成脚本；13661/1.1%/3586 三处数值不精确（应为 13670/0.9792%/3886）。**Planner 裁决**：E-T4-R2 判无结论，不判 H1，阶段 4 不关闭，阶段 5 不激活。字面结果永久保留为**工程结论**："稀疏 LiDAR 通道（0.98% 覆盖）在 0.1 m/min_hits=3 下种子不足，不可用于体素累积"；**不登记为时序体素否定证据**。协议错误责任在 Planner。**E-T4-R3 预注册**（`docs/stage4/et4_r3_protocol.md`，2026-09-09 冻结）：两臂，唯一变量 ordered；臂 A = combined_d5 + surf_depth + unordered（对照兼前提检查，与 E-A1 P 差 ≤0.05）；臂 B = 同 + ordered + max_age 5.0 s + span 0.01，逐评估帧快照评估；通过 P≥0.161 且 R≥0.80 且 static voxel FP ≤ 臂 A（E-A1 voxel 口径基线 86198 px）；中间 0.15≤P<0.161 或 0.70≤R<0.80；失败 P<0.15 或 R<0.70 或 static FP>臂 A；无结论 任一臂 high_hit<1000 或臂 A 与 E-A1 P 差>0.05。命名统一为"5 s TTL"。Timebox 2 天。 | **U → 进行中**（E-T4-R2 无结论；E-T4-R3 协议已冻结，Coder 执行，结果交付后 Planner 裁决；阶段 4 保持进行中） |


| 2026-09-15 | 阶段5（E-B2）通过（有条件）+ H2 判定 | **用户标注（18帧）**：Arm-1 better=11, same=3, worse=4, inconclusive=0 → improved(14>4, 78% vs 22%)，满足§11.5 ghost改善门槛（前值modified better+same>worse）。**T-B2-3分层证据**：Arm-1 GT静态PSNR +0.149 dB、未触静态+0.336、held-out nonmask +0.059（SSIM −0.020），唯一静态非负臂；动态区PSNR −1.410（gt_dyn）到−4.257（uncovered dyn），代价集中在动态区符合loss-mask设计；held-out总体−0.485 dB（中间档0.3--0.6）。**Planner判定（2026-09-15）**：H2通过（有条件）。理由：(1)静态背景质量改善非退化（SLAM地图核心价值）；(2)ghost减少明确且占主导（14 vs 4）；(3)动态区退化是loss-mask设计权衡非失败（排除动态监督换静态纯净）；(4)权衡符合设计目标（牺牲动态拟合换静态清洁）。**"有条件"边界（§11.7）**：D-01 kf150-299同窗/离线固定2D掩膜（E-A1 combined_d5）/loss-mask策略/单seed单窗口；**不适用**：在线ROS/3D体素置信度/跨场景/FAST-LIVO2地图清理。Arm-2（soft decay −2.50 dB）/Arm-3（hard prune −4.39 dB）远超0.6 dB失败线且未触静态退化大于误报区（全局轨迹破坏），不推荐。详见`plan.md`§11.8。 | **P（有条件）**（Planner已判定通过；须标注适用范围与不适用声明；解锁后续阶段6/7/8待用户决策） |
| 2026-09-17 | 阶段6（E-S6）关闭（未通过）+ H6 最终裁定 | **真实在线闭环两次独立 run**（sim-clock，commit `aa2557b`，`docs/stage6/s6_analysis.md`，前一轮 wall-clock `3f6ed7d` 因计量/在线时间戳/gate③判定缺陷被 review.md §AW/§AX 拒收后返工重跑）：**门槛①主循环 FPS 中位 14.1/14.4 Hz**（p10 11.0/10.2，覆盖率0.92，无长停顿掩盖），远低于有据的 ≥30 FPS（`docs/metrics_protocol.md §4`），两次独立可复现（相对差2.08%），可归因于系统行为（iter_ms 60–70ms计算受限、FAST-LIVO2同机竞争、pointcloud_queue_full/low_motion_drop/pointcloud_extend持续出现）。**门槛②`voxel_source_hz` 1.1/1.0 Hz**，落8–12Hz区间之外；因该区间本身无追溯依据（`plan.md`§12.1裁定4），**正式判定无结论而非失败**。**门槛③通过附登记限制**：四发布者hz>0、10/10 stamp严格递增、frame_id=camera_init，但`dynamic_voxels`内容因发布前门限0.1s（源时间前进慢，latency中位1.59/1.52s）恒为空清云。**门槛④不OOM**，峰值2197/2145 MiB。**Planner裁决（2026-09-17，见`plan.md`§12.2）**：H6未通过——门槛①的失败已单独构成充分依据（阈值有据、两次独立复现、可归因于系统行为，非口径歧义或数据质量问题），门槛③④通过或门槛②无结论均不能抵消。阶段6关闭定性为"协议premise已清白后测得的干净负结果"（区别于阶段4的协议前提缺陷式关闭）。**阶段7不得激活**。前进路径（隔离优化重跑/改目标重新注册/接受负结果停止投入）留待用户决定。 | **F**（Planner已判定未通过并关闭；阶段7锁定；用户决策见`plan.md`§12.2） |

## 8. S1.1-R2 产物（2026-08-31，**P 级，Planner 已验收**）

> 全部数值都在 **manifest 去重修复后**的正确注册窗口上重跑（见
> `docs/stage1/manifest_dedup_finding.md`）。旧（错位窗口）T5/T6a 数字作废，备份于
> `output/S1_1_static_baseline/_pre_dedupfix_backup/`。所有 held-out 数字都是
> **多传感器同窗辅助渲染**口径（同刻点云泄漏未消除，T7 已量化其影响 ≤0.14 dB），
> 不得当作纯 RGB 新视角泛化写入论文，除非按 T7 的隔离协议重跑并改名称。

### 8.1 T5 重跑 + T6a：可复现静态 baseline（正确窗口）

| 窗口 | seed 数 | held-out PSNR@1000 | 极差 | 判定 |
|---|---|---|---|---|
| W-C (kf201-232) | 3 | 20.251 / 20.167 / 20.288 | **0.121 dB** | ≤0.5 可复现 |
| W-D (kf440-471) | 5 | 17.301 / 17.227 / 17.094 / 17.107 / 17.316 | **0.221 dB** | ≤0.5 可复现 |

- 机器可读：`output/S1_1_static_baseline/summary_r2.json`。
- 环境：RTX 3060 Laptop 6 GB；峰值显存 1159–1373 MiB；iter P50/P95 ≈ 10–11/14–16 ms。
- 失败样本：无 OOM/NaN/中断。

### 8.2 T6 held-out 退化归因（R）

- 现象（正确窗口复现）：held-out PSNR 于 iter500 见峰、iter600 突降
  （W-C −1.5~−2.3 dB，W-D ≈−1.2 dB），之后缓慢回升。
- **已定位主因 H1**：首轮 `densify_and_prune` 恰在 iter600 触发；`densify_until_iter=500`
  对照下 W-C 单调上升（20.87→21.28）、W-D 平台（17.87→17.86），跳变消失。
- H2（单帧主导）、H3（LR/正则相位）已排除；H4（初始几何不足）**未获支持/无法证实（≠已排除）**：单变量对照无法把初始化几何与 densify 拓扑突变解耦。
- 证据：`docs/stage1/heldout_degradation_analysis.md`、`t6_densify_ablation.json`、
  `t6_existing_evidence.json`。

### 8.3 T7 held-out 同刻泄漏量化（R）

- 预注册选择：RGB-only 泛化路径（exclude/neutral 两种实现），因果切分被拒（交错静态窗口）。
- held-out PSNR@1000 变化：W-C +0.02~+0.14 dB、W-D −0.13~−0.03 dB（隔离后基本不变）。
- 结论：这些静态窗口的 held-out 帧对同刻点云颜色/几何敏感度低（≤0.14 dB）。
- 证据：`output/S1_1_static_baseline/t7_holdout_rerun.json`。

### 8.4 T8/T9 代码修复（R，技术债清除）

- T8：离线 `Scene` API 恢复（`scene/offline_scene.py` + `scene/__init__.py` 导出）；
  合成 Blender 最小 train-render-view 回归 PASS（`scripts/test_offline_scene_api.py`）。
- T9：`extend_xyz` 改为就地追加 optimizer state（保留旧行 exp_avg 与 MaskedAdam、
  LR 调度连续性）；回归 PASS（`scripts/test_extend_optimizer_state.py`）。
- 意义：阶段 2 在线扩展与未来传统 2DGS 对照的前置条件已满足。

## 9. S2.1 方案 A 产物（2026-08-31，**P 级，Planner 已验收**）

> 适用范围：**离线 replay、渐进填充（帧只进不出）、bootstrap 后点云全程冻结**。
> 不得外推至：真实帧退出（稳态滑窗）、S2.2 点云增量（方案 B）、在线 ROS、地图增长、动态方法。
> 口径同 §8：多传感器同窗辅助渲染，同刻点云泄漏影响已由 T7 量化（≤0.14 dB），
> 论文引用须注明"LiDAR/RGB-assisted online rendering"，不可写为纯 RGB 新视角泛化。

### 9.1 相机滑动窗口基线（方案 A，点云冻结）

| 窗口 | S1.1-R2 静态均值 | S2.1 均值 | Δ 均值 | seed 极差 | 判定 |
|---|---|---|---|---|---|
| W-C (kf201–232) | 20.235 dB | 20.101 dB | **−0.134 dB** | 0.319 dB | 通过（极差 ≤0.5 稳定） |
| W-D (kf440–471) | 17.207 dB | 17.084 dB | **−0.123 dB** | 0.615 dB | 通过（极差 0.5–1.0，归因明确，登记残余风险） |

- 机器可读汇总：`output/S2_1_sliding_window/summary_s2.json`。
- 实验记录：`docs/stage2/s2_1_experiment_log.md`。
- 环境：RTX 3060 Laptop 6 GB；峰值显存 1399–1443 MiB；6/6 训练完成，无 OOM/NaN。
- `--replay_ingest_every_n_iters=34`：29 次 advance × 34 = 986 ≤ 1000，iter1000 四帧全入测试集。

### 9.2 点云冻结核验

- Planner 独立从 6 run 的 `loss_log.csv` 逐行读取：W-C 三 run iter100–500 恒为 64978，W-D 三 run iter100–500 恒为 65095；iter600 起随 densify/prune 增长，无任何 extend 跳变。
- 代码路径：`ReplayPointCloudProvider` 无 `advance`/`_extend` 方法（`replay_bridge.py:423`），训练全程仅 bootstrap 一次。
- per-run `s2_run_metrics.json` 中 `point_freeze.ok=null` 是记录工具缺口，已由 Planner 逐 run 独立核验覆盖；Coder 应在后续实验中修复该字段。

### 9.3 摄取尖峰与帧进出语义

- 无同集合负向 >2 dB 突降；>2 dB 变化全部为组成性（测试集构成变化）或早期正向收敛。
- 帧退出事件为 null（28 训练帧 < 窗口容量 32 帧）：渐进填充，非稳态滑动；结论不适用于"帧退出"场景。
- held-out 测试集渐进增长（iter300 起 1 帧 → iter1000 时 4 帧），跨迭代均值比较须按测试集合不变原则。

### 9.4 W-D seed 极差归因（残余风险，登记）

- W-D seed 极差 0.615 dB（S1.1-R2 静态为 0.221 dB），落在 0.5–1.0 dB 归因区间。
- 主因：frame447（首个 held-out 帧）在窗口仅 ~8 帧时过早进入测试集，三 seed 该帧 PSNR 极差 1.87 dB（其余三 held-out 帧极差均 <0.7 dB）。
- 归因依赖 frame447 单帧，可选补 N=17 快速填满对照（S2.1 范围外，非阻塞）。

## 10. S3 动态候选漏斗实验证据（2026-09-01，**R/U，阶段进行中，S3.1/3.2/3.3 已跑**）

| ID | 等级 | 当前可支持的事实 | 限制与原始产物 |
|---|---|---|---|
| E3-01 | R | T3-1 已从 D-01 抽取 15 个等间隔代表帧，并为每帧保存 RGB、LiDAR-depth 可视化和时间/有效像素字段 | 仅为标注准备，不代表动态检测结果；`output/stage3_annotation/frames/` |
| E3-02 | R | 标注模板：9 帧 `dynamic`（labelme 矩形 `dynamic_human`）、6 帧 `static`；用户确认标注质量（完整包含、边缘贴近、小框符合实际） | 矩形粗标；`stage3_annotation_template.csv` 及 9 个 JSON |
| E3-03 | **R** | S3.1/S3.2/S3.3 消融数值（iter1000，D-01 全窗训练，pooled 15 帧）：residual P=0.132 R=0.819；depth P=0.160 R=0.007；combined AND P=0.184 R=0.005 | 单模型单 seed；详见 `docs/stage3/s3_experiment_log.md`、`output/stage3_eval/` |
| E3-04 | **R** | **depth 门控 recall 天花板量化**：depth 有效像素与标注动态区域重叠率仅 0.1–2.3%/帧（total 13075 有效 px / 15 帧 ≈1.1%）→ depth/combined recall 被物理限制在 ~0.01–0.02 | 依赖 LiDAR 投影覆盖率；任何 depth 门控都受此约束 |
| E3-05 | **R** | S3.1 residual 宽召回：dynamic-only R=0.819 但静态帧 FP 25 万 px → precision 0.13 | quantile=0.7 默认参数；未做 threshold 扫描 |
| E3-06 | U | DynamicVoxelMap 命中分布、误报体素比例（T3-5） | T3-5 未执行 |

### 10.1 已完成的准备工作与实验

- T3-1：D-01（kf150–299）按步长 10 导出 15 个代表帧（RGB + LiDAR-depth 可视化）+ contact sheet + 标注模板。
- 标注（用户 2026-09-01 确认）：9 帧 dynamic（`dynamic_human` 矩形，完整包含、边缘贴近），6 帧 static（无标注 = 无动态物体）。**D-01 动态语义确认通过（9 ≥ 5 帧门槛）**。
- T3-2：`scripts/t3_eval_mask.py`（CPU-only labelme→mask→P/R/F1，自测通过）。
- T3-3：`scripts/t3_test_world_coords.py`（CPU-only，`_dynamic_mask_to_world_points`↔`DynamicVoxelMap` 坐标系一致，err<1e-6，PASS）。
- T3-4：`scripts/t3_run_s3.py` 在 D-01 全窗（`--window_size 150`）训练 1000 步，iter1000 后置提取三种 mask 并评估。

### 10.2 S3.1/S3.2/S3.3 数值（iter 1000，pooled 15 帧）

| 消融 | precision | recall | F1 | 静态帧 FP |
|---|---|---|---|---|
| S3.1 residual-only | 0.132 | **0.819** | 0.228 | 251782 px |
| S3.2 depth-only | 0.160 | 0.007 | 0.013 | 815 px |
| S3.3 combined (AND) | 0.184 | 0.005 | 0.011 | 620 px |

- 根因：depth 门控受 LiDAR 投影覆盖率（~1.1%）物理限制（E3-04）；residual 宽召回在静态纹理大量误报（E3-05）。
- **按 plan §9.7：S3.3 precision/recall 均 <0.3 = 失败**；D-01 动态语义确认通过。阶段 3 保持进行中，待 Planner 决定 threshold 调整 / 更换深度来源 / S3.4 OR / 增补标注。T3-5（体素命中）在 S3.3 通过前不执行（plan §9.5 顺序）。

### 10.3 适用范围与待办

结论仅覆盖 M3DGR `Dynamic01.bag` 的 D-01（kf150–299）持续移动物体；暂静后复动、跨数据集、在线 ROS 不适用。待办：Planner 裁定 S3 失败归因方向；T3-5；`docs/stage3/s3_experiment_log.md` 已交付。

## 11. 阶段 4 时序动态体素否定证据（2026-09-01，R/U）

E-T4 已完成 C-T4-1/C-T4-2/C-T4-3。对 D-01 kf150–299 全窗使用 residual-only（quantile=0.7）、单帧深度反投影、voxel_size=0.1 m、min_hits=3、half-life=5 的冻结协议，产物为 `output/stage4_voxel/voxel_map.pkl`、`voxel_stats.json` 与 `t4_voxel_pr.json`。

体素后 pooled precision=0.0923、recall=0.9999、F1=0.169（tp=103943, fp=1022126, fn=11），相较 S3.1 2D baseline 的 P=0.132、R=0.819，precision 反而下降。6 个 static 标注帧的预测几乎覆盖整幅图；命中分布中 53.7% 体素达到 ≥3 次。结果触发预注册失败线：时序命中/衰减无法区分稳定重复触发的纹理与光照边缘误报，H1 被证伪；H2 的 recall 保持虽满足，但不改变整体失败判定。

该结论仅适用于 Dynamic01 的 D-01 持续移动物体和离线 replay，不外推至暂静后复动、跨场景或在线 ROS。近裁剪与投影半径修正对结果影响小于 1%，不是失败原因。下一步回到阶段 3 补强，优先完成 T3-5 与 residual threshold 扫描；阶段 5 不激活。

## 12. R-B-PILOT 零样本深度补全前置试验（2026-09-02，R 级，中间状态）

**完整执行摘要（C-PILOT-1 至 C-PILOT-4）**：

LRRU-Base（ICCV 2023，KITTI 预训练）在 D-01 15 帧（kf150-290 每 10 帧）零样本推理完成。量化门槛全部达标：覆盖率 100%（15/15 帧稠密输出） > 20% 门槛，RMSE 0.267m（均值，仅稀疏 GT 位置计算）< 0.5m 门槛，MAE 0.075m，推理时间 113ms/帧（稳态约 75ms/帧），无 Velodyne 扫描线条纹/网格伪影（数值检测通过）。

**关键发现**：覆盖率从稀疏 LiDAR 1.31% 突破至 100%，证明 Livox Mid-360 NRCS 泛化基本可行，无明显传感器不匹配的规则伪影。

**唯一障碍**：用户对 15/15 帧人工视觉复核发现**边缘明显外扩/糊**（中度），深度不贴合物体轮廓。该定性伪影未被数值检测捕获（梯度平滑），但可能放大阶段 4 失败根因（静态边缘几何锁定）——边缘外扩会使基于补全深度的动态检测边缘判据更不可靠。

**RMSE 口径说明**：低点集帧（n_valid < 250，如 kf150/170/190）RMSE 极小（≤0.024m），主要因 LRRU preserve 机制直接保留稀疏 GT，不构成”完美补全”证据。核心判定应以高点集帧（n_valid > 900，如 kf180-290）为准，其中位数 RMSE ≈ 0.38m，仍 < 0.5m 门槛，与 KITTI 官方 LRRU-Base RMSE=708mm 同量级。

**最终判定：中间状态** → 决策树分支 C（测试 PENet 对照，评估边缘贴合是否优于 LRRU）。

**适用范围**：M3DGR Dynamic01 的 D-01（kf150-299）持续移动物体；零样本（未微调）；单模型单次推理（review.md 提醒需标注限制）。不外推至：暂静后复动、跨数据集、实时性（113ms > 33ms）。

**产物**：`output/rb_pilot/pilot_results.json`（量化结果）、`output/rb_pilot/output/kf{id}_dense.{npy,png}`（15 帧稠密深度）、`output/rb_pilot/visualizations/kf{id}_comparison.png`（15 帧四子图对比）、`docs/stage3/rb_pilot_report.md`（152 行完整评估报告）、`docs/stage3/rb_pilot_review.md`（220 行 Planner 协议审查）。

**残余疑点与下一步**：
1. PENet 边缘贴合是否优于 LRRU？（分支 C 待执行）
2. 若 PENet 同样边缘糊，简单调参（归一化/分辨率）或微调能否改善？
3. 边缘外扩对阶段 4 动态体素 precision 的实际影响量化（需 E-B1 完整实验）。
4. 补全深度在动态目标边缘的可靠性（ghost/拖影）评估（需 E-B1）。

**证据等级**：R（实验结果已交付，单模型单 seed，中间状态判定）；选项 (b) 整体可行性仍为 U（待 PENet 对照或 Planner 决定路径）。不得将 coverage=100% 或 0.267m 均值单独引用为”选项 (b) 通过”证据；必须同时标注边缘贴合障碍与中间状态判定。
