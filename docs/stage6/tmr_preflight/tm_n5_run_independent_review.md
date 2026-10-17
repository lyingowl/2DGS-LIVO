# N5 四跑实跑独立复核（限定裁定）

复核日期：2026-10-22  
复核对象：`docs/stage6/tmr_preflight/tm_n5_run_report.md` 及其引用的本轮 raw/derived 产物  
复核方式：只读复核；未重跑 GPU/ROS/publisher/train，未改实现、预注册、旧 review 或旧 raw。仅对 terminal CSV、terminal manifest、R3 events、R4 ledger 做了小型独立复算。  
正式 attempt 根：`output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z`（由 `run_result.json.latest_attempt_root` 与报告共同确定）  
分析根：同上；`analysis.json` 记录 `runs_root_source=run_result:latest_attempt_root`。

---

## 1. 限定裁定摘要

| 复核项 | 裁定 |
|---|---|
| 本轮是否真实执行 | **成立**。正式 attempt 存在，ctl_s0/n5_s0/ctl_s1 有真实 train/publisher/R3/R4/terminal 产物；n5_s1 未启动。 |
| 固定 bag/split/预算/seed 顺序 | **成立**。bag 与 identity hash 匹配；四臂顺序为 ctl_s0→n5_s0→ctl_s1→n5_s1；同 seed 两臂除声明路径/标签外仅 `provider_new_frame_priority_n` 不同。 |
| 启动尝试 1 | **成立为启动环境错误**。`ROS_HOSTNAME=localhost` 触发 `netifaces` 缺失，publisher 失败，R4 0 事件、`measurement_attempts.jsonl` 0 行，无优化；已保留，未混入正式质量样本。 |
| seed0 质量 | **成立为“未达预注册 +0.2 dB 线”**：共同 16 个 `image_md5`，gain 中位 **-0.306977 dB**，均值 **-0.349658 dB**。这是本轮 seed0 的点估计，不是“已证明 N5 总体有害”。 |
| seed1 质量 | **不可用**。ctl_s1 terminal 非法；n5_s1 未启动；共同身份 0。 |
| ctl_s1 停止 | **成立**。train rc=-11（SIGSEGV，收尾阶段），publisher 被立即停止；terminal 另有跨截止 map mutation，按预注册 fail-closed。 |
| n5_s1 | **成立为 `not_started`**；无 train/terminal/handshake/R4 运行产物。 |
| `quality_pass` / `protocol_pass` / `service_pass` | **false / false / false**。 |
| `quality_adopt` | **false**；报告结论正确。 |
| N5 是否有效/无效 | **未定**。本轮只有 seed0 的 16 个共同样本，seed1 无合法配对；不能证明 N5 有效，也不能证明 N5 无效。 |
| DEPTH-D 发布闭环 | **未成立**。前端 `lidar_valid_pixels`/候选/体素非零，但 `confirmed_dynamic_voxels` 基本为 0、`dynamic_voxel_frontend_safe=0`、发布均为空清云；不能由发布开关推导闭环。 |
| 源码 | **未改**；`source_baseline.sha256` 12 个文件全部校验通过；无需新 patch。 |

---

## 2. 真实执行与固定输入

### 2.1 attempt 与顺序

- `run_result.json`：`ok=false`，`not_started=["n5_s1"]`，`attempt_root`/`latest_attempt_root` 均指向 `attempt_20261022T013751Z`。`attempts/` 下只有这一个正式 attempt，没有换 attempt 重跑；`runs/` 是启动尝试 1 的保留产物，分析器未读取。
- 正式 attempt 内实际有运行产物的是 ctl_s0、n5_s0、ctl_s1；n5_s1 只有启动时写盘的 `slam_cfg.json`、`r3_manifest.json`、`release_plan.json`，以及一个 **0 字节** 的 `r4/events.sqlite3`（无 events、无 terminal、无 handshake）。
- 三臂 `ready` 时间与 deadline 串行关系：

| arm | ready (monotonic ns) | deadline (monotonic ns) | 结果 |
|---|---:|---:|---|
| ctl_s0 | 89773289732451 | 89913158989186 | train rc=0, publisher rc=0, terminal ok |
| n5_s0 | 89925068694912 | 90064937951647 | train rc=0, publisher rc=0, terminal ok |
| ctl_s1 | 90076789945995 | 90216659202730 | train rc=-11, publisher rc=-15, terminal invalid |
| n5_s1 | — | — | not_started |

