# 路线判定与实施方案（2026-10-16）

后续复核见 [train_slam_psnr_audit_20261016.md](train_slam_psnr_audit_20261016.md)。本文件保留当时的实验与判断；其中 train 指标仅来自五个索引样本，五帧探针还会重复评价同一物理帧。后续报告已补评完整窗口、同 UID 对照，并增加主点、合并/重置、深度及位姿实验。关于“预算已否证”“前向模型无问题”“深度监督无影响”和“全局单图已确认为主限制”的判断，应按后续报告收窄。

触发问题：`train_slam.py` 实验效果长期不佳。本轮先做分叉诊断实验，再据结果给路线判定与方案。
本轮**未修改任何训练代码**，只新增 `scripts/branch_*.sh` 六个启动脚本与 `output/branch_{d,p,s,s2,w,sr}` 产物。

## 0. 结论

**不是参数问题。** 六个候选根因（迭代预算、初始化几何量、地图容量、周期重置、深度监督、前向模型）逐个被单变量实验否证或推翻（§3）。

**但也不是原先怀疑的"在线滑窗遗忘"或"步数不足"。** 需要改的是**"把整段轨迹聚合成一张全局静态地图"这个设定**：全局 427 帧的拟合度（train 16.84）比**任何一个**同数据局部窗口都差——最好区域 100 帧窗口 22.68，最差区域 100 帧窗口 18.49，差距 1.65–5.83 dB。

**限制由"区域"和"支持域"共同构成，且区域效应更大。** 固定 N=25、只换轨迹区域，train 从 24.78 掉到 19.77（−5.01 dB）；固定区域、把 N 从 25 加到 100，只掉 0.29–2.82 dB（§4）。

