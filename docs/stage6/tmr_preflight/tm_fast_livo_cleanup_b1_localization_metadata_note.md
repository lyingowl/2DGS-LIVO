# B1 定位资格补证：Dynamic01 原始 bag 元数据与前 30 s header（只读）

只读补证，未启动 ROS master/任何节点、未 `rosbag play`、未回放、未改源码/预注册/plan。机器结果：`output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/localization_metadata_review.json`。

**结论：定位仍为 `unverified`。** 本补证用对原始 bag 的直接观测替代了 `localization_qualification.json` 所依赖的历史说明（该文件本身未修改）：**真值流本身有效、时间基可用、前 30 s 覆盖完整**；但 **VRPN/UGV→IMU/LiDAR 刚体外参在本地任何 bag/config/文档中都不存在**，且**前端位姿话题不是源时间戳**，因此仍不能算 ATE。两项都不阻塞 B1 地图计数与耗时。

## 实际命令

```bash
/usr/bin/python3 - <<'PY'
import rosbag
from rospy import Time as RT
b = rosbag.Bag('/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag','r')
s = b.get_start_time()
b.get_type_and_topic_info()                                  # 话题/类型/条数
b.read_messages(topics=[...], start_time=RT.from_sec(s),
                end_time=RT.from_sec(s+30.0))                # 逐条 header.stamp/frame_id/seq
PY
```

`rosbag` 是 ROS Noetic 的 Python API；未调用 `rospy.init`，未连接 master。bag sha256 沿用 A1 `node_summary.json`（`a32001be…`，本次未重算）。

## 直接观测

bag：175.16 s、175337 条、起始 `1732437229.39962`；**无 `/tf`、`/tf_static`**。前 30 s = `bag start .. start+30.0`（A1/B1 都是 `rosbag play --duration 30 <bag>`，无 `--clock`、无 `-r`）。

| 话题 | 帧/child | 前30s条数 | 频率 | 首/末 header stamp | stamp−record |
| --- | --- | --- | --- | --- | --- |
| `/vrpn_client_node/UGV/pose` | `world`（PoseStamped，无 child） | 8566 | 285.6 Hz | 1732437229.406542 / 1732437259.396563 | −0.08 ms |
| `/livox/mid360/lidar` | `livox_frame` | 300 | 10.0 Hz | 1732437229.341162 / 1732437259.241580 | −100.85 ms（扫描起点 vs 记录完成） |
| `/livox/mid360/imu` | `livox_frame` | 6000 | 200.0 Hz | 1732437229.399543 / 1732437259.394288 | −0.077 ms |
| `/camera/imu` | `camera_imu_optical_frame` | 5999 | 200.0 Hz | 1732437229.406020 / 1732437259.404246 | +5.17 ms |
| `/odom` | `odom_combined → base_footprint` | 600 | 20.0 Hz | 1732437229.407018 / 1732437259.356852 | −0.056 ms |

传感器与真值的 header 同一 2024-11-24 时基（`1732437xxx`），stamp 单调、无重复、无跳跃。`/odom` 是另一套局部坐标（x≈3.07、y≈3.97、z≈29.97），来源未说明，本轮不用作真值。

### VRPN 有效性 / 覆盖

- 8566 条、285.6 Hz；位置全部有限；四元数模长误差 0 条越界；**无符号翻转**；相邻角步长 max 1.902°、p99 0.48°。
- 轨迹为平面运动：z∈[0.818, 0.858]，x∈[−2.875, 2.952]，y∈[−1.327, 1.315]。
- 首样本：pos=(2.951865, 1.315319, 0.857548)，quat_xyzw=(−0.003379, 0.000354, 0.011721, −0.999926)；末样本：pos=(−0.548943, −1.326889, 0.838894)，quat_xyzw=(0.010276, −0.002183, −0.996632, −0.081329)。
- 间隔呈突发式：stamp 间隔 p50 0.019 ms、p95 10.00 ms、max 69.94 ms；>50 ms 仅 1 处、>20 ms 14 处；每 100 ms 桶 18–36 条（中位 29）。
- 结论：30 s 内每个 100 ms 桶都有样本，**±50 ms 容差下基本全覆盖，唯一长缺口 70 ms**；若最终冻结 50 ms 容差，该缺口需在预注册里给出插值/丢弃规则。

## frame / child 约定

