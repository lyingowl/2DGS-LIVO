# GS-B10 独立审查（Claude Code Haiku 5.5，只读 CPU）

- 范围：`plan.md` §12.8.59/§12.7、`docs/stage6/gs_host_b10_report.md`、两 ON 原始 attempt、
  B8 OFF 复用引用、`scripts/gs_b10_runner.py`、`scripts/gs_b10_analyze.py`、端点 `per_image.csv`。
- 四项：① 数值复算 ② OFF 同源复用 ③ 数据泄漏 ④ 分母/预算诊断。
- 复算证据：`output/s6/gs_host_b10/review/b10_recompute.json`（从原始 `r4/events.jsonl`、
  `per_image.csv`、`prune_log.csv`、`pair_live.jsonl` 独立流式重算，未取值于 `b10_analysis.json`）。
- 未跑 GPU/训练/渲染、未新增 profile/hash、未改 plan/源码/原始数据/paper_evidence/B8·B9 报告，
  未 Git、未派代理、未启动 B11。
- B8 训练源码/公式/单测与 B9 审查时一致（11 个 `runtime_source_sha` 文件哈希与 B8/B9 全同），
  按委托直接引用，不重审。

## 0. 结论（先给裁定）

| 项 | 裁定 |
|---|---|
| 速度（逐 seed ≥35%） | **通过**（+49.79% / +49.76%） |
| 规模（120,000–180,000） | **通过**（160,460 / 161,930） |
| 质量（四项 Δ ≥ −2s 门，逐 seed） | **未通过**：seed0 四项门内；seed1 fixed40 SSIM −0.016456 超 −0.010494 |
| 三类逐 seed 全过 | **不成立** → 不登记高速工作基线、不改 B1、不启动 B11/P1 |
| 四项审查本身 | ①通过 ②通过 ③通过 ④通过（附两处需澄清） |

- 数值复算：8 个质量 Δ、速度分子分母、W 秒数、规模、维护事件、失败账**逐项复现**，无一项与报告不符。
- OFF 复用：11 文件哈希 + 运行后 `slam_cfg.json` 全量比对 + 文件 mtime 三路一致，OFF 未被改写/重跑。
- 泄漏：事件级 `occurrence_id → rgb_received.source_time → pair_live` 图像 md5 join，
  fixed40∩accept_train=0（两 seed、ON 与 OFF 皆然），末段98∩accept_train=3 是冻结设计。
- 分母：两 ON accept_train=82、W 内 79、0 更新帧 0，独立性由 `step_token` 唯一性保证。

**报告结论方向正确，但 §1.7 / §9 的维护语义必须收窄**（见 §5），否则会被读成"已实测 4800 反事实"。

## 1. 数值复算（通过）

### 1.1 速度（唯一 `step_token` + finite_loss + effective_gradient + GPU 完成，W=ready+5s→min(deadline,run_end,measurement_stop)）

| seed | 臂 | W 分子 | W 秒 | iter/s | 复算源 |
|---|---|---:|---:|---:|---|
| 0 | ON | 2928 | 154.609905 | 18.937985 | 原始 events.jsonl |
| 0 | OFF | 1954 | 154.551930 | 12.643000 | 原始 events.jsonl |
| 1 | ON | 2917 | 154.623801 | 18.865142 | 原始 events.jsonl |
| 1 | OFF | 1948 | 154.643823 | 12.596688 | 原始 events.jsonl |

- 相对增益 **+49.790%**（seed0）/ **+49.763%**（seed1），≥35% 门，判定与报告一致。
- 两 ON `window_complete=false`，`finish_ns` 等于 `measurement_stop` 而非 deadline，
  与我独立取到的 `min(...)` 完全一致；未外推成 160 s。
- ON `optimizer_completed` 3017/3009，`step_token` 无重复、无 invalid 行（finite+effective+GPU 三者齐备），
  与 `common_total` 相等；light 模式 `parameter_change_verified=false`，**不证明 byte 参数变化**，报告已限定。
- OFF 三层计数复核：W 内 credited 1954/1948、全程 credited（`changed=True`）2033/2028、
  receipt 总 2048/2043（+15 次 `no_parameter_change`，其 `effective_gradient=false`，全部落在 W 内）。
  报告 §5 把三层分开陈述，未混算，正确。

### 1.2 质量（逐图配对，`image_md5 + source_time`）

