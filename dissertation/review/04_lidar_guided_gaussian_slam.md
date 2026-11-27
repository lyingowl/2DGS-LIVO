# 专题四：激光几何先验与高斯泼溅融合建图系统前沿

> 本专题聚焦计算机视觉与机器人交叉领域的前沿方向：**激光几何先验驱动的可微高斯建图与 SLAM 系统**。基于 2026-11-25/26 的原文与仓库查新核验（详见 [baseline_comparability_20261125.md](../../research/evidence/literature/baseline_comparability_20261125.md) 与 [bib_cleanup_20261126.md](../../research/evidence/literature/bib_cleanup_20261126.md)），系统剖析 **GS-LIVM（ICCV 2025）**、**LIV-GaussMap（IEEE RA-L 2024）**、**GS-LIVO（arXiv:2501.08672）**、**MM-Gaussian（arXiv:2404.04026）** 与 **Gaussian-LIC（ICRA 2025）/ Gaussian-LIC2（arXiv:2507.04004）**，并严格遵循 [claim_ledger.md](../../research/claims/claim_ledger.md) 的 A/B/C 三分纪律区分**已有实测基础（A）**、**待验证创新假设（B）**与**候选目标（C）**。

---

## 1. 跨模态结合的演进脉络与前沿格局

如前三专题所述，纯视觉 3DGS-SLAM 面临**“无绝对公制尺度、弱纹理易失锁、单帧建图优化昂贵”**的痛点；而以 FAST-LIVO2（Zheng et al., IEEE T-RO 2025）为代表的多传感器里程计面临**“输出点云离散稀疏、缺乏连续表面法向与高质量新视角合成能力”**的局限。2024–2025 年间，学术界已形成一批在线 LiDAR–Inertial–Visual 高斯建图系统：

```text
               ┌────────────────────────────────────────────────────┐
               │           激光先验与高斯建图结合演进格局            │
               └────────────────────────┬───────────────────────────┘
                                        │
            ┌───────────────────────────┴───────────────────────────┐
            ▼                                                       ▼
【早期/离线启发阶段 (2023–2024)】                        【在线多模态实时系统 (2024–2025)】
- 将全量激光点云作为离线 3DGS 初始化输入               - LIV-GaussMap (IEEE RA-L 2024)
- 仅作为离线 COLMAP SfM 点云的外部替代品                - MM-Gaussian (arXiv:2404.04026)
- 忽略在线数据时序流与受限预算调度                      - Gaussian-LIC (ICRA 2025) / LIC2 (arXiv:2507.04004)
- 算力与显存无限制 (台式机 24 GB RTX 3090/4090)         - GS-LIVM (ICCV 2025) / GS-LIVO (arXiv:2501.08672)
                                                                    │
                                        ┌───────────────────────────┘
                                        ▼
                【本文查新后聚焦的四大未充分解决的系统-算法协同难题】
                1. 独立 6 GB 显存 + 短滑窗有限步数下的离窗灾难性遗忘 (Δ_forget)
                2. 非重复扫描稀疏 LiDAR + 未知运动类别的轻量无大模型动态过滤
                3. 2DGS 定向面元在有限基元预算下的曲率-密度分配与动态误增密抑制
                4. 多速率异构异步解耦 + 在线拓扑重置恢复与前端内存有界
```

> **查新表述护栏**：结合 LIVO 与高斯泼溅、利用 LiDAR 协方差/体素初始化高斯、采用边缘硬件滑窗卸载或随机历史帧回放均已有 2024–2025 年公开工作，学位论文**不得**将这些通用原理本身宣称为首次提出，而应将差异化精确锚定在 **2DGS 定向面元 + 类无关稀疏多模态可信度（模块 D）+ 遗忘与可信度感知三层预算调度（模块 B）+ 静态可信度门控曲率自适应增密（模块 G）** 的协同机制上。

---

## 2. 领域前沿代表作详细剖析（已核验原文/仓库事实）

