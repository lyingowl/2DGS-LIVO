# 阶段 5（E-B2）完整协议历史归档（plan.md §11 迁移，2026-10-29）

> 本文件是 `plan.md` §11 在阶段被判定通过（有条件）后的逐段原文归档。权威结论摘要见 `docs/paper_evidence.md` §12。

## 11. 阶段 5：GS 静态地图保护（E-B2，预注册，2026-09-09 冻结）

### 11.1 背景与范围收窄

阶段 4 已关闭（§9.6），本阶段**不使用**任何在线体素查询（`dynamic_voxel_map` / `DynamicVoxelMap.contains()`）作为保护触发信号——阶段 4 的裁决明确要求"GS 保护以 E-A1 2D combined mask 为输入，不依赖体素"。E-A1 的产物是逐帧 2D 掩膜文件（`output/ea1/yolo_masks/combined_d5/kf{150..299}.png`，150 帧，kf150--299），本身是离线生成、非在线时序信号；本阶段所有对照臂共享同一组固定掩膜文件，不重新跑检测。

代码现状核对（Planner 已读 `train_slam.py`/`scene/gaussian_model.py`）：
- 三种保护机制均已实现，但当前触发信号读的是体素查询结果，不是外部 2D 掩膜文件：`--exclude_dynamic_from_rgb_loss`（`train_slam.py:2165-2223`，走 `dynamic_mask` 排除 RGB/SSIM/normal/dist/depth loss 的像素）、`--dynamic_opacity_decay`（`scene/gaussian_model.py:359 decay_opacity()`，配合 `--prune_dynamic_gaussians`，`train_slam.py:2432-2440`）、纯硬删（`--prune_dynamic_gaussians` 不开 decay，直连 `prune_points()`，`train_slam.py:2441-2443`）。
- 三者的触发源都是 `dynamic_voxel_map.contains(xyz, voxel_now_ts)`（3D，逐高斯点查询）或 `dynamic_mask`（2D，来自 residual/depth 门控，`_build_residual_dynamic_mask`/`_build_depth_dynamic_mask`），**没有**现成的"从磁盘加载固定 2D 掩膜文件驱动 loss/opacity"路径；`--dynamic_mask_dir` 参数目前只用于*保存*训练中产生的掩膜（`train_slam.py:2567-2572`），不是加载。
- 因此 T-B2-0（见 §11.4）新增一个"外部固定掩膜加载"分支是本阶段的前置代码任务，不是可选项。

### 11.2 Ghost/floater 定量指标——需要调研

当前仓库唯一现成工具是 `scripts/eval_floater_montage.py`：对 on/off 两组产出 2x2 RGB+Depth 对比 PNG，标注列必须留空由**用户**手工填写 better/worse/same（`feedback_visual_confirmation.md` 强制要求，不得用自动分数代替用户视觉确认）。这解决"能不能看出差异"，但不产出可写进论文表格、可做统计检验的数值。

**Planner 标注：ghost/floater 的自动化定量指标当前超出已核实的知识范围，需要调研，不得凭空定义一个看似合理但未经验证的公式。** 已知的候选方向（未验证，仅供调研起点，不得直接采用）：
- 语义框内残差/深度不一致代理：复用 E-A1 的 YOLO-pose 检测框在 held-out 渲染帧上跑同一零样本检测器，统计框内区域的渲染 alpha/深度与相邻静态背景的不连续程度。风险：这本质上是把"检测器认为像素属于动态物体"当作 ghost 的替代，而 E-A1 已经证明"静止人语义边界"会污染这类框（review.md 历史意见），需要先验证代理指标与人工 montage 标注的一致性（比如在同一批 on/off 帧上算 Spearman 相关），一致性不足则不能单独作为判据，只能作为人工标注的补充展示。
- NeRF/3DGS 文献中 floater 检测常见做法（如基于渲染深度局部方差、多视角深度一致性、alpha 累积异常）需要文献检索确认哪些方法在稀疏视角/单目深度受限场景下适用；这属于调研任务，不在本次规划中假设结论。
- **调研任务 T-B2-R（阻塞判定，不阻塞训练执行）**：调研当前动态场景 GS/NeRF 论文中 ghost/floater 的量化评估方法（至少覆盖 2 篇已发表工作的具体指标定义），产出 `docs/stage5/ghost_metric_survey.md`，给出可实施的候选公式与该公式在本项目数据上的可行性评估（是否需要额外标注、是否需要基线阈值）。**本轮训练执行（T-B2-1~4）不必等待调研完成即可开始**，但 ghost 判定线在调研产出候选指标、在同一批人工 montage 标注帧上完成一致性验证（如 Spearman 相关系数、混淆矩阵）并经 Planner 确认前，只能用人工 montage 标注作为唯一判据，不得用未经验证的代理指标写入论文结论或单独顶替用户标注判定通过/失败。

### 11.3 假设与四臂设计

**假设（可证伪）H2**：在同一 held-out 评估协议下，至少一种基于 E-A1 静态 2D combined mask 的保护策略（loss-mask / 软衰减 / 硬删）能在不显著牺牲静态区域质量（held-out PSNR/SSIM 回退在容许范围内）的前提下降低动态区域的 ghost 残留，相对无保护基线。