| seed | 集合 | ON | OFF | Δ | 门 | 判定 |
|---|---|---|---:|---:|---:|---|
| 0 | fixed40 PSNR | 16.218528 | 16.245966 | −0.027438 | 0.446203 | 门内 |
| 0 | fixed40 SSIM | 0.555584 | 0.563871 | −0.008286 | 0.010494 | 门内 |
| 0 | 末段98 PSNR | 16.285633 | 15.891261 | +0.394371 | 1.358365 | 门内 |
| 0 | 末段98 SSIM | 0.541600 | 0.537960 | +0.003640 | 0.041235 | 门内 |
| 1 | fixed40 PSNR | 16.141977 | 16.427115 | −0.285138 | 0.446203 | 门内 |
| 1 | fixed40 SSIM | 0.549034 | 0.565490 | **−0.016456** | 0.010494 | **超负门** |
| 1 | 末段98 PSNR | 16.171176 | 15.825338 | +0.345839 | 1.358365 | 门内 |
| 1 | 末段98 SSIM | 0.540939 | 0.536523 | +0.004415 | 0.041235 | 门内 |

- 8 项逐位复现；40/98 配对完整（missing=0），40 与 98 身份集合互斥（md5 层面亦为 0 交叠）。
- 无指标超正门 → 不登记质量收益，报告正确。
- 尾43 诊断：seed0 +0.162535 / −0.001410；seed1 −0.004150 / −0.003733，均在 0.698864/0.033281 内，
  与报告 §7 一致。
- B10−B9 跨轮参照复现：seed0 +0.154439/+0.007843/+0.899136/+0.019940，
  seed1 +0.663157/+0.028876/+1.221322/+0.041695；B9 绝对值亦与 B9 报告一致。**仅参照，不作门**。

### 1.3 规模与维护

| seed | 终点 n | 终点 iter | 距 4800 | densify | reset | size-prune |
|---|---:|---:|---:|---|---|---|
| 0 | 160,460 | 3033 | 1767 | 15 次（640…2880） | **无** | **无** |
| 1 | 161,930 | 3025 | 1775 | 15 次（640…2880） | **无** | **无** |

- `prune_log.csv` 仅 15 行 `densify_and_prune`，无 `opacity_reset` 行，无 `size_threshold=20` 行；
  2880 行 `n_prune_world=0`、`size_threshold` 为空。终点 checkpoint 的 `n_gaussians` 由评测脚本从
  `.pth` 实际 `get_xyz.shape[0]` 读出（`scripts/gs_b1_eval_render.py:242`），非自报常数。
- 峰值单列无误：seed0 `prune_log n_after` 203,922 @2880、`fps_log points` 180,849 @2864；
  seed1 203,488 @2880 / 181,948 @2855。**未以峰值替代终点门**，报告 §6 处理正确。
- clone/split/prune_union：109,285/213,296/108,817 与 110,003/214,930/109,361，与报告 §9 一致；
  merge 3 行 removed 106,891 / 104,928、appended 44,072 / 43,591 一致。

### 1.4 失败账

- 磁盘上每 seed 只有一个 attempt 目录；`run_result_pre_opt_fail1.json` 为 `train_failed`、
  `train_rc=2`、`publisher_rc=-15`，时间为 02:52:47–02:52:50Z（3 s），`train_pre_opt_fail1.log`
  末行 `train_slam.py: error: unrecognized arguments: 3000` —— argparse 阶段退出，**未进入优化循环**。
- 与正式臂 `started_utc 02:53:44Z` 不重叠。符合"优化前失败 1 次、已优化失败 0、无重跑已优化臂"
  的允许口径，不判流程不合规。

## 2. OFF 同源复用（通过）

- **哈希层**：两 seed 的 `runtime_source_sha.json` 11 个文件逐一相同（B10 vs B8、B10 vs B9），
  `repo_root` 均为 `output/s6/gs_host_b8/source/repo`，`import_resolution` 三模块均解析到冻结副本；
  B10 seed0 与 seed1 之间亦相同。未新增冻结/重哈希，与"不生成新 hash"审批一致。
- **配置层**：运行后 `slam_cfg.json`（261 键）全量比对，非路径差异**恰为 6 项**：
  `b8_unlock_lockfree_r4`、`b8_light_r4_audit`、`lockfree_dedup`、`densification_interval 100→160`、
  `opacity_reset_interval 3000→4800`、`size_prune_from_iter 3000→4800`。
  报告的"完整非路径 diff = 两 B8 开关 + lockfree + interval + reset/size"**核实成立**，无遗漏项。
  其余 14 个差异键全为 `model_path`/`tmr_*`/`pair_live_*`/`frame_*_run_id`/`bag_provenance_file`，
  可解释为运行路径。
