# 下一轮诊断与系统升级方案草案（`SEED-OXF-R1` / `BACKEND-ZERO-R1` 后置纯 CPU 审计）

- **文档性质**：**纯 CPU 只读诊断与工程方案草案（待用户审批拍板，未开启正式 step card）**
- **硬性边界声明**：本诊断全程在 `CUDA_VISIBLE_DEVICES=""` 下仅使用 `NumPy + PIL + stdlib` 完成，**零 GPU 0 占用、零核心 SLAM 源码改动、零总账本修改、零外部冻结仓触碰**。
- **依据产物**：
  - [seed_oxf_r1_report.md](seed_oxf_r1_report.md) · [backend_zero_r1_report.md](backend_zero_r1_report.md) · [diag_ceiling_r1_report.md](diag_ceiling_r1_report.md) · [front_zero_r2_report.md](front_zero_r2_report.md)
  - 原始产物：`output/graduation/seed_oxf_r1/`（6 臂）与 `output/graduation/backend_zero_r1/`（12 臂）
  - 可复现纯 CPU 审计脚本与 JSON 产物：[verify_errata.py](../../scripts/audit_reconcile_20261209/verify_errata.py) · [audit_reconcile_20261209.json](../../research/evidence/audit_reconcile_20261209.json)（并见独立审计勘误 [audit_reconcile_20261209_errata.md](audit_reconcile_20261209_errata.md)；历史初版曾暂存外部 `d49f9ba1` scratch 目录）
  - 工程红线遵循：[code_health.md](../../research/code_health.md)（`train_slam.py=7544`、`training()=3059` 不净增，新 flag 必须带 `[ID, experimental]` 标签且默认关闭）
  - 本文方案已先经过一轮独立 Codex 只读架构审查并吸收全部修正意见。

---

## 一、诊断结论 1：画质为何卡在 ~17 dB，以及 `BDG` 为何在静态 Oxford 与动态 D02 上退让？

### 1.1 Oxford `raw_virtual`（`21.080 dB`）与官方 `all128`（`17.476 dB`）约 `3.60 dB` 落差的定量拆解

基于 [manifest_official_cam0_128.json](../../output/cross_dataset/oxford_spires/eval/o2/manifest_official_cam0_128.json) 与同域 `raw_virtual/*.npz` 的 **`n=127`** 精确配对样本（`in=23, out=104`），纯 CPU 像素级分解结论如下（注：**均方误差降幅 `%` 与独立拆分评测才可严谨归因，dB 差值本身非线性，不可直接相加当作方差占比**）：

1. **首要因素（核心解释）：固定 ISP 色彩域 + 亮度/白平衡偏移，而非视角缺失或网络不收敛**
   - **真值域本身存在显著系统偏移**：`raw_virtual` 全集 RGB 均值为 `[0.3006, 0.3570, 0.2429]`，而官方 processed 图像为 `[0.3840, 0.3772, 0.3987]`（蓝色通道系统性高 `+0.1558`）。两套真值彼此直接对比的 `PSNR(raw_gt, off_gt)` 仅 `18.029 dB`（在 `out104` 上为 `18.215 dB`）；需注意这反映的是**色彩域与几何重投影错配程度**，并不是渲染结果对官方真值的绝对数学上限。
   - **仅作诊断分解的域变换验证（`in23` 为 `DEC-014` 主测试集，不可作主表无偏评测；此处仅用 `in23` 真值拟合线性变换并在互不相交的 `out104` 渲染图上作诊断分解，3 种子均值）**：
     - 基准未校正（`oxf_b0`, `out104`）：`17.589 dB`（`MSE=0.0182`）
     - `+ in23` 拟合**全局标量仿射**（亮度增益+偏置）：`20.176 dB`（`+2.587 dB`，**MSE 降低 `44.5%`**）
     - `+ in23` 拟合**全局分通道仿射**（含白平衡通道增益/偏置）：`21.543 dB`（`+3.954 dB`，**MSE 降低 `58.1%`**）
     - `+ in23` 拟合**全局 3×3 CCM + 偏置**：`21.730 dB`（`+4.141 dB`，**MSE 降低 `59.9%`**）
     - 同理在 `oxf_bdg` 上，`out104` 由 `17.392 dB` 升至 `19.822 / 20.995 / 21.134 dB`（MSE 分别降低 `42.4% / 54.7% / 56.2%`）。
   - **逐帧自动曝光波动仅占次要残差**：在已做域对齐之外，对每张图单独拟合仿射 Oracle 上限：相对官方仅再抬升 `+0.21–0.29 dB`（`21.593 -> 21.886 dB`）；在**同一 `raw_virtual` 域内**（消除 ISP 色彩域差后），`oxf_b0` 全 127 帧 `PSNR = 21.080 dB`，逐帧标量/分通道仿射 Oracle 也仅额外提升 `+0.352 / +0.413 dB`（至 `21.432 / 21.493 dB`）。这证明 Oxford 掉到 `~17.47 dB` 主要是**全局 ISP 色彩域/色调映射与亮度偏置**，其次才是轻微的逐帧曝光起伏。

