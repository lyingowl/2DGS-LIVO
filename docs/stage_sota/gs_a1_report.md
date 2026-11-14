# GS-A1：四臂快速离线破局（L / S+L / P+L，B0 复用）

**范围。** 本报告执行 plan.md §13（A1-0…A1-12）。从同一 S4 checkpoint `terminal_002359.pth`（sha256 `0bf04911…c5521`，iter 2359，68,476 GS）及原 Adam 状态独立恢复，使用已审 D2-A′ 的同一 394 train 清单、同一 3000 项有放回采样流（sha256 `ace3324b…d3827e`）、同一重建 LiDAR 深度与同一 RGB+深度 loss 权重，单 seed 0。B0 直接复用已审 D2-A′ 产物（train **18.0555** / fixed-40 **18.6361** dB），未重训。L、S+L、P+L 各执行 **3000 循环步**，但每臂只有 **2991 次 GS 参数更新**：local 300/600/900/1200/1500/1800/2100/2400/2700 共 9 个 densify 步在 `optimizer.step()` 前扩展参数，该步无 GS 梯度（`gaussian_updated=False`），故 **plan §13 要求的 3000 次有效 GS 更新未满足**；本轮不补跑、保留原终点，也不把“循环步”事后重定义为合同已满足。全轮只完成 3 次完整 3000 循环步训练（上限 4）；另有 2 次 25 步 B0 重放探针、1 次 0 训练步的失败探针、1 次 4 相机位姿验证（与三次完整训练分列于 §4.4），零重跑、零扫参、零新 seed、零在线运行、零 R0、未使用 test RGB 训练/调参/对齐。

**结论先读。**

1. **本轮没有达到任何 20/21 dB 协议门槛。** 三个新臂中 train 最高 18.0048 dB（S+L），原始 fixed-40 最高 18.3356 dB（L），插值 fixed-40 最高 18.3171 dB（P+L）；三者分别低于 train/fixed-40/插值 fixed-40 的 20 dB 线（B0 复用值 18.0555/18.6361 亦未达）。按 §13 A1-9 不得登记任何“拟合突破 / 原协议突破 / 位姿修正协议突破”。
2. **L 未复现 B0，但这不是对“几何解锁”假设的检验。** 相对 B0：train −0.1409 dB、fixed-40 −0.3005 dB；SSIM train +0.0020、fixed-40 −0.0092。点拓扑 68,476 → 178,582（未触 200k），但 9 次 clone/split 没有转化为 PSNR 收益；中段明显落后（step1000 train −0.3836 dB）。关键混杂是 **L 的 xyz LR 全程指数下降、3000 步平均约 2.18e-4（约 B0 恒定 5.57e-4 的 1/2.6）**，因此 L 的负结果同时包含“LR 降低”与 clone/split，**几何解锁机制无独立因果结论**（§1.2、§9.1）。
3. **S+L 的 SSIM 观测均值高于 B0，但 PSNR 未过 B0；单 seed，不作稳健性结论。** 相对 B0：train SSIM **+0.0202**、fixed-40 SSIM **+0.0043**；相对 L：train +0.0902 dB / SSIM +0.0182，fixed-40 −0.0460 dB / SSIM +0.0134；相对 B0 的 PSNR 为 train −0.0507 dB、fixed-40 −0.3465 dB。尺度硬限生效（终点 max(s1,s2)=0.2500 m，>0.25 m 占比 0），alpha 近全覆盖（train α<0.5 占比 5.05e-4），但固定 worst-5 平均 **−0.335 dB**、B0 好视图 top-10 平均 **−0.752 dB**，并有可见色斑（§5）。审查给出的逐图 t 区间仅在 iid 假设下描述离散，未处理同序列帧的时间相关；本报告只登记观测均值，不写显著/稳定。
4. **P+L 的位姿修正非零，但增益很小且未分解。** fixed-40 插值修正相对原始位姿 **+0.0081 dB / +0.0009 SSIM**；train 修正位姿相对原 train 位姿 **+0.0870 dB / +0.0046**，该增益**未分解为平移/旋转贡献**。δt 最大 2.21 mm、δθ 最大 0.118°，无 5 cm/2° 失稳。由于每个相机在 3000 步中平均只被采样约 7.6 次、位姿 Adam LR 仅 1e-4，累计修正只有毫米/0.1° 量级；plan 预期的 +1–2 dB 未出现。旋转 FD 仅弱一致（cosine 最低 0.60），δθ 方向不可解释；先验解析梯度约 7e-4，远小于光度 FD 均值约 0.45，**先验实际几乎不约束位姿**。插值 fixed-40 仍比 B0 低 0.3189 dB，**不能**把这点修正增益当作地图变锐。
5. 图像复核：固定 worst-5 全部仍是动态人物/高纹理场景，三臂均未恢复箱体文字、棋盘格与三脚架细结构；L 略增高频碎点，S+L 在 `ord034` 产生彩色块状伪影。无“可见边缘/纹理恢复”。

所有产物在 `output/stage_sota/gs_a1/`；`plan.md` / `review.md` / 历史原始产物未改，未 commit/push。

---

## 1 输入、共同预算与评测合同

### 1.1 输入（逐项核对）

