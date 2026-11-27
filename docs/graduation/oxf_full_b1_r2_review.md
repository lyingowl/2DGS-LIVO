# OXF-FULL-B1-R2 独立只读审查报告（Hydrogen Reviewer）

- **审查日期**：2026-11-20 UTC
- **审查对象**：`OXF-FULL-B1-R2`（`G7`，`OXF-FULL-B1` CPU 评测闭环与防泄漏/预算门控保留候选）
- **独立审查会话**：`95672aa0-aed0-4fbd-89e3-e64e48bad2fa`（`research` 独立只读 Hydrogen 子代理）
- **审查方式**：严格只读代码与清单交叉核验（未修改任何文件，未执行命令、ROS 或 CUDA；前序报告中的 `141/141`、`40/40` 与 Planner 复验 `36/36 exit 0` 系原文引述既有文档记录，本审查核验了对应测试源码、断言强度、桩边界与实际产物文件）

---

## 一、总体结论与放行边界

### 1. R2 CPU 候选闭环结论：**`ACCEPT WITH ERRATA`**
基于对规范/架构输入、核心评测代码、`cross_dataset/oxford_spires/oxf_full_b1/` 全部脚本、三套核验套件及已物化清单文件的逐文件交叉核验，**`OXF-FULL-B1-R2` 同一保留候选在 CPU 代码层面的 A→B 闭环逻辑成立**：
1. **交件 A（生产者→梯度名册）**：真实生产者字段链在 CPU-FIX 工作副本与 `integration/source/repo` 中完整闭环；`oxford_eval_prepare.py::b1_gradient_roster` 已逐项落实 Architect landing 的 6 项消费者修复，保留 `admitted_from_probe` 与旧行为不变；`verify_b1_r2_a_producer_roster.py` 对正例与全部规定反例均设有明确非弱断言（明确标注 CPU CUDA-sync 替身边界）。
2. **交件 B（评测端到端与停止门控）**：`oxford_eval_run.py` 与 `oxford_eval_geometry.py` 严格维持旧 `<=128` 默认语义与官方 NVS 128 分母（`in23`/`out105`），以 opt-in 方式支持 `>128` 闭合梯度名册与逐项 NPZ 校对，并隔离 `360s_full_window` 与 `140s_frozen` ROI 及 `not_measured` 输出；`eval_b1_r1.py` / `eval_b1_r1.sh` 落实独立 180s `oxford_guard.py` 进程组与 `LEAK_STOP_ABORT.json` 阻断；`b1_leak_watchdog.py` 落实实时防泄漏止损（exit `86`）。
3. **Architect 返修项与勘误（Errata）**：`eval_b1_r1.sh` 已去除 `--skip-lpips`，`prepare_b1_r1.py` 与 `train_b1_r1.sh` 已改用结构化预算字段检查，`geometry_b1_360s/` 已物化并经 `verify_b1_r2_b_fixups.py` 核验。发现 3 项非阻断性文档/测试覆盖勘误（见第四节）：
   - **Erratum-1**：`oxf_full_b1_r2_b_report.md` 为返修前报告，仍写 `geometry_b1_360s/` 尚未生成且未反映返修后的 `--skip-lpips` 去除与结构化预算校验（Planner 已在 `oxf_full_b1_r2_report.md` 与 `oxf_full_b1_r2_checkpoint.md` 追加段补充说明）。
   - **Erratum-2**：`verify_b1_r2_b_fixups.py` 的 `f3.train_shell_missing_workcopy_exit2`（L216-221）采用内联 `bash -c` 模拟判断而非直接执行 `train_b1_r1.sh`（因 `train_b1_r1.sh` 硬编码 `RUN` 与 ROS/conda `source`），且 `train_b1_r1.sh` 结构化检查对可选遗留字段的非数字字符串走 `except ValueError: return`（L63-66）；另 `prepare_b1_r1.py` 未通过 CLI 直接在临时目录跑通，仅通过源码与输入候选核验。
   - **Erratum-3**：`verify_b1_r2_a_producer_roster.py` T7a（L794-800）以文本匹配核对 `TRAIN_ARGV` 的 39 个 flag，而非真实 `ArgumentParser.parse_args()`；E2（`verify_b1_r2_b_eval_e2e.py` L440）的 CPU dry-run 显式向 `eval_b1_r1.py` 传了 `--skip-lpips` 且使用 140s 下采样 TLS 桩（已在报告与源码注释中诚实标注，且 F1 单独以真实 `LPIPS('vgg')` 本地缓存 CPU 前向补验）。

