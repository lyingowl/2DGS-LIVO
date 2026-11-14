# GS-S2：新帧单次首更优先 + 关闭 legacy 动态体素发布（单次 ON，方向筛选）

日期：2026-10-30。对象：`plan.md` §12.8.42。本报告只交付事实，**不宣布审查通过、不宣布质量通过**；不改 `plan.md`、`review.md`、旧报告/审查、冻结清单或旧 attempt。新输出根为 `output/s6/gs_service_s2/`。

## 1. 结论摘要

| 项 | 结果 |
|---|---|
| 入口前置自检 | **通过**：实际待运行 argv 的预算/manifest 19 项检查 + 设备 0 真实 `torch.zeros(1)` / `synchronize`（rc=0，RTX 3060 Laptop）；负例检查证明 provider N、publish flag、in-run eval manifest 三项均按 actual/expected 拦截 |
| 在线训练 | **1 次**（`attempt_20261030T124858Z`），`train_rc=0`、`publisher_rc=0`，无重试/补跑 |
| 输入与预算 | 140 s / 11190 条；`D=ready+160.000000 s`、`C=ready+159.500000 s`、hard 170 s、margin 0.5 s |
| run 收尾 | **`run_end` 已写出、FlowLedger 已闭合**；`measurement_stop=ready+159.764069 s`，W=154.764069 s |
| 终点 checkpoint | **iteration 500，40959 Gaussians**（CPU 直接加载核对） |
| 有效完成 | ready→D **499**；W 内 **489**；热身 10；W 后 0 |
| 服务 | 有效完成 **3.159648 iter/s**（489/154.764069 s）；及时 **49/61 = 80.33%**；accept→首选 p50 **0.185 s**；formal gate `fail`（80.33% < 95%） |
| 水位 | RGB received/synced/admitted 尾部最大 **136.637282 s**（**非连续**）；accept_train/optimizer_completed **28.607137 s**（wall 37.14 s）；cloud admitted **84.436536 s**（单列，R3 inputs 可直接核对） |
| 质量 | 原固定 40 清单内、RGB 准入水位内 **39/40**；PSNR mean **14.5419 dB**、median 14.1399、pooled 14.0340、min 11.1364、max 19.4854 |
| 与 Q2 共同身份 | 共同 **24** 图（两侧各自 RGB 水位内）；配对 ΔPSNR mean **+0.3612 dB**、median **+0.1077 dB**；但分层后段内 8 图约 +1.64、段外 16 图约 −0.28，**不能判整体质量提升** |
| runner 状态 | 原始 `run.exit=1` / `fixed40_invalid` **保留不改**；本轮返修仅补未来同模式的离线子集状态适配（见 §7.1），未重跑 |
| 配置 | seed0 / window32 / reset0.1 / AUX skip / P1 几何；`provider_new_frame_priority_n=1`；`publish_dynamic_voxels=false`（实际 train argv 无该 flag，`model/slam_cfg.json=false`）；D5/清理关闭 |
| 解释边界 | 本次同时改选帧与发布，**只作组合方向筛选，不是单变量因果实验** |

`run.exit=1` 来自外层 runner 的 `fixed40_invalid` 状态：本次按授权把**在线终点全 40 回调**置空，避免 Q2 的 watermark 异常中断账本；训练进程本身 `train_rc=0`、checkpoint 与 `run_end` 均已写出。冻结全 40 规则和 `check_arm_watermark` **未被放宽或修改**，全 40 没有被本次训练触发；质量走既有离线 `--allow-partial` 诊断子集路径。上述原始 `run.exit=1` 与 `run_result*.json` 在本轮返修中**未改写**。

## 2. 开工基线与唯一 ON

- dirty 快照：`baseline/git_status_at_start.txt`、`baseline/tracked_diff_at_start.patch`、`baseline/sha256_at_start.txt`、`baseline/head.txt`；将改/新增文件原副本在 `baseline/orig/`。未 `git add/commit/reset/checkout`，未动 submodule，未安装环境。
- 实际模型：`opencode-go/deepseek-v4.1-flash`（DeepSeek V4.1 Flash）。两个免费模型仍在上一轮 429 retryAfter 期，按已获授权顺序使用本模型；记录见 `analysis/run_environment.txt`。
- 唯一命令（完整 argv 见 `commands/run.cmd`）：
  ```bash
  source /opt/ros/noetic/setup.bash
  /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/gs_q1_online_quality_complete.py run \
    --package output/s6/gs_service_s2/package \
    --selfcheck-out output/s6/gs_service_s2/selfcheck \
    --provider-priority-n 1 --publish-dynamic-voxels off \
    --inrun-terminal-eval off --execute
  ```
