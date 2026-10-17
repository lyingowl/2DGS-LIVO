# KF-E 候选预注册（Revision2：AUX-UNK + 真实参考固定 40 终点评测）

日期：2026-10-22  
状态：**Revision2 实现与 CPU 准备冻结；未启动 GPU/ROS 实跑**。Revision1（仅草案）已另存为
`output/s6/tmr_preflight/kf_e_execution_prepare/tm_kf_candidate_prereg_revision1_previous.md`。
依赖：`tm_post_n5_independent_review.md`、`tm_post_n5_revision1_review.md`、
`tm_pair_live_reference_report.md`、`frozen_test40.json`。

## 1. 唯一候选

### 1.1 名称

**AUX-UNK depth-drop fallback**：辅助深度 provenance 为 `unknown` 时，仅丢弃本次训练调用的辅助深度并继续合法 RGB。

### 1.2 唯一差异

| 臂 | `--aux_depth_unknown_policy` |
|---|---|
| ctl | `skip`（默认，冻结基线） |
| cand | `drop_depth_continue_rgb` |

没有其他臂间差异。N5 provider priority 固定 `0`；窗口 32、`opacity_reset_value 0.1`、
原 split、共同 RUN-END / DEPTH-D / SCALE-D 修复、loss/动态/发布开关全部相同。

### 1.3 unknown 与 future 的精确定义

- RGB 状态非 `admitted`：仍 `unknown_or_future_rgb` 拒绝，不进入训练。
- 辅助 cloud 状态 `admitted`：深度路径不变。
- 辅助 cloud 状态 `future`：仍 skip/延后，不产生未来信息泄漏。
- 辅助 cloud 状态 `unknown`：
  - ctl：保持 skip；
  - cand：本次调用得到局部无效深度视图（depth=None、dt=inf、cloud_ts/provenance=None），继续 RGB；
  - 不修改共享 `Camera` 的 `lidar_depth`、`lidar_depth_dt`、`lidar_cloud_ts`、
    `lidar_input_provenance`；同一 Camera 后续调用重新判定。
- 其他非 admitted 状态（pending/discarded 等）仍 skip，不并入 unknown。

### 1.4 深度消费者隔离（unknown 帧）

| 消费者 | unknown 帧行为 |
|---|---|
| 局部 `lidar_depth` | 只从调用局部视图取得，值为 `None` |
| multiframe `_mf_depth` | 分支被局部视图 guard 禁止，不能回填 |
| `dynamic_mask_from_depth` | 不构造深度 mask |
| `_dynamic_mask_to_world_points` | 不产生 3D candidate |
| `dynamic_voxel_map.update` | 候选为空，不更新体素 |
| `lidar_depth_loss` | 0（不把缺失深度当零误差监督） |
| RGB loss / 其余正则 | 正常执行（drop 分支没有 `continue`） |
| prequential/terminal 评测 | 固定 40 只读参考 RGB，不消费 unknown 深度 |

日志独立计数：`aux_depth_unknown_drop{,_total}`、`aux_depth_future_skip_total`、
`aux_depth_other_skip_total`、`aux_rgb_invalid_total`、`aux_effective_update_total`。
这些字段不改 receipt 定义、不改分母。

## 2. Baseline

ctl 为当前共同基线：真实 Provider、相同前缀、窗口 32、reset 0.1、N=0、
共同 RUN-END/DEPTH-D 修复、相同 loss/动态/发布开关。旧 `ctl_s0/n5_s0` 仅作诊断背景，
不作为本候选主 baseline。两臂都开启已审 PAIR-LIVE 日志（`pair_live_record_path`），
参考 run 的配对只用于固定评测相机，不当作任一训练臂的实际选择。

## 3. 固定 40 参考相机（真实 ROS run）

| 项 | 值 |
|---|---|
| 参考包 | `output/s6/tmr_preflight/pair_live_prepare/reference_r1/reference_package/` |
| 参考 run | `pair_live_20261022T072600Z` |
| bundle aggregate | `22c0b394e543b579fa73edeab4965a45ab6b13b4e3eb72765c87603180a29f24` |
| `reference_cameras.json` | `da954ac8fc52acfb0af70a0e54ac9b97eda518cfa458a582d52b15788f2c05a0` |
| 固定 40 身份 hash | `be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5` |
| frozen manifest | `output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json` (`38b4a1ae…55ab4`) |
| 归一化评测 manifest | `output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json` (`eb9b196a…d6e1`) |
| 覆盖 | 40/40，全部 `split=test`，无缺失 |
| RGB 最大源进度 | `138.13732862472534 s` |
| 实际选中 odom 最大源进度 | `138.13732862472534 s` |
| 冻结 40 RGB/odom 最大 header | `1732437367880181729 ns` |
| 两张歧义图 | RGB 4131→odom 4132；RGB 8228→odom 8225 |

