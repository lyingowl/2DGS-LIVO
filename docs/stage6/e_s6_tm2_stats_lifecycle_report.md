# E-S6-R3 / T-M2 交付：统计生命周期两个门控的独立消融

判据来源：plan.md §12.8.23.2（2026-10-16 冻结，执行前写入）。本报告只追加结果，不改判据。
数据：`output/s6/tm2_<arm>_s<seed>/`（离线 replay，`output/s6/r3q0_ctl001/replay`，5000 iter，2 seed）。
汇总：`docs/stage6/s6_tm2_ablation.json`；复算入口 `scripts/s6_analyze_tm2_ablation.py`；
单测 `scripts/test_merge_stats_lifecycle.py`（18 项全通过，0 失败）。

## 1. 修的是什么

`densification_postfix()`（`scene/gaussian_model.py:605` 起）在合并新点之前把
`xyz_gradient_accum / denom / max_radii2D` 全部清零。两处在清零之后才读它们的下游因此永远读不到有用信息：

- **合并筛选**：`_merge_close_points_impl()` 用 `xyz_gradient_accum / denom` 过滤「低梯度才允许合并」，
  读到的却是刚写下的 0 → 条件对所有组恒真，筛选形同不存在。
- **屏幕尺寸剪枝**：`densify_and_prune()` 把 `self.max_radii2D` 交给 `build_prune_masks()`，
  而 clone/split 已经在 postfix 里把它清零 → 该剪枝源从未触发。T-OR-2 实测每条跑的
  `n_prune_screen` 都是 0，本轮 `ctl` 臂再次复现（下表）。

两个缺陷分别用独立开关修，默认都 OFF，任何一条都不允许替另一条背书：
`--merge_pre_densify_stats`（合并专用统计，随 clone/split/prune 传播而不被清零）、
`--screen_prune_pre_densify_radii`（在 postfix 清零前快照 `prune_radii` 供本轮剪枝使用）。

## 2. 机制确认（不看质量，只看是否真的改变了行为）

| 臂 | seed | `n_prune_opacity` | `n_prune_screen` | `n_prune_world` | `n_prune_union` | 峰值点数 | 末帧点数 |
|---|---|---|---|---|---|---|---|
| ctl | 0 | 248865 | **0** | 16997 | 265253 | 337153 | 294166 |
| ctl | 1 | 251817 | **0** | 17374 | 268447 | 333461 | 291883 |
| mergegate | 0 | 289081 | 0 | 16839 | 305405 | **478143** | 478143 |
| mergegate | 1 | 290411 | 0 | 16960 | 306773 | **479328** | 479328 |
| radiigate | 0 | 244685 | **32549** | 16584 | 287206 | 333834 | 287977 |
| radiigate | 1 | 245945 | **31833** | 16697 | 288042 | 335171 | 289268 |
| nomerge | 0 | 286054 | 0 | 16834 | 302409 | 477716 | 477716 |
| nomerge | 1 | 289942 | 0 | 16607 | 306007 | 475162 | 475162 |

两个门控各自单独改变了系统行为，且方向符合预期：

- `radiigate` 让 `n_prune_screen` 从恒 0 变为 ~3.2 万，即新增了一个真实存在的剪枝源；
  地图规模基本不变（333k/335k vs ctl 337k），说明它确实在剪，但没剪崩。
- `mergegate` 的点数落到 478k，与完全关闭合并的 `nomerge`（476–478k）同级，
  连透明度剪枝量也对上了（289081/290411 vs 286054/289942）：换成真实梯度后，
  绝大多数候选组的平均梯度高于阈值而被拒绝合并，
  「低梯度才合并」这条筛选的副作用是**合并几乎不再发生**。这是本轮最有信息量的结果。

## 3. 冻结判据的判定

主指标（原文）：iteration 5000 的 CAL21 全窗口 PSNR **中位数**相对 `ctl` 的变化；
通过口径：两 seed 同为非负 **且** 不劣于 `nomerge`；淘汰线：点数 ≥ 2× `ctl` 且质量无提升。

