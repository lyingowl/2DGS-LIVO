# E-S6-R3 Q1 acceptance 重测报告（T-OR-3，2026-10-15，只跑一次）

**臂**：T-OR-2 选定的 **R2 = `--opacity_reset_value 0.1`**（`opacity_cull 0.05`、
`size_prune_from_iter 3000` 均默认）。命令 = `scripts/s6_run_q1a_acceptance.sh` 原样 + 该参数，
run ID `r3q1c_human_s{0,1}`，40 帧 acceptance 掩膜。按 §12.8.21.5 **未**依据本次结果回退换臂或调参。

有效性：两 run 各 40 行 masked、每帧评测一次；`seed_median_psnr_full_spread.relative_diff = 0.463%`
< 10%，停止条件未触发（`stop_condition_relative_diff_gt_10pct = false`）。
墙钟 117 / 118 s。汇总 `docs/stage6/s6_r3q1c_three_columns_acceptance_rerun.json`
（口径脚本 `scripts/s6_analyze_prequential_three_columns.py`，与 §12.8.20.14 同一个，未改）。

## 1. 三列（40 帧 masked 中位）

| 列 | r3q1a s0 / s1（受坍塌污染，已撤回） | **r3q1c s0 / s1** | Δ s0 / s1 |
|---|---|---|---|
| PSNR_static | 16.532 / 16.530 | **17.140 / 17.253** | +0.608 / +0.723 |
| PSNR_dynamic | 11.788 / 11.995 | **12.007 / 12.145** | +0.219 / +0.150 |
| PSNR_full | 15.476 / 15.751 | **16.267 / 16.192** | +0.791 / +0.441 |

低尾消失（同 40 帧）：`psnr_full` min 4.809 → **12.307 / 12.518**，p10 6.574/6.487 → **13.380 / 13.949**。
448 行 full_only 参照同样脱离地板：min 4.607 → **10.353 / 10.349**，p10 6.18 → **13.07**。
动态像素占比两 run 均 11.094%（与 r3q1a 完全一致，掩膜未变，符合预期）。

## 2. 归因：增益只出现在 post 层

按首评迭代把 40 帧分 pre（< 3000）/ post（≥ 3100）两层：

| run | n_pre | pre 中位 | n_post | **post 中位** | post 最低 |
|---|---|---|---|---|---|
| r3q1a s0 | 32 | 16.10 | 8 | **6.40** | 4.81 |
| r3q1c s0 | 32 | **16.13** | 8 | **17.12** | 12.99 |
| r3q1a s1 | 31 | 16.37 | 9 | **6.58** | 4.81 |
| r3q1c s1 | 31 | **16.41** | 9 | **15.04** | 12.52 |

pre 层变动 +0.03 / +0.04 dB（在 GPU 非确定性量级内，本轮实测同码重跑差 1.2e-4），
post 层 +10.72 / +8.46 dB。静态列同向：pre 16.87→17.14、18.00→18.03，post 6.40→17.19、6.08→16.35。
**即修法的收益完全来自重置之后的剪枝周期，之前没有任何东西被改变** —— 这正是单因素设计要的证据形态。
三列的合计增益（full +0.44~0.79 dB）由这 8/9 帧从 6.4 dB 抬到 15–17 dB 摊薄而来。

## 3. 坍塌门在 acceptance 配置下同样解除

```
s0  reset@3000: op_p50 0.8801 -> 0.1000 (reset_value=0.1)
    iter3100  : n_after/n_before = 0.890  op剪枝 34561  world 8412  union 42172  p50 0.1000 -> 0.1000
s1  reset@3000: op_p50 0.8712 -> 0.1000
    iter3100  : n_after/n_before = 0.885  op剪枝 32380  world 8688  union 40398
```

对照 R0 在同一 replay 上的 0.275 / 0.257（calibration 配置）。`screen` 类剪枝依旧恒为 0。

## 4. 仍然成立的限制（不可被本报告解除）

- **滑窗外的冻结点没有被修好**：`op_p50` 在首次剪枝后精确钉在重置上限 0.1，与 T-OR-2 三臂一致。
  R2 让这批点不被删，但没有让它们重新可见。§12.8.21.3 的机制假设据此**支持成立**，
  残留 dip 在 calibration 上仍有 1.5–2.4 dB。
- post 层只有 8 / 9 帧，两 seed 的 post 中位相差 2.08 dB（17.12 vs 15.04），单帧敏感；
  合计三列是混合层摊薄值，不能当作 post 层的精度。
- 单场景（Dynamic01 replay）、单预算（5000 iter）；跨场景/长程外推无效。
- acceptance 集与 calibration 集零重叠（§12.8.20.14 冻结），但 calibration 帧曾参与此前检测器校准。
- 环境差异：本机已无 ROS 安装，`train_slam.py:72` 的顶层 `import rospy` 由
  `scripts/audit_geom_gate/rostub` 满足（离线 replay 路径除日志外不触碰 ROS，且日志被
  `_install_offline_rospy_fallbacks()` 覆盖），不改变训练语义；这是与 2026-10-13 r3q1a 唯一的环境差异。
- 判据 1 的修订（§12.8.21.7-R1a）发生在看到 R0 两 seed 数据之后，属事后改判据，已在 plan.md 声明。

## 5. Q1 裁定所需材料（§12.8.21.9）

本报告给出 r3q1c 三列；另两项维持不变：§12.8.20.17 覆盖率逐帧分类（不受坍塌影响）、
§12.8.20.16 ③ 开销超线登记。§12.8.20.14 的旧三列已被本报告取代。**Q1 是否判通过仍待用户裁定**，
且按 §12.8.21.10，本报告不构成对 `--exclude_dynamic_from_rgb_loss` 复合行为、几何正则或固定 UID
重复评测的任何结论。

## 6. 复现

```bash
bash scripts/s6_run_q1c_acceptance_rerun.sh
python3 scripts/s6_analyze_prequential_three_columns.py \
  --run human_s0=output/s6/r3q1c_human_s0/prequential_eval.csv \
  --run human_s1=output/s6/r3q1c_human_s1/prequential_eval.csv \
  --out docs/stage6/s6_r3q1c_three_columns_acceptance_rerun.json
```
