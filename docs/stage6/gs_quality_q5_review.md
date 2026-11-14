# GS-Q5 独立审查（OpenCode 自有 DeepSeek，2026-11-01，只读 CPU）

对象：`plan.md` §12.8.48、[GS-Q5 报告](gs_quality_q5_report.md)、`output/s6/gs_quality_q5/`、冻结 S4 终点
`terminal_002359.pth`，以及所引 Q4 产物和当前尺度来源代码。
边界：未启动训练、续训、渲染、ROS/bag 播放、参数调优或新的 GPU 作业；只做 CPU 复算、
CPU 读取 checkpoint/CSV/PNG 和静态源码核对。审查本身没有触发 Q5 重跑，也没有要求
补 attempt/nonce 守卫。新增证据见 [recompute_q5.json](gs_quality_q5_review_evidence/recompute_q5.json)、
[recompute_q5.py](gs_quality_q5_review_evidence/recompute_q5.py) 与
[scale_trace_limits.json](gs_quality_q5_review_evidence/scale_trace_limits.json)。

## 0A. 同轮返修定点核验（2026-11-01，最新）

**状态：返修关闭（2026-11-01）。** 前一轮剩余两项已按最小修法完成；本轮只核这两处
文字与当前 SHA/provenance，未重审其它内容、未新增实验。诊断/返修关闭；质量主因未定；
下一任务未授权。以下 §0–§7 是首轮审查原文，本 §0A 是最终关闭状态。

### 0A.1 已核实通过

- **尺度追踪文字已收紧。** `SCALE_SOURCE_TRACE.md` 与 `inputs/scale_source_trace.json`
  现在明确：0.05 m 是采样/去重网格，不是跨格间距或尺度下限；主 kNN 分支硬 floor 为
  `sqrt(1e-7)=3.16e-4 m`，`n_new==1` 回退分支另有 `1e-6 m` clamp；新点 kNN 仅新增批次；
  大盘来源（稀疏批次/回退/Adam/分裂克隆谱系）均可能且不能排序。脚本第 223–226、
  294–300、374–375、426–429 行的旧说法已改，函数/源文件 hash 仍为
  `gaussian_model.py 0eea4120…`、`__init__.py 594d42f3…`、`simple_knn.cu 1b24c6be…`。
- **报告边界已改。** 残余灰雾改为“屏蔽直接贡献后仍在、间接/训练耦合未测”；“有效表面”
  改为“部分视图原图拟合的正向可见贡献（表面/颜色/覆盖未分解）”；高 baseline 组说明
  为组均值下降而非每张全变差；“噪声量级”改为“效应量小、随机噪声未估”；§9 增加
  训练/优化间接耦合未排除。
- **数值/原始产物未变。** 与 `legacy_v1_20261101/` 的旧报告逐行 diff 只涉及文字，
  §3/§4 的数值表未改；旧 SHA 清单中 `attempts/`、`analysis/` 与 raw 相关 **142 个文件
  的哈希全部未变**；唯一 GPU attempt 仍为 `attempt_20261101T121601Z`，exit 0、
  stderr 0 B，未重跑。
- **可追溯性主体成立。** 旧 report/trace/JSON/script/README、旧 `task.diff/patch`
  （`d516e3e1…dc79`）与旧 SHA 清单均在 `legacy_v1_20261101/`，旧副本哈希与
  `legacy_v1_20261101/INDEX.md` 一致；当前 `task.diff/patch` 为 `793e17bc…59ed`，
  `SHA256SUMS.txt` **165/165 OK**；
  `provenance.followup` 的 6 个 changed-file 哈希、旧副本哈希与当前文件一致；
  `tracked_diff_sha256_at_followup=957620ee…c73a` 与返修完成时 tracked diff 一致
  （本审查随后修改 `review.md`，当前 tracked diff 会变为新值，不影响 Q5 产物哈希）。
