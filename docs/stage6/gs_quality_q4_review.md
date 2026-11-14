# GS-Q4 独立审查（OpenCode 自有 DeepSeek，2026-11-01，只读 CPU）

对象：`plan.md` §12.8.47、[GS-Q4 报告](gs_quality_q4_report.md)、`output/s6/gs_quality_q4/`、S4 主运行 `attempt_20261031T141012Z` 的冻结终点 checkpoint。
边界：未启动训练、续训、渲染、ROS/bag 播放、CUDA/GPU 检查或参数调优；只做 CPU 复算、CPU 读取 checkpoint 和查看既有小图。未改生产代码、Coder 报告、`plan.md`、`paper_evidence.md`、checkpoint、旧清单或原 attempt。新增证据见 [recompute_q4.json](gs_quality_q4_review_evidence/recompute_q4.json) 与 [recompute_q4.py](gs_quality_q4_review_evidence/recompute_q4.py)。本审查不重审已通过的 Q3/S4 旧部分。

## 0. 裁定

| 项 | 裁定 |
|---|---|
| 证据链、哈希、单次作业、隔离 | **通过**：`terminal_002359.pth` sha256 `0bf04911…c5521`、iter 2359、68476 GS；仅 1 个 attempt `attempt_20261101T012021Z`，exit 0、stderr 0 B、`elapsed_sec` 6.404 s（脚本循环区间；整命令按秒级时间戳约 13 s）、434/434；`SHA256SUMS.txt` 514 项全部通过；`task.diff` 仅 6 个文件（4 个新脚本、报告、README），未改生产代码 |
| 全图读数、身份、预算账本、邻域、散点 CPU 复算 | **通过**：与 `summary.json` / `budget_global.json` / `eval_neighborhood.csv` / 散点 CSV 逐项一致（见 §2） |
| 原 40 图与 Q3 对照 | **通过**：40/40 `ordinal + image_md5` 一致；PSNR、SSIM、MSE、SSE 的逐图差均为 **0.0**，不是“地图变好/变坏”，是同一路径重放 |
| 三类判读 | **混合**：训练视图拟合低**得到支持**；“预算不足”**缺证**（候选）；“低 opacity 覆盖空洞”**不支持**；“留出泛化主导”**不支持**；几何/姿态/初始化**未排除** |
| 质量判定 | **质量未判定；旧正式协议未通过状态不变**：本轮无质量 dB 通过线，不把诊断合格写成质量失败，也不写成质量通过；旧 terminal `quality_adopt=false` 原样保留 |
| 下一实验 | **未授权**：Planner 的 GS-Q5 草案（固定 checkpoint，原始与两档尺度/opacity 盘片 mask 纯前向对照）未获批准，本轮不执行 |
| 文档/可复现 | **已定点关闭（2026-11-01，见 §8）**：R3 NPZ 范围、summary/per_camera 完整表、CPU 提取历史/复现命令与缓存说明、法线图定性语义、路由历史/补审标签、active SH/计时元数据均已核对；剩余为固有限制与下一计划项（服务代价/验收），不需要 GPU 重跑 |

**一句话：** Q4 的数值和账本经独立复算成立；“训练视图也差、问题不只在 eval”这一窄结论成立；但“低不透明度导致覆盖型灰场”“train 高/eval 低”“加步数即可改善”都没有被 Q4 证明。Q4 是一份合格的**定位诊断**；本轮无质量 dB 通过线，不能把诊断合格读成质量失败；旧正式协议未通过状态不变，也不是唯一根因结论。

## 1. 证据链、隔离与次数

### 1.1 逐项核对

| 项 | 值 / 结果 |
|---|---|
| checkpoint | `output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth`，sha256 `0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521`，iter 2359，68476 Gaussians |
| attempt | 仅 `attempts/attempt_20261101T012021Z`；exit 0；stderr 0 B；`elapsed_sec` 6.4041276 s（脚本内渲染循环区间，不含进程启动/CUDA 初始化/模型与相机构造；`started_utc`/`finished_utc` 秒级约 13 s 整命令）；`per_camera.csv` 434 行（40 eval + 394 train），0 error |
| 输入哈希 | `camera_manifest` `73894d61…`；fixed40 `eb9b196a…`；derived bag `e2934eac…`；`pair_live` `4329c10a…`；`frame_lifecycle` `1697cb31…`；S4 `slam_cfg` `9135d2aa…`；均与本轮记录一致 |
| 产物哈希 | `SHA256SUMS.txt` 514/514 `OK`；`task.diff` 与 `task.patch` 逐字节相同，sha256 `1b87dca4…`；报告当前 sha256 `e7a84a80…` 与清单一致 |
| 隔离 | Q4 开工快照到 Q4 交付的 tracked diff 差异只有 Planner 对 `plan.md` 的路由/“待审结果”更新；Q4 本身没有 tracked 生产代码改动。本次审查另按授权修改 `review.md` 最新摘要并新增本审查/证据文件，未改生产代码。`task.diff` 只新增 4 个脚本、报告和 README。`output/` 大文件不入 patch，由 `SHA256SUMS` 固定 |
| 次数合规 | 1 次 GPU 前向，未重试；满足“最多初次 + 一次基础设施故障重跑”。低质量没有触发补跑；没有新增入口 attempt/nonce 计数代码 |

### 1.2 需要限定范围的两点

