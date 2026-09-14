# T-B2-2 三臂正式训练执行记录（阶段 5 E-B2）

**日期**：2026-09-14
**来源**：plan.md §11.4 T-B2-2（Arm-1/2/3 训练执行）
**状态**：**T-B2-2 执行验收通过**——三次训练均正常结束（rc=0、无 NaN/崩溃/跳过）、保护参数与 §11.3
表格一致、三目录非保护参数逐项相同、产物齐全。**H2 质量/ghost 判定不在本任务范围**，原始 held-out
数值见 §6，交 T-B2-3/Planner 判定。

## 1. 执行环境与 provenance

| 项 | 值 |
|----|----|
| git commit | `bb7901183e2ccefe9689c1e203584cac5daaf9b3`（T-B2-1 补证，T-B2-2 解锁后的 HEAD） |
| 工作树 | dirty：`plan.md`/`review.md`（Planner/Reviewer 修改，未提交）+ 多个文件仅 mode 变化（`100644→100755`，0 行内容差异）。`train_slam.py`/`scene/`/`gaussian_renderer/`/`utils/` 相对 HEAD **内容零差异**（`git diff --stat` 为 0 行），故训练数值路径等于 commit `bb79011` 内容 |
| GPU / 环境 | RTX 3060 Laptop 6 GB / `gs_env`（CUDA） |
| 掩膜输入 | `output/ea1/yolo_masks/combined_d5/kf{000150..000299}.png`（150 帧，只读） |
| replay 输入 | `output/record_run_v3/recordings/run_003`，kf150--299，seed=0 |
| 基线 | Arm-0 = `output/S3_D01_train`（历史 iter1000 模型，训练于 `d069d26`；复用性见 `eb2_arm0_reuse_check.md`） |
| 训练代码 | 未修改任何训练/保护代码；新增 runner `scripts/eb2_run_tb2_2.py`（只组装命令并做执行核对） |

## 2. 最小可行性测试（3-iteration smoke，先于正式训练）

`conda run --no-capture-output -n gs_env python -B scripts/eb2_run_tb2_2.py --mode smoke`

- 三臂各 3 iterations（命令与正式训练逐字相同，仅迭代数 3 + `--loss_log_interval 1`），输出
  `output/eb2/tb2_2_smoke_arm{1,2,3}_*/`，机器可读汇总 `output/eb2/tb2_2_smoke_summary.json`。
- 结果：三臂 rc=0；Arm-1 `static_pixel_ratio` 与掩膜互补；Arm-2 路径执行、3 步内点数不变（符合设计）；
  Arm-3 第 1 步即删 2520 点（123081→120561）；三臂非保护参数 diff 为空；无 NaN。
- 结论：正式训练命令模板在当前 commit 下端到端可执行。

## 3. 正式训练命令（逐字回执）

公共基础命令（plan §11.4 / `eb2_arm0_reuse_check.md` §3，**从零开始，不传 `--start_checkpoint`**）：

```bash
conda run --no-capture-output -n gs_env python -u train_slam.py \
  -s dummy -m output/eb2/<arm_dir> \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --offline_replay_dir output/record_run_v3/recordings/run_003 \
  --replay_start_keyframe 150 --replay_max_keyframes 150 --window_size 150 \
  --img_width 320 --img_height 240 \
  --seed 0 --iterations 1000 \
  --test_every 8 --test_iterations 1000 --save_iterations 1000 --checkpoint_iterations 1000 \
  --dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and \
  --dynamic_mask_load_dir /home/zcyf/Project/2d-gaussian-splatting/output/ea1/yolo_masks/combined_d5 \
  <臂保护开关>
```