- **预算 note 的已知事实基本正确。** `loss_log.csv` 235 行（iter 10–2350），
  `lambda_depth` 全 0.1，`lidar_depth_loss` 0.003818–0.823536（均值 0.17997），
  `lidar_valid_pixels` 9–2047、ratio 0.000117–0.02665，均 >0；`normal_loss` 与
  `dist_loss` 全 0；`prune_log` 无 `opacity_reset` 行；checkpoint active SH 2、
  iter 2359；cfg 的 depth 0.1→0.05、normal 0→0.05、SH/opacity reset 均在 3000/7000
  之后；R3 的 77 个 NPZ 键均为 `image/R/T/meta`，meta 无 `lidar_depth` 数组，
  `utils/tmr_boundary.py:402` 为 `include_depth=False`，`history_replay_every=0`；
  `capture()` 确实保存 optimizer state 等。`394×32=12608` 只是计算量约 14 分钟，
  损失等价未成立。

### 0A.2 前一轮两项已关闭

1. **patch 哈希自嵌已取消。** 报告 `report:36–38` 与 README `README:169–171` 不再
   写当前 `task.diff/patch` 的字面哈希，改为指向 `SHA256SUMS.txt` 与
   `provenance.json.followup.task_diff`；当前两文件实际均为
   **`793e17bc2750c03cdef772077da13a9a1a765c6c3ae9858a4948f2583cdc59ed`**，
   `SHA256SUMS` 与 `provenance.followup.task_diff` 中记录的 patch hash 也是该值。
   旧 patch `d516e3e1…dc79` 保留在
   `legacy_v1_20261101/`；`followup_changes.diff` 已明确标为第一轮返修快照，
   当前版本以 `task.patch`/`SHA256SUMS.txt` 为准。
2. **`opacity_reset` 语义已拆开。** 报告 §8（L193–195）与
   `next_budget_feasibility.md:43` 现在写明：拓扑冻结**直接约束** densify/prune/merge；
   opacity reset、SH 升阶、LR/正则/深度权重日程是**另外需显式决定的优化/日程条件**，
   保留或关闭都会影响等价性，不能从拓扑定义强制推出。前一轮这一项关闭。

**精度措辞同步：** 报告 §0 已改为“组均值 train −0.47 / eval −0.60 dB；最差单图
−2.0 dB，但不是每张都变差”；note 已改用已复核的 14.68 有效 iter/s 均值和
`ctl_s0/model/tmr_r3/cameras/*.npz` 实际路径。非阻塞项关闭。

### 0A.3 预算 note 判读与 Q6 边界

- note 正确记录了 S4 的 LiDAR 损失**不是零**、早期权重 0.1；逐像素 `lidar_depth`/
  有效 mask 未持久化；R3 只有 77 个相机且 `include_depth=False`；iter 2359 未到
  normal 7000，也未触发 depth/SH/reset 的 3000 日程。由此“固定拓扑续训”目前
  只是**计算可行性**，不是原 loss 的单变量预算对照；这一点与报告 §8 一致。
- 若下一 GS-Q6 写成“固定拓扑纯 RGB 拟合能力参照”，它是**明确不同的目标**：
  复用已存 RGB/poses、显式不含无法恢复的 LiDAR 项、固定 SH/日程/优化器设置；它
  不能证明原配置只缺预算，也不等于原训练的单变量预算对照，必须用户另行批准。
  本审查不审 Q6、不追加 Q6 要求、不授权执行。当前仍未执行任何下一实验。
- note 的 LiDAR/深度缺失是**可比性缺口**，不是本轮要解决未来训练的问题；本轮
  只记录，不重建深度、不回放。

### 0A.4 finalhash（当前，2026-11-01）