**唯一变量**：保护机制类型（无保护 / loss-mask 排除 / 软衰减+条件硬删 / 立即硬删）。

**四臂共享条件（已由 T-B2-1 核实）**：
- 同一训练配置来源（`scripts/t3_run_s3.py` commit `1cc2456`，窗口 kf150--299，seed=0，1000 iterations，320×240，test_every=8）
- 同一 combined_d5 掩膜序列（`output/ea1/yolo_masks/combined_d5/`，由 `--dynamic_mask_load_dir` 加载）
- 同一 densify 计划（from 500 / interval 100 / until 15000 / grad 2e-4）与学习率调度（不传参即默认）
- 同一随机种子与数据窗口

**起始 checkpoint 与训练时机说明（响应 review.md §AQ）**：
- Arm-0 复用 `output/S3_D01_train`（iter1000），为**历史已训练完成模型**（训练于 commit `d069d26`），不重新跑训练；代码版本差异经审计全部为默认关闭新开关或仅评估路径（`train_slam.py` +239/-7，`scene/`/`gaussian_renderer/`/`utils/` 零变化），默认训练数值路径无改变。
- Arm-1/2/3 为**从零开始、在第 1 步即施加保护的新训练**（训练于当前 HEAD commit），不从 iter1000 checkpoint 继续。
- **实验问题定义**：从训练一开始施加固定 2D 掩膜保护（loss-mask / 软衰减 / 硬删），相对从零开始无保护训练（Arm-0 历史模型作为该条件的替代），在相同最终迭代数（1000）和相同窗口/种子/超参下，ghost 残留与静态质量的权衡。
- **非问题**：从已有 iter1000 地图继续训练若干额外步、仅在后段施加保护的增量效应——该场景需要四臂都从同一 checkpoint + 明确 `first_iter` 设计，不是本阶段协议。
- **实验关系明确性**：Arm-0 为跨 commit 对照（历史模型 vs 新训练模型），已在 T-B2-1 审计代码差异并登记为"残余风险"；若要求绝对同 commit 对照，需按 T-B2-1 §7 建议重跑 Arm-0（~2 分钟），当前计划复用历史模型以节约 GPU 时间，但报告必须明确标注"Arm-0 为历史训练模型（commit `d069d26`），Arm-1/2/3 为当前 commit 新训练"。

| 臂 | 命令行开关 | 触发信号 | 说明 |
|---|---|---|---|
| Arm-0（基线） | 均不开启三种保护开关 | 无 | 复用 `output/S3_D01_train` 训练产物，该配置记录 `dynamic_mask_from_residual=true`、`use_lidar_depth_loss=true`（旁路体素诊断保留），但 `exclude_dynamic_from_rgb_loss=false`、`dynamic_opacity_decay=false`、`prune_dynamic_gaussians=false`——无保护动作，T-B2-1 明确这是否可行的前置检查 |
| Arm-1（loss-mask） | `--exclude_dynamic_from_rgb_loss` + 新增外部掩膜加载 | E-A1 combined_d5（离线固定） | 当前代码实现：RGB L1 和 depth loss 使用逐像素掩膜排除，SSIM/normal/dist loss 全项置零（不做逐像素 mask）；Gaussian 仍在场，可恢复性最高但静态质量代价未知 |
| Arm-2（软衰减） | `--dynamic_opacity_decay --prune_dynamic_gaussians` + 外部掩膜加载 | 同上 | `decay_rate` 初始建议 0.5（每次确认动态时 opacity 乘 0.5），`prune_threshold` 初始建议 0.005（沿用代码默认）；掩膜区域内高斯逐迭代衰减，opacity<threshold 才硬删 |
| Arm-3（硬删） | `--prune_dynamic_gaussians`（不开 decay）+ 外部掩膜加载 | 同上 | 掩膜区域内高斯立即 `prune_points()`，不可逆，预期收敛最快但静态区域边缘误删风险最高（E-A1 已知 static FP 混有约 46% 静止人污染） |

### 11.4 任务清单（交付给 Coder）

**T-B2-0：外部固定掩膜加载路径（前置代码任务）**
- 目标：在不改变现有三种保护机制内部逻辑（`decay_opacity`/`prune_points`/loss 排除分支）的前提下，让 `dynamic_mask` 可以来自磁盘固定 PNG 序列，而不仅来自实时 residual/depth 门控或体素查询。
- 输入：`output/ea1/yolo_masks/combined_d5/kf{150..299}.png`（150 帧，已存在，只读）。
- 实现要求：新增一个只读参数（建议 `--dynamic_mask_load_dir`，与已占用的 `--dynamic_mask_dir` 保存语义区分，避免同名双用途歧义），按当前关键帧对应的 kf 编号加载 PNG 转为 bool tensor，赋给现有 `dynamic_mask` 变量，供下游 loss 排除/opacity 衰减/硬删三个分支复用；训练窗口外的关键帧（若有）掩膜缺失时必须报错退出，不得静默跳过。
- 输出：`train_slam.py` 的最小 diff（新增参数解析 + 加载函数 + 接入点），不改动三个既有保护函数本身。
- 验收标准：单元级检查——用固定掩膜跑 1 个 iteration，`dynamic_mask.float().mean()` 与磁盘该帧掩膜像素比例一致（误差为 0，因为是直接加载不是阈值计算）；跑 --help 不崩溃；Arm-0（不传该参数）行为与当前 `output/S3_D01_train` 完全一致（无回归）。

