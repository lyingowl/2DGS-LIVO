# R-B-PILOT 零样本前置测试协议

**任务编号**：R-B-PILOT  
**负责人**：Coder Agent  
**时间框架**：1-2 天（2026-09-02 至 2026-09-04）  
**前置关系**：R-B 调研完成，用户选择路径 1（零样本测试）  
**产物**：`output/rb_pilot/pilot_results.json`、可视化对比图、RMSE/覆盖率报告

---

## 1. 测试目标

在不进行任何微调的情况下，验证 KITTI 预训练的深度补全模型在 Livox Mid-360（Dynamic01）数据上的零样本泛化能力。

**核心问题**：
1. Livox NRCS（非重复扫描）与 Velodyne 规则扫描线的差异是否导致模型失效？
2. 输出深度图的覆盖率能否达到 >20%（远超当前 1.1%）？
3. 深度精度（RMSE）相对 LiDAR ground truth 是否可接受（<0.5m）？

---

## 2. 候选模型与优先级

| 模型 | 优先级 | 理由 | GitHub 链接 |
|------|--------|------|-------------|
| **LRRU-Base** | P1 | 开源成熟（ICCV 2023），有预训练权重，RMSE=708.2mm | [YufeiWang777/LRRU](https://github.com/YufeiWang777/LRRU) |
| **PENet** | P2 | 备选（ICRA 2021），有预训练权重，作为对照 | [entc17-fyp8/Depth-Completion-PENet](https://github.com/entc17-fyp8/Depth-Completion-PENet) |
| CompletionFormer | P3 | 如果 P1/P2 失败，测试 Transformer 架构 | [youmi-zym/CompletionFormer](https://github.com/youmi-zym/CompletionFormer) |

**测试策略**：
- 必须测试 LRRU（P1）
- 如果 LRRU 通过前置门槛 → 不需要测试 P2/P3
- 如果 LRRU 失败但未触发失败线 → 测试 PENet（P2）对照
- 如果 P1/P2 均失败 → 选项 (b) 不可行

---

## 3. 输入数据准备

### 3.1 数据切片

**测试集**：D-01（kf150-299）的代表性子集
- 选择策略：每 10 帧取 1 帧 → 15 帧（与 S3 标注帧一致）
- 帧编号：kf150, 160, 170, ..., 290
- **理由**：与阶段 3 人工标注帧重合，便于后续 P/R 评估

### 3.2 输入格式转换

KITTI 深度补全模型的标准输入：
1. **RGB 图像**：3 通道，分辨率 1242×375（KITTI 标准）或可调整
2. **稀疏深度图**：单通道，像素值为深度（米），0 表示无效

**转换任务**（C-PILOT-1）：
- 从 D-01 的 `run_002` 中提取 15 帧的 RGB（320×240）
- 从对应帧的 `lidar_depth` 提取稀疏深度图
- **分辨率处理**：
  - 选项 A（推荐）：保持 320×240，修改模型输入层（如果模型支持任意分辨率）
  - 选项 B：上采样到 640×480 或 1242×375（KITTI 标准），但需插值
- 保存为 PNG（RGB）+ PNG/NPY（稀疏深度）
- 输出路径：`output/rb_pilot/input_data/kf{frame_id}_rgb.png`、`kf{frame_id}_sparse.png`

**Ground Truth**：
- 使用稀疏 LiDAR 深度作为 GT（不是稠密 GT，因为没有）
- 仅在有 LiDAR 点的位置计算 RMSE

---

## 4. 模型推理

### 4.1 环境配置（C-PILOT-2）

**LRRU 环境**：
```bash
# 克隆仓库
git clone https://github.com/YufeiWang777/LRRU.git
cd LRRU

# 创建独立环境（避免污染 surfel_splatting）
conda create -n lrru python=3.8
conda activate lrru
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118
pip install -r requirements.txt  # 如果有

# 下载预训练权重
# （从 README 找到权重链接，下载到 weights/lrru_kitti.pth）
```

**预期依赖**：PyTorch 1.10+, numpy, PIL, matplotlib

### 4.2 推理脚本（C-PILOT-3）

编写 `scripts/rb_pilot_inference.py`：
```python
"""
R-B-PILOT 零样本深度补全推理脚本

输入：
- RGB 图像（320×240 或调整后分辨率）
- 稀疏 LiDAR 深度图（320×240）

输出：
- 稠密深度图（与输入同分辨率）
- 覆盖率统计
- RMSE（相对稀疏 GT）
"""

import torch
import numpy as np
from PIL import Image
# from LRRU.models import LRRU  # 根据实际仓库结构调整
# ...

def run_inference(model, rgb_path, sparse_path, output_path):
    """
    单帧推理
    
    Returns:
        dense_depth: ndarray, shape (H, W)
        coverage: float, 有效像素占比
        rmse: float, 相对稀疏 GT 的 RMSE（仅在 GT 非零位置计算）
    """
    # 加载输入
    rgb = load_rgb(rgb_path)  # (H, W, 3)
    sparse = load_sparse_depth(sparse_path)  # (H, W)
    
    # 预处理（归一化、转 tensor）
    rgb_tensor = preprocess_rgb(rgb)
    sparse_tensor = preprocess_sparse(sparse)
    
    # 推理
    with torch.no_grad():
        dense_pred = model(rgb_tensor, sparse_tensor)  # 根据实际接口调整
    
    # 后处理
    dense_depth = dense_pred.cpu().numpy().squeeze()  # (H, W)
    
    # 计算覆盖率
    valid_mask = dense_depth > 0
    coverage = valid_mask.sum() / dense_depth.size
    
    # 计算 RMSE（仅在稀疏 GT 非零位置）
    gt_mask = sparse > 0
    if gt_mask.sum() > 0:
        rmse = np.sqrt(((dense_depth[gt_mask] - sparse[gt_mask]) ** 2).mean())
    else:
        rmse = float('inf')
    
    # 保存输出
    save_depth_map(dense_depth, output_path)
    
    return dense_depth, coverage, rmse

def main():
    # 加载模型
    model = load_pretrained_model('weights/lrru_kitti.pth')
    model.eval()
    
    # 推理 15 帧
    results = []
    for frame_id in [150, 160, 170, 180, 190, 200, 210, 220, 230, 240, 250, 260, 270, 280, 290]:
        rgb_path = f'output/rb_pilot/input_data/kf{frame_id:03d}_rgb.png'
        sparse_path = f'output/rb_pilot/input_data/kf{frame_id:03d}_sparse.png'
        output_path = f'output/rb_pilot/output/kf{frame_id:03d}_dense.png'
        
        dense, coverage, rmse = run_inference(model, rgb_path, sparse_path, output_path)
        
        results.append({
            'frame_id': frame_id,
            'coverage': float(coverage),
            'rmse': float(rmse),
            'output_path': output_path
        })
        
        print(f"kf{frame_id:03d}: coverage={coverage:.3f}, RMSE={rmse:.3f}m")
    
    # 汇总统计
    avg_coverage = np.mean([r['coverage'] for r in results])
    avg_rmse = np.mean([r['rmse'] for r in results if r['rmse'] < float('inf')])
    
    summary = {
        'model': 'LRRU-Base',
        'num_frames': len(results),
        'avg_coverage': float(avg_coverage),
        'avg_rmse': float(avg_rmse),
        'per_frame_results': results
    }
    
    # 保存 JSON
    import json
    with open('output/rb_pilot/pilot_results.json', 'w') as f:
        json.dump(summary, f, indent=2)
    
    print(f"\n=== Summary ===")
    print(f"Avg Coverage: {avg_coverage:.1%}")
    print(f"Avg RMSE: {avg_rmse:.3f}m")

if __name__ == '__main__':
    main()
```

---

## 5. 评估指标

### 5.1 量化指标

| 指标 | 计算方法 | 前置门槛 | 说明 |
|------|----------|----------|------|
| **覆盖率** | 有效深度像素数 / 总像素数 | **>20%** | 主要目标：突破 1.1% 天花板 |
| **RMSE** | √(Σ(pred - gt)² / N)，仅在 GT 非零位置 | **<0.5m** | 次要目标：深度精度可接受 |
| **伪影检测** | 人工视觉检查输出深度图 | **无明显规则性伪影** | 判断 Velodyne 过拟合程度 |

**门槛判定**：
- **通过**（进入完整实验）：覆盖率 >20% AND RMSE <0.5m AND 无明显伪影
- **失败线**（放弃选项 b）：覆盖率 <10% OR RMSE >0.5m OR 有明显 Velodyne 条纹/网格伪影
- **中间状态**（需调参/测试 PENet）：覆盖率 10-20% OR RMSE 0.3-0.5m

### 5.2 定性分析（C-PILOT-4）

生成可视化对比图（每帧 4 子图）：
1. **RGB 输入**
2. **稀疏 LiDAR 深度**（伪彩色，覆盖率 ~1.1%）
3. **深度补全输出**（伪彩色，覆盖率预期 >20%）
4. **误差图**（|pred - gt| 在 GT 非零位置）

**伪影检测清单**：
- [ ] 是否有水平/垂直条纹（Velodyne 扫描线过拟合）？
- [ ] 是否有规则网格状伪影？
- [ ] 深度不连续边缘是否过度锐化（texture copying）？
- [ ] 低纹理区域（墙面、地面）深度是否平滑？
- [ ] 动态物体边缘是否有拖影/ghost？

保存路径：`output/rb_pilot/visualizations/kf{frame_id:03d}_comparison.png`

---

## 6. 决策树

```
R-B-PILOT (LRRU)
├─ Coverage >20% AND RMSE <0.5m AND 无明显伪影
│  └─ **通过前置门槛** → 制定完整实验协议（E-B1）
│
├─ Coverage 10-20% OR RMSE 0.3-0.5m
│  ├─ 测试 PENet（P2）作为对照
│  │  ├─ PENet 通过 → 选择 PENet 进入 E-B1
│  │  └─ PENet 也在中间状态 → 尝试简单调参（降低分辨率、调整归一化）
│  │     └─ 仍未改善 → **放弃选项 (b)**
│  └─ 有明显改善空间（如覆盖率 18%） → 记录为"接近通过"，请用户决定是否微调
│
└─ Coverage <10% OR RMSE >0.5m OR 明显伪影
   └─ **触发失败线** → 直接放弃选项 (b)，无需测试 P2
      └─ 记录失败原因：传感器不匹配，KITTI 模型无法零样本泛化到 Livox NRCS
```

---

## 7. 实施任务清单

**C-PILOT-1**：数据准备（0.5 天）
- [ ] 从 `run_002` 提取 D-01 kf150-290 每 10 帧的 RGB + lidar_depth
- [ ] 转换为模型输入格式（PNG/NPY）
- [ ] 验证数据完整性（15 帧全部有 RGB 和稀疏深度）

**C-PILOT-2**：环境配置（0.5 天）
- [ ] 克隆 LRRU 仓库
- [ ] 创建 `lrru` conda 环境
- [ ] 安装依赖
- [ ] 下载预训练权重（KITTI）
- [ ] 运行 LRRU 自带的 demo/test 脚本（验证环境可用）

**C-PILOT-3**：推理脚本编写与执行（0.5 天）
- [ ] 编写 `scripts/rb_pilot_inference.py`
- [ ] 运行推理（15 帧）
- [ ] 保存输出深度图 + JSON 结果

**C-PILOT-4**：评估与可视化（0.5 天）
- [ ] 生成 15 帧对比可视化
- [ ] 人工检查伪影（按清单）
- [ ] 汇总统计（avg coverage、avg RMSE、per-frame）
- [ ] 生成评估报告（Markdown）

**总时间预算**：2 天（0.5+0.5+0.5+0.5）

---

## 8. 产物与验收

**产物**：
1. `output/rb_pilot/pilot_results.json`：量化结果（覆盖率、RMSE、per-frame）
2. `output/rb_pilot/output/`：15 帧深度补全输出（PNG/NPY）
3. `output/rb_pilot/visualizations/`：15 帧对比可视化
4. `docs/stage3/rb_pilot_report.md`：评估报告（含伪影检查、决策建议）

**验收标准**（由 Planner 判定）：
- [ ] 15 帧全部完成推理（无 OOM/崩溃）
- [ ] JSON 包含完整的 coverage/RMSE 数据
- [ ] 可视化清晰展示稀疏输入 vs 稠密输出
- [ ] 报告明确给出"通过/失败/中间状态"判定
- [ ] 如果失败，报告给出具体失败原因（覆盖率不足/RMSE 超标/伪影类型）

**失败样本处理**：
- 如果某帧推理失败（OOM/崩溃），记录错误日志，标记为 `failed`，不纳入平均统计
- 如果 >3 帧失败 → 触发失败线（模型不稳定）

---

## 9. 风险与应对

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|----------|
| LRRU 仓库缺失关键文件 | 中 | 高 | 提前查看 GitHub issues，联系作者或使用 fork |
| 预训练权重链接失效 | 低 | 高 | 从 Papers with Code 或 Wayback Machine 查找备用链接 |
| 模型要求固定分辨率 | 中 | 中 | 选项 B：上采样到 KITTI 分辨率（1242×375） |
| 推理速度过慢（>5s/帧） | 低 | 低 | 不影响零样本测试，仅在通过后才评估实时性 |
| 覆盖率 10-20%（中间状态） | 中 | 中 | 测试 PENet 对照，或请用户决定是否微调 |

---

## 10. 下一步分支（取决于结果）

### 分支 A：通过前置门槛
→ 制定完整实验协议（E-B1）
- 数据：D-01 全窗 kf150-299
- 对照组：稀疏 LiDAR baseline vs 深度补全
- 指标：2D P/R、边缘分析、体素后 P/R
- 预注册失败线：Precision <0.2（低于 Y-1 的 0.242）

### 分支 B：失败线
→ 放弃选项 (b)，记录原因，转向选项 (a)
- 执行 T3-5（体素命中统计）
- residual threshold 扫描
- 更新 `plan.md` §10.5 为"选项 (b) 因传感器不匹配不可行"

### 分支 C：中间状态
→ 测试 PENet 或请用户决定
- 如果 PENet 通过 → 分支 A
- 如果 PENet 也在中间状态 → 请用户决定：微调（+3-5 天）或放弃

---

## 11. 开始执行

请 Coder Agent 按此协议执行 C-PILOT-1 至 C-PILOT-4。

祝实验顺利！
