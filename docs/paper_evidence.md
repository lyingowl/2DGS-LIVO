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
| 小静态窗口能否稳定训练？ | 多个小窗口；PSNR/SSIM/LPIPS、Gaussian 数、显存、迭代延迟、失败帧 | S1-preflight 已验收；S-01 静态性与三个固定窗口 baseline 正在 S1.1 验证 |
| 增量滑窗是否优于静态窗口？ | 相同切片/seed/预算；质量曲线、摄取尖峰、帧进出时尺度稳定性 | 阶段 1 baseline 尚未建立 |
| 动态候选是否有效？ | 关闭/2D residual/depth 门控；人工 mask precision/recall、覆盖率、静态误伤率 | D-01 未标注，缺独立动态真值 |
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

## 8. S1.1-R2 新产物（2026-08-31，Coder 执行，全部 R 级待 Planner 验收）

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
- H2（单帧主导）、H3（LR/正则相位）、H4（初始几何不足）均排除。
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
