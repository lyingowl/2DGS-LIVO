# 专题二：从隐式神经 SLAM 到显式高斯视觉 SLAM 系统演进

> 本专题聚焦稠密视觉 SLAM 在过去五年的关键演化范式：从基于坐标多层感知机（MLP）的隐式神经辐射场 SLAM，演进至基于可微各向异性图元的显式三维高斯（3DGS）视觉 SLAM。系统剖析各方案在**位姿跟踪（Tracking）、稠密建图（Mapping）、关键帧选取机制、增密与剪枝策略、以及显存与算力开销**上的深层机理，揭示纯视觉高斯 SLAM 面临的本质瓶颈，为引入激光几何先验与多速率异构解耦提供充分的技术动机。

---

## 1. 视觉稠密建图的范式跃迁：隐式连续到显式图元

在经典视觉 SLAM（如 ORB-SLAM3、DSO）中，系统仅能重建稀疏或半稠密的特征点云，无法提供密集连续的表面几何；而基于深度相机的经典稠密系统（如 KinectFusion、ElasticFusion）受限于硬件测距噪声、大范围内存爆炸以及缺失光度辐射场渲染能力。

近年来，神经渲染技术的爆发引爆了稠密视觉 SLAM 的两次技术更迭：

```text
[经典稀疏几何 SLAM]
ORB-SLAM2/3, DSO ──> 仅稀疏点云，无连续表面，无真实感渲染
      │
      ▼
[第一阶段：隐式神经辐射场 SLAM (2021–2023)]
iMAP (ICCV 2021) ──> 单一全局 MLP，严重过拟合与灾难性遗忘
      │
NICE-SLAM (CVPR 2022) ──> 多分辨率分层特征网格，解耦几何与外观
      │
Co-SLAM (CVPR 2023) ──> 联合坐标与哈希网格编码，加速收敛
Point-SLAM (ICCV 2023) ──> 基于神经点的锚定表征，提升细节自适应
      │ (本质瓶颈: 体渲染光线步进极慢，跟踪建图帧率极低 <5 Hz，显存不可控)
      ▼
[第二阶段：显式三维高斯视觉 SLAM (2024–2025)]
SplaTAM (CVPR 2024) ──> 基于高斯重叠度与轮廓的相机跟踪与稠密建图
MonoGS (3DV 2024) ──> 首个纯单目高斯 SLAM，联合优化相机位姿与高斯参数
GS-SLAM (CVPR 2024) ──> 自适应增密与高效分面元采样建图
Photo-SLAM (CVPR 2024) ──> 几何特征点前端跟踪 + 高斯后端超快渲染 (1000+ FPS)
MonoGS++ / FGS-SLAM (2025) ──> 多进程异步解耦与整系统帧率突破 (30+ FPS)
      │ (本质瓶颈: 纯视觉单目尺度漂移、弱纹理退化、大场景显存暴涨、缺乏绝对公制)
      ▼
[演进终局: 多模态融合与异构解耦 (本文课题切入点)]
```

---

## 2. 隐式神经辐射场 SLAM（NeRF-based SLAM）深度剖析

### 2.1 iMAP：神经隐式实时 SLAM 开山之作
- **完整引用**：
  > Edgar Sucar, Shikun Liu, Joseph Ortiz, Andrew J. Davison.  
  > **iMAP: Implicit Mapping and Positioning in Real-Time**.  
  > *IEEE/CVF International Conference on Computer Vision (ICCV) 2021*, pp. 6229–6238.
- **核心架构**：
  - 首个利用多层感知机（MLP）作为单一全局场景表征的实时 RGB-D SLAM 系统。
  - 跟踪线程与建图线程并行运行：跟踪线程固定 MLP 权重，仅反向传播优化当前相机的李代数位姿 $\xi \in \mathfrak{se}(3)$；建图线程维护一个由关键帧组成的重放缓存池（Keyframe Buffer），同时优化 MLP 参数和历史关键帧位姿。
