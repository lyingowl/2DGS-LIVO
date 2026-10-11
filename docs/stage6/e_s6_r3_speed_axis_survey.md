# E-S6-R3 速度轴调研：耗时分解、模块化现状与替代方法

**状态**：只读调研（2026-10-11）。未改任何已有文件、未跑 GPU、未 commit。**不改判 H6、不重开阶段 6、不解锁阶段 7、不入 paper_evidence**。18 FPS 仍按 plan §12.8.4 仅为工程目标。
**硬件**：`nvidia-smi` → NVIDIA GeForce RTX 3060 Laptop GPU，6144 MiB。环境 `gs_env`：torch 2.7.1+cu118，已装 `diff_surfel_rasterization`、`simple_knn`，**未装 gsplat**。
**标注约定**：每条结论后标【事实】（本仓库代码/日志直接可查）、【来源】（外部论文/仓库自报，附链接）、【未验证】（推断或未实测）。

---

## 1. 本项目耗时分解

### 1.1 来源与方法

- 来源 run：`output/s6/rb_diag030`（S1 M 组基线，masked adam OFF，live，`enable_timing_detail=True`、`enable_render_breakdown=True`、`timing_detail_sample_every=4`，commit `b238d19`，320×240，sh_degree=3）；对照 `output/s6/rb_diag031`（masked adam ON）。【事实】
- 数据：`loss_log.csv`（每 10 iter 一行，含 `iter_total_sec` 与 host 分段）与 `train_stdout.log` 的 `[TIMING_DETAIL]` 行（1744 行，每 iter 一行；CUDA event 每 4 iter 读一次，其余为 0）。按 iteration 连接，只取 `iter>100`、未 skip、`backward_gpu_event>0` 的行：030 共 164 个联合样本，031 共 162 个。脚本 `/tmp/speed_survey/join.py`（临时，未入库）。【事实】
- 分段定义（`train_slam.py`）：`raster_gpu_event`=rasterizer 前向 CUDA event（`gaussian_renderer/__init__.py:199-224`）；`backward_gpu_event`=`total_loss.backward()` 的 CUDA event（`train_slam.py:3253-3257`）；`optimizer_host`=step+zero_grad host 时间（`train_slam.py:3377-3392`）；`render_prep_wall`/`render_post_wall`=render() 入口→光栅前、光栅后→返回的 host 时间（含 depth_to_normal 等后处理，`gaussian_renderer/__init__.py:227-278`）；`lock_wait`=`gaussians_lock` 等待（`train_slam.py:2772`）；`densify_merge`；余项=iter_total 减以上各项（loss/掩膜/深度监督/`.item()` 同步/Python 开销）。【事实】
- 口径警告：①该 run 打开了 `enable_render_breakdown`，会在 render 前后各插一次 `torch.cuda.synchronize()`（`train_slam.py:2794,2803`），插桩 run 的 iter_total（中位 47.6 ms）不等同于未插桩 run；② `loss_log.csv` 的 host 段 `backward_sec`（中位 4.23 ms）小于 GPU event（12.46 ms），因为 backward 是异步提交，GPU 余量被后续 `loss.item()`（`train_slam.py:3262`）同步计入 `optimizer_step_sec`（中位 12.58 ms）——**host 分段不能直接当作 GPU 成本**，下表以 GPU event 为准。③ GPU event 与 host 段重叠的部分未严格去重，余项是近似值。【事实/口径】

### 1.2 分段结果（rb_diag030；括号为 rb_diag031）

