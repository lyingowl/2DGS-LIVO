# KF-END-1/2/3 准备报告

日期：2026-10-22  
范围：仅实现 plan.md 当前 KF-END-1/2/3 的最小接线、CPU 反例和任务 patch。  
**未启动 GPU/ROS、未重跑四臂、未重采 reference、未改 plan/review/旧实验数据、未 commit/push。**

## 0. 基线与交付

| 项 | 值 |
|---|---|
| 基线目录 | `output/s6/tmr_preflight/kf_end_prepare/baseline/` |
| 基线内容 | 仅会触及的 9 个文件副本 + `files.sha256`、status/HEAD/branch；无全仓库副本 |
| 基线 hash 清单 | `baseline/files.sha256` |
| pre-task runner | `baseline/files/scripts/tm_kf_e_runner.py` SHA256 `e43a2071baa95993553a4aeefbf5334944f1ac5e5010c8104c71273274321320`（从已审 `kf_e_execution_prepare/revision2_baseline` + clock_fix 恢复，匹配 Review 值） |
| 总 patch | `output/s6/tmr_preflight/kf_end_prepare/total_increment.patch` |
| 总 patch SHA256 | `83e453680d755d50b94be8a39ea88deaec88aab120a5901782a3d6655d8f52b0` |
| 分任务 patch | `kf_end_1.patch`, `kf_end_2.patch`, `kf_end_3.patch` |
| 分任务 hash | 见 `patch_sha256.txt`：1 `beba1ec8…`、2 `e478e268…`、3 `196467a6…` |

重放：三个分任务 patch 依次应用到基线后，12/12 文件与当前字节一致；总 patch 单独应用同样 12/12 一致。`kf_end_3.patch` 中 runner 是修改而非 new file。临时重放只在 `/tmp` 小副本进行并清理，未覆盖旧产物。

首版快照限制：R1 返工前的首版文件内容未在返工开始时落盘，只有 Review 记录的首版 patch hash 保存在
`revision1/first_version_hashes.json`；不伪造首版内容。`revision1/` 保存的是 R1 最终快照与当前 total patch。

## 1. KF-END-1：稳定 map_content_digest 与同一冻结 snapshot

### 问题

原 terminal、主 40、替代位姿各调用一次 `batch`，即各做一次 snapshot capture；`state_digest` 又把 `capture_monotonic_ns` 纳入 metadata，导致同 epoch/n 也必然 digest 不同。实际 attempt 中主 40 digest `70317b6e…` 与 terminal `5446bdef…` 正是如此（详见 `tm_kf_e_failure_diagnosis.md`）。

### 方法

- `utils/render_snapshot.py` 新增 `map_content_digest(state)`：
  - 覆盖渲染张量名称、dtype、shape、连续字节；
  - 覆盖 `active_sh_degree`、`max_sh_degree`、`n_gaussians`；
  - 覆盖 renderer 配置（`compute_cov3D_python`、`depth_ratio`、`convert_SHs_python`、`debug`、`scaling_modifier`）；
  - 排除 capture 时间、metadata 时间、相机列表/顺序。
- 保留 `state_digest` 与 `capture_monotonic_ns` 原字段作审计；新增 `digest_protocol='tmr-digest-v2'`。
- `R3Probe.batch('terminal', …)` 保存精确的 detached CPU `_terminal_state`；新增 `batch_from_state`，不访问 live model，不重新 capture。
- `terminal_eval.run_terminal_fixed40`：
  - 先检查 terminal overrun/receipt，**污染时不在主 40 渲染前继续**；
  - 主 40 与两替代都调用同一 `_terminal_state`；
  - `validate_rows` 在 v2 下用 `map_content_digest` 做同一性校验，旧 digest 只保留审计；overrun/epoch/watermark 仍独立强校验。

### 预期效果

同一冻结地图的 terminal/主 40/替代位姿有相同内容摘要；时间变化不再单独造成差异，真实张量/SH/配置变化仍可检测；污染终点仍拒绝，旧证据不被追溯改写。

### 证据/限制

