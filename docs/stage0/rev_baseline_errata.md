# REV Baseline 勘误（S0.3）

本文档为以下两份历史实验产物的勘误记录，防止后续 agent 从错误元数据中恢复内参或将其作为阶段 1 baseline。

## 1. 受影响产物

- `output/REV_BL01_baseline/`
- `output/REV_BL01_rerun_seed0_1000it/`

## 2. slam_cfg.json 内参错误

两份产物的 `slam_cfg.json` 均记录了错误内参：

| 字段 | slam_cfg.json 记录值 | 正确值（M3DGR，320×240 运行时） |
|---|---|---|
| fx | 458.654 | ≈303.899（607.798 × 0.5） |
| fy | 457.296 | ≈303.918（607.835 × 0.5） |
| cx | 367.215 | ≈164.399（328.798 × 0.5） |
| cy | 248.375 | ≈122.767（245.533 × 0.5） |
| img_width | 752 | 320 |
| img_height | 480 | 240 |

`slam_cfg.json` 中的 fx≈458.654 对应 EuRoC 等数据集内参，与 M3DGR Dynamic01 无关。

**重要说明**：`slam_cfg.json` 是运行结束后写入的参数快照，当时实现存在 bug，未能将 `calib_yaml` 读取的实际运行时内参写入该文件。实际训练过程使用了 `config/pinhole_m3dgr.yaml`（fx≈607.8）并经 `ros_bridge.py` 按实际图像尺寸（320×240）缩放为 fx≈303.9；slam_cfg.json 中的错误值不影响已完成的训练计算，但使该文件不可信。该 bug 的修复已列为 `S1-preflight` 的强制前置步骤，在修复并验证前，不得从任何 `slam_cfg.json` 中读取内参用于新实验。

## 3. 质量指标说明（REV_BL01_baseline）

两项指标必须分开陈述，不得混淆：

### 3.1 Iteration-20 收敛门控结果

`slam_cfg.json` 中设置了早停收敛门控（`convergence_max_iterations=20`，`convergence_psnr_target=23.0`，`convergence_loss_target=0.05`，`convergence_stop_on_pass=false`）。iteration 1000 时 test PSNR≈17.81，远低于 23.0 目标，因此该门控在第 20 次迭代时即标记为 `fail`。这是门控本身在极早期的判断结果，不代表训练提前终止（`convergence_stop_on_pass=false`），也不是最终质量评价。

### 3.2 完整 8000 步最终质量

`eval_log.csv` 实测结果（seed=0，8000 iterations）：

| split | partition | PSNR（iter 8000） |
|---|---|---|
| test | all | 约 17.8（iter 1000 代理；8000 步 all-partition 行缺失） |
| test | low | 25.93 |
| test | high | 11.73 |
| train | all | 18.40 |

`test/all` PSNR 约 17.8–18.4，序列全段停滞，不是优化发散。high-partition（推测为动态物体遮挡区域）PSNR≈11.7，符合无动态屏蔽的预期。

## 4. 历史参考定性

- 两份产物**继续标记为历史参考**，不作为阶段 1 baseline。
- 理由：内参元数据不可信（slam_cfg.json bug）；REV_BL01_rerun 仅 1000 步，不具代表性。
- 阶段 1 首次 baseline 必须在 S1-preflight（有效配置落盘修复 + 验证）通过后重新运行。

## 5. REV_BL01_rerun_seed0_1000it 补充说明

该产物使用相同的错误内参（slam_cfg.json 同 BL01），迭代数仅 1000（`"iterations": 1000`），seed=0。1000 步结果不具备与 8000 步 BL01 直接对比的基础，仅作为同期调试快照保留。

## 6. S1-preflight 修复状态（2026-08-16）

`train_slam.py` 已修复 `slam_cfg.json` 落盘 bug（reviewer B-3）：在加载 `--calib_yaml` 后构造有效标定记录并写入配置，实际生效的 yaml 覆盖内参、输入图像尺寸、缩放比例和最终 renderer 内参全部落盘。修复验证见：

- CPU 回归测试：`scripts/test_slam_cfg_persistence.py`（纯 CPU，无 torch/rospy/CUDA 依赖）。
- 最小产物目录：`output/S1_preflight_cfgcheck/slam_cfg.json`（含 `provenance.json`）。

**本勘误对象不变**：本节所述两份 REV 产物继续标记为历史参考，不作为阶段 1 baseline；其历史 `slam_cfg.json` 字段（458.654 系）不因本次修复而改写。阶段 1 baseline 必须在 S1-preflight 通过后以新代码重新运行。

## 7. S1-preflight-R1 行为级集成检查产物（2026-08-17）

`output/S1_preflight_r1/` 是 S1-preflight-R1 的行为级集成检查产物，不是 baseline 训练产物。该产物通过实际 `train_slam.py` offline replay 配置路径和真实 `ReplayCameraProvider` 首帧相机构造，验证 yaml 原值、相机构造实际接收值与 `slam_cfg.json` 落盘值三方一致（fx≈303.899，无旧 458.654 系值）；负向对照（`replay_start_keyframe=999999`）以退出码 1 确认失败路径可用。`output/S1_preflight_cfgcheck/` 为上一轮纯函数 CPU 测试产物，两者均保留为历史参考，不得覆盖。
