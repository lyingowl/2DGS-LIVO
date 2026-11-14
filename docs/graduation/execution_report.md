# Graduation 执行报告（P0 / P0-G / P1 / P2 / P3）

日期：2026-11-11（集中文书勘误版）  
独审：`docs/graduation/execution_review_codex.md`；实际审核者 **Codex**；Gemini 两次超时，无裁定。  
范围：本轮只做文书/状态勘误；未训练、渲染、ROS、新科学计算、改原代码/CSV/JSON/plan；未 commit。  
写区：`docs/graduation/` 现有报告、`interface_requirements.md`、`output/graduation/status.json`；新增 `report_errata.json`、`review_reconciliation.md`。

## 1. 总览（限缩后）

| 包 | 状态 | 结论 | GPU |
|---|---|---|---|
| P0 质量—预算锚点 | **passed（含勘误）** | 锚点表/差异/吞吐/散点交付；EXT-G1 名义 30k、实际 29,999 | 0 |
| P0-G 几何证据盘点 | **passed_with_gap** | 无 predicted normal/depth；GPU 渲染只能出预测图，独立参考仍缺 | 0 |
| P1 可逆 shadow 账本 | **实现偏离；原工程/科学未验收** | 现有混淆仅为偏离实现+未核标签诊断，不是正确账本效能 | 0 |
| P2 D01 CPU 时基 | **blocked → NA** | 111 窗内冲突；无独立 source↔pose 映射；D02 launch 只是线索 | 0 |
| P3 三 seed | **completed_limited_repeatability** | 两冻结配置重复性负差保留；不宣称全合同/全隔离独审通过 | 1× RTX 3060 6 GB，顺序 |

## 2. P0：质量—预算锚点

产物：`docs/graduation/quality_budget.md`、`output/graduation/quality_budget/`（原 CSV/JSON 不改）。

| 锚点 | 更新/迭代 | wall s | 全图 PSNR | 框外 PSNR |
|---|---:|---:|---:|---:|
| TB1 Q_clean seed1 | 4,462 | 171.0 | 17.862165 | 19.068452 |
| OFF-Q1 seed1 | 30,000 raw iterations | 799.807852 | 19.441492 | 20.385542 |
| EXT-G1 seed1 | 30,000 名义循环 / **29,999 实际更新**（DEF-01） | 1,116.435181 | 20.225867 | 21.041092 |

- 差异：OFF−TB1 = +1.579327 dB，EXT−TB1 = +2.363702 dB；plan 记 1.579335/2.363735，差 <4e-5 dB 来自四舍五入。
- MSE 几何均值比 TB1/OFF=1.43858、TB1/EXT=1.72335。
- TB1 4,462 / **名义 30,000** = 14.873%；这是名义分母，**不是等价有效步比例**。原 `anchor_table.csv`/`derived_facts.json` 保留 30000 字段，本报告与 errata 单独区分。
- 160 s 对 wall 为 20.00%/14.33%，未统一 wall，不写“1/6”。
- 吞吐三套来源不可合并：DOCX 21.6–24.4（监督关行）、O2b 17.1–17.2（60 s）、G4 耗时/迭代证据；逐行见 `throughput_mapping.csv`。

## 3. P0-G：几何证据

产物：`docs/graduation/geometry_feasibility.md`、`output/graduation/geometry/`。

- 盘到 18 early snapshots、6 terminal checkpoints、1,414 camera npz、384 RGB 可视化、486 个可用 LiDAR keyframe depth（488 文件中 2 个缺 depth）。
- predicted normal/depth 未持久化；camera npz 只有 `image,R,T,meta`。
- 仅有 checkpoint 时重渲染通常需 GPU；但 **GPU 渲染只能导出 predicted maps，不产生独立 GT**。独立表面/平面参考仍缺，角度/深度只能与同源 LiDAR 做一致性，不能称独立几何精度。
- 未读 checkpoint 张量、未新渲染；最小预算估算 ≤30 GPU-min，本轮未启动。

## 4. P1：实现偏离，原合同未验收

产物保留：`output/graduation/ledger/`（代码/测试/CSV/JSON 未修、未重跑）。

关键偏离（独审）：

- 独立支持帧 `MIN_SUPPORT_FRAMES=2`，合同要求 ≥3。
- 无相机位置/旋转基线 `.10m / 5°` 检查。
- 单一 voxel key 合并，未做簇分存；同体素两点可相隔近 `.173m`，3D 一致未按欧氏距离验证。
- 先 ingest 全段，再 `finalize(admitted)`；支持足够时先晋升并跳过 TTL/反证。独审复算：2,541 个 promotable 中 2,245 个只有两帧支持，1,996 个跨度 >10 s。
- `sample_frame` 的 `pw = pc @ R.T + t` 与 `_ray_refutes` 的 `pc = R @ p + t` 对 w2c 不互逆。
- `z_candidate - z_observed > clearance` 实际是前景遮住候选，不是 free-space 射线反证；5×5 最小深度不保证同一射线。
- 标签只按首观测 `uid`+像素查 mask，未核验图像身份/时间/K/可见性/遮挡。
- 只有 `max_entries`，无 128 MiB 运行时门；实测 RSS 增量 136.54 MiB 已超 128 MiB。

