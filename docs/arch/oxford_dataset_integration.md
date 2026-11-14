# Oxford 数据集接入架构与当前审查

结论：当前用户源码入口尚不能直接开展原实验。前端三个输出均用 `ros::Time::now()`，无法恢复源图像身份或可靠跨流源时刻；必须先闭合源时间传播与官方测试隔离。现有 Oxford 虚拟针孔为 640×480；是否到达实验要求的 320×240 及内参是否一致仍需闭合。以下是实现交接，不改变实验参数。

## 入口和端到端合同

用户入口为 `FAST_LIVO2_ws/src/FAST-LIVO2/launch/mapping_oxford_spires.launch`，通过 `$(find fast_livo)` 加载同包 `config/oxford_spires.yaml`，私有加载 `camera_fisheye_oxford.yaml`；它不启动后端。它与旧 output 中冻结源码/故障入口不同，不应以旧二进制的行为代替当前源码审查。运行前 `source /opt/ros/<发行版>/setup.bash; source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash; rospack find fast_livo`，核对解析源码路径和 `devel/lib/fast_livo/fastlivo_mapping` 实际构建来源；源码修改后由有权限的执行者在该 workspace 构建。外部 workspace 当前架构审查只读。

| 链路 | 类型 / 坐标 | 时间、标定和实际入口 |
|---|---|---|
| `/alphasense_driver_ros/cam0/debayered/image/compressed` | CompressedImage，原鱼眼 1440×1080 | 源 header；launch 的 image_transport republish 到去掉 `/compressed` 的 raw Image；具体 encoding、源 header 保持需首帧核验 |
| `/hesai/pandar` | PointCloud2，LiDAR；x/y/z/intensity/timestamp/ring | 输入源 header；QT64 每点 timestamp 为秒的合同须以首个实际样本核验；XT32 非 feature 分支 `(timestamp-first)*1000` 得毫秒，配置 `timestamp_unit: 3` 本分支不决定该计算 |
| `/alphasense_driver_ros/imu` | Imu，IMU frame | 源 header；实际 400 Hz，前端 `imu_int_frame: 1` |
| `/rgb_img` | Image，前端发布 bgr8 | `LIVMapper.cpp:1198` 当前 publication now，非源 header；前端 camera 是 equidistant，fx=699.3743 fy=698.0469 cx=712.873 cy=559.5695 |
| `/aft_mapped_to_init` | Odometry，`camera_init`→`aft_mapped`，状态为 T_wi | `LIVMapper.cpp:1460` publication now；需改为对应状态估计时刻并关联源帧 |
| `/cloud_registered` | PointCloud2，`camera_init` world 注册云，非 LiDAR 局部云 | `LIVMapper.cpp:1210,1307` publication now，RGB 来自 VIO 图像投影；需要源扫描范围/参考时刻及颜色来源，不能再将其当局部云乘 T_wl |
| 后端 `SLAMDataBridge` | 订阅以上三个绝对默认话题；image+odom ATS、cloud 独立 | ROS 私有参数 `~image_topic/~odom_topic/~cloud_topic` 可覆盖，launch 不启动后端也不设置这些参数；实际 subscriber 和队列消费须运行时核验 |
| backend `pinhole_oxford.yaml` | 现有虚拟针孔 640×480，fx=fy=320、cx=319.5 cy=239.5 | `_load_calib_yaml` 提取 K 与 image_preprocess，bridge remap 后传 CameraProvider；当前 bridge 输出 640×480；`scene._keyframe_to_camera` 按实际图像尺寸缩 K，但本链尚未证明存在 320×240 缩图。可直接生成 320×240 或统一缩图及 K；依插值像素中心约定核验，不从官方 processed K 冒充 raw 鱼眼 K |

源 header、bag record time、publication time、wall/monotonic time 是不同字段。`use_sim_time=false` 默认时 `now()` 为墙钟；即使开启 sim time 也不能将 publication now 当传感器采集时刻。仅 publication 最近邻无法证明图像、位姿与云来自同一物理时刻，也不能建立官方 NVS 身份。

## 最小模块接口

数据 profile 只描述输入 topic/type、时间单位、源/目标相机模型及外参、前端输出坐标含义和 test 身份清单；Oxford 显式启用，旧 M3DGR 的 topic 默认值、无预处理及 `lidar_legacy` pose 条件保持不变。CLI 显式值及 ROS 私有参数优先级需以现有入口为准并记录最终值，避免额外 YAML 全局覆盖旧调用。`--pose_chain imu_fastlivo --calib_yaml config/pinhole_oxford.yaml` 由调用者显式选择；不得对已有调用强制增加外参前提。

采用 `T_ab` 将 b 坐标变到 a。这里配置命名 `T_lidar_camera` 实际是 T_cl，`T_imu_lidar` 为 T_il；前端 T_wi 时后端 `T_cw = T_cl · inverse(T_il) · inverse(T_wi)`，现 `compose_w2c` 公式符合该约定。云已在 w，不重复施加外参；相机和云投影统一 T_cw 与目标 K。配置矩阵和实际前端二进制所用外参必须相同。

