# GS-Q4：S4 冻结终点 checkpoint 全图前向诊断（单次 GPU 前向 + CPU 分析）

日期：2026-11-01。对象：冻结 S4 主运行 `attempt_20261031T141012Z` 的终点
`terminal_002359.pth`。本报告只交付事实与口径，**不宣布审查通过、不宣布质量通过**，
不设 dB 通过线，不改 `plan.md`、`review.md`、`paper_evidence.md`，不改 S4 原始
attempt/测量产物，不改任何生产训练算法。

执行边界：**1 次 GPU 前向**（模型只加载一次，40 eval + 394 accepted train = 434 张），
随后全部为 **CPU 分析**。未启动训练、续训、ROS 节点、bag 播放、参数调优、CUDA 预检、
预览渲染或重试；作业失败即返回，不自动重跑。

## 1. 结论摘要

| 项 | 结果 |
|---|---|
| checkpoint | `terminal_002359.pth`，sha256 `0bf04911…c5521`，iter 2359，**68476** Gaussians |
| GPU 作业 | **1 次**，`attempt_20261101T012021Z`，exit 0，stderr 0 B，耗时 6.404 s |
| 渲染规模 | **434/434** 成功，0 error；eval 40 + train 394 |
| eval PSNR (40) | mean **14.5924**，median 13.8720，pooled **14.0723**，min 10.7965（#32），max 21.5592（#36） |
| train PSNR (394) | mean **14.3996**，median 13.7857，pooled **13.9693**，min 10.6892，max 22.7818 |
| SSIM | eval mean **0.5429**；train mean **0.5248** |
| 覆盖 | 全部 434 张 `alpha_lt_0_5_frac = 0.0`：屏幕合成 opacity 饱和。**这不等于"无几何空洞"，也不等于"几何覆盖充分"**（§7） |
| 账本 | 394 accepted；**2359 selected**；**2340 valid**；19 次选择未产生有效完成 |
| 每相机预算 | valid 3–14，median 5.5；**0 台零有效更新** |
| Q3 交叉核对 | 40/40 身份一致，**max abs PSNR delta = 0.0** |
| 图像形态 | eval 与 train **同时**呈重度低频/雾化，train 并不更清晰 |
| 三类判读 | 见 §9；下一单点建议是**给 Planner 的候选**，未授权执行 |

**一句话：**同一冻结终点地图在 434 张视图上均呈重度低频/雾化，train 视图与 eval
同样差，说明质量问题**不限于 eval 划分**；但本轮未做姿态/初始化/几何对照，
不能据此排除这些因素，也不构成根因结论。

## 2. 单次 GPU 作业与可复现性

| 项 | 值 |
|---|---|
| attempt | `output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z` |
| 命令 | 记录于 `command.txt`（`conda run -n gs_env python scripts/gs_q4_render_all.py …`） |
| exit / stderr | `0` / `0` 字节 |
| 耗时 | `elapsed_sec = 6.4041276 s`（脚本 `elapsed` 统计区间：模型/相机构造后启动，含 434 次前向与汇总；`render_ms` 合计 4511 ms，median 9.7 ms/张，max 105.1 ms）；按 attempt 的 `started_utc`/`finished_utc`（`01:20:21Z`/`01:20:34Z`，秒级）约为 13 s 的整命令墙钟 |
| GPU / 运行时 | RTX 3060 Laptop；torch 2.7.1+cu118；`/home/zcyf/anaconda3/envs/gs_env/bin/python` |
| 渲染参数 | 320×240，构造上限 `sh_degree=3`，实际 `active_sh_degree=2`（见下），`scaling_modifier=1.0`，黑背景，`depth_ratio=0.0`，`convert_SHs_python=false`，`compute_cov3D_python=false` |

- **计时口径：** `6.404 s` 是 `summary.json` 的 `elapsed_sec`：计时器在模型加载、相机构造和 subset 选择完成后启动，在 434 次前向、写 `per_camera.csv` 与聚合 `summary.json` 后读取；它不含进程启动、CUDA 初始化与模型/相机加载。`started_utc.txt`/`finished_utc.txt` 只有秒级精度（`01:20:21Z` → `01:20:34Z`），故整命令墙钟只能写“约 13 s”，不是精确值。
- **SH 阶数口径：** `render_settings.sh_degree=3` 是 `GaussianModel(sh_degree=3)` 的构造上限；CPU 只读 `terminal_002359.pth` 的 `capture[0]` 得到 `active_sh_degree=2`，`GaussianModel.restore()` 会原样恢复该值，因此本次前向的 `pc.active_sh_degree=2`（最多 9 个 SH 系数），`features_rest` 仍按 15×3 存储。两者不同只作文档说明，不改 raw `summary.json`、checkpoint 或任何 GPU 产物。