1. **R3 NPZ 的“姿态核验”只覆盖 12 张 eval，不覆盖 394 张 train。** 我按 `image_md5` 把 R3 camera 包（77 个 NPZ）与 manifest 对齐：12 个 NPZ 命中 fixed40 eval，`w2c[:3,:3]=R.T`、`w2c[:3,3]=T` 均通过；其余 65 个 NPZ 是 online test 相机，不在 fixed40 清单；394 张 train 没有 R3 NPZ 对应物，其姿态来自该 run 自己的 `pair_live.jsonl`。因此报告 §3 的“已核验…与 R3 NPZ 一致”应写成“12 张同时为 online test 的 eval 帧与 R3 NPZ 一致；训练姿态由 pair_live 提供，未与 R3 NPZ 逐帧对照”。这是**证据范围**问题，不是数值错误。
2. **最终 CPU 提取日志是“0 新提取 / 394 已缓存”。** `inputs/extraction_log.json` 记录 `extracted_now=0`、`already_cached=394`；缓存 PNG 的 `image_md5` 已逐张核验一致。报告写“CPU-only rosbag 读取、按 image_md5 匹配、394/394 恢复”在内容身份上成立，但应区分“最终这一遍复用缓存并校验”与“最终这一遍重新读 bag”。README 的复现第 1 步也只写了裸命令 `python scripts/gs_q4_extract_inputs.py`，缺少 `--attempt`、`--fixed40-manifest`、`--out-dir`，实际不可直接执行。按脚本必填参数，至少应写成：

   ```bash
   python scripts/gs_q4_extract_inputs.py \
     --attempt output/s6/gs_service_s4/main/package/attempts/attempt_20261031T141012Z \
     --fixed40-manifest output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json \
     --out-dir output/s6/gs_quality_q4/inputs
   ```

   若原始会话的 `--bag` / `--bag-origin-sec` 与默认值不同，应记录原始值；本次不重跑 bag。

## 2. 独立 CPU 复算

复算脚本只做 CPU：读取既有 CSV/JSON、`torch.load(..., map_location='cpu')`、读既有 PNG；没有 import rasterizer，没有调用 CUDA，没有渲染/训练。checkpoint 张量使用 `detach().cpu()`。

### 2.1 全图读数（按 split）

| set | n | PSNR mean | median | pooled | SSIM | alpha mean | alpha p10 | p50 | p90 | max alpha<0.5 | radii>0 mean | RGBstd mean |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| eval | 40 | 14.5924 | 13.8720 | 14.0723 | 0.5429 | 0.99975 | 0.99958 | 0.99987 | 0.99990 | 0.0 | 16423 | 0.1242 |
| train | 394 | 14.3996 | 13.7857 | 13.9693 | 0.5248 | 0.99975 | 0.99959 | 0.99987 | 0.99990 | 0.0 | 16204 | 0.1224 |

说明：

- alpha 的 p10/p50/p90 是**逐图分位数的均值**，不是全像素 pooled；`max alpha<0.5` 是 434 张中单图比例的最大值，实际为 0。
- 更强的表述：eval 单图 p10 的最小值为 **0.999205**，train 为 **0.999156**；即每张图至少 90% 的像素 alpha > 0.9991。屏幕合成 opacity 饱和是真实的。
- `radii>0` 的单图范围为 eval 8341–35624、train 8059–34852；它只是视锥候选计数，不是有效贡献。
- RGBstd 单图范围为 eval 0.0266–0.2471、train 0.0239–0.2762；与“低频/雾化”图像形态一致，但 std 低本身不区分欠拟合、几何或覆盖。
- 逐图 PSNR 公式 `-10 log10(SSE/230400)` 复算最大误差 0.0；pooled 14.0723 / 13.9693 也一致。

### 2.2 按源进度

| split / 进度 | n | PSNR mean | alpha mean | alpha p10 | max alpha<0.5 | radii>0 mean | RGBstd mean |
|---|---:|---:|---:|---:|---:|---:|---:|
| eval 0–35 s | 10 | 13.8203 | 0.99978 | 0.99965 | 0.0 | 20040 | 0.0811 |
| eval 35–70 s | 10 | 14.5664 | 0.99972 | 0.99948 | 0.0 | 14325 | 0.1384 |
| eval 70–105 s | 9 | 13.9535 | 0.99974 | 0.99956 | 0.0 | 16871 | 0.1496 |
| eval 105–140 s | 11 | 15.8406 | 0.99976 | 0.99963 | 0.0 | 14677 | 0.1298 |
| train 0–35 s | 101 | 13.5080 | 0.99976 | 0.99960 | 0.0 | 18218 | 0.0925 |
| train 35–70 s | 99 | 14.4158 | 0.99975 | 0.99957 | 0.0 | 14986 | 0.1343 |
| train 70–105 s | 96 | 14.4812 | 0.99975 | 0.99958 | 0.0 | 16337 | 0.1383 |
| train 105–140 s | 98 | 15.2221 | 0.99976 | 0.99961 | 0.0 | 15228 | 0.1257 |

两集合都是末段最高、首段最低，幅度约 1.7–2.0 dB；分桶人数、视角分布和内容不同，不能据此说“后期地图更好”或“早期视图被遗忘”。alpha 在所有进度桶都饱和，进度不是 alpha 空洞的解释变量。

**文档缺口（非阻断）：** 报告 §5.1/§5.2 只列了 PSNR/SSIM/alpha<0.5/radii 的部分列，没有把这些 alpha 分位数与 RGBstd 按 split 和进度列全；数据本身在 `summary.json` 中且与我的复算一致。建议在报告补一张上述表，或由 Planner 接受 `summary.json` 作为完整表。

