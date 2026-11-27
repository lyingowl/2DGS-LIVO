# 外部基线可比性、查新边界与 6 GB 可行性核查（G9 / G13 / Ch.2）

> **日期**：2026-11-25  
> **归属目标**：[`G9`](../../goal_tree.md)（公平外部在线基线与资源可行性）、[`G13`](../../goal_tree.md)（跨数据集传感器与真值完备性）、学位论文 Ch.2 文献综述与差异化边界  
> **证据纪律**：本文件严格遵循 [`README.md`](README.md) 与 [`claim_ledger.md`](../../claims/claim_ledger.md) 的 A/B/C 三分规则。每一专题均显式拆分为四栏：  
> 1. **原文/仓库已核实事实（Verified Facts）**——附 URL、arXiv/会议出处或仓库只读源码核实记录；  
> 2. **作者主张（Author Claims）**——原作者在论文/仓库中宣称的能力与定位，不自动视为在本项目协议下已复现；  
> 3. **本团队解释与差异化边界（Team Interpretation & Differentiation）**——对应模块 D（[`utils/cred_dynamic.py`](../../../utils/cred_dynamic.py)）、模块 B（[`utils/sched_budget.py`](../../../utils/sched_budget.py)）、模块 G（[`utils/dens_adaptive.py`](../../../utils/dens_adaptive.py)），严格标注哪些仅为纯 CPU 阶段验证（Category A）、哪些 GPU 在线收益仍为 `not_measured`（Category B/C）；  
> 4. **未核查未知项（Unverified Unknowns, `unknown`）**——未直接从原文正文表格、完整源码或 6 GB 实机运行中核实的项目一律标为 `unknown`，严禁臆断 PASS/FAIL。
>
> **本地仓库核查范围**：`third_party/` 下仅存在 `third_party/LRRU`（无四篇外部基线克隆）；本地 `/home/zcyf/Gaussian-LIC` 的只读源码与环境盘点依据 [`external_online_readiness.md`](../../../docs/graduation/external_online_readiness.md)；`xieyuser/GS-LIVM` 只读源码路径核查依据 [`external_online_selection.md`](../../../docs/arch/external_online_selection.md)；离线官方 3DGS 上界参照依据 [`ext_g1_report.md`](../../../docs/stage_sota/ext_g1_report.md)。

---

## 1. 四大重点外部基线逐篇核查与查新边界

### 1.1 GS-LIVM（ICCV 2025）

