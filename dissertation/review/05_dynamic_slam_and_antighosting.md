# 专题五：动态场景感知、抗鬼影机制与地图保护策略演变

> 本专题系统梳理传统视觉 SLAM、隐式神经 SLAM 及可微高斯辐射场在**动态复杂环境**中的抗干扰演进历程。依据 2026-11-25/26 的文献查新核验（[baseline_comparability_20261125.md](../../research/evidence/literature/baseline_comparability_20261125.md)、[bib_cleanup_20261126.md](../../research/evidence/literature/bib_cleanup_20261126.md)）与 2026-11-22 创新主线重构（[thesis_innovation_and_targets_20261122.md](../thesis_innovation_and_targets_20261122.md)），本专题显式区分 **WildGaussians（NeurIPS 2024）** 与 **WildGS-SLAM（CVPR 2025）**，并严格遵循 [claim_ledger.md](../../research/claims/claim_ledger.md) 划分 **Category A（中期及纯 CPU 实测事实）** 与 **Category B/C（未知类别与在线 GPU 待验证假设/目标）**。

---

## 1. 动态建图的学术演化大脉络

真实世界的移动机器人作业环境充斥着行人、推车、移动箱体等动态干扰，破坏了经典 SLAM 与辐射场的**“严格静态世界假设（Static World Assumption）”**：

```text
[经典动态视觉 SLAM (2018–2020)]
DynaSLAM (IEEE RA-L 2018) ──> Mask R-CNN 实例分割 + 多视几何极线校验 + 背景修复
DS-SLAM (IROS 2018)       ──> SegNet 语义分割 + 稀疏光流运动一致性检验
      │ (局限: 闭集语义无法识别未知移动类别; 深度网络推理开销高)
      ▼
[动态神经隐式 SLAM (2023–2024)]
RoDyn-SLAM (IEEE RA-L 2024) ──> RGB-D 动态神经辐射场 + 光流与语义掩膜
DynaMoN (IEEE RA-L 2024)    ──> DROID-SLAM 融合 HexPlane 动态 NeRF 与运动掩膜
      │ (局限: 体渲染计算昂贵, 难以满足在线实时预算)
      ▼
[高斯辐射场动态分流 (2024–2026)]
      ├────────────────────────────────────────────────┐
      ▼                                                ▼
【分支 A：4D 动态内容重建派】                【分支 B：静态地图纯化与抗鬼影派 (本文阵营)】
- 4D-GS / Deformable 3DGS (CVPR 2024)        - WildGaussians (NeurIPS 2024, 离线野外 3DGS)
- 引入时间维形变场复现动态目标运动            - WildGS-SLAM (CVPR 2025, 单目 DINOv2+MLP 不确定性)
- 弊端: 显存与参数开销高, 非导航静态地图目标   - SLAM-X (ACM MM 2025, 零样本分割+稀疏光流插件)
                                             - DL-SLAM (arXiv:2607.01860, 视觉双层概率)
                                                       │
                                                       ▼
                                     【低资源 LIVO-2DGS 面临的核心痛点】
                                     1. 闭集行人框漏检未知移动类别, 且静止行人误报占中期误报 ~46%
                                     2. 非重复扫描 LiDAR 单帧覆盖极稀疏, 无法直接照搬稠密深度门控
                                     3. 基础大模型 (DINOv2 / SAM) 难以塞入 6 GB 显存 + 20 Hz 实时流
                                     4. 三维硬删除误伤背景引发“退化扩散” (中期实测 -6.03 dB)
```

---

## 2. 代表性前沿工作深度剖析（已核验原文事实）

### 2.1 DynaSLAM 与 DS-SLAM：经典语义几何双重剔除
- **DynaSLAM（Béscos et al., IEEE RA-L 2018，`bescos2018dynaslam`）**：基于 ORB-SLAM2，结合 Mask R-CNN 闭集语义分割与多视极线几何残差剔除动态特征点并修复背景。局限在于 Mask R-CNN 推理耗时高，且闭集先验无法识别预定义类别之外的移动物体（如推车、箱子）。
- **DS-SLAM（Yu et al., IROS 2018，`chao2018dsslam`）**：采用 SegNet 语义分割结合 Lucas-Kanade 稀疏光流判断动态点；在弱纹理与遮挡边缘易发生光流发散或静态边界误伤。

