# N5 Provider 优先级预注册（ctl/N5 × seed 0/1，修订版）

状态：**首版独立审查后的修订预注册，未执行。** 本文件在用户明确批准四跑包之前不授权任何运行。准备期间没有启动 GPU、ROS、publisher 或训练。旧 M2V/SCALE-V/G/D 结果和旧失败探针不被回填或重新解释。首版预注册保留在 `output/s6/tmr_preflight/n5_prepare/revision_before/tm_n5_prereg.md`。

## 1. 问题与自变量

问题：在相同 bag、前缀、窗口、固定 split 和墙钟预算下，优先训练真实 Provider 窗口中**有效完成数不足**的 live train 帧，是否改善 terminal 固定 test split 的地图质量？

四个 arm 串行执行：

| 顺序 | arm | seed | `--provider_new_frame_priority_n` |
| --- | --- | --- | --- |
| 1 | `ctl_s0` | 0 | 0 |
| 2 | `n5_s0` | 0 | 5 |
| 3 | `ctl_s1` | 1 | 0 |
| 4 | `n5_s1` | 1 | 5 |

同一 seed 内唯一机制差异是选帧 arm flag；其余为已声明的每臂输出路径/运行标签。两 seed 共享 bag、PF1 前缀、identity split、窗口 32、reset 0.1、depth/dynamic/loss 开关、R4 服务/更新/资源计数及 SCALE-D/DEPTH-D 共用修复。

候选定义（本轮冻结）：

- 当前 Provider train 窗口内所有有效完成数 `< N` 的 live train 帧都具备 N5 资格；**不按是否在 `viewpoint_stack` 分层，不硬排除 in-stack 帧**。
- 按 Provider 实际接纳顺序单遍扫描，最早接纳的欠账帧优先；新到帧立即具备资格，但在同一轮内不越过更早接纳的欠账帧。
- 每帧每轮最多尝试一次；本轮无可尝试候选时清空轮转并回退 legacy 采样，不循环强制补满 N。
- 若选中 occurrence 已在 `viewpoint_stack`，`_take_stack_camera` 只从栈中移除同一 occurrence，避免 priority 与 legacy 各训练一次。
- 只有 R4 `optimizer_completed` 记有效完成；selection、`skip`、`no_parameter_change`、无效输入、非有限/零有效梯度都不记。测试帧和已逐出帧不进入候选。
- `N=0` 不调用 Provider priority API、不分配 completion 字典、不消费额外 RNG。冻结 ctl 分支为 `recent_sampling_window=12`、`sample_recent_prob=0.8`；CPU 测试在该分支上与 legacy 选择/RNG 逐项一致，源码检查确认 N=0 不新增 RNG 调用。

## 2. 固定输入与预算

- Bag：`output/s6_iso/derived_w1.bag`，SHA256 `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`（沿用冻结 PF1 hash，不重新计算 1.5 GB bag）。
- 冻结前缀：`output/s6/tmr_preflight/pf1_current_bag/manifest.json`；first remaining record 8，progress 0.130743 s。
- 冻结 identity/split：`output/s6/tmr_preflight/m2v/identity/identity_split.json`，SHA256 `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f`；`prepare` 对 bag hash/publication origin 漂移失败关闭。
- 共同优化截止：`ready + (140.0 - 0.130743) / 1.0 = ready + 139.869257 s`，四臂一致；hard limit 150 s；rate 1.0。
- 对齐：显式 `--tmr_time_alignment_mode recv`，offset 0。
- 发布：PF1 发布总量仍为 11718；release plan 最后一条 remaining 约 `ready+146.3853 s`。该尾部是 **post-window 收尾成本**，不并入优化窗，也不延长 deadline。N5 runner 只在 train 成功退出后给 publisher 最多 10 s 收尾 grace；train 失败立即停止 publisher。
- 预算规则：不延长 deadline，不降低 8 张/0.2 dB 线，不在看到分数后重选身份，不在运行中改 N。

生成的 argv、release plan 和 config 在 `output/s6/tmr_preflight/n5_prepare/commands.json` 与 `runs/<arm>/`；`dry-run` 证明每臂有效 seed、N、`recv` 对齐、deadline、identity hash、terminal flag 和空 probe 列表。

