# OXF-ENTRY 落点：唯一训练前接口修复

**目标与范围。** G6/G7 的现有 Oxford global8 派生进入唯一 TB1-static 训练和独立评测；不更改科学参数、数据或冻结 `output/stage_sota/gs_a6/source/repo`。五项原因及验收细节见 `oxford_causal_replay_conformance.md`。不重启 frontend，不做全系统重构。

**落点。** `output/cross_dataset/oxford_spires/integration/tools/oxford_guard.py` 实施子进程 launch+170 秒硬上限、READY+160 工作截止的时间边界与有界收尾；`cross_dataset/oxford_spires/oxford_eval_run.py` 修 CHW、Sim3 相机姿态、processed→virtual320 同射线；`runs/20261113T_oxford_user_entry_global8/governance/eval_oxford.sh` 或 guard 创建日志父目录。保留 A6 实验副本在线 provider、LatestK4、history/S1、已有 profile 和 test 隔离。不得修改旧 M3DGR 调用合同。

**兼容与测试。** 针对 guard 延迟/缺 READY、截止及进程组退出；实际 CHW renderer 合同到 RGB 指标；非单位 scale 的旋转正交、中心与相机方向；官方 processed K 到 virtual320 映射和有效域；空输出目录下评测入口做 CPU 定点回归。复用已有 READY、队列、射线和来源 CPU 证据；不启动 ROS、bag 或 CUDA 验证。本轮不新增 CLI；如实现确需新增，默认关闭且 `help=` 标 `[OXF-ENTRY, experimental]`，不改变旧入口条件，关闭时由 Architect 定 lifecycle。

**代码健康。** 2026-11-16 初始 `python research/tools/code_metrics.py` 实测 root `train_slam.py` 7339 行、`training()` 3109 行、241 flags；`scene/__init__.py` 2201 行、最长 404 行；scripts 378、utils 40。完整基线在 `output/cross_dataset/oxford_spires/integration/verification/oxf_entry_code_metrics_baseline_20261116.txt`；指标脚本只统计 root，A6 实验副本另注明，不把它当同一数。`training()` 已有长度是存量债务，首选在现有 guard/eval 模块修复，不增加该函数；若证据证明必须作最小调用调整，限本接口并在 round-close Architect checkpoint 标 waiver、记录行数变化，后续按 G12 规则处理，不以债务重新阻断既有实验。Coder 完成后重跑 `code_metrics.py` 并交 Architect checkpoint；仅实际必要变更进入验收。

## OXF-ENTRY 运行后：R4 缺身份的完整性评估修复

实际 attempt 的 `train_console.log:1571–1582` 显示 checkpoint `terminal_004450.pth` 写成之后，`train_slam.py:7394 → r4_flow.close → assess → flow_integrity` 在 `utils/tmr_flow.py:522` 报 `NoneType + str`。实际路径是 `output/cross_dataset/oxford_spires/integration/source/repo/utils/tmr_flow.py`，root `utils/tmr_flow.py` 有同构实现；冻结 `output/stage_sota/gs_a6/source/repo` 不动。R4 `occurrence_id` 是桥接实际观测事件的关联 ID，`participant_occurrence_ids` 是 optimizer completion 的参与输入 ID，并非 source UID、帧序号或可用 0 补缺的计数。

实际 `r4/events.jsonl` 中 4435 条 `optimizer_completed` 的 `participant_occurrence_ids` 均为 `[null]`；如 event_id 31 带 `selection_event_ids:[12]`、`rgb_update_seq:1`。`row_occurrences()` 对非空 participant 列表直接返回 `[None]`，`flow_integrity` 把 None 当作 by-occurrence 键，随后 `oid+':missing receive'` 异常。Oxford causal emitter 的相关路径缺少 R4 receive occurrence 链，不能从后续 selection 或 source UID 猜造历史观测，也不能把所有无 ID 行合并成同一个物理输入。