### 2.2 固定输入与配置差异

独立复核以下值：

- bag：`output/s6_iso/derived_w1.bag`，实际 SHA256 `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1`，与 commands/identity 中记录一致。
- identity split：`output/s6/tmr_preflight/m2v/identity/identity_split.json`，SHA256 `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f`，匹配预注册。
- 预注册文件：SHA256 `e5194f6da63cbdeaccd0c67bb137c790b9cc760b644e32298e7fc4fc25ed2aa6`，与报告一致。
- deadline offset：`139.869257 s`；服务窗 `W=[ready+5 s, deadline)`，长度 `134.869256735 s`，两 seed 的 ctl/N5 定义相同。
- 同 seed 配置差异：仅 `provider_new_frame_priority_n`（0 vs 5）及声明的运行标签/输出路径；跨 seed 差异为 `seed` 及路径。`commands.json`/`slam_cfg.json` 的共享 flags 一致。

### 2.3 启动尝试 1

- `execution/ros_env.txt`：`ROS_HOSTNAME=localhost`；`execution/ros_env_attempt2.txt`：`ROS_HOSTNAME=<unset>`。
- `gs_env` 确实无 `netifaces`（`ModuleNotFoundError`）。
- attempt 1 的 `runs/ctl_s0/r4/events.sqlite3` 事件数 **0**；`measurement_attempts.jsonl` 0 行；publisher rc=1，错误为 `no backend subscriber for ['cloud','odom','rgb'] within 30.0s`。
- 该次没有优化迭代，也没有 terminal 质量结果。将其作为启动错误纠正、而非 N5 质量样本，符合任务边界。

---

## 3. seed0 逐图独立复算

直接从两臂 terminal `measurements.csv` 读取 `psnr`，按 `image_md5` 取交集；未按分数筛选，未插补。

| 指标 | 复算值 |
|---|---:|
| ctl_s0 measured/attempted | 58 / 58 |
| n5_s0 measured/attempted | 51 / 51 |
| 共同 `image_md5` | 16 |
| ctl-only / n5-only | 42 / 35 |
| ctl missing / n5 missing | 0 / 0 |
| rejected | 0 / 0 |
| duplicate md5 / non-test rows | 0 / 0 |
| 逐图 gain 均值 | -0.349658 dB |
| 逐图 gain 中位 | -0.306977 dB |
| min / max | -2.383489 / +1.876302 dB |
| 正 / 负 | 6 / 10 |

逐图复算如下（`frame_uid` 为 **ctl_s0 本地值**；n5_s0 的 frame_uid 另列，原因见 §8.1）：

| ctl uid | n5 uid | md5 前 8 | ctl PSNR | N5 PSNR | gain dB |
|---:|---:|---|---:|---:|---:|
| 0 | 0 | 220736c5 | 14.3553 | 13.9856 | -0.3697 |
| 7 | 7 | da8e9b55 | 14.1825 | 14.1442 | -0.0383 |
| 38 | 37 | b1eb430f | 13.4801 | 12.9411 | -0.5391 |
| 240 | 243 | 66663a17 | 14.4221 | 14.5897 | +0.1676 |
| 244 | 247 | 9921f90b | 14.0963 | 13.8520 | -0.2443 |
| 256 | 260 | 49420508 | 16.3607 | 13.9772 | -2.3835 |
| 281 | 284 | 685cf458 | 15.3892 | 16.3562 | +0.9670 |
| 302 | 303 | 8de63419 | 15.7228 | 15.9540 | +0.2312 |
| 341 | 344 | 8e7a1578 | 11.6964 | 12.4778 | +0.7814 |
| 353 | 356 | da985087 | 13.1619 | 15.0382 | +1.8763 |
| 410 | 410 | 534aa309 | 18.0817 | 16.9809 | -1.1008 |
| 411 | 411 | d5170e29 | 18.1404 | 16.1285 | -2.0119 |
| 412 | 412 | a9bbe8ff | 18.5999 | 16.7353 | -1.8646 |
| 414 | 414 | 8c500e7e | 18.2534 | 17.1240 | -1.1294 |
| 416 | 416 | 687ea5b0 | 17.2245 | 16.0894 | -1.1352 |
| 428 | 428 | d5fa6890 | 13.2506 | 14.4493 | +1.1988 |

复算值与 `analysis.json`、`analysis.md` 及报告表一致（四舍五入范围内）。

