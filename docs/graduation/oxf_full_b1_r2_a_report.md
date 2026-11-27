# OXF-FULL-B1-R2 — 交件 A 报告（R4 生产者→FIX 梯度名册消费者 CPU 闭环核验）

2026-11-19 UTC · 角色：Coder · 范围：仅交件 A（未执行交件 B，未启动 GPU / ROS 回放 / 训练，未修改核心或冻结基线）。

## 1. 结论与边界声明

- **状态**：`CPU_PASS`（`141/141` 项 CPU 核验通过，`CUDA_VISIBLE_DEVICES=''`，进程起止 `torch.cuda.is_initialized() == False`）。
- **Producer 核验结论**：当前 CPU-FIX / B1 工作副本与 `integration/source/repo` 实际生产者已完整供给 R4 身份与验证链所需字段，**无需修改生产者或上报接口缺口**：
  - `utils/causal_replay.py::_replay_occurrence` 在真实 release 时通过 `FlowLedger.new_occurrence('rgb')` 生成局部唯一 `occurrence_id`，写入 `rgb_replayed`（`domain='replay'`、`topic='rgb'`、`source_uid`、`source_time`、`replay_recv_ts`）并将 `flow_occurrence_id` 写入 keyframe。
  - `oxf_full_b1/workcopy/scene/__init__.py`（`_keyframe_to_camera`、`CameraProvider._ingest_loop_impl`、`_append_accepted_camera`）复制 `flow_occurrence_id` 与 `oxford_source_uid`，在通过 train/bypass gate 后发出 `accept_train`。
  - `oxf_full_b1/workcopy/train_slam.py`、`scene/gaussian_model.py`（`optimizer_step`、`claim_optimizer_receipt`）与 `utils/tmr_flow.py`（`FlowLedger.gpu_completed`、`close`）依次发出 `selected`、`optimizer_step_verified`、`optimizer_completed` 与 `run_end`，并导出 `events.jsonl` 与 `integrity_service.json`。
- **CPU 同步桩边界（明确标注）**：
  - 本次验证在 `CUDA_VISIBLE_DEVICES=''` 下，仅对 `FlowLedger.gpu_completed` 内的 `torch.cuda.Event().record(...)` / `.synchronize()` / `torch.cuda.current_stream(...)` 与 `scene/cameras.py` 中的 `.cuda()` 张量搬运注入受控 CPU 替身（**explicitly mocked CUDA synchronization**），使真实 `GaussianModel.optimizer_step`、`claim_optimizer_receipt` 与 `FlowLedger.gpu_completed` 主体逻辑在 CPU 上实际执行。
  - 真实生产者每次 `optimizer_completed` 仅绑定单个 camera participant（`len(participant_occurrence_ids) == 1`）；合成多 participant fixture 仅检验消费者合同扩展，不宣称现有生产者实测多相机。
  - 真实 CUDA 同步耗时、GPU 锁竞争与运行末真实梯度仍留待已批准运行期的 `r4/events.sqlite3` / `events.jsonl` 账本判定。

## 2. 消费者缺陷修复（`oxford_eval_prepare.py::b1_gradient_roster`）

对照 `docs/arch/oxf_full_b1_r2_landing.md` 检查 R1 候选 `b1_gradient_roster`，修复了以下 6 项消费者缺陷（零 `torch`/`CUDA` 引入，保留原有 `b1-grad-roster` CLI 与输出兼容键）：