| 项 | 值 |
|---|---|
| checkpoint | `output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth`，sha256 `0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521`，iter 2359，68,476 GS |
| 相机清单 | `output/s6/gs_quality_q4/inputs/camera_manifest.json`，394 train + 40 eval；434 张图 md5 全部复核通过 |
| fixed-40 | `output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json`，40 张 |
| 采样流 | `torch.randint(0,394,(3000,),generator=seed0)`，sha256 `ace3324b988da21569f5f3abf7a9583c46b6154ab0d4750e17cca31940d3827e`，前两项 uid 372/464，末项 278 |
| 深度 | `output/s6/gs_budget_b2/a_prime/depth/`（394 帧精确绑定重建，0 帧零有效；生产 `_compute_lidar_depth_loss` AST 逐字提取，函数 sha `92a71cd8…ba3e` 当前仍一致） |
| loss | `0.8*L1 + 0.2*(1-SSIM)` + LiDAR Huber(δ=0.2, α≥0.5)，global<3000 权重 0.1，否则 0.05；`lambda_normal=lambda_dist=0`；全图、无 dynamic mask |
| 其余 LR | f_dc 2.5e-3、f_rest 1.25e-4、opacity 0.05、scaling 5e-3、rotation 1e-3（与 A′ 相同） |
| 硬件 | RTX 3060 Laptop 6 GB，CUDA 11.8，torch 2.7.1+cu118，`conda run -n gs_env` |

### 1.2 `spatial_lr_scale` 的口径（必须显式说明）

checkpoint 的第 12 个字段 `spatial_lr_scale` 存的是 **1.0**（在线 `extend_xyz` 后被改写过），但已审 D2-A′ 实际使用的 xyz LR 是 `0.0005569591207353325 = 1.6e-4 × 3.480994504595828`。§13 A1-2 要求 “xyz LR `1.6e-4*spatial_lr_scale` 指数降到 `1.6e-5*spatial_lr_scale`”，同时又要求“其余原 A′ LR 不动”。若按 checkpoint 的 1.0 解释，L 的起始 xyz LR 会比 B0 低 3.48×，把“几何解锁”与“LR 截断”混在一起。

因此本轮取 **`SPATIAL_LR_SCALE = FIXED_LRS['xyz'] / 1.6e-4 = 3.480994504595828`**：L 的 xyz LR 从 B0 同一初值 5.56959e-4 指数降到 5.56959e-5（1/10）。该选择、checkpoint 存储值 1.0 与公式均写入 `inputs/prepare.json:lr` 和每臂 `summary_*.json:config`；这是本轮唯一的口径判断，未另做敏感性臂。其后果必须明确：L 的 3000 步 xyz LR **平均约 2.18e-4，约为 B0 恒定 5.57e-4 的 1/2.6**；因此 L 相对 B0 的负结果混合了“LR 降低”与 clone/split 两个因素，**既不能归因于几何解锁假设被证伪，也不能证明其有效**（§6、§9.1）。“末态 LR 锁死”的物理前提本身在本轮未被单独检验。

### 1.3 评测合同（§12.7，不改）

- 全图 320×240、不遮罩；逐图 RGB MSE→PSNR，再对集合取**算术均值**；SSIM 用 `utils.loss_utils.ssim` 逐图后取均值。
- 每臂 local 0/1000/2000/3000 渲染全部 394 train + 40 fixed-40；**末段 98** 由冻结 B1/B2 清单 `output/s6/gs_budget_b5/inputs/frozen_eval_manifest.json` 的 `last_train`（`source_progress_sec∈[105,140)`）按 `(image_md5, source_time)` 连接，98/98 全部命中，仅作诊断。
- 原始/插值分列：L、S+L 无位姿修正，插值列等于原始列（增量为 0 是构造事实）；P+L 三读数 = 394 train 修正位姿、40 fixed-40 原始位姿、40 fixed-40 插值位姿。
- test RGB 只用于评测，不参与任何训练、早停、插值参数或阈值选择；没有 20 步 test 光度拟合。

---

## 2 B0 复用与 A′ 路径等价证据

### 2.1 第 0 步 434 身份逐图核对

新臂在 local step 0（未训练）渲染 394 train + 40 fixed-40，与 A′ `eval_A_prime_step0000.csv` 按 `(split, uid)` 对齐：

| 臂 | 行数 | max\|ΔPSNR\| | max\|ΔSSIM\| | max\|ΔSSE\| | mismatch |
|---|---:|---:|---:|---:|---:|
| L | 434 | 0.0 | 0.0 | 0.0 | 0 |
| P+L | 434 | 0.0 | 0.0 | 0.0 | 0 |
| S+L | 434 | 3.375896 | 0.087473 | 8860.047 | 434 |

L 与 P+L 在 δξ=0 时走与原 A′ 完全相同的相机对象/渲染/metric 路径，逐图**逐位一致**。S+L 的 step 0 是“已完成启动缩放”的地图（§3.2），因此与 B0 不同列——这是设计使然，不是路径差异；其 434 个身份与 B0 一一对应，未换样本。

### 2.2 实际训练路径比较（25 步证据，不是 3000 步等价）

**代码级。** 运行前 `inputs/runtime_source_sha.json` 与 A′ 的 `run/runtime_source_sha.json` 对比：

- `scripts/gs_q6d_d2_offline_arms.py`、`utils/loss_utils.py`：**字节相同**。
- `train_slam.py` **整文件 sha 与 A′ 记录不同**（当前 `2995a7be…` vs A′ `68fccdb5…`，文件含 843 行他人改动）；本轮唯一使用的 `_compute_lidar_depth_loss` 抽出段 sha 仍为 `92a71cd8…ba3e`，与 A′ prepare 记录完全一致。即“只有抽出的深度段一致”，不是整文件一致。
- `gaussian_renderer/__init__.py`：本报告**已检查到的差异行**均为 `timing_detail` 时钟由 `time.time` 改为可切换 `time.monotonic`，本轮 `timing_detail=None`，这些行不影响数值；这不是对该文件全部差异行的无过滤核对（独立审查也只核对了计时相关行），不应表述为“已全量审计”。
- `scene/gaussian_model.py`：本报告已检查到的差异为默认 OFF 的 B8 light-R4 audit（`_r4_light_audit=False`）及 `optimizer_step` 包装；A′/本轮直接调用 `gaussians.optimizer.step()`（`torch.optim.Adam`），不经该包装。未对全部差异行做无过滤核对。

