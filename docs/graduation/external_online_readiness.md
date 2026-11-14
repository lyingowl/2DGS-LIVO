# AUDIT-18 R0-B：Gaussian-LIC 在线外部基线就绪性盘点

日期：2026-11-12（UTC）
执行者：单一 Coder / run owner（DeepSeek v4.1 Flash Free）
范围：`/home/zcyf/Gaussian-LIC` 本地 checkout 的只读盘点。**未安装、未下载、未编译、未启动基线、未使用 GPU、未创建 ROS 回放。**
结论：**NOT READY**。源码与相机内参可用，但构建依赖、深度补全权重/engine、四路输入适配、固定 40 身份排除接口均未就绪；6 GB 显存峰值仍是未知量。不得把本文件当作外部基线已完成，也不得据此宣称同协议对比。

## 1. 被盘点对象与可追溯身份

| 项 | 值 |
|---|---|
| 路径 | `/home/zcyf/Gaussian-LIC` |
| 源码形式 | 下载的源码树，**不是 git checkout**（无 `.git`） |
| 文件时间 | 79 个文件为 2026-02-21 17:46，一个 `repomix-output.xml` 为 2026-06-23 |
| 总大小 | 21 MB（`du -sh`） |
| README 声明 | ICRA 2025，GPL-3，测试于 Ubuntu 20.04 / RTX 3090 / 4090 |

盘点时曾额外计算下列 SHA-256 前缀。路径、文件版本/时间和直接内容已足以标识该只读盘点，**这批 SHA 不是必要证据，本轮未复算，也不为其必要性背书**；如实记为超出最小盘点的额外动作。

| 文件 | sha256 前缀 |
|---|---|
| `README.md` | `358187b5d2fb49c9` |
| `CMakeLists.txt` | `7294a2fd17344e50` |
| `package.xml` | `468e974676854af4` |
| `src/mapping.cpp` | `cd2dd8c192a10ff0` |
| `src/gaussian.cpp` | `327ce2de5b314284` |
| `src/camera.h` | `baf6ea832c22a11d` |
| `config/fastlivo2.yaml` | `8da4d9a8fe9114cd` |
| `launch/fastlivo2.launch` | `1fedd4bdb078dd23` |

## 2. 就绪性总表

| 检查项 | 状态 | 证据/说明 |
|---|---|---|
| Gaussian-LIC 源码 | PRESENT | 21 MB；无 `.git`，按路径、文件版本/时间和直接源码内容标识 |
| ROS Noetic 与包 | PRESENT | `rosversion -d` = noetic；`cv_bridge`、`image_transport`、`pcl_ros`、`pcl_conversions`、`tf`、`eigen_conversions` 均可 `rospack find` |
| CUDA 11.7 | MISSING | 只有 `/usr/local/cuda` = 11.8（`nvcc` 11.8.89）；`CMakeLists.txt` 硬编码 `/usr/local/cuda-11.7` |
| cuDNN 8.9.7 | UNKNOWN | 未加载/未验证，不能仅凭 CUDA 11.8 推断 |
| OpenCV 4.7.0（CUDA + contrib） | MISSING | `CMakeLists.txt` 硬编码 `~/Software/opencv/opencv-4.7.0/build`；该目录不存在；系统 `opencv4` 为 4.2.0 |
| LibTorch 2.0.1+cu117 | MISSING | `CMakeLists.txt` 指向 `~/Software/libtorch`；目录不存在。`gs_env` 的 Python torch 2.7.1+cu118 不能替代 C++ LibTorch |
| TensorRT 8.6.1.6 | MISSING | `~/Software/TensorRT-8.6.1.6` 不存在 |
| Coco-LIC 工作区 | MISSING | `~/catkin_coco`、`~/catkin_gaussian` 均不存在 |
| Livox ROS 驱动 | PRESENT | `livox_ros_driver` 与 `livox_ros_driver2` 均位于 `/home/zcyf/livox_ws/src` |
| SPNet 深度补全权重 `ckpt/Large_300.pth` | MISSING | `ckpt/` 仅 92 KB；`find` 无任何 `.pth`/`.onnx`/`.engine`。`ckpt/SPNet/test.py` 默认路径 `checkpoints/models/Large_300.pth` 也不存在 |
| SPNet ONNX / TensorRT engine | MISSING | `spnet_512_640.engine`、`spnet_480_640.engine`、对应 ONNX 均不存在；`build_trt.sh` 只支持 512×640 与 480×640 |
| LPIPS 模型 | PRESENT | `src/lpips/lpips_alex.pt`，9,932,729 B |
| D01 输入数据 | PARTIAL | bag 有 RGB/对齐深度/LiDAR/IMU，但**没有** Gaussian-LIC 需要的四路话题；当前项目也不发布这四路 |
| 固定 40 身份排除/渲染接口 | NOT SUPPORTED | 原程序无身份概念，test 帧仅按 `select_every_k_frame` 抽取，且 test/全部点云仍参与初始化/扩图；输出文件名是帧序号而非身份 |
| 6 GB 显存可行性 | UNKNOWN | README 仅声明 3090/4090；本机 6144 MiB。未运行，不能标记 PASS/FAIL |

