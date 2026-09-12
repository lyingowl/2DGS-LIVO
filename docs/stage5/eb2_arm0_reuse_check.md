# T-B2-1 Arm-0 基线复用性检查（阶段 5 E-B2）

**日期**：2026-09-10
**来源**：plan.md §11.4 T-B2-1
**结论**：**可复用 `output/S3_D01_train`（iter1000）作为 Arm-0，不需要重新训练**。
所有非保护相关参数（学习率、iteration 数、densify 计划、种子、数据窗口、评估切分）逐项一致；
代码版本差异经审计全部为"默认关闭的新开关 / 仅评估路径"，不改变默认训练数值。

## 1. 原始训练记录来源（含一条 provenance 更正）

| 来源 | 内容 | 可靠性 |
|------|------|--------|
| `scripts/t3_run_s3.py`（commit `1cc2456`，此后未修改） | **原始训练命令**（权威） | 高（git 可溯源） |
| `output/stage3_eval/s3_run_summary.json` | window=kf150-299、seed=0、iterations=1000、模型目录 | 高 |
| `output/S3_D01_train/{chkpnt1000.pth, point_cloud/iteration_1000/, eval_log.csv, eval_log_full.csv}` | 训练产物 | 高（模型权重未被后续运行修改） |
| `output/S3_D01_train/slam_cfg.json` | **已被 C-15.2-a 的 `--eval_only` 回填运行覆盖**（内含 `eval_only: True`、`start_checkpoint: .../chkpnt1000.pth`） | **不可作为原始训练配置记录**（见 §2） |

**更正说明**：C-15.2-a（`docs/stage3/s15_2_ablation_a_log.md`）在 on 组复用该 checkpoint 上
用 `--eval_only` 补算 SSIM/LPIPS（不做 optimizer step、不改变权重），该次运行重写了
`slam_cfg.json`/`cfg_args`。Arm-0 的**权重与评估产物完好**，但配置记录须以 §3 的重建表为准。

## 2. 原始 S3_D01_train 训练命令（权威重建，源自 `scripts/t3_run_s3.py`）

```bash
# 从仓库根目录，gs_env；环境变量 ROS_HOSTNAME=127.0.0.1 ROS_MASTER_URI=http://127.0.0.1:11311
conda run --no-capture-output -n gs_env python -u train_slam.py \
  -s dummy -m output/S3_D01_train \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --offline_replay_dir output/record_run_v3/recordings/run_003 \
  --replay_start_keyframe 150 --replay_max_keyframes 150 --window_size 150 \
  --img_width 320 --img_height 240 \
  --seed 0 --iterations 1000 \
  --test_every 8 --test_iterations 1000 --save_iterations 1000 --checkpoint_iterations 1000 \
  --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and
```

**关键性质**：S3 未启用任何保护开关（`--exclude_dynamic_from_rgb_loss` /
`--prune_dynamic_gaussians` / `--dynamic_opacity_decay` 均未传）；三个观测型门控开关
（residual/depth/fuse）在无保护开关时是 **observation-only**（不进入 loss/prune，见
`t3_run_s3.py` 协议注释与 `train_slam.py` 中 `static_pixel_mask` 仅在
`exclude_dynamic_from_rgb_loss` 开启时才受 `dynamic_mask` 影响）。

## 3. 非保护参数逐项对照（Arm-0 原始值 vs T-B2-2 四臂计划值）

T-B2-2 计划命令 = §2 命令（**逐字保留**，含三个 observation-only 门控开关）+ `-m output/eb2/<arm_dir>`
+ `--dynamic_mask_load_dir /home/zcyf/Project/2d-gaussian-splatting/output/ea1/yolo_masks/combined_d5`
（T-B2-0 接入）+ 保护开关（唯一变量）：

| 臂 | 保护开关（唯一差异） | 计划产物目录 |
|----|------|------|
| Arm-0 | 无（复用 `output/S3_D01_train`） | `output/S3_D01_train/`（已有） |
| Arm-1 | `--exclude_dynamic_from_rgb_loss` | `output/eb2/arm1_loss_mask/` |
| Arm-2 | `--prune_dynamic_gaussians --dynamic_opacity_decay --dynamic_opacity_decay_rate 0.5 --dynamic_opacity_prune_threshold 0.005` | `output/eb2/arm2_soft_decay/` |
| Arm-3 | `--prune_dynamic_gaussians` | `output/eb2/arm3_hard_prune/` |

| 参数 | Arm-0（原始命令） | 四臂计划值 | 一致 |
|------|------|------|------|
| 数据源 | `-s dummy` + run_003 replay | 同 | ✓ |
| 标定 | `config/pinhole_m3dgr.yaml` | 同 | ✓ |
| 数据窗口 | kf150--299（start 150 / max 150 / window_size 150） | 同 | ✓ |
| 分辨率 | 320x240 | 同 | ✓ |
| 随机种子 | 0 | 同 | ✓ |
| iteration 数 | 1000 | 同 | ✓ |
| 评估切分 | `--test_every 8`（150→18 held-out） | 同 | ✓ |
| 评估/保存/检查点 | `--test_iterations 1000 --save_iterations 1000 --checkpoint_iterations 1000` | 同 | ✓ |
| densify 计划 | from 500 / interval 100 / until 15000 / grad 2e-4（slam_cfg 重建值，见 §4） | 同（不传即默认，与 Arm-0 相同） | ✓ |
| opacity reset | 3000 | 同（默认） | ✓ |
| 学习率 | position 1.6e-4→1.6e-6/30000、feature 2.5e-3、opacity 5e-2、scaling 5e-3、rotation 1e-3（默认） | 同（不传即默认） | ✓ |
| loss 权重 | λ_dssim 0.2、λ_normal 0.05、λ_dist 0.0（默认） | 同 | ✓ |
| LiDAR depth loss | `use_lidar_depth_loss` 默认 True | 同 | ✓ |
| 观测型门控 | residual+depth+and（observation-only） | 同（保留；有效掩膜由 `--dynamic_mask_load_dir` 覆写） | ✓ |
| 保护开关 | 全部关闭 | 逐臂设置（唯一变量） | ✓（设计） |