**经验级（25 步重放）。** 用当前工作树按 B0 配置（固定 xyz LR、无 densify/scale/pose）重放 A′ 的前 25 步，另跑一次同代码重放作为噪声地板（GPU 反向 `atomicAdd` 非确定性）：

| 对比 | loss_total max/mean | l1 max | SSIM max | depth huber max | uid 序列 | 有效像素 |
|---|---|---|---|---|---|---|
| 重放1 vs A′ | 1.836e-5 / 1.035e-6 | 6.899e-6 | 1.416e-5 | 1.076e-4 | 相同 | 25/25 相同 |
| 重放1 vs 重放2（同代码） | 1.664e-5 / 9.295e-7 | 6.229e-6 | 1.350e-5 | 9.647e-5 | 相同 | 25/25 相同 |

前 2 步与 A′ **逐位一致**，第 3–8 步开始出现 1 ulp 级漂移；与 A′ 的偏差量级和同代码重跑的偏差量级相同（且 step0 434 行 max 差 0）。因此在本轮的证据范围内（**代码同构 + 25 步重放 + 同代码噪声地板**）判定 B0 可复用、未动用第 4 臂；**这不是 3000 步同源等价**——没有实测 3000 步 B0 重跑，3000 步路径层面的未观测偏差仍属未测项（§7.4、§9）。证据：`b0/probe/b0_equivalence.json`、`b0/probe_repeat/`、`analysis/b0_equivalence_verdict.json`。

---

## 3 实现

新增离线脚本（不改在线生产入口、不改 CUDA）：

- `scripts/gs_a1_offline.py`：三臂训练/评测、B0 重放探针、位姿梯度小样本验证。
- `scripts/gs_a1_analyze.py`：只读汇总表/曲线/账本。
- `scripts/gs_a1_worst5.py`：从 checkpoint 只读渲染 worst-5 / 差图。
- `scripts/gs_a1_run_arms.sh`：串行驱动（失败即停、不重试）。

### 3.1 L（几何解锁）

- xyz LR：`lr(t)=5.56959e-4·(1/10)^(t/3000)`，t=1…3000；其余五组 LR 与 A′ 相同。
- 梯度统计：每步在 backward 后 `max_radii2D` 更新 + 既有 `add_densification_stats`（`xyz_gradient_accum/denom`），与原定义一致。
- 局部步 **300/600/…/2700**（9 次）执行受控 clone/split，grad_threshold **3e-4**；候选按 `(−grad, index)` 稳定排序；`allowed = 200000 − N_before`，只截取前 `allowed` 个候选，**不先生成后删除**。
- 直接调用既有 `densify_and_clone` / `densify_and_split`（N=2、子盘 0.8N 缩放、`cat_tensors_to_optimizer` 迁移 Adam 矩、统计清零）；阈值按“选中掩码”传入，split/clone 的选择条件仍是原实现（`percent_dense*extent=0.01 m`，extent=1.0，与已审 D2 B/C 臂一致）。
- **无 opacity reset、无 opacity/screen/world prune、无 merge**；满额只停增点。
- 与 D2 相同的调用次序：backward → 统计/densify → 不可见点梯度置零 → `optimizer.step()`。因此 9 个 densify 步（local **300/600/900/1200/1500/1800/2100/2400/2700**）的参数在扩展后被替换、该步 GS 梯度为空，`gaussian_updated=False`；实际 GS 参数更新 **2991/3000**（与 D2 B/C 的 2,970/3,000 同源现象），已在逐步日志中逐条记录。**plan §13 的“3000 有效 GS 更新”因此未满足**；本轮保留原终点、不补这 9 步、不把循环步改称有效步。

### 3.2 S+L（大盘重塑，L 为底座）

- 启动（step 0 评测之前）：对 `max(s1,s2)>0.30 m` 的盘两轴同比缩放至 `max=0.15 m`：`s_new = s_old · 0.15/max`，写回 `_scaling = log(s_new)`；**不重置 Adam 矩**。命中 28,996 点（42.34%）。
- 每步 `optimizer.step()` 之后硬限 `max(s1,s2) ≤ 0.25 m`（同样 log 回写、不重置矩），并记录命中点数；新 split 子盘 = 父/1.6 ≤ 0.156 m，clone 继承父尺度。
- 其余与 L 完全相同；不添加惩罚项、不改 split 比例、不加剪枝。

### 3.3 P+L（位姿，L 为底座）

- 每个 train 相机一个 6 维 `dxi=[dt(3), dtheta(3)]`，零初始化；首源时间 train 相机（manifest index 0，uid 1）锚定，不优化；其余 393 个可学习。
- `Tcw' = exp(dxi^) · Tcw`，左扰动；`exp` 用 Rodrigues 旋转 + 平移（在本轮 1e-3 m/1e-4 rad 量级，se(3) 左雅可比 ≈ I，误差 <5e-5，报告已登记）。同步重建 `world_view_transform=(Tcw')^T`、`full_proj_transform=(Tcw')^T·P^T`、`camera_center=(Tcw')^{-1}` 的第 4 行前 3 列，遵守当前“转置存储”约定。
- 位姿 Adam LR **1e-4**；先验 `1e-3·mean[(dt/0.02 m)^2 + (dtheta/(0.5°))^2]`（6 项均值）。
- δξ **只**接收 RGB+SSIM 光度梯度与先验梯度。为此每步做两次渲染：
  1. 修正位姿渲染 → RGB 0.8·L1+0.2·(1−SSIM)；
  2. **原位姿**渲染 → `surf_depth`/`rend_alpha` → 生产 `_compute_lidar_depth_loss`；几何项不回传 δξ。
  无逐步 LiDAR 重投影、无 normal/dist。