| 分段 | 中位 ms | 均值 ms | 均值占比 |
|---|---|---|---|
| iter_total | 47.59 (45.41) | 55.02 (51.78) | 100% |
| backward_gpu_event | **12.46** (13.01) | 13.19 (13.31) | **24.0%** (25.7%) |
| render_prep_wall | 1.16 (0.85) | **15.55** (11.85) | **28.3%** (22.9%) |
| 余项（loss/mask/depth/同步/Python） | **8.05** (7.30) | 9.08 (9.26) | **16.5%** (17.9%) |
| render_post_wall | 5.68 (5.55) | 5.79 (5.80) | 10.5% (11.2%) |
| raster_gpu_event（前向） | 4.52 (4.51) | 4.71 (4.57) | 8.6% (8.8%) |
| lock_wait | 0.32 (0.37) | 4.11 (3.76) | 7.5% (7.3%) |
| optimizer_host | 1.04 (1.50) | 1.35 (1.95) | 2.4% (3.8%) |
| densify_merge | 0.00 | 1.25 (1.29) | 2.3% (2.5%) |

`loss_log.csv` 内子项（030，iter>100，n=164，中位）：mask 2.43、postgt 2.13、depthloss 1.09、lidarprep 0.68、ssim 0.49、gtprep 0.26、psnr 0.20 ms；`sub_sync_count` 中位 3 次/iter。高斯总数中位 23.5 K，可见数中位 7.1 K。【事实】

### 1.3 读法

- **按中位**，最大三项是 backward GPU（12.5 ms，约 26%）、余项（8.0 ms）、render_post（5.7 ms）；光栅前向只有 4.5 ms。backward/forward ≈ 2.8×。【事实】
- **按均值**，render_prep 尾部（中位 1.2 ms、均值 15.6 ms）占比最大；O4b 已定位为 `prep_zeros_alloc_ms`（`zeros_like` 分配），O4c 证明把它减半后吞吐不变（ΔFPS −0.40），即该尾与其他线程/分配器等待重叠，**不是可回收的独立成本**（`docs/stage6/e_s6_r2_task_o4c_report.md:6-14`）。【事实/来源于仓库报告】
- optimizer 只占 2–4%，与 S1 masked adam「速度中性」一致（`docs/stage6/e_s6_r3_task_s1_report.md:32`）。【事实】
- 结论：**可回收的大头是 rasterizer backward（单项 25%）和 Python 侧 loss/掩膜/后处理（余项+render_post 合计约 13.7 ms 中位，约 29%）**；换光栅后端只直接作用于前者及前向（合计约 17 ms 中位，约 36%）。注意 1000/中位 iter_total（≈21 it/s）高于实测吞吐 13.03 it/s（1740 iter / 133.5 s 墙钟，含无输入空闲与非迭代时间），所以 ms 只能换算成**相对**缩减，不能换算成绝对 it/s。光栅前反向全部归零时，iter_total 中位最多降 36%；「backward 减半」约降 13%（47.6→41.4 ms）。【未验证：线性外推，忽略重叠与同步变化】

---

## 2. 模块化现状

### 2.1 渲染器接口【事实】

- **唯一光栅入口**是 `gaussian_renderer/__init__.py:88` 的 `render()`：`:15` 导入 `diff_surfel_rasterization`，`:127-143` 构造 `GaussianRasterizationSettings`（viewmatrix/projmatrix/tanfov，**无独立 fx/fy/cx/cy**，主点隐含在投影矩阵中），`:213-222` 调用 rasterizer，返回 `(rendered_image, radii, allmap)`。
- `allmap` 是 2DGS 特有的 7 通道打包输出，在 `:237-254` 拆成 `rend_alpha`(1) / `rend_normal`(2:5，并在 `:242` 转世界系) / 中位深度(5) / 期望深度(0，`:250` 除以 alpha) / `rend_dist`(6)；`:260` 按 `pipe.depth_ratio` 合成 `surf_depth`，`:263` `depth_to_normal()`（`utils/point_utils.py:26`）由深度求 `surf_normal`。这些后处理**每迭代都执行**，计入 1.2 节的 render_post（中位 5.7 ms）。
- 其他调用 `render()` 的位置：`train_slam.py:77` 导入；训练前向 `:2801/:2812`；prequential 评测 `:2589`（只用 `render`）；`training_report` `:1711-1744`（用 `surf_depth`/`rend_normal`/`surf_normal`/`rend_alpha`/`rend_dist` 写 TensorBoard）；GUI `:3723`；`train.py`、`render.py`、`view.py` 以及 `scripts/` 下 13 个评测/诊断脚本（`grep "from gaussian_renderer import"`）。