## 4. 代码版本审计（d069d26 → HEAD，证明默认训练路径无数值变化）

S3_D01_train 训练于 commit `d069d26`（2026-09-01）；当前 HEAD 训练相关文件差异：

| 文件 | 差异 | 对默认训练路径的影响 |
|------|------|------|
| `train_slam.py` | +239/−7 | 全部为：① 默认关闭的新开关（`--depth_source` 默认 single_frame、`--dynamic_mask_load_dir` 默认空、`--eval_only` 默认 False）② 仅评估路径（eval_log_full、SSIM/LPIPS 计算，`torch.no_grad`，不消耗 RNG）③ `torch.load(weights_only=False)`（仅 --start_checkpoint 恢复路径，本实验不传） |
| `replay_bridge.py` | +11/−1 | 仅 `skip_bootstrap`（`eval_only` 门控，默认 False → 行为不变） |
| `scene/`、`gaussian_renderer/`、`utils/`、`arguments/` | **0 行变化** | 无 |

## 5. 三臂冒烟测试（T-B2-2 就绪度，2 iterations，2026-09-10）

| 臂 | 结果 | 证据 |
|----|------|------|
| Arm-1 | `static_pixel_ratio`=0.8174 = 1−mask_ratio(0.1826) → loss 排除生效 | `output/eb2/smoke_arm1/loss_log.csv` |
| Arm-2 | prune 路径执行（`dynamic_prune_sec`≈0.018s）；点数不变（衰减 1 次未跌破 0.005 阈值，符合设计） | `output/eb2/smoke_arm2/loss_log.csv` |
| Arm-3 | 点数 123081→**120561**（硬删 2520 个投影落入掩膜的高斯）→ 2D 投影选择+硬删链路生效 | `output/eb2/smoke_arm3/loss_log.csv` |

三臂均正常退出，无 NaN/崩溃；`--dynamic_mask_load_dir` 覆写、loss 排除、衰减、硬删四条路径均已
在真实训练循环中触发。冒烟运行使用 `--iterations 2`，仅作链路验证，不作为实验产物。

## 6. 验收判定（plan §11.4 T-B2-1）

> 若所有非保护相关参数（学习率、iteration 数、densify 计划、种子、数据窗口）完全一致 → 复用，不重新训练。

**判定：一致 → 复用 `output/S3_D01_train` 作为 Arm-0，不重新训练。** 唯一记录性缺陷是
`slam_cfg.json` 被 eval_only 回填覆盖（§1），已在本文档以原始命令+重建表补齐；T-B2-2 的
"四目录非保护参数逐项核对"须以本文档 §3 清单为基准，**不得**用 Arm-0 的当前 `slam_cfg.json` 直接对比。

## 7. 残余风险

- Arm-0 的 `eval_log.csv`/`eval_log_full.csv` 为 iter1000 评估（18 held-out + 5 train 抽样），
  与四臂产物口径一致；但 Arm-0 的 `slam_cfg.json` 不可作为配置证据（§1）。
- 代码版本虽经审计无默认路径数值变化，仍属"跨 commit 对照"；若 Planner 要求绝对严格的同 commit
  对照，需重跑 Arm-0（约 1-2 分钟/1000 iter），本文档不擅自重跑（避免破坏既有产物与计划约束）。
- 三臂冒烟在 `--iterations 2` 下触发保护路径；正式 1000 iter 运行的收敛与质量以 T-B2-2/3 为准。

## 8. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §11.4 T-B2-1（阶段 5 E-B2 Arm-0 复用性检查）
代码修改：无（检查任务）
实验命令与输入：§2/§5；输入 output/S3_D01_train（原始训练记录 t3_run_s3.py 1cc2456 +
  s3_run_summary.json）；三臂冒烟 output/eb2/smoke_arm{1,2,3}/
产物路径：docs/stage5/eb2_arm0_reuse_check.md（本文件）；output/eb2/smoke_arm{1,2,3}/
实际结果（含失败样本）：全部非保护参数逐项一致；代码版本审计无默认路径变化；
  三臂冒烟正常（Arm-1 static_ratio 0.8174；Arm-3 点数 −2520；Arm-2 路径执行、点数不变符合预期）
验收门槛：通过（复用 Arm-0，不重新训练）
边界条件与剩余风险：§7（slam_cfg 覆盖更正；跨 commit 对照风险已审计并声明）
阶段性结论：Arm-0 复用性成立；四臂对照的唯一变量=保护机制类型；T-B2-2 可直接按 §3 命令执行
建议下一步：T-B2-2（跑 Arm-1/2/3，各 1000 iterations；命令模板见 §3）
论文证据更新：无（前置检查任务）
```

## 9. 可溯源

| 项 | 值 |
|----|----|
| 原始训练命令来源 | `scripts/t3_run_s3.py`（`1cc2456` 创建，未再修改） |
| 训练记录 | `output/stage3_eval/s3_run_summary.json` |
| 覆盖事件 | C-15.2-a eval_only（`docs/stage3/s15_2_ablation_a_log.md`） |
| 代码审计 | `git diff d069d26 HEAD -- train_slam.py replay_bridge.py scene/ gaussian_renderer/ utils/ arguments/` |
| 冒烟证据 | `output/eb2/smoke_arm{1,2,3}/loss_log.csv` |