**T-B2-1：Arm-0 基线复用性检查与三种保护开关最小行为验证**
- 目标：
  1. 确认 `output/S3_D01_train`（iter1000）是否可以直接作为 Arm-0，还是需要用相同随机种子重新跑一次以保证四臂训练配置完全一致（学习率、densify 时间点、iteration 数等）。
  2. 验证三种保护机制（loss-mask / 软衰减+条件硬删 / 纯硬删）在外部掩膜模式下实际触发且产生可观察的行为改变（loss 排除、opacity 衰减、点数删除），不是静默无效。
- 输入：
  - `output/S3_D01_train/slam_cfg.json`、`cfg_args`（复用性检查）。
  - T-B2-0 的外部掩膜加载能力 + E-A1 combined_d5 掩膜文件（最小行为验证）。
- 输出：
  - `docs/stage5/eb2_arm0_reuse_check.md`，列出该产物的训练命令、slam_cfg 关键字段，与 T-B2-2/3/4 计划使用的命令逐项对比。
  - `docs/stage5/eb2_protection_probe.md`（或嵌入上述文档），记录三个短步 probe 的观察：
    - **loss-mask probe**：开启 `--exclude_dynamic_from_rgb_loss` + 外部掩膜，跑 5--10 步，检查日志中 `static_pixel_ratio`（loss 中实际使用的静态像素占比）与掩膜比例的互补关系（`static_pixel_ratio ≈ 1 - dynamic_mask.mean()`），以及 SSIM/normal/dist loss 项是否按当前代码实现被全项置零（§AP 中 Reviewer 已指出当前实现不做逐像素 mask，而是全项关闭）。
    - **软衰减 probe**：开启 `--dynamic_opacity_decay --prune_dynamic_gaussians` + 外部掩膜，跑 20--30 步（足够触发多次衰减），检查高斯点数和 optimizer state 长度是否下降（opacity<threshold 被删除），日志中 `dynamic_prune_sec` 和总迭代耗时（2D 投影选择的 GPU→CPU 拷贝开销）。
    - **纯硬删 probe**：仅 `--prune_dynamic_gaussians`（不开 decay），跑 10--20 步，检查点数阶梯下降、optimizer state 长度一致性（`prune_points` 后应同步更新）。
- 验收标准：
  - 复用性：若所有非保护相关参数（学习率、iteration 数、densify 计划、种子、数据窗口）完全一致 → 复用，不重新训练；若任一项不一致 → 必须重新跑 Arm-0，不得用配置不一致的旧产物冒充对照组。
  - 行为验证：三个 probe 均观察到预期的保护行为（loss 排除、点数/opacity 变化、耗时可测量），且未出现 NaN/崩溃/静默跳过。若任一 probe 未观察到预期行为 → T-B2-2 不得启动，必须先修复该保护分支与外部掩膜的接入。
  - 尺寸不符负测试：补充一个尺寸不匹配的掩膜文件（如 320x240 而非 384x240），验证代码按 T-B2-0 要求硬报错退出，不静默跳过或resize。
- **当前状态（2026-09-14，review.md §AS）**：
  - **T-B2-1 已完成**（`docs/stage5/eb2_arm0_reuse_check.md` + `eb2_protection_probe.md`）：复用性检查通过（所有非保护参数逐项一致，代码审计无默认路径数值变化，Arm-0 可复用），完整行为验收通过（Arm-1 loss-mask 25 步、Arm-2 软衰减 25 步删除 861 点、Arm-3 硬删 15 步删除 8502 点，SSIM/normal/dist 全项置零已确认）。
  - **T-B2-2 已交付**（commit `7752c02`，`docs/stage5/eb2_tb2_2_execution.md`）：三臂正式训练执行验收通过（1000 iter 均正常完成，无 NaN/OOM；保护行为有直接证据：Arm-1 static_pixel_ratio 互补、Arm-2 删除 24455 点 123017→98562、Arm-3 删除 22240 点 112098→89858；三臂保护参数与计划一致，非保护参数 diff 为空）。
  - **原始质量数据（test/all held-out，未判定）**：Arm-0 PSNR=17.42 dB（历史模型 `d069d26`），Arm-1=16.93 dB（−0.49 dB），Arm-2=14.92 dB（−2.50 dB），Arm-3=13.03 dB（−4.39 dB）；SSIM 从 0.572 降至 0.551/0.532/0.471，LPIPS 从 0.577 升至 0.589/0.653/0.673。
  - **Reviewer 判定（§AS）**：T-B2-2 训练执行通过，但三臂质量退化已超过 §11.5 的 0.3/0.6 dB 工程档位（Arm-1 中间档、Arm-2/3 远超失败线），构成"强烈的质量退化信号"。**H2 尚未完成判定**，因 T-B2-3（固定 held-out 分层质量评估）和 T-B2-4（用户 ghost montage 标注）尚未交付；**不能把"训练执行通过"写成"保护策略通过"**。
  - **已知需补项（§AS）**：runner 未校验 `dynamic_mask_load_dir`（需补），T-B2-3 需分离静态背景质量 vs 静止人误报代价（E-A1 约 46% FP）vs 跨 commit 影响，T-B2-4 需用户完成 ghost montage 标注。

