# GS-B11 独立审查（Haiku）：四项固定审查

被审对象：`docs/stage6/gs_host_b11_report.md`、`output/s6/gs_host_b11/`（2 次 ON）。
审查方式：仅 CPU 复算；从 `r4/events.jsonl`、`history_replay_log.csv`、`pair_live.jsonl`、
`model/` 日志、`endpoint_eval/per_image.csv`、`terminal_checkpoint/*.pth`（CPU 读元数据）、
`actual_commands.txt`、`runtime_source_sha.json` 重新计算；未使用 GPU、未训练/渲染/剖析/扫参，
未重跑任何臂，未修改 plan/report/生产代码/旧证据，未做 git 操作。
复算脚本与结果（新增，仅本目录）：

- `output/s6/gs_host_b11/review/recompute_b11.py` → `recompute_b11.json`（速度/质量/逐图差/身份/配置/门）
- `output/s6/gs_host_b11/review/recompute_budget.py` → `recompute_b11_budget.json`（W/cohort/末段分母、维护计数）
- `output/s6/gs_host_b11/review/b11_review_verdict.json`（四项裁定与分子分母汇总）

---

## 0. 四项裁定

| # | 项目 | 裁定 | 是否阻断晋级 |
|---|---|---|---|
| 1 | 数值复算 | **通过**（报告全部读数可逐位复现；发现 1 处文档错误，非数值错误） | 否 |
| 2 | OFF 等价 / 历史对照复用 | **通过**（11 文件同源、argv 差异仅授权项、OFF/B10 未重跑且为独立起点） | 否 |
| 3 | 数据泄漏 | **通过**（fixed40∩train=0；回放 ⊆ 已离窗 train，0 test/0 未来/0 在窗） | 否 |
| 4 | 分母检查 | **通过**（W/全程/cohort/末段分母与归属均可复算；含一处对两臂对称的口径说明） | 否 |

**结论**：B11 在两 seed 上满足用户新晋级规则——速度相对 B8 OFF 为 **+50.530% / +50.437%**（≥35%），
fixed40 PSNR **+0.316712 / +0.975696**、末段98 PSNR **−0.307766 / +0.298224**，均不超负门
（−0.446203 / −1.358365）。四项中无硬阻断。报告存在 2 处必须勘误的表述（§1.7、§8 “同轮”），
不影响实测数值与裁定。最终 B10/B11 择优属 Planner 权限，本审查不代裁；本轮不启动 B12，
审查结果不外推为 30FPS 或系统实时性结论。

---

## 1. 数值复算

### 1.1 速度（W 分子 = W 内唯一 `step_token`，且 finite_loss ∧ effective_gradient ∧
`completion_evidence=cuda_event_synchronize`；分母 = `t1−t0`，t0 = ready+5 s，t1 = min(deadline,
measurement_stop, run_end)）

| seed | B11 分子/分母 | B11 iter/s | B8 OFF 分子/分母 | OFF iter/s | 相对 OFF | 门 | 复算一致 |
|---|---:|---:|---:|---:|---:|---:|---|
| 0 | 2943 / 154.638006527 | 19.031544 | 1954 / 154.551930 | 12.643000 | **+50.5303%** | 35% | 是 |
| 1 | 2930 / 154.616867673 | 18.950067 | 1948 / 154.643823 | 12.596688 | **+50.4369%** | 35% | 是 |

- 唯一 token 数 = 完成事件数（duplicate token 0，缺 finite/梯度 0）：3034/3019 全程，2943/2930 在 W。
- B11−B10 速度差复算 **+0.49403% / +0.45017%**，与报告 “+0.494%/+0.450%” 一致。
- `window_complete=false`、`finish=measurement_stop`；W≈154.62–154.64 s，**不外推 160 s**，报告已如此限定。
- 敏感性（不改口径、仅作分母稳健性）：若把分子换成 “W 内 `optimizer_step_verified`” 而非 completed，
  B11 = 19.1350/19.0471、B8 OFF = 12.7401/12.6937，增益 **+50.19% / +50.05%**，仍过 35% 门。
  该替换不是新验收口径，只说明晋级判定不依赖某一侧计数细节。