### 2.3 Q3 对照与身份

- 40/40 eval 的 `ordinal + image_md5` 一致；`psnr_new − psnr_q3` 全为 **0.0**；SSIM、MSE、SSE 的逐图差也全为 **0.0**。这说明本轮 eval 相机构造、分辨率、指标路径与 Q3 是同一口径，数值差不是脚本漂移或地图变化。
- 渲染设置与 Q3 一致：320×240、构造上限 `sh_degree=3`、**实际 `active_sh_degree=2`**（CPU 只读 checkpoint `capture[0]` 复核；`restore()` 原样恢复，本次前向最多 9 个 SH 系数；数值复现不受影响）、`scaling_modifier=1.0`、黑背景、`depth_ratio=0.0`、`convert_SHs_python=false`、`compute_cov3D_python=false`；train 用 `_keyframe_to_camera` 的镜像构造、eval 用 `te.build_cameras`，两者都把 P1 的 `fx/fy/cx/cy` 经 `Camera.intrinsics` 传入；S4 `slam_cfg` sha256 `9135d2aa…`，`window_size=32`、`opacity_reset_value=0.1`。
- manifest eval 40、train 394；`frame_lifecycle` 为 394 train + 77 test；R4 `accept_train` 为 394 个事件 / 394 个唯一 occurrence / 394 个唯一 frame_uid；manifest、lifecycle、per_camera 的 train uid 集合与 image_md5 集合完全一致。
- 434 张图片逐张重算 `image_md5`：**0 处不一致**。394 个 train image_md5 唯一；eval/train 的 image_md5 交集为空（**身份不交叉**）。
- `missing=[]`、`missing_train=0`；accepted = renderable = selected = valid = **394**，没有因缺失相机缩小分母。12 张 eval 是 online test holdout，28 张是 `low_motion` 丢弃；28 张从未进入训练/测试流，不能当作“应加入训练”的证据。
- 434 个 `w2c` 全部有限；旋转正交误差最大 `9.9e-7`，det 1.0000002。12 个 R3 NPZ 命中的 eval 帧 R/T 关系 0 处不一致；394 张 train 无 R3 NPZ（见 §1.2）。

### 2.4 预算账本

定义按报告：`selected` 是 R4 选择次数；`valid` 是 `optimizer_completed` 中 `completion_evidence = cuda_event_synchronize`、`finite_loss = true`、`effective_gradient = true`，按 `step_token` 去重后经 `participant_occurrence_ids` 回映到 train 身份。选择不被提升为更新。

| 量 | 复算值 |
|---|---:|
| accept_train 事件 / 唯一 occurrence / 唯一 uid | 394 / 394 / 394 |
| 被选择过的相机 | 394（`accept_never_selected=0`） |
| selected 事件 / 唯一 occurrence | 2359 / 394 |
| optimizer_completed 事件 | 2340 |
| 满足三项证据的完成 | 2340 |
| valid（唯一 step_token） | 2340（重复 token 0） |
| 每个完成事件的参与 occurrence 数 | 全部为 1 |
| valid 回映求和 / valid uid 数 | 2340 / 394 |
| selected 但未 valid | 19 |
| selected > valid 的相机 | 18 |
| 零有效更新相机 / 未渲染相机 | 0 / 0 |

19 次未完成的对账：18 次 `skipped / no_parameter_change`（iter 600–2300，每 100 iter 一次；对应 `optimizer_step_verified.changed=false`）+ 1 次 `terminal_incomplete`（iter 2359，`optimizer_submit_cancelled` 的 `stop_gate_draining`；无后续完成）。没有 `unknown` 或 `unassociated_other_completion`。

每相机分布（394 台）：

| 指标 | min | p25 | median | p75 | max | mean | sum |
|---|---:|---:|---:|---:|---:|---:|---:|
| selected | 3 | 5 | 6 | 7 | 14 | 5.987 | 2359 |
| valid | 3 | 5 | 5.5 | 6 | 14 | 5.939 | 2340 |

`2340 / 394 = 5.939`；`2359 / 394 = 5.987`。报告用的是 394 的实际 N，不是旧的 69，也没有删零更新相机。

### 2.5 eval 邻域预算

- 以每张 eval 的 `source_time` 为中心，取 train 相机 `source_time` 的 ±2.0 s 窗口；窗口内相机数 6–16；每张 eval 的邻域 selected 和 30–119，valid 和 30–118。
- 邻域列求和的是这些 train 相机**全轮**的 selected/valid，不是只统计 ±2 s 内的更新事件。代码路径与 CSV 一致，0 处 mismatch。
- 40 个窗口的 valid 合计为 **2621**，而全局 valid 是 **2340**；这直接说明窗口重叠，不能相加成全局步数。报告已明确写出，正确。
- 最差 5 的邻域：`#32 10/47/46`、`#18 8/56/55`、`#06 12/60/60`、`#21 8/39/39`、`#33 8/30/30`（n/selected/valid），与报告 §8 一致。

### 2.6 散点与相关

