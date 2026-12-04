# 独立审查记录 — FRONT-ZERO-R1

- **审查方式**：独立只读 Codex CLI 审查（`codex_ask`，`effort="medium"`，核验 `scripts/front_zero_r1/*` 与 `research/experiments/closed/FRONT-ZERO-R1/{summary_table.csv,summary.json}`），配合单元与一致性自动校验。
- **审查结论**：**`PASS WITH ERRATA`**（零核心 SLAM 文件改动；零语义先验；`summary_table.csv` 全部 24 行与归档 `summary.json`、`Z0_parity`、`Stage 5A` 重规划留档口径一致）。

## 核验要点

1. **隔离边界与零语义约束**：
   - `code_metrics.py` 验证核心仓库 `train_slam.py`、`scene/*`、`ros_bridge.py`、`replay_bridge.py` 及 `/home/zcyf/Project/FAST_LIVO2_ws` **零改动**。
   - 全流程禁用 HOG / LR-ASPP / YOLO 及任何类别标签，仅使用补丁光度/NCC、LiDAR 点面平面一致性、以及零语义 `utils/cred_dynamic.py` + 因果 2DGS 渲染几何深度/不透明度冲突。
2. **数值与几何正确性**：
   - `test_zero.py` 实测通过全部 4 组测试：Cauchy 软降权与精确零剔除分支顺序、Oxford `EquidistantCamera` 至 `360×270` 针孔去畸变重投影精度（`<= 1.0 px`）、`Camera(R=Rcw.T, T=Pcw)` 离轴投影与 `diff_surfel_rasterization` 轴向深度一致性（`<= 0.03 m`, `alpha >= 0.85`）、以及 Unix socket 严格因果校验（回溯时间戳触发 `RuntimeError` 与 `causal_violations == 1`）。
   - `Dynamic02/Z0_parity` 实测相对 `FRONT-BASE-R1` `A_raw` 差异为 `0.0302 cm <= 0.05 cm`。

## 非阻断勘误（Non-blocking Errata）

1. **`ERRATA-Z1`（`vio.cpp` 满 30 帧特征替换顺序）**：当 `pt->obs_.size() >= 30` 时，`updateVisualMapPoints` 先调用 `deleteFeatureRef` 再检验接续补丁 `final_mse`；若该替换被拒收，特征观测数会少 1。
2. **`ERRATA-Z2`（`voxel_map.cpp` 根节点平面保护与空匹配权重重置）**：`Z2_lio_vio_robust` 对未匹配点的静态平面体素检验仅查看八叉树根节点 `plane_ptr_`（漏过已细分成熟子平面）且与紧密 Cauchy `c=2.0` 耦合，共同导致 `Oxford_keble_04` 跳过 `1.52M` 点及 ATE `+17.36%` 失败；另当 `ptpl_list_` 为空提前退出时未显式重置 `zero_lio_eff_weight_sum = 0.0`。
3. **`ERRATA-Z3`（`LIVMapper.cpp` 单次先验渲染时基）**：`Z3_2dgs_prior` 按每帧 IMU 预积分预测位姿渲染一次不可变先验并同时供给 LIO 与随后的 VIO；当 LIO 修正量较大时，VIO 以滤波后位姿投影回预积分深度缓冲会在物体边缘引入微米-像素级视差。
4. **`ERRATA-Z4`（`Dynamic03` / `Oxford` 2DGS 门限稀疏度）**：室外 `alpha >= 0.85` 在 8 步/关键帧与 `320×240` 下较为保守，导致 `Dynamic03` 仅触发 `268` 次激光剔除（`0` 次 VIO 冲突），`Oxford` 为 `0` 次误剔（确保静态零退化）。
