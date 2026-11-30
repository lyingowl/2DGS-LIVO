# 专题二：从隐式神经 SLAM 到显式高斯视觉 SLAM 系统演进

> 本专题聚焦稠密视觉 SLAM 在过去五年的关键演化范式：从基于坐标多层感知机（MLP）的隐式神经辐射场 SLAM，演进至基于可微各向异性图元的显式三维高斯（3DGS）视觉 SLAM。所有发表会议/年份与论文标题已按 [references.bib](references.bib) 与 [bib_cleanup_20261126.md](../../research/evidence/literature/bib_cleanup_20261126.md) 逐条核验，正文评价口径与 [claim_ledger.md](../../research/claims/claim_ledger.md) 保持一致。

---

## 1. 视觉稠密建图的范式跃迁：隐式连续到显式图元

在经典视觉 SLAM（如 ORB-SLAM3、DSO）中，系统仅能重建稀疏或半稠密的特征点云，无法提供密集连续的表面几何；而基于深度相机的经典稠密系统（如 KinectFusion、ElasticFusion）受限于硬件测距噪声、大范围内存爆炸以及缺失光度辐射场渲染能力。

近年来，神经渲染技术的爆发推动了稠密视觉 SLAM 的两次技术更迭：

```text
[经典稀疏几何 SLAM]
ORB-SLAM2/3, DSO ──> 仅稀疏点云，无连续表面，无真实感渲染
      │
      ▼
[第一阶段：隐式神经辐射场 SLAM (2021–2023)]
iMAP (ICCV 2021) ──> 单一全局 MLP，严重过拟合与灾难性遗忘
NICE-SLAM (CVPR 2022) ──> 多分辨率分层特征网格，解耦几何与外观
Co-SLAM / ESLAM (CVPR 2023) ──> 混合坐标/哈希编码与三平面 SDF，加速收敛
Point-SLAM (ICCV 2023) ──> 基于神经点的锚定表征，提升细节自适应
      │ (本质瓶颈: 体渲染光线步进极慢，整系统吞吐普遍 <5 FPS，显存不可控)
      ▼
[第二阶段：显式三维高斯视觉 SLAM (2024–2025)]
SplaTAM (CVPR 2024) ──> 基于高斯轮廓与重渲染误差的 RGB-D 跟踪与建图
MonoGS (CVPR 2024) ──> 首个纯单目 3DGS-SLAM，联合优化相机位姿与高斯参数
GS-SLAM / Gaussian-SLAM (CVPR 2024) ──> 自适应高斯管理与子地图扩展
Photo-SLAM (CVPR 2024) ──> ORB 几何前端 + 3DGS 后端超轻解耦
FGS-SLAM / MonoGS++ (2025) ──> 频域/稀疏-稠密融合与单目加速解耦
      │ (本质瓶颈: 纯视觉单目尺度漂移、弱纹理退化、3D 椭球法向失真、大场景显存压力)
      ▼
[演进方向: LIVO 公制多模态先验 + 2DGS 面元 + 6 GB 预算与可信度协同优化 (本文切入点)]
```

---

## 2. 隐式神经辐射场 SLAM（NeRF-based SLAM）深度剖析

### 2.1 iMAP：神经隐式实时 SLAM 开山之作
- **完整引用**（`sucar2021imap`）：
  > Edgar Sucar, Shikun Liu, Joseph Ortiz, Andrew J. Davison.  
  > **iMAP: Implicit Mapping and Positioning in Real-Time**.  
  > *IEEE/CVF International Conference on Computer Vision (ICCV) 2021*, pp. 6229–6238.
- **核心架构**：首个利用多层感知机（MLP）作为单一全局场景表征的实时 RGB-D SLAM 系统，采用跟踪与建图双线程配合关键帧重放缓存池优化位姿与 MLP 权重。
- **致命缺陷**：全局 MLP 权重共享带来严重的**灾难性遗忘（Catastrophic Forgetting）**，且光线步进计算昂贵，难以保留锐利细节与满足高帧率需求。

---

### 2.2 NICE-SLAM 与 ESLAM：分层特征网格与混合 SDF 解耦
- **代表引用**（`zhu2022nice`, `johari2023eslam`）：
  > 1. Zihan Zhu, Songyou Peng, Viktor Larsson, Weiwei Xu, Hujun Bao, Zhaopeng Cui, Martin R. Oswald, Marc Pollefeys. **NICE-SLAM: Neural Implicit Scalable Encoding for SLAM**. *CVPR 2022*, pp. 12738–12747.  
  > 2. Mohammad Mahdi Johari, Camilla Carta, François Fleuret. **ESLAM: Efficient Dense SLAM System Based on Hybrid Representation of Signed Distance Fields**. *CVPR 2023*, pp. 17408–17419.
