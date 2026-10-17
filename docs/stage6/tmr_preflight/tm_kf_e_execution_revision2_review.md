# KF-E Revision2 有限增量复核

日期：2026-10-22  
范围：仅复核前次 B1/B2/B3 与已要求位姿敏感性；不重审已通过项，不重做参考 38/40 或独立位姿真值审计。  
未启动 GPU/ROS，未修改 plan、源码或旧证据。总 patch / 增量 hash 与交付值一致。

## 裁决

**gpu_ready = false。当前仍有一个启动阻断：B1 的时钟 pin/核验没有落在新建的 task-local master 上。**

- B2：`run --execute`、独立 attempt、复用 supervisor、首失败停止——代码与 CPU 7/7 通过。
- B3：生产消费函数被训练循环调用；AUX CPU 42/42、抽取前后 baseline 等价 19/19 通过。
- 敏感性：主 40 后同 snapshot 渲染两替代、三组合计算、单 seed 翻转判定通过；但两 seed 的 OR/reject 未接线，属采纳阶段缺口，不是重新渲染问题。

## B1：pin 调用存在，但 pin/核验目标错误

`scripts/tm_kf_e_runner.py:411-450` 的 `_start_task_master`：

1. 用 `env['ROS_MASTER_URI'] = uri` 启动 task roscore；
2. 但 `rosgraph.Master('/kf_e_master_probe')` **没有传 `master_uri=uri`**，此时父进程
   `os.environ['ROS_MASTER_URI']` **尚未更新**；
3. `getPid()`、`setParam('/use_sim_time', False)`、`getParam()` 因此访问的是
   ambient master（或不存在时直接超时失败），不是本次 attempt 的 master；
4. `os.environ.update({'ROS_MASTER_URI': uri, ...})` 发生在 pin/verify 之后；
5. `ros_master.json` 写入 `use_sim_time=False` / `pinned_before_node_init=True`，但
   这两个字段不能证明 pin 作用于 task master。

CPU fake 复核（未启动 ROS）确认：`Master` 构造参数仅为 `['/kf_e_master_probe']`，
kwargs 为空；task URI 只在之后进入 `os.environ`。`test_tm_kf_e_run_control.py` 使用
`_FakeMaster`，所以 7/7 不能覆盖这个真实接线错误。

**最小修复**（不改 recv/header、不加 `/clock`、不改阈值）：

```python
# 在创建 Master 之前
os.environ['ROS_MASTER_URI'] = uri
master = rosgraph.Master('/kf_e_master_probe', uri)
# 或至少 master = rosgraph.Master('/kf_e_master_probe', uri)
```

再用同一个 `master` 做 `setParam/getParam`，并把 `uri`、`use_sim_time=false`、
pin 时刻写入 `ros_master.json`。随后在首个 child 启动后核验一次 wall
`rospy.Time.now()` / `recv_age`；若要求严格，可把该值写入 attempt。header 仍只作
来源/进度，LiDAR dt 仍 0.1 s，优化截止仍 `time.monotonic_ns`。**不需要改
`recv` 为 `header`，也不需要 sim 源域或 `/clock`。**

在上述修复前，若 ambient master 不存在，正式 `run` 会在启动阶段失败；若存在，
pin/verify 作用于错误 master，正式 task master 的 `/use_sim_time` 没有被证明为
false。

## B2：run-control 通过

`scripts/tm_kf_e_runner.py`：

- `main` 已加入 `run`，`--execute` 必填；无 `--execute` 硬拒绝。
- 每次 `run` 创建 `attempts/attempt_YYYYMMDDTHHMMSSZ`，四臂命令与结果都写入该 attempt。
- 串行 `ctl_s0→cand_s0→ctl_s1→cand_s1`，复用
  `tm_n5_runner._supervise_with_grace`，发布宽限 10 s。
- 每臂检查 handshake、terminal、固定 40 manifest（40/40、identity、
  digest/epoch、arm watermark）；失败即 `not_started` 并停止后臂。
- `test_tm_kf_e_run_control.py` 7/7 通过（第二臂失败、fixed-40 无效、terminal
  无效、独立 attempt、`--execute` 必填）。该测试为 CPU fake launch，不证明真实
  GPU/ROS 运行，但 run-control 逻辑本身通过。

## B3：生产消费函数与 baseline 通过

`train_slam.py` 的训练循环实际调用：