- CUDA rasterizer backward 只返回 means2D/颜色/opacity/means3D/cov3D/SH/scales/rotations 八个梯度，**没有 viewmatrix 梯度**；实测“矩阵 requires_grad=True 时 δξ.grad 仍为 None”（`pose_validation.json`）。因此位姿梯度用 **6 方向中心差分**：`eps_t=1e-3 m`、`eps_r=1e-4 rad`，每步 12 次前向（no_grad），加先验解析梯度后由位姿 Adam 更新。
- 评测：train 相机用各自 δξ 渲染修正图；fixed-40 原始位姿 = 原相机不变；fixed-40 插值位姿 = 按 `source_time` 在相邻 train 的同一左扰动 δξ 上线性插值，区间外取最近 train 修正。插值只用位姿参数，不用 test RGB。

### 3.4 执行入口与原始日志

```bash
# 输入核对（CPU/GPU 探针）
conda run -n gs_env python scripts/gs_a1_offline.py --prepare-only \
    --out-dir output/stage_sota/gs_a1/inputs
# B0 路径重放（25 步，非训练臂）
conda run -n gs_env python scripts/gs_a1_offline.py --probe-b0 --probe-steps 25 \
    --out-dir output/stage_sota/gs_a1/b0/probe
# 位姿固定地图小样本验证
conda run -n gs_env python scripts/gs_a1_offline.py --pose-validation \
    --out-dir output/stage_sota/gs_a1/PL/pose_validation
# 三臂串行（失败即停）
bash scripts/gs_a1_run_arms.sh
# 只读汇总 + worst5
conda run -n gs_env python scripts/gs_a1_analyze.py
conda run -n gs_env python scripts/gs_a1_worst5.py
```

原始 stdout/stderr：`logs/{L,SL,PL}.{stdout,stderr}.log`（stderr 均为空）、`logs/arms_progress.log`（L 11:07:05–11:08:44，S+L 11:08:44–11:09:51，P+L 11:09:51–11:18:01，全部 rc=0）、`logs/b0_probe.stdout.log`、`logs/pose_validation.stdout.log`、`logs/analyze.stdout.log`。

---

## 4 结果

### 4.1 3000 循环步主表（逐图 PSNR/SSIM 集合均值）

| 臂 | train PSNR / SSIM | fixed-40 原始 PSNR / SSIM | fixed-40 插值 PSNR / SSIM | 末段98 PSNR / SSIM | N | 实际 GS 更新 | 墙钟 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **B0（A′ 复用）** | **18.0555 / 0.6119** | **18.6361 / 0.6303** | —（无位姿） | 17.3518 / 0.5916 | 68,476 | 3,000/3,000 | 98.5 s* |
| L | 17.9147 / 0.6139 | 18.3356 / 0.6211 | 18.3356 / 0.6211 | 17.2673 / 0.5928 | 178,582 | 2,991/3,000 | 93.3 s |
| S+L | 18.0048 / **0.6322** | 18.2895 / **0.6345** | 18.2895 / **0.6345** | 17.0899 / 0.6062 | **200,000** | 2,991/3,000 | 60.6 s |
| P+L 原始位姿 | 17.9120 / 0.6141 | 18.3090 / 0.6223 | — | 17.2408 / 0.5938 | 180,177 | 2,991/3,000 | 484.1 s |
| **P+L 修正/插值** | **17.9990 / 0.6187** | — | **18.3171 / 0.6232** | **17.3245 / 0.5982** | — | — | — |

\* B0 墙钟为 A′ 记录的 `final checkpoint mtime − started_unix` 下界，含评测，不可与新一轮的 `wall_sec` 严格对齐。

**Δ（同一步、同一身份集、PSNR/SSIM）：**

| 对比 | train | fixed-40 |
|---|---:|---:|
| L − B0 | −0.1409 / +0.0020 | −0.3005 / −0.0092 |
| S+L − L | **+0.0902** / **+0.0182** | −0.0460 / **+0.0134** |
| S+L − B0 | −0.0507 / +0.0202 | −0.3465 / +0.0043 |
| P+L 原始 − L | −0.0027 / +0.0002 | −0.0265 / +0.0012 |
| P+L 修正 − L | +0.0844 / +0.0048 | −0.0185 / +0.0022 |
| P+L 修正 − P+L 原始 | **+0.0870 / +0.0046** | **+0.0081 / +0.0009** |
| P+L 插值 − B0 | — | **−0.3189 / −0.0070** |

**里程碑（PSNR，dB）：**

| step | B0 train / fixed-40 | L train / fixed-40 | S+L train / fixed-40 | P+L train原始/修正 · fixed-40原始/插值 |
|---:|---|---|---|---|
| 0 | 14.3996 / 14.5924 | 14.3996 / 14.5924 | 14.5263 / 14.7607 | 14.3996/14.3996 · 14.5924/14.5924 |
| 1000 | 17.6008 / 17.9683 | 17.2172 / 17.5031 | 17.2432 / 17.4740 | 17.2328/17.2526 · 17.5334/17.5429 |
| 2000 | 18.0042 / 18.5764 | 17.7369 / 18.1810 | 17.7200 / 18.1146 | 17.7279/17.7813 · 18.1911/18.2165 |
| 3000 | 18.0555 / 18.6361 | 17.9147 / 18.3356 | 18.0048 / 18.2895 | 17.9120/17.9990 · 18.3090/18.3171 |

曲线：`analysis/figures/{psnr_train_raw,psnr_fixed40_raw,psnr_fixed40_corr,ssim_fixed40_raw,n_gaussians,max_scale}.png`。逐图：`analysis/per_image_join.csv`（含每图 B0、L、Δ）。

### 4.2 逐图胜/负与好/坏视图

3000 步相对 B0（同一身份）：