- 实际训练 argv 核对：`--provider_new_frame_priority_n 1`；无 `--publish_dynamic_voxels`；`--tmr_terminal_eval_manifest ''`；其余 N0 参数与 P1 几何不变。`model/slam_cfg.json` 记录 `publish_dynamic_voxels=false`、`provider_new_frame_priority_n=1`。
- 输入发布：140 s 窗口 11190/11190，handshake `phase=complete`、`released=true`。

## 3. 最小实现与 CPU 自检

- **复用 `provider_new_frame_priority_n=1`，不新增布尔开关。** 现有 Provider 路径本来在每次取相机时（包括缓存栈非空）调用 `get_train_priority_cameras()`，按接纳先后取“本窗内有效完成数 < N”的帧；本任务只把 N=1 的尝试集合从“每轮轮转”改为**每个源 occurrence 全运行期一次**，因此 skip/cancel 后不会再次抢占。N=0 完全不走 Provider；N>1 保留原每轮轮转与配额语义。
- 稳定身份使用既有 `frame_uid`（跨解码对象共享计数）；test/离窗帧不在 Provider 训练窗快照内；AUX/future/停止等资格门未改；只有 R4 `optimizer_completed` 记有效完成。
- 现有 R4 `selected` 事件增加最小 `budget_tag` 字段（仅 `provider_priority`/`priority`/`history`/空），用于核对优先选择；未新增计时/快照框架。本轮 69 次 `provider_priority` 选择正好对应 69 个 accept_train occurrence，未被反复选择。
- CPU 自检（`selfcheck/cpu_tests.log`，全部 exit 0）：
  - `scripts/test_gs_s2_new_frame_priority.py` 6 项：旧栈非空时新帧下一次可见；N=1 单次尝试且 skip/cancel 不重试；仅 optimizer_completed 记完成；test/离窗隔离与 UID 集合裁剪；N=0 旧路径；N>1 轮转兼容。
  - 回归：`scripts/test_gs_q2_selfcheck.py` 12 项、`scripts/test_tm_n5_provider_priority.py` 7 项。
  - 实际 argv 负例（`selfcheck/argv_negative_check.log`）：provider N 改 0、补回 publish flag、写入非空 in-run eval manifest 三项均被 `validate_budget_documents` 以 actual/expected 拦截。
  - runner 离线子集状态（`selfcheck/runner_status_check.log`）：`scripts/test_gs_s2_runner_status.py` 7/7 PASS；回归 `scripts/test_tm_kf_e_run_control.py` 8 项 exit 0（见 §7.1）。

## 4. RGB / cloud 水位（按源进度，非混合标量）与断档

| 阶段 | 本次 S2 源进度最大（s） | S2 最后事件 wall（ready+） | Q2 历史源进度（s） | 说明 |
|---|---:|---:|---:|---|
| RGB `rgb_received` | **136.637282** | +142.586 s | 135.005906 | 2721 条接收 |
| RGB `synced` | **136.637282** | +143.049 s | 82.307303 | 585 条同步 |
| RGB `enqueued` | 136.637282 | +143.05 s | 82.307303 | 585 条 |
| RGB ledger admitted（`dequeued`） | **136.637282** | +143.07 s | 82.307303 | 435 条；发生在 low_motion 过滤之前；**质量 cutoff** |
| RGB `policy_reject` | 136.637282 | +143.10 s | 82.307303 | 345 条；尾部 max 来自 outlier |
| RGB `accept_train` | **28.607137** | **+37.140 s** | 81.904899（wall +92.15 s） | 69 个唯一 occurrence |
| RGB `optimizer_completed` | **28.607137** | 最后完成 +159.344 s（该条源进度 19.531 s） | 81.904899 | 499 次有效完成落在 69 个帧上，**全部源进度 ≤ 28.607 s** |
| cloud admitted | **84.436536** | — | 92.724785 | 单列；不当作 RGB 消费或 RGB cutoff |