1. **禁止字典静默覆盖（重复/冲突检测）**：新增 `_load_b1_replay_index` 与索引冲突追踪，拒绝 replay manifest 重复 `source_uid`、重复 `rgb_replayed` / `accept_train`（同一 `occurrence_id`）、同一 `source_uid` 关联多个不同 `occurrence_id`，以及单条 `optimizer_completed` 内重复 `participant_occurrence_ids`。
2. **强制 `accept_train` 存在与互斥**：不再允许 `accept_train` 缺失；拒绝任何带有 `accept_test`、`policy_reject`、`drop_full` 或 `flush` 终态的 occurrence 进入梯度名册。
3. **验证链与验签一致性（`_verify_verification_event`）**：校验 `optimizer_verification_event_id` 指向真实 `optimizer_step_verified`，核对 `completion_evidence == 'cuda_event_synchronize'`、`step_token` 唯一性与一致性、`iteration` / `participant_occurrence_ids` / `selection_event_ids` 精确对齐，以及 `light`（`--b8_light_r4_audit`）与全量摘要模式各自的不变量（全量模式要求 `changed is True` 且前后 SHA-256 摘要不同且非空）。
4. **Selection 对齐与因果单调顺序**：要求 `participant_occurrence_ids` 与 `selection_event_ids` 非空且长度一一对应，`selected.occurrence_id` 与 `iteration` 匹配，并强制事件序列与时间戳满足 `rgb_replayed < accept_train < selected < optimizer_step_verified < optimizer_completed`，且 `rgb_update_seq` 严格递增不重复。
5. **跨期 / 旧 replay 混用与 checkpoint 截止校验**：除拒绝 `global8` 目录外，新增 `rgb_replayed.replay_recv_ts` 与 FIX replay NPZ `recv_ts` 的一致校验（实测 `global8` 与 `FIX` 对同一重叠 UID `cam0:1710256665.328850535` 拥有相同 `image_md5` 与 `header_ts`，仅 `recv_ts` 不同：`1794558312.385133` vs `1795055008.153552`）；同时解析 `--checkpoint`（`terminal_*.pth`）与 `--r3-terminal` 的 `iteration` / `rgb_update_seq` 截止上界，拒绝越界事件。
6. **R4 账本 Close 状态门控（`_load_r4_ledger`）**：明确检查 `events.jsonl` 存在性、`event_id` 连续（`1..N`）、`tmr-r4-flow-v1` / `host_monotonic_ns`、`run_end` 事件及同目录 `integrity_service.json`（存在 `events.sqlite3` 时必须伴随无错误 `integrity_service.json`）。对中断残留的纯 `events.sqlite3`（或无 `run_end` 的 `selected`-only 账本）默认 `SystemExit` 拒绝；即使开启 `--allow-unclosed-audit` 也仅只读审计并固定输出 `ledger_closed=False`、`gradient_attribution_closed=False`、`status='not_measured'`。

此外，载荷汇总明确分列：`total_optimizer_completed_events`、`effective_optimizer_completed_events`、`non_effective_optimizer_completed`、`total_participant_slots`、`resolved_participants`、`unique_gradient_cameras`、`missing_or_empty_participants`、`unresolved_occurrences`、`identity_conflicts`、`verification_or_chain_errors`、`missing_verification_events`、`missing_accept_train`、`missing_or_invalid_selection`、`order_violations`、`stale_epoch_or_replay_mismatches`、`post_checkpoint_events`、`skip_events_by_reason` 与 `ledger_closed`。

## 3. 可运行 Fixtures 与测试证据

测试套件：[verify_b1_r2_a_producer_roster.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_a_producer_roster.py)

- **T0 (`build_b1_workcopy.py --check`)**：工作副本与 `oxf_b1_workcopy.patch` 一致。
- **T1（真实 Producer + Mocked CUDA Sync → FIX 小样本 Join，全量摘要 + Light 审计双模式）**：
  - 使用从真实 FIX replay（`20261119T_oxf_ram_fix/replay`）硬链接的 25 个 keyframes + 4 个 pointclouds 子集，经真实 `CausalReplayBridge` → B1 工作副本 `CameraProvider` → 真实 `FlowLedger` → CPU `GaussianModel.optimizer_step` → 真实 `FlowLedger.gpu_completed`（CPU sync 替身）→ `FlowLedger.close()` → CLI `oxford_eval_prepare.py b1-grad-roster`。
  - 验证了 `gpu_completed` 可 JSON 序列化字段与 5 类真实 `skip` 失败路径（缺 receipt、非有限 loss、重复消费同一 receipt、participant 不匹配、零有效梯度、`changed=False`）。
  - 验证了同 UID 多次更新聚合（6 次有效更新归并至 5 个唯一 `source_uid`）及 `source_uid`、`header_ts`、`replay_recv_ts`、`image_md5`、`w2c`、`fx/fy/cx/cy` 与真实 FIX NPZ 逐项精确对齐。
