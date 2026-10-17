# PAIR-LIVE-1 生产配对来源接线与 CPU 反例报告

Date: 2026-10-22
Scope: 真实生产 ROS 同步接收点 / 当前 bag / 本阶段既有报告
Status: **准备完成，等待独立 Reviewer 定点确认；PAIR-LIVE-2 真实采集未启动**

## 裁定

- 在真实生产接收路径建立了单调 runtime 接收 ID，并在原 `sync_callback` 中把 ATS 实际选中的 RGB/odom 对象连接到配对记录。
- 源 bag 记录只按 `topic kind + header 精确时间戳 + payload 指纹` 匹配；同 header 不同 payload 不会被合并，相同 payload 的多条记录保留为候选集合/等价类。
- 默认关闭：未传 `--pair_live_record_path` 时 `pair_live=None`，不注册接收 tap、不分配 per-message 元数据、不写文件。
- CPU 反例 **34 / 34 通过**；dry-run 判定 `ready_for_reviewer_signoff`；冻结 40 在 bag 索引中 `present=40 / missing=0 / duplicate=0`。
- 本任务**没有**启动 roscore、`rosbag play`、真实 ATS 采集或任何 GPU 训练；PAIR-LIVE-2 仍被独立复核门阻塞。
- 本任务不解决 4131 / 8228 的位姿选择，只提供在真实 ATS 下可追溯“实际选中了哪一个对象/哪一条载荷”的证据通道；不得据此预先指定主位姿。

## 基线隔离

开工前工作树已存在大量非本任务修改。为避免把原有 dirty 内容混入任务增量，先保存了基线：

| 项 | 值 |
|---|---|
| HEAD | `630f0f9ca334084647d4ec5207d41896f2e9f18a` |
| 基线目录 | `output/s6/tmr_preflight/pair_live_prepare/baseline/` |
| 开工 tracked diff | `tracked_diff_before.patch`，SHA256 `bcc0c18f2c6010560e9d03447441a59d6dbfa1b720e3d4a2af0d6a309f15aa8d` |
| 开工 `git status` | `git_status_before.txt`，SHA256 `01515a2015ba0b45a540d6174998ca601996cf275b0935a83ca18b2e9da11a18` |
| 开工 untracked 清单 | `untracked_before.txt`，SHA256 `d7f896c557241027dd6e54425c309e6ab2c82d35dd66f414f65d26185a50fffe` |
| 3 个被修改文件的 pre-image | `baseline/files/{ros_bridge.py,scene/__init__.py,train_slam.py}` |

任务增量 patch 只含本任务 9 个文件：

| 文件 | 角色 |
|---|---|
| `ros_bridge.py` | 接收 tap、sync 配对、queue-full 决策 |
| `scene/__init__.py` | Provider 决策关联 |
| `train_slam.py` | CLI 与生产接线 |
| `utils/tm_pair_live.py` | 新核心模块 |
| `scripts/tm_pair_live_bag_index.py` | 新 sidecar 生成器 |
| `scripts/tm_pair_live_capture.py` | 新参考采集入口 |
| `scripts/tm_pair_live_capture.sh` | 新 CPU-only 包装 |
| `scripts/tm_pair_live_source_probe.py` | 新真实 bag 源指纹探针 |
| `scripts/test_tm_pair_live.py` | 新 34 项 CPU 反例 |

`task.patch` SHA256 `32898a8386aa46b2f39825cabc7b3e3a696fda41acba1101251bf79ea0ce8cf8`。已用 pre-image 在空目录 `patch -p1` 回放，9 个文件与当前工作树逐字节一致：

```text
MATCH ros_bridge.py                 58e84a1b45dd879ad9094067f61570480674904a6495fa996045dc6693f78421
MATCH scene/__init__.py             56c5e8351690d43c9695a6df58afe22ec98d829be56942bd30133662af36e82c
MATCH train_slam.py                 4db936bb1b58e3ec390dcab060c2e72a56e06ccfca0a54d4018d74a6b477170d
MATCH utils/tm_pair_live.py         daa02f3dc0d7484c5c2b14e08c504c77923dfe02ee1ff49fe31c482629089ce7
MATCH scripts/tm_pair_live_bag_index.py       64ff3f801a90731835de3f49463dfbd4c30cae646bfb7c4e063ff738cc63a8d4
MATCH scripts/tm_pair_live_capture.py         b5454c99de38e3c3980355fb70f3b3cb62ce304687485e76451f1b8260674b5d
MATCH scripts/tm_pair_live_capture.sh         aee1cea8e19fabefdb804265d10364eb990a24c76c4fef898ab2c06aae68fa3f
MATCH scripts/tm_pair_live_source_probe.py    8a6cec995d2becbcbba5abe26d5284bf3107324cb5f8b7c3c5609e5c97a38b50
MATCH scripts/test_tm_pair_live.py            0c7b77247ee5042ca581531f64e96431903458ab31aaed1873b3dc9cff9369f7
```

