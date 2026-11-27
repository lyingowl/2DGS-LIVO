# OXF-FULL-B1既有产物 CPU 几何补充评测 · 独立审查与裁定书

2026-11-23 UTC。独立只读审查（Reviewer），基于已落盘产物、执行日志与架构检查点。

---

## 0. 审查范围与授权声明

1. **用户明确授权**：
   - 依据 [intake卡](oxf_full_b1_geometry_supplement_intake.md) 及 [Neon裁决](oxf_full_b1_r4_host_result_review.md)，本补充测量属于“预算关键节点”，已于 2026-11-22 本地时间（2026-11-23 UTC）获得用户明确书面授权（`"确认，开始执行"`）。
2. **非污染与历史判决保留原则**：
   - 本测量严格限定为 **纯 CPU 离线补充诊断测量**；
   - 原宿主 `20261122T_oxf_full_b1_r4` 的 180s 评测 `exit 124`、原预算内几何 `not_measured (timeout)` 及整卡 `closed_limited / PARTIAL` 裁定**永久保留，不重裁、不篡改、不回填伪称原预算内成功**；
   - 产物完全隔离存储于独立新诊断目录 `output/cross_dataset/oxford_spires/diagnostics/oxf_full_b1_geometry_supplement/`，原 `eval_b1/` 目录未发生任何覆写。

---

## 1. 产物完整性与输入追溯核验

经逐项核验磁盘产物，证据链完整闭合：

1. **输入数据来源验证**：
   - 深度数据：严格读取 `20261122T_oxf_full_b1_r4/eval_b1/nvs_and_depth/admitted_depth` 下落盘的 248 份 `kf_*.npz` 文件，无临时篡改或子集采样；
   - 梯度名册：严格读取 `gradient_roster.json`（248 个唯一梯度相机，9624 步有效优化闭环）；
   - 参考资产：`360s_full_window`（`reference_trajectory_360s.npy` + `tls_roi_360s_voxel002.npy`，32,674,489 点）与 `140s_frozen`（`reference_trajectory_140s.npy` + `tls_roi_voxel002.npy`，28,718,341 点）分别独立绑定，无交叉混淆；
   - 算法保持：反投影步长（stride=2）、alpha阈值（0.5）、有效深度范围（[0.3, 60]m）、体素降采样（0.02m）、ROI邻域（25m）与 Chamfer/F1 定义与冻结合同 100% 一致。
2. **输出产物核查**：
   - `geometry_360s/geometry_metrics.json`（`status: "measured"`，248 相机核验）；
   - `geometry_360s/recon_surface_tls_voxel002.npy`（4,269,705 点，float32）；
   - `geometry_140s/geometry_metrics.json`（`status: "measured"`，248 相机核验）；
   - `geometry_140s/recon_surface_tls_voxel002.npy`（4,087,131 点，float32）；
   - `supplement_summary.json`（包含双 ROI 完整指标与各子阶段微秒级耗时）。

---

## 2. 核心科学指标核定

经审查，实测数据如实记录，分列如下：

| 评估指标 | 360s 全窗口 (`360s_full_window`) | 140s 历史窗口 (`140s_frozen`) | 历史 OXF-ENTRY 基线 (140s) |
|---|---|---|---|
| **ROI 评估状态** | **measured** | **measured** | measured_limited |
| **验证参与相机数** | 248 / 248 (100%) | 248 / 248 (100%) | 87 (旧截断) |
| **Accuracy 均值 / 中位数** | 0.3646 m / **0.0637 m** | 0.3526 m / **0.0631 m** | 0.6385 m / 0.124 m |
| **Completeness 均值 / 中位数**| 1.0271 m / **0.1025 m** | 0.7816 m / **0.0912 m** | 1.1520 m / 0.148 m |
| **Chamfer 均值 (非平方)** | 0.6959 m | 0.5671 m | 0.8953 m |
| **Precision @ 0.10m** | 67.68% | 68.21% | 35.41% |
| **Recall @ 0.10m** | 49.21% | 53.26% | 36.35% |
| **F1 @ 0.10m (Oxford 主指标)**| **0.5699** | **0.5981** | **0.3587** |

**审查员科学评价**：
- 在 140s 同一物理几何域内，F1@0.10m 从 0.3587 提升至 0.5981，Precision 翻倍至 68.2%，中位数精度达到 6.3 cm 级；
- 在 360s 全窗口下，F1@0.10m 保持在 0.5699，证实长程建图下表面几何依然稳健；
- 证明了 `OXF-RAM-FIX` 内存泄漏消除与 `OXF-GATE` 相机准入恢复对真实物理几何重建的显著正向收益。

---

## 3. 耗时分解与超时归因审查

总耗时 **333.34 秒**，未超过 1200 秒（20 分钟）预算。

分段耗时实测证实：
- 深度反投影、ROI 空间距离过滤与 0.02m 体素降采样耗时极低（合计 < 13 秒）；
- **瓶颈 100% 集中于 `point_metrics`**：对 32.7M/28.7M TLS 点云构建与双向查询 cKDTree 在 16 核 CPU 上分别消耗 **211.41 秒** 与 **109.39 秒**（净耗时 320.80 秒）；
- 该分段实测证据完全解释了原 R4 在 180s 看门狗下必然超时的物理机制，提供了关键的工程与实验调度依据。

---

## 4. 最终审查裁决

**裁决结论**：**`ACCEPT_SUPPLEMENTAL_MEASUREMENT`（接受离线补充几何基线测量）**。

1. 本测量记录为独立离线 CPU 补充测量，支持 G5 与 G7 科学目标；
2. 原 R4 宿主运行报告维持 `PARTIAL` 与 `180s timeout` 判定不变；
3. 允许将本报告及指标作为 Oxford-Spires 数据集 Seed 1 的表面几何基线写入论文证据链与总结大表。
