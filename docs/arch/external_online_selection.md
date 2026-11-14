# 外部在线基线选型：优先评估 GS-LIVM

推荐 **GS-LIVM 作为下一次受控 smoke 候选**，先验证可构建、可运行和 heldout 接口；尚未具备同协议比较资格。相较本机 Gaussian-LIC 的 TensorRT/SPNet 权重及 engine 阻断，已读 GS-LIVM 构造链使用常规 ESIKF、光流跟踪、CUDA Gaussian Process 和从当前点云初始化的 GaussianModel；构建链没有 TensorRT 链接，也未发现这些关键路径需要预训练模型。不能据此断言整个仓库及所有配置都没有其他权重依赖；锁定版本后构建前仍需检查完整资源引用。官方 [README](https://github.com/xieyuser/GS-LIVM) 给 GPL-3.0、ROS Noetic/conda 和 PyTorch 2.0.1，官方 [CMake](https://github.com/xieyuser/GS-LIVM/blob/main/CMakeLists.txt) `BUILD_GS=ON` 需 CUDA/CUDAToolkit、Torch、OpenCV、PCL、Ceres、Sophus、TBB、OpenMP、robin-map 和 external 库，构建 CUDA rasterizer、GP；该条件确实需要 GPU，不等于易于安装。

## 现有机器与实际输入

只读查看到 `/opt/ros/noetic`、`/usr/local/cuda-11.8`、`gs_env` Torch 的 CMake 配置，系统 pkg-config 可见 OpenCV 4.2.0；Ceres/PCL 未通过本次 pkg-config 探针，不能据此断言不存在，TBB/Sophus/robin-map、libtorch ABI、CUDA 及编译器兼容均待 CMake 实际检查。未发现本机 GS-LIVM checkout。依赖安装、构建及源下载均需单独授权与资源预算，不修改现有 gs_env。

[lioOptimization.cpp](https://raw.githubusercontent.com/xieyuser/GS-LIVM/main/src/liw/lioOptimization.cpp) 构造 `cloudProcessing`、`eskfEstimator`、`imageProcessing`、`GaussianModel`，后者为 CUDA 创建 SSIM window 和背景，再构建 `GpMap/gpProcess`；LiDAR 订阅 Livox driver2 CustomMsg 或 PointCloud2，IMU 为 Imu，图像支持 RGB8/Compressed，完整系统自行估计位姿。`T_camera_lidar = inverse(T_imu_camera) T_imu_lidar`；PointCloud2 逐点字段及时间单位、图像时间与 IMU、具体 LiDAR 型号须与实际数据检查，不能只 remap 话题。D01 是 MID-360 driver2；Oxford QT64 还要证明对应 cloud parser 与 per-point 时间，已去畸变的虚拟相机图需要明确禁止重复去畸变并核外参。

[imageProcessing.cpp](https://raw.githubusercontent.com/xieyuser/GS-LIVM/main/src/liw/imageProcessing.cpp) 使用普通 OpenCV `initUndistortRectifyMap` 和配置的 fx/fy/cx/cy，非直接适配 Oxford 鱼眼；输入可用与主系统同一虚拟针孔图和零畸变。前端投影用完整 cx/cy；但 [camera.cu](https://raw.githubusercontent.com/xieyuser/GS-LIVM/main/src/gs/camera.cu) 虽存完整 K，渲染 projection 仅按对称 FoV 构造，而 [rasterizer.cu](https://raw.githubusercontent.com/xieyuser/GS-LIVM/main/src/gs/rasterizer.cu) 接受 FoV 与投影矩阵而未单独传 cx/cy。D01 非中心主点不保证同 K；Oxford 中心 K 仍需像素中心验证。用中心/四角/多个深度和正深度探针验证实际 CUDA 前后向及边界；必要时在实验副本统一修正 projection/rasterizer，而不是仅写 K。

## 留出与导出缺口

`lioOptimization.cpp` 的图像处理会把可用图像加入 `_cameras`，同一调用随后从当前帧建图/颜色及优化；初始化后第一相机还有 SSIM backward/optimizer warmup。`saveRender()` 保存 Gaussian PLY，并循环渲染 `_cameras`、输出 RGB/深度拼图及 PSNR/SSIM；这些是进入映射/优化的相机，不是已证明的 heldout，不能直接作为测试。单凭导出 PLY 也未验证可无损恢复优化后的模型或从任意指定相机渲染；`python/evaluate_image.py` 是图像评价脚本而非已经证明的独立 heldout render 入口。

最小独立副本修改应按功能分成：源身份过滤/审计，在图像进入所有颜色点、GP 初始化、Gaussian camera 和 optimizer 之前禁止全部 test 身份，但允许为完整前端定位使用图像，且证明视觉跟踪不会经彩色地图更新间接泄漏；如无法切分，报告该原生系统不能满足严格 heldout。终点锁住地图快照，直接调用现有 `render(Camera, gaussian_pro, background)` 为外部固定身份构造独立 Camera，在 no-grad 下输出一图一身份，并对照 PLY 保存/恢复渲染一致性；否则同进程在停止更新后渲染。输出 K、w2c/c2w、时间、身份及模型版本；固定 source/timing 与地图坐标关系。不得用训练图指标代替 fixed40 或官方 NVS 测试。D01 与 Oxford 各自使用项目冻结测试集、完整 K、同一源窗与输入时间；Oxford 官方 lawn 是同次采集轨迹外，按项目虚拟相机有效域评估。不同前端轨迹是完整系统比较的一部分；强行注入相同位姿得到的是后端比较，应单列。

## 下一 smoke 的最短路线

单次、单 GPU、同 6 GB 硬件，以现有 D01 原始流的一段 **30 源秒**先测原生系统启动和端到端数据链，预先冻结实际源窗/话题/K/外参；不作质量结论，也不声称已完成外部基线。建议一次进程墙钟上限 90 s，初始化及帧覆盖不足如实报告；将该预算和依赖安装/源码获取另行审批，期间不与当前 Oxford GPU 任务并发。先做 CPU 假身份和变换夹具，验证 test 图不会进入任何建图/优化路径、源时序、像素域及相机投影；再在授权后构建隔离副本并短跑，记录启动/编译失败、输入和消费数、队列、输出、单进程及整卡显存采样峰值、耗时、OMP/驱动与 CUDA 版本、OOM。6 GB 峰值未知，不调整分辨率或阈值掩盖 OOM。成功后再单独决定固定 heldout 全窗和多 seed；本 smoke 的 ROI、时间、资源与该决定不可混为正式对照。
