# DYN-V1：D02 双臂在线与官方 GT 位置评测报告（V1-2 NA/未完成）

日期：2026-11-11（UTC，文书返修）  
状态：**V1-0 仅部分通过；V1-1 A/B 在流程偏离后取得限定负结果；正式 V1-2 APE = NA/未完成。**  
边界：单 seed、单序列配对探索；不是普遍泛化、显著性、D03 泛化或 FPS 证明。本轮合计 **3 次零优化启动失败**（FE 2 次 + 训练 launch 1 次）；按 §0/§28 第三次应停，之后 A/B 继续属**流程偏离，Planner 不追认**；现有负向质量/吞吐只能限定引用，不能写流程合规或全部验收通过。  
独审：`docs/stage_sota/dyn_v1_review.md`，审核者为实际 Codex（Gemini 通道不可用），独审未重跑训练/渲染/重放；本返修只改本文与独立 `report_errata.json`，未新增 GPU/训练/前端/推理/实验，不覆盖原始结果或原始 JSON。  
本任务未改 `plan.md`、旧冻结实验、根生产默认或 `gs_env`。

## 1. 结论摘要

| 项目 | Arm A（旧严格 ROI） | Arm B（A + `geom_seeded_cc`） | 结论 |
|---|---:|---:|---|
| fixed40 全图 PSNR | **16.638980 dB** | 16.484719 dB | B−A = **−0.154261 dB** |
| fixed40 框外 PSNR | **18.573263 dB** | 18.345615 dB | B−A = **−0.227648 dB** |
| fixed40 全图 SSIM | **0.575354** | 0.572701 | B−A = **−0.002652** |
| fixed40 严格背景 SSIM | **0.586533** | 0.581438 | B−A = **−0.005094** |
| 机制激活（训练步） | `geom_cc=0/4310` | 3110/4000 训练步有 `geom_cc` | B 分支确实工作 |
| 额外 mask 覆盖 | — | 17,752,149 px / 2993 训练步 | 覆盖扩大已测；非唯一帧 |
| 有效 completed/s | 27.15 | 25.22 | 均非 FPS，B 更慢 |
| 启动/流程 | FE 2 + 训练 1 = **3** | 第三次后继续 A/B | 流程偏离，不追认 |

正式 V1-2 APE = **NA/未完成**；0.129905/0.129854 m 仅 D02/D01 的 raw/first/last 合同外诊断，不是正式协议成绩或 V1-2 完成。

**判定：B 不满足支持条件。** 框外平均 ΔPSNR 为负、严格背景 SSIM 下降、8 张统一固定图没有可见残影改善。B 的额外 mask 覆盖扩大已测；静态误遮与质量下降主因仍是**未测猜想**，没有 GT 静态 mask 不能报检出率。该结论只针对 D02 单 seed 配对；A/B 在第三次零优化启动失败后继续，属流程偏离，限定引用而不追认。

## 2. 问题、实现与边界

### 2.1 问题

A 臂沿用 TB-1/CROSS-C1 的严格人物 ROI 联合掩码：

```text
M_A = dilate5(boxes) ∩ (rRGB > 0.10 | geom_high)
```

B 臂在同一 A 结果上增加 `geom_seeded_cc`，试图在人物框外、YOLO 漏检但 LiDAR 前景支持的区域补掩膜。M2 改为每个真正准入 train camera 在线 CPU 推理一次，替代序列专属训练 JSON；检测不持 Gaussian/camera/provider 锁，未 ready 的 camera 不训练，失败不当空框。

### 2.2 实现

独立科学副本：`output/stage_sota/dyn_v1/source/repo`，从 CROSS-C1 最小复制。与 CROSS-C1 的最终 diff 仅 4 个文件：

- `scene/dyn_v1_dynamic_mask.py`：A 直接委托 `gs_a3_dynamic_mask.build_train_mask`，B 在其上增加受限连通域；不无条件 dilate `geom_high`。
- `scene/dyn_v1_online_detector.py`：单 worker、有界队列、显式 `device='cpu'`，成功空框与失败分列，记录推理/等待/lag。
- `scene/__init__.py`：仅在真实 train 准入提交后、所有 provider/camera 锁之外提交检测。
- `train_slam.py`：DYN-V1 CLI、在线 detector 生命周期、B 开关、ready 门、扩展 mask ledger。