- **突破与不足**：空间局部特征网格（NICE-SLAM）与多尺度三平面 SDF（ESLAM）大幅缓解了灾难性遗忘并加速了几何收敛，但体渲染采样耗时与大范围三维网格内存增长仍限制了其在边缘端实时部署。

---

### 2.3 Point-SLAM：基于可动神经点的无网格自适应表征
- **完整引用**（`sandstrom2023pointslam`）：
  > Erik Sandström, Yue Li, Luc Van Gool, Martin R. Oswald.  
  > **Point-SLAM: Dense Neural Scene Reconstruction with Free-Form Points**.  
  > *IEEE/CVF International Conference on Computer Vision (ICCV) 2023*, pp. 18418–18428.
- **对本课题的启示**：摒弃刚性三维体素网格，直接依据点云与高频梯度自适应分布神经点，证明了**显式离散几何图元**在空间自适应性与大场景内存控制上的优势。

---

## 3. 显式高斯视觉 SLAM（3DGS-based SLAM）爆发与代表作

2024 年起，可微高斯泼溅凭借前向瓦片光栅化的高速渲染重构了稠密视觉 SLAM 技术图景：

### 3.1 SplaTAM：基于高斯轮廓的密集追踪与建图
- **完整引用**（`keetha2024splatam`）：
  > Nikhil Keetha, Jay Karhade, Krishna Murthy Jatavallabhula, Gengshan Yang, Sebastian Scherer, Deva Ramanan.  
  > **SplaTAM: Splat, Track & Map 3D Gaussians for Dense RGB-D SLAM**.  
  > *IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) 2024*, pp. 21356–21366.
- **核心机制与瓶颈**：通过渲染累积不透明度轮廓（Silhouette）与 RGB-D 误差反向传播优化相机位姿并在未覆盖区域反投影扩图；但强依赖近距 RGB-D 深度输入，单帧多步优化耗时较长，整系统吞吐偏低。

---

### 3.2 MonoGS：首个纯单目 3DGS-SLAM
- **完整引用**（`matsuki2024monogs`）：
  > Hidenobu Matsuki, Riku Murai, Paul H. J. Kelly, Andrew J. Davison.  
  > **Gaussian Splatting SLAM**.  
  > *IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) 2024*, pp. 18039–18048.
- **核心机制与局限**：从纯单目 RGB 图像流联合优化相机位姿与 3D 高斯参数，提出几何验证关键帧管理与各向同性正则；但在无外部公制先验下存在单目尺度不确定性与漂移风险，且逐帧联合优化计算负担较重。

---

### 3.3 GS-SLAM 与 Gaussian-SLAM：自适应管理与子地图扩展
- **代表论文**（`yan2024gsslam`, `yugay2024gaussianslam`）：
  > 1. Chi Yan, Delin Qu, Dan Xu, Bin Zhao, Zhigang Wang, Dong Wang, Xuelong Li. **GS-SLAM: Dense Visual SLAM with 3D Gaussian Splatting**. *CVPR 2024*, pp. 21456–21465.  
  > 2. Vladimir Yugay, Yue Li, Theo Gevers, Martin R. Oswald. **Gaussian-SLAM: Photo-realistic Dense SLAM with Gaussian Splatting**. *CVPR 2024* (`arXiv:2312.10070`).
- **核心贡献**：GS-SLAM 引入粗精两级高斯管理与高效分面元采样；Gaussian-SLAM 引入子地图（Sub-mapping）架构，缓解了大场景全局优化下的显存与遗忘压力。

---

### 3.4 Photo-SLAM：几何前端与高斯后端的超轻解耦
- **完整引用**（`huang2024photoslam`）：
  > Huajian Huang, Longwei Li, Hui-liang Shen, Sai-Kit Yeung.  
  > **Photo-SLAM: Real-Time Simultaneous Localization and Photorealistic Mapping**.  
  > *IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) 2024*, pp. 21422–21431.
- **核心设计与警示**：采用 ORB 特征前端解耦高速跟踪与后端 3DGS 优化，凸显了**不能用纯渲染 FPS 代替整系统在线运行效率**的重要工程共识（在嵌入式边缘设备上跟踪与训练吞吐远低于桌面端纯渲染帧率）。

---

