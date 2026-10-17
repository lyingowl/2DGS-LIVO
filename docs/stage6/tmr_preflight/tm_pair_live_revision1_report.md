# PAIR-LIVE-1-R1 定向修复交付

Date: 2026-10-22  
Task: `plan.md` §12.8.26 `PAIR-LIVE-1-R1`  
Input review: `docs/stage6/tmr_preflight/tm_pair_live_prepare_review.md`  
Baseline: `output/s6/tmr_preflight/pair_live_prepare/revision1/baseline_reviewed/`

## 结论

只修复独立 Reviewer 的 F1–F6，并顺手完成 F7/F8 字段与测试补充。当前快照 CPU 测试 **75 checks / 18 test functions，75 passed / 0 failed**；固定 40 的可复核 dry-run 为 `ready_for_reviewer_signoff`，`40 present / 0 missing / 0 duplicate / not_test=0`。

**PAIR-LIVE-2 真实参考采集仍未启动，状态仍是 `false`。** 本 R1 没有启动 ROS master、`rosbag play`、生产 recorder 或 GPU；没有生成任何真实参考包。真实采集需 Planner 安排只复核 F1–F6 增量后再放行。

未修改 `plan.md`、既有 Reviewer 报告或旧报告；旧 `task.patch`、旧报告和 reviewed 字段合同均保留在 `revision1/baseline_reviewed/`。

## F1–F6 增量

### F1 任务本地 ROS master

`scripts/tm_pair_live_capture.py`：

- `force_local_master_env()` 将当前进程强制设为 `ROS_MASTER_URI=http://127.0.0.1:11311`、`ROS_HOSTNAME=127.0.0.1`，并移除 `ROS_IP`，不再继承调用环境中的外部 master。
- `child_env()` 将同一组变量传给 `roscore` 和 `rosbag play`，本进程与子进程一致。
- 启动前要求 11311 空闲；`_wait_master()` 校验实际 `getUri()` 等于任务本地 URI，并要求 master 返回 PID；同时检查 `roscore` 进程未退出。校验结果写入 `capture_meta.ros_master.verified`。

### F2 发布前固定 40 / identity split / 逐行源校验

`check_frozen()` 在任何 ROS 进程启动前执行，写入 `preflight.json`；不满足即停止：

- `frozen_count == 40`、`selected == 40`；
- frozen bag SHA256 与 sidecar/index 一致；
- `identity_list_sha256` 由 reviewed 的 `identities` 重新 canonical hash 后核对；
- `identity_split.json` 文件 SHA256 与 frozen 的 `source_split_sha256` 一致，且 split bag SHA 一致；
- 逐行核对 `record_index`、`image_md5`、`payload_md5`、`header_time_sec`、`width`、`height`、`encoding`，并核对所有 40 条 `split == "test"`；缺失、重复候选、字节/索引不一致分别计数；
- 记录每条 frozen RGB 的源 header 水位，以及选中 odom 的最大源 header 水位（`max_frozen_rgb_header_nsec_key` / `pair_evidence.max_selected_odom_header_nsec_key`）。

真实 `capture_meta` 包含 `preflight`、固定 40 逐行摘要、identity/patch hash、`pair_evidence` 与 `evidence_valid`。

### F3 关停前快照、完整异常清理、writer 隔离

`real_capture()` 在 roscore 启动后把全部构造（recorder、bridge、provider、bag、等待循环）纳入同一个 `try/finally`：

- `provider_snapshot` 在 `stop_ingest()` 之后、`provider.shutdown()` 之前采集，如实记录 `train_window` / `test_cameras` / `has_cameras`；snapshot 本身异常会被包含并写入 `provider_snapshot.error`，不会逃出 `finally` 阻断 recorder/roscore 清理，同时使证据无效；
- 正常顺序固定为 gate → bag → provider → recorder → roscore；`finally` 对未完成的步骤按相同顺序补做；
- 初始化失败、bag 异常、`stop_accepting`/`stop_ingest` 异常都会写入 `shutdown.errors` / `capture_error`，并使 `evidence_valid=false`；
- `stop_ingest` 失败时标记 `shutdown_incomplete`，并**不关闭可能仍有活跃 writer 的 recorder**；此时 `terminal_closed=false`、证据无效；只有 provider 线程已停止才 `recorder.close()`。

### F4 terminal `closed=true`

`PairLiveRecorder.close()`：

- 在写 terminal 行前先置 `_closed=True`；
- terminal 行用 `force=True` 写入，因此不会被关闭检查丢弃；
- terminal 行、`.summary.json`、关闭后 `summary()` 的 `closed` 均为 `true`；
- 关闭后的 observe/写请求被拒绝并计数，terminal 之后不会再出现业务记录；`close()` 幂等。

### F5 冲突 map 有界 4096 并报告逐出

`_runtime_odom_by_image` 改为 `OrderedDict`，默认 `conflict_map_max=4096`。每次插入新 image payload 后按 LRU 逐出，累计 `conflict_map_evicted`；summary 输出 `conflict_map_size` / `conflict_map_max`。真实逐出计数会体现在证据中，不会静默丢历史。

### F6 recorder 异常不中断 ATS / 接纳路径

`ros_bridge._pair_receive`、`sync_callback` 的 `record_pair`、queue-full `note_decision`，以及 `scene.CameraProvider._pair_note` 均捕获 recorder 异常：