### 3.1 边界说明（不改预注册判定）

- seed0 的 16 个共同样本满足预注册最低线 ≥8，但只占 ctl 58 的 27.6%、N5 51 的 31.4%；这是两臂运行期实际接纳 test 身份的交集，不是按分数挑选，但存在接纳时点带来的选择性。
- 小型派生复算（仅用于说明不确定性）：均值 95% t 区间约 `[-0.9963, +0.2970] dB`；中位数 bootstrap 95% 区间约 `[-1.1294, +0.3715] dB`。区间包含 0，也未排除 +0.2 dB，因此“seed0 点估计为负、未达 +0.2 dB”成立，但“N5 已被证明导致质量下降”或“N5 已被证明无效”都不成立。
- 预注册是固定阈值规则，不是显著性检验；`quality_pass=false` 直接由 seed0 中位未达 +0.2 dB、seed1 无配对、两 seed 方向不一致决定。

---

## 4. seed1 与停止规则

- ctl_s1：terminal CSV 50 行、50 个唯一 `image_md5`，但 terminal 不可采纳。
- n5_s1：0 行，`missing_terminal_manifest`、`terminal_events:missing_file:events.jsonl`、R4 ledger 缺失；`run_result.json` 记 `not_started=["n5_s1"]`。
- 共同身份 0；无合法 ctl/N5 配对，无法计算 seed1 中位。报告没有把 ctl_s1 的 50 张图当作 seed1 完整证据，正确。

### 4.1 ctl_s1 terminal 非法性

`manifest.json` / `analysis.json` 的失败项与复算一致：

- `overrun_contaminated=true`
- `map_mutation_after_deadline=true`
- `map_mutations` 716 条，其中 1 条 `pointcloud_extend`：
  - start `90216633981349`，deadline `90216659202730`：deadline 前 **25.22 ms** 开始；
  - completion `90216692118290`：deadline 后 **32.90 ms** 完成；
  - `map_epoch_before=1351`，`map_epoch_after=1352`。
- `out_of_bounds_completions=[]`；`no_r4_completion_after_deadline=true`；`receipt_status=complete`，`receipt_count=623`；`snapshot_completed` 存在。
- 因此失败点是“跨截止地图变更/overrun 污染”，不是 receipt 或跨截止完成计数。按预注册 fail-closed，ctl_s1 不能作为 seed1 对照。

### 4.2 SIGSEGV 与收尾时序

- `run_result_ctl_s1.json`：`train_rc=-11`，`status=train_failed`，`publisher_rc=-15`，`handshake.reason=missing handshake_report.json`。
- dmesg 复核到：`python[512815]: segfault at 11 ... in libpthread-2.31.so`，uptime `90220.922618 s`；无 OOM-killer 记录。
- terminal capture `90219406720768`（deadline+2.748 s）；R4 `run_end` `90220155755199`（deadline+3.497 s）。
- 相对 dmesg：capture 后约 **1.516 s**、R4 close 后约 **0.767 s**。即 SIGSEGV 在 terminal 捕获与 R4 close 之后的解释器/线程收尾阶段，不是优化窗内 OOM。
- 报告对“SIGSEGV 是 train_failed 原因、publisher 被立即停止、handshake 缺失是后果”的表述成立。

---

## 5. terminal 证据逐项复核

### 5.1 ctl_s0 / n5_s0

| 字段 | ctl_s0 | n5_s0 |
|---|---|---|
| terminal CSV 行数 / 唯一 md5 | 58 / 58 | 51 / 51 |
| 非 `split=test` 行 | 0 | 0 |
| 重复 md5 / 缺 md5 | 0 / 0 | 0 / 0 |
| 同一 `snapshot_digest` | `1d2eb536…f54c2` | `a4536278…dfa4` |
| `map_epoch` | 1328 | 1367 |
| capture − deadline | +2.622 s | +2.573 s |
| target / admitted / consumed progress | 139.828231 s / 同 / 同 | 139.828231 s / 同 / 同 |
| `target_label` | `actual_consumed_watermark_not_target_140` | 同 |
| `n_supported` | 58 | 51 |
| `receipt_status` / `receipt_count` | complete / 631 | complete / 662 |
| `receipt_invalid` | [] | [] |
| `out_of_bounds_completions` | [] | [] |
| `overrun_contaminated` | false | false |
| `map_mutation_after_deadline` | false | false |
| deadline 前 `accept_test` | 58/58 | 51/51 |
| deadline 后 `optimizer_completed` | 0 | 0 |
| `snapshot_completed` / `snapshot_missing` | 1 / 0 | 1 / 0 |