| 臂 | `<臂保护开关>` | 输出目录 |
|----|----------------|----------|
| Arm-1 | `--exclude_dynamic_from_rgb_loss` | `output/eb2/arm1_loss_mask/` |
| Arm-2 | `--prune_dynamic_gaussians --dynamic_opacity_decay --dynamic_opacity_decay_rate 0.5 --dynamic_opacity_prune_threshold 0.005` | `output/eb2/arm2_soft_decay/` |
| Arm-3 | `--prune_dynamic_gaussians` | `output/eb2/arm3_hard_prune/` |

运行入口：`conda run --no-capture-output -n gs_env python -B scripts/eb2_run_tb2_2.py --mode run`
（顺序执行，env `ROS_HOSTNAME=127.0.0.1` / `ROS_MASTER_URI=http://127.0.0.1:11311`；每臂 stdout 存
`<model>/train_stdout.log`；汇总 `output/eb2/tb2_2_run_summary.json`）。

## 4. 执行结果与验收核对（plan §11.4 T-B2-2 三项验收标准）

### 4.1 正常结束（无 NaN/崩溃）

| 臂 | 返回码 | 墙钟耗时 | 结束日志 | loss 行数 | NaN/Inf 行 | skipped 行 | stdout 中 skip/异常 |
|----|--------|----------|----------|-----------|------------|------------|---------------------|
| Arm-1 | 0 | 59.2 s | `Training complete.` | 100 | 0 | 0 | 0 |
| Arm-2 | 0 | 62.0 s | `Training complete.` | 100 | 0 | 0 | 0 |
| Arm-3 | 0 | 59.9 s | `Training complete.` | 100 | 0 | 0 | 0 |

三臂均在 iter1000 正常保存 `chkpnt1000.pth` 与 `point_cloud/iteration_1000/point_cloud.ply`。
注：`convergence_report.json` 记录的是 **20-iteration 短窗收敛契约**，四臂（含 Arm-0）均为
`status=fail`（Arm-0 loss=0.29685/PSNR=10.979；Arm-1 loss=0.23260/PSNR=11.140；Arm-2/3 与 Arm-0
同量级），该契约默认不中止训练（未传 `--convergence_stop_on_pass`），不构成 T-B2-2 失败项。

### 4.2 保护参数与 §11.3 表格一致

| 臂 | exclude_dynamic_from_rgb_loss | prune_dynamic_gaussians | dynamic_opacity_decay | decay_rate | prune_threshold | 与 §11.3 一致 |
|----|------|------|------|------|------|------|
| Arm-1 | **True** | False | False | 0.5 | 0.005 | ✓ |
| Arm-2 | False | **True** | **True** | **0.5** | **0.005** | ✓ |
| Arm-3 | False | **True** | False | 0.5 | 0.005 | ✓ |

三臂 `slam_cfg.json` 均记录 `start_checkpoint: None`（从零训练，符合 §11.3 时机说明）。

### 4.3 四目录非保护参数完全相同

- 三臂 `slam_cfg.json` 逐 key 对比：`non_protection_diffs = {}`（`arm1_vs_arm2`、`arm1_vs_arm3` 均为空）。
- 与 T-B2-1 重建表（`eb2_arm0_reuse_check.md` §3）逐项一致：数据源/window kf150--299/320×240/
  seed=0/iterations=1000/test_every=8、densify from 500/interval 100/until 15000/grad 2e-4、
  opacity reset 3000、LR 全套默认、λ_dssim 0.2/λ_normal 0.05/λ_dist 0.0、`use_lidar_depth_loss=True`、
  `depth_source=single_frame`、观测型门控 residual+depth+and 保留、`replay_ingest_every_n_iters=0`、
  `loss_log_interval=10`（均为默认，Arm-0 原始命令未传）。
- 唯一差异为 `model_path` 与保护开关本身；`save_iterations=[1000,1000]` 为代码在 `--save_iterations 1000`
  基础上追加 `iterations` 所致，与 Arm-0 原始命令同构。

### 4.4 产物清单（三臂均齐）

