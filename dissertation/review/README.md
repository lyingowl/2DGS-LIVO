# 硕士毕业论文文献综述与前沿调研知识库

> **论文题目候选**（依 2026-11-22 重构讨论）：《面向复杂动态场景的可信观测与计算预算协同优化实时二维高斯建图方法》 / 《面向资源受限多模态 SLAM 的时空可信度感知与在线二维高斯地图优化》  
> **所属领域**：移动机器人自主建图与定位 / 三维计算机视觉 / 激光-惯导-视觉多模态融合 / 可微高斯辐射场  
> **面向阶段**：硕士学位论文绪论（Ch.1）与相关工作（Ch.2）写作、技术脉络梳理与查新差异化边界锚定  
> **核验状态**：2026-11-26/27 已完成全库 BibTeX 核查（`52` 条已核实条目，0 占位伪造编号，详见 [bib_cleanup_20261126.md](../../research/evidence/literature/bib_cleanup_20261126.md)）与四大重点外部基线可比性审计（[baseline_comparability_20261125.md](../../research/evidence/literature/baseline_comparability_20261125.md)）；正文严格遵循 [claim_ledger.md](../../research/claims/claim_ledger.md) 的 A/B/C 三分与 [DEC-056](../../research/decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行) 实测口径。

---

## 1. 知识库目录结构与模块规划

本知识库专为硕士毕业论文的**绪论（Ch.1）**与**文献综述（Ch.2）**撰写而构建。围绕“激光-视觉多模态融合”、“2D 高斯面元表征”、“受限显存与有限预算在线调度”以及“类别无关动态可信度与抗鬼影保护”四个核心维度，对顶会（CVPR, ICCV, ECCV, NeurIPS, SIGGRAPH, ACM MM, ICRA, IROS）与顶刊（ACM TOG, IEEE T-RO, IEEE RA-L）代表作进行系统性解构、横向对比与查新边界界定。

```text
dissertation/review/
├── README.md                              # 本文档：知识库导航、研究主线与使用说明
├── 00_lineage_and_evolution_map.md        # 核心全景：领域技术演进总谱系与继承关系图谱（Ch.1–Ch.2）
├── 01_3dgs_and_surfel_representations.md  # 专题一：3DGS 与显式几何面元（2DGS/SuGaR/GOF等）表征演进
├── 02_neural_and_gaussian_slam.md         # 专题二：从隐式神经 SLAM 到显式高斯视觉 SLAM 系统演化
├── 03_lio_livo_multisensor_slam.md        # 专题三：激光雷达/惯导/视觉紧耦合里程计（LIO/LIVO）演进与先验特性
├── 04_lidar_guided_gaussian_slam.md       # 专题四：激光几何先验与高斯泼溅融合建图前沿（已核验）
├── 05_dynamic_slam_and_antighosting.md    # 专题五：动态场景感知、抗鬼影机制与地图保护策略演变（已核验）
├── 06_thesis_introduction_synthesis.md    # 写作蓝本：毕业论文 Ch.1 核心素材、科学问题与 A/B/C 论断对齐
└── references.bib                         # 已核验 BibTeX 数据库（52 条实证文献，0 占位伪造编号）
```

---

## 2. 核心研究线索与四大核心矛盾

在硕士毕业论文的撰写中，文献综述必须紧密围绕**拟解决的核心科学-系统矛盾**展开，而非论文摘要罗列。结合 2026-11-22 重构后的创新主线（**观测可信度 `D` → 训练预算与抗遗忘调度 `B` → 静态可信度约束自适应增密 `G`**），本综述聚焦以下四大技术断层：

### 矛盾一：体积渲染的外观拟合 vs 实体表面几何与有限基元效率的退化
- **演进路线**：NeRF（隐式体渲染） $\rightarrow$ 3DGS（显式三维椭球） $\rightarrow$ 2DGS / SuGaR / GOF（几何正则面元，ACM TOG / CVPR 2024）
- **核心瓶颈**：标准 3DGS 三维椭球在多视线交叉处易产生漂浮物与法向失真；2DGS 提供了严格的切平面法向与射线-面元解析交点，但在在线流式小迭代下对初始化法向、不透明度重置与有限面元曲率分配高度敏感。

### 矛盾二：纯视觉高斯 SLAM 的尺度漂移与高算力开销 vs 6 GB 消费级平台的在线因果需求
- **演进路线**：iMAP / NICE-SLAM / ESLAM / Point-SLAM $\rightarrow$ SplaTAM / MonoGS / GS-SLAM / Gaussian-SLAM（CVPR 2024） $\rightarrow$ Photo-SLAM / FGS-SLAM / MonoGS++（2024–2025）
- **核心瓶颈**：纯视觉/单目高斯 SLAM 缺乏绝对公制尺度、弱纹理易失锁，且高迭代优化导致整系统吞吐偏低（不能用纯渲染 FPS 替代整系统在线效率）；同时，离线或大显存方案难以直接迁移至 6 GB 独立显存的严格在线因果约束（禁止回放后离线精修）。