原 Coder 的最小修复落在 R4 事件关联/评估功能域：过滤无效 ID 前明确记录 missing occurrence 的 unknown/insufficient，禁止把 None 分组或计算为独立 occurrence；对有效 ID 原分支、selection parent、optimizer receipt 和 topic 守恒的判断保持不变。`optimizer_completed` 原始事件数及可验证的 completion/sequence 不因 ID 缺失被重置；缺 receive/source 的跨事件归属和服务守恒记 unknown/insufficient，不能用 0 残差、空异常、合成 ID 或虚假 pass 代替。对 `FlowLedger.close` 正常生成 assessment 和关闭资源的受影响路径做 CPU 检查；已发生的证据只读、缺失的证据如实保留，不重新标记完整科学有效。

CPU fixture 直接选该 run 的真实 `events.jsonl` 连续原始行和实际 event_id/participant/selection 结构，覆盖 `[null]`、无身份的 dequeued/accept、与有效真实 string occurrence 混合、有效 parent 和重复/异常 participant；再针对完整事件文件在 CPU 只读评估，保留已知 optimizer 事件数、缺身份/关联 unknown 和错误证据。对 root 原正常 string-ID fixture 做前后语义等价测试；若两个实现都需修，以同一功能域代码修复并分别测调用入口，不扩大主训练循环。此修复仅 CPU，不新建前端/诊断平台，也不触 CUDA。

## Architect checkpoint — OXF-ENTRY — 2026-11-17

root 实测 `train_slam.py` **7339→7339** 行、`training()` **3109→3109**、flags **241→241**；`scene/__init__.py` 2201 行；scripts **378→378**、utils **40→40**，相对 `integration/verification/oxf_entry_code_metrics_baseline_20261116.txt` 与 `oxf_entry_code_metrics_after_20261116.txt` 无增长。ignored Oxford A6 实验副本 `training()` **3951→3952** 行：增加一行 `flow=r4_flow` 到既有 causal bridge 构造；这是独立于 root 的指标。root/副本此前 `tmr_flow.py` 为 726/728 行、`flow_integrity` 各 148 行；原冻结 A6 不修改。

本轮 guard 新增 `--hard-sec`、`--work-sec`、`--startup-sec`、`--watermark-path` 为 `[OXF-ENTRY, experimental]`，不宣称 adopted；继续标为 experimental，未晋升 adopted；后续由 Planner 根据使用状态决定保留或退役。CPU helpers 为既有 `integration/tools/oxford_guard.py` 与 Oxford eval/causal 功能域和针对性 tests；旧 A6 冻结/实验副本及 root 同名代码并存是明确的历史兼容边界，不做无依据删除。**最终 verdict：waiver**。root `training()` 3109 行无增长；A6 副本增长 1 行仅注入已有 `r4_flow`，属于已审的最小接口，既有 3951 行长函数债务按 G12 规则交后续处理。证据为 `integration/verification/oxf_entry_code_metrics_baseline_20261116.txt`、`oxf_entry_code_metrics_after_20261116.txt` 及 `docs/graduation/oxford_user_entry_run_report.md` 的 post-review CPU 修复记录；独立定点关闭为 accept_with_limits。原冻结 `output/stage_sota/gs_a6/source/repo` 保持禁改。

### producer→collector 一次性修复接口

直接调用链已确认：live `SLAMDataBridge` 的 R4 receive tap 用 `FlowLedger.new_occurrence(topic)` 创建本次输入发生 ID，放入 keyframe 的 `flow_occurrence_id`；`CameraProvider._keyframe_to_camera` 原样复制到 camera，训练 `selected` 及 optimizer `participants=[camera.flow_occurrence_id]` 沿用该值。Oxford `CausalReplayBridge._build_data/_release` 虽有 native source UID 和 `input_provenance`，未传 R4 flow，也未生成 `flow_occurrence_id`；因此这次缺口位于 adapter→既有 R4 接口，而非 CameraProvider 丢失已有 ID。历史 replay NPZ 中 source UID 能识别帧，却不能证明过去发生过 R4 receive tap；本次历史 4435 个 null 仍保持 unknown，不重写事件。

