# T5 多 seed 静态 baseline 实验报告（供 Reviewer 阅读）

日期：2026-08-27  
角色：Implementer / Coder  
步骤：S1.1-R2 / T5  
本文件**不是** `review.md` 条目。请 Reviewer 对照 `plan.md` §7.11.6 T5 / §7.11.2 独立核验。

机器可读汇总：`output/S1_1_static_baseline/summary_r2.json`（未覆盖旧 `summary.json`）。

---

## 1. 训练前已冻结的窗口（T3/T4）

| 窗 | 数据 | kf 范围 | held-out（test_every=8） | T4 | 备注 |
|---|---|---|---|---|---|
| W-C | run_003 | 201–232 | 208, 216, 224, 232 | 通过 | 用户确认静止段 195–233 |
| W-D | run_003 | 440–471 | 447, 455, 463, 471 | 通过 | 用户确认静止段 437–529；与 W-C 相机中心最小距离 3.87 m |
| W-A | run_002 | 374–405 | 381, 389, 397, 405 | **失败** | kf389→kf387 平移 0.0448 m < 0.05 m；该段恰好 32 帧，无法在冻结 `test_every=8` 下重划。**未进入 T5** |

四门控数值与 T4 明细：`output/S1_1_static_baseline/window_registry.json`、`split_geometry.json`。

用户口头确认的 run_003 静止段：41–74、195–233、437–529。41–74 四门控通过但 0/3 个滑动窗过 T4，未登记。

---

## 2. 固定协议

唯一变量：窗口位置与 `--seed`。动态 mask / robust loss / mixed batch / MaskedAdam / 增量摄取均关闭。

```bash
conda run -n gs_env python train_slam.py \
  -s dummy -m output/S1_1_static_baseline/<WIN>_seed<S> \
  --calib_yaml config/pinhole_m3dgr.yaml \
  --offline_replay_dir output/record_run_v3/recordings/run_003 \
  --replay_start_keyframe <201|440> --replay_max_keyframes 32 \
  --img_width 320 --img_height 240 --seed <S> --iterations 1000 \
  --test_every 8 --replay_ingest_every_n_iters 0 \
  --test_iterations 100 200 300 400 500 600 700 800 900 1000 \
  --save_iterations 500 1000 \
  --checkpoint_iterations 1000
```

`--checkpoint_iterations 1000` 仅为落盘 optimizer checkpoint，不改变前向/反向。启动器：`scripts/t5_run_baseline.py`。

环境：RTX 3060 Laptop 6144 MiB；commit `33a9182`（工作树另有大量与本轮无关的既有 dirty 文件）。

---

## 3. 主结果（held-out PSNR @ iter 1000）

判据（§7.11.2，训练前冻结）：同窗 seed 极差 ≤ 0.5 dB 可复现；> 1.0 dB 失败；0.5–1.0 dB 无结论，需补 seed 3/4。

| 窗 | seed0 | seed1 | seed2 | 极差 | 判定 |
|---|---|---|---|---|---|
| W-C | 16.901 | 16.965 | 16.819 | **0.146 dB** | ≤0.5，可复现 |
| W-D | 17.471 | 16.942 | 16.771 | **0.700 dB** | 0.5–1.0，**无结论，需补 seed 3/4** |

6/6 次训练完成，无 OOM / NaN / 中断。Implementer 不把 T5 标为通过：W-D 未达 ≤0.5 dB。

---

## 4. 质量、资源、时延

SSIM/LPIPS 为训练后对 iter 500/1000 PLY 的独立渲染（`scripts/s1_1_eval_ssim_lpips.py`，VGG LPIPS）。PSNR 曲线来自训练中 `eval_log.csv`（每 100 步）。

峰值显存：`nvidia-smi --query-gpu=memory.used` 每 0.2 s 采样。迭代时延：`loss_log.csv` 的 `iter_total_sec`。