- 真值只有 `frame_id=world`，PoseStamped 无 `child_frame_id`；刚体身份只在话题名 `UGV` 里。
- 传感器帧：LiDAR/IMU `livox_frame`、相机 IMU `camera_imu_optical_frame`、轮式 odom `odom_combined→base_footprint`。
- bag **没有 TF**，没有 `world→livox_frame` / `world→UGV` 的静态变换；FAST-LIVO2 运行时只有 `camera_init→aft_mapped`，`camera_init` 在首帧 LiDAR 处初始化。
- 因此"world 与 camera_init 的关系"和"UGV 刚体到 IMU/LiDAR 的安装关系"都不在数据里。

## 标定/配置检索

| 项 | 结果 |
| --- | --- |
| LiDAR→MID-360 内置 IMU | **有**：`config/m3dgr_mid360.yaml` `extrinsic_T=[-0.011,-0.02329,0.04412]`、`extrinsic_R=I` |
| LiDAR→D435i 相机 | **有**：同文件 `Rcl/Pcl` |
| VRPN/UGV→IMU/LiDAR 刚体 | **未查到**：`config/`、`launch/`、`src/`、`include/`、`datasets/README.md` 全无 `vrpn|vicon|optitrack|UGV` 命中 |
| world→camera_init 初始位姿 | **无记录**：bag 无 TF，前端未保存首帧在 world 下的位姿 |
| 既有文档 | `docs/dataset_registry.md:64,88` 明确写 VRPN 坐标变换/时间关联/覆盖未验证 |

## 时间基与前端输出（本轮新增的直接证据）

1. 真值/传感器 header 与 bag record 同钟：各自 header 与 bag record 的差在 ±0.1 s 内（LiDAR 的 100.85 ms 是扫描起点与记录完成的差），**VRPN 与传感器源时间配对在原理上可行**。
2. A1/B1 播放均无 `--clock`、`use_sim_time:=false`，所以运行期 `ros::Time::now()` 是墙钟（A1 为 `1793000xxx`），**不是 bag 的 2024 时基**。
3. `/aft_mapped_to_init` 用 `ros::Time::now()` 打戳（`LIVMapper.cpp` `publish_odometry`），是发布时刻而非 LiDAR 观测时刻 → **不能直接用它与 VRPN stamp 配对**。
4. 现成替代路径 **不可直接用**：`evo/pose_output_en` 会写 `LidarMeasures.last_lio_update_time`（`LIVMapper.cpp:391-412`），但该字段在本检出只在首帧 `<0` 时赋值（`:960/:1023`），逐帧赋值 `:1103` 被注释（git HEAD `b145cbd` 亦为注释）→ 导出时间戳预计为常数，**不能当 source-time 轨迹**。未运行验证，仅静态读码。

## 资格判定

- **已有具体证据**：真值流有效（有限、四元数正常、平滑、平面）、前 30 s 覆盖完整、时间基与传感器同钟；这些足以支持"VRPN 可作为源时间真值候选"。
- **仍缺**：①UGV 刚体到 IMU/LiDAR 的外参；②world→camera_init 的对齐（缺①时欠定）；③前端位姿的源时间戳（现有导出不可用，需要新增记录或小改码）；④mocap 采样语义（stamp 是接收端发布时间，非独立核验的捕获时刻）。
- 判定：**定位（ATE/漂移）仍未验证**；B1 地图计数与耗时不受影响，可以在报告中如实标 `unverified`。本轮不做标定，也不据此运行 ATE。

## B1-L 时间原点核对（只核原点）

- Coder note 的 `9.343–16.825 s` 与独立 note 的 `21.798–29.281 s` 是**同一 CLOCK_MONOTONIC 区间**（`72909.343–72916.825 s`），只是零点不同：Coder 零点 = `72900.000 s`（60 s 整边界），独立 note 零点 = 首条 status 发布 `72887.545 s`，偏移 **12.455 s**（`9.343+12.455=21.798`，`16.825+12.455=29.281`）。
- 顺带（仅原点相关）：Coder 的 `17.142 s` 在该零点下为 `72917.142 s`，等于最后一条收到 status 的源 `recv_mono_ns`（非回调时刻）。未重做或改判 B1-L。

## 未做

未回放、未启动 ROS 图、未查 TF 数据库、未重算 bag hash、未调用其它模型/子代理、未修改既有预注册/源码/plan/其它报告；仅新增本 note 与 `prepare/localization_metadata_review.json`。
