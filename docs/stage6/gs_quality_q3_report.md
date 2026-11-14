# GS-Q3：S4 同终点在线配置质量读数（CPU 复用，不新增训练）

日期：2026-10-31。对象：`plan.md` §12.8.46（预授权第一分支）。本报告只交付事实，**不宣布审查通过、不宣布质量通过**；不改 `plan.md`、`review.md`、`paper_evidence.md`，不改 S4 原始 attempt/测量产物。

执行边界：**仅 CPU 整理与查看既有图片**。未启动训练、续训、ROS/bag 播放、CUDA/GPU 预检或渲染；未重跑已有评测。唯一 GPU 来源是 S4 主运行已经保存的同一终点 checkpoint 与既有 40 图渲染。

## 1. 结论摘要

| 项 | 结果 |
|---|---|
| 质量读数来源 | 直接复用 S4 主运行既有 `fixed40_rgb_watermark_subset/`（40 图，`diagnostic_only=true`） |
| 同一 checkpoint | `terminal_002359.pth`，sha256 `0bf04911…c5521`，iteration 2359，68476 Gaussians |
| 清单身份 | **40/40 完整**：ordinal/image_md5/split 与冻结 manifest 逐行一致；GT 副本 40/40 与 manifest 图像像素一致。**这是清单身份，不等于在线接纳。** |
| 在线接纳 | 12/40 作为 test holdout 被接纳（`n_updates=0`）；28/40 在到达时被 `low_motion` 丢弃；最差 5 图全部属于后者 |
| 40 图 PSNR | mean **14.5924 dB**，median 13.8720，pooled **14.0723**，min 10.7965（#32），max 21.5592（#36） |
| 40 图 SSIM | mean **0.5429**，median 0.5438，min 0.3899（#09），max 0.7108（#36）；仅复核既有逐图值的汇总，未重算像素 |
| 最差 5 图 | #32、#18、#06、#21、#33；可见类型均为**重度模糊 + 缺块**，漂浮/动态残影无法由图确认 |
| 新增训练 / 新 GPU 评测 | **0 / 0** |
| 通过线 | **不预设 dB 通过线**；旧 14.5808 dB 为不同地图/协议历史读数，**不作可归因对照** |
| 旧正式协议 | `terminal/manifest.json` 的 `quality_adopt=false` **原样保留**；本报告不伪造正式 fixed-40 通过 |
| 离线全量训练上限 | 现有产物中未定位到与该 checkpoint/清单可比的同 40 结果，**不运行、不提供该上限** |

**一句话：**在已查看的 7 张（最差 5 图 + #36 + #12）中，当前在线配置的同一终点地图呈重度模糊/低频与结构缺失；最差 5 图接近“灰场 + 少量模糊痕迹”，不是局部噪声或少量漂浮点主导。该视觉判断不扩写为其余 33 张的全局结论。

## 2. 冻结基线

### 2.1 Checkpoint 与终点状态

| 项 | 值 |
|---|---|
| checkpoint | `output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth` |
| sha256 | `0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521` |
| 大小 | 48,490,458 bytes |
| iteration / map_epoch | 2359 / 4126 |
| Gaussian 数 | **68476** |
| snapshot digest | `da988911…a134c` |
| terminal manifest | `ctl_s0/model/tmr_r3/terminal/manifest.json`，sha256 `e2c9e020…6ddee` |
| `quality_adopt` | **false**（`strict_same_budget_quality_adopt=false`，原样保留） |
| terminal 支持 / receipt | n_supported 77；receipt_count 2358；stop_gate_valid true |
| 实际消费水位 | 139.918805 s（`target_label=actual_consumed_watermark_not_target_140`） |

### 2.2 实际在线配置（以 attempt 级 argv + `slam_cfg.json` 为准）