- train 面板：x = 每相机全轮 valid（3–14，只有 12 个不同值，382 个 ties），y = 终点 PSNR；Pearson **0.4733**，Spearman **0.2229**（scipy 1.13.1，平均秩处理 ties）。
- eval 面板：x = 邻域 valid 和（30–118，32 个不同值，8 个 ties），y = eval PSNR；Pearson **0.4218**，Spearman **0.3111**。
- `scatter_train.csv` 与 `budget_per_train.csv` 逐行一致；`scatter_eval.csv` 与 `eval_neighborhood.csv` 逐行一致；图的标注值与复算一致。
- 补充的描述性检查（不是 Coder 表）：把线性源进度项剔除后，偏 Pearson 为 train **0.4959** / eval **0.4726**，偏 Spearman 为 **0.2842** / **0.3370**。但分桶内方向不一致：train 0–35 s 0.167、35–70 s −0.089、70–105 s −0.115、105–140 s 0.892；eval 分别为 0.212、−0.396、0.500、0.848。关联主要集中在末段，且仍与视角内容、可见性和覆盖混杂。**偏相关不构成因果调整，不能证明“加步数会提升”。**
- 代码注记：`gs_q4_analyze.py` 的 spearman 在 scipy 不可用时会退回 `argsort(argsort)`，该回退不处理 ties；本次实际使用了 scipy，报告的 0.2229/0.3111 是正确的。若未来要在无 scipy 环境复算，应改为平均秩或显式拒绝。
- 图中点大小按 `1 − alpha<0.5` 编码；本轮所有图该比例都是 0，点大小实际退化成一个常数，只是不会误导读数，建议后续去掉该编码或改用别的变量。

### 2.7 checkpoint 的 CPU 统计（定义、单位、范围）

读取方式：`torch.load(..., map_location='cpu')`；字段顺序与 `GaussianModel.capture()` 一致：`active_sh_degree, xyz, features_dc, features_rest, scaling, rotation, opacity, max_radii2D, xyz_gradient_accum, denom, optimizer, spatial_lr_scale, stats`。已验证：

- `_scaling` 形状 **68476×2**；`get_scaling = exp(_scaling)`，两个面内半轴；第三厚度轴不在 `_scaling` 中，而是协方差构造时补的常数 1。`scale_area = exp(sx)·exp(sy)` 是**几何圆盘面积代理**，不是渲染足迹。
- `opacity = sigmoid(_opacity)`；`max_radii2D` 是训练期历史运行最大值（只对可见点更新；存活点保留历史值，新增点补零），**不是当前视角的半径或贡献**。
- 数值与 Coder `checkpoint_stats.json` 一致（float32/float64 末位差 <1e-5，不是定义错误）：

| 量 | median | mean | p90 | max |
|---|---:|---:|---:|---:|
| 单轴尺度（m；median/p90 为单轴，mean 为两轴平均） | 0.1828 | 0.6306 | 1.763 | 29.367 |
| 尺度面积（m²，几何代理） | 0.0325 | 1.6939 | 3.067 | 862.4 |
| 不透明度 | 0.2844 | 0.4919 | 0.99999 | 1.0 |
| `max_radii2D`（px，历史最大） | 11 | 14294 | 11346.5 | 1.0628e8 |

- **“8.2% > 2 m”的定义是每 surfel 两个面内轴的均值 >2 m，不是单轴、也不是 max 轴。** 复算：mean-axis >2 m 为 **8.22%**；any-axis / max-axis >2 m 为 **8.94%**（仅两轴，二者相同）。mean-axis >0.5 m 为 **31.83%**。报告 §7 的定义表与正文一致，没有把 max 轴当均值轴。
- **补充观察（审查复算，不在 Coder 表）：** 34.41% 的 surfel 不透明度恰好为 0.1（p10、p25 都钉在 0.1）；55.30% <0.5。该 run 到 iter 2359 结束，`opacity_reset_interval=3000`，所以这不是“3000 iter reset 后”的产物；更符合 `create_from_pcd` 的 0.1 初始化/ densify 继承，但 checkpoint 本身不能证明具体来源。不要把它写成 reset 证据。
- **尺度与不透明度不是独立的：** mean-axis 尺度与 opacity 的 Spearman 为 **−0.542**；>2 m 的 5631 个 surfel 中，opacity median 0.1、**74.3%** <0.5；>0.5 m 的 21798 个中 **80.9%** <0.5；≤0.5 m 的小盘 opacity median 0.799、43.3% <0.5。全体中 **6.11%** 同时满足 >2 m 且 opacity<0.5。面积 >10 m² 的占 3.54%，>100 m² 的占 0.136%，最大 862.4 m²（极少数巨大盘）。
- `max_radii2D`：36.52% >240 px、32.12% >1000 px；最大值 1.06e8 px 极端，只能说明历史记录中存在巨大/退化半径，不能换算成“当前有多少盘片覆盖整屏”。
- xyz 轴对齐跨度 **34.98×31.85×24.49 m**，与报告“约 35×32×24 m”一致。该跨度相对室内场景偏大，提示离群点/floaters 可能存在，但本轮没有做逐点/逐视角归属，不能据此断言。

**判读：** 这些统计与“大尺度、低不透明度盘片叠加造成灰雾”的候选**不矛盾，且比单独看边际分布更具体**；但它们不是逐像素贡献分解，不能证明该候选是主因，也不能排除错误表面、姿态或初始化。报告 §7 的“可能/未证实”措辞是正确的。

### 2.8 子集图、alpha 与法线

