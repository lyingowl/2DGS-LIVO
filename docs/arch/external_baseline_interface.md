# 外部基线：最小数据与评测接口

建议先设计官方 3DGS 的离线适配器，以 OFF-Q1 既有数据和固定身份建立可比的质量参照；GS-LIVM 另作为在线系统候选，需先明确其位姿、输入和输出接入能力。EXT-G1 已获批准，具体执行遵循批准合同；本蓝图不增加其前置条件。后续方向为外部基线或跨序列，不安排 OFF-Q3。

## 输入与最小适配

输入根为 `output/stage_sota/off_q1/inputs/`：`train_manifest.json` 的 2429 个合法训练帧、`fixed40_manifest.json` 的 40 个评测帧、`excluded_identities.json`、`lidar_union.npz` 的 `xyz_seed`、`colors_seed`、`normals_seed`。训练 manifest 带 `image_path`、`image_md5`、`source_time`、`w2c`、尺寸及 K；fixed40 同样带身份、位姿及 K。7 个训练位姿沿用已记录的 nearest ATS odom 回退，不重建或重选。排除全部 test 身份而不只是 fixed40，评测图像不得参与训练或初始化。

只需一个功能域为 `external_baselines/` 的小型 adapter，建议提供 `export_3dgs.py`（manifest/初值导出及显式 split）、`render_3dgs.py`（按 fixed40 指定位姿导出 RGB 和身份索引）和 `score_renders.py`（共用指标），由一个 Coder 负责这三个接口及测试。路径是建议的新落点，当前尚不存在。可先以仅含 2429 训练帧的 COLMAP 格式数据集和单独的 fixed40 评测相机清单避免泄漏；或经核实版本使用明确 test 名单。官方当前 reader 在 eval 下可按 `llffhold` 周期抽取，也能在相应分支读取 `sparse/0/test.txt`，因此不能默认 every-8 或仅加 `--eval` 就得到本项目 split；须检查所选版本和实参，核验实际训练相机清单。[官方 reader](https://raw.githubusercontent.com/graphdeco-inria/gaussian-splatting/main/scene/dataset_readers.py)

`lidar_union.npz` 200k 世界坐标与颜色应转换为官方输入所需的点云表示，并核验加载后坐标、颜色、数量及顺序；不可用 Gaussian checkpoint PLY 冒充原始点云。3DGS 的尺度、旋转、opacity 等按其自己的初始化实现，不将 N1 四元数硬塞进去。相同初始点集不意味着模型参数或优化过程相同。根项目 `scene/dataset_readers.py` 能读取 COLMAP，`scene/offline_scene.py` 提供根离线 Scene；检查范围内没有发现可直接导出本合同 COLMAP 数据的现成入口，`scripts/tm_pair_live_reference_export.py` 是既有 40 相机参考导出，不能直接当作 2429 训练集导出器。

## 相机与渲染是关键兼容门

保留 OFF-Q1 的世界坐标和 `w2c`，不重新跑 COLMAP 位姿估计或做未经记录的归一化；采用 COLMAP 世界到相机旋转和平移，针对实际读取约定验证转置、四元数顺序、相机中心及正深度。源相机 320×240，fx=303.89886474609、fy=303.917633066405、cx=164.39886474609、cy=122.76660919189；不得悄悄居中、缩放或裁剪。根 `utils/graphics_utils.py` 的投影明确使用非中心主点及像素中心约定，OFF-Q1 的 train/eval 相机均传入完整 K。

官方当前 3DGS COLMAP reader 仅取焦距构造 FoV，`Camera` 通过 FoV 构造投影，没有传入 cx/cy；直接导出 PINHOLE 文件不能保证相同主点。[reader](https://raw.githubusercontent.com/graphdeco-inria/gaussian-splatting/main/scene/dataset_readers.py)、[Camera](https://raw.githubusercontent.com/graphdeco-inria/gaussian-splatting/main/scene/cameras.py)。先在 Python 相机投影矩阵注入完整 K，再按批准合同运行合成 GPU 探针，测中心与边缘点、不同深度的投影残差；ndc2Pix 的实际影响由探针决定，不预判偏差。若残差大于 0.5 px，不以此卡死实验：可在独立实验副本最小修改 CUDA 传递 cx/cy，或保留官方 CUDA、完整记录实测偏差并继续 30k；后者只能称相机协议受限，不能称严格同相机。

若采用 CUDA 适配，由相机设置将 cx/cy 连同尺寸、焦距及完整投影约定传入 rasterization settings，Python wrapper、C++ binding 和 CUDA forward/backward 的参数顺序、类型和含义一致，所有训练与评测调用共用；确保 backward 使用与 forward 相同的几何参数，检查梯度及数值稳定。对 FOV/frustum 剔除、tile 边界与像素中心/ndc2Pix 映射统一约定，避免中心投影修正后边缘点被错误裁剪；以已知点的投影和边界可见性及梯度探针验证，不改优化算法。

fixed40 输出使用相同相机身份、尺寸和黑色 RGB 背景，生成一图一记录，键为 `image_md5 + source_time`，并留存原始输出和模型/版本/配置来源。OFF-Q1 `scripts/off_q1_eval.py` 内的相机构造、Person16 分组、mask、SSIM 及汇总逻辑可作为口径参考，但 `score_image` 直接调用 2DGS renderer 且 `main` 依赖本项目快照及运行摘要，不能直接把 3DGS 模型交给它；应把现有图像级评分逻辑抽成对外部 RGB 可用的薄接口，或经等价验证后复用 `utils/rgb_metrics.py`。RGB clamp 到 [0,1]，每图全 RGB 元素 MSE→PSNR 后集合均值；同时报告全图、人物框外、Person16/其他24、legacy 与整窗 strict SSIM，逐图记录和配对汇总。拟采用的预算、迭代数和训练掩码差异须另列，不能宣称仅模型不同。

## CPU 验证、资源与交接

单一 adapter Coder 先用确定性小夹具验证：导出再由目标版本 reader 读取，训练/评测身份、路径及 2429/40 数量保持，全部 test 与训练不相交；位姿矩阵和相机中心往返、可见点正深度及中心/边缘重投影与原 K 一致；200k 初值坐标/颜色数量和顺序保持；固定假 RGB 在新评分入口与 OFF-Q1 原评分函数的逐图及分组输出一致。测试须明确浮点与像素容差、缺失或重复身份报错，检查实际训练列表并验证固定 40 未进优化。在 EXT-G1 已批准范围内继续合成 GPU 探针和对应科学运行；其 CPU 检查和记录沿批准合同执行。

官方 [3DGS README](https://github.com/graphdeco-inria/gaussian-splatting) 将论文质量训练列为 24 GB，提供降显存选项但提示可能改变质量；本场景 6 GB 是否可行未知。资源门应核对选定官方版本与 CUDA 扩展、可用显存、200k 初值与 densification 峰值、训练/评测预算及失败处理；可用 `venv --system-site-packages` 复用 gs_env 的 torch/CUDA 并隔离官方扩展，实际 ABI 和加载仍须核验。原无 cap 运行发生真实 CUDA OOM 后，明确授权例外：保留失败证据，最多启动一次 cap=400000 的新科学运行，不覆盖原失败；总净训练预算 2 小时、评测 30 分钟，不改变分辨率或初值。其他缩减策略与比较影响先提交 Planner 决策，不能预设可运行。官方 [GS-LIVM README](https://github.com/xieyuser/GS-LIVM) 描述其 ROS/LiDAR/IMU/相机在线管线及 C++/TorchLib 环境；是否能注入固定 ATS 位姿、排除测试帧并按 fixed40 渲染尚待接口核验，不能假设与离线 3DGS 有同一输入合同。外部方法的运行、许可证和环境由下一阶段另行审定。

用户已指出本机 `/home/zcyf/Gaussian-LIC` 存在，后续可另行盘点其接口与适用性；本次未开展全面探索。
