# EXT-G1 之后：独立头脑风暴（Sonnet）

2026-11-09。建议非授权。只读 plan、G1 报告/独审、接口盘点；未读另一猜想，未跑脚本/GPU/hash，未改其他文件。G1 已接受为外部参照（20.2259 / 21.0411 dB，Δ +0.7844/+0.6555；29,999 步与内存 hash 偏离保留），不重审不追参；OFF-Q2 封板不变。

## 1. 取舍：先 Occlusion01 TB-1 单配置

二者择一取跨序列，Gaussian-LIC 本轮只做 CPU 接口调研。TB-1 栈已冻结经审，派生/身份/评分桥有先例，失败多在 CPU 门暴露，GPU 仅一训一评。Gaussian-LIC 位姿注入、32FC1 深度语义、640×480 与 320×240 的 K/像素约定、6 GB 可行性均未定，直上 GPU 会把实现差异与桥接错误混在一起。跨序列只买可移植性，不买泛化。

## 2. 可检验问题（运行前冻结）

冻结 TB-1 Q_clean，除登记/标定/holdout 外不改参数：Occlusion01 能否 ①过 CPU 门、以一次 GPU 运行完成固定终点建图且无 OOM；②有效更新 >0，事件率落在 Dynamic01 TB-1 预声明的 0.5–2× 工程带；③末 20% 时间窗按固定步长抽 40 帧 holdout，全图中位 PSNR 高于"最近训练帧复制"平凡基线且 ≥2/3 帧逐帧高于。全过=管线可移植且非退化；任一失败=负结果，同序列不调参重跑。

## 3. CPU 前端派生与 holdout

- 只读 `rosbag info`/消息头盘点话题、时长、图像尺寸、LiDAR 字段、IMU 频率、source/receive 时钟；Occlusion01 的话题名、rig、标定、分辨率均标"需要 CPU 门调研"。
- FAST-LIVO2 同版副本回放一次，派生 `/rgb_img`、`/aft_mapped_to_init`、`/cloud_registered`，记三时钟；回放属条件 GPU 预算。
- 标定以本序列实测复核 `config/pinhole_m3dgr.yaml`；分辨率、K、畸变、LiDAR-IMU-相机外参任一不符即停，不以文件名相似代等价。
- 身份=（topic, source_time_ns, frame_index），不新算内容 hash。建图 **源时间前 80% 截断**，末 20% 不进训练、观测缓存、地图更新；holdout 在该窗固定步长抽 40 帧，规则 CPU 门写死。不复用 Dynamic01 mask/fixed40/Person16/24 或 200k 初值；无标注只报全图。

## 4. 传感器消费与泄漏（须声明）

| 消费方 | 允许 | 禁止 |
|---|---|---|
| 前端位姿 | IMU/LiDAR/RGB，含 test 时刻，因果在线 | 未来帧、非因果回填 |
| 建图观测 | 前 80% RGB、配准云、深度；首帧 bootstrap | test RGB/深度、test 时刻 LiDAR 点入图 |
| 评测 | 冻结 holdout 相机与 RGB，仅渲染打分 | 用 holdout 选参/节点/初值 |

test 时刻 LiDAR 只喂前端位姿不算泄漏，并入地图才算；须明写位姿链可消费哪些原始传感器。holdout 位姿可来自独立全序列回放（只作评测外参）或保守分支（test 时刻消息完全不进回放），择一写死。

## 5. 最小接口 / 初值 / 预算 / 失败

- 接口：新增 `cross_sequence/`，仅 `registry.json`(bag/话题/标定/时钟)、`manifest.json`(派生流与准入)、`split.json`(冻结 train/holdout)、`tb1_config.json`(只改路径/标定/holdout 的 TB-1 命令)、`score.py`(薄封装 `score_image_arrays`/`summarize`，无 mask)。不改 `ros_bridge.py`、`train_slam.py`、provider、rasterizer；对 `gs_a6/source/repo` 冻结副本运行。CPU 夹具：身份交集空、holdout 不在训练/manifest、位姿与 K roundtrip、消息序、Latest-K4 账本、评分桥等价。
- 初值：TB-1 原始 bootstrap，首个非空 `/cloud_registered` 按 TB-1 采样/上限；不手工定点、不用后续帧或 test 点云凑启动；首云空/位姿无效=启动失败。
- 一次审批覆盖 CPU 准备 + 一次回放 + 一次训练 + 一次固定评测；不含 Varying-illu01/第二配置/调参/Gaussian-LIC。预算：回放 ≤20 min（超时即杀；吞吐标"需实测"）、训练 ≤2 h、评测 ≤30 min、总 GPU ≤2.5 h、6 GB，OOM 即停无 cap fallback、固定终点不选节点。
- 失败：CPU 门不合格不启 GPU；回放超时或无配准云即停；零优化启动失败计 launch_failure（≤3 次不占 attempt），其余失败占 attempt 不重跑；OOM/指标非有限/test 污染 → 本轮作废，不换语义重跑。

## 6. Gaussian-LIC 为何不是本轮

其 mapping 固定订阅 `/pose_for_gs`(PoseStamped，相机到世界)、`/points_for_gs`、图像、32FC1 米深，四路 ±10 ms，缺一不进。这恰是**位姿注入的建图后端**，不能包装成"无位姿输入"对比，也不宜断言位姿注入完全不可能。渲染器 FOV、像素约定、VRAM/耗时、LiDAR 投影深度、按 k 帧而非身份的切分及点云准入均标"需要调研"；未定前 GPU 读数不可归因，先交 CPU-only 盘点再立合同。

可写：第二序列、冻结配置、预声明准入下可运行且优于平凡基线；不可写泛化证明、跨序列 SOTA、与 Gaussian-LIC 胜负、绝对 PSNR 跨序列对比、统计显著；单序列/单配置/单 seed 须明示。

附：plan §25 记 30k 点数 616,846，与报告/独审 1,070,521 不一致；容量混杂应引 1.07M，建议另行核对。