- `subset/` 共 75 个 PNG = 15 个 tag × 5（gt/render/alpha/normal/montage）：5 个最差 eval + 10 个唯一邻近 train；`subset_pairs.json` 记录配对位姿差、时间差和 ledger 计数。10 个 train uid 为 66/67、209/210、248/249、371/372、379/380。
- 15 个 alpha 面板的像素最小值为 **252/255 或 253/255（≈0.988–0.992）**；alpha<0.5 像素比例 **0**；没有“背景/空洞”区域。
- 法线面板的字段是 `rend_normal`，渲染器把它从 view space 用 `world_view_transform[:3,:3].T` 变到 world space；保存映射是 `(n+1)/2` 并 clamp 到 [-1,1]，**没有按 alpha 做 mask**。`rend_normal` 是加权累积法线，**未归一化**（本次 15 张的逐像素 norm 均值约 0.77–0.88，p99 <0.99）。背景 `N=0` 本会显示为 128 灰；但这 15 张 alpha 都 >0.988，实际没有背景像素，normal 的“纯 128 灰”比例为 0。因此本子集不存在“把背景当法线”的污染，但法线图仍是**定性**图，不能当作单位法线或几何正确性的定量证据。
- 子集图来自本次同一 checkpoint 的相机，没有额外训练数据；文件名、uid/ordinal、md5 与 manifest/per_camera 对应。

## 3. 图像目视（最差 5 + 邻近 train）

我查看了 5 张最差 eval 的 montage，以及 10 张邻近 train 中的 4 张（#66、#209、#371、#379）。

| eval # | md5 | 进度 s | PSNR | SSIM | 邻域 n/sel/valid | 最近 train | 目视 |
|---:|---|---:|---:|---:|---|---:|---|
| 32 | `68347d73` | 112.127 | 10.7965 | 0.5168 | 10/47/46 | 372 | 近均匀灰蓝雾，电视/桌/箱只剩极弱暗块；alpha 全白；法线为大面积平滑紫/洋红场 |
| 18 | `1da6491f` | 62.506 | 11.6096 | 0.5164 | 8/56/55 | 209 | 深灰雾，电视/桌仅剩模糊暗块；alpha 全白；法线平滑紫场，局部小色块 |
| 06 | `b25d235f` | 21.302 | 12.0999 | 0.5475 | 12/60/60 | 67 | 近空白灰场，只有弱桌沿/暗点；alpha 全白；法线洋红/蓝渐变 |
| 21 | `78dacdf7` | 76.132 | 12.3468 | 0.4251 | 8/39/39 | 249 | 灰雾中仅见弱栏杆/桌沿和暗块，两名行人不可辨；alpha 全白；法线平滑并有局部纹理 |
| 33 | `a4d2f6fe` | 115.321 | 12.4964 | 0.5439 | 8/30/30 | 379 | 灰雾，弱结构 + 小方块伪影；alpha 全白；法线紫/蓝，带块状 patch |

train 邻近图（#66 近 #06、#209 近 #18、#371 近 #32、#379 近 #33）与对应 eval 的灰雾形态基本相同，个别图略多出一点桌沿/结构，但没有“训练视图明显更清晰”的证据。这支持报告的核心观察：**问题不只出现在 eval 划分**；alpha 全白说明屏幕被“某些东西”覆盖，而不是屏幕合成 opacity 的空洞。目视不能区分“已覆盖但模糊/错误表面”与“大尺度低不透明度盘片叠加造成的灰雾”，也不能证明预算不足或几何正确。

## 4. 三类判读

### 4.1 欠拟合 / 预算不足

| 子项 | 裁定 | 证据 |
|---|---|---|
| 训练视图也拟合差 | **支持（描述性）** | 394 train PSNR mean 14.3996（median 13.7857，min 10.6892，max 22.7818），SSIM 0.5248；train 不高于 eval（14.5924），差 −0.19 dB。最差 eval 与邻近 train 的图像形态相同。 |
| “只差 heldout” | **不支持** | train 与 eval 同级；没有“train 高 / eval 低”的模式。 |
| “有效更新预算不足是主因” | **缺证 / 候选** | 每相机 valid 3–14（median 5.5，合计 2340）；相关 train Pearson 0.47 / Spearman 0.22、eval 0.42 / 0.31，方向为正但强度中等且受视角/覆盖/内容混杂；分桶内方向不一致（train 35–105 s 为负，末段 0.89；eval 35–70 s 为 −0.40，末段 0.85）。没有单变量对照，不能把相关写成因果。 |
| 增加步数一定有效 | **不支持** | 没有 dose-response，没有同 checkpoint 的预算对照；阶段 1 的 20.2/17.2 与 1000/32 只作参照，不是本轮阈值。 |

**下一单点（候选，未授权）：** 冻结地图拓扑（不 densify/prune、不改窗口/密度/损失/学习率），在同一 checkpoint 上对 394 台 train 各追加 32 次有效更新（12,608 次，约现有 2340 的 5.4 倍），seed 0，然后重读原 40 图配对。**但报告没有写服务代价和配对验收口径**；按 S4 主运行 14.68 iter/s 粗算，12,608 次约 14 分钟（不含 eval/加载，非承诺值）。验证应是同 checkpoint 的配对 delta，不设新 dB 通过线；若 train 不升，则“预算不足”作为主导解释被削弱。该候选的**先验较弱**，因为当前相关不是干净的预算效应。

### 4.2 覆盖不足

