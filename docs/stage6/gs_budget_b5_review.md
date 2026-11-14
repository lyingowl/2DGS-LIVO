# GS-B5 独立审查（在线 32 代表视角回放与 B1 重复对照）

- **审查范围**：仅 `plan.md` §12.8.54 本轮新实现与新差分（B5-0/B5-1/B5-2/B5-3 交付），不重审 B4 及此前已通过阶段。
- **审查方式**：全程只读 CPU。未查询/初始化 CUDA，未训练/渲染/ROS/bag，未读取 checkpoint 张量，未执行新实验，未改生产代码/Coder 报告/原始数据/`plan.md`/`paper_evidence.md`，未 stage/commit。
- **实际执行者**：Claude Code Haiku，实际模型 `claude-haiku-5-5`，会话 `3ac1353a-6fe7-407e-ba6d-daf81c503fbb`。Coder 为 OpenCode Go DeepSeek `opencode-go/deepseek-v4.1-flash`，会话 `ses_e637d3c6dffed8qJCI4FlQI9ig`（已停止，无并行编辑）。
- **复算证据**：`output/s6/gs_budget_b5/analysis/haiku_review_evidence.json`。

## 1 裁定

**实现与读数可信；无算法阻断项；质量结论按预注册限缩为“本轮主比较支持，跨重复稳健性未定”。** 存在 1 处流程偏离（训练前启动多 1 次）与 4 项集中最小文档返修，均不改变主比较数值，也不构成追加实验或源码重构的理由。

| 维度 | 裁定 |
|---|---|
| 实现（模块边界、OFF 等价、池规则、随机流） | 可信，未发现改变实验变量的隐含差异 |
| 读数（40/98/43 配对、门、分母、池审计） | 独立复算一致 |
| 质量主比较 | 本轮支持，跨重复稳健性未定 |
| 流程合规 | 偏离：多 1 次训练前启动，且第 2 次属 Coder 代码缺陷 |
| 阻断 | 无 |
| 需新 GPU | 否 |

## 2 已独立核实

全部数值由本轮从原始逐图表、历史日志、身份探针、R4 事件与冻结输入重算，不采信报告转述。

### 2.1 主比较 ON − 本轮 OFF

| 集合 | n | ΔPSNR | ΔSSIM | PSNR 改善/下降 | SSIM 改善/下降 | 门 PSNR / SSIM |
|---|---:|---:|---:|---:|---:|---:|
| fixed40 | 40 | +1.043891 | +0.031606 | 29 / 11 | 36 / 4 | 0.446203 / 0.010494 |
| 末段 98 | 98 | +0.166645 | +0.010231 | 54 / 44 | 71 / 27 | 1.358365 / 0.041235 |
| 尾 43 | 43 | +0.102565 | +0.011722 | 24 / 19 | 33 / 10 | 0.698864 / 0.033281 |

sampling SE 复算：fixed40 0.202980 / 0.004126；末段 98 0.094341 / 0.002568；尾 43 0.132908 / 0.003147，与报告一致。门取自 B4 固定 2s，未用本轮差值重定。

口径核对：尾 43 必须从 98 集合内部按 `source_progress_sec∈[125,140)` 派生（得 43）；若对 fixed40+98 并集按同一时间窗筛选会得 47，报告采用的口径正确。

absolute 均值复算：OFF 16.2216 / 0.55292、15.8845 / 0.53239、16.2613 / 0.53554；ON 17.2655 / 0.58453、16.0511 / 0.54262、16.3639 / 0.54726，与报告一致。

### 2.2 参照与漂移

| 比较 | fixed40 | 末段 98 | 尾 43 |
|---|---:|---:|---:|
| OFF − 旧 B1 | −0.284056 / **−0.012966** | −0.314847 / −0.014280 | −0.133055 / −0.010661 |
| ON − 旧 B1 | +0.759835 / +0.018640 | −0.148201 / −0.004048 | −0.030490 / +0.001061 |
| OFF − R1 | −0.156843 / −0.008206 | +0.364336 / +0.006338 | +0.216377 / +0.005979 |
| ON − R1 | +0.887048 / +0.023400 | +0.530981 / +0.016570 | +0.318942 / +0.017701 |

