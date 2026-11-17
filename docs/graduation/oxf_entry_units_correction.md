# OXF-ENTRY 单位元数据更正说明（derived note）

日期：2026-11-17 UTC。范围：仅解释 `eval_prep/references.json` 中一个历史字段名的
单位误标；不重算 NVS/TLS/FPS，不修改本轮任何测量、frame set、ROI 或拟合结果。

## 问题

`cross_dataset/oxford_spires/oxford_eval_prepare.py` 的 `_degeneracy()` 过去把所有输入
的轴对齐范围统一命名为 `bbox_extent_m`。三个调用点的坐标口径并不相同：

| 调用点 | 输入 | 旧字段值 | 实际口径 |
|---|---|---|---|
| `official_match`（官方 NVS train-only 拟合） | 官方 NVS `transforms_train.json` 的 cam0 位姿（n=9） | `3.515 × 5.355 × 5.633` | 官方 NVS **任意 gauge**，未缩放、未旋转 |
| `colmap_match`（COLMAP 交叉检查） | COLMAP gauge 位姿（n=12） | `0.669 × 4.709 × 4.291` | COLMAP **任意 gauge**，仅交叉检查 |
| `gt_match`（online→TLS 训练-only 拟合） | 87 个 online body 米制位置 | `66.051 × 59.981 × 6.349` | **米**（旧 `_m` 仅在此处正确） |

官方 NVS 的 `official_to_online.scale = 10.497582970845746` 是 Sim3 拟合尺度；
把上面的 `3.515 × 5.355 × 5.633` 乘以它，或把它旋转到 world 轴，都不能得出一个
合法的“米制 world-axis bbox”。它只是一个性质诊断量。

## 代码改动（仅影响未来运行）

- `_degeneracy(points, units='native_gauge')` 现在显式接收 `units`，只允许
  `native_gauge` 与 `metre`。
- 输出字段改为 `bbox_extent`、`bbox_extent_units`、
  `bbox_extent_axis_aligned_in_input_gauge`；不再输出容易被误读的 `bbox_extent_m`。
- 调用点：`_gt_fit` 传 `units='metre'`；官方 NVS 拟合与 `_colmap_crosscheck`
  传 `units='native_gauge'`。
- `ok_spread` 的数值判据（`sv[-1] > 1e-3` 且最大轴向范围 `> 0.5`）完全不变。
- Sim3/R/t、`official_to_online`、`colmap_to_online`、`online_to_tls` 数值不变；
  旧 `references.json` **不覆写**，本说明与 `derived/units_metadata_correction.json`
  只用于解释历史字段。

## 证据与边界

- 机器可读说明：`output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1/derived/units_metadata_correction.json`。
- CPU 测试：`output/cross_dataset/oxford_spires/integration/tests/eval_units_metadata_test.py`
  （非单位 scale fixture；旧/新 fit 数值逐项相等；旧 `references.json` 只读）。
- 边界：`native_gauge` 的范围不是米制建图覆盖，不能据此声称训练/评测帧在空间上
  重叠或分离；空间覆盖仍未量化。初审 Reviewer 将 `_m` 直读为米制覆盖的解释未被
  采纳，也不能为了与审稿一致而制造一个“3 米建图”结论。