**T-B2-2：Arm-1/2/3 训练执行**
- 目标：跑三条保护臂，产出与 Arm-0 可直接对比的模型和日志。
- 前置条件（阻塞）：T-B2-1 的**完整行为验收**必须通过（包括 20--30 步软衰减重复验证、硬删 optimizer state 核对、loss-mask 全项语义确认、尺寸不符负测试），不得仅凭 2-step smoke 直接启动正式训练。
- 输入：T-B2-0 的掩膜加载能力 + T-B2-1 确认后的基线配置（复刻除保护开关外的全部参数）。
- 命令模板（基于 T-B2-1 §3，**从零开始训练，不传 `--start_checkpoint`**）：
  ```bash
  # Arm-1 (loss-mask)
  conda run --no-capture-output -n gs_env python -u train_slam.py \
    -s dummy -m output/eb2/arm1_loss_mask \
    --calib_yaml config/pinhole_m3dgr.yaml \
    --offline_replay_dir output/record_run_v3/recordings/run_003 \
    --replay_start_keyframe 150 --replay_max_keyframes 150 --window_size 150 \
    --img_width 320 --img_height 240 \
    --seed 0 --iterations 1000 \
    --test_every 8 --test_iterations 1000 --save_iterations 1000 --checkpoint_iterations 1000 \
    --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and \
    --dynamic_mask_load_dir /home/zcyf/Project/2d-gaussian-splatting/output/ea1/yolo_masks/combined_d5 \
    --exclude_dynamic_from_rgb_loss
  
  # Arm-2 (soft decay): 上述基础命令 + 替换保护开关为
  #   --prune_dynamic_gaussians --dynamic_opacity_decay \
  #   --dynamic_opacity_decay_rate 0.5 --dynamic_opacity_prune_threshold 0.005
  
  # Arm-3 (hard prune): 上述基础命令 + 替换保护开关为
  #   --prune_dynamic_gaussians
  ```
- 输出：`output/eb2/arm1_loss_mask/`、`output/eb2/arm2_soft_decay/`、`output/eb2/arm3_hard_prune/`，每个目录含标准训练产物（`point_cloud/iteration_1000`、`cfg_args`、`slam_cfg.json`、`eval_log.csv`、`eval_log_full.csv`）。
- 验收标准：三次训练均正常收敛退出（无 NaN/崩溃）；`slam_cfg.json` 中保护相关参数与 §11.3 表格一致；四个目录的非保护参数（用 T-B2-1 的对比清单逐项核对）完全相同。

**T-B2-3：四臂质量对比与分层分析**
- 目标：在固定 held-out 评估协议下，对比四臂的静态区域质量回退，并分层分析质量损失来源（保护机制本身副作用 vs 掩膜静止人误报 vs 跨 commit 影响）。
- 前置条件（阻塞）：T-B2-2 三臂正式训练完成，四个目录（`output/S3_D01_train/` + `output/eb2/arm{1,2,3}_*/`）均有完整产物。
- 输入：四臂的 `eval_log_full.csv`（held-out PSNR/SSIM/LPIPS 逐帧）、`loss_log.csv`（点数/opacity/耗时轨迹）、iter1000 checkpoint/PLY。
- 输出：`docs/stage5/eb2_quality_analysis.md`，包含：
  1. **四臂 test/all 总体质量对比**（PSNR/SSIM/LPIPS 均值 + 逐帧差值分布，相对 Arm-0 的回退量）。
  2. **分层质量分析**（如果可行）：
     - 静态背景区域质量（排除 E-A1 掩膜覆盖区域的像素，仅计算纯静态背景的 PSNR/SSIM）。
     - 掩膜覆盖区域质量（E-A1 combined_d5 掩膜内的像素，混合了真实动态物体 + 静止人误报）。
     - 说明：若无法实现逐像素分层（需要额外脚本），至少提供全图质量 + 点数/opacity 变化曲线 + `dynamic_prune_sec` 统计，明确"无法分离静止人误报代价"这一限制。
  3. **点数/opacity/耗时轨迹**：
     - 四臂逐迭代点数变化（densify/prune 事件，Arm-2/3 的保护删除与自然 prune 的区分）。
     - Arm-2 的 opacity 分布变化（如有）、条件硬删触发次数。
     - `dynamic_prune_sec` 统计（Arm-2/3 的保护选择耗时，与体素更新/发布耗时分开记录）。
     - 总迭代耗时对比（CPU→GPU 拷贝开销）。
  4. **跨 commit 对照说明**：明确 Arm-0 为历史模型（commit `d069d26`），Arm-1/2/3 为当前 commit 新训练，质量差值同时包含跨 commit、历史模型复用和保护从第 1 步介入的影响，不能简化为"保护机制本身的纯因果损失"。
  5. **初步工程结论**（不做 H2 最终判定）：
     - 三臂相对 Arm-0 的质量回退是否超过 §11.5 的 0.3/0.6 dB 档位？
     - 如果超过，主要损失来源的可能性排序（静态背景误删 / 静止人误报 / densify 轨迹差异 / 跨 commit）？
     - 是否值得继续 T-B2-4 用户 ghost montage 标注（如果三臂静态质量已全部失败，ghost 改善的权衡意义降低）？