- 复用的接口：`scripts/gs_q1_render_quality.py` 的渲染/指标路径、`utils.terminal_eval.load_manifest`
  与 `build_cameras`（eval），以及镜像 `scene/__init__.py::_make_camera` 的构造（train）。
- 新增脚本仅做编排与统计：`scripts/gs_q4_extract_inputs.py`（CPU 取数）、
  `scripts/gs_q4_render_all.py`（单次前向 + CPU dry-run）、`scripts/gs_q4_analyze.py`（CPU 账本/覆盖/邻域/绘图）。
- 前向路径一致性：Q3 的 40 张逐图 PSNR 与本轮 **逐位相同**（delta 全为 0.0，见 §5.3），
  说明本轮的相机构造、分辨率与指标路径与 Q3 读数是同一口径。

## 3. 输入与身份覆盖

| 项 | 值 |
|---|---|
| eval 清单 | 冻结 fixed40 manifest，sha256 `eb9b196a…d6e1`，**40/40** 身份与 GT 齐全 |
| train 身份 | R4 `accept_train` + `frame_lifecycle.csv`：**394** 个 accepted 训练帧 |
| train RGB 来源 | 冻结派生 bag `output/s6_iso/derived_w1.bag`（sha256 `e2934eac…a7f1`）；建缓存时为 **CPU-only rosbag 读取**，按 `image_md5` 内容匹配。最终这一遍为**复用缓存**：`inputs/extraction_log.json` 记录 `extracted_now = 0`、`already_cached = 394`，缓存 PNG 的像素 `image_md5` 已逐张核对一致；最终一遍没有重新读 bag |
| train 恢复率 | **394/394**，`missing_train = 0` |
| 姿态/内参 | eval 取自该 run 自身 `pair_live.jsonl` 并经 R3 NPZ 核对；train 姿态也取自 `pair_live.jsonl`。**R3 NPZ 对照只覆盖 12 张同时为 online test 的 eval 帧**（`w2c[:3,:3] = R.T`、`w2c[:3,3] = T` 均通过）；R3 相机包 77 个 NPZ 中其余 65 个不在 fixed40 清单，**394 张 train 没有 R3 NPZ 对应物，未与 R3 NPZ 逐帧独立对照**。该限制不改变任何数值或分母 |
| 缺失相机 | **无**；`missing = []`。没有静默丢弃或替换任何 GT |
| 在线接纳（仅说明，不参与分母） | 40 张中 12 张作为 test holdout 被接纳，28 张到达时被 `low_motion` 丢弃 |

**R3 NPZ 证据范围：** 上述“与 R3 NPZ 一致”仅指 12 张同时属于 online test 的 eval 帧；394 张 train 的姿态由本 run 的 `pair_live.jsonl` 提供，没有 R3 NPZ 可逐帧对照。该表述限定的是证据范围，不改变数值、分母或身份覆盖。

**身份覆盖 ≠ 在线接纳。** 40 张固定清单全部渲染；其中 28 张从未进入在线训练/测试流，
但仍是同一 checkpoint 的有效视图。分母不做任何"为凑数"的增删。

## 4. 账本口径：selected 与 valid 严格分离

定义：`selected` 是 R4 账本的选择次数；`valid` 是 `optimizer_completed` 中同时满足
`completion_evidence = cuda_event_synchronize`、`finite_loss = true`、
`effective_gradient = true` 的完成，并按 `step_token` 去重后回映到 `participant_occurrence_ids`。
**选择永不被提升为更新。**

| 量 | 值 |
|---|---|
| accept_train 事件 / 唯一 occurrence | 394 / 394 |
| 被选择过的相机 | 394（`accept_never_selected = 0`） |
| selected 事件 / 唯一 occurrence | **2359** / 394 |
| optimizer_completed 事件 | 2340 |
| valid（去重后） | **2340**，unique step_token = 2340，重复 token = 0 |
| selected 但未 valid | **19** |
| 零有效更新的相机 | **0** |
| selected > valid 的相机 | 18 |

19 次未完成分类（`analysis/uncompleted_selected.csv`）：

