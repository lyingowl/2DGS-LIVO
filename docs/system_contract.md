# 系统合约（阶段 0）

本文档用于冻结后续阶段的输入接口、坐标系约定、时钟约定与前端动作语义。当前内容基于工作区中的 ROS 桥接代码、标定文件和已有阶段 0 产物整理，属于“可执行的当前合约”，不是对未来算法有效性的证明。

## 1. 目标输入话题

| 话题 | 消息类型 | 预期用途 | 当前代码默认值 | 备注 |
|---|---|---|---|---|
| /rgb_img | sensor_msgs/Image | RGB 输入，供 GS 主循环训练与渲染 | /rgb_img | 默认通过 `ros_bridge.py` 订阅 |
| /aft_mapped_to_init | nav_msgs/Odometry | 里程计/位姿输入，转换为世界到相机变换 | /aft_mapped_to_init | 作为 `T_world_from_odom` 的来源 |
| /cloud_registered | sensor_msgs/PointCloud2 | 当前配准帧点云，供 LiDAR 证据与动态体素生成 | /cloud_registered | 当前代码核查结果表明它是当前配准帧，而不是累计地图 |

## 2. 当前已确认的语义

- `/cloud_registered` 不是 FAST-LIVO2 的累计地图；在当前代码路径下，它是“当前配准帧”的世界系点云，`frame_id` 需要以实际 bag/rosbag 运行时记录为准。
- `/rgb_img`、`/aft_mapped_to_init`、`/cloud_registered` 都是阶段 0 约束的前端输入；后续算法必须对这三个输入保持同一接口名称与消息类型。
- 当前 ROS 桥接默认使用 `header` 时间作为对齐基准；若需要更严格的源时间关联，必须显式开启 `time_alignment_mode` 与 `time_offset_sec` 并记录结果，而不能把发布时间与传感器源时间混为一谈。

## 3. 坐标系与变换约定

- 参考标定文件：`config/pinhole_m3dgr.yaml`。
- 参考相机外参：`T_lidar_camera`，当前配置给出的是 **LiDAR 到相机** 的固定变换（把一个 LiDAR 系下的点映射进相机系），命名遵循 `T_A_B`: `p_B = T_A_B @ p_A` 的约定；当前桥接代码使用它在位姿变换中构造 `T_world_camera`。
  - 本条修正了此前文档中的错误表述（曾写作“相机到 LiDAR 的固定变换”，与下方公式方向相反，二者不能同时成立）。已用 FAST-LIVO2 自身证据裁决：其 `config/m3dgr_mid360.yaml` 在 `Rcl`/`Pcl` 字段上方显式注释 `# LidarToCamera`，`vio.cpp` 中 `Rci = Rcl @ Rli; Pci = Rcl @ Pli + Pcl`（即 `p_cam = Rcl @ p_lidar + Pcl`）与本项目 `T_lidar_camera` 的旋转/平移分量逐元素一致（数值闭环见 `docs/stage0/calibration_closure.json` 的 `T_lidar_camera_extrinsic.fastlivo2_cross_check`，`rotation_max_abs_diff = translation_max_abs_diff = 0.0`）。
- 当前实现采用的约定为：
  - `p_cam = T_lidar_camera @ p_lidar`（齐次坐标，LiDAR 系 -> 相机系）
  - `T_world_camera = T_lidar_camera @ inv(T_world_from_odom)`
  - 这意味着 odom 输入被解释为“世界到 LiDAR/传感器基准”的变换，而最终的 GS 训练相机位姿为“世界到相机”。
  - 注意：`T_world_camera` 虽然命名遵循 `T_A_B`: `p_B = T_A_B @ p_A` 的方向（`p_camera = T_world_camera @ p_world`，即世界到相机的视图变换），但其构造中使用的 `T_world_from_odom` 是按标准 ROS Odometry 语义（父系 `camera_init` 下子系 `aft_mapped` 的位姿，`p_world = T_world_from_odom @ p_lidar`）直接搭建的——两种局部相反的命名方向在这条链路中被组合使用。本轮 S0.2 的审计范围仅限 `T_lidar_camera` 本身的方向文字与公式一致性（plan.md 6.3.4），未重新审计这一更广的命名约定不一致问题，留待后续文档清理项处理。

## 4. 时间约定

- `ros_bridge.py` 中把图像/里程计/点云各自保留三类时间字段：
  - `header_ts`：消息头时间
  - `odom_header_ts`：位姿消息头时间
  - `recv_ts`：接收时刻
- 当前默认对齐模式为 `header`，即以消息头时间进行同步；其他模式（`recv`、`offset`）只作为显式配置项，不应被当作默认事实。
- 由于 FAST-LIVO2 当前对三个输入统一使用发布时间，阶段 0 仍把“源时间对齐”视为未完全验证，而不是直接假设已成立。

## 5. 前端动作语义

本阶段只冻结“前端动作层级”，不把其作为算法有效性的证据。

1. 保护未来残差/插入：
   - 先阻止未来 scan-to-map 残差与新地图插入；这属于前置保护层。
   - 该层级可回滚，且不等于历史地图已清理。

2. 清理历史地图动态点：
   - 最终目标必须同步删除 FAST-LIVO2 历史地图中的动态点。
   - 这里的删除对象必须明确区分几何 voxel、叶节点、单点，以及对应的平面统计量重建与 feature 生命周期。

3. 动态体素与 confidence：
   - 动态体素应遵循明确的 confidence、TTL 与空消息/坐标系不匹配处理策略。
   - 进入阶段 4 后，才允许把动态体素作为 GS 保护与历史地图删除的核心证据。

## 6. 阶段 0 结论

- 话题名称、消息类型、主坐标系和标定已经冻结到当前工作区内；
- 真实 bag/rosbag 中的字段、频率和单帧点数仍需运行时记录；
- 源时间、坐标系重定位和历史地图删除的安全策略仍属于待验证项，不能被当成已完成结论。