- **T2（多 participant 消费者合同）**：3-participant 单步闭合通过；同一步内重复 participant `[occ1, occ1]` 与 `selection_event_ids` 长度不匹配均拒绝。
- **T3（重复同 UID 与冲突 occurrence）**：同 occurrence 多次迭代通过；重复 `rgb_replayed` 不覆盖字典且判冲突；两不同 occurrence 争抢同一 `source_uid` 判冲突拒绝。
- **T4（空缺 / 缺链 / 乱序 / 未关闭账本）**：空/None participant、缺失 `accept_train`、缺失 `optimizer_step_verified`、缺失/不匹配 `selected`、`monotonic_ns` 乱序、非有限 `optimizer_completed`、纯 `events.sqlite3` 未 close 账本、无 `run_end` 的 `selected`-only 账本全部拒绝闭合（`gradient_attribution_closed=False`）。
- **T5（Held-out / Unknown 拒绝）**：`in23`、`out105`、`unknown` UID 及 `accept_test` 泄漏事件均触发 `SystemExit` 拒绝。
- **T6（旧期 / 旧 replay 混用与截止）**：直接传入 `global8` 目录拒绝；`global8` R4 账本（`recv_ts` 差异）混查 FIX replay 拒绝；越过 `terminal_000002.pth` 或 `r3_terminal` 的 `iteration` / `rgb_update_seq` 拒绝；重复 `step_token` 与非单调 `rgb_update_seq` 拒绝。
- **T7（R1 脚本盘点与旧接口兼容）**：
  - [prepare_b1_r1.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py)、[train_b1_r1.sh](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/train_b1_r1.sh)、[b1_leak_watchdog.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/b1_leak_watchdog.py)、[b1_tls_prepare.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/b1_tls_prepare.py) 所引用的配置文件、guard、split、official 128 manifest、candidate configs、TLS PCD/GT 与 FIX replay 路径均存在；`train_b1_r1.sh` 中全部 39 个 `TRAIN_ARGV` flag 均在工作副本 `train_slam.py` / `arguments/__init__.py` 中受支持。
  - `b1_leak_watchdog.LeakWatchdog` 在 CPU SQLite 泄漏测试中实时捕获 `accept_test_emitted`；`b1_tls_prepare._fix_source_last` 返回 `1710257026.4747427`。
  - 注：`output/cross_dataset/oxford_spires/geometry_b1_360s/` 当前尚未生成（因 `prepare_b1_r1.py` / `b1_tls_prepare.py` 尚未执行，留待交件 B/准备阶段按需构建）。
  - 旧入口 `oxford_eval_prepare.admitted_from_probe` 兼容核验通过（`n=40`）。

## 4. 文件清单与代码健康检查

- **修改**：[cross_dataset/oxford_spires/oxford_eval_prepare.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxford_eval_prepare.py)
- **新增**：
  - [cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_a_producer_roster.py](file:///home/zcyf/Project/2d-gaussian-splatting/cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_a_producer_roster.py)
  - [docs/graduation/oxf_full_b1_r2_a_report.md](file:///home/zcyf/Project/2d-gaussian-splatting/docs/graduation/oxf_full_b1_r2_a_report.md)
- **未改动**：根仓库核心文件（`train_slam.py` 7339 行 / `training()` 3109 行 / 241 flags、`ros_bridge.py` 1319 行、`replay_bridge.py` 967 行、`scene/__init__.py` 2201 行）、`oxf_full_b1/workcopy`、`integration/source/repo`、`output/stage_sota/gs_a6/source/repo`、`20261119T_oxf_ram_fix/replay` 与 `oxford_eval_run.py`。

## 5. CPU 复现命令

```bash
CUDA_VISIBLE_DEVICES='' /home/zcyf/anaconda3/envs/gs_env/bin/python \
  cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_a_producer_roster.py

CUDA_VISIBLE_DEVICES='' /home/zcyf/anaconda3/envs/gs_env/bin/python \
  research/tools/code_metrics.py

CUDA_VISIBLE_DEVICES='' /home/zcyf/anaconda3/envs/gs_env/bin/python \
  research/tools/check_links.py
```