```
task.diff / task.patch        793e17bc2750c03cdef772077da13a9a1a765c6c3ae9858a4948f2583cdc59ed
SHA256SUMS.txt                aa3bb48ad37aa12a72e908dfe356df5c2844491928fda5fdf631c57041fa65b2 (165/165 OK)
provenance.json               681c77aea0282f249eaa5da456f59b2add319d8ee638c248fdb5a5d56374e05c
docs/stage6/gs_quality_q5_report.md 22f38b02ec29d14b631817422e34d218b8ec262bbf63c1ebd2b0ccf20b0df341
SCALE_SOURCE_TRACE.md         c07d28cb97d2a3ffd97ac664ec1148dab1114eca984f4ffdc848a51e92781689
scale_source_trace.json       6ebcd9dadccc0b3d44cbff0409d88cf509f6b39a84fec31401c5ac17e05b49a1
README.md                     d81ab849d0e9e7d925ca3bf0e25d46be1a8bbbd06dcc31bcfda0df37c0608e5e
next_budget_feasibility.md    4b2e8d65a74e9e83ddae93876cbfa4a9aaed70181cb716e8b4efa9057fd8c3f5
scale_source_trace.py         af3f633df3a07cf7b84c3d3828de8251f00b00ea36c2978c5a2481f2804440a4
legacy old task.patch         d516e3e17112a45e5faaa1eeb8897afbfbaff5850d4721831c402e22d202dc79
```

> 报告/README 已不内嵌当前 patch 哈希；上表为本次关闭核验读取的实际值。旧
> `legacy_v1_20261101/followup_changes.diff` 是第一轮返修快照，不随本轮重写。

## 0. 首轮裁定（历史）

| 项 | 裁定 |
|---|---|
| GPU 次数、attempt、隔离、原模型不变 | **通过**：仅 `attempt_20261101T121601Z`，exit 0、stderr 0 B；1302/1302 行、0 error；前后 checkpoint sha256 与模型张量摘要相同；无重试/扩组/预览 |
| mask 定义、维度、ID/数量、嵌套、委托 | **通过**：`s=(exp(_scaling[:,0])+exp(_scaling[:,1]))/2`、`o=sigmoid(_opacity)`；4186/17630；CPU 预检、GPU 实际、审查复算三方 ID 对称差 **0**，float32/float64 对称差 **0**；`mask_2m ⊂ mask_0p5m`；只覆盖 `get_opacity`，其余属性委托原模型 |
| baseline 复现 | **通过**：`original` 434 行对 Q4 的 PSNR/SSIM/MSE/SSE 最大差 **0.0**；Q4 对 Q3 的 40 eval 原本也是 0 |
| 三组读数、配对、分段、图像 | **通过（有限定）**：独立 CPU 复算与报告逐项一致；未发现数值/配对/分母错误。但这是**直接可见贡献的前向对照**，不是逐像素分解、不是重训、不是几何正确性证明 |
| CPU 尺度来源追踪文字 | **首轮需修正；同轮返修见 §0A**：公式和“仅新批次 kNN”正确；首轮指出的“0.05 m 体素/去重网格给出尺度下限”“初始化典型尺度较小、更可能来自优化期”已按 §0A 改写 |
| 总体 | **首轮需修正；同轮返修已关闭，见 §0A**：前向实验和读数通过；尺度追踪/报告边界与最后两处文档问题均已修 |
| 质量判定 | **未判定**：本轮无 dB 通过线；旧正式协议未通过状态不变，不能把“诊断有贡献”写成“质量通过/失败” |
| 下一实验 | **未授权**：报告回到固定拓扑预算对照的建议与本次证据匹配，但由 Planner/用户决定；本审查不授权自动执行 |

**一句话：** Q5 的唯一变量前向对照和 CPU 复算成立：屏蔽这两组大盘片只带来很小的、分视图混合的
PSNR 变化，屏幕 alpha 不打洞，最差视图的结构没有恢复，好视图反而变差；因此不支持它们作为
灰雾/低质量主因，只支持“在部分视图有可见贡献”。但 `SCALE_SOURCE_TRACE.md` 把 0.05 m 体素
误写成尺度/最近邻下限，并在没有逐点历史时把大盘来源排序为“更可能优化期”，这两点已在同轮
返修中关闭；无需新 GPU、点云重放或训练。

## 1. 次数、身份、命令与隔离