| 分类 | 数量 | 说明 |
|---|---:|---|
| `skipped` / `no_parameter_change` | 18 | iter 600–2300，每次间隔 100 iter，选择后无参数变化而未执行 |
| `terminal_incomplete` | 1 | iter 2359，终点截断前无后续完成 |

每相机预算分布（394 台，`analysis/budget_per_train.csv`）：

| 指标 | min | p25 | median | p75 | max | mean | sum |
|---|---:|---:|---:|---:|---:|---:|---:|
| selected | 3 | 5 | 6 | 7 | 14 | 5.987 | 2359 |
| valid | 3 | 5 | 5.5 | 6 | 14 | 5.939 | 2340 |

## 5. 全图前向结果

### 5.1 汇总

| 集合 | n | PSNR mean | median | pooled | min | max | SSIM mean | alpha<0.5 比例 | radii>0 mean |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| eval | 40 | **14.5924** | 13.8720 | 14.0723 | 10.7965 | 21.5592 | 0.5429 | 0.0 | 16423 |
| train | 394 | **14.3996** | 13.7857 | 13.9693 | 10.6892 | 22.7818 | 0.5248 | 0.0 | 16204 |

eval 与 train 的均值差仅 **0.19 dB**，且 train 反而略低：**不存在"训练视图明显更好"**的现象，
即质量问题不限于 eval 划分。但本轮未做姿态/初始化/几何对照，**不能**由此排除这些因素。
`radii_positive` 只是视锥候选计数，不是有效覆盖度量。

**完整数值表（Planner 已接受，不在报告内扩长表）：** 逐图数值表为
`output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/per_camera.csv`（434 行 = 40 eval + 394 train；
含 `split, uid, ordinal, image_md5, source_time, source_progress_sec, online_admission, psnr, ssim, mse_rgb,
sse_rgb, n_elements, radii_positive, rgb_std, rgb_mean, render_ms, checkpoint_iteration, n_gaussians, error,
alpha_mean, alpha_p10, alpha_p50, alpha_p90, alpha_lt_0_5_frac`）；聚合表为同目录
`summary.json`（`eval` / `train` / `eval_by_progress` / `train_by_progress`）。字段定义：

- `alpha_p10/p50/p90` 与 `alpha_mean`：**先逐图计算 alpha 分位数/均值，再对图取平均**；不是全像素 pooled 分位数。`eval`/`train` 与各进度桶的 `alpha_p10_mean` 等字段均按此读。
- `alpha_lt_0_5_frac`：逐图 `alpha < 0.5` 的像素比例，再对图取均值；434 张逐图值均为 `0.0`。
- `rgb_std`：每张渲染 RGB 在全部 `C×H×W` 值上的标准差；`summary.json` 的 `rgb_std_mean` 是逐图 `rgb_std` 的均值。
- `radii_positive`：每图 `radii > 0` 的 surfel 计数（视锥候选），`radii_positive_mean` 为逐图均值，不是有效贡献。
- `psnr` 为逐图 `-10·log10(sse_rgb / n_elements)`；`psnr_pooled` 由各图 `sse_rgb` 与 `n_elements` 汇总后重算。

上表 §5.1 只保留主列；alpha 分位数与 `RGBstd` 的完整分 split/进度值以 `summary.json` 为准。

### 5.2 按源进度分组（描述性，非因果）

| 进度桶 | eval n | eval PSNR mean | eval SSIM | train n | train PSNR mean | train SSIM |
|---|---:|---:|---:|---:|---:|---:|
| 0–35 s | 10 | 13.8203 | 0.5104 | 101 | 13.5080 | 0.5088 |
| 35–70 s | 10 | 14.5664 | 0.5744 | 99 | 14.4158 | 0.5406 |
| 70–105 s | 9 | 13.9535 | 0.5024 | 96 | 14.4812 | 0.5094 |
| 105–140 s | 11 | 15.8406 | 0.5767 | 98 | 15.2221 | 0.5402 |

两集合都在末段最高、首段最低，幅度约 2 dB；分桶人数不等、视角分布不同，
**不据此断言"后期地图更好"或"早期视图被遗忘"**。

### 5.3 Q3 交叉核对

40/40 `ordinal + image_md5` 一致；`psnr_new − psnr_q3` 全为 **0.0**，
`max_abs_delta = 0.0`，`n_within_1e_4 = 40`。即本轮独立重跑前向与 Q3 的既有读数完全一致。

按在线接纳分组的复算（与 Q3 报告一致）：