**2DGS 特有输出的消费者（train_slam.py）**：

| 输出 | 位置 | 用途 | 换 3DGS 后 |
|---|---|---|---|
| `surf_depth` | `:2826`、`:3028`、`:3173` | LiDAR 深度 Huber 监督（`:3171-3202`，权重 0.1/0.05）；深度动态掩膜 `_build_depth_dynamic_mask`（`:3028-3031`，进而驱动 `DynamicVoxelMap`/prune） | 需光栅器输出深度（gsplat `render_mode="RGB+ED"` 或 3DGS 新版 depth 输出）；**必需**，否则深度监督与动态体素链断 |
| `rend_alpha` | `:3031`、`:3176` | 深度有效性门 `alpha>=0.5` | 需 alpha 输出（gsplat 有） |
| `rend_normal`/`surf_normal` | `:3152-3156` | normal 一致性损失，`lambda_normal=0.05` 但 **iter≤7000 时权重为 0**（`:3147-3150`） | 3DGS 无天然法线；可删或用最短轴近似 |
| `rend_dist` | `:3152,3157` | 深度失真损失，**本配置 `lambda_dist=0.0`**（`slam_cfg.json`） | 可删 |
| `radii`、`viewspace_points.grad` | `:2829`、`:3270-3274` | densify 统计（`max_radii2D`、`add_densification_stats`） | gsplat 用 `meta["means2d"]`/`absgrad` 替代，接口不同 |
| `visibility_filter` | `:2828,2847`、`:3379-3388` | 可见数、skip 判断、梯度屏蔽/masked adam | 由 radii>0 派生，各后端都有 |

仓库外层消费者：`utils/mesh_utils.py:109-112`（TSDF 网格用 `surf_depth`/`rend_normal`）、`utils/image_utils.py:44-53`、`scripts/eval_depth_geometry.py`、`t3_extract_masks.py`、`t4_*`、`et4_r3_*`、`eval_floater_montage.py`（共 8 个脚本读 2DGS 输出）。prequential 评测与 forgetting strata 只用 RGB，不受影响。

### 2.2 高斯模型与优化器【事实】

- 参数组 6 个（`scene/gaussian_model.py:305-310`：xyz/f_dc/f_rest/opacity/scaling/rotation），Adam `eps=1e-15` 或 MaskedAdam（`:315-318`）。`train_slam.py` 直接按名访问这 6 个张量（`:3384-3385` 梯度屏蔽），另调用 `densify_and_prune`、`prune_points`、`merge_close_points(_FOV)`、`decay_opacity`、`reset_opacity`、`oneupSHdegree`（`:2703-2704`，每 1000 iter）、`max_radii2D`、`optimizer`（9 处）。
- **2DGS 硬编码点**：scaling 为 2 维（`create_from_pcd` `:203`、`extend_xyz` `:235` 的 `repeat(1, 2)`）；`build_covariance_from_scaling_rotation`（`:27-33`）拼成 4×4 splat2world；`densify_and_split` 在 `:533` 补第三轴为 0；`normals_to_quaternions`（`:133`）把 LiDAR 法线写进旋转的 z 轴、`_rotation_to_normals`（`:188-190`）按 2DGS 约定取第 3 列；merge 的法线一致性也依赖此约定。
- SH：`get_features`（`:116-120`）拼 dc+rest 交给光栅器；`render()` 在 `:182` 强制 `convert_SHs_python=False`，SH 在 CUDA 内求值。sh_degree=3 时 f_rest 占 45/59 个浮点参数（Adam 状态同比例）。
- 耦合程度：模型层 2DGS 假设集中在 `gaussian_model.py` 约 6 处 + `ros`→`PointCloudProvider` 提供法线；`train_slam.py` 只经方法/6 个张量名访问，**对 scaling 维度无直接假设**（grep `_scaling` 仅 `:3385`）。

### 2.3 在线数据流【事实】