OFF−B1 的 fixed40 SSIM 漂移 −0.012966 确超 0.010494 负门，是“跨重复稳健性未定”的唯一来源；PSNR −0.284056 在门内。其余数值与报告一致。

### 2.3 冻结输入与门

`inputs/b4_noise_gate.json` 与 B4 原件 `output/s6/gs_budget_b4/noise/b4_noise_gate.json` 字节相同（sha256 `cacfde628989e96b15302d105c84857a21e25a586fcd19c338238ebf4863d560`），全精度值与 B4 一致；本轮未重定门，未用 N、峰值或其他基线替代。

### 2.4 身份、配对与泄漏

- 两臂各 138 行，键为 `image_md5 + source_time`，无重复键，无缺失。
- fixed40 与 last_train 身份交集为 0；fixed40 的 `run_decision` 为 test/rejected/not_seen，未被训练（OFF 25 accepted-as-test，ON 25），last_train 中 3 帧为 accepted（与既有 B5 定义一致，非本轮新增行为）。
- 身份探针独立重算：accepted train 82、test 236，两臂相等且 train/test 互不相交。
- 逐行校验 `psnr = 10·log10(1/mse_rgb)`，两臂 0 处不符。

### 2.5 回放、随机流与池规则

- ON 历史日志 2,067 行 = 2,067 个唯一 selected iteration；p 序列逐位等于 `random.Random(0)`，u 逐位等于 `random.Random(1)`，0 处偏离。
- 每个回放行的 `sample_index == floor(u·size)`（clamped），采样池大小与 draw 时池大小一致，0 处违规。
- 全部回放行满足“池非空”且“不在当前 provider 窗口”，0 处违规。
- 预算标签：OFF `provider_priority=82`、其余 2,041；ON `provider_priority=82`、`history=330`、其余 1,655。ON 的 provider 优先次数与 OFF 相同，回放未消耗 provider attempt，无 phantom 记账。
- 池审计（ON 摘要）：offer 50、add 32、duplicate 0、reject_new 11、replace 7、evictions 18、最大/终点池 32、唯一成员 32。
- 18 次满池事件每次恰为 33 候选；按记录距离独立重算受害者，0 处不符；11 次按“先删新帧”判为 reject_new，7 次按 `(source_time, uid)` 最旧替换，与 B5-1 预注册一致。
- 原路径选中窗外帧 29 / 1,737。

**命中率口径（报告需改，见 §5）**：报告的“非空池命中比例 330/330 = 1.0”实际是**非空命中后的采样成功率**（`sample_calls=330`、`sample_empty=0`），不是 `P(hit | 池非空)`。正确口径为：

- `P(hit | 池非空)` = 330 / 1,175 = **0.280851**
- 全程 `P(hit)` = 596 / 2,067 = **0.288341**
- 空池时 `P(hit)` = 266 / 892 = **0.298206**
- 实际回放比例 = 330 / 2,067 = **0.159651**
- 池首次非空出现在 iter 893，首次满池在 iter 1631；892 次 draw 发生在池为空时（892 + 1,175 = 2,067），是实际回放远低于名义 p=0.3 的直接原因。

### 2.6 模块边界与 OFF 等价