| 组 | n | PSNR mean | SSIM mean |
|---|---:|---:|---:|
| admitted_test | 12 | 15.5738 | 0.5716 |
| dropped_low_motion | 28 | 14.1717 | 0.5305 |

该 1.4 dB 差异为观测性差异（样本量、源进度、视角、低运动门混杂），**不作因果解释**。

## 6. 预算与质量的关系

- 相关性（描述性）：eval Pearson **0.422** / Spearman **0.311**（n=40）；
  train Pearson **0.473** / Spearman **0.223**（n=394）。
- 方向为正但强度中等偏低；结合 §5 的 2 dB 级分桶差异，**不足以支持"增加步数即可显著提升 PSNR"**。
- 散点：`analysis/quality_budget_scatter.png`（及 `.svg`），逐点数据见
  `analysis/scatter_eval.csv`、`analysis/scatter_train.csv`。

## 7. 地图状态的 CPU 统计（描述性，非根因）

对同一 checkpoint 做**只读 CPU** 统计（`analysis/checkpoint_stats.json`，未改参数、未上 GPU），
可复核脚本：`scripts/gs_q4_checkpoint_stats.py`（本会话已执行的统计片段原样落盘，
脚本会先校验 checkpoint sha256 再读取）。

定义与单位（务必按此读表）：

| 列 | 定义 | 单位 |
|---|---|---|
| 单轴尺度 | `exp(scaling[:, i])`，每个 surfel 的两个面内半轴；分布按 68476 个 surfel、单轴统计 | m（场景单位） |
| 平均轴尺度 | 每个 surfel 的 `(exp(sx)+exp(sy))/2` | m |
| 尺度面积 | 每个 surfel 的 `exp(sx)*exp(sy)`；**几何圆盘面积代理，不是渲染足迹** | m² |
| 不透明度 | `sigmoid(opacity_raw)` | — |
| `max_radii2D` | 训练期记录的历史运行最大值（`max_radii2D` 缓冲）；**不是当前视角的足迹，也不是贡献度** | px |

| 量 | median | mean | p90 | max |
|---|---:|---:|---:|---:|
| 单轴尺度（m） | 0.183 | 0.631 | 1.76 | 29.37 |
| 尺度面积（m²，几何代理） | 0.032 | 1.694 | 3.07 | 862.4 |
| 不透明度 | 0.284 | 0.492 | 0.99999 | 1.0 |
| `max_radii2D`（px，历史最大） | 11 | 14294 | 11347 | 1.06e8 |

- **31.8%** 的 surfel 平均轴尺度 > 0.5 m，**8.2%** > 2 m；场景 xyz 跨度约 35×32×24 m。
- **55.3%** 的 surfel 不透明度 < 0.5。
- **36.5%** 的 surfel 历史 `max_radii2D` > 240 px（等于画面高度），**32.1%** > 1000 px。
  该缓冲是训练期最大值，**不能**换算成"当前有多少盘片覆盖整屏"。

**可检验候选（未证实）：**大尺度、低不透明度盘片的叠加**可能**参与雾化，
但本轮未做遮蔽/贡献消融，也没有逐像素贡献分解，因此不能写成"已解释"。
这些统计与渲染形态不矛盾，但既不证明也不排除任何具体成因。

复现：

```bash
python scripts/gs_q4_checkpoint_stats.py \
  --out output/s6/gs_quality_q4/analysis/checkpoint_stats.json
```

## 8. 最差 5 图与最近邻训练相机

最差 5（按 PSNR）全部属于 `dropped_low_motion`：

| # | image_md5 | 进度 (s) | PSNR | SSIM | 邻域 train 数 | 邻域 selected | 邻域 valid | 最近 train uid |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 32 | `68347d73` | 112.127 | **10.7965** | 0.5168 | 10 | 47 | 46 | 372 |
| 18 | `1da6491f` | 62.506 | 11.6096 | 0.5164 | 8 | 56 | 55 | 209 |
| 06 | `b25d235f` | 21.302 | 12.0999 | 0.5475 | 12 | 60 | 60 | 67 |
| 21 | `78dacdf7` | 76.132 | 12.3468 | 0.4251 | 8 | 39 | 39 | 249 |
| 33 | `a4d2f6fe` | 115.321 | 12.4964 | 0.5439 | 8 | 30 | 30 | 379 |

邻域为按 `source_time` 的 ±时间窗（每图 6–16 台 train，selected 30–119）。
**这些邻域和是同一整轮预算的重叠窗口，不能相加成全局步数。**