- `ros_bridge.py:42-54`：image+odom 用 `ApproximateTimeSynchronizer`，点云独立订阅 → 队列。
- `CameraProvider`（`scene/__init__.py:172`，ingest 线程 `:295`，`_keyframe_to_camera` `:98/:137`）产出 `Camera` 对象（图像、R/T、FoV、LiDAR 深度）；`PointCloudProvider`（`:503`）首帧 `_bootstrap` → `create_from_pcd`+`training_setup`（`:977-978`），之后 `extend_xyz`（`:922`、`:1040`），通过共享 `gaussians_lock`（`train_slam.py:2127`）与训练互斥。离线 replay 对应 `replay_bridge.py:254/:435`。
- 边界判断：数据层只依赖 `GaussianModel` 的 `create_from_pcd/extend_xyz/training_setup` 三个方法与 `BasicPointCloud(points, colors, normals)`；**相机层完全不依赖表示**。换表示时数据层只受「法线→旋转初始化」这一语义影响（在 `gaussian_model.py` 内）。但 `train_slam.py` 的训练循环本身把 loss、动态掩膜、深度监督、densify 统计、日志全部写在同一个函数里（`training()` 从 `:1961` 起，到文件末尾 `__main__` 前约 1800 行），**渲染输出的消费没有抽象层**，所以换表示不止影响渲染/模型两层，还要改训练循环中 2.1 表列出的约 10 处。

### 2.4 替换代价表【事实计数 + 未验证风险】

| 替换 | 必改文件（训练路径） | 可选/下游 | 风险点 |
|---|---|---|---|
| R1 换光栅后端，**保持 2DGS**（gsplat `rasterization_2dgs`） | 2：`gaussian_renderer/__init__.py`（重写 render，映射输出键）、`train_slam.py`（densify 统计用的 `viewspace_points.grad` 语义 + 依赖安装） | `environment.yml`；8 个读 2DGS 输出的脚本可不改（键名保持即可） | gsplat 2DGS 的 `means2d` 梯度、`radii` 形状/类型与原版不同 → densify 阈值 0.0002 的尺度可能变化（**触及「不改 densify 阈值」边界**的等效性问题）；深度/法线数值定义差异需 M1 等价检验；投影用 Ks 需从 FoV 反推 |
| R2 换表示 2DGS→3DGS（gsplat `rasterization` 或 Inria diff-gaussian-rasterization） | 3：`gaussian_renderer/__init__.py`、`scene/gaussian_model.py`（scaling 3 维、协方差、split、法线初始化、merge）、`train_slam.py`（删/替代 normal/dist 损失、densify 统计、深度来源） | `scene/__init__.py` 不必改（法线语义在模型内处理）；`utils/mesh_utils.py` 与 8 个脚本的几何评测失效 | 丢失 surfel 法线与 TSDF 网格；LiDAR 法线初始化需改为扁椭球；与 Stage 1–6 全部已验收数字不可比（表示变了）；Inria 原版为非商业许可 |
| R3 换优化策略（Taming 风格 sparse/fused Adam、按 tile/像素采样、减少每迭代像素） | 1–2：`scene/gaussian_model.py`/新优化器文件、`train_slam.py` 调用处 | — | optimizer 仅占 2–4%，**单独换 Adam 的上限很小**（1.2 节）；采样/降像素会改训练语义，需预注册 |
| R4 只削训练循环 Python 侧（不换后端） | 1–2：`train_slam.py`、`gaussian_renderer/__init__.py` | — | 例如 iter≤7000 时 `lambda_normal=0` 但 `depth_to_normal` 仍每迭代计算；`sub_sync_count` 中位 3 次/iter（训练循环 `:2695-3460` 内共 25 处 `.item()`，部分受 verbose 门控，未逐一核实）。改动小但需证明数值等价 |

---

## 3. 候选方法对比