本报告、字段合同和交付说明不修改源码，不改变上述 patch/hash。

## 生产接线

### 接收 tap

`ros_bridge.SLAMDataBridge.__init__` 中保持原 ATS 参数不变（`queue_size=10`、`slop=0.05`），只在 flow tap 之后、ATS 之前注册：

```python
if pair_live is not None:
    self.img_sub.registerCallback(lambda msg: self._pair_receive('rgb', msg))
    self.odom_sub.registerCallback(lambda msg: self._pair_receive('odom', msg))
```

`_pair_receive` 走既有 RUN-END callback gate：

```python
return self._run_callback('pair_receive_' + str(kind),
                          recorder.observe, kind, msg)
```

因此在 RUN-END `stop_accepting` 之后到达的回调会被 gate 计数并拒绝，不进入 recorder；recorder 的关停顺序也保证 summary 是最后一行。

`PairLiveRecorder.observe` 只读取消息并计算：

- `runtime_recv_id`：run 内严格递增、不复用；
- `topic` / `kind`；
- `receive_monotonic_ns`：`time.monotonic_ns()`，不是 ROS 时间；
- 原 `header.seq`、`header.stamp.secs/nsecs`、`frame_id`；
- RGB 的 `width/height/encoding/step`；
- payload 长度、MD5、SHA256。

没有修改 `msg.data`、`header.stamp`、`header.seq` 或 `frame_id`。

### 真实 `sync_callback` 配对

`_sync_callback_impl` 在既有 `img_to_numpy` / `odom_to_matrix` 之后、`keyframe_queue.put` 之前调用：

```python
pair_live_id = self._pair_live.record_pair(
    img_msg, odom_msg, image_rgb=img_rgb, w2c=pose_m,
    chosen_ts=chosen_ts, recv_ts=recv_ts,
    time_mode=self.time_alignment_mode)
```

`record_pair` 用 `id(msg)` 从有界缓存取出**被 ATS 调用的同一个对象**的接收记录；取不到时写 `unknown_missing_receive_tap`，不按时间或顺序补一个 ID。配对记录包含：

- 两侧实际 runtime 接收记录与来源候选；
- 实际 `chosen_ts`、`recv_ts`、`time_mode`；
- 既有生产路径算出的 `w2c`、`R`、`T`；
- 转换后 RGB 的 `image_md5` 与按图像尺寸缩放后的有效内参；
- 选中 odom 的 position/quaternion 和 pose chain；
- `runtime_odom_conflict`（同一图像载荷在本 run 内是否配到过不同 odom 载荷）。

`pair_live_id` 随 `data` 入队。队列满时在既有 `drop_full` 分支记录 `decision=dropped, reason=keyframe_queue_full`。该记录发生在 Provider 的 flush/low-motion/stale/accept/reject 之前，满足“配对在 low_motion/flush 之前”的时序要求。

### Provider 决策关联

`scene.CameraProvider` 新增 `pair_live` 与 `_pair_note`。所有原有决策点只增加旁路记录，不改变判断：

| 决策 | reason |
|---|---|
| `flushed` | `Provider_keep_latest` |
| `dropped` | `keyframe_queue_full`（bridge 侧） |
| `rejected` | `measurement_budget_end`、`r3_common_deadline`、`r4_common_deadline`、`stale`、`r3_<status>`、`identity_<reason>`、`low_motion`、`outlier` |
| `accepted` | `test` / `train`，附 camera uid、image md5、header 时间、同步差、内参、`split` |

`test` 分流仍由既有规则决定；本任务没有改 `test_every`、身份 split、接纳阈值或预算策略，也没有为凑 40 重复发布。

