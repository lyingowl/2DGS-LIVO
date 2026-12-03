# FRONT-BASE-R1 预注册：多序列 FAST-LIVO2 定位基线与零语义动态误差拆解

- **实验编号**：`FRONT-BASE-R1`（`G10`，[goal_tree.md](../../research/goal_tree.md)）
- **状态**：`closed`（纯 CPU 隔离回放诊断，18/18 臂 `exit=0`，0 核心 SLAM 修改，0 GPU，不接 2DGS 后端）
- **Architect 落点**：[front_base_r1_landing.md](../arch/front_base_r1_landing.md)

## 1. 待回答的核心问题

在彻底放弃语义分割、转向“零语义 LiDAR 自由空间/持久化 + 收敛静态 2DGS 渲染先验反哺 FAST-LIVO2 ESIKF”的双向闭环路线前，先用严格一致的因果回放定量回答四个问题：
1. 在三条动态序列（M3DGR `Dynamic01`、`Dynamic02`、`Dynamic03`）与一条静态护栏序列（Oxford Spires `keble_04`，前 `300 s`）上，原始 `FAST-LIVO2`（`LIVO`）与纯激光惯性（`LIO-only`）的真实 `ATE` / `1 s RPE` 差多少？视觉分支在每条序列上是**净增精度还是净增漂移**？
2. 解除 M3DGR 半分辨率限制（`scale: 0.5 → 1.0`，即 `320×240 → 640×480`）与收紧视觉光度外点阈值（`outlier_threshold: 1000 → 150`）分别如何影响动态定位误差与滤波耗时？
3. 在不改动任何估计器数值的条件下，动态序列与静态序列的 **LiDAR 点面残差尾部**（未匹配率、`P90`/`P99`、`|r| > 0.05/0.10/0.20 m` 比例）与 **VIO 光度残差尾部**（`err > 78/150/300/1000` 比例）差异有多大？
4. 哪些序列在原始 `FAST-LIVO2` 上确实存在可支撑 Round 2 冲刺 **`动态 ATE 降 ≥ 10%、静态恶化 ≤ 3%`** 的主战场空间？

## 2. 数据集与冻结实验分组

| 序列 | 角色 | 输入包与真值 | 时长上限 | 传感器与 GT 类型 |
|---|---|---|---|---|
| `Dynamic01` | 动态 1（室内行人近距遮挡） | `Dynamic01.bag` / `Dynamic01.txt` | 全段（约 `175 s`） | MID-360 + D435i，6-DoF 动捕 GT |
| `Dynamic02` | 动态 2（室内行人 + 站定者） | `Dynamic02.bag` / `Dynamic02.txt` | 全段（约 `150 s`） | MID-360 + D435i，6-DoF 动捕 GT |
| `Dynamic03` | 动态 3（室外广场人群与电动车） | `Dynamic03.bag` / `Dynamic03.txt` | 全段（约 `284 s`） | MID-360 + D435i，位置真值（RTK，单位四元数） |
| `Oxford_keble_04` | 静态护栏（室外庭院静态） | `bag0.bag` / `gt-tum.txt` | 前 `300 s` | Hesai Pandar + Alphasense cam0，6-DoF GT |

### 实验分组（零语义、同回放二进制、同外参、同滤波状态时钟）
- **M3DGR（`Dynamic01/02/03`）5 臂**：
  1. `A_raw`：原始配置（`scale=0.5` [`320×240`], `outlier_threshold=1000`, `img_en=1`, `front/publish=false`）；
  2. `B_lio`：纯激光惯性（`img_en=0`, `front/publish=false`）；
  3. `C_th150`：半分辨率收紧视觉阈值（`scale=0.5`, `outlier_threshold=150`, `front/publish=true`）；
  4. `D_fullres_th1000`：原生 `640×480` 默认阈值（`scale=1.0`, `outlier_threshold=1000`, `front/publish=true`）；
  5. `E_fullres_th150`：原生 `640×480` 收紧阈值（`scale=1.0`, `outlier_threshold=150`, `front/publish=true`）。
- **Oxford Spires（`Oxford_keble_04` 前 `300 s`）3 臂**：
  1. `A_raw`：原始配置（`scale=1.0` [`1440×1080`], `outlier_threshold=78`, `img_en=1`, `front/publish=false`）；
  2. `B_lio`：纯激光惯性（`img_en=0`, `front/publish=false`）；
  3. `C_th150`：`scale=1.0`, `outlier_threshold=150`, `img_en=1`, `front/publish=true`。

## 3. 评测口径、不变量与退出准则

1. **统一共同 10 Hz 时钟**：所有同序列分组取共同有效 10 Hz 时间格网（相邻状态间隔 `<= 0.25 s`），使用固定尺度 SE(3) Umeyama 对齐计算 `ATE RMSE (cm)`、`ATE median / P95 (cm)` 与 `1 s` 世界对齐平移 `RPE RMSE (cm)`（适用全部 4 序列含 RTK 位置真值 `Dynamic03`）；对非退化 6-DoF 序列（`Dynamic01/02/Oxford`）报告机体系旋转 `1 s RPE (°)`（位置真值 `Dynamic03` 记 `NA`）。
2. **零改动复算一致性校验**：`Dynamic02` 的 `A_raw` / `B_lio` / `C_th150` 必须与 `FRONT-DYN-R1` 归档（`14.1473 / 13.7367 / 13.8820 cm`）一致（容差 `<= 0.05 cm`，验证只读诊断补丁不扰动滤波器数值）。
3. **无静默失败**：记录全部退出码、最大时间间隙、尾部缺失时长、空视觉更新次数、滤波 `P50/P95 ms` 与 LIO/VIO 零语义残差分布。
4. **退出与复核**：独立只读复核把关数据与口径；残留 ROS/回放进程 `0`；结案产出统一多序列基线主表与 Round 2 零语义设计建议（不直接在本轮修改核心 SLAM 或 2DGS）。