**口径总警告**：下列数字全部为论文/仓库**自报**，于 2026-10-11 通过 arXiv HTML、GitHub raw 与 GitHub API 抓取（WebFetch 不可用，改用 curl）。几乎没有来源报「训练 it/s」：离线方法报总训练时间（分钟/7k 或 30k iter，平均值掩盖了高斯数增长），SLAM 报总处理时间对序列时长或每帧 ms，渲染方法只报前向 FPS。**这些数字都不能与本项目的「训练 it/s」直接比较**，只能看同一来源内的相对加速比。所有硬件都比 RTX 3060 Laptop 6 GB 强。

### 3.1 通用光栅/训练加速

| 方法 | 自报速度（硬件，口径） | 质量（数据集） | 开源/许可/维护 | 2DGS? | 与本项目适配 |
|---|---|---|---|---|---|
| **gsplat** `rasterization_2dgs`（arXiv 2409.06765） | 2DGS 30k iter 总时间：Inria 22m16s → gsplat 15m44s（无正则）；22m06s → 16m44s（normal+dist 正则）；显存 3.73→3.70 GB（RTX 4090，MipNeRF360 平均，[docs](https://docs.gsplat.studio/main/tests/eval.html)）。约 1.3–1.4× | PSNR 28.73→28.76（无正则）；28.05→27.80（正则，**−0.25 dB**） | Apache-2.0，2026-09 仍在维护 | **是**，输出 colors/alphas/normals/normals_from_depth/distort/median depth，支持 `packed`、`sparse_grad`、`absgrad`、`depth_mode` | 输入只需 viewmat+Ks+参数，相机位姿由调用方给，吻合；不对 Ks 可微（本项目不需要）。packed/sparse_grad 在 2DGS 上的速度数字**未查到** |
| gsplat 3DGS `rasterization` | 30k：3DGS 26.19 min/9.0 GB → gsplat 19.39 min/5.6 GB（A100，MipNeRF360）；absgrad 18.10 min，mcmc 15.42 min | 28.95→29.00；absgrad 29.11；mcmc 29.18 | 同上 | 否 | 需换表示（R2） |
| **Taming 3DGS**（SIGGRAPH Asia 2024，arXiv 2406.15643） | 预算模式 T&T 7 m、MipNeRF360 11 m（RTX A4500）；称比 gsplat v1.0 快 1.5–2×。消融：去掉 per-splat backward，Truck 7→14 m、Train 9→17 m（**backward 单项约 2×**）；去掉「高阶 SH 每 16 iter 更新一次」，Truck 7→9 m | T&T 23.95，MipNeRF360 27.31 | 性能优化部分 MIT，其余继承 Inria；2025-06 后少更新；README 称已并入 Inria 官方仓库 | **否**，2DGS 移植**未查到** | 机制直接对准本项目最大单项（backward）；需自写 surfel 版 per-splat backward |
| Speedy-Splat（CVPR 2025，arXiv 2412.00578） | 渲染 FPS 134→898（6.71×）；训练时间 23.2→15.7（1.47×，**单位在所见摘录中未注明**），RTX A5000 | MipNeRF360 具体值未查到 | 许可 NOASSERTION（疑似 Inria 派生，未核） | 否 | 主要靠剪枝到 0.28 M 点；本项目点数仅约 2–4 万，收益机制不对应 |
| 3DGS-LM（arXiv 2409.12892） | 称比 3DGS 快 20%（A100）；Taming 328→324 s | — | Inria + 自有许可 | 否 | 两阶段离线流程，不适合在线 |
| DashGaussian（CVPR 2025，arXiv 2503.18402） | MipNeRF360：3DGS 18.31 min、Taming 5.51、Dash+Taming 3.23 min（GPU 型号未查到） | 27.92 | 仓库与许可**未查到** | 否 | 依赖对固定训练集的分辨率/点数调度，与流式帧不直接对应 |
| Turbo-GS（arXiv 2412.13547） | MipNeRF360 4K：3DGS 113 m → 24 m（A100） | 26.80 | 仓库未查到 | 否 | 「只渲染部分像素」思路可借鉴（需改训练语义） |
| Mini-Splatting2（arXiv 2411.12788） | 称 3× 优化加速、4× 更少高斯（RTX 3090） | — | Apache-2.0，2025-02 | 否 | 加速来自点数控制，本项目点数已少 |
| FlashGS（arXiv 2408.07967） | 渲染 7.2× 平均（RTX 3090） | — | MIT | 否 | **仅前向**，对 backward 主导的训练无效 |
| StopThePop、Faster-GS | 未查 | — | — | — | — |

### 3.2 LiDAR-视觉 GS 建图/SLAM

| 系统 | 自报速度（硬件，口径） | 质量 | 开源/许可 | 表示 | 输入与适配 |
|---|---|---|---|---|---|
| **Gaussian-LIC2**（arXiv 2507.04004） | Bell_Tower_01（150 s 序列）总处理时间：4090 90 s / 3090 128 s。**加速消融**（4090/3090，s）：全开 90/128；去 per-Gaussian backward 145/207；去 sparse Adam 126/180；去 separated SH 98/139；去高效 SSIM 102/146；去 tile culling 109/156；全关 234/335 | PSNR 25.51（同表 Gaussian-LIC 25.36、GS-LIVM 21.05） | 仓库/会议**未查到** | 3DGS | 连续时间 LIC 因子图自带位姿；**唯一给出在线 LiDAR-GS 系统内逐项加速消融的来源**，最大两项为 per-Gaussian backward 与 sparse Adam |
| Gaussian-LIC（arXiv 2404.06926） | f0 序列（105 s）：带加速 105 s vs 无加速 198 s（RTX 3090）；MonoGS 387 s | 29.89（MonoGS 21.42） | github.com/APRIL-ZJU/Gaussian-LIC，**未检测到许可证**，2026-08 有更新 | 3DGS | 使用与 Taming 相同的 per-Gaussian backward + tile culling；位姿来自自身 LIC 里程计 |
| GS-LIVO（arXiv 2501.08672） | 每帧总处理 <100 ms（10 Hz），每帧约 10 iter；HKisland03 82.8 ms、HKairport01 93.2 ms（RTX 4090）；Jetson Orin NX 256×216、窗口 2 万高斯 | HKU01 25.34 dB / 82.5 s（3DGS 离线 26.22 / 2128.6 s） | 仓库仅 README/demo，未见源码，无许可证 | 3DGS | 与 FAST-LIVO2 同组、同数据集族；但用自身 IESKF 紧耦合，不接外部位姿；法线/2DGS 未查到 |
| GS-LIVM（arXiv 2410.17084） | 建图时间=序列时长（hku_campus_seq_00 202 s/202 s），RTX 4060 Laptop 8 GB，120 万高斯 2495 MB | 在线 22.43 vs 离线 3DGS 27.83 | GPL-3.0，2025-12 | 3DGS | 体素 GPR 稠密化 LiDAR；GPL 传染性需注意 |
| LIV-GaussMap（arXiv 2401.14857） | 14m25s 总训练，渲染 43 FPS（RTX 4090） | 32.787 | 无许可证，2024-09 后停更 | 3DGS（混合） | 离线式精修，不是在线增量 |
| LVI-GS（arXiv 2411.02703） | 每帧速度未查到（plan §12.8.2(3) 记 ~105 iter/关键帧、~3 s/关键帧，来源未在本轮复核） | — | 仓库未查到 | 3DGS | — |
| Splat-LOAM（arXiv 2503.17491） | 建图 FPS 仅图示，数字未查到（RTX 4090） | — | BSD-3，2025-11 | **2D 高斯** | 纯 LiDAR、球面投影，无相机，不吻合 |
| LiV-GS（arXiv 2411.12185） | 「7.98 FPS」（硬件未查到） | — | 未查到 | — | — |
| MM-Gaussian（arXiv 2404.04026） | 未查到 | — | — | 3DGS | — |

### 3.3 许可证【来源】

本项目当前用的 `diff-surfel-rasterization` 与 Inria `diff-gaussian-rasterization` 同为 Inria/MPII Gaussian-Splatting License（非商业），本地 `submodules/diff-surfel-rasterization/LICENSE.md` 可核【事实】。gsplat（Apache-2.0）与 Taming 的优化部分（MIT）是宽松许可替代。

---

## 4. 建议路线

**差距【事实】**：rb_diag030 吞吐 13.03 it/s，fps_log 非零行中位 16.1（28 行中 8 行为 0，即 bag 无输入时段）。要让吞吐达到 18 it/s，约需 1.38×。若空闲占比不变，相当于每迭代耗时缩减约 28%（插桩口径，中位 47.6→约 34 ms）。【未验证】

### 路线 1：gsplat `rasterization_2dgs` 替换 diff-surfel-rasterization（保持 2DGS）

- **收益依据【来源】**：gsplat 官方 2DGS 评测，同为 MipNeRF360 30k iter，总训练时间 22m16s→15m44s（无正则）、22m06s→16m44s（有正则），RTX 4090。这是总离线时间，不是在线 it/s，而且其中包含了 SSIM/优化器等非光栅耗时，**不能换算成本项目的倍数**。
- **本项目可作用面【事实】**：光栅前向+反向的 GPU 中位约 17.0 ms（4.5+12.5），约占 iter_total 的 36%。即使光栅部分整体快 1.4×，也只省约 4.9 ms，即 iter_total 中位 47.6→42.7 ms（−10%）。单靠这一条不够 1.38×。【未验证：线性外推】
- **代价**：2 个训练路径文件（`gaussian_renderer/__init__.py`、`train_slam.py`），外加安装 gsplat（新依赖，需固定版本，并需编译 CUDA 以匹配 torch 2.7.1+cu118）。8 个读 2DGS 输出的脚本只要保持键名就不用改。
- **风险**：①`means2d` 梯度与 `radii` 的定义不同，densify 梯度阈值 0.0002 的等效尺度可能改变。若要重标定，**需要解除「不改 densify 阈值」边界**，否则只能做到语义近似；②深度/法线/distort 的数值定义需要做 M1 等价检验（rasterizer 反向本身非 bitwise 可复现，见 O4c 报告）；③有正则时 PSNR 自报 −0.25 dB；④许可证由 Inria 非商业变为 Apache-2.0，属于正面变化。
- **离线小实验（不执行）**：从已有 run 存出的 ply 或 checkpoint（约 2.3 万高斯）加载，取 `output/s6/r3q0_ctl001/replay` 中 20 个相机（320×240），两个后端分别做 200 次 forward+`loss.backward()`（L1+SSIM+深度 Huber，与训练同构），用 CUDA event 记 fwd/bwd 中位，并比较 RGB/depth/normal 的逐像素误差与 `means2d.grad` 范数分布。只需单卡几分钟，不涉及 ROS。若 bwd 中位降幅 <20%，此路线不再继续。

### 路线 2：削减训练循环中与光栅无关的每迭代开销（不换后端）

- **收益依据【事实，仅本项目日志】**：render_post 中位 5.68 ms（`depth_to_normal` 与 allmap 拆分），余项中位 8.05 ms（mask 2.43、postgt 2.13、depthloss 1.09、lidarprep 0.68 ms 等），两者合计约 13.7 ms，约占 29%。当前配置下 `lambda_dist=0` 恒成立，`lambda_normal` 在 iter≤7000 时为 0（`train_slam.py:3147-3150`），但 `surf_normal` 仍在每迭代计算（`gaussian_renderer/__init__.py:263`），normal/dist 损失也照常构图。另有 `sub_sync_count` 中位 3 次/iter。**无外部来源**；能省多少要等实测，例如跳过 `depth_to_normal` 能省多少未测。【未验证】
- **代价**：1–2 个文件，改动最小，不新增依赖。
- **风险**：属于「数值不变的条件跳过」，但 TensorBoard/`training_report` 仍要读 `surf_normal`（`train_slam.py:1731`），需要按需计算。另外 O4c 的教训是：host 侧缩短不一定转化为吞吐（GPU 队列重叠）。**不需要解除任何边界**。
- **离线小实验（不执行）**：用固定 replay（`--offline_replay_dir`）跑 A/B 两臂，各 2 次，开 `--enable_timing_detail`。B 臂对 `lambda_normal==0 and lambda_dist==0` 的迭代跳过 `depth_to_normal` 和对应损失构图。比较 iter_total 中位、吞吐，以及 iter1000 留出 PSNR 是否位于噪声包络内。判据沿用 O4c 的三层门槛（M1/M2/M3）。

### 路线 3：把 Taming / Gaussian-LIC 的 per-splat（per-Gaussian）backward 移植到 surfel 光栅器

- **收益依据【来源】**：Taming 消融中，去掉 per-splat backward 后 Truck 7→14 m、Train 9→17 m（约 2×，RTX A4500，离线总时间）。Gaussian-LIC2 是在线 LiDAR-GS 系统，消融中去掉 per-Gaussian backward 后总处理时间 90→145 s（4090）/128→207 s（3090），约 1.6×。两者都针对本项目最大的单项 backward（中位 12.5 ms）。
- **代价**：要改 `submodules/diff-surfel-rasterization` 的 CUDA backward kernel（2DGS 的 backward 包含射线-surfel 求交梯度与 3D 中心投影近似项，plan §12.8.3(C)），Python 层零改动。**2DGS 版移植未查到**，属于新增 CUDA 工程。工作量最大，风险也最高。
- **风险**：数值等价难证明（atomic 改为 warp shuffle 后累加顺序不同）；在 2–4 万高斯、320×240 的小规模下，per-splat 并行的收益可能远小于论文的百万点规模【未验证】。同一消融中的 sparse Adam（LIC2 126 vs 90 s）在本项目对应 masked adam，已判速度中性；optimizer 只占 2–4%，**不建议重复**。「高阶 SH 每 16 iter 更新一次」（Taming，Truck 7→9 m）以及 separated SH（LIC2 98 vs 90 s）**都需要解除「先不考虑 SH」边界**，需要用户裁定。
- **离线小实验（不执行）**：先不写 kernel，只做可行性度量。用路线 1 的同一个 ply+20 相机基准，记录 `diff-surfel-rasterization` backward 中位，以及每 tile 的平均 splat 数/像素数，以此判断是否处于 per-pixel backward 的 atomic 争用区间（Taming 的加速前提）。若 backward 随可见点数近似线性、且每 tile 的 splat 数少，就不继续这条路线。

**组合判断【未验证】**：路线 1（约 −10%）加路线 2（作用面约 29%）合起来才有可能接近 −28%；路线 3 是唯一单独就可能够数的方案，但代价最高。

### 不建议：换表示 2DGS→3DGS（R2）

3 个训练路径文件加 8 个下游脚本，会丢失 surfel 法线与 TSDF 网格评测，而且 Stage 1–6 的全部已验收数字都会失去可比性。plan §12.8.3(C) 引用的「2DGS 训练慢 15–50%」是表示层面的差距，但这里得到的仍只是外部离线口径，不能直接换算为本项目的收益。

---

## 5. 未查到 / 未验证汇总

- 未查到：gsplat 2DGS 在 packed/sparse_grad 下的速度数字；任何 2DGS 版 per-splat backward；DashGaussian 仓库与 GPU 型号；Turbo-GS 仓库；Gaussian-LIC2 仓库与会议；GS-LIVO 源码与许可证；LVI-GS 每帧速度；LiV-GS 硬件；MM-Gaussian 速度；Splat-LOAM 建图 FPS 数值；Speedy-Splat 训练时间单位。未检查：StopThePop、Faster-GS、Photo-SLAM、RTG-SLAM、GS-ICP SLAM、CG-SLAM。
- 未验证：第 1.3 节与第 4 节中的一切 ms→it/s 线性外推；插桩 run 与未插桩 run 之间的差异；外部加速比能否迁移到 6 GB/2–4 万高斯/320×240 的规模。
