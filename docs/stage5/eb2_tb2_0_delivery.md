# T-B2-0 交付记录（阶段 5 E-B2 前置：外部固定掩膜加载路径）

**日期**：2026-09-10
**来源**：plan.md §11.4 T-B2-0（阶段 5 已预注册，2026-09-09 冻结）
**状态**：执行完成，**验收标准逐条通过**。

## 1. 代码修改（train_slam.py 最小 diff，81 行新增）

按 §11.4 要求"不改动三个既有保护函数本身（decay_opacity / prune_points / loss 排除分支内部逻辑）"：

| 项 | 位置 | 内容 |
|----|------|------|
| 新参数 | `--dynamic_mask_load_dir`（default ''） | 只读加载语义，与 `--dynamic_mask_dir`（仅保存）区分；相对路径按仓库惯例解析到 model_path 下（与其他 dir 参数一致） |
| 加载函数 | `_load_external_dynamic_mask(load_dir, view_uid, H, W, device)` | 读 `kf{view_uid:06d}.png`，阈值固定 127.5 逐像素原样拷贝（不重算）；缺失文件抛 FileNotFoundError、尺寸不符抛 ValueError，**硬报错退出，不静默跳过** |
| 接入点 1 | 训练循环 residual/depth 门控块之后 | `if dynamic_mask_load_dir:` → 覆写 `dynamic_mask` + `dynamic_mask_ratio` + 阈值置 0（日志字段） |
| 接入点 2 | prune 块选择逻辑 | 外部掩膜时 `dynamic_gaussians = _gaussians_in_dynamic_mask(...)`（xyz 投影到当前相机 2D mask 中心点判定，z>0.3、画幅内），**替换**体素查询；`decay_opacity`/`prune_points` 调用与内部逻辑不变；未传参数时仍走原体素路径 |
| 投影辅助 | `_gaussians_in_dynamic_mask(xyz, mask, cam, H, W)` | 复用 `_camera_w2c`/`_camera_intrinsics` 约定 |

## 2. 验收逐条核对（§11.4 原文）

| 验收项 | 方法 | 结果 |
|--------|------|------|
| 单元级：1 iteration，`dynamic_mask.float().mean()` 与磁盘掩膜像素比例一致（误差 0） | `--iterations 1 --loss_log_interval 1 --dynamic_mask_load_dir .../combined_d5`（kf150-154 窗），读 loss_log 的 `dynamic_mask_ratio` 与 `kf{view_uid}.png` 对比 | **PASS**：view_uid=153，log=0.10190104693 vs disk=0.10190104167，abs diff=5.3e-9（float32 mean 表示舍入），**像素计数完全相等**（直接加载非阈值重算）；日志阈值字段=0.0（覆写生效） |
| `--help` 不崩溃 | `python -B train_slam.py --help` | **PASS**（rc=0，帮助文本含新参数说明） |
| Arm-0 不传参数行为无回归 | 双跑 5 iterations（seed 0，kf150-299，`--dynamic_mask_from_residual`），对比 loss_log | **PASS**：两次 view_uid 序列逐行一致，loss 差异 0，train_psnr 差异 ≤9.5e-7（GPU float32 进程间舍入）；live 门控路径正常（threshold 0.29-0.49 未被置 0，ratio 0.38-0.51） |
| 掩膜缺失必须报错退出（§11.4 实现要求，非验收项但实现承诺） | 临时目录仅含 kf000151.png，窗口含 kf150 → 运行 | **PASS**：抛 `FileNotFoundError: missing mask for keyframe 150`，进程非零退出，无静默跳过 |

## 3. 产物与命令

```bash
# T1 单元验收（模型产物留于 output/eb2/tb2_0_unit1）
conda run -n gs_env python -B train_slam.py -s dummy -m output/eb2/tb2_0_unit1 \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --offline_replay_dir output/record_run_v3/recordings/run_003 \
  --replay_start_keyframe 150 --replay_max_keyframes 5 \
  --img_width 320 --img_height 240 --seed 0 --iterations 1 --loss_log_interval 1 \
  --test_every 8 --replay_ingest_every_n_iters 0 --test_iterations 1 --save_iterations 1 \
  --dynamic_mask_load_dir /home/zcyf/Project/2d-gaussian-splatting/output/ea1/yolo_masks/combined_d5
# T3 无回归双跑 probeA/probeB；负测试 /tmp/opencode/mask_missing
```

- 代码：`train_slam.py`（本交付 commit）
- 证据目录：`output/eb2/tb2_0_unit1/`（含 loss_log.csv、slam_cfg.json）
- 探测运行：`output/eb2/tb2_0_probe{A,B}/`、`output/eb2/tb2_0_neg/`（诊断用，非训练产物）

## 4. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §11.4 T-B2-0（阶段 5 E-B2 前置代码任务）
代码修改：train_slam.py +81/-2：新增 --dynamic_mask_load_dir 参数、
  _load_external_dynamic_mask（缺失/尺寸不符硬报错）、_gaussians_in_dynamic_mask（2D 投影选择）、
  训练循环掩膜覆写接入点、prune 块外部掩膜选择接入点；三个既有保护函数内部逻辑未改动
实验命令与输入：§3；输入 output/ea1/yolo_masks/combined_d5（150 帧只读）+ run_003 replay；
  gs_env；RTX 3060 Laptop 6GB；无新增依赖
产物路径：train_slam.py diff；output/eb2/tb2_0_unit1/；本文件 docs/stage5/eb2_tb2_0_delivery.md
实际结果（含失败样本）：验收 4 项全 PASS（§2 表）；负测试 FileNotFoundError 非零退出符合预期
验收门槛：通过
边界条件与剩余风险：
  - 加载为逐帧 1:1 拷贝，掩膜序列必须覆盖训练窗口内全部被采样的关键帧，否则训练报错停止
    （设计意图，防止保护臂静默失效）；
  - 2D→高斯选择采用"投影中心点落在 mask 内"规则（z>0.3、画幅内），边缘高斯可能欠选/过选，
    属最小接入约定，T-B2-2 各臂实际效果将由 T-B2-3/4 评估；
  - 相对路径解析到 model_path 下（与其他 dir 参数一致），测试与文档均用绝对路径；
  - 未修改 decay_opacity/prune_points/loss 排除分支内部逻辑；voxel 发布/更新路径保持不变
    （外部掩膜模式下仅保护触发源切换为 2D 掩膜）。
阶段性结论：外部固定掩膜加载路径已就绪，Arm-1/2/3 的触发信号（loss 排除/衰减/硬删）均可
  由 E-A1 combined_d5 序列驱动；Arm-0 无回归；可直接进入 T-B2-1（基线复用检查）。
建议下一步：T-B2-1（核对 output/S3_D01_train 训练命令与四臂计划命令的非保护参数是否逐项一致）
论文证据更新：无（前置代码任务，不产出论文数据）
```

## 5. 可溯源

| 项 | 值 |
|----|----|
| 协议来源 | plan.md §11.4（E-B2 预注册 2026-09-09） |
| 代码 commit | 本交付 |
| 证据 | `output/eb2/tb2_0_unit1/loss_log.csv`（dynamic_mask_ratio/view_uid/threshold 字段） |
| 探测对比 | `output/eb2/tb2_0_probeA|B/loss_log.csv`（确定性） |