### 1.2 质量（逐图 clamp[0,1] → RGB 全元素 MSE → PSNR → 集合均值；SSIM 沿既有实现）

| seed | 集合 | B11 | B8 OFF | B11−B8 | 2s 门 | 判定 |
|---|---|---|---:|---:|---:|---|
| 0 | fixed40 PSNR | 16.562678 | 16.245966 | +0.316712 | 0.446203 | 负门内 |
| 0 | fixed40 SSIM | 0.567837 | 0.563871 | +0.003966 | 0.010494 | 门内 |
| 0 | 末段98 PSNR | 15.583496 | 15.891261 | −0.307766 | 1.358365 | 负门内 |
| 0 | 末段98 SSIM | 0.529122 | 0.537960 | −0.008839 | 0.041235 | 门内 |
| 1 | fixed40 PSNR | 17.402811 | 16.427115 | **+0.975696** | 0.446203 | 超正门 |
| 1 | fixed40 SSIM | 0.598354 | 0.565490 | **+0.032864** | 0.010494 | 超正门 |
| 1 | 末段98 PSNR | 16.123561 | 15.825338 | +0.298224 | 1.358365 | 门内 |
| 1 | 末段98 SSIM | 0.548842 | 0.536523 | +0.012318 | 0.041235 | 门内 |

- 直接从 `per_image.csv` 的 `sse_rgb/n_elements` 重算 PSNR，与 CSV `psnr` 列最大绝对差 **3.55e-15**；
  40/98 两集合均由冻结 manifest 身份完整复现（`fixed40==manifest` True，`last_train==manifest` True，缺失 0）。
- 逐图差独立重算（B11−B8）：s0 fixed40 21 升 19 降；s1 27 升 13 降 —— 与报告 “只有 seed1 fixed40
  PSNR/SSIM 超正门” 一致，不构成双集合突破。
- 尾43（98 的 [125,140) 子集）：s0 **+0.012212 / −0.002890**、s1 **+0.092115 / +0.010612**，与报告一致，
  诊断门 0.698864/0.033281 内。

### 1.3 B11−B10（增量参照，回放关）

| seed | fixed40 PSNR | fixed40 SSIM | 末段98 PSNR | 末段98 SSIM |
|---|---:|---:|---:|---:|
| 0 | +0.344150（门内） | **+0.012253（超正门）** | −0.702137（门内） | −0.012479（门内） |
| 1 | **+1.260833（超正门）** | **+0.049320（超正门）** | −0.047615（门内） | +0.007903（门内） |

绝对均值复算：B10 fixed40 = 16.218528/0.555584、16.141977/0.549034；末段98 = 16.285633/0.541600、
16.171176/0.540939。

### 1.4 规模、峰值、维护、显存

- 终点（CPU 读 checkpoint 元组）：seed0 `terminal_003051.pth` → **167,521**；seed1 `terminal_003035.pth` →
  **150,234**；均在 12–18 万。B8 OFF 146,643/145,375、B10 160,460/161,930 亦复算一致。
- 峰值：`prune_log n_after` max 187,962@2880、184,260@2880；`fps_log points` max 167,534@2874、
  165,153@2855。（`fps_log` 末行 167,474/150,213 与终点 checkpoint 的 167,521/150,234 相差 21–47 点，
  属采样时机差异，规模门以 checkpoint 为准，报告口径正确。）
- densify：16 次（640…3040）/15 次（640…2880）；clone 105,407/91,516、split 228,884/201,584、
  prune union 117,694/107,459；merge 3 次、removed 91,749/88,100、appended 38,730/37,576；
  `[EXTEND]` 2,095/2,094 次、added 117,817/115,345。**无 opacity reset、无 size/world prune**
  （3040 行 `size_threshold` 空、`n_prune_world=0`）——与报告 §11 逐项一致。
- 显存峰值 2,791/2,717 MiB（B10 2,696/2,683 → +95/+34 MiB），进程峰值 1,728/1,730 MiB。