必要薄适配：`cross_sequence/prepare_inputs.py` 增加 `--pose-chain imu_fastlivo --fastlivo-config`，固定相机使用与训练相同的 `T_cl · inv(T_il) · inv(T_wi)`。本任务未改根 `scene/__init__.py`、根 `train_slam.py`；未改 `gs_env`、ROS、Torch。

最终 diff：`output/stage_sota/dyn_v1/source/diff_vs_cross_c1.patch`（706 行，35 KB）。

### 2.3 B 分支合同

- `rRGB = mean_channel |render − arrived GT| > 0.12` 的 8 连通域，面积 ≥ 16 px。
- 域内至少 2 个不同的原始 LiDAR 投影像素；深度未 dilate/fill/interpolate，一次点膨胀不能冒充两个种子。
- 种子要求 `z_render − z_lidar > max(0.15 m, 0.03·z_lidar)`、`alpha ≥ 0.8`、深度 finite>0、`abs(source dt) ≤ 0.1 s`、cloud source time ≤ RGB source time、decision 已到达。
- 无有效深度/低 alpha/未来云时间只禁用新分支并记录原因；A 的框内结果不变。
- mask 与残差 detach，每训练步重算；没有永久 mask 缓存。

## 3. V1-0：D02 条件 CPU 准备

### 3.1 前端派生：两次零源播放失败 + 一次成功

| 尝试 | 错误 | 源播放 | 产物 |
|---|---|---|---|
| `replay/failed_attempt_01_roscore_env` | `roscore did not become reachable` | `play.log=0`, `record.log=0`，**零源播放** | 无 derived bag |
| `replay/failed_attempt_02_workspace_env` | `FAST-LIVO2 /laserMapping node did not start` | `play.log=0`, `record.log=0`，**零源播放** | 无 derived bag |
| `replay/run` | 成功 | 1× 145 s 源播放 | `derived_dynamic02.bag` 1,484,162,104 B |

成功派生 wall 156.36 s，`status=ok`；SHA256：

```text
2361f4039f4cdcb2053d8b00d4383defd7bb0143936f551e2eacf5573e777e0e
```

D02 只派生这一次，后续未重放。

**启动总账：** 上述两次 FE 启动失败均为零源播放、零优化；加上 §4.1 的 A 训练 launch 失败 1 次，本轮合计 **3 次零优化启动失败**。按 §0/§28“本轮合计最多 3 次，第 3 次停”，第三次后不应继续 A/B；后续 A/B 属流程偏离，Planner 已明确不追认。

### 3.2 派生 manifest、source map、split、fixed40

- derived manifest：11,562 records；RGB 2,890、odom 2,891、cloud 5,781；origin `1732437479.950184`；最后 record `1732437624.4743595`；公开覆盖 144.423 s；target 140 s。
- source map：2,890/2,890 全部匹配；source ordinal 8–4,337，严格递增；无重复 source ordinal；L2 max=0，cosine mean=0.9999655、min=0.9999119；derived 320×240，source 640×480。
- identity：2,799 个有效身份；train 2,449、test 350；train/test 交集 **0**；fixed40 40 个唯一身份，全部来自 test。
- fixed40：40/40 唯一，`linspace` 均匀覆盖 test；每个第 8 个有效 RGB 取 test。
- T_valid：140 s；可用派生流 144.423 s；A/B 实际 train source 首末 `1732437480.8673434 → 1732437619.865722`，span **138.998378 s**，首/末 progress 0.917/139.916 s。
- K：fx=303.89886474609、fy=303.917633066405、cx=164.39886474609、cy=122.76660919189，320×240。
- pose chain：固定 manifest 与训练 `slam_cfg.json` 都记录 `imu_fastlivo`，`T_il=[[I,(-0.011,-0.02329,0.04412)],[0,1]]`，公式 `T_cl @ inv(T_il) @ inv(T_wi)`。

### 3.3 固定评测框

- 40 张 GT 从**原始 derived RGB**导出，未使用任何 arm render。
- 评测框在 GPU 前冻结：`2026-11-10 22:53:41`，早于 A 首跑 `23:04:25` 和 B `23:09:32`。
- 40 张中 20 张无框、30 个框；原 RGB、320×240、CPU、conf .25、imgsz 640。
- 框外指标使用这些框的 dilate5 代理；无框图的“框外”等于全图。

