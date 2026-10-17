# KF-END-1/2/3 准备独立复核

日期：2026-10-22  
范围：仅 plan 当前 KF-END-1/2/3、本轮新增 diff、生产接线与必要 CPU 反例。  
未启动 GPU/ROS、未补跑、未改源码/plan/旧产物；不重审已通过的 AUX/时钟/参考资产。

## 裁决

**本轮不能给新 GPU 授权；也未产生任何 guard 值。**  
KF-END-1 的 v2/legacy 混合验证和“真实 batch_from_state”测试证据、KF-END-3 的 odom 归一化字段范围与旧 index gate、KF-END-2 的 R4-only completion 仍有具体缺口。KF-END-2 的 R3 主路径生产接线基本成立。

## 0. 基线、patch 与 hash

- `kf_end_1 → kf_end_2 → kf_end_3` 依次应用到 `baseline/files` 后，11/11 文件
  与当前一致；`total_increment.patch` 单独应用同样 11/11。共享 `train_slam.py`
  必须按此顺序叠加，不能三个单独互斥 apply。
- **基线不完整**：`baseline/files.sha256` 只有 7 个文件，
  `scripts/tm_kf_e_runner.py` 不在其中；但 `kf_end_3.patch` 把它作为 `new file`
  整体加入，而实际 dirty worktree 中该文件已存在（`status_porcelain` 为 `A`）。
  因此 11/11 replay 是对不完整 baseline 的重放，不能直接证明对实际 dirty 基线
  可无覆盖应用。最小修法：把 runner 的 pre-task 版本纳入 baseline，patch 改为
  修改；或明确它是新文件并从实际 dirty 基线排除，重新生成 hash。
- 当前实际 `total_increment.patch` 为
  `38783c5d045b74f64056ee8cbf97b3bdec19bf2c8b840a2be79aaa4ce8d5ca3a`，
  不是本轮消息中的 `022a7f67…`；`kf_end_3.patch` 实际为
  `f63446cc…`，报告第 17 行仍写 `9e52d5b7…`。`delivery.md`/`patch_sha256.txt`
  已指向 `f634…`/`38783…`。最终交付 hash 尚未收口，需统一报告、delivery、
  patch_sha256 与实际文件。

## 1. KF-END-1：通过项与阻断

### 通过

- `map_content_digest` 覆盖全部 snapshot 张量名称、shape、dtype、连续字节；
  `background` 在 `tensors` 内；包括 `active/max_sh_degree`、`n_gaussians` 和
  renderer 配置（含 `scaling_modifier`），不纳入 capture/metadata/camera；
  旧 `state_digest` 保留，新增 `tmr-map-content-v1`/`tmr-digest-v2`。
- 生产 `R3Probe.batch('terminal')` 保存 `_terminal_state`；
  `batch_from_state` 不重新 capture/live model；主 40 与 alt 都使用同一 state。
- `run_terminal_fixed40` 在 build/render 前检查 overrun/receipt；污染 terminal
  不会额外渲染。epoch/watermark/receipt 仍独立强校验。

### 阻断

1. **混合协议会被接受。** `validate_rows` 只有全部行都是 v2 才用
   `map_content_digest`；若 39 行 v2 + 1 行 legacy（或 v2 缺 content），
   `use_content=false`，回退到 `snapshot_digest`。CPU 反例：
   39 条 v2 + 1 条 legacy、同一 old digest/epoch → **accepted**，
   `protocol=legacy-snapshot-digest`、`content=None`。
   这不符合“旧 digest 保留、版本清楚、混合内容拒绝”。
   最小修法：任一 v2 行存在时要求全部行 v2 且 content 非空；legacy 只允许
   显式 all-legacy 入口；拒绝 mixed/missing-content，并加 CPU 反例。
2. **CPU 测试没有执行真实 `batch_from_state`/slot 或 fake renderer。**
   `test_tm_kf_end1.py` 的 `_Probe.batch_from_state` 直接返回 `_rows()`，
   `validate_rows` 也被 monkeypatch；它只证明编排传了同一个 state 对象，
   没有执行 `R3Probe.batch_from_state`，也没有 fake renderer 验证“不会 recapture
   活模型”。最小修法：用真实 `batch_from_state` + fake `evaluate`/renderer
   （或 fake slot）执行同一 state 两次，断言 `render_inputs`/consumer 输入来自
   state、live capture 0 次；不能只 stub 方法名。
3. 次要：`content_excludes_cameras` 测试没有真的往 state 加 camera 列表，证据偏弱；
   可补一个含 camera/row-order 的状态测试。

## 2. KF-END-2：R3 主路径通过，R4-only 未闭合

### 通过

- 生产接线存在：`request` 在 `gaussians_lock` 前，`acquired` 在锁后，
  `submit` 在 `optimizer_step` 前，`completion` 在既有
  `torch.cuda.synchronize()` 后；同一 `iter:<n>` token。
- 默认 `--tmr_submit_ledger` 为 false；关闭时 `enabled=False`，不创建 sink/事件。
- 截止后 request/锁跨截止/预 backward/预 step 均有拒绝路径；不新增 sleep、
  不延 deadline、不设 guard。`SubmitLedger` 的 pending/records 有界，
  token reuse/duplicate/容量逐出/ drain 有记录。
- `scripts/test_tm_kf_end2.py` **10/10**（本 Reviewer 复跑）。

### 缺口

1. **R4-only 不产生 completion。** `submit_ledger.enabled` 在
   `r3_probe is not None or r4_flow is not None` 时为真，但
   `submit_ledger.completion(...)` 只在 `if r3_probe is not None:` 分支内调用。
   若只有 R4 诊断，submit 后 pending 永远不闭环，R4-only 的 submit→completion
   观测不成立。最小修法：在 R4 completion 事件/既有同步点补同一 token 的
   completion，或明确将 enabled 限制为 R3-present 并拒绝 R4-only。