参考采集的 Provider 决策为 **0/2789 admitted，全部 `rejected/stale`**。原因是参考
capture 在 `init_node` 之后才设置 `/use_sim_time`，rospy sim-time 未生效，用 2026 wall
time 比较 2024 bag header；这是**参考采集的时钟初始化限制**，不能据此证明训练接纳、
实时性或 AUX 收益，也不能作为放宽正式臂 stale 阈值的理由。正式四臂仍使用既有
`recv`/release-plan/monotonic 合同和原 4 s stale / 0.1 s LiDAR dt 阈值。

每张图的评测位姿是该参考 run 的实际 ATS 选中 odom，经生产 `lidar_legacy` 链与
`T_lidar_camera` 复算：`w2c = T_lidar_camera @ inv(T_world_lidar)`。它不是位姿真值，
也不声称每个质量臂运行时会选同一 odom。两张歧义图的另一候选位姿只保留敏感性诊断，
不事后替换主位姿；若替换使某 seed 的 +0.2 dB 判断翻转，标 `pose_sensitive` 并拒绝采纳。

## 4. 进程内固定 40 终点评测

- 评测在训练进程内、`capture_terminal` 之后执行；使用 R3 snapshot slot 的**同一冻结地图**
  一次性渲染 40 张，全部行必须同一 `snapshot_digest`、`map_epoch` 和 `n_gaussians`，
  并与 terminal manifest 的 digest/epoch 一致。
- 评测相机由 `utils.terminal_eval.build_cameras` 本地构造，**不注册到训练 Provider**；
  RGB/位姿/内参不会回流训练或建图。
- 评测只在 `now >= common_deadline_ns` 后开始；`eval_elapsed_sec` 单独记录，
  不并入 139.869257 s 优化预算。
- 固定 40 必须 40/40 存在；缺失、重复、非 test、hash 不符、位姿/内参非法、
  RGB 或选中 odom 任一进度超过该臂 `consumed_progress_max`，主端点即不可用。
  **不得删帧、缩分母、用诊断子集替换、按分数选帧**。
- terminal `overrun_contaminated=true` 或 receipt 非 `complete`，固定 40 终点评测拒绝出结果。

## 5. 固定配置与预算

| 项 | 值 |
|---|---:|
| N5 provider priority | 0 |
| 窗口 | 32 |
| reset | 0.1 |
| split | `output/s6/tmr_preflight/m2v/identity/identity_split.json` |
| 每臂优化截止 | `ready + 139.869257 s` |
| 四臂优化合计 | `559.477028 s` |
| 发布收尾 | ≤10 s/臂，不延长优化窗 |
| 时钟 | `--tmr_time_alignment_mode recv`；rate=1.0；hard limit=150 s；LiDAR dt=0.1 s |

四臂串行：`ctl_s0 → cand_s0 → ctl_s1 → cand_s1`。每臂开启 PAIR-LIVE 记录器
（bag index `c3ee8d70…d90f`，4096/通道），并报告实际配对、丢弃、延迟、接纳/完成。
首个进程/预检/资产/身份/水位/terminal/receipt/评测失败即停止后臂，保留 attempt，不补跑。

完整命令（无占位符）：`output/s6/tmr_preflight/kf_e_execution_prepare/four_arm_commands.md`，
机器可读 argv：`commands.json`。实际执行入口为
`python scripts/tm_kf_e_runner.py run --execute`：每次创建独立
`attempts/attempt_YYYYMMDDTHHMMSSZ`，串行四臂；复用已审 N5 supervisor，
发布宽限 ≤10 s；任一手臂的进程/handshake/terminal/receipt/固定 40 失败即停止，
后臂写 `not_started`，不重跑。

## 5.1 位姿敏感性（不替换主 40）

`reference/fixed40_pose_alternatives.json` 提供两张计划指定的替代 odom：

- RGB 4131 → odom 4136（w2c 平移差 0.037744 m）；
- RGB 8228 → odom 8224（w2c 平移差 0.042711 m）。

