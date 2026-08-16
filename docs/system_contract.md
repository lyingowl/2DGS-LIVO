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
  - **S0.3 命名说明补充**：`T_world_camera` 与 `T_world_from_odom` 在本代码库中存在局部命名约定不一致，具体如下：
    - `T_world_camera` 按 `T_A_B` 约定命名，表示"世界到相机"的视图变换，即 `p_camera = T_world_camera @ p_world`。
    - `T_world_from_odom` 按 ROS Odometry 标准语义（父系 `camera_init`，子系 `aft_mapped`）构造，含义是 `p_world = T_world_from_odom @ p_lidar`，即"LiDAR 到世界"，方向与 `T_world_camera` 的命名规则相反。
    - 两者在公式 `T_world_camera = T_lidar_camera @ inv(T_world_from_odom)` 中被组合使用，数学上是正确的，但命名方向不统一。此问题仅作文档标注，当前实现代码**不作修改**；如需修改命名，必须作为独立任务处理，并同步更新所有调用点。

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

- 话题名称、消息类型、主坐标系和标定已经冻结到当前工作区内。
- 真实 bag/rosbag 中的字段、频率和单帧点数已通过 S0.1 实际运行记录（见第 7 节）；结论：/rgb_img≈20Hz、/aft_mapped_to_init≈20Hz、/cloud_registered≈40Hz（双 schema），`/rgb_img.frame_id` 恒为空字符串。
- 源时间、坐标系重定位和历史地图删除的安全策略仍属于待验证项，不能被当成已完成结论。

## 8. 图像缩放约定（S0.3 新增）

### 8.1 FAST-LIVO2 侧的 scale: 0.5

FAST-LIVO2 的相机配置文件（如 `config/m3dgr_mid360.yaml`）中包含 `scale: 0.5` 字段，其含义是 FAST-LIVO2 在发布 `/rgb_img` 前将原始图像（640×480）缩放为 320×240，同时内参按比例缩放（fx/fy/cx/cy 均乘以 0.5）。这个字段属于 FAST-LIVO2 内部处理参数，不出现在本项目的 `config/pinhole_m3dgr.yaml` 中。

### 8.2 本项目的处理方式

本项目 `ros_bridge.py` 接收 `/rgb_img` 消息时，直接使用消息头中的 `width`（320）和 `height`（240）作为图像尺寸，不再进行二次缩放。内参使用 `config/pinhole_m3dgr.yaml` 中的值（fx≈607.8，对应 640×480），运行时通过 `ros_bridge.py` 按实际接收图像尺寸（320×240）自适应缩放，得到生效内参 fx≈303.9。

**结论**：FAST-LIVO2 的 `scale: 0.5` 只需在来源文档中注明，本项目代码中不得再引入第二次 0.5 缩放。当前实现已正确处理（`ros_bridge.py` 按消息实际尺寸缩放），但历史 `slam_cfg.json` 记录了错误的未缩放内参（fx≈458.7），该 bug 已在 `docs/stage0/rev_baseline_errata.md` 中记录，修复列为 S1-preflight 强制步骤。

## 7. S0.1 运行时证据（Dynamic01.bag，2026-08-10）

本节记录 S0.1 实测结果，来源：`docs/stage0/dynamic01_runtime_topics.json`，单次运行、脏版 FAST-LIVO2（commit b145cbdd581…）。以下为已验收的运行时事实，不作为算法有效性证明。

### 7.1 话题频率与字段

| 话题 | 稳定窗口消息数 | 实测 Hz | 关键字段 |
|---|---|---|---|
| /rgb_img | 3466 | ≈20.0 | encoding=bgr8（100% 一致），分辨率 320×240，frame_id 恒为空字符串 |
| /aft_mapped_to_init | 3467 | ≈20.0 | frame_id=camera_init，child_frame_id=aft_mapped |
| /cloud_registered | 6933 | ≈40.0 | frame_id=camera_init，双 schema（见 7.2） |

背景假设（RGB≈30Hz、LiDAR≈10Hz）是原始传感器源频率，不是上表的 FAST-LIVO2 派生话题频率；两者不能互代，已在原始 JSON 中注明。

### 7.2 /cloud_registered 双 Schema

同一话题在同一 bag 回放中交替发布两种点字段布局，不是单一固定 schema：

- **LIO-only 帧**：字段 [x, y, z, intensity, normal_x, normal_y, normal_z, curvature]（pcl::PointXYZINormal），稳定窗口 3467 帧，点数 median≈5914，p95≈9411，max≈10512。
- **VIO-processed 帧**：字段 [x, y, z, rgb, normal_x, normal_y, normal_z]（自定义 PointXYZRGBWithNormal，FAST-LIVO2 本地未提交修改新增），稳定窗口 3466 帧，点数 median≈599，p95≈1572，max≈2112；约 1.1% 帧点数为 0。

`ros_bridge.py::pc_callback()` 已通过字段名探测（has_rgb / has_normals）正确解析两种变体，无需代码修改。

### 7.3 TF 链

全程仅观测到 camera_init → aft_mapped 一条变换；未观测到 world frame。t≈26–27s 附近存在最大平移/旋转步长峰值，成因未查，标注为无结论（详见 `docs/stage0/dynamic01_tf.yaml`）。

### 7.4 三类时间差（最近邻匹配，单位秒）

| 类别 | n | median | p95 | max |
|---|---|---|---|---|
| /rgb_img 与 /aft_mapped_to_init header 差 | 3466 | 8.98e-3 | 2.72e-2 | 3.60e-2 |
| /rgb_img 与 /cloud_registered header 差 | 3466 | 2.67e-5 | 4.48e-5 | 1.25e-3 |
| /rgb_img header 与本地接收时间差 | 3466 | 2.65e-4 | 3.89e-4 | 3.38e-3 |

以上是派生话题发布时间关系，不是传感器源同步证据（FAST-LIVO2 使用 ros::Time::now() 重写消息时间）。

### 7.5 已知限制

- 单次运行、单个 bag，未做重复实验或跨 bag 交叉验证。
- FAST-LIVO2 workspace 存在未提交本地修改，本次统计只对当前 dirty 版本成立。
- 未验证多次运行（重启/重定位）下 /tf 是否会出现其他 frame。
