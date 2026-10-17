# KF-E 执行准备独立复核（AUX-UNK + 固定 40 终点评测）

日期：2026-10-22  
范围：仅 PAIR-LIVE-3 / §12.8.25 KF-E 实施冻结的生产接线、prepare/dry-run 与 CPU 证据。  
未启动 ROS/GPU，未改源码、plan、旧证据，不重审 RUN-END、PAIR-LIVE 已通过核心或旧阶段。

## 裁决

**gpu_ready = false。不启动四臂，不消耗 559.477028 s 预算。**

默认 `skip`、AUX-UNK 局部视图、future/非法 RGB 拒绝、固定 40 身份与位姿、同 snapshot
digest/epoch 检查、水位原点、参数唯一差异均未发现功能性反例；但正式执行仍缺三个前置，
不能把 prepare/dry-run 的通过等同于可执行。

| 阻断 | 事实 | 最小修复 |
|---|---|---|
| **B1 时钟域需 pin false + 核验** | 正式四臂明示 `recv`：`ros_bridge` 中 `recv_ts=rospy.Time.now()`，`chosen_ts=recv_ts`；Provider 年龄分支为 `now_ts=rospy.Time.now() if /use_sim_time else time.time()`，`kf_ts=kf['ts']`。当 `/use_sim_time=false` 时两处都是 wall，`keyframe_age/recv_age` 是 wall-to-wall 接收延迟；header 只进 `header_ts`/来源/`_lidar_query_ts`/水位。pf1 发布原消息、按 bag record + `time.monotonic` 配速；优化截止也是 monotonic。参考 capture 的 header 历史年龄缺陷不能未经域表映射套到 recv。 | run-start 前在 task-local master 于 init 前显式 `/use_sim_time=false`，init 后断言 param 为 false、`rospy.Time.now()` 为 wall epoch，并记录 wall `recv_ts`/`header_ts`/monotonic 与 `recv_age<4 s`。不改 recv→header、不加 `/clock`、不改阈值。若未来改用 sim，才需 `/clock` 并保持所有 ROS 接收/年龄字段同 sim 域，header 仍只作来源，截止仍 monotonic。 |
| **B2 无 attempt/首失败停止控制** | `scripts/tm_kf_e_runner.py` 的 `main` 只有 `prepare`/`dry-run`，没有 `run`、`--execute`、attempt root 或 `not_started`；四臂命令直接写死 `runs/<arm>`。首个 publisher/train/ready/handshake/terminal/receipt/固定 40 评测失败时，没有编排器阻止后臂。 | 给 KF-E 加 `run --execute`（或明确复用已审 N5 supervisor 并写死 KF-E 包入口）：创建独立 attempt、串行启动、≤10 s 发布宽限、任一失败停止后臂并保留日志/attempt，未启动臂标 `not_started`。 |
| **B3 AUX 执行反例不足** | `test_aux_unknown_policy.py` 27/27 中大部分是 helper 调用与 AST 静态断言；它没有执行生产训练循环，因此不能单独证明“RGB loss 实际执行、`lidar_depth_loss` 实际为 0、mask/candidate/voxel 实际为空”。生产接线逐点核对未发现行为错误：drop 分支无 `continue`，深度/multiframe/候选/voxel/深度 loss 均受 `None`/空候选 guard；但这是静态证据。 | 在不扩平台前提下，把 drop 后的消费段抽成可 CPU 执行的函数，或用只读分支追踪器 + fake render/loss 执行：断言 RGB loss 被调用、depth loss==0、深度 mask 空、candidate 空、`voxel.update` 0 次、共享 Camera 四字段前后不变，且 future/RGB-invalid 仍 skip。 |

### B1 补正：正式合法方案是 wall recv，不是 sim

按 `ros_bridge` 的 recv 分支、Provider 年龄分支和 pf1 发布合同重审：

| 字段/时钟 | 所属域（正式冻结基线） | 用途 |
|---|---|---|
| `header_ts` / `odom_header_ts` / `lidar_cloud_ts` | bag/ROS source header | 来源、`_lidar_query_ts`、LiDAR dt、R3 进度/水位 |
| `recv_ts` / `chosen_ts` / `kf['ts']` / Provider `now_ts` | wall receive，`/use_sim_time=false` | `keyframe_age`/`recv_age`、调度；不是 header 与 wall 混减 |
| `bag_progress_sec` / `publication_origin_sec` | bag record/source | release plan、R3 边界、固定 40 水位 |
| `ready`/optimization deadline | `time.monotonic_ns` | 139.869257 s 截止；不从 header/wall 推 |
| `lidar_depth_dt` | source header 差 | 0.1 s 门限，保持 |

因此：

- 正式 recv 臂不需要 `/clock`，也不应把 recv 改成 header；把 recv 改成 header 会改变已冻结调度语义。
- 参考 capture 的“全 stale/历史年龄”是 header（或 sim 初始化失败）域的缺陷，不能直接套到 recv。
- 必须避免 `rospy.Time.now()` 在 bridge 回调与 Provider 循环之间因 `/use_sim_time` 切换而跨域；故应在 init 前 pin false 并在预算开始前核验。
- 若未来确实要 sim，才需要 `/clock`，并要求 `recv_ts`、`chosen_ts`、Provider `now_ts` 全在 sim 域；header 仍只作来源/进度，截止仍 monotonic。当前候选没有这个需求。

## 已核对通过项