| 项 | 值 |
|---|---|
| seed / window / reset cap | 0 / 32 / 0.1（`opacity_reset_value=0.1`，interval 3000） |
| AUX 未知策略 / 首更优先 | `skip` / `provider_new_frame_priority_n=1` |
| 去重 | `use_exact_vectorized_dedup=true`、`use_vectorized_dedup=false`、`lockfree_dedup=false` |
| R4 / stop gate / submit ledger | R4 开启；`--tmr_stop_gate`、`--tmr_submit_ledger` 均在实际 argv |
| 时间对齐 | `recv` |
| legacy 发布 / D5 / 动态清理 | `publish_dynamic_voxels=false`、`prune_dynamic_gaussians=false`、`dynamic_voxel_dir` 空；**这不等于动态 mask 关闭** |
| 动态 mask / RGB 监督 | `dynamic_mask_from_depth=true`、`dynamic_mask_from_residual=true`、`exclude_dynamic_from_rgb_loss=false`；RGB 为**整幅图监督**，depth/normal 也不做动态排除；`lambda_normal=0.05`、`lambda_dist=0.0` |
| 动态 mask 占比（既有采样） | 235 条 `loss_log.csv` 采样：`dynamic_mask_ratio` 均值约 **0.41%**（最大 1.35%），`depth_dynamic_mask_ratio` 均值约 **0.68%**（最大 2.12%）；这些像素只被记录，未从 RGB 监督中剔除 |
| 深度/渲染 | `depth_ratio=0.0`、`resolution=-1`、`eval_skip_lpips=true`；渲染分辨率 320×240 |
| 几何 | P1 等训练/几何配置沿用 S4/S3 入口，本轮未改、不重审 |

说明：`use_exact_vectorized_dedup=true` 未显式出现在 train argv，是 `slam_cfg.json` 的实际入口默认/配置值；本报告以 cfg 与 argv 的组合为准。动态 mask 的占比记录很小，**不能写成动态 mask 屏蔽了大部分监督**；其下游候选点/voxel 统计本轮未复核，不作结论。

### 2.3 评测参数（既有 subset 产物）

| 项 | 值 |
|---|---|
| 冻结清单 | `output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json`，sha256 `eb9b196a…d6e1` |
| 渲染工具 | `scripts/gs_q1_render_quality.py --allow-partial`（既有产物，本轮未重跑） |
| PSNR | `utils.rgb_metrics.metric_record`（`rgb_sse_v1`，全图，230400 像素/图） |
| SSIM | `utils.loss_utils.ssim`（11×11，`size_average=True`） |
| 产物自标 | `diagnostic_only=true`，`endpoint=NOT the fixed-40 endpoint; partial diagnostic only` |

**关于“diagnostic”标签：**该 subset 由既有脚本的 partial 路径生成，脚本按自身规则标为 diagnostic；但它实际覆盖 40/40，最晚参考帧 `rgb_progress_sec=138.1373 s`，低于实际消费水位 139.9188 s。本报告因此把它作为**同一 checkpoint 的 40 图离线读数**复用，同时保留其 diagnostic 标签，**不把它改写为旧正式 fixed-40 协议通过**（terminal `quality_adopt=false` 不变）。

## 3. 身份覆盖与复用核验（CPU）

- 40 行 `per_image.csv` 与冻结 manifest 逐行一致：`ordinal`、`image_md5`、`split=test` 全部匹配，n=40。
- 40 个 `*_gt.png` 与 manifest `image_path` 解码后逐像素一致（PIL RGB 比较，40/40）；GT PNG 是重新编码文件，不能用文件字节 mtime/hash 直接比较。
- **清单身份 ≠ 在线接纳。** 40 张固定清单中只有 12 张在 S4 在线流水线中作为 test holdout 被接纳（`n_updates=0`），另外 28 张在到达时被 `low_motion` 门丢弃，从未进入训练或测试流；最差 5 张全部属于这 28 张。分组观测（引自 Haiku Q3 审查 §5，见 `docs/stage6/gs_quality_q3_review.md`）：

| 组 | n | PSNR mean | SSIM mean | 在线状态 |
|---|---:|---:|---:|---|
| admitted_test | 12 | 15.574 dB | 0.572 | 作为 test holdout 被接纳，`n_updates=0` |
| dropped_low_motion | 28 | 14.172 dB | 0.531 | 到达时被 `low_motion` 丢弃，从未进入训练/测试流 |

- 两组的 1.4 dB 差异是**观测性差异，不是因果**：样本量 12 vs 28 不平衡，且与源进度（admitted 均值约 78.2 s、dropped 约 65.8 s）、视角位置、低运动门混杂。不能据此改门槛、认定“旧视图遗忘”或“缺 Gaussian”；本轮也不作这些结论。
- **SSIM 只复核既有逐图值的汇总，没有重算像素**；PSNR 由 `per_image.csv` 的 SSE/n 复算并核对公式，pooled 公式为 `-10*log10(sum(sse_rgb)/sum(n_elements))`，差值 <1e-12。
- 未调用渲染、未加载 GPU、未生成新图；仅复制索引、CSV/JSON 与 5 张既有 compare PNG 到 `output/s6/gs_quality_q3/`。
- 复用来源与哈希：`output/s6/gs_quality_q3/analysis/frozen_baseline.json`、`output/s6/gs_quality_q3/SHA256SUMS.txt`。

