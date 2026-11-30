# 领域技术演进总谱系与继承关系图谱 (Lineage & Evolution Map)

> 本文档梳理了从经典几何感知、神经辐射场到多模态高斯泼溅 SLAM 的全局演化轨迹，为硕士毕业论文第 1 章“绪论”和第 2 章“国内外研究现状”提供宏观理论框架与叙事骨架。所有文献年份与出处已按 [references.bib](references.bib) 与 [bib_cleanup_20261126.md](../../research/evidence/literature/bib_cleanup_20261126.md) 核验，本文方案状态严格对齐 [claim_ledger.md](../../research/claims/claim_ledger.md) 与 [DEC-056](../../research/decisions.md#dec-056-phase-a-a0--cred-d3--dens-g3--freeze-gate-f1结案与-stage-2-放行)（严禁将 `not_measured` 项写成已证实结论）。

---

## 1. 全局技术演进总路线图 (Master Roadmap)

从三维场景感知与空间建图的宏观演变历史来看，该领域主要经历了**四次技术范式转移（Paradigm Shifts）**：

1. **范式一：经典几何重构与特征跟踪时代（2010–2020）**  
   - 依赖手工设计的几何特征或直接点云配准，基于非线性最小二乘（BA）或迭代误差状态卡尔曼滤波（ESIKF）估计位姿。  
   - 代表体系：ORB-SLAM3、LOAM、FAST-LIO2。  
   - 特点：几何精度高、鲁棒性强，但输出地图为稀疏/离散结构，无法实现高保真连续表面重构与新视角合成。

2. **范式二：连续隐式神经场与神经 SLAM 时代（2020–2023）**  
   - 引入多层感知机（MLP）或可微多分辨率特征网格表征场景连续密度场与颜色场，利用体渲染（Volume Rendering）端到端优化。  
   - 代表体系：NeRF、iMAP、NICE-SLAM、ESLAM、Point-SLAM。  
   - 痛点：光线步进采样计算昂贵，整系统吞吐低，面临灾难性遗忘与显存过度消耗。

3. **范式三：显式可微高斯泼溅时代（2023–2024）**  
   - 采用各向异性三维高斯椭球作为显式辐射场图元，基于瓦片化可微光栅化实现高速渲染。  
   - 代表体系：3DGS（TOG 2023）、SplaTAM / MonoGS / GS-SLAM / Gaussian-SLAM / Photo-SLAM（CVPR 2024）。  
   - 痛点：纯视觉单目尺度漂移、弱纹理失锁；三维椭球在视线交叉处产生漂浮物与法向失真，难以直接提取高精度实体表面。

4. **范式四：多模态先验融合、面元几何正则、受限预算调度与类无关抗动态时代（2024–至今，本文所在前沿）**  
   - 结合 LIO/LIVO（FAST-LIVO2）的绝对公制尺度与高频位姿先验，采用二维高斯面元（2DGS）强化表面法向约束，并面向独立 6 GB 显存严格因果约束推进**观测可信度（模块 D）→ 遗忘感知预算调度（模块 B）→ 静态可信度约束曲率增密（模块 G）**协同优化。  
   - 代表探索：2DGS（TOG 2024）、LIV-GaussMap（RA-L 2024）、GS-LIVM（ICCV 2025）、GS-LIVO（arXiv:2501.08672）、Gaussian-LIC（ICRA 2025）/ LIC2（arXiv:2507.04004）、WildGS-SLAM（CVPR 2025）、SLAM-X（ACM MM 2025）与本文系统。

```mermaid
flowchart TD
    classDef classic fill:#f2f4f8,stroke:#4a5568,stroke-width:1px;
    classDef nerf fill:#e1f5fe,stroke:#0288d1,stroke-width:1px;
    classDef gs fill:#e8f8f5,stroke:#26a69a,stroke-width:1px;
    classDef livo fill:#fff3e0,stroke:#f57c00,stroke-width:1px;
    classDef ours fill:#fce4ec,stroke:#d81b60,stroke-width:2px;

    %% Line 1: Scene Representation
    subgraph S1["场景三维表征演进 (Representation)"]
        A1["离散体素/点云/TSDF<br>(KinectFusion, VDB)"]:::classic --> A2["隐式连续神经辐射场<br>(NeRF, Instant-NGP)"]:::nerf
        A2 --> A3["显式三维高斯泼溅<br>(3DGS, Kerbl 2023)"]:::gs
        A3 --> A4["显式二维高斯面元<br>(2DGS, Huang 2024)"]:::gs
        A3 --> A5["表面对齐高斯<br>(SuGaR CVPR 2024, GOF TOG 2024)"]:::gs
    end

    %% Line 2: Visual SLAM
    subgraph S2["视觉与神经SLAM演进 (Visual/Neural SLAM)"]
        B1["经典几何特征SLAM<br>(ORB-SLAM2/3, DSO)"]:::classic --> B2["隐式神经SLAM<br>(iMAP, NICE-SLAM, ESLAM 2023)"]:::nerf
        B2 --> B3["点云神经SLAM<br>(Point-SLAM 2023)"]:::nerf
        B3 --> B4["显式高斯视觉SLAM<br>(SplaTAM, MonoGS, GS-SLAM 2024)"]:::gs
        B4 --> B5["解耦/高效视觉高斯SLAM<br>(Photo-SLAM 2024, FGS-SLAM/MonoGS++ 2025)"]:::gs
    end

    %% Line 3: LiDAR & LIVO
    subgraph S3["激光雷达与多模态紧耦合里程计 (LIO/LIVO)"]
        C1["经典激光里程计<br>(LOAM, LeGO-LOAM)"]:::classic --> C2["直接法紧耦合LIO<br>(FAST-LIO, FAST-LIO2)"]:::livo
        C2 --> C3["紧耦合点云LIO<br>(Point-LIO 2023)"]:::livo
        C2 --> C4["激光-惯导-视觉紧耦合<br>(R3LIVE 2022, FAST-LIVO2 T-RO 2025)"]:::livo
        C4 --> C5["多模态激光-高斯建图<br>(LIV-GaussMap 2024, GS-LIVM 2025,<br>GS-LIVO 2025, Gaussian-LIC 2025)"]:::gs
    end

    %% Line 4: Dynamic SLAM
    subgraph S4["动态环境感知与地图保护 (Dynamic SLAM)"]
        D1["传统几何/语义剔除<br>(DynaSLAM, DS-SLAM 2018)"]:::classic --> D2["动态隐式神经SLAM<br>(RoDyn-SLAM, DynaMoN 2024)"]:::nerf
        D2 --> D3["4D动态高斯与离线野外重建<br>(4D-GS 2024, WildGaussians NeurIPS 2024)"]:::gs
        D3 --> D4["动态静态纯化高斯SLAM<br>(WildGS-SLAM CVPR 2025,<br>SLAM-X ACM MM 2025, DL-SLAM 2026)"]:::gs
    end

    %% Convergence into Master Thesis
    A4 --> OURS["本文工作：<br>面向 6 GB 受限在线因果的<br>可信观测(D)+抗遗忘调度(B)+曲率增密(G) 2DGS 系统"]:::ours
    B5 --> OURS
    C5 --> OURS
    D4 --> OURS
```

---

## 2. 关键流派横向继承与技术断层矩阵

| 技术流派 | 已核验代表性工作 | 核心优势 | 存在的瓶颈 / 查新边界 | 对本论文的继承与差异化落脚点 |
|---|---|---|---|---|
| **传统几何 SLAM** | ORB-SLAM3 (T-RO 2021), KinectFusion | 跟踪快、几何结构明确 | 无视角相关光度辐射场渲染能力 | 借鉴关键帧与多视几何一致性约束 |
| **隐式神经 SLAM** | iMAP (2021), NICE-SLAM (2022), ESLAM (CVPR 2023), Point-SLAM (2023) | 连续隐式表达、自动补全 | 体渲染慢、滑窗遗忘明显、显存开销高 | 放弃体渲染 MLP，转向显式 2D 面元与显式回放池 |
| **显式高斯视觉 SLAM** | SplaTAM / MonoGS / GS-SLAM / Gaussian-SLAM / Photo-SLAM (CVPR 2024); FGS-SLAM / MonoGS++ (2025) | 可微光栅化高效渲染、显式梯度更新 | 单目尺度漂移、弱纹理退化、3D 椭球法向失真；不可用渲染 FPS 冒充整系统实时性 | 继承显式光栅化与异步解耦思想，引入绝对公制 LIVO 先验 |
| **二维高斯面元表征** | 2DGS (TOG 2024), SuGaR (CVPR 2024), GOF (TOG 2024) | 严格表面法向一致性与高质量表面提取 | 2DGS 对初始化旋转与在线小迭代重置极为敏感，且默认等尺度增密偏离最优曲率分布 | 选用 2DGS 内核，重构重置恢复裕度（A）并提出曲率-静态门控增密（模块 G，Freeze Gate F1 有条件冻结） |
| **激光-惯导-视觉紧耦合 (LIVO)** | FAST-LIO2 (2022), R3LIVE (2022), FAST-LIVO2 (T-RO 2025) | 高频鲁棒、绝对公制尺度、抗弱纹理与光照 | 输出离散点云无连续表面，长时运行时原始视觉地图存在内存线性增长 | 采用 FAST-LIVO2 为前端并落地 `OXF-RAM-FIX` 内存有界修复（峰值 `Pss -88.6%`，A-11） |
| **多模态激光-高斯建图** | LIV-GaussMap (RA-L 2024), MM-Gaussian (2024), Gaussian-LIC (ICRA 2025) & LIC2 (2025), GS-LIVM (ICCV 2025), GS-LIVO (2025) | 结合公制点云与高斯渲染；GS-LIVO 已演示 Orin NX 16 GB 统一内存滑窗；Gaussian-LIC 含随机历史回放 | 普遍基于 3DGS 与静态世界假设；随机回放未防独立 6 GB 显存下离窗饿死；缺乏类无关动态鲁棒性 | 差异化聚焦 **2DGS + 独立 6 GB 遗忘感知三层调度（模块 B）+ 曲率/静态门控增密（模块 G）** |
| **动态高斯 SLAM 与纯化** | RoDyn-SLAM / DynaMoN (RA-L 2024), WildGaussians (NeurIPS 2024), WildGS-SLAM (CVPR 2025), SLAM-X (ACM MM 2025), DL-SLAM (2026) | WildGS-SLAM/SLAM-X 实现无闭集语义动态过滤 | 依赖 DINOv2 / 零样本基础大模型与末段全局精修（~0.5–2 FPS，6 GB 风险极高）；直接 3D 硬删致退化扩散 | 提出**零大模型 LIVO 自运动补偿光流 $\chi^2$ + 稀疏 LiDAR 三态静态可信度（模块 D，`CRED-D3` 实时并发 `P95<=17.41 ms` PASS，未知类 Track B 与动态 GPU 仍 `not_measured`）** + 非破坏性软后验损失加权 |

---

## 3. 详细继承脉络展开

### 3.1 表征演进脉络：NeRF $\to$ 3DGS $\to$ 2DGS

```mermaid
graph TD
    N["NeRF (ECCV 2020)<br>隐式连续体渲染<br>优点: 真实感强<br>缺点: 光线采样慢"] --> GS["3DGS (TOG 2023)<br>显式3D高斯椭球 + 瓦片光栅化<br>优点: 高速训练与渲染<br>缺点: 体积重叠, 浮漂物, 法向失真"]
    GS --> SUGAR["SuGaR (CVPR 2024)<br>正则化约束3D高斯贴合表面"]
    GS --> GOF["GOF (ACM TOG 2024)<br>高斯不透明度场连续表面提取"]
    GS --> TWODGS["2DGS (ACM TOG 2024)<br>显式2D平面高斯面元 (Surfel)<br>射线-面元唯一交点 + 法向一致性"]
    TWODGS --> THESIS_REP["本文选型: 2DGS 面元表征<br>法向冷启动(A) + 重置恢复(A) + 曲率/静态门控自适应增密(模块 G)"]
```

- 3DGS 在多视角交叉时存在体积穿透模糊性，难以定义唯一表面法向；2DGS 将图元压缩至二维切平面，具备严谨的解析法向与射线交点。
- **本文继承与演进**：在在线流式短滑窗（每帧仅约 7 次有效更新）下，原生 2DGS 的透明度重置会误删大量正常面元。本文先在系统底座层重构了重置-剪枝恢复裕度（保留率 `0.26–0.28 → 0.89`，`A-05`），进而针对 `DIAG-G` 揭示的曲率-密度分配缺口（Oxford 实测对数斜率 `0.304` 远低于变分最优 $2/3$）设计模块 G（`DENS-G3` 已于 `DEC-056` 有条件冻结进入 Stage 2，静态 360 s TLS `chamfer -8.25%` vs `B3a`，动态遮挡后鬼影仍 `not_measured`）。

---

### 3.2 里程计与多模态建图脉络：LOAM $\to$ FAST-LIVO2 $\to$ LIVO-GS

```mermaid
graph LR
    L1["LOAM (RSS 2014)"] --> L2["LIO-SAM (IROS 2020)"]
    L1 --> FL1["FAST-LIO (RA-L 2021)"] --> FL2["FAST-LIO2 (T-RO 2022)<br>ikd-Tree + ESIKF"]
    FL2 --> R3["R3LIVE (T-RO 2022)"]
    FL2 --> FLV2["FAST-LIVO2 (T-RO 2025)<br>直接法紧耦合 LIVO"]
    FLV2 --> LIVOGS["多模态 3DGS 建图 (2024–2025)<br>LIV-GaussMap / GS-LIVM / GS-LIVO / Gaussian-LIC"]
    FLV2 --> THESIS_ODOM["本文底座与模块 B:<br>内存有界 FAST-LIVO2 (OXF-RAM-FIX)<br>+ 遗忘感知三层固定预算调度 (B3a)"]
```

- FAST-LIVO2（Zheng et al., IEEE T-RO 2025）实现了激光、惯导与视觉的直接法紧耦合状态估计，为后端提供公制位姿与配准点云；但长时大场景下视觉地图存在内存增长风险，本文通过 `OXF-RAM-FIX`（`DEC-025`）将 `fast_livo` 峰值 `Pss` 压降 `-88.6%`（`11,210 → 1,280 MiB`，轨迹 SE3 RMSE `7.42 mm`）。
- 面对 6 GB 独立显存与短滑窗离窗遗忘（`DIAG-B` 实测 `51.9%` 离窗零回放），模块 B（`SCHED-B2` / `B3a`, `DEC-052..054`）在严格零回放后离线训练下将离窗零回放降至 `2.31%`、窗尾 `min_updates` 提至 `6`、`all128` 中位 PSNR `+0.573 dB`，为多模块协同（`BD` / `BG` / `BDG`）提供了稳定的固定预算调度基础。

---

### 3.3 动态环境感知与地图纯化脉络：DynaSLAM $\to$ WildGS-SLAM / SLAM-X $\to$ 模块 D

```mermaid
graph TD
    D1["DynaSLAM / DS-SLAM (2018)<br>闭集语义分割 + 极线/光流<br>缺点: 延迟高, 漏检未知类"] --> D2["动态隐式神经SLAM (2024)<br>RoDyn-SLAM / DynaMoN (RA-L 2024)<br>缺点: 体渲染计算昂贵"]
    D2 --> D3A["4D 动态高斯与离线野外重建 (2024)<br>4D-GS (CVPR 2024) / WildGaussians (NeurIPS 2024)<br>非在线因果静态导航建图目标"]
    D2 --> D3B["静态纯化动态高斯SLAM (2025–2026)<br>WildGS-SLAM (CVPR 2025, DINOv2+MLP+Global BA)<br>SLAM-X (ACM MM 2025, 零样本分割) / DL-SLAM (2026)<br>局限: 基础模型显存/吞吐难以满足 6 GB 实时因果"]
    D3B --> THESIS_DYN["本文模块 D (G15):<br>零大模型 LIVO 自运动补偿光流 χ² + 稀疏 LiDAR 三态可信度<br>软静态后验损失加权 (防硬删退化扩散)<br>Phase A 冻结 (fast_dis 实时并发 P95<=17.41 ms); 未知类 Track B 待测"]
```

- 严格区分 **WildGaussians（NeurIPS 2024，离线外观嵌入）** 与 **WildGS-SLAM（CVPR 2025，单目 RGB、冻结 DINOv2 + 浅层 MLP 不确定性 + Global BA & Final Global Refinement，~0.5–2 FPS）**。
- 本文从中期“轻量语义行人框 ∩ 框内残差 + 非破坏性损失屏蔽”（A-01/A-04：避免硬删除 `-6.03 dB` 退化扩散，但存在未知类别漏检与 `~46%` 静止行人误报）升级至 **模块 D（`CRED-D3`）**：利用 LIVO 公制位姿与稀疏深度构造解析自运动补偿光流 $\chi^2$ + 三态因果可信度；已在 `DEC-056` 通过 Freeze Gate F1（闲置 D02 `P95 = 7.64–9.57 ms`、实时 SLAM 并发 `P95 = 16.15–17.41 ms <= 20.0 ms`、Oxford 静态 `bd_r2` 全划分超越 `B3a`），而**未知非行人类别 Track B（[track_b_capture_protocol.md](../../docs/graduation/track_b_capture_protocol.md)）与 Stage 2 M3DGR 动态防鬼影 GPU 实测仍为 `not_measured`**，主流程亦未接入前端定位反馈（扩展 E2 `not_measured`）。

---

## 4. 本论文的立论逻辑：观测可信度与双预算协同优化

```text
[应用边界]
6 GB 独立显存消费级移动平台 + 320×240 / ~20 Hz ROS 1× 严格在线因果（禁回放后离线精修）+ 未知动态干扰

  ├─ 问题 1：观测是否可靠？(模块 D / G15)
  │   └─ LIVO 自运动补偿光流 χ² + 稀疏 LiDAR/光度三态可信度 → 逐像素软静态后验 q_hat 与帧可信度 C_i
  │      [A: CRED-D3 Freeze Gate F1 PASS (并发 P95<=17.41 ms); C: Track B 未知类与动态 GPU 待测]
  ├─ 问题 2：有限训练时间用在哪里？(模块 B / G14)
  │   └─ 静态可信度与遗忘感知三层固定预算调度 + 空间锚点保留 + 裁剪 IS 修正
  │      [A: B3a 离窗零回放 51.85%->2.31%, all128 中位 +0.573 dB; C: 3-seed 与动态协同待测]
  └─ 问题 3：有限 2D 高斯面元用在哪里？(模块 G / G16)
      └─ 曲率最优密度分配 n*∝[Wκ²]^(1/3) + 静态可信度/FoV 门控增密与梯度门控分裂
         [A: DENS-G3 有条件冻结, bg_r2 TLS chamfer -8.25% vs B3a; C: Stage 2 遮挡后鬼影待测]
```