- `scene/representative_replay.py` 只做 offer/sample 与 CPU 位姿距离，不抽随机数、不碰准入/首更/loss；锁覆盖 offer 与 sample。
- provider 侧仅在 `_append_accepted_camera` 的 train 分支、`evicted is not None` 且池存在时调用 `offer`；test 分支不调用；该调用位于原 append/eviction 提交之后，不改变录取、运动锚点、窗口顺序或 legacy RNG。
- 选择链被原样移入 `_choose_viewpoint_camera`：除新增的 3 行回放分支与一处换行外，各语句与 baseline 逐句一致；`provider_priority_candidate` / `underbudget_candidate` / `forced_index` / `history_camera` / `note_selected` / `note_effective_completion` / `_provider_count` 七处方法实现与 baseline 完全相同。
- OFF 路径：日志 0 条 `[B5]`，无 `history_replay_log.csv`、无 summary、无 `[B5]` 标记；`_replay_p_rng`/`_replay_u_rng` 为 None，`history_replay_draw()` 直接返回 None 不消耗 RNG。CPU 检查 41/41 覆盖了空池、逐帧填满、重复 UID、33 候选淘汰、平局两规则、`floor(u·size)`、池不消耗 RNG、OFF 不建池/不建 RNG/不写日志、20 seed 下 OFF 选择链与 baseline 逐次同 UID 同 RNG 状态、ON 的 p/u 参考序列、命中不调 provider、AST 上 offer 仅在 train 分支且 draw 在 provider 优先之前。
- CPU 检查的限制如实登记：使用合成 Camera-like 对象，不含 CUDA/ROS/bag；provider offer 位置由 AST 静态检查而非在线运行证明；单次 CPU 检查不证明统计等价。**这三点说明 41/41 中确实包含真实核心行为检查（池规则、随机流、选择链可执行等价），但“offer 只在真实离窗时发生”一条是静态证据**；实际 ON 日志的 39 个回放 UID、330 次非空命中采样与池事件（offer 50 = add 32 + reject 11 + replace 7）构成运行时侧证，两者结合可接受，但仍不外推到其他配置。
- 运行配置：`slam_cfg.json` 两臂各 257 键，仅 15 处不同，全部为 run id、输出路径与候选开关（`history_replay_enabled/ log`）；`recent_sampling_window=12`、`sample_recent_prob=0.8`、`window_size=32`、`provider_new_frame_priority_n=1`、`history_replay_every=0`、`mixed_batch=False` 两臂相同。OFF − 旧 B1 的 20 处差异全部是 run/输出路径，加上 7 个本轮新增开关的默认值（`history_replay_*` 4 项、`train_underbudget_*` 3 项），无其他语义键变化。
- 恢复命令：用 `source/baseline/` + `source/revisions/revision1.patch` 在独立临时目录重建，得到 `train_slam.py` = `181aeca2…`、`scene/__init__.py` = `7d8040c9…`，与 `source/candidate/revision1/` 完全一致；补丁仅含本轮 3 个生产文件 + 5 个任务脚本 + 报告，不触碰用户既有 dirty 改动。`task.diff == task.patch`（`6c4fc82b…`），`SHA256SUMS.txt` 716/716 从仓库根校验通过。

### 2.7 服务、更新机会与资源

- W：OFF 154.590828 s / ON 154.625189 s；W 内有效完成 2,028 / 1,972，有效 iter/s 13.1185 / 12.7534。
- 每帧有效更新（分母各臂 82 个 accepted train，0 更新帧保留）：OFF min 6 / p10 10 / median 22 / mean 25.695 / ≥20 共 50；ON min 4 / p10 5.1 / median 16 / mean 25.024 / ≥20 共 31（p10 按原报告线性分位口径，不换估计器）。
- 首更 ≤1 s：W 内 79/79，全程 82/82，两臂相同；未首更者未从分母删除。
- 105–140 s 的同一 19 个源身份：OFF mean 10.421 / median 10 → ON mean 6.316 / median 6，共同子集 Δ mean −4.105。末段 98 细分：`[105,115)` +0.743911、`[115,125)` −0.108858、`[125,140)` +0.102565。
- 终点 GS：OFF 165,781 / iter 2,123；ON 135,096 / iter 2,067。

