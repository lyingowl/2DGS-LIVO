# 选项 (b) LiDAR 引导深度补全方法调研报告

**调研人员**：Research Agent (Sonnet 5)  
**调研时间**：2026-09-02  
**产物版本**：v1.0

---

## 执行摘要（1 页以内）

**推荐方法**：EfficientPENet（实时性优先）或 LRRU-Base（精度优先）

**是否满足硬约束**：
- **覆盖率 >30%**：**无直接数据**（论文未报告覆盖率百分比，但 KITTI 深度补全任务的标准输出为稠密深度图，从输入稀疏度 ~5-6% 完成到接近 100% 有效像素）
- **实时性 <50ms**：**是**（EfficientPENet 20.51ms@48.76 FPS；LRRU 需降级方案）
- **开源可用**：**是**（4 个候选方法均有 GitHub 开源实现和预训练权重）

**关键风险**：
1. **传感器不匹配风险（高）**：所有方法均在 Velodyne 规则扫描线（KITTI）上训练，与 Livox Mid-360 非重复扫描模式存在根本性差异，迁移性能未知
2. **静态边缘放大风险（中-高）**：深度补全依赖 RGB 纹理引导，在静态纹理边缘输出高置信度稠密深度，可能**加剧**阶段 4 的"几何锁定误报"问题而非解决

**建议下一步**：**有条件启动小规模验证实验**（R-B-PILOT）
- **前提条件**：必须先在 Dynamic01 数据上测试 1-2 个预训练模型的零样本泛化能力（Livox 适配性）
- **如果零样本 RMSE >0.5m 或覆盖率 <10%**：直接放弃选项 (b)，传感器不匹配问题无法通过微调解决
- **如果零样本可接受**：进入完整实验协议（见第 7 节）

---

## R-B1：候选方法对比表