### 1.5 文档错误（非硬阻断，需勘误）

1. **§1 第 7 项 “均在 2s 门内” 与其 §8 表自相矛盾。** 实际 B11−B10 八个单元中有 **3 个超正门**：
   s0 fixed40 SSIM +0.012253（>0.010494）、s1 fixed40 PSNR +1.260833（>0.446203）、
   s1 fixed40 SSIM +0.049320（>0.010494）。§8 表已正确标 “超正门（参考收益）”，§1 的概括句须改为
   “末段98 两项均在门内；fixed40 三项超正门、其余门内”，且按 plan §12.8.60 “超正门才记对应收益”
   逐项记录，不能写成 “所有差值均在门内”。
2. **§8 “同冻结源、仅回放开关不同的同轮参照” 用词错误。** B10 ON 为 2026-11-04T02:53–02:59Z、
   B11 ON 为 06:02–06:08Z，是**跨轮、先后运行、非交错**，与 §2 “均为跨轮” 自相矛盾；且该句后半句
   “两臂仍是先后运行” 已自证非同一轮。应统一为 “跨轮增量参照”。
3. §1 第 6 项 “旧 B10 严格四指标参考：本轮两 seed 也都在旧规则下通过” 复算成立（B11−B8 四指标
   无一超负门），且报告未回溯改写 B10 历史裁定，表述正确；仅需注意旧规则还含速度≥35% 与规模项，
   均已满足，无需改字。

以上三项中第 1、2 项属**文档错误**；无任何一项由实测数值错误引起，不构成晋级硬阻断。

---

## 2. OFF 等价 / 历史对照复用

- **同源**：B11/B10/B8 OFF 四臂 `runtime_source_sha.json` 的 11 个文件哈希完全相同
  （`source_hash_equal_vs_off=True`、`source_hash_equal_vs_b10=True`），且 seed0/seed1 之间也相同。
  我另按记录哈希重算本地冻结副本 `output/s6/gs_host_b8/source/repo`：**11/11 匹配**，
  证明 “实际执行源” 就是该冻结副本（`actual_commands.txt` 中 `train_slam.py` 路径亦指向它）。
- **未重跑、独立起点**：B8 `pair{0,1}_off`、B10 `seed{0,1}_on`、B11 `seed{0,1}_on` 各只有 **1 个
  attempt 目录**，无第二次执行、无 checkpoint 继承（B11 argv 无 `--load/--resume/--start_from` 类键，
  仅有输出目录 `--tmr_terminal_checkpoint_dir`）。
- **实际 argv 差异（我按 `actual_commands.txt` 逐键对比，非引用报告）**：
  - B11 vs B10：仅 `--history_replay_{enabled,probability,capacity,log}` 与 run 路径/run_id 类键；
    其余 41 个键全同。
  - B11 vs B8 OFF：新增 `--b8_unlock_lockfree_r4`、`--b8_light_r4_audit`、`--lockfree_dedup`、
    `--densification_interval 160`、`--opacity_reset_interval 4800`、`--size_prune_from_iter 4800`
    （B8 中为默认 100/3000/3000 或未传）及上述四回放键与路径键。
  - 与报告 §2 声明的差异清单**完全一致，无未声明差异**。
- **生效 cfg 复核**（`model/slam_cfg.json`）：两 B11 臂 `history_replay_enabled=True`、
  `probability=0.3`、`capacity=32`、`every=0`、`densification_interval=160`、
  `opacity_reset_interval=4800`、`size_prune_from_iter=4800`、`opacity_reset_value=0.1`、
  `train_accept_min_interval_sec=1.4285714286`、`window_size=32`、exact=True、vectorized=False。
  不存在 “声明一个值、实跑另一个值”。
- **回放接线是既有键**：`train_slam.py` 中 `--history_replay_enabled` 仅在启用时构造
  `RepresentativeReplayPool(capacity=...)`，OFF 不分配池；`prepare.json.replay_check` 的 AST 声明
  （line 6909/6914/6917/6920，`store_true` 默认 False、float 默认 0.3、int 默认 32）与实际 argv 一致。
  **未新增训练开关**。
