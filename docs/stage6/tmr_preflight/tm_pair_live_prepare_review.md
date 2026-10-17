# PAIR-LIVE-1 生产配对接点与参考采集入口定点审查

Date: 2026-10-22 14:56 CST  
Reviewer: independent review, source/artifacts only  
Task: `plan.md` §12.8.26 `PAIR-LIVE-1`  
Scope: 接收 tap、ATS 选中对象、源 bag 匹配、重复候选、消息不变性、默认关闭、缓存/收尾、固定 test 隔离、`scripts/tm_pair_live_capture.py` 真实 ROS 入口。未重新审查 RUN-END、KF-D/KF-E 等已通过内容，未启动真实 ROS 采集或 GPU。

## 结论

- **PAIR-LIVE-1 的生产接收/配对核心接点：通过（P0）。** 接收 tap 注册在 ATS 之前；ATS 实际调用的 `img_msg` / `odom_msg` 对象被连接；源记录按 `kind|header_nsec|payload_sha256` 匹配，不按 header 猜 `record_index`，也不按到达序号对 sidecar；重复 payload 保留候选集合；原消息字节未被改动；默认关闭时不注册 tap、不建文件。
- **PAIR-LIVE-2 真实 ROS 参考采集：`false`（当前不允许启动）。** `scripts/tm_pair_live_capture.py` 还有几个会直接影响一次性参考 run 证据的确定性问题：可能连到环境中已有的 ROS master、真实 run 不校验冻结 40/固定 test 清单、`capture_meta` 的 Provider 计数在 `shutdown()` 后必然为 0、terminal summary 自报 `closed=false`。在这些问题修复并复验前启动，可能消耗掉唯一一次参考采集却拿不到可冻结的证据。最小修复见 F1–F4。
- 本报告不把 PAIR-LIVE-1 的 CPU/离线证据当作真实 ATS 调度或 40/40 参考包已验证；真实选中仍需 PAIR-LIVE-2 给出。

## 逐项核实

### 1. 接收 tap 是否在 ATS 前（通过）

`ros_bridge.py:157-174`：`flow` tap 先注册，`pair_live` tap 后注册，`ApproximateTimeSynchronizer` 最后构造。ROS noetic `message_filters.SimpleFilter.signalMessage` 按 `callbacks` 插入顺序调用；`Subscriber.registerCallback` 只在末尾追加。因此 tap 在 ATS 的输入回调之前执行。`pair_live` tap 走 `_run_callback`，受 RUN-END callback gate 约束（`ros_bridge.py:341-352`），`stop_accepting` 后的迟到消息被 gate 计数，不进入 recorder。

本项是代码/结构核实，不是真实 ROS 运行证明；真实调度顺序仍由 PAIR-LIVE-2 提供。

### 2. ATS 实际选中的对象与来源（通过）

`_sync_callback_impl` 在 `img_to_numpy` / `odom_to_matrix` 之后、`keyframe_queue.put` 之前，用同一个 `img_msg` / `odom_msg` 调 `record_pair`（`ros_bridge.py:450-455`）。`record_pair` 以 `id(msg)` 从有界接收缓存取记录（`utils/tm_pair_live.py:352-358`），取不到时写 `unknown_missing_receive_tap`，不补时间、不补序号、不猜来源。

来源查询键为：

```text
kind | header_nsec_key | payload_sha256
```

RGB 的 payload 是 `bytes(msg.data)` 原样；odom 是 `msg.serialize()` 的确定性字节（主路径），`scripts/tm_pair_live_bag_index.py` 用同一 `payload_fingerprint` 建 sidecar。`BagSourceIndex.describe` 返回全部候选；`source_record_unique` 与 `runtime_recv_id` 分开记录，符合“来源唯一性/运行时选择确定性分开”的要求。`4131/4132/4136/8224/8225/8228` 的探针均 `source_record_unique=true`；`4132/4136` 同 header 不同 payload，按本键唯一，避免 4cm 级位姿混合。

### 3. 重复等价候选（通过）

`BagSourceIndex.describe` 对同一键的多条记录返回 `duplicate_payload_candidates`、`source_record_unique=false`、`equivalence=identical_payload_equivalence_class` 和全部 `candidate_record_indices`；不取首/尾。CPU 反例 `duplicate_candidates_retained` / `duplicate_source_not_unique` 覆盖。

### 4. 消息不变与小对象留存（通过）