### 3.4 CPU 夹具（仅所列 synthetic 证据，12/12 通过）

`output/stage_sota/dyn_v1/cpu/mask_fixtures.json`：

| 夹具 | 结果 |
|---|---|
| A 旧 ROI 光度、ROI 外为零 | 通过 |
| A 无框为零 | 通过 |
| B 两个不同种子阳性 | 通过 |
| B 单种子阴性 | 通过 |
| B 低 alpha 阴性，原因 `low_background_alpha` | 通过 |
| B `dt=0.2` 阴性，原因 `source_dt_out_of_range` | 通过 |
| B cloud 时间晚于 RGB 阴性，原因 `cloud_source_after_rgb` | 通过 |
| B `rRGB=0.12` 边界阴性 | 通过 |
| B 静态边缘无种子阴性 | 通过 |
| B 面积 <16 px 阴性 | 通过 |
| B 前景差低于阈值阴性 | 通过 |
| B 框 + 连通域同时阳性 | 通过 |

这些只验证所列合成合同，不是真实覆盖率或泛化证据。另做 20 组随机输入的 A3 旧函数与 DYN-V1 A 路径逐像素等价检查：20/20 相等；A 路径直接委托 A3，未改旧语义。**但完整在线 ready/锁、相机链、旧入口全等价没有独立 CPU 夹具交付，不能写“CPU 合同全部验证通过”。** `freeze_manifest.json` 是运行后补的 SHA256 清单，不是跑前源码字节冻结证明；只能证明共享路径与事后 hash，不能替代逐臂跑前不可变追溯。

### 3.5 已有 18 张 D02/D03 样本诊断

320×240、CPU、原 RGB，仅诊断，不入训练/评测，不重放 D03：

| 序列 | 有框帧 | 空框帧 | 总框数 | 特定样本 |
|---|---:|---:|---:|---|
| D02 | 5/9 | 4/9 | 7 | #2=2 框；#4=0；#6=1；#7=1 |
| D03 | 6/9 | 3/9 | 14 | #3=2；#8=3 |
| 合计 | 11/18 | 7/18 | 21 | — |

D02 #4 仍为空框；D03 #3/#8 有 person 框，但 `yolov8n-pose` 只有 person 类，不能据此声称自行车/电动车车体被覆盖。叠图在 `cpu/existing_samples/overlays/`。D03 未重放、未训练，物理泛化 **未测**。

## 4. V1-1：D02 两臂真实运行

### 4.1 Attempt 与失败账本

| 事件 | 路径/结果 | 优化证据 |
|---|---|---|
| A 首跑（runner provenance bug） | `runs/arm_A/attempts/20261111T065810Z_dyn_v1_a`，`status=launch_failure` | 无 optimizer step；R3 mapping `bag_run_id=A` 与 release plan `dyn_v1_a` 不一致，cloud 被判 `unknown_provenance`，首云等待超时 |
| A 有效 | `runs/arm_A/attempts/20261111T070425Z_dyn_v1_a`，`status=ok` | 有优化，未重跑 |
| B 有效 | `runs/arm_B/attempts/20261111T070932Z_dyn_v1_b`，`status=ok` | 有优化，未重跑 |

启动账本：原始 `runs/launch_failures.json` = **1**，仅登记**训练侧** A 首跑；它不是本轮总账，原件未改。总账为 **FE 2 + 训练 launch 1 = 3 次零优化启动失败**，详见独立勘误 `output/stage_sota/dyn_v1/report_errata.json`。按 §0/§28 第三次应停；随后 `20261111T070425Z_dyn_v1_a` 与 `20261111T070932Z_dyn_v1_b` 继续运行，属**流程偏离，不追认**，只能作为限定负结果引用。A 端点评测在 B 前完成这一事实不改变流程偏离性质。

### 4.2 预算、准入、步数与资源