| 项 | 核对值 |
|---|---|
| checkpoint | `output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth`，sha256 `0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521`，iter 2359，68476 GS |
| active SH | `active_sh_degree=2`，构造上限 3（attempt summary；前向按该状态） |
| attempt | 仅 `attempts/attempt_20261101T121601Z`；exit 0；stderr 0 B；`started_utc` 12:16:01Z、`finished_utc` 12:16:22Z；脚本 `elapsed_sec=14.705 s` 是循环/汇总区间，**不是整命令 21 s** |
| 前向 | 3 组 × (394 train + 40 eval) = **1302**；`torch.no_grad`；模型只 `torch.load` 一次；`per_view.csv` 1302 行、0 error、无重复 `(case,split,uid)` |
| 额外调用 | 无单点试渲、无 preview、无 CUDA 预检命令、无重跑、无阈值扩展；GPU 作业 1/2，未用满重跑额度 |
| 输入哈希 | Q4 manifest `73894d61…`、fixed40 `eb9b196a…`、Q4 per-camera `57a42ac0…`、Q4 subset `8cc594b6…`、S4 cfg `9135d2aa…` / `a2342ffb…`，均与报告一致 |
| 版本 | GPU run 记录 torch **2.7.1+cu118**、python `gs_env`；本次审查用 CPU torch **2.14.0+cu130**（base）读 checkpoint/CSV/PNG，mask ID 与 GPU 实际及 CPU 预检仍完全一致；未用 GPU |
| 产物哈希 | `SHA256SUMS.txt` **154/154 OK**（含 3 个脚本、报告、README、CSV/JSON、15 张 montage 与 `mask_ids.npz`）；`task.diff` 与 `task.patch` 逐字节相同，sha256 `d516e3e1…dc79` |
| 隔离 | 审查修改 `review.md` 之前，`git diff` sha256 为 `0d9d4335…a707d`，与 Q5 provenance 的 before/after 相同；本审查只新增/修改本审查文件与 `review.md`；`task.diff` 只新增 3 个 Q5 脚本、报告、README，未改生产代码/checkpoint/旧 raw |
| 原模型不变 | `digest_before == digest_after`（`_xyz/_features_dc/_features_rest/_scaling/_rotation/_opacity` + active SH + N，combined `6d5a76f6…`）；checkpoint 文件前后 sha256 相同 |

审查只读 CPU/既有 PNG；未启动渲染/训练/ROS/bag 或 GPU 作业。为记录透明：审查中一次
`torch.cuda.is_available()` 环境探测返回 False（驱动过旧），未分配显存、未前向；它不计入
Q5 的 GPU 作业数，也不改变“1 次作业、无重跑”的结论。

## 2. 独立 CPU 复算

### 2.1 mask 与 checkpoint 统计

`CUDA_VISIBLE_DEVICES=''`、`torch.load(..., map_location='cpu')`，只读 `_scaling`/`_opacity`；
未 import rasterizer，未渲染。

| 组 | 数量 | 占 68476 | 与 CPU 预检 | 与 GPU 实际 | 组内 opacity 中位/均值 | 组内 s 中位/均值 |
|---|---:|---:|---:|---:|---:|---:|
| `mask_2m` | **4186** | 6.1131% | 对称差 0 | 对称差 0 | 0.100 / 0.1226 | 2.891 m / 3.516 m |
| `mask_0p5m` | **17630** | 25.7462% | 对称差 0 | 对称差 0 | 0.100 / 0.1227 | 1.199 m / 1.640 m |

- 嵌套：`mask_2m` 中不在 `mask_0p5m` 的 ID 为 **0**；反向差 13444。
- float32/float64 掩码对称差：`mask_2m` **0**、`mask_0p5m` **0**。
- Q4 一致性：`s>2 m` 共 5631 个（8.223%），其中 opacity<0.5 占 **74.338%**、opacity 中位 0.1，
  与 Q4 的 74.3% 一致。
- 全 checkpoint：`s` 中位 0.1838 m、均值 0.6306 m、p90 1.763 m、max 29.37 m；
  opacity 中位 0.2843、均值 0.4919、55.30% <0.5。这些只描述终点，不是逐点来源。
- 代码核对：`mean_axis=0.5*(exp(_scaling[:,0])+exp(_scaling[:,1]))`，不是 max-axis；
  `o=sigmoid(_opacity)` 是盘片自身 opacity，不是屏幕 alpha；未使用 `max_radii2D`、历史
  max-radius 或 logits 选点。`mask_ids.npz` 的 ID 是 checkpoint Gaussian 序号。