`observe` 只读 header/seq/frame_id/width/height/encoding/step；RGB 只做 `bytes(msg.data)` 拷贝，odom 只向独立 buffer 序列化。`record_pair` 只把转换后的 `image_rgb` 用于 MD5，不写像素、不存 torch/device tensor。CPU 反例检查了 RGB payload、odom 序列化字节、转换后 RGB 不变，以及 JSONL 不含原始像素。

### 5. 默认关闭（通过）

`train_slam.py:2832-2866` 只有在 `--pair_live_record_path` 非空时才 import/构造 recorder；空路径时 `pair_live=None`。`ros_bridge.py` 不注册 tap；`CameraProvider._pair_note` 只做 `getattr`/字典键读取，无文件、无缓存增长。`scripts/test_tm_pair_live.py:320-328` 覆盖了 `_pair_receive` 返回 `None` 和不建文件。未发现默认路径上的持续缓存或 I/O。

### 6. 配对时序与 Provider 决策关联（通过）

`record_pair` 在入队前写 pair 行；`data['pair_live_id']` 随 kf 入队（`ros_bridge.py:468-469`）。Provider 的 `flushed`、`stale`、`identity_*`、`low_motion`、`outlier`、`accepted` 等分支通过 `_pair_note` 追加 `decision` 行，以 `pair_id` 外键关联（`scene/__init__.py:493-512, 550-551, 571-583, 607, 682-690, 751-753, 775-779, 783`）。未改变接纳、窗口、flush、test_every 或身份 split 规则。

### 7. 固定 test 隔离

生产路径的 `CameraProvider` 仍由既有 `identity_split_manifest` 决定 test；本任务没有改 `--tmr_identity_split`、`test_every` 或 `_resolve_frame_split`。生产侧通过。

但参考采集入口 `scripts/tm_pair_live_capture.py:293-300` 构造 `CameraProvider` 时没有传 `identity_split_manifest`，使用 `test_every=8` 的到达计数 split；其 `accepted` 决策的 `split` 不能直接当作冻结 test 归属。`real_capture` 也没有读取/校验 `--frozen`（`check_frozen` 只在 dry-run 调用，见 93-129、173），所以真实 run 的 meta 不含冻结 40 的 hash/行。报告“限制 7”承认 Provider split 只用于决策记账，并要求 PAIR-LIVE-2 逐帧核对；该限制可以保留，但入口至少应在发布前校验冻结文件并在 meta 中留下相关 hash，否则一次性 run 结束后才发现清单/身份不符。见 F2。

## 必须修复（F1–F4）

### F1（blocker）参考采集可能连到环境中的外部 ROS master

`scripts/tm_pair_live_capture.py:263-266` 只把 `ROS_MASTER_URI` / `ROS_HOSTNAME` 放进子进程 `env`，但 `_wait_master()`（220-229）和 `rospy.init_node()`（274）使用当前进程的 `os.environ`。如果用户 shell 已 source 过其他 ROS 环境并设置了 `ROS_MASTER_URI`，会出现：

- 本地启动了 `roscore:11311`，但 `rospy` 连到外部 master；
- `_wait_master()` 可能对外部 master 立即返回；
- `use_sim_time`、话题参数写到错误 master；
- 参考 run 与别的 session 混源。

而当前只检查本机 11311 空闲，不能发现这种情况。这是“任务本地 ROS master”和一次性参考 run 的硬阻断。

**最小修复**：在 `_wait_master` / `rospy.init_node` 之前，显式设置并校验：

```python
os.environ['ROS_MASTER_URI'] = 'http://127.0.0.1:11311'
os.environ['ROS_HOSTNAME'] = '127.0.0.1'
```

把同一份 env 传给 `roscore` / `rosbag play`；用 `rosgraph.Master(...).getUri()`（或 `getPid` 后校验 URI）确认是本机新 master；失败则停止并清理 roscore。

### F2（blocker）真实 run 未校验冻结 40 / 固定 test

`real_capture` 只做 `index` / bag SHA / calibration 检查（257-261），没有调用 `check_frozen`，也没有使用 `args.frozen`；`capture_meta`（333-355）不含冻结文件 hash、40 行身份、`identity_list_sha256`、bag SHA 对应关系或 test 归属。这样一次真实 run 可以在冻结清单缺失、哈希不符、`duplicate>0` 或某图不属于 test 的情况下启动，结束后只能事后发现，违反“40/40 有效且全部固定 test”的验收。