- ATS 仍收到原消息，原 keyframe 仍入队，原 accepted/rejected 决策不中断/不回滚；`pair_live_id` 允许为空；
- 失败调用 `recorder.record_error()`，设置 `evidence_valid=false`，并记录 `recorder_errors` / `last_error`；
- bridge 暴露 `pair_live_stats()`，capture_meta 和 summary 都能看到失效原因；
- 只有初始化阶段无法建立 recorder 时才 fail-fast，运行期不阻断生产路径。

## F7/F8

- 测试 docstring 的 `PYTHONPATH` 已改为 `PYTHONPATH=.:/opt/ros/noetic/lib/python3/dist-packages`。
- 新增不启动 ROS 的结构性 tap 测试：`pair_live=None` 时每通道只有 ATS tap；开启后每通道恰好多 1 个 pair tap，且 pair tap 在 ATS 前。
- recorder meta/summary 的 misnamed `bag_index_path` 改为 `bag_path`，新增 `bag_index_source_path`、`bag_index_sha256`；`BagSourceIndex.load()` 记录 sidecar 自身路径与 SHA256。
- `field_contract.json` 已同步 F4/F5/F6/F8 字段和 reference-capture 检查项。

## 当前快照证据

测试命令：

```bash
CUDA_VISIBLE_DEVICES= \
PYTHONPATH=.:/opt/ros/noetic/lib/python3/dist-packages \
/home/zcyf/anaconda3/envs/gs_env/bin/python -B scripts/test_tm_pair_live.py
```

结果：`75 passed / 0 failed`（18 个测试函数，75 个 check）。`test_stdout.txt` 中两条 `[PAIR-LIVE] ... injected ... fault` 是 F6 故障注入的预期日志，不是失败。

覆盖的定点反例包括：

- 保留消息对象引用时的真实 cache 逐出（160 条 → 96 条逐出，token 不复用）；
- 冲突 map `conflict_map_max=2` 的真实逐出与计数；
- terminal 行/`.summary.json`/关闭后 `summary()` 的 `closed=true`、重复 close、关闭后写入拒绝；
- recorder `observe` / `record_pair` / `note_decision` 故障旁路，原入队与决策继续；
- 污染调用环境后强制本地 master、外部 URI 拒绝、本地 URI/PID 校验；
- 初始化已存在文件失败不截断、失败清理；provider 计数快照异常被包含且不会跳过后续清理；
- 真实 frozen/index/split 的 40/40 预检，以及损坏 frozen 副本拒绝；
- 默认关闭无 tap、开启后精确新增 tap 且顺序正确；
- F8 meta/summary 字段。

固定 40 dry-run：

```bash
CUDA_VISIBLE_DEVICES= /usr/bin/python3 scripts/tm_pair_live_capture.py \
  --dry-run \
  --out-dir output/s6/tmr_preflight/pair_live_prepare/revision1/dry_run \
  --real-out-dir output/s6/tmr_preflight/pair_live_prepare/reference_r1
```

结果：`verdict=ready_for_reviewer_signoff`，`frozen_count=40`、`present=40`、`missing=0`、`row_mismatch=0`、`duplicate=0`、`not_test=0`；全部 8 个 preflight check 为 true。`max_frozen_rgb_header_nsec_key=1732437367880181729`。此命令不启动 roscore/rosbag/recorder/GPU。

## Patch 与基线

R1 基线由原始 pre-image + 旧 `task.patch` 重建，未覆盖工作树；reviewed 的 9 个源码 hash 在 `revision1/baseline_reviewed/files.sha256`，旧 patch/报告/字段合同 hash 在 `baseline_reviewed/artifacts/`。

- R1 增量 patch：`revision1/task_r1.patch`  
  SHA256 `6e03be7c1b4a47003100beed5770890778ce5758331d15670d56949051b72be1`  
  内容：reviewed → 当前快照，8 个文件（其中 wrapper 为 executable-bit-only；其余为 F1–F8 改动）。
- 完整任务 patch：`revision1/task.patch`  
  SHA256 `e03cbaca4afdee647c6eb50afe9945e5a145e320411f20c9026bf378b165b72f`  
  内容：原始 pre-image → 当前快照，9 个文件（含新增文件）。
- 当前字段合同：`output/s6/tmr_preflight/pair_live_prepare/field_contract.json`  
  SHA256 `fcee28135c5a7058b698c1c76089b0d349759c9f637f95b6975f08d33fbb9181`  
  reviewed 基线字段合同 SHA256：`32d1cb8ddc642dab4224f22c3826ac10c4a2e9bd1d27b08accb993c98127b498`。
- 当前测试结果：`revision1/test_results.json`  
  SHA256 `d8ed7ab1292cb39d21c4b3a75dd911f86f22679ea21eadd88e1aa4f33905ac17`。
- dry-run：`revision1/dry_run/dry_run.json`  
  SHA256 `e37219ade9c60ed8c44adf94c60b1201f781872b6fefdeb3142ac41edbcc198b`。
- 全部产物 hash：`revision1/artifacts.sha256`；源码 hash：`revision1/source.sha256`。

两个 patch 均已用 `patch -p1` 回放验证：R1 从 reviewed 快照恢复、完整 patch 从原始 pre-image 恢复，9 个文件均与当前快照逐字节一致。

## 未启动项与边界

- 未启动真实 ROS 参考采集（PAIR-LIVE-2 仍为 `false`）；未启动 roscore、`rosbag play`、生产 recorder、训练或 GPU。
- 未修改 `plan.md`、既有 review、旧报告或旧 `task.patch`；未 commit/reset。
- 本 R1 只提供可复核的 CPU/离线证据；真实 ATS 40/40 参考包仍需 PAIR-LIVE-2 放行后采集。
