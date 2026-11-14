# CROSS-D1：Oxford Spires 数据与评测接口

## 选择与当前门

选择 **Keble College 04**：官方 NVS README 将该采集前段 quad 用于训练与序列内评估，后段 lawn 用于 out-of-sequence；这里的序列外指同次采集的空间轨迹外测试，并非新采集。数据与预算细节见 `docs/arch/oxford_benchmark_assets.md`。先由 Coder 使用公开 HF API/HEAD 查询 ZIP 真实文件和字节，再按小元数据/ZIP 中央目录及 range 能力确定实际下载峰值，不能因为本次查询受限便判资产不存在。项目及 /tmp 共用分区，新增数据、缓存、解压、派生和输出总计 ≤14 GiB，保留 ≥4 GiB 空闲。首 bag 官方 9.47 GB（约 8.82 GiB），站点 TLS 1.55 GB（约 1.44 GiB）；二者合约 10.26 GiB，其余约 3.74 GiB 覆盖 NVS、派生和 checkpoint，实际先核精确字节及峰值。

## 官方 NVS 的含义与身份冻结

[官方 nvs_benchmark.py](https://github.com/ori-drs/oxford_spires_dataset/blob/main/scripts/reconstruction_benchmark/nvs_benchmark.py) 下载 `novel_view_synthesis_benchmark/training_data/nvs*` 全部 ZIP 并解压，分别运行 Nerfacto、Nerfacto-big、Splatfacto、Splatfacto-big；对 `transforms_train.json` 用 `fraction`，对 `transforms_train_eval.json` 用 `filename`。每次调用训练再评测，不只是已有模型的评分工具；`nerf.py` 默认 5000 iterations。README 指三相机、`train`/`eval` 文件名前缀及 transforms 的 pose/K；fraction 的具体抽样规则依赖当时 Nerfstudio 版本和配置，不应臆造为固定身份。必须从官方 ZIP 的真实 transforms 与版本重建序列内和外测试集合，识别 quad/lawn、cam0、时间、文件名、pose 和 K；记录官方 split 和因 140 s 单相机训练导致的实际覆盖、未覆盖。未取得真实列表前不生成替代 fixed40 并称官方测试。

两套测试图像身份均在训练开始前冻结，所有相机同源测试身份从优化、bootstrap、回放和点颜色初始化排除；点云几何允许独立 LiDAR，而 RGB 着色只能来自允许训练身份，逐点/帧追踪来源、审计没有测图泄漏。序列内测试帧仍可供前端定位，前提是不进入地图颜色、损失或模型参数；lawn 输入仅用于终点离线评估。记录匹配身份而非仅判断文件名；对图像来源、时间和任何重采样维持单向映射。训练窗外测试视角不是自动拥有可靠地图覆盖，必须逐帧报告与源窗及有效域的关系。

## 相机、位姿和时钟

官方原图是三路 1440×1080 鱼眼，官方 NVS 包是去畸变图及其 transforms；本实验只用前相机 cam0、虚拟针孔 320×240，初值 HFOV90°、fx=fy=160、cx=159.5、cy=119.5。训练与两测试集分别从各自原图/官方去畸变相机经确定性映射到同一虚拟射线域，full K、像素中心及有效 mask 显式保存；对官方已去畸变图按其实际 K 投影至虚拟相机，不能再次按鱼眼模型去畸变。冻结采样/颜色/有效域，逐图检查相机身份及有效像素，中心、边缘和遮挡处验证 ≤0.5 px。测试渲染与 GT 使用同一 mask；官方多相机、完整训练覆盖、原尺寸发表值仅背景参照，单相机/320×240、因果 140 s 不属同协议，不能直接比较跌幅得领先。现有官方 README 描述输入/稀疏 COLMAP，并未证实提供可复用的训练模型或渲染；Coder 核公开目录，若缺少则记未提供/未核实，不启动额外 Splatfacto 训练。

`T_ab` 表示 b 到 a。官方轨迹为 TLS 世界中的 base 位姿，按 `T_wi=T_wb T_bi` 和真实前端状态原点连接，独立标定由 [sensor.yaml](https://github.com/ori-drs/oxford_spires_dataset/blob/main/configs/sensor.yaml) 核对方向。训练地图的局部世界到 TLS 世界变换只能由训练段独立 GT/标定按预先冻结规则求得，不以测试视角或测试图片拟合；明确尺度为 1、对应时间、匹配率及残差。NVS 官方相机 pose 来自何种 COLMAP 联合 BA、是否使用整个序列（包括 lawn）、是否存在未来信息尚待查明；这会影响在线因果解释，预先列为离线评测参考，不将它当在线可用 pose。NVS transforms 的坐标约定、归一化/尺度、是否 quad 和 lawn 是否共用 COLMAP 坐标、它们与 TLS/base 轨迹的独立关系目前未证；读取官方 transforms/生成脚本、以训练段独立同名帧与 TLS GT 比较坐标与重投影，冻结单一转换再变换测试姿态。若没有独立关系，则序列外评分阻断，不从 lawn 测试拟合对齐后称独立真值。记录每路 sensor header、bag 时间、逐点时间单位、曝光/offset 与前端 source-state ID；检查图像话题 debayered/color 实际类型，不把 ROS 发布时刻当源时间。测试 GT pose 是否独立于训练估计也须实证：官方元数据含 pose 不等于已证其独立性。

## 执行前冻结：Oxford TB1-static

本轮显式关闭 `gs_a3` 动态语义 ROI loss mask，不加载或套用 D01 YOLO 检测及缓存；保留 `gs_a3_scale_clamp`/S1、sourcefilter OFF 和其余 TB1 训练、准入、SH、回放设置。将这一差异写入本次实际命令和配置，历史 TB1 不变；本臂称 Oxford TB1-static，不作动态语义方法消融。

几何重采样 validity mask 与动态 ROI mask 是独立概念。CPU 先检查固定 90° 虚拟视域在训练和两测试图的对应源图有效域是否全部有效；若全有效，沿用原有 loss 与评分调用，无需增加 mask 层。若存在无效像素，在 `cross_dataset/oxford_spires/projection` 输出每帧几何 mask，训练侧复用现有像素 loss mask 接口、评测侧复用图像级 mask 评分接口，并保持与动态 ROI 分别标识；验证无效像素对 loss/指标无贡献、有效像素分母正确，记录覆盖率与 test 分母。若现有调用无法表达该几何域，则在适配功能域增加最小明确接口，不修改冻结源码或把动态语义缓存当几何 mask。

## 代码接口和执行

建议功能域 `cross_dataset/oxford_spires/`：`assets` 负责清单和预算，`projection` 负责鱼眼/虚拟 K 和 mask，`identity` 负责官方 split/源身份及 heldout 过滤，`frames` 负责时间/外参与坐标，`adapter` 产生 CROSS-C1 接受的因果 RGB/odom/cloud 派生流，`evaluation` 接终点和冻结 manifests，`geometry` 负责导出与 TLS；脚本入口薄封装，不建按轮次命名补丁。沿用 `output/stage_sota/cross_c1/source/repo` 既有派生/训练接口和 `docs/arch/dynamic_inputs_interface.md` 的 `imu_fastlivo` 位姿链；用官方 FAST-LIVO2 `config-used-OSD` 的实际 Hesai 字段与标定作参考，独立副本适配，禁止修改生产/冻结源。复用 TB1 `gs_a6_eval.py` 的 terminal checkpoint 恢复和 `terminal_eval` full-K 相机机制（`docs/arch/render_benchmark_interface.md`），不将旧 D01 K、旧 checkpoint 或 40 身份复用为本数据。

CPU 夹具至少覆盖：虚拟相机射线/反投影往返及 mask；T_wb→T_wi→T_wc 方向、正深度与旋转杠杆臂；时钟与 point-time 单位及异常；官方 split/身份全链无泄漏、四种颜色/初始化入口；train/test 坐标变换不使用测试拟合；几何距离及采样小例。实测 bag 接口和照片后出 calibration、identity、输入 provenance 与测试覆盖账；冲突直接阻断相应结果。

CPU 门通过后单臂 seed1，source 140 s、ready 160 s、hard 170 s，保留 TB1 优化设置，仅 1 次训练 attempt。仅 1 个独立评测 CUDA 进程，遍历完整可证明的官方 cam0 两组 test，在同进程同时做逐帧 PSNR/SSIM/LPIPS 和 render 计时；先预热，CUDA events render-only 与同步 host wall 分列，分母/成功失败/逐帧 p50/p95 完整记账，D2H、指标、写图、深度导出另计。完整测试数量及深度导出成本未知，原 60 s 无证据保证可完成；建议 Planner 在核实数量后一次性选 ≤180 s，不以扩预算许可自动重试或增加 CUDA 进程。OOM/超时保留部分及分母，不报告完整结果。单 seed 只检验接入和方向；“序列外相对序列内跌幅小于 Splatfacto”须同协议独立基线与至少 3 seed 支持。

## TLS 几何

[官方定义](https://github.com/ori-drs/oxford_spires_dataset/wiki/Ground-Truth) accuracy 是重建点到 TLS 最近邻均值，completeness 反向；precision/recall/F1 的阈值为 0.05 m、0.10 m。分别报告有向距离及单位；如另报 Chamfer，明确是两者均值还是和及距离是否平方，不冒充官方定义。读取官方 reconstruction 配置与代码核对裁区、配准、采样和密度，未找到可证明的官方裁区前不要猜阈值、box 或称与表同协议；同一固定公共 ROI 在两点云应用，记录覆盖与裁外点数，已知重建视野不把整个站点 TLS 计入 completeness。按官方方式或预冻结同一物理尺度下采样两个点集，报告前后数目、密度、距离分布与尺度敏感性，防止通过稀疏化制造优势。

终点 Gaussian PLY 中心不是表面评测的等价替代；需要在上述唯一 CUDA 评测进程用冻结训练/测试相机渲染深度并导出，标明 expected/median depth、alpha 有效门、遮挡及 T_wc，再在 CPU 反投影/融合或 TSDF 得到表面，记录分辨率/视角集/截断和采样。若直接面元采样，需证明其中心、旋转和尺度到世界系表面的公式及密度；两方案不可混报。地图到 TLS 的尺度一变换须有训练侧独立证据，不能在 TLS 上拟合后声称独立精度。实际深度渲染占 GPU 时间，且完整图集和表面落盘耗时/空间未知；TLS 读取与最近邻 CPU 部分不能替代导出。未完成任一环节时几何报告未测，不关闭 A4。