**最小修复**：

1. `real_capture` 调 `check_frozen(index, args.frozen)`，并在发布前要求 `frozen_count==40`、`missing==0`、`duplicate==0`、`frozen['bag_sha256']==index.bag_sha256`、`identity_list_sha256` 与冻结值一致；
2. 逐行核对 `selected` 的 `record_index` / `image_md5` / `payload_md5` / `header_time_sec` 与 bag index 行一致，并用 `identity_split.json` 确认 `split=='test'`；
3. 将 frozen 文件 hash、40 行摘要、identity hash、每图/选中 odom 的最大源 header 水位写入 `capture_meta`；不符即停止，不发布、不重采；
4. 若坚持“Provider split 只用于决策记账”，在 meta 中显式写明 `provider_split_source=arrival_count/test_every=8` 和 `fixed_test_source=frozen_manifest`，避免把冲突的 split 字段当成参考包属性。

### F3（blocker）`capture_meta` 的 Provider 计数在 shutdown 后必然为 0，收尾也可能泄漏

`scripts/tm_pair_live_capture.py:324-331` 在 `finally` 里先 `provider.shutdown()`；`scene/__init__.py:820-829` 的 `shutdown()` 会清空 `_train_cameras` / `_test_cameras`。随后 353-354 行才读取 `len(provider.get_train_cameras())` / `get_test_cameras()`，因此 `capture_meta.provider.train_window/test_cameras` 永远是 `0/0`，不能作为参考 run 证据。

另外，`roscore` 在 267 行启动，而 `rospy.init_node`、recorder、bridge、provider 的构造在 try/finally 之外（274-303）；其中任一异常都会留下 roscore、日志文件和打开的 recorder。`stop_ingest` 超时后仍在 finally 关闭 recorder 也可能让 provider 在 terminal 行之后写 decision。

**最小修复**：在 `shutdown()` 前快照 `len(get_train_cameras())` / `len(get_test_cameras())`；把 roscore 启动后的全部构造纳入同一个 try/finally，finally 中按“停 gate → 停 bag → 停 provider → 关 recorder → 停 roscore → 关日志”的顺序清理；`stop_ingest` 失败时记录 `shutdown_incomplete`，不要在有活跃 writer 时关闭 recorder。

### F4（blocker for evidence）terminal summary 自报 `closed=false`

`utils/tm_pair_live.py:563-581` 在 `close()` 中先 `summary = self.summary()`（此时 `_closed` 仍为 `False`），再写 terminal row，最后才 `self._closed = True`。实测 terminal 行和 `.summary.json` 都是 `closed=false`，与“terminal summary”语义矛盾。报告第 78 行“summary 是最后一行”只描述了行序，未修正这个字段。

**最小修复**：在写 terminal row 前生成 `summary['closed']=True`，并在 `_write_lock` 内写入后立即置 `_closed`（或用一个 `_closing` 标志阻止迟到 writer），使 terminal 行、`.summary.json` 和关闭后 `summary()` 一致；补一个 CPU 断言 `closed is True`。

## 建议在冻结前一并处理（F5–F8，非 F1–F4 的硬阻断）

**F5（P2）`_runtime_odom_by_image` 无界，且并发测试的“no eviction”不是保留证明。** `utils/tm_pair_live.py:288` 的 dict 随每次 pair 增长，没有逐出计数；140s 参考 run 约 2.9k 图，暂时可控，但不符合“短期对象关联有界”的长期合同。另：`scripts/test_tm_pair_live.py:213-240` 的 8×20 并发测试不保留消息引用；实测 160 次 receive 只留下 20 条缓存、`token_reused_rgb=140`、`evicted_rgb=0`。`concurrent_no_eviction` 通过是 id 复用/覆盖的结果，不是 160 条记录都保留。建议把该 map 改成有界 `OrderedDict` 并记录 `conflict_map_evicted`，或明确标注 run-scoped；同时保留消息引用测 96 次逐出，或显式断言 `token_reused_rgb>0` 并改写测试名称/说明。

**F6（P2）recorder 异常可影响 ATS/接纳。** `observe` 直接在 `message_filters` 的 signal 回调里执行，`record_pair` 直接在 `sync_callback` 里执行；畸形消息或 sidecar 异常会抛出，可能中断 ATS signal 链或丢掉当前帧，与“记录器不改变接纳”冲突。建议在 bridge 调用处包 try/except，记录 `recorder_errors`，失败时仍继续原生产路径（pair id 可为空），不要回滚消息或队列。