2. **次要但可观的因素（`raw_virtual` 约 `1.0–1.5 px` 几何错位，非 `+0.5 px` 像素中心约定）**：
   - 经 [audit_reconcile_20261209_errata.md](audit_reconcile_20261209_errata.md) 与 [verify_errata.py](../../scripts/audit_reconcile_20261209/verify_errata.py) 完整 2D 平移网格（`dx ∈ [-1.0, +2.0], dy ∈ [-1.5, +2.0]`，步长 `0.5`，边缘填充双线性重采样，逐帧 PSNR 均值）复核，原初稿仅引用的 `(0, +0.5)` 并不代表像素中心约定差：
     - `raw_ccm -> official_gt`：`(0, 0) = 24.369 dB` → `(0, -0.5) = 28.007 dB` → 区间内峰值落在纯垂直整像素 **`(0.0, -1.0) = 30.254 dB`**（`dx = 0.0`）；
     - `oxf_b0_s1 -> raw_virtual`：`(0, 0) = 21.071 dB` → `(0, +0.5) = 21.830 dB` → `(0, +1.0) = 22.039 dB` → `(+0.5, +1.5) = 22.844 dB` → `(+1.0, +1.5) = 23.042 dB` → 区间内峰值 **`(+1.5, +1.5) = 23.089 dB`**（`+2.0` 侧回落）；
     - `oxf_b0_s1 -> official_gt`：`(0, 0) = 17.465 dB` → `(+0.5, 0) = 17.708 dB` → `(+1.0, 0) = 17.777 dB` → 区间内峰值 **`(+1.5, 0.0) = 17.820 dB`**（`dy = 0.0`）。
   - 这表明渲染图与官方 GT 之间并无 `(+0.5, +0.5)` 约定差，而是 `raw_virtual` 自身相对官方 GT 与渲染图存在约 `1.0–1.5 px` 的垂直及水平几何偏移（因此 `raw_virtual` 只可作辅助参照，不可直接归咎于 `projection.py` 的 `+0.5 px` 约定）。

3. **白背景 / 天空与背景主体分离诊断**
   - 用**固定真值推导掩膜**（不随预测变化）：官方 GT 天空高亮区（`min(RGB) > 0.90`，占 `12.08%` 面积）在 `oxf_b0` 上仅占官方 MSE 的 **`5.97%`**（非天空主体 `17.020 dB`）；在 `raw_virtual` 固定 GT 天空区（`min > 0.85`，`11.54%` 面积）仅占 `6.55%` MSE。
   - 用**预测高亮白背景审计**（`min(pred) > 0.96`，`11.98%` 面积，注意该掩膜随臂微变且含极少亮前景）：与更暗的 `raw_virtual` 真值比，预测纯白高透区占了 `34.13%` 的 SSE（`15.97 dB`），而 **`raw_virtual` 非白背景建筑/地面主体已达 `21.97 dB`**（`oxf_b0_s1` 为 `22.02 dB`）。换言之，场景建筑本体在同域低分辨率下已经接近 `22 dB`，被白背景天空过曝差与 ISP 域差压低至官方 `17.47 dB`。

4. **排除“测试视角缺乏训练覆盖”作为主因**
   - 基于 `oxf_b0_s1` 248 个已准入训练帧外参与官方 128 视角位姿统计：`in23` 距最近训练帧距离中位数 `0.412 m`（P90 `0.690 m`，夹角中位 `2.8°`）；`out105` 为 `0.384 m`（P90 `0.769 m`，夹角中位 `2.8°`），反而略近；说明 `~17.5 dB` 并非 `out105` 视角脱离训练轨迹导致（仍不排除远距/遮挡/视角依赖效应）。