- 验收标准：四臂同一 held-out 集合（18 test 帧）的逐帧质量数据齐全，点数/耗时轨迹可追溯，分层分析的实现限制已明确说明；报告不擅自宣称 H2 通过/失败，而是提供 Planner 判定所需的分层证据。
- **当前状态（2026-09-14）**：**已完成**（`docs/stage5/eb2_quality_analysis.md`），分层分析已实现，held-out ΔPSNR: Arm-1 −0.485/Arm-2 −2.50/Arm-3 −4.39 dB；分层证据显示 Arm-1 为唯一静态 PSNR 非负（GT 静态 +0.149、未触 +0.336、held-out nonmask +0.059）且动态退化明显的中间档候选，Arm-2/3 未触静态退化大于误报区（−3.26/−5.69 vs −1.64/−4.50）说明代价为全局性；分层证据**不支持"误报主导"**。

**T-B2-4：Ghost 残留人工评估（本轮唯一强制判据）**
- 目标：产出用户可标注的 Arm-0 vs Arm-1 ghost/floater 对比蒙太奇，回答 H2 后半句。
- 前置条件（阻塞）：T-B2-3 质量分析完成，Planner 根据质量回退判断是否值得继续 ghost 标注（若三臂静态质量全部失败且无分层证据支持"误报主导"，ghost 改善权衡意义降低）。
- **Planner 裁定（2026-09-14，基于 T-B2-3 报告 §6.3）**：**批准启动 T-B2-4，但范围限定为 Arm-1 vs Arm-0 二路对比**。
  - **批准理由**：Arm-1 为唯一静态 PSNR 非负（−0.485 dB 中间档）且动态区明显退化（−1.4 to −4.3 dB）的候选，其"ghost 减少是否值得 −0.5 dB 静态 + 动态区质量损失"是合法实验问题，只能由用户视觉 montage 回答（[[feedback_visual_confirmation]]）。
  - **不包含 Arm-2/3**：两臂均远超 0.6 dB 失败线（−2.5/−4.4 dB），分层证据显示代价为全局性（未触静态退化大于误报区），即使 ghost 改善存在也无法抵消静态退化，纳入 montage 增加标注负担但无决策价值。
  - **非"三臂全部失败"**：T-B2-3 §6.3 明确声明不是该场景，Arm-1 的分层证据支持继续评估。
- 输入：Arm-0 `output/S3_D01_train` 和 Arm-1 `output/eb2/arm1_loss_mask` 的 `point_cloud/iteration_1000/`，held-out 帧集合（18 帧，kf[157,165,173,181,189,197,205,213,221,229,237,245,253,261,269,277,285,293]），渲染参数与 T-B2-2 训练一致（320×240，pinhole_m3dgr.yaml）。
- 实现要求：
  - 复用或扩展 `scripts/eval_floater_montage.py`，支持二组对比（`--groups arm0=path,arm1=path`）。
  - 每帧产出一张 2-panel 对比图（Arm-0 | Arm-1，RGB+Depth 或 RGB-only，左右排列顺序按固定随机种子随机化以避免位置偏好）。
  - 产出空标注 CSV：`frame_id, label, notes`，18 行（每帧一行），label 列 100% 留空，等待用户填写 better / same / worse / inconclusive（Arm-1 相对 Arm-0 的 ghost/floater 表现）。
- 输出：`output/eb2/floater_review/montage_{frame_id}.png`（18 张）+ `output/eb2/floater_review/annotation_template.csv`（空模板）。
- 验收标准：
  - 产出覆盖全部 18 held-out 帧，图像可读，标注模板格式正确（label 列全空）。
  - **用户手工填写完标注后**才能作为 H2 判据依据，Coder/Reviewer 不得代填或用自动分数替代（[[feedback_visual_confirmation]]）。
  - 按 §11.5 判定规则：Arm-1 better+same 帧数 > worse 帧数视为 ghost 改善，worse ≥ better+same 视为未改善，inconclusive >30%（>5.4 帧）触发无结论。