补充复算：

- 每个被评分 `frame_uid` 均能在 R4 中找到 deadline 前的 `accept_test`；两臂均无缺失、无迟到。
- 每个 CSV 行共享同一 `snapshot_digest`，等于 manifest；每行 `map_epoch` 等于 manifest；每行 `capture_monotonic_ns >= common_deadline_monotonic_ns`。
- terminal 的 `target_progress_sec`/`admitted_progress_max`/`consumed_progress_max` 三者一致，取实际 consumed watermark（139.828231 s），不是 140.0；`target_label` 明确标注。
- 旧 `D_terminal`/`strict_same_budget_quality_adopt` 在 terminal-only 下结构上不适用；报告没有用它作为采纳依据，也没有因此跳过 receipt/digest/跨截止/接受时间检查。这一点成立。

### 5.2 ctl_s1

- digest/epoch/capture 本身可解析，receipt complete（623），`out_of_bounds_completions=[]`，`no_r4_completion_after_deadline=true`，`snapshot_completed` 存在。
- 但 `overrun_contaminated=true` 与 `map_mutation_after_deadline=true` 使 `terminal.ok=false`；报告没有将其“修复”为可用终点。正确。

---

## 6. 服务窗与报告项

### 6.1 服务窗计数

`W=[ready+5 s, deadline)`，两臂窗口长度相同（134.869257 s）。独立从 R4 `events.sqlite3` 复算：

| seed / arm | accept_train | 窗内 optimizer_completed | 完成速率 Hz | 相对 ctl |
|---|---:|---:|---:|---:|
| seed0 ctl | 354 | 604 | 4.478411 | — |
| seed0 N5 | 361 | 622 | 4.611874 | accept 101.98%，rate 102.98% |
| seed1 ctl | 362 | 594 | 4.404265 | — |
| seed1 N5 | 0（未启动） | 0 | — | 不通过 |

- seed0 两臂 `ready`/`deadline_bound`/`run_end` 完整，窗口未提前结束，`overrun_completed=[]`，`service_ok=true`；两项 95% 门均通过。
- seed1 N5 缺 ledger/窗口未完成，`service_ok=false`；整体 `service_pass=false`。缺项即 false，未插补。
- 服务门只检查 accept_train 与 completion rate；首次更新/预览没有被偷换为采纳门。

### 6.2 报告项（非采纳门）

独立复算与报告一致：

| arm | 首次有效更新 95%/1 s（分子/分母） | 比例 | 预览 p10_hz / max_gap_sec |
|---|---|---:|---|
| ctl_s0 | 12/352 | 3.41% | 0.0 / 39.352005 |
| n5_s0 | 50/358 | 13.97% | 0.0 / 20.327271 |
| ctl_s1 | 19/358 | 5.31% | 0.0 / 25.505709 |
| n5_s1 | unmeasured | — | unmeasured |

这些是报告项，不是本轮采纳门；报告已明确标注，未把“未达 95%”或“未达 2 Hz”写成新的质量结论。

---

## 7. 机制证据

从 R4 `accept_train` 与 deadline 前 `optimizer_completed` 按 occurrence join：

| arm | accepted train | 0 次 | 1–4 次 | ≥5 次 | ≥5 比例 | zero 比例 |
|---|---:|---:|---:|---:|---:|---:|
| ctl_s0 | 371 | 254 | 50 | 67 | 18.1% | 68.5% |
| n5_s0 | 378 | 259 | 1 | 118 | 31.2% | 68.5% |
| ctl_s1（仅描述） | 379 | 261 | 46 | 72 | 19.0% | 68.9% |

