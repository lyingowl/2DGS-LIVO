# 近期实时 3DGS-SLAM 与动态物体处理调研

检索日期：2026-08-02。论文检索结果主要截至 2026-07-28；时间窗口按最近 6 个月计为 2026-01-29 至 2026-08-02。“实时”表示论文/项目明确使用 online 或 real-time 描述，除非特别注明，不代表在相同硬件和相同配置下可复现。当前方案上下文：以 FAST-LIVO2 前端发布的点云初始化 Gaussian，加速训练；通过光度误差识别并剔除振荡点/动态区域。

指标口径：PSNR 越高越好，SSIM 越高越好，LPIPS 越低越好；ATE RMSE 越低越好。FPS、运行时间、显存和 Gaussian 数量只有在原论文/README 明确给出时记录。不同数据集、分辨率、关键帧策略、优化迭代数和 GPU 下的数字不能直接横向排序；“未报告”表示本次核对的论文正文/README中没有找到，不表示方法没有该指标。

## 主题一：实时的 SLAM-3DGS 方法

### 相关工作列表

- **GLAM-SLAM（2026-07-23）**：特征式 SLAM 前端负责轻量跟踪，采用稀疏 anchor grid、基于极线约束的 flow densification 和空间分解，将大场景划分为局部子场景。适用 KITTI、Oxford RobotCar、Málaga 等长序列户外场景，单目，论文明确称 real-time。与当前方案相同点是在线前端提供几何/位姿基础并避免完全依赖离线 COLMAP；不同点是其核心是单目特征跟踪和结构化 anchor，而当前方案直接使用 FAST-LIVO2 点云，且当前方案有动态振荡点剔除。**可能不适用**：未说明动态场景处理；若需要 LiDAR/IMU 提供的尺度和稠密初始化，其单目假设不等价。来源：[论文](https://arxiv.org/abs/2607.21416)、[GitHub](https://github.com/pmermigkas/GLAM-SLAM)。

- **GeoGS-SLAM（2026-07-13）**：从未标定 RGB 输入预测相机/场景几何先验，从 RGB 和先验直接采样 Gaussian，联合优化位姿与地图，并加入在线回环和位姿图优化。单目，论文称 online real-time，适合室内外重建。与当前方案相比，它用预训练视觉几何模型替代 FAST-LIVO2 点云初始化，并将几何先验用于闭环优化；当前方案的初始化来自真实多传感器前端。**可能不适用**：依赖预训练几何模型，计算和域外泛化成本未在摘要中量化；未说明动态物体处理。来源：[论文](https://arxiv.org/abs/2607.11184)、[项目页](https://rlgao.github.io/geogs_slam)。

- **GeoGS-SLAM / Geometry-only GS（2026-07-08）**：只保留 Gaussian 的空间参数，论文称参数量减少超过 80%；用局部平面初始化、几何/光度监督加速收敛，回环时整体变换地图以避免撕裂。单目，面向在线几何重建。与当前方案的共同点是通过更强的几何初始化减少训练负担；不同点是它主动舍弃外观参数，而当前项目保留光度训练并用光度误差做动态剔除。**可能不适用**：只保留几何表示，不能直接替代需要高保真外观渲染的路径；未说明动态区域处理和明确 FPS。来源：[论文](https://arxiv.org/abs/2607.07452)。

- **KiloGS-SLAM（2026-06-29）**：运动自适应三级跟踪，在 Essential/PnP 间按条件切换，必要时调用基础模型救援灾难性漂移；地图采用 Gaussian 生命周期管理、分块多视图 densification 和 pruning。单目，单 GPU 支持超过 10,000 帧，面向公里级户外场景。与当前方案相同点是都把初始化、密化和剪枝作为实时/长期运行瓶颈；不同点是 KiloGS 主要针对尺度、漂移和内存，而当前方案还处理动态振荡点。**可能不适用**：基础模型救援可能引入不可预测延迟；摘要未报告 FPS，不能据此判断满足严格实时预算；动态物体未处理。来源：[论文](https://arxiv.org/abs/2606.30436)。

- **MyGO-Splat（2026-06-29）**：从 Gaussian 地图解析渲染深度和表面法线，让地图反向监督位姿；将单目基础模型深度做尺度感知对齐，形成几何闭环。RGB-only，论文称 online real-time，目标是接近 RGB-D 的尺度稳定性。与当前方案相比，它用渲染出的几何量闭环修正位姿，而当前方案依赖 FAST-LIVO2 的外部位姿/点云并将光度误差用于动态判断。**可能不适用**：依赖基础模型深度，且单目尺度和动态区域未说明；摘要没有统一 FPS。来源：[论文](https://arxiv.org/abs/2606.29738)。

- **Pocket-SLAM（2026-06-23）**：按照 Gaussian 对有效渲染区域的贡献剪枝，而不只依据 opacity 或 gradient，直接控制长期运行的冗余。EuRoC/KITTI；论文报告超过 60% 内存下降和超过 2 倍 FPS 提升，GitHub README 的特定 EuRoC 配置报告 5.5 倍 FPS、55% 峰值显存下降，但 ATE 增加约 5%。与当前方案的交集是 Gaussian 剪枝；不同点是它按渲染覆盖贡献清理空间冗余，不判断动态物体，当前方案按光度振荡识别动态。**可能不适用**：剪枝目标不是动态检测，可能保留动态点或误删低覆盖但重要的静态点；公开配置使用 CUDA 11.6、PyTorch 1.12.1 等较旧依赖。来源：[论文](https://arxiv.org/abs/2606.24796)、[GitHub](https://github.com/UMN-ZhaoLab/Pocket-SLAM)。

- **Spectral GS-SLAM（2026-06-19）**：融合 ICP 和特征约束，在几何退化时补偿欠约束方向，并用 Gaussian 协方差的平面性权重指导信息融合。TUM RGB-D，报告 40.14 FPS，主要解决无纹理/无结构退化。与当前方案的关系是都利用 Gaussian 几何结构改善跟踪；其输入/重点是 RGB-D 和退化跟踪，不是 FAST-LIVO2 点云初始化或动态剔除。**可能不适用**：需要 RGB-D，动态场景未说明；TUM 上的 FPS 不等价于当前多传感器 ROS 管线的端到端 FPS。来源：[论文](https://arxiv.org/abs/2606.21258)。

- **MAGS-SLAM（2026-05-11）**：多智能体各自建立单目 Gaussian 子地图，只传输紧凑摘要；用几何/外观回环验证和 occupancy-aware fusion 解决尺度与融合。RGB-only，面向协同大范围建图。与当前方案相同点是增量地图和全局一致性；不同点是 MAGS 解决多机器人通信/尺度问题，而当前方案是单机器人、LiDAR-inertial-visual 前端初始化。**可能不适用**：需要多智能体、通信和同步；单目尺度歧义不适合直接替代 FAST-LIVO2 的度量点云。来源：[论文](https://arxiv.org/abs/2605.10760)。

- **GaussianFlow SLAM（2026-04-17）**：约束 Gaussian 投影运动与光流一致，同时优化地图和相机位姿，并通过归一化误差做 densification/pruning。单目 RGB、无需深度；论文称提升跟踪与重建，但没有在摘要给出明确 FPS。与当前方案的直接相似点是使用运动/重投影误差控制 Gaussian 增长和删除；不同点是其运动约束来自光流，当前方案使用 FAST-LIVO2 几何初始化和光度振荡点剔除。**可能不适用**：光流在遮挡、快速运动和大面积动态物体上可能失效；GitHub 当前 README 明确写着代码尚未发布。来源：[论文](https://arxiv.org/abs/2604.15612)、[GitHub](https://github.com/url-kaist/gaussianflow-slam)。

- **RMGS-SLAM（2026-04-14）**：紧耦合 LiDAR-IMU-视觉状态估计与 Gaussian 初始化并行执行，再进行全局 Gaussian 优化；用 Gaussian GICP 估计回环约束并做位姿图优化。明确面向大规模实时场景，传感器与当前 FAST-LIVO2 路径最接近。不同点是它将初始化、估计、回环和全局优化系统化并行，当前项目目前强调点云初始化和训练加速；动态点处理在摘要中未说明。**可能不适用**：需要硬件同步 LiDAR、相机和 IMU，成本和标定要求高；不能据此判断对当前 ROS 话题/时间对齐配置可直接复用。来源：[论文](https://arxiv.org/abs/2604.12942)。

- **GS3LAM（2026-03-29）**：建立 Semantic Gaussian Field，联合 RGB、深度和语义约束优化位姿/地图，并用深度自适应尺度正则和关键帧采样减轻尺度错位。RGB + 深度 + 语义，论文称支持实时语义地图。与当前方案相比，它可把语义作为额外地图属性，但当前方案不依赖语义网络而是使用光度振荡检测动态点。**可能不适用**：依赖深度和语义标签/模型，新增显存和推理开销；语义检测的类别覆盖与动态边界会影响结果。来源：[论文](https://arxiv.org/abs/2603.27781)、[GitHub](https://github.com/lif314/GS3LAM)。

- **SGAD-SLAM（2026-03-22）**：为每个像素建立像素对齐 Gaussian，并允许沿视线调整深度，将深度建模为 Gaussian 分布以加速帧到场景配准。RGB-D，面向快速静态 RGB-D SLAM；摘要未给出 FPS。与当前方案的共同点是使用几何/深度初始化减少训练搜索；不同点是其表示和配准依赖 RGB-D 像素深度，不是 LiDAR 点云。**可能不适用**：没有动态物体处理描述；没有深度传感器时不能直接使用。来源：[论文](https://arxiv.org/abs/2603.21055)、[项目页](https://machineperceptionlab.github.io/SGAD-SLAM-Project)。

- **DL-SLAM、Flow4DGS-SLAM、GGD-SLAM**也同时属于动态 SLAM，详见主题二；它们的实时性/地图设计对实时 3DGS-SLAM具有参考价值，但重点不是通用静态场景的加速。

### 与当前方案对比

- **初始化与尺度**：当前方案使用 FAST-LIVO2 发布的点云，天然包含多传感器几何信息和度量尺度。RMGS-SLAM 与 Structured-Li-GS 类方法在传感器假设上最接近；单目 GeoGS、KiloGS、MyGO-Splat、GaussianFlow 等用学习几何、光流或单目几何闭环替代外部点云，解决的是不同的初始化约束。
- **训练/地图效率**：Pocket-SLAM 的渲染面积剪枝、KiloGS 的生命周期管理和 GLAM-SLAM 的空间分解都在控制 Gaussian 数量或长期内存；当前方案的光度误差剔除还承担动态区域清理，因此二者可能在目标上重叠但判据不同。
- **跟踪闭环**：GeoGS、MyGO-Splat、Spectral GS-SLAM 和 RMGS-SLAM分别用学习几何、渲染深度/法线、ICP+特征或 Gaussian GICP 反馈位姿。当前方案目前描述的是前端点云初始化加在线训练/剔除，不等同于这些方法的回环或显式闭环。
- **实时性证据**：近期论文经常只写 online/real-time，明确数字相对少；可核实的例子包括 Spectral GS-SLAM 的 40.14 FPS 和 Pocket-SLAM GitHub 特定 EuRoC 配置的 0.393 FPS（相对基线 5.5 倍）。两者测试数据、GPU、迭代数均不同，不能横向比较。

### 值得注意的风险、局限

- 近期工作很多仍是 arXiv 预印本或 IROS/ICRA 2026 标注，代码、完整配置和端到端延迟可能尚未公开；摘要中的“实时”缺少统一定义。
- 传感器假设差异很大：单目、RGB-D、LiDAR-IMU-视觉和多智能体系统的可比性有限。特别是单目方法的尺度稳定性不能直接替代 FAST-LIVO2 的度量点云。
- 许多方法优化的是静态场景长期内存、回环或退化跟踪，不处理动态 Gaussian；把普通 pruning 当作动态物体剔除会造成概念混淆。
- 基础模型深度、语义、光流和特征网络会增加延迟、显存和部署依赖；论文通常未给出这些模块的单独耗时。
- 长序列剪枝可能降低位姿/重建质量。Pocket-SLAM 自己的公开示例中，内存与速度改善伴随 ATE 增加；这说明“实时”指标与定位精度存在数据集相关的权衡。

## 主题二：实时 3DGS 场景动态物体的检测与剔除

### 相关工作列表

- **DL-SLAM（2026-07-02）**：单目 Gaussian SLAM。先融合语义和几何信息生成像素级动态概率，再提升到 3D 并按实例聚合为 object-level probability，对动态 Gaussian 做类别式剪枝；静态地图再反向指导像素概率。与当前方案的共同点是最终删除动态 Gaussian；不同点是 DL-SLAM使用语义+几何+实例级概率，当前方案使用光度误差识别振荡点，不要求预定义语义类别。**可能不适用**：需要语义实例检测/分割，未在摘要给出 FPS；对未知类别、分割漏检和部分遮挡的表现需实测。来源：[论文](https://arxiv.org/abs/2607.01860)。

- **Flow4DGS-SLAM（2026-04-24）**：使用输入深度和光流，拟合相机 ego-motion 来生成类别无关运动掩码，分离静态/动态 Gaussian；动态部分不剔除，而是用时变中心、3D scene flow、时间透明度和旋转建模。与当前方案相似的是都用运动一致性/重投影线索区分动态区域；不同点是它保留并重建动态物体，当前方案目标是删除振荡点以获得静态地图。**可能不适用**：依赖 RGB-D 和光流；动态建模的显存和训练成本可能超过单纯剔除；摘要未给出端到端 FPS。来源：[论文](https://arxiv.org/abs/2604.22339)。

- **GGD-SLAM（2026-04-14）**：单目、无需深度或预定义语义标签。用 FIFO 帧队列、时序注意力和 generalizable motion model 分离动态/静态成分，以静态信息填补被动态物体遮挡区域，并使用 distractor-adaptive SSIM loss降低动态干扰。与当前方案相似的是通过时序/光度一致性抑制动态区域；不同点是它试图恢复遮挡后的静态背景，而当前方案主要剔除异常点。**可能不适用**：依赖运动模型的跨场景泛化；论文称适合动态场景但摘要没有 FPS，也未说明对 LiDAR 初始化点云的接口。来源：[论文](https://arxiv.org/abs/2604.12837)。

- **SGR-SLAM（GitHub，仓库显示 2026-06-12 更新）**：面向动态 RGB-D 场景。使用墙/地板/天花板等结构背景作为静态 anchor，根据 flow residual 形成 Semantically Guided Residual mask，不依赖固定动态类别列表；后端使用 Render-Initialized Bundle Adjustment（RIB-BA）。评测说明包含 Bonn RGB-D Dynamic、TUM RGB-D、ScanNet。与当前方案最接近之处是残差/光度一致性和动态区域 mask；不同点是它用结构背景和 flow residual 形成像素 mask，并以渲染初始化 BA 进行跟踪。**可能不适用**：需要 RGB-D，并假设场景存在可识别的墙/地板/天花板静态结构；GitHub README明确写着完整代码“coming soon”，目前只有方法说明，不能视作可直接复现实现。来源：[GitHub](https://github.com/liuxiaohao000-prog/SGR-SLAM)。

- **SLAM-X（窗口外，高度相关，2025-MM）**：可插拔的动态清理模块，用 zero-shot segmentation 与自适应稀疏光流生成动态 mask，修正 tracking/mapping 并删除动态伪影，无 task-specific fine-tuning。与当前方案相比，它是“语义候选 + 光流确认”的通用模块，而当前方案是从 Gaussian 光度误差发现振荡点；SLAM-X不要求改动完整后端的表示。**窗口外且可能不适用**：不满足最近 3-6 个月时间要求；依赖零样本分割和光流，延迟可能较高；GitHub仓库已有 README但未看到完整源代码释放说明。来源：[GitHub](https://github.com/DrLi-Ming/SLAM-X)、[论文/出版信息](https://dl.acm.org/doi/10.1145/3746027.3754971)。

- **GARAD-SLAM（窗口外，高度相关，2025-12 GitHub 活跃记录）**：GitHub 搜索结果将其描述为“3D Gaussian splatting for Real-time Anti Dynamic SLAM”，属于直接面向动态抗性的 3DGS-SLAM 项目。由于本次检索未能可靠取得论文摘要、完整算法细节和可复现实验配置，仅记录其存在，不对核心机制做推断。**窗口外且资料不足**：不满足时间窗口，且当前可验证来源信息不足。来源：[GitHub](https://github.com/DrLi-Ming/GARAD-SLAM)。

### 与当前方案对比

- **检测信号**：当前方案用 Gaussian 在训练/渲染中的光度误差与振荡行为识别动态点；DL-SLAM是语义与几何概率融合，Flow4DGS/SGR-SLAM使用光流或 flow residual，GGD-SLAM使用时序运动模型和动态干扰损失，SLAM-X使用零样本分割加稀疏光流。
- **剔除还是建模**：当前方案、DL-SLAM、SLAM-X、SGR-SLAM偏向生成动态 mask并清除/抑制动态区域；Flow4DGS保留动态 Gaussian并进行4D时序建模；GGD-SLAM还增加静态背景填补。前者更适用于输出静态地图，后者更适用于需要重建动态内容的任务。
- **类别依赖**：当前方案和纯运动/光度残差方法原则上不依赖预定义类别；DL-SLAM显式使用语义信息，SLAM-X使用 zero-shot segmentation但宣称不需 task-specific fine-tuning；SGR-SLAM试图通过结构背景减少固定动态类别列表依赖。
- **传感器依赖**：当前方案使用 FAST-LIVO2 提供的 LiDAR/视觉/惯性前端信息；Flow4DGS、SGR-SLAM和 GS3LAM 类型方法需要深度/RGB-D；DL-SLAM、GGD-SLAM、SLAM-X可从单目或视觉输入工作，但其几何和尺度约束与当前多传感器前端不同。
- **误检风险**：光度误差会将曝光变化、反射、遮挡、视角变化、错误位姿或初始化不准误判为动态；语义/实例方法会漏检未知类别或把可移动但暂时静止物体纳入静态地图；光流方法会受运动模糊、遮挡和大面积同质区域影响。

### 值得注意的风险、局限

- 本窗口内动态 3DGS-SLAM 的公开结果明显少于静态实时 3DGS-SLAM；检索到的动态方向中，DL-SLAM、Flow4DGS-SLAM、GGD-SLAM是论文预印本，SGR-SLAM是尚未释放完整代码的 GitHub 项目。没有足够证据证明它们已形成成熟、低延迟、可直接接入当前 ROS 管线的实现。
- “动态检测”与“动态建模”不是同一目标。Flow4DGS 的 4D 动态表示可能需要更多 Gaussian、时间参数和优化开销，不应与当前方案的动态点删除直接比较。
- 语义增强方法在类别已知、实例边界清晰的室内数据上可能有优势，但对未知动态物体、非刚体运动、透明/反射物体和部分遮挡的泛化尚不明确。
- 残差/光度方法与当前方案存在较强概念重叠，但残差来源、时间窗口、阈值策略、Gaussian 到像素/实例的 lifting 方式不同；论文摘要通常没有给出误删静态点、漏删动态点和额外延迟的统一指标。
- 动态物体暂时静止时，纯运动检测可能将其写入静态地图；物体重新运动后会产生历史伪影。DL-SLAM明确讨论了 transiently static objects，但其他近期摘要未必处理这一情况。
- 当前可验证开源项目的状态不一致：Pocket-SLAM和 SLAM-X有公开仓库，GaussianFlow 的 README称代码尚未发布，SGR-SLAM也称完整代码即将发布；GitHub 项目页面的存在不等于算法已经可运行或论文结果可复现。

### 检索范围说明

- 论文主要通过 arXiv API 的 `3DGS AND SLAM`、动态 Gaussian/SLAM 关键词检索，并逐项核对 arXiv 摘要与项目页；GitHub通过仓库搜索和论文中给出的代码链接核对。
- 近期搜索中发现的 GrainGS 等动态 Gaussian 新视角合成方法没有列为动态 SLAM方法：它们建模时序形变，但不做相机定位、动态物体检测或静态地图剔除。
- 对没有明确 FPS、传感器或代码发布状态的工作，本文保留“未说明”，不从“real-time/online”字样推导具体工程性能。