## 4. 40 图质量表

汇总：

| 指标 | PSNR (dB) | SSIM |
|---|---|---|
| mean | **14.5924** | **0.5429** |
| median | 13.8720 | 0.5438 |
| pooled | **14.0723** | — |
| min | 10.7965（#32） | 0.3899（#09） |
| max | 21.5592（#36） | 0.7108（#36） |

逐图（`rgb_progress_sec` 为源进度；rank 1 = PSNR 最低）：

| # | image_md5 | progress (s) | PSNR | SSIM | rank |
|---:|---|---:|---:|---:|---:|
| 00 | `220736c5` | 0.101 | 13.8261 | 0.5342 | 20 |
| 01 | `0683cd40` | 0.905 | 13.9179 | 0.5538 | 21 |
| 02 | `6f73a497` | 1.700 | 14.5393 | 0.5486 | 26 |
| 03 | `ee8b5088` | 11.702 | 13.4743 | 0.4982 | 15 |
| 04 | `82ad9954` | 15.305 | 13.6126 | 0.5754 | 17 |
| 05 | `c420c292` | 17.700 | 14.3442 | 0.4349 | 24 |
| 06 | `b25d235f` | 21.302 | 12.0999 | 0.5475 | 3 |
| 07 | `541f987e` | 26.102 | 14.8365 | 0.6143 | 30 |
| 08 | `b501b2d3` | 32.903 | 13.8239 | 0.4072 | 19 |
| 09 | `630052bc` | 33.708 | 13.7284 | 0.3899 | 18 |
| 10 | `c2ff4f87` | 38.628 | 14.7263 | 0.5711 | 29 |
| 11 | `f6859981` | 39.705 | 16.3107 | 0.6332 | 34 |
| 12 | `6cf0a97f` | 42.502 | 17.5255 | 0.6813 | 35 |
| 13 | `7c294208` | 42.905 | 18.9012 | 0.6593 | 36 |
| 14 | `7717ac8f` | 51.699 | 13.4338 | 0.4600 | 14 |
| 15 | `e40ef51b` | 52.907 | 12.9403 | 0.4661 | 7 |
| 16 | `84b10177` | 57.303 | 14.5151 | 0.6116 | 25 |
| 17 | `87f8deab` | 58.903 | 12.7023 | 0.5611 | 6 |
| 18 | `1da6491f` | 62.506 | 11.6096 | 0.5164 | 2 |
| 19 | `d09fef56` | 64.106 | 12.9989 | 0.5845 | 10 |
| 20 | `58ae5aba` | 70.535 | 15.0336 | 0.5403 | 31 |
| 21 | `78dacdf7` | 76.132 | 12.3468 | 0.4251 | 4 |
| 22 | `c6838658` | 76.567 | 12.9423 | 0.4529 | 8 |
| 23 | `b19a0346` | 78.930 | 13.0884 | 0.4087 | 11 |
| 24 | `6841eb41` | 87.331 | 16.1577 | 0.6604 | 33 |
| 25 | `7dca4121` | 94.134 | 14.2828 | 0.5438 | 23 |
| 26 | `19062ac6` | 94.533 | 13.9257 | 0.5076 | 22 |
| 27 | `83bb5e23` | 95.328 | 13.2086 | 0.4519 | 12 |
| 28 | `0885f6ba` | 102.920 | 14.5956 | 0.5309 | 27 |
| 29 | `84dfb239` | 106.133 | 13.5327 | 0.5606 | 16 |
| 30 | `2fd39751` | 108.128 | 14.6598 | 0.4738 | 28 |
| 31 | `21feca0f` | 110.123 | 15.8405 | 0.4756 | 32 |
| 32 | `68347d73` | 112.127 | 10.7965 | 0.5168 | 1 |
| 33 | `a4d2f6fe` | 115.321 | 12.4964 | 0.5439 | 5 |
| 34 | `f66fb344` | 118.121 | 13.4253 | 0.5479 | 13 |
| 35 | `abb5a95b` | 121.725 | 12.9856 | 0.4294 | 9 |
| 36 | `8b9457d4` | 132.519 | 21.5592 | 0.7108 | 40 |
| 37 | `d5170e29` | 134.723 | 19.7136 | 0.6950 | 38 |
| 38 | `8c500e7e` | 135.338 | 19.3441 | 0.6957 | 37 |
| 39 | `f55e140f` | 138.137 | 19.8928 | 0.6947 | 39 |

