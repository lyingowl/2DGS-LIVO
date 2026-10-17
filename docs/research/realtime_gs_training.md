# 实时在线 Gaussian-Splatting 训练调研

> 目的：回答一个问题——已发表的系统到底做了什么才跑到实时（尤其是 ≥30 Hz 的在线训练/建图），其中哪些对我们的 **6 GB RTX 3060 + 2D surfel 表示** 是可迁移的。
>
> 约束：本文只引用**实际抓取并读到摘要/正文**的来源。仅见标题、或只见搜索摘要而未能读到原文的数字，一律隔离在 §9「未核实清单」中，不作为论据。
>
> 作者：子智能体 `realtime-gs-research`。本文为调研文档，**不修改任何代码，不触碰 plan.md / review.md / docs/stage6/**。

---

## 1. 范围与方法

**范围**：GS-SLAM 与 3DGS 训练加速两个方向。前者给"系统级如何达到实时"的证据，后者给"单次迭代如何变便宜"的证据。两者都需要，因为我们的瓶颈读数同时牵涉"帧率"和"单迭代耗时"。

**方法**：
1. 先读本仓库自己的诊断（`docs/stage6/s6_timing_diagnosis.md`）与本轮诊断的原始产物（`docs/stage6/s6_run_diag001_raw_results/`），确定我们需要对比的到底是哪个量。
2. 检索后，对每个拟引用的 arXiv 编号，逐一 `curl` 其 `/abs/` 页面，核对**标题与编号是否匹配**、记录 v1 提交日期、抓取摘要原文。
3. 对涉及关键机制或关键数字的论文，再抓 `/html/` 正文，逐字提取硬件配置、表格数值、机制描述。
4. 任何未能通过第 2 步的编号，无论搜索摘要里说了什么，都不进入正文。

**方法学教训（值得记录）**：本次检索中出现了多个**编号与标题不匹配**的候选。例如 `2403.17888` 在搜索结果里被标为 "Taming 3DGS"，实际抓取后是 **2DGS**（我们的上游方法本身）。若不做这一步核对，会把错误编号写进文档。此外还有一批**日期不合常理**的编号（2026 年提交），已全部剔除。

---

## 2. 已发表系统里的"实时"到底指什么

这是本文最需要先说清楚的一点：**"实时"在 GS-SLAM 文献里至少有四种互不相同的含义，混用会让 30 Hz 这个目标失去参照。**

| 口径 | 含义 | 典型来源 | 典型数量级 |
|---|---|---|---|
| ① 渲染帧率 | 仅有地图时，渲染一帧新视角的速度 | SplaTAM 摘要"400 FPS"；Photo-SLAM 表 1 "Rendering FPS" 列 | 10²–10³ FPS |
| ② 跟踪帧率 | 位姿估计的帧率（不含建图） | Photo-SLAM 表 1 "Tracking FPS" 列 | 17–42 FPS |
| ③ 单迭代耗时 | 一次建图优化的墙钟时间 | SplaTAM 表 6 "Tracking/Mapping /Iteration" | 19–166 ms |
| ④ 整系统帧率 | 每秒处理多少个输入帧，含跟踪+建图 | FGS-SLAM 摘要 36 FPS；GS-ICP 摘要 107 FPS | 36–107 FPS |

**关键证据**：Photo-SLAM（arXiv 2311.16728，v1 2023-11-28）正文表 1 在 Replica RGB-D 上**分列两个 FPS**：

| 配置 | Tracking FPS | Rendering FPS | GPU 显存 |
|---|---|---|---|
| Ours（台式机，RTX 4090 24GB） | 42.485 | 1084.017 | 5 GB |
| Ours（Jetson AGX Orin） | 17.926 | 116.395 | 4 GB |

同一篇论文，同一个方法，"渲染 1084 FPS"和"跟踪 42 FPS"并存；换到嵌入式平台后**跟踪掉到 17.9 FPS（低于 30）而渲染仍有 116 FPS**。这说明：①渲染帧率对"能否 30 Hz 在线建图"几乎没有指示性；②嵌入式平台上真正的限制在跟踪/系统侧，不在光栅化。

> 对我们的意义：**我们的 gate 是"主循环 ≥30 FPS"（即口径④，整系统），不是口径①。**引用文献时若拿渲染 FPS 对比主循环 FPS，是错误的对齐方式。

**FGS-SLAM（arXiv 2503.01109，v1 2025-03-03）** 在这一点上表述最清楚，正文明确写：评价系统实时性时"use the overall system frame rate (FPS) rather than the rendering speed or the speed of individual components"（用整系统帧率，而非渲染速度或各组件速度）。摘要给"average frame rate of 36 FPS on Replica and TUM RGB-D datasets"，硬件为 **RTX 4090 24GB**。

**MonoGS++（arXiv 2504.02437，v1 2025-04-03）** 正文表 3（Replica/Room0）给出的正是口径③，且区分单进程/多进程：

| 方法 | Tracking /帧 | Mapping /帧 | FPS ↑ | ATE ↓ |
|---|---|---|---|---|
| SplaTAM | 3.13 s | 5.33 s | 0.115 | 0.31 |
| MonoGS | 1.47 s | 3.05 s | 0.445 | 0.47 |
| MonoGS（RGB 变体） | 3.40 s | 11.60 s | 0.152 | 5.87 |
| Ours（多进程） | **0.067 s** | **0.27 s** | **2.48** | 0.20 |

注意 Ours 这一行在表中带"单进程 ✓"标记，作者随后说明表中基线"all utilize multi-process"（多用多进程）——**即这是一次跨进程模型的比较**。MonoGS++ 由 AMD 研究者完成，摘要把 5.57× 的 FPS 提升归因于相对 MonoGS 的整体改进。

**SplaTAM（arXiv 2312.02126，v1 2023-12-04）** 正文表 6（Replica/R0，RTX 3080 Ti）给口径③，并自曝一个重要的公平性细节：

| 方法 | Tracking /迭代 | Mapping /迭代 | Tracking /帧 | Mapping /帧 | ATE (cm) |
|---|---|---|---|---|---|
| NICE-SLAM | 30 ms | 166 ms | 1.18 s | 2.04 s | 0.97 |
| Point-SLAM | 19 ms | 30 ms | 0.76 s | 4.50 s | 0.61 |
| SplaTAM | 25 ms | 24 ms | 1.00 s | 1.44 s | 0.27 |
| SplaTAM-S | 19 ms | 22 ms | 0.19 s | 0.33 s | 0.39 |

正文紧接说明：SplaTAM 每次迭代渲染**完整 1200×980（约 1.2 M 像素）**用于跟踪和建图的损失，而其他方法每次迭代只用 200×200（跟踪）与 1000×1000（建图）像素。**换言之 SplaTAM 的 24 ms 建图迭代是在比对手大得多的渲染预算下取得的**；摘要里的 "400 FPS" 是 876×584 分辨率下的纯渲染速度，与迭代耗时不是一个量。

---

## 3. 我们的读数 vs 文献读数

### 3.1 我们的实测（来源：`docs/stage6/s6_timing_diagnosis.md`，run_diag001）

| 片段 | 中位数 | 占 total 中位数 |
|---|---|---|
| render（含 loss/掩膜，现有计时无法细分） | 39.5 ms | 70.5% |
| optstep | 11 ms | 19.6% |
| backward | 4 ms | 7.1% |
| wait / densify / dynprune | ≈0 | ≈0 |
| total | 56 ms | — |
| iter_ms 滚动均值 | 69.0 ms | （13.0 ms 为 step 后处理） |

原文已登记的口径警告必须一并继承：全部为**主机侧粗粒度 Python 墙钟区间，无 CUDA 同步**；70.5% 是**两个中位数之比**，不是同一次迭代的累计占比。

### 3.2 我们的实际运行配置（本轮从原始产物核实）

这些数字对下面的比较至关重要，此前诊断报告未把它们与耗时放在一起看：

| 项 | 值 | 来源 |
|---|---|---|
| 渲染分辨率 | **320×240**（标定 640×480，scale 0.5） | `train_stdout.log`：`scale=(0.5000, 0.5000) renderer fx=303.8989` |
| 实际像素数 | 76,800 | 由上推算 |
| 高斯总数 | 42,335 → 42,398 | `train_stdout.log` 的 `[POINTS]` 行 |
| 可见高斯数 | **6,385 – 8,639（15%–20%）** | 同上 |
| GPU 显存占用 | 1,849 – 2,035 MiB | `gpu_mem.csv` |
| SH 阶数 | `sh_degree = 3` | `arguments/__init__.py:49` 默认值 |
| 跟踪来源 | 外部里程计（FAST-LIVO2，话题 `/aft_mapped_to_init`） | `ros_bridge.py:22` |

### 3.3 对照：我们的 70/20/7 与文献的经验相反

**Taming 3DGS（arXiv 2406.15643，v1 2024-06-21）** 正文 §4 给出对 3DGS 训练迭代的时间分解结论（原文）："throughout the training routine, backpropagation of gradients is the dominating bottleneck, closely followed by Adam optimizer updates as the number of Gaussians increases."（整个训练过程中**反向传播是主导瓶颈，Adam 更新紧随其后**。）硬件 RTX A4500。

即文献的离线 3DGS 经验是 **backward 主导、Adam 次之**。而我们实测是 **render 70.5% / optstep 19.6% / backward 7.1%**——backward 反而最小。

结合 §3.2 的配置，这个倒置**不可能是真的光栅化开销**：

- 76,800 像素、约 7 K 可见 splat，对任何现代 GPU 都是极轻的负载。SplaTAM 在 RTX 3080 Ti 上用 **1200×980（1.2 M 像素，是我们的 15.6 倍）**做建图渲染，迭代耗时 24 ms。我们 320×240 若真是光栅化受限，应远低于此。
- backward 只有 4 ms，而 42 K 高斯的 backward 在文献里恰恰是**最大项**。4 ms 这个数太小了。

**因此最合理的解释是计时口径问题，而非算法问题**：`render` 这个 39.5 ms 区间里包的很可能主要不是光栅化 CUDA 调用（`train_slam.py:2239`），而是同一区间内的主机侧 Python 工作——掩膜计算、LiDAR 深度绑定与重投影、多帧积分、动态体素更新、以及 SSIM 与其他损失项的组合（`train_slam.py:2236–2595`）。因为**没有 CUDA 同步**，光栅化的异步 kernel 会把时间"借"给紧随其后的主机侧代码，或反之。

> **本文最重要的一条结论**：我们的 70/20/7 分配**不能按字面接受**。在据它做任何优化决策之前，必须先补 CUDA 同步的子计时器把 `render` 段拆开（这正是并行进行的"补子计时器"任务的必要性所在）。文献对照在这里的作用是**证伪**，而不是提供目标值。

---

## 4. 降低 render + loss 成本

### 4.1 渲染分辨率调度

**DashGaussian（arXiv 2503.18402，v1 2025-03-24）** 摘要：把 3DGS 优化形式化为"逐步拟合训练视角中更高层级的频率分量"，据此提出**动态渲染分辨率**方案，并让基元数量增长与渲染分辨率同步；摘要给"accelerates the optimization of various 3DGS backbones by **45.7% on average** while preserving the rendering quality"。机制上与我们相关的点：早期迭代用低分辨率、后期升到全分辨率，省的是**前期的光栅化与梯度计算**。

**Turbo-GS（arXiv 2412.13547，v1 2024-12-18）** 摘要：提出 **dilated rendering**——"renders only a subset of pixels instead of the full image, significantly reducing computational costs"，配合 convergence-aware budget control。注意：我们只核实了摘要，**摘要未给百分比**。

**适用性判断**：两个方法的方向都对（降低每次迭代的像素预算），但我们的处境与它们不同——我们**已经在 320×240**，且已有 scale 0.5。分辨率再降（如 256×192）收益是平方级的但会直接伤精度，而它们论文里的收益是在 1200×980 这类高分辨率设置下取得的。**这条的可用余量比论文语境小得多**，属于"可试但期望值要下调"。

### 4.2 光栅化内部的剔除与负载均衡

**AdR-Gaussian（arXiv 2409.08669，v1 2024-09-13）** 摘要：把 Render 阶段的部分串行剔除**前移到 Preprocess 阶段以实现并行剔除**，采用自适应半径收窄每个高斯要渲染的像素范围，并引入像素线程负载均衡（把重负载像素的信息压缩、轻负载像素的信息增强）。摘要结论只写"significantly improve the Gaussian Splatting rendering speed"，**未给数字**（搜索结果里流传的"310%"未能在摘要或正文中核实，见 §9）。

**LiteGS（arXiv 2503.01199，v1 2025-03-03）** 摘要给出三层协同设计：低层"warp-based raster"减少梯度归约开销；中层基于 **Morton 编码的动态空间排序**，构成 Cluster-Cull-Compact 流水以改善数据局部性、减少 cache miss；顶层基于不透明度梯度方差的稠密化判据。摘要称"accelerates the original 3DGS training by **up to 13.4x** with comparable or superior quality"。

**适用性判断**：注意 **LiteGS 的 13.4× 是相对原始 3DGS 的离线训练**（数十分钟级），不是我方 56 ms 迭代的乘数。这类"系统级重写 CUDA 光栅化器"的工作对我们成本极高——我们是自定义的 `diff_surfel_rasterization`（2D surfel，非 3DGS 上游光栅化器），**移植代价远超收益**。其中**唯一低风险可摘取的是 Morton 编码空间排序**这一数据布局想法。

### 4.3 损失项本身

**Taming 3DGS** 正文 §4.2 提到 3DGS 的损失计算包含 SSIM 求值，属于每次迭代的固定开销。我方 `train_slam.py:2508–2510` 确实为 `(1-λ)·L1 + λ·SSIM`，且 `render` 区间内还叠了 normal / dist / LiDAR Huber 深度损失（`train_slam.py:2517–2552`）。

**这是纯代码事实，无文献数字可引**：把 SSIM 换成按步数调度的稀疏求值、或对损失项做分批，是**不需要论文支撑就能做**的常规手段。但**在 §3.3 的计时问题解决之前，不应据此下单**——我们还不知道 39.5 ms 里损失占多少。

---

## 5. 降低 optimizer / backward 成本

这是文献证据最扎实、与我们的数字最直接对应的一节。

### 5.1 分批 SH 更新（Taming 3DGS）——本节最强证据

Taming 3DGS 正文 §4.2 的关键论断（逐字）："Fig. 3(a) reveals the significant time spent on Adam updates as the number of Gaussians increases. Of these updates, **SHs—48 out of 59 optimized per-Gaussian attributes—are responsible for the vast majority.**"（在 Adam 更新中，**59 个可优化逐高斯属性里有 48 个是 SH，它们占了绝大部分开销**。）做法：**把第 0 带以外的所有 SH 带改为分批更新调度，每 16 次迭代才做一步 Adam**；实现上为分批 SH 更新加**独立优化器**，SH 学习率调到 4×（0.001），不透明度学习率减半（0.025）。

**与我方的对应关系非常直接**：`arguments/__init__.py:49` 默认 `sh_degree = 3`，即每个高斯有 16 个 SH 系数 × 3 通道 = **48 个 SH 属性**，正是 Taming 指认的"48 of 59"。我们的 optstep 中位数是 **11 ms**。

摘要层面的可引用结论是 4–5× 的模型大小与训练时间缩减；§4.2 的 48/59 与"每 16 迭代一次"是**正文机制**，非摘要数字。混合两处需注明来源层级（本文已如此处理）。

### 5.2 选择性 / 掩膜 Adam——证据比想象中弱，需谨慎

先把归属链说清楚，因为这里容易出错：

- **Taming 3DGS 正文中没有"selective Adam"或"sparse Adam"这个说法。** 我逐字检索了其 HTML 正文，`Selective` 命中 0 次，`Sparse` 命中 0 次。它做的是**分批 SH 更新**（§5.1），不是按可见性掩膜更新。
- **"sparse adam"的实际可引用出处是 gsplat 的 PR #432**（经 GitHub API 核实：标题 `Selective Adam`，2024-09-30 创建，**2024-10-02 合并**）。其 PR 正文自述："This is the same as the sparse adam described in the Taming3DGS paper. Right now the non-zero radii gaussians are optimized. Hence the flag `visible adam`…"——即**该 PR 把机制归因给 Taming 论文，但归因本身出自 PR 而非论文**。这是一条二手归因，应如实标注。

PR #432 正文给出的实测表（bicycle 场景、7000 迭代、RTX 3080 Ti）：

| | Adam | PyTorch Sparse Adam + Packed | Selective Adam | Selective Adam + Packed |
|---|---|---|---|---|
| 时间 | 3m 16s | 3m 16s | **2m 28s** | 2m 37s |
| 高斯数 | 2,642,634 | 2,234,936 | 2,325,614 | 2,337,493 |

**如何读这张表**：3m16s → 2m28s 约合 **24%** 加速。但作者的免责声明必须一起读——他明写"it leads to a different number of gaussians and slightly different evaluation metrics"（**高斯数量不同、指标也略有不同**），且是"briefly evaluated"（简要评估）。表里四种配置的高斯数从 223 万到 264 万不等，**这不是受控对比**。作者另称"speed-up should be higher and more noticeable with higher number of iterations"（迭代越多、高斯越多，加速应更明显）。

**与我方的关系（重要）**：我们**已经有** `scene/masked_adam.py` 的 `MaskedAdam`，`step()` 接收 `visible_mask` 只更新掩膜内的参数。而 §3.2 实测我们的**可见比例仅 15%–20%**——意味着 80%–85% 的高斯本次迭代不需要任何更新。机制上这是一个大杠杆。

但必须诚实地加两条限制：①PR #432 是在 **260 万高斯**规模上测的，我们是 **4.2 万**，规模差 60 倍，其 24% 不能外推；②该 PR 的对比非受控（见上）。**因此这条的正确表述是"机制高度契合、但量化收益在本规模下未知"，而不是"能省 24%"。**（另外值得并行确认：我们的 `--use_masked_adam` 开关当前是否实际启用、以及掩膜路径是否真的跳过了 SH 张量的读写——这属于代码问题，超出本文范围。）

### 5.3 反向传播本身

Taming 3DGS 的 §4.1 走的是 per-splat 并行化反向传播的路线（正文提及与并发工作 DISTWAR 的比较）。这类改动需要重写光栅化器的 backward kernel。**对我们（自定义 2D surfel 光栅化器）属于高成本、高风险**，且 §3.3 显示我们的 backward 读数只有 4 ms、很可能被低估，**优先级应排在计时修复之后**。

---

## 6. 稠密化与增量地图更新

### 6.1 不要稠密化：从稠密初始化开始

**EDGS（arXiv 2504.13204，v1 2025-04-15）** 摘要：反对 3DGS 从稀疏 SfM 初始化再反复 split/adjust 的长优化路径，改为"**eliminate densification with a one-step approximation of scene geometry using triangulated pixels from dense image correspondences**"——用稠密图像对应关系三角化像素，一步得到场景几何的粗近似，使每个高斯一开始就有较好的颜色、尺度、位置。摘要称这"providing each Gaussian with well-informed color, scale, and position"。

**与我们特别相关的一点**：我们**本来就不是**在稀疏 SfM 上跑——我们的高斯是从**首帧 LiDAR 点云** bootstrap 的（`PointCloudProvider`），并且后续可扩展。**即我们已经在"稠密/几何先验初始化"这条路上**，EDGS 的核心主张对我们而言是既成事实而非改进空间。这条应当**降级**。

### 6.2 全局到局部的稠密化 + 动态剪枝

**Decomposing Densification（arXiv 2507.20239，v1 2025-07-27）** 摘要：分析了 split 与 clone 在"细节保留 vs 计算效率"上的不同角色，提出 global-to-local 稠密化策略（先保证全局覆盖、再做局部细化）；配套一个"基于 2D 图像能量密度逐步提高分辨率"的框架（**与 §4.1 的分辨率调度同源**），并**动态剪枝不必要的基元以加速训练**。摘要结论："achieving **over 2x speedup** with fewer Gaussian primitives and superior reconstruction performance"。

**CL-Splats（arXiv 2506.21117，v1 2025-06-26）** 摘要：面向动态场景的增量更新——用 change-detection 模块把场景切成"已更新"与"静态"两部分，**只对变化区域做局部优化，避免整场重算**，并支持历史场景状态的存储与恢复。

**FGS-SLAM（arXiv 2503.01109）** 的稀疏+稠密双图思路（正文）：稀疏图支撑 GICP 跟踪、稠密图负责渲染质量，"**both sparse and dense maps share computational resources, leading to unified optimization without additional computational cost**"，且在**频率域**做自适应稠密化以加速收敛。

**适用性判断**：CL-Splats 的"只更新变化区域"与我们已有的 `DynamicVoxelMap` / 动态掩膜逻辑**思想重合**；真正可借鉴的是把"局部优化范围"从**体素/掩膜**推进到**优化器状态与损失计算范围**——即变化区域之外的高斯不只是被掩膜掉，而是完全不参与 backward 与 Adam。这与 §5.2 的掩膜 Adam 是同一个机制的两面。

### 6.3 解耦 / 异步流水线

这是**文献里最普遍**的做法，也是对我们**最需要重新审视**的一条。

| 系统 | 跟踪方式 | 与建图的关系 | 整系统速度 |
|---|---|---|---|
| Photo-SLAM (2311.16728) | ORB-SLAM3 特征 | 解耦 | 42.5 FPS (4090) / 17.9 FPS (Jetson) |
| FGS-SLAM (2503.01109) | GICP | **并行线程**，共享高斯数据 | 36 FPS (4090) |
| RGBD GS-ICP SLAM (2403.12550) | G-ICP | **耦合**（单一共享地图），但速度近似解耦方案 | **"up to 107 FPS (for the entire system)"** (4090) |
| MonoGS++ (2504.02437) | 在线 VO 生成稀疏点云 | 单进程多线程 | 跟踪 0.067 s / 建图 0.27 s per frame |

**RGBD GS-ICP SLAM（arXiv 2403.12550，v1 2024-03-19）** 值得单独看，因为它的论点直接驳斥了"必须解耦才能快"的假设。正文原话：G-ICP 跟踪可直接复用 3DGS 地图的高斯表示，**不需要后处理**；"our approach is a **coupled** approach that shares a single map during tracking and mapping processes, while **maintaining fast tracking speed akin to decoupled approaches**."同时正文批评基于光度误差的跟踪（点名 GS-SLAM、SplaTAM、MonoGS）"still suffer from tracking speed"。硬件：Ryzen 7 7800X3D + RTX 4090 24GB。

**对我们的关键含义**：**我们的系统已经是解耦的**——跟踪由外部 FAST-LIVO2 提供里程计（`ros_bridge.py:22`，话题 `/aft_mapped_to_init`），训练循环只做建图。即 §6.3 这一整条是**我们已经在用的**，而不是待引入的改进。文献在这里的用途反过来：它说明**解耦并不能自动带来 30 Hz**（Photo-SLAM 在 Jetson 上解耦仍只有 17.9 FPS）。

同时，GS-ICP 的 G-ICP 思路提示了另一个方向：**如果我们将来需要把跟踪纳入同一地图，几何式跟踪（ICP）比光度式跟踪更省时**。但这是我方当前架构之外的选项。

---

## 7. 隔离与测量方法学（CUDA 同步 vs 墙钟）

文献普遍**不报告**其计时是如何测量的，这是一个需要我们自己补的空白。从可核实的证据中能提取的方法学要点：

1. **口径必须声明**。FGS-SLAM 是少数明确声明口径的（正文写明用整系统帧率而非渲染速度或组件速度，见 §2）。SplaTAM 则通过正文补充说明渲染预算（1.2 M 像素 vs 200/1000 像素）来保证可比性——**这是一种"把预算写进论文"的诚实做法**，值得我们照搬到自己的诊断报告里。
2. **单进程 vs 多进程会改变比较对象**。MonoGS++ 表 3 中 Ours 单进程、基线多进程（见 §2）；这类跨模型比较下的"5.57×"不能直接读作算法优势。
3. **GPU 利用率与显存是两件事**。我们 `s6_run_diag001_raw_results/` 里存在 `gpu_mem.csv`（123 行，采样 `memory.used`，实测 1,849–2,035 MiB），但 `s6_timing_diagnosis.md` §6 的限制 6 记录"未采集 GPU 利用率/CPU 占用"。**两者不矛盾**：我们有**显存**采样，没有**利用率**采样。这一点在后续引用时不要混说。（我未修改 stage6 文档，仅在此登记。）
4. **约 52.24 s 的 `[TIMING]` 缺口**（T1+55.027s → T1+107.272s，源自 iter1000 评估停顿）说明：任何基于日志行计数的统计都会被停顿污染。文献中未见对此类缺口的处理规范。

**对 FAST-LIVO2 隔离测试的直接输入**（供并行的隔离实验任务参考，非本文结论）：
- 需要一个**同 bag、同参数、仅切换 FAST-LIVO2 存在与否**的对照。注意去掉 FAST-LIVO2 会同时拿掉里程计输入，因此对照应至少分三种情形：①两者同跑（现状基线 14.1/14.4 Hz）；②FAST-LIVO2 运行但不发训练所需话题（纯 GPU 竞争，无功能影响）；③FAST-LIVO2 完全停止（GPU 独占 + 里程计缺失）。
- 隔离变量不止 GPU：FAST-LIVO2 的 LiDAR 预处理是 **CPU 密集**的，且我们的训练循环有大量主机侧 Python 工作（§3.3）。**必须同时采 GPU 利用率与 CPU 占用**，否则无法区分"GPU 竞争"与"CPU 抢占"。
- 应报告**同一次迭代内**的分段（需 CUDA 同步），而非分位数的比值（§3.1 已登记的口径缺陷）。

---

## 8. 适用性排序

按"证据强度 × 机制契合度 × 实施成本"综合排序。

> **前置条件（优先级高于下列全部）**：先补 **CUDA 同步的子计时器**把 `render` 段拆开。理由见 §3.3——我们的 70/20/7 分配与文献经验（backward 主导）相反，且 320×240 / 7 K 可见高斯 / 1.9 GB 显存这个配置下，39.5 ms 的"渲染"不可能是真的光栅化开销。**在拆开这 39.5 ms 之前，任何针对 render 段的优化都是在猜。**

| 排名 | 技术 | 依据 | 为什么适合我们 | 风险 / 限制 |
|---|---|---|---|---|
| **1** | **分批 SH 更新**（每 N 次迭代做一步 SH Adam） | Taming 3DGS 正文 §4.2（**正文机制**，非摘要数字） | `sh_degree=3` ⇒ 48/59 属性是 SH，**与论文指认的"绝大部分 Adam 开销"完全同构**；optstep 实测 11 ms 是仅次于 render 的第二项 | 论文给的是定性机制（"vast majority"），**未给独立的 optstep 百分比**；需自选 N 并验证质量 |
| **2** | **选择性 / 可见掩膜 Adam** | gsplat PR #432（⚠️ **二手归因**：PR 自称源自 Taming 论文，但该论文正文无此机制） | **我们已有 `MaskedAdam`**；实测可见率仅 15–20%，即 80–85% 的高斯本次无需更新 | PR 实测加速 ~24% 是在 **260 万高斯**上、且**非受控对比**（高斯数不同、作者自己声明指标有差异）；我们是 4.2 万，**收益未知** |
| **3** | **动态渲染分辨率调度 / dilated rendering** | DashGaussian 摘要 **45.7%**（摘要数字）；Turbo-GS 摘要（**无百分比**） | 直接作用于最大的 39.5 ms 段落（若它确为光栅化） | **我们已在 320×240**，且 SplaTAM 证明其耗时是在 1200×980 语境下测的；**余量远小于论文语境**，再降会伤精度 |

**值得记录但不建议现在做的**：
- **EDGS（免稠密化）**——我们已从 LiDAR 点云 bootstrap，**这条我们已经在做**。
- **解耦跟踪/建图**——我们**已经解耦**（外部 FAST-LIVO2）。Photo-SLAM on Jetson（17.9 FPS）证明解耦本身不保证 30 Hz。
- **LiteGS / AdR-Gaussian 类光栅化器重写**——需重写自定义 2D surfel 光栅化器，**成本远超收益**；其中只有 **Morton 编码空间排序**这一数据布局想法可低成本摘取。
- **per-splat 并行反向传播**——高成本重写，且我们 backward 读数（4 ms）可疑，**应等计时修复后再说**。

---

## 9. 未核实清单

**以下内容一律不得作为论据引用。**

### 9.1 仅见标题 / 正文未读（编号未通过核对）

| 编号 | 标题 | 状态 |
|---|---|---|
| 2403.17888 | （搜索结果标为 "Taming 3DGS"） | **编号与标题不匹配**——实为 2DGS。已弃用该编号。 |

### 9.2 日期不合常理、已整体剔除

检索中出现多个 **2026 年提交**的编号与会议（如 MLSys 2026 / CVPR 2026 / Pacific Graphics 2026），以及若干 `2601.*`、`2604.*`、`2605.*`、`2606.*`、`2607.*`、`2608.*`、`2609.*` 编号。这些超出本文可断言的时间范围，**全部不予采信**。

### 9.3 仅见搜索摘要、未能读到原文（不得引用其数字）

| 说法 | 来源性质 | 处理 |
|---|---|---|
| AdR-Gaussian "渲染速度 310%" | 仅搜索摘要 | 摘要与正文均未核实该数字；本文只写摘要实际有的"significantly improve" |
| Speedy-Splat "6.71×" | 仅搜索摘要 | 未核实，不引用 |
| HiGS "15.8×" | 仅搜索摘要 | 未核实，不引用 |
| SwiftGS "1.41×" | 仅搜索摘要 | 未核实，不引用 |
| TileGS "1.44×" | 仅搜索摘要 | 未核实，不引用 |
| TensorGS "FP16 1.65×" | 仅搜索摘要 | 未核实，不引用 |
| MonoGS "基础 3 FPS / 加速后 10 FPS（RTX 4090）" | 仅搜索摘要（GitHub README 抓取被拦截） | 本文改用 MonoGS++ 表 3 中**同表同硬件**的 MonoGS 数值 |
| SplaTAM "400 FPS 渲染 / 25 ms 跟踪 / 24 ms 建图（RTX 3080 Ti）" | 仅搜索摘要 | **已升级为已核实**：正文表 6 与该描述一致（见 §2），400 FPS 对应 876×584 |
| "Taming 3DGS 提出 selective/sparse Adam" | 搜索摘要 + PR 自称 | **已证伪并更正**：论文正文无此机制（`Selective`/`Sparse` 均 0 命中），可引用出处是 gsplat PR #432（见 §5.2） |

---

## 10. 来源

以下 URL 均经实际抓取（摘要页经 `curl` 解析标题/摘要/v1 日期；标注"正文"者另抓 `/html/` 并逐字提取）。

**已核实摘要 + 部分正文**

- SplaTAM — https://arxiv.org/abs/2312.02126 （v1 2023-12-04；正文：https://arxiv.org/html/2312.02126v1 ，表 6、§1）
- Photo-SLAM — https://arxiv.org/abs/2311.16728 （v1 2023-11-28；正文：https://arxiv.org/html/2311.16728v1 ，表 1、硬件与消融段）
- FGS-SLAM — https://arxiv.org/abs/2503.01109 （v1 2025-03-03；正文：https://arxiv.org/html/2503.01109v1 ，实现细节与并行线程段）
- RGBD GS-ICP SLAM — https://arxiv.org/abs/2403.12550 （v1 2024-03-19；正文：https://arxiv.org/html/2403.12550v1 ，§1、§3.1、实验设置）
- MonoGS++ — https://arxiv.org/abs/2504.02437 （v1 2025-04-03；正文：https://arxiv.org/html/2504.02437v1 ，表 3）
- Taming 3DGS — https://arxiv.org/abs/2406.15643 （v1 2024-06-21；正文：https://arxiv.org/html/2406.15643v1 ，§4、§4.1、§4.2、§5）

**已核实摘要（正文未读）**

- EDGS — https://arxiv.org/abs/2504.13204 （v1 2025-04-15）
- AdR-Gaussian — https://arxiv.org/abs/2409.08669 （v1 2024-09-13）
- LiteGS — https://arxiv.org/abs/2503.01199 （v1 2025-03-03）
- DashGaussian — https://arxiv.org/abs/2503.18402 （v1 2025-03-24）
- CL-Splats — https://arxiv.org/abs/2506.21117 （v1 2025-06-26）
- Decomposing Densification — https://arxiv.org/abs/2507.20239 （v1 2025-07-27）
- Turbo-GS — https://arxiv.org/abs/2412.13547 （v1 2024-12-18）
- BOGausS — https://arxiv.org/abs/2504.01844 （v1 2025-04-02）

**代码 / 实现来源**

- gsplat PR #432 "Selective Adam"（2024-10-02 合并）— https://github.com/nerfstudio-project/gsplat/pull/432 （经 GitHub API 核实标题/日期/PR 正文）

**本仓库内部来源**

- `docs/stage6/s6_timing_diagnosis.md`（分段中位数、口径警告）
- `docs/stage6/s6_run_diag001_raw_results/`：`train_stdout.log`（`[POINTS]`、scale、`[TIMING]`）、`gpu_mem.csv`、`slam_cfg.json`、`s6_run_meta.json`
- `arguments/__init__.py`（`sh_degree = 3`）、`ros_bridge.py`（`odom_topic`）、`scene/masked_adam.py`（`MaskedAdam`）、`train_slam.py:2236–2595`（render+loss 段结构）