**轴不要混用：** Q2 `accept_train` 的源进度是 81.905 s（wall 92.15 s）；S2 是 28.607 s（wall 37.14 s）。不能拿 Q2 源进度 82 s 与 S2 wall 37 s 直接作“提前/改善”比较。

### 4.1 观测链路断档（不是“37 s 后持续 low_motion”）

Reviewer 的 `pipeline_stall.txt` 与本轮只读核对一致：

| 阶段 | S2 停于 wall（ready+） | S2 恢复于 wall（ready+） | Q2 停于 wall |
|---|---:|---:|---:|
| `synced` | 37.31 s | 142.65 s | 92.49 s（之后无） |
| `enqueued` | 37.36 s | 142.72 s | 92.51 s |
| `dequeued` | 37.54 s | 142.73 s | 92.51 s |
| `policy_reject` | 37.56 s | 142.76 s | 92.52 s |
| `accept_train` | 37.14 s（不再恢复） | — | 92.15 s |

- 在 ready+37.6–140 s 之间，**2085 个接收 RGB 全部终结为 `sync_observation_lost`，同期没有任何 `synced` 记录**（分段 507/608/577/393）。断点在**同步之前**，不是位姿门连续拒绝。
- `low_motion` 最后一次是 ready+**37.557 s**；此后没有 low_motion。尾部 ready+140–161 s 的 46 个接收中，8 个为 `outlier` 拒绝（最早 142.759 s），另有 36 个 `sync_observation_lost` 和 2 个 `flush`。
- 因此 admitted 最大值 136.637 s **来自 142.6 s 之后的尾部帧**，**不证明连续准入恢复**。Q2 的停滞线索并未改善：Q2 停于 wall 92.5 s 后不再有同期 synced；S2 停得更早（wall 37.3 s），只是尾部有少量恢复。
- 断档的原因（为何 37.3 s 后 ATS 同步路径全部失配）**未知**；本轮不判定真实 ATS 丢帧或队列根因，也未做 ATS 修复/队列调参。

### 4.2 去向与完整性字段

- W 内接收 RGB 2652 条去向：`accept_train` 60、`accept_test` 18、`flush` 121、`policy_reject` 317、`sync_observation_lost` 2136（合计 2652）。2652 不是及时率分母。W 内 accepted train 为 61，其中 1 帧在 W 起点前接收、W 内接纳（`rgb:281`），因此 `accept_train` 去向 60 与成熟分母 61 不矛盾。
- `sync_observation_lost` 总 4285（RGB 2136；Q2 RGB 1498）。RGB 原因：`receive_object_id_reused_after_ATS_release` 1784、`receive_tap_cache_eviction; ATS outcome not directly observable` 352。它是未关联同步观测记录，**不能直接等同真实丢帧或积压**。
- R4 `integrity_service.json` 原始门禁：`integrity.status=partial`（unknown 18856，含 4285 条 ATS unknown；errors 0）；`transport_drop` **fail 122/517**（`unique_lost_ids` 为 RGB）；`train_timely` **fail 49/61**。这些是原始 R4 门禁结果，按观测字段解释，不额外推断 ATS 根因；`train_timely` 的 95% 门 fail 与服务及时率是同一口径，**不与吞吐 iter/s 单位混写**。
- cloud admitted 84.436536 s 的直接来源：`ctl_s0/model/tmr_r3/inputs.sqlite3` 表 `inputs`，`topic='cloud' AND status='admitted'`，取 `MAX(json_extract(payload,'$.progress'))`；共 1180 行，最大行为 `progress=84.4365363121033`。不是无 bag 进度字段的 `cloud dequeued`，也不是混合 `consumed_progress_max`。

## 5. 服务（同 Q2 的 W/成熟定义）

`W=[ready+5 s, min(measurement_stop, run_end))`；本次 `W=154.764069 s`（`window_complete=false`，measurement_stop 距 D 0.235931 s；`run_end` 在 ready+160.748 s）。总数与 W 内数分开：