## 3. 测量协议：test-only terminal

- 共同截止后、训练停止后、在 `map_lock` 内捕获一次独立 terminal；之后不再接受新优化。
- R3 manifest 固定 `terminal_snapshot=true`、`targets_sec=[140.0]`、`frozen_train_md5s=[]`、`cal21_md5s=[]`、`hist60_md5s=[]`、`frozen_holdout_md5s=[]`、`expected_train40=0`。因此没有窗内 first/exit 快照，也没有冻结域批量渲染；140 只是 R3 调度标签，不是质量分母。
- 由于 frozen 列表为空，terminal batch 渲染的是 terminal watermark 时**实际已接受**的固定 split `split=test` 相机；所有 test 身份（包括无效/缺测）都报告，不做替换。
- R3 terminal manifest 的 `target_progress_sec`/`admitted_progress_max` 取实际 consumed watermark，不把 140 当成实际支持水位。
- 共享服务/更新/资源计数保持开启：R4 ledger（`accept_train`、`accept_test`、`optimizer_completed`、skip、资源采样）、frame lifecycle、frame identity probe。旧 probe 吞吐成本线和旧 ≥20/≥90%/≤5% 阈值**不复用**。
- terminal 评测成本由 R3 `snapshot_completed` 事件单列，不并入优化窗；`final_reeval` 两臂关闭，terminal 是唯一质量快照，Provider 不启用磁盘 history 路径。

## 4. 终点与采纳规则

主端点：每个 seed 在 ctl/N5 共同有效 `split=test` 身份上的 **R0 整图 PSNR** 配对增益。逐图报告 `PSNR_N5 − PSNR_ctl`、均值和**中位数**。

采纳拆成三项，最终为三者 AND：

### 4.1 `quality_pass`

1. 每个 seed 至少 **8 个共同有效 test 身份**；
2. 每个 seed 配对增益中位数 **≥ 0.2 dB**；
3. 两 seed 中位数均为正（方向一致）；
4. 逐图结果完整报告；8 张是项目小样本比较的最低工程线，不是跨场景统计证据。

### 4.2 `protocol_pass`

每个 seed 两臂都必须满足：

- `measurement_attempts.jsonl` 存在且非空；
- terminal CSV 无 `split!=test` 行；重复 MD5、`frame_uid`/`image_md5` 一对多或多对一歧义不被静默取子集；
- 两臂 `terminal_ok=true`，逐项为：
  1. terminal manifest 存在且可解析；`deadline_known=true`、`deadline_reached=true`；
  2. `overrun_contaminated=false`、`out_of_bounds_completions=[]`、`map_mutation_after_deadline=false`；
  3. `receipt_status=complete`、`receipt_count>0`、`receipt_invalid=[]`；
  4. `terminal_measurements_nonempty=true`、`n_supported>0`；manifest 的 `target_progress_sec`、`admitted_progress_max`、`consumed_progress_max` 一致，`target_label` 表明实际 consumed watermark，不是目标 140；
  5. R3 事件存在 `phase=terminal` 的 `snapshot_completed`，不存在 `phase=terminal` 的 `snapshot_missing`；
  6. 所有 test 行共享同一 `snapshot_digest` 且等于 manifest；`map_epoch` 等于 manifest；每行 `capture_monotonic_ns >= common_deadline_monotonic_ns`；
  7. 每个被评分或 attempted 的 test `frame_uid` 在 R4 中有 `accept_test` 且早于 deadline；
  8. R4 ledger 可读，且无 `optimizer_completed` 在 deadline 或之后；
- `frame_uid` 全部存在；无效/缺测身份只报告不插补。

说明：terminal-only 下旧 `D_terminal`/`strict_same_budget_quality_adopt` 结构上必然为 null/false，因为 `frozen_train_md5s=[]`、`_train_records` 为空；**该字段不适用于 N5，不作为采纳依据，也不因 D 为 null 跳过上述 receipt/跨截止/digest/接受时间检查**。finite 证据边界是“被评分图像 PSNR finite + R4 有效完成计数满足”，不声称所有优化步 finite。