### 启动参数

`train_slam.py` 新增，默认全关：

| 参数 | 默认 | 含义 |
|---|---|---|
| `--pair_live_record_path` | `''` | JSONL 路径；空即完全关闭。仅 live 路径可用。 |
| `--pair_live_bag_index` | `''` | sidecar；缺省时只记 runtime 选择，来源标 `index_not_configured`。 |
| `--pair_live_run_id` | `''` | 缺省用文件名 stem。 |
| `--pair_live_cache_per_channel` | `4096` | 每通道有界元数据条数。 |

`PairLiveRecorder` 不依赖 torch；日志、哈希和 JSONL 全部在 CPU 上完成。默认关闭路径已在 CPU 测试中验证：不注册回调、不创建文件、不产生持续增长。

## 来源匹配规则

### 键

```text
kind | header_nsec_key | payload_sha256
header_nsec_key = header.stamp.secs * 1e9 + header.stamp.nsecs
```

- `kind`：`rgb` 或 `odom`；
- `payload_sha256`（RGB）：`bytes(msg.data)` 原样，不解码、不缩放、不重编码；
- `payload_sha256`（odom）：有 `genpy` 时用 `msg.serialize()` 的确定性字节；无 `genpy` 时用覆盖 stamp/seq/frame_id/pose/twist 的确定性 JSON fallback。

sidecar 由 `scripts/tm_pair_live_bag_index.py` 用同一个 `payload_fingerprint` 生成，保证索引与运行时的载荷定义一致。

### 当前 bag 索引