| 臂 | Δ中位 vs ctl（s0 / s1） | Δ中位 vs nomerge（s0 / s1） | 两 seed 非负 | 不劣于 nomerge | 点数 ≥2× ctl | 结论 |
|---|---|---|---|---|---|---|
| mergegate | −0.265 / +0.322 | −0.060 / −0.148 | 否 | 否 | 否（1.42×） | **不采纳** |
| radiigate | −0.348 / +0.049 | −0.144 / −0.422 | 否 | 否 | 否（0.99×） | **不采纳** |

两条开关都登记为「机制生效但质量不占优」。`radiigate` 另按 §12.8.23.2 的要求上报
`n_prune_screen`（表 2）与回退幅度；它没有触及淘汰线，也没有质量收益，
在本阈值（`max_screen_size=20`）下新增剪枝源是净损失。

## 4. 逐帧配对读数（次指标，不作为判据）

按 RGB MD5 配对的逐帧 ΔPSNR（arm − ctl，同一张图像）比「两个中位数相减」稳定得多，
因为 21 帧的中位数就是某一帧的取值：

| 臂 | 配对 Δ 中位（s0 / s1） | 变好的帧占比（s0 / s1） | 中位数差（s0 / s1） |
|---|---|---|---|
| mergegate | +0.022 / +0.223 | 0.57 / 0.76 | −0.265 / +0.322 |
| radiigate | −0.194 / −0.195 | 0.29 / 0.38 | −0.348 / +0.049 |
| nomerge | +0.053 / +0.100 | 0.52 / 0.62 | −0.204 / +0.471 |

`mergegate` 的两种算法在 s0 反号（中位数差 −0.265 vs 配对 +0.022），差异来自 ctl 的
中位数被单帧抬高等待估；**结论不依赖这个选择**：`mergegate` 在两个 seed 上都比 `nomerge`
差（−0.060 / −0.148），无论用哪种口径都不满足通过口径。`radiigate` 在两种口径下都是负的。

## 5. 判据灵敏度限制（如实登记）

1. **seed 内部的散布大于臂间效应**：`ctl` 两 seed 的 CAL21 中位数差 0.586 dB（13.238 / 12.652），
   `nomerge` 相对 `ctl` 同样在 −0.204 与 +0.471 之间摆动。2 seed × 单序列 × 21 帧
   不足以分辨 ±0.3 dB 量级的差；本轮结论的可靠部分是**点数与剪枝计数**这类硬计数，
   质量差值只能读为「未见正收益」，不能读为「已证明有害」。
2. **回退幅度不是原指标**：这些臂未开 `--final_reeval`，§3 的「回退」用的是
   `PSNR(5000) − PSNR(3000)` 的检查点差（同一批 MD5），不是「离窗→终评」的同一统计量。
   真正的离窗回退由 T-M4 的 live 臂提供。
3. **合并没有直接计数**：`prune_log.csv` 只记 `densify_and_prune` 与 `opacity_reset`，
   合并发生多少次、去掉多少点无处可查，只能靠点数间接推断（第 2 节的 478k vs 337k）。
   后续若继续做合并相关修法，应先补一个 merge 计数行。
4. **代码中途变更**：`train_slam.py` 的 fps 日志列与 `ros_bridge.py` 的 keyframe 计数在套件跑到
   s1 时加入；replay 路径的 `_bridge` 为 None，新增 4 列恒为空串，训练与评测语义不变
   （已用 CPU 侧 `PeriodicMetricsLogger` 直测确认）。前后臂因此存在日志列差异，不存在行为差异。

## 6. 交付物

- 生产代码：`scene/gaussian_model.py`（两套并行统计缓冲、快照与传播、越界即 raise）、
  `arguments/__init__.py`（`merge_pre_densify_stats` / `screen_prune_pre_densify_radii`，默认 False）。
- 单测：`scripts/test_merge_stats_lifecycle.py`，含两条缺陷复现（门控 OFF 时高梯度组被合并、
  `n_prune_screen` 恒 0）。
- 套件与分析：`scripts/s6_run_tm2_tm3.sh`、`scripts/s6_analyze_tm2_ablation.py`、
  `docs/stage6/s6_tm2_ablation.json`。
- 结论：**两个门控都不采纳为默认**，保持默认 OFF。修法是真实生效的，
  但在当前预算与阈值下没有质量收益；若要继续，方向是阈值而不是开关本身。