**F7（P3）测试命令与覆盖。** `scripts/test_tm_pair_live.py:6-7` 的文档命令缺少仓库根路径，直接执行会 `ModuleNotFoundError: utils`；报告中的命令已修正为 `PYTHONPATH=.:...`，应同步测试 docstring。另可加一个不启动 ROS 的断言，验证 `pair_live=None` 时 `img_sub/odom_sub` 没有新增 tap，补足“默认关闭”的结构性证据。

**F8（P3）来源文件 hash/命名。** `PairLiveRecorder` 的 meta/summary 字段 `bag_index_path` 实际写入的是 sidecar 中的 bag 路径，不是索引文件路径；也没有索引文件 SHA。`field_contract.json` 的描述是“Path recorded inside the sidecar”，容易误读。参考 run 的 `capture_meta` 另有 index path/hash，但 `train_slam` 生产 run 的 JSONL 单独看无法定位 sidecar 文件。建议改名为 `bag_path`，增加 `bag_index_source_path` / `bag_index_sha256`；或明确说明只需 bag hash 即可重建。

## CPU 证据

所有检查均为 CPU；未启动 roscore、rosbag、真实 ATS 或 GPU。

| 检查 | 结果 |
|---|---|
| 当前快照 CPU 反例 | Reviewer 重跑 `34/34 passed`（命令见下） |
| bag index | 2,929 RGB + 2,930 odom；5,859 lookup keys；0 个多候选 key |
| 同 header 不同 payload | probe 报 114 组（均为 odom）；`4132/4136`、`8224/8225` 各自唯一 |
| 目标 6 条记录 | probe `index_row_matches=true`、`source_record_unique=true` |
| 冻结 40 | index 中 `present=40 / missing=0 / duplicate=0`；reviewer 另核对 40 行 `record_index/image_md5/payload_md5/header` 与 index 一致，且 `identity_split` 全为 test |
| `4132/4136` odom position 差 | 0.034710 m / 0.3424°（与报告一致；w2c 差值另计，未重新裁定 KF-E） |
| `8224/8225` odom position 差 | 0.033813 m / 0.4767°（与报告一致；w2c 差值另计） |
| dry-run | `ready_for_reviewer_signoff`；GPU off；bag SHA 匹配；11311 空闲 |
| task patch | `git apply --check -R` 通过；仅 9 个任务文件；无 plan/既有 review |

重跑命令：

```bash
CUDA_VISIBLE_DEVICES= \
PYTHONPATH=.:/opt/ros/noetic/lib/python3/dist-packages \
/home/zcyf/anaconda3/envs/gs_env/bin/python -B scripts/test_tm_pair_live.py
```

注意：`output/.../test_results.json` 与 `test_stdout.txt` 是 14:35 的产物，早于 14:39 的 `T_imu_lidar` / `token_reused` 代码变更；reviewer 在 14:50 重跑当前快照仍为 34/34，但报告冻结时应重新生成这两个证据文件，避免“证据 hash 对应旧代码”。

## 放行条件

**PAIR-LIVE-2 = false。** 最小翻转条件：

1. 修 F1（强制本机 ROS master 并校验）；
2. 修 F2（真实 run 前校验冻结 40 / 固定 test，并写入 meta）；
3. 修 F3（Provider 计数快照 + 完整清理顺序）；
4. 修 F4（terminal summary `closed=true`）；
5. 重新生成 `task.patch`、34 项 CPU 证据（针对同一快照），再由 Reviewer 只复核上述增量。

F5/F6 建议在同一次补丁完成；若时间上分开，至少在 PAIR-LIVE-2 参考 run 前明确接受“token_reused 会计数但并发测试不作为保留证明”以及“recorder 异常不阻断生产路径”的限制。F7/F8 可作为文档/字段整理，不单独阻断参考采集。

## 审查快照与 hash

快照时间：2026-10-22 14:56 CST。以下为 Reviewer 实际读取的文件；若 Coder 在本报告之后继续修改，Planner 应以重新生成的 patch/hash 复核，不应把本表的旧 hash 当作最终冻结值。

