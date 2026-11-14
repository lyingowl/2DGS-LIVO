# Dynamic 输入与轨迹评测接口蓝图

本文件只规划输入和 CPU 接口；是否有限重开跨序列及执行由 Planner 和用户决定。它不更改 TB-1 的历史渲染行为，也不授权前端回放或 GPU 实验。

## 数据与参考物理含义

数据根为 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets`。官方 [M3DGR](https://github.com/sjtuyinjie/M3DGR) 将 Dynamic01/02 列为 indoor Dynamic Person，Dynamic03 列为 outdoor Dynamic Person。D01 bag 175.162754 s、参考 52134 行；D02 150.184642 s、44295 行。三份 txt 均由用户从 M3DGR 官方渠道配套下载。D01/02 的 TUM8 时间严格递增、四元数近单位长度，首三行八字段与 bag `/vrpn_client_node/UGV/pose` 的 world 位姿最大差小于 5e-7，行数一致。这支持以其作为对应 VRPN 轨迹输入，不能仅凭首三行证明逐行等价或 UGV 原点定义。

D03 bag 284.538270 s、参考 4269 行；四元数均为 `(0,0,0,1)`，1675 行完全重复，728 次时间回跳、最大 91.08 µs，去重后 2594 个唯一时间；同时间无冲突位置。bag 无 VRPN，`/mavros/global_position/raw/fix` 有 4269 条，`/ublox_driver/receiver_lla` 有 2845 条；前者前三个 stamp 与 txt 相符。D03 按官方位置参考用于数据集协议位置指标；参考坐标定义、物理点与 GNSS 质量仍需核实，不能据此断言 RTK 质量、完整 6DoF 或用恒等四元数评价姿态。NavSatFix status=0 本身不能区分普通 3D fix 与 RTK。其 MAVROS 首 stamp 与 txt 首时间一致；ublox 首 stamp 相对对应 bag record 约高出 18 s，可能涉及 GPS/UTC 时间基准，但只是推断，不硬填偏移或搜索最优时延；若接入 ublox，须有来源明确的时间转换元数据。

## 坐标链与指标标签

采用 `T_ab` 将 b 系坐标变换到 a 系。当前 FAST-LIVO2 `src/LIVMapper.cpp` 的 `publish_odometry` 经 `set_posestamp` 输出 `_state.pos_end` 和 `geoQuat`，其点变换为 `p_w = R_wi (R_il p_l + t_il) + t_wi`；所以 `/aft_mapped_to_init` 的实际物理原点是 MID-360 内置 IMU，世界系标签 `camera_init` 是估计初始系，非相机物理原点。发布 stamp 使用 `ros::Time::now()`，需在未来派生流中核对与 GT 的时间域，不能仅按名称认为相同。

`ros_bridge.py` 的历史 `lidar_legacy` 计算 `T_cw = T_cl inverse(T_wo)`，将该 IMU 里程计数值当作 LiDAR 位姿；正确 IMU 链形式为 `T_cl inverse(T_il) inverse(T_wi)`。本地 `m3dgr_mid360.yaml` 指定 `T_il`：R=I，t=(-0.011,-0.02329,0.04412) m；本地还提供 `T_cl`。这些是配置语义，实际运行须核对所用配置。保留 `lidar_legacy` 默认及 TB-1 历史合同，是否另选新链由 Planner 决定。

D01/02 的 `T_world_UGV` 与 `T_camera_init_IMU` 之间包含世界系对齐及未知 `T_UGV_IMU`；公开 [calibration.md](https://github.com/sjtuyinjie/M3DGR/blob/main/calibration.md) 未见 OptiTrack 刚体原点外参。D03 参考物理点仍未知；文档中 GNSS 天线→Avia 的 t=(-0.358,0.086,0.429) m 本身不能组成天线→MID-360 IMU 全链，方向、其余变换和是否对应该参考都须核实。不得猜填，亦不得从同条被测轨迹拟合杆臂。

官方建议 `evo_ape tum GT est -ap`，应标为“数据集协议：单次全局 SE(3) 对齐的平移 APE”，记录 evo 版本、匹配规则、窗口、尺度固定及原点状态；要宣称与官方命令数值一致，须验证时间关联规则而非假定现有实现相同。现有 C1 的最近邻、20 ms、估计轨迹逐条匹配允许复用 GT，与 evo 关联规则可能不同；其既有结果继续按已审异原点代理引用。严格同物理原点 ATE 需要独立核实的刚体变换及时间、参考质量与单位，并在对齐前统一被比较物理点。未知杆臂在转动时产生随姿态变化的位置差，SE(3) 全局对齐无法保证消除，故即使位置 APE 小于 5 cm，也不能据此确认同原点 ATE<5 cm；位置 APE 本身仍可报告，明确异原点和参考质量待核。

## 最小功能域及兼容接口

复用 `cross_sequence/`：现有 `run_livo_replay.py --bag`、`build_source_map.py --source-bag/--derived-bag` 和 `prepare_inputs.py` 已接受路径；调用方显式传入序列路径、派生名称、输出目录及清单来源，排查写死的 Occlusion01 标签/路径并仅参数化受影响之处。旧默认、CSV 列与含义、bag CLI 和 C1 输出合同保持不变；不重写 provider 或历史结果。

在 `cross_sequence/ate_eval.py` 增加互斥的可选 `--gt-tum PATH`，沿用既有 `--gt-bag PATH`、`--derived-bag`、`--out-dir`、`--max-dt 0.020`；默认 bag 路径和旧 CSV/JSON 输出语义不变。TUM8 按 `timestamp x y z qx qy qz qw` 解析，并以显式序列名、来源、坐标系、物理点、位置单位、姿态可信状态记录元数据；未知值标 unknown。新 TUM 路径输出独立版本的参考、匹配与摘要，避免沿用硬编码 Occlusion01 文案；按 Planner 决定报告官方数据集协议的 SE(3) 无尺度平移 APE/ATE，正式判定由 Planner 负责。

新增纯 CPU 参考预处理：按原始时间稳定排序、仅删除完整八字段相同的行，保留原文件不变；同时间不同数据停止并报告，不按误差或质量筛选。记录原始行、回跳、重复、唯一时间、冲突数及派生参考路径。以秒、米、xyzw 为明确输入合同，禁止未经来源确认擅自转换单位；D03 仅将姿态占位用于格式兼容，平移计算不依赖参考姿态。禁止估计尺度、时延或杆臂；原始/派生行数不替代合法匹配分母。

## Coder 的必要验证与依赖

纯 CPU 夹具验证旧 bag/CSV 默认入口、匹配、输出和指标与现有实现等价；TUM8 解析、秒与米、xyzw、稳定排序、完全重复去重、同时间冲突及 raw 不变；构造已知刚体与杆臂旋转例子验证坐标链方向、SE(3) 无尺度和异原点残差。核对单次匹配规则、时间域、最大绝对时间差及其分布，报告原始 GT 行数、去重后合法 GT、估计数、匹配数、估计覆盖率和时间跨度，并明确 GT 可复用时匹配数不等于唯一 GT 数；不足三对或无法确定合法单位/时间域时停止受影响评测；官方参考可用于协议位置指标，未知物理点外参记录为解释限制。对照选定 evo 命令的匹配与数值，差异存在时分别标注，不修改 C1 默认以制造等价。

下一轮 Coder 需要 Planner 明确重开范围、序列与评测窗口、输出目录和指标合同；需要可核来源补充 D03 的坐标定义、天线或其他物理点及质量，以及 D01/02 UGV 刚体到 IMU 的独立标定。这些缺口影响结果解释和严格同点 ATE，不阻塞官方协议位置指标；不可由此推断姿态精度或严格同点 ATE<5 cm。

## C1 实验副本的实际位姿链

定点核查 `output/stage_sota/cross_c1/source/repo`：该副本的 `train_slam.py` 已提供 live ROS 分支，显式 CLI 为 `--pose_chain imu_fastlivo --pose_chain_fastlivo_config /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml --calib_yaml config/pinhole_m3dgr.yaml`（后者路径相对该副本工作目录）；须确保前端实际使用同一 FAST-LIVO2 配置。`--pose_chain` 和 `--pose_chain_fastlivo_config` 是 CLI 参数，不是 ROS 参数；默认仍为 `lidar_legacy`。`train_slam.py:3572–3587` 读取并校验 `T_il`，传入 `PairLiveRecorder`（4024–4026）及 `SLAMDataBridge`（4189–4190）；后者 `ros_bridge.py:297–301` 计算 `T_cl inverse(T_il) inverse(T_wi)`。`--offline_replay_dir` 载入的 w2c 已预计算，代码会拒绝该选项与 `imu_fastlivo` 同用。

该副本 `config/pinhole_m3dgr.yaml` 的旋转和平移逐项等于本地 FAST-LIVO2 `m3dgr_mid360.yaml` 的 `Rcl/Pcl`，后者明确为 MID-360 LiDAR→camera；其 `extrinsic_R/T` 单独指定 LiDAR→IMU，因此该配置的 `T_lidar_camera` 未预先包含 IMU 杠杆臂补偿。应按 `T_cl inverse(T_il)` 组合一次，不能重复补偿。实际数据所用标定仍须与前端配置一致。

训练桥已有分支，但仅增加训练 CLI 尚不足以让固定评测相机一致：当前 `cross_sequence/prepare_inputs.py:145,263–265,280–281` 单独硬编码 legacy 公式和标签。若 Planner 选择新链，最小功能域工作是在该身份/固定相机生成入口显式参数化同一链与外参来源，并使运行命令传入同样选项；以 CPU 夹具核对桥、pair-live 和生成的 w2c 一致，保留旧默认及旧清单含义。无需新建位姿模块或改 TB-1 历史结果。

## Dynamic02 的训练 ROI 输入

TB-1 沿用 A2 检测缓存 `output/stage_sota/gs_a2/prepare/semantic_detections.json`，经 `--gs_a3_mask_enabled --gs_a3_detection_cache PATH` 消费；C1 的 `cross_sequence/run_attempt.py` 特意传空缓存，不能用作 D02 无人的证据。可复用的检测流程见 `scripts/gs_a2_run_yolo.py`，权重 `output/ra1_pilot/yolov8n-pose.pt` 文件存在；该脚本对 320×240 图像运行 YOLOv8n-pose，`conf=0.25`、`imgsz=640`，输出 `[x0,y0,x1,y1,confidence]`。脚本硬编码旧路径且复用旧序列 E-A1 框，不能原样用于 D02；新适配应使用同权重和参数，以 CPU 显式逐帧预测，只保留 person 类，记录每帧成功空框或带框，读图/推理失败单独报错。CPU 运行所需 ultralytics 环境可用性待实际准备阶段检查，不安装或下载模型。

A3 的框坐标属于 320×240 训练图，`scene/gs_a3_dynamic_mask.py` 对框膨胀 5 像素，再与 RGB 残差 >0.10 或合规几何残差相交；空检测产生零 mask。现有训练代码以 `viewpoint_cam.image_md5` 查缓存，缺项和真实空框都会产生零 mask，仅日志区分 `missing` 与 `hit_empty`。因此非 hash 身份不能直接接入：最小落点是在 `cross_sequence` 生成按 `(topic, source_ns, frame_index)` 的检测清单，并通过现有 source map 的 `derived_record_index/derived_header_ns` 与 live 图像 provenance 建立唯一映射，把稳定身份传至 camera、在 `train_slam.py` A3 查找处增加显式新缓存 schema 分支；保留旧 md5 schema 和默认行为。不能用浮点时间近似、碰撞覆盖或缺项默认为空；映射缺失/歧义和未完成检测须停止该输入准备并报告。`prepare_inputs.py` 已记录这些源身份与派生索引，但 live camera 目前只可见 `header_ts`、`input_provenance` 等字段；具体 provenance 到派生记录的唯一关联需 Coder 用 CPU 夹具和实际输入清单核验，不能假设已有 frame_index 直达 camera。

先冻结互斥 split，再分别生成训练身份检测缓存和 fixed40 评测框：test RGB 仅进入只读评测框产物，不进入训练缓存、观测或回放。训练缓存须覆盖全部可能准入训练身份，明确检测成功空框、有效框和失败数；评测框合法性、对应身份与图像尺寸单独核对。验证缓存映射一对一、无 test 身份、缺项报错及旧 md5 查找等价；框外指标仅对有合法评测框的身份报告，不因缺检测伪造背景结果。无模型替换或阈值扫参。
