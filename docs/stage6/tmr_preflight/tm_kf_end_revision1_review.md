# KF-END-R1 限定复核

日期：2026-10-22  
范围：只复核上一轮具体阻断的 R1 修改、生产 callsite、真实函数/反例与交付 hash。  
未运行 GPU/ROS，未补跑，未改源码/plan/旧产物；不重开 AUX/时钟/参考资产和已通过摘要。

## 裁决

**上一轮四个代码阻断均已按本轮要求关闭；未发现新的功能性代码阻断。**  
`scripts/test_tm_kf_e_execution.py` 已纳入 baseline/END1，manifest `source_diff` 12 项
已与实际 patch 文件一致；仅保留 Planner 已接受的首版 hash-only 历史追溯限制。
**本轮仍不给新 GPU 运行授权或 guard 值。**

## 1. KF-END-1：pass

- `utils/terminal_eval.py` 现拒绝 mixed v2/legacy（`mixed v2 and legacy digest rows are
  not accepted`），v2 行缺 content 也拒绝；正式 `run_terminal_fixed40` 调用
  `validate_rows(..., require_v2=True)`，legacy 只保留显式 all-legacy fallback。
- `scripts/test_tm_kf_end1.py` **22/22**：包含 mixed protocol、missing content、
  contamination、epoch/watermark；并实际执行真实 `R3Probe.batch_from_state`（fake
  `evaluate`、raising live-model surrogate），验证同一 state、camera 顺序不影响
  `map_content_digest`，不调用 live batch。
- `map_content_digest` 仍覆盖张量名称/shape/dtype/bytes、background、SH/active/max、
  renderer 配置，排除 capture/metadata/camera；污染在 render 前拒绝。上一轮
  “mixed 被接受”和“只 stub batch_from_state”的具体阻断已关闭。

## 2. KF-END-2：pass（R3-present 合约）

- `--tmr_submit_ledger` 默认 false；若 flag 开启但 `r3_probe is None`（R4-only），
  启动前 `SystemExit(--tmr_submit_ledger requires R3 present)`，不会 enabled 后
  pending 悬空；enabled 也限制为 R3-present。
- 生产 callsite：request 在锁前、acquire 在锁后、`submit_after_lock` 在
  `optimizer_step` 前（锁等待/当前提交跨截止返回 False 并 reject）、completion 在既有
  `torch.cuda.synchronize()` 后；同一 token。默认 off 无事件。
- `scripts/test_tm_kf_end2.py` **13/13**：实际调用 production helper
  `submit_after_lock`，覆盖锁等待跨截止拒绝、截止前 submit/截止后 completion 污染、
  duplicate/bounded pending/drain、R4-only 源码拒绝。
- 明确限制：`pending` 是优化提交请求数，**不是 pointcloud/map-write queue**；
  mapqueue 仍无证据/unknown，未把它写成 pending 或已完成排空。

## 3. KF-END-3：pass（raw/normalized 分层）

- normalized 使用完整 `nav_msgs/Odometry` 序列化：仅把 `header.seq` 置 0；fallback
  也含 `child_frame_id`、pose/twist covariance 及其他字段。
- 本 Reviewer 用 `/usr/bin/python3` 直接构造真实 `nav_msgs/Odometry` 做纯 CPU 反例：
  `header.seq` 变化 normalized 不敏感；child_frame_id、pose covariance、twist
  covariance、header.frame_id、pose/orientation、twist linear/angular、header stamp
  变化均敏感。未启动 ROS 节点。
- `BagSourceIndex` 区分 `raw_exact` 与 `normalized_full_odom_v2`：合法 raw exact
  唯一命中继续有效；normalized 请求在旧索引缺 `normalized_version`/
  `lookup_normalized` 时返回 `unknown_old_index`，不回退 raw 冒充 normalized；
  旧索引不覆盖。
- `scripts/test_tm_kf_end3.py` **14/14**：覆盖 covariance/child frame sensitivity、
  old-index normalized unknown、old-index raw exact preserved、token reuse、cache
  bounded、路径一次解析。

## 4. 生产 callsite 与真实执行