- **致命缺陷**：
  1. **灾难性遗忘（Catastrophic Forgetting）**：全局 MLP 的权重共享特性使得在新区域更新网络时，先前学到的历史房间几何产生剧烈失真。
  2. **细节平滑与计算极其昂贵**：受限于单层 MLP 容量，场景无法保留锐利边缘；光线步进每帧需发射数万条光线，实际系统帧率不足 2–3 Hz。

---

### 2.2 NICE-SLAM：分层局部特征网格解耦
- **完整引用**：
  > Zihan Zhu, Songyou Peng, Viktor Larsson, Weiwei Xu, Hujun Bao, Zhaopeng Cui, Martin R. Oswald, Marc Pollefeys.  
  > **NICE-SLAM: Neural Implicit Scalable Encoding for SLAM**.  
  > *IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) 2022*, pp. 12738–12747.
- **核心架构**：
  - 提出分层可微多分辨率体素特征网格（Hierarchical Dense Feature Grids），将场景解耦为粗糙几何网格（Coarse）、中等几何网格（Mid）、精细几何网格（Fine）和颜色网格（Color）。
  - 各体素角点存储可优化的特征向量，空间任意点的几何与颜色通过三线性插值后输入微型预训练 MLP 解码出连续占用率（Occupancy）与 RGB。
- **突破与不足**：
  - **突破**：特征网格具有严格的空间局部性（Spatial Locality），更新当前视角的网格不会污染远离相机的历史特征，极大抑制了灾难性遗忘。
  - **不足**：密集网格导致内存随探索体积呈立方级爆炸（三维大场景无法常驻显存）；体素采样渲染仍然极慢，建图单步迭代高达 166 ms，无法在资源受限边缘设备部署。

---

### 2.3 Point-SLAM：基于可动神经点的无网格自适应表征
- **完整引用**：
  > Erik Sandström, Yue Li, Luc Van Gool, Martin R. Oswald.  
  > **Point-SLAM: Dense Neural Scene Reconstruction with Free-Form Points**.  
  > *IEEE/CVF International Conference on Computer Vision (ICCV) 2023*, pp. 18418–18428.
- **核心思想**：
  - 摒弃刚性三维体素网格，直接基于传感器点云构建带有神经特征嵌入（Neural Point Feature）的无网格点云集合。
  - 依据输入图像的高频梯度与深度几何残差，在细节丰富区域自适应增密神经点，在平坦区域稀疏化分布。
- **对本课题的启示**：
  - 证明了**显式离散点云承载神经特征**在空间自适应性和防止大范围显存爆炸上的巨大优势，直接启发了后继高斯图元作为显式神经表征的发展。

---

## 3. 显式高斯视觉 SLAM（3DGS-based SLAM）爆发与代表作

2024 年初，可微高斯泼溅凭借着前向光栅化的超高帧率，彻底重构了稠密 SLAM 领域的技术图景：

### 3.1 SplaTAM：基于高斯轮廓的密集追踪与建图
- **完整引用**：
  > Nikhil Keetha, Jay Karhade, Krishna Murthy Jatavallabhula, Gengshan Yang, Sebastian Scherer, Yiannis Narasimhan, Deva Ramanan.  
  > **SplaTAM: Splat, Track & Map 3D Gaussians for Dense RGB-D SLAM**.  
  > *IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) 2024*, pp. 21356–21366.
- **核心机制**：
  - 首个基于 3DGS 实现端到端稠密 RGB-D SLAM 的代表作。
  - **基于轮廓的相机跟踪（Silhouette-guided Tracking）**：渲染当前帧的高斯累积不透明度（Silhouette Map），利用可微渲染误差直接反向传播更新相机外参：
    $$\mathcal{L}_{track} = (1 - \lambda_D) \|C_{rend} - C_{gt}\|_1 + \lambda_D \|D_{rend} - D_{gt}\|_1$$
  - **高斯增密与地图维护**：在未被渲染轮廓覆盖的区域（未探索区）或深度误差过大的区域，直接将当前帧的 RGB-D 点投影反投影转化为新的三维高斯并并入全局地图。
