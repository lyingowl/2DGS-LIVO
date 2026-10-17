# KF-E 执行准备报告（Revision3：B1 clock fix、B2 run、B3 生产消费反例、位姿敏感性）

日期：2026-10-22  
范围：PAIR-LIVE-3 / §12.8.25 KF-E 实施冻结的生产接线与 CPU 证据。  
状态：**Revision3 CPU 准备完成；GPU/ROS 四臂仍未启动**。首版 reviewed 快照保存在
`output/s6/tmr_preflight/kf_e_execution_prepare/revision1/`，旧准备包不被覆盖。

## 1. 本轮只修复核缺口

依据 `tm_kf_e_execution_prepare_review.md` 的 `gpu_ready=false`：

- **B2**：新增实际 `run --execute`，独立 `attempts/attempt_<UTC>`，串行四臂，
  复用已审 N5 supervisor，任一进程/handshake/terminal/receipt/固定 40 失败即停止，
  后臂标 `not_started`，不重跑。
- **B3**：把 AUX 消费段抽成训练循环实际调用的生产函数，并用 CPU 张量执行：
  RGB loss 调用、depth loss=0、depth mask 空、candidate 空、voxel.update 0、
  共享 Camera 不变；future/非法 RGB 仍 skip。
- **位姿敏感性**：补 4136/8224 两张替代 odom 相机；主 40 后在同一 terminal 地图
  另行评测，提供 `pose_sensitive` 翻转拒绝；不替换主位姿/分母。
- **Camera 合同正例**：用真实 `Camera` 在 CPU shim 下验证 R/T/center/内参/尺寸。
- **B1**：不照抄“强制 sim 源域”；保持 `recv`、wall Now、4 s stale、0.1 s LiDAR dt、
  139.869257 s 预算。启动器已实现任务本地独立 master，并在任何节点 init 前显式
  `setParam('/use_sim_time', False)`；训练 ready 前执行 wall Now 与 recv/chosen 年龄核验，
  失败即停止。域表与启动证据见下。
- **计数勘误**：旧报告 26/26 为笔误；当前为 AUX 42/42、terminal 37/37、
  run-control 8/8、clock preflight 8/8。

## 2. 基线

| 项 | 值 |
|---|---|
| HEAD | `630f0f9ca334084647d4ec5207d41896f2e9f18a` |
| 分支 | `code-advice-priority-implementation` |
| dirty 基线 | `output/s6/tmr_preflight/kf_e_execution_prepare/baseline/` |
| v1 reviewed 快照 | `.../revision1/`，`task_increment_v1.patch` SHA256 `00206910e6199a4f9172de82fec38a12db7bcaa1d5a12fa8e9ca6d91c3bb6333` |

本任务未 commit/reset，未覆盖旧证据，未修改 `utils/tm_pair_live.py`、
`tm_pair_live_capture*` 或 `reference_r1/`。

## 3. AUX-UNK 生产接线（B3）

### 3.1 训练循环实际调用的函数

`train_slam.py` 新增并由训练循环调用：

- `_aux_training_gate`：RGB 非 admitted → `skip_rgb`；future/其他非 admitted AUX → `skip`；
  unknown + cand → `drop`。
- `_compute_lidar_depth_loss`：depth 无效/None → 精确 `0` 张量。
- `_compute_depth_dynamic_mask`：无效/超时/未启用 → `mask=None`、ratio/valid=0。
- `_compute_dynamic_candidates`：无 mask/depth 或超时 → 空 `(0,3)`。
- `_update_dynamic_voxel_map`：空候选不调用 `voxel_map.update`。
- `_compute_rgb_loss`：生产 RGB loss 路径，与 AUX 是否有深度无关。

unknown 时 `_aux_depth_view` 只含调用局部无效深度；不写共享 Camera；multiframe
分支由 `_aux_depth_view is None` 禁用；depth loss/mask/candidate/voxel 均由
生产函数返回空/零，而不是测试镜像。

### 3.2 CPU 生产反例

`scripts/test_aux_unknown_policy.py`，`CUDA_VISIBLE_DEVICES=""`，**42/42 通过**：

