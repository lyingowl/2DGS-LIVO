# T-B2-1 补证：三种保护机制行为验收（阶段 5 E-B2）

**日期**：2026-09-12
**来源**：plan.md §11.4 T-B2-1（完整行为验收）/ review.md §AQ 整改要求
**状态**：四项补证全部通过 → **T-B2-1 完整行为验收满足，T-B2-2 阻塞解除**（正式三臂训练按
plan §11.4 T-B2-2 命令模板执行）。

## 1. 补证范围（review.md §AQ 列出的 4 项）

| # | 要求 | 结果 |
|---|------|------|
| 1 | loss-mask：SSIM/normal/dist 全项置零字段确认 + `static_pixel_ratio ≈ 1−mask` | PASS（§2.1） |
| 2 | 软衰减：20--30 步观察重复衰减与条件硬删 + optimizer state 长度 | PASS（§2.2 + §3） |
| 3 | 硬删：点数阶梯下降 + optimizer state 长度一致性 | PASS（§2.3 + §3） |
| 4 | 尺寸不符负测试：硬报错退出，不静默跳过/resize | PASS（§2.4） |

脚本：`scripts/eb2_probe_protection.py`（三模式：`invariant` / `check-loops` / `wrongsize`）；
机器可读证据：`output/eb2/protection_probe_{invariant,loops,wrongsize}.json`。

## 2. 训练循环 probe（真实 `train_slam.py` 循环，外部掩膜）

基础命令（与 T-B2-2 模板同源；probe 用短步数）：
`... --dynamic_mask_load_dir /home/zcyf/Project/2d-gaussian-splatting/output/ea1/yolo_masks/combined_d5`
产物：`output/eb2/probe_arm1_loss_mask/`（6 步）、`probe_arm2_soft_decay/`（25 步）、
`probe_arm3_hard_prune/`（15 步）；每步 `loss_log.csv` 记录。

### 2.1 loss-mask（Arm-1，6 步）

逐行字段核验（6/6 通过）：

| 检查 | 判据 | 实测 |
|------|------|------|
| SSIM 项关闭 | `|loss − l1_loss| < 1e-7` | 全部 0（λ_dssim 被置 0，loss 即掩膜后的 L1） |
| normal/dist 全项置零 | `normal_loss == 0` 且 `dist_loss == 0` | 全部 0.0 |
| 掩膜互补 | `|static_pixel_ratio + dynamic_mask_ratio − 1| < 1e-6` | 全部 <1e-6（如 0.8174 + 0.1826） |

**条件性对照**（证明置零不是无条件行为）：Arm-3（同掩膜、不开 loss 排除）的
`max|loss − l1_loss| = 0.0916`（>1e-4）→ SSIM 项在未开启保护时正常参与 loss。
结论：`--exclude_dynamic_from_rgb_loss` 的语义与 plan §11.3 表格一致——**RGB L1/深度用
逐像素掩膜，SSIM/normal/dist 全项关闭（非逐像素 mask）**。

### 2.2 软衰减（Arm-2，25 步）

点数轨迹：**123081 → 122220，累计删除 861 点**，离散删除事件 9 次
（iter 10:64, 11:200, 15:137, 18:104, 19:41, 21:39, 23:48, 24:77, 25:151）→
**重复衰减 + 条件硬删在真实循环中实际发生**（非一次性、非静默无效）。
`dynamic_prune_sec` 每步可测（0.004--0.018 s，含 GPU→CPU 投影选择拷贝开销）。

### 2.3 硬删（Arm-3，15 步）

点数轨迹：**120561 → 112059，累计删除 8502 点**，阶梯下降事件
（iter 4:7287, 7:93, 8:11, 10:1072, 11:37, 15:2）→ 点数阶梯特征成立；
全程无 NaN/崩溃/静默跳过。

### 2.4 尺寸不符负测试

`/tmp/opencode/eb2_badmask/kf000150.png`（384×240，应为 320×240）→ 运行 1 iteration：
返回码 **1**，日志含
`ValueError: [dynamic_mask_load_dir] mask shape (240, 384) != render shape (240, 320) for keyframe 150`
→ **硬报错退出，未静默跳过、未 resize**。

## 3. 独立不变量 probe（精确单元级：重复衰减→条件硬删→optimizer state）

`scripts/eb2_probe_protection.py --mode invariant`：加载 `S3_D01_train` iter1000 PLY
（168 565 高斯）+ kf272 外部掩膜（ratio 0.1826，投影选中 5 135 个），先做一次真实
optimizer step 填充 Adam 状态，再重复 `decay_opacity(rate=0.5)` + 条件
`prune_points(opacity<0.005)`，每轮核对**全部 6 个参数组**
（xyz/f_dc/f_rest/opacity/scaling/rotation）的 `param.shape == exp_avg.shape == exp_avg_sq.shape == n_points`：

| 轮次 | 选中 | 跌破阈值 | 删除 | 剩余点数 | optimizer 不变量 |
|------|------|----------|------|----------|------------------|
| 1 | 5135 | 0 | 0 | 168565 | ✓ |
| 2 | 5135 | 0 | 0 | 168565 | ✓ |
| 3 | 5135 | 0 | 0 | 168565 | ✓ |
| 4 | 5135 | 357 | 357 | 168208 | ✓ |
| 5 | 4778 | 747 | 747 | 167461 | ✓ |
| 6 | 4031 | 789 | 789 | 166672 | ✓ |
| 7 | 3242 | 950 | 950 | 165722 | ✓ |
| 8 | 2292 | 2292 | 2292 | 163430 | ✓ |
| 9 | 0 | — | — | 163430 | ✓（选中集清空，停止） |