- **接线层**：正式 argv 中 `--opacity_reset_interval 4800`、`--size_prune_from_iter 4800`、
  `--densification_interval 160` 各出现 1 次；`--opacity_reset_value 0.1`；`--slam_densify_defaults`
  与 profile/defer/history_replay 均不在 argv。冻结源码使用点为
  `iteration > int(slam_args.size_prune_from_iter)`（`train_slam.py:5555`）与
  `iteration % opt.opacity_reset_interval == 0`（`:5584`），全文无对两键的后置赋值。
- **证据层**：B8 OFF 的 `per_image.csv`/`run_result.json` mtime 为 2026-11-03 05:08–05:15，
  早于 B10（11-03 18:53 起）且跨轮 `attempt` 路径与 `b8_analysis.json` 完全一致 → 未重跑未改写。
- **限定（须保留）**：OFF 与 ON 相隔约 23 h，主机热/负载未受控；跨轮差值不能全部归于配置，
  报告 §2 已声明。B10−B9 同理。

## 3. 数据泄漏（通过）

事件级 join（先 `occurrence_id → rgb_received.source_time`，再经 `pair_live.jsonl`
`source.candidate_records` 取该 source_time 的 `image_md5`，最后与冻结清单
`image_md5 + source_time` 比对），两 ON 与两 OFF 四臂结果**完全一致**：

| 臂 | accept_train n | ∩ fixed40 | ∩ 末段98 | accept_test n | ∩ fixed40 | ∩ 末段98 | 未解析 |
|---|---:|---:|---:|---:|---:|---:|---:|
| ON s0 | 82 | **0** | 3 | 236 | 25 | 0 | 0 |
| ON s1 | 82 | **0** | 3 | 236 | 25 | 0 | 0 |
| OFF s0/s1 | 82 | **0** | 3 | 236 | 25 | 0 | 0 |

- 关键点：`run_accepted=True` 计数为 28（25 个 `accept_test` + 3 个 `accept_train`），
  **不等于训练参与**。本轮按真实 stage 与图像来源身份核对，未按布尔字段推断——`accept_test`
  的 25 帧是评测准入，不是优化帧。
- 末段98∩train=3 是 §12.7 冻结的"固定 train 参考集"设计，不是本轮引入的泄漏；
  固定40 与 98 在两个层级（md5 与 md5+source_time）均零交叠。
- 清单与逐图 CSV 逐条一致，未按 ON 效果重选身份；度量公式（clamp[0,1] → RGB 全元素 MSE → PSNR、
  SSIM 沿既有实现）未改动。

## 4. 分母/预算诊断（通过，附澄清）

| 指标 | seed0 ON | seed1 ON | seed0 OFF | seed1 OFF |
|---|---:|---:|---:|---:|
| accept_train（分母） | 82 | 82 | 82 | 82 |
| W 内接纳 | 79 | 79 | 79 | 79 |
| 全程 min/median/mean/max | 11/35/36.793/127 | 11/34/36.695/129 | 5/21/24.793/110 | 5/20.5/24.732/111 |
| W 内 min/median/mean/max | 11/34/34.253/75 | 11/34/34.114/75 | — | — |
| 末段[105,140) 帧数 / min/median/mean/max | 19 / 11/19/19.526/28 | 19 / 11/19/19.526/28 | 19 / 5/8/8.368/13 | 19 / 5/8/8.263/12 |
| 0 更新帧 | 0 | 0 | 0 | 0 |
| 源进度覆盖 | 0.704–138.831 s | 同 | 同 | 同 |

- 全部与报告 §8 逐位一致。**末段分母是实际接纳的 19 帧，不是固定 98 集合**；
  fixed98 是质量参考集，98 帧的每帧更新数没有、也不该被当作预算分母。
  报告未把"全体均值 36.8"推给末段每帧，措辞正确；此处保留澄清即可。
- 逐帧结构值得登记（只作描述，不作因果）：seed0 末段由 28 降到 11、seed1 由 28 降到 11，
  与源进度末端衰减一致；OFF 末段更低（中位 8）。这为 p=0.3 回放提供"样本层面有更新余量"的描述，
  **不能当作回放收益**，报告 §8 已如此限定。