主 40 在同一 terminal snapshot 渲染后，用同一 snapshot slot 另行渲染这 2 张，
写 `alternatives.csv`；要求与主 40 同 digest/epoch/n_gaussians。主分母、主位姿不变。
`pose_sensitivity` 分别计算替换 4136、替换 8224、两者同时替换后的每 seed 中位增益；
任一替代组合使某 seed 的 +0.2 dB 采纳判断翻转 → `pose_sensitive=true` 并拒绝采纳，
不按结果切换主位姿。分析入口 `scripts/tm_kf_e_pose_sensitivity.py`。

## 5.2 时钟域与启动器 pin false

本轮保持 `recv`、wall Now、4 s stale、0.1 s LiDAR dt、139.869257 s 预算，不强制
sim 源域。域表见 `output/s6/tmr_preflight/kf_e_execution_prepare/clock_domains.json`：
`recv_ts` 与 `chosen_ts` 同 ROS clock/wall；`header_ts` 仅用于 LiDAR 查询与
ledger/source 进度；`deadline` 是 host monotonic。

正式启动器（`scripts/tm_kf_e_runner.py`）在独立 attempt 下启动 task-local master，
并在任何 node init 前用 `rosgraph.Master(name, task_uri)` 显式绑定本次 master，
同一对象 `setParam/getParam('/use_sim_time')` 确认 false（ambient URI 不参与）；
训练首帧后、ready marker 前由 `train_slam._verify_recv_clock_contract`（行 2634，
调用点 3296）核验 wall Now、recv/chosen 年龄 ≤4 s；失败即停止，不写 ready、不绑预算。
证据写 `<model>/clock_preflight.json`。参考 capture 的 0/2789 stale 是其自身
init 后才设 sim-time 的限制，不推断为正式 recv 已证明失败或成功；不放宽阈值。

## 6. 主端点与采纳规则

### 6.1 质量

每 seed 在固定 40 上计算配对整图 PSNR 增益（cand − ctl）：

- 40/40 可评，逐图报告；
- 每 seed 配对增益中位数 **≥ +0.2 dB**；
- seed0 与 seed1 **分别**达线；
- 两 seed 都达线才 `quality_pass=true`；
- 任一 seed 未达线 → 不采纳该候选，不补跑、不改 N/窗口/reset。

### 6.2 服务保护

| 项 | 线 |
|---|---:|
| 接受 train 数 | ≥ ctl 95% |
| 有效完成速率 | ≥ ctl 95% |
| 首次有效更新 95%/1 s | 据实报告，非新增采纳门 |
| 预览 2 Hz | 据实报告，非新增采纳门 |

### 6.3 终点合法性

- 每臂 terminal receipt 完整；无跨截止 mutation；digest/epoch 合法；
- 固定 40 的 RGB 和实际选中 odom 水位都 ≤ 该臂实际 `consumed_progress_max`；
- 参考 run 的 40 配对只定义共同相机，不替代每臂实际配对统计；
- 任一失败 → `protocol_pass=false`，不采纳。
- 任一替代位姿组合使某 seed 判断翻转 → `pose_sensitive`，拒绝采纳。

采纳要求 `quality_pass AND protocol_pass AND service_pass`。机制计数、深度有效像素
或候选/体素非零不能替代质量线。

## 7. 失败停止与不重跑

- 参考包缺失/身份不符/40 不足/水位不足：停止，不启动首臂。
- 首个 publisher/train/ready/terminal/receipt/固定 40 评测失败：停止后臂；
  已完成臂保留，未启动臂标 `not_started`。
- 不重跑失败臂、不延长预算、不放宽 stale/LiDAR dt、不删帧、不改主位姿。
- native SIGSEGV 根因仍未知；没有 native stack 不声称已解决。

## 8. 限制

- 参考采集 Provider 0/2789 admitted，只证明真实 ATS 配对与参考相机资产，不证明训练接纳。
- 固定 40 参考相机不是每臂实际输入，不能据此声称端到端实时性或某臂配对质量。
- 40 张高度相关且来自单一场景/单个 bag 前缀；不称跨场景统计泛化。
- AUX-UNK 是否提高质量尚未实测；本预注册只冻结可证伪的比较。
- 若 Reviewer 认为参考采集时钟缺陷必须先修复才能跑质量臂，则本候选保持**阻断**，
  不以 CPU 参考包替代真实训练接纳证据。