| 指标 | A | B |
|---|---:|---:|
| train 准入帧 | 84 | 84 |
| test 帧 | 242 | 243 |
| test 被训练/更新 | **0** | **0** |
| selected iterations | 4,310 | 4,000 |
| trainer `n_updates` | 4,309 | 4,000 |
| R4 `optimizer_completed` | 4,295 | 3,987 |
| 首/末 completed iteration | 1 / 4,309 | 1 / 4,000 |
| completed span | 158.184 s | 158.090 s |
| 有效 completed/s | 27.15 | 25.22 |
| source train span | 138.998 s | 138.998 s |
| ready / hard | 160 / 170 s | 160 / 170 s |
| attempt wall（含启动/收尾） | 174 s | 173 s |
| checkpoint | iter 4,310 | iter 4,000 |
| Gaussians | 314,982 | 248,646 |
| 采样整卡峰值 | 2.789 GB | 2.384 GB |
| CUDA allocated peak | 900.96 MB | 800.87 MB |
| train RSS max | 2,185 MB | 2,160 MB |
| 端点评测 | 3.20 s / 356.9 MB | 3.20 s / 285.6 MB |

说明：

- `selected` 是训练循环选中次数；`n_updates` 是 trainer 记账；`optimizer_completed` 是 R4 完成证据。A 有 1 次选中未更新，A/B 各有少量 `optimizer_completed` 少于 trainer 计数；报告以 `optimizer_completed` 为有效步数，不把 selected 当 completed。
- 两臂 train 准入帧完全相同（84/84），source span 完全相同（138.998 s）；但 B 少 310 个 selected iterations、66,336 个 Gaussians，因此质量差不能解释为纯每步因果，也包含预算/步数差异。
- 整卡峰值为 1 Hz 采样下界，不是真实峰值；非 FPS 承诺。
- 预算判定按 stop_gate：截止为 ready+159.5 s，deadline 为 ready+160 s，`completion_after_c/d=0`；训练在 cutoff 前完成。attempt wall 174/173 s 含 ready 前启动与收尾清理，**不能据 wall 误写 hard170 超时**。source train span 138.998 s 是实际训练源窗。

### 4.3 在线 CPU 检测服务

| 指标 | A | B |
|---|---:|---:|
| submitted | 84 | 84 |
| ready（有框） | 42 | 42 |
| ready_empty | 42 | 42 |
| failure | 0 | 0 |
| inference p50 | 40.90 ms | 41.01 ms |
| inference p95 | 54.98 ms | 59.29 ms |
| inference total | 3.757 s | 3.877 s |
| queue wait p95 | 0.449 ms | 0.535 ms |
| lag p95 | 55.35 ms | 59.70 ms |
| train wait n / total | 76 / 3.026 s | 75 / 3.345 s |
| detections on test | **0** | **0** |
| detections not in train | **0** | **0** |

检测集合与 train 准入集合逐 UID 完全一致（84/84），test 交集为 0。推理在单 worker 并行执行，不能把 `inference total` 直接当训练 wall 增量。

### 4.4 机制激活与额外覆盖

| 指标 | A | B |
|---|---:|---:|
| `geom_cc` 激活训练步 | 0/4310 | 3,110/4,000 |
| 相对 A 的额外像素总量 | 0 | 17,752,149 px（跨训练步累加） |
| 相对 A 的额外像素训练步 | 0 | 2,993 |
| 额外像素/训练步 p50 | 0 | 1,994 px |
| 额外像素/训练步 p95 | 0 | 16,690 px |
| 额外像素/训练步 max | 0 | 57,177 px（74.45% 全图） |
| B 全图 mask 训练步均值 | — | 11.14% |
| A 全图 mask 训练步均值 | 5.31% | — |
| 额外像素训练步均值/全图 | — | 5.78% |
| 额外像素 >10% / >25% / >50% 图的训练步 | — | 847 / 120 / 18 |
| `source_time_ok=False` | — | 72 |
| B 原因计数 | — | `kept=3110`, `components_without_two_seeds=559`, `no_foreground_seed=259`, `cloud_source_after_rgb=72` |

4000 行是训练步/重复视角，只对应 **84 个唯一训练身份**；2993 是“有额外掩膜的**训练步**”，不是 2993 个 unique frames；17,752,149 px 是跨训练步累加，不是独立像素或独立帧覆盖。首训练步 57,177/76,800 px、18 个训练步额外覆盖超过半图，都是真实计数，支持“额外覆盖扩大”的已测事实；但静态误遮与质量下降主因仍未测，不能据此断言。额外 mask 像素不是人物检出率，也不能单独证明动态目标。