---

### 2.2 严格区分：WildGaussians（NeurIPS 2024）vs WildGS-SLAM（CVPR 2025）
> **勘误说明**：早期综述草稿曾将两篇工作混写为“WildGS-SLAM (2024) 外观嵌入 + 鲁棒损失”。经 2026-11-25 原文核查，二者分属离线重建与在线单目 SLAM 两个独立工作，必须明确区分：

- **WildGaussians（Kulhánek, Peng, Kukelova, Pollefeys, Sattler, NeurIPS 2024，`arXiv:2407.08447`，`kulhanek2024wildgaussians`）**：
  - 面向**离线无约束多视角照片集（in-the-wild）**的 3DGS 重建，引入逐视角外观嵌入处理光照/曝光变化，并结合不确定性建模抑制瞬态遮挡物；属于离线优化范式，不适用于在线因果 SLAM。
- **WildGS-SLAM（Zheng, Zhu, Bieri, Pollefeys, Peng, Armeni, CVPR 2025，`arXiv:2504.03886`，`zheng2025wildgsslam`）**：
  - **纯单目 RGB** 3DGS SLAM 系统（无 LiDAR、无 IMU、无外部深度传感器），在 TUM RGB-D、Bonn RGB-D Dynamic 与自采 Wild-SLAM 数据集上评测。
  - **核心机制**：不依赖 YOLO/Mask R-CNN 等闭集语义分割，而是提取冻结预训练 **DINOv2** 稠密视觉特征并经浅层 **MLP** 在线预测逐像素不确定性图，在 Dense Bundle Adjustment（DBA）跟踪与 3DGS 建图优化中自动降权/过滤动态干扰；序列包含回环、Global BA 与末段 **Final Global Refinement**。
  - **与本文的差异与查新边界**：
    1. WildGS-SLAM 已实现**无闭集语义类别**的动态过滤，因此本文**不得宣称**“首次提出类无关动态 Gaussian SLAM”；
    2. 本质差异在**物理先验、严格因果性与计算预算**：WildGS-SLAM 依赖 DINOv2 + 单目度量深度估计 + 在线 MLP + 末段全局精修（非严格单通在线因果），在高端 GPU（如 RTX 4090）上吞吐约 **0.5–2 FPS**，官方文档亦提示遇 OOM 需手动降分辨率（6 GB 实测 `unknown`，风险极高）；本文模块 D 依托 LIVO 前端零额外网络开销的公制位姿与稀疏深度，以纯解析自运动补偿光流 $\chi^2$ + 三态因果滤波实现纯 CPU `P95 <= 20 ms`（`CRED-D1` / `CRED-D2` 预准备实测 `15.44–19.09 ms`），无需基础大模型且禁止回放后离线精修。

---

### 2.3 动态神经场与概率滤波演进：RoDyn-SLAM、DynaMoN 与 DL-SLAM
- **RoDyn-SLAM（Jiang et al., IEEE RA-L 2024，`arXiv:2407.01303`，`jiang2024rodynslam`）**：面向 RGB-D 动态场景的稠密神经辐射场 SLAM，结合光流与语义掩膜抑制动态干扰，但隐式体渲染计算量偏高。
- **DynaMoN（Schischka et al., IEEE RA-L 2024，`arXiv:2309.08927`，`schischka2024dynamon`）**：基于 DROID-SLAM 与动态 NeRF（HexPlane）实现动态场景相机定位与运动掩膜估计。
- **DL-SLAM（Xu et al., `arXiv:2607.01860`，`xu2026dlslam`）**：面向**单目/RGB-D 视觉**动态场景的双层概率（像素级 + 目标级）3DGS SLAM，联合语义标签与光流/极线几何不一致性区分短暂静止物体与持续运动物体，从而在跟踪期保留静止先验并剪除真实动态物。
- **地图保护的“三维硬删除”陷阱**：若在存在位姿公差、稀疏深度误差与掩膜边界噪声的在线建图中对动态命中区域直接执行激进 3D 硬删除（Hard Prune），易误删动态前景背后的静态背景面元，留下几何空洞并驱动邻近高斯无序拉伸形成“退化扩散”（中期特定对比实测硬删背景 PSNR `-6.03 dB`、软衰减 `-3.60 dB`，见 [claim_ledger.md](../../research/claims/claim_ledger.md) `A-04`）。

