# AUDIT-18：源状态时间与 Gaussian-LIC 接口

## R0-T：记录有身份的源状态，先验证再计算 ATE

**结论**：可规划单臂 CPU 重放，但当前仅确认源码构建链无显式 CUDA，未运行二进制或检查动态库及实际 ROS 环境，故不能保证本机零 GPU 重放成功或耗时。新轨迹只能评价这次重放，不能修复旧 D01 历史 ATE 的 NA。不要只替换一行时间戳并宣称问题解决。

源码根 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2`。`LIVMapper.cpp` 的 `sync_packages` 在 ONLY_LIO 将 `m.lio_time` 设为扫描末点时间；LIVO 将扫描切到经 `img_time_offset` 和 exposure 修正的图像时刻，先 LIO 再 VIO。`processImu` 调 `Process2`，正常传播分支 `IMU_Processing.cpp:253,435` 以 LIO 的 `m.lio_time`（VIO 用 `m.vio_time`）作为传播终点并写 `last_lio_update_time`；然后 `handleLIO` 的 `StateEstimation` 更新 `_state` 并在 416 行发布 odom。LIVO 的 `handleVIO` 后续视觉更新同一状态并发布图像/点云，**不发布此 odom**。因此 odom 对应视觉更新之前的 LIO 状态，而非之后的 LIVO 状态。`last_timestamp_lidar` 在回调中记录最新到达的扫描 header，缓冲和异步处理使它不一定是当前状态时间；不能依据注释选它。

正常传播后 `last_lio_update_time` 是当前 LIO 源时间的合理候选，但 `Process2` 的 IMU 初始化和空 IMU 早退不会更新它（543 行起）；不能无条件相信。发布处应同时记录 `measures.back().lio_time`、`last_lio_update_time`、初始化/传播是否有效、LIO/VIO 状态类型及差值，检查初始化后的逐条一致性；不一致或无法证明传播时刻的记录排除并报数量。LIVO 配置 `img_time_offset: 0.1`，状态时间是修正后的图像时间，不能当作原始图像 header；时钟域与此修正需作为结果条件。

在独立实验副本的 `LIVMapper.cpp` 的 LIO 发布路径添加独立轨迹/旁路记录：每个实际发布状态生成单调 `state_id`，同一条记录含 `source_state_stamp`、`publication_stamp`（发布瞬间取一次）、`state_id`、状态有效性、模式、原 odom 位姿及 frame IDs；同时保留源候选诊断字段。若需要 ROS 轨迹话题，另发布带源 stamp 的独立话题，不覆盖现有 `/aft_mapped_to_init` 或 TF；原有 stamp 和消费者契约保持不变。只改 header 无法保留发布时钟，也不能消除源时间重复、不同状态同时间冲突；按 state_id 保留，输出重复/非单调及不同 pose 冲突，严禁静默去重。原发布 `camera_init -> aft_mapped` 的 `_state.pos_end/rot_end` 为 IMU 状态，名称不证明相机坐标；和 GT 刚体实际定义、外参方向及杠杆臂必须先核对，SE(3) 对齐不能消除旋转运动下错误的传感器外参。

CPU 定点测试覆盖：ONLY_LIO 扫描末时刻、LIVO 图像修正时刻及 LIO→VIO 先后、初始化/空 IMU 早退、重复源时间不同 state_id/pose、单条 source/publication 配对、保留原话题/TF 语义；用注入时钟的纯逻辑夹具，不依赖 GPU。实际运行先确认独立副本 catkin 编译、ROS/Livox 和所链接 OpenCV 等依赖可用，检查运行时是否加载 CUDA；再短段重放观测状态与两个时钟，确认后才整段。现有入口 `launch/mapping_m3dgr_mid360.launch`，可 `rviz:=false play_bag:=true`，使用隔离 ROS master/输出路径，记录新话题及旁路状态；避免覆盖 `Log/result`。原始包 `.../FAST-LIVO2/datasets/Dynamic01.bag`，GT `.../FAST-LIVO2/datasets/Dynamic01.txt`，完整前缀均为上述源码根；标定 `config/m3dgr_mid360.yaml` 和 `config/camera_pinhole_m3dgr.yaml`。该启动文件默认 `use_sim_time:=false`，发布时钟应注明墙钟；若启用仿真时钟需记录其定义。bag 首末、各传感器 header 与 GT 首末在同一源时钟域的证据及间隔、匹配覆盖率、冲突和外参均须核验，才可在预先固定的匹配规则下做无尺度 SE(3) ATE；报告起止与有效数量。不能按结果扫描时间偏移。

## Gaussian-LIC：在线基线最小契约

本地 `/home/zcyf/Gaussian-LIC/README.md` 的官方流程是先启动 `roslaunch gaussian_lic fastlivo2.launch`，再启动读取 bag 的 Coco-LIC；前端输入及标定需适配 D01。此 checkout `CMakeLists.txt` 构建 `gs_mapping`，明确依赖 CUDA、LibTorch、TensorRT、CUDA OpenCV，编译多个 `.cu`；`mapping.cpp` 四路订阅 `/points_for_gs`（PointCloud2）、`/pose_for_gs`（PoseStamped）、`/image_for_gs`、`/depth_for_gs`（Image），按点云源 stamp 对其余三路做 ±0.01 s 匹配。`gaussian.cpp` 将 pose 作为 camera-to-world，点云是世界系 XYZRGB 且要求变换至相机后正深度，depth 为米制 32FC1。README 依赖 `ckpt/Large_300.pth` 及 SPNet ONNX/TensorRT 构建，当前 `ckpt` 下未见该权重；环境、权重及引擎需实际核查。

建议功能域 `external_baselines/gaussian_lic/` 由同一 Coder 实现适配及测试，独立实验副本只加输入/固定身份导出和按指定相机渲染接口，不按审核轮次散落补丁。输入应明确 RGB、米制深度、世界系彩色点、camera-to-world 位姿、源时间、相机标定及身份，记录四路匹配/丢弃和前端来源；不能将现有 odom 直接冒充相机位姿。D01 标定应保持 320×240，fx=303.89886474609、fy=303.917633066405、cx=164.39886474609、cy=122.76660919189；验证目标渲染器真正使用非中心主点、像素约定与反投影一致。统一通过已记录外参从对应源状态求 T_wc，检查中心/边缘点正深度、重投影和逆变换；核实彩色点/深度生成、原始与修正时间以及是否引入同帧测试信息。

参考输入 `output/stage_sota/off_q1/inputs/train_manifest.json`、`fixed40_manifest.json`、`excluded_identities.json`，保留 manifest 中的 `source_time`、图像身份及 `w2c`，求逆为 T_wc；固定 40 及全部测试身份不得参与地图优化、初始化或深度补全的训练，按原固定相机、黑背景输出一图一身份，复用 `docs/arch/external_baseline_interface.md` 的逐图评分口径。在线系统原生 Coco-LIC 前端和固定已知位姿属于不同实验：分别记录输入、前端及预算，不混称端到端同条件。须确认指定相机渲染及测试身份排除能否实现，原代码自带选帧规则不能假定符合。

README 测试硬件为 RTX 3090/4090，**6 GB 峰值显存未知**。下一步在获得执行授权及依赖可用后，先以独立环境做短 D01 真实输入冒烟，观察初始化、四路对齐、CUDA 峰值显存、错误和丢帧，再决定是否开展完整基线；OOM 或缺权重即记阻断，不以缩分辨率或更改模型冒充同协议。此蓝图未启动、安装或编译外部系统。