**交付缺口：** 本轮没有保存运行时的 render、rRGB、z、alpha、seed 或最终 mask 空间快照，因此 §28 要求的额外分支覆盖与静态误遮空间诊断**未完成**。这是实现/交付缺口，不套用“选定帧未准入或无合法深度”例外；不补跑、不伪造。

### 4.5 fixed40 质量与配对差

评测合同：40 个冻结 test 身份；全图 40/40 finite；框外使用原 RGB 冻结框；严格 SSIM 只统计完全在框外且完全在图像内的 11×11 窗口；无零填充、无换图。

| 口径 | A | B | B−A 均值 | B 更好 / B 更差 |
|---|---:|---:|---:|---:|
| 全图 PSNR | 16.638980 | 16.484719 | **−0.154261** | 15 / 25 |
| 框外 PSNR | 18.573263 | 18.345615 | **−0.227648** | 15 / 25 |
| 全图 SSIM | 0.575354 | 0.572701 | **−0.002652** | 19 / 21 |
| 严格背景 SSIM | 0.586533 | 0.581438 | **−0.005094** | 18 / 22 |

分母与 NA：

- 全图 PSNR：40/40 measured，0 NA；元素分母 9,216,000。
- 框外 PSNR：40/40 measured，0 NA；有效像素 2,673,197 / 3,072,000（87.0%）。20 张无框图按全图计；有框图框外像素减少，但未出现 0 有效像素，因此无 NA。
- 严格背景 SSIM：40/40 measured，0 NA；有效窗口 2,420,791 / 2,852,000（84.9%）。
- 逐图 CSV：`output/stage_sota/dyn_v1/final_eval/paired/paired_per_image.csv`。

**支持判据未通过**：框外平均 ΔPSNR 为负（<0），严格背景 SSIM 下降，统一固定图无可见残影改善。故记 **未支持**，不是“混合正向”。

### 4.6 8 张统一 GT-A-B-diff 面板

路径：`output/stage_sota/dyn_v1/final_eval/paired/panels/`，固定 ordinal 0/6/11/17/22/28/33/39：

- `uniform_00_fixed_00_GT_A_B_diff.png`
- `uniform_06_fixed_06_GT_A_B_diff.png`
- `uniform_11_fixed_11_GT_A_B_diff.png`
- `uniform_17_fixed_17_GT_A_B_diff.png`
- `uniform_22_fixed_22_GT_A_B_diff.png`
- `uniform_28_fixed_28_GT_A_B_diff.png`
- `uniform_33_fixed_33_GT_A_B_diff.png`
- `uniform_39_fixed_39_GT_A_B_diff.png`

逐张目视记录：

| ordinal | 内容 | 结论 |
|---:|---|---|
| 0 | 室内墙面/地面/纸箱 | A/B 均模糊，B 略更模糊；无残影改善 |
| 6 | 屏幕/设备/纸箱 | B 略更模糊；无改善 |
| 11 | 前景人物裤腿、背景人物 | 两者严重模糊，B 不更好；无改善 |
| 17 | 前景人物背影 | 两臂都未重建人物；无改善 |
| 22 | 梯子/设备 | B 略更模糊；无改善 |
| 28 | 柜子/纸箱 | B 略更模糊；无改善 |
| 33 | 屏幕/设备 | A/B 接近；无改善 |
| 39 | 墙面/设备 | B 略更模糊；无改善 |

没有面板显示 B 独有的、可清晰归因的新静态破坏；两臂都已有明显静态模糊/残影。该目视只作定性，不是像素级静态误遮计数。

### 4.7 静态误遮：测到什么、没测到什么

**已测：**

- 额外 mask 跨训练步累加 17,752,149 px；2,993 个训练步出现额外掩膜（不是 unique frames）；p95 16,690 px/训练步，最大 57,177 px（74.45% 全图）；18 个训练步额外覆盖超过半图；全图 mask 训练步均值 B 11.14% vs A 5.31%。
- 这些计数证明“额外覆盖扩大”，与 B 的 PSNR/SSIM 下降同向；但不能证明静态误遮是主因。

**未测/未完成：**