`cfg_args`、`slam_cfg.json`、`loss_log.csv`（100 行/臂，interval 10）、`eval_log.csv`（6 行）、
`eval_log_full.csv`（6 行，含 SSIM/LPIPS）、`convergence_report.json`、`chkpnt1000.pth`、
`point_cloud/iteration_1000/point_cloud.ply`、`train_stdout.log`、`loss_curve.png`、tfevents。

## 5. 训练行为数据（保护机制在正式 1000 步中的实际触发）

### 5.1 点数轨迹（`loss_log.csv`）

| 臂 | iter10 | iter500 | iter600 | iter1000 | min | 下降事件（100 个日志点） |
|----|--------|---------|---------|----------|-----|--------------------------|
| Arm-1 | 123081 | 123081 | 100629 | 132353 | 100629 | 1（iter600 densify prune −22452，非保护删除） |
| Arm-2 | 123017 | 77804 | 75376 | 98562 | 75276 | 90（持续衰减+条件硬删） |
| Arm-3 | 112098 | 70411 | 72338 | 89858 | 70264 | 90（阶梯硬删，前 5 事件：iter20 −6046、30 −6962、40 −3426、50 −10566、60 −1535） |

### 5.2 loss 语义与掩膜互补

| 臂 | `max|loss−l1_loss|` | `static_pixel_ratio` | `|static+mask−1|` | `dynamic_mask_ratio` |
|----|---------------------|----------------------|-------------------|----------------------|
| Arm-1 | **0.0000**（SSIM/normal/dist 全项关闭） | 0.6341--1.0000 | ≤5.96e-08 | 0.0000--0.3659（来自外部固定掩膜） |
| Arm-2 | 0.0897（SSIM 项正常参与，未开 loss 排除） | 1.0000 | — | 0.0000--0.3659 |
| Arm-3 | 0.0975（同上） | 1.0000 | — | 0.0000--0.3659 |

Arm-1 的 `static_pixel_ratio` 与外部掩膜比例严格互补，证明正式训练全程使用固定 PNG 掩膜驱动 loss 排除；
Arm-2/3 未启用 loss 排除（`static_pixel_ratio=1`），保护只走 prune/decay 分支，符合 §11.3。

### 5.3 optimizer state 一致性（正式 checkpoint 复核）

加载三臂 `chkpnt1000.pth`，核对 6 个参数组（xyz/f_dc/f_rest/opacity/scaling/rotation）的
`exp_avg.shape[0] == exp_avg_sq.shape[0] == n_points == PLY 点数`：

| 臂 | n_points | PLY 点数 | 6 组 state 长度同步 |
|----|----------|----------|---------------------|
| Arm-1 | 132353 | 132353 | ✓ |
| Arm-2 | 98562 | 98562 | ✓ |
| Arm-3 | 89858 | 89858 | ✓ |

### 5.4 opacity 分布（最终 PLY，sigmoid 后）

| 臂 | n | mean | median | p05 | min |
|----|---|------|--------|-----|-----|
| Arm-0 | 168565 | 0.3928 | 0.2353 | 0.0794 | 0.05001 |
| Arm-1 | 132353 | 0.3424 | 0.1703 | 0.0858 | 0.05001 |
| Arm-2 | 98562 | 0.3185 | **0.1000** | 0.0959 | **0.02584** |
| Arm-3 | 89858 | 0.3176 | **0.1000** | 0.1000 | 0.05001 |

Arm-2 存在低于 0.05 但未跌破 0.005 阈值的衰减残余（min 0.0258），与"软衰减不自动回涨"的已知代码限制
（plan §11.6）一致；三臂最终 PLY 中均无 opacity<0.005 的点（条件硬删已清空）。

### 5.5 耗时（采样口径）

| 臂 | `dynamic_prune_sec` 均值/采样步 | `iter_total_sec` 均值/采样步 | 墙钟总耗时 |
|----|-------------------------------|------------------------------|------------|
| Arm-1 | ~0（未开 prune） | 15.6 ms | 59.2 s |
| Arm-2 | 3.66 ms | 17.7 ms | 62.0 s |
| Arm-3 | 2.89 ms | 16.1 ms | 59.9 s |