### 2. 宿主 GPU 启动前边界：**继续保持 `GPU NO-GO`，须先完成全部启动前门控**
CPU 核验通过**不等于**可直接启动 GPU 训练。以下操作必须在宿主启动已批 `480 + 180 s`（≤2 阶段）GPU 预算前完成：
1. **Architect launch-ready 最终签收**：[`oxf_full_b1_r2_checkpoint.md`](../arch/oxf_full_b1_r2_checkpoint.md)（L19）当前仍记录 `NO-GO`，需由 Architect 结合本独立审查意见完成最终 launch-ready 签收。
2. **经授权执行 `prepare_b1_r1.py` 物化运行目录**：当前 `output/cross_dataset/oxford_spires/runs/20261119T_oxf_full_b1_r1/` 尚保持未物化新鲜态（`verify_b1_r2_b_fixups.py` F2 L136）；授权启动前须运行 `prepare_b1_r1.py` 生成工作副本、`release_plan.json`、`r3_manifest.json` 与 `preflight_cpu_report.json` 并确认 `run_id` 与新鲜目录门一致。
3. **私有隔离 ROS master 的启动与清理责任**：`train_b1_r1.sh`（L126-137）要求 `ROS_MASTER_URI` 可达，否则 fail-closed 退出；`prepare_b1_r1.py`（L207-214）只探测可达性而不启动 master。宿主启动前必须显式提供隔离、带端口绑定与退出清理责任的私有 ROS master（严禁停止用户 master 或启动 `rosbag play`）。
4. **仅限已批 `480+180` GPU 运行期验证的真实指标**（CPU 无法替代）：真实 CUDA 锁与事件同步、真实 `r4/events.jsonl` 关闭态与训练末有效梯度相机名册、以及 `LPIPS('vgg')` + 官方 NVS 128 + `>128` 深度导出在真实 GPU 上是否满足 `180 s` 硬限。

---

## 二、逐项审计核验

### 1. 交件 A 真实性与消费者修复核验
- **真实 Producer 身份与验证链核对**：
  - `output/cross_dataset/oxford_spires/integration/source/repo/utils/causal_replay.py`（L296-319 `_replay_occurrence`）：真实 release 时通过 `FlowLedger.new_occurrence('rgb')` 分配 `occurrence_id`，写入 `rgb_replayed`（`domain='replay'`、`topic='rgb'`、`source_uid`、`source_time`、`replay_recv_ts`）并将 `flow_occurrence_id` 写入 keyframe dict（L309）。
  - `cross_dataset/oxford_spires/oxf_full_b1/workcopy/scene/__init__.py`（L215-216 `_keyframe_to_camera`、L579-581 `_append_accepted_camera`、L1001-1016 bypass gate）：将 `flow_occurrence_id` 与 `oxford_source_uid` 复制到 `Camera`，若在 `oxf_gate` + `oxford_split` 下 `split != 'train'` 则在缓存/入列前以 `policy_reject` 拦截；通过后发出 `accept_train`（或 `accept_test`）。
  - `output/cross_dataset/oxford_spires/integration/source/repo/train_slam.py`（L5265-5268、L6190、L6196-6233）、`scene/gaussian_model.py`（L271-355 `optimizer_step` & `claim_optimizer_receipt`）与 `utils/tmr_flow.py`（L233-302 `gpu_completed`、L382-413 `close`）：依次发出 `selected`、`optimizer_step_verified`（light 或 full 模式）、`optimizer_completed`（含 `participant_occurrence_ids=[occurrence(camera)]`、`selection_event_ids=[selection_event_id]`、`optimizer_verification_event_id`、`step_token`、`iteration`、`rgb_update_seq`、`completion_evidence='cuda_event_synchronize'`、`finite_loss`、`effective_gradient`）与 `run_end` + `events.jsonl` + `integrity_service.json`。无需修改 producer。