完整列（含 mse/sse/n_elements、标签列）：`output/s6/gs_quality_q3/quality_table.csv`。

## 5. 最差 5 图与可见问题类型

排序只按 PSNR；**类型标签来自对既有 compare PNG 的实际查看，不由分数自动推断**。

| rank | # | image_md5 | PSNR | SSIM | progress (s) | 在线接纳 | 可见类型 | 不确定/缺证 |
|---:|---:|---|---:|---:|---:|---|---|---|
| 1 | 32 | `68347d73` | 10.7965 | 0.5168 | 112.127 | dropped_low_motion | **模糊、缺块** | 漂浮（孤立小块无法确认） |
| 2 | 18 | `1da6491f` | 11.6096 | 0.5164 | 62.506 | dropped_low_motion | **模糊、缺块** | 漂浮（暗带无法确认） |
| 3 | 06 | `b25d235f` | 12.0999 | 0.5475 | 21.302 | dropped_low_motion | **模糊、缺块** | 漂浮（疑似小片） |
| 4 | 21 | `78dacdf7` | 12.3468 | 0.4251 | 76.132 | dropped_low_motion | **模糊、缺块** | 漂浮、动态残影均无法由图确认 |
| 5 | 33 | `a4d2f6fe` | 12.4964 | 0.5439 | 115.321 | dropped_low_motion | **模糊、缺块** | 疑似漂浮小片；行人缺失/残影不可区分 |

逐图观察（现有 `worst_*_compare.png`，左 GT、右渲染）：

- **#32**：渲染接近均匀灰蓝，桌面、电视、艇等主体结构不可辨；仅少量模糊暗带/孤立小块。重度低频 + 大面积结构不可辨；不能确认有独立漂浮体。
- **#18**：整体深灰，电视/桌只剩模糊暗块，结构大面积不可辨；中心暗带无法判定为漂浮。
- **#06**：接近空白灰场，仅少量细矩形和暗点；疑似孤立小片，但无法由图确认漂浮。
- **#21**：GT 中两名行人、桌子、梯子均未清晰重建；右侧暗块与斜线无法判定为人/物残影、漂浮还是缺失。**动态残影不能仅凭单帧或分数确认。**
- **#33**：大面积墙面/地面低频模糊，GT 中行人未清晰重建；中央孤立暗矩形与右侧浅色块疑似漂浮片，但无法确认；渲染中行人是未重建还是残影不可由图确定。

“缺块”在这里指**可见结构大面积不可辨**，不等于已证明 Gaussian 几何不存在；漂浮/动态残影继续保持“不确定”。补充查看 **#36**（21.5592 dB）与 **#12**（17.5255 dB，并非最高分）：即使最高分视图 #36 也明显模糊、细节被抹平。已查看的 7 张中，最差 5 图不是孤立局部伪影；不把这 7 张的观察扩写为其余 33 张的全局结论。

## 6. 当前可见问题与下一候选证据

**已查看样本中的最大可见问题：重度模糊/低频与大面积结构不可辨。** 查看最差 5 图与 #36、#12 时，未见“少量漂浮点主导”的模式；最差 5 图几乎退化为灰场，#36 也缺细节。

可供下一轮使用的证据（仅相关，不作因果）：

- 40 图 PSNR 与源进度的 Pearson r ≈ **0.317**；前 10 图（源进度 0–34 s）mean 13.8203 dB，最后 4 图（132–138 s）mean **20.1274 dB**。后段视图更好，但源进度、视角位置、在线接纳状态三者混杂，不能单独解释为“旧视图 revisit 不足”。
- 最差 5 张全部是 `dropped_low_motion`；12 张 admitted test holdout 的 PSNR mean 15.574 dB，28 张 dropped 为 14.172 dB。这是观测差异，不是因果；两组样本量和进度分布不同，**不能据此改门槛、认定旧视图遗忘或缺 Gaussian**。
- 既有 `loss_log.csv` 的训练视角 PSNR 分段 15.93→16.77→16.83 是**不同训练相机的采样均值**，不是同视图收敛曲线；234 个 `convergence_status=fail` 也不能当收敛证据。若后续引用，只能作为训练视角采样描述。
- 单次在线运行、无单变量消融；不能把模糊归因于窗口、reset、AUX、去重、P1 或训练预算中的任何一项。

**下一候选（计划草案，需 Planner 决定，本轮不执行）：**