### 矛盾三：高频多传感器 LIVO 流 vs 独立 6 GB 显存下有限训练预算的离窗灾难性遗忘
- **演进路线**：LOAM $\rightarrow$ FAST-LIO2（IEEE T-RO 2022） $\rightarrow$ R3LIVE / FAST-LIVO2（IEEE T-RO 2025） $\rightarrow$ 多模态激光-高斯建图（LIV-GaussMap [RA-L 2024] / MM-Gaussian [arXiv:2404.04026] / Gaussian-LIC [ICRA 2025] & LIC2 [arXiv:2507.04004] / GS-LIVM [ICCV 2025] / GS-LIVO [arXiv:2501.08672]）
- **核心瓶颈**：尽管 GS-LIVO 已在 Jetson Orin NX（16 GB 统一内存）演示滑窗卸载、Gaussian-LIC 已采用随机历史关键帧回放，但在 **6 GB 独立 PCIe 显存 + 短滑窗有限步数**下，均匀/随机回放仍会引发严重离窗饿死与质量退化（`DIAG-B` 实测 Oxford 离窗零回放 `51.9%`）。必须构建**静态可信度与遗忘感知的三层固定预算调度（模块 B）**及**前端内存有界与在线拓扑防崩塌机制**。

### 矛盾四：未知动态物体的鬼影污染 vs 闭集语义漏检、基础大模型高开销与 3D 硬删退化扩散
- **演进路线**：经典语义几何剔除（DynaSLAM, DS-SLAM） $\rightarrow$ 动态隐式神经场（RoDyn-SLAM / DynaMoN, RA-L 2024） $\rightarrow$ 4D 动态高斯（4D-GS / Deformable 3DGS）与静态地图纯化（WildGaussians [NeurIPS 2024] / WildGS-SLAM [CVPR 2025] / SLAM-X [ACM MM 2025] / DL-SLAM [arXiv:2607.01860]）
- **核心瓶颈**：闭集语义框漏检未知非行人类别且静止行人误报高（中期约 `46%`）；WildGS-SLAM（DINOv2+MLP + Global BA/Refinement，~0.5–2 FPS）与 SLAM-X（零样本大模型）受限于显存与延迟难以满足 6 GB 实时因果闭环；非重复扫描 LiDAR 单帧稀疏难以单独门控；直接 3D 硬删除会诱发静态背景“退化扩散”（中期实测 `-6.03 dB`）。因此需要**零基础大模型的 LIVO 自运动补偿光流 $\chi^2$ + 稀疏 LiDAR 三态静态可信度（模块 D）**，配合**非破坏性软后验损失加权与静态可信度门控 2DGS 增密（模块 G）**。

---

## 3. 各章节文件与论文专题速查索引

| 专题文件 | 对应论文章节 | 核心覆盖方法与已核验代表作 |
|---|---|---|
| **00 演进图谱** | Ch.1 引论 / Ch.2 全局背景 | 贯通计算机视觉、机器人学与多传感器融合的总体演进树与学术谱系 |
| **01 3DGS与面元** | Ch.2 辐射场表征与几何重建 | 3DGS, 2DGS, SuGaR, GOF (TOG 2024), Scaffold-GS, Mip-Splatting, Compact 3DGS, 4D-GS |
| **02 神经与高斯SLAM** | Ch.2 视觉与神经稠密 SLAM | iMAP, NICE-SLAM, Co-SLAM, ESLAM (CVPR 2023), Point-SLAM, SplaTAM, MonoGS (CVPR 2024), GS-SLAM, Gaussian-SLAM (CVPR 2024), Photo-SLAM, FGS-SLAM, MonoGS++ |
| **03 LIO/LIVO体系** | Ch.2 激光惯导里程计与状态估计 | LOAM, LeGO-LOAM, LIO-SAM, FAST-LIO2, Point-LIO, R3LIVE, FAST-LIVO2 (T-RO 2025) |
| **04 激光-高斯融合** | Ch.2 几何先验驱动的高斯建图 | GS-LIVM (ICCV 2025), LIV-GaussMap (RA-L 2024), GS-LIVO (arXiv:2501.08672), MM-Gaussian (arXiv:2404.04026), Gaussian-LIC (ICRA 2025), Gaussian-LIC2 (arXiv:2507.04004) |
| **05 动态场景与抗鬼影** | Ch.2 动态 SLAM 与辐射场纯化 | DynaSLAM, DS-SLAM, RoDyn-SLAM (RA-L 2024), DynaMoN (RA-L 2024), WildGaussians (NeurIPS 2024), WildGS-SLAM (CVPR 2025), SLAM-X (ACM MM 2025), DL-SLAM (arXiv:2607.01860) |
| **06 引论写作蓝本** | Ch.1 绪论主体写作模板 | 研究背景、科学矛盾提炼、D/B/G 三大创新路线与 A/B/C 证据对齐矩阵 |
| **references.bib** | 毕业论文参考文献库 | 已全量核验的标准 BibTeX 数据库（`52` 条实证条目，0 占位伪造编号） |

---

## 4. 毕业论文写作与证据纪律提醒

1. **拒绝无脉络罗列与越界查新**：按技术瓶颈组织段落；明确尊重前人边界（不宣称首次结合 LIVO+GS、不宣称首次边缘滑窗/随机历史回放/无语义动态过滤），把独创性落到 **6 GB 独立显存严格因果约束下的 D + B + G 协同机制**。
2. **严格遵守 A / B / C 证据三分（[claim_ledger.md](../../research/claims/claim_ledger.md)）**：严禁将尚未测量的 Track B 未知动态类别 `macro-F1`、Stage 2 M3DGR 动态去鬼影 GPU 收益或前端定位反馈（`E2`, `not_measured`）写成已完成实测结果；明确区分 `iter/s`（优化迭代率）、输入帧率与纯渲染 FPS。
3. **术语与口径一致**：统一使用 3DGS、2DGS（Surfel）、LIVO、Loss Masking / Soft Posterior Weighting、$\Delta_{\mathrm{forget}} = \mathrm{PSNR}_{\mathrm{leave}} - \mathrm{PSNR}_{\mathrm{final}}$ 与 DEC-014 留出主口径（D01=`fixed40`, Oxford=`in23`，严禁回放后离线追加训练）。