每张最差图配前后最近 accepted train 相机（10 台唯一：66/67、209/210、248/249、371/372、379/380），
每台保存 `gt / render / alpha / normal / montage` 共 5 张：
`attempts/attempt_20261101T012021Z/subset/`，索引 `subset/subset_pairs.json`。

**法线面板读法（本子集）：** `normal` 面板是 `rend_normal`：渲染器把法线从 view space 用
`world_view_transform[:3,:3].T` 变到 **world space**；它是**加权累积**的 surfel 法线，
**未做单位归一化**，也**没有按 alpha 做 mask**；保存时映射为 `(n+1)/2` 再 clamp 到 `[0,1]`。
本子集 15 张的 alpha 面板最小值是 `252/255`（≈0.988–0.992），`alpha < 0.5` 像素比例为 0，
所以没有背景像素，`N=0` 本应显示的 128 灰背景不出现（纯灰比例 0）。但这只说明本子集没有
“把背景当法线”的污染；法线图仍是**定性**图，逐像素 norm 均值约 0.77–0.88，**亮度不是几何置信度**，
不能当作单位法线、法线正确性或几何覆盖的定量证据。

## 9. 三类判读与下一单点建议（Planner 候选，未授权执行）

只给候选与初值，**不写 plan、不执行下一轮**；任何建议都未获得授权。
三条建议都遵循同一约束：**一次只动一个变量**，不并行改窗口/密度/损失。

### 9.1 欠拟合 / 预算不足

| 项 | 内容 |
|---|---|
| 得到支持 | 训练集本身拟合就低：394 张 train PSNR mean 14.40（min 10.69，max 22.78），train 与 eval 同级 |
| 仅是候选 | "有效更新预算不足"：每相机 valid 仅 3–14（median 5.5，全轮 2340），相关性 Pearson 0.47 / Spearman 0.22 只能算线索 |
| 未排除 | 几何/尺度状态（§7 的大尺度、低不透明度分布）、初始化、姿态噪声、SH 与损失权重；**未做对照** |
| 下一单点（候选） | **冻结地图拓扑**（不 densify/prune、不改窗口/密度/损失/学习率），在同一 checkpoint 上对既有 **394 台 train 相机各追加 32 次有效更新**，seed 0，然后重读**原 40 图配对**。初值 32 次/相机 ≈ 12 608 次有效更新（约现有 2340 的 5.4 倍），只改"每相机有效更新数"一个变量 |
| 不承诺 | 不承诺 PSNR 上升，也不承诺该差值可归因；若 train 不升，则"预算不足"作为主导解释被削弱 |

### 9.2 低覆盖

| 项 | 内容 |
|---|---|
| 得到支持 | 全部 434 张 `alpha_lt_0_5_frac = 0.0`，屏幕合成 opacity 饱和 |
| 不成立 | **不支持**"低 opacity 空洞主导"这一读法；alpha 由叠加决定，**不能**据此说"无几何空洞"或"几何覆盖充分" |
| 当前不建议 | 不建议直接补点 / densify / 提密度阈值——本轮没有任何缺口证据 |
| 下一单点（候选） | 仅当后续取得**缺口证据**（如深度/法线或空洞 mask 显示明确缺失区域）时，只做一次核对：该相机视锥内的点云初始化与可见支撑（实际贡献 surfel 数、深度覆盖）。若涉及超参，**从现存 cfg 列读取真实初值**，不编造阈值 |
| 不承诺 | 不承诺补点会改善；也不把 alpha 饱和当作覆盖已充分的证据 |

### 9.3 留出泛化

| 项 | 内容 |
|---|---|
| 不成立 | train 14.40 **不高于** eval 14.59（差 −0.19 dB），**不支持**"泛化差距是当前主导问题" |
| 仅是线索 | 早期进度桶偏低（eval 13.82 / train 13.51 vs 末段 15.84 / 15.22）；分桶人数不等、视角分布不同，非因果 |
| 未排除 | 姿态/初始化/几何等因素对 train 低值同样可能起作用；本轮未做对照 |
| 下一单点（候选） | 仅当**后续训练拟合已恢复（train 明显上升）而 eval 仍低**时，才做一次固定预算、只改**视角分布**的单点检查（如按时间/视角均匀化采样权重），不改损失与密度 |
| 禁止读法 | 不能把被拒的 28 张 low_motion 图当作"本应加入训练"的证据；不能把旧被否决的 N5 当作现成答案 |

