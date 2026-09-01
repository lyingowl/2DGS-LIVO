# S9.15 消融 A 实验记录：depth loss 对训练效果的影响（C-15.2-a~e）

日期：2026-09-01
角色：Coder / Implementer
对应计划：plan.md §9.15 / §15.2（消融 A：训练监督 depth loss 对渲染/几何/伪影的影响）
git 基线：`9c51de4`（C-15.2-a~e）
机器可读产物：`output/S3_D01_train/eval_log_full.csv`、`output/S3_D01_train_offloss/eval_log_full.csv`、
`output/stage3_eval/depth_geometry.csv`、`output/stage3_eval/floater_review/`

---

## 1. 协议（用户确认 2026-09-01，plan §15.4）

- **唯一变量**：`--disable_lidar_depth_loss`（use_lidar_depth_loss True vs False）。
- **on 组** = 复用 `output/S3_D01_train`（已有，use_lidar_depth_loss=true）；SSIM/LPIPS 经
  C-15.2-a 的 `--eval_only` 开关补算（不重训、不做 optimizer step，验证与原 eval_log
  l1/psnr 逐位一致 ≤1e-6）。
- **off 组** = 新跑 `output/S3_D01_train_offloss`，命令行与 on 组完全相同，仅追加
  `--disable_lidar_depth_loss`；`slam_cfg.json` 确认 use_lidar_depth_loss=false，其余
  字段（seed=0/iterations=1000/window_size=150/test_every=8/replay kf150–299/
  dynamic_mask_from_residual/depth/fuse=and）与 on 组逐项相同。
- 两组 convergence_report status 均为 `fail`（训练早期收敛门控在 1000 步未达 pass），
  如实记录，不省略。

---

## 2. 渲染质量（eval_log_full.csv, split=test, partition=all）

| 指标 | on（有 depth loss） | off（无） | delta |
|---|---|---|---|
| L1 | 0.09196 | 0.09411 | +0.00215 |
| PSNR | 17.418 | 17.252 | −0.166 dB |
| SSIM | 0.5718 | 0.5723 | +0.0005 |
| LPIPS | 0.5766 | 0.5839 | +0.0073 |

**渲染质量（RGB）两组几乎无差异**（PSNR −0.17 dB、SSIM 差 0.0005、LPIPS 差 0.007），
方向略偏向 on 但幅度微小。仅看 RGB 指标无法区分 on/off。

---

## 3. 几何精度（depth_geometry.csv，渲染深度 vs 单帧稀疏 LiDAR）

| 组 | split | n | mean_err (m) | median_err (m) | RMSE (m) |
|---|---|---|---|---|---|
| on | test | 18 | **0.683** | **0.289** | **1.172** |
| off | test | 18 | 1.400 | 0.923 | 2.001 |
| on | train | 5 | 1.015 | 0.593 | 1.644 |
| off | train | 5 | 2.337 | 1.775 | 3.374 |

**几何精度 off 组系统性显著更差**（test 帧 mean_err 2.0×、median 3.2×、RMSE 1.7×；
train 帧 2.3×/3.0×/2.1×）。误差口径复用 `_build_depth_dynamic_mask` 的
`valid=isfinite(lidar_depth)&(>0)&(<1e6)` + `|rendered-lidar|`（plan §15.2 要求，未重定义）。
manual cross-check 容差 1e-6 通过；两组 test 相机 id 集合相等（脚本内断言）。

---

## 4. floater/ghost 人工视觉审查（用户标注 2026-09-01，18 帧 held-out test）

素材：`output/stage3_eval/floater_review/test_kf000XXX_on_vs_off.png`（2×2：
on-RGB|off-RGB|on-Depth|off-Depth，红字标 on/off）。
用户逐帧标注 `better / worse / same`（better = on 组更好），notes 保留原始文字。

### 4.1 统计

| label | 帧数 | 帧 |
|---|---|---|
| **better** | 15 | 165,173,181,189,197,213,221,229,237,245,253,261,277,285,293 |
| **same** | 2 | 157,205 |
| **worse** | 1 | 269 |