- 独立性与完成证据：3017/3009 个 `step_token` 唯一、无重复；分子仅计
  `completion_evidence=cuda_event_synchronize` 且 `finite_loss`/`effective_gradient` 为真者，
  未用 tqdm/循环次数/全程计数除以 W 冒充吞吐。

## 5. 报告必须收窄的语义（不阻断裁定，但必须改）

1. **§1.7 与 §9 的"未到 3000 reset"必须改写为 raw 步语义。**
   两 ON 终点 raw iteration 已是 **3033 / 3025，均已超过 3000**；没有发生 opacity reset 的原因是
   `opacity_reset_interval=4800`，**不是**"raw 步没走到 3000"。当前 §1.7 写"两 ON 均未到 3000 reset /
   3040 size prune"，若被读成"raw iteration 未到 3000"即为事实错误。
2. **"尚未到 3040"不等于"已实测 size-prune 反事实"。**
   终点 3033/3025 距 3040 仅 7/15 步，但配置已改为 4800，本轮**没有**、也**不能**
   观测 3040 处是否会发生尺寸剪枝。可说的只有"本轮该节点未触发"，
   不可说"已验证 3040 的尺寸剪枝不发生/无影响"。B9 的 3040 实际事件
   （opacity 46,294 / world 30,936 / union 67,847、n_after 126,889）只能作对照，
   不能线性回推本轮规模。
3. **"无维护"只能指两处定时节点，不能扩为"无剪枝/长期无需维护"。**
   15 次 densify 内的常规 opacity 低值剪枝照常发生（seed0 5,607–12,566、seed1 5,648–12,321，
   末期 2,240/2,400/2,560/2,720/2,880 各约 6,600–9,100），merge 3 次 removed 十万量级。
   报告 §9 已写"不等于禁用所有剪枝"，建议把该限定移至 §1.7 结论旁，避免只读结论者误判。
4. **4800 是否"可永久移除"无证据。**
   本轮从未跨 4800（距 1767/1775 步），故不能外推"该节点可删除"或"长期无需维护"；
   报告 §12 已列，保留即可。
5. **B10−B9 的 +0.154/+0.663 dB 类差值不可归因于维护延后。**
   两轮相隔约 1 h、跨轮环境未受控；且 B9 终点 135,519/124,358 与本轮 160,460/161,930
   相差 2.5–3.8 万点，拓扑轨迹本身不同。报告 §7 已标"仅参照"，建议在 §1 机制边界处
   同句声明"不得把 B10−B9 改善归因维护更改"。
6. **light 口径不证明 byte 参数变化。**
   ON 为 `audit_mode=light`、`parameter_change_verified=false`、`changed=None`；
   速度分子是"有真实 optimizer 调用 + GPU 同步完成"，不是"参数确实被改写"。
   报告 §5 已限定；§0 表中建议补一句，避免与 OFF 的 strict byte 计数并列时被误读为同级证据。
7. **`window_complete=false` 的等式须写明。**
   155 s 未达（finish=measurement_stop），W 约 154.61–154.62 s；分子分母同一 W，率仍可比，
   但不得外推 160 s 或与完整窗口臂混用。

## 6. 未核实 / 无证据（不预设通过）

- **质量退化根因未定位**：seed1 fixed40 SSIM 超负门的具体来源（拓扑/点数、densify 间隔、
  lockfree、维护延后）本轮无分离证据；联合干预不分离单项因果，报告 §1.6 已声明。
- **4800 实际事件未观测**：本任务终点 3025–3033，`reset_iters=[]`、`size_prune_iters=[]`。
- **逐步 byte 变化未验证**（light 审计），无严格 ON/OFF 同级参数摘要。
- **主机热/负载等价性未核对**（跨轮），35% 超额的归因区间未定。
- **B10−B9 端点点数差与质量差的关联**未做（本轮零剖析，符合"不加新测试矩阵"）。
- 未对 OFF 做事件回放或重算其端点渲染；OFF 数值以 B8 已审证据为准（本轮已核引用一致）。

## 7. 交付判定

- 四项审查：**①数值复算通过 ②OFF 同源复用通过 ③数据泄漏通过 ④分母/预算通过**。
- 任务结论：**速度、规模通过；质量 seed1 未过；三类逐 seed 全过不成立**。
  因此**不登记"双开+间隔160+reset/size 4800"为高速工作基线，B1 与生产默认不变，
  不启动 B11（K32/p=0.3），不激活 P1**。
- 报告语义按 §5 收窄后方可入库为阶段记录；收窄不改任何数值与门。