## 10. 本报告不成立的推论

- 不把 14.59 dB 与任何历史读数（如旧 14.5808 dB）作可归因对照：地图、协议、分辨率不同。
- 不把 40 图读数写成旧正式 fixed-40 通过；terminal `quality_adopt=false` 原样保留。
- 不把邻域步数相加成全局步数；不把 `radii_positive` 当作覆盖率。
- 不据相关性断言"多训练即提升"；不据分桶断言"早期遗忘"。
- 不对 434 张逐图视觉逐一断言，只对已查看的最差 5 + 邻域 10 张作形态描述。
- §9 的建议是**给 Planner 的候选**，不是已批准方案；本报告不写 plan、不执行下一轮，
  也不把任何候选当作已证结论。

## 11. 交付物

| 路径 | 内容 |
|---|---|
| `output/s6/gs_quality_q4/README.md` | 布局、复现命令、口径 |
| `output/s6/gs_quality_q4/provenance.json` | 原执行路由（OpenCode / `opencode` / `deepseek-v4.1-flash-free`）、哈希、设置；本次补审路由记录在 `followup`，不覆盖原 `route` |
| `output/s6/gs_quality_q4/SHA256SUMS.txt` | 产物哈希 |
| `output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/` | 命令、日志、`per_camera.csv`（434 行）、`summary.json`、`subset/` |
| `output/s6/gs_quality_q4/analysis/` | 账本、覆盖、邻域、checkpoint 统计、散点、`analysis_summary.json` |
| `output/s6/gs_quality_q4/baseline/` | 开工前 dirty 快照 |
| `scripts/gs_q4_checkpoint_stats.py` | §7 统计的可复核 CPU 脚本（校验 sha256 后读取，无 GPU） |
| `output/s6/gs_quality_q4/task.diff` / `task.patch` | 相对开工快照的隔离改动：仅 4 个新增 scripts + 本报告 + README；`output/` 大文件不入 patch，由 `SHA256SUMS.txt` 固定 |

## 12. 文档勘误与非阻断补充（2026-11-01，CPU only）

本轮只补齐独立审查 §5 的非阻断文档/复现记录，**未新增 GPU、训练、续训、渲染、ROS 节点或 bag 回放**；GPU 作业仍只有 1 个 attempt `attempt_20261101T012021Z`。

| # | 位置 | 本次补充 |
|---:|---|---|
| 1 | §3 姿态/内参 | 把 R3 NPZ 对照限定为 **12 张同时为 online test 的 eval 帧**；明确 394 张 train 无 R3 NPZ，其姿态来自本 run `pair_live.jsonl`，未逐帧独立对照。数值/分母不变 |
| 2 | §5.1 | 给出 `per_camera.csv`（434 行）与 `summary.json` 的精确路径和字段定义；说明 alpha 分位数是**逐图分位数再平均**，`rgb_std` 见 `summary.json`；不重复扩长表 |
| 3 | `README.md` 复现 | 补精确 CPU 提取命令；**区分历史实际 argv 与复现示例**，并写明最终提取为 `extracted_now=0 / already_cached=394`、缓存 PNG 像素 MD5 已核对；不重读 bag |
| 4 | §8 与 `README.md` | 标注法线为 world-space、加权累积、未单位归一化、无 alpha mask，保存 `(n+1)/2` 后 clamp；本 15 张 alpha>0.988，无背景像素，但法线图只作定性，亮度不是几何置信度 |
| 5 | §2 / §11 | 记录 `6.404 s` 是 `elapsed_sec` 的脚本统计区间；按 `started_utc`/`finished_utc` 的秒级时间戳约为 13 s 整命令墙钟。CPU 只读 checkpoint `capture[0]` 得 `active_sh_degree=2`，与构造上限 `sh_degree=3` 不同；不改 raw `summary.json` 或任何 GPU 数据 |
| 6 | 路由 | 原 Coder/GPU 执行记录（含 `provenance.json` 的 `route`）仍为 `opencode` / `deepseek-v4.1-flash-free`，**不追改原 provenance**；本次补审/文档使用用户自有 `deepseek/deepseek-flash`，另记于 `provenance.json` 的 `followup` 字段 |

**判读不变：** §9 的三类判读与下一单点建议仍是 Planner 候选，根因未定；本轮已有的图像、预算和尺度事实保持不变。本勘误不构成质量通过、覆盖充分或唯一根因结论。