| 项 | 值 |
|---|---|
| Bag | `output/s6_iso/derived_w1.bag` |
| Bag SHA256 | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` |
| Bag 大小 | 1,501,674,370 bytes |
| 时长 | 146.5160427093506 s |
| 索引记录 | 5,859（rgb 2,929 / odom 2,930） |
| lookup keys | 5,859 |
| 多候选 key | 0 |
| sidecar SHA256 | `c3ee8d709f6688cdee47d42cf2210a233a8f3dd015a8565d88aa24bec154d90f` |

说明：全 bag 的 lookup key 无重复，是因为 key 已包含 payload；这不代表 header 唯一。header 本身存在大量重复，见下。

### 真实源指纹探针

`source_match_probe.json`（SHA256 `d862e8d59c8b86baaf46888dd45f00c11867a8bed288f506e3fb3deff53b3079`）对真实 bag 逐条重算并查询索引：

- 全 bag 同 header、不同 payload 的组：**114** 组（均为 odom），证明 header-only 会混源；
- 目标 6 条记录全部 `index_row_matches=true`、`source_record_unique=true`：

| 记录 | kind | header time | payload MD5 | 候选 |
|---|---|---|---|---|
| 4131 | rgb | 1732437281.4420066 | `14334cbf7df8afd9d6fc435802f44966` | `[4131]` |
| 4132 | odom | 1732437281.4621224 | `e3ba8d67ecc6628508f05f7583ffab46` | `[4132]` |
| 4136 | odom | 1732437281.4621224 | `d3f1ec04ac895166f44e635b74692e95` | `[4136]` |
| 8224 | odom | 1732437332.6631396 | `9904a9d32b0b3cbc881232717a271c90` | `[8224]` |
| 8225 | odom | 1732437332.6631396 | `c424c13b371a0aec434c941bbf6a2631` | `[8225]` |
| 8228 | rgb | 1732437332.6631396 | `108d45beb243c1be7b92ac2f4873e7d2` | `[8228]` |

- 4132 与 4136 的 header 完全相同、payload 不同；按本键各自唯一。`bag_index` 中两条 position 差 `0.03471 m`、姿态差 `0.34 deg`，属于米级场景下不可忽略的位姿差；CPU 反例 `same_header_pose_difference_preserved` 明确保留了两个不同位姿。
- 8224 与 8225 同理：position 差 `0.03381 m`、姿态差 `0.48 deg`；8228 的图像 header 与这两条 odom 相同。
- 这仍然只证明“若运行时选中该 payload，则可唯一回溯到该 bag 记录”。**实际选中哪一条必须由 PAIR-LIVE-2 的真实 ATS 决定**，本报告不预选。

### 重复与未知

- 两条及以上记录共用同一 `kind+header+payload`：`status=duplicate_payload_candidates`，`source_record_unique=false`，`equivalence=identical_payload_equivalence_class`，保留全部 `record_index`，不取首/尾。
- 运行时有对象、但 sidecar 无此键：`unknown_no_bag_record`。
- 未配置 sidecar：`index_not_configured`。
- 对象从未被 tap 看到、已被逐出或 `id()` 复用：`unknown_missing_receive_tap`，`runtime_recv_id=null`。
- 同一图像 payload 在本 run 配到不同 odom payload：`runtime_odom_conflict=true`，同时保留 `prior_odom_payload_sha256`；不按质量挑选，也不覆盖前一条。

## 字段合同

机器可读合同：`output/s6/tmr_preflight/pair_live_prepare/field_contract.json`，SHA256 `32d1cb8ddc642dab4224f22c3826ac10c4a2e9bd1d27b08accb993c98127b498`。

覆盖：

- `tmr-pair-live-meta-v1`：run、bag/index hash、外参、pose chain、标定；
- `tmr-pair-live-receive-v1`：接收 ID、原 header/seq、接收单调时间、payload 指纹（嵌入 `pair.rgb`/`pair.odom`，不单独成行）；
- `tmr-pair-live-pair-v1`：ATS 所选两侧、候选来源、冲突、w2c/R/T、图像身份与有效内参；
- `tmr-pair-live-decision-v1`：accepted/rejected/flushed/dropped 与 `pair_id` 外键；
- `tmr-pair-live-summary-v1`：接收/逐出/unknown/冲突/决策计数与缓存终态；
- `tmr-pair-live-bag-index-v1`：bag 元数据、逐记录行、`lookup` 全候选。

关键语义已写进合同：runtime ID 只在本 run 内有效；来源唯一性与运行时选择确定性是两列独立字段；unknown 不补值；重复候选不裁剪；不记录像素/张量/设备内存。

## CPU 反例（34 / 34）

命令：

```bash
CUDA_VISIBLE_DEVICES= \
PYTHONPATH=.:/opt/ros/noetic/lib/python3/dist-packages \
/home/zcyf/anaconda3/envs/gs_env/bin/python -B scripts/test_tm_pair_live.py
```

结果：`output/s6/tmr_preflight/pair_live_prepare/test_results.json`（SHA256 `2e7237cc46e1c4de539cd0f797d8e523097f6dcfd6842bb9426053be1c35d692`），`passed=34, failed=0`。

| 反例组 | 覆盖 | 测试 |
|---|---|---|
| 同 header 不同 payload | 两对可分辨、源唯一、pose 不混、runtime ID 不同 | `same_header_two_pairs`, `same_header_payload_sources_unique`, `same_header_source_records_not_mixed`, `same_header_pose_difference_preserved`, `same_header_runtime_ids_distinct` |
| 重复相同 payload | 候选全保留、不唯一、runtime 对象仍在 | `duplicate_candidates_retained`, `duplicate_source_not_unique`, `duplicate_runtime_object_still_present` |
| 单调接收 ID | 严格递增 | `receive_ids_monotonic` |
| 乱序/掉包 | 缺 odom 记 unknown、不伪造 runtime ID | `dropped_odom_is_unknown`, `dropped_pair_has_no_invented_runtime_id` |
| 并发回调 | 无异常、ID 唯一且完整、缓存有界、无逐出 | `concurrent_no_exceptions`, `concurrent_ids_unique`, `concurrent_ids_complete`, `concurrent_cache_bounded`, `concurrent_no_eviction` |
| 缓存逐出 | 逐出计数、容量保持、逐出后查询 unknown | `eviction_counted`, `eviction_cache_size`, `evicted_lookup_is_unknown` |
| 关闭后迟到 | 关闭前可收、迟到不进缓存、gate 计数、不写文件、close 后不增长 | `receive_before_close`, `late_callback_not_cached`, `late_callback_counted_by_gate`, `late_callback_no_write`, `observe_after_close_no_growth` |
| 原字节不变 | RGB payload、odom 序列化字节、转换后 RGB 均不变 | `image_payload_bytes_unchanged`, `odom_serialized_bytes_unchanged`, `image_rgb_not_mutated` |
| 无 RGB 泄漏 | 资产无原始像素、只含身份/元数据 | `no_raw_pixels_in_asset`, `image_identity_present` |
| 默认关闭 | tap 返回空、不建文件 | `default_off_receive_returns_none`, `default_off_has_no_recorder_file` |
| bridge 连接 | pair_id 随帧、图像不被替换、决策按 pair_id 关联 | `bridge_pair_id_attached`, `bridge_image_not_replaced`, `decision_linked_by_pair_id` |

stdout 亦保存在 `test_stdout.txt`（SHA256 `ab344acc47d08a97e7e86d0e2133b404fe61048f236969793bba6d605b08a3ce`）。

## Dry-run

```bash
CUDA_VISIBLE_DEVICES= /usr/bin/python3 scripts/tm_pair_live_capture.py \
  --dry-run \
  --out-dir output/s6/tmr_preflight/pair_live_prepare/dry_run \
  --real-out-dir output/s6/tmr_preflight/pair_live_prepare/reference