- **子流可验证**：`history_replay_log.csv` 的 `p_draw` 序列逐行等于 `random.Random(seed0).random()`、
  `u_draw` 等于 `random.Random(seed0+1).random()`（seed1 为 1/2），3051/3035 行全部匹配到 1e-15。
- **限定保留**：B8 OFF（11-03）、B10（11-04 02:53Z）、B11（11-04 06:02Z）非交错同轮；主机热状态与
  后台负载未受控，故速度超额与质量差不能全部归因于配置，机制未分离。报告已如此限定，我确认该限定必要。

---

## 3. 数据泄漏

事件级 join（键 `image_md5 + source_time`，不按布尔字段推断），两 seed 独立复算：

| 项 | seed0 | seed1 |
|---|---:|---:|
| 实际接纳 train 帧 | 82 | 82 |
| 接纳 test 帧 | 236 | 236 |
| fixed40 ∩ accept_train | **0** | **0** |
| fixed40 ∩ accept_test | 25 | 25 |
| 末段98 ∩ accept_train | **3 / 98** | **3 / 98** |
| 末段98 ∩ accept_test | 0 | 0 |
| fixed40 ∩ 末段98（manifest 层面） | 0 | 0 |
| 仅按 md5 的 fixed40 ∩ train | 0 | 0 |

- **25 是 accept_test，不进梯度**：判定用 `pair_live.jsonl` 的 `decision=accepted & split=test`，
  与 `endpoint_eval/per_image.csv` 的 `run_decision` 一致（test 帧只参与在线 test 评测渲染，不参与
  optimizer 调用）。**不以 `run_accepted` 当 train**。
- **末段98 的 3 帧属设计内固定 train 参考**（manifest `last_train` 本就含未准入帧，`decision_counts`：
  accepted 3 / low_motion 52 / rate_limit 43），报告 §12 已披露，不写作泛化集。
- **回放无泄漏**（我独立复算，不引用 analysis JSON 的 `replay_identity` 空/汇总字段）：
  - replay UID 集合 ⊆ accepted train（82）为 **True**；∩ accepted test = **0**；UID↔source_ts 一一匹配，错配 0。
  - 未来帧违规 **0**：按 “该 iteration 之前已接纳的 train UID 集合” 重建，573/607 条回放全部命中已出现帧。
  - 在窗违规 **0**：按 “该 iteration 前最近 32 个已接纳 train UID” 重建窗口，回放 UID 均不在窗内；
    日志 `in_provider_window` 亦全为 False（两套独立判据一致）。
  - 容量：`pool_size_at_draw` / `sample_pool_size` / `pool_size_after` 最大均为 **32**；
    全程唯一回放 UID **39**（替换后并集），非同时驻留，`capacity_violations=0`。
  - 采样规则：573/607 条 `sample_index == floor(u_draw × sample_pool_size)`，违规 **0**。
  - 来源时段：[0,35) 441/466、[35,70) 118/123、[70,105) 14/18、**[105,140) 0/0**（与报告一致）。
  - 池账自洽：前 32 次 offer 入池，其后 18 次 offer 中 11 次淘汰新帧（拒收）、7 次替换旧成员 → 与
    报告 “offers 50 / added 32 / evictions 18 / replaced 7 / rejected_new 11” 一致。
- **未按结果重选身份**：40/98 与冻结 manifest 完全一致（逐键比对 True），两 seed 相同，B8/B10 相同。
  接纳集合也独立一致：按 `image_md5` 比较，B11/B10/B8 的 82 train 与 236 test 身份**完全相同**，
  且 seed0 与 seed1 的 train 身份相同——说明回放开关没有改变准入，符合报告 “未因回放改变准入”。
  （注：`occurrence_id` 前缀为 run 级随机串，跨臂不同，join 必须用 `image_md5+source_time`，
  不能按 occurrence 串比较；报告 §12 的 join 键正确。）