| 臂 | train ΔPSNR 均值（优于 B0 的图数） | fixed-40 ΔPSNR 均值（优于 B0 的图数） | train ΔSSIM 优于 B0 | fixed-40 ΔSSIM 优于 B0 |
|---|---|---|---|---|
| L | −0.1409（145/394） | −0.3005（10/40） | 212/394 | 10/40 |
| S+L | −0.0507（166/394） | −0.3465（13/40） | 303/394 | 23/40 |
| P+L 原始 | −0.1436（149/394） | −0.3270（12/40） | 218/394 | 12/40 |
| P+L 修正 | −0.0565（178/394） | — | 253/394 | — |
| P+L 插值 | — | −0.3189（12/40） | — | 14/40 |

固定视图集合（以 **B0 自身** 3000 步 fixed-40 定义，身份不随结果更换）：

- B0 fixed-40 worst-5 = ordinal **3, 28, 34, 33, 15**（13.843 / 14.654 / 15.156 / 15.337 / 15.535 dB）。
- worst-5 平均 ΔPSNR：L **+0.0779**、S+L **−0.3354**、P+L 插值 **−0.1137**。
- B0 fixed-40 好视图 top-10 平均 ΔPSNR：L **−0.4654**、S+L **−0.7521**、P+L 插值 **−0.5074**。
- B0 train 好视图 top-10 平均 ΔPSNR：L −0.0440、S+L **+0.3734**、P+L 原始 +0.1904。
- 每臂自身 worst-5：L = 3,28,34,15,0；S+L = 3,34,28,33,15；P+L = 3,28,34,15,33。
  （`analysis/worst5_and_good_views.json`）

即：L 只在最差的 5 张上微升、代价是好视图下降；S+L 在 train 好视图上为正（+0.3734 dB）但在 fixed-40 好视图上下降最多（−0.7521 dB）；P 的 +0.087 dB 是 train 光度残差下降的总差（未分解平移/旋转），未转化为好视图或 worst-5 改善。

### 4.3 拓扑 / 尺度 / alpha 账

| 臂 | N 初始→终点 | 触顶 | clone 父点 | split 父点 | 新增点 | 9 次候选/净增 | 终点 max(s1,s2) | >0.30 m | >0.25 m | p95 / p99 |
|---|---:|---|---:|---:|---:|---|---:|---:|---:|---|
| L | 68,476→178,582 | 否 | 29,434 | 80,672 | +110,106 | 第1次 7,261/7,261 … 第9次 15,092/15,092 | **36.45 m** | 16.65% | 17.97% | 1.60 / 4.43 m |
| S+L | 68,476→**200,000** | **是（第 2700 步，allowed=8）** | 23,897 | 107,627 | +131,524 | 第9次候选 20,368，仅取 8 | **0.2500 m** | **0** | **0** | 0.183 / 0.248 m |
| P+L | 68,476→180,177 | 否 | 29,055 | 82,646 | +111,701 | 同 L 结构 | 33.30 m | 16.49% | 17.81% | 1.60 / 4.42 m |

- 每次事件的候选数、allowed、clone/split、净增、capped：`analysis/topology_ledger.csv` 与各臂 `topology_*.csv`。
- S+L 启动缩放前：42.34%（28,996/68,476）盘 `max>0.30 m`，p99=5.958 m，max=29.367 m；缩放后 max=0.29995 m，>0.30 m=0，>0.25 m=3.42%（这些在 step 1 被硬限压到 0.25）。
- 硬限命中：S+L 全程 **2,145,082 点·步**（≈715/步）。原因是点被压到恰好 0.25 后，scaling Adam 每步仍会把一部分推回 0.25 以上再压回；它是“重复命中”而非 71 万个不同点，已按点·步记录。
- alpha 覆盖：L train α 均值 0.99971、α<0.5 占比 0；S+L train α 均值 0.99786、α<0.5 占比 **5.05e-4**（eval 2.25e-4）；P 与 L 同级。S+L 没有造成大范围空洞，但固定 worst-5 的色块伪影说明局部覆盖方式被改变。
- L 没有触顶（178,582 < 200,000），因此本轮**没有**“触顶后停增”的实际样本；S+L 在 2700 步触顶并只停增点、继续优化 300 步（`capped=true`）。

### 4.4 时间 / 显存（单卡串行）

| 臂 | 循环步 | train 秒 | 其中 FD 秒 | eval 秒 | wall 秒 | PyTorch peak allocated / reserved |
|---|---:|---:|---:|---:|---:|---:|
| L | 3000 | 73.63 | 0 | 18.27 | 93.25 | 509.7 MB / 939.5 MB |
| S+L | 3000 | 48.20 | 0 | 11.04 | 60.61 | 500.0 MB / 1,482.7 MB |
| P+L | 3000 | 453.58 | **319.91（70.5%）** | 29.05 | 484.07 | 684.8 MB / 1,067.5 MB |

（每臂 3000 循环步中实际 GS 参数更新 2991 次，见 §3.1 / §4.3。）

P+L 的有限差分每步均值 **0.1068 s**（12 次前向），共 2,996 次 FD（首相机锚定的 4 次跳过），远超 plan 中“每臂 1–2 min”的估计；已如实登记，但仍只跑获批的 3000 循环步、未补臂、未减步。

**非训练臂 GPU 作业（与三次完整训练分开，避免读作第 4 次训练）**

| 作业 | 循环步 | GS 参数更新 | 说明 |
|---|---:|---:|---|
| B0 重放探针 #1 | 25 | 25 | step0 434 行核对 + 逐步对比 A′（§2.2） |
| B0 重放探针 #2 | 25 | 25 | 同代码噪声地板，用于解释 probe #1 vs A′ 的 ulp 漂移 |
| 失败探针 | 0 | 0 | step0 评测（434 前向）后 `NameError`，未进入训练；不计训练臂 |
| 位姿验证 | 0 | 0 | 4 相机固定地图；每相机 12 方向中心差分 ×2（eps、eps/2）+ 10 步小样本，无 GS 更新 |
| **完整训练 L/SL/PL** | **9,000** | **8,973** | 3 臂 × 3000 循环步 / 每臂 2991 次 GS 更新 |