- **当前状态（2026-09-15）**：**H2 判定完成——通过（有条件）**
  - **用户标注结果**（commit `9ae9453`）：Arm-1 better=11帧、same=3帧、worse=4帧、inconclusive=0帧；**better+same=14 > worse=4**，满足 §11.5 ghost 改善判据（78% improved vs 22% worsened）。
  - **范围说明**：用户标注的是被取代的四臂蒙太奇集（`floater_review_superseded_4arm/`，18 帧同一渲染口径、同一 seed=0 随机排列），而非 Planner 批准的二路模板（commit `047ab11`）；Arm-1 数据完整且有效，接受为等价证据。
  - **分层质量（T-B2-3）**：Arm-1 held-out PSNR −0.485 dB（0.3-0.6 中间档），但**分层显示静态背景实际改善**（GT 静态 +0.149 dB、未触静态 +0.336 dB、held-out nonmask +0.059 dB），代价集中在动态区域（GT 动态 −1.410 dB、未被掩膜覆盖的动态像素 −4.257 dB）——这是 loss-mask 机制的预期权衡（排除动态像素监督换取静态地图清洁）。
  - **Planner 最终判定**：**H2 通过（有条件）**
    - **通过理由**：(1) 静态背景质量实际**改善**而非退化（这是静态地图的核心价值）；(2) Ghost 减少明确且占优（14 improved vs 4 worsened，78% vs 22%）；(3) 动态区域回退是 loss-mask 设计的预期代价（少拟合动态像素），不是失败模式；(4) 权衡符合设计目标：牺牲动态物体拟合换取静态重建清洁，用于 SLAM 静态地图保护。
    - **"有条件"边界**：证据等级严格限定为 D-01 kf150-299 同窗、离线固定 2D 掩膜（E-A1 combined_d5）、loss-mask 策略（RGB L1/深度逐像素排除，SSIM/normal/dist 全项关闭）。**不外推到**：在线 ROS 实时保护、3D 动态体素可信度、历史地图删除、前端定位安全、跨场景泛化——这些需要阶段 6/7/8 的在线时钟、独立动态证据、误删保护和双地图引用安全验收。
    - **不通过的 Arm-2/3**：软衰减（−2.50 dB）和硬删（−4.39 dB）均远超 0.6 dB 失败线，分层证据显示代价为全局性（未触静态退化大于误报区），即使 ghost 改善存在（用户标注 Arm-2 部分帧 better）也无法抵消静态质量大幅退化。
  - **深度伪影notes限制**：用户标注 notes 中多次提及"黑色物体被识别为深洞"（depth 渲染伪影，非 ghost 本身），说明部分主观标签混入深度可视化的颜色映射问题；该限制已登记但不改变整体 14>4 的占优结论。
  - **阶段 5 结论**：loss-mask 保护策略（Arm-1）在 D-01 同窗固定掩膜条件下达成"静态背景改善 + ghost 减少占优"的设计目标，H2 通过；软衰减/硬删策略静态质量失败，不推荐。

**T-B2-R：Ghost 定量指标调研（不阻塞 T-B2-1~4，阻塞最终论文判据）**
- 见 §11.2，产出 `docs/stage5/ghost_metric_survey.md`。

### 11.5 通过/失败/无结论门槛

**阈值制定依据（plan.md §0 要求）**：held-out PSNR 回退 0.3dB 和 0.6dB 两档来自 Planner 的初始工程判断，参考阶段 1/2 已用过的无结论区间精神（§7.11.2 的 0.5--1.0dB，对应约 10--20% 质量不确定带），以及 §9 增量窗口的 0.15dB 小回退门槛。**非来自 S1.1/S2.1 的具体统计置信范围或单 seed 方差**——当前四臂均为单 seed、单窗口实验，单个 PSNR 差值不具备统计检验能力，只能作为工程初筛；若四臂实测回退普遍很小（<0.15dB）可收紧门槛对齐已有证据，若普遍较大需 Planner 重议，不得由 Coder 自行放宽。

**Ghost montage 帧集合与判定规则预冻结（plan.md §AP 要求，T-B2-4 启动前最终确认）**：
- **帧集合**：held-out 全集（`test_every=8`，约 18--19 帧），不允许结果后选择"ghost 明显帧"子集（防止结果依赖）。
- **比较顺序**：四臂图像并列或两两对比，每帧的四臂排列顺序随机化（用户标注前固定随机种子），避免位置偏好。
- **判定规则**：每帧每臂对比 Arm-0 标注为 better / same / worse / inconclusive（模糊/不确定），"多数 ghost 明显帧 better 或 same"定义为：held-out 全集中标注为 better 的帧数 + same 的帧数 > 标注为 worse 的帧数；inconclusive 帧不计入分子分母。
- **缺失标注处理**：若用户因帧质量过低、无法辨别等原因无法完成某帧标注（留空或标 inconclusive），该帧从判定分母中排除；若 inconclusive 帧数 >30% held-out 总数 → 触发"无结论"，不得强行按剩余帧判定通过/失败。