### 2.2 组内读数与配对（与报告 §3–§4 逐项一致）

| case | split | n | PSNR mean | ΔPSNR mean | median | 改善/下降 | SSIM mean | ΔSSIM | α<0.5 max | ΔRGBstd |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| original | train | 394 | 14.3996 | — | — | — | 0.5248 | — | 0 | — |
| original | eval | 40 | 14.5924 | — | — | — | 0.5429 | — | 0 | — |
| mask_2m | train | 394 | 14.4173 | **+0.0178** | +0.0011 | 228/166 | 0.5247 | −0.00005 | 0 | +0.0020 |
| mask_2m | eval | 40 | 14.6346 | **+0.0423** | +0.0098 | 28/12 | 0.5432 | +0.00037 | 0 | +0.0019 |
| mask_0p5m | train | 394 | 14.4696 | **+0.0700** | +0.0453 | 225/169 | 0.5236 | −0.0012 | 0 | +0.0182 |
| mask_0p5m | eval | 40 | 14.6774 | **+0.0851** | +0.1116 | 26/14 | 0.5433 | +0.0004 | 0 | +0.0166 |

- `original` 对 Q4 的 434 行四项指标最大差均为 **0.0**；因此 `original` 的 14.3996/14.5924
  不是新地图读数，而是同一 checkpoint、同一相机路径的复现。
- 全部 1302 行：`alpha<0.5` 比例最大值 **0.0**；单图 alpha 均值最低 **0.9995599**；单图
  alpha p10 最低 **0.999059**。屏蔽 25.7% 盘片没有在 `alpha<0.5` 意义上打洞，这与报告一致。
- 改善/下降按 ΔPSNR>0/<0 计；三组均无恰好 0 的并列，`改善+下降=n`。
- 分源进度：16 个桶的 n、均值、改善/下降数全部与报告 §4.1 一致（见
  `recompute_q5.json:by_progress`）。`mask_0p5m` eval 105–140 s 的均值 −0.106 dB 由个别
  高 baseline 视图拉负，中位数 +0.208 dB；报告已明确不据此推断“后期地图更好”。
- baseline 分层（描述性）：`mask_0p5m` train <15 dB n=305、+0.161（194/111）；
  15–18 dB n=46、−0.032（19/27）；≥18 dB n=43、−0.469（12/31）。eval 对应
  +0.175（23/7）、+0.226（2/3）、−0.596（1/4）；Pearson train −0.428、eval −0.474。
  这些数字复算一致；但 eval 高 baseline 桶只有 5 张，且 ΔPSNR 含 baseline 项，关联只能
  作描述性线索，不能单独证明“好视图由这些盘保护”。
- 极值复算：eval #36 baseline 21.559、−1.997 dB；train uid 299/300/301 约 91 s，
  −1.89/−1.61/−1.63 dB；最好 train uid 359 +1.389 dB；#32 10.797→11.027 dB。
  与报告 §4.2/§7 的引用一致。

## 3. 图像证据

已查看 `analysis/subset_montage/` 的 15 张固定映射图（5 个最差 eval + 10 个邻近 train），
并核对 `subset_raw/` 的 15 个 GT 为 **320×240**、三组 RGB/alpha 齐全；`subset_index.json`
的 15 个 tag 数值与 `per_view.csv` 逐项一致（0 mismatch）。读数：

- GT 中电视、桌子、箱子、人物轮廓清楚；`original` 是明显灰雾、低频、结构不可辨。
- 两档屏蔽后的 RGB 只有**轻微暗化/对比度或亮度变化（方向随图不同）**；#32、#18、#06、
  #33 及邻近 train 都没有恢复 GT 的电视/桌子/箱子轮廓。差值面板以低频暗化为主，没有
  结构轮廓。
- alpha 面板视觉全白；`subset_raw` 中被屏蔽组的 alpha 最小字节为 **252/255**
  （约 0.988，仍远高于 0.5），不是严格 255；“alpha<0.5 either”面板为黑，与
  `alpha<0.5=0` 一致。
- 因此报告“最差视图结构没有恢复、只是颜色/亮度变化、屏幕 alpha 不打洞”的判读成立；
  不能把这小幅 PSNR/RGBstd 变化写成结构恢复或几何正确。