- **Architect landing 6 项消费者修复逐项核实**（[`oxford_eval_prepare.py`](../../cross_dataset/oxford_spires/oxford_eval_prepare.py)）：
  1. **防字典覆盖与冲突追踪**（L795-824 `_load_b1_replay_index`、L1062-1091、L1207-1213）：拒绝 replay manifest 重复 `source_uid`、重复 `rgb_replayed`/`accept_train`（不覆盖字典且置 `conflicted_occs`）、同一 `source_uid` 绑定多个 `occurrence_id`，以及单条 `optimizer_completed` 内重复 `participant_occurrence_ids`。
  2. **强制 `accept_train` 与终态互斥**（L1112-1113、L1211-1229）：不再允许 `accept_train` 缺失；出现 `accept_test` 立即 `SystemExit`（L1124-1125）；含 `policy_reject`/`drop_full`/`flush` 的 occurrence 一律判冲突拒绝。
  3. **验证链与验签一致性**（L932-966 `_verify_verification_event`）：校验 `optimizer_verification_event_id`、`optimizer_step_verified`、`completion_evidence == 'cuda_event_synchronize'`、`step_token`/`iteration`/`participant_occurrence_ids`/`selection_event_ids` 一致，并分别严格校验 `light` 模式（`parameter_change_verified is False`、无伪造 digest/`changed`）与全量模式（`changed is True` 且前后 SHA-256 不同且非空）。
  4. **Selection 对齐与因果单调顺序**（L1153-1175、L1192-1250）：要求 `participant_occurrence_ids` 与 `selection_event_ids` 非空等长、`selected` 的 `occurrence_id` 与 `iteration` 匹配，并强制 `rgb_replayed < accept_train < selected < optimizer_step_verified < optimizer_completed`（`event_id` 严格递增且 `monotonic_ns` 非降）以及 `rgb_update_seq` 严格递增、`step_token` 全局唯一。
  5. **旧 replay 混用与 checkpoint 截止**（L916-929、L988-992、L1176-1181、L1258-1284）：拒绝 `global8` 目录（L989-990）、拒绝非 `oxford-a6-replay-v1` manifest（L806）、逐项校对 `replay_recv_ts` 与 FIX NPZ `recv_ts`（容差 `1e-6`）及 `header_ts`/`oxford_source_uid`；校对 `--checkpoint` 与 `--r3-terminal` 的 `iteration`/`rgb_update_seq` 上界。
  6. **R4 账本 Close 门控**（L827-913 `_load_r4_ledger`、L1327-1385）：核查 `events.jsonl` 存在、`event_id == 1..N`、`tmr-r4-flow-v1` / `host_monotonic_ns`、`run_end` 及伴随 `events.sqlite3` 的无错 `integrity_service.json`。纯 `events.sqlite3` 或无 `run_end` 默认 `SystemExit`；即便传 `--allow-unclosed-audit` 也固定保持 `ledger_closed=False`、`gradient_attribution_closed=False`、`status='not_measured'`。