- 复算分布与报告完全一致（ctl_s0 `{0:254,1:5,2:1,3:13,4:31,5:18,6:23,7:8,8:10,9:4,10:2,15:1,23:1}`；n5_s0 `{0:259,3:1,5:72,6:39,7:5,9:1,13:1}`）。
- 从分布上看，N5 主要是把原本 1–4 次完成的帧推过 5 次线（1–4 从 50 降到 1，≥5 从 67 升到 118），而 **零完成帧比例几乎不变**（68.5% vs 68.5%）。这只是机制描述，不能声称“每帧补到 5”，也不能把该机制差异单独当作质量收益。
- 报告中的 371/378 是全部 accept_train occurrence（含 ready 后前 5 s 内 17 个早接纳帧）。若严格只取服务窗 `W` 的 accept_train，ctl 为 354、≥5 64（18.1%），N5 为 361、≥5 112（31.0%）；方向不变。建议在报告中注明分母是“全部 accept_train”还是“服务窗 accept_train”。
- `[N5] provider_priority_stats {"attempted":19,"completed":8,"n":28,"quota":5}` 与日志一致；`loss_log.csv` 的 `budget_tag`：n5_s0 `provider_priority` 67/70（95.7%），ctl_s0 0/62。均与报告一致。

---

## 8. DEPTH-D 事实边界

从真实 GPU `loss_log.csv` 逐迭代复算（非 CPU 回放）：

| 指标 | ctl_s0 | n5_s0 | ctl_s1 |
|---|---|---|---|
| `lidar_valid_pixels` 非零行 | 62/62 | 70/70 | 66/68 |
| `lidar_valid_pixels` min/median/max | 7 / 297.5 / 1597 | 56 / 257.5 / 1287 | 0 / 297 / 1287 |
| `lidar_depth_dt` 非零行 / max | 1 / 0.0201 s | 2 / 0.0302 s | 1 / 0.0201 s |
| `depth_detection_valid_pixels` 非零行 | 62/62 | 70/70 | 66/68 |
| `dynamic_candidate_points` 非零行 / max | 55/62 / 669 | 68/70 / 521 | 58/68 / 525 |
| `confirmed_dynamic_voxels` 非零行 / max | 0 / 0 | 0 / 0 | 1 / 1 |
| `voxel_cells` 非零行 / max | 62/62 / 788 | 70/70 / 931 | 68/68 / 727 |
| `dynamic_voxel_frontend_safe` | 0/62 | 0/70 | 0/68 |
| `source_to_publish_latency_sec` | ~6.0196×10⁷ | ~6.0196×10⁷ | ~6.0196×10⁷ |

据实结论：

- 深度绑定修复后，真实 GPU 上 `lidar_valid_pixels`、`depth_detection_valid_pixels`、`dynamic_candidate_points` 确实出现非零值，不再像 DEPTH-D 诊断时全零。
- 但 `confirmed_dynamic_voxels` 基本仍为 0（仅 ctl_s1 一行 max=1）；`voxel_cells` 非零只说明体素工作集存在，不等于已确认动态体素。
- stdout 中 358 条 `[dynamic_voxels]` 发布全部为 `publishing empty clear cloud`；`dynamic_voxel_frontend_safe` 全 0；`source_to_publish_latency_sec` 仍在 6.02×10⁷ s 量级。**第二时钟门未修，不能由“发布了消息/开关打开”推导动态发布闭环或动态地图正确。**

---

## 9. 资源、OOM 与异常

| 指标 | ctl_s0 | n5_s0 | ctl_s1 |
|---|---:|---:|---:|
| terminal `n_gaussians` | 33303 | 37573 | 38248 |
| R4 `n_gaussians` max | 38171 | 38359 | 38248 |
| RSS max | 1509.4 MB | 1515.8 MB | 1498.0 MB |
| CUDA allocated max | 150.5 MB | 137.6 MB | 136.6 MB |
| CUDA reserved max | 941.6 MB | 549.5 MB | 801.1 MB |
| CUDA peak allocated | 261.1 MB | 240.9 MB | 242.7 MB |
| R4 整卡 1 Hz 采样峰值（自报） | 2.461 GB | 2.072 GB | 2.316 GB |
| R4 采样数 | 135 | 135 | 136 |

- 外部 `execution/gpu_1hz.csv`：542 样本，09:36:39–09:45:41；`memory.used` 1224–2417 MiB / 6144 MiB，`utilization.gpu` 1–60%，温度 38–52 °C，功耗 17.25–51.44 W，SM clock 210–2010 MHz。
- 该 1 Hz 整卡采样是**采样下界**，不是真实峰值，也不能归因到单个 arm；报告的标注正确。
- ctl_s0、n5_s0 无 OOM；ctl_s1 无 OOM-killer，终止原因是收尾阶段 SIGSEGV。dmesg 复核与报告一致。
- 非阻断观察：stdout 中 ctl_s0/n5_s0 的收尾阶段存在 `sqlite3.ProgrammingError: Cannot operate on a closed database` 回调 traceback（457 行），发生在训练循环结束/R4 close 之后；两臂仍 rc=0，terminal 已捕获，不改变本轮结论。报告可在“异常”处补一句说明，但不是必要勘误。