### 3.5 2025 前沿：FGS-SLAM 与 MonoGS++ 的架构反思
- **已核验代表论文**（`xu2025fgsslam`, `li2025monogsplus`）：
  > 1. **FGS-SLAM**（Yansong Xu, Junlin Li, Wei Zhang, Siyu Chen, Shengyong Zhang, Yuquan Leng, Weijia Zhou, `arXiv:2503.01109`, 2025）: *FGS-SLAM: Fourier-based Gaussian Splatting for Real-time SLAM with Sparse and Dense Map Fusion* —— 引入频域（Fourier）分析优化高斯初始化与增密，结合稀疏与稠密地图融合提升实时性。  
  > 2. **MonoGS++**（Ren-Wu Li, Wenjing Ke, Dong Li, Lu Tian, Emad Barsoum, `arXiv:2504.02437`, 2025）: *MonoGS++: Fast and Accurate Monocular RGB Gaussian SLAM* —— 面向纯单目 RGB 输入，通过在线视觉里程计稀疏点云、动态 3D 高斯插入与平面正则化显著加速单目高斯建图（相对基线 MonoGS 报告显著提速）。
- **对本论文的启示**：
  - 实时性评价必须拆分**采集输入帧率、前端位姿频率、后端优化迭代率（`iter/s`）、纯渲染 FPS 与地图首次可用延迟**，避免将单步渲染速度混同为全流程实时闭环（参见 [thesis_innovation_and_targets_20261122.md](../thesis_innovation_and_targets_20261122.md) §1.1）。

---

## 4. 纯视觉高斯 SLAM 的四大局限（引入 LIVO 与 2DGS 的动机）

1. **绝对公制尺度缺失与长距漂移**：单目视觉存在内在尺度不确定性；RGB-D 红外深度有效测距受限于室内数米范围，室外强光与大空间下难以维持。
2. **弱纹理与光照剧变下的跟踪失锁**：依赖光度一致性假设的视觉前端在白墙长廊、暗光或曝光突变中易退化。
3. **3D 高斯椭球穿插导致的几何表面退化**：三维椭球在多视角交叉处缺乏唯一表面法向，不利于物理量测与机器人避障网格提取。
4. **流式小预算下的离窗遗忘与动态干扰**：单向移动轨迹中每帧可获梯度更新有限，且纯视觉方案在无大模型辅助时难以稳健过滤未知动态物体。

---

## 5. 代表性神经与高斯视觉 SLAM 横向对比表（已核验出处）

| 系统名称 | 已核验发表出处 | 核心表征 | 传感器输入 | 尺度稳定性 | 表面法向/几何约束 | 与本文定位边界 |
|---|---|---|---|---|---|---|
| **iMAP** | ICCV 2021 | 单一全局 MLP | RGB-D | 依赖近距深度 | 过度平滑 | 隐式神经开山基线 |
| **NICE-SLAM** | CVPR 2022 | 分层体素特征网格 | RGB-D | 依赖近距深度 | 较好（TSDF） | 空间局部性缓解遗忘 |
| **ESLAM** | CVPR 2023 | 多尺度三平面 SDF | RGB-D | 依赖近距深度 | 较好（SDF） | 混合隐式提速基线 |
| **Point-SLAM** | ICCV 2023 | 神经点锚定特征 | RGB-D | 依赖近距深度 | 较好 | 显式自适应点云先驱 |
| **SplaTAM** | CVPR 2024 | 显式 3D 高斯 | RGB-D | 依赖近距深度 | 较差（3D 椭球） | 首个端到端 RGB-D 3DGS |
| **MonoGS** | **CVPR 2024** | 显式 3D 高斯 | 单目 RGB | 单目尺度漂移 | 较差 | 首个纯单目 3DGS |
| **Gaussian-SLAM** | **CVPR 2024** | 子地图 3D 高斯 | RGB-D | 依赖近距深度 | 一般 | 子地图控显存思想 |
| **GS-SLAM** | CVPR 2024 | 自适应 3D 高斯 | RGB-D | 依赖近距深度 | 一般 | 粗精两级增密 |
| **Photo-SLAM** | CVPR 2024 | ORB 特征 + 3DGS | 单目/双目/RGB-D | 依赖前端 | 较差 | 前后端异步解耦参照 |
| **FGS-SLAM / MonoGS++** | arXiv 2025 | 频域/解耦 3DGS | RGB-D / 单目 RGB | 依赖视觉/深度 | 一般（含平面正则） | 2025 视觉高效演进 |
| **本文系统** | 硕士学位论文 | **显式 2D 高斯面元（2DGS）** | **LiDAR + RGB + IMU (LIVO)** | **绝对公制尺度** | **解析切平面法向 + 曲率自适应（G）** | **6 GB 严格在线因果：前端 `20–40 Hz`、后端优化 `~15.6–24.4 iter/s`（口径按硬件/锁频分列，非全流程 FPS）** |