### 2.1 GS-LIVM：体素高斯过程与协方差驱动的在线 LIV 建图（ICCV 2025）
- **核实出处**：Yusen Xie, Zhenmin Huang, Jin Wu, Jun Ma（HKUST / HKUST-GZ）, *GS-LIVM: Real-Time Photo-Realistic LiDAR-Inertial-Visual Mapping with Gaussian Splatting*, **ICCV 2025**（`arXiv:2410.17084`，开源协议 GPL-3.0，`xieyuser/GS-LIVM`，`references.bib` 键 `xie2025gslivm`）。
- **核心机制（原文与只读源码核实）**：
  - 采用自包含的紧耦合 **ESIKF + 光流跟踪**前端（订阅 `livox_ros_driver2/CustomMsg` 或 `PointCloud2`、IMU 与 RGB），核心构建链不依赖 TensorRT 或预训练深度补全权重。
  - 提出 **体素高斯过程回归（Voxel Gaussian Process Regression, VGPR）** 平滑室外稀疏、非均匀 LiDAR 观测，并以**协方差中心化**方式直接初始化 **3D 高斯椭球（3DGS）** 的旋转与尺度，配合自定义 CUDA 核实现在线体素 3DGS 建图。
- **与本文的差异及协议局限**：
  1. 仍采用 **3DGS 椭球**表征（而非 2DGS 定向面元），未针对等基元数曲率误差上界与 2D 面元法向一致性优化；
  2. 面向静态大尺度室外场景设计，未建立面向未知动态类别的无大模型时空可信度滤波；
  3. 仓库源码只读核实（[external_online_selection.md](../../docs/arch/external_online_selection.md)）：`camera.cu`/`rasterizer.cu` 按对称 FoV 构造投影且未单独传非中心 $(c_x, c_y)$，默认 `saveRender()` 渲染训练相机 `_cameras` 而非严格 held-out 留出集；其在 6 GB 显卡上的实际峰值显存仍为 `unknown`（已列为 G9 下一受控 30 s smoke 第一顺位候选）。

---

### 2.2 LIV-GaussMap（IEEE RA-L 2024）与 GS-LIVO（arXiv:2501.08672）
- **核实出处**：
  - **LIV-GaussMap**：Sheng Hong, Junjie He, Xinhu Zheng, Chunran Zheng, Shaojie Shen（HKUST）, *LIV-GaussMap: LiDAR-Inertial-Visual Fusion for Real-time 3D Radiance Field Map Rendering*, **IEEE RA-L**, vol. 9, no. 11, pp. 9765–9772, 2024（`arXiv:2401.14857`，`hong2024livgaussmap`）。
  - **GS-LIVO**：Sheng Hong, Chunran Zheng, Yishu Shen, Changze Li, Fu Zhang, Tong Qin, Shaojie Shen（HKUST Aerial Robotics Group）, *GS-LIVO: Real-Time LiDAR, Inertial, and Visual Multi-sensor Fused Odometry with Gaussian Mapping*, **arXiv:2501.08672**, 2025（开源 `HKUST-Aerial-Robotics/GS-LIVO`，`hong2025gslivo`）。
- **核心机制**：
  - **LIV-GaussMap** 将激光-惯导定位与可微高斯辐射场紧耦合，提出基于体素密度的 3D 高斯管理。
  - **GS-LIVO** 进一步采用紧耦合 **IESKF** + **CPU 托管哈希索引递归八叉树全局高斯图** + **GPU 局部滑动窗口高斯**，在嵌入式平台 **NVIDIA Jetson Orin NX（16 GB 统一 LPDDR5 内存）** 上演示了实时运行（检索摘要约 `48.3 ms` 处理时延）。
- **与本文的差异（关键查新边界）**：
  1. **不得宣称**“本文首次在受限/边缘硬件实现实时 LIVO-GS 建图”；须明确区分 **Jetson Orin NX 的 16 GB CPU/GPU 统一共享内存**与本文 **RTX 3060 Laptop 6 GB 独立 PCIe 显存硬天花板**；
  2. GS-LIVO 的滑窗侧重空间卸载省显存，未针对短滑窗离窗关键帧建立三层遗忘感知预算调度与重要性采样方差最小化（模块 B）；
  3. 两者均基于 **3DGS** 且假定静态世界，无针对未知动态类别的稀疏多模态可信度过滤（模块 D）与 2DGS 曲率-静态门控增密（模块 G）；GS-LIVO 在独立 6 GB 显卡上的实测峰值显存与 held-out 接口为 `unknown`。

---

### 2.3 MM-Gaussian（arXiv:2404.04026）
- **核实出处**：Chenyang Wu, Yifan Duan, Xinran Zhang, Yu Sheng, Jianmin Ji, Yanyong Zhang（USTC）, *MM-Gaussian: 3D Gaussian-based Multi-modal Fusion for Localization and Reconstruction in Unbounded Scenes*, **arXiv:2404.04026**, 2024（`wu2024mmgaussian`）。
- **核心机制与局限**：探索在无界场景下将多模态激光几何与 3D 高斯辐射场联合用于定位与重建，但仍面向静态假设与高算力台式机 GPU，未解决独立 6 GB 显存下的离窗遗忘调度与类别无关动态抗鬼影问题。