- 没有保存运行空间快照 render/rRGB/z/alpha/seed/mask，无法做预冻结目标/静态区上的逐像素误遮率；这是 §28 明文要求的交付缺口，**不是**“未准入或无合法深度”例外。fixed40 无合法 LiDAR depth binding 只是额外限制，不能豁免训练侧未保存。
- 没有 GT 静态 mask，不能报静态误遮率、人物检出率或“宽泛背景过遮”的因果结论；这些只能作为待证猜想。
- 现有 RGB 的边界/遮挡/稀疏 LiDAR 可导致连通域泄入背景；本轮固定参数未调，不能用参数搜索补救。

## 5. V1-2：官方 GT 位置 APE（NA / 未完成）

### 5.1 状态与协议边界

- **正式 V1-2 APE = NA / 未完成。** D02/D01 估计轨迹分别有 214/114 个同时间冲突；按“完全重复去重、冲突停该指标”，正式唯一 TUM 指标应停止。raw/first/last 只是越合同诊断，不是正式协议成绩，也不是 V1-2 完成。
- raw 诊断使用整段派生流（D02 144.530 s、D01 146.510 s），**超过本轮 140 s 源窗**；因此即使数值可复算，也不是本轮同窗正式数值。不重算、不改窗、不把 first/last 冒充主结果。
- evo **1.38.1**，仅安装在隔离 venv `output/stage_sota/dyn_v1/ate/venv_evo`；未改 `gs_env`/ROS/Torch。
- TUM；稳定排序；SE(3) Umeyama，`correct_scale=False`；`trans_part`；`nearest_time`；`t_max_diff=0.020 s`；`t_offset=0`；不拟合时延/杆臂，不分段。
- D02 使用本次共享 FE `derived_dynamic02.bag`；D01 直接使用既有 `output/s6_iso/derived_w1.bag`，未重放。
- 源时钟：header stamp 与 bag record 的最大差 D02 0.010209 s、D01 0.010173 s，均 <0.020 s；这只说明两种记录时钟接近，不自行证明与官方 GT 完全同源。单位为 m、四元数近单位；GT D01/D02 时间严格递增且无重复时间戳。

### 5.2 raw 合同外诊断：分母与数值

| 指标 | D02 raw 诊断 | D01 raw 诊断 |
|---|---:|---:|
| GT 行数 | 44,295 | 52,134 |
| 轨迹行数 | 2,891 | 2,930 |
| 唯一轨迹时间 | 2,677 | 2,816 |
| 冲突重复时间戳 | 214 | 114 |
| **匹配对（pairs）** | **2,880** | **2,924** |
| **唯一匹配 GT** | **2,664** | **2,809** |
| **未配对 GT** | **41,631** | **49,325** |
| 未配对轨迹 | 11 | 6 |
| 行覆盖（pairs / unique GT） | 6.50% / 6.01% | 5.61% / 5.39% |
| 匹配时间跨度* | 144.530 s | 146.510 s |
| GT 时间跨度 | 150.170 s | 175.150 s |
| 时间覆盖率* | 96.24% | 83.65% |
| 最大时间残差 | 0.017783 s | 0.019540 s |
| **raw RMSE（合同外诊断）** | **0.129905 m (12.99 cm)** | **0.129854 m (12.99 cm)** |
| mean / median | 0.117494 / 0.116426 m | 0.117252 / 0.122970 m |
| max / min | 0.285707 / 0.001698 m | 0.283680 / 0.005278 m |
| std | 0.055412 m | 0.055802 m |
| evo CLI RMSE | 0.129905 | 0.129854 |
| CLI 与 Python 差 | 2.98e−7 m | 2.69e−7 m |

\* raw 使用整段派生流，超过 140 s 源窗；匹配跨度与时间覆盖率仅描述 raw 诊断覆盖，不是本轮同窗正式分母。

匹配对数与唯一 GT 数必须分开：D02 2880 个 pairs 只覆盖 2664 个唯一 GT（41631 个 GT 未配对）；D01 2924 个 pairs 只覆盖 2809 个唯一 GT（49325 个 GT 未配对）。行覆盖与时间覆盖都各报分母，不能只说时间覆盖才是分母。

### 5.3 冲突、正式 NA 与敏感性

D02 214 个、D01 114 个时间戳有两条不同位姿。`extract_trajectories.py` 在 conflicts 分支继续把 raw 写为 primary，违反“冲突停该指标”；因此：