- **测试真实性与反例核对**（[`verify_b1_r2_a_producer_roster.py`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_a_producer_roster.py)）：
  - T1（L203-410）驱动真实 `CausalReplayBridge` + 工作副本 `CameraProvider` + 真实 `FlowLedger` + CPU `GaussianModel.optimizer_step` + 真实 `FlowLedger.gpu_completed`（L114-142 `mocked_cuda_sync_stub` 仅替身 `torch.cuda.Event` / `current_stream` 及 L111 `.cuda()`，明确标注为 mocked CUDA synchronization）+ 25 帧真实 FIX 硬链接子集，同时覆盖 full/light 双模式与 6 种真实 `skip` 路径（缺 receipt、nonfinite loss、重复消费 receipt、participant 不匹配、零有效梯度、`changed=False`）及 NPZ 逐项字段校验。
  - T2–T6（L501-785）覆盖多 participant 合同、重复与冲突 occurrence、空缺/缺链/乱序/未关闭 SQLite/selection-only、held-out（`in23`/`out105`）/unknown/`accept_test`、`global8` 目录与 `recv_ts` 混用、checkpoint/R3 截止与复用 token。
  - T7（L787-845）核实旧入口 `admitted_from_probe`（`oxford-o2-admitted-train-v1`）保持兼容。前序交件 A 报告记录该套脚本 `141/141` 通过。

### 2. 交件 B 评测端到端、>128 兼容与防泄漏/守卫核验
- **旧 `<=128` 语义与官方 NVS 128 分母保护**：
  - [`oxford_eval_run.py`](../../cross_dataset/oxford_spires/oxford_eval_run.py)：未传 `--allow-over-128` 时仍于 L477-478 拒绝 `>128`（`budget_cap=128` at L590）；官方 NVS 分母始终来自 `manifest`（128 帧 `in=23 / out=105`，`eval_b1_r1.sh` 不传 `--max-frames`）。传 `--allow-over-128` 时强制校验 `schema == 'oxford-b1-gradient-roster-v1'`、`gradient_attribution_closed is True`、`status == 'ready'` 及 `references` 的 `b1_gradient_roster_verified`（L462-469），拒绝旧 schema 或未闭合名册绕过；逐项校对 `uid_key` 唯一性与排除 `in`/`out` 测试集，并断言 `admitted_exported == len(admitted_entries)`（L519-521）禁止静默截断。另已修复 `colmap_to_online` / `online_to_tls` 为 `None` 时的空指针崩溃（L601-607）。
  - 检查 `oxford_eval_run.py`（L288, L351）与 `eval_b1_r1.py`（L82, L149-150）：`--skip-lpips` 均为 `action='store_true'`（默认 `False`），内部无隐藏跳过逻辑。
- **几何 `>128`、逐项核验、ROI 隔离与 `not_measured`**：
  - [`oxford_eval_geometry.py`](../../cross_dataset/oxford_spires/oxford_eval_geometry.py)：未带 `--allow-over-128` 时保持 `>128` 阻断（L129-130）。带 `--allow-over-128` 时核查闭合 B1 schema 与 B1-verified references（L120-127）。
  - `_verify_roi_domain`（L62-79）禁止 `360s_full_window` 与 `140s_frozen` 的 `reference_trajectory_*.npy` / `tls_roi_*.npy` 资产混用，并校验维度、`rows` 与 `bbox_min`/`bbox_max`。
  - L176-253 逐项校验 `uid` 唯一性、无缺失 `kf_*.npz`、无额外未登记 `kf_*.npz`（L246-250）、`width`/`height`、`uid`、`source_time`、`image_md5`、完整 `3x3 K` 与 `4x4 Twc`。
  - L138-159 与 L264-269：`online_to_tls` / `roi` / 文件缺失或空 TLS 时默认 `SystemExit`，传 `--write-not-measured-on-blocked` 时写 `status='not_measured'`、`metrics=None`（不产出全窗 F1）。
