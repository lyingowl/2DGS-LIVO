# 专题一：三维高斯泼溅与显式几何面元（Surfel）表征演进

> 本专题系统梳理从经典神经辐射场（NeRF）到三维高斯泼溅（3DGS）、进而演化至二维高斯面元（2DGS）及表面约束表达的核心学术脉络。重点分析各表征在**光栅化渲染机理、几何法向一致性、表面网格重建质量以及计算存储开销**上的本质差异与固有缺陷，为毕业论文在场景表征层面的选型与改进提供坚实的理论支撑。

---

## 1. 场景表征演变总览：从体积云雾到实体切平面

三维场景的数字化表征经历了从“离散多边形网格/体素”到“连续隐式神经场（NeRF）”，再到“显式连续可微基元（Gaussian Splatting）”的飞跃。然而，在显式高斯表征内部，亦存在着关于**“体积表达（Volumetric）”与“表面表达（Surface-oriented）”**的深刻学术演进：

```text
[隐式连续场]
NeRF (ECCV 2020) ──> Instant-NGP (SIGGRAPH 2022) 
      │ (局限: 密集多层感知机光线采样，计算耗时巨大，无法实时渲染)
      ▼
[显式三维体积基元]
3DGS (SIGGRAPH 2023) ──> Mip-Splatting (CVPR 2024, 抗混叠滤波)
      │               ──> Scaffold-GS (CVPR 2024, 锚点网格结构化)
      │               ──> Compact 3DGS / LightGaussian (CVPR/ECCV 2024, 轻量化压缩)
      │ (局限: 3D椭球体在视线方向具有厚度，视线交叉穿透，法向模糊，网格凸起多孔)
      ▼
[表面对齐与几何正则]
SuGaR (CVPR 2024) / GOF (3DV 2024)
      │ (局限: 仍基于3D椭球正则化，优化过程易局部坍缩，几何约束非本质属性)
      ▼
[显式二维面元切片]
2DGS (SIGGRAPH 2024) ──> 面向实时SLAM的面元建图 (本文工作基础)
      (突破: 射线-平面单点精确相交，严格正交法向量，深度/法向强一致性正则)
```

---

## 2. 核心代表作深度解析

### 2.1 3DGS：可微三维高斯泼溅开山之作

- **完整引用**：
  > Bernhard Kerbl, Georgios Kopanas, Thomas Leimkühler, George Drettakis.  
  > **3D Gaussian Splatting for Real-Time Radiance Field Rendering**.  
  > *ACM Transactions on Graphics (TOG) / SIGGRAPH 2023*, 42(4): 139:1–139:14.
