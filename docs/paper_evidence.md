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
| 动态候选是否有效？ | 关闭/2D residual/depth 门控；人工 mask precision/recall、覆盖率、静态误伤率 | **进行中（S3，2026-09-01）**：S3.3 AND 单帧深度失败（P=0.184/R=0.005，根因 A 为 LiDAR 覆盖率 ~1.1% 物理限制，E3-04）；**S3-Y1 多帧积分**：depth R=0.454/P=0.214，AND R=0.369/P=0.242，覆盖率 28–60%（recall 门槛过、precision 临界，Planner 已裁定未达激活门槛）；**S3-Y2 单目深度（Y-2）失败**：DA-V2 稠密覆盖 100% 但 anchor gate 67%<80%（E-Y2 前置失败），按字面失败线路径 Y-2 失败，未出 P/R；**消融 A（§9.15）**：RGB on/off 无决定性差异，几何精度 on 系统性更好（0.68 vs 1.40 m），用户 18 帧视觉 15 better/2 same/1 worse（E3-09）；待 Planner §15.4 综合裁定，见 §10 |
| 时序体素是否抑制 ghost？ | 无时序/多次命中/衰减；体素 precision/recall、时延、更新率 | 暂静后复动边界无合适数据 |
| GS 保护策略哪种更稳？ | 无保护/loss mask/软衰减/硬删；静态质量、ghost 指标、可恢复性 | 动态体素尚未验证，ghost 指标待冻结 |
| 前端过滤与历史删除是否改善系统？ | 同 bag 重复 A/B；ATE、拒点率、静态约束退化、运行时间、引用一致性 | VRPN 时空对齐未验证；删除协议未实现/验收 |
| 是否满足实时部署？ | RTX 3060 6 GB；优化 FPS、渲染 FPS、动态更新 Hz、删除 Hz、端到端 P50/P95、峰值显存 | 完整链路未运行；30 FPS 仍是目标而非结果 |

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
| 2026-09-01 | S3 Planner 裁定 | S3.1/3.2/3.3 实验后 Planner 独立核验 Reviewer §AD 结论：S3.3 AND 路径 P=0.184/R=0.005 均<0.3，明确失败；确认三根因（A：LiDAR 1.1% 物理限制；B：threshold 未扫描；C：AND 组合放大覆盖率上限）；T3-5 计划缺口登记；两条前进路径（X：threshold 消融+OR；Y：深度来源替换）等待用户选择；§6 矩阵更新；plan §9.9–9.12 已填写 | **P（裁定本身）**；S3 实验数值仍为 R/U，裁定只确立失败判决和前进路径框架 |
| 2026-09-01 | S3 路径 Y 预注册（S3-Y1） | 用户选择路径 Y（深度来源替换）；Planner 预注册假设 S3-Y1：多帧 LiDAR 积分替换单帧稀疏投影，先验覆盖率须 ≥20%；通过门槛：S3.2-Y recall ≥ 0.05、precision ≥ 0.10，S3.3-Y AND recall ≥ 0.10、precision ≥ 0.30；Planner 已批准，Coder 可开始 C-Y1～C-Y4；plan §9.13 已填写 | **P（预注册本身）**；实验结果待执行 |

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
| E3-06 | U | DynamicVoxelMap 命中分布、误报体素比例（T3-5） | T3-5 未执行（S3.3-Y 通过前不执行） |
| E3-07 | **R** | **S3-Y1 多帧 LiDAR 积分**（路径 Y，C-Y1~C-Y4，2026-09-01）：深度覆盖率从 ~1.1% 提升至 28–60%（≥20% gate 全过）；S3.2-Y depth recall 0.454（65×）、precision 0.214；S3.3-Y AND recall 0.369（74×）、precision 0.242 pooled / 0.306 dynamic-only | 单模型单 seed、±3s 积分窗口、覆盖率指多帧积分等效覆盖率；详见 `docs/stage3/s3y_experiment_log.md`、`output/stage3_eval_y/` |
| E3-08 | **R（负结果）** | **S3-Y2 单目深度 + 度量对齐**（路径 Y-2，C-Y2-a~d，2026-09-01）：DA-V2 Small 稠密覆盖 100%（15/15 帧），但**对齐 anchor gate 仅 67%（10/15 帧）< 80%** → E-Y2 前置失败（kf150/170/190/210/220 单帧 LiDAR anchor 不足：count<200 或 std<0.5m）；按 §14.2 字面失败线，**路径 Y-2 失败**，未出正式 P/R | 失败归因：单帧稀疏 LiDAR 度量 anchor 密度不足（与 S3-Y1 的覆盖率是不同维度的稀疏性）；`checkpoints/` + `scripts/depth_anything_v2/` 已提交，DA-V2 未微调；详见 `docs/stage3/s3y2_experiment_log.md`、`output/stage3_eval_y2/coverage_check.json` |
| E3-09 | **R** | **消融 A（depth loss 开关，§9.15/§15.2，2026-09-01）**：RGB 渲染质量 on/off 无决定性差异（PSNR 17.42 vs 17.25、SSIM +0.0005、LPIPS +0.007）；**几何精度 on 系统性更好**（test mean_err 0.68 vs 1.40 m、RMSE 1.17 vs 2.00）；用户 18 帧视觉标注 15 better / 2 same / 1 worse，notes 集中在 on 组深度一致性优势（黑色体/平面极深、大平面拟合），与几何量化交叉印证 | 单模型单 seed；两组 convergence 均 fail（如实记录）；视觉标注为定性 better/worse/same 非量化；详见 `docs/stage3/s15_2_ablation_a_log.md`、`output/stage3_eval/` |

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