1. **主因需要定位。** 先在同一 checkpoint 下检验最差视图与“临近的已接纳训练视图”的可见支撑与误差，区分“覆盖/可见支撑不足”“几何/位姿误差”“优化不足/窗口效应”；只有定位后才能决定是否做 revisit、训练量或密度等单变量实验。
2. 不直接把 revisit、改训练量或改密度当作已证优化；不预设 dB 门槛。相关性与分组差异只保留为待定位线索。

## 7. S4 报告最小文档勘误（仅文档）

本轮对 `docs/stage6/gs_service_s4_report.md` 做最小勘误，**未改生产代码、S4 raw/attempt、`task.patch`/`task.diff` 或任何测量数据**：

1. 开头“本轮仅 CPU”改为“本报告整理阶段仅 CPU”，避免把主运行本身说成 CPU。
2. 持锁累计注明为 `time.time()` **墙钟**、非单调；只统计 extend、排除等锁、不含 bootstrap。
3. NVML 查询计数注明**包含抛异常但已耗时的调用**（当前 155 次），init/handle 与 `nvidia-smi` 回退不计。
4. max gap 注明为**全程 host-monotonic 相邻事件间隔**（不限 W）；`accept_train` 的 1.904 s 在 W 内但不破坏 5 s 桶连续性。
5. 包级 `prepare.json`/`commands.json` 的旧 `pair_live_bag_index` 与缺 stop gate 参数，注明**以 attempt 实际 argv/cfg 为准**；文件“与主运行字节相同”仅为 mtime 推断，主运行 `train_slam.py` 字节快照仍**缺证**。
6. 更新 `output/s6/gs_service_s4/SHA256SUMS.txt` 中该报告条目的 hash（`4fa6c86a…` → `cd99a48b…`）；S4 主运行结论与探针超额事实不变，超额 probe 仍不作速度对照或锁归因。

## 8. 限制

- 这是**同一在线终点的离线读数**，不是旧正式 fixed-40 协议通过；terminal `quality_adopt=false` 保留。
- 既有 subset 自标 `diagnostic_only`，虽然 40/40 齐全，仍不改变其标签与旧协议状态。
- **清单身份 40/40 不等于在线接纳 40/40**：只有 12 张是 test holdout（`n_updates=0`），28 张被 `low_motion` 丢弃；最差 5 张全部属于后者。
- 没有离线全量训练的同 40 结果可比，故不提供“训练上限”。
- 视觉标签仅覆盖已查看的 7 张，是单帧静态审查；动态残影/漂浮在没有时序或多视角证据时只能标“不确定”；“缺块”不证明 Gaussian 几何缺失。
- SSIM 未重算像素，只复核既有逐图值的汇总；PSNR 统计公式已核对。
- 分组 15.574/14.172 dB 与进度相关（r≈0.317）均为观测值；样本量、进度、视角与接纳状态混杂，未做单变量消融，不能归因于窗口、reset、AUX、去重、P1 或训练预算，也不能据此判定遗忘或缺 Gaussian。

## 9. 产物与差分

- 本报告：`docs/stage6/gs_quality_q3_report.md`。
- 质量根目录：`output/s6/gs_quality_q3/`
  - `summary.json`、`quality_table.csv`、`worst5_labels.json`、`worst5_labels.csv`
  - `reuse/summary.json`、`reuse/per_image.csv`（S4 既有产物副本）
  - `worst5/`（5 张既有 compare PNG 副本）
  - `analysis/frozen_baseline.json`、`analysis/coverage.json`、`analysis/recompute.json`
  - `baseline/`（开工 dirty 快照与 S4 报告勘误前副本）
  - `task.diff`、`task.patch`、`SHA256SUMS.txt`、`provenance.json`
- 生产代码改动：**无**。本轮 diff 仅文档（Q3 报告 + S4 报告勘误），**相对 Q3 开工 dirty 快照**；`output/` 已被 `.gitignore` 忽略，产物以 hash 清单留存。
- 已按 Haiku Q3 审查 §7 修订本报告、`summary.json`、`worst5_labels.{json,csv}` 的说明文字；原始数值、40 图 CSV、图片与 S4 raw 未改。
- 未改 `plan.md`、`review.md`、`paper_evidence.md`；未改 S4 原始 attempt、探针记录、checkpoint 或渲染图；S4 `task.patch` 未改。

## 10. 交接

Q3 同轮文档勘误与 hash 刷新已完成，交 Haiku 复看；Planner 再制定下一轮计划并等待用户反馈。本轮不继续自动第三轮，不运行下一优化。