---

### 2.4 Gaussian-LIC（ICRA 2025）与 Gaussian-LIC2（arXiv:2507.04004）
- **核实出处**：
  - **Gaussian-LIC**：Xiaolei Lang, Laijian Li, Chenming Wu, Chen Zhao, Lina Liu, Yong Liu, Jiajun Lv, Xingxing Zuo（浙江大学 APRIL Lab 等）, *Gaussian-LIC: Real-Time Photo-Realistic SLAM with Gaussian Splatting and LiDAR-Inertial-Camera Fusion*, **ICRA 2025**（`arXiv:2404.06926`，开源 GPL-3.0，`APRIL-ZJU/Gaussian-LIC`，`lang2025gaussianlic`）。
  - **Gaussian-LIC2**：Xiaolei Lang, Jiajun Lv, Kai Tang, Laijian Li, Jianxin Huang, Lina Liu, Yong Liu, Xingxing Zuo, *Gaussian-LIC2: LiDAR-Inertial-Camera Gaussian Splatting SLAM*, **arXiv:2507.04004**, 2025（`lang2025gaussianlic2`）。
- **核心机制（原文与本地源码只读核实）**：
  - 采用纯 C++/CUDA **3DGS** 实现，依赖独立前端 **Coco-LIC** 连续时间里程计发布四路同步 ROS 话题；结合彩色 LiDAR 点与视觉三角化点初始化，并引入天空与曝光建模。
  - 利用渲染累计不透明度掩膜控制仅在未观测/不可靠区扩图；训练中**随机抽取历史关键帧子集与当前帧联合优化以缓解灾难性遗忘**；Gaussian-LIC2 进一步引入轻量零样本深度补全（SPNet 等）弥补稀疏 LiDAR 盲区。官方 README 声明测试于 **RTX 3090 / 4090（24 GB）**。
- **与本文的差异及本地源码级阻断**：
  1. **查新差异**：由于 Gaussian-LIC 已采用**均匀/随机历史关键帧回放**与不透明度掩膜扩图，本文模块 B 的增量必须明确界定为**静态可信度 $C_i$ × 遗忘度 $F_i$ × 误差 $E_i$ × 成本 $T_i$ 的三层预算调度 + 重要性采样（IS）修正 + 可选历史梯度保护**，而非泛称“首次使用历史回放”；
  2. **本地 G9 可行性实证**（[external_online_readiness.md](../../docs/graduation/external_online_readiness.md)）：本地源码盘点确认 Gaussian-LIC 存在 7 项硬阻断（`src/mapping.h` 硬编码 `512×640`/`480×640` SPNet TensorRT engine 与 D01 `320×240` 构造期硬冲突且关闭开关无效、缺失权重/CUDA 11.7/OpenCV 4.7/LibTorch/TensorRT/Coco-LIC、test 点云进入初始化无 held-out 隔离），当前保持 `BLOCKED / NOT READY`（6 GB 实测 VRAM 为 `unknown`）。

---

## 3. 激光–2DGS 融合的系统底座与待解算法瓶颈（严格 A/B/C 分离）

