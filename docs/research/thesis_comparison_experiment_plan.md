# 毕业设计对比实验计划（外部 SOTA 对照 + 公开数据集 + 指标口径）

检索日期：2026-10-16。本文档只新增"对外比较"维度，不修改 `plan.md` 的阶段账本、状态与验收判定；阶段 6/7 的既有裁定（H6 未通过、阶段 7 不解锁）在本文档中继续生效。凡引用外部论文数字，均标注来源与"转引/需复核"状态；凡本文档新设的判据门槛，均按 `plan.md` §0 第 15 条要求写明制定依据。

## 1. 硬约束（已在本机核实，不是假设）

| 约束 | 实测值 | 对实验设计的影响 |
|---|---|---|
| GPU | RTX 3060 Laptop **6144 MiB**（`nvidia-smi`） | 外部 GS 方法必须能在 6 GB + 320×240 下跑；跑不通即降级为"仅引用" |
| 磁盘 | `/` 分区剩 **15 GB**，`output/` 已占 **16 GB** | 任何新数据下载前必须先归档/压缩历史 run；单次最多引入 2 个新序列 |
| 时间 | 用户确认 **不足 1 个月** | 外部 baseline 数量上限：轴 1 取 4–5 个（配置现成、CPU 可跑），轴 2 只取 **1 个**（装环境是最大的不确定性） |
| ROS | `/opt/ros/noetic` 存在；`gs_env` 内无 rospy；`rosbag` Python 绑定缺 `Cryptodome` | bag 解析需 `pip install pycryptodome`；`train_slam.py:72` 顶层 `import rospy` 的顺序缺陷（见 `docs/train_slam_quality_issues_20261015.md` P2-6）会阻塞无 ROS 复现 |
| 评测工具 | `gs_env` 有 open3d 0.19 / torch 2.7.1+cu118 / cv2 / lpips；**缺 evo** | 位姿表必须先装 evo，否则无法与 M3DGR 官方数字同口径 |
| 在线迭代预算 | 1k–5k（用户 2026-10-15 确认不会到 30k） | 与外部方法的"每场景 7k–30k 迭代"不可直接比 PSNR，必须显式标注迭代预算列 |

## 2. 三条对外对比轴（与论文主张一一对应）

设计原则：每条轴只有一个自变量，且每条轴都至少有一个"外部同数据方法"和一个"内部消融"，避免论文里只出现自我比较。

| 轴 | 论文要回答的问题 | 外部对照 | 内部对照 | 主指标 | 风险 |
|---|---|---|---|---|---|
| **A 前端位姿与地图可用性** | FAST-LIVO2 作为在线 GS 初始化源，位姿精度在同 rig 公开系统里处于什么水平？ | M3DGR 官方已适配的 40 个系统子集（仓库已在 `/home/zcyf/M3DGR`，sparse-checkout 打开即可用） | 无 | ATE RMSE / RPE / 跟踪率 | **低**：CPU 可跑、配置现成、GT 官方 |
| **B 静态高斯地图的抗动态污染** | 有动态物体的场景下，本系统的静态地图质量与 ghost 水平能否优于"不抗动态"的同类 GS 系统，并接近"抗动态"的公开方法？ | ①同 bag 无动态处理的 LiDAR-视觉 GS 建图（GS-LIVM / GS-LIVO）；②公开动态 GS-SLAM（WildGS-SLAM 或 RGD-SLAM） | Arm-0/1/2/3（阶段 5 已有） | PSNR/SSIM/LPIPS（固定留出集 + 静/动分层）、ghost 人工比对、地图点数、显存、迭代率 | **高**：环境安装与 6 GB 显存是主要不确定性 |
| **C 动态候选检测的有效性** | 低算力漏斗（宽召回 + 深度门控）相对语义/光流/零样本分割方案，检测质量与代价如何？ | 公开带逐像素动态/语义标签的 RGB-D 基准上的标准做法 | 关闭 / 2D residual / 语义 AND（E-A1） | 2D P/R/F1/mIoU、3D 体素 precision、静态误伤率 | **中**：需要一份公开真值，见 §4 |

**不做的事**（时间与硬件决定了砍掉）：不复现 4D 重建类方法（4DGaussians / Gaussian-Flow / Deformable-3DGS / Flow4DGS-SLAM），因为它们的"重建动态物体"与本系统"输出干净静态地图"目标不同，同表比较属类别错误；不复现依赖大显存或多相机 rig 的方法；不做 driving 场景（Waymo/nuScenes）迁移实验，仅写进局限性。

## 3. 前置修复清单（不完成则对比结论无效，按优先级）

| # | 项目 | 为什么阻塞对比实验 | 验收 |
|---|---|---|---|
| F-1 | **P0-1：`reset_opacity()` 压到 0.01 低于 `opacity_cull=0.05`，iter 3100 必然删除 94–96% 地图**（`docs/train_slam_quality_issues_20261015.md`） | 当前留出集 16–17 dB 是该缺陷的产物，不是方法上限；带它去和外部方法比 PSNR 等于自证失败 | 修法取该文档 D1 建议的 (a)：`opacity_cull` 降至重置目标以下（如 0.005），保留重置语义；同 seed 三臂对照下 iter 3100 无 >50% 点数跌落 |
| F-2 | **留出协议重做**：现有 prequential 口径对 3000 之后的状态不敏感（同上 P1-3） | 全部 PSNR 对比表都依赖留出集定义；不改则表内数字不可比 | 固定留出帧集合 + 多检查点（1000/2000/3000/5000）重复评测，写入 `--eval_wall_sec`/`training_report` 产物 |
| F-3 | **掩膜标签约定统一**（dense mask pack 用 2=动态，`utils/prequential_eval.py:35-37` 约定 2=unknown，导致 98% 像素被读成 unknown） | 轴 C 的 static/dynamic 分层指标会静默失真 | 转换脚本 + 断言：单帧像素标签只允许 {0,1}，unknown 必须显式记录并计入分母外 |
| F-4 | **`--exclude_dynamic_from_rgb_loss` 的隐藏副作用**（同时把 `lambda_dssim` 置 0、法线/畸变项置 0，见 P2-8） | 掩膜臂与对照臂优化的不是同一个目标函数，阶段 5 的 ±dB 结论无法归因 | 拆成独立开关（`--mask_rgb_only`），或在两臂同关 SSIM 的条件下重测 |
| F-5 | 环境补齐：`evo`、`pycryptodome`；`train_slam.py` 顶层 import 顺序（P2-6，D4） | 无这些无法出位姿表、无法在干净解释器复现 | 一条命令能跑通 `evo_ape tum` 与 `rosbag` 读取 |
| F-6 | **统一 LPIPS 输入值域**：本仓库现存两种约定——`metrics.py:73` 喂 `[0,1]`（3DGS 官方风格），`scripts/s1_1_eval_ssim_lpips.py:99` 喂 `[-1,1]`（lpips 包官方要求）。两者数值系统性不同 | 同一篇论文里出现两种 LPIPS 会被直接质疑；外部方法多用 3DGS 风格 | 选定一种（建议与目标外部方法一致），在脚本内加断言与表头声明字段，旧记录标注口径 |
| F-7 | bag 内 aligned depth 的分辨率/编码/尺度单位确认（5 分钟脚本） | 决定 RGB-D 外部 baseline 能否直接吃本 bag 的深度（深度单位错 1000 倍会让整轴报废） | 输出 `depth: %dx%d enc=%s max_m=… scale=…` 并写入 `docs/dataset_registry.md` |