投影模块以原鱼眼 K/D、源尺寸、目标 pinhole K/尺寸构建一次 map，输出 RGB 和明确有效像素；对 `rgb_img` 实际像素是否为未经额外去畸变的原鱼眼须核验。官方 NVS processed 图和 K 是另一相机域，评测使用其自身 K、pose 与图像，不能直接套 raw K 或训练的虚拟针孔 K。

桥接传输每个图像的 source identity/header、关联估计 pose 时间与来源，每个 world cloud 的扫描源时间范围、颜色/投影来源；bag record time 和接收单调时间分别保存，禁止重标为源时间。以官方 manifest cam0 source UID 在进入训练、history 和颜色投影之前隔离 test，云颜色关联实际采色图 source UID；输出 triplet 应携带可追踪身份。现有 keyframe 32、cloud 500 有界队列保持有界；适配缓存按容量/生命周期有界，不新增调参算法。

## Coder 最小修复与验证

Oxford profile 的前端 `publish_img_rgb` 传播实际用于 VIO 的源图像 header/身份，保持 M3DGR 原发布合同，`publish_odometry` 发布该 pose 真正对应的状态时刻，`publish_frame_world` 保存对应扫描时刻及源范围，不能仅把三个时间设成相同值；如消息类型无法承载来源，使用有界伴随元数据并按稳定 ID 绑定。保留实际 publication 时间为独立诊断字段。核对前端时间同步及输出图像处理，针对用户 workspace 修复并构建，不改旧冻结副本。

后端 `config/pinhole_oxford.yaml` 与 `SLAMDataBridge._init_image_preprocess` 闭合 320×240 目标尺寸及 K（也可先 640×480 再一致缩放），`train_slam.py` 的 `CameraProvider`、深度投影、renderer 使用相同 K 和实际尺寸；明确主点采用何种像素中心约定，做已知点重投影及 OpenCV map CPU 例子。检查 `~` 参数与命令行的实际优先顺序、`imu_fastlivo` 加载和老默认入口；验证 RGB 编码、world 点不重复变换、test 不能进入训练/云颜色。对样本验证 QT64 timestamp 字段类型及跨扫描差值（秒）、400 Hz IMU；配置 timestamp_unit 数字不能单独证明执行路径正确。

运行前仅 CPU 执行 XML/YAML 解析、相关 Python `py_compile`、pose 合成及投影小例、官方 split 身份隔离、topic/参数解析和时间字段单元检查；记录可执行文件来源。单次正常数据派生开始后前 10–15 秒检查源时间 triplet、尺寸/K、world frame、后端实际订阅与入队消费及 test 排除；合格则不中断继续同一次 140 秒训练，不安排额外诊断回放。实际学习前检查 GPU 资源门。失败按真实状态记录，不以新入口机械继承旧无第 8 次许可。

原实验仍为 TB1-static seed1，140/160/170 检查点、一次 eval ≤180 秒、CUDA 合计 350 秒，官方 cam0 in23/out105 NVS、TLS 和 FPS；同一协议的真实坐标对齐与来源证明仍须完成。旧 7 次失败记录保留，旧 CLK-1/GDB/Clock 专题及其矩阵退出 active plan；源时间、真实数据格式、坐标、test 隔离和可执行来源合同继续有效。

## TB1 实验源码与适配边界

唯一推荐实验源：以 `output/stage_sota/gs_a6/source/repo` 作为 TB1 冻结核心，在新的实验工作副本中仅移植 Oxford 预处理、标定加载、显式 topic 和 source metadata 薄层；原冻结目录不修改。当前 root 是长期入口，保留用户全部修改，不整体覆盖实验核心。实际 A6 命令位于 `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/actual_commands.txt`。静态检查发现 root `train_slam.py` 没有 A6 命令中的 `gs_a3_scale_clamp`、`gs_a3_mask_enabled`、`gs_a5_latest_enabled`、`gs_a6_arm`、`gs_a5_latest_max`、`gs_a3_detection_cache`、`gs_a3_fixed40_manifest`；冻结版均有，故不能将 root 当原 TB1 核心。root 虽有 history replay 和 provider priority 参数，这不足以证明其他训练选择等价。实验副本逐项列出相对冻结核心的适配差异，原 TB1 flags 和选择逻辑保留；数据集相关路径、split 和 source identity 替换成 Oxford，不沿用旧 fixed40 或检测数据。