- `_aux_training_gate`；
- `_compute_lidar_depth_loss`；
- `_compute_depth_dynamic_mask`；
- `_compute_dynamic_candidates`；
- `_update_dynamic_voxel_map`；
- `_compute_rgb_loss`。

`test_aux_unknown_policy.py` 42/42：unknown+drop 的局部视图 depth/dt/cloud_ts/
provenance 全无效；future、RGB-invalid 仍 skip；admitted 保留真实深度；同一 Camera
不污染；实际执行 depth loss=0、mask 空、candidate 空、voxel.update 0、RGB loss
有限。Reviewer 另做抽取前后等价检查 19/19：depth loss（enabled/disabled）、
depth mask（enabled/detect/dt gate）、candidate 空/非空、voxel 空/非空、RGB loss
（lambda 0/0.2）、gate（unknown/future/RGB-invalid/admitted）与旧 inline 行为一致。

残留但不阻断：drop 帧仍读取 `viewpoint_cam.lidar_cloud_ts` 作为 `observation_ts`
和日志字段；由于 candidate 为空，`_update_dynamic_voxel_map` 不调用 `update`，
不产生 3D 证据。若追求严格“来源字段也只用局部视图”，可在 drop 分支改为局部
`cloud_ts`/`None`，但这不是当前的功能性泄漏。

## 位姿敏感性

已接线：

- `run_terminal_fixed40` 先渲染主 40，再在同一 `probe`/同一 terminal snapshot 上
  调用 `probe.batch('terminal_fixed40_alt', ...)`；
- `validate_alt_rows` 要求替代行与主 40 同 `snapshot_digest`、`map_epoch`、
  `n_gaussians`；`alternatives.csv` 独立写，主 `measurements.csv` 与 40 分母不变；
- `pose_sensitivity` 计算替换 4136、替换 8224、两者同时替换三组中位增益，任一组
  相对 +0.2 dB 判断翻转即 `pose_sensitive=true`、`decision=pose_sensitive_reject`；
- `test_tm_kf_e_execution.py` 37/37 覆盖替代批次、真实 `Camera` CPU 合同、
  翻转/不翻转合成例。
- 计时小缺口：主 40 的 `eval_elapsed_sec` 不含 alt 批次；`eval_finished` 覆盖
  总时长，但没有单独的 `alt_elapsed_sec`。不阻断采纳，若严格按“额外评分耗时单列”
  应补该字段。

**采纳接线缺口**：`scripts/tm_kf_e_pose_sensitivity.py` 一次只接收一个 seed 的
`ctl-dir/cand-dir`，没有跨 seed0/seed1 的 OR 聚合；`run` 也不调用它。因此“任一
seed 翻转拒绝”目前是每 seed 计算 + 人工/Planner 组合，不是单命令自动拒绝。若要求
自动拒绝，补一个最小两 seed wrapper（读取两个输出，任一 `pose_sensitive` 即
`pose_sensitive_reject`）；不需要重跑 GPU，也不改主 40/主位姿。

## 完整执行入口

当前代码入口：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python \
  scripts/tm_kf_e_runner.py run \
  --package output/s6/tmr_preflight/kf_e_execution_prepare --execute
```

runner 会创建独立 attempt、task-local master 并串行四臂；但 B1 修复前，
`_start_task_master` 的 pin/verify 目标错误，不能把该入口称为时钟已核验的完整入口。
修复 B1 后沿用该入口；不需另起 ambient master，也不需 `/clock`。

## CPU 产物

- `output/s6/tmr_preflight/kf_e_execution_prepare/revision2_review/minimal_checks.json`
  - B1 static/CPU probe、B2 7/7、B3 42/42 与 baseline 19/19、sensitivity 37/37
    及两 seed 聚合缺口、当前入口。
- 本次未启动 GPU/ROS，未修改源码/plan/旧证据，未重做参考包全资产审计。
- 证据一致性：`prepare.json` 的 code hash 与当前工作树一致；报告 §10 的
  runner/train hash 仍指向旧文本，且 B1 仍写“待追加补正”，按当前 patch/生产接点
  复核。该文字滞后不改变 B1 的实际 pin 目标错误。

**结论：B2/B3 通过；敏感性计算通过但两 seed 拒绝未接线；B1 仍阻断。修复 B1 的
master URI 绑定后，才可按既有条件授权启动一次四臂既定预算（559.477028 s）。**