- **需保留的限定（非泄漏）**：fixed40 帧与其最近 train 帧的时间差中位仅 0.292 s（min 0.020 s），
  末段98 中位 0.392 s；即同一 20 Hz 流内近邻帧，身份不重叠但场景近乎连续。该性质在 B8/B10/B11
  完全相同（接纳结果 82/236 逐 UID 一致），不偏向任一臂，也不改变 “不是泛化集” 的定位。

---

## 4. 分母检查

### 4.1 W 与全程

| 臂 | W 秒 | W 分子 | 全程唯一完成 | 接纳 train（分母） | W 内新接纳 |
|---|---:|---:|---:|---:|---:|
| B11 s0 | 154.638007 | 2943 | 3034 | 82 | 79 |
| B11 s1 | 154.616868 | 2930 | 3019 | 82 | 79 |
| B10 s0 | 154.609905 | 2928 | 3017 | 82 | 79 |
| B10 s1 | 154.623801 | 2917 | 3009 | 82 | 79 |
| B8 OFF s0 | 154.551930 | 1954 | 2033 | 82 | 79 |
| B8 OFF s1 | 154.643823 | 1948 | 2028 | 82 | 79 |

- 全程数只作事件总数，未除以 W 秒冒充吞吐，符合 §12.7。W 内与全程之差（91/89 等）来自 W 起点前的
  已接纳帧，未混入率。
- **B8 OFF 严格 byte 计数复算**：`optimizer_step_verified` 共 2048/2043，其中 `changed=True`
  **2033/2028**（全程）、W 内 **1954/1948**；`changed=False` 恰为 15/15，且与 “已 verified 但无
  `optimizer_completed`” 的 15 个 token 完全同一集合（迭代 600,700,…,2000，即 densify 边界）。
  报告 “2033/1954、2028/1948 = 总数/W 内” 的写法复算成立，且未与 light 混算。

### 4.2 每帧预算与末段

| 指标 | B11 s0 | B11 s1 | B10 s0 | B10 s1 |
|---|---:|---:|---:|---:|
| 全程 82 帧 mean/median/min/max | 37.000 / 26.5 / 9 / 179 | 36.817 / 25.5 / 9 / 181 | 36.793 / 35 / 11 / 127 | 36.695 / 34 / 11 / 129 |
| W 内 79 帧 cohort mean | 32.899 | 32.873 | 34.253 | 34.114 |
| 末段 19 帧 mean/median/min/max | 14.316 / 14 / 9 / 21 | 13.947 / 13 / 9 / 20 | 19.526 / 19 / 11 / 28 | 19.526 / 19 / 11 / 28 |
| 0 更新帧（全程/末段） | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

- **cohort 口径核实**：79 帧 cohort 的 32.899/32.873 **只有在按 “该帧 occurrence 在全程累计的
  common 更新” 计** 才能复现（我用全程 participant 归属统计，得到同一数值），说明报告 §10 的 cohort
  脚注准确：该列含该帧后来被回放产生的更新，**不是 W 时间窗内的秒均**，也不能当 W 分子。
- **末段 19 帧**：源进度区间 106.404–138.831 s，与 `[105,140)` 一致；末段无任何回放（0 次），
  其均值下降是 “原路径预算被早期回放替换” 的计数结果（−5.211/−5.579 次），报告未写成机制已证。
- **98 不是训练分母**：末段98 为固定 train 参考集 98 帧，实际训练分母只有 19 帧（末段）与 82 帧（全程）；
  报告明确分开，我确认无混用。
- **一处需记录的口径事实（对各臂对称，不影响比较）**：`optimizer_step_submitted` =
  `optimizer_sync_completed`，且比 `optimizer_completed` 多 **16 / 15 / 15 / 15 / 15 / 15**
  （B11 s0/s1、B10 s0/s1、B8 s0/s1）。差额逐臂恰为 densify 边界迭代：B11 为 640…3040 每 160 步
  （s0 含 3040 共 16 个，s1 到 2880 共 15 个），B10 为 640…2880（15），B8 OFF 为 600…2000 每 100 步
  （15）。这些步骤有提交与 GPU 同步、但无 `optimizer_completed`，因而**在每一臂都被同等排除**于
  W 分子；B8 OFF 上它们同时是 `changed=False` 的 15 个 token（同一集合），与 ON 臂的 “verified 但
  未 completed” 语义对应。按 verified 计入的敏感性增益为 +50.19%/+50.05%（见 §1.1），结论不变。
  报告未单独说明该排除，建议在 §5 或 §13 补一句，属披露完善而非分母错误。