## 3. 官方运行链与依赖

README 的官方流程不是单独启动 Gaussian-LIC，而是：

1. 启动 `roslaunch gaussian_lic fastlivo2.launch`（本仓库的 `gs_mapping`）；
2. 另起 Coco-LIC 的 `roslaunch cocolic odometry.launch config_path:=config/ct_odometry_fastlivo2.yaml`；
3. Coco-LIC 提供前端位姿，`gs_mapping` 消费四路话题并在线建图/渲染。

`CMakeLists.txt` 明确要求并链接：

- catkin/ROS：`roscpp`、`rospy`、`roslib`、`cv_bridge`、`image_transport`、`pcl_conversions`、`pcl_ros`、`nav_msgs`、`sensor_msgs`、`geometry_msgs`、`tf`、`eigen_conversions`；
- OpenCV 4.7.0（README 要求 CUDA + cudnn + contrib 4.7.0）；
- LibTorch（README 为 `libtorch-cxx11-abi-shared-with-deps-2.0.1+cu117`）；
- TensorRT 8.6.1.6（`libnvinfer`、`libnvonnxparser`、`libnvparsers`、`libnvinfer_plugin`）；
- CUDA 11.7（硬编码路径）；
- `yaml-cpp`、Python3 development/NumPy、`libffi`。

构建多个 `.cu`：`simple-knn`、`fused-ssim`、`rasterizer`、`cuda_rasterizer/{adam,forward,backward,rasterizer_impl}`。因此这是完整的 CUDA/C++ 构建，不是纯 Python 包。

另外，`CMakeLists.txt` 的 `cmake_minimum_required(VERSION 3.0.2)` 与本机 CMake 4.2.1 存在已知的 CMake 4 兼容性风险（AUDIT-18 R0-T 的 FAST-LIVO2 构建就因同类 `<3.5` policy 失败）。本次未实际 configure，不能把“预计失败”写成“已验证失败”。

## 4. 四路输入契约（源码实证）

`src/mapping.cpp:240-243` 订阅：

| 话题 | 类型 | 源码语义 |
|---|---|---|
| `/points_for_gs` | `sensor_msgs/PointCloud2` | 世界系 XYZRGB 点；每个点被变换到相机系，并 **`assert(pt_c(2) > 0)`**（`gaussian.cpp`） |
| `/pose_for_gs` | `geometry_msgs/PoseStamped` | **camera-to-world**：`q_wc`、`t_wc`，随后 `Camera::setPose(R_wc,t_wc)` |
| `/image_for_gs` | `sensor_msgs/Image` | `bgr8`，转 RGB，0–1 float |
| `/depth_for_gs` | `sensor_msgs/Image` | **米制 `32FC1`**；`cv_bridge::toCvCopy(..., TYPE_32FC1)` |

对齐规则（`src/mapping.cpp:73-150`）：以点云队首 `header.stamp` 为 `frame_time`；pose/image/depth 各自丢弃早于 `frame_time - 0.01` 的队首，若队首晚于 `frame_time + 0.01` 则返回 false；成功后四路各弹出一个。即 **±0.01 s 邻域匹配**，不是插值，也没有丢弃统计输出。`pointCallback` 还记录 `ros::Time::now()` 作为“最近点云墙钟”；若 5 s 无新点云，监控线程置 `exit_flag` 结束。

`src/gaussian.cpp:116-148` 进一步要求：深度图为米制 float32；RGB 为 BGR8；pose 解释为 camera-to-world；点云为世界系 XYZRGB；点必须变换后正深度。任何一条不满足都会 assert/异常，而不是降级。

### D01 实际可用输入

`rosbag info Dynamic01.bag`：