| 指标 | Q2 历史 | 本次 S2 | 备注 |
|---|---:|---:|---|
| W 内有效完成 iter/s | 3.592994（556/154.745608） | **3.159648（489/154.764069）** | 下降 12.06% |
| 及时率（recv→首次有效完成 ≤1 s） | 4/168 = 2.381% | **49/61 = 80.33%** | 均以 W 内 accepted 成熟训练帧为条件 |
| late / uncompleted | 164 / 0 | **12 / 0** | 成熟分母 61 |
| recv→accept p50 | 0.145 s | **0.329 s** | n=61 |
| accept→首次选中 p50 | 7.456 s | **0.185 s** | n=61；p90 0.355、max 0.407 |
| accept→首次完成 p50 | 7.636 s | **0.353 s** | n=61；p90 0.509、max 0.585 |
| recv→首次完成 p50 | 7.764 s | **0.663 s** | n=61；p90 1.224、max 1.609 |
| W 内 accept_train | 168 | **61** | 总 accept_train：Q2 175、S2 69 |
| 总有效完成（ready→D） | 566 | **499** | W 内 489 + 热身 10 |
| 终点 Gaussian | 41873 | **40959** | CPU checkpoint 形状复核 |
| formal service gate | `unavailable`（缺 run_end） | **`fail`（80.33% < 95%）** | 本次 run_end 已写；formal 与 observed 数字一致 |

- 方向判据：**及时率大幅提高且 accept→首选等待 p50 大幅下降**（2.381%→80.33%，7.456→0.185 s），支持“新帧首更优先”方向；但这是选帧+关闭 legacy 发布的组合结果，且及时率分母从 168 降到 61，**不能据此宣称单变量因果收益**。
- 吞吐从 3.593 降到 3.160 iter/s，未达到已有 95% 目标；不给出无依据的收益预测。
- AUX 身份 unknown 整步 skip：**0**；`optimizer_submit_cancelled=1`（停止收尾）。`policy_reject=345`（low_motion 337、outlier 8），不是 AUX。
- 机制标记：`selected` 500 次中 69 次 `provider_priority`；W 内 61 个 accepted train occurrence 的首次选择全部为 `provider_priority`（`analysis/ledger.json.priority_selection`）。这是机制观测，不是质量证据。

## 6. 质量（同一终点 checkpoint，原固定 40 清单，RGB 准入水位内）

- cutoff 使用独立 RGB admitted **136.637282 s**（不是 cloud 84.437；混合 `consumed_progress_max` 本次与 RGB admitted 同值，但来源不同，本报告明确以 RGB ledger admitted 为准）。
- 原 40 中 **39** 图满足 `rgb_progress_sec <= 136.637282`；被排除的是 ordinal 39（progress 138.137329 s）。相机身份、P1 几何、参考图均来自既有冻结清单，未增删/更换。
- admitted 是 `dequeued` 的最大源进度，**不是连续准入**；该最大值来自 142.6 s 后的尾部帧。39 图中 31 图源进度超过训练光度覆盖段 28.607 s。
- 汇总：PSNR mean **14.5419**、median 14.1399、pooled 14.0340、min 11.1364、max 19.4854；SSIM mean 0.5529、median 0.5706（SSIM 仅附列，不作本轮主指标）。
- 这是**诊断子集**，不是正式全 40 终点；不得与旧 14.5808 dB 或 Q2 的 25 图均值直接比较。

逐图 PSNR（`fixed40_rgb_watermark_subset/per_image.csv`）：