| 子项 | 裁定 | 证据 |
|---|---|---|
| 屏幕合成 opacity 有空洞 | **不支持** | 434/434 的 `alpha<0.5` 比例均为 0；单图 p10 最低仍 >0.9991；alpha 面板全白。没有屏幕空间空洞证据。 |
| “低 opacity 覆盖型灰场”作为主因 | **不支持（按‘空洞’读法）** | alpha 由叠加决定；55.3% surfel opacity<0.5、8.2% mean-axis>2 m，仍可叠加出饱和 alpha。不能把 alpha 饱和读成“几何覆盖充分/没有空洞”，也不能读成“低 opacity 空洞已排除”。 |
| 几何覆盖充分 / 表面正确 | **缺证** | 本轮没有逐像素贡献、遮挡、深度/法线缺口 mask 或可见支撑统计；`radii>0` 只是视锥候选。法线图未归一化，不能作定量几何证据。 |
| 直接补点 / densify / 提密度阈值 | **当前不建议** | 没有缺口证据；本轮不能证明补点会改善。 |

**补充候选（审查 CPU 观察，不是已证结论）：** 大尺度与低不透明度高度相关（Spearman −0.54；>2 m 的盘 opacity median 0.1，74.3% <0.5；全体 6.11% 同时 >2 m 且 <0.5），这使“大尺度低不透明度盘片叠加成灰雾”比单独的边际统计更具体。若 Planner 要选一个最直接的判别性单点，**固定 checkpoint 内存副本的纯前向遮挡/贡献诊断**（例如屏蔽/降权大尺度或低不透明度盘片，或做逐视角可见支撑/贡献代理，再看同一批 eval 的配对图）比继续训练更贴近这个候选；但它是新的前向作业，本轮不执行，需另行授权。注意：这仍不能直接证明“几何错误”或“初始化错误”，只是区分“薄雾由这些盘片贡献”还是“不是”。

### 4.3 留出视角泛化

| 子项 | 裁定 | 证据 |
|---|---|---|
| 泛化差距是当前主导 | **不支持** | train 14.3996 不高于 eval 14.5924；没有“train 好、eval 差”的 heldout gap。 |
| 早期帧差 = 遗忘 | **缺证** | 0–35 s 桶 eval 13.82 / train 13.51，末段 15.84 / 15.22；分桶人数、视角、内容不同，且没有同一帧训练前后的重复评测。 |
| 28 张 low_motion 应加入训练 | **不支持** | 28 张从未进入在线训练/测试流；最差 5 全属该组只说明样本与门控/视角/进度混杂，不构成“应改准入”的证据。 |
| 用旧被否决的 N5/窗口/密度方案 | **不支持** | 本轮没有新证据推翻旧否决；不重复已否决策略。 |

**下一单点（候选，未授权）：** 仅当后续训练拟合已恢复（train 明显上升）而 eval 仍低时，才做一次固定预算、只改**视角分布**的单点检查（如按时间/视角均匀化采样权重），不改损失与密度。当前没有满足这个前提，不建议现在调准入或采样。

### 4.4 不能下的结论

- 不能从 Q4 反推“几何无误”：alpha 饱和只否定屏幕空洞，不否定错误表面、漂浮或大尺度盘片。
- 不能反推“预算不足已证”：相关是描述性的，分桶方向不一致，且没有单变量训练对照。
- 不能把 14.59 dB 与历史 14.58 或阶段 1 的 20.2/17.2 作收益对照；地图、协议、分辨率不同。
- 不能把 28 张 low_motion、早期低分、邻域预算和 `max_radii2D` 历史最大值直接拼成唯一根因。
- 不能因为某张图/某个比例低就要求改准入/窗口/密度；本轮没有支持这些干预的证据。

## 5. 具体问题与最小处理

| # | 级别 | 问题 | 证据 | 最小处理 |
|---:|---|---|---|---|
| 1 | **P2（文档范围）** | 报告 §3 “姿态/内参”行把“与 R3 NPZ 一致”和 train 姿态写在一起，容易被读成 394 张 train 都做了 R3 对照 | R3 NPZ 77 个，按 md5 只命中 12 张 fixed40 eval；394 张 train 无 NPZ；train 姿态来自 pair_live | 改为“12 张同时为 online test 的 eval 帧与 R3 NPZ 一致；train 姿态由 pair_live 提供，未与 R3 NPZ 逐帧对照”。不改数值，不重跑 |
| 2 | P3（文档完整性） | 报告 §5.1/§5.2 未按 split/进度列全 alpha 均值/分位数、RGBstd | `summary.json` 有完整字段，本次复算逐项一致 | 补一张 §2.1/§2.2 式表，或由 Planner 接受 `summary.json` 为完整表 |
| 3 | P3（可复现） | 最终提取日志是 0 新提取/394 缓存；README 复现第 1 步是裸命令，缺必填参数；精确 CPU argv 未归档 | `inputs/extraction_log.json`、README §Reproduction | 补录精确 argv（`--attempt/--fixed40-manifest/--out-dir`）与“缓存已 md5 校验”的说明；不重跑 bag |
| 4 | P3（图像语义） | 法线面板未归一化、未按 alpha mask；背景 N=0 会显示为 128 灰 | 15 张 subset alpha 最小 252/255，纯灰比例 0；normal norm 均值 0.77–0.88 | 在报告/README 标注“world-space、未归一化、无 alpha mask；本子集无背景像素，但图像只作定性”；不要把法线亮度当几何置信度 |
| 5 | P3（下一计划） | §7 的“大尺度低不透明度盘片”候选没有转成一个明确的下一单点；§9.1 预算候选缺服务代价/配对验收细节 | 本审查 §4.2/§4.1 | 由 Planner 二选一：纯前向遮挡/贡献诊断，或固定拓扑 32 次/相机预算对照；补服务代价与配对验收，不设新 dB 线；本轮不执行 |
| 6 | P3（元数据，已关闭） | Q4 `provenance.json` 记录原执行路由 `opencode/deepseek-v4.1-flash-free`，补审使用 `deepseek/deepseek-flash` | provenance `route` / `followup.route` | **已关闭**：原 `route` 保留历史，`followup.route` 另记当前补审；不把历史“统一”成当前路由，不伪造历史；见 §8 |