## 4. CPU 尺度来源追踪：哪些正确、哪些必须收回

### 4.1 已核对正确的部分

- `create_from_pcd`：`dist2=clamp_min(distCUDA2(整份 bootstrap 点云), 1e-7)`，
  `scales=log(sqrt(dist2)*scale_multiplier)[...,None].repeat(1,2)`，opacity 初值 0.1；
  S4 `slam_densify_defaults=False`，bootstrap 调用未传第三参，故 `scale_multiplier=1.0`。
- `extend_xyz`：`n_new>=4` 用新增批次自身的 `distCUDA2(pcd.points)`；`1<n_new<4` 用批内
  两两距离的最近 1–2 个均值；`n_new==1` 用当前 `get_scaling` 中位数回退（无有限值时
  0.01×extent）。新点尺度的 kNN **只含新增批次**，不含已有地图。
- `_deduplicate` 只用已有地图决定“哪些 incoming 点保留”，不参与尺度 kNN；
  `_sample_pointcloud` 每体素留 1 点；`densify_and_split` 子盘为父尺度/1.6，
  `densify_and_clone` 原样复制；checkpoint 只保存最终 `_scaling`，日志不按 surfel 索引。
- 这些代码接点与当前源码行号/hash 一致（`scene/gaussian_model.py` `0eea4120…`、
  `scene/__init__.py` `594d42f3…`、`simple_knn.cu` `1b24c6be…`）。

### 4.2 必须收回或改写的过强表述

**(A) “0.05 m 体素/去重网格给出尺度或最近邻下限”不成立。**
`_sample_pointcloud` 是“每体素留 1 点”，不是 Poisson-disk 采样；相邻体素边界两侧的点
可以任意接近。合成反例（只验证公式，不是本 run 点云重放）：`(0.049999,0,0)` 与
`(0.050001,0,0)` 落在不同体素，距离约 **2.0e-6 m**，两点都会被保留，远小于 0.05 m。
去重只决定保留哪些点，**不设置尺度**；它可能使存活批次变稀疏，从而间接增大批内 kNN
距离。`create_from_pcd` 与 `extend_xyz` 的 `n_new>=2` 分支只有 `sqrt(1e-7)=3.16e-4 m`
的 clamp 几何下限；`n_new==1` 分支的 clamp 下限是 `1e-6 m`（回退值通常更大）。这些是
数学下限，不是典型尺度，也不是 0.05 m 体素给出的“实际下限”。这三个量必须分开写：
**硬 floor（主分支 3.16e-4 m）／采样/去重网格尺寸（0.05 m）／该批次的实际 kNN 尺度（未知）**。

**(B) “初始化本身典型尺度较小、更可能来自优化期累积”没有证据，不能排序。**
`extend_xyz` 的 kNN 只看新增批次：即使已有地图很密，去重后只剩少量点、或批次本身稀疏，
批内 3-NN 距离仍可能很大。合成公式反例（不是观测批次）：4 个点
`(0,0,0),(10,0,0),(0,10,0),(0,0,10)` 的 3-NN 均方距离为 100/166.7/166.7/166.7，
对应初始尺度 **10–12.9 m**，直接在初始化阶段就 >2 m；`n_new==1` 回退还会继承当前尺度的
中位数，可能本身就是大值。因此“初始化典型小、优化期变大”既不是静态源码能推出的，
也不是概率排序；正确写法是：**稀疏 bootstrap/extend 批次、`n_new==1` 回退、Adam 对自由
log-scale 的累积更新、split/clone 谱系均可能，checkpoint 无逐点历史，无法排序或排除任一项。**
这不是“初始化有错”的证据，也不是“优化期更可能”的证据。

**(C) 报告 §6 第 3 条的“0.05 m 体素降采样，因此稠密批次的批内最近邻通常在 0.05–0.1 m”
应改为限定句。** 对非常稠密的批次，最近邻可能在体素量级附近，但**没有严格下限**；
稀疏批次（尤其去重后）可远大于 0.05 m。可改为：“体素降采样把输入限制为每体素 1 点；
稠密批次的距离常在体素量级附近，但这不是保证，稀疏批次的批内 kNN 可远大于 0.05 m，
且已有地图的密度不构成新增批次距离的上限。”