| ord | md5 | RGB progress (s) | PSNR (dB) |
|---:|---|---:|---:|
| 00 | 220736c5 | 0.101 | 14.4539 |
| 01 | 0683cd40 | 0.905 | 14.3913 |
| 02 | 6f73a497 | 1.700 | 14.1701 |
| 03 | ee8b5088 | 11.702 | 13.4270 |
| 04 | 82ad9954 | 15.305 | 18.7762 |
| 05 | c420c292 | 17.700 | 17.4229 |
| 06 | b25d235f | 21.302 | 17.7997 |
| 07 | 541f987e | 26.102 | 19.4854 |
| 08 | b501b2d3 | 32.903 | 12.8138 |
| 09 | 630052bc | 33.708 | 12.6696 |
| 10 | c2ff4f87 | 38.628 | 11.4587 |
| 11 | f6859981 | 39.705 | 11.1364 |
| 12 | 6cf0a97f | 42.502 | 12.2758 |
| 13 | 7c294208 | 42.905 | 12.4271 |
| 14 | 7717ac8f | 51.699 | 12.2274 |
| 15 | e40ef51b | 52.907 | 12.7492 |
| 16 | 84b10177 | 57.303 | 14.1630 |
| 17 | 87f8deab | 58.903 | 18.3116 |
| 18 | 1da6491f | 62.506 | 16.3120 |
| 19 | d09fef56 | 64.106 | 18.2147 |
| 20 | 58ae5aba | 70.535 | 17.5712 |
| 21 | 78dacdf7 | 76.132 | 15.3675 |
| 22 | c6838658 | 76.567 | 15.3780 |
| 23 | b19a0346 | 78.930 | 13.6832 |
| 24 | 6841eb41 | 87.331 | 12.1733 |
| 25 | 7dca4121 | 94.134 | 13.7309 |
| 26 | 19062ac6 | 94.533 | 13.4007 |
| 27 | 83bb5e23 | 95.328 | 13.0140 |
| 28 | 0885f6ba | 102.920 | 14.1399 |
| 29 | 84dfb239 | 106.133 | 17.9137 |
| 30 | 2fd39751 | 108.128 | 17.0274 |
| 31 | 21feca0f | 110.123 | 15.0696 |
| 32 | 68347d73 | 112.127 | 15.1391 |
| 33 | a4d2f6fe | 115.321 | 13.3921 |
| 34 | f66fb344 | 118.121 | 14.2623 |
| 35 | abb5a95b | 121.725 | 13.9379 |
| 36 | 8b9457d4 | 132.519 | 12.2827 |
| 37 | d5170e29 | 134.723 | 12.0329 |
| 38 | 8c500e7e | 135.338 | 12.9327 |

与 Q2 已有 25 图诊断的配对比较（只取**共同 image_md5**，且 Q2 图必须 ≤ Q2 RGB admitted 82.307303 s、S2 图必须 ≤ S2 RGB admitted 136.637282 s）：

| 项 | 值 |
|---|---:|
| S2 水位内 n | 39 |
| Q2 水位内 n | 24 |
| 共同身份 n | **24** |
| 配对 ΔPSNR mean（S2−Q2） | **+0.3612 dB** |
| 配对 ΔPSNR median | **+0.1077 dB** |

**分层限定（引用 Reviewer 现有产物 `docs/stage6/gs_service_s2_review_evidence/recompute_quality.json`，不新增统计平台）：**

| 段 | n | Δ mean (dB) | Δ median (dB) | 正/负 | 符号检验 p | bootstrap 95% |
|---|---:|---:|---:|---|---:|---|
| 全部共同 24 | 24 | +0.36 | +0.11 | 13/11 | 0.84 | [−0.45, +1.22] |
| 光度训练覆盖段内（源进度 ≤ 28.607 s） | 8 | **+1.64** | +0.56 | 7/1 | 0.07 | [+0.42, +3.01] |
| 覆盖段外（> 28.607 s） | 16 | **−0.28** | −0.36 | 6/10 | 0.45 | [−1.15, +0.66] |

- +0.3612 dB 是**共同 24 图的事实均值差**，但不能据此判整体质量提升：正向主要来自覆盖段内 8 图，段外 16 图均值为负；段内 n=8 且符号检验 p=0.07，只能作方向性线索。
- 不同子集（39 vs 24 vs 25）的均值不能直接比较；Q2 无需重渲染。配对明细见 `analysis/quality_compare.csv`，独立复算见 `analysis/quality_compare_check.json`。

## 7. 缺失、失败与边界