两次 25 步探针与一次 0 步失败探针只用于路径/噪声核对，位姿验证只用于梯度链路核对；它们不改变任何臂的终点，也不构成未授权补跑。

### 4.5 位姿梯度证据（固定地图小样本）

`PL/pose_validation/pose_validation.json`：4 个 train 相机（train_index 312/100/5/250），地图冻结、无 GS 更新。

| 相机 | \|g\|（eps） | \|g\|（eps/2） | cosine | 符号一致率 | 方向导数 FD vs g·step | 相对误差 | 10 步 Adam 小步 loss |
|---|---:|---:|---:|---:|---:|---:|---|
| 312 | 0.5526 | 1.1007 | 0.9887 | 0.67 | 5.628e-4 vs 5.190e-4 | 8.4% | 0.304939 → 0.304671（降） |
| 100 | 0.8484 | 2.0090 | 0.6028 | 0.67 | 8.515e-5 vs 1.018e-4 | 16.4% | 0.304528 → 0.304087（降） |
| 5 | 0.2009 | 0.1895 | 0.8865 | 1.00 | 1.099e-4 vs 1.010e-4 | 8.8% | 0.200416 → 0.199994（降） |
| 250 | 0.6553 | 0.9525 | 0.9844 | 1.00 | 1.826e-4 vs 1.639e-4 | 11.4% | 0.099127 → 0.098597（降） |

- 4/4 非零梯度、4/4 小步 loss 下降、方向相对误差 8–16%（这是 FD 自洽性检查，不是对真实位姿误差的验证）。
- **诚实限定：旋转分量在 eps=1e-4 rad 时接近 float32 噪声**（eps/2 的梯度范数可差 2×，cosine 最低 0.60，符号一致率 0.67），因此 δθ 的 FD 方向只弱一致、**不能视为已学到的旋转**；平移分量的 FD 噪声较低。
- 先验解析梯度约 **7e-4**，而光度 FD 梯度范数均值约 **0.45**（相差约三个数量级）；**先验实际几乎不约束位姿**，报告不称先验“约束”了位姿。
- `matrix_requires_grad=True` 但 `delta.grad is None`：证明 CUDA backward 无 viewmatrix 通路，训练梯度来自上述测量差分，而非 `requires_grad` 假证据。

### 4.6 δξ 分布与插值来源

- 393 个非锚定 δξ 全部非零；δt 范数 mean **0.936 mm** / median 0.889 mm / p90 1.437 mm / **max 2.210 mm**（uid 206）。
- δθ 范数 mean **0.0494°** / median 0.0473° / p90 0.0775° / **max 0.1183°**（uid 467）。
- **δt>5 cm：0；δθ>2°：0**，无需按 A1-10 降 LR/加先验。
- fixed-40 插值修正量：δt mean 0.812 mm / max 1.827 mm；δθ mean 0.0428° / max 0.0838°。
- 插值区间：40 张中 **39 张为前后 train 线性插值**；**ordinal 0**（t=1732437229.843，早于首 train t=1732437230.447）在区间外，取最近 train（index 0 / uid 1，锚定）→ 修正量为 0。端点与权重见 `PL/pose_interpolation_PL.csv`，逐相机 δξ 见 `analysis/pose_deltas.csv`。
- per-step FD 梯度范数：\|g_t\| mean 0.450 / median 0.386 / max 6.26；\|g_r\| mean 1.009 / median 0.826 / max 23.16（重尾来自弱信号旋转分量）。
- 插值/修正位姿只用于评测；训练中没有 test 图像、没有 test 光度拟合。
- train 修正−原始的 **+0.0870 dB** 是总差，**未分解为平移/旋转贡献**；δθ 的 FD 方向弱一致，因此不能把该增益归因于旋转或平移任一项，也不称“位姿修正有效”。

---

## 5 worst-5 图像复核（实际查看）

交付：`images/fixed_worst5/`（B0 固定 worst-5 的 GT/各臂/差图，320×240 原生 + 4× nearest 无锐化放大 + 跨臂 montage）与 `images/own_worst5/`（每臂自身 worst-5，L 另有 ordinal 0）。差图为 `|render−GT|×4` 截断，文件后缀已标注增益。

实际查看（ordinal 3 / 28 / 34 的 montage 与 4× 放大）：

- **ord003**（人物 + 纸箱 + 棋盘格墙 + 三脚架）：GT 中箱体标签文字、棋盘格、三脚架细杆清晰；B0/L/S+L/P+L 的箱体只剩色块，文字不可辨，棋盘格被抹平，三脚架糊成灰带。L 与 B0 视觉差别很小，L 在高频设备区略多黑色碎点；S+L 更平滑但丢失更多纹理；P+L≈L。
- **ord028**：三脚架、白色棋盘格、地面反光全部模糊；L/S+L/P+L 均在三脚架附近出现黑色碎斑，未恢复细杆。
- **ord034**（运动人物遮挡、桌面杂物）：所有臂都是严重失败帧；S+L 在左侧出现明显绿/红彩色块状伪影（大尺度盘被压小后颜色混合改变），L/P+L 也有较轻色斑。
- 结论：**固定 worst-5 上没有可见的边缘/纹理恢复**；差图能量仍集中在动态人物与高纹理设备上。L 的 +0.078 dB worst-5 平均提升在图像上不可辨；S+L 的 SSIM 提升伴随好视图 PSNR 下降与色斑，不能称“重塑成功”。P+L 的 fixed-40 插值 +0.008 dB 在图像上不可辨，**不能**把它当作地图变锐。