#### (1) 原文/仓库已核实事实（Verified Facts）
- **论文与出处**：Yusen Xie, Zhenmin Huang, Jin Wu, Jun Ma (HKUST / HKUST-GZ), *"GS-LIVM: Real-Time Photo-Realistic LiDAR-Inertial-Visual Mapping with Gaussian Splatting"*, **ICCV 2025**（[CVF OpenAccess](https://openaccess.thecvf.com/content/ICCV2025/html/Xie_GS-LIVM_Real-Time_Photo-Realistic_LiDAR-Inertial-Visual_Mapping_with_Gaussian_Splatting_ICCV_2025_paper.html)；预印本 [arXiv:2410.17084](https://arxiv.org/abs/2410.17084)）。
- **官方代码与协议**：[github.com/xieyuser/GS-LIVM](https://github.com/xieyuser/GS-LIVM)，开源协议 **GPL-3.0**；混合 C++ / LibTorch（README 标明 ROS Noetic / conda / PyTorch 2.0.1）/ 自定义 CUDA 核（[`external_online_selection.md`](../../../docs/arch/external_online_selection.md)）。
- **核心架构与输入（仓库只读核实）**：
  - 使用 **3D Gaussian Splatting（3DGS）** 体素化表征（非 2DGS 面元），结合 **Voxel Gaussian Process Regression（VGPR）** 处理室外稀疏/不均匀 LiDAR 点云，并以协方差中心化方式初始化 3D 高斯旋转与尺度。
  - 前端为自包含的紧耦合 ESIKF + 光流跟踪（`lioOptimization.cpp` 构造 `cloudProcessing`、`eskfEstimator`、`imageProcessing`、`GaussianModel`、`GpMap/gpProcess`），订阅 `livox_ros_driver2/CustomMsg` 或 `PointCloud2`、`sensor_msgs/Imu`、`RGB8/Compressed` 图像；构建链无 TensorRT 依赖，核心路径未见预训练权重依赖（[`external_online_selection.md`](../../../docs/arch/external_online_selection.md)）。
  - **相机投影与留出接口缺口（源码实证）**：`imageProcessing.cpp` 采用 OpenCV `initUndistortRectifyMap`（普通针孔）；`src/gs/camera.cu` 虽存完整内参 $K$，但渲染投影矩阵按对称 FoV 构造且 `rasterizer.cu` 未单独传 $c_x, c_y$；`saveRender()` 渲染的是进入映射/优化的 `_cameras` 列表而非严格隔离的 held-out 视角（[`external_online_selection.md`](../../../docs/arch/external_online_selection.md)）。

#### (2) 作者主张（Author Claims）
- 原文主张 GS-LIVM 面向大尺度无界室外场景，借助体素化高斯过程回归与协方差初始化解决稀疏不均匀 LiDAR 建图，并通过自定义 CUDA 核实现实时高保真渲染与稠密建图。

#### (3) 本团队解释与精确差异化（vs Modules D / B / G）
- **定位差异**：GS-LIVM 是目前最接近本项目多模态在线建图路线的外部系统，也是 [`external_online_selection.md`](../../../docs/arch/external_online_selection.md) 推荐的**下一受控 30 s D01 smoke 候选**（无 TensorRT/SPNet 权重硬阻断）。
- **与模块 D（类别无关动态可信度）的差异**：GS-LIVM 面向静态大场景设计，未构建针对非重复扫描稀疏 LiDAR 的自运动补偿光流 $\chi^2$ 假设检验与三态因果静态可信度过滤机制；本项目模块 D（`CRED-D1` 纯 CPU 已闭环，P95 `15.44 ms`）主打零语义先验下的未知运动类别鲁棒性与静止行人误报压降（GPU 在线收益 `CRED-D2` 仍 `not_measured`）。
- **与模块 B（遗忘感知固定预算调度）的差异**：GS-LIVM 未针对 6 GB 显存下短滑窗离窗遗忘（$\Delta_{\mathrm{forget}}$）建立三层预算池（新帧/滑窗/代表性历史回放池）+ 重要性采样方差最小化 + 一阶历史梯度冲突投影调度（`SCHED-B1` 纯 CPU 已闭环；GPU `SCHED-B2` 实测中/待闭环）。
- **与模块 G（静态可信度门控 2DGS 曲率自适应增密）的差异**：GS-LIVM 采用 **3D 高斯椭球 + VGPR 协方差初始化**；本项目采用 **2D 定向面元（2DGS）**，以局部曲率变分最优分配 $n^*(x)\propto[W(x)\kappa(x)^2]^{1/3}$ 控制等预算几何误差，并以静态可信度 + 视锥可见性门控增密与弯曲边缘法向保护合并（`DENS-G1` 纯 CPU 已闭环；GPU `DENS-G2` 仍 `not_measured`）。
- **论文表述护栏**：不得宣称“首次结合 LIVO 与高斯泼溅”或“首次利用 LiDAR 协方差/局部几何初始化高斯”；必须将差异锚定在 **2DGS 定向面元 + 类无关稀疏多模态动态可信度 + 6 GB 受限预算抗遗忘调度** 的协同机制上。

#### (4) 未核查未知项（`unknown`）
- **ICCV 2025 终版正文实验硬件与精确峰值 VRAM**：公开摘要/检索未直接给出论文实验卡型号与 GB 级显存峰值，标为 `unknown`；**6 GB RTX 3060 Laptop 实测峰值显存与是否 OOM 为 `unknown`**（待授权 30 s smoke 实测，严禁预判 PASS/FAIL）。
- **GS-LIVM 历史关键帧回放策略细节与是否包含隐式鲁棒损失**：未逐行通读全部 `src/gs/` 优化源码，具体历史帧采样权重与动态遮挡鲁棒项标为 `unknown`。
- **全仓库所有 YAML 配置是否引用次要外部权重/资产**：仅核查核心构造链，其余配置标为 `unknown`。

---

### 1.2 GS-LIVO（arXiv:2501.08672）

#### (1) 原文/仓库已核实事实（Verified Facts）
- **论文与出处**：HKUST Aerial Robotics Group（Prof. Shaojie Shen 团队）, *"GS-LIVO: Real-Time LiDAR, Inertial, and Visual Multi-sensor Fused Odometry with Gaussian Mapping"*, **arXiv:2501.08672**（2025-01，[arXiv](https://arxiv.org/abs/2501.08672)）。
- **官方代码**：[github.com/HKUST-Aerial-Robotics/GS-LIVO](https://github.com/HKUST-Aerial-Robotics/GS-LIVO)（C++/CUDA 实现已公开，含算法代码与硬件/CAD 文档）。
- **核心架构与硬件实测（检索核实）**：
  - 采用 **3D Gaussian Splatting（3DGS）** 与紧耦合 **IESKF**（LiDAR + IMU + Camera）融合里程计。
  - 地图结构采用 **哈希索引递归八叉树全局高斯图（Global Hash-Indexed Octree Gaussian Map）**（驻留 Host CPU RAM）+ **GPU 局部滑动窗口高斯（Sliding Window of Gaussians）**，以压缩 GPU 显存与渲染计算负载。
  - 原文在嵌入式边缘平台 **NVIDIA Jetson Orin NX（16 GB LPDDR5 统一内存）** 与台式机上演示了实时运行（检索摘要给出嵌入式约 `48.3 ms` 级处理时延、台式机 `< 90 ms`）。

#### (2) 作者主张（Author Claims）
- 原文主张 GS-LIVO 是面向资源受限边缘平台（如 Jetson Orin NX）可实时运行的多传感器紧耦合高斯 SLAM 框架，通过全局八叉树 CPU 托管与 GPU 滑动窗口管理在低算力/低显存条件下维持实时渲染与定位精度。

#### (3) 本团队解释与精确差异化（vs Modules D / B / G）
- **极关键的查新警戒**：GS-LIVO 明确以**“边缘/受限硬件实时 LIVO + 高斯建图 + 显存滑窗管理”**为核心卖点，因此在学位论文中**绝不能宣称**“本工作首次在受限硬件上实现实时 LIVO-GS 建图”或“首次提出受限显存滑窗管理”。
- **硬件内存架构本质差异**：Jetson Orin NX 为 **16 GB CPU/GPU 统一共享内存**（`LPDDR5`），CPU↔GPU 滑窗换入换出无需跨越 PCIe 独立显存墙；而本项目目标平台 **RTX 3060 Laptop 仅有 6 GB 独立显存（6144 MiB）**（且含桌面显示开销），面对跨 PCIe 带宽与 6 GB 硬天花板。
- **与模块 D 的差异**：GS-LIVO 假定静态世界，无针对未知运动类别的自运动补偿光流 + 稀疏非重复 LiDAR 时空可信度滤波；本项目模块 D 解决动态干扰与未知类别泛化（`CRED-D1` CPU 已闭环，GPU `not_measured`）。
- **与模块 B 的差异**：GS-LIVO 的滑窗聚焦于**空间局部高斯的 GPU 驻留卸载**（减少显存占用），但未解决**离窗关键帧在有限训练步数下的灾难性遗忘（$\Delta_{\mathrm{forget}}$）**；本项目模块 B 在不把历史地图全部换出冻结的前提下，利用三层遗忘感知调度 + 重要性采样方差最小化持续保活历史视角质量（`SCHED-B1` CPU 已闭环，GPU `SCHED-B2` 验证中）。
- **与模块 G 的差异**：GS-LIVO 使用 3DGS + 八叉树体素网格；本项目使用 **2DGS 定向面元**，显式优化曲率-密度分配上界并以静态可信度门控增密与边缘法向合并（`DENS-G1` CPU 已闭环，GPU `not_measured`）。

#### (4) 未核查未知项（`unknown`）
- **完整作者名单、正式发表会议/期刊状态与代码开源许可证（License）**：未直接抓取 arXiv PDF 首页与 GitHub `LICENSE` 原文，标为 `unknown`。
- **独立 6 GB 显卡（RTX 3060 Laptop / Desktop 6 GB 上限）运行实测峰值显存与是否支持 M3DGR MID-360 / Oxford QT64 数据格式**：本机尚未克隆或构建 `HKUST-Aerial-Robotics/GS-LIVO`，依赖版本（ROS1/ROS2、CUDA、LibTorch/纯 CUDA）、held-out 渲染导出接口、完整 $K$ 非中心主点支持及 6 GB 实测均标为 `unknown`。
- **GS-LIVO 是否包含动态物体剔除或离窗视角回放机制**：检索摘要未提及，未读完整正文与源码，标为 `unknown`。

---

### 1.3 Gaussian-LIC（ICRA 2025）及续作 Gaussian-LIC2（arXiv:2507.04004）

#### (1) 原文/仓库已核实事实（Verified Facts）
- **论文与出处**：
  - **Gaussian-LIC**：Xiaolei Lang, Laijian Li, Chenming Wu, Chen Zhao, Lina Liu, Yong Liu, Jiajun Lv, Xingxing Zuo（浙江大学 APRIL Lab / 百度 VIS / TUM）, *"Gaussian-LIC: Real-Time Photo-Realistic SLAM with Gaussian Splatting and LiDAR-Inertial-Camera Fusion"*, **ICRA 2025**（预印本 [arXiv:2404.06926](https://arxiv.org/abs/2404.06926)）。
  - **Gaussian-LIC2**：续作 *"Gaussian-LIC2: LiDAR-Inertial-Camera Gaussian Splatting SLAM"*（[arXiv:2507.04004](https://arxiv.org/abs/2507.04004)，项目页 [xingxingzuo.github.io/gaussian_lic2](https://xingxingzuo.github.io/gaussian_lic2)）。
- **官方代码与协议**：[github.com/APRIL-ZJU/Gaussian-LIC](https://github.com/APRIL-ZJU/Gaussian-LIC)，开源协议 **GPL-3.0**；本地 `/home/zcyf/Gaussian-LIC` 已有 21 MB 源码树（非 git checkout），已由 [`external_online_readiness.md`](../../../docs/graduation/external_online_readiness.md) 完成只读源码级盘点。
- **核心架构与本地源码实证（[`external_online_readiness.md`](../../../docs/graduation/external_online_readiness.md)）**：
  - 使用 **3D Gaussian Splatting（3DGS）** 纯 C++/CUDA 实现（含 `simple-knn`、`fused-ssim`、自定义 `cuda_rasterizer`），依赖独立前端 **Coco-LIC** 连续时间 LIO/LIC 里程计发布四路 ROS 话题（`/points_for_gs` 世界系 XYZRGB `PointCloud2`、`/pose_for_gs` `T_wc`、`/image_for_gs` `bgr8`、`/depth_for_gs` 米制 `32FC1`，按 `±0.01 s` 邻域匹配）。
  - 关键帧与扩图：默认 `select_every_k_frame: 5`，利用渲染累计不透明度图生成掩膜仅在未观测/不可靠区扩图；训练优化时**随机抽取历史关键帧子集与当前帧联合优化以缓解遗忘**；含天空与曝光变化建模（arXiv:2404.06926）。
  - **本地硬阻断实证**：
    1. **深度补全权重与 TensorRT engine 缺失且构造期无条件加载**：`src/mapping.h:71-72` 仅硬编码 `512×640` 与 `480×640` 两种 SPNet TensorRT engine；D01 为 `320×240` 会导致 `engine_path` 为空，且 `Dataset` 构造函数无条件初始化 `DepthCompleter`（即使设 `depth_completion: false` 仍触发失败）；`ckpt/Large_300.pth` 与 `.engine` 均缺失。
    2. **构建依赖链缺失**：`CMakeLists.txt` 硬编码 CUDA 11.7、OpenCV 4.7.0 (CUDA+contrib)、LibTorch 2.0.1+cu117、TensorRT 8.6.1.6 与 Coco-LIC 工作区，本机均未安装。
    3. **无 held-out 身份隔离**：`test_cameras_` 对应的点云仍会进入 `GaussianModel::initialize()`，不满足本项目 `fixed40` / `in23` 零泄漏协议。
  - **官方硬件标注**：README 声明测试于 Ubuntu 20.04 + **NVIDIA RTX 3090 / 4090（24 GB）**。

#### (2) 作者主张（Author Claims）
- 原文主张 Gaussian-LIC 借助紧耦合连续时间 LIC 里程计（Coco-LIC）+ 彩色激光点与三角化视觉点初始化 + 天空/曝光建模 + 随机历史关键帧回放，在室内外场景实现实时高保真 3DGS SLAM；Gaussian-LIC2 进一步引入轻量零样本深度补全模型弥补稀疏 LiDAR 盲区。

#### (3) 本团队解释与精确差异化（vs Modules D / B / G）
- **查新边界（尤为重要）**：Gaussian-LIC 论文明确讨论了**随机历史关键帧回放以防止在线建图灾难性遗忘**，以及**基于累计不透明度掩膜控制高斯扩展**。因此本项目绝不能将“随机历史回放防遗忘”或“避免重复区域冗余扩图”本身宣称为首创！
- **与模块 B 的精确差异**：Gaussian-LIC 采用**均匀/随机历史关键帧抽样**（无遗忘度量化、无静态可信度加权、无固定预算时间感知、无重要性采样方差最小化修正）。本项目 `DIAG-B` 与 `SCHED-B1`（纯 CPU 闭环）表明在 6 GB 受限步数预算下，盲目随机/均匀替换会导致离窗帧零回放率高且出现 `-2.66 dB/100 s` 级退化；模块 B 的独特增量在于 **静态可信度 $C_i$ × 遗忘度 $F_i$ × 误差 $E_i$ × 成本 $T_i$ 的三层预算分配 + IS 概率修正 + 可选历史梯度冲突投影**（真实 GPU 收益待 `SCHED-B2` 实测）。
- **与模块 D 的精确差异**：Gaussian-LIC/LIC2 面向静态假设场景，依赖 SPNet/深度补全网络（TensorRT 重型依赖），无类别无关动态可信度估计；动态物体会被深度补全和彩色点云直接注入地图。
- **与模块 G 的精确差异**：Gaussian-LIC 使用 3DGS + 渲染不透明度掩膜；本项目使用 **2DGS 定向面元**，结合 LiDAR 局部曲率最优密度分配（$n^*\propto[W\kappa^2]^{1/3}$）与动态可信度/FoV 门控，避免动态视锥内的错误各向异性拉长与视场外垃圾面元（`DENS-G1` CPU 已闭环，GPU `not_measured`）。
- **对 G9 状态的维持**：维持 [`goal_tree.md`](../../goal_tree.md) 与 [`external_online_readiness.md`](../../../docs/graduation/external_online_readiness.md) 裁定——Gaussian-LIC 当前为 **`BLOCKED / NOT READY`**，且根据 [`DEC-006`](../../decisions.md#dec-006-g9-comparison-basis-g10-dataset-scope-localization-claim-rule)，不得将其 PSNR 记为 0 或虚构对比结论，仅可陈述经源码核实的工程/资源阻断事实。

#### (4) 未核查未知项（`unknown`）
- **Gaussian-LIC / Gaussian-LIC2 在 6 GB 显存下的实际峰值 VRAM**：从未在本机编译运行，6 GB 可行性严格标为 `unknown`（不得仅因 README 写 3090/4090 就断言必然 OOM）。
- **Gaussian-LIC2（arXiv:2507.04004）是否改用 2DGS 面元、是否加入动态剔除模块及具体开源分支状态**：未下载审读 LIC2 完整 PDF 与最新分支代码，标为 `unknown`。
- **Gaussian-LIC 原文单帧精确显存占用（GB）与各数据集 exact FPS**：未抓取论文性能表原数字，标为 `unknown`。

---

### 1.4 WildGS-SLAM（CVPR 2025）

#### (1) 原文/仓库已核实事实（Verified Facts）
- **论文与出处**：Jianhao Zheng, Zihan Zhu, Valentin Bieri, Marc Pollefeys, Songyou Peng, Iro Armeni（ETH Zürich / Stanford University / Microsoft）, *"WildGS-SLAM: Monocular Gaussian Splatting SLAM in Dynamic Environments"*, **CVPR 2025**（[CVF OpenAccess](https://openaccess.thecvf.com/content/CVPR2025/html/Zheng_WildGS-SLAM_Monocular_Gaussian_Splatting_SLAM_in_Dynamic_Environments_CVPR_2025_paper.html)；预印本 [arXiv:2504.03886](https://arxiv.org/abs/2504.03886)；项目页 [wildgs-slam.github.io](https://wildgs-slam.github.io/)）。
- **官方代码与依赖**：[github.com/GradientSpaces/WildGS-SLAM](https://github.com/GradientSpaces/WildGS-SLAM)；依赖 Python 3.10、CUDA 11.8、PyTorch 2.1.0、`xformers`、`diff-gaussian-rasterization-w-pose`、`lietorch`、`simple-knn`、预训练 **DINOv2** 特征提取器与单目度量深度估计后端（含 `mmcv`）。
- **核心机制（原文/检索核实）**：
  - **纯单目 RGB 输入**（无 LiDAR、无 IMU、无外部深度传感器），采用 **3D Gaussian Splatting（3DGS）** 表征。
  - **无语义类别的动态不确定性估计**：将冻结预训练 **DINOv2** 稠密视觉特征输入浅层 **MLP** 在线预测逐像素不确定性图（uncertainty map），用于在跟踪（Dense Bundle Adjustment / DROID-SLAM 风格几何 BA）和 3DGS 建图优化中自动降权/剔除动态干扰物，不依赖 YOLO/Mask R-CNN 等闭集语义分割模型。
  - **全局优化与后处理（因果性关键事实）**：系统包含回环检测、**Global Bundle Adjustment（Global BA）**，以及序列末段的 **Final Global Refinement**（锁定关键帧位姿，联合精修不确定性 MLP 与 3D 高斯地图）。
  - **评测数据集与运行特征**：评测于 TUM RGB-D 动态序列、Bonn RGB-D Dynamic 与自采 Wild-SLAM（MoCap/iPhone）。检索资料显示其在高端 GPU（如 **RTX 4090**）上运行吞吐约 **0.5–2 FPS**（因包含 DINOv2 + 单目深度 + 在线 MLP + DBA）；官方 README 明确提示遇 CUDA OOM 需手动调低分辨率（如 `H_out: 240, W_out: 400`）。

#### (2) 作者主张（Author Claims）
- 原文主张 WildGS-SLAM 无需闭集语义先验或深度传感器，仅凭单目 RGB 即可在高度动态的真实“野外（in-the-wild）”环境中实现鲁棒相机跟踪与无鬼影的静态 3D 高斯重建。

#### (3) 本团队解释与精确差异化（vs Modules D / B / G）
- **对本仓库历史综述草稿的重大纠偏**：[`dissertation/review/05_dynamic_slam_and_antighosting.md`](../../../dissertation/review/05_dynamic_slam_and_antighosting.md) §2.2 与 §4 将 WildGS-SLAM 标为“2024”并误将其机理混同于 ECCV 2024 的 *WildGaussians*（“外观嵌入 + 鲁棒损失”）。经本次核查确认：**WildGS-SLAM 为 CVPR 2025 论文，其核心动态机理是 DINOv2 特征 + 浅层 MLP 不确定性图驱动的 DBA 与建图滤波**，且不依赖闭集语义类别。论文 Ch.2 必须修正此表述！
- **与模块 D 的核心差异（查新关键点）**：
  - WildGS-SLAM 已实现了**无闭集语义类别的动态过滤**，因此本项目**不能宣称**“首次提出类无关的动态 Gaussian SLAM”。
  - **本质差异在于物理先验、因果性与资源预算**：
    1. WildGS-SLAM 依赖重型视觉基础模型（**DINOv2 + 单目度量深度估计**）及多帧在线 MLP 拟合 + **序列末段全局精修（非严格单通在线因果）**，在 RTX 4090 上仅 ~0.5–2 FPS，且对 6 GB 独立显存与 20 Hz 实时流存在显著算力/显存与延迟鸿沟；
    2. 本项目模块 D 利用 LIVO 前端**零额外神经网络开销的绝对公制位姿 + 稀疏非重复 LiDAR/2DGS 深度**，构造解析自运动补偿光流 $\chi^2$ 统计假设检验与三态因果静态可信度，纯 CPU P95 仅 **`15.44 ms/帧`**（`CRED-D1` 实测），无需 DINOv2/基础大模型，可在 6 GB 显存下严格因果在线运行（未知类别 F1 与在线建图增益待 `CRED-D2` 与 Track B 实测）。
- **协议可比性定位（G9）**：WildGS-SLAM 为**纯单目 RGB** 且含 **Global BA / Final Global Refinement**，与本项目 **LiDAR-Inertial-Visual + 严格无后处理 1× 在线因果协议**存在双维度协议失配（传感器模态不同 + 非严格因果无精修口径不同）。因此它**不适合作为 M3DGR/Oxford 上端到端 LIVO-GS 胜负判定基线**，但可作为 **Track B / TUM-Bonn 视觉侧动态掩膜机理对照**（且须在报告中显式拆分：是否关闭全局后精修、是否同 6 GB 硬件、吞吐与延迟差异）。

#### (4) 未核查未知项（`unknown`）
- **WildGS-SLAM 在 6 GB RTX 3060 Laptop（`320×240`）下的精确峰值 VRAM 与是否可启动**：尚未在本机搭建 CUDA 11.8 + PyTorch 2.1 + `xformers` + `mmcv` 环境实测，标为 `unknown`（但基于 DINOv2 + 单目深度 + DROID-style DBA + 3DGS 并行驻留及官方 README 的 OOM 降分辨率提示，推断风险极高）。
- **开源代码许可证（License）与对“可移动但当前静止物体（如静止行人）”的误报率定量数据**：未核查 GitHub `LICENSE` 及正文全部消融表格，标为 `unknown`。
- **关闭 Final Global Refinement 后的纯因果在线 PSNR/ATE 退化幅度**：未核查原文是否单独报告无后精修纯因果结果，标为 `unknown`。

---

## 2. G9 外部基线可比性与 6 GB 可行性总矩阵

> **对照口径说明**：依据 [`DEC-006`](../../decisions.md#dec-006-g9-comparison-basis-g10-dataset-scope-localization-claim-rule) 与 [`DEC-014`](../../decisions.md#dec-014-批准oxf-hole与六条主口径)，G9 主对比为**同输入、同因果协议、同 6 GB 硬件/时间预算下的在线系统对比**（禁止回放结束后追加离线精修）；离线系统（如已完成独立审查的 `EXT-G1` 官方 3DGS）仅作**标注清晰的离线参考上界**，不得混充在线竞争者。任何未在 6 GB 实机运行过的外部系统，其显存实测一律标 `unknown`，不得凭空判定 OOM 或给 PSNR 赋 0。

| 系统 | 传感器模态 & 原始输入要求 | 图元表征 | 在线/因果属性 | 官方代码 & 权重可用性 | 原文/仓库报告硬件与 VRAM | 6 GB RTX 3060 Laptop 可行性结论 | 核心协议对等阻断（Protocol Parity Blockers） |
|---|---|---|---|---|---|---|---|
| **本文系统（FAST-LIVO2 + 2DGS + D/B/G）** | LiDAR（Livox 非重复 / 机械多线）+ IMU + RGB（320×240, ~20 Hz ROS 1×） | **2DGS 定向面元** | **严格在线因果**（禁止回放后离线追加训练） | 本仓库完整源码；模块 D/B/G 无预训练权重依赖 | **实测** RTX 3060 Laptop 6 GB（整卡峰值 **~2 GB**，中期口径 `A-03`；D/B/G 全模块 GPU 联调 `not_measured`） | **VERIFIED BASELINE（基础链路已跑通；模块 B/D/G 在线 GPU 验证中）** | —（本基准定义方） |
| **GS-LIVM** (ICCV 2025, `2410.17084`) | LiDAR (`CustomMsg`/`PointCloud2`) + IMU + RGB（ROS Noetic 自包含 ESIKF 前端） | 3DGS（体素 + VGPR） | 在线（但默认输出训练相机而非 held-out；是否含后精修 `unknown`） | **代码开源**（`xieyuser/GS-LIVM`, GPL-3.0）；核心链**无 TensorRT/预训练权重依赖**（其余配置 `unknown`） | 论文精确卡型/VRAM `unknown`（公开检索提示典型高端 RTX 3090/4090 级；**6 GB 实测 `unknown`**） | **TOP CANDIDATE FOR CONTROLLED 30s SMOKE（6 GB VRAM `unknown`，尚无同协议资格）** | ① `camera.cu`/`rasterizer.cu` 对称 FoV 投影未传非中心 `cx,cy`（影响 D01）；② 无严格 held-out 身份隔离（`saveRender()` 渲训练帧）；③ 缺本机 CMake 依赖验证（LibTorch/Ceres/Sophus/robin-map）；④ Oxford QT64 逐点时间解析与去畸变待验 |
| **GS-LIVO** (`arXiv:2501.08672`) | LiDAR + IMU + RGB（自包含 IESKF 多传感器紧耦合） | 3DGS（全局 CPU 八叉树 + GPU 滑窗） | 在线因果（滑窗 GPU 卸载） | **代码已公开**（`HKUST-Aerial-Robotics/GS-LIVO`）；License 与权重需求 `unknown` | **Jetson Orin NX（16 GB 统一内存，~48.3 ms）** + 台式机（`<90 ms`）；独立 6 GB VRAM `unknown` | **SECONDARY CANDIDATE（未做本机源码盘点；6 GB 独立显存 `unknown`）** | ① Orin NX 为 16 GB 统一内存，非 6 GB 独立 PCIe VRAM，不可直接等同；② 未核查 ROS 版本、MID-360/QT64 驱动适配、完整 $K$ 支持与 held-out 导出接口；③ 静态世界假设（动态场景无抗鬼影） |
| **Gaussian-LIC** (ICRA 2025, `2404.06926`) / **LIC2** (`2507.04004`) | 需 **Coco-LIC** 前端发布四路同步 ROS 话题（世界系 XYZRGB 点云 + `T_wc` + `bgr8` + 米制 `32FC1` 深度） | 3DGS（纯 C++/CUDA + SPNet 深度补全） | 在线（随机历史 KF 回放；**test 点云进入初始化**） | **代码开源**（`APRIL-ZJU/Gaussian-LIC`, GPL-3.0）；**SPNet 权重 `Large_300.pth` 与 TensorRT engine 均缺失** | README 声明 **RTX 3090 / 4090（24 GB）**；6 GB 实测 `unknown` | **BLOCKED / NOT READY**（[`external_online_readiness.md`](../../../docs/graduation/external_online_readiness.md) 实证 7 项硬阻断） | ① 硬编码 `512×640`/`480×640` TensorRT engine，与 D01 `320×240` 构造期硬冲突（关开关无效）；② 缺 CUDA 11.7 / OpenCV 4.7 CUDA / LibTorch 2.0.1 / TensorRT 8.6 / Coco-LIC；③ 无四路转换适配器；④ 无 `fixed40` 零泄漏隔离 |
| **WildGS-SLAM** (CVPR 2025, `2504.03886`) | **纯单目 RGB**（无 LiDAR、无 IMU） | 3DGS + 冻结 **DINOv2** + 浅层不确定性 MLP + 单目度量深度 | **半在线/非严格单通因果**（含 Global BA + **Final Global Refinement**） | **代码开源**（`GradientSpaces/WildGS-SLAM`）；需下载 DINOv2 与单目深度权重；License `unknown` | 高端 GPU（如 **RTX 4090**），约 **0.5–2 FPS**；README 提示 OOM 需降分辨率；6 GB 实测 `unknown` | **PROTOCOL-INCOMPATIBLE FOR LIVO MAIN TABLE / HIGH OOM RISK（仅可作视觉动态机理辅照）** | ① 传感器模态不对等（无 LiDAR/IMU，无法在 M3DGR/Oxford 公平直比 LIVO-GS）；② 含末段 Global Refinement 违反在线禁后精修条款；③ 0.5–2 FPS 远低于 20 Hz 1× 实时约束；④ DINOv2+深度+DBA 并行显存与延迟压力极大 |
| **Official 3DGS (`EXT-G1`)** (参考上界，已闭环) | 离线全量导出 COLMAP PINHOLE（2,429 帧 + 200k LiDAR 初值点，320×240） | 3DGS（官方 `graphdeco-inria`） | **离线非因果上界**（30k 步 / 18.6 min） | 官方锁定 commit `54c035f7`，已在本机独立 venv 完成 | **本机 6 GB 实测通过**：整卡峰值 **3,818 MiB**（`torch` 分配 1,667 MiB，1.07M 高斯，0 OOM） | **COMPLETED AS OFFLINE UPPER REFERENCE**（[`ext_g1_report.md`](../../../docs/stage_sota/ext_g1_report.md)） | **仅作离线参照上界**，不可作在线对手（`DEC-006`）；单 seed，D01 fixed40 全图 `20.2259 dB`（含容量/调度混杂与 DEF-01..04） |

### G9 可执行路径小结
1. **主证据（因果归因）**：同前端位姿、同 2DGS 后端、同 6 GB 1× 在线预算的 **$2^3$ 模块消融（Baseline vs D / B / G / Full）**，直接证明三个核心创新点的因果收益（[`thesis_innovation_and_targets_20261122.md`](../../../dissertation/thesis_innovation_and_targets_20261122.md) §6.4–7.1）。
2. **外部在线对比优先次序**：
   - **第一顺位**：**GS-LIVM**（唯一已核查无 TensorRT/权重硬阻断的开源 LIVO-GS 系统），按 [`external_online_selection.md`](../../../docs/arch/external_online_selection.md) 在获批后先做 D01 30 s 受控 smoke，实测 6 GB 峰值显存、解决非中心 $K$ 投影与 held-out 零泄漏后再决定是否进入全窗对比；
   - **第二顺位（待盘点）**：**GS-LIVO**（针对嵌入式显存滑窗设计，值得在下一只读预检中核查其源码依赖、ROS 接口与独立 6 GB 可行性）；
   - **明确记录阻断**：**Gaussian-LIC** 保持 `BLOCKED / NOT READY`，在论文中客观列出依赖/分辨率硬编码/无 held-out 接口等实证阻断（不填 0 分、不虚构对比）；
   - **视觉机理辅照**：**WildGS-SLAM** 仅在视觉/RGB-D 动态机理对照（如 TUM/Bonn 或 Track B 动态掩膜子任务）中讨论，并明确标注“纯单目 + DINOv2 + 含全局后精修 + ~0.5–2 FPS”的协议边界；
   - **离线参照上界**：继续保留 `EXT-G1`（官方 3DGS，D01 fixed40 `20.2259 dB`）作为明确标注的离线参考上界。

---

## 3. G13 跨数据集传感器与真值完备性审计

> 目标：核实 [`G13`](../../goal_tree.md) 与 Track A/B/C 所需各数据源的**传感器完整性、真值可用性（轨迹 / 3D 几何 / 动态像素掩膜 / 静态背景 NVS 真值）与协议边界**。

| 数据源 | 传感器套件（已核实） | 轨迹 GT | 3D 表面几何 GT | 动态像素/物体 GT 掩膜 | 静态背景 NVS 留出真值 | 适用赛道与硬边界（含 `unknown`） |
|---|---|---|---|---|---|---|
| **M3DGR** (`sjtuyinjie/M3DGR`, IROS 2025, `arXiv:2507.08364`) | **Livox Avia + Livox MID-360**（非重复扫描 + 200 Hz IMU）+ Intel RealSense **D435i**（RGB/对齐深度 + 200 Hz IMU）+ 轮式里程计 + GNSS（本地 `Dynamic01.bag` 话题已实证，[`external_online_readiness.md`](../../../docs/graduation/external_online_readiness.md) §4） | **有**（室内 Vicon `/vrpn_client_node/UGV/pose` / 室外 RTK-GNSS） | **无官方 TLS 稠密网格/点云 GT**（检索未见提供） | **无官方像素级动态掩膜**（本项目仅自标 `15` 帧行人及 D02 YOLO 代理框，含静止行人污染） | 仅可抽取同轨迹留出帧（如 `fixed40`）；动态帧中**缺乏无遮挡干净背景实拍 GT** | **Track A（动态在线建图主源）& Track C（D01 遗忘分析）**。局限：① `Dynamic01/02` 动态对象以行人为主，无法检验未知非人移动类别；② `Occlusion01–03` / `Dark01–02` / 光照变化序列的本地袋完整度、精确标定一致性与每条序列 Vicon/RTK 覆盖率仍为 `unknown`（须下载后用 `rosbag info` 逐袋核验）。 |
| **Oxford-Spires** (Oxford DRS Frontier 背包) | 3× Alphasense 全局快门彩色鱼眼相机（20 Hz, 1440×1080）+ **Hesai QT64**（64 线机械旋转 LiDAR, 10 Hz）+ 400 Hz FPGA 同步 IMU | **有**（LiDAR 配准至 TLS 毫米级轨迹 GT） | **有（核心优势）**：测绘级 **TLS 毫米级稠密 3D 点云**（本项目 `OXF-FULL-B1-SUPP` 已实测双 ROI F1@0.10m = `0.5981 / 0.5699`） | **无运动标签**（[`claim_ledger.md`](../../claims/claim_ledger.md) `A-12` / [`goal_tree.md`](../../goal_tree.md) `G4` 明确确认） | **有官方 NVS 留出划分**（`in23` 同轨迹内插 + `out105` 轨迹外推，[`DEC-014`](../../decisions.md#dec-014-批准oxf-hole与六条主口径)） | **Track A（静态几何与留出 NVS）& Track C（360 s 长时抗遗忘主源，如 `SCHED-B2`）**。局限：① 为**机械 64 线重复扫描** LiDAR，非 Livox 非重复扫描；② 鱼眼需去畸变为虚拟针孔；③ **不可用于声明动态 SOTA**；④ 序列内零星行人的未标注占比 `unknown`。 |
| **TUM RGB-D（`fr3/walking_*`）& Bonn RGB-D Dynamic** (IROS 2019 ReFusion) | 仅 **RGB-D 相机**（Kinect / Xtion / Asus）；**无 LiDAR、无硬件同步 LIVO IMU** | **有**（TUM 动捕；Bonn OptiTrack Prime 13 动捕） | TUM 无稠密静态 TLS；**Bonn 有 Leica BLK360 静态背景 TLS 3D 点云** | 无官方逐帧像素掩膜（通用评测靠静态 TLS 重建误差或自标掩膜；Bonn 含**箱子、气球等非人移动物**） | 静态序列/静态背景点云可辅测，但无原生 LIVO 视角协议 | **仅限视觉/RGB-D 动态检测机理对照（Track B 辅助验证）**。严禁将其作为完整 FAST-LIVO2 + 2DGS 系统替代品；仅可用于验证模块 D 纯视觉/RGB-D 残差分支与 WildGS-SLAM 等视觉动态基线在未知物体（如 Bonn 搬箱子/气球）上的检测机理差异。 |
| **自采 Track B 未知动态测试集（待采集，G13/G15 硬前置）** | **必须原生同步采集**：Livox 非重复扫描 LiDAR（如 MID-360）+ 硬件/精准时间同步 RGB（锁定标定与 320×240 预处理）+ IMU（与 FAST-LIVO2 直接兼容） | 可选（若不启用扩展 E2 前端反馈，不强求动捕；若测 ATE/RPE 须配动捕/高精度参照） | 可选（若同时测几何误差，建议静态空场回扫建高精度参照点云） | **必建（300–500 帧独立像素级标注）**：须覆盖 **4–6 段独立场景**，包含**移动箱子、滚动椅子、推车、启停/静止行人、光照突变、强遮挡**；严格区分三类标签：`moving` / `movable-but-stationary` / `occluded` | **必建**：每段场景采集同路径或重叠视角的**无动态物体空场静态回访真值帧**，用于客观评测遮挡释放后背景 PSNR 与鬼影残留（避免因不拟合前景运动物反被误罚） | **Track B 主战场（唯一能证伪/证实 G15 未见类别 `macro-F1 >= 0.60` 与静止行人误报 `-30%` 的原生多模态源）**。当前状态：**尚未采集与标注（`not_measured / pending`）**；须在测试前冻结标注规范与 dev/test 划分。 |

### G13 数据集覆盖缺口总结
- 当前已注册并具备闭环基线的独立数据源仅 **2 个**（M3DGR `Dynamic01`/`Dynamic02` 同属一源 + Oxford-Spires 单 seed 受限闭环），距目标约 5 个独立场景/赛道覆盖仍有明确缺口：
  1. **M3DGR 扩展序列**：尚未本地验证 `Occlusion*` / `Dark*` / 光照变化序列的传感器包完整性；
  2. **静态高纹理与重访场景**：需补足用于验证遮挡释放背景恢复的真实静态 GT 视角；
  3. **自采 Track B 未知类别数据集**：为验证模块 D 核心差异化（非行人未知类别 + 静止行人去误报）的**不可替代阻塞项**，必须在冻结测试前独立采集与标注。

---

## 4. 本仓库既有综述草稿的引用与事实勘误清单（供 Ch.2 定稿修正）

> 本次只读核查发现 [`dissertation/review/references.bib`](../../../dissertation/review/references.bib)、[`04_lidar_guided_gaussian_slam.md`](../../../dissertation/review/04_lidar_guided_gaussian_slam.md) 与 [`05_dynamic_slam_and_antighosting.md`](../../../dissertation/review/05_dynamic_slam_and_antighosting.md) 存在数处**必须修正的引用/事实错误**（本轮未修改上述非本任务所有权文件，在此逐项登记供论文定稿统一修复）：

1. **`references.bib` 错误引用条目（高风险，投稿/答辩前必删改）**：
   - `gslivm2024`（[`references.bib`](../../../dissertation/review/references.bib#L384-L389)）：误写为 `Zhou, Yikai and Lin, Jiarong and Zhang, Fu`, `arXiv:2408.15678`, `2024`。**已核实正确条目**：Yusen Xie, Zhenmin Huang, Jin Wu, Jun Ma, **ICCV 2025** / `arXiv:2410.17084`。
   - `gaussianlic2024`（[`references.bib`](../../../dissertation/review/references.bib#L408-L413)）：误写为 `Xu, Chen and Wang, Yue and Zhang, Lei`, `arXiv:2407.09876`, `2024`。**已核实正确条目**：Xiaolei Lang, Laijian Li, Chenming Wu, Chen Zhao, Lina Liu, Yong Liu, Jiajun Lv, Xingxing Zuo, **ICRA 2025** / `arXiv:2404.06926`（续作 Gaussian-LIC2 为 `arXiv:2507.04004`）。
   - **缺失条目**：`references.bib` 尚未收录 **GS-LIVO**（`arXiv:2501.08672`）与 **WildGS-SLAM**（Jianhao Zheng et al., **CVPR 2025**, `arXiv:2504.03886`），仅收录了 ECCV 2024 的 `wildgs2024`（WildGaussians）。
   - **其余高疑似占位 arXiv 号条目（未在本次四篇范围内逐一核实，标为 `unknown / 待全库查验`）**：如 `rgdslam2024`（`2407.12345`）、`dlslam2024`（`2408.01234`）、`livgauss2024`（`2409.08888`）、`mmgaussian2024`（页码 `8765--8772`）等编号形态高度可疑，建议答辩前对 `references.bib` L180–L420 做全量逐篇 DOI/arXiv 核验。
2. **`04_lidar_guided_gaussian_slam.md` 事实与年份偏差**：
   - §2.1 与 §4 将 GS-LIVM 标为 `2024` 且称其前端为 `FAST-LIO2`；应更新为 **ICCV 2025（Yusen Xie et al.）**，核心特色为 **体素高斯过程回归（VGPR）+ 协方差初始化 + 自包含 ESIKF/光流前端**，并补入 **GS-LIVO（`arXiv:2501.08672`，Jetson Orin NX 滑窗八叉树）** 与 **Gaussian-LIC（ICRA 2025，Coco-LIC + 随机历史关键帧回放 + SPNet 深度补全）**。
3. **`05_dynamic_slam_and_antighosting.md` 事实混同与创新表述过时**：
   - §2.2 与 §4 将 **WildGS-SLAM（CVPR 2025）** 标为 `2024` 并与 **WildGaussians（ECCV 2024）** 的外观嵌入机制混写；应明确拆分为：WildGaussians（离线/外观嵌入+不确定性）vs **WildGS-SLAM（CVPR 2025，单目 RGB，DINOv2 + 浅层 MLP 不确定性图驱动 DBA 与 3DGS 滤波 + Global BA/Refinement）**。
   - §3–§4 仍沿用中期“轻量语义行人框 ∩ 框内光度残差”作为本文最终动态方案；需按 2026-11-22 重构后的创新主线更新为“中期基线 → 模块 D 类无关自运动补偿光流 $\chi^2$ + 稀疏 LiDAR 时空可信度”，并严格区分 Category A（中期 15 帧行人 / `CRED-D1` CPU 实测）与 Category B/C（未知类别 GPU 在线待验）。