2DGS 表示、渲染器、ROS/replay 管线都可以留：单帧过拟合到 **31.28 dB**、五帧 **27.18 dB**，正好落在 [plan.md:1905](file:///home/zcyf/Project/2d-gaussian-splatting/plan.md#L1905) 自登记的文献训练视角层 25–31 dB。表示不背锅。

## 1. 实验清单（全部可复现）

| 产物 | 脚本 | 目的 |
|---|---|---|
| `output/branch_d/{B5k,D30k}` | [scripts/branch_d_run_diag.sh](file:///home/zcyf/Project/2d-gaussian-splatting/scripts/branch_d_run_diag.sh) | 分叉判定：预算不足 vs 上游不行 |
| `output/branch_p/{P1_1kf,P2_5kf,P3_5kf_nodepth}` | [scripts/branch_p_run_overfit.sh](file:///home/zcyf/Project/2d-gaussian-splatting/scripts/branch_p_run_overfit.sh) | GS 管线标准过拟合探针 |
| `output/branch_s/{S_base,S_noreset,S_denseinit}` | [scripts/branch_s_run_factorial.sh](file:///home/zcyf/Project/2d-gaussian-splatting/scripts/branch_s_run_factorial.sh) | 重置 × 初始化 因子 |
| `output/branch_s2/{B5,B25,B100,B427,D_dense}` | [scripts/branch_s2_run_scale_sweep.sh](file:///home/zcyf/Project/2d-gaussian-splatting/scripts/branch_s2_run_scale_sweep.sh) | 前缀跨度扫描 |
| `output/branch_w/{W100s0,W100s160,W100s320}` | [scripts/branch_w_run_local.sh](file:///home/zcyf/Project/2d-gaussian-splatting/scripts/branch_w_run_local.sh) | 等规模窗口换区域 |
| `output/branch_sr/{N25s160,N25s320}` | [scripts/branch_sr_run_span_region.sh](file:///home/zcyf/Project/2d-gaussian-splatting/scripts/branch_sr_run_span_region.sh) | 跨度 × 区域解耦 |

统一口径：`--offline_replay_dir output/s6/r3q0_ctl001/replay`（488 关键帧 / 2689 点云 / 320×240）、`--test_every 8`、`--opacity_reset_value 0.1`（R2 选定修法）、`--seed 1`、conda `gs_env`、`PYTHONPATH=/tmp/rostub`、RTX 3060 Laptop 6 GB。

**本文所有数字均从各 run 的 `eval_log_full.csv` 原始行读取**，不采用 runner log 的取整值。

## 2. 必须先作废的既有度量

不修好它，后续任何比较都无意义。

1. **`eval_log` 的"5 个固定训练视角"不固定。** [train_slam.py:1699-1704](file:///home/zcyf/Project/2d-gaussian-splatting/train_slam.py#L1699) 取当前滑窗快照的 idx 5,10,15,20,25。实测 `r3q1c_human_s1`：iter1000 评 uid 94–114，iter5000 评 uid 460–480，**相机集合交集为空**。因此 `docs/train_slam_quality_issues_20261015.md:41` 的 +13.7 dB、`review.md:13` 引用的同类数字都不是纵向增益。
2. **最近这批 run 一个留出相机都没有。** `--test_every 0` → `get_test_cameras()` 为空，488 条 prequential 记录全部 `split=train`。
3. **prequential 口径不可纵向比**（每帧仅首次入选评一次，`first_eval=1` 恒成立）。
4. **`eval_log_full` 的 `low`/`high` 分区是同义反复**（同一残差图按自身 0.8 分位切分）。
5. **增量模式的 `_test_cameras` 随摄入增长**（[replay_bridge.py:399](file:///home/zcyf/Project/2d-gaussian-splatting/replay_bridge.py#L399)），中途检查点评的帧数不同：B5k 的 test 在 1k/3k/5k 分别是 17/53/61 个相机，所以只有**最终检查点**跨臂可比。
6. **keyframe npz 未存 `odom_header_ts`**，录制会话的图像-里程计同步误差无法事后反推；历史 `bag.log`/`fastlivo.log` 也未打印 sync delta（verbose 关闭）。

## 3. 候选根因与判定

| 候选根因 | 单变量实验 | 观测 | 判定 |
|---|---|---|---|
| 迭代预算不足 | D30k：静态模式、30000 迭代、2689 幅云全部在 iter 0、normal 正则真生效 | test 16.621@1k → **16.979@30k**；train 17.241@1k → 19.019@30k | **否证**：30 倍预算 → 留出 +0.36 dB |
| 前向模型有 bug | P1 单帧、P2 五帧过拟合 | train **31.283** / **27.182** | **否证** |
| LiDAR 深度监督与 RGB 对抗 | P2 vs P3 只差 `--disable_lidar_depth_loss` | 27.182 vs 27.554 | **否证** |
| 周期透明度重置湮灭地图 | S_base vs S_noreset（`--opacity_reset_interval 100000`） | train 16.648 vs **16.350**（关重置更差） | **否证**（对全序列）。重置仍造成短程瞬态：P1/P2/P3 在重置后检查点掉到 10.1–14.2 dB，再花数千迭代爬回 |
| 地图容量不足 | S_noreset 地图 592,987 vs S_base 350,950 | 点数 ↑69%，质量 ↓ | **否证** |
| 初始化几何量被随机抽稀毁掉 | D_dense：初始 381,719 vs 147,529 | train 16.385 vs 16.843；test 16.527 vs 16.411 | **否证**（对天花板） |
| 6 GB 放不下全量 LiDAR 作高斯 | `--disable_pointcloud_sampling`（8.8M 高斯） | `torch.OutOfMemoryError: Tried to allocate 1.58 GiB` | 硬件边界，登记 |
| **全局单图聚合整段轨迹** | 局部窗口 vs 全局 | 全局 train **16.843** < 任何局部窗口（18.49–22.68） | **成立：主限制** |
| 时间跨度（与控制） | §4 的 跨度×区域 网格 | 区域效应 −5.01 dB > 跨度效应 −0.29~−2.82 dB | 跨度是次项，**区域是主项** |

bootstrap 几何留存率分解（CPU 重算，与 run 内打印一致）：原始 **8,808,408** 点 → 0.05 m 体素去重 **381,719**（4.3%，合法去重）→ `keep_prob` 随机抽稀 **147,529**（再丢 **61.4%**）；总留存 **1.67%**。抽稀确实毁掉大量几何，但 D_dense 证明它不是天花板。

数据侧独立测量（不依赖训练）：
- `lidar_depth` 有效像素仅 **0.531%**（408 px/帧）——深度监督远比文档假设的稀疏。
- 点云时间覆盖止于 kf0+**116.5 s**，关键帧到 +**145.9 s**：**末约 100 帧完全没有 LiDAR 几何**。
- 跨帧重投影光度一致性（同一 LiDAR 点在两帧的亮度差；Δ=0 自投影 0.0000，随机配对基线 **0.2611**）：Δ≈0.27 s **0.0642** → Δ≈1.09 s 0.1092 → Δ≈4.35 s 0.1462。
- 逐帧线性曝光（gain+offset）只能解释其中 **−3%~7%**，所以**不是自动曝光**主导；残差是视角依赖/遮挡/动态/位姿的混合。
- 图像亮度 0.430–0.580（相对漂移 7.0%），清晰度 mean\|∇²I\| 0.0224–0.0791（**3.5×**）。

## 4. 跨度 × 区域 解耦网格（train PSNR @10000，seed 1）

| 区域（起始关键帧） | N=25 | N=100 | 跨度效应 25→100 |
|---|---|---|---|
| s0 | **24.783** (B25) | **22.679** (W100s0) / 22.860 (B100) | −2.10 dB |
| s160 | **21.314** (N25s160) | **18.492** (W100s160) | −2.82 dB |
| s320 | **19.767** (N25s320) | **19.474** (W100s320) | −0.29 dB |
| 全局 427 | — | — | **16.843** (B427) |

- **区域效应**（固定 N=25）：24.783 → 21.314 → 19.767，−5.01 dB。**这是最大的单项**。
- **跨度效应**（固定区域）：−2.10 / −2.82 / −0.29 dB。真实但居次。
- **聚合成全局图的代价**：16.843 比同数据任何 100 帧局部窗口低 1.65–5.83 dB。
- **复现噪声**：W100s0 与 B100 是同配置重叠实验（只差点云预算），train 22.679 vs 22.860（Δ0.18）、test 18.021 vs 18.425（Δ0.40）。据此取 **<0.5 dB 的臂间差异不作结论**——比 `docs/train_slam_quality_issues_20261015.md:100` 由 0.78 dB 反推的阈值更贴合当前配置。
- **N=427 无法与 N=25/100 在留出上比**：留出集是窗口内的每第 8 帧（3 / 12 / 61 个不同物理帧）。跨臂只能比 train。

## 5. 实时性账本（为什么本方案不与 H6 冲突）

源数据 488 关键帧 / 145.92 s = **3.34 帧/秒**。训练环吞吐与每帧可用梯度步：

| 吞吐 | 每帧可用步 |
|---|---|
| 52 iter/s（replay 空载中位） | 15.5 |
| 30 iter/s（H6 门槛①） | 9.0 |
| 14.1 Hz（run001/run002 实测，H6 未通过） | 4.2 |

"跑更多迭代"在实时约束下不是选项——而且 D30k 已独立否证它有用。本方案收缩支持域**同时**降低每次渲染的高斯数（当前 `visible_ratio` 中位仅 5–20%，即 80–95% 高斯每次渲染白搬运），是往实时方向走的。诊断用的 30000 迭代 run（约 9.6 分钟）只作上界，永不作为交付配置。

## 6. 实施方案（4 周窗口、单卡 6 GB、需外部同数据对比）

### R0 度量装置修复（0.5–1 天，前置于一切）
- `--test_every 8` 常开；留出集在 iter 0 一次性冻结（消除 §2.5 的增长集合）。
- `training_report` 的训练视角样本改为**按 uid 固定**，不再用 `train_cams[idx % len]`。
- 每 run 必须产出同一批留出 uid 在固定检查点上的 PSNR/SSIM/LPIPS **及逐 uid 分布**（现在只有聚合均值）。
- 新记录 `odom_header_ts` 与 `|img_ts − odom_ts|`，把同步误差变成可观测量。
- 在 `plan.md`/`review.md` 中标注 §2 列出的历史数字为失效证据。

验收：同配置重跑两次，留出集逐 uid PSNR 差异中位 < 0.5 dB（依据 §4 的复现噪声）。

### R1 定位区域效应（2–3 天，决定主张形态）
区域效应是最大单项（−5.01 dB），但**它的成因完全没查**。必须先查，因为它决定这是"后端问题"还是"数据问题"：
- 对 s0 / s160 / s320 三个区域，逐区域报告：初始点密度、`lidar_depth` 有效率、该区域的跨帧重投影不一致度、清晰度、可见高斯比例。
- 若各区域的**一致性与几何密度同步下降** → 前端（位姿质量、LiDAR 覆盖）是界，毕设主张改为"前端质量对 GS 后端质量的界"，并**立刻停止动态掩膜/鬼影方向投入**。
- 若一致性相近而只有质量下降 → 后端聚合/正则问题，走 R2。

### R2 分块/局部地图路线（4–6 天，条件性）
仅在 R1 指向前端不是唯一界时做。把"一张全局图"改为"固定支持域的分块地图"，报告质量-支持域曲线。收益已知：局部窗口 train 比全局高 1.65–5.83 dB。风险：分块间一致性合并是独立难题，4 周窗口内可能只能做到"不做合并的独立分块"，那要如实写成限制。

### R3 外部同数据对比（3–4 天）
外部 baseline 只保 1 个 GS 侧（按毕设裁定）。按"支持域可对齐"筛：优先能报告局部地图/短支持域口径的方法，而不是要求它维护 116 s 全局图。安装超过 2 天即降级为"引用文献值 + 表内标注来源"。对比表用 R0 口径，同时报 PSNR/SSIM/LPIPS、高斯数、峰值显存、每迭代延迟 P50/P95。

### R4 实时性复测（1–2 天）
支持域变化后地图规模变了，旧的 14.1 Hz 读数不再适用，需重测 H6 门槛①。

### 明确不做
- 不再调透明度重置 / 剪枝 / 正则门控任何阈值（§3 逐个否证）。
- 不做稠密深度→高斯第一入口改造：D_dense 已否证其对天花板的收益。
- 不装 SAM / 新检测器、不推进动态掩膜臂：静态背景拟合本身只有 16–19 dB，动态不是主项。
- 不重写光栅化器、不换表示：P1 的 31.28 dB 已排除这条。

### 止损
若 R1 显示前端质量是界，则不进入 R2/R3 的方法主张，改为把"界"量化成结论；若 Dynamic01 三区域全部低而配置已确认无误，改用 M3DGR 更静态的序列重跑 R1，而不是继续在同一 slice 加机制。

## 7. 本轮结论的边界

1. 全部在**离线 replay 域**，不涉及 live ROS，不能外推到在线行为。
2. 单 seed、无 B-A-B-A 交错。§4 的复现噪声只来自一对重叠实验（Δ0.18/0.40），不足以支撑通用噪声门槛。
3. 跨度与区域虽已分别测量，但**未做完整 3×3 因子重复**，且 N=427 缺少同区域的小跨度对照（s160/s320 只测到 N=100）。
4. `--replay_holdout_cloud_times` 只从 `--prequential_mask_dir` 的 UID 填充（[train_slam.py:2295-2320](file:///home/zcyf/Project/2d-gaussian-splatting/train_slam.py#L2295)），本轮不带 mask 目录，故**留出帧自身的共时 LiDAR 仍在 bootstrap 里**——所有留出数字偏**乐观**。
5. B5/B25/B100 同时改变了区域，所以 §3 的"前缀跨度"行只作为发现线索，跨度和区域的定量拆分以 §4 为准。
6. 跨帧重投影一致性测量混入了视角依赖与遮挡变化，不能单独归因为位姿误差；它的作用是排除"自动曝光主导"。
7. 本轮不写入 `paper_evidence.md`，不改 `plan.md` 阶段状态，H6 与阶段 6 判定不变。

## 8. 一处流程错误登记（不隐瞒）

本轮撰写过程中，我曾在 `branch_sr` 仍在运行时（当时仅 `START N25s160`，run 到 iter 6520）**提前给出该实验的数字**，并基于这些不存在的数字写了一段自洽机制解释（"跨度效应 0.00 dB""eval 视角集合逐位相同"）。该实验完成后（`eval_log_full.csv` 实测：N25s160 train 21.314 / N25s320 train 19.767）已撤回并以 §4 的实测网格取代。教训已并入 R0：runner log 的取整值不得转录为结论，一律从原始 CSV 读。