**定点关闭状态（2026-11-01）：** #1–#4、#6 已由 Coder 纯文档补齐并经本节点核关闭；#5（预算候选的服务代价/配对验收）保留为下一计划非阻断项，不在本轮补；active SH/计时与 §0 措辞见 §8。上表保留为审查记录，不再要求报告扩长表或 GPU 重跑。

**代码/文档小注（不要求返修）：** 报告 §2 引用的 `scene/__init__.py::_make_camera` 当前不存在，实际对应函数是 `_keyframe_to_camera`（Q4 的 `_camera_from_entry` 与其 R/T/FoV/intrinsics 构造一致）；`gs_q4_analyze.py` 的 Spearman 回退不处理 ties（本次实际用了 scipy，值正确）；散点大小编码因所有 `alpha<0.5=0` 而退化。三项都不影响 Q4 读数，若未来复用脚本/文档可顺手修正；不因它们重跑，也不作为本轮关闭的新要求。

## 6. 给 Planner 的收口建议

1. **收口 Q4 为“诊断已交付、窄结论成立、主因未定、质量未判定；旧正式协议未通过状态不变”。** 可确认的窄结论是：同一冻结终点地图在 394 train 与 40 eval 上都重度低频/雾化；train 不优于 eval；屏幕合成 alpha 饱和，没有“屏幕空洞”证据；预算因果、几何/姿态/初始化均未定。本轮无质量 dB 通过线，不把诊断合格写成质量失败；不要把 Q4 写成质量改善、覆盖充分或唯一根因。
2. **不重跑。** 只有 1 个 attempt，exit 0，434/434；低质量不是补跑理由。若只做 §5 的文档补齐，不需要 GPU；不要新增 attempt/nonce 代码或整轮平台。
3. **下一计划不由本审查授权。** Planner 的 GS-Q5 草案为：**固定 checkpoint，原始与两档尺度/opacity 盘片 mask 的纯前向对照，检验大盘片可见贡献**；该稿**未获批准，本轮绝不执行**，由用户反馈决定。上一轮列出的遮挡/预算候选只作背景；预算候选的服务代价/配对验收保留到下一计划。任何后续方案都不改准入/窗口/密度/损失，不用 28 张 low_motion 作为“应加入训练”的证据，不重复已否决的 N5/窗口/密度策略。
4. **等待用户反馈。** 本审查不授权下一实验，也不写 `plan.md` 的下一轮计划；Q4 到此关闭，由 Planner 收口并决定。

## 7. 限制

- 未重算 SSIM 像素；Q4 的 SSIM 与 Q3 逐图差 0.0 只能说明同一路径一致，不是独立 SSIM 实现验证。
- 394 张 train 姿态没有独立 R3 NPZ 对照；只有 12 张 eval 与 R3 NPZ 对齐。train 结论依赖 run 自身 `pair_live`、image_md5 唯一性和目视/PSNR 合理性。
- 法线图是未归一化、无 alpha mask 的 world-space 累积法线；本子集没有背景像素，但不能作定量几何证据。
- 相关（含偏相关/分桶）都是描述性的；源进度、视角内容、可见性和覆盖互相混杂，不能作因果。
- 目视只覆盖最差 5 + 4 张邻近 train，不是 434 张逐图审查；漂浮/残影/错误表面仍不能由单帧确认。
- checkpoint 统计是地图状态描述，不是逐视角贡献/遮挡消融；`max_radii2D` 是历史最大值，不是当前足迹。
- 本轮没有新 GPU/CUDA/渲染/训练/ROS；没有改生产代码、Coder 报告、plan、paper_evidence、checkpoint 或原 attempt。

## 8. 同轮定点关闭（2026-11-01，仅文档/哈希核验）

范围：只核对 Coder 按 §5 所做的文档补齐与 `SHA256SUMS`；未重跑 CPU 脚本、未重审全套原数据、未新增 GPU/渲染/训练/ROS/bag。实际文件时间戳显示只有以下 6 个文件在 20:11 变更：报告、README、provenance、`SHA256SUMS`、`task.diff`、`task.patch`；原始脚本、checkpoint、summary、per_camera、CSV/PNG 与唯一 attempt 均未变。