- `scripts/test_tm_kf_end1.py` **22/22**；`scripts/test_tm_kf_e_execution.py` 同步纳入本任务（pre-task `01754ce3…`，当前 `087cfb37…`）：
  - 仅时间变化 → 内容 digest 相同，旧 `state_digest` 不同；
  - 单 bit 张量、dtype、shape、SH degree、renderer 配置变化均检出；
  - camera 列表不进入内容 digest；
  - v2 同内容/旧 digest 不同可通过；混合内容、混合 epoch、污染、watermark 越界拒绝；
  - 主 40/替代调用同一 `_terminal_state` 对象，fake live-model `batch` 调用即失败；
  - 污染 terminal 在任何渲染前拒绝。
- 限制：CPU 同值不证明真实 GPU 张量未变化；未在 GPU 重跑，旧 attempt 仍保持失败/N/A。
- 源/测试 diff：`utils/render_snapshot.py`、`utils/tmr_boundary.py`、`utils/terminal_eval.py`、`scripts/test_tm_kf_end1.py`、`scripts/test_tm_kf_e_execution.py`（pre-task `01754ce3…`，当前 `087cfb37…`）。

## 2. KF-END-2：在途优化 submit/lock/completion 观测

### 问题

原 R3/R4 `optimizer_completed` 只有完成时刻，没有提交前 monotonic submit、锁请求/获得、pending/拒绝原因；无法区分“截止后才发现已提交”与“截止后新提交”。原报告中的 `verified→completed` 或 step 间隔不能冒充 submit 耗时。

### 方法

- 新增 `utils/submit_ledger.py`，默认 `enabled=False`，不创建持续账本、不增加事件/IO。
- `train_slam.py` 新增 `--tmr_submit_ledger`（默认 OFF）；仅在同时存在 R3/R4 诊断时启用：
  - 在 `with gaussians_lock` 前记录 request token + monotonic 请求时间；
  - 获得锁后记录 acquire、锁等待、pending；
  - 真正 `optimizer_step` 前记录 submit；
  - 既有 `torch.cuda.synchronize()` 后记录 completion（不新增同步、不改 sleep/调度/顺序）；
  - 截止前提交、截止后完成标 `in_window=false`/污染；截止后请求、锁等待跨截止、重复 token、pending 溢出、shutdown drain 记录明确原因。
- 显式限制：`--tmr_submit_ledger` 仅 R3-present；R4-only 请求在启动前拒绝，
  不静默 enabled 后 pending 悬空，也不宣称 R4-only completion。
- pending 语义是“优化提交请求数”，不是 pointcloud/map-write 队列；后者无证据，
  不填伪造深度。
- 不设 guard band、不延 139.869257 s、不改 4 s/0.1 s。

### 预期效果

未来可在既有 R3/R4 诊断中配对真实 submit→completion、锁等待和 pending；默认运行完全无额外账本/持续开销。

### 证据/限制

- `scripts/test_tm_kf_end2.py` **13/13**：
  - 截止前 submit、截止后 completion → 污染；
  - 截止后 request/reject；
  - 锁等待跨截止；
  - 重复 token、pending 容量逐出；
  - shutdown drain 返回 pending；
  - 默认 off 不产生事件；
  - 生产 flag 默认 false 且调用点为 opt-in。
- 限制：CPU 测试为可控时间/容量；真实 submit 耗时与 guard 初值仍需后续实测。**不把 verified→completed 或分位数称作排空损失下界**；本任务不设任何裕量。
- 源 diff：`utils/submit_ledger.py`（新）、`train_slam.py`（提交观测 + 路径修复中的 KF-END-2 部分）、`scripts/test_tm_kf_end2.py`。

## 3. KF-END-3：odom 源身份差异定位与 PAIR-LIVE 路径

### 问题

本次 2792 条 pair 的 odom 全部 `unknown_no_bag_record`/`unique=false`；summary `token_reused` RGB/odom/total=65/12/77。另 PAIR-LIVE 绝对路径被二次拼接，summary 落到 `model/output/...`。

### 字段级根因（只读）

- 首条 runtime odom：header `1732437229863530328`、`header_seq=2`、payload 721 B、sha `e11e6549…`；
- bag index 同 header 记录 4：`header_seq=1`、payload 721 B、sha `b0de094c…`；
- `BagSourceIndex.describe` 按 `kind|header_nsec|payload_sha256` 查找，见
  `utils/tm_pair_live.py:142-143,194-203,415-416`；bag 侧指纹生成见
  `scripts/tm_pair_live_bag_index.py:78-82,119`。