上述复算一致。**解释限缩**：更新机会向回放转移是观测事实；尾 43 质量 +0.103 dB / +0.0117 SSIM 在门内，未检出超门下降，但不能写成“未造成质量损失”或“等效”。ON 终点点数低于 OFF、W 吞吐略低，因此“点数扩张抹平收益”在本轮不获支持；吞吐差不能与池维护、调度、拓扑或可见性分离，两跑不支持点数/速度的唯一因果。

## 3 未决项（证据不足，不写通过）

1. **runner 无逐臂哈希。** `scripts/gs_b5_runner.py` 未纳入任何 SHA 清单，未在执行时记录 per-arm hash。其本地 mtime 为 06:04:10，处于 OFF 结束（本地约 06:03:50）与 ON 开始（本地约 06:04:49）之间；对应记录的 UTC 为 14:03:50Z 与 14:04:49Z。**mtime 只能说明该文件在此区间被写过；它既不能证明具体字节或行发生了何种变化，也不能证明两臂使用同一 runner 字节（没有逐臂快照）。** 影响限缩：runner 只决定 argv/环境/attempt 目录，训练语义在已归档候选源码中，且两臂实际 argv（`commands/actual_*.txt`）与落盘 `slam_cfg.json` 已核对一致，故主读数不受影响。
2. **OFF 导入闭包不能回溯证明。** OFF 的 `import_resolution` 首次探针在 ROOT cwd 记录到 `ROOT/scene`；`postrun_import_resolution.json` 为事后以 candidate cwd 重跑，且当前 ROOT 三文件与 candidate 同哈希。这是**当前状态**的一致性，不能反推历史进程的完整导入闭包。可接受限缩：OFF 实际执行脚本路径为 candidate 副本，且 OFF 路径无回放代码被执行（日志 0 条 `[B5]`、无池/日志/summary），与导入自哪份同字节副本无关。
3. **未测项**：ATE、前端 p95 延迟、真实地图覆盖均未测量；`K=32` 只是候选池上限，不证明总内存有界，也不证明无上限历史已被消除；两臂独立从零开始，关闭开关不能撤销 ON 已造成的模型/优化器变化，不能把“关闭开关后继续训练 ON checkpoint”当基线。
4. **单次重复**：2s 是单次重复的经验门，不是 σ、置信区间或显著性检验；门内不证明等效、非劣或没有退化。
5. **回放覆盖**：实际回放 15.97%，39 个唯一 UID，top1 38/330（11.5%）、top5 35.2%、265/330 来自 `[0,35)`、`[105,140)` 为 0；因此 G1（代表性偏差）不被支持也不被排除，阴性/弱阳性结果不能证明“充分回放也无效”。

## 4 启动次数与流程偏离

| 目录 | 类型 | 结果 |
|---|---|---|
| `runs/OFF/attempts/attempt_20261102T135802Z` | 训练前失败 | 未 source `/opt/ros/noetic/setup.bash`，`roscore` 退出（`Resource not found: roslaunch`）；publisher/train 未启动；0 优化步 |
| `runs/OFF/attempts/attempt_20261102T135859Z_retry1` | 训练前失败 | Coder runner 在 `_start_task_master` 前快照 `env`，train child 继承 `localhost:11311`，`rospy.init_node` 失败；另有 monitor `writer.flush()` 缺陷；0 优化步 |
| `runs/ON/attempts/attempt_20261102T135806Z` | **仅 prepare** | 只有 `commands.json`/`prepare.json`/`actual_commands.txt`，无 `train.log`、无 `run_result.json`、无 checkpoint；不计为启动 |
| `runs/OFF/attempts/attempt_20261102T140057Z_off` | 有效 OFF | 2,123 iter，165,781 GS，handshake 11,190/11,190 |
| `runs/ON/attempts/attempt_20261102T140446Z_on` | 有效 ON | 2,067 iter，135,096 GS，handshake 11,190/11,190 |