- 正式全 40 终点**未生成**（0/40 正式口径）；本轮只有 39/40 的 RGB 水位内诊断子集，不能替代正式质量基线，也不宣称质量通过。
- 外层原始 `run.exit=1` 是 runner 的 `fixed40_invalid` 收尾状态，不是训练失败：`train_rc=0`、`publisher_rc=0`、checkpoint 保存、`run_end` 写出、账本闭合。该原始结果与 `run_result*.json` **保留不改**；本轮只补未来同模式的判定适配（§7.1）。
- 观测链路是 ready+37.3–37.6 s 断档、142.6 s 尾部恢复；136.637 s 准入最大值来自尾部，**不是连续准入**。训练接纳/训练水位止于 28.607 s（wall 37.14 s）。断档原因未知，不判真实 ATS 丢帧/队列根因。不能用准入水位冒充训练消费。
- `sync_observation_lost` 是未关联同步观测记录（缓存逐出/ID 复用），不是真实丢帧或积压的证据；尾部之后仍无连续 synced。
- 本次同时改选帧与关闭 legacy 发布，不能区分两者各自贡献；不是同版单变量因果实验。
- `publish_dynamic_voxels` legacy 发布已关闭，未度量其单独成本；D5/清理未启用。
- 共同 24 图 +0.3612 dB 不构成整体质量提升证据：段内 8 图约 +1.64 dB、段外 16 图约 −0.28 dB，段内样本很小。
- 未更新 `docs/paper_evidence.md`；不修改 `plan.md`/`review.md`/冻结清单/旧 attempt；不宣布审查通过。

### 7.1 runner 状态适配（本轮最小 CPU 返修）

- 仅当 `inrun_terminal_eval=False` 时，`_task_arm_config` 上下文把 `runner._fixed40_side` 替换为离线子集判定；默认/开启全 40 分支仍使用原 `_fixed40_side`，规则未改。
- 新判定不要求按设计缺失的 `terminal_fixed40/manifest.json`，改为核对：R4 存在 `run_end`；终点 checkpoint 存在；checkpoint iteration = terminal manifest iteration = R3 `terminal_watermark` iteration；terminal manifest `map_epoch` = R3 terminal `map_epoch`。**iteration 只对 iteration，map_epoch 只对 map_epoch，绝不把 checkpoint iteration 500 与 map_epoch 1302 比较。**
- CPU 验证（`scripts/test_gs_s2_runner_status.py`，只读原始 attempt；负例只用 `/tmp/opencode` 下的真实临时副本）7/7 PASS：
  - 本次真实 attempt：`run_end`、checkpoint iteration 500、terminal/R3 map_epoch 1302 三项一致，返回 `ok=True`、`mode='offline_subset_no_inrun_eval'`；
  - 缺 `run_end`、缺 checkpoint、checkpoint/terminal iteration 冲突、terminal/R3 map_epoch 冲突均返回非 ok；
  - 默认/开启全 40 分支仍为原函数（对本次 attempt 仍因缺 in-run 清单返回非 ok，符合原规则）；
  - 原始 attempt 的 DB/JSON/checkpoint/`run.exit`/`run_result*.json` 哈希前后不变。
- 既有 `scripts/test_tm_kf_e_run_control.py` 8 项仍通过。未重跑训练/预检/渲染，未把原始 `run.exit=1` 改写为 0；未来同模式若三项齐全才会 `status=ok`、`run.exit=0`。

## 8. 产物

- 本报告：`docs/stage6/gs_service_s2_report.md`。
- 根目录：`output/s6/gs_service_s2/`（`README.md` 为入口）。
- 基线：`baseline/`（dirty 快照、`sha256_at_start.txt`、将改文件原副本）。
- 自检：`selfcheck/selfcheck.json`、`selfcheck/cpu_tests.log`、`selfcheck/argv_negative_check.log`、`selfcheck/runner_status_check.log`、`selfcheck/regression_after_fix.log`、`commands/test_cpu.cmd`、`commands/argv_negative_check.cmd`。
- 运行：`commands/prepare.cmd`、`commands/run.cmd`、`logs/run.stdout.log`、`logs/run.stderr.log`、`logs/run.exit`、`logs/run.start.utc`、`logs/run.end.utc`。
- 唯一 attempt：`package/attempts/attempt_20261030T124858Z/`（commands、release plan、R3 manifest、R4 ledger、ready、terminal manifest、terminal checkpoint）。
- 分析：`analysis/watermarks.json`、`analysis/watermark_table.csv`、`analysis/ledger.json`（含 `quality_strata`、`integrity`、`cloud_admitted_source`）、`analysis/quality_service_table.csv`、`analysis/checkpoint_check.json`、`analysis/quality_compare.csv`、`analysis/quality_compare_check.json`、`analysis/sources.sha256`、`analysis/run_environment.txt`。
- 质量：`fixed40_rgb_watermark_subset/`（39 图诊断子集，`summary.json` 明确标注 diagnostic only）。
- 源码/脚本：`train_slam.py`（N=1 单次尝试语义）、`scripts/gs_q1_online_quality_complete.py`（S2 任务开关、实际 argv 自检、离线子集 runner 状态适配）、`scripts/gs_s2_analyze.py`（水位/服务/子集比较）、`scripts/test_gs_s2_new_frame_priority.py`（6 项 CPU 测试）、`scripts/test_gs_s2_runner_status.py`（7 项 CPU 状态适配测试）；增量见 `task.diff` / `task.patch` 与 `.sha256`。
- 最终 `task.patch` sha256 记录在 `output/s6/gs_service_s2/task.patch.sha256`（报告不内嵌自身哈希，避免自指）。