- runtime/bag 的 payload 长度相同但 SHA 不同，且已定位到 **header.seq** 字段差异
  （runtime 2 vs bag 1）；`_odom_canonical_bytes` 将 header_seq 纳入摘要。
  其余 pose/header 时间相同。旧 run 没有保存两侧 canonical 原始字节，**不能完整回溯**；
  不重采 reference、不按同 header 猜 record_index。

### 方法

- 新增 normalized odom fingerprint：使用完整 Odometry 序列化（含 child_frame_id、pose/twist
  covariance、pose/twist、frame/stamp），仅将 `header.seq` 置 0；保留原 payload hash、
  topic/header/pose；`BagSourceIndex` 支持 `lookup_normalized`，只在显式归一化键命中时
  标 `normalization='header_seq_ignored'`；该归一化匹配仍 `source_record_unique=false`，
  避免把“忽略 header.seq”冒充原字节唯一性。
- 旧 index 缺少 `normalized_version`/`lookup_normalized` 时，normalized 查询显式返回
  `unknown_old_index`；raw 精确唯一命中仍保留 `raw_exact`/legacy 行为。旧 run 继续 unknown。
- `PairLiveRecorder` 保留每个 pair 的原始 source 字段；token reuse 增加紧凑事件
  （接收 ID、旧接收 ID、header key、旧状态），最多 64 条，不保存图像/tensor。
- 4096/通道、conflict map 上限不变；逐出继续计数。
- `resolve_output_path` 一次解析绝对/相对路径；`train_slam` 与 runner 的绝对路径
  不再二次拼接。
- 不修改消息/ATS/header，不改变 pair 接纳策略。

### 预期效果

未来使用重建 bag index 时，能区分“精确 payload 匹配”与“仅 header.seq 归一化匹配”；
旧 run 的 2792 unknown 不被追溯改成 unique。路径稳定落在 attempt 目录。

### 证据/限制

- `scripts/test_tm_kf_end3.py` **14/14**：
  - 同 header 不同 pose → normalized digest 不同；
  - 相同 payload 重复 → equivalence class，不猜单条；
  - runtime/bag 序列化 header.seq 差异 → raw 不同、normalized 相同；
  - covariance/child_frame 变化 → normalized digest 仍敏感；
  - 旧 index normalized 查询 → `unknown_old_index`，raw_exact 保留；
  - token id 复用可定位到接收 ID/旧状态；cache 有界逐出；
  - absolute/relative 路径各解析一次；
  - 默认 opt-in 由路径决定。
- 限制：旧 run 无 canonical 原始字节，根因只能到字段级；不能把旧 unknown 改成 unique，
  也不重采 reference。normalized 命中是“归一化等价”，不是原字节唯一性。
- 源 diff：`utils/tm_pair_live.py`、`scripts/tm_pair_live_bag_index.py`、
  `scripts/tm_kf_e_runner.py`、`train_slam.py`（路径部分）、`scripts/test_tm_kf_end3.py`。

## 4. CPU 计数与检查

| 测试 | 结果 |
|---|---:|
| KF-END-1 | 22/22 |
| KF-END-2 | 13/13 |
| KF-END-3 | 14/14 |
| 既有 AUX | 42/42 |
| 既有 terminal/Camera/pose | 37/37 |
| 既有 run-control | 8/8 |
| 既有 clock preflight | 8/8 |

`py_compile`：全部通过；`git diff --check`：无新增空白错误。分任务 patch 与总 patch
均从基线重放，字节一致。

## 5. 限制与边界

- 未启动 GPU/ROS，未重跑四臂；KF-END-1 的真实同一 snapshot 复用只在 CPU contract
  验证，下一次真实运行才能生成新 v2 摘要。
- 旧 attempt `attempt_20261022T082053Z` 的 fixed-40 仍为失败/N/A，不追溯改判。
- KF-END-2 不设 guard、不延预算；真实 submit 分布与排空裕量需要后续实测。
- KF-END-3 旧 run 的 2792 unknown 保持 unknown；normalized 键是未来重建 index 的能力，
  不是旧证据修复。
- 本报告不把 verified→completed/分位数当排空损失下界。

## 6. 交付文件

- 报告：`docs/stage6/tmr_preflight/tm_kf_end_prepare_report.md`
- 交付：`output/s6/tmr_preflight/kf_end_prepare/delivery.md`
- 基线：`output/s6/tmr_preflight/kf_end_prepare/baseline/`
- patch：`kf_end_1.patch`、`kf_end_2.patch`、`kf_end_3.patch`、`total_increment.patch`
