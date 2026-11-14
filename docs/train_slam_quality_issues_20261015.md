# train_slam 质量停滞问题审计（2026-10-15）

本文档登记本轮审计发现的现有问题，供审核。**未修改任何代码**，仅新增本文件与三个实验 run 产物。

## 0. 审查基准

- 触发问题：训练 PSNR 停留在约 16 dB、loss 卡在约 0.1 难以下降。
- 代码基准：工作树分支 `code-advice-priority-implementation`，HEAD `1a744f7`；被复现的参照 run `output/s6/r3q1b_human_s1` 记录为 commit `be78231`。两者工作树不完全一致，但三臂实验共用同一棵树，故臂间对比不受影响。
- 数据切片：`output/s6/r3q0_ctl001/replay`（488 关键帧，源时间跨度 1732437229.84–1732437375.76 s），输入图像 320×240（每帧 76800 像素）。
- 掩膜：`docs/stage6/s6_r3q1_acceptance_pack/masks`（40 帧，取值 {0: 88.91%, 1: 11.09%}）。
- 启动脚本还原自 `scripts/s6_run_q1b_future_aux.sh`，`--seed 1 --iterations 5000 --window_size 32 --test_every 0 --loop_dedup --prequential_point_cloud_ingest --replay_holdout_cloud_mode exclude`。
- 运行环境：conda `gs_env`（torch 2.7.1+cu118）、RTX 3060 Laptop 6 GB。**本机已无 ROS 安装**，rospy/sensor_msgs/std_msgs/nav_msgs/message_filters 全部缺失，实验通过 `PYTHONPATH=/tmp/rostub` 桩件运行，桩件位于仓库外，未改动仓库文件。见 P2-6。
- 本轮未重跑在线 ROS 路径；所有结论仅适用于离线 replay 域。

## 1. 问题清单

### P0-1 `reset_opacity()` 与 `opacity_cull` 构成必然的全地图删除（已实验证实）

机制链，逐环节可核对：

1. `train_slam.py:3429-3432` 在 `iteration % opt.opacity_reset_interval == 0`（默认 3000）调用 `gaussians.reset_opacity()`。
2. `scene/gaussian_model.py:366` 的实现是 `min(self.get_opacity, 0.01)`，即把**每一个**高斯的不透明度上限压到 0.01。
3. `train_slam.py:3369` 把 `opt.opacity_cull`（`arguments/__init__.py:88` = **0.05**）作为 `min_opacity` 传入 `densify_and_prune`。
4. `scene/gaussian_model.py:571` 的剔除条件是 `self.get_opacity < min_opacity`。
5. 0.01 < 0.05 对全部高斯恒成立 ⇒ **重置后的第一个 densify 周期（iter 3100）删掉几乎整张地图**。

实测（同一 seed、同一数据、只差一个 flag）：

| 臂 | iter 3100 前后点数 | 变化 |
|---|---|---|
| `G_ctl_s1`（对照） | 275,681 → 15,556 | **−94.4%** |
| `G_normfrom0_s1` | 277,943 → 11,001 | **−96.0%** |
| `G_noopreset_s1` | 无 >50% 跌落，峰值 376,123，末值 340,445 | — |
| 参照 `r3q1b_human_s1` | 272,285 → 15,231 | −94.4% |

后果（train split、固定 5 视角、partition=all）：

| 臂 | eval@1000 | eval@5000 | L1 | SSIM | LPIPS |
|---|---|---|---|---|---|
| `G_ctl_s1` | 15.72 | **5.40** | 0.4937 | 0.0079 | 0.7275 |
| `G_noopreset_s1` | 16.39 | **19.14** | 0.0705 | 0.6853 | 0.4943 |
| `G_normfrom0_s1` | 16.30 | **5.41** | 0.4937 | 0.0069 | 0.7287 |
| 参照 `r3q1b_human_s1` | 16.51 | 5.41 | 0.4929 | 0.0077 | 0.7280 |

`record_run_v3`（10000 迭代）提供独立佐证：5000 时 5.7 dB → 10000 时 9.8/12.5 dB，**能恢复，但需要数千迭代**。

**边界说明**：`opacity_cull=0.05` 与 `reset_opacity→0.01` 均出自初始提交 `fcb39b3`，`git log -S` 确认本仓库未改动过。本审计**未核对上游 2DGS 的实际取值**，因此不断言"上游同样会被清空"，只断言**本仓库这一对取值内部不自洽**：不变量"重置目标值应高于剔除阈值"被违反。

### P1-2 几何正则门控在在线预算内不触发（已证实存在；已否证其为崩塌主因；对质量的作用未决）