- `train_slam.py` 使用 `submit_after_lock` 并在 false 时 `break` 后才不会进入
  `optimizer_step`；completion 在 R3 sync 后。
- `run_terminal_fixed40` 用 `batch_from_state` 同一 `_terminal_state`；`require_v2=True`。
- `BagSourceIndex`/`PairLiveRecorder` 使用新的 normalized 字段；旧索引缺失时
  unknown_old_index。
- 这些是源码 callsite + 真实 production helper/真实 `batch_from_state` 测试，不是
  自写镜像 helper。测试计数：END1 22/22、END2 13/13、END3 14/14（本 Reviewer 复跑）。

## 5. 交付 hash 与最终收口

当前：

| 项 | SHA256 |
|---|---|
| total_increment.patch | `83e453680d755d50b94be8a39ea88deaec88aab120a5901782a3d6655d8f52b0` |
| kf_end_1.patch | `beba1ec84291855f55001fbc6e57caa2f7501680efeaf228511dfea95ab9c894` |
| kf_end_2.patch | `e478e268d102a2084ab8bb2bd6b46c0bc590a1cc1b50c3a5419511c6f084a102` |
| kf_end_3.patch | `196467a6513a846f396788b98caea4606e1d182a6f01062b06ee4a35257316fa` |
| baseline runner | `e43a2071baa95993553a4aeefbf5334944f1ac5e5010c8104c71273274321320` |
| baseline test_tm_kf_e_execution | `01754ce3127ae6e96f34427a562305c7d0c2987d42e497d4a2654cb21971ca19` |
| current test_tm_kf_e_execution | `087cfb37df5ef23942b4caef9da6e16691364cb12935db9e54f3f3b89865ca76` |
| report | `a9cfbf80ec904cf8fd0015d03444e50c63dc760b4e9ddbc4c4e8a6463d677e39` |
| delivery | `708274700a62085381c98f85c7a2be26e3f46d6b2348ab13847d1e2ee3e39f9d` |
| manifest | `9ac06f8977b8cddfad3f287285e080519f2db750c55506401c50ebebd679c259` |

- baseline 现含 runner e43a 与 pre-task test 01754；END1 已纳入 test_tm_kf_e_execution
  的 01754→087cfb 修改。顺序 replay 1→2→3 与 total 单 patch 对 **12 个实际文件**
  均字节一致（既有小副本重放，本轮未重跑）。runner 是修改而非 new file。
- **manifest source_diff 已关闭**：实际读取 `manifest.json` 为 12 项，含
  `scripts/test_tm_kf_e_execution.py`；与 `final_sources` 12 项及 total patch 的
  12 个实际文件一致。`manifest` 实际 SHA256 为 `9ac06f89…`，total 仍为 `83e45368…`。
- **元数据更正登记**：此前 review JSON 的 `hashes.manifest` 曾被 Coder 更新引用误改；
  Reviewer 独立重读实际 manifest 后保存 `9ac06f89…`，不采用 Coder 代作的值。
- **首版快照**：`revision1/first_version_hashes.json` 只有 hash，首版内容未保留；
  Planner 已接受该 hash-only 历史追溯限制，不伪造、不作为当前代码启动门。当前
  pre-task dirty 基线与最终 total 可重放；记录限制即可。
- report/delivery/patch_sha256 对 83e4/beba/e478/1964 一致；manifest 的
  12 项 source_diff 已与实际 patch 文件一致。

## 6. 结论

- KF-END-1：pass；KF-END-2：pass（R3-present；R4-only 启动前拒绝；mapqueue unknown）；
  KF-END-3：pass（raw exact/normalized version 分层；旧 raw 不被误判 unknown）。
- 无新功能性代码阻断；12/12 实际文件 patch/baseline/replay 通过，manifest
  source_diff 12 项已闭合。剩余仅是 Planner 已接受的首版 hash-only 历史限制；
  不扩基础审查。
- 不启动 GPU/ROS，不给 GPU 运行授权，不设 guard band；不重开已通过项。

产物：

- 本审查：`docs/stage6/tmr_preflight/tm_kf_end_revision1_review.md`
- 最小 JSON：`output/s6/tmr_preflight/kf_end_prepare/review/kf_end_revision1_review.json`