| 运行 | wall (s) | 峰值显存 (MiB) | iter P50/P95 (ms) | GS 数 500→1000 | PSNR 500→1000 | SSIM@1000 | LPIPS@1000 |
|---|---|---|---|---|---|---|---|
| W-C seed0 | 54.3 | 1175 | 10.9 / 14.6 | 51513→70497 | 17.786→16.901 | 0.461 | 0.552 |
| W-C seed1 | 52.7 | 1303 | 10.5 / 14.9 | 51513→69831 | 17.750→16.965 | 0.467 | 0.554 |
| W-C seed2 | 53.3 | 1258 | 11.1 / 15.0 | 51513→70698 | 17.721→16.819 | 0.475 | 0.546 |
| W-D seed0 | 48.7 | 1159 | 10.8 / 14.8 | 49301→50072 | 15.933→17.471 | 0.589 | 0.622 |
| W-D seed1 | 48.6 | 1315 | 10.7 / 16.3 | 49301→50039 | 15.504→16.942 | 0.589 | 0.639 |
| W-D seed2 | 48.6 | 1225 | 10.3 / 14.7 | 49301→49885 | 15.916→16.771 | 0.579 | 0.636 |

失败样本：无。

---

## 5. held-out PSNR 十点曲线（供 T6）

W-C 三 seed 形态一致：约 iter 500 见峰，随后下降（seed0：17.786→16.901，**−0.885 dB**）。Gaussian 数 500→1000 约 +1.9 万。

W-D 三 seed 在 500–700 有下凹，iter 1000 相对 500 回升；Gaussian 数几乎不增（~49300→~50000）。

| iter | W-C s0 | W-C s1 | W-C s2 | W-D s0 | W-D s1 | W-D s2 |
|---|---|---|---|---|---|---|
| 100 | 15.350 | 15.386 | 15.352 | 8.063 | 8.050 | 8.071 |
| 200 | 16.527 | 16.512 | 16.502 | 13.057 | 13.688 | 13.019 |
| 300 | 17.327 | 17.237 | 17.254 | 15.241 | 15.450 | 15.214 |
| 400 | 17.558 | 17.526 | 17.542 | 15.646 | 15.123 | 15.666 |
| 500 | 17.786 | 17.750 | 17.721 | 15.933 | 15.504 | 15.916 |
| 600 | 15.714 | 15.775 | 15.993 | 15.116 | 15.093 | 15.642 |
| 700 | 15.852 | 15.984 | 16.229 | 14.778 | 14.995 | 15.339 |
| 800 | 16.422 | 16.344 | 16.347 | 16.557 | 14.930 | 16.171 |
| 900 | 16.750 | 16.653 | 16.726 | 15.758 | 15.966 | 15.940 |
| 1000 | 16.901 | 16.965 | 16.819 | 17.471 | 16.942 | 16.771 |

W-C 上 §7.11.5 的 held-out 随迭代下降**已复现**。T6 尚未做（densify 对照、逐帧主导、调度错配、初始化几何）。

---

## 6. 产物路径

```
output/S1_1_static_baseline/
  summary_r2.json
  W-C_seed{0,1,2}/   W-D_seed{0,1,2}/
    eval_log.csv
    loss_log.csv
    slam_cfg.json
    train.log
    t5_run_metrics.json
    eval_ssim_lpips_iter500.json
    eval_ssim_lpips_iter1000.json
    point_cloud/iteration_{500,1000}/point_cloud.ply
    chkpnt1000.pth
```

---

## 7. 请 Reviewer 核验 / 请 Planner 裁定

1. W-D seed 极差 0.700 dB：按 §7.11.2 补 seed 3/4 后重判，还是本轮记无结论。
2. T6 是否在补 seed 之前先做（W-C 退化已复现，对照实验不得替换 T5 数值）。
3. W-A 因 T4 出局、第二窗来自 run_003：是否接受 W-C + W-D 作为 S1.1 的两窗。
4. 未改 `docs/paper_evidence.md`，未激活 S1.2 / 阶段 2。