- **历史有效更新归属**：回放产生的 569/604 次有效完成全部落在 W 内（`optimizer_completed` 时间戳
  ≤ t1），且均为单 participant、`cuda_event_synchronize` 完成；W 分母未因此被重复计（每 token 唯一）。
- **名义 p 与实际**：P(hit)=0.289086/0.296870，P(hit|池非空)=0.286930/0.304566，
  实际回放占全部 iter 18.78%/20.00%、占 W 有效更新 19.33%/20.61%——与 §9 表一致，未把名义 0.3 当实际。

---

## 5. 其他复核与证据缺口（不影响四项裁定）

- **执行完整性**：两 ON `status=ok`、`train_rc=0`、`publisher_rc=0`、handshake `11190/11190`
  （`phase_complete/released/published_total_matches` 全 True）；B11 目录各仅 1 个 attempt，无已优化重跑。
- **未声明差异**：无。B11 与 B10 的路径/run_id 键差异属运行目录，非配置。
- **证据缺口（据实登记，非阻断）**：
  1. light 口径下 `parameter_change_verified=false`、`changed=null`，**无逐步 byte 变化证据**；
     OFF 的严格 byte 计数不可与 ON 混算。
  2. `scripts/gs_b11_runner.py`（prepare 期薄入口）不在 `runtime_source_sha` 的 11 文件内，
     属准备期脚本；绑定证据是 `actual_commands.txt`/`commands.json` 记录的实际 argv，已逐键比对。
  3. 主机的热状态/负载无仪表记录，跨轮（B8 11-03、B10 11-04 02:53Z、B11 06:02Z）不可完全对等；
     B11 显存较 B10 高 95/34 MiB。
  4. fixed40 收益、末段98 差值的**机制**未定位；报告未把 “回放补早中 / 末段无争用” 写成闭环，正确。
  5. `window_complete=false`，W≈154.6 s，不能外推 160 s；所有吞吐均为有效 iter/s，不是系统 FPS。

---

## 6. 最终裁定

1. **数值复算：通过。** 速度、质量、规模、维护、显存、尾43、B11−B10 增量均从原始事件/逐图 CSV/
   checkpoint 复现；报告 §1.7 的 “均在 2s 门内” 为文档错误（实际 3 个单元超正门），§8 “同轮参照”
   应为 “跨轮参照”，两处勘误须改，**不改动实测数值与裁定**。
2. **OFF 等价/历史对照复用：通过。** 11 文件同源且与本地冻结副本逐文件哈希匹配；argv 差异与声明
   完全一致，无未授权差异；OFF/B10 未重跑、从原起点独立执行；跨轮非交错限定保留。
3. **数据泄漏：通过。** fixed40∩accept_train=0（25 为 accept_test）；末段98 仅 3 帧为设计内固定
   train 参考；回放严格限于已离窗 train，0 test/0 未来/0 在窗，并发池 ≤32，全程 UID 39 为替换并集。
4. **分母检查：通过。** W、全程、79 帧 cohort、末段 19 帧四套分母均可复算且未互相冒充；98 未当训练
   分母；densify 边界步在四臂被同等排除（建议补一句披露）。

**B11 满足用户新晋级规则（两 seed：速度 ≥35%、fixed40/末段98 PSNR 均不超负门）**，SSIM 已完整披露
（seed1 fixed40 超正门，其余门内），规模 167,521/150,234 在 12–18 万。B10 在新规则下同为合格候选，
B10 旧严格规则下 seed1 fixed40 SSIM 未过的历史保持不变。**最终 B10/B11 择优由 Planner 裁定**；
本支线结果不支持 “质量突破”“统计显著”“严格非劣效” 或 “30FPS 实时” 表述。不建议、也未启动 B12。