| 文件 | SHA256 |
|---|---|
| `utils/tm_pair_live.py` | `daa02f3dc0d7484c5c2b14e08c504c77923dfe02ee1ff49fe31c482629089ce7` |
| `scripts/tm_pair_live_capture.py` | `b5454c99de38e3c3980355fb70f3b3cb62ce304687485e76451f1b8260674b5d` |
| `scripts/tm_pair_live_capture.sh` | `aee1cea8e19fabefdb804265d10364eb990a24c76c4fef898ab2c06aae68fa3f` |
| `scripts/tm_pair_live_bag_index.py` | `64ff3f801a90731835de3f49463dfbd4c30cae646bfb7c4e063ff738cc63a8d4` |
| `scripts/tm_pair_live_source_probe.py` | `8a6cec995d2becbcbba5abe26d5284bf3107324cb5f8b7c3c5609e5c97a38b50` |
| `scripts/test_tm_pair_live.py` | `0c7b77247ee5042ca581531f64e96431903458ab31aaed1873b3dc9cff9369f7` |
| `ros_bridge.py` | `58e84a1b45dd879ad9094067f61570480674904a6495fa996045dc6693f78421` |
| `scene/__init__.py` | `56c5e8351690d43c9695a6df58afe22ec98d829be56942bd30133662af36e82c` |
| `train_slam.py` | `4db936bb1b58e3ec390dcab060c2e72a56e06ccfca0a54d4018d74a6b477170d` |
| `output/s6/tmr_preflight/pair_live_prepare/task.patch` | `32898a8386aa46b2f39825cabc7b3e3a696fda41acba1101251bf79ea0ce8cf8` |
| `output/s6/tmr_preflight/pair_live_prepare/bag_index.json` | `c3ee8d709f6688cdee47d42cf2210a233a8f3dd015a8565d88aa24bec154d90f` |
| `output/s6/tmr_preflight/pair_live_prepare/source_match_probe.json` | `d862e8d59c8b86baaf46888dd45f00c11867a8bed288f506e3fb3deff53b3079` |
| `output/s6/tmr_preflight/pair_live_prepare/test_results.json` | `2e7237cc46e1c4de539cd0f797d8e523097f6dcfd6842bb9426053be1c35d692` |
| `output/s6/tmr_preflight/pair_live_prepare/test_stdout.txt` | `ab344acc47d08a97e7e86d0e2133b404fe61048f236969793bba6d605b08a3ce` |
| `output/s6/tmr_preflight/pair_live_prepare/dry_run/dry_run.json` | `085490563b2b483cfcac66fc25614132108a5d27d55ac1f7d17f38031d796f3d` |
| `output/s6/tmr_preflight/pair_live_prepare/field_contract.json` | `32d1cb8ddc642dab4224f22c3826ac10c4a2e9bd1d27b08accb993c98127b498` |
| `output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json` | `38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4` |
| `output/s6/tmr_preflight/m2v/identity/identity_split.json` | `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f` |
| `docs/stage6/tmr_preflight/tm_pair_live_prepare_report.md` | `a735777dfa6dd7f1c2732fe19df87c0426044b3292365a271e755e46b7355e3e` |
| `output/s6/tmr_preflight/pair_live_prepare/delivery.md` | `91aa82ba1dc669d3cf71bc3eb7fe189069ac25d0f31e09517f748fe5858cf27f` |
| `output/s6/tmr_preflight/pair_live_prepare/baseline/tracked_diff_before.patch` | `bcc0c18f2c6010560e9d03447441a59d6dbfa1b720e3d4a2af0d6a309f15aa8d` |

## 未执行/限制

- 未启动 roscore、`rosbag play`、真实 `SLAMDataBridge`/ATS、真实参考采集或 GPU；未用离线 SimpleFilter 替代。
- Coder 的 `tm_pair_live_prepare_report.md` 在本审查期间生成（14:54 版）；本审查只核对其中可复算的 hash、命令、报告声明与代码/产物是否一致，不把报告文字本身当作独立证据。
- 未修改源码、`plan.md`、既有 review、旧实验或 Coder 报告；本文件仅为 Reviewer 输出。
- 未重新裁定 KF-E 的两项歧义位姿；只核实 PAIR-LIVE 的来源指纹可区分同 header 不同 payload。
- 真实 ATS 的调度、丢弃与 40/40 选中仍必须由 PAIR-LIVE-2 的真实运行给出；本报告的 CPU 证据不能替代。