现有诊断：27,407 候选；可评分 2,943；误晋升 2.72%、误拒绝 96.55%、静态恢复 5.16%、动态召回 1.17%。这些只是**偏离实现 + 未核标签**的算术诊断，不是正确账本效能；不能写“正确账本因稀疏失败”。字面数值门满足与实现有效性分开；5% 等门未改。11/11 tests 只验证偏离实现，不构成原合同工程通过。

## 5. P2：D01 时基与正式 APE

- 冻结窗 `[1732437229.7428532, 1732437369.7428532]`；GT 窗内 41,767 行；估计 2,798 条。
- 窗内 2,687 个唯一 header，111 个冲突组 / 111 条额外行；完全重复组 0；同组位置差中位数 0.028512 m、最大 0.061119 m。
- header 由 `ros::Time::now()` 产生，不是传感器源时间；record order 只是发布顺序；无独立 source↔pose 映射。
- `cross_c1_replay.launch` 的 `/use_sim_time=true` 只是**另一回放配置线索**，不能证明 D01 历史实际配置或 111 冲突成因；111 冲突与 NA 保留。
- **正式 APE = NA**；不运行 evo，不用 first/last/平均/epsilon/拟合时延；τ 诊断 NOT_RUN。既有 DYN-V1 raw/first/last 不追认。

## 6. P3：两冻结配置重复性

- 6/6 臂完成：seed0 A→B、seed1 B→A、seed2 A→B；source 140 / ready 160 / hard 170。
- A=TB1，B=B11；不证明 B11 被换参，不把 densify 当单一因果。
- 保留复算读数：

| 指标 | TB1 A | B11 B | 同 seed B−A |
|---|---:|---:|---:|
| PSNR | 17.713962 ± 0.147253 | 17.012871 ± 0.154058 | **−0.701090 ± 0.021159** |
| strict bg SSIM | 0.609659 ± 0.008270 | 0.572910 ± 0.001978 | **−0.036749 ± 0.006435** |
| outside PSNR | 18.906211 ± 0.182080 | 17.709673 ± 0.182046 | **−1.196538 ± 0.076743** |
| 有效 events | 4,442.33 ± 36.61 | 3,061.67 ± 9.29 | **−1,380.67 ± 34.50** |

- 有效完成事件率：TB1 28.26068/27.79957/27.92613 events/s；B11 19.33641/19.31687/19.22700；跨度约 158.63–158.72 s；六臂均无 completion 晚于 `common_deadline`。这是事件率，不是 FPS/raw wall。
- 预算：6×170 名义 1,020 s，post-ready gate 957 s；训练进程 wall 合计 1,029.654 s（+9.654 s）。完成事件在 deadline 前，故不能仅用进程 wall 断言优化超时/预算违规；完整 ready/cutoff/kill 时钟审计未完成，不自动称已完全核清。
- 失败/复用：`seed0_tb1` 同一 attempt 先 2 次零优化失败后成功；日志/`run_result.json` 覆盖写，失败现场日志另存 `failures/`（来自会话日志副本）；原 attempt 日志已覆盖，但原失败保存链与修改后 CPU 复验再冻结未获完整认证。成功文件不代表只启动一次。
- 评测失败范围部分 unknown；完整可追溯清单见 `output/graduation/review_reconciliation.md`。不重跑评测补证。

## 7. 真实 attempt / GPU 数

- P0 / P0-G / P1 / P2：**0 GPU**。
- P3：**6 个优化臂**；**2 次已证零优化启动失败**；GPU 训练启动合计 **8 次**（6 成功 + 2 未优化），单卡顺序。
- 评测：6 主 + 6 strict 成功；`seed0_tb1` 另有 3 次 primary、2 次 strict 失败重试。失败是否已产生 GPU 前向：primary 三次均否；strict 第一次 checkpoint 已加载但未见 render，第二次至少 1 次；耗时除首次 3.477 s 外多为 unknown（日志覆盖）。未追溯范围标 unknown，**不伪造第三次**，Planner 不事后豁免。
- 未读 checkpoint 张量（P0/P0-G）；P3 评测加载 checkpoint 仅为渲染，不训练。
- 未重跑 DYN-V1/法向/OFF、未重放前端、未改生产默认、未接 P1-b/前端反馈、未新建 `gs_a9`、未补 GPU 探针。

## 8. 缺口

1. P1 原预注册工程/科学未验收；现有数值只作偏离实现诊断，真实机制未测。
2. P0-G 只可导出 predicted maps，独立 GT/表面参考仍缺。
3. P2 缺独立可信 source↔pose 映射，正式 APE NA；D02 launch 只是线索。
4. P3 只保留两冻结配置重复性差值与 events；未完成全隔离/评测像素级复核，评测失败范围与预算时钟未完全追溯。
5. EXT-G1 名义 30k/实际 29,999；14.873% 分母是名义 30k，不是等价有效步比例。

## 9. 交接与停止

- 状态见 `output/graduation/status.json`；勘误见 `output/graduation/report_errata.json`；追溯见 `output/graduation/review_reconciliation.md`。
- 接口需求见 `docs/graduation/interface_requirements.md`；未重构平台。
- 本轮只交文书更正；后续修代码/CPU 实证另进下一轮 plan 草案，本轮不设计、不执行。