- **致命瓶颈**：
  - 依赖高质量 RGB-D 硬件深度输入；建图优化耗时较长（每帧需要 24–40 ms 甚至多步迭代累计数秒），实测整系统吞吐仅约 0.1–1.0 FPS，并非真正的在线实时系统。

---

### 3.2 MonoGS：首个单目 3DGS-SLAM
- **完整引用**：
  > Hidenobu Matsuki, Riku Murai, Paul H. J. Kelly, Andrew J. Davison.  
  > **Gaussian Splatting SLAM**.  
  > *IEEE/CVF International Conference on 3D Vision (3DV) 2024*.
- **核心机制**：
  - 完全从 RGB 连续图像流出发，联合优化所有活跃高斯的外观、形状、位置以及历史相机的六自由度位姿。
  - 提出创新的**几何验证关键帧管理机制**与局部窗口高斯致密化，摆脱了对外部深度图的强依赖。
- **致命缺陷**：
  - **单目尺度漂移（Scale Drift）无法自洽消除**：由于单目视觉存在内在的投影尺度不确定性，在长轨迹或缺乏视差转弯时，高斯尺寸与场景深度会发生无序缩放；优化计算极其沉重，处理单帧平均耗时 3–5 秒，完全无法在移动机器人上进行闭环。

---

### 3.3 GS-SLAM 与 Gaussian-SLAM：工业级高斯建图
- **代表论文**：
  > 1. Chi Yan, Delin Qu, Dan Xu, Bin Zhao, Zhigang Wang, Dong Wang, Xuelong Li.  
  >    **GS-SLAM: Dense Visual SLAM with 3D Gaussian Splatting**. *CVPR 2024*.  
  > 2. Vladimir Yugay, Yue Li, Theo Gevers, Martin R. Oswald.  
  >    **Gaussian-SLAM: Photo-realistic Dense SLAM with 3D Gaussian Splatting**. *3DV 2024*.
- **核心贡献**：
  - GS-SLAM 引入了自适应粗精两级高斯管理与视线粗筛，有效缓解了大范围场景中的显存过度占用。
  - Gaussian-SLAM 提出了子地图（Sub-mapping）架构，将大场景划分为局部独立的连续高斯子空间，解决了大场景全局优化时的显存与速度瓶颈。

---

### 3.4 Photo-SLAM：几何前端与高斯后端的超轻解耦
- **完整引用**：
  > Huajian Huang, Longwei Li, Hui-liang Shen, Sai-Kit Yeung.  
  > **Photo-SLAM: Real-Time Simultaneous Localization and Photorealistic Mapping**.  
  > *IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) 2024*, pp. 21422–21431.
- **核心设计与警示**：
  - 彻底将高斯建图从实时位姿解算中剥离：前端采用传统的 ORB 特征点法进行极速位姿跟踪与闭环（40+ FPS），后端在关键帧到达时仅专注于将高斯泼溅与稀疏超点特征绑定并优化渲染。
  - **关键实验发现（对本论文极具参考价值）**：在台式机（RTX 4090）上，其纯渲染帧率可达 1084 FPS，跟踪帧率为 42 FPS；但在移动边缘芯片（Jetson AGX Orin）上，**跟踪帧率骤降至 17.9 FPS（低于 30 FPS）**。
  - **对学术界的启示**：文献中渲染数百上千 FPS 的数字仅仅是“已有地图的光栅化测试”，整系统的实时运行瓶颈死死卡在**多传感器输入解算、梯度回传与显存带宽**上。

---

### 3.5 2025–2026 前沿：FGS-SLAM 与 MonoGS++ 的架构反思
- **代表论文**：
  > 1. **FGS-SLAM (2025)**: *Fast Gaussian Splatting SLAM with Sparse and Dense Map Fusion*.  
  > 2. **MonoGS++ (2025)**: *Real-Time Decoupled Monocular Gaussian Splatting SLAM*.