2. 测试只执行 `SubmitLedger` helper + 源码字符串；没有执行真实训练调用顺序，
   也没有 fake renderer/loss 的生产段反例。生产 callsite 已人工核对，
   但“锁跨截止仍拒绝”在测试中是手动 `reject`，不是生产状态转移反例。
   最小修法：抽出可 CPU 执行的 submit/acquire/reject 顺序函数，或加一个
   fake optimizer/step 的生产段测试；不要以 helper 10/10 代替。
3. `pending_before/pending_count` 是提交请求 pending，不是 pointcloud/map-write
   队列深度；若 plan 的“待写任务数”指写入队列，当前字段不足。最小修法是
   明确语义或补一个独立 queue-depth 字段；不能把 submit pending 当 map 写入量。

## 3. KF-END-3：字段级根因有线索，归一化实现越界

### 通过

- 真实首条 odom 证据：runtime header 时间 `1732437229863530328`、
  header.seq=2、payload 721 B、sha `e11e6549…`；bag record 4 同 header 时间、
  header.seq=1、payload 721 B、sha `b0de094c…`；pose/header 时间相同。
  旧 run 不能完整回溯 canonical 原始字节，报告保留 unknown，未改旧 unique。
- 原始 payload hash 保留；消息只读；同 payload 多记录保留 equivalence class；
  token reuse 事件最多 64 条，cache 4096/通道有界，不保活图像/tensor。
- `resolve_output_path` 只解析一次，训练/runner 不再二次拼接；绝对/相对路径测试通过。
- `test_tm_kf_end3.py` **10/10**（本 Reviewer 复跑）。

### 阻断与合同缺口

1. **阻断：normalized fingerprint 不是“仅忽略 header.seq”。**
   `_odom_canonical_bytes(..., ignore_header_seq=True)` 使用 fallback 字段列表，
   只含 header sec/nsec/frame_id、pose position/orientation、twist linear/angular，
   **遗漏 `child_frame_id`、pose covariance、twist covariance**。
   CPU 反例：两个 odom 仅 pose covariance 不同（或 child_frame_id 不同）时，
   raw serializer sha 不同，但 normalized sha 相同。这会把未确认字段的差异
   合并，违反“仅忽略已确认字段”。
   最小修法：normalized 采用完整 Odometry 字段、仅将 header.seq 置 0 后重序列化
   （或完整 include child_frame_id + 两个 covariance 数组），补 covariance/
   child_frame 变化仍敏感的 CPU 反例。
2. **合同缺口（不是 raw 阻断）：旧 index 的 normalized 标注。** 修正前一条过宽的
   判断：完整 raw `kind|header_nsec|payload_sha256` 唯一命中是有效的原字节来源
   证据，不依赖 `lookup_normalized`；旧索引不应仅因缺新键而被否认 raw exact。
   需要区分的是：若调用方请求 normalized 合约，而索引没有 version/
   `lookup_normalized`，必须返回 `unknown_old_index`，不得回退成 raw 冒充
   normalized，也不得覆盖旧参考资产。当前 `BagSourceIndex` 对缺失键没有
   normalized 命中，raw exact 仍可返回 `source_record_unique=true`；这本身正确。
   剩余只是标签/版本合同缺口：当前缺键路径会落到通用
   `unknown_no_bag_record`，没有显式 `unknown_old_index`。这是最小修法，不是
   “旧 raw 唯一不可信”。若不能给出 raw 完整 SHA 不可靠的具体反例，就不应把
   raw exact 判 unknown。
3. 测试的 field-level root cause 是合成 `_Odom` 加真实首条字段叙述，未执行
   actual bag/runtime canonical 字节；报告已如实保留旧 unknown，因此这是
   “根因有限/测试合成”的限制，不单独强求重采，但归一化字段修法必须先做。

## 4. CPU 与 patch 复核

- 本 Reviewer 复跑：KF-END-1 16/16、KF-END-2 10/10、KF-END-3 10/10；
  未启动 GPU/ROS。
- 11/11 顺序 replay 与 total replay 字节一致，但见 §0 的 baseline runner 缺失
  和 hash 不统一；不能据此宣称实际 dirty 基线可无覆盖重放。
- 现有测试计数与报告一致；但通过计数不等于上述生产段/字段级反例已覆盖。

## 5. 最小修法汇总

1. KF-END-1：拒绝 mixed v2/legacy 与缺 content；真实 `batch_from_state`/fake
   renderer 重复 state 测试。
2. KF-END-2：补 R4-only completion（或明确拒绝）；补生产段锁跨截止拒绝反例；
   明确 pending submit 与 map-write queue 的区别。
3. KF-END-3：normalized 只忽略 header.seq，保留 child_frame_id/covariance；
   旧 index 的 raw exact 保持有效，normalized 缺 version/键时显式
   `unknown_old_index`（不回退、不覆盖旧资产）；补字段反例。
4. 交付：baseline 纳入 runner 或明确新文件；统一 kf_end_3/total/report/delivery/
   patch_sha256 的最终 hash。

本轮不启动 GPU/ROS，不设 guard band，不把 CPU 通过写成真实运行授权。

## 6. 产物

- 本审查：`docs/stage6/tmr_preflight/tm_kf_end_prepare_review.md`
- 最小 JSON：`output/s6/tmr_preflight/kf_end_prepare/review/kf_end_review.json`
- 反例：`output/s6/tmr_preflight/kf_end_prepare/review/kf_end_counterexamples.json`