判定：训练前失败 **2 次**，按“全任务最多一次明确训练前或基础设施故障重试”的字面额度，**多出 1 次训练前启动**。失败记录完整保留、未删除、未改称 prepare。**第 2 次失败属 Coder runner 代码缺陷，不属“基础设施故障”，不能借用那次重试额度**；即使两臂均 0 优化步，也不能因此豁免。

读数可信性与此分开评价：两次失败均未产生 optimizer step、checkpoint 或评测，有效 OFF/ON 各 1 次，且**结果产生后没有新增任何训练或重跑**，不存在“结果差补跑”。因此流程偏离登记为合规缺陷，不构成对质量读数的否决。

## 5 集中最小返修清单（交 Coder，一次完成，不新增 GPU、不改算法）

1. 报告 §6.2 “非空池命中比例 330/330 = 1.0”改称“**非空命中后的采样成功率**（`sample_calls=330`、`sample_empty=0`）”，并补正确口径 `P(hit|池非空)=330/1175=0.2809`、全程 `P(hit)=596/2067=0.2883`、空池命中 266/892。
2. 报告 §1 与 `progress.md` 的“主比较四项均在门内”：明确 **fixed40 PSNR 是超过正向门**（+1.043891 > 0.446203），不是“仅在门内”；其余三项“未低于负门”。
3. 报告 §5.4 “其余旧参照均在门内”：ON−旧 B1 的 fixed40 PSNR +0.759835 同样**超过正向门**，需单列说明该条不构成“在门内”。
4. 在报告 §4/§8 与 `paper_evidence.md` §19 补记：(a) runner 无逐臂哈希、mtime 处于两臂之间，故无法证明两臂 runner 字节一致，但 argv 与 `slam_cfg` 已核对；(b) OFF 导入探针为事后重跑，只能限缩为“执行脚本为 candidate 副本且 OFF 路径未执行回放代码”；(c) 两次训练前失败中第 2 次为 Coder runner 代码缺陷、不属基础设施额度，且全任务因此多 1 次启动。

以上为文案/派生统计/证据限缩，**不涉及算法或实现缺陷，不追加实验，不要求源码重构**。Coder 报告、`paper_evidence.md` 由 Coder 按 Planner 口径修改；本审查不改这些文件。

## 6 可接受的窄结论

在 M3DGR `Dynamic01` 前 140 s、单 seed、单次重复、固定墙钟预算、B1 配置下：

> 在线 32 代表视角回放候选（K=32、p=0.3、独立 p seed0/u seed1）相对本轮 OFF，fixed40 PSNR 超出预注册正向门、SSIM 未破负门，末段 98 与尾 43 未检出超门下降。由于本轮 OFF 自身相对旧 B1 的 fixed40 SSIM 漂移亦超同一门，只能登记为 **“本轮主比较支持，跨重复稳健性未定”**，不能无条件推广为“通过”或“在线方法有效”。门内只表示未检出超过经验门的差异。

不得由本轮支持：在线复现离线约 1.1 dB 增益、代表视角覆盖充分、总内存有界、接近 30 FPS、遗忘已消除、H6 或阶段 7/8 解锁、以及把 K 与 H 的既有差异称作等效。

## 7 建议下一步

按 §5 完成一次集中文档返修后，本轮即可关闭；质量结论保持 §6 的限缩表述。后续是否调整 p/K、代表性度量或跨重复稳健性，由 Planner 拟新计划并等待用户审批，不由本审查激活。

## 8 同会话定点关闭（2026-11-02，只读 CPU）

Coder 已完成 §5 四项返修，本轮只做定点关闭：未重审实现，未读源码，未重算原实验，未使用 CUDA/ROS/bag，未重新封 Coder 包。

### 8.1 复核的 hash（本次实测）

| 产物 | SHA-256 |
|---|---|
| `docs/stage6/gs_budget_b5_report.md` | `e9a23b60…57b80fb7` |
| `docs/paper_evidence.md` | `115a3764…79d2428e` |
| `task.diff` = `task.patch` | `296ef046…00bb05b`（`cmp` 相同） |
| `SHA256SUMS.txt` | `54f88a16…eb2055f94`（736 行） |
| `analysis/b5_analysis.json` | `c87f1d8e…57f962e6acd` |