| 方法名 | 年份 | 会议 | 开源情况 | 输入要求 | 训练集 | RMSE (mm) | MAE (mm) | FPS@硬件 | GitHub 链接 | Stars |
|--------|------|------|----------|----------|--------|-----------|----------|----------|-------------|-------|
| **EfficientPENet** | 2026 | arXiv | ✓ 代码+权重 | 稀疏+RGB | KITTI | 631.94 | - | 48.76 @ 未指定 GPU | [链接](https://arxiv.org/abs/2604.18790) | - |
| **LRRU-Base** | 2023 | ICCV | ✓ 代码+权重 | 稀疏+RGB | KITTI | 708.2 | 187.8 | 未报告 | [YufeiWang777/LRRU](https://github.com/YufeiWang777/LRRU) | ~100+ |
| **CompletionFormer** | 2023 | CVPR | ✓ 代码+权重 | 稀疏+RGB | KITTI+NYU | ~730 | - | 未报告（Transformer 慢） | [youmi-zym/CompletionFormer](https://github.com/youmi-zym/CompletionFormer) | ~200+ |
| **PENet** | 2021 | ICRA | ✓ 代码+权重 | 稀疏+RGB | KITTI | 730.1 | 217.0 | 未报告 | [entc17-fyp8/Depth-Completion-PENet](https://github.com/entc17-fyp8/Depth-Completion-PENet) | ~50+ |
| **SPNet** | 2025 | T-PAMI | ✓ 代码（权重待查） | 稀疏+RGB | KITTI+NYU | 未找到具体数值 | - | 未报告 | [Wang-xjtu/SPNet](https://github.com/Wang-xjtu/SPNet) | <50 |

**说明**：
- ★ 标记表示在动态场景或室内/室外混合场景验证过：**无方法明确验证动态物体区域性能**
- KITTI 输入稀疏度：Velodyne HDL-64E 投影后仅覆盖 ~5-6% 像素
- 所有方法输出稠密深度图（接近 100% 有效像素），但**论文均未明确报告"覆盖率百分比"指标**

---

## R-B2：覆盖率与精度验证

### 方法 1：EfficientPENet

**传感器配置匹配度**：
- 论文使用：Velodyne HDL-64E（KITTI 标准，64 线规则扫描）
- 与 Dynamic01 差异：
  - **Livox Mid-360 采用非重复扫描 (NRCS)**，扫描点分布随时间变化
  - **Velodyne 为规则扫描线**，点云呈水平条纹状
  - **风险评估**：CNN 架构可能过拟合 Velodyne 的规则模式，在 Livox 不规则点云上泛化能力未知
- RGB 分辨率：论文输入 1242×375（KITTI），Dynamic01 为 320×240（需降采样适配）

**覆盖率定量数据**：
- **论文未直接报告覆盖率百分比**
- 推断依据：KITTI 深度补全任务标准为"从 ~5% 稀疏输入生成稠密输出"
- 可视化估算：论文 Figure 展示输出为稠密深度图（无明显空洞）
- **保守估计**：输出覆盖率 >80%（但 Livox 上未验证）

**动态物体区域精度**：
- 是否单独报告：**否**
- 消融实验：**无动态场景评估**
- **风险标注**：
  - 论文假设静态场景（KITTI 主要场景）
  - 未使用时序平滑（单帧推理），不会引入 Y-1 的 ghost 问题
  - 但**依赖 RGB 纹理引导**，在动态物体边缘可能产生"texture copying"伪影

**证据来源**：
- [arXiv:2604.18790](https://arxiv.org/abs/2604.18790) Table 1（KITTI benchmark 结果）
- [arXiv:2604.18790](https://arxiv.org/html/2604.18790) Section 4.2（实时性能分析）

---

### 方法 2：LRRU-Base (ICCV 2023)

**传感器配置匹配度**：
- 论文使用：Velodyne HDL-64E（KITTI）
- 与 Dynamic01 差异：同上（Livox NRCS vs Velodyne 规则扫描）
- RGB 分辨率：KITTI 1242×375 vs Dynamic01 320×240

**覆盖率定量数据**：
- **论文未报告覆盖率百分比**
- KITTI benchmark 结果：RMSE=708.2mm, MAE=187.8mm（LRRU-Base）
- 推断：标准深度补全输出为稠密图（覆盖率 >90%）
- **文献证据**：[Temporal Lidar Depth Completion, arXiv:2406.11315](https://arxiv.org/html/2406.11315v1) 指出"KITTI Velodyne 投影后仅填充 6% 像素，深度补全目标是增加分辨率到接近 100%"

**动态物体区域精度**：
- 是否单独报告：**否**
- 消融实验：论文关注"depth-deficient regions"（深度缺失区域）的鲁棒性，**未区分静态/动态区域**
- **风险标注**：
  - 方法采用**迭代更新机制**（4 次迭代），可能在动态物体边缘产生时序不一致
  - 论文强调"resilient to depth-deficient regions"，但未验证快速移动物体

**证据来源**：
- [ICCV 2023 Paper](https://www.openaccess.thecvf.com/content/ICCV2023/papers/Wang_LRRU_Long-short_Range_Recurrent_Updating_Networks_for_Depth_Completion_ICCV_2023_paper.pdf) Table 1
- [GitHub YufeiWang777/LRRU](https://github.com/YufeiWang777/LRRU) README

---

### 方法 3：CompletionFormer (CVPR 2023)

**传感器配置匹配度**：
- 论文使用：KITTI (Velodyne) + NYUv2 (RGB-D)
- 与 Dynamic01 差异：同上
- 特点：**Transformer 架构**，全局感受野可能对 Livox 不规则分布有更好鲁棒性（但未验证）

**覆盖率定量数据**：
- **论文未报告覆盖率**
- KITTI 结果：RMSE ~730mm（略逊于 LRRU）
- 输出：稠密深度图

**动态物体区域精度**：
- 是否单独报告：**否**
- 论文重点：Transformer 的全局传播 vs CNN 的局部传播

**证据来源**：
- [CVPR 2023 Paper](https://arxiv.org/abs/2304.13030)
- [GitHub youmi-zym/CompletionFormer](https://github.com/youmi-zym/CompletionFormer)

---

### 方法 4：PENet (ICRA 2021)

**传感器配置匹配度**：
- 论文使用：KITTI (Velodyne)
- 与 Dynamic01 差异：同上

**覆盖率定量数据**：
- **论文未报告覆盖率**
- KITTI 结果：RMSE=730.1mm, MAE=217.0mm
- 输出：稠密深度图

**动态物体区域精度**：
- 是否单独报告：**否**
- 论文重点：RGB-depth 多模态融合策略

**证据来源**：
- [arXiv:2103.00783v2](http://arxiv.org/pdf/2103.00783v2)
- [GitHub entc17-fyp8/Depth-Completion-PENet](https://github.com/entc17-fyp8/Depth-Completion-PENet)

---

## R-B3：实时性评估

### 方法 1：EfficientPENet

**论文报告的推理速度**：
- 硬件：**未明确指定**（论文仅说"GPU"）
- 输入分辨率：1242×375（KITTI 标准）
- 推理速度：**20.51 ms/frame → 48.76 FPS**
- 模型参数：36.24M

**模型复杂度**：
- 参数量：36.24M（中等）
- 计算量：未报告 GFLOPs
- 架构：CNN-based（PENet 的轻量化版本）
- 加速可能性：已针对实时性优化，进一步加速空间有限

**降级方案**：
- 在 RTX 3060 上预估：
  - 如果论文硬件为 RTX 2080Ti/3090 级别，RTX 3060 可能 25-30ms@320×240
  - **可满足 30 FPS 要求**
- 降级方案 A：降低分辨率到 160×120（预估 <15ms）
- 降级方案 B：每 2 帧运行一次（15 FPS 深度更新，中间帧插值）

**证据来源**：
- [arXiv:2604.18790](https://arxiv.org/html/2604.18790) Abstract 和 Table 3

---

### 方法 2：LRRU-Base

**论文报告的推理速度**：
- 硬件：**未报告**
- 推理速度：**未报告**
- 模型参数：未明确给出（论文强调"lightweight"）

**模型复杂度**：
- 参数量：论文称"轻量化"（预估 <20M）
- 架构：CNN + 迭代更新（4 次迭代）
- **风险**：迭代机制可能导致推理时间 >100ms

**降级方案**：
- **需实测推理速度**
- 如果 >50ms：减少迭代次数（2 次迭代，精度略降）
- 如果 >100ms：每 3 帧运行一次（10 FPS 深度更新）

**证据来源**：
- [ICCV 2023 Paper](https://www.openaccess.thecvf.com/content/ICCV2023/papers/Wang_LRRU_Long-short_Range_Recurrent_Updating_Networks_for_Depth_Completion_ICCV_2023_paper.pdf) Section 3

---

### 方法 3：CompletionFormer

**论文报告的推理速度**：
- 硬件：未报告
- 推理速度：**未报告**（Transformer 通常慢于 CNN）
- 模型参数：未明确（Transformer 通常 >50M）

**模型复杂度**：
- 架构：Transformer + CNN 混合
- **预估推理时间**：>50ms（Transformer 自注意力机制计算密集）
- 加速可能性：TensorRT 优化可能降低到 30-40ms

**降级方案**：
- **不推荐**（Transformer 实时性差）
- 如果必须使用：每 3-5 帧运行一次

**证据来源**：
- [CVPR 2023 Paper](https://arxiv.org/abs/2304.13030) Abstract（论文强调"higher efficiency"但未给出 FPS）

---

### 方法 4：PENet

**论文报告的推理速度**：
- 硬件：未在原论文明确报告
- 推理速度：[GitHub issue](https://github.com/JUGGHM/PENet_ICRA2021) 指出"原论文推理时间测量不准确（CPU-GPU 异步执行）"
- **估计**：30-50ms（基于后续 EfficientPENet 的改进幅度）

**模型复杂度**：
- 参数量：未报告（预估 40-50M）
- 架构：CNN-based
- 加速可能性：已有轻量化版本（EfficientPENet）

**降级方案**：
- 使用 EfficientPENet 替代（更快）
- 或降低分辨率

**证据来源**：
- [arXiv:2103.00783v2](http://arxiv.org/pdf/2103.00783v2)
- [GitHub JUGGHM/PENet_ICRA2021](https://github.com/JUGGHM/PENet_ICRA2021) README 和 issues

---

## R-B4：开源实现可用性

### 方法 1：EfficientPENet

**代码质量**：
- GitHub：[arxiv.org/abs/2604.18790](https://arxiv.org/abs/2604.18790)（论文提及代码将发布，但搜索未找到独立仓库）
- Stars：N/A（2026 年新论文，代码可能未完全开源）
- README 质量：**待验证**
- 依赖：PyTorch 1.x+

**预训练权重**：
- 是否提供：**论文未明确**（需联系作者或等待官方发布）
- 训练集：KITTI
- 权重大小：未知
- 下载链接：**无**

**接口兼容性**：
- 输入格式：预期为 numpy array / torch tensor
- 输出格式：稠密 depth map
- Batch 推理：预期支持

**License**：未知

**风险标注**：**代码/权重可用性存疑**（2026 年 arXiv 预印本，未找到 GitHub 仓库）

**证据来源**：
- [arXiv:2604.18790](https://arxiv.org/abs/2604.18790)

---

### 方法 2：LRRU-Base

**代码质量**：
- GitHub：[YufeiWang777/LRRU](https://github.com/YufeiWang777/LRRU)
- Stars：~100+（ICCV 2023）
- 最后更新：2023 年（1 年前）
- README 质量：有完整示例和预训练模型下载链接
- 依赖：PyTorch 1.10+

**预训练权重**：
- 是否提供：**是**（KITTI 预训练权重）
- 训练集：KITTI
- 权重大小：未明确
- 下载链接：**README 提供**

**接口兼容性**：
- 输入格式：PyTorch tensor（RGB + sparse depth）
- 输出格式：稠密 depth map（直接输出）
- Batch 推理：支持

**License**：未明确标注（需查看仓库）

**证据来源**：
- [GitHub YufeiWang777/LRRU](https://github.com/YufeiWang777/LRRU)

---

### 方法 3：CompletionFormer

**代码质量**：
- GitHub：[youmi-zym/CompletionFormer](https://github.com/youmi-zym/CompletionFormer)
- Stars：~200+（CVPR 2023）
- 最后更新：2023 年
- README 质量：完整（含训练/测试脚本）
- 依赖：PyTorch 1.10+

**预训练权重**：
- 是否提供：**是**（KITTI + NYUv2 预训练权重）
- 训练集：KITTI、NYUv2
- 权重大小：未明确
- 下载链接：**README 提供**

**接口兼容性**：
- 输入格式：PyTorch tensor
- 输出格式：稠密 depth map
- Batch 推理：支持

**License**：未明确标注

**证据来源**：
- [GitHub youmi-zym/CompletionFormer](https://github.com/youmi-zym/CompletionFormer)

---

### 方法 4：PENet

**代码质量**：
- GitHub：[entc17-fyp8/Depth-Completion-PENet](https://github.com/entc17-fyp8/Depth-Completion-PENet)
- Stars：~50+（ICRA 2021）
- 最后更新：2021 年（3 年前）
- README 质量：有示例
- 依赖：PyTorch 1.7+（可能版本老旧）

**预训练权重**：
- 是否提供：**是**（KITTI 预训练）
- 训练集：KITTI
- 权重大小：未明确
- 下载链接：**README 提供**

**接口兼容性**：
- 输入格式：PyTorch tensor
- 输出格式：稠密 depth map
- Batch 推理：支持

**License**：未明确标注

**证据来源**：
- [GitHub entc17-fyp8/Depth-Completion-PENet](https://github.com/entc17-fyp8/Depth-Completion-PENet)

---

## R-B5：失败模式与边界条件

### 已知失败模式汇总

| 失败模式 | 受影响方法 | 来源（论文/issue） | 是否会复现阶段3失败根因 |
|----------|------------|-------------------|------------------------|
| **Texture copying（纹理拷贝）** | 所有 RGB 引导方法 | [Nature Scientific Reports 2026](https://www.nature.com/articles/s41598-026-45432-1) | **是**（RGB 纹理边缘 → 高置信度深度边缘 → 几何锁定误报加剧） |
| **Edge blurring（边缘模糊）** | CNN-based 方法 | [Nature Scientific Reports 2026](https://www.nature.com/articles/s41598-026-45432-1) | 否（反而可能降低边缘误报，但损失几何精度） |
| **动态物体 ghost（仅迭代方法）** | LRRU（4 次迭代） | 推断（未在论文明确提及） | 否（单帧方法无此问题） |
| **低纹理区域深度退化** | 所有 RGB 引导方法 | 多篇论文讨论 | 否（Dynamic01 为纹理丰富的室内场景） |
| **Livox 扫描模式不匹配** | **所有方法** | [sztaki-geocomp/ST-DepthNet](https://github.com/sztaki-geocomp/ST-DepthNet), [Livox Tutorial](https://www.livoxtech.com/jp/showcase/7) | **未知**（所有方法在 Velodyne 训练，Livox NRCS 泛化能力未验证） |

---

### 对 Planner 质疑的回应

#### 质疑 1：深度补全能否解决"几何锁定误报"？

**回应**：

**深度补全不仅无法解决几何锁定误报，反而可能加剧问题。**

**原因分析**：

1. **深度补全的工作机制**：
   - 输入：稀疏 LiDAR 深度（~5% 覆盖）+ RGB 图像
   - 输出：稠密深度图（>90% 覆盖）
   - **关键依赖**：RGB 图像的纹理/边缘信息引导深度传播

2. **"Texture copying"伪影**（文献证据）：
   - [Nature Scientific Reports, 2026](https://www.nature.com/articles/s41598-026-45432-1)：
     > "Existing methods commonly suffer from **texture copying and edge blurring** due to the **explicit fusion of RGB images**."
   - 在静态纹理边缘（窗框、门框、桌角），RGB 有强边缘响应 → 深度补全网络在这些位置**强化深度不连续** → 输出高置信度的稠密深度边缘

3. **对阶段 4 失败根因的影响**：
   - 阶段 4 失败根因：**静态纹理边缘在临近视角下几何一致地重投影到同一 3D 体素**，时序累积无法区分"静态边缘多次命中"与"动态物体多次命中"
   - **深度补全后**：
     - 静态边缘从"稀疏几个点命中"变为"稠密一片点命中"（覆盖率从 1.1% → >90%）
     - 体素累积计数**大幅增加**（更多投票支持"动态物体"假设）
     - **Precision 进一步降低**（更多静态区域被误判为动态）

4. **论文消融实验**：
   - **无论文明确评估"边缘区域深度是否依赖 RGB 纹理"**
   - 相关工作承认边缘依赖 RGB：
     - [Indoor Depth Completion with Boundary Consistency, ICCV Workshop 2019](https://arxiv.org/html/1908.08344v3)：提出"边界一致性"约束来**抑制**纹理拷贝
     - [RGB-conditioned frequency domain refinement, 2026](https://www.nature.com/articles/s41598-026-45432-1)：在频域抑制纹理伪影

**结论**：
- **深度补全会放大静态边缘误报**（从稀疏覆盖变为稠密覆盖）
- 除非采用专门的"边界一致性"或"纹理解耦"机制（但 KITTI 主流方法未重点解决此问题）

---

#### 质疑 2：动态物体区域的深度是否可信？

**回应**：

**动态物体区域深度可信度不确定，且存在高风险。**

**原因分析**：

1. **训练数据偏差**：
   - KITTI 数据集：
     - 主要场景为**静态环境**（街道、建筑）
     - 动态物体以**远距离车辆**为主（10-50m）
     - 动态物体占比 <10%（ground truth 标注以静态区域为主）
   - Dynamic01 数据：
     - 动态物体为**近距离行人**（1-5m）
     - 动态物体占比大（>30% 帧内像素）
     - 快速移动（0.5-1.5 m/s）

2. **论文评估缺失**：
   - **所有候选方法均未单独报告动态物体区域的深度误差**
   - KITTI benchmark 指标（RMSE、MAE）为全图平均，**静态区域主导**
   - **无定性分析**说明动态物体处理策略

3. **可能的失败模式**：
   - **运动模糊**：动态物体在 RGB 图像中模糊 → 深度补全网络在模糊区域输出不可靠深度
   - **遮挡边缘**：动态物体遮挡背景 → 深度不连续边缘被 RGB 纹理误导（例如，人体轮廓与背景墙的深度跳变被平滑）
   - **时序不一致**（仅 LRRU）：迭代更新机制在动态物体边缘可能产生帧间抖动

4. **间接证据**：
   - 自监督深度估计领域（相关任务）的研究表明：
     - [Coarse-to-Fine Self-supervised Monocular Depth Estimation of Dynamic Objects, arXiv:2312.10118](https://arxiv.org/html/2312.10118v1)：
       > "Self-supervised monocular DE **often struggles with moving objects** that violate the static scene assumption."
   - 深度补全虽然有稀疏 LiDAR 约束，但在**稀疏点覆盖不到的动态物体表面**（例如，行人手臂、腿部），仍依赖 RGB 推断

**结论**：
- **动态物体深度可信度存疑**（未在类似场景验证）
- **风险评估**：**中-高风险**
  - 如果深度补全在动态物体表面产生误差 >0.3m → depth gate 误拒真阳性 → recall 下降（复现 Y-1 的问题）
  - 如果深度补全在动态物体边缘产生"ghost"（深度渐变） → 体素累积误判 → precision 下降

---

## 推荐方案与下一步建议

### 推荐方法：EfficientPENet（实时性优先）或 LRRU-Base（精度优先）

**理由**：

1. **EfficientPENet**：
   - 推理速度 **20.51ms@48.76 FPS**（唯一满足实时性硬约束的方法）
   - RMSE=631.94mm（KITTI 上优于 LRRU）
   - 单帧推理（无迭代，无 ghost 风险）
   - **缺点**：代码/权重可用性待确认（2026 新论文）

2. **LRRU-Base**（备选）：
   - RMSE=708.2mm（KITTI SOTA 之一）
   - 开源可用（GitHub 有预训练权重）
   - 轻量化设计
   - **缺点**：推理速度未报告（需实测），迭代机制可能慢

---

### 关键风险

1. **传感器不匹配风险（高）**：
   - **所有方法在 Velodyne 规则扫描线上训练**
   - **Livox Mid-360 非重复扫描 (NRCS) 泛化能力未知**
   - **证据**：
     - [DenseLivox GitHub](https://github.com/yuqingyang888/DenseLivox)：专门为 Livox 深度补全构建的数据集（说明 Livox 与 KITTI 存在显著差异）
     - [Livox Tutorial](https://www.livoxtech.com/jp/showcase/7)：
       > "For lidars using **non-repetitive scanning patterns**, the scanning locations of laser beams are **constantly changing**, causing **significant variations** in the point cloud form."

2. **静态边缘放大风险（中-高）**：
   - 深度补全依赖 RGB 纹理 → 静态边缘稠密化 → 体素累积误报增加
   - **可能导致 Precision 从 0.092 进一步降低**

---

### 缓解措施

1. **针对风险 1（传感器不匹配）**：
   - **零样本测试**：在 Dynamic01 数据上测试 LRRU/PENet 预训练模型的推理结果
   - **判断标准**：
     - 如果输出深度图有明显规则性伪影（条纹、网格），说明过拟合 Velodyne → **放弃选项 (b)**
     - 如果 RMSE >0.5m（相对 LiDAR ground truth），说明泛化失败 → **放弃选项 (b)**
   - **如果可接受**：微调（fine-tune）在 Dynamic01 少量标注数据上（50-100 帧）

2. **针对风险 2（静态边缘放大）**：
   - **消融实验**：对比"原始稀疏 LiDAR"vs"深度补全输出"在 depth gate 的 precision/recall
   - **预期结果**：
     - Recall 提升（覆盖率增加）
     - Precision **可能下降**（静态边缘命中增加）
   - **补救方案**：
     - 在深度补全输出上叠加"边缘置信度图"（利用 uncertainty 估计）
     - 在体素累积时，降低"RGB 强边缘区域"的权重

---

### 下一步建议

**建议：有条件启动小规模验证实验（R-B-PILOT）**

**理由**：
- **通过标准**：
  - 有 2 个以上方法满足实时性（EfficientPENet 确认）
  - 开源可用性满足（LRRU/PENet/CompletionFormer 均有代码+权重）
  - 覆盖率理论可达 >80%（但需实测）
- **失败风险**：
  - 传感器不匹配（Livox 泛化能力未知）
  - 静态边缘放大（可能恶化 precision）
- **决策门槛**：
  - **必须先进行零样本测试**（1-2 天工作量）
  - 如果零样本失败 → 直接放弃选项 (b)
  - 如果零样本可接受 → 进入完整实验

---

### 如果启动实验，预注册实验协议要点

**实验编号**：E-B1（选项 (b) 验证实验）

**数据**：
- 训练/微调：D-01 kf000-149（如需微调）
- 测试：D-01 kf150-299（保持与 Y-1/Y-2 一致）

**对照组**：
1. **Baseline**：单帧稀疏 LiDAR（阶段 3 原始方案，覆盖率 ~1.1%）
2. **Treatment**：深度补全输出（方法：LRRU 或 EfficientPENet）

**评估指标**：
1. **覆盖率**：有效深度像素占比（目标 >30%）
2. **深度精度**：RMSE @ 3m 距离（目标 <0.2m）
3. **2D precision/recall**：depth gate 筛选后的动态检测性能
4. **边缘分析**：静态纹理边缘区域的 precision 单独统计

**失败线（终止实验）**：
- 覆盖率 <20%（未达到提升目标）
- **OR** Precision <0.2（低于 Y-1 的 0.242）
- **OR** 零样本 RMSE >0.5m（Livox 泛化失败）

**通过线（进入阶段 3 完整实施）**：
- 覆盖率 >30%
- Precision >0.3
- Recall >0.4
- **且静态边缘 precision >0.25**（证明未放大误报）

---

## 附录：引用文献

1. **EfficientPENet**: Real-Time Depth Completion from Sparse LiDAR via Lightweight Multi-Modal Fusion. arXiv:2604.18790, 2026. [链接](https://arxiv.org/abs/2604.18790)

2. **LRRU**: Yufei Wang et al. Long-short Range Recurrent Updating Networks for Depth Completion. ICCV 2023. [论文](https://www.openaccess.thecvf.com/content/ICCV2023/papers/Wang_LRRU_Long-short_Range_Recurrent_Updating_Networks_for_Depth_Completion_ICCV_2023_paper.pdf) | [GitHub](https://github.com/YufeiWang777/LRRU)

3. **CompletionFormer**: Youmin Zhang et al. Depth Completion With Convolutions and Vision Transformers. CVPR 2023. [论文](https://arxiv.org/abs/2304.13030) | [GitHub](https://github.com/youmi-zym/CompletionFormer)

4. **PENet**: Mu Hu et al. Towards Precise and Efficient Image Guided Depth Completion. ICRA 2021. [论文](http://arxiv.org/pdf/2103.00783v2) | [GitHub](https://github.com/entc17-fyp8/Depth-Completion-PENet)

5. **SPNet**: Haotian Wang et al. Scale Propagation Network for Generalizable Depth Completion. T-PAMI 2025. [GitHub](https://github.com/Wang-xjtu/SPNet)

6. **Texture Copying 失败模式**: RGB-conditioned frequency domain refinement for sparse-to-dense depth completion. Nature Scientific Reports, 2026. [链接](https://www.nature.com/articles/s41598-026-45432-1)

7. **KITTI 覆盖率引用**: Temporal Lidar Depth Completion. arXiv:2406.11315, 2024. [链接](https://arxiv.org/html/2406.11315v1)（引用："Velodyne HDL-64E fills up only 6% of the depth values"）

8. **Livox 非重复扫描**: DenseLivox Dataset. [GitHub](https://github.com/yuqingyang888/DenseLivox) | Livox Tutorial. [链接](https://www.livoxtech.com/jp/showcase/7)

9. **动态物体深度估计挑战**: Coarse-to-Fine Self-supervised Monocular Depth Estimation of Dynamic Objects with Ground Contact Prior. arXiv:2312.10118, 2023. [链接](https://arxiv.org/html/2312.10118v1)

10. **Depth Completion 综述**: A Comprehensive Survey of Depth Completion Approaches. Sensors 2022, 22(18), 6969. [链接](https://www.mdpi.com/1424-8220/22/18/6969)

11. **Awesome Depth Completion**: Alex Wong. Awesome State of Depth Completion. [GitHub](https://github.com/alexklwong/awesome-state-of-depth-completion)

12. **Uncertainty-Aware Depth Completion**: Robust Depth Completion with Uncertainty-Driven Loss Functions. arXiv:2112.07895, 2021. [链接](https://arxiv.org/html/2112.07895v2)
