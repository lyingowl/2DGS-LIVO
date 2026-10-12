# E-S6-R3 Task-G2 预注册：保留语义的向量化去重 `--exact-vectorized-dedup`

状态：**已冻结（2026-10-12，依据用户裁定"接着做修复"：先离线验证逐点等价，再做配对 run）**。起草 2026-10-12。

## 1. 改动与离线证据
- `scene/__init__.py` 的 `_neighbourhood_novel_mask`：沿用截断量化 `(pts/voxel).astype(int32)`，把 3×3×3 邻域的 27 个偏移打包成 int64 键，再用 `searchsorted` 查表。键范围超出 int64 时回落到循环路径。
- `scripts/test_exact_vectorized_dedup.py` ALL PASSED：
  - 合成边界用例 8 个：零点附近截断、负坐标、混合符号、全重复、无重叠、空输入、空地图、宽范围回落。
  - 真实点云：`r3q0_run001` 的 61 帧，地图逐帧累积到 32.7K 点。每帧输出都与循环路径逐元素相同。
  - 真实帧单次耗时：循环约 20–22 ms，新实现约 2–2.5 ms。
- 默认 OFF，默认路径不变。

## 2. 假设
H-G2：开启后，live 下 iter_total 中位数下降，held-out PSNR 不变差。

## 3. 臂与顺序
| ID | 臂 | 命令 |
|---|---|---|
| rb_g2_001 | B | `s6_run_online.py --run-id <ID> --mode full --clock-mode sim --verbose-logs --render-breakdown --epoch-dedup --timing-detail --seed 0 --exact-vectorized-dedup` |
| rb_g2_002 | A | 同上，去掉 `--exact-vectorized-dedup` |
| rb_g2_003 | B | 同 001 |
| rb_g2_004 | A | 同 002 |

B-A-B-A 串行，约 12 分钟 GPU。

## 4. 指标
- 主指标：`loss_log.csv` 中 iteration ≥ 200 的 iter_total 中位数。
- 辅助指标：`[TIMING_DETAIL]` 各分段中位数、`extend_copy_dedup_ms`、高斯数中位数、总迭代数。
- 质量守卫：iter1000 test/all PSNR（对内测试帧集合须相同，否则该对降级）。
- 有效性：B 臂 `slam_cfg.json` 中 `use_exact_vectorized_dedup=true`，A 臂为 false；每个 run 的 loss_log 样本 ≥ 100（G1 已证明 120 s 窗口约 160 行，此处不再设 300）。

## 5. 判据
- 速度：两对的 Δiter_total(B−A) 都 < 0，且均值 ≤ −10% → 速度有效。
- 质量：ΔPSNR 均值 ≥ −0.171 dB（沿用 S1 守卫）。
- 两项都满足，才建议把它设为默认值；否则只登记。

## 6. 停止条件
4 个 run 跑完即停，不追加。