均与 Coder 报告值一致。

### 8.2 原数据未改

`analysis/original_data_integrity.json`：`checked=674`、`changed=[]`、`missing=[]`、`ok=true`。另 4 个 `untouched_derived` 均 `matches_pre_fix=true`：`service_OFF.json` `d5168269…`、`service_ON.json` `46aa148e…`、`cpu_check.json` `6aa6081f…`、`integrity_checks.json` `7492b760…`，与改前一致。因此返修只触及文档与派生分析，run/input/source 未动。

### 8.3 四项返修关闭情况

1. **命中率口径** — 关闭。报告 §6.2 已把“330/330”改标为“非空命中后的采样成功率（`sample_calls=330`、`sample_empty=0`）”，并补齐全程 `P(hit|池非空)=330/1,175=0.280851`、`P(hit)=596/2,067=0.288341`、`P(hit|池空)=266/892=0.298206`；W 口径 `330/1,175`、`580/1,986`、`250/811` 齐全。`b5_analysis.json` 的 `nonempty_hit_ratio` 已由旧值 1.0 改为 0.28085106382978725，并新增 `nonempty_hit_ratio_definition` 与 `nonempty_hit_sampling_success` 两个字段把两个概念分开。`progress.md`、`paper_evidence.md` §19 同步。
2. **“主比较四项均在门内”** — 关闭。报告 §5.2 现写明 fixed40 `PSNR 与 SSIM 均超正向门`（+1.043891 > 0.446203、+0.031606 > 0.010494），末段 98 两指标未破负门；`progress.md` 同步。
3. **“其余旧参照均在门内”** — 关闭。报告 §5.4 现完整分类：ON−B1 fixed40 双指标超正门、ON−R1 fixed40 双指标超正门、OFF−B1 fixed40 SSIM 超负门，余项与所有末段/尾 43 在门内；并明确旧参照不作主比较依据。
4. **runner/导入/启动限缩** — 关闭。报告 §4 与 §8 新增：runner 无逐臂 hash，mtime 2026-11-02 14:04:10 UTC 落于 OFF 结束 14:03:52 与 ON 开始 14:04:49 之间，仅供线索、不能证明具体字节或行，`source/runner_postrun/` 明确为 postrun 快照不冒充历史运行版；OFF 首次导入探针用 ROOT cwd，事后 candidate 探针不反推历史闭包；启动 4 次（2 失败 + 有效 OFF + ON），第 2 次失败为 Coder runner 代码缺陷、非基础设施，0 步不豁免，多 1 次启动。`RECOVERY.md` 与 `analysis/script_versions.json` 亦标明 postfix 版与 `run_version` 分开，当前脚本 hash 不得用于反推历史运行字节。`paper_evidence.md` §19 同步上述限缩。

### 8.4 本轮自身笔误更正

- §2.5 空池 draw 由 896 更正为 **892**（892 + 1,175 = 2,067）。
- §2.6“30 次非空命中采样”更正为 **330 次**。
- §2.7 ON p10 按原报告线性分位口径写 **5.1**，不换成 5。
- §3 未决项 1 的 mtime 表述改为“只能说明该区间被写过，不能证明具体字节/行变化”，不再含“已改动过”的断言。

### 8.5 关闭裁定

**四项返修全部定点关闭，无残余返修项。** 原数值、算法、门、追溯限缩与 §6 窄结论均不变。报告、`paper_evidence.md` §19 中“待定点关闭 / 待审查”一类状态字样，Coder 可按本次裁定机械同步为已关闭，无需再开一轮审查。唯一保留的边界：`review.md` 旧第 3 行“最新审查见 GS-B4”属历史导语，本轮已在其上方插入 GS-B5 摘要与链接，不作为残余返修。
