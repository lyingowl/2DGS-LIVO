# PAIR-LIVE-1-R1 定点复核

Date: 2026-10-22  
Scope: 只复核 `tm_pair_live_prepare_review.md` 的 F1–F6 与 `revision1/task_r1.patch`；未启动真实 ROS/GPU；未修改代码、plan、旧 review 或旧证据。  
Snapshot（首轮）: `task_r1.patch` sha256 `0d68d227d133aceb9d92e3dd74b638fbbed2f67f4189232d992853fe2a82a4bf`；当时 `source.sha256` 中仅 `scripts/tm_pair_live_capture.py` 与 `scripts/test_tm_pair_live.py` 在后续发生增量，其余 7 个源文件未变。首轮 F1–F6 审查基于该快照。

晚到增量（15:21–15:22）: `task_r1.patch` 更新为 `6e03be7c1b4a47003100beed5770890778ce5758331d15670d56949051b72be1`；`source.sha256` 更新为 capture `fda69f815f2b91d2de0442a17507b0e7d8255501e17a8d710402c53cafaa5cf8`、test `1f4cb6050e3cc26b933fc1ff7bd0c31acb15a71efde6ecdf27c3b7d2c9f387c6`，其余 7 项与首轮一致。`sha256sum -c source.sha256`、`sha256sum -c patch.sha256`、`sha256sum -c artifacts.sha256` 全部通过；当前树可反向应用新版补丁。增量主体是 `_provider_snapshot()` 包装、两处调用替换、`evidence_valid` 排除 snapshot error，以及 1 个 CPU 反例 `test_provider_snapshot_failure_contained`；另有一处 `_stop_process()` 的统一异常保护，未在 Coder 的“仅 `_provider_snapshot`”简述中点名，但同属 F3 清理硬化，不改变配对/接纳语义。`test_stdout.txt` 为 `75/75 passed`，dry-run 仍为 `ready_for_reviewer_signoff`；本轮未重跑全套，只对 `_provider_snapshot` 的坏/好 provider 做了定向检查。晚到报告现已在 `artifacts.sha256` 中且 hash 通过；未复审报告全文。

## 结论

**PAIR-LIVE-2 = true（晚到增量复核后维持）。** F1–F6 未发现阻断项，允许启动一次真实参考采集。真实参考包冻结前仍需核对运行时 40/40 覆盖（见 R3），这不是启动阻断。

## F1–F6

| 项 | 结论 | 复核要点 |
|---|---|---|
| F1 | 通过 | `real_capture` 在 import/`init_node` 前调用 `force_local_master_env()`，`child_env()` 同时约束 `roscore`/`rosbag`；`_wait_master` 用 `getUri()` 校验 `127.0.0.1:11311`、读取 `getPid()` 并检查 `roscore` 存活；发布前检查 11311 空闲。CPU 反例覆盖外部 `ROS_MASTER_URI`/`ROS_HOSTNAME`、错误 URI 拒绝和正确 URI 接受。 |
| F2 | 通过 | `check_frozen` 在 `roscore` 前执行；40 行逐一核对 bag index 的 `record_index/image_md5/payload_md5/header_time_sec/width/height/encoding`，并用 `identity_split.json` 要求 `split=='test'`；校验 frozen/split/identity/bag hash。`preflight.json` 与 `capture_meta` 记录 frozen/split hash、identity hash、RGB 最大源 header 水位；失败即 `SystemExit`，不启动发布。 |
| F3 | 通过 | `roscore` 后的 rospy、recorder、bridge、provider、bag 全部纳入 try/finally；`provider.shutdown()` 前快照 `train_window/test_cameras/has_cameras`；仅 `provider_stopped` 时关闭 recorder；顺序为 gate → bag → provider → recorder → roscore → 日志；`stop_ingest` 失败写入 `shutdown_errors`，不关闭可能仍有 writer 的 recorder。 |
| F4 | 通过 | `close()` 先置 `_closed=True`，再生成 `closed=true` 的 summary，使用 `force=True` 写 terminal 行，再写 `.summary.json`；重复 close 返回 `closed=true`；迟到 observe 不再增长。CPU 覆盖 terminal 为最后一行、terminal/summary 均为 `closed=true`、close 幂等。 |
| F5 | 通过 | `_runtime_odom_by_image` 改为有界 `OrderedDict`，超过 `conflict_map_max` 逐出并计 `conflict_map_evicted`；并发反例保留 160 个消息引用，`cache=64` 时 `evicted_rgb=96`、`token_reused_total=0`、runtime ids 完整。 |
| F6 | 通过 | bridge 的 `observe`、`record_pair`、drop 决策和 provider 的 `_pair_note` 均包住 recorder 异常；失败调用 `record_error` 使 `evidence_valid=false`，原 ATS/接纳路径继续，`record_pair` 失败时仍入队且图像字节不变。CPU 注入 observe/record_pair/decision 故障均通过。 |

## 独立 CPU 证据

- 当前快照 `scripts/test_tm_pair_live.py`：`74/74 passed`（CPU，未启动 ROS/GPU）。
- 实际 `check_frozen` 复算：`frozen_count=40`、`present=40`、`missing=0`、`row_mismatch=0`、`duplicate=0`、`not_test=0`；40 行均为 `present_unique` 且 `split_status=test`；identity hash 一致；RGB 最大冻结源水位 `1732437367880181729`。
- 篡改 frozen 的 `payload_md5` 后：`ok=false`、`row_mismatch=1`，确认错清单不会进入发布。
- `revision1/dry_run.json` 为 `ready_for_reviewer_signoff`，GPU 关闭、bag SHA 匹配、11311 空闲；`task_r1.patch` 反向应用检查通过。

## 非阻断残留

1. **F1 身份绑定**：`master_pid` 只记录，未与 `roscore` 进程/进程树比较；由端口预检、`getUri()` 和 `roscore` 存活检查兜底，本轮不阻断。
2. **F2 索引文件 TOCTOU**：preflight 未把检查时的 bag index 文件 hash 嵌入自身；二次 load 的 “changed” 检查对当前文件自比，保护较弱。meta 与 recorder meta 已记录索引路径/hash，建议冻结时交叉核对。
3. **F2 后置验收**：`capture_meta.evidence_valid` 不要求 `pair_evidence.frozen_identities_seen==40`，也不要求 `runtime_odom_conflicts==0`。启动不受影响；**冻结参考包前必须检查 `pair_evidence.frozen_identities_seen`、`frozen_identities_missing` 和冲突字段**，不能只看 `evidence_valid`。
4. **F5 内层集合**：外层冲突 map 有界，但单个 image key 的 odom set 未单独设上限；在本次约 140s 参考规模下不构成阻断。

## 放行

PAIR-LIVE-2 = **true**。使用本轮 `task_r1.patch`/`source.sha256` 对应源码启动一次真实采集；采集后按 R3 核对 40/40 与冲突，再决定冻结。若只用 `evidence_valid==true` 作为唯一验收，需先补 R3 的运行时覆盖 gate。