### 4.3 `service_pass`

服务窗统一冻结为每个 arm 的 `W=[ready+5s, deadline)`，deadline 取 R4 `deadline_bound.common_deadline_ns`；两臂定义相同。

- `accept_train` 数：N5 ≥ 同 seed ctl 的 **95%**；
- 窗内 `optimizer_completed` 速率：N5 ≥ 同 seed ctl 的 **95%**；
- 两臂 ledger 缺失/不可读、缺 `ready`/`deadline_bound`/`run_end`、窗口提前结束、任一方 accept/completion 为 0、出现跨截止完成 → `service_ok=false`；
- 缺失或不可判即 `service_pass=false`，不得最终 `adopt=true`。

报告项（不是本轮新增采纳门，但必须有可判状态）：

- 首次有效更新 95%/1s：按 mature accepted train occurrence 的 `rgb_received → optimizer_completed` 计算，给 `measured` 的分子/分母或 `insufficient`；
- 预览 2 Hz：从 R4 close-time `integrity_service.json` 读 `p10_hz`/`max_gap_sec`，给 `measured` 或 `unmeasured/insufficient`。生产预览仍按每 50 iteration 触发，不声称固定 2 Hz。

最终：

```text
quality_adopt = quality_pass AND protocol_pass AND service_pass
```

任何一项 false 都在 `analysis.json` 的 `quality_adopt_reasons` 和 `analysis.md` 中给原因；机制次数（N5 帧达到 5 次完成、rotation/fallback 估计、deficit 分布）只能作机制证据，永不单独采纳。

## 5. 分析与缺失数据

`scripts/tm_n5_runner.py analyze` 依次读取 terminal CSV/attempts、terminal manifest、R3 events、R4 ledger；应用 R0 整图有效门（`valid=true`、`metric_schema=2`、`metric_version=rgb_sse_v1`、`mask_id=full`、正且为 3 的倍数的 `n_elements`、有限 PSNR），按每 seed 的 `image_md5` 配对。

每个 arm 写出 measured/attempted/rejected 数量、one-arm-only、missing 身份、逐图 PSNR/gain、terminal checks、服务计数/速率、首次更新/预览状态。缺测/无效只报告，不插补。任何 terminal 或服务项缺失/不可判，该 seed 不可采纳；不自动补跑、不自动换 attempt、不改阈值。

`analyze` 的根目录规则：优先显式 `--runs-root`；否则读 `run_result.json` 的 `latest_attempt_root`/`attempt_root`；若同时存在 `runs/` 与 `attempts/attempt_*` 且无显式记录/参数，拒绝分析而不是静默选一个。缺 terminal 文件时生成 `quality_adopt=false` + 原因，不崩溃。

## 6. 停止与失败规则

- 首臂失败（train/publisher 非零、handshake 无效、terminal 缺失或非法、OOM、协议违规）立即停止序列；后续臂记入 `not_started`，不静默启动。train rc=0 且 handshake ok 后，`run` 仍复用 `_arm_side` 校验该臂真实 terminal manifest/events/CSV/attempts/R4；`terminal.ok=false` 记 `terminal_invalid` + `terminal_reasons` 后停止，不使用静默重试或等待。
- train 成功退出后，publisher 最多获得 10 s 收尾 grace；grace 内 rc=0 为 ok；超时记 `publisher_incomplete` 并停止；train 失败立即停止 publisher，不给 grace。publisher rc!=0 记 `publisher_failed`。
- 保留 attempt 与残留产物；新运行必须 `--new-attempt`，不删除旧证据。`--new-attempt` 结果写入 `attempts/attempt_<nonce>/`，`run_result.json` 记录 `attempt_root`。
- `run` 无 `--execute` 时拒绝；本轮不调用。

## 7. 已知风险与边界

