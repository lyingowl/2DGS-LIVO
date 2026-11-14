# 下一阶段证据：现有接口与最短路径

建议下一轮优先 **Occlusion01 跨序列的 TB-1 单配置验证**：本地 bag 已存在，能复用已审在线入口、协议和事件记录；先完成序列登记、合法身份与固定评测集，再以条件门控 GPU 运行。此路线补充场景覆盖，不能单凭一序列证明泛化。Gaussian-LIC 同协议需要额外接入与隔离，作为后续外部基线准备，不把整平台重构设为前置。这里是方案，不是执行授权；EXT-G1 独审与此无依赖。

## Gaussian-LIC 实际接入点

`/home/zcyf/Gaussian-LIC/src/mapping.cpp:240–243` 固定订阅 `/points_for_gs`（PointCloud2）、`/pose_for_gs`（PoseStamped）、`/image_for_gs` 与 `/depth_for_gs`（Image），以点云时间为基准将其余三路约束在 ±0.01 s；四路缺一不前进。`src/gaussian.cpp:110–140` 将图像转 RGB、深度读为 32FC1 米值，点解析为世界系 PointXYZRGB，并以 `R_wc,t_wc` 转相机系检查正深度；pose 是输入的相机到世界位姿，并非此 mapping 节点内估计。接当前 FAST-LIVO2 的 `/cloud_registered`、`/aft_mapped_to_init`、`/rgb_img` 需要有明确坐标、颜色、相机外参、深度生成及同步约定的桥，不能直接改名即认为兼容。

`config/m2dgr.yaml` 为 640×480、fx=617.971050917033、fy=616.445131524790、cx=327.710279392468、cy=253.976983707814，与本项目 `config/pinhole_m3dgr.yaml` 的 320×240 K 不同；须以本项目权威标定及实际图像尺寸和外参复核，不把文件名相似当作等价。`src/camera.h` 有完整 K、`setPose(R_wc,t_wc)` 和偏主点投影，但其 GPU rasterizer、FOV 和像素约定仍须探针核验。

固定 ATS 位姿可从输入 `PoseStamped` 提供，需桥接 frozen `w2c` 的逆变换、时间戳和身份；未发现现成 manifest 驱动的固定 ATS 注入入口。`src/gaussian.cpp:143–233` 按 `select_every_k_frame` 分 train/test，而不是按现有身份；更关键的是点云在分支之前已追加至地图候选，test 帧点云可能随下一个训练关键帧进入地图，不能仅依赖其 test 分支保证 holdout。需在独立实验副本建立按身份的准入边界，并分别核验训练图、缓存、点云/深度及地图更新的排除；固定40另用于只读评测。该修改需另行授权和条件验证。

现有 `evaluateVisualQuality` 在结束时渲染内部 train/test cameras、输出 `result/render` 和 GT/depth，`saveMap` 保存地图；生成的 `train_NNNN.jpg`/`test_NNNN.jpg` 由内部帧序编号，未发现任意 manifest 相机、原始身份映射或无损 fixed40 导出入口（`gaussian.cpp:877–1002`）。需独立渲染适配：从 frozen 相机及 final map 输出无损 RGB 和 `image_md5 + source_time` 索引、黑背景；不能用 JPEG 或内部帧号假定同协议。现有 `external_baselines/score_renders.py:165` 的 `score_image_arrays` 可复用图像级口径，`summarize` 可复用汇总；其 CLI 硬绑定 OFF-Q1 fixed40/fit40、A2 masks 和 Q1 输出，需薄参数化适配，不能直接代表新序列评分。

## 跨序列可用输入与缺口

元数据确认 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Occlusion01.bag` 为 1,565,727,389 字节，`Varying-illu01.bag` 为 1,975,030,962 字节；历史记录称分别约 142 s、154 s，当前未读取 bag 内容验证。当前仓库 `output/` 按文件名检索未找到两序列的 manifest；未确认对应 RGB/odometry/registered cloud 派生输入、有效配准、身份划分、fixed40 相机、Person mask 或质量基准。原始 bag 存在不代表 FAST-LIVO2 输出和时间对齐可直接使用。历史同 rig 信息也不能代替本序列图像尺寸、标定与时间链检查。

以 `output/stage_sota/gs_a6/source/repo` 的 TB-1 Q_clean 实际命令及配置为合同，优先用同版实验副本执行，保留 0.7 Hz、窗口/回放、Latest-K4、尺度和其他默认；TB-N2 新 provider 包含 A8/N1 等差异，不应未经单独决策将其当作 TB-1 替换。根 `ros_bridge.py` 默认接 `/rgb_img`、`/aft_mapped_to_init`、`/cloud_registered`，图像/里程计同步且云异步；TB-N2 `train_slam.py` 的 `--tmr_identity_split`、pair-live 记录和 `utils/terminal_eval.py` 是可参考的身份与固定评测接线，实际 TB-1 副本的参数及可用性需先对照其命令和源码，不能假定全部新 provider 修复已回移。

最小新增功能域建议 `cross_sequence/`：序列登记和派生输入清单、身份/split 与评测清单生成、TB-1 命令配置和既有 RGB 评分桥。它消费真实 topic、标定、source/receive/decision 时钟及位姿，不重写 provider 或模型。固定评测帧按预先声明的时间/身份规则选取；所有 test 身份不得进入训练与观测缓存；框外指标仅在该序列具备有效检测/标注 masks 时报告，否则先报告全图并明确缺口。沿已有每图 RGB MSE→PSNR 均值与 SSIM 定义，训练率与渲染 FPS 分列。

## 条件门与责任

单一 Coder 在获得方案授权后，先做 CPU 准备：登记 bag 元数据/话题与实际派生流，确认标定、坐标和匹配时间；生成并冻结互斥身份、相机及评测清单，记录来源和时钟，不复用 Dynamic01 的身份或 mask。用确定性夹具验证身份交集为空、训练/观测排除、位姿与 K 投影、消息顺序和 Latest-K4 superseded 账本，以及新评分桥与现有 `score_image_arrays` 的逐图/汇总等价；再对照 TB-1 实际入口核验参数与默认并保留失败信息。必要的对应 bag/输入缺失、话题或标定不匹配、无有效 pose/split 时停在 CPU 门并交 Planner 处理，不通过替换语义或跳过 holdout 凑运行。门通过后才按另行批准的资源与停止合同执行一次条件 GPU 验证及固定评测；输出有效更新、点数、资源、逐图指标和不足。Varying-illu01 不自动串跑。
