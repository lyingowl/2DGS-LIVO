# FRONT-ZERO-R1 预注册：零语义紧耦合鲁棒 ESIKF 与因果静态 2DGS 先验反哺定位

- **实验编号**：`FRONT-ZERO-R1`（`G10` 对齐 `G15`，零语义双向闭环路线 Round 2）
- **状态**：`active / planned`（隔离工作副本 `output/graduation/front_zero_r1/ws`，`0` 核心 SLAM 编辑）
- **Architect 落点**：[front_zero_r1_landing.md](../arch/front_zero_r1_landing.md)
- **前序基线**：[FRONT-BASE-R1 报告](front_base_r1_report.md)（`18/18` 臂已闭环）

## 1. 待回答的科学问题

基于 `FRONT-BASE-R1` 揭示的物理瓶颈（室内 `Dynamic01/02` VIO 光度外点主导 2.4×–4.6× 误差拉升；室外 `Dynamic03` `640×480+th150` 视觉稀疏度最高但 LiDAR `>10 cm` 重尾高 10×；`Oxford_keble_04` 静态户外对过松视觉阈值敏感），本轮检验**完全零语义**的两级紧耦合机制：
1. **Z1（VIO 紧耦合 Cauchy IRLS + NCC 门控 + 地图写入保护）**：在原生分辨率（M3DGR `640×480`、`outlier_threshold=150`；Oxford `1440×1080`、`outlier_threshold=78`）下，是否在 `VIOManager::updateState` 注入补丁级 Cauchy 软方差膨胀（`R_eff = img_point_cov / w_i`）与接受步长一致的 MSE 地图过滤，即可在不退化为纯 LIO 的前提下压低室内外 VIO 漂移并守住静态护栏？
2. **Z2（Z1 + LIO 残差 Cauchy 软降权与动态体素保护）**：在 `VoxelMapManager` 引入零语义激光点面 Mahalanobis Cauchy 降权与高残差/成熟平面失配点体素保护，能否进一步降低 `Dynamic03` 室外定位误差？
3. **Z3（Z2 + 严格因果静态 2DGS 渲染深度/不透明度先验反哺）**：在 RTX 3060 6 GB（`<= 6144 MiB`）与渲染分辨率 `320×240`（Oxford 去畸变针孔 `360×270`）约束下，仅使用时刻 `< t` 观测增量维护并按 zero-semantic 可信度掩膜压制动态像素的静态 2DGS 地图，对第 `t` 帧前向预测位姿渲染可见性先验 `(d_2dgs, alpha_2dgs)`，将前景遮挡冲突（平滑高透明区域且 `d_2dgs - z_c > 0.25 m`）零剔除 LiDAR 外点并软降权 VIO 补丁，能否在 `Z2` 之上带来稳定且可复现的额外精度增益？
4. 三者是否满足项目总门槛：相对原始 `FAST-LIVO2`（`A_raw`）动态 `ATE` 降低 **`>= 10%`**（并透明对比强纯激光基线 `B_lio` 与 `E_fullres_th150`），且静态序列 `Oxford_keble_04`（前 `300 s`）恶化 **`<= +3.0%`**（`<= 3.7049 cm`）？

## 2. 数据集、继承对照与因子实验矩阵

### 冻结序列（同 `FRONT-BASE-R1`）
| 序列 | 角色 | 输入包与真值 | 时长上限 | 原始 `A_raw` 基线（`ATE` 原始 / 交叉杆臂） | 纯 `B_lio` 基线（原始 / 交叉杆臂） |
|---|---|---|---|---|---|
| `Dynamic01` | 动态 1（室内行人近距遮挡） | `Dynamic01.bag` / `Dynamic01.txt` | `400.0 s` | `14.7203 / 1.5341 cm` | `14.1576 / 0.5556 cm` |
| `Dynamic02` | 动态 2（室内行人 + 站定者） | `Dynamic02.bag` / `Dynamic02.txt` | `400.0 s` | `14.1393 / 1.3339 cm` | `13.7367 / 0.5625 cm` |
| `Dynamic03` | 动态 3（室外广场人群与电动车） | `Dynamic03.bag` / `Dynamic03.txt` | `400.0 s` | `17.5346 cm`（`E: 17.3289`） | `17.6103 cm` |
| `Oxford_keble_04` | 静态护栏（室外庭院静态） | `bag0.bag` / `gt-tum.txt` | `300.0 s` | `3.5970 cm`（`<= 3.7049 cm`） | `3.5044 cm` |

### 实验臂设计（全部零语义、`0` 核心 SLAM 修改）
0. **`Z0_parity`**（仅 `Dynamic02`，全部 `/front/zero_*` 关闭，`scale=0.5, th=1000, pub=false`）：验证默认关闭时与 `FRONT-BASE-R1` `A_raw`（`14.1393 cm`）偏差 `<= 0.05 cm`。
1. **`Z1_vio_robust`**（4 序列）：M3DGR `scale=1.0, outlier_threshold=150`；Oxford `scale=1.0, outlier_threshold=78`；`front/publish=true`；启用 `zero_vio_robust=true`（`zero_vio_ncc_thre=0.5`, `zero_vio_delta=10.0`）。
2. **`Z2_lio_vio_robust`**（4 序列）：`Z1` 基础上启用 `zero_lio_robust=true`（`zero_lio_cauchy_c=2.0`, `zero_lio_map_protect=true`, `zero_lio_map_res_m=0.10`）。
3. **`Z3_2dgs_prior`**（4 序列）：`Z2` 基础上连接本地锁步因果 2DGS 服务（`zero_2dgs_socket`，`zero_gs_alpha_thr=0.85`，`zero_gs_depth_gap=0.25`，`zero_gs_edge_thr=0.25`）。

## 3. 评测口径、因果硬约束与退出准则

1. **统一共同 10 Hz 时钟**：每条序列对 `A_raw` / `B_lio` / `E_fullres_th150`（或 `C_th150`）与 `Z1` / `Z2` / `Z3` 取共同有效 10 Hz 时间格网（`gap <= 0.25 s`），计算固定尺度 `ATE RMSE`、`1 s` 世界平移 `RPE`、6-DoF 旋转 `1 s RPE`；对 `Dynamic01`/`Dynamic02` 额外使用 `FRONT-BASE-R1` 冻结的**跨序列 `B_lio` 物理杆臂**计算真实刚体去杆臂 `ATE`（`Dynamic03` RTK 不做无约束三维杆臂拟合）。
2. **反作弊与有效激活检查**：逐帧记录 VIO 各门控拒收数（`ncc_rej`、`outlier_rej`、`prior_rej`）与有效权重和 `zero_eff_weight_sum`、VIO 回滚拒绝次数，以及 LIO 2DGS 零剔除数、地图跳过数与有效权重和，证实精度改善来自真正的误差门控与权重分配，而非变相关闭 VIO。
3. **严格因果与显存约束**：`Z3` 每次 `QUERY(stamp_ns)` 必须满足 `last_trained_stamp_ns < stamp_ns`（`causal_violations == 0`），同一时刻仅渲染一份不可变先验供 `handleLIO` 和 `handleVIO` 共享，仅在两阶段后验均完成后才以该帧后验状态更新 2DGS；2DGS 峰值显存严格 **`<= 6144 MiB`**。
4. **独立复核与收尾**：完成单元测试（投影/深度/Oxford 去畸变、因果 IPC、Cauchy/veto 数值）、独立复核、结案台账更新与本地提交（不 `git push`，残留进程为 `0`）。