better 占比 15/18 = 83%；same 2 帧（157 标注"off 后深度图违背景深"但整体 same；205 标注"深度都未能拟合黑色平面"）。

### 4.2 按 notes 机制分类（用户视觉判定，非自动指标）

| 机制 | 涉及帧 | 描述 |
|---|---|---|
| **黑色/深色物体或平面误判为极深/背景深** | 181,205,213,261,277,285,293 | off 组把黑色物体/黑色平面标为极深或"深度图违背景深"（on 组该现象更轻或没有） |
| **大平面/墙面深度拟合差** | 229,253,293 | off 组大平面拟合更差、墙面大范围变蓝 |
| **深度整体平均化** | 173 | off 组深度"平均"（细节丢失） |
| **RGB ghost（存在但 on 更小）** | 165 | 两组都有严重 ghost，on 后更小 |
| **on 组更差（worse）** | 269 | on 组出现"过于整齐的鬼影，可能是人运动干扰" |

### 4.3 分层结论

用户明确判断"on/off 的 RGB 效果无决定性变化"，与 §2 量化一致。但 15/18 better + notes
高度集中于**深度图质量**（黑色体/平面极深、大平面拟合、墙面），说明 on 组的优势主要在
**几何一致性**而非 RGB floater。RGB 层 floater/ghost 差异确实不显著（仅 kf165/kf269 提到）。

---

## 5. 消融 A 结论（Coder 报告，Planner 裁定）

1. **渲染质量**：on/off 无决定性差异（PSNR −0.17 dB、SSIM +0.0005、LPIPS +0.007）——
   与用户视觉判断一致。仅看 RGB 指标不能得出"depth loss 有害"的结论。
2. **几何精度**：on 组系统性显著更好（test mean_err 0.68 vs 1.40 m，2.0×）——
   移除 depth loss 后几何发散、黑色/深色区域深度失真，与 plan §15.2 预判吻合。
3. **floater/ghost**：RGB 层差异不大；on 组的视觉优势集中在深度图一致性（黑色体极深、
   大平面拟合），用户标注 notes 与几何量化相互印证。kf269 on 组出现整齐鬼影（人运动
   干扰）是 on 组唯一 worse，属残余风险。

**对阶段 3 深度处理方向的支撑（供 §15.4 综合）**：
- 保留 depth loss 对**几何质量**明确有利（量化 + 视觉双确认），对 RGB 渲染质量无害。
- 深度门控信号（消融 B，§15.3）独立于本结论；depth gate 的 precision/ghost 代价是
  S3-Y1/S3-Y2 已证的事实，与"depth loss 是否保留"是两个正交维度。

---

## 6. 产物清单

```
output/S3_D01_train/eval_log_full.csv            # on 组 (C-15.2-c)
output/S3_D01_train_offloss/                     # off 组训练 (C-15.2-b)
  eval_log_full.csv, slam_cfg.json, convergence_report.json, run.log
output/stage3_eval/depth_geometry.csv            # C-15.2-d 几何误差
output/stage3_eval/floater_review/               # C-15.2-e 素材 + 用户标注
  test_kf000XXX_on_vs_off.png (18), floater_annotation_template.csv (已标注)
docs/stage3/s15_2_ablation_a_log.md              # 本文件
scripts/eval_depth_geometry.py                    # C-15.2-d
scripts/eval_floater_montage.py                  # C-15.2-e
```

---

## 7. 边界条件与残余风险

- 单模型单 seed（iter1000, seed0）、单 D-01 切片；RGB/几何结论不跨场景外推。
- 两组 convergence status 均为 fail（1000 步内未达早期收敛 pass 门控），如实记录；
  是否影响指标解释由 Planner 判定。
- 用户视觉标注为定性（better/worse/same），notes 文字为归因线索，非量化；
  不得将"13/18 better"直接写成论文量化证据，须注明为用户视觉判定。
- kf269 on 组鬼影（人运动干扰）是残余疑点，可复核该帧采样时序。