- **核心思想与数学建模**：
  - 场景由大量各向异性三维高斯椭球集合表征。单个三维高斯由空间中心 $\mu \in \mathbb{R}^3$ 和三维协方差矩阵 $\Sigma \in \mathbb{R}^{3 \times 3}$ 定义：
    $$G(x) = \exp\left(-\frac{1}{2}(x - \mu)^T \Sigma^{-1} (x - \mu)\right)$$
  - 为保证半正定性，协方差矩阵分解为旋转四元数 $q$（构成正交旋转矩阵 $R$）和三维尺度向量 $s$（构成对角矩阵 $S$）：
    $$\Sigma = R S S^T R^T$$
  - **EWA 投影（Elliptical Weighted Average）**：通过相机仿射变换矩阵 $W$ 和投影变换雅可比矩阵 $J$，将三维协方差投影到二维屏幕空间协方差 $\Sigma'$：
    $$\Sigma' = J W \Sigma W^T J^T$$
  - **基于瓦片的可微光栅化（Tile-based Rasterizer）**：将图像划分为 $16 \times 16$ 像素块，对落入块内的所有高斯基元按视距（Depth）进行全局 Radix 快速排序，利用前向 $\alpha$-blending 累加颜色：
    $$C = \sum_{i \in \mathcal{N}} c_i \alpha_i \prod_{j=1}^{i-1}(1 - \alpha_j)$$
    其中 $\alpha_i = o_i \exp(-\frac{1}{2}(x' - \mu'_i)^T \Sigma_i'^{-1}(x' - \mu'_i))$。
- **面对的核心问题**：
  - 彻底打破了 NeRF 依赖体积光线步进（Ray Marching）导致的极低渲染帧率（通常 $<15$ FPS）与数小时训练的死结，首次在 1080p 分辨率下达成 $>100$ FPS 真实感渲染与 30 分钟级别快速收敛。
- **致命缺陷与局限性**：
  1. **多视线交叉穿透伪影（Multi-view Ray-crossing Ambiguity）**：3D 高斯在空间中拥有三个自由度轴长，当多个扁平高斯在同一区域堆叠时，不同视线穿过时计算的深度并不对应相同的几何界面，产生严重的“伪影重影”与视差断裂。
  2. **缺乏实体表面几何与表面法线**：3D 高斯并非实体表面，其内部“法向量”不存在真实物理意义（通常只能粗糙地用最短轴方向作为伪法线），难以通过泊松重构或 TSDF 提取出光滑完整的连续三维网格。
  3. **空旷空间浮漂物（Floaters）**：在稀疏视角或缺乏强烈多视线约束的区域，优化器极易生成半透明的大尺寸椭球以过拟合训练视角，导致新视角合成时充满漂浮碎屑。

---

### 2.2 2DGS：面向几何精确重构的二维高斯面元

- **完整引用**：
  > Binbin Huang, Zehao Yu, Anpei Chen, Andreas Geiger, Shenghua Gao.  
  > **2D Gaussian Splatting for Geometrically Accurate Radiance Fields**.  
  > *ACM Transactions on Graphics (TOG) / SIGGRAPH 2024*, 43(4): 44:1–44:11.
- **核心思想与数学建模**：
  - 将无向三维高斯椭球塌缩为**显式平面的二维定向面元（Surfel Disk）**。
  - 面元由中心点 $p_k \in \mathbb{R}^3$、两个切向基向量 $(u_k, v_k) \in \mathbb{R}^3$ 及其对应尺度 $(s_u, s_v) \in \mathbb{R}^2$ 定义。法向量显式由外积给出：
    $$n_k = \frac{u_k \times v_k}{\|u_k \times v_k\|}$$
  - **射线-平面精确求交（Ray-Splat Exact Intersection）**：对于视线光线 $r(t) = o + t d$，直接与面元所在的无限大平面求交得到交点 $p(t)$：
    $$t = \frac{(p_k - o)^T n_k}{d^T n_k}$$
    将三维交点变换到面元局部二维切平面坐标 $(u, v)$，面元的不透明度直接由二维高斯核确定：
    $$G(u, v) = \exp\left(-\frac{u^2}{2 s_u^2} - \frac{v^2}{2 s_v^2}\right)$$
  - **几何正则化损失（Geometric Regularization）**：
    1. **深度畸变损失（Depth Distortion Loss）**：惩罚沿光线方向分散的重叠面元，强制能量集中于薄表面：
       $$\mathcal{L}_{dist} = \sum_{i, j} \omega_i \omega_j |t_i - t_j|$$
    2. **法向一致性损失（Normal Consistency Loss）**：约束光栅化渲染法线 $N_{rend}$ 与面元原生几何法线 $N_{surf}$ 的一致性：
       $$\mathcal{L}_{normal} = \sum_{p \in \text{pixels}} \|N_{rend}(p) - N_{surf}(p)\|_1$$
- **面对的核心问题**：
  - 解决了 3DGS 在视角变化时的体积穿透模糊，建立了严谨的射线-面元相交几何模型，使得渲染深度具有单点物理意义，直接支持高质量 Poisson 网格重构与 TSDF 融合提取。
- **致命缺陷与局限性**：
  1. **在线流式建图适应性差**：2DGS 强依赖稠密视角的充分交叉迭代。其原生的“不透明度周期性重置（Reset Opacity to 0.01）”在离线 30,000 次全局迭代中表现良好；但在**在线 SLAM 的小窗口、小迭代（单帧仅约 7 次更新）**环境下，面元来不及重新增加不透明度，会在紧随其后的剪枝阈值（0.05）下被大面积误删（误删率超 70%），引发地图崩塌。
  2. **对位姿噪声极为敏感**：相比 3D 高斯可依靠体积膨胀“模糊化”吸收位姿误差，2D 面元因其平面薄膜特性，一旦位姿存在轻微抖动，反向传播给面元法线和切轴的梯度会极度震荡。

---

### 2.3 SuGaR：表面对齐的高斯网格重建

- **完整引用**：
  > Antoine Guédon, Vincent Lepetit.  
  > **SuGaR: Surface-Aligned Gaussian Splatting for Efficient 3D Mesh Reconstruction**.  
  > *IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) 2024*, pp. 11865–11874.