---

### 2.4 SLAM-X：可插拔零样本动态去除模块（ACM MM 2025）
- **核实出处**：Mingrui Li, Dong Li, Sijia Hu, Kangxu Wang, Zhenjun Zhao, Hongyu Wang, *SLAM-X: Generalizable Dynamic Removal for NeRF and Gaussian Splatting SLAM*, **ACM MM 2025**, pp. 1132–1140（`li2025slamx`）。
- **核心机制与局限**：作为即插即用的动态掩膜模块，结合**零样本分割**与**自适应稀疏光流**生成动态掩膜以服务下游 NeRF-SLAM / GS-SLAM 跟踪与建图。该“开放候选 + 运动验证”思想具有启发性，但零样本基础分割模型的高推理时延与显存占用使其难以直接部署于 6 GB 显存的 20 Hz 实时闭环机器人端。

---

## 3. 动态检测信号对比与本文路线演进（中期基线 → 模块 D）

### 3.1 四类常见动态信号的物理边界

| 动态检测源 | 物理探测机理 | 核心优势 | 实测/物理失效边界 |
|---|---|---|---|
| **1. 纯光度残差** ($\|I_{\mathrm{rend}} - I_{\mathrm{gt}}\|$) | 实拍图与渲染图像素误差 | 极轻量、无语义依赖 | 光照突变、旋转视差与未收敛区误报严重（中期 15 帧行人小样本实测 F1 仅 `0.228`，`A-01`） |
| **2. 稀疏非重复 LiDAR 深度** | 单帧雷达测距与渲染深度差 | 公制尺度、抗光照 | 非重复扫描单帧像素覆盖率极低，难以单独作为稠密动态分割信号 |
| **3. 稠密/稀疏光流** | 连续帧图像运动矢量 | 理论上类别无关 | 必须扣除相机自运动视差；大旋转/跳帧与弱纹理区若无协方差校准会产生长尾误报 |
| **4. 闭集语义框（中期基线）** | 轻量目标检测器（如行人框） | 推理快、对已知行人召回高 | **漏检未知运动类别**（箱/椅/推车）；**静止行人误报占中期总误报 ~46%**（`A-02`） |

### 3.2 从中期基线（A）到重构模块 D（B/C）的路线升级

1. **中期已验证基线（Category A，`claim_ledger.md` `A-01`, `A-02`, `A-04`）**：
   - 采用**“语义行人框 ∩ 框内光度残差”**与**非破坏性训练损失梯度屏蔽（Loss Masking）**，在 15 帧人工标注运动行人样本上取得像素级 `F1 = 0.725`（`P = 0.654, R = 0.814`），特定对比下相对硬删除（`-6.03 dB`）与软衰减（`-3.60 dB`）避免了地图退化扩散（未触及静态区 `+0.34 dB`、人工评判 18 视角中 11 个鬼影改善）。
   - **明确暴露的局限**：15 帧小样本仅含运动行人，不证明未知类别泛化；静止行人误报占 `~46%`；且主流程**未接入 FAST-LIVO2 前端动态清理反馈**（`SVC-B1-R` 未完成且旧 `0.066 m` 已撤回，前端定位收益为 **`not_measured`**，严禁宣称已实现前端清理或定位改善，见 `DEC-006` / `A-13`）。