| 关闭项 | 核验结果 | 状态 |
|---|---|---|
| §5 #1 R3 NPZ 范围 | 报告 §3/§12#1 已限定为 **12 张同时为 online test 的 eval 帧**；明确 394 张 train 无 R3 NPZ，姿态来自本 run `pair_live.jsonl`，未逐帧独立对照；数值/分母不变 | **已关闭** |
| §5 #2 完整数值表 | 报告 §5.1 给出 `per_camera.csv`（434 行）与 `summary.json` 的路径、字段定义；说明 alpha 分位数是逐图分位数再平均、`rgb_std` 定义；Planner 接受这两份文件为完整表，不重复扩长报告 | **已关闭** |
| §5 #3 CPU 提取历史/复现 | README 给出历史实际命令（`/usr/bin/python3` + 三个必填参数 + 可选 `tee`）和可复现示例；写明最终 `extracted_now=0 / already_cached=394`、缓存 PNG 像素 MD5 已核对、最终未重读 bag；`--bag/--bag-origin-sec` 默认值可审计 | **已关闭** |
| §5 #4 法线语义 | 报告 §8 与 README 已标注：world-space、加权累积、**未单位归一化**、**无 alpha mask**、保存 `(n+1)/2` 后 clamp；本 15 张 alpha>0.988、无背景像素，但只作定性，亮度不是几何置信度 | **已关闭** |
| §5 #5 下一单点/服务代价 | 报告 §9 保留三类候选；本轮只关闭文档缺口，不授权执行。服务代价/配对验收保留到下一计划；本轮不新增要求 | **保留为非阻断（下一计划）** |
| §5 #6 路由标签 | `provenance.route` 保留原执行 `opencode/deepseek-v4.1-flash-free`；`provenance.followup.route` 另记补审 `deepseek/deepseek-flash`，并有 `original_route_note`；**未追改历史，也未把两者“统一”** | **已关闭** |
| active SH / 计时 | CPU 只读 `terminal_002359.pth` 的 `capture[0]` 复核 **`active_sh_degree=2`**；`sh_degree=3` 是 `GaussianModel` 构造上限；本次前向实际最多 9 个 SH 系数，数值复现不受影响。`elapsed_sec=6.4041276 s` 是脚本内渲染循环区间；`started_utc`/`finished_utc` 秒级给出**约 13 s 整命令**，两者已分别注明 | **已关闭** |
| §0 质量措辞 | 已改为“**质量未判定；旧正式协议未通过状态不变**”；本轮没有质量 dB 通过线，不把诊断合格写成质量失败，也不写成质量通过 | **已关闭（本审查文档）** |

**变更范围与最终哈希：**

- 变更文件：`docs/stage6/gs_quality_q4_report.md` `62100c70…`；`README.md` `b25cbdda…`；`provenance.json` `062cb5c3…`；`task.diff`/`task.patch` `3c18ca64…`（逐字节相同，仍为 6 个文件、1867 insertions）；`SHA256SUMS.txt` **514/514 OK**。
- `provenance.followup` 位于 `output/s6/gs_quality_q4/provenance.json`；按既有“`output/` 数据不入 patch”的约定，它由 `SHA256SUMS` 固定而不重复放入 `task.diff`。`task.diff` 仍只有 4 个 scripts + report + README。
- 未变：4 个 Q4 脚本哈希（`e57f5db6…`、`001c96dd…`、`725023bd…`、`ea24c683…`）；checkpoint `0bf04911…`；`summary.json` `4eb04d51…`；`per_camera.csv` `57a42ac0…`；`analysis_summary.json` `a3795029…`；`budget_global.json` `d1d60b43…`；`checkpoint_stats.json` `569f60b8…`；`coverage.json` `d1750a72…`；`eval_neighborhood.csv` `4aefac57…`；`budget_per_train.csv` `19ed2c2f…`。
- 仍只有 1 个 GPU attempt `attempt_20261101T012021Z`（exit 0，stderr 0 B）；`provenance.followup.gpu_jobs` 为 `new=0 / total=1`。
- 本次未改 Coder 文件、`plan.md`、`paper_evidence.md`、checkpoint、旧清单或原 attempt。

**剩余非阻断限制（不是本轮新要求）：**

- SSIM 像素级未重算；Q4 对 Q3 的 SSIM 逐图差 0.0 只说明同一路径一致。
- 394 张 train 姿态没有独立 R3 NPZ 对照；只有 12 张 eval 与 R3 NPZ 对齐，train 结论依赖 `pair_live`、image_md5 唯一性和目视/PSNR 合理性。
- 法线图定性、未归一化、无 alpha mask；不能作单位法线或几何正确性的定量证据。
- 没有逐像素贡献/遮挡消融；尺度/不透明度候选仍未被证明为主因，相关统计均描述性。
- 报告 §2 与 `provenance.reuse` 仍使用旧函数名 `_make_camera`（实际为 `_keyframe_to_camera`）；不影响数值，作为残留文字小项保留，不新增返修要求。
- `provenance.inputs[pair_live].role` 仍写“verified … against the R3 NPZ”，未在原文限定 12 eval；`followup`、报告 §3/§12 与 README 已限定，原字段作为历史保留，不新增返修要求。

**下一计划状态：** Planner 的下一 GS-Q5 草案（固定 checkpoint，原始与两档尺度/opacity 盘片 mask 的纯前向对照，用于检验大盘片可见贡献）**未获批准，本轮绝不执行**；该稿由用户反馈决定，当前止于 Q4 关闭。

## 附录：复算证据

- 脚本：`docs/stage6/gs_quality_q4_review_evidence/recompute_q4.py`
- 结果：`docs/stage6/gs_quality_q4_review_evidence/recompute_q4.json`
- 运行（CPU；仅 `torch.load(map_location='cpu')`，无 CUDA/渲染）：
  ```bash
  /home/zcyf/anaconda3/envs/gs_env/bin/python \
    docs/stage6/gs_quality_q4_review_evidence/recompute_q4.py
  ```
- 哈希核对：
  ```bash
  sha256sum -c output/s6/gs_quality_q4/SHA256SUMS.txt
  ```
- 本次复算读取的关键哈希：checkpoint `0bf04911…c5521`；per_camera `57a42ac0…`；events `c27e4043…`；camera_manifest `73894d61…`；Q3 quality_table 与 Q4 eval 逐图 PSNR/SSIM/MSE/SSE 差 0.0。