```

结果 `dry_run/dry_run.json`（SHA256 `085490563b2b483cfcac66fc25614132108a5d27d55ac1f7d17f38031d796f3d`）：

| 检查 | 结果 |
|---|---|
| `CUDA_VISIBLE_DEVICES=''` | 通过 |
| bag SHA256 与索引一致 | 通过 |
| 冻结 40 在索引中 | `present=40, missing=0, duplicate=0` |
| 标定 `640x480`、`T_lidar_camera` 4x4 | 通过 |
| ROS master 11311 空闲 | 通过 |
| 总判定 | `ready_for_reviewer_signoff` |
| dry-run 启动项 | 无 roscore / rosbag / ROS node / recorder / GPU |

冻结清单 SHA256 `38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4`；冻结身份哈希仍为 `be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5`。dry-run 只检查身份在索引中的存在性，不代表真实 ATS 已选中这 40 帧。

## 架构限制

1. **生产 ATS 只能在 live ROS transport 下观察。** 本任务的 CPU 反例和离线索引证明类/字段/匹配语义，不证明生产时刻的调度顺序与丢弃行为；后者必须由 PAIR-LIVE-2 的真实运行给出。
2. **参考采集是 CPU 接收/转换，不是完整负载。** `scripts/tm_pair_live_capture.py` 故意不把 bridge 挂到 Provider，因此不执行 CUDA LiDAR 投影/深度绑定，也不训练。它不能用于声称 GPU 性能、端到端实时性或现场传感器实证。
3. **ATS 没有超时回调。** 被 ATS 在内部丢弃、从未进入 `sync_callback` 的消息只会在接收缓存中留下记录，最终被有界缓存逐出；它们不会产生配对记录。本任务不猜测这些消息的 ATS 结局。
4. **对象关联依赖 `id(msg)`。** 若 Python 在旧记录被取走/逐出前复用同一对象 id，`token_reused_*` 会显式计数，旧关联标为不可知；不会静默覆盖成新消息。
5. **odom 指纹依赖序列化。** 主路径是 `genpy.serialize()`；fallback 的字节不同，但 sidecar 与运行时使用同一函数，因此自洽。不得把 fallback 指纹与旧 sidecar 混用。
6. **重复载荷仍是等价类。** 若同一图像/里程计被原样发布多次，即使运行时可确定“这一次选了哪个对象”，源 bag 记录仍可能不唯一；报告会保留全部候选而不是任选一条。
7. **参考采集的 Provider split 仅用于决策记账。** 固定 40 的“test”身份来自冻结清单，不因参考采集的 `test_every=8` 而改变；PAIR-LIVE-2 仍须逐帧核对 40/40 身份与固定 test 归属。
8. **recorder 有 CPU 哈希开销。** 每帧 RGB/odom 都要算 SHA256；summary 中的 `observe_us_*` 只是本机观测，不是生产延迟结论。

## 未启动项

- 未启动 `roscore`、`rosbag play`、真实 `SLAMDataBridge`/ATS 采集（PAIR-LIVE-2）。
- 未启动 GPU 四臂、训练、`PAIR-LIVE-3`。
- 未生成参考相机包、未冻结参考 run、未改 split、未读 PSNR 选帧。
- 未修改 `plan.md`、`review` 文档、旧证据，未 commit/reset。

PAIR-LIVE-2 的真实命令已固化在 dry-run 输出中，但在独立 Reviewer 确认以下最小点前不执行：

1. 接收 tap 注册在 ATS 之前，且 `record_pair` 位于 enqueue 之前；
2. `pair_id` 随 `kf` 进入 Provider，accepted/rejected/flushed 均按外键关联；
3. 来源键与 sidecar 生成函数一致，header-only / 到达序号均未参与；
4. 同 header 不同 payload、重复 payload、逐出、关闭后迟到均按合同落 unknown/候选；
5. 默认关闭不产生文件或缓存增长；
6. 参考采集明确标注为 CPU-only、无 LiDAR 深度绑定、无训练。

## 产物

| 文件 | SHA256 |
|---|---|
| `output/s6/tmr_preflight/pair_live_prepare/bag_index.json` | `c3ee8d709f6688cdee47d42cf2210a233a8f3dd015a8565d88aa24bec154d90f` |
| `output/s6/tmr_preflight/pair_live_prepare/source_match_probe.json` | `d862e8d59c8b86baaf46888dd45f00c11867a8bed288f506e3fb3deff53b3079` |
| `output/s6/tmr_preflight/pair_live_prepare/test_results.json` | `2e7237cc46e1c4de539cd0f797d8e523097f6dcfd6842bb9426053be1c35d692` |
| `output/s6/tmr_preflight/pair_live_prepare/test_stdout.txt` | `ab344acc47d08a97e7e86d0e2133b404fe61048f236969793bba6d605b08a3ce` |
| `output/s6/tmr_preflight/pair_live_prepare/dry_run/dry_run.json` | `085490563b2b483cfcac66fc25614132108a5d27d55ac1f7d17f38031d796f3d` |
| `output/s6/tmr_preflight/pair_live_prepare/field_contract.json` | `32d1cb8ddc642dab4224f22c3826ac10c4a2e9bd1d27b08accb993c98127b498` |
| `output/s6/tmr_preflight/pair_live_prepare/task.patch` | `32898a8386aa46b2f39825cabc7b3e3a696fda41acba1101251bf79ea0ce8cf8` |

交付命令与 Reviewer 清单见 `output/s6/tmr_preflight/pair_live_prepare/delivery.md`。

## 复现

```bash
# 1) 重建 bag 索引（仅当前 bag；CPU，无 ROS master）
/usr/bin/python3 scripts/tm_pair_live_bag_index.py \
  --bag output/s6_iso/derived_w1.bag \
  --out output/s6/tmr_preflight/pair_live_prepare/bag_index.json --overwrite