**(D) 报告 §5 “灰雾的剩余部分不来自这两组”应加限定。** 本实验只把这两组的**直接可见
贡献**置零；屏蔽后剩余灰雾仍在，说明剩余灰雾不能由这两组的直接贡献解释，但不能排除
它们通过训练/几何/优化耦合的间接影响。建议改为：“屏蔽这两组后剩余灰雾仍在；因此剩余
灰雾不由这两组的直接可见贡献解释，间接/训练耦合未测。”

**(E) 报告 §7/§8 的“提供有效表面 / 承载有效表面”应改为“在这些好视图提供正向可见贡献”。**
高 baseline 视图在 `mask_0p5m` 下变差，支持这些盘片**有正向可见贡献**（可能来自表面、
颜色或覆盖），但不能仅凭前向反事实证明它们代表**几何有效的表面**，也不能证明线上剪枝
安全。报告 §9 已有“不能反推几何正确”的限制，§7/§8 的措辞应与之一致。

### 4.3 结论边界

- 静态源码能证明的是**公式与邻域**：新点 kNN 只在新批次内；去重不设尺度；split 子盘更小；
  clone 复制；checkpoint 只有终值。
- 静态源码**不能**证明某个 >2 m 盘来自哪一步，也不能把 resize/opacity_reset/训练不足
  自动归因。本轮不重放点云、不训练；这部分只能标“未知/缺证”，不能给成因概率排序。

## 5. 判读

| 命题 | 裁定 | 依据 |
|---|---|---|
| 这些盘片**主导**灰雾/低质量 | **不支持** | 屏蔽 25.7% 后全图均值仅 +0.070/+0.085 dB；最差 #32 仍约 11.03 dB；结构未恢复；好视图变差 |
| 这些盘片在**低质量视图**贡献一小部分灰雾 | **有限支持** | baseline<15 dB 组 +0.16 dB，194/305 train 改善；但分视图混合、幅度小 |
| 这些盘片在**好视图**有正向可见贡献 | **支持（反证）** | baseline≥18 dB 组 −0.47/−0.60 dB，最差 −2.0 dB；但只证明可见贡献，不证明几何正确 |
| 它们是屏幕覆盖的支撑（`alpha<0.5` 空洞来源） | **不支持** | 1302 次前向 `alpha<0.5` 恒 0；屏蔽 25.7% 不打洞 |
| “>2 m 且低 opacity”单独是主因 | **不支持** | 该档 +0.018/+0.042 dB，平均效应量小；原始重复差为 0、随机噪声未估，不能写成“噪声量级”；且两档不可加分解 |
| 几何正确 / 预算不足 / 唯一根因 | **均不能** | 本对照只隔离直接可见贡献；无重训、无逐点历史、无逐像素分解 |
| 小幅 PSNR/亮度变化等于结构恢复 | **不成立** | 15 张 montage 只有低频暗化/对比度变化；GT 结构未出现 |
| `radii>0`/历史 max-radius 是贡献 | **不成立** | Q5 未用它们选点；它们只是视锥/历史统计，不是有效贡献 |

补充：

- `mask_2m` 的**均值**接近零，但不是逐图都“几乎无影响”：eval 单图 ΔPSNR 范围约
  −0.10～+1.04 dB，train 约 −0.25～+0.59 dB；报告应把“几乎无影响”限定为均值/总体。
- 高 baseline（≥18 dB）组是**组均值**变差（train −0.469、eval −0.596），不是每张都变差：
  train 12/43 改善（最大 +0.86），eval 1/5 改善（+0.21）。这支持“平均正向可见贡献”，
  不能写成“所有好视图都依赖这些盘”或“几何有效”。
- alpha 均值变化仅约 −2.5e−6（2 m 档）与 −2.1e−5～−2.4e−5（0.5 m 档），且
  `alpha<0.5` 恒 0；不能把“alpha 下降”自动读成地图变坏/变好，本审查只把 `alpha<0.5`
  当作屏幕空洞检查。