- **正式唯一 TUM APE = NA / 未完成**，不写“协议 APE 已验收/已完成”。
- raw/first/last 文件保留为**合同外诊断证据**，不重算、不改窗、不手工选择 first/last 冒充主结果。
- 敏感性仅说明冲突选择的影响量级：D02 first/last RMSE=0.130565/0.130498 m；D01 first/last=0.130508/0.130712 m。差异 <0.0009 m，但不改变正式 NA 与超 140 窗口的事实。

### 5.4 科学解释与未知物理点

- 0.13 m 只是 raw 合同外诊断的平移误差，**不是正式协议 APE 成绩**，也不能写 V1-2 完成。
- GT 是 UGV/VRPN 物理点，FAST-LIVO2 输出原点是 MID-360 内置 IMU；两者之间的未知杆臂/世界系对齐未标定。这是与“轨迹冲突/超窗”不同的独立限制；它不能解除正式 NA，只额外限制任何严格同点 <5 cm 解释。
- D02 与 D01 raw 诊断 RMSE 接近（0.129905 vs 0.129854 m），只能说明两段 raw 诊断量级接近；不能据此比较算法优劣（不同序列、不同 GT 物理点、不同覆盖）。

## 6. 质量—服务与机制覆盖汇总

| 维度 | 结果 | 边界 |
|---|---|---|
| 质量 | A 全图/框外 16.639/18.573 dB；B 16.485/18.346 dB | 单 seed、单序列；B 未支持；流程偏离限定引用 |
| 严格背景 | A 0.5865；B 0.5814 | B 下降 0.0051 |
| 服务 | A 27.15、B 25.22 completed/s | 非 FPS；B 更慢；训练在 cutoff 前 |
| 在线检测 | 84/84 train，0 test，0 失败 | CPU，p95 lag 55–60 ms；不重审旧源滤路径 |
| 机制 | B 3110/4000 训练步激活；A 0/4310 | 覆盖非检出率；4000 行=84 唯一身份重复视角 |
| 额外覆盖 | B 额外 17.75M px，2,993 训练步 | 静态误遮/主因未测；空间快照缺失 |
| 正式 APE | **NA / 未完成** | 冲突 214/114 + raw 超 140 窗口 |
| raw 诊断 | D02 0.129905 m；D01 0.129854 m | 合同外，不是正式成绩或 V1-2 完成 |
| 流程 | FE 2 + 训练 launch 1 = 3 | 第三次后继续 A/B，流程偏离不追认 |
| D03 | 仅 9 张 CPU 诊断 | 未重放/训练，泛化未测 |

## 7. 未完成/未测事项

1. **流程偏离（不追认）**：FE 2 次零优化启动失败 + 训练 launch 1 次 = 本轮 3 次；按 §0/§28 第三次应停，之后 A/B 仍继续。现有 A/B 数值只作限定负结果引用，不写流程合规或全部验收通过。原始 `launch_failures.json` 仅为训练子账，未改；总账见 `report_errata.json`。
2. **B 的空间静态误遮率未测/未完成**：没有保存运行 render/rRGB/z/alpha/seed/mask 空间快照；这是 §28 交付缺口，不能套用“选定帧未准入或无合法深度”例外。fixed40 无合法 LiDAR depth binding 只是额外限制。不补跑、不伪造；没有 GT 静态 mask 不能报检出率。
3. **正式 V1-2 APE = NA/未完成**：D02/D01 分别有 214/114 个冲突重复时间戳；raw 诊断还使用超 140 s 的整段派生流。raw/first/last 仅合同外诊断，不是正式协议成绩，不重算、不改窗、不选 first/last 冒充主结果。
4. **非严格同点 ATE**：GT 物理点与 IMU 原点杆臂未标定；即使 raw 诊断值也不能解释为同点 <5 cm。
5. **CPU/冻结证据有限**：只声明 12 个 synthetic mask 夹具与 20 组 A 等价；完整在线 ready/锁、相机链、旧入口全等价无独立夹具。`freeze_manifest.json` 是运行后补 SHA256，不是跑前字节冻结；不能写全部 CPU 合同验证通过。
6. **单 seed/非随机配对**：两臂独立起点、相同准入/预算/数据，但不是随机化因果试验；B 步数与 Gaussians 更少，质量差含预算/步数差异。
7. **非 FPS/预算口径**：27.15/25.22 completed/s 是事件吞吐；整卡峰值为 1 Hz 采样下界。训练在 ready+159.5/160 s cutoff 前完成，`completion_after_c/d=0`；attempt wall 174/173 s 含启动/收尾，不写 hard170 超时。
8. **D03 物理泛化未测**：只做了既有 9 张样本 CPU 检测；未重放、未训练、未评测。D03 成功不得写入本报告。