---

## 10. 源码与旧结果边界

- `execution/source_baseline.sha256` 的 12 个文件逐一 `sha256sum -c` 全部通过；`train_slam.py`、`scene/__init__.py`、`scripts/tm_n5_runner.py` 等与开工基线一致。**本轮没有源码改动，不需要新的 task-only source patch。**
- `config_baseline.sha256` 校验通过；正式 attempt 的 per-arm `slam_cfg.json` 与 prepare 配置的差异仅为声明的 seed/N/路径/标签。
- `analysis.json` 的 per-seed 原始路径全部指向正式 attempt，不读取 `runs/` 的启动尝试 1；`runs_root_source=run_result:latest_attempt_root`。
- 在本轮 analysis/report 中未发现把旧 M2V/SCALE-V/G/D 结果当作 N5 证据，也未发现旧失败被追认通过。未回填旧结论。

---

## 11. 报告可接受范围

以下报告内容在独立复算后**可以接受**：

1. ctl_s0、n5_s0 完成，train/publisher rc=0，terminal `ok=true`；ctl_s1 `train_failed`（SIGSEGV），n5_s1 `not_started`；attempt 与原始证据保留。
2. seed0 共同 16 个 test 身份；逐图 gain 均值 -0.3497 dB、中位 -0.3070 dB；6 正 10 负；未达 +0.2 dB。
3. seed1 无合法 ctl/N5 配对；ctl_s1 的 50 张图不能作为 seed1 完整证据。
4. seed0 服务窗 accept_train 354/361（101.98%）、完成 604/622（102.98%），满足 95%；seed1 N5 缺失使整体 `service_pass=false`。
5. `quality_pass=false`、`protocol_pass=false`、`service_pass=false`、`quality_adopt=false`。
6. 首次更新/预览报告项数值与 `analysis.json` 一致，且被明确标注为非采纳门。
7. 机制上 ≥5 完成比例 18.1%→31.2%（seed0），但不能单独作为质量收益；零完成比例仍约 68.5%。
8. DEPTH-D 后 `lidar_valid_pixels`/候选/体素非零，但 `confirmed_dynamic_voxels` 基本 0、发布仍空清云；不能声称闭环。
9. 资源值是 1 Hz 采样下界；无 OOM；ctl_s1 终止原因是收尾 SIGSEGV。

以下报告内容**不能接受为结论**：

- “四跑全部完成”或“seed1 有合法质量对照”。
- “N5 质量优于 ctl”或“N5 已被证明有效/无效”。本轮只有 seed0 16 个共同样本，seed1 缺失；seed0 点估计为负但区间包含 0，不能证明总体有效或有害。
- “动态发布闭环/动态体素确认正常/第二时钟门已修”。
- 把启动尝试 1 当作 N5 机制失败或正式质量样本。
- 把首次更新 95%/1 s 或预览 2 Hz 当作本轮新增采纳门。

---

## 12. 具体必要勘误与非阻断说明

以下 1–5 项不改变数值或 `quality_adopt=false` 裁定，但会影响身份/口径的可读性，建议在报告中修正；第 6 项只是完整性补充，不是必要勘误：

1. **`frame_uid` 必须标注为 ctl_s0 本地值，或同时列出两臂值。**  
   16 个共同 `image_md5` 中有 9 个在 ctl_s0 与 n5_s0 的 `frame_uid` 不同（例如 md5 `b1eb430f`：38 vs 37；`49420508`：256 vs 260；`685cf458`：281 vs 284）。预注册的配对键是 `image_md5`，不是 `frame_uid`；报告表只列一列 `frame_uid`、身份列表又写成 `frame_uid:md5`，容易被误读为同一 frame_uid。数值与 16 个共同身份不变。
2. **“四跑按预注册串行启动”应改为“按预注册顺序串行调度；前三臂实际启动，n5_s1 未启动”。**  
   目前只有 ctl_s0/n5_s0/ctl_s1 实际运行；n5_s1 是 `not_started`。报告其他位置已明确，但“可以声明”处的措辞应一致。