- **动态发布未闭环**：DYN-P 第二时钟门未修；空/清除动态云仍可能出现；本任务不声称发布正确或动态地图闭环。
- **容量/饥饿风险**：若接受快于优化，窗口内欠账集合增长；单遍轮转每轮只给每帧一次机会，in-stack 欠账帧也不保证补到 5。实际逐帧完成分布要在四跑后从 R4 `accept_train` 与 `optimizer_completed` join 报告；不能因“都具备资格”就宣称每帧补到 5。若持续挤占旧帧，按 plan 下一版 N=3，不在运行中改 N。
- **发布器尾部**：最后一条 remaining 约 `ready+146.3853 s`，deadline 为 `ready+139.869257 s`，尾部约 6.516043 s。10 s grace 覆盖已知尾部但不保证所有机器/负载下 publisher 一定完成；超时按 `publisher_incomplete` 失败，不延优化窗、不改 11718。
- **terminal 分母是运行期实际接受的 test 身份**：不同臂 test 集合可能不同；只配对共同集合，one-arm-only/missing 必须报告。publisher 若早于 deadline 触发空 140 checkpoint，terminal 缺失按不可采纳处理，不回填。
- **CPU 证据限制**：CPU 检查证明接线/选择/RNG 分支/失败关闭，不证明地图质量、吞吐、标定、几何或 ROS 时序。DEPTH-D 的非零投影结果不证明整体标定正确。
- **预览频率**：生产预览是每 50 iteration 一次，不是固定 2 Hz；2 Hz 只是带 `measured/unmeasured/insufficient` 状态的报告项。
- **finite 边界**：只证明被评分图像 PSNR finite 和 R4 有效完成计数；不证明所有优化步 finite。
- **不回填旧失败**：M2V/SCALE-V/G/D 结论不变；旧 ≥20/≥90%/≤5% 失败不被新协议追认通过。

## 8. 命令

```bash
# 准备与 CPU 校验（本轮已执行）
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_n5_runner.py \
  prepare --package output/s6/tmr_preflight/n5_prepare \
  --dataset /home/zcyf/Project/2d-gaussian-splatting
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_n5_runner.py \
  dry-run --package output/s6/tmr_preflight/n5_prepare

# 四跑：仅在本修订预注册获用户明确批准后执行。
# 启动任务本地 ROS master，不复用旧运行遗留的 master。
export ROS_MASTER_URI=http://127.0.0.1:11311
roscore -p 11311 &
rosnode list
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_n5_runner.py \
  run --package output/s6/tmr_preflight/n5_prepare --execute

# 后评测；如使用 --new-attempt，可显式指定 --runs-root。
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_n5_runner.py \
  analyze --package output/s6/tmr_preflight/n5_prepare
```

生成命令中 publisher 使用 ROS 系统解释器，`train_slam.py` 使用 `gs_env`。运行期间 `rosparam get /slam_2dgs_train/time_alignment_mode` 必须为 `recv`，`~time_offset_sec` 必须为 0.0。

## 9. 复核清单

1. 候选是当前 Provider 窗口所有有效完成 `<N` 的 live train 帧，按接纳顺序单遍；in-stack 帧不被硬排除；新到帧不越过本轮更早欠账；test/evicted 不选；skip 不记有效完成。
2. `_take_stack_camera` 去重生效；每轮一次/轮转/legacy 回退保留；N=0 不调用 Provider、不新增 RNG，冻结 recent-bias 分支 CPU parity。
3. terminal-only 的 manifest/events/R4 receipt、跨截止、digest、map_epoch、capture、deadline 前 `accept_test` 检查全部 fail-closed；旧 D/strict 不被误用。
4. `quality_pass`、`protocol_pass`、`service_pass` 分开输出并 AND；服务窗 `[ready+5s, deadline)`，两项 95% 缺失即 false；首次更新/预览只作报告项且有可判状态。
5. 发布器 10 s grace 仅 N5 runner、仅 train 成功后；失败立即停；超时 `publisher_incomplete`；首臂失败 break 并记 `not_started`；train rc=0 + handshake ok 但 terminal 缺失/非法时 `terminal_invalid` 并停止。
6. `--new-attempt` 分析根目录不读旧 attempt；缺 terminal 不崩溃。
7. 本轮没有启动 GPU/ROS/publisher/训练；没有修改 plan/review/旧 raw。