- **独立 180s Guard 与 Watchdog 止损**：
  - [`eval_b1_r1.sh`](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.sh)（L21-47）与 [`eval_b1_r1.py`](../../cross_dataset/oxford_spires/oxf_full_b1/eval_b1_r1.py)（L55-65, L99-183）：前置核验无 `LEAK_STOP_ABORT.json` 且 `leak_watchdog_status.json` 为 `clean`，再于单一 `oxford_guard.py`（`--ready-path "" --hard-sec 180 --work-sec 0 --startup-sec 0 --grace-sec 5`）进程组内执行全套评测，分列 `official_nvs_128`、`geometry_360s_full_window` 与 `geometry_140s_frozen_historical`（`b1_eval_summary.json`）。
  - [`b1_leak_watchdog.py`](../../cross_dataset/oxford_spires/oxf_full_b1/b1_leak_watchdog.py)（L144-357）：以 CPU 只读轮询 `frame_identity_probe.jsonl`、`r4/events.sqlite3` 及 3 份 CSV，检出任何非 train / held-out 身份或 `accept_test` 即写入 `LEAK_STOP_ABORT.json`、SIGTERM→0.5s→SIGKILL 终止 `train_slam.py` 并以 exit `86` 退出，由 `oxford_guard.py`（L418-432）保留退出码 `86` 并清理整组。
  - [`verify_b1_r2_b_eval_e2e.py`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_b_eval_e2e.py)（E1–E5，前序报告记 `40/40`）覆盖旧 128 回归、150 相机 CPU E2E dry-run（明确桩化 CUDA/渲染/checkpoint）、几何与 schema 反例、`oxford_guard.py` 孤儿后代与 SIGTERM 忽略进程组硬杀、以及 watchdog 三类泄漏与异常退出透传。

### 3. Architect 返修项与 `36/36` 定点核验对照
1. **`eval_b1_r1.sh` 去除 `--skip-lpips`**：实查 `eval_b1_r1.sh`（L44-47）确认已完全移除 `--skip-lpips`。[`verify_b1_r2_b_fixups.py`](../../cross_dataset/oxford_spires/oxf_full_b1/verify_b1_r2_b_fixups.py) F1（L70-118）核验了本地 `~/.cache/torch/hub/checkpoints/{vgg16-397923af.pth,vgg.pth}`、禁用网络下的真实 `LPIPS('vgg')` CPU 前向，以及缺失缓存时诚实失败；`train_b1_r1.sh`（L161）的 `--eval_skip_lpips` 属训练期 `test_iterations 999999999` 参数，与独立 128 图评测严格分离。
2. **结构化预算字段校验**：[`prepare_b1_r1.py`](../../cross_dataset/oxford_spires/oxf_full_b1/prepare_b1_r1.py)（L165-176）与 [`train_b1_r1.sh`](../../cross_dataset/oxford_spires/oxf_full_b1/train_b1_r1.sh)（L53-119）已摒弃整份 JSON 文本子串扫描，改为对 `release_plan` / `r3_manifest` 实际控制预算/目标的结构化字段做精确数值校对（`480.0 / 419.0 / 360.0 / 1.0`）与 `{140.0, 160.0, 170.0}` 拒收；`verify_b1_r2_b_fixups.py` F2（L144-207）对含合法 `'140/160/170'` 字符串的 `note` 正例及 7 组脏预算反例均作了实测断言。
3. **`run_id` 与新鲜目录门**：`20261119T_oxf_full_b1_r1` 在 `prepare_b1_r1.py`（L32）、`train_b1_r1.sh`（L18, L76, L158, L160）、`eval_b1_r1.sh`（L15）中完全一致；`prepare_b1_r1.py`（L51-62）与 `train_b1_r1.sh`（L37-49）均强制拒绝已存在运行产物，且 `eval_b1_r1.sh`（L28-31）拒绝覆盖已有评测输出。
4. **`geometry_b1_360s/` 物化资产**：已读取 [`tls_prepare_360s.json`](../../output/cross_dataset/oxford_spires/geometry_b1_360s/tls_prepare_360s.json)（L1-82）：`schema='oxf-b1-tls-prepare-360s-v1'`、`roi_kind='360s_full_window'`、`bag_start_sec=1710256665.0026193`、`fix_source_last_sec=1710257026.4747427`、`window_sec=361.44588899612427`、`reference_rows=9370`、`voxel.after=32674489`，独立于 `geometry/` 140s 资产；`verify_b1_r2_b_fixups.py` F4（L297-333）验证了文件存在性、与 140s 资产分离及 `oxford_eval_prepare._roi_meta_360s` 的正反例。
5. **三层进程组收割**：`verify_b1_r2_b_fixups.py` F3（L254-295）实测了 `oxford_guard -> b1_leak_watchdog -> child -> grandchild`（双双忽略 `SIGTERM`）在同一独立 `pgid` 内并在 `1.3 s` 硬限被 `SIGKILL` 整组收割（exit `124`，`group_reaped=True`）。（Planner 在 [`oxf_full_b1_r2_report.md`](oxf_full_b1_r2_report.md) L15-19 记录该脚本实测 `36/36 exit 0`。）