| bag 话题 | 消息数 | 备注 |
|---|---:|---|
| `/camera/color/image_raw/compressed` | 5,251 | `sensor_msgs/CompressedImage`，需解压并转 `bgr8` |
| `/camera/aligned_depth_to_color/image_raw/compressedDepth` | 5,251 | `sensor_msgs/CompressedImage`，需解压、16UC1→米制 32FC1 |
| `/livox/mid360/lidar` | 1,752 | `livox_ros_driver2/CustomMsg`，不是 `PointCloud2` |
| `/livox/mid360/imu` | 35,032 | `sensor_msgs/Imu` |
| `/camera/imu` | 35,024 | `sensor_msgs/Imu` |
| `/odom` | 3,504 | `nav_msgs/Odometry` |
| `/vrpn_client_node/UGV/pose` | 52,134 | GT，非输入 |

**缺口明确**：bag 与当前项目都没有 `/points_for_gs`（世界系 XYZRGB `PointCloud2`）、`/pose_for_gs`（camera-to-world `PoseStamped`）、`/image_for_gs`（未压缩 `Image`）、`/depth_for_gs`（米制 `32FC1`）。必须写一个适配器，且适配器要显式记录四路匹配/丢弃与来源；不能把现有 `/aft_mapped_to_init`（IMU 状态）直接冒充相机位姿。

## 5. D01 相机与固定 40

D01 固定评测相机来自 `output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json` 与 `output/stage_sota/off_q1/inputs/fixed40_manifest.json`：

- 40 个身份，`identity_list_sha256 = be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5`；
- 320×240；
- `fx=303.89886474609`、`fy=303.917633066405`、`cx=164.39886474609`、`cy=122.76660919189`；
- manifest 自带 `w2c`（world-to-camera），不是 Gaussian-LIC 需要的 `T_wc`。

FAST-LIVO2 的 `config/camera_pinhole_m3dgr.yaml` 为 640×480、`scale: 0.5`：

- `607.79772949218 × 0.5 = 303.89886474609`
- `607.83526613281 × 0.5 = 303.917633066405`
- `328.79772949218 × 0.5 = 164.39886474609`
- `245.53321838378 × 0.5 = 122.766609191895`

因此 **D01 的 320×240 内参与该配置的半分辨率完全一致**，这是可复用点。`src/camera.h::setProjectionMatrix()` 也确实使用完整 `cx/cy` 构造非中心主点，没有强制居中。

外参方面，`config/m3dgr_mid360.yaml` 提供：

- LiDAR→IMU：`extrinsic_T = [-0.011, -0.02329, 0.04412]`，`extrinsic_R = I`；
- LiDAR→camera：`Rcl`（row-major）与 `Pcl`。

理论上可由 `T_w_imu`（odom）左乘 LiDAR→IMU、再左乘 LiDAR→camera 得到 `T_wc`。但本报告**未验证**这些矩阵的乘法方向、row/column-major、像素中心/反投影和正深度；也未证明 `Rcl` 的 camera 光学系与 Gaussian-LIC 的 `camera-to-world` 完全同向。按蓝图，这必须在适配器 CPU 测试中用中心/边缘点重投影与逆变换验证后才能用于正式对比。不得把“可以推导”写成“已验证”。

固定 40 的排除在 Gaussian-LIC 原程序中**没有接口**：

- `config/fastlivo2.yaml` 的 `select_every_k_frame: 5` 只是按帧序号分 `train_*` / `test_*`；
- `GaussianModel::initialize()` 使用 `dataset->pointcloud_`，其来源包含所有到达帧（包括以后会被标成 test 的帧）；
- `test_cameras_` 只是不参与梯度更新的渲染相机，不是“从未进入初始化/深度补全”的 held-out 身份；
- `evaluateVisualQuality()` 输出 `train_0000.jpg`/`test_0000.jpg` 和 `result/render`，**没有 `image_md5 + source_time` 键，也没有固定 40 清单**；
- 因此不能直接把原程序结果当作 fixed40 外部对比。

## 6. 深度补全与 320×240 硬冲突

`src/mapping.h:71-72` 只设置两种 engine：

- `height == 512 && width == 640` → `ckpt/spnet_512_640.engine`
- `height == 480 && width == 640` → `ckpt/spnet_480_640.engine`

D01 固定为 320×240；`engine_path` 会保持空字符串。`Dataset` 构造函数无条件用 `prm.engine_path` 初始化 `DepthCompleter`（`src/gaussian.h:61`），`DepthCompleter::initEngine()` 读取文件并反序列化；空路径或缺失 engine 会失败。`config/fastlivo2.yaml` 又默认 `depth_completion: true`。