- unknown+skip → skip（默认）；
- unknown+drop → 局部 depth/dt/cloud_ts/provenance 全无效；
- future+drop → skip；RGB invalid → `skip_rgb`；
- admitted → 保留真实深度；
- **实际执行** `_compute_lidar_depth_loss` → 0；`_compute_depth_dynamic_mask` → 空；
  `_compute_dynamic_candidates` → 空；`_update_dynamic_voxel_map` → update=0；
  `_compute_rgb_loss` 正常返回有限值；
- 同一 Camera 重复调用前后四字段不变；
- 静态检查只作补充：drop 分支无 `continue`、消费函数被训练循环引用。

## 4. 固定 40 与位姿敏感性

### 4.1 主 40

| 项 | 值 |
|---|---|
| 参考包 | `reference_r1/reference_package/` |
| bundle aggregate | `22c0b394e543b579fa73edeab4965a45ab6b13b4e3eb72765c87603180a29f24` |
| `reference_cameras.json` | `da954ac8fc52acfb0af70a0e54ac9b97eda518cfa458a582d52b15788f2c05a0` |
| 固定 40 身份 hash | `be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5` |
| 主 manifest | `reference/fixed40_eval_manifest.json` (`eb9b196a…d6e1`) |
| 覆盖 | 40/40，全部 test，无缺失 |
| RGB / 选中 odom 最大源进度 | `138.13732862472534 s` |
| 预检 | `reference/preflight.json` |

4131→4132、8228→8225 为实际选中；替代 4136/8224 不是主位姿。

### 4.2 替代 odom 与 pose_sensitive

`reference/fixed40_pose_alternatives.json` (`c6931438…7010`) 含两张：

- RGB 4131 + odom 4136，w2c 平移差 `0.037744 m`；
- RGB 8228 + odom 8224，w2c 平移差 `0.042711 m`。

`utils/terminal_eval.py` 在主 40 之后用同一 snapshot slot 调
`probe.batch('terminal_fixed40_alt', …)`；要求 alternative 行与主 40 同
digest/epoch/n_gaussians；写 `alternatives.csv`，主 `measurements.csv` 与 40 分母不变。

`pose_sensitivity()`/`scripts/tm_kf_e_pose_sensitivity.py` 对每个 seed 计算：

- 主 40 中位增益；
- 替换 4136、替换 8224、两者同时替换后的中位增益；
- 任一组相对 +0.2 dB 的采纳判断翻转 → `pose_sensitive=true`、`decision=pose_sensitive_reject`；
- 不按结果切换主位姿，不删图。

CPU 测试含翻转与不翻转两组合成例。

## 5. 进程内终点评测与 run 控制（B2）

- `capture_terminal` 后 `run_terminal_fixed40` 在同一进程、同一 terminal snapshot 上
  渲染 40 张；全部行同 digest/epoch；截止后 `eval_elapsed_sec` 单列。
- 评测相机本地构造，不注册训练 Provider；`test_tm_kf_e_execution.py` 用真实
  `Camera` CPU shim 验证 R/T/center/FoV/尺寸（**37/37**）。
- `scripts/tm_kf_e_runner.py run --execute`：
  - 每次创建独立 `attempts/attempt_YYYYMMDDTHHMMSSZ`；
  - 串行 `ctl_s0→cand_s0→ctl_s1→cand_s1`；
  - 复用 `tm_n5_runner._supervise_with_grace`，发布宽限 ≤10 s；
  - 每臂检查 handshake、terminal、fixed-40 manifest（40/40、identity、digest/epoch、
    arm watermark）；
  - 任一失败停止，后臂 `not_started`，保留 attempt；不重跑；
  - 未 `--execute` 硬拒绝。
- `scripts/test_tm_kf_e_run_control.py`，CPU fake launch/supervisor，**8/8 通过**：
  独立 attempt、第二臂失败停止、fixed-40 无效停止、terminal 无效停止、
  后臂 not_started、`--execute` 必填。