### 3.1 已验证系统底座（Category A，仅限原报告/审查限定条件）
1. **多速率异构异步解耦与前端内存有界**：FAST-LIVO2 前端（~20 Hz RGB/位姿、~40 Hz 配准点云）与后端 2DGS 异步解耦（中期 RTX 3060 Laptop 6 GB, 320×240 整卡峰值 ~2 GB，中位 `21.6–24.4 iter/s` [注：`iter/s` 非全流程 FPS]）；`OXF-RAM-FIX`（`DEC-025`）将 `fast_livo` 峰值 `Pss` 由 `11,210.1 → 1,279.7 MiB`（`-88.6%`），前 287 s 轨迹 SE3 RMSE `7.42 mm`。
2. **2D 面元法向冷启动与增量状态工程优化**：`TB-N1/N2` 通过局部点云法向初始化加速早期收敛（法向几何因果未测，独立 TLS 基线由 `OXF-FULL-B1-SUPP` 闭合：`140 s F1@0.10m = 0.5981`、`360 s = 0.5699`）；向量化去重降迭代耗时 `23%–25%`；在线透明度重置恢复（`0.01 → 0.10`）在配对测试中将剪枝保留率由 `0.257–0.275` 提升至 `0.886–0.887`。
3. **三项底层算法瓶颈实证（Phase 1 `DIAG-B/G/D` & Phase 2 `SCHED-B1/B2`、`CRED-D1`、`DENS-G1`）**：
   - **离窗遗忘与预算饿死（模块 B / `G14`）**：`DIAG-B` 实测 Oxford `216` 离窗帧中 `51.9%` 零回放、`out105` 遗忘斜率 `-2.663 dB/100 s`。`SCHED-B2` Stage 1（`DEC-052`, `closed_limited / ACCEPT WITH ERRATA`, 100 W / 1455 MHz + 6144 MiB 硬上限）在真实 GPU 上将离窗零回放压降至 **`3.24%` (`7/216`)**、窗尾 `min_updates 1 → 6`、峰值显存 `-618 MiB`（`4689 → 4071 MiB`）、`0` 泄漏/`0` OOM，但 `in23` NVS 略降 `-0.273 dB`、绝对 `iter/s 16.30 < 20`，`G14` 保持 open 待 `SCHED-B2-R2` 消融调优。
   - **无语义动态残差（模块 D / `G15`）**：`CRED-D1` / `CRED-D2` 预准备已在纯 CPU 达成单线程 `P95 = 15.44–19.09 ms <= 20 ms` 与静态 $\chi^2_{95}$ 误报 `-36.44%`；未知类别与在线 GPU 收益仍 `not_measured`（`CRED-D2` 为 `planned`）。
   - **曲率–密度失配与动态误增密（模块 G / `G16`）**：`DIAG-G` 实测 Oxford 解耦密度–曲率斜率仅 `0.304`（远低于理论 $2/3$）；`DENS-G1` / `DENS-G2` 预准备在纯 CPU 等总数条件下将斜率升至 `0.576`、$E_{\mathrm{bound}}$ 降 `-12.09%`、动态锥触发清零（`1,624 → 0`）、4 钩子 `P95 <= 7.75 ms`；真实 GPU 几何与鬼影收益仍 `not_measured`（`DENS-G2` 为 `planned`）。

---

## 4. 激光–高斯建图系统横向对比矩阵（已核验口径）

| 对比维度 | GS-LIVM (ICCV 2025) | GS-LIVO (arXiv:2501.08672) | Gaussian-LIC (ICRA 2025) | 本文系统（A 已有 / B-C 待完证） |
|---|---|---|---|---|
| **核心图元表征** | 3D 高斯椭球（体素 + VGPR） | 3D 高斯椭球（八叉树 + 滑窗） | 3D 高斯椭球（纯 C++/CUDA） | **2D 定向高斯面元（2DGS Surfel）** |
| **前端里程计** | 自包含 ESIKF + 光流 | 自包含紧耦合 IESKF | 独立 Coco-LIC（四路同步 ROS） | **FAST-LIVO2**（已实现 `OXF-RAM-FIX` 内存有界） |
| **稀疏 LiDAR 初始化** | VGPR 协方差中心化 | 哈希八叉树体素映射 | 彩色 LiDAR + 视觉三角化（LIC2 加 SPNet） | **距离分层去重 + PCA 法向（A）+ 曲率最优分配（B/G: CPU 闭环, GPU 待测）** |
| **显存与遗忘管理** | 体素 CUDA 核（回放细节 `unknown`） | CPU 全局八叉树 + GPU 局部滑窗（卸载） | 不透明度掩膜扩图 + **随机历史帧回放** | **三层遗忘/可信度感知固定预算调度 + IS 修正（B: Stage 1 抗饿死 PASS, `in23` 待 `R2`）** |
| **动态干扰处理** | 静态场景导向（动态机制 `unknown`） | 静态场景假设 | 静态场景假设（无动态过滤） | **中期行人框∩残差（A）→ 类无关自运动 $\chi^2$ + 稀疏 LiDAR 可信度（D: CPU 闭环, GPU/未知类待测）** |
| **官方测试硬件 / 6 GB 状态** | 论文卡型 `unknown`（6 GB 实测 `unknown`，G9 首选 smoke） | **Jetson Orin NX 16 GB 统一内存**（独立 6 GB `unknown`） | README 标 **RTX 3090/4090 24 GB**（本地 `BLOCKED/NOT READY`） | **RTX 3060 Laptop 6 GB（及 `100 W / 1455 MHz` + `6144 MiB` 实测 `0` OOM）** |