**不能通过设置 `depth_completion: false` 绕过该阻断**：`Dataset` 构造函数仍会无条件初始化 `DepthCompleter`，`depth_completer.cpp:38–44,74–79` 仍会读取并反序列化 engine；关闭布尔开关不会跳过构造期失败。要支持 320×240，必须改变代码路径（例如新增 320×240 engine 选择与构造分支）并显式记录为协议差异；这需要新的执行合同，本轮**未实施、未执行**。

因此“D01 上原样运行 Gaussian-LIC”当前是 **硬阻断**，不是环境小问题。

## 7. 6 GB 显存

- README：测试于 RTX 3090 / 4090；无 6 GB 结果。
- 本机：RTX 3060 Laptop，6144 MiB，驱动 535.230.02；当前桌面占用约 1,410 MiB（盘点时采样，非基线运行）。
- LibTorch/TensorRT/OpenCV-CUDA 的显存峰值取决于模型、深度补全 engine、分辨率、点数与 densification；**没有实测，不能给出 PASS/FAIL，也不能用桌面空闲值推断**。
- 后续最小冒烟必须单独监控整卡显存与进程峰值；OOM 或缺权重即记阻断，不得用降分辨率/换模型冒充同协议。

## 8. 构建阻断清单（按优先级）

1. **权重缺失**：`ckpt/Large_300.pth`、ONNX、TensorRT engine 均无；深度补全无法初始化。
2. **320×240 engine 路径缺失**：原代码只认 512×640 / 480×640，D01 会得到空 engine 路径。
3. **构建依赖缺失**：CUDA 11.7、OpenCV 4.7.0-CUDA、LibTorch 2.0.1、TensorRT 8.6.1.6、Coco-LIC 工作区均不在本机预期路径。
4. **CMake 4 兼容风险**：`cmake_minimum_required(VERSION 3.0.2)` 预期触发 CMake 4 的 `<3.5` 移除策略；本次未执行 configure，不能写成已验证。
5. **四路输入适配器缺失**：D01 的 compressed RGB/compressedDepth、Livox CustomMsg、IMU 位姿都需转换为 Gaussian-LIC 契约，且要做外参/正深度/时间对齐验证。
6. **固定 40 排除接口缺失**：原程序没有身份、split、逐图键或“只渲染固定 40”的入口。
7. **6 GB 可行性未知**：未运行。

## 9. 后续最小冒烟的前置条件（本轮未执行）

只有在获得执行授权且依赖/权重可用后，才允许在独立实验副本中做一次短 D01 冒烟。最小要求：

- 独立复制 `/home/zcyf/Gaussian-LIC`，不改生产树；私有 ROS master，无 RViz；
- 先做纯 CPU 适配器测试：四路消息类型/时间戳、`T_wc` 往返、中心/边缘点正深度与重投影、深度 mm→m、RGB 解压、固定 40 身份键；
- 用 D01 短前缀运行一次，记录：四路匹配/丢弃、初始化时刻、CUDA 峰值（进程+整卡）、OOM、缺 engine/权重错误、实际帧数；
- 绝不把固定 40 身份放进初始化/深度补全训练；
- 若 OOM、缺权重或 engine 尺寸不符，立即记阻断，不用降分辨率或关闭深度补全冒充同协议；
- 原生 Coco-LIC 前端与“固定已知位姿”是不同实验，分开记录输入、前端与预算，不混称端到端同条件。

## 10. 外部比较接口（未实现）

目标接口沿用 `docs/arch/external_baseline_interface.md` 的逐图评分口径：固定 40 身份、320×240、完整 K、黑背景、`image_md5 + source_time` 键、训练/评测身份不相交。Gaussian-LIC 原程序只能输出按帧序号的 `train_*/test_*` 图，且 test 不是 held-out；因此在适配器完成前，**外部对比未完成，不能报告任何 PSNR/SSIM/LPIPS 对比数字**。

## 11. 本轮未做的事（防止误读）

- 未安装任何依赖，未下载 `Large_300.pth`/LibTorch/TensorRT/OpenCV，未编译，未 `catkin_make`/`cmake`。
- 未启动 Gaussian-LIC、Coco-LIC、ROS master、bag 回放或任何基线。
- 未使用 GPU，未测 6 GB 峰值。
- 未修改 `/home/zcyf/Gaussian-LIC` 任何文件。
- 未声称外部比较已完成，未把 27.3 dB 或任何数字迁移到 Gaussian-LIC。

以上阻断需 Planner/Reviewer 决定是否补充授权；本文件只登记就绪性与阻断。