---

## 三、代码健康与隔离边界核验

- 交件 A/B 及返修全部改动均限定于 `cross_dataset/oxford_spires/oxford_eval_prepare.py`、`oxford_eval_run.py`、`oxford_eval_geometry.py`、`cross_dataset/oxford_spires/oxf_full_b1/`、文档与 `output/cross_dataset/oxford_spires/geometry_b1_360s/`。
- 新增的 `--allow-over-128`、`--expected-admitted-schema`、`--expected-roi-kind`、`--write-not-measured-on-blocked` 及 `b1-grad-roster` / `b1-fit` 均为显式 opt-in 接口，未改变旧默认入口、`admitted_from_probe` 或既有 128 上限。
- 根仓库核心 SLAM 文件（`train_slam.py`、`scene/__init__.py`、`ros_bridge.py`、`replay_bridge.py`）、`oxf_full_b1/workcopy`（相对 R1 基线）、`integration/source/repo`、`output/stage_sota/gs_a6/source/repo` 与 `20261119T_oxf_ram_fix/replay` 均未被本次 R2 修改；[`oxf_full_b1_r2_checkpoint.md`](../arch/oxf_full_b1_r2_checkpoint.md)（L13）记录的 `code_metrics.py` 基线与 R2 landing 一致。

---

## 四、建议同步记录的勘误与启动前清单（不阻塞 CPU R2 验收，但须在 GPU 放行前闭合）

1. **文档勘误对齐**：无需重跑任务，可在交接/归档时注明 [`oxf_full_b1_r2_b_report.md`](oxf_full_b1_r2_b_report.md) 写于返修前，最新源码与物化状态以 [`oxf_full_b1_r2_checkpoint.md`](../arch/oxf_full_b1_r2_checkpoint.md) 追加段、[`oxf_full_b1_r2_report.md`](oxf_full_b1_r2_report.md) 及本审查报告为准；另同步标注 Erratum-2/3 中 F3 模拟检测、T7a 文本校验及 E2 dry-run 参数界限。
2. **宿主 GPU 启动前强制动作（`GPU NO-GO` → `GO` 条件）**：
   - Architect 基于本报告完成 launch-ready 最终签收；
   - 授权执行 `prepare_b1_r1.py` 并核验 `preflight_cpu_report.json`；
   - 配置并启动隔离私有 ROS master（绑定独立端口 `ROS_MASTER_URI`，明确由宿主负责退出后清理，不触碰用户 master，不启动 `rosbag play`）；
   - 保留 `480 s`（内部 C=READY+418.5 / D=READY+419）与 `180 s` 独立 guard 及运行时泄漏审计；GPU 结束后仅凭真实 `r4/events.jsonl` 闭合梯度名册与实际输出（含 `180 s` 内真实 `LPIPS` 耗时与 `360s`/`140s` 几何结果或 `not_measured`）判定科学结果。