- `train_slam.py:4150-4151`：`lambda_normal_from_iter=7000`、`lambda_dist_from_iter=3000`，继承自离线 30k 调度（`arguments/__init__.py:75` `iterations=30000`）。
- 全库 203 个含 `loss_log.csv` 的 run 中，**仅 8 个越过第 7000 迭代**；`normal_loss` 实测仅在 iter 7010 之后非零。
- `dist_loss` 在**全部 203 个 run 中恒为 0**，因为 `arguments/__init__.py:86` 的 `lambda_dist = 0.0`，即使越过 3000 也乘零。
- **否证结果**：把 `--lambda_normal_from_iter` 改为 0 后，eval@5000 = 5.41 dB，与对照 5.40 dB 相差 +0.006 dB，且照样在 3100 被清空。**该假设不能解释崩塌。** 在 P0-1 未修复前，它对质量的作用**不可测**，本文档不对其有效性作任何声明。

### P1-3 留出集 ~16–17 dB 仍未解释，且现有留出证据无效

禁用重置后地图健康增长，但留出集（prequential + 人工掩膜，40 帧，static 占 89% 像素）几乎不动：

| 臂 | psnr_full | psnr_static | psnr_dynamic |
|---|---|---|---|
| `G_ctl_s1` | 15.88 | 16.46 | 12.61 |
| `G_noopreset_s1` | 16.24 | 17.02 | 12.95 |
| `G_normfrom0_s1` | 16.13 | 16.70 | 12.02 |

**但这组对比本身不成立**：prequential 的定义是每帧仅在**首次被选中时**评一次，绝大多数评测发生在第 3000 迭代之前，因此它对"3100 处的清空"天然不敏感。它既不能证明修复无效，也不能用来度量修复收益。

由此产生一个方法学问题：**当前没有任何一条留出证据能评估 P0-1 修复后的真实质量。** 全库 338 条 `test/partition=all` 记录中，历史最好为 21.5 dB、中位 17.0 dB，且最佳成绩全部来自 3000 迭代以内的 run。

### P1-4 在线负载下降级为静默丢弃观测（质量问题，非本轮实验所得）

`rb_g4_004`：`pointcloud_queue full (max=500)` 持续触发，`recv=5800 / enq=2297 / drop_full=3440`，即 **59% 的点云从未进入地图**；`CameraProvider._ingest_loop`（`scene/__init__.py:305-326`）主动 flush 队列只留最新帧；`_process_cloud` 的 EMA>0.25 门控（`scene/__init__.py:817-826`，阈值由 `train_slam.py` 传入 `loss_threshold=0.25`）再丢一批。同时 `data_wait_sec` 在所有 run 中恒为 0——训练环从不缺数据，积压全在供给侧。这意味着吞吐不足直接表现为**地图覆盖不完整**，而不只是延迟。

### P2-5 两个测量定义缺陷，长期产生误导性数字

- **eval 的 `low`/`high` 分区是同义反复。** `train_slam.py:1773-1775` 用 `torch.quantile(residual_map, 0.8)` 对**同一张残差图**自身切分，因此"low 80% = 25–26 dB"是定义的必然结果，不含诊断信息。本轮审计初期即被该数字误导，一度把问题归因于动态物体。
- **dense mask pack 的标签约定与读取端不一致。** `output/s6/r3q1_maskpack_dense/masks` 像素取值为 `{0: 2.03%, 1: 0.00%, 2: 97.97%}`，而 `utils/prequential_eval.py:35-37` 约定 `0=static, 1=dynamic, 2=unknown`。结果 98% 被读成 unknown、dynamic 恒为 0。因此 `r3q1_replay_mdet_*` 与 `r3q1_replay_holdout_*` 的 `psnr_static` 是在 **2% 像素**上计算的，其 16.1–16.7 dB 数字**不应作为结论依据**；只有 `*_human_*`（static 86–89%）可信。

### P2-6 `train_slam.py` 顶层 `import rospy` 使离线 replay 路径在无 ROS 机器上不可运行

`train_slam.py:72` 在模块顶层硬 `import rospy`，而 `_install_offline_rospy_fallbacks()` 定义在 `:113` 且只在 `training()` 内部被调用——**顺序反了**，回退逻辑永远来不及生效。本机 `gs_env` 无任何 ROS 模块，直接 `ModuleNotFoundError`。历史 run 是在当时具备 ROS 的环境中产生的。这既是可复现性缺陷，也说明 `_install_offline_rospy_fallbacks` 的设计意图（离线不依赖 ROS）当前未达成。

### P2-7 动态人物已被量化，不是主因

独立检测掩膜（`output/ea1/yolo_masks/`，150 帧）测得前景占比 combined 0.184/0.190、semantic 0.249/0.260，逐帧范围 6%–66%。人工掩膜下 dynamic 11–14% 像素、PSNR 12.0–13.1 dB，static 16.5–17.0 dB ⇒ 对整帧贡献约 1–2 dB。残差可视化确认：训练视角的静态背景误差近零，高误差全部集中在走动的人及其在地图中留下的鬼影。

### P2-8 `--exclude_dynamic_from_rgb_loss` 会静默关闭三项损失，掩膜类实验的目标函数不可比

开启该 flag 且存在 `dynamic_mask` 时，代码同时做了三件事，且都不在 flag 名称的语义范围内：