Arm-2/3 的 2D 投影选择（全高斯 GPU→CPU 拷贝+NumPy 投影）带来约 3--4 ms/iter 的可测量开销，相对
Arm-1 墙钟增加 ≤5%（62.0/59.9 s vs 59.2 s），未出现 OOM 或吞吐崩溃。

## 6. 四臂 held-out 原始数值（**未判定**，交 T-B2-3/Planner）

评估切分四臂一致：test 18 相机 / train 5 相机，76800 px/帧；`low/high` 为**各臂自身渲染残差的逐帧
分位数分区**（low=残差最小 80%，high=最大 20%），**不是跨臂固定像素集**，只有 `test/all` 可直接跨臂比较。

| 臂 | test/all PSNR | test/low | test/high | train/all | test SSIM | test LPIPS | 最终 loss |
|----|---------------|----------|-----------|-----------|-----------|------------|-----------|
| Arm-0（历史模型） | 17.4180 | 24.4965 | 11.2345 | 16.7661 | 0.5718 | 0.5766 | — |
| Arm-1 | 16.9329 | 24.5883 | 10.6466 | 15.5788 | 0.5507 | 0.5893 | 0.0602 |
| Arm-2 | 14.9179 | 21.4076 | 8.8803 | 13.9327 | 0.5319 | 0.6530 | 0.1832 |
| Arm-3 | 13.0294 | 18.6341 | 7.2479 | 9.9445 | 0.4712 | 0.6726 | 0.2299 |

相对 Arm-0 的 test/all PSNR 差值：Arm-1 **−0.485 dB**、Arm-2 **−2.500 dB**、Arm-3 **−4.389 dB**
（机器可读：`output/eb2/tb2_2_quality_raw.json`；`tb2_2_run_summary.json` 含逐行 eval 记录）。

**本任务不对上述差值做通过/失败判定**。需要 T-B2-3 用固定 held-out 评估框架（不依赖各臂自身残差分位）
复核，并按 plan §11.6 分层区分"投影选择误删遮挡背景/静止人误报"与"真动态区域保护代价"。

## 7. 观察与剩余风险

1. **Arm-2/3 的静态质量回退幅度大**（test/all −2.5 / −4.4 dB，train/all −2.8 / −6.8 dB），显著超出
   plan §11.5 的 0.3/0.6 dB 档位。机制上可解释：`_gaussians_in_dynamic_mask` 用"投影中心落入掩膜"
   选择，会删除动态物体**后方被遮挡的静态背景高斯**，且 E-A1 掩膜约 46% FP 为静止人（plan §11.6），
   硬删/衰减对二者都会执行；Arm-2/3 的累计保护删除峰值（相对首个日志点）约 47.7k/41.8k 点，
   为 Arm-0 点数的 28%/25%，最终点数 98 562/89 858（Arm-0 的 58%/53%）。这是保护机制的
   预期风险，不是执行失败，但按 §11.5 该数值很可能触发"失败/中间状态"判定——必须由 Planner 结合
   T-B2-3/T-B2-4 裁定，不得由本记录直接下结论。
2. **low/high 分区非固定像素**：见 §6 表注。跨臂比较只应使用 `test/all`；T-B2-3 若要用静态区域
   PSNR 回退，必须另做固定像素（如 E-A1 静态 GT 反查/手工标注）分层评估。
3. **跨 commit 对照**：Arm-0 为 `d069d26` 历史模型，Arm-1/2/3 为 `bb79011` 内容下新训练（见 §1），
   比较关系沿用 T-B2-1 登记的"残余风险"，报告中不得描述为同 checkpoint 对照。
4. **单 seed、单窗口**：四臂均为单 seed，PSNR 差值不具备统计检验能力（plan §11.5 已声明）。
5. **软衰减不可逆**：Arm-2 最终 opacity 中位数 0.1、min 0.0258，符合"decay 只乘不回升"的已知代码
   限制；不得把 Arm-2 表述为"完全可恢复"。