- **5135/5135 个初始选中高斯经 8 轮重复衰减全部被条件硬删**（opacity 0.1--0.9 × 0.5^k 跌破
  0.005 的轮次不同，删除曲线先慢后快），证明"软衰减→条件硬删"机制本身正确且必然收敛。
- 每轮删除后 optimizer state 与参数张量同步切片（`_prune_optimizer` 语义），无长度失配。
- 另做单次硬删对照（fresh 模型、一次 `prune_points`）：`n=163430`，6 组 state 长度全部一致 ✓。
- 注：probe 对 `load_ply` 路径显式初始化 `max_radii2D`（cuda），复刻 `create_from_pcd`
  的训练路径不变量；该初始化仅存在于 probe，不改动 `gaussian_model.py`。

## 4. 验收判定（plan §11.4 T-B2-1）

| 验收项 | 判定 |
|--------|------|
| 复用性（非保护参数逐项一致 → 复用 Arm-0） | 通过（`eb2_arm0_reuse_check.md`，review §AQ 已接受） |
| 行为验证：三 probe 均观察到预期行为，无 NaN/崩溃/静默跳过 | **通过**（§2.1--2.3 + §3） |
| 尺寸不符负测试 | **通过**（§2.4） |

**T-B2-1 完整行为验收满足 → T-B2-2 正式三臂训练阻塞解除**（命令模板见 plan §11.4 / 
`eb2_arm0_reuse_check.md` §3；设计关系为"Arm-0 历史模型 vs Arm-1/2/3 从零施加保护"，
已在 plan §11.3 澄清）。

## 5. 残余风险与边界

- probe 为短步运行（6/25/15 步），只证明保护机制**行为正确**，不代表 1000 步收敛质量；
  正式质量对比由 T-B2-2/T-B2-3 产出。
- 投影选择采用"高斯中心落入掩膜像素"最小约定（T-B2-0），边缘高斯欠/过选风险沿用；
  Arm-2/3 的删除量对掩膜边缘敏感，T-B2-3/4 评估时需按 plan §11.6 区分"ghost 残留"与
  "删除后空洞"。
- 独立 invariant probe 使用 S3 PLY（168k 点），循环 probe 使用 bootstrap 模型（123k 点），
  两者选中数不同（5135 vs 2520）属点位分布差异，不影响机制结论。
- 静止人误报（E-A1 已知 ~46% FP）会同样进入三臂保护范围，其质量代价在 T-B2-3 必须分层报告。

## 6. §0 执行反馈（固定模板）

```text
步骤/阶段：plan §11.4 T-B2-1 补证（三种保护机制完整行为验收，响应 review.md §AQ）
代码修改：scripts/eb2_probe_protection.py（新增，三模式：invariant/check-loops/wrongsize；
  不改动 train_slam.py 与 gaussian_model.py）
实验命令与输入：
  conda run -n gs_env python -B scripts/eb2_probe_protection.py --mode invariant
  conda run -n gs_env python -B train_slam.py ...（Arm-1 6 步 / Arm-2 25 步 / Arm-3 15 步，
    命令见 §2，输出 output/eb2/probe_arm{1,2,3}_*/）
  conda run -n gs_env python -B scripts/eb2_probe_protection.py --mode check-loops
  conda run -n gs_env python -B scripts/eb2_probe_protection.py --mode wrongsize
产物路径：output/eb2/protection_probe_{invariant,loops,wrongsize}.json；
  output/eb2/probe_arm{1,2,3}_*/loss_log.csv；本文件
实际结果（含失败样本）：
  loss-mask 6/6 行全项通过（loss==l1、dist/normal=0、static+mask=1）；SSIM 条件对照
  max|loss−l1|=0.0916；软衰减 25 步删 861 点（9 次离散事件）；硬删 15 步删 8502 点
  （阶梯事件）；invariant probe 5135 点 8 轮全部条件删除、6 参数组 state 长度全程一致；
  尺寸不符 rc=1 且报 mask shape 错误。无 NaN/崩溃/静默跳过。
验收门槛：通过（T-B2-1 完整行为验收满足；T-B2-2 解锁）
边界条件与剩余风险：§5
阶段性结论：三种保护机制在外部固定掩膜模式下的触发、语义与 optimizer 一致性均已实测；
  T-B2-2 可启动正式三臂 1000 步训练
建议下一步：T-B2-2（Arm-1/2/3 各 1000 iterations，命令模板见 plan §11.4）
论文证据更新：无（行为验收，不产出论文数据）
```

## 7. 可溯源

| 项 | 值 |
|----|----|
| 要求来源 | plan.md §11.4 T-B2-1（2026-09-12 版）；review.md §AQ |
| 脚本 | `scripts/eb2_probe_protection.py`（本提交） |
| 证据 | `output/eb2/protection_probe_*.json`、`output/eb2/probe_arm{1,2,3}_*/loss_log.csv` |
| 环境 | gs_env / RTX 3060 Laptop 6GB；无新增依赖 |