- **核心思想与机制**：
  - 保留 3DGS 的三维高斯椭球表达，但引入正则化损失，强迫高斯向物体的真实几何表面聚集并对齐。
  - **理想表面密度先验**：推导了高斯分布与物体表面的空间密度关联，定义了 SDF（符号距离函数）的解析高斯近似；设计了表面对齐正则化项：
    $$\mathcal{L}_{flat} = \sum_{i} s_{i, min}, \quad \mathcal{L}_{align} = \sum_{i} |n(p_i) \cdot \overline{n}_i - 1|$$
    强迫 3D 高斯的一个主轴急剧缩短为极小值（扁平化），且其最短轴方向与局部表面法向量一致。
  - **基于泊松重构的显式网格绑定**：在对齐后提取多边形网格，并将二维面元刚性绑定在网格三角面片上，支持纹理可编辑与物理仿真。
- **不足与瓶颈**：
  - 本质上仍是在高维 3D 高斯空间中施加外在拉扯惩罚，正则项权重极为敏感。若权重过大，光度拟合质量急剧下降；若权重过小，仍退化为充满空洞和浮漂物的经典 3DGS；且网格提取步骤完全为离线批处理，无法在线集成至 SLAM 运行循环。

---

### 2.4 GOF：高斯不透明度场连续几何重构

- **完整引用**：
  > Zehao Yu, Torsten Sattler, Andreas Geiger.  
  > **Gaussian Opacity Fields: Efficient and Geometrically Accurate Reconstruction of Large Scenes**.  
  > *International Conference on 3D Vision (3DV) 2024*.
- **核心思想与机制**：
  - 指出 3DGS 将不透明度与图元刚性绑定的局限，提出将空间中离散的三维高斯核解释为**连续不透明度场（Continuous Opacity Field）**。
  - 通过定义视线与高斯连续场相交的累积传输分布，消除离散跳变；通过直接对不透明度场提取零等值面，实现无需外置表面拟合的连续几何表面重构。
- **不足与瓶颈**：
  - 连续不透明度求交计算使得光栅化内核复杂度上升，显存访问变慢；且对于薄结构和细节纹理，连续场极易发生过度平滑（Over-smoothing）。

---

### 2.5 Scaffold-GS：结构化锚点高斯表征

- **完整引用**：
  > Tao Lu, Mulin Yu, Linning Xu, Yuanbo Xiangli, Limin Wang, Dahua Lin.  
  > **Scaffold-GS: Structured 3D Gaussians for View-Adaptive Rendering**.  
  > *IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) 2024*, pp. 20654–20664.
- **核心思想与机制**：
  - 放弃让所有高斯在三维空间中无序浮动的设定，提出**分层结构化几何框架**。
  - 利用体素网格稀疏锚点（Sparse Anchor Points），由每个锚点动态生成并预测周围局部的子高斯（Neural Sub-Gaussians）。
  - 子高斯的位置偏移、尺度、颜色和不透明度均由锚点的轻量 MLP 根据观察视角动态解码产生（View-adaptive）。
- **面对的核心问题**：
  - 传统 3DGS 在大范围场景中图元量暴涨至数千万，内存不堪重负；且缺乏多分辨率感知。Scaffold-GS 通过锚点约束有效消除了离散浮漂物，提升了大尺度场景的视点自适应能力。
- **不足与瓶颈**：
  - 引入了轻量 MLP 解码结构，增加了单次前向与反向传播的延迟；锚点体素化依赖预先的空间边界估计，对于流式未知大环境的在线增量建图较难实时维护。

---

### 2.6 Mip-Splatting：无混叠多尺度高斯泼溅

- **完整引用**：
  > Zehao Yu, Anpei Chen, Binbin Huang, Torsten Sattler, Andreas Geiger.  
  > **Mip-Splatting: Alias-free 3D Gaussian Splatting**.  
  > *IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) 2024*, pp. 19447–19456.
- **核心思想与机制**：
  - 发现原生 3DGS 在相机距离改变（超采样或欠采样）或改变视网膜分辨率时，存在严重的膨胀伪影（Dilation Artifacts）与高频走样摩尔纹。
  - 引入 3D 空间平滑滤波器与 2D 屏幕空间重采样滤波器的联合约束，依据奈奎斯特采样定理显式限定高斯的最小投射尺寸，实现跨视角尺度的无走样渲染。
- **对本课题的启示**：
  - 本课题在实际相机移动中，近景与远景的面元尺寸差异极大。采用多尺度滤波与尺度截断机制，是防止面元在近距离无限放大遮挡视野的关键。

---

### 2.7 Compact 3DGS 与 LightGaussian：显式辐射场轻量化压缩

- **代表论文**：
  > 1. Joo Chan Lee, Daniel Rho, Xiangyu Sun, Jong Hwan Ko, Eunbyung Park.  
  >    **Compact 3D Gaussian Representation for Radiance Field**. *CVPR 2024*.  
  > 2. Zhiwen Fan, Kevin Wang, Kairun Wen, Zehao Zhu, Dejia Xu, Zhangyang Wang.  
  >    **LightGaussian: Unbounded 3D Gaussian Compression in Minutes**. *ECCV 2024*.