后续运行若该 adapter 启用 R4，在 `train_slam.py` 构造 emitter 时注入可选现有 `r4_flow`；每次实际释放的 keyframe/cloud 用 `flow.new_occurrence('rgb'/'cloud')` 生成**该次 replay 发生 ID**，写入 `flow_occurrence_id`，在 emitter 实际 release/enqueue/drop 处记录含原 source UID、source time 与 release provenance 的 replay 域事件。source UID 用于关联证据，不直接替代每次 occurrence；同源重放也可区分。事件语义明确为 replay release，不伪造 live ROS `rgb_received/cloud_received` 或 ATS `synced`。collector 对 replay release 域关联后续 enqueue/dequeue/accept/selected/optimizer receipt，缺真实 ROS receive/source tap 继续标 unknown，不能因此宣称 live 端到端已观测；对现有 live ROS ID/stage 合同及不传 flow 的旧调用保持原样。与上述 null 安全处理同一 CPU 返修，禁止回填本次历史。

fixture 覆盖真实 `CausalReplayBridge → CameraProvider` 接受 camera 的 ID 保持、selected 与 optimizer participant 使用同一 ID、replay release/drop 与 source UID 的映射，以及未启用 flow 时旧行为；同时用实际历史 `[null]` 事件验证 collector 如实 unknown，现有 live `rgb_received→synced→enqueued` fixture 行为不变。无需重跑 frontend/CUDA，replay 和 live 的服务计数分别标注域，不把 replay release 冒充 live 接收。

## 只读发现：Oxford 末段 pose gate 参考冻结

`integration/source/repo/scene/__init__.py:981–985` 用 `cam.camera_center` 比较上一次接受 camera 的 world 中心，非直接比较 T_cw 平移列；`scene/cameras.py` 从 world-view 逆矩阵取相机中心，表示方向正确。`_prev_cam_center/_prev_w2c_R` 只在通过 pose、身份及训练 rate gate 后更新（约 1045–1101 行）；outlier 和 rate reject 均不推进该参考。这是原 last-accepted 语义，并非意外写入错误矩阵或偶然变量冻结，但固定 2m 门会在连续轨迹离开上一接受点后产生自锁。

本次只读核实：最后 admitted train 源时 `1710256791.027396` 的 world center 为约 `(57.3333,-21.7453,2.5579)` m；源时 `1710256792.7773767` 已距该固定点 `2.20015m`（1.74998s），超过默认 2m；最后日志对应的 outlier 源时 `1710256803.027256` 距该点 `14.72098m`（11.99986s），与训练日志 `14.721m` 一致。全源相邻帧均小于 1m 的统计与 last-accepted 相隔约 12s 的大位移并不冲突。当前证据支持“对旧接受点的大累计位移导致持续拒绝”，不支持把该日志称为前端单帧大跳或 T_cw 平移误用；先前是否因速率门/丢帧等错过临界可接受帧，本检查未归因。

这暴露跟踪连续移动时无重新接纳路径的设计风险，而非对本次结果作事后修正。若 Planner 立项后研究修复，建议在单独 CPU 卡明确区分**有效已观测 pose 连续性**与**训练已接受参考**，使 rate/训练拒绝不默默冻结连续跟踪参考，同时保留真正坏跳拒绝、test 隔离和原 frozen TB1 默认不变；先用真实末段回放输入与纯函数 fixture 验证连续移动越过 2m、单帧真实跳变、缺帧/恢复，以及全局刚体变换下判断一致。不要更改既有实验数据或重算当前 NVS，不将该风险等同已证实的画质根因。

**pose gate 后续落点（未实施，待审批）：** 在 `CameraProvider` 接入/运动判断处为连续性维护独立的 last source-trusted 位姿，只在通过明确源身份与连续性信任条件时推进；继续用独立的 last train-admitted 状态控制训练准入/限频。新语义须显式选择并先通过 CPU 合同测试；原 legacy 和冻结 TB1 的已接受参考语义保持不变。具体可信判据和恢复规则由后续获批方案决定，不在此轮实现。