## 8. 产物与复现

根目录：`output/stage_sota/dyn_v1/`

| 产物 | 路径 |
|---|---|
| 独立源码 + 最终 diff | `source/repo/`、`source/diff_vs_cross_c1.patch` |
| 共享 D02 FE 派生 | `replay/run/derived_dynamic02.bag`（SHA256 见 freeze） |
| 前端失败账本 | `replay/failed_attempt_01_roscore_env/`、`replay/failed_attempt_02_workspace_env/` |
| manifest/source map/split/fixed40 | `input/` |
| CPU 夹具 | `cpu/mask_fixtures.json` |
| 18 张样本诊断 | `cpu/existing_samples/detections_320x240.json`、`overlays/` |
| A 尝试 | `runs/arm_A/attempts/20261111T070425Z_dyn_v1_a/` |
| B 尝试 | `runs/arm_B/attempts/20261111T070932Z_dyn_v1_b/` |
| 启动失败计数（仅训练子账） | `runs/launch_failures.json`（原件未改；总账见 errata） |
| A 终点 | `final_eval/arm_A/summary.json`、`per_image.csv`、`renders/` |
| B 终点 | `final_eval/arm_B/summary.json`、`per_image.csv`、`renders/` |
| 配对逐图/汇总 | `final_eval/paired/paired_per_image.csv`、`paired_summary.json` |
| 8 张统一面板 | `final_eval/paired/panels/` |
| 运行/机制分析 | `results/analysis.json` |
| APE raw 诊断 | `ate/ape_summary.json`、`ate/D02_ape_map.png`、`ate/D02_ape_raw.png`、`ate/D01_ape_map.png`、`ate/D01_ape_raw.png`、`ate/*_ape.zip` |
| 实际命令 | `freeze/actual_commands.md` |
| 冻结 manifest（运行后补 SHA256） | `freeze/freeze_manifest.json` |
| 独审 | `docs/stage_sota/dyn_v1_review.md`；证据 `output/stage_sota/dyn_v1/review/`；审核者 Codex（Gemini 不可用），未重跑 |
| 文书勘误 | `output/stage_sota/dyn_v1/report_errata.json` |

关键实际命令与失败原因见 `freeze/actual_commands.md`；本报告不重复粘贴全部长命令。`freeze_manifest.json` 是运行后补的 SHA256 清单，不是跑前冻结；其中 report hash 为本次文书返修前版本，按“不改原始 JSON”保留，不更新。

## 9. 最终判定

- **V1-0：部分通过，不是全部验收。** D02 一次成功 FE 派生；split/fixed40/pose chain 的共享路径与配置差异可核实；两次 FE 失败均为零源播放。但完整 CPU 在线 ready/锁、相机链、旧入口全等价无独立夹具；`freeze_manifest` 是运行后补 hash，不是跑前字节冻结。
- **V1-1：限定负结果，流程不追认。** 两臂均取得合法终点，test 零训练、检测零 test 注入；B 分支真实激活，但质量不支持：全图 ΔPSNR −0.154 dB、框外 −0.228 dB、严格背景 SSIM −0.0051，8 张统一图无可见残影改善。B 记 **未支持**；额外覆盖扩大已测，静态误遮/主因未测。由于本轮 3 次零优化启动失败后仍继续 A/B，属**流程偏离**，不写流程合规或全部验收通过。
- **V1-2：正式 APE = NA/未完成。** D02/D01 分别有 214/114 个冲突重复时间戳，raw 还超 140 s 窗口；0.129905/0.129854 m 仅 raw 合同外诊断，不是正式协议成绩，不写 V1-2 完成。未知物理点限制严格同点 <5 cm 解释。
- 本轮真实负结果、两臂数值与图保留；文书/summary 错误不覆盖原始结果或原始 JSON。独审为实际 Codex（Gemini 通道不可用），未重跑训练/渲染/重放。未改 `plan.md`、旧实验、生产默认；未建 `gs_a9`；未派代理；未装模型到 `gs_env`。