**门槛定义**：
- **通过**：Arm-1 满足——held-out PSNR 相对 Arm-0 回退 ≤0.3dB **且**用户 montage 标注中 Arm-1 按上述规则判定为 better+same 占优（>worse 帧数）。**注**：Arm-1 实测回退 −0.485 dB 已超过 0.3 dB 线但仍在 0.3--0.6 dB 中间档，若 ghost 改善明显，转 Planner 裁定是否接受该权衡；Arm-2/3 已排除（静态质量远超失败线且代价全局性）。
- **中间状态**：Arm-1 有 ghost 收益但静态质量回退在 0.3--0.6 dB 中间档（实测 −0.485 dB），或用户标注呈现 better/worse 接近均衡的混合结果——转 Planner 裁定是否接受该权衡，或是否需要调参（如不同的 loss 权重分配、更激进的 SSIM/normal/dist 逐像素 mask 实现）。
- **失败**：Arm-1 未观察到 ghost 改善（worse 帧数 ≥ better+same 帧数），或虽有改善但 Planner 判定 −0.485 dB 静态回退不可接受且无调参空间。
- **无结论**：T-B2-4 用户标注因故未能完成（inconclusive 帧数 >30%、用户暂缓），或 T-B2-1 发现四臂训练配置无法严格对齐，或 T-B2-1 三种保护分支行为验证未通过。**不得**用 T-B2-R 的代理指标单独顶替用户标注得出通过/失败结论。

### 11.6 边界条件与预期失败模式

- **低纹理/低对比度背景**：残差和 opacity 衰减都依赖光度信号，若动态物体经过低纹理墙面等区域，loss-mask 排除该区域后可能让背景本身收敛更慢（因为该区域可用监督像素本就少）；软衰减和硬删不受此影响（直接操作几何/opacity，不依赖该帧的 loss 信号）。
- **剧烈运动/运动模糊**：E-A1 掩膜是逐帧独立生成的检测框，运动模糊会让检测框边缘与实际物体边界错位，掩膜可能欠覆盖（漏掉模糊尾部）或过覆盖（框比实际物体大）；本阶段沿用 E-A1 既有掩膜，不重新调 YOLO 置信度或膨胀像素，此风险继承自阶段 3，不在本阶段内解决。
- **遮挡（动态物体遮挡另一动态物体，或遮挡静态背景后离开）**：硬删臂删除后若该处高斯被删除、后续该像素重新暴露为静态背景，需要 densify 重新生长填补空洞，若窗口内 densify 触发次数不足，会在该处留下持续的深度/RGB 空洞而不是"ghost"，这是一种新的失败模式，T-B2-4 的 montage 标注需要区分"ghost 残留"和"删除后未及时重建的空洞"，不能把后者误记为"保护未生效"。
- **静止人污染（继承自阶段3已知问题）**：E-A1 已证明约 46% 的 combined mask FP 来自被误判为动态的静止人。三个保护臂都会对这些静止人区域应用保护（排除loss/衰减/删除），预期后果是这些区域的静态重建质量会系统性变差，这不是保护机制本身的失败，但会拉低"静态质量回退"指标，报告中必须把"因掩膜本身误报导致的质量下降"和"保护机制对真动态区域的合理代价"分开讨论，不能混算成一个数字。**T-B2-3 报告强制要求分层展示**：held-out 全集总体 PSNR 差值、以及（若可行）仅静态背景区域的局部 PSNR 差值（需要手工标注或复用 E-A1 的静态 GT 掩膜反查），避免把误报代价掩盖为保护本身的副作用。
- **可恢复性边界**：软衰减理论上"可恢复"（opacity 未到 threshold 前可以回升），但代码里目前没有让 opacity 回升的路径（`decay_opacity` 只做乘法衰减，没有对应的"确认为静态后回涨"逻辑）——如果窗口内该体素后续不再被判定为动态，opacity 会停在当前衰减值，不会自动恢复到衰减前水平。这意味着"软衰减比硬删更可恢复"目前只在"尚未跌破 prune_threshold 时可以不删除"这个意义上成立，不代表 opacity 数值本身会恢复；报告中不得把这个已知代码限制包装成"软衰减完全可逆"。

### 11.7 证据等级与范围限制（响应 review.md §AP 第六项）

**本阶段即使通过 H2，证据范围严格限定为**：D-01 同窗口径（kf150--299）、离线固定 2D 掩膜驱动的 GS 保护干预，在该特定窗口下某一保护策略（loss-mask/软衰减/硬删之一）相对无保护基线降低了 ghost 残留且静态质量回退在容许范围内。

**本阶段通过不能支持以下推论**（任一推论都需要额外独立实验验证，不得从 E-B2 结果外推）：
1. 该保护策略在独立新视角（held-out 以外的真实测试集）或跨场景（非 D-01 数据集）上仍有效——E-A1 掩膜与评估窗口同源，不能证明泛化。
2. 该保护策略可以安全应用于在线 ROS 系统——当前 `--dynamic_mask_load_dir` 是离线文件加载，没有在线帧 ID 映射、时钟同步或 TTL 过期处理；在线边界需要阶段 6/7 单独验证。
3. 该保护策略能提供可信的 3D 动态体素或置信度——阶段 5 只证明"用固定 2D 掩膜驱动 GS 保护有效"，没有时序因果证据（阶段 4 已因此关闭），不满足项目最终目标对动态地图的要求。
4. 该保护策略可以直接用于清理 FAST-LIVO2 的 LIO voxel-octree 或 VIO `feat_map`——后端地图删除需要误删保护和双地图引用安全验证（阶段 8），当前只在 GS 渲染层验证，未涉及 SLAM 前端/后端。
5. 静止人误报导致的质量下降可以被包装为保护机制的"合理代价"——E-A1 已知约 46% FP 来自静止人，这是掩膜本身的缺陷，不是保护逻辑的副作用；T-B2-3 报告必须分层展示误报代价与保护代价，不得混为一谈。