F-1/F-2 属于 `plan.md` 之外的新工作，需由 Planner 登记为计划变更后才能进入执行；本文档只做实验设计，不代替裁定。

## 4. 数据集矩阵

### 4.1 选用与角色

| 数据集 / 序列 | 传感器与频率 | 真值 | 动态标签 | 角色 | 获取与体积 |
|---|---|---|---|---|---|
| **M3DGR Dynamic01**（已在库，2.14 GB/175 s） | Mid-360 10 Hz + **Avia** + 双 IMU + RGB 30 Hz + **aligned depth**（5251 条 ≈30 Hz）+ VRPN | **Mocap GT 轨迹 txt（官方）** | 无（需自标） | 主数据集：轴 A/B/C | 已有；`rosbag info` 实测话题见附录 A |
| M3DGR **Dynamic02**（1.85 GB/150 s）、**Dynamic03**（3.20 GB/284 s） | 同 rig | Mocap GT | 无 | 多样本，消除单 bag 外部效度问题 | [官方表](https://github.com/sjtuyinjie/M3DGR) OneDrive/阿里云盘，含 [checksums.txt](https://github.com/sjtuyinjie/M3DGR/blob/main/checksums.txt) |
| M3DGR **Occlusion01**（已录 1.46 GB）、**Varying-illu01**（已录 1.84 GB） | 同 rig | Mocap GT | 无 | 干扰维度扩展（遮挡、光照变化 → 直接压本系统的"误检为动态"分支） | 已在本地 FAST-LIVO2 `datasets/`，**但尚未在 `plan.md` 登记**（§4 已知事实第 20 条），启用前需 Planner 登记 |
| **Wild-SLAM Mocap 基准**（10 段 RGB-D 动态序列） | RGB-D + 姿态 | **GT 位姿** | 有动态物体（人体/家具移动） | 轴 B/C 的**公开可比**基准，配官方 `summarize_pose_eval.py`、`nvs_wild_slam.py` | [HF dataset](https://huggingface.co/datasets/gradient-spaces/Wild-SLAM) / [项目页](https://wildgs-slam.github.io/)；仓库自带 `download_wild_slam_mocap_scene1.sh` 脚本 |
| **TUM RGB-D `fr3/walking`、`freeting`、`magic`** | RGB-D 640×480 ~30 Hz | **mocap 轨迹 txt** | 有（已知动态类别，逐像素可推） | 轴 B/C 的"外部方法自带配置"最低成本通道 | 单段 <300 MB，[CVe 条目](https://cove.thecvf.com/datasets/867)；多数 GS-SLAM 仓库提供一键下载脚本 |
| **Bonn RGB-D Dynamic** | RGB-D | GT 位姿 | **逐像素语义/实例标签** → 可直接算动态类 IoU | 轴 C 的**首选公开动态真值**（解决"M3DGR 没有动态 GT"这一结构性缺口） | [仓库](https://www.ipb.uni-bonn.de/data/bonn-rgb-d-slam-dataset/index.html) 与 WildGS/RGD/4DGS-SLAM 配置内 |
| （可选）**MS-Dataset / Pandar Set** | Pandar-40P + IMU + RGB | INS 轨迹 <5 mm + **4 mm GT RGB 点云地图** | 无 | 唯一能给出**几何真值地图**的公开室内 LiDAR 数据 → 轴 B 的 Chamfer/F-score | [仓库](https://github.com/JokerJohn/MS-Dataset)；换 rig，只能作泛化补充，不作主集 |
| （不采用）DyCheck / Co-NeRF、OpenLORIS、N3DV、Technicolor/CowTFull、Waymo/nuScenes、M2DGR | — | — | — | 见 §8 局限性 | DyCheck 为 iPhone 位姿无 LiDAR，跑不了本系统全链路；Waymo/nuScenes 为室外驾驶、多 TB、需签协议；M2DGR 1 TB 级、VLP-32 + 6 鱼眼，与 Mid-360 UGV rig 不同 |

**结论**：主集仍是 M3DGR（同 rig、官方 GT、已在本地），但**几何/动态真值必须由外部公开基准补齐**，否则"地图纯度"只能靠自标注释。首选补齐：Wild-SLAM + Bonn Dynamic（体积可控、有现成评测代码、且是被引作 baseline 的方法自带的基准）。

### 4.2 磁盘预算（硬约束下的取舍）

现有 15 GB 可用。建议顺序：① 先把 `output/` 中已判定为历史/无结论的 run 压缩归档到外置盘（候选：`output/exp_*`、`output/et4_*`、`output/REV_BL01_baseline`）；② 只下载 Dynamic02（1.85 GB）+ Wild-SLAM  Mocap 2 段 + TUM fr3 两段（<1 GB）+ Bonn 1 段（约 1–2 GB）；③ 若无法腾出 ≥8 GB，则放弃 Dynamic03，只保证 **≥2 个 M3DGR 序列**，并在论文里如实写"外部效度限于两个同 rig 序列"。

## 5. 外部 baseline 矩阵

档位：**S = 必做**（本计划的核心对比表由它构成）；**R = 推荐**（时间富余则做）；**C = 仅引用**（写进相关工作表，数字转引论文，不进同表比较）。

| 档位 | 方法 | 出处 | 输入 | 是否处理动态 | 代码/许可 | 6 GB 可行性 | 在本文档中充当 | 依据与风险 |
|---|---|---|---|---|---|---|---|---|
| **S** | **FAST-LIVO2**（本前端本体） | [arXiv 2408.14035](https://arxiv.org/abs/2408.14035)，[repo](https://github.com/hku-mars/FAST-LIVO2) | LiDAR+IMU+cam | 前端动态点过滤（不删历史、不清 VIO 图） | GPLv2；本地已有 | CPU，实时 | A 轴参照点：论文里"前端不劣于官方"的底线 | 本地已能跑，成本≈0 |
| **S** | **FAST-LIO2** | [repo](https://github.com/hku-mars/fast_lio) | LiDAR+IMU | 否 | 见仓库（**许可证需自行核对**） | CPU | A 轴：去掉视觉后位姿退化多少 | M3DGR 仓库内有 `Fast_LIO2_M3DGR` 现成配置 |
| **S** | **Point-LIO** | [repo](https://github.com/hku-mars/Point-LIO) | LiDAR+IMU | 否 | 见仓库 | CPU | A 轴高频振动类对照 | `point_lio` 社区 Mid-360 配置存在 |
| **S** | **Super-LIO** | [arXiv 2509.05723](https://arxiv.org/abs/2509.05723)，[repo](https://github.com/Liansheng-Wang/Super-LIO) | LiDAR+IMU | 否 | 论文自称 fully open-source；**须核对 LICENSE** | CPU | A 轴 2025 新 LIO 对照（论文报告 M2DGR ATE 0.74 m vs FAST-LIO2 0.81 m，**转引，需复核口径**） | Mid-360 支持，接入成本低 |
| **S** | **Ground-Fusion++ / R2LIVE**（M3DGR 官方榜内高分系统） | M3DGR 基准论文 [arXiv 2507.08364](https://arxiv.org/html/2507.08364v1)，[Ground-Fusion2](https://github.com/sjtuyinjie/Ground-Fusion2) | 异构（LiDAR+cam+GNSS…） | 部分 | 见仓库 | CPU/GPU 混合 | A 轴"官方榜最强同类"锚点 | M3DGR 仓库有 `Ground_Fusion_M3DGR`、`R2LIVE_M3DGR` 目录，**配置现成是最大价值** |
| **S（B 轴唯一外部 GS）** | **GS-LIVM** | [ICCV 2025, arXiv 2410.17084](https://arxiv.org/html/2410.17084v1)，[repo](https://github.com/xieyuser/GS-LIVM) | LiDAR+cam+IMU，任意 bag；实测支持 Livox-Avia / VLP-16 | **否** | **GPL-3.0** | 高（3DGS 规模，LiDAR 初始化） | B 轴"同 bag、同传感器、不抗动态"的最直接外部对照 | 已核实 README：接受 image+LiDAR+IMU 任意 bag；本 bag **同时含 Avia**，可用现成 Avia 配置直接跑，无需适配 Mid-360；风险：README 自述安装"a little difficult"，需 1–2 天 |
| **R** | **2DGS-SLAM (PRBonn)** | [TRO 2026, arXiv 2506.00970](https://arxiv.org/pdf/2506.00970.pdf)，[repo](https://github.com/PRBonn/2DGS-SLAM) | RGB-D | 否 | **MIT** | 高（TUM 脚本现成） | 与本文表示法（2D surfel）同族的外部静态 baseline，可比性最强 | 有 `scripts/run_tum.sh`；作为 GS-LIVM 安装失败时的 B 轴替补 |
| **R** | **WildGS-SLAM** | [CVPR 2025, arXiv 2504.03886](https://arxiv.org/abs/2504.03886)，[repo](https://github.com/GradientSpaces/WildGS-SLAM) | 单目（RGB-D 对手可喂深度）；DINOv2+Metric3D-v2+YOLOv8+SAM | **是**（不确定性图清除干扰物，输出静态地图） | Apache-2.0 | **紧但可离线**：其自身 Table 9 报 full 0.46–0.49 FPS / fast 8.71 FPS，即**该方法本身也不是实时的**，逐序列离线运行在 6 GB 上是合理用法 | B/C 轴的"抗动态公开 SOTA"上界锚点；同时提供 Wild-SLAM 基准与官方评测脚本 `summarize_pose_eval.py` / `nvs_wild_slam.py` | 依赖 `mmcv-full` + torch 2.1/CUDA 11.8，是 6 GB 笔记本上最大的安装风险；**装不上就整轴降级为 C**。它**不报任何 mask 指标** → 本文 §6.3 的三列分层是净增量 |
| **R** | **RGD-SLAM** | [Pattern Recognition 2026](https://www.sciencedirect.com/science/article/abs/pii/S0031320326000348)，[repo](https://github.com/00Haocheng/RGD-SLAM) | RGB-D + OneFormer/dotmask | 是 | **无 LICENSE 文件**（研究对比可用，禁止并入交付代码） | 中（MonoGS 风格） | C/B 轴动态抑制与位姿权重对照，有 TUM `fr3 walking` 现成配置与 `--eval` | 论文数字需自行复核单位 |
| **C** | DG-SLAM（NeurIPS 2024，[repo](https://github.com/fudan-zvg/DG-SLAM)，MIT）、DGS-SLAM（[arXiv 2411.10722](https://arxiv.org/abs/2411.10722)）、RU4D-SLAM（[WACV 2026](https://arxiv.org/html/2602.20807v1)）、Dy3DGS-SLAM（[ICRA 2025](https://arxiv.org/html/2506.05965v1)）、DynaGSLAM（[WACV 2026](https://github.com/BlarkLee/DynaGSLAM_official)）、GS-LIVO（[T-RO 2025](https://github.com/HKUST-Aerial-Robotics/GS-LIVO)）、Gaussian-LIC（[repo](https://github.com/APRIL-ZJU/Gaussian-LIC)）、SplaTAM（[BSD-3](https://github.com/spla-tam/SplaTAM)）、FlexFusion（[3DV 2024, Apache-2.0](https://github.com/FlexFusion/FlexFusion)）、StreamRF/RoDyn-SLAM | — | — | 部分 | 见各自仓库 | 多为 8–24 GB 显存或重型依赖 | 相关工作表 + 论文数字转引（必须标注数据集/分辨率/迭代预算不同，不可横向排序） | 依据 `plan.md` §4 既有规则：预印本与不同传感器假设不并列 |
| **C（必须显式对比定位）** | **Dynamic-LIVO** | [arXiv 2609.19336, 2026-09](https://arxiv.org/html/2609.19336v1) | LiDAR+IMU+cam | **是**：滤 LiDAR 点 + 从 VIO 更新中排除对应视觉 patch | 代码未发布 | — | 阶段 7 最近邻并发工作；论文必须单列一段说明差异（它不改写历史地图） | M3DGR 上 ATE 0.142 vs FAST-LIVO2 0.149（**转引**），约 50 ms/帧 |
| **C（阶段 8 先例）** | FreeDOM（[RA-L 2025](https://github.com/LC-Robotics/FreeDOM)，后端持续清理全局地图）、indexed-point 延迟删除（[Sensors 2023](https://www.mdpi.com/1424-8220/23/11/5188)，只清局部 ikd-tree）、RF-LIO（[arXiv 2206.09463](https://arxiv.org/html/2206.09463v1)，仅阻断插入）、Super Odometry（[RA-L 2024](https://superodometry.com/superodom_v1)，自监督拒绝动点）、DynoSAM（[T-RO 2025](https://github.com/ACFR-RPG/DynOSAM)）、dynamic_lio/DynaPoint（[arXiv 2407.03590](https://arxiv.org/html/2407.03590v1)，[repo](https://github.com/ZikangRuan/dynamic_lio)）、TRLO（[arXiv 2410.13240](https://arxiv.org/html/2410.13240v1)） | — | — | — | — | CPU 可跑（DynaPoint 报 16–46 ms on i7） | 阶段 8"双地图同步删除 + 统计量重建"的先例族；调研复核结论：**没有已发表方法同时做 LIO 体素图与 VIO 特征图的历史动点删除** | 创新性表述建议限定为"联合双地图动点擦除与体素统计重建"，并显式对齐 Dynamic-LIVO 与 FreeDOM |

**baseline 选择的判据依据**（`plan.md` §0 第 15 条要求的"为什么是这几个"）：档位 S 全部来自 M3DGR 官方 `baseline_systems/`（作者本人发布的适配配置 → 与本文档主数据集同 GT、同评测脚本，是"可追溯同类系统性能基线"）；档位 R 是"同表示法（GS）+ 同任务（动态抑制建图）+ 已发表 + 代码可用"三者交集内、且 6 GB 可负担的最小集。

## 6. 评价指标体系

约定：所有指标必须同一数据切片、同一 seed 集、同一分辨率、同一迭代预算内比较；跨数据集数字只进"相关工作表"，不进"对比表"。

### 6.1 图像/新视角质量（轴 B）

**实现锁定（已在本仓库核对，不得混用）**

| 指标 | 本仓库实现 | 与外部方法的关系 |
|---|---|---|
| PSNR | `-10·log10(MSE)`，RGB `[0,1]`，逐图后取视图均值 | 3DGS/2DGS 官方 `metrics.py` 同式；本仓库 SLAM 路径 `scripts/s1_1_eval_ssim_lpips.py:97` 多加了 `1e-8`，16–20 dB 区间可忽略，但必须在表注里声明 |
| SSIM | 3DGS 风格高斯窗 **11×11、σ=1.5**、按通道、`size_average=True`（[utils/loss_utils.py:43](file:///home/zcyf/Project/2d-gaussian-splatting/utils/loss_utils.py#L43)） | **禁止改用 `skimage.metrics.structural_similarity`**：其默认是均匀 7×7 窗、自动 `data_range`，浮点图像下数值系统性不同（[skimage 文档](https://scikit-image.org/docs/stable/api/skimage.metrics.html)） |
| LPIPS | **本仓库有两套，互不可比**：离线 `metrics.py:73` 喂 `[0,1]`（3DGS 官方风格）；SLAM 路径 `scripts/s1_1_eval_ssim_lpips.py:99` 喂 `[-1,1]`（lpips 官方 README 要求的规范化）。骨干同为 `vgg` | 表内 LPIPS 必须标注"喂值域 [0,1]"或"[-1,1]"。与被比方法对齐：多数 GS 论文沿用 3DGS `metrics.py`（[0,1]、vgg）。这是 Reviewer 常抓的"指标实现不一致"问题 |

**协议（比文献更严，但必须双报）**

| 项 | 规定 | 依据 |
|---|---|---|
| 评测集 | 同一模型必须**同时报两种**：① **traversal-view（训练视角）** PSNR/SSIM/LPIPS；② **held-out** 固定留出视角集 | 在线 GS-SLAM 文献普遍就在训练输入视角上评渲染（SplaTAM 沿用 Point-SLAM/NICE-SLAM 惯例，[arXiv 2312.02126v2](https://arxiv.org/html/2312.02126v2)，仅在 ScanNet++ 上单列 held-out）。只报 held-out 会显著低于文献值而被误判为方法差；只报训练视角则是数据泄漏。**两列并列是唯一稳妥写法** |
| 留出定义 | 每序列固定留出帧集合（时间不连续采样、与训练窗口不重叠），一旦冻结不得更换 | NeRF Director 证明测试视角选择会显著改变指标数值（[CVPR 2024](https://openaccess.thecvf.com/content/CVPR2024/papers/Xiao_NeRF_Director_Revisiting_View_Selection_in_Neural_Volume_Rendering_CVPR_2024_paper.pdf)） |
| 分层 | `psnr_full` / `psnr_static` / `psnr_dynamic` 三列同报 | 动态像素仅占 11–14%，整帧均值会稀释效应量（P2-7）；WildGS-SLAM **不报任何 mask 指标**（[arXiv 2504.03886](https://arxiv.org/html/2504.03886v1)），三列分层正是本文可主张的增量 |
| 检查点 | 1000/2000/3000/5000 四点曲线 | 外部方法多报 7k–30k 迭代，本系统只有 1k–5k |
| 分辨率 | 320×240（一次 0.5 缩放），外部方法若在原分辨率或 1/2 分辨率评，须在表内注明 | NeRF 惯例允许原分辨率或 1/2 分辨率，不可混排 |
| 噪声带宽 | **臂间差 <1 dB 不作结论** | 实测 eval@1000 在同配置两次 run 间差 0.78 dB |
| 禁用口径 | 不得用 prequential 首次访问定格值评估 3000 迭代之后的状态；不得用 `low/high` 分位分区当静/动分层（同义反复） | P1-3 / P2-5 |

### 6.2 位姿精度（轴 A，官方同口径）

| 指标 | 口径 | 工具/命令 | 依据 |
|---|---|---|---|
| ATE (APE) RMSE（附 mean/median/std/max） | 全路径，**GT 用 M3DGR 官方 Mocap 轨迹 txt**，不用未验证的 VRPN 话题 | `evo_ape tum GTDynamic01.txt <est>.txt -va` | M3DGR README §6 给的命令即 `evo_ape tum GTDynamic01.txt Dynamic01.txt -ap`；`plan.md` 长期挂着的"VRPN 真值对齐未验证"缺口由此直接替换为官方 GT |
| **对齐类型（关键）** | evo 的 `-a/--align` = **Umeyama SE(3)**（旋转+平移）；再加 `-s/--correct_scale` 才是 Sim(3)。**LiDAR/LO 系统一律不加 `-s`**（度量尺度已知，加 `-s` 会让尺度漂移的轨迹显得更好） | 同上 | evo 官方 [Metrics 文档](https://github.com/MichaelGrupp/evo/wiki/Metrics)；M2DGR README §Evaluation 是明确先例：单目 VIO 用 `-vaps`（含尺度校正），**LiDAR/LO 用 `-vap`**，GNSS 用 `-vp`（[M2DGR README](https://github.com/SJTU-VISYS/M2DGR/blob/master/README.md)） |
| 与外部方法口径核对 | 本文 ATE 统一 SE(3)、无尺度、全路径单 run；引用他论文数字前必须核对对齐类型——动态 GS-SLAM 方法多用 Sim(3)-Umeyama ATE RMSE（如 WildGS-SLAM，[arXiv 2504.03886](https://arxiv.org/html/2504.03886v1)） | — | 单目/RGB-D/LiDAR 混排不同对齐是这类表最常见的口径错误 |
| RPE（每 1 m） | `evo_rpe tum GT est -r trans_part --delta 1 --delta_unit m -va`；旋转用 `-r rot_part` | evo | EuRoC 式 per-1m 惯例，短序列下比 ATE 更敏感。KITTI 排名用的是 100–800 m 子段的 %平移 + deg/m，属另一体系，**不得与本表混排**（[KITTI odometry](https://www.cvlibs.net/datasets/kitti/eval_odometry.php)） |
| 跟踪率 | 轨迹有效覆盖时长 / 录制时长（崩溃或停更即 <100%） | 自研脚本 + `plan.md` §12 的频率口径 | M3DGR 基准论文（[arXiv 2507.08364](https://arxiv.org/html/2507.08364v1)）用 tracking rate 作为附加严格指标 |
| **ArUco 序列的指标不是 ATE** | `ArUco_evaluate.py` 算的是**轨迹末端相对位姿误差**，`RMSE = sqrt((rot_err²+trans_err²)/2)`，**不做 Umeyama 对齐**（脚本 113–128 行） | `/home/zcyf/M3DGR/ArUco_evaluate.py` | 与 evo ATE 是两个不同指标，**数值不可互比、不可同列**。Dynamic01/02 GT 为 Mocap → 走 evo ATE；只有 ArUco GT 序列才用该脚本 |
| 本仓库既有脚本 | `scripts/evaluate_pose_ablation.py` 已是 SE(3) 无尺度 + 时间戳一对一关联（`--max-dt`），与上表口径一致，直接用于内部 A/B；其 docstring 明确"防地图原点不同造成假改善" | 该脚本 | 与 evo 结果应做一次性交叉核对（同一对轨迹，两者 RMSE 差应仅来自关联点集差异） |

### 6.3 动态抑制质量（轴 C）

| 指标 | 定义 | 真值来源 | 门槛依据 |
|---|---|---|---|
| 2D 动态 mask **P / R / F1** | 逐帧像素二分类，unknown 不计入分母；表内必须声明聚合方式（帧级均值 vs pooled），并区分 IoU 与 F1 | 自有：40 帧人工掩膜（`docs/stage6/s6_r3q1_acceptance_pack/masks`）+ 新增 ≤500 帧 labelme 标注；公开：Bonn 逐像素语义/实例标签、Wild-SLAM 动态场景 | 沿用阶段 3/E-A1 已登记的同口径，可纵向接上 |
| **mIoU / J&F**（动态类） | 若要和视频分割类方法（SAM/Flow 派生掩膜）对照，用 DAVIS 惯例：J = 逐帧 IoU，F = recall 加权的 `F(β²=0.3)`，报 **J&F** | 同上 | [DAVIS protocol](https://davischallenge.org/)；per-frame 与 per-video 聚合必须写明，否则与论文数字不可比 |
| 3D 体素 **precision / recall** | 0.2 m 体素级，`voxelP = 动态命中体素 / 报警体素`（本项目 E-A1 已用此定义：0.161 vs 0.092） | 由 2D mask + LiDAR 深度反投影的多帧共识生成，单帧不进分母 | 已有阶段 3 数字，属"对照既有阶段数值"的可追溯依据 |
| **静态误伤率** `FP_static` | 被标为动态的静态像素/体素占全部静态的比例；阶段 3 记录为"静态 FP −96%" | 人工确认的静态区域 + 静止期体素 | 本系统阶段 8 的核心风险指标（误删静态结构），必须与"删除收益"同表呈现 |
| **地图污染率 / 残留动点数** | 定义：`污染率 = 落在动态参考集内的地图高斯(点)数 / 地图总点数`；`残留密度 = 固定 AABB 内动态点数 / m³`；`CD/precision 对静态参考图` | 上述 3D 参考集 | **文献中不存在公认的"静态图动态污染"指标**（已复核：GS-SLAM 动态方法多报位姿与 PSNR，WildGS-SLAM 明确不报任何 mask 指标；LiDAR 侧只见"动点检测 P/R"与"purity–completeness 折衷"这类代理量，见 [MOLO-SLAM](https://www.mdpi.com/2077-0472/14/6/819)、[purity/completeness](https://pmc.ncbi.nlm.nih.gov/articles/PMC13604362/)、[3D-LiDAR 动目标滤波综述](https://www.researchgate.net/publication/377547031_A_Review_of_Dynamic_Object_Filtering_in_SLAM_Based_on_3D_LiDAR)）。故本文档给出的定义须标注为**本项目自定义指标**，并与 Bonn/Wild-SLAM 上的公开指标**并列呈现，不可替代**——这同时是论文的一个可主张贡献点 |
| ghost **人工比对** | 现有 `scripts/eb2_summarize_annotation.py` 冻结计数规则（better/same/worse/inconclusive，inconclusive >30% 判无结论） | 用户对 A/B 臂同视角 montage 标注 | 该规则已用于阶段 5，属既有验收口径；agent 不得代填（`plan.md` §0 第 13 条） |
| 几何误差（**仅在有 GT 几何的序列上做**） | DTU 式：双向最近邻、**两个方向都做 max_dist 截断（默认 35 mm）**、只在 in-obs-mask 且地面以上取点、报 mean(mm)、`overall=(d2m+m2d)/2`；TNT 式：trimmed CD 的 accuracy/completeness + **逐场景 τ 的 F₁**（voxel 降采样后算 P/R） | 本仓库已有 `scripts/eval_dtu/eval.py`、`scripts/eval_tnt/`（含 `config.py:scenes_tau_dict` 的逐场景 τ）与 `utils/mesh_utils.py` 的 Open3D TSDF（voxel 0.004 / trunc 0.02，与 2DGS 论文一致） | **M3DGR 仓库不发布任何 Chamfer/IoU 代码**（已核对仓库树，只有 `ArUco_evaluate.py`），其地图质量在官方榜里是定性的。所以几何量化只能：① 走 MS-Dataset 的 4 mm GT 点云（换 rig，作泛化补充）；② 或走 DTU/TNT 脚本但**自行构造静态参考图**（须声明为伪真值）。CD 用 mm 且**不做归一化**时才可与他论文 DTU/TNT 数字并列；若归一化必须写明除数 |

### 6.4 实时性与资源（轴 B/A 的系统代价）

| 指标 | 口径 | 门槛与依据 |
|---|---|---|
| 主循环吞吐 | **GS 优化迭代率**（不是渲染帧率，二者不得混写，`plan.md` §12.7.6 已裁定） | ≥18 FPS 为**工程目标**，不是可追溯外部依据；当前实测 17.1/17.2 Hz 未达 |
| 端到端延迟 | 观测到达→该帧参与优化完成的 P50/P95 | 报告口径与 `docs/metrics_protocol.md` §4 双速率一致 |
| 动态证据更新率 | 改用无歧义口径：**每秒被消费的 LiDAR 源时间戳数**（去掉"必须超过全局最大值"的接受过滤器）；原 `voxel_source_hz` 维持"无结论/工程观察" | `plan.md` §12.7.4 第 2 项，本计划不得复活 8–12 Hz 区间 |
| 峰值显存 | `torch.cuda.max_memory_allocated`（张量字节）与 `max_memory_reserved` **分开报**，再加 10 Hz `nvidia-smi` 采样；每序列前 `reset_peak_memory_stats()` | 6 GB 上限；已实测 2197/2145 MiB 为在线臂基线。PyTorch 缓存分配器使 `nvidia-smi` 显示的是 **reserved 而非 allocated**（[cuda.rst 说明](https://github.com/pytorch/pytorch/blob/v2.4.0/docs/source/notes/cuda.rst)），只用其中一个都会与外部方法的报告对不上 |
| CPU/GPU 占用、模块耗时 | 分模块（render/backward/opt/ingest/dynamic）中位与 p90/p95，**排除 warm-up** | Task-O3 已证 host 侧尾延迟是主因（`cpu_gpu_sync` p90 ≈37–38 ms），表必须含 p90 |
| FPS 定义 | 本文 FPS = **帧数 / 总墙钟时长**（含停顿），不是稳态中位帧率的倒数 | 与 GS-SLAM 论文口径一致（WildGS-SLAM Table 9 即按 total wall time 计算，[arXiv 2504.03886](https://arxiv.org/html/2504.03886v1)）；`plan.md` 已裁定不得只报稳态中位 |
| **性能主张不得来自插桩 run** | 计时臂与性能臂分开 | `plan.md:1873` 既有规程 |
| 外部方法 FPS | 只在**同 GPU 上实测**才进对比表；论文标注的 4090/A6000/3080Ti 数字只进"文献值"列并注明硬件与口径 | 阶段 6 已因"口径不对齐"被 Reviewer 驳回两次。**参照量级**（用于设定预期，不是本文结论）：SplaTAM 报 tracking 25 ms + mapping 24 ms/iter、地图渲染 1.0 s，硬件 RTX 3080 Ti（[arXiv 2312.02126v2](https://arxiv.org/html/2312.02126v2)）；WildGS-SLAM 自身 Table 9 为 full 0.46–0.49 FPS / fast 8.71 FPS（Wild-SLAM）、Bonn 2.13 FPS；MonST3R 仅 65 帧就需 33 GB 显存 → **本计划的"抗动态外部 GS 方法"只能是离线逐序列运行，不能声称实时** |

### 6.5 统计严谨性

- **主质量表每个单元格 ≥3 seed**（2DGS 的 densification 对观测顺序敏感）；资源/吞吐表 ≥2 次独立 run；对外表 ≥2 序列。单 seed 一律标"点估计"。依据：SLAM 论文普遍每序列只跑一次（M2DGR/M3DGR/WildGS/SplaTAM 皆如此），这被反复批评为"single-run averages"，本文用多 seed 作为增量严谨性主张。
- **B–A–B–A 交错**执行（消除 GPU 温漂与后台负载趋势）。
- 报告 均值 ± std（≥3 seed）或 均值 ± 极差（2 次 run）；图像指标另给 **bootstrap 95% CI（按帧重采样）**；跨序列/跨臂的消融差异用 **配对 Wilcoxon 符号秩**检验。效应量小于该指标噪声带宽时判"无差异"，噪声带宽在 §6.1–§6.3 显式给出。
- 所有阈值三选一注明依据（既有阶段数值 / 文献出处 / 工程判断+理由），不得写"经验值"。
- **预置防守清单**（Reviewer 对这类论文最常抓的 5 点，本计划已逐条对应）：① 单次 run 取平均 → §6.5 多 seed；② 测试视角挑选偏置 → §6.1 留出集冻结 + NeRF Director；③ baseline 输入不对等（例如"Point-SLAM 用 GT 深度，不公平"是 SplaTAM 自己点名的）→ 表内加"输入"列（Mono / RGB-D / LiDAR+IMU+RGB），不同输入行不并列；④ 指标实现不一致（SSIM 窗、LPIPS 骨干与值域）→ §6.1 实现锁定；⑤ 消融表无方差 → §6.5。

## 7. 四周执行计划（含 Go/No-Go 门）

| 时段 | 任务 | 产物 | Go/No-Go |
|---|---|---|---|
| **D0–D2** | F-1…F-5 前置修复；装 `evo`/`pycryptodome`；开 M3DGR sparse-checkout 的 `baseline_systems`；下载 Dynamic02 + Wild-SLAM 2 段 + TUM 2 段 + Bonn 1 段；腾磁盘 | `output/preflight_*`；数据清单与 sha256 | 位姿能出 ATE 且点数不在 3100 崩塌 → 放行 |
| **W1** | **轴 A**：FAST-LIVO2 + FAST-LIO2 + Point-LIO + Super-LIO + (Ground-Fusion++/R2LIVE) 在同 4–6 段 bag 上出 ATE/RPE/跟踪率表 | 轴 A 主表 + 每系统 TUM 轨迹 | 若某系统 2 天跑不通 → 移入"仅引用" |
| **W1 并行** | **轴 C**：补齐 ≤500 帧人工标注（labelme）；Bonn 上把 E-A1 漏斗与 YOLO/SAM/光流基线同表对比 | mask P/R/F1/mIoU 表；3D 体素 precision | 标注一致性抽检 >20% 分歧 → 先修标注协议 |
| **W2** | **轴 B 外部**：GS-LIVM 在本 bag（Avia 通道）跑通；不抗动态对照。失败则换 2DGS-SLAM(TUM) / WildGS-SLAM | 同 bag GS 基线地图 + 质量表 | **硬性 2 天时间盒**；超时即整轴降级为"内部消融 + 文献值" |
| **W3** | **轴 B 主实验**：Arm-0/1/2/3 + F-1 修复后重跑；固定留出集、4 检查点、静/动分层；ghost 人工 montage 送用户标注 | B 轴主表 + 曲线 + 可视化 | — |
| **W3** | **轴 B 系统代价**：吞吐/延迟/显存/模块耗时表（非插桩臂）；E-S6-R2 是否补正式验收由 Planner 决定 | 表 + `s6_run_meta.json` 同款 provenance | 性能主张不得来自插桩 run |
| **W4** | 补 seed 与第二序列、消融表、失败案例、图（数据流/双速率/掩膜/ghost 前后）；论文表头填实数 | 全部表格 + 图 + 可复现命令清单 | 任一表缺 provenance/commit/seed → 不得进论文 |

## 8. 风险登记与降级方案

| 风险 | 概率 | 降级 |
|---|---|---|
| GS-LIVM/WildGS 在 6 GB 装不起来或 OOM | **高**（mmcv、CUDA 11.8 工具链、356–501★ 仓库安装难度自述） | 依次退到 2DGS-SLAM(MIT, TUM 现成) → SplaTAM → 轴 B 全表改为"内部消融 + 文献值"，并在论文局限性里写明未做外部同数据复现 |
| 磁盘不足 15 GB | 高 | 先归档 `output/exp_*`/`et4_*`；序列数从 6 减到 3 |
| 留出集重做（F-2）与历史数字不衔接 | 中 | 历史数字一律标为"旧口径、不可横比"，两套口径分别成表，不做混合表 |
| 掩膜标签约定错误使分层失真（F-3） | 已发生（P2-5） | 修正后必须重跑受影响的 `psnr_static` 记录，旧记录登记为失效证据 |
| 阶段 6 未通过导致"在线系统"叙事不完整 | 已确定 | 论文表述固定为：**离线 replay 域有定量结论；在线 ROS 域给出实测吞吐与显存并如实报告未达 18 FPS 工程目标**。不借外部数字掩盖 |
| "暂静后复动"边界仍无同场景数据 | 高（调研未发现公开同 rig 同场景数据） | 结论范围限定为"持续移动物体"；把该缺口写进局限性，不拼不相干场景充数 |
| 引用了不存在的系统名（如 DW-ULOM/SA-LIO/DOOR/LGG 等在本次复核中无法确认） | — | 只写本次给出可访问 URL 的条目；无 URL 者不写 |
| **跨口径混表**（evo SE(3) vs Sim(3)、SSIM 窗、LPIPS 值域、FPS 定义、DTU vs TNT 的 CD） | **高**——这是本方向论文最常见的返工点 | 每个对比表强制带"口径列"（§9 模板已含）；任何与他论文并列的数字必须先在 C-4 完成"已复核"标记，否则只进正文不进表 |

## 9. 论文表格模板（先定表头，后填数）

```
表1 前端位姿精度（M3DGR 官方 Mocap GT，evo APE，单位 m）
系统 | 输入(LiDAR/IMU/cam) | 序列 | ATE RMSE | ATE mean | RPE@1m | 跟踪率% | 对齐类型(SE3) | CPU/GPU | 本文实测 or 文献值
表2 静态地图质量与抗动态污染（同 bag、同留出集、同迭代预算）
方法 | 输入(Mono/RGB-D/LiDAR+IMU+cam) | 评测集(视角遍历/held-out) | 迭代 | PSNR_full | PSNR_static | PSNR_dynamic | SSIM(11×11高斯窗) | LPIPS(vgg,值域) | J&F | 残留动点数 | 污染率 | 静态误伤率 | 点数 | 峰值显存(alloc/reserved) | FPS(帧/总墙钟) | 硬件
表3 动态候选检测（公开真值 + 自标注）
方法 | 数据集 | 聚合方式(帧级/pooled) | P | R | F1 | mIoU | J&F | voxelP | FP_static | 单帧耗时 | 是否依赖预训练网络
表4 系统实时性与资源（6 GB，非插桩臂）
配置 | 迭代率 | 端到端 P50/P95 | LiDAR 消费率 | 峰值显存 | CPU% | 模块 p50/p90/p95 | warm-up 是否排除
表5 消融（唯一变量表；每格给均值±std 与 seed 数）
```

**表头设计原则**：输入类型、评测集类型、迭代预算、指标实现（SSIM 窗 / LPIPS 骨干与值域）、显存口径、FPS 口径、数据来源（实测/文献）都必须成列，**不同输入或不同口径的行不得并列排序**。

## 10. 需要 Planner / 用户裁定的事项（本文档不代为决定）

1. **F-1…F-7 属 `plan.md` 之外的新增前置工作**，须登记为计划变更后才执行；其中 F-1 会改变阶段 5 已登记结论的数值（±dB 可能整体平移），是否需要回溯修订 `docs/paper_evidence.md` 由 Planner 决定。
2. **是否启用 `Occlusion01` / `Varying-illu01`**：二者已在本地但未在 `plan.md` §4 激活（启用前须按阶段 0 协议登记并重新界定结论范围）。本计划的轴 A/B 需要 ≥2 个序列才有统计意义，建议启用。
3. **E-S6-R2（阶段 6 重注册）与本计划的关系**：本文档的实时性表（§6.4）只做"如实测量"，不改判 H6，也不解锁阶段 7。
4. **是否引入 MS-Dataset**（换 rig 换取几何真值）：这是"地图纯度能不能用公开指标"的唯一途径，代价是跨 rig。建议仅在 W4 有富余时做 1 段。
5. **许可证合规**：GS-LIVM 为 GPL-3.0（若仅用于跑对比、不把其代码并入本仓库，风险低）；RGD-SLAM、Flow4DGS-SLAM、4DGS-SLAM、GS-LIVO、Gaussian-LIC 仓库**无 LICENSE 文件**，MonoGS 为 NOASSERTION；这些只能作外部对比运行，**不得复制其源码进本仓库**。执行前逐个复核 LICENSE。

## 附录 A：D0 待确认清单（每条 ≤30 分钟，未确认前不得据此设计实验）

| # | 待确认 | 方法 |
|---|---|---|
| C-1 | aligned depth 分辨率/编码/单位 | F-7 脚本 |
| C-2 | evo 安装后可复现 README 的 ATE 数字量级 | `pip install evo` + 用仓库自带的示例轨迹跑一次 |
| C-3 | M3DGR `-ap` 的实际对齐语义（本文按 SE(3) 解释） | `evo_ape tum --help` 实测 + 对本仓库 `evaluate_pose_ablation.py` 交叉核对 |
| C-4 | 转引的外部数字单位与口径（WildGS ATE 0.46/2.31/1.51 的 m/cm/mm；Super-LIO 0.74 m；Dynamic-LIVO 0.142/0.149；Dy3DGS 4.5 cm） | 逐个回原文表格核对，标注"已复核/未复核" |
| C-5 | GS-LIVM 的 Avia 配置能否直接吃本 bag 的话题名 | clone + 读 `config/*.yaml` 与 launch 文件话题重映射 |
| C-6 | 外部仓库 LICENSE 现状 | 逐个 `git clone --depth 1` 后检查 |

## 附录 B：Dynamic01.bag 实测话题（`rosbag info`，2026-10-16）

```
duration 175 s；size 2.1 GB；messages 175337
/camera/color/image_raw/compressed                      5251   (~30 Hz)
/camera/aligned_depth_to_color/image_raw/compressedDepth 5251   (~30 Hz)   ← 同场景自带 RGB-D
/camera/imu                                             35024
/livox/mid360/lidar                                      1752   (10 Hz)
/livox/mid360/imu                                       35032
/livox/avia/lidar                                        1751
/livox/avia/imu                                         35638
/odom                                                    3504
/vrpn_client_node/UGV/pose                             52134
```

含义：本 bag 允许两条外部对照路径——(1) 用 Mid-360 走本系统链路；(2) 用 **Avia + RGB + IMU** 直接喂给现成配置的外部 LIVO 系统（GS-LIVM 实测支持 Livox-Avia），二者同场景同轨迹，属真正的同数据比较。RGB-D 通道进一步允许单目/RGB-D 类动态 GS-SLAM 在同场景比较（深度分辨率与编码需在 D0 用 5 分钟脚本确认）。