冻结版 `ros_bridge.py` 的 `SLAMDataBridge.__init__` 已接受 `pointcloud_queue`，A6 caller 在 `train_slam.py:4189` 将 LatestK4 的 `_a5_latest_queue` 注入。移植时在该签名上追加可选 image preprocessing / destination K / Oxford source metadata，不能删掉或绕开此队列；冻结版 `train_slam.py:_load_calib_yaml` 返回 image preprocessing 后，在该 caller 传入有效 K 和配置。topic 由原 bridge 的 ROS 私有参数读取，Oxford 显式配置，保留默认值。source UID 贯通 image、pose、cloud 及采色图，test 排除须发生于颜色和训练之前。CPU 验证冻结 A6 参数解析、LatestK4 注入及队列行为、旧无预处理调用、Oxford 标定和投影、source UID 与 test 排除；不能只检查参数名存在就判训练等价。

新 launch 默认 `use_sim_time=false`，可选 rosbag play 未带 `--clock`；遵循此入口并单独传播 source/header 与 publication 时间，不恢复旧 Clock/GDB 专题。后续 Coder 若需修改外部 workspace，必须通过 `exec` 的 `require_escalated` 明确请求写权限；获准前外部目录保持只读，不能通过子代理绕过。

## 有界存储与 replay 图像域

唯一推荐在实验副本增加薄记录适配器，位于 `cross_dataset/oxford_spires/`，接在实际 bridge 的预处理/来源过滤之后，将 320×240 RGB、过滤后的 world cloud 及来源元数据写入与 A6 `replay_bridge.py` 兼容的 `manifest.jsonl`、`keyframes/*.npz`、`pointclouds/*.npz`；复用其无损 `np.savez_compressed` 和 replay 消费格式。该适配器须记录训练选择之前的输入流，保留原有因果顺序、选择和 LatestK4 行为，不把当前 `ReplayRecorder` 已经由 CameraProvider 接受的帧误当完整输入；如复用 recorder 则必须核对其录制时机与预过滤语义。world cloud 保存 xyz/rgb/normals、源扫描时间及采色图 UID；keyframe 保存 uint8 RGB、完整目标 K、源 UID、时间和 split，且剔除 test。每份记录携带版本及图像域，预估完整云流和压缩最坏空间，运行前检查 14 GiB 总上限及可用空间；不确定能容纳时停在写入前，不以删除资产解决。

`cross_dataset/oxford_spires/run_frontend.py` 直接记录 `/rgb_img`、odom、cloud，原脚本假设旧外部 virtual camera 和旧 workspace；当前用户 launch 的 `/rgb_img` 是 1440×1080 bgr8，不能沿用它录制裸图。现有 compressed 原 bag 保留；不使用有损 JPEG 作为新派生。live profile 对 raw equidistant 图执行一次 virtual320 remap；GPU replay profile 图像已是 virtual320，直接消费，禁用 remap。若用原生 replay，`keyframe.pose` 是 T_cw，`ReplayCameraProvider` 直接读取，绝不能包装成 IMU Odometry 再套外参；若选择保留原始 T_wi 附加字段，其仅作溯源，必须明确标记并只转换一次。配套元数据和 cloud 也须经 replay 真实读取并进入 test 隔离路径，不能只写在未消费的 sidecar。

CPU 真消息回归以实际 CompressedImage 解码结果和实际 PointCloud2/odom 样本构造输入，检查一次 remap 后与 replay 读回图逐像素一致、尺寸/K/主点一致，T_wi 经外参得到 T_cw 且 replay 不再次变换，同一 world 点投影一致，cloud/颜色/UID/源时间往返及 held-out 排除一致；检查有界队列和真实序列化字节预算，再进入正常单次派生。不得为满足测试引入额外 ROS 回放或 GPU。

## TB1-static 的正交开关

实验副本现有 CLI 已可表达该组合，无需新 flag 或放宽旧前置：保留 `--gs_a3_scale_clamp --gs_a5_latest_enabled --gs_a5_latest_max 4 --gs_a6_arm Q_clean` 及其余已定 TB1 参数；不传 `--gs_a3_mask_enabled`、`--gs_a3_source_filter`、`--gs_a5_source_filter`、`--gs_a6_source_filter`、动态 ROI/depth/residual 开关和 detection cache。`train_slam.py:3753–3823` 的检测缓存仅在 mask/source 打开时要求，A6 arm 只要求 LatestK4；原 Q_clean 命令的所有 flag 和条件不变。标签应明确记为 Oxford TB1-static（A6 Q_clean 核心，动态 ROI 关闭），不称其与原 Q_clean 全配置相同。

Coder 在训练入口验证有效参数：S1 scale 打开、LatestK4 队列存在、A6 arm 为 Q_clean，A3 mask 和所有 sourcefilter 为关闭；检查 `:3852` mask 构造、`:4282–4324` source filter 构造、`:5668` 训练 mask 分支均不执行，普通全图损失仍工作，Oxford heldout 来源过滤独立保留。CPU 参数/配置检查同时确认原 Q_clean 使用 mask 时仍要求 detection cache，未改变已有调用合同。offline replay 是否实际保留 LatestK4 选择需针对消费者路径另行验证，不能仅凭 flag 存在判通过。