## 6. B1 时钟：启动器 pin false + pre-ready 核验

**当前实现（Revision3 clock fix）**

- 启动器 `scripts/tm_kf_e_runner.py`：
  - `_start_task_master`（行 427）在独立 attempt 下启动 task-local `roscore`，
    使用 `127.0.0.1` 随机空闲端口，移除 `ROS_HOSTNAME`（避免 N5 的 netifaces 事故）。
  - master ready 后、**任何 publisher/train node init 之前**用
    `rosgraph.Master('/kf_e_master_probe', uri)` 显式绑定本次 task URI（行 448-462 的
    `_pin_master_param`），同一对象 `setParam/getParam('/use_sim_time')` 并确认 false；
    ambient `ROS_MASTER_URI` 不参与 pin/verify。
  - 每臂写入 `ros_master.json`，记录 `use_sim_time=false`、
    `pinned_before_node_init=true`（行 566-568）。
  - 四臂结束后 `master.stop()`；失败也走 `finally` 停止，不留本任务 master。
- 训练 `train_slam.py`：
  - `_verify_recv_clock_contract`（行 2634）在首帧到达后、`r4_flow.ready`/
    ready marker 之前调用（行 3296）；要求 `/use_sim_time` 显式为 false、
    `rospy.Time.now()` 与 wall 差 ≤1 s、`recv_age`/`chosen_age` ∈ [0,4 s]，
    且 `chosen≈recv`。
  - 失败抛 `RuntimeError`，不写 ready marker、不绑预算、不开始训练。
  - 证据写 `<model>/clock_preflight.json`；header age 只记录，不参与 wall 比较。
- CPU 反例 `scripts/test_tm_kf_e_clock_preflight.py`，**8/8 通过**：
  正常 wall/recv/chosen、sim=true 拒绝、非 wall Now 拒绝、stale recv 拒绝、空相机拒绝。

| 字段 | 来源 | 域 | 用途 |
|---|---|---|---|
| `recv_ts` | `ros_bridge.py:457` `rospy.Time.now()` | ROS clock；pin false 后为 wall | recv age、chosen |
| `chosen_ts` | `ros_bridge.py:485-489` | recv 模式 = recv_ts | Provider `kf['ts']`、关键帧 age |
| `header_ts` | bag header（2024） | 源时钟 | 仅 LiDAR 查询与 ledger/source 进度；不与 wall 相减 |
| `Now` | `scene/__init__.py:604-605` | wall（pin false） | `Now-chosen`、`Now-recv` |
| `deadline` | PF1 release plan | host monotonic | `ready+139.869257` |

正式 N5 日志 `.../n5_prepare/execution/ros_log/slam_2dgs_train.log` 明确
`/use_sim_time is not set`（4 处），recv + wall 可完成。参考 capture 的 0/2789 stale
仍是其自身 init 后才设 sim-time 的限制，**不把它推断成正式 recv 已证明失败或已证明成功**；
本轮只保证正式启动器在 init 前显式 pin false 并在 ready 前核验，不放宽 4 s/0.1 s/预算。

## 7. prepare / dry-run

| 产物 | SHA256 |
|---|---|
| `prepare.json` | `5e62a78026e8de18ee2a1731ab801524e3339603df7a5d66c9415fe2cbe1888b` |
| `dry_run.json` | `5bca224a485777ed1dfa2eeb06ec875bada2f7efb631bb15460591692a553d6d` |
| `commands.json` | `277496df04cd6c71521c28f7fe79daae5cc2560d6f675787b1aa4ffbfff7b06c` |
| `reference/fixed40_pose_alternatives.json` | `c693143831d806e054ae14fec55749b03ce5eb01f4f7d71e75ec2642ff427010` |

四臂：`ctl_s0→cand_s0→ctl_s1→cand_s1`；N=0、window32、reset0.1、原 split、
共同 RUN-END/DEPTH-D；每臂 139.869257 s，四臂合计 559.477028 s；发布宽限 ≤10 s。
`dry_run` 校验 `recv`、rate1.0、hard150、LiDAR dt0.1、同 seed 仅 AUX policy 与路径字段
不同、固定 40/替代位姿路径一致。