2. **重构创新点 I — 模块 D：多模态时空一致性的类别无关动态可信度估计（`G15`）**：
   - **核心机理（Category B）**：不依赖闭集语义先验，利用 FAST-LIVO2 相邻帧位姿 $T_{t+1,t}$ 与 2DGS/稀疏 LiDAR 深度 $d_t$ 预测静态光流 $\mathbf f_s$，构造自运动补偿残差 $\mathbf r = \mathbf f_o - \mathbf f_s$ 及包含光流/位姿/深度不确定性的马氏统计量 $D^2 = \mathbf r^\top \Sigma_r^{-1} \mathbf r \sim \chi^2(2)$，结合时间步长自适应协方差、畸变光度互补与因果三态滤波（`STATE_STATIC / UNCERTAIN / DYNAMIC`），输出逐像素软静态后验 $\hat q(X)$ 与帧级静态可信度标量 $C_i$（向下游供损失加权、模块 B 预算调度与模块 G 静态门控增密复用）。
   - **已完成的纯 CPU 验证（Category A，`DEC-048`, `DEC-050`, `DEC-052`）**：`DIAG-D` 定位并修复 `/aft_mapped_to_init` 双分支锯齿（`d2: 16.79 → 4.77 mm`）；`CRED-D1`（[utils/cred_dynamic.py](../../utils/cred_dynamic.py)）与 `CRED-D2` 纯 CPU 适配器（[utils/cred_slam_adapter.py](../../utils/cred_slam_adapter.py)，`planned`）在零语义先验下将 D02 静态 $\chi^2_{95}$ 误报降 **`-36.44%`**、稀疏 `AUROC` 提至 `0.7231`（`Rec@FPR5` `2.59×`）、静止行人 `STATE_DYNAMIC` 控制在 `0.00%–14.45%`，固定单线程 CPU 耗时达 **`P95 = 15.44–19.09 ms <= 20.0 ms`**。
   - **尚未验证项（Category C / `not_measured`）**：未知非行人类别（移动箱子、滚动椅子、推车）在自采 Track B 测试集上的 `macro-F1 >= 0.60`，以及 `CRED-D2` 接线后的 6 GB 在线 GPU 静动态画质与鬼影消除收益均为 **`not_measured`**；扩展 E2（向 FAST-LIVO2 前端反馈动态体素以改善 ATE/RPE）列为可选扩展，当前 `not_measured`。

---

## 4. 主流抗动态 SLAM 系统横向对比表（已核验口径）

| 对比维度 | DynaSLAM (RA-L 2018) | RoDyn-SLAM (RA-L 2024) | WildGS-SLAM (CVPR 2025) | SLAM-X (ACM MM 2025) | 本文系统（模块 D，A/B/C 分列） |
|---|---|---|---|---|---|
| **传感器输入** | RGB-D / 单目 / 双目 | RGB-D | **纯单目 RGB** | 适配 NeRF/GS-SLAM | **LiDAR（非重复/多线）+ IMU + RGB** |
| **建图表征** | 稀疏特征点云 | 动态神经辐射场 | 3DGS | 通用插件 | **2DGS 定向面元（Surfel）** |
| **动态检测信号** | Mask R-CNN + 极线几何 | 语义掩膜 + 光流 | 冻结 **DINOv2 + 浅层 MLP 不确定性** | 零样本分割 + 自适应稀疏光流 | **LIVO 自运动补偿光流 $\chi^2$ + 稀疏 LiDAR/光度三态滤波**（语义仅可选） |
| **是否依赖闭集语义** | 是（漏检未知类） | 是 | **否（依赖基础模型 DINOv2）** | **否（依赖零样本大模型）** | **否（零大模型解析几何-统计融合）** |
| **因果性与吞吐** | 高延迟（受 Mask R-CNN 制约） | 慢（隐式体渲染） | 含 Global BA & **Final Global Refinement**；高端 GPU ~0.5–2 FPS | 受零样本分割耗时制约 | **严格在线因果（禁后精修）**；模块 D 纯 CPU 实测 **`P95 = 15.44–19.09 ms`**（GPU 联调 `not_measured`） |
| **地图保护策略** | 几何剔除 + 背景修复 | 动态神经场吸收 | 不确定性降权 DBA + 建图滤波 | 掩膜屏蔽 | **非破坏性软静态后验损失加权（防硬删退化扩散）+ 模块 G 静态门控增密** |
| **6 GB 硬件部署状态** | 非轻量实时 | 非轻量实时 | 高 OOM 风险（6 GB 实测 `unknown`） | 大模型显存受限 | **面向 6 GB 独立显存设计（纯 CPU 闭环 PASS；`CRED-D2` GPU `planned / not_measured`）** |