```text
步骤/阶段：§12.8.42 GS-S2，新帧单次首更优先 + 关闭 legacy 发布（单次 ON）
代码修改：train_slam.py（provider_new_frame_priority_n=1 全期单次尝试；selected 增加 budget_tag）、scripts/gs_q1_online_quality_complete.py（任务开关/实际 argv 自检/离线子集 runner 状态适配）、scripts/gs_s2_analyze.py（水位/服务/质量只读账本）、scripts/test_gs_s2_new_frame_priority.py（CPU 6 项）、scripts/test_gs_s2_runner_status.py（CPU 7 项）、本报告
实验命令与输入：prepare 1 次（CPU）；run --execute 1 次（自检通过后训练）；输入 140 s/11190，D=ready+160 s，C=ready+159.5 s，hard 170 s；seed0/window32/reset0.1/AUX skip；provider_new_frame_priority_n=1；publish_dynamic_voxels=false；在线全40回调置空；checkpoint 后离线 --allow-partial 子集渲染 1 次；本轮返修仅 CPU，不新训练/预检/渲染
产物路径：output/s6/gs_service_s2/（baseline、selfcheck、commands、logs、package/attempt、fixed40_rgb_watermark_subset、analysis、task.patch）
实际结果（含失败样本）：train_rc=0、publisher_rc=0、run_end 已写；外层 run.exit=1 仅因 runner 标记 fixed40_invalid（原始结果保留）；handshake 11190/11190；checkpoint iter500/40959 Gaussians；总有效 499（W 489）；3.159648 iter/s；及时 49/61=80.33%（late12/uncompleted0）；accept→首选 p50 0.185 s；formal gate fail 80.33%<95%；RGB 尾部最大 136.637/136.637/136.637 s、accept_train/optimizer 28.607 s，cloud 84.437 s（R3 inputs）；integrity=partial、transport_drop fail 122/517、train_timely fail 49/61；质量 39/40，PSNR mean 14.5419 dB；共同 24 图配对 ΔPSNR +0.3612 dB（median +0.1077），分层段内 8 图 +1.64、段外 16 图 −0.28
验收门槛：按用户给出的方向标准（及时率提高且首选等待 p50 下降）观测满足；但为组合变化、分母缩小、吞吐下降，正式全40质量缺失，未达 95% 服务目标；+0.3612 dB 不构成整体质量提升；是否采纳由 Reviewer/Planner 决定
边界条件与剩余风险：ready+37.3–37.6 s 同步链路断档、142.6 s 尾部恢复，准入 136.637 s 非连续；训练接纳水位 28.607 s（wall 37.14 s）；断档原因未知；sync_observation_lost 去向未知；全40正式评测未生成；选帧与发布的贡献未分离；无重试/无新 OFF/无其他 bag 或 seed
阶段性结论：单次 ON 真实完成并闭合账本；新帧首更等待显著下降，但训练水位与吞吐下降，组合方向筛选不能作单变量因果结论
建议下一步：等待 Haiku 审查；是否继续由 Planner/用户决定，不为全40启动新训练
论文证据更新：无
```