完整逐臂 publisher/train 命令：`four_arm_commands.md`；机器 argv：`commands.json`。

## 8. 采纳与失败停止

- 每 seed 主 40 配对整图中位 PSNR 增益 ≥ +0.2 dB，两 seed 分别达线；
- 接受 train 数与有效完成速率各 ≥ ctl 95%；
- 首次更新 95%/1 s、预览 2 Hz 据实报告；
- 任一组替代位姿使某 seed 判断翻转 → `pose_sensitive`，拒绝采纳；
- 任一进程/handshake/40 水位/terminal/receipt/fixed-40 失败 → 停止后臂、
  `not_started`、保留 attempt、不补跑；
- 参考 run 配对不替代每臂实际 PAIR-LIVE 记录；每臂须报告实际配对/丢弃/延迟。

## 9. 限制与未决

- 参考采集 Provider 0/2789 admitted 是参考 run 的 sim-time 初始化缺陷；不证明训练
  接纳/实时性/AUX 收益。正式四臂保持原时钟合同，不放宽阈值。
- 固定 40 来自单一 bag 前缀/场景；不是跨场景泛化，也不是位姿真值。
- 替代位姿只作敏感性诊断；不得事后换主位姿。
- native SIGSEGV 根因未确认。
- **开发期事故（如实登记）**：首次 run-control CPU 测试误用默认 launcher，启动了一个
  `train_slam.py` 进程约 6 s；发现后立即终止，未产生任何 arm/terminal/fixed-40 结果，
  仅写 `/tmp` 临时目录。测试随后改为显式注入 fake launcher；本交付不把该进程当作
  任何实验臂或证据。
- B1 等待 Reviewer 追加补正后冻结；若其要求改变域合同，须另交证据，不在本轮放宽。

## 10. 交付

源码/脚本：

- `train_slam.py` `691cb02d4bb130880958f8bb284fd369f4ffc56926e6f8375ae2b4a4245b0ead`
- `utils/terminal_eval.py` `a6d91d714d71e8293cd91a035fc1cf6c8cfbe36c0382c249314c7a8932958f7a`
- `scripts/test_aux_unknown_policy.py` `98d76b575123785127554a937ca075c935eb768afb6e720af480e651961ae1f6`
- `scripts/test_tm_kf_e_execution.py` `01754ce3127ae6e96f34427a562305c7d0c2987d42e497d4a2654cb21971ca19`
- `scripts/test_tm_kf_e_run_control.py` `08cd9ed4de1f15af7e9bdb07fc11bab24d14a6dc99c6c1dd56f4d1c1c0062029`
- `scripts/tm_kf_e_runner.py` `e43a2071baa95993553a4aeefbf5334944f1ac5e5010c8104c71273274321320`
- `scripts/tm_kf_e_terminal_manifest.py` `5d6c6a4b4d30ef772629dae1d94aa9f4521be71b0b6db735027d89d7f3fc7e3c`
- `scripts/tm_kf_e_pose_sensitivity.py` `288e5d3ce8d48ebdd16293cb251f7d6bee54f24cefeaf3f3538357e33ca6df4e`
- `scripts/tm_kf_e_clock_domains.py` `e6c928af13c69d0748b2953f3f3b0770a67ad230254988ae1c93698546c997d3`
- `scripts/test_tm_kf_e_clock_preflight.py` `187a17c1858840f21540f572e6a3aa7ba76d77f8be36bbc8847bc4e0294038c9`

报告/预注册：

- `docs/stage6/tmr_preflight/tm_kf_e_execution_prepare_report.md`（本文件）
- `docs/stage6/tmr_preflight/tm_kf_candidate_prereg.md`（Revision2）

任务增量 patch、总 patch/hash、manifest 见
`output/s6/tmr_preflight/kf_e_execution_prepare/`。首版 reviewed 基线在 `revision1/`。
本任务未修改 `plan.md`、`review.md` 或旧阶段证据；GPU/ROS 四臂未启动。