5. **附：`D02` 同样卡在 `~17 dB`（`16.73–16.99 dB`）的三重瓶颈对照**
   - 根据 [diag_ceiling_r1_report.md](diag_ceiling_r1_report.md) 与本次纯 CPU 审计：① 评测含未遮罩移动行人真值（`12.98%` 面积贡献 `35%–37%` 全图 SSE，拉低整图 ~`1.3–1.7 dB`，静态框外已有 `18.38–18.51 dB`）；② 输入端被 [camera_pinhole_m3dgr.yaml](file:///home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/camera_pinhole_m3dgr.yaml#L4) 及 [derive_fzero_bag.py](../../scripts/backend_zero_r1/derive_fzero_bag.py#L176-L184) 强制降采样至 `320×240`；③ `fixed40` GT 亮度（luma `0..1`）实测均值 `0.4940`、`std=0.0339`、`min=0.4228`、`max=0.5676`（**极差 `0.1447`**, 对应未导出 `inv_expo_time` 的自动曝光漂移）。

---

### 1.2 `SEED-OXF-R1`（`BDG − B0`: `-0.178 dB` 官方 / `+0.039 m` TLS chamfer）与 `BACKEND-ZERO-R1`（`D02`: `-0.146 dB`）的直接归因

通过交叉比对 `prune_log.csv`、`loss_log.csv`、`forgetting_per_frame.csv`、`sched_b2_leave_snapshots.jsonl`、`admitted_depth/*.npz`、`geometry_metrics.json`、`iteration_5000/point_cloud.ply` 与 `train_console.log`，`BDG` 在静态 Oxford 上全指标退让及在 `D02` 上全图小幅退让的直接证据链如下（**注意：多因子同时存在于 `BDG` 臂中，各因素对最终 dB/cm 的独立贡献仍需第 2 节单因子消融最终确认，此处严格区分“实测现象”与“机理推断”**）：

| 观测维度（3 种子均值） | `oxf_b0` | `oxf_bdg` | 差异 / 指向机制 | 代码落点 |
|---|---:|---:|---|---|
| 官方 `all128 PSNR` / 同域 `raw_virt` | `17.467 / 21.080` | `17.288 / 20.325` | `-0.178 / -0.755 dB` | [seed_oxf_r1_report.md](seed_oxf_r1_report.md) |
| `360 s` TLS `acc` 中位 / 均值 / `chamfer` | `0.090 / 0.192 / 0.470 m` | `0.133 / 0.238 / 0.509 m` | 中位偏 **`+4.3 cm`** (`+47.6%`) | [geometry_metrics.json](../../output/graduation/seed_oxf_r1/oxf_b0_s1/eval_seed_oxf_r1/tls_360s/geometry_metrics.json) |
| 已准入视角渲染深度差 `med(d_bdg − d_b0)` | 基准 | **全 4 个时间分位均偏浅** | `Q1..Q4`: **`-7.6 / -7.4 / -12.2 / -12.7 cm`** | `admitted_depth/*.npz` |
| `it=4480` 前高斯膨胀 `N` & `op_p50` | `514,347` / `0.447` | `566,457` / `0.657` | `BDG` 高出 `+10.1%`（`s1` 达 `+13.3%`）且更不透明 | `model/prune_log.csv` |
| `it=4800` 重置后撞上限零增密周期 | `0` 次 | `s1/s3` `@5040`, `s2` `@4760,5040,5600` | `+cl=0, +sp=0`，单轮剪去 `146,752`（`B0` `121,303`） | [dens_slam_adapter.py](../../utils/dens_slam_adapter.py#L460-L541), [gaussian_model.py](../../scene/gaussian_model.py#L663-L673) |
| `lidar_depth_loss` / `normal_loss` | `0.0000` / `0.0000` | `0.0000` / `0.0000` | **几何监督实际全关**（`83` 次 `bind failed` + `7000 > 5862` 步） | [scene/__init__.py](../../scene/__init__.py#L829-L890), [train_slam.py](../../train_slam.py#L5599) |
| `[EXTEND]` 持锁耗时 & 迭代速率 | `26.69 s` (`8.07 ms`) / `5817` 步 | `33.29 s` (`10.16 ms`) / `5547` 步 | 持地图写锁多耗 `+6.60 s`；少跑 **`-270` 步** | [dens_slam_adapter.py](../../utils/dens_slam_adapter.py#L604) |
| `robust_mask_ratio` & `is_w_min` | `1.0000` / `1.000` | `0.8916` / `0.617` | 静态纹理被压权（`dyn_ratio=4.21%`, `soft_floor=0.25`） | [train_slam.py](../../train_slam.py#L758-L803), [cred_slam_adapter.py](../../utils/cred_slam_adapter.py#L543-L548) |
| 离窗瞬时画质 `leave_PSNR`（Oxford） | `25.532 dB` | `24.176 dB` | **`-1.356 dB`**（`s1` Q1..Q4 `-1.18..-1.53 dB`） | `forgetting_per_frame.csv` |
| 离窗瞬时画质 `leave_PSNR`（`D02 F_zero`） | `19.175 dB` | `18.114 dB` | **`-1.061 dB`**（`u_leave min: 20.3 -> 7.3`） | `backend_zero_r1/*/forgetting_per_frame.csv` |

**四大直接根因归纳（含与 `D02` 的统一关联）**：

1. **核心几何退让链路（Module G 过分裂 + 上限锁死 + 零深度/零法向放大）**：
   - `BDG` 启用 `--dens_g2_e_tol_m 0.035 --dens_g2_split_grad_ratio 0.5`（[dens_adaptive.py](../../utils/dens_adaptive.py#L206-L217)），即使视觉梯度仅达阈值一半，只要满足 `e_geom > 0.035` 或高各向异性即触发提前分裂；同时前期点云初始化与 `it=4480` 密化使不透明度中位数推高至 `0.657`（`B0` `0.447`）。
   - 然而，Oxford 上既没有激光雷达深度损失（[CausalReplayBridge](../../utils/causal_replay.py#L46) 未实现 `get_lidar_depth_with_metadata`，且抽检 `OX_REPLAY` 首/中/末帧 NPZ 均不含 `lidar_depth`，导致 [CameraProvider](../../scene/__init__.py#L829-L890) 捕获异常使 `lidar_depth_loss = 0.0`），也没有法向一致性损失（`--lambda_normal_from_iter 7000` 高于终态步数 `5547`，[train_slam.py](../../train_slam.py#L5599) 未触发），过拟合近景浮尘缺乏平面法向与深度锚定，实测已准入相机全时段渲染深度较 `B0` 稳定**偏浅 `7–13 cm`**（直接对应 `TLS` 中位精度由 `9.0 cm` 退化至 `13.3 cm`）。
   - 到 `it=4800` 执行全局 `opacity_reset_value=0.1` 后，`BDG` 撞上配对等规模上限 `--dens_g2_max_gaussians`（[dens_slam_adapter.py](../../utils/dens_slam_adapter.py#L460-L541)），`it=5040` 被彻底切断 clone/split（`+cl=0, +sp=0`）并被剪除 `~14.7 万` 个低不透明度面元，使后半程（尤其是 `s2` 在 `4760/5040/5600` 连续 3 个周期）无法在新曝光户外区域补充细面元，终态 `N` 反而比 `B0` 少 `-8.0%`。
2. **吞吐与持锁开销（CPU 光流 + 持锁 CPU KNN）**：
   - 静态场景无需光流时，`BDG` 仍对全帧跑 `fast_dis`（均值 `10.4–11.2 ms/帧`, `P95=15.07 ms`），且在 `extend_xyz` 持写锁期内每次再做纯 CPU KNN 曲率估计（[dens_slam_adapter.py](../../utils/dens_slam_adapter.py#L604)），把 `[EXTEND]` 持锁总耗时从 `26.69 s` 推高到 `33.29 s`（`+6.60 s`），叠加其它开销使平均每步由 `71.09 ms` 升至 `74.83 ms`，`360 s` 内少完成 `-270` 步更新。
3. **静态纹理被 `CRED-D2` 误降权**：
   - 在无动态前景的静态 Oxford 上，视差/重投影轻微不准使 `4.21%` 像素被判为动态，全图有效 L1 权重 `robust_mask_ratio` 降至 `0.8916`（高频墙砖/树枝边缘更易受软权重 `0.25` 压抑）。
4. **跨数据集统一的“离窗欠收敛”现象（与 `BACKEND-ZERO-R1` `D02` 同源假说）**：
   - 在 **Oxford** 与 **`D02` (`F_zero`)** 两个截然不同的数据集上，`BDG` 均表现为**抗遗忘差值 $\Delta_{\mathrm{forget}}$ 极佳，但帧离开滑动窗口瞬间的绝对 `leave_PSNR` 大幅落后 `B0`**：
     - Oxford `BDG`: `leave_PSNR = 24.176` vs `B0 25.532 dB`（**`-1.356 dB`**），尽管后期重放多（`zero_replay 8.95%` vs `54.94%`），终态仍 `22.575 < 23.987 dB`；
     - `D02 F_zero+BDG`: `leave_PSNR = 18.114` vs `F_zero+B0 19.175 dB`（**`-1.061 dB`**），`u_leave` 最差 10% 与最小值分别跌至 `19.8 / 7.3` 次（`B0` 为 `21.3 / 20.3` 次）。
   - 同时拆解 `D02 F_zero` `fixed40` 静态帧 vs 含行人帧可见：在 **20 帧纯静态无行人帧**上，`F_zero+BDG` 已以 **`18.426 dB`** 反超 `F_zero+B0`（`18.328 dB`, **`+0.098 dB`**）；全图 `-0.146 dB` 主要集中在 **20 帧含行人帧**（其中框内 `inside_box -0.424 dB` 属于良性去行人鬼影，但框外 `outside_box` 也偏低 `-0.357 dB`，与 `leave_PSNR -1.061 dB`、`robust_mask_ratio=0.759`、以及 `is_w_min=0.437` 下的有效学习率缩水方向一致；最终由哪几个超参主导需单因子消融证实）。

---

## 二、诊断结论 2：如何利用 ~3.5 GiB 显存红利推高渲染与几何？（技术可行性、预算与低侵入落点）

`SEED-OXF-R1` 在 `expandable_segments:True` 下训练态 `torch_reserved` 仅 `1.86–2.06 GiB`、`PID_VRAM` 峰值仅 `2.07–2.27 GiB`（距离 `6,144 MiB` 上限尚余约 `3.8–4.0 GiB` 进程级余量）。但采纳独立架构复核的关键警告：**严禁把 3 条改动打成一个大包一次性上 GPU**——同时改变输入分辨率、光度监督、高斯上限、调度概率与动态门控，会导致成败无法归因，且 `640×480` 下真正的硬约束很可能是**360 s 实时吞吐与写锁队列丢帧**而非静态峰值显存。

下面按低侵入原则（独立模块 + 薄钩子，绝不污染 `training()`）评估三条路线：

### 2.1 路线 (a)：原生 `640×480` 输入流 + 高质量静态点云 + Oxford 因果深度/法向激活

1. **数据集输入现状核实（关键纠正）**：
   - **`M3DGR` (`D01/D02/D03`)**：`FAST-LIVO2` 原始相机即为 `640×480`（[config/pinhole_m3dgr.yaml](../../config/pinhole_m3dgr.yaml#L2-L7)）。此前是 [derive_fzero_bag.py](../../scripts/backend_zero_r1/derive_fzero_bag.py#L176-L184) 人为用 `cv2.resize(..., (320, 240))` 降采样的。去掉该降采样即可还原真原生 `640×480`；但**必须确保派生包保持与 `320×240` 完全一致的 `F_zero` 轨迹位姿、关键帧索引和时间戳**（仅升采样被后端消费的图像消息），避免改变前端状态而混淆归因。点云端同时把 `handleVIO/handleLIO` 已过门禁的静态着色点云输入后端，并适当调细体素去重网格以匹配 `640×480` 像素密度。
   - **`Oxford_keble_04`**：**纯 CPU 抽检已确认 `OX_REPLAY` 全部 `6,725` 个回放 NPZ 的 `image` 形状均为 `(240, 320, 3)`（`has_lidar_depth=False`）！** 因此绝不能仅把 `--calib_yaml` 换成 [config/pinhole_oxford.yaml](../../config/pinhole_oxford.yaml#L6-L12)（否则会内参/图像尺寸严重错配）。若在 Oxford 启用原生 `640×480`，必须从 `1440×1080` 原始鱼眼流重制并重新校验哈希/split/因果时间戳的 `640×480` replay 包。**因此建议 Oxford 先在现成 `320×240` 上把深度/法向/BDG 消融跑通，再决定是否重制 `640×480` replay。**
2. **Oxford 因果深度监督与法向一致性补齐（最高几何 ROI、零分辨率改造前置条件）**：
   - **代码落点**：在 [utils/causal_replay.py](../../utils/causal_replay.py#L46)（外加独立投影小函数，零改 `train_slam.py` 主逻辑）实现 `CausalReplayBridge.get_lidar_depth_with_metadata(cam_ts, pose_w2c, K, width, height, max_dt=..., return_evidence=True)`，使其契合 [CameraProvider](../../scene/__init__.py#L829-L890) 接口。
   - **严格因果约束**：只允许查询 `replay` 中 **`cloud_ts <= cam_ts`** 且已被因果调度器释放的点云（诚实声明 `OX_REPLAY` 未记录严格到包次序，以 `source_ts` 因果窗为准），经外参 `T_lidar_camera` 与 z-buffer 遮挡消隐投影为稀疏深度图；并在 `320×240` 上与 `--lambda_normal_from_iter 2500 --lambda_normal 0.05` **分开做单因子消融**（注意需确认在动态掩膜关闭或极低时 `normal_loss` 不被屏蔽，[train_slam.py](../../train_slam.py#L5599)）。
3. **显存与吞吐估算（必须标注为“估算”，须先做单臂试飞实测）**：
   - `640×480` 使像素数放大 **`4×`**（`76.8k -> 307.2k`）。前向/反向帧缓存、SSIM 中间特征与按可见 tile 膨胀的栅格化临时缓存会线性或超线性增长；32 帧滑窗 RGB CPU/GPU 张量由 `~28 MiB` 增至 `~110 MiB`；在 Oxford 增密到高密度地图时，优化器状态与高斯参数同步增长。
   - **预估区间（非实测承诺）**：`D02` (`140 s`, ~`250k–350k` 高斯) 峰值 `PID_VRAM` 约 `2.1–2.8 GiB`、吞吐 `14–18 iter/s`；`Oxford` (`360 s`, 若放开至 ~`700k–900k` 高斯) 峰值 `PID_VRAM` 约 `3.8–4.8 GiB`（densify 瞬时峰值可能更高）、吞吐降至 `7–11 iter/s`。**停机门禁**：先跑单臂 360 s / 140 s 资源试飞，若出现 `PID_VRAM > 5,400 MiB`、`exceeds_4608_diag = True` 或因吞吐跌破 `10 iter/s` 导致总有效步数缩水反伤 PSNR，立即止损并回退目标分辨率或减小滑窗/高斯预算。

### 2.2 路线 (b)：轻量逐帧曝光/外观仿射补偿（顺位延后至契约与几何消融完成）

1. **数学定义与独立代码落点**：
   - 新建独立轻量模块 `utils/exposure_affine.py`（≤120 行），在 [train_slam.py](../../train_slam.py#L748) `_compute_weighted_rgb_loss` 前薄挂 3–5 行调用；每个已准入训练关键帧 $k$ 维护 6 个可微偏置标量 $(\Delta a_{k,c}, b_{k,c})_{c\in\{R,G,B\}}$（或先标量 2 参数 $(\Delta a_k, b_k)$），变换为 $I_{\mathrm{corr}} = \mathrm{clamp}(\exp(\Delta a_k)\cdot I_{\mathrm{pred}} + b_k, 0, 1)$。
   - **规范定标与正则约束**：恒等初值严格为 $(\Delta a_k=0, b_k=0)$，强制零均值正则与边界约束（如 $|\Delta a_k|\le 0.35, |b_k|\le 0.15$，加上 $\lambda_{\mathrm{exp}}\sum_k(\Delta a_k^2 + b_k^2)$ 与群零均值锚定），防止整图亮度整体漂移或把几何欠拟合吸收成全局偏色。
2. **严格零数据泄漏的评测协议（论文公平性红线）**：
   - **主表评测（100% 零测试图像接触）**：① **恒等基线** $(\Delta a=0, b=0)$ 验证几何反照率（albedo）本身未漂移；② **严格因果过去帧外推**——对测试帧 $t_{\mathrm{test}}$，仅用已准入且 $t_{\mathrm{train}} \le t_{\mathrm{test}}$ 的最近过去训练帧插值/最近邻参数 $(\Delta a, b)$ 做变换，完全不触碰任何测试图像像素（可在线真实部署）。
   - **Oracle 诊断副表（如使用必须加粗标注）**：左半图拟合 $(\Delta a, b)$ / 右半图算 PSNR、或全图拟合仿射，本质上使用了测试真值像素信息，**绝不可用于主表宣称客观胜出**，仅作“去除曝光波动后的结构一致性上界”。
   - **与 Oxford ISP 域差严格区分**：Oxford 的 `raw_virtual -> official` 域差是**全局固定 ISP 变换**，应使用外部独立标定集或从训练侧划出的标定子集拟合一次后冻结评测（严禁消耗 `DEC-014` 主测试集 `in23`），同时保留原始官方主口径 `in23` 未变换指标，**不与逐帧自动曝光混为一谈**。

### 2.3 路线 (c)：场景动态度自适应门控 + Module B/G 静态解耦（拆分为独立单因子消融）

1. **为什么必须重设计门控安全哨兵（吸收 Codex 安全修正）**：
   - **禁止无哨兵的 `1/8` 跳帧降频还宣称“1 帧唤醒”**：如果 `DIS` 光流本身每 8 帧才算 1 次，突发进入视野的行人最多可能滞后 7 帧才被发现。
   - **安全方案（轻量每帧哨兵 + 滞回状态机）**：在 [utils/cred_slam_adapter.py](../../utils/cred_slam_adapter.py#L396) `process_keyframe` 内，复用已有的纯 CPU 函数 [compute_ego_warp_photo_l1](../../utils/cred_dynamic.py#L320)（仅单次 SE(3) 单应/重投影 `cv2.remap` + `absdiff`，实测开销 `< 1 ms/帧`）作为**每帧不间断哨兵**，计算高残差像素占比 `sentry_dyn_ratio` 与置信度/位姿时间差有效性；仅当连续 $K=8$ 帧 `fast_dis` `dyn_ratio < 0.05` 且哨兵未报警且深度/位姿健康时进入“静态轻巡航”（降频 `fast_dis` 至 `1/4–1/8` 校验），一旦每帧哨兵出现突变或队列异常，**当帧立即触发全量 `fast_dis` 并重置冷却计数**。
   - **验证义务**：除静态 Oxford 外，**必须在动态突发序列（如 `D01/D02` 行人刚入画/遮挡解除窗口）实测漏检延时与静态误杀率**。
2. **拆开 B / G 静态超参与初始化加速的耦合（避免“打包混改”）**：
   - **B 调度均衡化消融**：将 `sched_b2_anchor_slots` 由 `24/32` 下调至 `12/32`（将高保新窗口旋转槽位由 8 扩至 20），`p_replay_base` 由 `0.35` 微调至 `0.25`，先看是否直接消除 `leave_PSNR` `-1.06 ~ -1.36 dB` 欠收敛且维持 `Δ_forget <= 0.3 dB`；同时单独测试 `w_is` 下限（注意提高 `w_is_min` 会改变重要性采样去偏估计器方差-偏差权衡，需明示）。
   - **G 静态上限与参数解耦**：明确区分**科学公平对照**（与 `B0` 等终态 `N` 约束下对比参数 `e_tol_m: 0.035 -> 0.06`、`split_grad_ratio: 0.5 -> 0.85` 能否反超 `B0`）与**工程显存释放**（在低动态巡航时把 `--dens_g2_max_gaussians` 从人工配对上限释放到实测安全上限）。
   - **G 持锁耗时消除**：将 `adapt_extend_init_scales` 的 CPU KNN（[dens_slam_adapter.py](../../utils/dens_slam_adapter.py#L604)）改为 `gated_densify` 透传 `distCUDA2` **或**把 KNN 移至写锁外异步预计算，诚实注明跳过 PCA 会改变 `_surfel_kappa` 信号而非等价纯加速，需单独对照验证。

---

## 三、诊断结论 3：“渲染质量 ↔ 定位精度正相关”双向耦合直接定量实验设计

### 3.1 正向耦合（定位精度 $\to$ 渲染与几何质量）

- **实验控制**：固定同一套升级后 2DGS 后端（相同随机种子 `seed=1,2,3`、相同帧率、相同总时长与显存上限），仅替换前端输入轨迹/点云流：
  - **`M3DGR D01 & D02`**（4 档自然定位质量梯度，直接复用 [front_zero_r2_report.md](front_zero_r2_report.md) 已验前端链）：
    1. `A_raw`（未去动态，`D01/D02` 交叉杆臂 `ATE = 1.534 / 1.334 cm`）
    2. `F0`（含 `25 ms` 锯齿与 `30.2 ms` sync 差；未校准时钟交叉杆臂 `ATE = 5.410–6.277 cm`，经对称时移校准 `dt = -0.125 / -0.145 s` 后为 **`0.838–1.478 cm`**，见 [audit_reconcile_20261209_errata.md](audit_reconcile_20261209_errata.md)）
    3. `E_fullres_th150`（局部优化前端，`ATE = 0.912 / 1.055 cm`）
    4. `F_zero`（`R2_gs_relaxed` 零语义门控 + 精确 `0 ns` 同步，交叉杆臂 `ATE = 0.601 / 0.598 cm`；后端同构时移 `+0.100 s / +0.110 s` 对齐后 **`0.665 / 0.596 cm`**）
  - **`Oxford_keble_04`（静态几何正相关受控扫描）**：在冻结 `OX_REPLAY` 上对输入位姿施加 4 档可控平移/旋转漂移或抖动噪声（`0 mm / 5 mm / 15 mm / 30 mm` 级别），定量给出 `输入 ATE/RPE` vs **`360 s Leica TLS chamfer / F1@0.05` 与 `raw_virtual / 域对齐 PSNR`** 的单调相关曲线与 Pearson/Spearman 相关系数。

### 3.2 反向耦合（地图渲染与几何质量 $\to$ 前端定位精度）

1. **核心现实校准（避免在无余量序列上硬凑毫厘差）**：
   - 在 [front_zero_r2_report.md](front_zero_r2_report.md) 实测中，`D01/D02` 在交叉杆臂口径下，`R2_z1_fix`（无地图先验）已达 `0.5986 / 0.5985 cm`，纯静态最优参考 `B_lio` 也仅 `0.5556 / 0.5625 cm`，**两者之间仅剩约 `0.04 cm` 余量**（极易被时间戳、杆臂标定和线程随机性噪声淹没）。因此 `D01/D02` 应作为**动态安全/防反噬（如含鬼影地图是否导致误剔静物拉坏 ATE）护栏**，而非反向大幅提精度的主战场。
   - **真正的反向耦合高杠杆主战场是 `Dynamic03 (D03)`**：其既有无地图底座 `R1_Z1` / `A_raw` 原始 `ATE` 高达 `17.45–17.53 cm`（且 `D03` 尚未运行含 `ERRATA-Z1..Z3` 修复的 `R2_z1_fix` 对照）。但经 [audit_reconcile_20261209_errata.md](audit_reconcile_20261209_errata.md) 溯源确认，原有 `R2_gs_relaxed` 在 `Dynamic03`（LiDAR 候选查询点 `c_α >= 0.65` 命中率仅 `0.66%`、`1626/5666` 帧后连续 `71.28%` 行程全 `0`）与 `Oxford`（`120,896` 处 **`0.00%`**）失效的背后，同时存在关键工程缺陷与预算限制：除 `120k / 8 steps / 无密化` 外，[causal_2dgs_server.py](../../scripts/front_zero_r2/causal_2dgs_server.py#L76) 将全部扩展高斯设 `opacity=0.40` 从而在 `>120k` 时极易触发 `kthvalue` 平局跳过裁剪死锁（`~mask < 500`）且终点超出预算（`121,441 / 120,896`），并传入 `normals=0`（水平盘面侧看），加之 `D03`/`Oxford` 缺少纯 CPU `R2_z1_fix` 对照与 `ERRATA-R2-1` 未修。
2. **关键接口边界与两阶段实验设计**：
   - **接口现实**：[causal_2dgs_server.py](../../scripts/front_zero_r2/causal_2dgs_server.py#L104-L298) 维护一套独立的轻量在线 2DGS 实例（按 `profile` 渲染 `depth, alpha` 给 `FAST-LIVO2` 查询），**并不自动继承 `train_slam.py` 的升级参数**。因此**必须先修复 `opacity=0.40` 平局裁剪死锁风险、`normals=0` 水平盘面退化、`ERRATA-R2-1` UB，并补齐 `D03`/`Oxford` 的无地图 `R2_z1_fix` 对照**，再把后端确认有效的几何升级显式同步移植到 `causal_2dgs_server.py`，分两步验证：
   - **Stage R-A（离线同轨迹“机制与覆盖率门禁”对比）**：固定完全同一组 `D03` 与 `Oxford` 冻结查询位姿流与时间戳，对比 4 个因果快照构建等级：
     1. **`Map-0`（无地图基准）**：关闭 2DGS 先验（待补齐的 `D03`/`Oxford` 无地图 `R2_z1_fix` 对照）；
     2. **`Map-Ghost`（低质量含鬼影地图）**：同覆盖度/无动态过滤与低正则（模拟未过滤 `B0` 鬼影残留地图）；
     3. **`Map-Sparse`（原 `FRONT-ZERO-R2` 基线地图）**：`320×240 / 120k / 8 steps / 无密化`（已知 `D03` 覆盖 `0.66%`）；
     4. **`Map-Upgraded`（升级 2DGS 地图）**：移植本轮验证有效的高覆盖/清洁静态 2DGS（如放宽至 `350k–450k`、开密化+法向、`20–25 steps/KF`，必要时 `640×480` 先验渲染）。
     - **先过中间门禁（没过不准吹嘘 ATE）**：证明 `Map-Upgraded` 相对 `Map-Sparse` 显著拉高 LiDAR/VIO 候选查询点中心的有效先验支撑率（例如 `D03` LiDAR 查询点 `c_α >= 0.65` 命中率由 `0.66% -> >= 10%–20%`）、提升查询深度绝对精度（对照对应时刻 LiDAR/真值）且在 `Oxford` 保持 **`0` 误剔**、查询延迟 `P95 <= 15 ms`。
   - **Stage R-B（严格因果闭环端到端测试）**：将通过门禁的 4 档地图接入 `FAST-LIVO2` 锁步因果闭环（要求 `causal_violations == 0`），多种子（`n >= 3`）输出完整关联对照表：
     `地图等级 -> {地图在线 PSNR, TLS/深度误差, c_α 有效覆盖率, 真/假剔除率, 查询 P95} -> {前端 ATE (mean±SD / 95% CI), XY/Z, RPE_1s}`。若改进量级低于预设最小有意义效应（如 `< 0.5 cm` 或 CI 跨零），按科学原则如实报告“有限耦合/未达阈值”。

---

## 四、推荐改动优先级与预估耗时/收益表

> 下表区分**实测已证实基线**与**阶段预估（标注“预估”，均需经对应门禁实测验证，未实测不作完成声明）**。总耗时含开发自测与后续 GPU 验证，建议你先对照外部系统跑分结果再决定审批启动到哪一档：

| 优先级 | 阶段 / 改动项 | 目标解决的问题 | 代码落点与侵入度（`code_health.md`） | 预估耗时（开发+GPU 评测） | 预估收益与核心门禁（均须实测验证） |
|---|---|---|---|---|---|
| **P0** | **Oxford 度量契约与回放清点冻结**（纯 CPU，无核心改码） | 消除 `~3.6 dB` 域错配/错位误读风险；决定 Oxford 是否重制 `640×480` 回放包 | 仅改评估脚本辅助视图，**主表保留原官方主口径 `in23`（单列 `out105` 泛化与 `all128` 参考）**，另设外部独立标定集拟合域校准诊断视图与固定 GT 天空掩膜 | **0.5 天**（CPU < 10 min） | 建立外部系统与本系统完全对齐的公平标尺（避免白花一周调错了失真源） |
| **P1** | **Oxford 因果深度绑定 + 提前法向损失**（`320×240` 单因子消融） | 解决 `BDG` 深度偏浅 `7–13 cm` 与 `TLS` 精度掉 `4.3 cm` 的底层几何无监督问题 | `utils/causal_replay.py` 新增因果投影接口（**不进 `training()`**），单测先验因果对齐；独立跑 `depth_only` vs `normal_from_2500` vs 联合 | **1.0 天**（单因子 GPU 消融 ~`1.5 h`） | 预估把 `BDG` Oxford 深度偏浅拉正，**`360 s TLS chamfer` 追平或反超 `B0`（`<= 0.45 m`）**，`NVS` 稳步回升 |
| **P2** | **Module B/G 静态参数与离窗欠收敛解耦 + 安全动态门控**（先 `320×240`） | 解决 `BDG` `leave_PSNR` 暴跌 `1.06–1.36 dB`、`it=5040` 撞上限零增密、静态帧 CPU 光流/KNN 拖慢 | `utils/cred_slam_adapter.py`（加每帧 `compute_ego_warp_photo_l1` 哨兵 + 滞回状态机）、`utils/sched_budget.py`（`anchor_slots 24->12` 等）、`utils/dens_slam_adapter.py`（`e_tol/split_ratio` 放宽，KNN 移出写锁外或单测 `gated_densify`） | **1.5 天**（`D02 + Oxford` 消融 ~`2.5 h`） | 预估在维持 `D02` 零重放 / `Δ_forget <= 0.3 dB` 与去行人鬼影前提下，**在静态帧/静态场景追平并反超 `B0`**（预估 `+0.3 ~ +0.8 dB`），更新率提升 `10%–20%` |
| **P3** | **`640×480` 资源试飞 + 原生流接入**（利用 `~3.5 GiB` 显存红利） | 突破 `320×240` 采样天花板；给细结构与 `D03` 密集像素提供分辨率基础 | 先 `D02` [derive_fzero_bag.py](../../scripts/backend_zero_r1/derive_fzero_bag.py#L176-L184) 去降采样（冻结同位姿）跑单臂资源 pilot；过关后再决定是否重制 Oxford `640×480` | **1.5–2.0 天**（含重制回放与 GPU pilot ~`3 h`） | 门禁：`PID_VRAM <= 5,400 MiB`、`exceeds_4608_diag=False`、吞吐无掉帧积压；**预估 `D02/Oxford` 同域 `PSNR` 进一步抬升 `+1.0 ~ +2.0 dB`**（与前端去动态协同） |
| **P4** | **双向耦合实验**（正向已通全量序列 + **反向以 `D03` 为主战场**）+ *(可选)* 因果曝光仿射 `utils/exposure_affine.py` | 形成论文两大支柱章节的直接定量证据链（含地图质量→ATE 反哺表） | 先修 `causal_2dgs_server.py` 裁剪死锁 / `normals=0` / `ERRATA-R2-1` 并补 `D03`/`Oxford` `R2_z1_fix` 对照，升级并过 Stage R-A 覆盖率门禁，再跑 Stage R-B 多种子闭环；`exposure_affine.py` 仅在 P1–P3 几何收敛后作为加分项测试 | **2.0–2.5 天**（多种子闭环 ~`3–4 h`） | 门禁：`D03` LiDAR 查询点 `c_α` 命中率由 `0.66%`（后 71.3% 为 0）拉升至 `>= 10%`；**输出“无地图 vs 含鬼影地图 vs 原稀疏 vs 升级地图”的 `PSNR/TLS/查询命中率 ↔ ATE` 论文核心表**（若 `D03` 效应量显著则直接闭环论文核心叙事；`D01/D02/Oxford` 保持零退化） |

---

### 下一步待您确认

建议您先对比正在 GPU 0 上跑的外部基线实测数字（如 PSNR / ATE / TLS），然后决定：
1. **如果外部基线在 `21–24 dB`（全分辨率或不同色彩/背景口径）**：强烈建议按 **P0 → P1 → P2 → P3 → P4** 顺序先立住“公平对齐口径 + 几何反超 `B0`”，再冲 `640×480` 与 `D03` 双向闭环；
2. **确认优先级后**，再在核心工程对话中按 [research/protocol.md](../../research/protocol.md) 开出正式 Step Card 与 Architect landing note 启动执行。