- **核心贡献**：
  - 针对 3DGS 模型文件巨大（动辄几百兆到数吉字节）、显存占用过高的痛点。
  - Compact 3DGS 采用代码本向量量化（Codebook Vector Quantization）对颜色特征与协方差进行压缩，参数量削减 90% 以上。
  - LightGaussian 提出高斯生命周期感知剪枝与全局 SH 特征低阶蒸馏，仅保留对可视区域光线贡献显著的关键图元。
- **对本文 SLAM 的启示**：
  - 在线 SLAM 系统长期运行时显存必然线性增长。必须建立基于可视性、几何遮挡与贡献度的**流式拓扑剪枝**机制，防止移动平台 6 GB 显存 OOM。

---

### 2.8 Deformable 3DGS 与 4D-GS：动态可形变高斯

- **代表论文**：
  > 1. Ziyi Yang, Xinyu Gao, Wen Zhou, Shaohui Jiao, Yu-Shen Liu, Zhizhuo Deng.  
  >    **Deformable 3D Gaussians for High-Fidelity Monocular Dynamic Scene Reconstruction**. *CVPR 2024*.  
  > 2. Guanjun Wu, Taoran Yi, Jiemin Fang, Lingxi Xie, Xiaopeng Zhang, Wei Wei, Wenyu Liu, Qi Tian, Xinggang Wang.  
  >    **4D Gaussian Splatting for Real-Time Dynamic Scene Rendering**. *CVPR 2024*.
- **核心机制**：
  - 在静态高斯基础上引入时间参数 $t$。
  - Deformable 3DGS 使用形变 MLP 预测每个高斯在时间 $t$ 的位移 $\Delta \mu$、旋转 $\Delta R$ 与尺度 $\Delta S$。
  - 4D-GS 构建四维 HexPlane（六平面特征正交分解），将时空坐标映射为特征向量并解码为高斯动态参数。
- **与本文任务的根本差异（反向对照论据）**：
  - **4DGS 目标是“重构运动”**：试图完整保留并逼真渲染动态行人、车辆的形变与移动轨迹，这导致图元量和网络参数大幅上升，计算延迟成倍增加。
  - **本文目标是“输出纯净静态地图”**：在机器人导航与实景测绘中，运动行人属于不可控的有害噪声与瞬态遮挡。若采用 4DGS 会带来巨大的算力与显存浪费；相反，本文通过**动态检测与损失屏蔽**将其彻底剥离，以最低代价保护静态实体背景。

---

## 3. 核心表征对比总结表

| 维度指标 | 原生 3DGS (2023) | 2DGS (2024, 本文基础) | SuGaR (2024) | Scaffold-GS (2024) | 4D-GS (2024) |
|---|---|---|---|---|---|
| **图元基元** | 3D 各向异性高斯球 | 2D 平面定向高斯面元 | 正则化约束 3D 高斯 | 锚点引导子高斯 | 4D 时空变形高斯 |
| **自由度参数** | $\mu(3), q(4), s(3), o(1), SH$ | $p(3), u(3), v(3), s(2), o(1), SH$ | $\mu(3), q(4), s(3), o(1), SH$ | 锚点网格 + MLP解码 | 4D HexPlane + 高斯 |
| **求交机理** | 2D 椭圆切向近似投影 | 视线-平面精确交点 | 椭圆投影 + 正则惩罚 | 动态解码投影 | 时空采样投影 |
| **表面法向量** | 无法正交定义（伪法线） | **显式精确解析外积定义** | 正则牵引近似法线 | 无法定义 | 无法定义 |
| **网格重构质量** | 充满凸起、空洞、双层皮 | **平整光滑，薄结构清晰** | 依赖后处理泊松网格 | 粗糙，平滑度不足 | 无法重构连续静态表面 |
| **单步优化速度** | 极快（<15 ms） | 稍慢（~20–25 ms） | 中等（需计算SDF项） | 较慢（MLP解码开销） | 极慢（4D插值开销） |
| **流式建图挑战** | 漂浮物多，几何易扭曲 | **小迭代下重置极易崩塌** | 难以增量式正则化 | 锚点不易在线拓展 | 显存爆炸，无法在线 |
| **本文选型定位** | 排除（几何退化严重） | **采纳内核并重构拓扑维护** | 排除（计算太重） | 排除（架构不易流式解耦） | 排除（目标为纯净静态图） |