- RGB 均值变化同样很小且方向混合：`mask_0p5m` train +0.0029、eval +0.0039
  （单图约 −0.031～+0.069）；`mask_2m` +0.0008/+0.0011。均值亮度/对比度变化不是结构恢复。
- 报告“两档对比的差提示小幅效应主要来自 0.5–2 m 段，但两档不是可加分解”这一限定
  是正确的；不要写成“0.5–2 m 段贡献了 X dB”。

## 6. 裁定与最小修法

**总体：需修正（文档/证据级，不重跑）。** 前向实验、mask、baseline、读数、图像和隔离均
通过；必须修正的是尺度追踪的下限/归因文字，以及报告数处因果/概括措辞。

最小修法（不需要 GPU、点云重放或训练）：

1. 修 `scripts/gs_q5_scale_source_trace.py` 第 223–226、294–300、374–375、426–429 行，
   重新生成 `output/s6/gs_quality_q5/SCALE_SOURCE_TRACE.md` 与
   `output/s6/gs_quality_q5/inputs/scale_source_trace.json`；按 §4.2(A)(B) 改写：
   - “0.05 m 体素/去重网格下限” → “主分支只有 `sqrt(1e-7)=3.16e-4 m` 硬 floor（`n_new==1`
     分支为 `1e-6 m`）；0.05 m 是采样/去重网格，不保证间距/尺度下限”；
   - “初始化典型小、更可能优化期” → “稀疏批次/`n_new==1` 回退/优化累积/分裂谱系均可能，
     无逐点历史，不能排序”；
   - 保留“新点 kNN 仅新增批次”和“checkpoint 只有终值”的正确结论。
2. 修 `docs/stage6/gs_quality_q5_report.md`：
   - §6 第 3 条按 §4.2(C) 改为“体素量级附近但无严格下限；稀疏批次可远大于 0.05 m”；
   - §5 末句按 §4.2(D) 加“直接可见贡献/间接未测”限定；
   - §7/§8 的“有效表面/承载有效表面”按 §4.2(E) 改为“正向可见贡献（表面/颜色未分解）”；
   - §0 的“几乎无影响”限定为均值/总体，并注明高 baseline 组是组均值变差而非逐图
     全变差（train 12/43 改善、eval 1/5 改善，见 §5 补充）。
3. 上述文件改动后更新 `output/s6/gs_quality_q5/SHA256SUMS.txt`（154 项清单中对应哈希），
   并保留 `task.diff/task.patch` 与原始 attempt/CSV/PNG 不变。**不要**改 checkpoint、原
   raw、Coder 的数值表或重跑 1302 次前向。
4. 可选、非阻塞：在 trace 配置表补 `slam_densify_defaults=False` 与
   `scale_multiplier=1.0`（`create_from_pcd` 未传第三参），使“实际 cfg”更完整；不影响结论。

下一单点建议：报告 §8 的“固定拓扑、每 train 追加 32 次有效更新”与 Q5“不是这两组屏蔽
方向”的证据匹配，可作为 Planner 的候选；但本轮**不授权**执行，需用户反馈。不要因本审查
自动开跑；也不要现在加“尺度抑制/剪枝”臂——Q5 已显示该组在好视图有正向贡献，盲目抑制
可能牺牲这些视图。

## 7. 限制

- 只做两档固定阈值的**直接可见贡献**前向对照，不是逐像素/逐层遮挡分解，不能反推几何正确。
- 没有重训；不能排除这些盘片通过训练/优化耦合间接影响最终地图。
- 394 张 train 姿态来自该 run `pair_live`，未与 R3 NPZ 逐帧对照（沿用 Q4 限制）。
- SSIM 为工程内同路径实现，只作相对比较；未独立重算像素。
- 目视只覆盖 15 张固定子集；其余为数值表。
- baseline 分层与 Pearson 为描述性；eval 高 baseline 桶 n=5，且 ΔPSNR 含 baseline 项，
  不能作因果结论。
- 大盘逐点来源缺证（见 §4）；本轮未做点云重放或训练。
- 本轮无质量 dB 通过线；旧正式协议“未通过”状态不变。