- `train_slam.py:3220`：`lambda_dssim` 被强制为 0.0（SSIM 项整体消失）；
- `train_slam.py:3241-3242`：`normal_loss` 与 `dist_loss` 被替换为 0 张量。

因此"加掩膜"的臂与不加的臂**优化的不是同一个目标**。`plan.md:86` 登记的 Arm-1 静态分层增益（GT 静态 +0.149、未触静态 +0.336、held-out nonmask +0.059 dB）与同处的 held-out 总体 **−0.485 dB**（`plan.md:918`、`plan.md:940`），都无法区分来自"排除动态像素"还是来自"去掉 SSIM/法线/畸变项"。结合 P0-1 后该问题更突出：法线与畸变项在多数 run 中本就不触发（P1-2），但 SSIM 项的消失是每次都会发生的实际改变。

## 2. 实验记录与可信度

- 三臂各 5000 迭代、seed 1、单 seed，产物在 `output/rev_geom/{G_ctl_s1, G_noopreset_s1, G_normfrom0_s1}`，启动脚本 `/tmp/run_geom_gate.sh`，ROS 桩件 `/tmp/rostub`。
- **复现有效性**：新对照与参照 `r3q1b_human_s1` 在 225 个共同迭代行上 mean |Δpoints| = 962（约 0.5%）、mean |ΔPSNR| = 0.31 dB；eval@5000 差 0.009 dB。桩件未改变语义。
- **噪声水平**：固定 5 视角 eval@1000 在对照与参照之间差 0.78 dB ⇒ **小于约 1 dB 的臂间差异不应作结论**。+13.7 dB 远超该带宽。
- 未做 B-A-B-A 交错、未做多 seed，因此本文档中的效应量按"单 seed 点估计"登记。
- 按 `plan.md:1873` 规程（"性能主张不得来自插桩 run"），本轮三臂**均未开启** `--enable_render_breakdown`/`--enable_timing_detail`；P0-1 的效应量仍只作质量域主张使用。

## 3. 与既有文档的关系

- `scripts/audit_iteration_schedule.py:16-21` 与 `docs/schedule_audit_20260729.md` **已经把 opacity 重置列为疑点**，但建模为"最后一次重置后只剩 N 迭代供 densification 恢复"，即**恢复余量不足**。本审计据代码与实验将其更正为：**重置后第一个 prune 周期必然删除全部高斯**（因 `min(opacity,0.01) < opacity_cull=0.05` 恒成立），恢复余量只是次级效应。该脚本的 `--opacity_reset_interval 100000` 用法等于绕过，未触及不自洽本身。
- `review.md` 现行裁定中 Q1 未通过、H6 维持 NOT PASSED、阶段 7 不解锁。P2-5 的 mdet 掩膜约定问题与 `review.md` 已登记的"M-detector 新坐标链仍未闭合"相互独立，属新增证据。

## 4. 待审决策（不擅自选定）

**D1：P0-1 的修法方向**，三类性质不同：

- (a) 使 `opacity_cull` 低于重置目标（如 0.005）——恢复不变量，**保留**重置抑制 floaters 的原意；
- (b) 使重置目标不低于 `opacity_cull`（如重置到 0.1）——同样恢复不变量，但改变重置强度；
- (c) 按在线预算禁用重置——本轮实测的是这个，属绕过而非修复，且使长程 run 失去反 floaters 机制。

建议优先验 (a)，理由是它最可能在**不禁用重置**的前提下消除崩塌，从而区分"不变量破了"与"只是预算短"。

**D2：留出证据缺口（P1-3）如何补**。需要一条对 3000 之后状态敏感的留出协议，候选是固定留出帧集合、在多个检查点重复评测（现有 `--eval_wall_sec` 与 `training_report` 已具备部分能力），而不是沿用首次访问即定格的 prequential 口径。

**D3：P2-5 的两项测量更正是否回溯影响既有结论。** `mdet` 系列的 `psnr_static` 与所有引用 `low`/`high` 分区 26 dB 的表述，是否需要在 `plan.md`/`research/archive/legacy/review_history.md` 中登记为失效证据。

**D4：P2-6 的 import 顺序是否作为独立小修立即处理**（它阻塞任何无 ROS 机器上的复现）。

## 5. 本审计明确不支持的结论

1. 不支持"`lambda_normal` 提前可以改善质量"——已否证其解释崩塌的能力，其正向作用尚未测量。
2. 不支持"P0-1 修复带来 +13.7 dB 的**留出集**收益"——该数字属于固定 5 视角 train split。
3. 不支持"动态人物是 16 dB 的主因"——量化后仅约 1–2 dB。
4. 不支持任何在线（live ROS）域结论——本轮全部在离线 replay 域。
5. 不支持"上游 2DGS 同样存在全地图清空"——未核对上游取值。
6. 不支持把 P1-4 的 59% 点云丢弃归因于某一具体机制——该数字来自单个 run，机制分解未做。