- **核心共识**：
  - 明确提出了**“必须用整系统帧率（Overall System FPS）替代单步渲染 FPS 来衡量 SLAM 实时性”**的标准。
  - 传统单进程架构中，高斯反向传播（Backward Pass）单步耗时 20–40 ms，一旦发生阻塞，相机图像队列就会丢帧。必须采用**多进程/多线程解耦架构**，将位姿跟踪、几何构建与辐射场训练彻底解耦于不同时钟频率。

---

## 4. 纯视觉高斯 SLAM 的四大致命局限（立论破局点）

通过对上述顶会文献的深剖，可以为硕士论文总结出纯视觉 3DGS-SLAM 面临的根本局限，从而顺理成章地引出本课题的研究动机：

1. **绝对公制尺度缺失与累积漂移**：  
   单目视觉无法获得物理世界的真实米制尺度，纯依靠相邻帧视差拟合高斯深度，在平移、悬停或长距离直线运动中必然累积严重的尺度漂移；即使 RGB-D 方案，室内红外测距范围也通常被局限在 4–5 米以内，在室外、强光或大空间下彻底瘫痪。
2. **弱纹理与剧烈光照变化下的跟踪失锁**：  
   高斯直接法跟踪完全依赖光度一致性假设（Photometric Consistency）。当机器人穿过白墙长廊、镜面地面或遭遇曝光突变时，光度误差梯度失去空间指向性，位姿估计立刻发散。
3. **高斯椭球穿插导致的几何退化**：  
   如专题一所述，现有高斯 SLAM 几乎全部采用 3DGS 椭球，缺乏严格的表面物理法向。渲染出的深度图边缘毛刺严重，无法提取出可用于移动机器人避障与路径规划的高质量连续实体表面网格。
4. **在线流式更新下的灾难性震荡**：  
   多数离线高斯方法依赖数十次跨视角回访优化。在线 SLAM 中，相机单向向前行进，历史视角观察不足。若沿用离线增密与重置规则，会导致新旧高斯发生拓扑撕裂，显存失控或误删可用地图。

---

## 5. 代表性神经与高斯 SLAM 系统横向对比表

| 系统名称 | 发表出处 | 核心表征 | 传感器输入 | 跟踪帧率 (FPS) | 真实整系统帧率 | 尺度稳定性 | 表面网格重建 |
|---|---|---|---|---|---|---|---|
| **iMAP** | ICCV 2021 | 单一全局 MLP | RGB-D | ~10 | ~2 FPS (极慢) | 依赖RGB-D | 较差 (过度平滑) |
| **NICE-SLAM** | CVPR 2022 | 分层体素特征网格 | RGB-D | ~5 | ~1 FPS | 依赖RGB-D | 良好 (TSDF提取) |
| **Point-SLAM**| ICCV 2023 | 神经点锚定特征 | RGB-D | ~15 | ~1.5 FPS | 依赖RGB-D | 优异 (细节丰富) |
| **SplaTAM** | CVPR 2024 | 显式 3D 高斯 | RGB-D | 1–2 | ~0.5 FPS | 依赖RGB-D | 较差 (多孔浮漂物) |
| **MonoGS** | 3DV 2024 | 显式 3D 高斯 | 单目 RGB | ~0.5 | ~0.2 FPS | **严重尺度漂移** | 差 (无几何法线) |
| **Photo-SLAM**| CVPR 2024 | ORB稀疏点 + 3DGS | 单目/双目/RGBD | 40+ (ORB) | ~15–20 FPS | 依赖前端 | 差 (无法出实体网格) |
| **GS-SLAM** | CVPR 2024 | 自适应 3D 高斯 | RGB-D | ~10 | ~3–5 FPS | 依赖RGB-D | 较差 |
| **本文方案** | 硕士学位论文 | **显式二维高斯面元(2DGS)** | **LiDAR + RGB + IMU** | **20–40 Hz (LIVO)** | **21–24 Hz (全在线)** | **公制绝对基准** | **优异 (严谨法向网格)** |