# 2) 真实 bag 源指纹探针（CPU）
/usr/bin/python3 scripts/tm_pair_live_source_probe.py

# 3) 34 项 CPU 反例
CUDA_VISIBLE_DEVICES= PYTHONPATH=.:/opt/ros/noetic/lib/python3/dist-packages \
  /home/zcyf/anaconda3/envs/gs_env/bin/python -B scripts/test_tm_pair_live.py

# 4) dry-run（不启动 ROS/GPU）
CUDA_VISIBLE_DEVICES= /usr/bin/python3 scripts/tm_pair_live_capture.py --dry-run \
  --out-dir output/s6/tmr_preflight/pair_live_prepare/dry_run \
  --real-out-dir output/s6/tmr_preflight/pair_live_prepare/reference
```

真实采集（**未执行**，须先经 Reviewer 签字）：

```bash
CUDA_VISIBLE_DEVICES= scripts/tm_pair_live_capture.sh \
  --bag /home/zcyf/Project/2d-gaussian-splatting/output/s6_iso/derived_w1.bag \
  --bag-index /home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/pair_live_prepare/bag_index.json \
  --calib /home/zcyf/Project/2d-gaussian-splatting/config/pinhole_m3dgr.yaml \
  --out-dir /home/zcyf/Project/2d-gaussian-splatting/output/s6/tmr_preflight/pair_live_prepare/reference \
  --duration-sec 140 --rate 1
```

## Decision

PAIR-LIVE-1 的接线、字段合同、真实 bag 源指纹证据和 34 项 CPU 反例已完成，可交独立 Reviewer 定点复核。真实 ATS 参考采集（PAIR-LIVE-2）和任何 GPU/训练工作仍未启动；在签字前不得把本报告当作“实际选中 4131/8228 哪条 odom”或“40/40 参考包可用”的结论。
