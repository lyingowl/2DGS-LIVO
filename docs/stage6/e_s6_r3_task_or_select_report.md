# E-S6-R3 T-OR-2 选修法报告（2026-10-15）

**选定臂：R2 —— `--opacity_reset_value 0.1`**，其余保持默认
（`opacity_cull 0.05`、`size_prune_from_iter 3000`、`opacity_reset_interval 3000`）。
依据 §12.8.21.7 判据 4，本段即为臂名与参数的登记，随即冻结，进入 T-OR-3。

两条前置说明，先讲清楚以免被误读：
- 判据 1 按 **§12.8.21.7-R1a 修订**（用户裁定 2026-10-15）执行：由「R0 点数比 < 0.2」改为
  「R0 的 post 组 PSNR_full 中位相对 pre 组下降 ≥ 5 dB」。修订理由与对照数据在 plan.md 该节。
- 判据 2（点数比 < 0.5 淘汰）、判据 3（post 组 PSNR_full 中位择优 + 0.5 dB 并列带 +
  `R1 > R2 > R3` 优先序）、判据 4 全部未改动。

---

## 1. 八臂读数

配置：`output/s6/r3q0_ctl001/replay`、21 帧 calibration 掩膜、
`--replay_ingest_every_n_iters 8 --iterations 5000 --test_every 0 --prequential_eval
--prequential_mask_missing full_only --replay_holdout_cloud_mode exclude --loop_dedup`，
**不加** `--prequential_point_cloud_ingest`。

| 臂 | seed | iter3100 `n_after/n_before` | op 剪枝 | screen | world | 残存@3100 | `op_p50`@3100 | pre dB | post dB | Δ dB | ms/iter(2–3k) | peak 点数 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R0 | 0 | 0.275 | 175016 | 0 | 9980 | 65115 | 0.2133 | 17.94 | 6.41 | 11.53 | 14.2 | 248658 |
| R0 | 1 | 0.257 | 178334 | 0 | 10033 | 60355 | 0.2674 | 18.00 | 6.41 | 11.59 | 14.3 | 247387 |
| R1 | 0 | 0.915 | 23006 | 0 | 12519 | 295854 | **0.0100** | 18.02 | 15.63 | 2.39 | 15.8 | **430864** |
| R1 | 1 | 0.907 | 25445 | 0 | 12200 | 293132 | **0.0100** | 18.00 | 15.78 | 2.22 | 15.8 | **425757** |
| R2 | 0 | 0.886 | 35247 | 0 | 8699 | 208404 | 0.1000 | 17.85 | 15.49 | 2.35 | 14.1 | 319383 |
| R2 | 1 | 0.887 | 31525 | 0 | 9004 | 207872 | 0.1000 | 17.86 | 16.34 | 1.52 | 14.4 | 317159 |
| R3 | 0 | 1.003 | 5639 | 0 | 8228 | 238070 | 无重置 | 17.89 | 16.10 | 1.79 | 13.9 | 364885 |
| R3 | 1 | 0.993 | 6018 | 0 | 8372 | 235778 | 无重置 | 18.08 | 16.39 | 1.69 | 14.3 | 363049 |

恢复期 `n_after`（3100→3400→3700→4000）：R0 `65115→82554→88786→86985`（平台约 8.7 万，**回不到** 重置前 23.6 万）；
R2 `208404→228266→237300→256228`；R1 `295854→320439→332100→354986`；R3 `238070→271158→287124→319311`。

## 2. 判据执行记录

- **判据 1（修订后）**：结构项全过（每 run calibration 首评行 = 21、`prune_log.csv` 有 iter 3100 行）。
  R0 pre−post = **11.53 / 11.59 dB ≥ 5 dB** → `group_valid = True`。点数比作描述量保留（0.275 / 0.257）。
- **判据 2**：R1 0.915/0.907、R2 0.886/0.887、R3 1.003/0.993，均 ≥ 0.5 → **无一淘汰**。
- **判据 3**：两 seed 每-seed 中位的平均值排序 R3 16.247 > R2 15.917 > R1 15.704。
  与首位差 < 0.5 dB 视为并列 → 并列集 **{R3, R2}**（差 0.330 dB）；R1 差 **0.543 dB**，在带外。
  按 `R1 > R2 > R3` 取 → **选 R2**。
- **速度**：R2 14.25 ms vs R0 14.25 ms = −0.0%，未触发 >15% 标注。

## 3. 选择稳定性（必须显著登记）

R1 落在并列带外只富 **0.043 dB**（16.247 − 15.704 = 0.543 vs 阈值 0.5）。若 R1 进带，优先序会改选 **R1**。
换统计量的敏感性检验：

| 臂 | pooled median（10 帧） | pooled mean | 最低帧 |
|---|---|---|---|
| R3 | 16.247 | 16.265 | 13.22 |
| R2 | 15.917 | 16.057 | 12.91 |
| R1 | 15.704 | 15.684 | 11.80 |
| R0 | 6.413 | 8.099 | 5.16 |

两种统计量下排序均为 R3 > R2 > R1，且 R1 始终是第一名的 0.54 dB 之外，因此**排序方向稳**；
但「R1 是否与前三并列」这个带判定本身富余量极小，属于贴线结论。

post 组逐帧（5 帧/seed，iteration 升序）：

```
R0 s0 14.77 8.62 5.51 6.41 5.89     R1 s0 14.97 12.85 16.80 15.63 18.81
R0 s1 13.41 8.99 5.82 6.41 5.16     R1 s1 13.79 11.80 17.29 15.78 19.11
R2 s0 14.80 13.66 18.42 15.49 18.21  R2 s1 13.43 12.91 18.16 16.34 19.15
R3 s0 14.82 13.83 18.19 16.10 19.06  R3 s1 13.79 13.22 18.31 16.39 18.95
```