6. **体素旁路副作用**：外部掩膜模式下代码仍用外部掩膜+LiDAR 更新 `dynamic_voxel_map` 并发布日志
   （review §AO 已登记）；三臂耗时/点数未见异常，但日志读者不得把体素统计当作保护判据。

## 8. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §11.4 T-B2-2（Arm-1/2/3 各 1000 iterations 正式训练）
代码修改：新增 scripts/eb2_run_tb2_2.py（命令组装+smoke/run 两模式+产物核对，不改训练/保护代码）
实验命令与输入：§2（smoke）+ §3（正式三臂命令逐字回执）；输入 combined_d5 掩膜（150 帧）+ run_003
  kf150--299 replay；Arm-0 复用 output/S3_D01_train
产物路径：output/eb2/arm1_loss_mask/、output/eb2/arm2_soft_decay/、output/eb2/arm3_hard_prune/；
  output/eb2/tb2_2_run_summary.json、tb2_2_smoke_summary.json、tb2_2_quality_raw.json；本文件
实际结果（含失败样本）：
  三臂 rc=0，59.2/62.0/59.9 s，均 "Training complete."，无 NaN/skip/OOM；
  Arm-1 loss==l1（SSIM 关闭）且 static+mask=1（≤6e-8），点数 123081→132353（仅 densify prune）；
  Arm-2 90 次下降事件，123017→98562，dynamic_prune 3.66ms/采样步，final opacity median 0.10；
  Arm-3 90 次阶梯下降，112098→89858，2.89ms/采样步；
  三臂 checkpoint 6 参数组 optimizer state 长度与 PLY 点数一致；
  slam_cfg 保护参数与 §11.3 一致、非保护参数 diff 为空、start_checkpoint=None；
  原始 held-out：Arm-1/2/3 test/all PSNR 16.93/14.92/13.03 vs Arm-0 17.42（−0.49/−2.50/−4.39 dB）
验收门槛：T-B2-2 执行验收通过（三项标准均满足）；H2 质量/ghost 判定不在此任务，未下结论
边界条件与剩余风险：§7（Arm-2/3 大回退的机制解释、low/high 非固定像素、跨 commit、单 seed、
  软衰减不可逆、体素旁路）
阶段性结论：T-B2-2 三臂正式训练执行完成且产物可核；保护机制在 1000 步内全程实际触发；Arm-2/3
  静态质量回退远超 §11.5 档位，H2 静态质量项大概率不通过，须交 T-B2-3/T-B2-4/Planner 判定
建议下一步：T-B2-3 固定 held-out 评估+分层（遮挡背景/静止人误报 vs 真动态）+ T-B2-4 四臂 montage
  （帧集合/随机排列/空标注表按 §11.5 预冻结）
论文证据更新：无（训练执行数据；H2 未判定前不写入通过/失败结论）
```

## 9. 可溯源

| 项 | 值 |
|----|----|
| 要求来源 | plan.md §11.4 T-B2-2（2026-09-12 版）；review.md §AR |
| 命令模板来源 | plan §11.4 / `docs/stage5/eb2_arm0_reuse_check.md` §3 |
| runner | `scripts/eb2_run_tb2_2.py`（本提交） |
| 机器可读证据 | `output/eb2/tb2_2_run_summary.json`、`tb2_2_smoke_summary.json`、`tb2_2_quality_raw.json`、各臂 `loss_log.csv`/`eval_log.csv`/`eval_log_full.csv`/`slam_cfg.json`/`train_stdout.log`/`chkpnt1000.pth` |
| 基线来源 | `output/S3_D01_train`（`d069d26`，`scripts/t3_run_s3.py` 命令重建） |
| 环境 | gs_env / RTX 3060 Laptop 6GB；无新增依赖 |