---

## 6 按 §13 A1-9 / A1-10 的判定

| 判据 | 结果 | 登记 |
|---|---|---|
| train ≥20 dB | 最高 18.0048（S+L） | 未达，不登记拟合突破 |
| 原始 fixed-40 ≥21 dB（突破）/≥20 dB | 最高 18.6361（B0） | 未达，不登记原协议突破 |
| 插值 fixed-40 ≥21/20 dB | 最高 18.3171（P+L） | 未达，不登记位姿修正协议突破 |
| fixed-40 相对 B0 >0.446203 dB（旧经验量级） | 全部为负（−0.30…−0.35） | 无正收益 |
| plan 的 3000 次有效 GS 更新 | 每臂 2991 次（9 个 densify 步无 GS 更新） | 未满足，不补跑、不重定义 |
| L 相对 B0 的负结果归因 | 混合 LR 衰减（均值≈2.18e-4，约 B0 的 1/2.6）+ clone/split | 几何解锁假设**未被检验**；不登记否定 |
| S+L 相对 L 预期 +0.5–1 dB | train +0.0902、fixed-40 −0.0460 | 未达；SSIM 观测均值为正（单 seed），PSNR 混合 |
| P+L 相对 L 预期 +1–2 dB | train 修正 +0.0844、fixed-40 插值 −0.0185 | 未达；修正本身 +0.087 dB train / +0.008 dB fixed-40，未分解平移/旋转 |
| 最差图可见边缘/纹理恢复 | 无 | 未达 |
| δt>5 cm / δθ>2° | 0 / 0 | 无失稳 |
| L 触顶 | 未触顶；S+L 2700 步触顶停增 | 已记录 |
| 20/21 dB 三口径分别判定 | train / 原始 fixed-40 / 插值 fixed-40 均未达 20 dB | 三个协议均不突破 |

**边际观测（不作为通过；单 seed、单序列，不作稳健性/显著性/因果结论）：** S+L 相对 B0 的 SSIM 观测均值为 train **+0.0202**、fixed-40 **+0.0043**（PSNR 均为负）；P+L 修正位姿相对原始位姿的 train **+0.0870 dB** 未分解平移/旋转，fixed-40 插值 **+0.0081 dB**。两者都不改变 PSNR 排序（B0 仍最高），且 S+L 伤害 fixed-40 好视图、P+L 的 fixed-40 插值仍低于 B0。L 的这组配置（衰减 xyz LR + clone/split）在本预算下没有跑赢 B0；因 3000 步平均 xyz LR 约为 B0 的 1/2.6，**不能据此对几何解锁机制下结论**。审查给出的逐图区间仅在 iid 假设下描述离散，未建立图像时间相关与跨 seed 随机性，本报告不写“显著/稳定/已证明”。

---

## 7 真实失败、偏差与未完成项

1. **启动失败 1 次（实现缺陷，未消耗训练臂）**：首次运行 `--probe-b0` 时 `_train_arm` 内漏导入 `render`，在 step 0 评测（434 次前向）完成之后、第 1 个训练步之前 `NameError` 退出；未修改任何实验参数，修复后重跑探针。未重跑任何已优化臂。
2. **FD 耗时远超估计**：P+L 的有限差分 319.9 s（占训练 70.5%），每步 12 次前向，单步均值 0.107 s；plan 的“每臂 1–2 min”不成立。按要求未减步、未补臂、未调 eps。
3. **旋转 FD 噪声**：eps=1e-4 rad 时旋转分量接近 float32 噪声，δθ 方向只弱一致（cosine 0.60–0.99）；因此 δθ 的毫米/0.1° 量级结论只能当作本轮预算下的观测，不能外推“位姿不可优化”。
4. **B0 未重训（证据只有 25 步）**：基于 §2 的代码同构 + 25 步重放 + 同代码噪声地板 + step0 434 行逐位一致，判定低风险并复用 A′；**未实测 3000 步同源等价**，未使用第 4 臂。若审查要求 3000 步证据，恢复条件是用第 4 臂在当前源码上跑一次 B0 3000 循环步；本轮未做。
5. **S+L 的 step 0 与 B0 不同**：启动缩放发生在 step 0 评测之前，因此 434 行不一致是设计结果；`L`/`P+L` 的 step 0 仍逐位一致。
6. **未完成/未执行**：无 3000 步 B0 同源重跑；无 seed/序列重复；无 P 增益的平移/旋转分解；无 L 的 LR 与 clone/split 分离实验（按合同不补跑）；ord015/ord033 与 PL_interp 单独面板未逐张核对；renderer 全部差异未无过滤核对。探针/验证步数见 §4.4，不计入训练臂。另按合同不做：无在线运行、无 R0/ROS 重放、无 test RGB 拟合/调参/20 步对齐、无额外 seed/组合臂/扫参、无 CUDA 修改、无 commit/push。
7. **A′ 的固有局限沿用**：深度是精确绑定重建而非原张量；A′ 的 `eval_sec`/`peak_gpu` 未持久化，B0 的墙钟只是下界；A′ 的 step 0 与 Q4 逐图一致已由历史审查确认，本轮未重复审计旧矩阵。
8. **B0 的 3000 步耗时未重新测量**：表中 98.5 s 来自 A′ 的 mtime 下界，不能与新臂的 `wall_sec` 严格横比。
9. **没有造 20/21 dB 的“接近值”**：三臂都没有触发 `≥20/21 dB` 的登记条件，报告不做四舍五入升级。

---

## 8 证据索引（`output/stage_sota/gs_a1/`）