3. **“attempt 内 `commands.json`”路径应修正。**  
   正式 attempt 根下没有 `commands.json`；完整 argv 在 `execution/attempt2_commands.json`，per-arm 配置在 `attempts/.../<arm>/slam_cfg.json`。
4. **n5_s1 的 `r4/events.sqlite3` 是 0 字节占位文件。**  
   报告说“没有 R4 运行产物”在语义上正确；建议注明“存在 0 字节 sqlite 占位，无 events/ledger”，避免读者把文件存在误读为 R4 已打开。
5. **机制分母口径需注明。**  
   371/378 是全部 accept_train occurrence（含 17 个 ready+5 s 前的早接纳帧）；若只取服务窗 `W`，n5_s0 ≥5 为 31.0%（112/361），zero 为 68.7%，ctl_s0 仍为 18.1%。报告当前 31.2% 与“服务窗”无关，建议加一句分母定义；不改变机制方向。
6. **报告可补一句收尾异常说明。**  
   stdout 有 457 行 `sqlite3.ProgrammingError: Cannot operate on a closed database`（训练循环结束后），不是 OOM，也不是 ctl_s0/n5_s0 的终止原因；ctl_s1 的终止原因是 SIGSEGV。该补充只影响“异常是否如实”的完整性，不影响结论。

不建议把上述勘误扩大为新审计项；它们都是标注/路径/口径层面的修正。

---

## 13. 下一研究方向建议（本轮不执行、不要求自动重跑）

1. **若继续 N5，先写新预注册；不要复用本轮 attempt，也不要补跑 n5_s1。**  
   本轮已按 fail-closed 停止，补跑会破坏“首臂失败停止”的规则；任何新规则都应在新预注册中明确。
2. **优先解决两个协议边界，而不是直接扩大样本：**
   - `pointcloud_extend` 跨越 deadline：在 terminal snapshot 前 quiesce/join provider 的 map mutation，或在新预注册中定义可审计的 mutation cutoff；不能让“terminal 已捕获”与“deadline 后地图仍在变”并存。
   - 收尾 SIGSEGV/ handshake 缺失：terminal 与 R4 close 已完成后才崩溃，但仍导致 `train_failed` 与 handshake 缺失。若未来要把“训练窗完整、terminal 已捕获、收尾崩溃”视为可采纳，必须在新预注册中明确其证据边界；本轮不应追认。
3. **提高配对样本量/稳定性。**  
   本轮 ctl 58 vs N5 51，只有 16 个共同 test；虽然满足 ≥8 的工程线，但统计力有限。可研究在 terminal 评测中固定一份按 `image_md5` 预注册的 test 渲染清单（不按分数选），或使两臂 test 接纳更稳定，以减少“运行期接纳交集”对配对的影响。该变更必须在新预注册中冻结，不能看到本轮分数后改。
4. **机制上先解释“零完成”而非只追求 ≥5。**  
   N5 把 1–4 次完成的帧推过 5 次线，但零完成比例仍约 68.5%；说明优先级没有覆盖大多数欠账帧，或这些帧在窗口内未被选中/已逐出。下一轮应区分“未被选中”“已逐出”“选中但未完成”，再决定 N 值、窗口或配额；不要仅凭 ≥5 比例宣称质量收益。
5. **DEPTH-D 单独推进。**  
   当前证据只支持“前端投影/候选/体素工作集非零”，不支持动态发布闭环。下一步应修第二时钟门并以非空动态云发布/确认体素为验收，而不是用发布开关或候选计数代替。
6. **质量方向的上限判断。**  
   seed0 的点估计为负且未达 +0.2 dB，但 n=16、区间含 0，不能据此断言 N5 有害。若目标是质量提升，建议先做更低成本的机制/覆盖诊断，再决定是否值得新的四跑；本轮不授权也不要求重跑。

---

## 14. 最终限定裁定

**本轮真实执行、seed0 负向点估计、ctl_s1 失败停止、n5_s1 未启动、`quality_adopt=false` 均成立。**  
**报告的核心计数、身份配对、terminal 合法性、服务窗和机制/DEPTH-D/资源事实在独立复算后可接受；需要修正的是 `frame_uid` 本地性标注、四跑措辞、commands 路径、n5_s1 占位文件、机制分母口径等非阻断勘误。**  
**科学边界：本轮不能证明 N5 有效，也不能证明 N5 无效；不能把 ctl_s1 当作 seed1 合法对照，不能声称动态发布闭环，也不能把启动尝试 1 混为质量样本。**