- **默认 skip 保持 baseline**：`--aux_depth_unknown_policy` 默认 `skip`；`ctl` 四臂显式 `skip`，`cand` 显式 `drop_depth_continue_rgb`。`dry_run.json` 同 seed 仅 policy 与路径字段不同，N=0、窗口 32、reset 0.1、139.869257 s 未变。
- **隔离接点**：`_aux_depth_call_decision` 只返回调用局部 `view`，不写 Camera；unknown 时 `depth=None`、`dt=inf`、`cloud_ts/provenance=None`。单帧深度、multiframe 回填、`dynamic_mask_from_depth`、`_dynamic_mask_to_world_points`、`dynamic_voxel_map.update`、`lidar_depth_loss` 均有 `lidar_depth is None`/空候选 guard；future 与非法 RGB 在 AUX gate 之前/之内仍拒绝。
- **共享 Camera**：未发现 `cam.lidar_depth = None` 一类永久改写；同一 Camera 重复调用由 helper 重新判定。
- **固定 40**：真实参考包 40/40、全部 `split=test`、identity hash 与 frozen manifest 一致；`load_manifest` 拒绝缺帧/重复/非 test/hash 不符。
- **实际位姿**：定点抽取 4 张核对 `Camera` 约定。`build_cameras` 传 `R=w2c[:3,:3].T`、`T=w2c[:3,3]`，按 `getWorld2View2(...).T` 与 `camera_center=inv()[3,:3]` 计算，和参考 `T_world_lidar @ inv(T_lidar_camera)` 中心最大差约 `2.4e-7 m`；若误传 `R=w2c[:3,:3]`，差 >0.67 m。转置是生产约定，不是错误。
- **同 snapshot digest/epoch**：`validate_rows` 要求 40 行同一 `snapshot_digest`、`map_epoch`、`n_gaussians`，且与 terminal 的 `snapshot_digest/snapshot_epoch/n_gaussians` 一致；overrun/receipt 不完整拒绝。`run_terminal_fixed40` 只调用一次 `probe.batch`，评测耗时单列。
- **CPU 本地相机不回流**：`utils/terminal_eval.py` 不引用 `CameraProvider`/`get_train_cameras`/`get_test_cameras`；评测相机在训练结束后本地构造，不注册训练 Provider。
- **源水位原点**：参考 `bag_start_time_sec` 与 `pf1` `publication_origin_sec` 均为 `1732437229.7428532`；RGB/选中 odom 最大 header 均为 `1732437367880181729`，归一化最大进度均为 `138.137328609 s`。报告写 `138.137328624` 是浮点格式差异（约 1.5e-8 s），不影响判断。
- **命令与参数**：`commands.json` 无 `...`/`<ATTEMPT>` 占位符；四臂串行 `ctl_s0→cand_s0→ctl_s1→cand_s1`；同 seed 唯一行为差异为 AUX policy。publisher 速率 1.0、hard limit 150、LiDAR dt 0.1 未放宽。

## 仅代码级通过、不能由 fake 单测代替的项

- **生产 `probe.batch` / terminal 合同**：签名兼容 `batch(phase, cameras, domain=...)`；真实 `R3Probe.batch` 行含 `snapshot_digest`、`map_epoch`、`n_gaussians`、`mask_id`、`measurement_status`，terminal 含 `snapshot_digest/snapshot_epoch/n_gaussians/receipt_status/overrun_contaminated/consumed_progress_max`。字段合同对齐，但 `test_tm_kf_e_execution.py` 用 `_FakeProbe` 并 monkeypatch 了 `build_cameras`，不能作为真实渲染/真实 probe 已执行的证据。该测试实际 **28/28**，报告写 26/26，需勘误。
- **固定 40 位姿**：上述 4 张为 Reviewer 额外 CPU 定点，不是生产测试内置；建议最小补一个纯 CPU 位姿合同正例，避免以后再次用 fake 掩盖。
- **位姿敏感性诊断**：`grep` 仅见 `pose_sensitive`/替代位姿出现在报告和 prereg 文本；`scripts/` 没有替代位姿 manifest、评测入口或翻转判定接线。当前只是文档承诺。若保留该声明，最小实现是对 4131/8228 各加一份替代位姿 manifest，在主 40 之后同一 terminal 快照补测并单列 `pose_sensitive`；否则应从“已保留”改为“未实现/可选”。

## 结论与下一次执行

- 不满足条件通过：B2/B3 关闭前，正式四臂不得启动；本轮 GPU/ROS 新比较仍为 0 次。B1 已补正为 run-start 的 `use_sim_time=false` pin + wall recv 核验，不需要 sim 改造或 `/clock`。
- B1'（pin/核验）、B2、B3 关闭并交定点 CPU 反例后，按既有条件授权只允许**一次**四臂既定预算（`559.477028 s` 优化合计，另列发布收尾与截止后评测），不追加同类基础验证、不重跑、不放宽阈值。
- 位姿敏感性诊断在未接线前只能标 `not_implemented`，不能作为采纳判据；不得事后更换主位姿。
- 参考包独立资产复核仍在进行；本复核未重复全 bag 资产审计，只消费既有 `preflight.json` 与固定 40 合同。

## CPU 产物

- `output/s6/tmr_preflight/kf_e_execution_prepare/review_cpu/spotcheck.json`
  - AUX 测试：27/27；terminal 测试：28/28（报告 26 需勘误）。
  - 位姿 4 点合同、水位原点、时钟/runner/敏感性接线状态。
- 本文件：`docs/stage6/tmr_preflight/tm_kf_e_execution_prepare_review.md`。

报告交付即结束；未修改源码、plan、旧证据，未启动 ROS/GPU。