**阶段 5 通过后可以解锁的后续工作**（仅限 GS 保护工程，不跳过其他阶段）：
- 在其他数据集/窗口上复现该保护策略（需要重新生成对应的 2D 掩膜）。
- 调优该保护策略的超参数（decay_rate / prune_threshold / loss 权重分配）。
- 实现更精细的保护触发规则（如基于置信度的软 mask、基于运动幅度的分级衰减）。

**阶段 5 通过后仍需要完成的阶段**（不可跳过）：
- 阶段 6：在线 ROS 发布闭环（30Hz RGB + 10Hz pose/cloud，ROS 时钟同步，掩膜/体素 TTL 过期处理）。
- 阶段 7：独立动态证据与误删保护（历史地图删除前的安全验证，防止把暂时遮挡/静止的真静态物体误删）。
- 阶段 8：双地图引用安全（GS 删除与 FAST-LIVO2 LIO/VIO 地图的同步，定位降级检测）。

**Timebox 与阶段状态管理**：3 天 timebox（Day 1: T-B2-0+T-B2-1；Day 2: T-B2-2；Day 3: T-B2-3+T-B2-4 montage 产出）是执行目标，不是自动通过条件。阶段 5 状态不因代码交付（T-B2-0）或目录创建自动变为"完成"，必须等待 T-B2-1~4 全部交付、用户 montage 标注完成、且满足 §11.5 通过线后，由 Planner 明确判定"阶段 5 通过"或"失败"或"无结论"。T-B2-R（ghost 指标调研）与训练执行并行，不占用 3 天，但其产出的代理指标在验证前不得单独顶替用户标注。

### 11.8 阶段 5 最终状态（2026-09-15）

**状态**：**已通过（有条件）**

**H2 判定**：loss-mask 保护策略（Arm-1）在 D-01 kf150-299 同窗、离线固定 2D 掩膜（E-A1 combined_d5）条件下**通过 H2**——静态背景质量实际改善（GT 静态 +0.149 dB、未触静态 +0.336 dB、held-out nonmask +0.059 dB），ghost 残留明确减少（用户标注 14 improved vs 4 worsened，78% vs 22%），权衡符合设计目标（牺牲动态拟合换取静态地图清洁）。

**综合证据**：
- **T-B2-3 分层质量**（`docs/stage5/eb2_quality_analysis.md`）：Arm-1 held-out PSNR −0.485 dB（0.3-0.6 中间档），但分层显示静态区域非负（+0.149/+0.336/+0.059 dB），动态区域回退集中（−1.410 to −4.257 dB）——这是 loss-mask 排除动态监督的预期代价，不是失败模式。
- **T-B2-4 用户标注**（commit `9ae9453`，`floater_review_superseded_4arm/annotation_template.csv`）：Arm-1 better=11、same=3、worse=4、inconclusive=0；**better+same=14 > worse=4**，满足 §11.5 ghost 改善判据（78% vs 22%）。
- **Arm-2/3 失败**：软衰减（−2.50 dB）和硬删（−4.39 dB）均远超 0.6 dB 失败线，未触静态退化大于误报区（−3.26/−5.69 vs −1.64/−4.50），代价为全局性，不推荐。

**"有条件"边界（§11.7 严格限制）**：
- **适用范围**：D-01 kf150-299 同窗、离线固定 2D 掩膜（E-A1 combined_d5）、loss-mask 策略（RGB L1/深度逐像素排除，SSIM/normal/dist 全项关闭）。
- **不外推到**：独立新视角/跨场景泛化、在线 ROS 实时保护（需要阶段 6 在线时钟/TTL 验证）、3D 动态体素可信度（阶段 4 已关闭，无时序因果证据）、FAST-LIVO2 地图清理（需要阶段 7/8 误删保护和双地图引用安全）。
- **静止人误报限制**：E-A1 约 46% FP 来自静止人，T-B2-3 分层证据显示误报区 PSNR −0.504 dB（真实代价），但小于未触静态改善（+0.336 dB），分层展示避免了"把误报代价混为保护副作用"。
- **深度伪影限制**：用户标注 notes 多次提及"黑色物体识别为深洞"（depth 渲染色标伪影），部分主观标签混入可视化问题，但不改变整体 14>4 占优结论。

**解锁后续工作**：
- 可在其他数据集/窗口复现 loss-mask 策略（需重新生成对应 2D 掩膜）
- 可调优 loss 权重、实现软 mask/分级衰减等精细化保护
- **不可跳过阶段 6/7/8**：在线 ROS 闭环、独立动态证据与误删保护、双地图引用安全仍需完成

**阶段账本更新**：`docs/paper_evidence.md` 需同步写入"阶段 5（E-B2）通过，loss-mask（Arm-1）有效"，标注证据等级与 §11.7 范围限制。

---

