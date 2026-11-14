# P0：质量—预算锚点表与吞吐口径

状态：**passed_with_errata（CPU，0 GPU，0 新训练，0 新渲染；EXT-G1 名义/实际更新见下）**。  
输入仅为已审产物；未读取 checkpoint 张量、未重算图像指标、未改历史结论。  
产物：

- `output/graduation/quality_budget/anchor_table.csv`
- `output/graduation/quality_budget/throughput_mapping.csv`
- `output/graduation/quality_budget/derived_facts.json`
- `output/graduation/quality_budget/scatter.png`
- 生成脚本：`output/graduation/quality_budget/build_p0.py`

## 1. 终点锚点表

| 锚点 | 迭代/更新 | source / ready / hard (s) | wall (s) | 全图 PSNR (dB) | 框外 PSNR (dB) | 点数 | 峰值显存 (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| TB1 Q_clean seed1 | 4,462 unique `optimizer_completed` | 140 / 160 / 170 | 171.0 | **17.862165** | **19.068452** | 305,129 | 2,038 |
| OFF-Q1 seed1 | 30,000 raw iterations | 140 / NA / NA | 799.807852 | **19.441492** | **20.385542** | 397,512 | 730.879 (`max_memory_allocated`) |
| EXT-G1 seed1 | 30,000 名义循环 / **29,999 实际更新**（DEF-01） | 140 / NA / NA | 1,116.435181 | **20.225867** | **21.041092** | 1,070,521 | 1,667.093 (`max_memory_allocated`); 3,818 MiB monitor used |

共同输入：Dynamic01 `derived_w1` 前 140 s；320×240；fx=303.89886474609、fy=303.917633066405、cx=164.39886474609、cy=122.76660919189。  
共同评测：fixed40 40 帧；RGB clamp [0,1]；逐图全元素 MSE→PSNR 后均值；框外为冻结框的 outside-box 代理，不是去人后的清洁 GT。

字段级溯源、mask、容量/reset/loss/表征、负载与缺失项均见 `anchor_table.csv`。下列项为 **NA** 而非估计：

- TB1 的 active span、导出/评测耗时、事件率分母未在本表重推；事件率 28.034768/s 沿用 plan 记录，不把 wall 171 s 反推成新分母。
- OFF-Q1 / EXT-G1 无 ready/hard 在线窗口；离线迭代率不报，避免把 raw iteration/wall 与在线 unique event 混为同一指标。EXT-G1 的 30,000 是名义循环，实际更新 29,999；原 `anchor_table.csv`/`derived_facts.json` 保留 30000 字段不改，本报告单独区分。
- OFF-Q1 峰值只记 `max_memory_allocated`，不等于整卡 monitor 峰值；EXT-G1 两者分列。

## 2. 差异事实（只陈述，不分解因果）

按锚点值重算：

- OFF-Q1 − TB1 全图：**+1.579327 dB**；EXT-G1 − TB1 全图：**+2.363702 dB**。  
  plan 记 1.579335 / 2.363735 dB；差 <4e-5 dB，来自输入值四舍五入，不改结论。
- 逐图 MSE 几何均值比（TB1 / 候选）：OFF-Q1 **1.43858**，EXT-G1 **1.72335**。这是逐图 MSE 的几何均值比，不是算术平均 PSNR 差，也不冒称算术均值比。
- TB1 更新数 4,462 占 OFF-Q1 **名义 30,000** 的 **14.873%**；分母不是等价有效步数，不把它写成“有效步比例”或 15% 等价步。不借 DYN-V1 的 4,295。
- 160 s 预算对 wall 的比：OFF-Q1 **20.00%**，EXT-G1 **14.33%**。两套 wall 未统一，故不写“1/6”。
- 17.862165 dB 仍是 **单一测点**，不是上限或总体均值。

三配置同时改变容量、loss、表征与预算，**不能由 3 个锚点分解单因素**；当前无预注册收益证据，因此暂不新增质量扫参。该判断不等于 20.2 dB 是上限，也不等于放弃已批主表。

散点图 `scatter.png` 只画三个终点（full / outside-box），不连线、不拟合。

## 3. 吞吐口径勘误

同一“吞吐”至少有两套来源，不能合并：

1. **DOCX 表 4 / 中期报告**：`21.6–24.4 次/秒` 对应“向量化去重、reset 0.1、**激光深度监督关**”行；同表“激光深度监督开”是 23.6/24.0，不是 21.6/24.4。测量窗口：早期方案 120 s，改进方案 145 s；聚合为地图优化迭代率中位数；显存为整卡峰值（含前端与桌面）。
2. **`docs/paper_evidence.md` §14 Task-O2b**：`17.1 / 17.2 Hz`（p10 14.2 / 14.0），60 s 窗口，锁外去重 Arm D 正式两轮。
3. **§15 Task-G2/G3/G4**：报的是每步耗时 −24.4%/−23.6%、总迭代 ~2910 vs ~1780、wall90 ΔPSNR +0.776 dB；**没有**报 21.6–24.4 Hz。

因此：

- DOCX 的 21.6–24.4 与 O2b 的 17.1–17.2 属不同实现/窗口/监督开关，不能拼成一条提升曲线。
- G4 是耗时/迭代预算证据，不能当作吞吐中位数。
- 本表不改 DOCX、不改 `paper_evidence`、不追认新数值；C3.1 应写“不可合并”的原因，而不是取最大值。

逐行字段（run/window/count/aggregation/reset/load/clock/peak）见 `throughput_mapping.csv`。

## 4. 结论与缺口

- 可引用锚点表已建立；缺值均标 NA，未用 synthetic 或事后 hash 冒充真实测量。
- 因果不可识别：三配置不是单因素消融；不写“容量/loss/表征/预算哪一项导致 +1.58/+2.36 dB”。
- 后续算力决策：P3 只做三 seed 重复性与同 seed 配对差；不因本表新增质量扫参。
- 负结果写法（C6.1）：写配置权衡与边界，不写“失败”或“普适上限”。