## 4. 不依赖 PSNR 排序也成立的 R1 淘汰理由

§12.8.21.8 预言「阈值降 10 倍后低 opacity 漂浮点几乎不会被剪」。实测正是如此：
R1 在 iter 3100 的 **`op_p50` 精确钉在重置上限 0.01**，残存 **29.6 万点**中一半处于近透明状态，
peak 地图 43.1 万点（比 R0 峰值多 73%），ms/iter 15.8（+11%，虽未过 15% 线但方向一致）。
即 R1 是「不删，但留着当噪声」；R2 的同一位置 `op_p50 = 0.1`、残存 20.8 万、peak 31.9 万、14.25 ms。
在 hardest 帧（uid 415）上 R1 11.80–12.85 dB 对 R2 12.91–13.66 dB，R2 也是更好的那个。
**即使把 0.5 dB 并列带判定的不确定性放进来，R1 仍不是合适的选择。**

## 5. 对 §12.8.21.3 机制假设的检验

假设：根因是「重置语义与滑窗训练不匹配」，不只是阈值数值。

证据支持该假设：三臂 `op_p50` 在首次剪枝后都**精确等于各自的重置上限**（R1 0.0100、R2 0.1000，
R0 0.2133 且已回升），说明约一半的点在重置后的 100 迭代内**完全没有回升**——它们只在已逐出帧中可见，
拿不到梯度。三个修法臂都没有消除这批点，只是决定了它们被删（R0 删除 17.5 万个）还是被留（R1 留 29.6 万个）。
因此残留 dip 并未归零：R1 2.2–2.4 dB、R2 1.5–2.4 dB、R3 1.7–1.8 dB（相对各自 pre 组）。
**结论限定在本场景、本预算内**：阈值级修法能消除灾难性坍塌（post 6.41 → 15.5–16.4 dB），
不能恢复滑窗外区域的质量。这与 §12.8.21.8「所有臂都可能留下冻结的点，PSNR 改善不等于地图正确」一致。

## 6. 测量限制登记

- post 组只有 5 帧/seed（§12.8.21.6 已预先登记），R1 的并列带判定贴线（0.043 dB）。
- R0 的 post 中位数落在**纯背景地板**上：5 帧中 3 帧渲染等于/接近纯背景，uid 463 与
  「GT vs 纯黑」PSNR 差 6.9e-8 且两 seed 皆然 → 两 seed 的 R0 post 中位数 16 位相同。
  修法臂已把全部 5 帧抬离地板，说明指标方向有效，但 R0 那一列的绝对值不代表「地图略差」而是「地图不可见」。
- `screen` 类剪枝（`max_radii2D > 20`）在**全部 8 个 run 恒为 0**：本场景尺寸剪枝只由 world 类贡献。
- R3 无 `opacity_reset` 行，其 `op_p50` 重置对照不适用（表中记「无重置」）。
- 单场景（Dynamic01 一个 replay）、单预算（5000 iter）；跨场景外推无效。
- 判据 1 的修订发生在看到 R0 两 seed 数据之后（事后改判据），已按原样在 §12.8.21.7-R1a 声明。
- 每 run 墙钟 104–136 s（8 run 串行 12.5 min）；口径对照 run（加 ingest）196 s/run。

## 7. 复现

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
source /home/zcyf/anaconda3/etc/profile.d/conda.sh && conda activate gs_env
M=$PWD/docs/stage6/s6_r3q1_calibration_pack/masks
for spec in "R0:" "R1:--opacity_cull 0.005" "R2:--opacity_reset_value 0.1" "R3:--opacity_reset_interval 100000"; do
  arm=${spec%%:*}; params=${spec#*:}
  for s in 0 1; do id="r3or_${arm}_s${s}"
    PYTHONPATH=$PWD/scripts/audit_geom_gate/rostub python -u train_slam.py -s dummy -m output/s6/$id \
      --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_ctl001/replay \
      --replay_ingest_every_n_iters 8 --iterations 5000 --test_every 0 --prequential_eval \
      --prequential_mask_dir "$M" --prequential_mask_missing full_only --prequential_run_id $id \
      --replay_holdout_cloud_mode exclude --loop_dedup --seed $s $params
  done
done
python3 scripts/s6_analyze_or_select.py --run R0:0=output/s6/r3or_R0_s0 --run R0:1=output/s6/r3or_R0_s1 \
  --run R1:0=output/s6/r3or_R1_s0 --run R1:1=output/s6/r3or_R1_s1 \
  --run R2:0=output/s6/r3or_R2_s0 --run R2:1=output/s6/r3or_R2_s1 \
  --run R3:0=output/s6/r3or_R3_s0 --run R3:1=output/s6/r3or_R3_s1 \
  --out docs/stage6/s6_or_select_summary.json
```

口径对照（证明 `<0.2` 挂在 ingest 开关上）：`output/s6/r3or_R0_ingest_s{0,1}`，
即上面的 R0 命令加 `--prequential_point_cloud_ingest`，得 ratio 0.069 / 0.054、残存 19188 / 14995 点。

产物：8 个 run 的 `prune_log.csv` / `prequential_eval.csv` / `loss_log.csv` 在 `output/s6/r3or_*/`，
汇总 `docs/stage6/s6_or_select_summary.json`，分析脚本 `scripts/s6_analyze_or_select.py`。

## 8. 下一步

T-OR-3（acceptance 40 帧三列重测，`r3q1c_human_s{0,1}`，**只跑一次**，按 §12.8.21.5 不得据结果回头换臂）
待用户批准后再跑。R2 的参数即 `--opacity_reset_value 0.1`，其余与 §12.8.20.14 r3q1a 命令原样。