- `inputs/{prepare.json,runtime_source_sha.json}`：checkpoint/manifest/sequence/depth/loss/LR/拓扑/尺度/位姿配置与运行源码哈希；B0 复用文件哈希。
- `b0/probe/{prepare.json,train_log_B0probe.csv,eval_B0probe_step0000.csv,b0_equivalence.json,summary_B0probe.json}`：25 步重放；`b0/probe_repeat/` 同代码噪声地板。
- `L/`、`SL/`、`PL/`：`prepare.json`、`run_summary.json`、`train_log_*.csv`（逐步 loss/LR/点数/尺度/位姿/FD/显存）、`eval_*_step{0000,1000,2000,3000}.csv`（434 行逐图 raw/corr/alpha）、`topology_*.csv`、`per_camera_*.csv`、`summary_*.json`、`final_*.pth`；`PL/pose_PL.pt`、`PL/pose_interpolation_PL.csv`、`PL/pose_validation/pose_validation.json`。
- `analysis/{milestones.csv,milestones.json,deltas_vs_b0.csv,per_image_join.csv,worst5_and_good_views.json,costs.json,points.json,topology_ledger.csv,pose_deltas.csv,pose_summary.json,b0_equivalence_verdict.json}`；`analysis/figures/*.png`。
- `images/fixed_worst5/`（B0 固定 worst-5：`{source}_ord{NNN}_{gt,render,diff_x4,panel_native,panel_up4x_nearest}.png` 与 `montage_ordNNN[_up3x_nearest].png`，source ∈ B0/L/SL/PL/PL_interp）、`images/own_worst5/`（L ordinal 0 等）、`images/render_index.csv`。
- `logs/`：三臂 stdout/stderr、驱动进度、B0 探针、位姿验证、分析日志。
- 本轮未改 `plan.md` / `review.md` / 历史原始产物；未 commit/push。

---

## 9 解释与限制

1. **L 的负结果是“这组配置”的负结果，不是对几何解锁假设的检验**：9 次受控 clone/split 净增 110,106 点，预算从未超 200k，但指定 xyz LR 从 5.57e-4 指数降到 5.57e-5、**3000 步平均约 2.18e-4（B0 的 1/2.6）**，中段落后较多（step1000 train −0.3836 vs B0），末段只收窄到 −0.1409。LR 降低与拓扑增长在本轮不可分离（plan 未要求分离臂），因此**几何解锁机制无独立因果结论**，既不能称已证伪，也不能称有效；“末态 LR 锁死”的物理前提本轮未单独检验。
2. **S+L 的 SSIM 观测均值为正但不足以晋级**：把 42.34% 的大盘（>0.30 m）压到 0.15 m 后，train SSIM **+0.0202**、fixed-40 SSIM **+0.0043**（相对 B0，单 seed），alpha 近全覆盖；但 fixed-40 PSNR −0.3465、好视图 −0.752，且 worst-5 出现色斑。不能把它当作“出生尺度问题已证实”的证据，也不能把 SSIM 观测均值当作质量通过或稳健结论。
3. **P+L 的位姿梯度链路已打通且可复核，但增益未分解**：固定地图小样本 4/4 非零、4/4 小步下降、方向相对误差 8–16%；矩阵有 `requires_grad` 但 `delta.grad=None` 的对照证明只用了测量差分。train 修正相对原始的 **+0.0870 dB 未分解平移/旋转**；旋转 FD 仅弱一致（cosine 最低 0.60）、δθ 方向不可解释；先验解析梯度约 7e-4 对光度 FD 均值约 0.45，**先验实际几乎不起作用**。当前位姿更新幅度为毫米/0.1°；每相机约7.6次访问、LR=1e-4及旋转差分噪声均可能限制优化，贡献尚未分离，不能据此判断位姿已收敛或没有可用信息。任何“位姿修正能带来 +1–2 dB”或“修正有效”的说法在本轮**未被支持**。
4. **test 修正增益不等于地图变锐**：P 的 fixed-40 插值 +0.0081 dB 远小于 B0–L 的 0.30 dB 差距，且图像不可辨；报告不把它写成“地图单独变锐”。原始/插值两口径分列，末段 98 仅诊断。
5. **单 seed、单序列、单场景/前 140 s**：不构成稳健性证明；跨轮热/负载未控制；B0 与本轮不是同一时刻运行，墙钟不可严格横比。
6. **深度与 A′ 同源限制**：重建深度支持与 cloud 身份已由 A′ 175/175 验证，但不是原逐像素张量；本轮所有 loss 结论继承该限定。
7. **L 的 36 m 大盘尾**：L 没有尺度约束，终点 max(s1,s2)=36.45 m、>0.30 m 占 16.65%（约 2.97 万点），初始S4 checkpoint已有42.34%的盘>0.30m。缺乏逐点谱系，终点比例不能确定来自初始化、优化增长还是clone/split，也不能单独解释PSNR变化。

---

## 10 停止

本轮按 §13 完成 A1-0…A1-12 的实现与实测：B0 复用、L、S+L、P+L 各 **3000 循环步（每臂 2991 次 GS 参数更新；9 个 densify 步未更新 GS）**，三口径与末段 98、逐图、曲线、拓扑/尺度/位姿账、worst-5 原始图与放大图均已交付。plan 原要求的 3000 次有效 GS 更新未满足，已如实登记且不补跑；主结论仍是 **train / 原始 fixed-40 / 插值 fixed-40 均无 20/21 dB 突破，worst-5 无可见纹理/边缘恢复，不推广 S+L / P+L 配置**。**不启动 GS-A2，不做在线运行，不追加 seed/组合/扫参，不重跑任何已优化臂**。Haiku独审与独审后文档修正已完成；Planner据实验与Gemini猜想编写下一轮计划，GS-A2等待用户审批。

**修订记录：** 独审后文档修正（按 `docs/stage_sota/gs_a1_review.md` 与 Planner 裁定），只改表述与预算/未测项登记，**不改任何原始读数、逐图数据、checkpoint 或原终点**。
