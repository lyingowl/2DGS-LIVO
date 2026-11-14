# P0-G：C4.3 几何证据可行性盘点

状态：**passed_with_gap（CPU ≤30 min，0 新训练，0 新渲染，0 GPU）**。  
范围：只索引已审 TB-N1/N2 产物路径；不重审数值、不读 checkpoint 张量。  
产物：`output/graduation/geometry/artifact_inventory.csv`、`inventory_summary.json`、本文件；索引脚本 `build_inventory.py`。

## 1. 实际盘到的产物

| 类别 | 是否存在 | 数量/形式 | 说明 |
|---|---|---:|---|
| 冻结源码 | 是 | 2 套 source tree | TB-N1/N2；只读 |
| early snapshots 500/1000/2000 | 是 | **18** 个 `.pth` | 6 臂 × 3 节点；**未读张量** |
| terminal checkpoints | 是 | **6** 个 `.pth` | I/N、I2/N2/N3/I3；**未读张量** |
| camera cache | 是 | **1,414** 个 `.npz` | `image, R, T, meta`；**无** predicted depth/normal |
| RGB eval visuals | 是 | **384** PNG | render / GT / diff / person mask |
| LiDAR reference depth | 是 | **486/488** keyframes | `lidar_depth` 240×320、`lidar_cloud_ts`、`lidar_depth_dt`、pose；2 个文件缺 `lidar_depth` |
| K / pose / 时钟 | 是 | `slam_cfg.json` + keyframe npz + lifecycle CSV | K 与 source header 时间链可核 |
| 人工 mask | 是 | 40 帧（D01） | 36 train / 4 test；只证可见时刻二维类别 |
| predicted normal maps | **否** | 0 | eval wrapper 未持久化 |
| predicted depth maps | **否** | 0 | eval wrapper 未持久化 |
| surface / planarity reference | **否** | 0 | 2D surfel 无厚度轴；LiDAR 只给深度采样 |

`gaussian_renderer` 在渲染时确实会产生 normal/depth/alpha/distortion 等辅助量，但现有 TB-N1/N2 eval 包装只导出 RGB、GT、绝对差和 person mask，辅助图被丢弃。

## 2. 可行性判断

### 2.1 零 GPU 不可完成新几何评分

仅有 checkpoint 时，要得到 predicted normal/depth 必须重新调用 renderer；该路径通常需要 GPU。因此：

- **不能**把 P0-G 写成“零 GPU 几何评分已完成”。
- 不因缺证补 GPU 探针；本轮不启动渲染。
- 本轮可交付的是索引、缺口和后续最小预算，不是角度/深度分数。

### 2.2 已具备的参考侧

若未来另行授权，可预注册的参考侧为：

- 预测 normal/depth 来自指定 checkpoint 与指定相机；
- LiDAR reference depth 来自 `output/s6/r3q0_ctl001/replay/keyframes/*.npz` 的 `lidar_depth`；
- 共同可见域需按 K/pose、正深度、遮挡与 coverage 逐像素判定；
- 角度口径必须显式写 `acos(clamp(abs(dot)))` 的无向形式，并先标定方向；否则法向正负号会制造假误差；
- 深度残差同时报绝对与相对（按参考深度归一），并报匹配分母/覆盖率；
- 静态域来自冻结 mask/身份，动态与 unknown 不计入分母；
- 输入与训练同源时只能叫**一致性**，不能叫独立几何精度；
- 2D surfel 没有物理厚度轴，2D 尺度不能当厚度；平面离散度还需要独立表面参考。

这些是后续预注册要点，不是本轮执行结果。

### 2.3 证据缺口

1. 没有持久化的 predicted normal/depth，无法离线直接评分。
2. 没有独立表面/平面参考，无法评厚度或平面离散度。
3. 40 帧人工 mask 只覆盖二维可见时刻的局部类别；不能外推为 3D 永久静态/动态真值。
4. 早期/终点 RGB 配对存在，但 normal/depth 配对不存在；必须从 checkpoint 重渲染才能配对。
5. 几何评分若使用与训练同源的 LiDAR depth，只能证明一致性；独立精度仍需外部参考。GPU 渲染 predicted maps 不会自动产生该独立参考。

### 2.4 最小预算（仅估算，未执行）

- 需要重渲染的状态：18 个 early + 6 个 terminal = **24** 个 checkpoint。
- 视角：每状态 fixed40 + early 22 ≈ 62 视图；合计 ≈ **1,488** 视图。
- 以 DYN-V1 端点评测 40 视图/3.2 s 的**量级**外推，净渲染约数分钟；加上 24 次 checkpoint 加载、normal/depth 导出与评分，保守按 **≤30 GPU-min** 申请。
- 该估算是预算量级，不是承诺；实际 CUDA/显存、checkpoint 兼容性和导出代码仍需另行授权与 CPU/GPU 门控。

## 3. 结论与负结果写法

- **P0-G 结论：现有已审产物不足以做零 GPU 几何评分；缺 predicted normal/depth，且缺独立表面参考。GPU 渲染只能得到预测图，不能生成独立 GT。**
- 后续若批准，GPU 渲染只能导出 predicted normal/depth，**不产生独立 GT**；独立表面/平面参考仍缺。角度/深度只能与同源 LiDAR 做一致性，不能称独立几何精度；不得把“早期 RGB 收益”改写成“几何精度已证”。
- C4.3 负结果/边界写法：早期 RGB 改善不证明 surfel 表面拟合、法向恢复或几何精度；几何证据仍待独立参考与授权渲染。
- 本轮未新增 GPU、未读 checkpoint 张量、未改任何旧冻结产物。
